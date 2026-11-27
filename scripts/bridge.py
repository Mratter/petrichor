"""A single-game Lichess Bot API client. Live startup is an owner action."""

import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import queue
import threading
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from jobs import ENGINE

ACTIVE = {"created", "started"}
MOVE = re.compile(r"[a-h][1-8][a-h][1-8][nbrq]?\Z")


class EngineLost(RuntimeError):
    pass


class Client:
    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.token = token

    def open(self, path, post=False):
        req = Request(
            self.url + path,
            method="POST" if post else "GET",
            headers={
                "Authorization": "Bearer " + self.token,
                "User-Agent": "local-uci-bridge",
            },
        )
        return urlopen(req, timeout=35)

    def stream(self, path):
        with self.open(path) as response:
            for line in response:
                if line.strip():
                    yield json.loads(line)

    def post(self, path):
        with self.open(path, True) as response:
            response.read()


@contextlib.contextmanager
def engine(model, quiescence):
    with subprocess.Popen(
        [ENGINE],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as proc:

        def send(command):
            try:
                print(command, file=proc.stdin, flush=True)
            except OSError as exc:
                raise EngineLost("engine closed its input") from exc

        output = queue.Queue()

        def read():
            for line in proc.stdout:
                output.put(line.strip())
            output.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()

        def until(prefix, timeout=15):
            end = time.monotonic() + timeout
            while True:
                try:
                    line = output.get(timeout=max(0, end - time.monotonic()))
                except queue.Empty:
                    raise EngineLost("engine reply timed out") from None
                if line is None:
                    raise EngineLost("engine closed its output")
                if line.startswith("info string invalid EvalFile"):
                    raise ValueError("bridge could not load the network")
                if line == prefix or line.startswith(prefix + " "):
                    return line

        try:
            send("uci")
            until("uciok")
            if model:
                send("setoption name EvalFile value " + str(model.resolve()))
            if quiescence is not None:
                send("setoption name Quiescence value " + str(quiescence).lower())
            send("ucinewgame")
            send("isready")
            until("readyok")
            yield send, until
        finally:
            if proc.poll() is None:
                try:
                    send("quit")
                except EngineLost:
                    pass
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            reader.join(timeout=2)


def play(client, game_id, account, model, quiescence):
    path = "/api/bot/game/"
    game_id = quote(game_id, safe="")
    submitted = None
    with engine(model, quiescence) as (send, until):
        while True:
            try:
                setup = None
                for event in client.stream(path + "stream/" + game_id):
                    if event["type"] == "gameFull":
                        white = event["white"].get("id") == account
                        if not white and event["black"].get("id") != account:
                            raise ValueError("account absent from game")
                        fen = event.get("initialFen", "startpos")
                        setup = "startpos" if fen == "startpos" else "fen " + fen
                        white_first = fen == "startpos" or fen.split()[1] == "w"
                        state = event["state"]
                    elif event["type"] == "gameState" and setup is not None:
                        state = event
                    else:
                        continue
                    if state["status"] not in ACTIVE:
                        return
                    moves = state["moves"].split()
                    if any(not MOVE.fullmatch(m) for m in moves):
                        raise ValueError("bad move in game stream")
                    key = tuple(moves)
                    if (
                        (len(moves) % 2 == 0) == white_first
                    ) != white or key == submitted:
                        continue
                    send(
                        "position "
                        + setup
                        + (" moves " + " ".join(moves) if moves else "")
                    )
                    send(
                        "go "
                        + " ".join(
                            f"{k} {max(0, int(state[k]))}"
                            for k in ("wtime", "btime", "winc", "binc")
                        )
                    )
                    remaining = state["wtime" if white else "btime"] / 1000
                    move = until("bestmove", timeout=max(1, remaining + 1)).split()[1]
                    if not MOVE.fullmatch(move):
                        raise ValueError("engine has no legal reply")
                    client.post(path + game_id + "/move/" + move)
                    submitted = key
            except HTTPError as exc:
                if exc.code in (404, 410):
                    return
                if exc.code not in (400, 409, 429, 500, 502, 503, 504):
                    raise
                time.sleep(60 if exc.code == 429 else 2)
            except (URLError, TimeoutError, ConnectionError):
                time.sleep(2)
            else:
                time.sleep(1)


def listen(client, account, model, quiescence, once=False):
    # The event stream replays a gameStart for ongoing games after reconnect.
    pending = None
    while True:
        try:
            for event in client.stream("/api/stream/event"):
                if event["type"] == "challenge":
                    c = event["challenge"]
                    if c["id"] == pending:
                        continue
                    if (
                        c["variant"]["key"] == "standard"
                        and c["timeControl"]["type"] == "clock"
                        and c["speed"] != "ultraBullet"
                        and pending is None
                    ):
                        action = "accept"
                    else:
                        action = "decline"
                    try:
                        client.post(
                            "/api/challenge/" + quote(c["id"], safe="") + "/" + action
                        )
                    except HTTPError as exc:
                        if exc.code in (404, 410):
                            continue
                        raise
                    if action == "accept":
                        pending = c["id"]
                if (
                    event["type"] in ("challengeCanceled", "challengeDeclined")
                    and event["challenge"]["id"] == pending
                ):
                    pending = None
                if event["type"] == "gameStart":
                    play(client, event["game"]["id"], account, model, quiescence)
                    pending = None
                    if once:
                        return
                    break
        except HTTPError as exc:
            if exc.code not in (404, 429, 500, 502, 503, 504):
                raise
            time.sleep(60 if exc.code == 429 else 2)
        except (URLError, TimeoutError, ConnectionError, EngineLost):
            time.sleep(2)
        else:
            time.sleep(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--owner-start-live", action="store_true", required=True)
    p.add_argument("--model", type=Path, help="override the embedded release weights")
    p.add_argument("--quiescence", action=argparse.BooleanOptionalAction, default=None)
    args = p.parse_args()
    if args.model and not args.model.is_file():
        p.error("choose an exported network")
    client = Client("https://lichess.org", os.environ["LICHESS_BOT_TOKEN"])
    with client.open("/api/account") as response:
        account = json.load(response)
    if account.get("title") != "BOT":
        p.error("a Lichess bot account is required")
    listen(client, account["id"], args.model, args.quiescence)
