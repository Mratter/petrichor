"""Resolve the main line in order. An unfinished or negative gate keeps the incumbent."""

import argparse
import json
from pathlib import Path
from jobs import RESULTS, ROOT, digest, save


def select():
    incumbent = "g0"
    log = []
    for gate in ("gate1", "gateq1", "gate2", "gate3"):
        folder = RESULTS / "matches" / gate
        decision = folder / "decision.json"
        if not decision.exists():
            break
        plan = json.loads((folder / "plan.json").read_text())
        result = json.loads(decision.read_text())
        if (
            plan["opponent"] != incumbent
            or plan["sprt"] is None
            or plan["tc"] is not None
        ):
            raise ValueError(f"unexpected predecessor or control in {gate}")
        if result["decision"] == "accept":
            model = plan["candidate"].removesuffix("-q")
            weights = RESULTS / "models" / (model + ".nn")
            candidate = plan["engines"][1 : plan["engines"].index("-engine", 1)]
            tested = [
                Path(s.split("=", 1)[1]).stem
                for s in candidate
                if s.startswith("option.EvalFile=")
            ]
            if tested != [digest(weights)]:
                raise ValueError(f"{gate} tested different weights")
            incumbent = plan["candidate"]
        log.append(dict(gate=gate, decision=result["decision"], incumbent=incumbent))
    return incumbent, log


def apply():
    label, log = select()
    model = label.removesuffix("-q")
    weights = RESULTS / "models" / (model + ".nn")
    q = label.endswith("-q")
    text = (
        f"// Selected by scripts/promote.py from the recorded SPRT decisions.\n"
        f'pub const WEIGHTS: &[u8] = include_bytes!("../results/models/{model}.nn");\n'
        f"pub const QUIESCENCE: bool = {str(q).lower()};\n"
    )
    (ROOT / "src/champion.rs").write_text(text)
    save(
        RESULTS / "champion.json",
        dict(player=label, sha256=digest(weights), quiescence=q, decisions=log),
    )
    print(label)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true")
    if p.parse_args().apply:
        apply()
    else:
        print(select()[0])
