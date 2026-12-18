# Running obstore in this study

How the study builds the obstore subject, how the harness invokes it, what
the adapter accepts, and what has been observed. Claim notation is defined in
[`mechanism.md`](mechanism.md). Tested identity:
[`../data/tool.json`](../data/tool.json).

## Build

The subject is two PyPI wheels, each fetched by URL and checked against its
SHA-256 before use, installed into a virtual environment of their own:

| File | SHA-256 |
| --- | --- |
| `obstore-0.12.1-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl` | `d31b255aec88d37636d374a651f5efc684c89716ab64dea6ac89d75801933af2` |
| `typing_extensions-4.16.0-py3-none-any.whl` | `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8` |

obstore declares one runtime dependency, `typing-extensions` below Python
3.13, and the toolbox Python is Debian's 3.11.2. Upstream ships no lock for
the library, so [`../build/requirements.txt`](../build/requirements.txt) is the
study's: both files by version and hash, installed with `pip install
--no-index --find-links … --require-hashes --no-deps`, so pip checks each hash
again and cannot fetch anything else. The stage's last step imports the package
and fails the build unless it reports obstore 0.12.1 over `object_store`
0.14.2. The shared toolbox recipe's `obstore_install` stage
([`benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile)) and the
recipe beside this entry, [`../build/Dockerfile`](../build/Dockerfile), carry
the same steps; the final toolbox copies `/opt/obstore-venv/` and
`/opt/obstore/` and nothing else. Nothing is fetched at run time.

[`../build/image.json`](../build/image.json) records the obstore wheel as the
`tool_artifact`, with kind `release-archive`: the harness's artifact kinds have
no wheel kind, and a wheel is the zip archive PyPI serves for the release. The
second wheel and the launcher are build inputs, hashed into
`tool_build_sha256` and, through `SUPPORT_INPUTS`, into the tool slice.

Building the stage locally and what the image reports about itself:
[`build/observation.md`](../receipts/observations-v0.12.1/build/observation.md).

## The launcher

obstore has no command line, so the subject's entry point is
[`../build/obstore_list.py`](../build/obstore_list.py), copied to
`/opt/obstore/obstore_list.py` and run as
`/opt/obstore-venv/bin/python -I /opt/obstore/obstore_list.py`. It is
study-authored code inside the timed boundary: every obstore result is a
result of obstore plus this file, and is disclosed as such wherever it
appears. It:

1. refuses to run (exit 3) unless the installed package reports obstore 0.12.1
   over `object_store` 0.14.2;
2. builds `S3Store(bucket, region=…, skip_signature=<unsigned>,
   virtual_hosted_style_request=False)`, adding `endpoint=…` and, for an
   `http://` endpoint, `client_options={"allow_http": True}`;
3. takes its scope from exactly one token, read by hand before argparse sees
   the rest: `--whole-bucket`, or `--prefix=P/` with the literal S3 prefix,
   final `/` included, which it removes before handing the rest to obstore.
   It applies the adapter's rule to what remains: a path `object_store`'s
   parser would leave unchanged (no leading or further trailing `/`, no
   empty, `.` or `..` segment, no control character), since anything else
   would be listed as another scope (`//` as the whole bucket, `/a/` or `a//`
   as `a/`). A missing, doubled, empty, unterminated or rewritable scope is a
   usage error (exit 2) before any request: the launcher never falls back to
   the whole bucket, and a test holds its rule equal to the adapter's;
4. calls `obstore.list(store, prefix, chunk_size=N)` and iterates it
   synchronously, writing each chunk to stdout as it arrives, one JSON object
   per row: `path`, `size`, `e_tag` (null stays null) and `last_modified`
   (`datetime.isoformat()`, UTC), ASCII-escaped;
5. exits 0 when the stream ends, and stops at the first exception of any
   class, exiting 1 with the exception class and message on stderr; it never
   iterates again. That a further iteration would look like a clean end is
   established only for errors from the listing itself, such as a key that
   does not parse (claim `stream-ends-cleanly-after-error`); for other errors
   the launcher's stopping is what matters.

It sets no retry, timeout or client option beyond `allow_http`; those stay at
obstore's defaults (claim `retry-defaults`). It reads no environment itself;
`S3Store` reads `AWS_*`, which is how a signed run gets its credential.

## The adapter and the harness

[`../adapter/command.py`](../adapter/command.py) declares one mode.

