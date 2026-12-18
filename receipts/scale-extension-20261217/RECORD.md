# The scale extension: four single diagnostics

This applies [`docs/methodology.md`](../../docs/methodology.md), *A scale
extension: four single diagnostics — 2026-12-17*, to the four attempts it
registers. Each is one diagnostic on an uncalibrated replay allocation, and
each figure below is a single run. Every figure is a field of a committed
record, named by attempt id, unless it is marked as an operator reading. The
committed records are:

- [`nbm/`](nbm/README.md) (group `nbm`) and [`blockchain/`](blockchain/README.md)
  (group `rclone-bc`): each group's `receipt.json` and `grading.json`;
- [`cpu-seconds.json`](cpu-seconds.json): every attempt's subject CPU seconds
  (user plus system), copied unchanged from its `result.json` and bound to
  the `result_sha256` that `grading.json` records;
- the plans:
  [NBM](../../benchmark/plans/campaigns/nbm-replay/scale-extension-20261217/noaa-nbm-grib2-pds.yaml)
  and
  [blockchain](../../benchmark/plans/campaigns/aws-public-blockchain-replay/scale-extension-20261217/aws-public-blockchain.yaml).

**Outcome.** All four attempts completed, and each returned its expected row
count with its evidence bound. None was preempted, and nothing was replaced or
re-run. The grades: s7cmd on NBM and rclone on blockchain were
`TIMING_VALID`; Swath on NBM was `PRESSURE_DEGRADED`; DataChain on NBM was
`CAPACITY_FAILED`. The rclone cell's reserve fitted, and it ran.

## The run

| | |
| --- | --- |
| replay image | the released Swath v0.6.0, `ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d` |
| harness revision, toolbox | `6525d63d99c95cba512671e71699102e2ead7724`, `benchmark-toolbox@sha256:642e9886344b1af0bd1977a778005be76fa37c00a5d9952ae8ed7d2475fc793b`. This is the stage's one image set, built at its first dispatch and reused for the second. Before each dispatch, its digest was read back from the registry and `tools/` and `benchmark/src/` were confirmed unchanged since that revision |
| fixtures | NBM: the 2026-09 release's four Java-era parts; their digest was recomputed with `benchmark.replay_fixture --expect` and equals the plan's `de7e0487…624a`. Blockchain: SeekParquet manifest `c4a42eb4e7fb…2b29`, hashed |
| deadlines | NBM 87 / 37 / 51 ms; blockchain 94 / 46 / 55 ms (`worker_page` / `pivot_probe` / `structure_probe`). Scale 1.0, no jitter |
| box, allocation | Spot `n4-highcpu-64`, one fresh VM per attempt. Server 16 vCPU / 32 GiB on cpus `0-7,32-39`; subject 8 vCPU / 16 GiB on `8-11,40-43`. Every resource sample of every attempt names these cpusets and `box_vcpus` 64 |
| limits | Swath and DataChain 1,800 s (rendered `maxRunDuration` 3,005 s); s7cmd 7,200 s (8,405 s); rclone 3,000 s (4,205 s) |
| ledger | its own suite, `scale-extension-2026-12`, under [`scale-extension-2026-12.terms.yaml`](../../benchmark/plans/campaigns/scale-extension-2026-12.terms.yaml) |
| dispatches | NBM's three cases in one dispatch, 2026-12-17 23:27 UTC. The rclone case at 23:55 UTC, after they settled. Every request rendered on Spot with `"maxRetryCount":0` |

## The four attempts

Sources:

- each attempt's grading entry: exits, evidence and replay state, row
  count, HTTP status-class deltas, per-shape requests, overruns and mean
  ratio, grade, resource samples, `wall_seconds`, peak RSS;
- `cpu-seconds.json`;
- the provider exports, an operator reading: the provider state, Spot
  preemption read with the runbook's reader, and the job's run time
  (`status.runDuration`) against its rendered `maxRunDuration`.

Every attempt exited 0 in both subject and worker, recorded no row-count
error, had evidence `RESULT_BOUND` and replay evidence `COMPLETE`, and every
response was 2xx. No resource sample was at or above 0.9 replay CPU. Requests
by shape are `worker_page` / `pivot_probe` / `structure_probe`; a dash means
the tool sent none of that shape.

