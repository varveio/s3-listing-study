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
(`replay.server_image_digest` in each row). The 2026-09 release used several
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

**What is and is not qualified on this harness.** Two qualifications have
run, both of the build from Swath `8506a81af0be` against v0.6.0, one attempt
per side. The first (below, *Builds recorded*) qualified it for exactly two
configurations, s7cmd recursive-tsv-nosort at width 64, depth 2, and s3p
ls-raw at width 100, on the NARA fixture at one box size (`n4-highcpu-8`,
replay 4 vCPU / 4 GiB). The second qualified it for the timed NARA stage only,
for that stage's six cells (Daft glob-jsonl at width 8, DataChain
list-storage-tsv with `range_listing` on, ps3 list with prefix count 500, s3p
ls-raw at width 100, s7cmd recursive-tsv-nosort at width 64, depth 2, and
Swath list-tsv at width 16), on the NARA fixture on Spot `n4-highcpu-64`, with
the server on 16 vCPU / 32 GiB and the subject on 8 vCPU / 16 GiB
([record](../receipts/nara-timed-qualification-20261217/RECORD.md)). No run
qualifies either server on any other fixture, configuration or allocation,
including the larger blockchain fixture; the released v0.6.0 entry is marked
qualified as the image the study relied on, not by a run. The Go runner canary
(`benchmark/plans/canaries/go-replay/`) has not been submitted.

Capacity calibration, the paired control on a server three times the
candidate's (48 vCPU / 96 GiB against 16 vCPU / 32 GiB, the subject 8 vCPU on
Spot `n4-highcpu-64` in both arms), has run for two stages, and each
calibrates only the cells named, at that allocation, on that fixture and
image:

- the timed NARA stage, on the build from `8506a81af0be`: the six cells
  above, all six pairs passing
  ([record](../receipts/nara-timed-calibration-20261217/RECORD.md));
- the timed blockchain stage, on the released v0.6.0 with no qualification
  pair, on the `aws-public-blockchain` fixture: two cells, DataChain
  list-storage-tsv with `range_listing` on and Swath list-tsv at width 64,
  both pairs passing
  ([record](../receipts/blockchain-timed-calibration-20261217/RECORD.md)).

