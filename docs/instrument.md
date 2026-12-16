# How the instrument works

Most runs in this study do not go to S3. They go to a **replay server**: a
local process that answers `ListObjectsV2` from a staged copy of a real
bucket's key listing, with a fixed latency per request. This page explains
that instrument once, so that each release's report can point here and say
only how that release departed from it.

## Why replay

Running ten tools with high fan-out against one live bucket makes them
compete for the same S3 key-range budget, and the first attempt at that
(August 2026) drew `SlowDown` throttling that belonged to the contention, not
to any tool. Replay gives every tool the same fixture, the same latency, the
same backend and a declared machine allocation, which removes the backend as
a variable. What remains in a wall clock is the tool, its output contract
(text, JSON, Parquet or compressed TSV are not one operation), the host the
tool shares with the server, and the model's own skews. The price is that
replay is a model of S3, not S3. The rest of this page is about that price.

## What the server does

The server, `swath-replay`, is part of the [Swath](https://github.com/varveio/swath)
repository. It serves path-style `ListObjectsV2` only: no authentication, no
`GetObject`, no versions, listing metadata only. A fixture is a sorted Parquet
copy of a bucket's listing, captured by one Swath run against the live bucket
and identified by digest. Every capture behind the `2026-09-scale-diagnostics`
fixtures was a run of the Java implementation of Swath, since retired upstream
in favour of a Go rewrite; the server itself ships with Swath and is described
here as it ran in that release.

Every request is classified into one of three shapes by its syntax:

| shape | the request | what it returns |
| --- | --- | --- |
| `worker_page` | any ordinary listing request | up to 1,000 objects |
| `pivot_probe` | `max-keys` of 1, no delimiter | one nearby key |
| `structure_probe` | any request with `delimiter=/` | common prefixes plus bare objects |

Pricing by syntax is a choice with a consequence: a request's cost is set by
its shape, not by the work it causes or the bytes it returns, so two
algorithms that issue different shapes for the same listing pay different
totals from the model, and the model can rank them differently from S3.

## What the server shares with the subject

The server and the subject run on one VM, each pinned to its own physical
cores so they do not share SMT siblings. They do share the boot disk, which
holds both the fixture the server reads and the output the subject writes,
and with it the page cache and memory bandwidth. The 2026-09 release recorded
no disk metric. A subject that writes a large output competes with the server
more than one that writes text; the release discloses this as
`shared-host-disk`.

**Host evidence (from 2026-12, Go attempts).** The worker also records what
it can read about the shared VM: IO and memory pressure from
`/proc/pressure/{io,memory}` (the kernel's `avg10`/`avg60` stall percentages
and cumulative stall time), the cumulative counters of each device-backed disk
in `/proc/diskstats` with its `major:minor` (expected to be the one boot disk
on the Batch VM, pending a Batch run that confirms it), host `MemTotal` and
`MemAvailable`, and the subject container's anonymous memory. `result.json`
and the receipt carry a summary: pressure maxima, stall time and bytes read and
written, and server memory. This is evidence, not a gate.

*When it runs.* Only for an attempt launched with
`campaign.py submit --replay-host-cgroup-mount` (off by default): the one
opt-in switches the host cgroup mount below and this collection together. With
the bind, the driver renders one variable on the subject runnable,
`S3LS_REPLAY_HOST_EVIDENCE=1`, frozen in the request like the bind (a retry
keeps both, and neither enters case identity). The worker reads only that
variable from its own environment to decide; the tool's environment is built
from a fixed base and never carries it. By default the variable is absent and
there is nothing new at all: no file read, no thread, no host record. With
it, the collector's own thread first checks its mount table for a `cgroup2`
filesystem at `/run/s3ls-host-cgroup` (an ordinary directory there does not
count); if the mount is absent, another filesystem or unreadable, the record
says which and collects nothing.

*When it reads.* Collection starts on its own thread as soon as the worker
has parsed its inputs, before the capsule is loaded, setup runs or the replay
phase begins, and its first act is the cheap host-wide reading that is the
interval's start; only then does it walk the cgroup tree for the server,
which takes longer and may finish after launch. The server's runnable is
started before the subject's, so its cgroup normally exists by then; if the
first look finds no match, the thread looks again every quarter second for
up to five seconds. There is no discovery barrier: at the subject's launch the
worker only latches whether the first reading had finished (`host.launch`).
`host.discovery.seconds` is the time from the collector's start to the end of
the lookup, so it includes the mount check and the first reading.
If it had not, the reading is kept as `late_start` when it lands: its values
still count towards maxima and the peak, but it is no interval endpoint and
every interval total is withheld. Readings follow every ten seconds; the last
one is taken after the `after` scrape, with the only bounded wait, two
seconds, whose time falls in `postprocessing_seconds.replay_evidence_finalize`.
Interval totals therefore cover the span from the first valid reading taken
before launch through the final reading; that is all an asynchronous collector
can establish. Collection starts at worker start from host evidence version 2
(at the start of the replay phase in version 1), but the first reading
completes whenever its thread gets to it, so untimed setup before the subject
launches (capsule loading, any inline setup, readiness, any warm-up, the
`before` scrape) may be in the totals partly, wholly or not at all. Both
summaries state this in `interval_coverage`, and `first_reading` gives that
reading's time after the collector started and before launch, which is what
tells a reader how much setup a record's totals can hold. A record whose
version is absent is read as version 1; an unknown or malformed version is
reported as unsupported, with no coverage stated.
Totals are `null` where a counter fell or a disk changed identity in between.

*What it costs and what a failure costs.* A concurrent thread is not free: it
has an ordinary scheduling cost on the worker's CPUs, sub-millisecond at the
median and a few milliseconds in the tail around launch on a local host, and
unmeasured on Batch. Its failures stay in its own record: nothing from it
reaches the attempt's evidence, grade or refusals. A reading that fails is a
local error in the record's own `errors` (or in that observation's). A
first reading that had not finished at launch, a final reading that missed its
bound, or a missing end marks the record `incomplete` with the reason, and
later readings are discarded. A record that cannot be serialised is replaced
by one marked `discarded`. An attempt without the opt-in, or recorded before
any of this, has no host record at all.

