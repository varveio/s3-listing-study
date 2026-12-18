# The live scale stage: five single runs of Swath on live S3

This applies [`docs/methodology.md`](../../docs/methodology.md), *A live
scale stage: five single runs of Swath on live S3 — 2026-12-18*, to the five
runs it registers. One tool, Swath v0.6.0 (the `swath` capsule), listed each
of five public buckets once, on live S3, unsigned. Varve maintains this study
and builds Swath. Each figure below is a single run on one Spot VM at one
time. Every figure is a field of a committed file, named by attempt id,
unless it is marked as an operator reading or as Swath's own report. The
committed files are:

- one directory per run, named for its bucket (group), each with the group's
  `receipt.json`, `grading.json` and a README giving their digests:
  [`janelia-cosem-datasets/`](janelia-cosem-datasets/README.md),
  [`sentinel-cogs/`](sentinel-cogs/README.md),
  [`its-live-data/`](its-live-data/README.md),
  [`usgs-lidar-public/`](usgs-lidar-public/README.md),
  [`elevation-tiles-prod/`](elevation-tiles-prod/README.md);
- [`cpu-seconds.json`](cpu-seconds.json): every attempt's subject CPU seconds
  (user plus system), copied unchanged from its `result.json` and bound to
  the `result_sha256` that `grading.json` records;
- [`operator-readings.json`](operator-readings.json): the operator's
  readings, reduced to closed fields. Per job, these are the provider's
  terminal state, its status events and the preemption reading, and the
  post-subject duration. Per run, they are fields of Swath's own run report
  (`swath-report.json`), copied under Swath's names and bound by the
  report's sha256, which equals its entry in `result.json`'s
  `native_manifest`;
- [`spend-readings.json`](spend-readings.json): the reserve reading before
  each dispatch and the spend reading after each settlement;
- the plans:
  [`swath-live-scale-20261218/`](../../benchmark/plans/campaigns/swath-live-scale-20261218/janelia-cosem-datasets.yaml),
  under
  [`swath-live-scale-2026-12.terms.yaml`](../../benchmark/plans/campaigns/swath-live-scale-2026-12.terms.yaml).

The `result.json` files, the logs and Swath's run reports are kept privately
in the study's result store. They are bound by the digests above, so
anything read from them is marked as an operator reading.

**Outcome.** The stage ran to its end. All five runs completed, in the
registered order, each after the one before it had settled. Each finished
with provider success, no preemption, a `RESULT_BOUND` result, subject and
worker exit 0, and a row count. Nothing was replaced or re-run. The stage
used 5 of its 5 attempts and USD 1.15 of its USD 20.00.

## The run

