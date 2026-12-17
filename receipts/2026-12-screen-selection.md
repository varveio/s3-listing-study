# The 2026-12 functional screen: closing record and selection

The three selection rungs of the 2026-12 functional screen (FourCast, NARA and
flat, on the Go replay server) have run for every configuration admitted to
them. This page applies the methodology's selection rule to them. It is the
rule's output, step by step, from committed records only.

**Where this record lives.** The campaign runbook says the selection "is
recorded and reviewed like a plan"
([`docs/operating/campaign-runbook.md`](../docs/operating/campaign-runbook.md),
line 580) and that the release report carries
it, "with the draw's inputs and output" (its table of judgements, line 692).
No release report for this campaign exists yet, so the record sits here, beside
the rung records it is built from, for the release report to carry.

Line references are to files as they stand at revision
`1909ecab2b922a2a2df85fdc2819e09ba6a7435f`; this page changes none of them.
The rule is in [`docs/methodology.md`](../docs/methodology.md), Stage 1: the
selection paragraph (lines 633-649), the clarification of "documented default
width" (lines 701-704) and the clarification that a preference narrows only
when it can (lines 745-747).

## What selection does and does not mean

Two configurations go to the next stage, one per category. Selection is not a
ranking: it does not say the selected configuration is faster or better than
any other, and nothing on this page orders tools. Every screen row stays what
the 2026-12-16 screening change makes it, an uncalibrated functional
diagnostic that decides "capability, completion, row count, memory and budget,
and nothing else: it is never used to select or compare by wall time"
(`docs/methodology.md:569-571`). No wall time enters any step below. The next
stage's plan is not written here.

## Context that travels with the selection

None of the following is a finding about any tool's quality; each bounds what
the outcome below can be read to say.

- **The study chose the configurations.** Which modes, widths and depths of
  each tool entered the screen was set by the study in the plan headers; no
  nomination by a tool's maintainers is recorded. A configuration outside that
  grid could not be selected.
- **Two subject vCPUs.** Every configuration in either category ran with two
  subject vCPUs. DataChain's child processes are `min(8, usable CPUs)`, so at
  most two here ([its running page](../tools/datachain/docs/running.md), claim
  `child-process-maximum`). Daft's request permits are its width times
  `min(8, visible CPUs)`, so 16 at width 8 and 64 at width 32 here
  ([its running page](../tools/daft/docs/running.md), claim
  `max-connections-per-io-thread`).
- **s7cmd's setup.** Every s7cmd row ran with a 15,000 ms connect timeout in
  place of the SDK's 3.1 s, and every s7cmd subject gets a
  `nofile=1048576:1048576` container limit from the Batch renderer, which no
  other subject gets ([its running page](../tools/s7cmd/docs/running.md)).
  Neither setting was explored for the other tools.
- **The five-field preference.** In the prefix-discovery category only s7cmd's
  product carries all five contract fields, so that preference left only s7cmd
  configurations there. A tool family's output fields, not its listing,
  decided that step.

## Configurations that passed all three rungs

From the rung records:
[FourCast](fourcast-go-screen-20261216/README.md) and its addenda
([s7cmd depth](fourcast-go-screen-addendum-s7cmd-depth-20261216/README.md),
[obstore, Daft and DataChain](fourcast-go-screen-addendum-daft-20261216/RUNG.md)),
[NARA](nara-go-screen-20261216/RUNG.md) and its
[addenda](nara-go-screen-addendum-daft-20261216/RUNG.md), and
[flat](real-changesets-go-screen-20261216/RUNG.md) and its
[addenda](real-changesets-go-screen-addendum-daft-20261216/RUNG.md). Each
passed rule 1 on every rung, with no replacement attempt.

