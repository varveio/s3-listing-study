# Methodology

This is the study's measurement plan — what counts as a run, how comparisons
are controlled, and what gets published. It was committed *before* comparative
results existed, on purpose — see
[We wrote the plan down first](#we-wrote-the-plan-down-first).

**Document status — 2026-12-17.** This file is two things at once, and the
line between them matters when reading it:

- **Preregistration.** [Where we started](#where-we-started), [We wrote the
  plan down first](#we-wrote-the-plan-down-first), [The five decisions that
  shape everything](#the-five-decisions-that-shape-everything),
  [Run records (receipts)](#run-records-receipts) and [What this setup cannot
  tell us](#what-this-setup-cannot-tell-us) were committed *before* comparative
  results existed and are unchanged by them. They say what the study intended
  to measure and on what terms.
- **What has since run.** [Replay screening, then real-S3
  validation](#replay-screening-then-real-s3-validation) and
  [Execution order](#execution-order) describe a funnel that has now executed,
  and the dated material-change notes below record every rule change in the
  order it happened.

Comparative runs have executed and are published as two **diagnostic**
releases. The current one, `2026-12-functional-screen`, is the functional
screen of the 2026-12 changes below: thirteen tools on the Go replay server
under the rules committed before its data (one reading of the selection
order, adopted after the FourCast attempts, is recorded below in "Limits of
the screen's rules, recorded — 2026-12-17"), a selection, ten controls and a four-cell
live-S3 stage
([`../results/2026-12-functional-screen/REPORT.md`](../results/2026-12-functional-screen/REPORT.md)).
The earlier `2026-09-scale-diagnostics` is not superseded: it remains the
record of the Java-era scale diagnostics
([`../results/2026-09-scale-diagnostics/REPORT.md`](../results/2026-09-scale-diagnostics/REPORT.md)),
where the replay instrument overran its declared budget on one request
shape, which this document's own gate treats as disqualifying for a
measurement. No attempt in either release carries `purpose = measurement`
(each `manifest.json`'s `counts.by_purpose`), and each release's
`claim_ceiling` bounds what may be read from it. The plan in this file is
therefore *not* yet fully executed as written — the calibrated comparison it
describes remains future work.

Smoke receipts carry per-run wall-clock and RSS, but never as a comparison. All
eleven subjects ran at smoke on amd64 through the attempt engine: seven
anonymously and `s3p`, `s3kor`, `s4cmd`, and `ps3` with a scoped credential.
Those attempts establish that the retired groundwork path worked, not
correctness: none is bound to the current comparative verifier. The replay path
records in-container row counts, logs, and bound result markers. See
`../tools/README.md` for per-tool status and each tool's standing, and
`smoke-bucket.md` for the historical reference snapshot.

**Qualification status — 2026-08-26.** A committed bounded three-tool replay
canary now exercises submit, poll/status, summary reporting, worker-side row
counting, raw-product retention, and receipt export for those exact capsule
shapes. It is an uncalibrated 2,048-row integration canary, not a comparative
benchmark, content-verification result, replay-capacity qualification,
staged-fixture run, or qualification of the other eight capsules.

**Material evidence-retention change — 2026-08-28.** Native listing products
are no longer uploaded by default. The worker still counts them locally after
timing, retains stderr and any genuine stdout/setup logs, records replay and
resource evidence, and uploads `result.json` last. `campaign submit
--retain-products` opts native products back in for a group that needs content
investigation or explicit verification. Secret-pattern scanning was removed
entirely; credential delivery remains scoped to the subject environment and is
never written into result metadata. Since 2026-09-02 the subject's own run
report inside the output tree (the Java Swath's `_swath_summary.json`) is kept
on every attempt even when the product is dropped, so a live-S3 row can carry
its listing phase.

**Roster change — 2026-12-16.** Swath was rewritten upstream in Go and its Java
implementation retired. Every Swath row in `2026-09-scale-diagnostics` ran a
Java build; that capsule moved byte-identical to `tools/swath-java/` as their
record and left the roster, and the release is frozen at its tag
(`release/2026-09-scale-diagnostics`), where its plans are reproduced. Rows
are told apart by the tool slice each carries, not by version or date. The Go
capsule takes `tools/swath/` as a new subject: Swath v0.6.0, registered the same
day, which returns the roster to eleven tools and has no rows in that release. Wherever this file says "Swath" about a past run, it means the Java
implementation.

**Protocol note.** The comparative measurement plan predates comparative
results. The groundwork procedure was improved after the aws-cli and
s3-fast-list pilots, before the wider groundwork wave; the current brief is
therefore the final procedure, not the original pre-pilot text. No comparative
benchmark had begun, so those operational fixes were not fitted to benchmark
results. Future material measurement-rule changes are dated in this document.

**Material methodology change — 2026-08-10.** The production campaign shape is
now one scheduled run per case (`reps: 1`), each on a fresh GCP Batch VM of the
same declared machine type and resources as its comparison peers. There are no
cold/warm arms. VM and container startup, worker native-row counting,
compression, upload, and manager post-processing are outside `elapsed_ns`;
`elapsed_ns` covers the subject child from launch through reap, including its
own output work. Benchmark buckets must be large enough that fixed process-launch
overhead is insignificant. This replaces the earlier one-box, cold/warm, and
repeat-to-estimate-variance rules below; the output-mode and concurrency-sweep
decisions are unchanged.

Routine attempts do not normalize or convert listing output. After the timed
subject exits successfully, the selected adapter's `count_rows` path applies
the same mode-specific row selection as its verifier normalizer but computes
only a count. The worker counts the native product locally, retains stderr and genuine
stdout logs, and uploads native products only when the group was submitted
with `--retain-products` (the 2026-08-28 retention change above). Five-field normalization is benchmark-verifier work
invoked only for explicit correctness verification.

Routine campaign reporting is summary-only. The campaign model owns a
`run-<n>` ordinal for each scheduled run (`run-1` under the current policy),
while every worker-container execution mints its own attempt UUID below that
prefix. The benchmark controller discovers only immediate UUID children with a
delimiter listing and reads their exact `result.json` summaries, which the
worker uploads last as completion markers. Raw listings remain in the same GCS
attempt trees. Replay reporting never fetches them; explicit real-S3 correctness
work or manual investigation may. Multiple current-submission UUID
children under one run are duplicate executions; reporting surfaces all and
selects none as canonical. Historical retry leaves remain visible without
competing with current-submission evidence.

**Material reporting-safety change — 2026-08-11.** Controller completion is
separate from provider settlement. A report is final and publishable only after
every deterministic Batch effect is terminal, or a definitive create rejection
proves `NOT_CREATED`; controller failure alone cannot authorize absent evidence.
Finality and operational success are reported separately, so an explicitly
accepted failure can produce a final report without being called successful.

**Material experiment-order change — 2026-08-20.** Comparative work now starts
with controlled screening and configuration search against the Swath replay
server. The broad real-S3-first launch was not an isolating experiment: several
high-fan-out subjects can converge on the same live key ranges and impose shared
throttling on one another, while ambient S3 load remains outside the study's
control. Replay therefore narrows the candidate set first; a small finalist set
then runs against real S3, one subject at a time, to validate the selected
configurations and the conclusions that will be stated about S3. Replay-only
numbers remain synthetic and cannot by themselves support a claim about
real-S3 performance. This supersedes the former real-S3 Phase 1 / replay Phase
2 order; the detailed funnel and disagreement rule are recorded below.

## Evidence language

Current documents use one evidence-strength vocabulary:

| State | Meaning |
| --- | --- |
| `unverified` | Testable, but the available evidence does not settle the proposition. |
| `supported` | Public source, documentation, or a clearly bounded observation supports the proposition; this is not a claim that the behavior was reproduced by the study. |
| `confirmed` | The exact run or build was reproduced and is backed by a committed receipt. |
| `unverifiable` | The proposition cannot be settled from the surviving public evidence or available resources; the reason is recorded. |

Editorial disposition is separate: a statement can be retained, corrected, or
contradicted without changing what kind of evidence supports the current
wording. Frozen research and repository law still use the legacy uppercase
forms: `VERIFIED: no` maps to `unverified`, `CONFIRMED` to receipt-backed
`confirmed`, and `UNVERIFIABLE` to `unverifiable`; a runtime `CORRECTED`
promotion likewise requires a receipt, while current ledgers record correction
separately from evidence strength. A reputable source, including AWS
documentation, can make a reference or mechanism claim `supported`; it cannot
make a run-dependent claim `confirmed`.

## Where we started

The study, as scoped by the project owner:

> Stop trusting our own notes. Take each tool, install it for real,
> read its docs, and read its source where the docs don't settle a claim. Then
> run each one over a set of sample buckets, in the modes it actually offers — if
> it has parallelism, try that; if it can be fed hints from a first listing, try
> that too. See how the others behave under limited memory and whether they crash
> on certain buckets. The goal is an honest comparison of Swath to the others,
> with benchmarks to follow.

Everything below is the implementation of that, plus the decisions it forces.

## We wrote the plan down first

We build one of the tools included here, so we know it better than the others.
Many small choices — which bucket, flag, metric, or run to use — can tilt a
comparison even when everyone involved is trying to be careful.

We therefore wrote down the rules in git before comparative numbers existed.
That makes it harder to reshape the plan around a result after seeing it, and
lets anyone follow later changes. The formal name for this is
"pre-registration," but the useful part here is the visible history.

What that means in practice:

- **Swath results are published on the same terms whether or not they favor it.**
  `s3-fast-list` has a published 3.1M objects/sec at c=1000. Swath's own design target is only "within
  ~10% of `s3-fast-list` at equal concurrency" — so we already expect its raw
  hinted throughput to be lower or roughly the same. We will report what we see.
- **We put comparable effort into finding a supported setup for every tool.**
  Where a tool has a concurrency knob, a fast-path flag, or a hints mode, it gets used.
  Where we're unsure of a tool's best configuration, we ask its maintainers rather
  than guessing badly in our own favour.
- **Swath's existing internal benchmark history is not used here.** It was
  produced by us, on our corpus, with our tuning. It must be run again on this
  harness before it is cited.
- **We share reproducible problems upstream.** If a tool crashes in our setup,
  we bring the run to its maintainers rather than only writing about it here.

## The five decisions that shape everything

These need settling before the first comparative run. Some are owner calls.

### 1. What counts as "a run" — the definition-of-done problem

**This choice sets what every timing number means.**

These tools do not do the same work:

- `s5cmd ls` writes formatted lines to stdout.
- `rclone lsjson` serializes JSON.
- Swath writes Parquet with a schema.
- **S3P is fundamentally a copier** whose listing is an internal phase — it may
  not even expose listing as a first-class operation.

Comparing these naively flatters whoever writes the least output. "Enumerate 100M
keys and print nothing" and "enumerate 100M keys and write typed Parquet" are
different jobs, and the second is the one people actually need.

**Proposed rule — two metrics, always reported together:**

| Metric | Definition | What it isolates |
| --- | --- | --- |
| **Enumeration time** | Every key retrieved from S3, output to `/dev/null` or the tool's cheapest sink | The listing algorithm, stripped of serialization |
| **Useful-output time** | Every key durably written in the tool's native richest format | What an operator actually experiences |

Neither alone tells the whole story. Enumeration time favors tools with simpler
output formats; useful-output time includes work that is arguably separate from
listing speed. Reporting both, side by side, every time, keeps that tradeoff
visible — and where a tool can't produce a useful output at all (no Parquet, no
durable sink), that is recorded as a capability gap rather than folded into a
time.

**Open question for the owner:** does S3P get benchmarked at all if listing isn't
separable from copying? Options: (a) exclude it from timing and evaluate it only
mechanically (algorithm, API-call count, crash behaviour), (b) time its listing
phase via instrumentation and label the number as not-like-for-like, (c) time the
full copy and report it as a different measurement entirely. **Recommendation:
(a) plus API-call counting** — S3P's interesting question is the ~50% overlap
waste, which can be measured exactly as a call count without treating the
wall-clock measurements as like-for-like.

### 1a. API-call counting — what we collect when

Settled: **if a tool exposes its own call count, collect it.** Some do — `s3ls-rs`
is claimed to keep an atomic counter and log it at end of run specifically for
cost analysis. Where a tool doesn't expose one, we do **not** block groundwork
smoke on it. The replay-screening stage supplies the external counter, after the
endpoint has passed the protocol, correctness, identity, and capacity gates
below.

### 2. The bucket sample

Supplied by the owner; not yet received. Requirements:

- **Shapes must differ deliberately**, because keyspace shape is the independent
  variable the whole field turns on: flat (no delimiter structure), deep tree,
  dense-tailed, sparse/clustered, and ideally one with non-ASCII keys (which is
  the only way to test S3P's claimed ASCII-alphabet throw).
- **Classify each bucket against the flat / deep / dense-tailed / sparse taxonomy
  above**, and publish the classification with the results, so findings generalize
  past the specific sample rather than being anecdotes about five buckets. The
  taxonomy is defined here and in the open; no external or private corpus is
  required to apply it.
- **Record shape independently** — key count, depth distribution, prefix fan-out,
  byte-range density — *before* any tool runs, so results can be explained rather
  than just ranked.

Questions outstanding: are the buckets **public** (LIST is free; runs bounded only
by time and disk) or **owner-controlled** (LIST costs money; needs a budget)? What
**region** are they in relative to the runner box? Cross-region latency can
dominate and swamp genuine algorithmic differences — if the sample is remote, that
must be stated as a limitation or controlled by running in-region. Replay
deadlines are derived per fixture from the capture's own round trip, so a
cross-region bucket's fixture carries its cross-region floor (real-changesets
in `us-west-2`: 122 ms against 85–94 ms for the east fixtures).

### 3. Keeping comparisons useful

- **Same declared resources, all tools.** Every published comparison uses fresh
  Batch VMs of the same declared machine type, vCPU count, and memory shape.
  Third-party published numbers (s3-fast-list's 3.1M/s, S3P's 35K/s, PS3's 94K/s)
  are **context, never comparison** — different hardware, different buckets,
  different years, mostly self-reported.
- **Same fixture during replay; same bucket and a tight window during S3
  validation.** Replay candidates use the same immutable fixture and latency
  treatment. Finalists run against the same live bucket close together, but one
  subject at a time so the study does not manufacture shared throttling.
- **One fresh VM and one scheduled run per case.** `reps` is 1 and there are no
  cold/warm arms. VM/container boot is outside the timer; network setup performed
  by the subject remains part of the subject's own elapsed time.
- **Concurrency swept during screening, then validated.** A single concurrency
  number is a choice that can change the result. Sweep each tool across its
  declared replay range, select configurations under the advancement rule
  below, and take the selected configuration — plus a nearby contender when
  needed to validate the selection — to real S3.
- **Large buckets amortize fixed launch cost.** `elapsed_ns` necessarily includes
  launching the subject process. The benchmark uses buckets large enough that
  this fixed cost is insignificant beside the listing.
- **Pinned versions.** Every tool's exact version and build recorded in the
  receipt.

### 3a. Everything runs in a container

**Settled: no tool is run directly on the host.** Each gets a pinned image, and
every receipt records the image digest.

**Material methodology change — 2026-08-10, superseded 2026-08-16.** The first
container plan used one shared base, separately published tool payloads, and one
execution image per tool. No comparative run used that design.

**Material methodology change — 2026-08-16.** The production benchmark now
builds one self-contained toolbox directly from all eleven checked-in capsule
recipes. Compiler and package-manager work remains isolated in build stages;
the final runtime contains every subject but each Batch task selects and runs
exactly one. There are no separately published parent images or legacy image
jobs. We still prefer checksum-pinned official distributions; `s3-fast-list`
remains the native source-build exception.

This replaces the earlier preference for upstream tool containers. It holds the
base filesystem, CA input, and shared libraries constant where tools consume
them while keeping upstream provenance at the tool-artifact boundary. It does
not make bundled or static runtimes identical: Node, Python, JRE, resolver, TLS,
and allocator behavior carried by a tool payload remain part of that subject.

The final toolbox OCI digest is the execution identity. Image sets and results
also record the executed toolbox-recipe digest, each tool artifact/build/recipe
and consolidated build-input identity, adapter bundle, and harness revision.
Historical receipts continue to describe
the older images they name. The exact build and registration contract lives in
[`tool-structure.md`](operating/tool-structure.md) § Executable integration and
builds; availability remains a separate question in
[`artifact-availability.md`](operating/artifact-availability.md).

Rebuild scope follows the changed component:

| Change | Required image work |
| --- | --- |
| benchmark plan | none |
| worker, runtime, or one adapter | rebuild the toolbox |
| one tool version or recipe | rebuild the toolbox |

BuildKit caches the isolated build stages where available. Container resource
limits remain the mechanism used for limits testing.

Two details to handle up front:

- **Use one fresh Batch VM and least-privilege task identity per scheduled run.**
  The worker uses that identity only to upload its own result prefix. Current
  commands and controller state are owned by [`../benchmark/`](../benchmark/).
- **The JVM sees cgroup limits and reacts.** Under `--memory`, a modern JVM sizes
  its heap from the container limit. Swath, through its Java implementation
  (retired 2026-12-16), was the only JVM entrant, so
  memory-capped runs are not a neutral environment for it — its behaviour under a
  cap is *different in kind*, not just degree, from a Go binary hitting the OOM
  killer. Record heap settings explicitly and don't let Swath silently benefit (or
  suffer) from adaptive sizing nobody else has.

### 4. Behavior under limits and interruption

The owner explicitly wants this, and it may be more useful than the benchmarks.
Throughput changes with every release, while incomplete output under memory
pressure is important behavior for users to understand.

- **Constrained memory** via `docker --memory` (cgroup v2). Multiple tools are
  claimed to OOM: rclone at 100M, S3P at ~100M, s3-fast-list by design
  (accumulate-then-dump). Cap memory, scale the bucket, find the actual cliff for
  each. Report the cliff as a *range* between the largest bucket that survived and
  the smallest that died — a single number implies precision we won't have.
- **Docker gives us a direct OOM signal.** `docker inspect` exposes `.State.OOMKilled` as a
  boolean straight from the kernel. That turns the rclone exit-0-on-OOM claim from
  something we'd otherwise have to *infer* — from dmesg, from a truncated output,
  from a guess — into a two-field observation: `OOMKilled=true` alongside
  `ExitCode=0` shows whether the earlier observation occurs in our setup. Capture
  both fields on every limits-and-interruption run regardless of tool.
- **The exit-code question is the priority.** One GitHub issue reports rclone
  being **OOM-killed while exiting 0**, which could leave incomplete output
  looking successful. We do not describe that as current behavior until we have
  reproduced it with a recorded exit code.
- **Interruption and resume.** `SIGKILL` mid-listing, then attempt resume. Tests
  the "nobody has crash-resume" claim directly — and Swath's checkpointed resume
  is a headline claim, so it faces the same kill.
- **Correctness under stress.** Speed is worthless if the output is wrong. Every
  timed run should be checkable for **completeness** (did it get every key?) and
  **exactly-once** (did it emit duplicates?). Tools using overlapping ranges (S3P)
  may duplicate unless they dedup; we measure that rather than assume it.

### 5. What we plan to publish

The planned outputs are:

1. **A review-and-update pass** over every observation in the
   [tool pages](../tools/README.md), with each atomic claim carrying its
   evidence strength, editorial disposition, and typed evidence or a recorded
   reason none exists. Groundwork completed the first pass; later runs can add
   receipt-backed confirmation without erasing the source-first record.
2. **Benchmarks**, with the comparison controls above.
3. **A capability matrix** — parallel LIST, flat-prefix splitting, crash-resume,
   exactly-once, bounded memory, output formats, and 503 handling, each linked
   to how we checked it.
4. **Upstream issues** for reproducible problems we find.

## Replay screening, then real-S3 validation

The comparative campaign is a funnel. Replay is the controlled search
environment; real S3 validates the finalists. The two stages answer different
questions and their results remain visibly separate.

### Stage 1 — controlled replay screening

Swath ships a [replay server](https://github.com/varveio/swath/blob/main/docs/swath-replay-server.md)
that serves a captured Parquet listing over HTTP as an S3 `ListObjectsV2`
endpoint. It is not a general S3 emulator — path-style only, no auth or SigV4
validation, no `GetObject`/`PutObject`/versions, and listing metadata only. Its
value here is control: every candidate sees the same immutable fixture, latency
treatment, backend state, and declared machine allocation without competing for
a live S3 key-range budget. (Since 2026-12-16 an uncalibrated functional screen
may use one allocation per hardware cohort instead; see the screening change
below.)

The initial cross-tool endpoint observations and reproducer are retained in the
[`replay-endpoint-compat` receipt](../benchmark/pilots/replay-endpoint-compat/RECEIPT.md).

Replay supplies four observations that the wide real-S3 search could not isolate:

- **Configuration and concurrency search** — compare a tool's supported modes
  and tunings under one repeatable service envelope.
- **Tool-agnostic API-call and request-shape capture** — count every request and
  record `start_after`, `max-keys`, delimiters, and prefixes without requiring
  cooperation from the subject.
- **Purpose-built shapes** — run immutable layouts that would be costly or slow
  to create repeatedly in S3.
- **Deterministic fault injection** — exercise 503s, slow pages, malformed
  pagination, and transport failures separately from the clean throughput
  screen.

The server is part of the measuring instrument and must earn trust for every
screening attempt. Before a replay result can advance or eliminate a candidate:

1. the fixture has an immutable content identity;
2. the worker records an in-container row count after timing and retains the
   attempt logs and bound result marker; a run needing content inspection opts
   into native-product upload before submission;
3. the complete server image, serving mode, latency treatment, and allocation
   are part of case identity and the receipt;
4. the attempt retains server meters and interval-aligned cpuset-utilization
   samples sufficient to compare a candidate server with an overprovisioned
   control; and
5. any known protocol divergence affecting that subject's request pattern is
   fixed or makes the attempt ineligible for comparison.

For an uncalibrated functional screen (2026-12-16) these read narrower. An
observation is taken only from an attempt whose evidence is bound to its result
(`state.evidence: RESULT_BOUND`) and whose replay evidence is `COMPLETE`. Item
4's interval samples are kept when the run is long enough to take them; a short
diagnostic with none still decides function, though it cannot be graded. An
attempt with no recorded row count has a missing count, which is not a count
mismatch: a mismatch is a recorded count that differs from the staged count.
The measurement gate is unchanged.

**CPU-isolation correction, 2026-08-28.** Disjoint logical CPU numbers are not
enough on an SMT machine. An N4 topology receipt showed that the lower and upper
halves are sibling threads of the same physical cores; the earlier contiguous
replay/subject split therefore shared cores. Replay allocations now keep both
sibling threads of a physical core in one controlled group, and replay and
subject receive different physical-core sets. Results made under the earlier
split remain diagnostics but cannot establish subject CPU response.

A diagnostic canary checks the endpoint, backend binding, replay evidence,
row-count, upload, and result/report path, but creates no comparative timing or
rate result. Replay capacity is **UNCALIBRATED** until a diagnostic capacity
canary has a committed receipt. A plan states that condition explicitly as
`replay.capacity_status: uncalibrated`; no replay measurement is eligible before
the status is changed to `calibrated`.

**Delivered-treatment correction, 2026-09-01.** Declaring a latency profile
does not prove that a colocated replay server delivered it without queueing.
Reporting therefore classifies every latency-injected replay attempt from its
retained per-shape meters and 10-second replay-cpuset samples:

- `TIMING_VALID`: each observed shape's request-service mean is at most 110% of its
  deadline and fewer than 1% of its requests overran; at least five resource
  samples exist, with fewer than 20% at or above 90% replay CPU;
- `PRESSURE_DEGRADED`: the attempt misses that gate, but no shape exceeds a 10%
  overrun fraction or 125% of its requested mean and replay CPU is not sustained
  at the ceiling;
- `CAPACITY_FAILED`: any shape exceeds either of those latter limits, or at
  least 20% of five or more resource samples are at or above 90% replay CPU;
  and
- `INSUFFICIENT_EVIDENCE`: the injected attempt has no observed request shape,
  incomplete/non-monotonic meters, or fewer than five resource samples.

An attempt without latency injection is `NOT_APPLICABLE`; it may characterize a
raw ceiling but does not pass the injected-treatment timing gate. These are
provisional capacity-calibration thresholds, dated before the next rung rather
than fitted to it. They classify instrument pressure separately from subject
success: a pressure-degraded or capacity-failed attempt may still establish
exit behavior and row count, but it cannot supply comparative timing.

`capacity_status: calibrated` additionally requires a committed diagnostic
receipt showing that one common replay allocation passes this gate for the
heaviest included client shape and that its subject wall time agrees, within a
predeclared uncertainty band, with a paired materially overprovisioned replay
control. Contact with a configured reader-pool limit is reported but is not by
itself a failure. Historical replay rows may be labeled by this same derived
rule without rewriting their raw `result.json` evidence. Earlier wording that
treated any single overrun as an automatic timing failure is superseded by this
magnitude-and-sustained-pressure rule.

**Replay warm-up, 2026-09-01.** A local isolation study of the replay server
found that its delimiter path costs 1–2 ms per request once warm but that a
campaign issues only a few hundred structure probes against millions of pages,
so that path may never leave the JIT's interpreted tiers during a run; the
server also opens its per-file delimiter reader pools lazily inside the first
request that needs them. A plan may therefore declare a `replay.warmup`: a
deterministic breadth-first delimiter walk from the fixture root plus pivot and
page requests at keys that walk returned, driven by the worker after readiness
and before the `before` metrics snapshot. The warm-up applies identically to
every tool in the plan, is part of the treatment identity (a warmed server is
a different instrument), never enters a treatment meter, and is recorded with
its issued counts and duration in the attempt's replay evidence. Rows without
a declared warm-up keep their identities and their cold-server classification.

Latency injection is a declared experimental treatment. A fixed-latency profile
is valid for a controlled screen when it is applied identically and reported as
such; it is not described as reproducing S3's full latency distribution unless
that stronger fidelity has separately been demonstrated.

**Latency-treatment provenance, 2026-09-02.** A fixture's fixed deadlines are
the rounded p50 of one request's client-observed round trip per shape, read
from the phase timers of the Swath run that captured the fixture. A capture may
supply deadlines only if its median connection-pool wait is negligible and its
total is within a few milliseconds of its time-to-first-byte, so that no client-side
connection queue is inside the number. That test does not detect client CPU
starvation, which inflates time-to-first-byte itself: a 2026-08-06 FourCast
reference reported a 123.7 ms worker-page p50 where a 2026-08-26 control on
the same bucket reported 86.0 ms, and only a cross-check against a non-Swath
client would have rejected it. A capture must therefore pass both the phase
test and the cross-check. Because a
client holding many requests in flight can load S3 in a way a serial client
never does, and the capturing client cannot see that from inside, the floor is
cross-checked against clients other than Swath: directly, by a same-bucket
serial sample of about 100 unsigned pages over one keep-alive connection from
the runner's zone, whose p50 must be within about 15% of the deadline, a deadline above the
serial p50 being conservative and one below it optimistic; and in
aggregate against the roster's serial tools on live S3 in the study's August
basic pass, whose wall time per page minus client cost per page must leave a
residual that brackets the deadline for that region within a few
milliseconds and never one materially below it. That residual is a run mean, not a p50; the check establishes
that replay charges a serial tool no more per page than live S3 did. The
August pass predates the campaign ledger and is not exported; the cross-check
is recorded in the study's working notes, and no published row depends on it.
The treatment is therefore a floor for subjects under roughly 1,000 requests
per second on plain pages. A subject above that rate sees a floor that live S3
does not give it, and its replay throughput is an overstatement by an
unmeasured factor; in this study only Swath can reach that rate, and no
published row has. Fixed p50
deadlines carry no tail and no throttling, and the server prices a request by
its syntax, so a `delimiter=/` page that returns objects draws the structure
deadline rather than the page deadline.

The plan fixes its advancement rule before the relevant replay results are
examined. Capacity-calibration rows are diagnostics and cannot eliminate a
candidate. Once paired controls establish the rule and its uncertainty, replay
may remove clearly slower tool or configuration candidates from the expensive
S3 stage. Close candidates advance together; the screen is not allowed to
manufacture a precise podium from differences within its predeclared
uncertainty or elimination boundary. Every replay number is labeled as
synthetic throughput against the named replay fixture and latency treatment,
never as “speed against bucket X.” That is the rule for setting a candidate
aside by timing; setting one aside by function, before calibration, follows the
2026-12-16 change below.

**Material screening change — 2026-12-16.** A replay attempt may now be an
**uncalibrated functional screen**: `purpose: diagnostic` under
`capacity_status: uncalibrated`, one attempt per cell, on a separate hardware
cohort sized for its tool class (the smallest box that fits) rather than on one
common allocation. A screen row decides capability, completion, row count,
memory and budget, and nothing else: it is never used to select or compare by
wall time, within a cohort or across cohorts. Its timing grade is recorded with
it; a `PRESSURE_DEGRADED` grade, or a run too short to grade, is not a reason
to give a screen a larger box. The pressure thresholds above are unchanged, and
a measurement row still requires everything it did. The screen's plan names,
before it runs, everything the rules below leave to it.

Advancement rules, fixed before any screen result is read:

1. **Function.** A cell passes when the subject and the worker both exit zero,
   the worker recorded a row count and no row-count error, the evidence is
   `RESULT_BOUND` and the replay evidence `COMPLETE`, and the count equals the
   **staged count**: for a SeekParquet fixture, the row total of its
   `manifest.json`, less any per-mode exclusion the plan declares (a mode that
   omits directory markers, or one that prints common prefixes as rows). Three
   outcomes are unresolved infrastructure, not results about the tool: a Spot
   preemption; an instrument refusal (replay evidence `REFUSED`, or a failure
   before the subject started: staging, fixture check or server readiness);
   and a timeout on an attempt graded `PRESSURE_DEGRADED` or
   `CAPACITY_FAILED`. An attempt whose evidence is not bound to its result
   (the report's `MISSING_EVIDENCE`, `RESULT_UNAVAILABLE`, `IDENTITY_MISMATCH`
   or `RESULT_MISMATCH`) is inconclusive: it does not pass and says nothing
   about the tool. Either kind uses the cell's one identical replacement
   attempt, and both attempts stay in the data; a cell with no conclusive
   attempt after it does not pass and is reported as unresolved. Every other
   outcome, a bound attempt that fails a check above, is the tool's result.
2. **Memory.** For each mode the plan declares as accumulating its listing,
   the next rung's memory is projected as `max_rss_kb × N_next / N_current`
   and compared with the cell's `container_memory_gb` in KiB. Above the
   ceiling, no further spend is made on that mode; between 80 % and 100 % of
   it, the next rung runs once to confirm; below 80 %, the mode advances. No
   baseline is subtracted (the recorded floor is the worker's, not the
   subject's; [`model.md`](../benchmark/docs/model.md#a-memory-figure-is-a-figure-of-one-invocation-above-a-floor)).
   Scaling through zero is a predeclared screening assumption, chosen because
   it is exact to apply: it gives a larger estimate than a linear model with a
   positive baseline, but it does not bound the next rung's actual memory.
3. **Serial chains.** A mode the plan declares a single continuation chain,
   citing its tool entry, runs only on the first rung. A later rung is
   projected only from a first-rung attempt that passed rule 1 under injected
   latency and graded `TIMING_VALID`; a pressure-affected attempt still
   decides function, but its wall would carry server pressure into every
   projected page. The projection assumes full 1,000-key pages and one
   unbroken chain, as the mode's entry documents from source. The attempt must
   be consistent with that model: `ceil(N / 1000)` worker-page requests (4,082
   on FourCast, whose last page holds 170 keys), no request of the other two
   shapes beyond what the plan declares for the mode, no HTTP error, and the
   staged count. These aggregate counts do not prove page sizes or chain
   continuity; they only rule out what contradicts the model. The per-page
   overhead is
   `h = wall / pages − deadline`, with the rung's worker-page deadline, and a
   larger rung is stated as `ceil(N_next / 1000) × (deadline_next + h)`. This
   attributes start-up and exit cost to pages, which over-states `h` slightly.
   A mode that is also declared accumulating is not projected past a rung
   rule 2 refuses. Fan-out, hinted and adaptive modes are never extrapolated.

A projected figure is not a run and never becomes a row: `purpose` has no value
for it and publication has no status for it
([`model.md`](../benchmark/docs/model.md#not-every-attempt-is-a-measurement),
[`publishing.md`](../benchmark/docs/publishing.md#publication-status)). It may
appear only as separately labelled prose in a release report, with the attempt
ids it was computed from and its assumptions. A mode not run further is
reported as `not carried further (study decision)`.

Two configurations go forward, one per category: automatic prefix discovery
and automatic range splitting, with each category's eligible modes named in the
plan. A configuration is eligible if it completed at least one rung, passed
rule 1 on every rung it entered (after any permitted replacement), and was not
stopped by rule 2, rule 3 or the spend ceiling; one that entered no rung is not
eligible. Among the eligible, preference goes first to a product
carrying all five contract fields (key, size, etag, mtime, storage class), then
to the tool's documented default width (the plan names it per tool), then to a
draw. The draw takes one canonical case id per remaining configuration, the id
of its first-rung case (FourCast in the 2026-12 campaign), sorts them, and
applies `random.Random(20261216).choice`. It is per configuration, not per
tool: each of ps3's two prefix-count settings is a configuration, and its
documented default is 500. A category with no eligible
configuration leaves its place empty. Assisted modes (harness-supplied shards or
cut points) fill neither place; no place is reserved for Swath. A configuration
is set aside for budget only by rule 2, rule 3 or the spend ceiling, and the
report lists each one.

Calibration is unchanged: a common allocation and a paired materially
overprovisioned control before any `calibrated` status. The live-S3 stage then
runs serialized, one subject at a time, each through terminal settlement before
the next is dispatched, and stops on any `SlowDown`, an unexplained count
mismatch, drift, or a budget breach. Every stage of the 2026-12 campaign runs
on Spot capacity, under a hard ceiling of USD 10 or 46 attempts, whichever
comes first (raised to USD 25 or 100 attempts by the addenda change below). A job's cost is Spot compute over its accounting interval, from
its creation to its terminal state, at its host's Spot rate. Before each
dispatch, every job already outstanding and the one about to go are each
reserved their rendered `maxRunDuration` plus a ten-minute provisioning
allowance at that rate (a subject timeout is not the worst case: an 1,800 s
timeout renders a 3,005 s `maxRunDuration`). When spent cost plus that reserve
would exceed the USD ceiling, nothing further is dispatched, and outstanding jobs run to
their own limits. The USD ceiling is therefore a limit on dispatch, not a guarantee on
the final account: queueing and Spot provisioning before a task starts are not
bounded by `maxRunDuration`, so a job can outlast its reserve, and any overrun
is reported with the campaign's spend. Replacement attempts count against both
ceilings.

**Screening addenda and ceiling — 2026-12-16.** A tool registered after a rung
has run enters that rung through an addendum: a plan of its own on the same
fixture, cohort allocation, replay settings, timeout and rules, in a stage
directory beside the rung's plan, which stays as it ran. Advancement is per
configuration: each one joins a later rung only on its own pass of rule 1 on
the earlier rung and the later gates that apply to it. A configuration added
to a rung that has run enters the same way.

One such configuration is declared before its data. On the first rung each of
the five tools in the two selection categories (rclone's walk, s7cmd, ps3, s3p
and Swath) ran at its documented default and one other setting of its main
knob, as did the two assisted modes; the six serial chains have no width knob,
and s4cmd did not run. At s7cmd's default discovery depth of 2, FourCast's
`dataset/ufs/atmos` (2,590 pages) and `dataset/ufs/mom6` (1,280 pages) are each
listed as one serial leaf scan (the fixture's structure and the tool's
documented mechanism), so its width cannot change most of that listing. Its
other documented discovery knob, `--max-parallel-listing-max-depth`, is
therefore explored once, at c64 on FourCast and on NARA, at 4: the smallest
depth at which FourCast has no leaf scan above 100 pages (at 3,
`dataset/ufs/atmos/train` is still one 2,054-page scan). The other tools
already have the equivalent: ps3's prefix count is explored, rclone's walk has
no discovery depth (its `--max-depth` bounds the listing, not the walk), and
s3p's bisection and Swath's range engine have no discovery-depth knob. Swath's
range engine does carry a fixed implementation constant tuned on this first
rung's bucket: a bounded range's structure probe covers at most two folder
levels (`structureLevels = 2`) because "on fourcastnetgfs the first two levels
gave 93 % of the folder pivots, so the probe stops there"
(`internal/source/keyrange/structure.go:37-41`, applied at `:103-119`, at
v0.6.0). The open frontier follows a separate rule that can probe the scope
root and two further folders (`:78-94`, chosen at `:161-165`). The constant is
not a command-line knob and no cell compensates for it; it is disclosed
wherever Swath's screen rows appear. In the selection order, "documented
default width" means every knob the plan states at its documented default, so
a configuration that moves any knob, as this one moves depth, ranks with the
non-default configurations.

The NBM s7cmd cell is a separate diagnostic revisit of the 2026-09 release's
failure on that fixture: it runs after selection is frozen, and its outcome
does not enter eligibility. (Superseded 2026-12-17: it was never dispatched,
and the s7cmd cell of "A scale extension: four single diagnostics —
2026-12-17" below replaces it.)

The campaign ceiling rises to USD 25 or 100 attempts, whichever comes first,
with the same reserve and stop rules. It was set for eleven tools; the owner
has since asked for four more (DataChain, disky, obstore and Daft) to be made
runnable and screened, at about ten first-rung cells each plus their later
rungs, and the rungs planned for the first eleven already take the count to
43. The first rung took 21 attempts
([receipt](../receipts/fourcast-go-screen-20261216/README.md)); spend to date
is USD 0.46 (the campaign ledger, not a receipt field). Nothing else in the
rules changes.

**Screening rules, clarified for mechanical application — 2026-12-16.**
Applying the rules above in code (`campaign.py rules`,
[`running.md`](../benchmark/docs/running.md#screening-rule-calculators))
showed eight places where their wording leaves a reading open. These
sentences settle them; no threshold, ceiling or rule changes.

- A provider-confirmed Spot preemption is unresolved infrastructure even if no
  bound result survives. Without that confirmation, the attempt is classified
  by its recorded evidence state.
- A bound timeout graded `INSUFFICIENT_EVIDENCE` is the tool's result unless
  another infrastructure exception applies. That classification does not
  establish whether instrument pressure contributed.
- A failure in the capsule's own setup is the tool's result unless an
  independently established instrument failure prevented setup. Replay meters
  absent solely because setup failed do not establish an instrument refusal.
- For an accumulating serial mode, the projection is withheld at the first
  size rule 2 refuses and at every larger size.
- At or above 80 % and at or below 100 % of the ceiling, the next rung runs
  once to confirm.
- In rules 2 and 3, N is the fixture's full manifest row total before per-mode
  exclusions. Exclusions change the expected output count under rule 1 only.
- Accounting uses the provider's creation and terminal-transition timestamps.
  Where those records are unavailable, journal-to-observed-settlement cost is
  reported as an estimate with its limitations disclosed, and no exact spend
  claim is made.
- In selection, each preference (five contract fields, then the documented
  default width) narrows the eligible configurations only when at least one of
  them satisfies it; a category's place is empty only when none is eligible.
**Live-only subjects — 2026-12-16.** A tool or mode whose requests the replay
server cannot answer runs on live S3 only and is not screened on replay:
disky's adaptive mode, which sends `HeadObject` on the start key of a range it
splits off and is answered 405 by the server, so that a run cannot finish once
it splits ([its entry](../tools/disky/docs/running.md#the-replay-instrument-and-the-head)),
and s4cmd, which lists with `ListObjects` v1 only. This is a limit of the
instrument, not a finding about the tool. Such a cell runs on the first rung's
real bucket (`noaa-nws-fourcastnetgfs-pds` in the 2026-12 campaign),
serialized with every other live-S3 subject as the live stage above is (one
subject driving the bucket at a time, each attempt through terminal settlement
before the next is dispatched), on Spot, one attempt per cell, purpose
`diagnostic`, inside the campaign's ceilings, and it stops the live stage on
the same conditions: any `SlowDown`, an unexplained count mismatch, drift, or a
budget breach. A `SlowDown` stops the stage when the attempt's records show
one (a subject that failed on it, or one its retained logs name); one absorbed
by an SDK's own retries leaves no record the stage can act on. A live-only
cell is in neither selection category and outside advancement rules 1 to 3:
it is neither advanced nor set aside by them, and nothing is projected from
it. Its rows are never compared by wall time with replay rows, and a live-S3
row is never a measurement
([`publishing.md`](../benchmark/docs/publishing.md#publication-status)).

A live bucket has no staged count, and `verify` compares only
`purpose = measurement` attempts
([`running.md`](../benchmark/docs/running.md#verify)). A live-only row is
therefore judged against a same-window reference listing: the aws-cli
`s3api-v2-text` mode, one serial `ListObjectsV2` chain, run as one bracket
around all the live-only cells on the bucket, once immediately before the
first and once (`submit --repeat`) immediately after the last, never
concurrently with any subject. A reference or a live-only row is usable only
if it settled, its evidence is bound to its result (`RESULT_BOUND`), its
subject and its worker both exited 0, and the worker recorded a row count with
no row-count or product error. A usable live-only row whose count equals both
usable reference counts agrees. If either reference is unavailable or
unusable, or the two disagree, every live-only row in the bracket is
unresolved: a disagreement may mean the bucket changed between them or that one
of them listed wrongly, and the bracket cannot tell which. If both references
are usable and agree and a usable live-only row's count differs, that is an
unexplained count mismatch. A live-only subject that failed is recorded as
that subject's failure, whatever the references show. Agreement is cardinality,
not key-by-key verification, and the reference is another tool's listing, not
ground truth.

Before the first live-only dispatch, the access each subject will use is
checked by a harness job that receives the signing credential the way every
signed case does, through the job's secret reference: a signed listing
succeeds, a signed `HeadObject` returns 200 on an existing object and 404 on
an absent key, and the unsigned reference sees the same listing. Nobody,
operator or agent, fetches, reads or hand-uses the credential. An access
failure is a setup problem, not a result about the tool. The job is
`benchmark.live_access_check`
([`running.md`](../benchmark/docs/running.md#the-effective-access-check)).

**The live stage, gated on listing — 2026-12-17.** This amends the paragraphs
above and "Live diagnostics of the selected configurations — 2026-12-17"
below, before any live data; where they differ, this governs. The first check
listed the bucket signed and unsigned with the same first page and was refused
the signed `HeadObject` of an existing key
([`receipts/noaa-nws-fourcastnetgfs-pds-access-check-20261217/`](../receipts/noaa-nws-fourcastnetgfs-pds-access-check-20261217/README.md)).

1. **The gate is listing.** A live plan none of whose cells sends `HeadObject`
   is dispatched once the check's unsigned and signed listings both pass; its
   `HeadObject` verdicts are recorded and disclosed with the rows, not
   required. A plan with a cell that sends `HeadObject` still needs the whole
   check to pass.
2. **A tool is in the live stage only if it can run the live listing** with
   what the check showed the signing role can do, under stated limits: the
   tool's own width (requests in flight) and retry behaviour, from its entry,
   and the harness's timeout on its run, the harness adding no retries; the
   plan states all three for each cell. None of these is a request ceiling,
   and nothing counts a live tool's requests; the plan says so. A tool that
   cannot is not in the stage, for now: its plan records the exclusion and its
   reason, and it is not a result about the tool.
3. **The bracket has a stated maximum.** The plan states, before its data and
   with its arithmetic, the longest time from the opening reference's start to
   the closing reference's end. Past it, every row in the bracket is
   unresolved, as when the references disagree; each subject's completion or
   failure still stands.
4. **Continue or end; no replacements.** The live stage replaces no attempt,
   whatever the paragraph below allows. After the access check, the stage
   continues only if its job settled and was not preempted, its record
   matches the plan, its two listing verdicts pass, and no request in it was
   answered 503 or `SlowDown` (its job's exit code is not read: it exits 1
   whenever a check the gate does not require fails). After each tool cell,
   it continues only if the job settled and was not preempted, the attempt is
   `RESULT_BOUND` with subject and worker exit 0, a row count and its product
   retained, and no throttling signal (a `SlowDown` or a 503) appears in
   anything that survives of it. Anything else (a preemption, even with a
   complete bound result; unbound or missing evidence; a timeout; a nonzero
   exit; an inspection that could not be completed; any doubt in a reading)
   ends the stage: nothing further is dispatched, no next
   subject and no closing reference, and the bracket is unresolved. Its rows
   can then be read only as each subject's recorded completion or failure,
   with no count agreement; an infrastructure end is recorded as that, not as
   a result about the tool. The stage may run again only as a whole, from the
   access check, in a later sitting, and every sitting's rows are kept.
5. **Products are retained, not compared.** Every cell retains its listing
   product. The stage's record claims observed completion and count agreement
   with the bracket only. A key-level comparison of the retained products is
   not part of its record; one is made only by a comparison step merged after
   its own review, with its reading registered with it.

Such a stage shows whether each configuration completed against the live
service and whether its count agreed with the bracket. It does not show
key-level agreement, it shows nothing about rate or timing, and it does not
validate the replay screen.

**Rule 2's limit, recorded — 2026-12-16.** On the flat rung, rule 2's
projection from NARA admitted rclone's walk at width 64 at 2.3 % of its 8 GiB
ceiling, and the walk was killed at a peak of 99.8 % of it: the projection scales by the
fixture's row total, while the walk's accumulation follows its largest
directory, and the flat fixture is one directory
([`receipts/real-changesets-go-screen-20261216/RUNG.md`](../receipts/real-changesets-go-screen-20261216/RUNG.md)).
This records a limit of rule 2 as written; the rule is unchanged.

**Instrument builds from Swath `main` — 2026-12-16.** The replay instrument
may be a `swath-replay` built from an unreleased commit on Swath's `main`
rather than a Swath release: built from a recorded full commit with Swath's
own `Dockerfile`, listed by image digest beside the released images, and
recorded as [`instrument.md`](instrument.md#a-go-server-built-from-swath-main)
describes. Rows record which image they ran on, and a case on a build is a
different case from the same case on a release.

Before any new row relies on a build, the build is qualified. The rule:

1. **Declared before dispatch.** A reviewed qualification plan names the
   cells, chosen from cells already recorded on the image the study relies on.
   Each cell is a pair of plans that differ only in the replay image URI and in
   nothing else that enters case identity: the same fixture, boxes,
   allocation, deadlines and tool build, and only server options both images
   take. The cells include every configuration that will next rely on the
   build, and at least one cell that sends delimiter requests at the highest
   width in use. For each tool the plan declares whether its request counts by
   shape are deterministic, and for one that is not, the band within which the
   two sides must agree. Each cell runs long enough for the timing gate to
   grade it.
2. **One attempt per side**, submitted together. A confirmed Spot preemption
   or an instrument refusal gets one identical replacement, as in the
   screening rules; nothing else is re-run.
3. **A pair passes** only if both sides exit clean with bound, complete
   evidence; both list the same row count, matching the fixture's staged count
   as rule 1 requires; the server answered the same HTTP status classes on
   both; request counts by shape (`worker_page`, `pivot_probe`,
   `structure_probe`, from the server's own request meters) are equal where
   the plan declared them deterministic and within its declared band where it
   did not; and the build's side is graded `TIMING_VALID`. A side the gate
   cannot grade (`INSUFFICIENT_EVIDENCE`) does not pass.
4. **The build qualifies only if every declared pair passes.** Otherwise it is
   not used for new rows, and the record names each pair that failed and
   which condition it failed. There is no other path to qualification.
5. **Recorded before use.** The pairs, their attempts and the verdict are
   committed as a receipt with a record page before any row relies on the
   build. Rows recorded on the earlier image are never restated.

A later build, from another commit or a rebuild of the same one, is a new
image and is qualified the same way against the image then relied on.

**Instrument qualification by configuration — 2026-12-17.** This amends the
rule above, before any qualification has run; where they differ, this
paragraph governs.

1. **Arms.** A qualification may declare in advance more than one
   configuration of the new image, each a named arm. The *image-only* arm
   keeps the old arm's resolved allocation and every control both images take
   exactly as the old arm sets them, and leaves the options only the new image
   takes at their defaults. Other arms may also
   set options only the new image takes, and, where the new image's own
   documentation says such an option is to be set together with a shared one,
   that shared option too; the plan declares each such option and its value
   before dispatch, with its basis.
2. **Pairs.** Each arm is paired, cell for cell, with the old image's arm.
   Within a pair everything both images support is identical except an arm's
   declared options, which are the only difference besides the image itself.
   Rule 1's "differ only in the replay image URI" and "only server options
   both images take" hold for the image-only arm; for any other arm they hold
   except for that arm's declared options.
3. **Arms are judged independently.** An arm is qualified only if every one of
   its declared pairs passes (rule 3); rule 4's "every declared pair" is read
   per arm. The old arm's attempt for a cell is shared by the pairs of every
   arm; if it fails rule 3's conditions after the one replacement rule 2
   allows, every pair using it fails.
4. **Precedence, fixed before dispatch.** The plan states the order in which
   later stages choose among the arms that qualify, ending with the old image.
   A configuration that was not declared cannot be qualified by that run.
5. **Binding.** The harness records qualification per image (`qualified` on
   its allow-list entry). The qualification record states the configuration
   that qualified and that later stages use; a later plan on the image uses
   exactly that configuration's declared options. Review enforces that
   binding; the harness does not check option values against the record.

**The binding, partly on the entry — 2026-12-17.** Where this differs from
item 5 above, this governs. An image's allow-list entry records which of the
options only the new image takes its qualified configuration sets
(`qualified_options`); outside the image's own qualification stage, a plan
that asks it for any other is refused when it loads. The values of options
both images take, and the rest of the configuration, remain bound by review.
The first qualification to land under it is the build from Swath `main` at
`8506a81af0be`, qualified in its image-only arm
([`receipts/nara-instrument-qualification-8506a81af0be/RECORD.md`](../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md)).

**Post-selection diagnostics — 2026-12-17.** After the selection is recorded,
the selected configurations may run on a replay fixture outside the selection
rungs before calibration, to see whether they complete there. Such a stage is
not a rung: it enters no eligibility and changes no selection, and rules 2 and
3 do not apply to it. Its reviewed plan names, before its data, the staged
count and any per-mode exclusion. One attempt per configuration, `purpose:
diagnostic` under `capacity_status: uncalibrated`, on Spot. An attempt
completes when it meets rule 1's conditions: subject and worker exit zero, a
recorded row count with no row-count error, evidence `RESULT_BOUND`, replay
evidence `COMPLETE`, and the staged count. A provider-confirmed Spot
preemption gets one identical replacement; an instrument refusal (the server
not starting, or evidence incomplete for an infrastructure reason) is recorded
and reported for a reviewed decision rather than replaced automatically;
nothing else is re-run, and every attempt stays in the data. Its rows are
diagnostic and uncalibrated: they say whether a configuration completed, with
its count and memory, and they are never compared by wall time, with each
other or with any other row.

The latency cross-check above is taken for such a stage as three serial
controls by the counted method of
[`instrument.md`](instrument.md#where-the-deadlines-come-from): same bucket,
unsigned, from the runner's zone, each started at least 30 minutes after the
previous one ended, and all three committed whatever they show. The figure
compared with the worker-page deadline is the median of the three p50s, and
the tolerance is the one above, read as at most 15 % of the deadline. Within
it, the precondition is met. Outside it, the stage may still run. That amends,
for a post-selection functional diagnostic only, the rule above that a capture
must pass both the phase test and the cross-check before it supplies
deadlines; for every other use that rule stands unchanged. The amendment rests
on such a stage's rows carrying no timing statement of any kind: the deadlines
stay the declared treatment, but the cross-check that would let them stand for
the live bucket has failed. Every page where such rows appear then states the miss, with the
three p50s and the deadline; the rows' wall seconds are recorded as a
property of the attempt only; and nothing about elapsed time on that fixture
is said from them, in prose either, with no estimate of duration and no
projection. A stage that is to support a timing statement on that fixture
needs deadlines re-derived from a fresh capture first. For the 2026-12
blockchain stage, the control already taken on 2026-12-17 (01:27Z) counts as
the first of the three.

**Live diagnostics of the selected configurations — 2026-12-17.** Before
calibration, each configuration the selection sends forward may run once on
the first rung's real bucket as a live diagnostic, in the same serialized
sequence and reference bracket as the live-only cells above and under the
same rules for usability, agreement, stopping and access. Such a row says
whether the configuration completed against the live service and whether its
count agreed with both references. It is not the Stage 2 validation below,
which still follows calibration and the replay measurements, and it supports
no claim about S3 performance. In any live sequence, a scheduled cell (each
reference position included) whose attempt a provider confirms was preempted
on Spot gets one identical replacement (superseded for the live stage by
"The live stage, gated on listing — 2026-12-17", rule 4, which allows none),
at most one per cell, dispatched as the next attempt before any later cell,
so that one subject drives the bucket at a time and the bracket holds. A replacement that is itself preempted is
recorded and reported, not replaced again; the stop conditions and the
reserve take precedence over any replacement. Nothing else is re-run: a
subject that failed is that subject's result, and a failure of the access
check or the harness is recorded and reported for a reviewed decision.

**Screen controls and revisits — 2026-12-17.** Declared after the selection
and before any of their data: ten attempts in two plans,
[`fourcast-replay/screen-controls-20261217/`](../benchmark/plans/campaigns/fourcast-replay/screen-controls-20261217/noaa-nws-fourcastnetgfs-pds.yaml)
and
[`nara-replay/screen-controls-20261217/`](../benchmark/plans/campaigns/nara-replay/screen-controls-20261217/nara-1950-census.yaml),
whose headers carry each cell's figures. The attempts are descriptive: what
each will report is fixed here, and nothing is inferred from them about
cause. They are not rungs: they enter no eligibility, no original attempt is
reclassified under rule 1, rules 2 and 3 do not apply, and the selection
stays as recorded whatever they return. One attempt per cell, `purpose:
diagnostic` under `capacity_status: uncalibrated`, on Spot, inside the
campaign's ceilings (64 of its 100 attempts were used before them). Every
cell runs on the build from Swath `main` at `8506a81af0be` in its qualified
configuration and is otherwise the original cell as its plan resolved it:
fixture, deadlines, box, split, server settings, mode, width and config, and
the original's 1,800 s limit except in the two revisits. That qualification
covered two configurations on NARA, s7cmd `recursive-tsv-nosort` at c64,
depth 2, and s3p `ls-raw` at c100
([record](../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md));
none of the ten cells is one of them, so each runs the build beyond what its
qualification showed. No row is compared by wall time.

Every attempt's outcome is read in this order:

1. A provider-confirmed Spot preemption, whether or not a bound result
   survives it, gets one identical replacement; if the replacement is
   preempted too, the cell is inconclusive.
2. Otherwise, an attempt whose evidence is not bound to its result
   (`MISSING_EVIDENCE`, `RESULT_UNAVAILABLE`, `IDENTITY_MISMATCH` or
   `RESULT_MISMATCH`) is inconclusive.
3. An instrument refusal (replay evidence `REFUSED`, or a failure before the
   subject started: staging, fixture check or server readiness) is reported
   on its own for a reviewed decision and is not the tool's.
4. Only a bound attempt that remains is read further. It completed if it meets
   rule 1's conditions (subject and worker exit zero, a recorded row count
   with no row-count error, `RESULT_BOUND`, `COMPLETE`, the staged count);
   otherwise it is reported as a timeout or a failure, with its grade.

Nothing else is re-run.

*Revisits.* Two cells that timed out under their original limits.

- **rclone's walk at width 8 on NARA** (`rclone.4c5873f81674.s1`, timed out
  at 1,800 s while passing the server-pressure gate). The walk sends one
  delimiter listing per page of each directory, a count that did not move with
  width where both widths were recorded (7,684 on FourCast); on NARA the
  width-64 walk completed with 482,313 requests, all `structure_probe`
  (`rclone.be6a4c234f71.s1`), the number s7cmd's depth-4 walk also sent. On
  the premise that width 8 needs the same count, at the 50 ms structure
  deadline with at most 8 listings in flight (`--checkers`) it takes 482,313
  × 0.050 / 8 = 3,014.5 s with no client cost at all; 1,800 s admits at most
  288,000 answers, and the attempt had 279,263. The limit was below that
  arithmetic minimum. The revisit's limit is 5,400 s, 1.79 times the minimum
  and the flat rung's limit. Reported: whether it completed, its row count,
  grade and requests by shape. If it completes with 482,313 structure probes
  and nothing else, that is consistent with the premise; if it completes with
  other counts, the premise is reassessed separately and nothing is said from
  this row about the original outcome until it is; if it does not complete,
  it is reported as a timeout or failure at 5,400 s, with the requests
  answered. In every case the original attempt keeps its rule-1
  classification and the configuration stays ineligible; its product carries
  no etag, so the selection's five-field preference would have set it aside.
- **ps3 `list` at prefix count 5000 on FourCast**, unresolved: its first
  attempt has no bound evidence and its one replacement timed out at 1,800 s
  graded `PRESSURE_DEGRADED`, after 502,469 answers. ps3's 256 cap applies to
  its paginating requests only; its prefix discovery runs separately, without
  a cap. The receipt establishes neither how full the pager was nor how many
  requests this setting needs, and no attempt at 5000 has finished on any
  fixture. (As a hypothetical only: a pager holding 256 requests for 1,800 s
  at the 85 ms deadline would be answered about 5.42 million pages.) The
  revisit's limit is 7,200 s, an allowance, not an estimate of need. Reported:
  whether it completed, its row count, grade and requests by shape; a timeout
  is reported as not completing within 7,200 s, with its grade, and nothing
  is said about a longer limit. Apart from a replacement for a confirmed
  preemption, no further attempt is made in this stage, and
  the screen's record of the cell stays unresolved in every case.

*Pressure controls.* One control for each cell of a selection-category
configuration whose original attempt was graded `PRESSURE_DEGRADED` or
`CAPACITY_FAILED`, or `INSUFFICIENT_EVIDENCE` with recorded overruns, and
that has not already run on the qualified build: on FourCast, s7cmd at c16
and c64 at depth 2 and at c64 at depth 4 (2,228 of 3,305 structure probes
overran in that ungraded 25 s attempt), rclone's walk at c64, Daft at c32 and
Swath at c64; on NARA, s7cmd at c64 at depth 4 and Daft at c32. NARA's s7cmd
at c64 at depth 2 already has its repeat on the build, the qualification's
new-a attempt. The assisted modes' pressure-graded rows, in neither selection category,
are not repeated. Every control is reported beside its original in the same
way: whether it completed, its row count, its grade and per-shape overruns,
and both attempts' requests by shape with their differences. For s7cmd,
rclone's walk and Daft, whose request counts the plans expect to be equal from
a request model and recorded repeats, a difference is reported as a departure
from that expectation; Swath has no such model, and its counts are reported
only. The image, the harness revision and the instance all change between an
original and its control, and one repeat separates none of them from
pressure or ordinary variation: the reading is whether completion and the
aggregate counts repeated and whether the control passed the server-pressure
gate, and why is left unresolved. A control that does not complete is
reported beside its original, whose classification stands; for the selected
configuration (s7cmd at c64, depth 2, on FourCast) it is reported for a
reviewed decision before a later stage relies on that configuration.

**Limits of the screen's rules, recorded — 2026-12-17.**

1. **Rule 1's timeout.** Where a plan's limit is below the arithmetic minimum
   of a configuration's request count at its width and deadlines, rule 1
   classifies a timeout as the tool's result although no client could have
   completed within the limit; rclone's walk above is such a case on its
   premise. The rule's attribution is also asymmetric: a timeout on a
   pressure-graded attempt is infrastructure, but any other failure on one, a
   timeout graded `INSUFFICIENT_EVIDENCE` and a capsule setup failure are the
   tool's, and an attempt with no bound evidence uses the cell's one
   replacement, which is how ps3's prefix count 5000 was left unresolved.
2. **Rule 2 no longer excludes.** For any rung or stage after this date, its
   projection sizes a cell's memory ceiling and flags a risk, and sets no
   configuration aside: this supersedes rule 2's "no further spend is made on
   that mode" and the eligibility condition "not stopped by rule 2". The calculator's
   `no-further-spend` band (`campaign.py rules project-memory`) is read as a
   flag. Rule 3 still withholds a serial projection from the first size rule
   2 projects above the ceiling; that withholds a figure of report prose and
   sets nothing aside. The 2026-12 selection, already recorded (2026-12-17 00:37 UTC), is
   unchanged. Rule 2 set one mode aside before it: s3-fast-list's serial
   `list`, projected from FourCast to NARA at 2,638,356 KiB, 125.8 % of the
   serial cohort's 2 GiB ceiling (31.5 % of the other cohort's 8 GiB), a mode
   rule 3 had already retired. Its one admission that failed is recorded above
   (*Rule 2's limit*).
3. **What was fixed before the data.** Times below are commit times, the
   campaign journal's `recorded_at` for a submission and the result's
   `started_at` / `finished_at` for a subject, all receipt fields, not the
   provider's timestamps; all are UTC, 2026-12-16 unless stated. Commit
   `b179d11` (17:13) fixed rules 1 to 3, eligibility, the selection order and
   its draw seed, the USD 10 / 46-attempt ceiling, and the FourCast plan with
   its cells, widths and categories, before the rung's first submission was
   journaled (17:16:11; first subject start 17:17:26). The rest followed
   data. `faeb2f0` (19:41), after the FourCast rung's attempts (last subject
   finish 18:13:40), added the addenda path, the s7cmd depth-4 configuration,
   the reading that "documented default width" means every stated knob at its
   default, and the USD 25 / 100-attempt ceiling, and wrote the NARA and flat
   plans, flat's 5,400 s limit included, before their submissions were
   journaled (depth-4 cell 19:43:19, NARA 19:46:21, flat 21:53:56). That
   reading decided the prefix-discovery place: without it, s7cmd at c64 at
   depths 2 and 4 would both have met the default-width preference and gone
   to the draw. obstore, Daft and DataChain were registered from 21:39 to
   22:37, after the FourCast and NARA rungs' attempts (NARA's last subject
   finish 20:17:33), and entered the rungs through addenda. disky was
   registered at 23:00 as a live-only subject; it has no replay cell and has
   not run. The eight clarifications (`c6f9261`, 21:50) followed the FourCast
   and NARA attempts and preceded the flat rung's first submission (journaled
   21:53:56; first subject start 21:55:05). The selection was recorded after
   every rung (`b51f5de`, 2026-12-17 00:37).
4. **The 143-million-key fixture's latency cross-check.** When its first
   serial control was taken (window starting 2026-12-17 01:27:34 UTC) the rule
   in force was the 2026-09-02 one: one sample whose p50 is within about 15 %
   of the deadline. That sample's p50 was 113.0 ms against the 94 ms
   worker-page deadline, 20.2 % above the deadline, outside it. The
   three-control median rule, which also lets such a stage run outside the
   tolerance, was committed at 02:53 UTC (`80e5290`), after all three controls
   (windows starting 01:27, 02:00 and 02:32 UTC; p50s 113.0, 96.8 and 94.5 ms;
   median 96.8 ms, 3.0 % above the deadline). The controls timed plain
   1,000-key pages only; the 55 ms structure and 46 ms pivot deadlines were
   not cross-checked.

**A timed comparative stage on NARA — 2026-12-17.** Registered before any of
its attempts. The 2026-12 screen's rows decide function and never time
([`2026-12-functional-screen`](../results/2026-12-functional-screen/REPORT.md)
sets `wall_time_comparison: false`). This stage is the first whose rows may be
compared by elapsed time, and only for a configuration whose own pairs pass:
the replay build's qualification for that cell, then its calibration. It is
separate from the screen and from the selection: it enters no eligibility,
changes no selection and reclassifies no screen row. Two of its cells are the
selected configurations, but it is not the selection's own next step
(calibration and measurement of those two, then Stage 2), which it neither
runs nor replaces. For this stage only, where it differs from the 2026-08-10
change (one scheduled run per case), from "Calibration is unchanged" above and
from the instrument-qualification rules above, this paragraph governs; it
says where. Its plans are in
[`nara-replay/timed-20261217/`](../benchmark/plans/campaigns/nara-replay/timed-20261217/calibration-candidate/nara-1950-census.yaml):
`canary/`, `qualification-v0.6.0/`, `calibration-candidate/` and
`calibration-control/`, whose headers carry the figures below. There is no
measurement plan yet (*Order*, step 5).

*Admission.* The six tools with a configuration that passed rule 1 on all
three selection rungs
([selection record](../receipts/2026-12-screen-selection.md), "Configurations
that passed all three rungs"). For each tool, one configuration, mechanically:
the one with every stated setting at the documented default the selection
record names ("Second preference: the documented default width"), and the
listing product over a snapshot read back after the run. One exception,
general and mechanical: where the NARA screen attempt of that configuration
was `INSUFFICIENT_EVIDENCE` for too few resource samples, the stage takes
instead the tool's widest three-rung configuration that the screen graded
`TIMING_VALID` on NARA. The grade needs five ten-second samples, so a run
under about 50 s cannot be graded however well the server kept up, and a
larger subject will not lengthen it. Of the six, only Swath is affected: its
default, width 64, has fewer than five samples in its NARA screen attempt; its
width 16 was graded `TIMING_VALID`, and those are its only NARA
configurations. Nothing else enters: no configuration is added, dropped or
tuned after this registration, and nothing is substituted after any of the
stage's data. Swath, which Varve builds, is admitted by the same rules and
leaves by the same rules below.

| tool | configuration | documented default (selection record) | screen disposition | NARA screen attempt, grade | staged count |
| --- | --- | --- | --- | --- | ---: |
| Daft | `glob-jsonl`, width 8 | concurrency 8 | passed all three rungs; left the selection at the five-field preference | `daft.0f81b7ab0de8.s1`, `TIMING_VALID` | 13,540,306 |
| DataChain | `list-storage-tsv`, `range_listing` on | `range_listing` on; the listing product, not `read-storage-snapshot` | passed; left at the five-field preference | `datachain.6ea4a3a203a0.s1`, `TIMING_VALID` | 13,540,306 |
| ps3 | `list`, prefix count 500 | prefix count 500 | passed; left at the five-field preference | `ps3.34539fc09381.s1`, `TIMING_VALID` | 13,540,310 |
| s3p | `ls-raw`, width 100 | `--list-concurrency 100` | passed; selected by the seeded draw | `s3p.f65153832eb5.s1`, `TIMING_VALID` | 13,540,310 |
| s7cmd | `recursive-tsv-nosort`, width 64, depth 2 | `--max-parallel-listings 64`, depth 2 | passed; selected, the only configuration left | `s7cmd.13d9eeb44e9a.s1`, `CAPACITY_FAILED` | 13,540,310 |
| Swath | `list-tsv`, width 16 | `--workers 64`; width 16 is narrower, taken by the exception (the default's row, `swath.8e11eb1e0c13.s1`, stays a diagnostic) | passed; left at the default-width preference | `swath.f73a59bbbafe.s1`, `TIMING_VALID` | 13,540,310 |

The screen attempts ran on v0.6.0 on `n4-highcpu-8` with a 2 vCPU subject and
a 4 vCPU / 4 GiB server; they are uncalibrated diagnostics and no comparison
is drawn from them. Their recorded durations and CPU seconds are used here
only as engineering inputs: to size the limit and the expected spend, and to
order the canary. The staged count is the manifest's 13,540,310, less the four
directory markers for the two tools that omit them, Daft's glob and DataChain.

*Instrument.* The build from Swath `main` at `8506a81af0be`
(`sha256:0ab7ef2227fe…`, [`instrument.md`](instrument.md)) in its image-only
configuration: its own options at their defaults, as its first qualification
qualified it (arm new-a). With it, the NARA rung's fixture
(`seekparquet-6ce6d7d12442`), deadlines (86 / 44 / 50 ms, scale 1.0, no
jitter) and server settings. The reason is s7cmd at width 64, depth 2, one of
the two selected configurations. On this fixture, at `n4-highcpu-8` with a
4 vCPU server, the released v0.6.0 graded it `CAPACITY_FAILED` both times it
ran: 127 of 475 structure probes over their 50 ms deadline in the screen
(`s7cmd.13d9eeb44e9a.s1`) and 100 of 475 in the build's qualification
(`s7cmd.d7b231ca3105.s1`), neither with a resource sample at or above 0.9
replay CPU. The build in the configuration used here has one observation of
that cell, graded `TIMING_VALID` with 2 of 475 over (`s7cmd.24e2e5261d92.s1`,
arm new-a); the build with an enlarged list index, a configuration not used
here, had 0 of 475 over (`s7cmd.db0e3fd007c9.s1`, arm new-b)
([qualification record](../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md)).
No cause is inferred from these rows. On FourCast the build's control at that
cell was `CAPACITY_FAILED` too (below), one reason FourCast is out of scope.
The build was qualified for two cells at another box, and "a configuration
that was not declared cannot be qualified by that run", so the stage
qualifies it for its own cells first.

*The build's qualification for this stage.* Under the rule above (rules 1 to
5, as amended by configuration, image-only configuration), with two changes
for this stage, made below. One pair per cell at the candidate allocation:
`qualification-v0.6.0/` (v0.6.0) against `calibration-candidate/` (the
build), two plans that differ only in the replay image. A pair passes only if
both sides exit clean with bound, complete evidence; both list the same row
count, equal to the staged count; the set of HTTP status classes with a
positive count is the same on both; request counts by shape are equal where
declared deterministic and within the declared band where not; and the
build's side is graded `TIMING_VALID`. A side the gate cannot grade does not
pass. Declared now:

- **Deterministic**, counts equal: Daft (13,456 worker pages and 596
  structure probes in all three of its NARA attempts, at widths 8 and 32, on
  both images); s3p and s7cmd (as the build's first qualification declared
  them, on the same evidence).
- **Banded**, each shape within the larger of 5 % of the v0.6.0 side's
  count and 10 requests: DataChain and ps3, each with one NARA attempt of this
  configuration, so no repeat shows their counts fixed; Swath, whose range
  engine splits a range when scheduling conditions permit
  ([its page](../tools/swath/README.md)), and whose two NARA widths differed
  (13,801 and 14,327 worker pages).

*Per-cell qualification, amended for this stage.* Rule 4 ("the build
qualifies only if every declared pair passes") and its per-arm reading are
amended for this stage, before any of its attempts: the build is qualified
independently for each declared cell whose pair passes rule 3, and for no
other. Every declared pair runs, the widest delimiter cell (s7cmd at width
64, depth 2) included; every failed pair is recorded with the condition it
failed; a cell whose pair fails is excluded from calibration, from
measurement and from any comparison, and every claim of the stage is limited
to the cells that pass. Every evidence requirement and band above is
unchanged; no threshold is relaxed, no width substituted and no tool retuned
after data. The stage stops as a whole only for a defect common to all cells:
the execution path cannot be established (*Order*, step 1), the fixture or an
image does not resolve, or a ceiling refuses a dispatch. The amendment is
legitimate because it is made before any attempt of the stage, and because it
narrows what a pass allows, one cell at a time, without loosening anything a
pass requires: under rule 4 as written, one cell's failure would withhold the
build from cells whose own pairs passed every condition.

*Rule 1's prior record, defined for this stage.* Rule 1 asks that cells be
chosen from cells already recorded on the image the study relies on. Here a
cell's prior record is the same subject configuration, tool build, fixture
and latency treatment recorded in the screen on v0.6.0 (the attempts in the
table above, at `n4-highcpu-8`); each pair is newly run, both sides, at this
stage's candidate allocation. The control's 48 vCPU server (below) is a
diagnostic arm of calibration: nothing claims that allocation was
independently qualified.

*One attempt, two readings.* The build's side of each qualification pair is
also the candidate side of that cell's calibration pair: one attempt,
registered now as carrying both readings. The rules allow it as read here:
both pairs ask for a diagnostic, uncalibrated attempt of the cell on the
build at the candidate allocation; the qualification rule asks that no row
rely on the build before its record is committed, so the calibration reading
is taken only after that; nothing in either rule asks an attempt to serve one
reading. The calibration record cites the attempt and the qualification
record.

*Box and allocation.* Every attempt runs on one machine type, Spot
`n4-highcpu-64` (64 vCPU, 128 GiB, 32 physical cores). The subject has 8 vCPU
and a 16 GiB container ceiling, the same for every tool: 2 GiB a vCPU, the
`n4-highcpu` ratio, and 7.6 times the largest peak RSS among the six
configurations' NARA screen attempts (Daft, 2,215,932 KiB). Daft's request
permits are its width times the visible CPUs up to eight ([its running
page](../tools/daft/docs/running.md)): at 8 vCPU its width 8 has 64, the count
its width-32 screen attempt had at 2 vCPU, which peaked at 2,240,948 KiB. The
8 vCPU subject also lets DataChain run up to eight child processes where the
screen's 2 vCPU allowed two ([its running
page](../tools/datachain/docs/running.md)). The server has 16 vCPU / 32 GiB in
the *candidate* allocation, which the canary, both sides of the qualification,
the calibration's candidate arm and any measurement use, and 48 vCPU / 96 GiB
in the *control*, three times the candidate; within a calibration pair only
the server's allocation differs. Server and subject get disjoint logical
cpusets: candidate server CPUs 0-7,32-39 and subject 8-11,40-43; control
server 0-23,32-55 and subject 24-27,56-59, leaving the host 40 and 8 logical
CPUs of its own. These are the cpusets the resource samples observed. That
they are also disjoint physical cores (20 and 4 left to the host) assumes the
N4 sibling topology of the 2026-08-28 correction, logical CPU *i*'s sibling
being *i* + 32 here, which was not observed on `n4-highcpu-64` (wording
corrected 2026-12-17; it said disjoint physical cores).
The subject's limit is 1,800 s for every cell, the screen's: no NARA screen
attempt of the six took more than 753.7 s, and a serial-cost allowance for
DataChain, its 15,699 requests at 86 ms one at a time, is 1,350.1 s; it
renders a 3,005 s `maxRunDuration`. The tools are the capsules at the
versions the screen ran: Daft 0.7.26, DataChain 0.63.4, ps3 0.1.16, s3p
3.7.2, s7cmd 1.11.0, Swath 0.6.0. A change of version, image or allocation
before the last attempt needs a new registration.

*Ledger and toolbox.* The stage runs in a ledger of its own: a new state
directory and a new suite label in the operator's settings, distinct from the
screen's, of at most 37 characters so every derived job name fits Batch's 63
([runbook](operating/campaign-runbook.md), "How to follow this page"). Its
reserves therefore count only its own attempts and price only its own jobs,
and a later release can export its attempts and nothing of the screen's. One
toolbox image set serves every dispatch of the stage: built once, at the
revision of its first dispatch, pinned by digest, and reused unchanged across
the receipt-only commits between legs; before each dispatch the operator
reads the pinned digest back from the registry and checks that `tools/` and
`benchmark/src/` are unchanged since that revision. This is a registered
exception to the runbook's "Build the toolbox at the submitting revision": a
rebuild between legs would change the toolbox between a pair's two sides or
between calibration and measurement.

*Order.* Each step in its own sitting, each dispatched only after the one
before has settled and its reading is recorded:

1. **Canary.** `purpose: canary`, on v0.6.0 at the candidate allocation, no
   attempt of the study having used this box and split. It establishes only
   the common execution path, and decides no tool's eligibility. Its cells
   are ordered by their NARA screen attempts' subject CPU seconds per wall
   second, highest first: DataChain (258.0 CPU-s in 137.6 s), then s3p
   (452.0 in 397.8). DataChain's runs; it passes when it meets rule 1's
   conditions (subject and worker exit 0, a recorded row count with no
   row-count error equal to the staged count, `RESULT_BOUND`, replay evidence
   `COMPLETE`) and its resource samples name the cpusets the allocation
   renders. Its grade is recorded, not required. If it fails for a reason
   specific to its cell (the server started and served and the evidence
   bound, but the subject exited non-zero, listed another count, or ended
   before a resource sample was taken), s3p's canary runs, once, in its place.
   A provider-confirmed Spot preemption gets one identical replacement. Any
   other failure, or a failed fallback, means the execution path cannot be
   established, and the stage stops. Purpose is not an identity input
   ([`identity.md`](../benchmark/docs/identity.md)), so each canary is the
   same case as the v0.6.0 side's cell of its tool: that launch passes
   `--repeat`.
2. **Qualification.** Twelve attempts, one dispatch: both sides of every
   pair, submitted together, `purpose: diagnostic` under `capacity_status:
   uncalibrated`. A provider-confirmed Spot preemption or an instrument
   refusal gets one identical replacement; nothing else is re-run. Then the
   qualification record: the pairs, their attempts, each condition's reading
   and each cell's verdict, committed as a receipt with a record page before
   anything further is dispatched. If no pair passed, the stage ends here.
3. **Control.** One attempt per qualified cell, one dispatch:
   `calibration-control/`, the build with the 48 vCPU server, launched with
   `--case` for the qualified cells only. Each cell's calibration pair is its
   build-side qualification attempt against this one. A pair passes only if
   both sides meet rule 1's conditions, both are graded `TIMING_VALID`, and
   the candidate's `wall_seconds` is within 10 % of the control's:
   |candidate − control| ≤ 0.10 × control, 0.10 fixed here. This is the
   uncertainty band Stage 1 requires be declared in advance; each
   configuration is its own client shape and is calibrated for itself, so
   the heaviest shape a calibrated row carries is always its own. A pair that
   does not pass makes that configuration *not timeable at this allocation*:
   it gets no measurement and no place in the comparison, and the others go
   on. A provider-confirmed Spot preemption of the control gets one identical
   replacement, and a second one fails the pair; nothing else is re-run, and
   no pair is repeated to change its verdict.
4. **The calibration record.** The pairs, their attempts (each candidate
   reading cited as the build's qualification attempt), each condition's
   reading, the arithmetic of each band comparison and each verdict,
   committed as a receipt with a record page. If no pair passed, the stage
   ends here.
5. **The measurement plan.** It does not exist until the calibration record
   is committed. It is then written from this section mechanically, in the same
   change as the record, and that change's review is the gate: the
   candidate allocation, the build, the 1,800 s limit and everything else as
   `calibration-candidate/` states it, `purpose: measurement` under
   `capacity_status: calibrated`, with a case for each cell whose
   calibration pair passed and every other admitted tool in `exclude` citing
   the record. No plan claiming `calibrated` exists before that evidence.
6. **Measurement.** Three attempts for each calibrated cell, `purpose:
   measurement`: three blocks, each one sitting on fresh VMs that starts
   after the previous block and its replacements have settled. `reps` stays
   1; each cell of a block is its own launch (`submit --case`), dispatched as
   soon as the previous launch returns and its reserve fits, in the block's
   order, with `--repeat` in blocks 2 and 3. The harness's Batch path keeps
   plan order and does not shuffle, so the order is kept by registering one
   launch per cell. Each attempt has its own VM and its own server, so the
   order fixes when each cell is dispatched within its block, not which cells
   share an instrument. The roster is the calibrated cells in the canonical
   order daft, datachain, ps3, s3p, s7cmd, swath; the seeds, chosen before
   any attempt as this date followed by the block number, and the call:

   ```python
   import random
   CANONICAL = ("daft", "datachain", "ps3", "s3p", "s7cmd", "swath")
   roster = [tool for tool in CANONICAL if tool in calibrated]
   for seed in (2026121701, 2026121702, 2026121703):
       order = list(roster)
       random.Random(seed).shuffle(order)
   ```

   If all six are calibrated, the orders are:

   | block | seed | order |
   | --- | --- | --- |
   | 1 | 2026121701 | swath, daft, s7cmd, s3p, ps3, datachain |
   | 2 | 2026121702 | s7cmd, ps3, datachain, swath, s3p, daft |
   | 3 | 2026121703 | ps3, datachain, s7cmd, daft, s3p, swath |

*A run too short to grade.* A cell graded `INSUFFICIENT_EVIDENCE` for too
few resource samples is not graded, whatever the server did; the sampling
interval and the gate stay as they are. On the build's side of its
qualification pair it fails that pair, and the cell is not qualified; on the
control side it fails its calibration pair; in either case the configuration
is recorded as not timeable at this allocation for lack of samples. In a
measurement it makes that measurement invalid. Nothing is substituted for it
after data, for any tool. DataChain, whose screen attempt kept its 2 subject
vCPUs nearly busy, is the cell most exposed to this on 8; it stays in, and
its own pairs decide.

*A configuration that is not qualified or not timeable.* Its rows stay
diagnostic and uncalibrated, no row of it is compared by elapsed time, and
the record names the condition its pair failed. Of an attempt that met rule
1's conditions and was graded `TIMING_VALID`, a release may say this sentence
and nothing more: "The configuration completed with the staged count and
passed the server-pressure gate." Nothing about elapsed time is said from
these rows, in prose either. Qualifying or calibrating it at another
allocation or on another image is a new dated registration, and this stage's
attempts stay in the data.

*The gate each measurement must pass.* A measurement is valid only if its job
settled without a confirmed preemption; its evidence is `RESULT_BOUND`; the
subject and the worker both exited 0; the worker recorded a row count, with no
row-count error, equal to the staged count; its replay evidence is
`COMPLETE`; it is graded `TIMING_VALID` (every observed shape's mean within
110 % of its deadline with fewer than 1 % overruns, and at least five resource
samples with fewer than 20 % at or above 90 % replay CPU); and its capacity
status is `CALIBRATED`. Any other measurement is not valid, and stays in
the data with its outcome.

*Retries and replacements.* Only a provider-confirmed Spot preemption (and,
in the qualification, an instrument refusal) is replaced: once, by an
identical attempt dispatched after its dispatch settles and before the next
step or block; a replacement that fails the same way is recorded and not
replaced. Nothing else is re-run. A failure, a timeout, unbound evidence and
every grade other than `TIMING_VALID` stand as the attempt's outcome and stay
in the data; no attempt is repeated to change a grade. Replacements count
against both of the stage's ceilings and are reserved under its terms like
every other dispatch.

*Exclusions.* A calibrated configuration with fewer than three valid
measurements after its replacements has no elapsed time published: its rows
stay in the data, and the release says which condition each one missed. This
applies to every tool, Swath included. Every completed ps3 attempt of the
screen records one 4xx answer and a request total one above its page-shape
count, which the release report leaves unexplained; each ps3 attempt here
reports its status classes, and if a reviewed investigation committed before
the release shows a protocol divergence that affects ps3's request pattern,
its rows are ineligible for comparison under Stage 1's fifth condition. Out of
scope, with the reason for each:

- **FourCast at width 64.** The screen's controls on the qualified build
  repeated `CAPACITY_FAILED` there for s7cmd (2,125 of 3,293 structure probes
  over their deadline) and rclone's walk, and left Swath's control ungraded on
  one resource sample, with no replay-CPU sample at or above 0.9
  ([record](../receipts/fourcast-screen-controls-20261217/RECORD.md)), so
  nothing shows an allocation delivering that fixture's deadlines at that
  width.
- **The flat fixture.** There a `delimiter=/` request that returns plain pages
  draws the 88 ms structure deadline, not the 122 ms worker-page deadline, so
  delimiter-paging modes are priced less per page than the others
  ([`instrument.md`](instrument.md#known-skews), "Priced by syntax").
- **Live S3.** A live-S3 row is never a measurement, and Stage 2 stays as
  written.
- **Width sweeps.** Five tools run at their documented defaults and Swath at
  the width its exception gives; a sweep is a tuning exploration this stage
  does not make for any tool.

*What will be published.* Publication is a separate release, decided after
the stage, from this stage's ledger. In it, elapsed-time figures and
comparisons are confined to configurations with three valid measurements,
and every attempt of the stage, with its raw wall-time fields, is kept. For
such a configuration the figures are its three elapsed times
(`outcome.wall_seconds`), their median and their range, with its subject CPU
seconds (user plus system) and peak RSS (`max_rss_kb`) from the same rows,
stated as synthetic elapsed time against the NARA fixture under this
treatment and allocation, never as speed against the bucket. Unequal products
are named beside any table: all five contract fields (s3p, s7cmd, Swath), and
fewer (DataChain without storage class, ps3 without ETag and storage class,
Daft with key and size only). Each configuration not qualified, not timeable,
or short of three valid measurements is listed with the reason. Two
configurations are said to differ only if their ranges do not overlap and
their medians differ by more than 10 % of the smaller; otherwise the stage did
not distinguish them. No best tool, no ordering by time, and no projection to
another fixture, width, box or to S3.

*What the stage cannot establish.*

- **One fixture.** NARA, one shape of many small directories, one latency
  treatment. Nothing carries to another shape or size.
- **Replay, not S3.** Fixed deadlines with no tail, no throttling and no rise
  under load ([`instrument.md`](instrument.md#known-skews)). NARA's
  worker-page deadline is 7 % below the 92.3 ms p50 of the serial control in
  [`instrument.md`](instrument.md#where-the-deadlines-come-from), which is
  recorded in the study's working notes, not as a committed receipt.
- **One attempt per side.** A qualification or calibration pair is one Spot
  VM against another. Spot hosts vary from VM to VM by an amount this study
  has not measured, so a pair can fail on host variance alone, and a passing
  pair does not show the candidate within 10 % of the control on every host;
  three measurements do not bound it either.
- **One allocation, one image.** Subject 8 vCPU, server 16 vCPU, on the build
  from `8506a81af0be`, for whichever configurations its pairs here qualify
  and calibrate, and for nothing else. A configuration not qualified or not
  timeable here may be either on another allocation or on another image;
  nothing here says which. The build is not the released image, and an
  outside reader cannot pull it.
- **Unequal products.** Three tools return all five contract fields; DataChain
  returns four (no storage class), ps3 three (no ETag, no storage class) and
  Daft two (key and size). Elapsed time includes each tool's own output work.
- **One configuration per tool.** Five tools at their documented defaults and
  Swath at width 16, narrower than its default of 64. The stage says nothing
  about any tool at a width or setting it did not run, Swath's default
  included.
- **The instrument's blind spots.** The grade reads the server's own work. It
  does not see the wait for an execution slot, XML rendering, sleep overshoot,
  the response write, transport, the client's side, bursts inside the
  ten-second CPU samples, or answers other than 5xx
  ([`instrument.md`](instrument.md#how-a-release-grades-the-delivered-treatment)).
  The paired control is one of the three things that page names for a claim
  that clients saw the deadlines; admission-headroom evidence and an
  independent client-side check (the probe, not yet qualified on the harness)
  are not part of this stage, so a calibrated row still does not show it.
- **Three measurements.** They describe; they estimate no variance and
  support no significance statement.
- **Cardinality only.** Counts are checked against the staged count; no
  listing is verified key by key.

*Disclosures that travel with the rows.* Varve maintains the study and builds
Swath; the configurations are chosen by this rule, not by the tools'
maintainers, and no tool's knobs were explored here; s7cmd passes a
15,000 ms connect timeout (the SDK's is 3.1 s) and gets a `nofile=1048576`
container limit no other subject gets
([its running page](../tools/s7cmd/docs/running.md)); Daft and DataChain run
through study-authored launchers; s3p's Node heap ceiling is fixed at 75 % of
the container by its adapter; Swath v0.6.0 caps a bounded range's structure
probe at two folder levels, a constant its source attributes to the FourCast
bucket, and no cell compensates for it ("Screening addenda and ceiling —
2026-12-16"); Swath runs at width 16, narrower than its default, by the
admission's exception; ps3 and s3p sign, and the release states which credential
version their rows received, or that it is not recorded; ps3's unexplained 4xx
answers; the server's fixture and the subject's output share one disk. None
of the six is an assisted mode.

*Ceilings.* The stage's own terms,
[`timed-nara-2026-12.terms.yaml`](../benchmark/plans/campaigns/timed-nara-2026-12.terms.yaml),
are the remainder of the 2026-12 campaign's, so its totals stay USD 25 and,
as raised here, 130 attempts. USD 25 less the screen campaign's settled
spend, USD 3.214477770898 over its 80 job records
([the live stage's record](../receipts/noaa-nws-fourcastnetgfs-pds-live-20261217/RECORD.md)),
is USD 21.785522229102, stated as USD 21.78; 130 less its 78 attempts is 52
attempts. Every reserve of the stage, replacements included, is taken under
these terms, against this stage's ledger and suite. A ceiling is a stop, not
a reserve for every future job: before each dispatch the reserve covers that
dispatch and every job outstanding, and a refused reserve stops the stage for
the owner's decision. The stage plans at most 37 attempts (1 + 6 + 6 + 6 +
18), or 38 with the fallback canary, which leaves 14 or 15 for replacements.
Each job renders a 3,005 s `maxRunDuration` and is reserved 3,605 s; at the
operator-supplied estimate of USD 1.445504 an hour for `n4-highcpu-64` (eight
times the listed `n4-highcpu-8` rate, not a quote,
[`spot-rates.yaml`](../benchmark/plans/spot-rates.yaml)) that is USD 1.4475 a
job, so at the start the largest dispatch that fits is 15 jobs. The
qualification's twelve fit while the stage's spend stays at or under USD 4.40,
and the control's six, or a measurement launch with five outstanding, at or
under USD 13.09.

Expected spend, from the screen's recorded durations: the campaign's spend
less its 78 attempts' recorded wall time priced at their machines' rates
leaves USD 0.78, about 212 s a job of provisioning, staging and readiness
(an overstatement, as the access-check jobs are in the spend). Each cell's
NARA screen wall in the table plus 212 s, at USD 1.445504 an hour, gives
USD 0.14 for the canary and USD 1.46 for each set of six, so USD 8.91 for the
stage, about USD 12.13 for the campaign. The screen ran on 2 subject vCPUs;
walls on 8 may be shorter. This is an expectation from durations, not a
reserve. Fully reserved, the other case: if the canary and all twelve
qualification jobs ran to their limits, the stage's spend would reach
USD 18.82, the control's dispatch would not fit, and the stage would stop
there for the owner, its spend about that plus any provisioning beyond the
allowance.

*Spend, labelled — 2026-12-17.* Every spend figure for the 2026-12 campaign
and its stages, settled or expected, is estimated compute spend: provider job
durations priced at the operator-supplied rates in
[`spot-rates.yaml`](../benchmark/plans/spot-rates.yaml), which that file
records as estimates not verified against a price list; no committed record
confirms them against provider billing.

**The timed NARA stage: the documented default where the exception
substituted — 2026-12-17.** An addendum to the stage above, registered before
any attempt of it. Three facts about when and why, stated plainly. It is
added after the stage's calibration data existed
(the calibration record, `receipts/nara-timed-calibration-20261217/`),
and before any measurement and before any attempt of this configuration at
this allocation. It concerns Swath, the tool Varve builds. And it was prompted
by the owner's objection: the admission's exception moved Swath from its
documented default to a narrower width because the instrument cannot grade a
run shorter than about 50 s. At width 16 the run is close to its request
arithmetic (13,801 worker pages × 86 ms ÷ 16 = 74.2 s on the screen's
counts), while every other tool runs at its own default, so the stage's table
says nothing about that tool as shipped. Nothing here changes the stage: its
admission, its cells, its measurement plan, its blocks and its comparison
stay as registered above.

*Correction, 2026-12-17.* The paragraph above says this addendum was added
before any measurement. It was not. The stage's measurement block 1 was
launched from 15:50:32 UTC and had settled by 16:05:10 UTC; the addendum landed
on `main` at 16:06:34 UTC (commit `cca605c`); its own first attempt, the first
default-width candidate, was launched at 16:07:21 UTC (the
[measurement record](../receipts/nara-timed-measurement-20261217/RECORD.md),
"Order, as dispatched"). So it was registered after one of the stage's three
measurement blocks had run and before any attempt of its own configuration.
It concerns Swath, the tool Varve builds. The measurement plan is
byte-identical before and after it.

*Rule.* Any tool whose configuration in the timed stage was substituted by
the too-few-samples exception also runs its documented-default
configuration, at the stage's allocation, image set and fixture, as
diagnostic rows reported separately: three attempts at the candidate
allocation, one per measurement block, each on a fresh VM, and one attempt
against the calibration's 48 vCPU control server. Of the stage's six tools
only Swath was substituted (the admission table above: Swath `list-tsv` at
width 16 for its default, `--workers 64`), so the rule adds one
configuration, Swath `list-tsv` at width 64, and nothing else.

*What these rows are and are not.* `purpose: diagnostic` under
`capacity_status: uncalibrated`, so published as `diagnostic`
([`publishing.md`](../benchmark/docs/publishing.md#publication-status)). They
are expected to be graded `INSUFFICIENT_EVIDENCE` for too few resource
samples: the NARA screen's width-64 attempt (`swath.8e11eb1e0c13.s1`) ran
30.1 s with fewer than five. They are not measurement rows, take no place in
the stage's elapsed-time comparison, and no rate or ranking is derived from
them. The build is used here beyond its qualification: no qualification pair
is run for this cell. Too few resource samples are expected on both sides, so
the pair is deliberately omitted, and every one of these attempts stays
diagnostic whatever grade the gate assigns it; the screen controls (above)
ran the build beyond its qualification for diagnostics in the same way.

*What is recorded for each attempt.* Completion: provider state, subject and
worker exits, evidence binding and replay evidence state. The row count,
against the staged 13,540,310. Requests by shape. The per-shape figures the
gate computes whether or not the attempt can be graded: the gate reads every
shape's meters before it counts the resource samples, and an attempt refused
only for too few samples keeps them in its grading detail
(`replay_timing_detail` in a receipt's `grading.json`; harness source,
`benchmark/src/benchmark/replay.py`, `replay_timing_assessment`). For each
observed shape these are its deadline (`requested_ms`), `requests`,
`request_mean_ms`, `mean_ratio` (the mean over the deadline), `overruns` and
`overrun_fraction`; with them, the resource samples taken, how many were at
or above 0.9 replay CPU, and that fraction. What an ungraded attempt does not
have is the grade those figures would feed: the gate assigns no
`TIMING_VALID`, `PRESSURE_DEGRADED` or `CAPACITY_FAILED`, and none is
inferred from the figures. A public row carries the requests by shape
(`replay.requests_by_shape`) but not the other per-shape figures, which the
stage's receipt records. Subject CPU seconds (user plus system), peak RSS
(`max_rss_kb`), and `wall_seconds` as a property of the attempt, which every
run record carries. And, descriptively, for each of the three candidate
attempts, its figure less the control attempt's: the row count, the requests
by shape, the per-shape figures, subject CPU seconds and peak RSS, with no
band applied and no verdict. `wall_seconds` is excluded from these
differences: it stays a raw field of each attempt, and no elapsed-time
difference is computed for this configuration.

*How they run.* Plans
[`default-width-candidate/`](../benchmark/plans/campaigns/nara-replay/timed-20261217/default-width-candidate/nara-1950-census.yaml)
and
[`default-width-control/`](../benchmark/plans/campaigns/nara-replay/timed-20261217/default-width-control/nara-1950-census.yaml),
identical to `calibration-candidate/` and `calibration-control/` except that
their one case is Swath at width 64. The candidate plan's attempt runs once
after each measurement block and its replacements have settled, before the
next block starts: its own launch, with `--repeat` after the first. The
control plan's attempt runs in the same sitting as the third, after it. A
provider-confirmed Spot preemption gets one identical replacement, before
the next block; nothing else is re-run. The attempts run in the stage's
ledger under its terms: four attempts, so 41 of the stage's 52 with the 19
used and the 18 measurements planned, which leaves 11 for replacements; each
job is reserved like every other (USD 1.4475), and a refused reserve stops
the stage as it does for any dispatch. Expected spend, by the stage's method
(the screen attempt's 30.1 s plus 212 s at USD 1.445504 an hour): about
USD 0.10 an attempt, USD 0.39 for the four.

*What would make such a run measurable.* Open instrument work, not a
promise. A shorter resource-sampling interval would give a 30 s run its five
samples, but it changes the instrument and would need qualifying as an
instrument change. Or a fixture on which the same configuration's run lasts
minutes would be gradable at the present interval, on that fixture only.

**A timed stage on the blockchain fixture — 2026-12-17.** Registered before
any of its attempts, after the timed NARA stage's measurements (the
[measurement record](../receipts/nara-timed-measurement-20261217/RECORD.md)). It runs the
NARA stage's protocol on the 143,008,674-key fixture
(`aws-public-blockchain`, SeekParquet `seekparquet-c4a42eb4e7fb`), where a
fast tool's run lasts long enough for the instrument to grade it at its
documented default. Where this paragraph says nothing, "A timed comparative
stage on NARA — 2026-12-17" above governs as written, by reference: the
calibration rule and its ±10 % band, the measurement gate, three blocks and
the shuffle call, one launch per cell, retries and replacements, exclusions
(three valid measurements of three), what will be published, what the stage
cannot establish and the disclosures. It enters no eligibility, changes no
selection and reclassifies no row of either earlier stage. Its plans are in
[`aws-public-blockchain-replay/timed-20261217/`](../benchmark/plans/campaigns/aws-public-blockchain-replay/timed-20261217/calibration-candidate/aws-public-blockchain.yaml):
`calibration-candidate/` and `calibration-control/`, whose headers carry the
figures below. As in the NARA stage, the measurement plan does not exist
until the calibration record is committed, and is then written from this
paragraph in the same change.

*Who advances.* The tools of the two configurations with the lowest median
elapsed time among the NARA stage's configurations with three valid
measurements. The rule is applied to data that already exists, so its
outcome was known when it was written: DataChain (median 59.630262 s) and
Swath `list-tsv` at width 16 (78.153866 s). Varve maintains this
study and builds Swath. The rule was written with the NARA stage's results
known, so the two tools were chosen by a rule adopted with its outcome in
view: it was prospective for this stage's blockchain attempts only (wording
corrected 2026-12-17; it said the rule, not a choice, put Swath here). Only two,
for cost. The only attempts on this fixture by the next two by the same
rule, s3p and s7cmd,
are the post-selection diagnostic's (`s3p.38cc6330df3c.s1`, 5,600.8 s;
`s7cmd.66ceb4eaabe2.s1`, 7,294.8 s; each `wall_seconds` a property of its
attempt, on `n4-highcpu-8` with a 2 vCPU subject,
[record](../receipts/aws-public-blockchain-post-selection-diagnostic-20261217/RECORD.md)).
Used only to size a budget: at those durations each of a tool's five
attempts here would cost about USD 2.9 (s3p) or USD 3.6 (s7cmd) with the
overhead below, USD 14.6 or 18.0 for the protocol, more than the campaign has
left for either alone. They are not measured here, and nothing is inferred
about them, or about any tool not run, at this allocation.

*Configuration.* Each advancing tool at its documented default (the
selection record, "Second preference: the documented default width"):
DataChain `list-storage-tsv` with `range_listing` on, as in the NARA stage,
and Swath `list-tsv` at width 64 (`--workers 64`). The NARA stage's
too-few-samples exception is carried over unchanged, and it is evaluated on
this fixture only: the NARA trigger (Swath's NARA screen attempt at width
64) does not carry over. On this fixture there is no screen attempt to read,
and any trigger here would be this stage's own data, after which the NARA
stage forbids substitution. So Swath runs width
64 and no other width: if its candidate attempt is graded
`INSUFFICIENT_EVIDENCE` for too few resource samples, Swath is not timeable
at this allocation for lack of samples, and its attempts are reported apart
as diagnostics, as the NARA stage's default-width addendum reports such
rows. An estimate, not a reading: Swath at width 64 needs at least 143,009
full pages (143,008,674 keys at 1,000 a page), whose 94 ms deadline at 64 in
flight is an arithmetic floor of 143,009 × 94 ms ÷ 64 = 210.0 s, about 21
ten-second samples where the gate needs five; on NARA its width-64 runs
took about 1.5 times their floor (26.5–27.0 s against 18.2 s), which would
put it near 310 s here. DataChain's NARA median scaled by the key ratio
(10.56) is about 630 s, also an estimate.

*Staged counts.* Swath 143,008,674, the manifest's total. DataChain
143,008,665: it produces no row for a key ending in `/`
([its mechanism page](../tools/datachain/docs/mechanism.md), claim
`drops-slash-keys`), as its NARA count of 13,540,306 of 13,540,310 showed,
and the fixture holds nine such keys and none starting with `/` (the
fixture audit,
[`post-selection-diagnostic/README.md`](../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/README.md),
"Checks"). Rule 1's "the staged count" means these per-tool counts in every
reading of this stage, its calibration pairs and the measurement plan
included, which states them.

*Instrument.* The released Swath v0.6.0 replay image
(`ghcr.io/varveio/swath-replay@sha256:47009ce38b4e…`), not the build from
`8506a81af0be` the NARA stage used, and no qualification pair. The reason is
the budget: a build is relied on only after a paired qualification for each
cell, two attempts a tool, so the build's protocol for two tools is twelve
attempts (the v0.6.0 side, the build's side doubling as the calibration
candidate, the control and three measurements, for each), more than the
eleven the campaign has left before any replacement. v0.6.0 is the image the
study relies on and needs no pair
([`instrument.md`](instrument.md#two-servers-two-eras), "What is and is not
qualified"). What
the evidence on main shows, and does not. No v0.6.0 server has served this
fixture: its only records on any Go server are the post-selection
diagnostic's two attempts on the build, both `TIMING_VALID` on a 4 vCPU
server. At this stage's candidate allocation on NARA, v0.6.0 graded every
cell of the NARA stage `TIMING_VALID`, DataChain and Swath (at width 16)
included, and s7cmd's 475 structure probes with none over their deadline
([qualification record](../receipts/nara-timed-qualification-20261217/RECORD.md));
on the smaller server of the build's qualification, v0.6.0's structure
probes were slower than the build's (means of 28.23 ms and 9.00 ms against a
50 ms deadline for the same cell,
[record](../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md)).
So whether v0.6.0 delivers this fixture's deadlines to these two
configurations is not known before the stage, and each cell's grade decides
it: a cell whose candidate or control is not graded `TIMING_VALID` is not
timeable here, as in the NARA stage. The rows of this stage and the NARA
stage's are on different images and fixtures and are not compared with each
other. The fixture, deadlines (94 / 46 / 55 ms, scale 1.0, no jitter;
cross-checked for the worker page only, by the median of three serial
controls, [`instrument.md`](instrument.md#where-the-deadlines-come-from))
and server settings are the post-selection diagnostic's, which are the NARA
stage's.

*Box, allocation and memory.* As in the NARA stage: Spot `n4-highcpu-64`;
subject 8 vCPU with a 16 GiB ceiling; candidate server 16 vCPU / 32 GiB on
cpus 0-7,32-39 with the subject on 8-11,40-43; control server 48 vCPU /
96 GiB on 0-23,32-55 with the subject on 24-27,56-59. Memory, from the
records and with what they do not show:

- **Server.** On this fixture the build's server peaked at 1,167,101,952 and
  1,208,131,584 bytes of a 4 GiB limit, with no OOM kill, its list index
  1,173,440 bytes (post-selection record). That was the build; v0.6.0's
  memory on this fixture is not recorded. The candidate's 32 GiB is 28 times
  the larger peak. This stage does not opt in to host evidence
  (`submit --replay-host-cgroup-mount`, which mounts the host's cgroup tree
  in the subject container), so the NARA stage's subject environment is
  kept. A server restart that the evidence checks detect refuses the
  evidence; they cannot tell apart two starts less than a second apart
  unless a later scrape shows a meter falling
  ([`instrument.md`](instrument.md#how-a-release-grades-the-delivered-treatment)).
- **Subject.** DataChain's NARA peak RSS was 141,564 to 148,736 KiB and
  Swath's 2,147,188 to 2,277,376 KiB
  ([measurement record](../receipts/nara-timed-measurement-20261217/RECORD.md)).
  Swath's default reorder budget is a sixteenth of the least of the
  physical memory, cgroup limit and `GOMEMLIMIT` it detects, clamped to at
  most 1 GiB; it is an admission threshold rather than a resident cap
  (`tools/swath/data/claims.json`, claim `sort-buffer-default`, a source
  reading). Neither tool's memory at ten times the keys has been observed.
  On this fixture the post-selection subjects' cgroups reached their 8 GiB
  ceilings with small RSS and no OOM; its record names page cache from
  writing their listings as the likely remainder, which the records do not
  break down further. An OOM kill fails that attempt; nothing is changed for
  it.
- **Disk.** The 100 GB boot disk every stage renders holds the staged
  fixture (3,181,639,219 bytes of parts, its audit) and the product; the
  post-selection products were about 4.3 GB gzipped. What DataChain keeps on
  disk while listing this many keys is not recorded.

*Limits.* Swath 1,800 s, about 5.8 times its estimate (rendered
`maxRunDuration` 3,005 s); DataChain 3,000 s, about 4.8 times its estimate
(rendered 4,205 s). Each bounds a runaway run's task: at most its
`maxRunDuration`, USD 1.21 and USD 1.69 of task time. That excludes queueing
and Spot provisioning before the task starts, which `maxRunDuration` does not
bound, so a job can outlast its reserve; each job is still reserved in full
(below), the USD ceiling constrains dispatch, not the final account, and any
overrun is reported with the stage's spend (the campaign's accounting rule,
"Calibration is unchanged" above). A product this size is gzipped by the
worker after the subject exits, and on this fixture the post-selection
attempts settled 1,494 and 1,603 s after their subjects finished (receipt
timestamps, which include the operator's polling, so an overstatement). A
subject still running late in its limit can therefore reach its job's provider
deadline before its evidence binds. Either way, an attempt whose subject hits
its limit or whose job reaches its provider deadline is recorded as not
completing within the limit.

*Order.* Each step in its own sitting, each dispatched only after the one
before has settled and its reading is recorded:

1. **Candidates, which are the canaries.** One attempt per tool, one
   dispatch, `calibration-candidate/`: the stage's first attempt of each
   tool on this fixture, and the candidate side of its calibration pair. A
   tool whose candidate does not complete within its limit is recorded as
   not completing within the limit, leaves the stage, and the stage
   proceeds with the other. A provider-confirmed Spot preemption gets one
   identical replacement. If both fail the same way for a reason outside
   either tool (the server does not start, the fixture or an image does
   not resolve, the evidence does not bind), the stage stops for the owner.
2. **Control.** One attempt per tool whose candidate met rule 1's conditions
   and was graded `TIMING_VALID` (no other pair can pass), one dispatch,
   `calibration-control/` with `--case`. The pair is read as in the NARA
   stage (*Order*, step 3).
3. **The calibration record and the measurement plan**, committed together
   through review, as in the NARA stage (steps 4 and 5): the plan is
   `calibration-candidate/` with `purpose: measurement` under
   `capacity_status: calibrated`, a case for each tool whose pair passed and
   the other in `exclude`, citing the record. If no pair passed, the stage
   ends here.
4. **Measurement.** Three blocks as in the NARA stage (step 6), with its
   seeds and its call over this stage's calibrated tools in the canonical
   order datachain, swath. If both are calibrated, the orders are:

   | block | seed | order |
   | --- | --- | --- |
   | 1 | 2026121701 | swath, datachain |
   | 2 | 2026121702 | swath, datachain |
   | 3 | 2026121703 | datachain, swath |

   Before a block's first launch, the operator takes the whole block's
   reserve as a preflight: both launches, the second with the first
   outstanding. The block is dispatched only if both fit; a refused
   preflight stops the stage for the owner with no launch of that block, so
   no block is dispatched in part.

*Ledger and terms.* A ledger of its own: a new state directory and suite
label, so a later release can export this stage's attempts and nothing of
the others', with its reserves counting only its own attempts. Its terms,
[`timed-blockchain-2026-12.terms.yaml`](../benchmark/plans/campaigns/timed-blockchain-2026-12.terms.yaml),
are what the campaign has left, so its totals stay USD 25 and 130 attempts.
Money: USD 25 less the screen campaign's settled USD 3.214477770898 and the
timed NARA stage's settled USD 8.91 (the operator's reading of that stage's
ledger, as its
[measurement record](../receipts/nara-timed-measurement-20261217/RECORD.md)
states it) is USD 12.875522229102, stated as
USD 12.87. Attempts: 130 less 78 and 41 is 11. Every reserve of the stage,
replacements included, is taken under these terms, and a refused reserve
stops the stage for the owner. The stage plans ten attempts (2 + 2 + 6),
which leaves one for a replacement. At the NARA stage's estimate of
USD 1.445504 an hour for `n4-highcpu-64`
([`spot-rates.yaml`](../benchmark/plans/spot-rates.yaml)), Swath's job is
reserved 3,605 s (USD 1.4475) and DataChain's 4,805 s (USD 1.9293). A
two-job dispatch, one of each, fits while the stage's spend is at or under
USD 9.49. Expected spend, from estimates: each job's subject estimate above,
plus 1,657 s of overhead (the post-selection attempts' mean of 108 s from
record to subject start and 1,549 s from subject finish to settling, the
latter an overstatement), about USD 8.5 for the ten. That is close to the
ceiling: if the post-subject work runs as long as the estimate assumes and
the subjects run well past their estimates, the third block's preflight can
be refused. If so, the stage stops there for the owner, and nothing from it
is published as a measurement for either tool: a tool's elapsed times are
published only if it has three valid measurements.

*Closed — 2026-12-17.* The stage was closed on 2026-12-17 after the first of
its three measurement blocks, by the owner's decision and not for any
failure: blocks 2 and 3 were not dispatched. Each tool has one valid
measurement, so under this section's rule no elapsed-time result and no
median is published for either tool. The six attempts (two candidates, two
controls, two measurements) remain as records
([calibration](../receipts/blockchain-timed-calibration-20261217/RECORD.md),
[measurement](../receipts/blockchain-timed-measurement-20261217/RECORD.md)).
The stage's spend, USD 5.95 over those six jobs by the operator's reading
of its ledger, is estimated compute spend at the listed, unconfirmed
`n4-highcpu-64` rate (*Spend, labelled*, above).

**A scale extension: four single diagnostics — 2026-12-17.** Registered
before any of its attempts. Four cells, one scheduled attempt each, on Spot,
each on a fresh VM; every attempt is a diagnostic on an uncalibrated replay
allocation. The stage changes no prior eligibility, qualification,
calibration or selection, and reclassifies no row of an earlier stage. Its
plans fix, before dispatch, each cell's configuration, expected count,
exclusions, allocation, treatment and limit:
[`nbm-replay/scale-extension-20261217/`](../benchmark/plans/campaigns/nbm-replay/scale-extension-20261217/noaa-nbm-grib2-pds.yaml)
(three cells) and
[`aws-public-blockchain-replay/scale-extension-20261217/`](../benchmark/plans/campaigns/aws-public-blockchain-replay/scale-extension-20261217/aws-public-blockchain.yaml)
(one), whose headers give the source of every figure below. Varve maintains
this study and builds Swath, one of the four tools.

*Why these cells.* NBM (`noaa-nbm-grib2-pds`, 66,405,936 keys) is one of the
two fixtures of the 2026-09 release with no 2026-12 attempt (the other,
`idc-open-data`, ran Swath alone in that release and is not revisited here),
and that release recorded failures on it: all four s7cmd arms exited 1 with no count, and two
s3-fast-list arms and an s5cmd arm ended without one
([its rows](../results/2026-09-scale-diagnostics/attempts.jsonl)). rclone's walk completed the blockchain
fixture in that release (`rclone.6319ec57665d.s1`) and has no 2026-12 attempt
there.

| # | fixture | tool and configuration | limit | expected rows |
| --- | --- | --- | ---: | ---: |
| 1 | NBM | Swath `list-tsv`, width 64 | 1,800 s | 66,405,936 |
| 2 | NBM | DataChain `list-storage-tsv`, `range_listing` on | 1,800 s | 66,405,936 |
| 3 | NBM | s7cmd `recursive-tsv-nosort`, width 64, depth 2 | 7,200 s | 66,405,936 |
| 4 | blockchain | rclone `recursive-walk`, width 64 | 3,000 s | 143,008,665 |

Cells 1 to 3 are each tool's documented default. rclone's width 64 is not
its documented default, which is 8 (`--checkers`): it is the width of the
2026-09 release's completed row on this fixture and one of the two widths the
2026-12 screen ran. The NBM fixture holds no key ending in or starting with
`/` (its [audit](../benchmark/plans/campaigns/nbm-replay/go-screen/README.md)),
so each NBM cell expects the staged parts' rows. rclone's walk runs
`lsjson --files-only`, which leaves out a zero-byte key ending in `/` (a
source reading, recorded in the NARA rung's plan header, and the count its
NARA width-64 walk returned); the blockchain fixture holds nine, so it
expects the manifest's 143,008,674 less nine. The limits are allowances, not
estimates. The s7cmd cell replaces the NBM s7cmd revisit of the 2026-12-16
addenda change, which the screen's report lists as not run: that plan was
never dispatched and keeps its bytes, and the tagged release is not edited.

*Instrument and allocation.* The released Swath v0.6.0 replay image, each
fixture's existing deadlines (NBM 87 / 37 / 51 ms, blockchain 94 / 46 /
55 ms, scale 1.0, no jitter), the capsules pinned at registration, and the
blockchain timed stage's candidate allocation: `n4-highcpu-64`, server
16 vCPU / 32 GiB on cpus 0-7,32-39, subject 8 vCPU with a 16 GiB ceiling on
8-11,40-43. The NBM unknown: the fixture is the 2026-09 release's Java-era
Parquet, which the Go server reads through its legacy reader without the
listing index, and no committed attempt has served it on a Go server, under
load or otherwise. An instrument failure there (staging, the fixture check,
server readiness, refused evidence) is recorded as the instrument's, not the
tool's.

*Kept and reported.* Every attempt is retained, failures included. Nothing
is replaced automatically: a preempted attempt, or one whose evidence does
not bind to its result, is recorded as unresolved and not re-run. For each
attempt: whether it completed, its row count against the expected count,
requests by shape, subject CPU seconds, peak RSS, its timing grade, and its
raw subject wall time under the named treatment (image, fixture, deadlines,
allocation). Nothing here is a ranking, a scaling law, a comparison of
elapsed times, or a statement about live-S3 performance.

*Ledger, terms and order.* A ledger of its own, with the suite label
`scale-extension-2026-12`, under
[`scale-extension-2026-12.terms.yaml`](../benchmark/plans/campaigns/scale-extension-2026-12.terms.yaml),
the campaign's remainder: USD 25 less the settled USD 3.214477770898
(screen), USD 8.91 (timed NARA) and USD 5.95 (blockchain timed), each the
operator's reading as its record states it, is USD 6.925522229102, stated as
USD 6.92; 130 less 78, 41 and 6 is 5 attempts. The three NBM attempts go
first, in one dispatch. At the listed `n4-highcpu-64` rate, the reserve
calculator (rendered `maxRunDuration` plus the ten-minute allowance) reserves
3,605 s for Swath and for DataChain (USD 1.4475 each) and 9,005 s for s7cmd
(USD 3.6158), USD 6.5108 in all, which fits. After they settle, the stage's
spend is read and rclone's job, reserved 4,805 s (USD 1.9293), is dispatched
only if its reserve fits, that is while the stage's spend is at or under
USD 4.99. A refused reserve means that cell is not run, and the record says
so. The stage uses at most four of its five attempts.

**A live scale stage: five single runs of Swath on live S3 — 2026-12-18.**
Registered before any of its attempts, with the owner's approval of
2026-12-18. One tool, Swath v0.6.0 (the `swath` capsule), lists each of the
five public buckets of the 2026-09-03 series, from about 960 million to
10.29 billion returned keys, once each, on live S3, unsigned. No other tool
runs in this stage, and no other tool ran on live S3 in the 2026-09 release
either. Varve maintains this study
and builds Swath. The stage changes no earlier eligibility, qualification,
calibration or selection, and reclassifies no earlier row. Its plans fix
each run's bucket, region, configuration, exclusions, box and limit:
[`swath-live-scale-20261218/`](../benchmark/plans/campaigns/swath-live-scale-20261218/janelia-cosem-datasets.yaml).

| # | bucket | region | limit | rendered `maxRunDuration` | reserved | USD |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 1 | `janelia-cosem-datasets` | us-east-1 | 1,800 s | 2,405 s | 3,005 s | 1.2066 |
| 2 | `sentinel-cogs` | us-west-2 | 1,800 s | 2,405 s | 3,005 s | 1.2066 |
| 3 | `its-live-data` | us-west-2 | 2,400 s | 3,005 s | 3,605 s | 1.4475 |
| 4 | `usgs-lidar-public` | us-west-2 | 2,400 s | 3,005 s | 3,605 s | 1.4475 |
| 5 | `elevation-tiles-prod` | us-east-1 | 9,000 s | 9,605 s | 10,205 s | 4.0976 |

*Configuration.* Every run is `list-dataset` (a sorted Parquet dataset,
`-o <dir>`) at `--workers 2048`, purpose diagnostic, one attempt. Both come
from Swath's own published billion-key configuration: its documentation at
tag v0.6.0, `docs/measurements/listing-runs.md`, "Sentinel COGs,
2026-11-17" (the 64-vCPU runs at 2,048 workers), and
`docs/guide/known-limits.md`, "You need to estimate a multi-billion-object
run". Those published runs were made with Swath 0.4.0, not the 0.6.0 this
stage runs. 2,048 is not Swath's default width, which is 64 (the capsule's
`tools/swath/adapter/command.py`); it is tuning, disclosed wherever these rows
appear.

*The output, a disclosure.* The maintainer chose sorted Parquet knowing that
Swath's own published measurements record its compressed text output as
slower at this size: the same page records `sentinel-cogs` at 621 s to a zstd
TSV file and 238 s to a sorted Parquet dataset on one 64-vCPU host, and
states that the TSV file is written by one ordered stream
([varveio/swath#633](https://github.com/varveio/swath/issues/633)). Those
figures are the project's, from Swath 0.4.0, and are not this study's
observations. The five 2026-09-03 runs summarised in
[`results-2026-09.md`](results-2026-09.md) used the Java Swath 0.3.2 and
wrote compressed TSV with 32 writer lanes; the 2026-09 release also recorded
sorted Parquet on two of these buckets, `janelia-cosem-datasets` and
`sentinel-cogs`, on 16- and 32-vCPU hosts. This stage uses the Go Swath and
sorted Parquet. No 2026-09 row is comparable with this stage.

*Box and disk.* Each run uses that series' machine type, `n4-highcpu-64`,
provisioned here as Spot (the 2026-09 report describes Standard N4 VMs): all
64 vCPUs and 128 GiB to the subject, a fresh VM each time, no replay server. The
disk is a submit setting, not plan content: every run is submitted with
`--boot-disk-gb 1500`, recorded in the row's `executor_env` and outside case
identity. The arithmetic: Swath's published 64-vCPU sorted run peaked at
65.2 GB of disk (32.5 GB of spill) for 1,091,787,122 keys, about 60 GB per
billion keys. At that rate `elevation-tiles-prod`, about 10.29 billion keys
in 2026-09, peaks near 615 GB, about 306 GB of it spill. Swath's automatic
spill cap is a share of the spill filesystem's free space at the start (the
capsule's claim `spill-cap-default`; the capsule's local observation recorded
half), so the spill alone needs about 615 GB free. 1,500 GB, the disk of
Swath's own 64-vCPU runs, leaves about 2.4 times the projected peak. All five
runs use the same disk, so the free-space-derived cap is set alike.

*Limits.* Each limit is an allowance, not an estimate, from Swath's published
238 s for 1,091,787,122 keys, about 218 s per billion, scaled linearly to the
bucket's 2026-09 count: 209 s, 233 s, 418 s, 425 s and 2,244 s. The limits
are 8.6, 7.7, 5.7, 5.6 and 4.0 times those figures. The ten-billion bucket's
Go figure is unknown, and its 2026-09 Java run took 1,124.7 s to compressed
TSV (used only to size this limit). The rendered `maxRunDuration` adds the
harness's 605 s, which also covers the worker's count after the subject
exits.

*Precondition.* The stage runs only on a `swath` capsule revision whose count
of a dataset is its parts' row total, checked against the manifest and the
run report
([varveio/s3-listing-study#109](https://github.com/varveio/s3-listing-study/pull/109)).
The capsule's earlier count decoded and validated every row in Python after
the tool had exited, about 2.4 hours per billion rows on this machine family
(a measurement on a synthetic part, recorded in that pull request). It would
outlast every run's `maxRunDuration`, and the job would end with no result.

*Products and counts.* Products are not retained: no run is submitted with
`--retain-products`, and only `result.json`, the logs and Swath's run report
leave the box. A public bucket that keeps changing has no reference count, so
each count is what the run returned, as in the 2026-09 release, and no row
count is compared with another.

*Kept and reported.* Every attempt is retained, failures included. For each
run: whether it completed, its exit, its row count, its elapsed time as a
recorded field, peak RSS and subject CPU seconds.

*What the stage may be read to say.* Each run is a single observation of one
tool on one bucket at one time. Its release reports it as the 2026-09 release
reported its live Swath rows
([`results-2026-09.md`](results-2026-09.md)): the row count the run returned
(no reference count exists for a public bucket that keeps changing), its
elapsed time from process start to exit, its peak memory, and the rate that
follows from the count and the time. No other tool runs in this stage, so it
ranks nothing, and no run is compared with a 2026-09 row, which used another
implementation and another output. These are single runs: a time is a fact
about that run on that day, not an estimate of what another run would take.
The release's claim ceiling (`benchmark/docs/publishing.md`, "The claim
ceiling") is the 2026-09 release's, key for key: `calibrated_replay_benchmark`,
`live_s3_performance` and `universal_tool_ranking` false, and
`controlled_replay_diagnostics` false here, where 2026-09 set it true because
that release also held replay rows and this one holds none. Like 2026-09, it
does not state `wall_time_comparison`; a key a release does not state claims
nothing, and only an explicit false strips the rate from its rows, so each row
carries its derived rate.

*Ledger, terms, order and the stop rule.* A ledger of its own, with the suite
label `swath-live-scale-2026-12`, under
[`swath-live-scale-2026-12.terms.yaml`](../benchmark/plans/campaigns/swath-live-scale-2026-12.terms.yaml):
USD 20 and 5 attempts, a ceiling separate from the 2026-12 campaign's USD 25
and 130 attempts, which are unchanged. Runs are dispatched one at a time in
the table's order, smallest bucket first, each after the one before has
settled. The rate is the `n4-highcpu-64` entry of
[`spot-rates.yaml`](../benchmark/plans/spot-rates.yaml), an operator-supplied
us-east1 Spot estimate not yet confirmed against a price list. At that rate
the reserve calculator (rendered `maxRunDuration` plus the ten-minute
allowance) reserves USD 9.4058 for all five from nothing, which fits; the
last run's reservation fits at USD 15.90 of prior spend and fails at
USD 15.91. The calculator's exact comparison, not these rounded figures,
governs each dispatch. Disk charges are excluded: the reserve prices the
machine only, and the 1,500 GB disk is not priced.

The stage continues to the next bucket only after the run before it has
settled with provider success and no preemption, a bound result, subject and
worker exit 0, and a row count. Anything else ends the stage, and the record
says why: a failed or timed-out run, a result that is not bound, a refused
reserve (the stage's settled spend plus the next run's reservation would pass
USD 20), or a confirmed Spot preemption. A preemption ends the stage even if
a bound result survives; that run is recorded as unresolved infrastructure,
not as the tool's result. Nothing is replaced and no later bucket is
dispatched: the stage has five attempts and no more. It is exempt from the
2026-12 live stage's product retention (no run here retains its product) and
from the one replacement a diagnostic is allowed after a confirmed
preemption.

### Stage 2 — focused real-S3 validation

After replay identifies the strongest configuration or small candidate set for
a tool, those finalists run against real S3. These runs are deliberately few,
use fresh VMs and the public child-process wall-clock boundary, and execute one
subject at a time. Submission staggering alone is not isolation because Batch
startup time is uncontrolled; the next validation run starts only after the
previous subject has stopped driving the bucket.

At minimum, validate the selected configuration. When replay chose between
nearby configurations or candidates and the study intends to rely on that
choice, carry the closest contender or boundary candidate into the same S3
validation set. A winner-only S3 run establishes that the winner operates on
S3; it does not establish that replay selected the right winner.

Real-S3 validation answers whether the selected configurations and the
directional conclusions from replay survive the live service's latency,
throttling, retry, and ambient-load behavior. It does not retroactively turn
excluded candidates' replay numbers into S3 measurements. The receipt identifies
the live snapshot window and any observable throttling; correctness verification
remains mandatory.

If replay and real S3 disagree materially, the S3 observation governs every
claim about S3. The result is not averaged into a composite score: freeze the
discrepancy, expand the validation set enough to distinguish variance from a
systematic mismatch, and either revise the selected configuration or narrow the
replay claim before publication.

### Stage 3 — failure and congestion behavior

Retry depth, congestion control, recovery, interruption, and malformed-response
handling are separate workloads. Run them deterministically against the replay
fault injector for finalists, with targeted real-S3 observations only where the
service can be exercised safely and the behavior is observable. Do not fold
failure survival into the clean-throughput number or treat a non-throttling
replay winner as automatically best under S3 congestion.

The replay endpoint's limited surface remains a study limitation. The committed
compatibility receipt records which subjects can use it today; a subject that
requires unsupported `ListObjects` v1 or off-protocol calls cannot be silently
treated as a performance loser. The inherited conformance questions in
[`open-questions.md`](open-questions.md) §6 remain the checklist for protocol
risks.

## Run records (receipts)

Every run-dependent observation promoted to `confirmed` needs a committed receipt containing:
exact invocation, tool version/build, declared machine type and resources (arch,
cores, RAM, region), bucket
identity and measured shape, raw output or a pointer to it, exit code, wall-clock,
peak RSS, API call count where obtainable, and the date.

A receipt is the detailed run record, not just a summary. It gives someone else
what they need to rebuild the run.

## Execution order

1. Build and validate the benchmark toolbox and measurement worker once.
2. At smoke scale, work per tool: read its docs and source, select or build its
   pinned image, then execute every supported listing mode. Reading and smoke
   necessarily interleave within a tool because its invocation cannot be
   designed responsibly before its interface is understood.
3. Reconcile the inherited notes against that source-first work and the exact
   receipts. Groundwork ends here and produces no comparative number.
4. Before comparative work, settle the roster and output-work decisions, select
   the benchmark buckets, and record their shapes independently before any
   subject touches them.
5. **Qualify replay before measuring it.** A diagnostic canary first shows that
   the endpoint, backend binding, campaign configuration, runner, and reporter
   work together without producing a comparison. That diagnostic
   capacity canary receives a committed receipt before its plan is marked
   `calibrated` and measurement spending begins. Since 2026-12-16 an
   uncalibrated functional screen may run before it.
6. Run the replay screening and configuration sweeps under their predeclared
   advancement rules: since 2026-12-16 the functional screen first, then
   calibration of the selected configurations, then their replay measurements.
   Freeze the finalists before looking at the S3 validation results.
7. Run the small real-S3 validation set one subject at a time, each settled
   before the next is dispatched (2026-12-16). Include a nearby
   contender wherever the study needs to validate replay's selection rather
   than merely the selected configuration's ability to run on S3. Reconcile
   material disagreements before publishing a conclusion about S3.
8. Run limits, congestion, and interruption scenarios under their separately
   declared workloads and update the inventory from the resulting evidence.

## What this setup cannot tell us

These limits are part of how readers should understand the results:

- **Varve builds Swath and maintains this repo.** Our earlier research into
  existing listing tools also helped shape Swath's design. We are participants
  in this space, and the raw receipts let readers inspect our work directly.
- **We know Swath better than the other tools.** We know Swath's
  performance envelope intimately. We know the other tools through their public
  docs and source, the earlier design research, and the runs in this repo — but
  not with the same day-to-day familiarity. We are likely to tune Swath better
  than we tune rclone. We use each tool's documented best practices, ask
  maintainers where unsure, and state this limitation with published results.
- **Small bucket samples don't generalize.** Five buckets are five anecdotes
  unless mapped to a shape taxonomy.
- **Tools keep changing.** Every number is version-stamped and will age.
- **Our declared machine shape is one shape.** `s3-fast-list`'s 1000-way
  concurrency claim may need more resources than the campaign declares; if so,
  that is a stated limitation of the study, not evidence against the tool.
