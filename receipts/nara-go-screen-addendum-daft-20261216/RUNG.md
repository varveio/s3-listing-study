# NARA addenda for Daft and DataChain: what the rules decided

This applies the methodology's 2026-12-16 advancement rules
([`docs/methodology.md`](../../docs/methodology.md), Stage 1, with its
clarifications) to the four configurations that entered the NARA rung through
addenda. Every statement rests on a committed record:

- the two receipts and grading extracts: [Daft](README.md) (group `nara-add-daft`) and [DataChain](../nara-go-screen-addendum-datachain-20261216/README.md) (`nara-add-datachain`);
- the addendum plans and their rules files: [Daft](../../benchmark/plans/campaigns/nara-replay/go-screen-addendum-daft/nara-1950-census.yaml) ([rules](../../benchmark/plans/campaigns/nara-replay/go-screen-addendum-daft/nara-1950-census.rules.yaml)) and [DataChain](../../benchmark/plans/campaigns/nara-replay/go-screen-addendum-datachain/nara-1950-census.yaml) ([rules](../../benchmark/plans/campaigns/nara-replay/go-screen-addendum-datachain/nara-1950-census.rules.yaml));
- the FourCast addenda record, [`../fourcast-go-screen-addendum-daft-20261216/RUNG.md`](../fourcast-go-screen-addendum-daft-20261216/RUNG.md), which admitted them;
- the flat addendum plans: [Daft](../../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-daft/real-changesets.yaml) and [DataChain](../../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-datachain/real-changesets.yaml).

## Rule 1

The declared count is 13,540,306 for every cell: the manifest's 13,540,310
less 4. Each rules file excludes, per mode, the fixture's four zero-byte
directory-marker keys: Daft's glob drops zero-byte keys ending in `/` (claim
`glob-filters-markers`), and DataChain produces no row for a key ending in `/`
(claim `drops-slash-keys`).

Every attempt is `RESULT_BOUND` with replay evidence `COMPLETE`, subject and
worker exit 0, and every request answered 2xx; none was a Spot preemption, an
instrument refusal, a timeout or unbound evidence, so no replacement is owed.
All four pass.

| configuration | attempt | rows | grade | rule 1 |
| --- | --- | ---: | --- | --- |
| Daft glob-jsonl, c8 | `daft.0f81b7ab0de8.s1` | 13,540,306 | `TIMING_VALID` | pass |
| Daft glob-jsonl, c32 | `daft.0027edd13866.s1` | 13,540,306 | `PRESSURE_DEGRADED` | pass |
| DataChain list-storage-tsv, range_listing on | `datachain.6ea4a3a203a0.s1` | 13,540,306 | `TIMING_VALID` | pass |
| DataChain read-storage-snapshot, range_listing on | `datachain.bb91f1c3ef51.s1` | 13,540,306 | `TIMING_VALID` | pass |

In a functional screen a grade decides two things: whether a timeout is
unresolved infrastructure (rule 1), and whether a serial chain may be
projected (rule 3, which requires `TIMING_VALID`). Neither arises here: nothing
timed out, and no mode in these plans is a serial chain.
`daft.0027edd13866.s1` is `PRESSURE_DEGRADED` because 31 of its 596
structure-probe requests (5.2 %) overran their deadline in the server's own work.
A `TIMING_VALID` grade needs every shape's overrun fraction below 1 % (with a
mean at most 110 % of its deadline); a `CAPACITY_FAILED` grade needs a shape's
fraction above 10 % or a mean above 125 %, or replay CPU at or above 90 % in at
least 20 % of the samples. Its structure-probe mean was 14.4 % of the deadline
and none of its 64 replay-CPU samples reached 90 %. The server was under some
pressure while serving it; its wall time is not a timing, and screen rows are
never compared by wall time.

Recorded per attempt in the extracts (observations with attempt ids, not
comparisons; the box and memory ceiling of every cell are the plans',
n4-highcpu-8 with an 8 GiB subject ceiling):

| attempt | worker page | structure probe | pivot probe | 2xx answers | peak RSS (KiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `daft.0f81b7ab0de8.s1` | 13,456 | 596 | 0 | 14,052 | 2,215,932 |
| `daft.0027edd13866.s1` | 13,456 | 596 | 0 | 14,052 | 2,240,948 |
| `datachain.6ea4a3a203a0.s1` | 15,696 | 1 | 2 | 15,699 | 145,396 |
| `datachain.bb91f1c3ef51.s1` | 15,926 | 1 | 2 | 15,929 | 278,084 |

Daft's counts equal the 596 delimiter requests and 13,456 plain pages its NARA
plan header gave as the source model's expectation.

## Rule 2: Daft toward flat

Daft's `glob-jsonl` is the one mode these plans declare accumulating. With
`campaign.py rules project-memory` on each NARA attempt and the flat fixture's
13,868,442 rows:

| attempt | max_rss_kb | projected KiB | of the 8 GiB ceiling | band |
| --- | ---: | ---: | ---: | --- |
| `daft.0f81b7ab0de8.s1` (c8) | 2,215,932 | 2,269,632 | 27.1 % | advance |
| `daft.0027edd13866.s1` (c32) | 2,240,948 | 2,295,254 | 27.4 % | advance |

The flat Daft addendum plan's own header discloses the limit of this
arithmetic, without changing the rule: the projection scales by the row
total, the flat rung recorded that this did not bound rclone's walk on its
one-directory fixture, and Daft's walk also reads each directory's pages into
a buffer before passing anything on (claim `delimiter-walk-per-directory`), so
the same limit may apply to these cells.

## Flat cells admitted

Each flat addendum plan admits a cell when its configuration passed rule 1 on
every rung it entered (its FourCast addendum and its NARA addendum) and, for
Daft's accumulating mode, rule 2 from NARA projects flat below the ceiling or
in the confirmation band. All four are admitted:

| flat cell | FourCast attempt | NARA attempt | admitted |
| --- | --- | --- | --- |
| Daft glob-jsonl, c8 | `daft.b27d791aa664.s1` | `daft.0f81b7ab0de8.s1` | yes (rule 2: 27.1 %) |
| Daft glob-jsonl, c32 | `daft.43c7f5bcbb73.s1` | `daft.0027edd13866.s1` | yes (rule 2: 27.4 %) |
| DataChain list-storage-tsv, range_listing on | `datachain.74de785c6be6.s1` | `datachain.6ea4a3a203a0.s1` | yes |
| DataChain read-storage-snapshot, range_listing on | `datachain.c1e2e04545e5.s1` | `datachain.bb91f1c3ef51.s1` | yes |

No selection is made here.
