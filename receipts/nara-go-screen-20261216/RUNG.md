# NARA rung: what the rules decided

This applies the methodology's 2026-12-16 advancement rules
([`docs/methodology.md`](../../docs/methodology.md), Stage 1) to the NARA rung
and to the FourCast addendum cell that gated one of its configurations. Every
statement rests on a committed record:

- this directory's [`receipt.json`](receipt.json) and [`grading.json`](grading.json) (group `nara-screen`);
- [`../fourcast-go-screen-addendum-s7cmd-depth-20261216/`](../fourcast-go-screen-addendum-s7cmd-depth-20261216/README.md) (group `fc-addendum`);
- [`../fourcast-go-screen-20261216/`](../fourcast-go-screen-20261216/README.md) (group `fc-screen`, the first rung);
- the plans: [NARA](../../benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml) and [flat](../../benchmark/plans/campaigns/real-changesets-replay/go-screen/real-changesets.yaml).

## Rule 1

The NARA staged count is 13,540,310, or 13,540,306 for rclone, whose plan
declares the four zero-byte directory markers excluded. Every attempt below is
`RESULT_BOUND` with replay evidence `COMPLETE` and worker exit 0. None was a
Spot preemption, an instrument refusal, a pressure-graded timeout or unbound
evidence, so no cell qualified for a replacement. The timing grade is recorded
for the record; it decides nothing here except whether a timeout is
infrastructure.

| configuration | attempt | subject exit | rows | grade | rule 1 |
| --- | --- | ---: | ---: | --- | --- |
| s7cmd recursive-tsv-nosort, c64, depth 4, FourCast addendum | `s7cmd.7737a126156f.s1` | 0 | 4,081,170 | `INSUFFICIENT_EVIDENCE` | pass |
| rclone recursive-walk, c8 | `rclone.4c5873f81674.s1` | 124 | none | `TIMING_VALID` | does not pass |
| rclone recursive-walk, c64 | `rclone.be6a4c234f71.s1` | 0 | 13,540,306 | `TIMING_VALID` | pass |
| s7cmd recursive-tsv-nosort, c16, depth 2 | `s7cmd.cc80ceb60bce.s1` | 0 | 13,540,310 | `TIMING_VALID` | pass |
| s7cmd recursive-tsv-nosort, c64, depth 2 | `s7cmd.13d9eeb44e9a.s1` | 0 | 13,540,310 | `CAPACITY_FAILED` | pass |
| s7cmd recursive-tsv-nosort, c64, depth 4 | `s7cmd.89d899bd1301.s1` | 0 | 13,540,310 | `PRESSURE_DEGRADED` | pass |
| ps3 list, prefix-count 500 | `ps3.34539fc09381.s1` | 0 | 13,540,310 | `TIMING_VALID` | pass |
| s3p ls-raw, c16 | `s3p.8f4c619f29ab.s1` | 0 | 13,540,310 | `TIMING_VALID` | pass |
| s3p ls-raw, c100 | `s3p.f65153832eb5.s1` | 0 | 13,540,310 | `TIMING_VALID` | pass |
| swath list-tsv, c16 | `swath.f73a59bbbafe.s1` | 0 | 13,540,310 | `TIMING_VALID` | pass |
| swath list-tsv, c64 | `swath.8e11eb1e0c13.s1` | 0 | 13,540,310 | `INSUFFICIENT_EVIDENCE` | pass |

Ten of the eleven pass. `rclone.4c5873f81674.s1` reached the 1,800 s timeout
(subject exit 124, `timed_out` in the receipt) with no row count. Its grade is
`TIMING_VALID`, so the timeout is not one of the three infrastructure outcomes:
under rule 1 it is the tool's result, and rclone's walk at width 8 is not
carried further.

**The timeout was below the walk's floor on this fixture.** The same walk at
width 64, `rclone.be6a4c234f71.s1`, completed with 482,313 requests, every one
a `delimiter=/` request, which the plan's latency model holds to its
structure-probe deadline of 50 ms (on FourCast both widths issued the same
7,684). At width 8, with at most eight requests in flight and no client cost
at all, those requests take at least 482,313 × 50 ms / 8 = 3,014.5 s; the
plan's timeout was 1,800 s, in which the same arithmetic allows at most
288,000 requests. The server answered 279,263. The cell's rule-1 class stands
as registered, but this attempt does not show a limitation of the tool: no
client could have finished this walk at this width inside this timeout. The
flat plan made the same arithmetic for its single-chain cells and raised its
timeout to 5,400 s because "the screen's 1,800 s would decide those cells"
([its header](../../benchmark/plans/campaigns/real-changesets-replay/go-screen/real-changesets.yaml));
the NARA plan made no such check.

