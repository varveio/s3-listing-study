# The timed stage on the NARA fixture

Release `2026-12-nara-timed` · data as of 2026-12-17 · 41 settled attempts

Six listing tools each listed a replay of the NARA 1950 census bucket, a
fixture of 13,540,310 objects. Each tool's one measured configuration passed
qualification and calibration, then ran three measurements. Every one of the
41 attempts completed and returned its expected count.

Swath also ran four diagnostics at its default width of 64. Each completed
with its expected count, but each recorded too few resource samples for the
replay server's timing to be graded, so nothing is said about their timing.

## What this release is

The stage is registered in
[`docs/methodology.md`](../../docs/methodology.md), "A timed comparative stage
on NARA — 2026-12-17", with its dated addendum and corrections. For each tool
it qualified a replay build, calibrated the replay server against a larger
one, and measured the calibrated configuration three times.

It is a **diagnostic release**. Eighteen rows passed the harness's
measurement checks. The stage's registration permits a bounded elapsed-time
comparison between configurations with three valid measurements; this
release makes none. It keeps every row's recorded wall seconds as a property
of the run, derives no rate, and supports no comparison of attempts by
elapsed time, within one tool or across tools. The machine-readable ceiling
in `manifest.json`:

| flag | value |
| --- | --- |
| `controlled_replay_diagnostics` | `true` |
| `calibrated_replay_benchmark` | `false` |
| `live_s3_performance` | `false` |
| `universal_tool_ranking` | `false` |
| `wall_time_comparison` | `false` |

Every number here is quoted from `attempts.jsonl`, `summary.csv`,
`fixtures.json` or `manifest.json` unless the text names another source, and
every claim names its attempt in a table. Decisions, verdicts and anything the
rows do not carry are cited to the stage's records under
[`receipts/`](../../receipts/). The instrument is explained once in
[`docs/instrument.md`](../../docs/instrument.md).

## Who is behind this

Varve maintains this study and builds Swath, one of the six tools. Swath was
admitted, configured and graded by the same registered rules as the others.
Its measured width is narrower than its default, by a rule explained below.

## The attempts, by step

Every attempt ran on Spot `n4-highcpu-64` with an 8 vCPU, 16 GiB subject, and
every one settled `SUCCEEDED` with its evidence `RESULT_BOUND`, replay
evidence `COMPLETE` and both exit codes 0. Two replay server images served
the rows; each row carries its digest.

| image | `replay.server_image_digest` |
| --- | --- |
| v0.6.0: the released Swath v0.6.0 replay image | `sha256:47009ce38b4e…` |
| build: from Swath `main` at `8506a81af0be`, image-only configuration | `sha256:0ab7ef2227fe…` |

| step | groups | attempts | server image | server vCPU / GiB | purpose → publication status | capacity status | replay timing grade |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| canary | `canary` | 1 | v0.6.0 | 16 / 32 | canary → canary | `UNCALIBRATED` | `TIMING_VALID` |
| qualification, v0.6.0 side | `qual-v060` | 6 | v0.6.0 | 16 / 32 | diagnostic → diagnostic | `UNCALIBRATED` | `TIMING_VALID` |
| qualification, build side; calibration candidate | `qual-build` | 6 | build | 16 / 32 | diagnostic → diagnostic | `UNCALIBRATED` | `TIMING_VALID` |
| calibration control | `control` | 6 | build | 48 / 96 | diagnostic → diagnostic | `UNCALIBRATED` | `TIMING_VALID` |
| measurement, three blocks | `b1-*`, `b2-*`, `b3-*` | 18 | build | 16 / 32 | measurement → measurement | `CALIBRATED` | `TIMING_VALID` |
| default-width candidate | `dw1-swath`, `dw2-swath`, `dw3-swath` | 3 | build | 16 / 32 | diagnostic → diagnostic | `UNCALIBRATED` | `INSUFFICIENT_EVIDENCE` |
| default-width control | `dwc-swath` | 1 | build | 48 / 96 | diagnostic → diagnostic | `UNCALIBRATED` | `INSUFFICIENT_EVIDENCE` |

