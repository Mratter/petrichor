"""A single-game Lichess Bot API client. Live startup is an owner action.

It answers challenges, and with --seek it also challenges other online bots while idle.
"""

import argparse
import contextlib
import json
import os
from pathlib import Path
import random
import re
import queue
import threading
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from jobs import ENGINE

ACTIVE = {"created", "started"}
HASH_MB = 256
MOVE = re.compile(r"[a-h][1-8][a-h][1-8][nbrq]?\Z")


class EngineLost(RuntimeError):
    pass


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


class Client:
    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.token = token

    def open(self, path, post=False, data=None):
        headers = {
            "Authorization": "Bearer " + self.token,
            "User-Agent": "local-uci-bridge",
        }
        body = None
        if data is not None:
            body = urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = Request(
            self.url + path,
            data=body,
            method="POST" if post else "GET",
            headers=headers,
        )
        return urlopen(req, timeout=35)

    def stream(self, path, ticks=False):
        # Lichess sends an empty keep-alive line every few seconds; a tick reports one.
        with self.open(path) as response:
            for line in response:
                if line.strip():
                    yield json.loads(line)
                elif ticks:
                    yield None

    def get(self, path):
        with self.open(path) as response:
            return json.load(response)

    def post(self, path, data=None):
        with self.open(path, True, data) as response:
            body = response.read()
        return json.loads(body) if data is not None and body.strip() else None


def speed_of(limit, increment):
    total = limit + 40 * increment
    for name, ceiling in (("ultraBullet", 30), ("bullet", 180), ("blitz", 480), ("rapid", 1500)):
        if total < ceiling:
            return name
    return "classical"


class Seeker:
    """Challenges one online bot at a time while the bridge is idle.

    Lichess expires an unanswered real-time challenge after 20 seconds and limits how many
    games bots may play against bots per day; a 429 reply carries the wait in seconds.
    """

    def __init__(self, client, account, limit, increment, rated=True, wait=60, daily=60, rng=random):
        self.client, self.account = client, account
        self.limit, self.increment, self.rated = limit, increment, rated
        self.speed = speed_of(limit, increment)
        self.wait, self.daily, self.rng = wait, daily, rng
        self.next_at = time.monotonic() + wait
        self.live = None  # our challenge that the opponent has not answered yet
        self.live_until = 0
        self.skip = {}  # opponent id -> time until which it is left alone
        self.last = None
        self.games = []  # start of each game in the last day, for the daily cap

    def mine(self, challenge):
        return challenge.get("challenger", {}).get("id") == self.account

    def busy(self):
        if self.live and time.monotonic() > self.live_until:
            self.live = None
        return self.live is not None

    def declined(self, challenge):
        if not self.mine(challenge):
            return
        if challenge["id"] == self.live:
            self.live = None
        rival = challenge.get("destUser", {}).get("id")
        if rival:
            self.skip[rival] = time.monotonic() + 12 * 3600
            log("declined by", rival + ":", challenge.get("declineReason", "no reason given"))

    def game_over(self):
        self.live = None
        self.games.append(time.monotonic())
        self.next_at = time.monotonic() + self.wait

    def choose(self):
        mine = self.client.get("/api/account").get("perfs", {}).get(self.speed, {})
        rating = mine.get("rating", 1500)
        band = 400 if mine.get("prov") else 250
        now = time.monotonic()
        pool = []
        for bot in self.client.stream("/api/bot/online?nb=200"):
            perf = bot.get("perfs", {}).get(self.speed, {})
            if (
                bot["id"] != self.account
                and not bot.get("disabled")
                and not bot.get("tosViolation")
                and perf.get("games", 0) >= 20
                and not perf.get("prov")
                and self.skip.get(bot["id"], 0) < now
            ):
                pool.append((abs(perf["rating"] - rating), bot))
        fresh = [entry for entry in pool if entry[1]["id"] != self.last] or pool
        near = [bot for gap, bot in fresh if gap <= band]
        if not near:  # nobody close in rating is online: take one of the five closest
            near = [bot for _, bot in sorted(fresh, key=lambda entry: entry[0])[:5]]
        return self.rng.choice(near) if near else None

    def tick(self):
        """Send one challenge if nothing is in progress and the waits have passed."""
        now = time.monotonic()
        if self.busy() or now < self.next_at:
            return
        self.games = [start for start in self.games if now - start < 86400]
        self.next_at = now + self.wait
        if len(self.games) >= self.daily:
            self.next_at = now + 600
            return
        rival = None
        try:
            rival = self.choose()
            if rival is None:
                log("no suitable bot is online; trying again later")
                self.next_at = now + max(self.wait, 300)
                return
            name = rival.get("username", rival["id"])
            reply = self.client.post(
                "/api/challenge/" + quote(name, safe=""),
                {
                    "rated": "true" if self.rated else "false",
                    "clock.limit": self.limit,
                    "clock.increment": self.increment,
                    "color": "random",
                    "variant": "standard",
                },
            )
        except HTTPError as exc:
            try:
                detail = json.loads(exc.read() or b"{}")
            except ValueError:
                detail = {}
            pause = float((detail.get("ratelimit") or {}).get("seconds", 0)) if isinstance(detail, dict) else 0
            if exc.code == 429:
                self.next_at = now + max(pause, 90)
                log(f"Lichess rate limit; no new challenge for {max(pause, 90) / 60:.0f} minutes")
            elif rival is not None and exc.code in (400, 404):
                self.skip[rival["id"]] = now + max(pause, 3600)
                reason = detail.get("error") if isinstance(detail, dict) else None
                log("could not challenge", rival["id"], f"(HTTP {exc.code}: {reason}); leaving it alone for a while")
            else:
                self.next_at = now + 300
                log(f"challenge failed (HTTP {exc.code}); trying again in 5 minutes")
            return
        self.live = (reply or {}).get("id") or (reply or {}).get("challenge", {}).get("id")
        self.live_until = now + 25
        self.last = rival["id"]
        kind = "rated" if self.rated else "casual"
        log(f"challenged {name} ({rival['perfs'][self.speed]['rating']}) to a {kind} {self.limit // 60}+{self.increment} game")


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
            # The engine's default table is 16 MB, which fills within one move at these clocks.
            send(f"setoption name Hash value {HASH_MB}")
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