| Mode | Call | Product | Contract fields emitted |
| --- | --- | --- | --- |
| `stream-jsonl` | `obstore.list(...)`, synchronous iteration | `text`, on stdout, landed by the worker in `listing.jsonl` | key, size, etag, mtime; never storage class (claim `fields-are-key-size-etag-mtime`) |

`benchmark/plans/tools.yaml` names it as obstore's default mode. The research
checklist's two optional arms are not built: an Arrow arm (`return_arrow=True`)
would add a pinned `arro3-core` and change only how rows cross into Python,
not the requests; a `collect()` arm would hold the whole listing in memory.
Each needs an owner decision.

The argv:

```text
/opt/obstore-venv/bin/python -I /opt/obstore/obstore_list.py --mode stream
  --bucket BUCKET --region REGION (--whole-bucket | --prefix=PREFIX/)
  [--endpoint URL] (--unsigned | --signed) --chunk-size N
```

- **No width knob.** The listing is one continuation chain (claim
  `list-is-one-serial-chain`), so the mode declares no `concurrency` axis: the
  absence means the tool has no such setting, not that it was left unasked. A
  plan that states `concurrency` for obstore is refused.
- **`chunk_size`** is the one config key (`CONFIG_KEYS`): how many rows obstore
  hands Python per step, a 64-bit unsigned integer in the binding, so a value
  above 2^64 − 1 is refused. It changes no request (claim
  `chunk-size-is-conversion-only`), but it decides how many rows of earlier
  pages a failed listing loses with its unfinished chunk (claim
  `bad-key-ends-listing`). `build_command` always renders it,
  defaulting to obstore's own 50, so the recorded argv carries the value. It
  is not a reserved axis, so a plan that states `chunk_size: 50` and one that
  omits it produce different config blobs for the same argv. Any other value
  is tuning, disclosed wherever the result appears.
- **Signing** is explicit both ways: `--unsigned` (`skip_signature=True`) or
  `--signed`, which leaves the credential to the `AWS_*` variables the worker
  passes. `SUPPORTS_UNSIGNED` is true, so a case that can be either lists
  unsigned. No secret is ever in argv.
- **Endpoint.** An empty `endpoint_url` leaves argv byte-identical to a
  real-S3 case. A non-empty one must be `http://` or `https://` and is
  rendered as `--endpoint URL`, path-style; anything else is refused.
- **Prefix.** obstore selects whole path segments (claim
  `prefix-is-segment-wise`), while the harness's prefix is a literal S3
  prefix. An empty prefix is rendered `--whole-bucket`. A non-empty one is
  accepted only if it ends in `/` and, with that one `/` removed, is a path
  `object_store` parses unchanged: no leading `/`, no empty, `.` or `..`
  segment, no control character. It is rendered literally, final `/` included,
  as one `--prefix=PREFIX/` token that the launcher splits off by hand, so a
  prefix shaped like an option or a separator (`--/`, `-a/`, `--help/`,
  `--prefix=x/`) is never reinterpreted; the launcher removes the `/` and
  obstore re-appends it, so the request carries exactly the literal prefix
  asked for. In the subject image, against a stub server, `--/`, `-/`, `=/`,
  `-a/`, `--help/`, `--prefix=x/` and `-1/` each reached the server as exactly
  that `prefix=` ([`replay/requests.json`](../receipts/observations-v0.12.1/replay/requests.json)).
  Every other prefix (`foo`, `--`, `/`, `/foo/`, `foo//` and the like) is
  refused before anything runs.
- **Functional environment:** none. **Heap:** none; obstore is Python over
  Rust with no managed heap to size.

### What the normaliser accepts and refuses

[`../adapter/normalize.py`](../adapter/normalize.py) reads the launcher's JSON
lines and emits contract rows: the key as the UTF-8 bytes of `path`, size as
digits, the ETag with one pair of quotes removed (null becomes `-`), mtime
truncated to whole seconds and stamped `Z`, storage class `-`. Counting and
normalizing share one reader, so both parse and validate every line: a line
that is not exactly the launcher's four-member object, a non-UTC time, a blank
line, a key the contract cannot frame (TAB, LF, CR, or empty), or a final line
with no LF is refused, and an empty product is zero rows.