Each `qual-build` attempt carries two readings, as registered: the build's
side of its qualification pair and the candidate side of its calibration
pair. The replay timing grade says whether the replay server's own work, as
the server timed it, stayed within its deadlines; it does not grade the tool.

## Configurations

The stage measured one configuration per tool. Five ran at their documented
defaults. Swath ran at width 16 instead of its default of 64, under the
stage's registered exception: its default's NARA screen attempt had too few
resource samples to be graded, and width 16 was its widest configuration the
NARA screen graded `TIMING_VALID`. Swath's default width also ran separately,
as four diagnostics (below).

The fixture holds 13,540,310 objects (`fixture_objects` in `summary.csv`).
Daft's glob and DataChain leave out its four directory markers, so their
expected count is 13,540,306. The other four tools are expected to return all
13,540,310.

| tool | version | configuration | fields returned | expected rows |
| --- | --- | --- | --- | ---: |
| Daft | 0.7.26 | `glob-jsonl`, width 8 | key, size | 13,540,306 |
| DataChain | 0.63.4 | `list-storage-tsv`, `range_listing` on | key, size, ETag, mtime | 13,540,306 |
| ps3 | 0.1.16 | `list`, prefix count 500; fixed pager width 256 | key, size, mtime | 13,540,310 |
| s3p | 3.7.2 | `ls-raw`, width 100 | all five | 13,540,310 |
| s7cmd | 1.11.0 | `recursive-tsv-nosort`, width 64, depth 2 | all five | 13,540,310 |
| Swath | 0.6.0 | `list-tsv`, width 16 | all five | 13,540,310 |

ps3 has no width setting: its pager width is a package variable of 256 in its
source ([its tool page](../../tools/ps3/README.md)), and that is the
`concurrency` the rows record. The settings that no other tool
gets (s7cmd's connect timeout and file limit, s3p's heap ceiling, the
launchers around Daft and DataChain) are in `manifest.json`'s disclosures.

## Reading the attempt tables

In every attempt table below, `wall_seconds` is a recorded field of the
attempt: its subject wall time against the NARA fixture under the named
image, deadlines and server allocation. Subject CPU seconds are
`outcome.user_cpu_seconds` plus `outcome.system_cpu_seconds`, and peak RSS is
`outcome.max_rss_kb`. Tools are listed in the stage's canonical order, which
is not an order by time.

The tools return different fields (the table above), and each recorded time
includes the work of producing that output.

## Qualification and calibration

All six qualification pairs passed and all six calibration pairs passed. The
verdicts, each condition's reading and the band arithmetic are in the
[qualification record](../../receipts/nara-timed-qualification-20261217/RECORD.md)
and the [calibration record](../../receipts/nara-timed-calibration-20261217/RECORD.md);
this release repeats the attempts and their raw fields. Each row is a
diagnostic (the canary a canary), not a measurement.

