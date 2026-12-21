"""Use the real news projection with synthetic company disclosures. No model or network."""
from datetime import datetime
import json
import unittest

from scripts import board_issuer as b, board_news as news


PUB = "2025-08-01T10:00:00Z"
CAP = "2025-08-01T10:01:00Z"
SEEN = "2025-08-01T10:02:00Z"
DONE = "2025-08-01T10:04:00.000123Z"
RELAY = "2025-08-01T10:05:00Z"
TEXT = "埃克森美孚公布上游净产量增长。"
METRIC = "埃克森美孚2025Q2全球上游净油气日产量增长，实际120 kboe/d，上年同期100 kboe/d，市场共识110 kboe/d。"


def article(text=TEXT, title="埃克森美孚公告", **extra):
    source = dict(source="sina", title=title, content=text, publish_time=PUB, crawl_time=CAP,
                  url="https://example.test/disclosure", **extra)
    row = news._record(source, False, datetime.fromisoformat(SEEN))
    return source, dict(row, ready=SEEN)


def job(text=TEXT, title="埃克森美孚公告", asset="XOM", **extra):
    raw, x = article(text,title,**extra)
    p = next(p for p in b.classify(x) if p["asset"] == asset)
    t = b.make_task(p["kind"],raw,p)
    ans = dict(task_id=t["task_id"], model=b.MODEL, model_snapshot=None, channel="operations",
               role="actual", decision="up", object="私有主体说明", observation="私有观察时段",
               reason="私有业务说明", evidence=text, amount=None, quantity=None, negation_or_limit=None,
               actual=None, previous=None, consensus=None, revision=None, period=None)
    return t, ans, p


