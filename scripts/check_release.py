"""Compare the shipping defaults with the exact evaluator and search used in the winning gate."""

import json
import re
import subprocess
from jobs import ENGINE, ROOT, RESULTS, restore_pin, save
from promote import select


def queries(command, options, positions):
    with subprocess.Popen(
        [command], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:

        def send(line):
            print(line, file=proc.stdin, flush=True)

        def read(token):
            seen = []
            for line in proc.stdout:
                line = line.strip()
                seen.append(line)
                if line.split()[:1] == [token]:
                    return seen
            raise RuntimeError("UCI EOF")

        try:
            send("uci")
            read("uciok")
            for opt in options:
                send(opt)
            send("isready")
            read("readyok")
            measured = []
            for fen in positions:
                send("position fen " + fen)
                send("go nodes 1536")
                lines = read("bestmove")
                if any("invalid EvalFile" in line for line in lines):
                    raise ValueError("network load failure")
                iterations = [
                    re.sub(r" time \d+", "", line)
                    for line in lines
                    if line.startswith("info depth ")
                ]
                measured.append(
                    dict(
                        bestmove=lines[-1].split()[1],
                        nodes=lines[-2],
                        iterations=iterations,
                    )
                )
            return measured
        finally:
            send("quit")
            proc.wait(timeout=5)


def check():
    release = json.loads((RESULTS / "champion.json").read_text())
    player, _ = select()
    if release["player"] != player:
        raise ValueError("recorded release is behind the gate decisions")
    gate = release["decisions"][-1]["gate"]
    # The comparison executable contains both search modes. Explicit options select the accepted one.
    plan = json.loads((RESULTS / "matches" / gate / "plan.json").read_text())
    frozen = restore_pin(plan["engines"][1].split("=", 1)[1])
    model = RESULTS / "models" / (player.removesuffix("-q") + ".nn")
    epd = (ROOT / "fixtures/perftsuite.epd").read_text().splitlines()
    positions = [line.split(";")[0].strip() for line in epd[::11]]
    opts = [
        "setoption name EvalFile value " + str(model),
        "setoption name Quiescence value " + str(release["quiescence"]).lower(),
    ]
    expected = queries(frozen, opts, positions)
    actual = queries(ENGINE, [], positions)
    if expected != actual:
        raise ValueError("compiled default differs from the gated player")
    save(
        RESULTS / "release-equivalence.json",
        dict(
            player=player,
            nodes_per_search=1536,
            positions=[
                dict(fen=fen, **line)
                for fen, line in zip(positions, actual, strict=True)
            ],
        ),
    )


if __name__ == "__main__":
    check()
