# The scale extension: four single diagnostics

Release `2026-12-scale-extension` · data as of 2026-12-18 · 4 settled attempts

Four listing tools each ran once against a replay fixture, and all four
completed with their expected counts. Swath, DataChain and s7cmd listed the
NBM fixture of 66,405,936 objects. rclone listed the blockchain fixture of
143,008,674 objects.

The replay timing grades describe the replay server, not the tools. The
server met its timing gate during the s7cmd and rclone runs
(`TIMING_VALID`). It missed the gate during Swath's run without crossing a
capacity limit (`PRESSURE_DEGRADED`), and crossed a capacity limit during
DataChain's (`CAPACITY_FAILED`), both times on structure probes. Each
configuration ran once, on an uncalibrated allocation.

## What this release is

The stage is registered in
[`docs/methodology.md`](../../docs/methodology.md), "A scale extension: four
single diagnostics — 2026-12-17": four cells, one scheduled attempt each, on
the NBM fixture (`noaa-nbm-grib2-pds`) and the blockchain fixture
(`aws-public-blockchain`). Every attempt is a diagnostic on an uncalibrated
replay allocation, and each row is a single run.

It is a **diagnostic release**. It keeps each row's recorded wall seconds,
derives no rate, and supports no comparison of elapsed times between tools.
The machine-readable ceiling in `manifest.json`:

| flag | value |
| --- | --- |
| `controlled_replay_diagnostics` | `true` |
| `calibrated_replay_benchmark` | `false` |
| `live_s3_performance` | `false` |
| `universal_tool_ranking` | `false` |
| `wall_time_comparison` | `false` |

Every number here is quoted from `attempts.jsonl`, `summary.csv`,
`fixtures.json` or `manifest.json` unless the text names another source, and
every claim names its attempt in a table. Anything the rows do not carry is
cited to the stage's [record](../../receipts/scale-extension-20261217/RECORD.md).
The instrument is explained once in
[`docs/instrument.md`](../../docs/instrument.md).

## Who is behind this

Varve maintains this study and builds Swath, one of the four tools. Swath ran
by the same registered rules as the others.

## Configurations and setup

Every attempt ran on Spot `n4-highcpu-64`, one fresh VM each, on the released
Swath v0.6.0 replay image. The server had 16 vCPU and 32 GiB; the subject had
8 vCPU and a 16 GiB ceiling. That allocation is uncalibrated for this stage
on both fixtures.

| tool | version | configuration | documented default | fields returned | subject limit |
| --- | --- | --- | --- | --- | ---: |
| Swath | 0.6.0 | `list-tsv`, width 64 | yes | all five | 1,800 s |
| DataChain | 0.63.4 | `list-storage-tsv`, `range_listing` on | yes | key, size, ETag, mtime | 1,800 s |
| s7cmd | 1.11.0 | `recursive-tsv-nosort`, width 64, depth 2 | yes | all five | 7,200 s |
| rclone | 1.76.1 | `recursive-walk`, width 64 | no: its default is 8 | key, size, mtime, storage class | 3,000 s |

rclone ran 64 checkers (`--checkers`), not its documented default of 8. The
2026-09 release's blockchain attempt `rclone.6319ec57665d.s1` completed at
width 64, which is also one of the two widths the 2026-12 screen ran. s7cmd ran with
a 15-second connect timeout (`--connect-timeout-milliseconds 15000`). Every
s7cmd subject also gets a file-descriptor limit of 1,048,576 that no other
subject gets. DataChain runs through a study-authored launcher. The subject
limits are the allowances the methodology section registers, not estimates.

**The NBM instrument.** The NBM fixture is the 2026-09 release's Java-era
Parquet parts, which the Go server reads through its legacy reader without
the listing index. These are the first committed attempts to serve it on a Go
server, under load or otherwise. All three staged the fixture and completed
with bound evidence; nothing here qualifies that reader.

**Expected counts.** The NBM fixture holds no key ending in or starting with
a slash, so each NBM cell expects all 66,405,936 staged rows. The blockchain
fixture holds 143,008,674 objects, nine of them keys ending in a slash.
rclone's files-only walk leaves out a zero-byte key ending in a slash (a
source reading), so its cell expects 143,008,665.

## The four attempts

All four tools exited successfully: every attempt settled `SUCCEEDED` with
evidence `RESULT_BOUND`, replay evidence `COMPLETE` and both exit codes 0.
Every one is `diagnostic` under `UNCALIBRATED`. The replay timing grade
records whether the replay server's own work, as the server timed it, stayed
within its request deadlines; it says nothing about whether the tool
succeeded.

Rows, `wall_seconds`, peak RSS and request counts are fields of the attempt
records; `wall_seconds` is the subject's recorded wall time. CPU seconds are
the sum of `outcome.user_cpu_seconds` and `outcome.system_cpu_seconds`.
Expected counts follow the exclusions above. The tools return different
fields (the table above), and each recorded time includes the work of
producing that output.

