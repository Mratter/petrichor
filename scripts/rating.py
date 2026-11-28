"""Timed rating gauntlet against reference engines with CCRL Blitz ratings.

    python -B scripts/rating.py play LABEL NET --opponents minimal041 blunder5 ... --pairs 150 --tc 10+0.1
    python -B scripts/rating.py fit LABEL

`play` freezes the engine and network, picks PAIRS random openings from the
suite (fixed seed) and plays each with both colors against every opponent, in
chunks of CHUNK pairs. Every finished chunk is saved with its CPU-load samples,
so a rerun resumes at the first missing chunk. `fit` finds the rating whose
expected score against the listed ratings equals the observed total, and a 95%
interval by resampling opening pairs (both colors of an opening stay together).
"""

import argparse
import csv
import ctypes
import gzip
import json
import math
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs import CACHE, ENGINE, RESULTS, ROOT, digest, locked, save, snapshot, restore_pin  # noqa: E402
from matches import cpu_times, load_since, read_games  # noqa: E402

BOOK = CACHE / "openings.epd"
OPPONENTS = {
    "minimal02": ("minimalchess.exe", "MinimalChess 0.2 64-bit", True),
    "minimal041": ("minimal041.exe", "MinimalChess 0.4.1 64-bit", True),
    "blunder5": ("blunder.exe", "Blunder 5.0.0 64-bit", False),
    "weiss08": ("weiss08.exe", "Weiss 0.8 64-bit", False),
    "blunder8": ("blunder8.exe", "Blunder 8.5.5 64-bit", False),
    "blunder6": ("blunder6.exe", "Blunder 6.1.0 64-bit", False),
    "blunder7": ("blunder7.exe", "Blunder 7.1.0 64-bit", False),
    "minimal06": ("minimal06.exe", "MinimalChess 0.6 64-bit", True),
    "weiss08p": ("weiss08p.exe", "Weiss 0.8 64-bit", False),
    "weiss010": ("weiss010.exe", "Weiss 0.10 64-bit", False),
    "weiss10": ("weiss10.exe", "Weiss 1.0 64-bit", False),
    "weiss11": ("weiss11.exe", "Weiss 1.1 64-bit", False),
}


def ladder():
    with (ROOT / "fixtures/ccrl-blitz-ladder.tsv").open() as f:
        return {r["name"]: r for r in csv.DictReader(f, delimiter="\t")}


def opponent_args(key):
    exe, name, relay = OPPONENTS[key]
    exe = snapshot(CACHE / exe)
    if relay:
        # MinimalChess spells promotions in upper case; the relay lowercases them.
        relay_exe = snapshot(ENGINE)
        return ["-engine", f"cmd={relay_exe}", f"args=relay {exe.as_posix()}", f"name={key}"]
    return ["-engine", f"cmd={exe}", f"name={key}"]


def play(a):
    folder = RESULTS / "v2" / "rating" / a.label
    folder.mkdir(parents=True, exist_ok=True)
    plan_file = folder / "plan.json"
    if plan_file.exists():
        plan = json.loads(plan_file.read_text())
    else:
        exe = snapshot(ENGINE)
        net = a.net if a.net in ("builtin", "material") else snapshot(Path(a.net)).name
        book = BOOK.read_text().splitlines()
        # Every opponent gets its own openings: PAIRS distinct ones each.
        openings = random.Random(a.seed).sample(range(len(book)), a.pairs * len(a.opponents))
        plan = dict(engine=exe.name, net=net, opponents=a.opponents, pairs=a.pairs, chunk=a.chunk, tc=a.tc,
                    seed=a.seed, openings=openings, opening_sha256=digest(BOOK),
                    runner_sha256=digest(CACHE / "fastchess.exe"), concurrency=a.concurrency,
                    adjudication="none")
        save(plan_file, plan)
    book = BOOK.read_text().splitlines()
    work = CACHE / ("rating-" + a.label)
    work.mkdir(exist_ok=True)
    exe = restore_pin(plan["engine"])
    net = plan["net"] if plan["net"] in ("builtin", "material") else str(restore_pin(plan["net"]))
    ours = ["-engine", f"cmd={exe}", "name=engine", f"option.EvalFile={net}", "option.Hash=32"]
    for start in range(0, plan["pairs"], plan["chunk"]):
        for k, opp in enumerate(plan["opponents"]):
            dest = folder / f"{opp}-{start // plan['chunk']:03}.json"
            if dest.exists():
                continue
            own = plan["openings"][k * plan["pairs"]:(k + 1) * plan["pairs"]] if len(plan["openings"]) > plan["pairs"] else plan["openings"]
            chosen = own[start:start + plan["chunk"]]
            (work / "chunk.epd").write_text("\n".join(book[i] for i in chosen) + "\n")
            pgn = work / "games.pgn"
            pgn.unlink(missing_ok=True)
            cmd = [str(CACHE / "fastchess.exe"), *ours, *opponent_args(opp), "-each", f"tc={plan['tc']}",
                   "-openings", "file=chunk.epd", "format=epd", "order=sequential", "-repeat",
                   "-games", "2", "-rounds", str(len(chosen)), "-concurrency", str(plan["concurrency"]),
                   "-pgnout", "file=games.pgn", "notation=uci", "min=true", "-recover"]
            loads, done = [], threading.Event()

            def sample():
                prev = cpu_times()
                while not done.wait(2):
                    now = cpu_times()
                    loads.append(round(load_since(prev, now), 1))
                    prev = now

            sampler = threading.Thread(target=sample)
            sampler.start()
            t0 = time.time()
            proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
            done.set()
            sampler.join()
            log = proc.stdout + proc.stderr
            if proc.returncode or re.search(r"disconnect|illegal move", log, re.I):
                raise SystemExit(f"{opp} chunk failed:\n{log[-3000:]}")
            games = read_games(pgn.read_text())
            if len(games) != 2 * len(chosen):
                raise SystemExit(f"{opp}: expected {2 * len(chosen)} games, got {len(games)}")
            save(dest, dict(opponent=opp, openings=chosen, seconds=round(time.time() - t0),
                            cpu_load_percent=loads, timeouts=len(re.findall(r"loses on time", log)),
                            pgn=pgn.read_text()))
            print(f"{opp} chunk {start // plan['chunk']} done, mean load {statistics.mean(loads or [0]):.1f}%", flush=True)