**Server memory** needs the host's cgroup tree, which the worker cannot see:
it runs inside the subject container, whose private cgroup namespace shows only
that container. The same opt-in (off by default, until a Batch canary shows
the bind is accepted) mounts the host's
`/sys/fs/cgroup` into each replay subject, read-only, at
`/run/s3ls-host-cgroup`. The subject's own `/sys/fs/cgroup`, limits, argv and
environment are unchanged. The mount shows the tool under test the host's whole
cgroup hierarchy and resource configuration, read-only: other containers' names
and limits as well as counters, and no way to change any of them. The worker
looks there for one leaf cgroup holding exactly the server's cpuset, excludes
its own cgroup by inode, and checks the candidate's effective cpuset,
`memory.max` and `memory.swap.max` against the rendered server limits. The
server publishes no container id, so even a corroborated match is recorded as
`unverified`, with what was checked; several are `ambiguous`; an unreadable
candidate, or a cgroup at the search's depth limit whose children could hold
the server, makes the search `incomplete`; and no match, or a match without
the server's limits, is `not_visible`. These are outcomes of an enabled lookup;
an attempt without the opt-in has no host record at all, not a `not_visible`
one. The raw record keeps paths and
reasons; the summary in `result.json` and the receipt publishes only a reason
code, or for a match a shortened Docker id (a digest for any other scope name)
and the checks it passed. From a match it records `memory.current`
every ten seconds, `memory.peak` and the `memory.events` OOM counts. Because
the lookup now ends after the first reading, the server's counters have no
interval start: `oom_kills` keeps its meaning, the change over the interval,
and is usually `null` from version 2, which adds `oom_kills_lifetime` (the
cgroup's lifetime count) with `oom_kills_lifetime_coverage` decided by the
final reading, as for the peak. The peak
is the server cgroup's lifetime high-water charge, from fixture load and
warm-up on, and includes page cache and kernel memory charged to it, so it is
not a minimum safe memory limit; if the last read failed, the summary marks
the peak's coverage `incomplete`. The summary also carries a sampled host
residual estimate, host memory in use less the subject's anonymous memory. It
is not a bound on anything (`MemAvailable` counts the server's reclaimable
fixture cache as available, and its inputs are read at different instants) and
must not be used to size the server. Pressure and disk counters are host-wide,
so they cannot say whether the server or the subject stalled or wrote, and
nothing here is exported in a release row.

The server itself is pinned per attempt by image digest
(`replay.server_image_digest` in each row). The current release used several
server builds across its campaigns, up to five on one fixture; the digests are
in the rows and in `manifest.json.images.replay_server_image_digests`.

## Two servers, two eras

Swath has shipped two replay servers, and the study has used one per era.

**The Java server (2026-09 release).** Every replay row in
`2026-09-scale-diagnostics` ran on the Java `swath-replay serve`, which Swath
has since retired. That release stays a Java-instrument release. The harness
at HEAD no longer launches the Java server: the release's own plans are
refused at load, and any other replay plan that does not state
`server_implementation: go` and is otherwise valid against the current roster
and adapters still loads but is refused when submitted, dry-run or retried (an
older plan may fail earlier on roster or capsule checks, without naming the
tag). Both refusals name the `release/2026-09-scale-diagnostics`
tag, where the Java launch path and the release's plans run as they did
([`../benchmark/docs/publishing.md`](../benchmark/docs/publishing.md#freezing-a-release-at-its-tag)).

**The Go server (new work).** From 2026-12 the instrument is the Go
`swath-replay` that Swath v0.6.0 releases as a signed image:
`ghcr.io/varveio/swath-replay:0.6.0`, pinned in plans by its index digest
`sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d`
(resolved with `docker buildx imagetools inspect` on 2026-12-16; the image's
`--version` prints `swath-replay 0.6.0 (4428c7ce…)`, the v0.6.0 tag). The
harness has a launch contract for it
([`benchmark/plans/README.md`](../benchmark/plans/README.md#a-plan-may-state-the-backend-it-measures-against)):
the Go argv, `GOMAXPROCS` and `GOMEMLIMIT` from the replay allocation, and
staged fixtures of two kinds, the Java-era sorted parts the 2026-09 release
staged (read by the server's legacy reader) and SeekParquet datasets (needed
for the server's `/` listing index, which Java-era parts do not get).

**No run qualifies the Go server on this harness yet.** Its runner canary
(`benchmark/plans/canaries/go-replay/`) has not been submitted, and no timing
gate has graded it. The rendered argv has been checked only locally against
the v0.6.0 binary, which is not a qualification. Qualification work done in
November 2026 on a pre-release Go build (Swath commit `43ffab2f`, before
v0.6.0, serving SeekParquet conversions made by a converter that was never
released) does not transfer: v0.6.0 reads SeekParquet through a later reader
(`seekparquet/go` v0.5.0, pinned in its `go.mod`), and those runs are not
published here.

**What this means for comparability.** Rows measured on the Go instrument
start a new era. They are not comparable with the 2026-09 release's rows,
which were measured on the Java instrument, and no paired bridge between the
two exists or is planned. A Go case is also a new case: `server_implementation`
and any new allocation are identity inputs, so nothing published is re-filed
or changed. The deadlines, shape classes and grading rules below are the same
on both servers; whether the Go server keeps its own work inside them on a
given fixture and allocation is what its qualification has to show first, and
what that grade does not establish is listed below.

## What a deadline is

Each shape has a **deadline** in milliseconds, declared in the plan. The
server answers the request from Parquet, then holds the response until the
deadline has elapsed. So:

- the server aims for every request of that shape to take the deadline,
  measured from when it starts the request's work; what the client sees also
  includes queueing before that point and the write and transport after it.
  The grade's inputs leave those intervals out, and the server's meters cannot
  establish end-to-end client latency (its HTTP latency timer runs from arrival
  to the start of the write, which the gate does not read); see the grading
  section below;
- a request the server could not serve within its deadline is an **overrun**,
  and overruns are counted per shape;
- the deadline is a target total time, not a timeout and not a surcharge.

There is no jitter, no tail, no throttling, and no rise under load. That is a
deliberate control choice for screening, and it is the main way replay
differs from S3.

## Where the deadlines come from

**Derivation.** Each fixture's deadlines are the median round trip of one
request per shape, measured by the Swath run that captured the fixture, from
the same GCP zone the campaigns run in. The capture runs held 64 to 128
requests in flight, so the number was then checked two ways, below, for
client-side and S3-side load effects. Both checks are internal controls
recorded in the study's working notes; neither is a published receipt, and
neither can be audited from this repository.

| fixture | region | worker / pivot / structure deadline (ms) | capture concurrency |
| --- | --- | --- | --- |
| `noaa-nws-fourcastnetgfs-pds` | us-east-1 | 85 / 35 / 37 | c64, one CPU |
| `nara-1950-census` | us-east-2 | 86 / 44 / 50 | c128 |
| `noaa-nbm-grib2-pds` | us-east-1 | 87 / 37 / 51 | c128 |
| `aws-public-blockchain` | us-east-2 | 94 / 46 / 55 | c128 |
| `real-changesets` | us-west-2 | 122 / 88 / 88 | c1024, 32 in flight on average |

**Inside the capture.** Swath records, per request, the wait for a pooled
connection, the time to first byte, and the total. In every capture that kept
that breakdown, the median pool wait was a few microseconds and the total was
about 4 ms above the first byte. So the deadline is one request's round trip
with no client-side queue in it. FourCast's worker deadline of 85 ms was set
between Swath's 86.0 and a same-day serial AWS CLI sample's 82 ms.

**Against a serial client on the same bucket.** A client holding 128
requests in flight could load S3 in a way a one-at-a-time client never does,
and Swath's own clock cannot see that. So on 2026-09-02 a serial control was
run from the same zone: 100 unsigned 1,000-key pages, one at a time, over one
keep-alive connection, timed from request sent to last byte.

| fixture | deadline | serial p50 | serial mean | p90 | p99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| FourCast | 85 | 74.5 | 78.8 | 87 | 228 |
| NBM | 87 | 78.0 | 81.0 | 93 | 190 |
| NARA | 86 | 92.3 | 95.6 | 104 | 320 |
| blockchain | 94 | 95.8 | 101.1 | 112 | 423 |

Two deadlines sit 11–14% above the serial median (Virginia) and two sit 2–7%
below it (Ohio). A deadline above the serial median is applied uniformly to
every request; how much wall time it adds depends on each tool's request
count, shapes and concurrency. One below it is optimistic for everyone.
Capture load did not push the Ohio deadlines above what a serial client sees.

**Against the serial tools' own live runs.** In the August live-S3 pass,
which predates the public ledger and is not exported, the serial tools' wall
time per page, minus their client cost per page as measured on a no-latency
replay, left 77 to 87 ms in `us-east-1` against deadlines of 85 to 87. Their
replay wall clocks under the treatment matched their live-S3 wall clocks
within a few percent:

| serial tool | live S3, ms per page | replay under 85 ms, ms per page |
| --- | ---: | ---: |
| s5cmd | 108 | 107 |
| rclone (hierarchical) | 108 | 105 |
| aws-cli | 177 to 182 | 179 |

One serial tool does not reproduce: minio-mc's recursive mode asks S3 for
owner information on every page, which S3 serves more slowly, and replay does
not model that. Its live cycle was about 569 ms per page against 114 under
replay. Replay is optimistic for that mode.

## Known skews

| skew | direction | who it touches |
| --- | --- | --- |
| **No rise under load.** A client that pushes S3 above roughly 1,000 requests per second sees higher latency on S3 than replay gives it (the threshold is from Swath's own live runs, recorded in the study's working notes). | favours the fast client | Several release rows ran above that rate, measured as `replay.requests.after` over `wall_seconds`: rclone's NARA walk at about 1,190 to 1,234 requests/s (`PRESSURE_DEGRADED`, six rows), s7cmd's NARA arms at 2,600 to 2,800 (no count returned), and Swath at 1,268 on idc-open-data with no latency treatment. Swath's fastest blockchain row made about 870. Whether live S3 would have slowed any of those rows is not something the rows can say. |
| **No tail.** Live S3's p99 is 2.5 to 4.5 times its median. Replay has none. | favours everyone; direction between tools depends on their design | all |
| **No throttling.** Replay never returns `SlowDown`. | favours everyone | all; no single-client live run in this study drew throttling (from the runs' own summaries, not a release field) |
| **Priced by syntax.** A `delimiter=/` request draws the structure deadline even when it returns 1,000 plain objects, as it does on a flat namespace. | favours delimiter-paging modes on flat fixtures | rclone's walk, s7cmd's drain |
| **Owner fetch not modelled.** | favours minio-mc's recursive mode | minio-mc |

## Known defects, by release

**2026-09-scale-diagnostics.** On fixtures with many small directories, the
server's sorted-Parquet seek makes a `delimiter=/` rollup far more expensive
than a page, the inverse of S3. Under Swath's page load the server missed the
structure deadline on about half of those requests, so every Swath row on the
three small-directory fixtures (NARA, NBM, blockchain) failed the study's timing gate. A warmed server changed
nothing, so the cost is per seek, not cold start. The numbers are in the
[release report](../results/2026-09-scale-diagnostics/REPORT.md#the-instrument-in-this-release).

## How a release grades the delivered treatment

Declaring a deadline does not prove the server delivered it. Every
latency-injected run is graded afterwards from the server's own meters:

| grade | meaning |
| --- | --- |
| `TIMING_VALID` | every shape's mean within 110% of its deadline, under 1% overruns, replay CPU not saturated |
| `PRESSURE_DEGRADED` | missed that gate, but no shape over 10% overruns or 125% of its deadline |
| `CAPACITY_FAILED` | a shape beyond those limits, or replay CPU sustained at the ceiling |
| `INSUFFICIENT_EVIDENCE` | too few meters or resource samples to grade, or (Go) evidence the scrape checks below refuse |
| `NOT_APPLICABLE` | no latency was injected |

The deadline a shape is judged against is the one the server applied: the
declared deadline divided by the plan's `scale`, as both servers divide it.

**What the grade measures.** A shape's mean is read from the server's
`swath.replay.request.latency{shape}` timer, which on both servers times the
server's own work for a request and stops before the injected hold (from the
tools' source: Java v0.3.x `ReplayHandler.boundedList` starts it before
waiting for a read permit; Go v0.6.0 `server/route.go` starts it after
admission, around the fixture read). The overrun counter counts requests whose
own work left no hold. So the grade is a **provisional server-pressure gate**:
it asks whether the server's own work, as the server timed it, stayed inside
the deadline. It is not proof that clients saw the deadline. The two timers
start at different points, so a grade on one server is not a grade on the
other.

**What it does not see** (Go v0.6.0, `internal/replay/server/route.go` and
`metrics/defs.go`):

- the wait for an execution slot (`--max-concurrent-requests`), request
  parsing and the response reservation, all before the shape clock starts, so
  admission can queue while every shape mean and the overrun count look healthy;
- XML rendering, which is outside the shape mean (the overrun counter
  includes it);
- sleep overshoot, the response write and flush, transport, and any wait on the
  client's side;
- bursts inside the ten-second cpuset averages the CPU criterion reads, other
  work on the host, and admission saturation at low CPU;
- errors other than 5xx: `http.errors` counts 5xx answers only, so a 4xx or a
  failed response write need not move it;
- whether a listing-index build that retained nothing succeeded: the build
  timer records a failed build too. A failed build clears its retained gauges
  (SeekParquet go v0.5.0), so positive indexed groups, entries or bytes, or a
  skip through the index, do prove success; zeros after a build are
  inconclusive, and only the server's stderr line says which. The receipt's
  `list_index.outcome` states what the meters establish: `off`,
  `unsupported_fixture` (requested over Java-era parts, where the server builds
  nothing), `index_in_use`, or `build_ran` (built empty or failed).

On the Go server the harness also checks what the scrapes state. It reads
every retained scrape: before, each interval sample, after.

- **Serving configuration.** Each scrape must be the schema-2 payload and state
  the case's serving mode, bucket, latency injection, request ceiling,
  response budget and response cap, and one fixture identity.
- **One process.** Each scrape's sample time minus its uptime must agree
  within a second. That inferred-start check alone cannot tell apart two starts
  less than a second apart; such a restart is still refused if a later scrape
  shows uptime falling, or any cumulative value below the scrape before it.
- **Cumulative meters.** The HTTP request and error counters, each shape's
  request timer, and the index skip and decline counters must appear exactly
  once and well formed (counts integral) in every scrape, and none may fall from one scrape to
  the next. The per-shape overrun counter is the one exception: the server
  publishes it at its first event, so its absence means zero; a duplicate is
  still an error.
- **Index startup meters.** The build gauges and the build timer's count and
  sum are fixed when the server starts, so they must be present and identical
  in every scrape and agree with the index request (a budget left to the
  server must read 64 MiB). With the index off, or over Java-era parts, every
  build gauge, the build count, and the skip and decline counters must be zero
  in every scrape. With an index, skips and declines may increase during the
  run (in the golden evidence skips go from 0 to 80 and declines stay 0) and must never
  decrease.

Any failure is a refusal reason. It refuses the evidence, so the attempt's
replay state is `REFUSED` rather than `COMPLETE`, and for a latency-injected
case it is also a reason the grade cannot be computed, so the case is
`INSUFFICIENT_EVIDENCE` rather than any timing grade. A case without injected
latency is graded `NOT_APPLICABLE` whatever its evidence; the refusal still
applies to its replay state. These checks cover only what the scrapes state.

A claim that the treatment was delivered to the client needs three things,
none of which exists yet for the Go server: evidence of admission headroom
(the queue before the shape clock), an independent client-side latency check,
and the paired materially overprovisioned replay control that
[`methodology.md`](methodology.md) requires before `capacity_status:
calibrated`. Until then
`TIMING_VALID` means the server kept its own work inside the deadline, not that
the treatment was delivered; it never means the treatment matches S3. The
thresholds are in [`methodology.md`](methodology.md).
