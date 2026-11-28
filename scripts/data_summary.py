"""Summarize self-play datasets in data/ into committed receipts.

For each dataset: its plan, games, positions, results, how games ended, and a
SHA-256 over the chunk files in order. Optionally replays a sample of games
with the independent 0x88 move generator (`verify-games`) to check that every
move was legal and that each game ended as recorded.

    python -B scripts/data_summary.py n1-play n2-play ... [--replay 200]
"""

import argparse
import collections
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from jobs import ENGINE, RESULTS, ROOT, save  # noqa: E402

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def summarize(label, replay):
    folder = ROOT / "data" / label
    plan = json.loads((folder / "plan.json").read_text())
    h = hashlib.sha256()
    games = positions = 0
    results, reasons, lengths = collections.Counter(), collections.Counter(), []
    sample = []
    for path in sorted(folder.glob("chunk-*.bin")):
        data = path.read_bytes()
        h.update(data)
        positions += len(data) // 32
        for line in path.with_suffix(".txt").read_text().splitlines():
            opening, moves, result, reason = line.split("\t")
            games += 1
            results[result] += 1
            reasons[reason] += 1
            lengths.append(len(moves.split()) + len(opening.split()))
            if len(sample) < replay:
                sample.append((opening + " " + moves, result, reason))
    checked = None
    if sample:
        lines = [f"{START}\t{moves.strip()}" for moves, _, _ in sample]
        replies = subprocess.check_output([ENGINE, "verify-games"], input="\n".join(lines) + "\n", text=True).split()
        mismatches = 0
        for (moves, result, reason), seen in zip(sample, replies):
            # Adjudicated and length-capped games are still in progress on the board.
            expected = result if reason in ("mate", "stalemate", "fifty-moves", "material", "repetition") else "ongoing"
            if seen != expected:
                mismatches += 1
        if len(replies) != len(sample):
            raise SystemExit("replay returned a different number of games")
        checked = dict(games=len(sample), legal=True, ending_mismatches=mismatches)
    lengths.sort()
    out = dict(label=label, plan=plan, chunks=len(list(folder.glob("chunk-*.bin"))), games=games,
               positions=positions, results=dict(results), endings=dict(reasons),
               median_plies=lengths[len(lengths) // 2] if lengths else None,
               chunks_sha256=h.hexdigest(), replay_check=checked)
    save(RESULTS / "v2" / "selfplay" / f"{label}.json", out)
    print(label, games, positions, dict(reasons), checked)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("labels", nargs="+")
    p.add_argument("--replay", type=int, default=0)
    a = p.parse_args()
    (RESULTS / "v2" / "selfplay").mkdir(parents=True, exist_ok=True)
    for label in a.labels:
        summarize(label, a.replay)


if __name__ == "__main__":
    main()
