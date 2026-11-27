# Results

The direct perft check matched all 35 position-depth counts.

Raw counts and tool receipts are in [results](results/).

Deep counts include archived runs of the perft binary identified in [the branch totals](results/deep-perft.json).

| Standard position | Verified through depth | Nodes at that depth | Deepest published |
|---|---:|---:|---:|
| start | 8 | 84,998,978,956 | 15 |
| kiwipete | 6 | 8,031,647,685 | 6 |
| rook-ending | 8 | 3,009,794,393 | 8 |
| promotions | 6 | 706,045,033 | 6 |
| promotions-mirror | 6 | 706,045,033 | 6 |
| underpromotion | 5 | 89,941,194 | 5 |
| middlegame | 6 | 6,923,051,137 | 9 |

The EPD regression suite matched all 762 published counts across 127 positions. [Raw counts](results/suite.csv)

## Timed rating

The load-qualified timed gauntlet has not yet produced a complete estimate.

## Playing strength

Fixed-node Elo measures a difference against the named opponent at the stated budget. The 95% interval treats both colors of each opening as one observation.

| Player | Opponent | Budget per move | Games | W / D / L | Elo difference [95% interval] |
|---|---|---:|---:|---|---|
| Random weights | Material | 512 nodes | 80 | 0 / 0 / 80 | unbounded [−∞, -406] |
| Generation one (early) | Material | 512 nodes | 80 | 16 / 17 / 47 | -142 [-317, 13] |
| Generation one (early) + quiescence | Material | 512 nodes | 80 | 43 / 25 / 12 | 142 [-13, 317] |
| Generation one (early) | Random weights | 512 nodes | 80 | 80 / 0 / 0 | unbounded [406, +∞] |
| Generation one (early) + quiescence | Generation one (early) | 512 nodes | 80 | 55 / 18 / 7 | 241 [70, 453] |
| Material | Blunder 8.5.5 | 2,048 nodes | 32 | 1 / 0 / 31 | -597 [-2055, -156] |
| Material | MinimalChess 0.4.1 | 2,048 nodes | 32 | 0 / 0 / 32 | unbounded [−∞, -234] |

### Sequential tests

Fastchess uses paired logistic Elo, a zero-Elo null, and 5% error probabilities on either side. Each test stops at its first decision or its recorded game cap.

| Candidate | Previous | Nodes/move | Alternative (Elo) | Games | Final LLR | Bounds | Decision |
|---|---|---:|---:|---:|---:|---|---|
| Generation one (early) | Random weights | 512 | 35 | 62 | 2.97 | -2.94, 2.94 | accept |
| Generation one (early) + quiescence | Generation one (early) | 512 | 35 | 62 | 2.97 | -2.94, 2.94 | accept |
| Material + quiescence | Material | 512 | 35 | 62 | 2.96 | -2.94, 2.94 | accept |

## Self-play

| Dataset | Games | Sampled positions | Finished by mate | Capped games | Measured games/hour |
|---|---:|---:|---:|---:|---:|
| bootstrap | 320 | 12,101 | 135 | 54 | 56,050 (3 workers) |
| learned1 | 512 | 16,316 | 399 | 30 | 55,977 (3 workers) |
| random0 | 96 | 4,169 | 12 | 17 | 38,877 (2 workers) |

The throughput column covers the last uninterrupted batch in each run. A capped game contributes search targets only.

| Network | GPU epochs completed | Training positions | Held-out positions | Final held-out MSE |
|---|---:|---:|---:|---:|
| Generation one (early) | 3 | 14,209 | 2,061 | 0.0771 |
