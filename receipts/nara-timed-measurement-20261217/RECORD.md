# The timed NARA stage: measurement, and the default-width diagnostics

This applies [`docs/methodology.md`](../../docs/methodology.md), *A timed
comparative stage on NARA — 2026-12-17* (*Order*, step 6; *The gate each
measurement must pass*; *Retries and replacements*; *Exclusions*; *What will
be published*), and its addendum, *The timed NARA stage: the documented
default where the exception substituted — 2026-12-17*, to the stage's
measurement blocks and the addendum's diagnostic attempts. Every figure below
is a field of a committed record, named by attempt id, except where it is
labelled as the operator's reading:

- [`block-1/`](block-1/receipt.json), [`block-2/`](block-2/receipt.json),
  [`block-3/`](block-3/receipt.json) and
  [`default-width/`](default-width/receipt.json): each launch's receipt and
  grading extract, bundled per block ([README](README.md), with each group's
  digests);
- [`cpu-seconds.json`](cpu-seconds.json): each attempt's subject CPU seconds,
  copied from its `result.json` and bound to its `result_sha256`;
- the plans:
  [measurement](../../benchmark/plans/campaigns/nara-replay/timed-20261217/measurement/nara-1950-census.yaml),
  [default-width-candidate](../../benchmark/plans/campaigns/nara-replay/timed-20261217/default-width-candidate/nara-1950-census.yaml),
  [default-width-control](../../benchmark/plans/campaigns/nara-replay/timed-20261217/default-width-control/nara-1950-census.yaml);
  and the stage's earlier records:
  [qualification](../nara-timed-qualification-20261217/RECORD.md),
  [calibration](../nara-timed-calibration-20261217/RECORD.md).

**Outcome.** All 18 measurements are valid. Each of the six calibrated
configurations has three valid measurements, so each has its elapsed-time
figures below. The four default-width attempts (Swath `list-tsv` at width 64)
completed with the staged count and were graded `INSUFFICIENT_EVIDENCE`
(2 resource samples each); they are diagnostics and are reported apart.

## The run

| | |
| --- | --- |
| image | the build from Swath `main` at `8506a81af0be`, `sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0`, image-only configuration |
| harness revision, toolbox | `32f129b6a631a860083e33174a3c591611ccb692`, `benchmark-toolbox@sha256:ce58b56efbe153aea916f2d224df20580bfd89f12cb8247e412103f9e443f192`: the stage's one image set; before every launch its digest was read back from the registry and `tools/` and `benchmark/src/` were confirmed unchanged since that revision |
| submitting checkout | block 1 from `27c98fc`; the first default-width candidate and everything after it from `cca605c`, which added the addendum; the measurement plan is byte-identical at both |
| box | Spot `n4-highcpu-64`, `us-east1-b`, one VM per attempt |
| allocation | measurements and default-width candidates: server 16 vCPU / 32 GiB on cpus `0-7,32-39`, subject 8 vCPU / 16 GiB on `8-11,40-43`; default-width control: server 48 vCPU / 96 GiB on `0-23,32-55`, subject on `24-27,56-59`; limit 1,800 s, `maxRunDuration` 3,005 s |
| capacity status | `calibrated` for the 18 measurements, `uncalibrated` for the four diagnostics |
| ledger | the stage's own suite, `timed-nara-2026-12`, under [`timed-nara-2026-12.terms.yaml`](../../benchmark/plans/campaigns/timed-nara-2026-12.terms.yaml); one reserve per launch |

**Order, as dispatched.** Each block was one sitting, its six cells launched
one after another (each its own `submit --case`, its own reserve) in the
registered order, without waiting for the previous launch's job to finish;
blocks 2 and 3 with `--repeat`. Each block started after the previous block
and its default-width candidate had settled.

| sitting | launches, in order | first submit (UTC), operator's log | last attempt settled (UTC), operator's log |
| --- | --- | --- | --- |
| block 1 (seed 2026121701) | swath, daft, s7cmd, s3p, ps3, datachain | 15:50:31 | 16:05:10 |
| default-width candidate 1 | swath c64 | 16:07:20 | 16:13:21 |
| block 2 (seed 2026121702) | s7cmd, ps3, datachain, swath, s3p, daft | 16:13:47 | 16:28:09 |
| default-width candidate 2 | swath c64, `--repeat` | 16:29:18 | 16:35:43 |
| block 3 (seed 2026121703) | ps3, datachain, s7cmd, daft, s3p, swath | 16:37:38 | 16:51:58 |
| default-width candidate 3, then control | swath c64 `--repeat`; then the control plan's swath c64 | 16:52:43, 16:52:59 | 16:59:20 |

