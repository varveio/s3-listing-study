# s3-fast-list at upstream `f36fe97` — retarget record

Subject: `aws-samples/s3-fast-list` at commit
`f36fe97194cfb3cdf9a108ec237679ef257fcaa3` (short `f36fe97`), the head of upstream `main` on
2026-12-16. Previous subject: the study's fork `sagiba/s3-fast-list` at checkout `6c72f59`, two
commits on upstream base `b11e385`, whose derivation is [`../report.md`](../report.md). This record
describes how the capsule moved from the fork to unmodified upstream and what bounds that move. It
was written from the frozen upstream source before the existing capsule pages were reread; the
identity facts it cites are recorded verbatim in
[`../../receipts/observations-f36fe97/subject.txt`](../../receipts/observations-f36fe97/subject.txt).

## What "version" means for this tool

Upstream publishes no release. `git ls-remote` on the upstream repository shows `main`, `HEAD` and
pull-request refs, and no tag; the GitHub releases list is empty; there is no published binary or
container image. The workspace crates carry `version = "1.1.0"` for the lister
[SRC s3-fast-list/Cargo.toml:3 @ f36fe97] and `version = "1.2.0"` for `ks-tool`
[SRC ks-tool/Cargo.toml:3 @ f36fe97], and neither changed in the commits below, so the version
string does not distinguish the fork build from the upstream one. The only identity that separates
one buildable state from another is the git commit. The capsule therefore pins the subject by
commit, and records `1.1.0` beside it as the binary's self-reported label (`--version` prints
`s3-fast-list 1.1.0` on the local `f36fe97` build). Until this move the capsule recorded the same
`1.1.0` from a groundwork receipt, the fork commit `6c72f59` as the revision, and `b11e385` as the
upstream base.

## What changed upstream

The study built a fork because upstream had no way to list a public bucket without credentials. The
fork added a `--no-sign-request` option in two commits, `8ccae03` (code) and `6c72f59` (README),
written for this study by its maintainer and offered upstream as pull request #7. Upstream merged
it on 2026-09-21 by rebase. The pull request's head ref is the fork's `6c72f59`; the rebase
produced `b6e8b77` from `8ccae03` and `f36fe97` from `6c72f59`, on the same parent `b11e385`. Both
upstream commits keep the fork commits' author and author date (2026-07-17); only the committer
and commit date changed. Upstream `main` has not moved since.

The decisive fact is a tree comparison, not a reading:

| commit | role | git tree |
| --- | --- | --- |
| `6c72f59` | fork, groundwork subject | `66054191651f075c3c748d387f49c36f305b8850` |
| `f36fe97` | upstream, current subject | `66054191651f075c3c748d387f49c36f305b8850` |
| `8ccae03` | fork, code commit | `75ff2c52dfdd3b665b5e91a39acca439c42ca272` |
| `b6e8b77` | upstream, code commit | `75ff2c52dfdd3b665b5e91a39acca439c42ca272` |

A reader can re-run the proof in any clone that holds both commits. The fork branch that carried
`6c72f59` has since been deleted, but upstream still serves the commit as the pull request's head:

```sh
git clone https://github.com/aws-samples/s3-fast-list.git && cd s3-fast-list
git fetch origin refs/pull/7/head:refs/remotes/origin/pr7
git rev-parse 6c72f59^{tree} f36fe97^{tree}      # the same hash twice
git diff --stat 6c72f59 f36fe97                   # prints nothing
git range-diff b11e385..6c72f59 b11e385..f36fe97  # 1: 8ccae03 = 1: b6e8b77, 2: 6c72f59 = 2: f36fe97
```

The two GitHub source archives agree as well: unpacked with `--strip-components=1`, the
`f36fe97` and `6c72f59` archives compare equal file for file. Their bytes differ
(`b7f02c41…99cc2` and `43bebce8…bb6a0`) only because each archive's top-level directory names its
commit.

From the base, `git diff --stat b11e385 f36fe97` touches five files, 51 insertions and 11
deletions: `README.md`, `ks-tool/src/main.rs`, `ks-tool/src/utils.rs`, `s3-fast-list/src/core.rs`
and `s3-fast-list/src/main.rs`. That is exactly the fork's patch; nothing else in the listing path
(key-space hints, the range and worker logic, pagination, retries, output) differs between the old
pinned revision and the new one.

## Bounded delta of size zero, and why

[`tool-onboarding.md`](../../../../docs/operating/tool-onboarding.md) § Re-deriving asks for a
blind re-derivation when the subject changes, because editing the pages in place inherits whatever
they got wrong. That rule protects against an engine that moved. Here no file moved: every file the
capsule's source anchors cite is byte-identical at the two commits, so a re-derivation would read
the same lines and could only reproduce or correct the original reading — which is a review of the
old derivation, not a consequence of the version change. The move is therefore bounded
mechanically:

- **Source anchors.** Every `tested-variant` anchor in
  [`../../data/claims.json`](../../data/claims.json) was re-pointed from fork `6c72f59` to upstream
  `f36fe97` with the same line ranges, and the anchor checker verified all of them against a
  checkout at `f36fe97`. The inline source labels in
  [`../../docs/mechanism.md`](../../docs/mechanism.md) moved the same way.
