"""Compare a restarted tournament with a fresh run of exactly the same opening pairs."""

import json
from pathlib import Path
import subprocess
import tempfile
from jobs import CACHE, RESULTS, restore_pin, save, worker_slots
from matches import read_games, repair_pgn


def check():
    with worker_slots(2):
        run_check()


def run_check():
    engine = restore_pin(
        "13cbfefaf045968da07cd3bbfbcf740f8e1b56aec03095f996d3162a4cc07573.exe"
    )
    data = []
    for restart in (False, True):
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            folder = Path(tmp)
            (folder / "book.epd").write_text(
                "\n".join((CACHE / "openings.epd").read_text().splitlines()[101:104])
                + "\n"
            )
            base = [
                CACHE / "fastchess.exe",
                "-engine",
                f"cmd={engine}",
                "name=material",
                "-engine",
                f"cmd={engine}",
                "name=random",
                "option.EvalFile=" + str(RESULTS / "models/g0.nn"),
                "-each",
                "nodes=128",
                "tc=inf",
                "-rounds",
                "1" if restart else "3",
                "-repeat",
                "-concurrency",
                "1",
                "-srand",
                "1028",
                "-autosaveinterval",
                "2",
                "-openings",
                "file=book.epd",
                "format=epd",
                "order=sequential",
                "-pgnout",
                "file=games.pgn",
                "notation=uci",
                "min=true",
            ]
            subprocess.run(
                base, cwd=folder, check=True, capture_output=True, timeout=90
            )
            if restart:
                path = folder / "config.json"
                state = json.loads(path.read_text())
                state["rounds"] = 3
                save(path, state)
                with (folder / "games.pgn").open("a") as file:
                    file.write('[Event "interrupted game"]\n')
                repair_pgn(folder)
                subprocess.run(
                    [base[0], "-config", "file=config.json"],
                    cwd=folder,
                    check=True,
                    capture_output=True,
                    timeout=90,
                )
            games = read_games((folder / "games.pgn").read_text())
            data.append(
                [(t["White"], t["FEN"], t["Result"], body) for t, body in games]
            )
    if data[0] != data[1] or len(data[0]) != 6 or len({g[1] for g in data[0]}) != 3:
        raise AssertionError("resumption changed openings, moves or results")
    save(
        RESULTS / "match-recovery.json",
        dict(
            moves_and_results_match=True,
            games=[
                dict(
                    white=w,
                    fen=f,
                    result=r,
                    plies=len([m for m in moves if m[0] in "abcdefgh"]),
                )
                for w, f, r, moves in data[0]
            ],
        ),
    )


if __name__ == "__main__":
    check()
