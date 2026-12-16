# s3kor v0.2.2 — full re-derivation

Subject: s3kor **v0.2.2**, git tag `v0.2.2`, commit
`f6531dcc7d4d63e1be856025a2adbd9ec37b3e28` (short `f6531dc`), GitHub release published
2026-12-15T15:33:21Z, not a pre-release. Previous subject: v0.0.37, `844fe3d` (2021-10-02), whose
derivation is [`../report.md`](../report.md). This record describes how the capsule was moved from
v0.0.37 to v0.2.2.

Source anchors below name a path, a line range and a short commit, and resolve against a checkout of
`https://github.com/sethkor/s3kor` at that commit.

## Freezing the subject

Checked on 2026-12-16 at 11:46 UTC:

- The release list on GitHub names `v0.2.2` as *Latest*; the tag is a lightweight tag on
  `f6531dc`, and the default branch `master` was at the same commit — no commits past the tag.
- Releases since v0.0.37: v0.1.0 (2026-12-15T01:52Z), v0.1.1, v0.1.2, v0.2.0 (05:29Z), v0.2.1
  (14:06Z) and v0.2.2 (15:33Z), six releases inside fourteen hours.
- `git log v0.0.37..v0.2.2` holds 22 commits. One is from 2022-06-15 (custom-endpoint
  documentation, #25); the other 21 are dated 2026-12-14 and 2026-12-15, numbered #21 to #68.
  `git diff --stat v0.0.37 v0.2.2` changes 47 files (+4985 −899); the non-test Go sources alone
  change 16 files (+1423 −721).
- Release artifact selected: `s3kor_0.2.2_Linux_amd64.tar.gz`, sha256
  `d0ac96d21d0922d8551274b33285a754b19d2c08f946ba8e7b1446e228e01b92` (the digest GitHub reports
  for the asset; see [Build and image identity](#build-and-image-identity) for the local check).

The revival is recent and concentrated: after a gap from October 2021 (and one documentation
commit in June 2022), all functional change between the two pins landed in two days and was
released as six versions within one day. The pin is correspondingly likely to go stale soon; the
next reconcile should start from `git log v0.2.2..master`.

## Method: why a full re-derivation, not a bounded delta

The listing path did not change in one place. The SDK moved from `aws-sdk-go` (v1) to
`aws-sdk-go-v2` (#60), which replaces the client type, the paginator, credential and region
resolution, retry configuration and error types; session construction, logging, exit codes, error
reporting and the `--concurrent` flag were rewritten in separate pull requests (#49, #50, #53). A
diff of `list.go` alone (+98 −66) is reviewable, but the behaviour of a listing now also depends on
`s3kor.go`, `common.go`, `concurrency.go` and `errors.go`, all rewritten or new, and on SDK v2
defaults the old capsule never read. So the listing path was read whole at `f6531dc` — CLI entry,
client and credential construction, region resolution, request issuance, pagination, the per-page
hand-off to the printer, retries, error reporting and exit — before the existing capsule pages were
opened. The v0.0.37 source was then diffed only to state what changed.

What this does not cover: `cp`, `sync` and `rm` were not read beyond the shared flag and session
code, because the study drives only `ls`. SDK v2 internals were not read; where a statement depends
on an SDK default (for example how the credential chain fails when it finds nothing), it is stated
from a local observation or left open, not inferred from SDK source. The derivation was one reader,
not a reader fan-out: the listing path is about 1,000 lines across six files.

## The listing path at v0.2.2

### CLI surface

`ls` takes `--all-versions`, the new `-c/--concurrent` and one required `S3Uri`
[SRC s3kor.go:44-47 @ f6531dc]. Global flags are `--custom-endpoint-url`, `--profile`, `--region`,
`--detect-region`, `--verbose` and the new `--log-file` [SRC s3kor.go:29-34 @ f6531dc]. `-c` is the
shared `concurrentFlag`, default `DefaultConcurrent` = 30, accepting only an integer of at least 1
[SRC concurrency.go:13; concurrency.go:20-29; concurrency.go:34-38 @ f6531dc]. `-h` is now an alias
of `--help` [SRC s3kor.go:299-301 @ f6531dc]. The version string is
`version + " " + commit + " " + date` [SRC s3kor.go:373 @ f6531dc], filled by GoReleaser ldflags
[SRC .goreleaser.yml:14-15 @ f6531dc].

### Session, credentials, endpoint

`getAwsSession` calls `config.LoadDefaultConfig` with a retryer, an optional region and an optional
profile [SRC s3kor.go:262-275 @ f6531dc]. The listing client is made by `awsSession.s3Client`, which
sets `BaseEndpoint` from `--custom-endpoint-url`, forces path-style addressing whenever any base
endpoint is set (the flag, or one the SDK config loaded — a profile's `endpoint_url` or the
`AWS_ENDPOINT_URL*` variables, as the README says [SRC README.md:119-122 @ f6531dc]) and sets
`UseAccelerate` [SRC s3kor.go:199-212 @ f6531dc]; not every client is (the region probe's anonymous
client is built directly with `s3.NewFromConfig` [SRC common.go:59-62 @ f6531dc], as is one in the
copy path [SRC multicopy.go:210 @ f6531dc]). `s3Client` never sets credentials, so every listing
request is signed with whatever the default chain resolves. There is still no flag or code path that
lists unsigned. The single `aws.AnonymousCredentials` use left in the non-test sources is the
HeadBucket region probe below, and that client is returned to the lister only together with an error
[SRC common.go:57-71 @ f6531dc]; the anonymous client in the S3-to-S3 copy download that v0.0.37 had
is gone. The README states credentials as a requirement [SRC README.md:14-15 @ f6531dc].

With `--custom-endpoint-url` the region is `--region` if given, else the literal `customendpoint`
[SRC s3kor.go:224-243 @ f6531dc]; the same placeholder applies when a profile or environment
endpoint is in use and no region is configured [SRC s3kor.go:254-260 @ f6531dc]. The
"Using custom endpoint" notice is now written to **stderr** [SRC s3kor.go:234 @ f6531dc]; at v0.0.37
it was `fmt.Printf` to stdout, ahead of the keys [SRC s3kor.go:166 @ 844fe3d].

Configuration errors are returned, not panicked: `getAwsSession` returns the error and
`switchCommand` wraps it as a setup error, exit 2 [SRC s3kor.go:305-311 @ f6531dc]. At v0.0.37
`session.Must` panicked on a session error [SRC s3kor.go:179-197 @ 844fe3d].

### Region resolution

`checkBucket` returns the plain client with no probe when `--detect-region` is off and the loaded
config has a region (from `--region`, the environment or the profile)
[SRC common.go:38-42 @ f6531dc]. Otherwise it calls `GetBucketLocation` with the session's
credentials and, on any error other than `NoSuchBucket`, falls back to an **unsigned** `HeadBucket`
whose client drops the custom endpoint, reading `X-Amz-Bucket-Region`
[SRC common.go:44-75 @ f6531dc]. A failure of both probes is a setup error (exit 2)
[SRC s3kor.go:322-328 @ f6531dc]. The comment above `checkBucket` still says "HeadObject"; the call
is `HeadBucket` [SRC common.go:36-37; common.go:64 @ f6531dc]. The `--region` help text is the bare
"AWS region", and the README's region section presents `--detect-region` as the alternative to
`--region` [SRC README.md:149-150 @ f6531dc]; neither says that detection also runs, without the
flag, whenever no region is configured anywhere. The README now names the flag correctly
(`--detect-region`); the `--auto-region` spelling the groundwork recorded at v0.0.37 is gone.

### Request issuance and pagination

`ls` builds one `ListObjectsV2Input` with the bucket and, if the URI has a path, a `Prefix`; no
`Delimiter`, `MaxKeys`, `StartAfter` or `EncodingType` is set [SRC list.go:198-208 @ f6531dc]. It is
driven by SDK v2's `NewListObjectsV2Paginator` in one loop that calls `NextPage` once per iteration
and stops at the first error [SRC list.go:212-225 @ f6531dc]. s3kor issues no LIST request outside
that loop (the region probes are a separate, earlier request path; see
[Region resolution](#region-resolution) above) and starts the next `NextPage` only after the
previous one returned, so continuation tokens
chain serially; that each `NextPage` call is one blocking request is an aws-sdk-go-v2 property this
record did not audit, consistent with the local endpoint's three requests per three-page listing.
`--all-versions` does the same with
`NewListObjectVersionsPaginator` [SRC list.go:138-168 @ f6531dc], whose `NextPage` gets
`context.Background()` rather than the lister's cancellable context [SRC list.go:159 @ f6531dc]. The
URI is parsed with `url.Parse`, so a prefix carrying `?`, `#` or a `%` escape is read as URL syntax,
not as key bytes [SRC list.go:267-276; list.go:206-208 @ f6531dc].

### What `-c` bounds on `ls`

`ls` passes `*lsConcurrent` as `threads` [SRC s3kor.go:322-324 @ f6531dc]. In the lister `threads`
is used for exactly two things: the capacity of the page channel the printer reads
[SRC list.go:244-248 @ f6531dc] and the capacity of a size channel `ls` never writes
[SRC list.go:279-284 @ f6531dc]. It does not bound request concurrency, which stays one. It does not
bound memory either: each non-empty page is handed to a **new goroutine** that blocks sending it
into the channel [SRC list.go:221-224; list.go:110-115 @ f6531dc], and the paginator loop does not
wait for it. While the printer keeps up, at most `-c` pages wait in the channel; when it falls
behind, pages accumulate in blocked goroutines with no limit until `bl.wg.Wait()` at the end of the
listing [SRC list.go:227 @ f6531dc]. The README's account — "`ls` reads the listing one page at a
time, so for it the value only sets how many pages are buffered" [SRC README.md:152-155 @ f6531dc] —
is accurate about the channel and silent about the goroutines. At v0.0.37 the value was the literal
`50` in `switchCommand` and `ls` had no flag [SRC s3kor.go:214-216 @ 844fe3d]; the default
invocation's buffer is now 30.

`-c` changes neither request concurrency nor the output format. It is not shown to leave output bytes
unchanged in general — the page hand-off just below is unordered — and byte equality across `-c`
values was observed only for the recorded fixture and settings. It is not a listing-concurrency
knob, and the adapter does not expose it (see [Adapter](#adapter-against-the-real-cli)).

Because each page is sent by its own goroutine, two pages waiting to be sent can be delivered in
either order: the source does not guarantee that keys print in listing order **across pages**.
Within a plain `ls` page the order is kept [SRC list.go:180-196 @ f6531dc]. In `--all-versions`
each page is rebuilt as all of its versions followed by all of its delete markers
[SRC list.go:68-87 @ f6531dc], so within a page that mode does not keep the response's interleaved
order either. The same holds at v0.0.37. Neither affects a key-set comparison.

### The printer and the old shutdown race

`List` now makes the buffered channel *before* starting the printer goroutine, and waits on a
dedicated `printed` channel rather than on the lister's WaitGroup [SRC list.go:240-265 @ f6531dc].
At v0.0.37 `List` started the printer first and only then replaced `bl.objects`, and the printer's
`wg.Done` shared the lister's WaitGroup with an `Add(1)` issued after the listing returned
[SRC list.go:153-170; list.go:215-234 @ 844fe3d]. In v0.2.2 the channel the printer ranges over is
the one the lister closes [SRC list.go:199-200; list.go:244-253 @ f6531dc], and the WaitGroup counts
only page goroutines. The source no longer has the ordering that made the old race possible.
Whether any hang, panic, or lost or duplicated row can still occur in the hand-off at scale is a
runtime question this record does not settle.

### Output

`ls` prints one line per object with `fmt.Println(key)`; `--all-versions` prints
`"<versionId> <key>"` [SRC list.go:180-196 @ f6531dc]. Nothing else reaches stdout on the `ls` path
at v0.2.2: the endpoint notice, errors and the log-file notice go to stderr
[SRC s3kor.go:234; s3kor.go:165-167; errors.go:87-102 @ f6531dc]. At v0.0.37 a listing error was
also printed to stdout before `logger.Fatal` [SRC list.go:198-211 @ 844fe3d]. Go's `os.Stdout` is
unbuffered, so each key is one `write(2)`. Keys are printed as the SDK decoded them; a key containing
a newline cannot be framed.

The printer now reads fields through `aws.ToString` [SRC list.go:185; list.go:191 @ f6531dc] where
v0.0.37 dereferenced pointers [SRC list.go:159; list.go:165 @ 844fe3d]. Where v0.0.37 would have
panicked on a nil pointer, v0.2.2 prints:

- in `ls`, an entry with no `Key`: an empty line;
- in `--all-versions`, an entry with no `VersionId`: a space followed by the key;
- in `--all-versions`, an entry with a `VersionId` but no `Key`: the id followed by a space;
- in `--all-versions`, an entry with neither: a lone space.

The API model marks these response fields optional, so this record does not claim such entries
never occur. The adapter requires a non-empty key in `ls` and a non-empty version id, one space and
a non-empty key in `--all-versions`, and refuses every shape above rather than skipping it (see
[Adapter](#adapter-against-the-real-cli)).

### Retries

Every client gets a standard retryer with `MaxAttempts` 31, `MaxBackoff` 300 s and `RateLimiter`
`ratelimit.None` — no client-side retry quota [SRC s3kor.go:174-188 @ f6531dc]. At v0.0.37 the
config set `MaxRetries` 30 on the v1 default retryer [SRC s3kor.go:153-157 @ 844fe3d]. The attempt
count is the same; the retry classification and backoff curve are now SDK v2's, which this record
did not read.

### Errors, exit codes and logging

Exit codes are now explicit: 0 success, 1 the command ran and failed, 2 usage or setup
[SRC errors.go:10-15; errors.go:52-62 @ f6531dc]. For `ls`, an error from lister construction — URI
parse or region probe — is a setup error (2); an error from the paginator, including a credential
failure or a missing bucket when `--region` skipped the probe, is returned plain (1)
[SRC s3kor.go:322-328; list.go:229-236 @ f6531dc]. The error is printed as `s3kor: error: <message>`
on stderr [SRC errors.go:87-102 @ f6531dc]. At v0.0.37 a listing error went through
`logger.Fatal` [SRC list.go:198-211 @ 844fe3d]. A paginator error after some pages leaves those keys
printed and exits 1.

A log file is written only with `--verbose` (a new `s3kor-*.log` in the temp directory, debug level)
or `--log-file`; error-level records always go to stderr [SRC s3kor.go:113-157 @ f6531dc]. When a
file is written its path is announced on stderr [SRC s3kor.go:165-167 @ f6531dc]. No SDK client
logging is configured, so neither form records requests. At v0.0.37 every invocation created a temp
log file and errors went only there [SRC s3kor.go:110-151 @ 844fe3d].

### Distribution

GoReleaser builds Linux amd64, 386, arm64, armv6 and armv7; Darwin amd64 and arm64; Windows amd64
and arm64 [SRC .goreleaser.yml:17-38 @ f6531dc], published as release archives plus a Homebrew
cask and a Scoop manifest [SRC .goreleaser.yml:48-82 @ f6531dc]; the v0.2.2 release page also
carries a `checksums.txt` and a Sigstore bundle. There is no Dockerfile in the tree and no container image in
the GoReleaser config; `docker manifest inspect` for `ghcr.io/sethkor/s3kor:latest` and
`docker.io/sethkor/s3kor:latest` returned "manifest unknown" and "denied" on 2026-12-16. The module
declares `go 1.26.0` [SRC go.mod:1-5 @ f6531dc]; the licence is still GPL-3.0
[SRC LICENSE:1-2 @ f6531dc].

## Build and image identity

The capsule installs the official `s3kor_0.2.2_Linux_amd64.tar.gz` archive, pinned by sha256 in both
[`../../build/Dockerfile`](../../build/Dockerfile) and the toolbox stage in
[`../../../../benchmark/build/Dockerfile`](../../../../benchmark/build/Dockerfile). The archive was
downloaded and hashed locally (equal to the GitHub asset digest and the `checksums.txt` line), the
toolbox's `s3kor_install` stage was built alone, and the installed binary's sha256 equals the
archive member's. `--version` self-reports `0.2.2 f6531dcc7d4d63e1be856025a2adbd9ec37b3e28
2026-12-15T15:25:19Z` — unlike the v0.0.37 groundwork image, a `go install` build that self-reported
`dev-local-version none unknown`. Record:
[`../../receipts/observations-v0.2.2/image-identity/`](../../receipts/observations-v0.2.2/image-identity/).

## Adapter against the real CLI

Every flag [`../../adapter/command.py`](../../adapter/command.py) emits — `ls`, `--all-versions`,
`--region`, `--custom-endpoint-url` — is present in the v0.2.2 `ls --help`, with unchanged meaning.
The flags did not change. Four things in the adapter did, the first three after an independent
review of the first version of this retarget:

- **The prefix is percent-encoded.** s3kor `url.Parse`-decodes its S3Uri, and the adapter had
  interpolated the prefix literally. Against the v0.2.2 image a literal `#` or `?` listed the
  parent, a literal `%2F` listed under `a/b/`, and a literal `%zz` failed URL parsing (exit 2); the
  spelling `quote(prefix, safe="/")` listed exactly the prefix in all nine probed cases
  ([`../../receipts/observations-v0.2.2/prefix-spelling/`](../../receipts/observations-v0.2.2/prefix-spelling/));
  a separately dated, measured rerun of the same 18 cases on the same image, recording wall clock
  and peak memory, gave identical outcomes
  ([`../../receipts/observations-v0.2.2/prefix-spelling-measured/`](../../receipts/observations-v0.2.2/prefix-spelling-measured/)).
  A prefix of unreserved characters and `/` renders unchanged.
- **No first-line filter.** [`../../adapter/normalize.py`](../../adapter/normalize.py) used to
  discard a leading stdout line shaped like `Using custom endpoint [...] on region [...]`, which
  v0.0.37 printed there. v0.2.2 prints it on stderr, so on v0.2.2 output such a line can only be a
  key, and the filter would have dropped it silently; it is removed. No committed payload carries
  the notice, and the adapter bundle is bound to the image it ships with, so no versioned path for
  v0.0.37 output was kept.
- **Non-record lines are refused.** Every physical line but the empty remainder after the final LF
  is now a record; an empty line, a `list-versions` line without a space, with an empty version id
  or with an empty key is refused in both counting and normalization instead of being skipped. The
  committed v0.0.37 panic probes are therefore refused in both modes (before, `list-versions`
  normalized six of the trace's lines as keys).
- **`-c`.** Not exposed. On `ls` it sets only the page channel's capacity and changes neither
  request concurrency nor the output format, so it is not the listing-concurrency axis the harness
  reserves, and exposing it
  as a capsule knob would invite a sweep with nothing to find. The default invocation is unchanged
  (no `-c`), which means it now runs with upstream's default buffer of 30 pages instead of v0.0.37's
  fixed 50. That difference is the subject's, not a tuning choice, and it is recorded here and in
  `docs/running.md`. Exposing `-c` remains an owner decision.

The adapter's comments that described v0.0.37 (`ListObjectsV2Pages`, "no `-c` on `ls`") were updated.

## Local observations

No AWS credential was available and the retarget excludes cloud runs, so the round-trip ran against
a local S3-compatible server (moto 5.1.4) with a seeded 2,500-key prefix, using the adapter's own
`list` argv. Every case and its output digests are in
[`../../receipts/observations-v0.2.2/local-endpoint/observation.md`](../../receipts/observations-v0.2.2/local-endpoint/observation.md).
In short, each a single run:

- The seven plain listings — `list` (adapter argv), `-c 1`, `-c 1000` and four repeats of `list` —
  each printed exactly the 2,500 seeded keys, sorted, and nothing else on stdout (byte-identical,
  sha256 equal to the seed digest). `list-versions` (hand-inserted endpoint) printed 2,500
  `null <key>` lines; its stdout differs by construction and its normalized key set equals the
  seed set. The normalizer read 2,500 rows in all eight.
- The endpoint logged three ListObjectsV2 requests per plain listing (initial plus two
  continuations) and none carried `max-keys`, `delimiter` or `encoding-type`; the log has
  second-resolution timestamps and no durations.
- The endpoint notice was on stderr in every custom-endpoint invocation that got past argument
  parsing (the AWS S3 probe had no custom endpoint and printed only its error).
- With no credential in the environment, `ls` exited 1 with
  `get identity: get credentials: failed to refresh cached credentials, no EC2 IMDS role found`;
  under the retired smoke wrapper's credential-starved environment it exited 2 with
  `s3kor: error: role ARN is not set` and no stack trace, against both the local endpoint and AWS S3.
  The endpoint's bucket-GET log has no entries beyond the 24 of the successful listings, so the
  three failing cases that targeted it made no recorded bucket GET; the AWS probe had no request
  capture. That the starved configuration fails before any listing request is dispatched is
  source-derived: the configuration error is returned before a client exists
  [SRC s3kor.go:305-311 @ f6531dc].
- `-c 0` was refused at parsing, exit 2.

What was not run: anything against AWS S3 with a credential, any listing of more than three pages,
the replay instrument, the benchmark worker, `--detect-region`, and `list-versions` under the starved
environment. Peak memory was not collected. These observations are not receipts and confirm
nothing; they support the claims that cite them, as observations.

## Per-claim verdicts

Each existing claim ID was kept. Status and disposition after this retarget:

| Claim | Before | After | Why |
| --- | --- | --- | --- |
| `repository-identity` | supported, retained | supported, retained | Unchanged. |
| `written-in-go` | supported, retained | supported, retained | Re-anchored: `go 1.26.0` at `f6531dc`. |
| `license-is-gpl3` | supported, retained | supported, retained | Re-anchored; LICENSE unchanged. |
| `reviewed-version-is-v0037` | supported, corrected | supported, corrected | Now records the v0.2.2 self-report beside the v0.0.37 one; the ID names the groundwork subject and is kept for the conservation map. |
| `reviewed-subject-pinned-commit` | supported, corrected | supported, corrected | Pin moved to `v0.2.2` / `f6531dc`; v0.0.37 named as the groundwork pin. |
| `install-is-trivial` | supported, corrected | supported, corrected | Re-anchored; the "listing untestable" clause is history. |
| `credential-starved-listing-blocked` | confirmed, retained | supported, retained | Still true at v0.2.2, but the v0.2.2 evidence is an observation, not a receipt; the v0.0.37 receipts stay as that subject's record. |
| `no-unsigned-listing-path` | supported, retained | supported, retained | Re-derived on SDK v2; one anonymous client left, the region probe. |
| `session-build-panic` | confirmed, retained | supported, contradicted | v0.2.2 returns the session error as a setup error (exit 2) instead of panicking. |
| `is-aws-s3-reimplementation` | supported, retained | supported, retained | Re-anchored. |
| `transfer-concurrency-flags-not-listing` | supported, retained | supported, contradicted | `ls` now has `-c`; it sizes the page buffer only. |
| `listing-is-serial-paginator` | supported, retained | supported, retained | SDK v2 paginator, still serial; endpoint log adds an observation. |
| `serial-listing-scale-cost-unverified` | unverified | unverified | No v0.2.2 scale run. |
| `not-a-s5cmd-corollary` | supported, corrected | supported, corrected | Two of the three distinct findings it named (panic, race) are gone; restated on what remains. |
| `list-versions-flag-is-all-versions` | supported, corrected | supported, corrected | Re-anchored; observed. |
| `list-versions-perf-unverified` | unverified | unverified | Unchanged. |
| `cross-account-copy-supported` | supported, retained | supported, retained | Re-anchored. |
| `go-performance-comparable-unverified` | unverified | unverified | Unchanged. |
| `ls-concurrency-race-source` | supported, retained | supported, contradicted | The shutdown race is gone from source; cross-page order is still not guaranteed. |
| `ls-race-runtime-behavior-unverified` | unverified | unverified | Restated for v0.2.2's hand-off. |
| `region-flag-doc-drift` | supported, corrected | supported, contradicted | The v0.2.2 README names `--detect-region`; the drift is gone. |
| `verbose-logs-to-temp-file` | supported, retained | supported, retained | Still a temp file with `--verbose`; now opt-in, announced on stderr. |
| `upstream-dormant` | supported, retained | supported, contradicted | Six releases on 2026-12-15. |
| `no-upstream-image-or-dockerfile` | supported, retained | supported, retained | Re-checked at v0.2.2; wording now says the study installs the release archive. |
| `memory-streaming-not-backpressured` | supported, retained | supported, retained | Same structure; buffer is `-c`, default 30. |
| `memory-oom-at-scale-unverified` | unverified | unverified | Unchanged. |
| `list-versions-manifest-comparable-only-unversioned` | supported, retained | supported, retained | Re-anchored. |
| `amd64-native-support` | supported, retained | supported, retained | Windows ambiguity resolved by the v0.2.2 config. |
| `smoke-ran-arm64-native` | confirmed, retained | confirmed, retained | A fact about the v0.0.37 groundwork run; scoped so. |

No claim was added. The capsule carries a frozen migration stratum, and every claim must name the
legacy origin it conserves; findings that are new at v0.2.2 and fit no existing proposition — the
endpoint notice moving to stderr, the retry configuration, the explicit exit codes — are carried as
anchored prose in `docs/mechanism.md` rather than given an invented origin.

## Corrections after independent review

A first independent review of this retarget found the following, all corrected in place above, in
the ledger, the current pages, the adapter and the local-endpoint observation record:

- The endpoint request log cited by two claims had not been committed (the repository ignores
  `*.log`); it is now tracked byte-for-byte.
- The adapter's first-line filter, prefix interpolation and handling of malformed lines, as
  described under [Adapter](#adapter-against-the-real-cli).
- The `aws.ToString` change in the printer had been missed (see [Output](#output)).
- Overstatements: stdout byte equality had been claimed for `list-versions`, the endpoint notice for
  the `-c 0` parse failure, a zero-request count for the AWS probe, and `-c` output invariance
  beyond the tested fixture; within-page order had been claimed for `list-versions`; every S3 client
  had been said to come from `awsSession.s3Client`; and the README and adapter dated `ls -c` to v0.2.0. `ls`
  has taken `-c` since v0.1.1 (commit `efc0b00`).
- The current pages had dropped the groundwork-era authenticated amd64 diagnostic attempts under
  `receipts/smoke/list/`; they are disclosed again in `docs/running.md` and the README.
