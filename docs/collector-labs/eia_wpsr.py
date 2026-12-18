#!/usr/bin/env python3
"""Independent Past and Live collection for EIA Weekly Petroleum Status Report releases."""
import argparse, datetime as dt, hashlib, json, re, sys
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

UTC = dt.timezone.utc
ARCHIVE = 'https://www.eia.gov/petroleum/supply/weekly/archive/'
LIVE = 'https://ir.eia.gov/wpsr/summary.txt'
MAX_BYTES = 262144
WEEK = re.compile(r'\bfor the week ending ([A-Za-z]+ \d{1,2}, \d{4})\b',re.I)
STOCK = re.compile(r'(?:U\.S\.\s*)?commercial crude oil inventories\s*\(\s*excluding\s+'
    r'(?:the\s+)?Strategic Petroleum Reserve\s*\)\s+(increased|decreased|rose|fell|declined)\s+'
    r'([\d,.]+)\s+(?:million\s+)?barrels\s+to\s+([\d,.]+)\s+million barrels',re.I)
SOURCE = 'U.S. Energy Information Administration, Weekly Petroleum Status Report'

def iso(d):
    return d.isoformat().replace('+00:00','Z') if d is not None else None

def at(value):
    try:
        d=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
        if d.tzinfo is None: raise ValueError
        return d.astimezone(UTC)
    except ValueError as exc:
        raise argparse.ArgumentTypeError('use a timezone-aware ISO time') from exc

def archive_url(release_day):
    return ARCHIVE+release_day.strftime('%Y/%Y_%m_%d/')+'download/summary.txt'

class RestrictedRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,destination):
        u=urlsplit(destination)
        if (req.full_url!=LIVE or u.scheme!='https' or u.netloc!='ir.eia.gov'
            or u.path!='/secure/wpsr/summary.txt'):
            raise ValueError('unexpected redirect')
        return super().redirect_request(req,fp,code,msg,headers,destination)

def get(source_url):
    u=urlsplit(source_url)
    if source_url!=LIVE and (u.scheme!='https' or u.netloc!='www.eia.gov' or
        not re.fullmatch(r'/petroleum/supply/weekly/archive/\d{4}/\d{4}_\d{2}_\d{2}/download/summary\.txt',u.path)
        or u.query or u.fragment):
        raise ValueError('unexpected EIA endpoint')
    req=Request(source_url,headers={'User-Agent':'NewsToMarketResearch/0.1 (weekly release reader)',
                                    'Accept':'text/plain'})
    with build_opener(RestrictedRedirect()).open(req,timeout=15) as page:
        blob=page.read(MAX_BYTES+1)
    if len(blob)>MAX_BYTES: raise ValueError('response too large')
    return blob,dt.datetime.now(UTC)

def values(blob):
    s=' '.join(blob.decode('utf-8-sig',errors='strict').split())
    w=WEEK.search(s); x=STOCK.search(s)
    if not w or not x: raise ValueError('EIA stock summary schema changed')
    week=dt.datetime.strptime(w.group(1).title(),'%B %d, %Y').date()
    # Do not silently interpret unlabelled units. The weekly summaries report changes in million barrels.
    if not re.search(r'\b'+re.escape(x.group(2))+r'\s+million barrels\b',x.group(0)):
        raise ValueError('stock change units not in million barrels')
    direction=Decimal(1) if x.group(1).lower() in ('increased','rose') else Decimal(-1)
    return week,direction*Decimal(x.group(2).replace(',','')),Decimal(x.group(3).replace(',',''))

def record(lane,blob,fetched,release_day,week_expected=None,release_at=None,cutoff=None):
    if lane not in ('past','live') or fetched.tzinfo is None:
        raise ValueError('invalid lane or fetch clock')
    week,actual,level=values(blob)
    if not 2 <= (release_day-week).days <= 14:
        raise ValueError('publication date and reporting week do not agree')
    if lane=='past':
        if week_expected is not None or release_at is not None or cutoff is not None:
            raise ValueError('no live time inputs on archive lane')
        status='historical_only'
    else:
        if not (release_at and release_at.tzinfo and cutoff and cutoff.tzinfo and week_expected):
            raise ValueError('live requires official release timestamp, week, and model cutoff')
        if week!=week_expected: raise ValueError('response is not the expected reporting week')
        if fetched<release_at: raise ValueError('response observed before configured official release')
        status='verified_before_cutoff' if fetched<=cutoff else 'after_cutoff'
    source_url=archive_url(release_day) if lane=='past' else LIVE
    return dict(lane=lane,event_id='eia:wpsr:'+str(week),source=SOURCE,source_url=source_url,
      content_sha256=hashlib.sha256(blob).hexdigest(),week_ending=str(week),
      official_release_date=str(release_day),scheduled_release_utc=iso(release_at),
      archive_retrieved_utc=iso(fetched) if lane=='past' else None,
      actual_receipt_utc=iso(fetched) if lane=='live' else None,forecast_cutoff_utc=iso(cutoff),
      commercial_crude_change_million_barrels=float(actual),
      commercial_crude_level_million_barrels=float(level),
      expected_change_million_barrels=None,surprise_million_barrels=None,
      status=status,auto_model_eligible=False)

def past(release_day,fetch=get):
    blob,t=fetch(archive_url(release_day))
    return record('past',blob,t,release_day)

def live(week,release_at,cutoff,fetch=get,now=lambda:dt.datetime.now(UTC)):
    if now()<release_at: raise ValueError('do not poll before the official release')
    blob,t=fetch(LIVE)
    return record('live',blob,t,release_at.astimezone(UTC).date(),week,release_at,cutoff)

def main():
    a=argparse.ArgumentParser(description=__doc__)
    sp=a.add_subparsers(dest='lane',required=True)
    p=sp.add_parser('past')
    p.add_argument('--release-date',type=dt.date.fromisoformat,required=True)
    l=sp.add_parser('live')
    l.add_argument('--week-ending',type=dt.date.fromisoformat,required=True)
    l.add_argument('--release-at',type=at,required=True)
    l.add_argument('--cutoff',type=at,required=True)
    args=a.parse_args()
    try:
        data=past(args.release_date) if args.lane=='past' else live(args.week_ending,args.release_at,args.cutoff)
        print(json.dumps(data,ensure_ascii=False,indent=2))
    except HTTPError as exc:
        print(f'EIA HTTP {exc.code}; no retry.',file=sys.stderr); sys.exit(2)
    except URLError:
        print('EIA network error; no retry.',file=sys.stderr); sys.exit(2)
    except (ValueError,UnicodeError):
        print('Invalid EIA response, schedule or source clock; no record written.',file=sys.stderr); sys.exit(2)

if __name__=='__main__':main()
