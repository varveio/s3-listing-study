# Daft

[Daft](https://github.com/Eventual-Inc/Daft) is a data engine whose public metadata API, `daft.from_glob_path`, lists an S3 bucket as a DataFrame of object paths and sizes without reading object contents; its walk lists each directory with `/` as delimiter in a task of its own, falls back to one flat page chain for any subtree with too many sub-directories, and filters out folder markers and Spark-style marker files.
The study runs upstream's published v0.7.26 wheel unmodified, through a small launcher of the study's own that calls that API and writes its rows as JSON Lines; Daft's analytics and data readers are a different workload and are not exercised.

> **Study status (2026-09-scale-diagnostics).** This tool's standing in the current release:
> No rows: Daft was not in the study when the release's campaigns ran.
> The release is diagnostic: no attempt in it carries `purpose = measurement`, so
> nothing here is a calibrated benchmark or a ranking. Report and data:
> [`results/2026-09-scale-diagnostics/REPORT.md`](../../results/2026-09-scale-diagnostics/REPORT.md).

## In the current release

The current release contains no Daft rows: no version ran in it, in any mode,
on any fixture, so the largest fixture attempted is none. No larger fixture was
scheduled because this entry did not exist when the release's campaigns ran.
There is no setup asymmetry to report.

Everything below this section is the groundwork layer: a source reading at the
v0.7.26 tag and local observations of the released wheel.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream Daft `0.7.26`, tag commit `aad22b9`, unmodified: the official PyPI wheel for manylinux x86_64, pinned by its SHA-256, its PyPI publish attestation checked by hand, with a hash-locked closure of four Python packages the study resolved. Run on the native runner through the study's launcher, anonymously by default. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: the one mode, `glob-jsonl`, against LocalStack (a 337-object bucket of awkward keys unsigned, signed and at two widths; scoped prefixes; 1,100 top-level prefixes; a missing bucket; `a//b`, `/lead` and U+0001 keys), against a request-recording stub (option-shaped prefixes) and against the study's Go replay server on six small fixtures with no network route out. Nothing ran on AWS S3 or GCP Batch. Release: none. |
| Correctness and verifier | No verifier verdict exists. On every local fixture that completed, the normalised rows equalled the keys written less the objects Daft's glob filter names. |
| Smoke observation | Groundwork, one run per case: on the Go replay server a 32,000-key tree fixture listed to 32,000 rows with 111 delimiter requests and 10 plain pages, all answered 2xx. A single local observation, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists for this tool. |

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
| `glob-jsonl` | `daft.from_glob_path("s3://<bucket>/<prefix>**")` drained with `iter_rows`: the metadata of every object the glob matches. | Groundwork: LocalStack and Go replay observations above, unsigned and signed, widths 1 to 32. Default mode for plans. Release: none. |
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

- Nothing has run on AWS S3, on GCP Batch, under a memory limit or beyond
  32,000 objects; no verifier has produced a verdict.
- The FourCast screen addendum (`glob-jsonl` at widths 8 and 32) is planned and
  not run; benchmark eligibility is undecided.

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
