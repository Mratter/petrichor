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

## Bitboard engine (session three)

The bitboard move generator matched all 762 published counts of the EPD suite (the suite table above is produced by it). [Raw counts](results/suite.csv)

**The release (generation four) scored an estimated 2795 Elo on the CCRL Blitz scale, 95% interval 2771–2819**, from 800 games at 10+0.1 seconds on 400 openings, each played with both colors, against Blunder 8.5.5 64-bit (2662), Weiss 0.10 64-bit (2847), Weiss 0.8 64-bit (2608), Weiss 1.0 64-bit (2896), Weiss 1.1 64-bit (2986).

Whole-machine CPU load during the games, including the six games themselves, averaged 39.3% with a peak of 60.5%; 0 games were lost on time. The interval resamples opening pairs and treats the published ratings as exact. The local clock is shorter than CCRL's and the hardware differs. [Raw games and load samples](results/v2/rating/) · [Fit](results/v2/rating-final.json)

| Opponent | CCRL Blitz | Games | W / D / L | Score | Performance |
|---|---:|---:|---|---:|---:|
| Blunder 8.5.5 64-bit | 2662 | 160 | 90 / 27 / 43 | 64.7% | 2767 |
| Weiss 0.10 64-bit | 2847 | 160 | 66 / 18 / 76 | 46.9% | 2825 |
| Weiss 0.8 64-bit | 2608 | 160 | 89 / 28 / 43 | 64.4% | 2711 |
| Weiss 1.0 64-bit | 2896 | 160 | 53 / 26 / 81 | 41.2% | 2835 |
| Weiss 1.1 64-bit | 2986 | 160 | 27 / 40 / 93 | 29.4% | 2834 |

The per-opponent performances run from 2711 to 2835. That spread is wider than the interval above, so the interval understates the uncertainty: it reflects sampling noise only, not how well each published rating carries over to this clock and hardware.

A separate 48-game probe on 24 other openings, run by the orchestrator against Weiss 0.10 64-bit and Weiss 0.8 64-bit while self-play was using six threads, estimated 2695 (2602–2793). [Fit](results/v2/rating-orchestrator-probe.json)

### Learned evaluation against material at equal nodes

Both sides use the full search at 20,000 nodes per move on random openings from the suite, both colors per opening. Elo is Fastchess's estimate with its 95% error.

| Network | Hidden units | Training positions | Games | W / D / L | Elo against material |
|---|---:|---:|---:|---|---|
| Random weights | 128 | 0 | 400 | 0 / 0 / 400 | −∞ (no points for the loser) |
| Generation one | 128 | 2,112,629 | 400 | 318 / 43 / 39 | +300 ± 43 |
| Generation two | 256 | 5,548,216 | 400 | 352 / 19 / 29 | +389 ± 54 |
| Generation three | 384 | 8,187,007 | 400 | 371 / 11 / 18 | +482 ± 72 |
| Generation four | 512 | 11,690,713 | 400 | 383 / 10 / 7 | +604 ± 94 |

### Promotion tests between generations

Each network was accepted only after an SPRT against its parent (elo0 0, elo1 10, α = β = 0.05, 20,000 nodes).

| Candidate | Parent | Games | W / D / L | Final LLR | Elo | Decision |
|---|---|---:|---|---:|---|---|
| Generation two | Generation one | 210 | 156 / 17 / 37 | 2.97 | +223 ± 55 | accept |
| Generation three | Generation two | 264 | 178 / 23 / 63 | 2.95 | +162 ± 47 | accept |
| Generation four | Generation three | 356 | 196 / 63 / 97 | 2.96 | +99 ± 32 | accept |

### Search additions

Each addition was tested against the accepted set without it, at 20,000 nodes per move with the first network (SPRT elo0 0, elo1 10, α = β = 0.05). Fixed nodes reward a feature for searching better per node, not for speed.

| Addition | Games | W / D / L | Final LLR | Elo | Decision |
|---|---:|---|---:|---|---|
| Transposition table | 148 | 148 / 0 / 0 | 2.95 | +∞ (no points for the loser) | accept |
| Killer and history move ordering | 534 | 288 / 64 / 182 | 2.99 | +70 ± 28 | accept |
| Principal-variation search and aspiration windows | 788 | 394 / 107 / 287 | 2.96 | +47 ± 23 | accept |
| Null-move pruning | 702 | 351 / 105 / 246 | 2.95 | +52 ± 24 | accept |
| Late-move reductions | 288 | 171 / 45 / 72 | 2.95 | +124 ± 38 | accept |
| Static exchange evaluation | 342 | 173 / 96 / 73 | 2.95 | +105 ± 32 | accept |
| Check extension | 1384 | 554 / 379 / 451 | 2.96 | +26 ± 15 | accept |
| Reverse futility, futility and late-move pruning | 224 | 141 / 46 / 37 | 2.95 | +175 ± 44 | accept |

