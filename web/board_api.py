"""Separate, signed snapshots for the backtest and settled prediction dashboards."""

import base64
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from hashlib import sha256
import json
import math
import re
from threading import Lock
import zlib

from web.monitor_api import (
    MonitorError, MonitorStore, _Snapshot, _count, _fields, _require,
    _timestamp, _unique_object,
)

MAX_UNPACKED = 32 * 1024 * 1024
MAX_BOARD_BYTES = 8 * 1024 * 1024
TABLES = {"predict": ("paper", "quotes"), "backtest": ("hours", "surveys", "stats", "attr", "walk")}
FIELDS = {
    "walk": "asset period t target contract actual price full no_ft n ft start end",
    "hours": ("asset period model t cutoff target session contract actual n ready scored votes changes "
              "late surveys first events rule all dec_all dec_rule delay_all delay_dec_all received_llm "
              "extCal extGap stepCal stepGap extFirstCal extFirstGap extOnly extValue rawNew rawOld "
              "emptyOld emptyNew branch " + " ".join(f"m{i}" for i in range(16)) + " " +
              " ".join(src + suffix for src in ("sina", "bbc", "ft")
                       for suffix in ("OldAge", "OldNet", "NewAge", "NewNet", "N"))),
    "surveys": "event_id channel period unit expected_at actual_at gap expected actual",
    "stats": "asset period model base variant n sessions base_mae mae gain_pct lo95 hi95 changed",
    "attr": "asset period model group factor avg_pct min_pct max_pct",
    "paper": "study version asset t cutoff issued mask arm contract actual known target shared_heads pooled_xgb",
    "quotes": "grid_utc layer role symbol bar_start market_end first_seen lag_bin status source close lag_seconds",
}
COLUMNS = {table: set(fields.split()) for table, fields in FIELDS.items()}
CODES = set(("asset period model t cutoff target session contract event_id channel unit expected_at "
             "actual_at base variant group factor study version issued arm known grid_utc layer role "
             "symbol bar_start market_end first_seen lag_bin status source").split())
MODELS = ("shared_heads", "pooled_xgb")
CODE = re.compile(r"[A-Za-z0-9^][A-Za-z0-9_^.=:-]{0,62}")


def _number(value):
    _require(type(value) in (float, int) and math.isfinite(value))


def _check_row(table, row):
    _require(isinstance(row, dict))
    if table == "hours":
        # Historical variants do not all contain the diagnostic columns.
        _require(row.keys() <= COLUMNS[table])
        _require({"model", "asset", "period", "t", "cutoff", "target", "actual", "events"} <= row.keys())
    else:
        _require(row.keys() == COLUMNS[table])
    for key, value in row.items():
        if key == "events":
            _require(isinstance(value, str) and len(value) <= 320)
        elif key == "mask":
            _require(isinstance(value, str) and (value in ("", "sina,bbc") or CODE.fullmatch(value)))
        elif key in CODES:
            if (key == "contract" and value is None) or (key in ("contract", "first_seen", "source") and value == ""):
                continue
            _require(isinstance(value, str) and CODE.fullmatch(value))
        elif value is not None:
            _number(value)
    if "model" in row:
        _require(row["model"] in MODELS)


def _queries(data, monitor, at):
    _fields(data, *TABLES[monitor])
    for table, block in data.items():
        if table == "paper":
            _fields(block, "rows", "source")
            _fields(block["source"], "snapshot")
            observed = _timestamp(block["source"]["snapshot"])
            _require(observed <= at)
        else:
            _fields(block, "rows")
        _require(isinstance(block["rows"], list))
        for row in block["rows"]:
            _check_row(table, row)

    if monitor == "backtest":
        events = set()
        for row in data["walk"]["rows"]:
            _require(_timestamp(row["t"]) < _timestamp(row["target"]) <= at)
            _number(row["actual"])
        for row in data["surveys"]["rows"]:
            _require(_timestamp(row["expected_at"]) <= _timestamp(row["actual_at"]) <= at)
            events.add(row["event_id"])
    keys = set()
    rows = data["paper" if monitor == "predict" else "hours"]["rows"]
    _require(rows)
    for row in rows:
        cutoff, start, end = (_timestamp(row[k]) for k in ("cutoff", "t", "target"))
        _number(row["actual"])
        _require(cutoff <= start < end <= at)
        if monitor == "predict":
            _require(cutoff <= _timestamp(row["issued"]) < start)
            _require(end == start + timedelta(hours=1) and end <= _timestamp(row["known"]) <= observed)
            for name in MODELS:
                _number(row[name])
            key = row["study"], row["version"], row["arm"], row["asset"], start
        else:
            _require(set(row["events"].split()) <= events)
            key = row["model"], row["asset"], row["period"], start
        _require(key not in keys)
        keys.add(key)
    return rows


