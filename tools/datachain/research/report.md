# DataChain 0.63.4: how it lists S3

Public source, documentation and upstream discussion read on 2026-12-16. This is
**not a run record**: no DataChain subject has been executed, built into the toolbox
or benchmarked by this study. Source establishes mechanisms and risks, never
observed behaviour; speed, completeness at scale and memory stay `unverified`.
Upstream benchmark figures are reported as dated upstream claims and are not
adopted. Varve maintains this study and builds Swath; Swath gets no different
evidence standard, and where upstream compares itself with Swath that is reported
as upstream's statement.

Inline source labels (`SRC path:lines @ commit`, in square brackets) cite the frozen source. `8b7e923` is DataChain
0.63.4; `4428c7c` is Swath v0.6.0, cited only in
[Recovery and output responsibilities](#recovery-and-output-responsibilities).
Statements marked *inferred* follow from reading the code but are not spelled out
in it.

This report supersedes the October 2026 entry
([PR #30](https://github.com/varveio/s3-listing-study/pull/30)), which described
release 0.60.0 and two separately pinned upstream proposals. Both proposals have
since shipped, so the released engine is described here once.
[What changed since the October entry](#what-changed-since-the-october-entry)
lists the claims that were overturned, added or dropped.

## Identity and scope

| Fact | Value | Provenance |
| --- | --- | --- |
| Upstream | [datachain-ai/datachain](https://github.com/datachain-ai/datachain), Apache-2.0, Python | GitHub repository record, read 2026-12-16 |
| Release | [0.63.4](https://github.com/datachain-ai/datachain/releases/tag/0.63.4), GitHub release published 2026-12-14T11:18:44Z; latest release when checked | `gh release list`, 2026-12-16 |
| Tag | `0.63.4`, a lightweight tag on commit `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257` (committed 2026-12-14) | `git ls-remote`, `git cat-file -t` on a clone |
| Upstream `main` | `d5512ddcbc60504c91b478b2739355fb5fe934a8` when checked, already past the tag: a different subject | `git ls-remote`, 2026-12-16 |
| Wheel | `datachain-0.63.4-py3-none-any.whl`, sha256 `301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995`, uploaded 2026-12-14T11:49:57Z | PyPI JSON API; digest recomputed locally on the downloaded file |
| Source archive | `datachain-0.63.4.tar.gz`, sha256 `3f4471a502af81a016428bb32b88afecbca36f45f96252977751efb19a41affa` | PyPI JSON API |
| Wheel against tag | The installed wheel's `datachain/` package is byte-identical to the tag's `src/datachain/` (`diff -rq`, bytecode caches excluded) | Local comparison, 2026-12-16 |
| Python | `>=3.11` | `[SRC pyproject.toml:20 @ 8b7e923]` |

**Listing dependencies.** Upstream ships no lockfile; `pyproject.toml` gives ranges
only (`fsspec>=2024.2.0`, `s3fs>=2026.6.0`) `[SRC pyproject.toml:35-38 @ 8b7e923]`.
A resolution of `datachain==0.63.4` for CPython 3.11 on x86-64 Linux with
`uv pip compile --exclude-newer 2026-12-16T00:00:00Z` gives **s3fs 2026.9.0,
aiobotocore 3.10.0, botocore 1.43.117, fsspec 2026.9.0, aiohttp 3.14.5** in a
closure of 145 packages (the closure includes pandas, pyarrow 26.0.1, SQLAlchemy
2.1.10, litellm and huggingface_hub, which the listing path does not need but the
package requires). This is a dated resolution, not an upstream pin; the capsule
step must lock its own closure.

**Scope.** The subject is S3 listing through the two public Python entry points.
GCS and Azure share the range engine (`GCSClient` and `AzureClient` subclass
`RangeListedClient`, with 5,000-entry pages)
`[SRC src/datachain/client/gcs.py:280-286; src/datachain/client/azure.py:599-603 @ 8b7e923]`
and are out of scope here. Local, Hugging Face and HTTP storages do not use it.

## Two products: `list_storage` and `read_storage`

Both public functions take the same URIs and share one listing engine; they differ
in what they produce.

- **`dc.list_storage(uri, *, recursive=True, versions=True, anon=None, client_config=None, session=None, in_memory=False)`**
  returns a `Listing` object. Iterating it lists the storage and yields `FileRow`
  tuples page by page; nothing is saved, and every iteration lists again
  `[SRC src/datachain/lib/dc/storage.py:351-421; src/datachain/lib/dc/storage.py:483-516 @ 8b7e923]`.
  `to_list()`, `to_arrow()` and `to_pandas()` collect every row; `save()` runs the
  `read_storage(update=True)` path
  `[SRC src/datachain/lib/dc/storage.py:559-629 @ 8b7e923]`. Upstream's guide
  states the same split `[SRC docs/guide/listing-storage.md:7-14 @ 8b7e923]`.
- **`dc.read_storage(uri, ...)`** returns a `DataChain` over a *listing dataset*: a
  saved snapshot in DataChain's catalog. It selects an existing snapshot or
  attaches a function that writes one
  `[SRC src/datachain/lib/dc/storage.py:679-744 @ 8b7e923]`. The writer streams the
  same pages into a new warehouse table in 50,000-row batches, computes a row
  digest and count, and renames the table into place only when the listing
  completes `[SRC src/datachain/lib/listing.py:670-808 @ 8b7e923]`. The default
  warehouse is SQLite `[SRC src/datachain/catalog/loader.py:64-90 @ 8b7e923]`,
  under `DATACHAIN_DIR` (or a `.datachain` directory found from the working
  directory, reusing an ancestor's inside a Git project)
  `[SRC src/datachain/utils.py:59-125 @ 8b7e923]`.

`read_storage` is therefore a listing **plus** a catalog materialisation, which a
standalone lister does not do. A `read_storage` call without `update=True` reuses a
non-expired snapshot of the same URI or of an enclosing prefix instead of listing
`[SRC src/datachain/lib/listing.py:527-591 @ 8b7e923]`; snapshots expire after four
hours `[SRC src/datachain/lib/listing.py:46; src/datachain/lib/listing.py:65-72 @ 8b7e923]`.
A re-listing whose rows digest to the previous version's is discarded and only
restarts that version's expiry `[SRC src/datachain/lib/listing.py:752-782 @ 8b7e923]`.

## Which requests it sends on S3

**Version awareness decides the API.** Every client filesystem is created with
`version_aware=True` unless the caller says otherwise
`[SRC src/datachain/client/fsspec.py:254-258 @ 8b7e923]`. `versions=False` (or
`None`) makes the entry points pass `version_aware=False`
`[SRC src/datachain/lib/dc/storage.py:44-53; src/datachain/lib/storage_config.py:81-84 @ 8b7e923]`.
At the start of each listing the S3 client settles the mode
`[SRC src/datachain/client/s3.py:1095-1129 @ 8b7e923]`:

| `versions` | Before the first page | Listing API |
| --- | --- | --- |
| `False` / `None` | nothing | `ListObjectsV2` |
| `True` (default) | `GetBucketVersioning`; if it is denied or unsupported, one `ListObjectVersions` with `MaxKeys=1` | `ListObjectsV2` when the bucket never had versioning (no `Status`), or on R2 and directory buckets; otherwise `ListObjectVersions`, filtered to current objects afterwards |
| `"all"` | as `True`, but a denied version listing raises | `ListObjectVersions`, every retained version and delete marker |

So the default on a versioned or once-versioned bucket enumerates every version
and discards the noncurrent ones `[SRC src/datachain/lib/dc/storage.py:502-516 @ 8b7e923]`;
upstream's guide calls `versions=True` slower for that reason
`[SRC docs/guide/listing-storage.md:41-47 @ 8b7e923]`. A current-object comparison
uses `versions=False`.

**One page request** is `ListObjectsV2` (`StartAfter` for a range's first page,
`ContinuationToken` after) or `ListObjectVersions` (`KeyMarker`/`VersionIdMarker`),
with `Prefix`, optional `Delimiter`, and `MaxKeys` of 1,000 unless a probe asks
for 1 `[SRC src/datachain/client/s3.py:1131-1168; src/datachain/client/fsspec.py:165 @ 8b7e923]`.
There is no public page-size knob. The call goes straight to the aiobotocore
client, so s3fs's own retry wrapper is not in this path (*inferred* from the call
site).

**Other requests.** With `anon=None` the entry points may probe the bucket with
`HeadBucket` first ([Credentials](#credentials-and-anonymous-access)). The S3
filesystem turns on s3fs's per-bucket region cache unless `AWS_REGION` or
`AWS_ENDPOINT_URL` is set `[SRC src/datachain/client/s3.py:872-876 @ 8b7e923]`;
in s3fs 2026.9.0 that cache resolves a bucket's region with one `HeadBucket` and is
disabled when a region or endpoint is configured (dependency source, not anchored).
A URI that does not end in `/` and contains no glob is first checked as a single
object `[SRC src/datachain/lib/listing.py:509-524 @ 8b7e923]`.

**Prefix semantics.** A plain URI is listed as a folder: `s3://b/logs` lists the
keys under `logs/`, never `logs-old/x`
`[SRC src/datachain/lib/listing.py:453-474; src/datachain/client/fsspec.py:978-982 @ 8b7e923]`.
A glob such as `s3://b/logs*` narrows the request prefix to its literal head and
filters the rows
`[SRC src/datachain/lib/dc/storage_pattern.py:163-181; src/datachain/lib/dc/storage.py:518-557 @ 8b7e923]`.
A study target prefix that is not on a `/` boundary therefore needs a glob, not a
plain URI.

## Parallel key-range listing

`read_storage` and `list_storage` both reach `RangeListedClient._fetch_prefix`,
which runs one `RangeListing` over the prefix
`[SRC src/datachain/client/fsspec.py:955-1003; src/datachain/lib/listing.py:75-102 @ 8b7e923]`.
The engine's rules are stated in its docstring: ranges `(lo, hi]` cover the listing
without overlap, `hi` only shrinks, and a token advances only after its page is
accepted `[SRC src/datachain/client/ranges.py:167-177 @ 8b7e923]`.

1. **One range to start.** The listing begins with the single range `("", open)`
   `[SRC src/datachain/client/ranges.py:179-206 @ 8b7e923]`.
2. **Folder cut after the first page.** If the first page is truncated, one
   listing request with `Delimiter="/"` starting after that page's last key names
   the top-level folders. If that answer fits in one page, ranges start at those
   folders (thinned to at most the range cap) and the first range ends at the first
   folder. The cut is skipped if the folder page is truncated, and splitting is
   turned off if the answer shows the server ignored the start key
   `[SRC src/datachain/client/ranges.py:269-301 @ 8b7e923]`.
3. **Splitting as pages arrive.** After a range's first page, while fewer ranges
   are open than the cap, it hands upper parts of itself to new ranges
   `[SRC src/datachain/client/ranges.py:329-370 @ 8b7e923]`. A split key is the
   shortest key strictly between the range's last key and `hi`, computed by
   treating keys as numbers over the alphabet of characters seen so far; it
   refuses splits closer than two page-widths and keys whose first character after
   the prefix is a combining mark or similar
   `[SRC src/datachain/client/ranges.py:94-139 @ 8b7e923]`. A *young* range (four
   pages or fewer, counting its parents') splits at most four page-widths ahead; an
   older one splits at its age times the distance read from `lo`, then at its age
   squared page-widths ahead
   `[SRC src/datachain/client/ranges.py:25-26; src/datachain/client/ranges.py:142-164 @ 8b7e923]`.
4. **Width.** A range has one request in flight, so the range cap is the request
   cap: 16 when the listing runs in one process and 64 when a child-process pool
   exists. Requests issued by the parent process itself are further limited to 16
   by a semaphore
   `[SRC src/datachain/client/ranges.py:18-20; src/datachain/client/ranges.py:196; src/datachain/client/ranges.py:205 @ 8b7e923]`.
   The S3 connection pool defaults to 64 connections
   `[SRC src/datachain/client/s3.py:867-870 @ 8b7e923]`. There is no public knob
   for either number.
5. **Child processes.** With more than one usable CPU (affinity and cgroup quota)
   the pool has `min(8, CPUs)` children
   `[SRC src/datachain/client/listing_worker.py:29-31; src/datachain/utils.py:482-495 @ 8b7e923]`.
   They start once the listing has 10,000 rows and a range splits
   `[SRC src/datachain/client/ranges.py:21-24; src/datachain/client/ranges.py:349-352 @ 8b7e923]`.
   Each child is a new interpreter (`sys.executable -c`) in its own session, killed
   if the parent dies on Linux; it builds the parent's client, makes one warm-up
   request, then fetches and parses single pages on request
   `[SRC src/datachain/client/listing_worker.py:58-89; src/datachain/client/listing_worker.py:260-355 @ 8b7e923]`.
   The parent owns every range and sends each page request to the least busy child;
   a child that fails a page, dies or does not answer within
   `DATACHAIN_LISTING_REPLY_TIMEOUT` (default 300 s) is dropped and the parent
   fetches that page itself
   `[SRC src/datachain/client/listing_worker.py:32-35; src/datachain/client/listing_worker.py:147-244; src/datachain/client/ranges.py:245-257 @ 8b7e923]`.
   If the client configuration cannot be pickled, the listing runs without children
   `[SRC src/datachain/client/listing_worker.py:151-162 @ 8b7e923]`.

**Guards that fail rather than return less.** Each page's keys are kept only if
they lie in `(lo, hi]`; the first key past `lo` and past `hi` and whether keys
arrived in order are recorded `[SRC src/datachain/client/ranges.py:42-67 @ 8b7e923]`.
At each range boundary the first key seen from below must match the first key
seen from above; when they disagree, two `MaxKeys=1` probes re-ask the server, and
if a key was skipped the listing raises
`[SRC src/datachain/client/ranges.py:263-266; src/datachain/client/ranges.py:372-396; src/datachain/client/fsspec.py:1035-1047 @ 8b7e923]`.
Keys out of order turn splitting off, or raise if the listing has already split
`[SRC src/datachain/client/ranges.py:335-339; src/datachain/client/ranges.py:398-407 @ 8b7e923]`.
A server that returns the token it was given raises instead of looping
`[SRC src/datachain/client/ranges.py:258-262 @ 8b7e923]`. Splitting is never used
on R2 endpoints or S3 directory buckets (`--x-s3`), which do not list in code-point
order `[SRC src/datachain/client/s3.py:1089-1093 @ 8b7e923]`, and
`DATACHAIN_RANGE_LISTING=0` turns it off everywhere, leaving one pagination chain
`[SRC src/datachain/client/ranges.py:200-201 @ 8b7e923]`.

**Over-read.** S3 cannot end a request at `hi`, so the last page of each range
reads keys belonging to the next range and drops them
`[SRC src/datachain/client/fsspec.py:1020-1033; src/datachain/client/ranges.py:341-345 @ 8b7e923]`.
That costs requests, not rows: dropped keys are outside the range's `(lo, hi]` and
are emitted by the range that owns them (*inferred* from the coverage invariant;
not tested here). Upstream issue
[#2050](https://github.com/datachain-ai/datachain/issues/2050), opened 2026-10-15
and **still open** on 2026-12-16, reports 1.54x requests on a 2.03M-object S3
listing and 1.74x keys read on a 20.5M-object emulator; those are upstream
observations. The issue concerns billed requests and speed, not duplicated or
missing output.

## Response parsing

Listing pages are parsed by DataChain's own parser installed in the aiobotocore
session. A page shaped as S3 writes it is read by regular expressions straight into
`FileRow` tuples; anything else (comments, CDATA, unknown fields, character
references) falls back to ElementTree
`[SRC src/datachain/client/s3.py:204-305; src/datachain/client/s3.py:322-362 @ 8b7e923]`.
After three consecutive declined pages a client stops trying the patterns
`[SRC src/datachain/client/s3.py:1169-1188 @ 8b7e923]`. A page that does not parse,
or whose root is an `Error`, is reported to botocore as an HTTP 500, which botocore
retries `[SRC src/datachain/client/s3.py:365-394 @ 8b7e923]`. Keys arrive
URL-encoded and are decoded with `unquote_plus`
`[SRC src/datachain/client/s3.py:318-331 @ 8b7e923]`.

## Buffers and memory

- **Between the engine and the caller**: one queue of at most 32 pages
  (`2 * LIST_WORKERS`) `[SRC src/datachain/client/fsspec.py:395-424 @ 8b7e923]`.
  The caller pulls pages synchronously from the engine's event loop, so a slow
  consumer stalls the listing rather than growing the queue
  `[SRC src/datachain/asyn.py:205-231 @ 8b7e923]`.
- **Per range**: the page being handed over plus the next page already requested
  `[SRC src/datachain/client/ranges.py:303-327 @ 8b7e923]`. With 64 ranges and a
  full queue that is on the order of 160 pages of 1,000 rows in the parent
  (*inferred* bound; no measurement).
- **Children**: up to eight further Python interpreters, each with its own client
  and connection pool (*inferred* from the spawn path).
- **Collecting calls** (`to_list`, `to_arrow`, `to_pandas`, `to_objects`) hold every
  row, as upstream's guide says `[SRC docs/guide/listing-storage.md:39 @ 8b7e923]`.
- **`read_storage`** writes to the warehouse table in 50,000-row batches
  `[SRC src/datachain/lib/listing.py:46-55; src/datachain/lib/listing.py:736-748 @ 8b7e923]`;
  the snapshot's size lands on disk under the catalog directory, not in memory
  (*inferred*; SQLite's own caching not examined).

## Retries, throttling and timeouts

DataChain sets the botocore session's *default* retry mode to `adaptive` and its
default maximum attempts to 11 `[SRC src/datachain/client/s3.py:706-712 @ 8b7e923]`.
This came in with "S3 listing: retry SlowDown instead of failing"
([#2243](https://github.com/datachain-ai/datachain/pull/2243), first released in
0.62.9). Because only the default provider is replaced, `AWS_RETRY_MODE`,
`AWS_MAX_ATTEMPTS`, the AWS config file and an explicit
`config_kwargs={"retries": ...}` still take precedence (botocore 1.43.117
`ChainProvider.set_default_provider`; dependency source, not anchored). The
adaptive client-side rate limiter is per botocore client, so the parent and each
child throttle independently (*inferred*). There is no DataChain-level retry of a
failed page beyond botocore's, other than the parent re-issuing a page a child
failed. Connect and read timeouts are botocore's unless configured; the only
DataChain timeout in the path is the 300-second child reply timeout.

## Credentials and anonymous access

Two separate mechanisms resolve `anon=None` (the default):

1. **At the entry point.** If no backend has explicit credentials or an explicit
   `anon`, every bucket is probed: an anonymous `HeadBucket`, then a signed one unless that answered 200 or 404.
   Only when every bucket answers the anonymous probe with 200 does the call set
   `anon=True`
   `[SRC src/datachain/lib/storage_config.py:7-84; src/datachain/client/s3.py:884-923 @ 8b7e923]`.
2. **In the filesystem.** With `anon` still `None`, the S3 filesystem goes anonymous
   whenever botocore finds no credentials, and while anonymous re-checks for
   credentials at most once a minute
   `[SRC src/datachain/client/s3.py:674-705; src/datachain/client/s3.py:112-128 @ 8b7e923]`.

So a run with no discoverable credentials and `anon=None` sends unsigned requests
without saying so. No path in the listing code was found that retries a *denied
signed* request anonymously (absence by reading, not proven). Passing `anon=True` or
`anon=False` explicitly bypasses both mechanisms
`[SRC src/datachain/lib/storage_config.py:71-80 @ 8b7e923]`. Endpoint, region,
credentials and botocore configuration go in `client_config`, which accepts boto
key names (`aws_endpoint_url`, `aws_access_key_id`, `region_name`, ...)
`[SRC src/datachain/client/s3.py:780-819 @ 8b7e923]`.

## Output

A row is a `FileRow`: `source, path, size, version, etag, is_latest, last_modified,
location, md5, is_deleted` `[SRC src/datachain/lib/file.py:1357-1371 @ 8b7e923]`.
For S3 it carries the full key, size, ETag with quotes stripped, `LastModified` as
a timezone-aware datetime, and a version id only when versions were listed
`[SRC src/datachain/client/s3.py:1210-1222; src/datachain/client/s3.py:335-344 @ 8b7e923]`.
The parser matches `StorageClass` but keeps it nowhere, so **storage class is not
available** `[SRC src/datachain/client/s3.py:227-237 @ 8b7e923]`. Against the
study's five fields, DataChain can supply key, size, ETag and mtime; storage class
would be `-`. Delete markers become rows with `is_deleted=True` and are emitted
only under `versions="all"` `[SRC src/datachain/client/s3.py:1180-1188 @ 8b7e923]`.
Rows are produced in no global order: each range's pages arrive as they complete
(*inferred* from the queue).

## What it drops

- **Keys ending in `/`** are skipped as folder markers, whatever their size, and
  **keys starting with `/`** are skipped; keys with `//` inside are kept
  `[SRC src/datachain/client/fsspec.py:488-496 @ 8b7e923]`. The rule is applied to
  every listed key `[SRC src/datachain/client/ranges.py:56-67 @ 8b7e923]`.
  Leading-slash support is upstream issue
  [#2040](https://github.com/datachain-ai/datachain/issues/2040), **open** on
  2026-12-16.
- **Noncurrent versions and delete markers** under the default `versions=True`
  ([above](#which-requests-it-sends-on-s3)).
- **Rows outside a glob** when the URI has one.

A plain-prefix listing that finds no key at all raises `FileNotFoundError` rather
than returning nothing `[SRC src/datachain/client/ranges.py:217-218 @ 8b7e923]`.

## Interruption, resume and reuse

There is no resume. Range state, the alphabet and the seams live in memory
`[SRC src/datachain/client/ranges.py:179-206 @ 8b7e923]`; an interrupted
`list_storage` iteration has saved nothing, and an interrupted `read_storage`
listing releases its reservation and drops its temporary table
`[SRC src/datachain/lib/listing.py:802-808 @ 8b7e923]`. A snapshot exists only
complete. Re-running lists from the start.

## Knobs

| Knob | Default | Effect on the listing |
| --- | --- | --- |
| `versions` | `True` | Chooses the API and filtering ([table](#which-requests-it-sends-on-s3)); `False` is the current-object listing |
| `anon` | `None` | `None` auto-detects ([Credentials](#credentials-and-anonymous-access)); `True`/`False` are explicit |
| `client_config` | session's, else `{}` | Endpoint, region, credentials, `config_kwargs` (retries, `max_pool_connections`, addressing style) |
| `recursive` | `True` | `False` lists one level with a delimiter: a different product |
| `update` (`read_storage`) | `False` | `True` forces a new listing instead of reusing a snapshot |
| `DATACHAIN_RANGE_LISTING` | on | `0` gives one pagination chain |
| `DATACHAIN_LISTING_REPLY_TIMEOUT` | 300 s | How long the parent waits for a child's page |
| CPU affinity / cgroup quota | — | One CPU: no children, cap 16. More: `min(8, CPUs)` children, cap 64 |
| `DATACHAIN_DIR`, `DATACHAIN_ROOT_DIR` | `.datachain` near the working directory | Where `read_storage` keeps its catalog and snapshots |
| `DATACHAIN_NO_ANALYTICS` | unset (telemetry on) | Disables usage telemetry `[SRC src/datachain/telemetry.py:12-27 @ 8b7e923]` |
| `AWS_RETRY_MODE`, `AWS_MAX_ATTEMPTS` | `adaptive`, 11 from DataChain | Override DataChain's defaults |

Accepted but **ineffective for the listing**:

- `read_storage(settings=...)` (`parallel`, `workers`, `prefetch`, ...): the snapshot
  writer takes no settings `[SRC src/datachain/lib/listing.py:670-672 @ 8b7e923]`.
- `max_pool_connections` above 64: the range cap stays 64 (*inferred*).
- `FETCH_WORKERS` (100) drives the older per-directory walk, which S3 no longer uses
  `[SRC src/datachain/client/fsspec.py:426-465; src/datachain/client/fsspec.py:978-982 @ 8b7e923]`.
- `recursive=False` and globs are effective but change the product, so they are
  not tuning knobs.

## What changed since the October entry

The October entry pinned release 0.60.0 and, separately, PR #2027 (range engine)
and PR #2051 (database-free API). #2027 merged on 2026-10-21 and first shipped in
0.62.0; #2051 merged on 2026-10-26 as `dc.list_storage()` and first shipped in 0.62.1
(GitHub PR records; `git tag --contains` on the merge commits).

| October claim | At 0.63.4 |
| --- | --- |
| Released S3 listing is one flat pagination chain by default | **Overturned.** Parallel key ranges by default; one chain only with `DATACHAIN_RANGE_LISTING=0`, on R2 or directory buckets, or after an out-of-order page |
| Released result queue unbounded; S3 page queue holds two pages | **Overturned.** One 32-page queue; one page held and one in flight per range |
| `version_aware` defaults true; pass `client_config={"version_aware": False}` | **Corrected.** Still defaults true, but the public switch is `versions=False`; a never-versioned bucket uses `ListObjectsV2` even under the default (#2210) |
| `_is_valid_key` rejects leading slash, trailing slash and `//` | **Corrected.** Interior `//` is kept (#2037); leading and trailing slash are still dropped |
| Range engine: midpoint splitting, page-age rules, far splits that probe one key, bounded S3 splits that skip probing | **Re-derived.** Age rules and alphabet midpoints remain; there is no split-time probe. A folder cut seeds ranges after the first page (#2224), and probes are used only at range seams to detect skipped keys |
| Children hold a last-complete-key group and resume after a child death | **Overturned.** Children fetch single pages; the parent re-fetches a page a failed child did not answer |
| `read_storage` builds the listing through a UDF | **Changed.** The snapshot is written directly, without a UDF (#2222), so chain settings do not reach it |
| `dc.listing(uri)` is an unreleased experimental API | **Shipped** as `dc.list_storage()`, the database-free product |
| Delete markers proposed in #2052 | **Shipped**: `versions="all"` lists them |

Dropped from this entry: the separate pins of #2027, #2045, #2051 and #2052 (now
history, not subjects), and the October list of other tools in upstream's
comparison (a study-scope question, not DataChain's mechanism).

## Upstream statements about performance and Swath

All of the following are upstream claims, dated and linked; none is a study run
record, and none establishes a ranking.

- **PR #2027 comparison comment**
  ([link](https://github.com/datachain-ai/datachain/pull/2027#issuecomment-6128223196);
  created 2026-10-12, last edited 2026-10-18, read 2026-12-16). Its table reports
  DataChain at 15 s / 44 s / 228 s and Swath at 11 s / 45 s / "no versioning" for a
  257K-object S3 listing, 2M current objects and 10M object versions. The October
  entry recorded other values from the same comment as read on 2026-10-15 (17 /
  47 / 174), before its last edits; the comment is mutable. It states that
  DataChain's leading-slash and `//` key drops were fixed in that PR; at 0.63.4 only
  `//` is fixed ([What it drops](#what-it-drops)).
- **`docs/benchmarks.md` at 0.63.4** carries the same table and adds that the
  DataChain arm is `read_storage` including writing the dataset, that "the near tie
  with swath is not evidence of a dependable speed advantage", that the results lack
  a complete per-tool command, version and repetition ledger, and that tools which
  failed on particular keys are omitted `[SRC docs/benchmarks.md:31-80 @ 8b7e923]`.
  It also reports `list_storage` against `read_storage` on the same workloads
  `[SRC docs/benchmarks.md:82-110 @ 8b7e923]`.
- **PR #2224** ([link](https://github.com/datachain-ai/datachain/pull/2224), merged
  2026-11-19) reports, for a 1.67M-object public prefix measured 2026-11-16 on 8
  vCPU, `list_storage` at 6.8 s and Swath at 2.7 s, with no Swath version stated.
- **PR #2045** ([link](https://github.com/datachain-ai/datachain/pull/2045), closed
  unmerged 2026-10-15, "Speedup listing 2 - swath ideas") lists "better midpoints
  for large buckets" with a link to Swath; its author's closing comment says "All
  moved to #2027". This is public attribution of an idea, not evidence of shared
  code or equivalent behaviour.

These comparisons differ from this study's in ways that matter: the DataChain arm
often includes a catalog write, DataChain drops folder markers and leading-slash
keys that other listers emit, and the comment and documentation give no pinned
Swath version or commands. They identify questions, not results.

## Recovery and output responsibilities

A one-shot listing comparison should not credit or charge either tool for a
contract the measured mode does not have. The two release pins differ like this:

| Boundary | DataChain 0.63.4 | Swath v0.6.0 |
| --- | --- | --- |
| Work state | In memory in the parent `[SRC src/datachain/client/ranges.py:179-206 @ 8b7e923]` | A journal for a resumable run with an output directory `[SRC docs/internals/durability.md:1-6 @ 4428c7c]` |
| After an interruption | Lists again from the start | Sorted dataset output resumes from its durable frontier; text output has no journal `[SRC docs/resume-and-refresh.md:11 @ 4428c7c]` |
| Output completion | `read_storage` renames a complete table into place; `list_storage` has no commit | A dataset is committed when its manifest names every part `[SRC docs/internals/durability.md:23 @ 4428c7c]` |

For a streamed text listing the two are alike in the respect that matters: neither
saves progress. Swath's journal belongs to its dataset modes and must not be
attributed to a text-mode comparison; DataChain's atomic snapshot belongs to
`read_storage` and must not be attributed to `list_storage`. This table compares
documented responsibilities, not measured recovery.

## Risks and open questions

Source-level risks, none observed:

1. **Dropped keys.** Folder markers (any size) and leading-slash keys are not
   emitted; a verifier must expect DataChain's population to differ by exactly
   those keys, or the study must declare that population as the expected one.
2. **Prefix shape.** A non-folder target prefix needs a glob; a plain URI lists the
   folder.
3. **Silent anonymous mode** with `anon=None` when no credentials are found.
4. **Snapshot reuse** in `read_storage` across attempts unless `update=True` and the
   catalog directory is per attempt.
5. **Request mix.** The folder cut is a `Delimiter="/"` request; seam checks and
   `has_keys` are `MaxKeys=1` requests; `versions=True` adds `GetBucketVersioning`.
   On the study's replay server these shapes are priced differently, and only
   `ListObjectsV2` is served ([onboarding checklist](onboarding.md)).
6. **Child processes** run in their own sessions; the measured process tree and
   memory must include them.
7. **Over-read** ([#2050](https://github.com/datachain-ai/datachain/issues/2050),
   open) inflates request counts by an amount upstream has measured only on its own
   workloads.
8. **No public concurrency knob**: width is fixed by CPU count (16 or 64 ranges), so
   a concurrency sweep cannot be expressed.
9. **Retry policy** is per process and adaptive; behaviour under sustained
   throttling across up to nine independent rate limiters is unknown.
10. **Completeness at scale**, throughput and peak memory are `unverified`.