The times in this table are the operator's reading of the stage ledger's
log, not fields of a committed record: a receipt's `recorded_at` is the
committed time of each launch, and it reads up to one second later than the
log's submit time (block 1 `15:50:32`, default-width candidate 1 `16:07:21`,
candidate 3 `16:52:44`). Settled spend for the stage, USD 8.91 over its 41
attempts against the stage's USD 21.78 and 52, is likewise the operator's
reading of the ledger and is in no committed file here. Varve maintains this
study and builds Swath.

The addendum's control "runs in the same sitting as the third, after it": it
was launched after the third candidate's launch returned, reserved with that
candidate outstanding, without waiting for the candidate's job to settle.
No attempt was preempted (each read from the provider exports with the
runbook's reader), so no replacement was owed or dispatched.

## The 18 measurements

Source: each attempt's grading entry (exits, evidence and replay state, row
count, HTTP status-class deltas, per-shape requests, grade, resource samples,
`wall_seconds`) and the provider exports (preemption). Requests by shape are
`worker_page` / `pivot_probe` / `structure_probe`. No shape of any attempt had
an overrun. Every attempt's job settled `SUCCEEDED` without a confirmed
preemption and its capacity status is `CALIBRATED`. "Valid" is the
methodology's gate, every condition of it.

| block | cell | attempt | exits | evidence | rows = staged | status classes | requests by shape | grade | samples (≥ 0.9) | `wall_seconds` | valid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |
| 1 | swath | `swath.af9f61eb2eda.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 13,807 | 13,778 / 13 / 16 | `TIMING_VALID` | 7 (0) | 77.995246 | yes |
| 1 | daft | `daft.2517619b61a1.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 = 13,540,306 | 2xx 14,052 | 13,456 / – / 596 | `TIMING_VALID` | 61 (0) | 614.017506 | yes |
| 1 | s7cmd | `s7cmd.7c090b86e151.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 252,575 | 252,100 / – / 475 | `TIMING_VALID` | 34 (0) | 346.528302 | yes |
| 1 | s3p | `s3p.99961d31e0a9.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 26,216 | 26,216 / – / – | `TIMING_VALID` | 27 (0) | 276.224969 | yes |
| 1 | ps3 | `ps3.57d25bb903a3.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 96,574; 4xx 1 | 96,574 / – / – | `TIMING_VALID` | 63 (0) | 636.692821 | yes |
| 1 | datachain | `datachain.49c913ada219.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 = 13,540,306 | 2xx 15,421 | 15,412 / 8 / 1 | `TIMING_VALID` | 6 (0) | 60.439438 | yes |
| 2 | s7cmd | `s7cmd.7c090b86e151.s2` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 252,575 | 252,100 / – / 475 | `TIMING_VALID` | 34 (0) | 346.557291 | yes |
| 2 | ps3 | `ps3.57d25bb903a3.s2` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 97,416; 4xx 1 | 97,416 / – / – | `TIMING_VALID` | 59 (0) | 590.852201 | yes |
| 2 | datachain | `datachain.49c913ada219.s2` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 = 13,540,306 | 2xx 15,496 | 15,487 / 8 / 1 | `TIMING_VALID` | 5 (0) | 54.831798 | yes |
| 2 | swath | `swath.af9f61eb2eda.s2` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 13,818 | 13,791 / 13 / 14 | `TIMING_VALID` | 7 (0) | 78.332900 | yes |
| 2 | s3p | `s3p.99961d31e0a9.s2` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 26,216 | 26,216 / – / – | `TIMING_VALID` | 31 (0) | 311.838564 | yes |
| 2 | daft | `daft.2517619b61a1.s2` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 = 13,540,306 | 2xx 14,052 | 13,456 / – / 596 | `TIMING_VALID` | 61 (0) | 612.222056 | yes |
| 3 | ps3 | `ps3.57d25bb903a3.s3` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 97,486; 4xx 1 | 97,486 / – / – | `TIMING_VALID` | 65 (0) | 657.523509 | yes |
| 3 | datachain | `datachain.49c913ada219.s3` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 = 13,540,306 | 2xx 15,540 | 15,531 / 8 / 1 | `TIMING_VALID` | 5 (0) | 59.630262 | yes |
| 3 | s7cmd | `s7cmd.7c090b86e151.s3` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 252,575 | 252,100 / – / 475 | `TIMING_VALID` | 34 (0) | 346.858691 | yes |
| 3 | daft | `daft.2517619b61a1.s3` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 = 13,540,306 | 2xx 14,052 | 13,456 / – / 596 | `TIMING_VALID` | 61 (0) | 613.201460 | yes |
| 3 | s3p | `s3p.99961d31e0a9.s3` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 26,216 | 26,216 / – / – | `TIMING_VALID` | 30 (0) | 308.238750 | yes |
| 3 | swath | `swath.af9f61eb2eda.s3` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 = 13,540,310 | 2xx 13,787 | 13,760 / 13 / 14 | `TIMING_VALID` | 7 (0) | 78.153866 | yes |

