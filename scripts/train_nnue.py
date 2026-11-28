"""Train a CHESSN02 network on this engine's self-play records, on CUDA.

Records are 32 bytes (see src/datagen.rs). The target blends the game result
with the search score: target = L * result + (1 - L) * sigmoid(score / 400),
both from the side to move; the network's output o predicts it as sigmoid(o),
and o * 400 is its evaluation in centipawns. Whole chunk files are held out
for validation so that no game is split between training and validation.

    python -B scripts/train_nnue.py NAME --data DIR [DIR ...] --hidden 256 --epochs 12
"""

import argparse
import hashlib
import json
import math
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from jobs import CACHE, ROOT, locked, save  # noqa: E402

MODELS = ROOT / "results" / "v2" / "models"
QA, QB, SCALE, BUCKETS = 255, 64, 400, 8
PAD = 768


def load_records(dirs, holdout):
    """Hold out the last fraction of every file. Games are stored in order,
    so at most one game per file straddles the split."""
    train, valid, files = [], [], []
    for d in dirs:
        for path in sorted(Path(d).resolve().glob("chunk-*.bin")):
            raw = np.fromfile(path, dtype=np.uint8).reshape(-1, 32)
            files.append(dict(file=path.relative_to(ROOT).as_posix(), records=len(raw)))
            cut = len(raw) - int(len(raw) * holdout)
            train.append(decode(raw[:cut]))
            valid.append(decode(raw[cut:]))
    join = lambda parts: {k: np.concatenate([d[k] for d in parts]) for k in parts[0]}
    return join(train), join(valid), files


