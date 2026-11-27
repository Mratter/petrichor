"""Restore the pinned match tools and test openings into a project-local cache."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import zipfile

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
        env = dict(os.environ, DOTNET_BUNDLE_EXTRACT_BASE_DIR=str(CACHE / "dotnet"))
        if tool.name == "fastchess.exe":
            row["version"] = subprocess.check_output([tool, "--version"], cwd=CACHE, text=True, timeout=20).strip()
        elif tool.suffix == ".exe":
            reply = subprocess.run([tool], cwd=CACHE, input="uci\nisready\nquit\n", env=env,
                                   text=True, capture_output=True, timeout=45, check=True)
            lines = [v.strip() for v in reply.stdout.splitlines()]
            if "uciok" not in lines or "readyok" not in lines:
                raise ValueError(f"{tool.name} failed UCI handshake: {reply.stdout}")
            row["handshake"] = [v for v in lines if v.startswith("id name") or v in {"uciok","readyok"}]
        else:
            row["positions"] = sum(bool(line.strip()) for line in data.splitlines())
            if not row["positions"]:
                raise ValueError("empty opening suite")
        receipt.append(row)
    return receipt


if __name__ == "__main__":
    print(json.dumps(restore(), indent=2))
