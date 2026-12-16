# Observation — aws-cli 2.44.1 against 2.36.1, paired on one box

NOT A RECEIPT. Direct `docker run` invocations made while the capsule was
retargeted from 2.36.1 to 2.44.1, not through the benchmark worker: no attempt
record, no secret-scan pipeline, no verifier verdict, no reference manifest, no
memory sampling. Every probe below ran on **both** versions, back to back, on
the same box. The adapter round-trip, the retry probe and the `--help`/`--version`
exit codes (`build/help-flag.txt`) ran in images built the same way from the
capsule's own `build/Dockerfile`, as its user `10001`, so the only variable
between the two arms is the installer archive. The rendered help pages
(`build/help-<version>-*.txt`) are the exception: the capsule images cannot
render help, so those came from the toolbox's `aws_cli_install` stage, run as
root with `mandoc` added (§ 1). The 2.36.1 smoke receipts under [`../smoke/`](../smoke/) are a
separate, older record and are not re-stated here.

Date (UTC)   : 2026-12-16T11:58:16Z to 2026-12-16T12:00:23Z
Box          : x86_64, 4 cores, Linux 7.0.0-1017-gcp, Docker 29.7.2
Base         : `runtime_base` stage of `benchmark/build/Dockerfile` (digest-pinned Debian 12, snapshot apt), built locally as the `SHARED_BASE_IMAGE`
Images       : `tools/aws-cli/build/Dockerfile` built locally on that base
               - 2.44.1: image id `sha256:17972a5be9346d5fc82a473fd7dc67acf6770269523dcc0e4fd8556ce318a726`, installer `awscli-exe-linux-x86_64-2.44.1.zip` sha256 `d0117b7eb21882a67ff52e43dcf0a3c8f15153a1142a8b9756219501ec9be702`
               - 2.36.1: image id `sha256:a1ee8c572f609d7cd1341e9bd9a7d46a8d2f6abcde51ce663e453ce1e2c18fe1`, installer `awscli-exe-linux-x86_64-2.36.1.zip` sha256 `6b36b85980ab783db7ba0ff24ebb85924682fa6da1db7ca3c2fa6f27083c0f52`
               Local image ids, not registry digests: neither image was pushed.
Self-report  : `aws-cli/2.44.1 Python/3.14.10 Linux/7.0.0-1017-gcp exe/x86_64.debian.12`
               `aws-cli/2.36.1 Python/3.14.6 Linux/7.0.0-1017-gcp exe/x86_64.debian.12`
User-Agent   : 2.44.1 sends `aws-cli/2.44.1 md/awscrt#0.38.1 ua/2.1 ... lang/python#3.14.10 ... cfg/retry-mode#standard ...` (from the `--debug` streams in `retry-probe/`)
Environment  : `AWS_EC2_METADATA_DISABLED=true`, `TZ=UTC`, `HOME=/nonexistent`, credential variables empty, credential and config files pointed at `/nonexistent`; `--cap-drop ALL --security-opt no-new-privileges:true`; the image's own user `10001:10001` — for the adapter round-trip and the retry probe. `build/help-flag.txt` used only `HOME=/nonexistent` and the same security options and user; the rendered help pages ran as root (§ 1)

## 1. Installed help (`build/`)

The capsule images cannot render help: they carry no groff or mandoc, and
`help` (and, from 2.44.1, `--help`) exits 255 with
`Could not find executable named "groff or mandoc"`; `--version` answers with
exit 0. Every exit code and first output line is in `build/help-flag.txt`.

So the help captures were **not** produced by the capsule images. They were
produced by the `aws_cli_install` stage of `benchmark/build/Dockerfile` (the
runtime base plus the same installer archive, before the capsule's user and
working directory are set), built locally — 2.44.1 image id
`sha256:89678d1529311295da20c929ed95add6d9353071be7de6a8036cfe1eacc214a9`,
2.36.1 image id
`sha256:b4b1cd3026e7fcae9ae706d2e58f030deb8026be9b5ec54694af8df5dba5321d` — in a
throwaway container run as root, after `apt-get install --no-install-recommends
mandoc` from that stage's snapshot sources, with
`AWS_PAGER= PAGER=cat MANPAGER=cat aws <command> help | cat`, overstrike removed
afterwards. The aws-cli bytes are the same installer as the capsule image's;
the renderer is not part of the subject. Files: `build/help-<version>-*.txt`
for `s3 ls`, `s3api list-objects-v2`, `s3api list-objects`,
`s3api list-object-versions` and the global page, both versions captured the
same way.

Between the two captures, the option sets of all four
listing commands and the global option set are identical except for one added
global flag, `--help`. `--output` still offers `json`, `text`, `table`, `yaml`,
`yaml-stream`, `off`; `--cli-read-timeout` and `--cli-connect-timeout` still
document a 60-second default. The remaining differences are example wording,
documentation links, and two new `StorageClass` enum values
(`AWS_BACKUP_WARM`, `AWS_BACKUP_LOW_COST_WARM`).

