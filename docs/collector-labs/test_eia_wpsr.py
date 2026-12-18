
import sys
import eia_wpsr as c
b=b"For the week ending December 11, 2026, refineries ran. Commercial crude oil inventories (excluding the Strategic Petroleum Reserve) decreased 2.1 million barrels to 422.5 million barrels."
date=c.dt.date(2026,12,16); week=c.dt.date(2026,12,11)
rel=c.at('2026-12-16T15:30:00Z'); received=c.at('2026-12-16T15:30:05Z')
def fake(url): return b,received
assert c.values(b)==(week,c.Decimal('-2.1'),c.Decimal('422.5'))
a=c.past(date,fetch=fake)
assert a['actual_receipt_utc'] is None and a['archive_retrieved_utc']
x=c.live(week,rel,received,fetch=fake,now=lambda:rel)
assert x['status']=='verified_before_cutoff' and not x['auto_model_eligible']
assert x['expected_change_million_barrels'] is None and x['surprise_million_barrels'] is None
assert c.live(week,rel,rel,fetch=fake,now=lambda:rel)['status']=='after_cutoff'
def refused(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('unsafe clock or input accepted')
refused(lambda:c.live(week,rel,rel,fetch=fake,now=lambda:rel-c.dt.timedelta(seconds=1)))
refused(lambda:c.live(week-c.dt.timedelta(days=7),rel,rel,fetch=fake,now=lambda:rel))
refused(lambda:c.values(b.replace(b'2.1 million barrels',b'2.1 barrels')))
refused(lambda:c.values(b'Not this release'))
print('9 offline checks passed')
if '--live' in sys.argv:
    for m in ['past-2026-12-09','past-2026-12-16','live-current']:
        try:
            d=c.live(week,rel,c.at('2026-12-16T16:00:00Z')) if m=='live-current' else c.past(c.dt.date.fromisoformat(m[5:]))
            print(c.json.dumps({k:d[k] for k in ('lane','week_ending','official_release_date','commercial_crude_change_million_barrels','commercial_crude_level_million_barrels','status','actual_receipt_utc','expected_change_million_barrels')}))
        except c.HTTPError as e: print(m,'HTTP',e.code)
        except ValueError as e: print(m,type(e).__name__,str(e))
