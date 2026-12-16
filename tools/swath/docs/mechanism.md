# Swath — mechanism

How `swath list s3://BUCKET[/PREFIX]` lists a bucket, splits the work,
holds rows, writes them and fails. The subject is Swath **v0.6.0**, commit
`4428c7c` of [varveio/swath](https://github.com/varveio/swath), the Go
implementation. Varve maintains both Swath and this study; the same rules
apply to it as to the other tools.

Everything on this page is **source-derived**: it says what the code at
that commit does under the stated conditions, not what any run observed.
Claim IDs in backticks resolve in [`../data/claims.json`](../data/claims.json),
which owns each proposition's anchors and status (`supported` from source,
`unverified` where a run would be needed). A few `supported` claims also
cite the one local observation of the released binary; what that
observation does and does not show is in [`running.md`](running.md), and it
changes nothing on this page. The derivation, with anchors
inline and the questions settled while integrating it, is
[`../research/report.md`](../research/report.md). "Default" below means a
plain `swath list` run; switches that exist only under `swath diag list`
are named where they change a statement.

## Architecture in one pass

```
range engine ──► filters ──► order stage (reorder budget, spill) ──► one sink
 ListObjectsV2      row        one drainer, depth-first,              TSV / JSONL / table
 pages per range    predicates  ascending-key check                   or Parquet dataset
```

- The **range engine** divides the key space into intervals `(lo, hi]` and
  lists each with its own continuation-token chain (claim `range-half-open`).
  On Cloudflare R2, by default, a folder walk replaces it (tree mode, below).
- **Filters** drop rows between the engine and the order stage (claim
  `filters-client-side`).
- The **order stage** turns the ranges back into one ascending stream. Every
  `swath list` output that writes rows goes through it, text included; only
  a dry run (`swath du`, `swath diag count`) does not (claims
  `all-outputs-through-order-stage`, `order-stage-no-merge`).
- One **sink** writes the stream: text to stdout or a file, or a Parquet
  dataset directory.

The S3 operations the source sends are `ListObjectsV2`, or
`ListObjectVersions` with `--all-versions`; bucket output (`-o s3://…`) adds
write calls and the AWS credential chain may call credential services
(claim `list-calls-only`).

## Listing and pagination

A request carries the scope prefix — used verbatim, with no slash added,
unless `--include` patterns narrow it (claim `prefix-verbatim`) — and
`encoding-type=url` (claim `encoding-type-url-always`). Range-engine data
and seed pages ask for 1,000 keys; probes ask for 32 and end-check steps for
1; the page size is settable only under `swath diag list` (claim
`page-size-1000`). A chain's first request sends `StartAfter` equal to the
range's lower bound (none when it is empty); later requests send the
continuation token, except B2 long-key restarts (claim
`start-after-first-request-only`). No end bound is sent, so a bounded
range's last page usually reads past its upper bound and the extra keys are
discarded — an over-read on most range ends (claim `no-end-bound-overfetch`).

### Initial division: the seed

With the default policy and no `--seed-from`, the engine starts with a
**delimiter seed**; `--no-seed` and `--sequential` exist only under `swath
diag list` (claim `seed-default-on`). The seed lists folder levels with
delimiter `/` in concurrent waves, descending to the next level only while
that level has fewer folders than `--workers` and its budgets (64 requests,
6 round trips, 4 levels, 4 pages per folder chain) allow (claim
`seed-budgets`). The folders it found, minus those at or below a resume key
and those unusable as a bound, become tile bounds, subsampled by index — not
by key mass — to at most `min(1000, 4 × workers)` (claim
`seed-cuts-common-prefixes`).

On a fresh run the seed's first wave also fetches the scope's first data
page. If that page is not truncated it is emitted as the whole listing;
otherwise it is discarded and the first tile fetches it again, one extra
request (claim `seed-first-page-shortcut`). `--seed-from` replaces the seed
with tiles from a local dataset or cut file; per the code's comment the
prior sets only the first tiles and never marks a range as listed (claim
`seed-from-replaces-seed`).

### Splitting

There is no work stealing. After a non-final page, the worker listing a
range may split it at the page boundary into `(cursor, pivot]` and
`(pivot, hi]` (claim `owner-side-split`). It is considered only while
`workers − ranges being listed − queued ranges` is positive (narrower under
a counted `--seed-from` window; diag `--slow-split` adds more), largest
estimated remainders and the open frontier first (claim
`split-on-idle-demand`). Pivots are synthesized from keys already seen or
taken from a folder boundary a probe found (claims `pivots-synthesized`,
`structure-probes`). A bounded range with a page-density estimate is split
only if the estimate leaves at least two pages, one per child; four
refusals in a row admit the split anyway, and the estimate, read from one
page's keys, can be wrong (claim `bounded-split-admission`). A page ending
on a key that is not valid UTF-8 or holds a control character, a
non-character or a surrogate cannot be a split point; the next page is
evaluated again (claim `unsafe-keys-block-splits`). Splits are not journaled
(claim `splits-not-journaled`).

