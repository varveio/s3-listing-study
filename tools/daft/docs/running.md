# Daft — running

How this study builds Daft, runs it through the shared harness, checks its
output, and what the local observations showed. The tested identity is in
[`../data/tool.json`](../data/tool.json); claim IDs in backticks resolve in
[`../data/claims.json`](../data/claims.json), as on
[`mechanism.md`](mechanism.md).

## The subject and the build

The subject is Daft **v0.7.26** (tag commit
`aad22b926e340b09449b4bcc61d95d9964473d31`) as upstream's PyPI wheel
`daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl`, SHA-256
`c4e47f5c2bd4d24183c79bee2d8ce340bed0478c6095cd493325d476c02cb01c`, installed
unmodified (claim `subject-wheel-identity`). Its PyPI publish attestation names
upstream's release workflow at the tag and was checked by hand; the build checks
only the digest ([build observation](../receipts/observations-v0.7.26/build/observation.md)).
Not substitutes, each a separate identity: v0.8.0-rc.1, `main`, the private
`daft.daft.io_glob` binding, the Ray runner.

Upstream ships no lock for the wheel's four Python dependencies, so the study
made one: [`../build/requirements.txt`](../build/requirements.txt), resolved by
`uv pip compile` for CPython 3.11 on manylinux x86_64 with `--exclude-newer
2026-12-16`, one hash per file installed. The toolbox stage `daft_install` in
[`benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile) (the same
steps as [`../build/Dockerfile`](../build/Dockerfile)) fetches the wheel with
`ADD --checksum`, makes a virtual environment at `/opt/daft-venv` from the
toolbox's Debian CPython 3.11.2, installs the wheel and the lock with `pip
install --require-hashes --no-deps`, and copies the launcher to
`/opt/daft/daft_list.py`. Nothing is fetched at run time. The artifact is
recorded as a `release-archive` (a wheel is the zip archive PyPI serves), so no
new artifact kind was needed. The launcher and the lock are build inputs
(`SUPPORT_INPUTS` in `benchmark/src/benchmark/build_image.py`), so changing
either changes this tool's build identity.

## The launcher

Daft is a library, so the subject's command line is the study's launcher,
[`../build/daft_list.py`](../build/daft_list.py), run as `/opt/daft-venv/bin/python
-I /opt/daft/daft_list.py`. `-I` keeps the toolbox's `PYTHONPATH`, the user site
and the script directory off `sys.path`. In order, it:

1. refuses, exiting 2 before Daft is imported: a string option spelled as a
   bare flag (`--prefix p/`), or not given exactly once as one `--name=VALUE`
   token, or whose parsed value differs from that token's text (argparse's
   treatment of values that look like options, or of `--`, varies between
   Python versions, so the launcher never trusts it with a value and never
   falls back to no prefix; `--prefix` is required); a bucket holding `/` or
   glob syntax; a prefix that is neither empty nor ends in `/` (`foo**` is not a
   recursive listing of `foo`); a prefix that starts with `/` or holds `//`,
   which Daft's glob would list as a different prefix (claim
   `glob-drops-empty-fragments`; the adapter refuses the same prefixes, and a
   test holds the two rules to the same verdicts); a prefix holding glob syntax
   (`*?[]{}\`, refused rather than escaped); and a width outside 1 to
   2^32 - 1, the range of Daft's `u32`;
2. sets the telemetry opt-out (`DO_NOT_TRACK=1`, `SCARF_NO_ANALYTICS=true`,
   `DAFT_ANALYTICS_ENABLED=0`) and `DAFT_LOG=warn`, overriding any inherited
   value, sets the Python root logger to warning, and imports Daft;
3. calls `daft.set_runner_native()` and exits 3 unless the runner is native,
   Daft reports the opt-out in force, and Daft's log level after
   `refresh_logger()` still lets warnings through (claims
   `native-runner-explicit`, `telemetry-on-import-and-query`);
4. builds `S3Config(region_name, endpoint_url, anonymous, max_connections)`:
   anonymous unless `--signed`, in which case `AWS_ACCESS_KEY_ID` and
   `AWS_SECRET_ACCESS_KEY` (required) and `AWS_SESSION_TOKEN` (optional) are read
   from the environment and passed explicitly, so the SDK's credential chain is
   never probed (claim `credentials-explicit-or-probed`); every other setting is
   left at Daft's default;
5. logs one `daft_list: {"event": "start", …}` line on stderr with Daft's
   version and build type, the runner, its log level, the pattern, the visible
   CPUs and the resolved `S3Config` values, the retry mode, tries and initial
   backoff among them;
6. calls `daft.from_glob_path("s3://<bucket>/<prefix>**", io_config=…)` and
   drains it with `iter_rows`, writing one `{"path": …, "size": …}` object per
   row to the output file, exactly as Daft emitted it (ASCII-escaped JSON);
7. exits 3 if a row's path is not under `s3://<bucket>/<prefix>` with a
   non-empty key, the check only the launcher can make because the normaliser is
   never handed the bucket; exits 1, after logging the error, on any exception,
   whether Daft raised it while listing or anything failed before or after;
8. logs a `done` line with the row count and the number of not-found listings
   Daft reported, and exits 4 if there was any, otherwise 0.

Step 8 exists because Daft does not fail on a not-found listing: its scan logs
`File not found: <path>` and drops it, and a modeled `NoSuchBucket` arrives as
not-found (claim `notfound-dropped-other-errors-fail`), so a missing bucket
drains to zero rows without an error. The launcher installs a Python logging
handler before importing Daft (Daft's Rust log records reach Python logging
through `pyo3_log`) and counts those warnings. `DAFT_LOG` takes precedence
over the Python logger's level (`src/lib.rs:68-101` @aad22b9), so the launcher
sets it to `warn` itself: an inherited `DAFT_LOG=error` would otherwise hide the
warning, and a missing bucket would exit 0. What it can and cannot tell
apart, from source: an existing empty bucket lists with no not-found (the root
listing is never marked not-found-if-empty), and on a static bucket every
directory the walk visits came from a common prefix, so a whole-bucket listing
that happened reports none; a missing bucket reports one. A prefix that holds no
keys is reported exactly like a missing bucket when the HEAD Daft sends for its
exact key finds nothing and no listing page returns an entry, so the launcher
cannot tell such an empty prefix from a missing bucket and treats both as
failure (exit 4). When that HEAD finds an object (an empty `p/` beside an
object `p`), Daft logs no `File not found` warning, only `No matching file
found by glob paths`, and the run exits 0 with no rows (claim
`empty-prefix-reported-not-found`). That is
deliberate: the study lists whole buckets and prefixes that hold keys, so for
the study an empty result with a not-found report is a listing that did not
happen, and failing it is safer than recording a missing bucket as an empty
listing. A directory that vanished during a listing of a changing bucket would
also exit 4.

What is delivered before a failure: after any nonzero exit the output file may
be absent (the failure came before it was opened), empty, or partial (the
failure came while listing, writing or flushing); which rows a partial file
holds is not established. After exit 4 with no write failure it holds every row
Daft yielded. None of these is a complete listing, and the worker records the
nonzero exit.

It does not filter, deduplicate, sort or rewrite rows, and it never sets
`results_buffer_size` (claim `results-buffer-size-ignored`).

## The mode

| Mode | What runs | Product | Fields |
| --- | --- | --- | --- |
| `glob-jsonl` | the launcher on `s3://<bucket>/<prefix>**` | `text`, channel `file`: the launcher writes `<sink>/listing.jsonl`, gzipped on upload by the `text` default | `key`, `size` |

The argv is the launcher's, with every string value spelled `--name=value` so
that a prefix such as `-a/` is never read as an option:

```text
/opt/daft-venv/bin/python -I /opt/daft/daft_list.py --bucket=<bucket> --region=<region>
  --prefix=<prefix> --output=<sink>/listing.jsonl --max-connections <n>
  [--endpoint-url=<url>] [--signed]
```

An empty endpoint leaves argv and environment byte-identical to an ordinary S3
case. A replay endpoint is passed as `S3Config(endpoint_url=…)`, which forces
path-style addressing (claim `endpoint-forces-path-style`). Unsigned is the
default; the adapter declares both signing paths.

**Fields.** Two of the five contract fields, key and size: Daft drops the ETag,
modification time and storage class before Python sees a row (claim
`two-of-five-fields`). The other three are `-` in every row and are never
synthesised. Under the 2026-12 campaign's selection rule a configuration
without all five fields ranks behind those with them; that is a fact about this
tool's output.

**The width.** `concurrency` is Daft's `S3Config(max_connections)`, declared as
`Ceiling(8, "source@aad22b9")`: Daft's own default, and an upper bound. It is
**per IO thread**: the request semaphore holds `max_connections × min(8, visible
CPUs)` permits, 16 at the default on a 2-vCPU subject (claim
`max-connections-per-io-thread`). It is the only knob exposed.

**Defaults the study does not set.** They are listed, not tuned, and none is
exposed as configuration; `retry_mode` in particular is not a config key. Retry
mode `adaptive`, 25 tries, 1,000 ms
initial backoff, 30,000 ms connect and read timeouts (claim
`adaptive-retry-default`; the adaptive limiter in the resolved SDK runtime has
a defect that matters only under throttling, claim
`adaptive-limiter-defect-risk`). Page size 1,000 and fan-out limit 1,024 are not
reachable from this API (claim `page-size-and-fanout-fixed`). Daft is a native
library with no heap ceiling to render, so the mode declares no `heap_percent`.
Any of these, once a plan sets it, is tuning, disclosed wherever the result
appears and matched by equivalent exploration on the other subjects.

**Functional environment.** `DO_NOT_TRACK=1`, `SCARF_NO_ANALYTICS=true`,
`DAFT_ANALYTICS_ENABLED=0` (the telemetry opt-out, also set by the launcher),
`DAFT_RUNNER=native` (the runner the launcher selects and checks) and
`DAFT_PROGRESS_BAR=0` (the native executor's progress display). None is a
tuning knob. `result.json` records argv, not this environment.

**State directories.** None is needed: in every local observation, with a
read-only root filesystem and fresh home and temporary directories, the subject
wrote nothing outside the sink.

## What the normaliser accepts and refuses

[`../adapter/normalize.py`](../adapter/normalize.py) reads the launcher's JSON
Lines and emits one contract row per line: the key is everything after the
literal `s3://<bucket>/`, kept as UTF-8 bytes, never parsed with a URL parser
(Daft's own parser strips a key's leading slashes, claim
`path-is-bucket-and-raw-key`); the size is the integer Daft emitted; the other
three fields are `-`.

It refuses, with a `ContractViolation` and a nonzero exit: a line that is not a
JSON object with exactly `path` and `size` (a duplicate member included); an
empty line; a path that is not `s3://`, names no key, or names a second bucket;
a key outside the requested prefix; a key holding TAB, LF or CR, which contract
v2 cannot carry; a key that is not valid UTF-8 text; a null, negative or
non-integer size (the mode declares `size`; a null is not by itself evidence of
an upstream fault, and a size is never manufactured); a requested prefix that is
neither empty nor ends in `/`; and a file whose last line is not terminated. A
0-byte file is an empty listing. It does not add or remove rows: objects Daft's
glob filtered stay absent (claim `glob-filters-markers`) and a duplicate path
stays visible. `count_rows` (the worker, after the clock stops) and `normalize`
(the verifier) run the same validation, so they count the same rows or both
refuse. The harness passes the prefix as the argument after the mode, and the
normaliser reads whatever follows the mode as the prefix, so `-a/` or
`--input/` is a prefix, never an option.

Its boundary: right for everything the pinned launcher can write and every way
the harness invokes it, with counting and normalising agreeing. It does not
establish that a listing is complete, and it is no defence against a product
crafted to pass these checks; the check against the requested bucket is the
launcher's.

## The local observations

Four observations, all local, all functional, none a timing; one more audits
the screen fixture. Each has its own page under
[`../receipts/observations-v0.7.26/`](../receipts/observations-v0.7.26/).

**Build** ([`build/observation.md`](../receipts/observations-v0.7.26/build/observation.md)).
The `daft_install` stage built; inside it Daft reports 0.7.26, build type
`release`, the native runner; the virtual environment holds exactly the locked
distributions plus the `pip` and `setuptools` that `python3 -m venv` seeds; the
installed wheel's SBOM lists `aws-sdk-s3` 1.124.0.

**LocalStack** ([`adapter-modes/observation.md`](../receipts/observations-v0.7.26/adapter-modes/observation.md)).
Through the adapter, the worker's environment and the harness's normaliser and
counter, against six buckets on LocalStack 4.8.1:

- A 337-object bucket of awkward keys listed to 327 rows, unsigned, signed and
  at width 1 alike: exactly the keys less the ten the glob filter names (two
  zero-byte `/` keys and eight marker names, mixed case included), with `#`,
  `?`, `%2F`, spaces, 4-byte UTF-8, glob metacharacters and a DEL byte intact.
  Scoped runs under `spark/` and `-a/` returned their keys. An empty scope
  with no object at its exact key drained with no rows and a not-found
  warning, so the launcher exited 4; an empty `p/` beside an object `p`
  drained with no rows and no `File not found` warning (Daft logged only
  `No matching file found by glob paths`), exit 0 (claim
  `empty-prefix-reported-not-found`).
- 1,100 top-level prefixes, past the fan-out limit, listed completely.
- A bucket holding a U+0001 key failed with an XML parse error, exit 1 (claim
  `xml-invalid-key-endpoint-dependent`).
- **Daft listed a bucket that does not exist as empty, without an error**
  (claim `missing-bucket-lists-empty`); the launcher counted the not-found
  warning and exited 4, also when the run inherited `DAFT_LOG=error`.
- **One-key buckets holding `a//b` and `/lead` wrote no row before the
  observer's 60-second timeout** (claims `repeated-prefix-cycle`,
  `leading-slash-cycle`, which derive from source that neither ends).

**Replay** ([`replay/observation.md`](../receipts/observations-v0.7.26/replay/observation.md)).
Against the approved Go replay image serving six small fixtures, sorted, with
the FourCast screen's deadlines, on a docker network with no route out:

- In every whole-bucket run that completed, unsigned and signed, the
  server's request total equalled its count of listing requests by shape, all
  2xx: delimiter requests, plus plain pages after a flat fallback, and no pivot
  probe (claim `replay-request-shapes`). A request it does not serve as a
  listing would have shown in the total without a shape; none did in those
  runs. The awkward, 1,100-prefix, 32,000-key tree and U+0001 fixtures listed
  completely; width 2 or 32 changed neither rows nor requests.
- A model of the walk read from source gives exactly the counts the server
  recorded (claim `walk-model-matches-replay`).
- Two runs sent a request without a listing shape, each answered 4xx. **A
  prefix holding no keys failed, exit 1**: after the empty delimiter page, one
  such request (by source and a recording stub, a HEAD of the exact key; claim
  `empty-prefix-fails-on-replay`). The screen lists whole buckets, which did not
  take this path. And a bucket name the server does not serve: one such
  request, Daft drained with no rows and a not-found warning, and the launcher
  exited 4.
- The `a//b` and `/lead` fixtures wrote no row before the 60-second timeout;
  the server had counted 1,576 and 1,574 delimiter requests by then.
- A packet capture of every case's network namespace held, over IPv4, only TCP
  to the replay servers' port 9000, besides ARP and 10 IPv6 ICMPv6 packets
  (neighbour discovery and multicast listener reports, link-local or
  unspecified source to multicast), and no DNS question over either; a
  control, `import daft` with the opt-out unset, asked DNS for both telemetry
  hosts (claims `adapter-sends-nothing-off-endpoint`,
  `telemetry-on-import-and-query`).

**Option-shaped prefixes** ([`prefix-argv/observation.md`](../receipts/observations-v0.7.26/prefix-argv/observation.md)).
Inside the built stage's own CPython 3.11.2, against a stub endpoint that
records requests, the prefixes `--/`, `-/`, `-a/`, `--help/`, `--prefix=x/`,
`=/`, `-1/` and `--output=/x/` each reached the wire as the listing request's
`prefix`, unchanged; the empty prefix listed the root; `--` was refused at
compile time, and so were `/`, `/a/` and `a//b/` (claim
`glob-drops-empty-fragments`). None fell back to the whole bucket. Run directly
with argv the adapter never compiles, the launcher exited 2 before any request
for those three prefixes, for a bare `--prefix p/` beside a `--prefix=`, and
for no prefix at all.

**The screen fixture** ([`fourcast-filter-audit/observation.md`](../receipts/observations-v0.7.26/fourcast-filter-audit/observation.md)).
Daft's glob filter drops none of FourCast's 4,081,170 objects, so the staged
count needs no exclusion (claim `fourcast-fixture-unfiltered`).

## Can it run on the replay instrument

Yes, for whole-bucket listings through a path-style endpoint, as observed
unsigned and signed against the local server (which checks no signature). In
those runs every request the server counted had a listing shape and a 2xx
status, and the product normalised and counted through the harness. A prefix
holding no keys and a bucket the server does not serve each drew one request
with no recorded listing shape, answered 4xx. Two instrument interactions
to keep in view: every directory listing is a delimiter request, which the
server prices at the structure deadline, so Daft's cost model on replay differs
from a flat chain's (see [`docs/instrument.md`](../../../docs/instrument.md#known-skews));
and a prefix with no keys fails on replay with exit 1 (a refused request),
where on the emulator it exited 4 when no object sat at its exact key and 0
when one did.

The screen addendum is
[`benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-daft/`](../../../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-daft/noaa-nws-fourcastnetgfs-pds.yaml):
`glob-jsonl` at width 8 (the default) and 32, on the n4-highcpu-8 cohort,
declared accumulating and an automatic prefix-discovery mode.

## Not run

Nothing has run on AWS S3 (claim `aws-s3-unexercised`). Outside the release
rows on the [tool page](../README.md#in-the-current-release), nothing has run
on GCP Batch, through the worker image, under a memory limit, or beyond 32,000
objects; no verifier has produced a verdict. Throughput, memory and achieved concurrency are
unmeasured (claims `throughput-unmeasured`, `peak-memory-unmeasured`,
`achieved-concurrency-unmeasured`). The `a//` case with sibling prefixes, which
the source reading predicts repeats work and then falls back, was not run. An
Arrow or Parquet export mode is not offered.

## Reproduce

From the repository root, with docker and the uv environment:

```sh
docker build --target daft_install -f benchmark/build/Dockerfile \
  -t s3study-daft-0.7.26-install:local .
docker run -d --rm --name daft-obs-localstack -p 127.0.0.1:4591:4566 \
  -e SERVICES=s3 localstack/localstack:4.8.1
uv run --with boto3==1.40.76 python \
  tools/daft/receipts/observations-v0.7.26/adapter-modes/populate.py \
  http://127.0.0.1:4591 KEYS
uv run python tools/daft/receipts/observations-v0.7.26/adapter-modes/observe.py \
  s3study-daft-0.7.26-install:local http://127.0.0.1:4591 KEYS OUT-LOCAL
uv run python tools/daft/receipts/observations-v0.7.26/replay/observe_replay.py \
  s3study-daft-0.7.26-install:local KEYS OUT-REPLAY
```

The replay step also needs sudo for `nsenter` and `tcpdump`. The FourCast audit
needs a local copy of the screen fixture; its page gives the command.
