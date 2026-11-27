import queue
import subprocess
import threading
import time
from jobs import CACHE, ENGINE, RESULTS, save


def check():
    evidence = {}
    with subprocess.Popen(
        [ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:
        lines = queue.Queue()

        def read():
            for line in proc.stdout:
                lines.put(line.strip())

        threading.Thread(target=read, daemon=True).start()

        def send(s):
            print(s, file=proc.stdin, flush=True)

        def until(prefix):
            result = []
            end = time.monotonic() + 8
            while True:
                line = lines.get(timeout=max(0, end - time.monotonic()))
                result.append(line)
                if line == prefix or line.startswith(prefix + " "):
                    return result

        def move(command):
            send(command)
            return until("bestmove")

        try:
            send("uci")
            evidence["handshake"] = until("uciok")
            send("isready")
            until("readyok")
            send("ucinewgame")
            send("position startpos moves e2e4")
            for n in (1, 128, 1024):
                output = move(f"go nodes {n} searchmoves e7e5 c7c5")
                if f"info nodes {n}" not in output or output[-1].split()[1] not in {
                    "e7e5",
                    "c7c5",
                }:
                    raise AssertionError(output)
                evidence[f"nodes-{n}"] = output
            send("position fen 7k/8/5KQ1/8/8/8/8/8 w - - 0 1")
            output = move("go mate 1")
            if output[-1] != "bestmove g6g7" or not any(
                "score mate 1" in s for s in output
            ):
                raise AssertionError(output)
            evidence["mate"] = output
            for name, setup in [
                ("checkmate", "7k/6Q1/5K2/8/8/8/8/8 b - - 0 1"),
                ("stalemate", "7k/5K2/6Q1/8/8/8/8/8 b - - 0 1"),
            ]:
                send("position fen " + setup)
                evidence[name] = move("go depth 3")
                if evidence[name][-1] != "bestmove 0000":
                    raise AssertionError(evidence[name])
            send("position startpos moves g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1 f6g8")
            evidence["threefold"] = move("go depth 2")
            if "info nodes 0" not in evidence["threefold"]:
                raise AssertionError("missed repetition")
            send("position startpos")
            for name, go, finish in [
                ("stop", "go infinite", "stop"),
                ("ponder", "go ponder nodes 128", "ponderhit"),
            ]:
                send(go)
                send("isready")
                before = until("readyok")
                time.sleep(0.04)
                while not lines.empty():
                    before.append(lines.get_nowait())
                if any(s.startswith("bestmove") for s in before):
                    raise AssertionError("premature bestmove")
                send(finish)
                evidence[name] = until("bestmove")[-2:]
            evidence["clock"] = move(
                "go wtime 300 btime 2000 winc 20 binc 0 movestogo 10"
            )[-2:]
            send("position startpos moves e2e5")
            evidence["illegal"] = until("info string illegal move e2e5")
        finally:
            send("quit")
            proc.wait(timeout=3)
    native = subprocess.check_output(
        [CACHE / "fastchess.exe", "--compliance", ENGINE],
        cwd=CACHE,
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=90,
    )
    if "Engine passed all compliance checks." not in native:
        raise AssertionError(native)
    (RESULTS / "uci-compliance.txt").write_text(native)
    save(RESULTS / "uci.json", evidence)


if __name__ == "__main__":
    check()
