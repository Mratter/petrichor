# Progress

M0 is complete. The Rust release binary builds locally, the pinned tools start, and `./scripts/check.ps1` verifies legal move counts and writes [RESULTS.md](RESULTS.md). Run it from PowerShell. On a fresh checkout the script restores the archives from their official URLs. The check uses the rustup installation in the user profile if Cargo is absent from PATH.

M1 is in progress. The ordinary check covers every standard diagram and the published mirror through depth four. [fixtures/perft.tsv](fixtures/perft.tsv) also contains the larger published counts. Use `./scripts/check.ps1 -Depth 5` for a longer run. The report always states the depth that was executed.

There is no rating estimate or error bar. No matches or training jobs have run. No background work is running.

Next, extend verification to deeper counts, test special-move state transitions, then build the material baseline and UCI search. The temporary Cargo package identifier is technical. The owner can choose the displayed engine name later.

The public GitHub API rate-limited release discovery. The official release pages and asset downloads worked.
