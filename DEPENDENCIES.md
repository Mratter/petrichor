# Dependencies

The engine uses the Rust standard library. Cargo builds it offline with the MSVC toolchain pinned in [rust-toolchain.toml](rust-toolchain.toml). It links with the installed Visual Studio Build Tools and Windows SDK. The scripts use PowerShell and Python's standard library (Python 3.11 or later). Git keeps the local history.

## Match equipment

The [download manifest](scripts/assets.json) pins the upstream release or revision, archive SHA-256 and exact member to extract. The setup script verifies the archive before it installs a file in `.cache`. The [receipt](results/assets.json) records the extracted file hashes, runner version and each opponent's UCI handshake. The engine has no dependency on these files.

- Fastchess runs matches and supplies the SPRT implementation. [Official releases](https://github.com/Disservin/fastchess/releases)
- MinimalChess, Blunder and Weiss are opponents. We use official Windows binaries. Their published results can be checked against the rating list when the timed gauntlet is designed. [MinimalChess](https://github.com/lithander/MinimalChessEngine/releases) · [Blunder](https://github.com/deanmchris/blunder/releases) · [Weiss](https://github.com/TerjeKir/weiss/releases) · [CCRL](https://computerchess.org.uk/404/rating_list_all.html)
- Session three added MinimalChess 0.6, Blunder 6.1.0 and 7.1.0, and Weiss 0.10, 1.0 and 1.1 (the popcnt build, also used for Weiss 0.8 in the session-three gauntlet). Their ratings come from the CCRL Blitz list saved on 27 November 2026 and parsed by `scripts/ccrl_rows.py` into [fixtures/ccrl-blitz-ladder.tsv](fixtures/ccrl-blitz-ladder.tsv).
- The two-move EPD suite supplies paired opening positions for test matches. The manifest pins the official books repository at a specific commit. [Opening suite](https://github.com/official-stockfish/books)

Use the newer pinned MinimalChess and Blunder releases for fixed-node development. The check sends each opponent two node limits, waits for its move and records the largest node count it reported. An engine can report only completed search iterations. The probes establish observable stopping behavior. The older binaries are candidates for timed matches. [Node-limit probes](results/node-probes.json)

## Rule fixtures

[fixtures/perft.tsv](fixtures/perft.tsv) transcribes the six standard positions, the published mirror of the promotion position and their expected leaf totals. Each row starts at depth one. At depth zero the counter returns one for the current position. These fixtures are test inputs. [Perft Results](https://www.chessprogramming.org/Perft_Results)

The additional EPD regression suite is the data file published by EngineTests. The check verifies its SHA-256 and compares every listed depth. [Pinned fixture](https://github.com/TerjeKir/EngineTests/blob/a3e8bf803ec4a97bb06ed0ff00611772a05c3b75/testfiles/perftsuite.epd)

## Training and evaluation

PyTorch supplies tensor operations, autograd, Adam and CUDA execution for the project-written trainer. The training receipts store its build version and each GPU epoch. The engine's inference code uses integer arithmetic in Rust. The self-play generator and training code read only project-produced positions, scores and weights. The driver queries the installed NVIDIA driver through nvidia-smi before every epoch. This PC already had the CUDA-enabled PyTorch interpreter recorded in PROGRESS.md. The session-three trainer is [scripts/train_nnue.py](scripts/train_nnue.py); it also uses NumPy, which came with the same interpreter. [Training code](scripts/train.py) · [Official PyTorch builds](https://pytorch.org/get-started/previous-versions/)

Fastchess evaluates the pentanomial paired SPRT with the logistic Elo model. The fixed-length rating estimator and its opening-cluster intervals are project code. Weiss 0.8, Blunder 5.0.0 and MinimalChess 0.2 have published entries in the same edition of the CCRL Blitz list. The transcribed rows include the publisher's error bars. The MinimalChess adapter forwards the official executable's chosen move with lowercase UCI promotion spelling. [Pinned reference rows](fixtures/ccrl-blitz.tsv) · [CCRL Blitz](https://computerchess.org.uk/404/rating_list_all.html)

The archived Rust executables in results/engines are outputs of this project. The material and self-play baseline comes from commit 2756d63. The quiescence candidate and promotion adapter come from 9bfdffc. The self-play driver with quiescence enabled comes from commit 226cab1. The filenames give their SHA-256 hashes. Match manifests pin both executables and networks before playing. Windows process control, locking and CPU load sampling use Python's standard library and the operating system.

## Bridge and viewer

The Lichess bridge uses Python's standard-library HTTP client and the Bot API. Its loopback test starts a local HTTP server and a real UCI engine. The owner alone can supply a bot account and start a live session. [Lichess Bot API](https://lichess-org.github.io/api/)

The game viewer uses browser HTML, CSS and JavaScript. Rust computes every displayed board by replaying the recorded moves. The browser check uses the installed Python Playwright package and Microsoft Edge to open a local file and block network requests from that page. Ruff from the existing shared package cache formatted the Python scripts during development.
