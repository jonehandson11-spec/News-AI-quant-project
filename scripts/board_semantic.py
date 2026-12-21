"""Run the original GVS 04 experiment and a separate, availability-gated paper ledger."""
from datetime import timedelta
import json
from urllib.request import urlopen
from scripts import board_engine as e, board_gvs04 as gv, board_gvsfit as fit, board_llm as llm
from scripts.board_cycle import stamp, now

URL = "https://news-price-query-en.onrender.com/api/gvs04-scores"

def receive():
    # The server verifies the workstation signature and stamps first availability.
    # An empty inbox is not evidence that a feed had no in-scope news.
    try:
        with urlopen(URL,timeout=12) as res:
            data=json.loads(res.read(2200000))
        if data["kind"]!="gvs04-receipts-v1" or not 1<=len(data["rows"])<=900:
            raise ValueError("Invalid receipt packet")
        if gv._dt(data['at'])>now()+timedelta(seconds=5):
            raise ValueError("Future receipt")
        for r in data["rows"]:
            gv.validate(r)
            if r["review"] and gv._dt(r["review"]["semantic_available_utc"])>now():
                raise ValueError("Future score")
        return data["at"],data["rows"]
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        print("No validated review packet this cycle",flush=True)
        return None,[]

def identity(r):
    return r["kind"],r["key"]

def merged(log):
    return list({identity(r):r for r in log}.values())

def attach(log,candidates,signed,allowed,archive=()):
    # A missing vote may gain one validated review. Never rewrite a prefix
    # already sealed into an outstanding prediction.
    book={identity(r):r for r in log}
    # The rule ledger has a separate frozen seed. A historical re-fetch
    # may match it exactly while still having no GVS receipt. Require a
    # genuine relay candidate and keep its new, history-only clock.
    archived={(r["key"],r["source"],r["published"],r["revision"]) for r in archive}
    for is_packet,incoming in ((False,candidates),(True,signed)):
        for r in incoming:
            gv.validate(r)
            k=identity(r)
            before=book.get(k)
            if r["key"] not in allowed:
                match=(r["key"],r["source"],r["published"],r["revision"])
                if not r["history"] or match not in archived:
                    continue
                if is_packet and before is None:
                    continue
            if before is not None:
                if before["review"] or not r["review"]:
                    continue
                if dict(before,review=None)!=dict(r,review=None):
                    raise ValueError("Different GVS edition")
            book[k]=r
            log.append(r)
    return list(book.values())

class Frozen:
    VERSION=fit.VERSION
    @staticmethod
    def predict(bars,news,at,t,assets,mask):
        return fit.predict(bars,merged(news),at,t,assets,mask=mask)
    settle=staticmethod(fit.settle)

def identify(bars,news):
    return e.digest([bars,news,gv.SEED_SHA256,fit.SEED_SHA,fit.VERSION,llm.MODEL,llm.VERSION])

def source_health(relay,cut):
    """Reproduce the original as-of eligibility rule, including partial feeds."""
    latest={}
    for r in relay.get("gvs_health",[]):
        src=r["name"]
        if (src in ("sina","bbc") and r["checked"]<=stamp(cut) and
                r["checked"]>latest.get(src,{}).get("checked","")):
            latest[src]=r
    feeds=[]
    for name,r in latest.items():
        fresh=stamp(cut-e.HOUR)<min(r["observed"],r["checked"])<=stamp(cut)
        eligible=((r["status"]=="complete" and r["discovered"]>0) or
                  (r["status"]=="partial" and r["inserted"]>0))
        if fresh and eligible and r["projected"] and not r["hold"]:
            feeds.append(dict(name=name,status="complete",at=r["checked"]))
    return feeds

def run(state,relay,parent_time):
    log=state.setdefault("gvs_news",[])
    results=state.setdefault("gvs_settled",[])
    book=state.setdefault("gvs_seals",{})
    bars=state["bars"]
    prev=state["current"].get("gvs",{})
    pac_at,packet=receive()
    allowed={r["key"] for r in state["news"]}
    candidates=relay.get("gvs_candidates",[])
    docs=attach(log,candidates,packet,allowed,e.text.load_seed())
    at=now()
    sub=dict(bars=bars,seals=book,settled=results)
    added=e.settle(sub,log,at,parent_time,learner=Frozen,identify=identify)
    slot=at.strftime("%Y-%m-%d")+f"-{at.hour//4}"
    replay=state.get("gvs_replay",{})
    n=sum(bool(r["review"]) for r in docs)
    if (replay.get("slot")!=slot or replay.get("version")!=fit.VERSION or
            replay.get("nReviews")!=n):
        replay=fit.replay(bars,docs,at)
        replay.update(slot=slot,at=stamp(now()),version=fit.VERSION,nReviews=n)
        if (len(replay["walk"])<2303 or replay["coverage"]["fixedChecks"]!=9212):
            raise ValueError("Incomplete original GVS comparison")
        state["gvs_replay"]=replay
    origin=now()
    target=origin.replace(minute=0,second=0,microsecond=0)+(e.STEP if origin.minute<30 else e.HOUR)
    feeds=source_health(relay,target-e.LAG)
    valid=bool(feeds)
    issued=e.seal(sub,log,feeds,origin,learner=Frozen,
                  identify=identify,universe=fit.ASSETS)
    checked=stamp(now())
    e.audit_settled(results,checked)
    waiting=[s for s in book.values() if not s.get("problem")]
    g=dict(version=fit.VERSION,model=llm.MODEL,protocol=llm.VERSION,eligible=len(docs),scored=n,
        missing=len(docs)-n,latestScore=max((r["review"]["scored_utc"] for r in docs if r["review"]),default=None),
        lastReceipt=pac_at or prev.get("lastReceipt"),issue=issued,checked=checked,
        lastIssue=max([s["issued"] for s in book.values()]+[r["issued"] for r in results],default=None),
        pending=sum(s["n"]-s["done"] for s in waiting),
        newsPending=sum(s["newsCount"]-s.get("newsDone",0) for s in waiting),
        quarantined=sum(s["n"]-s["done"] for s in book.values() if s.get("problem")),
        settled=len(results),newsSettled=sum(r["arm"]=="news" for r in results),
        backtestAt=replay["at"],nWalk=len(replay["walk"]),replay=e.digest(replay),settledHash=e.digest(results),
        inputsVerified=valid,originalReviews=971,byFamily={k:dict(
          total=sum(r["kind"]==k for r in docs),
          scored=sum(r["kind"]==k and r["review"] is not None for r in docs)) for k in gv.FAMILIES})
    state["current"].update(gvs=g,checked=checked)
    print("GVS 04",checked,"checks",replay["coverage"]["fixedChecks"],"scores",n,"of",len(docs),
          "issue",issued,"waiting",g["pending"],"with news",g["newsPending"],"new pairs",added,flush=True)
