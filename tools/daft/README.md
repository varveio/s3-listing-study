# Daft

[Daft](https://github.com/Eventual-Inc/Daft) is a data engine whose public metadata API, `daft.from_glob_path`, lists an S3 bucket as a DataFrame of object paths and sizes without reading object contents; its walk lists each directory with `/` as delimiter in a task of its own, falls back to one flat page chain for any subtree with too many sub-directories, and filters out folder markers and Spark-style marker files.
The study runs upstream's published v0.7.26 wheel unmodified, through a small launcher of the study's own that calls that API and writes its rows as JSON Lines; Daft's analytics and data readers are a different workload and are not exercised.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed every fixture it entered with the expected count, to the 13.9M-key flat fixture, and ran the NARA timed stage at width 8.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md)
and [`2026-12-nara-timed`](../../results/2026-12-nara-timed/REPORT.md). Daft ran
as version 0.7.26 in one adapter mode, `glob-jsonl`, at widths 8 (default) and
32, through the study's launcher.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `glob-jsonl` c8 | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `daft.b27d791aa664.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `glob-jsonl` c32 | diagnostic | completed, 4,081,170 / 4,081,170 | `PRESSURE_DEGRADED` | `daft.43c7f5bcbb73.s1`, `daft.8cd9a8cf1645.s1` | `2026-12-functional-screen` |
| NARA | 2 | `glob-jsonl` c8 | diagnostic | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `daft.0f81b7ab0de8.s1` | `2026-12-functional-screen` |
| NARA | 2 | `glob-jsonl` c32 | diagnostic | completed, 13,540,306 / 13,540,306 | `PRESSURE_DEGRADED` | `daft.0027edd13866.s1`, `daft.cf8aa18d47b9.s1` | `2026-12-functional-screen` |
| NARA | 8 | `glob-jsonl` c8 | diagnostic | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `daft.5699d89d3f5d.s1`, `daft.5c7a4eed8e64.s1`, `daft.73b32c7b5afc.s1` | `2026-12-nara-timed` |
| NARA | 8 | `glob-jsonl` c8 | measurement | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `daft.2517619b61a1.s1`, `daft.2517619b61a1.s2`, `daft.2517619b61a1.s3` | `2026-12-nara-timed` |
| flat | 2 | `glob-jsonl` c8 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `daft.f92a0a6ac942.s1` | `2026-12-functional-screen` |
| flat | 2 | `glob-jsonl` c32 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `daft.6d8ed0a5ba35.s1` | `2026-12-functional-screen` |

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

Largest fixture attempted: flat, 13,868,442 staged keys, in the screen; NARA in
the timed stage. Daft did not reach the blockchain fixture: the selection set
both widths aside at its first preference, all five contract fields, so neither
ran the post-selection diagnostic
([the selection](../../results/2026-12-functional-screen/REPORT.md#the-selection)),
and the blockchain stage's rule, applied to the NARA stage's data, advanced two
other tools
([blockchain report](../../results/2026-12-blockchain-diagnostics/REPORT.md#who-is-behind-this)).

Daft returns key and size only, and omits directory markers by design, so its
NARA expected count is the fixture's 13,540,310 staged keys less four markers,
13,540,306. On two subject vCPUs its request permits were 16 at width 8 and 64
at width 32
([configurations and setup](../../results/2026-12-functional-screen/REPORT.md#configurations-and-setup)).

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream Daft `0.7.26`, tag commit `aad22b9`, unmodified: the official PyPI wheel for manylinux x86_64, pinned by its SHA-256, its PyPI publish attestation checked by hand, with a hash-locked closure of four Python packages the study resolved. Run on the native runner through the study's launcher, anonymously by default. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: the one mode, `glob-jsonl`, against LocalStack (a 337-object bucket of awkward keys unsigned, signed and at two widths; scoped prefixes; 1,100 top-level prefixes; a missing bucket; `a//b`, `/lead` and U+0001 keys), against a request-recording stub (option-shaped prefixes) and against the study's Go replay server on six small fixtures with no network route out. In groundwork nothing ran on AWS S3 or GCP Batch. Release: the current releases' rows (section above). |
| Correctness and verifier | No verifier verdict exists. On every local fixture that completed, the normalised rows equalled the keys written less the objects Daft's glob filter names. |
| Smoke observation | Groundwork, one run per case: on the Go replay server a 32,000-key tree fixture listed to 32,000 rows with 111 delimiter requests and 10 plain pages, all answered 2xx. A single local observation, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists for this tool. Of its current release rows (section above), three NARA-stage rows have purpose `measurement` and the rest are diagnostics; every one sits in a diagnostic release whose ceiling permits no wall-time comparison. |

## How it works

`s3://bucket/**` starts at the root: each directory is listed with
`delimiter=/` by its own task and buffered whole, and every common prefix found
becomes a new task. A directory with more sub-directories than 1,024 divided by
its accumulated fan-out is instead listed as one flat, serial page chain over its
whole subtree. Concurrent requests are capped by `max_connections` per IO thread
times `min(8, CPUs)` threads. Every emitted path is kept in memory until the
listing ends. Rows carry a path and a size only. Full account:
[`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `glob-jsonl` | `daft.from_glob_path("s3://<bucket>/<prefix>**")` drained with `iter_rows`: the metadata of every object the glob matches. | Groundwork: LocalStack and Go replay observations above, unsigned and signed, widths 1 to 32. Default mode for plans. Release: rows in the section above. |
| Arrow or Parquet export (`to_arrow_iter`) | The same rows as Arrow batches. | Not offered; a separate later mode. |
| Other readers, the Ray runner, the private `io_glob` binding | Data reading, distributed execution, an internal entry point. | Not exercised in either layer. |

Build, launcher, argv and the observations are detailed in
[`docs/running.md`](docs/running.md).

## What we learned

Claim IDs resolve in [`data/claims.json`](data/claims.json).

- **Two of the five fields, and a filtered inventory.** Rows carry key and size
  only, and the glob drops zero-byte `/` keys and Spark/Databricks marker names
  such as `_SUCCESS` and `*.crc`, in any case; observed on 337 objects, ten
  absent, all others intact.
  [`Output`](docs/mechanism.md#output)
  · `two-of-five-fields`, `glob-filters-markers`

- **A repeated or leading slash can stop a listing from ending.** By source, a
  directory whose only child prefix is `a//`, or a root whose only one is `/`,
  is re-listed with no exit in the cited code. Observed: one-key buckets holding
  `a//b` and `/lead` wrote no row before the observer's 60-second timeout, on
  LocalStack and on the replay server, where the server had counted over 1,500
  delimiter requests for each by then.
  [`Source-derived risks`](docs/mechanism.md#source-derived-risks)
  · `repeated-prefix-cycle`, `leading-slash-cycle`

- **Daft lists a missing bucket as empty, without an error.** A not-found
  answer is logged and dropped rather than failing the scan, observed on
  LocalStack and on the replay server; the study's launcher counts that warning
  and fails the run. A prefix with no entries on any listing page is reported
  the same way unless an object sits at the exact key without the slash, in
  which case it drains to zero rows with no `File not found` warning, only
  Daft's separate `No matching file found by glob paths` warning.
  [`Errors`](docs/mechanism.md#errors)
  · `missing-bucket-lists-empty`, `notfound-dropped-other-errors-fail`

- **On the replay instrument its completed whole-bucket listings were all
  listing requests, mostly delimited.** In those runs, unsigned and signed,
  every request the server counted had a listing shape and a 2xx status, and a
  model of the walk from source matched the counts on three fixtures; each
  directory listing is a delimiter request, which the server prices at its
  structure deadline. Two other runs each drew one request with no recorded
  listing shape, answered 4xx: a prefix holding no keys, where source and a
  request-recording stub identify it as the HEAD of the exact key, and a bucket
  the server does not serve, where the meters record nothing more.
  [`The local observations`](docs/running.md#the-local-observations)
  · `replay-request-shapes`, `walk-model-matches-replay`

- **`max_connections` is per IO thread.** The request ceiling is that value
  times `min(8, CPUs)`, so the default of 8 is 16 permits on two CPUs and 64 on
  eight or more.
  [`Concurrency, retries and credentials`](docs/mechanism.md#concurrency-retries-and-credentials)
  · `max-connections-per-io-thread`

## Limitations and open questions

### Tool risks (source-derived)

- **Memory grows with the listing**: every distinct emitted path is retained
  until the end, and a flat namespace is buffered whole before its first row
  (`seen-paths-retained`, `flat-namespace-buffered`).
- **Endpoint-dependent failures**: with no `EncodingType`, a U+0001 key failed
  the listing on LocalStack and listed on the replay server
  (`xml-invalid-key-endpoint-dependent`); a prefix holding no keys fails on the
  replay server, which refuses the request that follows the empty page
  (`empty-prefix-fails-on-replay`).
- **Defaults with known risks**: adaptive retry, whose resolved SDK limiter has
  a defect under throttling (`adaptive-limiter-defect-risk`); telemetry on
  import and on each query unless opted out, which the launcher does
  (`telemetry-on-import-and-query`); `results_buffer_size` accepted and ignored
  (`results-buffer-size-ignored`).
- The full ranked list is on
  [`docs/mechanism.md`](docs/mechanism.md#source-derived-risks).

### Unverified claims

Four propositions are `unverified`: throughput (`throughput-unmeasured`), peak
memory (`peak-memory-unmeasured`), achieved concurrency
(`achieved-concurrency-unmeasured`), and behaviour against AWS S3
(`aws-s3-unexercised`), on which the missing-bucket, slash and U+0001 outcomes
depend.

### Harness and verifier blockers

- No completeness check: the normaliser refuses malformed products and the
  harness compares counts; a listing can match a count and still differ in
  content. [`docs/running.md`](docs/running.md#what-the-normaliser-accepts-and-refuses)
- The check that rows name the requested bucket is the launcher's, because the
  normaliser is not handed the bucket.

### Coverage gaps and benchmark questions

- Groundwork ran nothing on GCP Batch, under a memory limit or beyond 32,000
  objects; the current releases' rows (section above) did, on replay only.
  Nothing has run on AWS S3, and no verifier has produced a verdict.
- The FourCast screen addendum (`glob-jsonl` at widths 8 and 32) ran, and both
  widths went on to the later rungs (section above).

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand how Daft lists, fans out, holds, emits and fails | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the study builds, runs and checks it, and what was observed | [`docs/running.md`](docs/running.md) |
| Inspect the canonical identity and every claim with its evidence in `data/` | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Read the source reading and the plan that preceded the integration | [`research/report.md`](research/report.md), [`research/onboarding.md`](research/onboarding.md) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect the pinned wheel, the lock, the launcher and the build facts in `build/` | [`build/`](build/) |
| Inspect the build, emulator, replay and fixture observations in `receipts/` | [`receipts/`](receipts/observations-v0.7.26/) |

## Provenance

This entry has no inherited layer. Its claims come from reading the source at
the public v0.7.26 tag, commit `aad22b9`
([`research/report.md`](research/report.md)); that reading is
**not a run record**. Separately, the released wheel was built and run in local
observations ([`receipts/`](receipts/observations-v0.7.26/)), which some claims
cite as additional evidence. Upstream's published comparisons and the public
reports about Daft that the source report discusses were not used as evidence.
Varve, which maintains this study, builds Swath, one of the tools Daft is
screened beside; the same rules apply to both.

## Evidence boundary

`supported` claims rest on source at the tag, some with the local observations
beside it; none is `confirmed`, because confirming takes a committed run record
of this exact build and none exists. The local observations show what emulator
and local replay runs produced and are not receipts. `unverified` means nobody
ran it. There is no run against a public bucket, no verifier verdict and no
benchmark for this tool.
