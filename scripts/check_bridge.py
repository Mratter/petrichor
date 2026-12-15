"""Exercise authenticated HTTP streams and real UCI moves over loopback."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import random
import threading
import subprocess
import time

from bridge import Client, Seeker, listen, play
from jobs import ENGINE, RESULTS, save


def seek_check():
    """The bridge challenges bots itself: one declines, the next accepts and a game is played."""
    posts, bodies, streams = [], {}, []
    limited = dict(error="Too many requests", ratelimit=dict(key="bot.vsBot.day", seconds=3600))

    def perf(rating, **extra):
        return {"blitz": dict(rating=rating, games=100, **extra)}

    mode = dict(bots=[
        dict(id="owner", username="Owner", perfs=perf(1500)),
        dict(id="weak", username="Weak", perfs=perf(900)),
        dict(id="banned", username="Banned", perfs=perf(1500), tosViolation=True),
        dict(id="closed", username="Closed", perfs=perf(1500), disabled=True),
        dict(id="fresh", username="Fresh", perfs={"blitz": dict(rating=1500, games=3, prov=True)}),
        dict(id="rival", username="Rival", perfs=perf(1600)),
        dict(id="other", username="Other", perfs=perf(1450)),
    ])
    shape = dict(variant={"key": "standard"}, timeControl={"type": "clock"}, speed="blitz")
    state = dict(type="gameState", status="started", moves="", wtime=10000, btime=10000, winc=0, binc=0)

    def created():
        return [p.rsplit("/", 1)[1] for p in posts if p.startswith("/api/challenge/") and p.count("/") == 3]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, payload=None, lines=()):
            self.send_response(code)
            self.end_headers()
            if payload is not None:
                self.wfile.write(json.dumps(payload).encode())
            for line in lines:
                self.wfile.write((json.dumps(line) if line is not None else "").encode() + b"\n")

        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer local-fixture":
                return self.send_error(401)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            posts.append(self.path)
            name = self.path.rsplit("/", 1)[1]
            if self.path.startswith("/api/challenge/") and self.path.count("/") == 3:
                bodies[name] = body
                if name in ("limited", "tired"):
                    return self.reply(429 if name == "limited" else 400, limited)
                return self.reply(200, dict(id="c-" + name, status="created"))
            self.reply(200)

        def do_GET(self):
            if self.headers.get("Authorization") != "Bearer local-fixture":
                return self.send_error(401)
            streams.append(self.path)
            if self.path == "/api/account":
                return self.reply(200, dict(id="owner", title="BOT", perfs={"blitz": dict(rating=1500, prov=True)}))
            if self.path.startswith("/api/bot/online"):
                return self.reply(200, lines=mode["bots"])
            if self.path.startswith("/api/bot/game/stream/"):
                first = dict(type="gameFull", white={"id": "owner"}, black={"id": "other"},
                             initialFen="7k/8/5KQ1/8/8/8/8/8 w - - 0 1", state=state)
                again = streams.count(self.path) > 1
                return self.reply(200, lines=[first, dict(state, status="mate") if again else state])
            if self.path != "/api/stream/event":
                raise AssertionError(self.path)
            sent = created()
            if not sent:
                return self.reply(200, lines=[None, None])
            mine = dict(shape, id="c-" + sent[-1], challenger={"id": "owner"}, destUser={"id": sent[-1].lower()})
            echo = dict(type="challenge", challenge=mine)
            if len(sent) == 1:
                refusal = dict(type="challengeDeclined", challenge=dict(mine, declineReason="Not now"))
                return self.reply(200, lines=[echo, refusal, None, None])
            incoming = dict(type="challenge", challenge=dict(shape, id="incoming", challenger={"id": "human"}))
            self.reply(200, lines=[echo, incoming, dict(type="gameStart", game={"id": mine["id"]})])

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            client = Client(f"http://127.0.0.1:{server.server_port}", "local-fixture")
            seeker = Seeker(client, "owner", 180, 2, wait=0, rng=random.Random(1))
            listen(client, "owner", None, None, once=True, seeker=seeker)
            challenged = created()
            for name, code in (("limited", 429), ("tired", 400)):
                mode["bots"] = [dict(id=name, username=name, perfs=perf(1500))]
                probe = Seeker(client, "owner", 180, 2, wait=0)
                probe.tick()
                paused = probe.next_at if code == 429 else probe.skip.get(name, 0)
                if probe.live is not None or paused - time.monotonic() < 3000:
                    raise AssertionError(("rate limit ignored", name))
        finally:
            server.shutdown()
    if (
        sorted(challenged) != ["Other", "Rival"]
        or any(part not in bodies[name] for name in challenged
               for part in ("rated=true", "clock.limit=180", "clock.increment=2", "variant=standard"))
        or "/api/challenge/incoming/decline" not in posts
        or any(p.startswith("/api/challenge/c-") for p in posts)
        or f"/api/bot/game/c-{challenged[1]}/move/g6g7" not in posts
        or seeker.skip.keys() != {challenged[0].lower()}
        or len(seeker.games) != 1
    ):
        raise AssertionError((posts, bodies, streams))
    return dict(challenged=challenged, declined_incoming_while_waiting=True, rate_limit_replies_respected=2)


def check():
    posts = []
    streams = []
    challenge = {
        "variant": {"key": "standard"},
        "timeControl": {"type": "clock"},
        "speed": "blitz",
        "id": "ok",
    }
    state = dict(
        type="gameState",
        status="started",
        moves="",
        wtime=10000,
        btime=10000,
        winc=0,
        binc=0,
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def headers_ok(self):
            if self.headers.get("Authorization") != "Bearer local-fixture":
                self.send_error(401)
                return False
            self.send_response(200)
            self.end_headers()
            return True

        def do_POST(self):
            if self.path == "/api/challenge/expired/accept":
                self.send_error(410)
                return
            if self.headers_ok():
                posts.append(self.path)

        def do_GET(self):
            if not self.headers_ok():
                return
            streams.append(self.path)
            if self.path == "/api/stream/event":
                events = [
                    dict(
                        type="challenge",
                        challenge=dict(challenge, variant={"key": "atomic"}, id="bad"),
                    ),
                    dict(type="challenge", challenge=dict(challenge, id="expired")),
                    dict(type="challenge", challenge=dict(challenge, id="cancel")),
                    dict(type="challengeCanceled", challenge={"id": "cancel"}),
                    dict(type="challenge", challenge=challenge),
                    dict(type="challenge", challenge=challenge),
                    dict(type="challenge", challenge=dict(challenge, id="busy")),
                    dict(type="gameStart", game={"id": "local"}),
                ]
            elif self.path == "/api/bot/game/stream/local":
                initial = dict(
                    type="gameFull",
                    white={"id": "owner"},
                    black={"id": "other"},
                    initialFen="7k/8/5KQ1/8/8/8/8/8 w - - 0 1",
                    state=state,
                )
                events = (
                    [initial, state]
                    if streams.count(self.path) == 1
                    else [initial, dict(state, status="mate")]
                )
            elif self.path == "/api/bot/game/stream/black":
                initial = dict(
                    type="gameFull",
                    white={"id": "other"},
                    black={"id": "owner"},
                    initialFen="startpos",
                    state=state,
                )
                reply = dict(state, moves="e2e4", btime=1500)
                events = [initial, reply, reply, dict(reply, status="resign")]
            else:
                raise AssertionError(self.path)
            for event in events:
                self.wfile.write(json.dumps(event).encode() + b"\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            client = Client(f"http://127.0.0.1:{server.server_port}", "local-fixture")
            listen(client, "owner", None, None, once=True)
            play(client, "black", "owner", None, None)
        finally:
            server.shutdown()
    expected = [
        "/api/challenge/bad/decline",
        "/api/challenge/cancel/accept",
        "/api/challenge/ok/accept",
        "/api/challenge/busy/decline",
        "/api/bot/game/local/move/g6g7",
    ]
    if (
        len(posts) != len(expected) + 1
        or posts[:-1] != expected
        or not posts[-1].startswith("/api/bot/game/black/move/")
        or streams.count("/api/bot/game/stream/local") != 2
    ):
        raise AssertionError((posts, streams))
    start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    subprocess.check_output(
        [ENGINE, "replay", start, "e2e4", posts[-1].rsplit("/", 1)[1]]
    )
    save(
        RESULTS / "bridge-mock.json",
        dict(transport="HTTP loopback", posts=posts, streams=streams, seek=seek_check()),
    )


if __name__ == "__main__":
    check()
