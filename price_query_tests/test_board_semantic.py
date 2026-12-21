"""Receipt safety, append-only reconstruction and no retrospective scoring."""
from datetime import datetime, timezone, timedelta
from importlib.util import find_spec
import json
import unittest
from unittest.mock import patch
from scripts import board_llm as llm
from web.gvs_inbox import ScoreInbox, MonitorError, KIND
from price_query_tests.test_board_llm import oil, ACCEPTED

def wire(rows):
    return json.dumps(dict(kind=KIND,sent=datetime.now(timezone.utc).isoformat(),rows=rows)).encode()

def example():
    task,answer,r=oil()
    return r,dict(r,review=llm.accept(task,answer,ACCEPTED))

class Scores(unittest.TestCase):
    @unittest.skipUnless(find_spec("numpy") and find_spec("xgboost"),"CPU research worker")
    def test_seed_duplicate_needs_archive_candidate_and_stays_historical(self):
        from scripts import board_semantic as s
        task,answer,r=oil(history=True)
        done=dict(r,review=llm.accept(task,answer,ACCEPTED))
        seed=[dict(r,history=False)]
        self.assertFalse(s.attach([],[],[done],set(),seed))
        self.assertFalse(s.attach([],[dict(r,history=False)],[],set(),seed))
        self.assertFalse(s.attach([],[r],[done],set(),[dict(r,source="bbc")]))
        log=[]
        self.assertEqual(s.attach(log,[r],[],set(),seed),[r])
        for _ in range(2):
            self.assertEqual(s.attach(log,[],[done],set(),seed),[done])
        self.assertEqual(len(log),2)
        self.assertTrue(log[-1]["review"]["historical_only"])
        self.assertEqual(s.gv.features([done],"Brent",ACCEPTED,live=True)["n"],0)

    @unittest.skipUnless(find_spec("numpy") and find_spec("xgboost"),"CPU research worker")
    def test_partial_requires_real_ingest_and_prior_check(self):
        from scripts.board_semantic import source_health
        cut=datetime.fromisoformat('2026-12-21T13:45:00+00:00')
        row=dict(name="sina",checked="2026-12-21T13:01:00Z",observed="2026-12-21T13:00:00Z",
                 hold=False,projected=True,status="partial",discovered=16,inserted=4)
        health=lambda *rows:source_health(dict(gvs_health=rows),cut)
        self.assertEqual(len(health(row)),1)
        for change in (dict(hold=True),dict(projected=False),dict(inserted=0),
                       dict(status="complete",discovered=0),dict(observed="2026-12-21T12:45:00Z")):
            self.assertFalse(health(dict(row,**change)))
        failed=dict(row,status="failed",checked="2026-12-21T13:40:00Z")
        self.assertFalse(health(row,failed))
        self.assertEqual(len(health(row,dict(failed,checked="2026-12-21T13:45:01Z"))),1)

    def test_strict_keys_and_signed_clock(self):
        raw,complete=example()
        inbox=ScoreInbox()
        with self.assertRaises(MonitorError):
            inbox.publish(wire([complete]),"unsigned")
        self.assertIsNone(inbox.read())
        with patch("web.gvs_inbox._verify"):
            for bad in ([dict(complete,body="hidden")],[complete,complete]):
                with self.assertRaises(MonitorError):
                    inbox.publish(wire(bad),"sig")
            body=wire([complete])
            at=inbox.publish(body,"sig")
            def row():return json.loads(inbox.read())["rows"][0]
            self.assertEqual(row()["review"]["semantic_available_utc"],at)
            with self.assertRaises(MonitorError):
                inbox.publish(body,"sig")
            inbox.publish(wire([raw]),"sig")
            self.assertEqual(row()["review"]["semantic_available_utc"],at)

    @unittest.skipUnless(find_spec("numpy") and find_spec("xgboost"),"CPU research worker")
    def test_preserve_sealed_prefix(self):
        from scripts import board_semantic as s
        raw,complete=example()
        log=[]
        self.assertFalse(s.attach(log,[raw],[],set()))
        known={raw["key"]}
        s.attach(log,[raw],[],known)
        identity=s.identify([],log)
        for _ in range(2):
            self.assertEqual(s.attach(log,[raw],[complete],known),[complete])
        self.assertEqual(len(log),2)
        self.assertEqual(s.identify([],log[:1]),identity)
        self.assertEqual(s.merged(log[:1]),[raw])
        self.assertEqual(s.merged(log),[complete])