| tool | role | attempt | image | server vCPU | rows | `wall_seconds` | subject CPU s | peak RSS KiB |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Daft | qualification, v0.6.0 side | `daft.73b32c7b5afc.s1` | v0.6.0 | 16 | 13,540,306 | 613.243940 | 134.53 | 2,248,804 |
| Daft | qualification, build side; calibration candidate | `daft.5c7a4eed8e64.s1` | build | 16 | 13,540,306 | 621.096804 | 154.21 | 2,247,396 |
| Daft | calibration control | `daft.5699d89d3f5d.s1` | build | 48 | 13,540,306 | 612.281825 | 132.20 | 2,238,144 |
| DataChain | canary | `datachain.2e5114becfc9.s1` | v0.6.0 | 16 | 13,540,306 | 65.013655 | 180.36 | 152,832 |
| DataChain | qualification, v0.6.0 side | `datachain.2e5114becfc9.s2` | v0.6.0 | 16 | 13,540,306 | 63.431557 | 177.56 | 148,736 |
| DataChain | qualification, build side; calibration candidate | `datachain.c2cebc5b6ac1.s1` | build | 16 | 13,540,306 | 63.946459 | 178.49 | 149,252 |
| DataChain | calibration control | `datachain.6a295c4cbc3a.s1` | build | 48 | 13,540,306 | 63.517795 | 177.36 | 151,964 |
| ps3 | qualification, v0.6.0 side | `ps3.a6a08b689b38.s1` | v0.6.0 | 16 | 13,540,310 | 642.562295 | 453.53 | 1,339,448 |
| ps3 | qualification, build side; calibration candidate | `ps3.2aa24f457863.s1` | build | 16 | 13,540,310 | 691.305819 | 464.42 | 1,397,336 |
| ps3 | calibration control | `ps3.841e3c620f3c.s1` | build | 48 | 13,540,310 | 663.526725 | 459.51 | 1,573,456 |
| s3p | qualification, v0.6.0 side | `s3p.ffb42eb6cf9a.s1` | v0.6.0 | 16 | 13,540,310 | 361.807137 | 429.26 | 244,660 |
| s3p | qualification, build side; calibration candidate | `s3p.865e822d0000.s1` | build | 16 | 13,540,310 | 354.762518 | 420.28 | 243,920 |
| s3p | calibration control | `s3p.828617678b71.s1` | build | 48 | 13,540,310 | 343.295211 | 407.73 | 244,164 |
| s7cmd | qualification, v0.6.0 side | `s7cmd.5a442971ff05.s1` | v0.6.0 | 16 | 13,540,310 | 345.553305 | 155.29 | 281,544 |
| s7cmd | qualification, build side; calibration candidate | `s7cmd.35b21be560f2.s1` | build | 16 | 13,540,310 | 346.110067 | 173.78 | 291,424 |
| s7cmd | calibration control | `s7cmd.a0f16f86a477.s1` | build | 48 | 13,540,310 | 346.473152 | 183.29 | 253,812 |
| Swath | qualification, v0.6.0 side | `swath.2f486c8a6f0b.s1` | v0.6.0 | 16 | 13,540,310 | 78.063253 | 29.87 | 2,133,104 |
| Swath | qualification, build side; calibration candidate | `swath.cd6388a969f8.s1` | build | 16 | 13,540,310 | 79.180360 | 34.03 | 2,134,376 |
| Swath | calibration control | `swath.4ffb1c0cf633.s1` | build | 48 | 13,540,310 | 78.481813 | 31.09 | 2,140,888 |

## The 18 measurement rows

Each row below passed the stage's measurement gate: settled without
preemption, both exits 0, count matched the expected count, `RESULT_BOUND`,
`COMPLETE`, `TIMING_VALID` and `CALIBRATED`. Its publication status is
`measurement`. That status describes the row; the release as a whole stays
diagnostic. The columns read as in "Reading the attempt tables" above.

Products are unequal: s3p, s7cmd and Swath return all five fields, DataChain
omits storage class, ps3 omits ETag and storage class, and Daft returns only
key and size. Each recorded time includes the work of producing that output.

