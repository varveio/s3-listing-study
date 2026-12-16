# Observation — s3kor v0.2.2 against a local S3-compatible endpoint

NOT A RECEIPT. The capsule-authoring adapter verification loop ("the adapter round-trips real
output"), plus the credential and flag edge cases this retarget needed, run as direct `docker run`
invocations on the study maintainer's workstation, not through the benchmark worker: no attempt
record, no secret-scan pipeline, no verifier verdict and no reference manifest beyond the seeded key
list. The endpoint is [moto](https://github.com/getmoto/moto) 5.1.4's server, not AWS S3 and not the
study's replay instrument, so nothing here describes S3 latency, throttling or scale. It is not a
completeness check: count and key-set agreement with the seeded list leave a server-side fault
that both sides share undetected.

Date (UTC)   : 2026-12-16T12:01:14Z
Image        : s3kor-retarget:v0.2.2, sha256:cd53bb3d2abf99ecb82bd65ab918ec436791f58e2f495804c9f7ffdd3018ff7a
               (identity in ../image-identity/observation.md)
Box          : x86_64, 4 cores, Linux 7.0.0-1017-gcp, Docker 29.7.2
Endpoint     : `moto_server -H 0.0.0.0 -p 5055` on the same host; container run `--network host`
Fixture      : bucket `s3kor-obs`, unversioned, seeded by [`seed.py`](seed.py): 2,507 one-byte objects,
               2,500 of them under `p/` (2,400 plain, 50 with a space, 50 with non-ASCII letters).
               sha256 of the sorted `p/` keys joined by LF with a trailing LF:
               f87d8513014a743f589f86397e8a2a1ef01fd1dfb9f40bb8c9350ed171a63618
Runner       : [`observe.py`](observe.py), which ran every case below in order and wrote
               [`summary.json`](summary.json) (argv, environment, exit, wall, stdout digest and line
               count, the full stderr, and for listing cases the normalizer's row count, distinct keys,
               key-set digest and whether the printed order was sorted)
Container    : `docker run --rm --network host --user 10001:10001 -e AWS_EC2_METADATA_DISABLED=true
               -e HOME=/nonexistent -e TZ=UTC [case env] s3kor-retarget:v0.2.2 <argv>`
Normalizer   : `uv run python tools/s3kor/adapter/normalize.py <mode> p/` on the captured stdout, from
               the working tree on branch `retarget/s3kor-v0.2.2` (adapter bundle sha256
               bbfc384fe4603346e5acd3ad7bfbde055bee66c1cc1d1827337dfe44cfb48698; this retarget
               changed only the adapter's comments and docstring, not its rules). The adapter was
               changed afterwards (prefix percent-encoding, no first-line filter, refusal of
               non-record lines); none of those changes alters the argv or the result for this
               fixture, whose prefix `p/` encodes to itself and whose stdout has no notice line
               and no malformed line, but this run did not exercise the later adapter.

Argv source: `list` is exactly what `adapter/command.py` renders for
`CommandRequest("list", "s3kor-obs", "us-east-1", prefix="p/", endpoint_url="http://127.0.0.1:5055")`.
The adapter refuses `list-versions` with an endpoint (the replay instrument serves no
ListObjectVersions), so that case inserts `--custom-endpoint-url` into the adapter's endpoint-less
`list-versions` argv by hand. The `-c` cases insert `-c N` after `ls` by hand; the adapter never
emits `-c`.

| Case | Argv after `/usr/local/bin/s3kor` | Credentials | Exit | Stdout lines | Normalized rows | Distinct keys | Key set equals seed |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `list` | `ls --region us-east-1 --custom-endpoint-url http://127.0.0.1:5055 s3://s3kor-obs/p/` | dummy key pair | 0 | 2500 | 2500 | 2500 | yes |
| `list-versions` | `ls --all-versions --region us-east-1 --custom-endpoint-url http://127.0.0.1:5055 s3://s3kor-obs/p/` | dummy key pair | 0 | 2500 | 2500 | 2500 | yes |
| `list-c1` | `ls -c 1 …` (rest as `list`) | dummy key pair | 0 | 2500 | 2500 | 2500 | yes |
| `list-c1000` | `ls -c 1000 …` | dummy key pair | 0 | 2500 | 2500 | 2500 | yes |
| `list-repeat-2` … `-5` | as `list` | dummy key pair | 0 each | 2500 each | 2500 each | 2500 each | yes |
| `list-no-credentials` | as `list` | none in env; IMDS disabled | 1 | 0 | — | — | — |
| `list-starved-env-endpoint` | as `list` | the retired smoke wrapper's credential-starved env | 2 | 0 | — | — | — |
| `list-starved-env-aws` | `ls --region us-east-1 s3://noaa-normals-pds/normals-hourly/` | the same starved env | 2 | 0 | — | — | — |
| `list-c0` | `ls -c 0 …` | dummy key pair | 2 | 0 | — | — | — |

"The retired smoke wrapper's credential-starved env" is the variable set recorded in
`../../smoke/_capability/list/receipt.md`: key, secret, token and container-credential variables and
`AWS_ROLE_ARN` empty, `AWS_SHARED_CREDENTIALS_FILE`, `AWS_CONFIG_FILE` and
`AWS_WEB_IDENTITY_TOKEN_FILE` pointed at `/nonexistent-by-harness`.

What the cases show, each from one run unless stated:

- The seven plain `ls` listings (`list`, `list-c1`, `list-c1000`, `list-repeat-2` to `-5`) each wrote
  exactly the 2,500 seeded keys to stdout, one per line: stdout was 30,250 bytes and its sha256 equals
  the seed digest, so the bytes were the sorted keys and nothing else. `-c 1` and `-c 1000` therefore
  produced the same stdout bytes as the default, on this fixture and at these settings.
- `list-versions` wrote 2,500 `<versionId> <key>` lines (42,750 bytes, sha256 `a64ab9a9…`, every
  version id `null` on this unversioned bucket); its stdout differs from the plain listings by
  construction, and after normalization its key set equals the seed set.
- In all eight listings the normalized keys came out in sorted order.
- The `Using custom endpoint [http://127.0.0.1:5055] on region [us-east-1]` notice appeared on
  **stderr** in every endpoint case that got past argument parsing
  ([`stderr.list.txt`](stderr.list.txt)); `-c 0` failed at parsing and printed only the parse
  error. No stdout carried the notice.
- [`endpoint-requests.log`](endpoint-requests.log) is the endpoint's own log of every `GET` on the
  bucket during the session: 24 request lines, all 200, with second-resolution timestamps and no
  duration, so it cannot show whether requests overlapped. Each of the seven `ls` listings made three
  ListObjectsV2 requests (`list-type=2&prefix=p/`, then two more adding `continuation-token`), and
  `list-versions` made three ListObjectVersions requests (`prefix=p/&versions=`, then two adding
  `key-marker` and `version-id-marker=null`). Requests are path-style, and none carries `max-keys`,
  `delimiter` or `encoding-type`. The log has no bucket GET beyond those 24, so the three failing
  cases that targeted the endpoint (`list-no-credentials`, `list-starved-env-endpoint`, `list-c0`)
  made no recorded bucket GET; the log does not cover other request types.
- With no credentials, the run exited 1 after the endpoint notice with
  `s3kor: error: listing s3://s3kor-obs: operation error S3: ListObjectsV2, get identity: get credentials: failed to refresh cached credentials, no EC2 IMDS role found, …`
  ([`stderr.list-no-credentials.txt`](stderr.list-no-credentials.txt)).
- Under the starved environment, both against the local endpoint and against AWS S3, the run exited 2
  with `s3kor: error: role ARN is not set` and no stack trace
  ([`stderr.list-starved-env-endpoint.txt`](stderr.list-starved-env-endpoint.txt),
  [`stderr.list-starved-env-aws.txt`](stderr.list-starved-env-aws.txt)). Whether the AWS case sent
  any packet was not captured; it printed nothing to stdout.
- `-c 0` was refused at argument parsing, exit 2
  ([`stderr.list-c0.txt`](stderr.list-c0.txt)).

Wall times are in `summary.json`; they are single samples against a local process and are not
measurements of anything. Peak memory was not collected for any case: unavailable, not zero.
