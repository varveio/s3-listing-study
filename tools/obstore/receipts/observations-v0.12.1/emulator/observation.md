# Observation — the adapter end to end against a local S3 emulator

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It shows that the argv `adapter/command.py` compiles, through the
harness's own loader, runs the pinned obstore 0.12.1 to exit 0 on a bucket of
awkward keys, that `adapter/normalize.py` turns what the launcher wrote into
contract rows, and what obstore does with the keys object_store's path parser
rewrites or refuses. No cloud resource, no AWS S3, no timing claim: the
endpoint is an emulator on the same host.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-obstore-0.12.1-install:local`, image ID `sha256:f2fcfbb09564aa2b2e6a6967eea5557aad9a3163ffc8eba01004235f730d9958` — see [`../build/observation.md`](../build/observation.md) |
| Endpoint | LocalStack 4.8.1, image `localstack/localstack:4.8.1` (image ID `sha256:8c9756bddc44625cd6e890f5e4bcc29b045eebe108b268482b848f4f832ec153`), S3 service only, `http://127.0.0.1:4588`, started fresh with `docker run -d --rm --name obstore-obs-localstack -p 127.0.0.1:4588:4566 -e SERVICES=s3 localstack/localstack:4.8.1` |
| Buckets | populated by [`populate.py`](populate.py) (boto3 1.40.76); the keys each one stored, read back sorted, are [`keys-adapter-fixture.jsonl`](keys-adapter-fixture.jsonl) (319) and [`keys-bad-keys.jsonl`](keys-bad-keys.jsonl) (1,531) |
| Subject allocation | `docker run --cpus 2 --memory 2g`, uid 10001, the worker's base subject environment (`benchmark.measure.SUBJECT_ENV` plus `AWS_REGION`/`AWS_DEFAULT_REGION`), host networking |
| Harness side | this repository's `benchmark` package, Python 3.13 under `uv` |

`obstore-adapter-fixture` holds 300 plain keys under `data/` and nineteen
others: a space, leading and trailing blanks, multi-byte UTF-8 including a
4-byte character, `#`, `?`, `#` with `?`, `=` and `&`, `%20` with `+` and `&`,
XML specials `<`, `>` and `&`, quotes, backslashes, a key that is `-`, an
eight-deep path, a zero-byte object, a GLACIER object, a two-part multipart
upload, and the three keys object_store rewrites: the zero-byte marker
`marker/`, `/leading-slash`, and the pair `collide` and `collide/`.

`obstore-bad-keys` holds one prefix per class of key object_store's
`Path::parse` refuses, each with five keys `ok-0` to `ok-4` that sort before
one bad key (`empty-segment/x//y`, `dot-segment/a/./b`,
`dotdot-segment/a/../b`, `control-0x01/a<0x01>b`, `control-0x7f/a<0x7f>b`),
and `page-two/`: 1,500 good keys `k0000` to `k1499` and
`page-two/k1200//bad`, which sorts inside the second 1,000-key page. A key that
is exactly `/` could not be stored (the endpoint answered that PUT with 500),
so nothing here observes it.

## What ran

From the repository root:

```sh
uv run --with boto3==1.40.76 python \
  tools/obstore/receipts/observations-v0.12.1/emulator/populate.py \
  http://127.0.0.1:4588 tools/obstore/receipts/observations-v0.12.1/emulator
uv run python tools/obstore/receipts/observations-v0.12.1/emulator/observe.py \
  s3study-obstore-0.12.1-install:local http://127.0.0.1:4588 \
  tools/obstore/receipts/observations-v0.12.1/emulator
```

[`observe.py`](observe.py), per run: compiles argv with
`benchmark.adapters.compile_command` (mode `stream-jsonl`, region `us-east-1`,
endpoint as above), runs it in the image, lands fd 1 in the declared product
`listing.jsonl`, then calls `benchmark.adapters.normalize_to_path` (the
verifier's path) and `benchmark.adapters.count_rows` (the worker's path). Every
run's argv, exit code, stderr, product and normalized SHA-256, row counts and
field coverage are in [`summary.json`](summary.json). Of the per-run captures
it wrote under `runs/`, only the unsigned fixture run's product and normalized
output are kept, as [`listing.jsonl`](listing.jsonl) and
[`normalized.txt`](normalized.txt); the rest are identified by their digests.

