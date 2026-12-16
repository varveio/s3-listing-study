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
and local observations of the released binary.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream Swath `0.6.0`, tag commit `4428c7c`, unmodified: the published `swath_linux_amd64.tar.gz`, pinned by its SHA-256, with its checksum, cosign signature and build provenance checked by hand. Run anonymously through this study's adapter. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: the three adapter modes (`list-tsv`, `list-tsv-zst`, `list-dataset`) ran against a local S3 emulator, over a 318-object bucket, an empty and a 30-key prefix, edge keys and a multi-part dataset; nothing ran on AWS S3, on the replay instrument or on GCP Batch. Release: none (section above). |
| Correctness and verifier | No verifier verdict exists. The worker's row count requires Swath's own run report to agree with the product; that report's `complete` flag is not a completeness check. |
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
| JSON Lines, the terminal table | Human- or JSON-readable listings. | Not offered; [`docs/running.md`](docs/running.md#the-three-modes) says why. |
| `--all-versions`, filters, `--seed-from`, bucket output, `swath resume`, `swath du` | Version listings, filtered listings, seeding from a prior listing, writing to a bucket, resuming a dataset run, sizing. | Not exercised in either layer. |
| Tree mode | Folder-by-folder listing, selected by default when the store resolves to Cloudflare R2. | Not exercised in either layer. |

Build, argv, environment and the observation are detailed in
[`docs/running.md`](docs/running.md).

## What we learned

Claim IDs resolve in [`data/claims.json`](data/claims.json). Every finding
here is source-derived from the v0.6.0 tag: it says what the code does under
the stated conditions, no run has observed it, and whether a real store
triggers the risky cases is unverified.

- **A listing can end short and still be reported complete, in named cases.**
  A chain whose initial `After` is empty (on a fresh run, the seed's one-page
  shortcut and the first tile until it splits) is not end-checked, so its
  first non-truncated page ends it; the parser keeps the last `IsTruncated`
  it reads, an empty one reading false; and coverage `complete` records only
  that no `--max-keys` cap stopped the listing, not a completeness
  verification.
  [`Source-derived risks`](docs/mechanism.md#source-derived-risks)
  · `no-end-check-from-scope-start`, `istruncated-last-occurrence-wins`,
  `coverage-complete-is-not-a-check`

- **Some malformed pages can lose keys without an error.** An in-range key
  that follows a page's first key above the range's bound is discarded; a
  result closed early with entries after it can be accepted as short; and
  `KeyCount` is not compared with the entries returned.
  [`Checks on what the server returns`](docs/mechanism.md#checks-on-what-the-server-returns)
  · `nonmonotonic-page-hides-keys`, `trailing-content-after-root-ignored`,
  `keycount-discarded`

- **A request that keeps failing retryably is asked again, not failed.** On
  the range engine and in tree mode an exhausted retryable failure, including
  a 200 whose XML does not parse (an `Error` document among them), is
  re-asked after a 2–60 s backoff while the call's context is live; what ends
  the run then is outside these claims, and the stall watchdog acts only once
  sampled liveness has stayed unchanged for its timeout.
  [`Retries and requeue`](docs/mechanism.md#retries-and-requeue)
  · `requeue-forever`, `unparseable-200-requeued-forever`, `stall-watchdog`

- **Every `swath list` run that writes rows goes through the ordering stage.**
  Text on stdout is reassembled in key order like a dataset, with rows
  buffered up to a reorder budget and spilled to disk beyond it; there is no
  unordered streaming mode, and the budget is an accounting threshold, not a
  resident-memory cap.
  [`Ordering, memory and spill`](docs/mechanism.md#ordering-memory-and-spill)
  · `all-outputs-through-order-stage`, `sort-buffer-default`

- **`--workers` bounds permits for attempts, not the work in flight.** With
  the default adaptive limiter at most `--workers` application attempts hold
  permits; only a classified throttle answer can lower the limit, a decrease
  revokes no permit already held, and `--no-adaptive-limit` removes the shared
  cap altogether.
  [`Concurrency`](docs/mechanism.md#concurrency)
  · `limiter-bounds-attempts`, `limiter-cuts-only-on-throttle`,
  `no-adaptive-limit-is-no-cap`

## Limitations and open questions

### Tool risks (source-derived)

- **Exit status, files and reports can overstate delivery.** A stdout reader
  that closes early leaves Swath exiting 0 with a `stopped` report
  (`stdout-close-exit-0`); `output.text.rows` is credited before the flush, so
  it can differ from rows delivered (`text-rows-counts-buffered`); a failed
  stdout run leaves its rows with nothing marking them incomplete
  (`stdout-partial-on-failure`); a text file or a dataset manifest can be in
  place under a failed exit (`text-file-temp-rename`,
  `manifest-visible-before-sync-failure`); and a failed or forced attempt can
  leave an earlier attempt's report at the requested path
  (`stale-report-at-path`). The local observation saw the first two once.
- **Some checks can be skipped or inconclusive.** A successful seed shortcut
  discards its delimiter branch's error; a continuation after a risky page
  tail can stay unchecked; an end check can accept an end at a young witness;
  a resume whose key's safe start shortens to empty can take the unchecked-end
  path; an entry without `Key` can pass as an empty first key
  (`seed-shortcut-discards-delimiter-error`,
  `token-continuation-may-be-unchecked`, `young-witness-end-accepted`,
  `empty-safe-start-unchecked-end`, `absent-key-empty-string`).
- **Output forms differ on long keys.** A key over 1,024 bytes fails a Parquet
  dataset run, while the text writers append it without a length check
  (`parquet-key-cap-1024`); not observed, because the emulator refused such a
  key.
- **A resumed dataset is not a point-in-time listing.** Recovery's checks are
  local (`resume-not-point-in-time`).
- The full ranked list is on
  [`docs/mechanism.md`](docs/mechanism.md#source-derived-risks).

### Unverified claims

Six propositions are recorded `unverified`: the HTTP attempts per 1,000 keys
of a default run (`request-count-unmeasured`), the requests end checks spend on
a real bucket (`end-check-requests-unmeasured`), peak resident memory against
the resolved `--sort-buffer` (`peak-memory-unmeasured`), throughput
(`throughput-unmeasured`), whether any real store returns pages that hide keys
(`non-byte-order-store-silent-miss`), and whether the flag defaults read from
source match the released binaries' help (`help-text-is-release-artifact`;
the build observation keeps the linux/amd64 binary's `list --help`).

### Harness and verifier blockers

- **The verifier's plain-TSV path does not see the run report, and the
  verifier does not read the worker's refusal.** A `list-tsv` verdict is read
  together with the attempt's recorded `row_count_error`.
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

`supported` claims rest on source at the tag, some with the local
observations beside it; none is `confirmed`, because confirming takes a
committed run record of this exact build and none exists. The local
observations show what emulator runs produced and are not receipts.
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
