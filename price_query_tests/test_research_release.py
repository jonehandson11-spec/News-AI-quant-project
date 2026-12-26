"""Fail closed if a published study contains unreviewed fields or mismatched panels."""
import hashlib
import json
import math
import unittest

from web.build_site import ROOT


class ResearchReleaseTests(unittest.TestCase):
    def test_release(self):
        folder = ROOT / "web" / "gvs04"
        manifest = json.loads((folder / "research-manifest.json").read_bytes())
        self.assertEqual(manifest["artifact"], "research-v1.json")
        raw = (folder / manifest["artifact"]).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(digest, manifest["sha256"])
        self.assertIn(digest, (folder / "studies.mjs").read_text(encoding="utf-8"))
        self.assertIs(manifest["deployed"], False)
        data = json.loads(raw)
        self.assertEqual(set(data), {"schema", "asOf", "version", "gvs", "r1", "r2", "provenance"})
        for key in ("schema", "version", "asOf"):
            self.assertEqual(data[key], manifest[key])
        self.assertEqual(data["gvs"]["total"], 21811)
        for value in data["provenance"].values():
            self.assertRegex(value, r"^[a-f0-9]{64}$")
        panels = {
            "gvs": ("model", {"ridge", "xgb"}, "price rule layers ruleAccuracy accuracy", "model total relevant ltc"),
            "r1": ("arm", {"A", "B", "C", "D"}, "mag ba brier signed slot zero", ""),
            "r2": ("arm", {"A", "T", "M", "F0", "slot"}, "mag ba brier signed", "calendarEligible calendarProxy")
        }
        for name, (group, variants, metrics, extra) in panels.items():
            study = data[name]
            self.assertEqual(set(study), {"version", "rows", *extra.split()})
            self.assertEqual(manifest["studies"][name], {"version": study["version"], "groups": len(study["rows"])})
            groups = {}
            for row in study["rows"]:
                self.assertEqual(set(row), {"asset", "horizon", "n", "days", group, *metrics.split()})
                self.assertRegex(row["asset"], r"^[A-Za-z0-9=.]{1,10}$")
                self.assertIn(row["horizon"], {"1h", "1d", "5d"})
                self.assertGreaterEqual(row["n"], row["days"])
                for key in metrics.split():
                    self.assertTrue(row[key] is None or math.isfinite(row[key]))
                key = (row["asset"], row["horizon"], row["n"], row["days"])
                seen = groups.setdefault(key, set())
                self.assertNotIn(row[group], seen)
                seen.add(row[group])
            for seen in groups.values():
                self.assertEqual(seen, variants)
