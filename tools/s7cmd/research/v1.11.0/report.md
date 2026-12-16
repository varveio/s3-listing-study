# s7cmd v1.11.0 / s3ls-rs v1.4.3 — re-derivation record

Subject: s7cmd **v1.11.0** (git tag `v1.11.0`, commit
`1cb6a67a8cc1a04221e848c61f5c79006c1d7a2b`, released 2026-12-07), whose `ls` subcommand is the
library crate s3ls-rs **v1.4.3** (git tag `v1.4.3`, commit
`b745ccff06bd66b5562c3cd77cb51a999389baca`, released 2026-12-06). Previous subject: s7cmd v1.5.0
(`d589df7`) with s3ls-rs v1.0.3 (`bf42067`), described by [`../report.md`](../report.md). This
record describes how the capsule was moved to the new subject and what bounds that move.

Source reading establishes mechanisms and risks only. Nothing in this file is an observation of
runtime behaviour except the image facts in [Image identity](#image-identity-observed-directly) and
[The adapter against the real binary](#the-adapter-against-the-real-binary), which say how they were
produced.

## Freezing the subject

Both repositories were cloned and the tags checked out detached on 2026-12-16; both tags were the
latest GitHub releases (`gh release list`) on that day, and neither is marked pre-release.

| Repository | Tag | Commit | Role |
| --- | --- | --- | --- |
| `nidor1998/s7cmd` | `v1.11.0` | `1cb6a67a8cc1a04221e848c61f5c79006c1d7a2b` | CLI, `ls` frontend, exit codes |
| `nidor1998/s3ls-rs` | `v1.4.3` | `b745ccff06bd66b5562c3cd77cb51a999389baca` | listing engine, output formats |
| `nidor1998/s7cmd` | `v1.5.0` | `d589df7ce691edbede05fc9a691ab1787cdb6b9e` | previous subject, kept for the diff |
| `nidor1998/s3ls-rs` | `v1.0.3` | `bf42067537da476b157b5d289a3e72d049b60db2` | previous engine, kept for the diff |

The engine version is pinned exactly by s7cmd: `s3ls-rs = "=1.4.3"`
[SRC Cargo.toml:22 @ 1cb6a67], resolved in the lock file to crates.io `s3ls-rs 1.4.3`
[SRC Cargo.lock:2685-2688 @ 1cb6a67]. The crate published to crates.io was not compared byte for
byte with the `v1.4.3` git tag; the tag's `Cargo.toml` declares `version = "1.4.3"`
[SRC Cargo.toml:3 @ b745ccf].

Release artifact: `s7cmd-1.11.0-linux-glibc2.28-x86_64.tar.gz`, sha256
`52800cd67a511d1b80873b8d736e122c17f6ba40b907875e5d0cf8195a0477e9`. That digest is the one GitHub
records for the release asset, the one in the release's own `.sha256` file, and the one computed
locally over the downloaded bytes. The archive holds a single member, `s7cmd` (29,845,040 bytes),
exactly as the v1.5.0 archive did, so the install recipe needs only a version and digest change.
The binary is a published release asset; no Rust toolchain is involved in this study's build, so
the MSRV moves in the release notes (1.94.1 → 1.99.0 → 1.100.0) do not touch the capsule.

## Bounded delta or full re-derivation

The brief was a full re-derivation, and the listing path was read in full at the new tags before
any comparison (the section below). The old/new comparison was then made as a cross-check, and it
is worth stating what it found, because the shape of the change is not what the line counts
suggest:

- `git diff --stat v1.0.3 v1.4.3 -- src` in s3ls-rs touches 33 files, +4,029/−250, and
  `src/storage/s3/mod.rs` alone grows by 1,564 lines. Almost all of that growth is the `#[cfg(test)]`
  module, which starts at line 1134 at `v1.4.3`.
- Comparing only the non-test part of every file on the listing path (`storage/s3/mod.rs`,
  `storage/s3/client_builder.rs`, `pipeline.rs`, `lister.rs`, `aggregate.rs`, `display_writer.rs`,
  `display/{mod,columns,tsv,json}.rs`, `config/{mod,args/mod}.rs`, `types/mod.rs`) leaves seven
  functional changes, each listed under [What changed between the two subjects](#what-changed-between-the-two-subjects).
- On the s7cmd side the `ls` frontend (`src/ls_bin/`) gained the SIGINT exit-code port and
  nothing else; `dispatch.rs` changed only in how config errors are printed; `main.rs` moved from
  `#[tokio::main]` to an explicit multi-thread runtime.

So the engine did not change architecture. The derivation below is nevertheless a full read of the
v1.4.3 listing path, not a patch of the old record, and was written before the existing capsule
pages were opened.

## The listing path at s3ls-rs v1.4.3

### Entry and exit codes (s7cmd)

`s7cmd ls` parses straight into the engine's own argument struct, `Ls(Box<s3ls_rs::CLIArgs>)`
[SRC src/cli.rs:273 @ 1cb6a67]. s7cmd's command builder removes every subcommand's `--version`
flag, so `s7cmd ls --version` no longer exists and the version is `s7cmd --version` only
[SRC src/cli.rs:486-491 @ 1cb6a67]. Dispatch converts the arguments to a `Config` and returns exit
code 2 on a config error rather than exiting the process
[SRC src/dispatch.rs:58-71,434-438 @ 1cb6a67]; a clap parse error exits through clap.

`ls_bin::run` builds a cancellation token, spawns a Ctrl+C handler, and runs the engine pipeline
[SRC src/ls_bin/mod.rs:45-72 @ 1cb6a67]. The exit code is decided in this order
[SRC src/ls_bin/mod.rs:74-104 @ 1cb6a67]:

1. if the handler recorded a SIGINT, **130**, whatever the pipeline returned;
2. success, **0**;
3. an error whose root is an `std::io::Error` of kind `BrokenPipe`, **0**;
4. the engine's own `Cancelled` error, **0**;
5. otherwise the engine's mapping: `InvalidConfig`/`InvalidUri` 2, everything else 1
   [SRC src/types/error.rs:19-37 @ b745ccf]. An AWS SDK error is not an `S3lsError`, so a failed
   list request ends at **1**.

The handler stores the SIGINT flag before cancelling the token
[SRC src/ls_bin/ctrl_c_handler.rs:36-52 @ 1cb6a67]. Only SIGINT is handled; a SIGTERM or SIGKILL
from a harness deadline terminates the process with the signal's default action.

The process runs on a default multi-thread tokio runtime [SRC src/main.rs:55-71 @ 1cb6a67]. The
`shutdown_background` at the end reads the `util_bin` Ctrl+C flag, not the `ls_bin` one, so it does
not apply to `ls`.

### Pipeline

The engine is three tasks joined by bounded channels
[SRC src/pipeline.rs:57-65 @ b745ccf]:

1. **Lister.** Spawns the storage task with its own bounded channel and applies filters and the
   `--hide-delete-markers`/`--show-objects-only` drops inline as entries arrive
   [SRC src/lister.rs:26-68 @ b745ccf].
2. **Aggregator.** With `--no-sort` it forwards each entry as it arrives
   [SRC src/aggregate.rs:41-74 @ b745ccf]. Without it, the default, it collects every entry into
   one `Vec`, sorts it once the lister finishes, and only then forwards
   [SRC src/aggregate.rs:76-132 @ b745ccf]. The default sort is by key
   [SRC src/config/args/mod.rs:807-816 @ b745ccf], compared as Rust `String`s, i.e. by UTF-8 bytes;
   at or above `--parallel-sort-threshold` entries (default 1,000,000) the sort is rayon's parallel
   sort [SRC src/aggregate.rs:144-169 @ b745ccf]. With `--all-versions` and one sort field, date is
   appended as a second key [SRC src/config/args/mod.rs:851-854 @ b745ccf].
3. **Display writer.** Formats each entry and writes it with `writeln!` to a `BufWriter` over
   process stdout, from inside the async task [SRC src/pipeline.rs:180-199 @ b745ccf]
   [SRC src/display_writer.rs:42-65 @ b745ccf].

All three channels are created with `--object-listing-queue-size` slots (default 200,000)
[SRC src/config/args/mod.rs:526-528 @ b745ccf] [SRC src/lister.rs:26 @ b745ccf].

Stage outcomes are reduced with display-writer errors first, then aggregator, then lister
[SRC src/pipeline.rs:80-127 @ b745ccf]; a failed stage cancels the token so the others stop.

### Requests

Each page is one `ListObjectsV2` (or `ListObjectVersions` with `--all-versions`) built from the
bucket, `max-keys` (default 1,000, range 1–1,000), and optionally prefix, delimiter, continuation
token, request-payer, `fetch-owner` and `OptionalObjectAttributes=RestoreStatus`
[SRC src/storage/s3/mod.rs:76-154 @ b745ccf] [SRC src/config/args/mod.rs:575-577 @ b745ccf]. No
`encoding-type` is set by s3ls-rs. Every page call increments one atomic API-call counter, which is
only logged at debug level at the end [SRC src/storage/s3/mod.rs:341 @ b745ccf]
[SRC src/pipeline.rs:70-73 @ b745ccf].

Each returned `Contents` element becomes an entry only if it has a key **and** a `LastModified`
that converts into the years −9999..9999. An element with no `LastModified` is dropped silently;
one outside the range is dropped with a `warn` [SRC src/storage/s3/mod.rs:955-978,1012-1015 @ b745ccf].
Amazon S3 always returns `LastModified`; the silent drop is a source-level completeness risk only
against an endpoint that omits it.

### Sequential pagination

`list_sequential` loops one page at a time on one prefix [SRC src/storage/s3/mod.rs:481-595 @ b745ccf].
Before every page it checks the token and waits on the optional rate limiter; the page is fetched
by `fetch_page_unless_cancelled`, which races the request against the token (`biased`, fetch polled
first) and returns `None` if cancellation wins [SRC src/storage/s3/mod.rs:331-355 @ b745ccf]. A
truncated page with no continuation token, or one whose next token equals the current token, is an
error, not a silent stop [SRC src/storage/s3/mod.rs:542-563 @ b745ccf].

### Parallel listing

Parallel listing is chosen when `--max-parallel-listings` is greater than 1, the listing is
recursive (no delimiter), and the bucket is not an Express One Zone directory bucket (name suffix
`--x-s3`) unless explicitly allowed [SRC src/storage/s3/mod.rs:441-478 @ b745ccf]. A non-recursive
listing, or `--max-parallel-listings 1`, is one sequential pagination with or without the `/`
delimiter.

The parallel walk is a recursion over the `/` hierarchy, one tokio task per prefix
[SRC src/storage/s3/mod.rs:598-795 @ b745ccf]:

- One semaphore with `max(--max-parallel-listings, 1)` permits gates every task
  [SRC src/storage/s3/mod.rs:838,870 @ b745ccf]. Defaults: 64 permits and
  `--max-parallel-listing-max-depth` 2 [SRC src/config/args/mod.rs:23-24,518-524 @ b745ccf].
- The root task acquires a permit and starts at depth 0 [SRC src/storage/s3/mod.rs:459-465 @ b745ccf].
- At depth `d ≤ max-parallel-listing-max-depth`, the task paginates its prefix **with delimiter
  `/`**, holding its permit; it emits the objects at that level as they arrive and accumulates
  every `CommonPrefixes` value of every page into one `Vec` [SRC src/storage/s3/mod.rs:636-723 @ b745ccf].
- When that level is exhausted it **releases its permit**, then spawns one task per collected
  sub-prefix into a `JoinSet` and awaits them all; each child acquires its own permit before doing
  anything [SRC src/storage/s3/mod.rs:725-776 @ b745ccf]. A child error or panic cancels the token
  and is returned [SRC src/storage/s3/mod.rs:778-790 @ b745ccf].
- At depth `d > max-parallel-listing-max-depth` the task runs `list_sequential` on its prefix **with
  no delimiter**, i.e. a flat scan of everything beneath it, and **holds its permit for the whole
  scan**, dropping it only after the scan returns [SRC src/storage/s3/mod.rs:620-634 @ b745ccf].

Consequences that follow from the code, none observed here:

- With the defaults, delimiter requests are issued at depths 0, 1 and 2 (three levels), and each
  prefix three `/`-components deep is a leaf scanned serially by one task. The README's wording,
  "discovers prefixes up to 2 levels deep", describes the same code
  [SRC README.md:876-884 @ b745ccf]; the delimiter phase spans "depth 0 to
  `--max-parallel-listing-max-depth`" [SRC README.md:690-701 @ b745ccf].
- The number of `ListObjectsV2` requests in flight is bounded by the permit count: every page
  request is issued by a task that holds a permit (delimiter levels and leaf scans alike), and no
  task acquires a second permit, so there is no hold-and-wait between permits. A task waiting on a
  full channel keeps its permit.
- The split is purely by the `/` hierarchy present in the data. A flat namespace yields no
  sub-prefixes and the whole listing is one sequential scan; a prefix tree whose objects are
  concentrated under one deep prefix is bounded by that one leaf's serial page chain. Upstream
  says the same of flat buckets [SRC README.md:145 @ b745ccf].
- Children of a level are spawned only after the whole level has been paginated, so a level with
  very many common prefixes is fully enumerated, and held in memory, before any of them starts.

### Retries, timeouts, signing

The SDK client is built from `aws_config::defaults(BehaviorVersion::latest())` with stalled-stream
protection enabled unless `--disable-stalled-stream-protection`, the region chain (explicit
`--target-region`, then profile, then the default chain), the standard retry mode with
`--aws-max-attempts` (default 10) and `--initial-backoff-milliseconds` (default 100), and the
optional `--target-endpoint-url` [SRC src/storage/s3/client_builder.rs:32-59,128-160 @ b745ccf]
[SRC src/config/args/mod.rs:27-28,545-551 @ b745ccf]. `--target-no-sign-request` installs
`no_credentials()` [SRC src/storage/s3/client_builder.rs:120-123 @ b745ccf]. s3ls-rs sets a
timeout configuration only when at least one of the four `--*-timeout-milliseconds` options is
given, and then sets only the given fields on the S3 client builder
[SRC src/storage/s3/client_builder.rs:23-25,164-191 @ b745ccf]; what the SDK uses for the unset
fields in that case, and with no option at all, is the SDK's behaviour and was not read here.
Retries happen inside the SDK; the engine itself does not retry a failed page, and one failed page
fails the run.

### Interruption

Since s3ls-rs 1.4.3 (s7cmd 1.11.0) a SIGINT cancels the token and every in-flight page request is
dropped at once rather than being awaited to completion
[SRC src/storage/s3/mod.rs:319-355 @ b745ccf]. The sort stage, on seeing the token, returns without
writing anything [SRC src/aggregate.rs:76-87 @ b745ccf]; the streaming path stops forwarding; the
display writer flushes what it already holds and returns [SRC src/display_writer.rs:49-53 @ b745ccf].
The run then exits 130 (above). There is no checkpoint or resume of any kind.

### Output

Formatter selection is `--json`, else `-1`/`--one`, else `--tsv`, else aligned text
[SRC src/pipeline.rs:183-191 @ b745ccf].

- **TSV** joins the non-key columns and then the key with tabs [SRC src/display/tsv.rs:16-21 @ b745ccf].
  For an object the columns are date, size, then the optional columns in a fixed order (storage
  class, ETag, checksum algorithm, checksum type, version id, …), key last
  [SRC src/display/columns.rs:113-141 @ b745ccf]. With `--show-etag` alone a row is
  `DATE<TAB>SIZE<TAB>ETAG<TAB>KEY`, the ETag with its surrounding quotes trimmed. The date is
  whole-second RFC 3339 in UTC with a `Z` suffix [SRC src/types/datetime.rs:49-62,90-131 @ b745ccf].
  A common-prefix row (non-recursive listing) has an empty date and `PRE` in the size column.
- **Text escaping.** Unless `--raw-output`, every control character (U+0000–U+001F, U+007F) in a
  key is written as the four characters `\xNN` [SRC src/display/mod.rs:68-108 @ b745ccf]. A key
  that literally contains the text `\x0a` and a key that contains a newline therefore print the
  same; a normalizer reading TSV cannot invert the escaping without that ambiguity.
- **NDJSON** (`--json`) writes one object per entry with `Key`, `LastModified`, `ETag` (quotes
  kept), `Size`, and `StorageClass`/checksum/owner/restore fields when present; the key is the raw
  string, escaped only by JSON [SRC src/display/json.rs:26-106 @ b745ccf]. `LastModified` uses the
  same whole-second UTC format.
- `--summarize` appends a total line (text) or a `{"Summary": …}` object (JSON)
  [SRC src/display/tsv.rs:30-44 @ b745ccf] [SRC src/display/json.rs:155-171 @ b745ccf].

### Memory

- Sorted (default) mode holds every listed entry in one `Vec` until the end
  [SRC src/aggregate.rs:76-83 @ b745ccf]; memory grows with object count.
- `--no-sort` does not buffer the listing, but it is not constant either: up to three bounded
  channels of `--object-listing-queue-size` entries each can be occupied when stdout is slower
  than the listing [SRC src/pipeline.rs:57-59 @ b745ccf] [SRC src/lister.rs:26 @ b745ccf]. Upstream
  states streaming memory "stays at ~84 MB regardless of object count" from its own measurement
  [SRC README.md:217-230 @ b745ccf]; that is upstream's run, not this study's.

### Environment variables

Nearly every `ls` option also reads an environment variable named after it (`RECURSIVE`,
`MAX_PARALLEL_LISTINGS`, `JSON`, `TSV`, `SORT`, …) [SRC src/config/args/mod.rs:118-581 @ b745ccf].
Since s3ls-rs 1.2.0 the positional target no longer reads `TARGET`. A container that inherits any
of these generic names changes the run without any argv difference; the capsule's
`FUNCTIONAL_ENV` and the harness base environment are what bound that.

## What changed between the two subjects

Comparison of the non-test code on the listing path, `v1.0.3..v1.4.3` (s3ls-rs) and
`v1.5.0..v1.11.0` (s7cmd `ls` frontend), each item checked against the release notes:

1. **Leaf scans hold their permit** (s3ls-rs 1.1.0, s7cmd 1.6.0). At v1.0.3 the depth check dropped
   the permit and then awaited the sequential scan [SRC src/storage/s3/mod.rs:580-586 @ bf42067];
   at v1.4.3 the permit is dropped after the scan returns
   [SRC src/storage/s3/mod.rs:620-634 @ b745ccf]. At v1.0.3, therefore, every leaf task that had
   acquired a permit could release it immediately and scan unbounded, so the number of concurrent
   leaf scans — and of concurrent `ListObjectsV2` requests — was bounded by the number of leaf
   prefixes discovered, not by `--max-parallel-listings`. The release note for 1.1.0 says the same.
2. **In-flight cancellation** (s3ls-rs 1.4.3, s7cmd 1.11.0): `fetch_page_unless_cancelled` is new;
   at v1.0.3 a page request was awaited to completion, including all SDK retries, before the token
   was checked again.
3. **SIGINT exit 130** (s3ls-rs 1.3.0, ported into s7cmd 1.8.0 `ls_bin`). At s7cmd v1.5.0 an
   interrupted `ls` fell through to the success/cancelled mapping and exited 0.
4. **`--rate-limit-api` exact rate** (s3ls-rs 1.1.0): previously floored to a multiple of 10.
5. **`chrono` → `time`** (s3ls-rs 1.4.0): output format unchanged by construction
   [SRC src/types/datetime.rs:1-5 @ b745ccf]; `--filter-mtime-*` now accept only strict RFC 3339
   [SRC src/types/datetime.rs:19-29 @ b745ccf]; an out-of-range `LastModified` is now dropped with a
   warning where v1.0.3 dropped it silently.
6. **Target validation** (s3ls-rs 1.2.0 and 1.4.1): `TARGET` is no longer read from the
   environment, and `s3://bucket?x` / `s3://bucket#x` are argument errors
   [SRC src/config/args/mod.rs:36-56 @ b745ccf].
7. **`s7cmd ls --version` removed** (s7cmd 1.10.0) [SRC src/cli.rs:486-491 @ 1cb6a67].

Unchanged across the two subjects, by the same comparison: the dispatch rule, the parallel walk's
shape and defaults (64 permits, depth 2, queue 200,000, sort threshold 1,000,000, 10 attempts,
100 ms backoff, `max-keys` 1,000), the request shape, pagination and its two loop guards, the
sorted/streaming split, every formatter, and control-character escaping. The AWS SDK moved from
`aws-sdk-s3` 1.137.0 to 1.163.0 (s3ls-rs `Cargo.toml`); the SDK's own changes were not read.

## Image identity, observed directly

Full record: [`../../receipts/observations-v1.11.0/image/observation.md`](../../receipts/observations-v1.11.0/image/observation.md)
(an observation, not a receipt).

- The capsule recipe and the toolbox's `s7cmd_install` stage were built locally with the new pin;
  `ADD --checksum` accepted the archive.
- `s7cmd --version` prints `s7cmd 1.11.0 (1cb6a67a x86_64-unknown-linux-gnu), rustc 1.100.1`. The
  commit prefix matches the `v1.11.0` tag, so the release binary carries its own build commit
  (the v1.5.0 groundwork image, built from source without `.git`, printed a blank hash).
- `s7cmd ls --version` is an argument error (exit 2), as the source predicts.
- `s7cmd ls --help` differs from the v1.5.0 capture only in the `TARGET` env line, the removed
  `-V/--version`, a help sentence on size suffixes, and hidden credential env values. Every flag
  the adapter emits is present and every printed default is unchanged.

## The adapter against the real binary

`adapter/command.py` emits `ls`, `-r`, `-vv`, `--disable-color-tracing`, `--tsv`,
`--show-storage-class`, `--show-etag`, `--json`, `-1`, `--no-sort`, `--all-versions`,
`--max-depth`, `--max-parallel-listings`, `--max-parallel-listing-max-depth`,
`--target-no-sign-request`, `--target-region`, `--target-endpoint-url`,
`--target-force-path-style`, `--connect-timeout-milliseconds`, `--aws-max-attempts`, and a
`s3://bucket/prefix` target that always contains the `/` after the bucket, so the 1.4.1 `?`/`#`
rule cannot reject it. All are in the v1.11.0 help. `adapter/normalize.py` parses the TSV column
order date, size, storage class, ETag, [version id], key; the aligned layout's fixed 25- and
14-character columns; NDJSON `Key`/`Prefix`/`Size`/`ETag`/`LastModified`/`StorageClass`; and `-1`
lines. None of those formatters changed between the subjects (the comparison above), and
`W_DATE = 25`, `W_SIZE = 14` are unchanged [SRC src/display/aligned.rs:12,15 @ b745ccf]. No
adapter flag or query had rotted; only two docstrings were corrected (what the concurrency ceiling
bounds, and the `chrono` reference for the timestamp spelling).

Every declared mode was then run once on the capsule image against
`s3://noaa-normals-pds/normals-hourly/` and read back through the normalizer:
[`../../receipts/observations-v1.11.0/adapter-modes/observation.md`](../../receipts/observations-v1.11.0/adapter-modes/observation.md).
All eight recursive modes normalized to 2,549 rows and one key-set digest (`e71289eb3c4e0dc0…`,
the same digest the Swath capsule's own observation records for this prefix), `max-depth` and
`shallow-tsv` to the same six common prefixes, and `bucket-list` got the anonymous `307` and
exit 1 it got at v1.5.0. An observation on one prefix, not a receipt and not a completeness check.

Not run: the full eleven-subject toolbox build, the benchmark worker, the replay endpoint path
(`--target-endpoint-url`/`--target-force-path-style`), any signed listing, any scale or timing
measurement, and any interruption.

## Reconciling the existing capsule

Read only after the derivation above. The capsule's ledger carries a frozen migration stratum
(`legacy_origins` on every claim), so the retarget follows the swath precedent of keeping every
claim ID and rewriting a statement to the current subject where it moved, rather than adding IDs:
an added claim would need a legacy origin, and none of the new facts has one. Facts that no claim
owns (the silent drop of an entry without `LastModified`, the environment-variable surface, the
level-at-a-time spawning, the escape ambiguity in text output) are stated in
[`../../docs/mechanism.md`](../../docs/mechanism.md) with inline anchors and in this record.

Rules applied:

- **No statement may lose the v1.5.0 subject.** The groundwork receipts and every s7cmd row of the
  2026-09-scale-diagnostics release ran v1.5.0 / s3ls-rs 1.0.3. Where a proposition differs
  between the subjects, the claim now states both, and its evidence cites both commits.
- **s3ls-rs anchors at `bf42067` are kept beside the new `b745ccf` anchors**, so each mechanism
  claim is checkable at both engines. Ten of them cited `config/…` or `display/…` without `src/`;
  they were corrected to `src/` at `bf42067` with their line numbers unchanged (each was checked
  to land on the cited content), the anchor debt PR #33 recorded.
- **s7cmd anchors at `d589df7` were removed from the ledger.** The validator requires every
  `tested-variant` source anchor to sit at the tested revision and every `upstream` anchor to sit
  in the s3ls-rs repository, so a v1.5.0 s7cmd anchor cannot stay in `claims.json` once the tested
  revision moves. Each affected claim gained the equivalent `1cb6a67` anchor and a documentation
  pointer to [`../report.md`](../report.md), where the `d589df7` anchors remain.
- **Receipts are untouched.** The v1.11.0 evidence is a new, version-named observation directory,
  `receipts/observations-v1.11.0/`; nothing under `receipts/smoke/` changed.

Per-claim outcome (status and disposition after the retarget; "moved" = statement rewritten):

| Claim | Status | Disposition | What changed |
| --- | --- | --- | --- |
| `version-is-1-5-0` | supported | corrected | moved: tested version is v1.11.0; v1.5.0 kept as the records' subject |
| `engine-version-is-1-0-3` | supported | corrected | moved: engine is 1.4.3; 1.0.3 kept as the records' engine |
| `ls-is-s3ls-rs-crate` | supported | corrected | moved: pin `=1.4.3` (`=1.0.3` at v1.5.0); re-anchored |
| `language-is-rust` | supported | retained | moved: rust-version 1.100.0 (1.91.1 at v1.5.0) |
| `s3ls-rs-still-released-standalone` | supported | retained | moved: latest standalone tag v1.4.3 |
| `cli-surface-omits-auto-complete-shell` | supported | contradicted | moved: per-subcommand `--version` also removed (s7cmd 1.10.0) |
| `runtime-equivalence-is-inferred` | unverified | retained | moved: "two known divergences" → "known CLI and process divergences" |
| `process-wrapper-drops-exit-helper` | supported | retained | moved: adds the 130-returned-not-exited divergence |
| `modes-and-tunables-inventoried` | supported | corrected | moved: adds the v1.11.0 help capture and round-trip observation |
| `api-calls-is-page-fetch-count` | supported | corrected | moved: increment now inside `fetch_page_unless_cancelled` |
| `sequential-path-loop` | supported | retained | moved: page fetch raced against cancellation at 1.4.3 |
| `parallel-path-algorithm` | supported | retained → **corrected** | moved: leaf permit held at 1.4.3; released early at 1.0.3 (PR #33's correction, carried) |
| `tunable-defaults` | supported | retained → **corrected** | moved: same numbers; refill facet no longer current |
| `default-mode-buffers-all` | supported | retained → **corrected** | moved: `--no-sort` bounded by queue occupancy, not constant (both engines) |
| `no-crash-resume` | supported | retained → **corrected** | moved: SIGINT exits 130 and abandons in-flight requests (0 at v1.5.0) |
| `rate-limit-floor-and-refill` | supported | retained → **contradicted** | moved: refill sustains the exact rate since 1.1.0 |
| `dependency-inventory` | supported | retained | moved: `chrono` → `time`; SDK 1.137.0 → 1.163.0 |
| the remaining mechanism and output claims | unchanged | unchanged | re-read at `b745ccf`, `b745ccf` anchors added beside `bf42067` |
| 7 confirmed claims on v1.5.0 receipts | confirmed | unchanged | qualification names the v1.5.0 subject; receipts untouched |
| identity, documentation and unverified claims | unchanged | unchanged | qualification notes where the v1.11.0 fact was or was not re-checked |

`no-crash-resume` is `corrected` rather than `contradicted` because its core proposition — one
shot, no persisted state, no resume — holds at both subjects; only its exit-code facet reversed.
`rate-limit-floor-and-refill` exists for the refill facet, which reversed, so it is
`contradicted`.

`tool.json`: the tested version is 1.11.0 (provenance: the image observation), the revision is
`1cb6a67…` (this record), `verification_status` moves from `passed` to `not-attempted` because no
verifier has run against v1.11.0 (the twelve PASSes are v1.5.0 facts and stay in
`smoke-modes-all-pass`), and the observation directory joins the evidence roots.

## Cross-check against PR #33

Read after the derivation and the reconciliation table above were written. PR #33
(`research/s7cmd-update`, 2026-10-15) researched s7cmd v1.8.5 / s3ls-rs 1.3.4 and corrected the
registered ledger. Agreement and differences:

- **Old-engine correction — agreed and carried.** At `bf42067` the leaf branch drops its permit
  and then awaits `list_sequential` [SRC src/storage/s3/mod.rs:580-586 @ bf42067]; re-verified
  here. PR #33 cited lines 580–587; line 587 is blank, so the anchor here is 580–586. The claim
  keeps its ID, stays `supported`, and becomes `corrected`, as PR #33 had it. The open-questions
  caveat on how the historical records may be read is carried into
  [`docs/open-questions.md`](../../../../docs/open-questions.md#s7cmd-historical-deep-leaf-concurrency),
  rewritten for the new subject (the anchor-debt paragraph is dropped because the debt is fixed).
- **Fix version — agreed.** PR #33 placed the fix in s3ls-rs 1.1.0; the 1.1.0 release note and
  the non-test diff agree, and the 1.4.3 code still holds the permit through the scan.
- **Exit 130 — agreed.** PR #33 recorded the changed Ctrl+C exit for 1.8.5; at 1.11.0 the same
  code path also abandons the in-flight request (new in 1.4.3, after PR #33).
- **Not carried:** the 1.8.5 research file, its separate research ledger, and its 1.8.5-specific
  README, mechanism and running text. They describe a subject this capsule never registered.
- **Differences in emphasis, not in fact:** PR #33's "current" defaults and output-compatibility
  findings were source-only; here the defaults and flag surface are additionally observed in the
  v1.11.0 help capture, and the output path in the round-trip observation.

## What this record does not establish

- Nothing about listing speed, memory at scale, or achieved request width at v1.11.0: no
  benchmark, campaign, or Batch run was made, and the 2026-09 release rows remain v1.5.0 rows.
  Whether holding the leaf permit makes s7cmd faster or slower on any fixture is open; so is
  whether the v1.5.0 rows actually ran wider than their configured width.
- Nothing about correctness beyond one 2,549-key prefix's count and key-set agreement.
- The AWS SDK's default timeouts and retry classification were not read; nor were the SDK changes
  between 1.137.0 and 1.163.0.
- Upstream's own performance and memory figures are upstream's runs, quoted as such.
