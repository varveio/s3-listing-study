# Running disky in the study

What was built, how the harness invokes it, what the normaliser accepts, what
the local observations showed and how to reproduce them. Claim references
follow [`mechanism.md`](mechanism.md)'s notation. Canonical identity:
[`../data/tool.json`](../data/tool.json); build registration:
[`../build/image.json`](../build/image.json).

## The artifact and the build

disky has no release, so the subject is GitHub's source archive of commit
`1e0b516a57c1eeac994ab158c1634f990333170f` on branch `cloud`, pinned by its
SHA-256 (`b55e5f57…`), recorded as a `source-archive` artifact (claim
`no-release-commit-pin`). The commit pin is an exception to the
released-version rule the current release follows, and every result of this
subject carries it. `tool_version` is the commit.

The `disky_install` stage of
[`benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile), described
by [`../build/Dockerfile`](../build/Dockerfile):

1. fetches uv 0.12.3, python-build-standalone CPython 3.12.13 and the source
   archive, each with `ADD --checksum=sha256:`;
2. checks the archive's `uv.lock` against its digest;
3. installs upstream's lock with `uv sync --frozen --no-dev --extra s3
   --no-install-workspace --no-build` into `/opt/disky-venv`: every
   distribution is the lock's, none is built from source, and neither the
   `dev` group nor the `dt-cloud` workspace member is installed;
4. builds the project's wheel with hatchling pinned by hash in
   [`../build/build-constraints.txt`](../build/build-constraints.txt)
   (`--require-hashes`), the one input the lock does not cover, and installs
   it with `--no-deps`;
5. runs `uv pip check` and `disk-tree bulk-list --help`.

The lock needs Python 3.12 and the toolbox base has Debian's 3.11, hence the
separate interpreter (claim `lock-requires-python-312`). The toolbox copies
`/opt/disky-python` and `/opt/disky-venv` whole; the console script's shebang
names `/opt/disky-venv/bin/python`, a symlink into `/opt/disky-python`, so no
launcher is needed and nothing is fetched at run time. One local build:
39 distributions, consistent (claim `locked-closure-builds-offline-after-fetch`,
[`../receipts/observations-1e0b516/build/observation.md`](../receipts/observations-1e0b516/build/observation.md)).
The licence is declared in `pyproject.toml` and there is no LICENSE file
(claim `licence-declared-without-file`); that does not affect benchmarking.

`subject_workdir` is `/tmp`, which is writable: the closing DuckDB check runs
in the subject's working directory, and an unwritable one would fail the run if
DuckDB had to spill there. The subject writes nothing else outside its sink.

## The two modes

| Mode | argv after `/opt/disky-venv/bin/disk-tree` | `concurrency` | Purpose ceiling |
| --- | --- | --- | --- |
| `adaptive` | `bulk-list -a s3://BUCKET -o SINK/listing -x error -P C -w T -r REGION [--prefix=PREFIX] [-E ENDPOINT]` | `Stated`: `-P` | measurement |
| `serial` | `bulk-list -a s3://BUCKET -o SINK/listing -x error -P 1 -w 1 -r REGION [--prefix=PREFIX] [-E ENDPOINT]` | `Fixed(1)` | diagnostic |

Both write a `parquet` product on the `dataset` channel, the directory
`SINK/listing`, and declare four fields: key, size, etag, mtime.

`adaptive` is the subject: disky's adaptive range splitting. `serial` is the
same command at one process and one thread, the configuration guaranteed to
disable donation: the one thread is never idle, so it never splits, and a cold
whole-bucket run sends no `HeadObject`. It is the one configuration the adapter
permits on the replay endpoint, and then only without a prefix (next section);
it is a functional check of the build and the normaliser on that instrument,
capped at `diagnostic`, in no plan, and not a way of screening or ranking
disky. The adapter compiles `-P 1 -w 1` only under `serial`, and refuses
`serial` with any other width.

- **Width.** `concurrency` is `-P`, the knob upstream says to scale with
  cores. Its default is `os.cpu_count()`, the host's processors, which is not
  a number a capsule can declare, so a plan must state it (claim
  `widths-default`). `threads` is `-w`, default 3, rendered explicitly when a
  plan leaves it out. The request fan-out is `-P` × `-w`. `serial` refuses
  `threads`. Both refuse a width below 1: `-P 0` would silently become the
  host count and `-w 0` reports an empty listing as complete (claim
  `zero-threads-false-success`). Setting `threads`, or a `concurrency` other
  than a documented default, is tuning under the comparable-setup-effort rule
  ([`docs/methodology.md`](../../../docs/methodology.md)) and is disclosed
  with the result. No other knob is set; `DT_S3_MAX_ATTEMPTS` keeps its
  default (claim `retries-per-thread-client`).
- **Signing.** disky cannot list unsigned (claim `no-anonymous-mode`), so
  `SUPPORTS_UNSIGNED = False` and every case signs with the plan's
  `auth_role`.
- **Output directory.** `-x error` into the fresh sink; `reuse` can exit 0
  without listing (claim `exists-policy`).
- **Prefix.** Passed as one argument, `--prefix=PREFIX`, so a prefix spelled
  like an option (`-a/`, `--help/`) cannot be read as one; locally, both of
  those prefixes reached disky as given and listed exactly their keys, and the
  normaliser and `count_rows` agreed on them. Accepted only in the one spelling disky
  lists as given: no leading `/`, exactly one trailing `/` (claim
  `prefix-made-a-folder`).
- **Endpoint.** With a custom endpoint the capsule adds `-E ENDPOINT` and
  `DT_S3_ADDRESSING_STYLE=path`; without one, argv and environment are
  unchanged. It **refuses** `adaptive` on a custom endpoint, and `serial` with
  a prefix: `adaptive` can send `HeadObject` and a prefixed `serial` run sends
  one on its seed, and the study's replay server answers it 405 (next section). The harness sets an endpoint only for replay, so
  `adaptive` runs on live S3 only.

## The replay instrument and the HEAD

The replay server serves `ListObjectsV2` only and answers `HeadObject` with
405. disky sends a `HeadObject` on the start key of any range that does not
start empty: every range it splits off, and a prefixed run's seed. So a run
cannot finish on this instrument once such a range is taken, which for the
adaptive mode means as soon as it splits. A cold whole-bucket run that
never splits sends none; a cold prefixed run sends one on its seed even if it
never splits, as the LocalStack `adaptive-prefix-option` run did. This is
a limit of the study's instrument, not a defect of the tool: S3 serves
`HeadObject`, and disky uses it as S3 documents it.

Observed against the pinned Go replay server
([`../receipts/observations-1e0b516/replay/observation.md`](../receipts/observations-1e0b516/replay/observation.md)):

- `serial` over the whole bucket listed correctly there: only
  `ListObjectsV2`, every request a `worker_page`, no error, every key. With
  the prefix `folder/` it sent its seed `HeadObject`, was answered 405 and
  exited 1 (claim `serial-mode-sends-no-head`).
- `adaptive` splits, the recipients' HEADs are answered 405, and the run exits
  1 without a marker (claims `head-refusal-fails-the-run`,
  `replay-server-answers-head-405`). Each donated range was queued before
  its own HEAD was sent. Making the server answer 404 instead
  would let runs finish while losing every object whose key is a split key
  (claim `false-404-omits-split-key-object`).
- What the server would need to answer for `adaptive` to run unmodified:
  `HEAD /<bucket>/<key>` with 200 and `Content-Length`, `ETag` and
  `Last-Modified` from the fixture for a fixture key, 404 otherwise. A proxy
  answering exactly that made the run exit 0 with every key.

The study's decision: `adaptive` runs on live S3 only, under the
methodology's rule for subjects the instrument cannot serve
([`docs/methodology.md`](../../../docs/methodology.md), "Live-only subjects —
2026-12-16"). The server is unchanged and disky is not patched.

**Access on live S3.** The two permissions do different jobs
[DOC HeadObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html).
`s3:ListBucket` covers the listing, and it also decides what a `HeadObject` on
an absent key returns: 404 with it, 403 without it. A 404 is what disky reads
as "absent"; a 403 fails the run. `s3:GetObject` covers a `HeadObject` on an
object that exists, which disky sends whenever a split key or prefix seed
names an object. The study's signing credential is described as list-only
([`tools/README.md`](../../README.md)), and when a principal from another
account signs, AWS evaluates its own identity policy as well as the bucket's,
so a public bucket policy alone may not grant it `s3:GetObject`. The
methodology therefore requires an effective-access check before the first live
dispatch: a harness job that receives the signing credential through its secret
reference, like every signed case, and shows a signed listing, a 200 on an
existing object, a 404 on an absent key, and the same listing to the unsigned
reference. Nobody fetches, reads or hand-uses the credential. The job is
`benchmark.live_access_check`
([running it](../../../benchmark/docs/running.md#the-effective-access-check));
the live cells are not dispatched until a record of it that passed, for the
live plan as it stands, is committed under `receipts/`.

## What the normaliser accepts and refuses

[`../adapter/normalize.py`](../adapter/normalize.py) reads the listing
directory, not a stream; the worker's `count_rows` and the verifier's
normalisation run the same pipeline over it.

**Its boundary.** It accepts a listing when disky marked it finished and every
check it can make passes; it refuses what those checks catch and what the
contract cannot carry. **It cannot detect a missing key.** Every check it makes
binds the shards to disky's own marker, and the marker is disky's account of
its run, not an independent observation of the bucket (claim
`no-omission-check`): a run that lost keys to a false 404 normalised cleanly,
with a count that matched its marker
([replay observation](../receipts/observations-1e0b516/replay/observation.md)).
Completeness is a question for a reference listing or the verifier, never for
this normaliser. It is right for everything the pinned tool writes and every
way the harness invokes it, with counting and normalising agreeing; it is no
defence against a product crafted to be consistent.

It refuses:

- a directory without `_SUCCESS.json`. disky writes the marker only after
  every process has reported and the duplicate check has passed, so no failed
  run has one; what a failed run leaves is the shards its processes had
  written: a process whose thread failed still writes its buffered rows as a
  shard before raising
  [SRC src/disk_tree/find/bulk_adaptive.py:385-394 @ 1e0b516](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L385-L394),
  and the parent then terminates the other processes
  [SRC src/disk_tree/find/bulk_adaptive.py:466-476 @ 1e0b516](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L466-L476),
  which may then leave a shard partly written (inferred, not observed). The
  replay `adaptive` run left a 6,016-row shard and no marker, and normalising
  it was refused (its record in the replay `summary.json`); the adapter tests
  refuse a listing of that shape by counting and by normalising;
- any entry other than `_SUCCESS.json` and `shard-NN-NNNN.parquet` files, and
  any entry that is not a regular file;
- a marker with members other than disky's seven, a mode other than
  `adaptive`, a prefix other than the one asked for, or ranges that do not
  tile the requested scope in order or whose rows do not sum to `objects`;
- a shard whose columns or types are not disky's, a row whose bucket differs
  from the marker's or that carries a generation, a key outside the prefix, a
  key listed twice, and a row count that differs from `objects`;
- an ETag that is not one quoted value, and anything the contract refuses
  (a key holding TAB, LF or CR).

It emits rows in key-byte order, so one listing always normalises to the same
bytes whichever process wrote which shard. `size_bytes` is the size, the
`version` ETag loses its quotes, `created` is truncated to the second, and the
storage class is `-`: disky's code cannot be mapped back to a class name
(claims `etag-quoted-in-version`, `storage-class-lossy`). DuckDB interprets the
paths it reads (globs, `column=value` directories), so each shard is copied
into a private temporary directory under a fixed name and read from there
with Hive partitioning and the other discovery options off.

The worker keeps `_SUCCESS.json` on every attempt, retained products or not
(`RUN_REPORT_NAMES` in `benchmark/src/benchmark/measure.py`): its range list is
the only record of how far a run split.

## The local observations

All under [`../receipts/observations-1e0b516/`](../receipts/observations-1e0b516/),
on one host, with the image the build observation records. They are
observations, not receipts, and make no timing claim.

- [`localstack/`](../receipts/observations-1e0b516/localstack/observation.md):
  both modes over a 6,031-object LocalStack bucket of awkward keys, whole and
  with the prefixes `folder/`, `data/`, `-a/` and `--help/`. Every run exited 0 and normalised
  to exactly the expected keys; HEADs found the objects at split keys and the
  folder marker. A run at `-w 0` exited 0 with an empty listing.
- [`replay/`](../receipts/observations-1e0b516/replay/observation.md): the
  same objects as a SeekParquet fixture on the replay server, as above.

## Registration and the live cells

The roster names `adaptive` as disky's default mode. The plans that predate
disky's registration are unchanged, byte for byte, and do not mention it; the
roster check accepts a plan that predates a tool's registration only when
`benchmark/plans/late-registrations.yaml` records that plan's digest for the
tool, a record kept outside any plan file. The case ids of their
cells are unchanged when evaluated at the same harness revision (the platform
slice hashes the revision, so any commit moves every id).

disky has no replay screen cell. The policy is the methodology's live-only
rule: the replay server does not serve `HeadObject`, so the adaptive mode runs
on live S3 only, and `serial` is not screened.

The campaign's live stage,
[`fourcast-live/`](../../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml),
runs `adaptive` on the live FourCast bucket, `noaa-nws-fourcastnetgfs-pds`,
signed, on an 8-vCPU Spot box with an 8 GiB container ceiling: once at `-P 8`,
which is what `os.cpu_count()`, disky's documented default, returns on a host
reporting eight processors, and once at `-P 2`, both at `-w 3`. The stated 8
is recorded in the argv; the run's own `os.cpu_count()` is not. Each cell is a
diagnostic, serialized with every other live subject. One aws-cli
`s3api-v2-text` reference bracket surrounds both arms and the stage's other
subjects: reference, s7cmd, s3p, `-P 8`, `-P 2`, reference. The plan cannot
enforce that order: the operator submits
one case at a time with `--case`, waits for each to settle before the next,
and submits the final reference with `--repeat`; the plan's header gives the
commands. The correctness rule is the methodology's: both references and each
disky row must be settled, bound and successful with an accepted count, and a
missing, failed or disagreeing reference leaves the disky rows unresolved. The
rows are never compared by wall with replay rows.

## Not run

AWS S3, signed or otherwise; GCP Batch; the full toolbox under the worker;
latency injection; any fixture larger than 6,031 objects; memory limits;
`--warm-from`; the planned mode; keys over 1,024 bytes. Nothing here says how
fast disky lists (claim `throughput-unverified`) or how its memory grows
(claim `memory-scaling-unverified`).

## Reproduce

From the repository root, with Docker:

```sh
docker build --platform=linux/amd64 --target disky_install \
  -f benchmark/build/Dockerfile -t s3study-disky-install:local .
docker run -d --rm --name disky-obs-localstack -p 127.0.0.1:4577:4566 \
  -e SERVICES=s3 localstack/localstack:4.8.1
R=tools/disky/receipts/observations-1e0b516
uv run --with boto3==1.40.76 python $R/localstack/populate.py \
  http://127.0.0.1:4577 disky-fixture KEYS.jsonl
uv run python $R/observe.py localstack s3study-disky-install:local \
  http://127.0.0.1:4577 disky-obs-localstack disky-fixture KEYS.jsonl OUT-LS
```

The replay half, capturing and sorting the fixture first:

```sh
mkdir -p FX && chmod 777 FX
uv run --with boto3==1.40.76 python $R/replay/fixture.py capture \
  http://127.0.0.1:4577 disky-fixture FX/capture.parquet
docker run --rm --user 10001:10001 -v "$PWD/FX:/w" \
  ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d \
  sort-fixture --capture /w/capture.parquet --output /w/fixture
uv run python $R/replay/fixture.py objects FX/fixture FX/objects.jsonl
docker run --rm -d --name disky-obs-replay --network host \
  -v "$PWD/FX/fixture:/fixture:ro" \
  ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d \
  serve --fixture /fixture --bucket disky-fixture --host 127.0.0.1 \
  --port 19290 --metrics-port 19291 --serving-mode sorted
uv run python $R/observe.py replay s3study-disky-install:local 19290 19291 \
  disky-fixture KEYS.jsonl FX/objects.jsonl OUT-REPLAY
```

The raw outputs of the committed observations are not in the repository;
their digests are in each set's `summary.json`. The adapter contract
is checked by `uv run pytest -q benchmark/tests/test_command_adapters.py
benchmark/tests/test_adapters.py`, which builds its listings in disky's shard
schema.
