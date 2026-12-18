# rclone

[rclone](https://github.com/rclone/rclone) lists an S3 bucket by paging ListObjectsV2 — either as a single flat recursive chain or as a per-directory hierarchical walk — and prints the result as JSON or delimited text through its `ls*` command family (lsjson/lsf/ls/lsl/lsd).
It is the upstream rclone project's own general-purpose multi-cloud sync/transfer tool, not a fork, and S3 is one of roughly 70 backends.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Every attempt but two completed with the expected count, to the 143M-key blockchain fixture; its walk was killed on the flat fixture at width 64 and timed out on NARA at width 8, below that walk's least possible time.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md)
and
[`2026-12-scale-extension`](../../results/2026-12-scale-extension/REPORT.md).
rclone ran as version 1.76.1 in two adapter modes, `recursive-fastlist` (serial)
and `recursive-walk` at widths 8 (default) and 64.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `recursive-fastlist` | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `rclone.31f17338721a.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `recursive-walk` c8 | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `rclone.83e61925433d.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `recursive-walk` c64 | diagnostic | completed, 4,081,170 / 4,081,170 | `CAPACITY_FAILED` | `rclone.50d9c15c3d2c.s1`, `rclone.8c9f50840322.s1` | `2026-12-functional-screen` |
| NARA | 2 | `recursive-walk` c8 | diagnostic | timed out (subject exit 124), no count | `TIMING_VALID` | `rclone.4c5873f81674.s1` | `2026-12-functional-screen` |
| NARA | 2 | `recursive-walk` c8 | diagnostic | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `rclone.25c8b8362867.s1` | `2026-12-functional-screen` |
| NARA | 2 | `recursive-walk` c64 | diagnostic | completed, 13,540,306 / 13,540,306 | `TIMING_VALID` | `rclone.be6a4c234f71.s1` | `2026-12-functional-screen` |
| flat | 2 | `recursive-walk` c64 | diagnostic | killed (subject exit −9), no count | `TIMING_VALID` | `rclone.e730bce12faf.s1` | `2026-12-functional-screen` |
| blockchain | 8 | `recursive-walk` c64 | diagnostic | completed, 143,008,665 / 143,008,665 | `TIMING_VALID` | `rclone.b8b585c7d1a9.s1` | `2026-12-scale-extension` |

