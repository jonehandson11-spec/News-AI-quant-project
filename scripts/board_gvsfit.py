"""Original GVS 04 m0/m15 experiment, including the dated-contract OOS folds.

The masked price panel contains inputs and outcomes, never model predictions.
Rebuild all historical news features from the pinned anonymous review ledger,
checking membership and reference digests before using the fitted estimators.
December and subsequent forward work keep the original October training cut.
The gold live arm extends the original metal experiment, separate from oil.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from statistics import stdev
import gzip
import json
import math

from scripts import board_gvs04 as gvs, board_models as model, board_prices as prices
from scripts.board_models import _dt, _iso, H, LAG, NY, MODELS, PEER

import numpy as np
from xgboost import XGBRegressor

SEED = Path(__file__).with_name("board_gvsfit_seed.json.gz")
SEED_SHA = "67835b42569ea4fcf9e6f4d7b976a5456c46ffc55d2cb252bbe25e92de956bd1"
VERSION = "gvs-04-clock-and-evidence-1"
STUDY = "gvs04"
ASSETS = ("Brent", "WTI", "GC=F", "GLD")
# Market, per-source block, prior surprises. Ordered like gvs04_layers.m15.
LAYOUT = {"oil": (7, 25, 3), "metal": (6, 19, 11)}
TRAIN_END = "2026-10-30T21:00:00Z"


def _hash_matrix(a):
    x = np.array(a, dtype="<f8", copy=True)
    x[np.isnan(x)] = np.nan
    return sha256(x.tobytes(order="C")).hexdigest()


def _columns(kind, mask):
    """The original live model omits unavailable feeds from train AND test."""
    p, width, n_surprises = LAYOUT[kind]
    cols = list(range(p))
    selected = set(mask.split(","))
    for j, source in enumerate(gvs.SOURCES):
        if source in selected:
            cols.extend(range(p + width*j, p + width*(j+1)))
    # All prior/actual observations in the pinned m15 panel came from Sina.
    if "sina" in selected:
        cols.extend(range(p + width*3, p + width*3 + n_surprises))
    return cols


def _fit(x, y, labels, test, targets):
    """Same shared 48/144 ridge and 32-tree estimator as hourly_fusion/estimators."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    test = np.asarray(test, dtype=float)
    names = sorted(set(labels))
    if (not names or not set(targets) <= set(names) or not np.isfinite(y).all()
            or np.isinf(x).any() or np.isinf(test).any()):
        raise ValueError("Invalid GVS training panel")
    ids = np.searchsorted(names, labels)
    dst = np.searchsorted(names, targets)
    w = len(ids) / (len(names) * np.bincount(ids)[ids])
    ridge = model._ridge(x, y, ids, w, test, dst, len(names))
    dummies = np.arange(1, len(names))
    x = np.column_stack((x, ids[:, None] == dummies))
    test = np.column_stack((test, dst[:, None] == dummies))
    ok = np.isfinite(x)
    keep = ((np.max(x, 0, where=ok, initial=-np.inf) > np.min(x, 0, where=ok, initial=np.inf))
            | (ok.any(0) & ~ok.all(0)))
    if keep.any():
        trees = XGBRegressor(objective="reg:squarederror", n_estimators=32, max_depth=2,
                            learning_rate=.06, min_child_weight=8., reg_lambda=10.,
                            random_state=42, tree_method="hist", n_jobs=1)
        tree = trees.fit(x[:, keep], y, sample_weight=w).predict(test[:, keep]).astype(float)
    else:
        tree = np.full(len(test), np.average(y, weights=w))
    if not (np.isfinite(tree).all() and np.isfinite(ridge).all()):
        raise ValueError("Nonfinite GVS prediction")
    return np.column_stack((ridge, tree))


@lru_cache(maxsize=1)
def _load():
    raw = SEED.read_bytes()
    if sha256(raw).hexdigest() != SEED_SHA:
        raise ValueError("Pinned price panel changed")
    p = json.loads(gzip.decompress(raw))
    if (p["version"] != VERSION or gvs.VERSION != VERSION
            or tuple(p["sources"]) != tuple(gvs.SOURCES)):
        raise ValueError("GVS definition drift")
    return p, gvs.index(gvs.load_seed())


@lru_cache(maxsize=2)
def _panel(kind):
    data, ix = _load()
    part = data["families"][kind]
    rows = []
    features = []
    for record in part["rows"]:
        row = dict(zip(data["columns"], record, strict=True))
        t = _dt(row["t"])
        if prices.contract(row["asset"], t) != row["contract"]:
            raise ValueError("Fixed contract changed")
        row.update(cutoff=_iso(t-LAG), target=_iso(t+H))
        f = gvs.features(ix, row["asset"], t-LAG, live=False, mask="sina,bbc,ft")
        if f["n"] != row["n"] or f["ft"] != row["ft"] or f["reviewed"] != row["n"]:
            raise ValueError("Frozen review membership changed")
        features.append(row["px"] + list(f["prior"]))
        rows.append(row)
    x = np.asarray(features, dtype=float)
    if _hash_matrix(x) != part["matrix_sha"]:
        raise ValueError("Reconstructed GVS m15 matrix differs from the original " + kind)
    archive = [i for i, r in enumerate(rows) if r["phase"] != "later"]
    if max(rows[i]["target"] for i in archive) != TRAIN_END:
        raise ValueError("Frozen training boundary changed")
    return rows, x, archive