| attempt | fixture | tool, configuration | rows / expected | grade | wall s | subject CPU s | peak RSS KiB | samples | requests by shape | overruns by shape | preempted | job run s / limit (operator) |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| `swath.084d2fb2af17.s1` | NBM | Swath `list-tsv` c64 | 66,405,936 / 66,405,936 | `PRESSURE_DEGRADED` | 99.876223 | 181.52 | 2,222,592 | 9 | 66,839 / 1 / 131 | 0 / 0 / 2 | no | 1,229 / 3,005 |
| `datachain.43e98ba5f0de.s1` | NBM | DataChain `list-storage-tsv`, range on | 66,405,936 / 66,405,936 | `CAPACITY_FAILED` | 294.591052 | 845.42 | 126,560 | 29 | 68,919 / 8 / 1 | 0 / 0 / 1 | no | 1,135 / 3,005 |
| `s7cmd.6114b2766a9d.s1` | NBM | s7cmd `recursive-tsv-nosort` c64, depth 2 | 66,405,936 / 66,405,936 | `TIMING_VALID` | 246.677196 | 526.25 | 291,172 | 24 | 140,057 / – / 57,224 | 0 / – / 2 | no | 851 / 8,405 |
| `rclone.b8b585c7d1a9.s1` | blockchain | rclone `recursive-walk` c64 | 143,008,665 / 143,008,665 | `TIMING_VALID` | 772.053433 | 4,458.28 | 2,442,412 | 77 | – / – / 295,111 | – / – / 0 | no | 1,592 / 4,205 |

Per-shape mean ratios (grading entry, `replay_timing_detail.shapes`):

| attempt | `worker_page` | `pivot_probe` | `structure_probe` |
| --- | ---: | ---: | ---: |
| `swath.084d2fb2af17.s1` | 0.0027 | 0.0011 | 0.0344 |
| `datachain.43e98ba5f0de.s1` | 0.0025 | 0.0120 | 1.1632 |
| `s7cmd.6114b2766a9d.s1` | 0.0073 | – | 0.0045 |
| `rclone.b8b585c7d1a9.s1` | – | – | 0.0260 |

**The two attempts not graded `TIMING_VALID`**, read against the grade table
in [`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment):

- **Swath.** 2 of its 131 `structure_probe` requests overran, which is
  1.53 %: at or above the 1 % gate and under 10 %. Every shape's mean is
  within its deadline, so the attempt is `PRESSURE_DEGRADED`.
- **DataChain.** It sent one `structure_probe`. It overran, with a mean of
  59.3 ms against 51 ms (ratio 1.163). One overrun in one request is 100 %
  overruns, beyond the 10 % limit, so the attempt is `CAPACITY_FAILED`.

In both, `worker_page` and `pivot_probe` had no overrun. The grades are
recorded as the gate gave them, and no cause is inferred.

## The instrument on NBM

This was the first committed attempt to serve this fixture's Java-era parts
on a Go server. All three NBM attempts staged the fixture and
completed with the parts' full count and bound evidence. The worker's
readiness check found the server ready at its first attempt, and the server
recorded no replay errors. Both readings come from each `result.json`'s
`replay_evidence`; the files are not committed but are bound by
`result_sha256`, so they are operator readings. Every response was 2xx. The
only deadline misses were the five `structure_probe` overruns above; the
records hold no per-request timing, so when in each run they happened is not
recorded.

## Spend and attempts

Four attempts of the terms' five. Settled spend is USD 2.04 over four provider
job records, creation to terminal transition, against the USD 6.92 ceiling.
This is an operator reading from the reserve calculator. The NBM dispatch's
reserve was USD 6.51. The rclone reserve was taken after NBM settled, with the
stage's spend then USD 1.38; it reserved USD 3.30 in all, and fitted.

## What this does not establish

- Each row is one attempt on one Spot VM. Nothing here is a median, a spread,
  a calibrated measurement or a ranking. Elapsed times are not compared
  between tools, between fixtures or with any earlier stage.
- The allocation is uncalibrated on both fixtures for this stage, and nothing
  here qualifies the Go server's legacy reader on NBM. A `TIMING_VALID` grade
  does not show that clients saw the deadlines
  ([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
- These attempts change no eligibility, qualification, calibration or
  selection of any earlier stage, and reclassify no earlier row. That
  includes the 2026-09 release's NBM failures, which ran other versions on
  another server and allocation.
- Nothing here is a statement about live-S3 performance.
