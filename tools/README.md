# Tools

One directory per tool, and everything we know about a tool lives in its
directory: what it is, how its listing works, how we ran it, what we observed,
and the evidence behind every observation. This page is the map: who is in
the study, which listing strategy each one uses, and where each stood in the
`2026-09-scale-diagnostics` release, the Java-era scale diagnostics. The
current releases are five 2026-12 releases. Four ran on the Go replay server:
`2026-12-functional-screen` screened thirteen of these tools under rules
committed before the data (one reading of the selection order came after the
first fixture's attempts), with a four-cell live stage on one bucket, and each
tool's outcome in it is a row of its report's
[outcome matrix](../results/2026-12-functional-screen/REPORT.md#outcome-matrix);
`2026-12-nara-timed`, `2026-12-blockchain-diagnostics` and
`2026-12-scale-extension` are the later replay stages, each run on some of
them. The fifth, `2026-12-live-scale`, is five single runs of Swath alone on
live S3 at a tuned width. Each tool page's release section lists its rows in
every 2026-12 release.

Two things to hold onto while reading. Every release is diagnostic, not a
ranking: the 2026-09 one says what each tool completed and what happened at
the largest fixture it was taken to, and "not carried further" is a study
decision, not a measured limit. And "count matched" means the row count agreed with the
expected count (the staged fixture count, less any keys a tool leaves out by
design), or with the capture's count where none was staged; it is not
key-by-key verification. The short version of the findings is
[`../RESULTS.md`](../RESULTS.md); the numbers and attempt ids are in each
release's report, every release indexed in
[`../results/README.md`](../results/README.md#releases).

## Start here

| You want | Where to look |
| --- | --- |
| What a tool is and what we observed | `<tool>/README.md`, the tool page; its release section carries its rows in the current 2026-12 releases and a dated line for `2026-09-scale-diagnostics` |
| How its listing works under the hood | `<tool>/docs/mechanism.md` |
| To run it the way the study ran it | `<tool>/docs/running.md` |
| The evidence behind a claim | `<tool>/data/claims.json`; raw groundwork run records live in `<tool>/receipts/` |
| The full directory contract | [`../docs/operating/tool-structure.md`](../docs/operating/tool-structure.md) |
| To add a new tool | [`../docs/operating/tool-onboarding.md`](../docs/operating/tool-onboarding.md) |

## The tools, by listing strategy

Four strategies cover every tool here. The strategy predicts where a tool
struggles better than its language or its age does.

### Serial pagination

One `ListObjectsV2` continuation chain: request a page, wait, request the
next. Works on any bucket shape; the wall is time, since a billion objects is
a million sequential pages.

| Tool | How it lists | In `2026-09-scale-diagnostics` |
| --- | --- | --- |
| [`aws-cli`](aws-cli/) | `s3api list-objects-v2`, one page at a time | Completed the 4.08M fixture, count matched, in 700.0 s. Not carried further. |
| [`MinIO mc`](minio-mc/) | A serial client-side iterator | Completed 4.08M, count matched, in 419.7 s. Not carried further. |
| [`s3kor`](s3kor/) | Serial listing; its parallelism is in transfers | Completed 4.08M, count matched, in 411.0 s; three other rows returned one row more. Not carried further. |
| [`s5cmd`](s5cmd/) `ls` | One serial chain; see also "supplied partitions" below | Its serial arm ran on 4.08M only. |
| [`obstore`](obstore/) (0.12.1) | A Python library over Rust `object_store`: one demand-driven `ListObjectsV2` chain, run through a small study-written launcher | No rows: registered after that release; its 2026-12 rows are on its page. Groundwork: source research at the pinned tag and local observations against an S3 emulator and the Go replay server. |

### Prefix discovery

Use the bucket's `/`-separated structure to create parallel jobs, one per
directory. Fast on a bushy namespace; collapses on a flat one or on one
dominant directory, because pagination inside a directory is still serial.

| Tool | How it lists | In `2026-09-scale-diagnostics` |
| --- | --- | --- |
| [`rclone`](rclone/) | A per-directory walk that fans directories across `--checkers` workers, or a flat single-sweep chain | Completed 143M in 667.0 s at c64, nine rows short of the fixture count. The walk was killed at the 8 GiB limit on the flat 13.9M fixture and completed at 16 GiB with 7.7 GiB resident; its flat single-sweep mode did the same cell in 72 MiB. |
| [`s7cmd`](s7cmd/) | Parallel prefix discovery, then sequential pagination per leaf (the s3ls-rs engine) | Count matched at 13.5M in 601.0 s. Returned no count at 66.4M and reached the 7,200 s cap on the skewed 143M fixture; on the flat fixture it drained the whole bucket serially in 1,289.5 s. |
| [`s4cmd`](s4cmd/) | Client-side `delimiter=/` recursion over the legacy v1 API | No attempt: the replay server serves `ListObjectsV2` only, and s4cmd needs credentials on live S3. |
| [`Daft`](daft/) (v0.7.26) | `daft.from_glob_path`: a per-directory `delimiter=/` walk, each directory in its own task, that falls back to one flat serial chain for a subtree with too many sub-directories; key and size only, marker objects filtered | No rows: not in the study when that release ran; its 2026-12 rows are on its page. Groundwork: a source reading of the v0.7.26 tag and local observations of the released wheel against an emulator and the Go replay server. |

### Speculative range splitting

Invent boundaries in the keyspace and list the ranges in parallel. Needs no
directories; the cost is probe requests and guesses that can land badly.

| Tool | How it lists | In `2026-09-scale-diagnostics` |
| --- | --- | --- |
| [`S3P`](s3p/) | Recursive bisection of the keyspace using synthetic midpoint keys | Completed 143M, count matched, in 4,238.8 s at c16 in its key-only mode. The release does not establish CPU or width effects. |
| [`PS3`](ps3/) | Brute-force character expansion of the keyspace | Completed 4.08M, count matched, in 369.3 s, with 18,372 replay requests for 4,082 pages (`ps3.55c79d26bce0.s1`). The wider arm, at `--prefix-count 5000`, reached the 1,800 s cap without a count after 469,241 requests (`ps3.31a9e4da68b2.s1`). |
| Swath ([Java, retired](swath-java/)) | Range splitting with work stealing: a cheap initial division, then idle workers steal and re-split busy ranges while the run proceeds. The tool we build; same rules as every other subject. | Every Swath row in that release ran the Java implementation (final version 0.3.2), whose capsule is kept at [`swath-java/`](swath-java/) as their record. Completed 143M, count matched, in 173.7 s at c256 on a larger replay server than the other tools had. Every replay row on the small-directory fixtures failed the timing gate because of the instrument's structure-probe defect. On live S3, once each: 1.07 billion rows in 5 m 41 s, 960 million in 9 m 45 s. Upstream has since rewritten Swath in Go; that implementation is the row below. |
| [`Swath`](swath/) (Go, v0.6.0) | Range splitting without work stealing: by default a delimiter seed cuts the keyspace into tiles unless the scope's first page holds the whole listing, each tile is listed by its own continuation chain, and the worker listing a range may split it at a page boundary when scheduling demand permits. The tool we build; same rules as every other subject. | No rows: this implementation was not in that release; its 2026-12 rows are on its page. Groundwork: a source derivation of the v0.6.0 tag and local observations of the released binary, every adapter mode over a 318-object emulator bucket, empty and populated prefixes, edge keys and prefixes, and chosen timestamps from a stub endpoint (UTC years 0000, 0001, 0987 and 2026 accepted in all three modes; times the binary wrote as years -0001 and 10000 refused, since the contract's four-digit year represents 0000 to 9999), plus one three-part dataset made by adding an option the adapter does not set. |
| [`DataChain`](datachain/) (0.63.4) | A Python library run through the study's launcher, as a streamed listing (`list_storage`) or as a snapshot saved in its own SQLite catalog (`read_storage`). Key ranges read in parallel: one `Delimiter=/` request after the first page starts ranges at the folders past it, and a range that keeps paging may be split at computed keys; past 10,000 rows page fetches can go to up to `min(8, usable CPUs)` child processes. One documented switch turns splitting off. | No rows: added after that release; its 2026-12 rows are on its page. Groundwork: a source derivation of the 0.63.4 tag and local observations of the built wheel, both modes over a 321-object emulator bucket (keys ending or starting in `/` are dropped by design) and against the pinned Go replay server on generated fixtures of 25,000 to 1,000,000 keys, where every request the server counted was a listing request answered 2xx. |
| [`disky`](disky/) (`cloud` @ `1e0b516`, no release) | Adaptive range splitting in `disk-tree bulk-list -a`: one seed range; a thread two pages into its range can queue the upper part of what remains, cut at a synthesized key, when another thread is idle and such a key fits, and the thread that takes it sends a `HeadObject` on that key before listing from it; Parquet shards. | No rows: disky was not in that release. Groundwork only: a source derivation and local observations of a build from the pinned commit. On a 6,031-object emulator bucket both modes listed every key. On the replay server the adaptive mode failed once it split, because the server does not serve `HeadObject` (405), a limit of the instrument. |

### Supplied partitions

List ranges someone else provides: an inventory, a previous listing, a shard
file. Parallelises well once the cuts are known; cannot help on an unfamiliar
bucket.

| Tool | How it lists | In `2026-09-scale-diagnostics` |
| --- | --- | --- |
| [`s3-fast-list`](s3-fast-list/) | Splits the keyspace at user-supplied cut-points (`-k` hints); serial without them; holds every key in memory until one Parquet write at the end | Completed 66.4M, count matched, in 333.8 s on cut-points the harness generated, with 11,347,320 KiB peak RSS. One other attempt was killed at 8 GiB; one failed at 16 GiB with exit 0. |
| [`s5cmd`](s5cmd/) `run` | Fans per-prefix `ls` jobs through its worker pool from a shard list | Completed 66.4M, count matched, in 352.2 s, on shard lists the harness supplied. Not carried further. |

### Research candidates

Source-only research entries, not runnable capsules, with no study run records or published results. None is open at present.

### Not run, kept for context

These are not single-bucket listers and do not enter the runs. They are here
because they show where listing work lands in practice; see
[`../docs/open-questions.md`](../docs/open-questions.md).

Hadoop S3A, Spark `InMemoryFileIndex`, Iceberg and Delta maintenance
operations, `s3pd` (a downloader), the legacy Python `s3p`, and
`s3sync`/`s3s3mirror`.

| Subject | Why it has a page |
| --- | --- |
| [Pure Storage 67B-object result](pure-storage/) | Ran on FlashBlade hardware, not AWS; `unverifiable` with the resources we have, so it stays separate from AWS results. |
| [S3 Inventory / S3 Metadata](s3-inventory/) | Not a tool under test: the baseline that makes this whole category conditional. |

## How the tools were reached

Groundwork split the roster by how a tool can be reached at all: aws-cli,
s5cmd, s7cmd, rclone, minio-mc, s3-fast-list and Swath list public buckets
anonymously (Swath here meaning the Java implementation the 2026-09 release ran); s3p,
s3kor, s4cmd and ps3 expose no unsigned request path and ran under a scoped
list-only credential. Groundwork receipts under each
`receipts/` directory are single smoke runs against one small public bucket,
with no verifier verdict; they are not comparable to anything. The release
rows are a separate layer, and no row in either layer carries a verifier
verdict, so "ran" and "verified" remain separate facts.

## What the evidence labels mean

| State | Meaning |
| --- | --- |
| `unverified` | Testable, but the available evidence does not settle it. |
| `supported` | Public source, documentation, or a bounded observation supports it; this does not claim the study reproduced the behavior. |
| `confirmed` | Reproduced in this repo with a committed receipt containing the invocation, environment, and output or its hash-bound location. |
| `unverifiable` | Cannot be settled with surviving public evidence or resources available to the study. The reason is recorded. |

A reputable source, including AWS's own documentation, can help us understand a
tool but does not show that we ran it. Only an exact run recorded in this repo
can make a run-dependent observation `confirmed`.

Editorial disposition is a separate ledger field: `retained`, `corrected`, or
`contradicted` describes how current wording relates to the inherited seed and
does not imply a stronger evidence state. Frozen research and repository law
still use the legacy uppercase forms: `VERIFIED: no` maps to `unverified`,
`CONFIRMED` to receipt-backed `confirmed`, and `UNVERIFIABLE` to
`unverifiable`. A legacy runtime `CORRECTED` promotion requires a receipt;
current ledgers carry correction separately so a source-supported correction is
not mislabeled as a reproduced run.

## Inside a tool directory

Every runnable tool uses the same layout:

- `README.md` — the tool page: what it is and what we observed
- `data/` — machine-readable identity (`tool.json`) and the claims ledger
  (`claims.json`)
- `docs/` — how it works (`mechanism.md`) and how to run it (`running.md`)
- `adapter/` — typed Python command compilation, native row counting, and
  explicit verifier normalization, with `fixtures/` where a tool has synthetic
  adapter QA
- `build/` — the pinned tool-payload recipe and image registration
- `research/` — the frozen research trail the page was derived from
- `receipts/` — immutable run records

The purpose and content contract for every layer is defined in
[`../docs/operating/tool-structure.md`](../docs/operating/tool-structure.md). Contextual entries
(`pure-storage`, `s3-inventory`) are README-only directories. `swath-java` keeps
the full layout as the record of a retired implementation: it is not a
runnable subject, and its data files keep the id `swath` its release rows carry.

Nothing is run on the host — see
[`../docs/methodology.md`](../docs/methodology.md) § 3a. Comparative images use
one published study base and one final image per tool. Each payload prefers the
selected release's checksum-pinned official binary, archive, or package.
