"""Export an intermediate CPU checkpoint while later GPU epochs wait for the card."""

import argparse
import torch
from jobs import CACHE, digest, save
from network import MODELS, export


def freeze(run, epoch, name):
    with torch.serialization.safe_globals([torch.torch_version.TorchVersion]):
        state = torch.load(CACHE / (run + ".pt"), map_location="cpu", weights_only=True)
    if epoch == 0:
        epoch = len(state["history"])
    if len(state["history"]) != epoch:
        raise ValueError("checkpoint has a different number of epochs")
    m = state["model"]
    folded = m["rows"] + m["offset"].repeat_interleave(64, dim=0)
    path = MODELS / (name + ".nn")
    export(
        path, torch.cat([folded, m["bias"][None], m["out"][None]]).flatten().tolist()
    )
    save(
        MODELS / (name + ".json"),
        dict(
            **state["plan"],
            history=state["history"],
            exported_epoch=epoch,
            sha256=digest(path),
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("run")
    p.add_argument("epoch", type=int)
    p.add_argument("name")
    a = p.parse_args()
    freeze(a.run, a.epoch, a.name)
