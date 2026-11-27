# Progress

The local project reached M8 with generation three embedded in the release. All three learned generations passed their promotion tests, as did quiescence on the first learned network. The shipping defaults reproduced the tested player's best moves and search iterations on the release probes. The offline [learning curve and game viewer](web/index.html) and the [engine tour](docs/TOUR.md) are ready.

Generation three measured **863 Elo on the CCRL Blitz scale, with a 95% interval of 457–1,771**. It played 144 games at 10 seconds plus 0.1 seconds per move against MinimalChess 0.2, Blunder 5.0.0 and Weiss 0.8. Its 16 wins and 10 draws all came against MinimalChess. The estimator groups the games by their 24 shared openings and conditions on the published ratings. The local clock and hardware differ from CCRL's. [Rating, opening scores and CPU observations](results/timed-rating.json) · [Full results](RESULTS.md)

The starting position matched depth eight. The remaining middlegame worker was stopped to free its core. Its partial branches are in the local perft checkpoint. The deep tables identify the frozen binary that did that work. The owner accepted the full EPD suite as the rules evidence and closed further deep-perft work.

## What is running

All launches below use the project's Windows detached launcher. It closes inherited handles, connects stdin to the null device and sends stdout and stderr to the named log. Run commands from the repository root. Use `Get-Content .cache/<job>.log -Tail 6` to inspect them. Locks prevent duplicate writers. The expensive work uses frozen inputs.

- All project workers have exited. The headline driver played one game at a time and replayed 22 opening pairs after high CPU readings. The accepted games averaged 18.7% sampled CPU load and peaked at 54.1%. The `results/matches/headline-*` directories contain PGNs, referee output, accepted CPU samples and rejected load records.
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

For the final training and gate driver, launch `python -B scripts/jobs.py finalgen python -B scripts/final_generation.py E:/Alireza/sol-gpu-runtime/questions/Scripts/python.exe`. It reads complete corpora, restores an interrupted fit from its CPU checkpoint and resumes paired matches. The committed weights and PGNs suffice to regenerate the results without a GPU. Each model receipt identifies its parent, corpora, trainer revision, seed and completed epochs. The trainer source gives the batch size and optimizer settings. The CUDA runtime was reused read-only from the path in this command.

A missing match cache can be rebuilt from the frozen Rust executables, exported networks and pinned official releases. Each fixed-size job commits an opening pair atomically. SPRT uses Fastchess's pair checkpoint and keeps the PGN prefix included in its saved statistics.

To reproduce a generation, use the label, model, seed, game count and node budget from its `plan.json`. For example, the learned-policy generation used the following command.

```powershell
python -B scripts/jobs.py learn1 python -B scripts/generate.py learned1 results/models/g1early.nn 30000 512 1024 --workers 3
```

## Decisions and dead ends

The random evaluator lost every baseline game with quiescence off. The curve gives its one-sided upper limit. A second series keeps quiescence on for both players, including material. Generation three finished close to even with material under that control. The separate comparison against material with quiescence off includes the effect of search. All series use the same paired openings. Promotion schedules use their own seeds.

Fastchess caught MinimalChess emitting an uppercase promotion letter. Its first interrupted development run is retained under `devmaterial`. The replacement run uses the official executable behind a spelling adapter. The adapter lowercases only the bestmove line. The node-limited rig uses MinimalChess 0.4.1 and Blunder 8.5.5. Older releases exceeded their node limits in the probes and are used only with clocks.

Windows interrupted two detached child self-play processes. Complete games survived. The driver now creates worker subprocesses without a console and resumes from the first missing game. The export of an intermediate trainer checkpoint uses the CPU copy of the tensors. Training itself ran on CUDA.

The Lichess bridge completed its authenticated loopback mock. Live account access and play remain unverified, as requested. The local calibration is the available public-scale estimate. On the matched-search learning curve, generation three scored 20 wins, 41 draws and 19 losses against material at 512 nodes per move, or +4 Elo with a 95% interval of −147 to +156. These games leave the size of a weights-only advantage over material unresolved.

## Next three steps

1. Review the [learning curve](web/index.html) and replay a game from the random and final generations on the same opening.
2. Choose the public display name in `engine-name.txt` when ready.
3. Decide whether to create a Lichess bot account and start the tested bridge. The local experiment is complete.
