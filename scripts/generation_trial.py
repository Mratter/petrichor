"""Freeze the gate before playing, then measure the candidate on independent openings."""

import argparse
import subprocess
import sys
import time
from jobs import RESULTS, locked


def trial(model, previous, seed):
    while not (RESULTS / "models" / (model + ".json")).exists():
        time.sleep(10)
    idx = model.removeprefix("g")
    tests = [
        (
            f"gate{idx}",
            model + "-q",
            previous + "-q",
            ["--pairs", "1024", "--sprt", "35", "--seed", str(seed)],
        ),
        (f"curve{idx}", model, "material", ["--pairs", "40"]),
        (f"curve{idx}q", model + "-q", "material", ["--pairs", "40"]),
        (
            f"delta{idx}",
            model + "-q",
            previous + "-q",
            ["--pairs", "40", "--seed", str(seed + 1000)],
        ),
    ]
    for label, a, b, options in tests:
        print(label, a, b, flush=True)
        subprocess.run(
            [sys.executable, "-B", "scripts/matches.py", label, a, b, *options],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("previous")
    p.add_argument("seed", type=int)
    args = p.parse_args()
    with locked("trial-" + args.model):
        trial(args.model, args.previous, args.seed)
