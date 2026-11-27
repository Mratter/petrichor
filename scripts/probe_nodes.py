"""Check whether official opponents actually stop on UCI node limits."""
import os
from pathlib import Path
from queue import Queue, Empty
import subprocess
import threading
import time

def probe(tool: Path, budget: int | None = None):
    env = dict(os.environ, DOTNET_BUNDLE_EXTRACT_BASE_DIR=str(tool.parent / "dotnet"))
    with subprocess.Popen([tool], cwd=tool.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, env=env, creationflags=subprocess.CREATE_NO_WINDOW) as engine:
        output = Queue()

        def read():
            for line in engine.stdout:
                output.put(line.strip())
            output.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        def send(command):
            engine.stdin.write(command + "\n")
            engine.stdin.flush()

        def line_before(deadline):
            line = output.get(timeout=max(0.0, deadline - time.monotonic()))
            if line is None:
                raise RuntimeError(f"{tool.name} closed stdout")
            return line

        try:
            handshake = []
            for command, expected in [("uci", "uciok"), ("isready", "readyok")]:
                send(command)
                deadline = time.monotonic() + 60
                while True:
                    reply = line_before(deadline)
                    if reply.startswith("id name ") or reply == expected:
                        handshake.append(reply)
                    if reply == expected:
                        break
            if budget is None:
                return handshake
            send("position startpos")
            send(f"go nodes {budget}")
            deadline = time.monotonic() + 15
            nodes = 0
            while True:
                tokens = line_before(deadline).split()
                if tokens[:1] == ["info"] and "nodes" in tokens:
                    nodes = max(nodes, int(tokens[tokens.index("nodes") + 1]))
                if nodes > budget:
                    return dict(budget=budget, reported_nodes=nodes, status="over budget")
                if tokens[:1] == ["bestmove"]:
                    return dict(budget=budget, reported_nodes=nodes, bestmove=tokens[1],
                                status="stopped" if nodes else "no node telemetry")
        except Empty:
            if budget is None:
                raise TimeoutError(f"{tool.name} failed its UCI handshake")
            return dict(budget=budget, status="timeout")
        finally:
            if engine.poll() is None:
                engine.kill()
            engine.wait()
            reader.join()


if __name__ == "__main__":
    import json
    import sys
    from assets import CACHE
    for arg in sys.argv[1:]:
        print(arg, json.dumps([probe(CACHE / arg, budget) for budget in (2048, 16384)]))
