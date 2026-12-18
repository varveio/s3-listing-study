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
no claim carries. Those observations are not run receipts, and no groundwork
run of this subject has a receipt. The five live-S3 runs of the live scale
stage, release rows on the [tool page](../README.md#in-the-current-release),
have their receipts in
[`../../../receipts/swath-live-scale-20261218/`](../../../receipts/swath-live-scale-20261218/RECORD.md).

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
[`build/list-help.txt`](../receipts/observations-v0.6.0/build/list-help.txt);
whether every flag default it states matches the source is recorded as an
open question (claim `help-text-is-release-artifact`).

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

The file name selects the form: a name ending `.tsv` or `.jsonl`, optionally
followed by `.gz` or `.zst`, is one text file compressed as named, and other
names are validated as dataset directories or refused (claim
`stdout-format-auto`); the adapter writes `listing.tsv.zst` and `listing`. `list-tsv` is the default mode in
[`../../../benchmark/plans/tools.yaml`](../../../benchmark/plans/tools.yaml).
Each row carries the nine-column `swath/s3-objects/v1` schema, of which the
study's contract takes key, size, ETag, modification time and storage class
(claim `s3-columns`).

The rest of the argv:

- **`--workers N`** is the one exposed knob, the plan's `concurrency`. The
  capsule declares it as a ceiling of 64, Swath's own default (claim
  `workers-default-64`), not as an achieved width: with the default adaptive
  limiter, each application attempt of the listing client first takes a permit
  under a limit that never exceeds `--workers`, and only a classified throttle
  answer can lower that limit (claims `limiter-bounds-attempts`,
  `limiter-cuts-only-on-throttle`). What a run
  achieved is in its report's `diagnostics`, not in its configuration. The
  live scale stage's plans set it to 2,048, which is tuning, disclosed with
  those rows on the [tool page](../README.md#in-the-current-release).
- **`--anonymous`** is sent when the request is unsigned; a signed request
  omits it. No run has exercised the signed path.
- **`--s3-region`** is the signing region. A non-transient S3 error that
  carries the bucket's region (read from `X-Amz-Bucket-Region` on an HTTP 301,
  `AuthorizationHeaderMalformed` or `PermanentRedirect` answer) and matches no
  earlier code rule is classified `region_redirect` and mapped to an invalid
  request rather than retried, so the plan's region has to be the bucket's
  [SRC internal/source/s3/client/client.go:486-499; internal/source/s3/client/classify.go:17-31; internal/source/objhttp/listing.go:27-28 @ 4428c7c].
- **`--endpoint-url`** is set for a replay server or emulator; a custom
  endpoint turns on path-style addressing unless a path-style flag was given
  (claim `endpoint-and-path-style`).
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
The others keep their fixed defaults, as the released binary's help states
them: a 64 MiB target Parquet part size, a part with rows also closed after
30 s, a 30 s per-request timeout [OBS build/list-help.txt]; a 10-minute stall
timeout, whose stop maps to exit 75 when no higher-precedence error applies
(claim `stall-watchdog`); no `--max-duration`, no request rate cap, the
adaptive limit on, and key-range listing unless the store resolves to
Cloudflare R2 (claim `tree-mode-selection`). A plan that sets any of these is tuning, and is
disclosed wherever its result appears.

Not offered as modes: JSONL, which writes a key that is not valid UTF-8 with
replacement characters [SRC internal/textout/sink.go:250-253 @ 4428c7c]; the terminal
table; `--all-versions`; filters; `--seed-from`; bucket output; `swath du`;
and `swath resume`.

## Functional environment: `TMPDIR` on the sink

The capsule's `build_env` sets `TMPDIR` to the sink directory in every mode.
Every writing run goes through the ordering stage, which can spill buffered
rows (claim `all-outputs-through-order-stage`): a dataset under its output's
`.swath/spill` directory, a text file in a hidden scratch directory beside it,
and stdout text in a scratch directory under `os.TempDir()`, which is `$TMPDIR`
on Unix (claim `spill-locations`). Setting `TMPDIR` puts any stdout spill on
the same filesystem as the other two, the one the harness provisions for
output. Left at the container's `/tmp`, it would land on the container's root
filesystem instead; that this is the overlay on a Batch VM is inferred from
the drivers, which mount no tmpfs there, and was not checked on one. On tmpfs
or ramfs, and when the run has a warning sink, Swath warns at the first
successful spill of rows that they are held in memory outside the peak RSS
(claim `spill-locations`).

