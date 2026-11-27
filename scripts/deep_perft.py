"""Resume published perft counts under a per-position node ceiling, one CPU worker."""
import argparse
import hashlib
import json
import msvcrt
from pathlib import Path
import shutil
import subprocess
import time

from assets import CACHE, ROOT
from check import ENGINE, fixtures


def write_checkpoint(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    tmp.replace(path)


def fingerprint():
    sha = hashlib.sha256()
    for name in ["src/board.rs","src/main.rs","fixtures/perft.tsv","scripts/deep_perft.py",
                 "Cargo.toml", "Cargo.lock", "rust-toolchain.toml"]:
        sha.update(name.encode() + b"\0" + (ROOT / name).read_bytes().replace(b"\r\n", b"\n"))
    return sha.hexdigest()


def checked_rows(state):
    rows = []
    for job in state["jobs"].values():
        if job["complete"]:
            total = sum(job["branches"].values())
            if total != job["expected"]:
                raise ValueError(f"checkpoint count mismatch for {job['position']}")
            rows.append({**job, "actual": total})
    return rows


def run(ceiling):
    with ENGINE.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    binary = CACHE / f"perft-{digest}.exe"
    if not binary.exists():
        shutil.copyfile(ENGINE, binary)
    if hashlib.sha256(binary.read_bytes()).hexdigest() != digest:
        raise ValueError("cached binary has changed")
    checkpoint = CACHE / ("perft-" + digest + ".json")
    source = fingerprint()
    state = json.loads(checkpoint.read_text()) if checkpoint.exists() else {
        "source_sha256": source, "engine_sha256": digest, "jobs": {}}
    if state["source_sha256"] != source:
        # A script-only change can leave the binary identical.
        checkpoint = CACHE / f"perft-{digest}-{source}.json"
        state = json.loads(checkpoint.read_text()) if checkpoint.exists() else {
            "source_sha256": source, "engine_sha256": digest, "jobs": {}}
    todo = sorted((n, name, fen, depth) for name, fen, counts in fixtures()
                  for depth, n in enumerate(counts, 1) if depth >= 5 and n <= ceiling)
    for expected, name, fen, depth in todo:
        job = state["jobs"].setdefault(f"{name}-{depth}", {
            "position": name, "depth": depth, "expected": expected,
            "branches": {}, "complete": False, "elapsed_worker_seconds": 0.0})
        if job["complete"]:
            continue
        args = [binary, "divide", str(depth), fen, *job["branches"]]
        last = time.monotonic()
        with subprocess.Popen(args, text=True, stdout=subprocess.PIPE) as process:
            try:
                for line in process.stdout:
                    move, count = line.split()
                    if move in job["branches"]:
                        raise ValueError(f"duplicate root move {move}")
                    job["branches"][move] = int(count)
                    now = time.monotonic()
                    job["elapsed_worker_seconds"] += round(now - last, 3)
                    last = now
                    write_checkpoint(checkpoint, state)
            except BaseException:
                process.kill()
                raise
            if process.wait():
                raise RuntimeError("perft subprocess failed")
        total = sum(job["branches"].values())
        if total != expected:
            raise ValueError(f"{name} depth {depth}: expected {expected}, counted {total}")
        job["complete"] = True
        write_checkpoint(checkpoint, state)
        print(f"{name} depth {depth} matched {total}", flush=True)
    print("Finished the selected node ceiling.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-nodes", type=int, default=10_000_000_000)
    args = parser.parse_args()
    CACHE.mkdir(exist_ok=True)
    with (CACHE / "deep-perft.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        run(args.max_nodes)
