# Observation — the glob-jsonl mode end to end against a local emulator

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It shows that the mode's argv and environment, compiled by
`adapter/command.py` through the harness's own loader, run the pinned Daft
through the study's launcher, and that `adapter/normalize.py` turns what it
wrote into contract rows. No cloud resource, no AWS S3, no timing claim: the
endpoint is an emulator on the same host and the largest bucket holds 1,100
objects.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-daft-0.7.26-install:local`, image ID `sha256:3cddc9692d209d9228e2ecaf86a55ff1f788d8acbd85bb2efaa8928386d87205`; see [`../build/observation.md`](../build/observation.md) |
| Endpoint | LocalStack 4.8.1, image `localstack/localstack:4.8.1` (image ID `sha256:8c9756bddc44625cd6e890f5e4bcc29b045eebe108b268482b848f4f832ec153`), S3 service only, `http://127.0.0.1:4591`, started fresh |
| Buckets | six, populated by [`populate.py`](populate.py) (boto3 1.40.76), which listed each bucket back and refused to continue unless it held exactly the keys written; each key list's object count and digest are under `populated_key_lists` in [`summary.json`](summary.json), and the `daft-awkward` list itself under `daft_awkward_keys` |
| Host | linux x86_64, 4 vCPUs; no container memory limit, so Daft's IO pool had `min(8, 4)` = 4 threads |
| Harness side | this repository's `benchmark` package, Python 3.13 under `uv` |

`daft-awkward` holds 337 objects: 300 plain keys under `data/`, and 37 others:
zero-byte `marker/` and `dir-with-marker/` (beside `dir-with-marker/child.txt`),
a nine-byte `nonzero-slash/`, `_SUCCESS` at the root and under `spark/`, and
under `spark/` the names `_metadata`, `_Common_Metadata`,
`.part-00000.parquet.crc`, `Part-00001.CRC`, `_started_123` and
`_COMMITTED_456` beside `part-00000.parquet`, `x_success` and `_success.txt`;
`crc.dir.crc/file.txt`; `#`, `?`, `%20`/`+`/`&` in file names and `#`, `?`,
`%2F` and a space in directory names; leading and trailing blanks; multi-byte
UTF-8 including a 4-byte character in a key and in a directory; `[`, `*`, `{`,
`\` in keys; a DEL byte; quotes; an empty object; a key that is `-`; an
eight-deep path; and `-a/file.txt`. `daft-wide` holds 1,100 top-level prefixes
of one key each. `daft-double-slash` holds only `a//b`, `daft-lead-slash` only
`/lead`, `daft-ctrl-byte` holds `ctrl<U+0001>byte` beside `plain`, and
`daft-head-shadow` holds one object `p`, so the prefix `p/` holds nothing while
the exact key Daft HEADs after an empty listing of it exists.

## What ran

From the repository root:

```sh
uv run --with boto3==1.40.76 python \
  tools/daft/receipts/observations-v0.7.26/adapter-modes/populate.py \
  http://127.0.0.1:4591 tools/daft/receipts/observations-v0.7.26/adapter-modes/keys
uv run python tools/daft/receipts/observations-v0.7.26/adapter-modes/observe.py \
  s3study-daft-0.7.26-install:local http://127.0.0.1:4591 \
  tools/daft/receipts/observations-v0.7.26/adapter-modes/keys OUT
```

