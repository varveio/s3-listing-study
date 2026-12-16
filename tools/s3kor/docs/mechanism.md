# s3kor — mechanism

How `s3kor ls` lists, hands pages to its printer, holds memory, signs, retries and fails, at the
current subject. The derivation behind this page is
[`../research/v0.2.2/report.md`](../research/v0.2.2/report.md); the earlier v0.0.37 groundwork,
which the committed receipts describe, is [`../research/report.md`](../research/report.md) with its
review in [`../research/codex-review.md`](../research/codex-review.md).

Tested subject: release **v0.2.2**, commit **`f6531dcc7d4d63e1be856025a2adbd9ec37b3e28`**, built
against `aws-sdk-go-v2` [SRC go.mod:7-18 @ f6531dc]. Every `[SRC]` label on this page cites that
commit. Other labels: `[DOC]` upstream documentation, `[OBS]` a direct observation that is not a
receipt, `[INFERRED]` a reading not anchored in s3kor's own lines. A sentence that a canonical claim
owns cites the claim as claim `some-id`, resolved in [`../data/claims.json`](../data/claims.json),
whose evidence carries the anchors; status uses the canonical vocabulary (`confirmed`,
`supported`, `unverified`, `unverifiable`).

s3kor is a Go re-implementation of a subset of the `aws s3` CLI — `cp`, `rm`, `ls`, `sync` — sold
as a drop-in replacement using multiple threads (claim `is-aws-s3-reimplementation`). The transfer
commands were not read beyond their flags; this page is about `ls`.

## Listing is one serial paginator

`ls` builds one `ListObjectsV2Input` with the bucket and, when the URI has a path, a `Prefix`, and
drives `aws-sdk-go-v2`'s ListObjectsV2 paginator in a single loop: fetch a page, hand it off, fetch
the next with the continuation token (claim `listing-is-serial-paginator`). s3kor starts the next
page only after the previous one returned, so one LIST request is in flight at a time provided each
`NextPage` call is one blocking request — an aws-sdk-go-v2 property this study did not audit
[INFERRED]. The loop stops at the first error [SRC list.go:212-225].

| Mode | Invocation | API | Output |
| --- | --- | --- | --- |
| `list` | `ls s3://B[/prefix]` | ListObjectsV2 | one key per line, nothing else |
| `list-versions` | `ls --all-versions s3://B[/prefix]` | ListObjectVersions | `<versionId> <key>` per version and delete marker |

The version flag is `--all-versions` (claim `list-versions-flag-is-all-versions`). Dropping the
version id makes `list-versions` comparable with a current-object manifest only on an unversioned
bucket (claim `list-versions-manifest-comparable-only-unversioned`).

There is no keyspace division: no delimiter, no prefix fan-out, no `StartAfter` seeding, and no
`MaxKeys`, so pages are S3's default of up to 1,000 keys [SRC list.go:198-208]. No `EncodingType`
is requested; keys arrive as the SDK decoded them. The URI is parsed with `url.Parse`, so a prefix
containing `?`, `#` or a `%` escape is read as URL syntax rather than key bytes
[SRC list.go:267-276].

Whether a serial chain is a weakness at 10^6–10^8 keys is a benchmark question source cannot settle
(claim `serial-listing-scale-cost-unverified`), as is any difference between the two modes (claim
`list-versions-perf-unverified`).

## Flags that touch a listing

| Flag | Default | Effect on `ls` |
| --- | --- | --- |
| `--region R` | unset | Client region; with a region configured and no `--detect-region`, no region probe runs [SRC common.go:38-42] |
| `--detect-region` | off | Probe the bucket region first: signed `GetBucketLocation`, then an unsigned `HeadBucket` fallback [SRC common.go:44-75]. The probe also runs without the flag when no region is configured anywhere |
| `--custom-endpoint-url U` | unset | Base endpoint with path-style addressing; region `customendpoint` if none is given [SRC s3kor.go:199-212; s3kor.go:224-243]. A profile's `endpoint_url` or `AWS_ENDPOINT_URL*` have the same effect [DOC README.md:119-122] |
| `--profile P` | unset | Shared-config profile for the default credential chain [SRC s3kor.go:262-275] |
| `-c, --concurrent N` | 30 | Capacity of the channel of fetched pages waiting for the printer; not request concurrency, not the output format (claim `transfer-concurrency-flags-not-listing`) |
| `--verbose`, `--log-file` | off | Debug or info log file; no request trace (claim `verbose-logs-to-temp-file`) |

Nothing on the CLI changes the request pattern beyond the region probe. Page size, retries and
timeouts are not exposed.

## The hand-off to the printer

Each non-empty page is handed to a **new goroutine**, which sends the page into a channel whose
capacity is `-c`; one printer goroutine ranges over that channel and prints every key
[SRC list.go:110-115; list.go:221-224; list.go:244-253]. The paginator does not wait for the
send.

- **The v0.0.37 shutdown race is gone from source.** `List` now makes the channel before starting
  the printer, waits on the printer's own done channel, and leaves the WaitGroup to page goroutines
  (claim `ls-concurrency-race-source`).