## Per configuration, as the methodology says they are published

The figures are each configuration's three `wall_seconds`, their median and
their range, as synthetic elapsed time against the NARA fixture under this
treatment and allocation, never as speed against the bucket. Configurations
are listed in the stage's canonical order, which is not an ordering by time;
this record compares no configuration with another.

| cell | configuration | valid measurements | `wall_seconds` (blocks 1, 2, 3) | median | range |
| --- | --- | --- | --- | ---: | --- |
| daft | glob-jsonl c8 | 3 of 3 | 614.017506, 612.222056, 613.201460 | 613.201460 | 612.222056 – 614.017506 |
| datachain | list-storage-tsv, range on | 3 of 3 | 60.439438, 54.831798, 59.630262 | 59.630262 | 54.831798 – 60.439438 |
| ps3 | list, prefix count 500 | 3 of 3 | 636.692821, 590.852201, 657.523509 | 636.692821 | 590.852201 – 657.523509 |
| s3p | ls-raw c100 | 3 of 3 | 276.224969, 311.838564, 308.238750 | 308.238750 | 276.224969 – 311.838564 |
| s7cmd | recursive-tsv-nosort c64, d2 | 3 of 3 | 346.528302, 346.557291, 346.858691 | 346.557291 | 346.528302 – 346.858691 |
| swath | list-tsv c16 | 3 of 3 | 77.995246, 78.332900, 78.153866 | 78.153866 | 77.995246 – 78.332900 |

Subject CPU seconds (user plus system) from
[`cpu-seconds.json`](cpu-seconds.json), and peak RSS (`max_rss_kb`) from each
attempt's grading entry, the same rows:

| cell | subject CPU s (blocks 1, 2, 3) | peak RSS KiB (blocks 1, 2, 3) |
| --- | --- | --- |
| daft | 143.73, 134.17, 135.85 | 2,249,656, 2,238,104, 2,222,592 |
| datachain | 168.07, 151.80, 169.56 | 146,176, 141,564, 148,736 |
| ps3 | 530.41, 446.24, 461.20 | 1,292,764, 1,291,156, 1,290,836 |
| s3p | 328.52, 373.39, 368.26 | 240,668, 239,904, 242,972 |
| s7cmd | 183.17, 169.20, 171.54 | 263,344, 271,324, 297,672 |
| swath | 30.02, 30.24, 31.37 | 2,172,060, 2,147,188, 2,148,668 |

Products are unequal: s3p, s7cmd and Swath return all five contract fields;
DataChain four (no storage class), ps3 three (no ETag, no storage class) and
Daft two (key and size). Elapsed time includes each tool's own output work.

## The default-width diagnostics (Swath `list-tsv`, width 64)

These rows are `purpose: diagnostic` under `capacity_status: uncalibrated`.
They are not measurements, take no place in the stage's elapsed-time figures
above, and nothing here compares them with any measured configuration. The
build is used here beyond its qualification (the addendum omits the pair). As
the addendum expected, each was graded `INSUFFICIENT_EVIDENCE` for too few
resource samples; no grade is inferred from the figures below.
`wall_seconds` is listed as a raw field of each attempt; no elapsed-time
difference is computed for this configuration.

| attempt | arm | exits | evidence | rows | status classes | requests by shape | grade | samples (≥ 0.9) | subject CPU s | peak RSS KiB | `wall_seconds` |
| --- | --- | --- | --- | ---: | --- | --- | --- | --- | ---: | ---: | ---: |
| `swath.824f0d8c3ba3.s1` | candidate, after block 1 | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 14,439 | 14,363 / 18 / 58 | `INSUFFICIENT_EVIDENCE` | 2 (0) | 37.18 | 2,230,016 | 26.988971 |
| `swath.824f0d8c3ba3.s2` | candidate, after block 2 | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 14,408 | 14,332 / 18 / 58 | `INSUFFICIENT_EVIDENCE` | 2 (0) | 37.39 | 2,271,740 | 26.521081 |
| `swath.824f0d8c3ba3.s3` | candidate, after block 3 | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 14,421 | 14,337 / 18 / 66 | `INSUFFICIENT_EVIDENCE` | 2 (0) | 36.48 | 2,270,720 | 26.785582 |
| `swath.6f1734f3b26d.s1` | control (48 vCPU server), after the third candidate | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 14,404 | 14,312 / 18 / 74 | `INSUFFICIENT_EVIDENCE` | 2 (0) | 37.51 | 2,277,376 | 26.977763 |

The per-shape figures the gate computes for an ungraded attempt (grading
entry, `replay_timing_detail.shapes`):

