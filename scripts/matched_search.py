"""Compare all network generations with material using the same quiescence search."""

import subprocess
import sys

from jobs import locked

if __name__ == "__main__":
    with locked("matched-search"):
        for index, model in enumerate(("g0", "g1early", "g2", "g3")):
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "scripts/matches.py",
                    f"matched{index}",
                    model + "-q",
                    "material-q",
                    "--pairs",
                    "40",
                    "--seed",
                    "79231",
                ],
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