Structure probes cost requests: up to 3 delimiter listings of 32 keys,
beside the range's next page, sent only on the open frontier or on a range
with stall evidence, and only while a worker is idle and fewer than 8
consecutive probes on the lineage came back without a folder (claim
`structure-probes`).

### Concurrency

`--workers` (default 64 whatever the CPU count; claim `workers-default-64`)
sets how many worker goroutines take ranges from a LIFO stack and list them
(claim `workers-are-listing-goroutines`); the drainer lists one more range
itself when it reaches one nobody claimed (claim
`drainer-expands-unclaimed-range`). A range has one data page in flight at
a time; a probe or an end-check ladder may run beside it, and the seed sends
waves (claim `one-data-page-per-range`).

With the default **adaptive limiter**, each HTTP attempt of the listing
client waits for a permit, so attempts in flight are bounded above by the
current limit, which starts at and never exceeds `--workers` (claim
`limiter-bounds-attempts`). Throttle answers — 429, 503 or a
`SlowDown`-family code — are the only answers that lower it, and only when
they make up at least 15 % of a window that grows with `--workers`; latency
and timeouts only stop it growing (claim `limiter-cuts-only-on-throttle`).
`--no-adaptive-limit` removes the bound altogether (claim
`no-adaptive-limit-is-no-cap`); `--request-rate` adds a per-second bound
(claim `request-rate-cap`). The CLI's listing client uses one HTTP transport
(claim `one-http-transport`).

## Requests, retries and guards

The AWS SDK's retries are off (claim `sdk-retries-off`). One client call
makes at most 9 attempts with full-jitter backoff capped at 5 s, stopping
earlier on success or a non-retryable failure (claim
`retry-nine-attempts-full-jitter`); `Retry-After` is not honoured (claim
`no-retry-after-on-s3`). Which failures are retried is decided by status,
code and error type (claim `failure-classes`). When a range-engine or
tree-mode request exhausts its attempts on a retryable failure, it is
**asked again after a 2–60 s backoff for as long as the run lives**; only
`--stall-timeout`, `--max-duration` or a signal ends that (claim
`requeue-forever`). A 200 whose body does not parse is retryable and is
re-asked the same way (claim `unparseable-200-requeued-forever`). A
malformed `%` escape in a key, or a body over 16 MiB, fails the run at once
(claims `bad-url-escape-fatal`, `body-cap-16mib`). Each attempt's deadline is
`--request-timeout`, 30 s (claim `request-timeout-per-attempt`).

The region is not discovered; an answer naming another region fails the run
(claim `no-region-discovery`). Credentials come from the AWS SDK chain unless
`--anonymous` or a bearer command is given (claim `credentials-sdk-chain`); a
custom endpoint, from the flag or the environment, turns on path-style
addressing (claim `endpoint-and-path-style`). While nothing has answered,
deterministic connect failures stop the run after at most 30 s (claim
`unreachable-fail-fast`).

The guards below each detect a particular symptom and stop the run; none of
them certifies that a listing is complete.

- **Order and prefix.** A key at or below the chain's cursor, or a key or
  folder outside the request prefix, is a protocol violation (claim
  `order-and-prefix-violations-fatal`). At the sink, a row not strictly
  above the previous one fails the run (claim `global-order-guard`).
- **End check.** A non-truncated page that did not reach its range's upper
  bound, in a chain whose first request had a `StartAfter`, is checked as a
  claim that the scope ends there (claim `end-check-trigger`). A key or
  folder the run saw past that point that still exists after three re-asks
  fails the run as omitted keys (claim `end-check-omission-fails-run`). An
  unwitnessed claim costs a ladder of 1 + 2d one-key requests unless a
  confirmed claim below it or a ladder in flight covers it (claim
  `end-check-healthy-cost`); keys modified since about the run's start are
  not witnesses (claim `end-check-young-keys`). **Excluded:** a chain whose
  first request has no `StartAfter` — the seed's one-page shortcut and the
  first tile until its first split — takes the store's `IsTruncated=false`
  as the end (claim `no-end-check-from-scope-start`), and a page with no
  `IsTruncated` element reads as final (claim
  `missing-istruncated-is-final`).
