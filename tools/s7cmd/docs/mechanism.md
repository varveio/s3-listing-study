# s7cmd — mechanism

How `s7cmd ls` lists, parallelises, holds state, writes output and fails. The current subject is
**s7cmd v1.11.0** (`1cb6a67`), whose `ls` is the **s3ls-rs v1.4.3** crate (`b745ccf`); canonical
identity is in [`../data/tool.json`](../data/tool.json). Every s7cmd record this study holds — the
groundwork smoke receipts and every row of `2026-09-scale-diagnostics` — ran **s7cmd v1.5.0 /
s3ls-rs v1.0.3** (`d589df7` / `bf42067`), so where the two subjects differ this page says so in
place. The derivation is [`../research/v1.11.0/report.md`](../research/v1.11.0/report.md); the
v1.5.0 derivation is [`../research/report.md`](../research/report.md).

Evidence labels: `[SRC file:line @ sha]` anchors to the pinned checkout named by its SHA (`1cb6a67`
is s7cmd, `b745ccf` and `bf42067` are s3ls-rs), `[RUN]` is a committed run receipt, `[OBS]` an
observation that is not a receipt, `[DOC]` upstream documentation. "Claim `some-id`" resolves in
[`../data/claims.json`](../data/claims.json), which owns each claim's anchors; statuses use the
canonical vocabulary (`supported`, `confirmed`, `unverified`, `unverifiable`). Source establishes
mechanisms and risks only.

## The pipeline

