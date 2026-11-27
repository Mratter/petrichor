"""Run paired Fastchess games. Each run freezes the competitors and opening schedule."""

import argparse
import ctypes
import gzip
import json
import os
import random
import re
import statistics
import subprocess
import time

from jobs import (
    CACHE,
    RESULTS,
    digest,
    locked,
    save,
    snapshot,
    restore_pin,
    worker_slots,
)

EXTERNAL = {
    "minimal041": "minimal041.exe",
    "minimal02": "minimalchess.exe",
    "blunder5": "blunder.exe",
    "blunder8": "blunder8.exe",
    "weiss07": "weiss.exe",
    "weiss08": "weiss08.exe",
}
BOOK = CACHE / "openings.epd"


def cpu_times():
    idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
    if not ctypes.windll.kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        raise OSError("GetSystemTimes")
    return idle.value, kernel.value + user.value


def load_since(prev, now):
    return 100 * (1 - (now[0] - prev[0]) / max(1, now[1] - prev[1]))


def engine_args(label):
    frozen = restore_pin(
        "13cbfefaf045968da07cd3bbfbcf740f8e1b56aec03095f996d3162a4cc07573.exe"
    )
    exe = snapshot(CACHE / EXTERNAL[label]) if label in EXTERNAL else frozen
    args = ["-engine", f"cmd={exe}", f"name={label}"]
    if label.startswith("minimal"):
        relay = frozen
        args = ["-engine", f"cmd={relay}", f"args=relay {exe}", f"name={label}"]
    if label.endswith("-q"):
        label = label[:-2]
        args.append("option.Quiescence=true")
    if label not in EXTERNAL and label != "material":
        args.append(f"option.EvalFile={snapshot(RESULTS / 'models' / (label + '.nn'))}")
    return args


def read_games(text):
    games = []
    for block in re.split(r"(?=^\[Event )", text, flags=re.M):
        if not block.strip():
            continue
        tags = dict(re.findall(r'^\[(\w+) "(.*)"\]', block, re.M))
        body = re.sub(r"^\[.*\]", "", block, flags=re.M).split()
        if (
            not body
            or body[-1] != tags.get("Result")
            or body[-1] not in {"1-0", "1/2-1/2", "0-1"}
        ):
            raise ValueError("incomplete PGN")
        games.append((tags, body))
    return games


def repair_pgn(work):
    config = work / "config.json"
    state = json.loads(config.read_text())
    count = sum(s["wins"] + s["losses"] + s["draws"] for s in state["stats"].values())
    # Keep exactly the complete pairs included in Fastchess's checkpoint.
    file = work / "games.pgn"
    blocks = re.findall(
        r"^\[Event .*?(?=^\[Event |\Z)",
        file.read_text() if file.exists() else "",
        re.S | re.M,
    )
    if count % 2 or len(blocks) < count:
        raise ValueError("inconsistent match checkpoint")
    file.write_text("".join(blocks[:count]))


