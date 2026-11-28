# Follow one position through the engine

This walks through the playing engine in the order a position meets it: the board, move generation, the search, the network, and the self-play loop that trained the network. The measured numbers live in [RESULTS.md](../RESULTS.md); this page explains where they come from.

The repository holds two engines. The first one (0x88 board, `src/board.rs`, `src/eval.rs`, `src/game.rs`) was the project's first two sessions. It no longer plays, but it is kept as an independent second move generator: it replays every sampled self-play game and the earlier corpora, and `legacy-perft` runs its perft. Everything below is the bitboard engine that plays now.

## Board and rules

`src/position.rs` stores a position as six 64-bit sets (one per piece kind), two color sets, a 64-entry mailbox for "what stands on this square", the side to move, castling rights, the en-passant square, the move clocks and a Zobrist hash. Square 0 is a1 and square 63 is h8.

Moves are 16 bits: from, to and a four-bit flag for double pushes, castling, en passant and the four promotions (`Move`). `Position::make` copies the position and edits the copy, so there is no undo code. The hash is updated as pieces are put and removed; the en-passant file only enters the hash when a pawn could really capture there, so that repeated positions compare equal.

`src/attacks.rs` computes attacks. Knights, kings and pawns use lookup tables. Rooks and bishops use magic bitboards: the blockers on a piece's rays are multiplied by a 64-bit constant so that they land in the top bits, which index a table of attack sets. The constants are found at startup by a seeded random search over sparse numbers (`find_magics`), checked against slow ray walks in a unit test.

`Position::generate` produces pseudo-legal moves; the caller makes the move and keeps it only if the mover's king is not attacked (`legal_after`). Castling is generated only when the king is not in check and does not pass through an attacked square. In quiescence mode only captures and queen promotions are generated.

The rules are checked by perft: counting every leaf of the move tree to a fixed depth and comparing with published counts. `chess-engine perft-suite fixtures/perftsuite.epd 6` runs the full suite; its output is `results/v2/perft-suite.csv`.

`Position::see_ge` is static exchange evaluation: it plays out the capture sequence on one square, both sides always recapturing with their cheapest attacker and free to stop, and answers whether the first capture gains at least a threshold. X-ray attackers behind a moved slider are added as the occupancy changes.

## Search

`src/engine.rs`, `Searcher::search`, runs iterative deepening: depth one, two, three and so on until the node or time limit. From depth four each iteration starts with an aspiration window around the previous score and widens it on failure.

`negamax` is alpha-beta in negamax form. In order, a node:

1. returns a draw score for a repetition, the fifty-move rule or dead material;
2. probes the transposition table (`Table`): a stored score of sufficient depth with a usable bound ends the node outside principal-variation nodes, and the stored best move is tried first;
3. outside PV nodes and not in check, tries reverse futility pruning (static eval far above beta at low depth returns at once) and null-move pruning (pass, search reduced; if the opponent still cannot get below beta, cut). Null move is skipped when the side has only pawns, where passing can be best;
4. orders moves: hash move, captures that do not lose material by SEE (most valuable victim first), two killer moves per ply, quiet moves by history score, and losing captures last;
5. searches the first move with the full window and later moves with a null window (principal-variation search), re-searching when one surprises. Late quiet moves get a reduced depth from a log-log table (late-move reductions), less in PV nodes and for moves that give check, more when the position is not improving;
6. at low depth skips late quiet moves (late-move pruning) and quiet moves that cannot lift a poor static eval to alpha (futility pruning);
7. extends the search by one ply when the side to move is in check;
8. stores the result with its bound type in the table.

At depth zero `quiescence` searches captures and queen promotions only, skipping captures that SEE says lose material, so the static evaluation is only trusted in quiet positions. In check it searches every evasion, so mates at the horizon are found.

Each enhancement has a bit in `Limits::features` and the UCI option `SearchFeatures`. `scripts/search_gates.py` switched them on one at a time and kept each only after an SPRT win against the set without it, at fixed nodes per move. Fixed nodes make the result independent of machine load; it credits an addition for searching better per node, not for being fast. The table "Search additions" in RESULTS.md gives each test.

Time management (`src/uci.rs`, `parse_go`): plan about a thirtieth of the remaining clock plus most of the increment; stop starting new iterations after that "soft" budget and abort any iteration at a hard limit of three times it (never more than a third of the clock). Pondering ignores the clock until `ponderhit`, which restarts it.

## The network

`src/nnue.rs`. Each side's view has 768 binary inputs: twelve piece types relative to the viewer (own pawn ... enemy king) times 64 squares, flipped vertically for Black. A hidden layer of H units sums the weight rows of the active inputs plus a bias; this vector is the accumulator, one per view. The output squares each clipped hidden value (SCReLU), takes a dot product of the side to move's and the opponent's vectors with one of eight output rows (chosen by how many pieces remain), and scales to centipawns.

Why it can be updated cheaply: a move changes at most four inputs (a piece leaves a square, arrives on another, a captured piece disappears, a castling rook moves). The child's accumulator is the parent's plus and minus a few weight rows (`Accumulators::update`), instead of a sum over every piece. The search keeps one accumulator pair per ply.

Weights are integers: hidden values carry a factor of 255, output weights a factor of 64. `scripts/check_network.py` decodes stored positions in Python, runs the same integer arithmetic, and requires exact agreement with the engine's `eval-records` command.

