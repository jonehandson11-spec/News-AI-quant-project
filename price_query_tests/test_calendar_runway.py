import unittest
from datetime import date

from news_price_query.futures import contract_expiry, front_contract
from news_price_query.market_calendars import MARKETS, calendar_for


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


if __name__ == "__main__":
    unittest.main()
