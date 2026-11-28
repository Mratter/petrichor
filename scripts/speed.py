"""Nodes per second and depth reached, old release against the new engine.

Both play `go movetime` on the same positions through UCI: the seven standard
perft positions and the first openings of the suite. Engines alternate after
each position so that load changes hit both. CPU load is sampled throughout.

    python -B scripts/speed.py LABEL --movetime 1000
"""

import argparse
import ctypes
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs import CACHE, ENGINE, RESULTS, ROOT, save, snapshot, restore_pin  # noqa: E402
from matches import cpu_times, load_since  # noqa: E402

OLD = "13cbfefaf045968da07cd3bbfbcf740f8e1b56aec03095f996d3162a4cc07573.exe"


class Uci:
    def __init__(self, exe, options):
        self.p = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        self.send("uci", *[f"setoption name {k} value {v}" for k, v in options.items()])
        self.until("uciok")
        self.send("isready")
        self.until("readyok")

    def send(self, *lines):
        print(*lines, sep="\n", file=self.p.stdin, flush=True)

    def until(self, prefix):
        lines = []
        for line in self.p.stdout:
            lines.append(line.strip())
            if line.startswith(prefix):
                return lines
        raise RuntimeError("engine exited")

    def go(self, fen, ms):
        self.send("ucinewgame", "isready")
        self.until("readyok")
        start = time.perf_counter()
        self.send(f"position fen {fen}", f"go movetime {ms}")
        lines = self.until("bestmove")
        wall = round((time.perf_counter() - start) * 1000)
        infos = [l.split() for l in lines if l.startswith("info depth")]
        last = infos[-1]
        get = lambda key: int(last[last.index(key) + 1])
        nodes = [int(l.split()[2]) for l in lines if l.startswith("info nodes")]
        # Wall time from go to bestmove, and the final node count.
        return dict(depth=get("depth"), nodes=nodes[-1] if nodes else get("nodes"), ms=wall)

    def close(self):
        self.send("quit")
        self.p.wait(10)


def positions(count):
    rows = [line.split("\t")[1] for line in (ROOT / "fixtures/perft.tsv").read_text().splitlines()[1:]]
    book = (CACHE / "openings.epd").read_text().splitlines()[:count]
    return rows + [" ".join(line.split()[:4]) + " 0 1" for line in book]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("--movetime", type=int, default=1000)
    p.add_argument("--openings", type=int, default=13)
    p.add_argument("--net", default="builtin")
    a = p.parse_args()
    old = Uci(restore_pin(OLD), {"Quiescence": "true"})
    new_exe = snapshot(ENGINE)
    new = Uci(new_exe, {"EvalFile": a.net if a.net == "builtin" else str(Path(a.net).resolve())})
    rows = []
    before = cpu_times()
    loads = []
    for fen in positions(a.openings):
        row = dict(fen=fen)
        for name, engine in [("old", old), ("new", new)]:
            t = cpu_times()
            row[name] = engine.go(fen, a.movetime)
            loads.append(round(load_since(t, cpu_times()), 1))
        rows.append(row)
        print(row, flush=True)
    old.close()
    new.close()
    summary = {}
    for name in ("old", "new"):
        nodes = sum(r[name]["nodes"] for r in rows)
        ms = sum(r[name]["ms"] for r in rows)
        summary[name] = dict(nps=round(nodes * 1000 / ms), mean_depth=round(statistics.mean(r[name]["depth"] for r in rows), 2),
                             median_depth=statistics.median(r[name]["depth"] for r in rows))
    save(RESULTS / "v2" / f"{a.label}.json", dict(movetime_ms=a.movetime, old_engine=OLD, new_engine=new_exe.name,
                                                  new_net=a.net, cpu_load_percent=loads, summary=summary, positions=rows))
    print(summary)


if __name__ == "__main__":
    main()
