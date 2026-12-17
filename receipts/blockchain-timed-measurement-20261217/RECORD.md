# The timed blockchain stage: measurement block 1

This applies [`docs/methodology.md`](../../docs/methodology.md), *A timed
stage on the blockchain fixture — 2026-12-17* (its *Order*, step 4), to the
one measurement block that ran. The plan is
[`measurement/aws-public-blockchain.yaml`](../../benchmark/plans/campaigns/aws-public-blockchain-replay/timed-20261217/measurement/aws-public-blockchain.yaml);
the calibration that admitted both tools is
[`../blockchain-timed-calibration-20261217/RECORD.md`](../blockchain-timed-calibration-20261217/RECORD.md).
Every figure below is a field of a committed record, named by attempt id,
with two exceptions that are the operator's readings and are not committed:
each job's run time (the provider export's `status.runDuration`; its limit,
the rendered `maxRunDuration`, is in the receipt) and the settled spend. The
committed records are the grading entries
([`block-1/grading.json`](block-1/grading.json) here, and the calibration
record's `candidate/` and `control/`) and the subject CPU seconds
([`cpu-seconds.json`](cpu-seconds.json) here and in the calibration record).

## Deviations from the procedure

- **One of three measurement blocks ran.** The section registers three
  measurement blocks. Block 1 ran (seed 2026121701, order swath, datachain).
  Blocks 2 and 3 were not dispatched, by the owner's decision on 2026-12-17,
  not for any failure. No median of three exists, and none is computed: each
  tool's measurement row is a single-run figure, and the section's rule that a
  tool with fewer than three valid measurements has no elapsed time published
  applies to both.
- **Committed, not yet reviewed, before measurement.** The calibration record
  and measurement plan were committed together before block 1 but had not
  been through review when it was dispatched (as that record states).

## The attempts

Per tool: the candidate (diagnostic, candidate allocation), the control
(diagnostic, 48 vCPU server), and the block-1 measurement (candidate
allocation). Every attempt ran on Spot `n4-highcpu-64`, `SUCCEEDED`, was not
preempted (the provider exports, read with the runbook's reader), exited 0
for both subject and worker, had its evidence `RESULT_BOUND` and its replay
evidence `COMPLETE`. Overruns were 0 on every shape of every attempt; no
resource sample was at or above 0.9 replay CPU. Requests by shape are
`worker_page` / `pivot_probe` / `structure_probe`.

| attempt | tool | arm | rows / staged | grade | wall s | subject CPU s | peak RSS KiB | samples | requests by shape | overruns | preempted | job run s / limit |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| `datachain.741c9dbedbd5.s1` | datachain | candidate | 143,008,665 / 143,008,665 | `TIMING_VALID` | 598.580887 | 1,815.94 | 136,452 | 59 | 146,227 / 8 / 1 | 0 / 0 / 0 | no | 2,085 / 4,205 |
| `datachain.10812c7a2aee.s1` | datachain | control | 143,008,665 / 143,008,665 | `TIMING_VALID` | 645.199479 | 1,931.00 | 134,204 | 64 | 146,466 / 8 / 1 | 0 / 0 / 0 | no | 2,313 / 4,205 |
| `datachain.0b8ab8d7ebf6.s1` | datachain | measurement, block 1 | 143,008,665 / 143,008,665 | `TIMING_VALID` | 648.144011 | 1,954.88 | 135,936 | 64 | 146,441 / 8 / 1 | 0 / 0 / 0 | no | 2,230 / 4,205 |
| `swath.2e2c8875337c.s1` | swath | candidate | 143,008,674 / 143,008,674 | `TIMING_VALID` | 263.836345 | 456.08 | 2,248,720 | 26 | 145,323 / 10 / 1,117 | 0 / 0 / 0 | no | 2,666 / 3,005 |
| `swath.624889baeab3.s1` | swath | control | 143,008,674 / 143,008,674 | `TIMING_VALID` | 244.406451 | 410.19 | 2,243,868 | 24 | 145,369 / 17 / 1,071 | 0 / 0 / 0 | no | 2,493 / 3,005 |
| `swath.0e3c76073a6c.s1` | swath | measurement, block 1 | 143,008,674 / 143,008,674 | `TIMING_VALID` | 248.884097 | 447.56 | 2,228,160 | 24 | 145,284 / 17 / 1,137 | 0 / 0 / 0 | no | 2,613 / 3,005 |

**Measurement validity.** Both block-1 attempts meet every condition the
stage registers (no confirmed preemption, `RESULT_BOUND`, exits 0, rows equal
to the staged count with no row-count error, `COMPLETE`, `TIMING_VALID`,
capacity status `CALIBRATED`): valid, one of one per tool. No attempt was
replaced; none reached its subject limit or its provider deadline.

## The calibration verdicts

From the calibration record: both sides of each pair met rule 1's conditions
and were `TIMING_VALID`; on `wall_seconds`, DataChain |598.580887 −
645.199479| = 46.618592 ≤ 0.10 × 645.199479 = 64.519948, and Swath
|263.836345 − 244.406451| = 19.429894 ≤ 24.440645. Both pairs pass; both
tools calibrated.

## Spend and attempts

Six attempts of the terms' 11
([`timed-blockchain-2026-12.terms.yaml`](../../benchmark/plans/campaigns/timed-blockchain-2026-12.terms.yaml),
ceiling USD 12.87); settled spend USD 5.95 over six provider job records,
creation to terminal transition (operator reading, the reserve calculator).
No Spot preemption occurred.

## What this does not establish

- One measurement per tool on one Spot VM each. Nothing here is a median,
  a spread or a comparison of the two tools by elapsed time; the calibration
  arms are diagnostics, not measurements.
- A calibrated row does not show that clients saw the deadlines
  ([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
- These rows and the NARA stage's are on different images and fixtures and
  are not compared with each other.
