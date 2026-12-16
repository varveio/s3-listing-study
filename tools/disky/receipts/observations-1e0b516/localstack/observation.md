# Observation — both modes against a local S3 emulator

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It shows what disky sends and writes, through the study's adapter
and normaliser, against an emulator on the same host. No cloud resource, no
AWS S3, no timing claim.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-disky-install:local`, image ID `sha256:4516566d260be6cfa3eee618d988a63b5ddea5070a1d9c8d4274da5ec538f835` ([`../build/observation.md`](../build/observation.md)) |
| Endpoint | LocalStack 4.8.1 (`localstack/localstack:4.8.1`, image ID `sha256:8c9756bddc44625cd6e890f5e4bcc29b045eebe108b268482b848f4f832ec153`), S3 only, started fresh as `docker run -d --rm --name disky-obs-localstack -p 127.0.0.1:4577:4566 -e SERVICES=s3 localstack/localstack:4.8.1` |
| Bucket | `disky-fixture`, 6,031 objects, populated by [`populate.py`](populate.py) (boto3 1.40.76), which writes the key list in byte order; its line count and digest are `keys_file` in [`summary.json`](summary.json) |
| Allocation seen by the subject | `memory.max` `max` (no container memory limit set) and `nproc` 4, per run in `summary.json`; memory use was not measured |
| Credentials | static placeholder values; disky signs, LocalStack does not check |

The bucket holds 6,000 keys `data/dNN/fNNNN.bin` (six pages of 1,000), the five
keys `data/d01` to `data/d05` that are also prefixes of other keys, three
one-character keys `f`, `i` and `o`, two keys under option-shaped prefixes
(`-a/x.bin`, `--help/y.bin`), and awkward keys: a space, leading and trailing
blanks, multi-byte UTF-8 with a 4-byte character, `//`, a leading `/`, the
folder markers `marker/` and `folder/` (with `folder/inside.txt`), a zero-byte
object, `#`, `?`, backslashes, `%`/`+`/`&`, quotes, a 0x01 and a 0x7f byte, a
key that is `-`, an eight-deep path, a GLACIER and a STANDARD_IA object, and
one two-part multipart upload.

`f`, `i` and `o` are there on purpose. Code-point bisection of this bucket's
first key (it starts with a space) against the `data/` pages gives the split
keys `o`, then `i`, then `f`; making them objects puts a key exactly on a range
start, which disky can list only through the HEAD it sends there.

## What ran

From the repository root:

```sh
uv run --with boto3==1.40.76 python \
  tools/disky/receipts/observations-1e0b516/localstack/populate.py \
  http://127.0.0.1:4577 disky-fixture KEYS.jsonl
uv run python tools/disky/receipts/observations-1e0b516/observe.py localstack \
  s3study-disky-install:local http://127.0.0.1:4577 disky-obs-localstack \
  disky-fixture KEYS.jsonl OUT
```

[`../observe.py`](../observe.py) compiles each run's argv and environment with
`benchmark.adapters.compile_command` (signed, sink `/sink`, region
`us-east-1`), runs the image with `--network host --user 10001:10001 --workdir
/tmp`, then reads the sink with the harness's `normalize_to_path` (which
invokes the normaliser as `normalize.py MODE PREFIX --dataset DIR`) and
`count_rows`. It counts requests from LocalStack's own request log, which
names the operation and status of each. The adapter refuses `adaptive`, and
`serial` with a prefix, on any custom endpoint, since the harness sets one only
for the replay server; for those runs `observe.py` records the refusal and
runs the argv the adapter compiles for live S3 plus `-E
http://127.0.0.1:4577` and `DT_S3_ADDRESSING_STYLE=path` (`direct: true`).
`threads-0` is the `adaptive` argv at `-P 1` with `-w 1` replaced by `-w 0`,
a width the adapter refuses. Raw outputs (stderr, normalised listings,
shards and markers) are not committed; they are identified by the SHA-256 and
byte size of each in [`summary.json`](summary.json), which also holds every
argv, environment, refusal, exit code, request count, row count, marker with
its per-range counts, per-shard row count, and the stderr lines quoted below.

