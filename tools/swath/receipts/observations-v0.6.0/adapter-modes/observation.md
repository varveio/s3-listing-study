# Observation — every adapter mode, end to end, against a local endpoint

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It shows that each mode's argv and environment, compiled by
`adapter/command.py` through the harness's own loader, run the real v0.6.0
binary to exit 0, and that `adapter/normalize.py` turns what it wrote into
five-field contract rows. No cloud resource, no AWS S3, no timing claim: the
endpoint is an emulator on the same host and the listing is 318 objects.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-swath-v0.6.0-install:local`, image ID `sha256:3052164804dfbf1b8281bad3efaa8ab37e5a4f8b14d0047fb5c8caa5ad5d1a17` — see [`../build/observation.md`](../build/observation.md) |
| Endpoint | LocalStack 4.8.1, image `localstack/localstack:4.8.1` (image ID `sha256:8c9756bddc44625cd6e890f5e4bcc29b045eebe108b268482b848f4f832ec153`), S3 service only, `http://127.0.0.1:4566`, started fresh with `docker run -d --rm --name swath-obs-localstack -p 127.0.0.1:4566:4566 -e SERVICES=s3 localstack/localstack:4.8.1` |
| Bucket | `swath-adapter-fixture`, 318 objects, populated by [`populate.py`](populate.py) (boto3 1.40.76); its sorted key list is [`keys.jsonl`](keys.jsonl) |
| Host | linux x86_64, 4 vCPUs, 8,317,927,424 bytes of physical memory as Swath read it |
| Allocation seen by the subject | no container memory limit (`memory.max` = `max`), `nproc` 4, sink on ext4 with about 75 GB free — per mode in `summary.json` `allocation` |
| Harness side | this repository's `benchmark` package, Python 3.13 under `uv` |

The bucket holds 300 plain keys under `data/` and eighteen others: a space,
leading and trailing blanks, multi-byte UTF-8 including a 4-byte character,
`//`, a leading `/`, a trailing-slash zero-byte marker `marker/`, a zero-byte
object, backslashes, `%`/`+`/`&`, quotes, a 0x01 byte, a 0x7f byte, a key that
is `-`, an eight-deep path, GLACIER and STANDARD_IA objects, one two-part
multipart upload (ETag with a `-2` suffix), and the key the non-UTF-8 probe
below left behind.

Two keys the S3 API cannot name were attempted with raw unsigned PUTs by
`populate.py`, which wrote what the endpoint did with them to
`KEYS.jsonl.probes.json`, kept here as [`key-probes.json`](key-probes.json): a path carrying the byte 0xFF
(`probe-%FF-key`) was accepted (200) but stored as `probe-�-key`, valid
UTF-8 with U+FFFD in place of the byte; a 1,100-byte key was refused (400) and
not stored. So this endpoint cannot hold a key that is not UTF-8 or one over
1,024 bytes, and nothing here observes what Swath does with either.

## What ran

From the repository root (`observe.py` resolves the adapter as
`tools/swath/adapter` from the working directory):

```sh
uv run --with boto3==1.40.76 python \
  tools/swath/receipts/observations-v0.6.0/adapter-modes/populate.py \
  http://127.0.0.1:4566 swath-adapter-fixture KEYS.jsonl
uv run python tools/swath/receipts/observations-v0.6.0/adapter-modes/observe.py \
  s3study-swath-v0.6.0-install:local http://127.0.0.1:4566 swath-adapter-fixture \
  KEYS.jsonl OUT
```

The committed [`keys.jsonl`](keys.jsonl) is the KEYS file that run wrote, and
`OUT` is this directory's captures. `observe.py` also left one normalized
output per mode; the three were byte-identical and one is kept as
[`normalized.txt`](normalized.txt). It also left an empty `stdout.log` the
dataset mode's count was handed, which is not kept.

