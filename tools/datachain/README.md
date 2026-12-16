# DataChain

[DataChain](https://github.com/datachain-ai/datachain) is a Python data library that lists an S3 bucket as rows handed to Python or as a snapshot in its own SQLite catalog.
Its listing engine reads key ranges in parallel, starting them at folder names, splitting them at computed keys once a listing is long enough, and handing page fetches to child processes.
The study runs upstream's published 0.63.4 wheel unmodified through a small launcher, since the CLI streams no listing with sizes, ETags and times.

> **Study status (2026-09-scale-diagnostics).** This tool's standing in the current release:
> Not in this release: DataChain was added to the study after it was published.
> The release is diagnostic: no attempt in it carries `purpose = measurement`, so
> nothing here is a calibrated benchmark or a ranking. Report and data:
> [`results/2026-09-scale-diagnostics/REPORT.md`](../../results/2026-09-scale-diagnostics/REPORT.md).

## In the current release

The current release contains no DataChain rows: no version ran in it, in any
mode, on any fixture, so the largest fixture attempted is none, and there is no
setup asymmetry to report. Its first scheduled run is a four-cell addendum to
the 2026-12 functional screen on the FourCast fixture
([`docs/running.md`](docs/running.md#the-screen-addendum)), not yet run.

Everything below this section is the groundwork layer: a source derivation of
the 0.63.4 tag and local observations of the built subject.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream DataChain `0.63.4`, unmodified: the PyPI wheel pinned by its SHA-256, whose `datachain/` package was compared byte for byte with the source at tag commit `8b7e923` and found identical (no build attestation was checked, so the wheel is not shown to have been built from that commit), installed with a 144-package dependency closure the study locked by hash (upstream ships none), run unsigned through the study's launcher and adapter. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: both adapter modes ran against a local S3 emulator (321 objects with awkward keys, a 30-key prefix, nine prefixes shaped like options or holding brackets and braces DataChain lists literally, a bucket with TAB and LF keys, `range_listing` on and off; every run unsigned except one signed run of the range-on stream mode) and against the pinned Go replay server serving three generated fixtures of 25,000 to 1,000,000 keys. Nothing ran on AWS S3, at the FourCast rung or on GCP Batch. Release: none (section above). |
| Correctness and verifier | No verifier verdict exists. The local runs' normalised keys equal their populated or fixture keys, less the keys DataChain drops by design; that is agreement on small inputs, not completeness. |
| Smoke observation | Groundwork, one run per cell: on the replay server, under the adapter's invocation, every request the server counted fell in its listing shapes and was answered 2xx. This is a local observation, not study smoke, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists. |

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
| `list-storage-tsv` | `dc.list_storage(uri, versions=False)`: the listing as Python rows, nothing persisted; upstream's listing without persistence. | Groundwork: emulator and replay runs above, `range_listing` on and off. Default mode for plans. Release: none. |
| `read-storage-snapshot` | `dc.read_storage(uri, update=True, versions=False)`: a fresh listing saved as a catalog snapshot; the operation upstream's table that names other listing tools times. | Groundwork: emulator and replay runs above, `range_listing` on and off. Its product is DataChain's SQLite catalog, read back after the run. Release: none. |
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

- Nothing has run on AWS S3, on GCP Batch, at the FourCast rung, under a
  memory limit, or with faults or throttling; no verifier has produced a
  verdict. How FourCast's 670 uneven top-level prefixes divide is not predicted.
- Benchmark eligibility is undecided; the screen addendum is the first step.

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
