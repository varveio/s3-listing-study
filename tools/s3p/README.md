# s3p

[s3p](https://github.com/generalui/s3p) ("S3 Parallel") lists an S3 bucket and prints one object key per line, discovering the keyspace by recursive bisection — synthetic midpoint keys and two concurrent ListObjectsV2 calls per range node — instead of the serial continuation-token page loop used by the other tools in this survey. By this study's reading it is the only keyspace bisector among the tools surveyed here — a comparative claim this study has not audited.
It is an upstream tool published by GenUI; this study tested the npm distribution unmodified rather than a fork.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed every fixture it entered with the staged count, to the 143M-key blockchain fixture, and the live FourCast bucket; its width-100 configuration was selected by the screen's seeded draw.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md)
and [`2026-12-nara-timed`](../../results/2026-12-nara-timed/REPORT.md). s3p ran
as version 3.7.2 in one adapter mode, `ls-raw`, at widths 16 and 100 (default);
it signs its requests.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `ls-raw` c16 | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `s3p.e932cd6e2002.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `ls-raw` c100 | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `s3p.eb6e7222bc60.s1` | `2026-12-functional-screen` |
| FourCast, live bucket | all 8 | `ls-raw` c100 | diagnostic | completed, 4,081,170 (no staged count) | — | `s3p.62877bf517c9.s1` | `2026-12-functional-screen` |
| NARA | 2 | `ls-raw` c16 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s3p.8f4c619f29ab.s1` | `2026-12-functional-screen` |
| NARA | 2 | `ls-raw` c100 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s3p.099244649241.s1`, `s3p.0d74940a3dbf.s1`, `s3p.d83137f25469.s1`, `s3p.f65153832eb5.s1` | `2026-12-functional-screen` |
| NARA | 8 | `ls-raw` c100 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s3p.828617678b71.s1`, `s3p.865e822d0000.s1`, `s3p.ffb42eb6cf9a.s1` | `2026-12-nara-timed` |
| NARA | 8 | `ls-raw` c100 | measurement | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `s3p.99961d31e0a9.s1`, `s3p.99961d31e0a9.s2`, `s3p.99961d31e0a9.s3` | `2026-12-nara-timed` |
| flat | 2 | `ls-raw` c16 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `s3p.378ecfcaee33.s1` | `2026-12-functional-screen` |
| flat | 2 | `ls-raw` c100 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `s3p.43e7d667dda5.s1` | `2026-12-functional-screen` |
| blockchain | 2 | `ls-raw` c100 | diagnostic | completed, 143,008,674 / 143,008,674 | `TIMING_VALID` | `s3p.38cc6330df3c.s1` | `2026-12-functional-screen` |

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
no larger fixture is in these releases. Width 100 was selected for range
splitting by the screen's seeded draw, a rule's output and not a ranking
([the selection](../../results/2026-12-functional-screen/REPORT.md#the-selection)),
and ran once against the live FourCast bucket, where its count agreed with both
aws-cli references
([the live stage](../../results/2026-12-functional-screen/REPORT.md#the-live-stage)).
The blockchain stage's rule advanced two other tools
([blockchain report](../../results/2026-12-blockchain-diagnostics/REPORT.md#who-is-behind-this)).

s3p returns all five contract fields. Its adapter fixes the Node heap ceiling at
75 % of the container
([configurations and setup](../../results/2026-12-functional-screen/REPORT.md#configurations-and-setup)).
Its signed rows, the live one included, named the credential secret's latest
version, and which version each received is not recorded
([disclosures](../../results/2026-12-functional-screen/REPORT.md#disclosures)).

**Historical (2026-09-scale-diagnostics).** In the September 2026 release, the
Java-era scale diagnostics, s3p ran as 3.7.2 in its key-only mode `ls`, to the
143M-key blockchain fixture. Its rows and their reading are in
[that report](../../results/2026-09-scale-diagnostics/REPORT.md); below this
section, "the release" and "Release update" refer to that release.

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

Groundwork subject: the pinned build, smoke runs and source study from
August 2026. The current release's rows are in the section above.

| Question | Current answer |
| --- | --- |
| Tested subject | The upstream npm distribution `s3p@3.7.2` (the tool's own `version` self-report, captured in the build note), while `[SRC]` anchors use git tag v3.6.0 (`5a23b22e`). Full canonical identity is in [`data/tool.json`](data/tool.json). |
| Exercised coverage | During groundwork: `ls` has completed under a scoped list-only credential. Anonymously, `ls`, `ls --raw` and `summarize` were probed and all blocked at authentication; `ls --long` shares that code path and is blocked by inheritance. The release ran adapter mode `ls` on fixtures to 143M objects (section above). |
| Correctness | No verdict during groundwork. The credentialed `ls` attempt produced a listing, but auditing an attempt against a reference manifest is not implemented, so verification remains recorded as blocked. The release rows check the row count against a staged fixture count where one exists, and against the capture report's count in the study's working notes where none was staged; never key by key (section above). |
| Smoke observation | During groundwork: blocked, not skipped. The `ls`, `ls --raw`, and `summarize` probes each failed at AWS-SDK credential resolution with exit 1 before any LIST completed — s3p has no anonymous access path. `ls --long` and the other modes share that code path and are blocked by inheritance rather than re-run, so the block is command-independent across the modes probed. No listing was produced. See [`Running details`](docs/running.md#the-blocked-smoke-state--every-capability-receipt). |
| Results | No calibrated benchmark or comparative result exists in this study. Of the current releases' rows for this tool (section above), three NARA-stage rows have purpose `measurement` and the rest are diagnostics; every one sits in a diagnostic release whose ceiling permits no wall-time comparison. Smoke timing and memory values in this table describe single groundwork runs. |

## How it works

Every read command funnels into one recursive engine that discovers an unknown
keyspace by bisection rather than continuation-token paging. For each range it
computes a synthetic midpoint key from a fixed 95-character alphabet — without
sampling any real keys — and issues two concurrent ListObjectsV2 calls, one from
the range start and one from the midpoint, recursing a half only when its page
came back full. A LIFO worker pool (default `--list-concurrency 100`) caps how
many ranges are in flight. The CLI `ls` path streams keys as they arrive, while
the library API accumulates them. Full detail:
[`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

The [upstream](https://github.com/generalui/s3p) listing surface and this study's
actual coverage are shown in separate columns.

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `ls` | List a bucket and print one key per line via bisection. | Groundwork: attempted as a capability probe; blocked at AWS-SDK credential resolution before any LIST. **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `ls` (fixtures to 143M objects; section above). |
| `ls --raw` | Print one JSON `listObjectsV2` Contents element per line. | Groundwork: attempted as a capability probe; blocked at auth, and its normalizer was validated only against synthetic fixtures. **Release:** ran in the current releases as adapter mode `ls-raw` (fixtures to 143M objects and the live FourCast bucket; section above). |
| `ls --long` | Print a human date, human-rounded size, and key per line (lossy). | Not re-run; blocked by inheritance from the `ls` receipts. Lossy, so not a verification mode. |
| `summarize` | Emit an aggregate report with no per-object records. | Attempted as a capability probe on a genuinely different subcommand; blocked at auth. |
| `compare` / `each` / `map` | Two-bucket diff and the library primitives underlying `ls`. | Not run; out of scope for a single anonymous smoke bucket. |

Only adapter mode `ls` ran in `2026-09-scale-diagnostics`, and only `ls-raw`
in the current releases; the other modes have no release rows. `cp`, `sync`, and `delete` are mutating and excluded by the study guardrails.
Detailed mode and source coverage is in
[`docs/mechanism.md`](docs/mechanism.md#modes-and-output-contracts), while the
blocked smoke coverage is in
[`docs/running.md`](docs/running.md#the-blocked-smoke-state--every-capability-receipt).

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **s3p cannot make anonymous requests, and that blocks every listing mode.** The
  `S3Client` is built without any credentials or unsigned hook, so under
  credential-starved smoke the `ls`, `ls --raw`, and `summarize` probes all failed
  at credential resolution with exit 1 before any LIST. Timing s3p against a public
  bucket therefore needs supplied credentials.
  **Release update:** the release rows ran against the replay instrument, not a
  public bucket; each row records its argv, and the credential environment is
  not a release field.
  [`The blocked smoke state`](docs/running.md#the-blocked-smoke-state--every-capability-receipt)
  · `no-anonymous-access-path`, `anonymous-listing-blocked-at-auth`

- **Listing is a first-class, isolable operation.** `ls` and `summarize` are
  standalone, non-mutating, list-only subcommands, and the `ls` probe issued real
  `listObjectsV2` calls before the auth failure. This corrects the inherited page's
  worry that listing might not be separately invokable.
  [`The core loop`](docs/mechanism.md#the-core-loop--s3comprehensionseach--eachrecursive)
  · `listing-is-isolable`

- **Parallelism is bought with a hard 95-character-set restriction.** Bisection
  needs a known alphabet, so a key with any character outside space `0x20` through
  `~` `0x7E` makes `getBisectKey` throw. This is a source-derived correctness
  boundary that contradicts an earlier secondhand "works on any keyspace" claim; it
  has not been exercised against a live edge-case bucket.
  [`Keyspace division`](docs/mechanism.md#keyspace-division--arithmetic-bisection-over-a-fixed-95-char-alphabet)
  · `non-ascii-key-throws`, `non-ascii-runtime-behavior`

- **The published throughput numbers are all author self-reports.** The ~20K and
  ~35K items/s figures and the conflicting 5-to-50-times and 15-to-100-times
  multipliers trace to the author with no third-party reproduction, and nothing has
  been benchmarked here.
  **Release update:** the release's rows for s3p (section above) are diagnostic
  and carry no throughput claim; no comparative numbers exist, and the scale
  rows are in the release section above.
  [`Concurrency`](docs/mechanism.md#concurrency--a-lifo-worker-pool-default-100)
  · `throughput-numbers-are-author-self-reported`, `throughput-numbers-reproduced`

- **The published v3.6.0 artifact cannot start, and git tags lag npm.** A clean
  install of the tagged v3.6.0 throws `Cannot find module 'colors'`; npm `latest`
  is 3.7.2, which has no corresponding git commit, so a reader trusting GitHub
  releases would pin a broken version.
  [`Version choice`](docs/running.md#image-study-authored)
  · `v3-6-0-cannot-start`, `git-tags-lag-npm`

## Limitations and open questions

### Coverage gaps

- Supply list-scoped credentials (or exclude s3p from anonymous-bucket runs and
  note why) so a real listing can be timed and verified.
  **Release update:** no live-S3 listing by s3p exists in the release; its rows
  are on replay fixtures (section above), and its 143M count matched the
  staged fixture count (`s3p.1b77f20ed931.s1`).
- Exercise the character-set boundary and UTF-16 ordering divergence with an
  edge-case bucket; `EDGE_BUCKET` was not configured.
- Exercise `compare`, `each`/`map`, and the library API memory path, which the CLI
  harness cannot reach.

### Harness and verifier blockers

- No mode produced a listing during groundwork, so the manifest verifier was
  never exercised; verification is blocked, not passed.
  **Release update:** the release rows report a row count checked against a
  staged fixture count, or the capture report's count where none was staged,
  not a key-by-key verification (section above).
- The `normalize.py` mode contracts are source-derived and validated only against
  synthetic adapter fixtures; canonical claim
  `normalize-validated-against-synthetic-fixtures` in [`data/claims.json`](data/claims.json).
- `ls --long` is lossy and cannot serve verification; use `ls --raw`.

### Benchmark questions

- Where does throughput plateau as `--list-concurrency` sweeps, given the single-core
  Node event loop?
  **Release update:** c16 and c100 arms exist on the FourCast and NARA fixtures
  (section above); the report states that this release does not establish CPU
  or width effects.
- How much LIST work is wasted per unique key, counted as HTTP requests rather than
  the logical `listRequests` counter?
- Does the reported ~100M-object OOM reproduce, and on which code path?
  **Release update:** the CLI `ls` path completed the 143M fixture
  (`s3p.1b77f20ed931.s1`). Its peak RSS was 335,352 KiB. The library API's
  accumulating path was not run in the release.
- Does s3p survive sustained throttling given it relies on the AWS SDK's default
  retries?

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the bisection, concurrency, memory, output, and failure model | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the image was built and exactly why every mode is blocked | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested-subject, eligibility, and claim status data | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness, or read the synthetic QA fixtures | [`adapter/`](adapter/) and [`adapter/fixtures/`](adapter/fixtures/) |
| Build the local subject image | [`build/Dockerfile`](build/Dockerfile) |
| Audit how every old ledger row and status-bearing prose claim became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved reconciliation in [`research/`](research/) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the observations and immutable run records | [`receipts/`](receipts/) |

## Provenance

**Mixed provenance.** This page combines firsthand source-and-run groundwork —
the study-authored image, the three capability receipts, the corrected
license/alphabet/code-anchor facts, and the additive auth, version-channel, and
CLI-surface findings — with inherited secondhand notes compiled from blog posts,
GitHub issues, and source reading. The seed was **not a run record**. See the
frozen [`research/tool-page.md`](research/tool-page.md) and the row-by-row
[`research/reconciliation.md`](research/reconciliation.md).

## Evidence boundary

Source and documentation explain mechanisms and risks; only a committed receipt
confirms run-dependent study behavior. The one receipt-confirmed runtime fact
here is that the anonymous probes failed at credential resolution — not any
listing behavior. Smoke observations are not benchmark results, and no benchmark
has been run. Rows in `results/` are the public projection of the campaign
ledger, separate from the receipts here; neither is a benchmark result.
