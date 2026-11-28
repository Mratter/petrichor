"""Run (or resume) a self-play data job with the bitboard engine.

The engine binary and network are frozen by content hash in .cache, so a
rebuild cannot change a running or resumed job. The plan is written once; a
resume with different parameters is refused. Chunks are written atomically by
the engine, so rerunning the same command continues where it stopped.

    python -B scripts/selfplay.py LABEL NET --nodes 5000 --chunks 400 --games 64 --threads 6
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs import CACHE, ENGINE, ROOT, digest, locked, save, snapshot, restore_pin  # noqa: E402

DATA = ROOT / "data"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("net", help="material, or a path to a CHESSN02 network")
    p.add_argument("--nodes", type=int, default=5000)
    p.add_argument("--chunks", type=int, default=400)
    p.add_argument("--games", type=int, default=64)
    p.add_argument("--threads", type=int, default=6)
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    if not 1 <= a.threads <= 8:
        p.error("the project budget is eight threads")
    out = DATA / a.label
    out.mkdir(parents=True, exist_ok=True)
    plan_file = out / "plan.json"
    with locked("selfplay-" + a.label):
        if plan_file.exists():
            plan = json.loads(plan_file.read_text())
            engine = restore_pin(plan["engine"] + ".exe")
            net = "material" if plan["net"] == "material" else str(restore_pin(plan["net"] + ".nn"))
            for key in ("nodes", "chunks", "games", "seed"):
                if plan[key] != getattr(a, key):
                    raise SystemExit(f"plan mismatch on {key}: {plan[key]} != {getattr(a, key)}")
        else:
            engine = snapshot(ENGINE)
            net = "material" if a.net == "material" else str(snapshot(Path(a.net)))
            plan = dict(label=a.label, engine=engine.stem,
                        net="material" if a.net == "material" else Path(net).stem,
                        net_source=a.net, nodes=a.nodes, chunks=a.chunks, games=a.games, seed=a.seed)
            save(plan_file, plan)
        cmd = [str(engine), "datagen", "--net", net, "--out", str(out), "--nodes", str(a.nodes),
               "--chunks", str(a.chunks), "--games", str(a.games), "--threads", str(a.threads),
               "--seed", str(a.seed)]
        print(" ".join(cmd), flush=True)
        subprocess.run(cmd, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        print("complete", flush=True)


if __name__ == "__main__":
    main()