| configuration | FourCast | NARA | flat |
| --- | --- | --- | --- |
| s7cmd recursive-tsv-nosort, c16, depth 2 | `s7cmd.8e506aee29f3.s1` | `s7cmd.cc80ceb60bce.s1` | `s7cmd.4f01a872d32f.s1` |
| s7cmd recursive-tsv-nosort, c64, depth 2 | `s7cmd.f47bf138c161.s1` | `s7cmd.13d9eeb44e9a.s1` | `s7cmd.f0e29f24ea95.s1` |
| s7cmd recursive-tsv-nosort, c64, depth 4 | `s7cmd.7737a126156f.s1` (addendum) | `s7cmd.89d899bd1301.s1` | `s7cmd.e8bc3a595ffb.s1` |
| ps3 list, prefix-count 500 | `ps3.10584f53708d.s1` | `ps3.34539fc09381.s1` | `ps3.9f9017fe3119.s1` |
| Daft glob-jsonl, c8 | `daft.b27d791aa664.s1` (addendum) | `daft.0f81b7ab0de8.s1` (addendum) | `daft.f92a0a6ac942.s1` (addendum) |
| Daft glob-jsonl, c32 | `daft.43c7f5bcbb73.s1` (addendum) | `daft.0027edd13866.s1` (addendum) | `daft.6d8ed0a5ba35.s1` (addendum) |
| s3p ls-raw, c16 | `s3p.e932cd6e2002.s1` | `s3p.8f4c619f29ab.s1` | `s3p.378ecfcaee33.s1` |
| s3p ls-raw, c100 | `s3p.eb6e7222bc60.s1` | `s3p.f65153832eb5.s1` | `s3p.43e7d667dda5.s1` |
| swath list-tsv, c16 | `swath.f7bfce5dfec9.s1` | `swath.f73a59bbbafe.s1` | `swath.e930e4ed97f4.s1` |
| swath list-tsv, c64 | `swath.2acf57b2d50a.s1` | `swath.8e11eb1e0c13.s1` | `swath.089535cb4e74.s1` |
| DataChain list-storage-tsv, range_listing on | `datachain.74de785c6be6.s1` (addendum) | `datachain.6ea4a3a203a0.s1` (addendum) | `datachain.d2bece0e8879.s1` (addendum) |
| DataChain read-storage-snapshot, range_listing on | `datachain.c1e2e04545e5.s1` (addendum) | `datachain.bb91f1c3ef51.s1` (addendum) | `datachain.176b440bae8c.s1` (addendum) |

**Disclosure.** Swath's rows ran Swath v0.6.0, whose range engine caps a
bounded range's structure probe at two folder levels (`structureLevels = 2`), a
constant its source attributes to the FourCast bucket: "on fourcastnetgfs the
first two levels gave 93 % of the folder pivots, so the probe stops there"
(`internal/source/keyrange/structure.go:37-41`, applied at `:103-119`, at
v0.6.0). The open frontier follows a separate rule that can probe the scope
root and two further folders (`:78-94`, chosen at `:161-165`). It is an
implementation constant, not a command-line setting, and no cell compensates
for it (`docs/methodology.md:692-701`). Varve, which maintains this study,
builds Swath; the selection below is the rule's output and contains no
discretionary step.

**Disclosure.** Every s7cmd attempt in the screen (all nine: three configurations on
three rungs) ran with `--connect-timeout-milliseconds 15000`, as its recorded argv
shows. That is inherited study setup, fixed in the adapter and outside the plans' width
and depth settings; it replaces the AWS SDK's default of 3.1 s, no committed run record
states why it was chosen, and it is a non-default setting most other tools do not get
([`tools/s7cmd/docs/running.md`](../tools/s7cmd/docs/running.md)). It is not one of
the knobs the documented-default preference considers, and the selection does not turn
on it.

## The rule, sentence by sentence

### Categories

> Two configurations go forward, one per category: automatic prefix discovery
> and automatic range splitting, with each category's eligible modes named in
> the plan. (`docs/methodology.md:633-635`)

Each configuration's category, as its plan header declared it before the run:

| configuration | category | declared in |
| --- | --- | --- |
| rclone recursive-walk, s7cmd recursive-tsv-nosort, ps3 list | prefix discovery | [FourCast plan](../benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml) header, lines 56-59 |
| s7cmd recursive-tsv-nosort, c64, depth 4 | prefix discovery | [s7cmd depth addendum](../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-s7cmd-depth/noaa-nws-fourcastnetgfs-pds.yaml) header, lines 30-32 |
| Daft glob-jsonl | prefix discovery | [Daft FourCast addendum](../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-daft/noaa-nws-fourcastnetgfs-pds.yaml) header, line 36 (restated in its [flat addendum](../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-daft/real-changesets.yaml), line 51) |
| s3p ls-raw, swath list-tsv | range splitting | FourCast plan header, lines 60-61 |
| DataChain, both modes, range_listing on | range splitting | [DataChain FourCast addendum](../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-datachain/noaa-nws-fourcastnetgfs-pds.yaml) header, lines 66-72 (restated in its [flat addendum](../benchmark/plans/campaigns/real-changesets-replay/go-screen-addendum-datachain/real-changesets.yaml), lines 38-39) |
| s5cmd fanout-fixture-with-dirs, s3-fast-list list-hinted-fixture | assisted, neither | FourCast plan header, lines 62-63 |
| the six serial chains (aws-cli, minio-mc, s3kor, rclone recursive-fastlist, s5cmd recursive-with-dirs, s3-fast-list list) | serial, neither | FourCast plan header, line 64 |
| obstore stream-jsonl | serial, neither | [obstore addendum](../benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-obstore/noaa-nws-fourcastnetgfs-pds.yaml) header, line 40 |
| DataChain, both modes, range_listing off | neither: a first-rung diagnostic, "not carried to later rungs", and only the "on" rows are candidates | DataChain FourCast addendum header, lines 57-60 |
| disky | neither: a live-only subject is "in neither selection category" | `docs/methodology.md:764` |

### Eligibility

> A configuration is eligible if it completed at least one rung, passed rule 1
> on every rung it entered (after any permitted replacement), and was not
> stopped by rule 2, rule 3 or the spend ceiling; one that entered no rung is
> not eligible. (`docs/methodology.md:635-638`)

Every configuration in the three-rung table is eligible: each completed all
three rungs and passed rule 1 on each, and none was stopped by rule 2, rule 3
or the spend ceiling. The category configurations that are not eligible:

| configuration | why | record |
| --- | --- | --- |
| rclone recursive-walk, c8 | did not pass rule 1 on NARA (timed out at 1,800 s on a `TIMING_VALID` attempt: the tool's result; the record shows that timeout was below the walk's floor at this width, so the attempt shows no limitation of the tool) | `rclone.4c5873f81674.s1`, [NARA record](nara-go-screen-20261216/RUNG.md) |
| rclone recursive-walk, c64 | did not pass rule 1 on flat (killed at 99.8 % of its memory ceiling) | `rclone.e730bce12faf.s1`, [flat record](real-changesets-go-screen-20261216/RUNG.md) |
| ps3 list, prefix-count 5000 | unresolved on FourCast (first attempt inconclusive, its replacement a pressure-graded timeout), so it did not pass rule 1 and completed no rung | `ps3.0b5e4e28d5ae.s1`, `.s2`, [NARA plan](../benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml) header, lines 27-33 |

Eligible, by category:

- **Prefix discovery (6):** s7cmd c16 depth 2, s7cmd c64 depth 2, s7cmd c64
  depth 4, ps3 prefix-count 500, Daft c8, Daft c32.
- **Range splitting (6):** s3p c16, s3p c100, Swath c16, Swath c64, DataChain
  list-storage-tsv (on), DataChain read-storage-snapshot (on).

### First preference: all five contract fields

> Among the eligible, preference goes first to a product carrying all five
> contract fields (key, size, etag, mtime, storage class), then to the tool's
> documented default width (the plan names it per tool), then to a draw.
> (`docs/methodology.md:638-641`)

> In selection, each preference (five contract fields, then the documented
> default width) narrows the eligible configurations only when at least one of
> them satisfies it; a category's place is empty only when none is eligible.
> (`docs/methodology.md:745-747`)

Each product, as its plan header declares it:

| configuration | five fields | lacks | declared in |
| --- | --- | --- | --- |
| s7cmd (all three) | yes | none | FourCast plan header, lines 65-66 |
| ps3 list | no | etag, storage class (it carries key, size, mtime) | FourCast plan header, lines 66-67 |
| Daft glob-jsonl | no | etag, mtime, storage class (it emits key and size only; claim `two-of-five-fields`) | Daft FourCast addendum header, lines 56-59 |
| s3p ls-raw | yes | none | FourCast plan header, line 65 |
| swath list-tsv | yes | none | FourCast plan header, line 65 |
| DataChain, both modes | no | storage class (claim `storage-class-not-kept`: of the five it can supply key, size, ETag and mtime) | DataChain FourCast addendum header, lines 72-73 |

