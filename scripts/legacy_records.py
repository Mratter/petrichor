"""Convert the first engine's self-play corpora to the 32-byte record format.

Each legacy sample is (ply, White's search score, active feature indices),
where a feature is (color * 6 + kind) * 64 + square, the same piece coding the
new records use. The side to move follows from the ply, since every legacy
game started from the initial position. Results are from White's side.
"""

import gzip
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from corpus import game_blobs  # noqa: E402
from jobs import RESULTS, ROOT, save  # noqa: E402

LABELS = ["bootstrap", "learned1", "learned2", "tactical1", "scale4"]


def pack(features, score, result, ply):
    pieces = sorted((f % 64, f // 64) for f in features)
    occ = 0
    nibbles = bytearray(16)
    for i, (sq, pc) in enumerate(pieces):
        occ |= 1 << sq
        nibbles[i // 2] |= pc << (4 * (i % 2))
    return struct.pack("<Q16shBBHH", occ, bytes(nibbles), max(-32000, min(32000, score)),
                       result + 1, ply % 2, ply, 0)


def main():
    out = ROOT / "data" / "legacy"
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for label in LABELS:
        records = bytearray()
        games = 0
        for blob in game_blobs(RESULTS / "selfplay" / label):
            game = json.loads(gzip.decompress(blob))
            games += 1
            for ply, score, features in game["samples"]:
                records += pack(features, score, game["result"], ply)
        (out / f"chunk-{label}.bin").write_bytes(records)
        summary[label] = dict(games=games, positions=len(records) // 32)
        print(label, summary[label], flush=True)
    save(RESULTS / "v2" / "legacy-records.json", summary)


if __name__ == "__main__":
    main()
