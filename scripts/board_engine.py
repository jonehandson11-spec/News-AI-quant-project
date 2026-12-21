"""Cloud replay and forecast commitments. The public state never contains unsettled values."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import math
import os
import gzip
import json
from functools import lru_cache

from scripts import board_models as model, board_news as text, board_prices as prices
from scripts.board_cycle import encode, stamp, now

UTC = timezone.utc
HOUR = timedelta(hours=1)
STEP = timedelta(minutes=30)
LAG = timedelta(minutes=15)

def digest(x):
    return sha256(encode(x)).hexdigest()

def load_features(state, relay):
    # Input prefixes are immutable, so the exact issue-time arrays can be
    # reconstructed without carrying any pending forecast in public storage.
    seed = text.load_seed()
    extra = state.setdefault("news",[])
    ids = {x["key"] for x in seed}
    for r in extra:
        text.validate(r)
        if r["key"] in ids:
            raise ValueError("duplicate news")
        ids.add(r["key"])
    for r in sorted(relay.get("board_features",[]),key=lambda q:(q["received"],q["key"])):
        text.validate(r)
        if r["key"] not in ids:
            extra.append(r)
            ids.add(r["key"])
    return seed + extra

def sources(relay, features, asof):
    rows=[]
    for src in ("sina","bbc"):
        f=relay.get("feeds",{}).get(src,{})
        at=f.get("at") or relay.get("at")
        status=f.get("status")
        if f.get("hold") or status=="backoff":
            status="held"
        elif not at or relay.get("board_status")!="complete":
            status="unknown"
        elif at < stamp(asof-HOUR):
            status="stale"
        elif status not in ("complete","partial","failed"):
            status="unknown"
        received=max((r["received"] for r in features if r["source"]==src and not r["history"]),default=None)
        rows.append(dict(name=src,status=status,n=f.get("rows"),at=at,received=received))
    return rows+[dict(name="ft",status="paused",n=None,at=None,received=None)]

@lru_cache(maxsize=1)
def price_seed():
    rows = json.loads(gzip.decompress(model.SEED.read_bytes()))["queries"]["walk"]["rows"]
    return digest([[r[k] for k in ("asset","contract","period","t","target","start","end","actual")] for r in rows])

def input_id(bars,news):
    return digest([bars,news,price_seed(),model.VERSION,text.VERSION])

def seal(state, news, feeds, at, checks=None, *, learner=None, identify=None, universe=None):
    """One deterministic issue per UTC start, never backdate a missed slot."""
    t=at.replace(second=0,microsecond=0,minute=0)+(STEP if at.minute<30 else HOUR)
    cut=t-LAG
    key=stamp(t)
    seals=state["seals"]
    if at<cut or key in seals or any(r["t"]==key for r in state["settled"]):
        return "outside_window"
    provider=learner or model
    assets=[a for a in (universe or prices.ASSETS) if prices.eligible(a,t)]
    if not assets:
        return "closed"
    mask=",".join(r["name"] for r in feeds if r["status"]=="complete" and any(
        stamp(cut-HOUR)<=seen<=stamp(cut) for seen in (checks or {}).get(r["name"],[r["at"]]))) or "price"
    bars=state["bars"]
    raw=provider.predict(bars,news,at,t,assets,mask=mask)
    if not raw:
        return "missing_lags"
    done=now()
    if done>=t-timedelta(seconds=25) or done<at:
        return "missed"
    # Dates used by the learner depend on cutoff, never on this later stamp.
    for r in raw:
        r["issued"]=stamp(done)
    seals[key]=dict(issued=stamp(done),mask=mask,n=len(raw),assets=assets,barCount=len(bars),
                    featureCount=len(news),inputs=(identify or input_id)(bars,news),commitment=digest(raw),
                    version=provider.VERSION,code=os.environ.get("BOARD_REVISION",os.environ.get("GITHUB_SHA","local")),done=0,
                    newsCount=sum(r["arm"]=="news" for r in raw),verified=False)
    return "sealed"

def settle(state,news,asof,parent_time,*,learner=None,identify=None):
    """Verify every prediction before pairing. A mismatch is never scored."""
    provider=learner or model
    bars,book,results=state["bars"],state["seals"],state["settled"]
    existing={(r["asset"],r["t"],r["arm"]) for r in results}
    if len(existing)!=len(results):
        raise ValueError("duplicate observed pair")
    before=len(results)
    for t,batch in list(book.items()):
        if not batch["verified"]:
            # The first parent containing this commitment must predate the bar.
            if not parent_time or not batch["issued"]<=parent_time<t:
                batch["problem"]="late_commit"
            else:
                batch["verified"]=True
        if batch.get("problem") or stamp(asof)<t:
            continue
        if t < stamp(asof - 10*24*HOUR):
            batch["problem"]="missing_label"
            continue
        if not any(r["t"]==t and r["asset"] in batch["assets"] and
                   (r["asset"],t,"price") not in existing for r in bars):
            continue
        x=bars[:batch["barCount"]]
        z=news[:batch["featureCount"]]
        if batch["version"]!=provider.VERSION or (identify or input_id)(x,z)!=batch["inputs"]:
            batch["problem"]="version_changed"
            continue
        raw=provider.predict(x,z,batch["issued"],t,batch["assets"],mask=batch["mask"])
        if digest(raw)!=batch["commitment"]:
            batch["problem"]="reproduction_failed"
            continue
        waiting,observed=provider.settle(raw,bars,asof)
        for r in observed:
            k=(r["asset"],r["t"],r["arm"])
            if k not in existing:
                results.append(r)
                existing.add(k)
        batch["done"]=len(observed)
        batch["newsDone"]=sum(r["arm"]=="news" for r in observed)
        if not waiting:
            del book[t]
    return len(results)-before

def audit_settled(rows,at):
    for r in rows:
        if set(r)!=set("study version asset arm mask contract t cutoff issued target known actual shared_heads pooled_xgb".split()):
            raise ValueError("unexpected paper fields")
        if not (r["cutoff"]<=r["issued"]<r["t"]<r["target"]<=r["known"]<=at
                and all(math.isfinite(r[k]) for k in ("actual","shared_heads","pooled_xgb"))):
            raise ValueError("pending or invalid outcome")

def run(state, relay, parent_time):
    news=load_features(state,relay)
    at=now()
    feeds=sources(relay,news,at)
    state.setdefault("seals",{})
    state.setdefault("settled",[])
    added=settle(state,news,at,parent_time)
    slot=at.strftime("%Y-%m-%d")+f"-{at.hour//4}"
    replay=state.get("replay",{})
    if replay.get("slot")!=slot or replay.get("version")!=model.VERSION:
        test=model.replay(state["bars"],news,at)
        rows=test["walk"]
        if not rows or len(rows)!=len({(r["asset"],r["t"]) for r in rows}):
            raise ValueError("empty or duplicated replay")
        run_at=stamp(now())
        series=replay.get("runs",[])
        series.append(dict(at=run_at,status="complete",reused=False,fixedVersion=model.VERSION,
                           equityVersion=model.VERSION,rows=test["summary"]))
        state["replay"]=replay=dict(at=run_at,slot=slot,version=model.VERSION,
                                     runs=series[-180:],walk=rows)
    issued=seal(state,news,feeds,now(),relay.get("board_checks"))
    previous=state.get("current",{})
    results=state["settled"]
    last=stamp(now())
    audit_settled(results,last)
    seals=state["seals"].values()
    count=lambda blocked:sum(s["n"]-s["done"] for s in seals if bool(s.get("problem"))==blocked)
    summary=dict(schema=1,checked=last,started=previous.get("started",last),sourceAt=relay.get("at"),
                 sources=feeds+state["sources"],version=model.VERSION,signalVersion=text.VERSION,
                 issue=issued,pending=count(False),quarantined=count(True),settled=len(results),
                 latestKnown=max((r["known"] for r in results),default=None),
                 lastIssue=max([s["issued"] for s in seals]+[r["issued"] for r in results],default=None),
                 backtestAt=replay["at"],replay=digest(replay),settledHash=digest(results),barsHash=digest(state["bars"]),
                 nBars=len(state["bars"]),nFeatures=len(news),nAssets=len({r["asset"] for r in state["bars"]}),
                 nWalk=len(replay["walk"]),tick=os.environ.get("GITHUB_RUN_ID","local"))
    if "transition" in state:
        audit_settled(state["transition"]["rows"],last)
        summary.update(transition=digest(state["transition"]),legacyPending=8-len(state["transition"]["rows"]))
    if "gvs" in previous:
        summary["gvs"]=previous["gvs"]
    if "issuer" in previous:
        summary["issuer"]=previous["issuer"]
    state["current"]=summary
    print("Cloud check",last,"bars",len(state["bars"]),"news",len(news),"replayed",len(replay["walk"]),
          "issuance",issued,"pending",summary["pending"],"settled",len(results),"new pairs",added,
          "quarantined",summary["quarantined"], flush=True)
