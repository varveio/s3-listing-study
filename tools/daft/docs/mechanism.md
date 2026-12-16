# Daft — mechanism

How `daft.from_glob_path("s3://BUCKET/[PREFIX/]**")` lists a bucket on the
native runner, in outline. The subject is Daft **v0.7.26**, commit `aad22b9`
of [Eventual-Inc/Daft](https://github.com/Eventual-Inc/Daft), as its official
manylinux x86_64 wheel. Daft is a data engine; this page covers only its
metadata discovery path, the one this study runs.

Claim IDs in backticks resolve in [`../data/claims.json`](../data/claims.json),
which holds each claim's exact wording, conditions and evidence; where this page
summarises, the claim governs. Mechanisms are read from source at the tag; where
a local observation bears on one, the claim says so, and
[`running.md`](running.md#the-local-observations) describes the observations.
The detailed source reading, with its anchors, is
[`../research/report.md`](../research/report.md).

## The operation

`from_glob_path` is a public API that builds a lazy DataFrame of paths and
sizes (claim `public-glob-metadata-api`). On the native runner, which a caller
selects explicitly before any runner exists (claim `native-runner-explicit`),
the glob scan builds its columns from the object source's glob and calls no
file-format reader (claim `glob-scan-reads-no-objects`). Ray and distributed
execution are a different path and are not covered here.

## Requests

S3 is listed by Daft's own IO layer over the AWS SDK for Rust with
`ListObjectsV2`: prefix, optional delimiter, continuation token and
`max-keys`, and no `EncodingType` (claim `listobjectsv2-and-conditional-head`).
A HEAD is sent only in two cases: a pattern with no glob character that does
not end in `/`, and a delimiter listing whose first page is empty for a key
containing `/`. A whole-bucket `**` pattern takes neither path on a static
bucket; a prefix holding no keys takes the second. The pattern itself is
split on `/` and empty fragments are dropped, so a prefix that starts with `/`
or holds `//` is listed as a different prefix (claim
`glob-drops-empty-fragments`). Each page request starts
from the client's default region and follows a 301 that names a region
(claim `region-and-301`). A custom endpoint forces path-style addressing
(claim `endpoint-forces-path-style`).

## The walk

At a `**` fragment each directory is visited by its own spawned task, which
lists it with `delimiter=/`, reads its pages into a buffer and then dispatches
a new visit for every common prefix it found, the child's fan-out multiplied by
the number of directories in the parent's listing (claim
`delimiter-walk-per-directory`). The pages of one directory are a dependent
chain. Parallelism therefore comes from directories, and it narrows as the
walk descends:

- **Flat fallback.** A directory whose common-prefix count exceeds 1,024 divided
  by its accumulated fan-out has its buffer discarded, and its whole subtree is
  listed as one flat, serial page chain (claim `flat-fallback-is-serial`). A
  root with more than 1,024 top-level prefixes becomes a single chain; a root
  with 32 leaves each child a threshold of 32.
- **Flat namespace.** A directory that never crosses its threshold, such as a
  flat bucket's root, is paged with `delimiter=/` as one chain and held whole
  before its first row is emitted (claim `flat-namespace-buffered`).

Page size (1,000) and the fan-out limit (1,024) are fixed on this path (claim
`page-size-and-fanout-fixed`). This is automatic prefix discovery with a serial
fallback, not key-range partitioning.

## Concurrency, retries and credentials

Requests in flight are bounded by a semaphore of `max_connections` times the IO
pool's threads, `min(8, visible CPUs)`; `max_connections` is per thread,
default 8, and a permit is held for one page request with its retries (claim
`max-connections-per-io-thread`). How many requests a run achieves is
unmeasured (claim `achieved-concurrency-unmeasured`). Retries default to the
SDK's adaptive mode with 25 tries (claim `adaptive-retry-default`), and the
resolved SDK runtime has an adaptive-limiter defect that matters only after
throttling (claim `adaptive-limiter-defect-risk`). Credentials are anonymous,
explicit, or probed from the SDK chain (claim `credentials-explicit-or-probed`).

## State and memory

For one whole-bucket pattern the scan keeps every distinct emitted path in a
set until the listing ends, beside the buffer of each in-flight directory and a
result channel of up to 16,384 entries (claim `seen-paths-retained`); memory
grows with the listing, and no figure has been measured (claim
`peak-memory-unmeasured`). The same set deduplicates emitted paths (claim
`emitted-paths-deduplicated`). Stopping the consumer does not cancel visits
already spawned, by the source reading in
[the research report](../research/report.md#source-derived-repeated-prefix-cycle).

## Output

Each row is an `s3://bucket/key` path with the key as the SDK returned it, and
an optional size; ETag, modification time and storage class are dropped, so two
of the study's five fields exist (claims `two-of-five-fields`,
`path-is-bucket-and-raw-key`). Daft's own URL parser strips a key's leading
slashes, so a key must be recovered from the path's literal text.

Every row passes a filter that drops zero-byte keys ending in `/` and
Spark/Databricks marker names (`_metadata`, `_common_metadata`, `_success`,
`*.crc`, `_started*`, `_committed*`), matched case-insensitively (claim
`glob-filters-markers`). A complete glob is therefore not an unfiltered
inventory of the bucket.

## Errors

A not-found from any listing is logged and dropped, and a modeled
`NoSuchBucket` is converted to not-found; every other error ends the scan
(claim `notfound-dropped-other-errors-fail`). So Daft lists a missing bucket
as an empty result without raising (claim `missing-bucket-lists-empty`). A
prefix with no entries on any listing page is reported the same way when the
HEAD of its exact key finds nothing, and drains to zero rows with no
`File not found` warning, only the separate `No matching file found by glob
paths` warning, when that HEAD finds an object (claim
`empty-prefix-reported-not-found`). The study's launcher turns any not-found report
into a failed run ([`running.md`](running.md#the-launcher)).

## Source-derived risks

In the order a reader of a listing should weigh them:

1. **A repeated or leading slash can make the walk loop.** When the walk reaches
   a directory whose only child prefix is `a//`, or a root whose only child
   prefix is `/`, each visit trims back to the same request prefix and nothing
   in the cited code ends the loop (claims `repeated-prefix-cycle`,
   `leading-slash-cycle`). With siblings beside such a prefix the reading
   predicts repeated work and then a fallback, which was not run.
2. **A missing or misspelt bucket can list as empty** (claim
   `missing-bucket-lists-empty`); an empty prefix is reported the same way
   when its exact-key HEAD finds nothing, while a successful exact-key HEAD
   suppresses the `File not found` warning and leaves only the separate
   `No matching file found by glob paths` warning (claim
   `empty-prefix-reported-not-found`); the caller's own check is what catches
   it.
3. **A key XML 1.0 cannot carry depends on the endpoint**, since no
   `EncodingType` is sent (claim `xml-invalid-key-endpoint-dependent`).
4. **Marker names and zero-byte `/` keys are filtered** (claim
   `glob-filters-markers`).
5. **Memory grows with the listing** (claim `seen-paths-retained`).
6. **A knob is accepted and ignored**: `results_buffer_size` on the iterators
   resizes nothing on the native runner (claim `results-buffer-size-ignored`).
7. **Telemetry is attempted on import and on each query** unless opted out
   (claim `telemetry-on-import-and-query`).

Behaviour against AWS S3 is unexercised (claim `aws-s3-unexercised`), and so is
throughput (claim `throughput-unmeasured`).
