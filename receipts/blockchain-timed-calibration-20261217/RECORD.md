# The timed blockchain stage: candidates and calibration

This applies [`docs/methodology.md`](../../docs/methodology.md), *A timed
stage on the blockchain fixture — 2026-12-17* (its *Order*, steps 1 to 3),
and, where it says nothing, *A timed comparative stage on NARA — 2026-12-17*
(the calibration rule and its ±10 % band), to the stage's two candidate
attempts and two control attempts. Every figure below is a field of a
committed record, named by attempt id, except each job's run time, which is
the operator's reading of the provider's job export (`status.runDuration`)
and is not committed; its limit, the rendered `maxRunDuration`, is in the
receipt. The committed records:

- [`candidate/`](candidate/README.md) (group `cand`) and
  [`control/`](control/README.md) (group `ctrl`): each group's `receipt.json`
  and `grading.json`;
- [`resource-samples.json`](resource-samples.json): every attempt's resource
  samples (time, box vCPUs, the server's and subject's observed cpusets and
  their utilisation), and [`cpu-seconds.json`](cpu-seconds.json): every
  attempt's subject CPU seconds, each copied unchanged from its `result.json`
  and bound to its `result_sha256`, which `grading.json` records;
- the plans:
  [calibration-candidate](../../benchmark/plans/campaigns/aws-public-blockchain-replay/timed-20261217/calibration-candidate/aws-public-blockchain.yaml)
  and
  [calibration-control](../../benchmark/plans/campaigns/aws-public-blockchain-replay/timed-20261217/calibration-control/aws-public-blockchain.yaml).

**Verdict.** Both candidates completed with their staged counts and were
graded `TIMING_VALID`, so both tools went on to a control. Both calibration
pairs pass. DataChain (`list-storage-tsv`, `range_listing` on) and Swath
(`list-tsv` at width 64) are calibrated at the candidate allocation, and each
has a case in the stage's
[measurement plan](../../benchmark/plans/campaigns/aws-public-blockchain-replay/timed-20261217/measurement/aws-public-blockchain.yaml).

## The run

| | |
| --- | --- |
| replay image | the released Swath v0.6.0, `ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d`; no qualification pair, as the section registers |
| harness revision, toolbox | `ebdf64b62a901a5b062c4e3488da8488bf8a7200`, `benchmark-toolbox@sha256:2ad1bf8e43f8db31f3df1870624a011cb6383fe926a538aaedef0cd3ad056d3e`: the stage's one image set, built at its first dispatch; before each dispatch its digest was read back from the registry and `tools/` and `benchmark/src/` were confirmed unchanged since that revision |
| fixture | `aws-public-blockchain`, SeekParquet manifest `c4a42eb4e7fb…2b29`; staged counts Swath 143,008,674, DataChain 143,008,665 |
| deadlines | `worker_page` 94 ms, `pivot_probe` 46 ms, `structure_probe` 55 ms, scale 1.0, no jitter |
| box | Spot `n4-highcpu-64`, `us-east1-b`, one VM per attempt |
| allocation | candidate: server 16 vCPU / 32 GiB on cpus `0-7,32-39`, subject 8 vCPU / 16 GiB on `8-11,40-43`; control: server 48 vCPU / 96 GiB on `0-23,32-55`, subject on `24-27,56-59`; every resource sample of every attempt names its arm's cpusets and `box_vcpus` 64 ([`resource-samples.json`](resource-samples.json)) |
| limits | Swath 1,800 s (rendered `maxRunDuration` 3,005 s); DataChain 3,000 s (rendered 4,205 s) |
| ledger | the stage's own suite, `timed-blockchain-2026-12`, under [`timed-blockchain-2026-12.terms.yaml`](../../benchmark/plans/campaigns/timed-blockchain-2026-12.terms.yaml) |
| attempts | candidates submitted 2026-12-17 17:46 UTC in one dispatch, controls 18:39 UTC in one dispatch with `--case` for both tools; every one `SUCCEEDED`, none preempted (read from the provider exports with the runbook's reader), none a replacement |

## The four attempts

Source: each attempt's grading entry (exits, evidence and replay state, row
count, HTTP status-class deltas, per-shape requests and mean ratio, grade,
resource samples, `wall_seconds`, peak RSS), `cpu-seconds.json` (subject CPU
seconds, user plus system), and the provider exports (the job's run time,
`status.runDuration`, against its rendered `maxRunDuration`). Requests by
shape are `worker_page` / `pivot_probe` / `structure_probe`. No shape of any
attempt had an overrun; no resource sample was at or above 0.9 replay CPU;
the untagged 5xx delta was 0 on every attempt.