| tool | block | attempt | rows | `wall_seconds` | subject CPU s | peak RSS KiB |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Daft | 1 | `daft.2517619b61a1.s1` | 13,540,306 | 614.017506 | 143.73 | 2,249,656 |
| Daft | 2 | `daft.2517619b61a1.s2` | 13,540,306 | 612.222056 | 134.17 | 2,238,104 |
| Daft | 3 | `daft.2517619b61a1.s3` | 13,540,306 | 613.201460 | 135.85 | 2,222,592 |
| DataChain | 1 | `datachain.49c913ada219.s1` | 13,540,306 | 60.439438 | 168.07 | 146,176 |
| DataChain | 2 | `datachain.49c913ada219.s2` | 13,540,306 | 54.831798 | 151.80 | 141,564 |
| DataChain | 3 | `datachain.49c913ada219.s3` | 13,540,306 | 59.630262 | 169.56 | 148,736 |
| ps3 | 1 | `ps3.57d25bb903a3.s1` | 13,540,310 | 636.692821 | 530.41 | 1,292,764 |
| ps3 | 2 | `ps3.57d25bb903a3.s2` | 13,540,310 | 590.852201 | 446.24 | 1,291,156 |
| ps3 | 3 | `ps3.57d25bb903a3.s3` | 13,540,310 | 657.523509 | 461.20 | 1,290,836 |
| s3p | 1 | `s3p.99961d31e0a9.s1` | 13,540,310 | 276.224969 | 328.52 | 240,668 |
| s3p | 2 | `s3p.99961d31e0a9.s2` | 13,540,310 | 311.838564 | 373.39 | 239,904 |
| s3p | 3 | `s3p.99961d31e0a9.s3` | 13,540,310 | 308.238750 | 368.26 | 242,972 |
| s7cmd | 1 | `s7cmd.7c090b86e151.s1` | 13,540,310 | 346.528302 | 183.17 | 263,344 |
| s7cmd | 2 | `s7cmd.7c090b86e151.s2` | 13,540,310 | 346.557291 | 169.20 | 271,324 |
| s7cmd | 3 | `s7cmd.7c090b86e151.s3` | 13,540,310 | 346.858691 | 171.54 | 297,672 |
| Swath | 1 | `swath.af9f61eb2eda.s1` | 13,540,310 | 77.995246 | 30.02 | 2,172,060 |
| Swath | 2 | `swath.af9f61eb2eda.s2` | 13,540,310 | 78.332900 | 30.24 | 2,147,188 |
| Swath | 3 | `swath.af9f61eb2eda.s3` | 13,540,310 | 78.153866 | 31.37 | 2,148,668 |

Each configuration's three runs, described by their median and range as the
stage registered. These are synthetic elapsed times against the NARA fixture
under this treatment and allocation, never speed against the bucket. Each line
describes one configuration; no line is compared with another here.

Products are unequal: s3p, s7cmd and Swath return all five fields, DataChain
omits storage class, ps3 omits ETag and storage class, and Daft returns only
key and size. Each recorded time includes the work of producing that output.

| tool | configuration | valid measurements | median `wall_seconds` | range |
| --- | --- | --- | ---: | --- |
| Daft | `glob-jsonl`, width 8 | 3 of 3 | 613.201460 | 612.222056 – 614.017506 |
| DataChain | `list-storage-tsv`, `range_listing` on | 3 of 3 | 59.630262 | 54.831798 – 60.439438 |
| ps3 | `list`, prefix count 500; fixed pager width 256 | 3 of 3 | 636.692821 | 590.852201 – 657.523509 |
| s3p | `ls-raw`, width 100 | 3 of 3 | 308.238750 | 276.224969 – 311.838564 |
| s7cmd | `recursive-tsv-nosort`, width 64, depth 2 | 3 of 3 | 346.557291 | 346.528302 – 346.858691 |
| Swath | `list-tsv`, width 16 | 3 of 3 | 78.153866 | 77.995246 – 78.332900 |

Each of the six ps3 attempts received one HTTP 4xx answer, by the stage's
records ([measurement record](../../receipts/nara-timed-measurement-20261217/RECORD.md),
status classes); its cause is not known. The rows' `replay_errors` counts
5xx answers only
([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)),
so it stays 0, while `replay_requests` includes the 4xx.

## Swath at its default width: four diagnostics

Under the stage's addendum, Swath also ran at its documented default, width
64. The addendum was registered after the first measurement block had run
(its dated correction in the methodology). These four rows are diagnostics,
not measurements, and take no place in the tables above.

Each **completed with the expected count**. Each has **two resource samples
where the gate requires five**, so the replay server's timing is
**ungraded** (`INSUFFICIENT_EVIDENCE`) and no grade is inferred. That grade
is about the evidence for the server's timing, not about the tool. The **raw wall seconds are
recorded** as a property of each attempt; no elapsed-time figure or
difference is derived from them. The sample counts come from the measurement
record's grading extract, not from the rows.