| fixture | tool | attempt | rows / expected | `wall_seconds` | subject CPU s | peak RSS KiB | replay timing grade |
| --- | --- | --- | --- | ---: | ---: | ---: | --- |
| NBM | Swath | `swath.084d2fb2af17.s1` | 66,405,936 / 66,405,936 | 99.876223 | 181.52 | 2,222,592 | `PRESSURE_DEGRADED` |
| NBM | DataChain | `datachain.43e98ba5f0de.s1` | 66,405,936 / 66,405,936 | 294.591052 | 845.42 | 126,560 | `CAPACITY_FAILED` |
| NBM | s7cmd | `s7cmd.6114b2766a9d.s1` | 66,405,936 / 66,405,936 | 246.677196 | 526.25 | 291,172 | `TIMING_VALID` |
| blockchain | rclone | `rclone.b8b585c7d1a9.s1` | 143,008,665 / 143,008,665 | 772.053433 | 4,458.28 | 2,442,412 | `TIMING_VALID` |

Each count matched its expected count. No attempt was preempted (the
record's reading of the provider exports), and nothing was replaced or
re-run.

Requests the replay server answered, by shape (`replay.requests_by_shape`),
with overruns in brackets. An overrun is a request whose server-side work
left no time for the injected hold; the overrun counts come from the stage
record's grading extract, not from the rows.

| attempt | worker pages | pivot probes | structure probes |
| --- | --- | --- | --- |
| `swath.084d2fb2af17.s1` | 66,839 (0) | 1 (0) | 131 (2) |
| `datachain.43e98ba5f0de.s1` | 68,919 (0) | 8 (0) | 1 (1) |
| `s7cmd.6114b2766a9d.s1` | 140,057 (0) | none sent | 57,224 (2) |
| `rclone.b8b585c7d1a9.s1` | none sent | none sent | 295,111 (0) |

## The grades

The grades are as the gate gave them, read against the grade table in
[`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment).
The gate reads each request shape separately. No cause is inferred, and the
records hold no per-request timing.

| attempt | replay timing grade | the gate's reading (record) |
| --- | --- | --- |
| `swath.084d2fb2af17.s1` | `PRESSURE_DEGRADED` | 2 of 131 structure probes overran, at or above the 1 % gate and under 10 %; every shape's mean was within its deadline |
| `datachain.43e98ba5f0de.s1` | `CAPACITY_FAILED` | 68,928 requests in all; its only structure probe overran, so that one overrun was 100 % of the shape, beyond the 10 % limit |
| `s7cmd.6114b2766a9d.s1` | `TIMING_VALID` | 2 of 57,224 structure probes overran, under the 1 % gate |
| `rclone.b8b585c7d1a9.s1` | `TIMING_VALID` | no overrun |

## What this release does not establish

- **No comparison.** Each row is one attempt on one Spot VM. Nothing here is a
  median, a spread, a calibrated measurement or a ranking, and no elapsed time
  is compared between tools, between fixtures or with any earlier release.
- **Calibration.** The allocation was not calibrated for these
  configurations on either fixture. Nothing here qualifies the Go server's
  legacy reader on NBM.
- **The grade reads the server's own work.** A `TIMING_VALID` grade does not
  show that clients saw the deadlines.
- **Replay, not S3.** Fixed deadlines with no tail, no throttling and no rise
  under load ([`docs/instrument.md`](../../docs/instrument.md#known-skews)).
  Nothing here is a statement about live-S3 performance.
- **Counts only.** Each count matched its expected count; no listing was
  verified key by key.
- **One configuration per cell.** Nothing is said about any tool at a setting
  outside this release.
- **No change to earlier stages.** These attempts change no eligibility,
  qualification, calibration or selection, and reclassify no earlier row,
  including the 2026-09 release's rows on NBM, which ran other versions on
  another server and allocation.

## Other releases

This release, [`2026-12-nara-timed`](../2026-12-nara-timed/REPORT.md),
[`2026-12-blockchain-diagnostics`](../2026-12-blockchain-diagnostics/REPORT.md),
[`2026-12-functional-screen`](../2026-12-functional-screen/REPORT.md) and
[`2026-09-scale-diagnostics`](../2026-09-scale-diagnostics/REPORT.md) differ
in instrument, fixture, allocation, version or build. No row of one is
compared with a row of another.

## Audit and reproduction

The rows are a projection of the stage's own ledger (suite
`scale-extension-2026-12`), by the exporter at the commit in `manifest.json`.
Each row names its plan and the plan's digest. The NBM fixture's count comes
from its staged bundle summary and the blockchain fixture's from its verified
SeekParquet manifest (`fixtures.json`, `object_count_source`). The fixture
bytes and the evidence store are private, so the release is auditable, not
independently reproducible. The stage's record:
[`receipts/scale-extension-20261217/RECORD.md`](../../receipts/scale-extension-20261217/RECORD.md).
