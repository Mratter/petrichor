"""Extract the single-CPU CCRL Blitz rows for the reference-engine families.

Reads the saved list (.cache/ccrl/blitz.html, fetched from
https://computerchess.org.uk/ccrl/404/rating_list_all.html) and writes
fixtures/ccrl-blitz-ladder.tsv: name, rating, error, games.
"""
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    text = (ROOT / ".cache/ccrl/blitz.html").read_text(encoding="utf-8", errors="ignore")
    rows = ["name\telo\tplus\tminus\tgames"]
    for family in ("MinimalChess", "Blunder", "Weiss"):
        for m in re.finditer(family + r" [\d.]+ 64-bit", text):
            seg = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text[m.start():m.start() + 700])))
            f = re.match(r"(.+? 64-bit)( \dCPU)? (\d+) \+(\d+) .(\d+) \S+ \S+ \S+ (\d+)", seg)
            if f and not f.group(2):
                rows.append("\t".join([f.group(1), f.group(3), f.group(4), f.group(5), f.group(6)]))
    (ROOT / "fixtures/ccrl-blitz-ladder.tsv").write_text("\n".join(rows) + "\n")
    print("\n".join(rows))


if __name__ == "__main__":
    sys.exit(main())
