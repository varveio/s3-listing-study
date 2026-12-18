# s5cmd

[s5cmd](https://github.com/peak/s5cmd) is a Go CLI that lists an S3 bucket by walking one ListObjectsV2 continuation chain, printing each object as a text or JSON row; its worker-pool speed reputation is about transfers, not listing.
The study runs the upstream project unmodified — anonymous access uses s5cmd's own `--no-sign-request` flag, not a fork or patch.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Completed FourCast with the staged count in all three configurations; serial or on harness-supplied shards, so not carried further.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md).
s5cmd ran as v2.3.0 in two adapter modes: `recursive-with-dirs`, serial, and
`fanout-fixture-with-dirs` at widths 64 and 256 on shard lists the harness
supplied.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `fanout-fixture-with-dirs` c64 | diagnostic | completed, 4,081,170 / 4,081,170 | `PRESSURE_DEGRADED` | `s5cmd.aa2e95836603.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `fanout-fixture-with-dirs` c256 | diagnostic | completed, 4,081,170 / 4,081,170 | `PRESSURE_DEGRADED` | `s5cmd.8d2cb472a090.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `recursive-with-dirs` | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `s5cmd.0e182c90f9cf.s1` | `2026-12-functional-screen` |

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

Largest fixture attempted: FourCast, 4,081,170 staged keys.
`recursive-with-dirs` went no further under rule 3; the assisted fan-out cells
fill no selection place and were not carried further
([outcome matrix](../../results/2026-12-functional-screen/REPORT.md#outcome-matrix)).

s5cmd returns all five contract fields.

**Historical (2026-09-scale-diagnostics).** In the September 2026 release, the
Java-era scale diagnostics, s5cmd ran as v2.3.0, to the 66.4M-key NBM fixture on
harness-supplied shards. Its rows and their reading are in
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
| Tested subject | Upstream s5cmd `v2.3.0` (commit `991c9fb`), run anonymously from upstream's own published image `peakcom/s5cmd:v2.3.0` pinned by digest. Full canonical identity is in [`data/tool.json`](data/tool.json). |
| Exercised coverage | During groundwork: every previously registered listing mode was smoked: recursive, delimiter, JSON, ListObjects v1, all-versions, full-path, and the hand-built per-prefix fan-out. The directory-preserving and integrated-fan-out modes were not exercised during groundwork; the release ran `recursive-with-dirs`, `fanout-with-dirs` and `fanout-fixture-with-dirs` on fixtures to 66.4M objects (section above). Transfers (`cp`/`sync`) are out of scope. |
| Correctness | The verifier PASSed all ten smoke receipts with 0 duplicates/missing/extra in each; the full-bucket modes and the fan-out union each matched all 148,917 manifest keys, and the scoped runs matched their smaller scopes. The recursive normalizer that retains `DIR` rows has parser coverage and no groundwork receipt; release rows exist (section above), and counts there are cardinality agreement, not a verifier verdict. See [`docs/running.md`](docs/running.md). |
| Smoke observation | A receipted recursive full-bucket run listed 148,917 keys and exited 0 in 16.96 s at a 40.3 MB peak RSS. This is a single groundwork run, not a benchmark result. |
| Results | No calibrated benchmark or comparative result exists in this study. The current release's rows for this tool (section above) are diagnostic; smoke timing and memory values in this table describe single groundwork runs. |

## How it works

A single `s5cmd ls` issues one ListObjectsV2 call per URL and consumes the
pages with a plain serial loop over an unbuffered channel — no worker pool and
no keyspace sharding. The `--numworkers` pool (default 256) parallelizes only
the downstream `cp`/`rm`/`mv` transfers, never the LIST. Listing is streaming
(each object printed as it arrives, no accumulation), a wildcard is one
recursive List plus a client-side filter, and page size is fixed at S3's own
1,000-key ceiling. The only way to list multiple prefixes concurrently is the
user-built fan-out: `s5cmd run <file>` dispatches per-prefix `ls` lines through
the same pool. Full detail: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

The [upstream](https://github.com/peak/s5cmd) surface and this study's actual
coverage are shown in separate columns.

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `ls` (recursive / delimiter / full-path) | List a bucket or prefix through ListObjectsV2, recursively or one level deep, as text or absolute paths. | Smoked anonymously against one public bucket; every scope PASSed the verifier. **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `recursive` (the 4.08M fixture only; section above). Delimiter and full-path did not run in the release. |
| Recursive `ls` retaining `DIR` rows | Preserve trailing-slash objects that s5cmd classifies as directories during an undelimited listing. | Capsule and parser fixture added after a scale diagnostic; no groundwork receipt; release rows exist (section above). **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `recursive-with-dirs` (the 4.08M fixture only; section above). |
| `ls --json` | Emit one JSON object per key. | Smoked during groundwork; same key set as recursive, output-only difference. Not run in the release. |
| `ls --use-list-objects-v1` / `ls --all-versions` | List through the legacy ListObjects v1 API or ListObjectVersions. | Both smoked and PASSed during groundwork; all-versions validates the request/output contract only, on a non-versioned bucket. Neither ran in the release. |
| `run <file>` + `--numworkers` | Execute a batch of commands in parallel through the worker pool. | The smoke-era hand-built union was complete. The current `fanout-with-dirs` capsule drives the same mechanism in one measured process; no groundwork receipt; release rows exist (section above). **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `fanout-with-dirs` (fixtures to 66.4M objects) and as adapter mode `fanout-fixture-with-dirs` (the 66.4M fixture, shards from the fixture bundle; section above). |
| `cp` / `sync` (transfer) | Parallel object transfer — the tool's headline feature. | Not run during groundwork or in the release: out of listing scope and mutating. |

Detailed mode and source coverage is in
[`docs/mechanism.md`](docs/mechanism.md), while build and smoke coverage is in
[`docs/running.md`](docs/running.md).

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **Listing is one serial ListObjectsV2 chain, not a parallel lister.** Source
  shows one call per URL consumed serially, and a captured trace corroborates it
  as a single continuation-token chain for one `ls`; behavior at scale is not
  receipt-settled.
  [`Listing is one serial, paginated stream`](docs/mechanism.md#listing-is-one-serial-paginated-stream)
  · `ls-is-one-serial-list-chain`, `serial-listing-at-scale-unverified`
  **Release update:** the single-process `recursive` arm ran only on the
  4.08M fixture in the release (section above); no release row shows a lone
  `ls` above that fixture.

- **All parallelism is transfer-side — except the `run` fan-out.** `--numworkers`
  does nothing for a lone `ls`, but `s5cmd run` dispatches its `ls` lines through
  the same pool, so a per-prefix batch lists concurrently.
  [`The run/--numworkers fan-out dispatch`](docs/mechanism.md#the-run--numworkers-fan-out-dispatch)
  · `parallelism-is-transfer-side-for-lone-ls`, `numworkers-sizes-run-fanout-concurrency`

- **The hand-built fan-out covers the bucket completely.** Four prefix shards
  plus the unprefixed remainder, unioned, listed 148,917 keys with zero
  duplicates; its speed against a native parallel lister is unmeasured.
  [`The run/--numworkers fan-out dispatch`](docs/mechanism.md#the-run--numworkers-fan-out-dispatch)
  · `fanout-completeness-verified`, `fanout-speed-vs-native-unverified`
  **Release update:** the fan-out on harness-supplied shards returned a count
  that matched the 66.4M fixture (`s5cmd.962211b4b344.s1`); that is
  cardinality agreement, not key-by-key verification, and the release makes no
  cross-tool comparison.

- **The 1,000-key page size is S3's ceiling, not an s5cmd deficit.** s5cmd never
  sets `MaxKeys`, so S3 returns its own 1,000-key maximum; no real-S3 client can
  exceed it, so this only matters versus tools that parallelize pages across
  sharded prefixes.
  [`Page size`](docs/mechanism.md#page-size-1000-is-s3s-ceiling-not-an-s5cmd-disadvantage)
  · `page-size-1000-is-s3-ceiling`

- **`--log trace` is the only request-level window.** `--stat` counts operations
  and `--log debug` shows nothing per-request, but `--log trace` writes full SDK
  request/response records to stdout, making the per-page count obtainable.
  [`Observability`](docs/mechanism.md#observability)
  · `log-trace-exposes-per-request-pages`

## Limitations and open questions

### Coverage gaps

- Edge-key fidelity (unicode, spaces, tabs, newlines, multipart ETags) is
  deferred with the edge-case fixture (`EDGE_BUCKET=none`); the study adapter
  does not reproduce whitespace-bearing keys byte-for-byte.
- Multi-version and delete-marker fidelity of `--all-versions` needs a versioned
  bucket.
- Transfer commands (`cp`/`sync`) and their memory reports are out of listing
  scope and were not run.
- The directory-preserving recursive mode has no groundwork receipt; release
  rows exist (section above). Its delimiter-free request cannot produce
  CommonPrefixes, but a key-by-key verification, which the release does not
  perform, still decides whether its retained `DIR` rows reconstruct the
  fixture.
- The integrated `fanout-with-dirs` mode has no groundwork receipt; release
  rows exist (section above). Its plan must state disjoint, complete
  first-character shards or explicit safe prefixes; the adapter refuses
  duplicates, while fixture analysis and key-by-key verification remain
  responsible for proving that the union is complete.

### Benchmark questions

- Serial listing at 10^6–10^8 keys, quantified against parallel-capable tools.
  **Release update:** the lone-`ls` arm ran only at 4.08M in the release
  (section above), and the release makes no cross-tool comparison.
- v1 vs v2 vs ListObjectVersions cost — smoke saw roughly 17 s / 70 s / 87 s on
  the same bucket, single-run observations only.
- Fan-out throughput sweeping `--numworkers` and shard granularity.
- `--retry-count` behavior under throttling, and memory at scale.
  **Release update:** the 66.4M fan-out row peaked at 1,380,592 KiB
  (`s5cmd.962211b4b344.s1`); the release rows carry peak RSS per attempt
  (section above) and do not establish a curve.

### Inherited reports not settled here

- The survey figures (15M objects in 733 s; killed at 15M objects; ~11 GB RAM
  syncing 400k files; a 1.5× vs `aws s3api` figure) are scale/timing or transfer
  claims that smoke does not decide. The 2025 re-testing pointer remains unread.

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the listing, concurrency, memory, output, and observability model | [`docs/mechanism.md`](docs/mechanism.md) |
| Reproduce any smoke receipt and see exactly what ran or was deferred | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested-subject, eligibility, and claim status data | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect registered inputs for the shared derived-image build | [`build/image.json`](build/image.json) |
| Audit how every old ledger row and prose claim became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved reconciliation in [`research/`](research/) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the observations and immutable run records | [`receipts/`](receipts/) |

## Provenance

**Mixed provenance.** This page combines firsthand source review and anonymous
smoke runs with inherited secondhand notes compiled from public sources. The
seed was **not a run record**, so every inherited claim was treated as
unverified until source or a receipt settled it. See
[`research/tool-page.md`](research/tool-page.md) and
[`research/reconciliation.md`](research/reconciliation.md). Cross-cutting claims
that name s5cmd alongside other tools live in `docs/open-questions.md`.

## Evidence boundary

Source and documentation explain mechanisms and correct the inherited framing;
only a committed receipt confirms run-dependent study behavior, and an `[OBS]`
capability probe supports without confirming. Smoke observations are facts about
single groundwork runs, not benchmark or comparative results. Rows in `results/`
are the public projection of the campaign ledger, separate from the receipts
here; neither is a benchmark result.
