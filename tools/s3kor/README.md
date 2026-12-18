# s3kor

[s3kor](https://github.com/sethkor/s3kor) is a Go re-implementation of a subset of the `aws s3` CLI whose `ls` subcommand lists an S3 bucket and prints one plain-text key per line.
Its "parallel" reputation is transfer-side only: `ls` is a single serial ListObjectsV2 pagination chain, and its per-page goroutines and `-c` flag only buffer already-fetched pages for the printer rather than issuing concurrent LIST requests; the study tests upstream directly (no fork), under a GPL-3.0 license, at release v0.2.2 of a project revived in December 2026 after more than four years without a release.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed FourCast with the staged count, key only (`s3kor.e51a39b221c9.s1`); serial, run on the first rung only.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md).
s3kor ran as v0.2.2 in one adapter mode, `list`, serial; it signs its requests.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `list` | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `s3kor.e51a39b221c9.s1` | `2026-12-functional-screen` |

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

Largest fixture attempted: FourCast, 4,081,170 staged keys. No later rung was
run: rule 3 runs a single continuation chain on the first rung only
([outcome matrix](../../results/2026-12-functional-screen/REPORT.md#outcome-matrix)).

s3kor returns the key only: no size, ETag, mtime or storage class. Its signed
row named the credential secret's latest version, and which version it received
is not recorded
([disclosures](../../results/2026-12-functional-screen/REPORT.md#disclosures)).

**Historical (2026-09-scale-diagnostics).** In the September 2026 release, the
Java-era scale diagnostics, s3kor ran as v0.0.37 on FourCast only. Its rows and
their reading are in
[that report](../../results/2026-09-scale-diagnostics/REPORT.md); below this
section, "the release" and "Release update" refer to that release.

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

Current subject: s3kor **v0.2.2**, retargeted on 2026-12-16; the current release's one row ran v0.2.2 (section above). The `2026-09-scale-diagnostics` rows and the groundwork receipts under `receipts/smoke/` describe v0.0.37.

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream s3kor at release tag `v0.2.2`, commit `f6531dc`, installed from the official GoReleaser Linux amd64 archive (no upstream image or Dockerfile was found). The binary self-reports `0.2.2 f6531dcc7d4d… 2026-12-15T15:25:19Z`. The groundwork receipts describe the earlier pin `v0.0.37` (`844fe3d`). Canonical identity is in [`data/tool.json`](data/tool.json). |
| Exercised coverage | v0.2.2: one local observation against a local S3-compatible server (2,500 keys, three pages), both modes, plus credential, flag and prefix-spelling edge cases; no credentialed listing against AWS S3 (one credential-starved probe against AWS S3 failed before listing), no local listing longer than three pages; the current release's one row (section above) is its only listing beyond that. v0.0.37: the anonymous groundwork smoke (blocked, arm64). Groundwork era: three authenticated `list` diagnostic attempts on amd64 over `s3://noaa-normals-pds/normals-hourly/` (each exit 0, 2,549 lines, no verifier verdict); only attempt 3 records its tool version (v0.0.37), while attempts 1 and 2 record none and ran a different subject image. v0.0.37 in the release: `list` rows to 4.08M objects (section above). |
| Correctness | No verdict for either version. In the v0.2.2 local observation every listing's normalized key set equalled the seeded set, which is agreement with a seed list, not verification against a manifest. The groundwork-era authenticated attempts produced listings that nothing audited against a reference manifest. |
| Observation | At v0.2.2, under the study's retired credential-starved environment, `ls` exits 2 with `role ARN is not set` and no panic; with no credential at all it exits 1. Single local runs, not receipts. |
| Results | No calibrated benchmark or comparative result exists in this study. The current release's row (section above) is diagnostic and ran v0.2.2; the `2026-09-scale-diagnostics` rows ran v0.0.37. |

## How it works

`ls` builds one ListObjectsV2 request with a bucket and optional prefix and drives the
`aws-sdk-go-v2` paginator through one serial continuation-token chain — no keyspace division,
delimiter or page-size control. Each fetched page is handed to its own goroutine, which sends it to
a single printer through a channel whose capacity is the new `-c/--concurrent` flag (default 30), so
`-c` buffers pages but does not add LIST concurrency. Requests are always signed through the AWS
default credential chain; there is no `--no-sign-request` equivalent. Keys print one per line on
stdout; notices and errors go to stderr. Full detail: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `list` | Recursively list a bucket or prefix through ListObjectsV2, printing one key per line. | v0.2.2: the adapter's argv against a local S3-compatible server, once plus four repeats (observation, not a receipt). v0.0.37: anonymously **blocked** in groundwork. Groundwork era: three authenticated diagnostic attempts (exit 0, unverified; only attempt 3 records v0.0.37). **Release:** ran in `2026-09-scale-diagnostics` (fixtures to 4.08M objects; section above). |
| `list-versions` | List every object version and delete marker via ListObjectVersions (`--all-versions`), printing `<versionId> <key>`. | v0.2.2: once against a local S3-compatible server on an unversioned bucket (observation). v0.0.37: anonymously **blocked** in groundwork; not run in the release. |

s3kor's transfer subcommands (`cp`, `sync`, `rm`) are out of listing scope and were not exercised.

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **s3kor cannot list a bucket without credentials.** Every listing request is
  signed through the default AWS credential chain; the only anonymous client in
  the source is a region probe. At v0.2.2 a starved environment ends in a setup
  error (exit 2) and a missing credential in a request-time error (exit 1); the
  v0.0.37 receipts record a panic instead.
  [`Credentials: no unsigned path`](docs/mechanism.md#credentials-no-unsigned-path)
  · `no-unsigned-listing-path`, `credential-starved-listing-blocked`, `session-build-panic`

- **Listing is one serial paginator, and `-c` does not change that.** `ls`
  walks a single ListObjectsV2 chain with only a bucket and prefix. Since v0.1.1
  `ls` accepts `-c/--concurrent`, but it only sizes the buffer of fetched pages;
  one local observation found `-c 1` and `-c 1000` printing identical bytes on a
  three-page fixture.
  Whether serial listing is a scale weakness is a benchmark question.
  [`Listing is one serial paginator`](docs/mechanism.md#listing-is-one-serial-paginator)
  · `listing-is-serial-paginator`, `transfer-concurrency-flags-not-listing`, `serial-listing-scale-cost-unverified`
  **Release update (v0.0.37):** the cited row `s3kor.8514c3397199.s1` issued 4,082 replay requests for the 4,082-page fixture (`replay.requests` in the row), consistent with one serial chain; the release does not establish the scale cost.

- **The `ls` shutdown race the groundwork found is gone from the source.** At
  v0.0.37 `List` started its printer before binding the channel it read; v0.2.2
  binds the channel first and gives the printer its own completion signal.
  Print order across pages is still not guaranteed by the source, and runtime
  behaviour at scale is unobserved.
  [`The hand-off to the printer`](docs/mechanism.md#the-hand-off-to-the-printer)
  · `ls-concurrency-race-source`, `ls-race-runtime-behavior-unverified`
  **Release update (v0.0.37):** all nine release attempts on the 4.08M-object fixture completed (section above); the row schema does not record whether the race occurred.

- **Memory is streaming but not back-pressured.** Each page waits in its own
  goroutine when the printer falls behind, so the `-c` buffer caps buffered
  pages, not blocked senders. This is a source reading; whether it exhausts
  memory at scale is unverified.
  [`Memory model`](docs/mechanism.md#memory-model)
  · `memory-streaming-not-backpressured`, `memory-oom-at-scale-unverified`
  **Release update (v0.0.37):** peak RSS was 50,176 KiB on the 4.08M-object fixture in `s3kor.8514c3397199.s1`; no larger fixture was attempted.

- **Upstream revived in December 2026.** After no release since 2021, six
  releases (v0.1.0 to v0.2.2) appeared on 2026-12-15, including the move to
  `aws-sdk-go-v2`; the README's `--auto-region` drift is fixed along the way.
  The change is recent and concentrated, so this pin may go stale soon.
  [`research/v0.2.2/report.md`](research/v0.2.2/report.md#freezing-the-subject)
  · `upstream-dormant`, `region-flag-doc-drift`

## Limitations and open questions

### Coverage gaps

- No credentialed v0.2.2 listing has run against AWS S3. On the replay
  instrument v0.2.2 has one row, the FourCast listing in the section above;
  its other coverage is local observations of at most three pages per listing,
  plus one credential-starved probe against AWS S3 that failed before listing.
- Every listing mode is blocked without credentials. A scoped, list-only
  credential is the minimal grant needed to run at all.
  **Release update:** the release ran v0.0.37's `list` under such a credential; `list-versions` did not run.
- `list-versions` is manifest-comparable only on an unversioned bucket, and
  `normalize.py` does not enforce that. Canonical claim
  `list-versions-manifest-comparable-only-unversioned`.
- The v0.0.37 anonymous capability probes ran arm64, and the groundwork-era
  authenticated diagnostic attempts (only the third records v0.0.37) ran amd64; v0.2.2 ships native amd64 and arm64 binaries and
  was observed on amd64. Canonical claims `amd64-native-support`,
  `smoke-ran-arm64-native`.

### Harness and verifier blocker

- s3kor cannot participate in an anonymous-only (`CREDS=none`) benchmark. Its
  benchmark eligibility is `conditional` in [`data/tool.json`](data/tool.json) —
  a decision for the owner about whether to grant a scoped credential.
  **Release update:** a scoped credential was granted for the release rows (section above).
- The default invocation's page buffer changed with the subject: v0.2.2's
  default `-c` of 30 against v0.0.37's fixed 50. The adapter does not emit `-c`;
  whether to expose it is an owner decision, disclosed in
  [`docs/running.md`](docs/running.md#adapter-contract).

### Benchmark questions

- How does serial-list wall-clock scale with page count versus tools that shard
  prefixes, given list concurrency fixed at 1 and 31 attempts per request?
- Does the goroutine-per-page hand-off stay bounded on million-object listings,
  or grow goroutines and heap without limit?
- Does `list-versions` differ in performance from plain `list`?

### Tool risks to test

- Whether v0.2.2's printer hand-off ever hangs, reorders or loses rows on a
  large listing.
- Whether output-order non-determinism matters for any downstream consumer that
  assumes sorted output.

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the listing, concurrency, memory, and failure model | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the image is selected, what has run at each version, and what could not | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested-subject, eligibility, and claim status data | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Build the local subject image | [`build/Dockerfile`](build/Dockerfile) |
| Read how the understanding was derived, version by version | [`research/README.md`](research/README.md) |
| Audit how every old ledger row became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved reconciliation in [`research/`](research/) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the immutable observations and run records | [`receipts/`](receipts/) — `smoke/` for v0.0.37, `observations-v0.2.2/` for v0.2.2 |

## Provenance

**Mixed provenance.** This page combines firsthand source review — the v0.0.37
groundwork and a blind re-derivation at v0.2.2 — a blocked v0.0.37 smoke
attempt and local v0.2.2 observations with an inherited secondhand seed, a
one-line prior-art catalog entry compiled from public sources. The seed was
**not a run record**. Upstream activity is a dated observation of the public
repository, not a firsthand source read. See
[`research/tool-page.md`](research/tool-page.md),
[`research/reconciliation.md`](research/reconciliation.md) and
[`research/v0.2.2/report.md`](research/v0.2.2/report.md).

## Evidence boundary

Source and documentation explain mechanisms and risks; only a committed receipt
confirms run-dependent study behavior. Here the receipts confirm a v0.0.37
capability finding — that version could not list unsigned — and the v0.2.2
observations are labelled observations, not receipts; neither is a listing
correctness or benchmark result. Rows in `results/` are the public projection of the campaign ledger, separate from the receipts here; neither is a benchmark result.
