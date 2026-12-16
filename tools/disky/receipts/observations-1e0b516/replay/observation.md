# Observation — disky against the study's replay server

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It answers one question before any campaign: what disky sends to
the instrument the 2026-12 screen uses, and what it does with the answers. The
server ran locally with no latency injection, on the host that ran the
subject; no timing claim.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-disky-install:local`, image ID `sha256:4516566d260be6cfa3eee618d988a63b5ddea5070a1d9c8d4274da5ec538f835` |
| Server | `ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d`, the v0.6.0 image the harness allows (`benchmark/src/benchmark/replay.py`); startup lines in `fixture.server_startup` in [`summary.json`](summary.json) |
| Server argv | `serve --fixture /fixture --bucket disky-fixture --host 127.0.0.1 --port 19290 --metrics-port 19291 --serving-mode sorted` (no latency injection) |
| Fixture | a SeekParquet dataset of the 6,031 LocalStack objects of [`../localstack/`](../localstack/observation.md); `manifest.json` SHA-256 `c053ff54…6ed1`, which `benchmark.replay_fixture.seekparquet_identity` accepts |
| Proxy | [`proxy.py`](proxy.py) between subject and server, on port 19300, started fresh per run |

**The fixture.** `python fixture.py capture` ([`fixture.py`](fixture.py))
listed the LocalStack bucket with one boto3 continuation chain (no
`StartAfter`) into a capture in the server's capture schema, in random row
order; the server's own `sort-fixture` sorted and stamped it into a dataset
directory, and `python fixture.py objects` wrote the fixture's keys with size,
quoted ETag and HTTP date, for the proxy's `fixture` mode. `fixture` in
[`summary.json`](summary.json) holds the SHA-256 and size of the capture, the
manifest, the part and the objects file, and the `sort-fixture` output line.

**The proxy.** The server's meters count answers by status class, not by
method, so every run went through a pass-through proxy that logs each
request's method, target and status; each run's log is identified by its
digest under `outputs` and its order is `request_sequence`. In three runs the
proxy answered HEAD itself, to see what disky does with answers the server
does not give: `400` and `404` (every HEAD gets that status), and `fixture`
(200 with `Content-Length`, `ETag` and `Last-Modified` for a fixture key, 404
otherwise; no storage class, as S3 sends none for STANDARD). Every other
request went to the server unchanged. The proxy is an observation tool; the
instrument was not changed.

## What ran

```sh
docker run --rm -d --name disky-obs-replay --network host \
  -v "$FIXTURE_DIR:/fixture:ro" \
  ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d \
  serve --fixture /fixture --bucket disky-fixture --host 127.0.0.1 \
  --port 19290 --metrics-port 19291 --serving-mode sorted
uv run python tools/disky/receipts/observations-1e0b516/observe.py replay \
  s3study-disky-install:local 19290 19291 disky-fixture \
  KEYS.jsonl OBJECTS.jsonl OUT
```

Argv and environment come from the adapter. `serial` without a prefix is the
one run the adapter compiles for this endpoint. It refuses the others, which
send HeadObject; [`../observe.py`](../observe.py) recorded each refusal and ran
the live-S3 argv plus `-E http://127.0.0.1:19300` and
`DT_S3_ADDRESSING_STYLE=path` (`direct: true`).
Raw outputs (stderr, proxy logs, normalised listings, shards and markers) are
not committed; they are identified by the SHA-256 and byte size of each in
[`summary.json`](summary.json), which also holds every argv, refusal, exit
code, request tally and sequence by method and status, HEAD target, server
meter delta, row count, marker with per-range counts, per-shard row count,
whether each normalised listing is byte-identical to `serial`'s
(`normalized_identical_to_serial`), and the stderr lines quoted below.

