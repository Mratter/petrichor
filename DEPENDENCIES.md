# Dependencies

The engine uses the Rust standard library. Cargo builds it offline with the MSVC toolchain pinned in [rust-toolchain.toml](rust-toolchain.toml). It links with the installed Visual Studio Build Tools and Windows SDK. The scripts use PowerShell and Python's standard library (Python 3.11 or later). Git keeps the local history.

## Match equipment

The [download manifest](scripts/assets.json) pins the upstream release or revision, archive SHA-256 and exact member to extract. The setup script verifies the archive before it installs a file in `.cache`. The [receipt](results/assets.json) records the extracted file hashes, runner version and each opponent's UCI handshake. The engine has no dependency on these files.

- Fastchess runs matches and supplies the SPRT implementation. [Official releases](https://github.com/Disservin/fastchess/releases)
- MinimalChess, Blunder and Weiss are opponents. We use official Windows binaries. Their published results can be checked against the rating list when the timed gauntlet is designed. [MinimalChess](https://github.com/lithander/MinimalChessEngine/releases) · [Blunder](https://github.com/deanmchris/blunder/releases) · [Weiss](https://github.com/TerjeKir/weiss/releases) · [CCRL](https://computerchess.org.uk/404/rating_list_all.html)
- The two-move EPD suite supplies paired opening positions for test matches. The manifest pins the official books repository at a specific commit. [Opening suite](https://github.com/official-stockfish/books)

Use the newer pinned MinimalChess and Blunder releases for fixed-node development. The check sends each opponent two node limits, waits for its move and records the largest node count it reported. An engine can report only completed search iterations. The probes establish observable stopping behavior. The older binaries are candidates for timed matches. [Node-limit probes](results/node-probes.json)

## Rule fixtures

[fixtures/perft.tsv](fixtures/perft.tsv) transcribes the six standard positions, the published mirror of the promotion position and their expected leaf totals. Each row starts at depth one. At depth zero the counter returns one for the current position. These fixtures are test inputs. [Perft Results](https://www.chessprogramming.org/Perft_Results)

The additional EPD regression suite is the data file published by EngineTests. The check verifies its SHA-256 and compares every listed depth. [Pinned fixture](https://github.com/TerjeKir/EngineTests/blob/a3e8bf803ec4a97bb06ed0ff00611772a05c3b75/testfiles/perftsuite.epd)
