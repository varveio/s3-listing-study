# The timed NARA stage: canary and the build's qualification, cell by cell

This applies [`docs/methodology.md`](../../docs/methodology.md), *A timed
comparative stage on NARA — 2026-12-17* (its *Order*, steps 1 and 2, and its
per-cell amendment of the qualification rule), to the stage's canary and to
the build's qualification for the stage's six cells. Every figure below is a
field of a committed record, named by attempt id:

- [`canary/`](canary/README.md) (group `canary`),
  [`qual-v060/`](qual-v060/README.md) (group `qual-v060`) and
  [`qual-build/`](qual-build/README.md) (group `qual-build`): each group's
  `receipt.json` (states, exits, bound evidence) and `grading.json` (timing
  grade and its inputs, HTTP counter deltas);
- [`canary/resource-samples.json`](canary/resource-samples.json): the
  canary's six resource samples (time, box vCPUs, the server's and subject's
  observed cpusets and their utilisation), copied unchanged from its
  `result.json`, whose `result_sha256` it carries and `grading.json` records;
- the plans, which fixed the cells, the allocation and each tool's
  request-count declaration before any of this data existed:
  [canary](../../benchmark/plans/campaigns/nara-replay/timed-20261217/canary/nara-1950-census.yaml),
  [qualification-v0.6.0](../../benchmark/plans/campaigns/nara-replay/timed-20261217/qualification-v0.6.0/nara-1950-census.yaml),
  [calibration-candidate](../../benchmark/plans/campaigns/nara-replay/timed-20261217/calibration-candidate/nara-1950-census.yaml).

**Verdict.** The canary passed: the execution path is established. All six
qualification pairs pass. The build is qualified for this stage for all six
cells: Daft, DataChain, ps3, s3p, s7cmd and Swath, each in its registered
configuration. All six go on to the calibration's control arm.

## The run

| | |
| --- | --- |
| v0.6.0 image | `ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d` (Swath v0.6.0) |
| build | `sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0`, from `8506a81af0beb4adbf9ab357fa06c025df5827fa`, image-only configuration ([record](../nara-instrument-qualification-8506a81af0be/RECORD.md)) |
| harness revision | `32f129b6a631a860083e33174a3c591611ccb692`, one toolbox image set for the whole stage (the registered exception) |
| toolbox | `benchmark-toolbox@sha256:ce58b56efbe153aea916f2d224df20580bfd89f12cb8247e412103f9e443f192`, read back from the registry before each dispatch, with `tools/` and `benchmark/src/` unchanged since the revision |
| fixture | `nara-1950-census`, SeekParquet manifest `6ce6d7d12442…c5a0`; staged count 13,540,310, 13,540,306 for Daft's glob and DataChain |
| box | Spot `n4-highcpu-64`, `us-east1-b`, all thirteen attempts |
| allocation | server 16 vCPU / 32 GiB on cpus `0-7,32-39`; subject 8 vCPU / 16 GiB on cpus `8-11,40-43`; limit 1,800 s, `maxRunDuration` 3,005 s |
| deadlines | `worker_page` 86 ms, `pivot_probe` 44 ms, `structure_probe` 50 ms, scale 1.0, no jitter |
| ledger | the stage's own suite, `timed-nara-2026-12`; terms [`timed-nara-2026-12.terms.yaml`](../../benchmark/plans/campaigns/timed-nara-2026-12.terms.yaml) |
| attempts | canary dispatched 2026-12-17 14:40 UTC; the twelve qualification attempts in one sitting, two submits at 14:49 UTC; every one `SUCCEEDED`, none preempted (read from the provider exports with the runbook's reader), none a replacement |

The receipts show each pair differing as declared: in `resolved_cases`, the
`qual-build` cases differ from the `qual-v060` ones only in
`replay.backend.server_image_uri`.

## Step 1: the canary

`datachain.2e5114becfc9.s1`, `purpose: canary`, on v0.6.0. The methodology's
conditions, read from `canary/`:

| condition | reading |
| --- | --- |
| subject exit, worker exit | 0, 0 |
| row count, row-count error | 13,540,306 (DataChain's staged count), none |
| evidence | `RESULT_BOUND`; replay evidence `COMPLETE` |
| resource samples name the rendered cpusets | 6 samples ([`canary/resource-samples.json`](canary/resource-samples.json)), each with `box_vcpus` 64, `server_cpuset` `0-7,32-39`, `subject_cpuset` `8-11,40-43` |
| grade (recorded, not required) | `TIMING_VALID`; 0 of 6 samples at or above 0.9 replay CPU |

It passed, so s3p's fallback canary did not run.

**CPU topology.** The harness evidence does not record the host's CPU
topology: no attempt's `result.json` or receipt carries thread-sibling or
core-id data, and the job's logs carry none. What it shows (for the canary, in
`canary/resource-samples.json`) is the box width (64) and the exact cpusets
each sample observed, which are the ones the
allocator renders. That the two cpusets sit on disjoint physical cores rests
on the allocator's model (harness source,
`benchmark/src/benchmark/replay.py`, `allocation_cpu_sets`: on N4 the sibling
of logical CPU *i* is *i* + box/2, here *i* + 32) and on the N4 topology
receipt behind the methodology's *CPU-isolation correction, 2026-08-28*,
which was not taken on `n4-highcpu-64`. Nothing in this stage observed the
topology of this machine type.