- **Identity.** The tested repository becomes upstream, the fork caveat leaves current prose, and the
  anonymous-access option is described as upstream's own.
- **Build.** Only the archive the recipe fetches changes (below).

**The limit of this bound.** Nothing was re-read. Any claim that was wrong at `6c72f59` is still
wrong at `f36fe97`, and the move adds no assurance about the mechanism claims beyond what the
2026-07-17 derivation and review already gave them. It also does not sweep the tree for behaviour
the original question set never asked about; there is no new behaviour to find, since the tree is
the same.

## The anonymous-access mechanism at `f36fe97`

Because the trees are identical, the fork's and upstream's anonymous-access paths are not two
equivalent implementations but one. What it does:

- The lister takes a global `--no-sign-request` flag
  [SRC s3-fast-list/src/main.rs:56-58 @ f36fe97], copies it into `opt_no_sign_request`
  [SRC s3-fast-list/src/main.rs:149-150 @ f36fe97], and passes it to every `S3TaskContext` it
  builds: the single client of `list`, and both the source and target clients of `diff`
  [SRC s3-fast-list/src/main.rs:267-270,286-290 @ f36fe97].
- `S3TaskContext::new` takes the flag as a parameter
  [SRC s3-fast-list/src/core.rs:643-646 @ f36fe97] and, when it is set, calls `no_credentials()` on
  the `aws_config` loader before that loader is resolved
  [SRC s3-fast-list/src/core.rs:661-664 @ f36fe97]. The retry and timeout configuration are set on
  the same loader beforehand and are unaffected [SRC s3-fast-list/src/core.rs:649-659 @ f36fe97].
  With no credentials provider the SDK resolves no credential and sends requests unsigned. Request
  shape, pagination and everything after client construction are untouched.
- Region resolution is unchanged by the flag. The shared config is loaded first, and an explicit
  `--region` is then applied to the S3 client builder; without one, the SDK's environment and profile
  chain decides as before [SRC s3-fast-list/src/core.rs:666-680 @ f36fe97]. Upstream's README
  therefore recommends passing `--region` with the flag, since an unsigned run usually has neither
  [SRC README.md:89-97 @ f36fe97]. The study's adapter always passes `--region`.
- `ks-tool inventory` takes its own `--no-sign-request`, a subcommand flag rather than a global
  one [SRC ks-tool/src/main.rs:52-54,68-69 @ f36fe97], and applies the same `no_credentials()`
  call to the one client that reads the manifest and every inventory file it references
  [SRC ks-tool/src/utils.rs:225-238 @ f36fe97]; inventory still requires an explicit region.
  `ks-tool split` reads a local file and issues no request.
- With the flag absent, both loaders are built exactly as at `b11e385`; the patch only inserts the
  conditional.

None of this is a runtime statement. Whether the unsigned path lists a given bucket is settled only
by a run record; the groundwork receipts settle it for the fork build, and the one `f36fe97`
listing is an observation (below).

## Build

Upstream still commits no `Cargo.lock`: `git ls-tree -r --name-only f36fe97` lists 24 files and no
lockfile, and its own `Dockerfile` (`rust:1.86-slim`, no lockfile) is unchanged by the two commits.
The reason the capsule carries a committed lockfile and builds with `--locked` therefore still
holds; without it, `cargo build` floats to whatever the registry offers on the day. The recipe's
only change is the checksum-pinned archive: upstream `f36fe97` (`b7f02c41…99cc2`) in place of the
fork's `6c72f59` (`43bebce8…bb6a0`), in both the capsule's
[`../../build/Dockerfile`](../../build/Dockerfile) and the toolbox recipe. The builder image digest
and the lockfile are unchanged.

On 2026-12-16 the toolbox's `s3_fast_list_build` stage built from this recipe on an amd64 host,
compiled both crates under `--locked`, and exited 0; the binaries report `s3-fast-list 1.1.0` and
`ks-tool 1.2.0`, and their help lists every flag the adapter emits with the same spellings. One
unsigned listing of `noaa-normals-pds/normals-hourly/` through the adapter's `list` argv exited 0
and normalized to 2,549 rows with 2,549 distinct keys. These are observations, not receipts — no
attempt record and no verifier verdict — and are recorded in
[`../../receipts/observations-f36fe97/`](../../receipts/observations-f36fe97/). The final toolbox
stage was not built, and no hinted, `ks-split`, `diff` or `inventory` mode was run on this build.

## Receipts stay bound to the fork

Every receipt under [`../../receipts/smoke/`](../../receipts/smoke/) was produced by a build of the
fork at `6c72f59`, and the `2026-09-scale-diagnostics` release rows were produced by a toolbox whose
recipe pinned the same fork archive. They stay byte-identical and bound to `6c72f59`: they name the
fork, and the fork is what ran. The claims that cite them keep their status and now say which build
they were taken on. Identical source does not by itself make a fork-era receipt a receipt of an
`f36fe97` build — the build environment, toolchain image and resolved dependencies are separate
inputs — so whether those receipts also count for the upstream subject is the owner's decision.
This record does not make it.
