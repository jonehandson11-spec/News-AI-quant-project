"""Issuer GVS 04. Matched company-hours, expanding sessions and sealed forecasts."""
from collections import defaultdict
from datetime import timedelta
import json
from urllib.request import urlopen

from scripts import board_models as m, board_news as bn, board_issuer as spec
from scripts import board_engine as e, board_semantic as sem, board_prices as prices
from scripts.board_cycle import stamp, now

VERSION = "gvs-04-issuers-v1"
STUDY = "issuer_gvs04"
ASSETS = spec.ASSETS
URL = "https://news-price-query-en.onrender.com/api/gvs04-issuers"
H = m.H
LAG = m.LAG
W = len(m.MARKET)
N_FEATURES = 6 + len(spec.COLUMNS) + 2


def candidates(news):
    return {(r["asset"], r["key"]):r for x in news
            if x["scores"].keys() & spec.DRIVERS.keys() for r in spec.classify(x)}


def receive():
    try:
        with urlopen(URL,timeout=12) as res:
            data=json.loads(res.read(2200000))
        if (data["kind"]!="gvs04-issuers-v1" or not 1<=len(data["rows"])<=900
                or m._dt(data['at']) > now()+timedelta(seconds=5)):
            raise ValueError("Invalid issuer packet")
        for r in data["rows"]:
            spec.validate(r)
            if not r["review"] or m._dt(r["review"]["semantic_available_utc"])>now():
                raise ValueError("Unready issuer vote")
        return data["at"],data["rows"]
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        print("No validated issuer receipt packet this cycle",flush=True)
        return None,[]


def attach(log, packet, allowed):
    """Match edition AND company. Backfills may only downgrade to history."""
    book={(r["asset"],r["key"]):r for r in log}
    if len(book)!=len(log):
        raise ValueError("Duplicated issuer vote")
    skipped=0
    for r in packet:
        spec.validate(r)
        k=r["asset"],r["key"]
        base=allowed.get(k)
        if not base or not r["review"] or (base["history"] and not r["history"]):
            skipped+=1
            continue
        if dict(r,review=None)!=dict(base,history=r["history"]):
            skipped+=1
            continue
        if k in book:
            if book[k]["review"]["audit_sha256"]!=r["review"]["audit_sha256"]:
                skipped+=1
            continue
        book[k]=r
        log.append(r)
    return skipped


def scaled(actual, other, flip=False):
    if actual is None or other is None or (actual==0 and other==0):
        return None
    return (actual-other)/(abs(actual)+abs(other))*(-1 if flip else 1)


class Readings:
    def __init__(self, news, reviews, asof):
        self.ix=bn.index(news,asof=asof)
        self.book={}
        self.priors=defaultdict(list)
        self.first={}
        self.items={r["key"]:r["item"] for r in news}
        for r in reviews:
            v=r["review"]
            spec.validate(r)
            avail=max(m._dt(v[k]) for k in ("scored_utc","semantic_available_utc"))
            if avail>asof:
                continue
            k=r["asset"],r["key"]
            if k in self.book:
                raise ValueError("Nonunique issuer score")
            self.book[k]=r
            if v["role"]=="actual" and v["period"] and v["actual"] is not None:
                token=(r["published"],r["key"])
                metric=self.metric(v)
                self.first[metric]=min(token,self.first.get(metric,token))
            if (v["role"]=="expectation" and v["period"] and v["consensus"] is not None
                    and not r["history"] and r["revision"]==r["published"]):
                self.priors[self.metric(v)].append((avail,r["key"],v["consensus"]))

    @staticmethod
    def metric(v):
        return (v["asset"],v["driver"],v["period"],v["unit"])

    def values(self,asset,r):
        v=r["review"]
        prior=None
        if (v["role"]=="actual" and v["period"] and not r["history"]
                and r["published"]==r["revision"] and self.first.get(self.metric(v))==(r["published"],r["key"])):
            prior=max((q for q in self.priors[self.metric(v)]
                       if q[0]<m._dt(r["published"]) and q[1] in self.items
                       and self.items[q[1]]!=self.items[r["key"]]),default=(None,None,None))[2]
        # Same-article consensus is audit only. An earlier, dated and
        # independently received expectation is required for a surprise.
        flip=asset=="CNQ.TO"
        return (*spec.vector(v), scaled(v["actual"],v["previous"],flip),
                scaled(v["actual"],prior,flip))

    def features(self,asset,cut,live=False):
        docs=list(bn.selected(self.ix,asset,cut,live=live))
        if not docs:
            return 0,[0.,0.,None,0.,0.,0.]+[0.]*len(spec.COLUMNS)+[None,None]
        total=hot=age=sina=bbc=0.
        values=[]
        for at,x in docs:
            r=self.book.get((asset,x["key"]))
            if not r or (live and (r["history"] or
                    max(m._dt(r["review"][k]) for k in ("scored_utc","semantic_available_utc"))>cut)):
                return len(docs),None
            age_h=(cut-at)/H
            weight=x["scores"][asset][0]*2**(-age_h)
            total+=weight
            hot+=weight*(age_h<1)
            age+=weight*age_h
            sina+=x["source"]=="sina"
            bbc+=x["source"]=="bbc"
            values.append((weight,self.values(asset,r)))
        vals=[len(docs),total,age/total,hot,sina,bbc]
        # Keep age, attention, the direction denominator and other channels
        # independent. Abstention and neutral are distinct measured features.
        for j in range(len(spec.COLUMNS)+2):
            col=[(w,z[j]) for w,z in values if z[j] is not None and (j!=0 or z[j]!=0)]
            vals.append(sum(w*z for w,z in col)/sum(w for w,_ in col) if col else None)
        return len(docs),vals


