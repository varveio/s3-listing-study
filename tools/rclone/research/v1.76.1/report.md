# rclone v1.76.1 — release-delta record

Subject: rclone **v1.76.1**, git tag `v1.76.1` (annotated), commit
`90b51bb9bccc1df9ab0edb9524b30345315ab00b` (short `90b51bb9b`), released 2026-12-09 and marked
*Latest* on the upstream release page on 2026-12-16. Previous subject: v1.74.4, commit
`5bc93a2a7ab0ebd0a11352bc4968eabeffb18027` (short `5bc93a2a7`), whose derivation is
[`../report.md`](../report.md). Two minor release lines lie between them (v1.75.0 to v1.75.2,
v1.76.0). This record describes how the capsule was moved from v1.74.4 to v1.76.1 and what bounds
that move.

Inline `[SRC path:lines @ sha]` labels cite the frozen upstream tree at the commit named in the
label.

## Method: a bounded delta of the listing path, written before the capsule was reread

[`tool-onboarding.md`](../../../../docs/operating/tool-onboarding.md) § Re-deriving asks for a
blind re-derivation when the subject moves. The derivation below was made from the two frozen
trees and their diff before the capsule's current pages and ledger were opened; only `adapter/`
and `build/` were read first, to know which code paths the study's argv reach.

It is a **bounded delta, not a full re-derivation**. The whole tree moved a long way
(`git diff --stat 5bc93a2a7..90b51bb9b`: 940 files), but almost all of it is other backends,
`serve`, `vfs`, `rc`, docs and tests. The listing path the study's modes reach was diffed file by
file:

| Area | Files | What changed |
| --- | --- | --- |
| S3 request issuance and pagination | `backend/s3/s3.go` | `list`, `listDir`, `List`, `ListP`, `ListR`, `itemToDirEntry` and the `v1List`/`v2List` wrappers are byte-identical apart from one `errors.As` → `errors.AsType` rewrite in the XML-error retry [SRC backend/s3/s3.go:2525-2526 @ 90b51bb9b]. Only the `--s3-versions` lister changed. |
| Walk / ListR | `fs/walk/walk.go` | entry confinement added to `listR` and `walkRDirTree`; context cancellation added to the directory walker; `walkRDirTree` directory synthesis rewritten. |
| Directory sort and filter | `fs/list/list.go`, `fs/list/sorter.go` | new `RemoteEscapesRoot`/`RemoveEscaping`, called from `filterDir`; an ext-sort error is no longer lost at the end of a listing. Otherwise logging context only. |
| Output commands | `fs/operations/lsjson.go`, `cmd/lsf/lsf.go`, `cmd/ls/lshelp/lshelp.go` | `ListJSON` unchanged; `StatJSON` (`--stat` only) gained a `ListP` probe; help text added. |
| Name decoding | `lib/encoder/encoder.go` | `Decode` of a trailing escaped space, period or control character; the S3 default mask sets none of those flags. |
| HTTP transport | `fs/fshttp/http.go`, `fs/fshttp/fault.go`, `fs/dump.go` | HTTPS→HTTP redirect refusal, `--dump errors`, `--dump trace`, a test fault-injection hook. |
| Retry classification | `fs/fserrors/` | `ENETDOWN`, `ENETUNREACH` and `http2: server sent GOAWAY` now count as retriable. |
| Dependencies | `go.mod` | AWS SDK for Go v2 `v1.41.5` → `v1.47.3`, `service/s3` `v1.99.0` → `v1.114.3`, `smithy-go` `v1.24.3` → `v1.28.5` [SRC go.mod:27,31,33 @ 90b51bb9b]; `lanrat/extsort` `v1.4.2` → `v1.5.0` [SRC go.mod:60 @ 90b51bb9b]; `golang.org/x/net` `v0.55.0` → `v0.62.0` [SRC go.mod:101 @ 90b51bb9b]; Go toolchain `go1.26.5` → `go1.27.5` (self-reported, below). |

`lib/pacer`, `fs/dirtree` and `cmd/lsjson` are unchanged. That diff is small and reviewable, so a
bounded delta is the right tool: nothing in **rclone's own code** changes how a page is
requested, how pages are chained, or how wide the walk fans out.

What this bound does **not** cover is dependency behaviour, and every "unchanged" below means
rclone-owned request construction and pagination only:

- The AWS SDK and `smithy-go` moves (fifteen `service/s3` minor versions) were not read. They own
  request serialisation and signing, XML deserialisation of each page, and the SDK retryer that
  rclone configures with `RetryMaxAttempts = --low-level-retries`
  [SRC backend/s3/s3.go:1567-1568 @ 90b51bb9b]. A change there could alter what a page request
  looks like, how a response is decoded, or how a failure is retried, without any rclone diff.
