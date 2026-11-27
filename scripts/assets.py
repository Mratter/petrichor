"""Restore the pinned match tools and test openings into a project-local cache."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import zipfile
from probe_nodes import probe

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"


def restore():
    CACHE.mkdir(exist_ok=True)
    receipt = []
    for asset in json.loads(Path(__file__).with_name("assets.json").read_text()):
        url = asset["url"]
        archive = CACHE / url.rsplit("/", 1)[1]
        if not archive.exists():
            with urllib.request.urlopen(url, timeout=90) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != asset["sha256"]:
                raise ValueError(f"download checksum mismatch for {archive.name}")
            archive.write_bytes(data)
        digest = hashlib.file_digest
        with archive.open("rb") as stream:
            if digest(stream, "sha256").hexdigest() != asset["sha256"]:
                raise ValueError(f"checksum mismatch; remove {archive} and retry")
        with zipfile.ZipFile(archive) as z:
            data = z.read(asset["member"])
        tool = CACHE / asset["file"]
        if not tool.exists() or tool.read_bytes() != data:
            with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as tmp:
                tmp.write(data)
            os.replace(tmp.name, tool)
        row = {"file": tool.name, "sha256": hashlib.sha256(data).hexdigest(),
               "archive_sha256": asset["sha256"]}
        if tool.name == "fastchess.exe":
            row["version"] = subprocess.check_output([tool, "--version"], cwd=CACHE, text=True, timeout=20).strip()
        elif tool.suffix == ".exe":
            row["handshake"] = probe(tool)
        else:
            row["positions"] = sum(bool(line.strip()) for line in data.splitlines())
            if not row["positions"]:
                raise ValueError("empty opening suite")
        receipt.append(row)
    return receipt


if __name__ == "__main__":
    print(json.dumps(restore(), indent=2))
