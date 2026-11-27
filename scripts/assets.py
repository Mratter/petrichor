"""Restore the pinned match tools and test openings into a project-local cache."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from probe_nodes import probe
from jobs import locked, save

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"


def obtain(archive, asset):
    # User-owned shared caches are read-only. A name match must also match the pin.
    for root in (ROOT, Path("E:/Flagships/_cache/hf"), Path("E:/Flagships/_cache/uv")):
        if root.is_dir():
            for path in root.rglob(archive.name):
                if path.is_file() and path.stat().st_size==asset["archive_bytes"]:
                    with path.open("rb") as stream:
                        valid=hashlib.file_digest(stream,"sha256").hexdigest()==asset["sha256"]
                    if valid:
                        shutil.copyfile(path,archive)
                        return
    ledger=ROOT/"results/download-usage.json"
    with locked("equipment-download"):
        if archive.exists():
            return
        history=json.loads(ledger.read_text()) if ledger.exists() else []
        size=asset["archive_bytes"]
        if size>200_000_000 or sum(r["reserved_bytes"] for r in history)+size>1_000_000_000:
            raise RuntimeError(f"metered download requires owner approval: {archive.name}, {size} bytes")
        # Reserve the request before opening the connection, including failed attempts.
        history.append(dict(file=archive.name,reserved_bytes=size,url=asset["url"]))
        save(ledger,history)
        with urllib.request.urlopen(asset["url"],timeout=90) as response:
            if response.headers.get("Content-Length") and int(response.headers["Content-Length"])!=size:
                raise ValueError("archive size changed")
            data=response.read(size)
        if len(data)!=size or hashlib.sha256(data).hexdigest()!=asset["sha256"]:
            raise ValueError(f"download checksum mismatch for {archive.name}")
        tmp=archive.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(archive)


def restore():
    CACHE.mkdir(exist_ok=True)
    receipt = []
    for asset in json.loads(Path(__file__).with_name("assets.json").read_text()):
        url = asset["url"]
        archive = CACHE / url.rsplit("/", 1)[1]
        if not archive.exists():
            obtain(archive,asset)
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
