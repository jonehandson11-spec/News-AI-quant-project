# Public source candidates

These scripts are research tools, not active production collectors. They contain no credentials, private paths, third-party article archives, or market data. The live and historical production databases are intentionally not bundled.

## GOV.UK oil-policy announcements

Uses the [public Search API](https://docs.publishing.service.gov.uk/repos/search-api/using-the-search-api.html) and retains attributed press-release metadata under [GOV.UK's reuse policy](https://www.gov.uk/help/reuse-govuk-content). Run separate lane commands:

```sh
python govuk_oil_press.py past --from 2025-07-17 --to 2025-07-31 --db govuk_past.sqlite3
python govuk_oil_press.py live --db govuk_live.sqlite3
python test_govuk_oil_press.py
```

Past scans explicit date windows and never creates a live receipt. Live scans only the last three UTC calendar dates, captures the actual API response time, and if requested writes only to a separate live store. Both use canonical source URLs and version identifiers. The Search API's indexed timestamp is not verified as original publication. No record is automatically model-eligible; a source-specific incremental-coverage and timing test must pass before connecting production.

Offline tests passed. A real sample from 17–31 July 2025 retained two historical records; a small live query during the 18 December 2026 check returned no matching records. No coverage gain is claimed.

## Council of the EU RSS probe

```sh
python council_eu_rss.py
```

This is a live RSS probe only. The official historical listing returned HTTP 403 in testing. It is not a two-lane candidate and it is not scheduled. A sample of 20 items yielded one review lead for Russian sanctions, past the 24-hour limit. No article HTML is read by this tool, and no RSS item is automatically eligible for a forecast. See the [official RSS page](https://www.consilium.europa.eu/en/about-site/rss/) and [Council reuse notice](https://www.consilium.europa.eu/en/about-site/copyright/).

## EIA Weekly Petroleum Status Report

The Past and Live commands use independent official endpoints. Follow the [release schedule](https://www.eia.gov/petroleum/supply/weekly/schedule.php), [automated retrieval policy](https://www.eia.gov/about/privacy_security_policy.php) and [reuse policy](https://www.eia.gov/about/copyrights_reuse.php). Run one fetch after the official release; this script does not poll, retry or store any private signed redirect URL. Provide the reporting week, the official release time converted to UTC, and the intended forecast cutoff separately.

```sh
python eia_wpsr.py past --release-date 2026-12-16
python eia_wpsr.py live --week-ending 2026-12-11 --release-at 2026-12-16T15:30:00Z --cutoff 2026-12-16T16:00:00Z
python test_eia_wpsr.py
``

The Live example points to a completed release for an acceptance check: a later receipt is correctly labelled `after_cutoff`. Both archives (9 and 16 December 2026) and the official Live endpoint were exercised. Nine offline checks passed. The two lanes never substitute an archive retrieval date or scheduled release date for an actual receipt. An official inventory change is not the difference versus market expectations; that remains unset without a timely independent expectation. Not deployed and no model performance gain claimed.
