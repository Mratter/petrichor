"""The engine file is a header followed by signed little-endian Q8 weights."""

import random
import struct

from jobs import RESULTS, digest, save

WIDTH = 16
SEED = 48021
MODELS = RESULTS / "models"


def export(path, values):
    weights = [round(v * 256) for v in values]
    if len(weights) != 770 * WIDTH or any(abs(v) > 32767 for v in weights):
        raise ValueError("bad network weights")
    payload = b"CHESSN01" + struct.pack(f"<{len(weights)}h", *weights)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


def initialize():
    MODELS.mkdir(exist_ok=True)
    rng = random.Random(SEED)
    values = [rng.gauss(0, 0.024) for _ in range(768 * WIDTH)]
    values += [0.45] * WIDTH + [rng.gauss(0, 0.25) for _ in range(WIDTH)]
    path = MODELS / "g0.nn"
    export(path, values)
    save(
        MODELS / "g0.json",
        dict(seed=SEED, sha256=digest(path), source="random initialization"),
    )


if __name__ == "__main__":
    initialize()
