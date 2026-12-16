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

The fixed connect timeout is harness headroom, not a tuning axis: two 2-vCPU, 64-wide runs lost
their whole listing to a connect timeout of about 3.1 s, which no retry covered (recorded in the
adapter's comment). 3.1 s is the AWS SDK's default connect timeout at both subjects' behavior
versions, read from the SDK crate source
([derivation](../research/v1.11.0/report.md#dependencies-on-the-request-path)).

What the concurrency number means depends on the engine (claim `parallel-path-algorithm`): at
s3ls-rs 1.4.3 it bounds every list request in flight; at 1.0.3, the engine behind every v1.5.0
record, it bounded discovery but not the leaf scans. A plan row's `concurrency` is what was asked
for, not what was achieved.

`all-versions` and `bucket-list` are refused against the replay endpoint, which serves only
`ListObjectsV2`. [`../adapter/normalize.py`](../adapter/normalize.py) turns each listing mode's
stdout into the five-field contract; the TSV and JSON modes carry key, size, ETag, mtime and
storage class, the aligned mode key, size and mtime, and the `-1` modes the key alone.

The Batch renderer gives every s7cmd subject a `nofile=1048576:1048576` container limit: harness
headroom for the parallel walk's sockets, not a plan axis.

## Modes at v1.11.0

Every mode the adapter declares was run once on the v1.11.0 image against
`s3://noaa-normals-pds/normals-hourly/` (2,549 keys, anonymous) and read back through the
normalizer [OBS ../receipts/observations-v1.11.0/adapter-modes/observation.md]:

| Mode | Exit | Normalized rows | Note |
| --- | ---: | ---: | --- |
| `recursive-tsv`, `recursive-tsv-nosort`, `recursive-aligned`, `recursive-json`, `recursive-one`, `recursive-one-nosort`, `all-versions` | 0 | 2,549 each | one key-set digest across all seven; `api_calls=17` |
| `max-depth` | 0 | 6 | the six common prefixes; `api_calls=1` |
| `shallow-tsv` | 0 | 6 | the same six; sequential listing |
| `bucket-list` | 1 | — | anonymous `ListBuckets` answered 307, as at v1.5.0 |

This is an observation: no attempt record, no verifier verdict, one prefix, and count plus
cross-mode agreement cannot detect a substituted key, and it is not harness smoke: `tool.json`
records smoke as not run and verification as not attempted for v1.11.0, and the v1.5.0 smoke
history is in [Smoked modes](#smoked-modes). Nothing at scale, no signed run, no replay-endpoint run and no interruption
has been made at v1.11.0.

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
  non-root `s7cmd` user; `ENTRYPOINT ["/usr/local/bin/s7cmd"]` [SRC s7cmd Dockerfile @ d589df7].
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
