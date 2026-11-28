"""Gate each search addition in turn by SPRT at fixed nodes.

Starting from plain iterative-deepening alpha-beta with a capture search,
each feature bit is added to the accepted set and tested against the set
without it. A rejected or inconclusive feature stays off for later tests.

    python -B scripts/search_gates.py NETWORK --nodes 20000
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs import RESULTS, save  # noqa: E402

FEATURES = [("tt", 1), ("ordering", 2), ("pvs", 4), ("null-move", 8), ("lmr", 16),
            ("see", 32), ("check-extension", 64), ("pruning", 128)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("net")
    p.add_argument("--nodes", type=int, default=20000)
    p.add_argument("--exe", default="current")
    a = p.parse_args()
    accepted = 0
    summary = []
    for name, bit in FEATURES:
        label = f"search-{name}"
        cand, base = accepted | bit, accepted
        subprocess.run([sys.executable, "-B", str(Path(__file__).parent / "sprt.py"), label,
                        f"{name}={a.exe}:{a.net}:{cand}", f"without={a.exe}:{a.net}:{base}",
                        "--nodes", str(a.nodes)], check=True)
        decision = json.loads((RESULTS / "v2" / "sprt" / label / "decision.json").read_text())
        if decision["decision"] == "accept":
            accepted = cand
        summary.append(dict(feature=name, bit=bit, candidate=cand, baseline=base, **decision))
        save(RESULTS / "v2" / "search-gates.json", dict(nodes=a.nodes, accepted_mask=accepted, tests=summary))
        print(name, decision["decision"], "accepted mask", accepted, flush=True)


if __name__ == "__main__":
    main()
