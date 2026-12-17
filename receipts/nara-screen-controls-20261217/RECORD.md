# Screen controls and revisits on the NARA fixture: what was recorded

One revisit and two pressure controls ran once each on the 13,540,310-row
`nara-1950-census` fixture, under the methodology's "Screen controls and
revisits — 2026-12-17" ([`docs/methodology.md`](../../docs/methodology.md)),
with the readings the
[plan](../../benchmark/plans/campaigns/nara-replay/screen-controls-20261217/nara-1950-census.yaml)'s
header fixed before the run. This stage is not a rung of the screen: it
enters no eligibility, reclassifies no original attempt under rule 1, and
leaves the selection ([`../2026-12-screen-selection.md`](../2026-12-screen-selection.md))
as recorded. Its FourCast companion is
[`../fourcast-screen-controls-20261217/RECORD.md`](../fourcast-screen-controls-20261217/RECORD.md).
Every figure below is a field of a committed file:

- [`grading.json`](grading.json): exits, evidence and replay states, row count,
  request counts by shape, the timing grade and its inputs, and the HTTP
  counter deltas, for the three attempts here;
- [`receipt.json`](receipt.json): states, resolved cases (tool slice,
  configuration, replay backend) and `evidence.replay.fixture_rows`;
- for the originals, the same files in
  [`../nara-go-screen-20261216/`](../nara-go-screen-20261216/) and
  [`../nara-go-screen-addendum-daft-20261216/`](../nara-go-screen-addendum-daft-20261216/).

## The run

| | |
| --- | --- |
| replay server | the build from Swath `main` at `8506a81af0be`, `sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0`, configuration new-a ([qualification](../nara-instrument-qualification-8506a81af0be/RECORD.md)) |
| harness revision | `39f9e18747c35259e4715a1ce625e30ec6cad25e` |
| toolbox | `benchmark-toolbox@sha256:7af290898908d6ccf56fe974bea67925e31c2d8e18ab18b9678e6bd3b58f6b26` |
| fixture | SeekParquet manifest `6ce6d7d1…c5a0`; staged count 13,540,306 for rclone's walk and Daft's glob (the four zero-byte directory markers excluded), 13,540,310 for s7cmd |
| deadlines | `worker_page` 86 ms, `pivot_probe` 44 ms, `structure_probe` 50 ms |
| box | `n4-highcpu-8`, Spot, `us-east1-b`, all three; subject 2 vCPU / 8 GiB, server 4 vCPU / 4 GiB |
| limits | 5,400 s for rclone's revisit, 1,800 s for the two controls |
| attempts | three, journaled 2026-12-17 10:26:41 to 10:26:42 UTC, group `nara-controls`; every one `planned`, none a replacement |

**Outcome order.** No attempt was preempted, so no replacement was owed or
dispatched: the receipt records each job as `SUCCEEDED` on Spot, and the
operator's reading of each job's provider events found no preemption event
(that event history is not in the committed receipt). Every attempt's evidence is `RESULT_BOUND`, each
`result_sha256` in `grading.json` equals the receipt's, and no attempt was
refused by the instrument (replay evidence `COMPLETE` in all three). All
three were therefore read under the fourth step of the order.

**Each attempt against its original's resolved case.** In `resolved_cases`,
every attempt's `tool_slice_sha256` and `config` equal its original's. What
differs is what the plan header declared: `replay.backend.server_image_uri`
(the released v0.6.0 image on the originals, the build here) and
`platform_sha256` (the harness revision) in all three, and
`environment.timeout_s` (1,800 to 5,400) in rclone's revisit. Nothing else in
the resolved cases differs.

## Completion

All three **completed** under rule 1's conditions: subject and worker exit 0,
a recorded row count with no row-count error, evidence `RESULT_BOUND`, replay
evidence `COMPLETE`, and the staged count. The receipt's
`evidence.replay.fixture_rows` reads 13,540,310, verified, in all three, with
a row-count difference of −4 for rclone's walk and Daft's glob (the four
markers the plan excludes for those modes) and 0 for s7cmd. The server's 5xx
counter delta is 0 in all three, and every attempt answered only 2xx.

