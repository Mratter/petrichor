"""Calibrate the timed gauntlet to a frozen public list, conditional on its anchors."""

import json
import statistics
from jobs import CACHE, RESULTS, save
from matches import read_games


def fit(score, ratings):
    if score in (0, 1):
        return None
    low, high = -20000, 20000
    for _ in range(60):
        mid = (low + high) / 2
        expected = statistics.mean(1 / (1 + 10 ** ((r - mid) / 400)) for r in ratings)
        if expected < score:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def build(manifests):
    from report import fmt, game_score, name, score_interval
    from anchors import collect

    collect()
    anchors = json.loads((RESULTS / "rating-anchors.json").read_text())
    rows = anchors["rows"]
    groups = {}
    for folder, plan in manifests:
        if not plan["tc"]:
            continue
        source = CACHE / ("match-" + folder.name) / "discarded.ndjson"
        archive = folder / "rejected-load.json"
        if source.is_file():
            archived = json.loads(archive.read_text()) if archive.exists() else []
            for line in source.read_text().splitlines():
                record = json.loads(line)
                if record not in archived:
                    archived.append(record)
            if archived:
                save(archive, archived)
    for folder, p in manifests:
        if p["tc"] and p["opponent"] in rows:
            key = (p["candidate"], p["tc"], p["pairs"], p["seed"], p["opening_sha256"])
            groups.setdefault(key, {})[p["opponent"]] = folder
    reports = []
    lines = ["## Timed rating"]
    for (label, tc, n, seed, _), folders in groups.items():
        if set(folders) != set(rows):
            continue
        samples = []
        loads = []
        per_opp = {}
        records = {}
        for opp, folder in folders.items():
            files = sorted(folder.glob("[0-9]*.json"))
            if len(files) != n:
                break
            obs = []
            game_points = []
            readings = []
            for i, file in enumerate(files):
                pair = json.loads(file.read_text())
                games = read_games(pair["pgn"])
                if len(games) != 2:
                    raise ValueError("incomplete timed pair")
                obs.append(
                    (
                        pair["opening_index"],
                        statistics.mean(game_score(t, label) for t, _ in games),
                    )
                )
                game_points.extend(game_score(t, label) for t, _ in games)
                readings.extend(pair["load"])
                loads.extend(pair["load"])
            records[opp] = dict(
                wdl=[game_points.count(v) for v in (1, 0.5, 0)],
                mean_cpu=statistics.mean(readings),
                peak_cpu=max(readings),
            )
            samples.append(obs)
            per_opp[opp] = statistics.mean(s for _, s in obs)
        else:
            clusters = []
            for triplet in zip(*samples, strict=True):
                if len({i for i, _ in triplet}) != 1:
                    raise ValueError("opponent schedules differ")
                clusters.append(statistics.mean(s for _, s in triplet))
            mean = statistics.mean(clusters)
            ratings = [r["elo"] for r in rows.values()]
            lo, hi = score_interval(mean, n)
            estimate = fit(mean, ratings)
            interval = [fit(lo, ratings), fit(hi, ratings)]
            for opp, record in records.items():
                record["observed_score"] = per_opp[opp]
                reference = [rows[opp]["elo"]]
                record["single_anchor_elo"] = fit(per_opp[opp], reference)
                record["single_anchor_interval"] = [
                    fit(p, reference) for p in score_interval(per_opp[opp], n)
                ]
                record["fitted_score"] = (
                    1 / (1 + 10 ** ((rows[opp]["elo"] - estimate) / 400))
                    if estimate is not None
                    else mean
                )
            sensitivity = [
                fit(mean, [r["elo"] - r["minus"] for r in rows.values()]),
                fit(mean, [r["elo"] + r["plus"] for r in rows.values()]),
            ]
            rejected = sum(
                len(json.loads((folder / "rejected-load.json").read_text()))
                for folder in folders.values()
                if (folder / "rejected-load.json").exists()
            )
            r = dict(
                rejected_pairs=rejected,
                player=label,
                tc=tc,
                games=n * 2 * len(rows),
                opponents=list(folders),
                openings=n,
                estimate=estimate,
                interval=interval,
                anchor_sensitivity=sensitivity,
                per_opponent_score=per_opp,
                by_opponent=records,
                opening_scores=clusters,
                mean_cpu=statistics.mean(loads),
                peak_cpu=max(loads),
            )
            reports.append(r)
            lines += [
                "",
                f"**{name(label)} scored an estimated {fmt(estimate, 'unbounded')} Elo "
                f"[95% interval {fmt(interval[0], '−∞')}, {fmt(interval[1], '+∞')}]** "
                f"at {tc} seconds, across {r['games']} games against "
                + ", ".join(rows[o]["name"] for o in folders)
                + ".",
                "",
                f"Mean sampled CPU load was {r['mean_cpu']:.1f}%, with a peak of {r['peak_cpu']:.1f}%. "
                f"The load rule excluded {rejected} additional pairs. Moving every anchor to its published lower or upper rating gives point estimates of "
                f"{fmt(sensitivity[0], '−∞')} and {fmt(sensitivity[1], '+∞')}.",
            ]
            lines += [
                "",
                "| Official release | CCRL Blitz anchor | Games | W / D / L | Score | Fitted score | Mean CPU | Peak CPU |",
                "|---|---:|---:|---|---:|---:|---:|---:|",
            ]
            for opp, stats in records.items():
                anchor = rows[opp]
                wdl = " / ".join(map(str, stats["wdl"]))
                lines.append(
                    f"| {anchor['name']} | {anchor['elo']} (+{anchor['plus']}/−{anchor['minus']}) | "
                    f"{sum(stats['wdl'])} | {wdl} | {stats['observed_score']:.1%} | {stats['fitted_score']:.1%} | "
                    f"{stats['mean_cpu']:.1f}% | {stats['peak_cpu']:.1f}% |"
                )
            scoring = [opp for opp in records if per_opp[opp] > 0]
            if len(scoring) == 1:
                opp = scoring[0]
                stats = records[opp]
                lo, hi = stats["single_anchor_interval"]
                lines += [
                    "",
                    f"All the engine's points came against {rows[opp]['name']}. Its "
                    f"{sum(stats['wdl'])} games at {tc} seconds against that opponent alone "
                    f"give {fmt(stats['single_anchor_elo'], 'unbounded')} Elo "
                    f"[95% interval {fmt(lo, '−∞')}, {fmt(hi, '+∞')}].",
                ]
    if not reports:
        lines += [
            "",
            "The load-qualified timed gauntlet has not yet produced a complete estimate.",
        ]
    else:
        lines += [
            "",
            "The fit makes the mean logistic score against the three listed ratings equal the observed mean. "
            "The confidence interval treats each shared opening across all opponents and both colors as one sample. "
            "It conditions on the published ratings. Engine speed, hardware and the shorter local clock add systematic uncertainty. "
            "[CCRL Blitz](https://computerchess.org.uk/404/rating_list_all.html)",
        ]
    save(RESULTS / "timed-rating.json", reports)
    return lines