| attempt | shape | `requested_ms` | `requests` | `request_mean_ms` | `mean_ratio` | `overruns` | `overrun_fraction` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `swath.824f0d8c3ba3.s1` | `worker_page` | 86 | 14,363 | 0.337 | 0.0039 | 0 | 0 |
| `swath.824f0d8c3ba3.s1` | `pivot_probe` | 44 | 18 | 0.118 | 0.0027 | 0 | 0 |
| `swath.824f0d8c3ba3.s1` | `structure_probe` | 50 | 58 | 0.673 | 0.0135 | 0 | 0 |
| `swath.824f0d8c3ba3.s2` | `worker_page` | 86 | 14,332 | 0.375 | 0.0044 | 0 | 0 |
| `swath.824f0d8c3ba3.s2` | `pivot_probe` | 44 | 18 | 0.145 | 0.0033 | 0 | 0 |
| `swath.824f0d8c3ba3.s2` | `structure_probe` | 50 | 58 | 0.655 | 0.0131 | 0 | 0 |
| `swath.824f0d8c3ba3.s3` | `worker_page` | 86 | 14,337 | 0.364 | 0.0042 | 0 | 0 |
| `swath.824f0d8c3ba3.s3` | `pivot_probe` | 44 | 18 | 0.125 | 0.0028 | 0 | 0 |
| `swath.824f0d8c3ba3.s3` | `structure_probe` | 50 | 66 | 0.534 | 0.0107 | 0 | 0 |
| `swath.6f1734f3b26d.s1` | `worker_page` | 86 | 14,312 | 0.332 | 0.0039 | 0 | 0 |
| `swath.6f1734f3b26d.s1` | `pivot_probe` | 44 | 18 | 0.113 | 0.0026 | 0 | 0 |
| `swath.6f1734f3b26d.s1` | `structure_probe` | 50 | 74 | 0.445 | 0.0089 | 0 | 0 |

Each candidate less the control, as the addendum registers: row count,
requests by shape, the per-shape figures, subject CPU seconds and peak RSS,
with no band and no verdict (`wall_seconds` excluded):

| candidate | rows | subject CPU s | peak RSS KiB | shape | requests | `request_mean_ms` | `mean_ratio` | overruns | `overrun_fraction` |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| `swath.824f0d8c3ba3.s1` | +0 | -0.33 | -47,360 | `worker_page` | +51 | +0.004 | +0.0000 | +0 | +0 |
|  |  |  |  | `pivot_probe` | +0 | +0.005 | +0.0001 | +0 | +0 |
|  |  |  |  | `structure_probe` | -16 | +0.228 | +0.0046 | +0 | +0 |
| `swath.824f0d8c3ba3.s2` | +0 | -0.12 | -5,636 | `worker_page` | +20 | +0.043 | +0.0005 | +0 | +0 |
|  |  |  |  | `pivot_probe` | +0 | +0.032 | +0.0007 | +0 | +0 |
|  |  |  |  | `structure_probe` | -16 | +0.210 | +0.0042 | +0 | +0 |
| `swath.824f0d8c3ba3.s3` | +0 | -1.03 | -6,656 | `worker_page` | +25 | +0.031 | +0.0004 | +0 | +0 |
|  |  |  |  | `pivot_probe` | +0 | +0.012 | +0.0003 | +0 | +0 |
|  |  |  |  | `structure_probe` | -8 | +0.089 | +0.0018 | +0 | +0 |

## Observations

Figures from the tables, stated without a cause.

- **Resource samples.** DataChain's measurements had 6, 5 and 5 samples and
  Swath's 7, 7 and 7, against the gate's minimum of five; both met it in
  every block.
- **ps3's 4xx.** Each ps3 measurement recorded one 4xx answer, as every
  completed ps3 attempt of the screen and of this stage did.
- **Banded request counts.** Daft's, s3p's and s7cmd's counts by shape were
  the same in all three blocks. DataChain's, ps3's and Swath's varied between
  blocks (the table above).

## What this does not establish

- One fixture (NARA), one treatment, one allocation (subject 8 vCPU, server
  16 vCPU on `n4-highcpu-64`), one build, and one configuration per tool;
  Swath at width 16, narrower than its default. Nothing carries to another
  fixture, width, box or to S3.
- Replay, not S3: fixed deadlines with no tail, no throttling and no rise
  under load ([`docs/instrument.md`](../../docs/instrument.md#known-skews)).
- Three measurements describe; they estimate no variance and support no
  significance statement. Spot hosts vary by an amount the study has not
  measured.
- The grade reads the server's own work; a calibrated row does not show that
  clients saw the deadlines
  ([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
- The host's CPU topology was not observed
  ([qualification record](../nara-timed-qualification-20261217/RECORD.md), step 1).
- Counts are checked against the staged count; no listing was verified key
  by key.
- Publication is a separate release, decided after the stage; this record
  is not one.
