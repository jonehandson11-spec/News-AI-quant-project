# News data and collection

## Current inputs

- **Historical:** one frozen V4 reference. [Canonical data repository](https://github.com/jonehandson11-spec/News-AI-quant-training-data). The release upload is pending verification; no score database or new model training has been produced.
- **Live:** Sina and BBC only, [scheduled workflow](../.github/workflows/crawl.yml) and [cloud relay](../scripts/cloud_relay.py). Source coverage, deduplication and receipt clocks are separate. The dedicated relay branch carries encrypted batches; authorized project readers process them.
- **FT:** collection retired. Existing historical material, source records and archive audit receipts are retained; there is no FT crawler or scheduled FT import in the execution tree.
- **Historical backfill:** manual/semi-automatic research outside the live scheduled workflow. The former automated history collector has been removed. Do not mix backfilled articles with actual receipt-time live predictions.

## V4 fields and use

Read the sealed corpus from its private repository, with the supplied manifest and SHA-256. Use `clean_versions` for readable text, ordered from recent to older, and `timed_versions` for time-aligned candidates. Publication, revision, receipt and capture timestamps are distinct. Missing is not zero. No retrospective prediction issuance.

## Legacy validation

`data/news.sqlite3`, accompanying CSV/manifest/reports and read-only validator are retained solely for old reproducibility and CI validation. They are **not canonical training inputs**. Preserve historical source evidence; do not use old counts as V4.

```sh
python scripts/validate_database.py
python -m unittest discover -s tests -v
```

Current execution paths remain [BBC](../crawler/bbc.py), [Sina](../crawler/sina.py), [cloud relay](../scripts/cloud_relay.py), and the [price service](price-store.md).
