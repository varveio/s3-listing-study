# Observation — the glob-jsonl mode against the Go replay server, with no route out

[OBS local replay run] A preserved observation, not a run receipt and not a
benchmark. It runs the mode through the adapter against the study's replay
instrument, the approved Go `swath-replay` image, serving small fixtures made
from this entry's key lists, and counts what the server was asked. Nothing ran
on GCP Batch; the server and the subject shared one host; no figure here is a
timing.

Date (UTC): 2026-12-16.

## Setup

| | |
| --- | --- |
| Subject image | `s3study-daft-0.7.26-install:local`, image ID `sha256:c32e3a9c011f2dbf9827a56f7968cb7404eb9f39dad9e02697a97ee1fa305cff`; see [`../build/observation.md`](../build/observation.md) |
| Server | `ghcr.io/varveio/swath-replay@sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d`, the digest `APPROVED_GO_REPLAY_IMAGES` lists (swath v0.6.0), `serve --serving-mode sorted --inject-latency worker_page=85ms,pivot_probe=35ms,structure_probe=37ms --latency-scale 1.0 --max-concurrent-requests 4096 --parquet-connections 64`, list index on (its default) |
| Network | a docker network created `--internal`, which has no route off the host; the namespace every case ran in was created with `--dns-search=.`, so its resolver configuration has no search line (recorded as `control.resolver_search_lines` in [`summary.json`](summary.json)) |
| Fixtures | six, each made from a key list by `benchmark.replay_fixture.generate_parquet` (the harness's generator, DuckDB 1.5.5) and then the server image's own `sort-fixture`, which writes the stamped SeekParquet dataset the Go server serves; their manifest digests and `sort-fixture` lines are under `fixtures` in [`summary.json`](summary.json) |

The fixtures are `daft-awkward`, `daft-wide`, `daft-double-slash`,
`daft-lead-slash` and `daft-ctrl-byte` from
[`../adapter-modes/keys/`](../adapter-modes/keys/), and `daft-tree`, generated
by `observe_replay.py` (`tree_keys`): 32,000 keys under 40 top-level prefixes,
twenty with three sub-prefixes of 300 keys, ten with forty sub-prefixes of five
keys (more than the fan-out threshold of 1,024 / 40 leaves each), ten with
1,200 keys and no sub-prefix.

## What ran

From the repository root (needs docker and sudo for `nsenter` and `tcpdump`):

```sh
uv run python tools/daft/receipts/observations-v0.7.26/replay/observe_replay.py \
  s3study-daft-0.7.26-install:local \
  tools/daft/receipts/observations-v0.7.26/adapter-modes/keys OUT
uv run python tools/daft/receipts/observations-v0.7.26/replay/observe_replay.py \
  --resummarize OUT
```

[`observe_replay.py`](observe_replay.py) starts one server per fixture on the
internal network and one holder container on it, starts `tcpdump -i any` in the
holder's network namespace, and runs every case in a container that joins that
namespace (`--network container:<holder>`), so the capture holds every packet
any case sent or received, DNS included. The endpoint is the server's IP
address, so a correct run needs no name lookup. Each case is compiled and run
exactly as in [`../adapter-modes/observation.md`](../adapter-modes/observation.md)
(the worker's environment, read-only root, fresh `/sink`, `/home/s3study` and
`/tmp`), with `--endpoint-url=http://<server ip>:9000`, and the server's
`/metrics` is read before and after it. The signed case also gets
`AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` (the value `test`; the server
validates no signature). After the cases, a second capture in the same
namespace holds a control: `import daft` with the telemetry opt-out unset, then
eight seconds' sleep. The second command re-read both captures with the
committed `summarize_pcap` after it learned to decode IPv6 hop-by-hop headers;
nothing was re-run.

Retained here: [`summary.json`](summary.json) (every case's argv, environment,
exit code, row counts, server request counts, and the parse of both captures),
the control capture [`control.pcap`](control.pcap), each case's stderr in its
directory, and each server's log as `server-<fixture>.txt`. The 19 MB main
capture is not retained; its parse is in `summary.json`.

| Case | Fixture, bucket asked, prefix, width | Exit | Rows normalized / counted | Requests the server counted |
| --- | --- | --- | --- | --- |
| `awkward` | awkward, its bucket, whole, 8 | 0 | 327 / 327, equal to the key list less the 10 filtered | 34 delimiter (`structure_probe`), all 2xx |
| `awkward-concurrency-2` | the same, width 2 | 0 | 327 / 327, equal | 34 delimiter, all 2xx |
| `awkward-signed` | the same, signed | 0 | 327 / 327, equal | 34 delimiter, all 2xx |
| `prefix-spark` | awkward, `spark/` | 0 | 3 / 3, equal | 1 delimiter, 2xx |
| `prefix-option-shaped` | awkward, `-a/` | 0 | 1 / 1, equal | 1 delimiter, 2xx |
| `prefix-empty-scope` | awkward, `nothing-here/` | 1 | none | 1 delimiter answered 2xx with no entries, then 1 request without a listing shape, answered 4xx; Daft failed with an unhandled service error |
| `missing-bucket` | awkward, `daft-no-such-bucket` | 4 | not normalised (empty file) | 1 request without a listing shape, answered 4xx; Daft drained with no rows and logged `File not found`, and the launcher failed on the not-found |
| `wide` | wide, whole | 0 | 1,100 / 1,100, equal | 2 delimiter + 2 plain pages (`worker_page`), all 2xx |
| `tree` | tree, whole, 8 | 0 | 32,000 / 32,000, equal | 111 delimiter + 10 plain pages, all 2xx |
| `tree-concurrency-32` | tree, whole, 32 | 0 | 32,000 / 32,000, equal | 111 delimiter + 10 plain pages, all 2xx |
| `ctrl-byte` | ctrl-byte, whole | 0 | 2 / 2, equal, `ctrl<U+0001>byte` included | 1 delimiter, 2xx |
| `double-slash` | double-slash, whole | killed at the 60 s timeout | none | 1,571 delimiter requests, all 2xx, no row |
| `lead-slash` | lead-slash, whole | killed at the 60 s timeout | none | 1,570 delimiter requests, all 2xx, no row |

What the meters show, and no more: no case's server count shows a
`pivot_probe`. In the whole-bucket listings that completed (`awkward` at three
settings, `wide`, `tree` at two widths, `ctrl-byte`) and in the two scoped ones
that returned rows, the server's HTTP request total equalled its count of
listing requests by shape, and every request was in the 2xx class. A request
the server does not serve as a listing (a HEAD, a GetObject, a ListObjects v1
call, a version probe) would have appeared in the total without a shape. Two
cases had such a request, each answered 4xx: `prefix-empty-scope` (after an
empty delimiter page under a prefix; the source reading and a request-recording
stub, [`../prefix-argv/observation.md`](../prefix-argv/observation.md), show it
is a HEAD of the exact key) and `missing-bucket`. The meters do not record what
those two requests were, what any response contained, or whether any request
was a retry.

The capture parse (`summary.json`, `capture`) holds 37,007 packets. Every IPv4
packet was TCP between the subject's namespace (172.18.0.2) and port 9000 of one
of the six servers. The rest were 40 ARP packets and 11 IPv6 packets, every one
ICMPv6 (types 133 and 135, neighbour discovery, and 143, multicast listener
reports) from a link-local or the unspecified address to a multicast address.
No DNS question appeared over IPv4 or IPv6. The control capture held 16
packets, all UDP to Docker's resolver at 127.0.0.11, carrying A and AAAA
questions for `daft.gateway.scarf.sh` and `osstelemetry.io`, which failed on
this network; the control process exited 0. So the capture method sees Daft's
telemetry when it is attempted, and in the cases the capture covers the
adapter's runs attempted none.

## Limits

The replay server is not S3: it serves path-style `ListObjectsV2` and answers
other requests with errors, and its answers for a missing bucket, a `//` key
and a U+0001 key are its own. The signed case shows only that the signed path
lists against a server that checks no signature. The two hangs were stopped by
the observer's 60-second timeout; the request totals are what the server had
counted by then, and they establish neither what happened at the instant of
termination nor how long either run would have continued. That neither ends is
the source reading's derivation. The fixtures are tiny and the host was shared
by subject and server; no figure here is a performance statement, and the
widths differ only in what was asked.
