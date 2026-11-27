"""Read the transcribed single-CPU rows from one edition of the CCRL Blitz list."""

import csv
from jobs import RESULTS, ROOT, save


def collect():
    fixture = ROOT / "fixtures/ccrl-blitz.tsv"
    with fixture.open() as stream:
        rows = {
            r["opponent"]: dict(
                name=r["name"],
                elo=int(r["elo"]),
                plus=int(r["plus"]),
                minus=int(r["minus"]),
                games=int(r["games"]),
            )
            for r in csv.DictReader(stream, delimiter="\t")
        }
    save(
        RESULTS / "rating-anchors.json",
        dict(
            edition="2026-11-21",
            list="CCRL Blitz",
            source="https://computerchess.org.uk/404/rating_list_all.html",
            rows=rows,
        ),
    )


if __name__ == "__main__":
    collect()
