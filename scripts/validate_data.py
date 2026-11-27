"""Check game provenance, deterministic replay and integer inference from independent reads."""

import gzip
import hashlib
import json
import math
import struct
import statistics
import subprocess

from corpus import game_blobs
from jobs import ENGINE, RESULTS, save, restore_pin

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
PIECES = "PNBRQKpnbrqk"


def active(frame):
    return sorted(64 * PIECES.index(pc) + i for i, pc in enumerate(frame) if pc != ".")


def verify_batch(games):
    lines = [
        "\t".join(
            (START, " ".join(g["moves"]), " ".join(str(row[0]) for row in g["samples"]))
        )
        for g in games
    ]
    traces = subprocess.check_output(
        [ENGINE, "verify-games"], input="\n".join(lines), text=True
    ).splitlines()
    for game, trace in zip(games, traces, strict=True):
        result, reason, frames = trace.split("\t")
        if game["reason"] == "truncated":
            if len(game["moves"]) != 320 or game["result"] != 0 or result != "ongoing":
                raise ValueError("incorrect self-play truncation")
        elif (
            reason != game["reason"]
            or result != {-1: "0-1", 0: "1/2-1/2", 1: "1-0"}[game["result"]]
        ):
            raise ValueError("incorrect self-play outcome")
        for frame, (_, _, features) in zip(
            frames.split(), game["samples"], strict=True
        ):
            if active(frame) != sorted(features):
                raise ValueError(f"feature mismatch in game {game['seed']}")


def value(vals, features, scale):
    def hidden(indices, i):
        return min(
            scale, max(0, vals[768 * 16 + i] + sum(vals[f * 16 + i] for f in indices))
        )

    flip = [((f // 64 + 6) % 12) * 64 + (f % 64 ^ 56) for f in features]
    return (
        400
        * sum(
            (hidden(features, i) - hidden(flip, i)) * vals[769 * 16 + i]
            for i in range(16)
        )
        / (scale * scale)
    )


def check():
    evidence = {}
    fingerprints = {}
    held_out = {}
    probe = []
    probe_games = 0
    seeds = set()
    verify_fen = "5rk1/3p1p2/1p2p1p1/p1n1P2p/2P2P2/P1N1K1P1/7P/3R4 b - - 4 37"
    features = active(
        subprocess.check_output([ENGINE, "replay", verify_fen], text=True).strip()
    )
    for model in sorted((RESULTS / "models").glob("*.nn")):
        values = struct.unpack("<" + "h" * (770 * 16), model.read_bytes()[8:])
        expected = -int(value(values, features, 256))
        actual = int(subprocess.check_output([ENGINE, "evaluate", model, verify_fen]))
        if actual != expected:
            raise ValueError("integer inference differs from Python")
        evidence[model.name] = dict(rust=actual, python=expected)
    for folder in sorted((RESULTS / "selfplay").iterdir()):
        if not (folder / "throughput.json").exists():
            continue
        sha = hashlib.sha256()
        plan = json.loads((folder / "plan.json").read_text())
        batch = []
        games_replayed = 0
        samples_replayed = 0
        held_out[folder.name] = []
        for idx, blob in enumerate(game_blobs(folder)):
            sha.update(hashlib.sha256(blob).digest())
            g = json.loads(gzip.decompress(blob))
            if g["seed"] in seeds or g["seed"] != plan["seed"] + idx:
                raise ValueError("overlapping game seeds")
            seeds.add(g["seed"])
            if g["seed"] % 8 == 0:
                held_out[folder.name].extend(row[2] for row in g["samples"][:2])
                if folder.name == "learned2" and g["samples"]:
                    probe_games += 1
                    n = len(g["samples"])
                    for i in sorted({0, n // 2, n - 1}):
                        _, cp, features = g["samples"][i]
                        weight = 0 if g["reason"] == "truncated" else 0.35
                        target = (1 - weight) * math.tanh(cp / 400) + weight * g[
                            "result"
                        ]
                        probe.append((target, features))
            if idx == 0:
                net = (
                    "material"
                    if plan["model"] == "material"
                    else restore_pin(plan["model"] + ".nn")
                )
                engine = restore_pin(plan["engine"] + ".exe")
                args = [engine, "selfplay", str(g["seed"]), str(plan["nodes"]), net]
                if plan.get("quiescence"):
                    args.append("quiescence")
                lines = subprocess.check_output(args, text=True).splitlines()
                replay = [s[5:] for s in lines if s.startswith("move ")]
                samples = [list(s.split()) for s in lines if s.startswith("sample ")]
                samples = [
                    [int(p), int(v), list(map(int, f.split(",")))]
                    for _, p, v, f in samples
                ]
                if (
                    replay != g["moves"]
                    or samples != g["samples"]
                    or lines[-1] != f"end {g['result']} {g['reason']}"
                ):
                    raise ValueError("pinned self-play seed did not reproduce")
            batch.append(g)
            games_replayed += 1
            samples_replayed += len(g["samples"])
            if len(batch) == 64:
                verify_batch(batch)
                batch.clear()
        if batch:
            verify_batch(batch)
        if games_replayed != plan["games"]:
            raise ValueError("incomplete corpus")
        fingerprints[folder.name] = sha.hexdigest()
        evidence[folder.name] = dict(
            games_replayed=games_replayed,
            samples_replayed=samples_replayed,
            sha256=sha.hexdigest(),
        )
    for path in (RESULTS / "models").glob("*.json"):
        model = json.loads(path.read_text())
        fp = path.with_suffix(".f32")
        if fp.exists():
            vals = struct.unpack("<" + "f" * (770 * 16), fp.read_bytes())
            q = struct.unpack(
                "<" + "h" * (770 * 16), path.with_suffix(".nn").read_bytes()[8:]
            )
            if tuple(round(v * 256) for v in vals) != q:
                raise ValueError("published quantization differs from fitted weights")
            errors = [
                abs(value(vals, f, 1) - int(value(q, f, 256)))
                for label in model["data"]
                for f in held_out[label]
            ]
            evidence[path.stem + "-quantization"] = dict(
                positions=len(errors),
                mean_abs_cp=statistics.mean(errors),
                max_abs_cp=max(errors),
            )
        for label, sha in model.get("data", {}).items():
            if fingerprints.get(label) != sha:
                raise ValueError(f"training input changed for {path.name}")
    if probe:
        losses = {}
        for player in ("material", "g0", "g1early", "g2", "g3"):
            if player == "material":
                costs = (100, 320, 330, 500, 900, 0)
                cp = [
                    sum(costs[f // 64 % 6] * (1 if f < 384 else -1) for f in features)
                    for _, features in probe
                ]
            else:
                nn = RESULTS / "models" / (player + ".nn")
                if not nn.exists():
                    continue
                vals = struct.unpack("<" + "h" * (770 * 16), nn.read_bytes()[8:])
                cp = [int(value(vals, features, 256)) for _, features in probe]
            losses[player] = statistics.mean(
                (math.tanh(score / 400) - target) ** 2
                for score, (target, _) in zip(cp, probe, strict=True)
            )
        evidence["common_holdout"] = dict(
            source="learned2",
            games=probe_games,
            positions=len(probe),
            mse=losses,
            sampling="First, middle and last distinct sample indices of each held-out game",
        )
    save(RESULTS / "training-audit.json", evidence)


if __name__ == "__main__":
    check()
