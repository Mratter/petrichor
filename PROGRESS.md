# Progress

M0 is complete. M1 passes the full EngineTests EPD suite at every listed depth. The separate standard-position tables publish deeper records for the opening position and the middlegame. Those two rows are still open. The [generated results](RESULTS.md) show the highest contiguous depth verified for each position beside the highest published depth.

There is no rating estimate or error bar. The engine has played no rating games. Search, self-play, training and the Lichess bridge are ahead.

## Run the checks

From PowerShell at the repository root, run `./scripts/check.ps1`. It finds the pinned Rust toolchain through rustup, builds offline, runs the unit tests, restores and verifies the match equipment, probes UCI node limits and checks the published perft fixtures. It regenerates the tables from measured counts. On a fresh checkout it needs the network for missing official archives. The reference binaries and opening suite live in `.cache`; the Rust engine never opens them.

The quick standard-position pass defaults to depth four. The EPD regression suite always covers every published depth. The check also imports completed, matching deep-run evidence. A fresh checkout can verify the committed root-move sums without the machine's cache. To repeat the direct standard pass at another depth, pass `-Depth`. Large depths can take far longer than a session.

## Background work

One single-threaded perft worker is running the next tier, comprising the opening position at depth eight and the middlegame at depth seven. It exits after both jobs. It shares no search state with training or opponents. There are no matches or GPU jobs.

Check `.cache/deep-next.log` and `.cache/deep-next.err`. The JSON file matching `.cache/perft-*.json` holds completed root moves, including moves from the current position. The worker computes a branch, writes a temporary file and replaces the checkpoint. An interruption costs at most the branch in flight. A file lock prevents two drivers from working the same queue. The worker uses its own copy of the release binary so rebuilding the project cannot change a run in progress.

To resume after a reboot, run the check first, then run this command from the repository root. The command returns after starting the worker. Inspect the logs or the checkpoint after startup.

```powershell
Start-Process -FilePath (Get-Command python.exe).Source -ArgumentList '-B','scripts/deep_perft.py','--max-nodes','300000000000' -WorkingDirectory (Get-Location).Path -WindowStyle Hidden -RedirectStandardOutput '.cache/deep-next.log' -RedirectStandardError '.cache/deep-next.err'
```

A missing cache starts a fresh calculation. The driver compares complete board positions when it reuses a subtree, omitting the halfmove clock because perft ignores draw claims. Its memory cache has a fixed entry limit. The maximum node count selects entire published test cases. It never truncates a count.

## Decisions and dead ends

- The Cargo identifier is provisional. The owner can choose the displayed name when the UCI interface is added.
- MinimalChess 0.2, Blunder 5.0.0 and Weiss 0.7 answer UCI but search past the requested node budgets. Weiss 2.0 also overshot during selection. Keep the older pins for timed testing. Use MinimalChess 0.4.1 and Blunder 8.5.5 for fixed-node development. The check records their responses in [the probe results](results/node-probes.json). The last completed iteration can report fewer nodes than the engine visited.
- GitHub rate-limited unauthenticated release API requests. Its official release pages and asset links worked. The RoCE test site failed certificate verification. The EPD suite came from the pinned EngineTests publication.
- The published record depths remain part of the target. The current worker has a finite ceiling so it yields the shared PC. Completing a smaller suite cannot certify those remaining rows.

## Next three steps

1. Let the worker finish the opening and middlegame jobs. Rerun `./scripts/check.ps1` and commit the resulting deep counts.
2. Use the recorded branch times to size another feasible perft tier. Keep outstanding record depths explicit.
3. Build the M2 material baseline and UCI search with fixed-node and stop-command tests. Keep the first baseline binary for the learning curve.
