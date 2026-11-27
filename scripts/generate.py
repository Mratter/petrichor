"""Each deterministic game is an independent, atomically committed gzip shard."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import time
from zipfile import ZipFile

from jobs import (
    CACHE,
    ENGINE,
    RESULTS,
    digest,
    locked,
    save,
    snapshot,
    restore_pin,
    worker_slots,
)


def release_shards(shards, archive):
    if shards.resolve().parent != CACHE.resolve() or not shards.name.startswith(
        "shards-"
    ):
        raise ValueError("expected project-local working shards")
    with ZipFile(archive) as packed:
        for file in shards.glob("[0-9][0-9][0-9][0-9][0-9].gz"):
            if file.read_bytes() != packed.read(file.name):
                raise ValueError(f"archive differs from {file.name}")
            file.unlink()


def run(args):
    folder = RESULTS / "selfplay" / args.label
    folder.mkdir(parents=True, exist_ok=True)
    model = "material" if args.model == "material" else str(snapshot(Path(args.model)))
    plan = dict(
        label=args.label,
        model="material" if model == "material" else Path(model).stem,
        engine=digest(ENGINE),
        seed=args.seed,
        nodes=args.nodes,
        games=args.games,
    )
    if args.quiescence:
        plan["quiescence"] = True
    manifest = folder / "plan.json"
    if manifest.exists():
        old = json.loads(manifest.read_text())
        # Rebuilding can change the PE timestamp. Resume the pinned executable.
        plan["engine"] = old["engine"]
        if old != plan:
            raise ValueError("run parameters differ from recorded plan")
        engine = CACHE / (old["engine"] + ".exe")
        if not engine.exists() and digest(ENGINE) == old["engine"]:
            snapshot(ENGINE)
        engine = restore_pin(engine)
    else:
        engine = snapshot(ENGINE)
        save(manifest, plan)

    shards = CACHE / ("shards-" + args.label) if args.packed else folder
    shards.mkdir(exist_ok=True)
    if (
        args.packed
        and (folder / "games.zip").exists()
        and (folder / "throughput.json").exists()
    ):
        release_shards(shards, folder / "games.zip")
        return

    def game(index):
        path = shards / f"{index:05}.gz"
        if path.exists():
            return
        start = time.monotonic()
        with worker_slots(1, selfplay=True):
            output = subprocess.check_output(
                [
                    engine,
                    "selfplay",
                    str(args.seed + index),
                    str(args.nodes),
                    model,
                    *(["quiescence"] if args.quiescence else []),
                ],
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ).splitlines()
        if not output[-1].startswith("end "):
            raise ValueError("incomplete game")
        result, reason = output[-1].split()[1:]
        rows = [line.split() for line in output if line.startswith("sample ")]
        data = dict(
            seed=args.seed + index,
            moves=[line[5:] for line in output if line.startswith("move ")],
            samples=[
                [int(ply), int(score), list(map(int, features.split(",")))]
                for _, ply, score, features in rows
            ],
            result=int(result),
            reason=reason,
            seconds=round(time.monotonic() - start, 5),
        )
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(
            gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
        )
        tmp.replace(path)

    start = time.monotonic()
    count = len(list(shards.glob("*.gz")))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for index, _ in enumerate(pool.map(game, range(args.games)), 1):
            if index % 32 == 0:
                print(f"{index}/{args.games}", flush=True)
    files = sorted(shards.glob("*.gz"))
    if len(files) != args.games:
        raise ValueError("incomplete game set")
    samples = sum(len(json.loads(gzip.decompress(path.read_bytes()))["samples"]) for path in files)
    elapsed = time.monotonic() - start
    rate = dict(
        completed_this_run=len(files) - count, seconds=elapsed, workers=args.workers
    )
    if args.packed:
        tmp = folder / "games.tmp"
        with ZipFile(tmp, "w") as archive:
            for shard in sorted(shards.glob("*.gz")):
                archive.write(shard, shard.name)
        tmp.replace(folder / "games.zip")
    if rate["completed_this_run"] or not (folder / "throughput.json").exists():
        save(folder / "throughput.json", rate)
    if args.packed:
        release_shards(shards, folder / "games.zip")
    print(samples, "training samples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("model")
    parser.add_argument("seed", type=int)
    parser.add_argument("games", type=int)
    parser.add_argument("nodes", type=int)
    parser.add_argument("--workers", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--quiescence", action="store_true")
    parser.add_argument("--packed", action="store_true")
    args = parser.parse_args()
    with locked("generate-" + args.label):
        run(args)