The unsigned argv:

```text
/opt/obstore-venv/bin/python -I /opt/obstore/obstore_list.py --mode stream
  --bucket obstore-adapter-fixture --region us-east-1
  --endpoint http://127.0.0.1:4588 --unsigned --chunk-size 50
```

| Run | Exit | Rows written | Normalized | `count_rows` |
| --- | --- | ---: | ---: | ---: |
| `fixture-unsigned` | 0 | 319 | 319 | 319 |
| `fixture-signed` (`--signed`, dummy `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY`) | 0 | 319 | 319 | 319 |
| `fixture-chunk-size-1` (`config: {chunk_size: 1}`) | 0 | 319 | 319 | 319 |
| `fixture-chunk-size-50-stated` | 0 | 319 | 319 | 319 |
| `fixture-prefix-data-d03` (`data/d03/`, sent as `--prefix data/d03`) | 0 | 30 | 30 | 30 |
| `fixture-prefix-unicode` (`unicode/café/`) | 0 | 1 | 1 | 1 |
| `fixture-prefix-none-match` (`absent/`) | 0 | 0 | 0 | 0 |
| `bad-empty-segment` | 1 | 0 | 0 | 0 |
| `bad-dot-segment` | 1 | 0 | 0 | 0 |
| `bad-dotdot-segment` | 1 | 0 | 0 | 0 |
| `bad-control-0x01` | 1 | 0 | 0 | 0 |
| `bad-control-0x7f` | 1 | 0 | 0 | 0 |
| `bad-page-two` | 1 | 1,000 | 1,000 | 1,000 |
| `bad-whole-bucket` | 1 | 0 | 0 | 0 |

- The four fixture runs over the whole bucket produced byte-identical
  normalized output (SHA-256
  `000e06921118cc42f81a1c63d6285cd21f76ee0ba20745225f3e798f61fb4ae8`): signing
  and `chunk_size` changed nothing in it. LocalStack accepts any signature, so
  the signed run shows only that the signed argv lists.
- Its 319 keys equal the 319 stored keys with one leading and one trailing
  `/` removed: `marker/` came back as `marker`, `/leading-slash` as
  `leading-slash`, and `collide` and `collide/` as two rows both keyed
  `collide` (sizes 5 and 0). Nothing reported the rewrite. Rows arrive in the
  endpoint's key order of the stored keys, so after the rewrite they are not
  in byte order.
- Every row carries size, ETag and mtime; none carries a storage class, the
  GLACIER object included. ETags arrive quoted and are unquoted by the
  normalizer; the multipart object's ETag ends `-2`.
- Each bad-key run ended with `obstore.exceptions.InvalidPathError` naming the
  key, after zero rows: the five good keys before each bad key, on the same
  page, were not delivered. With the bad key on the second page, exactly the
  first page's 1,000 rows were written before the error; the 201 good keys
  that precede the bad key on page two were not. Listing the whole bucket
  failed on its first page.
- The launcher exited 1 with the error on stderr in every failed run, as its
  contract says. `count_rows` and the normalizer read the partial product
  without complaint: a partial listing is a failed attempt because the
  subject's exit is non-zero, not because its product is malformed.

### Prefixes the adapter refuses

`summary.json` `adapter_refusals` records the compile error for each of
`data`, `/`, `/data/`, `data//`, `a/./`, `a/../`, `a//b/` and `ctrl<0x01>/`:
all eight are refused before anything runs.

### Iterating after the error

`fused-after-error` is not an adapter run. [`probe_fused.py`](probe_fused.py),
run in the image by its own interpreter, listed `page-two/` and, when an
iteration raised `InvalidPathError` after 1,000 rows, iterated once more: that
second step raised `StopIteration`, the ordinary end of a stream.

## Limits

LocalStack is not AWS S3: it accepts any signature, its times are whole
seconds, and it could not store a key that is exactly `/`. Nothing here
exercises the replay server (see [`../replay/observation.md`](../replay/observation.md)),
request counts, throttling, retries, a memory-limited listing of any size, or
real-S3 behaviour.
