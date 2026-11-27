"""Give one timed game at a time the PC. Rotate the least-tested opponent first."""

import argparse
from jobs import RESULTS, locked
from matches import run

OPPONENTS = {"minimal": "minimal02", "blunder": "blunder5", "weiss": "weiss08"}


def gauntlet(prefix, player, pairs, tc, seed):
    with locked("timed-gauntlet"):
        while True:
            schedules = []
            for suffix, opp in OPPONENTS.items():
                label = prefix + "-" + suffix
                folder = RESULTS / "matches" / label
                count = len(list(folder.glob("[0-9]*.json")))
                if count < pairs:
                    schedules.append((count, suffix, label, opp))
            if not schedules:
                return
            _, _, label, opp = min(schedules)
            a = argparse.Namespace(
                label=label,
                candidate=player,
                opponent=opp,
                pairs=pairs,
                seed=seed,
                tc=tc,
                nodes=None,
                sprt=None,
            )
            with locked("match-" + label):
                run(a, single_pair=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prefix")
    p.add_argument("player")
    p.add_argument("--pairs", type=int, default=24)
    p.add_argument("--tc", default="10+0.1")
    p.add_argument("--seed", type=int, default=712530)
    args = p.parse_args()
    gauntlet(args.prefix, args.player, args.pairs, args.tc, args.seed)