The boundary: this is right for everything the pinned launcher can write and
every way the harness invokes it, with counting and normalizing agreeing; it
is not a defence against a hand-crafted product. It cannot restore what
obstore changed before the launcher saw it: keys stripped of a leading or
trailing `/` are emitted as obstore returned them, so a listing can hold
duplicate keys, and a key that is exactly `/` would reach the normaliser as the
empty string and be refused there (claim `path-parse-strips-slashes`). A
listing that hit an unparseable key fails at the subject, not here (claim
`bad-key-ends-listing`): the launcher exits 1 and the partial product belongs
to a failed attempt.

## Observations

All four are local, preserved observations, not run records:

- **Build**: the closure's digests, the stage build, and what the image
  reports about itself:
  [`build/observation.md`](../receipts/observations-v0.12.1/build/observation.md).
- **Emulator**: the adapter end to end against LocalStack. A 321-object bucket
  of awkward keys listed to exit 0 unsigned, signed (dummy credential), with
  `chunk_size` 1 and 50, with byte-identical normalized output across those
  four runs, and under five prefixes, two of them option-shaped; the rewritten keys; each class of
  unparseable key ending its listing; the adapter's prefix refusals; and the
  stream ending cleanly when iterated after an error:
  [`emulator/observation.md`](../receipts/observations-v0.12.1/emulator/observation.md).
- **Replay**: the adapter against the pinned Go replay server. Each of the
  three completed listings reached the server as `ceil(N/1000)` requests in
  all, every one a 2xx worker page, on fixtures of 2,048 and exactly 3,000
  objects and a 128-object prefix; separately, a run against a missing bucket
  sent one list request, drew a 404 and raised `GenericError`. Plus a
  stub-server capture of every request's target and header names, and of the
  query each prefix spelling produced:
  [`replay/observation.md`](../receipts/observations-v0.12.1/replay/observation.md).
- **The screen fixture's keys**: a query, not a run, over the FourCast fixture
  the screen serves, which holds no key obstore's path parser would rewrite or
  refuse:
  [`fourcast-keys/observation.md`](../receipts/observations-v0.12.1/fourcast-keys/observation.md).

## On the replay instrument

obstore can run on the Go replay server as the harness configures it: in the
three completed local listings every request was a ListObjectsV2 page the
server answered 2xx, and no other request shape was sent in any run; the one
non-2xx answer was the 404 to the run deliberately pointed at a bucket the
server does not serve (claims `replay-pages-only`, `no-probe-requests`). The mode is a single continuation chain with no width
setting (claim `list-is-one-serial-chain`), so under the 2026-12-16 screening
change ([`docs/methodology.md`](../../../docs/methodology.md#stage-1--controlled-replay-screening))
it is in the serial class: it fills neither selection category, runs only on
the first rung, on the 4-vCPU box with the subject at 2 vCPU / 2 GiB and the
server at 1 vCPU / 4 GiB, and a later rung is projected by arithmetic, not run.
The screen addendum is
[`go-screen-addendum-obstore/`](../../../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-obstore/README.md),
a plan of its own beside the rung's, which has run and keeps its bytes.
On FourCast the mode must show 4,082 worker-page requests and no other shape.

No existing plan file was edited: a plan that has run keeps its bytes, and
the 24 plans the 2026-09 release binds are frozen at its tag. Registering
obstore therefore leaves the plans written before it silent about it, which
the roster check refuses until a harness exemption for plans that predate a
tool's registration lands outside the plan files. The obstore stage and its
toolbox lines are attributed to obstore's own tool slice, so, evaluated at the
same harness revision, the platform slice, every other tool's slice and the
existing plans' case ids are unchanged. The harness revision is itself a platform
input, so any new commit moves every case id, with or without this entry.

## Reproduction

From the repository root, with Docker:

```sh
docker build --platform=linux/amd64 --target obstore_install \
  -f benchmark/build/Dockerfile -t s3study-obstore-0.12.1-install:local .
# the argv the adapter compiles, as JSON
uv run python tools/obstore/adapter/command.py stream-jsonl BUCKET us-east-1 \
  --endpoint-url http://127.0.0.1:PORT
```

Each observation page under
[`../receipts/observations-v0.12.1/`](../receipts/observations-v0.12.1/)
gives the exact commands that produced it.

## Deferred

Not exercised: AWS S3 (signed or unsigned), any fixture beyond 3,000 objects
other than the screen plan's one FourCast row on GCP Batch (on the
[tool page](../README.md#in-the-current-release)), retries, a
`5xx` or a throttling answer, an `https` custom endpoint, the async and Arrow
paths, `collect()`, and a key that is exactly `/`.
