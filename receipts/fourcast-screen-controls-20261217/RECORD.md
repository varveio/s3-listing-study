# Screen controls and revisits on the FourCast fixture: what was recorded

One revisit and six pressure controls ran once each on the 4,081,170-row
`noaa-nws-fourcastnetgfs-pds` fixture, under the methodology's "Screen
controls and revisits — 2026-12-17"
([`docs/methodology.md`](../../docs/methodology.md)), with the readings the
[plan](../../benchmark/plans/campaigns/fourcast-replay/screen-controls-20261217/noaa-nws-fourcastnetgfs-pds.yaml)'s
header fixed before the run. This stage is not a rung of the screen: it
enters no eligibility, reclassifies no original attempt under rule 1, and
leaves the selection ([`../2026-12-screen-selection.md`](../2026-12-screen-selection.md))
as recorded. Its NARA companion is
[`../nara-screen-controls-20261217/RECORD.md`](../nara-screen-controls-20261217/RECORD.md).
Every figure below is a field of a committed file:

- [`grading.json`](grading.json): exits, evidence and replay states, row count,
  request counts by shape, the timing grade and its inputs, and the HTTP
  counter deltas, for the seven attempts here;
- [`receipt.json`](receipt.json): states, resolved cases (tool slice,
  configuration, replay backend) and `evidence.replay.fixture_rows`;
- for the originals, the same files in
  [`../fourcast-go-screen-20261216/`](../fourcast-go-screen-20261216/README.md),
  [`../fourcast-go-screen-addendum-s7cmd-depth-20261216/`](../fourcast-go-screen-addendum-s7cmd-depth-20261216/)
  and [`../fourcast-go-screen-addendum-daft-20261216/`](../fourcast-go-screen-addendum-daft-20261216/).

## The run

| | |
| --- | --- |
| replay server | the build from Swath `main` at `8506a81af0be`, `sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0`, configuration new-a ([qualification](../nara-instrument-qualification-8506a81af0be/RECORD.md)) |
| harness revision | `39f9e18747c35259e4715a1ce625e30ec6cad25e` |
| toolbox | `benchmark-toolbox@sha256:7af290898908d6ccf56fe974bea67925e31c2d8e18ab18b9678e6bd3b58f6b26` |
| fixture | SeekParquet manifest `eb0e7f5a…6684`; staged count 4,081,170 for every cell |
| deadlines | `worker_page` 85 ms, `pivot_probe` 35 ms, `structure_probe` 37 ms |
| box | `n4-highcpu-8`, Spot, `us-east1-b`, all seven; subject 2 vCPU / 8 GiB, server 4 vCPU / 4 GiB |
| limits | 7,200 s for ps3's revisit, 1,800 s for the six controls |
| attempts | seven, journaled 2026-12-17 10:26:23 to 10:26:25 UTC, group `fc-controls`; every one `planned`, none a replacement |

**Outcome order.** No attempt was preempted, so no replacement was owed or
dispatched: the receipt records each job as `SUCCEEDED` on Spot, and the
operator's reading of each job's provider events found no preemption event
(that event history is not in the committed receipt). Every attempt's evidence is `RESULT_BOUND`, each
`result_sha256` in `grading.json` equals the receipt's, and no attempt was
refused by the instrument (replay evidence `COMPLETE` in all seven). All
seven were therefore read under the fourth step of the order.

**Each attempt against its original's resolved case.** In `resolved_cases`,
every control's `tool_slice_sha256` and `config` equal its original's. What
differs is what the plan header declared: `replay.backend.server_image_uri`
(the released v0.6.0 image on the originals, the build here) and
`platform_sha256` (the harness revision) in all seven, and
`environment.timeout_s` (1,800 to 7,200) in ps3's revisit. Nothing else in the
resolved cases differs.

## Completion

All seven **completed** under rule 1's conditions: subject and worker exit 0,
a recorded row count with no row-count error, evidence `RESULT_BOUND`, replay
evidence `COMPLETE`, and the staged count, 4,081,170, in every attempt (the
receipt's `evidence.replay.fixture_rows` reads 4,081,170, verified, with a
difference of 0, in all seven). The server's 5xx counter delta is 0 in all
seven.