Two consequences follow. Unless `--spill-budget` is set, and when free space
can be measured at the start, the spill cap follows the spill filesystem's
free space (claim `spill-cap-default`), so the size of the sink disk is an
input to a run. And upstream's comment on the text scratch directory says a
killed attempt leaves it, with any spill in it, for the user to delete
[SRC internal/inventory/inventory.go:1400-1408 @ 4428c7c]; here that is the
sink. The sink is
the attempt's `native/` tree, which the worker uploads whole only when the
attempt retains its products; by default it uploads just the run report from
it, so the scratch, like a dataset's sidecars, is evidence only on a
product-retaining attempt (the worker's `upload` in
[`measure.py`](../../../benchmark/src/benchmark/measure.py)). `TMPDIR` is a
disclosed part of the invocation, not a tuning knob, but `result.json`
records only the argv, not the environment the capsule compiles; the
capsule's `build_env` is where it is stated, and the local observations
record it separately in their summaries.

## What the normaliser accepts and refuses

[`../adapter/normalize.py`](../adapter/normalize.py) turns each product into
the five-field contract. For the two text modes, the worker's row count
(`count_rows`) and the verifier's normalization run one pipeline: every row is
decoded and validated as a contract record in both, so a text product one
refuses the other refuses, with the one exception stated under **Known gap**.
For a dataset the worker's count decodes no rows: it checks the manifest and
the run report, then counts the parts the manifest names from their Parquet
metadata (the end of **Dataset** below says which checks it makes). Row-level
validation of a dataset is the verifier's alone, so a dataset the count
accepts can still be refused by `normalize`.

**Its boundary.** The normaliser accepts a product when every row is
representable as a contract row and the product passes every check it can
make: its own format, the requested prefix, and Swath's report for the attempt
where that report is beside it. It refuses the inconsistencies those checks
detect, and it also refuses some products Swath writes legitimately, such as a
key holding a TAB, which the contract cannot carry. It does not establish
that a listing is complete, it cannot tell apart products whose recorded facts
coincide (see the cross-check below), and it is no defence against a product
crafted to be consistent; its checks bind a product to Swath's own account of
the run, not to an independent observation of the bucket.

