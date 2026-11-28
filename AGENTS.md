# Brief: a chess engine that learned only from its own games

Working name: to be chosen by the owner later. Keep the name in one place.

## What this is

A chess engine written from scratch in Rust: move generation, search, and a neural
network evaluation trained **only on positions from the engine's own self-play**. No
positions scored by another engine, no downloaded networks, no opening books or endgame
tablebases built by others. Everything it knows about chess beyond the rules, it learned
by playing itself on this PC.

Its strength is measured against engines with published ratings, and it is prepared to
play on Lichess, where anyone can see its rating and challenge it.

The owner's earlier reinforcement-learning projects trained small policies in simulators.
This is the same idea taken to a domain with an objective, public measure of strength.

## Outside judges

1. **Move-generation correctness**: exact node counts on the standard perft positions to
   the depths published for them.
2. **Strength, measured properly.** Every change to search or evaluation is accepted or
   rejected by a sequential probability ratio test over games against the previous
   version, with the bounds recorded. No change goes in on intuition.
3. **A rating on a known scale.** Gauntlets at fixed time controls against several
   open-source engines whose ratings are published on a public rating list, using their
   official release binaries, with an opening suite to vary the games. Headline: the
   estimated rating with its error bar, the opponents, the time control and the number of
   games. Reference engines are opponents only; nothing of theirs is used for training.
4. **Learning curve.** Rating against generations of self-play: a random-weights network
   at generation zero, then each retrained network. This curve is the centre of the
   write-up.
5. **Lichess, prepared but not started.** Implement the UCI protocol fully and set up the
   bridge to Lichess's bot interface. Creating the account and going online need the
   owner and their token. **Prepare it, test it against a local mock, and stop there.**

## From-scratch boundary

Write yourself: board representation, move generation, the search and all its
enhancements, time management, the UCI interface, the self-play data generator, the
network architecture, its training code, and the fast inference code in the engine.

Allowed: PyTorch for training the network. The Rust standard library and small utilities.
A standard match runner and SPRT tool for testing. Public opening suites for testing
variety only, never for training.

Not allowed: any other engine's evaluations, networks, training data, opening books or
tablebases in training or at play time. No chess libraries for move generation or
search.

Reading papers, the chess programming literature and documentation is expected. Do not
copy source code from other engines. Record every dependency and its role in
`DEPENDENCIES.md`.

## Compute

Everything runs on this PC, which is shared with many other builds (16 cores, 32 GB RAM,
one RTX 3050 with 8 GB).

- Self-play and test matches: at most 6 threads. Long data-generation and gauntlet runs
  are background jobs that checkpoint and resume, so a session can end without losing
  them; record in PROGRESS.md how to resume each.
- Load on this PC varies a lot from minute to minute, which corrupts timed games. Run SPRT
  and development gauntlets with a fixed node budget per move so results do not depend on
  load. Run timed gauntlets for the headline rating only when CPU load is low, record the
  load alongside the result, and rerun if it was high.
- Network training uses the GPU. Check free GPU memory before a run and try again later
  if it is busy. Keep runs short enough to yield the card.
- No Modal or other paid compute.

The data budget is whatever these limits allow. Plan the generations around measured
games per hour, and say what a larger budget would likely have bought.

## Milestones

- **M0 Foundations.** Rust toolchain (rustup; Visual Studio Build Tools 2022 are
  present), the match runner, pinned downloads of the reference engines and opening
  suite, and one command, `scripts/check.ps1`, that builds, runs the tests and perft, and
  regenerates the results.
- **M1 Rules and perft.** Exact on every standard position.
- **M2 Search** with a simple hand-written material evaluation, used only as the
  bootstrap for generation zero's games and as a baseline in the learning curve. UCI.
- **M3 Testing rig.** SPRT against the previous version, gauntlets against the reference
  engines, rating estimates with error bars, all scripted.
- **M4 Network and self-play loop.** Data generation, training, fast inference, and the
  first generations.
- **M5 Iterate**: search improvements and new generations, each gated by SPRT.
- **M6 Rating gauntlet** at the final strength, and the learning curve.
- **M7 Lichess bridge**, tested against a local mock.
- **M8 Write-up.** `RESULTS.md` generated by script, a README that states the limits
  plainly, a small web page that replays notable games and shows the learning curve, and
  `docs/TOUR.md`.

## Ground rules

- **Private and local.** No `git push`, no creating repositories or accounts, no going
  online as a bot, no posts. Read-only network use is fine: documentation, and
  downloading toolchains, the reference engines' official releases and test suites.
- **Numbers are measured.** Every number in the README or docs is produced by a script
  whose raw output is committed under `results/`. Never hand-edit a result. A rating
  claim always carries its error bar, opponents, time control and game count.
- **Continuity.** Keep `PROGRESS.md` current: where things stand, what is next, what is
  running in the background and how to resume it, and dead ends already tried. Commit in
  small steps. A new session must be able to resume from the repository alone.
- **Disk.** Keep this project under 15 GB. Self-play data is the large item: store it
  compactly and delete generations that later ones supersede once their results are
  recorded.
- **Installs.** Official installers, registries and releases only. Prefer user-level
  installs. Do not change security settings.
- **Other folders are read-only.** Do not modify anything outside this directory except
  toolchain installs.
- **Secrets.** Never print or commit tokens or credentials.
- **Writing.** Use the Humanizer skill for the README, docs and commit messages: plain,
  specific prose with no filler.
- **The owner has to be able to explain all of it.** Favour readable code over clever
  code. `docs/TOUR.md` walks through the engine in order: how the board is represented,
  how the search prunes, how the network evaluates a position and why it can be updated
  cheaply move by move, how self-play produces training targets, what each accepted
  change was worth in rating, the limits, and 25 questions a skeptical interviewer would
  ask, each pointing at the code that answers it.

## Status report

End every session with: the milestone reached, the current rating estimate with its error
bar, what is running in the background, what is broken or unverified, and the next three
steps.

## Bandwidth (added 27 November 2026; this overrides anything above that conflicts)

The owner's internet connection is metered and expensive. Downloads to this PC are now
the scarcest resource in the project.

- **Reuse what is on disk.** Before downloading anything, check whether it is already
  here: this project's folders, the shared model cache `E:\Flagships\_cache\hf`, and the
  shared package cache `E:\Flagships\_cache\uv` (set `UV_CACHE_DIR` to it; do not use a
  per-project package cache, and do not create a new environment when an existing one
  will do).
- **Download what the work truly needs, and nothing else** (updated 27 November 2026 by
  the owner: do not let saving bandwidth seriously hold up progress, but do not waste
  it). The owner has about 15 GB left for everything they do. A download is justified
  when the project cannot move forward without it and there is no copy on disk and no
  way to do the step on the cloud side. It is waste when it duplicates something already
  here, when a smaller artefact would do, or when it is a convenience. Think twice above
  500 MB, and for anything above 2 GB record it under "Waiting for the owner" in
  PROGRESS.md instead of fetching it.
- **Move heavy data to the cloud side.** Where this project is allowed to use Modal,
  fetch large models and datasets inside Modal and bring back only results, so the bytes
  never cross the owner's connection. Where it is not allowed to use Modal, this rule
  limit simply applies. Results and model files brought back from Modal count toward it: bring back the smallest artefact that does the job (scores, logs, a quantized or half-precision model), never raw checkpoints or datasets.
- Record every download over 20 MB (what, size, why) in PROGRESS.md.
