import base64
from datetime import datetime, timedelta, timezone
import http.client
from io import BytesIO
import json
from pathlib import Path
import sys
from threading import Thread
import unittest
from unittest.mock import patch

from web import monitor_api
from web.server import MONITOR_API, allowed_static_path, create_server

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


def snapshot(checked):
    t = iso(checked.replace(minute=0, second=0, microsecond=0) - timedelta(hours=2))

    def asset():
        return {
            "hours": [{"t": t, "y": -0.5, "shared": [0.2, 0.1], "xgb": [-0.2, 0]}],
            "training": {model: {"mae": [0.2, 0.4], "n": 2, "bins": [[0, 0, 1, 2], [1, 1, 1, 0]]}
                         for model in ("shared", "xgb")},
        }

    return {"schema": 1, "asOf": iso(checked), "pending": 1, "excluded": 0, "fitAt": t,
            "assets": {"Brent": asset(), "WTI": asset()}}


def encode(data):
    return json.dumps(data, separators=(",", ":")).encode()


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.fallback = encode(snapshot(self.now - timedelta(days=7)))

    def start(self, access=None):
        with patch.object(Path, "open", side_effect=lambda *a, **k: BytesIO(self.fallback)):
            self.server = create_server(object(), port=0, access=access)
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method="GET", path=MONITOR_API, body=None, headers=None):
        client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            client.request(method, path, body, headers or {})
            reply = client.getresponse()
            return reply.status, reply.headers, reply.read()
        finally:
            client.close()

    def test_public_read_works_with_access_control_and_no_signing_dependency(self):
        self.start(access=object())
        with patch.dict(sys.modules, {"cryptography.exceptions": None}):
            status, headers, body = self.request()
            self.assertEqual((status, body), (200, self.fallback))
            self.assertEqual(headers["Access-Control-Allow-Origin"], "https://jonehandson11-spec.github.io")
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(self.request("POST", body=b"{}", headers={
                "Content-Type": "application/json", "X-Monitor-Signature": "A" * 88})[0], 503)
        self.assertEqual(self.request(path="/api/assets")[0], 401)
        self.assertEqual(self.request(path="/")[0], 303)
        self.assertEqual(self.request(path="/monitor/")[0], 200)
        self.assertEqual(self.request(path="/monitor/snapshot.json")[2], self.fallback)

    def test_only_public_static_paths_allowed(self):
        self.start()
        for name in ("index.html", "app.mjs", "style.css", "snapshot.json"):
            self.assertTrue(allowed_static_path("/monitor/" + name))
        self.assertEqual(self.request(path="/monitor/?test=1")[2],
                         self.request(path="/monitor/index.html")[2])
        for path in ("/monitor/other.json", "/monitor/../server.py", "/monitor_api.py",
                     "/monitor/%2e%2e/service.py"):
            for method in ("GET", "HEAD"):
                self.assertEqual(self.request(method, path)[0], 404)

    def test_invalid_fallback_and_malformed_requests_do_not_disclose_contents(self):
        self.fallback = b'{"unexpected":"private text"}'
        self.start()
        for path in (MONITOR_API, "/monitor/snapshot.json"):
            status, _, body = self.request(path=path)
            self.assertEqual(status, 503)
            self.assertNotIn(b"private", body)
        for headers, expected in (({"Content-Type": "text/plain"}, 415),
                                  ({"Content-Encoding": "gzip"}, 415),
                                  ({"Content-Length": "abc"}, 400),
                                  ({"Content-Length": str(monitor_api.MAX_BODY_BYTES + 1)}, 413),
                                  ({}, 401)):
            # Header rejection happens before the server reads a body.
            code, _, body = self.request("POST", headers={
                "Content-Type": "application/json", "Content-Length": "2", **headers})
            self.assertEqual(code, expected)
            self.assertNotIn(b"private", body)

    def test_strict_schema_and_settlement_checks_even_without_cryptography(self):
        for mutate in (
            lambda doc: doc.update(schema=True),
            lambda doc: doc.update(pending=-1),
            lambda doc: doc.update(asOf=doc["fitAt"]),
            lambda doc: doc.update(fitAt="2026-01-01T22:00:00+01:00"),
            lambda doc: doc["assets"].update(other={}),
            lambda doc: doc["assets"]["WTI"]["hours"][0].update(article="private text"),
            lambda doc: doc["assets"]["WTI"]["hours"][0].update(y=float("nan")),
            lambda doc: doc["assets"]["WTI"]["hours"][0].update(xgb=[0, float("inf")]),
            lambda doc: doc["assets"]["WTI"]["hours"][0].update(shared=[0, True]),
            lambda doc: doc["assets"]["WTI"]["hours"].extend(doc["assets"]["WTI"]["hours"]),
            lambda doc: doc["assets"]["WTI"]["training"]["xgb"].update(n=3),
            lambda doc: doc["assets"]["WTI"]["training"]["shared"].update(bins=[[0, 0, 2, -1]]),
        ):
            doc = snapshot(self.now)
            mutate(doc)
            with self.subTest(payload=doc), self.assertRaises(monitor_api.MonitorError):
                monitor_api._parse(encode(doc))
        raw = encode(snapshot(self.now))
        for body in (b'{"schema":1,' + raw[1:], b'[' * 5000, b'\xff'):
            with self.assertRaises(monitor_api.MonitorError):
                monitor_api._parse(body)

    def signer(self):
        key = Ed25519PrivateKey.generate()
        public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
        swap = patch.object(monitor_api, "PUBLIC_KEY", public)
        swap.start()
        self.addCleanup(swap.stop)

        def post(body, signed=None):
            signature = base64.b64encode(key.sign(body if signed is None else signed)).decode()
            return self.request("POST", body=body, headers={
                "Content-Type": "application/json; charset=utf-8", "X-Monitor-Signature": signature})
        return post

    @unittest.skipUnless(Ed25519PrivateKey, "cryptography unavailable")
    def test_signed_wire_bytes_idempotence_and_replay_protection(self):
        self.start(access=object())
        post = self.signer()
        doc = snapshot(self.now)
        raw = encode(doc) + b"\n"
        self.assertEqual(post(raw, signed=raw[:-1])[0], 401)
        self.assertEqual(post(encode(dict(doc, extra="private text")))[0], 400)
        self.assertEqual(self.request()[2], self.fallback)
        for _ in range(2):
            status, headers, body = post(raw)
            self.assertEqual((status, json.loads(body)), (200, {"asOf": doc["asOf"]}))
            self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(post(encode(dict(doc, pending=2)))[0], 409)
        self.assertEqual(post(encode(snapshot(self.now - timedelta(minutes=1))))[0], 409)
        older_fit = snapshot(self.now - timedelta(hours=2))
        older_fit["asOf"] = iso(self.now + timedelta(seconds=1))
        self.assertEqual(post(encode(older_fit))[0], 409)
        self.assertEqual(self.request()[2], raw)
        self.assertEqual(self.request(path="/monitor/snapshot.json")[2], self.fallback)

    @unittest.skipUnless(Ed25519PrivateKey, "cryptography unavailable")
    def test_signed_stale_and_future_updates_are_rejected_after_restart(self):
        self.start()
        post = self.signer()
        for delta in (-20, 5):
            self.assertEqual(post(encode(snapshot(self.now + timedelta(minutes=delta))))[0], 409)
        self.assertEqual(self.request()[2], self.fallback)


if __name__ == "__main__":
    unittest.main()