- **Token check.** On a truncated page ending in a key XML cannot carry, up
  to 4 extra requests check the next page's start; past 4 pages the token
  is left unchecked (claim `token-check`). Chains of empty pages are
  followed under a 1,024-token cycle window (claim `empty-page-chains`).
- **Reconciliation.** Row counts must agree between provider, order stage
  and writer before publication — a check on rows lost inside swath, not on
  keys the server never returned (claim `rows-reconciled`).

## State, buffering and memory

The order stage holds rows that arrived ahead of the drain point up to the
**reorder budget**. Without an explicit `--sort-buffer` the budget follows a
rule: 1/16 of the least of physical memory, the cgroup limit and
`GOMEMLIMIT`, between 128 KiB and 1 GiB, or 128 MiB if none is detected
(claim `sort-buffer-default`). It is an upper bound on rows and scheduler
metadata held, not on resident memory: pages in flight, encoders,
compression and tree-mode staging are outside it (claim
`sort-buffer-not-rss-cap`), and stated terms let held rows exceed it (claim
`budget-overshoot-terms`). With spill on (every writing `swath list` run),
a full budget sends rows of ranges not being drained to disk while workers
keep listing; workers wait only when spill is refused too (claims
`spill-keeps-listing`, `spill-format`). Spill goes beside the output, or
under `$TMPDIR` for stdout; tmpfs draws only a warning (claim
`spill-locations`). The default spill cap is half the free disk less a
reserve, rising with free space (claim `spill-cap-default`). Without a
counted `--seed-from`, nothing else bounds how far listing runs ahead of
the output (claim `no-window-without-seed-from`). A killed text run leaves
its scratch directory behind (claim `killed-text-run-leaves-scratch`).

**Tree mode** is the default only on Cloudflare R2 (claim
`tree-mode-selection`). Each folder is read whole, page after page, by one
worker and sorted in memory before it is handed on; folders are never split
(claim `tree-folder-whole-never-split`). One folder over 64 MiB of staging
stops the run unresumably (claim `tree-staging-limits`). Tree mode runs no
token check and no end check (claim `tree-no-token-or-end-check`).

## Output and normalization

Responses are decoded by swath's own XML scanner, which does not validate
UTF-8 (claim `own-xml-scanner`). Keys are URL-decoded when the response
echoes `EncodingType` as `url`, and taken verbatim otherwise (claim
`url-decode-on-echo-only`). Each object becomes one row in the nine-column
`swath/s3-objects/v1` schema (claim `s3-columns`): the ETag loses one pair of
quotes (claim `etag-quotes-stripped`), a missing size becomes 0 and a missing
time the epoch (claim `missing-size-is-zero`), times are microseconds,
truncated (claim `mtime-microseconds-truncated`), and owner columns are
filled with `--s3-fetch-owner` and null otherwise (claim
`fetch-owner-opt-in`). Rows come from data pages; seed, probe and check
pages produce none (claim `listed-counts-data-rows-only`).

The output form follows `-o` and `--format` (claim `stdout-format-auto`).
TSV is lossless for any key (claim `tsv-escaping-lossless`); JSONL replaces
invalid UTF-8 (claim `jsonl-invalid-utf8-lossy`); a Parquet dataset run
fails on a key over 1,024 bytes, which text output accepts (claim
`parquet-key-cap-1024`), and writes invalid UTF-8 into its STRING key
column unchecked (claim `parquet-key-utf8-unchecked`). Upstream's schema
page calls the key UTF-8; the code does not enforce it (claim
`doc-key-utf8-not-enforced`). `--part-*` flags are refused with text (claim
`part-flags-refused-for-text`); parts are cut at 64 MiB and, by default,
every 30 s (claim `part-defaults`).

A text file is renamed into place after a run that returned no error (claim
`text-file-temp-rename`) and before the last reconciliation, which can still
fail the run (claim `text-committed-before-reconcile`). Stdout has no commit:
a failed or stopped run leaves the rows already written, with nothing in
the stream marking it incomplete (claim `stdout-partial-on-failure`).
`output.text.rows` counts rows written into the writer's buffer, which can
exceed what a reader received (claim `text-rows-counts-buffered`). A dataset
exists once `manifest.json` is installed; a journaled run can leave parts
without one (claim `manifest-is-commit`).

## Outcome, interruption and resume