| Run | HEAD answered by | Exit | Requests (proxy) | Server meters | Marker | Normalised rows |
| --- | --- | --- | --- | --- | --- | --- |
| `serial` | — (none sent) | 0 | 7 GET 200 | 7 `worker_page`, all 2xx | 1 range, 6,031 | 6,031, keys equal |
| `adaptive` (`-P 2 -w 3`) | server | **1** | 7 GET 200; 3 HEAD 405 (`f`, `i`, `o`) | 7 `worker_page` 2xx, 3 answers 4xx | none | refused: no marker |
| `serial-prefix-folder` (`-p folder/`) | server | **1** | 1 HEAD 405 (`folder/`) | 1 answer 4xx | none | refused: no marker |
| `adaptive-head-400` | proxy, 400 | **1** | 7 GET 200; 3 HEAD 400 on keys, 3 HEAD 400 on the bucket | 7 `worker_page` 2xx | none | refused: no marker |
| `adaptive-head-404` | proxy, 404 | 0 | 10 GET 200; 3 HEAD 404 | 10 `worker_page` 2xx | 4 ranges, 6,028 | 6,028: **`f`, `i`, `o` missing** |
| `adaptive-head-fixture` | proxy, from the fixture | 0 | 11 GET 200; 3 HEAD 200, 1 HEAD 404 | 11 `worker_page` 2xx | 5 ranges, 6,031 | 6,031, keys equal |

What this shows:

- **`serial` lists correctly on the instrument.** One continuation chain,
  only `ListObjectsV2`, every request a `worker_page`, no error; the
  normalised output is byte-identical to the LocalStack runs'
  (`83622ac3…`).
- **`adaptive` cannot finish on the instrument.** The server answers HEAD
  with 405 (`Method Not Allowed`). botocore reports a HEAD error under its
  status code, `405` is neither `404` nor `NoSuchKey`, so each recipient
  range raised (the `ClientError ... (405)` lines in `stderr_lines`); the
  donating range listed its part (a 6,016-row shard, under `shards`) and the run
  exited 1 with shards and no `_SUCCESS.json`. The splits were already queued
  when the HEADs were refused, so the split behaviour itself was unchanged.
  `400` ends the same way, after botocore also sent HEAD on the bucket.
- **A server answering 404 would let the run finish and lose keys.** With
  every HEAD answered 404, disky read each split key as absent and listed
  after it, so the three objects named exactly by split keys were never
  listed; the run exited 0, and its marker's 6,028 matches its shards. disky
  does not notice. The study's staged-count check would.
- **What the server would need to answer** for the adaptive mode to run
  unmodified: `HEAD /<bucket>/<key>` with 200 and `Content-Length`, `ETag`
  and `Last-Modified` from the fixture for a key the fixture holds, and 404
  for any other key. With the proxy answering exactly that, the run exited 0
  and its normalised output was byte-identical to `serial`'s; disky's
  `storage_class_id` for the three HEAD-built rows was 0, as on LocalStack.
- A prefixed run sends its HEAD before its first list, so `serial` with a
  prefix fails at once; the adapter refuses it on this endpoint.

## Limits

One host, no latency injection, a 6,031-key fixture of seven pages: a bucket
this small splits only at its first keys (`o`, `i`, `f`, `x`), and the split
keys were made objects on purpose ([`../localstack/observation.md`](../localstack/observation.md#setup)).
How many HEADs a FourCast-sized run would send, and how many would name an
object, is not known. The `400`, `404` and `fixture` answers came from the
proxy, not from any server the study uses.

## Correction (2026-12-16)

The text above is kept as written; the retained records support less than two
of its sentences.

- "The splits were already queued when the HEADs were refused, so the split
  behaviour itself was unchanged." The source guarantees only that each
  donated range is queued before its own HEAD is sent. The `adaptive` run's
  `request_sequence` shows the first 405 before later listing pages, and it
  does not show what splitting the run would have done had the HEADs been
  answered.
- "the split keys were made objects on purpose": three of them were. `o`,
  `i` and `f` were planted as objects ([`../localstack/populate.py`](../localstack/populate.py));
  `x`, the fourth split key in the `fixture` run, was not, and its HEAD was
  answered 404 (`head_targets` of `adaptive-head-fixture`).
