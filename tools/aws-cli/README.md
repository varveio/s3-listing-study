# AWS CLI

[aws-cli](https://github.com/aws/aws-cli) is AWS's official command-line client; it lists an S3 bucket through the `ListObjectsV2` continuation-token paginator and prints the keys as text, JSON, or one of several other output formats.
It exposes two independent listing surfaces — the high-level `aws s3 ls` and the low-level `aws s3api list-objects-v2` (plus the legacy V1 `list-objects` and `list-object-versions`) — both serial and single-threaded, with no listing-concurrency knob anywhere; aws-cli is also the study's pinned harness client, at version 2.36.0 — one patch behind the 2.36.1 the groundwork and the release ran, while this page now describes 2.44.1 — so a sibling build produces the listings every other tool is checked against.

> **Study status (2026-09-scale-diagnostics).** This tool's standing in the current release:
> Completed the 4.08M-object fixture with a count that matched it, in 700.0 s (`aws-cli.a7d9377bd706.s1`); serial by construction and not carried further.
> The release is diagnostic: no attempt in it carries `purpose = measurement`, so
> nothing here is a calibrated benchmark or a ranking. Report and data:
> [`results/2026-09-scale-diagnostics/REPORT.md`](../../results/2026-09-scale-diagnostics/REPORT.md).

## In the current release

The release `2026-09-scale-diagnostics` is diagnostic: it settles what ran, what each run returned, and how much memory it used; no row in it is a calibrated measurement, and nothing here is a ranking.
In the release aws-cli ran as version 2.36.1 in one adapter mode, `s3api-v2-text`. No fixture count was staged for FourCast in this release; "count matched" on this page means the capture report's 4,081,170 from the study's working notes, not a release field.

| fixture | attempts | outcomes | timing grades of completed rows | row cited in the report |
| --- | ---: | --- | --- | --- |
| FourCast 4.08M | 9 | SUCCEEDED 8, CANCELLED 1 | `TIMING_VALID` 6, `NOT_APPLICABLE` 1, `PRESSURE_DEGRADED` 1 | `aws-cli.a7d9377bd706.s1` |

Largest fixture attempted: FourCast 4.08M. No larger one was scheduled because aws-cli lists through one serial `ListObjectsV2` chain with no listing-parallelism control, so the 143M-object fixture would be about 143,000 sequential pages (a reading of the tool's source, not a release field); "not carried further" is a study decision, not a measured limit of the tool.

A timing grade (`TIMING_VALID`, `PRESSURE_DEGRADED`, `CAPACITY_FAILED`, `INSUFFICIENT_EVIDENCE`, `NOT_APPLICABLE`) describes how well the replay instrument delivered its declared latency treatment on that row, not whether the tool succeeded; the definitions are in [`docs/instrument.md`](../../docs/instrument.md#how-a-release-grades-the-delivered-treatment).

Report: [`results/2026-09-scale-diagnostics/REPORT.md`](../../results/2026-09-scale-diagnostics/REPORT.md); findings page: [`RESULTS.md`](../../RESULTS.md); rows: [`results/2026-09-scale-diagnostics/attempts.jsonl`](../../results/2026-09-scale-diagnostics/attempts.jsonl).

The rows are an allowlisted public projection of the campaign ledger; the original result files and logs are private. The receipts under `receipts/` in this directory are groundwork evidence and do not cover the release rows.

## At a glance

Groundwork subject: the pinned build, smoke runs and source study from July–August 2026, on 2.36.1. The capsule was retargeted to 2.44.1 on 2026-12-16; nothing has run on 2.44.1 beyond the local observations named below. The current release's rows are in the section above.

| Question | Current answer |
| --- | --- |
| Tested subject | aws-cli 2.44.1 from the official Linux x86-64 installer archive, pinned by checksum, source pinned at commit `11e51128`, unmodified, run anonymously with `--no-sign-request`. The groundwork smoke ran the official image `amazon/aws-cli:2.36.1` (source `12d962d2`), and the release ran 2.36.1 in the study toolbox. Full canonical identity is in [`data/tool.json`](data/tool.json). |
| Exercised coverage | During groundwork, on 2.36.1: both surfaces (`s3 ls` and `s3api` V2, legacy V1, and versions), the `text`, `json`, and `yaml-stream` output formats, delimiter-root listing, a resume round-trip probe, and a manual prefix fan-out. Every smoke mode ran anonymously and passed the verifier. Scale behaviour was not exercised during groundwork; the release ran `s3api-v2-text` on fixtures to 4.08M objects (section above). |
| Correctness | On 2.36.1, every mode matched its own registered scope in the manifest, and the two full-bucket executions (`s3 ls --recursive` and `s3api-v2-text`) matched all 148,917 keys; a four-shard-plus-remainder fan-out reconstructed the whole bucket with zero duplicates and zero missing or extra keys. No verifier has run on 2.44.1, so [`data/tool.json`](data/tool.json) records the current subject as smoke `not-run` and verification `not-attempted`; the 2.44.1 adapter round-trip over one prefix is an observation ([`docs/running.md`](docs/running.md#2441-retarget-checks-observations-not-receipts)). |
| Smoke observation | The full-bucket 2.36.1 `s3api-v2-text` run listed 148,917 keys and exited 0 in about 26 s. This is a single groundwork fact, not a benchmark result. |
| Results | No calibrated benchmark or comparative result exists in this study. The current release's rows for this tool (section above) are diagnostic; smoke timing and memory values in this table describe single groundwork runs. |

## How it works

aws-cli lists through a single serial `ListObjectsV2` continuation-token
paginator in both the `s3 ls` and `s3api` surfaces; there is no listing
concurrency anywhere, and the only way to parallelise is to fan out disjoint
`--prefix` invocations by hand. Memory use is decided by the output *format*,
not the command: `s3 ls`, `s3api --output text`, and `s3api --output
yaml-stream` stream page-by-page, while `--output json` (the default), `yaml`,
and `table` buffer the whole result set before printing. Resume is a manual
`--starting-token` chunking primitive that persists nothing. Full account:
[`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

The [upstream](https://github.com/aws/aws-cli) surface and this study's actual
coverage are shown in separate columns.

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `s3 ls` | High-level recursive or delimiter listing with fixed text output. | Ran recursively over the full bucket and non-recursively at the delimiter root, both verifier PASS. |
| `s3api list-objects-v2` | Low-level ListObjectsV2 pagination with a projectable output format. | Ran full-bucket and three scoped prefixes in `text`, plus `json` and `yaml-stream` on one prefix, all PASS. **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `s3api-v2-text` (fixtures to 4.08M objects; section above). |
| `s3api list-objects` / `list-object-versions` | Legacy V1 Marker pagination and version listing. | Ran one prefix each, verifier PASS. |
| Manual prefix fan-out | Not a tool feature: N caller-run disjoint-prefix invocations, unioned. | Four prefix shards plus a delimiter-root remainder reconstructed the full bucket clean. |
| `--page-size`, timeouts, retries | Pagination and resilience tunables. | Defaults read from source; no page-size sweep and no fault injection against S3 was run. A local stand-in probed retries on 2.36.1 and 2.44.1 (an observation, not a receipt). |

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **Memory behavior splits by output format, not by command surface.** `s3 ls`,
  `s3api --output text`, and `s3api --output yaml-stream` stream and hold no key
  set, while `--output json`/`yaml`/`table` buffer the entire result via
  `build_full_result()` — so any memory claim must name the surface *and* the
  format.
  [`Memory behavior by output format`](docs/mechanism.md#memory-behavior-by-output-format)
  · `memory-format-split`
  **Release update:** the streaming `s3api-v2-text` mode peaked at 85,076 KiB on the 4.08M-object fixture in `aws-cli.a7d9377bd706.s1`; the buffered formats did not run in the release.

- **There is no listing parallelism anywhere; the only parallel path is a manual
  prefix fan-out.** Both surfaces run one serial paginator; concurrency exists
  only in transfers, and a caller-run four-shard fan-out reconstructed the full
  bucket clean.
  [`Concurrency`](docs/mechanism.md#concurrency--serial-listing-supported-by-source-and-one-probe)
  · `no-listing-parallelism`, `fanout-union-reconstructs-bucket`

- **Both surfaces are one serial ListObjectsV2 request stream.** Source shows a
  synchronous paginator loop in each; a single `--debug` probe of one s3api
  invocation observed the single-thread continuation chain, but that is one
  invocation, not an exhaustive per-flag sweep.
  [`Request patterns`](docs/mechanism.md#request-patterns)
  · `both-surfaces-paginate-listobjectsv2`, `serial-single-thread-one-probe`

- **Resume is a manual chunking primitive, not crash-safe.** `--max-items` →
  `NextToken` → `--starting-token` probe on 2.36.1 returned 2,549 distinct keys
  across its two legs, matching the prefix's registered count (a count, not a
  key-by-key check), but nothing persists the token, so a killed unbounded run has nothing to resume from. No process was
  killed in the probe.
  [`Pagination and continuation`](docs/mechanism.md#pagination-and-continuation-resume)
  · `resume-primitive-round-trips`, `resume-token-not-persisted`

- **`s3 ls` without `--recursive` lists only the first delimiter level.** It
  shows folders as `PRE` rollups rather than the whole bucket — a common footgun
  that the delimiter-root smoke run confirmed.
  [`Request patterns`](docs/mechanism.md#request-patterns)
  · `s3-ls-nonrecursive-lists-first-level`

## Limitations and open questions

### Coverage gaps

- No page-size sweep (`page-size-ceiling-sweep`) was run, and no fault
  injection of the timeouts, or of retries against S3
  (`timeout-retry-behavior-under-fault`); the retarget's retry probe ran
  against a local stand-in only.
- Nothing has run on 2.44.1 through the benchmark worker: the release rows and
  every groundwork receipt are 2.36.1, and the 2.44.1 checks are observations
  ([`docs/running.md`](docs/running.md#2441-retarget-checks-observations-not-receipts)).
- The buffered `--output json`/`yaml`/`table` path was not driven to a
  many-million-key OOM; whether it OOMs at scale is unsettled by smoke.
  **Release update:** only the streaming `s3api-v2-text` mode ran in the release, so this remains open.

### Tool risks

- **Retry timing moved between the two versions this page names.** From 2.40.0
  the standard retry mode backs off from 50 ms rather than 1 s for
  non-throttling errors, charges more quota per such retry, and retries an
  unmodeled HTTP 429; S3 `SlowDown` keeps the 1 s base. Runs on 2.36.1 and
  2.44.1 are not interchangeable under faults
  ([`Retries and timeouts`](docs/mechanism.md#retries-and-timeouts)).
- **Releases 2.38.1 through 2.43.2 accept a truncated listing page as
  complete**, a regression upstream fixed in 2.43.3; both versions this study
  pinned retry it instead
  ([`Failure surface`](docs/mechanism.md#failure-surface)).

### Scale-dependent hypotheses

- The secondhand 15M-objects/1110s throughput figure
  (`throughput-15m-1110s-secondhand`), the ~8h billion-object extrapolation
  (`billion-objects-eight-hour-estimate`, `billion-objects-serial-roundtrips`),
  and the third-party ~12M-object mid-run failure
  (`twelve-million-midrun-failure-thirdparty`) are inherited and unexecuted;
  smoke scale cannot speak to them.
  **Release update:** `aws-cli.a7d9377bd706.s1` completed the 4.08M-object fixture with a count that matched it (section above); no larger fixture was attempted, so these figures remain unexecuted and the release rows are diagnostic, not comparative.

### Benchmark questions

- Does buffered `--output json` OOM at scale versus streaming `text`/`yaml-stream`?
- How does single-invocation serial pagination compare to a k-way prefix
  fan-out, and where do diminishing returns or throttling begin?
- What is the confirmed common architecture and page-size optimum for the
  campaign?

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the two surfaces, request stream, concurrency, and memory-by-format model | [`docs/mechanism.md`](docs/mechanism.md) |
| Reproduce the image and see every smoked mode, the fan-out union, and the capability probes | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested subject, study states, and claim status data | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect registered inputs for the shared derived-image build | [`build/image.json`](build/image.json) |
| Audit how every old ledger row and prose finding became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved review in [`research/`](research/) |
| See how the capsule moved from 2.36.1 to 2.44.1 and which research file describes which version | [`research/README.md`](research/README.md) and [`research/2.44.1/report.md`](research/2.44.1/report.md) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the observations and immutable run records | [`receipts/`](receipts/) — `smoke/` holds the 2.36.1 groundwork records, `observations-2.44.1/` the retarget's paired observations |

## Provenance

**Mixed provenance.** This page combines firsthand source, image-selection, and
smoke work with inherited secondhand notes compiled from AWS documentation and
one GitHub issue. The seed was not a run record. The metadata cells and the
mechanism, output-format, anonymous-access, and resume claims were re-derived
from the pinned source and checked against committed receipts; the scale claims
remain inherited and unexecuted. See [`research/tool-page.md`](research/tool-page.md)
and [`research/reconciliation.md`](research/reconciliation.md).

On 2026-12-16 the capsule was moved from 2.36.1 to 2.44.1 as a bounded delta
from source: the listing core in aws-cli's own code and its vendored botocore
is byte-identical between the two commits (the urllib3 and CPython layers
beneath were not audited), the
two listing-path changes (retry defaults, content-length enforcement) were read
and anchored, every ledger anchor was re-checked at the new commit, and the
CLI surface and adapter were compared on both builds. That record is
[`research/2.44.1/report.md`](research/2.44.1/report.md); its observations are
under `receipts/observations-2.44.1/` and are not receipts.

## Evidence boundary

Source and documentation explain the mechanisms and risks; only a committed
receipt confirms run-dependent study behavior. A `--debug` probe is an
observation of one invocation, not a receipted run, and smoke observations are
not benchmark results. Rows in `results/` are the public projection of the campaign ledger, separate from the receipts here; neither is a benchmark result.
