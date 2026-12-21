"""In-memory issuer evidence, paired fits, and public forecast commitments."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import gzip
import json
import unittest


AVAILABLE = all(find_spec(name) is not None for name in ("numpy", "xgboost"))
try:
    ZoneInfo("Asia/Hong_Kong")
except ZoneInfoNotFoundError:
    AVAILABLE = False
if AVAILABLE:
    from scripts import board_issuerfit as f, board_engine as e, board_issuer as spec, board_news as bn
    from price_query_tests.test_board_issuer import article, job, TEXT, METRIC
    from price_query_tests.test_board_models import bar, stamp

T = datetime(2025, 8, 1, 16, 30, tzinfo=timezone.utc)  # Friday, XNYS 12:30
H = timedelta(hours=1)
M = timedelta(minutes=1)
CUT = T - 15*M


def reading(at, text=None, *, history=False, backfill=False, available=None, **changes):
    """Pass through the real candidate, private answer and anonymous receipt interfaces."""
    text = text or (str(at.date()) + " " + TEXT)
    raw, _ = article(text, "埃克森美孚公告 " + stamp(at))
    raw.update(publish_time=stamp(at), crawl_time=stamp(at+M), url=raw["url"]+"/"+stamp(at))
    x = dict(bn._record(raw, history, at+2*M), ready=stamp(at+3*M))
    p = dict(f.candidates([x])["XOM",x["key"]], history=history or backfill)
    t = spec.make_task(p["kind"],raw,p)
    ans = dict(job()[1],task_id=t["task_id"],evidence=text,**changes)
    p["review"] = spec.accept(t,ans,at+4*M)
    if available is not None:
        p["review"]["semantic_available_utc"] = stamp(available)
    spec.validate(p)
    return x,p


@unittest.skipUnless(AVAILABLE, "uses the cloud runner's CPU environment")
class IssuerReadings(unittest.TestCase):
    def test_attachment_is_company_edition_and_receipt_specific(self):
        x,r = reading(T-H)
        allowed = f.candidates([x])
        log = []
        _,different = reading(T-H,"埃克森美孚的净产量增加。")
        self.assertEqual(f.attach(log,[different],allowed),1)
        self.assertEqual(f.attach(log,[r],{("CVX",x["key"]):next(iter(allowed.values()))}),1)
        self.assertEqual(f.attach(log,[r],f.candidates([dict(x,received=x["ready"])])),1)
        self.assertEqual(f.attach(log,[r],f.candidates([dict(x,history=True)])),1)
        self.assertEqual(log,[])
        _,past = reading(T-H,backfill=True)
        self.assertEqual(f.attach(log,[past],allowed),0)
        self.assertEqual(f.attach(log,[past],allowed),0)
        self.assertEqual(f.attach(log,[r],allowed),1)
        self.assertEqual(log,[past])
        with self.assertRaises(ValueError):
            f.attach(log*2,[],allowed)

    def test_publication_replay_live_availability_and_missing_vote(self):
        for kwargs in (dict(available=CUT+M), dict(backfill=True), dict(history=True)):
            with self.subTest(kwargs=kwargs):
                x,r = reading(T-H,**kwargs)
                ix = f.Readings([x],[r],T)
                n,v = ix.features("XOM",CUT)
                self.assertEqual((n,len(v),v[6]),(1,f.N_FEATURES,1))
                n,v = ix.features("XOM",CUT,live=True)
                if x["history"]:
                    self.assertEqual(n,0)
                    self.assertEqual(v[0],0.)
                else:
                    self.assertEqual((n,v),(1,None))
        x,r = reading(T-H,available=CUT)
        y,s = reading(T-2*H,"埃克森美孚净产量下降。",decision="down")
        self.assertEqual(f.Readings([x],[r],CUT-M).features("XOM",CUT),(1,None))
        self.assertEqual(f.Readings([x,y],[r],T).features("XOM",CUT,True),(2,None))
        complete = f.Readings([x,y],[r,s],CUT).features("XOM",CUT,True)[1]
        self.assertAlmostEqual(complete[6],1/3)
        _,neutral = reading(T-H,decision="neutral")
        changed = f.Readings([x,y],[neutral,s],CUT).features("XOM",CUT,True)[1]
        self.assertEqual(complete[:6],changed[:6])
        self.assertEqual(complete[8:],changed[8:])

    def test_same_metric_independent_prior_and_first_actual_only(self):
        def expectation(period="2025Q2",**kwargs):
            return reading(T-2*H,"埃克森美孚"+period+"上游净产量市场共识90 kboe/d。",
                           period=period,channel="metric",role="expectation",decision="abstain",
                           consensus=90,**kwargs)
        def actual(at=T-H,**kwargs):
            return reading(at,METRIC,channel="metric",period="2025Q2",actual=120,previous=100,
                           consensus=110,**kwargs)
        def values(*pairs):
            rows,log = zip(*pairs)
            return f.Readings(rows,log,T).values("XOM",log[-1])[-2:]
        first = actual()
        self.assertEqual(values(first),(20/220,None))  # same-article consensus is audit only
        self.assertEqual(values(expectation(),first),(20/220,30/210))
        for prior in (expectation("2025Q1"),expectation(available=T-H),expectation(history=True)):
            self.assertIsNone(values(prior,first)[1])
        px,pr = expectation()
        self.assertIsNone(values((dict(px,item=first[0]["item"]),pr),first)[1])
        self.assertIsNone(values(expectation(),actual(backfill=True))[1])
        self.assertIsNone(values(expectation(),first,actual(T-30*M))[1])
        self.assertIsNone(f.scaled(0,0))
        self.assertIsNone(f.scaled(None,1))
        self.assertEqual(f.scaled(2,1,flip=True),-1/3)


@unittest.skipUnless(AVAILABLE, "uses the cloud runner's CPU environment")
class IssuerForecasts(unittest.TestCase):
    def setUp(self):
        self.seed = []
        for day in (4,3,2,1):
            for h in range(4):
                for j,a in enumerate(("XOM","CVX")):
                    x = bar(a,T-day*24*H+h*H,move=(h-day+j)*.11)
                    x.update(contract=x.pop("symbol"),period="archive",actual=x["end"]-100)
                    self.seed.append(x)
        self.bars = [bar("XOM",T-2*H)]
        old = reading(T-97*H)
        live = reading(T-H)
        self.news,self.log = map(list,zip(old,live))
        self.learner = f.Frozen(self.news)
        payload = gzip.compress(json.dumps({"queries":{"walk":{"rows":self.seed}}}).encode())
        self.enterContext(patch.object(f.m,"SEED",SimpleNamespace(read_bytes=lambda:payload)))
        self.enterContext(patch.object(e,"price_seed",return_value=e.digest(self.seed)))

    def test_paired_expanding_replay_and_boundary_purge(self):
        # A training label ending after the fold cutoff must not change any estimate.
        crossing = dict(self.seed[-2],t=stamp(T-H),target=stamp(T))
        labels = self.bars + [bar("XOM",T)]
        def walk(seed,log):
            return f.replay(labels,self.news,log,T+2*H,seed)
        a = walk(self.seed,self.log)
        b = walk(self.seed+[crossing],self.log)
        self.assertEqual(a["walk"],b["walk"])
        self.assertEqual(a["coverage"]["hits"],1)
        used=a["coverage"]["used"]
        self.assertEqual((used["items"],used["editions"],used["pairs"]),(1,1,1))
        self.assertEqual(len(a["walk"]),1)
        row = a["walk"][0]
        self.assertEqual((row["asset"],row["t"],row["n"]),("XOM",stamp(T),1))
        self.assertTrue({"price","rule","full","ridge_price","ridge_rule","ridge_full"}<=set(row))
        json.dumps(a,allow_nan=False)
        missing = walk(self.seed,self.log[:1])
        self.assertEqual((missing["coverage"]["unscored"],missing["walk"]),(1,[]))

    def test_live_three_arms_respect_cutoffs_source_and_missing_scores(self):
        def predict(log=None,mask="sina",at=CUT,bars=None):
            return self.learner.predict(self.bars if bars is None else bars,self.log if log is None else log,
                                        at,T,["XOM","Brent"],mask=mask,seed=self.seed)
        base = predict()
        self.assertEqual([r["arm"] for r in base],["price","rule","news"])
        self.assertTrue(all(x["actual"] is None and x["known"] is None for x in base))
        self.assertEqual(predict(at=T),[])
        self.assertEqual(predict(at=CUT-M),[])
        self.assertEqual(predict(bars=[dict(self.bars[0],known=stamp(CUT+M))]),[])
        self.assertEqual(predict(bars=self.bars+[bar("XOM",T)]),base)
        self.assertEqual(predict(self.log[:1]),base[:2])
        self.assertEqual([p["arm"] for p in predict(mask="price")],["price"])
        self.assertEqual([p["arm"] for p in predict(mask="bbc")],["price","rule"])
        for options in (dict(backfill=True),dict(available=CUT+M)):
            _,r = reading(T-H,**options)
            self.assertEqual(predict([self.log[0],r]),base[:2])

    def test_real_seal_reproduction_settlement_and_tamper_quarantine(self):
        # Replace only the on-disk input and wall clock. Fit both estimators and replay the digest.
        state = dict(bars=list(self.bars),seals={},settled=[])
        options = dict(learner=self.learner,identify=self.learner.identify)
        feeds = [dict(name="sina",status="complete",at=stamp(CUT))]
        def seal():
            return e.seal(state,self.log,feeds,CUT,universe=["XOM"],**options)
        def settle(s,log,at=T+2*H):
            return e.settle(s,log,at,stamp(CUT+2*M),**options)
        with patch.object(e,"now",return_value=CUT+M):
            self.assertEqual(seal(),"sealed")
            self.assertEqual(seal(),"outside_window")
            commitment = state["seals"][stamp(T)]
            self.assertEqual((commitment["n"],commitment["newsCount"]),(3,1))
            self.assertNotIn("pooled_xgb",json.dumps(state["seals"]))
            state["bars"].append(bar("XOM",T,known=T+2*H,move=1.5))
            self.assertEqual(settle(state,self.log,T+H),0)
            changed = deepcopy(state)
            self.assertEqual(settle(changed,self.log[::-1]),0)
            self.assertEqual(changed["seals"][stamp(T)]["problem"],"version_changed")
            bad = deepcopy(state)
            bad["seals"][stamp(T)]["commitment"] = "0"*64
            self.assertEqual(settle(bad,self.log),0)
            self.assertEqual(bad["seals"][stamp(T)]["problem"],"reproduction_failed")
            # A later receipt appended to the log may not alter the sealed prefix.
            self.assertEqual(settle(state,self.log+[reading(T+H)[1]]),3)
            self.assertEqual(settle(state,self.log),0)
            self.assertFalse(state["seals"])
            self.assertEqual({r["arm"] for r in state["settled"]},{"price","rule","news"})
            for r in state["settled"]:
                self.assertAlmostEqual(r["actual"],1.5)
                self.assertEqual(r["issued"],stamp(CUT+M))
            e.audit_settled(state["settled"],stamp(T+2*H))

    def test_cycle_restores_article_and_review_prefix_after_new_batch(self):
        state = dict(news=list(self.news),bars=list(self.bars),current={})
        relay = dict(gvs_health=[dict(name="sina",checked=stamp(CUT),observed=stamp(CUT),
                    status="complete",discovered=2,projected=True,hold=False,issuer_v=f.spec.VERSION)])
        self.assertEqual(len(f.issuer_health(relay,CUT)),1)
        obsolete=dict(relay["gvs_health"][0],issuer_v="old")
        self.assertFalse(f.issuer_health({"gvs_health":[obsolete]},CUT))
        self.enterContext(patch.object(bn,"load_seed",return_value=[]))
        def cycle(clock,packet,parent):
            with patch.object(f,"receive",return_value=(stamp(clock),packet)), \
                    patch.object(f,"now",return_value=clock), patch.object(e,"now",return_value=clock):
                f.run(state,relay,parent)
            return state["current"]["issuer"]
        g = cycle(CUT+M,self.log,None)
        self.assertEqual((g["issue"],g["pending"],g["newsPending"]),("sealed",3,1))
        self.assertEqual(state["issuer_seals"][stamp(T)]["ruleCount"],len(self.news))
        x,r = reading(T+H)
        state["news"].append(x)
        state["bars"].append(bar("XOM",T))
        g = cycle(T+2*H,[r],stamp(CUT+2*M))
        self.assertEqual((g["scored"],g["settled"],g["newsSettled"]),(3,3,1))
        self.assertEqual((g["pending"],g["quarantined"]),(0,0))
        self.assertEqual(len(state["issuer_replay"]["walk"]),1)
        self.assertEqual({q["arm"] for q in state["issuer_settled"]},{"price","rule","news"})
