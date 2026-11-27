"""Rebuild statistics, display intervals and legal replay frames from the match records."""

import gzip
import json
import math
import re
import statistics
import subprocess

from jobs import ENGINE, RESULTS, ROOT, digest, save
from matches import read_games
from corpus import game_blobs

NAMES = {
    "g0": "Random weights",
    "g1early": "Generation one",
    "g1": "Generation one (extended fit)",
    "g2": "Generation two",
    "g3": "Generation three",
    "material": "Material",
    "minimal041": "MinimalChess 0.4.1",
    "minimal02": "MinimalChess 0.2",
    "blunder5": "Blunder 5.0.0",
    "blunder8": "Blunder 8.5.5",
    "weiss08": "Weiss 0.8",
}


def name(label):
    return (
        NAMES.get(label, label)
        if not label.endswith("-q")
        else name(label[:-2]) + " + quiescence"
    )


def score_interval(mean, n):
    # A Chernoff bound for independent samples in [0,1]. The sample unit
    # is a whole opening pair. Invert each tail, including unanimous scores.
    def divergence(p):
        d = 0
        if mean:
            d += mean * math.log(mean / p)
        if mean < 1:
            d += (1 - mean) * math.log((1 - mean) / (1 - p))
        return d

    def edge(low, high, lower):
        for _ in range(52):
            mid = (low + high) / 2
            if mid in (0, 1):
                break
            if (divergence(mid) > math.log(40) / n) == lower:
                low = mid
            else:
                high = mid
        return (low + high) / 2

    return [edge(0, mean, True) if mean else 0, edge(mean, 1, False) if mean < 1 else 1]


def elo(p):
    return 400 * math.log10(p / (1 - p)) if 0 < p < 1 else None


def fmt(x, end):
    return str(round(x)) if x is not None else end


def display(row):
    v, lo, hi = row["elo"], *row["interval"]
    est = fmt(v, "unbounded")
    return f"{est} [{fmt(lo, '−∞')}, {fmt(hi, '+∞')}]"


def game_score(tags, who):
    value = {"1-0": 1, "1/2-1/2": 0.5, "0-1": 0}[tags["Result"]]
    return value if tags["White"] == who else 1 - value


def fixed(folder, plan):
    rows = [json.loads(p.read_text()) for p in sorted(folder.glob("[0-9]*.json"))]
    if len(rows) != plan["pairs"]:
        return None, []
    pairs = []
    sample = []
    for row in rows:
        games = read_games(row["pgn"])
        if len(games) != 2 or games[0][0]["FEN"] != games[1][0]["FEN"]:
            raise ValueError(f"invalid pair in {folder}")
        if plan["tc"] and (
            max(row["load"]) > plan["cpu_max_sample"]
            or statistics.mean(row["load"]) > plan["cpu_max_mean"]
        ):
            raise ValueError("high-load timed pair")
        pairs.extend(game_score(tags, plan["candidate"]) for tags, _ in games)
        sample.extend(games)
    mean = statistics.mean(pairs)
    wdl = [pairs.count(v) for v in (1, 0.5, 0)]
    ci = score_interval(mean, len(rows))
    return dict(
        candidate=plan["candidate"],
        opponent=plan["opponent"],
        games=len(pairs),
        wdl=wdl,
        nodes=plan["nodes"],
        tc=plan["tc"],
        mean=mean,
        score_interval=ci,
        elo=elo(mean),
        interval=list(map(elo, ci)),
        pairs=len(rows),
    ), sample


def update_block(path, rows):
    text = path.read_text(encoding="utf-8")
    start = "<!-- measured:start -->"
    end = "<!-- measured:end -->"
    before, rest = text.split(start)
    _, after = rest.split(end)
    path.write_text(
        before + start + "\n\n" + "\n".join(rows) + "\n\n" + end + after,
        encoding="utf-8",
    )


def change_table(rows):
    table = [
        "| Player | Opponent | Nodes per move | Games | Elo difference [95% interval] |",
        "|---|---|---:|---:|---|",
    ]
    for r in rows:
        table.append(
            f"| {name(r['candidate'])} | {name(r['opponent'])} | {r['nodes']} | {r['games']} | {display(r)} |"
        )
    return table


def curve_point(label):
    return re.fullmatch(r"(curve|matched)\d+", label) is not None


