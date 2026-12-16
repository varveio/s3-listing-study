# Swath — mechanism

How `swath list s3://BUCKET[/PREFIX]` lists a bucket, splits the work,
holds rows, writes them and fails. The subject is Swath **v0.6.0**, commit
`4428c7c` of [varveio/swath](https://github.com/varveio/swath), the Go
implementation. Varve maintains both Swath and this study; the same rules
apply to it as to every other tool.

Everything on this page is **source-derived**: it says what the code at
that commit does, not what any run observed. Claim IDs in backticks resolve
in [`../data/claims.json`](../data/claims.json), which
owns each proposition's anchors and status (`supported` from source,
`unverified` where only a run could settle it). The full derivation, with
anchors inline and the questions settled while integrating it, is
[`../research/report.md`](../research/report.md).

## Architecture in one pass

A run has three stages joined by an ordering stage:

```
range engine ──► filters ──► order stage (reorder budget, spill) ──► one sink
 ListObjectsV2      row        one drainer, depth-first,              TSV / JSONL / table
 pages per range    predicates  strictly ascending keys               or Parquet dataset
```

- The **range engine** divides the key space into intervals `(lo, hi]` and
  lists each with its own continuation-token chain (claim `range-half-open`).
- **Filters** drop rows between the engine and the order stage, for every
  output form (claim `filters-client-side`).
- The **order stage** turns the ranges back into one ascending stream for
  every output — text included; `swath list` has no unordered mode (claims
  `all-outputs-through-order-stage`, `order-stage-no-merge`).
- One **sink** writes the stream: text to stdout or a file, or a Parquet
  dataset directory.

The only S3 operations on this path are `ListObjectsV2` and, with
`--all-versions`, `ListObjectVersions` (claim `list-calls-only`).

## Listing and pagination

Each request carries the scope prefix (used verbatim, with no slash added:
claim `prefix-verbatim`), `encoding-type=url` (claim
`encoding-type-url-always`) and `MaxKeys` 1000, which `swath list` cannot
change (claim `page-size-1000`). A chain's first request sends `StartAfter`
set to the range's lower bound; later requests send only the continuation
token (claim `start-after-first-request-only`). There is no end bound: a
range's last page usually reads past its `hi`, and the excess keys are
discarded (claim `no-end-bound-overfetch`).

### Initial division: the seed

`swath list` always seeds; the seed, probe and paging knobs exist only under
`swath diag list` (claim `seed-default-on`). Before any range lists, a
**delimiter seed** lists folder levels with
delimiter `/` in concurrent waves, within fixed budgets (64 requests, 6 round
trips, 4 levels, 4 pages per folder), descending only while a level holds
fewer folders than `--workers` (claim `seed-budgets`). The folders it finds
become tile bounds, subsampled by index to at most `min(1000, 4 × workers)`
(claim `seed-cuts-common-prefixes`). In the same first round trip the seed
fetches the scope's first data page; if that page is not truncated, it is
the whole listing (claim `seed-first-page-shortcut`). `--seed-from` replaces
the seed with tiles from an earlier dataset or cut file, which never marks
any range as covered (claim `seed-from-replaces-seed`).

### Splitting

There is no work stealing. After each page, the range's own worker may split
it at the page boundary into `(cursor, pivot]` and `(pivot, hi]` (claim
`owner-side-split`), but only while some worker is idle (claim
`split-on-idle-demand`). Pivots are synthesized from the keys already seen,
or taken from a folder boundary found by a small delimiter probe (claims
`pivots-synthesized`, `structure-probes`); bounded ranges must also pass
density gates (claim `bounded-split-admission`). A key holding a control
character, invalid UTF-8 or a non-character is never sent as a start bound,
so a range cannot split on such a cursor (claim `unsafe-keys-block-splits`).
Splits are not journaled (claim `splits-not-journaled`).

### Concurrency

`--workers` (default 64, independent of CPU count: claim
`workers-default-64`) is the number of goroutines that take ranges from a
LIFO stack (claim `workers-are-listing-goroutines`). Each range has one data
page in flight; a probe or an end-check ladder may run beside it (claim
`one-data-page-per-range`), and the single drainer lists an unclaimed range
itself, one more than `--workers` (claim `drainer-expands-unclaimed-range`).

What bounds requests in flight is the **adaptive limiter**: every HTTP
attempt waits for one of at most `--workers` permits (claim
`limiter-bounds-attempts`). It lowers the limit only on throttle answers —
429, 503 or a `SlowDown`-family code — and only when they are at least 15 %
of a window that grows with `--workers`; latency and timeouts only stop it
growing (claim `limiter-cuts-only-on-throttle`). Against a store that never
throttles it is a fixed semaphore. `--no-adaptive-limit` removes the cap
entirely (claim `no-adaptive-limit-is-no-cap`); `--request-rate` adds a
per-second cap (claim `request-rate-cap`). All requests share one HTTP
transport (claim `one-http-transport`).