- `golang.org/x/net` and the Go 1.26 → 1.27 runtime own HTTP/2 and connection handling; not read.
- `lanrat/extsort` changed substantively between v1.4.2 and v1.5.0 (upstream's compare lists 28
  commits: sort-pipeline correctness fixes, chunks grown rather than preallocated, a binary record
  codec, batched merges); its code was not read. It is reached only through `list.DirSortedFn`
  [SRC fs/list/list.go:97-102 @ 90b51bb9b], which `march` calls (sync, copy, check)
  [SRC fs/march/march.go:139 @ 90b51bb9b]; the `walk.ListR` and `DirSorted` paths that `lsjson`
  and `lsf` use never construct a `Sorter`. It bears on the scope of the external-sort claim, not
  on any study mode.

The paired observation below shows byte-identical output and the same request lines for one small
prefix, which bounds none of this beyond that prefix.

## What changed on the listing path

**rclone's request construction and pagination are unchanged** (dependency behaviour aside, as
above). The S3 lister still builds one
`ListObjectsV2` request with `MaxKeys = --s3-list-chunk`
[SRC backend/s3/s3.go:2463,2498 @ 90b51bb9b] and follows continuation tokens serially;
`walk.ListR` still takes the backend's flat `ListR` whenever recursion is unbounded and no
directory filter is set, without consulting `--fast-list`
[SRC fs/walk/walk.go:149-163 @ 90b51bb9b]; the bounded walker still sizes its job channel and
worker pool from `--checkers` [SRC fs/walk/walk.go:381 @ 90b51bb9b], whose default is still 8
[SRC fs/config.go:76-78 @ 90b51bb9b]. `lsjson` and `lsf` both reach `walk.ListR` through
`operations.ListJSON` [SRC fs/operations/lsjson.go:249 @ 90b51bb9b].

**Entries whose name escapes the listing root are now dropped** (upstream advisories
GHSA-3vxh-3pcx-9m8q and GHSA-38xv-hf3p-h7mq). `RemoteEscapesRoot` joins a remote onto a sentinel
root and reports whether `path.Join` climbs out [SRC fs/list/list.go:27-31 @ 90b51bb9b];
`RemoveEscaping` drops such entries with an `ERROR` log line and does not count an error
[SRC fs/list/list.go:38-48 @ 90b51bb9b]. It runs on every listing path the study uses: the flat
`listR` [SRC fs/walk/walk.go:308 @ 90b51bb9b], the fast-list tree builder
[SRC fs/walk/walk.go:477 @ 90b51bb9b], and `filterDir` under `DirSorted`, which the
`--disable ListR` walk and the single-level listing use [SRC fs/list/list.go:136 @ 90b51bb9b]. At
v1.74.4 `listR` applied only the type filter [SRC fs/walk/walk.go:307 @ 5bc93a2a7].

For the S3 backend with its default encoding this confinement should be unreachable from a key's
`.`/`..` segments. The listed key is converted with `ToStandardPath`
[SRC backend/s3/s3.go:2564,2597 @ 90b51bb9b], which maps each segment through
`Standard.Encode(e.Decode(s))` [SRC lib/encoder/encoder.go:1258-1283 @ 90b51bb9b]; `Standard`
includes `EncodeDot` [SRC lib/encoder/standard.go:9-13 @ 90b51bb9b], which rewrites a whole `.`
or `..` segment to its full-width form [SRC lib/encoder/encoder.go:229-240 @ 90b51bb9b]. A key
`a/../../b` should therefore surface as `a/．．/．．/b`, which does not escape. This is source
inference only; no key of that shape was listed. Two consequences: the drop is not expected to
remove S3 rows at default settings, and a `.`/`..` segment is still rendered in full-width form in
`lsjson`/`lsf` output — unchanged from v1.74.4, and a normalisation hazard for any bucket holding
such keys.

**The fast-list duplicate-directory fix is not on any study mode's path.** v1.76.0's "walk: fix
duplicate directories with `--fast-list` when directories are listed after their contents"
changes `walkRDirTree`, which now records a missing parent as a nil map entry and leaves its
parent link to `CheckParents` [SRC fs/walk/walk.go:505-512 @ 90b51bb9b] instead of adding a
synthetic directory at once [SRC fs/walk/walk.go:498-500 @ 5bc93a2a7]. `walkRDirTree` is reached
from `walk.Walk` with `--fast-list` (sync, check and similar), not from `walk.ListR`; `lsjson` and
`lsf` call `walk.ListR`, whose own directory synthesis (`dirMap`) did not change.

**The directory walker now stops on context cancellation.** Each `--checkers` worker selects on
`ctx.Done()` and exits, sending the context error [SRC fs/walk/walk.go:398-404 @ 90b51bb9b]. This
reaches the `--disable ListR` modes only, and changes behaviour only when the run is cancelled.

