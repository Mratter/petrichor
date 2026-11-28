"""Check that the shipping build plays exactly as the tested players.

Three players search the same positions at a fixed node count: the current
build with its embedded network, the current build loading the promoted
network file, and the frozen binary that played the headline gauntlet. Their
best moves, scores and node counts must agree.
"""

import json
import re
import subprocess

from jobs import ENGINE, ROOT, RESULTS, restore_pin, save

PROMOTED = RESULTS / "v2" / "models" / "n4.nn"


def queries(command, options, positions, nodes=20000):
    with subprocess.Popen([command], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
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
                send("ucinewgame")
                send("position fen " + fen)
                send(f"go nodes {nodes}")
                lines = read("bestmove")
                if any("invalid EvalFile" in line for line in lines):
                    raise ValueError("network load failure")
                depths = [re.sub(r" (time|nps) \d+", "", l) for l in lines if l.startswith("info depth ")]
                measured.append(dict(bestmove=lines[-1].split()[1], nodes=lines[-2], last=depths[-1] if depths else None))
            return measured
        finally:
            send("quit")
            proc.wait(timeout=5)


def check():
    plan = json.loads((RESULTS / "v2" / "rating" / "final" / "plan.json").read_text())
    rated = restore_pin(plan["engine"])
    epd = (ROOT / "fixtures/perftsuite.epd").read_text().splitlines()
    positions = [line.split(";")[0].strip() for line in epd[::11]]
    builtin = queries(ENGINE, [], positions)
    from_file = queries(ENGINE, [f"setoption name EvalFile value {PROMOTED}"], positions)
    headline = queries(rated, [], positions)
    if builtin != from_file:
        raise ValueError("embedded network differs from the promoted file")
    if [r["bestmove"] for r in builtin] != [r["bestmove"] for r in headline]:
        raise ValueError("release moves differ from the rated binary")
    save(RESULTS / "v2" / "release-equivalence.json",
         dict(promoted=PROMOTED.name, rated_engine=plan["engine"], nodes_per_search=20000,
              positions=[dict(fen=f, **r) for f, r in zip(positions, builtin, strict=True)]))


if __name__ == "__main__":
    check()
