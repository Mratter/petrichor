"""Compare independently computed node counts to the published fixtures."""
import csv
import json
from pathlib import Path
import subprocess
import sys

from assets import ROOT, restore

ENGINE = ROOT / "target/release/chess-engine.exe"


def fixtures():
    with (ROOT / "fixtures/perft.tsv").open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            yield row["position"], row["fen"], list(map(int, row["nodes_by_depth_starting_at_one"].split()))


def main(depth):
    assets = restore()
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
    with (results / "perft.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    report = ["# Results", "", f"Perft matched all {len(rows)} position-depth checks.",
              "", "| Position | Deepest check | Nodes |", "|---|---:|---:|"]
    for name, _, _ in fixtures():
        row = next(r for r in reversed(rows) if r["position"] == name)
        report.append(f"| {name} | {row['depth']} | {row['actual']:,} |")
    report += ["", "Raw counts and tool receipts are in [results](results/).",
               "", "The engine has no measured rating yet."]
    (ROOT / "RESULTS.md").write_text("\n".join(report) + "\n")
    print(report[2])


if __name__ == "__main__":
    main(int(sys.argv[1]))
