# Progress

## Where it stands (28 November 2026, session three)

The first engine (0x88 board, 16-wide network, 863 Elo [457, 1,771]) is kept as history; its results remain in `results/` and its frozen binaries in `.cache`. Session three replaced the playing engine with a bitboard engine:

- `src/attacks.rs`, `src/position.rs`: magic bitboards (magics found at startup by a seeded search), copy-make, Zobrist hashing, SEE. The full EPD suite (762 counts) matches: `results/v2/perft-suite.csv`. The old 0x88 generator stays as `legacy-perft` and replays the earlier corpora.
- `src/engine.rs`: iterative deepening, aspiration windows, PVS, transposition table, killers and history, null move, LMR, SEE in quiescence and ordering, check extension, reverse futility, futility and late-move pruning. Each addition has a bit in `SearchFeatures` and was accepted by SPRT [0, 10] at 20,000 nodes: `results/v2/search-gates.json`.
- `src/nnue.rs`: 768 -> H per view, SCReLU, eight material output buckets, integer inference with incremental accumulators. `scripts/check_network.py` checks the engine against the trainer's integer model.
- `src/datagen.rs` + `scripts/selfplay.py`: threaded, chunked, resumable self-play. Data lives in `data/` (git-ignored, large); plans are in `data/<label>/plan.json`.
- `scripts/train_nnue.py`: CUDA trainer, receipts in `results/v2/models/`.
- `scripts/sprt.py`, `scripts/search_gates.py`, `scripts/rating.py`, `scripts/speed.py`: tests, timed gauntlet and speed comparison.

Generations: n1 (hidden 128) trained on the 2.16M legacy positions converted by `scripts/legacy_records.py`; +300 ±43 Elo against material at 20,000 nodes (`results/v2/sprt/n1-vs-material`). n2 (hidden 256) trained on n1 self-play.

## Running and resuming

Run from the repository root. Each job is resumable by rerunning the same command (plans refuse changed parameters).

```powershell
python -B scripts/jobs.py sp-n1 python -B scripts/selfplay.py n1-play results/v2/models/n1.nn --nodes 5000 --chunks 2000 --games 64 --threads 6 --seed 21
Get-Content .cache/sp-n1.log -Tail 3
```

Training uses the CUDA runtime read-only at `E:/Alireza/sol-gpu-runtime/questions/Scripts/python.exe`.

## Downloads this session

CCRL Blitz list page (2.4 MB), MinimalChess 0.6 (8.9 MB), Blunder 7.1.0 (2.5 MB), Blunder 6.1.0 (2.4 MB): all below 20 MB, pinned in `scripts/assets.json`, logged in `results/download-usage.json`.

## Decisions

- Thread budget is 8: self-play 6, tests 2; self-play pauses for the timed rating.
- The unfinished, ungated search patch on the old engine was saved to `.cache/codex-unfinished-search.patch` and not applied.
