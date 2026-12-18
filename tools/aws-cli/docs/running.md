# aws-cli — running

How to reproduce the environment used for this tool page, every mode we tried
with its invocation, and how to
re-run any receipt or the fan-out union from scratch. Current subject: aws-cli
**2.44.1** (canonical identity in [`data/tool.json`](../data/tool.json)).
Groundwork pass: 2026-07-17, aws-cli **2.36.1**, bucket `noaa-normals-pds`,
all anonymous; every receipt under `receipts/smoke/` and every row of the
`2026-09-scale-diagnostics` release ran 2.36.1.

## Comparative image (not run evidence)

[image.json](../build/image.json) selects the official AWS CLI 2.44.1 Linux
x86-64 installer archive,
`awscli-exe-linux-x86_64-2.44.1.zip`, pinned by sha256
`d0117b7eb21882a67ff52e43dcf0a3c8f15153a1142a8b9756219501ec9be702`; its
detached signature was verified against the AWS CLI Team key when the pin was
taken ([`research/2.44.1/report.md`](../research/2.44.1/report.md#freezing-the-subject)).
The 2.36.1 archive (sha256 `6b36b859…`) was selected from 2026-08-10 until the
2.44.1 retarget on 2026-12-16 and was the selection when the `2026-09-scale-diagnostics` rows ran. Shared
assembly is defined once in [tool-structure.md](../../../docs/operating/tool-structure.md).
Historical receipts below continue to describe the images and artifacts they name.

## 2.44.1 retarget checks (observations, not receipts)

When the pin moved to 2.44.1, both versions were built locally from
`build/Dockerfile` on the toolbox's runtime base and exercised side by side;
the full record is
[`receipts/observations-2.44.1/observation.md`](../receipts/observations-2.44.1/observation.md).

- **Installed help.** The option sets of `s3 ls`, `s3api list-objects-v2`,
  `list-objects`, `list-object-versions` and the global options are identical
  across the two versions apart from one new global `--help` flag, so every
  flag `adapter/command.py` emits still exists and the adapter is unchanged.
  The study image cannot show that help itself: it has no groff or mandoc, so
  `aws help`, and from 2.44.1 also `aws --help`, exits 255 with
  `Could not find executable named "groff or mandoc"` (at 2.36.1 `--help` was
  a usage error, exit 252). The captures came from the toolbox's
  `aws_cli_install` stage with `mandoc` added in a throwaway container; diff the
  adapter's flags at the next retarget the same way, and probe the study image
  with `aws --version`
  ([`help-flag.txt`](../receipts/observations-2.44.1/build/help-flag.txt)).
- **Adapter round-trip.** Every mode in the table below was compiled by
  `adapter/command.py` for `noaa-normals-pds/normals-hourly/`, run on each
  image, and read back through `adapter/normalize.py`. All exited 0; the
  recursive modes returned the registered 2,549 keys; normalised digests were
  identical across versions, and raw output differed only in
  `s3api-v2-yamlstream`'s server-issued continuation tokens (compared line by
  line in `receipts/observations-2.44.1/adapter-modes/yamlstream-raw.diff`).
  No verifier ran.
- **Retry probe.** A local stand-in answering HTTP 500, an empty 429, or a
  truncated 200 — results in
  [`mechanism.md`](mechanism.md#retries-and-timeouts).

## Install / image (groundwork, 2.36.1)

**Image chosen for the 2026-07-17 groundwork: the official upstream image**, pinned by digest —
`amazon/aws-cli:2.36.1` @
`sha256:406ca32d31e640a56e8d52921b40528cc64bfa59ec9cb4ee1456db6746cb7292`.
This is what AWS publishes and what users commonly run, so no self-authored
Dockerfile is needed. The image entrypoint is `/usr/local/bin/aws`
`[RUN docker inspect]`, so every invocation below (and every `command.py` argv)
starts at the subcommand (`s3api` / `s3`), not the `aws` binary name.

In-container version confirmed:
`aws-cli/2.36.1 Python/3.14.6 Linux/6.17.0-1020-gcp docker/aarch64.amzn.2023`
`[RUN receipts/smoke/_build/version-help.md]`.

**Note on co-identity.** This same tool is also the study's pinned harness
client (`amazon/aws-cli@sha256:eb85b2c7…`, version 2.36.0, one patch older
than the 2.36.1 smoked here; the capsule's move to 2.44.1 did not change that
pin). aws-cli's own manifest/pre-flight listings are
what every other tool in this study gets checked against — see
`research/report.md` § Notable findings for the bias this creates.

Outside a container, aws-cli is already installed on most boxes; otherwise
`pip install awscli` (v1) or the official v2 installer.

## Modes smoked, with invocation

All commands below add `--no-sign-request` (anonymous) and `--region
us-east-1`; `<bucket>` is `noaa-normals-pds`, `<prefix>` per row. The
mode-name column matches `tools/aws-cli/adapter/command.py` and `run.meta`'s `mode=`
field.

| Mode | Invocation (inside the container) | Scope smoked | Receipt |
| --- | --- | --- | --- |
| `s3api-v2-text` | `s3api list-objects-v2 --bucket <bucket> --region us-east-1 --no-sign-request [--prefix <prefix>] --query 'Contents[].[Key,Size,ETag,LastModified,StorageClass]' --output text` | full bucket (148,917) + 3 named prefixes | `receipts/smoke/s3api-v2-text/`, `-hourly/`, `-monthly1991/`, `-annualaccess/` |
| `s3api-v2-json` | same, `--output json` | prefix `normals-hourly/` (2,549) | `receipts/smoke/s3api-v2-json-hourly/` |
| `s3api-v2-yamlstream` | same, `--output yaml-stream` | prefix `normals-hourly/` (2,549) | `receipts/smoke/s3api-v2-yamlstream-hourly/` |
| `s3api-v1-text` | `s3api list-objects --bucket <bucket> --region us-east-1 --no-sign-request --prefix <prefix> --query 'Contents[].[Key,Size,ETag,LastModified,StorageClass]' --output text` (legacy V1, Marker pagination) | prefix `normals-hourly/` (2,549) | `receipts/smoke/s3api-v1-text-hourly/` |
| `s3api-versions-text` | `s3api list-object-versions --bucket <bucket> --region us-east-1 --no-sign-request --prefix <prefix> --query 'Versions[].[Key,Size,ETag,LastModified,StorageClass]' --output text` | prefix `normals-hourly/` (2,549) | `receipts/smoke/s3api-versions-text-hourly/` |
| `s3-ls-recursive` | `s3 ls s3://<bucket>/ --recursive --region us-east-1 --no-sign-request` | full bucket (148,917) | `receipts/smoke/s3-ls-recursive/` |
| `s3-ls-delimiter` | `s3 ls s3://<bucket>/ --region us-east-1 --no-sign-request` (no `--recursive`) | delimiter, root (5 entries) | `receipts/smoke/s3-ls-delimiter/` |
| `s3api-v2-delimiter` | `s3api list-objects-v2 --bucket <bucket> --region us-east-1 --no-sign-request --delimiter / --output json` | delimiter, root (5 entries) | `receipts/smoke/s3api-v2-delimiter/` |
| `s3api-v2-remainder` | `s3api list-objects-v2 --bucket <bucket> --region us-east-1 --no-sign-request --delimiter / --query 'Contents[].[Key,Size,ETag,LastModified,StorageClass]' --output text` (Contents-only root run, used as the fan-out remainder shard) | root orphan key `index.html` (1) | `receipts/smoke/fanout/remainder/` |

Each mode's exact current argv-building logic lives in `adapter/command.py`. It
exports a typed complete-argv builder and never runs the subject itself.

## Receipt provenance and new attempts

The committed groundwork receipts are immutable wrapper-era evidence; their
embedded invocations record the original procedure. New AWS CLI attempts use
the self-contained toolbox and campaign worker documented in
[`benchmark/README.md`](../../../benchmark/README.md), with capsule-owned build
and adapter inputs from this directory.

Every receipt above was produced by the retired shared wrapper, never by running
aws-cli directly on the host (methodology § Run records (receipts)). The receipt
records the image digest, logical scope, exact invocation, timeout, lifecycle,
and cgroup observations. Output is checked against the registered smoke-bucket
manifest (`docs/smoke-bucket.md`) by `s3-listing-study verify` via
`tools/aws-cli/adapter/normalize.py`, which projects each mode's raw output into the
common `key\tsize\tetag\tmtime\tstorage_class` shape the verifier compares.
Do not edit `adapter/normalize.py`; it's an immutable input to this consolidation.

## Fan-out union procedure

aws-cli has no built-in parallel listing; "fan-out" is the caller manually
running N disjoint-prefix invocations and unioning the results. What was
actually run, 2026-07-17:

1. Four prefix shards, each a normal `s3api-v2-text` mode run scoped to one
   top-level prefix: `normals-monthly/` (48,796 keys),
   `normals-daily/` (48,787), `normals-annualseasonal/` (48,784), and
   `normals-hourly/` (2,549 — the same receipt as the `s3api-v2-text-hourly`
   scoped run above, reused as a shard).
2. One **remainder** shard for keys outside every top-level prefix: the
   `s3api-v2-remainder` mode above, a delimiter-`/` root run projecting only
   `Contents` (not `CommonPrefixes`), returning exactly the orphan key
   `index.html`.
3. Shards were run **serially** here (each invocation's own listing
   concurrency is 1 regardless; aws-cli has no internal listing concurrency
   to bound, so the study's `CONCURRENCY_CAP=4` was never approached).
4. `s3-listing-study verify --scope union` merges the shard outputs,
   checks for cross-shard duplicates, and confirms the union against the
   manifest: 148,917 distinct, 0 duplicates, 0 missing, 0 extra, structurally
   complete. Result: `receipts/smoke/fanout/union/union-verify.md`; per-shard
   receipts: `receipts/smoke/fanout/{shard-monthly,shard-daily,shard-annualseasonal,remainder}/`
   (the `normals-hourly/` shard reuses `s3api-v2-text-hourly/`).

Historical procedure: each shard used the wrapper-era evidence contract with
the shard's prefix (or the delimiter flags for the remainder), then invoked
`s3-listing-study verify --scope union` pointed at the shard receipt
directories — see `receipts/smoke/fanout/union/union-verify.md` for the
exact shard list it was pointed at.

## Capability probes (not wrapper-measured modes)

Two probes exist outside the mode table above because their invocations are
either non-repeatable by `command.py` (a dynamic resume token) or diagnostic
rather than a listing mode (`--debug`). Both are documented in full,
including the exact `docker run` invocation, under
`receipts/smoke/_capability/`:

- **`--debug` request-behavior probe** (`_capability/README.md`) — one
  `s3api list-objects-v2` invocation against `normals-hourly/` with `--debug`
  added, to observe request count, threading, and continuation-token
  chaining directly off the wire log. Scope: this is one invocation, not an
  exhaustive per-flag or per-surface sweep — see
  [`mechanism.md`](mechanism.md#concurrency--serial-listing-supported-by-source-and-one-probe).
- **Resume round-trip probe** (`_capability/resume-README.md`) — two
  invocations: `--max-items 1000` against `normals-hourly/` (emits a
  `NextToken`), then `--starting-token <that token>` to resume. This is
  deliberate chunked continuation, not a kill-and-resume crash test — no
  process was killed in producing this receipt.

## Reproduction reference

- Anonymous access: add `--no-sign-request` to any command above; it's a
  global flag, applies to both `s3` and `s3api`.
- Region: `--region us-east-1` (the bucket's region); otherwise falls back to
  config/env like any aws-cli invocation.
- Manifest / registry for verification: `docs/smoke-bucket.md` (bucket
  identity, region, manifest path + sha256, measured shape).
- Full receipt index and source-first report: see
  [`../README.md`](../README.md) and [`../research/report.md`](../research/report.md);
  the 2.44.1 delta is [`../research/2.44.1/report.md`](../research/2.44.1/report.md).
