from datetime import timedelta
from importlib.util import find_spec
import json
import unittest
from unittest.mock import patch

from scripts import board_prices
from price_query_tests.test_board_models import T, bar, H, stamp

AVAILABLE = all(find_spec(name) is not None for name in ("numpy", "xgboost", "sklearn"))
if AVAILABLE:
    from scripts import board_engine as e


@unittest.skipUnless(AVAILABLE, "uses the cloud runner's CPU environment")
class CloudCycle(unittest.TestCase):
    def issue(self):
        assets = ["Brent","WTI","GC=F"]
        state = dict(bars=[bar(a,T-2*H) for a in assets],seals={},settled=[])
        at=T-timedelta(minutes=11)
        feeds=[dict(name="sina",at=stamp(T-timedelta(minutes=12)),status="complete")]
        with patch.object(e,"now",return_value=at):
            self.assertEqual(e.seal(state,[],feeds,at,{"sina":[stamp(T-timedelta(minutes=23))]}),"sealed")
            self.assertEqual(e.seal(state,[],feeds,at),"outside_window")
        self.assertEqual(state["seals"][stamp(T)]["mask"],"sina")
        self.assertEqual(state["seals"][stamp(T)]["n"],6)
        self.assertNotIn("pooled_xgb",e.encode(state).decode())
        return json.loads(e.encode(state))

    def test_partial_settlement_survives_restarts(self):
        state=self.issue()
        when=T+2*H
        self.assertEqual(e.settle(state,[],when,stamp(T-timedelta(minutes=10))),0)
        for a in ("Brent","WTI","GC=F"):
            state["bars"].append(bar(a,T,known=when))
            state=json.loads(e.encode(state))
            self.assertEqual(e.settle(state,[],when,stamp(when)),2)
            self.assertEqual(e.settle(state,[],when,stamp(when)),0)
        self.assertEqual(len(state["settled"]),6)
        self.assertFalse(state["seals"])
        e.audit_settled(state["settled"],stamp(when))

    def test_late_commit_and_changed_inputs_never_score(self):
        for late in (False,True):
            state=self.issue()
            if not late:
                state["bars"][0]["end"]+=1
            state["bars"].append(bar("WTI",T))
            self.assertEqual(e.settle(state,[],T+2*H,stamp(T if late else T-timedelta(minutes=9))),0)
            self.assertIn("problem",state["seals"][stamp(T)])

    def test_no_late_backfill(self):
        with patch.object(e,"now",return_value=T):
            state=dict(bars=[bar("GC=F",T-2*H)],seals={},settled=[])
            self.assertEqual(e.seal(state,[],[],T-timedelta(seconds=4)),"missed")
            self.assertFalse(state["seals"])


class Throttling(unittest.TestCase):
    def test_prior_hour_retry_does_not_consume_new_target(self):
        throttle={}
        with patch.object(board_prices,"_read",side_effect=TimeoutError) as get:
            for minute in [6,7,17,18]:
                board_prices.fetch(T+timedelta(minutes=minute),["Brent"],[],throttle=throttle)
            self.assertEqual(get.call_count,2)
