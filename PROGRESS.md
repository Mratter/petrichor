# Progress

Generation three is the release. All three learned generations passed their promotion tests, as did quiescence on the first learned network. The shipping defaults reproduced the tested player's best moves and search iterations on the release probes. The [results](RESULTS.md) separate weights-only games from games with quiescence. The remaining measurement is the final load-qualified rating against published engines.

The starting position matched depth eight. The remaining middlegame worker was stopped to free its core. Its partial branches are in the local perft checkpoint. The deep tables identify the frozen binary that did that work. The owner accepted the full EPD suite as the rules evidence and closed further deep-perft work.

## What is running

All launches below use the project's Windows detached launcher. It closes inherited handles, connects stdin to the null device and sends stdout and stderr to the named log. Run commands from the repository root. Use `Get-Content .cache/<job>.log -Tail 6` to inspect them. Locks prevent duplicate writers. The expensive work uses frozen inputs.

- The only long-running job is the final timed gauntlet, named `headline`. Its driver plays one game at a time, repeats a whole pair if CPU load is high and rotates through the least-tested opponents. Accepted pairs with PGNs and CPU samples live in the `results/matches/headline-*` directories. Rejected CPU samples are saved in the worker's cache and imported when the results are regenerated.
- Generation one and two have partial timed runs because their successors passed independent node-limited gates. Those games stay with the players that played them. They do not contribute to the final estimate.
- GPU training and self-play finished. The deeper corpora each have one indexed archive. Duplicate working shards were removed after a byte-for-byte comparison with the archive. The earlier datasets remain inputs to the measured training history.
- The fixed-node development gauntlets have their own raw games. Fastchess, the self-play generator and the training loop all use local processes. The Lichess test uses only the loopback interface.

## Check and resume

Run `./scripts/check.ps1` to build the engine and regenerate the evidence. The local Rust build stays offline. Cached archives supply the official match equipment. There were no downloads over 20 MB this session. The CUDA runtime and browser were already on disk.

```powershell
python -B scripts/jobs.py headline python -B scripts/gauntlet.py headline g3-q
Get-Content .cache/headline.log -Tail 6
Get-ChildItem results/matches/headline-* -Directory | ForEach-Object { "$($_.Name) $(@(Get-ChildItem $_.FullName -Filter '0*.json').Count) pairs" }
```

For the final training and gate driver, launch `python -B scripts/jobs.py finalgen python -B scripts/final_generation.py E:/Alireza/sol-gpu-runtime/questions/Scripts/python.exe`. It reads complete corpora, restores an interrupted fit from its CPU checkpoint and resumes paired matches. The committed weights and PGNs suffice to regenerate the results without a GPU. The source corpus hashes and optimizer schedule are recorded in the model receipts. The CUDA runtime was reused read-only from the path in this command.

A missing match cache can be rebuilt from the frozen Rust executables, exported networks and pinned official releases. Each fixed-size job commits an opening pair atomically. SPRT uses Fastchess's pair checkpoint and keeps the PGN prefix included in its saved statistics.

To reproduce a generation, use the label, model, seed, game count and node budget from its `plan.json`. For example, the learned-policy generation used the following command.

```powershell
python -B scripts/jobs.py learn1 python -B scripts/generate.py learned1 results/models/g1early.nn 30000 512 1024 --workers 3
```

## Decisions and dead ends

The random evaluator lost every baseline game with quiescence off. The curve gives its one-sided upper limit. A second series keeps quiescence on for both players, including material. Generation three finished close to even with material under that control. The separate comparison against material with quiescence off includes the effect of search. All series use the same paired openings. Promotion schedules use their own seeds.

Fastchess caught MinimalChess emitting an uppercase promotion letter. Its first interrupted development run is retained under `devmaterial`. The replacement run uses the official executable behind a spelling adapter. The adapter lowercases only the bestmove line. The node-limited rig uses MinimalChess 0.4.1 and Blunder 8.5.5. Older releases exceeded their node limits in the probes and are used only with clocks.

Windows interrupted two detached child self-play processes. Complete games survived. The driver now creates worker subprocesses without a console and resumes from the first missing game. The export of an intermediate trainer checkpoint uses the CPU copy of the tensors. Training itself ran on CUDA.

The Lichess bridge completed its authenticated loopback mock. There is no online account, bot session or live rating.

## Next three steps

1. Finish all planned low-load opening pairs against MinimalChess, Blunder and Weiss.
2. Fit the frozen CCRL Blitz anchors and publish the conditional interval, anchor sensitivity and load readings.
3. Run the full checks on the release and commit the final results. Account creation and live Lichess play remain owner decisions.
