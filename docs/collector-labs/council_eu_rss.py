#!/usr/bin/env python3
"""Read one official Council RSS snapshot; emit only attributed oil-policy candidates."""
import argparse, hashlib, json, re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from xml.etree import ElementTree as ET

FEED = "https://www.consilium.europa.eu/en/rss/pressreleases.ashx"
HOST = "www.consilium.europa.eu"
PREFIX = "/en/press/press-releases/"
UPDATED = "{http://www.w3.org/2005/Atom}updated"
ATTRIBUTION = "Council of the European Union"
CAP = 1024 * 1024
POLICY = re.compile(r"\b(?:sanctions?|price cap|restrictive measures|embargo|shipping|"
                    r"imports?|exports?|suppl(?:y|ies)|regulation|market|security)\b", re.I)
TARGETED = re.compile(r"\brussia(?:n|[’']s)?\b", re.I)
SANCTIONS = re.compile(r"\b(?:sanctions?|restrictive measures|embargo|price cap)\b", re.I)
OIL = re.compile(r"\b(?:oil|crude|petroleum|refin(?:ery|ing)|shadow fleet|fuel oil)\b", re.I)

def parse_time(value):
    try:
        try:
            t = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            t = parsedate_to_datetime(value.strip())
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None

def iso(value):
    return value.isoformat().replace("+00:00", "Z") if value is not None else None

def press_url(url):
    try:
        u = urlsplit(url.strip())
    except ValueError:
        return None
    if u.scheme != "https" or u.netloc.lower() != HOST or not u.path.startswith(PREFIX):
        return None
    return urlunsplit(("https", HOST, u.path, "", ""))

class SameHost(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if newurl != FEED:
            raise ValueError("unexpected RSS redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch():
    req = Request(FEED, headers={"User-Agent":"NewsToMarketResearch/0.1 (public RSS reader)",
                                 "Accept":"application/rss+xml, application/xml, text/xml"})
    with build_opener(SameHost()).open(req, timeout=15) as resp:
        if resp.url != FEED:
            raise ValueError("unexpected RSS destination")
        payload = resp.read(CAP + 1)
    return payload, datetime.now(timezone.utc)

def parse(payload, received, *, cutoff=None, max_age_hours=24, archive=False):
    """Receipt is never copied from RSS. GUID identifies an item; revision clock is not publish time."""
    if len(payload) > CAP:
        raise ValueError("feed exceeds size limit")
    if b"<!DOCTYPE" in payload.upper() or b"<!ENTITY" in payload.upper():
        raise ValueError("external declarations are not allowed")
    if received is None or received.tzinfo is None or (cutoff is not None and cutoff.tzinfo is None):
        raise ValueError("use timezone-aware receipt and cutoff")
    tree = ET.fromstring(payload.decode("utf-8-sig"))
    channel = tree.find("channel")
    if tree.tag != "rss" or channel is None or "Council" not in channel.findtext("title", ""):
        raise ValueError("unexpected RSS schema")
    candidates = {}
    counts = dict(items=0, non_oil=0, missing_required=0, duplicates=0)
    for it in channel.findall("item"):
        counts["items"] += 1
        title = " ".join(it.findtext("title", "").split())
        link = press_url(it.findtext("link", ""))
        guid = it.findtext("guid", "").strip()
        if not title or not link or not re.fullmatch(r"[0-9]{1,16}", guid):
            counts["missing_required"] += 1
            continue
        description = it.findtext("description", "")
        context = " ".join((title,description,*[k.text or "" for k in it.findall("category")]))
        direct = bool(OIL.search(context) and POLICY.search(context))
        review = bool(TARGETED.search(title) and SANCTIONS.search(title))
        if not (direct or review):
            counts["non_oil"] += 1
            continue
        published = parse_time(it.findtext("pubDate"))
        updated = parse_time(it.findtext(UPDATED))
        feed_clock = updated or published
        version = hashlib.sha256(json.dumps([title,link,description,iso(published),iso(updated)],ensure_ascii=True).encode()).hexdigest()
        if archive:
            status = "archive_only"
        elif not feed_clock or feed_clock > received:
            status = "unknown_or_future_source_timestamp"
        elif received - feed_clock > timedelta(hours=max_age_hours):
            status = "stale_at_receipt"
        elif cutoff is not None and received > cutoff:
            status = "after_cutoff"
        else:
            status = "timely_rss_candidate"
        row = dict(id="council_eu:"+guid, version=version, source=ATTRIBUTION, source_feed=FEED,
                   title=title, link=link, published_at=iso(published), feed_revision_at=iso(updated),
                   received_at=None if archive else iso(received), status=status,
                   match="oil_policy" if direct else "review_russian_sanctions",
                   gvs_policy="unconfirmed_market_impact", auto_model_eligible=False)
        if guid in candidates:
            counts["duplicates"] += 1
            previous = candidates[guid]
            if (previous["feed_revision_at"] or previous["published_at"] or "") >= (iso(feed_clock) or ""):
                continue
        candidates[guid] = row
    events = sorted(candidates.values(), key=lambda row: row["id"])
    return dict(counts=counts | {"oil_policy_candidates":sum(r["match"]=="oil_policy" for r in events),
                                "review_candidates":sum(r["match"]=="review_russian_sanctions" for r in events),
                                "timely_rss_candidates":sum(r["status"]=="timely_rss_candidate" for r in events)},
                articles=events, cutoff=iso(cutoff),
                policy="RSS candidates only. Review-only Russian sanctions must not be used as automatic oil signals. Preserve earliest actual observation per version; never infer publication from updated or physical oil-flow effects from policy text.")

def cli_time(value):
    out = parse_time(value)
    if out is None:
        raise argparse.ArgumentTypeError("provide a timezone-aware ISO timestamp")
    return out

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file",type=Path,help="read an archive sample only; never records an actual receipt")
    parser.add_argument("--cutoff",type=cli_time)
    parser.add_argument("--max-age-hours",type=int,default=24)
    args=parser.parse_args()
    if args.max_age_hours < 1:
        parser.error("--max-age-hours must be positive")
    data, received = (args.file.read_bytes(),datetime.now(timezone.utc)) if args.file else fetch()
    print(json.dumps(parse(data,received,cutoff=args.cutoff,max_age_hours=args.max_age_hours,archive=bool(args.file)),
                     ensure_ascii=False,indent=2))

if __name__ == "__main__":
    main()
