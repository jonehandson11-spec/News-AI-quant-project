"""Independent hourly cloud research. No network, order entry or mutable ledger.

The pinned public walk supplies prices and targets only. Its earlier archive is
the warm-up. The later panel and subsequent eligible bars are the replay. News
in the retrospective design uses publication time. A forward design requires
actual arrival and score readiness at t-15m, including the dated peer quote.
All training statistics, including imputation, use the training rows only.
"""
from __future__ import annotations

import gzip
import json
import math
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import stdev
from zoneinfo import ZoneInfo

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_var] = "1"

import numpy as np
from xgboost import XGBRegressor

from scripts import board_news, board_prices

VERSION = "cloud-h1-v1"
STUDY = "cloud"
SEED = Path(__file__).resolve().parents[1] / "web/gvs04/results.json.gz"
H = timedelta(hours=1)
LAG = timedelta(minutes=15)
NY = ZoneInfo("America/New_York")
PEER = {"Brent": "WTI", "WTI": "Brent"}
FUTURES = {"Brent": ("BZ", "NYM"), "WTI": ("CL", "NYM"), "GC=F": ("GC", "CMX")}
SIGNALS = ("n", "heat", "net", "neutral", "sina", "bbc", "supply", "demand", "inventory", "risk")
MARKET = ("lag_1h", "return_3h", "vol_6h", "peer_1h", "clock_sin", "clock_cos")
MODELS = ("shared_heads", "pooled_xgb")


def _dt(x):
    if isinstance(x, str):
        x = datetime.fromisoformat(x.replace("Z", "+00:00"))
    if x.utcoffset() is None:
        raise ValueError("timezone required")
    return x.astimezone(timezone.utc)


def _iso(x):
    return _dt(x).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pool(asset):
    if asset in PEER:
        return "oil"
    return asset if asset in ("GC=F", "GLD") else "companies"


@dataclass(frozen=True)
class _Bar:
    asset: str
    symbol: str
    t: datetime
    start: float
    end: float
    known: datetime
    period: str

    @property
    def y(self):
        return 100 * (self.end / self.start - 1)


def _observations(rows, bound, seed=False):
    for r in rows:
        t, end = _dt(r["t"]), _dt(r["target"])
        known = end if seed else _dt(r["known"])
        if known > bound or end != t + H or known < end:
            continue
        if r["start"] is None or r["end"] is None:
            continue
        prices = (float(r["start"]), float(r["end"]))
        if any(not math.isfinite(p) or p <= 0 for p in prices):
            continue
        asset = r["asset"]
        symbol = (r["contract"] or asset) if seed else r["symbol"]
        if asset in FUTURES:
            root, suffix = FUTURES[asset]
            if not symbol or not re.fullmatch(root + r"[FGHJKMNQUVXZ]\d\d\." + suffix, symbol):
                continue
        elif symbol != asset:
            continue
        bar = _Bar(asset, symbol, t, *prices, known, r["period"] if seed else "cloud")
        if seed and not math.isclose(r["actual"], bar.y, rel_tol=0, abs_tol=1e-6):
            raise ValueError("seed return disagrees with prices")
        yield bar


def _book(bars, bound):
    """First observation wins. Reject contradictory simultaneous receipts."""
    book = {}
    for r in sorted(_observations(bars, bound), key=lambda x: x.known):
        first = book.setdefault((r.asset, r.t, r.symbol), r)
        if first.known == r.known and first != r:
            raise ValueError("ambiguous first receipt")
    return book


def _panel(seed, book, bound, pools=None):
    if seed is None:
        seed = json.loads(gzip.decompress(SEED.read_bytes()))["queries"]["walk"]["rows"]
    pinned = {}
    latest = {}
    for bar in _observations(seed, bound, seed=True):
        if pools is not None and _pool(bar.asset) not in pools:
            continue
        key = bar.asset, bar.t
        if key in pinned:
            raise ValueError("duplicate seed")
        pinned[key] = bar
        latest[bar.asset] = max(bar.t, latest.get(bar.asset, bar.t))
    rows = list(pinned.values())
    for r in book.values():
        if r.asset not in latest or r.t <= latest[r.asset]:
            continue
        if board_prices.eligible(r.asset, r.t) and r.symbol == board_prices.contract(r.asset, r.t):
            rows.append(r)
    return sorted(rows, key=lambda x: (x.t, x.asset)), pinned


