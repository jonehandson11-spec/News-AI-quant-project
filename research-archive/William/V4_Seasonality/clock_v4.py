"""Use V4's fixed Sep-Oct clock profile. All forecasts are unsigned, in percentage points."""

from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import csv
import math


def read_profile(path):
    out = {}
    with Path(path).open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            key = (row["asset"], int(row["ny"]))
            if key in out:
                raise ValueError("Duplicate hour")
            out[key] = {m: float(row[m]) for m in ("NY4", "Shift4", "Local3", "NY2")}
            if not all(math.isfinite(x) and x >= 0 for x in out[key].values()):
                raise ValueError("Invalid forecast")
    return out


def at_hour(table, asset, contract, start):
    """The caller supplies a valid contract and a tradable start time with UTC offset."""
    if not isinstance(contract, str) or not contract.strip():
        raise ValueError("Expected a contract identifier")
    t = datetime.fromisoformat(start)
    if t.utcoffset() is None:
        raise ValueError("Include Z or an explicit offset")
    t = t.astimezone(timezone.utc)
    if t.minute or t.second or t.microsecond:
        raise ValueError("Expected a whole hour")
    local = t.astimezone(ZoneInfo("America/New_York"))
    key = (asset, local.hour)
    if key not in table:
        raise ValueError("Oil or NY trading hour not covered by the training sample")
    return dict(
        asset=asset,
        contract=contract,
        t=t.isoformat(),
        ny=local.hour,
        cutoff=(t - timedelta(minutes=15)).isoformat(),
        target=(t + timedelta(hours=1)).isoformat(),
        **table[key],
    )


def attach_outcome(forecast, start_price, end_price, contract):
    """Attach an observed same-contract return to an existing forecast."""
    if contract != forecast["contract"]:
        raise ValueError("Contract mismatch")
    if not all(math.isfinite(p) and p > 0 for p in (start_price, end_price)):
        raise ValueError("Both prices must be finite and positive")
    r = 100 * (end_price / start_price - 1)
    errors = {"error_" + m: abs(forecast[m] - abs(r)) for m in ("NY4", "Shift4", "Local3", "NY2")}
    return {**forecast, "actual": r, "amp": abs(r), **errors}
