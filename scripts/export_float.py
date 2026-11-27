"""Keep a portable float32 copy of the fitted weights for the quantization audit."""

import argparse
import struct
from jobs import CACHE
from network import MODELS


def export(run, name):
    checkpoint = CACHE / (run + ".pt")
    output = MODELS / (name + ".f32")
    if checkpoint.exists():
        import torch

        with torch.serialization.safe_globals([torch.torch_version.TorchVersion]):
            state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        m = state["model"]
        folded = m["rows"] + m["offset"].repeat_interleave(64, dim=0)
        values = torch.cat([folded, m["bias"][None], m["out"][None]]).flatten().tolist()
    else:
        values = struct.unpack("<" + "f" * (770 * 16), output.read_bytes())
    quantized = struct.pack(f"<{len(values)}h", *[round(v * 256) for v in values])
    if (MODELS / (name + ".nn")).read_bytes() != b"CHESSN01" + quantized:
        raise ValueError("checkpoint differs from the released network")
    if checkpoint.exists():
        tmp = output.with_suffix(".f32.tmp")
        tmp.write_bytes(struct.pack(f"<{len(values)}f", *values))
        tmp.replace(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("name")
    a = p.parse_args()
    export(a.run, a.name)