The depth-4 configuration entered NARA on the condition that its FourCast
addendum attempt pass rule 1, which `s7cmd.7737a126156f.s1` did.

## Disclosure: a Swath constant tuned on the FourCast bucket

The Swath rows here ran Swath v0.6.0, whose range engine caps a bounded
range's structure probe at two folder levels (`structureLevels = 2`), a
constant its source attributes to the FourCast bucket: "on fourcastnetgfs the
first two levels gave 93 % of the folder pivots, so the probe stops there"
(`internal/source/keyrange/structure.go:37-41`, applied at `:103-119`, at
v0.6.0). The open frontier follows a separate rule that can probe the scope
root and two further folders (`:78-94`, chosen at `:161-165`). It is an
implementation constant, not a command-line setting, and no cell compensates
for it ([`docs/methodology.md`](../../docs/methodology.md), the 2026-12-16 addenda change;
the [NARA plan's header](../../benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml)).

## Disclosure: s7cmd's inherited connect timeout

Every s7cmd attempt on this rung (all three: `s7cmd.cc80ceb60bce.s1`,
`s7cmd.13d9eeb44e9a.s1`, `s7cmd.89d899bd1301.s1`) ran with
`--connect-timeout-milliseconds 15000`, as its recorded argv shows. That is inherited study setup, fixed in the adapter and
outside the plan's width and depth settings; it replaces the AWS SDK's default
of 3.1 s, no committed run record states why it was chosen, and it is a
non-default setting most other tools do not get
([`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md)).

## Rule 2, NARA to flat

rclone's walk is the one mode the flat plan declares accumulating. For the
configuration that passed, `rclone.be6a4c234f71.s1` records `max_rss_kb`
187,392: 187,392 × 13,868,442 / 13,540,310 = 191,933 KiB, 2.3 % of its
8 GiB (8,388,608 KiB) ceiling. That is below 80 %, so it advances.

## Flat cells admitted

The flat plan admits a cell when its configuration passed rule 1 on every rung
it entered and, for rclone's walk, rule 2 projects flat below the ceiling. The
first-rung passes are in the first rung's receipt and extract.

| flat cell | FourCast attempt | NARA attempt | admitted |
| --- | --- | --- | --- |
| rclone recursive-walk, c8 | `rclone.83e61925433d.s1` | `rclone.4c5873f81674.s1` | no: did not pass rule 1 on NARA |
| rclone recursive-walk, c64 | `rclone.8c9f50840322.s1` | `rclone.be6a4c234f71.s1` | yes (rule 2: 2.3 %) |
| s7cmd, c16, depth 2 | `s7cmd.8e506aee29f3.s1` | `s7cmd.cc80ceb60bce.s1` | yes |
| s7cmd, c64, depth 2 | `s7cmd.f47bf138c161.s1` | `s7cmd.13d9eeb44e9a.s1` | yes |
| s7cmd, c64, depth 4 | `s7cmd.7737a126156f.s1` (addendum) | `s7cmd.89d899bd1301.s1` | yes |
| ps3 list, prefix-count 500 | `ps3.10584f53708d.s1` | `ps3.34539fc09381.s1` | yes |
| s3p ls-raw, c16 | `s3p.e932cd6e2002.s1` | `s3p.8f4c619f29ab.s1` | yes |
| s3p ls-raw, c100 | `s3p.eb6e7222bc60.s1` | `s3p.f65153832eb5.s1` | yes |
| swath list-tsv, c16 | `swath.f7bfce5dfec9.s1` | `swath.f73a59bbbafe.s1` | yes |
| swath list-tsv, c64 | `swath.2acf57b2d50a.s1` | `swath.8e11eb1e0c13.s1` | yes |

Nine of the ten flat cells are admitted. The flat rung's other precondition, an
independent serial latency control for its deadlines, is the record in
[`serial-control-20261216-counted/`](../../benchmark/plans/campaigns/real-changesets-replay/go-screen/serial-control-20261216-counted/observation.md).