### Speed

Both engines searched the same 20 positions for 1000 ms each, alternating. Mean CPU load 19.2%. [Raw](results/v2/speed.json)

| Engine | Nodes per second | Mean depth | Median depth |
|---|---:|---:|---:|
| First engine, generation three | 1,135,743 | 6.2 | 6.0 |
| Bitboard engine, release network | 2,175,089 | 18.9 | 18.0 |

### Self-play data

| Dataset | Played by | Nodes per move | Games | Positions | Decisive | Median plies |
|---|---|---:|---:|---:|---:|---:|
| material0 | Material | 5,000 | 6,080 | 807,136 | 25% | 100 |
| n1-play | Generation one | 5,000 | 30,976 | 2,958,197 | 69% | 135 |
| n2-play | Generation two | 5,000 | 37,440 | 3,622,572 | 70% | 134 |
| n3-play | Generation three | 5,000 | 38,208 | 3,781,512 | 67% | 135 |
| legacy (first engine's corpora) | First engine | 768–4,096 | 70,464 | 2,155,743 | | |

The bitboard engine's own self-play totals 112,704 games and 11,169,417 positions. Positions are recorded when the side to move is not in check and the search chose a quiet move; the target blends the game result with the search score. A sample of each dataset was replayed with the independent 0x88 move generator: every move was legal and every rule-based ending matched.

## First engine (sessions one and two)

The tables below are the earlier 0x88 engine's results, kept as history. Its frozen binaries replay them.

## Timed rating

**Generation three + quiescence scored an estimated 863 Elo [95% interval 457, 1771]** at 10+0.1 seconds, across 144 games against Blunder 5.0.0 64-bit, MinimalChess 0.2 64-bit, Weiss 0.8 64-bit.

Mean sampled CPU load was 18.7%, with a peak of 54.1%. The load rule excluded 22 additional pairs. Moving every anchor to its published lower or upper rating gives point estimates of 841 and 885.

| Official release | CCRL Blitz anchor | Games | W / D / L | Score | Fitted score | Mean CPU | Peak CPU |
|---|---:|---:|---|---:|---:|---:|---:|
| Blunder 5.0.0 64-bit | 2016 (+20/−20) | 48 | 0 / 0 / 48 | 0.0% | 0.1% | 18.9% | 49.5% |
| MinimalChess 0.2 64-bit | 908 (+22/−22) | 48 | 16 / 10 / 22 | 43.8% | 43.6% | 18.7% | 54.1% |
| Weiss 0.8 64-bit | 2608 (+17/−17) | 48 | 0 / 0 / 48 | 0.0% | 0.0% | 18.5% | 45.1% |

All the engine's points came against MinimalChess 0.2 64-bit. Its 48 games at 10+0.1 seconds against that opponent alone give 864 Elo [95% interval 660, 1059].

The fit makes the mean logistic score against the three listed ratings equal the observed mean. The confidence interval treats each shared opening across all opponents and both colors as one sample. It conditions on the published ratings. Engine speed, hardware and the shorter local clock add systematic uncertainty. [CCRL Blitz](https://computerchess.org.uk/404/rating_list_all.html)

## Playing strength

Fixed-node Elo measures a difference against the named opponent at the stated budget. The 95% interval treats both colors of each opening as one observation.

| Player | Opponent | Budget per move | Games | W / D / L | Elo difference [95% interval] |
|---|---|---:|---:|---|---|
| Random weights | Material | 512 nodes | 80 | 0 / 0 / 80 | unbounded [−∞, -406] |
| Generation one | Material | 512 nodes | 80 | 16 / 17 / 47 | -142 [-317, 13] |
| Generation one + quiescence | Material | 512 nodes | 80 | 43 / 25 / 12 | 142 [-13, 317] |
| Generation two | Material | 512 nodes | 80 | 21 / 18 / 41 | -89 [-251, 62] |
| Generation two + quiescence | Material | 512 nodes | 80 | 47 / 24 / 9 | 179 [20, 366] |
| Generation three | Material | 512 nodes | 80 | 30 / 12 / 38 | -35 [-189, 115] |
| Generation three + quiescence | Material | 512 nodes | 80 | 47 / 31 / 2 | 221 [54, 424] |
| Generation one | Random weights | 512 nodes | 80 | 80 / 0 / 0 | unbounded [406, +∞] |
| Generation two + quiescence | Generation one + quiescence | 512 nodes | 80 | 39 / 17 / 24 | 66 [-84, 225] |
| Generation three + quiescence | Generation two + quiescence | 512 nodes | 80 | 37 / 22 / 21 | 70 [-80, 230] |
| Generation one + quiescence | Generation one | 512 nodes | 80 | 55 / 18 / 7 | 241 [70, 453] |
| Generation three + quiescence | Blunder 8.5.5 | 2,048 nodes | 32 | 0 / 0 / 32 | unbounded [−∞, -234] |
| Generation three + quiescence | MinimalChess 0.4.1 | 2,048 nodes | 32 | 3 / 4 / 25 | -293 [-721, -15] |
| Material | Blunder 8.5.5 | 2,048 nodes | 32 | 1 / 0 / 31 | -597 [-2055, -156] |
| Material | MinimalChess 0.4.1 | 2,048 nodes | 32 | 0 / 0 / 32 | unbounded [−∞, -234] |
| Random weights + quiescence | Material + quiescence | 512 nodes | 80 | 1 / 0 / 79 | -759 [-2215, -336] |
| Generation one + quiescence | Material + quiescence | 512 nodes | 80 | 13 / 40 / 27 | -61 [-219, 89] |
| Generation two + quiescence | Material + quiescence | 512 nodes | 80 | 11 / 35 / 34 | -103 [-268, 49] |
| Generation three + quiescence | Material + quiescence | 512 nodes | 80 | 20 / 41 / 19 | 4 [-147, 156] |

### Sequential tests

Fastchess uses paired logistic Elo, a zero-Elo null, and 5% error probabilities on either side. Each test stops at its first decision or its recorded game cap.

| Candidate | Previous | Nodes/move | Alternative (Elo) | Games | Final LLR | Bounds | Decision |
|---|---|---:|---:|---:|---:|---|---|
| Generation one | Random weights | 512 | 35 | 62 | 2.97 | -2.94, 2.94 | accept |
| Generation two + quiescence | Generation one + quiescence | 512 | 35 | 292 | 3.1 | -2.94, 2.94 | accept |
| Generation three + quiescence | Generation two + quiescence | 512 | 35 | 106 | 2.95 | -2.94, 2.94 | accept |
| Generation one + quiescence | Generation one | 512 | 35 | 62 | 2.97 | -2.94, 2.94 | accept |
| Material + quiescence | Material | 512 | 35 | 62 | 2.96 | -2.94, 2.94 | accept |

## Self-play

| Dataset | Self-play evaluator | Nodes per move | Games | Sampled positions | Finished by mate | Capped games | Measured games/hour |
|---|---|---:|---:|---:|---:|---:|---:|
| bootstrap | Material | 768 | 320 | 12,101 | 135 | 54 | 56,050 (3 workers) |
| learned1 | Generation one | 1,024 | 512 | 16,316 | 399 | 30 | 55,977 (3 workers) |
| learned2 | Generation two + quiescence | 2,048 | 2048 | 61,062 | 1724 | 43 | 26,228 (2 workers) |
| random0 | Random weights | 768 | 96 | 4,169 | 12 | 17 | 38,877 (2 workers) |
| scale4 | Generation three + quiescence | 4,096 | 65536 | 1,999,011 | 55195 | 1505 | 124,643 (8 workers) |
| tactical1 | Generation one + quiescence | 2,048 | 2048 | 67,253 | 1646 | 96 | 24,759 (2 workers) |

The throughput column covers the last uninterrupted batch in each run. A capped game contributes search targets only.

| Network | GPU epochs completed | Training positions | Held-out positions | Final held-out MSE |
|---|---:|---:|---:|---:|
| Generation one | 3 | 14,209 | 2,061 | 0.0771 |
| Generation two | 4 | 24,778 | 3,639 | 0.0709 |
| Generation three | 4 | 122,517 | 17,899 | 0.0668 |

The distinct corpora contain 70,560 self-play games and 2,159,912 sampled positions. Reusing a corpus in a later fit counts it once here.

### Predicting the same held-out positions

Every evaluator below scored the same 766 positions from 256 held-out games in the learned2 corpus. The audit takes the first, middle and last available sample of each game and compares the engine's prediction with the self-play training target. Lower mean squared error indicates a closer fit. The promotion tests use game scores.

| Evaluator | Mean squared error |
|---|---:|
| Material | 0.1203 |
| Random weights | 0.5842 |
| Generation one | 0.0988 |
| Generation two | 0.0843 |
| Generation three | 0.0796 |
