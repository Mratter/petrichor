"""Fit game outcomes and this engine's search values on CUDA, holding out whole games."""

import argparse
import gzip
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import time

from corpus import game_blobs
from jobs import CACHE, RESULTS, digest, locked, save
from network import WIDTH, MODELS, export


def gpu_sample():
    line = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=memory.free,utilization.gpu",
            "--format=csv,noheader,nounits",
        ],
        text=True,
    ).splitlines()[0]
    return list(map(int, line.split(",")))


def train(args):
    import torch
    from torch import nn

    torch.set_num_threads(1)
    torch.manual_seed(args.seed)
    torch.backends.cuda.matmul.allow_tf32 = False
    base = MODELS / (args.parent + ".nn")
    data = {}
    for label in args.data:
        folder = RESULTS / "selfplay" / label
        plan = json.loads((folder / "plan.json").read_text())
        data[label] = (folder, plan["games"])

    # Train a shared piece offset as well as each square-specific row. Folding
    # the offsets into the rows leaves only one lookup per piece at inference.
    raw = struct.unpack("<" + "h" * (770 * WIDTH), base.read_bytes()[8:])
    values = torch.tensor(raw).reshape(-1, WIDTH) / 256

    class Model(nn.Module):
        def __init__(self):
            super().__init__()
            self.rows = nn.Parameter(values[:768].clone())
            self.offset = nn.Parameter(torch.zeros(12, WIDTH))
            self.bias = nn.Parameter(values[768].clone())
            self.out = nn.Parameter(values[769].clone())

        def folded(self):
            return self.rows + self.offset.repeat_interleave(64, dim=0)

        def forward(self, x):
            a, b = (x @ self.folded() + self.bias).clamp(0, 1).unbind(1)
            return ((a - b) @ self.out).tanh()

    samples = [[], []]
    targets = [[], []]
    receipts = {}
    for label, (folder, expected) in data.items():
        sha = hashlib.sha256()
        count = 0
        for blob in game_blobs(folder):
            count += 1
            sha.update(hashlib.sha256(blob).digest())
            g = json.loads(gzip.decompress(blob))
            split = int(g["seed"] % 8 == 0)
            for _, cp, f in g["samples"]:
                samples[split].append(f)
                weight = 0 if g["reason"] == "truncated" else 0.35
                targets[split].append(
                    (1 - weight) * math.tanh(cp / 400) + weight * g["result"]
                )
        if count != expected:
            raise ValueError(f"incomplete self-play {label}")
        receipts[label] = sha.hexdigest()

    def dense(rows):
        x = torch.zeros(len(rows), 2, 768)
        for i, features in enumerate(rows):
            x[i, 0, features] = 1
            x[i, 1, [((f // 64 + 6) % 12) * 64 + ((f % 64) ^ 56) for f in features]] = 1
        return x

    recipe = "symmetric-value-v1"
    plan = dict(
        data=receipts,
        parent=digest(base),
        seed=args.seed,
        epochs=args.epochs,
        train_rows=len(targets[0]),
        validation_rows=len(targets[1]),
        torch=str(torch.__version__),
        trainer=digest(Path(__file__)),
        recipe=recipe,
    )
    output = MODELS / (args.name + ".nn")
    receipt = MODELS / (args.name + ".json")
    if receipt.exists():
        old = json.loads(receipt.read_text())
        keys = ("data", "parent", "seed", "epochs", "train_rows", "validation_rows")
        if any(old.get(k) != plan[k] for k in keys) or old["sha256"] != digest(output):
            raise ValueError("a different fit already owns this network name")
        print(f"{args.name} already completed")
        return
    xs = [dense(rows) for rows in samples]
    ys = [torch.tensor(t) for t in targets]
    model = Model()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.004)
    checkpoint = CACHE / (args.name + ".pt")
    trainer_sources = [plan["trainer"]]
    history = []
    if checkpoint.exists():
        with torch.serialization.safe_globals([torch.torch_version.TorchVersion]):
            state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        # These checked-in revisions used the same targets, batching and optimizer.
        legacy_sources = {
            "ee43f7465f62f4e8101eaac5e0ea88fd810afc4f45d2ec4411881047838d0a75",
            "c96c2f7db1db19558bd8e937489aa8378dba14200d6ab475e5aa7eee2e949c6d",
            "11d1976fbea031182bd1f95ea2c44725ff63480a823aa88df7279d55a604efa7",
        }
        previous = dict(state["plan"])
        source = previous.pop("trainer")
        if source in legacy_sources:
            previous.setdefault("recipe", recipe)
        if previous != {k: v for k, v in plan.items() if k != "trainer"}:
            raise ValueError("training inputs or recipe changed")
        trainer_sources = list(
            dict.fromkeys([*state.get("trainer_sources", [source]), plan["trainer"]])
        )
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        history = state["history"]

    # Leave only CPU tensors resident between epochs, including Adam state.
    def move_optimizer(device):
        for state in optimizer.state.values():
            for key, v in state.items():
                if key != "step" and torch.is_tensor(v):
                    state[key] = v.to(device)

    for epoch in range(len(history), args.epochs):
        while True:
            memory, util = gpu_sample()
            if memory >= 1024 and util <= 50:
                break
            print(f"GPU busy: {memory} MiB free, {util}% active", flush=True)
            time.sleep(12)
        start = time.monotonic()
        model.cuda()
        move_optimizer("cuda")
        order = torch.randperm(
            len(ys[0]), generator=torch.Generator().manual_seed(args.seed + epoch)
        )
        for batch in order.split(256):
            prediction = model(xs[0][batch].cuda())
            loss = (prediction - ys[0][batch].cuda()).square().mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
        with torch.no_grad():
            pred = torch.cat([model(x.cuda()).cpu() for x in xs[1].split(256)])
            error = (pred - ys[1]).square().mean().item()
        model.cpu()
        move_optimizer("cpu")
        optimizer.zero_grad(set_to_none=True)
        torch.cuda.empty_cache()
        history.append(
            dict(
                epoch=epoch + 1,
                validation_mse=error,
                free_mib_before=memory,
                utilization_before=util,
                seconds=time.monotonic() - start,
            )
        )
        tmp = checkpoint.with_suffix(".pt.tmp")
        torch.save(
            dict(
                plan=plan,
                trainer_sources=trainer_sources,
                history=history,
                model=model.state_dict(),
                optimizer=optimizer.state_dict(),
            ),
            tmp,
        )
        tmp.replace(checkpoint)
        print(history[-1], flush=True)
        time.sleep(1)
    with torch.no_grad():
        weights = (
            torch.cat([model.folded(), model.bias[None], model.out[None]])
            .flatten()
            .tolist()
        )
    export(output, weights)
    save(
        MODELS / (args.name + ".json"),
        dict(
            **plan,
            trainer_sources=trainer_sources,
            history=history,
            sha256=digest(output),
            device=torch.cuda.get_device_name(0),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("parent")
    parser.add_argument("data", nargs="+")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--seed", type=int, default=12801)
    args = parser.parse_args()
    with locked("training"):
        train(args)
