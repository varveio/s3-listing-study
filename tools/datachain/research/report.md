# DataChain 0.63.4: how it lists S3

Public source, documentation and upstream discussion read on 2026-12-16. This is
**not a run record**: no DataChain subject has been executed, built into the toolbox
or benchmarked by this study. Source establishes mechanisms and risks, never
observed behaviour; speed, completeness and memory stay `unverified`. Upstream
figures are dated upstream claims, not adopted. Varve maintains this study and
builds Swath; Swath gets no different evidence standard.

Each mechanism below is written as the path taken under stated conditions, the
predicates that select it, and what happens otherwise. A guard is described by
what it accepts, probes and raises; none of them certifies completeness.
Statements marked *inferred* follow from reading the code but are not spelled
out in it.

Inline labels (`SRC path:lines @ commit`, in square brackets) cite frozen source:

| Commit | Repository and version |
| --- | --- |
| `8b7e923` | DataChain 0.63.4 (`8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257`) |
| `65f5b5a` | aiobotocore 3.10.0 (`65f5b5a795bbe8480e977ed2574ecb9f5651772e`) |
| `ece3056` | botocore 1.43.117 (`ece3056055b8891b9a3a57fee4017f37cca19907`) |
| `62f45e6` | s3fs 2026.9.0 (`62f45e6f667e1fe745b2f613d0217b296b2de0db`) |
| `4428c7c` | Swath v0.6.0 (`4428c7ce12e173acc46a7c6965e776a58f4f7c70`), cited only in [Recovery and output](#recovery-and-output-responsibilities) |

The dependency tags are the versions resolved below; every cited dependency file
is byte-identical to the corresponding installed wheel.

This report supersedes the October 2026 entry
([PR #30](https://github.com/varveio/s3-listing-study/pull/30)). That entry pinned
release 0.60.0 and four upstream pull requests, two of them (#2027, a range
engine, and #2051, a database-free API) as the principal proposed listing
subjects. Both have since shipped, so the released engine is described once.

## Identity and scope

| Fact | Value | Provenance |
| --- | --- | --- |
| Upstream | [datachain-ai/datachain](https://github.com/datachain-ai/datachain), Apache-2.0, Python | GitHub repository record, read 2026-12-16 |
| Release | [0.63.4](https://github.com/datachain-ai/datachain/releases/tag/0.63.4), published 2026-12-14T11:18:44Z; latest release when checked | `gh release list`, 2026-12-16 |
| Tag | `0.63.4`, a lightweight tag on `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257` | `git ls-remote`, `git cat-file -t` |
| Upstream `main` | `d5512ddcbc60504c91b478b2739355fb5fe934a8` when checked: past the tag, a different subject | `git ls-remote`, 2026-12-16 |
| Wheel | `datachain-0.63.4-py3-none-any.whl`, sha256 `301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995` | PyPI JSON API; digest recomputed locally |
| Source archive | `datachain-0.63.4.tar.gz`, sha256 `3f4471a502af81a016428bb32b88afecbca36f45f96252977751efb19a41affa` | PyPI JSON API |
| Wheel against tag | The wheel's `datachain/` package is byte-identical to the tag's `src/datachain/` | `diff -rq`, bytecode caches excluded |
| Python | `>=3.11` | `[SRC pyproject.toml:20 @ 8b7e923]` |

**Dependencies.** Upstream ships no lockfile; `pyproject.toml` gives ranges
(`fsspec>=2024.2.0`, `s3fs>=2026.6.0`) `[SRC pyproject.toml:35-38 @ 8b7e923]`.
Resolving `datachain==0.63.4` for CPython 3.11 on x86-64 Linux with
`uv pip compile --exclude-newer 2026-12-16T00:00:00Z` gives s3fs 2026.9.0,
aiobotocore 3.10.0, botocore 1.43.117, fsspec 2026.9.0 and aiohttp 3.14.5 in a
145-package closure. This is a dated resolution, not an upstream pin.

**Scope.** S3 through the two public Python entry points. GCS and Azure clients
share the range engine `[SRC src/datachain/client/gcs.py:280-286; src/datachain/client/azure.py:599-603 @ 8b7e923]`
and are out of scope; the local, Hugging Face and HTTP clients subclass the plain
`Client` instead
`[SRC src/datachain/client/local.py:21; src/datachain/client/hf.py:78; src/datachain/client/http.py:13 @ 8b7e923]`.

## Two products

- **`dc.list_storage(uri, *, recursive=True, versions=True, anon=None, client_config=None, session=None, in_memory=False)`**
  returns a `Listing`. Iterating it lists the storage and yields `FileRow` tuples
  page by page; every iteration lists again, and nothing is saved unless `save()`
  is called
  `[SRC src/datachain/lib/dc/storage.py:351-421; src/datachain/lib/dc/storage.py:483-516; src/datachain/lib/dc/storage.py:559-629 @ 8b7e923]`.
- **`dc.read_storage(uri, ...)`** returns a chain over a saved *listing snapshot*.
  It selects a snapshot name and attaches a function that writes one; the
  snapshot is resolved lazily when the chain runs
  `[SRC src/datachain/lib/dc/storage.py:679-744; src/datachain/query/dataset.py:2844-2858 @ 8b7e923]`.
  The writer streams the same pages into a new warehouse table in 50,000-row
  batches `[SRC src/datachain/lib/listing.py:48; src/datachain/lib/listing.py:670-748 @ 8b7e923]`.

**Snapshot reuse.** Without `update=True`, `read_storage` selects the most recent
unexpired snapshot whose name covers the URI, including one of an enclosing
prefix `[SRC src/datachain/lib/listing.py:527-591 @ 8b7e923]`, and writes a new one
only when none exists or the chosen one has expired; snapshots expire four hours
after they finish `[SRC src/datachain/lib/listing.py:46; src/datachain/lib/listing.py:65-72; src/datachain/lib/listing.py:594-609 @ 8b7e923]`.
Under `versions="all"` a reused snapshot must also carry the versions-complete
marker. The writer sets it whenever its client was version-aware and did not
fall back after both version probes were denied, which includes never-versioned
buckets listed with `ListObjectsV2`; without the marker, resolution raises and
asks for `update=True`
`[SRC src/datachain/lib/listing.py:749-751; src/datachain/client/s3.py:1095-1129; src/datachain/query/dataset.py:2859-2867 @ 8b7e923]`.
When a fresh listing's row count and digest equal the latest complete version's,
the ordinary uncontended outcome is that the new version is dropped and the old
one's finish time (and so its expiry) is refreshed; that branch also depends on
the publication fence, on no other publisher being in progress and on releasing
the reservation, so it can go otherwise under concurrency
`[SRC src/datachain/lib/listing.py:752-782 @ 8b7e923]`.

**Where the snapshot lives.** With the default warehouse, SQLite
`[SRC src/datachain/catalog/loader.py:64-90 @ 8b7e923]`, under `DATACHAIN_DIR`, or
else a `.datachain` directory found from the working directory (reusing an
ancestor's inside a Git project) `[SRC src/datachain/utils.py:59-125 @ 8b7e923]`.
`in_memory=True` and the `DATACHAIN_WAREHOUSE` setting change this
`[SRC src/datachain/lib/dc/storage.py:56-63; src/datachain/catalog/loader.py:18; src/datachain/catalog/loader.py:80-90 @ 8b7e923]`. Resident memory of the
write path is unverified.

## Which S3 requests it sends

**API selection.** A client filesystem is created with `version_aware=True`
unless the configuration says otherwise
`[SRC src/datachain/client/fsspec.py:254-258 @ 8b7e923]`; `versions=False` (or
`None`) sets `version_aware=False`
`[SRC src/datachain/lib/dc/storage.py:44-53; src/datachain/lib/storage_config.py:81-84 @ 8b7e923]`.
At the start of each listing the S3 client chooses
`[SRC src/datachain/client/s3.py:1095-1129 @ 8b7e923]`:

1. When the filesystem is not version-aware (`versions=False`, or a caller's
   `version_aware=False`): `ListObjectsV2`, no probe. `versions="all"` with
   `version_aware=False` raises instead
   `[SRC src/datachain/lib/dc/storage.py:635-642 @ 8b7e923]`.
2. Otherwise, when the bucket name ends in `--x-s3` or the endpoint URL contains
   `r2.cloudflarestorage` (the source comment's reason: such stores do not list in
   code-point order), `ListObjectsV2` with no probe
   `[SRC src/datachain/client/s3.py:1089-1093 @ 8b7e923]`. Other R2-compatible
   endpoints are not recognised by this predicate.
3. Otherwise one `GetBucketVersioning`: a response without `Status` (never
   versioned) selects `ListObjectsV2`, any `Status` selects `ListObjectVersions`.
   If it fails with `AccessDenied` or `NotImplemented`, one `ListObjectVersions`
   with `MaxKeys=1` decides: success selects version listing; the same two codes
   select `ListObjectsV2` (or raise under `versions="all"`). Any other error
   raises.

When `ListObjectVersions` is selected, every retained version and delete marker
is listed. `list_storage` then yields only rows marked latest unless
`versions="all"` `[SRC src/datachain/lib/dc/storage.py:502-516 @ 8b7e923]`;
`read_storage` stores all of them in the snapshot and filters its returned chain
the same way
`[SRC src/datachain/lib/dc/storage.py:316-327; src/datachain/lib/listing.py:170-176 @ 8b7e923]`.

**One page request.** `MaxKeys` is 1,000 (1 for probes and warm-ups), with
`Prefix` and, for level listings and the folder cut, `Delimiter`. Continuation:
on `ListObjectsV2`, `ContinuationToken` when a token exists, else `StartAfter`
only when the range start is non-empty; on `ListObjectVersions`, `KeyMarker` (and
`VersionIdMarker` only when non-empty) from the token, else `KeyMarker` from a
non-empty start
`[SRC src/datachain/client/s3.py:1131-1168; src/datachain/client/fsspec.py:165 @ 8b7e923]`.
A page ends its chain when `IsTruncated` is false; otherwise the next token is
`NextContinuationToken`, or `NextKeyMarker` with `NextVersionIdMarker`
`[SRC src/datachain/client/s3.py:1193-1198 @ 8b7e923]`. The call goes to the
aiobotocore client directly, not through s3fs's retrying wrapper (*inferred* from
the call site).

**Region discovery.** DataChain asks s3fs for its bucket-region cache by default
(`setdefault`, so an explicit `cache_regions` wins) unless `AWS_REGION` or
`AWS_ENDPOINT_URL` is set `[SRC src/datachain/client/s3.py:872-876 @ 8b7e923]`.
s3fs then turns the cache off when a `region_name` or `endpoint_url` is configured
`[SRC s3fs/core.py:668-690 @ 62f45e6]`. With the cache on, the first client for a
bucket sends `HeadBucket` and caches a regional client when the response carries
`x-amz-bucket-region`; without that header it returns the general client without
caching, so later calls can probe again
`[SRC s3fs/core.py:452-456; s3fs/utils.py:30-55 @ 62f45e6]`.

**Single object or folder.** A URI that does not end in `/` and has no glob is
first checked as a single object, through s3fs's `info`: `HeadObject`, then a
one-key `Delimiter` listing if no object answers
`[SRC src/datachain/lib/listing.py:509-524; src/datachain/fs/utils.py:88-109 @ 8b7e923]`
`[SRC s3fs/core.py:1759-1805 @ 62f45e6]`.
If an object exists, the URI selects that object and nothing is listed
`[SRC src/datachain/lib/dc/storage.py:528-536 @ 8b7e923]`; otherwise the URI is
listed as the folder `uri/`
`[SRC src/datachain/lib/listing.py:453-474; src/datachain/client/fsspec.py:978-982 @ 8b7e923]`.

## Scope: what a URI lists

Brace expressions are expanded first, then each URI is split at its first path
segment with a glob character into a base folder and a pattern
`[SRC src/datachain/lib/dc/storage_pattern.py:39-99; src/datachain/lib/dc/storage_pattern.py:121-141 @ 8b7e923]`.

- **`read_storage`** always lists (or reuses) the whole base prefix and applies the
  pattern, `recursive` and current-version selection as row filters on the chain
  `[SRC src/datachain/lib/dc/storage.py:295-327 @ 8b7e923]`.
- **`list_storage`** computes a scope per base: none (the whole prefix) for a plain
  recursive URI; one level for `recursive=False` without a pattern; for a pattern,
  the common literal head of its alternatives, one level unless the pattern
  descends (`/` or `**`), and the whole prefix when a descending pattern has no
  literal head `[SRC src/datachain/lib/dc/storage_pattern.py:163-199 @ 8b7e923]`.
  If any URI on a base needs the whole prefix, all of that base's scans are merged
  into one whole scan `[SRC src/datachain/lib/dc/storage.py:546-557 @ 8b7e923]`.
  A one-level scope uses a `Delimiter` listing without child processes; other
  scopes and whole scans use the prefix listing below
  `[SRC src/datachain/lib/listing.py:105-121; src/datachain/client/fsspec.py:996-1011 @ 8b7e923]`.

Globs match folder by folder, so a literal S3 prefix that does not end at `/` has
no plain-URI spelling; which glob reproduces it is left to qualification.

## Parallel key-range listing

A prefix listing runs one `RangeListing`, with a child-process pool when one is
configured `[SRC src/datachain/client/fsspec.py:996-1003 @ 8b7e923]`. Its intended
invariants, per its docstring: ranges `(lo, hi]` cover the listing without
overlap, `hi` only shrinks, and a token advances only after its page is accepted
`[SRC src/datachain/client/ranges.py:167-177 @ 8b7e923]`. Splitting is on by
default and off when `DATACHAIN_RANGE_LISTING=0`
`[SRC src/datachain/client/ranges.py:200-201 @ 8b7e923]`; it is also skipped
whenever the client does not list in key order (predicate 2 above)
`[SRC src/datachain/client/ranges.py:355-356 @ 8b7e923]`. A listing can still stay
one chain when it is short or no split key qualifies.

**Start and folder cut.** The listing starts as one range `("", open)`
`[SRC src/datachain/client/ranges.py:194 @ 8b7e923]`. After that range's first
page, when the page has a continuation token and splitting is allowed
`[SRC src/datachain/client/ranges.py:310-314 @ 8b7e923]`, a cut is attempted
unless the listing is a level listing, the client does not name folders (S3 does
`[SRC src/datachain/client/s3.py:730-734 @ 8b7e923]`) or the page had no last key.
The cut is one `Delimiter="/"` request starting after the page's last key; a
failed request or a truncated answer skips it. Otherwise, if the answer's first
object key, or any returned folder that does not contain the page's last key,
sorts at or before that last key, splitting is turned off. Otherwise the folders
past the last key, taken at a stride so at most the range cap remain, seed one
range each (from a folder to the next, the last open); when at least one is seeded, the first range's
`hi` becomes the first seeded folder
`[SRC src/datachain/client/ranges.py:269-301 @ 8b7e923]`.

**Splitting.** When a page with a continuation token is accepted and its last key
lies inside the range and past its start, a range that has a start key or has
read more than one page may split: up to two candidate keys, each added only
while open ranges are below the cap; each accepted key becomes the start of a new
range up to the range's current `hi`, which then moves down to it
`[SRC src/datachain/client/ranges.py:329-370 @ 8b7e923]`. Candidates
`[SRC src/datachain/client/ranges.py:142-164 @ 8b7e923]`:

- a range of age four pages or fewer (counting its parents') computes one
  candidate, limited to four widths of its last page when that page has a
  positive width;
- an older range computes a first candidate limited to age times its distance
  from its start key (unlimited for the initial range, which has none), then a
  second limited to age squared widths of its last page, using the first accepted
  candidate as its upper bound.

Each candidate `[SRC src/datachain/client/ranges.py:94-139 @ 8b7e923]` is the
numeric midpoint between the last key read and `hi` (or the end of the prefix's
key space), reading keys as base-(n+1) numbers with zero padding over an alphabet
of the characters of page-ending keys that advanced inside their range, plus those of the bounds, the
measuring key and the prefix. When a measuring key is given and sorts strictly
before the last key, the midpoint is capped at that many widths ahead, and no
candidate is returned when less than two widths remain; otherwise it is
unlimited. The result is shortened to its shortest prefix that sorts after the
last key and rejected unless it lies strictly inside the range, starts with the
listing prefix, and its first character after the prefix is outside Unicode
categories Mn, Me, Cf, Lm and Sk.

**Width.** `max_ranges` is 64 when a pool with at least one slot is configured
(whether or not children have started) and 16 otherwise
`[SRC src/datachain/client/ranges.py:18-20; src/datachain/client/ranges.py:196 @ 8b7e923]`.
One worker task per slot reads ranges from a queue, each with one page fetch in
flight `[SRC src/datachain/client/ranges.py:208-209; src/datachain/client/ranges.py:236-257; src/datachain/client/ranges.py:303-327 @ 8b7e923]`,
so `max_ranges` bounds concurrent range-page fetches. Open (queued plus active)
ranges are usually held below the cap by the split check, but a folder cut can
seed up to the cap in addition to the initial range. Requests the parent sends
itself (page fetches no child took, the cut, boundary probes) also pass a
16-permit semaphore
`[SRC src/datachain/client/ranges.py:205; src/datachain/client/ranges.py:248-257; src/datachain/client/ranges.py:275-279; src/datachain/client/ranges.py:385-389 @ 8b7e923]`.
Outside these bounds: the version and region probes, and one warm-up request per
child `[SRC src/datachain/client/listing_worker.py:291-292; src/datachain/client/listing_worker.py:336-349 @ 8b7e923]`.
The S3 connection pool defaults to 64 but keeps a caller's
`max_pool_connections` `[SRC src/datachain/client/s3.py:867-870 @ 8b7e923]`, and
the configuration travels to children
`[SRC src/datachain/client/listing_worker.py:151-156 @ 8b7e923]`; a smaller pool
can throttle, a larger one should add nothing beyond the slots (*inferred*).

**Child processes.** The configured maximum is `min(8, usable CPUs)` when the
interpreter has an executable path, is not frozen and sees more than one usable
CPU (affinity and cgroup quota), else zero
`[SRC src/datachain/client/listing_worker.py:29-31; src/datachain/utils.py:482-495 @ 8b7e923]`.
A recursive prefix listing creates a pool with that capacity, sized to zero if
the client configuration does not pickle
`[SRC src/datachain/client/fsspec.py:996-1003; src/datachain/client/listing_worker.py:151-162 @ 8b7e923]`.
Children are spawned only when a page reaches the split step after at least
10,000 rows have been handed over
`[SRC src/datachain/client/ranges.py:21-24; src/datachain/client/ranges.py:349-352 @ 8b7e923]`.
Each is a new interpreter (`sys.executable -c`) in its own session, ignoring
SIGINT, that builds the parent's client and makes one warm-up request before it
takes work; a child that fails to start or warm up is not used
`[SRC src/datachain/client/listing_worker.py:58-89; src/datachain/client/listing_worker.py:170-205; src/datachain/client/listing_worker.py:270-349 @ 8b7e923]`.
The number available can therefore be anywhere from zero to the maximum.
Dispatch `[SRC src/datachain/client/listing_worker.py:207-244 @ 8b7e923]`: each
range page goes to the available child with the fewest pending replies; when no
child is available or its input is closing, the parent fetches the page itself.
A reply not received within `DATACHAIN_LISTING_REPLY_TIMEOUT` (default 300 s) gets
one further second; if it is still missing, that child is killed and dropped and
the parent fetches the page `[SRC src/datachain/client/listing_worker.py:32-35 @ 8b7e923]`.
A child that fails a page sends an empty reply and is then dropped; the parent
fetches that page.

## Guards

Each guard detects one symptom and raises or disables splitting. None of them
certifies that a listing is complete.

- **Range filter.** Rows are kept only for valid keys in `(lo, hi]`; the filter
  also records the first key past `lo`, the first past `hi`, and whether keys came
  in order `[SRC src/datachain/client/ranges.py:42-67 @ 8b7e923]`.
- **Boundary check.** For a boundary between two ranges, the lower range reports
  the first key it saw past the boundary and the upper range reports its first
  key past its start (or an empty value when it ended without one)
  `[SRC src/datachain/client/ranges.py:263-266 @ 8b7e923]`. Only when both have
  reported is anything compared; a boundary one side never reports is never
  checked, and nothing sweeps unchecked boundaries. If the upper key is non-empty
  and sorts at or before the lower key, the check accepts without further
  validation. Otherwise the parent asks the server for the first key after the
  boundary; only if that is empty or sorts after the lower key does a second probe
  ask whether the lower key still exists (the first key listed under it as a
  prefix equals it). If so, the listing raises; if not, it continues
  `[SRC src/datachain/client/ranges.py:372-396 @ 8b7e923]`. The check therefore
  catches one apparent skip and does not tell all concurrent mutations or server
  faults apart.
- **Order.** A page whose first key sorts before its range's start (the server
  ignored the start) turns splitting off without raising; such keys fall outside
  `(lo, hi]` and make no rows. A page out of order internally, or starting before
  what its range had already read, turns splitting off, or raises if the listing
  has already split
  `[SRC src/datachain/client/ranges.py:335-339; src/datachain/client/ranges.py:398-407 @ 8b7e923]`.
- **Repeated token.** A page that returns the same non-`None` token it was asked
  with raises; longer token cycles are not detected. Probes have their own
  repeated-token check `[SRC src/datachain/client/ranges.py:258-262; src/datachain/client/fsspec.py:1035-1047 @ 8b7e923]`.

**Over-read.** S3 cannot stop a request at `hi`, so a bounded range's last page
can contain keys past `hi`; they make no rows there, and the range stops after a
page whose last key is past `hi`
`[SRC src/datachain/client/fsspec.py:1020-1033; src/datachain/client/ranges.py:341-345 @ 8b7e923]`.
For a static source listed in order with correct pagination, those keys belong to
the next range (*inferred* from the intended invariants); actual completeness is
unverified. Upstream issue
[#2050](https://github.com/datachain-ai/datachain/issues/2050), open on
2026-12-16, reports the extra requests this causes on upstream's own workloads.

## Response parsing

On a listing session DataChain created, a custom response parser is installed
`[SRC src/datachain/client/s3.py:409-419; src/datachain/client/s3.py:674-712 @ 8b7e923]`;
a caller-supplied session keeps its own parser. aiobotocore sends a response with
status below 301 to `_do_parse` and higher statuses to the error parsers, then
copies the response status into `HTTPStatusCode`
`[SRC aiobotocore/parsers.py:39-63; aiobotocore/parsers.py:194-197 @ 65f5b5a]`.
DataChain's `_do_parse` handles only non-empty `ListObjectsV2` and
`ListObjectVersions` bodies, others going to the standard parser
`[SRC src/datachain/client/s3.py:365-387 @ 8b7e923]`:

- **Pattern path** (inside a listing request, while the client has not declined
  three pages before any pattern success): a page in exactly S3's layout has its
  entries read by regular expressions into `FileRow` tuples and the rest of the
  page by ElementTree. A page outside that layout, or a `ValueError` while
  converting an entry, falls back
  `[SRC src/datachain/client/s3.py:204-305; src/datachain/client/s3.py:322-362; src/datachain/client/s3.py:1158; src/datachain/client/s3.py:1169-1176 @ 8b7e923]`.
- **ElementTree path**: the whole body is read by ElementTree. A body that does
  not parse, or whose root is `Error`, is given status 500.

botocore copies a parsed status onto the HTTP response before retry
classification and treats 500 as retryable, so such a page is eligible for retry within the
attempt budget and retry quota
`[SRC botocore/handlers.py:1341-1351; botocore/handlers.py:1600; botocore/retries/standard.py:491; botocore/retries/standard.py:513-520 @ ece3056]`.
botocore requests URL-encoded keys; DataChain decodes them on the pattern path
when the page says `EncodingType=url`, and botocore's after-call handlers decode
them on the ElementTree path
`[SRC botocore/handlers.py:822-827; botocore/handlers.py:1567-1574; botocore/handlers.py:847-895; botocore/handlers.py:1637-1638 @ ece3056]`
`[SRC src/datachain/client/s3.py:318-331 @ 8b7e923]`.

## Buffers and memory

- **Engine to caller**: one queue of at most 32 pages
  `[SRC src/datachain/client/fsspec.py:395-424 @ 8b7e923]`; the synchronous
  wrapper pulls one page at a time, so a slow consumer stalls the engine
  `[SRC src/datachain/asyn.py:205-231 @ 8b7e923]`.
- **Per range**: a parsed page waiting for the queue and the next page in flight
  `[SRC src/datachain/client/ranges.py:303-327 @ 8b7e923]`. A queue-and-worker
  estimate of about 160 pages of 1,000 rows at 64 slots excludes pages the caller
  holds, serialized child replies and other state (*inferred*; no measurement).
- **Bookkeeping**: the boundary record keeps an entry per reported boundary and is
  never pruned; the split alphabet grows from accepted page-ending keys
  `[SRC src/datachain/client/ranges.py:197; src/datachain/client/ranges.py:203-204; src/datachain/client/ranges.py:346-347; src/datachain/client/ranges.py:376-379 @ 8b7e923]`.
- **Collecting calls** (`to_list`, `to_arrow`, `to_pandas`, `to_objects`) hold every
  row `[SRC docs/guide/listing-storage.md:39 @ 8b7e923]`.

## Retries and timeouts

DataChain replaces the session's default retry mode with `adaptive` and its
default maximum attempts with 11
`[SRC src/datachain/client/s3.py:706-712 @ 8b7e923]` (#2243, first released in
0.62.9). Each setting resolves separately:

- **Mode**: a `retries` dictionary with `mode` in the client configuration wins;
  otherwise the configuration store, whose chain returns the first non-`None` of
  `AWS_RETRY_MODE`, the config file and the default that DataChain replaced
  `[SRC botocore/args.py:632-644; botocore/configprovider.py:171; botocore/configprovider.py:436-455; botocore/configprovider.py:730-749 @ ece3056]`.
- **Attempts**: `retries.total_max_attempts` wins; else `retries.max_attempts`,
  which counts retries and becomes total attempts plus one; else the store's
  `max_attempts` (total attempts: `AWS_MAX_ATTEMPTS`, the config file, then the
  default DataChain appended, since botocore's chain has none)
  `[SRC botocore/args.py:600-630; botocore/configprovider.py:175 @ ece3056]`.

aiobotocore builds client arguments through botocore's computation, and in
adaptive mode registers a new rate limiter per client
`[SRC aiobotocore/args.py:14-40; aiobotocore/client.py:155-188; aiobotocore/retries/adaptive.py:19-55 @ 65f5b5a]`,
so the parent and each child throttle independently. s3fs sets a 5-second connect
and 15-second read timeout unless `config_kwargs` gives its own
`[SRC s3fs/core.py:361-363; s3fs/core.py:578-584; s3fs/core.py:638-662 @ 62f45e6]`.
Beyond botocore's retries, a page is re-issued only when the parent takes over
from a child.

## Credentials and anonymous access

With `anon=None` (the default), two mechanisms may choose unsigned requests:

1. **Entry point.** When no backend has an explicit `anon` or explicit
   credentials, the unique buckets are probed in turn, stopping at the first that
   does not answer as anonymous; only if all do is `anon=True` set
   `[SRC src/datachain/lib/storage_config.py:7-84 @ 8b7e923]`. Per bucket: an
   anonymous `HeadBucket`; 200 means anonymous and 404 not found; 401, 403 (and 400
   when anonymous) lead to a signed `HeadBucket`; any other status, including 301,
   raises `[SRC src/datachain/client/s3.py:131-146; src/datachain/client/s3.py:884-923 @ 8b7e923]`.
2. **Filesystem.** If `anon` is still `None`, a DataChain-created session goes
   anonymous when botocore finds no credentials, and while anonymous re-checks at
   most once a minute (sooner on an explicit refresh); with a caller-supplied
   session and no explicit credentials, it goes anonymous when that session
   yields none
   `[SRC src/datachain/client/s3.py:674-705; src/datachain/client/s3.py:112-128 @ 8b7e923]`.

So with `anon=None` and no discoverable credentials, requests can go unsigned
without the caller saying so. Passing `anon=True` or `anon=False` bypasses both
`[SRC src/datachain/lib/storage_config.py:71-80 @ 8b7e923]`. No path that retries a
denied signed listing request anonymously was found (absence by reading).
Endpoint, region and credentials go in `client_config`, which accepts boto key
names `[SRC src/datachain/client/s3.py:780-819 @ 8b7e923]`.

## Output

A row is a `FileRow` with `source, path, size, version, etag, is_latest,
last_modified, location, md5, is_deleted`
`[SRC src/datachain/lib/file.py:1357-1371 @ 8b7e923]`. For a listed S3 object:

- key, size, and ETag with quotes stripped;
- `last_modified` parsed with `datetime.fromisoformat`, falling back to botocore's
  parser; S3's `...Z` timestamps become UTC-aware datetimes under Python 3.11+
  (language behaviour, not anchored), but awareness is not enforced `[SRC src/datachain/client/s3.py:153-157 @ 8b7e923]`;
- `version` empty from `ListObjectsV2`; from `ListObjectVersions`, the version id,
  with `null` cleared on the latest version and kept on noncurrent ones
  `[SRC src/datachain/client/s3.py:335-354; src/datachain/client/s3.py:1210-1226 @ 8b7e923]`;
- delete markers as rows with `is_deleted=True` and `is_latest=False`
  `[SRC src/datachain/client/fsspec.py:503-509 @ 8b7e923]`, removed by the
  latest-only selection unless `versions="all"`
  `[SRC src/datachain/lib/dc/storage.py:502-516; src/datachain/lib/dc/storage.py:322-327; src/datachain/lib/listing.py:170-176 @ 8b7e923]`;
- no storage class: the patterns skip `StorageClass`
  `[SRC src/datachain/client/s3.py:227-237 @ 8b7e923]`.

A single-object URI goes through `HeadObject` instead and takes a version id from
it when the filesystem is version-aware
`[SRC src/datachain/client/fsspec.py:359-368; src/datachain/client/s3.py:1228-1241 @ 8b7e923]`.
For the study's five fields DataChain supplies key, size, ETag and mtime; storage
class would be `-`. Rows arrive in completion order across ranges (*inferred*).

## What it drops

- Keys ending in `/` (any size) and keys starting with `/`; keys with `//` inside
  are kept `[SRC src/datachain/client/fsspec.py:488-496; src/datachain/client/ranges.py:56-67 @ 8b7e923]`.
  Leading-slash support is upstream issue
  [#2040](https://github.com/datachain-ai/datachain/issues/2040), open on
  2026-12-16.
- Noncurrent versions and delete markers, unless `versions="all"`.
- Rows outside a URI's pattern or level.

**Empty scopes.** `RangeListing.run` raises `FileNotFoundError` when the prefix is
non-empty and no page carried an object key; a key the range filter then dropped
still counts, and a delimiter page holding only folders does not
`[SRC src/datachain/client/ranges.py:217-218; src/datachain/client/ranges.py:333-334; src/datachain/client/s3.py:1189-1207 @ 8b7e923]`.
An empty prefix (the bucket root) never raises through that guard. A scoped
`list_storage` scan catches that error and asks whether the enclosing folder
holds any key at all; it raises only when that folder is not the bucket root and
holds none (a missing bucket raises from the probe itself), so an empty selection
inside an existing folder returns zero rows
`[SRC src/datachain/lib/listing.py:116-130; src/datachain/client/fsspec.py:1013-1015 @ 8b7e923]`.

## Restart, reuse and cleanup

There is no persisted range cursor: range state lives in memory
`[SRC src/datachain/client/ranges.py:179-206 @ 8b7e923]`, and a fresh scan starts
over. A later `read_storage` may instead reuse an earlier complete snapshot
([Snapshot reuse](#two-products)). A new snapshot table is renamed into place
first, then its catalog version is completed in a separate call
`[SRC src/datachain/lib/listing.py:797-801 @ 8b7e923]`.

Cleanup is best-effort and depends on how the process stops:

- **An exception unwinding through the engine** runs its `finally`: tasks are
  cancelled, children killed, and the engine waits a few seconds for them
  `[SRC src/datachain/client/ranges.py:219-234; src/datachain/client/listing_worker.py:246-257 @ 8b7e923]`.
  The public iterator is an `itertools.chain` over a generator
  `[SRC src/datachain/lib/dc/storage.py:483-485 @ 8b7e923]`; when an exception
  such as `KeyboardInterrupt` unwinds the synchronous wrapper, or the generator is
  finalized, the wrapper cancels the pending fetch and schedules the async
  generator's close, without waiting, and only while the loop is running
  `[SRC src/datachain/asyn.py:226-231; src/datachain/client/fsspec.py:422-424 @ 8b7e923]`.
- **`read_storage` failure**: on an exception the writer tries to release its
  reservation (errors suppressed) and drops its temporary table if it had created
  one `[SRC src/datachain/lib/listing.py:726-735; src/datachain/lib/listing.py:802-808 @ 8b7e923]`.
- **Interpreter exit**: an `atexit` hook kills children still alive
  `[SRC src/datachain/client/listing_worker.py:110-114 @ 8b7e923]`.
- **Abrupt termination** (SIGKILL, out-of-memory kill): no Python cleanup runs.
  On Linux each child requested `PR_SET_PDEATHSIG` with SIGKILL at start, so the
  kernel kills it when the parent dies; this is not portable
  `[SRC src/datachain/client/listing_worker.py:67-70 @ 8b7e923]`. A `read_storage`
  listing can leave a reserved version and a temporary table, depending on how
  far it got; what a later call does with them was not examined.

## Knobs

| Setting | Default | Effect |
| --- | --- | --- |
| `versions` | `True` | API selection and row filtering ([above](#which-s3-requests-it-sends)) |
| `anon` | `None` | Auto-detection ([Credentials](#credentials-and-anonymous-access)); `True`/`False` explicit |
| `client_config` | session's, else `{}` | Endpoint, region, credentials, `version_aware`, `config_kwargs` (retries, timeouts, `max_pool_connections`, addressing style) |
| `recursive`, globs, braces | `True`, none | Change the selected population ([Scope](#scope-what-a-uri-lists)); not tuning |
| `update` (`read_storage`) | `False` | `True` writes a new snapshot |
| `DATACHAIN_RANGE_LISTING` | on | `0` disables splitting |
| `DATACHAIN_LISTING_REPLY_TIMEOUT` | 300 s | Child reply wait, plus a one-second grace |
| CPU affinity, cgroup quota | — | Configured child maximum and slot cap ([Width](#parallel-key-range-listing)) |
| `DATACHAIN_DIR`, `DATACHAIN_ROOT_DIR`, `DATACHAIN_WAREHOUSE`, `in_memory` | default persistent SQLite | Where snapshots live |
| `DATACHAIN_NO_ANALYTICS` | unset (telemetry on) | Disables telemetry `[SRC src/datachain/telemetry.py:12-27 @ 8b7e923]` |
| `AWS_RETRY_MODE`, `AWS_MAX_ATTEMPTS` | DataChain's defaults | Override them ([Retries](#retries-and-timeouts)) |

Accepted but ineffective for the listing: `read_storage(settings=...)`; the
snapshot writer takes no settings
`[SRC src/datachain/lib/listing.py:670-672 @ 8b7e923]`. Internal constants that are
not settings: page size 1,000, slot caps 16/64, child start at 10,000 rows, and
`FETCH_WORKERS = 100`, which serves the older per-directory walk that S3 no longer
uses `[SRC src/datachain/client/fsspec.py:50; src/datachain/client/fsspec.py:426-465; src/datachain/client/fsspec.py:978-982 @ 8b7e923]`.

## What changed since the October entry

#2027 merged 2026-10-21 and first shipped in 0.62.0; #2051 merged 2026-10-26 as
`dc.list_storage()` and first shipped in 0.62.1 (GitHub PR records; `git tag
--contains` on the merge commits).

| October claim | At 0.63.4 |
| --- | --- |
| One flat pagination chain by default | **Overturned.** Splitting is on by default where the key-order predicate allows; it is disabled by `DATACHAIN_RANGE_LISTING=0`, never occurs on short listings or without a qualifying split key, turns off when the server ignores a start key or returns keys out of order before a split, and raises on out-of-order keys after one |
| Unbounded result queue; two-page S3 page queue | **Overturned.** A 32-page queue; one page held and one in flight per active range |
| Turn version listing off with `client_config={"version_aware": False}` | **Corrected.** That still works; the public switch is `versions=False`, and a never-versioned bucket uses `ListObjectsV2` under the default (#2210) |
| `_is_valid_key` drops leading slash, trailing slash and `//` | **Corrected.** Interior `//` is kept (#2037) |
| Range engine with split-time probes | **Re-derived.** No split-time probe; a folder cut seeds ranges (#2224), and one-key probes serve boundary checks and child warm-ups |
| Children resume after a held key group | **Overturned.** Children fetch single pages; the parent takes over a page a child did not answer |
| Snapshot written through a UDF | **Changed.** Written directly (#2222); chain settings do not reach it |
| `dc.listing(uri)` unreleased | **Shipped** as `dc.list_storage()` |
| Delete markers proposed (#2052) | **Shipped** under `versions="all"` |

## Upstream statements about performance and Swath

All upstream claims, dated and linked; none is a study record or a ranking.

- **PR #2027 comparison comment**
  ([link](https://github.com/datachain-ai/datachain/pull/2027#issuecomment-6128223196);
  created 2026-10-12, last edited 2026-10-18, read 2026-12-16). Columns: S3, GCS
  and Azure at 257K objects; S3 "2M current objs"; S3 "10M object versions". Its
  DataChain S3 figures are 15 s, 44 s and 228 s; Swath's are 11 s, 45 s and "no
  versioning". The October entry recorded 17 / 47 / 174 from the same comment as
  read on 2026-10-15, before the last edits. The comment says leading-slash and
  `//` drops were fixed; at 0.63.4 only `//` is.
- **[`docs/benchmarks.md` at 0.63.4](https://github.com/datachain-ai/datachain/blob/8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257/docs/benchmarks.md)**.
  Its "Comparison with dedicated listing tools" section repeats the comment's S3
  figures for DataChain and Swath (257K: 15 s and 11 s; current objects, labelled
  2.03M: 44 s and 45 s; versions, labelled 10.5M: 228 s and "No version listing in this comparison") with a different
  tool set, and says the DataChain arm is `read_storage` including the dataset
  write, that "the near tie with swath is not evidence of a dependable speed
  advantage", that no per-tool command, version and repetition ledger is
  included, and that tools which failed on particular keys are omitted
  `[SRC docs/benchmarks.md:31-80 @ 8b7e923]`. Separate workloads, not in the
  comment: a GOES inventory against a serial boto3 paginator (1.68M and 9.8M
  objects) `[SRC docs/benchmarks.md:10-29 @ 8b7e923]`, and `read_storage` against
  `list_storage` on 2.03M S3 and 6.5M GCS objects plus two scoped-listing examples
  `[SRC docs/benchmarks.md:82-110 @ 8b7e923]`.
- **PR #2224** ([link](https://github.com/datachain-ai/datachain/pull/2224), merged
  2026-11-19) reports `list_storage` at 6.8 s and Swath at 2.7 s on a 1.67M-object
  public prefix, measured 2026-11-16 on 8 vCPU; no Swath version is stated.
- **PR #2045** ([link](https://github.com/datachain-ai/datachain/pull/2045), closed
  unmerged 2026-10-15, "Speedup listing 2 - swath ideas") lists "better midpoints
  for large buckets" with a link to Swath; its closing comment says "All moved to
  #2027". This is public attribution of an idea, not evidence of shared code or
  behaviour.

These comparisons differ from this study's: the DataChain arm often includes a
catalog write, DataChain drops folder markers and leading-slash keys, and no
pinned Swath version or command is given.

## Recovery and output responsibilities

A one-shot comparison should not credit or charge either tool for a contract the
measured mode lacks. Both sides are conditional:

| Boundary | DataChain 0.63.4 | Swath v0.6.0 |
| --- | --- | --- |
| Saved progress | None: range state is in memory `[SRC src/datachain/client/ranges.py:179-206 @ 8b7e923]` | A journal only for runs that can keep one: an output directory, a source declaring resume capability, journaling not turned off; an S3 run with an object-count cap or through an unidentified supplied client is not resumable `[SRC internal/source/s3/open.go:194-203; internal/inventory/journal.go:144-175; internal/inventory/journal.go:349-352 @ 4428c7c]` |
| After an interruption | A fresh scan starts over, or `read_storage` reuses an earlier snapshot | Resume is refused unless the saved state is usable, its identity matches and recovery of the saved parts succeeds; when accepted, the source restarts after the last published part's maximum key `[SRC internal/inventory/journal.go:452-467; internal/inventory/inventory.go:948-952; internal/inventory/journal.go:1149-1157 @ 4428c7c]` |
| Text output | `list_storage` streams rows; an interrupted run leaves an incomplete stream | Text output excludes a dataset directory and resume `[SRC internal/inventory/inventory.go:438-447 @ 4428c7c]`; an interrupted run leaves an incomplete stream |
| Dataset completion | `read_storage` renames its table, then completes the catalog version | A local dataset is completed by installing its manifest after the parts are published `[SRC internal/dataset/publish.go:482-512 @ 4428c7c]` |

For streamed text the two are alike: neither saves progress, and either can leave
an incomplete stream on stdout. This compares documented and coded
responsibilities, not measured recovery.

## Risks and open questions

Each is developed in the section linked; none has been observed.

1. Folder markers and leading-slash keys are not emitted ([What it drops](#what-it-drops)).
2. Glob and brace characters in a prefix are interpreted, and a prefix not ending
   at `/` has no plain-URI spelling ([Scope](#scope-what-a-uri-lists)).
3. With `anon=None`, requests can go unsigned ([Credentials](#credentials-and-anonymous-access)).
4. `read_storage` can reuse a snapshot ([Two products](#two-products)).
5. The default `versions=True`, the folder cut, boundary probes and child
   warm-ups add request shapes the study's `ListObjectsV2`-only replay server may
   not serve or prices differently.
6. Children run in their own sessions and must fall inside the measured cgroup.
7. Completeness, throughput and memory at scale are `unverified`.
