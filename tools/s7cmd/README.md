# s7cmd

[s7cmd](https://github.com/nidor1998/s7cmd) is an umbrella Rust CLI whose `ls` subcommand lists an S3 bucket and prints the result as aligned text, TSV, one-line, or JSON; its listing engine is the separate [s3ls-rs](https://github.com/nidor1998/s3ls-rs) crate, pinned at `=1.4.3` in v1.11.0 (the capsule's current subject) and at `=1.0.3` in v1.5.0 (the version of every groundwork receipt and every `2026-09-scale-diagnostics` row), which discovers common-prefixes in parallel to a fixed depth and then drains each leaf with sequential pagination.
It is not a fork: the study installs s7cmd unmodified from its own releases, and every listing-engine source anchor resolves in the s3ls-rs crate it depends on rather than in a reimplementation.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed every fixture it entered with the staged count, to the 143M-key blockchain fixture, and the live FourCast bucket; its width-64, depth-2 configuration was selected by the screen's rule.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md),
[`2026-12-nara-timed`](../../results/2026-12-nara-timed/REPORT.md) and
[`2026-12-scale-extension`](../../results/2026-12-scale-extension/REPORT.md).
s7cmd ran as version 1.11.0 in one adapter mode, `recursive-tsv-nosort`, at
widths 16 and 64 (default) with discovery depth 2 (default), and at width 64
with depth 4.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `recursive-tsv-nosort` c16, depth 2 | diagnostic | completed, 4,081,170 / 4,081,170 | `PRESSURE_DEGRADED` | `s7cmd.8e506aee29f3.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `recursive-tsv-nosort` c16, depth 2 | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `s7cmd.1fea6144ab80.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 4,081,170 / 4,081,170 | `CAPACITY_FAILED` | `s7cmd.260b333d7336.s1`, `s7cmd.f47bf138c161.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `recursive-tsv-nosort` c64, depth 4 | diagnostic | completed, 4,081,170 / 4,081,170 | `INSUFFICIENT_EVIDENCE` | `s7cmd.733971b3a877.s1`, `s7cmd.7737a126156f.s1` | `2026-12-functional-screen` |
| FourCast, live bucket | all 8 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 4,081,170 (no staged count) | — | `s7cmd.d5f1ebeb2873.s1` | `2026-12-functional-screen` |
| NARA | 2 | `recursive-tsv-nosort` c16, depth 2 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s7cmd.cc80ceb60bce.s1` | `2026-12-functional-screen` |
| NARA | 2 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 13,540,310 / 13,540,310 | `CAPACITY_FAILED` | `s7cmd.13d9eeb44e9a.s1`, `s7cmd.d7b231ca3105.s1` | `2026-12-functional-screen` |
| NARA | 2 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s7cmd.24e2e5261d92.s1`, `s7cmd.db0e3fd007c9.s1` | `2026-12-functional-screen` |
| NARA | 2 | `recursive-tsv-nosort` c64, depth 4 | diagnostic | completed, 13,540,310 / 13,540,310 | `PRESSURE_DEGRADED` | `s7cmd.308133dc986b.s1`, `s7cmd.89d899bd1301.s1` | `2026-12-functional-screen` |
| NARA | 8 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s7cmd.35b21be560f2.s1`, `s7cmd.5a442971ff05.s1`, `s7cmd.a0f16f86a477.s1` | `2026-12-nara-timed` |
| NARA | 8 | `recursive-tsv-nosort` c64, depth 2 | measurement | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s7cmd.7c090b86e151.s1`, `s7cmd.7c090b86e151.s2`, `s7cmd.7c090b86e151.s3` | `2026-12-nara-timed` |
| flat | 2 | `recursive-tsv-nosort` c16, depth 2 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `s7cmd.4f01a872d32f.s1` | `2026-12-functional-screen` |
| flat | 2 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `s7cmd.f0e29f24ea95.s1` | `2026-12-functional-screen` |
| flat | 2 | `recursive-tsv-nosort` c64, depth 4 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `s7cmd.e8bc3a595ffb.s1` | `2026-12-functional-screen` |
| NBM | 8 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 66,405,936 / 66,405,936 | `TIMING_VALID` | `s7cmd.6114b2766a9d.s1` | `2026-12-scale-extension` |
| blockchain | 2 | `recursive-tsv-nosort` c64, depth 2 | diagnostic | completed, 143,008,674 / 143,008,674 | `TIMING_VALID` | `s7cmd.66ceb4eaabe2.s1` | `2026-12-functional-screen` |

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

Largest fixture attempted: blockchain, 143,008,674 staged keys, in the screen's
post-selection diagnostic, which completed with the staged count
([post-selection diagnostic](../../results/2026-12-functional-screen/REPORT.md#the-post-selection-diagnostic));
no larger fixture is in these releases. Width 64 at depth 2 was selected for
prefix discovery as the only configuration left after the rule's preferences, a
rule's output and not a ranking
([the selection](../../results/2026-12-functional-screen/REPORT.md#the-selection)),
and ran once against the live FourCast bucket, where its count agreed with both
aws-cli references
([the live stage](../../results/2026-12-functional-screen/REPORT.md#the-live-stage)).
The blockchain stage's rule advanced two other tools
([blockchain report](../../results/2026-12-blockchain-diagnostics/REPORT.md#who-is-behind-this)).
The scale extension ran the same configuration once on the NBM fixture,
66,405,936 staged keys, where it completed with the staged count, graded
`TIMING_VALID`
([scale extension](../../results/2026-12-scale-extension/REPORT.md#the-grades)).

s7cmd returns all five contract fields. Every s7cmd row, the live one included,
passed `--connect-timeout-milliseconds 15000`, inherited study setup whose
reason no committed record states (the SDK default is 3.1 s), and ran with a
`nofile=1048576` container limit no other subject gets; only s7cmd got a second
discovery depth
([configurations and setup](../../results/2026-12-functional-screen/REPORT.md#configurations-and-setup)).

**Historical (2026-09-scale-diagnostics).** In the September 2026 release, the
Java-era scale diagnostics, s7cmd ran as 1.5.0, to the 143M-key blockchain
fixture. Its rows and their reading are in
[that report](../../results/2026-09-scale-diagnostics/REPORT.md); below this
section, "the release" and "Release update" refer to that release.

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

Current subject: s7cmd v1.11.0, re-derived from source on 2026-12-16 and
observed on one small prefix. Groundwork subject: s7cmd v1.5.0, the pinned
build, smoke runs and source study from July 2026 (receipts dated 2026-07-17), and the version behind
every `2026-09-scale-diagnostics` row; the current releases' rows in the section above ran v1.11.0.

| Question | Current answer |
| --- | --- |
| Tested subject | s7cmd v1.11.0 (commit `1cb6a67`), installed unmodified from its official Linux x86-64 glibc release archive (pinned by sha256) and run anonymously; the `ls` engine is the s3ls-rs crate v1.4.3 (commit `b745ccf`). The groundwork receipts and the release rows are s7cmd v1.5.0 (commit `d589df7`) with s3ls-rs v1.0.3 (commit `bf42067`); the groundwork image was built from s7cmd's own Dockerfile (arm64, native). Full canonical identity is in [`data/tool.json`](data/tool.json). |
| Exercised coverage | At v1.11.0: version and help captured, and every adapter listing mode run against a 2,549-key public prefix, in an initial pass and a repeat after the normalizer gained its framing checks (observations, not receipts): seven recursive listing modes gave one 2,549-key set, `max-depth` and `shallow-tsv` the same six common prefixes; the untargeted `bucket-list` probe exited 1 in both. At v1.5.0, during groundwork: twelve `ls` mode/scope runs (recursive TSV/aligned/JSON/one-line, `--no-sort`, `--all-versions`, `--max-depth`, and shallow), plus a `_build` capture and a bucket-list capability probe; the release ran `recursive-one-nosort`, `recursive-tsv` and `recursive-tsv-nosort` on fixtures to 143M objects (section above). |
| Correctness | At v1.11.0 no verifier has run; in the one-prefix observation the seven recursive listing modes matched the registered count and agreed on one key set, which is not a completeness check. At v1.5.0, the verifier returned PASS on all twelve groundwork runs against `noaa-normals-pds`; canonical claim `smoke-modes-all-pass`. The release rows check the row count against a staged fixture count where one exists, and against the capture report's count in the study's working notes where none was staged; never key by key (section above). Anonymous `ListBuckets` is blocked (307, exit 1) at both versions, so that path is untested-for-that-reason, not skipped. See [`Running details`](docs/running.md#smoked-modes). |
| Smoke observation | A single v1.5.0 recursive full-bucket run recorded 204 counted page fetches and a 120.8 MB peak RSS at 148,917 keys. These are facts of one groundwork run each, not benchmark results; the page-fetch figure is a page-fetch count, not a wire-level request count. |
| Results | No calibrated benchmark or comparative result exists in this study. Of the current releases' rows for this tool (section above), three NARA-stage rows have purpose `measurement` and the rest are diagnostics; every one sits in a diagnostic release whose ceiling permits no wall-time comparison. Smoke timing and memory values in this table describe single groundwork runs. |

## How it works

s7cmd's `ls` builds the s3ls-rs `ListingPipeline` directly from the pinned crate.
In recursive mode the engine discovers common-prefixes in parallel with a
delimiter to a fixed fan-out depth (default 2), then drains each leaf prefix with
a flat sequential `ListObjectsV2` pagination; a bucket with no `/` hierarchy
finds no sub-prefixes and collapses to a single sequential pass. One semaphore of
`--max-parallel-listings` permits (default 64) gates the walk; at v1.11.0 it
bounds the leaf scans too, at v1.5.0 it did not. Non-recursive listings always
set a `/` delimiter and run sequentially. Output is buffered and sorted by
default, or streamed under `--no-sort`; there is no resume. Full detail:
[`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

The [upstream](https://github.com/nidor1998/s7cmd) mode surface and this study's
actual coverage are shown in separate columns. Only `ls` is in study scope.

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `ls` object listing | List a bucket or prefix, recursively or at one delimiter level, in aligned / TSV / one-line / JSON form. | v1.5.0 groundwork: twelve anonymous runs against one public bucket across a full scope and several prefixes; all PASSED the verifier. **Release (v1.5.0):** ran in `2026-09-scale-diagnostics` as adapter modes `recursive-one-nosort`, `recursive-tsv` and `recursive-tsv-nosort`, all `ls -r` (fixtures to 143M objects; section above). v1.11.0: every listing mode run on a 2,549-key prefix in two passes (seven listing modes agreeing on 2,549 keys, two one-level modes on six prefixes; the untargeted `bucket-list` probe exit 1), observations with no verifier. **Release (v1.11.0):** ran in the current releases as adapter mode `recursive-tsv-nosort` (section above). |
| `ls --all-versions` | Switch the API to `ListObjectVersions`, adding `VersionId` and delete-marker rows. | Groundwork: run once; passed only because the smoke bucket has single null-version objects, so genuine multi-version collapse was never exercised; the v1.11.0 observation is the same case. Not run in the release: the adapter refuses this mode against the replay endpoint because it does not issue `ListObjectsV2` (from the adapter source). |
| `ls` with no target | Call `ListBuckets` to enumerate buckets. | Groundwork: probed as a capability only; anonymous `ListBuckets` is blocked (307, exit 1), and was again at v1.11.0. Not run in the release, for the same adapter reason as `--all-versions`. |
| `cp` / `mv` / `rm` / `sync` / `clean` and bucket admin | The umbrella's other subcommands, composing three sibling crates. | Out of scope; not exercised. |

Upstream also exposes concurrency, rate-limit, Express One Zone, and sort-threshold
controls. Their presence does not mean the study exercised them. Mode-by-mode
build and smoke coverage is in
[`docs/running.md`](docs/running.md#smoked-modes).

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **s7cmd's `ls` is the s3ls-rs crate, not a reimplementation.** The `ls`
  subcommand is a thin wrapper that builds `s3ls_rs::ListingPipeline` from the
  crate pinned exactly (`=1.4.3` at v1.11.0, `=1.0.3` at v1.5.0), so the
  listing engine, defaults, and output formatters are identical to standalone
  s3ls by construction; the CLI surface differs in hidden
  `--auto-complete-shell` and `--version` flags and a process wrapper that
  returns exit codes instead of exiting. Full runtime equivalence beyond the
  shared crate and these known divergences is inferred from the dependency pin,
  not measured side-by-side.
  [`The pipeline`](docs/mechanism.md#the-pipeline)
  · `ls-is-s3ls-rs-crate`, `engine-identical-by-construction`,
  `cli-surface-omits-auto-complete-shell`, `process-wrapper-drops-exit-helper`,
  `runtime-equivalence-is-inferred`

- **Parallelism is delimiter-based common-prefix discovery to a fixed depth,
  then a flat drain.** The engine fans out on `/`-delimited prefixes to the
  fan-out depth and then paginates each leaf sequentially; a flat keyspace
  discovers no sub-prefixes and collapses to one sequential pass — a source-
  established shape not measured at smoke. The concurrency cap bounds the leaf
  scans only since s3ls-rs 1.1.0: in the 1.0.3 engine behind every v1.5.0 record
  a leaf scan released its permit before paging, so those records' configured
  width is not proof of their deep-leaf width.
  **Release update:** on the flat 13.9M fixture, `s7cmd.97b265107a89.s1`
  returned the fixture's object count. Its wall was 1,289.5 s. That the drain
  was one serial pass there is read from the tool's source, not a release
  field. On the skewed 143M fixture, `s7cmd.a9b999169187.s1` reached the
  7,200 s cap with no count; that one dominant leaf was still draining is a
  diagnosis from the runner log, not a release field.
  [`Parallel discovery and flat drain`](docs/mechanism.md#parallel-discovery-and-flat-drain)
  · `parallel-path-algorithm`, `flat-bucket-collapses-to-sequential`

- **The tool's `api_calls` counter is a page-fetch count, not a wire request
  count.** It is bumped once before each page fetch in both paths, so under the
  SDK's default ten-attempt retry a single counted fetch can cost more than one
  chargeable request; the v1.5.0 full-bucket run recorded 204 page fetches
  against a ~149-page floor.
  [`The api_calls counter`](docs/mechanism.md#the-api_calls-counter)
  · `api-calls-is-page-fetch-count`

- **`all-versions` omits `IsLatest` by default and versioned fidelity is
  deferred.** `-r --all-versions` adds `VersionId` but not `IsLatest` (which
  needs `--show-is-latest`), and the smoke bucket's single null-version objects
  mean multi-version collapse and delete markers were never exercised.
  [`all-versions output contract`](docs/mechanism.md#all-versions-output-contract)
  · `all-versions-omits-is-latest-by-default`, `versioned-bucket-fidelity-deferred`

- **All twelve v1.5.0 smoke modes passed, but bucket listing is blocked
  anonymously.** Every exercised mode/scope run exited 0 and the verifier
  returned PASS; `ls` with no target calls `ListBuckets`, which anonymously
  returns a 307 and exits 1, so that path is blocked rather than skipped. At
  v1.11.0 the same modes have only a one-prefix observation and no verifier
  verdict.
  [`Smoked modes`](docs/running.md#smoked-modes)
  · `smoke-modes-all-pass`, `bucket-listing-blocked-anonymously`

## Limitations and open questions

### Coverage gaps

- Beyond the current releases' rows (section above), which ran v1.11.0 unsigned
  on replay and once on the live FourCast bucket, no verifier, signed or
  interruption run exists at the current subject. Those rows changed the
  version and the enforcement of the concurrency ceiling together relative to
  the `2026-09-scale-diagnostics` rows, which may or may not change the width a run
  actually reaches (on a flat fixture it plausibly does not), so it cannot by
  itself attribute a difference to either. What a fixture needs to qualify the
  leaf-permit fix is in
  [`docs/running.md`](docs/running.md#coverage-needed-to-qualify-the-leaf-permit-fix).
- Exercise `all-versions` against a genuinely versioned/edge bucket with a
  version-aware manifest; the current pass had `EDGE_BUCKET=none`.
- Exercise an Express One Zone bucket and the rate-limit and sort-threshold
  controls; the flat fixture has run (section above).
  **Release update:** the flat keyspace was run once, `s7cmd.97b265107a89.s1`
  (section above); the Express One Zone, rate-limit and sort-threshold controls
  were not exercised during groundwork or in the release.
- Run `ls` with credentials so the `ListBuckets` path can be exercised rather
  than blocked.

### Harness and verifier notes

- Anonymous `ListBuckets` is blocked (307, exit 1); canonical claim
  `bucket-listing-blocked-anonymously`.
- The Batch renderer gives every s7cmd subject a fixed
  `nofile=1048576:1048576` container limit. This is harness headroom for the
  prefix-discovery socket set, not a plan tuning axis or an upstream default.
- The adapter keys the `all-versions` normalized form on object key alone and
  discards `VersionId`/`IsLatest`, so it cannot validate genuine version collapse
  until a version-aware manifest exists; canonical claim
  `versioned-bucket-fidelity-deferred`.
- No upstream container image was found (Docker Hub 404), but the check is
  incomplete because GHCR could not be enumerated; canonical claim
  `no-container-image-found-check-incomplete`.

### Benchmark questions

- How does listing throughput change with fan-out depth, concurrency, key
  distribution, and prefix shape, including the flat-keyspace collapse?
  **Release update:** no comparative numbers exist; the scale rows are in the
  release section above and are diagnostic. The 66.4M rows returned no count
  (subject exit 1, all four arms), and the 143M row reached the 7,200 s cap
  (`s7cmd.a9b999169187.s1`).
- Where does the buffer-all sorted mode's peak memory grow relative to `--no-sort`,
  and what is the latency step at the 1,000,000-key sort threshold?
  **Release update:** on the 4.08M fixture the sorted `recursive-tsv` row
  `s7cmd.5941a76a7bbc.s1` peaked at 3,067,664 KiB. The `--no-sort` rows on the
  same fixture peaked near 50,000 KiB; each row's `max_rss_kb` is in the release
  rows (section above). Single diagnostic rows, not a measurement of the
  sort threshold.
- What is the true wire-level request count behind `api_calls` under retries?
- What deep-leaf request width did the v1.5.0 release rows actually reach, and
  did it matter? The 1.0.3 engine did not cap it
  ([open question](../../docs/open-questions.md#s7cmd-historical-deep-leaf-concurrency)).

### Tool risks to test

- Reproduce or falsify the stuck-continuation-token bail yielding an incomplete
  listing against a misbehaving endpoint.
- Confirm `all-versions` fidelity (collapse, delete markers, `IsLatest`) on a
  versioned bucket.
- Determine whether `zeroize` clears access keys on drop.
- `--no-sort` memory is not constant: three 200,000-entry queues bound only
  the entries queued between stages, and prefix lists, pending tasks and
  blocked pages sit outside them (claim `default-mode-buffers-all`). Peak RSS
  was recorded for the v1.5.0 smoke, for the 21 `--no-sort` rows of
  `2026-09-scale-diagnostics` and for every v1.11.0 row of the current
  releases; how it scales is unverified.
- An object returned without `LastModified` is dropped from the listing
  without a message, by source; harmless on Amazon S3, a risk on an endpoint
  that omits the field ([mechanism](docs/mechanism.md#pagination-and-anti-stuck-token-bails)).

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the pipeline, parallel discovery, pagination, memory, and retry model | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the image was built and exactly which modes ran or were blocked | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested-subject, eligibility, and claim status data | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect registered inputs for the shared derived-image build | [`build/image.json`](build/image.json) |
| Read how the v1.11.0 subject was derived, and which research file describes which version | [`research/v1.11.0/report.md`](research/v1.11.0/report.md) and the router [`research/README.md`](research/README.md) |
| Audit how every old ledger row and status-bearing prose claim became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved reconciliation in [`research/`](research/) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the observations and immutable run records | [`receipts/`](receipts/): `smoke/` holds the v1.5.0 receipts, `observations-v1.11.0/` the v1.11.0 observations |

## Provenance

**Mixed provenance.** This page combines firsthand source, build, and smoke work
— a pinned source read of s7cmd v1.5.0 (`d589df7`) and its s3ls-rs v1.0.3 engine
(`bf42067`), twelve committed anonymous smoke receipts, and two rounds of
critical cross-check — with inherited secondhand notes compiled from public
sources. The seed was not a run record; the inherited s3ls-rs background it
drew on is not part of this repository. See [`research/tool-page.md`](research/tool-page.md) and
[`research/reconciliation.md`](research/reconciliation.md).

On 2026-12-16 the capsule moved to s7cmd v1.11.0 (`1cb6a67`) and s3ls-rs v1.4.3
(`b745ccf`), at the s7cmd author's request in issue #29: a source read of the
new tags made before the existing pages were opened, a comparison with the old
subject, and direct observations of the new binary. Every claim ID was kept;
where a statement moved, the claim states both subjects. The derivation and the
per-claim outcome are in [`research/v1.11.0/report.md`](research/v1.11.0/report.md).
It has not yet had the independent review the earlier ledger had.

## Evidence boundary

Source and documentation explain mechanisms and risks; only a committed receipt
confirms run-dependent study behavior. The twelve verifier PASSes and the
single-run page-fetch, timing, and memory figures are v1.5.0 smoke observations,
not benchmark results, and are not bound to one another across execution paths.
The v1.11.0 image and adapter records are observations, not receipts, and carry
no verifier verdict. Rows in `results/` are the public projection of the
campaign ledger, separate from the receipts here; neither is a benchmark result.
