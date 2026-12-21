"""Production entry points, fixed GVS references and the forward receipt gate."""
from datetime import timedelta
from importlib.util import find_spec
from unittest.mock import patch
import json
import unittest

AVAILABLE = all(find_spec(n) is not None for n in ("numpy", "xgboost", "sklearn"))
if AVAILABLE:
    from scripts import board_gvsfit as fit, board_gvs04 as gvs
    from price_query_tests.test_board_models import T, H, CUT, bar, stamp


@unittest.skipUnless(AVAILABLE, "uses the cloud runner's CPU environment")
class OriginalGVS(unittest.TestCase):
    def setUp(self):
        self.bars = [dict(bar(a, T-2*H), high=102., low=99.) for a in fit.ASSETS[:3]]

    def predict(self, bars=None, news=(), now=None, mask="sina,bbc"):
        return fit.predict(self.bars if bars is None else bars, news, now or CUT, T,
                           (*fit.ASSETS, "XOM"), mask)

    def test_pinned_original_models_and_windows(self):
        # replay() checks the full numerical designs and the per-origin hashes
        # of each archived model and control, not just average errors.
        p = fit.replay([], [], T)
        self.assertEqual(p["coverage"]["fixedChecks"], 9212)
        self.assertEqual(p["coverage"]["extension"], 0)
        self.assertEqual(len(p["walk"]), 2303)
        json.dumps(p, allow_nan=False)
        n = {(x["asset"], x["phase"]): x["n"] for x in p["coverage"]["byPhase"]}
        for asset, original, later in zip(fit.ASSETS, (497,497,497,75), (227,227,247,36)):
            self.assertEqual((n[asset,"archive"], n[asset,"later"]), (original,later))
        brent = next(r for r in p["summary"] if r["asset"] == "Brent" and r["model"] == "pooled_xgb")
        self.assertAlmostEqual(brent["with_ft"], .34514871947303744, places=10)

    def test_strict_fold_cutoff_and_fixed_holdout(self):
        rows = [dict(phase="archive", target=stamp(CUT-H)),
                dict(phase="archive", target=stamp(CUT))]
        self.assertEqual(fit._train(rows, [0,1], [dict(cutoff=stamp(CUT))]), [0])
        for kind in fit.LAYOUT:
            rows, _, archive = fit._panel(kind)
            self.assertEqual(max(rows[i]["target"] for i in archive), fit.TRAIN_END)
            self.assertFalse(any(rows[i]["phase"] == "later" for i in archive))

    def test_market_inputs_as_of_cutoff_and_peer_month(self):
        quotes = fit._quotes(self.bars, CUT)
        oil = fit._market("WTI", T, quotes)
        self.assertEqual(len(oil), 7)
        self.assertEqual(oil[1], 3.)
        self.assertAlmostEqual(oil[4], .1)
        self.assertEqual(len(fit._market("GC=F", T, quotes)), 6)
        for bad in (dict(self.bars[0], symbol="BZG27.NYM"),
                    dict(self.bars[0], known=stamp(CUT+timedelta(seconds=1)))):
            p = self.predict([bad]+self.bars[1:])
            self.assertEqual([r["asset"] for r in p], ["GC=F"])
        self.assertEqual(self.predict(now=T), [])
        self.assertEqual(self.predict(now=CUT-timedelta(seconds=1)), [])
        self.assertEqual(self.predict(), self.predict(self.bars+[bar("Brent", T)]))

    def test_only_complete_timely_reviews_enable_news(self):
        # Isolate the forecasting gate. Use a real archived numeric vector for
        # a simulated complete judgment, never create a live review receipt.
        ix = gvs.index(gvs.load_seed())
        row = next(r for r in fit._panel("oil")[0] if r["asset"] == "Brent" and r["n"] > 0)
        ok = gvs.features(ix, "Brent", row["cutoff"])
        self.assertTrue(ok["complete"])
        base = self.predict()
        self.assertEqual({r["arm"] for r in base}, {"price"})
        def gate(ix, asset, cut, live, mask):
            self.assertTrue(live)
            self.assertEqual(cut, CUT)
            self.assertEqual(mask, "sina,bbc")
            return ok if asset == "Brent" else dict(ok, reviewed=0, complete=False)
        with patch.object(fit.gvs, "features", side_effect=gate):
            predictions = self.predict()
        self.assertEqual([r["asset"] for r in predictions if r["arm"] == "news"], ["Brent"])
        self.assertEqual([r for r in predictions if r["arm"] == "price"], base)
        future = bar("Brent", T, known=T+2*H)
        self.assertEqual(fit.settle(predictions, [future], T+H), (predictions, []))
        waiting, settled = fit.settle(predictions, [future], T+2*H)
        self.assertEqual(len(waiting), 2)
        self.assertEqual({r["arm"] for r in settled}, {"news","price"})
        self.assertTrue(all(r["actual"] is None for r in predictions))
        with self.assertRaises(ValueError):
            fit.settle([dict(predictions[0], version="different")], [future], T+2*H)
