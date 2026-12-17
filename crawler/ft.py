"""FT entry point for the November LTC collector and shared news batches.

Run this module directly for LTC's standalone loop. Its files are relative
to the working directory. Import collect() for the project's batch writer.
"""
from datetime import datetime
from pathlib import Path

if __name__ == "__main__" and not __package__:
    from ft_impl.crawler import run_forever

    run_forever()
    raise SystemExit(0)

from .ft_impl import batch, crawler as ltc
from .ft_impl.session import FTSession

crawl = ltc.crawl
run_forever = ltc.run_forever
fetch_full_text = ltc.fetch_full_text

SOURCE = batch.SOURCE
RSS_FEEDS = tuple(url for url, _ in ltc.RSS_FEEDS)
CATEGORY_PAGES = tuple(url.partition("?")[0] for url in RSS_FEEDS)
CATEGORY_PAGE_LIMIT = 5
DISCOVERY_PAGE_LIMIT = 40


def collect(*, start: datetime, end: datetime, known_urls: set[str], limit: int,
            workdir: Path, report: dict, access_probe_urls=(), session_cache=None):
    """Yield LTC-extracted articles for the shared database, within the given window."""
    yield from batch.collect(
        start=start, end=end, known_urls=known_urls, limit=limit, workdir=workdir,
        report=report, access_probe_urls=access_probe_urls, session_cache=session_cache,
        session_factory=FTSession, rss_feeds=RSS_FEEDS, category_pages=CATEGORY_PAGES,
        discovery_page_limit=DISCOVERY_PAGE_LIMIT, category_page_limit=CATEGORY_PAGE_LIMIT,
    )


if __name__ == "__main__":
    run_forever()
