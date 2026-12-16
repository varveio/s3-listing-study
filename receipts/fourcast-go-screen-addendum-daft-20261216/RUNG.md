# FourCast addenda for obstore, Daft and DataChain: what the rules decided

This applies the methodology's 2026-12-16 advancement rules
([`docs/methodology.md`](../../docs/methodology.md), Stage 1, with its
clarifications) to the three tools registered after the FourCast rung ran,
which entered it through addenda. Every statement rests on a committed record:

- the three receipts and grading extracts: [obstore](../fourcast-go-screen-addendum-obstore-20261216/README.md) (group `fc-add-obstore`), [Daft](README.md) (`fc-add-daft`) and [DataChain](../fourcast-go-screen-addendum-datachain-20261216/README.md) (`fc-add-datachain`);
- the addendum plans and their rules files: [obstore](../../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-obstore/noaa-nws-fourcastnetgfs-pds.yaml), [Daft](../../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-daft/noaa-nws-fourcastnetgfs-pds.yaml), [DataChain](../../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-datachain/noaa-nws-fourcastnetgfs-pds.yaml);
- the rule calculators (`campaign.py rules`, [`running.md`](../../benchmark/docs/running.md#screening-rule-calculators)) for rules 2 and 3.

## Rule 1

The staged count is 4,081,170 for every cell, with no per-mode exclusion (each
plan's header). Every attempt is `RESULT_BOUND` with replay evidence
`COMPLETE`, subject and worker exit 0, and every request answered 2xx; none was
a Spot preemption, an instrument refusal, a timeout or unbound evidence, so no
replacement is owed. All seven pass.

| cell | attempt | rows | grade | rule 1 |
| --- | --- | ---: | --- | --- |
| obstore stream-jsonl | `obstore.98f710ec3615.s1` | 4,081,170 | `TIMING_VALID` | pass |
| Daft glob-jsonl, c8 | `daft.b27d791aa664.s1` | 4,081,170 | `TIMING_VALID` | pass |
| Daft glob-jsonl, c32 | `daft.43c7f5bcbb73.s1` | 4,081,170 | `PRESSURE_DEGRADED` | pass |
| DataChain list-storage-tsv, range_listing on | `datachain.74de785c6be6.s1` | 4,081,170 | `INSUFFICIENT_EVIDENCE` | pass |
| DataChain read-storage-snapshot, range_listing on | `datachain.c1e2e04545e5.s1` | 4,081,170 | `TIMING_VALID` | pass |
| DataChain list-storage-tsv, range_listing off | `datachain.8a6158b9732b.s1` | 4,081,170 | `TIMING_VALID` | pass |
| DataChain read-storage-snapshot, range_listing off | `datachain.88763da0ac6b.s1` | 4,081,170 | `TIMING_VALID` | pass |

Two grades are not `TIMING_VALID`, and neither decides anything here, because
in a functional screen a grade only decides whether a timeout is
infrastructure and nothing timed out:

- `daft.43c7f5bcbb73.s1` is `PRESSURE_DEGRADED`: 153 of its 4,536 worker-page
  requests (3.4 %) overran the server's own work budget, above the 1 % a valid
  grade allows and below the 10 % that would be a capacity failure; no
  replay-CPU sample reached the ceiling. The server was under some pressure
  while serving it, so its wall time could not be read as a timing even if a
  screen compared walls, which it never does.
- `datachain.74de785c6be6.s1` is `INSUFFICIENT_EVIDENCE`: the run was too short
  for the gate's five ten-second resource samples (it has four). The server's
  pressure could not be assessed; nothing failed.

Recorded per attempt in the extracts (observations with attempt ids, not
comparisons):

| attempt | worker page | structure probe | pivot probe | peak RSS (KiB) | box |
| --- | ---: | ---: | ---: | ---: | --- |
| `obstore.98f710ec3615.s1` | 4,082 | 0 | 0 | 53,516 | n4-highcpu-4, 2 GiB |
| `daft.b27d791aa664.s1` | 4,536 | 673 | 0 | 865,084 | n4-highcpu-8, 8 GiB |
| `daft.43c7f5bcbb73.s1` | 4,536 | 673 | 0 | 877,960 | n4-highcpu-8, 8 GiB |
| `datachain.74de785c6be6.s1` | 5,270 | 1 | 2 | 155,860 | n4-highcpu-8, 8 GiB |
| `datachain.c1e2e04545e5.s1` | 5,349 | 1 | 2 | 289,164 | n4-highcpu-8, 8 GiB |
| `datachain.8a6158b9732b.s1` | 4,082 | 0 | 0 | 96,864 | n4-highcpu-4, 2 GiB |
| `datachain.88763da0ac6b.s1` | 4,082 | 0 | 0 | 236,356 | n4-highcpu-4, 2 GiB |

Daft's counts equal the 673 delimiter requests and 4,536 plain pages its plan
header gave as the source model's expectation.

## Rule 2: Daft toward NARA

Daft's `glob-jsonl` is the one mode these plans declare accumulating. With
`campaign.py rules project-memory` on each attempt and NARA's 13,540,310 rows:

| attempt | max_rss_kb | projected KiB | of the 8 GiB ceiling | band |
| --- | ---: | ---: | ---: | --- |
| `daft.b27d791aa664.s1` (c8) | 865,084 | 2,870,134 | 34.2 % | advance |
| `daft.43c7f5bcbb73.s1` (c32) | 877,960 | 2,912,854 | 34.7 % | advance |

The projection scales by the row total. The flat rung recorded that this does
not bound a walk whose accumulation follows its largest directory
([`../real-changesets-go-screen-20261216/RUNG.md`](../real-changesets-go-screen-20261216/RUNG.md));
Daft also buffers each directory's listing before passing it on (its plan
header, claim `delimiter-walk-per-directory`), which the flat addendum plan
discloses.

## Rule 3: obstore's serial chain

obstore's `stream-jsonl` is the one serial mode these plans declare (claim
`list-is-one-serial-chain`). `campaign.py rules project-serial` on
`obstore.98f710ec3615.s1` passes every check (latency injected; `TIMING_VALID`;
4,082 worker pages, which is ceil(4,081,170 / 1,000); no other shape; every
answer 2xx; the staged count) and gives a per-page overhead of 8.785 ms. Its
projections, report prose only and never a row, assuming full pages and one
unbroken chain as the entry documents from source and attributing start-up
and exit to pages: NARA, 13,541 pages at 86 ms, 1,283.5 s; flat, 13,869 pages
at 122 ms, 1,813.9 s. Under rule 3 the chain runs only on the first rung, so
obstore does not go to NARA or flat.

## DataChain with range_listing off

The two `range_listing` off cells are the first-rung diagnostic of that knob
that the DataChain plan's header declares: they are not projected and not
carried to later rungs. Each issued exactly 4,082 worker-page requests and no
other shape, consistent with the single chain its claim
`range-listing-off-single-chain` describes.

## Eligible for the NARA rung

| configuration | category | FourCast attempt |
| --- | --- | --- |
| Daft glob-jsonl, c8 | automatic prefix discovery | `daft.b27d791aa664.s1` |
| Daft glob-jsonl, c32 | automatic prefix discovery | `daft.43c7f5bcbb73.s1` |
| DataChain list-storage-tsv, range_listing on | automatic range splitting | `datachain.74de785c6be6.s1` |
| DataChain read-storage-snapshot, range_listing on | automatic range splitting | `datachain.c1e2e04545e5.s1` |

They enter NARA, and then the flat rung on their NARA results, through the
addendum plans `nara-replay/go-screen-addendum-daft/`,
`nara-replay/go-screen-addendum-datachain/`,
`real-changesets-replay/go-screen-addendum-daft/` and
`real-changesets-replay/go-screen-addendum-datachain/`. No selection is made
here.