- **Order across pages is not guaranteed by the source.** Two page goroutines waiting to send can
  be released in either order (claim `ls-concurrency-race-source`). Within a plain `ls` page the
  order is kept; in `--all-versions` each page prints its versions first and then its delete
  markers, so that mode regroups a page [SRC list.go:68-87]. A key-set comparison is unaffected.
- **Runtime behaviour at scale is open.** Whether the hand-off ever hangs, panics, reorders or
  loses rows on a large listing has not been observed either way (claim
  `ls-race-runtime-behavior-unverified`).

## Memory model

Streaming, but not back-pressured (claim `memory-streaming-not-backpressured`). The channel caps how
many pages are *buffered*, not how many sender goroutines are *blocked*: when the single printer
falls behind, every further page waits in its own goroutine, each pinning its page, until the
listing ends [SRC list.go:227]. Peak memory can therefore grow with the number of pages waiting
rather than with `-c`. That is a structural reading, not a measurement; whether it exhausts memory
on a million-object listing is open (claim `memory-oom-at-scale-unverified`).

## Output

Keys go to stdout through `fmt.Println`, one `write(2)` per key, because Go's `os.Stdout` is
unbuffered [SRC list.go:180-196] [INFERRED — Go runtime property]. Nothing else reaches stdout on
the `ls` path: the custom-endpoint notice, errors and the log-file notice all go to stderr
[SRC s3kor.go:234; s3kor.go:165-167; errors.go:87-102]. A key containing a newline cannot be
framed.

Fields are printed through `aws.ToString` [SRC list.go:185; list.go:191], so an unset field prints
as an empty string: in `ls` an entry with no `Key` is an empty line; in `--all-versions` an entry
with no `VersionId` is a space and the key, one with no `Key` is the id and a space, and one with
neither is a lone space. v0.0.37 dereferenced the pointers and would have panicked instead
[INFERRED — from the v0.0.37 source, see the derivation report]. The API model marks these fields
optional, so the study does not assume they are always present. The adapter requires a non-empty
key in `ls`, and a non-empty version id, one space and a non-empty key in `--all-versions`; it
refuses every other line shape, in counting and normalization alike.

## Credentials: no unsigned path

Every listing request is signed with whatever `config.LoadDefaultConfig` resolves — environment,
shared files and profile, container or instance role — and no flag or setting lists unsigned
(claim `no-unsigned-listing-path`). The one anonymous client in the sources is the region probe's
`HeadBucket` fallback. So without a credential `ls` cannot list (claim
`credential-starved-listing-blocked`):

- with no credential source at all, the request fails at identity resolution and `ls` exits 1
  [OBS `../receipts/observations-v0.2.2/local-endpoint/`];
- under the study's retired credential-starved environment, which sets a web-identity token file
  with an empty role ARN, configuration loading fails with `role ARN is not set` and `ls` exits 2.
  At v0.0.37 the same environment made `session.Must` panic; at v0.2.2 it is an ordinary setup error
  (claim `session-build-panic`).

## Retries, errors and exit codes

Every client gets SDK v2's standard retryer with 31 attempts, backoff capped at 300 s, and no
client-side retry quota [SRC s3kor.go:174-188]; which errors it retries and its backoff curve are
SDK v2 defaults this study did not read. No timeout beyond the SDK's defaults is configured.

Exit codes are 0 success, 1 the command ran and failed, 2 usage or setup [SRC errors.go:10-15]. For
`ls`, a failure while constructing the lister — URI parse, region probe, configuration — exits 2; a
failure from the paginator — a refused or missing bucket with `--region` given, a credential that
cannot be resolved — exits 1, after printing whatever pages were already fetched
[SRC s3kor.go:305-311; s3kor.go:322-328; list.go:229-236]. Errors print as `s3kor: error: <msg>` on
stderr. There is no checkpoint and no resume.

## Region detection and its documentation

The README now documents region detection as `--detect-region`, which matches the flag; the
`--auto-region` drift recorded at v0.0.37 is gone (claim `region-flag-doc-drift`). Neither the help
text nor the README says that detection also runs, without the flag, when no region is configured
[SRC common.go:38-42]. The code comment above the probe still says "HeadObject" where the call is
`HeadBucket` [SRC common.go:36-37].

## Logging

A log file is written only with `--verbose` (debug level, a new `s3kor-*.log` in the temp
directory) or `--log-file`; its path is announced on stderr, and no SDK request logging is enabled
(claim `verbose-logs-to-temp-file`).

## Source anchors

- `list.go:198-237` — request construction and the serial paginator loop.
- `list.go:110-135`, `list.go:221-227` — one goroutine per page, and the final wait.
- `list.go:240-265` — `List`: channel before printer, printer's own done channel.
- `list.go:138-196` — `--all-versions` and the printer's two output shapes.
- `list.go:267-305` — URI parsing and lister construction.
- `common.go:36-76` — region probe and its anonymous `HeadBucket` fallback.
- `s3kor.go:174-275` — retryer, client construction, custom endpoint, session.
- `s3kor.go:303-353` — command dispatch and setup errors.
- `concurrency.go:13-39` — the shared `-c` flag.
- `errors.go:10-15`, `errors.go:87-102` — exit codes and error reporting.
