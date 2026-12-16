# aws-cli 2.44.1 — bounded-delta record

Subject: aws-cli **2.44.1**, git tag `2.44.1`, commit
`11e51128086d2bb175603b1bd8e002c6875deac5` (short `11e5112`), released
2026-12-15. Previous subject: 2.36.1, commit `12d962d`, whose source-first
derivation is [`../report.md`](../report.md). This record describes how the
capsule was moved from 2.36.1 to 2.44.1 and what bounds that move.

## Freezing the subject

- **Latest stable release, checked 2026-12-16.** `git ls-remote --tags
  https://github.com/aws/aws-cli.git` lists `2.44.1` as the highest `2.x`
  release tag. `2.44.0-credsd-preview` and `2.43.0-credsd-preview` also exist;
  they are preview tags, not releases, and were excluded. The unversioned
  installer `awscli-exe-linux-x86_64.zip` served the same object as the
  versioned 2.44.1 archive that day (same length, 80,732,970 bytes, and same
  ETag), so the "current" channel and the tag agree.
- **Tag versus commit.** aws-cli's release tags are annotated. `refs/tags/2.44.1`
  names tag object `e4cdc8ac7ddfbe9f4afb1b133a9182961319784c`; its peeled
  commit (`refs/tags/2.44.1^{}`) is `11e51128086d2bb175603b1bd8e002c6875deac5`,
  "Bump version to 2.44.1". The same holds at the previous pin:
  `refs/tags/2.36.1` is tag object `2e097e5668284126e00382f246409f7247d05b04`,
  which points at commit `12d962d239b9fd0669951c4d27dc366388abba2d`. The capsule
  recorded the commit, which is the right thing to record because source
  anchors resolve against a tree; `2e097e5` is not a commit and has no tree.
  This record follows the same convention and records `11e5112`.
- **Release artifact.** `https://awscli.amazonaws.com/awscli-exe-linux-x86_64-2.44.1.zip`,
  sha256 `d0117b7eb21882a67ff52e43dcf0a3c8f15153a1142a8b9756219501ec9be702`.
  Its detached signature `…-2.44.1.zip.sig` verified with `gpg --verify` as a
  good signature from "AWS CLI Team <aws-cli@amazon.com>", primary key
  fingerprint `FB5D B77F D5C1 18B8 0511 ADA8 A631 0ACC 4672 475C`; the key was
  fetched from `keyserver.ubuntu.com` by that fingerprint, which is the one AWS
  documents for the installer. The 2.36.1 archive re-downloaded the same day
  still hashes to the pinned
  `6b36b85980ab783db7ba0ff24ebb85924682fa6da1db7ca3c2fa6f27083c0f52`.
- **Frozen checkouts.** A blob-less clone of `aws/aws-cli` was checked out
  detached at `11e5112`, with a second worktree detached at `12d962d` for the
  diff. Every anchor below was read at one of those two commits.

## Method: a bounded delta, and why

Between `12d962d` and `11e5112` there are 538 commits and roughly 104 release
tags. `git diff --stat` touches 6,567 files, but almost all of that is service
models, generated examples and new command families (`amplifygen3`,
`agentregistry`, `lambdaweb`, `cloudfront sign`) that the listing path never
loads. The decision rests on which files the **listing path** loads and whether
they changed.

**Byte-identical at the two commits** (no diff at all):

- the paginator engine, [SRC awscli/botocore/paginate.py @ 11e5112], and the
  CLI's pagination customisation, [SRC awscli/customizations/paginate.py @ 11e5112];
- the output formatters, [SRC awscli/formatter.py @ 11e5112] and [SRC awscli/text.py @ 11e5112];
- the response parser, [SRC awscli/botocore/parsers.py @ 11e5112];
- the retry quota bucket, [SRC awscli/botocore/retries/quota.py @ 11e5112]
  (the vendored botocore has no legacy `retryhandler.py` or `_retry.json` at
  either commit; `standard` and `adaptive` are the only retry modes);
