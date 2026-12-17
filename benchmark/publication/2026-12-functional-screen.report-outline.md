# 2026-12-functional-screen: report outline and export procedure (draft)

A draft for the owner. It is the outline of `results/2026-12-functional-screen/REPORT.md`,
which does not exist yet, and the procedure that would create the release
directory. Nothing here has been exported. The release spec and chart spec are
beside this page:
[`2026-12-functional-screen.yaml`](2026-12-functional-screen.yaml) and
[`2026-12-functional-screen.charts.yaml`](2026-12-functional-screen.charts.yaml).

## Open decisions for the owner

These were taken provisionally so the draft could be written; each can change.

1. The release id, `2026-12-functional-screen`.
2. Publishing before the live stage, which has not run.
3. Including the two post-selection diagnostic rows on the blockchain fixture.
4. `wall_time_comparison: false`, with `outcome.wall_seconds` kept in every row
   as a recorded property of the run.

## Report outline

The report follows [`benchmark/docs/publishing.md`](../docs/publishing.md#writing-the-report):
every number checked against the committed release files or labelled with its
source, every claim in a table with its attempt id, one number per sentence,
and the vocabulary there. No figure below is final; the export decides them.

| section | what it says | cites |
| --- | --- | --- |
| What this release is | An uncalibrated functional screen on the Go replay server: whether each configuration completed, with its count, requests and memory; diagnostic rows only; the claim ceiling in one sentence. | the release spec; [`docs/methodology.md`](../../docs/methodology.md), "Material screening change — 2026-12-16" |
| Who is behind it | Varve maintains the study and builds Swath; the selection had no discretionary step. | [`README.md`](../../README.md#who-is-behind-this); [`receipts/2026-12-screen-selection.md`](../../receipts/2026-12-screen-selection.md) |
| The funnel | Three selection rungs, then the selection, then a post-selection diagnostic on the largest fixture; the largest fixture attempted per configuration and why no larger one was scheduled. | the rung records: [FourCast](../../receipts/fourcast-go-screen-20261216/README.md) and its addenda, [NARA](../../receipts/nara-go-screen-20261216/RUNG.md), [flat](../../receipts/real-changesets-go-screen-20261216/RUNG.md), and their addenda records |
| Outcome matrix | The table below, filled with attempt ids. | the rung records; the selection record |
| The rules as applied | Rule 1's classes, rule 2's projections and its recorded limit, rule 3's serial chains, the addenda rule. | the rung records; `docs/methodology.md` |
| The selection | The two configurations, each step and where each other configuration left it, the seeded draw with its command and output; reproduces the selection record's last two tables and links the rest. | [`receipts/2026-12-screen-selection.md`](../../receipts/2026-12-screen-selection.md) |
| The post-selection diagnostic | Both configurations completed on the blockchain fixture, request counts as the plan expected, the latency cross-check's three controls; walls only as each row's property. | [its record](../../receipts/aws-public-blockchain-post-selection-diagnostic-20261217/RECORD.md); [the fixture audit](../plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/README.md) |
| The instrument in this release | The two Go images and which rows ran on each; the build's qualification; how the timing grades fell and what a grade means for a functional row; the instrument's skews linked, not restated. | [`docs/instrument.md`](../../docs/instrument.md); [the qualification record](../../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md) |
| Disclosures | Each of the spec's disclosures in one line, linked: Swath's FourCast-tuned constant, s7cmd's connect timeout, the per-class boxes, the unpinned credential version, the tools with no row. | the release spec; the pages each disclosure names |
| What has not run | The live-S3 stage; the NBM s7cmd revisit; disky and s4cmd. | [the live plan](../plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml); [the NBM plan](../plans/campaigns/nbm-replay/go-screen/noaa-nbm-grib2-pds.yaml) |
| What this release does not establish | No timing, rate, ranking or live-S3 claim; count agreement is not key-by-key verification; replay is not S3; the selection is not a finding that a configuration is better. | the claim ceiling; [`docs/instrument.md`](../../docs/instrument.md#known-skews) |
| Audit and reproduction boundary | Plans, receipts and records committed; fixtures private; how a reader checks a row against its receipt. | the receipts; the spec's `fixtures-not-published` |
| Publication decisions | The four open decisions above, as the owner settles them. | this page |

### Outcome matrix (statuses only; the report adds attempt ids)

`passed` = passed rule 1; `tool's result` = a bound attempt that failed a rule-1
check; `unresolved` = no conclusive attempt; `projected` = a committed rule-3
projection, never a row; `not run` with its reason; `completed` = completed under
the post-selection paragraph.

| configuration | FourCast | NARA | flat | blockchain |
| --- | --- | --- | --- | --- |
| aws-cli s3api-v2-text (serial) | passed | not run (rule 3) | not run (rule 3) | not run |
| minio-mc recursive-json (serial) | passed | not run (rule 3) | not run (rule 3) | not run |
| s3kor list (serial) | passed | not run (rule 3) | not run (rule 3) | not run |
| rclone recursive-fastlist (serial) | passed | not run (rule 3) | not run (rule 3) | not run |
| s5cmd recursive-with-dirs (serial) | passed | not run (rule 3) | not run (rule 3) | not run |
| s3-fast-list list (serial, accumulating) | passed | not run (rules 2 and 3) | not run | not run |
| obstore stream-jsonl (serial) | passed | projected | projected | not run |
| s5cmd fanout, two widths (assisted) | passed | not run (assisted) | not run (assisted) | not run |
| s3-fast-list hinted, two widths (assisted) | passed | not run (assisted) | not run (assisted) | not run |
| rclone recursive-walk c8 | passed | tool's result | not run | not run |
| rclone recursive-walk c64 | passed | passed | tool's result | not run |
| ps3 list, prefix-count 5000 | unresolved | not run | not run | not run |
| ps3 list, prefix-count 500 | passed | passed | passed | not run |
| s7cmd, c16 depth 2; c64 depth 4 | passed | passed | passed | not run |
| s7cmd, c64 depth 2 (selected) | passed | passed | passed | completed |
| s3p ls-raw c16 | passed | passed | passed | not run |
| s3p ls-raw c100 (selected) | passed | passed | passed | completed |
| swath list-tsv c16, c64 | passed | passed | passed | not run |
| daft glob-jsonl c8, c32 | passed | passed | passed | not run |
| datachain, both modes, range_listing on | passed | passed | passed | not run |
| datachain, both modes, range_listing off | passed | not run (diagnostic) | not run (diagnostic) | not run |

The cells come from the committed records: the FourCast receipt's grading
extract and the NARA plan's header for FourCast, the NARA and flat records,
the addenda records, the FourCast addenda record for obstore's projection, and
the blockchain record. The report fills each with its attempt id.

## Export procedure

From [`benchmark/docs/publishing.md`](../docs/publishing.md#generating-a-release),
by the operator, with access to the ledger and the evidence store:

```bash
set -euo pipefail
uv run python -m benchmark.public_export \
    --state "<state-directory>/campaign.db" \
    --release benchmark/publication/2026-12-functional-screen.yaml \
    --output results \
    --cache-dir .cache/public-export
uv run python -m benchmark.public_validate \
    --release-dir results/2026-12-functional-screen
```

The chart spec beside the release spec is picked up by the release id. The
export rewrites `results/README.md` and `results/latest.json`; the 2026-09
release's directory is read, not written.

### What the export refuses on, and what was checked offline

| refusal | checked offline | |
| --- | --- | --- |
| A row whose tool slice is not the current registered build's (a Swath row after a `tools/swath/` change, for instance) | `tools/` has changed since the first dispatch only for disky and the tools that registered later; the capsules of every tool with a row, Swath's included, are unchanged since their groups ran | holds |
| A `(tool, mode)` the capsule no longer declares | no adapter of a tool with a row changed since its group ran | holds |
| A SeekParquet fixture whose manifest is missing from the store, unreadable, or does not hash to the fixture digest | local copies of the three manifests (FourCast, NARA, blockchain) hash to the plans' `fixture_sha256`; the store's copies are not checked offline | partly |
| A staged SeekParquet fixture with no public fixture identity (a URI outside `/fixtures/`), or one fixture id with two digests or layouts | every plan's `fixture_uri` is under `/fixtures/`, one digest per fixture | holds |
| A release spec the loader refuses (an `include` other than `all-terminal`, a non-boolean ceiling flag) | the spec loads through `public_export.load_release_spec` | holds |
| A chart spec that references a field the ceiling does not permit, or orders by anything but explicit ids | the chart spec passes `public_render.refuse_wall_time_charts` | holds |
| A chart naming an attempt the release does not hold | all 58 ids are in the committed receipts of this ledger's groups | holds, until the export confirms |
| A ledger whose schema the reader does not support | the ledger records suite `campaign-2026-12`, schema 3, the reader's version | holds |
| A frozen release's directory as a destination | `results/2026-09-scale-diagnostics/` is not written | holds |
| Any forbidden text in a generated file (a `gs://` URI, a home path, an account) | the release files do not exist yet; the report must not quote the fixture audits' `gs://` URIs | at export |

Not a refusal, but checked: every plan in the spec's `plans:` is the plan its
receipt names, and its bytes at this commit equal its bytes at the harness
revision its group was dispatched from, so the `plan_sha256` the rows will
carry is the plan that ran. The flat fixture is a Java-era parts bundle whose
count comes from its staged `fixture.json`; the other three take theirs from
their verified manifests. One attempt, `ps3.0b5e4e28d5ae.s1`, has no
`result.json`; it exports as an unbound row and the manifest discloses it.

Stop here: the export, the report and the reseal are the next steps, after the
owner's decisions.
