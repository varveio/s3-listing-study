# The timed stage on the blockchain fixture, closed after one block

Release `2026-12-blockchain-diagnostics` · data as of 2026-12-17 · 6 settled attempts

DataChain and Swath each listed a replay of the AWS public blockchain bucket,
a fixture of 143,008,674 objects. Both passed calibration, and all six
attempts completed with their expected counts. The stage was closed after the
first of its three planned measurement blocks, so each tool has one
measurement and no timing summary is published.

## What this release is

The stage is registered in
[`docs/methodology.md`](../../docs/methodology.md), "A timed stage on the
blockchain fixture — 2026-12-17". It calibrated each tool's replay server
against a larger one and registered three measurement blocks.

**The stage is incomplete.** Blocks 2 and 3 were not dispatched, by the
owner's decision and not for any failure (the section's closing note,
"Closed — 2026-12-17"). The tables record the duration of each attempt. The
stage required three valid measurements per tool before publishing a median
or any other timing summary. Each tool has one, so neither has a timing
result.

It is a **diagnostic release**: it keeps every row's recorded wall seconds as
a property of the run, derives no rate, and supports no comparison of
attempts or tools by elapsed time. The machine-readable ceiling in
`manifest.json`:

| flag | value |
| --- | --- |
| `controlled_replay_diagnostics` | `true` |
| `calibrated_replay_benchmark` | `false` |
| `live_s3_performance` | `false` |
| `universal_tool_ranking` | `false` |
| `wall_time_comparison` | `false` |

Every number here is quoted from `attempts.jsonl`, `summary.csv`,
`fixtures.json` or `manifest.json` unless the text names another source, and
every claim names its attempt in a table. Decisions, verdicts and anything the
rows do not carry are cited to the stage's records under
[`receipts/`](../../receipts/). The instrument is explained once in
[`docs/instrument.md`](../../docs/instrument.md).

## Who is behind this

Varve maintains this study and builds Swath, one of the two tools. The two
tools were chosen by a rule over the NARA stage's recorded medians ("Who
advances" in the section). That rule was written after those medians were
known, so its outcome was in view when it was adopted. It was prospective
only for this stage's attempts.

## Configurations

Each tool ran at its documented default. The fixture holds 143,008,674
objects, nine of them keys ending in `/`. DataChain produces no row for such
a key, so its expected count is 143,008,665. Swath is expected to return all
143,008,674.

| tool | version | configuration | fields returned | expected rows | subject limit |
| --- | --- | --- | --- | ---: | ---: |
| DataChain | 0.63.4 | `list-storage-tsv`, `range_listing` on | key, size, ETag, mtime | 143,008,665 | 3,000 s |
| Swath | 0.6.0 | `list-tsv`, width 64 | all five | 143,008,674 | 1,800 s |

The tools return different fields, and each recorded time includes the work
of producing that output. DataChain runs through a study-authored launcher.
The subject limits come from the section's *Limits*, not from the rows.

## The attempts

Every attempt ran on Spot `n4-highcpu-64` with an 8 vCPU, 16 GiB subject, on
the released Swath v0.6.0 replay image, with no qualification pair. Every one
settled `SUCCEEDED` with its evidence `RESULT_BOUND`, replay evidence
`COMPLETE`, both exit codes 0, and its count matched its expected count.

All six received the replay timing grade `TIMING_VALID`: the replay server's
own work, as the server timed it, stayed within its deadlines. The four calibration attempts are diagnostics. The two
block-1 attempts passed the harness's measurement checks.

`wall_seconds` is each attempt's recorded subject wall time under the named
server allocation. CPU seconds are `outcome.user_cpu_seconds` plus
`outcome.system_cpu_seconds`.

| tool | arm | server vCPU / GiB | attempt | publication status | capacity status | rows | `wall_seconds` | subject CPU s | peak RSS KiB |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |
| DataChain | calibration candidate | 16 / 32 | `datachain.741c9dbedbd5.s1` | diagnostic | `UNCALIBRATED` | 143,008,665 | 598.580887 | 1,815.94 | 136,452 |
| DataChain | calibration control | 48 / 96 | `datachain.10812c7a2aee.s1` | diagnostic | `UNCALIBRATED` | 143,008,665 | 645.199479 | 1,931.00 | 134,204 |
| DataChain | block 1 | 16 / 32 | `datachain.0b8ab8d7ebf6.s1` | measurement | `CALIBRATED` | 143,008,665 | 648.144011 | 1,954.88 | 135,936 |
| Swath | calibration candidate | 16 / 32 | `swath.2e2c8875337c.s1` | diagnostic | `UNCALIBRATED` | 143,008,674 | 263.836345 | 456.08 | 2,248,720 |
| Swath | calibration control | 48 / 96 | `swath.624889baeab3.s1` | diagnostic | `UNCALIBRATED` | 143,008,674 | 244.406451 | 410.19 | 2,243,868 |
| Swath | block 1 | 16 / 32 | `swath.0e3c76073a6c.s1` | measurement | `CALIBRATED` | 143,008,674 | 248.884097 | 447.56 | 2,228,160 |

