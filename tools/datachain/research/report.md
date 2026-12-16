# DataChain 0.63.4: how it lists S3

Public source and documentation read on 2026-12-16 for a research candidate;
**not a run record**. Nothing was executed, built or benchmarked; speed,
completeness and memory stay `unverified`; upstream figures are dated upstream
claims. Varve maintains this study and builds Swath, which gets no different
evidence standard. Statements name their conditions; guards detect symptoms and
do not certify completeness. Topics left to the capsule step are listed under
[Not derived here](#not-derived-here--for-the-capsule-step). Labels
(`SRC path:lines @ commit`, in square brackets) cite `8b7e923` DataChain 0.63.4,
`65f5b5a` aiobotocore 3.10.0, `ece3056` botocore 1.43.117, `62f45e6` s3fs 2026.9.0
and `4428c7c` Swath v0.6.0; each cited dependency file is byte-identical to the
installed wheel.

## Identity and pin

| Fact | Value | Provenance |
| --- | --- | --- |
| Release | [0.63.4](https://github.com/datachain-ai/datachain/releases/tag/0.63.4), published 2026-12-14; latest release on 2026-12-16 | `gh release list` |
| Commit | `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257`, lightweight tag `0.63.4`; upstream `main` was already at `d5512dd` | `git ls-remote` |
| Wheel | `datachain-0.63.4-py3-none-any.whl`, sha256 `301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995`; its `datachain/` package is byte-identical to the tag's `src/datachain/` | PyPI JSON API; local `sha256sum` and `diff -rq` |
| Python | `>=3.11` | `[SRC pyproject.toml:20 @ 8b7e923]` |
| Listing dependencies | Upstream gives ranges only `[SRC pyproject.toml:35-38 @ 8b7e923]`. Resolved for CPython 3.11, x86-64 Linux, `uv pip compile --exclude-newer 2026-12-16T00:00:00Z`: s3fs 2026.9.0, aiobotocore 3.10.0 (`65f5b5a795bbe8480e977ed2574ecb9f5651772e`), botocore 1.43.117 (`ece3056055b8891b9a3a57fee4017f37cca19907`), fsspec 2026.9.0, aiohttp 3.14.5; 145 packages in all | Local resolution; tags via `git ls-remote` |

## Two products

- **`dc.list_storage(uri, ...)`** returns a `Listing`; iterating it lists the
  storage and yields `FileRow` tuples, every iteration lists again, and it
  persists nothing unless `save()` is called
  `[SRC src/datachain/lib/dc/storage.py:351-421; src/datachain/lib/dc/storage.py:483-516; src/datachain/lib/dc/storage.py:559-629 @ 8b7e923]`.
- **`dc.read_storage(uri, ...)`** returns a chain over a listing snapshot saved in
  DataChain's catalog, writing one or reusing an existing one
  `[SRC src/datachain/lib/dc/storage.py:679-744 @ 8b7e923]`.
- **Single-object bypass.** A URI without a trailing `/` or glob that names an
  existing object is not listed: both functions return that object's file info
  as a row `[SRC src/datachain/lib/listing.py:509-524; src/datachain/lib/dc/storage.py:316-320; src/datachain/lib/dc/storage.py:697-708; src/datachain/lib/dc/storage.py:528-536 @ 8b7e923]`.
  Otherwise such a URI is listed as the folder `uri/`
  `[SRC src/datachain/lib/listing.py:453-474 @ 8b7e923]`.

## Which list API

The filesystem is version-aware unless configured otherwise; `versions=False`
or `None` sets `version_aware=False`
`[SRC src/datachain/client/fsspec.py:254-258; src/datachain/lib/dc/storage.py:44-53; src/datachain/lib/storage_config.py:81-84 @ 8b7e923]`.
At the start of each listing `[SRC src/datachain/client/s3.py:1089-1129; src/datachain/client/s3.py:149-150 @ 8b7e923]`:

1. **Not version-aware**: `ListObjectsV2`, no probe. `versions="all"` with
   `version_aware=False` raises before listing
   `[SRC src/datachain/lib/dc/storage.py:635-642 @ 8b7e923]`.
2. **Bucket name ending `--x-s3`, or an endpoint URL containing
   `r2.cloudflarestorage`**: `ListObjectsV2`, no probe.
3. **Otherwise** one `GetBucketVersioning`: no `Status` in the answer selects
   `ListObjectsV2`, a `Status` selects `ListObjectVersions`. If it fails with
   error code `AccessDenied` or `NotImplemented`, one `ListObjectVersions` with
   `MaxKeys=1` decides: success selects version listing; those two codes select
   `ListObjectsV2`, except under `versions="all"`, which raises. Any other error
   raises.

With version listing, `list_storage` yields only rows marked latest unless
`versions="all"` `[SRC src/datachain/lib/dc/storage.py:502-516 @ 8b7e923]`;
`read_storage` writes every listed page to its snapshot unfiltered
`[SRC src/datachain/lib/listing.py:702-741 @ 8b7e923]` and applies the same selection to
the chain `[SRC src/datachain/lib/dc/storage.py:322-327; src/datachain/lib/listing.py:170-176 @ 8b7e923]`.

## Request shape and continuation

`MaxKeys` is 1,000, or 1 for probes and warm-ups; `Prefix` is always sent and
`Delimiter` only for level listings and the folder cut
`[SRC src/datachain/client/s3.py:1131-1168; src/datachain/client/fsspec.py:165 @ 8b7e923]`.
`ListObjectsV2` sends `ContinuationToken` when it has a token, else `StartAfter`
when the range start is non-empty. `ListObjectVersions` sends `KeyMarker` and,
when non-empty, `VersionIdMarker` from the token, else `KeyMarker` from a
non-empty start. A page ends its chain when `IsTruncated` is false; otherwise the
next token is `NextContinuationToken`, or `NextKeyMarker` with
`NextVersionIdMarker` `[SRC src/datachain/client/s3.py:1193-1198 @ 8b7e923]`.

## Scope

Braces are expanded first; a URI is then split at its first path segment
containing `*`, `?` or `[` into a base and a pattern, and a pattern ending in `/`
gets `**` appended (or `*` with `recursive=False`)
`[SRC src/datachain/lib/dc/storage_pattern.py:39-99; src/datachain/lib/dc/storage_pattern.py:121-141 @ 8b7e923]`.
`read_storage` selects rows with the pattern and `recursive` from a snapshot
covering the base, which may be a reused snapshot of an ancestor prefix
`[SRC src/datachain/lib/dc/storage.py:295-327; src/datachain/lib/dc/storage.py:730-744; src/datachain/lib/dc/storage_pattern.py:144-160 @ 8b7e923]`.
`list_storage` can also narrow its requests: to one level for `recursive=False`
without a pattern; for patterns, to their common literal head, at one level when
no alternative descends (more than one segment, or exactly `**`); if any URI on a
base needs the whole base, its scans merge into one
`[SRC src/datachain/lib/dc/storage_pattern.py:163-199; src/datachain/lib/dc/storage.py:546-557 @ 8b7e923]`.
A one-level scope uses a `Delimiter` listing with no child processes; other
listings use the range engine with an optional pool
`[SRC src/datachain/lib/listing.py:105-121; src/datachain/client/fsspec.py:996-1011 @ 8b7e923]`.

## Range engine

**Intended invariants** (docstring): ranges `(lo, hi]` cover the listing without
overlap, `hi` only shrinks, and a token advances only after its page is accepted
`[SRC src/datachain/client/ranges.py:167-177 @ 8b7e923]`.

**Start.** One range `("", open)` `[SRC src/datachain/client/ranges.py:194 @ 8b7e923]`.
Splitting is enabled unless `DATACHAIN_RANGE_LISTING` is set to a value other
than `1`, `true`, `yes` or `on` (case-insensitive), and is skipped for the
`--x-s3`/`r2.cloudflarestorage` clients above
`[SRC src/datachain/client/ranges.py:200-201; src/datachain/utils.py:661-665; src/datachain/client/ranges.py:355-356 @ 8b7e923]`.
Where enabled, actual splitting still depends on listing length and on a
qualifying split key.

**Folder cut.** After the initial range's first page, if that page has a token
and splitting is allowed `[SRC src/datachain/client/ranges.py:310-314 @ 8b7e923]`,
and unless the listing is a level listing, the client does not name folders (S3
does `[SRC src/datachain/client/s3.py:730-734 @ 8b7e923]`) or the page has no last
key: one `Delimiter="/"` request starts after the page's last key. A failed
request or a truncated answer skips the cut. If the answer's first object key,
or a folder not containing the page's last key, sorts at or before that key,
splitting is turned off. Otherwise folders past that key, thinned by a stride to
at most `max_ranges`, each start a range up to the next (the last open), and if
any were kept the initial range's `hi` becomes the first
`[SRC src/datachain/client/ranges.py:269-301 @ 8b7e923]`.

**Splits.** After an accepted page that has a token and whose last key is inside
the range and above its start, a range that has a start key or has read more
than one page may hand up to two split keys to new ranges, each only while open
ranges are below `max_ranges`; the range's `hi` moves down to each key
`[SRC src/datachain/client/ranges.py:329-370 @ 8b7e923]`. A key is a numeric
midpoint between the last key read and `hi`; depending on whether a reference key
sorting before the last key is available, it may be capped by a distance scaled
from `YOUNG_PAGES` and `SPLIT_PAGES` (both 4) and the range's age (the older
initial range has no start key, so its first candidate is uncapped), and it is rejected
unless, among other checks, it lies strictly inside the range and under the
listing prefix
`[SRC src/datachain/client/ranges.py:25-26; src/datachain/client/ranges.py:94-164 @ 8b7e923]`.

**Three different limits.**

- *Worker slots*: `max_ranges` worker tasks, each with one range-page fetch in
  flight; `max_ranges` is 64 when a pool with capacity above zero exists, else 16
  `[SRC src/datachain/client/ranges.py:18-20; src/datachain/client/ranges.py:196; src/datachain/client/ranges.py:208-209; src/datachain/client/ranges.py:236-257; src/datachain/client/ranges.py:303-327 @ 8b7e923]`.
- *Open ranges*: held at or below `max_ranges` by the split check, but a folder cut can
  seed up to `max_ranges` in addition to the initial range. Requests the parent
  sends itself (fetches no child took, the cut, boundary probes) also pass a
  16-permit semaphore
  `[SRC src/datachain/client/ranges.py:205; src/datachain/client/ranges.py:248-257; src/datachain/client/ranges.py:275-279; src/datachain/client/ranges.py:385-389 @ 8b7e923]`.
- *Child processes*: a configured maximum of `min(8, usable CPUs)` when the
  interpreter has an executable, is not frozen and sees more than one usable CPU,
  else zero; capacity drops to zero when the client configuration does not pickle
  `[SRC src/datachain/client/listing_worker.py:29-31; src/datachain/utils.py:482-495; src/datachain/client/listing_worker.py:151-162 @ 8b7e923]`.
  Children are spawned only when a page reaches the split step after at least
  10,000 rows were handed over; each rebuilds the parent's client and listing
  mode and makes one warm-up request, and one that fails to start or warm up is
  not used
  `[SRC src/datachain/client/ranges.py:21-24; src/datachain/client/ranges.py:349-352; src/datachain/client/listing_worker.py:58-89; src/datachain/client/listing_worker.py:170-205; src/datachain/client/listing_worker.py:260-267; src/datachain/client/listing_worker.py:291-292; src/datachain/client/listing_worker.py:336-349 @ 8b7e923]`.
  The number in use can be anywhere from zero to the maximum.

**Dispatch.** With a pool, each range page goes to the available child with the
fewest pending replies. The parent fetches the page itself when no child is
available, the chosen child's input is closing, the child replies that it failed,
or no reply arrives within `DATACHAIN_LISTING_REPLY_TIMEOUT` (300 s) plus one
second, after which that child is killed
`[SRC src/datachain/client/listing_worker.py:32-35; src/datachain/client/listing_worker.py:174-244; src/datachain/client/ranges.py:245-257 @ 8b7e923]`.

## Guards

Each detects a symptom; none certifies completeness.

- **Range filter**: a row is kept only for a valid key in `(lo, hi]`; the first key
  past `lo`, the first past `hi` and in-page order are recorded
  `[SRC src/datachain/client/ranges.py:42-67 @ 8b7e923]`.
- **Boundary check**: once both neighbours have reported for a boundary (the lower
  range its first key past it, the upper range its first key past its start, or
  an empty value if it ended without one), it accepts when the upper key is
  non-empty and sorts at or before the lower key. Otherwise one probe asks for the
  first key after the boundary; only if that is empty or sorts after the lower key
  does a second probe check whether the lower key still exists, and if it does the
  listing raises. A boundary one side never reports is never checked
  `[SRC src/datachain/client/ranges.py:263-266; src/datachain/client/ranges.py:372-396 @ 8b7e923]`.
- **Order**: if a page's first key sorts before its range's start, splitting is
  turned off and the remaining order test is skipped for that page; the last-key,
  range-coverage and continuation checks still run
  `[SRC src/datachain/client/ranges.py:340-349 @ 8b7e923]`. Otherwise, a page out of
  order internally or starting before what its range already read turns
  splitting off, or raises if the listing has split
  `[SRC src/datachain/client/ranges.py:335-339; src/datachain/client/ranges.py:398-407 @ 8b7e923]`.
- **Repeated token**: a page returning the same non-`None` token it was asked with
  raises `[SRC src/datachain/client/ranges.py:258-262 @ 8b7e923]`. A probe returns
  as soon as a page has a last key or no token, and raises only on an immediately
  repeated token `[SRC src/datachain/client/fsspec.py:1035-1047 @ 8b7e923]`.

**Over-read.** S3 cannot stop a request at `hi`, so a bounded range's last page can
hold keys past `hi`; they make no rows there, and the range stops after a page
whose last key is past `hi`
`[SRC src/datachain/client/fsspec.py:1020-1033; src/datachain/client/ranges.py:341-345 @ 8b7e923]`.
For a static, ordered, correctly paginated source those keys belong to one or more
later ranges (*inferred* from the invariants). Upstream issue
[#2050](https://github.com/datachain-ai/datachain/issues/2050), open on
2026-12-16, reports the extra requests on upstream's workloads.

## Output and what is dropped

A row has `source, path, size, version, etag, is_latest, last_modified, location,
md5, is_deleted` `[SRC src/datachain/lib/file.py:1357-1371 @ 8b7e923]`. For a listed
S3 object: key, size, ETag with quotes stripped; `last_modified`, on DataChain's
own listing session, via `datetime.fromisoformat` with botocore's parser as
fallback, so awareness of a time zone is not enforced
`[SRC src/datachain/client/s3.py:153-165; src/datachain/client/s3.py:409-414 @ 8b7e923]`;
a caller-supplied session is kept and its parser's `LastModified` is used as is
`[SRC src/datachain/client/s3.py:706-712; src/datachain/client/s3.py:1221 @ 8b7e923]`; `version` empty from
`ListObjectsV2`, and from `ListObjectVersions` the version id, with `null` cleared
only on the latest version
`[SRC src/datachain/client/s3.py:335-354; src/datachain/client/s3.py:1210-1226 @ 8b7e923]`;
delete markers as rows with `is_deleted=True`, `is_latest=False`
`[SRC src/datachain/client/fsspec.py:503-509 @ 8b7e923]`. Storage class is not kept
`[SRC src/datachain/client/s3.py:227-237 @ 8b7e923]`. Of the study's five fields,
DataChain can supply key, size, ETag and mtime.

Dropped or filtered: keys ending in `/` (any size) and keys starting with `/`,
while interior `//` is kept
`[SRC src/datachain/client/fsspec.py:488-496; src/datachain/client/ranges.py:56-67 @ 8b7e923]`
(leading-slash support is open upstream issue
[#2040](https://github.com/datachain-ai/datachain/issues/2040)); noncurrent rows
and delete markers unless `versions="all"`; rows outside a URI's pattern or level.

## Retries and timeouts

On the session its S3 filesystem uses, DataChain replaces the default provider of
`retry_mode` with `adaptive` and of `max_attempts` with 11; this is applied to that
session's configuration store whether or not DataChain created the session
`[SRC src/datachain/client/s3.py:706-712 @ 8b7e923]`. These are defaults only:

- earlier sources in each chain win (instance variable, `AWS_RETRY_MODE` or
  `AWS_MAX_ATTEMPTS`, the config file), as does a `retries` entry in the client
  configuration: `mode` for the mode; `total_max_attempts`, or `max_attempts`
  read as `total_max_attempts = max_attempts + 1`, for attempts
  `[SRC botocore/configprovider.py:171; botocore/configprovider.py:175; botocore/configprovider.py:436-455; botocore/configprovider.py:730-749; botocore/args.py:600-644 @ ece3056]`;
- under an SDK defaults mode other than `legacy` (the botocore default), client
  creation merges smart defaults that replace the retry-mode default with
  `standard`
  `[SRC botocore/configprovider.py:172; botocore/configprovider.py:650-675; botocore/data/sdk-default-configuration.json:1-18 @ ece3056]`
  `[SRC aiobotocore/session.py:291-298; aiobotocore/configprovider.py:4-15 @ 65f5b5a]`.

aiobotocore computes client arguments through botocore and, in adaptive mode,
registers a rate limiter per client, so the parent and each child throttle
independently
`[SRC aiobotocore/args.py:14-40; aiobotocore/client.py:155-188; aiobotocore/retries/adaptive.py:19-55 @ 65f5b5a]`.
s3fs sets a 5-second connect and 15-second read timeout unless `config_kwargs`
gives its own `[SRC s3fs/core.py:361-363; s3fs/core.py:578-584; s3fs/core.py:638-662 @ 62f45e6]`.
The child reply timeout is separate (above).

## Settings, constants and scope options

| Name | Default | Effect on the listing |
| --- | --- | --- |
| `versions` | `True` | API selection and row selection ([Which list API](#which-list-api)) |
| `anon` | `None` | `None` lets DataChain choose unsigned requests when it finds no credentials or the buckets answer anonymously; `True`/`False` skip that choice `[SRC src/datachain/lib/storage_config.py:71-80; src/datachain/client/s3.py:674-705 @ 8b7e923]` |
| `client_config` | session's, else `{}` | Endpoint, region, credentials (boto names accepted `[SRC src/datachain/client/s3.py:751-758 @ 8b7e923]`), `version_aware`, `config_kwargs` (retries, timeouts, `max_pool_connections`, default 64 `[SRC src/datachain/client/s3.py:867-870 @ 8b7e923]`) |
| `update` (`read_storage`) | `False` | `True` requests a fresh scan for the selected snapshot; what is then stored depends on deduplication and publication (not derived) |
| `DATACHAIN_RANGE_LISTING` | unset (on) | Any value other than the truthy spellings disables splitting |
| `DATACHAIN_LISTING_REPLY_TIMEOUT` | 300 s | Child reply wait, plus one second |
| `DATACHAIN_NO_ANALYTICS` | unset | Any non-empty value disables telemetry `[SRC src/datachain/telemetry.py:12-27 @ 8b7e923]` |
| CPU affinity, cgroup quota | — | Child maximum and `max_ranges` ([Range engine](#range-engine)) |

Scope options, which change the population rather than tune it: `recursive`,
globs, braces ([Scope](#scope)). Accepted but ineffective for the listing:
`read_storage(settings=...)`; the snapshot writer takes none
`[SRC src/datachain/lib/listing.py:670-672 @ 8b7e923]`. Internal constants, not
settings: page size 1,000, `max_ranges` 16/64, children after 10,000 rows,
`YOUNG_PAGES`/`SPLIT_PAGES` 4, and `FETCH_WORKERS = 100`, which serves the older
per-directory walk S3 no longer uses
`[SRC src/datachain/client/fsspec.py:50; src/datachain/client/fsspec.py:426-452; src/datachain/client/fsspec.py:978-982 @ 8b7e923]`.

## Not derived here — for the capsule step

These exist in the source but are not described by this entry:

- `read_storage` snapshot internals: reuse and expiry, the equal-digest shortcut,
  publication fence, versions-complete marker, and SQLite location and
  in-memory options.
- Cleanup on exceptions, interpreter exit and process death, including the
  children's parent-death signal request.
- s3fs region-cache behaviour and the single-object `info` request sequence.
- The credential-probing sequence behind `anon=None`.
- Response-parser installation, its fast path and fallback.
- Ordering of rows across ranges, and empty-prefix and empty-selection errors.
- The split-key arithmetic (alphabet, caps, shortening, Unicode exclusions).
- Memory: any page or bookkeeping bound.

## What changed since the October entry

The October entry ([PR #30](https://github.com/varveio/s3-listing-study/pull/30))
pinned 0.60.0 and four upstream pull requests, two of them, #2027 (range engine)
and #2051 (database-free API), as the principal proposed subjects; they shipped
in 0.62.0 and, as `dc.list_storage()`, 0.62.1 (`git tag --contains`). Overturned:
one flat chain by default and an unbounded result queue (now one 32-page queue
`[SRC src/datachain/client/fsspec.py:395-424 @ 8b7e923]`). Corrected: interior `//`
keys are kept, and `versions=False` is the public switch. Re-derived: split-time
probes and held key groups gave way to the folder cut, boundary probes and parent
takeover of unanswered child pages. Shipped: `list_storage()` and `versions="all"`.

## Upstream statements about performance and Swath

Upstream claims only, none a study record or ranking. The
[PR #2027 comment](https://github.com/datachain-ai/datachain/pull/2027#issuecomment-6128223196)
(created 2026-10-12, last edited 2026-10-18; the October entry read 17 / 47 / 174
on 2026-10-15) gives DataChain 15 s / 44 s / 228 s and Swath 11 s / 45 s / "no
versioning" on S3 at 257K objects, "2M current objs" and "10M object versions",
and says leading-slash and `//` drops were fixed (at 0.63.4 only `//` is).
[`docs/benchmarks.md` at 0.63.4](https://github.com/datachain-ai/datachain/blob/8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257/docs/benchmarks.md)
repeats those figures with a different tool set and populations labelled 2.03M and
10.5M, calls the DataChain arm `read_storage` including the dataset write, and says
"the near tie with swath is not evidence of a dependable speed advantage"
`[SRC docs/benchmarks.md:31-80 @ 8b7e923]`; its GOES and lightweight-listing
workloads are separate `[SRC docs/benchmarks.md:10-29; docs/benchmarks.md:82-110 @ 8b7e923]`.
[PR #2224](https://github.com/datachain-ai/datachain/pull/2224) (merged 2026-11-19)
reports `list_storage` 6.8 s and Swath 2.7 s on 1.67M objects, no Swath version.
[PR #2045](https://github.com/datachain-ai/datachain/pull/2045) (closed unmerged
2026-10-15) lists "better midpoints for large buckets" with a link to Swath.

## Recovery and output, both tools

| | DataChain 0.63.4 | Swath v0.6.0 |
| --- | --- | --- |
| Persisted recovery state | None for the range cursor, which lives only in memory; a fresh scan starts over `[SRC src/datachain/client/ranges.py:179-206 @ 8b7e923]` | A journal for eligible dataset runs (output directory, resume-capable source, journal not disabled; not an S3 run with an object cap or an unidentified supplied client) `[SRC internal/source/s3/open.go:194-203; internal/inventory/journal.go:144-175; internal/inventory/journal.go:349-352 @ 4428c7c]`. On resume: a journal whose header never became durable starts over; unusable or mismatched state is refused; a valid header can hold zero records; with records, listing restarts after the last part's maximum key, and a durable final part needs publication only `[SRC internal/inventory/journal.go:404-447; internal/inventory/journal.go:452-467; internal/journal/journal.go:145-160; internal/inventory/journal.go:891-903; internal/inventory/inventory.go:948-952; internal/inventory/inventory.go:1023-1025; internal/bind/bind.go:97-100 @ 4428c7c]` |
| Text output on interruption | `list_storage` output may be incomplete; interruption can also precede any output or follow the last row | Text output excludes a dataset directory and resume `[SRC internal/inventory/inventory.go:438-447 @ 4428c7c]`; output may be incomplete, and interruption can also precede any output or follow the last row |
| Completion | Not derived for `read_storage` snapshots ([above](#not-derived-here--for-the-capsule-step)); `list_storage` has none | A local dataset is completed by installing its manifest after its parts are published `[SRC internal/dataset/publish.go:482-512 @ 4428c7c]` |