def _market(asset, t, symbol, pinned, book, historical, live):
    # Reconstruct only fields supported by endpoint pairs. Missing historical
    # lags stay missing. A new live prediction may not use a seed as a receipt.
    def lookup(a, at, s):
        if historical:
            b = pinned.get((a, at))
            return b if b and b.symbol == s else None
        b = book.get((a, at, s))
        # _book already rejected anything collected after the evaluation as-of.
        # Historical lag prices can be verified later. The pending origin cannot.
        return b if b and (not live or b.known <= t - LAG) else None

    at = t.replace(hour=2, minute=30) if asset.endswith(".HK") else t - 2*H
    lag = []
    for i in range(6):
        b = lookup(asset, at - i*H, symbol)
        if not b:
            break
        lag.append(b)
    peer = None
    if asset in PEER:
        other = PEER[asset]
        if historical:
            peer = pinned.get((other, at))
            current = pinned.get((other, t))
            if peer and (not current or peer.symbol != current.symbol):
                peer = None
        else:
            peer = lookup(other, at, board_prices.contract(other, t))
    if not historical and (not lag or (asset in PEER and not peer)):
        return None
    # Do not stitch prices across a halt, break or contract change.
    r3 = 100 * (lag[0].end / lag[2].start - 1) if len(lag) >= 3 and asset in FUTURES else np.nan
    vol = stdev(r.y for r in lag) if len(lag) == 6 else np.nan
    angle = 2 * math.pi * (t - H).astimezone(NY).hour / 24
    return [lag[0].y if lag else np.nan, r3, vol, peer.y if peer else np.nan,
            math.sin(angle), math.cos(angle)]


def _features(asset, t, symbol, pinned, book, index, historical=False, live=False):
    market = _market(asset, t, symbol, pinned, book, historical, live)
    if market is None:
        return None
    v = board_news.features(index, asset, t - LAG, live=live)
    return market + [v[key] if v[key] is not None else np.nan for key in SIGNALS]


def _ridge(x, y, ids, w, test, targets, n_assets):
    good = np.isfinite(x)
    varying = (np.max(x, axis=0, where=good, initial=-np.inf)
               > np.min(x, axis=0, where=good, initial=np.inf))
    flags = good.any(0) & ~good.all(0)
    mass = w[:, None] * good[:, varying]
    mass /= mass.sum(axis=0)
    center = np.nansum(mass * x[:, varying], axis=0)
    variance = np.nansum(mass * (x[:, varying] - center)**2, axis=0)

    def design(a):
        z = (a[:, varying] - center) / np.sqrt(np.maximum(variance, 1e-24))
        return np.column_stack((np.clip(np.nan_to_num(z), -6, 6), np.isnan(a[:, flags])))

    z, future = design(x), design(test)
    width = z.shape[1]
    eye = np.eye(width)
    lhs, rhs = 48.0 * eye, np.zeros(width)
    blocks = []
    for i in range(n_assets):
        group = ids == i
        mu, avg = z[group].mean(0), y[group].mean()
        centered = z[group] - mu
        weighted = centered.T * w[group]
        gram, cross = weighted @ centered, weighted @ (y[group] - avg)
        # Exact elimination of asset offsets. Same 48/144 ridge penalties as
        # the desktop estimator, without materialising a large sparse design.
        if n_assets > 1:
            block = np.linalg.solve(gram + 144 * eye, np.column_stack((gram, cross)))
            lhs += 144 * block[:, :-1]
            rhs += 144 * block[:, -1]
        else:
            lhs += gram
            rhs += cross
            block = None
        blocks.append((mu, avg, block))
    shared = np.linalg.solve(lhs, rhs)
    out = np.empty(len(test))
    for i, (mu, avg, block) in enumerate(blocks):
        group = targets == i
        slopes = shared if block is None else shared + block[:, -1] - block[:, :-1] @ shared
        out[group] = avg + (future[group] - mu) @ slopes
    return out


def _fit(train, test, arms):
    x = np.asarray([f for _, f in train], dtype=float)
    y = np.asarray([r.y for r, _ in train], dtype=float)
    names = sorted({r.asset for r, _ in train})
    ids = np.asarray([names.index(r.asset) for r, _ in train])
    targets = np.asarray([names.index(r[0]) for r in test])
    future = np.asarray([r[1] for r in test], dtype=float)
    w = len(ids) / (len(names) * np.bincount(ids)[ids])
    dummies = np.arange(1, len(names))
    outputs = {}
    for arm in arms:
        width = len(MARKET) if arm == "price" else x.shape[1]
        a, b = x[:, :width], future[:, :width]
        ridge = _ridge(a, y, ids, w, b, targets, len(names))
        a = np.column_stack((a, ids[:, None] == dummies))
        b = np.column_stack((b, targets[:, None] == dummies))
        good = np.isfinite(a)
        keep = ((np.max(a, axis=0, where=good, initial=-np.inf)
                > np.min(a, axis=0, where=good, initial=np.inf)) | (good.any(0) & ~good.all(0)))
        if keep.any():
            model = XGBRegressor(objective="reg:squarederror", n_estimators=32, max_depth=2,
                                 learning_rate=0.06, min_child_weight=8.0, reg_lambda=10.0,
                                 random_state=42, tree_method="hist", n_jobs=1)
            tree = model.fit(a[:, keep], y, sample_weight=w).predict(b[:, keep])
        else:
            tree = np.full(len(test), np.average(y, weights=w))
        if not (np.isfinite(tree).all() and np.isfinite(ridge).all()):
            raise ValueError("nonfinite predictions")
        outputs[arm] = [{m: round(float(v), 8) for m, v in zip(MODELS, pair)}
                        for pair in zip(ridge, tree)]
    return outputs


