# s7cmd — running

How the subject is built, how the harness drives it, which modes have run on which version, and
how to reproduce them. Canonical tested identity lives in [`../data/tool.json`](../data/tool.json);
evidence labels and claim references are as defined in the [`mechanism.md`](mechanism.md)
preamble, and claim IDs resolve in [`../data/claims.json`](../data/claims.json).

Two subjects appear on this page. The capsule's recipe installs **s7cmd v1.11.0** (engine
s3ls-rs 1.4.3). Every committed receipt under [`../receipts/smoke/`](../receipts/smoke/), and every
s7cmd row of the `2026-09-scale-diagnostics` release, is **s7cmd v1.5.0** (engine s3ls-rs 1.0.3).
At v1.11.0 there are observations, not receipts.

## Current build (v1.11.0)

[`../build/image.json`](../build/image.json) selects the official s7cmd v1.11.0 Linux x86-64 glibc
release archive, `s7cmd-1.11.0-linux-glibc2.28-x86_64.tar.gz`, pinned by sha256
`52800cd67a511d1b80873b8d736e122c17f6ba40b907875e5d0cf8195a0477e9` — the digest GitHub records
for the release asset and the release's own `.sha256` file. [`../build/Dockerfile`](../build/Dockerfile)
and the `s7cmd_install` stage of
[`../../../benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile) both fetch it with
`ADD --checksum` and install its single member as `/usr/local/bin/s7cmd`; no Rust toolchain is
involved, so upstream's minimum Rust version (1.100.0 since s7cmd 1.10.0) does not affect the
build. Shared assembly is defined once in
[`tool-structure.md`](../../../docs/operating/tool-structure.md).

Observed on 2026-12-16 from that recipe, not through the benchmark worker
[OBS ../receipts/observations-v1.11.0/image/observation.md]:

- `s7cmd --version`: `s7cmd 1.11.0 (1cb6a67a x86_64-unknown-linux-gnu), rustc 1.100.1` — the
  release binary carries its tag commit.
- `s7cmd ls --version` is an argument error (exit 2); s7cmd 1.10.0 removed per-subcommand
  `--version` (claim `cli-surface-omits-auto-complete-shell`).
- `s7cmd ls --help` ([capture](../receipts/observations-v1.11.0/image/ls-help.txt)) carries every
  flag the adapter emits, with the same printed defaults as v1.5.0.

The full eleven-subject toolbox was not built for this retarget; only its base stage and the
`s7cmd_install` stage were.

## Adapter and harness contract

[`../adapter/command.py`](../adapter/command.py) compiles each mode to the complete argv, starting
with `/usr/local/bin/s7cmd ls`. Every mode passes `-vv --disable-color-tracing` (debug tracing to
stderr, which is where the `api_calls` count appears), `--target-region <region>`,
`--target-no-sign-request` when the case is unsigned, `--target-endpoint-url <url>
--target-force-path-style` when the case targets the replay endpoint, and
`--connect-timeout-milliseconds 15000`. Recursive modes add `--max-parallel-listings <concurrency>`
(declared as a ceiling of 64, the tool's own default) and `--max-parallel-listing-max-depth
<parallel_depth>` (default 2); `aws_max_attempts` renders `--aws-max-attempts` only when a plan
sets it.

The 15,000 ms connect timeout is inherited study setup, carried unchanged into the v1.11.0
retarget; it is not a demonstrated requirement of either version. No committed run record states
why it was chosen, so this page claims no cause. Every one of the 24 s7cmd rows in
`2026-09-scale-diagnostics` carries it in its recorded argv. It replaces the AWS SDK's default of 3.1 s, which
is the same at both subjects' behavior versions (read from the SDK crate source,
[derivation](../research/v1.11.0/report.md#dependencies-on-the-request-path)). It is a
non-default setting this subject gets and most others do not, so under the comparable-setup rule
it must be disclosed wherever an s7cmd result appears and the same knob explored for the other
tools, and a comparison that drops or keeps it must say so.

What the concurrency number means depends on the engine (claim `parallel-path-algorithm`): at
s3ls-rs 1.4.3 it is an upper bound on concurrent logical page fetches, leaf scans included; at
1.0.3, the engine behind every v1.5.0 record, it gated discovery and the start of each leaf scan
but not the leaf scans themselves. In neither case is it the achieved width. A plan row's
`concurrency` is what was asked for, not what was achieved.

The adapter refuses `concurrency` and `parallel_depth` outside 1–65,535 in every mode, including
the two sequential modes that do not render them; s3ls-rs parses both as `u16` with a minimum of 1
[SRC src/config/args/mod.rs:518-524 @ b745ccf]. It refuses `aws_max_attempts` outside
1–4,294,967,295. The upper bound is the `u32` range s3ls-rs parses; the minimum of 1 is the
adapter's own restriction, since upstream declares an unrestricted `u32` that admits 0
[SRC src/config/args/mod.rs:545-547 @ b745ccf].

`all-versions` and `bucket-list` are refused against the replay endpoint, which serves only
`ListObjectsV2`. [`../adapter/normalize.py`](../adapter/normalize.py) turns each listing mode's
stdout into the five-field contract; the TSV and JSON modes carry key, size, ETag, mtime and
storage class, the aligned mode key, size and mtime, and the `-1` modes the key alone. Counting and
normalizing share one record parser, so they accept and refuse exactly the same payloads: each
TSV row must have the mode's exact field count (five, six under `--all-versions`) and a valid
`PRE`, `DELETE` or object layout; aligned rows must keep their fixed separators; and every
contract-v2 field check (a key with a raw TAB or CR, an empty ETag, an unspellable date) applies
before a record is counted or emitted. A text-mode key that holds s7cmd's own control escape (`\x` and two lowercase hex
digits for U+0000-U+001F or U+007F) is refused as ambiguous; `recursive-json` carries such a key
losslessly. These checks were added on 2026-12-16; earlier attempts ran without them (see
[the derivation](../research/v1.11.0/report.md#the-adapter-against-the-real-binary)).

Two known `recursive-json` normalizer behaviours, both older than the v1.11.0 retarget and left
unchanged by it, are disclosed here rather than silent:

- **A fractional `Size` is rounded.** The query reads `Size` as `BIGINT`, so `{"Key":"a","Size":1.5}`
  normalizes to size `2` and `2.5` to `2` (DuckDB rounds half to even). s7cmd's JSON formatter
  writes `Size` from the entry's `u64` size [SRC src/display/json.rs:60 @ b745ccf]
  [SRC src/types/mod.rs:207 @ b745ccf], so it always emits a non-negative integer; s7cmd cannot
  produce the input this would alter.
- **Every double quote in `ETag` is removed, not just the surrounding pair.**
  `{"Key":"a","ETag":"\"ab\"cd\""}` normalizes to ETag `abcd`. The formatter writes the ETag string
  exactly as the endpoint returned it [SRC src/display/json.rs:39-42 @ b745ccf]
  [SRC src/storage/s3/mod.rs:1016 @ b745ccf]. Amazon S3 ETags are a quoted hex digest (with a
  `-N` part count for multipart objects) and carry no interior quote, so on S3 the result is the
  unquoted ETag. An S3-compatible endpoint that returned an ETag with an interior quote would get
  an altered ETag in this mode, while the TSV modes, which trim only the outer quotes
  [SRC src/display/columns.rs:137 @ b745ccf], would refuse the row at the contract's quote check.
  No endpoint this study uses is known to do that.

The Batch renderer gives every s7cmd subject a `nofile=1048576:1048576` container limit: harness
headroom for the parallel walk's sockets, not a plan axis.

## Modes at v1.11.0

Every listing mode the adapter declares was run on the v1.11.0 image against
`s3://noaa-normals-pds/normals-hourly/` (2,549 keys, anonymous) and read back through the
normalizer, in an initial pass and again after the normalizer gained its framing checks, with the
same outcomes; `bucket-list` takes no target and ran as an anonymous `ListBuckets` probe in both
passes [OBS ../receipts/observations-v1.11.0/adapter-modes/observation.md]:

| Mode | Exit | Normalized rows | Note |
| --- | ---: | ---: | --- |
| `recursive-tsv`, `recursive-tsv-nosort`, `recursive-aligned`, `recursive-json`, `recursive-one`, `recursive-one-nosort`, `all-versions` | 0 | 2,549 each | one key-set digest across all seven; `api_calls=17` |
| `max-depth` | 0 | 6 | the six common prefixes; `api_calls=1` |
| `shallow-tsv` | 0 | 6 | the same six; sequential listing |
| `bucket-list` | 1 | — | anonymous `ListBuckets` answered 307, as at v1.5.0 |

This is an observation: no attempt record, no verifier verdict, no peak memory, one prefix, and
count plus cross-mode agreement cannot detect a substituted key. It is not harness smoke either:
`tool.json` records smoke as not run and verification as not attempted for v1.11.0, and the v1.5.0
smoke history is in [Smoked modes](#smoked-modes). The same modes re-run with the stricter
normalizer gave the same counts and key sets. The prefix is too shallow to reach the leaf-scan
branch, so it says nothing about the leaf-permit fix (next section). At v1.11.0 the only runs at scale
and on the replay endpoint are the diagnostic release rows on the
[tool page](../README.md#in-the-current-release); no signed run and no
interruption has been made.

## Coverage needed to qualify the leaf-permit fix

No record this study holds exercises the s3ls-rs 1.1.0 leaf-permit change in a way that could
qualify it. Recursion depth starts at 0 at whatever prefix the run selects
[SRC src/storage/s3/mod.rs:421-428 @ bf42067] [SRC src/storage/s3/mod.rs:459-466 @ b745ccf], and
with the default fan-out depth of 2 the affected branch, `depth > 2`, first runs at depth 3
[SRC src/storage/s3/mod.rs:580-586 @ bf42067] [SRC src/storage/s3/mod.rs:628-634 @ b745ccf]. So
only keys with at least three more `/` levels below the selected prefix reach it.

- **The replay canary** ([receipt](../../../receipts/replay-canary-current-20260826/README.md)) is
  integration evidence, not coverage of this branch. Its
  [generator](../../../benchmark/fixtures/replay-canary/generate.sql) defines 2,048 keys
  `group-%02d/object-%06d.dat`: one slash per key, so the walk reaches depth 1 and the leaf branch
  is unreachable at any allowed fan-out depth. Its s7cmd row ran at configured concurrency 64;
  neither its exit nor its count tests the permit change.
- **The v1.5.0 full-root smoke**
  ([receipt](../receipts/smoke/recursive-tsv/full/receipt.md)) lists keys with up to three
  slashes, so a root walk can reach depth-3 leaves; it records 204 logical page fetches and
  count/uniqueness checks, not simultaneous request width, so it cannot qualify the change either.
- **The prefix-scoped v1.5.0 smoke runs** start below the root and leave at most two relative
  levels; the shallow runs do not recurse. The `--max-depth 1` root run (concurrency 16 on a general-purpose bucket, so
  parallel dispatch) starts at depth 0, paginates the root, and then takes the boundary branch —
  `depth + 1 >= max_depth` — which emits the root's common prefixes and returns without spawning
  a child [SRC src/storage/s3/mod.rs:679-699 @ bf42067] [SRC src/storage/s3/mod.rs:728-748 @ b745ccf].
  None reaches the leaf branch.
- **The v1.11.0 `normals-hourly/` observation** is the same case: its keys sit at most two levels
  below the prefix.

A fixture that could qualify the change must, decided and recorded before any run:

- have its **fixture manifest recorded before the run**, together with the selected start prefix
  and every flag below, so the walk's shape is fixed in advance;
- select a start prefix with **more than two further directory levels** beneath it, so the walk
  reaches depth 3, and use recursive object listing, concurrency above 1, fan-out depth explicitly
  2, and no `--max-depth`;
- hold **more independent depth-3 leaves than the configured concurrency** (more than 64 when
  testing 64), each spanning **several pages**, so leaf scans overlap long enough to matter;
- run the old and new subjects under **matched setup** (machine, endpoint, latency treatment,
  flags);
- **instrument the requests actually in flight**, counting concurrent **leaf** `ListObjectsV2`
  requests separately from discovery requests and from retries, rather than reading configured
  concurrency as achieved width; and
- verify keys and metadata as a **separate outcome**, so a width difference is not mistaken for a
  completeness one.

This list comes from earlier source research on this subject (PR #33) and is a set of future
requirements: no such fixture has been generated, built or run.

## Groundwork build (v1.5.0)

**No upstream container-image channel was found.** No image is referenced in the README, release
assets, or on Docker Hub (404 checked) [DOC s7cmd README §Installation]. **GitHub Packages/GHCR
could not be enumerated** — the API returned 403 for missing `read:packages`, and anonymous GHCR
token acquisition was denied — so this channel check is **incomplete**, not a confirmed "no image
published anywhere" (claim `no-container-image-found-check-incomplete`). It was not re-checked at
v1.11.0, whose recipe uses the release archive.

The image behind every groundwork receipt was built from **upstream's own `Dockerfile` at
`d589df7ce691edbede05fc9a691ab1787cdb6b9e`** (tag `v1.5.0`):

- Multi-stage build: `rust:1-trixie` builder runs `cargo build --release` (fat LTO,
  `codegen-units=1`, `strip=symbols`) -> `debian:trixie-slim` runtime with `ca-certificates`;
  non-root `s7cmd` user; `ENTRYPOINT ["/usr/local/bin/s7cmd"]` [SRC Dockerfile:1-18 @ d589df7].
- Build command (in the pinned checkout): `docker build -t s7cmd:groundwork-v1.5.0 .`
- Built image digest (local, never pushed):
  `sha256:07091182512e74cde4bb897a97b1fc9a586757560c5008ae8c701d7fdb6974da`, arch **arm64**.
  Referenced to the harness wrapper as `s7cmd@sha256:0709…da`.
- In-image version: `s7cmd 1.5.0 (aarch64-unknown-linux-gnu), rustc 1.97.1`
  [RUN receipts/smoke/_build/help-and-version.txt]. The `--version` git-hash field is blank because
  upstream's `.dockerignore` excludes `.git/` (claim `builds-from-own-dockerfile`).
- Live `ls --help` matched the s3ls-rs option set except `--auto-complete-shell`, which s7cmd hides
  on every subcommand [RUN receipts/smoke/_build/help-and-version.txt].

The 2026-09 release ran the v1.5.0 release archive (`34ecf3a7…`) through the toolbox, not this
source-built image.

## Smoked modes

All 12 mode/scope receipts below are **v1.5.0** runs, committed under
[`../receipts/smoke/`](../receipts/smoke/), plus `_build/` (version + help capture) and
`_capability/bucket-list` (a probe, not a listing mode). Bucket `noaa-normals-pds` (us-east-1),
manifest snapshot 2026-07-17 (sha256 `c78a…2adb`, 148,917 keys). Every run **anonymous**
(`--target-no-sign-request`, credential-starved wrapper mode, `auth=anonymous` enforced). Image
`s7cmd@sha256:0709…da`, arch arm64 native. Every recursive receipt below ran at
`--max-parallel-listings 16`, which the capsule pinned in argv at the time; non-recursive modes are
sequential by construction regardless of the flag. All verifier verdicts **PASS** (claim
`smoke-modes-all-pass`, `confirmed`). None was re-run at v1.11.0.

| Mode | Scope | Invocation (argv appended to the image entrypoint) | Exit | Wall (s) | api_calls | Receipt |
| --- | --- | --- | --- | --- | --- | --- |
| recursive-tsv | full (148,917 keys) | `ls -r -vv --disable-color-tracing --tsv --show-storage-class --show-etag --max-parallel-listings 16 --target-no-sign-request --target-region us-east-1 s3://noaa-normals-pds/` | 0 | 2.627 | 204 | `receipts/smoke/recursive-tsv/full` |
| recursive-tsv | `normals-monthly/1991-2020/` (15,625) | same flags, scoped `TARGET` | 0 | 1.928 | 19 | `receipts/smoke/recursive-tsv/normals-monthly-1991-2020` |
| recursive-tsv | `normals-annualseasonal/1981-2010/access/` (9,839) | same flags, scoped `TARGET` | 0 | 1.138 | 10 | `receipts/smoke/recursive-tsv/normals-annualseasonal-1981-2010-access` |
| recursive-tsv | `normals-hourly/` (2,549) | same flags, scoped `TARGET` | 0 | 0.495 | 17 | `receipts/smoke/recursive-tsv/normals-hourly` |
| recursive-tsv-nosort | `normals-hourly/` (2,549) *(tunable)* | adds `--no-sort` | 0 | 0.579 | 17 | `receipts/smoke/recursive-tsv-nosort/normals-hourly` |
| recursive-aligned | `normals-hourly/` (2,549) | drops `--tsv`/`--show-*` (default aligned formatter) | 0 | 0.458 | 17 | `receipts/smoke/recursive-aligned/normals-hourly` |
| recursive-json | `normals-hourly/` (2,549) | `--json` in place of `--tsv` | 0 | 0.518 | 17 | `receipts/smoke/recursive-json/normals-hourly` |
| recursive-one | `normals-hourly/` (2,549) | `-1` in place of `--tsv` | 0 | 0.489 | 17 | `receipts/smoke/recursive-one/normals-hourly` |
| all-versions | `normals-hourly/` (2,549) | adds `--all-versions` (switches API to `ListObjectVersions`) | 0 | 0.990 | 17 | `receipts/smoke/all-versions/normals-hourly` |
| max-depth | root, `--max-depth 1` (5 = 4 PRE + `index.html`) | `-r --max-depth 1 ...` | 0 | 0.182 | 1 | `receipts/smoke/max-depth/root` |
| shallow-tsv | root, delimiter `/` (5 = 4 PRE + `index.html`) | *(no `-r`)*: `ls -vv --disable-color-tracing --tsv --show-storage-class --show-etag --target-no-sign-request --target-region us-east-1 s3://noaa-normals-pds/` | 0 | 0.174 | 1 | `receipts/smoke/shallow-tsv/root` |
| shallow-tsv | `normals-hourly/`, delimiter `/` (6 PRE) | same, scoped `TARGET` | 0 | 0.177 | 1 | `receipts/smoke/shallow-tsv/normals-hourly` |
| _capability_ bucket-list | no target -> `ListBuckets` | `ls -vv --disable-color-tracing --target-no-sign-request --target-region us-east-1` | 1 | 0.194 | — | `receipts/smoke/_capability/bucket-list` |

The "scoped `TARGET`" wording describes the wrapper of the time; s3ls-rs 1.2.0 and later no longer
read a `TARGET` environment variable, and the current adapter always passes the target in argv.

**Capability finding.** `s7cmd ls` with no target calls `ListBuckets`; anonymously S3 returns a
**307 redirect** and the tool exits **1** (`Failed to list buckets`)
[RUN ../receipts/smoke/_capability/bucket-list]. Under `CREDS=none` this mode is **blocked, not
skipped** (claim `bucket-listing-blocked-anonymously`). The v1.11.0 observation got the same.

**Edge-case fidelity checks deferred.** Unicode/URL-special keys, directory markers, and
multipart-ETag fixtures were **not** exercised — `EDGE_BUCKET=none` for this pass. The bucket's
keys are plain ASCII, so control-character escaping and byte-fidelity paths were not stressed. See
[`mechanism.md`](mechanism.md#all-versions-output-contract) for the related versioned-bucket gap.

## Reproduction

New attempts use the self-contained toolbox and campaign worker documented in
[`benchmark/README.md`](../../../benchmark/README.md); `<mode>` is one of `recursive-tsv`,
`recursive-tsv-nosort`, `recursive-aligned`, `recursive-json`, `recursive-one`,
`recursive-one-nosort`, `all-versions`, `max-depth`, `shallow-tsv`, `bucket-list`, and
`adapter/command.py` gives each mode's exact flags. The committed receipts are immutable
wrapper-era evidence of v1.5.0 and each keeps its exact original invocation; a rerun adds a new
record rather than editing one. To rebuild the groundwork image, check out `s7cmd` at
`d589df7ce691edbede05fc9a691ab1787cdb6b9e` and run `docker build -t s7cmd:groundwork-v1.5.0 .`.

## Architecture matrix

| Distribution channel | amd64 | arm64 | Source |
| --- | --- | --- | --- |
| Upstream container image | — | — | none found in README/releases/Docker Hub at v1.5.0; GHCR unverifiable (403 / anonymous token denied); not re-checked [DOC] |
| Prebuilt binaries (GitHub Releases) | yes (glibc + musl) — **the v1.11.0 recipe installs the glibc 2.28 archive** | yes (glibc + musl) | [DOC s7cmd v1.11.0 release assets] |
| Source build | yes | yes (**the v1.5.0 groundwork image, built and smoked natively on arm64**) | [RUN] |

The study's toolbox is amd64; the groundwork smoke ran natively on an arm64 host, so its receipts
and the release rows differ in architecture as well as in build channel.
