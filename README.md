# Petrichor: a chess engine trained on its own games

Petrichor plays standard chess through UCI. It is written from scratch in Rust: bitboard move generation, an alpha-beta search, and a small neural network evaluation that was trained only on positions from the engine's own self-play on this PC. The Rust executable contains its weights and needs no data files to play.

The [results](RESULTS.md) give every score, opponent, budget and interval. The [learning curve and game viewer](web/index.html) is a local page; open it in a browser. The [engine tour](docs/TOUR.md) walks through the code. The engine's Lichess account is PetrichorBot (live since 15 December 2026); its Lichess games are not part of the measured results here.

<!-- measured:start -->

## Measured strength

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

### Speed

Both engines searched the same 20 positions for 1000 ms each, alternating. Mean CPU load 19.2%. [Raw](results/v2/speed.json)

| Engine | Nodes per second | Mean depth | Median depth |
|---|---:|---:|---:|
| First engine, generation three | 1,135,743 | 6.2 | 6.0 |
| Bitboard engine, release network | 2,175,089 | 18.9 | 18.0 |


<!-- measured:end -->

## What the limits are

- The rating comes from local games at 10 seconds plus 0.1 seconds per move, against official release binaries of engines with published CCRL Blitz ratings. CCRL uses a longer clock and slower reference hardware. Both players in each game share this PC, but a rating at a different speed can differ. The interval treats the published ratings as exact.
- The PC is shared with other work. CPU load was sampled throughout the rated games and is reported with the result.
- The search uses one thread. There is no opening book and no endgame tablebase.
- Each network generation saw a few million self-play positions. The networks improved with each generation; how far a larger budget would carry them is unmeasured.

## Run it

From PowerShell in this directory, run `./scripts/check.ps1`. It builds with the pinned Rust toolchain, runs the unit tests and the perft fixtures, exercises the engine as a UCI subprocess and with Fastchess's compliance test, checks the release against the rated binary, replays recorded games with the independent first-engine move generator, and regenerates RESULTS.md, this file's measured section and the web page data. Match equipment is cached locally. See [dependencies](DEPENDENCIES.md) before restoring equipment on a metered connection.

The displayed name, Petrichor, lives in `engine-name.txt`; the executable keeps its build name. Point a UCI GUI at `target/release/chess-engine.exe`, or start it in a terminal:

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

Run `python -B scripts/check_bridge.py` to play through the loopback mock. The test covers both colors, the challenge filter, a game-stream reconnect, duplicate updates, and seeking: challenging another bot, being declined, challenging the next one, and honoring Lichess's rate-limit replies. Starting it against Lichess requires the owner's bot account, a token in the process environment and the explicit live-start switch. `scripts/go-live.ps1` does those steps for the owner: it asks for the token without showing or storing it, upgrades a fresh account to a bot after a typed confirmation, and starts the bridge. By default the bridge also challenges other online bots to rated 3+2 games while idle (one challenge a minute at most, 60 games a day at most); `-Casual`, `-Seek 60+1` and `-AnswerOnly` change that.

See the [progress log](PROGRESS.md) for running jobs and resume commands.
