# Swath

[Swath](https://github.com/varveio/swath) is a Go command-line tool that lists an S3 bucket and writes the listing in key order as TSV, JSON Lines or a Parquet dataset; it divides the keyspace into key ranges, lists many ranges at once with one `ListObjectsV2` chain each, splits a range at a page boundary when a worker is idle, and reassembles the ranges into one ordered stream.
The study runs upstream's published v0.6.0 release archive unmodified; this is the Go rewrite of Swath, and the earlier Java implementation is kept as a separate, retired record.
Varve, which maintains this study, builds Swath; the same rules apply to it as to every other tool, and the [disclosure](#maintainer-disclosure) at the end of this page says how.

> **Study status (2026-09-scale-diagnostics).** This tool's standing in the current release:
> No rows of this implementation: the release's `swath` rows ran the retired Java implementation, recorded at [`tools/swath-java/`](../swath-java/README.md).
> The release is diagnostic: no attempt in it carries `purpose = measurement`, so
> nothing here is a calibrated benchmark or a ranking. Report and data:
> [`results/2026-09-scale-diagnostics/REPORT.md`](../../results/2026-09-scale-diagnostics/REPORT.md).

## In the current release

> **Historical rows live elsewhere.** Every `swath` row in
> `2026-09-scale-diagnostics` ran a build of the Java implementation of Swath
> (0.2.5-SNAPSHOT to 0.3.2). Those rows, their capsule and everything the
> release says about Swath belong to the retired record at
> [`tools/swath-java/`](../swath-java/README.md), reproduced at the release tag
> `release/2026-09-scale-diagnostics`. Nothing on this page describes them, and
> nothing in them describes this implementation.

The current release contains no rows of Swath v0.6.0. No version of the Go
implementation ran in it, in any mode, on any fixture; the largest fixture
attempted is therefore none, because the capsule did not exist when the
release's campaigns ran. There is no setup asymmetry to report. The harness
tells the two implementations apart by each row's tool slice, not by its tool
id (see [`benchmark/docs/identity.md`](../../benchmark/docs/identity.md)).

Everything below this section is the groundwork layer: one source derivation
and one local observation of the released binary.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream Swath `0.6.0`, tag commit `4428c7c`, unmodified: the published `swath_linux_amd64.tar.gz`, pinned by its SHA-256, with its checksum, cosign signature and build provenance checked by hand. Run anonymously through this study's adapter. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: the three adapter modes (`list-tsv`, `list-tsv-zst`, `list-dataset`) ran once each against a local S3 emulator; nothing ran on AWS S3, on the replay instrument or on GCP Batch. Release: none (section above). |
| Correctness and verifier | No verifier verdict exists. The worker's row count requires Swath's own run report to agree with the product; that report records that no stop occurred, not that every key was found. |
| Smoke observation | Groundwork, one run per mode against LocalStack: a 318-object bucket listed by all three modes to exit 0, with the same 318 normalized rows in each. This is a single local observation, not study smoke, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists for this implementation. |

## How it works

Swath lists with a range engine: a delimiter seed reads the first folder levels
to cut the keyspace into tiles, and each tile is listed by one
`ListObjectsV2` continuation chain. A worker that finishes a page while others
are idle may split its own range at that page boundary; there is no work
stealing. With the default limiter, each HTTP attempt waits for a permit from
an adaptive limit no higher than `--workers` (default 64). Rows pass through one ordering stage that holds ranges
listed ahead of the output up to a memory budget and spills the rest to disk,
then into one sink: TSV or JSON Lines on stdout or in a file, or a Parquet
dataset committed by its manifest. Full account: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `list-tsv` | `swath list … --format tsv -o -`: the ordered listing as TSV on stdout, header line first. | Groundwork: one local observation (318 objects), plus one run whose reader exited early. Default mode for plans. Release: none. |
| `list-tsv-zst` | `swath list … -o NAME.tsv.zst`: the same TSV in one Zstandard file Swath writes. | Groundwork: one local observation. Release: none. |
| `list-dataset` | `swath list … -o DIR`: a sorted Parquet dataset, parts named by a manifest written last. | Groundwork: one local observation. Release: none. |
| JSON Lines, the terminal table | Human- or JSON-readable listings. | Not offered: JSON Lines replaces bytes that are not valid UTF-8, so it is not key-exact. |
| `--all-versions`, filters, `--seed-from`, bucket output, `swath resume`, `swath du` | Version listings, filtered listings, seeding from a prior listing, writing to a bucket, resuming a dataset run, sizing. | Not exercised in either layer. |
| Tree mode (the Cloudflare R2 default) | Folder-by-folder listing for stores that do not list in byte order. | Not exercised in either layer. |

Build, argv, environment and the observation are detailed in
[`docs/running.md`](docs/running.md).

## What we learned

Claim IDs resolve in [`data/claims.json`](data/claims.json). Every finding
here is source-derived from the v0.6.0 tag: it describes what the code does
under the stated conditions, and no run has observed it.

- **Swath's `complete` flag is not a completeness check, and the scope's first
  chain takes the store's word for where it ends.** For the range engine the
  run report and manifest say `complete` on any run that returns without an
  error; the end check that guards a short page does not cover a chain that
  starts at the scope's beginning, so a store that ends that chain early
  would produce a short listing reported complete with exit 0.
  [`Source-derived risks`](docs/mechanism.md#source-derived-risks)
  · `coverage-complete-is-not-a-check`, `no-end-check-from-scope-start`

- **A page that keeps failing does not fail the run on its own.** After nine
  attempts a transiently failing request, including a 200 whose body does not
  parse, is asked again after a 2–60 s backoff for as long as the run lives;
  the stall watchdog, a deadline or a signal ends it, and the watchdog fires
  only once nothing else in the run is progressing.
  [`Requests, retries and guards`](docs/mechanism.md#requests-retries-and-guards)
  · `requeue-forever`, `unparseable-200-requeued-forever`

- **Every `swath list` output that writes rows goes through the ordering stage; there is no
  unordered streaming mode.** TSV on stdout is reassembled in key order like a
  dataset, so each listing is subject to the reorder budget, to spill when the
  budget fills, and to output that follows the leftmost unfinished range; the
  dry-run commands (`swath du`, `swath diag count`) are the exception.
  [`Architecture in one pass`](docs/mechanism.md#architecture-in-one-pass)
  · `all-outputs-through-order-stage`

- **`--workers` is an upper bound on attempts in flight, lowered only by
  throttling.** With the default limiter each HTTP attempt, retries and probes
  included, waits for a permit under a limit that starts at `--workers` and
  never exceeds it. Throttle answers (429, 503 or the `SlowDown` family) lower
  it, and only once they make up at least 15 % of a recent window; slow answers
  and timeouts stop it growing but do not lower it.
  [`Concurrency`](docs/mechanism.md#concurrency)
  · `limiter-bounds-attempts`, `limiter-cuts-only-on-throttle`

- **Swath spends requests of its own beyond one per 1,000 keys.** On a scope
  larger than one page, a fresh run fetches the scope's first data page in the
  seed and then discards it; and a range whose last page stops short of its
  upper bound, in a chain that started after a key, is checked by a ladder of
  one-key requests unless a confirmed claim below it or a ladder in flight
  covers it. The total per key has not been measured.
  [`Swath's own costs`](docs/mechanism.md#swaths-own-costs)
  · `end-check-healthy-cost`, `seed-first-page-shortcut`

## Limitations and open questions

### Tool risks (source-derived)

- **Exit 0 does not by itself mean a delivered listing.** A stdout reader that
  closes early leaves Swath exiting 0 with a `stopped` report
  (`stdout-close-exit-0`), and `output.text.rows` counts rows handed to the
  writer, not rows delivered (`text-rows-counts-buffered`); the local
  observation saw both. A failed stdout run leaves its rows with nothing
  marking them incomplete (`stdout-partial-on-failure`).
- **Output forms disagree on unusual keys.** A key over 1,024 bytes fails a
  Parquet dataset run but not text output (`parquet-key-cap-1024`); neither
  case was observed, because the emulator could not hold such a key.
- **Tree mode has fixed staging limits.** One folder over 64 MiB of staging,
  or all folders being read over 256 MiB, stops the run, with no flag to raise
  them (`tree-staging-limits`).
- **A resumed dataset is not a point-in-time listing.** Retained parts and
  replayed spill are not re-checked against the bucket
  (`resume-not-point-in-time`).
- The reorder budget bounds neither resident memory nor disk, and the
  remaining ranked risks are on
  [`docs/mechanism.md`](docs/mechanism.md#source-derived-risks).

### Unverified claims

Eight propositions need a run and are recorded `unverified`: the request count
per 1,000 keys (`request-count-unmeasured`), end-check requests in a healthy
run (`end-check-requests-unmeasured`), peak memory against the reorder budget
(`peak-memory-unmeasured`), throughput (`throughput-unmeasured`), HTTP/2
connection sharing on a compatible endpoint
(`http2-connection-sharing-unmeasured`), silent misses on a store that does
not list in byte order and is not detected as R2
(`non-byte-order-store-silent-miss`), budget undercounting when rows pin their
page's parse memory (`arena-pinning-undercount`), and the object count at which
a tree-mode folder reaches its staging limit (`tree-folder-object-capacity`).

### Harness and verifier blockers

- **The verifier's text path does not see the run report.** For the two text
  modes the report check lives in the worker's row count, not in the
  verifier's normalization; the dataset mode's normalization reads it.
  [`docs/running.md`](docs/running.md#what-the-normaliser-accepts-and-refuses)
- **The worker's 5 s term grace is shorter than Swath's graceful stop.** A
  timed-out attempt may be killed before its report is written; this is
  inferred from both sources and not observed.
  [`docs/running.md`](docs/running.md#open-harness-interaction-timeouts-and-the-graceful-stop)
- `TMPDIR` is set to the sink so that stdout spill lands on the output disk;
  what `/tmp` is on a Batch VM was inferred, not checked.
  [`docs/running.md`](docs/running.md#functional-environment-tmpdir-on-the-sink)

### Coverage gaps and benchmark questions

- Nothing has run on AWS S3, through the replay instrument, on GCP Batch, with
  signed requests, under a memory limit, or beyond 318 objects; no verifier
  has produced a verdict.
- Benchmark eligibility is undecided. Which fixtures and `--workers` settings
  a campaign would use, and the setup effort to match on other tools, are
  plan decisions not yet made.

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
| Read the record of the retired Java implementation | [`../swath-java/`](../swath-java/README.md) |

## Provenance

This capsule was written directly in its current shape and has no inherited
layer. Its claims come from a blind source reading of the v0.6.0 tag at
commit `4428c7c` ([`research/report.md`](research/report.md)), made without
reading the retired Java capsule's pages, and that reading is
**not a run record**. Its executable half (adapter, build recipe, observations) was
written against the released binary, and a few claims cite the resulting
observation as evidence. Upstream's own documentation was read for mechanism;
upstream's measurement documents and the figures quoted in its code comments
were not used as evidence.

## Evidence boundary

`supported` claims rest on source at the tag, sometimes with documentation or
the local observation beside it; none is `confirmed`, because confirming takes
a committed run record of this exact build and none exists. The local
observation shows what one emulator run produced and is not a receipt.
`unverified` means nobody ran it. There is no smoke run against a public
bucket, no verifier verdict and no benchmark for this implementation.

## Maintainer disclosure

Varve maintains this study and builds Swath. This page is held to the same
rules as every other tool's: findings come from source and committed evidence, the
tool's risks are stated as plainly as its mechanisms, no upstream measurement
is cited as evidence, and any tuning of Swath in a campaign is disclosed
wherever its result appears and matched by equivalent exploration on the
other tools. Swath-internal material is not part of this repository: the
public tag is the subject.
