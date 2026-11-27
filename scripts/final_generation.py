"""Resume the last planned generation, including its independent matches."""

import argparse
import subprocess
import sys
import time
from generation_trial import trial
from jobs import RESULTS, locked


def run(torch_python):
    for dataset in ("tactical1", "learned2"):
        folder = RESULTS / "selfplay" / dataset
        while not (folder / "throughput.json").exists():
            time.sleep(10)
    if not (RESULTS / "models/g3.json").exists():
        subprocess.run(
            [
                torch_python,
                "-B",
                "scripts/train.py",
                "g3",
                "g2",
                "bootstrap",
                "tactical1",
                "learned2",
                "--epochs",
                "4",
                "--seed",
                "12803",
            ],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    subprocess.run(
        [sys.executable, "-B", "scripts/export_float.py", "g3", "g3"],
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    with locked("trial-g3"):
        trial("g3", "g2", 33003)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("torch_python")
    args = p.parse_args()
    with locked("final-generation"):
        run(args.torch_python)
