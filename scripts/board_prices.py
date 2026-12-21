"""Independent, append-only hourly observations for the two research dashboards.

Clocks are aware. Stored hours are UTC starts, prices are native-currency levels.
The caller persists new rows and throttle together. No local caches or credentials.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, date, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
import http.client
import json
import math
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from news_price_query.market_calendars import MARKETS, calendar_for

UTC = timezone.utc
H = timedelta(hours=1)
DAY = H * 24
GRACE = H / 4
ROOTS = {"Brent": "BZ", "WTI": "CL", "GC=F": "GC"}
MARKET = {a: "NYMEX" for a in ROOTS}
MARKET.update(dict.fromkeys("GLD XOM SHEL EOG PAA DHT STNG VLO MPC SLB CVX COP OXY PSX KMI HAL EQNR TTE BP".split(), "XNYS"))
MARKET.update(dict.fromkeys(("CNQ.TO", "ATD.TO"), "XTSE"))
MARKET.update(dict.fromkeys(("0883.HK", "0386.HK", "0857.HK"), "XHKG"))
MARKET["2222.SR"] = "XSAU"
ASSETS = tuple(MARKET)
CCY = dict(NYMEX="USD", XNYS="USD", XTSE="CAD", XSAU="SAR", XHKG="HKD")
ZONES = {mic: ZoneInfo(MARKETS[mic][0]) for mic in CCY}
NY = ZONES["NYMEX"]
# Carry the original project's pinned sessions2027 extension, including half days.
# Conservative at the end of coverage. Do not infer exchange sessions beyond it.
_HOLIDAYS = {
    "XNYS": "0101 0118 0215 0326 0531 0618 0705 0906 1125 1224",
    "XTSE": "0101 0215 0326 0524 0701 0802 0906 1011 1227 1228",
    "XHKG": "0101 0208 0209 0326 0329 0405 0513 0609 0701 0916 1001 1008 1227",
    "XSAU": "0222 0307 0308 0309 0310 0311 0516 0517 0518 0519 0520 0923",
}
_HOLIDAYS["NYMEX"] = _HOLIDAYS["XNYS"]
_SHORT = {"XNYS": ("1126",), "XTSE": ("1224",), "XHKG": ("0205", "1224", "1231")}


def _utc(t):
    if t.utcoffset() is None:
        raise ValueError("UTC offset required")
    return t.astimezone(UTC)


def _stamp(t):
    return _utc(t).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ceil(t):
    return _stamp(t + timedelta(seconds=bool(t.microsecond)))


def _trade_date(t):
    local = _utc(t).astimezone(NY)
    return local.date() + timedelta(days=int(local.hour >= 18))


def contract(asset, t):
    """Choose one delivery at the origin, preserving the project's dated schedule."""
    t = _utc(t)
    if asset not in MARKET:
        raise ValueError("unsupported asset")
    if asset not in ROOTS:
        return asset
    day = _trade_date(t)
    root = ROOTS[asset]
    if day < date(2026, 12, 18):
        if asset == "Brent" and t < datetime(2026, 11, 1, tzinfo=UTC):
            return "BZF27.NYM"
        return {"Brent": "BZG27.NYM", "WTI": "CLF27.NYM", "GC=F": "GCG27.CMX"}[asset]
    m = day.month - 1 + (3 if root == "BZ" else 2)
    if root == "GC" and (m+1) % 2:
        m += 1
    return f"{root}{'FGHJKMNQUVXZ'[m%12]}{(day.year + m//12)%100:02d}." + ("CMX" if root == "GC" else "NYM")


@lru_cache(maxsize=2048)
def _day(mic, day):
    # Return regular-session spans in local minutes. For NYMEX the CSV close
    # denotes settlement. Electronic hours are checked separately below.
    cal = calendar_for(mic)
    if cal.first <= day <= cal.last:
        d = cal.day(day)
        if not d.is_trading:
            return ()
        def minute(x):
            return x.hour * 60 + x.minute
        if d.break_start and d.break_end:
            return ((minute(d.open), minute(d.break_start)), (minute(d.break_end), minute(d.close)))
        return ((minute(d.open), minute(d.close)),)
    if day.year != 2027:
        return ()
    key = day.strftime("%m%d")
    if key in _HOLIDAYS[mic].split() or day.weekday() in ((4, 5) if mic == "XSAU" else (5, 6)):
        return ()
    short = key in _SHORT.get(mic, ())
    if mic == "XSAU":
        return ((600, 900),)
    if mic == "XHKG":
        return ((570, 720),) if short else ((570, 720), (780, 960))
    return ((570, 780 if short else 960),)


