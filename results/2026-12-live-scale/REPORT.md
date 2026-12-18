# The live scale stage: five single runs of Swath on live S3

Release `2026-12-live-scale` · data as of 2026-12-18 · 5 settled attempts

Swath v0.6.0 listed five large public buckets on live S3, once each, and
wrote each listing as one globally sorted Parquet dataset on local disk. All
five runs completed. The largest, `elevation-tiles-prod`, returned
10,293,380,300 rows.

| bucket | attempt | rows returned | `wall_seconds` | rows per second | peak RSS KiB | HTTP attempts | throttles |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `janelia-cosem-datasets` | `swath.ceb71462c5b8.s1` | 703,936,946 | 117.98 | 5,966,604 | 5,846,200 | 724,380 | 3,953 |
| `sentinel-cogs` | `swath.889768381ce9.s1` | 1,099,953,764 | 207.10 | 5,311,292 | 6,557,060 | 1,138,223 | 0 |
| `its-live-data` | `swath.53623d20129c.s1` | 1,952,292,277 | 370.23 | 5,273,201 | 7,747,868 | 2,090,210 | 3,272 |
| `usgs-lidar-public` | `swath.0e21e57b58b5.s1` | 1,985,569,312 | 329.05 | 6,034,259 | 6,309,260 | 2,019,027 | 0 |
| `elevation-tiles-prod` | `swath.c799c364379a.s1` | 10,293,380,300 | 1,537.36 | 6,695,513 | 8,871,092 | 10,385,639 | 0 |

Rows are in the order the runs were dispatched. `wall_seconds` is the
subject's recorded time from process start to exit, with the dataset
written. Rows per second is `derived.wall_keys_per_second`, rounded. HTTP
attempts and throttles are not row fields: they come from Swath's own run
report for each run, an operator reading in the stage's
[record](../../receipts/swath-live-scale-20261218/RECORD.md).

## Setup

| | |
| --- | --- |
| tool | Swath v0.6.0 (the Go implementation), the `swath` capsule |
| command | `swath list s3://<bucket> -o <dir> --s3-region <region> --anonymous --workers 2048` (`invocation.argv` has the full command) |
| output | one globally sorted Parquet dataset per bucket, all five fields (key, size, ETag, last-modified, storage class), on local disk; not retained |
| box | one fresh Spot `n4-highcpu-64` per run in GCP `us-east1`, all 64 vCPU and 128 GiB to the subject, a 1,500 GB boot disk, no replay server |
| access | unsigned; buckets in AWS `us-east-1` and `us-west-2` (`target.region`) |
| runs | one per bucket, dispatched one at a time on 2026-12-18; nothing replaced or re-run |

Every run settled `SUCCEEDED` with evidence `RESULT_BOUND` and subject and
worker exit 0. None timed out. None was preempted (the record's reading of
the provider exports). Swath's run report reads `complete` with no
unreadable range in every run (the record).

## What this release may be read to say

It is a **diagnostic release**. Each row records that one Swath
configuration listed one bucket at one time, the rows it returned, its
elapsed time, the rate that follows from those two, its peak memory and its
CPU seconds. The machine-readable ceiling in `manifest.json`:

| flag | value |
| --- | --- |
| `controlled_replay_diagnostics` | `false` |
| `calibrated_replay_benchmark` | `false` |
| `live_s3_performance` | `false` |
| `universal_tool_ranking` | `false` |

The ceiling is the one the stage registered in
[`docs/methodology.md`](../../docs/methodology.md), "A live scale stage: five
single runs of Swath on live S3 — 2026-12-18": the 2026-09 release's, with no
replay row. It does not state `wall_time_comparison`, so each row carries
its derived rate.

It may not be read to say:

- **anything about another tool.** Only Swath ran. No other tool has been
  run on live S3 at this size in the study, so nothing here ranks tools.
- **what another run would take.** Each figure is one run on one day. A time
  is a fact about that run, not an estimate.
- **anything compared with 2026-09.** The 2026-09 release's live runs of
  these buckets used the Java implementation of Swath, with compressed TSV
  and sorted Parquet output. No row here is compared with one of them; the
  two 2026-09 counts stated below are recorded figures, not a comparison.
- **that a count is right.** A public bucket that keeps changing has no
  reference count. Each count is what its run returned, and the listings
  were not kept, so no key-level check is possible.

## Two of the buckets

