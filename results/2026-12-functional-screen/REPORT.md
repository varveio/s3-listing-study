# A functional screen of S3 listing tools on the Go replay server

Release `2026-12-functional-screen` · data as of 2026-12-17 · 78 settled attempts

This is the written companion to the data in this directory. Every number is
quoted from `attempts.jsonl`, `summary.csv`, `fixtures.json` or `manifest.json`
unless the text says otherwise, and every claim names its attempt in a table.
Decisions and anything the public rows do not carry are cited to the record
pages under [`receipts/`](../../receipts/). The instrument is explained once in
[`docs/instrument.md`](../../docs/instrument.md).

## What this release is

Thirteen listing tools were run against staged replay fixtures of real S3
buckets on the Go replay server, under the rules of the methodology's 2026-12
functional screen
([`docs/methodology.md`](../../docs/methodology.md), "Material screening
change — 2026-12-16" and the dated changes after it). Each bound replay row
records whether a configuration completed against a fixture, the row count it
returned against the fixture's staged count, the requests the server
answered, the subject's peak memory and CPU seconds, and the grade of the
instrument's server-pressure gate; one replay attempt has no bound evidence.
The release also carries the screen's ten controls and
revisits, which are not rungs and change no outcome of it, and the four
attempts of the live stage on the FourCast bucket.

It is a **functional screen**. It settles what ran and what each run returned.
It does not settle speed, and nothing in it orders tools. The
machine-readable ceiling in `manifest.json`:

| flag | value |
| --- | --- |
| `controlled_replay_diagnostics` | `true` |
| `calibrated_replay_benchmark` | `false` |
| `live_s3_performance` | `false` |
| `universal_tool_ranking` | `false` |
| `wall_time_comparison` | `false` |

Every row is `purpose: diagnostic`. The 74 replay rows ran on an
`UNCALIBRATED` instrument. The four live rows have no replay block and so no
capacity status or grade: each is a single observation against the live
bucket, never a measurement (`real-s3-rows-are-single-observations`). Each
row carries `outcome.wall_seconds`; it is a recorded property of that attempt
and supports no comparison, so this report does not use it.

How to read the tables:

- Rule 1 classes are the screen's: `passed`, `the tool's result` (a bound
  attempt that failed a check), `unresolved` (no conclusive attempt), and
  `completed` for the post-selection diagnostic, whose own paragraph governs it.
- "Rows / staged" is cardinality against the staged count, not key-by-key
  verification.
- "× minimum" divides the requests the server answered by the fixture's
  minimum page count, one page per 1,000 keys of its row total. A count follows
  each tool's listing mechanism; it is not a cost and not a speed. An attempt
  that did not complete gets no ratio: its count is marked "partial", the
  requests answered before a timeout or a kill, not an amplification.
- CPU seconds are the subject's own, on its own box; they are not compared.
- Tables are ordered by tool, then configuration, then fixture.

What one attempt per cell can say. Rule 1's classes record operational
outcomes, not causes, and the attribution they imply is asymmetric: a pressure
grade turns a timeout into unresolved infrastructure, while an attempt with no
bound evidence, which says nothing about the tool, used up the one replacement
of the ps3 prefix-count 5000 cell. Each cell ran once on Spot, apart from
that cell's one replacement, and ten were repeated once by the controls and
revisits; no row establishes reliability,
repeatability, scaling with width or size, or a best width.

## Who is behind this

Varve maintains this study and builds Swath, one of the tools in it
([`README.md`](../../README.md#who-is-behind-this)). Swath ran under the same
rules as every other tool, and it was not selected: the selection below records
the step at which each of its configurations left.

## The funnel

Three selection rungs, a selection, one post-selection diagnostic, the
screen's controls and revisits, and the live stage:

| stage | fixture | staged rows | record |
| --- | --- | ---: | --- |
| rung 1 | `noaa-nws-fourcastnetgfs-pds/seekparquet-eb0e7f5af5a2` (FourCast) | 4,081,170 | [receipt](../../receipts/fourcast-go-screen-20261216/README.md); [addenda](../../receipts/fourcast-go-screen-addendum-daft-20261216/RUNG.md) |
| rung 2 | `nara-1950-census/seekparquet-6ce6d7d12442` (NARA) | 13,540,310 | [record](../../receipts/nara-go-screen-20261216/RUNG.md); [addenda](../../receipts/nara-go-screen-addendum-daft-20261216/RUNG.md) |
| rung 3 | `real-changesets/current-2908fdf` (flat) | 13,868,442 | [record](../../receipts/real-changesets-go-screen-20261216/RUNG.md); [addenda](../../receipts/real-changesets-go-screen-addendum-daft-20261216/RUNG.md) |
| selection | — | — | [selection record](../../receipts/2026-12-screen-selection.md) |
| post-selection diagnostic | `aws-public-blockchain/seekparquet-c4a42eb4e7fb` (blockchain) | 143,008,674 | [record](../../receipts/aws-public-blockchain-post-selection-diagnostic-20261217/RECORD.md) |
| controls and revisits | FourCast and NARA, as above | as above | [FourCast record](../../receipts/fourcast-screen-controls-20261217/RECORD.md); [NARA record](../../receipts/nara-screen-controls-20261217/RECORD.md) |
| live stage | the live bucket `noaa-nws-fourcastnetgfs-pds` | none staged; two references | [record](../../receipts/noaa-nws-fourcastnetgfs-pds-live-20261217/RECORD.md) |

The staged counts are `fixtures.json`'s `object_count`: from each verified
SeekParquet manifest, and for flat from its staged bundle summary. On NARA,
rclone's walk, Daft and DataChain omit the fixture's zero-byte directory
markers by design, so their staged count is lower; the NARA records give it,
and the NARA table shows it. Each configuration entered a later rung only by passing rule 1 on
every rung it entered; a tool registered after a rung was written entered it
through an addendum on the same fixture, box and rules.

## Outcome matrix

| configuration | FourCast | NARA | flat | blockchain | control or revisit |
| --- | --- | --- | --- | --- | --- |
| aws-cli s3api-v2-text (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run | — |
| daft glob-jsonl c8 | passed | passed | passed | not run | — |
| daft glob-jsonl c32 | passed | passed | passed | not run | FourCast and NARA controls: completed |
| datachain list-storage-tsv, range_listing off | passed | not run: diagnostic of the knob | not run: diagnostic of the knob | not run | — |
| datachain list-storage-tsv, range_listing on | passed | passed | passed | not run | — |
| datachain read-storage-snapshot, range_listing off | passed | not run: diagnostic of the knob | not run: diagnostic of the knob | not run | — |
| datachain read-storage-snapshot, range_listing on | passed | passed | passed | not run | — |
| minio-mc recursive-json (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run | — |
| obstore stream-jsonl (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run | — |
| ps3 list, prefix-count 500 | passed | passed | passed | not run | — |
| ps3 list, prefix-count 5000 | unresolved | not run: did not pass | not run | not run | FourCast revisit: completed; cell stays unresolved |
| rclone recursive-fastlist (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run | — |
| rclone recursive-walk c8 | passed | the tool's result (timeout below the walk's floor; see NARA) | not run: did not pass | not run | NARA revisit: completed; class unchanged |
| rclone recursive-walk c64 | passed | passed | the tool's result | not run | FourCast control: completed |
| s3-fast-list list (serial) | passed | not run: rules 2 and 3 | not run | not run | — |
| s3-fast-list list-hinted-fixture c16 (assisted) | passed | not run: assisted | not run: assisted | not run | — |
| s3-fast-list list-hinted-fixture c100 (assisted) | passed | not run: assisted | not run: assisted | not run | — |
| s3kor list (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run | — |
| s3p ls-raw c16 | passed | passed | passed | not run | — |
| s3p ls-raw c100 | passed | passed | passed | completed | — |
| s5cmd fanout-fixture-with-dirs c64 (assisted) | passed | not run: assisted | not run: assisted | not run | — |
| s5cmd fanout-fixture-with-dirs c256 (assisted) | passed | not run: assisted | not run: assisted | not run | — |
| s5cmd recursive-with-dirs (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run | — |
| s7cmd recursive-tsv-nosort c16, depth 2 | passed | passed | passed | not run | FourCast control: completed |
| s7cmd recursive-tsv-nosort c64, depth 2 | passed | passed | passed | completed | FourCast control: completed |
| s7cmd recursive-tsv-nosort c64, depth 4 | passed | passed | passed | not run | FourCast and NARA controls: completed |
| swath list-tsv c16 | passed | passed | passed | not run | — |
| swath list-tsv c64 | passed | passed | passed | not run | FourCast control: completed |

| status | cells |
| --- | ---: |
| passed | 52 |
| completed (post-selection) | 2 |
| the tool's result | 2 |
| unresolved | 1 |
| not run | 55 |

The status tally counts the four fixture columns. The last column's ten
attempts all completed; they are read in "Controls and revisits" and change
no class above. The matrix has no live column: only the two selected
configurations and the aws-cli references ran live, and "The live stage"
holds those four rows.

Each cell is checked against the rows below and the rung records. "Serial
(rule 3)": rule 3 runs a single continuation chain on the first rung only, and
it applied to seven modes, the first rung's six and obstore's. No later-rung
projection is published for any of them. s3-fast-list's `list` was not carried
further (study decision) under rule 3, and also under rule 2: projected to
NARA, its peak came to 125.8 % of the serial cohort's 2 GiB ceiling, the
ceiling it ran under (the NARA plan's header); against the parallel cohort's
8 GiB the same projection is 31.5 %. "Assisted" modes, whose shards or cut points the harness
supplied, fill no selection place and were not carried further. The DataChain
`range_listing off` rows were declared a first-rung diagnostic of that knob
(its FourCast addendum's header).

## Configurations and setup

The study chose every configuration that ran; no tool's maintainers nominated
one (`configurations-chosen-by-the-study`). Widths are the tools' own knobs;
"default" is the documented default the plan names.

| tool | configurations run | category | set by the study or the harness | where |
| --- | --- | --- | --- | --- |
| aws-cli | s3api-v2-text | serial | — | the FourCast plan |
| daft | glob-jsonl, width 8 (default) and 32 | prefix discovery | study-authored launcher; on two subject vCPUs its request permits are 16 and 64 | [Daft](../../tools/daft/docs/running.md#the-launcher) |
| datachain | list-storage-tsv and read-storage-snapshot, `range_listing` on (default) and off | range splitting (on); a first-rung diagnostic (off) | study-authored launcher; at most two child processes on two subject vCPUs | [DataChain](../../tools/datachain/docs/running.md#why-a-launcher) |
| minio-mc | recursive-json | serial | — | the FourCast plan |
| obstore | stream-jsonl | serial | study-authored launcher | [obstore](../../tools/obstore/docs/running.md#the-launcher) |
| ps3 | list, prefix-count 500 (default) and 5000; its pager holds at most 256 requests, its prefix discovery is uncapped | prefix discovery | — | the FourCast plan |
| rclone | recursive-fastlist; recursive-walk, width 8 (default) and 64 | serial; prefix discovery | — | the FourCast plan |
| s3-fast-list | list; list-hinted-fixture, width 16 and 100 | serial; assisted | cut points supplied by the harness | the FourCast plan |
| s3kor | list | serial | — | the FourCast plan |
| s3p | ls-raw, width 16 and 100 (default) | range splitting | Node heap ceiling fixed at 75 % of the container by its adapter | [`tools/s3p/adapter/command.py`](../../tools/s3p/adapter/command.py) |
| s5cmd | recursive-with-dirs; fanout-fixture-with-dirs, width 64 and 256 | serial; assisted | shards supplied by the harness | the FourCast plan |
| s7cmd | recursive-tsv-nosort, width 16 and 64 (default) at depth 2 (default), and width 64 at depth 4 | prefix discovery | 15,000 ms connect timeout (the SDK's is 3.1 s); a `nofile=1048576` container limit no other subject gets | [`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md#adapter-and-harness-contract) |
| swath | list-tsv, width 16 and 64 (default) | range splitting | — ; its source caps a bounded range's structure probe at two folder levels, a constant it attributes to the FourCast bucket, and no cell compensates | [`docs/methodology.md`](../../docs/methodology.md), "Screening addenda and ceiling — 2026-12-16" |

The same knobs were not explored for every tool: only s7cmd got a second
discovery depth, no other tool's connect timeout or descriptor limit was set,
and the serial chains ran one configuration each. The effect of that on any
outcome is unknown. Each library's result is the tool plus its launcher, and
DataChain's two modes are different products, never pooled.

## The rows, by fixture

### FourCast (minimum 4,082 pages)

| tool | configuration | attempt | rule 1 | rows / staged | requests: page / delimiter / pivot | answered, × minimum | peak RSS (KiB) | CPU s, user / system | grade |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- |
| aws-cli | s3api-v2-text | `aws-cli.33f3194f1d58.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 86,380 | 415.0 / 1.3 | TIMING_VALID |
| daft | glob-jsonl c8 | `daft.b27d791aa664.s1` | passed | 4,081,170 / 4,081,170 | 4,536 / 673 / 0 | 5,209, ×1.28 | 865,084 | 40.0 / 3.4 | TIMING_VALID |
| daft | glob-jsonl c32 | `daft.43c7f5bcbb73.s1` | passed | 4,081,170 / 4,081,170 | 4,536 / 673 / 0 | 5,209, ×1.28 | 877,960 | 43.5 / 3.6 | PRESSURE_DEGRADED |
| datachain | list-storage-tsv range_listing off | `datachain.8a6158b9732b.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 96,864 | 31.8 / 1.2 | TIMING_VALID |
| datachain | list-storage-tsv range_listing on | `datachain.74de785c6be6.s1` | passed | 4,081,170 / 4,081,170 | 5,270 / 1 / 2 | 5,273, ×1.29 | 155,860 | 81.8 / 2.3 | INSUFFICIENT_EVIDENCE |
| datachain | read-storage-snapshot range_listing off | `datachain.88763da0ac6b.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 236,356 | 53.8 / 1.9 | TIMING_VALID |
| datachain | read-storage-snapshot range_listing on | `datachain.c1e2e04545e5.s1` | passed | 4,081,170 / 4,081,170 | 5,349 / 1 / 2 | 5,352, ×1.31 | 289,164 | 116.6 / 3.0 | TIMING_VALID |
| minio-mc | recursive-json | `minio-mc.188f3ca76fb1.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 53,584 | 125.7 / 19.0 | TIMING_VALID |
| obstore | stream-jsonl | `obstore.98f710ec3615.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 53,516 | 30.4 / 1.8 | TIMING_VALID |
| ps3 | list prefix-count 500 | `ps3.10584f53708d.s1` | passed | 4,081,170 / 4,081,170 | 18,371 / 0 / 0 | 18,372, ×4.50 | 123,960 | 125.4 / 6.6 | TIMING_VALID |
| ps3 | list prefix-count 5000 | `ps3.0b5e4e28d5ae.s1` | no evidence | — / 4,081,170 | — | no evidence | — | — | — |
| ps3 | list prefix-count 5000 | `ps3.0b5e4e28d5ae.s2` | unresolved | — / 4,081,170 | 502,486 / 0 / 0 | 502,469, partial | 227,544 | 420.6 / 36.3 | PRESSURE_DEGRADED |
| rclone | recursive-fastlist | `rclone.31f17338721a.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 78,932 | 93.8 / 5.9 | TIMING_VALID |
| rclone | recursive-walk c8 | `rclone.83e61925433d.s1` | passed | 4,081,170 / 4,081,170 | 0 / 7,684 / 0 | 7,684, ×1.88 | 130,912 | 126.9 / 7.5 | TIMING_VALID |
| rclone | recursive-walk c64 | `rclone.8c9f50840322.s1` | passed | 4,081,170 / 4,081,170 | 0 / 7,684 / 0 | 7,684, ×1.88 | 360,768 | 127.8 / 7.4 | CAPACITY_FAILED |
| s3-fast-list | list | `s3-fast-list.a0096d44a5ba.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 795,224 | 830.0 / 1.9 | TIMING_VALID |
| s3-fast-list | list-hinted-fixture c16 | `s3-fast-list.330a0615f9a1.s1` | passed | 4,081,170 / 4,081,170 | 4,288 / 0 / 0 | 4,288, ×1.05 | 832,176 | 84.5 / 1.0 | TIMING_VALID |
| s3-fast-list | list-hinted-fixture c100 | `s3-fast-list.be461f30ca65.s1` | passed | 4,081,170 / 4,081,170 | 4,288 / 0 / 0 | 4,288, ×1.05 | 858,624 | 56.6 / 1.1 | INSUFFICIENT_EVIDENCE |
| s3kor | list | `s3kor.e51a39b221c9.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 53,936 | 76.4 / 6.6 | TIMING_VALID |
| s3p | ls-raw c16 | `s3p.e932cd6e2002.s1` | passed | 4,081,170 / 4,081,170 | 6,708 / 0 / 0 | 6,708, ×1.64 | 200,388 | 163.3 / 8.0 | TIMING_VALID |
| s3p | ls-raw c100 | `s3p.eb6e7222bc60.s1` | passed | 4,081,170 / 4,081,170 | 6,708 / 0 / 0 | 6,708, ×1.64 | 269,496 | 131.5 / 7.0 | TIMING_VALID |
| s5cmd | fanout-fixture-with-dirs c64 | `s5cmd.aa2e95836603.s1` | passed | 4,081,170 / 4,081,170 | 4,539 / 0 / 0 | 4,539, ×1.11 | 119,772 | 136.0 / 5.8 | PRESSURE_DEGRADED |
| s5cmd | fanout-fixture-with-dirs c256 | `s5cmd.8d2cb472a090.s1` | passed | 4,081,170 / 4,081,170 | 4,539 / 0 / 0 | 4,539, ×1.11 | 413,776 | 150.7 / 6.7 | PRESSURE_DEGRADED |
| s5cmd | recursive-with-dirs | `s5cmd.0e182c90f9cf.s1` | passed | 4,081,170 / 4,081,170 | 4,082 / 0 / 0 | 4,082, ×1.00 | 53,900 | 144.2 / 6.7 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c16 depth 2 | `s7cmd.8e506aee29f3.s1` | passed | 4,081,170 / 4,081,170 | 3,870 / 3,293 / 0 | 7,163, ×1.75 | 53,440 | 37.1 / 2.8 | PRESSURE_DEGRADED |
| s7cmd | recursive-tsv-nosort c64 depth 2 | `s7cmd.f47bf138c161.s1` | passed | 4,081,170 / 4,081,170 | 3,870 / 3,293 / 0 | 7,163, ×1.75 | 53,608 | 32.4 / 2.0 | CAPACITY_FAILED |
| s7cmd | recursive-tsv-nosort c64 depth 4 | `s7cmd.7737a126156f.s1` | passed | 4,081,170 / 4,081,170 | 3,915 / 3,305 / 0 | 7,220, ×1.77 | 93,828 | 32.6 / 1.3 | INSUFFICIENT_EVIDENCE |
| swath | list-tsv c16 | `swath.f7bfce5dfec9.s1` | passed | 4,081,170 / 4,081,170 | 4,373 / 119 / 1 | 4,493, ×1.10 | 814,724 | 10.7 / 1.5 | INSUFFICIENT_EVIDENCE |
| swath | list-tsv c64 | `swath.2acf57b2d50a.s1` | passed | 4,081,170 / 4,081,170 | 4,894 / 617 / 1 | 5,512, ×1.35 | 1,126,144 | 12.0 / 1.9 | INSUFFICIENT_EVIDENCE |

The prefix-count 5000 cell has two attempts. The first has no bound evidence:
every outcome field is `null`, and both figures draw it with no bar, labelled
"no bound evidence", not zero (`evidence-not-bound` in the manifest). Rule 1 treats such an attempt
as inconclusive, so the cell had its one replacement. The replacement timed
out on a `PRESSURE_DEGRADED` attempt, which rule 1 counts as unresolved
infrastructure, so the cell is unresolved (the NARA plan's header). Its
revisit, under a longer limit, completed on a `PRESSURE_DEGRADED` attempt;
as registered, the cell stays unresolved ("Controls and revisits").

### NARA (minimum 13,541 pages)

| tool | configuration | attempt | rule 1 | rows / staged | requests: page / delimiter / pivot | answered, × minimum | peak RSS (KiB) | CPU s, user / system | grade |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- |
| daft | glob-jsonl c8 | `daft.0f81b7ab0de8.s1` | passed | 13,540,306 / 13,540,306 | 13,456 / 596 / 0 | 14,052, ×1.04 | 2,215,932 | 148.0 / 10.3 | TIMING_VALID |
| daft | glob-jsonl c32 | `daft.0027edd13866.s1` | passed | 13,540,306 / 13,540,306 | 13,456 / 596 / 0 | 14,052, ×1.04 | 2,240,948 | 142.9 / 10.3 | PRESSURE_DEGRADED |
| datachain | list-storage-tsv range_listing on | `datachain.6ea4a3a203a0.s1` | passed | 13,540,306 / 13,540,306 | 15,696 / 1 / 2 | 15,699, ×1.16 | 145,396 | 250.9 / 7.1 | TIMING_VALID |
| datachain | read-storage-snapshot range_listing on | `datachain.bb91f1c3ef51.s1` | passed | 13,540,306 / 13,540,306 | 15,926 / 1 / 2 | 15,929, ×1.18 | 278,084 | 335.3 / 9.1 | TIMING_VALID |
| ps3 | list prefix-count 500 | `ps3.34539fc09381.s1` | passed | 13,540,310 / 13,540,310 | 96,369 / 0 / 0 | 96,370, ×7.12 | 1,837,588 | 475.4 / 21.7 | TIMING_VALID |
| rclone | recursive-walk c8 | `rclone.4c5873f81674.s1` | the tool's result | — / 13,540,306 | 0 / 279,271 / 0 | 279,263, partial | 169,552 | 228.4 / 24.7 | TIMING_VALID |
| rclone | recursive-walk c64 | `rclone.be6a4c234f71.s1` | passed | 13,540,306 / 13,540,306 | 0 / 482,313 / 0 | 482,313, ×35.62 | 187,392 | 406.0 / 37.3 | TIMING_VALID |
| s3p | ls-raw c16 | `s3p.8f4c619f29ab.s1` | passed | 13,540,310 / 13,540,310 | 26,216 / 0 / 0 | 26,216, ×1.94 | 201,520 | 402.2 / 20.4 | TIMING_VALID |
| s3p | ls-raw c100 | `s3p.f65153832eb5.s1` | passed | 13,540,310 / 13,540,310 | 26,216 / 0 / 0 | 26,216, ×1.94 | 249,988 | 429.2 / 22.8 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c16 depth 2 | `s7cmd.cc80ceb60bce.s1` | passed | 13,540,310 / 13,540,310 | 252,100 / 475 / 0 | 252,575, ×18.65 | 218,792 | 145.2 / 13.6 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c64 depth 2 | `s7cmd.13d9eeb44e9a.s1` | passed | 13,540,310 / 13,540,310 | 252,100 / 475 / 0 | 252,575, ×18.65 | 264,656 | 134.8 / 11.6 | CAPACITY_FAILED |
| s7cmd | recursive-tsv-nosort c64 depth 4 | `s7cmd.89d899bd1301.s1` | passed | 13,540,310 / 13,540,310 | 0 / 482,313 / 0 | 482,313, ×35.62 | 340,580 | 195.7 / 22.0 | PRESSURE_DEGRADED |
| swath | list-tsv c16 | `swath.f73a59bbbafe.s1` | passed | 13,540,310 / 13,540,310 | 13,801 / 18 / 23 | 13,842, ×1.02 | 1,117,372 | 36.4 / 4.3 | TIMING_VALID |
| swath | list-tsv c64 | `swath.8e11eb1e0c13.s1` | passed | 13,540,310 / 13,540,310 | 14,327 / 64 / 13 | 14,404, ×1.06 | 1,445,376 | 40.2 / 4.5 | INSUFFICIENT_EVIDENCE |

rclone's walk at width 8 reached its timeout on a `TIMING_VALID` attempt, so
rule 1 counts it as the tool's result, and that class stands as registered.
The attempt does not show a limitation of the tool: the timeout was below the
least time the walk could take at this width on this fixture
(`nara-walk-c8-timeout-below-floor`; [the NARA record](../../receipts/nara-go-screen-20261216/RUNG.md)):

| quantity | value | from |
| --- | ---: | --- |
| requests the walk needs, all `delimiter=/` | 482,313 | `rclone.be6a4c234f71.s1`, the same walk at width 64 |
| the plan's structure-probe deadline | 50 ms | the NARA plan's latency model |
| width | 8 | the cell |
| least time, eight requests always in flight, no client cost | 3,014.5 s | 482,313 × 50 ms / 8 |
| the plan's timeout | 1,800 s | the NARA plan |
| most requests that timeout allows | 288,000 | 1,800 s × 8 / 50 ms |
| requests the server answered | 279,263 | `rclone.4c5873f81674.s1` |

The flat plan made the same check for its single-chain cells and raised its
timeout to 5,400 s; the NARA plan made none. The walk's revisit at that limit
completed with 482,313 structure probes and nothing else, which is consistent
with the premise above; the original class stands ("Controls and revisits").
The instrument's own
qualification attempts on this fixture are in the instrument section.

### Flat (minimum 13,869 pages)

| tool | configuration | attempt | rule 1 | rows / staged | requests: page / delimiter / pivot | answered, × minimum | peak RSS (KiB) | CPU s, user / system | grade |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- |
| daft | glob-jsonl c8 | `daft.f92a0a6ac942.s1` | passed | 13,868,442 / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 2,907,884 | 123.4 / 9.4 | TIMING_VALID |
| daft | glob-jsonl c32 | `daft.6d8ed0a5ba35.s1` | passed | 13,868,442 / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 2,924,124 | 124.4 / 9.4 | TIMING_VALID |
| datachain | list-storage-tsv range_listing on | `datachain.d2bece0e8879.s1` | passed | 13,868,442 / 13,868,442 | 14,426 / 1 / 2 | 14,429, ×1.04 | 122,392 | 191.7 / 4.4 | TIMING_VALID |
| datachain | read-storage-snapshot range_listing on | `datachain.176b440bae8c.s1` | passed | 13,868,442 / 13,868,442 | 14,416 / 1 / 2 | 14,419, ×1.04 | 269,768 | 303.4 / 5.9 | TIMING_VALID |
| ps3 | list prefix-count 500 | `ps3.9f9017fe3119.s1` | passed | 13,868,442 / 13,868,442 | 50,619 / 0 / 0 | 50,620, ×3.65 | 2,937,384 | 454.5 / 16.2 | TIMING_VALID |
| rclone | recursive-walk c64 | `rclone.e730bce12faf.s1` | the tool's result | — / 13,868,442 | 0 / 13,869 / 0 | 13,869, partial | 8,375,600 | 207.8 / 20.4 | TIMING_VALID |
| s3p | ls-raw c16 | `s3p.378ecfcaee33.s1` | passed | 13,868,442 / 13,868,442 | 19,940 / 0 / 0 | 19,940, ×1.44 | 204,196 | 339.8 / 17.0 | TIMING_VALID |
| s3p | ls-raw c100 | `s3p.43e7d667dda5.s1` | passed | 13,868,442 / 13,868,442 | 19,940 / 0 / 0 | 19,940, ×1.44 | 248,292 | 300.4 / 16.4 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c16 depth 2 | `s7cmd.4f01a872d32f.s1` | passed | 13,868,442 / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 53,904 | 76.7 / 6.4 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c64 depth 2 | `s7cmd.f0e29f24ea95.s1` | passed | 13,868,442 / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 54,040 | 74.9 / 5.8 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c64 depth 4 | `s7cmd.e8bc3a595ffb.s1` | passed | 13,868,442 / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 53,656 | 74.6 / 5.9 | TIMING_VALID |
| swath | list-tsv c16 | `swath.e930e4ed97f4.s1` | passed | 13,868,442 / 13,868,442 | 13,957 / 1 / 1 | 13,959, ×1.01 | 1,123,840 | 34.3 / 3.4 | TIMING_VALID |
| swath | list-tsv c64 | `swath.089535cb4e74.s1` | passed | 13,868,442 / 13,868,442 | 14,088 / 1 / 1 | 14,090, ×1.02 | 1,264,444 | 34.6 / 3.5 | INSUFFICIENT_EVIDENCE |

rclone's wider walk on this fixture was killed: subject exit −9, worker exit
1, no row count. Its recorded peak RSS is in the table. The flat record puts
that peak at 99.8 % of the configured 8 GiB ceiling; it attributes no cause,
and neither does this report. Rule 1 counts the attempt as the tool's result.

Rule 2 projects a later rung's memory by the fixture's row total, and two
records show its limit (`rule-2-limit`; [`docs/methodology.md`](../../docs/methodology.md),
"Rule 2's limit, recorded — 2026-12-16"):

| attempt | projected from NARA, of the 8 GiB ceiling | recorded peak, of the ceiling | record |
| --- | ---: | ---: | --- |
| `rclone.e730bce12faf.s1` | 2.3 % | 99.8 % | [flat record](../../receipts/real-changesets-go-screen-20261216/RUNG.md) |
| `daft.f92a0a6ac942.s1` | 27.1 % | 34.7 % | [flat addenda record](../../receipts/real-changesets-go-screen-addendum-daft-20261216/RUNG.md) |
| `daft.6d8ed0a5ba35.s1` | 27.4 % | 34.9 % | the same |

Both Daft peaks exceeded their projections and stayed below the ceiling.

### Request counts the rows do not explain

Two observations about the ps3 attempts that completed, the revisit included,
whose relation this report leaves open. In the rows, each one's request total
is one above its page-shape count. Separately, each receipt's grading extract
records one 4xx answer for each of them (the FourCast, NARA, flat and FourCast
controls receipts' `grading.json`). In the
attempts that timed out, the per-shape count exceeds the total:

| attempt | total answered | per-shape sum |
| --- | ---: | ---: |
| `ps3.0b5e4e28d5ae.s2` | 502,469 | 502,486 |
| `rclone.4c5873f81674.s1` | 279,263 | 279,271 |

The rows record both counters as the server reported them. This report does
not explain the difference.

### The figures

The requests figure lists the 68 replay attempts in the tables' order, each
control or revisit after its original, with a literal label per attempt
(tool, distinguishing settings, fixture, and "control" or "revisit" where it
is one). The peak-RSS figure adds the four live rows, labelled "live" and
"(8 vCPU)"; the requests figure leaves them out, since a live row has no
replay counter. A bar's colour encodes its bucket, named in a legend under
the title, and nothing else, so the live rows take the FourCast colour. The attempt with no bound evidence is drawn with no bar, and the three
attempts that did not complete are labelled "partial". Each caption carries
the setup disclosures above.

![Requests the replay server answered, per configuration and fixture](charts/requests-answered.svg)

![Peak resident memory of the subject, per configuration and fixture](charts/peak-rss.svg)

Peak RSS includes the worker's recorded floor, which is sampled and
approximate: some plotted peaks fall slightly below it, as
[`benchmark/docs/model.md`](../../benchmark/docs/model.md) allows, so a peak
near the floor does not isolate the subject's own footprint.

## The selection

The selection is the output of the methodology's pre-registered rule, applied
sentence by sentence in [`receipts/2026-12-screen-selection.md`](../../receipts/2026-12-screen-selection.md)
(`selection-is-a-rule-output`). It is not a finding that any tool is better.

Eligible: completed at least one rung, passed rule 1 on every rung entered,
and not set aside by rule 2, rule 3 or the spend ceiling. The rule's preferences
then apply in order: all five contract fields (key, size, ETag, mtime, storage
class), then every stated setting at its documented default, then a draw. Each
narrows only if some remaining configuration satisfies it. The record quotes
each sentence of the rule.

| category | configuration | left at | why |
| --- | --- | --- | --- |
| prefix discovery | ps3 list, prefix-count 500 | five contract fields | lacks ETag and storage class |
| prefix discovery | daft glob-jsonl c8 | five contract fields | key and size only |
| prefix discovery | daft glob-jsonl c32 | five contract fields | key and size only |
| prefix discovery | s7cmd c16, depth 2 | documented default | width moved off its default |
| prefix discovery | s7cmd c64, depth 4 | documented default | depth moved off its default |
| prefix discovery | **s7cmd c64, depth 2** | **selected** | the only configuration left |
| range splitting | datachain tsv, range_listing on | five contract fields | lacks storage class |
| range splitting | datachain snapshot, range_listing on | five contract fields | lacks storage class |
| range splitting | s3p ls-raw c16 | documented default | width moved off its default |
| range splitting | swath list-tsv c16 | documented default | width moved off its default |
| range splitting | swath list-tsv c64 | the seeded draw | not drawn |
| range splitting | **s3p ls-raw c100** | **selected** | the seeded draw |

Not eligible: rclone's walk at both widths and ps3 at prefix-count 5000, for
the rule-1 outcomes above. In neither category: the serial chains, the assisted
modes and the DataChain `range_listing off` rows.

The draw's inputs are the two remaining configurations' first-rung case ids,
sorted, and the seed in the campaign's terms file:

| input | value |
| --- | --- |
| sorted case ids | `s3p.eb6e7222bc60`, `swath.2acf57b2d50a` |
| rule | `random.Random(20261216).choice` |
| chosen | `s3p.eb6e7222bc60` |

The record gives the command and its full output. Varve, which maintains this
study, builds Swath; the selection has no discretionary step, and neither Swath
configuration was selected.

What bounds the outcome, none of it a finding about quality: the study chose
which configurations entered; every configuration in either category had two
subject vCPUs, which bound DataChain's child processes and Daft's request
permits; s7cmd ran with the setup in the table above; and in prefix discovery
only s7cmd's product carries all five fields, so that preference left only
s7cmd configurations there.

## The post-selection diagnostic

Both selected configurations ran once on the blockchain fixture under the
methodology's "Post-selection diagnostics — 2026-12-17"
(`post-selection-diagnostic-not-a-rung`): not a rung, no eligibility, no
selection.

| tool | configuration | attempt | status | rows / staged | requests: page / delimiter / pivot | answered, × minimum (143,009) | peak RSS (KiB) | CPU s, user / system | grade |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- |
| s3p | ls-raw c100 | `s3p.38cc6330df3c.s1` | completed | 143,008,674 / 143,008,674 | 271,952 / 0 / 0 | 271,952, ×1.90 | 349,100 | 6615.5 / 275.3 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c64 depth 2 | `s7cmd.66ceb4eaabe2.s1` | completed | 143,008,674 / 143,008,674 | 143,030 / 10 / 0 | 143,040, ×1.00 | 57,464 | 1234.9 / 47.9 | TIMING_VALID |

The request counts by shape match the plan header's stated expectations
exactly; the record compares them. Not in the rows, from the record: each
subject's container reached its 8 GiB memory ceiling with small resident
memory and no OOM kill, an observation the plan did not anticipate.

Only the fixture's worker-page deadline, 94 ms, was cross-checked against the
live bucket: each of three counted serial controls timed plain 1,000-key pages
with no delimiter, so no structure or pivot probe was checked
(`large-fixture-latency-cross-check`;
[the fixture audit](../../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/README.md#deadlines)).
The rule that compares the median of three controls was adopted after the
first control, which missed the tolerance; the methodology's "Post-selection
diagnostics — 2026-12-17" counts it as the first of the three.

| control | serial p50 | above the deadline |
| --- | ---: | ---: |
| 1 | 113.0 ms | 20.2 %, outside the 15 % tolerance |
| 2 | 96.8 ms | 3.0 % |
| 3 | 94.5 ms | 0.5 % |
| median | 96.8 ms | 3.0 %, within it |

## Controls and revisits

Ten attempts declared after the selection and before their data, under the
methodology's "Screen controls and revisits — 2026-12-17"
(`screen-controls-not-rungs`). They are descriptive: not rungs, no
eligibility, no original reclassified, the selection unchanged, and nothing
inferred about cause. Each ran once on the build from Swath `main` at
`8506a81af0be`, otherwise as its original cell apart from the two revisits'
longer limits, given below; none is a cell that build was qualified on. All ten completed with the staged count, none was
preempted, and every answer was 2xx except the ps3 revisit's one 4xx
([FourCast record](../../receipts/fourcast-screen-controls-20261217/RECORD.md),
[NARA record](../../receipts/nara-screen-controls-20261217/RECORD.md)).

**The revisits.** Two cells that timed out under their original limits:

| cell | original | revisit | limit | rows / staged | requests: page / delimiter / pivot | grade | registered reading |
| --- | --- | --- | ---: | --- | --- | --- | --- |
| rclone recursive-walk c8, NARA | `rclone.4c5873f81674.s1` | `rclone.25c8b8362867.s1` | 5,400 s | 13,540,306 / 13,540,306 | 0 / 482,313 / 0 | TIMING_VALID | consistent with the premise; the original class is unchanged |
| ps3 list prefix-count 5000, FourCast | `ps3.0b5e4e28d5ae.s2` | `ps3.e6de221da23e.s1` | 7,200 s | 4,081,170 / 4,081,170 | 666,666 / 0 / 0 | PRESSURE_DEGRADED | completed within 7,200 s on a pressure-graded attempt; the cell stays unresolved |

The ps3 revisit's request total is 666,667. The plan stated no expected count
for it, and none is read from it.

**The pressure controls.** One per selection-category cell whose original was
pressure-graded, or ungraded with recorded overruns, and that had not already
run on the qualified build: NARA's s7cmd c64 depth 2 is left out, since the
qualification already repeated it on that build. The two revisits above are
separate from the eight. Requests are page /
delimiter / pivot; overruns are the gate's, per shape, from each receipt's
`grading.json`.

| cell | original → control | requests, original → control | expected count held | original grade, overruns | control grade, overruns |
| --- | --- | --- | --- | --- | --- |
| s7cmd c16 depth 2, FourCast | `s7cmd.8e506aee29f3.s1` → `s7cmd.1fea6144ab80.s1` | 3,870 / 3,293 / 0, the same | yes | PRESSURE_DEGRADED; 33 of 3,293 delimiter | TIMING_VALID; 9 of 3,293 delimiter |
| s7cmd c64 depth 2, FourCast (selected) | `s7cmd.f47bf138c161.s1` → `s7cmd.260b333d7336.s1` | 3,870 / 3,293 / 0, the same | yes | CAPACITY_FAILED; 2,328 of 3,293 delimiter, 2 of 3,870 page | CAPACITY_FAILED; 2,125 of 3,293 delimiter |
| s7cmd c64 depth 4, FourCast | `s7cmd.7737a126156f.s1` → `s7cmd.733971b3a877.s1` | 3,915 / 3,305 / 0, the same | yes | INSUFFICIENT_EVIDENCE; 2,228 of 3,305 delimiter, 81 of 3,915 page | INSUFFICIENT_EVIDENCE; 2,143 of 3,305 delimiter, 43 of 3,915 page |
| rclone walk c64, FourCast | `rclone.8c9f50840322.s1` → `rclone.50d9c15c3d2c.s1` | 0 / 7,684 / 0, the same | yes | CAPACITY_FAILED; 2,121 of 7,684 delimiter | CAPACITY_FAILED; 2,216 of 7,684 delimiter |
| daft c32, FourCast | `daft.43c7f5bcbb73.s1` → `daft.8cd9a8cf1645.s1` | 4,536 / 673 / 0, the same | yes | PRESSURE_DEGRADED; 153 of 4,536 page | PRESSURE_DEGRADED; 118 of 4,536 page |
| swath c64, FourCast | `swath.2acf57b2d50a.s1` → `swath.2ae65a2761c5.s1` | 4,894 / 617 / 1 → 4,930 / 643 / 1 | none stated; reported only | INSUFFICIENT_EVIDENCE; 109 of 4,894 page, 1 of 617 delimiter | INSUFFICIENT_EVIDENCE; 75 of 4,930 page |
| s7cmd c64 depth 4, NARA | `s7cmd.89d899bd1301.s1` → `s7cmd.308133dc986b.s1` | 0 / 482,313 / 0, the same | yes | PRESSURE_DEGRADED; 7,632 of 482,313 delimiter | PRESSURE_DEGRADED; 8,146 of 482,313 delimiter |
| daft c32, NARA | `daft.0027edd13866.s1` → `daft.cf8aa18d47b9.s1` | 13,456 / 596 / 0, the same | yes | PRESSURE_DEGRADED; 31 of 596 delimiter | PRESSURE_DEGRADED; 10 of 596 delimiter |

Completion repeated in all eight controls, and the request counts repeated
exactly in the seven whose plan stated an expectation. Of the eight, one
passed the server-pressure gate, five did not, and two were not graded.

What this does and does not establish. Between each original and its control
the image, the harness revision and the instance all changed, and one repeat
separates none of them from pressure or ordinary variation. The controls show
whether completion and the aggregate counts repeated and whether each control
passed the gate; why any grade or overrun count moved is left unresolved, no
original is reclassified, and the build is qualified for none of these cells.

## The live stage

The two selected configurations ran once each against the live FourCast
bucket, between two aws-cli reference listings, under the methodology's
"Live diagnostics of the selected configurations — 2026-12-17" and "The live
stage, gated on listing — 2026-12-17", in the order the
[live plan](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml)
fixes ([the stage record](../../receipts/noaa-nws-fourcastnetgfs-pds-live-20261217/RECORD.md)).

**The gate** was listing (`live-stage-gated-on-listing`;
[the access-check record](../../receipts/noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/README.md)). The plan lets the stage start only
if the check's job settled without preemption, its record matches the plan,
both listing verdicts pass, no request in it was answered 503 or `SlowDown`,
and every cell is submitted within 24 hours of it; the job's exit code is not
read. All of that held. The job itself settled `FAILED` with exit 1, and the
record's `outcome` is `fail`, both because of one `HeadObject` verdict, which
the gate does not require, since no cell sends `HeadObject`:

| request | signed | status | verdict |
| --- | --- | --- | --- |
| listing | no | 200 | pass |
| listing | yes | 200, the same rows | pass |
| `HeadObject`, existing key | yes | 403 | fail |
| `HeadObject`, absent key | yes | 404 | pass |
| `HeadObject`, existing key | no | 200 | recorded |
| `HeadObject`, absent key | no | 404 | recorded |

**The cells** then continued one at a time: after each, the next was
dispatched only if its job settled without preemption, the attempt was bound
with subject and worker exit 0, a row count and its product retained, and no
`SlowDown` or 503 appeared in any surviving artifact. Anything else would have
ended the stage, with no replacement. Nothing ended it.

| step | role | configuration | attempt | signing | version | subject / worker exit | rows | peak RSS (KiB) |
| --- | --- | --- | --- | --- | --- | --- | ---: | ---: |
| 1 | opening reference | aws-cli s3api-v2-text, serial | `aws-cli.c1e164fa98c1.s1` | unsigned | 2.44.1 | 0 / 0 | 4,081,170 | 87,844 |
| 2 | subject | s7cmd recursive-tsv-nosort c64, depth 2 | `s7cmd.d5f1ebeb2873.s1` | unsigned | 1.11.0 | 0 / 0 | 4,081,170 | 54,028 |
| 3 | subject | s3p ls-raw c100 | `s3p.62877bf517c9.s1` | signed, role `public-read` | 3.7.2 | 0 / 0 | 4,081,170 | 286,184 |
| 4 | closing reference | aws-cli s3api-v2-text, serial | `aws-cli.c1e164fa98c1.s2` | unsigned | 2.44.1 | 0 / 0 | 4,081,170 | 88,104 |

All four completed, `RESULT_BOUND`, not timed out. **The bracket** resolved:
the two references agree, and both subjects' counts agree with both. The
bracket's span, from the opening reference's `started_at` to the closing
reference's `finished_at`, was 2,847.5 s, inside the plan's maximum of
10,800 s. **The inspection**, from the stage record (the operator's readings,
not a row field): every attempt's `result.json`, product and stderr log was
searched, and none held a throttling or 503 line. Whether a throttle an SDK
retried leaves a line in these logs is not established for any of the three
tools, so throttling absorbed without a retained signal cannot be excluded.

What the stage shows: each selected configuration completed against the
live bucket in that window, and its count agreed with both references. What
it does not show (`live-rows-count-agreement-only`): key-level agreement,
which no step examined (the four products are retained); anything about rate, timing or request
volume; or any validation of the replay screen. The order was fixed, one
subject signed, and the subject saw all 8 vCPUs here against 2 in the screen
(`live-stage-boxes`). The live plan requires two further disclosures
wherever these rows appear. s7cmd passed `--connect-timeout-milliseconds
15000`, inherited study setup whose reason no committed record states
(`s7cmd-connect-timeout`). The access check and the signed s3p cell both named
the credential secret's latest version, not a numbered one, and which version
each received is not recorded (`unpinned-credential-version`; the
[live plan](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml), the
[access-check record](../../receipts/noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/README.md)).

## The instrument in this release

Two Go `swath-replay` images served these rows (`instrument-two-images`;
[`docs/instrument.md`](../../docs/instrument.md#a-go-server-built-from-swath-main)).

| image | rows |
| --- | --- |
| `sha256:47009ce38b4e…`, Swath v0.6.0's release | the three rungs, their addenda and the qualification's old arm |
| `sha256:0ab7ef2227fe…`, a build from Swath `main` at `8506a81af0be` | the qualification's two new arms, the post-selection diagnostic, and the controls and revisits |

The build was qualified against the release, for two configurations on NARA,
before any row relied on it
([the qualification record](../../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md)).
The post-selection diagnostic and the ten controls and revisits ran it beyond
that qualification, as registered diagnostics. On it, three of the six
FourCast controls and both NARA controls were again pressure-graded, as their
originals were, and the ps3 revisit was pressure-graded too.
Both new arms qualified, and the pre-registered precedence selected `new-a`:
the release's allocation, with the build's own options at their defaults and
`HeadObject` off. The old arm's s7cmd attempt is `CAPACITY_FAILED`; the rule
required both sides to be gradable and only the build's side to be
`TIMING_VALID`. The qualification covers two
configurations on the NARA fixture, at one box size, one attempt per side:

| arm | tool | attempt | image | rows | answered | grade |
| --- | --- | --- | --- | ---: | ---: | --- |
| qual-new-a | s3p | `s3p.d83137f25469.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 26,216 | TIMING_VALID |
| qual-new-a | s7cmd | `s7cmd.24e2e5261d92.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 252,575 | TIMING_VALID |
| qual-new-b | s3p | `s3p.0d74940a3dbf.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 26,216 | TIMING_VALID |
| qual-new-b | s7cmd | `s7cmd.db0e3fd007c9.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 252,575 | TIMING_VALID |
| qual-old | s3p | `s3p.099244649241.s1` | `sha256:47009ce38b4e…` | 13,540,310 | 26,216 | TIMING_VALID |
| qual-old | s7cmd | `s7cmd.d7b231ca3105.s1` | `sha256:47009ce38b4e…` | 13,540,310 | 252,575 | CAPACITY_FAILED |

Grades across all 78 rows (`manifest.json`):

| grade | rows |
| --- | ---: |
| `TIMING_VALID` | 47 |
| `PRESSURE_DEGRADED` | 11 |
| `INSUFFICIENT_EVIDENCE` | 9 |
| `CAPACITY_FAILED` | 6 |
| none: the attempt with no bound evidence and the four live rows | 5 |

A grade says whether the server's own work, as the server timed it, stayed
inside each shape's deadline; it says nothing about whether the tool
succeeded (`timing-grades-are-instrument-evidence`;
[`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
Its timers miss admission queues, sleep overshoot, the response write and the
client's side, so no grade shows that a client saw the deadlines. No row shows
that its count would be the same without server pressure. The qualification's
paired attempts and the controls repeated the row counts of the cells they
repeated, and the request counts wherever an expectation was stated (Swath's
control, with none, answered 5,574 requests against its original's 5,512),
but neither separates pressure from the image, the harness revision and the
instance. In this screen a grade decided two things only: whether a timeout
was unresolved infrastructure, and whether a serial chain could be projected.
It never bought a larger box.

The gate does not grade a run with fewer than five ten-second resource
samples: every `INSUFFICIENT_EVIDENCE` row here records that reason in
`replay.timing_reasons`, whatever its per-shape meters show. One such run's
meters, from its grading extract
([`grading.json`](../../receipts/fourcast-go-screen-addendum-s7cmd-depth-20261216/grading.json)):

| attempt | shape | requests | overruns | server's mean work / deadline | resource samples |
| --- | --- | ---: | ---: | --- | ---: |
| `s7cmd.7737a126156f.s1` | `structure_probe` | 3,305 | 2,228 | 64.5 / 37 ms | 2 |
| `s7cmd.7737a126156f.s1` | `worker_page` | 3,915 | 81 | 3.3 / 85 ms | 2 |

Read on its meters alone, that structure-probe overrun share is beyond the
10 % that marks `CAPACITY_FAILED`. Replay applies one fixed deadline per
request shape, with no tail and no throttling (`latency-model-is-not-s3`).

The boxes (`per-class-cohorts`, `live-stage-boxes`), from each row's
`machine` and `replay.allocation`:

| cohort | machine | subject | server | rows |
| --- | --- | --- | --- | ---: |
| the serial chains and DataChain's `range_listing` off cells | `n4-highcpu-4` | 2 vCPU, 2 GiB ceiling | 1 vCPU, 4 GiB | 9 |
| every other replay row | `n4-highcpu-8` | 2 vCPU, 8 GiB ceiling | 4 vCPU, 4 GiB | 65 |
| the live stage | `n4-highcpu-8` | all 8 vCPU, 8 GiB ceiling | none | 4 |

Two subject vCPUs bound DataChain's child processes to two and Daft's request
permits to 16 at width 8 and 64 at width 32 (`datachain-allocation-and-products`,
`daft-allocation`; their running pages); whether either bound an outcome is not
in the rows. The server's fixture and the subject's output share one boot disk
(`shared-host-disk`); the rows record no disk metric.

## Disclosures

Each is in `manifest.json.disclosures` with its pointer.

| id | in one line | where |
| --- | --- | --- |
| `maintainer-builds-swath` | Varve maintains the study and builds Swath. | [`README.md`](../../README.md#who-is-behind-this) |
| `selection-is-a-rule-output` | The selection is a pre-registered rule's output, not a ranking. | [selection record](../../receipts/2026-12-screen-selection.md) |
| `swath-fourcast-tuned-constant` | Swath v0.6.0 caps a bounded range's structure probe at two folder levels, a constant its source attributes to the FourCast bucket; no cell compensates. | [`docs/methodology.md`](../../docs/methodology.md), "Screening addenda and ceiling — 2026-12-16" |
| `s7cmd-connect-timeout` | Every s7cmd row passed an inherited 15,000 ms connect timeout and had a descriptor limit no other subject gets. | [`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md) |
| `configurations-chosen-by-the-study` | The study chose every configuration; equivalent exploration was not done for every tool. | "Configurations and setup" |
| `nara-walk-c8-timeout-below-floor` | rclone's width-8 walk on NARA had a timeout below its least possible time. | the NARA section |
| `timing-grades-are-instrument-evidence` | A grade reads the server's own work, not the tool and not what a client saw; short runs are not graded. | above |
| `instrument-two-images` | Two server images; the build was qualified for two NARA configurations before use and ran beyond them. | above |
| `screen-controls-not-rungs` | The ten controls and revisits are descriptive and change no outcome of the screen. | "Controls and revisits" |
| `rule-2-limit` | Rule 2's projection does not bound a walk whose memory follows its largest directory. | the flat record |
| `serial-chains-projected-not-run` | Serial chains ran on FourCast only; no later-rung projection is published. | the outcome matrix |
| `roster-subjects-not-run` | disky and s4cmd have no replay row; both are live-only. | below |
| `large-fixture-latency-cross-check` | Three serial controls checked the blockchain worker-page deadline only; the first missed. | the fixture audit |
| `post-selection-diagnostic-not-a-rung` | The blockchain rows are a post-selection diagnostic. | its record |
| `unpinned-credential-version` | Signed rows (ps3, s3kor, s3p) named the credential secret's latest version, from the private requests; which version each received is not recorded. | [`docs/methodology.md`](../../docs/methodology.md#stage-1--controlled-replay-screening) |
| `live-stage-boxes` | The live rows ran with all 8 vCPUs visible, the screen's subjects with 2. | the live plan's header |
| `live-stage-gated-on-listing` | The live stage was gated on listing; its `HeadObject` verdicts are recorded. | the live plan and its access-check record |
| `live-rows-count-agreement-only` | Live rows show completion and count agreement only; key-level agreement is not established. | the live plan's header |
| `per-class-cohorts` | Two replay boxes, one per tool class; each row carries its machine. | the instrument section |
| `late-registrations-via-addenda` | obstore, Daft and DataChain entered through addenda on the same rules. | the addenda records |
| `latency-model-is-not-s3` | Fixed deadlines, no tail, no throttling. | [`docs/instrument.md`](../../docs/instrument.md) |
| `shared-host-disk` | Server fixture and subject output share one disk. | [`docs/instrument.md`](../../docs/instrument.md) |
| `fixtures-not-published` | Fixtures are published as digests and counts only. | the fixture audits beside each plan |
| `study-authored-launchers` | obstore, Daft and DataChain each run through a study-authored launcher. | the tools' running pages |
| `datachain-allocation-and-products` | DataChain's child processes follow two subject vCPUs; its two modes are different products. | [`tools/datachain/docs/running.md`](../../tools/datachain/docs/running.md) |
| `daft-allocation` | Daft's request permits follow two subject vCPUs. | [`tools/daft/docs/running.md`](../../tools/daft/docs/running.md) |
| `result-digest-conventions` | Rows and receipts digest each result by different rules. | the audit section |
| `prose-cites-private-evidence` | One statement, the credential version, rests on the private launch requests; every other non-field statement cites a committed page. | this report |
| `no-measurement-rows` | No row is a measurement. | the exporter |
| `evidence-not-bound` | One row has no bound evidence. | the FourCast table |
| `fixture-metadata-not-staged` | The SeekParquet fixtures have no bundle summary; their counts come from their verified manifests. | `fixtures.json` |
| `real-s3-rows-are-single-observations` | The four live rows are single observations, not measurements. | the exporter |

## What has not run

| what | why | where |
| --- | --- | --- |
| disky | on replay, its adaptive mode sends `HeadObject`, which the server configurations used here do not answer; the newer build has an opt-in implementation that this release does not enable or qualify. It is not in the live stage: it lists only signed, and the access check had the signing role's `HeadObject` of an existing key answered 403. | [`tools/disky/docs/running.md`](../../tools/disky/docs/running.md); [the live plan](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml) |
| s4cmd | on replay, it lists with `ListObjects` v1, which the server does not serve; it stays under the shared exclusion, which also keeps it out of the live stage | the same paragraph; [the live plan](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml) |
| later rungs for the serial chains | rule 3 runs a single chain on the first rung only | the outcome matrix |
| the NBM s7cmd revisit | it runs after the selection is frozen | [its plan](../../benchmark/plans/campaigns/nbm-replay/go-screen/noaa-nbm-grib2-pds.yaml) |
| calibration | no replay row is a measurement until a calibration receipt exists | [`docs/methodology.md`](../../docs/methodology.md), Stage 1 |

## What this release does not establish

- **It does not compare tools by time.** No row is a measurement, the
  instrument is uncalibrated, and the ceiling sets `wall_time_comparison:
  false`. CPU seconds and request counts are recorded per attempt, not ranked.
- **It does not rank tools or configurations.** The selection is a rule's
  output, and the rule's preferences are about contract fields and documented
  defaults, not performance.
- **It establishes nothing about performance on live S3.** The live rows
  record whether a configuration completed and whether its count agreed with
  the references; replay prices requests by fixed deadlines.
- **It does not establish correctness beyond cardinality.** "Rows / staged"
  is a count; no listing was verified key by key. An equal total does not
  exclude a substituted key, a duplicate offset by an omission, or a wrong
  field value. The adapters' own checks differ in strictness: Swath's
  cross-checks its run report, s7cmd's checks each row's field count and
  contract fields, and each tool's running page states its own.
- **On NARA, a matching total does not show the common population.** The keys
  every tool was asked to list in common are the fixture's keys less its four
  directory markers. Three tools' staged count is that population (rclone's
  walk, Daft, DataChain); the others' adds the markers. A total shows neither
  that each common key was listed nor which keys an omitting tool left out.
- **It does not generalise across bucket shapes.** Four fixtures, each an
  extreme shape, and shape moves together with size, with each fixture's own
  latency model, and with the server's reader: flat is Java-era parts read
  without a listing index, and blockchain ran on the newer build. On flat a
  `delimiter=/` request returns plain pages at the structure deadline, which
  is lower than the worker-page deadline there, so rclone's walk, s7cmd and
  Daft were priced less per page than the other modes
  ([`docs/instrument.md`](../../docs/instrument.md#known-skews), "Priced by
  syntax").
- **It does not establish memory bounds.** Peak RSS is one attempt's; rule 2's
  projection is a screening device with a recorded limit.
- **It says nothing about a bucket it did not list**, nor about versioned
  buckets, S3-compatible stores or other box sizes.

## What was registered before data

Rules 1 to 3, eligibility, the selection order with its draw seed, the first
spend ceiling and the FourCast plan were committed before the first
submission. The rest followed data: the addenda path, the s7cmd depth-4
configuration, the reading of "documented default width" as every stated knob
(which decided the prefix-discovery place), the raised ceiling and the later
rungs' plans after the FourCast rung; the late registrations and the eight
clarifications after the NARA rung; the selection after every rung; and the
blockchain fixture's three-control rule after its controls. The controls and
revisits were declared after the selection and before their data. The
methodology gives each time
([`docs/methodology.md`](../../docs/methodology.md), "Limits of the screen's
rules, recorded — 2026-12-17", item 3, and "Screen controls and revisits —
2026-12-17").

## Audit, and the reproduction boundary

The release is internally auditable, not independently reproducible. The
fixture bytes, the campaign ledger, the per-attempt result files and the logs
are not published (`fixtures-not-published`). Group-to-plan attribution in
`manifest.json.groups` is declared in the release spec and hashed at export.

| to check | where |
| --- | --- |
| a claim | the attempt's row in `attempts.jsonl` or `summary.csv` |
| a figure | each chart's rows are beside it as CSV; the selection is [`benchmark/publication/2026-12-functional-screen.charts.yaml`](../../benchmark/publication/2026-12-functional-screen.charts.yaml) |
| a decision | the record pages under [`receipts/`](../../receipts/) |
| the release's integrity | `uv run python -m benchmark.public_validate --release-dir results/2026-12-functional-screen`, from a clone, no private access |

Two digests name each bound `result.json` (`result-digest-conventions`). A
row's `evidence[]` digest is of the result as the exporter re-serialises it;
the receipts' `result_sha256` is of the file's stored bytes. They differ for
every bound row, and
[`publishing.md`](../../benchmark/docs/publishing.md#row-fields-added-after-the-first-release)
gives each rule.

## Publication decisions

- Published with the live stage's four rows, after its record; each is a
  single live diagnostic, not a measurement
  (`real-s3-rows-are-single-observations`).
- The two post-selection diagnostic rows, the six qualification rows, the ten
  controls and revisits and the four live rows are included: the release takes every terminal
  attempt in the campaign's ledger.
- `wall_time_comparison: false`: no rate field is exported, and
  `outcome.wall_seconds` stays in every row as a recorded property.
- Failed and evidence-less attempts stay in the rows.

## Corrections

A release directory may be regenerated or resealed while it lives on a draft
branch; it is immutable once an annotated tag or GitHub Release names it. A
correction after that is a new release whose manifest names what it
supersedes. The checksums are integrity metadata, not a signature: the
authentic boundary is the tag.
