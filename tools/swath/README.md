# Swath

[Swath](https://github.com/varveio/swath) is a Go command-line tool that lists an S3 bucket and writes the listing in key order as TSV, JSON Lines or a Parquet dataset; its range engine can list several key ranges concurrently, each with its own `ListObjectsV2` continuation chain, may split a range at a page boundary when scheduling conditions permit, and reassembles the ranges into one ordered stream.
The study runs upstream's published v0.6.0 release archive unmodified; this is the Go rewrite of Swath, and the earlier Java implementation is kept as a separate, retired record.
Varve, which maintains this study, builds Swath; the same rules apply to it as to every other tool, and the [disclosure](#maintainer-disclosure) at the end of this page says how.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed every replay fixture it entered with the staged count, to the 143M-key blockchain fixture, and five live buckets once each using sorted Parquet at a tuned width of 2,048, returning up to 10,293,380,300 rows with no reference count; neither of its screen widths was selected in the screen.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md),
[`2026-12-nara-timed`](../../results/2026-12-nara-timed/REPORT.md),
[`2026-12-blockchain-diagnostics`](../../results/2026-12-blockchain-diagnostics/REPORT.md),
[`2026-12-scale-extension`](../../results/2026-12-scale-extension/REPORT.md)
and
[`2026-12-live-scale`](../../results/2026-12-live-scale/REPORT.md).
Swath ran as v0.6.0. On the replay instrument it ran one adapter mode,
`list-tsv`, at widths 16 and 64 (default). On live S3 it ran `list-dataset`, a
globally sorted Parquet dataset, at a tuned width of 2,048, once on each of five
public buckets.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `list-tsv` c16 | diagnostic | completed, 4,081,170 / 4,081,170 | `INSUFFICIENT_EVIDENCE` | `swath.f7bfce5dfec9.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `list-tsv` c64 | diagnostic | completed, 4,081,170 / 4,081,170 | `INSUFFICIENT_EVIDENCE` | `swath.2acf57b2d50a.s1`, `swath.2ae65a2761c5.s1` | `2026-12-functional-screen` |
| NARA | 2 | `list-tsv` c16 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `swath.f73a59bbbafe.s1` | `2026-12-functional-screen` |
| NARA | 2 | `list-tsv` c64 | diagnostic | completed, 13,540,310 / 13,540,310 | `INSUFFICIENT_EVIDENCE` | `swath.8e11eb1e0c13.s1` | `2026-12-functional-screen` |
| NARA | 8 | `list-tsv` c16 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `swath.2f486c8a6f0b.s1`, `swath.4ffb1c0cf633.s1`, `swath.cd6388a969f8.s1` | `2026-12-nara-timed` |
| NARA | 8 | `list-tsv` c16 | measurement | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `swath.af9f61eb2eda.s1`, `swath.af9f61eb2eda.s2`, `swath.af9f61eb2eda.s3` | `2026-12-nara-timed` |
| NARA | 8 | `list-tsv` c64 | diagnostic | completed, 13,540,310 / 13,540,310 | `INSUFFICIENT_EVIDENCE` | `swath.6f1734f3b26d.s1`, `swath.824f0d8c3ba3.s1`, `swath.824f0d8c3ba3.s2`, `swath.824f0d8c3ba3.s3` | `2026-12-nara-timed` |
| flat | 2 | `list-tsv` c16 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `swath.e930e4ed97f4.s1` | `2026-12-functional-screen` |
| flat | 2 | `list-tsv` c64 | diagnostic | completed, 13,868,442 / 13,868,442 | `INSUFFICIENT_EVIDENCE` | `swath.089535cb4e74.s1` | `2026-12-functional-screen` |
| NBM | 8 | `list-tsv` c64 | diagnostic | completed, 66,405,936 / 66,405,936 | `PRESSURE_DEGRADED` | `swath.084d2fb2af17.s1` | `2026-12-scale-extension` |
| blockchain | 8 | `list-tsv` c64 | diagnostic | completed, 143,008,674 / 143,008,674 | `TIMING_VALID` | `swath.2e2c8875337c.s1`, `swath.624889baeab3.s1` | `2026-12-blockchain-diagnostics` |
| blockchain | 8 | `list-tsv` c64 | measurement | completed, 143,008,674 / 143,008,674 | `TIMING_VALID` | `swath.0e3c76073a6c.s1` | `2026-12-blockchain-diagnostics` |
| `janelia-cosem-datasets`, live bucket | all 64 | `list-dataset` c2048 | diagnostic | completed, 703,936,946 (no staged count) | — | `swath.ceb71462c5b8.s1` | `2026-12-live-scale` |
| `sentinel-cogs`, live bucket | all 64 | `list-dataset` c2048 | diagnostic | completed, 1,099,953,764 (no staged count) | — | `swath.889768381ce9.s1` | `2026-12-live-scale` |
| `its-live-data`, live bucket | all 64 | `list-dataset` c2048 | diagnostic | completed, 1,952,292,277 (no staged count) | — | `swath.53623d20129c.s1` | `2026-12-live-scale` |
| `usgs-lidar-public`, live bucket | all 64 | `list-dataset` c2048 | diagnostic | completed, 1,985,569,312 (no staged count) | — | `swath.0e21e57b58b5.s1` | `2026-12-live-scale` |
| `elevation-tiles-prod`, live bucket | all 64 | `list-dataset` c2048 | diagnostic | completed, 10,293,380,300 (no staged count) | — | `swath.c799c364379a.s1` | `2026-12-live-scale` |

One table row groups the attempts that share a fixture, configuration, purpose,
outcome and grade; each attempt's role (rung, control, revisit, instrument
qualification, calibration arm or measurement block) is in its release's report.
"a / b" is the row count against the staged count, not key-by-key verification;
a live bucket has no staged count, so its row gives the count its run returned
and nothing it was checked against. A timing grade describes how the replay
instrument delivered its latency treatment, not whether the tool succeeded
([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment));
"—" marks a row with none, as every live row is. Each subject's memory ceiling
was 8 GiB in the screen (2 GiB on the screen's serial-cohort box) and 16 GiB in
the timed stages and the scale extension; in the live scale stage the subject
had the whole 64-vCPU, 128 GiB box.

Largest fixture attempted: blockchain, 143,008,674 staged keys, in the
blockchain stage, where all three attempts completed with the staged count. That
stage ran one of its three registered measurement blocks, so no elapsed-time
result is published for Swath
([blockchain report](../../results/2026-12-blockchain-diagnostics/REPORT.md#what-this-release-is)).
In the screen both widths passed every rung; the selection set width 16 aside at
its documented-default preference, and width 64 was not drawn in the seeded draw
that chose s3p
([the selection](../../results/2026-12-functional-screen/REPORT.md#the-selection)),
so Swath ran no post-selection diagnostic and no row in the screen's live stage.
On live S3 the largest bucket listed was `elevation-tiles-prod`, 10,293,380,300
rows returned, with no staged count (below). The scale extension
ran width 64 once on the NBM fixture, 66,405,936 staged keys, where it completed
with the staged count; the gate graded it `PRESSURE_DEGRADED` (2 of 131
structure probes overran), and the report infers no cause
([scale extension](../../results/2026-12-scale-extension/REPORT.md#the-grades)).

Swath returns all five contract fields. Its v0.6.0 source caps a bounded range's
structure probe at two folder levels, a constant it attributes to the FourCast
bucket; it is not a setting, and no cell compensates for it
([configurations and setup](../../results/2026-12-functional-screen/REPORT.md#configurations-and-setup)).
In the NARA stage its measured width is 16, narrower than its default, by the
admission rule's exception for a screen attempt with too few resource samples;
the four width-64 rows there completed with the staged count and are ungraded
diagnostics
([NARA report](../../results/2026-12-nara-timed/REPORT.md#swath-at-its-default-width-four-diagnostics)).

**On live S3.** The live scale stage, registered on its own after the replay
stages, listed five public buckets once each with `list-dataset` at
`--workers 2048`, unsigned, each run on a fresh Spot `n4-highcpu-64` in GCP
`us-east1` ([live scale report](../../results/2026-12-live-scale/REPORT.md)).
The width is tuning: Swath's default is 64, 2,048 is the width of Swath's own
published billion-key runs (made with Swath 0.4.0), and no other width ran
there. Sorted Parquet was the maintainer's choice of output, disclosed with
what it weighed in the report's
[disclosures](../../results/2026-12-live-scale/REPORT.md#disclosures), and each
elapsed time includes writing the dataset. Each row is a single run; a public
bucket that keeps changing has no reference count, each count is what its run
returned, and no listing was kept, so none was verified key by key. Swath's own run reports record throttling in
the `janelia-cosem-datasets` and `its-live-data` runs (an operator reading in
the stage's [record](../../receipts/swath-live-scale-20261218/RECORD.md)). No
other tool ran in that stage, and these rows are compared with no row of
another release.

**Historical (2026-09-scale-diagnostics).** Every `swath` row in the September
2026 release ran the retired Java implementation (0.2.5-SNAPSHOT to 0.3.2).
Those rows and everything
[that report](../../results/2026-09-scale-diagnostics/REPORT.md) says about
Swath belong to [`tools/swath-java/`](../swath-java/README.md), and nothing in
them describes this implementation. The harness tells the two implementations
apart by each row's tool slice, not by its tool id (see
[`benchmark/docs/identity.md`](../../benchmark/docs/identity.md)).

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. The live scale stage's run record
and each run's receipt are in
[`receipts/swath-live-scale-20261218/`](../../receipts/swath-live-scale-20261218/RECORD.md)
at the repository root. Everything below this section is the groundwork layer,
and the receipts under `receipts/` in this directory are groundwork evidence
that does not cover the release rows.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream Swath `0.6.0`, tag commit `4428c7c`, unmodified: the published `swath_linux_amd64.tar.gz`, pinned by its SHA-256, with its checksum, cosign signature and build provenance checked by hand. Run anonymously through this study's adapter. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: the three adapter modes (`list-tsv`, `list-tsv-zst`, `list-dataset`) ran against a local S3 emulator over a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a key holding a TAB and prefixes spelled like the normaliser's options, and against a stub endpoint serving chosen timestamps (times in the UTC years 0000, 0001, 0987 and 2026 accepted identically in all three modes; times the binary wrote as years -0001 and 10000 after offset conversion refused, since the contract's four-digit year can represent 0000 to 9999); one `list-dataset` run added `--part-max-rows 100`, which the adapter does not set, to get three parts. In groundwork nothing ran on AWS S3, on the replay instrument or on GCP Batch. Release (section above): `list-tsv` on the replay instrument at widths 16 and 64, and `list-dataset` in five single unsigned runs on live S3 at a tuned width of 2,048. |
| Correctness and verifier | No verifier verdict exists. The worker's row count requires Swath's own run report to agree with the product; that report's `complete` flag is not a completeness check. |
| Smoke observation | Groundwork, one run per mode against LocalStack: a 318-object bucket listed by all three modes to exit 0, with the same 318 normalized rows in each. This is a single local observation, not study smoke, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists for this implementation. Of its current release rows (section above), three NARA-stage rows and one blockchain-stage row have purpose `measurement` and the rest are diagnostics. Every one sits in a diagnostic release: the replay rows' releases permit no wall-time comparison, and the five live rows are single runs whose release supports no calibrated benchmark, no ranking and no live-S3 performance claim. |

## How it works

By default a delimiter seed reads folder levels to cut the keyspace into tiles,
unless the scope's first page already holds the whole listing; each tile is
listed by its own `ListObjectsV2` continuation chain, and the worker listing a
range may split it after a page when scheduling demand permits (no work
stealing). With the default adaptive limiter, each application attempt takes a
permit under a limit no higher than `--workers` (default 64). Rows pass through
one ordering stage, which drains ranges in key order and can spill buffered
rows, into one sink. Full account: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `list-tsv` | `swath list … --format tsv -o -`: the ordered listing as TSV on stdout, header line first. | Groundwork: a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a TAB key and option-shaped prefixes on a local emulator, and year-boundary timestamps from a stub endpoint, plus one run whose reader exited early. Default mode for plans. Release: the replay rows in the section above. |
| `list-tsv-zst` | `swath list … -o NAME.tsv.zst`: the same TSV in one Zstandard file Swath writes. | Groundwork: a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a TAB key and option-shaped prefixes on a local emulator, and year-boundary timestamps from a stub endpoint. Release: none. |
| `list-dataset` | `swath list … -o DIR`: a sorted Parquet dataset, which its manifest commits after the parts are published. | Groundwork: a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a TAB key and option-shaped prefixes on a local emulator, and year-boundary timestamps from a stub endpoint, and one three-part dataset obtained by adding `--part-max-rows 100`, which the adapter does not set. Release: the five live rows in the section above, at a tuned `--workers 2048`. |
| JSON Lines, the terminal table | Human- or JSON-readable listings. | Not offered; [`docs/running.md`](docs/running.md#the-three-modes) says why. |
| `--all-versions`, filters, `--seed-from`, bucket output, `swath resume`, `swath du` | Version listings, filtered listings, seeding from a prior listing, writing to a bucket, resuming a dataset run, sizing. | Not exercised in either layer. |
| Tree mode | Folder-by-folder listing, selected by default when the store resolves to Cloudflare R2. | Not exercised in either layer. |

Build, argv, environment and the observations are detailed in
[`docs/running.md`](docs/running.md).

## What we learned

Claim IDs resolve in [`data/claims.json`](data/claims.json). Every finding
here is source-derived from the v0.6.0 tag: it says what the code does under
the stated conditions, no run has observed it, and whether a real store
triggers the risky cases is unverified.

- **A listing can end short and still read as complete, in named cases.** A
  chain whose initial `After` is empty (on a fresh run, the seed's one-page
  shortcut and the first tile's chain until its first split) is not
  end-checked, so its non-truncated page ends it; each `IsTruncated` element
  replaces the last one read, an empty one reading false; and coverage
  `complete` is the absence of a `--max-keys` truncation, not a completeness
  verification.
  [`Source-derived risks`](docs/mechanism.md#source-derived-risks)
  · `no-end-check-from-scope-start`, `istruncated-last-occurrence-wins`,
  `coverage-complete-is-not-a-check`

- **Some malformed pages can lose keys without an error.** On an otherwise
  accepted truncated page with a valid token, an in-range key that follows the
  page's first key above the range's bound can be discarded; a result closed
  early with entries after it can be accepted as short; and a `KeyCount` that
  disagrees with the entries does not itself stop a short page being accepted.
  [`Checks on what the server returns`](docs/mechanism.md#checks-on-what-the-server-returns)
  · `nonmonotonic-page-hides-keys`, `trailing-content-after-root-ignored`,
  `keycount-discarded`

- **A list call that keeps failing retryably is asked again while it lives.**
  On the range engine and in tree mode, a call that returns an exhausted
  retryable failure (an XML syntax failure in a 200, an `Error` document
  included) is asked again while its context is live and the requeue policy
  applies, the first sleep uniform over 1–2 s and its upper bound doubling to
  60 s; what ends the run is
  outside these claims.
  [`Retries and requeue`](docs/mechanism.md#retries-and-requeue)
  · `requeue-forever`, `unparseable-200-requeued-forever`

- **Every `swath list` run that writes rows goes through the ordering stage.**
  It drains ranges in key order and can spill buffered rows; there is no
  unordered streaming mode. The reorder budget is an accounting and admission
  threshold that admission can exceed, not a resident-memory cap.
  [`Ordering, memory and spill`](docs/mechanism.md#ordering-memory-and-spill)
  · `all-outputs-through-order-stage`, `sort-buffer-default`

- **`--workers` bounds permits for application attempts, not all work in
  flight.** With the default adaptive limiter at most `--workers` application
  attempts hold permits, and a decrease revokes no permit already held; only
  classified throttle answers, at or above the 0.15 fraction of the window,
  can lower the limit; `--no-adaptive-limit` builds no permit limiter.
  [`Concurrency`](docs/mechanism.md#concurrency)
  · `limiter-bounds-attempts`, `limiter-cuts-only-on-throttle`,
  `no-adaptive-limit-is-no-cap`

## Limitations and open questions

### Tool risks (source-derived)

- **Exit status, files and reports can overstate delivery.** When a stdout
  run's error is detected as a broken pipe, Swath reports `stopped` and exits
  0 if the later report write succeeds (`stdout-close-exit-0`);
  `output.text.rows` is credited before the flush and can differ from rows
  delivered (`text-rows-counts-buffered`); a failed or stopped stdout run
  leaves its rows with nothing marking them incomplete
  (`stdout-partial-on-failure`); a text file or a dataset manifest can be in
  place under a failed exit (`text-file-temp-rename`,
  `manifest-visible-before-sync-failure`); and a failed or forced attempt can
  leave an earlier attempt's report at the requested path
  (`stale-report-at-path`). One local closed-reader run showed the first two:
  exit 0, `stopped`, 318 rows counted and 0 bytes delivered.
- **Some checks can be skipped or inconclusive.** A successful seed shortcut
  discards its delimiter branch's error; a continuation after a risky page
  tail can stay unchecked when the auxiliary token search is inconclusive; an
  end check can accept an end when its search reaches a young witness without
  finding an older key; a resume whose key's safe start shortens to empty can
  take the unchecked-end path when that interval is actually listed; and with
  an empty request prefix an entry without `Key` can pass the order checks as
  an empty first key, which a dataset run's Parquet writer refuses and the
  text writers accept (`seed-shortcut-discards-delimiter-error`,
  `token-continuation-may-be-unchecked`, `young-witness-end-accepted`,
  `empty-safe-start-unchecked-end`, `absent-key-empty-string`).
- **Output forms differ on long keys.** A key over 1,024 bytes that reaches
  the Parquet writer fails the dataset run, while the text writers append keys
  without a length check; in dataset output, an otherwise accepted key that
  reaches the Parquet page writer can enter the STRING key column without
  UTF-8 validation (`parquet-key-cap-1024`). Neither case was observed: the emulator could not
  store such keys.
- **A resumed dataset can combine rows listed at different times**
  (`resume-not-point-in-time`).
- The full ranked list is on
  [`docs/mechanism.md`](docs/mechanism.md#source-derived-risks).

### Unverified claims

Six propositions are recorded `unverified`: the HTTP attempts per 1,000 keys
of a default run (`request-count-unmeasured`), the requests end checks spend on
a real bucket (`end-check-requests-unmeasured`), peak resident memory against
the resolved `--sort-buffer` (`peak-memory-unmeasured`), throughput at default
settings (`throughput-unmeasured`; the live rows ran at a tuned width), whether any real store returns pages that hide keys
(`non-byte-order-store-silent-miss`), and whether the flag defaults read from
source match the released binaries' help (`help-text-is-release-artifact`; one
linux/amd64 binary's `list --help` was captured, and that agreement remains
unchecked).

### Harness and verifier blockers

- **Normalizing a plain-TSV product does not require a run report.** A report
  beside the file is checked when present. The verifier stages `list-tsv`
  outside the sink, where no report is found; it checks the worker's record
  first and does not compare an attempt whose worker refused or failed to
  count its product.
  [`docs/running.md`](docs/running.md#what-the-normaliser-accepts-and-refuses)
- **The worker's 5 s term grace is shorter than the 15 s after which Swath
  begins a forced exit if its graceful stop has not finished.** A timed-out
  attempt can be killed before its report is written; this is inferred from
  both sources and not observed.
  [`docs/running.md`](docs/running.md#open-harness-interaction-timeouts-and-the-graceful-stop)
- `TMPDIR` is set to the sink so that stdout spill, if any, lands on the output
  disk; what `/tmp` is on a Batch VM was inferred, not checked.
  [`docs/running.md`](docs/running.md#functional-environment-tmpdir-on-the-sink)

### Coverage gaps and benchmark questions

- Groundwork ran nothing through the replay instrument, on GCP Batch, under a
  memory limit or beyond 318 objects; the current releases' rows (section
  above) did, unsigned: on replay, and in five single runs on live S3 at a
  tuned width. Nothing has run with signed requests or on live S3 at the
  default width, and no verifier has produced a verdict.
- The fixtures, buckets and widths that ran were set by the registered rules of
  the screen, the timed stages, and the separately registered scale extension
  and live scale stage (section above).

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand how Swath lists, splits, holds, writes and fails | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the study builds, runs and checks it, and what was observed | [`docs/running.md`](docs/running.md) |
| Inspect the canonical identity and every claim with its evidence | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Read the source derivation behind those claims | [`research/`](research/README.md) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect the pinned release archive and the build facts the harness recomputes | [`build/`](build/) |
| Inspect the build and adapter observations | [`receipts/`](receipts/observations-v0.6.0/) |
| Read the record of its five live-S3 runs | [`../../receipts/swath-live-scale-20261218/`](../../receipts/swath-live-scale-20261218/RECORD.md) |
| Read the record of the retired Java implementation | [`../swath-java/`](../swath-java/README.md) |

## Provenance

This entry has no inherited layer. Its claims come from reading the source at
the public v0.6.0 tag, commit `4428c7c`
([`research/report.md`](research/report.md)); that reading is
**not a run record**. Separately, the release binary was run in local
observations ([`receipts/`](receipts/observations-v0.6.0/)), which some claims
cite as additional evidence. Upstream's measurement documents and the figures
quoted in its code comments were not used as evidence.

## Evidence boundary

`supported` claims rest on source at the tag, some with the local
observations beside it; none is `confirmed`. Confirming takes a committed run
record of this exact build that exercises the claim; the release rows and the
live scale stage's receipts are run records of this build, and no claim has
been checked against them. The local observations show what emulator runs
produced and are not receipts. `unverified` means nobody ran it. Groundwork has
no smoke run against a public bucket (the five live rows are release runs, not
smoke), and there is no verifier verdict and no benchmark for this
implementation.

## Maintainer disclosure

Varve maintains this study and builds Swath. This page is held to the same
rules as every other tool's: findings come from source and committed evidence, the
tool's risks are stated as plainly as its mechanisms, no upstream measurement
is cited as evidence, and any tuning of Swath in a campaign is disclosed
wherever its result appears; where a campaign compares tools, it is matched by
equivalent exploration on the other tools. The live scale stage ran Swath
alone at a tuned width of 2,048 and compares it with nothing. Swath-internal material is not part of this repository: the
public tag is the subject.
