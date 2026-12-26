"""Synthetic, offline checks of the forward coverage boundary. No learner or replay."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

try:
    from scripts import forward_coverage as f
except ZoneInfoNotFoundError as exc:
    raise unittest.SkipTest("IANA time zone data required") from exc


CHECK = "2026-12-26T00:34:13Z"


def record(arm="price", track="gvs", **changes):
    study, version, _ = f.TRACKS[track]
    company = track == "issuer"
    start = f.dt("2026-12-21T16:30:00Z" if company else "2026-12-21T14:00:00Z")
    r = dict(study=study, version=version, arm=arm, asset="XOM" if company else "Brent",
             contract="XOM" if company else "BZH27.NYM", mask="sina,bbc",
             t=f.utc(start), target=f.utc(start+f.HOUR), cutoff=f.utc(start-f.LAG),
             issued=f.utc(start-f.LAG), known=f.utc(start+f.HOUR+f.LAG),
             actual=0., shared_heads=.1, pooled_xgb=-.2)
    return dict(r, **changes)


class ForwardCoverage(unittest.TestCase):
    def test_exact_repeats_are_not_extra_successes(self):
        p, n = record(), record("news")
        w, repeats = f.unique_windows([p, n, p.copy(), n.copy()], "gvs", CHECK)
        self.assertEqual((len(w), repeats), (1, 2))
        self.assertEqual(set(next(iter(w.values()))), {"price", "news"})
        with self.assertRaises(ValueError):
            f.unique_windows([p, dict(p, pooled_xgb=.5)], "gvs", CHECK)

    def test_within_issue_identity_and_clock(self):
        for delta in (dict(issued="2026-12-21T13:56:00Z"), dict(mask="bbc"),
                      dict(known="2026-12-21T15:20:00Z"), dict(actual=.5)):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                f.unique_windows([record(), record("news", **delta)], "gvs", CHECK)

    def test_no_replay_wrong_version_delivery_or_stale_issue(self):
        for delta in (dict(study="replay"), dict(version="expired"),
                      dict(contract="BZG27.NYM"), dict(arm="full"),
                      dict(issued="2026-12-21T13:44:59Z"), dict(issued=record()["t"]),
                      dict(issued="2026-12-21T13:59:35Z"),
                      dict(cutoff="2026-12-21T13:44:00Z"), dict(known=record()["t"]),
                      dict(known="2026-12-27T00:00:00Z"), dict(actual=float("nan"))):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                f.unique_windows([record(**delta)], "gvs", CHECK)

    def test_issuer_rule_and_mask(self):
        p, r, n = [record(arm, "issuer") for arm in ("price", "rule", "news")]
        self.assertEqual(len(f.unique_windows([p, r, n], "issuer", CHECK)[0]), 1)
        for rows in ([n], [p, n], [dict(p, mask="price"), dict(n, mask="price")]):
            with self.assertRaises(ValueError):
                f.unique_windows(rows, "issuer", CHECK)

    def test_first_witness_and_full_batch_only(self):
        n, p = record("news"), record()
        # The synthetic oil model emits the news arm before price.
        signed = [dict(x, actual=None, known=None) for x in (n, p)]
        seal = dict(version=p["version"], issued=p["issued"], mask=p["mask"],
                    n=2, newsCount=1, assets=[p["asset"]], commitment=f.digest(signed))
        at = f.dt(p["issued"])
        self.assertTrue(f.batch_valid([p, n], "gvs", (at, seal)))
        for witness in (None, (f.dt(p["t"]), seal), (at-f.LAG, seal),
                        (at, dict(seal, problem="late_commit")), (at, dict(seal, mask="bbc")),
                        (at, dict(seal, newsCount=0)), (at, dict(seal, commitment=f.digest([])))):
            self.assertFalse(f.batch_valid([p, n], "gvs", witness))
        self.assertFalse(f.batch_valid([p], "gvs", (at, seal)))
        self.assertFalse(f.batch_valid([p, dict(n, shared_heads=.3)], "gvs", (at, seal)))
        with patch.object(f, "git", return_value=b"a 100\nb 200\n"), \
             patch.object(f, "records", side_effect=[{p["t"]:seal}, {p["t"]:dict(seal, verified=True)}]):
            clock, first = f.commitments("test", "gvs")[p["t"]]
        self.assertEqual((clock.timestamp(), first), (100, seal))

    def test_stage_order(self):
        for i, stage in enumerate(("empty", "late", "unscored", "unused", "paired")):
            self.assertEqual(f.stage(*(j < i for j in range(4))), stage)
        for args in ((False, True, False, False), (True, False, True, False),
                     (True, True, False, True)):
            with self.assertRaises(ValueError):
                f.stage(*args)

    def test_grid_includes_first_open_issue_window(self):
        for track, checked, expected, slots, first in (
                ("gvs", CHECK, 213, 77, "2026-12-21T14:00:00Z"),
                ("issuer", "2026-12-26T00:34:21Z", 281, 26, "2026-12-21T16:30:00Z")):
            rows = list(f.grid(track, checked))
            self.assertEqual(len(rows), expected)
            self.assertEqual(len({(a, t) for a, t, _ in rows}), expected)
            self.assertEqual(len({t for _, t, _ in rows}), slots)
            self.assertEqual(len({d for _, _, d in rows}), 4)
            self.assertEqual(f.utc(min(t for _, t, _ in rows)), first)

    def test_projection_ignores_replay_and_pairs_only_exact_cross_track_keys(self):
        from scripts import board_news
        p = record()
        t = f.dt(p["t"])
        key = (p["asset"], t)
        meta = {track:dict(version=v, protocol=protocol, model=f.MODEL, checked=CHECK,
                           settledHash=f.digest([]), pending=0, quarantined=0)
                for track, (_, v, protocol) in f.TRACKS.items()}
        current = dict(version=meta["rule"]["version"], signalVersion=meta["rule"]["protocol"],
                       gvs=meta["gvs"], issuer=meta["issuer"], checked=CHECK, barsHash=f.digest([]))
        def records(_, name):
            return {"current":current, "bars":[]}[name]  # Any replay access fails.
        def grid(track, _):
            return [(key[0], t, "2026-12-21")] if track == "gvs" else []
        def verified(_, track, meta):
            if track == "issuer":
                return {}, {}, 0
            pair = dict(price=p, news=record("news")) if track == "gvs" else cloud
            return {key:pair}, {p["t"]:{}}, 0
        with patch.object(f.subprocess, "run", return_value=SimpleNamespace(returncode=0)), \
             patch.object(board_news, "load_seed", return_value=[]), \
             patch.object(f, "records", side_effect=records), patch.object(f, "ledger", return_value=[]), \
             patch.object(f, "grid", side_effect=grid), patch.object(f, "verified", side_effect=verified), \
             patch.object(f, "evidence", return_value=lambda a, used:"paired"):
            for delta in ({}, dict(mask="bbc"), dict(actual=.5), dict(known="2026-12-21T15:16:00Z")):
                cloud = {arm:record(arm, "rule", issued="2026-12-21T13:56:00Z", **delta)
                         for arm in ("price", "news")}
                row = f.compute("a"*40)["gvs"]["days"][0]
                self.assertEqual((row["paired"], row.get("triple", 0)), (1, int(not delta)))
