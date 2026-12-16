# Observation — both adapter modes against the Go replay server

[OBS local replay run] A preserved observation, not a run receipt and not a
benchmark. It shows which requests DataChain 0.63.4 sends, through this
entry's adapter, to the instrument its screen cells will meet: the pinned Go
`swath-replay` 0.6.0 image, started with the argv the harness renders for the
first of those cells. The fixtures are small generated ones, not FourCast. Wall times in
`summary.json` are container times on a shared 4-CPU host and are not
measurements.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-datachain-0.63.4-install:local`, image ID `sha256:ad88a3744a1c35fefee0ad040b19750127d4e57e39c7f8acde8389bc4cc0d892` ([`../build/observation.md`](../build/observation.md)) |
| Server image | `ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d`, the allow-listed digest in `benchmark/src/benchmark/replay.py` |
| Server argv and environment | as `gcp_batch.render_batch_job` renders them for the first cell of `benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-datachain/` (with the test suite's placeholder image set): `serve --fixture /fixtures/source --bucket noaa-nws-fourcastnetgfs-pds --host 127.0.0.1 --port 19090 --metrics-port 19192 --serving-mode sorted --parquet-connections 64 --max-concurrent-requests 4096 --prefetch-window-rows 12500 --prefetch-max-windows 192 --list-index=true --inject-latency worker_page=85ms,pivot_probe=35ms,structure_probe=37ms --latency-scale 1.0`, `GOMAXPROCS=4`, `GOMEMLIMIT=3221225472` (`summary.json`) |
| Server container, local | `--network host --cpuset-cpus 2-3 --memory 4g`, the fixture mounted read-only at `/fixtures/source`. The rendered options (`summary.json` `server_rendered_options`) pin the 8-vCPU box's CPUs `0-1,4-5`, which this 4-CPU host does not have, and set `--memory-swap=4g`, which the local run did not; the argv and environment are the rendered ones. The serial cohort's cells render different server allocation values (one vCPU), which were not run |
| Subject container | `--network host --cpuset-cpus 0-1` (DataChain sees 2 usable CPUs, as the screen's 2-vCPU subject would) and no memory limit, `--user 10001:10001`, the worker's subject environment and the capsule's; the exception is `folders/list-storage-tsv-one-cpu`, run with `--cpuset-cpus 0` |
| Fixtures | SeekParquet datasets made by `swath-replay sort-fixture` (same image) from the captures [`make_fixtures.py`](make_fixtures.py) writes: `folders` (25,000 keys, 500 in each of 50 top-level folders), `flat` (25,000 keys under one folder), `flat-large` (1,000,000 keys under one folder). Manifest digests and parts are in `summary.json` |

## What ran

```sh
uv run python tools/datachain/receipts/observations-0.63.4/replay/make_fixtures.py CAPTURES
# for each NAME in folders flat flat-large: the capture alone in its own directory, then
docker run --rm -v WORK:/w ghcr.io/varveio/swath-replay@sha256:47009ce3… \
  sort-fixture --capture /w/capin-NAME/NAME.parquet --output /w/fixture-NAME
uv run python tools/datachain/receipts/observations-0.63.4/replay/observe_replay.py \
  s3study-datachain-0.63.4-install:local WORK OUT