Requests the replay server answered, by shape (`replay.requests_by_shape`):

| attempt | worker pages | pivot probes | structure probes |
| --- | ---: | ---: | ---: |
| `datachain.741c9dbedbd5.s1` | 146,227 | 8 | 1 |
| `datachain.10812c7a2aee.s1` | 146,466 | 8 | 1 |
| `datachain.0b8ab8d7ebf6.s1` | 146,441 | 8 | 1 |
| `swath.2e2c8875337c.s1` | 145,323 | 10 | 1,117 |
| `swath.624889baeab3.s1` | 145,369 | 17 | 1,071 |
| `swath.0e3c76073a6c.s1` | 145,284 | 17 | 1,137 |

**Calibration.** For each tool, the 16 vCPU candidate passed the registered
calibration test against a 48 vCPU control; within each pair only the
server's allocation differs. That verdict calibrated the 16 vCPU allocation
for block 1, which is why the block-1 rows are `CALIBRATED`. The calibration
attempts themselves stay diagnostics, and the 48 vCPU control is not a
qualified allocation. The verdicts and their arithmetic are in the
[calibration record](../../receipts/blockchain-timed-calibration-20261217/RECORD.md).

**The block-1 rows.** The exporter publishes them as `measurement`: its gate
reads the instrument (`CALIBRATED`, `TIMING_VALID`, `COMPLETE`), and both
pass it. The stage's own rule asks for three valid measurements per tool.
Each tool has one, so neither row is a timing result, a median or a point in
a comparison.

## What this release does not establish

- **A timing result for either tool,** or any comparison of the two. The
  stage did not run the blocks its rule requires.
- **One fixture, one measured allocation.** Both block-1 measurements used
  the 16 vCPU server and the fixture's fixed deadlines (`fixtures.json`). The
  48 vCPU server ran only the calibration controls. Nothing carries to
  another fixture, width, box or to S3.
- **Replay, not S3.** Fixed deadlines with no tail, no throttling and no rise
  under load ([`docs/instrument.md`](../../docs/instrument.md#known-skews)).
  Only the worker-page deadline was cross-checked against the live bucket.
- **The grade reads the server's own work.** A calibrated row does not show
  that clients saw the deadlines
  ([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
- **One attempt per arm.** One Spot VM against another; a passing pair does
  not show the candidate within the band on every host.
- **Counts only.** Each count matched its expected count; no listing was
  verified key by key. The host's CPU topology was not observed.

## Other releases

This release, [`2026-12-nara-timed`](../2026-12-nara-timed/REPORT.md),
[`2026-12-functional-screen`](../2026-12-functional-screen/REPORT.md) and
[`2026-09-scale-diagnostics`](../2026-09-scale-diagnostics/REPORT.md) differ
in instrument, fixture, allocation or build. No row of one is compared with a
row of another. In particular, the NARA measurements used a different replay
build and fixture. NARA's canary and one side of its qualification used this
release's v0.6.0 image.

## Disclosures

`manifest.json` lists every disclosure with a pointer to its record. The
records list two procedural deviations: one of the three registered
measurement blocks ran, and the calibration record and the measurement plan
were committed together, but not yet reviewed, when block 1 was dispatched.

## Audit and reproduction

The rows are a projection of the stage's own ledger (suite
`timed-blockchain-2026-12`), by the exporter at the commit in
`manifest.json`. Each row names its plan and the plan's digest. The fixture
is published as a digest and a count, taken from its verified SeekParquet
manifest; the fixture bytes and the evidence store are private, so the
release is auditable, not independently reproducible. The stage's records:
[calibration](../../receipts/blockchain-timed-calibration-20261217/RECORD.md),
[measurement](../../receipts/blockchain-timed-measurement-20261217/RECORD.md).
