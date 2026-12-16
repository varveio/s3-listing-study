# Swath v0.6.0 — source derivation

This is the source-first derivation behind the current capsule pages: how a
`swath list s3://…` run lists a bucket, in outline, at one frozen commit;
the knobs; the source-derived risks; what this derivation deliberately does
not describe; and how it was checked. It is a derivation record, not current
navigation: the current explanation is
[`../docs/mechanism.md`](../docs/mechanism.md) and the canonical
propositions are in [`../data/claims.json`](../data/claims.json).

**Nothing here was run.** Every statement is about the mechanism as the
source states it, on the path named. Runtime behaviour — throughput, memory
peaks, request counts on a real bucket, what a given store sends — is
recorded as `unverified`. Code comments are the author's statements; where a
comment and the code disagree, the code is the finding. Upstream's
measurement documents and the figures quoted in code comments are dated
upstream claims and are not used as evidence.

## 1. Scope and frozen subject

| Item | Value |
| --- | --- |
| Project | [varveio/swath](https://github.com/varveio/swath) (Apache-2.0), maintained by Varve, which also maintains this study |
| Tag | `v0.6.0` |
| Commit | `4428c7ce12e173acc46a7c6965e776a58f4f7c70` |
| Path studied | `swath list s3://BUCKET[/PREFIX]` with text or local-dataset output |
| Out of scope | other providers, `swath du`, `refresh`, the replay server and endpoint checker in the same repository, direct bucket output (`-o s3://…`) |

At the tag, `CHANGELOG.md` files the 0.6.0 changes under `## Unreleased`
[SRC CHANGELOG.md:6 @ 4428c7c]. Bracketed `SRC path:lines` labels cite the
commit above.

## 2. Method

The source was split into five disjoint reading areas (engine, state and
ordering, output, requests and guards, run loop and resume), which produced
321 candidate claims. Two independent reviews re-derived each area from the
frozen commit. The first found anchors that resolved without carrying their
sentence and statements wrong in both directions; the second found that a
124-claim ledger over a 50,000-line engine kept producing statements whose
anchor did not contain every predicate. This version is therefore cut,
deliberately, to claims stated in outline, and the mechanisms it does not
describe are listed in § 5. The third and fourth reviews named nine risks
hidden by the cut; each was added back as its own claim (58 in all).

## 3. Mechanism in outline

### 3.1 Requests

The CLI opens the S3 source through `openS3` [SRC internal/cli/s3.go:154-206].
The range engine's `fetch` sends `ListObjectsV2`
[SRC internal/source/s3/s3.go:353-395], tree mode sends `ListObjectsV2`
per folder [SRC internal/source/s3/tree.go:125-143], and `--all-versions`
sends `ListObjectVersions` [SRC internal/source/s3/versions.go:252-268].
`HeadObject` and `HeadBucket` are called from the library live store
[SRC internal/source/s3/live.go:54,170,192,202], opened only by the public
package [SRC source/s3/s3.go:113]. The scope prefix is the URL text after
the bucket [SRC internal/source/s3/s3.go:103-113], lengthened by `narrowRoot`
only to a literal prefix every include shares
[SRC internal/filter/filter.go:401-450; internal/command/main.go:1674-1696].
Endpoint and path-style resolution: [SRC internal/cli/s3.go:259-263,284-307].
For a fresh current-object listing, `--s3-listing auto` resolves the store
from `--s3-compat` (auto: by endpoint host) and chooses tree mode for R2,
key ranges otherwise. On a fresh ordinary `swath list`, key ranges on an R2
host are refused; diagnostic commands and `swath resume` run in diagnostic
mode, which sets `RangeOnR2` and lifts that refusal. A resume with auto
takes the recorded listing when the recorded identity is available; tree
mode refuses `--all-versions`
[SRC internal/cli/s3.go:170-196; internal/command/commands.go:198-207; internal/command/main.go:1061-1065; internal/inventory/inventory.go:819-820,922-935; internal/source/s3/b2.go:79-92; internal/source/s3/listing.go:25-28,82-110,149-160; internal/source/s3/s3.go:209-217].

### 3.2 Division

The CLI's policy is seed on (first-page fetching with it), probes auto,
limiter on [SRC internal/cli/groups.go:80-88; internal/source/keyrange/policy.go:43-46];
`Root()` uses the seed when the policy enables it and the run is neither
sequential nor given a prior [SRC internal/source/keyrange/parallel.go:278-294].
The seed's discovery collects common prefixes in budgeted waves
[SRC internal/source/keyrange/seed.go:19-41,242-261,468-524]. When it
proceeds to tiling, cuts exclude prefixes at or below a resume key and
unacceptable ones, are subsampled by index to `Tiles(workers)`, may gain a
sentinel, end in an open tile, and are cut around reused certificates
[SRC internal/source/keyrange/seed.go:217-236,263-335; internal/source/keyrange/prior.go:43].
The one-page shortcut is `seedFirst` and `seedEmit`; it applies only with no
reused certificates, is end-checked first when the start is non-empty and
end checks apply, emits the rows left after its order check and resume
filtering, and fails on a truncated page without a token; a truncated page
with a token is discarded, and when tiling proceeds the first tile, starting
from the same bound, requests that page again (its response need not be
identical)
[SRC internal/source/keyrange/seed.go:174-215,298-335,349-395,401-435; internal/source/keyrange/parallel.go:562-568,598-615].

A range splits only after a page, inside its `expandRange`, by emitting two
children and returning [SRC internal/source/keyrange/parallel.go:896-919];
children reach the worker stack when it returns, while the drainer can
descend into a published child earlier and list it
[SRC internal/order/order.go:1178-1219,1344-1356,1364-1370,1477-1489,1712-1744,1811-1831].
With the CLI's options, `decide` refuses the split while demand is held by a
counted prior's window; otherwise it needs positive demand, which a
diagnostic slow split of a latency outlier can override (that path skips
ranking)
[SRC internal/source/keyrange/parallel.go:253-275,1088-1115,1237-1243; internal/source/keyrange/plan.go:35-49]. With probes
not off it prefers a boundary that `within` finds strictly between the
cursor and `hi`, except on the open frontier when a non-sliver synthesized
pivot was found at or beyond it [SRC internal/source/keyrange/parallel.go:1117-1152; internal/source/keyrange/structure.go:122-151].

### 3.3 Concurrency

`--workers` defaults to 64 with no S3 override
[SRC internal/inventory/inventory.go:413-417,457-459,504-509; internal/cli/s3.go:29-36],
is passed to the order stage [SRC internal/inventory/inventory.go:1326-1329]
and starts that many workers [SRC internal/order/order.go:781-793]; the
drainer lists an unclaimed queued range itself
[SRC internal/order/order.go:1729-1730,1896-1916]. The S3 provider installs
`Admission.New(workers)` on its own client [SRC internal/source/s3/s3.go:282-296].
The limiter admits while `inflight < limit`
[SRC internal/source/objhttp/limiter.go:199-205,232-238]; the limit starts
at `--workers`, or at `min(4, workers)` under the diagnostic slow start, and
growth stops at `--workers`
[SRC internal/source/objhttp/limiter.go:67,128-135,161-174,344-347]; `Release`
decreases it only for a fresh throttle with `nThrottled ≥ 0.15 ×
len(window)`, and `decrease` does nothing at limit 1
[SRC internal/source/objhttp/limiter.go:23-28,138-157,254-312]; `admit`
classifies each attempt's outcome [SRC internal/source/objhttp/objhttp.go:350-369].
`--no-adaptive-limit` sets `Limiter` false, and then no limiter is built
[SRC internal/cli/groups.go:88-97; internal/source/objhttp/admission.go:25-34].

### 3.4 Retries and requeue

The SDK client is built with `aws.NopRetryer`
[SRC internal/source/s3/client/client.go:143-162]; the client's meter fills
the retry defaults [SRC internal/source/s3/client/client.go:117-119; internal/source/objhttp/meter.go:16-19];
`Do` makes up to 9 attempts and wraps a retryable last failure as exhausted
[SRC internal/source/objhttp/objhttp.go:232-256,282-332]. S3 answers are
classified by `Error.Failure`, which sets no wait
[SRC internal/source/s3/client/classify.go:9-38]. The range engine is
given `objhttp.Requeue` and tree mode a requeue unless `FailExhausted`
[SRC internal/source/s3/s3.go:188-198; internal/source/s3/tree.go:63-76];
`listFollowing` re-asks a requeue-qualified failure while its context is
live, after `RequeueBackoff` [SRC internal/source/keyrange/engine.go:496-511,535-553],
and tree folder pages do the same and return other errors
[SRC internal/source/tree/delimited.go:324-337]. The seed shortcut does not
use the delimiter branch's error when it succeeds, and a probe ignores its
own [SRC internal/source/keyrange/seed.go:356-395; internal/source/keyrange/structure.go:174-181].
An XML syntax failure in a 200 (for `ListObjectsV2`, including a root whose
local name is not `ListBucketResult`, so a namespace-qualified one is
accepted) is `ErrSyntax`, retryable, and a final retryable
failure becomes `ExhaustedError`; a bad URL escape, decoded only on an exact
`url` echo, is `ErrInvalidPage`
[SRC internal/source/s3/client/client.go:411-421,464-478,512-523; internal/source/s3/client/xml.go:81-83,113-127,446-461,566-615,630-637; internal/source/objhttp/objhttp.go:90-97,147-204,312-318].

### 3.5 Checks

For current objects, `expandRange` drops resumed keys, then compares rows
with the cursor until the first key above `hi`; an invalid page becomes a
protocol violation [SRC internal/source/keyrange/parallel.go:687-709,715-743; internal/source/keyrange/engine.go:155-159].
The range engine's `fetch` checks the prefix
[SRC internal/source/s3/s3.go:368-371,397-416]; `send` compares each row
handed on, starting from the resume key [SRC internal/order/order.go:672-693,885-887].
The token search calls the client directly and can leave a continuation
unchecked [SRC internal/source/s3/tokencheck.go:135-218]. The end check's
eligibility expression is [SRC internal/source/keyrange/parallel.go:598,626-645],
with the sequential cap at [SRC internal/source/keyrange/engine.go:599-601];
`settle` can return without a request when no witness lies past the claim
and a confirmed floor covers it [SRC internal/source/keyrange/endcheck.go:242-262,612-629];
a detected omission can end as `source.Omitted`
[SRC internal/source/keyrange/endcheck.go:268-309], exit 1
[SRC internal/command/supervise.go:33-36,192-197]. `IsTruncated` is false
after `reset`, and each element replaces it, an empty one reading false
[SRC internal/source/s3/client/xml.go:86-87,171-194,261-278,494-505,808-811,975-986];
`KeyCount` is parsed with `parseInt` and discarded
[SRC internal/source/s3/client/xml.go:195-202,950-972]; the parser returns at
the first accepted root's close without examining what follows
[SRC internal/source/s3/client/xml.go:113-127,171-179].
Reconciliation runs only when no error remains after settlement
[SRC internal/inventory/inventory.go:1141-1147,1170-1192,1931-1937]. Source
coverage is `!truncated_at_max_keys` [SRC internal/source/keyrange/report.go:16-28],
cleared in final accounting for outcomes other than OK and incomplete
[SRC internal/command/supervise.go:367-375].

### 3.6 Order stage, outputs, publication

Every writing run reaches `order.Run` through `Prepared.Run`
[SRC internal/registry/registry.go:293-352; internal/bind/bind.go:139-156; internal/inventory/inventory.go:1034-1036,1433],
which can spill an emitter's buffered rows and replays spill to the sink
[SRC internal/order/order.go:1378-1452,1543-1578,1640-1649]. The budget rule
is `rowBudgetFor` [SRC internal/inventory/rowbudget.go:69-75,80-108]; the
spill cap is `spillMax`, fixed only by a positive `--spill-budget`, which
reaches `SpillLimits.Max` through the run config
[SRC internal/inventory/inventory.go:329-345; internal/command/flags.go:175-177; internal/command/main.go:1061-1072,1641-1647; internal/filter/filter.go:457-480];
spill locations are set in `orderOptions` and `textScratch`
[SRC internal/inventory/inventory.go:1334-1373,1409-1429]. Output
resolution is `resolveOutput` and `resolveText`
[SRC internal/command/output.go:151-166,178-245]. The text commit is
`Out.Commit` then `Pending.Commit`
[SRC internal/textout/textout.go:288-315; internal/dataset/replace.go:100-122],
run by `settleText` before reconciliation
[SRC internal/inventory/inventory.go:1141-1147,1456-1468]. For an ordinary
run the manifest is installed by `Publish`
[SRC internal/dataset/publish.go:482-513]; a journaled part is published by
`publishPart` after its record is appended and synced
[SRC internal/inventory/journal.go:985-1024; internal/journal/journal.go:356-370,403-437; internal/dataset/publish.go:571-573,591-606].

**Tree mode, in one paragraph.** A folder is listed whole by continuation
token and then sorted and handed on, by one worker
[SRC internal/source/tree/delimited.go:272-296,318-383]; a truncated page
with a missing or previously seen continuation token stops the run
[SRC internal/source/tree/delimited.go:357-367]. Nothing else about tree
mode is derived here.

### 3.7 Outcome and resume

Exit codes [SRC internal/command/supervise.go:30-44]; broken-pipe handling
and the later report write [SRC internal/command/main.go:128-130,1131-1143,1329-1359,330-345];
watchdog on unchanged liveness, warning once per idle period when a sample
finds the idle time at or past half but below the timeout [SRC internal/command/supervise.go:906-955; internal/inventory/progress.go:261-267,279-289];
deadline and spill-wait causes [SRC internal/command/main.go:1102-1119; internal/command/events.go:606-637];
signals [SRC internal/command/main.go:121-130,137-189; internal/command/supervise.go:517-520; internal/command/kill_unix.go:17-30];
request counters [SRC internal/inventory/report.go:142-158,761-768; internal/source/objhttp/objhttp.go:492-514].
The journal is created through `openJournal` and `openLocked` for a fresh run
whose source declares Resume (for the range engine, not with a positive
`--max-keys`) and without `--no-journal`
[SRC internal/inventory/journal.go:144-168,209-217,340-356; internal/cli/groups.go:111-112; internal/cli/flag.go:229-235; internal/source/keyrange/report.go:36-41; internal/source/s3/open.go:201-203; internal/source/s3/tree.go:230-233].
A resume checks resumability and identity, verifies parts
[SRC internal/inventory/journal.go:452-466,765-778,823-838], and, when a
last record exists, configures `Restart` with its maximum key, which also
becomes the order stage's `After` that the serial guard enforces, or, for a
final record, uses an empty provider without another listing
[SRC internal/inventory/journal.go:891-903,1151-1158; internal/inventory/inventory.go:946-952,1023-1026,1326-1329; internal/order/order.go:684-693,885-887; internal/bind/bind.go:97-102].
Certificates are validated and replayed with range, order and count checks
[SRC internal/order/durable_recover.go:664-689,762-815; internal/order/durable_replay.go:205-290].

## 4. Knob inventory (`swath list s3://…`)

"Literal" defaults are constants; "rule" defaults are computed on the host;
"unset" means no value applies until given.

| Knob | Default | Claim |
| --- | --- | --- |
| `-j, --workers N` | literal 64 | `workers-default-64` |
| `--sort-buffer SIZE` | rule from RAM, cgroup limit, `GOMEMLIMIT` | `sort-buffer-default` |
| `--spill-budget SIZE` | 0, selecting a rule that follows free disk (none if unmeasurable at the start) | `spill-cap-default` |
| `--no-adaptive-limit` | limiter on | `no-adaptive-limit-is-no-cap` |
| `--request-rate N` | 0 (unset) | `no-adaptive-limit-is-no-cap` |
| `--stall-timeout` | literal 10 min | `stall-watchdog` |
| `--max-duration`, `--spill-wait-timeout` | 0 (unset) | `stall-watchdog` |
| `--s3-listing`, `--s3-compat` | auto | `tree-mode-selection` |
| `--endpoint-url`, path-style flags | environment, else unset | `endpoint-and-path-style` |
| `-o`, `--format`, `--columns`, `--no-header` | stdout, auto | `stdout-format-auto` |
| filters, `--seed-from` | unset | `filters-client-side`, `seed-cuts-common-prefixes` |
| diagnostic only: `--no-seed`, `--structure`, `--slow-split`, `--sequential`, `--max-keys`, `--page-size`, `--trace`, spill switches, `--no-journal` | — | [SRC internal/cli/groups.go:98-125; internal/command/flags.go:187-189,207-221] |

Not derived here: the defaults of `--encoders`, `--request-timeout`, and the
credential, part and terminal flags.

## 5. Not derived here

Deliberately left out of the ledger and the pages; read the named files.

- **End-check internals** — ladders, witnesses, young keys, try counters,
  floors, re-asks and their request cost:
  `internal/source/keyrange/endcheck.go`.
- **Token-check internals** — risky tails, repair, search and expectations:
  `internal/source/s3/tokencheck.go`.
- **Seed budget arithmetic and sentinel conditions**:
  `internal/source/keyrange/seed.go`.
- **Split ranking, structure-probe gating and admission arithmetic**:
  `internal/source/keyrange/parallel.go`, `structure.go`, `admission.go`,
  `pivot.go`.
- **Limiter window, growth pace and latency valve; rate reservations**:
  `internal/source/objhttp/limiter.go`, `rate.go`.
- **Failure classification in full, timeouts, unreachable fail-fast,
  region and credentials**: `internal/source/s3/client/`,
  `internal/source/objhttp/objhttp.go`, `guard.go`,
  `internal/source/unreachable.go`.
- **Order-stage budget overshoot, spill admission, spill-cap formula,
  frames and read-ahead**: `internal/order/order.go`, `spill.go`,
  `readahead.go`, `internal/inventory/inventory.go`.
- **Tree mode** beyond § 3.6 (including its token validation details): `internal/source/tree/`,
  `internal/source/s3/tree.go`.
- **B2 and versions specifics**: `internal/source/s3/b2.go`, `versions.go`,
  `internal/source/keyrange/groups.go`.
- **Parquet parallel tail and seam checks**: `internal/order/segments.go`,
  `internal/parquetout/segments.go`.
- **Part sizing, calibration and age cuts**: `internal/parquetout/router.go`.
- **Forced-stop reporting internals**: `internal/command/supervise.go`,
  `terminal.go`.
- **Resume refusal branches, final-part recovery and what a restarted
  provider re-reads**: `internal/inventory/journal.go`,
  `internal/source/keyrange/parallel.go`, `internal/source/tree/delimited.go`.
- **JSONL, table output, ETag and owner details beyond `s3-columns`**:
  `internal/textout/`, `internal/source/s3/s3.go`.

## 6. Source-derived risks, ranked

Each is a possibility the code establishes; whether a real store or run
triggers it is unverified.

1. **An unchecked end on a chain with an empty initial After.** Its
   non-truncated page, or a page without `IsTruncated`, ends it, including on
   a resume whose safe start is empty when that interval is actually listed;
   a later empty or false `IsTruncated` can override an earlier true; source
   coverage can still say complete (`no-end-check-from-scope-start`,
   `empty-safe-start-unchecked-end`, `istruncated-last-occurrence-wins`,
   `coverage-complete-is-not-a-check`).
2. **A key hidden behind a page's first crossing of `hi`** can be discarded
   without an error (`nonmonotonic-page-hides-keys`); an entry without `Key`
   can pass the order checks as an empty first key
   (`absent-key-empty-string`); `KeyCount` is not compared with the entries
   (`keycount-discarded`); a result closed early with entries after it can be
   accepted as short (`trailing-content-after-root-ignored`).
3. **Discarded errors and inconclusive checks**: a successful seed shortcut
   drops the delimiter branch's error and builds no tiles from its prefixes,
   probe failures are ignored
   (`seed-shortcut-discards-delimiter-error`); a continuation after a risky
   tail can stay unchecked (`token-continuation-may-be-unchecked`); an end
   can be accepted on reaching a young witness (`young-witness-end-accepted`).
4. **A persistently retryable failure is re-asked while its context lives**
   (`requeue-forever`, `unparseable-200-requeued-forever`).
5. **Exit status, files and reports can overstate delivery**
   (`stdout-close-exit-0`, `stdout-partial-on-failure`,
   `text-file-temp-rename`, `text-rows-counts-buffered`,
   `manifest-is-commit`, `manifest-visible-before-sync-failure`,
   `stale-report-at-path`).
6. **Outstanding work after a limiter decrease; no shared permit cap without
   the limiter** (`limiter-bounds-attempts`, `no-adaptive-limit-is-no-cap`).
7. **Memory and disk beyond `--sort-buffer`** (`sort-buffer-default`,
   `spill-cap-default`, `spill-locations`).
8. **A resumed dataset can combine listing times**
   (`resume-not-point-in-time`).

## 7. Doc-versus-code disagreements

| Where | Says | Code |
| --- | --- | --- |
| `docs/format/schemas.md` (S3 rows) | the key is UTF-8 | swath's scanner decodes keys without a UTF-8 check [SRC internal/source/s3/client/xml.go:475-505,554-606] and its writer check tests only length [SRC internal/parquetout/writer.go:290-302] |
| progress snapshot comment [SRC internal/inventory/progress.go:157-159] | parts verified by size and MD5 | SHA-256 [SRC internal/inventory/journal.go:867-868] |
| writer comments [SRC internal/parquetout/writer.go:61-62,117] | parquet-go v0.32.0, klauspost/compress v1.19.1 | `go.mod` pins v0.33.0 and v1.20.5 [SRC go.mod:19-20] |
| `CHANGELOG.md` | 0.6.0 under `Unreleased` | tag is v0.6.0 |

Not a disagreement, an S3-specific choice: the S3 client asks the shared
pool for one client [SRC internal/source/s3/client/client.go:121-127]; the
pool's own size rounds workers/16 up and clamps it to 1 through 8, or uses a
supplied client [SRC internal/source/objhttp/pool.go:13,29-46].

## 8. Adjudications that changed a statement

| Question | Answer | Claim |
| --- | --- | --- |
| Can ranges in progress exceed `--workers`? | By one: the drainer lists an unclaimed range. | `workers-default-64` |
| Does an unparseable 200 fail after retries? | No: an XML syntax failure is retryable and requeued where requeue applies; an invalid escape is not retried. | `unparseable-200-requeued-forever`, `requeue-forever` |
| Does the current adaptive limit bound attempts already admitted? | No: `--workers` bounds permits; a decrease gates new admissions. | `limiter-bounds-attempts` |
| Is reconciliation before publication? | It runs after the text file is committed and after journaled parts may be in `data/`, and not at all after an earlier error. | `rows-reconciled` |
| Does a correct bounded range containing the scope's last key always end-check? | No: a last key equal to `hi` (outside group mode) reaches `hi`; an upstream comment's "only ranges above the last key" was withdrawn. | `end-check-trigger` |
| Are S3 dataset runs journaled by default? | Fresh eligible runs, yes; not with a positive `--max-keys` or with `--no-journal`. | `s3-dataset-journaled` |

## 9. Verification record

Mechanically, the repository's anchor checker resolves every ledger source
reference and every inline `SRC` reference at the frozen commit: 193 ledger source
references and 128 inline references across 85 `SRC` labels in this report. Semantically, each
surviving reference was opened and read for the condition its sentence
states, including every range the third independent review named; that
reading is this derivation's own, and the confirmation review is the
independent check. Earlier versions failed that check on 60 of 199
references, then on 47 further items, then on 77 of 206 references.

## 10. Coverage

**Read in full:** the range engine (`internal/source/keyrange/`), the S3
provider and client (`internal/source/s3/`, `client/`),
`internal/source/objhttp/`, `internal/order/` order, spill, window,
readahead, segments, `internal/source/tree/` delimited and tree,
`internal/inventory/` (row budget, report, progress, journal, most of
`inventory.go`), `internal/textout/`, `internal/parquetout/` writer, router,
binding, `internal/dataset/` layout, publish, replace,
`internal/journal/`, `internal/command/` main, supervise, flags, events,
output, `internal/cli/` s3, groups, `internal/filter/filter.go`,
`internal/bind/`, `internal/registry/registry.go`.

**Read in part, on the row path:** `reader/schema.go` (the S3 schema specs
and key cap), `internal/order/durable_replay.go` (`replayCert`,
`walkCert`), `internal/order/durable.go`, `durable_recover.go`.

**Not examined:** the external Parquet writer beyond the key-column
hand-off, the AWS SDK and Go standard library beyond the options swath
passes, other providers, the replay server and endpoint checker, the rest of
`reader/`, `refresh/`, Windows shims, direct bucket output.

## 11. Supplement: the pinned Parquet writer's key checks (2026-12-16)

A source reading of the dataset writer's hand-off to its external Parquet
module, at the v0.6.0 tag and at the module version its `go.mod` pins:
`github.com/varveio/seekparquet/go v0.5.0` [SRC go.mod:22], go.sum hash
`h1:UgF1yYBktuxJ8mPMLAtr2TxcID2ziyBvt5KQI/nB0Qk=`, which is commit
`9b56eecfbe5fbb81ac6d9e106c58369c7d5070dc` at tag `go/v0.5.0` of
`github.com/varveio/seekparquet`. The anchor checker resolves only the tested
repository, so the module's lines below are cited as text, not as checked
anchors.

swath's dataset writer creates each part with the module's part writer, keys
declared unique unless the schema groups versions
[SRC internal/parquetout/writer.go:214-228], fills a page's key
column with each row's key as raw bytes
[SRC internal/parquetout/writer.go:237-245; internal/parquetout/binding.go:97-101],
and hands a page to `WritePage` once it reaches the page's row or key-byte
limit, returning its error [SRC internal/parquetout/writer.go:261-287]; the last, partial page is handed
over when the part closes, and a failure there aborts the part
[SRC internal/parquetout/writer.go:314-322]. swath's own per-row check before
that is the key's length cap [SRC internal/parquetout/writer.go:290-302], and
the S3 schema declares the key a required STRING column
[SRC reader/schema.go:128,194].

In the module, `WritePage` fills the key column first and checks those keys
before encoding any column (`go/write/part.go` 456-470). `checkKeys` refuses a
null or empty key, and a key below the one before it or repeated under unique
keys, as profile violations; the errors it returns wrap `ErrProfile`
(481-499, 42-46).
`WritePage`'s documentation states that, unlike `WriteRows`, it does not check
that a STRING key is valid UTF-8 (KEY-6), leaving that to the caller and to
the module's profile-level validation (413-436).

So in dataset output an empty key fails the page write and with it the run,
while an otherwise accepted key that is not valid UTF-8 can enter the STRING
key column unchecked. The text writers do not reject an empty key or a key
that is not valid UTF-8: TSV escapes a backslash as `\\`, TAB, LF and CR as
`\t`, `\n` and `\r`, and other ASCII control bytes and bytes of an invalid
sequence as `\xHH`; JSONL checks UTF-8 and writes an invalid key with U+FFFD
substitutions; and the table writes the key through the TSV escaper
[SRC internal/textout/sink.go:192-202,218-229,250-255,389; internal/textout/textout.go:429-460]. Ledger:
`absent-key-empty-string`, `parquet-key-cap-1024`. Neither case was observed.
