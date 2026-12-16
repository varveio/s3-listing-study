# Swath — mechanism

How `swath list s3://BUCKET[/PREFIX]` lists a bucket, in outline. The
subject is Swath **v0.6.0**, commit `4428c7c` of
[varveio/swath](https://github.com/varveio/swath), the Go implementation.
Varve maintains both Swath and this study; the same rules apply to it as to
the other tools.

Everything here is **source-derived**: what the code at that commit does on
the stated path, not what a run observed. Claim IDs in backticks resolve in
[`../data/claims.json`](../data/claims.json), which holds each claim's exact
wording, conditions and anchors; where this page summarises, the claim
governs. This page is deliberately an outline: the mechanisms listed in
[report § 5, "Not derived here"](../research/report.md#5-not-derived-here)
are not described, and nothing here should be read as describing them.

## Requests

The CLI's listing source sends `ListObjectsV2`, or `ListObjectVersions`
with `--all-versions` (claim `list-calls-only`). The scope prefix is the URL
text verbatim, lengthened only when every include shares a longer literal
prefix (claim `prefix-verbatim`). The endpoint comes from `--endpoint-url`
or the AWS endpoint variables, and a custom endpoint turns on path-style
addressing unless a path-style flag is given (claim
`endpoint-and-path-style`).

For a fresh current-object listing, `--s3-listing auto` selects a
folder-by-folder walk (tree mode) when the store resolves to Cloudflare R2
(by endpoint host, or `--s3-compat r2`) and the range engine otherwise; on
a fresh ordinary `swath list`, key ranges on an R2 host are refused, while
diagnostic commands and `swath resume` lift that refusal (claim
`tree-mode-selection`).

## Dividing the key space

By default the range engine first runs a delimiter discovery. When it
proceeds to tiling, the common prefixes it collected, less those at or
below a resume key or unusable as a bound, become tile bounds, subsampled by index to at most `min(1000, 4 × workers)` (claim
`seed-cuts-common-prefixes`). With no reused spill certificates its first
wave also fetches the scope's first data page; on a fresh run a page that is
not truncated, once its order check passes, is emitted as the whole listing
(claim `seed-first-page-shortcut`), and the delimiter branch's error is then
discarded and its prefixes build no tiles (claim
`seed-shortcut-discards-delimiter-error`).

A range splits only after a page, inside its own worker, which publishes two
children; workers receive them when that worker returns, though the drainer
can reach a published child earlier. A split is refused while demand is
held by a counted `--seed-from` window, otherwise needs positive scheduling
demand (which a diagnostic slow split can override), and can use a probed
folder boundary or a synthesized key, under the conditions in claim
`owner-side-split`.

## Concurrency

`--workers` (default 64) starts that many worker goroutines listing ranges;
the drainer can list one more (claim `workers-default-64`). With the default
adaptive limiter, at most `--workers` application attempts hold permits; a
decrease lowers the limit for new admissions and revokes nothing (claim
`limiter-bounds-attempts`). Only fresh classified throttle answers, at or
above the 0.15 fraction of the window, decrease the limit; timeouts, latency
and recent throttling can inhibit growth without causing a decrease (claim
`limiter-cuts-only-on-throttle`). `--no-adaptive-limit` removes the shared
permit cap; `--request-rate` only reserves spaced send times (claim
`no-adaptive-limit-is-no-cap`).

## Retries and requeue

SDK retries are off; a call makes up to 9 application attempts with
full-jitter backoff, and `Retry-After` is not honoured (claim
`retry-nine-attempts-full-jitter`). A range-engine or tree-mode list call
that returns an exhausted retryable failure is asked again while its context
is live and the requeue policy applies (the CLI's does), with a first sleep
of 1–2 s doubling to 60 s. Errors propagated on required paths end the
listing; a successful seed shortcut discards the delimiter branch's error,
and an advisory probe's error is ignored (claim `requeue-forever`). An XML
syntax failure in a 200 is retryable and so re-asked in the same way; an
invalid URL escape is not retried (claim
`unparseable-200-requeued-forever`).

## Checks on what the server returns

Each check detects particular symptoms; none certifies that a listing is
complete.

- **Order and prefix.** For current objects, page rows are compared with the
  chain's cursor up to the first key above `hi`; the range engine's ordinary
  fetch prefix-checks each page; the drainer's serial path compares each row
  with the previous one (claim `order-and-prefix-violations-fatal`). The
  auxiliary token search bypasses the prefix check, and a continuation after
  a risky tail can stay unchecked (claim
  `token-continuation-may-be-unchecked`).
- **End claims.** A non-truncated page on an eligible chain that did not
  reach `hi` is checked; the check can issue further requests and can accept
  the claim, continue the chain where allowed, or fail the run with omitted
  keys (claim `end-check-trigger`). A chain whose initial After is empty is
  not checked (claim `no-end-check-from-scope-start`), which can include a
  resume whose safe start shortens to empty when that interval is actually
  listed (claim `empty-safe-start-unchecked-end`). Each `IsTruncated` element
  replaces the last (claim `istruncated-last-occurrence-wins`), and the parser
  stops at the first accepted root's close (claim
  `trailing-content-after-root-ignored`).
- **Reconciliation.** If no error remains after the order stage and text
  settlement, row counts are compared; for text that compares the provider
  with the order stage (claim `rows-reconciled`).

Source coverage `complete` is the absence of a `--max-keys` truncation, not a
verification; final accounting can clear it (claim
`coverage-complete-is-not-a-check`).

## Ordering, memory and spill

Includes sharing a literal prefix are the only filters that change the
request; all filters drop rows before the order stage (claim
`filters-client-side`). Every writing `swath list` output goes through the
order stage, which drains ranges in key order and can spill buffered rows;
there is no unordered mode (claim `all-outputs-through-order-stage`). The
budget's default is a rule from detected memory; it is an accounting and
admission threshold that admission can exceed, not a resident-memory cap
(claim `sort-buffer-default`). A positive `--spill-budget` fixes the spill
cap; otherwise it follows free disk space, with no automatic cap when free
space cannot be measured at the start (claim `spill-cap-default`). Stdout
text spills under `os.TempDir()` (claim `spill-locations`).

## Outputs

Without `-o`, `--format auto` gives a terminal a table unless `--columns` or
`--no-header` is set, and TSV otherwise; `-o NAME.tsv` or `NAME.jsonl`,
optionally `.gz` or `.zst`, writes one file (claim `stdout-format-auto`).
Current-object rows follow `swath/s3-objects/v1` (claim `s3-columns`); TSV
is lossless with `\N` for null (claim `tsv-escaping-lossless`); TSV and
JSONL print times in UTC with six fraction digits, truncated from the wire
value (claim `mtime-microseconds-truncated`). Parquet fails on a key over
1,024 bytes that reaches its writer; text has no such check; and in dataset output an
otherwise accepted key that reaches the pinned SeekParquet page writer can enter the
STRING key column without UTF-8 validation (claim `parquet-key-cap-1024`).

A text file is renamed into place after an error-free run, and later steps
can still fail with it in place (claim `text-file-temp-rename`). Stdout has
no completion trailer (claim `stdout-partial-on-failure`), and
`output.text.rows` is credited by successful segment or chunk writes into
the buffer, before the flush, so it can
differ from delivered rows in either direction (claim
`text-rows-counts-buffered`). For an ordinary run a dataset exists once its
manifest is installed; a journaled run can leave parts without one (claim
`manifest-is-commit`), and a manifest rename can succeed before a failing
directory sync (claim `manifest-visible-before-sync-failure`).

## Outcome, report, resume

Exit codes are in claim `exit-codes`. A detected broken pipe on stdout gives
an OK outcome with `complete: false`, and exit 0 if the later report write
succeeds (claim `stdout-close-exit-0`). The stall watchdog stops a run whose
sampled liveness has stayed unchanged for the timeout, and warns once per idle
period if a sample finds the idle time at or past half but below the timeout;
`--max-duration` and `--spill-wait-timeout` set other stop
causes (claim `stall-watchdog`). Signals and the forced exit are in claim
`signal-handling`; an older report can remain at the `--report` path (claim
`stale-report-at-path`). The report's request counters and what they count
are in claim `report-requests-totals`.

Eligible fresh dataset runs are journaled (claim `s3-dataset-journaled`). A
resume verifies the journaled parts; when a last record exists it configures
the provider's restart at that record's maximum key, which the order stage
also enforces, and when the last record is final it publishes the retained
work without another listing (claim `resume-after-last-part`);
recovery's checks are local, so a resumed dataset can combine listing times
(claim `resume-not-point-in-time`).

## Source-derived risks

Each is a possibility established by the code; whether a real store
triggers it is unverified. Ranked in
[report § 6](../research/report.md#6-source-derived-risks-ranked).

1. A listed chain whose initial After is empty ends at its first
   non-truncated page (or page without `IsTruncated`, or whose last
   `IsTruncated` is false) unchecked, and source coverage can still say
   complete (claims `no-end-check-from-scope-start`,
   `empty-safe-start-unchecked-end`, `istruncated-last-occurrence-wins`,
   `coverage-complete-is-not-a-check`).
2. A page can lose an in-range key that follows its first key above `hi`
   without an error (claim `nonmonotonic-page-hides-keys`); an entry without
   `Key` can pass the order checks as an empty first key, which a dataset
   run's Parquet writer refuses and the text writers accept (claim
   `absent-key-empty-string`); `KeyCount` is not compared with the entries
   (claim `keycount-discarded`); a result closed early with entries after it
   can be accepted as short (claim `trailing-content-after-root-ignored`).
3. Errors can be discarded or checks left inconclusive: the shortcut's
   delimiter error, advisory probe failures, unchecked continuations, and an
   end accepted at a young witness (claims
   `seed-shortcut-discards-delimiter-error`,
   `token-continuation-may-be-unchecked`, `young-witness-end-accepted`).
4. A request that keeps failing retryably is re-asked while its context
   lives (claims `requeue-forever`, `unparseable-200-requeued-forever`).
5. Exit status, files and reports can overstate delivery (claims
   `stdout-close-exit-0`, `stdout-partial-on-failure`,
   `text-file-temp-rename`, `text-rows-counts-buffered`,
   `stale-report-at-path`, `manifest-visible-before-sync-failure`).
6. Admitted attempts stay outstanding after a limiter decrease, and
   `--no-adaptive-limit` removes the shared permit cap (claims
   `limiter-bounds-attempts`, `no-adaptive-limit-is-no-cap`).
7. `--sort-buffer` bounds neither resident memory nor disk (claims
   `sort-buffer-default`, `spill-cap-default`, `spill-locations`).
8. A resumed dataset can combine listing times (claim
   `resume-not-point-in-time`).

What only a run can settle is recorded `unverified`: claims
`request-count-unmeasured`, `end-check-requests-unmeasured`,
`peak-memory-unmeasured`, `throughput-unmeasured`,
`non-byte-order-store-silent-miss` and `help-text-is-release-artifact`.