def _session(asset, t):
    t = _utc(t)
    mic = MARKET[asset]
    a = t.astimezone(ZONES[mic])
    if a.second or a.microsecond:
        return None
    if mic == "NYMEX":
        day = _trade_date(t)
        if a.minute == 0 and a.hour != 17 and _day(mic, day):
            return day
        return None
    point = a.hour*60 + a.minute
    segments = _day(mic, a.date())
    if segments and point % 60 == segments[0][0] % 60:
        if any(lo <= point and point + 60 <= hi for lo, hi in segments):
            return a.date()
    return None


def eligible(asset, t):
    """Target starts only. Apply the same warm-up as the archived issuer/gold/oil models."""
    t = _utc(t)
    if asset not in MARKET:
        return False
    day = _session(asset, t)
    if not day:
        return False
    if MARKET[asset] == "XHKG":
        return t.hour in (5, 6) and _session(asset, t.replace(hour=2)) == day
    warm = 3 if asset in ROOTS or asset == "GLD" else 2
    return all(_session(asset, t - i*H) == day for i in range(1, warm+1))


def _expected(asset, now):
    """Latest completed, delay-adjusted, full hourly slot, even over a weekend."""
    minute = 0 if MARKET[asset] in ("NYMEX", "XSAU") else 30
    edge = now - GRACE
    x = edge.replace(minute=minute, second=0, microsecond=0)
    if x > edge:
        x -= H
    while x > now - 10*DAY:
        t = x-H
        d = _session(asset, t)
        if d and (asset not in ROOTS and asset != "GLD" or _session(asset, t-H) == d):
            return t
        x -= H
    return None


def _chart(asset, symbol, raw, received, *, archive_continuous=False):
    """Only complete, time-aligned positive-volume bars. Reject ambiguous clocks."""
    if archive_continuous and not (asset==symbol=="GC=F"):
        raise ValueError("archive mode only supports the old continuous gold study")
    received = _utc(received)
    chart = json.loads(raw)["chart"]
    if chart.get("error"):
        raise ValueError("vendor error")
    item, = chart["result"]
    meta = item["meta"]
    mic = MARKET[asset]
    kind = "FUTURE" if asset in ROOTS else ("ETF" if asset == "GLD" else "EQUITY")
    if ((meta["symbol"], meta["instrumentType"], meta["exchangeTimezoneName"], meta["currency"]) !=
            (symbol, kind, ZONES[mic].key, CCY[mic]) or meta["dataGranularity"] not in ("1h", "60m")):
        raise ValueError("unexpected instrument, currency or interval")
    if asset in ROOTS and meta["exchangeName"] != ("CMX" if archive_continuous else symbol.split(".")[1]):
        raise ValueError("wrong futures venue")
    tick = datetime.fromtimestamp(meta["regularMarketTime"], UTC)
    if tick > received:
        raise ValueError("future tick")
    q, = item["indicators"]["quote"]
    valid = {}
    seen = set()
    for epoch,o,h,lo,c,v in zip(item["timestamp"], *(q[k] for k in ("open","high","low","close","volume")), strict=True):
        t = datetime.fromtimestamp(epoch, UTC)
        end = t + H
        if not received - 10*DAY <= t or end + GRACE > received or not _session(asset, t):
            continue
        if tick < end and (_session(asset, end) or tick < end-GRACE):
            continue
        if t in seen:
            raise ValueError("ambiguous hour")
        seen.add(t)
        if not all(type(x) in (float,int) and math.isfinite(x) and x > 0 for x in (o,h,lo,c,v)):
            continue
        if not lo <= min(o,c) <= max(o,c) <= h or int(v) != v:
            continue
        if asset in ROOTS:
            unit = .1 if asset == "GC=F" else .01
            if any(abs(x/unit - round(x/unit)) > .01 for x in (o,h,lo,c)):
                continue
        valid[t] = o,c,h,lo
    results = []
    for t,(o,c,h,lo) in sorted(valid.items()):
        if not archive_continuous and contract(asset, t) != symbol:
            continue
        if asset in ROOTS or asset == "GLD":
            if t-H not in valid or _session(asset, t-H) != _session(asset, t):
                continue
            o = valid[t-H][1]
        results.append(dict(asset=asset, symbol=symbol, t=_stamp(t), target=_stamp(t+H),
                            start=o, end=c, high=h, low=lo, known=_ceil(received)))
    return results