One table row groups the attempts that share a fixture, configuration, purpose,
outcome and grade; each attempt's role (rung, control, revisit, instrument
qualification, calibration arm or measurement block) is in its release's report.
"a / b" is the row count against the expected count (the fixture's staged count
less the keys this tool leaves out, below), not key-by-key verification.
A timing grade describes how the replay instrument delivered its latency
treatment, not whether the tool succeeded
([`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment));
"—" marks a row with none. Each subject's memory ceiling was 8 GiB in the screen
and its live stage (2 GiB on the screen's serial-cohort box) and 16 GiB in the
timed stages and the scale extension.

Largest fixture attempted: blockchain, 143,008,674 staged keys, in the scale
extension, where the walk at width 64 completed with the expected count,
143,008,665 (the staged keys less the nine ending in a slash that the walk
leaves out), graded `TIMING_VALID`
([scale extension](../../results/2026-12-scale-extension/REPORT.md#the-four-attempts)).
Width 64 is not its documented default, which is 8
([scale extension](../../results/2026-12-scale-extension/REPORT.md#configurations-and-setup)).
In the screen, on the flat fixture (13,868,442 staged keys), the walk at width
64 was killed with subject exit −9; the flat record puts its peak at 99.8 % of
the 8 GiB ceiling and attributes no cause
([flat rows](../../results/2026-12-functional-screen/REPORT.md#flat-minimum-13869-pages)).
On NARA the walk at width 8 reached the plan's 1,800 s timeout on a
`TIMING_VALID` attempt, a timeout below the least time that walk could take
there; a revisit under 5,400 s completed with the expected count, and the original
class stands
([NARA rows](../../results/2026-12-functional-screen/REPORT.md#nara-minimum-13541-pages)).
Rule 1 counts both attempts as the tool's result, so neither width was eligible
for selection
([the selection](../../results/2026-12-functional-screen/REPORT.md#the-selection));
`recursive-fastlist` ran on the first rung only, under rule 3
([outcome matrix](../../results/2026-12-functional-screen/REPORT.md#outcome-matrix)).

rclone returns four contract fields, without ETag. Its walk omits keys ending in
a slash, so its expected count is the fixture's staged count less those keys:
four directory markers on NARA (13,540,306) and nine keys on blockchain
(143,008,665).

**Historical (2026-09-scale-diagnostics).** In the September 2026 release, the
Java-era scale diagnostics, rclone ran as 1.74.4, to the 143M-key blockchain
fixture. Its rows and their reading are in
[that report](../../results/2026-09-scale-diagnostics/REPORT.md); below this
section, "the release" and "Release update" refer to that release.

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

Groundwork subject: v1.74.4, the version the smoke receipts, the source study
and `2026-09-scale-diagnostics` all describe. The capsule now pins v1.76.1, moved there
by a source delta of the listing path and a paired observation, not by new
receipts. The current releases' rows, which ran v1.76.1, are in the section above.

| Question | Current answer |
| --- | --- |
| Tested subject | **Pinned now:** upstream's official `linux-amd64` release archive for `v1.76.1` (commit `90b51bb9b`), **unpatched**, checked by digest and installed on the study's base image; the built binary self-reports `rclone v1.76.1`. **Groundwork receipts:** upstream's own image `rclone/rclone@sha256:c619…dc4a1` (tag `1.74.4`, commit `5bc93a2a7`), run anonymously. Full canonical identity is in [`data/tool.json`](data/tool.json); the move between them is [`research/v1.76.1/report.md`](research/v1.76.1/report.md). |
| Exercised coverage | During groundwork: every S3 request pattern that changes the wire shape: flat `ListR`, the genuine hierarchical walk (`--disable ListR`), delimiter-shallow, legacy v1, and `lsf`. The `ListObjectVersions` API was not smoked during groundwork or in the release (bucket unversioned); scale behaviour was not exercised during groundwork; the release ran `recursive-walk`, `recursive-fastlist` and `recursive-hierarchical` on fixtures to 143M objects (section above). At v1.76.1 every adapter mode ran once against a 2,549-key prefix beside a v1.74.4 control, as an observation, not a receipt ([`docs/running.md`](docs/running.md#retargeted-to-v1761-on-2026-12-16)). |
| Correctness | On v1.74.4, every smoke-era verifier-checked mode PASSed (0 duplicates / missing / extra / field mismatches) and the full bucket re-listed key-by-key against the manifest of 148,917 keys. The newer directory-preserving arm has parser coverage but no groundwork receipt and no release row. No verifier has run at v1.76.1. See [`docs/running.md`](docs/running.md#every-smoked-mode) and claim `smoke-listing-correct-all-modes`. |
| Smoke observation | A receipted full-bucket run listed all 148,917 keys, exited 0 in 16.95 s, and peaked at 69.6 MB RSS. These are facts of single groundwork runs, not benchmark results. |
| Results | No calibrated benchmark or comparative result exists in this study. The current release's rows for this tool (section above) are diagnostic; smoke timing and memory values in this table describe single groundwork runs. |

## How it works

rclone's S3 backend has two distinct request patterns: a flat, undelimited
`ListR` that pages the whole keyspace as one serial `continuation-token` chain,
and a per-directory hierarchical walk (`Delimiter=/`) that fans discovered
directories across `--checkers` workers. For the `ls*` listing commands these are
**not** selected by `--fast-list`: a plain `lsjson -R` is already the flat path,
and the walk must be forced with `--disable ListR` or `--max-depth`. Pagination
within any one prefix is serial, and there is no key-range sharding. Default
`lsjson` HEADs every object to compute ModTime/MimeType unless
`--use-server-modtime --no-mimetype` suppress it. Full account:
[`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

Upstream mode surface and this study's actual coverage are shown separately.

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| Flat `ListR` (`lsjson --fast-list -R` or plain `lsjson -R`) | Recursively list a bucket/prefix as one undelimited ListObjectsV2 chain. | Run and traced against the smoke bucket in a full scope and two prefixes; verified PASS. **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `recursive-fastlist` (`lsjson --fast-list -R`; the flat 13.9M fixture only) and as adapter mode `recursive-hierarchical` (plain `lsjson -R`; the 4.08M fixture only) (section above). |
| Hierarchical walk (`lsjson --disable ListR -R`) | List directory-by-directory with `Delimiter=/`, fanning children across `--checkers`. | Forced and run; PASS 9841/9841. A separate header probe traced 13 `delimiter=%2F` page requests across four directory chains. **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `recursive-walk` (fixtures to 143M objects; section above). |
| Directory-preserving hierarchical walk | The same walk without `--files-only`, retaining `IsDir` entries. | Capsule and parser fixture only. No groundwork receipt and no release row; key-by-key verification must establish whether it restores trailing-slash objects, adds synthesized directory extras, or both. |
| Delimiter-shallow (`lsjson`/`lsf`/`lsd`, no `-R`) | One delimiter level: objects plus `CommonPrefixes`. | Run and verified during groundwork; not run in the release. |
| Legacy v1 (`--s3-list-version 1`) | `ListObjects` v1 with `Marker` paging. | Run and verified PASS on 2,549 keys during groundwork; not run in the release. |
| `ListObjectVersions` (`--s3-versions`) | List object versions. | Not run during groundwork or in the release; the smoke bucket is unversioned. |

The upstream tool also exposes `--s3-list-chunk`, `--checkers`, `--tpslimit`, the
pacer, and many other backends and flags; their presence does not mean the study
exercised them. Detailed coverage is in
[`docs/running.md`](docs/running.md#every-smoked-mode).

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **`--fast-list` does not select the request pattern for `ls*` commands.** A
  plain `lsjson -R` is already the flat `ListR`; the genuine per-directory walk
  must be forced with `--disable ListR` or `--max-depth`. This corrects the
  inherited "default = walk, `--fast-list` = flat" model.
  [`Two request patterns`](docs/mechanism.md#two-request-patterns--and-what-selects-them)
  · `mode-selector-is-not-fast-list`

- **Listing has no key-range parallelism; the only concurrency is across
  directories.** Pagination within a prefix is a serial cursor-chained loop, and
  only the hierarchical walk fans distinct directories across `--checkers`.
  [`Pagination is a serial cursor-chained loop`](docs/mechanism.md#pagination-is-a-serial-cursor-chained-loop)
  · `no-intra-prefix-keyspace-sharding`, `pagination-is-serial-within-prefix`
  **Release update:** on the flat 13.9M fixture, which has no directories to
  fan across, the walk and the flat mode each issued the same number of pages
  (the report's flat-namespace section); the page count is from the runner
  log, not a release field.

- **Default `lsjson` silently HEADs every object.** ModTime and MimeType each do
  a HEAD per object unless suppressed, turning a listing into a 148,917-HEAD storm;
  proper listing must pass `--use-server-modtime --no-mimetype`. The suppressed
  correct path is receipt-backed; the storm magnitude is source-only.
  [`The HEAD-per-object footgun`](docs/mechanism.md#the-head-per-object-footgun)
  · `head-per-object-storm-mechanism`, `head-per-object-suppressed-at-smoke`

- **The pacer is error-driven backoff, not "AIMD on delay" concurrency.** The S3
  calculator keys on error/retry state and decays inter-request sleep to zero
  below `minSleep`; it never reacts to latency and never adapts concurrency.
  [`Retries and the pacer`](docs/mechanism.md#retries-and-the-pacer-error-driven-decays-to-zero)
  · `s3-pacer-is-error-driven`, `pacer-adapts-sleep-not-concurrency`

- **The memory/OOM and exit-0 questions stay open at scale.** Smoke peaked near
  70 MB and settles nothing at 10^8 keys; the reported exit-0-after-OOM behaviour
  is an unsettled third-party report about the v1.67-era `sync` path, not the
  v1.74.4 listing path the release ran or the v1.76.1 one now pinned.
  [`The exit-0-on-OOM report and its caveats`](docs/running.md#the-exit-0-on-oom-report-and-its-caveats)
  · `fast-list-memory-at-scale`, `oom-exit-zero-report`
  **Release update:** on the flat 13.9M fixture the walk was killed at the
  8 GiB limit with subject exit -9 (`rclone.795fbd66217b.s1`). At 16 GiB it
  completed with a peak RSS of 8,121,012 KiB (`rclone.d92a513cb0f2.s1`). The
  flat `--fast-list` arm completed the same fixture at 73,764 KiB
  (`rclone.997236778cca.s3`). The killed row's exit code was -9, not 0; that
  the kill was the memory limit acting is a diagnosis from the runner log, not
  a release field.

## Limitations and open questions

### Coverage gaps

- Smoke exercised request shape and completeness only; no comparative numbers
  exist; the scale rows are in the release section above and are diagnostic.
- `ListObjectVersions` was not smoked during groundwork or in the release
  (unversioned bucket), and `EDGE_BUCKET=none` defers unicode / weird-key /
  multipart-ETag fidelity.
- During groundwork only one non-default `--checkers` value and only the
  default `--s3-list-chunk` ran; neither was swept. The release rows carry
  `recursive-walk` arms at several `--checkers` values (section above), as
  single runs, not a sweep.
- v1.76.1 has no verifier-checked receipt; its only runs through the harness
  are the current releases' rows (section above). Its listing path
  was bounded against v1.74.4 by source diff and by one paired observation on a
  2,549-key prefix; the AWS SDK, `smithy-go`, `x/net`, `extsort` and Go
  toolchain moves underneath it were not read ([`docs/mechanism.md`](docs/mechanism.md#what-changed-at-v1761)).
- The directory-preserving recursive arm has no groundwork receipt and no
  release row. Rclone's `IsDir` output does not by itself distinguish a real
  trailing-slash object from synthesized hierarchy, so the mode is useful only
  with key-by-key missing/extra verification.

### Tool risks

- A key with a `.` or `..` path segment is printed in full-width form (`．．`)
  by `lsjson` and `lsf`, not as stored; the adapter does not undo it, and no
  bucket with such keys has been listed. Source reading, unchanged between
  v1.74.4 and v1.76.1 ([`docs/mechanism.md`](docs/mechanism.md#what-changed-at-v1761)).
- From v1.76.0 a listing whose `https://` endpoint redirects to plaintext HTTP
  fails instead of following the redirect. For the S3 backend no flag restores
  the old behaviour: `--allow-https-downgrade` lifts only the transport's check,
  not the S3 client's own redirect policy. Source reading.

### Harness and verifier notes

- etag is `-` in every mode by design: rclone's S3 listing path surfaces no raw
  ETag, so the adapter declines it rather than assert a false field.
- A live NOAA bucket drift (mtime-only) was observed mid-session and flagged to
  the manifest owner; it is a third-party event, not a tool finding — claim
  `noaa-bucket-drift-event`.

### Benchmark questions

- Does `--fast-list` stay memory-bounded, or hit an OOM cliff, on a deep or
  enormous keyspace under a cgroup cap?
  **Release update:** one `recursive-fastlist` row completed the flat 13.9M
  fixture at 73,764 KiB peak RSS under an 8 GiB limit
  (`rclone.997236778cca.s3`); no larger fixture ran in that mode.
- Can the exit-0-after-OOM report be reproduced with a sync-shaped workload — and
  what does it say about the pinned version versus the reporter's v1.67?
- At what `--checkers` does the forced walk beat or lose to the flat `ListR`, and
  how do `--s3-list-chunk` and v1-vs-v2 trade off at scale?
  **Release update:** not answered; the release does not establish width
  effects, and no arm swept `--s3-list-chunk` or list-version.
- Does an interrupted listing leave usable output, given no LIST crash-resume
  state exists in source?
  **Release update:** the walk row killed at 8 GiB on the flat fixture
  returned no row count (`rclone.795fbd66217b.s1`); that it had issued every
  page and written nothing is a diagnosis from the runner log, not a release
  field.

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the request patterns, pagination, pacer, memory, and output model | [`docs/mechanism.md`](docs/mechanism.md) |
| Reproduce the image and see exactly what smoke did or deferred | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested-subject, eligibility, and claim status data | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect registered inputs for the shared derived-image build | [`build/image.json`](build/image.json) |
| See which research file describes which version, including the v1.74.4 → v1.76.1 delta | [`research/README.md`](research/README.md) |
| Audit how every old ledger row and status-bearing prose claim became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved reconciliation in [`research/`](research/) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the immutable v1.74.4 smoke receipts and capability probes, and the v1.76.1 observations | [`receipts/`](receipts/) |

## Provenance

**Mixed provenance.** This page combines firsthand source, image, and smoke work
with inherited secondhand notes compiled from public sources.
The seed was not a run record. See
[`research/tool-page.md`](research/tool-page.md) and
[`research/reconciliation.md`](research/reconciliation.md). The groundwork was
done at v1.74.4; the move to v1.76.1 on 2026-12-16 is a source delta and a
paired observation recorded in
[`research/v1.76.1/report.md`](research/v1.76.1/report.md), not a new run
record.

## Evidence boundary

Source and documentation explain mechanisms and risks; only a committed receipt
confirms run-dependent study behavior. Smoke observations are single-run
groundwork facts, not benchmark results, and are not bound across different
execution paths. Rows in `results/` are the public projection of the campaign
ledger, separate from the receipts here; neither is a benchmark result.