def report():
    lines = [
        "## Playing strength",
        "",
        "Fixed-node Elo measures a difference against the named opponent at the stated budget. The 95% interval treats both colors of each opening as one observation.",
        "",
        "| Player | Opponent | Budget per move | Games | W / D / L | Elo difference [95% interval] |",
        "|---|---|---:|---:|---|---|",
    ]
    fixed_rows = {}
    gates = {}
    replays = []
    manifests = []
    modelstats = {}
    for p in sorted((RESULTS / "models").glob("*.json")):
        receipt = json.loads(p.read_text())
        if digest(p.with_suffix(".nn")) != receipt["sha256"]:
            raise ValueError("network fingerprint mismatch")
        modelstats[p.stem] = receipt
    for folder in sorted((RESULTS / "matches").iterdir()):
        plan = json.loads((folder / "plan.json").read_text())
        manifests.append((folder, plan))
        if plan["sprt"]:
            path = folder / "decision.json"
            if path.exists():
                raw = json.loads(path.read_text())
                games = read_games(
                    gzip.decompress((folder / "games.pgn.gz").read_bytes()).decode()
                )
                if len(games) != raw["games"]:
                    raise ValueError("gate count mismatch")
                gates[folder.name] = {
                    **raw,
                    **{k: plan[k] for k in ("candidate", "opponent", "nodes", "sprt")},
                }
            continue
        row, games = fixed(folder, plan)
        if row is None:
            continue
        fixed_rows[folder.name] = row
        if plan["tc"]:
            continue
        budget = plan["tc"] or f"{plan['nodes']:,} nodes"
        wdl = " / ".join(map(str, row["wdl"]))
        lines.append(
            f"| {name(row['candidate'])} | {name(row['opponent'])} | {budget} | {row['games']} | {wdl} | {display(row)} |"
        )
        if curve_point(folder.name):
            useful = [(t, b) for t, b in games if game_score(t, row["candidate"]) == 1]
            tags, body = min(useful or games, key=lambda g: len(g[1]))
            index = games.index((tags, body))
            record = folder / f"{index // 2:04}.json"
            referee = json.loads(record.read_text())["runner"]
            endings = re.findall(
                r"^Finished game \d+ \(.+?\): \S+ \{([^}]+)\}", referee, re.M
            )
            moves = [m for m in body if re.fullmatch("[a-h][1-8][a-h][1-8][nbrq]?", m)]
            frames = subprocess.check_output(
                [ENGINE, "replay", tags["FEN"], *moves], text=True
            ).splitlines()
            replays.append(
                dict(
                    title=f"{name(tags['White'])} vs {name(tags['Black'])}",
                    result=tags["Result"],
                    termination=endings[index % 2],
                    source="../" + record.relative_to(ROOT).as_posix(),
                    moves=moves,
                    frames=frames,
                )
            )
    lines += [
        "",
        "### Sequential tests",
        "",
        "Fastchess uses paired logistic Elo, a zero-Elo null, and 5% error probabilities on either side. Each test stops at its first decision or its recorded game cap.",
        "",
        "| Candidate | Previous | Nodes/move | Alternative (Elo) | Games | Final LLR | Bounds | Decision |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    for g in gates.values():
        lines.append(
            f"| {name(g['candidate'])} | {name(g['opponent'])} | {g['nodes']} | {g['sprt']} | {g['games']} | {g['llr']} | {g['lo']}, {g['hi']} | {g['decision']} |"
        )
    lines += [
        "",
        "## Self-play",
        "",
        "| Dataset | Self-play evaluator | Nodes per move | Games | Sampled positions | Finished by mate | Capped games | Measured games/hour |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    datasets = {}
    generators = {receipt["sha256"]: label for label, receipt in modelstats.items()}
    generators["material"] = "material"
    for folder in sorted((RESULTS / "selfplay").iterdir()):
        through = folder / "throughput.json"
        if not through.exists():
            continue
        rate = json.loads(through.read_text())
        games = [json.loads(gzip.decompress(blob)) for blob in game_blobs(folder)]
        plan = json.loads((folder / "plan.json").read_text())
        if len(games) != plan["games"] or len({g["seed"] for g in games}) != len(games):
            raise ValueError("game count mismatch")
        data = dict(
            player=generators[plan["model"]] + ("-q" if plan.get("quiescence") else ""),
            nodes=plan["nodes"],
            games=len(games),
            samples=sum(len(g["samples"]) for g in games),
            mates=sum(g["reason"] == "mate" for g in games),
            capped=sum(g["reason"] == "truncated" for g in games),
            games_per_hour=round(3600 * rate["completed_this_run"] / rate["seconds"]),
            workers=rate["workers"],
        )
        datasets[folder.name] = data
        lines.append(
            f"| {folder.name} | {name(data['player'])} | {data['nodes']:,} | {data['games']} | "
            f"{data['samples']:,} | {data['mates']} | {data['capped']} | "
            f"{data['games_per_hour']:,} ({data['workers']} workers) |"
        )
    lines += [
        "",
        "The throughput column covers the last uninterrupted batch in each run. A capped game contributes search targets only.",
        "",
        "| Network | GPU epochs completed | Training positions | Held-out positions | Final held-out MSE |",
        "|---|---:|---:|---:|---:|",
    ]
    for label, m in modelstats.items():
        if "history" in m:
            lines.append(
                f"| {name(label)} | {len(m['history'])} | {m['train_rows']:,} | {m['validation_rows']:,} | {m['history'][-1]['validation_mse']:.4f} |"
            )
    totals = {
        key: sum(row[key] for row in datasets.values()) for key in ("games", "samples")
    }
    lines += [
        "",
        f"The distinct corpora contain {totals['games']:,} self-play games and "
        f"{totals['samples']:,} sampled positions. Reusing a corpus in a later fit counts it once here.",
    ]
    audit = RESULTS / "training-audit.json"
    probe = (
        json.loads(audit.read_text()).get("common_holdout") if audit.exists() else None
    )
    if probe:
        lines += [
            "",
            "### Predicting the same held-out positions",
            "",
            f"Every evaluator below scored the same {probe['positions']} positions from {probe['games']} held-out "
            f"games in the {probe['source']} corpus. The audit takes the first, middle and last available "
            "sample of each game and compares the engine's prediction with the self-play training target. "
            "Lower mean squared error indicates a closer fit. The promotion tests use game scores.",
            "",
            "| Evaluator | Mean squared error |",
            "|---|---:|",
            *(f"| {name(k)} | {v:.4f} |" for k, v in probe["mse"].items()),
        ]
    summary = dict(matches=fixed_rows, gates=gates, datasets=datasets, totals=totals)
    save(RESULTS / "strength.json", summary)
    site = ROOT / "web"
    site.mkdir(exist_ok=True)
    curve = [
        dict(title=name(r["candidate"]), **r)
        for k, r in sorted(
            fixed_rows.items(),
            key=lambda item: (item[1]["candidate"][:2], item[1]["candidate"]),
        )
        if curve_point(k)
    ]
    from headline import build

    timed = build(manifests)
    ratings = json.loads((RESULTS / "timed-rating.json").read_text())
    for rating in ratings:
        rating["opponents"] = [name(label) for label in rating["opponents"]]
    (site / "data.js").write_text(
        "const study = "
        + json.dumps(
            dict(curve=curve, games=replays, ratings=ratings), ensure_ascii=True
        )
        + ";\n"
    )
    readme = [
        "## Measured strength",
        "",
        *timed[2:],
        "",
        "Both players use the same search within each row. Each generation faces a material counter with quiescence switched on or off for both sides.",
        "",
        *change_table(curve),
    ]
    if "matched3" in fixed_rows and "curve3q" in fixed_rows:
        equal = fixed_rows["matched3"]
        simple = fixed_rows["curve3q"]
        readme += [
            "",
            f"At {equal['nodes']} nodes per move, generation three scored {display(equal)} Elo "
            f"against material when both searched tactical continuations. Against material with "
            f"those continuations disabled, the same release scored {display(simple)} Elo "
            f"({simple['games']} games per comparison).",
        ]
        if equal["interval"][0] < 0 < equal["interval"][1]:
            readme[-1] += " The matched-search interval spans zero."
    update_block(ROOT / "README.md", readme)
    update_block(
        ROOT / "docs/TOUR.md",
        change_table(r for k, r in fixed_rows.items() if k.startswith("delta")),
    )
    return timed + ["", *lines]


if __name__ == "__main__":
    print("\n".join(report()))