| arm | tool | attempt | exits | evidence | rows = staged | status classes | requests by shape | grade | samples | subject CPU s | peak RSS KiB | job run s / limit |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |
| candidate | datachain | `datachain.741c9dbedbd5.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 143,008,665 = 143,008,665 | 2xx 146,236 | 146,227 / 8 / 1 | `TIMING_VALID` | 59 | 1,815.94 | 136,452 | 2,085 / 4,205 |
| candidate | swath | `swath.2e2c8875337c.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 143,008,674 = 143,008,674 | 2xx 146,450 | 145,323 / 10 / 1,117 | `TIMING_VALID` | 26 | 456.08 | 2,248,720 | 2,666 / 3,005 |
| control | datachain | `datachain.10812c7a2aee.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 143,008,665 = 143,008,665 | 2xx 146,475 | 146,466 / 8 / 1 | `TIMING_VALID` | 64 | 1,931.00 | 134,204 | 2,313 / 4,205 |
| control | swath | `swath.624889baeab3.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 143,008,674 = 143,008,674 | 2xx 146,457 | 145,369 / 17 / 1,071 | `TIMING_VALID` | 24 | 410.19 | 2,243,868 | 2,493 / 3,005 |

Per-shape mean ratios (grading entry, `replay_timing_detail.shapes`):

| attempt | `worker_page` | `pivot_probe` | `structure_probe` |
| --- | ---: | ---: | ---: |
| `datachain.741c9dbedbd5.s1` | 0.0021 | 0.0162 | 0.0188 |
| `swath.2e2c8875337c.s1` | 0.0024 | 0.0012 | 0.0078 |
| `datachain.10812c7a2aee.s1` | 0.0021 | 0.0153 | 0.0190 |
| `swath.624889baeab3.s1` | 0.0021 | 0.0004 | 0.0078 |

**Step 1, the candidates as canaries.** Each completed within its limit with
its staged count and was graded `TIMING_VALID`, so each tool's control was
dispatched (step 2).

## The two calibration pairs

The rule, the NARA stage's, registered before this stage's data: a pair
passes only if both sides meet rule 1's conditions (subject and worker exit
0, a recorded row count with no row-count error equal to the tool's staged
count, `RESULT_BOUND`, replay evidence `COMPLETE`), both are graded
`TIMING_VALID`, and |candidate − control| ≤ 0.10 × control, on
`wall_seconds`. Both sides of both pairs meet rule 1's conditions and are
graded `TIMING_VALID` (above). The band comparison, `wall_seconds` as
recorded:

| tool | candidate | control | candidate s | control s | \|candidate − control\| | 0.10 × control | within | pair |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| datachain | `datachain.741c9dbedbd5.s1` | `datachain.10812c7a2aee.s1` | 598.580887 | 645.199479 | 46.618592 | 64.519948 | yes | **pass** |
| swath | `swath.2e2c8875337c.s1` | `swath.624889baeab3.s1` | 263.836345 | 244.406451 | 19.429894 | 24.440645 | yes | **pass** |

Each pair compares a configuration with itself across the two server
allocations; nothing here compares one tool with the other.

## Deviations from the procedure

- **Committed, not yet reviewed, before measurement.** The section asks that
  this record and the measurement plan be "committed together through
  review" before measurement. They are committed together (on the branch
  that carries them) before the first measurement block, but had not been
  through review when it was dispatched. That is a deviation from the
  section and the runbook, recorded here.

## Observations

Figures from the tables, stated without a cause.

- **Swath's job length.** Swath's candidate job ran 2,666 s and its control
  2,493 s of their 3,005 s `maxRunDuration`, with `wall_seconds` of 263.8 and
  244.4; the rest of each job's run was outside the subject, including the
  worker's handling of the product. DataChain's jobs ran 2,085 and 2,313 s of
  4,205 s. A job that reaches its provider deadline is recorded as not
  completing within the limit (the section's *Limits*).
- **Request counts.** Swath's `structure_probe` count was 1,117 on the
  candidate and 1,071 on the control; its `worker_page` count 145,323 and
  145,369. DataChain's `worker_page` count was 146,227 and 146,466. The
  calibration rule does not read request counts.

## What this does not establish

- One attempt per side: one Spot VM against another. A passing pair does not
  show the candidate within 10 % of the control on every host.
- The 48 vCPU control is a diagnostic arm; nothing claims that allocation was
  qualified. A calibrated row does not show that clients saw the deadlines
  ([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
- The host's CPU topology was not observed
  ([NARA qualification record](../nara-timed-qualification-20261217/RECORD.md), step 1).
- This stage's rows and the NARA stage's are on different images and
  fixtures and are not compared with each other. Nothing on this page is a
  measurement or compares the two tools by elapsed time.