def run(args, single_pair=False):
    folder = RESULTS / "matches" / args.label
    folder.mkdir(parents=True, exist_ok=True)
    work = CACHE / ("match-" + args.label)
    work.mkdir(exist_ok=True)
    book = BOOK.read_text().splitlines()
    selected = random.Random(args.seed).sample(range(len(book)), args.pairs)
    plan = dict(
        candidate=args.candidate,
        opponent=args.opponent,
        pairs=args.pairs,
        seed=args.seed,
        nodes=None if args.tc else args.nodes,
        tc=args.tc,
        opening_sha256=digest(BOOK),
        runner_sha256=digest(CACHE / "fastchess.exe"),
        sprt=args.sprt,
        cpu_max_mean=30 if args.tc else None,
        cpu_max_sample=55 if args.tc else None,
    )
    manifest = folder / "plan.json"
    if manifest.exists():
        stored = json.loads(manifest.read_text())
        commands = stored.pop("engines")
        if stored != plan:
            raise ValueError("match parameters changed")
    else:
        commands = engine_args(args.candidate) + engine_args(args.opponent)
        save(manifest, dict(**plan, engines=commands))
    local = []
    for arg in commands:
        if arg.startswith(("cmd=", "option.EvalFile=")):
            key, value = arg.split("=", 1)
            arg = f"{key}={restore_pin(value)}"
        elif arg.startswith("args=relay "):
            arg = "args=relay " + restore_pin(arg[11:]).as_posix()
        local.append(arg)
    commands = local
    base = [
        str(CACHE / "fastchess.exe"),
        *commands,
        "-each",
        "tc=" + (args.tc or "inf"),
    ]
    if not args.tc:
        base.append(f"nodes={args.nodes}")
    base += [
        "-repeat",
        "-concurrency",
        "1",
        "-openings",
        "file=selected.epd",
        "format=epd",
        "order=sequential",
        "-pgnout",
        "file=games.pgn",
        "notation=uci",
        "min=true",
        "-autosaveinterval",
        "2",
        "-srand",
        str(args.seed),
    ]
    env = dict(os.environ, DOTNET_BUNDLE_EXTRACT_BASE_DIR=str(CACHE / "dotnet"))
    if args.sprt:
        if (folder / "decision.json").exists():
            return
        (work / "selected.epd").write_text("\n".join(book[i] for i in selected) + "\n")
        config = work / "config.json"
        command = [
            *base,
            "-rounds",
            str(args.pairs),
            "-sprt",
            "elo0=0",
            f"elo1={args.sprt}",
            "alpha=0.05",
            "beta=0.05",
            "model=logistic",
        ]
        if config.exists():
            repair_pgn(work)
            command = [base[0], "-config", "file=config.json"]
        with worker_slots(2):
            proc = subprocess.run(
                command,
                cwd=work,
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW,
                capture_output=True,
                text=True,
            )
        transcript = proc.stdout + proc.stderr
        with (work / "runner.log").open("a") as out:
            out.write(transcript)
        proc.check_returncode()
        games = read_games((work / "games.pgn").read_text())
        if (
            not games
            or len(games) % 2
            or re.search(r"disconnect|illegal move|stalls", transcript, re.I)
        ):
            raise ValueError("invalid gate games")
        lines = re.findall(r"LLR: ([-+.\d]+).*?\(([-+.\d]+), ([-+.\d]+)\)", transcript)
        llr, low, high = map(float, lines[-1])
        # Fastchess prints its decision at full internal precision, LLR rounded.
        h1 = "H1 was accepted" in transcript
        h0 = "H0 was accepted" in transcript
        decision = "accept" if h1 else "reject" if h0 else "inconclusive"
        if decision == "inconclusive" and len(games) != 2 * args.pairs:
            raise ValueError("unrecognized Fastchess decision: " + transcript[-1500:])
        (folder / "games.pgn.gz").write_bytes(
            gzip.compress((work / "games.pgn").read_bytes(), mtime=0)
        )
        (folder / "runner.txt").write_text(transcript)
        save(
            folder / "decision.json",
            dict(games=len(games), llr=llr, lo=low, hi=high, decision=decision),
        )
        print(decision, len(games), llr)
        return

    for pair, index in enumerate(selected):
        dest = folder / f"{pair:04}.json"
        if dest.exists():
            continue
        with worker_slots(2):
            if args.tc:
                a = cpu_times()
                time.sleep(2)
                if load_since(a, cpu_times()) > plan["cpu_max_mean"]:
                    time.sleep(8)
                    return False
            (work / "selected.epd").write_text(book[index] + "\n")
            pgn = work / "games.pgn"
            if pgn.exists():
                pgn.unlink()
            command = [
                arg.replace("\\", "/") if arg.startswith("args=") else arg
                for arg in base
            ] + ["-rounds", "1"]
            previous = cpu_times()
            with (work / "latest.log").open("w") as log:
                proc = subprocess.Popen(
                    command,
                    cwd=work,
                    env=env,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                loads = []
                while True:
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        pass
                    now = cpu_times()
                    loads.append(round(load_since(previous, now), 2))
                    previous = now
                    if proc.poll() is not None:
                        break
        log = (work / "latest.log").read_text()
        if proc.returncode or re.search(r"disconnect|illegal move|stalls", log, re.I):
            raise RuntimeError(log)
        games = read_games(pgn.read_text())
        if (
            len(games) != 2
            or games[0][0]["FEN"] != games[1][0]["FEN"]
            or games[0][0]["White"] != games[1][0]["Black"]
        ):
            raise ValueError("opening pair mismatch")
        if args.tc and (
            statistics.mean(loads) > plan["cpu_max_mean"]
            or max(loads) > plan["cpu_max_sample"]
        ):
            with (work / "discarded.ndjson").open("a") as out:
                print(json.dumps(dict(pair=pair, loads=loads)), file=out)
            return False
        save(
            dest,
            dict(
                opening_index=index,
                load=loads if args.tc else None,
                pgn=pgn.read_text(),
                runner=log,
            ),
        )
        print(f"{args.label}: pair {pair + 1}/{args.pairs}", flush=True)
        if single_pair:
            return True
    return True


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("label", "candidate", "opponent"):
        p.add_argument(arg)
    p.add_argument("--nodes", type=int, default=512)
    p.add_argument("--tc")
    p.add_argument("--pairs", type=int, default=32)
    p.add_argument("--seed", type=int, default=79231)
    p.add_argument("--sprt", type=int)
    args = p.parse_args()
    if args.tc and args.sprt:
        p.error("use nodes for SPRT")
    with locked("match-" + args.label):
        while run(args) is False:
            pass
