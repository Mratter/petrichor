# A chess engine trained on its own games

The engine in this repository plays standard chess through UCI. Its built-in evaluator started with random weights and learned from games played on this PC. A material counter supplied the first search targets. Later games used the learned network itself. The Rust executable contains its weights and needs no data files to play.

The [learning curve and game viewer](web/index.html) show what changed after training. Open the file locally in a browser. The [results](RESULTS.md) give the scores, opponents, budgets and uncertainty. The fixed-node row against material answers a different question from a timed rating against published engines. The engine has never played on Lichess.

<!-- measured:start -->

## Measured strength

The load-qualified timed gauntlet has not yet produced a complete estimate.

Both players use the same search within each row. Each generation faces a material counter with quiescence switched on or off for both sides.

| Player | Opponent | Nodes per move | Games | Elo difference [95% interval] |
|---|---|---:|---:|---|
| Random weights | Material | 512 | 80 | unbounded [−∞, -406] |
| Random weights + quiescence | Material + quiescence | 512 | 80 | -759 [-2215, -336] |
| Generation one | Material | 512 | 80 | -142 [-317, 13] |
| Generation one + quiescence | Material + quiescence | 512 | 80 | -61 [-219, 89] |
| Generation two | Material | 512 | 80 | -89 [-251, 62] |
| Generation two + quiescence | Material + quiescence | 512 | 80 | -103 [-268, 49] |
| Generation three | Material | 512 | 80 | -35 [-189, 115] |
| Generation three + quiescence | Material + quiescence | 512 | 80 | 4 [-147, 156] |

At 512 nodes per move, generation three scored 4 [-147, 156] Elo against material when both searched tactical continuations. Against material with those continuations disabled, the same release scored 221 [54, 424] Elo (80 games per comparison). The matched-search interval spans zero.

<!-- measured:end -->

## Run it

From PowerShell in this directory, run `./scripts/check.ps1`. The script builds with the pinned Rust toolchain, runs the rules fixtures and exercises the engine as a UCI subprocess. It checks the training inputs against their receipts and rebuilds the match tables and game frames. Match equipment is cached locally. See [dependencies](DEPENDENCIES.md) before restoring equipment on a metered connection.

The displayed name lives in `engine-name.txt`. Point a UCI GUI at `target/release/chess-engine.exe`, or start it in a terminal. Enter these commands and wait for `bestmove` before entering `quit`.

```text
uci
isready
position startpos moves e2e4 c7c5
go nodes 2048
```

## Local Lichess rehearsal

Run `python -B scripts/check_bridge.py` to play through the loopback mock. The test covers both colors, the challenge filter, a game-stream reconnect and duplicate updates. The bridge uses the embedded release by default. Starting it against Lichess requires the owner's bot account, a token in the process environment and the explicit live-start switch. The mock uses a local fixture credential.

## What it learned

Search knows the rules, how to prune a move that cannot improve the result, and which captures to try first. The network learns the position score at the end of that search. Its inputs identify pieces and squares. Each training target mixes the engine's own search score with the game result. A game stopped at the self-play length cap supplies only the search score.

This bootstrap gives the learner some of the material counter's preferences. Search targets are also noisy at small node budgets. The held-out loss measures how closely the network predicts those targets. Match results measure how well it plays. A larger budget could supply deeper targets and more distinct endings. The size of any resulting rating gain is unmeasured.

The reference engines appear only in matches. The self-play generator starts from the ordinary opening position and varies play with seeded random moves. The public opening suite is confined to testing. Training uses the GPU when it has room, and each generation has a game-level provenance record.

See the [engine tour](docs/TOUR.md) for the code and the [progress log](PROGRESS.md) for running jobs and resume commands.

