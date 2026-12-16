# disky listing: source research

Read on 2026-12-16. This is **not a run record**. Nothing was run against a
bucket, an S3-compatible service or the study's replay server, and no container
was built. The package was installed once on a workstation, from the pinned
commit and its lockfile, only to resolve the dependency closure and read
`disk-tree bulk-list --help`. Every behavioural statement below is a mechanism
or a risk read from source, documentation or upstream configuration. Upstream's
own performance figures are quoted as dated upstream claims and are not
adopted. Each source label names a path, its lines and the commit, and links
to the file at that commit.

## Identity and scope

| Field | Value |
| --- | --- |
| Repository | [`Open-Athena/disky`](https://github.com/Open-Athena/disky). The same history is also published as `runsascoded/disky`, which was renamed from `runsascoded/disk-tree` (the old URL redirects). The command, Python package and environment variables keep the old name: `disk-tree`, `disk_tree`, `DT_*`. |
| Branch carrying the lister | `cloud`. The default branch, `front-door`, holds the public site and documentation. The deployment branches (`cw`, `gcs`, `hf`, `r2`) merge from `cloud`. All four contain the last change to the listing modules (`336ebb33d`), and `cw` also contains the pinned commit. |
| Pinned commit | `1e0b516a57c1eeac994ab158c1634f990333170f`, committed 2026-12-15 19:10 −05:00. `cloud` still pointed at it when fetched on 2026-12-16. |
| Release | **None for the lister.** GitHub lists no releases on `Open-Athena/disky`, and its tags mark archives and site builds. PyPI's `disk-tree` 0.0.1 and 0.0.2 date from 2023, before the cloud listers existed. `pyproject.toml` says `version = "0.1.0"`; that string is not a release. A capsule therefore pins a commit, not a tag. |
| Listing code stability | `bulk_adaptive.py` and `bulk_s3.py` were last changed on 2026-10-22 (`336ebb33d`). `bulk_adaptive.py` first appeared on 2026-08-15. At the `cw` deployment branch head (`22d809a4c`, 2026-12-15) the listing files, `pyproject.toml` and `uv.lock` are identical to the pin. |
| Python | `pyproject.toml` declares `requires-python = ">=3.11"` [SRC pyproject.toml:8 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/pyproject.toml#L8), but `uv.lock` resolves the whole workspace, including the `cloud/` overlay, and requires `>=3.12` [SRC uv.lock:3 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/uv.lock#L3). |
| Listing dependencies (locked) | boto3 and botocore 1.43.75, s3transfer 0.19.2 (the S3 client); s3fs 2026.9.0 with aiobotocore 3.9.1 and fsspec 2026.9.0 (prefix discovery in planned mode, and output paths); pandas 3.0.6 and pyarrow 26.0.1 (shards); duckdb 1.5.6 (the duplicate check). `uv sync --frozen --extra s3 --no-dev` installed exactly these versions. |
| Licence | No LICENSE file in the tree; `pyproject.toml` declares `license = {text = "Apache License 2.0"}` [SRC pyproject.toml:7 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/pyproject.toml#L7). |

disky describes itself as a cloud storage analyser: a scanning and indexing
command-line tool for S3, R2 and GCS buckets, plus a treemap site over its
indexes that can drill in, filter and diff between scans
[SRC README.md:8 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/README.md#L8);
[SRC README.md:35 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/README.md#L35).
Listing is the first of two steps. `disk-tree bulk-list` writes one Parquet row per object
("layer 1"), and `disk-tree import` aggregates those rows per path for the site
[SRC src/disk_tree/cli/bulk_list.py:1-12 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L1-L12).
The study's subject is the first step alone. It is a documented command with
its own output contract (`shard-*.parquet` plus a `_SUCCESS.json` marker), so
it can be used without the rest of the product.

`bulk-list` has two modes. The **adaptive** mode (`-a`) is the one the README
puts forward for large buckets, and the one upstream's CoreWeave deployment
passes. It is the proposed subject; most of this report is about it. The
default **planned** mode is described more briefly below.

The Rust crate under `bench/full-scan/` is not a lister. Its manifest describes
an in-memory interval store for the treemap's query path
[SRC bench/full-scan/Cargo.toml:5 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/bench/full-scan/Cargo.toml#L5),
Its dependencies include no S3 client; its one HTTP crate, `tiny_http`, is a
server
[SRC bench/full-scan/Cargo.toml:17-31 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/bench/full-scan/Cargo.toml#L17-L31).
Its source never mentions `ListObjects` or `StartAfter`.

## Entry point and request shapes

The console script is `disk-tree = "disk_tree.cli.main:cli"`
[SRC pyproject.toml:56-57 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/pyproject.toml#L56-L57).
`bulk-list -a s3://BUCKET[/PREFIX]` dispatches to `bulk_list_adaptive_uri`,
which builds an `S3BulkLister` and calls `list_bucket_adaptive`
[SRC src/disk_tree/cli/bulk_list.py:86-143 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L86-L143).

The adaptive S3 path issues two kinds of request
[SRC src/disk_tree/find/bulk_s3.py:154-195 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L154-L195):

- **`ListObjectsV2`**, through boto3's paginator, with `Bucket`, an optional
  `Prefix` and an optional `StartAfter`, and continuation tokens after the
  first page. It sends no delimiter and no `MaxKeys`, so pages are the
  service's default size (1,000 on S3). It never lists versions.
- **`HeadObject`** on every range whose start is not the keyspace origin
  (next section).

The locked botocore asks `ListObjectsV2` for `encoding-type=url` and decodes the
keys it gets back (`set_list_objects_encoding_type_url` and
`decode_list_object_v2` in `botocore/handlers.py`, read in the installed
1.43.75 wheel), so keys that XML cannot carry reach disky intact.

## Adaptive listing mechanism

The design is stated in the module docstring
[SRC src/disk_tree/find/bulk_adaptive.py:1-37 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L1-L37)
and in a design note that records the implementation on 2026-08-15 and leaves
its real-data acceptance items unchecked
[SRC specs/done/adaptive-listing.md:44-83 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/specs/done/adaptive-listing.md#L44-L83).

### Ranges, seed, workers

- A range is `[start, end)`: inclusive start, exclusive end, and `end = None`
  for an unbounded range
  [SRC src/disk_tree/find/bulk_adaptive.py:9-24 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L9-L24).
- The queue starts with **one range**: `("", None)` for a whole bucket, or
  `(P/, next_prefix(P/))` for a prefix `P`. With `--warm-from`, it starts
  instead with every range of a previous run
  [SRC src/disk_tree/find/bulk_adaptive.py:428-434 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L428-L434).
  A prefix is always made a folder: it is stripped of `/` and given one
  trailing `/`, so `-p logs` lists `logs/…`, never `logs-2026…`. The URI's path
  serves as the prefix when `-p` is absent
  [SRC src/disk_tree/cli/bulk_list.py:126 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L126).
- `-P` processes, started with the `spawn` method, each run `-w` threads, and
  every thread is an independent range loop. One `multiprocessing` queue of
  ranges is shared by all of them, together with two shared counters: `idle`,
  the threads blocked waiting for a range, and `outstanding`, the ranges queued
  or in progress
  [SRC src/disk_tree/find/bulk_adaptive.py:436-442 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L436-L442).
  The default `-P` is `os.cpu_count()`
  [SRC src/disk_tree/cli/bulk_list.py:24-27 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L24-L27),
  which counts the host's processors and does not read a container's CPU
  quota. The default `-w` is 3
  [SRC src/disk_tree/cli/bulk_list.py:48 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L48).
  With `-P 1` the threads run inside the command's own process
  [SRC src/disk_tree/find/bulk_adaptive.py:454-458 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L454-L458).
- There is no coordinator. A thread takes a range, opens one page stream on
  it, keeps the rows below `end` on each page, and stops at the first page that
  crosses `end`
  [SRC src/disk_tree/find/bulk_adaptive.py:272-294 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L272-L294).
  S3 has no end bound, so the page that crosses `end` is fetched in full and
  its rows at or past `end` are discarded; the range that owns those keys lists
  them itself. The lister ignores the end hint on S3
  [SRC src/disk_tree/find/bulk_s3.py:161-166 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L161-L166).

### The split rule: the owner donates its upper half

After each page, a thread donates part of its range when three conditions hold:
it has read at least `_MIN_PAGES_BEFORE_SPLIT = 2` pages since the range
started or since its last donation, it has seen at least one key, and the
shared `idle` counter, read without its lock, is above zero
[SRC src/disk_tree/find/bulk_adaptive.py:66-71 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L66-L71);
[SRC src/disk_tree/find/bulk_adaptive.py:295-309 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L295-L309).
It then computes a split key `mid`, and if `last < mid < end` it does three
things:

1. it adds one to `outstanding`;
2. it puts `(mid, end)` on the shared queue;
3. it sets its own `end = mid`.

The owner keeps its continuation token. The lower half `(last, mid)` costs no
new request: the owner's next page that reaches `mid` is trimmed and ends the
range. The receiving thread, which can be in any process, opens a new chain at
`mid`.

What the rule leaves out matters as much as what it does:

- **No remainder estimate and no admission gate.** The decision reads no page
  density and no key count, so a nearly finished range splits as readily as a
  large one.
- **No donor ranking.** Every eligible owner may donate.
- **No reservation.** Several owners can donate in the same instant for a
  single idle thread.

The only damper is the two-page re-arm. Upstream explains it as preventing "one
worker" from flooding "the queue with slivers every page"
[SRC src/disk_tree/find/bulk_adaptive.py:295-297 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L295-L297).
The one-row page that a successful HEAD yields counts toward those two pages,
because each yielded page increments the counter
[SRC src/disk_tree/find/bulk_adaptive.py:279 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L279).

### Split keys

Keys are Python strings, compared by code point. Upstream argues that this
order equals UTF-8 byte order, the order S3 lists in
[SRC src/disk_tree/find/bulk_adaptive.py:33-36 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L33-L36).

- **Bounded range.** `key_midpoint(last, end)` finds the first position where
  the two keys differ and takes the integer midpoint of their code points,
  skipping surrogates. When the two code points are adjacent, it descends into
  `last`'s branch. At each position of the descent the midpoint is capped by
  the class of `last`'s character there: a digit stays below `:`, a lowercase
  letter below `{`, an uppercase letter below `[`. The descent is limited to
  `len(last) + 32` positions. A return of `None` means "do not split now"
  [SRC src/disk_tree/find/bulk_adaptive.py:102-165 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L102-L165).
- **Unbounded range.** `open_split(first, last)` finds where the range's first
  and latest keys diverge and bisects between `last`'s character at that
  position and the top of its character class. If that character is not a
  digit or a letter (`/`, `-`, `_`, …), it returns `None` and the owner tries
  again after a later page
  [SRC src/disk_tree/find/bulk_adaptive.py:168-192 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L168-L192).
- Every split key is synthesized from `last`, `end` and, on the unbounded
  range, `first`. No request probes for structure or snaps the key to a real
  object.
- Split keys are not restricted to a safe alphabet. When the descent reaches a
  character outside the three classes, the midpoint is taken against the top
  of Unicode, so a split key can end in an unassigned supplementary-plane code
  point: where `last` has `/` at that position, the split key has U+88017
  [SRC src/disk_tree/find/bulk_adaptive.py:149-151 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L149-L151).
  Such keys travel as `StartAfter` values and as HEAD keys.

### The inclusive start on S3 costs a HEAD per range

S3's `StartAfter` is exclusive, but disky's ranges start inclusively. To
reconcile the two, `stream_pages` first sends
`head_object(Bucket, Key=start)` for every range whose `start` is not empty
[SRC src/disk_tree/find/bulk_s3.py:173-183 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L173-L183):

- A **200** response is turned into a one-row page built from the HEAD
  response: `ContentLength`, `LastModified`, `StorageClass` and `ETag`.
- An error whose code is **`404` or `NoSuchKey`** means the key is absent.
- **Any other error is re-raised.**

The listing then continues with `StartAfter=start`
[SRC src/disk_tree/find/bulk_s3.py:185-195 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L185-L195).
The keyspace origin `""` gets neither a HEAD nor a `StartAfter`. A stubbed
botocore test pins both sequences, origin and real start
[SRC tests/test_bulk_s3.py:43-80 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/tests/test_bulk_s3.py#L43-L80).

Consequences, read from source and not observed:

- **One HEAD per range, not only per donation.** Every donated range gets a
  HEAD. A **prefixed** run also gets one before its first LIST, even at
  `-P 1 -w 1`, because its single seed range starts at `P/`. If an object named
  `P/` exists (a folder marker), it is emitted from that HEAD response. Only a
  whole-bucket run on a single thread issues no HEAD. Such a thread is never
  idle, so it never splits.
- **Most HEADs are expected to answer 404**, since a split key is synthesized
  and rarely names a real object. A HEAD that does find an object is a
  `GetObject`-class request.
- **Permissions.** AWS documents that
  [`HeadObject`](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html)
  needs `s3:GetObject`, and that a missing key answers 404 only to a caller
  that also holds `s3:ListBucket` (otherwise 403). A credential that may list
  but not read objects therefore gets 403 on the first HEAD, and the range
  fails.
- **An endpoint that does not serve HEAD fails the same way.** botocore
  reports an error response that has no body under its HTTP status code
  (`str(status_code)` in `botocore/parsers.py`, read in the installed wheel). A
  HEAD response has no body, so a refusal arrives as `403`, `405` and so on,
  never as `404`, and is re-raised.
- **A boundary row comes from HEAD, not from LIST.** HEAD omits
  `x-amz-storage-class` for STANDARD objects, so such a row carries class
  `None` (mapped to 0, below) where a LIST row for the same object would carry
  1. HEAD's `Last-Modified` is an HTTP date with whole-second precision. LIST's
  carries milliseconds.

### Termination, failure and completeness

- **Termination.** Every range is counted in `outstanding` before it is
  queued, and the counter drops in a `finally` when the range ends, however it
  ends. A thread exits when its 0.25 s wait for a range times out while
  `outstanding` is 0
  [SRC src/disk_tree/find/bulk_adaptive.py:242-256 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L242-L256);
  [SRC src/disk_tree/find/bulk_adaptive.py:313-319 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L313-L319).
- **A failed range is not retried or requeued.** Its exception ends that
  thread's loop and is stored. The process raises it once all of its threads
  have stopped
  [SRC src/disk_tree/find/bulk_adaptive.py:351-355 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L351-L355);
  [SRC src/disk_tree/find/bulk_adaptive.py:385-395 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L385-L395).
  With `-P` above 1, the parent polls for results every 5 s. Once any child
  has exited non-zero, it terminates every worker and raises
  [SRC src/disk_tree/find/bulk_adaptive.py:466-476 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L466-L476).
  Under a refused HEAD this predicts two shapes `[inferred]`:
  - With several processes, each split hands a failing range to an idle
    thread, so the run is torn down soon after one process has lost all its
    threads.
  - With one process, the surviving owner finishes the rest of its range
    alone before the process raises.

  Either way the exit is non-zero, no `_SUCCESS.json` is written, and the
  shards already written stay on disk.
- **Completeness rests on construction.** The seeds partition the scope, and a
  donation splits `[last, end)` into a kept `(last, mid)` and a queued
  `[mid, end)`. The marker records each finished range's `[start, end, rows]`.
  Upstream itself notes that these ranges "are disjoint by construction and
  prove nothing about what was actually emitted"
  [SRC src/disk_tree/find/bulk_adaptive.py:510-526 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L510-L526).
- **The only post-run check is for duplicates.** DuckDB compares `count(*)`
  with `count(DISTINCT name)` over every shard. A mismatch raises
  `DuplicateKeysError` and leaves the shards in place without a marker
  [SRC src/disk_tree/find/bulk_adaptive.py:527-546 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L527-L546).
  Upstream added the check after a run in August 2026 that it reports wrote
  9,372,828 duplicate rows and exited 0. It attributes those rows to
  spawn-children of an earlier, killed run that were still writing into the
  same directory, and it added a guard that ends a child once its parent has
  gone
  [SRC src/disk_tree/find/bulk_adaptive.py:210-224 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L210-L224).
  That account is upstream's.
- **Nothing checks for omissions.** No step detects a service that ends a
  `StartAfter` chain early, and the result is not compared with any store-side
  count.
- **Concurrent writes.** Each range is a live chain with no snapshot. The
  marker brackets the scan with `started` and `finished` instants
  [SRC src/disk_tree/find/bulk.py:345-348 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L345-L348).

### Warm start

`--warm-from DIR` reads a previous adaptive run's `_SUCCESS.json` and returns
every recorded `(start, end)` pair as a seed. It discards the row counts and
refuses a marker that has no ranges, such as one from planned mode
[SRC src/disk_tree/find/bulk_adaptive.py:549-561 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L549-L561).
The seeds go on the queue as they are and then split exactly as on a cold run.
Nothing merges or thins them, so every seed with a non-empty start costs a
HEAD. Nothing checks the bucket or prefix against the earlier run either. The
seeds replace the prefix seed, while the prefix still goes to every LIST
[SRC src/disk_tree/find/bulk_adaptive.py:428-434 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L428-L434).
No `--warm-from` appears in upstream's deployment configuration: a search of
the `job/`, `cloud/`, `deploy/` and `infra/` trees on the `cw`, `gcs`, `hf`
and `r2` branches finds none.

### Memory, retries, credentials, interruption

- **Memory bound.** Each thread buffers up to `BATCH_ROWS = 200,000` rows
  before it hands a DataFrame to its process's writer, through a queue that
  holds at most `-w` frames. The writer accumulates up to
  `ROWS_PER_SHARD = 1,000,000` rows, then concatenates and writes one shard in
  row groups of 65,536 rows
  [SRC src/disk_tree/find/bulk.py:58-61 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L58-L61);
  [SRC src/disk_tree/find/bulk_adaptive.py:339-391 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L339-L391);
  [SRC src/disk_tree/find/bulk.py:334-361 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L334-L361).
  Listing memory therefore scales with `-P` × `-w` and not with the bucket.
  Two parts do grow with the run:
  - the parent's list of final ranges;
  - the closing DuckDB distinct count over every shard. Its memory is DuckDB's
    to manage, under its default memory limit and with 8 threads.
- **Retries.** Each thread has its own boto3 client configured with
  `retries={"mode": "adaptive", "max_attempts": 10}`: botocore's client-side
  rate limiter plus backoff, per thread. `DT_S3_MAX_ATTEMPTS` overrides the
  attempt count. disky sets no connect or read timeout of its own
  [SRC src/disk_tree/find/bulk_s3.py:55-101 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L55-L101).
- **Endpoint and addressing.** `-E/--endpoint-url` selects any S3-compatible
  endpoint. `DT_S3_ADDRESSING_STYLE` (`virtual`, `path` or `auto`) overrides
  boto's addressing style, and `-r` sets the region
  [SRC src/disk_tree/find/bulk_s3.py:69-96 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L69-L96).
- **Credentials.** boto3's ambient chain applies, or `-f/--profile` selects a
  named profile
  [SRC src/disk_tree/find/bulk_s3.py:97-100 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L97-L100).
  **There is no anonymous mode**: `src/` contains no unsigned configuration and
  no flag for one, so every request is signed and a run without credentials
  cannot list.
- **Interruption and resume.** There is no resume. `-x error` (the default)
  refuses an output directory that already holds shards. `-x clear` deletes
  them. `-x reuse` returns a completed run's marker without listing, and clears
  and relists over a partial run
  [SRC src/disk_tree/find/bulk.py:379-409 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L379-L409).

## Output and the five contract fields

Each process writes `shard-<process>-<n>.parquet` into the output directory, a
local path or an fsspec URL. The parent then writes `_SUCCESS.json`:
`{bucket, prefix, objects, mode, ranges, started, finished}`. `objects` is the
sum of the rows the run's own workers wrote. An empty scope gets one empty
shard in the same schema
[SRC src/disk_tree/find/bulk_adaptive.py:482-503 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L482-L503).
Nothing is written to stdout; progress goes to stderr.

The columns are `bucket`, `name`, `size_bytes`, `created`,
`storage_class_id`, `generation` (null on S3) and `version`
[SRC src/disk_tree/find/bulk.py:295-331 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L295-L331):

| Contract field | disky column | Notes |
| --- | --- | --- |
| key | `name` | Every `Contents` entry becomes a row. The adaptive path filters nothing, and folder-marker objects are ordinary rows. |
| size | `size_bytes` | int64. A missing size would become 0. |
| etag | `version` | The S3 ETag as botocore returns it, quotes included. |
| mtime | `created` | S3 `LastModified` lands here [SRC src/disk_tree/listing.py:6-10 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/listing.py#L6-L10). It is a UTC timestamp; upstream's empty-shard schema declares microseconds [SRC src/disk_tree/find/bulk.py:364-376 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L364-L376). |
| storage_class | `storage_class_id` | **Lossy.** See below. |

The storage class is mapped through `SII_CLASS_IDS`, which uses Google Cloud
Storage's class names: `STANDARD` → 1, `NEARLINE` → 2, `COLDLINE` → 3,
`ARCHIVE` → 4, and anything else → 0
[SRC src/disk_tree/listing.py:33 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/listing.py#L33).
The adaptive path calls the mapping with that default
[SRC src/disk_tree/find/bulk_adaptive.py:344-345 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L344-L345),
so on S3 the result is:

- `STANDARD` → 1;
- every other S3 class → 0;
- a class that is absent → 0. That covers a HEAD row for a STANDARD object,
  and any S3-compatible service that omits the element.

The raw string is not kept. The S3 mapping `S3_CLASS_IDS` exists, but only the
S3 Inventory import uses it
[SRC src/disk_tree/listing.py:40-51 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/listing.py#L40-L51).
Recovering the class would take a code change.

**Order.** Keys ascend within a range, but each shard interleaves the ranges
its process listed, so the output is "piecewise sorted", not globally sorted.
Upstream's `import -e stream` merges the runs downstream
[SRC src/disk_tree/find/bulk_adaptive.py:26-31 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L26-L31).

## Knobs

| Knob | Default | Effect on the S3 adaptive path |
| --- | --- | --- |
| `-a/--adaptive` | off | Selects this mechanism. Without it, `bulk-list` runs planned mode. |
| `-P/--procs` | `os.cpu_count()` | Worker processes. Each is a separate interpreter, with its own writer and shards. |
| `-w/--threads` | 3 | Range threads per process. Upstream's help says threads beyond hiding request latency add nothing, because of the interpreter lock. |
| `-p/--prefix`, or the URI path | whole bucket | Folder scope (`P/`). Costs one HEAD at the seed. |
| `-E/--endpoint-url` | AWS | S3-compatible endpoint. |
| `-r/--region`, `-f/--profile` | ambient | Region; named credential profile. |
| `-x/--exists` | `error` | `error`, `clear` or `reuse`, as above. `reuse` can exit 0 without listing. |
| `--warm-from DIR` | off | Seeds from a previous adaptive run's ranges. Refused without `-a`. |
| `DT_S3_MAX_ATTEMPTS` | 10 | botocore's attempt count per request. |
| `DT_S3_ADDRESSING_STYLE` | boto's choice | `virtual`, `path` or `auto`. |

Some flags are refused, not ignored, on this path
[SRC src/disk_tree/cli/bulk_list.py:72-97 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L72-L97):

- `-c/--crc32c` applies to `gcs://` only;
- `-D`, `-L` and `-l` apply to `hf://` only;
- `-W/--weights-from` is refused together with `-a`.

No flag is accepted and silently ignored. There is **no page-size knob**, and
**no flag turns off the HEAD**. `-P 1 -w 1` is not an "off switch" for
splitting, but it has that effect, because a single thread is never idle. The
help text's figures are covered under
[upstream's own figures](#upstreams-own-figures).

## The default planned mode (context)

Without `-a`, `bulk-list` runs prefix discovery plus supplied partitions
[SRC src/disk_tree/find/bulk.py:483-560 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L483-L560):

1. A two-level `s3fs` `ls` of the scope finds the files at depth 1 and 2 and
   the folders at depth 2. These are delimiter listings, made through
   `s3fs.S3FileSystem` without `anon`
   [SRC src/disk_tree/find/bulk.py:148-185 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L148-L185);
   [SRC src/disk_tree/find/bulk_s3.py:228-238 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L228-L238).
2. The folders are bin-packed by weight across processes, with a
   longest-processing-time heap.
3. With `-W <prior listing glob>`, a folder heavier than one stream's ideal
   share is cut at name boundaries. The boundaries come from a reservoir sample
   of the prior listing (DuckDB `quantile_disc`), and each piece is consumed as
   an inclusive-start range with the same HEAD compensation
   [SRC src/disk_tree/find/bulk.py:205-255 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L205-L255);
   [SRC src/disk_tree/find/bulk_s3.py:103-152 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L103-L152).
   Sampled boundaries are real keys, so these HEADs usually find an object.
   Without `-W` there is no HEAD, and each depth-2 folder is a single serial
   chain.

Discovery skips entries it cannot place: a folder's own entry, nested
prefixes, and what it logs as "unparseable" entries. For a folder's own entry
it asks `placeholder_rows` to supply the object, and on S3 that returns
nothing
[SRC src/disk_tree/find/bulk_s3.py:200-206 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L200-L206).
Whether a shallow folder-marker object can drop out this way depends on what
s3fs's `ls` returns. That is an open question for the planned mode, not
established here. Planned mode has no duplicate check and records no ranges.
It is described for completeness; the proposed subject is the adaptive mode.

## Where it sits, and the comparison with Swath

**Family.** The adaptive mode belongs with
[speculative range splitting](../../README.md#speculative-range-splitting), the
family of [S3P](../../s3p/) and [Swath](../../swath/) in the study's catalog.
The planned mode belongs with prefix discovery and supplied partitions.

**Conflict of interest.** Varve maintains this study and builds Swath. The
comparison below uses only Swath's public source and internal documentation at
release v0.6.0, tag commit `4428c7ce12e173acc46a7c6965e776a58f4f7c70`. That is
a later and different engine from the Swath 0.3.2 capsule in the current
release. Both columns are held to the same evidence rule: each cell is
upstream source or documentation, and neither is a measurement. The table
compares mechanisms; it ranks nothing and predicts no outcome. disky's
repository does not mention Swath, and nothing here implies a relationship in
either direction.

**Shared shape.** Both engines:

- start from a single root range when nothing seeds them;
- split on the owner's side when another worker is idle, with no thieves;
- split at synthesized keys rather than at probed ones;
- can warm-start from a previous listing's boundaries.

| Mechanism | disky `bulk-list -a` @ `1e0b516a5` | Swath v0.6.0 @ `4428c7ce1` |
| --- | --- | --- |
| Range form on S3 | `[start, end)`. A HEAD on every non-empty start keeps it inclusive (above). | `(lo, hi]`, matching `start-after` exactly, so no extra request is needed. An inclusive-start provider drops a key equal to the bound instead [SRC docs/internals/range-engine.md:12-16 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L12-L16); [SRC internal/source/keyrange/engine.go:80-82 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/engine.go#L80-L82). |
| Initial division | One range, or one per previous range under `--warm-from`. | By default, a seed of delimiter waves tiles the scope at real folders, capped at 1,000 cuts and at 4 × workers. `--no-seed` gives one root [SRC docs/internals/range-engine.md:212-249 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L212-L249); [SRC internal/source/keyrange/seed.go:21 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/seed.go#L21). |
| Split trigger | Two pages since the last split, and a shared idle count above zero. Every eligible owner may donate, with no reservation. | After each full page, demand is `workers − active − queued`. The range must rank among that many largest estimated remainders, and the demand slot is reserved in the same decision [SRC docs/internals/range-engine.md:380-385 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L380-L385); [SRC internal/source/keyrange/parallel.go:1237-1243 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1237-L1243). |
| Remainder estimate and admission | None. | An estimate read from the page's keys. On bounded ranges, gates refuse a remainder under 2 pages or a child under 1 page, and are overridden after 4 refusals in a row [SRC internal/source/keyrange/admission.go:28-50 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/admission.go#L28-L50). |
| Split key | Code-point bisection with class-capped descent. On the open range, bisection at the first-versus-last divergence. No alphabet restriction. | The further of an anchor reflection and a galloped density step. A folder boundary from a structure probe takes precedence in bounded ranges. Keys are drawn from a safe alphabet [SRC docs/internals/range-engine.md:487-519 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L487-L519). |
| Who continues | The donor keeps its token for the lower half. The recipient opens a new chain (HEAD, then LIST). | The owner returns. Both children are fresh ranges, each starting a new chain [SRC docs/internals/range-engine.md:380-385 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L380-L385). |
| Upper bound on S3 | Client-side trim; the page that crosses `end` is fetched and partly discarded. | Client-side trim; a page whose last key equals `hi` ends the range with no further request [SRC docs/internals/range-engine.md:53-58 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L53-L58). |
| End-of-listing check | None; a post-run duplicate check only. | An end check confirms a chain's final page against S3-compatible services that end a `start-after` chain early [SRC docs/internals/range-engine.md:60-76 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L60-L76); [SRC internal/source/keyrange/endcheck.go @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go). |
| Warm start | Every previous range becomes a seed; counts are discarded; no scope check. | `--seed-from` takes a cut file or a dataset, with optional counts. Tiles are capped; a scope mismatch is refused [SRC docs/internals/range-engine.md:261-300 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L261-L300). |
| Resume | None; a partial run is cleared and listed again. | Journal plus `Restart(K)` [SRC docs/internals/range-engine.md:574-584 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L574-L584). |
| Failure handling | botocore retries each request (adaptive mode, 10 attempts). A failed range ends its thread and the run fails. | Failures the provider classes as retryable are requeued after a backoff [SRC docs/internals/range-engine.md:33-36 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L33-L36). |
| Process model | `-P` spawned CPython processes × `-w` threads, one shard writer per process. | One Go binary; workers take ranges from a LIFO stack [SRC docs/internals/architecture.md:3-4 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/architecture.md#L3-L4); [SRC docs/internals/architecture.md:186-189 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/architecture.md#L186-L189). |
| Output order | Piecewise sorted shards. | Globally key-sorted Parquet, built without an external sort [SRC docs/internals/architecture.md:15-22 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/architecture.md#L15-L22). |

**What a run could show.** These mechanisms suggest questions that only run
records could answer:

- what the HEAD-per-range choice costs, in HEADs per thousand keys;
- whether ungated donation fragments a listing into many small ranges.
  Upstream's own comment mentions "a 58K-range adaptive listing"
  [SRC src/disk_tree/find/bulk.py:334-342 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L334-L342);
- what a multi-process CPython lister spends in CPU per object.

Nothing in this report answers any of them.

## Upstream's own figures

These are upstream claims, dated and linked. They were not measured on the
study's fixtures or machines, are not comparable to any study row, and are not
adopted here.

- The `-P` help text, present since August 2026, says a single process
  "saturates at ~8K keys/s". It gives figures "measured on CoreWeave: 1/2/4/8/16
  procs -> 8.3K/17.1K/34.5K/68.1K/89.8K keys/s"
  [SRC src/disk_tree/cli/bulk_list.py:46 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L46).
- Comments in the production profile on the `cw` deployment branch describe
  adaptive listings of upstream's S3-compatible CoreWeave buckets, run from
  Google Compute Engine. They report:
  - "34.4 min for 120M objects, 2026-12-01", "CPU-bound (~14 of 16 vCPUs busy)";
  - "148M objects (2026-12-01 …): 41.6 min listing"

  [`job/profiles/cw.yml` lines 20–31 @ `22d809a4c`](https://github.com/Open-Athena/disky/blob/22d809a4c0f3d526cf79126caa84c2df6dd610b5/job/profiles/cw.yml#L20-L31).
  The same profile passes `bulk_args: [-a]` with `threads: 8`
  [`cw.yml` lines 100–103](https://github.com/Open-Athena/disky/blob/22d809a4c0f3d526cf79126caa84c2df6dd610b5/job/profiles/cw.yml#L100-L103).
- The design note's acceptance target, still unchecked, is to list 92.7M
  objects from a laptop in at most 15 min with 32 workers. It also records a
  toy simulation, "2.7s → 1.15s at 100-page toy scale"
  [SRC specs/done/adaptive-listing.md:46 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/specs/done/adaptive-listing.md#L46);
  [SRC specs/done/adaptive-listing.md:75-81 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/specs/done/adaptive-listing.md#L75-L81).

The repository holds no comparison with any other lister.

## Risks and open questions for a runnable capsule

1. **The HEAD per range** is the one real obstacle. Under the study's replay
   server, a run splits only if HEAD is answered. On live S3, the credential
   needs `s3:GetObject` as well as `s3:ListBucket`. The options are an owner
   decision, set out in the [onboarding checklist](onboarding.md).
2. **No anonymous mode.** Every case signs, so the capsule declares no
   unsigned path, as s3p, s3kor and ps3 do.
3. **The storage class is lossy.** It cannot carry the contract's fifth field
   honestly; see the checklist for the proposed four-field declaration.
4. **`os.cpu_count()` in a container** reports the host's processors, so an
   unset `-P` could spawn far more interpreters than the container may use.
   The capsule should always pass `-P`.
5. **The Python floor.** The lockfile needs Python 3.12 or later. The study's
   toolbox base ships 3.11.
6. **The closing duplicate check** runs inside the timed command. Its DuckDB
   memory grows with the listing, so the memory ceiling applies to it as well.
7. **Synthesized split keys** can be supplementary-plane code points. They
   reach the endpoint as `StartAfter` values and HEAD keys, so they belong in
   endpoint qualification.
8. **No omission check.** A short chain from an S3-compatible service would go
   unnoticed by the tool; only the study's verifier could catch it.
