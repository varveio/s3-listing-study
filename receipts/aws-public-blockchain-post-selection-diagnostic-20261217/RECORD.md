# Post-selection diagnostic on the blockchain fixture: what was recorded

The two configurations the screen selected
([`../2026-12-screen-selection.md`](../2026-12-screen-selection.md)) ran once
each on the 143,008,674-row `aws-public-blockchain` fixture, under the
methodology's "Post-selection diagnostics — 2026-12-17"
([`docs/methodology.md`](../../docs/methodology.md)). This stage is not a rung
of the screen: it enters no eligibility and changes no selection. Every figure
below is a field of a committed file, named with its path:

- [`grading.json`](grading.json): exits, evidence and replay states, row count,
  request counts by shape and status class, the timing grade and its inputs,
  peak RSS, wall seconds, and the list index's build;
- [`receipt.json`](receipt.json): per attempt, `evidence.replay.host_resources`
  (the server's memory and host pressure) and `evidence.result.product`;
- [`subject_memory.json`](subject_memory.json): the subject container's cgroup
  figures, copied from each `result.json` (see [`README.md`](README.md));
- the [plan](../../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/aws-public-blockchain.yaml),
  whose header stated the expectations below before the run, and its
  [fixture audit](../../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/README.md).

The replay server is the build from Swath `main` at `8506a81af0be` in its
qualified configuration, new-a
([`../nara-instrument-qualification-8506a81af0be/RECORD.md`](../nara-instrument-qualification-8506a81af0be/RECORD.md)).
The latency cross-check covered the worker-page deadline only: each of the
three controls (the audit's "Deadlines") timed 100 serial, unsigned
`ListObjectsV2` pages with no delimiter, so no structure-probe or pivot-probe
request was checked against the live bucket. The first control's p50,
113.0 ms, missed the 94 ms deadline by 20.2 % of the deadline, outside the
tolerance; its page records the miss. The rule that compares the median of
three controls was adopted after that sample (the methodology's
"Post-selection diagnostics — 2026-12-17" counts it as the first of the
three). By that rule the median p50, 96.8 ms, is within the tolerance, so no
miss disclosure applies. Both attempts ran
on `n4-highcpu-8` on Spot in `us-east1-b`, subject 2 vCPU with an 8 GiB
ceiling, server 4 vCPU / 4 GiB; neither was preempted, and no replacement was
dispatched.

## Completion

Both attempts **completed** under the paragraph's conditions: subject and
worker exit 0, a recorded row count with no row-count error, evidence
`RESULT_BOUND`, replay evidence `COMPLETE`, and the staged count, 143,008,674
(the manifest's total; the receipt's `evidence.replay.fixture_rows` records
the same, verified, with a difference of 0).

| | `s7cmd.66ceb4eaabe2.s1` | `s3p.38cc6330df3c.s1` |
| --- | --- | --- |
| configuration | recursive-tsv-nosort, width 64, depth 2 | ls-raw, width 100 |
| subject / worker exit | 0 / 0 | 0 / 0 |
| evidence / replay evidence | `RESULT_BOUND` / `COMPLETE` | `RESULT_BOUND` / `COMPLETE` |
| rows | 143,008,674 | 143,008,674 |
| HTTP status classes | 143,040 2xx, nothing else; 5xx counter 0 | 271,952 2xx, nothing else; 5xx counter 0 |
| peak RSS (KiB) | 57,464 | 349,100 |

The staged count includes the fixture's nine zero-byte keys ending in `/`.
The plan expected two of them, `v1.0/` and `v1.1/`, to come back as objects of
their own prefix's delimiter listing, a mechanism for which its header cites
NARA's depth-4 attempt (`s7cmd.89d899bd1301.s1`) as aggregate evidence. s7cmd
returned the full count, which is consistent with that expectation; a matching
total does not by itself show that each marker was listed.

## Requests against the plan header's expectations

| attempt | shape | expected | recorded | |
| --- | --- | ---: | ---: | --- |
| `s7cmd.66ceb4eaabe2.s1` | `structure_probe` | 10 | 10 | exact |
| | `worker_page` | 143,030 | 143,030 | exact |
| | `pivot_probe` | 0 | 0 | exact |
| `s3p.38cc6330df3c.s1` | `worker_page` | 271,952 | 271,952 | exact |
| | other shapes | 0 | 0 | exact |

The server's total request counter equals the sum of the shapes in both
(143,040 and 271,952).

## Timing grade

Both are `TIMING_VALID`, with no reason recorded. No request of any shape
overran its deadline, and no replay-CPU sample reached 90 %.

| attempt | shape | requests | server mean (ms) | of deadline | overruns |
| --- | --- | ---: | ---: | ---: | ---: |
| `s7cmd.66ceb4eaabe2.s1` | `structure_probe` (55 ms) | 10 | 1.27 | 2.3 % | 0 |
| | `worker_page` (94 ms) | 143,030 | 0.30 | 0.3 % | 0 |
| `s3p.38cc6330df3c.s1` | `worker_page` (94 ms) | 271,952 | 2.03 | 2.2 % | 0 |

Resource samples: 728 for s7cmd and 559 for s3p, none at or above 90 % replay
CPU. The plan header noted that with ten structure probes one overrun would
have been 10 % of that shape; there was none.

## Server memory and the list index

From `receipt.json`, `attempts[].evidence.replay.host_resources.server_memory`
(the server's cgroup, matched as `unverified`, corroborated by its effective
cpuset, `memory.max` and a zero swap limit): peak 1,167,101,952 bytes for the
s7cmd attempt's server and 1,208,131,584 bytes for the s3p attempt's, of a
4 GiB (4,294,967,296-byte) limit; `oom_kills_lifetime` 0 in both, coverage
complete.

The list index, from `grading.json` (`list_index.build`), the same in both
servers except its build time: outcome `index_in_use`; 371 groups indexed, none
failed or skipped; 8,288 entries in 1,173,440 bytes against a budget of
67,108,864 bytes, not exhausted; 139,818 pages; `max_changes_per_page` 8 (the
build's default); built in 7.15 s (s7cmd attempt) and 7.46 s (s3p attempt).

## Observations the plan and the audit did not anticipate

**The subject's cgroup reached its ceiling, with small RSS and no OOM.** From
`subject_memory.json` (`execution_cgroup.after`, read as soon as the subject
was reaped, before the worker compressed anything:
`benchmark/src/benchmark/measure.py`): each subject container's
`memory.peak` reached its 8 GiB (8,589,934,592-byte) limit, 8,590,782,464 bytes
for s7cmd and 8,605,769,728 for s3p, and `memory.events` counted 300,642 and
590,167 `max` events, with `oom` and `oom_kill` 0 and `oom_kill_delta` 0. The
largest sampled anonymous memory was 124,260,352 bytes (730 samples) and
381,341,696 bytes (560 samples), and peak RSS was 57,464 and 349,100 KiB, so
nearly all of each charge was not the process's own memory. Each subject wrote
its listing as text to the container's disk during the run, and pages written
are charged to the writer's cgroup, so page cache is the likely remainder; the
records do not break the charge down further. The listing products, gzipped
locally after the run, were 4,296,877,995 bytes (`native/listing.tsv.gz`) and
4,300,447,714 bytes (`native/listing.txt.gz`)
(`attempts[].evidence.result.product.size_bytes` in `receipt.json`); their
sizes are recorded, and the listings themselves were not retained (both
requests set product retention off). Host
memory pressure stayed low: `some_avg10_max` 0.08 and 0.0
(`host_resources.pressure.memory`, host-wide). Host IO pressure reached
`some_avg10_max` 39.23 and 31.92 (`host_resources.pressure.io`, host-wide, so
not attributable to one process).

**The list index's build time on this fixture**: 7.15 s and 7.46 s, above.

## Wall seconds

The paragraph forbids comparing these rows by wall time, with each other or
with any other row. Each attempt's `wall_seconds` is listed here once, as a
property of that attempt only:

| attempt | `wall_seconds` |
| --- | ---: |
| `s7cmd.66ceb4eaabe2.s1` | 7,294.8 |
| `s3p.38cc6330df3c.s1` | 5,600.8 |

They support no statement about how long either tool takes on this bucket and
no comparison.

## Disclosure

Every s7cmd adapter mode passes `--connect-timeout-milliseconds 15000`,
inherited study setup whose reason no committed record states (the SDK
default is 3.1 s; [`tools/s7cmd/docs/mechanism.md`](../../tools/s7cmd/docs/mechanism.md)).
