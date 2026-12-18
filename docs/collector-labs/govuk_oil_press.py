#!/usr/bin/env python3
"""Read GOV.UK oil-policy press releases via its public Search API in separate lanes."""
import argparse, datetime as dt, email.utils, hashlib, json, re, sqlite3, sys
from pathlib import Path
from contextlib import closing
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

API = 'https://www.gov.uk/api/search.json'
ATTR = 'GOV.UK, Open Government Licence v3.0 unless otherwise stated'
UTC = dt.timezone.utc
PAGE = 50
LIMIT = 2 * 1024 * 1024
FIELDS = 'link,title,description,public_timestamp,format'
ORG = 'foreign-commonwealth-development-office'
TOPIC = re.compile(r'\b(?:shadow fleet|oil price cap|crude oil|russian oil|oil exports?|oil revenues?|oil tankers?|oil refiner(?:y|ies)|petroleum products)\b',re.I)
POLICY = re.compile(r'\b(?:sanctions?|price cap|restrictive measures|restriction|ban|embargo|target(?:s|ed|ing)?|crackdown)\b',re.I)
QUERY = ('shadow fleet','oil price cap')

def timestamp(s):
    if not isinstance(s,str): return None
    try:
        try: d=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
        except ValueError: d=email.utils.parsedate_to_datetime(s)
        return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError,TypeError,OverflowError,AttributeError): return None

def iso(d):
    return d.isoformat().replace('+00:00','Z') if d is not None else None

def query_url(q,start,begin,end):
    return API+'?'+urlencode({'q':q,'start':start,'count':PAGE,'order':'-public_timestamp',
        'filter_format':'press_release','filter_organisations':ORG,'fields':FIELDS,
        'filter_public_timestamp':f'from:{begin},to:{end}'})

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('Search API redirect is not accepted')

def fetch(url):
    u=urlsplit(url)
    if (u.scheme,u.netloc,u.path)!=('https','www.gov.uk','/api/search.json'):
        raise ValueError('non-GOV.UK endpoint')
    req=Request(url,headers={'User-Agent':'NewsToMarketResearch/0.1 (public Search API)',
                             'Accept':'application/json'})
    with build_opener(NoRedirect()).open(req,timeout=15) as page:
        blob=page.read(LIMIT+1)
    if len(blob)>LIMIT: raise ValueError('response exceeds limit')
    data=json.loads(blob)
    if not isinstance(data.get('results'),list) or not isinstance(data.get('total'),int):
        raise ValueError('unexpected search schema')
    return data,dt.datetime.now(UTC)

def item(row,lane,receipt,begin,end,cutoff=None):
    if lane not in ('past','live'): raise ValueError('unknown lane')
    url=row.get('link','')
    title=row.get('title','')
    desc=row.get('description') or ''
    stamp=timestamp(row.get('public_timestamp'))
    if (not isinstance(url,str) or not re.fullmatch(r'/government/news/[a-z0-9][a-z0-9-]*',url)
        or row.get('format')!='press_release' or not isinstance(title,str) or not isinstance(desc,str)
        or not stamp or not begin<=stamp.date()<=end):
        return None
    context=' '.join((title,desc))
    if not (TOPIC.search(context) and POLICY.search(context)):
        return None
    version=hashlib.sha256(json.dumps([title,desc,iso(stamp)],ensure_ascii=True).encode()).hexdigest()
    if lane=='past':
        status='historical_only'
    elif receipt is None or stamp>receipt:
        status='source_clock_after_receipt'
    elif cutoff is not None and receipt>cutoff:
        status='after_cutoff'
    elif receipt-stamp>dt.timedelta(hours=24):
        status='stale_at_receipt'
    else:
        status='fresh_live_candidate'
    return dict(id='govuk:'+url,revision=version,lane=lane,source=ATTR,
        title=title,source_url='https://www.gov.uk'+url,index_public_timestamp=iso(stamp),
        first_published_at=None,actual_observed_at=iso(receipt) if lane=='live' else None,
        archive_fetched_at=iso(receipt) if lane=='past' else None,
        status=status,auto_model_eligible=False)

