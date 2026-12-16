"""Standard-library tests for historical company and gold snapshots."""
import base64
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import SimpleHTTPRequestHandler
from io import BytesIO
import json
from pathlib import Path
from threading import Thread
import unittest
from unittest.mock import patch

from web import monitor_api as api
from web.server import MONITOR_API, REPLAY_API, allowed_static_path, create_server


STOCKS = ("XOM SHEL EOG PAA DHT STNG VLO MPC SLB CVX COP OXY PSX KMI HAL EQNR TTE BP "
          "CNQ.TO ATD.TO 0883.HK 0386.HK 0857.HK 2222.SR").split()
GOLD = ("GC=F", "GLD")


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


def wire(data):
    return json.dumps(data, separators=(",", ":")).encode()


def replay(checked):
    assets = {}
    for symbol in STOCKS:
        start = "05:30" if symbol.endswith(".HK") else "09:00" if symbol == "2222.SR" else "16:30"
        t = datetime.fromisoformat("2024-01-04T" + start + ":00+00:00")
        assets[symbol] = {
            "n": 2, "mae": [0.225, 0.175, 0.275],
            "through": iso(t + timedelta(hours=2)),
            "training": {"at": "2024-01", "n": 120, "mae": [0.257362, 0.226735, 0.222413]},
            "hours": [{"t": iso(t), "y": -0.25, "p": [-0.1, 0, -0.2]},
                      {"t": iso(t + timedelta(hours=1)), "y": 0.3, "p": [0, 0.2, -0.2]}],
        }
    for symbol in GOLD:
        assets[symbol] = {
            "n": 2, "mae": [0.4, 0.25], "through": "2024-01-05",
            "training": {"at": "2024-01-03T14:00:00Z", "n": 200, "mae": [0.884334, 0.879917]},
            "hours": [{"t": "2024-01-03T14:00:00Z", "y": 0.5, "p": [0.1, 0.4]},
                      {"t": "2024-01-04T14:00:00Z", "y": -0.5, "p": [-0.1, -0.1]}],
        }
    return {"schema": 2, "asOf": iso(checked), "assets": assets}


