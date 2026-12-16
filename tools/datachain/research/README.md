# Research — DataChain 0.63.4

This directory holds the derivation behind the current pages for one
subject: DataChain **0.63.4**, commit `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257`
of [datachain-ai/datachain](https://github.com/datachain-ai/datachain), with
the dependency versions it names. No other DataChain version is described here.

| File | Describes | Role |
| --- | --- | --- |
| [`report.md`](report.md) | 0.63.4 at `8b7e923`, with s3fs 2026.9.0, aiobotocore 3.10.0 and botocore 1.43.117 | the source-first derivation: entry points, list API selection, the key-range engine and its limits, guards, retries, output and dropped keys, upstream's dated statements, and what was left underived |
| [`onboarding.md`](onboarding.md) | the same subject | the checklist the runnable entry was built from: proposed modes, invocation rules, build and registration points |

Where the built entry departs from the checklist, the current pages govern:
the snapshot mode is `read-storage-snapshot`, whose product is DataChain's own
SQLite catalog read back by the normaliser after the subject exits, rather than
rows the launcher exports; the range switch is the config key `range_listing`
with the values `"on"` and `"off"`; and the plans that predate the tool are
left as they are rather than edited to exclude it.

The derivation is source reading only; no run record is part of it. Current
explanation lives in [`../docs/mechanism.md`](../docs/mechanism.md) and the
canonical claims in [`../data/claims.json`](../data/claims.json). These files
are derivation history, not current claim status: where they and the ledger
differ, the ledger is current.
