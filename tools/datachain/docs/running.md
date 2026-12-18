# DataChain — running

How this study builds DataChain 0.63.4, what the harness runs, what the
normaliser accepts, and what has been observed. Claim IDs in backticks
resolve in [`../data/claims.json`](../data/claims.json), as on
[`mechanism.md`](mechanism.md). The canonical tested identity is
[`../data/tool.json`](../data/tool.json).

Nothing on this page is a run record or a measurement. The observations it
cites are preserved under
[`../receipts/observations-0.63.4/`](../receipts/observations-0.63.4/); no
DataChain attempt has run against AWS S3, and its release rows, on GCP Batch,
are on the [tool page](../README.md#in-the-current-release).

## The artifact and how it was built

| | |
| --- | --- |
| Subject | DataChain 0.63.4, tag commit `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257` |
| Artifact | the PyPI wheel `datachain-0.63.4-py3-none-any.whl`, sha256 `301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995`, whose `datachain/` package is byte-identical to the tag's `src/datachain/` (claim `wheel-matches-tag`) |
| Dependencies | [`../build/requirements.txt`](../build/requirements.txt): 144 packages, each pinned by hash, resolved by `uv pip compile` for CPython 3.11 on x86-64 Linux from packages published before 2026-12-16 (the file's header records the command). Upstream ships no lockfile, so this lock is the study's |
| Interpreter | the shared base's Debian `python3` 3.11.2, in a venv at `/opt/datachain-venv` |
| Executable | `/opt/datachain/bin/datachain-list`, the study's launcher [`../build/datachain-list.py`](../build/datachain-list.py), run by the venv's interpreter with `-I` |
| Recipe | [`../build/Dockerfile`](../build/Dockerfile); the toolbox runs the same steps in stage `datachain_install` of [`benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile) and copies `/opt/datachain-venv` and `/opt/datachain` into the final image |

The stage fetches the wheel with `ADD --checksum`, installs the lock with
`pip install --require-hashes --no-deps`, the wheel with `--no-deps`, then runs
`pip check` and asserts the imported version; nothing is resolved at build time
or fetched at run time. Built locally on 2026-12-16
([`build/observation.md`](../receipts/observations-0.63.4/build/observation.md)):
every step exited 0, the venv holds exactly the locked versions plus the venv's
own `pip` and `setuptools`, and the stage adds 958,137,956 bytes
(`/opt/datachain-venv`) to the toolbox. The closure brings pandas, pyarrow,
NumPy, litellm and huggingface_hub, which a listing does not use.

## Why a launcher

DataChain's CLI has no command that streams a listing with sizes, ETags and
times, and its listing commands select version-aware listings (claim
`cli-no-streaming-listing`). The launcher makes exactly one library call per
mode and adds nothing to the listing; its docstring states its contract. It
refuses to start, with exit 2 and before importing DataChain, unless
`DATACHAIN_DIR` names an absent or empty directory and `DATACHAIN_NO_ANALYTICS`
is set. A DataChain exception propagates, so the interpreter exits 1 and the
harness records a subject failure.

**When it fails.** Every exception reaches the interpreter, which prints it and
exits 1; a refusal before DataChain starts exits 2; a signal ends the process
with the signal's status. None exits 0. What a failed run leaves, from the
pinned source and only as far as it shows:

- `list-storage-tsv`. Pages reach the caller whole, through one queue; when
  the listing task fails it queues an end marker, the reader yields every page
  queued before it, and the failure is then raised to the caller
  `[SRC src/datachain/client/fsspec.py:395-424 @ 8b7e923]`
  `[SRC src/datachain/client/ranges.py:303-327 @ 8b7e923]`. The launcher writes
  rows as they arrive and Python flushes its buffered stdout at exit, so a
  failed stream can hold every row of the pages delivered before the failure,
  in delivery order, which is not key order once ranges split. A failure while
  writing (a closed reader, a full disk) can end the stream inside a page.
- `read-storage-snapshot`. What the catalog holds after a failure, and whether
  a half-written snapshot can be marked complete, was not derived (the
  report's "Not derived here" list). The normaliser accepts only a snapshot
  whose version is complete and whose row count matches it.

The harness does not normalise the product of a subject that exited non-zero.

`datachain index s3://BUCKET/ --anon` is the CLI's nearest equivalent of the
`read-storage-snapshot` mode: it writes the same kind of catalog snapshot
through the same writer, but always with `versions=True`, so on S3 it first
asks for the bucket's versioning state (claims `cli-index-versions-true`,
`default-versions-probe`). It is not the invocation this study runs, and it
prints no rows.

## The two modes

Both modes list the same way: `versions=False`, `anon` explicit, a
`client_config` holding `region_name` and, for a replay endpoint, that endpoint
with path-style addressing; no retry setting. They differ in what DataChain
produces.

| Mode | Library call | Product (`product`, channel) | Fields |
| --- | --- | --- | --- |
| `list-storage-tsv` (default in `benchmark/plans/tools.yaml`) | `dc.list_storage(uri, versions=False, anon=…, client_config=…)`, iterated | the launcher's stream on stdout, landed as `listing.tsv` (`text`, `stdout`, gzipped on upload by the worker) | key, size, etag, mtime |
| `read-storage-snapshot` | `dc.read_storage(uri, update=True, versions=False, anon=…, client_config=…).exec()` | DataChain's catalog directory, `datachain/` in the sink, holding the SQLite snapshot (`sqlite`, `dataset`) | key, size, etag, mtime |

Neither mode emits storage class: DataChain does not keep it (claim
`storage-class-not-kept`). The two products are different things and are never
pooled or ranked against each other.

**What each mode's time covers.** The harness times the subject process from
start to exit. For both modes that includes the interpreter's start and
`import datachain`. For `list-storage-tsv` it includes formatting and writing
every row to stdout, which is the product, as for every tool that prints its
listing. For `read-storage-snapshot` it includes the listing and DataChain
writing and publishing its snapshot into its SQLite catalog, which is
DataChain's own persisted product and the operation upstream's comparison table
times (claim `upstream-runs-both-paths`). `.exec()` is the public call that
makes the chain resolve its listing; the launcher reads no rows from the
snapshot and writes none. Reading the snapshot's rows back
into the study's five-field form is done by `normalize.py` after the subject
has exited, outside its time, as the verifier reads Swath's Parquet dataset.
Locally the products for 1,000,000 keys were 88,893,072 bytes of stream and
137,084,928 bytes of catalog, as the sink held them
([`replay/observation.md`](../receipts/observations-0.63.4/replay/observation.md)).
The worker's `result.json` records the product's size after its own
handling: the stream is gzipped before it is sized, the catalog directory is
summed as written.

### argv and environment

```text
/opt/datachain/bin/datachain-list MODE s3://BUCKET/PREFIX --region REGION \
  (--anonymous | --signed) [--endpoint-url URL]
```

`--anonymous` passes `anon=True`; `--signed` passes `anon=False` and leaves
credentials to the AWS chain. The capsule's environment (`build_env`) is:

| Variable | Value | Why |
| --- | --- | --- |
| `DATACHAIN_DIR` | `<sink>/datachain` | a fresh catalog per attempt, inside the sink (claim `datachain-dir`); see below for what the worker keeps of it |
| `DATACHAIN_NO_ANALYTICS` | `1` | telemetry off (claim `telemetry-switch`) |
| `DATACHAIN_RANGE_LISTING` | `1`, or `0` with `range_listing: "off"` | the one documented listing-width switch (below) |

The worker adds its fixed base environment, which includes `AWS_REGION` and so
keeps DataChain from turning on s3fs's region cache (claim
`region-cache-default`), and carries no `AWS_RETRY_MODE`, `AWS_MAX_ATTEMPTS`,
`AWS_DEFAULTS_MODE` or config file, so DataChain's retry defaults apply as
botocore resolves them (claims `retry-defaults`, `retry-precedence`).

**What the worker keeps of the sink.** The sink is the attempt's `native/`
directory. Only when an attempt retains its products is it uploaded: then the
native manifest binds every file in it by digest, or, under the minimal
evidence profile a replay diagnostic gets, the native inventory records their
sizes. Without retention, which is the default, neither the product nor
anything else DataChain left under `DATACHAIN_DIR` leaves the machine; the
worker's row count and the product's size in `result.json` are what is kept
(`benchmark/src/benchmark/measure.py:1705-1731`).

**Prefixes.** An empty prefix lists the bucket root, `s3://BUCKET/`. A
non-empty one is accepted exactly when DataChain would list it literally: it
ends in `/`, does not start with `/`, holds none of `*`, `?` and `[`, and holds
no brace group DataChain expands (one with a comma at its own depth, or a
letter or number range such as `{1..3}`). A lone `]`, `{}`, `{a}` and an
unclosed `{` are literal and accepted. Anything else is refused at compile
time, because DataChain would read it as another scope (claim
`uri-patterns`). An accepted prefix travels inside the URI argument, never as
an argument of its own, and the normaliser reads the harness's `MODE PREFIX`
positionals literally, so a prefix shaped like an option (`-a/`, `--/`, `=/`)
is listed and read as written; locally every request carried it (claim
`option-shaped-prefixes`).

### The knob: `range_listing`

Upstream documents one listing-width setting, `DATACHAIN_RANGE_LISTING`: on
(the default) lists key ranges in parallel, off lists "in one sequential pass"
(claims `range-engine-default`, `range-listing-off-single-chain`). The adapter
exposes it as the config key `range_listing`, `"on"` or `"off"`; absent means
on. It is a switch, not a number, so the adapter declares no `concurrency`
axis. With it on, the engine's limits follow the CPUs the subject can see: up
to 64 range workers when a child-process pool can exist and 16 otherwise, and
`min(8, usable CPUs)` children (claims `max-ranges`, `child-process-maximum`).
That CPU count is the allocation's subject vCPUs, which every plan states and
every case hashes; it is held at the allocation and disclosed with each result,
not tuned. `max_pool_connections`, each client's HTTP connection-pool
capacity, stays at its default of 64; it is not the range-worker ceiling, and a
client configuration could set it higher or lower (claim
`max-pool-connections`). No other DataChain setting is changed.

## What the normaliser accepts and refuses

[`../adapter/normalize.py`](../adapter/normalize.py) uses one decoder for both
`count_rows` (the worker's count) and normalisation (the verifier's view), so
what one refuses the other refuses.

- **`list-storage-tsv`.** One LF-terminated line per row, exactly four TAB
  fields. The key is unescaped (`\\`, `\t`, `\n`, `\r`; any other escape or a
  trailing backslash is refused); size and ETag must be ASCII, and an empty
  ETag is written as the contract's unexposed `-`; the time must parse as ISO
  8601 with a zero UTC offset and is cut to whole seconds, its fields
  zero-padded (year `0001` stays four digits). An unterminated last line is
  refused.
- **`read-storage-snapshot`.** The catalog's `db`, opened read-only and
  immutable (and refused if a non-empty `db-wal` or `db-journal` lies beside
  it, which an immutable reader would not see; the path is percent-encoded
  into the SQLite URI, so `%`, `?` and `#` in it name that directory), must
  hold exactly one dataset, a `lst__current__` listing in `system`/`listing`
  whose decoded name is `s3://BUCKET/PREFIX` for the requested prefix, with
  exactly one version, complete, whose table exists and holds exactly that
  version's object count; every row must name `s3://BUCKET` as its source and
  be current, not deleted and without a version id, with a text path under the
  prefix, an integer size, a text ETag (empty is written `-`) and a stored time
  `YYYY-MM-DD HH:MM:SS[.ffffff]` (naive UTC text, claim `snapshot-layout`), cut
  to whole seconds. Rows come out in their insertion order. The normaliser is
  not given the bucket, so it checks that the catalog names one bucket
  consistently, not which.
- **Both.** A key outside the requested prefix is refused. A key holding
  TAB, LF or CR, which the five-field contract cannot carry, is refused rather
  than emitted (claim `unframeable-key-refused`); so is an empty key or any
  field the contract rejects. Storage class is `-`.

A refusal raises. Counting fails, so the worker records a row-count error and
no count. Normalisation exits 1 and may already have written the rows that
preceded the refused one; the harness rejects that output and records a
normalisation gap, not rows.

**Boundary.** The normaliser is right for everything the pinned launcher and
DataChain 0.63.4 write under the invocation above, with counting and
normalising agreeing; it is not a defence against a hand-crafted stream or
catalog.

## Expected population

Keys ending in `/` and keys starting with `/` produce no row in either mode
(claim `drops-slash-keys`). A plan whose fixture holds such keys must declare
them as a per-mode exclusion from its staged count. The FourCast fixture holds
neither: its conversion audit found no key ending in `/`, and its first key in
byte order, `dataset/ufs/atmos/append_tisr.py`, sorts after any key starting
with `/`. Its staged count for both modes is therefore the full 4,081,170.

## Local observations

[OBS local adapter run] and [OBS local replay run], 2026-12-16, on the stage
image built above; neither is a run record.

**Emulator** ([`adapter-modes/observation.md`](../receipts/observations-0.63.4/adapter-modes/observation.md)).
LocalStack 4.8.1 with 321 objects including the awkward keys this tool's
report flags. Both modes unsigned with `range_listing` on and off, the
range-on stream mode once signed (the only signed run), and both modes on a
30-key prefix: exit 0, 316 normalised rows (30 for the prefix), the five
missing keys being exactly the slash-keys of claim `drops-slash-keys`, four of
them holding bytes; byte-identical normalised output across all whole-bucket
runs. Nine more prefixes, shaped like options or holding brackets and braces
DataChain lists literally, each reached the server in the one request of each
run and were normalised and counted exactly (claim `option-shaped-prefixes`).
`DATACHAIN_DIR` stayed absent after `list-storage-tsv`; after
`read-storage-snapshot` it held the catalog `db` and two empty directories. A
second bucket with a TAB key and a LF key: both subjects exited 0, both products
were refused by the normaliser and the count (claims `emulator-both-modes`,
`unframeable-key-refused`).

**Replay** ([`replay/observation.md`](../receipts/observations-0.63.4/replay/observation.md)).
The pinned Go `swath-replay` 0.6.0 image, started with the argv and
environment the harness renders for the addendum's first cell (the
n4-highcpu-8 cohort: FourCast's deadlines, that cell's server flags,
`GOMAXPROCS=4`, `GOMEMLIMIT=3221225472`), serving generated SeekParquet fixtures
of 25,000 keys in 50 folders, 25,000 keys in one folder and 1,000,000 keys in
one folder. The serial cohort's cells render other server allocation values,
which were not run. Locally the server ran on CPUs 2-3 with a 4 GiB memory
limit, not on the rendered CPU set, and the subject on CPUs 0-1 (two usable
CPUs) with no memory limit, except one run on CPU 0 alone. By the server's own
counts:

- in every adapter run the server's request total equalled the sum of its
  three listing shapes and every answer was 2xx; no 4xx, 5xx or HTTP error was
  counted, so no request the server does not serve was sent (claims
  `replay-requests-by-shape`, `versions-false-listobjectsv2`); the meters are
  totals, show no individual request, and cannot tell a retried or refetched
  page from a first request;
- `range_listing` off: worker pages only, one per 1,000 keys;
- `range_listing` on: one structure probe (the folder cut) per run; key-range
  splitting engaged on every fixture, by the cut on the 50-folder fixture and
  by midpoint splits on the single-folder ones; more worker pages than
  keys / 1,000, consistent with bounded ranges over-reading (claim
  `over-read`); two child
  processes appeared on the single-folder fixtures, and two pivot-probe
  requests, as many as the children, were counted on the 1,000,000-key one
  (claim `child-start-condition`);
- every run's normalised keys equal its fixture's keys;
- with DataChain's default `versions=True` (not an adapter mode), its first
  request, `GetBucketVersioning`, was answered with a 4xx `InvalidArgument` error and the
  listing raised (claim `default-versions-probe`).

DataChain can therefore list against the replay instrument in both modes under
this invocation. How FourCast divides, how many requests it costs and how much
memory it needs are not predicted by these runs.