```

[`observe_replay.py`](observe_replay.py) starts the server once per fixture,
and for each run scrapes the server's `/metrics` before and after
(`replay_runtime.scrape_metrics`, the worker's call), samples `docker top` every
0.2 s for the subject's Python processes, then normalises and counts the
product with the harness's own calls. [`summary.json`](summary.json) is the
record: per run the argv, image ID, capsule environment, exit code, row counts,
server count deltas, process samples, and the byte size and SHA-256 of the
product, the normalised output, stderr and (for the snapshot runs, the empty
file the count was handed) stdout; per fixture the server's start-up lines
(`server_start_lines`). Raw outputs are not committed; they are identified by
the digests in the record.

## Requests, by the server's own counts

Every count below is the difference between the server's meters after and
before the run. `http.errors` was 0 and every request was answered 2xx in every
adapter run; every run's normalised keys equal its fixture's keys and its
`count_rows` is the fixture's key count.

| Fixture | Run | `range_listing` | Worker pages | Structure probes | Pivot probes | Objects returned | Python processes seen |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| folders | `list-storage-tsv` | on | 50 | 1 | 0 | 49,500 | 1 |
| folders | `read-storage-snapshot` | on | 50 | 1 | 0 | 49,500 | 1 |
| folders | `list-storage-tsv`, 1 CPU | on | 35 | 1 | 0 | 33,500 | 1 |
| folders | `list-storage-tsv` | off | 25 | 0 | 0 | 25,000 | 1 |
| folders | `read-storage-snapshot` | off | 25 | 0 | 0 | 25,000 | 1 |
| flat | `list-storage-tsv` | on | 44 | 1 | 0 | 40,000 | 3 |
| flat | `read-storage-snapshot` | on | 40 | 1 | 0 | 36,000 | 3 |
| flat | `list-storage-tsv` | off | 25 | 0 | 0 | 25,000 | 1 |
| flat-large | `list-storage-tsv` | on | 1,599 | 1 | 2 | 1,595,002 | 3 |
| flat-large | `read-storage-snapshot` | on | 1,526 | 1 | 2 | 1,522,002 | 3 |
| flat-large | `list-storage-tsv` | off | 1,000 | 0 | 0 | 1,000,000 | 1 |

("Objects returned" adds the server's page and seek object counters; that the
two seek objects answered the two pivot probes is inferred from the shapes, not
recorded.)

- **Only answered listing requests.** In every adapter run the server's
  total request count equals the sum of its three listing shapes
  (`worker_page`, `pivot_probe`, `structure_probe`), and every answer was 2xx;
  no 4xx or 5xx answer and no HTTP error was counted. A request the server
  does not serve is answered 4xx, as the versioning probe below was, so none
  was sent under the adapter's invocation (`versions=False`, explicit `anon`,
  the endpoint with path-style addressing). The meters are totals: they do not
  show individual requests, and cannot tell a retried request, or a page the
  parent refetched after a child failed to return it, from a first request.
  Retries were not individually observed.
- **`range_listing` off is one chain.** Worker pages only, one per 1,000 keys
  (25 and 1,000), no structure or pivot request, one Python process.
- **`range_listing` on: the folder cut.** Exactly one structure probe per run,
  the one `Delimiter=/` request after the first page. On `folders` the first
  page ends inside `f01/`, so the folders past it are `f02/` to `f49/`; by the
  engine's rule (with a pool, up to 64 ranges) each starts a range. The 50
  worker pages the server counted equal two for the initial range (its first
  page and the one after the cut) and one for each of the 48 seeded ranges;
  the meters do not show which request belonged to which range, so that
  breakdown is inferred. No child process was seen in the samples; one that
  lived less than 0.2 s could go unseen. By the source, a child starts only
  when a page reaches the split step after 10,000 rows, and a seeded range
  that ends in its first page never reaches it (inferred). With one usable CPU
  there is no pool and 16 range workers, so the cut seeds at most 16 ranges
  beside the initial one: the rule keeps every third of the 48 folders (16
  seeded ranges plus the initial range), and that run drew 35 pages.
- **`range_listing` on: midpoint splitting.** On `flat` and `flat-large` the cut
  found no folder past the first page, and the runs split by midpoint keys:
  more worker pages than keys / 1,000, and two child Python processes appeared.
  On `flat-large` the server counted two pivot-probe requests, as many as
  the child processes seen; the source has each child send one `MaxKeys=1`
  warm-up before taking pages, but the meters cannot say which requests those
  were. On `flat` it counted no pivot probe. No run counted more pivot probes
  than child processes, so any boundary probe the engine sent is not separately
  visible here; on the runs without children none was counted.
  The two `flat` range-on runs list the same keys and drew 44 and 40 pages, and the two `flat-large` ones 1,599 and 1,526:
  where and how often ranges split depends on the order in which pages arrive
  (inferred from the engine's split step), so these counts are not fixed
  properties of a fixture.
- **Over-read.** On these generated fixtures every range-on run drew more
  objects than it emitted rows
  (on `folders` with two usable CPUs 49,500 for 25,000, and with one 33,500;
  1,595,002 and 1,522,002 for 1,000,000 on `flat-large`):
  a bounded range's last page can run past its upper key, and those keys
  belong to the next range. Range-off runs drew exactly one object per row.
  Other key layouts were not tried.
- **Splitting engaged locally.** Key-range splitting, by the folder cut and by
  midpoint splits, engaged on every 25,000-key fixture; child processes were
  seen on single-folder fixtures of 25,000 and 1,000,000 keys, and pivot-probe
  requests were counted only on the latter. How FourCast, 4,081,170 keys in 670 top-level prefixes of very
  different sizes, divides is not predicted here; its first screen run is the
  first record of that.
- **Products,** as the sink held them. `list-storage-tsv`'s stream:
  2,166,024 bytes on `folders`, 2,191,024 on `flat` (25,000 rows each) and
  88,893,072 on `flat-large`. `read-storage-snapshot`'s catalog, one SQLite
  `db`: 3,801,088 bytes on `folders`, 3,850,240 on `flat` and 137,084,928 on
  `flat-large`. The snapshot's normalised view is written by the normaliser
  afterwards, outside the subject.

## A request the server does not serve

`default-versions-probe`: the same image calls
`dc.list_storage("s3://noaa-nws-fourcastnetgfs-pds/", anon=True,
client_config=...)` with DataChain's default `versions=True` (not an adapter
mode; the program is in `summary.json`). DataChain sent one request, which the
server counted as one 4xx answer and nothing else; the call raised
`botocore.exceptions.ClientError: An error occurred (InvalidArgument) when
calling the GetBucketVersioning operation: only ListObjectsV2 is supported`,
and the interpreter exited 1 (`summary.json`, the run's `stderr_tail` and
`server_count_deltas`).
DataChain falls back only on `AccessDenied` or `NotImplemented`, so any other
answer to its versioning probe ends the listing. This is why both modes pass
`versions=False`.

## Limits

Small synthetic fixtures with uniform keys; one run per cell; a shared 4-CPU
host with the server and subject on separate CPUs, the server under a 4 GiB
memory limit and the subject under none, and peak memory not measured; no
faults, throttling or latency beyond the fixed deadlines. Nothing here says how
long FourCast takes, how much memory it needs, or how its keys divide.