def collect(lane,begin,end,*,cutoff=None,fetcher=fetch,max_pages=4):
    if end<begin or (end-begin).days>(31 if lane=='past' else 3): raise ValueError('bad date range')
    if not 1<=max_pages<=8: raise ValueError('page budget must be 1..8 per query')
    if lane=='past' and cutoff is not None: raise ValueError('cutoff not used for archive')
    index={}; traces=[]
    for q in QUERY:
        raw_count=0; target=0
        for offset in range(0,PAGE*max_pages,PAGE):
            b,receipt=fetcher(query_url(q,offset,begin,end))
            if receipt.tzinfo is None: raise ValueError('receipt must be UTC-aware')
            target=b['total']
            rows=b['results']
            if not rows: break
            raw_count+=len(rows)
            for raw in rows:
                a=item(raw,lane,receipt,begin,end,cutoff)
                if a:
                    key=(a['id'],a['revision'])
                    index.setdefault(key,a)
            if raw_count>=target: break
        traces.append(dict(query=q,reported_matches=target,scanned=raw_count,truncated=raw_count<target))
    return dict(lane=lane,range_utc=[str(begin),str(end)],queries=traces,
                records=list(index.values()),notice='public_timestamp is a search index clock, not a verified original publication or receipt. Persist the earliest actual receipt per exact revision. An archive snapshot cannot backfill a forecast.')


def persist(path, report):
    lane=report['lane']
    expected='govuk_'+lane+'.sqlite3'
    if path.name!=expected or path.is_symlink() or path.resolve().name!=expected:
        raise ValueError('use separate govuk_past.sqlite3 and govuk_live.sqlite3; never use the main DB')
    with closing(sqlite3.connect(path)) as con, con:
        tables={x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables-{'dataset','candidates'}:
            raise ValueError('refusing to alter an existing unrelated database')
        con.execute('CREATE TABLE IF NOT EXISTS dataset(lane TEXT PRIMARY KEY)')
        con.execute('CREATE TABLE IF NOT EXISTS candidates(id TEXT,revision TEXT,payload TEXT NOT NULL,PRIMARY KEY(id,revision))')
        known=[row[0] for row in con.execute('SELECT lane FROM dataset')]
        if known and known != [lane]:
            raise ValueError('database lane mismatch')
        con.execute('INSERT OR IGNORE INTO dataset VALUES(?)',(lane,))
        wrote=0
        for row in report['records']:
            wrote+=con.execute('INSERT OR IGNORE INTO candidates VALUES(?,?,?)',
                                (row['id'],row['revision'],json.dumps(row,ensure_ascii=False))).rowcount
    report['new_versions_written']=wrote
    return report

def main():
    a=argparse.ArgumentParser(description=__doc__)
    sp=a.add_subparsers(dest='lane',required=True)
    past=sp.add_parser('past')
    past.add_argument('--from',dest='begin',type=dt.date.fromisoformat,required=True)
    past.add_argument('--to',dest='end',type=dt.date.fromisoformat,required=True)
    past.add_argument('--max-pages',type=int,default=4)
    live=sp.add_parser('live')
    live.add_argument('--cutoff',type=timestamp)
    for sub in (past,live): sub.add_argument('--db',type=Path,help='optional separate candidate store, never a project DB')
    args=a.parse_args()
    today=dt.datetime.now(UTC).date()
    if args.lane=='live' and args.cutoff is None and '--cutoff' in sys.argv:
        a.error('provide a timezone-aware cutoff')
    out=collect('past',args.begin,args.end,max_pages=args.max_pages) if args.lane=='past' else \
        collect('live',today-dt.timedelta(days=2),today,cutoff=args.cutoff,max_pages=1)
    if args.db: persist(args.db,out)
    print(json.dumps(out,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
