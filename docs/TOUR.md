# Follow one position through the engine

## Board and rules

The board stores each rank in a sixteen-slot row. The first eight slots hold squares. A knight can add the same offset from any square, then test the destination with the 0x88 mask. White pieces have positive codes and black pieces have negative codes. The board carries both king squares, side to move, castling rights, the en passant target and the halfmove clock. A move holds its source, destination and promotion. [Board representation and FEN reader](../src/board.rs)

Move generation first finds a plausible move, applies it to a copy, then checks whether the player's king is attacked. A castling move also checks the king's starting and crossing squares. En passant removes a pawn from a square other than the destination. The final king-safety test sees the opened file. Perft calls this same generator recursively and counts leaves. Published totals, the engine's counts and the deeper archived root-move sums are available side by side. [Rules](../src/board.rs) · [Measured counts](../RESULTS.md)

## Search and the clock

Each search depth starts from the root. Negamax changes the sign of a child's score because the side to move changes. Alpha is the best score a player can already secure. Beta is the score at which its parent will choose a different branch. When a child reaches beta, the remaining siblings cannot change that parent's choice. The next iteration tries the previous best move first. Captures and promotions receive ordering priority. [Search](../src/search.rs)

At the horizon, quiescence can continue a capture sequence. A side in check must try evasions. Otherwise the evaluator supplies a stand-pat score and the search can try captures and promotions. A fixed extension limit keeps a forcing sequence from growing without bound. Every extra position spends the same node budget as a normal search position. The paired gate on the learned network tested this trade-off directly. [Search gates](../RESULTS.md)

The controller retains the last fully searched iteration. An interrupted search with a tiny budget has a legal fallback. Clock allocation considers the side's remaining time, increment and moves to the next time control. The UCI input loop can answer a readiness query or set the stop flag while the search thread runs. A pondering search starts its clock when the GUI reports a hit. [UCI controller](../src/uci.rs) · [Protocol transcripts](../results/uci.json)

## What gets evaluated

Each active feature names a piece color, type and square. The same hidden weights look at the position from both players' perspectives. Black's view swaps colors and flips ranks. Each view sums its active feature rows, adds a bias and clips the hidden values. A linear readout scores the difference between the two views. At a leaf the engine returns that score from the side to move's perspective. Castling rights, repetition and the clock matter to search and the rules. The static network sees only piece placement. [Integer evaluator](../src/eval.rs)

Moving a knight changes just its old and new feature rows. A capture also subtracts the victim. Promotion, castling and en passant have their own changed-square handling. The parent keeps its accumulator when a child is searched. The fast path therefore has no undo operation that can contaminate a sibling. The unit test compares incremental values with a complete refresh, including special moves. The audit independently decodes an exported network and scores a black-to-move position in Python. [Accumulator test](../src/eval.rs) · [Inference audit](../results/training-audit.json)

## Where a target comes from

A game starts at the standard initial board. A seeded opening prefix and occasional later exploratory moves provide variety. On searched moves, the generator samples positions and the last completed iteration's score. It records moves and the outcome at the end of the game. The data includes draws by repetition and the halfmove rule. A hard length cap has a separate termination label. Each gzip shard represents one complete game. An interrupted worker can repeat that seed. [Self-play](../src/selfplay.rs) · [Shard writer](../scripts/generate.py)

The trainer expresses targets from White's perspective. It compresses the search score through a hyperbolic tangent and blends it with the game result. It discards the outcome term on truncated games. Game seeds decide which entire games go into validation. Positions from the same opening can recur across different games. During training, a shared piece-type offset lets evidence about a rook transfer across squares. The exporter folds that offset into the piece-square rows before quantization. [Trainer](../scripts/train.py) · [Binary format](../scripts/network.py)

The corpus audit plays every recorded move from the initial board, checks the game ending and compares every sampled feature list with the pieces on that board. It also runs the original generator on the first seed of each corpus and checks its search scores. The common holdout table then compares all generations on the same positions from games excluded from fitting. [Replay](../src/replay.rs) · [Audit records](../results/training-audit.json)

## Which changes earned a place

The learning curve has two series. In one, both players stop at the nominal search horizon. In the other, both can search tactical continuations. Each generation plays the same material evaluator on the same paired openings at a fixed node budget. Separate SPRTs decide promotion. The fixed-length head-to-head matches below estimate the size of accepted changes independently of the stopping decision. A player that wins or loses every game has only a one-sided bound. [Change ledger](../RESULTS.md) · [Frozen gate games](../results/matches/)