| attempt | cell | rows | staged |
| --- | --- | ---: | ---: |
| `rclone.25c8b8362867.s1` | rclone recursive-walk, width 8 (revisit) | 13,540,306 | 13,540,306 |
| `s7cmd.308133dc986b.s1` | s7cmd recursive-tsv-nosort c64 depth 4 | 13,540,310 | 13,540,310 |
| `daft.cf8aa18d47b9.s1` | Daft glob-jsonl c32 | 13,540,306 | 13,540,306 |

## The revisit: rclone's walk at width 8

| | original | revisit |
| --- | --- | --- |
| attempt | `rclone.4c5873f81674.s1` | `rclone.25c8b8362867.s1` |
| limit | 1,800 s | 5,400 s |
| subject / worker exit | 124 / 0 | 0 / 0 |
| rows | none recorded | 13,540,306 (= staged) |
| grade | `TIMING_VALID` | `TIMING_VALID` |
| `structure_probe` (gate) | 279,271, 0 overruns | 482,313, 0 overruns |
| other shapes | none | none |
| `http_requests` delta | 279,263 | 482,313 |
| status classes | 279,263 2xx | 482,313 2xx |

The revisit **completed within 5,400 s** with 482,313 `structure_probe`
requests and nothing else, passing the server-pressure gate (`TIMING_VALID`,
no overrun of the 50 ms deadline). By the plan header's reading this is
**consistent with the premise** that width 8 needs the width-64 walk's count
(482,313, `rclone.be6a4c234f71.s1`). As the header fixed, the original attempt
keeps its rule-1 classification and the configuration stays ineligible.

## The pressure controls

Requests are the gate's per-shape counts, `worker_page` / `pivot_probe` /
`structure_probe`; a dash is a shape the attempt sent none of. "Expected" is
the plan header's count, stated from a request model for both cells.

| cell | original → control | requests, original | requests, control | difference | expected | held |
| --- | --- | --- | --- | --- | --- | --- |
| s7cmd recursive-tsv-nosort c64 depth 4 | `s7cmd.89d899bd1301.s1` → `s7cmd.308133dc986b.s1` | – / – / 482,313 | – / – / 482,313 | none | – / – / 482,313 | yes |
| Daft glob-jsonl c32 | `daft.0027edd13866.s1` → `daft.cf8aa18d47b9.s1` | 13,456 / – / 596 | 13,456 / – / 596 | none | 13,456 / – / 596 | yes |

In all four attempts the `http_requests` delta equals the sum of the shapes
(482,313 and 14,052), all 2xx. Both expected counts held exactly.

### Grades and overruns

| cell | original grade | original overruns | control grade | control overruns | control passed the gate |
| --- | --- | --- | --- | --- | --- |
| s7cmd c64 depth 4 | `PRESSURE_DEGRADED` | `structure_probe` 7,632 of 482,313 | `PRESSURE_DEGRADED` | `structure_probe` 8,146 of 482,313 | no |
| Daft c32 | `PRESSURE_DEGRADED` | `structure_probe` 31 of 596; `worker_page` 0 | `PRESSURE_DEGRADED` | `structure_probe` 10 of 596; `worker_page` 0 | no |

"Passed the gate" means graded `TIMING_VALID`. The gate's inputs per shape
(mean, mean ratio, overrun fraction) and the resource samples are in
`grading.json`, `replay_timing_detail`; no attempt here had a replay-CPU
sample at or above 0.9.

## Reading, as the paragraph fixes it

Completion and the aggregate counts repeated in both controls, and neither
control passed the server-pressure gate, as neither original did. The image,
the harness revision and the instance all changed between each original and
its control, and one repeat separates none of them from pressure or ordinary
variation; why any overrun count moved is left unresolved. Every original
keeps its classification.

## What this does not establish

- These rows are diagnostic and uncalibrated (`capacity_status:
  uncalibrated`). No row here is compared by wall time with any other row, and
  none is stated.
- The build's qualification covered s7cmd at c64, depth 2, and s3p at c100 on
  this fixture; none of these three cells is one of them, so each ran the
  build beyond what that qualification showed.
- Nothing here changes the screen's selection, eligibility or any original
  attempt's rule-1 class.

## Disclosure

Every s7cmd adapter mode passes `--connect-timeout-milliseconds 15000`,
inherited study setup (the SDK default is 3.1 s;
[`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md)). Daft is
a library run through the study's launcher `daft_list.py` inside the timed
boundary, so its row is the tool plus that launcher
([`tools/daft/docs/running.md`](../../tools/daft/docs/running.md#the-launcher)).
All three cells listed unsigned.
