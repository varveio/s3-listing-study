# Qualification of the replay build from Swath `main` at 8506a81af0be

This applies the methodology's rule for replay instruments built from Swath
`main` ([`docs/methodology.md`](../../docs/methodology.md), *Instrument builds
from Swath `main` — 2026-12-16*, as amended by *Instrument qualification by
configuration — 2026-12-17*) to the qualification its plans declared. Every
figure below is a field of a committed record, named by attempt id:

- [`old/`](old/README.md) (group `qual-old`), [`new-a/`](new-a/README.md)
  (group `qual-new-a`) and [`new-b/`](new-b/README.md) (group `qual-new-b`):
  each arm's `receipt.json` (states, exits, bound evidence including the
  server's listing-index counters) and `grading.json` (timing grade and its
  inputs, HTTP counter deltas);
- the plans, which declared the cells, the determinism of each tool's request
  counts, the pass conditions and the precedence before any of this data
  existed:
  [old](../../benchmark/plans/campaigns/nara-replay/instrument-qualification-8506a81af0be/old/nara-1950-census.yaml),
  [new-a](../../benchmark/plans/campaigns/nara-replay/instrument-qualification-8506a81af0be/new-a/nara-1950-census.yaml),
  [new-b](../../benchmark/plans/campaigns/nara-replay/instrument-qualification-8506a81af0be/new-b/nara-1950-census.yaml).

**Verdict.** All four pairs pass. Both new arms qualify. By the plans'
precedence, later stages use the build in configuration **new-a**: the image
with the old arm's allocation and the options only the build takes at their
defaults.

## The run

| | |
| --- | --- |
| old image | `ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d` (Swath v0.6.0) |
| build | `sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0`, from `8506a81af0beb4adbf9ab357fa06c025df5827fa` ([record](../../docs/instrument.md#a-go-server-built-from-swath-main)) |
| harness revision | `93c413c4bbedb2e20df3b377afd802f6cd4ecdf0` |
| toolbox | `benchmark-toolbox@sha256:dc5866dfe772fa40f01b5abb37aab006b2c8d0fdc24cc857dfda551632e773fa` |
| fixture | `nara-1950-census`, SeekParquet manifest `6ce6d7d12442…c5a0`; staged count 13,540,310 |
| box | `n4-highcpu-8`, Spot, `us-east1-b`, all six; subject 2 vCPU, server 4 vCPU / 4 GiB |
| deadlines | `worker_page` 86 ms, `pivot_probe` 44 ms, `structure_probe` 50 ms |
| attempts | six, recorded 2026-12-17 01:11:36 to 01:11:39 UTC; every one `planned`, none a replacement |

The receipts show each pair differing as declared: in `resolved_cases`, the
new-a cases differ from the old ones only in `replay.backend.server_image_uri`,
and the new-b cases only in that and the two declared allocation fields,
`replay_list_index_max_changes_per_page: 1000000` and
`replay_list_index_max_bytes: 268435456`.

## The six attempts

Source: each attempt's `grading.json` entry (exits, evidence and replay
state, row count, HTTP counters, grade, resource samples, wall) and its
`receipt.json` entry (`evidence.replay.fixture_rows`). Request counts by shape
are the gate's per-shape `requests`, from the server's own request meters; a
dash is a shape the attempt sent none of. The status classes are the deltas of
`swath.replay.protocol.http.requests` by `status_class`; the 5xx column is the
untagged `swath.replay.http.errors` delta.

| arm | attempt | subject / worker exit | evidence | rows | status classes | `worker_page` | `pivot_probe` | `structure_probe` | 5xx | grade | resource samples | wall s |
| --- | --- | --- | --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| old | `s7cmd.d7b231ca3105.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 252,575 | 252,100 | – | 475 | 0 | `CAPACITY_FAILED` | 35 | 355.86 |
| old | `s3p.099244649241.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 26,216 | 26,216 | – | – | 0 | `TIMING_VALID` | 36 | 367.29 |
| new-a | `s7cmd.24e2e5261d92.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 252,575 | 252,100 | – | 475 | 0 | `TIMING_VALID` | 35 | 356.30 |
| new-a | `s3p.d83137f25469.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 26,216 | 26,216 | – | – | 0 | `TIMING_VALID` | 37 | 371.63 |
| new-b | `s7cmd.db0e3fd007c9.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 252,575 | 252,100 | – | 475 | 0 | `TIMING_VALID` | 35 | 355.23 |
| new-b | `s3p.0d74940a3dbf.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 26,216 | 26,216 | – | – | 0 | `TIMING_VALID` | 39 | 396.96 |

Every attempt's `fixture_rows` reads 13,540,310, verified against the
manifest, with a row-count difference of 0. Each `result_sha256` in
`grading.json` equals the receipt's. Wall times are listed as recorded; this
qualification compares no tool or arm by wall time.

### Timing grade inputs

Source: `grading.json`, `replay_timing_detail`. No attempt had a sample at or
above the gate's high-CPU threshold (0.9): `high_cpu_samples` is 0 in all six.

| arm | attempt | shape | deadline ms | requests | `request_mean_ms` | `mean_ratio` | overruns | `overrun_fraction` |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| old | `s7cmd.d7b231ca3105.s1` | `worker_page` | 86 | 252,100 | 0.94 | 0.011 | 0 | 0 |
| old | `s7cmd.d7b231ca3105.s1` | `structure_probe` | 50 | 475 | 28.23 | 0.565 | 100 | 0.2105 |
| old | `s3p.099244649241.s1` | `worker_page` | 86 | 26,216 | 2.06 | 0.024 | 0 | 0 |
| new-a | `s7cmd.24e2e5261d92.s1` | `worker_page` | 86 | 252,100 | 0.83 | 0.010 | 0 | 0 |
| new-a | `s7cmd.24e2e5261d92.s1` | `structure_probe` | 50 | 475 | 9.00 | 0.180 | 2 | 0.0042 |
| new-a | `s3p.d83137f25469.s1` | `worker_page` | 86 | 26,216 | 1.30 | 0.015 | 0 | 0 |
| new-b | `s7cmd.db0e3fd007c9.s1` | `worker_page` | 86 | 252,100 | 0.64 | 0.007 | 0 | 0 |
| new-b | `s7cmd.db0e3fd007c9.s1` | `structure_probe` | 50 | 475 | 1.60 | 0.032 | 0 | 0 |
| new-b | `s3p.0d74940a3dbf.s1` | `worker_page` | 86 | 26,216 | 1.57 | 0.018 | 0 | 0 |

The gate's thresholds (harness source, `benchmark/src/benchmark/replay.py`,
`TIMING_GATE_*`): a shape is valid below an overrun fraction of 0.01 with a
mean ratio at most 1.10, and fails capacity above 0.10 or above 1.25.

