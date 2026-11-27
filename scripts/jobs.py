"""Project-local detached jobs, immutable inputs and single-writer checkpoints."""

import errno
import tempfile
import time
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import shutil
import subprocess
import sys
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".cache"
RESULTS = ROOT / "results"
ENGINE = ROOT / "target/release/chess-engine.exe"


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def snapshot(path):
    pin = CACHE / (digest(path) + path.suffix)
    if not pin.exists():
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as out:
            tmp = Path(out.name)
            with path.open("rb") as source:
                shutil.copyfileobj(source, out)
        try:
            if digest(tmp) != pin.stem:
                raise ValueError(f"input changed while being frozen: {path}")
            try:
                os.link(tmp, pin)
            except FileExistsError:
                pass
        finally:
            tmp.unlink()
    if digest(pin) != pin.stem:
        raise ValueError(f"snapshot mismatch {pin}")
    return pin


def restore_pin(path):
    """Resolve old absolute paths on a fresh checkout of this project."""
    pin = CACHE / Path(path).name
    if not pin.exists():
        candidates = [
            RESULTS / "engines" / pin.name,
            *(RESULTS / "models").glob("*.nn"),
            *CACHE.glob("*.exe"),
        ]
        for source in candidates:
            if source.is_file() and digest(source) == pin.stem:
                snapshot(source)
                break
    if not pin.is_file() or digest(pin) != pin.stem:
        raise ValueError(f"missing frozen input {pin.name}")
    return pin


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


@contextmanager
def locked(name):
    with (CACHE / (name + ".lock")).open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        yield


@contextmanager
def worker_slots(count, *, selfplay=False):
    """Reserve a PC-wide project budget across concurrent drivers and retries."""
    if not 1 <= count <= 6:
        raise ValueError("worker count outside the six-slot budget")
    while True:
        handles = []
        try:
            for slot in ([6, 7, 8, 9, *range(6)] if selfplay else range(6)):
                file = (CACHE / f"worker-{slot}.lock").open("a+b")
                try:
                    file.seek(0)
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    file.close()
                    if exc.errno not in (errno.EACCES, errno.EDEADLK):
                        raise
                    continue
                handles.append(file)
                if len(handles) == count:
                    break
            if len(handles) == count:
                yield
                return
        finally:
            for file in handles:
                file.close()
        time.sleep(0.5)


def detach(name, command):
    CACHE.mkdir(exist_ok=True)
    with (CACHE / (name + ".log")).open("ab") as log:
        proc = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=log,
            stderr=log,
            stdin=subprocess.DEVNULL,
            close_fds=True,
            creationflags=subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NEW_PROCESS_GROUP,
            env=dict(
                os.environ,
                PYTHONDONTWRITEBYTECODE="1",
                PYTHONUNBUFFERED="1",
                UV_CACHE_DIR="E:/Flagships/_cache/uv",
                CUDA_CACHE_PATH=str(CACHE / "cuda"),
                DOTNET_BUNDLE_EXTRACT_BASE_DIR=str(CACHE / "dotnet"),
            ),
        )
    print(f"{name} PID {proc.pid}, log .cache/{name}.log")


if __name__ == "__main__":
    detach(sys.argv[1], sys.argv[2:])
