# Benchmark plans

[`campaigns/`](campaigns/) holds the plans behind the published releases;
`manifest.json.groups` in each release names which plan a group ran.
[`examples/`](examples/) holds whole-bucket example plans from the August
2026 live pass (`noaa-ghcn-pds`, `noaa-rtma-pds`) and the local repeatability
canary; none of those buckets appears in a release, and the plans stay as
worked examples for `plan_cli` and the tests. [`canaries/`](canaries/) holds the
small runner qualifications: signed stdout, unsigned stdout, and native-file
capsule paths against replay, plus representative shapes against ordinary S3.
The replay one that runs at HEAD is
[`canaries/go-replay/`](canaries/go-replay/noaa-nws-fourcastnetgfs-pds.yaml),
on the Go server; `runner-replay-canary.yaml` is the Java-era one and is refused
at render. The replay plans the 2026-09 release binds are refused earlier, at
load.
[`campaigns/`](campaigns/) holds the capacity, tuning, and measurement plans
that make up an actual campaign; treatment and stage directories allow one
bucket to have multiple plans without weakening the filename-to-bucket guard.
The 2026-12 functional screen's plans
([`docs/methodology.md`](../../docs/methodology.md), the 2026-12-16 screening
and addenda changes and the dated changes after them) are bound to the
`2026-12-functional-screen` release and frozen at its tag,
`release/2026-12-functional-screen`: they keep their bytes here and are
refused at load, and the tag is where they run
([`../docs/publishing.md`](../docs/publishing.md#freezing-a-release-at-its-tag)).
Each sits in a stage directory with its fixture audit beside it: three
selection rungs,
[FourCast](campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml),
[NARA](campaigns/nara-replay/go-screen/nara-1950-census.yaml) and
[flat](campaigns/real-changesets-replay/go-screen/real-changesets.yaml); their
addenda (`go-screen-addendum-<what>/` beside each rung's plan, for a cell or a
tool added after the rung was written, such as
[`fourcast-replay/go-screen-addendum-s7cmd-depth/`](campaigns/fourcast-replay/go-screen-addendum-s7cmd-depth/noaa-nws-fourcastnetgfs-pds.yaml)
and
[`fourcast-replay/go-screen-addendum-daft/`](campaigns/fourcast-replay/go-screen-addendum-daft/noaa-nws-fourcastnetgfs-pds.yaml));
the replay build's qualification in
[`nara-replay/instrument-qualification-8506a81af0be/`](campaigns/nara-replay/instrument-qualification-8506a81af0be/);
the post-selection diagnostic in
[`aws-public-blockchain-replay/post-selection-diagnostic/`](campaigns/aws-public-blockchain-replay/post-selection-diagnostic/aws-public-blockchain.yaml);
the controls and revisits in
[`fourcast-replay/screen-controls-20261217/`](campaigns/fourcast-replay/screen-controls-20261217/noaa-nws-fourcastnetgfs-pds.yaml)
and
[`nara-replay/screen-controls-20261217/`](campaigns/nara-replay/screen-controls-20261217/nara-1950-census.yaml);
and the live-S3 stage in
[`fourcast-live/`](campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml).
The layout is the one to follow: a cell added to a stage after it has run
goes in an addendum plan in its own stage directory, so the plan that has
data keeps its bytes and its case ids, and running any of these again
against today's capsules means writing a new plan. The separate diagnostic
revisit on [NBM](campaigns/nbm-replay/go-screen/noaa-nbm-grib2-pds.yaml)
still renders at HEAD but was never dispatched: the scale extension's s7cmd
cell (below) replaces it. The timed comparative stage on NARA (the methodology's
"A timed comparative stage on NARA — 2026-12-17") is in
[`nara-replay/timed-20261217/`](campaigns/nara-replay/timed-20261217/calibration-candidate/nara-1950-census.yaml):
a canary, the old side of the replay build's qualification for the stage
(`qualification-v0.6.0/`, which differs from `calibration-candidate/` only in
the replay image), and the two calibration arms (`calibration-candidate/` and
`calibration-control/`, which differ only in the server's allocation). Those
have run: the records are
[qualification](../../receipts/nara-timed-qualification-20261217/RECORD.md)
and [calibration](../../receipts/nara-timed-calibration-20261217/RECORD.md).
Its [measurement plan](campaigns/nara-replay/timed-20261217/measurement/nara-1950-census.yaml),
written from the methodology and committed with the calibration record it
depends on, has run too:
[measurement record](../../receipts/nara-timed-measurement-20261217/RECORD.md).
Beside them, `default-width-candidate/` and `default-width-control/` hold
the stage's addendum (the methodology's "The timed NARA stage: the
documented default where the exception substituted"): Swath at its default
width, 64, as diagnostic rows reported apart from the stage's comparison.
The blockchain timed stage (the methodology's "A timed stage on the
blockchain fixture — 2026-12-17") is in
[`aws-public-blockchain-replay/timed-20261217/`](campaigns/aws-public-blockchain-replay/timed-20261217/calibration-candidate/aws-public-blockchain.yaml):
its two calibration arms, on the released v0.6.0 image, which differ only in
the server's allocation, and its measurement plan, written with its
calibration record, under
[`campaigns/timed-blockchain-2026-12.terms.yaml`](campaigns/timed-blockchain-2026-12.terms.yaml).
It has run: the records are
[calibration](../../receipts/blockchain-timed-calibration-20261217/RECORD.md)
and [measurement](../../receipts/blockchain-timed-measurement-20261217/RECORD.md).
Its measurement block 1 ran; blocks 2 and 3 were not dispatched, by the
owner's decision.
The scale extension (the methodology's "A scale extension: four single
diagnostics — 2026-12-17"), four single diagnostic attempts under
[`campaigns/scale-extension-2026-12.terms.yaml`](campaigns/scale-extension-2026-12.terms.yaml),
is in
[`nbm-replay/scale-extension-20261217/`](campaigns/nbm-replay/scale-extension-20261217/noaa-nbm-grib2-pds.yaml)
(Swath, DataChain and s7cmd on NBM) and
[`aws-public-blockchain-replay/scale-extension-20261217/`](campaigns/aws-public-blockchain-replay/scale-extension-20261217/aws-public-blockchain.yaml)
(rclone's walk on the blockchain fixture); it has run too:
[record](../../receipts/scale-extension-20261217/RECORD.md).
Like the screen's, these three stages' plans are bound to their releases,
`2026-12-nara-timed`, `2026-12-blockchain-diagnostics` and
`2026-12-scale-extension`, and frozen at each release's tag,
`release/<release-id>`: they keep their bytes here, are refused at load, and
run from the tag.
The live scale stage (the methodology's "A live scale stage: five single runs
of Swath on live S3 — 2026-12-18"), five single unsigned Swath runs on the
five public buckets of the 2026-09-03 series under
[`campaigns/swath-live-scale-2026-12.terms.yaml`](campaigns/swath-live-scale-2026-12.terms.yaml),
is in
[`swath-live-scale-20261218/`](campaigns/swath-live-scale-20261218/janelia-cosem-datasets.yaml),
one plan per bucket; it has not run. The Java-era plans for the same buckets,
in `swath-real-s3-peak/`, keep their bytes.
Every other campaign plan is Java-era and refused.
A plan is execution intent, not a history folder; superseded diagnostic rungs
stay in Git and their receipts/notes rather than accumulating here.

```
python -m benchmark.plan_cli --bucket noaa-ghcn-pds
```

expands a plan and prints every case it generates. It contacts nothing and
writes nothing, so it is the way to review a campaign before submitting one.

## A plan is not a registry entry

`data/registry.toml` binds a bucket to a reference manifest for the
verification lineage. Nothing in the attempt path reads it, and a benchmark
bucket has no manifest, so a plan is self-contained: bucket, region, roster,
allocation, and cases all live in the one file.

## A plan is intent; a campaign is an execution

A campaign runs one or more plans with its image set frozen, and receipts group
under the campaign that produced them. That is why a plan carries no campaign
ID, no image digest, and no date.

See [`../README.md`](../README.md) for campaign submission, reconciliation, and
reporting. The campaign's SQLite ledger is authoritative controller state and
must be retained and backed up; it is not interchangeable with result evidence.

The current benchmark policy is `reps: 1`: one scheduled run per case, on one
fresh Batch VM with one task. The plan schema retains `reps` as an explicit
schedule field, but published campaigns do not raise it without a dated
methodology change. There are no cold/warm arms. The timed NARA stage keeps
`reps: 1` and takes its three measurements per configuration as three blocks
of separate launches, with `submit --repeat` after the first, in the orders
its methodology change registers.

## A screen's declarations sit beside its plan

The screening rules ([`docs/methodology.md`](../../docs/methodology.md), the
2026-12-16 screening and addenda changes) leave a rung's plan to name, before
it runs, its staged count and any per-mode exclusion, which modes accumulate
their listing, and which are single continuation chains. A plan states them in
its header for a reader, and in `<bucket>.rules.yaml` beside it for the
[rule calculators](../docs/running.md#screening-rule-calculators): the staged
count (the manifest's total for a SeekParquet fixture, which the calculators
re-read; the audited count otherwise) with its exclusions, the accumulating
modes, and the serial modes with the claims they cite. Nothing else is in it.

A rules file is not a plan and nothing loads it as one; no plan carries a key
for it, so writing it moves no case identity. Its `plan_sha256` binds it to the
plan bytes it was written against, and the calculators refuse it once the plan
changes, until the two are reviewed together again. The FourCast rung's file
was written after that rung ran, as a transcription of the header committed
before it; every later one is written and reviewed with its plan, before its
data.

The campaign's own terms (the draw seed, the two ceilings and the provisioning
allowance) are in
[`campaigns/screen-2026-12.terms.yaml`](campaigns/screen-2026-12.terms.yaml),
which a test checks against the methodology's dated ceiling change. The
timed NARA stage runs in a ledger of its own under
[`campaigns/timed-nara-2026-12.terms.yaml`](campaigns/timed-nara-2026-12.terms.yaml),
the remainder of the campaign's ceilings, checked the same way against that
stage's change.
[`spot-rates.yaml`](spot-rates.yaml) holds the hourly Spot rates the reserve
calculator prices with: dated estimates, overridden per run with `--spot-rate`.
Its `n4-highcpu-64` rate is an operator-supplied estimate awaiting the owner's
confirmation, flagged on its line.

## Most tools just run

A tool that runs once, at its usual mode, on the plan's own allocation says
nothing a plan needs to spell out. Writing the name and stopping is the whole
declaration:

```yaml
tools:
  aws-cli:
  s5cmd:
  rclone:
```

The mode each one runs lives in [`tools.yaml`](tools.yaml), because a tool's
representative mode is a fact about the tool rather than about any one bucket.
Restating it per plan would mean the same active-roster lines in every file, drifting
apart one edit at a time. A test checks each default against the adapter that
implements it, so an adapter rename cannot leave it stale.

Losing a level of indentation on a `cases:` makes it a sibling of the tool
rather than its body. That is refused — as an unregistered tool with no default
mode — rather than quietly running the tool once.

## A layer and a row

A plan has two shapes, and every key in it belongs to one of them.

A **row** — one entry in a tool's `cases` — states what one case *is*: `mode`,
`signed`, and the allocation (`vcpus`, `memory_gb`, `container_memory_gb`).

A **layer** — `defaults`, or a tool's own body — states what every case under it
*inherits*: `signed` and the allocation again, plus the schedule (`reps`,
`timeout_s`). Never `mode`: each registered tool has its own mode vocabulary, so
nothing above a row has a mode to state. A tool body is therefore `defaults`
plus `cases`.

A row carries only what the ID and the fingerprint can *both* see, which is what
keeps `timeout_s` out of one: it is in the fingerprint but not the ID, so two
rows differing only there would render one ID and two fingerprints — two
non-comparable runs filed into one case directory.

### A plan may state the backend it measures against

A plan whose target is a real bucket says nothing about a backend: the backend is
S3. A plan served by the swath replay server states one, because the server *is*
what every case here is measured against, and two runs against differently
configured servers are two measurements rather than one.

It splits by what varies. The plan-level `replay:` block holds what does not:

```yaml
replay:
  capacity_status: uncalibrated
  server_implementation: go       # the only server this harness launches
  server_image_uri: ghcr.io/varveio/swath-replay@sha256:<64 hex>
  fixture_uri: gs://<bucket>/fixtures/<name>/part-*.parquet
  fixture_sha256: <64 hex, see below>
  serving_mode: sorted            # always stated; the Go server serves nothing else
  latency_model:
    deadlines_ms: {worker_page: 107, pivot_probe: 41, structure_probe: 49}
    scale: 1.0
    jitter: none
```

The instrument is the Go `swath-replay` server
([`docs/instrument.md`](../../docs/instrument.md)), and a plan states it:
`server_implementation: go`. A replay block without that line is a Java-era
plan. If the 2026-09 release binds it, it is refused at load. Otherwise, if it
is valid against the current roster and adapters, it still loads, so
`plan_cli` can show it and recorded attempts stay readable, but every submit,
dry run and retry refuses to render it; an older plan may instead fail earlier
on roster or capsule checks, with a message that does not name the tag. Both
tag-naming refusals name the
`release/2026-09-scale-diagnostics` tag, where the Java launch path lives on
([`../docs/publishing.md`](../docs/publishing.md#freezing-a-release-at-its-tag)).
Spelling `server_implementation: java` is refused: absent already means that.
Stating Go is also a claim about the image: a Go case renders only with a
digest listed in `APPROVED_GO_REPLAY_IMAGES` (`benchmark/src/benchmark/replay.py`,
today the v0.6.0 index digest), so adopting a new server release is a reviewed
one-line change. The same list gates `benchmark.fixture_bundle --replay-image`.
A latency `scale` divides each deadline, as the server does; a deadline served
as under 1 ms is refused.

The other explicit treatment is no injection:

```yaml
  latency_model: none
```

A plan may also declare a **warm-up** the worker drives after the server is
ready and before the `before` metrics snapshot, so the requests warm the
server's JIT, reader pools, and page indexes without entering any treatment
meter:

```yaml
  warmup:
    structure_probes: 2000   # breadth-first delimiter walk from the fixture root
    pivot_probes: 200        # max-keys=1 at keys the walk returned
    worker_pages: 200        # max-keys=1000 at the same anchors
    in_flight: 64
```

A warmed server is a different instrument from a cold one, so the block is part
of the treatment identity; omitting it means none and leaves earlier identities
unchanged. The worker records the counts actually issued, the wall-clock spent,
and whether the phase was truncated in `replay_evidence.warmup`.

The latency treatment is a **measurement, not a preference**. A fixed model
adds the fixture's measured per-request latency profile; `none` measures the
subject and replay server without that delay. They impose different demand on
the server and therefore have different case identities. The fixture's
profile comes from the report of the Swath run that captured it:
`fixture_bundle` reads that report's `probe_latency` block, whose call classes
are exactly the replay server's shape classifier. That block is a field of the
Java implementation's report (`_swath_summary.json`, which the 2026-09
captures wrote); the Go implementation's run report at v0.6.0 does not carry it
([upstream's CLI inventory](https://github.com/varveio/swath/blob/v0.6.0/docs/internals/cli-inventory.md)),
so a fixture captured with the Go build has no profile for `fixture_bundle` to
read. When fixed injection is intended, read the honest profile from the
fixture rather than picking one. Note the direction the dial
moves: demand on the server scales inversely with the profile, so a profile
chosen because the server can meet it is a profile that hides an undersized
server. No other scalar or incomplete fixed mapping is accepted.

What *does* vary per case is how much machine the server gets, so those are
ordinary row fields, prefixed `replay_` and resolving through the same three
layers as every other allocation:

```yaml
defaults:
  vcpus: 16                        # the box, as always
  memory_gb: 64
  container_memory_gb: 40          # subject cgroup ceiling
  subject_vcpus: 7
  replay_vcpus: 8                  # the server's cpuset, and GOMAXPROCS
  replay_memory_gb: 16             # the server container's hard ceiling
  replay_parquet_connections: 64   # --parquet-connections: concurrent page decodes
  replay_max_concurrent_requests: 512  # at least 8
  replay_prefetch: true            # --prefetch-window-rows 12500, or 0 for off
  replay_prefetch_max_windows: 192 # --prefetch-max-windows
  replay_heap_percent: 75          # GOMEMLIMIT, as a share of replay_memory_gb
  # Optional; each is rendered and enters the identity only when stated.
  replay_response_buffer_budget_bytes: 1073741824  # --response-buffer-budget
  replay_list_index: true          # --list-index (the server's default is on)
  replay_list_index_max_bytes: 67108864            # --list-index-max-bytes
  replay_list_index_max_changes_per_page: 64       # --list-index-max-changes-per-page
```

`replay_heap_percent` kept its name from the Java server, where it sized the
heap; for Go it sets `GOMEMLIMIT`, the soft limit that paces the runtime's
garbage collector, while the container ceiling stays the hard one. The four
optional fields are Go flags: omitted, the server applies its own default and
the field is absent from the identity. The listing index applies only to a
SeekParquet dataset fixture; over Java-era parts the server reports it
`unsupported`. `replay_list_index_max_bytes` or `replay_list_index_max_changes_per_page`
with the index off is refused. `replay_list_index_max_changes_per_page` (the
directory changes a key page may hold and still be indexed; the server's
default is 8) resolves only on an image whose allow-list entry takes it, which
v0.6.0's does not; raising it indexes more entries, charged to
`replay_list_index_max_bytes`.

The replay block may also state `head_object: true`, for a server that answers
`HEAD` on the S3 route (rendered as `--head-object=true`; only on an image
whose entry takes it, and stating `false` is refused: omit it). With latency
injected the server will not start without a HEAD deadline, and the harness
refuses the plan the same way: state `latency_model.deadlines_ms.head_object`
(milliseconds, `0` for no delay); there is no default. A `head_object`
deadline without `head_object: true` is refused, as the server refuses it.
HEAD is not a graded shape.
`replay_delimiter_connections` is a Java-era field: it still parses in a
recorded document and is refused for Go.

`vcpus`/`memory_gb` keep meaning **the box**. `container_memory_gb` is the
subject ceiling; `subject_vcpus` and the replay fields are the independent
allocations. When the subject has a ceiling, the remaining host CPU and memory
are derived and each must be positive — host reserves are not separately
authored identity inputs. Omitting `container_memory_gb` also omits the subject
cgroup limit for a replay diagnostic. The CPU remainder is still derived, but
there is then no guaranteed host memory headroom; resolved plans and reports
label it `unreserved` rather than inventing a reservation.
Reader-pool size and request-admission width are separate fields, and
`replay_prefetch` is a YAML boolean rather than an integer shorthand.
`replay_prefetch_max_windows` defaults to 96 when omitted, the Java server's
default, kept so recorded identities hold; the Go server's own default is 192.
State it explicitly in a Go plan.

`capacity_status` is a simple plan fact, not another control surface:
`uncalibrated` permits diagnostic replay work only, while `calibrated` permits
replay measurements. Set it to `calibrated` only after a real diagnostic
capacity canary has a committed receipt for this backend and allocation family.
That receipt must show the common allocation passing the delivered-treatment
gate in [`docs/methodology.md`](../../docs/methodology.md) for the heaviest
included client shape, plus a paired materially overprovisioned replay control
whose subject wall time agrees within the predeclared uncertainty band. A
calibrated measurement that does not itself classify `TIMING_VALID` is retained
as functional evidence but reporting refuses it as a timing.
Replay plans carry no correctness manifest: the worker counts rows in-container,
retains logs and `result.json`, and routine reporting reads that marker only.
Native product upload is an operator opt-in, not a plan axis.

A Go plan stages its fixture: the released image holds the binary alone, so
`fixture_uri` is required. (A Java-era document may still state
`fixture_sha256` alone for an image-bundled fixture.) `fixture_uri` takes one
of two layouts:

- **Java-era sorted parts**: one exact Parquet object or the bounded multipart
  shape `gs://.../part-*.parquet`; broader wildcards are refused. The digest
  is over the UTF-8 bytes of the sorted `name<TAB>size<TAB>file-sha256<NEWLINE>`
  manifest rows. The Go server reads these through its legacy reader, which
  Swath plans to delete once fixtures are re-listed as SeekParquet datasets.
- **A SeekParquet dataset**, named by its `gs://.../manifest.json` (no other
  spelling, so one dataset has one identity). The digest is the SHA-256 of the
  manifest's bytes; the manifest names every part's path, size and SHA-256.
  Staging fetches and checks the manifest first, then fetches only the parts it
  names into `data/`, and checks each one against it. As a restriction of this
  harness, only a listing's whole first snapshot is accepted: a refreshed
  manifest (`extensions.swath.initial_manifest_sha256` or `refreshed_ranges`,
  in any letter case) or a sliced part (`first_row`/`file_rows`) is refused,
  because such a layout can select rows other than every row of its files (a
  sliced entry may also select them all). The Go replay store would open these
  through SeekParquet's `OpenDataset`; it does not apply Swath's own
  first-snapshot check. Part paths outside `data/<name>.parquet` and symlinks
  (the root included) are refused too. Local identity and staging run one
  check (`benchmark.seekparquet_check`). Companions (the s3-fast-list hints,
  the s5cmd shards) sit beside `manifest.json`.

An exact object needs `storage.objects.get`; expanding the bounded part set
also needs `storage.objects.list` plus `storage.objects.get` for its matches.
Worker IAM currently grants broader bucket-wide object administration. The
staging runnable recomputes the digest after download and before starting the
replay server, so mutable storage cannot silently change a case. Generate the
value from an already staged directory (a dataset is recognised by its
`manifest.json`) with:

```sh
uv run python -m benchmark.replay_fixture /path/to/fixture
```

#### Fixture preparation and sorted eligibility

Fixture identity and sorted-serving eligibility are separate checks.
`fixture_sha256` proves which files were staged; it does not prove that the
replay server may use its sorted path.

The Go server opens two things sorted: a SeekParquet dataset, and Java-era
parts written by Java Swath's `--sort` (or its `sort-fixture`), which carry a
sortedness stamp in their footers. Anything else is refused when the server
opens it, with the reason: a DuckDB `ORDER BY`/`COPY` rewrite, foreign Parquet
or an unstamped capture does not become servable because a row scan finds its
keys in order (the runner canary's synthetic part is refused with `no_stamp`).
Transform such input once with v0.6.0's `swath-replay sort-fixture --capture
PATH --output DIR`, which writes a SeekParquet dataset; it holds the capture in
memory (about 300 bytes a row), so it suits captures of a few million rows
([Swath v0.6.0 replay documentation](https://github.com/varveio/swath/blob/v0.6.0/docs/internals/swath-replay.md)).
A SeekParquet dataset written from 2026-11-05 to 2026-11-08 (format 2) is not
served; re-list it.

Whether a fixture is a Java-era `--sort` capture is the fixture's own record,
not something to assume: in the 2026-09 release three fixture entries name
Swath (its Java implementation, now the retired record at
[`tools/swath-java/`](../../tools/swath-java/README.md)) as their capture tool
and four carry no capture metadata.

`benchmark.fixture_bundle` does not infer that physical-order fact from replay
startup. Before generating companions or uploading a new bundle, it scans raw
BLOB keys in lexicographic part-filename and physical row-number order, fails on
an adjacent descent or duplicate (including a part boundary), reconciles the
scan's row count with the aggregate fixture analysis, and records every part's
count and first/last key in `fixture.json.physical_order_validation`. It then
starts sorted replay as a separate `sorted_serving_validation`; readiness proves
that the pinned server accepts the stamped parts, not that an unscanned input
was ordered. Existing staged fixture bytes require a separately retained audit
if they predate schema 2 rather than gaining this claim retroactively.

The staged-fixture branch remains `VERIFIED: no` as a qualification. There
is now diagnostic evidence that it runs on Batch: the FourCast rung of the
2026-12 screen staged its SeekParquet dataset by manifest, and all twenty of
its attempts with bound evidence record the server ready
([`receipts/fourcast-go-screen-20261216/`](../../receipts/fourcast-go-screen-20261216/README.md)).
Those are diagnostic rows, so a dedicated staging canary and the capacity
calibration a measurement needs are still required. Do not treat an
image-bundled replay canary as qualifying the branch.

A `replay_*` key in a plan with no `replay:` block is refused, and so is a
`replay:` block whose defaults do not size a server: a plan states its backend
completely or not at all.

### `config` is the one nested map

Everything else a row states is a flat scalar. A row may also carry `config`, a
mapping of the capsule-declared keys the study reserves no row field for:

```yaml
some-tool:
  cases:
    - {mode: list, config: {page_size: 500}}
```

A reserved axis stays a first-class row field — `concurrency` and `segments`
are, because a report reads those columns across tools. s3-fast-list's hinted
path states both flat:

```yaml
s3-fast-list:
  cases:
    - {mode: list-hinted, segments: 16}
```

`config` is for a knob that is one tool's own business and no axis describes.
It is the common extension path for every capsule, not a Swath exception. A
tool may expose one argument or twenty; tuning depth can differ while the runner
continues to transport, hash, and record every tool's config identically.

Its keys are folded into the case's config blob *before* the capsule sees it, so
the capsule's own refusal still runs over them: a key it never declared in
`CONFIG_KEYS`, or one its mode declares `Fixed`, is refused there rather than
quietly forwarded. A key with a row field of its own — `mode`, `concurrency` — is
refused inside `config`: one way to say each thing.

These keys are hashed and rendered into the case label exactly as a row field is,
so two rows differing only in a `config` value are two cases rather than one
refused duplicate.

### Signing is the capsule's fact, not the plan's preference

Whether a request is signed says nothing about whether the bucket is private —
every target here is public. It is a fact about the subject: several of the
registered tools have no unsigned request path, and one (minio-mc) resolves credentials
from a static alias and cannot carry a per-request one. So each capsule declares
what it can issue, and the plan does not get to overrule it:

- no unsigned path → the case signs;
- cannot sign → the case lists unsigned;
- both available → **unsigned**, unless a row or layer says `signed: true`.

Unsigned is the default for a tool that can do either because signing adds a
signature to every one of roughly a thousand requests, which is a different
measurement — and the cheaper one is the better baseline. A `signed:` that
contradicts what the capsule declared is refused rather than ignored, which is
the failure this replaced: six attempts in the first campaign recorded
`authenticated` and ran unsigned.

A signing case needs an identity, not a flag, because it runs under the service
account that may read the credential. The plan states one top-level `auth_role`
naming it — today `public-read`, matching `aws-s3-public-read-user` in the
estate. A plan whose roster resolves any case to signing without an `auth_role`
is refused.

## Cases are an ordered union

The `swath` examples below use the retired Java capsule's mode names and
illustrate plan syntax only. That capsule is the record at
[`tools/swath-java/`](../../tools/swath-java/README.md); the registered `swath`
is the Go implementation at [`tools/swath/`](../../tools/swath/README.md),
whose modes are `list-tsv`, `list-tsv-zst` and `list-dataset`, so the examples
will not resolve as written. The plans that ran the Java capsule are bound to
the `2026-09-scale-diagnostics` release and are reproduced at its tag.

Each entry in `cases` is either one literal row or an explicit `product`
generator. Entries form an ordered union and each generator expands in place.
Literal rows stay the direct way to describe ragged cases:

```yaml
swath:
  cases:
    - {mode: recursive-tsv, container_memory_gb: 4}
    - {mode: recursive-parquet, container_memory_gb: 4}
    - {mode: recursive-parquet-sorted, container_memory_gb: 2}
    - {mode: recursive-parquet-sorted, container_memory_gb: 4}
```

Rows are ragged: a row states what differs and inherits the rest, which is how
the one mode that cares about memory gets swept without its siblings restating
an allocation they were happy with. A row may even omit `mode`, taking the tool's
usual one, so a sweep over allocation alone is one line per case:

```yaml
s5cmd:
  cases:
    - {vcpus: 2}
    - {vcpus: 8}
```

Values resolve in three shallow layers, nearest statement winning:
`defaults` → the tool → the row. Every level is a flat table of scalars, so
there is no nesting for a merge surprise to hide in.

Use `product` when independent axes should multiply. Its row-field values are
non-empty lists; a list on a literal row remains invalid, so multiplication is
never inferred from YAML type:

```yaml
swath:
  cases:
    - {mode: recursive-tsv}
    - product:
        mode: [recursive-parquet, recursive-parquet-sorted]
        zip:
          - {vcpus: 2, memory_gb: 4, container_memory_gb: 2}
          - {vcpus: 2, memory_gb: 4, container_memory_gb: 4}
          - {vcpus: 4, memory_gb: 8, container_memory_gb: 8}
```

`zip` is one optional correlated factor inside a product. It is a non-empty
list of atomic mappings with the same two or more row fields. The example
therefore asks for 2 and 4 GiB ceilings on the `2×4` machine, but only the 8 GiB
ceiling on the `4×8` machine; it never manufactures a `4×8` case with a low
ceiling. Zipped fields cannot also be independent axes. Unknown fields,
inconsistent zip mappings, duplicate zip choices, empty axes, and duplicate
resolved cases are refused.

Expansion order is deterministic and does not depend on YAML mapping order.
Zip choices are the outermost factor. Independent axes follow in canonical row
field order (`mode`, `signed`, `vcpus`, `memory_gb`,
`container_memory_gb`), with the rightmost advancing fastest. In the example,
each zipped allocation contains both modes. Expansion happens before the
ordinary three-layer inheritance, so an omitted generator field inherits
exactly as it does in a literal row. A value in an atomic zip row is still a row
value: the `container_memory_gb: 8` choice above overrides a lower global
default for just those expanded cases.

This is authoring sugar within spec v2: resolved case IDs, fingerprints, and
campaign attempts contain ordinary rows, never the generator structure. There
is still no plan-level sweep — one `defaults` row and a list of them mean the
same thing at one entry and diverge silently at the second, so a list there is
refused.

## A plan asks for a shape, not a machine type

A layer or a row states `vcpus` and `memory_gb`; [`instances.yaml`](instances.yaml)
says which machine type that pair is. A plan therefore never names a provider's
catalogue, and a new machine generation is one edit there rather than one per
case. A shape the catalogue does not offer is refused while resolving, rather
than when Batch rejects the job.

## The box and the process are different questions

`vcpus`/`memory_gb` buy a machine. `container_memory_gb` is a ceiling on top of
it — a real cgroup limit, passed as `docker run --memory` (Batch takes extra
docker flags through a container runnable's `options`). It is the only figure
here a running program is known to feel: Cloud Batch documents its per-task
`memoryMib` as a scheduling input — machine-type compatibility, and how many
tasks share a VM — and says nothing about enforcing it at runtime. Treat that
as undocumented rather than settled until one throwaway job confirms it.

So a memory sweep should move the ceiling, not the machine:

```yaml
swath:
  cases:
    - {mode: recursive-parquet-sorted, container_memory_gb: 2}
    - {mode: recursive-parquet-sorted, container_memory_gb: 4}
```

The declared shape stays identical across those two cases — same machine type,
cores, and memory, with each attempt alone on a fresh VM — and the ceiling
reaches sizes no machine type sells. Omitting
`container_memory_gb` means no ceiling: the container sees the whole box. A
ceiling larger than the box is refused, since it would constrain nothing.

How much of that a managed runtime may use as heap is set once, in
[`tools.yaml`](tools.yaml) beside the policies it configures — **not** in a
plan. Only s3p's V8 is told today (the retired Java Swath's JVM was the other);
the Go, Rust and Python tools have no such ceiling, so a per-bucket setting
would be a knob most cases ignore and every plan restates. It matters at all because both runtimes default
to a *fraction* of the memory they can see, so leaving them alone would make the
runtime own heuristic the independent variable rather than the memory the case
asked for.

Every tool with a `build/image.json` must appear under `tools` or `exclude`
with a reason. A tool retired from every future benchmark belongs in the shared
`exclude` list in [`tools.yaml`](tools.yaml), not repeated in every bucket. A
plan may still exclude an active tool for a plan-specific reason. A tool that is
simply absent from both layers is a validation error — registering a subject and
forgetting a bucket should not look like a decision to skip it.

A tool registered after a plan was written is the one exception, because that
plan cannot mention it without an edit, and a plan with data stays as it ran.
Registering a tool therefore adds one entry to
[`late-registrations.yaml`](late-registrations.yaml) naming the tool, a reason,
and every plan that predates it, each by path and by the SHA-256 of its exact
bytes (the `plan_sha256` the plan's rows would carry). The entry is generated,
not written by hand:

```
uv run python -m benchmark.plan_cli --late-registration obstore
```

prints, for the current commit, one item to paste under `late_registrations:`
(replacing the `[]` for the first one):

```yaml
  - tool: obstore
    reason: registered after these plans were written; it enters each rung that has run through an addendum
    plans:
      - path: benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml
        plan_sha256: 6f01d6e891cab4396cb911d30d8ed299fb26eb7594a1c8a5192789cb531b9d5d
      - ...
```

The list is every plan that loads at the registering commit and does not run
or exclude the tool. A plan bound to a frozen release is refused at load and is
not listed; an addendum written in the registering commit runs the tool, so it
is not listed either. Alongside the entry, the registering change adds one
addendum plan (`go-screen-addendum-<tool>/`, above) for each rung that has run
and that the tool enters. It never edits an existing plan.

What the check then guarantees: an exemption covers exactly the files it lists,
at exactly the bytes it lists. Any other plan, whether new or a listed one whose
bytes have changed, must run or exclude the tool itself. A listed plan whose
bytes change is refused by every roster check until its entry is regenerated,
so an exempt plan that has run keeps its bytes mechanically, not only by
convention. `check_roster` also refuses a listed plan that runs or excludes the
tool, an entry for an unregistered tool, a path that does not exist or is
reached through a symlink, and a key written twice. What it cannot tell is
whether a plan listed in the same change that adds it truly predates the tool:
that is the reviewer's to see in the diff. `resolve-plan` prints each exemption
that applies, beside the plan's exclusions. Nothing else reads the table: no
case id, image set, receipt or release row hashes it.

## A row has a label; identity is minted at submit

A row's derived label (`recursive-parquet-sorted.container_memory_gb-2`) is a
reviewer's handle: it is built from the *union* of the keys a tool's rows
state, so a ragged row set still labels one tool in one shape — a row that
omitted a key renders the value it inherited, and `container_memory_gb-none`
is the ceiling nobody set. The label is also what refuses two rows that
resolve to the same thing.

The label is not the identity. What a case *is* — the `case_id` a ledger row
and an evidence prefix carry — is a hash over everything that can change the
measurement, minted at submit when the tool and platform slices are known.
A plan never states or predicts it; `--dry-run` prints it. What goes into
that hash, and what deliberately stays out, is
[`../docs/identity.md`](../docs/identity.md); where it is recorded is
[`../docs/model.md`](../docs/model.md).

`reps` allocates attempts of one case — how many times we ran something is
not part of what we ran. `timeout_s` is a hash input, because it can truncate
a run and change the result.

## Where the evidence goes

One attempt owns one authoritative prefix, computed from its row rather than
discovered by listing:

```text
gs://<results-bucket>/<suite>/<target-bucket>/<tool>.<hash>.s<attempt>/
  result.json
  stderr.log.gz
  stdout.log.gz        -- only when stdout is a log
  native/listing.txt   -- the product, named for what is in it
```

**The product is a file the mode declares, and stdout is a log.** Most of the
registered subjects only print, so the worker lands fd 1 in the declared
file and there is no separate stdout capture at all — those bytes *are* the
product. Those with an output of their own (`s3-fast-list`, daft's launcher,
`swath` in its file and dataset modes, `datachain`'s catalog in
`read-storage-snapshot`, and `disky`'s dataset directory; `swath list-tsv`
and `datachain list-storage-tsv` print) are pointed at the
same path by their capsule, and their stdout uploads beside it as the log it is. `result.json` records which channel applied, so no reader infers it
from which files happen to be there —
[`../docs/model.md`](../docs/model.md) § *What an attempt publishes* has the
block, and [`../docs/capsule-contract.md`](../docs/capsule-contract.md)
§ *The product travels on a declared file* has the rule.

Writes are create-only, `result.json` uploads last and is what makes an
attempt complete, and the evidence names the row it belongs to — the binding
rules and their reasons are [`../docs/model.md`](../docs/model.md)
§ *Object layout*. Create-only writes refuse a second execution merging into
a first; they do not seal evidence against replacement by credentials with
broader permissions — see
[`Attempt evidence is create-only`](../README.md#attempt-evidence-is-create-only).
