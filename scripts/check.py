"""Compare independently computed node counts to the published fixtures."""
import csv
import hashlib
import json
import subprocess
import sys

from assets import ROOT, restore
from probe_nodes import probe

ENGINE = ROOT / "target/release/chess-engine.exe"


def fixtures():
    with (ROOT / "fixtures/perft.tsv").open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            yield row["position"], row["fen"], list(map(int, row["nodes_by_depth_starting_at_one"].split()))


def main(depth):
    from deep_perft import checked_rows, fingerprint
    assets = restore()
    probes = {}
    for asset in assets:
        if "handshake" not in asset:
            continue
        name = asset["file"]
        samples = [probe(ROOT / ".cache" / name, limit) for limit in (2048, 16384)]
        if name in {"minimal041.exe", "blunder8.exe"}:
            if not all(s["status"] == "stopped" for s in samples) or samples[0]["reported_nodes"] >= samples[1]["reported_nodes"]:
                raise ValueError(f"{name} failed the fixed-node probes: {samples}")
        probes[name] = samples
    # Exercise the restart protocol with one root move already checkpointed.
    fen = next(fixtures())[1]
    moves = [ENGINE, "divide", "2", fen]
    branches = dict(line.split() for line in subprocess.check_output(moves, text=True).splitlines())
    first = next(iter(branches))
    resumed = dict(line.split() for line in subprocess.check_output([*moves, first], text=True).splitlines())
    if first in resumed or branches != {first: branches[first], **resumed}:
        raise ValueError("resuming a perft divide lost or repeated a root move")
    rows = []
    for name, fen, counts in fixtures():
        for ply, expected in enumerate([1] + counts[:depth]):
            actual = int(subprocess.check_output([ENGINE, "perft", str(ply), fen], text=True))
            if actual != expected:
                raise ValueError(f"{name} depth {ply}: expected {expected}, counted {actual}")
            rows.append(dict(position=name, depth=ply, expected=expected, actual=actual))
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    (results / "assets.json").write_text(json.dumps(assets, indent=2) + "\n")
    (results / "node-probes.json").write_text(json.dumps(probes, indent=2) + "\n")
    with (results / "perft.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    report = ["# Results", "", f"The direct perft check matched all {len(rows)} position-depth counts."]
    report += ["", "Raw counts and tool receipts are in [results](results/).",
               ""]
    digest = hashlib.sha256(ENGINE.read_bytes()).hexdigest()
    source = fingerprint()
    snapshot = results / "deep-perft.json"
    deep = {"engine_sha256": digest, "source_sha256": source, "jobs": {}}
    # Committed evidence remains available after checkout even without the local cache.
    for path in [snapshot, *(ROOT / ".cache").glob(f"perft-{digest}*.json")]:
        if path.exists():
            saved = json.loads(path.read_text())
            if saved["source_sha256"] == source and (path == snapshot or saved["engine_sha256"] == digest):
                deep["jobs"].update({key: j for key, j in saved["jobs"].items() if j["complete"]})
                if path == snapshot and saved["engine_sha256"] != digest:
                    # MSVC may give independent builds different binary hashes.
                    for job in deep["jobs"].values():
                        job.setdefault("engine_sha256", saved["engine_sha256"])
    completed = checked_rows(deep)
    historical = []
    if snapshot.exists():
        archived = json.loads(snapshot.read_text())
        if archived["source_sha256"] != source:
            historical = checked_rows(archived)
            report += ["Deep counts include archived runs of the perft binary identified in [the branch totals](results/deep-perft.json)."]
    if completed:
        snapshot.write_text(json.dumps(deep, indent=2) + "\n")
    report += ["", "| Standard position | Verified through depth | Nodes at that depth | Deepest published |",
               "|---|---:|---:|---:|"]
    for name, _, counts in fixtures():
        measured = {r["depth"]: r["actual"] for r in rows + historical + completed if r["position"] == name}
        ply = 0
        while ply + 1 in measured:
            ply += 1
            if ply > len(counts) or measured[ply] != counts[ply-1]:
                raise ValueError(f"published count mismatch for {name} depth {ply}")
        report.append(f"| {name} | {ply} | {measured[ply]:,} | {len(counts)} |")
    by_name = {name: fen for name, fen, _ in fixtures()}
    known = {(by_name[row["position"]], row["depth"]): row["actual"] for row in rows + completed}
    suite = (ROOT / "fixtures/perftsuite.epd").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(suite).hexdigest() != "e5f17736150fa152665f2efea09bc8c366d2acfce1ba41611547003b60774556":
        raise ValueError("EPD fixture differs from the pinned edition")
    suite_rows = []
    for index, line in enumerate(suite.decode().splitlines(), 1):
        fen, *targets = line.split(";")
        fen = fen.strip()
        for target in targets:
            label, value = target.split()
            ply = int(label.removeprefix("D"))
            actual = known.get((fen, ply))
            if actual is None:
                if ply >= 5:
                    divide = subprocess.check_output([ENGINE, "divide", str(ply), fen], text=True)
                    actual = sum(int(line.split()[1]) for line in divide.splitlines())
                else:
                    actual = int(subprocess.check_output([ENGINE, "perft", str(ply), fen], text=True))
            if actual != int(value):
                raise ValueError(f"EPD row {index} depth {ply}: expected {value}, counted {actual}")
            suite_rows.append([index, fen, ply, int(value), actual])
    with (results / "suite.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["row","fen","depth","expected","actual"])
        writer.writerows(suite_rows)
    report += ["", f"The EPD regression suite matched all {len(suite_rows)} published counts "
                   f"across {len(suite.splitlines())} positions. [Raw counts](results/suite.csv)"]
    from check_uci import check as uci_check
    from check_bridge import check as bridge_check
    from validate_data import check as data_check
    from report import report as strength_report
    from check_match import check as match_check
    from check_release import check as release_check
    match_check()
    release_check()
    from audit_matches import check as audit_games
    from check_rating import check as rating_check
    rating_check()
    audit_games()
    uci_check()
    bridge_check()
    data_check()
    from report_v2 import report as v2_report
    report += ["", *v2_report(), "", "## First engine (sessions one and two)", "",
               "The tables below are the earlier 0x88 engine's results, kept as history. Its frozen binaries replay them.",
               "", *strength_report()]
    from check_web import check as web_check
    web_check()
    (ROOT / "RESULTS.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(report[2])
    print(f"EPD suite: {len(suite_rows)} counts across {len(suite.splitlines())} positions.")
    print("UCI, bridge, training data, match replay, release equivalence and browser checks passed.")


if __name__ == "__main__":
    main(int(sys.argv[1]))
