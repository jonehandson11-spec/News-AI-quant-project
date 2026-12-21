"""Once-only settlement of the signed pre-cutover archive, separate from new forecasts."""
from datetime import datetime, timezone, timedelta
from urllib.request import urlopen
from urllib.error import HTTPError
import json

from scripts import board_prices as prices
from web.board_carry import TIMES, SYMBOLS, pair

def collect(state, now):
    old=state.setdefault("transition",dict(bars=[],rows=[]))
    if len(old["rows"])==8 or now < datetime(2026,12,21,13,15,tzinfo=timezone.utc):
        return
    if now >= datetime(2027,1,21,tzinfo=timezone.utc):
        return
    bars=old["bars"]
    previous=len(bars)
    seen={(r["symbol"],r["t"]) for r in bars}
    for r in state["bars"]:
        if r["t"] in TIMES and r["symbol"] in SYMBOLS and (r["symbol"],r["t"]) not in seen:
            bars.append(r)
            seen.add((r["symbol"],r["t"]))
    due={t for t in TIMES if ("GC=F",t) not in seen and prices._utc(now)>=
         datetime.fromisoformat(t.replace("Z","+00:00"))+timedelta(minutes=75)}
    throttle=state["attempts"]
    if (due and prices._stamp(now)>=throttle.get("until","") and
        prices._stamp(now)>=throttle.get("legacy_after","") and now<datetime(2026,12,25,tzinfo=timezone.utc)):
        throttle["legacy_after"]=prices._stamp(now+timedelta(minutes=55))
        try:
            raw=prices._read("GC=F")
            for r in prices._chart("GC=F","GC=F",raw,datetime.now(timezone.utc),archive_continuous=True):
                if r["t"] in due:
                    bars.append(r)
        except HTTPError as exc:
            with exc:
                if exc.code in (403,429):
                    throttle["until"]=prices._retry(exc,now)
        except (OSError,ValueError,TypeError,KeyError):
            pass
    # The service only sees the previous public checkpoint, never inputs sent by the caller.
    if previous<=len(old["rows"]):
        return
    try:
        with urlopen("https://news-price-query-en.onrender.com/api/board-carry",timeout=30) as reply:
            rows=json.loads(reply.read(32768))["rows"]
        if not isinstance(rows,list) or len(rows)>8:
            return
        keys={(r["t"],r["contract"]) for r in old["rows"]}
        for r in rows:
            if (r["t"],r["contract"]) in keys:
                continue
            if (set(r)!=set("study version t target issued cutoff known asset contract mask arm actual shared_heads pooled_xgb".split())
                    or r["t"] not in TIMES or r["study"] not in ("monthly_price_only","event_gold")
                    or not r["cutoff"]<=r["issued"]<r["t"] or r["asset"]!=SYMBOLS[r["contract"] or "GC=F"]):
                raise ValueError("unexpected transition")
            original={k:v for k,v in r.items() if k not in ("actual","known")}
            if pair([original],bars,prices._stamp(now)) != [r]:
                raise ValueError("mismatched close")
            old["rows"].append(r)
            keys.add((r["t"],r["contract"]))
    except (OSError,ValueError,TypeError,KeyError):
        print("Awaiting archive receipts",flush=True)
