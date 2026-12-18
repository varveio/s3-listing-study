# s3-fast-list

[s3-fast-list](https://github.com/aws-samples/s3-fast-list) is an AWS Samples Rust tool that lists an S3 bucket through ListObjectsV2 and exports the object metadata to a Parquet file.
Its distinctive trick is to split the keyspace into byte-range slices — supplied as a hints file — and list those slices concurrently instead of walking one serial pagination chain.
This page now tracks unmodified upstream at commit `f36fe97`, which includes the `--no-sign-request` option this study's maintainer contributed upstream; the receipts here and the `2026-09-scale-diagnostics` rows came from the study's earlier fork build of that same source tree (`6c72f59`).

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed FourCast with the staged count in all three configurations; not carried further (rules 2 and 3; assisted modes).
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md).
s3-fast-list ran as version 1.1.0 in two adapter modes: `list`, serial, and
`list-hinted-fixture` at widths 16 and 100 on 1,000 cut-point segments the
harness supplied.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `list` | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `s3-fast-list.a0096d44a5ba.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `list-hinted-fixture` c16 | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `s3-fast-list.330a0615f9a1.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `list-hinted-fixture` c100 | diagnostic | completed, 4,081,170 / 4,081,170 | `INSUFFICIENT_EVIDENCE` | `s3-fast-list.be461f30ca65.s1` | `2026-12-functional-screen` |