For the range engine, the report's `complete` is true for any run that ends
without error, except one capped by diag `--max-keys` (claim
`coverage-complete-is-not-a-check`). Exit codes are fixed (claim
`exit-codes`); exit 0 also covers a stdout reader closing early (claim
`stdout-close-exit-0`) and a prefix with no keys (claim
`empty-listing-exit-0`). The stall watchdog stops a run after 10 minutes in
which its liveness count — rows, parts and key-space progress — did not
rise (claim `stall-watchdog`); `--max-duration` and `--spill-wait-timeout` are off by
default (claim `max-duration-and-spill-wait`). The first signal stops the
run gracefully and a 15 s forced exit follows if needed (claim
`signal-handling`), after which a Unix process re-raises the signal (claim
`signal-exit-by-death`). `-q` hides warnings (claim `quiet-hides-warnings`).
`--report FILE` is written on failure too, but not on a parse error or
SIGKILL (claim `report-written-on-failure`); its request counts are totals
(claim `report-requests-totals`) and its peak RSS is the swath process's
(claim `report-peak-rss`).

A local dataset run is journaled unless diag `--no-journal` is given, and is
refused when its filesystem refuses directory syncs; text runs keep no
journal and cannot resume (claim `s3-dataset-journaled`). A part's journal
record is synced before the part is published (claim
`journal-commit-before-publish`). A resume with a matching identity and an
intact journal verifies the retained parts and lists above the last one;
it is refused on a mismatched identity, an altered part, a protocol
violation or a text run (claim `resume-after-last-part`). It does not
re-check what it retains (claim `resume-not-point-in-time`) and accepts a
different swath build (claim `resume-version-not-in-identity`).

## Swath's own costs

Requests beyond keys/1000, each source-derived and each unmeasured in total
(claim `request-count-unmeasured`): the discarded first data page on any
scope larger than a page (claim `seed-first-page-shortcut`); seed folder
listings, up to 64 (claim `seed-budgets`); structure probes (claim
`structure-probes`); end-check ladders and re-asks (claims
`end-check-healthy-cost`, `end-check-requests-unmeasured`); token-check
pages (claim `token-check`); the over-read page at most bounded range ends
(claim `no-end-bound-overfetch`); and, on a persistently failing page,
re-asks without end until a stall timeout (claim `requeue-forever`).

## Source-derived risks

These follow from the code; none was observed in a run. The ranking and its
reasoning are in [`../research/report.md`](../research/report.md) § 6.

1. **A short listing can be reported complete.** `complete` records that no
   stop occurred, and the scope's first chain takes the store's
   `IsTruncated` as the end (claims `coverage-complete-is-not-a-check`,
   `no-end-check-from-scope-start`, `missing-istruncated-is-final`). The
   exposure is S3-compatible stores that end a listing early.
2. **A persistently failing page does not fail the run by itself**; the
   watchdog or a deadline ends it, and only once nothing else progresses
   (claims `requeue-forever`, `unparseable-200-requeued-forever`,
   `stall-watchdog`).
3. **Exit 0 does not by itself mean the whole listing was delivered**
   (claims `stdout-close-exit-0`, `empty-listing-exit-0`,
   `stdout-partial-on-failure`, `text-committed-before-reconcile`,
   `text-rows-counts-buffered`).
4. **Throttling is recognised by status and code, and the limiter reacts
   more slowly at high `--workers`** (claims `no-retry-after-on-s3`,
   `limiter-cuts-only-on-throttle`, `no-adaptive-limit-is-no-cap`).
5. **`--sort-buffer` bounds neither resident memory nor disk** (claims
   `sort-buffer-not-rss-cap`, `budget-overshoot-terms`, `spill-cap-default`,
   `no-window-without-seed-from`).
6. **Output forms disagree on unusual keys** (claims `parquet-key-cap-1024`,
   `parquet-key-utf8-unchecked`, `jsonl-invalid-utf8-lossy`).
7. **Tree mode reads a folder on one worker within fixed staging limits**
   (claims `tree-folder-whole-never-split`, `tree-staging-limits`).
8. **A resumed dataset is not a point-in-time listing** (claim
   `resume-not-point-in-time`).

What a run would have to settle — request count per key, end-check cost,
peak memory, throughput, HTTP/2 connection sharing, behaviour on a store
that does not list in byte order, the tree-mode folder capacity — is
recorded as `unverified` (claims `request-count-unmeasured`,
`end-check-requests-unmeasured`, `peak-memory-unmeasured`,
`throughput-unmeasured`, `http2-connection-sharing-unmeasured`,
`non-byte-order-store-silent-miss`, `tree-folder-object-capacity`).