| | |
| --- | --- |
| tool | Swath v0.6.0, the release archive `swath_linux_amd64.tar.gz` (sha256 `6d824dc1a9d590191d50138a5f1b0accc90fca0311a70a4410dc3a68b30649f1`), `tool_build_sha256` `7a438d0dbfc44fcb4f08e04abda412f028b022b112d61ef4917d372734de7903`; each run report names build revision `4428c7ce12e173acc46a7c6965e776a58f4f7c70` |
| configuration | `list-dataset` (sorted Parquet dataset, `-o <dir>`), `--workers 2048`, `--anonymous`, purpose `diagnostic`, one attempt per bucket. 2,048 is tuning, not Swath's default width of 64 (methodology, *Configuration*) |
| harness revision, toolbox | `3b619e03275fdd300e6eb0313b94b197987e84cb`, `benchmark-toolbox@sha256:e1a53cb91305c3a942644006b84e9030eb1e309ef9fa9d77b674ccba657c132e`. It is the stage's one image set, built at its first dispatch and reused for the other four. The operator reports reading the digest back from the registry before each dispatch; all five frozen requests use that digest |
| precondition | the dispatch revision contains [#109](https://github.com/varveio/s3-listing-study/pull/109): the image set's `swath` adapter bundle is `eca497844d3bb36912c7bf476efa50033349ed90933749fe24edc8db6cad3ccb`, the bundle that change pins in `tools/swath/build/image.json` |
| box | Spot `n4-highcpu-64`, the whole box to the subject (64 vCPU, 128 GiB), a fresh VM per run, no replay server, boot disk 1,500 GB Hyperdisk Balanced (`--boot-disk-gb 1500`). The provider exports confirm the machine type, Spot and the disk for every job |
| products | not retained: every run was submitted without `--retain-products` |
| ledger | its own suite, `swath-live-scale-2026-12` |
| dispatches | one at a time, 2026-12-18, 11:29 to 12:01 UTC. Every request rendered on Spot, with `"maxRetryCount":0`, the anonymous worker, no secret variables and the plan's rendered `maxRunDuration` |

`main` moved after the dispatch revision, with documentation, tests, a
freeze of three earlier releases, and an edit to
`tools/swath/docs/running.md`. The `swath` capsule's adapter and build
files, the stage's plans and its terms did not change. All five runs were
dispatched from the revision and image set above.

## The five runs

Sources:

- each run's `receipt.json` and `grading.json`: provider state, evidence,
  exits, `row_count`, `wall_seconds` (process start to exit) and peak RSS;
- `cpu-seconds.json`;
- the provider exports, an operator reading in `operator-readings.json`:
  preemption, read with the runbook's reader over every export, and the
  job's run time (`status.runDuration`) against its rendered
  `maxRunDuration`.

| # | attempt | bucket | rows returned | wall s | peak RSS KiB | subject CPU s | subject / worker exit | provider | preempted | job run s / limit |
| ---: | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| 1 | `swath.ceb71462c5b8.s1` | `janelia-cosem-datasets` | 703,936,946 | 117.979507 | 5,846,200 | 3,153.83 | 0 / 0 | SUCCEEDED | no | 121 / 2,405 |
| 2 | `swath.889768381ce9.s1` | `sentinel-cogs` | 1,099,953,764 | 207.097214 | 6,557,060 | 6,757.46 | 0 / 0 | SUCCEEDED | no | 210 / 2,405 |
| 3 | `swath.53623d20129c.s1` | `its-live-data` | 1,952,292,277 | 370.229055 | 7,747,868 | 11,696.91 | 0 / 0 | SUCCEEDED | no | 373 / 3,005 |
| 4 | `swath.0e21e57b58b5.s1` | `usgs-lidar-public` | 1,985,569,312 | 329.049427 | 6,309,260 | 10,277.13 | 0 / 0 | SUCCEEDED | no | 332 / 3,005 |
| 5 | `swath.c799c364379a.s1` | `elevation-tiles-prod` | 10,293,380,300 | 1,537.35502 | 8,871,092 | 47,438.45 | 0 / 0 | SUCCEEDED | no | 1,542 / 9,605 |

No run timed out, and no `result.json` recorded a row-count error.

**After the subject exited.** The worker's count of the dataset took
0.163 s, 0.237 s, 0.395 s, 0.310 s and 1.866 s in the five runs
(`postprocessing_seconds.row_count`, an operator reading from each
`result.json`). The time from the subject's exit (`result.json`
`finished_at`) to the job's terminal event was 0.744 s, 0.847 s, 1.059 s,
1.017 s and 2.872 s (`operator-readings.json`, `post_subject_s`).

**Swath's run report.** These fields are from each run's
`swath-report.json` (an operator reading, in `operator-readings.json` under
`swath_report`). Every report reads `outcome.status` `committed`,
`complete` true, `stop_reason` `end_of_scope`, `unreadable` 0, `class` `ok`,
`exit_code` 0, and `source.stats.anonymous` true. In every run,
`rows_fetched`, `rows_emitted`, `rows_committed` and `rows_durable` equal
the row count above, and `failure_warnings` is 0.

| # | bucket | HTTP attempts | retries | throttles | timeouts | pages | `split.leaves` | parts |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | `janelia-cosem-datasets` | 724,380 | 3,972 | 3,953 | 0 | 720,095 | 24,959 | 189 |
| 2 | `sentinel-cogs` | 1,138,223 | 0 | 0 | 0 | 1,138,185 | 54,506 | 494 |
| 3 | `its-live-data` | 2,090,210 | 3,283 | 3,272 | 0 | 2,055,872 | 129,009 | 995 |
| 4 | `usgs-lidar-public` | 2,019,027 | 0 | 0 | 0 | 2,004,952 | 30,872 | 668 |
| 5 | `elevation-tiles-prod` | 10,385,639 | 6 | 0 | 1 | 10,359,332 | 97,338 | 4,124 |

Swath reported throttles and retry decisions in runs 1 and 3. The
registered stop rule does not include throttling, and the stage continued
after each. These are single runs at one width on one day; nothing here says
how often throttling would recur.

**Disk.** Each report gives the minimum free space it saw on the spill
filesystem (`resources.free_disk_min_bytes`), its peak spill
(`resources.spill.peak_bytes`) and its spill cap (`resources.spill.max_bytes`,
set by `disk_half`). The cap was 787,596,877,824 or 787,596,879,872 bytes in
every run. With the free space at start taken as twice the cap, the drop to
the minimum is an operator derivation, not a recorded field.

