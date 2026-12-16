# disky listing: source research

Read on 2026-12-16. This is **not a run record**. Nothing was run against a
bucket, an S3-compatible service or the study's replay server, and no container
was built. The package was installed once on a workstation, from the pinned
commit and its lockfile, to resolve the dependency closure and read
`disk-tree bulk-list --help`; dependency behaviour cited below was read in that
installation. Every behavioural statement is a mechanism or a risk read from
source, documentation or upstream configuration, and statements marked
`[inferred]` go further than any one line of source. Upstream's own
performance figures are quoted as dated upstream claims and are not adopted.
Each source label names a path, its lines and the commit, and links to the
file at that commit.

## Identity and scope

| Field | Value |
| --- | --- |
| Repository | [`Open-Athena/disky`](https://github.com/Open-Athena/disky). The same history is also published as `runsascoded/disky`, which was renamed from `runsascoded/disk-tree` (the old URL redirects). The command, Python package and environment variables keep the old name: `disk-tree`, `disk_tree`, `DT_*`. |
| Branch carrying the lister | `cloud`. The default branch, `front-door`, holds the public site and documentation. The deployment branches (`cw`, `gcs`, `hf`, `r2`) merge from `cloud`. All four contain the last change to the listing modules (`336ebb33d`), and `cw` also contains the pinned commit. |
| Pinned commit | `1e0b516a57c1eeac994ab158c1634f990333170f`, committed 2026-12-15 19:10 −05:00. `cloud` still pointed at it when fetched on 2026-12-16. |
| Release | **None for the lister.** GitHub lists no releases on `Open-Athena/disky`, and its tags mark archives and site builds. PyPI's `disk-tree` 0.0.1 and 0.0.2 date from 2023. They predate the present `bulk-list` implementation; their description enumerates S3 through a cached `aws s3 ls --recursive`. `pyproject.toml` says `version = "0.1.0"`; that string is not a release. A capsule therefore pins a commit, not a tag. |
| Listing code stability | `bulk_adaptive.py` and `bulk_s3.py` were last changed on 2026-10-22 (`336ebb33d`). `bulk_adaptive.py` first appeared on 2026-08-15. At the `cw` deployment branch head (`22d809a4c`, 2026-12-15) the listing files, `pyproject.toml` and `uv.lock` are identical to the pin. |
| Python | `pyproject.toml` declares `requires-python = ">=3.11"` [SRC pyproject.toml:8 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/pyproject.toml#L8), but `uv.lock` resolves the whole workspace, including the `cloud/` overlay, and requires `>=3.12` [SRC uv.lock:3 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/uv.lock#L3). |
| Listing dependencies (locked) | boto3 and botocore 1.43.75, s3transfer 0.19.2 (the S3 client); s3fs 2026.9.0 with aiobotocore 3.9.1 and fsspec 2026.9.0 (prefix discovery in planned mode, and output paths); pandas 3.0.6 and pyarrow 26.0.1 (shards); duckdb 1.5.6 (the duplicate check). `uv sync --frozen --extra s3 --no-dev` installed these versions. |
| Licence | No LICENSE file in the tree; `pyproject.toml` declares `license = {text = "Apache License 2.0"}` [SRC pyproject.toml:7 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/pyproject.toml#L7). |

disky describes itself as a cloud storage analyser: a scanning and indexing
command-line tool for S3, R2 and GCS buckets, plus a treemap site over its
indexes that can drill in, filter and diff between scans
[SRC README.md:8 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/README.md#L8);
[SRC README.md:35 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/README.md#L35).
Listing is the first of two steps. `disk-tree bulk-list` writes one Parquet row
per listed object ("layer 1"), and `disk-tree import` aggregates those rows per
path for the site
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
[SRC bench/full-scan/Cargo.toml:5 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/bench/full-scan/Cargo.toml#L5).
Its dependencies include no S3 client; its one HTTP crate, `tiny_http`, is a
server
[SRC bench/full-scan/Cargo.toml:17-31 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/bench/full-scan/Cargo.toml#L17-L31).
A search of its source finds no `ListObjects` or `StartAfter`.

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
  first page. disky sets no delimiter and no `MaxKeys`, so the page size is the
  service's default (1,000 on S3). It does not list versions.
- **`HeadObject`** on a range whose start is not empty (below).

Two dependency behaviours, read in the installed botocore 1.43.75:

- botocore adds `encoding-type=url` to a `ListObjectsV2` request that did not
  set it, and URL-decodes the keys when the response says
  `EncodingType=url` (`botocore/handlers.py` lines 823–829, 848–860 and
  883–897). A service that ignores the parameter returns raw keys, which are
  then used as returned.
- The paginator stops when the response is not truncated or carries no next
  token, and raises `PaginationError` when a next token equals the one just
  before it; a token repeated after other tokens is not detected there
  (`botocore/paginate.py` lines 311–313 and 322–331).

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
- On a cold run the queue starts with **one range**: `("", None)` for a whole
  bucket, or `(P/, next_prefix(P/))` for a prefix `P`. With `--warm-from`, it
  starts instead with the ranges recorded by a previous run
  [SRC src/disk_tree/find/bulk_adaptive.py:428-434 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L428-L434).
  A prefix is made a folder: it is stripped of `/` at both ends and given one
  trailing `/`, so `-p logs` lists `logs/…` and not `logs-2026…`. The URI's
  path serves as the prefix when `-p` is absent
  [SRC src/disk_tree/cli/bulk_list.py:126 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L126).
- `-P` processes, started with the `spawn` method, each run `-w` threads, and
  each thread is an independent range loop. One `multiprocessing` queue of
  ranges is shared by all of them, with two shared integers: `idle`, the
  threads currently waiting for a range, and `outstanding`, the ranges queued
  or in progress
  [SRC src/disk_tree/find/bulk_adaptive.py:436-442 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L436-L442).
  A thread counts itself idle around its wait for a range
  [SRC src/disk_tree/find/bulk_adaptive.py:242-258 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L242-L258);
  each process starts its threads and joins them before its writer finishes
  [SRC src/disk_tree/find/bulk_adaptive.py:357-369 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L357-L369).
  With `-P 1` (or a negative `-P`, below) the threads run inside the command's
  own process, otherwise in spawned children
  [SRC src/disk_tree/find/bulk_adaptive.py:454-462 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L454-L462).
- The default `-P` is `os.cpu_count()`
  [SRC src/disk_tree/cli/bulk_list.py:24-27 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L24-L27),
  which counts the host's processors and does not read a container's CPU
  quota. The default `-w` is 3
  [SRC src/disk_tree/cli/bulk_list.py:48 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L48).
- There is no coordinator. A thread takes a range, opens one page stream on
  it, keeps the rows below `end` on each page, and stops at the first page that
  crosses `end`
  [SRC src/disk_tree/find/bulk_adaptive.py:272-294 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L272-L294).
  S3 has no end bound, so the page that crosses `end` is fetched in full and
  its rows at or past `end` are dropped by this range; the range that owns
  those keys lists them itself. The lister ignores the end hint on S3
  [SRC src/disk_tree/find/bulk_s3.py:161-166 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L161-L166).

### The split rule: the owner donates its upper half

The gate, in the order the loop evaluates it
[SRC src/disk_tree/find/bulk_adaptive.py:275-309 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L275-L309):

1. Every page the stream yields increments `pages_since_split`, including an
   empty page and the one-row page a successful HEAD yields.
2. An empty page then skips the rest of the loop body, so no donation is
   considered after it.
3. A page that crosses `end` ends the range before the gate.
4. Otherwise the thread donates when `pages_since_split >= 2`, it has kept at
   least one key, and `idle.value > 0`.
   `_MIN_PAGES_BEFORE_SPLIT = 2`
   [SRC src/disk_tree/find/bulk_adaptive.py:66-71 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L66-L71).
5. A successful donation resets `pages_since_split` to 0.

`idle` and `outstanding` are `multiprocessing` values created with the
default lock [SRC src/disk_tree/find/bulk_adaptive.py:439-440 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L439-L440),
and CPython's synchronized wrapper takes that lock to read `.value`
(`multiprocessing/sharedctypes.py`). The read is therefore a locked snapshot.
The decision that follows is not atomic with it: between the read and the
`put`, other owners can read the same idle count, and nothing reserves the idle
thread for one of them. Several owners can donate for a single idle thread.

The donation computes a split key `mid` and, if `last < mid < end`:

1. adds one to `outstanding`;
2. puts `(mid, end)` on the shared queue;
3. sets its own `end = mid`.

The remaining interval `(last, end)` is thus divided into a kept `(last, mid)`
and a queued `[mid, end)`. The owner keeps its paginator, so the lower half
does not open a new chain; listing it still takes the owner's further `LIST`
pages until one reaches `mid`. The thread that receives `[mid, end)`, in any
process, opens a new chain at `mid`.

Because the gate runs after a non-empty page that does not cross `end`, it
can also fire after the last page the service returns for the range (an
unbounded range, or a bounded one whose keys stop short of `end`): the owner
learns that the page was final only when the paginator stops. The recipient of such a donation finds nothing, at the cost of its
HEAD and one `LIST` `[inferred]`.

What the rule does not contain:

- **No remainder estimate and no admission gate.** The decision reads no page
  density and no key count.
- **No donor ranking.** Any owner that passes the gate may donate.
- **No reservation**, as above.

Upstream gives the two-page re-arm as the guard against "one worker" flooding
"the queue with slivers every page"
[SRC src/disk_tree/find/bulk_adaptive.py:295-297 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L295-L297).

### Split keys

Keys are Python strings, compared by code point. Upstream argues that this
order equals UTF-8 byte order, the order S3 lists in
[SRC src/disk_tree/find/bulk_adaptive.py:33-36 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L33-L36).

- **Bounded range.** `key_midpoint(last, end)` finds the first position where
  the two keys differ and takes the integer midpoint of their code points,
  skipping surrogates. When the two code points are adjacent, it descends into
  `last`'s branch. At each descent position the midpoint is capped by an ASCII
  class of `last`'s character there: below `:` for `0`–`9`, below `{` for
  `a`–`z`, below `[` for `A`–`Z`. A character at its class edge (`9`, `z`,
  `Z`) has no room, so the descent moves one position further. The descent is
  limited to `len(last) + 32` positions, and `None` means "do not split now"
  [SRC src/disk_tree/find/bulk_adaptive.py:102-165 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L102-L165).
- **Unbounded range.** `open_split(first, last)` finds where the range's first
  and latest keys diverge and bisects between `last`'s character at that
  position and the top of its ASCII class. If that character is outside the
  three classes (`/`, `-`, `_`, …), or at its class edge, it returns `None` and
  the owner tries again after a later page
  [SRC src/disk_tree/find/bulk_adaptive.py:168-192 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L168-L192).
- Split keys are synthesized from `last`, `end` and, on the unbounded range,
  `first`. No request probes for structure or snaps a key to a real object.
- Split keys are not restricted to a safe alphabet and have no byte-length
  bound. When the descent reaches a character outside the three classes, or
  runs past the end of `last`, the midpoint is taken against the top of
  Unicode
  [SRC src/disk_tree/find/bulk_adaptive.py:139-153 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L139-L153).
  The result is a supplementary-plane code point, four bytes in UTF-8: where
  `last` has `/`, U+88017; past its end, U+87FFF. So a split key can be up to
  four bytes longer than `last`. S3 limits keys to
  [1,024 bytes of UTF-8](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-keys.html);
  a `last` near that limit whose descent runs through class-edge characters
  can produce a split key over it `[inferred]`. Such keys go out as HEAD keys
  and `StartAfter` values; how a service answers one is unverified.

### The inclusive start on S3 costs a HEAD per range

S3's `StartAfter` is exclusive, but disky's ranges start inclusively. To
reconcile the two, `stream_pages` first sends
`head_object(Bucket, Key=start)` for a range whose `start` is not empty
[SRC src/disk_tree/find/bulk_s3.py:173-183 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L173-L183):

- A **200** response becomes a one-row page built from the HEAD response:
  `ContentLength`, `LastModified`, `StorageClass` and `ETag`.
- An error whose code is **`404` or `NoSuchKey`** is taken to mean the key is
  absent.
- Any other error is re-raised.

The range then lists with `Prefix` (when there is one) and `StartAfter=start`
[SRC src/disk_tree/find/bulk_s3.py:185-195 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L185-L195).
The HEAD carries no prefix. An empty `start` gets neither a HEAD nor a
`StartAfter`. A stubbed botocore test pins both sequences
[SRC tests/test_bulk_s3.py:43-80 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/tests/test_bulk_s3.py#L43-L80).

When HEADs are issued, from source: a range with a non-empty start sends its
HEAD when a thread takes it. That covers

- every donated range, since `mid` is never empty: whichever thread takes it
  sends the HEAD. A donation needs only an earlier snapshot of `idle` above
  zero; by the time the range is queued, another owner's donation may have
  taken that idle thread (see "The split rule");
- a prefixed cold run's seed range, which starts at `P/`, before its first
  `LIST`;
- each warm seed whose recorded start is not empty.

With `-w 0` or a negative `-w` no thread takes any range, so no HEAD (and no
`LIST`) is sent at all (see "Knobs").

The configuration that issues **no HEAD by construction** is a cold,
whole-bucket run with one thread in total (`-P 1 -w 1`): its single thread is
never counted idle while it holds the range, so it never donates. A cold
whole-bucket run with more threads issues HEADs only if it donates. It may
finish without donating, for example when the bucket ends before the second
page.

Consequences, read from source and not observed:

- **How often a HEAD finds an object is an open question.** A split key is
  synthesized and need not name an object, but how often it does depends on
  the keyspace and has not been measured. A HEAD that does find one is a
  `GetObject`-class request.
- **Permissions.** AWS documents that
  [`HeadObject`](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html)
  needs `s3:GetObject`. It also documents that, for a key that does not exist,
  a caller holding `s3:ListBucket` gets 404 and one without it gets 403. For a
  credential with `s3:ListBucket` but not `s3:GetObject`, the documentation
  therefore leaves open what a HEAD on a missing split key returns; a 404 would
  be accepted as "absent". A range fails only when its HEAD's final answer is
  something other than 200, `404` or `NoSuchKey`. Which HEAD, if any, first
  gets such an answer under that credential has not been run.
- **A refusing endpoint.** botocore reports an error response that has no body
  under its HTTP status code (`str(status_code)` in `botocore/parsers.py`). A
  HEAD response has no body, so a refusal reaches disky as `403`, `405` and so
  on, which it re-raises.
- **A false 404 is a silent omission.** An endpoint that answered 404 for a
  key that exists would make disky treat the key as absent; the following
  `StartAfter=start` then skips it. Nothing in disky would notice
  `[inferred]`.
- **A boundary row comes from HEAD, not from LIST.** S3's HEAD omits
  `x-amz-storage-class` for STANDARD objects, so such a row carries class
  `None` (mapped to 0, below) where a LIST row for the same object carries 1.
  HEAD's `Last-Modified` is an HTTP date with whole-second precision; LIST's
  carries milliseconds.

### Termination, failure and completeness

- **Termination.** A range is counted in `outstanding` before it is queued,
  and the counter drops in a `finally` when the range ends, however it ends. A
  thread exits when a 0.25 s wait for a range times out while `outstanding` is
  0
  [SRC src/disk_tree/find/bulk_adaptive.py:242-256 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L242-L256);
  [SRC src/disk_tree/find/bulk_adaptive.py:313-319 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L313-L319).
- **A failed range is not retried or requeued.** Its exception ends that
  thread's loop and is stored
  [SRC src/disk_tree/find/bulk_adaptive.py:351-355 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L351-L355).
  The process joins all its threads, lets its writer drain, and then raises
  the first stored error
  [SRC src/disk_tree/find/bulk_adaptive.py:357-369 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L357-L369);
  [SRC src/disk_tree/find/bulk_adaptive.py:385-395 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L385-L395).
  A thread that has not failed stops when `outstanding` reaches 0 (or when
  the orphan guard below exits its process), so a process with a surviving
  thread raises after the rest of the run has drained.
- **The parent.** With `-P` above 1, the parent waits up to 5 s at a time for
  a child's result and looks at exit codes only when that read raises, which
  is ordinarily a timeout.
  If a child has then exited non-zero, it terminates every worker and raises
  [SRC src/disk_tree/find/bulk_adaptive.py:466-476 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L466-L476).
  A failed child raises before it posts a result, so the parent never counts
  it as collected.
- **Under refused HEADs** `[inferred]`, the timing depends on the case:
  - A prefixed cold run fails at its seed's HEAD, before its first `LIST`.
  - In a cold whole-bucket run, the original owner keeps listing and donates
    while some thread is idle; each recipient's thread ends on its HEAD. The run
    ends early only if some process loses all its threads and the parent's
    next results read then raises (ordinarily a timeout, but any exception
    from that read leads to the same exit-code check); otherwise it ends after
    the owner has listed the rest. With
    `-P 1`, the process raises after its surviving threads finish.
  - A warm start can have several owners from the outset, as many as there
    are seeds and threads to take them, and each seed with a non-empty start
    begins with a HEAD as a thread takes it.

  In each case the exit is non-zero, `_SUCCESS.json` is not written, and the
  shards already written stay on disk.
- **The partition argument.** On a cold run the seed covers the requested
  scope, and a donation divides the remaining `(last, end)` into `(last, mid)`
  and `[mid, end)`. The marker records each finished range's
  `[start, end, rows]`. Upstream notes that these ranges "are disjoint by
  construction and prove nothing about what was actually emitted"
  [SRC src/disk_tree/find/bulk_adaptive.py:510-526 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L510-L526).
  A warm start replaces the seed with the recorded ranges, which need not
  partition the requested scope (next section).
- **The post-run check is for duplicates only.** DuckDB compares `count(*)`
  with `count(DISTINCT name)` over the shards. A mismatch raises
  `DuplicateKeysError` and leaves the shards without a marker
  [SRC src/disk_tree/find/bulk_adaptive.py:527-546 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L527-L546).
  Upstream added the check after a run in August 2026 that it reports wrote
  9,372,828 duplicate rows and exited 0. It attributes those rows to children
  of an earlier, killed run that were still writing into the same directory
  [SRC src/disk_tree/find/bulk_adaptive.py:210-224 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L210-L224).
  That account is upstream's. The guard it added compares each child's parent
  process id with the one sampled when the child started, polls it while
  waiting for a range and before each page, and exits the child on a change
  [SRC src/disk_tree/find/bulk_adaptive.py:250-252 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L250-L252);
  [SRC src/disk_tree/find/bulk_adaptive.py:276-278 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L276-L278);
  [SRC src/disk_tree/find/bulk_adaptive.py:347-353 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L347-L353).
  A parent that died before that first sample is not detected `[inferred]`.
- **No omission check.** No step detects a service that ends a `StartAfter`
  chain early, and the result is not compared with a store-side count.
- **Concurrent writes.** Each range is a live chain with no snapshot. The
  marker brackets the scan with `started` and `finished` instants
  [SRC src/disk_tree/find/bulk.py:345-348 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L345-L348).

### Warm start

`--warm-from DIR` reads a previous adaptive run's `_SUCCESS.json` and returns
each recorded `(start, end)` pair as a seed. It discards the row counts and
refuses a marker without ranges, such as one from planned mode
[SRC src/disk_tree/find/bulk_adaptive.py:549-561 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L549-L561).
The seeds go on the queue as they are and split as on a cold run; nothing
merges or thins them, so each seed with a non-empty start costs a HEAD. The
seeds replace the prefix seed
[SRC src/disk_tree/find/bulk_adaptive.py:428-434 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L428-L434),
while the prefix is still sent with each `LIST` and is not sent with the HEAD
[SRC src/disk_tree/find/bulk_s3.py:173-190 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L173-L190).
Nothing checks the marker's bucket or prefix against the run. Two risks follow
`[inferred]`:

- **Omission.** If the recorded ranges do not cover the requested scope, for
  example a marker from another prefix, the uncovered keys are never listed,
  and the run can still succeed.
- **An out-of-scope row.** If a recorded start outside the requested prefix
  names an existing object, its HEAD row is emitted, because the HEAD carries
  no prefix.

A search of the `job/`, `cloud/`, `deploy/` and `infra/` trees on the `cw`,
`gcs`, `hf` and `r2` branches finds no `--warm-from` in upstream's deployment
configuration.

### Memory, retries, credentials, interruption

- **Buffers and their thresholds.** Each thread appends a whole page to its
  buffer and then hands the buffer on once it holds at least
  `BATCH_ROWS = 200,000` rows, so a handed-on frame can exceed that by up to a
  page
  [SRC src/disk_tree/find/bulk_adaptive.py:285-288 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L285-L288).
  The frame goes to the process's writer through a queue of at most `-w`
  frames, and a thread blocked on a full queue holds its frame
  [SRC src/disk_tree/find/bulk_adaptive.py:339-345 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L339-L345).
  The writer appends whole frames and writes a shard once it holds at least
  `ROWS_PER_SHARD = 1,000,000` rows, concatenating them first, so a shard can
  exceed that by up to a frame
  [SRC src/disk_tree/find/bulk_adaptive.py:376-396 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L376-L396);
  [SRC src/disk_tree/find/bulk.py:58-61 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L58-L61).
  Shards use row groups of 65,536 rows
  [SRC src/disk_tree/find/bulk.py:334-361 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L334-L361).
- **Structures without a stated bound.** The shared range queue has no size
  limit [SRC src/disk_tree/find/bulk_adaptive.py:437 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L437), and a warm
  start puts every recorded range on it at once. Each process keeps one record
  per finished range, and the parent gathers them all
  [SRC src/disk_tree/find/bulk_adaptive.py:452-482 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L452-L482).
  The closing distinct count is DuckDB's, run with 8 threads under DuckDB's
  default memory limit [SRC src/disk_tree/find/bulk_adaptive.py:527-534 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L527-L534).
  How peak memory scales with `-P`, `-w`, the range count and the bucket is
  unverified.
- **Retries.** Each thread has its own boto3 client configured with
  `retries={"mode": "adaptive", "max_attempts": 10}`: botocore's client-side
  rate limiter plus backoff, per thread. `DT_S3_MAX_ATTEMPTS` overrides the
  number. botocore reads `max_attempts` here as retries after the first
  attempt, so the default allows up to 11 attempts of a retryable request; the
  pinned test asserts `total_max_attempts` 11
  [SRC src/disk_tree/find/bulk_s3.py:74-86 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L74-L86);
  [SRC tests/test_bulk_s3.py:99-115 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/tests/test_bulk_s3.py#L99-L115).
  disky sets no connect or read timeout of its own, so botocore's defaults
  apply.
- **Endpoint and addressing.** `-E/--endpoint-url` selects an S3-compatible
  endpoint. `DT_S3_ADDRESSING_STYLE` (`virtual`, `path` or `auto`) overrides
  boto's addressing style, and `-r` sets the region
  [SRC src/disk_tree/find/bulk_s3.py:69-96 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L69-L96).
- **Credentials.** boto3's ambient chain applies, or `-f/--profile` selects a
  named profile
  [SRC src/disk_tree/find/bulk_s3.py:97-100 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L97-L100).
  **There is no anonymous mode**: a search of `src/` finds no unsigned
  configuration and no flag for one, so requests are signed and a run without
  credentials cannot list.
- **Interruption and resume.** There is no resume. Behaviour over an output
  directory that already holds shards depends on `-x`
  [SRC src/disk_tree/find/bulk.py:379-409 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L379-L409):
  - `error`, the default, refuses it;
  - `clear` deletes the shards and the marker, then lists;
  - `reuse` returns a completed run's marker without listing, or clears a
    partial run's shards and lists.

## Output and the five contract fields

Each process writes `shard-<process>-<n>.parquet` into the output directory, a
local path or an fsspec URL. The parent then writes `_SUCCESS.json`:
`{bucket, prefix, objects, mode, ranges, started, finished}`. `objects` is the
sum of the rows the run's own workers wrote. A run that wrote no rows gets one
empty shard in the same schema
[SRC src/disk_tree/find/bulk_adaptive.py:482-503 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L482-L503).
Progress goes to stderr, and the listing is not written to stdout.

The columns are `bucket`, `name`, `size_bytes`, `created`,
`storage_class_id`, `generation` (null on S3) and `version`
[SRC src/disk_tree/find/bulk.py:295-331 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L295-L331):

| Contract field | disky column | Notes |
| --- | --- | --- |
| key | `name` | Each entry the range keeps, below its current `end`, becomes a row; entries at or past `end` are dropped by that range. The adaptive path applies no other filter, and folder-marker objects are ordinary rows. |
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
so on S3:

- `STANDARD` → 1;
- any other S3 class → 0;
- an absent class → 0. That covers a HEAD row for a STANDARD object, and any
  S3-compatible service that omits the element.

The raw string is not kept. `S3_CLASS_IDS` maps S3's classes
[SRC src/disk_tree/listing.py:40-51 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/listing.py#L40-L51),
and its one use is the S3 Inventory branch of listing import
[SRC src/disk_tree/listing.py:85-95 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/listing.py#L85-L95).
Recovering the class from `bulk-list` would take a code change.

**Order.** Keys ascend within a range, but a shard can interleave the ranges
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
| `DT_S3_MAX_ATTEMPTS` | 10 | botocore's retries per request, after the first attempt. |
| `DT_S3_ADDRESSING_STYLE` | boto's choice | `virtual`, `path` or `auto`. |

Some flags are refused on this path
[SRC src/disk_tree/cli/bulk_list.py:72-97 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L72-L97):

- `-c/--crc32c` applies to `gcs://` only;
- `-D`, `-L` and `-l` apply to `hf://` only;
- `-W/--weights-from` is refused together with `-a`.

**Out-of-range values are accepted.** `-P` and `-w` are plain integers
[SRC src/disk_tree/cli/bulk_list.py:46-48 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L46-L48).

- `-P 0` falls back to the default, because the default applies whenever the
  value is falsy [SRC src/disk_tree/cli/bulk_list.py:24-27 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/cli/bulk_list.py#L24-L27). A
  negative `-P` takes the in-process path.
- `-w 0` or a negative `-w` starts no range threads. Each process then posts
  zero rows, the run writes the empty shard, the duplicate check passes, and
  `_SUCCESS.json` is written with `objects: 0`, without the seeds having been
  listed `[inferred]`
  [SRC src/disk_tree/find/bulk_adaptive.py:357-369 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L357-L369);
  [SRC src/disk_tree/find/bulk_adaptive.py:392-396 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L392-L396);
  [SRC src/disk_tree/find/bulk_adaptive.py:484-501 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L484-L501).
  That is a false success a caller has to prevent.

There is no page-size knob and no flag that turns off the HEAD. `-P 1 -w 1`
on a cold whole-bucket run prevents splitting, because its one thread is never
idle while it holds the range. The help text's figures are covered under
[upstream's own figures](#upstreams-own-figures).

## The default planned mode (context)

Without `-a`, `bulk-list` runs prefix discovery plus supplied partitions
[SRC src/disk_tree/find/bulk.py:483-560 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L483-L560):

1. A two-level `s3fs` `ls` of the scope finds the files at depth 1 and 2 and
   the folders at depth 2
   [SRC src/disk_tree/find/bulk.py:148-185 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L148-L185).
   s3fs makes these as `Delimiter="/"` listings (`_lsdir` and `_iterdir`,
   `s3fs/core.py` lines 855–880 and 899–936 in the installed 2026.9.0),
   through an `S3FileSystem` constructed without
   `anon`
   [SRC src/disk_tree/find/bulk_s3.py:228-238 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L228-L238).
2. With `-W <prior listing glob>`, a folder heavier than one stream's ideal
   share is first cut at name boundaries drawn from a reservoir sample of the
   prior listing (DuckDB `quantile_disc`). When the sample yields no
   boundaries or repeated ones, the folder is kept whole
   [SRC src/disk_tree/find/bulk.py:538-543 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L538-L543).
3. The folders and pieces are then packed across processes with a
   longest-processing-time heap
   [SRC src/disk_tree/find/bulk.py:188-202 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L188-L202).
   Each piece is consumed as an inclusive-start range with the same HEAD
   compensation; the first piece of a folder has no start and sends no HEAD
   [SRC src/disk_tree/find/bulk.py:205-255 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L205-L255);
   [SRC src/disk_tree/find/bulk_s3.py:103-152 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L103-L152).
   The later pieces start at keys from the prior listing; whether they still
   exist when the HEAD is sent is an open question. Without `-W`, planned mode issues
   no HEAD, and each depth-2 folder is listed by one chain.

Discovery skips entries it cannot place: a folder's own entry, nested
prefixes, and what it logs as "unparseable" entries. For a folder's own entry
it asks `placeholder_rows` to supply the object, and on S3 that returns an
empty list
[SRC src/disk_tree/find/bulk_s3.py:200-206 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_s3.py#L200-L206).
Whether a shallow folder-marker object can drop out this way depends on what
s3fs's `ls` returns, and is not established here. Planned mode has no
duplicate check and records no ranges. It is described for completeness; the
proposed subject is the adaptive mode.

## Where it sits, and the comparison with Swath

**Family.** The adaptive mode belongs with
[speculative range splitting](../../README.md#speculative-range-splitting), the
family of [S3P](../../s3p/) and [Swath](../../swath/) in the study's catalog.
The planned mode belongs with prefix discovery and supplied partitions.

**Conflict of interest.** Varve maintains this study and builds Swath. The
comparison uses Swath's public source at release v0.6.0, tag commit
`4428c7ce12e173acc46a7c6965e776a58f4f7c70`, which is a later and different
engine from the Swath 0.3.2 capsule in the current release. Both columns cite
implementation where it exists and are held to the same evidence rule; neither
column is a measurement. The table compares mechanisms, ranks nothing and
predicts no outcome. disky's repository does not mention Swath, and nothing
here implies a relationship in either direction.

**Scope.** disky's column is `disk-tree bulk-list -a` on S3 with its defaults.
Swath's column is `swath list` on S3 with its command defaults: the
delimiter seed on, structure probes on their evidence, and the adaptive request
limiter on
[SRC internal/cli/groups.go:81-88 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/cli/groups.go#L81-L88).
Swath's diagnostic switches (`swath diag list --no-seed`, `--structure`,
`--slow-split`) are noted where they change a cell
[SRC internal/cli/groups.go:99-108 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/cli/groups.go#L99-L108).

**Shared shape.** Both engines split a range on the owner's side when another
worker is idle, both can synthesize a split key from the keys they have seen,
and both can warm-start from a previous listing's boundaries. They differ on
the details below.

| Mechanism | disky `bulk-list -a` @ `1e0b516a5` | Swath `swath list` v0.6.0 @ `4428c7ce1` |
| --- | --- | --- |
| Range form on S3 | `[start, end)`. A HEAD on each non-empty start keeps the start inclusive. | `(lo, hi]`. A chain's first request carries `start-after` when its lower bound is not empty, and continuation requests carry the token instead [SRC internal/source/s3/s3.go:349-358 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/s3/s3.go#L349-L358); an empty value is left out of the request [SRC internal/source/s3/client/client.go:231-233 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/s3/client/client.go#L231-L233); [SRC internal/source/s3/client/client.go:355-360 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/s3/client/client.go#L355-L360). No end bound is sent, and the engine trims keys past `hi` [SRC internal/source/keyrange/parallel.go:730-743 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L730-L743). For a provider whose start bound is inclusive, the engine drops a key equal to the bound from the chain's first page [SRC internal/source/keyrange/engine.go:427-436 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/engine.go#L427-L436). |
| Initial division | One range on a cold run; the recorded ranges under `--warm-from`. | The command's policy turns the seed and its first data page on [SRC internal/source/keyrange/policy.go:44 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/policy.go#L44). The seed lists folders level by level in waves, within 64 requests and 6 round trips [SRC internal/source/keyrange/seed.go:26-40 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/seed.go#L26-L40); [SRC internal/source/keyrange/seed.go:468-493 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/seed.go#L468-L493). The first wave also fetches the scope's first data page: when that page is not truncated the seed emits it and stops, otherwise the page is discarded [SRC internal/source/keyrange/seed.go:184-203 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/seed.go#L184-L203); [SRC internal/source/keyrange/seed.go:349-395 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/seed.go#L349-L395). The tiles are cut at real folders, subsampled to at most `min(1000, 4 × workers)` cuts, plus an optional synthesized sentinel bound after the last top-level folder, and an open last tile [SRC internal/source/keyrange/seed.go:263-308 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/seed.go#L263-L308). Under the diagnostic `--no-seed`, one root range. |
| Split trigger | After a non-empty page, two pages since the range began or last donated, and a locked read of `idle` above zero. The donation is not atomic with that read and reserves nothing. | After a continuing page: `hunger = workers − active − queued` [SRC internal/source/keyrange/parallel.go:1237-1243 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1237-L1243); the range must rank among the `hunger` largest eligible ranges [SRC internal/source/keyrange/parallel.go:1088-1115 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1088-L1115); an accepted split reserves its two children in the queued count under the engine's mutex [SRC internal/source/keyrange/parallel.go:1220 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1220). In a run planned from a counted prior, once its window binds, demand can be withheld from a range under two tiles. The diagnostic `--slow-split` splits without an idle worker. |
| Remainder estimate and admission | None. | On a cold run, an estimate from the range's last page; none when the page holds fewer than two keys [SRC internal/source/keyrange/admission.go:89-94 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/admission.go#L89-L94). In a run seeded from a counted prior, a tile's remaining prior count replaces the page estimate for ranking and the gates until the range lists past it [SRC internal/source/keyrange/parallel.go:819-833 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L819-L833); [SRC internal/source/keyrange/parallel.go:866-876 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L866-L876). On bounded ranges with an estimate, gates refuse a remainder under 2 pages or a child under 1 page, overridden after 4 refusals in a row [SRC internal/source/keyrange/admission.go:28-50 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/admission.go#L28-L50); [SRC internal/source/keyrange/parallel.go:1176-1214 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1176-L1214). With no estimate the gates do not apply. The page estimate reads one page; Swath's own documentation says it errs long on hierarchical keys [SRC docs/internals/range-engine.md:400-403 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/range-engine.md#L400-L403). |
| Split key | Synthesized only: code-point bisection with an ASCII-class-capped descent; no alphabet restriction, no byte-length bound. | Synthesized by default: the further of an anchor reflection and a galloped density step, or a midpoint below the ceiling [SRC internal/source/keyrange/parallel.go:1017-1052 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1017-L1052). A real folder boundary from a structure probe replaces it in a bounded range, and on the open frontier when it lies further [SRC internal/source/keyrange/parallel.go:1120-1132 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1120-L1132); [SRC internal/source/keyrange/structure.go:142-151 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/structure.go#L142-L151). A probe is one delimiter request per folder level, `max-keys` 32, sent only while a worker is idle [SRC internal/source/keyrange/structure.go:161-180 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/structure.go#L161-L180); [SRC internal/source/keyrange/structure.go:211-230 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/structure.go#L211-L230). Candidate keys pass a safety guard before use [SRC internal/source/keyrange/parallel.go:1155-1176 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L1155-L1176). |
| Who continues | The donor keeps its paginator for `(last, mid)`; the recipient opens a new chain (HEAD, then `LIST`). | The owner's `Expand` returns two children, lower and upper, and each starts a new chain [SRC internal/source/keyrange/parallel.go:907-918 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L907-L918). |
| Upper bound on S3 | A range ends at the first page that holds a key at or past `end`; that page's keys past `end` are dropped. If the page also holds keys below `end` it is partly discarded; if the previous page ended just below `end`, it is a whole extra request discarded. A chain that the service ends first (the scope or the prefix runs out) fetches nothing past `end`. | The same trim. A page whose last kept key equals `hi` ends the range with no further request [SRC internal/source/keyrange/parallel.go:730-743 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L730-L743). A page the service marks final is different: on an eligible chain the end check first verifies the claim, which can cost additional requests (a confirmed floor can settle it with none), and can make the chain list on, in which case the page is treated as truncated [SRC internal/source/keyrange/parallel.go:626-684 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L626-L684); [SRC internal/source/keyrange/parallel.go:708 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L708). Only an end the check accepts, or an ineligible chain's final page, ends the range there. Otherwise the page that crosses `hi` is partly or wholly discarded, as for disky. |
| End-of-listing check | None; a post-run duplicate check only. | On S3, a final (not truncated) page of a chain that started after a key, did not reach `hi` and is not a directory-scoped chain is checked before the range ends [SRC internal/source/keyrange/parallel.go:626-631 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L626-L631); [SRC internal/source/keyrange/endcheck.go:154-156 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L154-L156). Chains from the scope's start are not checked. A witness already seen past the page's last key bypasses the initial ladder but not verification: the claim is asked again, which first checks that the witness still exists with a one-key listing of its prefix. A witness still present can lead to listing again after the claimed end, retrying with backoff. A witness that has vanished sends the claim back to confirmation, which a floor, a ladder in flight or its own ladder answers without listing after the claimed end [SRC internal/source/keyrange/endcheck.go:187-195 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L187-L195); [SRC internal/source/keyrange/endcheck.go:223-262 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L223-L262); [SRC internal/source/keyrange/endcheck.go:268-324 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L268-L324); [SRC internal/source/keyrange/endcheck.go:444-445 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L444-L445); [SRC internal/source/keyrange/endcheck.go:576-586 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L576-L586). With no witness, a confirmed floor or a ladder already in flight can answer the claim; failing those it sends its own ladder of `max-keys` 1 requests, switching to full-size pages after a bound the provider refuses [SRC internal/source/keyrange/endcheck.go:612-700 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L612-L700); [SRC internal/source/keyrange/endcheck.go:728-745 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L728-L745). The outcome is to accept the end, list on, or stop the run as omitted, stalled or unconfirmed [SRC internal/source/keyrange/parallel.go:640-684 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/parallel.go#L640-L684); [SRC internal/source/keyrange/endcheck.go:402-407 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/endcheck.go#L402-L407). It detects one failure shape; it is not a completeness guarantee. |
| Warm start | Recorded ranges become seeds; counts discarded; bucket and prefix not checked (risks above). | `--seed-from` takes a dataset or a cut file. A dataset's manifest must name the run's source kind and bucket; its endpoint and region are not checked [SRC internal/inventory/prior.go:122-163 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/inventory/prior.go#L122-L163). A dataset's scope must equal the run's prefix; a cut file records no scope, and each cut must carry the run's prefix [SRC internal/source/prior.go:88-123 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/prior.go#L88-L123); [SRC internal/inventory/prior.go:284-308 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/inventory/prior.go#L284-L308). An uncounted prior is tiled at once into at most `min(1000, 4 × workers)` tiles [SRC internal/source/keyrange/prior.go:155-176 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/prior.go#L155-L176); a counted prior is planned tile by tile, with no cap on the tile count [SRC internal/source/keyrange/plan.go:30-54 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/plan.go#L30-L54); [SRC internal/source/keyrange/plan.go:115-163 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/plan.go#L115-L163). |
| Resume | None. `-x error` (default) refuses existing shards; `clear`, and `reuse` over a partial run, list again from the start. | Only a run with an output directory opens a journal; asked to resume without one, it refuses [SRC internal/inventory/journal.go:144-149 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/inventory/journal.go#L144-L149). Resuming reads the journal, checks that it is resumable and that its identity matches the run, recovers the parts, and reopens it [SRC internal/inventory/journal.go:421-469 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/inventory/journal.go#L421-L469); the run then restarts the engine after the last journalled part's greatest key [SRC internal/inventory/journal.go:891-896 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/inventory/journal.go#L891-L896); [SRC internal/inventory/inventory.go:946-949 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/inventory/inventory.go#L946-L949); [SRC internal/source/keyrange/engine.go:366-368 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/engine.go#L366-L368). |
| Failure handling | botocore retries each request (adaptive mode, up to 11 attempts by default). A failed range ends its thread without requeue, and the run fails. | Two layers. The S3 client retries a retryable failure with full-jitter backoff, by default up to 9 attempts [SRC internal/source/s3/client/client.go:229-249 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/s3/client/client.go#L229-L249); [SRC internal/source/objhttp/objhttp.go:226-255 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/objhttp/objhttp.go#L226-L255). When those are exhausted on a transient failure, the engine asks the page again after a backoff for as long as the run lives [SRC internal/source/keyrange/engine.go:499-512 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/engine.go#L499-L512). What stops a run that makes no progress is a run-wide watchdog: when no progress is seen anywhere in the run for `--stall-timeout` (default 10 minutes), it stops the run as stuck [SRC internal/command/supervise.go:899-956 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/command/supervise.go#L899-L956); [SRC internal/command/flags.go:165 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/command/flags.go#L165). A page that keeps failing while other ranges progress is not stopped by it. |
| Process model | `-P` spawned CPython processes × `-w` threads, one shard writer per process. | One Go process; workers take ranges from a LIFO stack [SRC internal/order/order.go:1048-1111 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/order/order.go#L1048-L1111). |
| Output order | Piecewise sorted shards. | Without `-o`, `swath list` writes text to stdout, a table on a terminal and TSV otherwise; `-o` selects a text file or a dataset directory [SRC internal/command/output.go:178-244 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/command/output.go#L178-L244). In each case one drainer walks the range tree depth-first and emits rows in key order [SRC internal/order/order.go:1680-1748 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/order/order.go#L1680-L1748); a dataset run hands ascending segments to the Parquet router [SRC internal/parquetout/router.go:429-440 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/parquetout/router.go#L429-L440). The ordering has its own costs: rows that arrive ahead of the drainer are held, and when the budget is full they are spilled to disk or their producer waits [SRC internal/order/order.go:1392-1437 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/order/order.go#L1392-L1437). |

**Costs on each side.** disky pays a HEAD for each range with a non-empty
start that a thread takes; a partly or wholly discarded page where a range
ends at `end` (above); and, for a donation made after the service's last page,
the recipient's HEAD and one `LIST` that finds nothing. Swath pays its seed's
delimiter requests and, when the scope is more than a page, a discarded first
page; structure probes, sent only while a worker is idle, at most one in
flight per range and suppressed after eight in a row find no folder
[SRC internal/source/keyrange/structure.go:211-236 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/structure.go#L211-L236);
[SRC internal/source/keyrange/structure.go:45 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/source/keyrange/structure.go#L45);
on each eligible final page, from no additional request to several,
by branch: none when no witness is known and a confirmed floor or a ladder
already in flight answers; a ladder when no witness is known and neither
answers; a one-key witness check when a witness is known, followed by
relisting after the claimed end (with backoff) if the witness is still there,
or by confirmation (floor, shared ladder or its own ladder) if it has
vanished; and further listing when the check makes the chain go on; and the same conditional page past `hi`. None of these costs has been
measured by this study.

**What a run could show.** Questions only run records could answer:

- what the HEAD-per-range choice costs, in HEADs per thousand keys, and how
  often a HEAD finds an object;
- how many ranges ungated donation produces; upstream's own comment mentions
  "a 58K-range adaptive listing"
  [SRC src/disk_tree/find/bulk.py:334-342 @ 1e0b516a5](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk.py#L334-L342);
- what a multi-process CPython lister spends in CPU per object.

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

A search of the repository finds no comparison with another lister.

## Risks and open questions for a runnable capsule

1. **The HEAD on non-empty range starts** is the one real obstacle. On the
   study's replay server a run can still split, because the donor queues the
   upper range before anyone sends its HEAD; the recipient's refused HEAD then
   prevents the run from completing. On live S3, AWS documents that the
   credential needs `s3:GetObject` for HEAD, as well as `s3:ListBucket`. The
   options are an owner decision, set out in the
   [onboarding checklist](onboarding.md).
2. **A false 404** from an endpoint would drop a key silently.
3. **No anonymous mode.** Cases sign, so the capsule declares no unsigned
   path, as s3p, s3kor and ps3 do.
4. **The storage class is lossy.** It cannot carry the contract's fifth field;
   see the checklist for the proposed four-field declaration.
5. **`os.cpu_count()` in a container** reports the host's processors, so an
   unset `-P` can start more interpreters than the container's quota. The
   capsule should pass `-P`.
6. **`-w 0` succeeds with zero rows.** The capsule should require positive
   integers for `-P` and `-w`.
7. **The Python floor.** The lockfile needs Python 3.12 or later. The study's
   toolbox base ships 3.11.
8. **The closing duplicate check** runs inside the timed command, with memory
   managed by DuckDB; its peak is unverified.
9. **Synthesized split keys** can be supplementary-plane code points and, near
   the key-length limit, can exceed it. They reach the endpoint as `StartAfter`
   values and HEAD keys, so they belong in endpoint qualification.
10. **No omission check.** A short chain from an S3-compatible service would go
    unnoticed by the tool; the study's verifier is where it would show.
