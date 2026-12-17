# A functional screen of S3 listing tools on the Go replay server

Release `2026-12-functional-screen` · data as of 2026-12-17 · 64 settled attempts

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
change — 2026-12-16" and the dated changes after it). Each row records whether
a configuration completed against a fixture, the row count it returned
against the fixture's staged count, the requests the server answered, the
subject's peak memory and CPU seconds, and the grade the instrument gave its
own delivery of the latency treatment.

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

Every row is `purpose: diagnostic` on an `UNCALIBRATED` instrument. Each row
carries `outcome.wall_seconds`; it is a recorded property of that attempt and
supports no comparison, so this report does not use it.

How to read the tables:

- Rule 1 classes are the screen's: `passed`, `the tool's result` (a bound
  attempt that failed a check), `unresolved` (no conclusive attempt), and
  `completed` for the post-selection diagnostic, whose own paragraph governs it.
- "Rows / staged" is cardinality against the staged count, not key-by-key
  verification.
- "× minimum" divides the requests the server answered by the fixture's
  minimum page count, one page per 1,000 keys of its row total. A count follows
  each tool's listing mechanism; it is not a cost and not a speed.
- CPU seconds are the subject's own, on its own box; they are not compared.
- Tables are ordered by tool, then configuration, then fixture.

## Who is behind this

Varve maintains this study and builds Swath, one of the tools in it
([`README.md`](../../README.md#who-is-behind-this)). Swath ran under the same
rules as every other tool, and it was not selected: the selection below records
the step at which each of its configurations left.

## The funnel

Three selection rungs, a selection, and one post-selection diagnostic:

| stage | fixture | staged rows | record |
| --- | --- | ---: | --- |
| rung 1 | `noaa-nws-fourcastnetgfs-pds/seekparquet-eb0e7f5af5a2` (FourCast) | 4,081,170 | [receipt](../../receipts/fourcast-go-screen-20261216/README.md); [addenda](../../receipts/fourcast-go-screen-addendum-daft-20261216/RUNG.md) |
| rung 2 | `nara-1950-census/seekparquet-6ce6d7d12442` (NARA) | 13,540,310 | [record](../../receipts/nara-go-screen-20261216/RUNG.md); [addenda](../../receipts/nara-go-screen-addendum-daft-20261216/RUNG.md) |
| rung 3 | `real-changesets/current-2908fdf` (flat) | 13,868,442 | [record](../../receipts/real-changesets-go-screen-20261216/RUNG.md); [addenda](../../receipts/real-changesets-go-screen-addendum-daft-20261216/RUNG.md) |
| selection | — | — | [selection record](../../receipts/2026-12-screen-selection.md) |
| post-selection diagnostic | `aws-public-blockchain/seekparquet-c4a42eb4e7fb` (blockchain) | 143,008,674 | [record](../../receipts/aws-public-blockchain-post-selection-diagnostic-20261217/RECORD.md) |

The staged counts are `fixtures.json`'s `object_count`: from each verified
SeekParquet manifest, and for flat from its staged bundle summary. On NARA,
rclone's walk, Daft and DataChain omit the fixture's zero-byte directory
markers by design, so their staged count is lower; the NARA records give it,
and the NARA table shows it. Each configuration entered a later rung only by passing rule 1 on
every rung it entered; a tool registered after a rung was written entered it
through an addendum on the same fixture, box and rules.

## Outcome matrix

| configuration | FourCast | NARA | flat | blockchain |
| --- | --- | --- | --- | --- |
| aws-cli s3api-v2-text (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run |
| daft glob-jsonl c8 | passed | passed | passed | not run |
| daft glob-jsonl c32 | passed | passed | passed | not run |
| datachain list-storage-tsv, range_listing off | passed | not run: diagnostic of the knob | not run: diagnostic of the knob | not run |
| datachain list-storage-tsv, range_listing on | passed | passed | passed | not run |
| datachain read-storage-snapshot, range_listing off | passed | not run: diagnostic of the knob | not run: diagnostic of the knob | not run |
| datachain read-storage-snapshot, range_listing on | passed | passed | passed | not run |
| minio-mc recursive-json (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run |
| obstore stream-jsonl (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run |
| ps3 list, prefix-count 500 | passed | passed | passed | not run |
| ps3 list, prefix-count 5000 | unresolved | not run: did not pass | not run | not run |
| rclone recursive-fastlist (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run |
| rclone recursive-walk c8 | passed | the tool's result | not run: did not pass | not run |
| rclone recursive-walk c64 | passed | passed | the tool's result | not run |
| s3-fast-list list (serial) | passed | not run: rules 2 and 3 | not run | not run |
| s3-fast-list list-hinted-fixture c16 (assisted) | passed | not run: assisted | not run: assisted | not run |
| s3-fast-list list-hinted-fixture c100 (assisted) | passed | not run: assisted | not run: assisted | not run |
| s3kor list (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run |
| s3p ls-raw c16 | passed | passed | passed | not run |
| s3p ls-raw c100 | passed | passed | passed | completed |
| s5cmd fanout-fixture-with-dirs c64 (assisted) | passed | not run: assisted | not run: assisted | not run |
| s5cmd fanout-fixture-with-dirs c256 (assisted) | passed | not run: assisted | not run: assisted | not run |
| s5cmd recursive-with-dirs (serial) | passed | not run: serial (rule 3) | not run: serial (rule 3) | not run |
| s7cmd recursive-tsv-nosort c16, depth 2 | passed | passed | passed | not run |
| s7cmd recursive-tsv-nosort c64, depth 2 | passed | passed | passed | completed |
| s7cmd recursive-tsv-nosort c64, depth 4 | passed | passed | passed | not run |
| swath list-tsv c16 | passed | passed | passed | not run |
| swath list-tsv c64 | passed | passed | passed | not run |

| status | cells |
| --- | ---: |
| passed | 52 |
| completed (post-selection) | 2 |
| the tool's result | 2 |
| unresolved | 1 |
| not run | 55 |

Each cell is checked against the rows below and the rung records. "Serial
(rule 3)": rule 3 runs a single continuation chain on the first rung only, and
it applied to seven modes, the first rung's six and obstore's. Of these, only
obstore's later-rung projections are published, as labelled prose in the
[FourCast addenda record](../../receipts/fourcast-go-screen-addendum-daft-20261216/RUNG.md),
never as rows. s3-fast-list's `list` was also not carried further (study
decision) under rule 2, which projected it above its memory ceiling (the NARA
plan's header). "Assisted" modes, whose shards or cut points the harness
supplied, fill no selection place and were not carried further. The DataChain
`range_listing off` rows were declared a first-rung diagnostic of that knob
(its FourCast addendum's header).

## The rows, by fixture

Setup that travels with every row below:

| rows | disclosure | where |
| --- | --- | --- |
| swath | Swath v0.6.0 caps a bounded range's structure probe at two folder levels, a constant its source attributes to the FourCast bucket; no cell compensates. | [`docs/methodology.md`](../../docs/methodology.md), "Screening addenda and ceiling — 2026-12-16" |
| s7cmd | Every row passed an inherited 15,000 ms connect timeout, whose reason no committed record states. | [`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md) |
| obstore, daft, datachain | Each is a library run through a study-authored launcher inside the timed boundary: each result is the tool plus that launcher. | [obstore](../../tools/obstore/docs/running.md#the-launcher), [Daft](../../tools/daft/docs/running.md#the-launcher), [DataChain](../../tools/datachain/docs/running.md#why-a-launcher) |
| datachain | Its child processes follow the subject's vCPUs; every DataChain row had two, so at most two child processes. Its tsv mode streams text and its snapshot mode writes a SQLite catalog: different products, never pooled. | [`tools/datachain/docs/running.md`](../../tools/datachain/docs/running.md); the DataChain FourCast addendum's header |
| s5cmd fanout, s3-fast-list hinted | Assisted: the harness supplied the shards or cut points. | the FourCast plan's header |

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
| ps3 | list prefix-count 5000 | `ps3.0b5e4e28d5ae.s2` | unresolved | — / 4,081,170 | 502,486 / 0 / 0 | 502,469, ×123.09 | 227,544 | 420.6 / 36.3 | PRESSURE_DEGRADED |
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
infrastructure, so the cell is unresolved (the NARA plan's header).

### NARA (minimum 13,541 pages)

| tool | configuration | attempt | rule 1 | rows / staged | requests: page / delimiter / pivot | answered, × minimum | peak RSS (KiB) | CPU s, user / system | grade |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- |
| daft | glob-jsonl c8 | `daft.0f81b7ab0de8.s1` | passed | 13,540,306 / 13,540,306 | 13,456 / 596 / 0 | 14,052, ×1.04 | 2,215,932 | 148.0 / 10.3 | TIMING_VALID |
| daft | glob-jsonl c32 | `daft.0027edd13866.s1` | passed | 13,540,306 / 13,540,306 | 13,456 / 596 / 0 | 14,052, ×1.04 | 2,240,948 | 142.9 / 10.3 | PRESSURE_DEGRADED |
| datachain | list-storage-tsv range_listing on | `datachain.6ea4a3a203a0.s1` | passed | 13,540,306 / 13,540,306 | 15,696 / 1 / 2 | 15,699, ×1.16 | 145,396 | 250.9 / 7.1 | TIMING_VALID |
| datachain | read-storage-snapshot range_listing on | `datachain.bb91f1c3ef51.s1` | passed | 13,540,306 / 13,540,306 | 15,926 / 1 / 2 | 15,929, ×1.18 | 278,084 | 335.3 / 9.1 | TIMING_VALID |
| ps3 | list prefix-count 500 | `ps3.34539fc09381.s1` | passed | 13,540,310 / 13,540,310 | 96,369 / 0 / 0 | 96,370, ×7.12 | 1,837,588 | 475.4 / 21.7 | TIMING_VALID |
| rclone | recursive-walk c8 | `rclone.4c5873f81674.s1` | the tool's result | — / 13,540,306 | 0 / 279,271 / 0 | 279,263, ×20.62 | 169,552 | 228.4 / 24.7 | TIMING_VALID |
| rclone | recursive-walk c64 | `rclone.be6a4c234f71.s1` | passed | 13,540,306 / 13,540,306 | 0 / 482,313 / 0 | 482,313, ×35.62 | 187,392 | 406.0 / 37.3 | TIMING_VALID |
| s3p | ls-raw c16 | `s3p.8f4c619f29ab.s1` | passed | 13,540,310 / 13,540,310 | 26,216 / 0 / 0 | 26,216, ×1.94 | 201,520 | 402.2 / 20.4 | TIMING_VALID |
| s3p | ls-raw c100 | `s3p.f65153832eb5.s1` | passed | 13,540,310 / 13,540,310 | 26,216 / 0 / 0 | 26,216, ×1.94 | 249,988 | 429.2 / 22.8 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c16 depth 2 | `s7cmd.cc80ceb60bce.s1` | passed | 13,540,310 / 13,540,310 | 252,100 / 475 / 0 | 252,575, ×18.65 | 218,792 | 145.2 / 13.6 | TIMING_VALID |
| s7cmd | recursive-tsv-nosort c64 depth 2 | `s7cmd.13d9eeb44e9a.s1` | passed | 13,540,310 / 13,540,310 | 252,100 / 475 / 0 | 252,575, ×18.65 | 264,656 | 134.8 / 11.6 | CAPACITY_FAILED |
| s7cmd | recursive-tsv-nosort c64 depth 4 | `s7cmd.89d899bd1301.s1` | passed | 13,540,310 / 13,540,310 | 0 / 482,313 / 0 | 482,313, ×35.62 | 340,580 | 195.7 / 22.0 | PRESSURE_DEGRADED |
| swath | list-tsv c16 | `swath.f73a59bbbafe.s1` | passed | 13,540,310 / 13,540,310 | 13,801 / 18 / 23 | 13,842, ×1.02 | 1,117,372 | 36.4 / 4.3 | TIMING_VALID |
| swath | list-tsv c64 | `swath.8e11eb1e0c13.s1` | passed | 13,540,310 / 13,540,310 | 14,327 / 64 / 13 | 14,404, ×1.06 | 1,445,376 | 40.2 / 4.5 | INSUFFICIENT_EVIDENCE |

rclone's walk at width 8 reached its timeout on a `TIMING_VALID` attempt, so
rule 1 counts it as the tool's result. The instrument's own qualification
attempts on this fixture are in the instrument section.

### Flat (minimum 13,869 pages)

| tool | configuration | attempt | rule 1 | rows / staged | requests: page / delimiter / pivot | answered, × minimum | peak RSS (KiB) | CPU s, user / system | grade |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- | --- |
| daft | glob-jsonl c8 | `daft.f92a0a6ac942.s1` | passed | 13,868,442 / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 2,907,884 | 123.4 / 9.4 | TIMING_VALID |
| daft | glob-jsonl c32 | `daft.6d8ed0a5ba35.s1` | passed | 13,868,442 / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 2,924,124 | 124.4 / 9.4 | TIMING_VALID |
| datachain | list-storage-tsv range_listing on | `datachain.d2bece0e8879.s1` | passed | 13,868,442 / 13,868,442 | 14,426 / 1 / 2 | 14,429, ×1.04 | 122,392 | 191.7 / 4.4 | TIMING_VALID |
| datachain | read-storage-snapshot range_listing on | `datachain.176b440bae8c.s1` | passed | 13,868,442 / 13,868,442 | 14,416 / 1 / 2 | 14,419, ×1.04 | 269,768 | 303.4 / 5.9 | TIMING_VALID |
| ps3 | list prefix-count 500 | `ps3.9f9017fe3119.s1` | passed | 13,868,442 / 13,868,442 | 50,619 / 0 / 0 | 50,620, ×3.65 | 2,937,384 | 454.5 / 16.2 | TIMING_VALID |
| rclone | recursive-walk c64 | `rclone.e730bce12faf.s1` | the tool's result | — / 13,868,442 | 0 / 13,869 / 0 | 13,869, ×1.00 | 8,375,600 | 207.8 / 20.4 | TIMING_VALID |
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

Two observations about the passing ps3 attempts, whose relation this report
leaves open. In the rows, each one's request total is one above its page-shape
count. Separately, each receipt's grading extract records one 4xx answer for
each of them (the FourCast, NARA and flat receipts' `grading.json`). In the
attempts that timed out, the per-shape count exceeds the total:

| attempt | total answered | per-shape sum |
| --- | ---: | ---: |
| `ps3.0b5e4e28d5ae.s2` | 502,469 | 502,486 |
| `rclone.4c5873f81674.s1` | 279,263 | 279,271 |

The rows record both counters as the server reported them. This report does
not explain the difference.

### The figures

Both figures list the same 58 attempts in the tables' order, with a literal
label per attempt (tool, distinguishing settings, fixture). A bar's colour
encodes its fixture's bucket, named in a legend under the title, and nothing
else. The attempt with no bound evidence is drawn with no bar. Each caption
carries the setup disclosures above.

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
memory and no OOM kill, an observation the plan did not anticipate. The
fixture's latency deadlines were cross-checked by three counted serial controls
against the live bucket, compared by the median of their p50s, which was
within the tolerance (`large-fixture-latency-cross-check`;
[the fixture audit](../../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/README.md#deadlines)).

## The instrument in this release

Two Go `swath-replay` images served these rows (`instrument-two-images`;
[`docs/instrument.md`](../../docs/instrument.md#a-go-server-built-from-swath-main)).

| image | rows |
| --- | --- |
| `sha256:47009ce38b4e…`, Swath v0.6.0's release | the three rungs, their addenda and the qualification's old arm |
| `sha256:0ab7ef2227fe…`, a build from Swath `main` at `8506a81af0be` | the qualification's two new arms and the post-selection diagnostic |

The build was qualified against the release before any row relied on it
([the qualification record](../../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md)).
Both new arms qualified, and the pre-registered precedence selected `new-a`:
the release's allocation, with the build's own options at their defaults and
`HeadObject` off. The old arm's s7cmd attempt is `CAPACITY_FAILED`; the rule
required the grade of the build's side only. The qualification covers two
configurations on the NARA fixture, at one box size, one attempt per side:

| arm | tool | attempt | image | rows | answered | grade |
| --- | --- | --- | --- | ---: | ---: | --- |
| qual-new-a | s3p | `s3p.d83137f25469.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 26,216 | TIMING_VALID |
| qual-new-a | s7cmd | `s7cmd.24e2e5261d92.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 252,575 | TIMING_VALID |
| qual-new-b | s3p | `s3p.0d74940a3dbf.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 26,216 | TIMING_VALID |
| qual-new-b | s7cmd | `s7cmd.db0e3fd007c9.s1` | `sha256:0ab7ef2227fe…` | 13,540,310 | 252,575 | TIMING_VALID |
| qual-old | s3p | `s3p.099244649241.s1` | `sha256:47009ce38b4e…` | 13,540,310 | 26,216 | TIMING_VALID |
| qual-old | s7cmd | `s7cmd.d7b231ca3105.s1` | `sha256:47009ce38b4e…` | 13,540,310 | 252,575 | CAPACITY_FAILED |

Grades across all 64 rows (`manifest.json`):

| grade | rows |
| --- | ---: |
| `TIMING_VALID` | 45 |
| `PRESSURE_DEGRADED` | 7 |
| `INSUFFICIENT_EVIDENCE` | 7 |
| `CAPACITY_FAILED` | 4 |
| none (no evidence) | 1 |

A grade says how the server delivered its latency treatment, not whether the
tool succeeded (`timing-grades-are-instrument-evidence`;
[`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
In this screen a grade decided two things only: whether a timeout was
unresolved infrastructure, and whether a serial chain could be projected. It
never bought a larger box. Every `INSUFFICIENT_EVIDENCE` row here records the
same reason in `replay.timing_reasons`: fewer than five resource samples. Replay applies one fixed deadline per
request shape, with no tail and no throttling (`latency-model-is-not-s3`), and
the server's fixture and the subject's output share one disk
(`shared-host-disk`).

## Disclosures

Each is in `manifest.json.disclosures` with its pointer.

| id | in one line | where |
| --- | --- | --- |
| `maintainer-builds-swath` | Varve maintains the study and builds Swath. | [`README.md`](../../README.md#who-is-behind-this) |
| `selection-is-a-rule-output` | The selection is a pre-registered rule's output, not a ranking. | [selection record](../../receipts/2026-12-screen-selection.md) |
| `swath-fourcast-tuned-constant` | Swath v0.6.0 caps a bounded range's structure probe at two folder levels, a constant its source attributes to the FourCast bucket; no cell compensates. | [`docs/methodology.md`](../../docs/methodology.md), "Screening addenda and ceiling — 2026-12-16" |
| `s7cmd-connect-timeout` | Every s7cmd row passed an inherited 15,000 ms connect timeout. | [`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md) |
| `timing-grades-are-instrument-evidence` | A grade other than `TIMING_VALID` describes the instrument, not the tool. | above |
| `instrument-two-images` | Two server images; the build was qualified before use. | above |
| `rule-2-limit` | Rule 2's projection does not bound a walk whose memory follows its largest directory. | the flat record |
| `serial-chains-projected-not-run` | Serial chains ran on FourCast only. | the outcome matrix |
| `roster-subjects-not-run` | disky and s4cmd have no replay row; both are live-only. | below |
| `large-fixture-latency-cross-check` | Three serial controls checked the blockchain deadlines. | the fixture audit |
| `post-selection-diagnostic-not-a-rung` | The blockchain rows are a post-selection diagnostic. | its record |
| `unpinned-credential-version` | Signed rows (ps3, s3kor, s3p) named the credential secret's latest version, from the private requests; the replay server validates no signature, so no result depends on it. | [`docs/methodology.md`](../../docs/methodology.md#stage-1--controlled-replay-screening) |
| `live-stage-not-run` | The live-S3 stage has not run. | below |
| `per-class-cohorts` | Serial chains ran on `n4-highcpu-4` with a 2 GiB ceiling, the others on `n4-highcpu-8` with 8 GiB; each row carries its machine. | the rung plans' headers |
| `late-registrations-via-addenda` | obstore, Daft and DataChain entered through addenda on the same rules. | the addenda records |
| `latency-model-is-not-s3` | Fixed deadlines, no tail, no throttling. | [`docs/instrument.md`](../../docs/instrument.md) |
| `shared-host-disk` | Server fixture and subject output share one disk. | [`docs/instrument.md`](../../docs/instrument.md) |
| `fixtures-not-published` | Fixtures are published as digests and counts only. | the fixture audits beside each plan |
| `study-authored-launchers` | obstore, Daft and DataChain each run through a study-authored launcher. | the tools' running pages |
| `datachain-allocation-and-products` | DataChain's child processes follow two subject vCPUs; its two modes are different products. | [`tools/datachain/docs/running.md`](../../tools/datachain/docs/running.md) |
| `prose-cites-private-evidence` | One statement, the credential version, rests on the private launch requests; every other non-field statement cites a committed page. | this report |
| `no-measurement-rows` | No row is a measurement. | the exporter |
| `evidence-not-bound` | One row has no bound evidence. | the FourCast table |
| `fixture-metadata-not-staged` | The SeekParquet fixtures have no bundle summary; their counts come from their verified manifests. | `fixtures.json` |

## What has not run

| what | why | where |
| --- | --- | --- |
| the live-S3 stage | planned, not yet dispatched | [the live plan](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml) |
| disky on replay | its adaptive mode sends `HeadObject`, which the server configurations used here do not answer; the newer build has an opt-in implementation that this release does not enable or qualify. Its live cells wait for an observable request ceiling. | [`tools/disky/docs/running.md`](../../tools/disky/docs/running.md); "Live-only subjects — 2026-12-16" |
| s4cmd on replay | it lists with `ListObjects` v1, which the server does not serve; it stays under the shared exclusion | the same paragraph |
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
- **It does not establish anything about live S3.** Replay prices requests by
  fixed deadlines, and no live row exists.
- **It does not establish correctness.** "Rows / staged" is cardinality; no
  listing was verified key by key.
- **It does not establish memory bounds.** Peak RSS is one attempt's; rule 2's
  projection is a screening device with a recorded limit.
- **It says nothing about a bucket it did not list**, nor about versioned
  buckets, S3-compatible stores or other box sizes.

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

## Publication decisions

- Published before the live-S3 stage, which has not run.
- The two post-selection diagnostic rows and the six qualification rows are
  included: the release takes every terminal attempt in the campaign's ledger.
- `wall_time_comparison: false`: no rate field is exported, and
  `outcome.wall_seconds` stays in every row as a recorded property.
- Failed and evidence-less attempts stay in the rows.

## Corrections

A release directory may be regenerated or resealed while it lives on a draft
branch; it is immutable once an annotated tag or GitHub Release names it. A
correction after that is a new release whose manifest names what it
supersedes. The checksums are integrity metadata, not a signature: the
authentic boundary is the tag.