## The revisit: ps3 `list`, prefix count 5000

| | original cell | revisit |
| --- | --- | --- |
| attempt | `ps3.0b5e4e28d5ae.s1` / `ps3.0b5e4e28d5ae.s2` | `ps3.e6de221da23e.s1` |
| limit | 1,800 s | 7,200 s |
| subject / worker exit | s1: no `result.json` (`MISSING_EVIDENCE`); s2: 124 / 0 | 0 / 0 |
| rows | s2: none recorded | 4,081,170 (= staged) |
| grade | s2: `PRESSURE_DEGRADED` | `PRESSURE_DEGRADED` |
| `worker_page` (gate) | s2: 502,486, 32,216 overruns | 666,666, 21,896 overruns (fraction 0.0328, mean ratio 0.107) |
| other shapes | none | none |
| `http_requests` delta | s2: 502,469 | 666,667 |
| status classes | s2: 502,468 2xx, 1 4xx | 666,666 2xx, 1 4xx |
| resource samples (high-CPU) | s2: 179 (4) | 256 (1) |

The revisit **completed within 7,200 s**, with 4,081,170 rows, graded
`PRESSURE_DEGRADED`: it did not pass the server-pressure gate. `worker_page`
was the only shape the gate recorded, 666,666 of them; the HTTP counters, kept
separately above, show 666,667 answers, one of them a 4xx whose shape is not
established. The gate count exceeds the original replacement's, which stopped
at its 1,800 s limit, by 164,180. The paragraph states no
expectation for this count, and none is read from it. As the plan header
fixed, no further attempt is made in this stage, and the screen's record of
the cell stays **unresolved**.

## The pressure controls

Requests are the gate's per-shape counts, `worker_page` / `pivot_probe` /
`structure_probe`; a dash is a shape the attempt sent none of. "Expected" is
the plan header's count, stated where a request model justifies it.

| cell | original → control | requests, original | requests, control | difference | expected | held |
| --- | --- | --- | --- | --- | --- | --- |
| s7cmd recursive-tsv-nosort c16 depth 2 | `s7cmd.8e506aee29f3.s1` → `s7cmd.1fea6144ab80.s1` | 3,870 / – / 3,293 | 3,870 / – / 3,293 | none | 3,870 / – / 3,293 | yes |
| s7cmd recursive-tsv-nosort c64 depth 2 | `s7cmd.f47bf138c161.s1` → `s7cmd.260b333d7336.s1` | 3,870 / – / 3,293 | 3,870 / – / 3,293 | none | 3,870 / – / 3,293 | yes |
| s7cmd recursive-tsv-nosort c64 depth 4 | `s7cmd.7737a126156f.s1` → `s7cmd.733971b3a877.s1` | 3,915 / – / 3,305 | 3,915 / – / 3,305 | none | 3,915 / – / 3,305 | yes |
| rclone recursive-walk c64 | `rclone.8c9f50840322.s1` → `rclone.50d9c15c3d2c.s1` | – / – / 7,684 | – / – / 7,684 | none | – / – / 7,684 | yes |
| Daft glob-jsonl c32 | `daft.43c7f5bcbb73.s1` → `daft.8cd9a8cf1645.s1` | 4,536 / – / 673 | 4,536 / – / 673 | none | 4,536 / – / 673 | yes |
| Swath list-tsv c64 | `swath.2acf57b2d50a.s1` → `swath.2ae65a2761c5.s1` | 4,894 / 1 / 617 | 4,930 / 1 / 643 | +36 / 0 / +26 | none stated | not applicable |

