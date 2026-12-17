# What we found

We install S3 listing tools, study how they work, and run them against staged
copies of real buckets. Each release publishes an allowlisted row for every
releasable settled attempt, including failures and cancellations. The original
ledger, logs, listing products and fixture bytes stay private. This page is
the short version; every claim on it names its run in a table, and the public
rows are one click below.

Two releases, each a diagnostic release whose `manifest.json.claim_ceiling`
bounds what may be read from it:

- **`2026-12-functional-screen`, the current release**: a functional screen
  of thirteen listing tools on the Go replay server, with ten controls and a
  four-cell live-S3 stage.
- **`2026-09-scale-diagnostics`**, not superseded: the record of the Java-era
  scale diagnostics, ten tools on replay fixtures from 4 million to 143
  million objects and single live-S3 runs of Swath's Java implementation.

Varve maintains this repository and builds Swath, one of the tools in it;
every page says so. Swath ran in the 2026-12 screen under the same rules as
every other tool, and it was not selected.

## The 2026-12 functional screen

### What was run

Thirteen tools, 28 configurations, against three staged replay fixtures in
turn (FourCast, 4,081,170 objects; NARA, 13,540,310; a flat namespace,
13,868,442). A configuration went on to the next fixture only if it passed
the previous one, and the serial and assisted modes stayed on the first.
Two configurations were then selected, one per listing category, and ran
once more on a fixture of 143,008,674 objects. Ten controls and revisits
repeated FourCast and NARA cells once on a newer replay build. Finally the
two selected configurations ran once each against the live FourCast bucket,
between two aws-cli reference listings. Each cell ran once, on Spot, apart
from one replacement the rules allow.

