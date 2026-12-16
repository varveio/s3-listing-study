# Observation — both adapter modes, end to end, against a local S3 emulator

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It shows that each mode's argv and environment, compiled by
`adapter/command.py` through the harness's own loader, run the launcher and
DataChain 0.63.4 to exit 0, and that `adapter/normalize.py` turns what they
wrote into contract rows. No cloud resource, no AWS S3, no timing claim: the
endpoint is an emulator on the same host and the bucket holds 321 objects.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-datachain-0.63.4-install:local`, image ID `sha256:ad88a3744a1c35fefee0ad040b19750127d4e57e39c7f8acde8389bc4cc0d892` — see [`../build/observation.md`](../build/observation.md) |
| Endpoint | LocalStack 4.8.1, image `localstack/localstack:4.8.1` (image ID `sha256:8c9756bddc44625cd6e890f5e4bcc29b045eebe108b268482b848f4f832ec153`), S3 service only, `http://127.0.0.1:4566`, started fresh with `docker run -d --rm --name dc-obs-localstack -p 127.0.0.1:4566:4566 -e SERVICES=s3 localstack/localstack:4.8.1` |
| Buckets | `datachain-adapter-fixture`, 321 objects, and `datachain-unframeable`, 3 objects, both populated by [`populate.py`](populate.py) (boto3 1.40.76); the first's sorted keys and sizes are `summary.json` `populated` |
| Subject container | `docker run --rm --network host --cpuset-cpus 0-1 --user 10001:10001 --workdir /opt/datachain`, the sink mounted at `/sink`; no memory limit (`memory.max` = `max`); DataChain's `usable_cpu_count()` resolved 2 |
| Subject environment | exactly what the worker builds (`benchmark.measure.subject_env`): `PATH`, `HOME`, `LANG`, `LC_ALL`, `AWS_EC2_METADATA_DISABLED`, `AWS_REGION`, `AWS_DEFAULT_REGION`, the capsule's `DATACHAIN_DIR=/sink/datachain`, `DATACHAIN_NO_ANALYTICS=1` and `DATACHAIN_RANGE_LISTING`; the signed run adds LocalStack's test credential (`test`/`test`) as the two AWS key variables |
| Harness side | this repository's `benchmark` package, Python 3.13 under `uv` |

`datachain-adapter-fixture` holds 300 plain keys under `data/` and 21 others:
a space; leading and trailing blanks; `#`; `?` and `=`; `%`, `+` and `&`;
multi-byte UTF-8 including a 4-byte character; an interior `//`; a leading `/`
and a leading `//`; an empty `marker/`; a 27-byte `nonempty-marker/`; a 7-byte
`nested/dir/` beside `nested/dir/child.txt`; an empty object; backslashes;
quotes; a 0x01 byte; a 0x7f byte; a key that is `-`; an eight-deep path; and a
two-part multipart upload (ETag with a `-2` suffix).
`datachain-unframeable` holds `plain-key`, `tab<TAB>here` and `line<LF>feed`.

## What ran

From the repository root:

```sh
uv run --no-project --with boto3==1.40.76 python \
  tools/datachain/receipts/observations-0.63.4/adapter-modes/populate.py \
  http://127.0.0.1:4566 datachain-adapter-fixture datachain-unframeable KEYS.jsonl
uv run python tools/datachain/receipts/observations-0.63.4/adapter-modes/observe.py \
  s3study-datachain-0.63.4-install:local http://127.0.0.1:4566 \
  datachain-adapter-fixture datachain-unframeable KEYS.jsonl OUT
```