Every attempt in this table answered only 2xx: the `http_requests` delta equals
the sum of its shapes (7,163, 7,163, 7,220, 7,684, 5,209 and 5,512 on the
originals; the same on the controls except Swath's, 5,574).

The expectation held exactly in all five controls that have one (two of them,
the s7cmd depth-2 cells, share one expected combination). Swath has no request
model; its counts differ from its original's as shown and are reported only.

### Grades and overruns

| cell | original grade | original overruns | control grade | control overruns | control passed the gate |
| --- | --- | --- | --- | --- | --- |
| s7cmd c16 depth 2 | `PRESSURE_DEGRADED` | `structure_probe` 33 of 3,293; `worker_page` 0 | `TIMING_VALID` | `structure_probe` 9 of 3,293; `worker_page` 0 | yes |
| s7cmd c64 depth 2 | `CAPACITY_FAILED` | `structure_probe` 2,328 of 3,293; `worker_page` 2 of 3,870 | `CAPACITY_FAILED` | `structure_probe` 2,125 of 3,293; `worker_page` 0 | no |
| s7cmd c64 depth 4 | `INSUFFICIENT_EVIDENCE` (2 resource samples) | `structure_probe` 2,228 of 3,305; `worker_page` 81 of 3,915 | `INSUFFICIENT_EVIDENCE` (2 resource samples) | `structure_probe` 2,143 of 3,305; `worker_page` 43 of 3,915 | not graded |
| rclone c64 | `CAPACITY_FAILED` | `structure_probe` 2,121 of 7,684 | `CAPACITY_FAILED` | `structure_probe` 2,216 of 7,684 | no |
| Daft c32 | `PRESSURE_DEGRADED` | `worker_page` 153 of 4,536; `structure_probe` 0 | `PRESSURE_DEGRADED` | `worker_page` 118 of 4,536; `structure_probe` 0 | no |
| Swath c64 | `INSUFFICIENT_EVIDENCE` (1 resource sample) | `worker_page` 109 of 4,894; `structure_probe` 1 of 617; `pivot_probe` 0 of 1 | `INSUFFICIENT_EVIDENCE` (1 resource sample) | `worker_page` 75 of 4,930; `structure_probe` 0 of 643; `pivot_probe` 0 of 1 | not graded |

"Passed the gate" means graded `TIMING_VALID`; `INSUFFICIENT_EVIDENCE` is a
gate that could not grade (fewer than five resource samples). The gate's
inputs per shape (mean, mean ratio, overrun fraction) and the resource
samples are in `grading.json`, `replay_timing_detail`; no control had a
replay-CPU sample at or above 0.9.

**The selected configuration** (s7cmd recursive-tsv-nosort at c64, depth 2,
the prefix-discovery place). Its control completed, so the paragraph's
provision for a control that does not complete does not apply. It repeated
its original's grade, `CAPACITY_FAILED`, with 2,125 of 3,293 structure probes
over their 37 ms deadline.

## Reading, as the paragraph fixes it

Completion repeated in all six controls, and the aggregate counts repeated in
the five with an expectation. On the qualified build one control passed the
server-pressure gate, three did not (two `CAPACITY_FAILED`, one
`PRESSURE_DEGRADED`), and two were not graded (`INSUFFICIENT_EVIDENCE`), as the
table above shows. The image, the harness revision and the instance
all changed between each original and its control, and one repeat separates
none of them from pressure or ordinary variation; why any grade or overrun
count moved is left unresolved. Every original keeps its classification.

## What this does not establish

- These rows are diagnostic and uncalibrated (`capacity_status:
  uncalibrated`). No row here is compared by wall time with any other row, and
  none is stated.
- The build's qualification covered two configurations on NARA only; no cell
  here was one of them, so each ran the build beyond what that qualification
  showed.
- Nothing here changes the screen's selection, eligibility or any original
  attempt's rule-1 class.

## Disclosure

Every s7cmd adapter mode passes `--connect-timeout-milliseconds 15000`,
inherited study setup (the SDK default is 3.1 s;
[`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md)). Swath's
range engine caps a bounded range's structure probe at two folder levels
(`structureLevels = 2`), a constant its source attributes to this bucket
(`internal/source/keyrange/structure.go:37-41` at v0.6.0); no cell compensates
for it. Daft is a library run through the study's launcher `daft_list.py`
inside the timed boundary, so its row is the tool plus that launcher
([`tools/daft/docs/running.md`](../../tools/daft/docs/running.md#the-launcher)).
ps3 has no unsigned path, so its row signed against the replay server.