def decode(raw):
    """Feature indices from both views, bucket, and side-to-move targets."""
    n = len(raw)
    bits = np.unpackbits(raw[:, :8], axis=1, bitorder="little").astype(bool)  # [n, 64], a1 first
    nib = np.empty((n, 32), dtype=np.uint8)
    nib[:, 0::2] = raw[:, 8:24] & 15
    nib[:, 1::2] = raw[:, 8:24] >> 4
    rows, squares = np.nonzero(bits)
    counts = bits.sum(1)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    rank = np.arange(len(rows)) - np.repeat(starts, counts)
    pc = nib[rows, rank].astype(np.int64)
    color, kind = pc // 6, pc % 6
    white = (color * 6 + kind) * 64 + squares
    black = ((1 - color) * 6 + kind) * 64 + (squares ^ 56)
    fw = np.full((n, 32), PAD, dtype=np.int16)
    fb = np.full((n, 32), PAD, dtype=np.int16)
    fw[rows, rank] = white
    fb[rows, rank] = black
    side = raw[:, 27].astype(np.int64)
    score = raw[:, 24:26].copy().view(np.int16).reshape(-1).astype(np.float32)
    result = (raw[:, 26].astype(np.float32) - 1)  # -1, 0, 1 for White
    sign = np.where(side == 0, 1.0, -1.0).astype(np.float32)
    us = np.where(side[:, None] == 0, fw, fb)
    them = np.where(side[:, None] == 0, fb, fw)
    bucket = ((counts - 2) // 4).astype(np.int64)
    return dict(us=us, them=them, bucket=bucket, score=score * sign, result=(result * sign + 1) / 2)


def build(torch, hidden):
    from torch import nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.ft = nn.EmbeddingBag(PAD + 1, hidden, mode="sum", padding_idx=PAD)
            self.bias = nn.Parameter(torch.zeros(hidden))
            self.out = nn.Parameter(torch.randn(BUCKETS, 2 * hidden) * (1 / math.sqrt(2 * hidden)))
            self.out_bias = nn.Parameter(torch.zeros(BUCKETS))
            with torch.no_grad():
                self.ft.weight.normal_(0, 0.05)
                self.ft.weight[PAD].zero_()

        def forward(self, us, them, bucket):
            a = torch.clamp(self.ft(us) + self.bias, 0, 1) ** 2
            b = torch.clamp(self.ft(them) + self.bias, 0, 1) ** 2
            x = torch.cat([a, b], 1)
            return (x * self.out[bucket]).sum(1) + self.out_bias[bucket]

        def clip(self):
            with torch.no_grad():
                for p in (self.ft.weight, self.bias, self.out):
                    p.clamp_(-1.98, 1.98)

    return Net()


def export(net, path):
    ft = net.ft.weight.detach().cpu().numpy()[:PAD]
    hidden = ft.shape[1]
    q = lambda a, s: np.round(a * s).astype(np.int64)
    feature = np.clip(q(ft, QA), -32767, 32767).astype("<i2")
    bias = np.clip(q(net.bias.detach().cpu().numpy(), QA), -32767, 32767).astype("<i2")
    out = np.clip(q(net.out.detach().cpu().numpy(), QB), -127, 127).astype("<i2")
    out_bias = q(net.out_bias.detach().cpu().numpy(), QA * QB).astype("<i4")
    blob = b"CHESSN02" + struct.pack("<II", hidden, BUCKETS) + feature.tobytes() + bias.tobytes() + out.tobytes() + out_bias.tobytes()
    path.write_bytes(blob)
    return dict(feature=feature, bias=bias, out=out, out_bias=out_bias)


def integer_eval(qw, us, them, bucket):
    """The engine's integer arithmetic, for checking the exported file."""
    def acc(idx):
        rows = [i for i in idx if i != PAD]
        return qw["bias"].astype(np.int64) + qw["feature"][rows].astype(np.int64).sum(0)
    h = len(qw["bias"])
    a, b = np.clip(acc(us), 0, QA), np.clip(acc(them), 0, QA)
    w = qw["out"][bucket].astype(np.int64)
    s = int((a * a * w[:h]).sum() + (b * b * w[h:]).sum())
    v = (int(s / QA) if s >= 0 else -int(-s / QA)) + int(qw["out_bias"][bucket])
    v = v * SCALE
    v = int(v / (QA * QB)) if v >= 0 else -int(-v / (QA * QB))
    return max(-20000, min(20000, v))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("name")
    p.add_argument("--data", nargs="+", required=True)
    p.add_argument("--hidden", type=int, default=256)
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--batch", type=int, default=16384)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--wdl", type=float, default=0.4)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--holdout", type=float, default=0.02)
    p.add_argument("--random", action="store_true", help="export the initial weights untrained")
    a = p.parse_args()
    import torch

    torch.manual_seed(a.seed)
    np.random.seed(a.seed)
    MODELS.mkdir(parents=True, exist_ok=True)
    with locked("training"):
        free = int(subprocess.check_output(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], text=True).split()[0])
        if free < 2500:
            raise SystemExit(f"GPU busy: {free} MiB free")
        dev = torch.device("cuda")
        t0 = time.time()
        train_np, valid_np, files = load_records(a.data, a.holdout)
        data = {k: torch.from_numpy(v) for k, v in train_np.items()}
        valid = {k: torch.from_numpy(v).to(dev) for k, v in valid_np.items()}
        n_valid = len(valid_np["bucket"])
        print(f"loaded {len(train_np['bucket'])} training and {n_valid} held-out records in {time.time() - t0:.0f}s", flush=True)
        net = build(torch, a.hidden).to(dev)
        n = len(train_np["bucket"])
        steps_per_epoch = n // a.batch
        total = steps_per_epoch * (0 if a.random else a.epochs)
        opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=0.0)
        sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=max(1, total), pct_start=0.05) if total else None

        def target(d):
            return a.wdl * d["result"] + (1 - a.wdl) * torch.sigmoid(d["score"] / SCALE)

        def validate():
            if valid is None:
                return None
            with torch.no_grad():
                losses = []
                for i in range(0, len(valid["bucket"]), 65536):
                    s = {k: v[i:i + 65536] for k, v in valid.items()}
                    out = net(s["us"].long(), s["them"].long(), s["bucket"])
                    losses.append(((torch.sigmoid(out) - target(s)) ** 2).sum().item())
                return sum(losses) / len(valid["bucket"])

        history = []
        for epoch in range(0 if a.random else a.epochs):
            perm = torch.randperm(n)
            running, t1 = 0.0, time.time()
            for s in range(steps_per_epoch):
                idx = perm[s * a.batch:(s + 1) * a.batch]
                b = {k: v[idx].to(dev, non_blocking=True) for k, v in data.items()}
                out = net(b["us"].long(), b["them"].long(), b["bucket"])
                loss = ((torch.sigmoid(out) - target(b)) ** 2).mean()
                opt.zero_grad(set_to_none=True)
                loss.backward()
                opt.step()
                sched.step()
                net.clip()
                running += loss.item()
            row = dict(epoch=epoch + 1, train_mse=running / max(1, steps_per_epoch), valid_mse=validate(), seconds=round(time.time() - t1, 1))
            history.append(row)
            print(json.dumps(row), flush=True)
        path = MODELS / f"{a.name}.nn"
        qw = export(net, path)
        # Check the exported integers against the float network on held-out positions.
        check = valid or {k: v.to(dev) for k, v in data.items()}
        with torch.no_grad():
            k = 64
            floats = (net(check["us"][:k].long(), check["them"][:k].long(), check["bucket"][:k]) * SCALE).cpu().numpy()
        ints = [integer_eval(qw, check["us"][i].cpu().numpy(), check["them"][i].cpu().numpy(), int(check["bucket"][i])) for i in range(k)]
        gap = float(np.abs(np.array(ints) - floats).mean())
        receipt = dict(name=a.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), hidden=a.hidden,
                       buckets=BUCKETS, epochs=0 if a.random else a.epochs, batch=a.batch, lr=a.lr, wdl=a.wdl,
                       seed=a.seed, training_positions=n, heldout_positions=n_valid,
                       files=files, history=history, quantization_mean_abs_cp=round(gap, 2),
                       seconds=round(time.time() - t0, 1))
        save(MODELS / f"{a.name}.json", receipt)
        print(f"saved {path.name}; quantized minus float {gap:.2f} cp on average", flush=True)


if __name__ == "__main__":
    main()
