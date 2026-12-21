"""Synthetic texts only. No assistant, network or old score lookup in these tests."""
from datetime import datetime
import hashlib
import json
import unittest

from scripts import board_llm as b, board_gvs04 as g


T = "2025-01-02T11:00:00Z"
RECEIVED = "2025-01-02T11:02:00Z"
ACCEPTED = "2025-01-02T11:04:00.123456Z"
ANNOUNCEMENT = "2025-01-02T11:30:00Z"
PREVIEW = "EIA 将于 2025-01-02 11:30 UTC 公布 2024-12-27 当周原油商业库存，预期上升 1.25 百万桶。"
REPORT = "2025-01-02 11:30 UTC，EIA 公布 2024-12-27 当周商业原油库存上升 2 百万桶。"
MAIN = "能源公司公布原油日产量实际减少十万桶，近期开采中断。"


def oil(key="a", title="原油实际减产公告", text=MAIN, published=T, arrived=RECEIVED, history=False):
    row = dict(source="sina",title=title,content=text,publish_time=published)
    projection = g.classify("sina", title,text,published,arrived,key*32,history)[0]
    task = b.make_task("oil",row,projection)
    return task,b.example(task["task_id"]),projection


def event(role="prior", quote=PREVIEW, n=1.25):
    return dict(topic="EIA-US-commercial-crude",period="2024-12-27",unit="million bbl",
                basis="weekly stock change",role=role,release=ANNOUNCEMENT,
                value=n,previous=None,revision=None,evidence=quote)