### Listing index

Source: each attempt's bound evidence in `receipt.json`,
`evidence.replay.list_index` (build gauges fixed at server startup; skips and
declines as deltas over the subject run). Every attempt's outcome is
`index_in_use` with no reasons.

| arm | attempt | entries | bytes | budget (`max_bytes`) | budget exhausted | `max_changes_per_page` gauge | groups indexed / skipped / failed | skips | declines (dense page / missing group / unsafe run) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| old | `s7cmd.d7b231ca3105.s1` | 15,956 | 2,104,768 | 67,108,864 | 0 | not published | 40 / 0 / 0 | 1,790 | 243,793 / 0 / 0 |
| old | `s3p.099244649241.s1` | 15,956 | 2,104,768 | 67,108,864 | 0 | not published | 40 / 0 / 0 | 0 | 0 / 0 / 0 |
| new-a | `s7cmd.24e2e5261d92.s1` | 15,956 | 2,104,768 | 67,108,864 | 0 | 8 | 40 / 0 / 0 | 1,790 | 243,793 / 0 / 0 |
| new-a | `s3p.d83137f25469.s1` | 15,956 | 2,104,768 | 67,108,864 | 0 | 8 | 40 / 0 / 0 | 0 | 0 / 0 / 0 |
| new-b | `s7cmd.db0e3fd007c9.s1` | 481,339 | 67,124,672 | 268,435,456 | 0 | 1,000,000 | 40 / 0 / 0 | 245,583 | 0 / 0 / 0 |
| new-b | `s3p.0d74940a3dbf.s1` | 481,339 | 67,124,672 | 268,435,456 | 0 | 1,000,000 | 40 / 0 / 0 | 0 | 0 / 0 / 0 |

## The four pairs

The pass conditions are rule 3's (quoted in full in each plan's header). The
plans declared both tools' request counts by shape deterministic on this
fixture, with no band, so the counts must be equal.

