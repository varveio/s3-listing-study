# Observation — nine adapter modes round-tripped on v1.76.1, paired against v1.74.4

NOT A RECEIPT. The capsule-authoring adapter verification loop ("the adapter round-trips real
output"), run as direct `docker run` invocations on the study maintainer's workstation, not
through the benchmark worker: no attempt record, no secret-scan pipeline, no verifier verdict, no
reference manifest, no memory sampling. It establishes that every mode `adapter/command.py`
declares parses and completes on the v1.76.1 image, that `adapter/normalize.py` reads each mode's
native output, and that the output matches v1.74.4's for the same argv against the same prefix
minutes apart. It is not a completeness check: count and digest agreement leave a substituted key
undetected, and every arm could agree and be wrong the same way.

Date (UTC)   : 2026-12-16T11:51:47Z to 11:52:19Z (both images, all modes); the `_plain-r-dump` pair a few minutes later
Images       : v1.76.1 — local id `sha256:4839f05fe575f9c9412115ced58c5b2572c1284809f4a4dea827668faeb3760b`, built from this branch's `build/Dockerfile`
               v1.74.4 control — local id `sha256:27a2a59fdcfff85f3a318d677fe8ff6f63ea2b9b0e54cc5a71f9446b1a21d7d4`, built from the previous `build/Dockerfile` (`origin/main` at `666ec62`) on the same base
               Both on the `runtime_base` stage of `benchmark/build/Dockerfile`; see [`../build/observation.md`](../build/observation.md)
Box          : x86_64, 4 cores, Linux 7.0.0-1017-gcp, Docker version 29.7.2; not in the bucket's region
Scope        : `s3://noaa-normals-pds/normals-hourly/` (us-east-1, anonymous); registered size 2,549 keys (`docs/smoke-bucket.md`)
Argv source  : `adapter/command.py` `build_command(CommandRequest(mode, "noaa-normals-pds", "us-east-1", prefix="normals-hourly/", tool="rclone"))`; no `concurrency` config, so the walk modes rendered `--checkers 8`
Container    : `docker run --rm --network host --cap-drop ALL --security-opt no-new-privileges:true -e TZ=UTC -e AWS_EC2_METADATA_DISABLED=true -e HOME=/nonexistent <image> <argv>`; image user 10001
Normalizer   : `uv run python tools/rclone/adapter/normalize.py <mode> normals-hourly/ --input <stdout>`; `debug` normalized as `recursive-fastlist` and `walk-debug` as `recursive-walk`, since the normalizer declares no debug modes
Digest recipe: key-set sha256 = sha256 of the sorted distinct keys joined by LF with a trailing LF; normalized sha256 = sha256 of the normalizer's stdout bytes; raw = the subject's stdout. Full digests, argv and wall times per run are in [`payload.json`](payload.json).

## Results

Every run exited 0 and every normalizer run exited 0.

| Mode | Rows | Distinct keys | Key-set sha256 (16) | Raw stdout v1.74.4 = v1.76.1 | Normalized v1.74.4 = v1.76.1 |
| --- | --- | --- | --- | --- | --- |
| `recursive-fastlist` | 2549 | 2549 | `e71289eb3c4e0dc0` | byte-identical | byte-identical |
| `recursive-hierarchical` | 2549 | 2549 | `e71289eb3c4e0dc0` | byte-identical | byte-identical |
| `recursive-walk` | 2549 | 2549 | `e71289eb3c4e0dc0` | differs | identical after sorting |
| `recursive-walk-with-dirs` | 2564 | 2564 | `b9d3edb31c981adb` | differs | identical after sorting |
| `delimiter-shallow` | 6 | 6 | `3b3428112df8b1f1` | byte-identical | byte-identical |
| `listv1` | 2549 | 2549 | `e71289eb3c4e0dc0` | byte-identical | byte-identical |
| `lsf` | 2549 | 2549 | `e71289eb3c4e0dc0` | byte-identical | byte-identical |
| `debug` | 2549 | 2549 | `e71289eb3c4e0dc0` | byte-identical | byte-identical |
| `walk-debug` | 2549 | 2549 | `e71289eb3c4e0dc0` | differs | identical after sorting |

Row and key counts are the same on both versions. The `--disable ListR` modes emit directories in
the order the concurrent walk finishes them, so their raw order is not expected to repeat even on
one version; `recursive-walk-with-dirs`' 15 extra rows are directory entries under the prefix.

## Request shape

Request lines from the `-vv --dump headers` stderr of each version, with the continuation token and
prefix value elided:

| Run | v1.74.4 | v1.76.1 |
| --- | --- | --- |
| `debug` (`lsjson --fast-list -R`) | 3 × `GET /?encoding-type=url&list-type=2&max-keys=1000&prefix=…` | the same |
| `walk-debug` (`--disable ListR --checkers 8`) | 17 × `GET /?delimiter=%2F&encoding-type=url&list-type=2&max-keys=1000&prefix=…` | the same |
| `_plain-r-dump` (`recursive-hierarchical` argv plus `-vv --dump headers`) | 3 × `GET /?encoding-type=url&list-type=2&max-keys=1000&prefix=…` | the same |

`_plain-r-dump` is not an adapter mode: it is `lsjson --files-only --use-server-modtime
--no-mimetype -R -vv --dump headers :s3,provider=AWS,region=us-east-1:noaa-normals-pds/normals-hourly/`,
run on each image with the container settings above, to see whether `-R` without `--fast-list`
issues delimiter requests. Its stdout was byte-identical to `recursive-hierarchical`'s on both
versions.

Kept here: the v1.76.1 stderr of `debug`, `walk-debug` and `_plain-r-dump`
([`stderr.debug.txt`](stderr.debug.txt), [`stderr.walk-debug.txt`](stderr.walk-debug.txt),
[`stderr.plain-r-dump.txt`](stderr.plain-r-dump.txt)) and the v1.74.4 control's stderr for the
same three ([`stderr.debug.v1.74.4-control.txt`](stderr.debug.v1.74.4-control.txt),
[`stderr.walk-debug.v1.74.4-control.txt`](stderr.walk-debug.v1.74.4-control.txt),
[`stderr.plain-r-dump.v1.74.4-control.txt`](stderr.plain-r-dump.v1.74.4-control.txt)). The runs
were anonymous: no dumped request carries an `Authorization` header.

Notes:

- Wall times in `payload.json` are one sample each on a shared workstation outside the bucket's
  region, and are not measurements of anything.
- The prefix has 2,549 keys in three pages. Nothing here bears on behaviour at scale, memory, or
  key shapes the prefix does not contain.