def _sources(history, checked):
    _require(isinstance(history["sources"], list))
    for src in history["sources"]:
        _fields(src, "name", "status", "at", "received", "n")
        _require(src["name"] in ("bbc", "sina", "ft", "Brent", "WTI", "GC=F"))
        _require(src["status"] in ("complete", "paused", "waiting", "held", "partial",
                                   "failed", "unknown", "stale"))
        for key in ("at", "received"):
            if src[key] is not None:
                _require(_timestamp(src[key]) <= checked)
        if src["n"] is not None:
            _count(src["n"])


def _history(history, monitor, rows, checked):
    common = ("since", "checked", "sources")
    if monitor == "backtest":
        _fields(history, *common, "runs")
        _require(isinstance(history["runs"], list))
        for run in history["runs"]:
            _fields(run, "at", "status", "reused", "rows", "fixedVersion", "equityVersion")
            _require(_timestamp(run["at"]) <= checked)
            _require(run["status"] in ("complete", "failed", "unfinished") and type(run["reused"]) is bool)
            for version in (run["fixedVersion"], run["equityVersion"]):
                _require(version is None or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", version))
            _require(isinstance(run["rows"], list))
            for metric in run["rows"]:
                _fields(metric, "asset", "period", "model", "n", "price", "no_ft", "with_ft")
                _require(metric["period"] in ("archive", "december") and metric["model"] in MODELS)
                _require(CODE.fullmatch(metric["asset"]))
                _count(metric["n"])
                for key in ("price", "no_ft", "with_ft"):
                    if metric[key] is not None:
                        _number(metric[key])
    else:
        counts = ("pending", "settled", "hours", "sinceSettled")
        _fields(history, *common, *counts, "daily", "versions")
        for key in counts:
            _count(history[key])
        _require(history["settled"] == len(rows))
        _require(isinstance(history["daily"], list) and isinstance(history["versions"], list))
        for daily in history["daily"]:
            _fields(daily, "day", "n", "hours")
            _require(date.fromisoformat(daily["day"]) <= checked.date())
            _count(daily["n"])
            _count(daily["hours"])
        versions = {(r["study"], r["version"], r["arm"]) for r in rows}
        for v in history["versions"]:
            _fields(v, "day", "study", "version", "arm", "n", *MODELS)
            _require(date.fromisoformat(v["day"]) <= checked.date())
            _require((v["study"], v["version"], v["arm"]) in versions)
            _count(v["n"])
            for name in MODELS:
                _number(v[name])
    _require(_timestamp(history["since"]) <= _timestamp(history["checked"]) <= checked)
    _sources(history, checked)


@dataclass(frozen=True)
class _BoardSnapshot(_Snapshot):
    meta: bytes = b""


def parse_board(body, monitor):
    """Bound decompression and validate fields even when the sender is trusted."""
    try:
        _require(0 < len(body) <= MAX_BOARD_BYTES)
        wire = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        _fields(wire, "schema", "monitor", "asOf", "at", "sha256", "payload")
        _require(type(wire["schema"]) is int and wire["schema"] == 1 and wire["monitor"] == monitor)
        checked, at = _timestamp(wire["asOf"]), _timestamp(wire["at"])
        _require(at <= checked)
        packed = base64.b64decode(wire.pop("payload"), validate=True)
        decoder = zlib.decompressobj(zlib.MAX_WBITS | 16)
        raw = decoder.decompress(packed, MAX_UNPACKED + 1)
        _require(len(raw) <= MAX_UNPACKED and decoder.eof and not decoder.unused_data)
        _require(sha256(raw).hexdigest() == wire["sha256"])
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        _fields(data, "at", "queries", "history")
        _require(data["at"] == wire["at"])
        rows = _queries(data["queries"], monitor, at)
        _history(data["history"], monitor, rows, checked)
        # Paired exports are cumulative. A rolling historical test may change its cohort.
        coverage = (len(rows),) if monitor == "predict" else ()
        return _BoardSnapshot(body, wire["asOf"], checked, at, coverage, json.dumps(wire).encode())
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError, zlib.error):
        raise MonitorError(400, "Invalid board snapshot") from None


class BoardStore(MonitorStore):
    """Use MonitorStore's signed publish and ordering policy. Pages owns the fallback."""

    def __init__(self, monitor):
        self._lock = Lock()
        self._parser = partial(parse_board, monitor=monitor)
        self._latest = None

    def metadata(self):
        with self._lock:
            return self._latest.meta if self._latest else None
