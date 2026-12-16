# Swath v0.6.0 — source derivation

This is the detailed source-first derivation behind the current capsule
pages. It records how a `swath list s3://…` run lists a bucket, as written
in the code at one frozen commit, together with the knobs, the risks the
source implies, the places where the derivation's own readings disagreed
and how each was settled, and what was and was not read. It is a
derivation record, not current navigation: the current explanation is
[`../docs/mechanism.md`](../docs/mechanism.md) and the canonical
propositions are in [`../data/claims.json`](../data/claims.json).

**Nothing here was run.** Every statement is about the mechanism as the
source states it. Runtime behaviour — throughput, memory peaks, request
counts on a real bucket, what a given S3-compatible store sends — is
recorded as `unverified` in the ledger, because unverified means nobody ran
it. Code comments are the author's statements; where a comment and the code
it sits on disagree, the code is the finding. Upstream's own measurement
documents (`docs/measurements/`, `docs/internals/measurements.md`) and the
measurement figures quoted in code comments are dated upstream claims and
are not used as evidence.

## 1. Scope and frozen subject

| Item | Value |
| --- | --- |
| Project | [varveio/swath](https://github.com/varveio/swath) (Apache-2.0), maintained by Varve, which also maintains this study |
| Tag | `v0.6.0` |
| Commit | `4428c7ce12e173acc46a7c6965e776a58f4f7c70` |
| Language | Go (module `github.com/varveio/swath`, `go 1.26.3`, toolchain `go1.27.5`) |
| Path studied | `swath list s3://BUCKET[/PREFIX]` with text or local-dataset output |
| Out of scope | other providers (GCS, Azure, Vercel, local trees), `swath du`, `refresh`, the replay server and endpoint checker shipped in the same repository, the reader libraries, direct bucket output (`-o s3://…`) beyond identifying it |

The tag is a Go rewrite. Its comments refer throughout to "Java swath" as
the predecessor whose behaviour it matches or departs from; this record
describes only the Go code at the tag. At the tag, `CHANGELOG.md` still
files the 0.6.0 changes under `## Unreleased` [SRC CHANGELOG.md:6 @ 4428c7c];
the release notes live elsewhere in the tree. Release-artifact identity
(archive and image digests) belongs to the executable half of the capsule
and is not recorded here.

Anchor notation: bracketed `SRC path:lines` labels cite the commit above; the
repository's anchor checker resolves them against a checkout of that
commit.

## 2. Method

The source was split into five disjoint reading areas after a map of the
module layout, request sites and CLI surface: (1) the range engine,
pagination and keyspace division; (2) state, buffering, memory, ordering
and the tree walk; (3) output and normalisation; (4) requests, retries,
guards, credentials, endpoint and knobs; (5) interruption, resume, outcome,
the run loop and the report. Each area produced candidate claims with
anchors, risks and questions for the other areas — 321 candidates in all.
This record is the integration: every cross-area question was answered by
reading the source again (§8), at least forty anchors were re-opened and
compared with the claim they support (§9), and the candidates were merged
into 116 ledger claims.

## 3. Mechanism, in the order a request and a row travel

### 3.1 From the command line to a provider

The URL splits as `s3://BUCKET/REST`, and `REST` is the prefix verbatim:
no slash is appended, so `s3://b/logs` also lists `logs2/…`
[SRC internal/source/s3/s3.go:103-113]. Includes that share an anchored
literal prefix can lengthen the requested prefix; excludes never do
[SRC internal/filter/filter.go:394-400; internal/command/main.go:1674-1680].
All other filters (regexes, size, modified time, storage class) drop rows
after listing [SRC internal/filter/filter.go:4-15].

`--s3-listing auto` chooses the key-range engine, except on Cloudflare R2
(by host or `--s3-compat r2`), where it chooses a folder-by-folder walk
("tree mode"). Range listing on R2 is refused outside `swath diag`; the
refusal text itself says R2's order "can miss keys … without an error" in
range mode [SRC internal/source/s3/listing.go:82-110]. A bucket name ending
`--x-s3` (an S3 Express directory bucket) is refused before any request
[SRC internal/source/s3/s3.go:272-277].

The CLI's engine policy is fixed for `swath list`: seed on, structure probes
on their evidence (`auto`), adaptive limiter on
[SRC internal/cli/groups.go:80-88]. `--no-seed`, `--structure`,
`--slow-split`, `--sequential`, `--max-keys`, `--page-size`, `--trace` and
the spill-shaping switches exist only under `swath diag list`
[SRC internal/cli/groups.go:98-100,116-124].

### 3.2 The request

Every range-engine request — data page, seed page, probe, end-check step — is one `ListObjectsV2` built in `fetch` (with `--all-versions`, one
`ListObjectVersions` built in `fetchVersions`): bucket,
prefix, delimiter (`""` or `/`), continuation token, `MaxKeys`, and
`FetchOwner` only with `--s3-fetch-owner` and never on a probe. `StartAfter`
is sent only on a chain's first request (no token); afterwards only the
token, except a B2 long-key restart, which sends a shortened `StartAfter`
[SRC internal/source/s3/s3.go:349-363]. The client adds `encoding-type=url`
on every request, `MaxKeys` only when positive, `FetchOwner=true` only when
asked, and `x-amz-request-payer` with `--s3-requester-pays`
[SRC internal/source/s3/client/client.go:229-242]. Data and seed pages ask
for 1,000 keys, the engine default when no page size is set; probes ask for
32 and end-check ladder steps for 1; the page size is settable only under
`swath diag list`
[SRC internal/source/keyrange/engine.go:245,320-322,733-736; internal/source/keyrange/structure.go:36; internal/cli/groups.go:116-124].

There is no end bound on the wire. A bounded range's last page normally
reads past `hi`; keys above it are trimmed and counted as overfetch
[SRC internal/source/keyrange/parallel.go:736-742,786].

`HeadObject` and `HeadBucket` exist in the client but are reached only from
the library live store, opened only by the public `source/s3` package
[SRC internal/source/s3/live.go:54; source/s3/s3.go:113]; the CLI's listing
source sends `ListObjectsV2` and, with `--all-versions`, `ListObjectVersions`.
Bucket output (`-o s3://…`) adds its own write calls, and the AWS credential
chain may call credential services.

### 3.3 Initial division: the delimiter seed

A range is `(lo, hi]`: exclusive below, inclusive above; `lo=""` is the
scope start and an open range has no `hi`
[SRC internal/source/keyrange/engine.go:12-14; internal/source/keyrange/parallel.go:25-29].

The seed runs unless a `--seed-from` prior replaces it or diag `--no-seed`
or `--sequential` disables it [SRC internal/source/keyrange/parallel.go:280-294].
On a fresh run with no reused spill certificates, its first wave sends the
top level's delimiter pages and, in the same round trip, the scope's first
data page. If that data page is not truncated, it is emitted as the whole
listing and nothing more is listed; otherwise it is discarded — one extra
request — and the first tile requests it again. On a resume that page starts
after the resume key and is end-checked first; with reused certificates the
shortcut is skipped [SRC internal/source/keyrange/seed.go:174-203,339-396].

Below that, each folder's delimiter chain is listed in concurrent waves.
The seed is capped at 64 requests, 6 round trips, 4 levels below the top and
4 pages per folder chain, and descends a level only while that level holds
fewer folders than `--workers`
[SRC internal/source/keyrange/seed.go:19-41,242-261,486-494]. Every common
prefix found, except those at or below a resume key and those unusable as a
start bound, becomes a candidate cut
[SRC internal/source/keyrange/seed.go:217-236]; cuts are sorted, deduplicated and
subsampled **by index**, not by key mass, to at most `min(1000, 4 × workers)`
— 256 at the default 64 workers
[SRC internal/source/keyrange/seed.go:263-274; internal/source/keyrange/prior.go:43].
Tiles are `(scope start, c1], (c1, c2], …` with an optional closing sentinel
and one open tile at the top; with no folders, one open range covers the
scope [SRC internal/source/keyrange/seed.go:277-308].

With `--seed-from`, a local committed dataset or cut file supplies the first
tiles instead. Per the code's comment, a prior sets only the first tiles and never marks a
range covered; a dataset prior is
checked for source kind, bucket and prefix but not endpoint or region
[SRC internal/source/keyrange/prior.go:19-26; internal/inventory/prior.go:120-127].

### 3.4 Range scheduling and splitting

`--workers` (default 64, whatever the CPU count) is the number of
order-stage goroutines that pop ranges from a LIFO stack and list them
[SRC internal/inventory/inventory.go:413-417,504-509; internal/order/order.go:4-11,781-788].
Each range lists its data pages strictly one after another
[SRC internal/source/keyrange/parallel.go:602-615]. Beside a page, a range
may have a structure probe in flight
[SRC internal/source/keyrange/structure.go:243-248] or an end-check ladder
[SRC internal/source/keyrange/endcheck.go:680-686]. The drainer, when the
drain reaches a queued range nobody claimed, lists it itself, so ranges
being listed can exceed `--workers` by one
[SRC internal/order/order.go:1729-1730,1896-1916].

Splitting is owner-side and demand-driven; there is no work stealing. After
every non-final page the owner may split itself at the page boundary into
`(cursor, pivot]` and `(pivot, hi]` and return; children become claimable
when it returns [SRC internal/source/keyrange/parallel.go:25-29,896-919].
A split is considered only while `workers − ranges being listed − queued` is
positive (narrower under a counted `--seed-from` window; diag `--slow-split`
adds splits without idle workers), the open frontier and the largest
estimated remainders first
[SRC internal/source/keyrange/parallel.go:846-848,1237-1243]. Pivots are
synthesized — a reflection of the distance already covered, a safe
midpoint, or a density gallop over the page's keys — or taken from a folder
boundary a probe found
[SRC internal/source/keyrange/parallel.go:1015-1018; internal/source/keyrange/pivot.go:165-168,355-358,474-477].
A cursor or pivot that is not valid UTF-8 or contains C0, DEL, C1, a
non-character or a surrogate is never a start bound, so a range whose page
ends on such a key declines that page's split
[SRC internal/source/keyrange/pivot.go:34-43; internal/source/keyrange/parallel.go:1153-1170].
When a page-density estimate exists, a bounded range must also pass density
gates (≥ 2 estimated pages remaining, ≥ 1 per child); four consecutive
refusals admit the split anyway, no estimate means no gate, and the
estimate comes from one page's keys
[SRC internal/source/keyrange/admission.go:28-55; internal/source/keyrange/parallel.go:1184-1212].

Structure probes are delimiter listings of 32 keys after the cursor at up to
two folder levels (three prefixes on the open frontier), sent only on the
open frontier or a range with stall evidence, when the cursor holds a `/`
below the scope and is a usable bound, no boundary is known or in flight,
an idle worker exists, and fewer than 8 consecutive probes on the lineage
found no folder; a failed probe is ignored
[SRC internal/source/keyrange/structure.go:36-45,171-184,211-249]. Splits
are not journaled [SRC internal/source/keyrange/parallel.go:1266-1268].

### 3.5 Retries, the limiter and the guards

**Client.** The AWS SDK v2 service client is built directly from swath's
options with `aws.NopRetryer`; SDK settings from environment or shared
config other than region and credentials do not reach it
[SRC internal/source/s3/client/client.go:4-30,143-162]. It uses one
`http.Client` over one clone of Go's default transport with 1,024 idle
connections per host, no per-host cap, a shared TLS session cache, the
environment proxy, and no redirect following
[SRC internal/source/s3/client/client.go:121-127; internal/source/objhttp/pool.go:29-58].
Each attempt runs under `--request-timeout` (30 s; 0 also means 30 s),
which covers credential fetch, send and the whole body read
[SRC internal/source/config.go:14; internal/source/s3/client/client.go:98-101,384-390].
A 2xx body is read whole, capped at 16 MiB
[SRC internal/source/objhttp/guard.go:19-23].

**Classification.** Throttle = 429, 503, or a `SlowDown`-family code.
Transient = throttle, any status ≥ 500, `RequestTimeout`, `InternalError`,
`ServiceUnavailable`, or a renewed expired token
[SRC internal/source/s3/client/classify.go:9-38]. An attempt deadline, a
transport error, and a 200 whose body does not parse are transient too; an
invalid page and a body over the cap are not
[SRC internal/source/objhttp/objhttp.go:147-204].

**Retry loop.** At most 9 attempts; the wait before attempt n+1 is uniform
in (0, min(5 s, 100 ms·2^(n−1))]; a service-advised wait is honoured only if
the provider sets one, and the S3 client never does (no
assignment of the wait anywhere under `internal/source/s3`), so `Retry-After`
is ignored [SRC internal/source/objhttp/objhttp.go:126-136,232-256,312-323].

**Requeue.** When the 9 attempts are exhausted on a transient failure, the
engine asks the page again after a jittered 2 s → 60 s backoff "for as long
as the run lives"
[SRC internal/source/objhttp/objhttp.go:224-230; internal/source/keyrange/engine.go:496-510,533-554].
The CLI never sets the library switch that would fail instead (only
library callers of other providers do); the
command's watchdog, deadline or a signal ends the run. The same requeue
applies to seed pages, end-check steps and tree-mode folder pages
[SRC internal/source/tree/delimited.go:324-331].

**Limiter.** By default every attempt — pages, seed, probes, end-check
ladders, token checks, retries, requeues — waits for a permit of one
adaptive limiter whose ceiling and starting limit are `--workers`, so
attempts in flight are bounded above by the current limit (a bound, not
achieved concurrency)
[SRC internal/source/objhttp/admission.go:12-34; internal/source/objhttp/objhttp.go:337-352; internal/source/objhttp/limiter.go:128-135].
Only throttle answers cut it (×0.7, at most once per round trip, only when
≥ 15 % of a window of `min(max(4·workers, 256), 4096)` answers were
throttles); timeouts and latency only freeze growth, which is +1 per second
[SRC internal/source/objhttp/limiter.go:13-34,52-66]. Against a store that
never throttles, the limiter is a fixed semaphore of `--workers` permits.
`--no-adaptive-limit` removes it entirely — no client-side cap at all
[SRC internal/cli/groups.go:95-97]. `--request-rate N` adds a one-token
bucket on every attempt [SRC internal/source/objhttp/rate.go:13-21].

**Fail-fast.** While nothing in the run has answered, deterministic connect
failures stop the run after `min(30 s, stall/2)` with exit 75
[SRC internal/source/unreachable.go:13-19; internal/command/supervise.go:232-237].

**Guards on the pages.** A key at or below the chain's cursor, or a key or
folder not starting with the request prefix, fails the run as a protocol
violation
[SRC internal/source/keyrange/parallel.go:731-735; internal/source/s3/s3.go:368-371,397-416].
A truncated page without a token is invalid
[SRC internal/source/keyrange/parallel.go:709-711]. Empty truncated pages
are followed under a 1,024-token cycle window; past 1,024 empty pages they
are still followed but stop counting as progress
[SRC internal/source/keyrange/engine.go:453-494,744-759].

**The end check.** S3 requests carry no end bound, so a non-truncated page
is a claim that no key follows its last key `L` in the scope; upstream's
design comment expects only ranges above the scope's last key to end that
way in a correct listing. The check runs on a page that is not truncated,
whose last key did not reach the range's `hi`, in a chain whose first
request carried a `StartAfter`
[SRC internal/source/keyrange/endcheck.go:21-39; internal/source/keyrange/parallel.go:598,631].
The greatest listed key modified before run start − 1 minute (a key with no
`LastModified` counts as old), and the greatest common prefix, are kept as
witnesses [SRC internal/source/keyrange/endcheck.go:41-45,123-126]. A
claim with a witness past it is asked again up to 3 times; a witness that
stays while start-after `L` still ends below it fails the run as omitted
keys (exit 1, resumable)
[SRC internal/source/keyrange/endcheck.go:47-58,296-310]. A claim without a
witness, not covered by a floor or a ladder already in flight, is confirmed
by one concurrent ladder of `max-keys=1` requests,
1 + 2d of them for a key d folder levels below the prefix; a confirmed
claim becomes a floor that makes every later claim at or above it free
[SRC internal/source/keyrange/endcheck.go:59-65,612-626,729-746]. A chain
whose first request carries no `StartAfter` is not checked: on a fresh run
the seed's one-page shortcut and the first tile until its first split trust
the service's `IsTruncated`
[SRC internal/source/keyrange/endcheck.go:30-33; internal/source/keyrange/seed.go:356-368,389-391].

**The token check.** When a truncated page ends on an entry XML cannot carry
(a control character other than tab or newline, U+FFFE, U+FFFF, invalid
UTF-8), up to 4 start-after requests look for the next entry; if found, the
token's page must start there, else the run stops as a protocol violation;
if not found within 4 pages the token is left unchecked and counted; B2 and
tree mode skip it
[SRC internal/source/s3/tokencheck.go:18-33,48-66; internal/source/s3/s3.go:372-379].

### 3.6 Parsing

The SDK's deserializer is handed a fixed envelope; swath's own scanner
decodes the captured body [SRC internal/source/s3/client/client.go:4-30].
The scanner follows `encoding/xml` semantics for what S3 sends but does not
validate UTF-8 or element names
[SRC internal/source/s3/client/xml.go:22-36]. A root other than
`ListBucketResult` — an `<Error>` document in a 200 included — is a syntax
error [SRC internal/source/s3/client/xml.go:113-121], and a syntax error is
transient: retried, then requeued without end. A malformed `%` escape is an
invalid page, fatal [SRC internal/source/s3/client/xml.go:609-615]. Keys and
common prefixes are URL-decoded only when the response echoes
`EncodingType` as exactly `url`
[SRC internal/source/s3/client/xml.go:444-461]. An absent or empty
`IsTruncated` parses as false
[SRC internal/source/s3/client/xml.go:975-981], and the page's token is then
ignored [SRC internal/source/s3/s3.go:393-394].

Each `<Contents>` becomes exactly one row. The ETag loses one surrounding
pair of quotes [SRC internal/source/s3/s3.go:439-446]; owner fields are kept
only with `--s3-fetch-owner` [SRC internal/source/s3/s3.go:429-437]; a
missing `Size` becomes 0 and a missing `LastModified` the epoch
[SRC internal/source/s3/client/xml.go:474-479; internal/source/s3/schema.go:37-38];
`LastModified` is kept in microseconds, sub-microsecond digits truncated
[SRC internal/source/s3/client/xml.go:1040-1047]. Rows come only from data
pages — range pages, the sequential chain, the seed's one-page shortcut —
and those are the only rows counted as fetched
[SRC internal/source/keyrange/engine.go:717-739; internal/source/keyrange/seed.go:401-430].

### 3.7 Reorder and spill

Filters drop rows before the order stage [SRC internal/bind/bind.go:83-110].
Every output that writes rows — Parquet, TSV, JSONL, table, file or stdout —
then passes through the same order stage; only a dry run bypasses it
[SRC internal/registry/registry.go:293-352; internal/inventory/inventory.go:1034-1036].
There is no merge sort: ranges arrive ascending, one drainer walks the range
tree depth-first, and rows held past the budget are spilled to one
append-only file per range and replayed front to back
[SRC internal/order/spill.go:28-35]. In an ordered run every row handed to a sink is checked to be strictly above
the previous one by unsigned byte order (non-decreasing with
`--all-versions`)
[SRC internal/order/order.go:672-690].

The budget (`--sort-buffer`) defaults to 1/16 of the least of physical RAM,
the cgroup limit and `GOMEMLIMIT`, clamped to 128 KiB … 1 GiB, or 128 MiB
when none is detected [SRC internal/inventory/rowbudget.go:11-25,80-108].
It is "not a cap on resident memory": pages in flight (estimated by upstream
at 1 MiB per worker), encoder working sets, compression and tree staging are
outside it [SRC internal/inventory/inventory.go:175-181,601-604], and the
budget itself may be exceeded by stated terms
[SRC internal/order/order.go:19-23,630; internal/order/readahead.go:29-34].
With spill on (every writing `swath list` run; diag can turn it off), when
the budget is full, ranges not being drained spill and workers keep
listing; they wait only when spill is off or refused
[SRC internal/order/order.go:1048-1052]. Without a counted `--seed-from`,
no window limits how far listing runs ahead of the output
[SRC internal/order/window.go:14-31].

Spill frames are length + CRC-32C + delta-coded rows under zstd level 1
[SRC internal/order/spill.go:36-52]. A dataset spills under its `.swath`
workspace, a text file beside itself, stdout text under `$TMPDIR`; a tmpfs
spill directory only draws a warning
[SRC internal/inventory/inventory.go:1351-1373,1409-1429]. The default cap
is (free − reserve)/2 for local outputs, following the disk upward; the
reserve is checked per frame, not held
[SRC internal/inventory/inventory.go:329-345,1362-1363; internal/order/spill.go:60-65,736-760].

**Tree mode** reads each folder whole, page after page by continuation
token, sorts it in memory and only then hands it on; a folder is never
split
[SRC internal/source/tree/delimited.go:272-296,318-383; internal/source/s3/tree.go:113-144].
One folder over 64 MiB of staging, or all folders being read over 256 MiB,
stops the run; the per-folder failure is unresumable
[SRC internal/source/tree/delimited.go:52-56,176-181].

### 3.8 Outputs

Without `-o`, `--format auto` writes a table to a terminal and TSV
otherwise; `-o NAME.tsv|.jsonl[.gz|.zst]` writes one file; any other name is
a Parquet dataset directory [SRC internal/command/output.go:21-37,236-245].
TSV escapes losslessly with `\N` for null
[SRC internal/textout/textout.go:429-460; internal/textout/sink.go:188-192];
JSONL replaces invalid UTF-8 with U+FFFD
[SRC internal/textout/sink.go:248-256]; times print as RFC 3339 with six
fraction digits and `Z` [SRC internal/textout/textout.go:349-354]. The S3
schema has nine columns [SRC internal/source/s3/schema.go:14-25,34-46].
Parquet refuses keys over 1,024 bytes; text has no cap
[SRC internal/parquetout/writer.go:290-302]. `--part-*` flags are refused
with text output [SRC internal/command/main.go:974-979]; parts default to
64 MiB and a 30 s age cut
[SRC internal/parquetout/router.go:23-30; internal/inventory/inventory.go:418-421].

A text file goes to a hidden temporary and is renamed into place only after
a run that returned no error
[SRC internal/inventory/inventory.go:1456-1468]; stdout is flushed per batch
with no trailer [SRC internal/textout/textout.go:176-181].
`output.text.rows` counts rows written into the writer's buffer, before the
flush that delivers them
[SRC internal/textout/sink.go:150-159; internal/textout/textout.go:245-246,273-286; internal/inventory/inventory.go:1469-1470].

### 3.9 Commit, outcome and report

A dataset exists once `manifest.json` is installed after every part is in
`data/` [SRC internal/dataset/layout.go:4-7; internal/dataset/publish.go:476-482].
Journaled runs publish each part early, after its journal record is synced,
so an interrupted run can leave parts with no manifest
[SRC internal/dataset/publish.go:561-566; internal/inventory/journal.go:968-972,1018-1024].
Before publication the run reconciles provider rows − filtered + replayed
against rows received, handed on and routed
[SRC internal/inventory/inventory.go:1170-1192]; the text file was already
committed by then [SRC internal/inventory/inventory.go:1141-1143].

For the S3 range engine, the coverage verdict is
`complete = !truncated_at_max_keys`, `stop_reason = end_of_scope`
[SRC internal/source/keyrange/report.go:13-29]: on `swath list`, where
`--max-keys` does not exist, every run that returns without error is
`complete`. Tree mode is complete when every folder handed out was read to
a non-truncated page [SRC internal/source/s3/tree.go:249-268].

Exit codes: 0 ok, 1 fatal, 2 usage, 3 incomplete, 74 disk full or spill
wait, 75 stuck/unreachable/unresolved, 124 deadline, 129/130/143 signals
[SRC internal/command/supervise.go:30-44]. A protocol violation is exit 1
and never resumable; omitted keys exit 1, resumable
[SRC internal/command/supervise.go:187-197]. A closed stdout reader yields
exit 0 with `complete: false` and `stop_reason: downstream_closed`
[SRC internal/command/main.go:128-130,1131-1137]; an empty listing under a
non-empty prefix exits 0 with a warning
[SRC internal/command/main.go:1213-1219]. The watchdog (`--stall-timeout`,
10 min) stops a run whose liveness has not risen, exit 75
[SRC internal/command/supervise.go:940-955; internal/inventory/progress.go:279-289].
`-q` hides every warning [SRC internal/command/events.go:101-113].
`--report FILE` is written on failure too
[SRC internal/command/main.go:1325-1332]; its stable request account is
totals only [SRC internal/inventory/report.go:142-158]; `peak_rss_bytes` is
VmHWM of the swath process [SRC internal/inventory/rusage_linux.go:20-26].

### 3.10 Interruption and resume

The first SIGINT/SIGTERM/SIGHUP stops the run gracefully; a second has no
effect; a run not finished 15 s after the stop is force-exited with a 5 s
backstop [SRC internal/command/main.go:70-72,121-127,137-152,175-189]. On
Unix the process then re-raises the signal, so a parent sees death by
signal [SRC internal/command/kill_unix.go:17-30].

An S3 run writing a local dataset directory is journaled unless diag
`--no-journal` is given, and is refused when the filesystem refuses
directory syncs
[SRC internal/source/s3/open.go:194-204; internal/inventory/journal.go:144-160];
text output keeps no journal and its resume is refused
[SRC internal/command/main.go:1033-1035]. A resume whose identity matches
and whose journal is not marked unresumable re-reads every retained part to
match size and SHA-256, then restarts the provider after the last part's
maximum key; a mismatch, an altered or missing part, or a protocol-violation
journal refuses it
[SRC internal/inventory/inventory.go:946-952; internal/inventory/journal.go:823-838].
Durable spill certificates above that key may be replayed instead of
listed [SRC internal/order/durable.go:26-32]. Nothing compares retained or
replayed rows with the bucket again. The release version is not in the
resume identity [SRC internal/journal/identity.go:108-126].

## 4. Knob inventory (`swath list s3://…`)

"Machine-derived" means the default is computed at run time from the host
and is recorded in the report.

| Knob | Default | Controls | Claim |
| --- | --- | --- | --- |
| `-j, --workers N` | 64, ≥ 1 | listing goroutines, split demand, seed width, limiter ceiling | `workers-default-64` |
| `--sort-buffer SIZE` | **machine-derived**: least of RAM/cgroup/`GOMEMLIMIT` ÷ 16, 128 KiB–1 GiB; 128 MiB if none | reorder budget | `sort-buffer-default` |
| `--spill-budget SIZE` | **machine-derived**: (free − reserve)/2, follows disk | live spill cap | `spill-cap-default` |
| `--spill-wait-timeout D` | 0 (wait) | stop on refused spill, exit 74 | `max-duration-and-spill-wait` |
| `--encoders N` | **machine-derived** from memory, fd limit and `GOMAXPROCS` | Parquet encoders; text formatter jobs | not separately claimed |
| `--request-timeout D` | 30 s (0 = 30 s) | per-attempt deadline | `request-timeout-per-attempt` |
| `--request-rate N` | 0 (no cap) | attempts per second | `request-rate-cap` |
| `--no-adaptive-limit` | limiter on | removes all client-side in-flight caps | `no-adaptive-limit-is-no-cap` |
| `--stall-timeout D` | 10 min (0 never) | watchdog, exit 75 | `stall-watchdog` |
| `--max-duration D` | 0 (none) | deadline, exit 124 | `max-duration-and-spill-wait` |
| `--s3-listing auto\|range\|tree` | auto (tree on R2) | engine vs folder walk | `tree-mode-selection` |
| `--s3-compat auto\|s3\|r2\|b2` | auto | store quirks | `tree-mode-selection` |
| `--s3-fetch-owner` | off | owner columns | `fetch-owner-opt-in` |
| `--all-versions` | off | `ListObjectVersions` | `list-calls-only` |
| `--endpoint-url URL` | `AWS_ENDPOINT_URL_S3`, then `AWS_ENDPOINT_URL` | endpoint; path-style on | `endpoint-and-path-style` |
| `--s3-region`, `--s3-profile`, `--anonymous`, bearer flags | SDK chain, `us-east-1` | credentials and signing | `credentials-sdk-chain` |
| `--include` / `--exclude` / filters | none | row filters; includes may narrow the prefix | `filters-client-side` |
| `--seed-from PATH` | none | prior tiles | `seed-from-replaces-seed` |
| `-o`, `--format`, `--columns`, `--no-header` | stdout, auto | output form | `stdout-format-auto` |
| `--part-size`, `--part-interval`, `--part-max-rows` | 64 MiB, 30 s, 0 | Parquet part cuts; refused for text | `part-defaults` |
| `-q`, `-v`, `--log-format` | 0, text | stderr only | `quiet-hides-warnings` |
| page size, seed, structure, slow split, sequential, max-keys, trace | fixed on `swath list` | `swath diag list` only | `seed-default-on`, `page-size-1000` |
| not settable | 15 s shutdown grace; 64/256 MiB tree staging; 9 attempts, 100 ms–5 s backoff | | `signal-handling`, `tree-staging-limits`, `retry-nine-attempts-full-jitter` |

Environment read on this path: the AWS SDK chain's variables,
`AWS_ENDPOINT_URL_S3`, `AWS_ENDPOINT_URL`,
`AWS_IGNORE_CONFIGURED_ENDPOINT_URLS`, `AWS_CA_BUNDLE`, the FIPS and
dual-stack variables, proxy variables, `GOMEMLIMIT`, `TMPDIR`.

## 5. Swath's own request costs

Requests beyond keys/1000, each from source and none measured in total
(`request-count-unmeasured`): the discarded first data page on a scope larger
than one page; seed folder listings, up to 64; structure probes; end-check
ladders (1 + 2d) and re-asks (up to 3 rounds); token-check pages (up to 4 per
risky page); the over-read page at most bounded range ends; and re-asks
without end of a persistently failing page until a stall timeout.

## 6. Source-derived risks, ranked

Ranked by how directly each could make a study run read as something it is
not. None was observed.

1. **`complete` is not a completeness check.** For the range engine the
   verdict is true on every error-free run (`coverage-complete-is-not-a-check`).
   What actually guards a short listing is the end check, and it does not
   cover chains from the scope's start: the seed's one-page shortcut and the
   first tile until it splits trust `IsTruncated=false`
   (`no-end-check-from-scope-start`), and a missing `IsTruncated` reads as
   false (`missing-istruncated-is-final`). A store that ends the first chain
   early produces a short listing reported complete, exit 0. AWS S3 is not
   expected to do this; the exposure is S3-compatible stores.
2. **Persistent transient failures never fail a page.** Any status ≥ 500
   (a store's 501 for an unsupported parameter included) and any 200 that
   does not parse are retried 9 times and then requeued without end
   (`requeue-forever`, `unparseable-200-requeued-forever`). The run ends only
   at `--stall-timeout` (10 min of no progress anywhere, exit 75) or
   `--max-duration`. While other ranges progress, one stuck page does not
   trip the watchdog.
3. **Exit status alone does not prove the output.** Exit 0 also means "the
   stdout reader closed early" and "the prefix matched nothing"
   (`stdout-close-exit-0`, `empty-listing-exit-0`); a failed stdout run
   leaves a prefix of rows with no marker (`stdout-partial-on-failure`); a
   text file is in place before the last reconciliation can fail
   (`text-committed-before-reconcile`); `output.text.rows` counts rows
   buffered, not delivered (`text-rows-counts-buffered`); signal stops end by death-by-signal
   (`signal-exit-by-death`). A harness must read the report.
4. **Throttling is answered slowly and only by code.** `Retry-After` is
   ignored (`no-retry-after-on-s3`); the limiter cuts only on 429/503/
   `SlowDown`-family answers and only past 15 % of a window that grows with
   `--workers` (`limiter-cuts-only-on-throttle`); latency and timeouts never
   lower concurrency; `--no-adaptive-limit` removes every cap
   (`no-adaptive-limit-is-no-cap`).
5. **Memory and disk are not bounded by `--sort-buffer`.** The default
   follows physical RAM or the cgroup limit, not free memory; pages, encoders
   and tree staging sit outside it; stated overshoot terms apply
   (`sort-buffer-default`, `sort-buffer-not-rss-cap`, `budget-overshoot-terms`).
   Without `--seed-from` nothing limits how far listing runs ahead of a slow
   leftmost range except the budget and a spill cap of half the free disk
   (`no-window-without-seed-from`, `spill-cap-default`); stdout text spills
   to `$TMPDIR`, which on tmpfs is memory outside the peak RSS
   (`spill-locations`).
6. **Output forms are not equivalent for unusual keys.** Keys over 1,024
   bytes fail Parquet but not text (`parquet-key-cap-1024`); invalid UTF-8
   is stored unchecked in Parquet's STRING column, escaped losslessly in TSV
   and replaced in JSONL (`parquet-key-utf8-unchecked`,
   `jsonl-invalid-utf8-lossy`); URL decoding depends on the server echoing
   `EncodingType` (`url-decode-on-echo-only`).
7. **Tree mode (the R2 default) has its own limits.** A folder is read whole
   by one worker, never split; a folder over 64 MiB of staging fails
   unresumably; no token or end check runs (`tree-folder-whole-never-split`,
   `tree-staging-limits`, `tree-no-token-or-end-check`).
8. **Resume is not point-in-time.** Retained parts and replayed spill are
   not re-checked against the bucket, and another build may continue a run
   (`resume-not-point-in-time`, `resume-version-not-in-identity`).

## 7. Doc-versus-code disagreements

| Where | Says | Code | Ledger |
| --- | --- | --- | --- |
| `docs/format/schemas.md` (S3 rows) | the key is UTF-8 | not validated on the listing path; written unchecked into Parquet STRING [SRC internal/source/s3/client/xml.go:22-36; internal/parquetout/writer.go:290-302] | `doc-key-utf8-not-enforced` |
| progress snapshot comment [SRC internal/inventory/progress.go:157-159] | resume verifies parts by "size and MD5" | SHA-256 [SRC internal/inventory/journal.go:867-868] | `comment-md5-vs-sha256` |
| writer comments [SRC internal/parquetout/writer.go:61-62,117] | values derived on parquet-go v0.32.0, klauspost/compress v1.19.1 | `go.mod` pins v0.33.0 and v1.20.5 [SRC go.mod:19-20] | not a claim (comment drift; byte identity across versions not established) |
| shared pool comment [SRC internal/source/objhttp/pool.go:15-21] | one transport per 16 workers, because one would carry every worker on one HTTP/2 connection | the S3 client asks for a pool of one [SRC internal/source/s3/client/client.go:121-127] | `one-http-transport`, `http2-connection-sharing-unmeasured` |
| `CHANGELOG.md` at the tag | 0.6.0 changes under `Unreleased` | the tag is v0.6.0 | not a claim (release hygiene) |

Checked and consistent: the exit-code reference against `supervise.go`; the
S3 provider page's "does not honor `Retry-After`" and "engine listing calls
requeue after transient retry exhaustion"; the range-engine page's seed
budgets, tile cap and gallop constants; the sort-buffer rule in the help
text; tree staging limits; spill without merge.

## 8. Adjudications

Each question crossed two reading areas. "Kept", "corrected", "upgraded"
and "dropped" refer to the candidate statement before integration.

| # | Question | Answer | Anchor | Outcome |
| --- | --- | --- | --- | --- |
| 1 | Can ranges in progress exceed `--workers`? | Yes, by one: the drainer lists an unclaimed range itself. HTTP attempts stay within `--workers` while the limiter is on. | [SRC internal/order/order.go:1729-1730,1896-1916] | engine area's *inferred* claim upgraded to supported |
| 2 | One page in flight per worker? | One **data** page per range at a time; beside it a probe (≤ 3 requests) or an end-check ladder may be in flight; the seed sends waves. The engine has no prefetch goroutine. | [SRC internal/source/keyrange/parallel.go:602-615; internal/source/keyrange/structure.go:243-248; internal/source/keyrange/endcheck.go:680-686] | state area's *inferred* "one page per worker" kept, narrowed to data pages |
| 3 | Is a tree folder ever split? | No: `Read` lists a folder whole and emits only rows and child folders. | [SRC internal/source/tree/delimited.go:272-296] | state area's *inferred* claim upgraded to supported |
| 4 | Do probe or seed pages produce rows, and count in `Listed()`? | No: `emit` is called only from range pages, the sequential chain and the seed's one-page shortcut, and `Listed()` counts emitted rows; so a probe never nulls owner columns. | [SRC internal/source/keyrange/engine.go:717-739; internal/source/keyrange/seed.go:401-430] | output area's question answered |
| 5 | Filtering before the sink in both output paths? | Yes: `Prepare` wraps the provider with the filter before `order.Run`, for every sink. | [SRC internal/bind/bind.go:83-110,139-156] | engine and output areas kept |
| 6 | Missing `IsTruncated`, and do end/token checks catch it? | Absent parses false and the token is ignored. Chains after a key are end-checked and list on when a witness exists; chains from the scope start are not; the token check never fires (it needs a truncated page). | [SRC internal/source/s3/client/xml.go:975-981; internal/source/keyrange/endcheck.go:30-33] | output area's *inferred* risk made a supported mechanism claim; feeds risk 1 |
| 7 | Retry budget for a 200 that fails to parse; which scanner errors are fatal? | Transient: 9 attempts, then requeued without end. Only a bad URL escape (invalid page) is fatal. | [SRC internal/source/objhttp/objhttp.go:175-178,224-230; internal/source/s3/client/xml.go:609-615] | **corrected** the output area's "after the retry budget, fails as malformed listing response": it does not fail, it requeues |
| 8 | Do in-flight response bodies count against the reorder budget? | No: bodies (≤ 16 MiB each) are held by the client before rows exist; the budget charges rows once emitted, and upstream estimates pages at 1 MiB per worker outside it. | [SRC internal/source/objhttp/guard.go:19-23; internal/inventory/inventory.go:601-604] | requests area's hand-off answered; folded into `sort-buffer-not-rss-cap` |
| 9 | Exit codes: omitted keys, protocol violation, unreachable, watchdog during endless requeue | 1 (resumable); 1 (never resumable); 75; 75 once liveness stops rising, since failed or requeued requests add nothing to liveness. | [SRC internal/command/supervise.go:187-197,232-243; internal/inventory/progress.go:279-289] | interruption area's table kept; the counter-help lead on 75 confirmed |
| 10 | EPIPE on the text sink | SIGPIPE ignored; the write error ends the run and, for stdout, is cleared to exit 0, `complete: false`, `downstream_closed`. A text file's write failure is an ordinary failure. | [SRC internal/command/main.go:128-130,1131-1137] | kept |
| 11 | Are S3 dataset runs journaled by default? | Yes: the S3 source declares Resume unless `--max-keys` or an unidentified supplied client; the journal opens for any resumable source with an output directory. | [SRC internal/source/s3/open.go:194-204; internal/inventory/journal.go:144-160] | interruption area's *inferred* claim upgraded to supported |
| 12 | What sets coverage `complete`/`stop_reason`/`unreadable` for S3? | Range engine: `complete = !truncated_at_max_keys`, `end_of_scope`, no unreadable entries. Tree: complete when every folder was read. | [SRC internal/source/keyrange/report.go:13-29; internal/source/s3/tree.go:249-268] | output area's open risk ("committed but incomplete") answered: for S3 on `swath list` the flag is constant, which is itself ranked risk 1 |
| 13 | `-q` warning gating | Warnings show only at quiet level 0; errors until `-qq`. | [SRC internal/command/events.go:101-113] | interruption area's *inferred* claim upgraded to supported |
| 14 | How many chains end with an end check in a healthy run, at what cost? | Only ranges above the scope's last key end untruncated without reaching `hi`; one ladder of 1 + 2d requests confirms the first claim and later claims at or above the floor are free. Races can add ladders; the count is unmeasured. | [SRC internal/source/keyrange/endcheck.go:21-27,612-626] | mechanism supported; count recorded `unverified` |
| 15 | Are `--part-*` flags refused with text? | Yes, usage error. | [SRC internal/command/main.go:974-979] | output area's *inferred* (docs-only) claim upgraded to supported |
| 16 | Is prefix containment enforced in tree mode? | Yes, by the folder walk's validation rather than `inPrefix`. | [SRC internal/source/tree/delimited.go:298-317] | output area's question answered |
| 17 | Spill-wait default | 0 = wait indefinitely, warning after 2 minutes. | [SRC internal/command/flags.go:197-199] | state area's *inferred* claim upgraded to supported |
| 18 | The same mechanism claimed in two areas (encoding-type, workers default, requeue, order guard, text through the order stage, live store not reached) | Merged into one ledger claim each. | — | duplicates dropped |

## 9. Spot-check record

Forty-nine anchors were re-opened across all five areas, weighted toward the
featured claims and the surprising ones: the seed budgets and tile cap,
`demand`, the trim and end conditions in `expandRange`, the policy defaults,
structure constants, the workers default, include narrowing, the prior's
endpoint comment, splits not journaled; the row-budget rule, the budget
`full()` test, overshoot comments, the spill doc and reserve, text spill
location, `listingPageBytes`, tree staging limits and unresumability, the
window; the URL-decode gate, microsecond truncation, the root-element check,
JSONL replacement, time format, TSV escaping, key cap, S3 schema, ETag
strip; the transport pool, limiter constants and construction, body cap,
SDK options, path-style default, unreachable grace, token-check trigger,
classification, `Do`'s backoff, requeue; the resume identity, outcome doc,
request totals, SHA-256 verification, signal registration, shutdown grace,
signal re-raise, part-flag refusal, empty-prefix warning, the MD5 comment,
text commit before reconciliation, the exit-code table and classification.

Every anchor pointed at code that said what its claim said. One substantive
miss was a reasoning error, not an anchor error: the parse-failure outcome
(adjudication 7). Seven *inferred* candidates were upgraded once their
question was answered from source (adjudications 1, 3, 11, 13, 15, 17, and
the data-page reading of 2). No area showed a pattern of misses, so no area
was re-derived wholesale. All ledger anchors pass the repository's anchor
checker at the frozen commit.

## 10. Coverage

**Read in full** across the derivation: the range engine
(`internal/source/keyrange/` engine, parallel, pivot, admission, seed,
structure, prior, plan, policy, endcheck, report), the S3 provider
(`internal/source/s3/` s3, listing, open, versions, b2, tree, tokencheck,
counters, schema), the S3 client (`client`, `auth`, `bearer`, `classify`,
`xml`, `types`, `request_url`), `internal/source/objhttp/`, the order stage
(`internal/order/` order, spill, window, readahead, segments, count),
`internal/source/tree/` delimited and tree, `internal/inventory/` row budget,
report, progress, journal, unread and most of `inventory.go`,
`internal/textout/`, `internal/parquetout/` writer, router, binding, codec,
`internal/dataset/` layout, publish, replace, cuts, `internal/journal/`,
`internal/command/` main, supervise, commands, flags, events, output,
`internal/cli/` s3, groups, flag, `internal/filter/filter.go`,
`internal/bind/`, `internal/registry/registry.go`.

**Read in part:** `internal/order/durable*.go` (header comments and the
recovery classification; the replay walk's per-row checks were not read),
`internal/order/spillhandles.go`, `internal/dataset/prepare.go`,
`internal/parquetout/segments.go`, `internal/filter/glob.go` (literal
extraction only), the direct bucket-output packages (identity of the client
and its calls only), `internal/command/display.go`.

**Not read:** other providers, `internal/live`, `internal/totals`,
`internal/replay`, `cmd/swath-replay`, `cmd/swath-s3check`, `reader/`,
`refresh/`, `bench/`, Windows platform shims, the rest of
`durable_replay.go`, and the release workflow beyond what identifies the
artifact. None of these is on the `swath list s3://…` row path, but that is
a reading of the call graph, not a verification.
