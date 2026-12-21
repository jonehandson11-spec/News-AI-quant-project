"""Bounded collection with encrypted archives, URL deduplication and numeric research signals."""
from __future__ import annotations

import gzip
import json
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from crawler import bbc, sina
from scripts.crawl_daily import normalize
from scripts.relay_history import capture_history

ROOT = Path(__file__).resolve().parents[1]
LABEL = b"news-relay-v1"
FEEDS = {"sina": (sina.collect, "新浪财经", 42), "bbc": (bbc.collect, "BBC News", 16)}


def stamp(t):
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def seal(rows):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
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
    # Keep errors and locations private. Share backoff across jobs on this source.
    errors = " ".join(str(entry.get("reason", "")) for entry in report.get("errors", []))
    text = (str(report.get("reason", "")) + " " + errors).lower()
    limited = report.get("stopped") or any(token in text for token in ("403", "429", "rate limit", "access denied", "robots.txt"))
    stats = {"hold": bool(limited), "at": stamp(datetime.now(timezone.utc)), "status": report.get("status", "failed"), "rows": len(rows),
             "counts": report.get("counts", {}), "error": report.get("error")}
    return rows, stats


def pair(name, end, urls, previous):
    state = previous.get("history_state", {}).get(name, {})
    until = previous.get("hold", {}).get(name)
    if until and until > stamp(end):
        return [], {"status":"backoff", "rows":0}, [], {"status":"backoff","rows":0}, state, until
    live, stats = capture(name, end, urls)
    past, history = [], dict(status="not_due", rows=0)
    if stats.get("hold"):
        until = stamp(end + timedelta(hours=3))
    last = previous.get("history_checked", {}).get(name)
    if not until or until <= stamp(end):
        until = None
        if not last or last <= stamp(end - timedelta(minutes=55)):
            try:
                past, history, state = capture_history(name, end - timedelta(hours=8), dict(state), 10)
                if history.get("error") in {"http_403","http_401","http_429","robots_denied"}:
                    until = state.get("not_before")
            except Exception as exc:
                history = {"status":"failed", "error":type(exc).__name__, "rows":0}
    return live, stats, past, history, state, until


def review_batch(directory, batch, selected):
    """Keep the original in cloud storage. Only send the relevant subset."""
    batch["review_n"] = len(selected)
    if not selected:
        return
    if len(selected) == batch["n"]:
        batch["review_sha256"] = batch["sha256"]
        return
    pack = dict(version=2,live=[],history=[])
    for lane,row in selected:
        pack[lane].append(row)
    payload = seal(pack)
    digest = sha256(payload).hexdigest()
    (directory / (digest + ".bin")).write_bytes(payload)
    batch["review_sha256"] = digest