[`summary.json`](summary.json) is the record. `populated` is the KEYS file
that run wrote (its SHA-256 is `populated_keys_sha256`); `subject_command` is
the container command [`observe.py`](observe.py) builds; per run it holds the
argv, image ID, capsule environment, environment keys, exit code, row counts,
populated fields, the sink's directories, stderr's text (`stderr_text`,
at most 234 bytes), and under `outputs` the byte size
and SHA-256 of the product, of `normalized` where normalisation succeeded, of
stderr and, for the snapshot mode, of the empty stdout the worker's count is
handed. Each snapshot run's `catalog` holds the catalog file's size and
SHA-256 and what was read from it: the `namespaces`, `projects`, `datasets`
and `datasets_versions` rows (without the version's 20-row `preview`), the
listing table's name, DDL and row count, and once, for the first run, the DDL
of every other table and index. Raw outputs are not committed; they are
identified by the digests in the record. For each
run [`observe.py`](observe.py) compiles argv and environment with
`benchmark.adapters.compile_command` (sink `/sink`, region `us-east-1`, the
endpoint above), lands fd 1 in the declared product on the stdout channel, then
runs `benchmark.adapters.normalize_to_path` (the verifier's path) and
`benchmark.adapters.count_rows` (the worker's path) on what landed.

Every argv is `/opt/datachain/bin/datachain-list <mode> s3://<bucket>/<prefix>
--region us-east-1 --anonymous --endpoint-url http://127.0.0.1:4566`, with
`--signed` in place of `--anonymous` in the signed run.

| Run | Mode | `range_listing` | Exit | Rows normalised | `count_rows` |
| --- | --- | --- | --- | --- | --- |
| `list-storage-tsv` | `list-storage-tsv` | on (default) | 0 | 316 | 316 |
| `read-storage-snapshot` | `read-storage-snapshot` | on (default) | 0 | 316 | 316 |
| `list-storage-tsv-range-off` | `list-storage-tsv` | off | 0 | 316 | 316 |
| `read-storage-snapshot-range-off` | `read-storage-snapshot` | off | 0 | 316 | 316 |
| `list-storage-tsv-signed` | `list-storage-tsv`, signed | on | 0 | 316 | 316 |
| `list-storage-tsv-prefix` | `list-storage-tsv`, prefix `data/d01/` | on | 0 | 30 | 30 |
| `read-storage-snapshot-prefix` | `read-storage-snapshot`, prefix `data/d01/` | on | 0 | 30 | 30 |
| `list-storage-tsv-unframeable` | `list-storage-tsv` on `datachain-unframeable` | on | 0 | refused | refused |
| `read-storage-snapshot-unframeable` | `read-storage-snapshot` on `datachain-unframeable` | on | 0 | refused | refused |

## What it showed

- **Dropped keys.** Every whole-bucket run's keys equal the 321 populated keys
  less exactly five: `marker/` (0 bytes), `nonempty-marker/` (27 bytes),
  `nested/dir/` (7 bytes), `/leading-slash` (4 bytes) and `//two-leading-slashes` (5 bytes)
  (`summary.json` `dropped_by_rule`, with their sizes): four of the five
  hold bytes, two of those four being objects whose keys end in `/`.
  `double//slash//key` and
  `nested/dir/child.txt` are kept. Every other awkward key came back with the
  bytes it was written with. Nothing on stderr mentions the dropped keys; stderr
  holds DataChain's progress bar only.
- **Agreement.** The five whole-bucket runs (both modes unsigned with
  `range_listing` on and off, and the range-on stream signed) produced byte-identical normalised output (SHA-256
  `d55b1a64d3cd69695ae5b79af08c8b714beada963f3d0daba4d238b8fca21228`) in
  ascending key-byte order; the two prefix runs agree with each other
  (`d71f8961…`) and hold the 30 keys under `data/d01/`. Agreement is not
  completeness: both modes read one engine.
- **Fields.** Every row carries size, ETag (the multipart one with its `-2`)
  and mtime; storage class is never present, as the mode manifests declare.
  LocalStack's times are whole seconds, so the cut to whole seconds dropped
  nothing here.
- **State directory.** After every `list-storage-tsv` run the sink holds only
  `listing.tsv`: `DATACHAIN_DIR` was never created. After every
  `read-storage-snapshot` run it holds `datachain/db` (one SQLite file, 524,288
  bytes for 316 rows) and empty `datachain/cache` and `datachain/tmp`
  directories. The snapshot read back holds one dataset,
  `lst__current__s3://<bucket>/` in `system`/`listing`, one complete version
  whose table row count equals its `num_objects` (`catalog`).
- **Unframeable keys.** With a TAB and a LF in two keys the launcher wrote
  `tab\there` and `line\nfeed` (escaped; the 214-byte stream is the run's
  `stdout_product_text`) and the snapshot stored them verbatim;
  both subjects exited 0, and both the normaliser and `count_rows` refused at
  the first such key with the contract's error, so no row was emitted or
  counted for either product.

## Limits

LocalStack is not AWS S3. 321 keys are below every point at which DataChain's
range engine splits or starts child processes (the replay observation,
[`../replay/observation.md`](../replay/observation.md), covers those). Signing
was exercised only for the range-on stream mode, with LocalStack's
`test`/`test` credential, which the emulator accepted; no real credential was
checked, and the snapshot mode ran unsigned only. Nothing here
exercises throttling, faults, a memory-limited container, scale, or real-S3
behaviour.