def _read(symbol):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/" + quote(symbol, safe="") +
           "?range=5d&interval=1h&includePrePost=false")
    req = Request(url, headers={"User-Agent": "Brent-WTI-Research/1.0"})
    with urlopen(req, timeout=7) as res:
        raw = res.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("oversized feed")
    return raw


def _retry(error, now):
    retry = (error.headers or {}).get("Retry-After", "")
    minimum = now + DAY
    try:
        extra = (now + timedelta(seconds=int(retry)) if retry.isdigit()
                 else parsedate_to_datetime(retry))
        return _ceil(max(minimum, extra))
    except (ValueError,TypeError,OverflowError):
        return _ceil(minimum)


def fetch(now, assets, previous, *, throttle=None):
    """Return only appendable new rows, plus one public status per requested asset.

    Persist the optional throttle mapping in the job state to deduplicate attempts
    and propagate vendor backoff across separate runners. All timestamps reflect
    actual retrieval. An older target can never be revised by a later response.
    """
    now = _utc(now)
    throttle = {} if throttle is None else throttle
    by_asset = defaultdict(dict)
    for r in previous:
        by_asset[r["asset"]][r["t"]] = r
    attempts = throttle.setdefault("attempts", {})
    slot = _stamp(now.replace(minute=0, second=0, microsecond=0))
    fresh, status = [], []
    requested = False
    for asset in dict.fromkeys(assets):
        if asset not in MARKET:
            raise ValueError("unknown asset")
        saved = by_asset[asset]
        target = _expected(asset, now)
        before = len(saved)
        state = "waiting"
        if target:
            # One attempt per UTC hour per due target. A delayed prior target
            # must not suppress a new one that becomes due in the same hour.
            # At rollover the last target
            # of the preceding delivery still settles using its original symbol.
            pairs = [(contract(asset, target), target)]
            if asset in ROOTS and saved:
                old = _expected(asset, target-4*DAY)
                if (old and contract(asset,old) != pairs[0][0] and
                        any(r["symbol"] == contract(asset,old) for r in saved.values())):
                    for i in range(1, 120):
                        prior = target - i*H
                        if eligible(asset, prior) and contract(asset, prior) != pairs[0][0]:
                            pairs.append((contract(asset, prior), prior))
                            break
            for symbol, t in pairs:
                if _stamp(t) in saved:
                    continue
                if throttle.get("until", "") > _stamp(now):
                    state = "held"
                    break
                key = attempts.get(symbol, {})
                if key.get("target") == _stamp(t) and (key.get("hour") == slot or key.get("count",0) >= 2):
                    continue
                count = key.get("count", 0) if key.get("target") == _stamp(t) else 0
                attempts[symbol] = {"hour":slot, "target":_stamp(t), "count":count+1}
                if requested:
                    time.sleep(2)
                requested = True
                try:
                    raw = _read(symbol)
                    bars = _chart(asset, symbol, raw, datetime.now(UTC))
                    for r in bars:
                        if r["t"] not in saved and r["t"] <= _stamp(target):
                            saved[r["t"]] = r
                            fresh.append(r)
                except HTTPError as exc:
                    with exc:
                        if exc.code in (403,429):
                            throttle["until"] = _retry(exc, datetime.now(UTC))
                            state = "held"
                            break
                        state = "failed"
                except (ValueError,TypeError,KeyError,IndexError,OverflowError,OSError,http.client.HTTPException):
                    state = "failed"
            if _stamp(target) in saved:
                state = "complete" if all(_stamp(t) in saved for _,t in pairs) else "partial"
        status.append(dict(name=asset, status=state,
                           at=max((r["target"] for r in saved.values()), default=None),
                           received=max((r["known"] for r in saved.values()), default=None),
                           n=len(saved)-before))
    return fresh, status
