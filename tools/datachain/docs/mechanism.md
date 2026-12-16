# DataChain — mechanism

How DataChain lists an S3 prefix through the two library calls this study
runs, `dc.list_storage()` and `dc.read_storage(update=True)`, both with
`versions=False`. The subject is DataChain **0.63.4**, commit `8b7e923` of
[datachain-ai/datachain](https://github.com/datachain-ai/datachain), with the
dependency closure in [`../build/requirements.txt`](../build/requirements.txt)
(s3fs 2026.9.0, aiobotocore 3.10.0, botocore 1.43.117).

Statements here are **source-derived** unless they say they were observed:
what the code at those commits does on the stated path. Claim IDs in
backticks resolve in [`../data/claims.json`](../data/claims.json), which holds
each claim's exact wording, conditions and anchors; where this page summarises,
the claim governs. Local observations are preserved under
[`../receipts/`](../receipts/observations-0.63.4/) and are not run records.
Topics the derivation left out are listed in
[the report's "Not derived here"](../research/report.md#not-derived-here--for-the-capsule-step);
nothing here describes them.

## Two calls, one engine

`dc.list_storage(uri)` returns a `Listing`; iterating it lists the storage and
yields one `FileRow` per object, and it saves nothing. `dc.read_storage(uri)`
returns a chain over a listing *snapshot* kept in DataChain's own catalog,
writing one or reusing one; `update=True` asks for a fresh scan (claim
`two-entry-points`). Both list through the same client and the same key-range
engine. Upstream's benchmark page runs both: `list_storage` for a listing
without persistence, `read_storage` with persistence, and the latter in its
table that names other listing tools (claim `upstream-runs-both-paths`).

A URI that names one existing object, without a trailing `/`, is not listed
at all (claim `single-object-bypass`). A brace group that holds a comma or a
letter or number range is expanded, and `*`, `?` or `[` in a segment make it a
pattern; other braces and a lone `]` stay literal. A leading `/` is stripped
from listing prefixes (claim `uri-patterns`).

The CLI is not the subject: `datachain ls` and `datachain find` print names,
sizes and types but no ETags, and list with `versions=True` (claim
`cli-no-streaming-listing`); `datachain index` writes the same kind of catalog
snapshot as `read_storage`, also with `versions=True` (claim
`cli-index-versions-true`).

## Which list API

With `versions=False` the filesystem is not version-aware: every listing
request is `ListObjectsV2`, with no versioning probe and no version
enumeration, rows carry no version id, and the same key-range engine lists
(claim `versions-false-listobjectsv2`). With the default `versions=True`, a
fresh listing of an ordinary S3 bucket first sends `GetBucketVersioning` and
continues only if that succeeds or fails as `AccessDenied` or
`NotImplemented`; any other error ends the listing. A bucket whose name ends
`--x-s3` and an R2 endpoint skip the probe (claim `default-versions-probe`).
The Go replay server, the one endpoint where this was tried, answers that
request with a 4xx `InvalidArgument` error, and in a local observation the listing raised
after that one request.

Each request carries `MaxKeys` 1,000 (1 for probes and child warm-ups) and a
`Prefix`; a range continues with `ContinuationToken` once it has one and
otherwise starts with `StartAfter` its lower key; `Delimiter=/` is sent only
for one-level listings and for the folder cut below (claim `request-shape`).
Unless `AWS_REGION` or `AWS_ENDPOINT_URL` is set, DataChain turns on s3fs's
bucket-region cache (claim `region-cache-default`); the harness always sets
`AWS_REGION`.

## Dividing the key space

A listing that is not a one-level listing goes through the key-range engine,
which starts with one range from the empty key to the open end (claim
`range-engine-default`). It divides that range in two ways, both only while
splitting is on:

- **The folder cut.** After the initial range's first page, if more pages
  follow, one `Delimiter=/` request starting after that page's last key names
  the folders past it. If the answer is not truncated, those folders (thinned
  to at most `max_ranges`) become the start keys of new ranges, each ending at
  the next. The folders only bound key ranges listed with `StartAfter` under
  the one listing prefix; none is listed as a prefix of its own (claim
  `folder-cut`).
- **Midpoint splits.** After a page with more to come, a range that has a
  start key or has read more than one page may hand up to two computed split
  keys to new ranges, while fewer than `max_ranges` ranges are open (claim
  `split-conditions`). Whether a listing splits therefore depends on its
  length and on whether split keys qualify.

`DATACHAIN_RANGE_LISTING` set to anything other than `1`, `true`, `yes` or `on`
turns both off: the listing is the one initial range, read page by page
through its continuation tokens, with no cut, no split, no child process and no
boundary probe (claim `range-listing-off-single-chain`). Upstream documents
this as listing "in one sequential pass"; it is the adapter's `range_listing`
switch.

Observed locally on the replay server, with 25,000- and 1,000,000-key
fixtures: with the switch off, only worker pages, one per 1,000 keys; with it
on, exactly one structure-probe request (the cut) per run, ranges seeded at the
folders of a 50-folder fixture, and midpoint splitting on single-folder ones
(claim `replay-requests-by-shape`).

## Concurrency

Three limits apply (claims `max-ranges`, `child-process-maximum`,
`child-start-condition`):

- **Range workers.** `max_ranges` tasks, each with one page fetch in flight:
  64 when a pool of child processes with capacity above zero exists, 16
  otherwise. Requests the parent sends itself pass a 16-permit semaphore.
- **Child processes.** The pool's size is `min(8, usable CPUs)`, where usable
  CPUs is the process's CPU affinity capped by its cgroup CPU quotas; zero
  with one usable CPU. Children are spawned only once a page reaches the split
  step after at least 10,000 rows were handed over; each rebuilds the client
  and sends one `MaxKeys=1` warm-up before taking pages. With a pool, each page
  goes to the least-loaded available child, and the parent fetches it itself
  when none is available, one fails, or one does not answer within
  `DATACHAIN_LISTING_REPLY_TIMEOUT` (300 s) plus one second (claim
  `child-reply-timeout`).
- **HTTP connections.** Each client's `max_pool_connections` is 64 unless the
  client configuration names another value. It is connection-pool capacity,
  separate from the range-worker ceiling above (claim `max-pool-connections`).

None of these is a user-facing width: upstream documents no number to set, only
the on/off switch. What a run achieves within them is data-dependent and was
not measured. Locally, with two usable CPUs, two child processes appeared on
single-folder fixtures of 25,000 and 1,000,000 keys; on the larger one the
server counted two pivot-probe requests, as many as the children, and on the
smaller none.

## Checks on what the server returns

The engine keeps a row only for a valid key inside its range. A range
boundary is checked once both neighbouring ranges have reported on it: it is
accepted when the upper range's first key is non-empty and sorts at or before
the lower range's first key past the boundary; otherwise the engine probes the
server and raises only if a key the lower range saw is still there and the
upper range missed it. A boundary one side never reports is never checked. A
page whose first key sorts before its range's start turns splitting off and
skips the rest of the order test for that page; any other page out of order
turns splitting off, or raises once the listing has split. A page that returns
the continuation token it was given raises (claim `guards-detect-symptoms`).
Each detects a symptom under these conditions; none certifies that a listing
is complete.

S3 cannot stop a request at a range's upper key, so a bounded range's last
page can run into the next range; those keys make no rows there (claim
`over-read`). On the generated replay fixtures every range-on run drew more
objects from the server than it emitted rows, and every range-off run drew
exactly one per row; what other key layouts do was not observed.

## Retries and timeouts

DataChain sets the session defaults for retries to `adaptive` mode and 11
attempts (claim `retry-defaults`). They apply only where nothing earlier in
botocore's resolution sets them: an environment variable, a config file, a
`retries` entry in the client configuration, or an SDK defaults mode other than
`legacy` (claim `retry-precedence`). In adaptive mode each client, the parent's
and each child's, has its own rate limiter (claim
`adaptive-limiter-per-client`). s3fs's connect and read timeouts are 5 s and
15 s (claim `s3fs-timeouts`).

## Output

A row carries the key, size, ETag with its quotes stripped (an empty string
when the listing entry carries none) and the last-modified time; with `versions=False` its version is empty and it is
current (claim `row-fields`). The storage class is not kept, so DataChain can
supply four of the study's five fields (claim `storage-class-not-kept`).

**Keys ending in `/`, of any size, and keys starting with `/` produce no row**;
an interior `//` is kept (claim `drops-slash-keys`). Upstream's code comment
calls the first kind folder markers; an object whose key ends in `/` and holds
bytes is dropped the same way. Locally both modes dropped exactly five such
keys, four of them holding bytes (two of those four end in `/`), and printed
nothing about them.

`list_storage` hands pages to the caller through a queue of at most 32 pages
(claim `delivery-queue`). `read_storage` writes the listing into a SQLite
catalog under `DATACHAIN_DIR`: a dataset named `lst__current__` plus the
listing URI in DataChain's table-safe encoding (each character outside letters,
digits, `_`, `/`, `:` and `-` as a hex escape, so `s3://my.bucket/a.b/` becomes
`s3://my_x2ebucket/a_x2eb/`), whose table holds one row per object with times
as naive UTC text (claim `snapshot-layout`). `DATACHAIN_DIR` is the catalog's root; unset,
DataChain uses or reuses a `.datachain` directory found from the working
directory (claim `datachain-dir`). Telemetry is off when
`DATACHAIN_NO_ANALYTICS` is non-empty (claim `telemetry-switch`).

## Interruption

The range cursor lives only in memory; an interrupted listing leaves nothing to
resume from and a fresh scan starts over (claim `recovery-none`). What happens
to a `read_storage` snapshot that was being written when a run stopped was not
derived.

## Not known

Memory at any size that matters, listing rate, and completeness at scale with
splitting and children engaged are `unverified` (claims `memory-unverified`,
`throughput-unverified`, `completeness-at-scale-unverified`).
