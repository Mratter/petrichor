# Progress

The engine now plays through UCI with an embedded self-play network. The first learned weights passed the paired gate against random weights. A second gate accepted quiescence on the learned weights. The fixed-length matches and their uncertainty are in [the results](RESULTS.md). The public-scale estimate needs a complete load-qualified gauntlet.

The starting position matched depth eight. The remaining middlegame worker was stopped to free its core. Its partial branches are in the local perft checkpoint. The deep tables identify the frozen binary that did that work. The owner accepted the full EPD suite as the rules evidence and closed further deep-perft work.

## What is running

All launches below use the project's Windows detached launcher. It closes inherited handles, connects stdin to the null device and sends stdout and stderr to the named log. Run commands from the repository root. Use `Get-Content .cache/<job>.log -Tail 6` to inspect them. Locks prevent duplicate writers. The expensive work uses frozen inputs.

- `train2` fits the second generation. The trainer reads the GPU's free memory and utilization before each epoch, saves the optimizer and weights together, and releases its tensors between epochs. The Torch interpreter is an existing installation used read-only.
- The three `timed1-*` jobs test the accepted first network with quiescence. Each game uses the same fixed clock. Each opponent sees the same sampled openings and plays both colors. The driver discards a whole pair on high load. The pair files in `results/matches` contain the accepted CPU readings and PGNs. Rejected readings are under `.cache/match-*/discarded.ndjson`.
- `delta1` and `deltaq` independently measure the first accepted changes at a fixed sample size. They exit when their planned pairs finish.
- The two bootstrap datasets and the first learned self-play dataset are complete. The logs are `bootstrap`, `randomgames` and `learn1`. The later epochs of the first fit were stopped after the early checkpoint passed its gate. The GPU budget went to games from the learned policy and its successor's training.

## Check and resume

Run `./scripts/check.ps1` to build the engine and regenerate the evidence. The local Rust build stays offline. Cached archives supply the official match equipment. There were no downloads over 20 MB this session. The CUDA runtime and browser were already on disk.

```powershell
$torchPython = 'E:/Alireza/sol-gpu-runtime/questions/Scripts/python.exe'
python -B scripts/jobs.py train2 $torchPython -B scripts/train.py g2 g1early bootstrap learned1 --epochs 4 --seed 12802
python -B scripts/jobs.py timed1-minimal python -B scripts/matches.py timed1-minimal g1early-q minimal02 --tc 10+0.1 --pairs 24 --seed 712530
python -B scripts/jobs.py timed1-blunder python -B scripts/matches.py timed1-blunder g1early-q blunder5 --tc 10+0.1 --pairs 24 --seed 712530
python -B scripts/jobs.py timed1-weiss python -B scripts/matches.py timed1-weiss g1early-q weiss08 --tc 10+0.1 --pairs 24 --seed 712530
```

The second generation starts from the committed early weights. The training receipt pins the corpus by the hash of its ordered game shards. A missing training checkpoint starts that fit from its recorded parent. A missing local match cache can be rebuilt from the frozen Rust executables, exported networks and pinned official releases. Each fixed-size job commits an opening pair atomically. SPRT uses Fastchess's pair checkpoint and keeps the PGN prefix included in its saved statistics.

To reproduce a generation, use the label, model, seed, game count and node budget from its `plan.json`. For example, the learned-policy generation used the following command.

```powershell
python -B scripts/jobs.py learn1 python -B scripts/generate.py learned1 results/models/g1early.nn 30000 512 1024 --workers 3
```

## Decisions and dead ends

The random evaluator lost every fixed-budget baseline game. Report its one-sided upper limit. A finite point estimate would require evidence of some score. Compare all generations against the same material opponent, then use independent openings for promotion decisions.

Fastchess caught MinimalChess emitting an uppercase promotion letter. Its first interrupted development run is retained under `devmaterial`. The replacement run uses the official executable behind a spelling adapter. The adapter lowercases only the bestmove line. The node-limited rig uses MinimalChess 0.4.1 and Blunder 8.5.5. Older releases exceeded their node limits in the probes and are used only with clocks.

Windows interrupted two detached child self-play processes. Complete games survived. The driver now creates worker subprocesses without a console and resumes from the first missing game. The export of an intermediate trainer checkpoint uses the CPU copy of the tensors. Training itself ran on CUDA.

The Lichess bridge completed its authenticated loopback mock. There is no online account, bot session or live rating.

## Next three steps

1. Finish the second GPU fit, run its paired gate against the accepted model, and measure its point on the learning curve.
2. Finish the timed gauntlet on the final accepted version during low CPU load. Report the fitted rating, interval, conditions and opponents together.
3. Rebuild the results, check the offline replay in a browser and record the final checkpoint.

