-- Selected core table definitions from tri_history.sqlite3. No rows, credentials, views, or production jobs.
-- For inspection and empty local examples only. This is not a complete migration or raw database.
PRAGMA foreign_keys = ON;

CREATE TABLE news (
 article_id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
 publish_time TEXT NOT NULL, crawl_time TEXT NOT NULL, url TEXT UNIQUE NOT NULL, language TEXT NOT NULL,
 CHECK (publish_time<=crawl_time AND length(trim(content))>0)
);

CREATE TABLE provenance (
 article_id TEXT PRIMARY KEY REFERENCES news(article_id), origin TEXT NOT NULL,
 original_id TEXT NOT NULL, text_hash TEXT NOT NULL UNIQUE, clock_basis TEXT NOT NULL
);

CREATE TABLE progress (
 job TEXT PRIMARY KEY, cursor TEXT, status TEXT NOT NULL, pages INTEGER NOT NULL DEFAULT 0,
 blocked_until TEXT, updated TEXT NOT NULL, last_request REAL, reason TEXT
);

CREATE TABLE page_log (
 job TEXT, page_key TEXT, fetched_utc TEXT, seen INTEGER, added INTEGER, evidence_sha256 TEXT,
 PRIMARY KEY(job,page_key)
);

CREATE TABLE cloud_history_receipts(
  receipt_id TEXT PRIMARY KEY,article_id TEXT NOT NULL,source TEXT NOT NULL,
  published_at TEXT NOT NULL,captured_at TEXT NOT NULL,received_at TEXT NOT NULL,
  updated_at TEXT,content_hash TEXT NOT NULL,decision TEXT NOT NULL,
  CHECK(published_at<=captured_at AND captured_at<=received_at),
  CHECK(updated_at IS NULL OR (published_at<=updated_at AND updated_at<=captured_at))
);

CREATE TABLE cloud_history_revisions(
  receipt_id TEXT PRIMARY KEY REFERENCES cloud_history_receipts(receipt_id),
  url TEXT NOT NULL,title TEXT NOT NULL,content TEXT NOT NULL,language TEXT NOT NULL
);
