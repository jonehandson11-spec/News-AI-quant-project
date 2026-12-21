"""Public dashboard entry points. Tests use an ephemeral key and synthetic rows."""
import base64
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import http.client
import json
from threading import Thread
import unittest
from unittest.mock import patch

from web import board_api, monitor_api
from web.server import create_server, MONITOR_ORIGIN

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


def sample(kind, now):
    at = iso(now)
    t = iso(now - timedelta(hours=2))
    target = iso(now - timedelta(hours=1))
    issued = iso(now - timedelta(hours=2, minutes=5))
    row = dict(asset="Brent", t=t, cutoff=issued, target=target, actual=0.1)
    history = dict(since=issued, checked=at, sources=[])
    if kind == "predict":
        row.update(known=at, issued=issued, arm="price", study="monthly", version="a1b2",
                   mask="", contract=None, shared_heads=0.02, pooled_xgb=0.15)
        queries = {"paper": {"rows": [row], "source": {"snapshot": at}}, "quotes": {"rows": []}}
        history.update(pending=3, settled=1, hours=1, sinceSettled=1,
                       daily=[{"day": at[:10], "n": 1, "hours": 1}],
                       versions=[dict(day=at[:10], study="monthly", version="a1b2", arm="price",
                                      n=1, shared_heads=0.08, pooled_xgb=0.05)])
    else:
        row.update(events="", period="later", model="shared_heads")
        queries = {k: {"rows": []} for k in ("surveys", "attr", "stats", "walk")}
        queries["hours"] = {"rows": [row]}
        history.update(runs=[])
    return dict(at=at, queries=queries, history=history)


def envelope(doc, kind, now, raw=None):
    raw = raw if raw is not None else json.dumps(doc).encode()
    return dict(at=doc["at"], asOf=iso(now), schema=1, monitor=kind,
                sha256=hashlib.sha256(raw).hexdigest(),
                payload=base64.b64encode(gzip.compress(raw, mtime=0)).decode())


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc).replace(microsecond=0)

    def test_strict_inner_and_outer_schemas(self):
        doc = sample("predict", self.now)
        wire = envelope(doc, "predict", self.now)
        for obj in [dict(wire, extra=True), dict(wire, sha256="0" * 64), dict(wire, schema=True),
                    dict(wire, monitor="backtest"), dict(wire, payload="bad"),
                    dict(wire, at=iso(self.now + timedelta(seconds=1)))]:
            with self.assertRaises(monitor_api.MonitorError):
                board_api.parse_board(json.dumps(obj).encode(), "predict")
        for change in (
            lambda d: d["queries"].update(stories={"rows": []}),
            lambda d: d["history"].update(raw="private"),
            lambda d: d["history"]["versions"][0].update(article="private"),
            lambda d: d["queries"]["paper"]["rows"].append(d["queries"]["paper"]["rows"][0]),
            lambda d: d["queries"]["paper"]["rows"][0].update(title="private"),
            lambda d: d["queries"]["paper"]["rows"][0].update(known=None),
            lambda d: d["queries"]["paper"]["rows"][0].update(known=iso(self.now + timedelta(seconds=1))),
            lambda d: d["queries"]["paper"]["rows"][0].update(actual=None),
            lambda d: d["queries"]["paper"]["rows"][0].update(actual=float("nan")),
            lambda d: d["queries"]["paper"]["rows"][0].update(pooled_xgb=True),
            lambda d: d["queries"]["paper"]["rows"][0].update(arm="arbitrary article content"),
        ):
            doc = sample("predict", self.now)
            change(doc)
            with self.assertRaises(monitor_api.MonitorError):
                board_api.parse_board(json.dumps(envelope(doc, "predict", self.now)).encode(), "predict")
        doc = sample("backtest", self.now)
        doc["queries"]["hours"]["rows"][0].update(events="unregistered")
        with self.assertRaises(monitor_api.MonitorError):
            board_api.parse_board(json.dumps(envelope(doc, "backtest", self.now)).encode(), "backtest")

    def test_compressed_size_and_trailing_data(self):
        doc = sample("backtest", self.now)
        wire = envelope(doc, "backtest", self.now)
        with patch.object(board_api, "MAX_UNPACKED", 100), self.assertRaises(monitor_api.MonitorError):
            board_api.parse_board(json.dumps(wire).encode(), "backtest")
        wire["payload"] = base64.b64encode(base64.b64decode(wire["payload"]) + b"hidden").decode()
        with self.assertRaises(monitor_api.MonitorError):
            board_api.parse_board(json.dumps(wire).encode(), "backtest")

    def start(self):
        self.server = create_server(object(), port=0, access=object())
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, headers=None, method="GET"):
        client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            client.request(method, path, body, headers or {})
            reply = client.getresponse()
            return reply.status, reply.headers, reply.read()
        finally:
            client.close()

    def test_empty_feeds_and_separate_size_limits(self):
        self.start()
        for path, limit in [("/api/training-monitor", monitor_api.MAX_BODY_BYTES),
                            ("/api/board-backtest", board_api.MAX_BOARD_BYTES),
                            ("/api/board-predict", board_api.MAX_BOARD_BYTES)]:
            if "board" in path:
                self.assertEqual(self.request(path + "?meta=1")[0], 503)
                self.assertEqual(self.request(path)[0], 503)
            for size, code in ((limit, 401), (limit + 1, 413)):
                headers = {"Content-Type": "application/json", "Content-Length": str(size)}
                self.assertEqual(self.request(path, headers=headers, method="POST")[0], code)

    @unittest.skipUnless(Ed25519PrivateKey, "cryptography unavailable")
    def test_signed_publish_metadata_and_rollback(self):
        self.start()
        key = Ed25519PrivateKey.generate()
        public = base64.b64encode(key.public_key().public_bytes_raw()).decode()

        def post(path, obj, bad=False):
            body = json.dumps(obj).encode()
            signature = base64.b64encode(key.sign(b"bad" if bad else body)).decode()
            return self.request(path, body, {"Content-Type": "application/json",
                                             "X-Monitor-Signature": signature}, "POST")[0]

        with patch.object(monitor_api, "PUBLIC_KEY", public):
            for kind in ("backtest", "predict"):
                path = "/api/board-" + kind
                doc = sample(kind, self.now)
                wire = envelope(doc, kind, self.now)
                self.assertEqual(post(path, wire, bad=True), 401)
                self.assertEqual(post(path, dict(wire, asOf=iso(self.now + timedelta(minutes=5)))), 409)
                self.assertEqual(post(path, wire), 200)
                self.assertEqual(post(path, wire), 200)
                old = sample(kind, self.now - timedelta(seconds=1))
                self.assertEqual(post(path, envelope(old, kind, self.now + timedelta(seconds=1))), 409)
                status, headers, body = self.request(path + "?meta=1&poll=1")
                self.assertEqual(status, 200)
                self.assertEqual(headers["Access-Control-Allow-Origin"], MONITOR_ORIGIN)
                self.assertEqual(json.loads(body), {k: v for k, v in wire.items() if k != "payload"})
                self.assertEqual(self.request(path, method="HEAD")[2], b"")
                self.assertEqual(json.loads(self.request(path)[2]), wire)


if __name__ == "__main__":
    unittest.main()