One table row groups the attempts that share a fixture, configuration, purpose,
outcome and grade; each attempt's role (rung, control, revisit, instrument
qualification, calibration arm or measurement block) is in its release's report.
"a / b" is the row count against the staged count, not key-by-key verification.
A timing grade describes how the replay instrument delivered its latency
treatment, not whether the tool succeeded
([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment));
"—" marks a row with none. Each subject's memory ceiling was 8 GiB in the screen
and its live stage (2 GiB on the screen's serial-cohort box) and 16 GiB in the
timed stages and the scale extension.

Largest fixture attempted: FourCast, 4,081,170 staged keys. `list` went no
further under rule 3, and under rule 2: projected to NARA, its peak came to
125.8 % of the serial cohort's 2 GiB ceiling. The assisted `list-hinted-fixture`
cells fill no selection place and were not carried further
([outcome matrix](../../results/2026-12-functional-screen/REPORT.md#outcome-matrix)).

s3-fast-list returns four contract fields, without storage class.

**Historical (2026-09-scale-diagnostics).** In the September 2026 release, the
Java-era scale diagnostics, s3-fast-list ran as 1.1.0 from the study's fork
build, to the 66.4M-key NBM fixture. Its rows and their reading are in
[that report](../../results/2026-09-scale-diagnostics/REPORT.md); below this
section, "the release" and "Release update" refer to that release.

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

Groundwork subject: the pinned build, smoke runs and source study from August
2026. The current release's rows are in the section above.

| Question | Current answer |
| --- | --- |
| Tested subject | Unmodified upstream at commit `f36fe97` (crate version `1.1.0`; upstream tags no releases), run anonymously with upstream's own `--no-sign-request`. Groundwork and the release built the study's fork instead — upstream `b11e385` plus the 51-line `--no-sign-request` patch, checkout `6c72f59` — which upstream merged unchanged; the two commits have the same source tree. The receipts here are fork-era and stay bound to `6c72f59`. Full canonical identity is in [`data/tool.json`](data/tool.json); the move is in [`docs/running.md`](docs/running.md#build). |
| Exercised coverage | During groundwork: plain serial `list` only. The hinted path was not exercised during groundwork; the release ran `list`, `list-hinted` and `list-hinted-fixture` on fixtures to 66.4M objects (section above). `diff` and both `ks-tool` modes as standalone attempts were not exercised during groundwork or in the release. |
| Correctness | Groundwork, on the fork build: the standard verifier was blocked because the harness capture was not binary-safe. A limited direct-capture diff matched the manifest on all four smoke scopes (148,917 keys for the full bucket); canonical claim `limited-direct-capture-manifest-match` records this as an observation, not a certified verdict. No verifier has been attempted on the `f36fe97` build. See [`Running details`](docs/running.md#the-harness-capture-incompatibility-and-the-direct-capture-procedure). |
| Smoke observation | A receipted harness run of the full bucket exited 0 in 20.06 s with a 65.1 MB main-process peak RSS. These are facts of single groundwork runs, not benchmark results, and are not execution-bound to the direct-capture comparison above. |
| Results | No calibrated benchmark or comparative result exists in this study. The current release's rows for this tool (section above) are diagnostic; smoke timing and memory values in this table describe single groundwork runs. |

## How it works

Without a hints file, `s3-fast-list` runs one serial ListObjectsV2 pagination
over the whole bucket. Given a hints file of N keyspace cut points, it lists
the resulting N+1 ranges concurrently — parallelism is bought with a hints
file, not discovered automatically. Hints come from a prior run's
key-distribution file, an S3 Inventory report, or hand-written lines, so the
fast path is typically two-pass. Every listed object accumulates in memory
until listing finishes, then one Parquet dump is written at the end. Full
detail: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

The [Upstream](https://github.com/aws-samples/s3-fast-list) mode surface and
this study's actual coverage are shown in separate columns.

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| Plain `list` | Recursively list one bucket through ListObjectsV2 and write object metadata to Parquet plus a key-distribution CSV. | Built and smoked anonymously against one public bucket in a full scope and three prefixes. Source and run facts are recorded, but the standard correctness verifier was blocked. **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `list` (fixtures to 13.5M objects; section above). |
| Hinted `list -k` | Convert supplied keyspace cut points into multiple concurrently listed ranges. Hints may be hand-written or prepared from earlier key-distribution data. | The current capsule has a preparation-backed real-S3 mode and a replay-only fixture-companion mode. The latter removes the serial bootstrap from repeated replay cells; it has no groundwork receipt; release rows exist (section above). **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `list-hinted` (fixtures to 13.5M objects) and as adapter mode `list-hinted-fixture` (the 66.4M fixture; section above). |
| `diff` | List two buckets and emit differing object records. | Not run during groundwork or in the release; groundwork had no second bucket configured for this mode. |
| `ks-tool split` | Turn a key-distribution file into hints for a chosen segment count. | Its split loop is now source-audited for the standalone fixture utility, but the upstream binary has no committed groundwork receipt and no standalone release row; the release's `list-hinted` attempts consumed cut-points from the adapter's inline split step (section above). |
| `ks-tool inventory` | Prepare keyspace information from S3 Inventory input. | The subcommand's existence is source-supported, but its internals were not independently audited and it was not run during groundwork or in the release. |

The upstream project also exposes concurrency, Tokio worker-count, endpoint,
and constrained Rhai-filter controls. Their presence does not mean the study
exercised them. Detailed mode and source coverage is in
[`docs/mechanism.md`](docs/mechanism.md#modes), while build and smoke coverage
is in [`docs/running.md`](docs/running.md#smoked-and-blocked-modes).

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **Without a hints file, listing is a single serial pass.** Source establishes
  the one-range path; a separate debug capture is consistent with it but lacks
  the independent run binding to promote the runtime claim to confirmed, so it
  stays source-supported.
  [`The listing algorithm`](docs/mechanism.md#the-listing-algorithm--concurrency-comes-only-from-hints)
  · `no-hints-creates-one-range`

- **Concurrency only helps when multiple ranges are supplied.** The reactor
  cannot create more active listing tasks than the hints-derived range list
  contains, so raising concurrency alone cannot parallelize the no-hints path —
  the source-supported mechanism behind the observed one-range run.
  [`The listing algorithm`](docs/mechanism.md#the-listing-algorithm--concurrency-comes-only-from-hints)
  · `concurrency-needs-multiple-ranges`

- **A key sitting exactly on a hint boundary can be dropped.** `StartAfter` is
  exclusive and the upper-bound check runs before insertion, so source review
  indicates a key equal to a cut point can fall between adjacent open ranges.
  This contradicts the inherited correctness-regardless-of-balance claim and is a
  source-derived risk, not run-confirmed behavior; the hinted path was not
  exercised during groundwork.
  [`Boundary semantics`](docs/mechanism.md#boundary-semantics)
  · `hint-boundary-key-can-be-omitted`
  **Release update:** the hinted 66.4M row returned a count that matched the
  fixture (`s3-fast-list.246cf7252988.s1`); the fixture generator refuses a
  cut-point equal to an object key (adapter source, not a release field), so
  that row does not test the boundary case.

- **A fatal range error can still exit zero with partial output.** The reviewed
  fatal-error path completes the range normally enough for accumulated data to be
  dumped and the process to return without a failing exit status. This
  source-supported correction is a silent-incompleteness risk awaiting fault
  injection, not something observed during smoke.
  [`Error handling`](docs/mechanism.md#error-handling)
  · `fatal-slice-error-can-exit-zero`
  **Release update:** one 66.4M attempt at 16 GiB failed with subject exit 0
  and no recorded reason (`s3-fast-list.540930a67436.s1`); the release rows
  do not say whether this path was the cause.

- **Every object is held in memory until one Parquet dump at the end.** The
  implementation holds object records in a two-level map before writing Parquet,
  which makes peak-memory growth an important benchmark question; the small
  groundwork runs cannot establish a scaling curve or an out-of-memory threshold,
  so that scaling stays unverified.
  [`Memory model`](docs/mechanism.md#memory-model--accumulate-then-dump)
  · `listing-accumulates-before-dump`, `memory-grows-with-bucket-size`
  **Release update:** the completed 66.4M row peaked at 11,347,320 KiB
  (`s3-fast-list.246cf7252988.s1`). One attempt on the same fixture ended with
  subject exit -9 under an 8 GiB limit (`s3-fast-list.500509011e5c.s1`); that
  the limit killed it is a diagnosis from the runner log, not a release field.

## Limitations and open questions

### Coverage gaps

- Exercise hinted `list -k` with a mounted hints file, including a real object
  whose key equals a cut point. The release ran hinted arms (section above)
  but none with a key on a cut point.
- Exercise `diff`, `ks-tool split`, `ks-tool inventory`, filters, and custom
  endpoint behavior with inputs appropriate to each mode; none ran as a
  standalone attempt during groundwork or in the release.
- No receipt exists for an upstream `f36fe97` build. The receipted groundwork
  build and runs are of the arm64 fork image; the `f36fe97` build is covered
  only by one local amd64 observation
  ([`docs/running.md`](docs/running.md#upstream-f36fe97-build-and-adapter-check-2026-12-16)).

### Verifier and harness blocker

- The tool writes binary Parquet to a file. Groundwork routed that file to
  standard output, but the harness collected container logs through a
  non-binary-safe path, so the shared verifier could not certify completeness.
- A separate direct-capture manifest comparison matched all four smoke scopes,
  but its provenance is intentionally limited and it does not replace a
  verifier verdict. See
  [`The harness capture incompatibility`](docs/running.md#the-harness-capture-incompatibility-and-the-direct-capture-procedure).
- The adapter's tab-delimited normalized form cannot faithfully represent a key
  containing a literal tab or newline. Binary-safe framing is required before
  using an edge-key corpus; canonical claim `adapter-tab-newline-key-loss` in
  [`data/claims.json`](data/claims.json).

### Benchmark questions

- How does hinted throughput change with segment count, concurrency, key
  distribution, and Tokio worker count?
- What is the end-to-end cost of preparing hints before a first parallel list?
- How does peak memory grow with object count and metadata shape, and where does
  it fail under a fixed memory limit?
  **Release update:** the release rows give peak RSS per fixture up to 66.4M
  (section above and the report's RSS chart); one attempt at 8 GiB ended with
  exit -9 (`s3-fast-list.500509011e5c.s1`). The rows are single runs and do
  not establish a curve.
- How do throttling, retries, cancellation, and output finalization behave under
  controlled interruption and fault injection?

### Tool risks to test

- Reproduce or falsify key omission at a hint boundary.
- Reproduce or falsify partial output with exit zero after a fatal range error.
- Test unusual ETags and service errors against the source-located panic and
  error-classification paths.
- Determine whether interruption can leave apparently usable but incomplete or
  inconsistent Parquet without an external completeness signal.

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the listing, concurrency, memory, output, and error model | [`docs/mechanism.md`](docs/mechanism.md) |
| Reproduce the image and understand exactly what smoke did or could not do | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested-subject, eligibility, and claim status data | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness or inspect fixture-derived hints | [`adapter/`](adapter/) and [its operating notes](docs/running.md#fixture-derived-hints-utility-and-replay-bundle) |
| Build the local subject image | [`build/Dockerfile`](build/Dockerfile) |
| Audit how every old ledger row and status-bearing prose claim became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved reconciliation in [`research/`](research/) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the observations and immutable run records | [`receipts/`](receipts/) |

## Provenance

**Mixed provenance.** This page combines firsthand source, build, and smoke
work with inherited secondhand notes compiled from public sources. The seed was
not a run record. See [`research/tool-page.md`](research/tool-page.md) and
[`research/reconciliation.md`](research/reconciliation.md).

**Two subjects, one source tree.** The groundwork derivation, its review and
every receipt were made on the study's fork checkout `6c72f59`. On 2026-12-16
the page moved to upstream `f36fe97` after upstream merged the fork's patch;
the move was bounded by a git-tree comparison rather than re-derived, because
the two commits carry the same tree, so no mechanism claim was re-read
([`research/f36fe97/report.md`](research/f36fe97/report.md); which research
file describes which subject is in [`research/README.md`](research/README.md)). The
fork's patch, and so the anonymous-access path this study relies on, was
written by this study's maintainer.

## Evidence boundary

Source and documentation explain mechanisms and risks; only a committed receipt
confirms run-dependent study behavior. Smoke observations are not benchmark
results. Rows in `results/` are the public projection of the campaign ledger,
separate from the receipts here; neither is a benchmark result.
