# The timed NARA stage: calibration of its six cells

This applies [`docs/methodology.md`](../../docs/methodology.md), *A timed
comparative stage on NARA — 2026-12-17* (its *Order*, steps 3 and 4), to the
stage's six calibration pairs. Each pair is a cell's build-side qualification
attempt, the candidate (16 vCPU server), against that cell's control attempt
(48 vCPU server); within a pair only the server's allocation differs. The
candidate readings are taken after, and cite, the committed
[qualification record](../nara-timed-qualification-20261217/RECORD.md), which
qualified the build for all six cells. Every figure below is a field of a
committed record, named by attempt id:

- [`control/`](control/README.md) (group `control`): `receipt.json` and
  `grading.json` of the six control attempts, and
  [`control/resource-samples.json`](control/resource-samples.json), each
  control attempt's resource samples (time, box vCPUs, the server's and
  subject's observed cpusets and their utilisation), copied unchanged from its
  `result.json`, whose `result_sha256` it carries and `grading.json` records;
- [`../nara-timed-qualification-20261217/qual-build/`](../nara-timed-qualification-20261217/qual-build/README.md)
  (group `qual-build`): the six candidate attempts;
- the plans:
  [calibration-candidate](../../benchmark/plans/campaigns/nara-replay/timed-20261217/calibration-candidate/nara-1950-census.yaml)
  and
  [calibration-control](../../benchmark/plans/campaigns/nara-replay/timed-20261217/calibration-control/nara-1950-census.yaml).

**Verdict.** All six calibration pairs pass. Daft, DataChain, ps3, s3p,
s7cmd and Swath, each in its registered configuration, are calibrated at the
candidate allocation, and each has a case in the stage's
[measurement plan](../../benchmark/plans/campaigns/nara-replay/timed-20261217/measurement/nara-1950-census.yaml).

## The control arm

| | |
| --- | --- |
| image | the build, `sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0`, image-only configuration |
| harness revision, toolbox | `32f129b6a631a860083e33174a3c591611ccb692`, `benchmark-toolbox@sha256:ce58b56efbe153aea916f2d224df20580bfd89f12cb8247e412103f9e443f192`, the stage's one image set, read back before dispatch with `tools/` and `benchmark/src/` unchanged |
| box | Spot `n4-highcpu-64`, `us-east1-b` |
| allocation | server 48 vCPU / 96 GiB on cpus `0-23,32-55`; subject 8 vCPU / 16 GiB on cpus `24-27,56-59`; limit 1,800 s, `maxRunDuration` 3,005 s; every resource sample of every control attempt names those cpusets and `box_vcpus` 64 ([`control/resource-samples.json`](control/resource-samples.json)) |
| attempts | six, one dispatch, submitted 2026-12-17 15:09 UTC with `--case` for the six qualified cells; every one `SUCCEEDED`, none preempted (read from the provider exports with the runbook's reader), none a replacement |

Source for the table: each attempt's `grading.json` entry, and
`receipt.json`'s `evidence.replay.fixture_rows` (13,540,310 for every
attempt, verified against the manifest). Requests by shape are
`worker_page` / `pivot_probe` / `structure_probe`; no shape of any control
attempt had an overrun, and no resource sample was at or above 0.9 replay CPU.

