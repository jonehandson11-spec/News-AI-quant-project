from unittest import TestCase
from unittest.mock import patch
from scripts import board_transition
from web import board_carry

class Carry(TestCase):
    def setUp(self):
        self.issue=dict(asset="GC=F",contract="GCG27.CMX",t=board_carry.TIMES[0],target=board_carry.TIMES[1])
        self.bar=dict(asset="GC=F",symbol="GCG27.CMX",t=self.issue["t"],target=self.issue["target"],
                      start=100,end=101,known="2026-12-21T13:16:00Z")

    def test_only_a_matching_completed_close_can_release(self):
        def match(bar,clock="2026-12-21T13:17:00Z"):
            return board_carry.pair([self.issue],[bar],clock)
        self.assertFalse(match(self.bar,self.issue["target"]))
        for key,value in (("t","2026-12-21T11:00:00Z"),("end",0),("symbol","GC=F"),
                          ("known",self.issue["t"]),("asset","WTI")):
            self.assertFalse(match({**self.bar,key:value}))
        self.assertAlmostEqual(match(self.bar)[0]["actual"],1.)
        self.issue["contract"]=None
        self.assertFalse(match(self.bar))
        self.assertTrue(match(dict(self.bar,symbol="GC=F")))

    def test_empty_env_never_contacts_external_service(self):
        with patch.dict(board_carry.os.environ,{},clear=True),patch.object(board_carry,"urlopen") as fetch:
            self.assertEqual(board_carry.release(),[])
            fetch.assert_not_called()

    def test_completed_transition_cannot_be_replaced(self):
        state={"transition":dict(bars=[],rows=[{}]*8)}
        with patch.object(board_transition,"urlopen") as fetch:
            board_transition.collect(state,None)
            fetch.assert_not_called()