class ReplayParserTests(unittest.TestCase):
    checked = datetime(2024, 1, 8, 12, tzinfo=timezone.utc)

    def rejected(self, raw):
        with self.assertRaises(api.MonitorError) as caught:
            api.parse_replay(raw)
        self.assertEqual((caught.exception.status, str(caught.exception)), (400, "Invalid replay"))

    def test_bundled_fallback_parses_without_signing_dependencies(self):
        raw = (Path(__file__).resolve().parents[1] / "web/monitor/replay.json").read_bytes()
        snapshot = api.parse_replay(raw)
        self.assertEqual(snapshot.body, raw)
        self.assertEqual(len(snapshot.coverage), len(STOCKS) + len(GOLD))

    def test_exact_universe_and_per_symbol_coverage(self):
        doc = replay(self.checked)
        raw = wire(doc)
        result = api.parse_replay(raw)
        self.assertEqual((result.body, result.as_of, result.checked), (raw, doc["asOf"], self.checked))
        self.assertEqual(set(doc["assets"]), set(STOCKS + list(GOLD)))
        self.assertEqual(len(result.coverage), 26)
        for symbol, end in zip((*api.STOCKS, *api.GOLD), result.coverage):
            self.assertEqual(iso(end), doc["assets"][symbol]["through"])

    def test_no_additional_keys_at_any_level_or_missing_assets(self):
        for path in ((), ("assets",), ("assets", "XOM"), ("assets", "GLD", "training"),
                     ("assets", "GC=F", "hours", 0), ("assets", "2222.SR", "hours", 0)):
            doc = replay(self.checked)
            value = doc
            for key in path:
                value = value[key]
            value["source"] = "private detail"
            with self.subTest(path=path):
                self.rejected(wire(doc))
        for symbol in ("GLD", "0883.HK", "PAA"):
            doc = replay(self.checked)
            del doc["assets"][symbol]
            self.rejected(wire(doc))

    def test_wrong_schema_invalid_json_duplicate_keys_and_body_limit(self):
        raw = wire(replay(self.checked))
        for body in (b"", b"\xff", b"[" * 5000, b'{"schema":2,' + raw[1:],
                     raw.replace(b'"n":2', b'"n":2,"n":2', 1),
                     raw + b" " * api.MAX_BODY_BYTES):
            self.rejected(body)
        for schema in (True, 1, 2.0, "2", 3):
            self.rejected(wire(dict(replay(self.checked), schema=schema)))

    def test_vector_shape_counts_finiteness_and_precision(self):
        for symbol, path, value in (
            ("XOM", ("n",), True), ("XOM", ("n",), 0), ("GLD", ("n",), 3),
            ("GLD", ("training", "n"), 0), ("GC=F", ("training", "mae"), [0, -1]),
            ("GLD", ("mae",), [1, 2, 3]), ("XOM", ("mae",), [1, 2]),
            ("GLD", ("hours", 0, "p"), [0, 0, 0]), ("XOM", ("hours", 1, "p"), [1, 2]),
            ("XOM", ("hours", 0, "y"), 0.12345), ("GLD", ("hours", 1, "p"), [0, -0.12345]),
            ("GLD", ("hours", 0, "p"), [False, 1]), ("PAA", ("mae",), [0, 1, float("inf")]),
            ("XOM", ("hours", 0, "y"), float("nan")), ("GLD", ("hours", 0, "y"), "price"),
        ):
            doc = replay(self.checked)
            target = doc["assets"][symbol]
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(symbol=symbol, field=path, value=value):
                self.rejected(wire(doc))

    def test_full_test_count_can_exceed_48_only_with_a_complete_tail(self):
        doc = replay(self.checked)
        row = doc["assets"]["XOM"]
        row["n"] = 1500
        end = datetime.fromisoformat(row["through"].replace("Z", "+00:00"))
        row["hours"] = [dict(row["hours"][0], t=iso(end - timedelta(hours=i)))
                        for i in range(48, 0, -1)]
        api.parse_replay(wire(doc))
        row["hours"].pop(0)
        self.rejected(wire(doc))

    def test_invalid_decision_times_end_dates_and_fits(self):
        for mutate in (
            lambda d: d.update(asOf="2024-01-08T12:00:00"),
            lambda d: d.update(asOf="2024-01-08T12:00:00+01:00"),
            lambda d: d["assets"]["XOM"].update(through="2024-01-04T19:30:00Z"),
            lambda d: d["assets"]["XOM"]["training"].update(at="2023-12"),
            lambda d: d["assets"]["XOM"]["hours"].reverse(),
            lambda d: d["assets"]["XOM"]["hours"][0].update(t="2024-01-04T17:30:00Z"),
            lambda d: d["assets"]["GLD"].update(through="2024-01-04"),
            lambda d: d["assets"]["GLD"].update(through="2024-01-09"),
            lambda d: d["assets"]["GC=F"]["training"].update(at="2024-01"),
            lambda d: d["assets"]["GC=F"]["training"].update(at="2024-01-04T14:00:01Z"),
            lambda d: d["assets"]["GLD"]["training"].update(at="2024-01-09T14:00:00Z"),
        ):
            doc = replay(self.checked)
            mutate(doc)
            self.rejected(wire(doc))
        # Last stock decision is in the past but its target is still open.
        doc = replay(self.checked)
        doc["assets"]["XOM"]["hours"][-1]["t"] = "2024-01-08T11:30:00Z"
        doc["assets"]["XOM"]["through"] = "2024-01-08T12:30:00Z"
        self.rejected(wire(doc))