| cell | attempt | exits | evidence | rows | status classes | requests by shape | grade | samples |
| --- | --- | --- | --- | ---: | --- | --- | --- | ---: |
| daft | `daft.5699d89d3f5d.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 | 2xx 14,052 | 13,456 / – / 596 | `TIMING_VALID` | 61 |
| datachain | `datachain.6a295c4cbc3a.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,306 | 2xx 15,494 | 15,485 / 8 / 1 | `TIMING_VALID` | 6 |
| ps3 | `ps3.841e3c620f3c.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 96,908; 4xx 1 | 96,908 / – / – | `TIMING_VALID` | 66 |
| s3p | `s3p.828617678b71.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 26,216 | 26,216 / – / – | `TIMING_VALID` | 34 |
| s7cmd | `s7cmd.a0f16f86a477.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 252,575 | 252,100 / – / 475 | `TIMING_VALID` | 34 |
| swath | `swath.4ffb1c0cf633.s1` | 0 / 0 | `RESULT_BOUND`, `COMPLETE` | 13,540,310 | 2xx 13,822 | 13,779 / 23 / 20 | `TIMING_VALID` | 7 |

## The six pairs

The rule, registered before the stage's data: a pair passes only if both
sides meet rule 1's conditions (subject and worker exit 0, a recorded row
count with no row-count error equal to the staged count, `RESULT_BOUND`,
replay evidence `COMPLETE`), both are graded `TIMING_VALID`, and
|candidate − control| ≤ 0.10 × control, on `wall_seconds`, 0.10 fixed. Both
sides of every pair meet rule 1's conditions and are graded `TIMING_VALID`
(candidates: the qualification record's table; controls: above). The band
comparison, `wall_seconds` as recorded:

| cell | candidate | control | candidate s | control s | \|candidate − control\| | 0.10 × control | within | pair |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| daft | `daft.5c7a4eed8e64.s1` | `daft.5699d89d3f5d.s1` | 621.096804 | 612.281825 | 8.814979 | 61.228183 | yes | **pass** |
| datachain | `datachain.c2cebc5b6ac1.s1` | `datachain.6a295c4cbc3a.s1` | 63.946459 | 63.517795 | 0.428664 | 6.351780 | yes | **pass** |
| ps3 | `ps3.2aa24f457863.s1` | `ps3.841e3c620f3c.s1` | 691.305819 | 663.526725 | 27.779094 | 66.352673 | yes | **pass** |
| s3p | `s3p.865e822d0000.s1` | `s3p.828617678b71.s1` | 354.762518 | 343.295211 | 11.467307 | 34.329521 | yes | **pass** |
| s7cmd | `s7cmd.35b21be560f2.s1` | `s7cmd.a0f16f86a477.s1` | 346.110067 | 346.473152 | 0.363085 | 34.647315 | yes | **pass** |
| swath | `swath.cd6388a969f8.s1` | `swath.4ffb1c0cf633.s1` | 79.180360 | 78.481813 | 0.698547 | 7.848181 | yes | **pass** |

No control was preempted, so no replacement was owed. Each pair compares a
configuration with itself across the two server allocations; nothing here
compares one configuration with another.

## Deviations from the procedure

- **The qualification record was committed, not reviewed, before this
  dispatch.** The methodology's ordering was met: the
  [qualification record](../nara-timed-qualification-20261217/RECORD.md) was
  committed before the control arm was dispatched. The runbook says
  "committed through review"; it had not been through review then. That is a
  deviation from the runbook, recorded in both records.
- **Signed tools.** The control's ps3 and s3p attempts ran signed, after the
  stage's own signed passes in `qual-build` (`ps3.2aa24f457863.s1`,
  `s3p.865e822d0000.s1`). Those first signed uses in this ledger relied on the
  2026-12 screen ledger's latest signed passes, `ps3.e6de221da23e.s1` and
  `s3p.62877bf517c9.s1` (qualification record, *Deviations from the
  procedure*).

## Observations

Figures from the tables, stated without a cause.

- **Request counts on the control.** Daft's, s3p's and s7cmd's counts by
  shape equal their candidates'. DataChain sent 15,485 `worker_page` requests
  (candidate 15,490), ps3 96,908 (candidate 95,207) and Swath 13,779 /
  23 / 20 (candidate 13,805 / 13 / 20). The calibration rule does not read
  request counts.
- **ps3's 4xx.** The control recorded one 4xx answer, as both of ps3's
  qualification attempts did.
- **Sample counts.** DataChain's control had 6 resource samples and Swath's 7,
  against the gate's minimum of five, as their candidates had 6 and 7. The
  consequence is the methodology's: a measurement of either configuration
  that comes back `INSUFFICIENT_EVIDENCE` is invalid, with no retry and no
  substitution, and a configuration left with fewer than three valid
  measurements has no published elapsed-time figure.

## What this does not establish

- One attempt per side: one Spot VM against another. Spot hosts vary by an
  amount the study has not measured; a passing pair does not show the
  candidate within 10 % of the control on every host.
- The 48 vCPU control is a diagnostic arm; nothing claims that allocation was
  qualified. A calibrated row still does not show that clients saw the
  deadlines: admission-headroom evidence and a client-side check are not part
  of this stage ([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
- The host's CPU topology was not observed; see the qualification record,
  step 1.
- Calibration is for these six configurations, this fixture, this treatment,
  this allocation and this build. Nothing on this page is a measurement or
  compares configurations by elapsed time.
