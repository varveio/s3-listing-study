# Observation — the v1.76.1 release artifact and the capsule image built from it

NOT A RECEIPT. Direct `docker` and `sha256sum` calls on the study maintainer's workstation, not
through the benchmark worker. It records what the pinned artifact is and what the binary built
from it reports; it observes nothing about listing behaviour. The v1.74.4 build record,
[`../../smoke/_build/version.md`](../../smoke/_build/version.md), is kept unchanged beside it.

Date (UTC)   : 2026-12-16
Box          : x86_64, 4 cores, Linux 7.0.0-1017-gcp, Docker version 29.7.2

## Artifact

| | |
| --- | --- |
| Upstream tag | `v1.76.1` (annotated) → commit `90b51bb9bccc1df9ab0edb9524b30345315ab00b`, released 2026-12-09, *Latest* on 2026-12-16 |
| Archive | `rclone-v1.76.1-linux-amd64.zip` |
| Archive sha256 | `76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31` — identical from `https://downloads.rclone.org/v1.76.1/` and from the GitHub release assets, and equal to upstream's `SHA256SUMS` line (PGP signature not checked) |
| Binary sha256 | `61cf690cecc327eb3d9cfa0fcb2555f1a068c580ab59ae2bbd87f15ddd9c2192` (`rclone-v1.76.1-linux-amd64/rclone` inside the archive, and `/usr/local/bin/rclone` in the built image) |
| Upstream image, for contrast | `rclone/rclone:1.76.1`, index `sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134`; its linux/amd64 `/usr/local/bin/rclone` hashes `d69718ba75f5b02f1779362f2222a5ca265202bf95ac58f8c6df31f2743619fa`, a different binary |

## Image

Built locally from [`../../../build/Dockerfile`](../../../build/Dockerfile) with
`SHARED_BASE_IMAGE` set to the `runtime_base` stage of
[`../../../../../benchmark/build/Dockerfile`](../../../../../benchmark/build/Dockerfile) on the
same branch. Local image id `sha256:4839f05fe575f9c9412115ced58c5b2572c1284809f4a4dea827668faeb3760b`;
not pushed, so it has no registry digest.

`rclone version`, run with `--network none` — [`version.txt`](version.txt):

```
rclone v1.76.1
- os/version: debian 12.15 (64 bit)
- os/kernel: 7.0.0-1017-gcp (x86_64)
- os/type: linux
- os/arch: amd64
- go/version: go1.27.5
- go/linking: static
- go/tags: none
```

## Help surface

`rclone lsjson --help` and `rclone lsf --help` at v1.76.1 are kept as
[`help.lsjson.txt`](help.lsjson.txt) and [`help.lsf.txt`](help.lsf.txt). The same commands and
`rclone help flags` were captured from a v1.74.4 image built from the previous recipe on the same
base, and the diffs are kept:
[`help-lsjson.diff-vs-v1.74.4.txt`](help-lsjson.diff-vs-v1.74.4.txt),
[`help-lsf.diff-vs-v1.74.4.txt`](help-lsf.diff-vs-v1.74.4.txt),
[`help-flags.diff-vs-v1.74.4.txt`](help-flags.diff-vs-v1.74.4.txt).

Every flag the adapter emits is present at v1.76.1: `--fast-list`, `--files-only`,
`--use-server-modtime`, `--no-mimetype`, `-R`, `--disable`, `--checkers` (default 8), `-vv`,
`--dump` (which still accepts `headers`), and `lsf`'s `--format` and `--separator`. No S3 backend
listing option changed (`--s3-list-chunk` default 1000, `--s3-list-version`,
`--s3-list-url-encode`). The listing-adjacent additions are `--allow-https-downgrade`,
`--files-from0`, the `errors` and `trace` choices of `--dump`, and a help paragraph saying that a
bucket prefix lists as one directory entry without `-R`.
