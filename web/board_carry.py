"""One-time handover of eight sealed records from the retired desktop study.

The private environment contains only the original signed numeric rows. This
read-only handler never takes a price, timestamp, symbol or URL from a caller.
It reveals each record only after the independent cloud close is public.
"""
import base64
from datetime import datetime, timedelta, timezone
import json
import math
import os
import threading
import time
from urllib.request import urlopen

from web.monitor_api import _verify

UTC=timezone.utc
TIMES=("2026-12-21T12:00:00Z","2026-12-21T13:00:00Z")
SYMBOLS={"BZH27.NYM":"Brent","CLG27.NYM":"WTI","GCG27.CMX":"GC=F","GC=F":"GC=F"}
ENV="BOARD_CARRY_20261221"
BASE="https://raw.githubusercontent.com/jonehandson11-spec/News-AI-quant-project/refs/heads/codex/board-data/"
_lock=threading.Lock()
_checked=0
_cache=[]

def validated(env):
    sig,packed=env.split(".",1)
    raw=base64.b64decode(packed,validate=True)
    _verify(raw,sig)
    items=json.loads(raw)
    if len(items)!=8:
        raise ValueError("invalid batch")
    seen=set()
    for r in items:
        s=r["contract"] or "GC=F"
        if not (set(r)==set("asset contract study version t issued target cutoff mask arm pooled_xgb shared_heads".split())
                and r["asset"]==SYMBOLS[s] and r["t"] in TIMES and r["mask"]==r["arm"]=="price"
                and r["study"]==("event_gold" if s=="GC=F" else "monthly_price_only")
                and r["cutoff"]<=r["issued"]<r["t"]<r["target"]
                and datetime.fromisoformat(r["target"].replace("Z","+00:00"))-
                    datetime.fromisoformat(r["t"].replace("Z","+00:00"))==timedelta(hours=1)
                and all(math.isfinite(r[k]) for k in ("shared_heads","pooled_xgb"))):
            raise ValueError("invalid window")
        seen.add((s,r["t"]))
    if len(seen)!=8:
        raise ValueError("duplicate issue")
    return items

def pair(items,bars,now):
    rows=[]
    for r in items:
        matches=[b for b in bars if b["asset"]==r["asset"] and b["t"]==r["t"] and
                 b["symbol"]==(r["contract"] or "GC=F") and b["target"]==r["target"]]
        if len(matches)!=1:
            continue
        b=matches[0]
        if not (r["target"]<=b["known"]<=now and
                all(type(b[k]) in (int,float) and math.isfinite(b[k]) and b[k]>0 for k in ("start","end"))):
            continue
        rows.append(dict(r,known=b["known"],actual=100*(b["end"]/b["start"]-1)))
    return rows

def release():
    global _checked,_cache
    clock=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if ENV not in os.environ or not "2026-12-21T13:15:00Z"<=clock<"2027-01-21T00:00:00Z":
        return []
    with _lock:
        if _checked and time.monotonic() - _checked < 120:
            return _cache
        _checked=time.monotonic()
        items=validated(os.environ[ENV])
        with urlopen(BASE+"transition.json",timeout=8) as r:
            data=json.loads(r.read(32768))
        _cache=pair(items,data["bars"],clock)
        return _cache
