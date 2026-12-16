# Observation — every adapter mode round-tripped against the s7cmd v1.11.0 recipe

NOT A RECEIPT. The capsule-authoring adapter verification loop ("the adapter round-trips real
output"), run as direct `docker run` invocations on the study maintainer's workstation, not through
the benchmark worker: no attempt record, no secret-scan pipeline, no verifier verdict, no reference
manifest. It establishes that every mode `adapter/command.py` declares parses and runs on the
v1.11.0 binary, and that `adapter/normalize.py` reads each listing mode's native output into the
five-field contract with the same key set. It is not a completeness check: count and cross-mode
agreement leave a substituted key, or a missing key compensated by an extra one, undetected.

Date (UTC)   : 2026-12-16T11:56:40Z – 11:56:57Z
Image        : capsule recipe `tools/s7cmd/build/Dockerfile` on the toolbox base stage, image ID
               `sha256:7fd16fe301b74b6c3ca5ff2f197eaaf058fbf6181279eeb7d503a60b94472f70`
               (see [`../image/observation.md`](../image/observation.md))
Tool version : s7cmd 1.11.0 (1cb6a67a x86_64-unknown-linux-gnu), rustc 1.100.1 (20ddd0171 2026-11-25)
Box          : x86_64, 4 vCPU, Linux 7.0.0-1017-gcp, Docker 29.7.2, host network
Scope        : s3://noaa-normals-pds/normals-hourly/  (us-east-1, anonymous)
Argv source  : `adapter/command.py` `build_command(CommandRequest(mode, "noaa-normals-pds", "us-east-1", prefix="normals-hourly/", tool="s7cmd"))`;
               no config, so the adapter rendered its declared `concurrency` default of 64 and
               `parallel_depth` 2
Container    : `docker run --rm --network host --cap-drop ALL --security-opt no-new-privileges:true
               -e AWS_EC2_METADATA_DISABLED=true -e HOME=/nonexistent -e TZ=UTC
               --entrypoint /usr/local/bin/s7cmd <image> <argv after the executable>`
Normalizer   : `normalize.normalize(out, stdout_bytes, mode, "normals-hourly/")`, and
               `normalize.count_rows(stdout_bytes, mode, "normals-hourly/")` asserted equal to the
               normalized row count for every listing mode
Digest recipe: key-set sha256 = sha256 of the sorted distinct keys joined by LF with a trailing LF;
               normalized sha256 = sha256 of the normalizer's output bytes; raw = sha256 of the
               subject's stdout (all recorded in [`payload.hashes`](payload.hashes))

The registered figure for this prefix is 2,549 keys (`docs/smoke-bucket.md`). Every recursive
listing mode normalized to 2,549 rows with 2,549 distinct keys and one identical key-set digest;
the two one-level modes (`max-depth`, `shallow-tsv`) normalized to the same six common prefixes.

| Mode | Argv after the executable | Exit | Wall | Rows | Distinct keys | Key-set sha256 (16) | Normalized sha256 (16) | Raw stdout |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `recursive-tsv` | `ls -r -vv --disable-color-tracing --tsv --show-storage-class --show-etag --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 2.8 s | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | 299225 B |
| `recursive-tsv-nosort` | `ls -r -vv --disable-color-tracing --no-sort --tsv --show-storage-class --show-etag --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.4 s | 2549 | 2549 | `e71289eb3c4e0dc0` | `9aa8a3548751fd2b` | 299225 B |
| `recursive-aligned` | `ls -r -vv --disable-color-tracing --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.1 s | 2549 | 2549 | `e71289eb3c4e0dc0` | `e9a48f9aed21626c` | 227861 B |
| `recursive-json` | `ls -r -vv --disable-color-tracing --json --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.1 s | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | 612752 B |
| `recursive-one` | `ls -r -vv --disable-color-tracing -1 --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.1 s | 2549 | 2549 | `e71289eb3c4e0dc0` | `f0e0bd52ebb020b4` | 118254 B |
| `recursive-one-nosort` | `ls -r -vv --disable-color-tracing --no-sort -1 --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.2 s | 2549 | 2549 | `e71289eb3c4e0dc0` | `f21fa9658af42d94` | 118254 B |
| `all-versions` | `ls -r -vv --disable-color-tracing --all-versions --tsv --show-storage-class --show-etag --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.7 s | 2549 | 2549 | `e71289eb3c4e0dc0` | `b645b0f263571e2f` | 311970 B |
| `max-depth` | `ls -r -vv --disable-color-tracing --max-depth 1 --tsv --show-storage-class --show-etag --max-parallel-listings 64 --max-parallel-listing-max-depth 2 --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.3 s | 6 | 6 | `3b3428112df8b1f1` | `730abb731b25b977` | 187 B |
| `shallow-tsv` | `ls -vv --disable-color-tracing --tsv --show-storage-class --show-etag --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000 s3://noaa-normals-pds/normals-hourly/` | 0 | 1.0 s | 6 | 6 | `3b3428112df8b1f1` | `730abb731b25b977` | 187 B |
| `bucket-list` | `ls -vv --disable-color-tracing --target-no-sign-request --target-region us-east-1 --connect-timeout-milliseconds 15000` | 1 | 1.2 s | 0 | 0 | `-` | `-` | 0 B |

Notes:

- `bucket-list` is `ls` with no target, i.e. `ListBuckets`. Anonymously S3 answered `307` and the
  tool exited 1 with `Failed to list buckets`, as at v1.5.0
  ([`stderr.bucket-list.txt`](stderr.bucket-list.txt)); it has no normalizer query and no rows.
- The sorted modes (`recursive-tsv`, `recursive-json`, `all-versions`) normalized to byte-identical
  output; the `--no-sort` modes carry the same key set in a different order.
- Under `-vv`, eight recursive modes logged `Using parallel listing … max_parallel=64 max_depth=2`;
  seven logged `Listing pipeline completed api_calls=17`, and `max-depth` and `shallow-tsv` (which
  logged `Using sequential listing`) logged `api_calls=1`. Two stderr streams are retained
  ([`stderr.recursive-tsv.txt`](stderr.recursive-tsv.txt),
  [`stderr.recursive-tsv-nosort.txt`](stderr.recursive-tsv-nosort.txt)).
- `all-versions` printed a `null` version id on every row: the prefix holds single null-version
  objects, so this run exercises the `ListObjectVersions` request path and the normalizer's extra
  column, not version collapse.
- Wall times are one sample each on a shared workstation and are not measurements of anything.
- First rows of four outputs are kept as samples: [`tsv.sample.txt`](tsv.sample.txt),
  [`json.sample.jsonl`](json.sample.jsonl), [`all-versions.sample.txt`](all-versions.sample.txt),
  [`shallow-tsv.sample.txt`](shallow-tsv.sample.txt).

## Clarification (added 2026-12-16, after independent review)

The text above is kept as first written. Two of its sentences say more than the record shows:
that `adapter/normalize.py` reads each listing mode's output "with the same key set", and "Every
recursive listing mode normalized to 2,549 rows". What the table records is three outcome groups:

- seven recursive listing modes — `recursive-tsv`, `recursive-tsv-nosort`, `recursive-aligned`,
  `recursive-json`, `recursive-one`, `recursive-one-nosort`, `all-versions` — normalized to 2,549
  rows and one key-set digest (`e71289eb3c4e0dc0…`);
- `max-depth` (which passes `-r`) and `shallow-tsv` normalized to the same six common prefixes
  (`3b3428112df8b1f1…`);
- `bucket-list` is a capability probe: it exited 1 on the anonymous `307` and was not normalized.

No peak memory was recorded for any of these runs; it is unavailable, not zero.

After the normalizer gained its framing and escape checks (field counts, `PRE`/`DELETE`/object
layouts, aligned separators, refusal of s7cmd's `\xNN` escape in text keys), every mode was run
once more on the same image, prefix and container settings, also on 2026-12-16. Every mode's exit
code, row count and key-set digest matched the first run; only the two `--no-sort` modes' raw and
normalized digests differ, as their order is not fixed. That run's hashes are in
[`payload.framing-check.hashes`](payload.framing-check.hashes). Neither run reaches the engine's
leaf-scan branch (the prefix's keys sit at most two levels below it), so neither says anything
about the leaf-permit change.