class IssuerTests(unittest.TestCase):
    def test_registered_universe_and_real_exposure_gate(self):
        self.assertEqual(len(b.ASSETS),24)
        self.assertEqual(set(b.ASSETS),set(news.PATTERNS))
        self.assertEqual(set(b.DRIVERS),set(b.ASSETS))
        self.assertEqual(len({r["metric"] for r in b.DRIVERS.values()}),24)
        for asset, d in b.DRIVERS.items():
            with self.subTest(asset=asset):
                name = "BP plc" if asset=="BP" else d["name"]
                t, ans, p = job(name+" posted a press release.",name,asset)
                self.assertIn(d["scope"],t["prompt"])
                self.assertIn(d["label"],t["prompt"])
                self.assertEqual(p["kind"],"issuer:"+asset)
                self.assertTrue(b.validate(p))
                v = b.accept(t,dict(ans,channel="other",role="unknown",decision="abstain"),DONE)
                self.assertTrue(b.validate(dict(p,review=v)))
        for text in ("BP fell 25 basis points.", "中海油服取得新合同", "中石化油服利润增长",
                     "Aramco sponsors Formula One", "Canadian Natural Resources Minister", "Shell fragments"):
            self.assertEqual(b.classify(article(text,text)[1]), [])

    def test_one_task_per_company_and_no_other_score_in_input(self):
        raw, x = article("埃克森美孚和雪佛龙召开会议。")
        ps = b.classify(x)
        self.assertEqual({p["asset"] for p in ps},{"XOM","CVX"})
        tasks = [b.make_task(p["kind"],raw,p) for p in ps]
        self.assertEqual(len({t["task_id"] for t in tasks}),2)
        self.assertEqual(len({t["version_sha256"] for t in tasks}),1)
        self.assertFalse({"url","scores","prices","review","actual","direction"} & set(tasks[0]))
        with self.assertRaises(ValueError):
            b.make_task(ps[1]["kind"],raw,ps[0])
        for patch in (dict(source="ft"), dict(publish_time=CAP), dict(content=""), dict(title="\ufffd")):
            with self.assertRaises(ValueError):
                b.make_task(ps[0]["kind"],dict(raw,**patch),ps[0])

    def test_text_free_receipt_history_and_real_availability(self):
        raw, x = article()
        p = dict(b.classify(x)[0],history=True)
        t, ans, _ = job()
        h = b.make_task(p["kind"],raw,p)
        self.assertNotEqual(t["task_id"],h["task_id"])
        ans["task_id"] = h["task_id"]
        v = b.accept(h,ans,datetime.fromisoformat(DONE))
        self.assertTrue(v["historical_only"])
        self.assertEqual((v["scored_utc"],v["semantic_available_utc"]),(DONE,DONE))
        self.assertEqual(v["bounds"],[0,len(TEXT)])
        self.assertEqual(set(ans),set(b.schema()["properties"]["answers"]["items"]["required"]))
        row = dict(p,review=dict(v,semantic_available_utc=RELAY))
        self.assertTrue(b.validate(row))
        for phrase in (raw["url"],raw["title"],TEXT,ans["reason"],ans["object"],ans["observation"]):
            self.assertNotIn(phrase,json.dumps(row,ensure_ascii=False))
        for patch in (dict(history=False), dict(key="d"*32), dict(asset="BP"), dict(body=TEXT)):
            with self.assertRaises(ValueError):
                b.validate(dict(row,**patch))
        for patch in (dict(semantic_available_utc=SEEN),dict(model="other"),dict(evidence=TEXT),
                      dict(prompt_sha256="b"*64),dict(protocol_sha256="c"*64),dict(audit_sha256=""),
                      dict(driver="lng_liq"),dict(missing=["title"]),dict(bounds=[0,221]),dict(actual=True)):
            with self.assertRaises(ValueError):
                b.validate(dict(row,review=dict(v,**patch)))
        for invalid in (CAP,"2040-01-01T00:00:00Z","2025-08-01T10:05:00"):
            with self.assertRaises(ValueError):
                b.accept(h,ans,invalid)

    def test_abstention_is_not_unread_or_neutral(self):
        t, ans, _ = job()
        self.assertEqual(b.vector(None),(None,)*len(b.COLUMNS))
        for d in ("neutral","abstain","up"):
            v = b.accept(t,dict(ans,decision=d),DONE)
            features = dict(zip(b.COLUMNS,b.vector(v),strict=True))
            self.assertEqual(features["signed"],int(d=="up"))
            self.assertEqual(features["neutral"],int(d=="neutral"))
            self.assertEqual(features["abstain"],int(d=="abstain"))
            self.assertEqual(features["channel_operations"],1)
            for k in b.NUMBERS:
                self.assertIsNone(v[k])
                self.assertEqual(features["missing_"+k],1)

    def test_reject_ambiguous_evidence_denial_policy_and_task_drift(self):
        for text in ("预计"+TEXT, "雪佛龙表示"+TEXT, "政府要求"+TEXT, TEXT+TEXT,
                     TEXT.replace("增长","未增长"), TEXT.replace("增长","增长或下降"),
                     "埃克森美孚召开会议。其他公司产量增长。", "埃克森美孚营业利润增长。",
                     "雪佛龙产量增长。"):
            t, ans, _ = job(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                b.accept(t,dict(ans,evidence=TEXT if TEXT in text else text),DONE)
        t, ans, _ = job()
        for patch in (dict(evidence="未经核验的原文"),dict(reason=""),dict(task_id="0"*64),
                      dict(decision="down"),dict(channel="policy"),dict(channel="earnings"),
                      dict(model_snapshot="unknown"),dict(scored_utc=DONE),
                      *(dict(role=r) for r in b.ROLES if r!="actual")):
            with self.assertRaises(ValueError):
                b.accept(t,dict(ans,**patch),DONE)
        for patch in (dict(body=TEXT+"更正"), dict(prompt="other"), dict(historical_only=True)):
            with self.assertRaises(ValueError):
                b.accept(dict(t,**patch),ans,DONE)

    def test_signed_changes_and_outage_polarity(self):
        for text,title,asset,channel in (
                ("Exxon Mobil reported lower net production.", "Exxon Mobil", "XOM", "operations"),
                ("加拿大自然资源公司油砂非计划净停产量增加。","加拿大自然资源公司","CNQ.TO","metric")):
            t, ans, _ = job(text,title,asset)
            v = b.accept(t,dict(ans,decision="down",channel=channel),DONE)
            self.assertEqual(b.vector(v)[0],-1)

    def test_numeric_evidence_is_typed_and_period_specific(self):
        t, ans, _ = job(METRIC)
        ans.update(channel="metric",period="2025Q2",actual=120,previous=100,consensus=110)
        v = b.accept(t,ans,DONE)
        self.assertEqual(v["driver"],"upstream_net")
        self.assertEqual(v["unit"],"kboe/d")
        self.assertIsNone(v["revision"])
        self.assertNotIn("surprise",v)
        self.assertEqual(dict(zip(b.COLUMNS,b.vector(v)))["missing_consensus"],0)
        for patch in (dict(actual=-120),dict(actual=float("nan")),dict(previous=110),
                      dict(previous=0),dict(consensus=120),dict(actual=2025),dict(revision=100),
                      dict(period="2025Q1"),dict(period="2025-08"),dict(channel="operations")):
            with self.assertRaises(ValueError):
                b.accept(t,dict(ans,**patch),DONE)
        q = METRIC.replace("120 kboe/d","120 kb/d")
        t2, _, _ = job(q)
        with self.assertRaises(ValueError):
            b.accept(t2,dict(ans,task_id=t2["task_id"],evidence=q),DONE)

    def test_revision_and_expectation_are_not_an_initial_print(self):
        for text,role,change in (
                ("埃克森美孚2025Q2上游净产量修订为115 kboe/d。","revision",dict(revision=115)),
                ("埃克森美孚2025Q2上游净产量市场共识100 kboe/d。","expectation",dict(consensus=100))):
            t, ans, _ = job(text,updated_time=CAP if role=="revision" else PUB)
            ans.update(channel="metric", period="2025Q2",role=role,decision="abstain",**change)
            v = b.accept(t,ans,DONE)
            self.assertIsNone(v["actual"])
            self.assertEqual(v["role"],role)
            with self.assertRaises(ValueError):
                b.accept(t,dict(ans,decision="up"),DONE)
        t, ans, _ = job(updated_time=CAP)
        with self.assertRaises(ValueError):
            b.accept(t,ans,DONE)