`s7cmd ls` parses straight into the engine's argument struct and runs the engine's
`ListingPipeline`; the crate is pinned exactly, so the listing engine, its defaults and its output
formatters are those of standalone s3ls at the same version (claims `ls-is-s3ls-rs-crate`,
`engine-identical-by-construction`). The wrapper differs from standalone s3ls in process handling
and in two hidden flags, covered under [Container and process notes](#container-and-process-notes).

Three tokio tasks are joined by bounded channels, each holding up to `--object-listing-queue-size`
entries (default 200,000), and the lister runs the page fetcher as an inner task with a third
channel of the same size (claim `pipeline-uses-bounded-mpsc`):

```
[Lister: page fetch + filter chain] -> channel -> [Aggregator] -> channel -> [DisplayWriter] -> stdout
   parallel prefix discovery              sort (or stream)          format + write
```

- **Lister.** `ListingEngine` issues the requests; `ObjectLister` applies filters inline, and drops
  the inner channel's receive side before joining the fetch task, a deadlock-avoidance pattern with
  a named regression test (claim `object-lister-deadlock-avoidance`).
- **Aggregator.** Default: collect every entry, sort, then emit. `--no-sort`: forward each entry as
  it arrives (claim `aggregator-streams-or-buffers`).
- **DisplayWriter.** Picks one formatter once — aligned, TSV, one-line or NDJSON — and writes to a
  `BufWriter` over stdout from inside its async task (claim `display-writer-picks-formatter-once`).
- Stages are awaited display first, then aggregator, then lister; a failing stage cancels the
  shared token, and error precedence runs the same way (claim `pipeline-awaits-terminal-stage-first`).

## Parallel discovery and flat drain

Parallel listing is used only for a recursive listing (no delimiter) with
`--max-parallel-listings` above 1, on a bucket that is not Express One Zone unless that is opted in
(claim `parallel-decision-conditions`). Without `-r`, every listing is one sequential pagination
with delimiter `/`.

The parallel walk recurses over the `/` hierarchy, one task per prefix, all gated by one semaphore
of `--max-parallel-listings` permits (default 64) (claim `parallel-path-algorithm`):

1. **Discovery levels** (recursion depth 0 to `--max-parallel-listing-max-depth`, default 2): the
   task paginates its prefix with delimiter `/` while holding its permit, emits the objects at that
   level as they arrive, and collects every common prefix of every page.
2. When its own prefix is exhausted the task **releases its permit**, spawns one task per
   collected sub-prefix, and awaits them all; each child acquires its own permit inside its task,
   so spawned tasks can far outnumber permits. Pagination is per parent: a prefix with very many
   common prefixes is enumerated and held in memory before any of its children starts, but there
   is no global level barrier — the descendants of a sibling that finished earlier can already be
   discovering or scanning, so branches at different depths overlap
   [SRC src/storage/s3/mod.rs:672-673,725-776 @ b745ccf].
3. **Leaf scans** (depth greater than `--max-parallel-listing-max-depth`): the task runs a
   sequential pagination of its prefix with no delimiter — everything beneath it, serially.

**What the semaphore bounds differs between the two engines.** At s3ls-rs 1.4.3 the leaf scan holds
its permit until the scan returns, so `--max-parallel-listings` is an upper bound on concurrent
logical page fetches; no task holds two permits, so this cannot deadlock. It is not the achieved
width: a permit holder may be blocked on a full channel, waiting for a rate-limit token or handling
a response with no request outstanding, and achieved width needs request instrumentation. At
s3ls-rs 1.0.3, the engine behind every v1.5.0 record, the leaf branch released its permit
**before** awaiting the scan: a leaf task still needed a permit to start, but then scanned without
one, so the requests in flight could reach the permit-holding discovery requests plus every leaf
scan running beside them (claim `parallel-path-algorithm`, `corrected`). What that means for reading the historical rows is in
[`docs/open-questions.md`](../../../docs/open-questions.md#s7cmd-historical-deep-leaf-concurrency):
in short, a configured 64 in a v1.5.0 row is not proof that deep-leaf width stayed at 64, and no
count, timing or memory conclusion follows from the source alone. Both leaf branches, the
discovery level's permit handling, the child spawn and the cancellation race are quoted verbatim
in [the derivation](../research/v1.11.0/report.md#the-control-flow-quoted)
[SRC src/storage/s3/mod.rs:620-634,725-776 @ b745ccf] [SRC src/storage/s3/mod.rs:580-586 @ bf42067].

So the keyspace is divided by **common-prefix recursion to a fixed depth, then a flat serial drain
of each leaf** — not bisection and not cut points. A bucket with no `/` hierarchy finds no
sub-prefixes and the whole listing is one sequential pass; a tree whose objects sit under one deep
prefix is bounded by that leaf's serial page chain (claim `flat-bucket-collapses-to-sequential`;
the speed consequence is `unverified` at smoke scale, claim `flat-bucket-speedup-unmeasured`).
Upstream documents the flat-bucket limitation itself [DOC s3ls-rs README §High performance].

Two depth concepts are easy to conflate: `--max-parallel-listing-max-depth` (internal fan-out
depth, above) and the user-facing `--max-depth` (a content limit that emits a synthesized common
prefix at the boundary instead of descending) (claim `two-depth-concepts`). How `--max-depth 1` lists
depends on dispatch, which is parallel only when concurrency is above 1 and the bucket is not an
Express One Zone `--x-s3` bucket (the adapter passes no opt-in)
[SRC src/storage/s3/mod.rs:302-304,447-450 @ b745ccf]. On parallel dispatch the root task paginates
the target prefix with delimiter `/` and emits that level's common prefixes as boundary entries
instead of spawning children, one call per page of the level
[SRC src/storage/s3/mod.rs:728-748 @ b745ccf]. On sequential dispatch there is no delimiter: every
object beneath the prefix is paged, and each one deeper than the limit is replaced by a synthesized
boundary prefix, emitted once [SRC src/storage/s3/mod.rs:361-394,467-476 @ b745ccf]. On parallel
dispatch with fan-out depth D, a discovery task at recursion depth d ≤ D emits its common prefixes
as boundary entries when `d + 1 >= max_depth`, so discovery handles every content limit up to
D + 1; a larger limit sends the walk into sequential leaf scans at depth D + 1, which synthesize
the boundary prefixes from the deeper objects as they are paged. At D = 2, `--max-depth 3` still
ends in discovery (at depth 2) and `--max-depth 4` reaches a leaf scan
[SRC src/storage/s3/mod.rs:612-634,728-748 @ b745ccf]. In the one recorded v1.5.0 run (concurrency
16) at the `noaa-normals-pds` root it logged
`api_calls=1` and printed `PRE` rows (claim `max-depth-one-emits-pre-one-call`)
[RUN ../receipts/smoke/max-depth/root].

## Pagination and anti-stuck-token bails

One `ListObjectsV2` per page, or `ListObjectVersions` under `--all-versions`, with `max-keys`
default 1,000. The sequential loop checks cancellation, waits on the optional rate limiter, counts
and fetches a page, sends its entries, and continues while the page is truncated
(claim `sequential-path-loop`). A truncated page with no continuation token, or one that repeats
the current token, is an error rather than an endless loop (claim `anti-stuck-token-bails`); whether
that can surface as an incomplete listing against a misbehaving endpoint is untested
(claim `stuck-token-incompleteness-risk-untested`).

The engine issues no `HeadObject` or `GetObject`; everything printed comes from the list
responses [DOC s3ls-rs README §API request calculation]. s3ls-rs sets no `encoding-type` on the
request [SRC src/storage/s3/mod.rs:91-116 @ b745ccf]. A returned object becomes an entry only if it
has a key and a `LastModified` that converts into years −9999 to 9999; one with no `LastModified`
is dropped without a message, one out of range is dropped with a warning
[SRC src/storage/s3/mod.rs:955-978,1012-1015 @ b745ccf]. Amazon S3 always sends `LastModified`, so
this is a completeness risk only against an endpoint that omits it. s3ls-rs 1.0.3 also dropped a
missing `LastModified` silently, but its range was chrono's, roughly ±262,000 years, so a value
between that and ±9999 years was kept there and is dropped (with a warning) now
[SRC src/storage/s3/mod.rs:878,990-995 @ bf42067]. A `RestoreExpiryDate` or a bucket's
`CreationDate` outside ±9999 years is now omitted with a warning
[SRC src/storage/s3/mod.rs:984-1009 @ b745ccf] [SRC src/bucket_lister.rs:12-26 @ b745ccf].

## Retry model

The engine has no retry loop of its own: it configures the AWS SDK's standard retry mode with
`--aws-max-attempts` (default 10) and `--initial-backoff-milliseconds` (default 100), and one page
that still fails after the SDK's retries fails the run (claim `retry-uses-sdk-standard`).
Stalled-stream protection is on unless `--disable-stalled-stream-protection`. s3ls-rs sets a
timeout configuration only when at least one `--*-timeout-milliseconds` option is given, and then
only the fields given. Under that sits the SDK's own default, selected by
`BehaviorVersion::latest()`: a 3.1 s connect timeout at both subjects. Every adapter mode
replaces it with `--connect-timeout-milliseconds 15000`, inherited study setup whose reason no
committed record states (see [`running.md`](running.md#adapter-and-harness-contract)). "Latest" itself moved between them —
`v2026_01_12` under s7cmd v1.5.0, `v2026_11_17` under v1.11.0 — bringing a default read timeout
that S3 does not apply and the SDK's Retry Behavior 2.1 defaults (a 50 ms backoff base for
non-throttling errors, different retry-token costs, HTTP 5xx no longer poisoning the connection),
which plausibly apply beneath s3ls-rs's explicit settings. If they do, `--initial-backoff-milliseconds`
governs throttling retries only, and other retryable errors back off from the spec's base. Read
from the SDK crate sources; the layer composition was not traced end to end, and none of it was
observed
([derivation](../research/v1.11.0/report.md#dependencies-on-the-request-path)).

Exit codes are decided in s7cmd, not in the engine's pipeline
[SRC src/ls_bin/mod.rs:74-104 @ 1cb6a67] [SRC src/dispatch.rs:58-72,434-438 @ 1cb6a67]:

| Outcome | Exit |
| --- | ---: |
| listing finished | 0 |
| SIGINT received during an object listing (v1.11.0; v1.5.0 had no override) | 130 |
| stdout closed by the reader (`BrokenPipe`) | 0 |
| argument or config error | 2 |
| a list request failed after SDK retries, or any other engine error | 1 |

## Interruption and state

`s7cmd ls` is one-shot: no checkpoint, no resume, no persisted state (claim `no-crash-resume`). At
v1.11.0 a SIGINT during an object listing cancels the pipeline. Each page fetch races its request
against cancellation in a `biased` select that polls the request first. A request still pending when cancellation wins the select is dropped, ending its SDK retries. A result already ready when the select is polled wins instead, but `send_listed_entries` checks the token before every entry it sends, so that page can contribute some, all or none of its entries before its loop stops. A sorted run cancelled while collecting prints nothing; one cancelled while
emitting stops between entries, so entries already forwarded can reach stdout. A `--no-sort` run
stops forwarding, and the display writer flushes what it had already formatted. The process then
exits 130 whatever the pipeline returned. v1.5.0 had no override: it awaited the in-flight request
and exited through its ordinary mapping — 0 for success, for an error rooted in `BrokenPipe`, or
for the engine's `Cancelled` error, otherwise the error's code [SRC src/ls_bin/mod.rs:61-83 @ d589df7]. Bucket listing (no target) returns before the handler is installed, so
there SIGINT takes the signal's default action, as a harness SIGTERM or SIGKILL does everywhere.
The quoted control flow is in
[the derivation](../research/v1.11.0/report.md#the-control-flow-quoted). None of this has been run.

## Memory model

Default sorted mode buffers every entry in one vector before sorting or emitting, so memory grows
with object count. `--no-sort` keeps no listing-sized output buffer, but its memory is not held
constant either. The three queues bound only the entries queued between stages, and can fill
under sustained backpressure from the output path; outside them sit each discovery prefix's full list of common
prefixes, one pending task per discovered prefix, every fetched page while its sends are blocked,
and, under `--max-depth`, the set of boundary prefixes already emitted
[SRC src/storage/s3/mod.rs:492,642-673,750-776 @ b745ccf] (claim `default-mode-buffers-all`,
`corrected`). Source does not establish how streaming memory scales. Recorded samples exist:
the v1.5.0 `--no-sort` smoke on 2,549 keys peaked at 22.4 MB, and the 21 `--no-sort` rows of
`2026-09-scale-diagnostics` each carry a `max_rss_kb` (near 50,000 KiB on the 4.08M fixture);
no memory was recorded at v1.11.0. Upstream's own figures — about 700–860 bytes per
object sorted, about 84 MB streaming "regardless of object count" — are upstream's runs
[DOC s3ls-rs README §Low memory usage]. The sort switches from the standard library's stable sort
to rayon's parallel sort at or above `--parallel-sort-threshold` entries (default 1,000,000) (claim
`sort-uses-rayon-past-threshold`); the latency step there is unmeasured
(claim `sort-threshold-latency-step-unmeasured`), and so is how memory scales
(claim `memory-scaling-unmeasured`). The v1.5.0 groundwork's single data point is 120.8 MB peak RSS
at 148,917 keys sorted (claim `full-bucket-smoke-peak-rss`)
[RUN ../receipts/smoke/recursive-tsv/full].

Ordering: sorted output is by key, compared as UTF-8 bytes. `--no-sort` output is in arrival order:
in key order within one prefix's pages, interleaved across parallel tasks.

## The api_calls counter

An atomic counter is incremented once at the start of each page fetch in both paths, and logged at
debug level (`-vv`) as `Listing pipeline completed api_calls=N`. It counts logical page fetches,
not HTTP requests: one counted fetch can cost several requests under the SDK's retries, and at
v1.11.0 a fetch abandoned on cancellation is still counted (claim `api-calls-is-page-fetch-count`).
An exact wire count needs SDK tracing or an external counter, such as the study's replay
instrument.

At v1.5.0 the full-bucket recursive smoke run counted 204 page fetches against a ~149-page
sequential floor (148,917 keys / 1,000), the delimiter levels' pages adding to the leaf drain
(claim `full-bucket-took-204-page-fetches`); prefix shape shows in the counts — 10 fetches for a
9,839-key leaf prefix, 19 for a 15,625-key branch, 1 for shallow and `--max-depth 1` root listings
(claim `page-fetch-counts-track-prefix-shape`) [RUN ../receipts/smoke/recursive-tsv/full]. At
v1.11.0 the 2,549-key `normals-hourly/` prefix logged 17 in each of the seven unrestricted
recursive listing modes — the six of them with a v1.5.0 smoke receipt logged 17 at v1.5.0 too
(there is no `recursive-one-nosort` receipt) — while `max-depth` (which also passes `-r`) and
`shallow-tsv` each logged 1 [OBS ../receipts/observations-v1.11.0/adapter-modes/observation.md].

## all-versions output contract

`-r --all-versions` switches to `ListObjectVersions` and adds a version-id column and possible
delete-marker rows; in text output the `IsLatest` column needs `--show-is-latest` as well, and the
capsule's mode does not pass it (the JSON formatter emits `IsLatest` for every version and delete
marker without the flag) (claim `all-versions-omits-is-latest-by-default`). The study's normalizer and
verifier key on the object key alone, so this mode can be checked only against a bucket with one
version per key: genuine version collapse, delete markers and `IsLatest` have never been exercised
(claim `versioned-bucket-fidelity-deferred`). The replay endpoint serves only `ListObjectsV2`, so
the adapter refuses this mode there.

## Output and escaping

- **TSV** (`--tsv`): date, size, then the requested optional columns in a fixed order (storage
  class, ETag, checksum, version id, …), key last, tab-joined; the ETag has its quotes trimmed; the
  date is whole-second RFC 3339 UTC with `Z`. A common-prefix row has an empty date and `PRE`.
- **NDJSON** (`--json`): one object per entry with `Key`, `LastModified`, `ETag` (quotes kept),
  `Size` and the optional fields present; the key is escaped only by JSON.
- **Aligned** and **one-line** (`-1`) print the same values in fixed columns, or the key alone.
- **Control characters.** Text output writes every control character in a key as the four
  characters `\xNN` unless `--raw-output`; JSON is exempt (claim `control-char-escaping`). A key
  with a real newline and a key with the literal text `\x0a` therefore print identically in text
  output. Only `--json` carries such keys losslessly; `--raw-output` prints the control bytes
  themselves, which a line-framed sink still cannot carry for a newline. The study's normalizer
  refuses a text-mode key holding s7cmd's escape sequence rather than guess
  ([`running.md`](running.md#adapter-and-harness-contract)).

The timestamp spelling is the same at both subjects: s3ls-rs 1.4.0 replaced `chrono` with `time`
and reproduces the old format [SRC src/types/datetime.rs:1-5,49-62 @ b745ccf].

## Container and process notes

- **Express One Zone**: detected by the `--x-s3` bucket-name suffix; parallel listing there is off
  unless `--allow-parallel-listings-in-express-one-zone` (claim `express-one-zone-opt-in`). Not
  testable on any bucket the study has used.
- **Process wrapper.** s7cmd's `ls_bin` returns exit codes to its dispatcher instead of calling
  `std::process::exit` as standalone s3ls does — for a bad config (2) and, since s7cmd 1.8.0, for
  SIGINT (130) — so `batch-run` survives a failing line (claim `process-wrapper-drops-exit-helper`).
  Its header still says it was vendored from s3ls-rs 0.4.1, a stale comment
  [SRC src/ls_bin/mod.rs:1-17 @ 1cb6a67].
- **CLI surface.** s7cmd hides each subcommand's `--auto-complete-shell` and, since 1.10.0, removes
  each subcommand's `--version`; `s7cmd ls --version` is an argument error and the version comes
  from `s7cmd --version` (claim `cli-surface-omits-auto-complete-shell`).
- **Environment variables.** Nearly every `ls` option also reads an environment variable named
  after it — `RECURSIVE`, `MAX_PARALLEL_LISTINGS`, `JSON`, `TSV`, `SORT`, `TARGET_REGION` and so
  on — so an inherited variable changes a run without changing its argv
  [SRC src/config/args/mod.rs:118-581 @ b745ccf]. Since s3ls-rs 1.2.0 the positional target no
  longer reads `TARGET`.
- **Target syntax.** Since s3ls-rs 1.4.1 a `?` or `#` directly after the bucket name
  (`s3://bucket?x`) is an argument error; after the `/` it is part of the prefix
  [SRC src/config/args/mod.rs:36-56 @ b745ccf]. The adapter always renders `s3://bucket/prefix`.
- **Rate limiting.** `--rate-limit-api` has a floor of 10 requests per second; since s3ls-rs 1.1.0
  it sustains exactly the configured rate, where 1.0.3 refilled one-tenth per interval
  (claim `rate-limit-floor-and-refill`, `contradicted`). The study has never used it.