Qualification work done in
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
what that grade does not establish is listed below. On 2026-12-17 the screen's
controls and revisits ran the build from `8506a81af0be` on ten FourCast and
NARA cells outside its qualification, as diagnostics the methodology registers
as beyond it ([`methodology.md`](methodology.md), "Screen controls and
revisits — 2026-12-17"), and they qualify it for none of them.

### A Go server built from Swath `main`

Besides released images, the harness can launch a `swath-replay` built from
an unreleased commit on Swath's `main`. Swath publishes images only from
release tags, so such an image is built by the study's operator from the
public repository with Swath's own `Dockerfile`, target `swath-replay`, and
pushed to the study's registry. It is not a Swath release: Swath has not
signed or published it, and its `--version` prints `devel` and the commit.

**Why.** A commit on `main` can carry server changes the study needs before a
release does. The options the harness knows how to ask for are two: a listing
index cap on directory changes per key page
(`--list-index-max-changes-per-page`, for trees of many small directories)
and `--head-object` (the server answers `HEAD` on the S3 route, which a
subject that sends `HeadObject` needs). Which image takes which option is
stated per image, below; a plan cannot ask an image for an option its entry
does not list. With latency injected, `--head-object` needs a `head_object`
deadline in the profile (`0` for none), which the plan states; there is no
default. HEAD is not one of the three graded listing shapes: the timing grade
does not cover it.

**How it is declared.** Each launchable Go image is one entry in
`APPROVED_GO_REPLAY_IMAGES` (`benchmark/src/benchmark/replay.py`), keyed by
image digest. A released image names its release tag. A build names its
image reference, the full Swath commit and the options it takes; its build
command is not written down but derived, the one command below with that
commit and reference, so an entry cannot record a command for another commit
or target. The entry refuses a build without a full commit id, or a reference
that carries a digest or anything besides one registry path and tag. A build
is one line, `"sha256:<digest>": built_from_swath("<reference>", "<full commit>")`.
Adding one is that line plus its record in the table below, made by the
procedure in the
[campaign runbook](operating/campaign-runbook.md#building-a-replay-image-from-a-swath-commit).

**Rebuilding.** From a checkout of `https://github.com/varveio/swath` at the
recorded commit (`SWATH_REPLAY_BUILD_COMMAND` in `replay.py`, on one line
there):

```sh
docker buildx build --platform linux/amd64 --target swath-replay \
  --build-arg SWATH_REVISION=<full commit> \
  --tag <registry>/swath-replay:main-<first 12 of the commit> --push .
docker buildx imagetools inspect <registry>/swath-replay:main-<first 12 of the commit>
```

The study's one build so far is from `main` at
`8506a81af0beb4adbf9ab357fa06c025df5827fa`; its record is the table below.

**What is and is not reproducible.** The commit fixes the source; Swath's
`Dockerfile` pins its Go toolchain image by digest and `go.sum` verifies every
module, so a rebuild compiles the same source with the same toolchain. The
image digest is not reproducible: a rebuild records its own build time and
build environment and gets a different digest. The digest in the allow-list
therefore identifies the image that ran, not the recipe; a rebuild is a new
image, with its own entry and record, and rows on it are new cases.

**Which instrument a row ran on.** Every replay row records its server image
digest (`replay.server_image_digest`), and the allow-list entry for that
digest says whether it is a release or a build and from which commit. The
image URI is part of the replay document every replay case is hashed over
([`identity.md`](../benchmark/docs/identity.md)), so a case on a build is a
different case from the same case on v0.6.0, and no recorded case or row
changes. The two option fields enter a case's identity only when a plan states
them.

**Listed is not qualified.** No new row relies on a build until its
qualification, as the methodology states it ([`methodology.md`](methodology.md),
*Instrument builds from Swath `main`, 2026-12-16*, amended 2026-12-17), has a
committed receipt. The harness enforces where such a build may be named: its
entry carries `qualified=False`, and a plan that names it loads only from the
build's own stage, `benchmark/plans/campaigns/<fixture
stage>/instrument-qualification-<first 12 of its commit>/`, resolved under the
repository's campaign tree. Every launch derives its grant afresh from the
plan it launches: a plan in the stage earns a grant naming that stage, any
other plan earns none. The render boundary then accepts the image only for a
case that one of the stage's plans, loaded again, defines; the grant travels in
the rendered request, and a retry re-checks the journaled case against the
stage's plans the same way. The refusal names the image and its stage and
points at the methodology's rule. This gate protects against a plan, an
operator flag or a reused option putting an unqualified image into a row by
mistake; it does not defend against a contributor writing code that constructs
launch options to forge a grant, which review of code changes covers. When the
receipt lands, the same change sets `qualified=True` on the entry and updates
the expectation of the entry's drift-guard test, which pins the recorded
state; from then on any plan may name the build. From then on, too, a fresh
render of the build's own qualification plans earns no grant (a qualified
image needs none), so their rendered requests no longer carry the
qualification marker and differ from the frozen requests in that stage's
receipt in that one variable; the receipt's requests are the record of what
ran. The entry also records, as
`qualified_options`, which of the options only the build takes its qualified
configuration sets, as the qualification record states it; outside the
build's own stage a plan that asks it for any other is refused when it loads.
The values of options both images take, and the rest of the configuration,
are stated by the record and bound by review, not by the harness. The
released v0.6.0 entry is qualified.

**Who can pull it.** A build is pushed to the study's registry, which an
outside reader cannot pull from. The recipe above, at the recorded commit, is
how a reader obtains an equivalent image; it will have another digest (see
*What is and is not reproducible*).

Builds recorded:

| image digest | Swath commit | reference | options | built (UTC) | builder | checked before listing |
| --- | --- | --- | --- | --- | --- | --- |
| `sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0` (OCI index; linux/amd64 manifest `sha256:b53a5d0e843e738273a17cbc6e7e40cf7ebe49c1b93e7406d064dac6ef2cee55`, read back from the registry) | `8506a81af0beb4adbf9ab357fa06c025df5827fa` | `us-east1-docker.pkg.dev/varve-oss/s3-listing-study/swath-replay:main-8506a81af0be` | `head_object`, `replay_list_index_max_changes_per_page` | 2026-12-17, 00:17:49 to 00:19:40 | Docker Engine 29.7.2, buildx v0.36.1, from a clean clone detached at the commit, with the canonical command | `--version` prints `swath-replay devel (8506a81af0be…)`; runs as 65532:65532; `serve --help` lists `-head-object` and `-list-index-max-changes-per-page`; with defaults the list index reports `max_changes_per_page=8` and the gauge is published; with `--head-object` off the startup line carries no `head_object=` token and `/metrics` `serving` no `head_object` key. Qualified 2026-12-17 in configuration new-a, the image with its own options at their defaults (no `replay_list_index_max_changes_per_page` stated, HeadObject off; `qualified_options` empty), on NARA at `n4-highcpu-8`, by [its qualification record](../receipts/nara-instrument-qualification-8506a81af0be/RECORD.md). |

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
client-side and S3-side load effects. The 2026-09 checks are internal
controls recorded in the study's working notes; neither is a published receipt,
and neither can be audited from this repository. The later serial controls,
one for real-changesets on 2026-12-16 and three for aws-public-blockchain on
2026-12-17, are committed with their data (below).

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
keep-alive connection, timed from request sent to last byte. The flat fixture,
real-changesets, had none until 2026-12-16, when the same method ran against it
before its rung of the 2026-12 screen, with the client counting every
connection it opened; that record, unlike the earlier ones, is committed
([`serial-control-20261216-counted/`](../benchmark/plans/campaigns/real-changesets-replay/go-screen/serial-control-20261216-counted/observation.md)).
It opened two connections: the client treated the 100th response on the first
as closing it (`will_close`) and opened a second for the next page; 99 of the
100 timed pages reused a connection. An earlier attempt the same day,
which did not count connections, is kept beside it. On 2026-12-17 the same
script ran three times against aws-public-blockchain, at least 30 minutes
apart, before the post-selection diagnostic on that fixture, as the
methodology's rule for such a stage requires
([1](../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/serial-control-20261217-counted/observation.md),
[2](../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/serial-control-20261217-2-counted/observation.md),
[3](../benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/serial-control-20261217-3-counted/observation.md)),
each with the same two-connection pattern.

| fixture | deadline | serial p50 | serial mean | p90 | p99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| FourCast | 85 | 74.5 | 78.8 | 87 | 228 |
| NBM | 87 | 78.0 | 81.0 | 93 | 190 |
| NARA | 86 | 92.3 | 95.6 | 104 | 320 |
| blockchain | 94 | 95.8 | 101.1 | 112 | 423 |
| blockchain (2026-12-17 01:27Z, counted) | 94 | 113.0 | 115.3 | 129.3 | 295.4 |
| blockchain (2026-12-17 02:00Z, counted) | 94 | 96.8 | 104.1 | 115.7 | 400.8 |
| blockchain (2026-12-17 02:32Z, counted) | 94 | 94.5 | 105.4 | 114.7 | 433.2 |
| real-changesets | 122 | 128.5 | 137.0 | 162 | 472 |

Two deadlines sit 11–14% above the serial median (Virginia), two sit 2–7%
below it (Ohio), and real-changesets' (Oregon, 2026-12-16) sits 5% below
it. Blockchain's three 2026-12-17 controls had p50s of 113.0, 96.8 and 94.5
ms, 32 minutes apart: the first alone would put the deadline 20.2% of itself
below the median, outside the tolerance; the median of the three, 96.8 ms,
which the rule for a post-selection stage compares, puts it 3.0% below,
within it. A deadline above the serial median is applied uniformly to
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
| **No throttling.** Replay never returns `SlowDown`. | favours everyone | all; Swath's December live scale run reports recorded throttling on `janelia-cosem-datasets` and `its-live-data` (not a release field; the stage's [record](../receipts/swath-live-scale-20261218/RECORD.md)) |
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

A claim that the treatment was delivered to the client needs three things:
evidence of admission headroom (the queue before the shape clock), an
independent client-side latency check, and the paired materially
overprovisioned replay control that [`methodology.md`](methodology.md)
requires before `capacity_status: calibrated`. For the Go server the first two
do not exist yet; the third exists only for the calibrated cells listed under
*What is and is not qualified on this harness* above. The study now has a
tool for the second, the client-side probe below, but no qualification has
been run with it. Until then
`TIMING_VALID` means the server kept its own work inside the deadline, not that
the treatment was delivered; it never means the treatment matches S3. The
thresholds are in [`methodology.md`](methodology.md).

## The client-side probe

The grade above reads the server's own meters, and the list of what they
cannot see is the reason for a second, independent reading: a client that
sends requests of each shape at controlled concurrency, knows what every
answer must contain, and times each request from send to last byte. That is
the probe, [`benchmark/probe`](../benchmark/probe/main.go). **No qualification
has been run with it.**

**Who owns it, and why.** Varve, which maintains this study, builds both
Swath and the replay server. A load generator from Varve's own repository
certifying Varve's server would be self-certification, so the probe is the
study's: a Go program on the standard library alone, sharing no code with
Swath, its replay server or its benchmark tools. What it assumes about the
server comes from the v0.6.0 source and documentation, cited where it is used,
and is restated rather than imported.

### What the probe is trusted to get right

The probe qualifies the study's own replay server, the pinned v0.6.0 image,
under load. Inside that boundary it must be right about:

- **everything that server can send**, and every way it can misbehave under
  load or with a wrong fixture: a wrong, missing, reordered, duplicated or
  truncated entry, an error status, an early or late answer, a closed or
  reset connection, a malformed or contradictory framing of its answer, bytes
  no request asked for;
- **every summary the probe binary itself can write**, including from an
  interrupted, saturated or partial run: acceptance reads it into verdicts and
  never raises;
- **mistaken inputs the harness produces**: a plan for another fixture, layout
  or deadlines, a probe image the repository's own `build-image` built on
  another toolbox or at another revision, a case whose timeout the run does
  not fit.

It is **not** a defence against a hand-edited summary, a forged image
document, or an adversarial HTTP peer. The summary checks that totals add up
and latency statistics are ordered, and the image-document checks, catch
accidents, not forgery. Inspecting the image in its registry at render time
is outside the boundary too: `build-image` builds and labels the image,
`image-doc` reads those labels and writes the document, and the worker's
check of the toolbox metadata embedded in the image it runs in is the guard
against a mismatched build.

### The plan

Every request the probe sends, and the answer it must get, is fixed in
advance by a plan derived offline from the fixture's own key listing with
DuckDB (`python -m benchmark.replay_probe plan FIXTURE OUT --seed N
--target-concurrency C --deadlines-ms ...`), no Swath code involved. A plan is
JSON lines: a header, then one request per line. The header freezes the corpus (the
fixture digest and layout, computed as a case's `fixture_sha256` is, and the
object count), the seed, the counts, the run design below, and the SHA-256 of
the request lines, which the probe checks byte for byte before it starts.

The keys are the ones the v0.6.0 server serves for that layout: a SeekParquet
dataset whole (its reader treats a `row_type` column as an ordinary column),
Java-era parts only when every row is `OBJECT` (the legacy reader refuses
`mixed_row_types`, so the generator refuses such parts too). A fixture with
an empty key or a key holding a NUL, which the server refuses in a
`start-after` or `prefix`, is refused rather than worked around.

| shape | the request | its known answer |
| --- | --- | --- |
| `worker_page` | `max-keys=1000`, `start-after` an existing key (the first one from the start of the listing) | the next 1,000 keys in byte order |
| `pivot_probe` | `max-keys=1`, `start-after` an existing key | its successor |
| `structure_probe` | `delimiter=/`, `max-keys=1000`, the root or a directory prefix up to three levels deep | S3's rollup: common prefixes and bare objects, first page |

Anchors and prefixes are drawn one per stratum of equal integer width across
the keyspace and the sorted directory list. The first worker page is forced to
the start of the listing, as a walk's is, so the first stratum's draw is
replaced by it; every other stratum's keys and every directory stratum can be
drawn. Each answer is checked
entry by entry: the probe compares the count, the split between objects and
common prefixes, the first and last entry, the truncation flag, `KeyCount`,
ascending order, and two digests, SHA-256 over every object key and over every
common prefix in answer order, each entry's decoded bytes framed by its length.
A substituted, omitted, duplicated or reordered entry, or an object exchanged
with a prefix, is a mismatch. Every request asks for `encoding-type=url`. A
request's shape is the one its syntax gives under the server's documented
rule (a delimiter makes a structure probe; otherwise `max-keys` of at most 1 a
pivot probe; anything else a worker page: v0.6.0
`internal/replay/latency/latency.go` `Classify`, called from
`internal/replay/server/route.go` with `max-keys` as sent), and the probe
refuses a plan line whose declared shape disagrees. The generator is tested
against an independent listing in plain Python over both layouts, with a
truncated directory page, a terminal pivot and multi-byte nested directories
(`benchmark/tests/test_replay_probe.py`).

The probe's response reader is its own scanner and not a general XML parser.
It refuses as a protocol error anything outside what it validates, which is
what the frozen renderer writes (`internal/replay/s3/xml.go` and
`internal/replay/output/output.go`): the fixed prolog and root; only `<Name>`
and `</Name>` tags of letters, properly nested, each an element the renderer
writes under that parent, with text only directly inside a leaf, so no
comment, CDATA section, processing instruction, attribute, whitespace in a
tag, self-closing tag or stray text; every key and common prefix in the
renderer's canonical `encoding-type=url` grammar (letters, digits, `- _ . /
*` as themselves, `+` for a space, `%XX` in upper-case hex for any other byte),
so no raw byte, line break or entity reaches the decoder; other leaf text
using only the renderer's escapes; exactly one `KeyCount`, `IsTruncated` and
`EncodingType` of `url`; a `NextContinuationToken` exactly when the page is
truncated; and exactly one `Key` or `Prefix` in each `Contents` or
`CommonPrefixes`. It does not interpret the elements it does not check (an
`ETag`, a timestamp). The framing is checked in the raw header block, before
Go normalises it: CRLF line endings only, no folded line, exactly one
`Content-Length`, no `Transfer-Encoding`, and no bytes after the declared
body. Before a connection is reused, and when a stage closes it, the probe
peeks at the socket without consuming or waiting; bytes no request asked for
are a protocol error, or are counted at close and fail the stage. That sees
only bytes that have already arrived: a persistent connection cannot prove
that none will. One absolute deadline per request governs connecting, writing
and reading.

### The design: phases, loads and the half-target rule

The plan's `design` fixes the run before it starts:

- **Phases**: each shape alone, then a mixture (8:1:1 pages, pivots and
  structure probes by default).
- **Loads**: every phase runs serially, then at half the target concurrency,
  then at the target, each with its own measured length.
- **Stages**: each phase at each load is a stage. It begins with a warm-up
  that opens the workers' connections and is drained before anything is
  measured; the measured part follows and is drained too. At both of its
  boundaries nothing is in flight, so the server's meters between the two
  scrapes hold this stage's requests and no others. At the opening boundary
  the probe scrapes the server first and then reads the host's per-CPU
  counters and its own CPU time, immediately before load; at the closing one
  it reads its CPU time and the counters first, immediately after the drain,
  and scrapes last. Every reading is timestamped, so the CPU shares are over
  the load alone, whatever a scrape costs.
- **Measured lengths** are sized when the plan is generated, from the
  deadlines the case serves: a closed loop of *c* workers whose requests each
  take up to 1.25 times their deadline sends shape *s* of weight *w* in *W*
  at *c / mean request time × w / W* a second, and each stage is long enough
  to hold 1.5 times the minimum observations of its rarest shape, rounded up
  to ten seconds and at least the floor (60 s by default), in exact rational
  arithmetic so a length that is a whole multiple of ten seconds is not
  rounded past it. A design that would need a stage over the cap (900 s) is
  refused. At FourCast's 85/35/37 ms the mixed phase's serial stage needs
  290 s: the mean request time is 94 ms (the ten-request 8:1:1 cycle takes
  940 ms), so 1.06 minority requests arrive a second, and 300 of them take
  282 s. Every other stage at concurrency 64 takes the 60 s floor, and the
  whole run is 1,070 s of warm-up and measurement. The plan records the
  deadlines it was sized for, and `render` refuses it for a case that serves
  others.
- **Start stagger**: within the warm-up and again within the measured run,
  worker *w* of *n* starts at *w/n* of the stagger, rather than all at once.
  The stagger must be shorter than the warm-up and than every measured
  window, so it adds no time to the run, and no worker sleeps past a stop.
- **Connection policy**: one keep-alive connection per worker, opened in the
  warm-up and closed after the stage. The probe speaks HTTP/1.1 itself,
  because Go's HTTP client re-sends a GET on its own when a reused connection
  dies before answering; the probe never re-sends. Connections are counted
  per worker: its first is expected wherever it opens, any later one is a
  reopening. A worker that sent nothing in the warm-up or in the measured run
  is counted apart, as a concurrency shortfall rather than a connection
  failure.
- **Minimum observations**: how many measured requests of each shape a stage
  must hold for its row to count at all (200 by default).
- **Target concurrency** is at least 4, so the half-target load differs from
  both serial and the target.

**Reading the three loads.** The acceptance output reports, for every phase
and shape, the client median and p99 over the deadline at serial, half the
target and the target (`ratios`). They are described, not classified: no
pattern across the loads is assigned a cause, and the qualification decision
below does not depend on one. A latency excess at half the target and at the
target fits a fixed delivery overhead and fits saturation that begins below
half the target alike; telling them apart takes other evidence, such as the
server's own HTTP and shape timers over the same stages and its cpuset's busy
share.

### The decision rule for a qualification

The first qualification, and any later one that cites this section, applies
this rule, fixed before it runs:

1. One frozen probe plan, the same bytes, runs on both allocations being
   compared, each as the subject of that allocation's own case.
   An allocation whose run is missing, or ran another plan's bytes, has the
   outcome **invalid evidence**; the other allocation's outcome stands on its
   own.
2. Each allocation's probe record gets exactly one outcome
   (`benchmark.replay_probe.qualification_outcome`, written into the record as
   `qualification`). Every outcome that applies is reported, separately and
   never merged; the outcome is the first of these that applies, in order:
   1. **correctness failure**: in any stage a wrong answer, a protocol,
      transport or status error, a reopened connection, bytes no request
      asked for, or a 5xx counted by the server. This is read from the
      acceptance rows and also, independently, from the probe's request log
      and the server's 5xx counter over the probe's interval, so it stands
      even when an interrupted run left no acceptance table, with **invalid
      evidence** reported beside it;
   2. **invalid evidence**: the record is refused or failed; the case's
      replay evidence has a refusal; the server-side grade is absent,
      `INSUFFICIENT_EVIDENCE` or `NOT_APPLICABLE`; the acceptance table is
      absent or empty; or a row is `insufficient` (missing, unreadable or
      inconsistent evidence, unreadable CPU readings included);
   3. **client saturation**: a `void` row, which means only that the probe's
      measured CPU use reached its limit;
   4. **server pressure**: the server-side grade is `PRESSURE_DEGRADED` or
      `CAPACITY_FAILED`. Both block qualification even when every client row
      passes: both fail the provisional server-pressure gate above, which
      reads shape timing, overruns and sustained cpuset utilisation, and an
      attempt that fails it cannot supply timing. `CAPACITY_FAILED` can come
      from sustained CPU utilisation alone, with every shape inside its
      deadline;
   5. **latency failure**: a `fail` row whose stage was clean and whose
      failed checks are latency or concurrency (a worker that missed a run
      included);
   6. **qualified**: none of the above, which requires a complete record, no
      replay refusal, a `TIMING_VALID` grade, and every required acceptance
      row passing.
3. A latency failure is a finding about that allocation under the probe's
   load. The three loads' ratios are reported beside it; they are not, by
   themselves, a statement about why.

**What a qualification plan needs.** An unsigned, latency-injected Go replay
case, whose `timeout_s` fits the probe's run with room: at the FourCast
deadlines the run is 1,070 s and `render` accepts a case from 1,190 s, so the
plan should state at least 1,800. The existing Go canary's 900 s is too
short.

### A run, and on the harness

The probe writes one line per request (phase, load, stage, worker, send,
connection-established, request-written, first-byte and last-byte times on its
monotonic clock, whether it opened a connection, HTTP status, entries, first
and last entry, whether the answer matched and why not, and the kind of
error), samples requests in flight, and writes a summary per stage. Achieved
concurrency is the exact time-average of requests in flight over the measured
window, from every request interval inside it. A request sent after the window
closes is drained and excluded. It never retries: a 5xx, a refused or reset
connection, a short read, a timeout or a wrong answer is a line saying so.

A probe job takes the place of one unsigned Go replay case.
`python -m benchmark.replay_probe_job render --plan PLAN --case TOOL:LABEL
--probe-image DOC --probe-plan FILE ...` renders that case's own Batch request,
as `campaign.py submit --dry-run` would, and replaces only the subject
runnable's image and command: the fixture staging, the server's argv and
environment, both cpusets, the machine and the run duration are the case's.
It refuses a probe plan derived from another fixture or layout than the
case's, sized for other deadlines, or whose design does not fit the case's
timeout; the worker checks the plan's fixture again before it sends anything.

The probe runs in **its own image** (`benchmark/probe/Dockerfile`): the pinned
toolbox, by digest and unchanged, plus the probe binary built with a pinned Go
toolchain. Putting the probe in the toolbox itself would change the toolbox
recipe and with it `platform_sha256` and every case identity; this way no
toolbox slice and no case id moves. `python -m benchmark.replay_probe_job
build-image` builds it from a clean checkout and labels it with the toolbox
digest, the probe sources' digest and the harness revision; `image-doc` writes
the document `render` reads. The probe is built at the toolbox's own revision,
so one revision names both; `render` refuses an image document derived from a
different toolbox than the case runs on, built at another revision, or naming
the toolbox itself as the probe image, and passes the toolbox's revision and
manifest digest to the worker, which refuses to run (and records why) unless
the image it is running in carries exactly that toolbox. The worker inside is
the toolbox's own, and the image build refuses a toolbox that predates it.
`render` trusts the image document's account of the image it names, as the
boundary above says; it does not inspect the registry. The worker drives the
replay evidence as the measurement worker does for a subject (readiness, the replay plan's declared warm-up, the `before` scrape,
the interval and cpuset sampler, the `after` scrape), runs the probe between
them in the subject's restricted environment, and publishes the probe's files
and a `probe-record.json` marker last, create-only.

**A probe record is not a measurement.** It says so (`record_type:
replay-probe`, `measurement: false`), it has no case identity and no ledger
row, and no report, roster or release reads it. It is written for every
outcome, whatever fails, as long as the worker can still write: `refused`
(another image, a plan for another fixture or deadlines, a plan that cannot
be staged or read), `failed` (the server not ready, the probe killed or
failing, the evidence that cannot be evaluated) or `complete`,
with its reasons, the server-side grade over the probe's interval and, when
complete, the client-side acceptance table. `render` prints the request and
submits nothing; submitting one is the next step.

### Acceptance arithmetic

`benchmark.replay_probe.acceptance` reads a probe summary against the
deadlines the server applies (declared, divided by the plan's `scale`) and
returns one row for every phase, load and shape the design requires, whether
or not the summary holds it. Its tolerances are delivery requirements,
parameters recorded in its output:

| check | default |
| --- | --- |
| injection seen | client median at least 0.98 × deadline |
| median within | client median in [0.98, 1.05] × deadline |
| p99 within | client p99 at most 1.15 × deadline |
| clean | no errors, no mismatches, no reopened connections, no unsolicited bytes, no 5xx |
| concurrency reached | achieved mean in flight at least 95% of the load's concurrency |
| client not bound | probe CPU under 80% of its allocation |

`clean` covers the whole stage, its warm-up and the requests sent after the
measured window included; latency statistics come from requests sent inside
the window only. A row is `insufficient` when its stage is missing or ran
another concurrency than the design's, it holds fewer than the design's
minimum observations, a latency statistic is missing or not finite, a
mandatory server meter (the HTTP request and error counters, the HTTP timer,
the shape timer, all registered at startup by v0.6.0
`internal/replay/server/server.go`) is missing, repeated or decreasing at a
boundary or changes by a fractional count, the server's HTTP timer and request counter
disagree, a shape overran more often than it was served, a clean stage's
server counts do not equal what the probe sent, the stage's own totals do
not add up (shapes against the window, the window and the requests sent
after it against the run and what was sent) or its latency statistics are
not ordered, the probe's CPU readings are missing, decreasing or do not
bracket the load outside both scrapes, no deadline was injected for the
shape, or the evidence is otherwise malformed; `void` only when the probe's
measured CPU use reaches the limit, because its latencies then measure the
client; `fail` when a check fails; `pass` otherwise. The overall verdict is `pass` only when every
required row passes: missing data never passes, and malformed evidence is a
verdict, never an exception. The probe writes its summary through a temporary
file and a rename, and a summary cut short anyway (an output limit, say) is
read as insufficient, by the worker and by the standalone
`python -m benchmark.replay_probe accept`. Each row also reports the
server's own shape-timer and HTTP-timer means, overruns and 5xx count over the
stage, and the server cpuset's busy share, for diagnosis. The table decides
nothing about the instrument by itself; what a qualification requires of it is
for the plan that runs one to state before it runs.

### What it adds, and what it still cannot see

**What it adds** to the server-side grade: the wait for an execution slot,
request parsing, rendering, sleep overshoot, the response write and the
loopback transport are all inside a client's send-to-last-byte time, and every
answer is checked entry by entry under concurrent load.

**What it still cannot see.**

- **It is a closed loop.** Each worker sends its next request only when its
  last one is answered, so when the server queues, the probe's own arrival
  rate falls with it: its percentiles describe completed requests at bounded
  concurrency, and they understate what an open arrival rate of the same
  nominal size would see (coordinated omission). It is not an arrival-rate
  experiment, and its percentiles are not those of one.
- **Starts are staggered, not simultaneous.** A tool that starts all its
  workers at once loads the server's admission differently in its first
  instants; the probe's stagger avoids measuring that burst rather than
  measuring it.
- **Request forms it does not send**: continuation tokens (so the server's
  continuation-anchor path is not exercised), a delimiter with `start-after`,
  page sizes other than 1 and 1,000, and any page of a delimiter listing but
  the first. Its requests repeat a fixed cycle, which the server's window
  cache sees.
- **It shares the VM**, the kernel and the loopback interface with the server,
  as a subject does. A loopback round trip is not a network path, and time a
  request spends in the probe's own runtime and kernel before its bytes leave
  counts as latency; the CPU check catches a saturated client, not every
  scheduling delay.
- **It replaces the subject**, so it qualifies the server at an allocation
  under the probe's load, not under any tool's.
- A plan's expectations hold for the one fixture digest it names, and no
  number from the probe says anything about S3.

The probe has been run only locally, against the released v0.6.0 image on a
shared four-vCPU development host serving a 50,006-key synthetic dataset, to
check that plan, probe, worker, record and acceptance work together end to
end, including against a deliberately overloaded server. That was a functional
check, not a run record, and it supports no statement about the server's
timing.