| # | bucket | minimum free bytes | peak spill bytes | product bytes (`result.json`) | start free less minimum (derived) |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | `janelia-cosem-datasets` | 1,552,926,793,728 | 12,306,304,735 | 12,333,878,547 | about 22 GB |
| 2 | `sentinel-cogs` | 1,511,757,594,624 | 32,791,185,633 | 32,893,696,186 | about 63 GB |
| 3 | `its-live-data` | 1,501,414,535,168 | 36,677,250,767 | 38,948,309,931 | about 74 GB |
| 4 | `usgs-lidar-public` | 1,488,433,913,856 | 43,910,833,560 | 45,085,773,085 | about 87 GB |
| 5 | `elevation-tiles-prod` | 1,165,229,178,880 | 187,388,541,092 | 224,482,115,299 | about 410 GB |

No spill was refused (`resources.spill.refused` 0 in every report).

## The `janelia-cosem-datasets` count

This run returned 703,936,946 rows. The 2026-09 release's live run of the
same bucket, `swath.0d01af45ef74.s1`, started 2026-09-01, returned
959,831,933 rows
([`results/2026-09-scale-diagnostics/attempts.jsonl`](../../results/2026-09-scale-diagnostics/attempts.jsonl)).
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

## Order, stop rule and settlement

Each run was dispatched only after the one before it had settled in the
ledger with provider `SUCCEEDED`, no preemption in the provider export, a
`RESULT_BOUND` result, subject and worker exit 0, and a row count. Each
`recorded_at` below is later than the `settled_at` before it (receipts).

| # | group | submitted (`recorded_at`) | settled (`settled_at`) |
| ---: | --- | --- | --- |
| 1 | `janelia-cosem-datasets` | 11:29:16.030433Z | 11:39:20.923870Z |
| 2 | `sentinel-cogs` | 11:40:53.754529Z | 11:46:00.194132Z |
| 3 | `its-live-data` | 11:46:23.599408Z | 11:53:53.147063Z |
| 4 | `usgs-lidar-public` | 11:54:14.629788Z | 12:01:04.835698Z |
| 5 | `elevation-tiles-prod` | 12:01:28.165402Z | 12:28:28.070208Z |

A `settled_at` is when the ledger was polled after the job ended, not when
the job ended; the provider's terminal times are in
`operator-readings.json`. Run 1 was polled with `poll --watch --interval
600`, so its `settled_at` falls about seven minutes after its job ended.
For runs 2 to 5, the operator watched the job's provider state and ran one
`poll` once the provider showed it terminal, in place of the runbook's
ten-minute `poll --watch`. This changes when the ledger recorded the
settlement, and nothing else.

## Spend and attempts

Five attempts of the terms' five. Estimated settled compute spend is
USD 1.1463 over five provider job records, calculated from creation to
terminal transition at the registered, unverified Spot rate of USD 1.445504
per hour (`benchmark/plans/spot-rates.yaml`, `n4-highcpu-64`), against the
USD 20.00 ceiling. It is an operator reading from the reserve calculator,
in `spend-readings.json`, not a billed amount, and disk charges are
excluded. Each
reserve fitted before its dispatch:

| # | bucket | spend before | reserved s | reserved USD | attempts | settled spend after |
| ---: | --- | ---: | ---: | ---: | --- | ---: |
| 1 | `janelia-cosem-datasets` | 0.0000 | 3,005 | 1.2066 | 0 + 1 = 1 ≤ 5 | 0.0724 |
| 2 | `sentinel-cogs` | 0.0724 | 3,005 | 1.2066 | 1 + 1 = 2 ≤ 5 | 0.1763 |
| 3 | `its-live-data` | 0.1763 | 3,605 | 1.4475 | 2 + 1 = 3 ≤ 5 | 0.3492 |
| 4 | `usgs-lidar-public` | 0.3492 | 3,605 | 1.4475 | 3 + 1 = 4 ≤ 5 | 0.5037 |
| 5 | `elevation-tiles-prod` | 0.5037 | 10,205 | 4.0976 | 4 + 1 = 5 ≤ 5 | 1.1463 |

## Deviations

There is none from the registration. Two procedural notes:

- The ledger was polled as described under *Order, stop rule and
  settlement*.
- The dispatch revision is older than `main` at the time this record was
  written, as stated under *The run*.

## What this does not establish

- Each row is one run of one tool on one bucket at one time on one Spot VM.
  Nothing here is a median, a spread, a calibrated measurement or a ranking,
  and no other tool ran in this stage.
- No run is compared with any 2026-09 row. The September release used the
  Java implementation of Swath and included both compressed TSV and sorted
  Parquet runs. The Janelia figures
  above are given as two counts of a changing bucket, not as a comparison.
- A public bucket that keeps changing has no reference count, so no count
  here is checked against an expected one. Completeness rests on Swath's own
  report fields above and on the worker's count checks
  ([#109](https://github.com/varveio/s3-listing-study/pull/109)).
- The listings were not retained, so no key-level check of any product is
  possible.
- This stage changes no earlier eligibility, qualification, calibration or
  selection, and reclassifies no earlier row.
