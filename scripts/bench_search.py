"""Alternate frozen UCI binaries on identical fixed-node positions, after warmup."""
import argparse
import json
import statistics
import subprocess
import time
from pathlib import Path

from jobs import ENGINE, RESULTS, ROOT, save, snapshot


def measure(engine, positions, nodes, mask=None):
    with subprocess.Popen([engine], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as p:
        def query(lines, until):
            print(*lines, sep="\n", file=p.stdin, flush=True)
            reply = []
            for line in p.stdout:
                reply.append(line.strip())
                if line.startswith(until):
                    return reply
            raise RuntimeError("UCI EOF")
        query(["uci"], "uciok")
        opts = [] if mask is None else [f"setoption name SearchFeatures value {mask}"]
        query(opts + ["isready"], "readyok")
        rows = []
        for fen in [positions[0], *positions]:
            start = time.perf_counter()
            reply = query(["position fen " + fen, f"go nodes {nodes}"], "bestmove")
            elapsed = time.perf_counter() - start
            visited = int(next(s for s in reply if s.startswith("info nodes ")).split()[2])
            rows.append(dict(fen=fen, nodes=visited, seconds=elapsed, bestmove=reply[-1].split()[1]))
        print("quit", file=p.stdin, flush=True)
        p.wait(5)
    return rows[1:]


def main(args):
    positions = [s.split(";")[0].strip() for s in
                 (ROOT / "fixtures/perftsuite.epd").read_text().splitlines()[::20]]
    sides = [(snapshot(Path(args.before)), None), (snapshot(ENGINE), args.mask)]
    records = [[], []]
    for order in [(0, 1), (1, 0), (0, 1)]:
        for i in order:
            exe, mask = sides[i]
            records[i].append(measure(exe, positions, args.nodes, mask))
    summary = []
    for (exe, mask), runs in zip(sides, records):
        rates = [sum(r["nodes"] for r in trial)/sum(r["seconds"] for r in trial) for trial in runs]
        summary.append(dict(engine=exe.stem, mask=mask, median_nps=round(statistics.median(rates)), runs=runs))
    save(RESULTS / (args.label + ".json"), summary)
    print([row["median_nps"] for row in summary])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("before")
    p.add_argument("--nodes", type=int, default=32768)
    p.add_argument("--mask", type=int)
    main(p.parse_args())
