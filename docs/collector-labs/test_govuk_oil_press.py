
import sys, tempfile
from pathlib import Path
import govuk_oil_press as c
n=c.timestamp("2026-12-18T17:00:00Z")
a=c.dt.date(2026,12,16); b=c.dt.date(2026,12,18)
p=dict(link="/government/news/uk-oil-price-cap",title="UK sanctions target Russian oil tankers",
       description="The restrictions apply to shadow fleet vessels.",format="press_release",
       public_timestamp="2026-12-18T15:00:00Z")
def fake(url):
    assert url.startswith(c.API+"?")
    return dict(total=1, results=[p]),n
assert c.item(p,'past',n,a,b)['actual_observed_at'] is None
fresh=c.item(p,'live',n,a,b,cutoff=n)
assert fresh['status']=='fresh_live_candidate'
assert fresh['auto_model_eligible'] is False
assert c.item(p,'live',n,a,b,cutoff=c.timestamp("2026-12-18T16:59:59Z"))['status']=='after_cutoff'
assert c.item(p|{'public_timestamp':'2026-12-18T17:01:00Z'},'live',n,a,b)['status']=='source_clock_after_receipt'
assert c.item(p|{'public_timestamp':'2026-12-16T17:00:00Z'},'live',n,a,b)['status']=='stale_at_receipt'
assert c.item(p|{'link':'https://elsewhere.test/government/news/x'},'live',n,a,b) is None
assert c.item(p|{'title':'Rail fares change','description':'None'},'live',n,a,b) is None
r=c.collect('live',a,b,fetcher=fake)
assert len(r['records'])==1 and not any(q['truncated'] for q in r['queries'])
with tempfile.TemporaryDirectory() as d:
    pth=Path(d)/'govuk_live.sqlite3'
    assert c.persist(pth,r)['new_versions_written']==1
    assert c.persist(pth,r)['new_versions_written']==0
    try:c.persist(pth,{'lane':'past','records':[]})
    except ValueError:pass
    else: raise AssertionError('cross-lane DB accepted')
print('12 offline checks passed')
if '--live' in sys.argv:
    import json
    for lane,begin,end in [('past',c.dt.date(2025,7,17),c.dt.date(2025,7,31)),('live',a,b)]:
        out=c.collect(lane,begin,end,max_pages=1)
        print(json.dumps(dict(lane=lane,queries=out['queries'],retained=len(out['records']),
          statuses=sorted({x['status'] for x in out['records']}),has_receipt=[bool(x['actual_observed_at']) for x in out['records']][:8])))
