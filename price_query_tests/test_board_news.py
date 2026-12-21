"""Verify independent news clocks, relevance, duplicate suppression and public fields."""
from datetime import datetime, timedelta, timezone
import json
import math
import unittest

from scripts import board_news as bn

UTC = timezone.utc
T = datetime(2026, 12, 14, 10, tzinfo=UTC)
H = timedelta(hours=1)


def article(title="OPEC cuts crude oil output", body="A statement.", source="sina", name="first",
            pub=T, cap=T, modified=None):
    row = dict(source=source, publish_time=bn._stamp(pub), crawl_time=bn._stamp(cap),
               title=title, content=body, url="https://example.test/" + name)
    if modified:
        row["updated_time"] = bn._stamp(modified)
    return row


def projected(*rows, history=False, received=None, ready=None):
    items = []
    for row in rows:
        at = received or bn._time(row["crawl_time"])
        out = bn._record(row, history, at)
        out["ready"] = bn._stamp(ready or at)
        bn.validate(out)
        items.append(out)
    return items


def feature(rows, asset="Brent", cut=T, live=False, asof=None):
    return bn.features(bn.index(rows, asof), asset, cut, live)


class NewsProjectionTests(unittest.TestCase):
    def test_seed_public_only(self):
        rows = bn.load_seed()
        self.assertEqual(len(bn.ASSETS), 28)
        self.assertEqual({r["source"] for r in rows}, {"bbc", "sina"})
        self.assertEqual(len(rows), len({r["key"] for r in rows}))
        self.assertTrue(any(r["history"] for r in rows))
        self.assertTrue(any(not r["history"] for r in rows))
        self.assertLess(bn.SEED.stat().st_size, 2_000_000)
        for r in rows:
            self.assertTrue(r["published"] <= r["revision"] <= r["captured"]
                            <= r["received"] <= r["ready"])
        for sensitive in ('"article_id"', '"title"', '"content"', '"url"', '"ft"', 'https://'):
            self.assertNotIn(sensitive, json.dumps(rows))

    def test_clock_cutoffs_and_expiry(self):
        rows = projected(article(), received=T+H, ready=T+2*H)
        self.assertEqual(feature(rows)["n"], 1)
        self.assertEqual(feature(rows, cut=T+H, live=True)["n"], 0)
        self.assertEqual(feature(rows, cut=T+2*H, live=True)["n"], 1)
        self.assertEqual(feature(rows, cut=T+6*H)["n"], 0)
        self.assertEqual(feature(rows, cut=T-H)["n"], 0)
        self.assertEqual(feature(rows, cut=T, asof=T+H)["n"], 0)
        self.assertEqual(feature(rows, cut=T, asof=T+2*H)["n"], 1)
        self.assertAlmostEqual(feature(rows, cut=T+H)["heat"], .5)
        self.assertTrue(all(math.isfinite(x) for x in feature(rows).values()))

    def test_backfills_cannot_become_forecasts(self):
        pub = article()
        rows = projected(pub, history=True)
        self.assertEqual(feature(rows)["n"], 1)
        self.assertEqual(feature(rows, live=True)["n"], 0)
        self.assertEqual(bn.merge(rows, [pub], [], T+H), rows)
        self.assertEqual(bn.merge([], [article(source="ft"), article(cap=T+H)], [], T), [])

    def test_revision_and_unconfirmed_edits(self):
        first = projected(article())
        corrected = projected(article("OPEC raises oil output", cap=T+H, modified=T+H),
                              received=T+H, ready=T+2*H)
        rows = first + corrected
        self.assertGreater(feature(rows)["net"], 0)
        self.assertLess(feature(rows, cut=T+H)["net"], 0)
        self.assertGreater(feature(rows, cut=T+H, live=True)["net"], 0)
        self.assertLess(feature(rows, cut=T+2*H, live=True)["net"], 0)
        self.assertEqual(feature(rows, cut=T+2*H, live=True)["n"], 1)
        removed = article("There was no update", "Unrelated body", cap=T+H)
        revised = bn.merge(first, [removed], [], T+H)
        self.assertEqual(revised[0], first[0])
        self.assertEqual(revised[-1]["revision"], bn._stamp(T+H))
        self.assertEqual(feature(revised, cut=T+H)["n"], 0)
        self.assertEqual(feature(revised, cut=T)["n"], 1)

    def test_same_news_across_feeds_cannot_double_weight(self):
        items = projected(article(), article(source="bbc", name="mirror", body="Other words"))
        self.assertEqual(feature(items)["n"], 1)
        items = projected(article(), article(source="bbc", name="mirror", title="OPEC cuts oil supply"))
        self.assertEqual(feature(items)["n"], 1)

    def test_independent_heat_supply_demand_inventory(self):
        for title, channel, sign in [
                ("OPEC cuts crude oil output", "supply", 1),
                ("US crude oil inventories rose", "inventory", -1),
                ("原油需求下降", "demand", -1),
                ("霍尔木兹海峡遭袭，石油运输受阻", "risk", 1)]:
            with self.subTest(title=title):
                x = feature(projected(article(title)), asset="WTI")
                self.assertGreater(x[channel]*sign, 0)
        for title in ("OPEC denies cuts to oil production", "印度原油进口，出口增速放缓"):
            with self.subTest(title=title):
                x = feature(projected(article(title)))
                self.assertGreater(x["neutral"], 0)
                self.assertEqual(x["net"], 0)

    def test_object_scope(self):
        rows = projected(article("Exxon Mobil beats estimates"))
        self.assertGreater(feature(rows, asset="XOM")["net"], 0)
        self.assertEqual(feature(rows, asset="CVX")["n"], 0)
        rows = projected(article("Exxon Mobil and Chevron beat estimates"))
        self.assertGreater(feature(rows, asset="CVX")["heat"], 0)
        self.assertEqual(feature(rows, asset="XOM")["net"], 0)
        rows = projected(article("US Treasury yields rose"))
        self.assertLess(feature(rows, asset="GC=F")["net"], 0)
        self.assertLess(feature(rows, asset="GLD")["net"], 0)
        self.assertEqual(feature(rows, asset="Brent")["n"], 0)
        self.assertEqual(feature(projected(article("Gold medal for team USA")), asset="GC=F")["n"], 0)

    def test_reject_unexpected_fields_and_text(self):
        row = projected(article())[0]
        for bad in (dict(title="bad"), dict(source="ft"), dict(scores={"XOM": [1, 0, "title", 0, 0, 0]}),
                    dict(key="raw identifier"), dict(ready="2019-12-01T04:00:00Z")):
            with self.assertRaises(ValueError):
                bn.validate({**row, **bad})


if __name__ == "__main__":
    unittest.main()
