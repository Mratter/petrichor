"""Exercise authenticated HTTP streams and real UCI moves over loopback."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import subprocess

from bridge import Client, listen, play
from jobs import ENGINE, RESULTS, save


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
        dict(transport="HTTP loopback", posts=posts, streams=streams),
    )


if __name__ == "__main__":
    check()