def listen(client, account, model, quiescence, once=False, seeker=None):
    # The event stream replays a gameStart for ongoing games after reconnect.
    pending = None
    pending_at = 0
    while True:
        try:
            for event in client.stream("/api/stream/event", ticks=seeker is not None):
                if event is None:
                    # An accepted challenge whose game never started must not block seeking.
                    if pending and time.monotonic() - pending_at > 60:
                        pending = None
                    if pending is None:
                        seeker.tick()
                    continue
                if event["type"] == "challenge":
                    c = event["challenge"]
                    # Lichess also reports the challenges this account sent.
                    if c["id"] == pending or (seeker and seeker.mine(c)):
                        continue
                    if (
                        c["variant"]["key"] == "standard"
                        and c["timeControl"]["type"] == "clock"
                        and c["speed"] != "ultraBullet"
                        and pending is None
                        and not (seeker and seeker.busy())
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
                        pending_at = time.monotonic()
                        log("accepted a challenge from", c.get("challenger", {}).get("id", "someone"))
                if event["type"] == "challengeDeclined" and seeker:
                    seeker.declined(event["challenge"])
                if (
                    event["type"] in ("challengeCanceled", "challengeDeclined")
                    and event["challenge"]["id"] == pending
                ):
                    pending = None
                if event["type"] == "gameStart":
                    log("game started: https://lichess.org/" + event["game"]["id"])
                    play(client, event["game"]["id"], account, model, quiescence)
                    log("game finished")
                    pending = None
                    if seeker:
                        seeker.game_over()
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
    p.add_argument("--seek", metavar="SECONDS+INCREMENT",
                   help="challenge other online bots while idle, for example 180+2")
    p.add_argument("--casual", action="store_true", help="send casual challenges instead of rated ones")
    p.add_argument("--daily-games", type=int, default=60, help="stop seeking after this many games in a day")
    args = p.parse_args()
    if args.model and not args.model.is_file():
        p.error("choose an exported network")
    clock = None
    if args.seek:
        if not re.fullmatch(r"\d+\+\d+", args.seek):
            p.error("--seek takes SECONDS+INCREMENT, for example 180+2")
        clock = tuple(int(part) for part in args.seek.split("+"))
        valid = clock[0] in (15, 30, 45, 60, 90) or (clock[0] % 60 == 0 and 0 < clock[0] <= 10800)
        if not valid or clock[1] > 60 or speed_of(*clock) == "ultraBullet":
            p.error("Lichess does not offer that clock to bots")
    client = Client("https://lichess.org", os.environ["LICHESS_BOT_TOKEN"])
    account = client.get("/api/account")
    if account.get("title") != "BOT":
        p.error("a Lichess bot account is required")
    log("signed in as", account["username"] + "; answering challenges")
    seeker = None
    if clock:
        seeker = Seeker(client, account["id"], *clock, rated=not args.casual, daily=args.daily_games)
        log(f"will challenge online bots at {args.seek} ({'casual' if args.casual else 'rated'}), "
            f"at most {args.daily_games} games a day")
    listen(client, account["id"], args.model, args.quiescence, seeker=seeker)
