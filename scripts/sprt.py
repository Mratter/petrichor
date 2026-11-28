"""Sequential test between two configurations of the bitboard engine at fixed nodes.

Each side is NAME=EXE_OR_current:EVAL:FEATURES. The binaries and networks are
frozen by hash first. Fastchess plays both colors of each random opening from
the opening suite, and stops at the first SPRT decision or the game cap. The
PGN, the runner transcript and the decision go to results/v2/sprt/LABEL/.

    python -B scripts/sprt.py LABEL new=current:results/v2/models/n1.nn:255 old=current:...:127 --nodes 20000
"""

import argparse
import gzip
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs import CACHE, ENGINE, RESULTS, ROOT, digest, locked, save, snapshot, restore_pin  # noqa: E402

BOOK = CACHE / "openings.epd"


def freeze(spec):
    name, rest = spec.split("=", 1)
    exe, net, features = rest.rsplit(":", 2)
    exe = snapshot(ENGINE if exe == "current" else Path(exe))
    net = net if net in ("material", "builtin") else snapshot(Path(net)).name
    return dict(name=name, exe=exe.name, net=net, features=int(features))


def engine_args(side):
    exe = restore_pin(side["exe"])
    net = side["net"] if side["net"] in ("material", "builtin") else str(restore_pin(side["net"]))
    return ["-engine", f"cmd={exe}", f"name={side['name']}", f"option.EvalFile={net}",
            f"option.SearchFeatures={side['features']}", "option.Hash=16"]


def parse(transcript):
    llr = re.findall(r"LLR: ([-+.\d]+) (?:\([-+.\d]+%\) )?\(([-+.\d]+), ([-+.\d]+)\)", transcript)
    games = re.findall(r"Games: (\d+), Wins: (\d+), Losses: (\d+), Draws: (\d+)", transcript)
    elo = re.findall(r"(?<!n)Elo: ([-+.\w]+) \+/- ([-+.\w]+)", transcript)
    out = {}
    if llr:
        out.update(llr=float(llr[-1][0]), lower=float(llr[-1][1]), upper=float(llr[-1][2]))
    if games:
        g, w, l, d = map(int, games[-1])
        out.update(games=g, wins=w, losses=l, draws=d)
    if elo:
        out.update(elo=elo[-1][0], elo_error=elo[-1][1])
    out["decision"] = ("accept" if "H1 was accepted" in transcript else
                       "reject" if "H0 was accepted" in transcript else "inconclusive")
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("candidate")
    p.add_argument("baseline")
    p.add_argument("--nodes", type=int, default=20000)
    p.add_argument("--elo0", type=float, default=0)
    p.add_argument("--elo1", type=float, default=10)
    p.add_argument("--max-games", type=int, default=6000)
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--seed", type=int, default=20261127)
    p.add_argument("--fixed", action="store_true", help="play max-games without a sequential stop")
    a = p.parse_args()
    folder = RESULTS / "v2" / "sprt" / a.label
    folder.mkdir(parents=True, exist_ok=True)
    work = CACHE / ("sprt-" + a.label)
    work.mkdir(exist_ok=True)
    with locked("sprt-" + a.label):
        if (folder / "decision.json").exists():
            print(json.loads((folder / "decision.json").read_text()))
            return
        plan_file = folder / "plan.json"
        if plan_file.exists():
            plan = json.loads(plan_file.read_text())
        else:
            plan = dict(candidate=freeze(a.candidate), baseline=freeze(a.baseline), nodes=a.nodes,
                        elo0=a.elo0, elo1=a.elo1, alpha=0.05, beta=0.05, max_games=a.max_games,
                        seed=a.seed, fixed=a.fixed, opening_sha256=digest(BOOK), runner_sha256=digest(CACHE / "fastchess.exe"),
                        adjudication="draw after move 40 when |score| <= 10 cp for 8 moves; resign at 1000 cp for 4 moves")
            save(plan_file, plan)
        cmd = [str(CACHE / "fastchess.exe"), *engine_args(plan["candidate"]), *engine_args(plan["baseline"]),
               "-each", "tc=inf", f"nodes={plan['nodes']}",
               "-openings", f"file={BOOK}", "format=epd", "order=random",
               "-srand", str(plan["seed"]), "-repeat", "-games", "2", "-rounds", str(plan["max_games"] // 2),
               "-concurrency", str(a.concurrency),
               *([] if plan.get("fixed") else ["-sprt", f"elo0={plan['elo0']}", f"elo1={plan['elo1']}", "alpha=0.05", "beta=0.05", "model=normalized"]),
               "-draw", "movenumber=40", "movecount=8", "score=10",
               "-resign", "movecount=4", "score=1000",
               "-pgnout", "file=games.pgn", "notation=uci", "min=true",
               "-ratinginterval", "50"]
        if (work / "games.pgn").exists():
            (work / "games.pgn").unlink()
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
        transcript = proc.stdout + proc.stderr
        (folder / "runner.txt").write_text(transcript)
        if proc.returncode or re.search(r"disconnect|illegal move|stall", transcript, re.I):
            raise SystemExit("match failed:\n" + transcript[-2000:])
        (folder / "games.pgn.gz").write_bytes(gzip.compress((work / "games.pgn").read_bytes(), mtime=0))
        decision = parse(transcript)
        save(folder / "decision.json", decision)
        print(decision)


def reparse(label):
    folder = RESULTS / "v2" / "sprt" / label
    save(folder / "decision.json", parse((folder / "runner.txt").read_text()))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--reparse"]:
        for label in sys.argv[2:]:
            reparse(label)
    else:
        main()