## The screen addendum

[`benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-datachain/`](../../../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-datachain/noaa-nws-fourcastnetgfs-pds.yaml)
adds DataChain to the first rung of the 2026-12 functional screen, on the
same fixture, server, deadlines, timeout, Spot and single attempt as
`go-screen`. Four cells, each `purpose: diagnostic`, unsigned, staged count
4,081,170:

| Mode | `range_listing` | Box | Selection category |
| --- | --- | --- | --- |
| `list-storage-tsv` | on (default) | n4-highcpu-8: subject 2 vCPU / 8 GiB, replay 4 vCPU / 4 GiB | automatic range splitting |
| `read-storage-snapshot` | on (default) | n4-highcpu-8 | automatic range splitting |
| `list-storage-tsv` | off | n4-highcpu-4: subject 2 vCPU / 2 GiB, replay 1 vCPU / 4 GiB | diagnostic of the knob |
| `read-storage-snapshot` | off | n4-highcpu-4 | diagnostic of the knob |

The range-on cells are automatic range splitting rather than prefix
discovery: the engine lists key ranges with `StartAfter` under one prefix and
uses folder names only as range bounds (claim `folder-cut`). The range-off
cells are a first-rung diagnostic of the knob: they are not projected and are
not carried to later rungs, and only the range-on cells are candidates to
advance. With the switch off the engine lists in one sequential pass (claim
`range-listing-off-single-chain`). No mode is declared accumulating or a
single continuation chain. Neither mode is a five-field product.

**Allocation disclosure.** DataChain's child-process ceiling follows the CPUs
it may use, `min(8, usable CPUs)`, so on both cohorts' 2-vCPU subject it is at
most two; on a larger subject allocation it could be up to eight. Other tools'
widths need not depend on CPU count (Swath's default of 64 workers does not).
Every tool in a cohort gets the same subject allocation; none is sized for
DataChain (claim `child-process-maximum`).

## Not run

Nothing here ran on AWS S3, on GCP Batch, at the FourCast rung, under a memory
limit, with faults or throttling, or with a credential AWS would check. The
interruption behaviour of a `read_storage` snapshot, snapshot reuse and expiry,
and memory at any size are not derived or observed (claims `recovery-none`,
`memory-unverified`, `completeness-at-scale-unverified`).

## Reproduce

From the repository root, with Docker:

```sh
docker build --platform linux/amd64 --target datachain_install \
  -f benchmark/build/Dockerfile -t s3study-datachain-0.63.4-install:local .
```

then the commands in each observation's "What ran" section. The adapter and
normaliser tests are in `benchmark/tests/test_command_adapters.py` and
`benchmark/tests/test_adapters.py`; the plan's cells are checked in
`benchmark/tests/test_campaign.py`.