## Requests, retries and correctness guards

The AWS SDK's own retries are off; swath's loop attempts a request at most 9
times with full-jitter backoff capped at 5 s (claims `sdk-retries-off`,
`retry-nine-attempts-full-jitter`) and ignores `Retry-After` (claim
`no-retry-after-on-s3`). Which failures are retried is fixed by status and
code (claim `failure-classes`). After the 9 attempts are spent on a
transient failure, the engine **asks the page again without end**, backing
off 2 s to 60 s (claim `requeue-forever`); a 200 whose body does not parse
is treated the same way (claim `unparseable-200-requeued-forever`). The
attempt deadline is `--request-timeout`, 30 s (claim
`request-timeout-per-attempt`). A 2xx body over 16 MiB fails the run
(claim `body-cap-16mib`), as does a malformed `%` escape in a key (claim
`bad-url-escape-fatal`). The region is not discovered: a wrong one fails the
run (claim `no-region-discovery`). Credentials come from the AWS SDK chain
(claim `credentials-sdk-chain`); a custom endpoint, from the flag or the
environment, turns on path-style addressing (claim `endpoint-and-path-style`).

Guards that fail a run rather than drop or repeat a key:

- keys out of order within a chain, or outside the request prefix (claim
  `order-and-prefix-violations-fatal`), and any row not strictly above the
  previous one at the sink (claim `global-order-guard`);
- the **end check**: a non-truncated page that did not reach its range's
  upper bound claims the scope ends there; if a key the run saw elsewhere
  past that point still exists after three re-asks, the run fails as omitted
  keys (claims `end-check-trigger`, `end-check-omission-fails-run`). In a
  healthy run this costs about one ladder of `1 + 2d` one-key requests
  (claim `end-check-healthy-cost`); keys written during the run are ignored
  (claim `end-check-young-keys`);
- the **token check** on pages ending in a key XML cannot carry (claim
  `token-check`), and a 1,024-token window on chains of empty pages (claim
  `empty-page-chains`);
- the row-count reconciliation before publication, which is a count check,
  not a completeness check (claim `rows-reconciled`).

Two limits of the end check matter for reading results: a chain that starts
at the scope's beginning is never checked (claim
`no-end-check-from-scope-start`), and a page with no `IsTruncated` element
reads as final (claim `missing-istruncated-is-final`).

## State, buffering and memory

The order stage holds rows that arrived ahead of the drain point, up to the
**reorder budget** `--sort-buffer`. Its default is 1/16 of the least of
physical memory, the cgroup limit and `GOMEMLIMIT`, between 128 KiB and
1 GiB (claim `sort-buffer-default`); it is not a resident-memory cap (claim
`sort-buffer-not-rss-cap`) and can be exceeded by stated terms (claim
`budget-overshoot-terms`). When it is full, ranges not being drained spill
to disk and listing continues (claim `spill-keeps-listing`); spill frames
are compressed and checksummed (claim `spill-format`). Spill goes beside the
output, or under `$TMPDIR` for stdout (claim `spill-locations`), capped by
default at half the free disk (claim `spill-cap-default`). Without a counted
`--seed-from`, nothing else limits how far listing runs ahead of the output
(claim `no-window-without-seed-from`).

**Tree mode** (`--s3-listing tree`, the default on Cloudflare R2: claim
`tree-mode-selection`) lists folder by folder instead: each folder is read
whole by one worker and sorted in memory, never split (claim
`tree-folder-whole-never-split`), within fixed staging limits (claim
`tree-staging-limits`), and without the token and end checks (claim
`tree-no-token-or-end-check`).

## Output and normalization

Responses are decoded by swath's own XML scanner (claim `own-xml-scanner`).
Keys are URL-decoded only when the response echoes `EncodingType` (claim
`url-decode-on-echo-only`). Each object becomes one row in the nine-column
`swath/s3-objects/v1` schema (claim `s3-columns`): the ETag loses one pair
of quotes (claim `etag-quotes-stripped`), a missing size is 0 and a missing
time the epoch (claim `missing-size-is-zero`), times are microseconds,
truncated (claim `mtime-microseconds-truncated`), owners only with
`--s3-fetch-owner` (claim `fetch-owner-opt-in`). Rows come only from data
pages (claim `listed-counts-data-rows-only`).