class ReplayRouteTests(unittest.TestCase):
    signature = base64.b64encode(b"x" * 64).decode()

    def setUp(self):
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.fallback = wire(replay(self.now - timedelta(days=7)))
        self.oil = (Path(__file__).resolve().parents[1] / "web/monitor/snapshot.json").read_bytes()
        self.headers = {"Content-Type": "application/json", "X-Monitor-Signature": self.signature}

    def start(self):
        files = {"snapshot.json": self.oil, "replay.json": self.fallback, "news.json": b"{}"}
        with patch.object(Path, "open", autospec=True, side_effect=lambda path, mode: BytesIO(files[path.name])):
            server = create_server(object(), port=0, access=object())
        self.port = server.server_port
        logs = patch.object(SimpleHTTPRequestHandler, "log_message")
        logs.start()
        self.addCleanup(logs.stop)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

    def request(self, method="GET", path=REPLAY_API, body=None, headers=None):
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=5)) as client:
            client.request(method, path, body=body, headers=headers or {})
            response = client.getresponse()
            return response.status, response.headers, response.read()

    def post(self, raw, path=REPLAY_API):
        return self.request("POST", path, raw, self.headers)

    def test_get_head_access_control_and_static_fallback(self):
        self.start()
        self.assertEqual(REPLAY_API, "/api/asset-replay")
        self.assertTrue(allowed_static_path("/monitor/replay.json"))
        for method in ("GET", "HEAD"):
            status, headers, body = self.request(method, REPLAY_API + "?t=1")
            self.assertEqual(status, 200)
            self.assertEqual(body, self.fallback if method == "GET" else b"")
            self.assertEqual(headers["Content-Length"], str(len(self.fallback)))
            self.assertEqual(headers["Access-Control-Allow-Origin"], "https://jonehandson11-spec.github.io")
            self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.request(path="/monitor/replay.json")[2], self.fallback)
        self.assertEqual(self.request(path="/api/assets")[0], 401)

    def test_invalid_replay_fallback_does_not_affect_oil_or_leak_data(self):
        self.fallback = b'{"detail":"private text"}'
        self.start()
        for path in (REPLAY_API, "/monitor/replay.json"):
            status, _, body = self.request(path=path)
            self.assertEqual(status, 503)
            self.assertNotIn(b"private", body)
        self.assertEqual(self.request(path=MONITOR_API)[2], self.oil)

    def test_bad_oil_fallback_does_not_disable_historical_data(self):
        self.oil = b"{}"
        self.start()
        self.assertEqual(self.request(path=MONITOR_API)[0], 503)
        status, _, raw = self.request()
        self.assertEqual((status, raw), (200, self.fallback))

    def test_rejects_bad_headers_and_unverified_body(self):
        self.start()
        for updates, expected in (({"Content-Type": "text/plain"}, 415),
                                  ({"Content-Encoding": "gzip"}, 415),
                                  ({"Content-Length": str(api.MAX_BODY_BYTES + 1)}, 413),
                                  ({"X-Monitor-Signature": ""}, 401)):
            # The handler rejects these headers before reading a body. Sending
            # unread bytes can cause Windows to reset the socket before reply.
            status, _, _ = self.request("POST", headers={**self.headers, "Content-Length": "2", **updates})
            self.assertEqual(status, expected)
        with patch.object(api, "_verify", side_effect=api.MonitorError(401, "Invalid signature")):
            self.assertEqual(self.post(wire(replay(self.now)))[0], 401)
        self.assertEqual(self.request()[2], self.fallback)

    @patch.object(api, "_verify")
    def test_accepted_updates_are_idempotent_and_isolated_from_oil(self, verify):
        self.start()
        doc = replay(self.now)
        raw = wire(doc) + b"\n"
        for _ in range(2):
            status, headers, body = self.post(raw)
            self.assertEqual((status, json.loads(body)), (200, {"asOf": doc["asOf"]}))
            self.assertNotIn("Access-Control-Allow-Origin", headers)
            verify.assert_called_with(raw, self.signature)
        self.assertEqual(self.post(raw, MONITOR_API)[0], 400)
        self.assertEqual(self.post(self.oil)[0], 400)
        self.assertEqual(self.request()[2], raw)
        self.assertEqual(self.request(path=MONITOR_API)[2], self.oil)
        self.assertEqual(self.request(path="/monitor/replay.json")[2], self.fallback)

    @patch.object(api, "_verify")
    def test_stale_future_conflicting_and_regressing_coverage_do_not_replace_latest(self, _verify):
        self.start()
        current = wire(replay(self.now))
        self.assertEqual(self.post(current)[0], 200)
        for minutes in (-20, 5, -1):
            self.assertEqual(self.post(wire(replay(self.now + timedelta(minutes=minutes))))[0], 409)
        self.assertEqual(self.post(current + b" ")[0], 409)
        for symbol in ("PAA", "GLD"):
            doc = replay(self.now + timedelta(seconds=1))
            row = doc["assets"][symbol]
            row["hours"].pop()
            row["n"] = 1
            row["through"] = "2024-01-04" if symbol == "GLD" else "2024-01-04T17:30:00Z"
            self.assertEqual(self.post(wire(doc))[0], 409)
        self.assertEqual(self.request()[2], current)


if __name__ == "__main__":
    unittest.main()
