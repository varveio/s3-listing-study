# pS3

[pS3](https://github.com/jboothomas/ps3) ("parallel S3") is a Go command-line tool that lists an entire S3 bucket by discovering key prefixes through a brute-force character walk and then paginating them in parallel, printing each object as a plain text line.
It is an unmaintained single-author project that cuts no releases or tags and is licensed GPL-3.0; this study reviewed and ran the upstream project itself at pinned default-branch HEAD `9428492`, not a fork.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> Prefix-count 500 completed every fixture it entered with the staged count, to the 13.9M-key flat fixture, and ran the NARA timed stage; prefix-count 5000 is unresolved on FourCast.
> Each current release is diagnostic: its ceiling supports neither a calibrated
> benchmark nor a ranking, and the four replay releases also permit no comparison
> by wall time. A row's `purpose` is a field of that row: the timed stages'
> `measurement` rows keep their release's ceiling. Every release:
> [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

Its rows are in
[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md)
and [`2026-12-nara-timed`](../../results/2026-12-nara-timed/REPORT.md). pS3 ran
as version 0.1.16 in one adapter mode, `list`, at prefix-count 500 (default) and
5000; its pager holds at most 256 requests, the width every row records, and its
prefix discovery is uncapped. It signs its requests.

| fixture | subject vCPUs | configuration | purpose | outcome | timing grade | attempts | release |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| FourCast | 2 | `list` c256, prefix-count 500 | diagnostic | completed, 4,081,170 / 4,081,170 | `TIMING_VALID` | `ps3.10584f53708d.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `list` c256, prefix-count 5000 | diagnostic | no bound evidence | — | `ps3.0b5e4e28d5ae.s1` | `2026-12-functional-screen` |
| FourCast | 2 | `list` c256, prefix-count 5000 | diagnostic | timed out (subject exit 124), no count | `PRESSURE_DEGRADED` | `ps3.0b5e4e28d5ae.s2` | `2026-12-functional-screen` |
| FourCast | 2 | `list` c256, prefix-count 5000 | diagnostic | completed, 4,081,170 / 4,081,170 | `PRESSURE_DEGRADED` | `ps3.e6de221da23e.s1` | `2026-12-functional-screen` |
| NARA | 2 | `list` c256, prefix-count 500 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `ps3.34539fc09381.s1` | `2026-12-functional-screen` |
| NARA | 8 | `list` c256, prefix-count 500 | diagnostic | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `ps3.2aa24f457863.s1`, `ps3.841e3c620f3c.s1`, `ps3.a6a08b689b38.s1` | `2026-12-nara-timed` |
| NARA | 8 | `list` c256, prefix-count 500 | measurement | completed, 13,540,310 / 13,540,310 | `TIMING_VALID` | `ps3.57d25bb903a3.s1`, `ps3.57d25bb903a3.s2`, `ps3.57d25bb903a3.s3` | `2026-12-nara-timed` |
| flat | 2 | `list` c256, prefix-count 500 | diagnostic | completed, 13,868,442 / 13,868,442 | `TIMING_VALID` | `ps3.9f9017fe3119.s1` | `2026-12-functional-screen` |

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

Largest fixture attempted: flat, 13,868,442 staged keys, in the screen; NARA in
the timed stage. The selection set prefix-count 500 aside at its first
preference, all five contract fields, so it ran no post-selection diagnostic
([the selection](../../results/2026-12-functional-screen/REPORT.md#the-selection)),
and the blockchain stage's rule advanced two other tools
([blockchain report](../../results/2026-12-blockchain-diagnostics/REPORT.md#who-is-behind-this)).
Prefix-count 5000 went no further than FourCast: its first attempt has no bound
evidence, its one replacement timed out on a `PRESSURE_DEGRADED` attempt, and a
revisit under a 7,200 s limit completed on a `PRESSURE_DEGRADED` attempt, so the
cell stays unresolved as registered
([FourCast rows](../../results/2026-12-functional-screen/REPORT.md#fourcast-minimum-4082-pages);
[controls and revisits](../../results/2026-12-functional-screen/REPORT.md#controls-and-revisits)).

pS3 returns key, size and mtime. In both releases each completed pS3 attempt
recorded one 4xx answer, which neither report explains
([screen](../../results/2026-12-functional-screen/REPORT.md#request-counts-the-rows-do-not-explain);
[NARA stage](../../results/2026-12-nara-timed/REPORT.md#the-18-measurement-rows)).
Its signed rows named the credential secret's latest version, and which version
each received is not recorded
([disclosures](../../results/2026-12-functional-screen/REPORT.md#disclosures)).

**Historical (2026-09-scale-diagnostics).** In the September 2026 release, the
Java-era scale diagnostics, pS3 ran as 0.1.16 on FourCast only. Its rows and
their reading are in
[that report](../../results/2026-09-scale-diagnostics/REPORT.md); below this
section, "the release" and "Release update" refer to that release.

The rows are an allowlisted public projection of each campaign's ledger; the
original result files and logs are private. Everything below this section is the
groundwork layer, and the receipts under `receipts/` in this directory are
groundwork evidence that does not cover the release rows.

## At a glance

Groundwork subject: the pinned build, smoke runs and source study from August 2026. The current release's rows are in the section above.

| Question | Current answer |
| --- | --- |
| Tested subject | pS3 v0.1.16 at pinned upstream HEAD `9428492` (no fork). The source does not compile, so the study runs upstream's committed prebuilt amd64 binary `pS3.0-1-16` inside a study container, under qemu emulation on an arm64 runner. Full canonical identity is in [`data/tool.json`](data/tool.json). |
| Exercised coverage | During groundwork: no listing was produced. Only capability and build probes ran: `--version`/`--help`, one anonymous `list-objects-v2` attempt, and a native source-compile attempt. `list-object-versions` and `head-objects` were not exercised during groundwork or in the release. Scale behaviour was not exercised during groundwork; the release ran `list` on fixtures to 4.08M objects (section above). |
| Correctness / verifier | Blocked during groundwork. pS3 has no unsigned request path, so under `CREDS=none` every listing mode is blocked and the verifier had no output to check. In the release the cited row's count matched the fixture (section above); that is cardinality agreement, not key-by-key verification. |
| Results | No calibrated benchmark or comparative result exists in this study. Of the current releases' rows for this tool (section above), three NARA-stage rows have purpose `measurement` and the rest are diagnostics; every one sits in a diagnostic release whose ceiling permits no wall-time comparison. Smoke timing and memory values in this table describe single groundwork runs. |
| Smoke observation | The one anonymous `list-objects-v2` attempt exited 1 with no listing; separately, an unpromoted observation recorded a bare no-credentials environment returning exit 0 with empty output. These are single-run groundwork facts, not benchmark results — both are claimed and cited under [What we learned](#what-we-learned). |

## How it works

Starting from the empty prefix, pS3 issues `ListObjectsV2` for each character in a
fixed 81-character alphabet and, when a prefix returns a full page (more than 999
keys), recurses by appending the next character, launching each descent in its own
goroutine. The accumulated large prefixes are paginated in parallel under a package
`var maxSemaphore = 256`, while the discovery goroutines themselves are unbounded;
objects stream through a channel to 256 printer workers. There is no delimiter,
prefix, or max-keys flag, so it lists whole buckets only, and it has no unsigned
request path. Full detail: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

The upstream subcommand surface and this study's actual coverage are shown
separately. No mode can run anonymously — pS3 has no unsigned request path — so
anonymous coverage is blocked by capability, not by choice. The `list` mode has
since run under a scoped list-only credential.

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `list-objects-v2` | Brute-force prefix fan-out over ListObjectsV2, recursive, full bucket only. | One anonymous attempt, exit 1, no listing; source read. No groundwork receipt for a listing; release rows exist (section above). **Release:** ran in `2026-09-scale-diagnostics` as adapter mode `list` (fixtures to 4.08M objects; section above). |
| `list-object-versions` | List object versions through the ListObjectVersions API. | Not run; blocked by the same auth wall. Command source is absent from the checkout. |
| `head-objects` | List and HEAD every object (inferred from the name and a helper). | Not run; command source is absent from the checkout. |
| `list-test` | Unmodified cobra scaffold; a development placeholder. | Not run. |

## What we learned

Each finding links its owning explanation and its canonical claim ID; claim IDs
resolve in [`data/claims.json`](data/claims.json).

- **pS3 has no unsigned or anonymous request path.** It builds its session with
  the default shared-config credential chain only, so under `CREDS=none` every
  listing mode is blocked; the one committed receipt settles narrowly that the
  anonymous `list-objects-v2` attempt exited 1 with no listing.
  [`Failure surface`](docs/running.md#capability-receipts)
  · `no-unsigned-request-path`, `list-anon-exit-1-narrow`

- **With bare no-credentials it can exit 0 with empty output — a false
  success.** An observation (not a committed receipt) recorded pS3 exiting 0 with
  zero objects and no error when the environment lacks a config-file redirect, a
  result a caller cannot distinguish from an empty bucket.
  [`Failure surface`](docs/mechanism.md#failure-surface)
  · `silent-exit-0-on-bare-no-creds`

- **The pinned source does not compile and the shipped binary is not
  reproducible from it.** A native build attempt failed on missing imports and a
  selector error, and the committed binary exposes three subcommands whose source
  is absent from the checkout.
  [`Source-build failure`](docs/running.md#source-build-failure)
  · `source-does-not-compile`, `binary-not-reproducible-from-source`

- **Listing concurrency cannot be capped.** The pager is a package `var` of 256
  and prefix discovery spawns unbounded goroutines, with no flag for either, so
  pS3 cannot run inside the shared `CONCURRENCY_CAP` of 8.
  [`Concurrency`](docs/mechanism.md#concurrency-a-256-pager-var-unbounded-discovery)
  · `discovery-goroutines-unbounded`, `no-concurrency-flag-uncappable`
  **Release update:** the release rows ran at the fixed width of 256, recorded as `c256` (section above).

- **The fixed 81-character alphabet silently drops out-of-alphabet keys.** Because
  discovery only extends prefixes with bytes from that set, any key whose next
  distinguishing byte falls outside it is never discovered — a source-level
  correctness gap not yet demonstrated at runtime.
  [`Keyspace division`](docs/mechanism.md#keyspace-division--a-brute-force-character-walk)
  · `alphabet-is-fixed-81-char-var`, `out-of-alphabet-keys-dropped`

## Limitations and open questions

### Coverage gaps

- During groundwork no listing ran (the release rows above did);
  `list-object-versions` and `head-objects` were never exercised in either
  layer, and their command source is absent from the checkout.
- Out-of-alphabet key handling needs an edge fixture (`EDGE_BUCKET=none`,
  deferred) and credentials to demonstrate at runtime.

### Harness and verifier blockers

- pS3 has no unsigned path, so under `CREDS=none` it produces no listing and the
  shared verifier has nothing to check.
- Listing concurrency is uncappable, so pS3 cannot run inside the shared
  `CONCURRENCY_CAP`; participation needs a solo window or a package-var patch.
  **Release update:** the release ran it at its fixed width of 256 against the replay instrument (section above).
- The tested binary is amd64-only and ran under qemu emulation; benchmark timing
  needs a natively common architecture.
  **Release update:** the release rows ran on `n4-highcpu` machines (the `machine.type` field in the rows), not under emulation.

### Benchmark questions

- Do the author's blog figures (about 94,000 objects per second, roughly 7x versus
  aws s3api and 5x versus s5cmd, on local non-AWS S3) reproduce? They are
  internally checkable because aws-cli and s5cmd are study subjects.
- What is the discovery-LIST tax at scale on a sparse deep-shared-prefix keyspace,
  and how does `--prefix-count` trade discovery overhead against parallelism?
  **Release update:** the `--prefix-count 5000` arm issued 469,241 replay requests for a 4,082-page fixture and reached the 1,800 s cap without a count (`ps3.31a9e4da68b2.s1`); that arm ran against a replay server capped at 512 concurrent requests, so its wall is not clean, and the trade-off is not established.
- How do memory and throughput behave with the in-memory prefix list and 256
  workers at millions of keys?
  **Release update:** peak RSS was 92,116 KiB on the 4.08M-object fixture in `ps3.55c79d26bce0.s1`; no larger fixture was attempted.

### Tool risks to test

- Reproduce the silent exit-0 false success and the out-of-alphabet key drop.
- Exercise the source-located region-selection bug, the error-swallowing
  nil-dereference in the discovery helper, and the `--debug`/`--trace` output
  suppression.

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand the discovery, concurrency, memory, output, and failure model | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the container was built and why listing runs were blocked | [`docs/running.md`](docs/running.md) |
| Inspect canonical identity, tested subject, study states, and claim status | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Read the study container recipe | [`build/Dockerfile`](build/Dockerfile) |
| Audit how every old ledger row and status-bearing prose claim became atomic current claims | [`research/claims-migration.md`](research/claims-migration.md) and the preserved reconciliation in [`research/`](research/) |
| Read the historical pre-restructure landing page | [`research/tool-page.md`](research/tool-page.md) — frozen historical research, not the current entry point |
| Inspect the observations and immutable run records | [`receipts/`](receipts/) |

## Provenance

**Mixed provenance.** This page combines firsthand source-and-run groundwork — an
independent clone and full source read of the pinned checkout, committed
capability and build receipts, and labeled observations — with inherited
secondhand material: the mechanism and weakness-hypothesis narrative and the
third-party blog numbers. The seed was source-read only and is **not a run record**.
Groundwork corroborated the mechanism against source but promoted no
behavior on that basis alone. See [`research/tool-page.md`](research/tool-page.md)
and [`research/reconciliation.md`](research/reconciliation.md).

## Evidence boundary

Source and documentation explain mechanisms and risks; only a committed receipt
confirms run-dependent behavior, and here that is limited to the anonymous
exit-1 attempt, the version self-report, and the source-compile failure.
Observations, including the bare-environment exit-0 note, are not receipts, and no
benchmark result exists. Rows in `results/` are the public projection of the campaign ledger, separate from the receipts here; neither is a benchmark result.
