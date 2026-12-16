# Swath

[Swath](https://github.com/varveio/swath) is a Go command-line tool that lists an S3 bucket and writes the listing in key order as TSV, JSON Lines or a Parquet dataset; its range engine can list several key ranges concurrently, each with its own `ListObjectsV2` continuation chain, may split a range at a page boundary when scheduling conditions permit, and reassembles the ranges into one ordered stream.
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
> (0.2.5-SNAPSHOT to 0.3.2). Those rows, the study's entry for them and everything the
> release says about Swath belong to the retired record at
> [`tools/swath-java/`](../swath-java/README.md), reproduced at the release tag
> `release/2026-09-scale-diagnostics`. Nothing on this page describes them, and
> nothing in them describes this implementation.

The current release contains no rows of Swath v0.6.0. No version of the Go
implementation ran in it, in any mode, on any fixture; the largest fixture
attempted is therefore none, because this entry did not exist when the
release's campaigns ran. There is no setup asymmetry to report. The harness
tells the two implementations apart by each row's tool slice, not by its tool
id (see [`benchmark/docs/identity.md`](../../benchmark/docs/identity.md)).

Everything below this section is the groundwork layer: one source derivation
and local observations of the released binary.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream Swath `0.6.0`, tag commit `4428c7c`, unmodified: the published `swath_linux_amd64.tar.gz`, pinned by its SHA-256, with its checksum, cosign signature and build provenance checked by hand. Run anonymously through this study's adapter. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: the three adapter modes (`list-tsv`, `list-tsv-zst`, `list-dataset`) ran against a local S3 emulator over a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a key holding a TAB and prefixes spelled like the normaliser's options, and against a stub endpoint serving chosen timestamps (times in the UTC years 0000, 0001, 0987 and 2026 accepted identically in all three modes; times the binary wrote as years -0001 and 10000 after offset conversion refused, since the contract's four-digit year can represent 0000 to 9999); one `list-dataset` run added `--part-max-rows 100`, which the adapter does not set, to get three parts. Nothing ran on AWS S3, on the replay instrument or on GCP Batch. Release: none (section above). |
| Correctness and verifier | No verifier verdict exists. The worker's row count requires Swath's own run report to agree with the product; that report's `complete` flag is not a completeness check. |
| Smoke observation | Groundwork, one run per mode against LocalStack: a 318-object bucket listed by all three modes to exit 0, with the same 318 normalized rows in each. This is a single local observation, not study smoke, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists for this implementation. |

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
| `list-tsv` | `swath list … --format tsv -o -`: the ordered listing as TSV on stdout, header line first. | Groundwork: a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a TAB key and option-shaped prefixes on a local emulator, and year-boundary timestamps from a stub endpoint, plus one run whose reader exited early. Default mode for plans. Release: none. |
| `list-tsv-zst` | `swath list … -o NAME.tsv.zst`: the same TSV in one Zstandard file Swath writes. | Groundwork: a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a TAB key and option-shaped prefixes on a local emulator, and year-boundary timestamps from a stub endpoint. Release: none. |
| `list-dataset` | `swath list … -o DIR`: a sorted Parquet dataset, which its manifest commits after the parts are published. | Groundwork: a 318-object bucket, an empty and a 30-key prefix, a `-a/` prefix, a TAB key and option-shaped prefixes on a local emulator, and year-boundary timestamps from a stub endpoint, and one three-part dataset obtained by adding `--part-max-rows 100`, which the adapter does not set. Release: none. |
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
the resolved `--sort-buffer` (`peak-memory-unmeasured`), throughput
(`throughput-unmeasured`), whether any real store returns pages that hide keys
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

This entry has no inherited layer. Its claims come from reading the source at
the public v0.6.0 tag, commit `4428c7c`
([`research/report.md`](research/report.md)); that reading is
**not a run record**. Separately, the release binary was run in local
observations ([`receipts/`](receipts/observations-v0.6.0/)), which some claims
cite as additional evidence. Upstream's measurement documents and the figures
quoted in its code comments were not used as evidence.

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