def _design(bars, news, bound, seed, pools=None):
    book = _book(bars, bound)
    panel, pinned = _panel(seed, book, bound, pools)
    idx = board_news.index(news, asof=bound)
    groups = defaultdict(list)
    for r in panel:
        x = _features(r.asset, r.t, r.symbol, pinned, book, idx, historical=r.period != "cloud")
        if x is not None:
            groups[_pool(r.asset)].append((r, x))
    return groups, pinned, book, idx


def replay(bars, news, now, seed=None):
    """Expanding session folds. The cloud arm has no FT component."""
    groups, _, _, _ = _design(bars, news, _dt(now), seed)
    walk, summary = [], []
    losses = defaultdict(list)
    for rows in groups.values():
        days = defaultdict(list)
        for r, x in rows:
            if r.period == "archive":
                continue
            # 18:00 New York starts the next futures trading day.
            session = r.t.astimezone(NY) + (6*H if r.asset in FUTURES else 0*H)
            days[session.date()].append((r, x))
        for _, test in sorted(days.items()):
            first = min(r.t for r, _ in test) - LAG
            # Retrospective publication/market clock. Only completed outcomes
            # before the session's first cutoff may enter its training set.
            train = [(r, x) for r, x in rows if r.t + H < first]
            warm = {r.asset for r, _ in train}
            test = [(r, x) for r, x in test if r.asset in warm]
            if not test:
                continue
            pred = _fit(train, [(r.asset, x) for r, x in test], ("price", "news"))
            for i, (r, x) in enumerate(test):
                p, n = pred["price"][i], pred["news"][i]
                for m in MODELS:
                    losses[r.asset, m].append((abs(p[m] - r.y), abs(n[m] - r.y)))
                walk.append(dict(asset=r.asset, period="cloud", t=_iso(r.t), target=_iso(r.t+H),
                                 contract=r.symbol, actual=r.y, price=p["pooled_xgb"], full=n["pooled_xgb"],
                                 no_ft=n["pooled_xgb"], n=int(x[len(MARKET)]), ft=0, start=r.start, end=r.end))
    for (asset, model), pairs in sorted(losses.items()):
        market, news_only = np.mean(pairs, axis=0).tolist()
        summary.append(dict(asset=asset, model=model, period="cloud", n=len(pairs),
                            price=market, no_ft=news_only, with_ft=news_only))
    return dict(walk=sorted(walk, key=lambda r: (r["t"], r["asset"])), summary=summary)


def predict(bars, news, now, t, assets, seed=None, mask="sina,bbc"):
    """Build deterministic candidates. Caller seals once, before the start time."""
    t, now = _dt(t), _dt(now)
    cut = t - LAG
    if not cut <= now < t:
        return []
    candidates = sorted({a for a in assets if board_prices.eligible(a, t)})
    if not candidates:
        return []
    feeds = set(mask.split(",")) & {"sina", "bbc"}
    mask = ",".join(k for k in ("sina", "bbc") if k in feeds) or "price"
    news = [q for q in news if q["source"] in feeds]
    pools = {_pool(a) for a in candidates}
    groups, pinned, book, idx = _design(bars, news, cut, seed, pools)
    output = []
    for pool in sorted(pools):
        train = [(r, x) for r, x in groups[pool] if r.known < cut]
        warm = {r.asset for r, _ in train}
        test = []
        for a in candidates:
            if a in warm:
                x = _features(a, t, board_prices.contract(a, t), pinned, book, idx, live=True)
                if x is not None:
                    test.append((a, x))
        if not test:
            continue
        pred = _fit(train, test, ("price", "news") if feeds else ("price",))
        for i, (asset, _) in enumerate(test):
            for arm, predictions in pred.items():
                output.append(dict(study=STUDY, version=VERSION, asset=asset, arm=arm, mask=mask,
                                   contract=board_prices.contract(asset, t), t=_iso(t), cutoff=_iso(cut),
                                   issued=_iso(now), target=_iso(t+H), known=None, actual=None, **predictions[i]))
    return output


def settle(pending, bars, now):
    """Pair only the locked instrument and hour. Never revise settled entries."""
    book = _book(bars, _dt(now))
    waiting, settled = [], []
    for r in pending:
        t = _dt(r["t"])
        if (r["known"] is not None or r["actual"] is not None or _dt(r["target"]) != t+H
                or not t - LAG == _dt(r["cutoff"]) <= _dt(r["issued"]) < t):
            raise ValueError("not a sealed pending forecast")
        match = book.get((r["asset"], t, r["contract"]))
        if match is None:
            waiting.append(r)
        else:
            settled.append(dict(r, actual=match.y, known=_iso(match.known)))
    return waiting, settled
