# Flat rung: what the rules decided

This applies the methodology's 2026-12-16 advancement rules
([`docs/methodology.md`](../../docs/methodology.md), Stage 1, with its
clarifications) to the flat rung, the real-changesets fixture. Every statement
rests on a committed record:

- this directory's [`receipt.json`](receipt.json) and [`grading.json`](grading.json) (group `flat-screen`);
- the earlier rungs' records: [`../nara-go-screen-20261216/RUNG.md`](../nara-go-screen-20261216/RUNG.md) and the receipts it cites;
- the [flat plan](../../benchmark/plans/campaigns/real-changesets-replay/go-screen/real-changesets.yaml), its [rules file](../../benchmark/plans/campaigns/real-changesets-replay/go-screen/real-changesets.rules.yaml) and its [fixture audit](../../benchmark/plans/campaigns/real-changesets-replay/go-screen/README.md).

The nine cells are the nine the NARA record admitted; rclone's walk at width 8
did not enter.

## Rule 1

The staged count is 13,868,442, the audited rows of the staged part; no key
holds a `/`, so no mode has an exclusion. Every attempt below is
`RESULT_BOUND` with replay evidence `COMPLETE`, none answered a 5xx, and none
was a Spot preemption, an instrument refusal, a pressure-graded timeout or
unbound evidence, so no cell is owed a replacement.

| configuration | attempt | subject / worker exit | rows | grade | rule 1 |
| --- | --- | ---: | ---: | --- | --- |
| rclone recursive-walk, c64 | `rclone.e730bce12faf.s1` | −9 / 1 | none | `TIMING_VALID` | does not pass |
| s7cmd recursive-tsv-nosort, c16, depth 2 | `s7cmd.4f01a872d32f.s1` | 0 / 0 | 13,868,442 | `TIMING_VALID` | pass |
| s7cmd recursive-tsv-nosort, c64, depth 2 | `s7cmd.f0e29f24ea95.s1` | 0 / 0 | 13,868,442 | `TIMING_VALID` | pass |
| s7cmd recursive-tsv-nosort, c64, depth 4 | `s7cmd.e8bc3a595ffb.s1` | 0 / 0 | 13,868,442 | `TIMING_VALID` | pass |
| ps3 list, prefix-count 500 | `ps3.9f9017fe3119.s1` | 0 / 0 | 13,868,442 | `TIMING_VALID` | pass |
| s3p ls-raw, c16 | `s3p.378ecfcaee33.s1` | 0 / 0 | 13,868,442 | `TIMING_VALID` | pass |
| s3p ls-raw, c100 | `s3p.43e7d667dda5.s1` | 0 / 0 | 13,868,442 | `TIMING_VALID` | pass |
| swath list-tsv, c16 | `swath.e930e4ed97f4.s1` | 0 / 0 | 13,868,442 | `TIMING_VALID` | pass |
| swath list-tsv, c64 | `swath.089535cb4e74.s1` | 0 / 0 | 13,868,442 | `INSUFFICIENT_EVIDENCE` | pass |

Eight of the nine pass. `rclone.e730bce12faf.s1` was killed (subject exit −9,
worker exit 1) with no row count after 1,428.1 s, at a peak RSS of
8,375,600 KiB, 99.8 % of its 8 GiB (8,388,608 KiB) container ceiling
(`grading.json`). A kill of the subject at that memory level is
none of rule 1's infrastructure outcomes and the evidence is bound, so it is
the tool's result: rclone's walk at width 64 does not continue, and no
replacement is owed.

`swath.089535cb4e74.s1` is graded `INSUFFICIENT_EVIDENCE` because the run was
too short for the gate's five ten-second resource samples: it has three
(`grading.json`). The grade means the server's pressure could not be assessed,
not that anything failed. In a functional screen the grade decides only
whether a timeout is infrastructure and whether a serial attempt may be
projected under rule 3; this attempt did not time out and is not serial, so it
passes rule 1 on its exits, bound evidence and count. Its wall time is not a
timing result: screen rows are never compared by wall time, and an ungraded
row could not supply one in any case.

Recorded per attempt in `grading.json` (observations, not comparisons): every
s7cmd configuration and rclone's walk issued 13,869 delimiter (structure)
requests and no plain page; ps3 issued 50,619 plain pages, and the server counted 50,620
HTTP requests from it, 50,619 answered 2xx and one 4xx whose shape is not
recorded, at a peak RSS of 2,937,384 KiB; each s3p configuration issued
19,940 plain pages (peak RSS 204,196 and 248,292 KiB); Swath issued 13,957 and
14,088 plain pages and one request of each other shape (peak RSS 1,123,840
and 1,264,444 KiB); the s7cmd peaks were 53,656 to 54,040 KiB.

