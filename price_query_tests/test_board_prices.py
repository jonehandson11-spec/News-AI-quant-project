"""Clock, delivery, settlement and provider guards. No network or local data required."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import board_prices as p


def dt(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


RECEIPT = dt("2026-12-21T12:33:30") + timedelta(microseconds=8)
A = "Brent"
S = "BZH27.NYM"


def chart(symbol=S, t="2026-12-21T10:00", kind="FUTURE"):
    start = dt(t)
    stamp = [int((start+i*p.H).timestamp()) for i in range(3)]
    mark = dict(symbol=symbol, instrumentType=kind, exchangeName="NYM",
                currency="USD", exchangeTimezoneName="America/New_York",
                dataGranularity="1h", regularMarketTime=stamp[-1]+900)
    q = dict(open=[87, 88.08, 89], close=[88.01, 87.88, 88.10],
             low=[84,83,82], high=[91,91,92],volume=[200,100,10])
    return {"chart":{"result":[{"timestamp":stamp, "meta":mark,"indicators":{"quote":[q]}}]}}


def raw(obj):
    return json.dumps(obj).encode()


class BoardClocks(unittest.TestCase):
    def test_delivery_chosen_at_prediction_origin(self):
        self.assertEqual(len(set(p.ASSETS)), 28)
        a = dt("2026-12-14T10:00")
        self.assertEqual(p.contract(A, a), "BZG27.NYM")
        self.assertEqual(p.contract(A, dt("2026-12-17T22:00")), "BZG27.NYM")
        self.assertEqual(p.contract(A, dt("2026-12-17T23:00")), S)
        self.assertEqual(p.contract("WTI", RECEIPT), "CLG27.NYM")
        self.assertEqual(p.contract("GC=F", RECEIPT), "GCG27.CMX")
        self.assertEqual(p.contract("GC=F", dt("2027-01-04T10:00")), "GCJ27.CMX")
        self.assertEqual(p.contract("XOM", a), "XOM")
        with self.assertRaises(ValueError):
            p.contract("BZ=F", RECEIPT)
        with self.assertRaises(ValueError):
            p.eligible(A, RECEIPT.replace(tzinfo=None))

    def test_full_bars_warmup_and_breaks(self):
        for asset,t in [(A,"2026-12-21T11:00"), ("XOM","2026-12-21T16:30"),
                        ("XOM","2026-07-06T15:30"), ("GLD","2026-12-21T17:30"),
                        ("0883.HK","2026-12-21T05:30"), ("2222.SR","2026-12-20T09:00"),
                        ("ATD.TO","2027-01-04T16:30")]:
            self.assertTrue(p.eligible(asset,dt(t)),(asset,t))
        for asset,t in [(A,"2026-12-21T22:00"), (A,"2026-12-20T22:00"),
                        (A,"2026-12-25T10:00"), ("XOM","2026-12-21T15:30"),
                        ("XOM","2026-12-21T20:30"), ("GLD","2026-12-21T16:30"),
                        ("0883.HK","2026-12-21T04:30"), ("0883.HK","2026-12-24T05:30"),
                        ("2222.SR","2026-12-18T09:00"), ("XOM","2027-01-18T16:30"),
                        ("XOM","2027-11-26T18:30"), ("XOM","2028-01-04T16:30")]:
            self.assertFalse(p.eligible(asset,dt(t)),(asset,t))

    def test_known_at_fetch_close_to_close_and_open_to_close(self):
        result = p._chart(A,S,raw(chart()),RECEIPT)
        self.assertEqual(result,[dict(asset=A,symbol=S,t="2026-12-21T11:00:00Z",
                           target="2026-12-21T12:00:00Z",start=88.01,end=87.88,high=91,low=83,
                           known="2026-12-21T12:33:31Z")])
        for asset, kind, expected in [("XOM","EQUITY",88.08),("GLD","ETF",88.01)]:
            x = chart(asset,"2026-12-18T16:30",kind)
            rows = p._chart(asset,asset,raw(x),RECEIPT)
            self.assertEqual(next(r for r in rows if r["t"]=="2026-12-18T17:30:00Z")["start"],expected)

    def test_invalid_prices_unfinished_future_and_duplicate(self):
        for key,val in (("volume",0),("high",85),("close",87.888),("low",None)):
            d = chart()
            d["chart"]["result"][0]["indicators"]["quote"][0][key][1] = val
            self.assertEqual(p._chart(A,S,raw(d),RECEIPT),[])
        for key,val in (("currency","CAD"),("symbol","BZ=F"),("exchangeName","CME"),
                        ("instrumentType","ETF"),("dataGranularity","5m"),
                        ("regularMarketTime",int(RECEIPT.timestamp())+1)):
            d = chart()
            d["chart"]["result"][0]["meta"][key] = val
            with self.assertRaises(ValueError):
                p._chart(A,S,raw(d),RECEIPT)
        d = chart()
        times = d["chart"]["result"][0]["timestamp"]
        times[1] = times[0]
        with self.assertRaises(ValueError):
            p._chart(A,S,raw(d),RECEIPT)
        d = chart()
        d["chart"]["result"][0]["meta"]["regularMarketTime"] = int(dt("2026-12-21T11:59").timestamp())
        self.assertEqual(p._chart(A,S,raw(d),RECEIPT),[])

    def test_fetch_repeated_and_non_overwrite(self):
        throttle = {}
        with patch.object(p,"_read",return_value=raw(chart())) as pull, patch.object(p,"datetime",wraps=datetime) as clock:
            clock.now.return_value = RECEIPT
            rows,status = p.fetch(RECEIPT,[A],[],throttle=throttle)
            self.assertEqual(status[0]["status"],"complete")
            self.assertEqual(status[0]["n"],1)
            self.assertEqual(p.fetch(RECEIPT,[A],[],throttle=throttle)[0],[])
            self.assertEqual(p.fetch(RECEIPT,[A],rows)[0],[])
            pull.assert_called_once_with(S)

    def test_rate_limit_is_shared_and_persistent(self):
        throttle = {}
        exc = HTTPError("https://example.invalid",429,"busy",{"Retry-After":"90000"},BytesIO())
        with patch.object(p,"_read",side_effect=exc) as pull, patch.object(p,"datetime",wraps=datetime) as clock:
            clock.now.return_value = RECEIPT
            for t in (RECEIPT, RECEIPT+p.H):
                rows,status = p.fetch(t,[A,"WTI"],[],throttle=throttle)
                self.assertEqual(rows,[])
                self.assertEqual([x["status"] for x in status],["held","held"])
            pull.assert_called_once_with(S)
            self.assertEqual(throttle["until"],"2026-12-22T13:33:31Z")


if __name__ == "__main__":
    unittest.main()