## Step 2: the twelve attempts

Source: each attempt's `grading.json` entry (exits, evidence and replay state,
row count, HTTP counters, grade, resource samples, wall, peak RSS) and its
`receipt.json` entry (`evidence.replay.fixture_rows`: 13,540,310 for every
attempt, verified against the manifest; row-count difference 0, or −4 for
Daft and DataChain, which omit the four directory markers). Request counts
by shape are the gate's per-shape `requests`, from the server's own request
meters, given as `worker_page` / `pivot_probe` / `structure_probe`; a dash is
a shape the attempt sent none of. Status classes are the positive deltas of
`swath.replay.protocol.http.requests` by `status_class`; the untagged
`swath.replay.http.errors` delta was 0 on every attempt.

| side | cell | attempt | exits | evidence | rows | status classes | requests by shape | grade | samples (≥ 0.9) |
| --- | --- | --- | --- | --- | ---: | --- | --- | --- | ---: |
| v0.6.0 | daft glob-jsonl c8 | `daft.73b32c7b5afc.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 | 2xx 14,052 | 13,456 / – / 596 | `TIMING_VALID` | 61 (0) |
| build | daft glob-jsonl c8 | `daft.5c7a4eed8e64.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 | 2xx 14,052 | 13,456 / – / 596 | `TIMING_VALID` | 62 (0) |
| v0.6.0 | datachain list-storage-tsv, range on | `datachain.2e5114becfc9.s2` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 | 2xx 15,609 | 15,600 / 8 / 1 | `TIMING_VALID` | 6 (0) |
| build | datachain list-storage-tsv, range on | `datachain.c2cebc5b6ac1.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 | 2xx 15,499 | 15,490 / 8 / 1 | `TIMING_VALID` | 6 (0) |
| v0.6.0 | ps3 list, prefix count 500 | `ps3.a6a08b689b38.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 97,403; 4xx 1 | 97,403 / – / – | `TIMING_VALID` | 64 (0) |
| build | ps3 list, prefix count 500 | `ps3.2aa24f457863.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 95,207; 4xx 1 | 95,207 / – / – | `TIMING_VALID` | 69 (0) |
| v0.6.0 | s3p ls-raw c100 | `s3p.ffb42eb6cf9a.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 26,216 | 26,216 / – / – | `TIMING_VALID` | 36 (0) |
| build | s3p ls-raw c100 | `s3p.865e822d0000.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 26,216 | 26,216 / – / – | `TIMING_VALID` | 35 (0) |
| v0.6.0 | s7cmd recursive-tsv-nosort c64, d2 | `s7cmd.5a442971ff05.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 252,575 | 252,100 / – / 475 | `TIMING_VALID` | 34 (0) |
| build | s7cmd recursive-tsv-nosort c64, d2 | `s7cmd.35b21be560f2.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 252,575 | 252,100 / – / 475 | `TIMING_VALID` | 34 (0) |
| v0.6.0 | swath list-tsv c16 | `swath.2f486c8a6f0b.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 13,781 | 13,756 / 13 / 12 | `TIMING_VALID` | 7 (0) |
| build | swath list-tsv c16 | `swath.cd6388a969f8.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 13,838 | 13,805 / 13 / 20 | `TIMING_VALID` | 7 (0) |

No shape of any attempt had an overrun. Wall times and peak RSS are in
`grading.json`. Subject CPU seconds (`execution.user_cpu_seconds` and
`execution.system_cpu_seconds`) are only in each attempt's `result.json`,
which is not committed here; any CPU figure is the operator's reading of those
records, bound by the `result_sha256` in `grading.json`. This page compares
nothing by any of them.

## The six pairs

The conditions are the qualification rule's (rule 3), as the stage's section
restates them: both sides exit clean with bound, complete evidence; both list
the same row count, equal to the staged count; the same set of HTTP status
classes with a positive count; request counts by shape equal where declared
deterministic (Daft, s3p, s7cmd) and, where banded (DataChain, ps3, Swath),
each shape within max(5 % of the v0.6.0 side's count, 10 requests); and the
build's side graded `TIMING_VALID`.

| cell | clean, bound, complete | rows = staged | status classes | request counts by shape | build's grade | pair |
| --- | --- | --- | --- | --- | --- | --- |
| daft | yes / yes | 13,540,306 both = 13,540,306 | {2xx} both | deterministic: 13,456 = 13,456; 0 = 0; 596 = 596 | `TIMING_VALID` | **pass** |
| datachain | yes / yes | 13,540,306 both = 13,540,306 | {2xx} both | banded: \|15,490 − 15,600\| = 110 ≤ max(780, 10) = 780; \|8 − 8\| = 0 ≤ 10; \|1 − 1\| = 0 ≤ 10 | `TIMING_VALID` | **pass** |
| ps3 | yes / yes | 13,540,310 both = 13,540,310 | {2xx, 4xx} both | banded: \|95,207 − 97,403\| = 2,196 ≤ max(4,870.15, 10) = 4,870.15; 0 and 0 for the other shapes | `TIMING_VALID` | **pass** |
| s3p | yes / yes | 13,540,310 both = 13,540,310 | {2xx} both | deterministic: 26,216 = 26,216; 0 = 0; 0 = 0 | `TIMING_VALID` | **pass** |
| s7cmd | yes / yes | 13,540,310 both = 13,540,310 | {2xx} both | deterministic: 252,100 = 252,100; 0 = 0; 475 = 475 | `TIMING_VALID` | **pass** |
| swath | yes / yes | 13,540,310 both = 13,540,310 | {2xx} both | banded: \|13,805 − 13,756\| = 49 ≤ max(687.8, 10) = 687.8; \|13 − 13\| = 0 ≤ 10; \|20 − 12\| = 8 ≤ max(0.6, 10) = 10 | `TIMING_VALID` | **pass** |

No side was `INSUFFICIENT_EVIDENCE`, and no attempt was preempted or refused,
so no replacement was owed. The build is qualified for this stage for each
of the six cells, independently, under the stage's per-cell amendment of
rule 4.

## Deviations from the procedure

- **Committed, not yet reviewed, before the control.** The methodology asks
  that this record be committed as a receipt with a record page before
  anything further is dispatched (*Order*, step 2); that was met: it was
  committed (on the branch that carries it) before the control arm was
  dispatched. The runbook (*Stages that are not rungs*, the timed NARA stage)
  says "committed through review"; this record had not been through review
  when the control was dispatched. That is a deviation from the runbook.
- **The signed tools' first use in this ledger.** ps3 and s3p sign. The
  runbook's step 2 asks for each signing tool's latest passing signed attempt
  from an earlier group; this stage's ledger had none before the
  qualification. The check relied instead on the 2026-12 screen ledger's
  latest signed passes, `ps3.e6de221da23e.s1` (the FourCast screen controls,
  [record](../fourcast-screen-controls-20261217/RECORD.md)) and
  `s3p.62877bf517c9.s1` (the live stage,
  [record](../noaa-nws-fourcastnetgfs-pds-live-20261217/RECORD.md)), taken with
  the same settings entry for the secret; no signed canary ran first. Both
  tools' attempts here ran signed and completed.

## Observations

Figures from the tables above, stated without a cause.

- **ps3's 4xx.** Each ps3 attempt recorded one 4xx answer, as every completed
  ps3 attempt of the screen did; the methodology's *Exclusions* asks that each
  ps3 attempt here report its status classes, and they are above. The request
  total is one above the `worker_page` count on both sides.
- **The banded counts moved.** DataChain's `worker_page` count differed by
  110 between the sides, ps3's by 2,196, Swath's by 49, and Swath's
  `structure_probe` count by 8 (12 and 20), within each band. Daft's, s3p's
  and s7cmd's counts were equal, as declared.
- **Sample counts.** DataChain's two attempts and the canary had 6 resource
  samples each and Swath's two had 7, against the gate's minimum of five. The
  consequence is the methodology's: a measurement of either configuration
  that comes back `INSUFFICIENT_EVIDENCE` is invalid, with no retry and no
  substitution, and a configuration left with fewer than three valid
  measurements has no published elapsed-time figure.
- **s7cmd on v0.6.0.** At this allocation the v0.6.0 side of the s7cmd cell
  was graded `TIMING_VALID` with 0 of 475 `structure_probe` requests over
  their deadline; at `n4-highcpu-8` with a 4 vCPU server the same
  configuration on the same image was graded `CAPACITY_FAILED` twice
  (`s7cmd.13d9eeb44e9a.s1`, `s7cmd.d7b231ca3105.s1`).

## What this does not establish

- It qualifies the build for six configurations on one fixture, at one
  allocation (subject 8 vCPU, server 16 vCPU on `n4-highcpu-64`), with one
  attempt per side. A Spot VM against another; a pass does not show the sides
  agree on every host.
- Nothing here calibrates a cell: calibration is the control arm's pairing
  with each build-side attempt above, read after this record is committed.
- The host's CPU topology was not observed (step 1, above).
- The rows are diagnostic and uncalibrated. They rank nothing, and nothing on
  this page compares tools or images by elapsed time.