## Disclosure: a Swath constant tuned on the FourCast bucket

Swath's rows ran Swath v0.6.0, whose range engine caps a bounded range's
structure probe at two folder levels (`structureLevels = 2`), a constant its
source attributes to the FourCast bucket: "on fourcastnetgfs the first two
levels gave 93 % of the folder pivots, so the probe stops there"
(`internal/source/keyrange/structure.go:37-41`, applied at `:103-119`, at
v0.6.0). The open frontier follows a separate rule that can probe the scope
root and two further folders (`:78-94`, chosen at `:161-165`). It is an
implementation constant, not a command-line setting, and no cell compensates
for it ([`docs/methodology.md`](../../docs/methodology.md), the 2026-12-16
addenda change; the [NARA plan's header](../../benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml)).

## Disclosure: s7cmd's inherited connect timeout

Every s7cmd attempt on this rung (all three: `s7cmd.4f01a872d32f.s1`,
`s7cmd.f0e29f24ea95.s1`, `s7cmd.e8bc3a595ffb.s1`) ran with
`--connect-timeout-milliseconds 15000`, as its recorded argv shows. That is inherited study setup, fixed in the adapter and
outside the plan's width and depth settings; it replaces the AWS SDK's default
of 3.1 s, no committed run record states why it was chosen, and it is a
non-default setting most other tools do not get
([`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md)).

## Rule 2, and a limit it showed

rclone's walk is the one mode the flat rules file declares accumulating, and
it did not pass here, so no projection toward a further size applies; NBM is a
post-selection diagnostic, not a selection rung.

A recorded limit of the rule, not a change to it: rule 2's projection for this
configuration from NARA admitted it to flat at 2.3 % of its ceiling
(`rclone.be6a4c234f71.s1`: 187,392 KiB × 13,868,442 / 13,540,310 =
191,933 KiB), and on flat it peaked at 99.8 % of the ceiling and was killed. The projection scales by the
fixture's row total, while the walk's accumulation follows its largest
directory (the [FourCast plan's header](../../benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml):
the walk accumulates each directory's listing before passing it on), and the
flat fixture is one directory of 13,868,442 keys (its audit). The 2026-09
release had recorded the same walk killed at an 8 GiB limit on this fixture
(the flat plan's header). The methodology notes the limit beside the rule.

## Configurations that passed all three rungs

| configuration | FourCast | NARA | flat |
| --- | --- | --- | --- |
| s7cmd, c16, depth 2 | `s7cmd.8e506aee29f3.s1` | `s7cmd.cc80ceb60bce.s1` | `s7cmd.4f01a872d32f.s1` |
| s7cmd, c64, depth 2 | `s7cmd.f47bf138c161.s1` | `s7cmd.13d9eeb44e9a.s1` | `s7cmd.f0e29f24ea95.s1` |
| s7cmd, c64, depth 4 | `s7cmd.7737a126156f.s1` (addendum) | `s7cmd.89d899bd1301.s1` | `s7cmd.e8bc3a595ffb.s1` |
| ps3, prefix-count 500 | `ps3.10584f53708d.s1` | `ps3.34539fc09381.s1` | `ps3.9f9017fe3119.s1` |
| s3p ls-raw, c16 | `s3p.e932cd6e2002.s1` | `s3p.8f4c619f29ab.s1` | `s3p.378ecfcaee33.s1` |
| s3p ls-raw, c100 | `s3p.eb6e7222bc60.s1` | `s3p.f65153832eb5.s1` | `s3p.43e7d667dda5.s1` |
| swath list-tsv, c16 | `swath.f7bfce5dfec9.s1` | `swath.f73a59bbbafe.s1` | `swath.e930e4ed97f4.s1` |
| swath list-tsv, c64 | `swath.2acf57b2d50a.s1` | `swath.8e11eb1e0c13.s1` | `swath.089535cb4e74.s1` |

Not among them: rclone's walk at width 8 (did not pass on NARA) and at width
64 (did not pass here), and ps3 at prefix-count 5000 (unresolved on FourCast).

Selection is not made in this record. Tools registered after the first rung
have not yet run their FourCast addendum cells, and
each of their configurations joins the later rungs only on its own pass. The
NBM revisit's condition (s7cmd at c64, depth 2, passing NARA and flat) is met;
under its plan it runs only after selection is frozen.
