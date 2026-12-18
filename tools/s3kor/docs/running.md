# s3kor — running

How the current image is selected, how the adapter drives it, what has been run against it, and
the groundwork-era v0.0.37 record that the committed receipts describe. Canonical tested identity
lives in [`../data/tool.json`](../data/tool.json). Evidence labels, the status vocabulary and claim
`some-id` references are as in [`mechanism.md`](mechanism.md).

Two subjects appear on this page and each section says which: **v0.2.2** (`f6531dc`), the current
subject, and **v0.0.37** (`844fe3d`), the subject of the groundwork receipts under
[`../receipts/smoke/`](../receipts/smoke/) and of the `2026-09-scale-diagnostics` release rows.

## Current image: v0.2.2

[`../build/image.json`](../build/image.json) selects the official GoReleaser archive
`s3kor_0.2.2_Linux_amd64.tar.gz`, sha256
`d0ac96d21d0922d8551274b33285a754b19d2c08f946ba8e7b1446e228e01b92`, and the toolbox's
`s3kor_install` stage in [`../../../benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile)
installs its single static binary at `/usr/local/bin/s3kor`. No upstream container image or
Dockerfile was found in the channels checked (claim `no-upstream-image-or-dockerfile`); shared toolbox assembly is described in
[`tool-structure.md`](../../../docs/operating/tool-structure.md).

The stage was built alone on 2026-12-16; the installed binary's hash equals the archive member's,
and `--version` self-reports `0.2.2 f6531dcc7d4d63e1be856025a2adbd9ec37b3e28 2026-12-15T15:25:19Z`
(claims `reviewed-version-is-v0037`, `install-is-trivial`) [OBS
[`../receipts/observations-v0.2.2/image-identity/`](../receipts/observations-v0.2.2/image-identity/)].
The study's toolbox image ran v0.2.2 for the one release row on the
[tool page](../README.md#in-the-current-release).

## Adapter contract

[`../adapter/command.py`](../adapter/command.py) renders, after `/usr/local/bin/s3kor`:

| Mode | Argv |
| --- | --- |
| `list` | `ls --region <region> [--custom-endpoint-url <url>] s3://<bucket>[/<encoded-prefix>]` |
| `list-versions` | `ls --all-versions --region <region> s3://<bucket>[/<encoded-prefix>]` (refused with an endpoint: the replay instrument serves no ListObjectVersions) |

Every flag it emits exists in the v0.2.2 `ls --help` with the same meaning. The prefix is
percent-encoded as URL path data with `/` kept, because s3kor `url.Parse`-decodes its S3Uri: spelled
literally, a `#` or `?` listed the parent, `%2F` listed a different prefix and a stray `%` failed
setup, while the encoded spelling listed exactly the prefix in every probed case [OBS
[`../receipts/observations-v0.2.2/prefix-spelling/observation.md`](../receipts/observations-v0.2.2/prefix-spelling/observation.md);
a measured rerun with identical outcomes, recording wall clock and peak memory, is
[`../receipts/observations-v0.2.2/prefix-spelling-measured/observation.md`](../receipts/observations-v0.2.2/prefix-spelling-measured/observation.md)].
A prefix of unreserved characters and `/` is rendered as before. Disclosures that follow from the
version move:

- **`-c` is not emitted and not exposed.** On `ls` it sizes only the page buffer and changes
  neither request concurrency nor the output format (claim
  `transfer-concurrency-flags-not-listing`). The default invocation
  therefore runs with upstream's default buffer of 30 pages, where v0.0.37 hard-coded 50. That is a
  property of the subject, not a tuning choice; any row that runs v0.2.2 inherits it. Whether to
  expose `-c` as a capsule knob is an open owner decision, and if it is exposed it must be disclosed
  wherever such a row appears.
- **Every stdout line is a record.** v0.2.2 prints the custom-endpoint notice on stderr, so
  [`../adapter/normalize.py`](../adapter/normalize.py) no longer drops a first line shaped like it,
  as the v0.0.37-era adapter did. It refuses, in counting and normalization alike, an empty line and
  a `list-versions` line without a non-empty version id and key — shapes that v0.2.2's
  `aws.ToString` printing can produce from a malformed response.

The normalizer emits the key and `-` for size, ETag, mtime and storage class in both modes; neither
mode prints anything else.

## What has run at v0.2.2

No receipt exists for v0.2.2; its one release row, `s3kor.e51a39b221c9.s1`, is on the
[tool page](../README.md#in-the-current-release). Beyond that row, what exists is local
observation, not receipts, made on 2026-12-16 with direct `docker run` calls against a local
S3-compatible server (moto 5.1.4) holding a seeded, unversioned 2,500-key prefix
[OBS [`../receipts/observations-v0.2.2/local-endpoint/observation.md`](../receipts/observations-v0.2.2/local-endpoint/observation.md)]:

| Case | Exit | Result |
| --- | ---: | --- |
| `list`, the adapter's argv, dummy key pair | 0 | 2,500 keys, sorted, stdout equal to the seeded set's bytes; normalizer read 2,500 rows |
| `list-versions`, endpoint inserted by hand | 0 | 2,500 `null <key>` lines; normalized key set equal to the seeded set |
| `-c 1`, `-c 1000` | 0 | stdout byte-identical to the default on this fixture |
| `list` repeated four more times | 0 each | same bytes |
| no credential, IMDS disabled | 1 | fails while resolving the request's credentials; no recorded bucket GET beyond the successful listings' |
| retired credential-starved environment, local endpoint | 2 | `role ARN is not set`, no panic; no recorded bucket GET beyond the successful listings'; failing before listing dispatch is source-derived |
| retired credential-starved environment, AWS S3 | 2 | `role ARN is not set`, no panic; no request capture was made; failing before listing dispatch is source-derived |
| `-c 0` | 2 | refused at argument parsing |

What this does not cover: any run with a real credential against AWS S3, any listing longer than
three pages, the replay instrument, the benchmark worker, `--detect-region`, and `list-versions`
under the starved environment. Peak memory was not collected. It is not a completeness check and
not a measurement.

The study states in [`../data/tool.json`](../data/tool.json) describe v0.2.2 as follows: smoke
`ran` rests on these observations; verification is `blocked` because auditing a listing against a
reference manifest is not yet implemented in the harness (see
[`capsule-authoring.md`](../../../docs/operating/capsule-authoring.md) § Evidence rules, applied),
not because a verifier ran and failed; no verifier outcome from v0.0.37 carries over.

## What a credentialed run needs

s3kor cannot participate in an anonymous-only benchmark (claims `no-unsigned-listing-path`,
`credential-starved-listing-blocked`). It needs a credential that `aws-sdk-go-v2`'s default chain
resolves — environment variables, shared `credentials`/`config` files selected with `--profile`, or a
container or instance role [SRC s3kor.go:262-275 @ f6531dc]. A scoped, list-only credential is the
minimal grant. Quickstart with credentials present:

```sh
# Recursive list of a whole bucket:
s3kor --region us-east-1 ls s3://my-bucket
# List under a prefix:
s3kor --region us-east-1 ls s3://my-bucket/some/prefix/
# List all object versions and delete markers:
s3kor --region us-east-1 ls --all-versions s3://my-bucket
# Let s3kor discover the region itself (extra round trips):
s3kor --detect-region ls s3://my-bucket
```

Supplying `--region` avoids the region probe; there is no listing concurrency, page-size or hint
knob (see [`mechanism.md`](mechanism.md) § "Flags that touch a listing"). Benchmark eligibility is
`conditional` in [`../data/tool.json`](../data/tool.json).

## Groundwork at v0.0.37 (historical receipts)

Everything in this section describes the v0.0.37 subject and the image built for it, except two
groundwork-era attempts whose records do not establish a version (below). The receipts are
immutable and are not evidence about v0.2.2.

**Build.** The groundwork image was a multi-stage `go install
github.com/sethkor/s3kor@844fe3d7931fcca415c8b8a4e22f048886e6b82b` build (CGO off), built locally
and never pushed:

```sh
# build base:   golang@sha256:77f25981bd57e60a510165f3be89c901aec90453fd0f1c5a45691f6cb1528807 (golang:1.18-alpine)
# runtime base: alpine@sha256:6baf43584bcb78f2e5847d1de515f23499913ac9f12bdf834811a3145eb11ca1 (alpine:3.19)
# tool:         go install github.com/sethkor/s3kor@844fe3d7931fcca415c8b8a4e22f048886e6b82b
```

Image digest **`s3kor@sha256:b021869dfa78b7af85506a5d566ec6c7e7ed49d940b20d9e110a04fa5006f37c`**, arch
**arm64**. Because `go install` omits GoReleaser's ldflags, that binary self-reported
`dev-local-version none unknown`, and the receipts carry `--tool-version v0.0.37` as caller-supplied
metadata (claims `reviewed-version-is-v0037`, `reviewed-subject-pinned-commit`) [OBS
`../receipts/smoke/_build/first-exec.txt`; direct run, not wrapper-recorded]. Its live `--help`
showed `--all-versions` as the only `ls` flag and `--detect-region` where the v0.0.37 README said
`--auto-region` (claim `region-flag-doc-drift`). The comparative image prepared on 2026-08-10
replaced that build with the official v0.0.37 Linux amd64 archive, which the toolbox installed until
this retarget.

**Smoke: blocked, not skipped.** Anonymous, credential-starved (`CREDS=none`), enforced by the
retired wrapper. Both modes were blocked (claim `credential-starved-listing-blocked`):

| Mode | Invocation (argv after the image entrypoint `s3kor`) | Auth | Exit | Wall | Result | Receipt |
| --- | --- | --- | --- | --- | --- | --- |
| `list` | `ls --region us-east-1 s3://noaa-normals-pds` | anonymous | `2` | 0.058s | **BLOCKED** — panic at session build, 0 S3 requests | `../receipts/smoke/_capability/list/receipt.md` |
| `list-versions` | `ls --all-versions --region us-east-1 s3://noaa-normals-pds` | anonymous | `2` | 0.059s | **BLOCKED** — identical panic | `../receipts/smoke/_capability/list-versions/receipt.md` |

Both receipts: image
`s3kor@sha256:b021869dfa78b7af85506a5d566ec6c7e7ed49d940b20d9e110a04fa5006f37c`, bucket
`noaa-normals-pds` (us-east-1), manifest snapshot 2026-07-17 (sha256 `c78a…2adb`, 148,917 keys),
arch arm64 native, not emulated (claim `smoke-ran-arm64-native`). Memory (`peak_rss`,
`cgroup_peak_mem`) is `unavailable` — the process panicked at startup; this is not zero and not a
finding about the tool.

Observed panic (both modes, verbatim from `stderr.txt`, 456 bytes) [RUN]:

```
panic: WebIdentityErr: role ARN is not set

goroutine 1 [running]:
github.com/aws/aws-sdk-go/aws/session.Must(...)
	/go/pkg/mod/github.com/aws/aws-sdk-go@v1.30.16/aws/session/session.go:326
main.getAwsSession()
	/go/pkg/mod/github.com/sethkor/s3kor@v0.0.37/s3kor.go:190 +0x1b4
main.switchCommand({0x5fbf44, 0x2})
	/go/pkg/mod/github.com/sethkor/s3kor@v0.0.37/s3kor.go:204 +0x78
main.main()
	/go/pkg/mod/github.com/sethkor/s3kor@v0.0.37/s3kor.go:269 +0x16c
```

The wrapper emptied the AWS key, secret, token and role variables and pointed
`AWS_WEB_IDENTITY_TOKEN_FILE` and the shared credential and config files at a nonexistent path.
aws-sdk-go v1.30.16 with `SharedConfigEnable` read a token file with an empty `AWS_ROLE_ARN` as
`WebIdentityErr: role ARN is not set`, and `session.Must` turned it into a panic in
`getAwsSession()`, before command dispatch, so it was identical for both modes and issued no S3
request (claim `session-build-panic`, which records that v0.2.2 no longer panics). The verifier was
not run: there was no output to verify.

**Authenticated diagnostic attempts.** Three later `list` attempts under
[`../receipts/smoke/list/`](../receipts/smoke/list/) ran authenticated on x86_64, argv
`ls --region us-east-1 s3://noaa-normals-pds/normals-hourly/`, each exit 0 with 118,254 bytes of
stdout; `attempt-3/collected.json` records 2,549 rows. Only `attempt-3/result.json` records a tool
version, v0.0.37 (subject image `sha256:47bb8166…`). Attempts 1 and 2 record no version and ran a
different subject image (`sha256:765aa9c3…`); matching output does not establish which binary they
ran, so they are groundwork-era runs, not v0.0.37 evidence. All three are diagnostic `result.json`
attempts, not receipts, and no verifier verdict exists for any of them.

**Adapter self-test.** The adapter was self-tested on synthetic fixtures for both modes, including
keys containing spaces [OBS `../receipts/smoke/_adapter/self-test.txt`; host self-tests].

**Historical reproduction.** The receipts were produced by the retired shared wrapper; each receipt
keeps its exact original invocation, which is not runnable in the current checkout. New comparative
attempts use the toolbox and campaign worker in [`benchmark/README.md`](../../../benchmark/README.md).
A rerun adds a new record rather than editing an existing one.

## Architecture matrix

| Channel | amd64 | arm64 | Notes |
| --- | --- | --- | --- |
| Upstream published image | — | — | none found in the channels checked |
| GoReleaser release archives, v0.2.2 | native | native | Linux also 386, armv6, armv7; Darwin amd64 and arm64; Windows amd64 and arm64 (claim `amd64-native-support`) |
| Source build (Go) | native | native | pure Go, CGO off |

The v0.2.2 observations ran the amd64 image on an amd64 host. Of the groundwork, the v0.0.37
anonymous capability probes ran natively on arm64 (claim `smoke-ran-arm64-native`) and the
authenticated diagnostic attempts (only the third records v0.0.37) on x86_64.