| Run | Mode, widths, prefix | Exit | Rows (normalised, `count_rows`) | Requests in LocalStack's log | Ranges in `_SUCCESS.json` |
| --- | --- | --- | --- | --- | --- |
| `adaptive` | adaptive, `-P 2 -w 3` | 0 | 6,031, 6,031 | 11 ListObjectsV2 200; HeadObject 3 × 200, 1 × 404 | `""`, `f`, `i`, `o`, `x` |
| `serial` | serial, `-P 1 -w 1` | 0 | 6,031, 6,031 | 7 ListObjectsV2 200 | `""` |
| `adaptive-prefix-folder` | adaptive, `folder/` | 0 | 2, 2 | 2 ListObjectsV2 200; HeadObject 1 × 200 (`folder/`), 1 × 404 | `folder/`, `folder/r` |
| `adaptive-prefix-data` | adaptive, `data/` | 0 | 6,005, 6,005 | 10 ListObjectsV2 200; HeadObject 4 × 404 | `data/`, `data/f`, `data/i`, `data/o` |
| `adaptive-prefix-option` | adaptive, `-a/` | 0 | 1, 1 | 1 ListObjectsV2 200; HeadObject 1 × 404 | `-a/` |
| `serial-prefix-option` | serial, `--help/` | 0 | 1, 1 | 1 ListObjectsV2 200; HeadObject 1 × 404 | `--help/` |
| `threads-0` | adaptive, `-P 1 -w 0` | 0 | refused: the marker records no range | none | none; `objects: 0` |

- In every complete run the normalised keys equal the expected keys of its
  scope exactly, in byte order. The two whole-bucket runs normalised to
  identical bytes (SHA-256 `83622ac3…`, `normalize` in `summary.json`).
  Cross-mode agreement is not completeness: both modes run one engine.
- The prefixes were passed as one argument each, `--prefix=-a/` and
  `--prefix=--help/`; disky's marker records them as given, and each listed
  its one key. The normaliser, given each prefix as the harness gives it, and
  `count_rows` agreed.
- The HEADs answered 200 were on `f`, `i`, `o` and `folder/`, and those
  objects appear once in the listing. The other HEADs were answered 404.
- In `adaptive`, `f`, `i` and `o` have `storage_class_id` 0; in `serial`
  they have 1 (`storage_class_id_of_f_i_o` under each run's `shards`).
  Every row of every complete run has size, ETag and time; the study emits no
  storage class (`fields_populated` in `summary.json`).
- In `adaptive-prefix-folder` the seed's HEAD found the marker `folder/`, and
  the range donated `folder/r` after one list page. One of its two processes
  emitted no rows and wrote no shard: its stderr line `[w0] done: 0 objects, 0
  shards, 1 ranges` is in `stderr_lines`, and `shards` lists one file.
- In `adaptive`, the first range held 6,016 of the 6,031 rows (`marker`
  ranges; per-process totals in `stderr_lines`).
- `threads-0` exited 0 and wrote one empty shard and a marker with
  `objects: 0` and no ranges (`marker`, `shards` and `stderr_lines` of that
  run); LocalStack's log holds no request for it (`requests` is empty).

## Limits

LocalStack is not AWS S3: its times are whole seconds, it accepts unsigned
and wrongly signed requests alike, and its `StartAfter` handling is its own.
disky's split keys here were ASCII. Nothing here exercises AWS S3 permissions, throttling, scale,
memory limits, memory use, timing, warm starts, interruption or keys over
1,024 bytes. The request counts are totals by operation and status; they do
not show retries or response bodies.

## Correction (2026-12-16)

"`threads-0` is the `adaptive` argv at `-P 1` with `-w 1` replaced by `-w 0`"
is wrong about the width replaced. `observe.py` compiles that run with
`concurrency` 1 and no `threads`, so the compiled argv carried the adapter's
default `-w 3`, and that is what `-w 0` replaced; the argv in `summary.json`
shows the result, `-P 1 -w 0`.
