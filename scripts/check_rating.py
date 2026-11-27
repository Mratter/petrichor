"""Check interval tails, coverage and recovery of a known rating on unequal anchors."""

import math
import statistics

from headline import fit
from report import elo, score_interval


def check():
    ratings = [1000, 1600, 2400]
    for actual in (900, 1650, 2500):
        points = statistics.mean(1 / (1 + 10 ** ((r - actual) / 400)) for r in ratings)
        if not math.isclose(fit(points, ratings), actual, abs_tol=1e-8):
            raise ValueError("rating does not recover the known logistic score")
    if elo(0.5) != 0 or fit(0, ratings) is not None or fit(1, ratings) is not None:
        raise ValueError("equal or unanimous score mishandled")
    for n in (8, 24, 40):
        intervals = [score_interval(k / n, n) for k in range(n + 1)]
        edge = 0.025 ** (1 / n)
        if not math.isclose(intervals[-1][0], edge) or not math.isclose(
            intervals[0][1], 1 - edge
        ):
            raise ValueError("unanimous confidence limit differs from its exact form")
        for j in range(1, 100):
            p = j / 100
            coverage = sum(
                math.comb(n, k) * p**k * (1 - p) ** (n - k)
                for k, (lo, hi) in enumerate(intervals)
                if lo <= p <= hi
            )
            if coverage < 0.95 - 1e-12:
                raise ValueError("opening-level interval undercovers binary outcomes")


if __name__ == "__main__":
    check()