At least one configuration in each category satisfies the preference, so it
narrows both:

- **Prefix discovery:** s7cmd c16 depth 2, s7cmd c64 depth 2, s7cmd c64 depth
  4 remain. ps3 prefix-count 500, Daft c8 and Daft c32 leave here.
- **Range splitting:** s3p c16, s3p c100, Swath c16, Swath c64 remain. Both
  DataChain configurations leave here.

### Second preference: the documented default width

> In the selection order, "documented default width" means every knob the plan
> states at its documented default, so a configuration that moves any knob, as
> this one moves depth, ranks with the non-default configurations.
> (`docs/methodology.md:701-704`)

Documented defaults, as the plan headers name them: s7cmd
`--max-parallel-listings 64` and depth 2 (FourCast plan header, line 58); s3p
`--list-concurrency 100` (line 60); Swath `--workers 64` (line 61). The s7cmd
depth-4 configuration moves the depth knob, and its own header places it with
the non-default configurations (s7cmd depth addendum header, lines 30-32).
Each remaining category has a configuration at its default, so the preference
narrows both:

- **Prefix discovery:** s7cmd c64 depth 2 remains. s7cmd c16 depth 2 (width
  moved) and s7cmd c64 depth 4 (depth moved) leave here.
- **Range splitting:** s3p c100 and Swath c64 remain. s3p c16 and Swath c16
  (width moved) leave here.

(For the record of defaults among configurations that left earlier: ps3's
prefix-count default is 500 (line 59, and `docs/methodology.md:644-645`),
Daft's is concurrency 8 (Daft FourCast addendum header, line 49), and
DataChain's is range_listing "on" (DataChain FourCast addendum header, line
72).)

### The draw

> The draw takes one canonical case id per remaining configuration, the id of
> its first-rung case (FourCast in the 2026-12 campaign), sorts them, and
> applies `random.Random(20261216).choice`. (`docs/methodology.md:641-643`)

> It is per configuration, not per tool: each of ps3's two prefix-count
> settings is a configuration, and its documented default is 500.
> (`docs/methodology.md:643-645`)

- **Prefix discovery:** one configuration remains, so there is nothing to draw
  among; the runbook's procedure takes it "when one remains"
  (`docs/operating/campaign-runbook.md:567-571`). **Selected: s7cmd
  recursive-tsv-nosort, c64, depth 2**, first-rung case `s7cmd.f47bf138c161`.
- **Range splitting:** two configurations remain. Their first-rung case ids
  are the FourCast receipt's `case_id` fields: `s3p.eb6e7222bc60` (s3p ls-raw,
  `--list-concurrency 100`) and `swath.2acf57b2d50a` (swath list-tsv,
  `--workers 64`), each the case of the attempt id with `.s1` removed. The
  seed is the campaign terms file's `draw_seed: 20261216`
  ([`benchmark/plans/campaigns/screen-2026-12.terms.yaml`](../benchmark/plans/campaigns/screen-2026-12.terms.yaml)).

The command, run from the repository root at revision `1909ecab`, and its
output, verbatim (exit 0):

```console
$ uv run python benchmark/src/benchmark/campaign.py rules draw --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml "s3p.eb6e7222bc60" "swath.2acf57b2d50a"
{
  "inputs": {
    "case_id": [
      "s3p.eb6e7222bc60",
      "swath.2acf57b2d50a"
    ],
    "state": "campaign.db",
    "terms": "benchmark/plans/campaigns/screen-2026-12.terms.yaml"
  },
  "result": {
    "chosen": "s3p.eb6e7222bc60",
    "seed": 20261216,
    "sorted_case_ids": [
      "s3p.eb6e7222bc60",
      "swath.2acf57b2d50a"
    ]
  }
}
```

