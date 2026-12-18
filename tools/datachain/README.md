# DataChain

[DataChain](https://github.com/datachain-ai/datachain) is a Python data library that lists an S3 bucket as rows handed to Python or as a snapshot in its own SQLite catalog.
Its listing engine reads key ranges in parallel, starting them at folder names, splitting them at computed keys once a listing is long enough, and handing page fetches to child processes.
The study runs upstream's published 0.63.4 wheel unmodified through a small launcher, since the CLI streams no listing with sizes, ETags and times.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed every fixture it entered with the expected count, to the blockchain fixture (143,008,665 of its 143,008,674 staged keys, without the nine ending in a slash), and ran in both timed stages.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md),
[`2026-12-nara-timed`](../../results/2026-12-nara-timed/REPORT.md),
[`2026-12-blockchain-diagnostics`](../../results/2026-12-blockchain-diagnostics/REPORT.md)
and
[`2026-12-scale-extension`](../../results/2026-12-scale-extension/REPORT.md).
DataChain ran as version 0.63.4 in two adapter modes, `list-storage-tsv` and
`read-storage-snapshot`, with `range_listing` on (its default) and, on FourCast
only, off, through the study's launcher. The two modes are different products
and are not pooled.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `list-storage-tsv`, range_listing off | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `datachain.8a6158b9732b.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `list-storage-tsv`, range_listing on | diagnostic | completed, 4,081,170 / 4,081,170 | `INSUFFICIENT_EVIDENCE` | `datachain.74de785c6be6.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `read-storage-snapshot`, range_listing off | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `datachain.88763da0ac6b.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `read-storage-snapshot`, range_listing on | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `datachain.c1e2e04545e5.s1` | `2026-12-functional-screen` |
| NARA | 2 | `list-storage-tsv`, range_listing on | diagnostic | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `datachain.6ea4a3a203a0.s1` | `2026-12-functional-screen` |
| NARA | 2 | `read-storage-snapshot`, range_listing on | diagnostic | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `datachain.bb91f1c3ef51.s1` | `2026-12-functional-screen` |
| NARA | 8 | `list-storage-tsv`, range_listing on | canary | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `datachain.2e5114becfc9.s1` | `2026-12-nara-timed` |
| NARA | 8 | `list-storage-tsv`, range_listing on | diagnostic | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `datachain.2e5114becfc9.s2`, `datachain.6a295c4cbc3a.s1`, `datachain.c2cebc5b6ac1.s1` | `2026-12-nara-timed` |
| NARA | 8 | `list-storage-tsv`, range_listing on | measurement | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `datachain.49c913ada219.s1`, `datachain.49c913ada219.s2`, `datachain.49c913ada219.s3` | `2026-12-nara-timed` |
| flat | 2 | `list-storage-tsv`, range_listing on | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `datachain.d2bece0e8879.s1` | `2026-12-functional-screen` |
| flat | 2 | `read-storage-snapshot`, range_listing on | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `datachain.176b440bae8c.s1` | `2026-12-functional-screen` |
| NBM | 8 | `list-storage-tsv`, range_listing on | diagnostic | completed, 66,405,936 / 66,405,936 | `CAPACITY_FAILED` | `datachain.43e98ba5f0de.s1` | `2026-12-scale-extension` |
| blockchain | 8 | `list-storage-tsv`, range_listing on | diagnostic | completed, 143,008,665 / 143,008,665 | `TIMING_VALID` | `datachain.10812c7a2aee.s1`, `datachain.741c9dbedbd5.s1` | `2026-12-blockchain-diagnostics` |
| blockchain | 8 | `list-storage-tsv`, range_listing on | measurement | completed, 143,008,665 / 143,008,665 | `TIMING_VALID` | `datachain.0b8ab8d7ebf6.s1` | `2026-12-blockchain-diagnostics` |

One table row groups the attempts that share a fixture, configuration, purpose,
outcome and grade; each attempt's role (rung, control, revisit, instrument
qualification, calibration arm or measurement block) is in its release's report.
"a / b" is the row count against the expected count (the fixture's staged count
less the keys this tool leaves out, below), not key-by-key verification.
A timing grade describes how the replay instrument delivered its latency
treatment, not whether the tool succeeded
([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment));
"—" marks a row with none. Each subject's memory ceiling was 8 GiB in the screen
and its live stage (2 GiB on the screen's serial-cohort box) and 16 GiB in the
timed stages and the scale extension.

Largest fixture attempted: blockchain, 143,008,674 staged keys, in the blockchain
stage, where all three attempts completed with the expected count, 143,008,665
(the staged keys less nine). That stage ran one of its three registered
measurement blocks, so no elapsed-time result is published for DataChain
([blockchain report](../../results/2026-12-blockchain-diagnostics/REPORT.md#what-this-release-is)).
In the screen its `range_listing on` configurations passed every rung and were
set aside at the selection's first preference, all five contract fields
([the selection](../../results/2026-12-functional-screen/REPORT.md#the-selection));
the `range_listing off` cells were a first-rung diagnostic of that knob
([outcome matrix](../../results/2026-12-functional-screen/REPORT.md#outcome-matrix)).
The scale extension ran `list-storage-tsv` once on the NBM fixture, 66,405,936
staged keys, where it completed with the staged count; the gate graded it
`CAPACITY_FAILED` (its one structure probe overran), and the report infers no
cause
([scale extension](../../results/2026-12-scale-extension/REPORT.md#the-grades)).

DataChain returns four contract fields, without storage class, and produces no
row for a key ending in a slash, so its expected count is the fixture's staged
count less those keys: four on NARA (13,540,306) and nine on blockchain
(143,008,665). Its child processes follow the subject's vCPUs: at most two in
the screen
([configurations and setup](../../results/2026-12-functional-screen/REPORT.md#configurations-and-setup)).

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream DataChain `0.63.4`, unmodified: the PyPI wheel pinned by its SHA-256, whose `datachain/` package was compared byte for byte with the source at tag commit `8b7e923` and found identical (no build attestation was checked, so the wheel is not shown to have been built from that commit), installed with a 144-package dependency closure the study locked by hash (upstream ships none), run unsigned through the study's launcher and adapter. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: both adapter modes ran against a local S3 emulator (321 objects with awkward keys, a 30-key prefix, nine prefixes shaped like options or holding brackets and braces DataChain lists literally, a bucket with TAB and LF keys, `range_listing` on and off; every run unsigned except one signed run of the range-on stream mode) and against the pinned Go replay server serving three generated fixtures of 25,000 to 1,000,000 keys. In groundwork nothing ran on AWS S3, at the FourCast rung or on GCP Batch. Release: the current releases' rows (section above). |
| Correctness and verifier | No verifier verdict exists. The local runs' normalised keys equal their populated or fixture keys, less the keys DataChain drops by design; that is agreement on small inputs, not completeness. |
| Smoke observation | Groundwork, one run per cell: on the replay server, under the adapter's invocation, every request the server counted fell in its listing shapes and was answered 2xx. This is a local observation, not study smoke, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists. Of its current release rows (section above), three NARA-stage rows and one blockchain-stage row have purpose `measurement`, one NARA-stage row (`datachain.2e5114becfc9.s1`) has purpose `canary`, and the rest are diagnostics; every one sits in a diagnostic release whose ceiling permits no wall-time comparison. |

## How it works

`dc.list_storage()` iterates a listing and saves nothing; `dc.read_storage()`
writes the same listing into a SQLite snapshot in DataChain's catalog. Both
use one engine: it reads key ranges with `StartAfter` and continuation tokens,
seeds ranges from one `Delimiter=/` request after the first page, splits a
range at computed keys after its pages arrive, and, past 10,000 rows, can hand
page fetches to up to `min(8, usable CPUs)` child processes. With the study's
`versions=False` every request is `ListObjectsV2`. `DATACHAIN_RANGE_LISTING=0`
turns the engine into one continuation chain. Full account:
[`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `list-storage-tsv` | `dc.list_storage(uri, versions=False)`: the listing as Python rows, nothing persisted; upstream's listing without persistence. | Groundwork: emulator and replay runs above, `range_listing` on and off. Default mode for plans. Release: rows in the section above. |
| `read-storage-snapshot` | `dc.read_storage(uri, update=True, versions=False)`: a fresh listing saved as a catalog snapshot; the operation upstream's table that names other listing tools times. | Groundwork: emulator and replay runs above, `range_listing` on and off. Its product is DataChain's SQLite catalog, read back after the run. Release: rows in the section above. |
| Default `versions=True`, `versions="all"` | Version-aware listings. | Not offered: the replay server refuses the versioning probe (observed once). |
| CLI `ls`, `find`, `index` | Names, sizes and types per level or tree; saving a snapshot. | Not exercised; [`docs/running.md`](docs/running.md#why-a-launcher) says why. |

Build, argv, environment, the knob and the observations are detailed in
[`docs/running.md`](docs/running.md).

## What we learned

Claim IDs resolve in [`data/claims.json`](data/claims.json). Findings are
source-derived from the 0.63.4 tag unless marked as observed; observations are
local runs, not run records.

- **Keys ending in `/` and keys starting with `/` produce no row, whatever
  their size.** Upstream's code treats the first as folder markers; an object
  with that name and a body is dropped the same way. Observed: both modes
  dropped exactly five such keys, four of them holding bytes (two of those
  four end in `/`), and printed nothing about them.
  [`Output`](docs/mechanism.md#output) · `drops-slash-keys`
- **With `versions=False` the listing sends only `ListObjectsV2`; the default
  sends a versioning probe first on an ordinary S3 bucket** (not on a
  `--x-s3` directory bucket or an R2 endpoint). `versions=False` also skips
  version enumeration and leaves version ids out, with the same range engine.
  Observed on the Go replay server: every
  request the server counted under the adapter's invocation was a listing
  request answered 2xx, and the default's
  `GetBucketVersioning` was answered with a 4xx error and ended the listing.
  [`Which list API`](docs/mechanism.md#which-list-api) ·
  `versions-false-listobjectsv2`, `default-versions-probe`,
  `replay-requests-by-shape`
- **Whether a listing splits depends on its length and keys, and its width on
  the visible CPUs.** There is no width setting: one documented switch turns
  splitting off, and with it on the engine's limits (64 or 16 range workers,
  `min(8, usable CPUs)` child processes) follow the CPUs the process may use.
  Observed: splitting engaged on 25,000-key fixtures, and child processes
  started on single-folder fixtures.
  [`Concurrency`](docs/mechanism.md#concurrency) · `max-ranges`,
  `child-process-maximum`, `split-conditions`, `child-start-condition`
- **A bounded range's last page can read into the next range.** Those keys
  make no rows, so requests and returned objects can exceed one page per 1,000
  keys. Observed on the replay server's generated fixtures for every range-on
  run; how much, if at all, on FourCast is unknown.
  [`Checks on what the server returns`](docs/mechanism.md#checks-on-what-the-server-returns)
  · `over-read`
- **The engine's guards detect symptoms under conditions; none certifies a
  complete listing.** A range boundary is checked only once both neighbouring
  ranges have reported on it.
  [`Checks on what the server returns`](docs/mechanism.md#checks-on-what-the-server-returns)
  · `guards-detect-symptoms`

## Limitations and open questions

### Tool risks (source-derived)

- Slash-ended and slash-started keys are absent from both products
  (`drops-slash-keys`); a plan must declare them as an exclusion when its
  fixture holds any.
- An interrupted listing leaves no resumable state (`recovery-none`); what a
  `read_storage` snapshot looks like after an interruption was not derived.
- Retry and timeout behaviour is botocore's and s3fs's under DataChain's
  defaults (`retry-defaults`, `retry-precedence`, `s3fs-timeouts`); none was
  exercised.

### Unverified claims

Memory at any size that matters (`memory-unverified`), listing rate
(`throughput-unverified`), and completeness at scale with splitting and child
processes engaged (`completeness-at-scale-unverified`).

### Harness and verifier blockers

- `read-storage-snapshot` publishes a SQLite catalog, a product class of its
  own (`sqlite`): its rows are compared only after the normaliser reads them
  back, and it is never pooled with a text or Parquet product.
  [`docs/running.md`](docs/running.md#the-two-modes)
- The worker cannot set a listing width for this tool; with splitting on, the
  subject's vCPU allocation sets the engine's limits, and the addendum holds it
  at 2 in both cohorts.
  [`docs/running.md`](docs/running.md#the-knob-range_listing)

### Coverage gaps and benchmark questions

- Groundwork ran nothing on GCP Batch, at the FourCast rung or under a memory
  limit; the current releases' rows (section above) did, on replay only.
  Nothing has run on AWS S3 or with faults or throttling, and no verifier has
  produced a verdict. How FourCast's 670 uneven top-level prefixes divide is
  not predicted.
- The screen addendum ran, and DataChain went on to the later rungs, both timed
  stages and the separately registered scale extension (section above).

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand how DataChain lists, splits, delivers and fails | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the study builds and runs it, what the normaliser accepts, and what was observed | [`docs/running.md`](docs/running.md) |
| Inspect the canonical identity and every claim with its evidence | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Read the source derivation behind those claims | [`research/`](research/README.md) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect the pinned wheel, the dependency lock, the launcher and the build facts | [`build/`](build/) |
| Inspect the build, emulator and replay observations | [`receipts/`](receipts/observations-0.63.4/) |

## Provenance

This entry has no inherited layer. Its claims come from reading the source at
the public 0.63.4 tag, commit `8b7e923`, and the pinned dependencies
([`research/report.md`](research/report.md)); that reading is
**not a run record**. Separately, the built subject was run in local
observations ([`receipts/`](receipts/observations-0.63.4/)), which some claims
cite as additional evidence. Upstream's published comparisons, including those
that name Swath, are recorded in the report as dated upstream claims and are
not used as evidence. Varve maintains this study and builds Swath; that gives
neither tool a different evidence standard.

## Evidence boundary

`supported` claims rest on source at the tag, some with the local
observations beside them; none is `confirmed`, because confirming takes a
committed run record of this exact build and none exists. The local
observations show what emulator and replay-server runs produced and are not
receipts. `unverified` means nobody ran it. There is no smoke run against a
public bucket, no verifier verdict and no benchmark.
