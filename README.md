# A chess engine trained on its own games

The engine in this repository plays standard chess through UCI. It is written from scratch in Rust: bitboard move generation, an alpha-beta search, and a small neural network evaluation that was trained only on positions from the engine's own self-play on this PC. The Rust executable contains its weights and needs no data files to play.

The [results](RESULTS.md) give every score, opponent, budget and interval. The [learning curve and game viewer](web/index.html) is a local page; open it in a browser. The [engine tour](docs/TOUR.md) walks through the code. The engine has never played on Lichess.

<!-- measured:start -->

## Measured strength

(Filled in by `scripts/check.ps1`.)

<!-- measured:end -->

## What the limits are

- The rating comes from local games at 10 seconds plus 0.1 seconds per move, against official release binaries of engines with published CCRL Blitz ratings. CCRL uses a longer clock and slower reference hardware. Both players in each game share this PC, but a rating at a different speed can differ. The interval treats the published ratings as exact.
- The PC is shared with other work. CPU load was sampled throughout the rated games and is reported with the result.
- The search uses one thread. There is no opening book and no endgame tablebase.
- Each network generation saw a few million self-play positions. The networks improved with each generation; how far a larger budget would carry them is unmeasured.

## Run it

From PowerShell in this directory, run `./scripts/check.ps1`. It builds with the pinned Rust toolchain, runs the unit tests and the perft fixtures, exercises the engine as a UCI subprocess and with Fastchess's compliance test, checks the release against the rated binary, replays recorded games with the independent first-engine move generator, and regenerates RESULTS.md, this file's measured section and the web page data. Match equipment is cached locally. See [dependencies](DEPENDENCIES.md) before restoring equipment on a metered connection.

The displayed name lives in `engine-name.txt`. Point a UCI GUI at `target/release/chess-engine.exe`, or start it in a terminal:

```text
uci
isready
position startpos moves e2e4 c7c5
go movetime 1000
```

Other commands: `chess-engine bench --movetime 100`, `chess-engine perft 5 "<fen>"`, `chess-engine perft-suite fixtures/perftsuite.epd 6`, and `chess-engine datagen ...` (see `scripts/selfplay.py`).

## How it learned

1. The first engine (sessions one and two, kept in the repository) produced about two million self-play positions with a weak search.
2. The new engine's first network was trained on those positions. Every later network was trained on games the previous network played against itself, at 5,000 nodes per move from random eight- or nine-move openings.
3. Each training target mixes the game result with the engine's own search score for that position.
4. A network was promoted only after it beat its parent in a sequential test at a fixed node budget. Every search enhancement was accepted the same way.

The reference engines appear only in test matches. The public opening suite is used only for testing. No other engine's games, evaluations, books or tablebases were used anywhere.

## Local Lichess rehearsal

Run `python -B scripts/check_bridge.py` to play through the loopback mock. The test covers both colors, the challenge filter, a game-stream reconnect and duplicate updates. Starting it against Lichess requires the owner's bot account, a token in the process environment and the explicit live-start switch.

See the [progress log](PROGRESS.md) for running jobs and resume commands.
