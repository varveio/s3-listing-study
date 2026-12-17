# Flat addenda for Daft and DataChain: what the rules decided

This applies the methodology's 2026-12-16 advancement rules
([`docs/methodology.md`](../../docs/methodology.md), Stage 1, with its
clarifications) to the four configurations that entered the flat rung through
addenda. Every statement rests on a committed record:

- the two receipts and grading extracts: [Daft](README.md) (group `flat-add-daft`) and [DataChain](../real-changesets-go-screen-addendum-datachain-20261216/README.md) (`flat-add-datachain`);
- the addendum plans and their rules files: [Daft](../../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-daft/real-changesets.yaml) ([rules](../../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-daft/real-changesets.rules.yaml)) and [DataChain](../../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-datachain/real-changesets.yaml) ([rules](../../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-datachain/real-changesets.rules.yaml));
- the NARA addenda record, [`../nara-go-screen-addendum-daft-20261216/RUNG.md`](../nara-go-screen-addendum-daft-20261216/RUNG.md), which admitted all four cells, and the FourCast addenda record it cites.

## Rule 1

The staged count is 13,868,442 for every cell, the audited rows of the staged
part. No key holds a `/`, so neither rules file declares an exclusion: Daft's
glob filter drops none of these keys (claim `glob-filters-markers`, and the
query over every key its plan header cites), and DataChain drops none (claim
`drops-slash-keys`).

Every attempt is `RESULT_BOUND` with replay evidence `COMPLETE`, subject and
worker exit 0, and every request answered 2xx; none was a Spot preemption, an
instrument refusal, a timeout or unbound evidence, so no replacement is owed.
All four pass.

| configuration | attempt | rows | grade | rule 1 |
| --- | --- | ---: | --- | --- |
| Daft glob-jsonl, c8 | `daft.f92a0a6ac942.s1` | 13,868,442 | `TIMING_VALID` | pass |
| Daft glob-jsonl, c32 | `daft.6d8ed0a5ba35.s1` | 13,868,442 | `TIMING_VALID` | pass |
| DataChain list-storage-tsv, range_listing on | `datachain.d2bece0e8879.s1` | 13,868,442 | `TIMING_VALID` | pass |
| DataChain read-storage-snapshot, range_listing on | `datachain.176b440bae8c.s1` | 13,868,442 | `TIMING_VALID` | pass |

The width of each Daft attempt is its recorded command (`--max-connections 8`
and `--max-connections 32`, `receipt.json`'s `evidence.argv`). In a functional
screen a grade decides only whether a timeout is unresolved infrastructure
(rule 1) and whether a serial chain may be projected (rule 3); nothing here
timed out and no mode in these plans is a serial chain. Every attempt had at
least the gate's five resource samples (134, 134, 10 and 16), no shape
overran its deadline, and no replay-CPU sample reached 90 %.

Recorded per attempt in the extracts (observations with attempt ids, not
comparisons; the box and memory ceiling of every cell are the plans',
n4-highcpu-8 with an 8 GiB subject ceiling):

| attempt | worker page | structure probe | pivot probe | 2xx answers | peak RSS (KiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| `daft.f92a0a6ac942.s1` | 0 | 13,869 | 0 | 13,869 | 2,907,884 |
| `daft.6d8ed0a5ba35.s1` | 0 | 13,869 | 0 | 13,869 | 2,924,124 |
| `datachain.d2bece0e8879.s1` | 14,426 | 1 | 2 | 14,429 | 122,392 |
| `datachain.176b440bae8c.s1` | 14,416 | 1 | 2 | 14,419 | 269,768 |

**Daft issued only delimiter-shaped requests on this fixture.** Each of its
attempts sent 13,869 structure-probe requests, the shape the server gives a
`delimiter=/` request (it prices a request by its syntax;
[`docs/methodology.md`](../../docs/methodology.md), Stage 1), and the server counted 13,869 HTTP requests from it in
all, so it sent no plain page and no pivot probe. That is the count the flat
Daft plan's header gave as the source model's expectation (13,869 delimiter
requests and no plain page, the root holding no common prefix to fall back
from); the header stated it as an expectation, not a check. Each request was
priced at the 88 ms structure deadline; these are the same counts the flat
rung recorded for every s7cmd configuration and rclone's walk
([`../real-changesets-go-screen-20261216/RUNG.md`](../real-changesets-go-screen-20261216/RUNG.md)).

## Rule 2: an observation on its limit

Daft's `glob-jsonl` is the one mode these plans declare accumulating. The
NARA addenda record admitted both cells to this rung under rule 2, projecting
them at 27.1 % and 27.4 % of the 8 GiB (8,388,608 KiB) ceiling. The observed
peaks exceeded both projections without reaching the ceiling:

| attempt | projected from NARA (KiB) | observed peak (KiB) | observed of the ceiling | observed over projected |
| --- | ---: | ---: | ---: | ---: |
| `daft.f92a0a6ac942.s1` (c8; from `daft.0f81b7ab0de8.s1`) | 2,269,632 (27.1 %) | 2,907,884 | 34.7 % | ×1.28 |
| `daft.6d8ed0a5ba35.s1` (c32; from `daft.0027edd13866.s1`) | 2,295,254 (27.4 %) | 2,924,124 | 34.9 % | ×1.27 |

This is a recorded observation, not a rule change, and it is consistent with
the methodology's dated note on rule 2's limit: the projection scales by the
fixture's row total, and it does not bound a mode whose accumulation follows
something else. The flat Daft plan's header disclosed before the run that the
same limit might apply here, since Daft's walk reads each directory's pages
into a buffer before passing anything on (claim `delimiter-walk-per-directory`)
and this fixture is one directory. Both cells stayed below the ceiling and
pass. Flat is the last selection rung (NBM is a separate diagnostic that runs
after selection is frozen), so no projection is made from these attempts.

## Configurations of Daft and DataChain that passed all three rungs

All four:

| configuration | FourCast | NARA | flat |
| --- | --- | --- | --- |
| Daft glob-jsonl, c8 | `daft.b27d791aa664.s1` | `daft.0f81b7ab0de8.s1` | `daft.f92a0a6ac942.s1` |
| Daft glob-jsonl, c32 | `daft.43c7f5bcbb73.s1` | `daft.0027edd13866.s1` | `daft.6d8ed0a5ba35.s1` |
| DataChain list-storage-tsv, range_listing on | `datachain.74de785c6be6.s1` | `datachain.6ea4a3a203a0.s1` | `datachain.d2bece0e8879.s1` |
| DataChain read-storage-snapshot, range_listing on | `datachain.c1e2e04545e5.s1` | `datachain.bb91f1c3ef51.s1` | `datachain.176b440bae8c.s1` |

The FourCast and NARA ids are those the earlier addenda records give. The
selection is not made here; it is in
[`../2026-12-screen-selection.md`](../2026-12-screen-selection.md).