def main():
    directory = ROOT / "relay"
    directory.mkdir(exist_ok=True)
    pointer = directory / "index.json"
    old = json.loads(pointer.read_bytes()) if pointer.exists() else {}
    end = datetime.now(timezone.utc)
    urls = {k:v for k,v in old.get("urls", {}).items() if v > stamp(end - timedelta(hours=12))}
    batches = [b for b in old.get("batches", []) if b["at"] > stamp(end - timedelta(days=7))]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {k:pool.submit(pair, k, end, urls, old) for k in FEEDS}
        results = {k:f.result() for k,f in futures.items()}
    at = stamp(datetime.now(timezone.utc))
    live = [r for v in results.values() for r in v[0]]
    history = [r for v in results.values() for r in v[2]]
    rows = live + history
    if len(live)>58 or len(history)>20:
        raise ValueError("unexpected batch size")
    if rows:
        payload = seal(dict(version=2, live=live, history=history))
        digest = sha256(payload).hexdigest()
        (directory / (digest + ".bin")).write_bytes(payload)
        batches.append(dict(at=at, sha256=digest, n=len(rows), live=len(live), history=len(history)))
        urls.update({r["url"]:at for r in live})
    stats = {k:v[1] for k,v in results.items()}
    hist = {k:v[3] for k,v in results.items()}
    last = dict(old.get("history_checked", {}))
    last.update({k:at for k,r in hist.items() if r.get("status") not in ("not_due","backoff")})
    # Compute text signals in this runner. The news archive stays encrypted.
    # A projection failure must never drop an encrypted collection.
    from scripts import board_news
    signals = []
    feature_status = "complete"
    try:
        recent = board_news.merge(old.get("board_features", []), live, history, datetime.now(timezone.utc))
        used = 0
        for r in sorted(recent, key=lambda x:x["received"], reverse=True):
            board_news.validate(r)
            used += len(json.dumps(r))
            if used > 940000 or r["received"] < stamp(end-timedelta(days=3)):
                break
            signals.append(r)
    except Exception as exc:
        print("Signal projection failed", type(exc).__name__)
        signals = []
        feature_status = "failed"
    # Preserve the frozen eligibility test even if the private reader is
    # temporarily offline. No anonymous rule sign can count as a review.
    from scripts import board_gvs04 as gv, board_issuer as issuer
    gvs_ok = feature_status == "complete"
    previous = old.get("gvs_candidates", [])
    current = {(r["kind"],r["key"]):r for r in previous}
    editions = {r["key"]:r for r in signals}
    selected = []
    issuer_pairs=set()
    for i,row in enumerate(rows):
        try:
            local = board_news._record(row,False,datetime.now(timezone.utc))
            x = editions[local["key"]]
            # Match the private reader's publication clock, including BBC
            # timestamps that were rounded upward to an integral second.
            if local["published"] != x["published"]:
                raise ValueError("Inconsistent edition publication time")
            entries = gv.classify(x["source"],row["title"],row["content"],x["published"],
                                  x["received"],x["key"],x["history"],revision=x["revision"],captured=x["captured"])
            company=issuer.classify(x)
            issuer_pairs.update((v["asset"],v["key"]) for v in company)
            if entries or company:
                selected.append(("live" if i<len(live) else "history",row))
            for entry in entries:
                current.setdefault((entry["kind"],entry["key"]),entry)
        except (KeyError,ValueError,TypeError):
            gvs_ok = False
    candidates = []
    length = 0
    for entry in sorted(current.values(),key=lambda x:x["received"],reverse=True):
        if entry["received"]<stamp(end-timedelta(days=3)):
            break
        gv.validate(entry)
        length += len(json.dumps(entry))
        if length>680000:
            gvs_ok = gvs_ok and entry["received"]<stamp(end-timedelta(hours=6))
            break
        candidates.append(entry)
    print("GVS 04 candidates in relay",len(candidates),"complete projection",gvs_ok)
    if rows:
        if gvs_ok:
            review_batch(directory,batches[-1],selected)
            batches[-1]["issuer_v"]=issuer.VERSION
            batches[-1]["issuer_pairs"]=len(issuer_pairs)
        else:
            batches[-1]["review_hold"] = True
    checks = {name:[s for s in old.get("board_checks", {}).get(name, [])
                   if stamp(end-timedelta(hours=3)) <= s <= at] for name in FEEDS}
    checked = board_news._stamp(datetime.now(timezone.utc))
    # Mirror tri_forward.poll separately from the rule-only experiment.
    # Preserve every attempt including failures so a later failed observation
    # before the cutoff can never be hidden by an earlier success.
    health=[p for p in old.get("gvs_health",[]) if p["checked"]>=stamp(end-timedelta(hours=3))]
    prior_keys={r["key"] for r in old.get("board_features",[])}
    for name in FEEDS:
        source=stats[name]
        inserted=sum(r["source"]==name and not r["history"] and r["key"] not in prior_keys for r in signals)
        health.append(dict(name=name,checked=checked,observed=source.get("at",at),
                           issuer_v=issuer.VERSION if gvs_ok else None,
                           status=source["status"],hold=bool(source.get("hold")),projected=gvs_ok,
                           discovered=source.get("counts",{}).get("discovered",0),inserted=inserted))
        if feature_status == "complete" and stats[name]["status"] == "complete" and not stats[name].get("hold"):
            checks[name].append(checked)
    pointer.write_text(json.dumps(dict(version=2, at=at, feeds=stats, batches=batches, urls=urls, history=hist,
                                  board_checks=checks,
                                  gvs_candidates=candidates,gvs_ok=gvs_ok,gvs_health=health,
                                  board_features=signals, board_status=feature_status,
                                  history_state={k:v[4] for k,v in results.items()}, history_checked=last,
                                  hold={k:v[5] for k,v in results.items()}),
                                 sort_keys=True, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"live":stats, "history":hist}))
    if feature_status == "failed" or any(v["status"] == "failed" for v in [*stats.values(), *hist.values()]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