def _train(rows, archive, targets):
    first = min(r["cutoff"] for r in targets)
    eligible = [i for i in archive if rows[i]["target"] < first]
    if not eligible or not all(rows[i]["phase"] != "later" for i in eligible):
        raise ValueError("Overlapping or empty training fold")
    return eligible


def _predict_columns(kind, panel, train, test, features, mask):
    rows, x, _ = panel
    cols = _columns(kind, mask)
    return _fit(x[train][:, cols], [rows[i]["actual"] for i in train],
                [rows[i]["asset"] for i in train], np.asarray(features, float)[:, cols],
                [r["asset"] for r in test])


def _walk(row, arms):
    out = {k: row[k] for k in ("asset", "phase", "t", "target", "cutoff", "session",
                               "contract", "actual", "n", "ft", "start", "end")}
    out["period"] = "cloud"
    for arm, v in arms.items():
        out[arm] = float(v[1])
        out["ridge_"+arm] = float(v[0])
    return out


def _fixed(kind):
    panel = _panel(kind)
    rows, x, archive = panel
    folds = defaultdict(list)
    for i, r in enumerate(rows):
        if r["phase"] != "warmup":
            folds["later" if r["phase"] == "later" else r["session"]].append(i)
    output = {}
    controls = []
    for _, indices in sorted(folds.items()):
        test = [rows[i] for i in indices]
        train = _train(rows, archive, test)
        pred = {key: _predict_columns(kind, panel, train, test, x[indices], mask)
                for key, mask in (("price", "price"), ("full", "sina,bbc,ft"), ("no_ft", "sina,bbc"))}
        for j, i in enumerate(indices):
            output[i] = _walk(rows[i], {k: p[j] for k, p in pred.items()})
    result = [output[i] for i in sorted(output)]
    for r in result:
        controls.append([round(r[k], 8) for k in ("ridge_price", "ridge_full", "price", "full")])
    part = _load()[0]["families"][kind]
    if _hash_matrix(controls) != part["check_sha"]:
        raise ValueError("Fixed GVS m0/m15 reference differs for " + kind)
    return result

def _quotes(bars, asof):
    # Reuse the same contract, UTC receipt and duplicate checks as settlement.
    book = model._book(bars, asof)
    ranges = {}
    for r in bars:
        key = (r["asset"], _dt(r["t"]), r["symbol"])
        b = book.get(key)
        if b is None or b.known != _dt(r["known"]):
            continue
        hi, lo = r.get("high"), r.get("low")
        valid = (all(type(v) in (float, int) and math.isfinite(v) for v in (hi, lo))
                 and hi >= b.end >= lo > 0)
        if valid:
            spread = 100 * (hi-lo) / b.start
            if ranges.setdefault(key, spread) != spread:
                raise ValueError("Ambiguous hourly range")
    return book, ranges


def _market(asset, t, quotes):
    """The observation ending at t-1h spans t-2h to t-1h. Never use t itself."""
    book, ranges = quotes
    if not prices.eligible(asset, t):
        return None
    symbol = prices.contract(asset, t)
    day = prices._session(asset, t)
    start = t - 2*H
    lag = []
    for j in range(6):
        at = start - j*H
        bar = book.get((asset, at, symbol))
        if (not bar or prices._session(asset, at) != day
                or (lag and lag[-1].start != bar.end)):
            break
        lag.append(bar)
    if not lag:
        return None
    angle = 2*math.pi*(t-H).astimezone(NY).hour/24
    x = [lag[0].y, ranges.get((asset, start, symbol), np.nan),
         100 * (lag[0].end / lag[2].start - 1) if len(lag) >= 3 else np.nan,
         stdev(b.y for b in lag) if len(lag) == 6 else np.nan]
    if asset in PEER:
        peer = PEER[asset]
        other = book.get((peer, start, prices.contract(peer, t)))
        if not other:
            return None
        x.append(other.y)
    return x + [math.sin(angle), math.cos(angle)]


def _complete(f):
    return f["n"] > 0 and f["reviewed"] == f["n"] and f["complete"]


