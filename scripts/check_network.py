"""Check that the engine's integer evaluation equals the trainer's integer model."""
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from jobs import ENGINE  # noqa: E402
from train_nnue import BUCKETS, PAD, decode, integer_eval  # noqa: E402


def read_network(path):
    blob = Path(path).read_bytes()
    hidden, buckets = np.frombuffer(blob[8:16], "<u4")
    at = 16
    def take(n, dtype):
        nonlocal at
        size = np.dtype(dtype).itemsize * n
        a = np.frombuffer(blob[at:at + size], dtype)
        at += size
        return a
    feature = take(768 * hidden, "<i2").reshape(768, hidden)
    bias = take(hidden, "<i2")
    out = take(BUCKETS * 2 * hidden, "<i2").reshape(BUCKETS, 2 * hidden)
    out_bias = take(BUCKETS, "<i4")
    return dict(feature=feature, bias=bias, out=out, out_bias=out_bias)


def check(net, records, count=200):
    qw = read_network(net)
    raw = np.fromfile(records, dtype=np.uint8).reshape(-1, 32)[:count]
    d = decode(raw)
    engine = [int(line.split("\t")[0]) for line in subprocess.check_output(
        [ENGINE, "eval-records", str(net), str(records), str(count)], text=True).splitlines()]
    model = [integer_eval(qw, d["us"][i], d["them"][i], int(d["bucket"][i])) for i in range(len(raw))]
    if engine != model:
        bad = next(i for i in range(len(raw)) if engine[i] != model[i])
        raise ValueError(f"record {bad}: engine {engine[bad]}, trainer {model[bad]}")
    return len(raw)


if __name__ == "__main__":
    print(check(sys.argv[1], sys.argv[2]), "records agree")