(`state` is the calculator's default ledger argument; the draw reads no
ledger.) **Selected: s3p ls-raw, c100**, first-rung case `s3p.eb6e7222bc60`.
Swath list-tsv c64 leaves at the draw.

### The remaining sentences

> A category with no eligible configuration leaves its place empty.
> (`docs/methodology.md:645-646`)

Neither place is empty.

> Assisted modes (harness-supplied shards or cut points) fill neither place; no
> place is reserved for Swath. (`docs/methodology.md:646-647`)

The two assisted modes took no part. No step above treats Swath differently
from any other tool.

> A configuration is set aside for budget only by rule 2, rule 3 or the spend
> ceiling, and the report lists each one. (`docs/methodology.md:647-649`)

None of the configurations in either category was set aside for budget. Set
aside, all outside both categories: the six serial chains and obstore's
stream-jsonl by rule 3, which runs them on the first rung only (the
[NARA plan](../benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml)
header, lines 33-41; the [FourCast addenda record](fourcast-go-screen-addendum-daft-20261216/RUNG.md),
"Rule 3"); s3-fast-list list also by rule 2 (125.8 % of its ceiling projected
to NARA, the same header, lines 41-43). No committed record sets a
configuration aside by the spend ceiling.

## The selection

| category | selected | first-rung case | how |
| --- | --- | --- | --- |
| automatic prefix discovery | s7cmd recursive-tsv-nosort, c64, depth 2 | `s7cmd.f47bf138c161` | the only configuration left after the two preferences |
| automatic range splitting | s3p ls-raw, c100 | `s3p.eb6e7222bc60` | the seeded draw between s3p c100 and Swath c64 |

Not selected, and the step at which each left:

| configuration | category | left at |
| --- | --- | --- |
| ps3 list, prefix-count 500 | prefix discovery | five contract fields |
| Daft glob-jsonl, c8 | prefix discovery | five contract fields |
| Daft glob-jsonl, c32 | prefix discovery | five contract fields |
| s7cmd recursive-tsv-nosort, c16, depth 2 | prefix discovery | documented default width |
| s7cmd recursive-tsv-nosort, c64, depth 4 | prefix discovery | documented default width |
| DataChain list-storage-tsv, range_listing on | range splitting | five contract fields |
| DataChain read-storage-snapshot, range_listing on | range splitting | five contract fields |
| s3p ls-raw, c16 | range splitting | documented default width |
| swath list-tsv, c16 | range splitting | documented default width |
| swath list-tsv, c64 | range splitting | the draw |
| rclone recursive-walk, c8 and c64; ps3 list, prefix-count 5000 | prefix discovery | not eligible (rule 1; see Eligibility) |

## Two questions the rule's text settles without a new reading

**DataChain's snapshot mode as a product class of its own.**
`read-storage-snapshot`'s product is DataChain's own SQLite catalog, read back
after the subject exits, and its plan treats the two DataChain modes as
different products that are "never pooled or ranked against each other"
(DataChain FourCast addendum header, lines 30-36). The selection paragraph and
its clarifications say nothing about product class. Both DataChain
configurations leave at the five-field step, because DataChain keeps no
storage class in either mode and the range category holds configurations that
carry all five fields. The question of how a different product class would be
treated therefore does not arise in this selection.

**A memory projection toward the next stage's fixture.** The eligibility
sentence requires that a configuration "was not stopped by rule 2"; rule 2
projects "the next rung's memory" for each mode a plan declares accumulating
(`docs/methodology.md:596-601`), and the three selection rungs are FourCast,
NARA and flat ([`benchmark/plans/README.md`](../benchmark/plans/README.md),
lines 21-27; NBM runs after selection is frozen and "does not enter
eligibility", `docs/methodology.md:706-708`). Nothing in the merged text makes
a projection toward a fixture beyond the flat rung a precondition of
selection, so none was made: it is evaluated when the next stage's plan is
written. The result would not differ if it were a precondition. Rule 2 applies
only to modes a plan declares accumulating, and no rules file of any rung
declares s7cmd, s3p or Swath accumulating; the only eligible mode declared
accumulating is Daft's glob-jsonl, which would either fail such a gate or pass
it and then leave at the five-field step. Neither outcome changes the selection.
