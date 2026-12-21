"""Clock, instrument and deterministic reconstitution checks for cloud research."""
import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import find_spec

AVAILABLE = all(find_spec(name) is not None for name in ("numpy", "xgboost"))
if AVAILABLE:
    from scripts import board_models as model

T = datetime(2026, 12, 22, 13, tzinfo=timezone.utc)
H = timedelta(hours=1)
CUT = T - timedelta(minutes=15)
ASSETS = ("Brent", "WTI")


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def bar(asset, t, known=None, move=.1):
    return dict(asset=asset, t=stamp(t), target=stamp(t+H), start=100., end=100.+move,
                symbol=model.board_prices.contract(asset, t), known=stamp(known or t+H))


def seed(assets=ASSETS):
    rows = []
    for i in range(24):
        for j, asset in enumerate(assets):
            row = bar(asset, T - (120-i)*H, move=(i+j) % 9 * .01 - .04)
            row.update(period="archive", contract=row.pop("symbol"), actual=row["end"]-100.)
            rows.append(row)
    return rows


def news(known, history=False):
    return dict(source="sina", published=stamp(T-H), revision=stamp(T-H), received=stamp(T-H),
                ready=stamp(known), history=history, item="item", key="v", headline="h", body="b",
                scores={"Brent": [1, 1, 1, 0, 0, 0]})


@unittest.skipUnless(AVAILABLE, "The model job installs numpy and xgboost-cpu")
class CloudModels(unittest.TestCase):
    def setUp(self):
        self.bars = [bar(a, T-2*H) for a in ASSETS]
        self.seed = seed()

    def predict(self, *, quotes=None, features=None, now=CUT, mask="sina,bbc"):
        return model.predict(self.bars if quotes is None else quotes, features or [],
                             now, T, ASSETS, self.seed, mask)

    def test_strict_seal_and_no_reissuance_for_late_inputs(self):
        self.assertEqual(self.predict(now=CUT-timedelta(seconds=1)), [])
        self.assertEqual(self.predict(now=T), [])
        base = self.predict()
        self.assertEqual(len(base), 4)
        self.assertEqual([r["arm"] for r in self.predict(mask="")], ["price", "price"])
        self.assertTrue(all(r["actual"] is None and r["known"] is None for r in base))
        extra = [bar("Brent", T), bar("WTI", T-H), bar("Brent", T-6*H, known=CUT+H)]
        self.assertEqual(base, self.predict(quotes=list(reversed(self.bars+extra)),
                                            features=[news(CUT+H)]))
        for bad in [dict(self.bars[1], known=stamp(CUT+timedelta(seconds=1))),
                    dict(self.bars[1], symbol="CLF27.NYM"), dict(self.bars[1], symbol="CL=F"),
                    dict(self.bars[1], start=None), dict(self.bars[1], end=float("nan"))]:
            self.assertEqual(self.predict(quotes=[self.bars[0], bad]), [])

    def test_history_can_recover_old_bars_but_forward_cannot(self):
        payload = [dict(r, known=stamp(T+2*H)) for r in self.bars]
        payload.extend(bar(a, T, T+2*H) for a in ASSETS)
        self.assertEqual(self.predict(quotes=payload), [])
        replay = model.replay(payload, [news(T+2*H, True)], T+3*H, self.seed)
        self.assertEqual([(r["asset"], r["n"]) for r in replay["walk"]], [("Brent", 1), ("WTI", 0)])
        self.assertEqual(len(replay["summary"]), 4)
        altered = [dict(r, end=102.) if r["t"] == stamp(T) else r for r in payload]
        other = model.replay(altered, [news(T+2*H, True)], T+3*H, self.seed)
        for before, after in zip(replay["walk"], other["walk"]):
            self.assertNotEqual(before["actual"], after["actual"])
            for k in ("price", "full", "no_ft"):
                self.assertEqual(before[k], after[k])

    def test_live_feature_clock(self):
        def count(entry):
            idx = model.board_news.index([entry], asof=CUT)
            x = model._features("Brent", T, "BZH27.NYM", {}, model._book(self.bars, CUT), idx, live=True)
            return x[len(model.MARKET)]
        self.assertEqual(count(news(CUT)), 1)
        self.assertEqual(count(news(CUT+timedelta(seconds=1))), 0)
        self.assertEqual(count(news(CUT, history=True)), 0)

    def test_settlement_is_time_and_month_specific_and_immutable(self):
        pending = self.predict()
        target = bar("Brent", T, T+2*H, move=1.5)
        wrong = dict(target, symbol="BZG27.NYM")
        for rows, now in (([wrong], T+2*H), ([target], T+H), ([bar("Brent", T-H)], T+2*H)):
            self.assertEqual(model.settle(pending, rows, now), (pending, []))
        revision = dict(target, known=stamp(T+3*H), end=200.)
        waiting, settled = model.settle(pending, [revision, target], T+4*H)
        self.assertEqual(len(waiting), 2)
        self.assertEqual(len(settled), 2)
        self.assertTrue(all(r["known"] == target["known"] for r in settled))
        self.assertAlmostEqual(settled[0]["actual"], 1.5)
        self.assertIsNone(pending[0]["actual"])
        with self.assertRaises(ValueError):
            model.settle(settled, [target], T+4*H)

    def test_prepared_panel_is_price_only_and_cannot_bridge_maturities(self):
        bad = dict(self.seed[0], actual=5.)
        with self.assertRaises(ValueError):
            model.replay([], [], T, [bad])
        with self.assertRaises(ValueError):
            model.replay([], [], T, self.seed + self.seed)
        valid = self.predict()
        self.seed = [dict(row, price=77., n=1234, ft=12, full=-200.) for row in self.seed]
        self.assertEqual(self.predict(), valid)

    def test_shared_ridge_matches_direct_penalized_solve(self):
        np = model.np
        rng = np.random.default_rng(42)
        x = rng.normal(size=(27, 3))
        y = rng.normal(size=len(x))
        ids = np.repeat([0, 1, 2], [4, 9, 14])
        w = len(ids) / (3*np.bincount(ids)[ids])
        got = model._ridge(x, y, ids, w, x, ids, 3)
        center = np.average(x, axis=0, weights=w)
        z = (x-center) / np.sqrt(np.average((x-center)**2, axis=0, weights=w))
        design = np.column_stack([np.eye(3)[ids], z] + [z*(ids == a)[:, None] for a in range(3)])
        penalty = np.diag([0.]*3 + [48.]*3 + [144.]*9)
        expected = design @ np.linalg.solve((design.T*w) @ design + penalty, (design.T*w) @ y)
        np.testing.assert_allclose(got, expected, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