def panel(bars,news,log,bound,seed=None):
    raw,pinned,book,idx=m._design(bars,news,bound,seed,{"companies"})
    ratings=Readings(news,log,bound)
    rows=[]
    for r,x in raw["companies"]:
        n,vec=ratings.features(r.asset,r.t-LAG)
        if n!=x[W]:
            raise ValueError("Inconsistent company membership")
        rows.append((r,x,n,vec))
    return rows,pinned,book,idx,ratings


def fit(train,test):
    """All arms trained on exactly the same company, time and target rows."""
    controls=m._fit([(r,x) for r,x,_,_ in train],
                    [(a,x) for a,x,_,_ in test],("price","news"))
    semantic=m._fit([(r,x[:W]+v) for r,x,_,v in train],
                    [(a,x[:W]+v) for a,x,_,v in test],("news",))
    return {"price":controls["price"],"rule":controls["news"],"news":semantic["news"]}


def replay(bars,news,log,at,seed=None):
    at=m._dt(at)
    rows,_,_,_,ratings=panel(bars,news,log,at,seed)
    by={a:dict(candidate=0,noMatches=0,unscored=0,hits=0,nWalk=0,eligible=0,scored=0,cold=0) for a in ASSETS}
    for a,_ in candidates(news):
        by[a]["eligible"]+=1
    for doc in log:
        by[doc["asset"]]["scored"]+=1
    days=defaultdict(list)
    for row in rows:
        r=row[0]
        if r.period!="archive":
            days[r.t.astimezone(m.NY).date()].append(row)
    walk=[]
    for day,group in sorted(days.items()):
        edge=min(r.t for r,*_ in group)-LAG
        train=[p for p in rows if p[0].t+H<edge and p[3] is not None]
        warm={r.asset for r,*_ in train}
        valid=[]
        for p in group:
            r,x,n,v=p
            d=by[r.asset]
            d["candidate"]+=1
            if v is None:
                d["unscored"]+=1
            elif r.asset not in warm or not any(p[2] for p in train):
                d["cold"]+=1
            else:
                valid.append(p)
                d["hits" if n else "noMatches"]+=1
                d["nWalk"]+=1
        if not valid:
            continue
        pred=fit(train,[(r.asset,x,n,v) for r,x,n,v in valid])
        for i,(r,x,n,v) in enumerate(valid):
            row=dict(asset=r.asset,t=stamp(r.t),target=stamp(r.t+H),cutoff=stamp(r.t-LAG),
                     contract=r.symbol,actual=r.y,n=n,ft=0,start=r.start,end=r.end,
                     session=str(day),period=r.period)
            for k,arm in (("price","price"),("rule","rule"),("full","news")):
                row[k]=pred[arm][i]["pooled_xgb"]
                row["ridge_"+k]=pred[arm][i]["shared_heads"]
            walk.append(row)
    if len({(r["asset"],r["t"]) for r in walk})!=len(walk):
        raise ValueError("Duplicate company replay")
    coverage={k:sum(d[k] for d in by.values()) for k in next(iter(by.values()))}
    pairs=set()
    items=set()
    for r in walk:
        if not r["n"]:
            continue
        docs=list(bn.selected(ratings.ix,r["asset"],m._dt(r["cutoff"])))
        if len(docs)!=r["n"]:
            raise ValueError("Issuer attribution drift")
        for _,x in docs:
            pairs.add((r["asset"],x["key"]))
            items.add(x["item"])
    coverage["used"]=dict(items=len(items),editions=len({k for _,k in pairs}),pairs=len(pairs),
        directional=sum(ratings.book[p]["review"]["decision"] in ("up","down") for p in pairs),
        numeric=sum(ratings.book[p]["review"]["actual"] is not None for p in pairs))
    coverage.update(byAsset=by,priorProxies=sum(ratings.values(a,r)[-1] is not None for (a,_),r in ratings.book.items()),
                    trainingHits=sum(n>0 and v is not None for r,_,n,v in rows if r.period=="archive"),
                    trainingMissing=sum(v is None for r,_,n,v in rows if r.period=="archive"))
    return dict(walk=walk,coverage=coverage,version=VERSION,at=stamp(at))


