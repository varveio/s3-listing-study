# Swath — running

How this study builds Swath v0.6.0, how the harness runs and checks it, what
one local observation of the released binary showed, and what has not been
run. The tested identity (version `0.6.0`, commit
`4428c7ce12e173acc46a7c6965e776a58f4f7c70`, upstream
[varveio/swath](https://github.com/varveio/swath) unmodified) is recorded in
[`../data/tool.json`](../data/tool.json). Claim IDs in backticks resolve in
[`../data/claims.json`](../data/claims.json), as on
[`mechanism.md`](mechanism.md). `[OBS …]` marks a fact taken from the
preserved observations under
[`../receipts/observations-v0.6.0/`](../receipts/observations-v0.6.0/) that
no claim carries. Those observations are not run receipts, and no run of this
subject has a receipt.

## The artifact and how it was checked

The study does not build Swath from source. The capsule recipe,
[`../build/Dockerfile`](../build/Dockerfile), fetches upstream's published
`swath_linux_amd64.tar.gz` from the v0.6.0 GitHub release, requires its
SHA-256 to be
`6d824dc1a9d590191d50138a5f1b0accc90fca0311a70a4410dc3a68b30649f1` (the digest
upstream's `SHA256SUMS` lists for it) before unpacking anything, and installs
the archive's `swath` binary as `/opt/swath/swath`, a statically linked Go
executable [OBS build/observation.md]; the subject's working directory is
`/opt/swath`. The toolbox stage that does this is `swath_install` in
[`../../../benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile);
[`../build/image.json`](../build/image.json) records the artifact, the
executable and the two digests the harness recomputes.

Upstream signs and attests its releases. On 2026-12-16 the downloaded archive
and its `SHA256SUMS` were checked by hand, in the order upstream's
`RELEASING.md` gives: `sha256sum --check` of the archive against `SHA256SUMS`;
`cosign verify-blob` (cosign v3.1.4) of both files against their Sigstore
bundles, with the certificate identity set to upstream's release workflow at
`refs/tags/v0.6.0` and the GitHub Actions issuer; and `gh attestation verify`
of both against `varveio/swath`, whose SLSA build provenance names source
commit `4428c7c` at that tag. All five exited 0. The commands, tool versions
and the release's own `SHA256SUMS` are in
[`../receipts/observations-v0.6.0/build/`](../receipts/observations-v0.6.0/build/observation.md).
That check was made once, outside the build: the Docker build verifies the
archive digest and nothing else, so the signature and provenance checks bind
the digest, and the build refuses an archive with any other digest.

Built locally with `--target`, the stage's `/opt/swath/swath --version` prints
`swath 0.6.0 (4428c7ce12e173acc46a7c6965e776a58f4f7c70)` and the binary hashes
`8a12ba085743a8acd300f405e3e5e769d741183e1ee1a6ecef3da3880f8c7cbe`, the
archive's own binary [OBS build/version.txt, build/observation.md]. Its
`swath list --help` is kept as
[`build/list-help.txt`](../receipts/observations-v0.6.0/build/list-help.txt); the
flag defaults it states agree with the ones read from source (claim
`help-text-is-release-artifact`).

## The three modes

Every mode is the same `swath list` engine writing to a different sink; every
writing run passes its rows through one ordering stage (claim
`all-outputs-through-order-stage`). [`../adapter/command.py`](../adapter/command.py)
compiles each request into one argv:

```text
/opt/swath/swath list s3://BUCKET[/PREFIX] <output>
  --s3-region REGION [--anonymous] --workers N [--endpoint-url URL]
  --report <sink>/swath-report.json --no-progress --color never
```

| Mode | `<output>` | Product | How the worker publishes it |
| --- | --- | --- | --- |
| `list-tsv` | `--format tsv -o -` | TSV on stdout, header line first | fd 1 lands in `<sink>/listing.tsv`, gzipped on upload |
| `list-tsv-zst` | `-o <sink>/listing.tsv.zst` | the same TSV, compressed by Swath into one file it names | uploaded as written |
| `list-dataset` | `-o <sink>/listing` | a sorted Parquet dataset directory (product `parquet-sorted`) | the directory, as a dataset |

The file name selects the form: `.tsv.zst` is one Zstandard-compressed TSV
file, and a name with no data extension is a dataset directory (claim
`stdout-format-auto`). `list-tsv` is the default mode in
[`../../../benchmark/plans/tools.yaml`](../../../benchmark/plans/tools.yaml).
Each row carries the nine-column `swath/s3-objects/v1` schema, of which the
study's contract takes key, size, ETag, modification time and storage class
(claim `s3-columns`).

The rest of the argv:

- **`--workers N`** is the one exposed knob, the plan's `concurrency`. The
  capsule declares it as a ceiling of 64, Swath's own default (claim
  `workers-default-64`), not as an achieved width: with the default limiter on,
  each HTTP attempt waits for a permit from an adaptive limit that starts at `--workers`, never
  exceeds it and falls only on throttle answers (claims
  `limiter-bounds-attempts`, `limiter-cuts-only-on-throttle`). What a run
  achieved is in its report's `diagnostics`, not in its configuration.
- **`--anonymous`** is sent when the request is unsigned. A signed request
  drops it and leaves credentials to the AWS SDK chain (claim
  `credentials-sdk-chain`); no run has exercised the signed path.
- **`--s3-region`** is the signing region. Swath does not discover a
  bucket's region; an answer naming another region fails the run (claim
  `no-region-discovery`).
- **`--endpoint-url`** is set for a replay server or emulator; a custom
  endpoint turns on path-style addressing (claim `endpoint-and-path-style`).
- **`--report`** is requested in every mode, at the sink root and outside the
  dataset directory. The run-report file name `swath-report.json` is
  registered with the worker, which keeps the file with the attempt's
  evidence whether or not the product is retained.
- **`--no-progress --color never`** keep stderr free of progress redraws and
  colour codes.

Nothing else is set. Three defaults are computed from the machine at run
time, so a result must be read against the allocation it ran on: the reorder
budget `--sort-buffer` (claim `sort-buffer-default`), the encoder count
`--encoders`, and the spill cap `--spill-budget` (claim `spill-cap-default`);
the report's `invocation` and `diagnostics` record what each resolved to.
The others keep their fixed defaults: Parquet parts of 64 MiB, also
cut after 30 s (claim `part-defaults`), a 30 s request timeout, a 10-minute stall timeout
that exits 75 (claim `stall-watchdog`), no `--max-duration`, no request rate
cap, the adaptive limit on, and key-range listing except on Cloudflare R2
(claim `tree-mode-selection`). A plan that sets any of these is tuning, and is
disclosed wherever its result appears.

Not offered as modes: JSONL, which writes a key that is not valid UTF-8 with
replacement characters (claim `jsonl-invalid-utf8-lossy`); the terminal
table; `--all-versions`; filters; `--seed-from`; bucket output; `swath du`;
and `swath resume`.

## Functional environment: `TMPDIR` on the sink

The capsule's `build_env` sets `TMPDIR` to the sink directory in every mode.
Swath spills rows the reorder budget cannot hold: a dataset under its own
`.swath/` directory, a text file in a hidden scratch directory beside it, and
stdout text under `$TMPDIR` (claim `spill-locations`). Setting `TMPDIR` puts
the stdout mode's spill on the same filesystem as the other two, the one the
harness provisions for output. Left at the container's `/tmp`, the spill would
land on the container's root filesystem instead; that this is the overlay on
a Batch VM is inferred from the drivers, which mount no tmpfs there, and was
not checked on one. Were it a tmpfs, Swath would only warn, and spilled rows
would occupy memory outside the process whose peak RSS Swath reports (claim
`report-peak-rss`).

Two consequences follow. The default spill cap follows the sink filesystem's
free space (claim `spill-cap-default`), so the size of the sink disk is an
input to a run. And a killed text run leaves its scratch directory, with any
spill in it, in the sink (claim `killed-text-run-leaves-scratch`), where the
worker publishes it with the rest of the attempt. `TMPDIR` is a disclosed part
of the invocation, recorded with the argv, not a tuning knob.

## What the normaliser accepts and refuses

[`../adapter/normalize.py`](../adapter/normalize.py) turns each product into
the five-field contract.

**Text** (`list-tsv` from stdin or a file, `list-tsv-zst` from the file Swath
wrote). Columns are located by name from the header line. A field that is
`\N` is null, and no storage class is invented for a null. Swath's escapes
`\\`, `\t`, `\n`, `\r` and lowercase `\xHH` are undone to the bytes they stand
for (claim `tsv-escaping-lossless`). Times lose their six-digit fraction by
truncation, since the contract has no sub-second field (claim
`mtime-microseconds-truncated`).
Keys are full bucket keys, so the prefix argument is not used. It refuses:
a header missing a contract column or carrying a versions column; an escape
Swath does not write; a row whose field count differs from the header's; a
blank line inside the stream; a malformed time; a `.zst` input that is not a
Zstandard frame; and a key that unescapes to TAB, LF or CR, which the
contract cannot carry. A 0-byte stream or a header-only TSV is an empty
listing.

**Dataset** (`list-dataset`). It reads `manifest.json` and only the parts the
manifest names, each checked for path safety, size and SHA-256 before it is
read and for row count against its Parquet footer. It refuses: a missing
manifest (a run that died before committing, claim `manifest-is-commit`); a
`CURRENT` pointer, `manifests/` or `patches/` (a refreshed dataset); an
`error.json`; any format, schema, extension version or refresh lineage other
than a fresh SeekParquet draft-1 `swath/s3-objects/v1` listing; coverage not
recorded as complete with `end_of_scope`, or with unreadable entries, filters
or exclusions; and a sliced part.

**The run-report cross-check.** Exit 0 does not mean a complete listing: a
stdout reader that closes early also exits 0, with the report saying
`stopped` and `downstream_closed` (claim `stdout-close-exit-0`), and rows
already written to stdout carry nothing that marks them incomplete (claim
`stdout-partial-on-failure`). So the worker's row count (`count_rows`)
requires `swath-report.json` to record outcome `written` (text) or
`committed` (dataset), class `ok`, `complete`, `end_of_scope`, the mode's own
text format and compression, and an output counter equal to the rows the
worker counted: `output.text.rows` for text, `output.rows_committed` (with no
retained rows and no replaced dataset) for a dataset. Any disagreement, or a
missing report, leaves the attempt with no row count and the refusal recorded.
The counter is compared only after the outcome check because
`output.text.rows` counts rows handed to the writer, not rows delivered
(claim `text-rows-counts-buffered`).

What the cross-check is not: `complete` and `end_of_scope` are Swath's own
account. For the range engine `complete` is true on every run that returns
without an error, so it records that no stop occurred, not that an
independent check found every key (claim `coverage-complete-is-not-a-check`).
The cross-check lets the study refuse a run Swath itself reports as stopped,
filtered, resumed or miscounted; it does not establish that an accepted
listing is complete.

**Known gap.** The verifier's path normalizes the product it is handed. For
`list-dataset` that includes the report beside the dataset directory, so the
same check runs there. For the two text modes it does not: the verifier sees
the TSV alone, and a text product would normalize whether or not its report
said the listing completed. A text attempt's completeness check therefore
lives in the worker's row count for that attempt, not in the verifier's
normalization.

## The local observation

One observation ran every mode end to end through this capsule and the
harness's own loader, compiler and counters, against the binary installed by
the toolbox stage. It is preserved under
[`../receipts/observations-v0.6.0/adapter-modes/`](../receipts/observations-v0.6.0/adapter-modes/observation.md)
with its scripts, the native products, the run reports and a summary of
argv, environment, exit codes and file hashes.

Setup: LocalStack 4.8.1, pinned by digest, S3 service only, on the same
4-vCPU host; one bucket of 318 objects (300 plain keys and eighteen others:
spaces, multi-byte UTF-8, `//`, a leading `/`, a trailing-slash marker,
backslashes, a 0x01 and a 0x7f byte, GLACIER and STANDARD_IA objects, a
multipart ETag); unsigned requests; `--workers 64`; `TMPDIR=/sink` on an ext4
sink; no container memory limit.

What it shows, for that bucket and that endpoint:

- Each mode exited 0, its report said `written` or `committed`, complete and
  `end_of_scope`, the normaliser produced 318 rows equal to the populated key
  list in order, and the worker's `count_rows` returned 318 with the report
  check passing. The three normalized streams are byte-identical. Agreement
  across modes is not a completeness check: all three read one engine.
- A `list-tsv` run piped into a reader that exited without reading exited 0;
  its report said `stopped`, `complete: false`, `downstream_closed`, with
  `output.text.rows` 318 and `bytes` 0 (claims `stdout-close-exit-0`,
  `text-rows-counts-buffered`). The cross-check refuses that report.
- The resolved reorder budget was 519,870,464 bytes, 1/16 of the host's
  physical memory (claim `sort-buffer-default`); the spill cap was bound by
  half the free disk with a 1 GiB reserve (claim `spill-cap-default`); the
  stdout spill directory was `/sink/swath-<attempt>/spill` (claim
  `spill-locations`). Nothing spilled, and no scratch directory remained in
  any sink afterwards [OBS adapter-modes/observation.md].
- The dataset directory held, beside `manifest.json` and its one part, a
  `run.json` byte-identical to the `--report` file, a `cuts.txt`, and Swath's
  `.swath/` workspace with `journal`, `lock` and `progress.json` (claim
  `s3-dataset-journaled`) [OBS adapter-modes/list-dataset/native/]. The
  worker publishes these with the dataset; the normaliser reads none of them.

What it does not show:

- A key that is not valid UTF-8, or one over 1,024 bytes. LocalStack stored
  the probe `probe-%FF-key` as `probe-�-key`, valid UTF-8, and refused a
  1,100-byte key, so neither the TSV `\xHH` escape of an invalid byte nor the
  Parquet mode's failure on a long key (claim `parquet-key-cap-1024`) was
  observed.
- Any memory limit: none was set, so the cgroup branch of the budget rule
  was not exercised.
- The signed path, throttling, a spill, the stall watchdog, a timeout, a
  signal, a resume, or real S3 behaviour. LocalStack's times are whole
  seconds and it reports checksum columns AWS may not.
- Any timing or memory figure. The summary records container wall-clock times;
  they are facts of one emulator run, not results.

## Not run

No attempt of this subject has run through the replay instrument, on GCP
Batch, against AWS S3, or at any scale beyond 318 objects, and no verifier
verdict exists for it. `tool.json` records smoke as not run, verification as
not attempted and benchmark eligibility as undecided. Request counts per key,
end-check cost, peak memory, throughput, connection sharing and behaviour on
a store that does not list in byte order are recorded as `unverified` (claims
`request-count-unmeasured`, `end-check-requests-unmeasured`,
`peak-memory-unmeasured`, `throughput-unmeasured`,
`http2-connection-sharing-unmeasured`, `non-byte-order-store-silent-miss`).

## Open harness interaction: timeouts and the graceful stop

The worker ends a timed-out attempt by sending SIGTERM to the subject's
process group, waiting `--term-grace` (5 s by default) and then sending
SIGKILL; the attempt's exit is recorded as 124 (the worker's
[`measure.py`](../../../benchmark/src/benchmark/measure.py)). Swath answers the first SIGTERM with a
graceful stop and forces an exit only 15 s later, with a further 5 s backstop
(claim `signal-handling`), and writes its report at the end of that stop but
not when it is killed with SIGKILL (claim `report-written-on-failure`). The
5 s grace is shorter than that stop, so a timed-out attempt can be killed
before its report exists; its row count is then refused for want of a report,
a dataset can be left with parts and no manifest (claim `manifest-is-commit`),
and a text run's scratch stays in the sink. This is inferred from the two
sources and has not been observed. Outside the timeout path, a Swath that
stops on a signal re-raises it on itself (claim `signal-exit-by-death`), so
the worker records a death by signal rather than exit 130 or 143.

A related bound: a request that keeps failing transiently is asked again for
as long as the run lives (claim `requeue-forever`), and the stall watchdog
stops it only after 10 minutes with no progress anywhere (claim
`stall-watchdog`). A harness timeout shorter than that, or a run in which
other ranges keep progressing, ends such an attempt by timeout rather than by
Swath's own failure.

## Reproduce

Build the stage and ask the binary who it is:

```sh
docker build --target swath_install -f benchmark/build/Dockerfile \
  -t s3study-swath-v0.6.0-install:local .
docker run --rm --user 10001:10001 s3study-swath-v0.6.0-install:local \
  /opt/swath/swath --version
```

Check the adapters against their contracts and against the observed products:

```sh
uv run pytest -q benchmark/tests/test_command_adapters.py benchmark/tests/test_adapters.py -k swath
uv run s3-listing-study validate-capsule --tool swath
```

Re-run the observation with the two scripts kept beside it, `populate.py` and
`observe.py`, as its
[`observation.md`](../receipts/observations-v0.6.0/adapter-modes/observation.md)
records them, against an S3-compatible endpoint of your own; the command that
started the LocalStack container was not recorded.