Output form follows `-o` and `--format` (claim `stdout-format-auto`). TSV is
lossless for any key (claim `tsv-escaping-lossless`); JSONL replaces invalid
UTF-8 (claim `jsonl-invalid-utf8-lossy`); Parquet refuses keys over 1,024
bytes (claim `parquet-key-cap-1024`) and does not check UTF-8 (claim
`parquet-key-utf8-unchecked`). Upstream's schema page calls the key UTF-8;
the code does not enforce it (claim `doc-key-utf8-not-enforced`). Part
flags apply to datasets only (claims `part-flags-refused-for-text`,
`part-defaults`).

A text file is renamed into place only after an error-free run (claim
`text-file-temp-rename`) — but before the final reconciliation (claim
`text-committed-before-reconcile`). Stdout has no commit: a failed run
leaves the rows already written (claim `stdout-partial-on-failure`). A
dataset exists once `manifest.json` is installed; a journaled run can leave
parts without one (claim `manifest-is-commit`).

## Outcome, interruption and resume

For the range engine the report's `complete` is true for every run that ends
without error (claim `coverage-complete-is-not-a-check`). Exit codes are
fixed (claim `exit-codes`); 0 also covers a stdout reader closing early and
an empty prefix (claims `stdout-close-exit-0`, `empty-listing-exit-0`). The
stall watchdog ends a run with no progress after 10 minutes (claim
`stall-watchdog`); `--max-duration` and `--spill-wait-timeout` are off by
default (claim `max-duration-and-spill-wait`); an endpoint that never
answers stops the run after 30 s (claim `unreachable-fail-fast`). Signals
stop the run gracefully, with a 15 s forced exit (claim `signal-handling`),
after which the process re-raises the signal (claim `signal-exit-by-death`).
`-q` hides warnings (claim `quiet-hides-warnings`). `--report FILE` is
written on failure too (claim `report-written-on-failure`); its request
counts are totals (claim `report-requests-totals`) and its peak RSS is the
swath process's (claim `report-peak-rss`).

Dataset runs are journaled by default; text runs cannot resume (claim
`s3-dataset-journaled`). A part's journal record is synced before the part
is published (claim `journal-commit-before-publish`). A resume verifies the
retained parts and lists only above the last one (claim
`resume-after-last-part`), does not re-check what it retains (claim
`resume-not-point-in-time`), and accepts a different swath build (claim
`resume-version-not-in-identity`).

## Source-derived risks

These follow from the code; none was observed in a run. The ranking and
reasoning are in [`../research/report.md`](../research/report.md) § 5.

1. **A short listing can be reported complete.** `complete` records that no
   stop occurred; the first chain of the scope trusts the store's
   `IsTruncated` (claims `coverage-complete-is-not-a-check`,
   `no-end-check-from-scope-start`, `missing-istruncated-is-final`). The
   exposure is S3-compatible stores that end a listing early.
2. **A persistently failing page never fails the run on its own**; only the
   watchdog or a deadline ends it (claims `requeue-forever`,
   `unparseable-200-requeued-forever`, `stall-watchdog`).
3. **Exit 0 does not by itself mean the whole listing was delivered**
   (claims `stdout-close-exit-0`, `empty-listing-exit-0`,
   `stdout-partial-on-failure`, `text-committed-before-reconcile`).
4. **Throttling is handled by code and status only, and slowly at high
   `--workers`** (claims `no-retry-after-on-s3`,
   `limiter-cuts-only-on-throttle`, `no-adaptive-limit-is-no-cap`).
5. **`--sort-buffer` bounds neither memory nor disk** (claims
   `sort-buffer-not-rss-cap`, `budget-overshoot-terms`, `spill-cap-default`,
   `no-window-without-seed-from`).
6. **Output forms disagree on unusual keys** (claims `parquet-key-cap-1024`,
   `parquet-key-utf8-unchecked`, `jsonl-invalid-utf8-lossy`).
7. **Tree mode reads a folder on one worker and has fixed staging limits**
   (claims `tree-folder-whole-never-split`, `tree-staging-limits`).
8. **A resumed dataset is not a point-in-time listing** (claim
   `resume-not-point-in-time`).

Questions only a run can settle — request count per key, end-check cost,
peak memory, throughput, HTTP/2 connection sharing, behaviour on a store
that does not list in byte order — are recorded as `unverified` claims
(`request-count-unmeasured`, `end-check-requests-unmeasured`,
`peak-memory-unmeasured`, `throughput-unmeasured`,
`http2-connection-sharing-unmeasured`, `non-byte-order-store-silent-miss`).
