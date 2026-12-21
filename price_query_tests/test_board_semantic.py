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