- the S3 paginator model, [SRC awscli/botocore/data/s3/2006-03-01/paginators-1.json @ 11e5112],
  and the S3 endpoint rule set,
  [SRC awscli/botocore/data/s3/2006-03-01/endpoint-rule-set-1.json @ 11e5112];
- the `s3` file generator, [SRC awscli/customizations/s3/filegenerator.py @ 11e5112].

**Changed but not on the listing path's behaviour**, read in full:

- `awscli/customizations/s3/subcommands.py`: the diff adds `--tags` to the
  transfer commands, `--upload-id`/`--part-number` to `presign`, an `mb`
  description, a same-prefix guard for `mv`, and `--no-follow-symlinks`
  wording. `ListCommand` is untouched: it still drives the `list_objects_v2`
  paginator with `PageSize` from `--page-size`
  [SRC awscli/customizations/s3/subcommands.py:800,867-875,932-939 @ 11e5112].
- `awscli/customizations/s3/factory.py`: `s3 ls` builds its botocore client
  through this module's `ClientFactory` [SRC awscli/customizations/s3/subcommands.py:790-797 @ 11e5112],
  and that class is byte-identical at the two commits
  [SRC awscli/customizations/s3/factory.py:109-126 @ 11e5112]
  [SRC awscli/customizations/s3/factory.py:36-53 @ 12d962d]; the diff to the
  module is CRT constants and `TransferManagerFactory`, which only the transfer
  commands call. `S3Command` and `ListCommand` are identical line for line
  (old 772–976, new 790–994).
- `awscli/customizations/s3/{s3handler,results,subscribers,transferconfig,utils}.py`
  and `awscli/s3transfer/crt.py`: transfer handlers, CRT transfer client and
  upload/download subscribers. Neither the `s3 ls` nor the `s3api list-*` path
  reaches them.
- `awscrt` (0.35.0 → 0.38.1) is still reachable from a listing in one case:
  SigV4a signing. `s3v4a` maps to `CrtS3SigV4AsymAuth`
  [SRC awscli/botocore/auth.py:953,956 @ 11e5112]
  [SRC awscli/botocore/auth.py:946,949 @ 12d962d], which signs through
  `awscrt`; the S3 rule set selects it for multi-region access point ARNs.
  Unsigned requests and ordinary SigV4 (`s3v4` → the pure-Python
  `S3SigV4Auth`) do not touch `awscrt`, and the adapter lists plain bucket
  names, anonymously by default. So the exclusion holds for the path this
  study runs; the CRT signing delta between 0.35.0 and 0.38.1 was not audited
  and is out of bounds for an MRAP listing.
- The S3 service model: the `ListObjectsV2`, `ListObjects` and
  `ListObjectVersions` operations and every shape reachable from their inputs
  and outputs are identical except the `ObjectStorageClass` enum, which gains
  `AWS_BACKUP_WARM` and `AWS_BACKUP_LOW_COST_WARM`. botocore does not validate
  enums on output, so this changes nothing a listing parses. The only S3
  paginator change, in `paginators-1.sdk-extras.json`, is to `ListParts`.
- `awscli/botocore/utils.py`: the S3 region redirector's predicate is moved
  into `is_redirect_response` unchanged, and a redirect now registers a
  User-Agent feature id. `awscli/botocore/serialize.py`: host-label values are
  validated, but none of the three list operations has a `hostLabel` member.
  `awscli/botocore/client.py`: a handler that invalidates cached credentials on
  `ExpiredToken`, reachable only on signed runs.
  `awscli/utils.py`: IMDS region lookup reads `placement/region`; the adapter
  always passes `--region`. `awscli/telemetry.py`: a new
  `AWS_CLI_SESSION_ID_DISABLED` opt-out for the session database.
  `awscli/clidriver.py`, `argparser.py`, `argprocess.py`: a `--help` alias and
  "did you mean" suggestions for unknown options.
- Runtime: the frozen executable moves from Python 3.14.6 to 3.14.10 and
  `awscrt` from 0.35.0 to 0.38.1 (`pyproject.toml`); `urllib3` stays at 2.6.3
  in the portable-executable lock file at both commits
  [SRC requirements/download-deps/portable-exe-lock.txt:208 @ 11e5112]
  [SRC requirements/download-deps/portable-exe-lock.txt:190 @ 12d962d].

