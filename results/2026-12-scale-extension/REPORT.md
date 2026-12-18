# The scale extension: four single diagnostics

Release `2026-12-scale-extension` · data as of 2026-12-18 · 4 settled attempts

This is the written companion to the data in this directory. Every number is
quoted from `attempts.jsonl`, `summary.csv`, `fixtures.json` or
`manifest.json` unless the text says where else it comes from, and every
claim names its attempt in a table. Anything the public rows do not carry is
cited to the stage's [record](../../receipts/scale-extension-20261217/RECORD.md).
The instrument is explained once in
[`docs/instrument.md`](../../docs/instrument.md).

## What this release is

Four cells, one scheduled attempt each, under the stage registered in
[`docs/methodology.md`](../../docs/methodology.md), "A scale extension: four
single diagnostics — 2026-12-17". Three tools ran on the NBM fixture
(`noaa-nbm-grib2-pds`) and one on the blockchain fixture
(`aws-public-blockchain`). Every attempt is a diagnostic on an uncalibrated
replay allocation, and each row is a single run.

It is a **diagnostic release**. It keeps each row's raw wall seconds, derives
no rate, and supports no comparison of elapsed times between tools. The
machine-readable ceiling in `manifest.json`:

| flag | value |
| --- | --- |
| `controlled_replay_diagnostics` | `true` |
| `calibrated_replay_benchmark` | `false` |
| `live_s3_performance` | `false` |
| `universal_tool_ranking` | `false` |
| `wall_time_comparison` | `false` |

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

rclone's width 64 is the width of the 2026-09 release's completed row on the
blockchain fixture and one of the widths the 2026-12 screen ran. The limits are the
registered allowances, not estimates, and come from the section rather than
the rows. DataChain runs through a study-authored launcher, and s7cmd's
connect timeout and file limit are in `manifest.json`'s disclosures.

**The NBM instrument.** The NBM fixture is the 2026-09 release's Java-era
Parquet parts, which the Go server reads through its legacy reader without
the listing index. These are the first committed attempts to serve it on a Go
server, under load or otherwise. All three staged the fixture and completed
with bound evidence; nothing here qualifies that reader.

**Expected counts.** The NBM fixture holds no key ending in or starting with
a slash, so each NBM cell expects the staged parts' count. rclone's walk
leaves out a zero-byte key ending in a slash (a source reading), and the
blockchain fixture holds nine, so its cell expects the manifest's count less
nine.

## The four attempts

Each figure below is a raw per-attempt field of a single run. `wall_seconds`
is the attempt's recorded subject wall time against its fixture under the
named image, deadlines and allocation. The release's ceiling permits no
comparison of elapsed times between tools and derives no rates. The tools
return unequal output fields (the table above), and elapsed time includes
each tool's own output work.

Every attempt settled `SUCCEEDED` with evidence `RESULT_BOUND`, replay
evidence `COMPLETE` and both exit codes 0, and every one is `diagnostic`
under `UNCALIBRATED`. CPU seconds are `outcome.user_cpu_seconds` plus
`outcome.system_cpu_seconds`. Requests are `replay.requests_by_shape`, and
overruns come from the record's grading extract; both read `worker_page` /
`pivot_probe` / `structure_probe`, and a dash is a shape the tool sent none of.

| fixture | tool | attempt | rows / expected | `wall_seconds` | subject CPU s | peak RSS KiB | requests by shape | overruns by shape (record) | grade |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| NBM | Swath | `swath.084d2fb2af17.s1` | 66,405,936 / 66,405,936 | 99.876223 | 181.52 | 2,222,592 | 66,839 / 1 / 131 | 0 / 0 / 2 | `PRESSURE_DEGRADED` |
| NBM | DataChain | `datachain.43e98ba5f0de.s1` | 66,405,936 / 66,405,936 | 294.591052 | 845.42 | 126,560 | 68,919 / 8 / 1 | 0 / 0 / 1 | `CAPACITY_FAILED` |
| NBM | s7cmd | `s7cmd.6114b2766a9d.s1` | 66,405,936 / 66,405,936 | 246.677196 | 526.25 | 291,172 | 140,057 / – / 57,224 | 0 / – / 2 | `TIMING_VALID` |
| blockchain | rclone | `rclone.b8b585c7d1a9.s1` | 143,008,665 / 143,008,665 | 772.053433 | 4,458.28 | 2,442,412 | – / – / 295,111 | – / – / 0 | `TIMING_VALID` |

Each count matched its expected count. No attempt was preempted (the
record's reading of the provider exports), and nothing was replaced or
re-run.

## The grades

The grades are as the gate gave them, read against the grade table in
[`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment).
No cause is inferred, and the records hold no per-request timing.

| attempt | grade | the gate's reading (record) |
| --- | --- | --- |
| `swath.084d2fb2af17.s1` | `PRESSURE_DEGRADED` | 2 of 131 structure probes overran, at or above the 1 % gate and under 10 %; every shape's mean was within its deadline |
| `datachain.43e98ba5f0de.s1` | `CAPACITY_FAILED` | its one structure probe overran, so that shape's overruns were 100 %, beyond the 10 % limit |
| `s7cmd.6114b2766a9d.s1` | `TIMING_VALID` | 2 of 57,224 structure probes overran, under the 1 % gate |
| `rclone.b8b585c7d1a9.s1` | `TIMING_VALID` | no overrun |

A grade describes the replay server's own work against its deadlines. It says
nothing about whether the tool succeeded: all four completed with their
expected counts.

## What this release does not establish

- **No comparison.** Each row is one attempt on one Spot VM. Nothing here is a
  median, a spread, a calibrated measurement or a ranking, and no elapsed time
  is compared between tools, between fixtures or with any earlier release.
- **An uncalibrated allocation,** on both fixtures. Nothing here qualifies the
  Go server's legacy reader on NBM.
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