**HTTPS→HTTP redirects are refused, unconditionally for S3.** Two layers changed. The shared
transport refuses a downgrade hop unless `--allow-https-downgrade` is set
[SRC fs/fshttp/http.go:638; fs/config.go:151 @ 90b51bb9b]. Independently, the S3 client installs
its own redirect policy [SRC backend/s3/s3.go:1354,1380 @ 90b51bb9b], built by
`StripHeadersOnCrossHostRedirectFn`, which calls `RefuseHTTPSDowngradeRedirectFn` first and
returns `ErrHTTPSDowngrade` for any HTTPS→HTTP hop with no flag check
[SRC lib/rest/rest.go:297-305,323-327 @ 90b51bb9b]; it also strips a wider set of secret headers
on a cross-host hop. The transport flag therefore cannot re-enable a downgrade for the S3
backend. A listing against an `https://` endpoint that answers with a plaintext redirect now
fails where v1.74.4's S3 policy, which only capped redirects at ten and dropped the session token
across hosts, followed it. Every request also passes a
fault-injection hook that is nil unless a test installs it
[SRC fs/fshttp/fault.go:38; fs/fshttp/http.go:731 @ 90b51bb9b].

**`--s3-versions` listings** now decode URL-encoded keys before merging delete markers and carry
the storage class [SRC backend/s3/s3.go:2304,2415 @ 90b51bb9b]. No study mode lists versions.

**The new `index` command is not a listing product.** It walks a remote with `walk.Walk` and
writes an `index.html` (or JSON) file into every directory, like a sync
[SRC fs/operations/index.go:329 @ 90b51bb9b]. It does not produce a bucket inventory and is not a
candidate mode.

**v1.76.1's own changes do not touch this path.** Its "wrapping backends doing an extra
transaction per file" fix is in `Features.Mask` [SRC fs/features.go:399,403 @ 90b51bb9b] and only
affects wrapping backends (crypt, union and similar); the "fast-list error hanging the sync" fix
listed in v1.76.0 is in the Google Drive backend.

## Release artifact and image identity, observed directly

- Release archive `rclone-v1.76.1-linux-amd64.zip`, sha256
  `76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31`: the same bytes from the
  GitHub release assets and from `downloads.rclone.org`, and equal to the line in upstream's
  `SHA256SUMS` (whose PGP signature was not checked). The binary inside hashes
  `61cf690cecc327eb3d9cfa0fcb2555f1a068c580ab59ae2bbd87f15ddd9c2192`.
- Upstream's image `rclone/rclone:1.76.1` (index
  `sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134`) carries a different
  linux/amd64 binary, `d69718ba…`, as at v1.74.4; the capsule keeps the release archive.
- In the locally built capsule image the binary reports `rclone v1.76.1`, `go/version: go1.27.5`,
  `go/linking: static`, `os/version: debian 12.15`.
- Every flag `adapter/command.py` emits is present in the new `lsjson --help`, `lsf --help` and
  `help flags`. The only listing-adjacent help changes are a paragraph on bucket prefixes, the
  `--files-from0` filter flag, `--allow-https-downgrade`, and two new `--dump` choices (`errors`,
  `trace`). The S3 backend's listing options (`list_chunk`, `list_version`, `list_url_encode`)
  are unchanged.

The record is
[`../../receipts/observations-v1.76.1/build/observation.md`](../../receipts/observations-v1.76.1/build/observation.md).

## Adapter round-trip, paired against v1.74.4

Every mode `adapter/command.py` declares was run on the v1.76.1 image and, as a paired control with
nothing else changed, on a v1.74.4 image built from the previous recipe on the same base. The
target was the anonymous `noaa-normals-pds/normals-hourly/` prefix, whose registered size is 2,549
keys. Each output went through `adapter/normalize.py`.

- Every mode exited 0 on both versions. The seven recursive file modes normalised to 2,549 rows
  with 2,549 distinct keys and one key-set digest; `recursive-walk-with-dirs` to 2,564 rows (the
  2,549 files plus 15 directory rows); `delimiter-shallow` to 6 rows.
- The raw stdout of `recursive-fastlist`, `recursive-hierarchical`, `listv1`, `lsf`,
  `delimiter-shallow` and `debug` is byte-identical between v1.74.4 and v1.76.1. The three
  `--disable ListR` modes differ only in row order; their sorted normalised output is identical.
- The `debug` mode's header dump shows three `ListObjectsV2` requests with no `delimiter=` on both
  versions; `walk-debug` shows seventeen, all with `delimiter=%2F`, on both. The
  `recursive-hierarchical` argv with `-vv --dump headers` added also issued three requests with no
  `delimiter=` on both versions.

This is an observation, not a receipt — see
[`../../receipts/observations-v1.76.1/adapter-modes/observation.md`](../../receipts/observations-v1.76.1/adapter-modes/observation.md).
Matching counts and digests on one small prefix cannot show completeness, and they say nothing
about scale behaviour.