[`observe.py`](observe.py), with [`../daftobs.py`](../daftobs.py), per case:
compiles argv and environment with `benchmark.adapters.compile_command` (sink
`/sink`, region `us-east-1`, the endpoint above; unsigned unless the case says
signed); runs the subject with the worker's environment
(`benchmark.measure.subject_env`: its base, the region, the capsule's
functional environment, and for the signed case `AWS_ACCESS_KEY_ID` and
`AWS_SECRET_ACCESS_KEY`), `--network host`, uid 10001, a read-only root
filesystem and fresh host directories mounted at `/sink`, `/home/s3study` and
`/tmp`, under a hard timeout after which the container is killed; then runs
`benchmark.adapters.normalize_to_path` (the verifier's path) and
`benchmark.adapters.count_rows` (the worker's path) on what landed when the
run exited 0, and
compares the rows with the bucket's key list after removing the objects
`daftobs.glob_filters` (a transcription of Daft's `should_return`) says the
glob drops. [`summary.json`](summary.json) holds every case's argv,
environment, exit code, row counts, the comparison and what was left in the
home and temporary directories. Raw outputs are not committed: each case's
`raw_outputs` give the SHA-256 and byte size of its stdout, stderr, product and
normalized output, and `stderr_lines` hold its standard error. The one raw
product kept is the `awkward` case's listing,
[`awkward-listing.jsonl`](awkward-listing.jsonl), which the adapter tests
normalise.

Every case ran `/opt/daft-venv/bin/python -I /opt/daft/daft_list.py
--bucket=<bucket> --region=us-east-1 --prefix=<prefix>
--output=/sink/listing.jsonl --max-connections <n>
--endpoint-url=http://127.0.0.1:4591`, with `--signed` added for the signed
case, and the environment `DO_NOT_TRACK=1 SCARF_NO_ANALYTICS=true
DAFT_ANALYTICS_ENABLED=0 DAFT_RUNNER=native DAFT_PROGRESS_BAR=0`. One case,
`missing-bucket-daft-log-error`, also inherited `DAFT_LOG=error`, which the
worker never passes, to check that the launcher still sees Daft's not-found
warning.

| Case | Bucket, prefix, width | Exit | Rows normalized / counted | Against the key list |
| --- | --- | --- | --- | --- |
| `awkward` | `daft-awkward`, whole, 8 | 0 | 327 / 327 | equal to the 337 keys less the 10 the glob filter names |
| `awkward-signed` | the same, signed | 0 | 327 / 327 | equal, as above |
| `awkward-concurrency-1` | the same, width 1 | 0 | 327 / 327 | equal, as above |
| `prefix-spark` | `daft-awkward`, `spark/`, 8 | 0 | 3 / 3 | equal to the 10 keys under `spark/` less 7 filtered |
| `prefix-option-shaped` | `daft-awkward`, `-a/`, 8 | 0 | 1 / 1 | equal |
| `prefix-empty-scope` | `daft-awkward`, `nothing-here/`, 8 | 4 | not normalised (empty file) | nothing there; Daft drained with no rows and logged `File not found: s3://daft-awkward/nothing-here`, which the launcher counts and fails on |
| `wide` | `daft-wide`, whole, 8 | 0 | 1,100 / 1,100 | equal |
| `ctrl-byte` | `daft-ctrl-byte`, whole, 8 | 1 | none | the launcher reports Daft's error: an XML parse error at the non-XML character U+0001 |
| `missing-bucket` | `daft-no-such-bucket`, whole, 8 | 4 | not normalised (empty file) | the bucket does not exist; Daft drained with no rows, logging `File not found: s3://daft-no-such-bucket/` and `No matching file found by glob paths`, and the launcher failed on the not-found |
| `double-slash` | `daft-double-slash`, whole, 8 | killed at the 60 s timeout | none | no row written; `a//b` never listed |
| `lead-slash` | `daft-lead-slash`, whole, 8 | killed at the 60 s timeout | none | no row written; `/lead` never listed |
| `empty-prefix-head-found` | `daft-head-shadow`, `p/`, 8 | 0 | 0 / 0 | `p/` holds nothing; Daft logged no `File not found` warning, only `No matching file found by glob paths` (its HEAD of the exact key found `p`, which the glob does not match), so the launcher exited 0 |
| `missing-bucket-daft-log-error` | `daft-no-such-bucket`, whole, 8, inherited `DAFT_LOG=error` | 4 | not normalised (empty file) | as `missing-bucket`: the launcher set `DAFT_LOG=warn`, its start line reports log level `WARN`, and it failed on the not-found |

The ten objects absent from every whole-bucket `daft-awkward` listing are
exactly `_SUCCESS`, `dir-with-marker/`, `marker/`,
`spark/.part-00000.parquet.crc`, `spark/Part-00001.CRC`,
`spark/_COMMITTED_456`, `spark/_Common_Metadata`, `spark/_SUCCESS`,
`spark/_metadata` and `spark/_started_123`; `nonzero-slash/`,
`spark/x_success`, `spark/_success.txt` and `crc.dir.crc/file.txt` are
present. Every emitted row carried a size; no row carried an ETag, a
modification time or a storage class. No case left a file in the home or
temporary directory. Every case's stderr begins with the launcher's `start`
line, which reports Daft 0.7.26, build type `release`, the native runner, log
level `WARN`, the pattern, 4 visible CPUs, and the resolved `S3Config`:
anonymous (signed case: not anonymous), `max_connections` per IO thread as
asked, retry mode `adaptive`, 25 tries, 1,000 ms initial backoff, 30,000 ms
connect and read timeouts.

## Limits

LocalStack, not AWS S3: what LocalStack answers for a missing bucket, for a
listing that groups `a//b` under `a//`, and for a key holding U+0001 need not
be what AWS answers, so the three outcomes above are this emulator's. The
emulator held `a//b` and `/lead`; the two runs were stopped by the observer's
60-second timeout with no row written, and nothing here records how many
requests they sent or what they were doing when stopped (the replay
observation counts requests). The signed case proves only that the launcher's
explicit credential path lists against an endpoint that accepts any key. One
run per case; nothing here is a timing.