The hand-written baseline, `nnue::material`, counts material only (100, 320, 330, 500, 900). It is used for the comparisons, and played the first bitboard self-play run.

## Where a training target comes from

`src/datagen.rs` plays the engine against itself. A game starts from the initial position with eight or nine uniformly random moves (openings that a short search already scores beyond three pawns are discarded), then each move is a search with a soft budget of 5,000 nodes. Games end by the rules, or are adjudicated when the score stays beyond 25 pawns for six plies or within a tenth of a pawn for twelve plies after move forty.

Every position where the side to move is not in check and the search chose a quiet move is saved as a 32-byte record: occupancy, one nibble per piece, the search score, the game result and the side to move. After the game the result is filled in. The trainer (`scripts/train_nnue.py`) predicts `0.4 × result + 0.6 × sigmoid(score / 400)` from the side to move, with mean squared error on the sigmoid of the network output. Two percent of each file is held out.

Work is split into numbered chunks of 64 games. A chunk is written to a temporary file and renamed when complete, so a stopped job resumes by skipping chunks that exist (`scripts/selfplay.py` freezes the binary and network by hash so a rebuild cannot change a running job).

The generations: n1 was trained on the first engine's self-play corpora, converted to the new record format (`scripts/legacy_records.py`). Each later network was trained on the self-play of its predecessor (plus the earlier data), and promoted only after an SPRT win over its parent at fixed nodes. The random-weights network n0 and the material evaluator are the baselines in the learning curve.

No other engine's games, evaluations, opening books or tablebases enter training. The opening suite (`2moves_v1.epd`) and the reference engines are used only in test matches.

## Rating

`scripts/rating.py` plays timed games against reference engines with published CCRL Blitz ratings (`fixtures/ccrl-blitz-ladder.tsv`, parsed from the list by `scripts/ccrl_rows.py`). Each opponent gets its own openings, each played with both colors. The fit finds the rating at which the expected total score against the listed ratings equals the observed total; the interval comes from resampling opening pairs. CPU load is sampled every two seconds while games run.

## Limits

- The local clock (10 seconds plus 0.1 per move) is much shorter than CCRL's, and this CPU is faster than CCRL's reference machine. Both engines in a game share the hardware, but strength differences need not be the same at different speeds. The interval treats the published ratings as exact.
- The PC is shared with other jobs; the recorded CPU load is the evidence on how quiet it was.
- The search is single-threaded. There are no endgame tablebases and no opening book.
- The self-play budget was a few million positions per generation. Larger budgets and deeper searches per move would very likely give better networks; how much better is unmeasured.
- The Lichess bridge is tested only against a local mock.

## Questions to test your explanation

1. How do you know the move generator is right? `fixtures/perftsuite.epd`, `Position::perft`, `results/v2/perft-suite.csv`; the old 0x88 generator in `src/board.rs` replays the self-play games independently (`scripts/data_summary.py`).
2. Where do the magic numbers come from, and were they copied? `attacks::find_magics`, seeded search at startup.
3. How is an illegal move rejected? `Position::legal_after` after `make`.
4. Why can a position repeat in the hash but not on the board? En-passant file handling in `Position::make` and `ep_capturable`.
5. What does the transposition table store and when does it overwrite? `Entry`, `Table::store`.
6. How are mate scores kept correct across transpositions? `to_table`, `from_table`.
7. Why is null-move pruning switched off without pieces? The `pieces != 0` condition in `negamax`.
8. What happens when the opponent cannot reach beta after a pass, but a real move would lose? Zugzwang; the null-move condition, and the verification is the SPRT in `results/v2/sprt/search-null-move`.
9. How much does each search feature reduce or prune, and was it worth it? `Limits::features`, `scripts/search_gates.py`, RESULTS.md "Search additions".
10. Why test at fixed nodes, and what does that hide? `scripts/sprt.py`; it hides speed differences, which the timed rating includes.
11. How is a losing capture identified? `Position::see_ge`.
12. What stops quiescence from exploding? Only captures and queen promotions, SEE filter, stand-pat cutoff: `Searcher::quiescence`.
13. How does the engine decide how long to think? `parse_go` in `src/uci.rs`, `Searcher::clock_expired`.
14. What does one hidden unit compute? `Accumulators::refresh`, `Network::output`.
15. Why is the update after a move cheap, and how is it checked? `Accumulators::update`; the test `incremental_updates_equal_a_full_refresh`.
16. How can you be sure the trained network is the one the engine runs? `scripts/check_network.py`, exact integer agreement.
17. What is the training target, and why mix result and score? `scripts/train_nnue.py`, `target()`.
18. Which positions are saved, and why skip checks and captures? `datagen::play`, the sampling condition.
19. How is a game adjudicated, and could that bias the targets? `datagen::play`, the win and draw runs.
20. Could the network have seen another engine's knowledge? Training inputs are listed in each `results/v2/models/*.json` receipt; all are `data/` self-play or the first engine's corpora.
21. How is a generation promoted? `results/v2/sprt/gen-*`.
22. Does the learned network beat counting material, and by how much? `results/v2/sprt/*-vs-material`.
23. How was the rating computed and what does the interval assume? `scripts/rating.py fit`.
24. Was the machine quiet during the rated games? The `cpu_load_percent` lists in `results/v2/rating/final/*.json`.
25. Is the shipping binary the one that was rated? `src/champion.rs`, `scripts/check_release.py`, `results/v2/release-equivalence.json`.