## 2. Adapter round-trip (`adapter-modes/`)

Every mode `adapter/command.py` declares, compiled by
`uv run python tools/aws-cli/adapter/command.py <mode> noaa-normals-pds us-east-1 normals-hourly/`
(anonymous, no endpoint), executed on each image, and read back through
`uv run python tools/aws-cli/adapter/normalize.py <mode> normals-hourly/ --input <stdout>`.
The script is `adapter-modes/roundtrip.sh`; per-mode argv, exit codes, byte
counts and digests are in `payload-2.44.1.hashes` and `payload-2.36.1.hashes`.
Key-set sha256 = sha256 of the sorted distinct keys joined by LF with a trailing
LF; normalized sha256 = sha256 of the normalizer's stdout. The one mode whose
raw output differs between versions is compared line by line in
`adapter-modes/yamlstream-raw.diff`: both streams are 659,574 bytes and 20,417
lines, and all 8 changed lines are `ContinuationToken`/`NextContinuationToken`
values; the two raw streams' sha256 match the hash files.

| Mode | Exit 2.44.1 / 2.36.1 | Rows | Distinct keys | Key-set sha256 (16) | Normalized sha256 (16) | Raw stdout identical across versions |
| --- | --- | ---: | ---: | --- | --- | --- |
| `s3api-v2-text` | 0 / 0 | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | yes |
| `s3api-v2-json` | 0 / 0 | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | yes |
| `s3api-v2-yamlstream` | 0 / 0 | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | no — only the server-issued continuation tokens differ (`adapter-modes/yamlstream-raw.diff`) |
| `s3api-v1-text` | 0 / 0 | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | yes |
| `s3api-versions-text` | 0 / 0 | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | yes |
| `s3api-v2-delimiter` | 0 / 0 | 6 | 6 | `3b3428112df8b1f1` | `730abb731b25b977` | yes |
| `s3api-v2-remainder` | 0 / 0 | 1 | 1 | `9bf4884b82a5dac8` | `cb97a4ed15890f9a` | yes |
| `s3-ls-recursive` | 0 / 0 | 2549 | 2549 | `e71289eb3c4e0dc0` | `e9a48f9aed21626c` | yes |
| `s3-ls-delimiter` | 0 / 0 | 6 | 6 | `3b3428112df8b1f1` | `730abb731b25b977` | yes |

The registered figure for this prefix is 2,549 keys (`docs/smoke-bucket.md`).
The delimiter modes list one level and `s3api-v2-remainder` lists the bucket
root with a delimiter, so their smaller counts are what those modes are for.
Every stderr stream was empty. Wall times are in the hash files; they are one
sample each on a shared box and measure nothing. Count and cross-version
agreement cannot detect a substituted key.

## 3. Retry probe (`retry-probe/`)

`retry-probe/faultserver.py` is a local stand-in that answers every
`ListObjectsV2` with one fault; `retry-probe/faultprobe.sh` points
`aws s3api list-objects-v2 --bucket probe --region us-east-1 --no-sign-request --endpoint-url http://127.0.0.1:<port> --query 'Contents[].[Key,Size,ETag,LastModified,StorageClass]' --output text --debug`
at it (`--network host`) and records the server's request log and the
`amz-sdk-request` header of each attempt. The complete `--debug` stderr of every
run is kept gzipped beside it. Result, verbatim from `summary.txt`:

| Fault | Version | Exit | Requests | Gaps between attempts (s) | `amz-sdk-request` of attempt 1 |
| --- | --- | ---: | ---: | --- | --- |
| HTTP 500 `InternalError` | 2.36.1 | 254 | 3 | 0.811, 1.367 | `attempt=1` |
| HTTP 500 `InternalError` | 2.44.1 | 254 | 3 | 0.035, 0.118 | `attempt=1; max=3` |
| HTTP 429, empty body | 2.36.1 | 254 | 1 | — | `attempt=1` |
| HTTP 429, empty body | 2.44.1 | 254 | 3 | 0.773, 0.060 | `attempt=1; max=3` |
| 200 with `Content-Length` 200 bytes past the body, then close | 2.36.1 | 255 | 3 | 0.623, 0.709 | `attempt=1` |
| 200 with `Content-Length` 200 bytes past the body, then close | 2.44.1 | 255 | 3 | 0.022, 0.081 | `attempt=1; max=3` |

Every run stops after three attempts (two retries) except 2.36.1 on the empty
429, which stops after one. The truncated-body case fails on both
with `urllib3.exceptions.IncompleteRead` surfacing as `ConnectionClosedError`,
after retrying, and prints no rows. One run per cell: the gaps are single draws
of a jittered delay and say nothing about a distribution; they are consistent
with, and do not establish, the backoff bases the source gives. A local stand-in
is not S3: no real `SlowDown`, no TLS, no real connection loss.
