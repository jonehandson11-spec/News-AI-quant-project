"""Bounded public-feed collection. Only URL deduplication data and encrypted batches leave the runner."""
from __future__ import annotations

import gzip
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from crawler import bbc, sina
from scripts.crawl_daily import normalize

ROOT = Path(__file__).resolve().parents[1]
LABEL = b"news-relay-v1"
FEEDS = {"sina": (sina.collect, "新浪财经", 42), "bbc": (bbc.collect, "BBC News", 16)}


def stamp(t):
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def seal(rows):
    key = serialization.load_pem_public_key((ROOT / "scripts/relay_recipient.pem").read_bytes())
    raw = gzip.compress(json.dumps(rows, ensure_ascii=False).encode())
    secret, nonce = AESGCM.generate_key(bit_length=256), os.urandom(12)
    header = key.encrypt(secret, padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), LABEL))
    return header + nonce + AESGCM(secret).encrypt(nonce, raw, LABEL)


def capture(name, end, urls, limit=None):
    collect, source, cap = FEEDS[name]
    start = end - timedelta(hours=8)
    report, rows = {}, []
    try:
        with tempfile.TemporaryDirectory() as work:
            for candidate in collect(start=start, end=end, known_urls=set(urls), limit=limit or cap,
                                     workdir=Path(work), report=report):
                try:
                    record = normalize(candidate, source, start, end)
                    row = {k: record[k] for k in ("url", "title", "content")}
                    if row["url"] in urls or len(row["url"]) > 2048 or len(row["content"]) > 200000:
                        continue
                    for k in ("publish_time", "crawl_time"):
                        row[k] = stamp(datetime.fromisoformat(record[k].replace("Z", "+00:00")))
                    rows.append(dict(row, source=name))
                except (KeyError, TypeError, ValueError):
                    report["status"] = "partial"
    except Exception as exc:
        report["status"] = "partial" if rows else "failed"
        report["error"] = type(exc).__name__
    stats = {"status": report.get("status", "failed"), "rows": len(rows),
             "counts": report.get("counts", {}), "error": report.get("error")}
    return rows, stats


def main():
    directory = ROOT / "relay"
    directory.mkdir(exist_ok=True)
    pointer = directory / "index.json"
    old = json.loads(pointer.read_bytes()) if pointer.exists() else {}
    end = datetime.now(timezone.utc)
    urls = {k:v for k,v in old.get("urls", {}).items() if v > stamp(end - timedelta(hours=12))}
    batches = [b for b in old.get("batches", []) if b["at"] > stamp(end - timedelta(days=7))]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {k:pool.submit(capture, k, end, urls) for k in FEEDS}
        results = {k:f.result() for k,f in futures.items()}
    at = stamp(datetime.now(timezone.utc))
    rows = [r for batch, _ in results.values() for r in batch]
    if rows:
        payload = seal(rows)
        digest = sha256(payload).hexdigest()
        (directory / (digest + ".bin")).write_bytes(payload)
        batches.append(dict(at=at, sha256=digest, n=len(rows)))
        urls.update({r["url"]:at for r in rows})
    stats = {k:s for k,(_,s) in results.items()}
    pointer.write_text(json.dumps(dict(version=1, at=at, feeds=stats, batches=batches, urls=urls),
                                 sort_keys=True, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(stats))
    if any(v["status"] == "failed" for v in stats.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