class Frozen:
    VERSION=VERSION
    settle=staticmethod(m.settle)
    def __init__(self,news):
        self.news=news
        self.sha=e.digest(news)

    def identify(self,bars,log):
        return e.digest([self.sha,bars,log,e.price_seed(),VERSION,spec.VERSION,spec.MODEL,spec.DRIVERS])

    def predict(self,bars,log,now,t,assets,mask="sina,bbc",seed=None):
        t,issued=m._dt(t),m._dt(now)
        cut=t-LAG
        if not cut<=issued<t:
            return []
        pool=sorted(a for a in set(assets)&set(ASSETS) if prices.eligible(a,t))
        if not pool:
            return []
        sources=set(mask.split(",")) & {"sina","bbc"}
        eligible=[x for x in self.news if x["source"] in sources]
        rows,pinned,book,idx,ratings=panel(bars,eligible,log,cut,seed)
        train=[p for p in rows if p[0].known<cut and p[3] is not None]
        warm={r.asset for r,*_ in train}
        test=[]
        for a in pool:
            if a not in warm:
                continue
            x=m._features(a,t,prices.contract(a,t),pinned,book,idx,live=True)
            if x is None:
                continue
            n,v=ratings.features(a,cut,live=True)
            if n!=x[W]:
                raise ValueError("Unaligned live issuer membership")
            test.append((a,x,n,v))
        if not test:
            return []
        # Unscored tests are never sent through the semantic estimator.
        base=m._fit([(r,x) for r,x,_,_ in train],[(a,x) for a,x,_,_ in test],
                    ("price","news") if sources else ("price",))
        use=[(a,x,n,v) for a,x,n,v in test if n and v is not None]
        semantic={}
        if use and any(p[2] for p in train):
            pred=m._fit([(r,x[:W]+v) for r,x,_,v in train],
                        [(a,x[:W]+v) for a,x,_,v in use],("news",))["news"]
            semantic={p[0]:y for p,y in zip(use,pred)}
        output=[]
        for i,(a,_,_,_) in enumerate(test):
            arms={"price":base["price"][i]}
            if sources:
                arms["rule"]=base["news"][i]
            if a in semantic:
                arms["news"]=semantic[a]
            for arm,pred in arms.items():
                output.append(dict(study=STUDY,version=VERSION,asset=a,arm=arm,mask=mask,
                    contract=prices.contract(a,t),t=stamp(t),cutoff=stamp(cut),issued=stamp(issued),
                    target=stamp(t+H),known=None,actual=None,**pred))
        return output


def issuer_health(relay,cut):
    # Keep failed or obsolete checks visible so an older success cannot win.
    checks=[dict(r,projected=bool(r.get("projected") and r.get("issuer_v")==spec.VERSION))
            for r in relay.get("gvs_health",[])]
    return sem.source_health({"gvs_health":checks},cut)