| pair | cell | clean exits, bound and complete evidence | same row count, = staged 13,540,310 | same HTTP status classes | request counts by shape equal | build's side `TIMING_VALID` | pair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| (old, new-a) | s7cmd recursive-tsv-nosort, depth 2, width 64: `s7cmd.d7b231ca3105.s1` / `s7cmd.24e2e5261d92.s1` | yes / yes | 13,540,310 both | 2xx only, both | 252,100 / – / 475, both | yes | **pass** |
| (old, new-a) | s3p ls-raw, width 100: `s3p.099244649241.s1` / `s3p.d83137f25469.s1` | yes / yes | 13,540,310 both | 2xx only, both | 26,216 / – / –, both | yes | **pass** |
| (old, new-b) | s7cmd recursive-tsv-nosort, depth 2, width 64: `s7cmd.d7b231ca3105.s1` / `s7cmd.db0e3fd007c9.s1` | yes / yes | 13,540,310 both | 2xx only, both | 252,100 / – / 475, both | yes | **pass** |
| (old, new-b) | s3p ls-raw, width 100: `s3p.099244649241.s1` / `s3p.0d74940a3dbf.s1` | yes / yes | 13,540,310 both | 2xx only, both | 26,216 / – / –, both | yes | **pass** |

Request counts are given as `worker_page` / `pivot_probe` / `structure_probe`.
No side was `INSUFFICIENT_EVIDENCE`, and no attempt was preempted or refused,
so rule 2's one replacement was not used.

**The old side's grade.** The old image's s7cmd attempt,
`s7cmd.d7b231ca3105.s1`, is graded `CAPACITY_FAILED`: 100 of its 475
`structure_probe` requests overran their 50 ms deadline (overrun fraction
0.2105, above the gate's 0.10). Rule 3 grades only the build's side: its last
timing condition reads "and the build's side is graded `TIMING_VALID`", and the
only grade it states for either side is "A side the gate cannot grade
(`INSUFFICIENT_EVIDENCE`) does not pass." `CAPACITY_FAILED` is a grade, so
the old side meets every condition that applies to it, and both s7cmd pairs
pass. The same configuration on the same image was also graded
`CAPACITY_FAILED` in the NARA rung (`s7cmd.13d9eeb44e9a.s1`,
[`../nara-go-screen-20261216/RUNG.md`](../nara-go-screen-20261216/RUNG.md)).

## Per arm, and the precedence

| arm | (old, arm) s7cmd | (old, arm) s3p | qualified |
| --- | --- | --- | --- |
| new-a | pass | pass | yes |
| new-b | pass | pass | yes |

This is the first row of the outcome table each plan's header fixed before
dispatch (P P P P: new-a qualified, new-b qualified, later stages use the
build, new-a). The precedence the plans state is "new-a if it qualifies;
otherwise new-b if it qualifies; otherwise later stages stay on v0.6.0". new-a
qualifies, so:

**The qualified configuration is new-a**: the build
`sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0` with
the old arm's resolved allocation and controls, and the options only the build
takes (`replay_list_index_max_changes_per_page`, `head_object`) left at their
defaults: no density cap stated (the server's default, which its gauge reports
as 8) and HeadObject off. new-b also qualified; by the precedence, later
stages do not use it.

## Observations

These are figures from the tables above, stated without a cause.

- **Structure probes.** In the s7cmd cell, which the plans name as the widest
  delimiter cell in use, 100 of 475 `structure_probe` requests overran on the old image, 2
  of 475 on new-a and none on new-b. `worker_page` requests overran on no
  attempt.
- **s3p exercised plain-page serving only.** All three s3p attempts sent only
  `worker_page` requests (26,216 each), and on every arm the index recorded 0
  skips and 0 declines over the run. The index was built on each server, but
  these cells did not read through it; they say nothing about the build's
  delimiter path.
- **The s7cmd cell's index counters.** On old and new-a, 1,790 skips and
  243,793 dense-page declines each. On new-b, 245,583 skips (the sum of those
  two figures) and no declines.
- **new-b's index.** 481,339 entries in 67,124,672 bytes against a budget of
  268,435,456, with the budget not exhausted and all 40 groups indexed; old and
  new-a built 15,956 entries in 2,104,768 bytes against 67,108,864.

## What this does not establish

- It qualifies two configurations of one build on one fixture (NARA,
  `nara-1950-census`), one box size (`n4-highcpu-8`, subject 2 vCPU, server
  4 vCPU) and one attempt per side. It says nothing about other fixtures,
  other boxes or allocations, wider delimiter bursts than s7cmd's width 64 at
  depth 2, or the build's behaviour with options outside the two declared
  arms.
- HeadObject was off throughout. Nothing here covers `--head-object` or a
  `head_object` deadline.
- The s3p cells did not exercise the listing index (see above).
- The rows are diagnostic, uncalibrated replay runs. They rank nothing, and no
  wall time on this page is a comparison between tools or between images.
- Rows recorded on v0.6.0 are not restated (rule 5).