[`observe.py`](observe.py), per mode: compiles argv and environment with
`benchmark.adapters.compile_command` (sink `/sink`, region `us-east-1`,
unsigned, endpoint as above, no config, so `--workers` is the declared 64; the
capsule's environment is `TMPDIR=/sink`); records the allocation the container
sees; runs the subject with `docker run --rm --network host --user 10001:10001
--workdir /opt/swath -e TZ=UTC -e AWS_EC2_METADATA_DISABLED=true -e
TMPDIR=/sink -v <mode>/native:/sink`; lands fd 1 in the declared product file
on the stdout channel; then runs `benchmark.adapters.normalize_to_path` (the
verifier's path) and `benchmark.adapters.count_rows` (the worker's path, which
for every mode also checks the run report) on what landed. The exact argv,
environment, exit code, run-report outcome and resolved invocation, every sink
file's SHA-256 and the normalized output's SHA-256 are in
[`summary.json`](summary.json).

| Mode | argv after `/opt/swath/swath list s3://swath-adapter-fixture` | Exit | Rows normalized | `count_rows` | Report outcome |
| --- | --- | --- | --- | --- | --- |
| `list-tsv` | `--format tsv -o -` | 0 | 318 | 318 | `written`, complete, `end_of_scope` |
| `list-tsv-zst` | `-o /sink/listing.tsv.zst` | 0 | 318 | 318 | `written`, complete, `end_of_scope` |
| `list-dataset` | `-o /sink/listing` | 0 | 318 | 318 | `committed`, complete, `end_of_scope` |

Every mode continues `--s3-region us-east-1 --anonymous --workers 64
--endpoint-url http://127.0.0.1:4566 --report /sink/swath-report.json
--no-progress --color never`. Each report's `invocation` resolved `workers`
64, `encoders` 4, `sort_buffer_bytes` 519870464 (1/16 of the 8,317,927,424 bytes of physical
memory Swath found, no cgroup limit being set) and `part_size_bytes` 67108864.

- In all three modes the normalized keys equal `keys.jsonl` exactly, in order,
  and the three normalized streams are byte-identical
  ([`normalized.txt`](normalized.txt), SHA-256
  `ffefc1157ce0bdbfaf01fa5b59568a27028fd6af066c0083dc4404eff768aa94`). Cross-mode
  agreement is not completeness: every arm reads the same engine.
- Every row carries size, ETag, mtime and storage class.
- The native products are kept under `<mode>/native/` as the sink held them,
  run report included; `<mode>/stderr.txt` is the subject's stderr: empty for
  `list-tsv`, Swath's closing lines for the file and dataset modes.
- With `TMPDIR=/sink` the stdout mode's spill directory was
  `/sink/swath-<attempt>/spill` (the report's `diagnostics.resources.spill.dir`,
  ext4, cap bound by `disk_half`, reserve 1 GiB). Nothing spilled at this size,
  and no scratch directory remained in any sink afterwards.
- The dataset's `run.json` is byte-identical to the `--report` file beside it.
  The dataset directory also holds Swath's `.swath/` workspace (`lock`,
  `journal`, `progress.json`) and `cuts.txt`; the manifest names one part.

### A reader that closes early

`closed-early`: the `list-tsv` argv run inside the container as
`set -o pipefail; <argv> | true` (bash), so nothing reads the stream. Both
pipeline members exited 0. The run report it left,
[`closed-early/native/swath-report.json`](closed-early/native/swath-report.json),
says `status` `stopped`, `complete` false, `stop_reason` `downstream_closed`,
class `ok`, exit code 0, and `output.text` `rows` 318 with `bytes` 0: the row
counter counts rows handed to the writer, not rows delivered. Exit 0 alone
therefore does not mean a complete text listing, and neither does
`output.text.rows`; the outcome fields do.

## Observed output properties

- TSV: one header line of nine columns (`key size last_modified etag
  storage_class owner_id owner_display_name checksum_algorithm checksum_type`),
  `\N` for null, a backslash written `\\`, a 0x01 byte `\x01`, a 0x7f byte
  `\x7f`, U+FFFD written as its UTF-8 bytes, times
  `YYYY-MM-DDTHH:MM:SS.ffffffZ`, rows in ascending key-byte order. The `.zst`
  file decompresses to exactly the stdout TSV.
- Data rows only are counted in `output.text.rows` (318, header excluded).
- What every mode does over a prefix with no objects, and over a populated
  prefix, is its own observation with its run record and products kept:
  [`../prefix-scopes-2026-12-16/observation.md`](../prefix-scopes-2026-12-16/observation.md).
  An earlier unkept check of the empty case is no longer cited.

## Limits

LocalStack is not AWS S3: its times are whole seconds (so the dropped fraction
is always `.000000`) and it reports checksum columns AWS may not. The
unsigned path is the only one run; nothing here exercises signing, the replay
server, throttling, spilling, a memory-limited container, scale, or real-S3
behaviour.

## Reproduced

Re-run once from the repository root by
[`../reproduce.py`](../reproduce.py) with a fresh repopulation: the key list it
wrote is byte-identical to [`keys.jsonl`](keys.jsonl), the image resolved to
the ID above, each mode's argv, environment, exit code, row counts and
report outcome, and the closed-reader run's pipeline exits, report outcome and
text counters, equal [`summary.json`](summary.json)'s —
[`../reproduced-2026-12-16.json`](../reproduced-2026-12-16.json).