The registration said no count would be compared with another release's.
After the data, this section states the 2026-09 count beside this stage's
for two buckets, as recorded figures with no conclusion drawn
(`manifest.json`, disclosure `counts-stated-beside-2026-09`).

**`elevation-tiles-prod` is a tile pyramid, not a flat namespace.** It has
eight top-level folders, and its tiles are keyed by zoom level, column and
row ([`docs/results-2026-09.md`](../../docs/results-2026-09.md), the
correction of 2026-12-18). This run returned 10,293,380,300 rows, and the
2026-09 run of the same bucket, `swath.52ab9213be7b.s1`, returned
10,293,380,300. Two runs returning the same count is not a key-by-key
verification and does not show the bucket was unchanged.

**`janelia-cosem-datasets`.** This run returned 703,936,946 rows. The
2026-09 release's live run of the same bucket, `swath.0d01af45ef74.s1`,
started 2026-09-01, returned 959,831,933 rows
([`results/2026-09-scale-diagnostics/attempts.jsonl`](../2026-09-scale-diagnostics/attempts.jsonl)).
The registration compares no row count with another: a public bucket that
keeps changing has no reference count, and each count is what its run
returned. The two figures are given because the operator reading below
concerns keys of that September capture.

An operator reading, made on 2026-12-18 at about 11:50 UTC, gives one check
on the September keys:

- **Source.** The manifest of the September attempt's sorted dataset (60
  parts), kept in the study's private result store beside that attempt's
  evidence, names a first and a last key for each part: 120 keys.
- **Method.** Each key was looked up on the live bucket with one unsigned
  `ListObjectsV2` request (`prefix` set to the key, `max-keys=1`). The
  lookups were not kept as files.
- **Result.** 90 of the 120 keys still exist and 30 do not. All 30 are under
  `<dataset>/<dataset>.n5/em/...` paths in seven datasets:
  `jrc_mus-liver-zon-2` (16), `jrc_fly-mb-z0419-20` (4), and `jrc_hela-4`,
  `jrc_mus-liver`, `jrc_mus-liver-2`, `jrc_mus-pacinian-corpuscle` and
  `jrc_mus-salivary-1` (2 each). Each of those seven top-level prefixes
  still exists.

The sample is the parts' boundary keys, not a random sample. It says
nothing about keys added since September.

## Disclosures

- **Who is behind this.** Varve maintains this study and builds Swath, the
  only tool here.
- **2,048 workers is tuning.** Swath's default width is 64. 2,048 is the
  width of Swath's own published billion-key runs, made with Swath 0.4.0.
  No other width ran.
- **The output was chosen knowing the alternatives.** Swath's own published
  measurements record its compressed text output as slower than sorted
  Parquet at this size (the project's figures, not this study's). Every
  elapsed time includes writing the sorted dataset.
- **Throttling.** Swath's run reports record S3 throttles in two runs,
  `janelia-cosem-datasets` and `its-live-data` (table above). The
  `elevation-tiles-prod` run recorded 6 retries and 1 request timeout
  without throttling (the record). The stop rule does not include
  throttling, and the stage continued.
- **Unsigned, from GCP.** Every run listed unsigned from GCP `us-east1`; the
  path to each bucket's AWS region is part of every elapsed time.
- **The count precondition.** The stage required the capsule's count of a
  dataset from its Parquet metadata
  ([#109](https://github.com/varveio/s3-listing-study/pull/109)); the image
  set carries the adapter that change pins.
- **Dispatch revision.** The runs were dispatched from harness revision
  `3b619e03275f`, older than `main` when the record was written. The `swath`
  capsule's adapter and build files, the plans and the terms did not change
  in between.
- **Spend.** USD 1.15 of the stage's USD 20.00, for 5 of its 5 attempts. It
  is an estimate at a registered, unverified Spot rate, not a billed amount,
  and excludes disk (the record).

The full list is `manifest.json.disclosures`.

## Audit and reproduction

The rows are a projection of the stage's own ledger (suite
`swath-live-scale-2026-12`), by the exporter at the commit in
`manifest.json`. Each row names its plan and the plan's digest. The
`result.json` files, logs and Swath's run reports are private and bound by
digest in the [record](../../receipts/swath-live-scale-20261218/RECORD.md),
which also holds the CPU seconds, the disk readings and the settlement
times. Other releases differ in instrument, implementation or output; no row
of one is compared with a row of another
([`results/README.md`](../README.md)).
