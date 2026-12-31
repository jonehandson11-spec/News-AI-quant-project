import tempfile
import unittest
from datetime import date
from pathlib import Path

from news_price_query.futures import contract_expiry, front_contract
from news_price_query.market_calendars import MARKETS, calendar_for
from news_price_query.price_store import DailyRow, FuturesRollRow, PriceStore
from news_price_query.price_update import _derive_contract_rows


class CalendarRunwayTests(unittest.TestCase):
    def test_front_contract_works_across_new_year(self):
        self.assertEqual([front_contract("BZ", date(2026, 12, 30)), front_contract("BZ", date(2026, 12, 31)),
                          front_contract("CL", date(2026, 12, 31))], ["BZG27", "BZH27", "CLG27"])

    def test_february_brent_stops_before_new_years_eve(self):
        self.assertEqual([contract_expiry("BZG27"), contract_expiry("BZG26"), contract_expiry("BZH27")],
                         [date(2026, 12, 30), date(2025, 12, 30), date(2027, 1, 29)])

    def test_every_market_has_january_2027(self):
        for market in MARKETS:
            self.assertTrue(calendar_for(market).is_trading_day(date(2027, 1, 5)), market)

    def test_rows_and_rolls_from_the_old_expiry_rule_are_replaced(self):
        def row(ticker, day, source):
            return DailyRow(ticker, "NYMEX", "USD", day, 60.85, 60.85, 1.0, source, "2026-01-01T00:00:00Z", "r")

        with tempfile.TemporaryDirectory() as folder:
            store = PriceStore(Path(folder) / "p.sqlite3")
            store.upsert_rows([row("BZ=F", "2025-12-30", "yahoo"), row("BZ=F", "2025-12-31", "yahoo"),
                               row("BZG26.NYM", "2025-12-30", "derived:BZ=F front-month"),
                               row("BZG26.NYM", "2025-12-31", "derived:BZ=F front-month"),
                               row("BZG25.NYM", "2024-12-31", "yahoo")])
            _derive_contract_rows(store, "BZ=F", "BZ", "2026-01-02T00:00:00Z", "r2")
            days = lambda t: [r.date for r in store.rows(t)]
            self.assertEqual([days("BZG26.NYM"), days("BZH26.NYM")], [["2025-12-30"], ["2025-12-31"]])
            self.assertEqual(days("BZG25.NYM"), ["2024-12-31"])  # direct rows are never removed
            store.upsert_rolls([FuturesRollRow("BZ=F", d, "BZG26", "BZH26", "2025-12-30", "m", "r")
                                for d in ("2025-12-31", "2026-01-02")])
            store.delete_rolls_except("BZ=F", "2025-12-01", "2026-01-31", ["2025-12-31"])
            self.assertEqual([r.roll_date for r in store.rolls("BZ=F")], ["2025-12-31"])


if __name__ == "__main__":
    unittest.main()