Two rules concern how it is invoked. The harness calls it as
`normalize.py MODE PREFIX` followed by options, with the prefix always
present; whatever follows the mode is taken as the prefix literally, so a
prefix spelled like one of its options (`--input`, `--config=x/`, `-h`) is
still a prefix. And DuckDB interprets the paths it is given (glob syntax
selects other files; a `column=value` directory adds or overrides a column),
so a part is never read from the dataset's own path. The verifier copies each
part into a private temporary directory while it is hashed, and reads its
footer and rows from that copy, under a fixed plain name, with Hive
partitioning, name unions and file-name columns turned off. The worker's count
hashes nothing: it reads only each part's Parquet metadata, through a symlink
with a fixed name in such a directory. Either directory is made under the
calling process's temporary directory (Python's `tempfile.gettempdir()`, which
reads that process's `TMPDIR` first; the `TMPDIR` the capsule sets is Swath's
alone, not the worker's or the verifier's), whatever its spelling (spaces, `=`
and Unicode are read literally), when it is an existing directory the process
can write and search, its path does not start with `~`, holds none of
`*?[]{}\` and is valid UTF-8 (DuckDB binds the path as text). Otherwise `/tmp`
is used, then `/var/tmp`, under the same conditions, and with none of the three
the product is refused. A dataset with no parts stages nothing.

**Text** (`list-tsv` from stdin or a file, `list-tsv-zst` from the file Swath
wrote). Columns are located by name from the header line. A field that is
`\N` is null, and no storage class is invented for a null. Swath's escapes
`\\`, `\t`, `\n`, `\r` and lowercase `\xHH` are undone to the bytes they stand
for (claim `tsv-escaping-lossless`). Times lose their six-digit fraction by
truncation, since the contract has no sub-second field (claim
`mtime-microseconds-truncated`); the validated text's own date and clock are
kept, four-digit year included, and a dataset's times are rendered the same
way. Calendars are checked by proleptic Gregorian arithmetic rather than
Python's `datetime`, whose years start at 1: Swath converts a LastModified
with an offset to UTC and can write year 0000, and every instant from
0000-01-01 to 9999-12-31 UTC, the span contract v2's four-digit year can
represent, is accepted. The binary also writes `-0001` and `10000` when an
offset carries an instant past either end; those products are refused by the
verifier in every mode, and by the worker's count in the two text modes; the
worker's count of a dataset reads no rows, so it accepts one with its row
count (the early-times observation keeps both kinds). Keys are full bucket keys. It refuses: a
header missing a contract column or carrying a versions column; an escape
Swath does not write, in any field of the row, projected or not; a null key; a
row whose field count differs from the header's; a blank line inside the
stream; a last record with no terminating LF (a product cut short); a time that
is not a valid UTC instant with exactly six fraction digits; a size, ETag or
storage class that is not ASCII; a key over 1,024 bytes, outside the requested
prefix, or not strictly after the previous key (the adapter's own
requirement: the schema declares the key unique, claim `s3-columns`, and
Swath's order checks cover particular paths, claim
`order-and-prefix-violations-fatal`); a key that unescapes to
TAB, LF or CR, which the contract cannot carry; and, for `.zst`, an input that
is not Zstandard, a frame that declares no content checksum, fails it, or ends
before its end. Any number of frames, with or without a declared content
size, is read. A 0-byte stream or a header-only TSV is an empty listing.

**Dataset** (`list-dataset`). The worker reads the sink's declared `listing`
directory and the verifier the directory it is handed; neither guesses. It
reads `manifest.json` and only the parts the manifest names, in manifest
order. It refuses: a missing manifest (a run that died before committing,
claim `manifest-is-commit`); a `CURRENT` pointer, `manifests/` or `patches/` (a
refreshed dataset); an `error.json`; a manifest with members outside
SeekParquet's defined sets (top level, `key`, each part), or that is not
exactly format 0 draft revision 1 as integers, with the key declaration
`{"column": "key", "unique": true}` and schema `swath/s3-objects/v1`; a Swath
extension whose typed members have the wrong types (exactly these: `source`,
`scope`, `coverage`, `collected` and `written_by` as objects; coverage's
`complete`, `unread_recorded` and `unread_truncated` as booleans, `stop_reason`
as a string, `unreadable` and `vanished_dirs` as counts, `exclusions`,
`filters`, `unread` and `own_output_exclusions` as lists; `written_by`'s
`tool`, `version` and `revision` as strings; `committed_object_bytes` as a
count; `published_at` as a string. Beyond these types, `source.container`,
`source.uri` and `scope.prefix` are checked as the scope rule below says, and
`published_at` and coverage's `listing_started_at` and `listing_finished_at`
as valid instants), whose version is not the
integer 1, that was not written by Swath 0.6.0, carries refresh lineage, or
collected optional columns; a scope other than the requested prefix, or one
that contradicts the recorded source address; coverage not complete with
`end_of_scope` and the integer 0 unreadable, or with filters or exclusions;
listing and publication times that are not valid instants inside the
reporting attempt; a part not named `data/part-NNNNN.parquet` densely from
`00000` (the fresh writer's names), without canonical key bounds, or not starting after the
previous part ends; a part file whose size or SHA-256 disagrees with the
manifest, whose footer lacks the five SeekParquet stamps with their canonical
values, whose top-level schema lacks a registered column of the registered
type (the key physically required) or has another column of the same name
under case folding, or whose footer row count disagrees; and any row whose key
is null, over 1,024 bytes, outside the prefix, out of ascending order or
outside its part's bounds. Unknown columns are otherwise ignored, as the
format allows. The rules are upstream's `docs/format/manifest.md`,
`docs/format/schemas.md`, `docs/format/swath-metadata.md`, `docs/dataset.md`
and `reader/schema.go` at the tag, cited in the normaliser. The rows' sizes
must also sum to the manifest's committed object bytes. The worker's count
makes the manifest, scope and coverage checks above, the checks on part names,
bounds as the manifest records them, and sizes on disk, and the run-report and
`run.json` checks below; then, from each part's Parquet metadata, it requires
every column chunk's value count to equal its row group's row count, the row
groups to sum to the footer's row count and to the manifest's entry, and a
`count(*)` over the parts the manifest names to equal the manifest's total. A
part whose Parquet metadata DuckDB cannot read is refused; the count does not
establish that a part's data pages are readable. The SHA-256, the footer stamps, the
schema, the row checks (null, length, prefix, order and part bounds) and the
object-size sum are the verifier's alone.

**The run-report cross-check.** Exit 0 does not mean a complete listing:
when a stdout run's error is detected as a broken pipe, Swath reports
`stopped` and `downstream_closed` and exits 0 if the later report write also
succeeds (claim `stdout-close-exit-0`), and rows a failed or stopped run has
already delivered to stdout carry nothing that marks them incomplete (claim
`stdout-partial-on-failure`). So `swath-report.json` must be report version 1
(an integer) from Swath 0.6.0, with well-formed attempt and run ids, and record
outcome `written` (text) or `committed` (dataset), class `ok`, `complete`,
`end_of_scope`, integer 0 unreadable, integer exit code 0 and not resumable; an
invocation of schema `swath/s3-objects/v1`, not resumed, narrowed or seeded,
with no filter or version option in its argv, `swath-report.json` as its
report, and one positional address equal to `invocation.source`, whose prefix
is the one the harness asked for; and the fresh-run accounting the report
documents: exact counts, nothing filtered or retained, no replaced dataset,
`rows_fetched - rows_filtered = rows_emitted`, and `output.object_bytes`
equal, for text, to the sum of the object sizes decoded from the product (it
is absent only when a size is unknown), and for a dataset to the manifest's
`committed_object_bytes`, which only the verifier checks against the decoded
rows' sizes. For text, `rows_emitted` and
`output.text.rows` (data rows, header excluded) equal the rows read,
`output.text.bytes` (bytes delivered, after compression) equals the product's
length, nothing was committed and no part written, with the mode's own
format, compression and destination. For a dataset, `rows_emitted`,
`rows_committed` and `rows_durable` equal the manifest's rows, `parts_written`
its part count, `output_bytes` its part bytes and `committed_object_bytes`
its object bytes; the invocation's source is the manifest's; and the
dataset's own `run.json`, which is the same report written after the commit,
must match it in its stable sections (version, build, attempt, run, arguments
hash, invocation, outcome, output), compared as JSON so a `false` never equals
a `0`, which binds the report to the attempt that committed those parts. The rows counter is compared only after the outcome
check because `output.text.rows` is credited by writes into the text writer's
buffer, before the flush, and can differ from rows delivered (claim
`text-rows-counts-buffered`). The worker always has the sink
and requires the report in every mode; any disagreement, or a missing report,
leaves the attempt with no row count and the refusal recorded. The bucket name
itself is not checked: neither entry point is told it. What remains: a text
product from another attempt of the same prefix whose rows, delivered length
and object-size total all coincide with this report's cannot be told apart
from the product alone; a dataset is further bound by its `run.json`.

What the cross-check is not: `complete` and `end_of_scope` are Swath's own
account. The range engine sets `complete` from the absence of a `--max-keys`
truncation, an option `swath list` does not offer, so on the success outcomes
the cross-check accepts it records that no cap stopped the listing, not that an
independent check found every key (claim `coverage-complete-is-not-a-check`).
The cross-check lets the study refuse a run Swath itself reports as stopped,
filtered, resumed, miscounted or scoped to another prefix; it does not
establish that an accepted listing is complete.

**What the agreement tests cover.** `benchmark/tests/test_adapters.py` runs
each payload below through both `count_rows` (handed the sink, as the worker
does) and `normalize.py` (handed the product as the verifier stages it) and
requires the same accept or refuse, with the same row count on accept, except
for the dataset defects only the verifier checks for, where the count
accepts with its stated row count and `normalize` refuses: a part whose
SHA-256 disagrees with the manifest, a DuckDB-written part without the footer
stamps, one with the stamps and an optional key, a manifest maximum key that
is not the part's last key, and a second part whose manifest bounds come after
the first's but whose rows do not (the `SWATH_VERIFIER_ONLY` set), and the
real datasets holding a TAB key or years -0001 and 10000. A part whose row
group and manifest entry say 319 rows while its file footer and column chunks
say 318 is refused by both. Separate tests of the count alone cover column
chunks that disagree with their row group: in a three-group part where the
footer, the groups' sum and the key column's sum all agree, and in a part where
only the eight non-key columns keep the old count; the count refuses both, and
normalization does not compare column chunks with their row groups. From
the committed observations: the three modes' 318-row products, valid; the
empty and 30-key prefix products, each valid for its own prefix and refused
for another; products listed under `-a/`, `--input`, `--dataset`, `--config`,
`--help`, `-h` and `--config=x/`, through the harness's own normalizer argv and
refused for each other's prefix; a whole-bucket product refused for an
option-shaped prefix; datasets placed under `size=42`, `storage_class=GLACIER`,
`etag=xyz` and `key=cde` directories, and under `evidence[1]` beside a
different `evidence1`, each read as its own bytes; a real multi-part dataset;
and a real product holding a TAB key, refused by both in the text modes and
by the verifier for a dataset. Derived from those products: each text content defect (escapes, null
key, timestamps, field counts, blank lines, ASCII, key length, truncation,
missing LF, header, an object size changed at the same length) and a valid
year-0001 variant, the release binary's own products for years 0000, 0001 and
0987 in all three modes and its refused products for -0001 and 10000, datasets read under `TMPDIR`s holding a space,
Unicode, `=` or glob syntax, each Zstandard defect (truncation, missing or wrong
checksum, a cut second frame) and two valid variants (two frames, with and
without declared content sizes); each report mutation (completeness, exit
code, resumption, filters, schema, source, positional address, release,
version, counters and their types, accounting, format, the closed-reader
report); and each dataset defect in the list above, including a glob-shaped
part path, a stopped `run.json`, malformed ids and metadata types. Fixtures
aimed at a later check keep both reports and the upstream counters consistent,
and each case must be refused for its own stated reason, not merely refused.
Three schema shapes (a case-colliding column, a registered column nested in a
group, an optional key) are also checked against a stand-in for the footer
query, which isolates the schema walk from the stamps and the rows; a
DuckDB-written part with an optional key is refused in the table too, by the
verifier. Not covered: products a real binary
cannot produce here, such as a key that is not UTF-8 or longer than 1,024
bytes (the emulator would not store one).

**Known gap, and the verifier's worker-record check.** `normalize` requires the report
beside a dataset and beside a `list-tsv-zst` file, both of which the verifier
stages in the sink. It hands `list-tsv` a decompressed copy outside the
attempt's tree, where no report can be found; for that one path normalization
applies the content checks alone, and a `list-tsv` product with no report
beside it is, in the two text modes, the one case where counting refuses and
normalizing accepts (pinned by a test). For a dataset, counting also refuses
a column chunk whose value count differs from its row group's row count;
normalization makes no such comparison, and the count-only tests do not
establish whether normalization accepts those datasets. Run on its own, `normalize.py` checks a report beside a
plain TSV when one is present and applies the content checks alone when none
is. The verifier does not rely on it:
`verify.prepare_subject` reads the worker's record before staging or
normalizing a product, and `check_worker_record` refuses the attempt as a
`failed-worker` gap when `worker_exit_code` is missing or not 0, when
`row_count_error` or `product_error` is set, or, for a subject that exited 0
inside its deadline (other than a preparation), when no accepted row count
was recorded ([`verify.py`](../../../benchmark/src/benchmark/verify.py)). The
worker's report check is recorded as `row_count_error`, so a `list-tsv`
product whose report check failed is not compared. A Docker session closed
with `local-close --settle-complete` settles an interrupted attempt with
complete evidence `SUCCEEDED` only when the same check passes on its
`result.json`, and `FAILED` otherwise
([`docker_executor.py`](../../../benchmark/src/benchmark/docker_executor.py)).

## The local observation

One observation ran every mode end to end through this capsule and the
harness's own loader, compiler and counters, against the binary installed by
the toolbox stage. It is preserved under
[`../receipts/observations-v0.6.0/adapter-modes/`](../receipts/observations-v0.6.0/adapter-modes/observation.md)
with its scripts, the native products, the run reports and a summary of
argv, environment, exit codes and file hashes. Four later observations keep
real products the normaliser's tests use: every mode over an empty and a
30-key prefix
([`prefix-scopes-2026-12-16`](../receipts/observations-v0.6.0/prefix-scopes-2026-12-16/observation.md));
a `-a/` prefix, a key holding a TAB byte and a three-part dataset
([`edge-products-2026-12-16`](../receipts/observations-v0.6.0/edge-products-2026-12-16/observation.md));
prefixes spelled like the normaliser's options
([`option-prefixes-2026-12-16`](../receipts/observations-v0.6.0/option-prefixes-2026-12-16/observation.md));
and objects in years 0000, 0001 and 0987 and outside 0000–9999, served by a
loopback endpoint that chooses their LastModified values
([`early-times-2026-12-16`](../receipts/observations-v0.6.0/early-times-2026-12-16/observation.md)).
The adapter-modes and prefix-scopes observations were re-run once from the
repository root with their stated commands, with the same outcomes
([`reproduced-2026-12-16.json`](../receipts/observations-v0.6.0/reproduced-2026-12-16.json)).

Setup: LocalStack started from the tag `localstack/localstack:4.8.1` (image ID
recorded on the observation page), S3 service only, on the same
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
  half the free disk with a 1 GiB reserve (claim `spill-cap-default`); each
  report recorded the spill directory its mode selected, the stdout one being
  `/sink/swath-<attempt>/spill` (claim `spill-locations`). Each recorded zero
  spilled rows, and no scratch directory remained in any sink afterwards
  [OBS adapter-modes/observation.md].
- The dataset directory held, beside `manifest.json` and its one part, a
  `run.json` byte-identical to the `--report` file, a `cuts.txt`, and Swath's
  `.swath/` workspace with `journal`, `lock` and `progress.json` (claim
  `s3-dataset-journaled`) [OBS adapter-modes/list-dataset/native/]. They
  travel with the dataset when an attempt retains its products, and not
  otherwise; the normaliser reads `run.json` only to bind the run report to
  the attempt that committed the dataset, and none of the others. The
  report's `output.output_bytes` counts the parts alone, while the harness's
  dataset product size (`product_block` in
  [`measure.py`](../../../benchmark/src/benchmark/measure.py)) sums every
  regular file under the dataset directory, these sidecars included, so the
  two figures differ by the sidecars.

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
- Any timing or memory result. The native reports carry timings and
  `process.peak_rss_bytes`, and the summary records container wall-clock
  times; these observations establish no comparative timing, no
  scale-dependent memory behaviour and no benchmark result.

## Not run

Beyond the release rows on the
[tool page](../README.md#in-the-current-release), which ran on GCP Batch through
the replay instrument and, in five single runs of `list-dataset` at a tuned
`--workers 2048`, unsigned against live S3, no attempt of this subject has run
at any scale beyond 318 objects. None has run signed or against live S3 at the
default width, and no verifier verdict exists for it. `tool.json` records smoke as not run, verification as
not attempted and benchmark eligibility as undecided. The `unverified` claims
cover HTTP attempts per 1,000 keys and end-check costs at default settings,
peak RSS relative to the resolved `--sort-buffer`, throughput at default
settings, and the incidence of pages that hide keys (claims `request-count-unmeasured`,
`end-check-requests-unmeasured`, `peak-memory-unmeasured`,
`throughput-unmeasured`, `non-byte-order-store-silent-miss`).

## Open harness interaction: timeouts and the graceful stop

The worker ends a timed-out attempt by sending SIGTERM to the subject's
process group, waiting `--term-grace` (5 s by default) and then sending
SIGKILL; the attempt's exit is recorded as 124 (the worker's
[`measure.py`](../../../benchmark/src/benchmark/measure.py)). Swath's first
SIGTERM cancels the run gracefully; if the run has not finished 15 s later, a
forced exit begins with a further 5 s backstop, and its outcome and report
are written only on a best-effort basis (claim `signal-handling`); a process
killed with SIGKILL writes nothing. The 5 s grace is shorter than that 15 s
threshold, so a timed-out attempt whose graceful stop takes longer than 5 s
can be killed before its report exists, an interrupted journaled dataset can
be left with parts and no manifest (claim `manifest-is-commit`), and a text
run's scratch can stay in the sink. A
timed-out attempt gets no row count in any case: the worker skips counting
for every timeout, report or not (the timeout branch of `measure.py`). This is inferred from the two
sources and has not been observed. Outside the timeout path, on Unix a run
whose exit code is 130, 143 or 129 re-raises the corresponding signal, with
`os.Exit` after 1 s as a fallback (claim `signal-handling`), so the worker can
record a death by signal rather than the exit code.

A related bound: on the range engine and in tree mode, a list call that
returns an exhausted retryable failure is asked again while its context is
live and the requeue policy applies (claim `requeue-forever`), and with a
positive `--stall-timeout` the watchdog stops a run whose sampled liveness has
stayed unchanged that long (claim `stall-watchdog`). If retryable exhaustion
persists, the call stays live and nothing else ends the run, a harness timeout
shorter than the stall timeout can end the attempt first.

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
records them, against an S3-compatible endpoint of your own; the page also
records the `docker run` command that started its LocalStack container.
