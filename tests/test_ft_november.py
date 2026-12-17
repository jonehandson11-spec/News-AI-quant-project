"""Offline contract checks for the November collector and the project adapter."""
import contextlib
import io
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from crawler import ft
from crawler.ft_impl import crawler as ltc
from crawler.ft_impl.parsing import parse_article


URL = "https://www.ft.com/content/11111111-2222-3333-4444-555555555555"


class NovemberFTTests(unittest.TestCase):
    def test_entry_points_and_feed_list_match_ltc(self):
        self.assertIs(ft.crawl, ltc.crawl)
        self.assertIs(ft.run_forever, ltc.run_forever)
        self.assertIs(ft.fetch_full_text, ltc.fetch_full_text)
        self.assertEqual(ft.RSS_FEEDS, tuple(url for url, _ in ltc.RSS_FEEDS))
        self.assertEqual(len(ft.RSS_FEEDS), 13)

    def test_shared_parser_uses_ltc_without_another_request(self):
        html = ('<h1>Test title</h1>'
                '<time itemprop="datePublished" datetime="2026-10-01T04:05:06Z"></time>'
                '<div class="article__content-body"><p>Visible story</p>'
                '<p hidden>Hidden text</p></div>')
        prose = "A fictional story about railway timetables. " * 22
        with (patch.object(ltc.requests, "Session", side_effect=AssertionError),
              patch.object(ltc, "fetch_full_text", wraps=ltc.fetch_full_text) as fetch,
              patch.object(ltc.trafilatura, "extract", return_value=prose) as extract):
            result = parse_article(html, URL)
        fetch.assert_called_once()
        extract.assert_called_once()
        self.assertNotIn("Hidden text", extract.call_args.args[0])
        self.assertEqual(result["content"], prose.strip())
        self.assertEqual(result["published"].isoformat(), "2026-10-01T04:05:06+00:00")

    def test_original_single_run_inserts_once_and_skips_known_urls(self):
        item = dict(title="Synthetic story", url=URL, publish_time="2026-10-01 12:05:06",
                    source_website="Financial Times")
        with tempfile.TemporaryDirectory() as folder:
            db = str(Path(folder) / "test.sqlite3")
            init = ltc.init_db
            with (patch.object(ltc, "init_db", side_effect=lambda: init(db)),
                  patch.object(ltc.requests, "Session"),
                  patch.object(ltc, "build_headers", return_value={}),
                  patch.object(ltc, "warn_if_cookie_missing"),
                  patch.object(ltc, "collect_feed_items", return_value=[item]),
                  patch.object(ltc, "fetch_full_text", return_value="Story. " * 100) as fetch,
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(ft.crawl(), 1)
                self.assertEqual(ft.crawl(), 0)
            fetch.assert_called_once()
            with contextlib.closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT url FROM articles").fetchall(), [(URL,)])
