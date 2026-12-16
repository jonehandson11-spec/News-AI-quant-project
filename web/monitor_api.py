"""Verify the public oil-model monitor feed, keeping only the latest signed update."""

import base64
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import re
from threading import Lock


PUBLIC_KEY = "w21VM85Cwpq4VlnH4YtbO/09Li+C+h7dEEpKVSRtJ0k="
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_AGE = timedelta(minutes=15)
CLOCK_SKEW = timedelta(minutes=2)
MODELS = ("shared", "xgb")
UTC_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                      r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)")


class MonitorError(Exception):
    """Only these fixed messages may be exposed to a publisher."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _verify(body, signature):
    # Keep read-only local/CI servers usable without the deployment dependencies.
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        raise MonitorError(503, "Updates unavailable") from None
    try:
        raw = base64.b64decode(signature, validate=True)
        if len(raw) != 64 or base64.b64encode(raw).decode("ascii") != signature:
            raise ValueError
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBLIC_KEY, validate=True))
        key.verify(raw, body)
    except (ValueError, InvalidSignature):
        raise MonitorError(401, "Invalid signature") from None


def _require(condition):
    if not condition:
        raise ValueError("Invalid snapshot")


def _unique_object(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _fields(obj, *keys):
    _require(isinstance(obj, dict) and obj.keys() == set(keys))


def _timestamp(value):
    _require(isinstance(value, str) and UTC_TIME.fullmatch(value))
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _count(value):
    _require(type(value) is int and 0 <= value <= 10_000_000)


def _metric(value):
    # The bounded comparison also excludes NaN and infinities.
    _require(type(value) in (int, float) and -1000 <= value <= 1000)


def _pair(values):
    _require(isinstance(values, list) and len(values) == 2)
    for value in values:
        _metric(value)


def _training(data):
    _fields(data, "mae", "n", "bins")
    _pair(data["mae"])
    _count(data["n"])
    _require(min(data["mae"]) >= 0 and data["n"] > 0)
    _require(isinstance(data["bins"], list) and len(data["bins"]) <= 2 * data["n"])
    market = news = 0
    seen = set()
    for cell in data["bins"]:
        _require(isinstance(cell, list) and len(cell) == 4)
        x, y, a, b = cell
        _metric(x)
        _metric(y)
        _count(a)
        _count(b)
        _require(a + b > 0 and (x, y) not in seen)
        seen.add((x, y))
        market += a
        news += b
    _require(market == news == data["n"])


def _asset(data):
    _fields(data, "hours", "training")
    _fields(data["training"], *MODELS)
    for model in MODELS:
        _training(data["training"][model])
    _require(isinstance(data["hours"], list) and data["hours"])
    times = []
    for hour in data["hours"]:
        _fields(hour, "t", "y", *MODELS)
        start = _timestamp(hour["t"])
        _require(not (start.minute or start.second or start.microsecond))
        _require(not times or start > times[-1])
        times.append(start)
        _metric(hour["y"])
        for model in MODELS:
            _pair(hour[model])
    return times


@dataclass(frozen=True)
class _Snapshot:
    body: bytes
    as_of: str
    checked: datetime
    fitted: datetime
    coverage: tuple = ()


def _parse(body):
    try:
        _require(0 < len(body) <= MAX_BODY_BYTES)
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        _fields(data, "schema", "asOf", "pending", "excluded", "fitAt", "assets")
        _require(type(data["schema"]) is int and data["schema"] == 1)
        _count(data["pending"])
        _count(data["excluded"])
        checked = _timestamp(data["asOf"])
        fitted = _timestamp(data["fitAt"])
        _fields(data["assets"], "Brent", "WTI")
        times = _asset(data["assets"]["Brent"])
        _require(times == _asset(data["assets"]["WTI"]))
        # t identifies the start of the target hour. No pending forecast is public.
        _require(times[-1] == fitted and checked - fitted >= timedelta(hours=1))
        return _Snapshot(body, data["asOf"], checked, fitted)
    except (ValueError, RecursionError):
        raise MonitorError(400, "Invalid snapshot") from None


GOLD = ("GC=F", "GLD")
STOCKS = ("XOM SHEL EOG PAA DHT STNG VLO MPC SLB CVX COP OXY PSX KMI HAL EQNR TTE BP "
          "CNQ.TO ATD.TO 0883.HK 0386.HK 0857.HK 2222.SR").split()


def _replay_vector(values, width, error=False):
    _require(isinstance(values, list) and len(values) == width)
    for v in values:
        _metric(v)
        _require(v >= 0 if error else round(v, 4) == v)


def _replay_asset(row, daily, checked):
    _fields(row, "through", "training", "n", "mae", "hours")
    width = 2 if daily else 3
    _count(row["n"])
    _replay_vector(row["mae"], width, True)
    sample = row["training"]
    _fields(sample, "at", "n", "mae")
    _replay_vector(sample["mae"], width, True)
    _count(sample["n"])
    _require(sample["n"] > 0)
    recent = row["hours"]
    _require(isinstance(recent, list) and len(recent) == min(row["n"], 48) > 0)
    last = None
    for item in recent:
        _fields(item, "t", "y", "p")
        t = _timestamp(item["t"])
        _require((last is None or t > last) and t < checked)
        _metric(item["y"])
        _require(round(item["y"], 4) == item["y"])
        _replay_vector(item["p"], width)
        last = t
    if daily:
        _require(isinstance(row["through"], str) and len(row["through"]) == 10)
        end = date.fromisoformat(row["through"])
        _require(_timestamp(sample["at"]) <= last and last.date() < end <= checked.date())
        return end
    _require(isinstance(sample["at"], str) and re.fullmatch(r"[0-9]{4}-(0[1-9]|1[012])", sample["at"]))
    end = _timestamp(row["through"])
    _require(last + timedelta(hours=1) == end <= checked and sample["at"] == last.strftime("%Y-%m"))
    return end


def parse_replay(body):
    """Keep replay updates independent of the forward ledger and its availability."""
    try:
        _require(0 < len(body) <= MAX_BODY_BYTES)
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        _fields(data, "schema", "asOf", "assets")
        _require(type(data["schema"]) is int and data["schema"] == 2)
        checked = _timestamp(data["asOf"])
        symbols = (*STOCKS, *GOLD)
        _fields(data["assets"], *symbols)
        coverage = tuple(_replay_asset(data["assets"][k], k in GOLD, checked) for k in symbols)
        return _Snapshot(body, data["asOf"], checked, checked, coverage)
    except (ValueError, RecursionError, OverflowError):
        raise MonitorError(400, "Invalid replay") from None


def parse_news(body):
    """Only paired, settled errors and aggregate counts can leave the forward ledger."""
    try:
        _require(0 < len(body) <= MAX_BODY_BYTES)
        obj = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        _fields(obj, "schema", "asOf", "observed", "assets")
        _require(type(obj["schema"]) is int and obj["schema"] == 3)
        checked, observed = _timestamp(obj["asOf"]), _timestamp(obj["observed"])
        _require(observed <= checked)
        coverage = []
        symbols = (*STOCKS, *GOLD)
        _fields(obj["assets"], *symbols)
        for symbol in symbols:
            row = obj["assets"][symbol]
            _fields(row, "pending", "n", "withNews", "mae", "nwMae", "active", "matchedPending",
                    "last", "next", "status")
            for key in ("pending", "n", "withNews", "active", "matchedPending"):
                _count(row[key])
            _require(row["active"] <= row["withNews"] <= row["n"])
            _require(row["matchedPending"] <= row["pending"])
            _require(row["status"] in ("sealed", "waiting", "stale", "closed", "error", "scored"))
            for count, pair in (("n", "mae"), ("withNews", "nwMae")):
                if row[count]:
                    _pair(row[pair])
                    _require(min(row[pair]) >= 0)
                else:
                    _require(row[pair] is None)
            if row["n"]:
                _require(_timestamp(row["last"]) + timedelta(hours=1) <= observed)
            else:
                _require(row["last"] is None)
            if row["pending"]:
                _require(_timestamp(row["next"]) <= observed + timedelta(days=30))
            else:
                _require(row["next"] is None)
            coverage.extend([row["n"], row["withNews"], row["active"]])
        return _Snapshot(body, obj["asOf"], checked, observed, tuple(coverage))
    except (ValueError, RecursionError, OverflowError):
        raise MonitorError(400, "Invalid news summary") from None


class MonitorStore:
    """Per-server state. A checked-in public snapshot is the restart fallback."""

    def __init__(self, path, parser=_parse):
        self._lock = Lock()
        self._parser = parser
        try:
            with path.open("rb") as source:
                self._latest = parser(source.read(MAX_BODY_BYTES + 1))
        except (OSError, MonitorError):
            self._latest = None

    def read(self):
        with self._lock:
            return self._latest.body if self._latest else None

    def publish(self, body, signature):
        _verify(body, signature)
        snapshot = self._parser(body)
        now = datetime.now(timezone.utc)
        if not now - MAX_AGE <= snapshot.checked <= now + CLOCK_SKEW:
            raise MonitorError(409, "Snapshot outside publication window")
        with self._lock:
            old = self._latest
            if old and (snapshot.checked < old.checked or snapshot.fitted < old.fitted
                        or any(a < b for a, b in zip(snapshot.coverage, old.coverage))
                        or (snapshot.checked == old.checked and snapshot.body != old.body)):
                raise MonitorError(409, "Snapshot out of order")
            self._latest = snapshot
        return snapshot.as_of