def _extension(kind, quotes, ix, counts):
    """Additional publication-clock simulation. Do not mix in unreviewed windows."""
    panel = _panel(kind)
    rows, _, archive = panel
    assets = ASSETS[:2] if kind == "oil" else ASSETS[2:]
    end = {a: max(r["t"] for r in rows if r["asset"] == a) for a in assets}
    test, x = [], []
    for (a, t, symbol), b in sorted(quotes[0].items()):
        if (a not in assets or _iso(t) <= end[a] or not prices.eligible(a, t)
                or symbol != prices.contract(a, t)):
            continue
        counts["candidate"] += 1
        px = _market(a, t, quotes)
        if px is None:
            counts["incomplete"] += 1
            continue
        f = gvs.features(ix, a, t-LAG, live=False, mask="sina,bbc")
        if not _complete(f):
            counts["unscored" if f["n"] else "noMatches"] += 1
            continue
        x.append(px + list(f["prior"]))
        test.append(dict(asset=a, t=_iso(t), cutoff=_iso(t-LAG), target=_iso(t+H), contract=symbol,
                         phase="extension", session=str(prices._session(a, t)), n=f["n"], ft=0,
                         actual=b.y, start=b.start, end=b.end))
    if not test:
        return []
    p = _predict_columns(kind, panel, archive, test, x, "price")
    n = _predict_columns(kind, panel, archive, test, x, "sina,bbc")
    return [_walk(row, dict(price=u, full=v, no_ft=v)) for row, u, v in zip(test, p, n, strict=True)]


def _metrics(walk, separate=False):
    groups = defaultdict(list)
    for r in walk:
        groups[r["asset"], r["phase"] if separate else ""].append(r)
    result = []
    for (asset, phase), rows in sorted(groups.items()):
        for model_name, prefix in zip(MODELS, ("ridge_", ""), strict=True):
            def mae(key):
                return math.fsum(abs(r[prefix + key] - r["actual"]) for r in rows) / len(rows)
            out = dict(asset=asset, model=model_name, period="cloud", n=len(rows),
                       price=mae("price"), no_ft=mae("no_ft"), with_ft=mae("full"))
            if separate:
                out.update(phase=phase, sessions=len({r["session"] for r in rows}))
            result.append(out)
    return result


def replay(bars, news, now):
    """Original expanding archive and December holdout plus optional later paired observations."""
    asof = _dt(now)
    quotes = _quotes(bars, asof)
    ix = gvs.index(news)
    counts = Counter(candidate=0, incomplete=0, unscored=0, noMatches=0)
    walk = []
    for kind in LAYOUT:
        fixed = _fixed(kind)
        if max(_dt(r["target"]) for r in fixed) > asof:
            raise ValueError("GVS historical outcomes not yet available")
        counts["fixed"] += len(fixed)
        walk.extend(fixed)
        extend = _extension(kind, quotes, ix, counts)
        counts["extension"] += len(extend)
        walk.extend(extend)
    walk.sort(key=lambda r: (r["t"], r["asset"]))
    if counts["fixed"] != 2303 or len({(r["asset"], r["t"]) for r in walk}) != len(walk):
        raise ValueError("Missing or repeated GVS hours")
    return dict(walk=walk, summary=_metrics(walk), coverage=dict(
        counts, byPhase=_metrics(walk, True), trainEnd=TRAIN_END, clock="publication",
        originalModel=VERSION, fixedChecks=4*counts["fixed"], fixedDigits=8))


def predict(bars, news, now, t, assets, mask="sina,bbc"):
    """Strict economics4/prior and price control. Forward uses receipt AND score clocks."""
    t, now = _dt(t), _dt(now)
    cut = t - LAG
    if not cut <= now < t or _iso(cut) <= TRAIN_END:
        return []
    mask = ",".join(s for s in ("sina", "bbc") if s in mask.split(",")) or "price"
    quotes = _quotes(bars, cut)
    ix = gvs.index(news)
    groups = defaultdict(list)
    for a in sorted(set(assets).intersection(ASSETS)):
        px = _market(a, t, quotes)
        if px is None:
            continue
        kind = "oil" if a in PEER else "metal"
        groups[kind, "price"].append((a, px))
        if mask == "price":
            continue
        f = gvs.features(ix, a, cut, live=True, mask=mask)
        if _complete(f):
            groups[kind, "news"].append((a, px + list(f["prior"])))
    output = []
    for (kind, arm), inputs in sorted(groups.items()):
        panel = _panel(kind)
        test = [dict(asset=a) for a, _ in inputs]
        values = _predict_columns(kind, panel, panel[2], test, [x for a, x in inputs],
                                  "price" if arm == "price" else mask)
        for (a, _), v in zip(inputs, values, strict=True):
            output.append(dict(study=STUDY, version=VERSION, asset=a, arm=arm, mask=mask,
                               contract=prices.contract(a, t), t=_iso(t), cutoff=_iso(cut),
                               issued=_iso(now), target=_iso(t+H), known=None, actual=None,
                               shared_heads=round(float(v[0]), 8), pooled_xgb=round(float(v[1]), 8)))
    return output


def settle(pending, bars, now):
    for r in pending:
        if (r["study"] != STUDY or r["version"] != VERSION or r["asset"] not in ASSETS
                or r["contract"] != prices.contract(r["asset"], _dt(r["t"]))):
            raise ValueError("Different GVS series or delivery")
    return model.settle(pending, bars, now)
