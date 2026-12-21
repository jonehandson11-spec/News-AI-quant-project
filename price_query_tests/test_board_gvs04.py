"""Cross-platform parity and point-in-time tests for the original GVS 04 protocol."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import gzip
import json
import math
import struct
import unittest

from scripts import board_gvs04 as g, board_llm as llm

T = datetime(2025, 12, 21, 12, 45, tzinfo=timezone.utc)
M = timedelta(minutes=1)


def candidate(*, kind="oil", key="a", published=T-12*M, received=T-4*M, history=False, **kwargs):
    title = "OPEC cuts crude oil production" if kind == "oil" else "COMEX gold futures rose"
    return next(r for r in g.classify("sina", title, title, published, received, key*32,
                                      history=history, **kwargs) if r["kind"] == kind)


def receipt(row, title, body, ready, decision, events):
    task = llm.make_task(row["kind"], dict(source=row["source"], title=title, content=body,
                                         publish_time=row["published"]), row)
    sample = dict(task_id=task["task_id"], model=llm.MODEL, model_snapshot=None, decision=decision,
                  channel="stocks" if events else "supply", object="crude", observation="test fixture",
                  modality="report", evidence=body, amount=None, quantity=None, negation_or_limit=None,
                  reason="unit test", events=events)
    return llm.accept(task, sample, ready)


class FrozenGVS(unittest.TestCase):
    def test_exact_news_matrices(self):
        # These digests come directly from the two original frozen studies,
        # excluding market inputs. The gold prior appends 11 original surprises.
        origin = {
            "oil": {
                "rule": "772e4246bff900657800c895d8f9ccfd6774f3a61f05e576a0149c5673f7767c",
                "all": "210dd9514ba25d3cdad978f10abf13d08396340b9a3db1baa47b706a347f1270",
                "dec_all": "8c1e61a806cb700fcea5fa0c013fc20af5fe2ea027ff92bee71000aa332e8de3",
                "layers": "9c559f7079004f69ec515b6dcbfb83e9e938bc5920cd43f2189d4d2d7c598f85",
                "prior": "71e3d276b3ccf4dd2e7f023b02ac8b945e6feb39d4a07d92d6ee79a6b32fbe30",
            },
            "metal": {
                "rule": "54c8ebabd52ca3521c3673a093e1f4b6396a2f8f05eb8dcc72205f8394ed4d7c",
                "all": "8247629bf2217e47c5b2e4d7dd1ac03639a53d756c34fe7e412a45153cc5c5e1",
                "prior": "a2c8010fb96ea970023fda56e4fc86b0720d3db48f7970045b73e31222a951ec",
            },
        }
        px = json.loads(gzip.decompress(g.SEED.with_name("board_gvsfit_seed.json.gz").read_bytes()))
        seed = g.load_seed()
        self.assertEqual(len(seed), 971)
        self.assertEqual(len({r["key"] for r in seed}), 890)
        ix = g.index(seed)
        for family, refs in origin.items():
            hashes = {arm: sha256() for arm in refs}
            for record in px["families"][family]["rows"]:
                w = dict(zip(px["columns"], record, strict=True))
                cut = g._dt(w["t"]) - 15*M
                f = g.features(ix, w["asset"], cut)
                self.assertEqual((f["n"], f["reviewed"], f["ft"]), (w["n"], w["n"], w["ft"]))
                for arm, digest in hashes.items():
                    vec = f[arm]
                    digest.update(struct.pack("<%dd" % len(vec), *vec))
            self.assertEqual({tag: d.hexdigest() for tag, d in hashes.items()}, refs)

    def test_archive_never_transferred_to_forward(self):
        seed = g.load_seed()
        r = seed[0]
        cut = g._dt(r["published"]) + M
        asset = next(iter(r["assets"]))
        self.assertEqual(g.features(seed, asset, cut, live=True)["n"], 0)
        self.assertTrue(g.features(seed, asset, cut)["complete"])
        with self.assertRaises(ValueError):
            g.index([dict(r, history=False)])
        with self.assertRaises(ValueError):
            g.index([r, r])

    def test_invalid_or_unrelated(self):
        self.assertEqual(g.classify("bbc", "Olive oil", "Olive oil shortage", T, T, "a"*32), [])
        bad = candidate()
        with self.assertRaises(ValueError):
            g.validate(dict(bad, title="extra"))
        with self.assertRaises(ValueError):
            g.validate(dict(bad, source="ft"))
        with self.assertRaises(ValueError):
            g.validate(dict(bad, received=g._utc(T-30*M)))
        with self.assertRaises(ValueError):
            g.features([], "XOM", T)

    def test_live_receipt_and_six_hour_boundary(self):
        for kind, asset, width in (("oil", "Brent", 78), ("metal", "GLD", 68)):
            row = candidate(kind=kind, received=T+M)
            self.assertEqual(g.features([row], asset, T, live=True)["n"], 0)
            self.assertEqual(g.features([row], asset, T, live=False)["n"], 1)
            latest = g.features([row], asset, T+M, live=True)
            self.assertEqual((latest["n"], latest["reviewed"], latest["complete"]), (1, 0, False))
            self.assertEqual(len(latest["prior"]), width)
            self.assertTrue(all(math.isnan(x) for x in latest["prior"]))
            self.assertEqual(g.features([row], asset, T+M, mask="bbc")["n"], 0)
            self.assertEqual(g.features([row], asset, T-12*M+6*g.H)["n"], 0)
            changed = candidate(kind=kind, revision=T+M, received=T+M)
            self.assertEqual(g.features([changed], asset, T)["n"], 0)

    def test_title_dedup_at_cutoff(self):
        before = candidate()
        later = candidate(key="b", published=T-2*M, received=T+M)
        ix = g.index([later, before])
        a, = list(ix.select("WTI", "sina", T, True))
        b, = list(ix.select("WTI", "sina", T+M, True))
        self.assertEqual((a[-1]["key"], b[-1]["key"]), (before["key"], later["key"]))

    def test_direction_does_not_change_weight_time_or_count(self):
        event = candidate()
        def project(signed, ready):
            title = "OPEC cuts crude oil production"
            rr = receipt(event, title, title, ready, "neutral" if not signed else "supply_tight", [])
            return g.features([dict(event, review=rr)], "WTI", T, live=True)
        a, b = project(0, T), project(1, T)
        self.assertTrue(a["complete"] and b["complete"])
        self.assertEqual(project(1, T+M)["reviewed"], 0)
        changed = [j for j, (x, y) in enumerate(zip(a["prior"], b["prior"], strict=True))
                   if x != y and not (math.isnan(x) and math.isnan(y))]
        self.assertEqual(changed, [2, 14, 15, 23])

class OilReleases(unittest.TestCase):
    def make(self, role, key, *, source="sina", period="2025-12-11", time=None):
        public = T-8*g.H if role == "prior" else T-30*M
        p = public if time is None else time
        title = "US crude oil inventory " + role + " update " + key
        body = ("US crude oil inventory expected to rise by 1.2 million barrels" if role == "prior"
                else "US crude oil inventory fell by 2.1 million barrels")
        record, = (r for r in g.classify(source, title, body, p, p+M, key*32)
                   if r["kind"] == "oil")
        release = dict(topic=g.TOPICS["oil"][0], period=period, role=role, unit="million bbl",
                       basis="weekly stock change", release=g._utc(T-g.H),
                       value=1.2 if role == "prior" else -2.1, previous=None, revision=None,
                       evidence=body)
        record["review"] = receipt(record, title, body, p+2*M, "neutral", [release])
        assert body not in json.dumps(record)
        return record

    @staticmethod
    def at(rows, cut=T, mask="sina,bbc"):
        return g.features(rows, "WTI", cut, live=True, mask=mask)["prior"][-3:]

    def test_prior_is_independent_and_first_print_only(self):
        prior = self.make("prior", "a", source="bbc")
        actual = self.make("actual", "b")
        late = self.make("actual", "c", time=T-5*M)
        self.assertAlmostEqual(self.at([prior, actual])[0], -3.3)
        self.assertAlmostEqual(self.at([prior, actual, late])[0], -3.3)
        self.assertTrue(math.isnan(self.at([prior, actual], mask="sina")[0]))
        self.assertTrue(math.isnan(self.at([prior, actual, late], T+6*g.H-10*M)[0]))
        self.assertTrue(math.isnan(self.at([actual])[0]))
        self.assertTrue(math.isnan(self.at([prior, self.make("actual", "d", period="2025-12-04")])[0]))
        self.assertTrue(math.isnan(self.at([prior, self.make("recap", "e")])[0]))

    def test_missing_units_text_and_late_expectations_fail_closed(self):
        for bad in (dict(unit="barrels"), dict(evidence="unexpected"), dict(value=float("nan")),
                    dict(period="2026-12"), dict(basis="monthly"), dict(release=g._utc(T-8*g.H))):
            row = self.make("prior", "c")
            row["review"]["events"][0].update(bad)
            with self.assertRaises(ValueError):
                self.at([row])
        old = self.make("prior", "c")
        old["review"]["historical_only"] = True
        with self.assertRaises(ValueError):
            self.at([old])
