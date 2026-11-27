"""Replay the official referee's moves locally and reconcile the paired opening schedule."""

import gzip
import json
import random
import re
import subprocess
from jobs import ENGINE, RESULTS, digest, save
from matches import BOOK, read_games


def check():
    book = BOOK.read_text().splitlines()
    book_hash = digest(BOOK)
    evidence = {}
    for folder in sorted((RESULTS / "matches").iterdir()):
        plan = json.loads((folder / "plan.json").read_text())
        if plan["opening_sha256"] != book_hash:
            raise ValueError("book changed")
        schedule = random.Random(plan["seed"]).sample(range(len(book)), plan["pairs"])
        pairs = []
        timed_finishes = {}
        if plan["sprt"]:
            pgn = folder / "games.pgn.gz"
            if not pgn.exists():
                continue
            games = read_games(gzip.decompress(pgn.read_bytes()).decode())
            pairs = [(i // 2, games[i : i + 2]) for i in range(0, len(games), 2)]
        else:
            for file in sorted(folder.glob("[0-9]*.json")):
                i = int(file.stem)
                row = json.loads(file.read_text())
                if row["opening_index"] != schedule[i]:
                    raise ValueError("scheduled opening mismatch")
                if plan["tc"]:
                    finishes = re.findall(
                        r"^Finished game \d+ \(.+?\): (\S+) \{([^}]+)\}",
                        row["runner"],
                        re.M,
                    )
                    if len(finishes) != 2:
                        raise ValueError(f"missing timed referee records in {file}")
                    timed_finishes[i] = finishes
                pairs.append((i, read_games(row["pgn"])))
        lines = []
        declared = []
        for i, games in pairs:
            if len(games) != 2 or {g[0]["White"] for g in games} != {
                plan["candidate"],
                plan["opponent"],
            }:
                raise ValueError("invalid color-swap pair")
            for color_order, (tags, body) in enumerate(games):
                if tags["FEN"] != book[schedule[i]]:
                    raise ValueError(
                        f"referee opened from a different position in {folder.name}"
                    )
                moves = [
                    m for m in body if re.fullmatch(r"[a-h][1-8][a-h][1-8][nbrq]?", m)
                ]
                lines.append(tags["FEN"] + "\t" + " ".join(moves))
                result = tags["Result"]
                reason = None
                if plan["tc"]:
                    runner_result, reason = timed_finishes[i][color_order]
                    if runner_result != result:
                        raise ValueError(f"PGN and referee disagree in {folder.name}")
                declared.append((result, reason))
        ends = subprocess.check_output(
            [ENGINE, "verify-games"], text=True, input="\n".join(lines)
        ).splitlines()
        for end, (expected, reason) in zip(ends, declared, strict=True):
            if end == "ongoing" and reason in (
                "White loses on time",
                "Black loses on time",
            ):
                end = "0-1" if reason.startswith("White") else "1-0"
            if end != expected:
                raise ValueError(
                    f"{folder.name}: referee reported {expected}, board gave {end}"
                )
        evidence[folder.name] = dict(
            games_replayed=len(ends),
            rules_terminal=len(ends) - ends.count("ongoing"),
            clock_endings=ends.count("ongoing"),
        )
    save(RESULTS / "match-audit.json", evidence)


if __name__ == "__main__":
    check()
