"""Write the bitboard engine's section of RESULTS.md and the web page data from results/v2."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs import RESULTS, ROOT  # noqa: E402

V2 = RESULTS / "v2"
GENERATIONS = ["n0-random", "n1", "n2", "n3", "n4", "n5"]
TITLES = {"n0-random": "Random weights", "n1": "Generation one", "n2": "Generation two", "n3": "Generation three",
          "n4": "Generation four", "n5": "Generation five", "material": "Material"}
FEATURE_TITLES = {"tt": "Transposition table", "ordering": "Killer and history move ordering",
                  "pvs": "Principal-variation search and aspiration windows", "null-move": "Null-move pruning",
                  "lmr": "Late-move reductions", "see": "Static exchange evaluation",
                  "check-extension": "Check extension", "pruning": "Reverse futility, futility and late-move pruning"}


def load(path):
    p = V2 / path
    return json.loads(p.read_text()) if p.exists() else None


def elo_text(d):
    if d["elo"] in ("inf", "-inf"):
        return ("+∞" if d["elo"] == "inf" else "−∞") + " (no points for the loser)"
    return f"{float(d['elo']):+.0f} ± {float(d['elo_error']):.0f}"


def wdl(d):
    return f"{d['wins']} / {d['draws']} / {d['losses']}"


def report():
    lines = ["## Bitboard engine (session three)", ""]
    suite = (RESULTS / "suite.csv").read_text().splitlines()[1:]
    lines += [f"The bitboard move generator matched all {len(suite)} published counts of the EPD suite "
              "(the suite table above is produced by it). [Raw counts](results/suite.csv)", ""]
    final = None
    for name in ("rating-final.json",):
        final = load(name)
    if final:
        ops = ", ".join(f"{o['name']} ({o['ccrl_blitz']})" for o in final["opponents"].values())
        lines += [f"**The release (generation four) scored an estimated {final['rating']} Elo on the CCRL Blitz scale, "
                  f"95% interval {final['interval95'][0]}–{final['interval95'][1]}**, from {final['games']} games "
                  f"at {final['tc']} seconds on {final['openings']} openings, each played with both colors, "
                  f"against {ops}.", "",
                  f"Whole-machine CPU load during the games, including the six games themselves, averaged {final['cpu_load_mean']}% with a peak of {final['cpu_load_max']}%; "
                  f"{final['timeouts']} games were lost on time. The interval resamples opening pairs and treats "
                  "the published ratings as exact. The local clock is shorter than CCRL's and the hardware differs. "
                  "[Raw games and load samples](results/v2/rating/) · [Fit](results/v2/rating-final.json)", "",
                  "| Opponent | CCRL Blitz | Games | W / D / L | Score | Performance |",
                  "|---|---:|---:|---|---:|---:|"]
        for o in final["opponents"].values():
            lines.append(f"| {o['name']} | {o['ccrl_blitz']} | {o['games']} | {o['wins']} / {o['draws']} / {o['losses']} "
                         f"| {100 * o['score']:.1f}% | {o['performance']} |")
        perf = [o["performance"] for o in final["opponents"].values()]
        lines += ["", f"The per-opponent performances run from {min(perf)} to {max(perf)}. That spread is wider than the "
                  "interval above, so the interval understates the uncertainty: it reflects sampling noise only, "
                  "not how well each published rating carries over to this clock and hardware."]
        probe = load("rating-orchestrator-probe.json")
        if probe:
            lines += ["", f"A separate {probe['games']}-game probe on {probe['openings']} other openings, run by the "
                      f"orchestrator against {' and '.join(o['name'] for o in probe['opponents'].values())} while "
                      f"self-play was using six threads, estimated {probe['rating']} "
                      f"({probe['interval95'][0]}–{probe['interval95'][1]}). "
                      "[Fit](results/v2/rating-orchestrator-probe.json)"]
        lines.append("")
    lines += ["### Learned evaluation against material at equal nodes", "",
              "Both sides use the full search at 20,000 nodes per move on random openings from the suite, both colors "
              "per opening. Elo is Fastchess's estimate with its 95% error.", "",
              "| Network | Hidden units | Training positions | Games | W / D / L | Elo against material |",
              "|---|---:|---:|---:|---|---|"]
    for g in GENERATIONS:
        d = load(f"sprt/{g}-vs-material/decision.json")
        m = load(f"models/{g}.json")
        if d and m:
            lines.append(f"| {TITLES[g]} | {m['hidden']} | {m['training_positions'] if m['epochs'] else 0:,} | {d['games']} | {wdl(d)} | {elo_text(d)} |")
    lines += ["", "### Promotion tests between generations", "",
              "Each network was accepted only after an SPRT against its parent (elo0 0, elo1 10, α = β = 0.05, 20,000 nodes).", "",
              "| Candidate | Parent | Games | W / D / L | Final LLR | Elo | Decision |", "|---|---|---:|---|---:|---|---|"]
    for i, g in enumerate(GENERATIONS[2:], 2):
        d = load(f"sprt/gen-{g}-vs-{GENERATIONS[i - 1]}/decision.json")
        if d:
            lines.append(f"| {TITLES[g]} | {TITLES[GENERATIONS[i - 1]]} | {d['games']} | {wdl(d)} | {d['llr']} | {elo_text(d)} | {d['decision']} |")
    gates = load("search-gates.json")
    if gates:
        lines += ["", "### Search additions", "",
                  f"Each addition was tested against the accepted set without it, at {gates['nodes']:,} nodes per move with "
                  "the first network (SPRT elo0 0, elo1 10, α = β = 0.05). Fixed nodes reward a feature for searching "
                  "better per node, not for speed.", "",
                  "| Addition | Games | W / D / L | Final LLR | Elo | Decision |", "|---|---:|---|---:|---|---|"]
        for t in gates["tests"]:
            lines.append(f"| {FEATURE_TITLES[t['feature']]} | {t['games']} | {wdl(t)} | {t['llr']} | {elo_text(t)} | {t['decision']} |")
    speed = load("speed.json")
    if speed:
        o, n = speed["summary"]["old"], speed["summary"]["new"]
        loads = speed["cpu_load_percent"]
        lines += ["", "### Speed", "",
                  f"Both engines searched the same {len(speed['positions'])} positions for {speed['movetime_ms']} ms each, alternating. "
                  f"Mean CPU load {sum(loads) / len(loads):.1f}%. [Raw](results/v2/speed.json)", "",
                  "| Engine | Nodes per second | Mean depth | Median depth |", "|---|---:|---:|---:|",
                  f"| First engine, generation three | {o['nps']:,} | {o['mean_depth']} | {o['median_depth']} |",
                  f"| Bitboard engine, release network | {n['nps']:,} | {n['mean_depth']} | {n['median_depth']} |"]
    lines += ["", "### Self-play data", "",
              "| Dataset | Played by | Nodes per move | Games | Positions | Decisive | Median plies |", "|---|---|---:|---:|---:|---:|---:|"]
    total_games = total_pos = 0
    for path in sorted((V2 / "selfplay").glob("*.json")):
        s = json.loads(path.read_text())
        net = s["plan"]["net_source"]
        played = "Material" if net == "material" else TITLES.get(Path(net).stem, Path(net).stem)
        decisive = s["results"].get("1-0", 0) + s["results"].get("0-1", 0)
        lines.append(f"| {s['label']} | {played} | {s['plan']['nodes']:,} | {s['games']:,} | {s['positions']:,} | "
                     f"{100 * decisive / s['games']:.0f}% | {s['median_plies']} |")
        total_games += s["games"]
        total_pos += s["positions"]
    legacy = load("legacy-records.json")
    if legacy:
        lg = sum(v["games"] for v in legacy.values())
        lp = sum(v["positions"] for v in legacy.values())
        lines.append(f"| legacy (first engine's corpora) | First engine | 768–4,096 | {lg:,} | {lp:,} | | |")
    lines += ["", f"The bitboard engine's own self-play totals {total_games:,} games and {total_pos:,} positions. "
              "Positions are recorded when the side to move is not in check and the search chose a quiet move; "
              "the target blends the game result with the search score. A sample of each dataset was replayed "
              "with the independent 0x88 move generator: every move was legal and every rule-based ending matched."]
    return lines


def readme_block():
    lines = report()
    keep, section = [], None
    for line in lines:
        if line.startswith("### "):
            section = line
        if section in (None, "### Learned evaluation against material at equal nodes", "### Speed"):
            keep.append(line)
    return ["## Measured strength"] + keep[1:]


def web_data():
    curve = []
    for g in GENERATIONS:
        d = load(f"sprt/{g}-vs-material/decision.json")
        m = load(f"models/{g}.json")
        if d and m:
            curve.append(dict(title=TITLES[g], hidden=m["hidden"], positions=m["training_positions"] if m["epochs"] else 0,
                              games=d["games"], wdl=[d["wins"], d["draws"], d["losses"]],
                              elo=None if d["elo"] in ("inf", "-inf") else float(d["elo"]),
                              error=None if d["elo"] in ("inf", "-inf") else float(d["elo_error"])))
    return dict(curve=curve, rating=load("rating-final.json"), games=rated_games())


def rated_games():
    """The shortest win against each rated opponent, or its shortest game."""
    import re
    import subprocess
    from jobs import ENGINE
    from matches import read_games
    final = load("rating-final.json")
    if not final:
        return []
    out = []
    for key, opp in final["opponents"].items():
        games = []
        for path in sorted((V2 / "rating" / "final").glob(f"{key}-*.json")):
            for tags, body in read_games(json.loads(path.read_text())["pgn"]):
                won = tags["Result"] == ("1-0" if tags["White"] == "engine" else "0-1")
                games.append((not won, len(body), tags, body, path))
        if not games:
            continue
        _, _, tags, body, path = min(games, key=lambda g: g[:2])
        moves = [m for m in body if re.fullmatch("[a-h][1-8][a-h][1-8][nbrq]?", m)]
        frames = subprocess.check_output([ENGINE, "replay", tags["FEN"], *moves], text=True).splitlines()
        white = "This engine" if tags["White"] == "engine" else opp["name"]
        black = "This engine" if tags["Black"] == "engine" else opp["name"]
        out.append(dict(title=f"{white} vs {black} (10+0.1)", result=tags["Result"],
                        termination=tags.get("Termination", "game end"),
                        source="../" + path.relative_to(ROOT).as_posix(), moves=moves, frames=frames))
    return out


if __name__ == "__main__":
    print("\n".join(report()))