class ReviewTests(unittest.TestCase):
    def test_prompts_and_output_schema(self):
        for kind, expected in {
            "oil":"89e2bd6e5eed9bcf5d12f0b65939713aa93c07529b09866bbcda1bf4c7c3087c",
            "metal":"0bcb721b62ae80b30338505ca2e9df3665a5a6654072a4b52d7333aa623b27f8",
        }.items():
            self.assertEqual(hashlib.sha256(b.FAMILIES[kind]["prompt"].encode()).hexdigest(),expected)
        schema = b.schema()
        self.assertEqual(schema["required"],["answers"])
        self.assertFalse(schema["additionalProperties"])
        item = schema["properties"]["answers"]["items"]
        self.assertEqual(set(item["required"]),set(b.example("test")))
        self.assertFalse(item["additionalProperties"])
        self.assertEqual(item["properties"]["model"]["enum"],[b.MODEL])

    def test_private_input_public_receipt(self):
        task, answer, projection = oil()
        self.assertFalse({"assets","baseline","review","scores","url","prices","actual"} & set(task))
        receipt = b.accept(task,answer,ACCEPTED)
        self.assertEqual(receipt["scored_utc"],ACCEPTED)
        self.assertEqual(receipt["semantic_available_utc"],ACCEPTED)
        self.assertEqual(receipt["missing"],["amount","negation_or_limit"])
        self.assertEqual([receipt["vector"][k] for k in ("signed","supply_tight","demand_up")],[1,1,0])
        public = json.dumps(receipt,ensure_ascii=False)
        for private in (task["title"],answer["evidence"],answer["reason"],answer["object"]):
            self.assertNotIn(private,public)
        projection["review"] = receipt
        g.validate(projection)
        receipt["semantic_available_utc"] = ANNOUNCEMENT
        ix = g.index([projection])
        sample = lambda at: next(ix.select("Brent","sina",datetime.fromisoformat(at),True))[4]
        self.assertIsNone(sample(ACCEPTED))
        self.assertEqual(sample(ANNOUNCEMENT),receipt)
        receipt["semantic_available_utc"] = RECEIVED
        with self.assertRaises(ValueError):
            g.validate(projection)

    def test_metal_and_abstention(self):
        title = "Gold ETF demand grows"
        text = "Monday saw net gold purchases at a record 23 tonnes."
        row = dict(source="bbc",title=title,content=text,publish_time=T)
        p = g.classify("bbc",title,text,T,RECEIVED,"f"*64,True)[0]
        task = b.make_task("metal",row,p)
        answer = dict(b.example(task["task_id"]),observation="Monday",object="Gold ETF",modality="actual",
                      reason="Net purchases",quantity="23 tonnes",channel="gold",decision="up",evidence=text)
        p["review"] = b.accept(task,answer,ACCEPTED)
        self.assertEqual(p["review"]["vector"],{"signed":1})
        self.assertTrue(p["review"]["historical_only"])
        self.assertFalse(list(g.index([p]).select("GC=F","bbc",datetime.fromisoformat(ACCEPTED),True)))
        with self.assertRaises(ValueError):
            b.accept(task,dict(answer,decision="demand_up"),ACCEPTED)
        with self.assertRaises(ValueError):
            b.accept(task,dict(answer,events=[event()]),ACCEPTED)
        for label in ("abstain","neutral"):
            out = b.accept(task,dict(answer,decision=label),ACCEPTED)
            self.assertEqual(out["decision"],label)
            self.assertEqual(out["vector"]["signed"],0)

    def test_drift_clock_and_unverified_evidence_rejected(self):
        task, answer, projection = oil()
        for bad in [dict(task,body=task["body"]+"更正"), dict(task,prompt="改动"),dict(task,received_utc=T)]:
            with self.assertRaises(ValueError):
                b.accept(bad,answer,ACCEPTED)
        for patch in [dict(evidence="未出现的片段"),dict(evidence=task["title"]),dict(channel="other+other"),
                      dict(model="pretend"),dict(model_snapshot="unknown"),dict(decision="up"),dict(reason=""),
                      dict(scored_utc=T),dict(task_id="0"*64),dict(vector={}),dict(channel="gold")]:
            with self.assertRaises(ValueError):
                b.accept(task,dict(answer,**patch),ACCEPTED)
        for invalid in [T,"2040-01-01T00:00:00Z","2025-01-02T11:59:59"]:
            with self.assertRaises(ValueError):
                b.accept(task,answer,invalid)
        task2,answer2,_ = oil(text=MAIN+MAIN)
        with self.assertRaises(ValueError):
            b.accept(task2,answer2,ACCEPTED)
        receipt = b.accept(task,answer,ACCEPTED)
        for patch in [dict(vector={}),dict(bounds=[1,2]),dict(source="bbc"),dict(body=MAIN),
                      dict(missing=["body"]),dict(protocol_sha256="b"*64),dict(prompt_sha256="c"*64)]:
            with self.assertRaises(ValueError):
                g.validate(dict(projection,review=dict(receipt,**patch)))

    def test_market_event_needs_verified_distinct_before_and_after(self):
        t,a,p = oil(text=MAIN+PREVIEW)
        a.update(events=[event()])
        p["review"] = b.accept(t,a,ACCEPTED)
        self.assertNotIn(PREVIEW,json.dumps(p,ensure_ascii=False))
        self.assertEqual(b.accept(t,a,ANNOUNCEMENT)["events"],[])
        for bad in [dict(unit="USD/bbl"),dict(evidence="伪造证据上升1.25百万桶"),dict(role="actual"),
                    dict(value=float("nan")),dict(value=1.30),dict(value=-1.25),dict(period="2024-12"),
                    dict(release="2025-01-02T11:30:00")]:
            with self.assertRaises(ValueError):
                b.accept(t,dict(a,events=[dict(event(),**bad)]),ACCEPTED)
        with self.assertRaises(ValueError):
            g.validate(dict(p,review=dict(p["review"],semantic_available_utc=ANNOUNCEMENT)))
        t2,a2,p2 = oil("b","原油商业库存周报",MAIN+REPORT,ANNOUNCEMENT,"2025-01-02T11:32:00Z")
        a2.update(events=[event("actual",REPORT,2)])
        ready = "2025-01-02T11:34:00Z"
        p2["review"] = b.accept(t2,a2,ready)
        ix = g.index([p,p2])
        self.assertEqual(ix.surprises(datetime.fromisoformat(ANNOUNCEMENT),{"sina"}),{})
        self.assertEqual(ix.surprises(datetime.fromisoformat(ready),{"sina"}),
                         {p2["key"]:[("EIA-US-commercial-crude",.75)]})