**Dependencies, and what this bound covers.** The vendored botocore is part
of this tree (`awscli/botocore/`), so its changes are in the diff above and were
read: retries, HTTP session, endpoint, client, config provider, serializer,
signers, utils. `urllib3` is not vendored; the lock file pins 2.6.3 at both
commits, but that is the build's declared input, not a reading of the bytes in
the frozen executable, which was not unpacked. The frozen CPython moves from
3.14.6 to 3.14.10 (self-reported by both builds); `http.client`, `ssl` and
`socket` changes inside that patch range were **not** audited. So "unchanged"
in this record means unchanged in aws-cli's own code and its vendored botocore;
the HTTP stack beneath them is unchanged by declaration (urllib3) or unaudited
(CPython), and the paired adapter and fault-probe observations are the only
check on it.

**Client setup: CA-bundle validation (changed, not reachable by the study).**
At `11e5112` the endpoint creator validates the TLS verification value: an
empty or whitespace-only string from `--ca-bundle`, config `ca_bundle`,
`AWS_CA_BUNDLE` or `REQUESTS_CA_BUNDLE` now raises `InvalidConfigError` when
any client, the listing clients included, is built
[SRC awscli/botocore/endpoint.py:436-461 @ 11e5112]; at `12d962d` the value
was returned unchecked [SRC awscli/botocore/endpoint.py:436-447 @ 12d962d]
(upstream PR #10497, first released in 2.36.6). The adapter emits no `--ca-bundle`, the
capsule declares no functional environment, and the benchmark worker gives
the subject a fixed environment (`PATH`, `HOME`, locale,
`AWS_EC2_METADATA_DISABLED`, region and the credential pass-through; see
`SUBJECT_ENV` and `subject_env` in `benchmark/src/benchmark/measure.py`) with
none of these variables, so a study run cannot trigger it. It is a
configuration-error path, not a listing behaviour.

**File-by-file, vendored botocore request path** (`awscli/botocore/`,
`12d962d` against `11e5112`):

| File | State | Listing relevance |
| --- | --- | --- |
| `endpoint.py` | changed | CA-bundle validation (above); `DEFAULT_TIMEOUT`, `MAX_POOL_CONNECTIONS` and the send/retry loop unchanged |
| `httpsession.py` | changed | Delta 2 |
| `args.py` | identical | — |
| `client.py` | changed | retry registration unchanged in effect; credential invalidation on `ExpiredToken` (signed runs only) |
| `retries/standard.py` | changed | Delta 1 |
| `retries/{adaptive,base,bucket,quota,special,throttling,__init__}.py` | identical | — |
| `retryhandler.py`, `data/_retry.json` | absent at both | v2 has no legacy retry mode |
| `auth.py` | changed | Bearer auth now requires HTTPS; the `s3v4`/`s3v4a` mapping is unchanged |
| `crt/auth.py` | identical | — |
| `signers.py` | changed | records the signing access key in the request context (signed runs only); CloudFront signer additions |
| `awsrequest.py` | changed | `response_class` reset on every request; matters only for `Expect: 100-continue` uploads |
| `regions.py` | identical | — |
| `endpoint_provider.py` | changed | rule sets accept a `serviceId` field |
| `data/s3/2006-03-01/endpoint-rule-set-1.json` | identical | — |
| `data/endpoints.json`, `data/partitions.json` | changed | no new partition; `aws` gains region `me-west-1` (partitions.json) and `sa-west-1` (both files), endpoints.json adds service entries in every partition and changes the `aws` partition's `s3` entry; the S3 endpoint rule set, not this legacy data, resolves the listing endpoint |
| `session.py`, `hooks.py`, `handlers.py`, `response.py`, `parsers.py`, `paginate.py` | identical | — |
| `config.py`, `configprovider.py`, `serialize.py`, `utils.py`, `useragent.py`, `compat.py` | changed | read above; only the `configprovider.py` retry defaults touch listing behaviour |

**Changed on the listing path** — two areas, below. They are small,
self-contained, and reviewable as a diff, so a full blind re-derivation of the
unchanged engine would re-read identical bytes. That is the reason for a
bounded delta rather than a full re-derivation.

## Delta 1 — the standard retry mode changed its defaults (behaviour change)

At 2.36.1 the standard retry handler had two implementations selected by
`NEW_RETRIES_ENABLED`, which was false unless the opt-in environment variable
`AWS_NEW_RETRIES_2026` was set to `true`
[SRC awscli/botocore/configprovider.py:24-31 @ 12d962d]. Without it, the legacy
branch ran: a retry quota checker with no throttling detector, an
`ExponentialBackoff()` whose delay is `rand(0,1) * min(2 ** (attempt-1), 20)`
seconds for every retryable error, and retry costs of 5 tokens per retry and 10
per timeout [SRC awscli/botocore/retries/standard.py:83-94,396-401,641-647,661-670 @ 12d962d].
The config default for `max_attempts` was 3 [SRC awscli/botocore/configprovider.py:152-153 @ 12d962d].

Upstream made the updated behaviour the default and removed the opt-in in
2.40.0 (commit `8978509`, PR #10808). At 2.44.1:

- The `NEW_RETRIES_ENABLED` switch is gone; `retry_mode` still defaults to
  `standard`, and the `max_attempts` config default is now unset
  [SRC awscli/botocore/configprovider.py:144-145 @ 11e5112], so when nothing is
  configured the handler resolves it per service, 3 for S3
  [SRC awscli/botocore/args.py:482-496 @ 11e5112]
  [SRC awscli/botocore/retries/standard.py:39-43,47-55 @ 11e5112].
  **Maximum attempts for an S3 listing request is therefore 3 at both pins.**
- **Backoff.** The delay is `rand(0,1) * min(base_scale * 2 ** (attempt-1), 20)`,
  with `base_scale` 1 s for throttling errors and 0.05 s otherwise, and an
  `x-amz-retry-after` header can raise it by up to 5 s
  [SRC awscli/botocore/retries/standard.py:348-361,396-411,413-425 @ 11e5112].
  S3's `SlowDown` is a throttling code at both pins
  [SRC awscli/botocore/retries/standard.py:511,526 @ 11e5112]
  [SRC awscli/botocore/retries/standard.py:501,516 @ 12d962d], so its backoff
  base stays at 1 s; a 500, a non-`SlowDown` 503, a connection error or a read
  timeout now backs off from 50 ms instead of 1 s.
- **Retry quota.** The bucket still starts at 500 tokens
  [SRC awscli/botocore/retries/quota.py:7 @ 11e5112]. A throttling retry costs
  5 and every other retry, timeouts included, costs 14
  [SRC awscli/botocore/retries/standard.py:721-724,738-742 @ 11e5112]. Before,
  timeouts cost 10 and other retries 5. An `aws` process that hits sustained
  non-throttling faults therefore exhausts its quota after about 35 retries
  rather than about 100 (or about 50 timeouts) — a source reading of the
  constants, not an observation.
- **What is retried.** Two checkers join the standard conditions: an HTTP 429
  whose error code matches no modeled error is a throttling error and is
  retried, and `ExpiredToken`/`ExpiredTokenException` are retried
  [SRC awscli/botocore/retries/standard.py:542-569,572-583,676-700 @ 11e5112].
  The transient set is unchanged: `RequestTimeout`,
  `RequestTimeoutException`, `PriorRequestNotComplete`, HTTP 500/502/503/504,
  and connection errors [SRC awscli/botocore/retries/standard.py:467-473 @ 11e5112].
- The first attempt's `amz-sdk-request` header now carries `max=<n>`.

**Observed** `[OBS retry-probe]`
([`../../receipts/observations-2.44.1/observation.md`](../../receipts/observations-2.44.1/observation.md) § 3):
against a local stand-in that answers every request with HTTP 500, both
versions made three requests and exited 254; the gaps between attempts were
0.81 s and 1.37 s at 2.36.1 and 0.035 s and 0.118 s at 2.44.1. Against an
empty-body HTTP 429, 2.36.1 made one request and 2.44.1 made three. Single
draws of a jittered delay, one run per cell, on a stand-in that is not S3.

## Delta 2 — content-length enforcement: changed twice, net unchanged

At 2.36.1 botocore called `urlopen` without `enforce_content_length`
[SRC awscli/botocore/httpsession.py:470-479 @ 12d962d], so the bundled
urllib3's own default applied. That default is `True` in urllib3 2.x (read from
the urllib3 2.6.3 release, `connectionpool.py` `_make_request` and
`response.py` `HTTPResponse.__init__`; external source, not an aws-cli anchor).
A non-streaming response — every `ListObjects*` page — is read in full inside
`send` [SRC awscli/botocore/httpsession.py:488-493 @ 12d962d], so a body shorter
than its `Content-Length` raised urllib3's `IncompleteRead`, a `ProtocolError`,
which botocore turns into `ConnectionClosedError`
[SRC awscli/botocore/httpsession.py:508-509 @ 12d962d], a retryable connection
error.

2.38.1 (`ba7948e`, PR #10622) passed `enforce_content_length=False`
unconditionally, to restore botocore's own check on streamed downloads; for
non-streaming bodies that removed the only check, and a truncated listing page
was accepted. 2.43.3 (`38195ec`, PR #11012) made it
`enforce_content_length=not request.stream_output`
[SRC awscli/botocore/httpsession.py:470-484,493-498,513-514 @ 11e5112]; its
changelog entry calls the intervening behaviour a regression in which "a
connection dropped while reading such a response could cause a command to
succeed with missing or empty output".

Both pinned versions are on the enforcing side. The regression window, 2.38.1
through 2.43.2, is outside both pins, so this does not change any claim about
2.36.1 or 2.44.1; it matters to anyone running a version inside that window.
**Observed** `[OBS retry-probe]`: a local stand-in that sends a 200 with a
`Content-Length` 200 bytes past the body and then closes made both versions
make three attempts (two retries) and exit 255 with `ConnectionClosedError` from
`IncompleteRead`, printing no rows.

## Timeouts and connection pool: unchanged

`DEFAULT_TIMEOUT = 60` and `MAX_POOL_CONNECTIONS = 10` are the same lines at
both commits [SRC awscli/botocore/endpoint.py:38-39 @ 11e5112], and the installed
help still documents a 60-second default for `--cli-read-timeout` and
`--cli-connect-timeout` (`[OBS build]`).

## CLI surface and the adapter

The installed help of `s3 ls`, `s3api list-objects-v2`, `s3api list-objects`,
`s3api list-object-versions` and the global page was captured for both versions
from the toolbox's `aws_cli_install` stage with `mandoc` added in a throwaway
container, since the capsule image has no man renderer and its `help`
exits 255 (from 2.44.1 `--help` does too, as a new alias for `help`).
The option sets are identical apart from one new global `--help` flag, and
`--output` offers the same six formats. Every flag `adapter/command.py` emits
(`--bucket`, `--region`, `--prefix`, `--delimiter`, `--query`, `--output
text|json|yaml-stream`, `--no-sign-request`, `--endpoint-url`, `--recursive`)
exists at 2.44.1, so the adapter needed no change. All nine adapter modes ran
on both images over `s3://noaa-normals-pds/normals-hourly/` and normalised to
identical digests; raw output was byte-identical in eight modes and differed in
`s3api-v2-yamlstream` only in the server-issued continuation tokens, as the
line-by-line comparison kept beside the hashes shows (`[OBS adapter-modes]`).

## What this bound does not do

It does not re-read the anchors and conclusions of the 2.36.1 derivation on
files that did not change: if a claim was wrong at 2.36.1 it is still wrong
here. It does not sweep the 538 commits for behaviour the old question set
never asked about, beyond the listing-path files named above. It does not
measure anything: the retry and truncation probes are against a local stand-in,
one run per cell, and nothing here is a scale or throughput observation.

## Disclosure

Before this derivation was written, a repository-wide search for the old
version string printed single matching lines from the existing capsule pages,
including two ledger statements that name the 2.36.1 version and commit. No
existing page was otherwise opened before this record was drafted.