def outcomes(folder):
    """Per (opponent, opening): our points and games."""
    pairs = []
    for path in sorted(folder.glob("*-*.json")):
        chunk = json.loads(path.read_text())
        games = read_games(chunk["pgn"])
        by_fen = {}
        for tags, _ in games:
            white = tags["White"] == "engine"
            r = tags["Result"]
            pts = 0.5 if r == "1/2-1/2" else float((r == "1-0") == white)
            by_fen.setdefault(tags.get("FEN", ""), []).append(pts)
        for fen, pts in by_fen.items():
            pairs.append((chunk["opponent"], fen, sum(pts), len(pts)))
    return pairs


def solve(pairs, anchors):
    points = sum(p[2] for p in pairs)
    lo, hi = -2000.0, 5000.0
    for _ in range(100):
        mid = (lo + hi) / 2
        expected = sum(n / (1 + 10 ** ((anchors[o] - mid) / 400)) for o, _, _, n in pairs)
        lo, hi = (mid, hi) if expected < points else (lo, mid)
    return (lo + hi) / 2


def fit(a):
    folder = RESULTS / "v2" / "rating" / a.label
    plan = json.loads((folder / "plan.json").read_text())
    rows = ladder()
    anchors = {k: int(rows[OPPONENTS[k][1]]["elo"]) for k in plan["opponents"]}
    pairs = outcomes(folder)
    if not pairs:
        raise SystemExit("no games yet")
    point = solve(pairs, anchors) if 0 < sum(p[2] for p in pairs) < sum(p[3] for p in pairs) else None
    rng = random.Random(1)
    groups = {}
    for p in pairs:
        groups.setdefault(p[0], []).append(p)
    boots = []
    for _ in range(2000):
        sample = [rng.choice(g) for g in groups.values() for _ in g]
        s, n = sum(p[2] for p in sample), sum(p[3] for p in sample)
        if 0 < s < n:
            boots.append(solve(sample, anchors))
    boots.sort()
    per = {}
    loads = []
    timeouts = 0
    for path in sorted(folder.glob("*-*.json")):
        c = json.loads(path.read_text())
        loads += c["cpu_load_percent"]
        timeouts += c["timeouts"]
    for opp, group in groups.items():
        s, n = sum(p[2] for p in group), sum(p[3] for p in group)
        wins = draws = 0
        for path in sorted(folder.glob(f"{opp}-*.json")):
            for tags, _ in read_games(json.loads(path.read_text())["pgn"]):
                white = tags["White"] == "engine"
                if tags["Result"] == "1/2-1/2":
                    draws += 1
                elif (tags["Result"] == "1-0") == white:
                    wins += 1
        per[opp] = dict(name=OPPONENTS[opp][1], ccrl_blitz=anchors[opp], games=n, wins=wins, draws=draws,
                        losses=n - wins - draws, score=round(s / n, 4),
                        performance=round(anchors[opp] + 400 * math.log10(s / (n - s))) if 0 < s < n else None)
    lo95 = boots[int(0.025 * len(boots))] if boots else None
    hi95 = boots[int(0.975 * len(boots)) - 1] if boots else None
    result = dict(label=a.label, tc=plan["tc"], engine=plan["engine"], net=plan["net"],
                  games=sum(p[3] for p in pairs), openings=len({p[1] for p in pairs}),
                  rating=round(point) if point else None,
                  interval95=[round(lo95), round(hi95)] if boots else None,
                  bootstrap_replicas=len(boots), opponents=per,
                  cpu_load_mean=round(statistics.mean(loads), 1) if loads else None,
                  cpu_load_max=max(loads) if loads else None, timeouts=timeouts,
                  scale="CCRL Blitz, edition fetched 2026-11-27 (fixtures/ccrl-blitz-ladder.tsv)")
    save(RESULTS / "v2" / f"rating-{a.label}.json", result)
    print(json.dumps({k: v for k, v in result.items() if k != "opponents"}, indent=1))
    for k, v in per.items():
        print(k, v)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("play")
    q.add_argument("label")
    q.add_argument("net")
    q.add_argument("--opponents", nargs="+", required=True)
    q.add_argument("--pairs", type=int, default=150)
    q.add_argument("--chunk", type=int, default=25)
    q.add_argument("--tc", default="10+0.1")
    q.add_argument("--concurrency", type=int, default=6)
    q.add_argument("--seed", type=int, default=7)
    f = sub.add_parser("fit")
    f.add_argument("label")
    a = p.parse_args()
    if a.cmd == "play":
        with locked("rating-" + a.label):
            play(a)
    else:
        fit(a)


if __name__ == "__main__":
    main()