def run(state,relay,parent_time):
    log=state.setdefault("issuer_news",[])
    results=state.setdefault("issuer_settled",[])
    book=state.setdefault("issuer_seals",{})
    bars=state["bars"]
    prev=state["current"].get("issuer",{})
    seed=bn.load_seed()
    extra=state["news"]
    news=seed+extra
    allowed=candidates(news)
    pac_at,packet=receive()
    skipped=attach(log,packet,allowed)
    if any((r["asset"],r["key"]) not in allowed for r in log):
        raise ValueError("Orphan issuer score")
    at=now()
    added=0
    for t,b in list(book.items()):
        sub=dict(bars=bars,seals={t:b},settled=results)
        learner=Frozen(seed+extra[:b["ruleCount"]])
        added+=e.settle(sub,log,at,parent_time,learner=learner,identify=learner.identify)
        if not sub["seals"]:
            del book[t]
    slot=at.strftime("%Y-%m-%d")+f"-{at.hour//4}"
    test=state.get("issuer_replay",{})
    bar_count=sum(r["asset"] in ASSETS for r in bars)
    if (test.get("slot")!=slot or test.get("version")!=VERSION or
            test.get("nReviews")!=len(log) or test.get("nArticles")!=len(allowed)
            or test.get("barCount")!=bar_count or "used" not in test.get("coverage",{})):
        test=replay(bars,news,log,at)
        test.update(slot=slot,nReviews=len(log),nArticles=len(allowed),
                    at=stamp(now()),barCount=bar_count)
        state["issuer_replay"]=test
    cov=test["coverage"]
    if (len(cov["byAsset"])!=24 or cov["scored"]!=len(log) or cov["eligible"]!=len(allowed)
            or cov["candidate"]!=cov["unscored"]+cov["cold"]+len(test["walk"])
            or cov["hits"]+cov["noMatches"]!=len(test["walk"])):
        raise ValueError("Incomplete company replay")
    learner=Frozen(news)
    sub=dict(bars=bars,seals=book,settled=results)
    origin=now()
    target=origin.replace(minute=0,second=0,microsecond=0)+(e.STEP if origin.minute<30 else e.HOUR)
    feeds=issuer_health(relay,target-e.LAG)
    issued=e.seal(sub,log,feeds,origin,learner=learner,identify=learner.identify,universe=ASSETS)
    if issued=="sealed":
        book[stamp(target)]["ruleCount"]=len(extra)
    checked=stamp(now())
    e.audit_settled(results,checked)
    waiting=[s for s in book.values() if not s.get("problem")]
    g=dict(version=VERSION,model=spec.MODEL,protocol=spec.VERSION,eligible=len(allowed),scored=len(log),
        missing=len(allowed)-len(log),latestScore=max((r["review"]["scored_utc"] for r in log),default=None),
        historical=sum(r["history"] for r in log),skipped=skipped,priorProxies=cov["priorProxies"],
        lastReceipt=pac_at or prev.get("lastReceipt"),issue=issued,checked=checked,
        lastIssue=max([s["issued"] for s in book.values()]+[r["issued"] for r in results],default=None),
        pending=sum(s["n"]-s["done"] for s in waiting),
        newsPending=sum(s["newsCount"]-s.get("newsDone",0) for s in waiting),
        quarantined=sum(s["n"]-s["done"] for s in book.values() if s.get("problem")),
        settled=len(results),newsSettled=sum(r["arm"]=="news" for r in results),
        backtestAt=test["at"],nWalk=len(test["walk"]),replay=e.digest(test),settledHash=e.digest(results),
        inputsVerified=bool(feeds),hits=cov["hits"],unscored=cov["unscored"],
        noMatches=cov["noMatches"],cold=cov["cold"])
    state["current"].update(issuer=g,checked=checked)
    print("Issuer GVS 04",checked,"scores",len(log),"of",len(allowed),"held",skipped,
          "issuer-hours",g["nWalk"],"hits",g["hits"],"issue",issued,"waiting",g["pending"],
          "with news",g["newsPending"],"new settlements",added,flush=True)