| attempt | arm | server vCPU | rows | replay timing grade | resource samples (record) | `wall_seconds`, raw, ungraded | subject CPU s | peak RSS KiB |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| `swath.824f0d8c3ba3.s1` | candidate, after block 1 | 16 | 13,540,310 | `INSUFFICIENT_EVIDENCE` | 2 | 26.988971 | 37.18 | 2,230,016 |
| `swath.824f0d8c3ba3.s2` | candidate, after block 2 | 16 | 13,540,310 | `INSUFFICIENT_EVIDENCE` | 2 | 26.521081 | 37.39 | 2,271,740 |
| `swath.824f0d8c3ba3.s3` | candidate, after block 3 | 16 | 13,540,310 | `INSUFFICIENT_EVIDENCE` | 2 | 26.785582 | 36.48 | 2,270,720 |
| `swath.6f1734f3b26d.s1` | control, after the third candidate | 48 | 13,540,310 | `INSUFFICIENT_EVIDENCE` | 2 | 26.977763 | 37.51 | 2,277,376 |

The build was used for this cell beyond its qualification: no pair was run
for it, as the addendum registers.

## What this release does not establish

- **No comparison.** No tool is faster or slower than another on the
  strength of this release, and nothing in it orders the tools.
- **One fixture, one measured treatment.** All 18 measurements used the
  NARA fixture, its fixed deadlines (`fixtures.json`), the build and the
  16 vCPU server. The canary and one side of qualification used the
  released image, and the calibration controls the 48 vCPU server. Nothing carries to another fixture, width,
  box or to S3.
- **One measured configuration per tool.** Nothing is said about any tool at
  a setting it did not run. Swath's default, width 64, ran four times and
  completed with the expected count, but its rows are ungraded, so nothing is
  said about its timing either.
- **Replay, not S3.** Fixed deadlines with no tail, no throttling and no rise
  under load ([`docs/instrument.md`](../../docs/instrument.md#known-skews)).
- **The grade reads the server's own work.** A calibrated row does not show
  that clients saw the deadlines
  ([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment)).
- **Three runs describe.** They estimate no variance and support no
  significance statement; Spot hosts vary by an amount not measured here.
- **Counts only.** Each count matched its expected count; no listing was
  verified key by key.
- **The build is not the released image,** and an outside reader cannot pull
  it. The host's CPU topology was not observed
  ([qualification record](../../receipts/nara-timed-qualification-20261217/RECORD.md), step 1).

## Other releases

This release, [`2026-12-blockchain-diagnostics`](../2026-12-blockchain-diagnostics/REPORT.md),
[`2026-12-functional-screen`](../2026-12-functional-screen/REPORT.md) and
[`2026-09-scale-diagnostics`](../2026-09-scale-diagnostics/REPORT.md) differ
in instrument, fixture, allocation or build. No row of one is compared with a
row of another.

## Disclosures

`manifest.json` lists every disclosure with a pointer to its record. Beyond
those above: ps3 and s3p sign, and their rows named the credential secret's
latest version rather than a numbered one. Which version each attempt
received is not recorded; this rests on the private launch requests, not on a
committed file. Each record lists its procedural deviations, notably that the
qualification record was committed but not reviewed before the control arm
was dispatched.

## Audit and reproduction

The rows are a projection of the stage's own ledger (suite
`timed-nara-2026-12`), by the exporter at the commit in `manifest.json`. Each
row names its plan and the plan's digest. The fixture is published as a
digest and a count, taken from its verified SeekParquet manifest; the fixture
bytes and the evidence store are private, so the release is auditable, not
independently reproducible. The stage's records:
[qualification](../../receipts/nara-timed-qualification-20261217/RECORD.md),
[calibration](../../receipts/nara-timed-calibration-20261217/RECORD.md),
[measurement](../../receipts/nara-timed-measurement-20261217/RECORD.md).