What was fixed before the data, and what was not
([methodology](docs/methodology.md), "Limits of the screen's rules,
recorded — 2026-12-17"): the screen's rules, eligibility, the selection order
and the draw's seed were committed before the first FourCast attempt. The
reading that "documented default width" means every stated setting at its
default was adopted after the FourCast attempts, before NARA and flat ran,
and it decided the prefix-discovery place.

### What may be read from it

- **Each cell's outcome class.** Over the four fixtures, 52 cells passed, 2
  completed (the post-selection cells on the 143-million fixture), 2 were the
  tool's own result (rclone's walk at width 8 on NARA, whose timeout was
  below the walk's least possible time, and at width 64 on the flat fixture),
  1 is unresolved (ps3 at prefix count 5000 on FourCast), and 55 were not
  run, each for a stated reason.
- **Counts.** Each row's count against its expected count: the fixture's
  staged count, less any exclusion its mode registered. On NARA, rclone's
  walk, Daft and DataChain omit the fixture's four zero-byte directory
  markers by design, so their expected count is 13,540,306 against the
  staged 13,540,310; five passing NARA cells and two NARA controls matched
  that lower count. Either way this is count agreement, not key-by-key
  verification.
- **The selection and how it was drawn.** In prefix discovery the rule's
  preferences (all five contract fields, then every stated setting at its
  documented default) left one configuration: s7cmd at width 64, depth 2. In
  range splitting they left two, s3p at width 100 and Swath at width 64, and
  a seeded draw over their case ids chose s3p. Both selected configurations
  completed on the 143-million fixture with the staged count.
- **Swath.** Both Swath configurations, widths 16 and 64, passed all three
  rungs. Width 16 left the selection at the documented-default step (its
  width is not the default); width 64 lost the seeded draw. Swath v0.6.0's
  range engine caps a bounded range's structure probe at two folder levels,
  a fixed constant its source attributes to the FourCast bucket; no cell
  compensates for it.
- **The live stage's completion and count agreement.** All four live
  attempts completed, and both selected configurations returned 4,081,170
  rows, the count both references returned.
- **The controls.** All ten completed with their mode's expected count; they
  change no outcome above.

### What may not

- **No ranking and no "better".** The selection is a rule's output about
  contract fields and defaults, not performance.
- **No rate and no elapsed-time comparison.** No row is a measurement, the
  instrument is uncalibrated, and the ceiling forbids comparing wall times
  (`wall_time_comparison: false`).
- **Nothing about performance on live S3.** Each live row is a single
  observation (`live_s3_performance: false`); the subject saw 8 vCPUs there
  against 2 in the screen, and one subject signed.
- **Key-level agreement is not established.** The live listings were compared
  by count only; their products are retained, and no step compared them key
  by key.

The live rows carry these disclosures wherever they appear. Every s7cmd row,
live included, passed a 15,000 ms connect timeout, inherited study setup
whose reason no committed record states. The stage was gated on listing: its
access check ([record](receipts/noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/README.md)) passed unsigned and signed listing,
and answered the signing role's `HeadObject` of an existing key 403 and of an
absent key 404, and the unsigned ones 200 and 404; no cell sends
`HeadObject`. The check and the signed s3p cell named the credential's latest
version, not a numbered one, and which version each received is not recorded.

| claim | attempt | source |
| --- | --- | --- |
| s7cmd c64 depth 2 passed on FourCast | `s7cmd.f47bf138c161.s1` | row |
| the draw's inputs, s3p c100 and Swath c64 on FourCast | `s3p.eb6e7222bc60.s1`, `swath.2acf57b2d50a.s1` | rows; the draw in the [selection record](receipts/2026-12-screen-selection.md) |
| Swath c16 passed FourCast, NARA and flat | `swath.f7bfce5dfec9.s1`, `swath.f73a59bbbafe.s1`, `swath.e930e4ed97f4.s1` | rows |
| Swath c64 passed FourCast, NARA and flat | `swath.2acf57b2d50a.s1`, `swath.8e11eb1e0c13.s1`, `swath.089535cb4e74.s1` | rows |
| ps3 prefix count 5000 unresolved: no bound evidence, then a timeout | `ps3.0b5e4e28d5ae.s1`, `ps3.0b5e4e28d5ae.s2` | row |
| both selected configurations, 143,008,674 of 143,008,674 | `s3p.38cc6330df3c.s1`, `s7cmd.66ceb4eaabe2.s1` | row |
| live: references, 4,081,170 rows each | `aws-cli.c1e164fa98c1.s1`, `aws-cli.c1e164fa98c1.s2` | row |
| live: s7cmd and s3p, 4,081,170 rows each | `s7cmd.d5f1ebeb2873.s1`, `s3p.62877bf517c9.s1` | row; the bracket in the [stage record](receipts/noaa-nws-fourcastnetgfs-pds-live-20261217/RECORD.md) |

**[The full report](results/2026-12-functional-screen/REPORT.md)** has every
cell, the instrument's grades, the controls, the live stage and every
disclosure. The rows are in
[`results/2026-12-functional-screen/`](results/2026-12-functional-screen/).
The per-tool pages under [`tools/`](tools/README.md) still describe each
tool's 2026-09 standing; for 2026-12, a tool's outcome is its row in the
report's
[outcome matrix](results/2026-12-functional-screen/REPORT.md#outcome-matrix).

## The 2026-09 release: Java-era scale diagnostics

Every Swath figure in this section is the **Java implementation** of Swath
(0.3.2 and earlier builds), the only one that ran in that release. Swath has
since been rewritten in Go; nothing in this section describes the Go
implementation. The Java capsule is kept at
[`tools/swath-java/`](tools/swath-java/README.md) as the record behind these rows.

### A billion objects in four minutes, ten billion in twenty

On 2026-09-03 we pointed Swath 0.3.2 at five large public buckets, one run
each, from one 64-vCPU VM in GCP `us-east1`, writing compressed TSV to the
VM's disk. It returned 1.07 billion rows from `sentinel-cogs` in 3 minutes 44
seconds and 10.29 billion rows from `elevation-tiles-prod` in 18 minutes 45
seconds. Those times are the whole process, from start to exit, with the
output on disk. Nothing here is a comparison: no other tool ran on live S3,
and no reference count exists for a public bucket that keeps changing, so
each count is what the run returned.

| bucket | rows returned | process wall | time per billion rows | peak RSS | attempt |
| --- | ---: | ---: | ---: | ---: | --- |
| `elevation-tiles-prod` | 10,293,380,300 | 18 m 45 s | 1 m 49 s | 11.9 GB | `swath.52ab9213be7b.s1` |
| `usgs-lidar-public` | 1,950,065,411 | 6 m 42 s | 3 m 26 s | 12.3 GB | `swath.2e269c9f9dd4.s1` |
| `its-live-data` | 1,917,546,508 | 6 m 13 s | 3 m 14 s | 13.0 GB | `swath.693fc5f2ffbf.s1` |
| `sentinel-cogs` | 1,068,996,570 | 3 m 44 s | 3 m 29 s | 13.3 GB | `swath.9dcd956bbc5c.s1` |
| `janelia-cosem-datasets` | 959,831,933 | 2 m 58 s | 3 m 06 s | 9.6 GB | `swath.29b5a8610a12.s1` |

All five: Swath 0.3.2, one `n4-highcpu-64`, 2,048 requests in flight
allowed, 32 writer lanes, TSV + zstd, one run each. Memory stays around 10 to
13 GB whatever the bucket size because Swath streams its output.

What to read into it, and what not to:

- **The flat bucket differs in shape.** `elevation-tiles-prod` has ten
  billion keys in one flat namespace, so every request returns a full page
  and there is no directory structure to probe. Its single run came in under
  two minutes per billion, and the hierarchical buckets' single runs at three
  to three and a half; one run per bucket says nothing about another bucket.
- **Why 0.3.2 is faster than the day before.** The same five buckets on
  Swath 0.3.1, same machine, took 1.35 to 4.4 times longer (the ten-billion
  run: 1 hour 22 minutes). Swath 0.3.2 fixes a wakeup storm in the pipeline
  channel that hands pages from the fetch workers to the writer, which had
  kept most workers idle behind the sink; the fix is upstream #206 and #209,
  and the report shows the before-and-after pairs.
- **Single runs.** Every row is one run on one day. Where we repeated a shape
  we show the spread: the 32-vCPU, 16-writer `sentinel-cogs` run that
  headlined the previous version of this page (1.07 billion in 5 m 41 s on
  0.3.1) was repeated three times on 0.3.2 the same day and came in between
  4 m 53 s and 5 m 56 s, around the old figure. At that smaller shape the
  fix is inside run-to-run variance; the gains above are at 64 vCPU.
- **One tool, one region, public internet.** All runs read a `us-west-2` or
  `us-east-1` bucket from GCP `us-east1`, unsigned. Several of the 0.3.2 runs
  on different buckets ran at the same time from the same project; the
  report discloses which.

Every live run, including the earlier 0.3.0 and 0.3.1 ones, is in the
[report](results/2026-09-scale-diagnostics/REPORT.md#swath-on-live-s3).

### What we did

Ten tools were pinned by image digest and driven through versions of one
harness against **replay fixtures**: staged copies of real buckets' key
listings, served back by a local server that imitates S3's `ListObjectsV2`
with a fixed per-request latency taken from the real bucket. Fixtures rose
from 4.08 million objects to 143 million. A separate, smaller set of runs went
against live S3.

The release combines several diagnostic campaigns run over one week while the
harness, the replay server and Swath were evolving. Every attempt pins its
exact tool, image, fixture and replay identities; rows from different
campaigns are not comparable merely because they share a release.

The question was not "which tool is fastest". This release cannot answer that.
It asks: **what could each listing approach complete in the campaigns we ran,
what happened at the largest fixture we attempted, and why did we or did we
not carry it further?**

A few terms: a *rung* is one fixture size; an *arm* is one tool in one
configuration on one rung; *c64* means 64 requests in flight; *fan-out* is a
tool splitting the listing across prefixes; *cut-points* are keyspace
boundaries handed to a tool that cannot find its own; *RSS* is resident
memory.

### What we found

Eleven tools were researched, counting Swath's Java implementation. Ten have attempts in this release; s4cmd lists
through the legacy v1 API, which the replay server does not serve, and needs
credentials on live S3. Ten tools completed the 4.08-million-object rung. Four
were taken to 143 million. Where a tool was not taken further, that was a
study decision with a stated reason, not a measured limit of the tool.

The tools split into four strategies, and the strategy predicts the wall
better than the tool does: **serial** pagination follows one continuation
chain; **prefix discovery** fans out across `/`-separated directories;
**speculative range splitting** invents keyspace boundaries and lists the
ranges in parallel; **supplied partitions** list ranges someone else
provides. Swath is range splitting that keeps re-splitting while it runs.

| tool | strategy | largest fixture attempted | what happened there | why no larger fixture was scheduled |
| --- | --- | ---: | --- | --- |
| aws-cli, minio-mc, s3kor | serial | 4.08M | Completed; count matched (three of s3kor's nine rows returned one row more) | One page at a time; the tool has no listing-parallelism control |
| ps3 | speculative range splitting (character expansion) | 4.08M | Completed at c256; the wide arm hit the 30-minute cap | About 115 replay requests per page of the fixture |
| s5cmd | supplied partitions (serial on its own) | 66.4M | Completed; count matched | No listing fan-out of its own; it ran on shard lists the harness supplied |
| s3-fast-list | supplied partitions (serial on its own) | 66.4M | One of three attempts completed, at 10.8 GiB resident; one was killed at an 8 GiB limit; one failed at 16 GiB with exit 0 | Memory; study decision |
| s7cmd | prefix discovery | 143M | Timed out at the 2-hour cap with no count | Paginates each directory serially; that one dominant directory was still draining is a runner-log diagnosis |
| s3p | speculative range splitting (bisection) | 143M | Completed, in its key-only mode; count matched | Largest fixture in the release |
| rclone | prefix discovery (walk) | 143M | Completed; nine rows short of the fixture count | Largest fixture in the release |
| Swath | adaptive range splitting | 143M | Completed; count matched | Largest fixture in the release |

Two more findings:

- **Counts are checked where a staged count exists.** For the 66.4M, 143M and
  flat fixtures the release carries the staged bundle's object count and says
  whether each run matched it. For the 4.08M, 13.5M and 56.3M fixtures no
  bundle summary was staged, so the release records what each run returned and
  never infers the fixture's count from a tool's output; where this page says
  "count matched" for those, the reference is the capture's own count from the
  study's working notes, not a release field. Either way it is count
  agreement, not key-by-key verification, and nothing is sampled.
- **A flat namespace separates the designs.** With no directories to fan out
  across, rclone's per-directory walk filled an 8 GiB memory cap and was
  killed; s7cmd's prefix discovery collapsed to one serial drain; Swath's
  range splitting completed the cell in one run whose delivered-timing grade
  is `INSUFFICIENT_EVIDENCE`, so its wall clock is a functional result, not a
  timing.

The figures live in the report beside the rows they draw, each captioned
with what it is and is not. None of them is a ranking.

### Swath on live S3

Thirty single runs of three Swath builds against seven public buckets, from
13.9 million rows to 10.3 billion, on 16-, 32- and 64-vCPU VMs; the 0.3.2 rows
of 2026-09-03 repeat the earlier shapes on the released fix for upstream #206. No other tool ran on live S3 in
this release, so nothing here compares tools. The wall clocks are whole
process, start to exit, including writing the output; the listing phase
inside each run is shorter; for the 2026-09-02 and 2026-09-03 rows it is in
the public row (`listing_seconds`, read from the retained run report), and
for the earlier rows it is a private figure the report labels as such. Two runs of
`sentinel-cogs` returned different counts because the bucket changed
between them; neither was checked against a manifest, because none exists for a
live bucket. The full ladder is
[in the report](results/2026-09-scale-diagnostics/REPORT.md#swath-on-live-s3).

### What this does not mean

- **Not a ranking, not a benchmark.** No run here is measurement-grade. The
  release's `manifest.json` says so in machine-readable form
  (`calibrated_replay_benchmark: false`).
- **The instrument has a known defect, and it slows our own tool.** The replay
  server misses its latency budget on directory-rollup requests under load.
  Swath is the tool that issues those at volume, so every Swath timing on the
  three small-directory fixtures failed the study's own timing gate. See
  [how the instrument works](docs/instrument.md).
- **Replay is not S3.** Its per-request latency is a fixed number per bucket
  with no tail, no throttling and no rise under load. An internal check from
  the study's working notes, not a release field, put it within 2 to 14% of
  what a serial client sees on the same bucket, on the slow side in Virginia.
  It flatters a client fast enough to push S3, and a few rows ran at request
  rates where live S3 would have started to. The replay server and the tool
  under test also share one VM's boot disk and page cache.
- **The setup was not equal everywhere.** Swath's fastest 143M rows ran
  against a replay server three times larger than the other tools', on a
  larger host. Its rows on the same server as the others took 209 to 284 s
  across widths, but those are an older build, so nothing separates the build
  from the server size for the fastest row. s5cmd and s3-fast-list
  ran on shards and cut-points the harness generated. The tools write
  different outputs (text, JSON, Parquet, compressed TSV), so a wall clock is
  never one common operation. The report lists every such asymmetry.
- **"Ran" and "verified" are separate facts.** Counts are checked against a
  staged fixture count where one exists, not key by key.
- **Auditable, not independently reproducible.** Every configuration, digest
  and outcome is public. The fixture bytes and the original evidence store are
  not, and the source buckets change, so the identical experiment cannot be
  rerun from this repository alone.
- **We build Swath and we run this study.** Every page says so.

### The runs behind this page

"Row" means the fact is a field of the public row; "row + log" means the
number is in the row and the explanation is a diagnosis from the runner log
or the tool's source.

| claim | attempt | source |
| --- | --- | --- |
| aws-cli, 4.08M, count matched | `aws-cli.a7d9377bd706.s1` | row |
| ps3 wide arm, 4.08M, timed out at 1,800 s | `ps3.31a9e4da68b2.s1` | row |
| s5cmd on harness shards, 66.4M, count matched | `s5cmd.962211b4b344.s1` | row |
| s3-fast-list, 66.4M, count matched, 11,347,320 KiB peak RSS | `s3-fast-list.246cf7252988.s1` | row |
| s3-fast-list killed at 8 GiB; failed at 16 GiB with exit 0 | `s3-fast-list.500509011e5c.s1`, `s3-fast-list.540930a67436.s1` | row + log |
| s7cmd, 143M, timed out at 7,200 s | `s7cmd.a9b999169187.s1` | row + log |
| s3p, 143M, count matched | `s3p.1b77f20ed931.s1` | row |
| rclone, 143M, 143,008,665 of 143,008,674 | `rclone.6319ec57665d.s1` | row |
| Swath, 143M, count matched, on a 64-vCPU replay server | `swath.be4140354dd1.s1` | row |
| Swath (older build), 143M, count matched, on the 20-vCPU replay server the other tools had | `swath.9ad793f7eea7.s1` | row |
| rclone walk killed at 8 GiB on the flat fixture | `rclone.795fbd66217b.s1` | row + log |
| s7cmd serial drain on the flat fixture | `s7cmd.97b265107a89.s1` | row + source |
| Swath on the flat fixture, `INSUFFICIENT_EVIDENCE` | `swath.666e471aac76.s1` | row |
| Swath 0.3.2, 10,293,380,300 rows returned on live S3, 1,124.7 s | `swath.52ab9213be7b.s1` | row |
| Swath 0.3.1, the same bucket, 4,907.6 s | `swath.644f4a4a175b.s1` | row |
| Swath 0.3.2 at 64 vCPU: 1.95 B in 402.3 s, 1.92 B in 372.6 s, 1.07 B in 223.6 s, 960 M in 178.1 s | `swath.2e269c9f9dd4.s1`, `swath.693fc5f2ffbf.s1`, `swath.9dcd956bbc5c.s1`, `swath.29b5a8610a12.s1` | rows |
| Swath, 1,068,477,307 rows returned on live S3, 341.4 s, and its 0.3.2 repeats at 293.1 s, 355.6 s and 337.1 s | `swath.7b028bd8c692.s1`, `swath.6bdbca2ec124.s1`, `swath.8d806cdc14d5.s1`, `swath.8d806cdc14d5.s2` | rows |
| Swath, 959,831,933 rows returned on live S3, 585.1 s | `swath.0d01af45ef74.s1` | row |
| Swath, 522,925,693 rows returned on live S3, 187.3 s | `swath.a0f1b2c053d8.s1` | row |

## Drill down

- **The full reports**: [2026-12](results/2026-12-functional-screen/REPORT.md),
  every cell, the selection, the controls and the live stage; and
  [2026-09](results/2026-09-scale-diagnostics/REPORT.md), every rung, every
  tool's disposition, the instrument's defect in numbers, the live-S3 runs.
  Each says what its release does not establish.
- **[How the instrument works](docs/instrument.md)**: the replay server, its
  latency deadlines and where they come from, and its known skews.
- **[The measurement plan](docs/methodology.md)**, written before the
  comparative runs, with its dated changes.
- **[Per-tool pages](tools/README.md)**: how each tool lists, its groundwork
  evidence, and its standing in the 2026-09 release.
- **[How this work came together](https://sagi.org/posts/how-i-built-swath/)**:
  the story behind Swath, the tool survey, the replay instrument, and this
  study. It provides context; result provenance is in the attempt tables above.
- **The public rows**, in each release directory
  ([`results/2026-12-functional-screen/`](results/2026-12-functional-screen/),
  [`results/2026-09-scale-diagnostics/`](results/2026-09-scale-diagnostics/)):
  `attempts.jsonl` (one object per run, canonical), `summary.csv` (the same
  rows, flat), `manifest.json` (claim ceiling and disclosures), and
  [`results/README.md`](results/README.md) for the release contract and what
  stays private. Check a release from a clone, with no private access:

  ```
  uv run python -m benchmark.public_validate \
      --release-dir results/2026-12-functional-screen
  uv run python -m benchmark.public_validate \
      --release-dir results/2026-09-scale-diagnostics
  ```
