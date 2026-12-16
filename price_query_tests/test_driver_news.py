"""Contract tests for the public factor comparison and the independent news feed."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import unittest
from unittest.mock import patch

from web.monitor_api import parse_news, MonitorError, MonitorStore, STOCKS, GOLD

ROOT = Path(__file__).resolve().parents[1] / "web" / "monitor"


class DriverNewsTests(unittest.TestCase):
    def test_driver_count_and_pairing(self):
        rows = json.loads((ROOT / "drivers.json").read_bytes())
        self.assertEqual(len({(r["symbol"], r["study"]) for r in rows}), len(rows))
        self.assertEqual({r["symbol"] for r in rows if r["study"] == "main"},
                         {*STOCKS, *GOLD, "WTI", "Brent"})
        for r in rows:
            self.assertGreater(r["mae"], 0)
            self.assertGreater(r["n"], 0)
            self.assertAlmostEqual(r["steps"][0]["alone"], r["steps"][0]["mae"])
            for step in r["steps"]:
                self.assertGreater(min(step["mae"], step["alone"]), 0)
                self.assertLessEqual(step["wins"], step["folds"])
                self.assertEqual(step["folds"], r["steps"][0]["folds"])
                self.assertLessEqual(*step["ci"])

    def setUp(self):
        self.body = (ROOT / "news.json").read_bytes()
        parse_news(self.body)
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.data = json.loads(self.body)
        self.data["asOf"] = self.data["observed"] = self.now.isoformat()
        for row in self.data["assets"].values():
            row.update(status="waiting", n=0, pending=0, next=None, last=None,
                       matchedPending=0, withNews=0, active=0, mae=None, nwMae=None)

    def test_invalid_or_private_fields_rejected(self):
        for extra in (dict(forecast=0), dict(n=1), dict(active=2), dict(matchedPending=1),
                      dict(mae=[0, 0]), dict(nwMae=[0, 0]), dict(status="bad"), dict(n=True),
                      dict(n=1, last=self.now.isoformat(), mae=[1, 2])):
            doc = json.loads(json.dumps(self.data))
            doc["assets"]["XOM"].update(extra)
            with self.subTest(extra=extra), self.assertRaises(MonitorError):
                parse_news(json.dumps(doc).encode())

    def test_no_downgrade_after_score(self):
        store = MonitorStore(ROOT / "nonexistent", parse_news)
        older = json.dumps(self.data).encode()
        self.data["assets"]["GLD"].update(n=1, withNews=1, active=1, status="scored",
                                          last=(self.now - timedelta(hours=2)).isoformat(),
                                          mae=[0.1, 0.2], nwMae=[0.1, 0.2])
        scored = json.dumps(self.data).encode()
        with patch("web.monitor_api._verify"):
            store.publish(scored, "")
            before = json.loads(older)
            before["asOf"] = (self.now + timedelta(seconds=1)).isoformat()
            with self.assertRaises(MonitorError):
                store.publish(json.dumps(before).encode(), "")
        self.assertEqual(store.read(), scored)
