# Progress

## Where it stands (28 November 2026, end of session three)

The playing engine is now a bitboard engine with a modern alpha-beta search and a 768→512×2→8-bucket network (generation four, n4), embedded in the release. Numbers are in [RESULTS.md](RESULTS.md); the headline is in `results/v2/rating-final.json` (800 games at 10+0.1 against Weiss 0.8, Blunder 8.5.5, Weiss 0.10, 1.0 and 1.1, 400 openings). `./scripts/check.ps1` passes.

Code map (details in [docs/TOUR.md](docs/TOUR.md)):

- `src/attacks.rs`, `src/position.rs`: magic bitboards, copy-make, Zobrist, SEE. EPD suite: `results/suite.csv`.
- `src/engine.rs`: search; each enhancement is a `SearchFeatures` bit, all eight accepted by SPRT (`results/v2/search-gates.json`).
- `src/nnue.rs`: integer network with incremental accumulators; `scripts/check_network.py` checks it against the trainer.
- `src/datagen.rs`, `scripts/selfplay.py`: threaded, chunked, resumable self-play into `data/` (git-ignored; summaries with replay checks in `results/v2/selfplay/`).
- `scripts/train_nnue.py`: CUDA trainer; receipts in `results/v2/models/`.
- `scripts/sprt.py`, `scripts/search_gates.py`, `scripts/rating.py`, `scripts/speed.py`, `scripts/report_v2.py`.
- The first engine (0x88, `src/board.rs`, `src/eval.rs`) is kept only to replay data and as an independent perft (`legacy-perft`). Its results stay in `results/` under their old names.

Generations: n1 (128 hidden, legacy corpora) → n2 (256, n1 self-play) → n3 (384) → n4 (512, 11.7M positions). Each beat its parent by SPRT at 20,000 nodes.

## What is running

Nothing. The orchestrator stopped the n4 self-play job at about 04:55 on 28 November 2026 so
the PC would be idle; its finished chunks are in `data/n4-play/`. Generation five is optional
(the release already exceeds the target). To continue it, start the same job again:

```powershell
python -B scripts/jobs.py sp-n4 python -B scripts/selfplay.py n4-play results/v2/models/n4.nn --nodes 5000 --chunks 2000 --games 64 --threads 6 --seed 51
Get-Content .cache/sp-n4.log -Tail 3
(Get-ChildItem data/n4-play/*.bin).Count   # about 6,000 positions per chunk
```

Rerun the same command to resume after a stop (finished chunks are kept; the plan refuses changed parameters). Stop it before any timed rating.

## Next steps

1. When `data/n4-play` holds about 3–4M positions: train n5, e.g. `E:/Alireza/sol-gpu-runtime/questions/Scripts/python.exe -B scripts/train_nnue.py n5 --data data/n4-play data/n3-play data/n2-play data/n1-play data/legacy --hidden 512 --epochs 15`, check it with `scripts/check_network.py`, then gate: `python -B scripts/sprt.py gen-n5-vs-n4 n5=current:results/v2/models/n5.nn:255 n4=current:results/v2/models/n4.nn:255 --nodes 20000`.
2. If n5 passes: `n5-vs-material` as for the others, embed it in `src/champion.rs`, update `PROMOTED` in `scripts/check_release.py`, stop self-play, and rerun the gauntlet under a new label (then point `report_v2.py` and `check_release.py` at it).
3. The display name is Petrichor (`engine-name.txt`, chosen by the owner on 28 November 2026). The Lichess bot account is PetrichorBot, started by the owner with `scripts/go-live.ps1` on 15 December 2026. The bridge can now challenge other bots (`--seek`), tested against the mock only.

## Downloads this session (all under 20 MB, logged in `results/download-usage.json`)

CCRL Blitz list page (2.4 MB); MinimalChess 0.6 (8.9 MB); Blunder 6.1.0 and 7.1.0 (2.4 and 2.5 MB); Weiss 0.10, 1.0 and 1.1 (about 0.45 MB each). Training reused the CUDA PyTorch runtime at `E:/Alireza/sol-gpu-runtime/questions` read-only.

## Decisions and dead ends

- Thread budget 8: self-play 6, tests 2; self-play was stopped for the speed measurement and the rated games.
- The previous agent's unfinished, ungated search patch on the old engine was saved to `.cache/codex-unfinished-search.patch` and not applied; the new engine replaced that work.
- Weiss rungs use the official popcnt build (also for Weiss 0.8 in this gauntlet; the session-two gauntlet used its no-popcnt build).
- MinimalChess 0.4.1/0.6, Blunder 5–7 were probed but not used in the final ladder: the engine scored above 80% against them.
- The rated binary predates three output-only engine changes (root draw handling, stop bookkeeping, the final `info` line); `scripts/check_release.py` confirms the release picks the same moves as the rated binary.
- The quantized networks differ from their float versions by about 10 cp on average (output weights at 1/64 resolution); a finer output scale may help.
