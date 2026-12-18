# disky

[disky](https://github.com/Open-Athena/disky) lists a bucket to Parquet shards as the first step of a storage-usage analyser; its adaptive mode, `disk-tree bulk-list -a`, starts from one key range and lets a worker that is two pages into a range queue the upper part of what remains, cut at a synthesized key, when another is idle and such a key fits; the worker that takes it sends a `HeadObject` on that key before listing from it.
The study builds the lister from commit `1e0b516` of the project's `cloud` branch, since it has no release; the command still carries the project's former name, `disk-tree`.
Varve, which maintains this study, builds Swath, whose range engine is this mode's closest neighbour on the roster; the same rules apply to both, as [Provenance](#provenance) says.

> **Study status (2026-12 releases).** This tool's standing in the current releases:
> No rows: on replay its adaptive mode sends `HeadObject`, which the servers used do not answer, and it lists only signed, which kept it out of the live stage.
> Each current release is diagnostic: its ceiling permits no wall-time comparison
> and no ranking, so nothing here is a calibrated benchmark. A row's `purpose` is
> a field of that row: the timed stages' `measurement` rows keep their release's
> ceiling. Every release: [`results/README.md`](../../results/README.md#releases); `2026-09-scale-diagnostics` is historical.

## In the current release

**No rows.** disky has no attempt in the current releases
([what has not run](../../results/2026-12-functional-screen/REPORT.md#what-has-not-run)).
On the replay server its adaptive mode sends `HeadObject`, which the server
configurations used do not answer; a newer server build has an opt-in
implementation that these releases neither enable nor qualify. It was not in the
live stage either: it lists only signed, and the access check had the signing
role's `HeadObject` of an existing key answered 403. The largest fixture
attempted is therefore none.

Everything below this section is the groundwork layer; the receipts under
`receipts/` in this directory are groundwork evidence.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream disky at commit `1e0b516a57c1eeac994ab158c1634f990333170f` (2026-12-15), unmodified: GitHub's source archive of that commit pinned by SHA-256, installed from upstream's own `uv.lock` on a checksum-pinned CPython 3.12. Signed requests only. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: both modes over a 6,031-object local emulator bucket, whole and under four prefixes (two spelled like options), and on the study's replay server with a fixture of the same objects. Nothing ran on AWS S3 or GCP Batch. Release: none. |
| Correctness and verifier | No verifier verdict exists. The row count requires disky's own success marker, whose ranges and count the normaliser checks; that marker is not a completeness check. |
| Smoke observation | Groundwork, one run per configuration: both modes listed the 6,031-object emulator bucket to exit 0 with the same normalised rows. A single local observation, not study smoke, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists. |

## How it works

`-P` processes of `-w` threads share one queue of key ranges, seeded with the
whole bucket or one prefix. A thread lists its range with one `ListObjectsV2`
paginator and, from its second page on, can queue the upper part of what
remains when another thread is idle and a split key fits inside it; `-P` × `-w`
is the most ranges listed at once. A range that starts at a non-empty key
begins with a `HeadObject` on that key, because S3's `StartAfter` excludes
it. Each process that emits rows writes Parquet shards; the run ends with a duplicate-key check
and a `_SUCCESS.json` marker. Full account: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `adaptive` | `bulk-list -a` at `-P` processes × `-w` threads: the adaptive range splitter. | Groundwork: the emulator bucket, whole and with the prefixes `folder/`, `data/` and `-a/`; on the replay server, where the adapter refuses it, by hand: the run failed once it split. Default mode for plans; a plan must state `-P`. Planned on live S3 only (`-P 8` and `-P 2`), not yet run. Release: none. |
| `serial` | The same command at `-P 1 -w 1`, the configuration guaranteed to disable donation: a cold whole-bucket run is one continuation chain and sends no `HeadObject`. Kept as the one configuration the adapter permits on the replay endpoint, and then only without a prefix. | Groundwork: the emulator bucket, whole and with the prefix `--help/` (seed HEAD 404, listed), and the replay server over the whole bucket (listed completely); with the prefix `folder/` on the replay server the seed HEAD was answered 405 and the run exited 1. In no plan. Release: none. |
| Planned mode (no `-a`), `--warm-from`, GCS, R2 and Hugging Face sources | Prefix discovery; seeding from an earlier run; other stores. | Not exercised in either layer. |

Build, argv, the normaliser and the observations are detailed in
[`docs/running.md`](docs/running.md).

## What we learned

Claim IDs resolve in [`data/claims.json`](data/claims.json). Each finding is
read from source at the pinned commit; where a local observation also showed
it, that was one run on one small bucket.

- **The adaptive mode needs `HeadObject` answered as S3 answers it.** Every
  range that starts at a split key or a prefix begins with a HEAD on that key;
  a final error other than 404 or `NoSuchKey`, after botocore's own retries,
  fails the run, and the study's replay server answers 405. [mechanism](docs/mechanism.md#requests),
  `head-refusal-fails-the-run`, `replay-server-answers-head-405`.
- **A false 404 loses keys and still reports success.** An object whose key
  is exactly a split key is listed only through the HEAD; when a proxy answered
  404, three such objects were missing from a run that exited 0.
  [running](docs/running.md#the-replay-instrument-and-the-head),
  `false-404-omits-split-key-object`.
- **Over a whole bucket, the serial configuration lists through
  `ListObjectsV2` alone.** At `-P 1 -w 1` the one thread is never idle, so it
  never splits and a whole-bucket run sends no HEAD; on the replay server it
  listed every key in one chain. With a prefix it still sends one HEAD, on the
  seed key, which the replay server refused.
  [mechanism](docs/mechanism.md#dividing-the-key-space),
  `serial-mode-sends-no-head`.
- **`-w 0` reports an empty listing as complete.** No thread starts, nothing
  is requested, and the run exits 0 with a marker recording 0 objects.
  [mechanism](docs/mechanism.md#widths), `zero-threads-false-success`.
- **The storage class cannot be carried.** On S3 the stored code is 1 for
  STANDARD and 0 otherwise, and a HEAD-built row can code a STANDARD object 0;
  the study emits four fields. [mechanism](docs/mechanism.md#output),
  `storage-class-lossy`, `head-row-storage-class-differs`.

## Limitations and open questions

### Tool risks (source-derived)

- Split keys are synthesized without a length bound and can exceed S3's key
  limit near it (`split-keys-unbounded-length`).
- On AWS S3, `HeadObject` needs `s3:GetObject`; a list-only credential may
  fail a run once it splits. Not run.
- No step detects an omitted key (`no-omission-check`).

### Harness and instrument

- disky's adaptive mode cannot finish on the study's replay instrument once
  a range that does not start empty is taken (any split, or a prefix): the
  server does not serve `HeadObject` and answers it with 405. That is a limit
  of the instrument, not a defect of the tool. To serve it, the server would
  have to answer `HEAD /<bucket>/<key>` with 200 and the object's size, ETag
  and time for a fixture key, and 404 for any other; a proxy doing exactly
  that let the run complete ([running](docs/running.md#the-replay-instrument-and-the-head)).
  The study runs `adaptive` on live S3 only, serialized and as a diagnostic,
  under the methodology's rule for subjects the instrument cannot serve.
- A live row has no staged count; it is checked against a same-window aws-cli
  reference listing, by count only.
- The subject is a commit, not a release.

### Unverified

Throughput, memory growth with the listing and the widths, and completeness at
scale are unknown (`throughput-unverified`, `memory-scaling-unverified`,
`completeness-at-scale-unverified`).

## Navigate this directory

- `adapter/` — how the harness invokes disky (`command.py`) and turns its
  shards into contract rows (`normalize.py`).
- `build/` — the build recipe from the pinned commit, its hash-pinned build
  backend and the image registration.
- `data/` — identity (`tool.json`) and every claim with its evidence
  (`data/claims.json`).
- `docs/` — how disky lists (`mechanism.md`) and how the study builds, runs
  and checks it (`running.md`).
- `research/` — the source report the claims derive from (`report.md`) and
  the onboarding checklist (`onboarding.md`).
- `receipts/` — the local observations: the build, the emulator runs and the
  replay-server runs, with their records and scripts.

## Provenance

All of this entry is the study's own first-hand work at the pinned commit:
the source report, the build and the local observations. The source report is
not a run record, and the observations under `receipts/` are not run receipts
either. Varve maintains the study and builds Swath; the report
compares disky's adaptive mode with Swath's range engine from public source
only, holds both to the same evidence rule and ranks nothing, and disky's
repository does not mention Swath.

## Evidence boundary

Source reading establishes mechanisms and risks. The local observations show
what one build did on one host against an emulator and the replay server, on
6,031 objects. No receipt-backed run, study smoke run, verifier verdict or
benchmark exists for disky.