<!-- measured:start -->

| Player | Opponent | Nodes per move | Games | Elo difference [95% interval] |
|---|---|---:|---:|---|
| Generation one | Random weights | 512 | 80 | unbounded [406, +∞] |
| Generation two + quiescence | Generation one + quiescence | 512 | 80 | 66 [-84, 225] |
| Generation three + quiescence | Generation two + quiescence | 512 | 80 | 70 [-80, 230] |
| Generation one + quiescence | Generation one | 512 | 80 | 241 [70, 453] |

<!-- measured:end -->

Timed games answer the hardware-dependent question. Each reference has an official executable and a frozen rating-list row. Both colors play the same opening. High-load pairs are discarded as a unit. The calibration fits one rating against the whole field. Changing hardware or clock speed may shift it, and a local calibration cannot confer an official list rating. [Rating fit](../scripts/headline.py) · [Reference rows](../results/rating-anchors.json)

To reproduce the interval, average the points earned on each opening. For the timed estimate this average includes both colors against every opponent. Let `s` be the mean of those opening scores and `n` the number of openings. Each score lies between zero and one. The retained population means `p` satisfy `n × D(s || p) ≤ log(2/α)`, where `D` is binary relative entropy and `α` is the two-sided error probability. This bounded-score interval allows the games on one opening to move together. It can be wide with few openings. The rating calculation converts each endpoint to the Elo at which the expected score against the field equals that endpoint. [Interval calculation](../scripts/report.py) · [Opening scores and fitted values](../results/timed-rating.json)

## Questions to test your explanation

1. How does the engine detect a knight jumping off the board? Follow `offset` in [board.rs](../src/board.rs).
2. Why store both king squares? Follow the safety test in [legal_moves](../src/board.rs).
3. Which captured rook changes castling rights? Follow `castle_mask` in [board.rs](../src/board.rs).
4. Could an en passant capture uncover check? See the pinned-pawn test in [board.rs](../src/board.rs).
5. Can an unusable en passant target prevent repetition? Trace `same_position` in [board.rs](../src/board.rs).
6. Which draw conditions end self-play? Read `drawn` and `dead_material` in [game.rs](../src/game.rs).
7. How do you know all generated moves are legal? Trace the published fixture comparison in [check.py](../scripts/check.py) and identify what finite tests leave open.
8. Which scores reverse sign? Follow the recursive call in [search.rs](../src/search.rs).
9. When is a sibling skipped? Follow the alpha and beta comparisons in [search.rs](../src/search.rs).
10. What happens to a partial iteration? Find the exit from the root loop in [search.rs](../src/search.rs).
11. Can quiescence stand pat in check? Inspect the horizon branch in [search.rs](../src/search.rs).
12. What spends a node? Follow `Tree::visit` in [search.rs](../src/search.rs).
13. Can a GUI stop a search without closing the engine? Follow the worker and its atomic flags in [uci.rs](../src/uci.rs).
14. When does a ponder search start using time? Follow the clock initialization in [search.rs](../src/search.rs).
15. How does the model treat a black rook on the seventh rank? Derive its feature indexes in [eval.rs](../src/eval.rs).
16. What happens to the accumulator on castling? Follow `after` in [eval.rs](../src/eval.rs).
17. How can a bad export be detected? Compare the independent readers in [validate_data.py](../scripts/validate_data.py).
18. Which code can supply training positions? Follow the engine invocation in [generate.py](../scripts/generate.py).
19. Why keep a separate cap outcome? Follow its weight in [train.py](../scripts/train.py).
20. Can the same game's next move enter validation? Inspect the seed split in [train.py](../scripts/train.py).
21. How does training resume without losing Adam's state? Follow the checkpoint write and restore in [train.py](../scripts/train.py).
22. Why test both colors? Inspect the verified pair and the interval's sampling unit in [report.py](../scripts/report.py).
23. How can a stronger-looking candidate fail promotion? Follow the terminal SPRT decision in [matches.py](../scripts/matches.py).
24. What does the rating error bar leave out? Find the anchor sensitivity and conditioned score model in [headline.py](../scripts/headline.py).
25. What happens when a game reconnects after a move was sent? Follow `submitted` in [bridge.py](../scripts/bridge.py) and its [loopback test](../scripts/check_bridge.py).

