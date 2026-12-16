# Continuing DataChain onboarding

**Research ready; not runnable or qualified.** This checklist schedules no work
and authorizes no build, subject execution or benchmark. It is the file map a
later, separately authorized change would follow to make DataChain 0.63.4 a
runnable capsule. Harness references are to `main` at `666ec62`, checked on
2026-12-16; DataChain labels cite `8b7e923`.

The subject, its mechanism and its risks are in the [source report](report.md):
release 0.63.4, commit `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257`, wheel sha256
`301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995`. A newer
release needs its own read before it replaces this one.

## Product decisions

**Why a launcher, not the CLI.** DataChain's CLI has two listing commands, and
neither supplies a streaming four-field listing. `datachain ls` prints names (with
`--long`, a modification time) for one level per source
`[SRC src/datachain/cli/commands/ls.py:45-80; src/datachain/cli/commands/ls.py:121-193; src/datachain/catalog/catalog.py:2098 @ 8b7e923]`.
`datachain find` walks a hierarchy but prints only the columns `du`, `name`,
`path`, `size` and `type`
`[SRC src/datachain/cli/parser/__init__.py:405-461; src/datachain/cli/parser/utils.py:9; src/datachain/catalog/catalog.py:2558-2612 @ 8b7e923]`.
Both read through a saved catalog snapshot created with `versions=True`, so
they write a snapshot first and cannot request `ListObjectsV2` with
`versions=False` `[SRC src/datachain/catalog/catalog.py:656-700 @ 8b7e923]`.
Neither emits ETag. The capsule therefore needs a small
Python launcher that calls the library and writes rows.

| Proposed mode | Call | Product | Fields | Why |
| --- | --- | --- | --- | --- |
| `list-storage-tsv` (base) | `dc.list_storage(uri, versions=False, anon=not signed, client_config=cfg)`, iterated and written to stdout | `text` | key, size, etag, mtime | The database-free streaming listing of current objects, the product other text listers produce. `versions=False` keeps the listing to `ListObjectsV2` |
| `read-storage-tsv` (optional, separate arm) | `dc.read_storage(uri, update=True, versions=False, anon=..., client_config=cfg)`, then the snapshot's `file` rows written to stdout | `text`, timed over listing, snapshot write and read-back | key, size, etag, mtime | Upstream's own timings use this path. A different product: never pooled with or ranked against the base mode |

Not proposed: the default `versions=True`, which sends `GetBucketVersioning` and
can select version listing ([report](report.md#which-s3-requests-it-sends)); the
replay server serves neither. `versions="all"` is a different product.

**Invocation rules for both modes.**

- `anon` is always explicit: `True` unsigned, `False` signed. With `None`, requests
  can go unsigned when no credentials are found
  ([report](report.md#credentials-and-anonymous-access)).
- `DATACHAIN_DIR` is a fresh per-attempt directory, so no catalog, snapshot or
  ancestor `.datachain` is shared, and `DATACHAIN_NO_ANALYTICS=1`.
- **Prefix.** An empty request prefix lists the bucket root, `s3://bucket/`. A
  non-empty prefix is accepted only if it ends in `/`, does not start with `/`,
  and contains none of `*`, `?`, `[`, `]`, `{`, `}`: DataChain expands braces,
  treats the first segment with a glob character as a pattern, and strips a
  leading `/` from listing prefixes, so such a prefix could silently select
  another population
  `[SRC src/datachain/lib/dc/storage_pattern.py:39-99; src/datachain/lib/dc/storage_pattern.py:121-141; src/datachain/client/fsspec.py:978-1001 @ 8b7e923]`.
  Anything else is refused by `build_command` until a spelling is qualified.
- `client_config` carries `region_name` from the request and, for a non-empty
  `endpoint_url`, that endpoint with path-style addressing
  (`config_kwargs={"s3": {"addressing_style": "path"}}`). An empty endpoint leaves
  argv and environment unchanged.
- No `AWS_RETRY_MODE` or `AWS_MAX_ATTEMPTS`, so DataChain's retry defaults apply.

**Tuning surface.** No range-count or page-size setting exists; the slot cap and
child maximum follow the visible CPU count, and `max_pool_connections` can only
narrow the width ([report](report.md#parallel-key-range-listing)). Declare no
`concurrency` axis, leave the pool at its default, record the visible CPU count as
a run fact, and expose `CONFIG_KEYS = frozenset({"range_listing"})` (default on),
rendered as `DATACHAIN_RANGE_LISTING=0` for a single-chain control arm. The loader
rejects any other type (`benchmark/src/benchmark/runtime/command_adapter.py:1026-1029`).

**Output and refusal.** The launcher writes one line per row,
`key<TAB>size<TAB>etag<TAB>mtime`, with `\`, TAB, LF and CR in the key escaped as
`\\`, `\t`, `\n`, `\r`, so every row is framed and a completed listing exits 0;
the key is the UTF-8 encoding of `FileRow.path`, mtime is `last_modified` in UTC
to whole seconds with `Z`. `normalize.py` unescapes and emits through the shared
contract, adding `-` for storage class. A key containing TAB, LF or CR then raises
in the normalizer, which the worker records as `row_count_error`, an adapter
error, not a subject failure (`benchmark/src/benchmark/adapters.py:196-217`,
`benchmark/src/benchmark/measure.py:1024-1040`). A non-zero launcher exit would
instead mark the subject failed and skip normalization
(`measure.py:1641-1656`, `verify.py:504-505`), so it is reserved for DataChain
failures.

**Expected population.** DataChain does not emit keys ending in `/` or starting
with `/` ([report](report.md#what-it-drops)). Before qualification, decide
whether the verifier treats those keys as a declared exclusion or a failure, and
record the decision in the capsule.

## Files a later change creates or edits

Follow the [onboarding sequence](../../../docs/operating/tool-onboarding.md),
[capsule authoring procedure](../../../docs/operating/capsule-authoring.md),
[directory and build contract](../../../docs/operating/tool-structure.md) and
[capsule contract](../../../benchmark/docs/capsule-contract.md).

| Surface | Work |
| --- | --- |
| `tools/datachain/data/claims.json`, `data/tool.json` | Born-canonical ledger and identity from the report's anchors; no migration stratum; source claims stay `supported` or `unverified` |
| `tools/datachain/docs/mechanism.md`, `docs/running.md`, `README.md` | Capsule pages replacing this candidate page; keep `research/report.md` and add a `research/README.md` router |
| `tools/datachain/receipts/README.md` | Required directory (`src/s3_listing_study/repo/capsule.py:29-38,574-577`): tracked, with a README saying no authorized run record exists yet. No fabricated receipts |
| `tools/datachain/build/datachain-list.py` | The launcher: URI, mode, signing, endpoint and region arguments; the two calls; escaped streaming output; exit 0 on a completed listing, non-zero on a DataChain error |
| `tools/datachain/build/requirements.txt` | Hash-locked closure for CPython 3.11 on x86-64 Linux, excluding DataChain itself. The 2026-12-16 resolution was 145 packages (s3fs 2026.9.0, aiobotocore 3.10.0, botocore 1.43.117, fsspec 2026.9.0) |
| `tools/datachain/build/image.json` | `tool_artifact`: `{"kind": "release-archive", "locator": "https://files.pythonhosted.org/packages/60/ed/05a8b1ac0257d9d2c2b285d321026318ed8734c1262c54ccf9bf4ead8eec/datachain-0.63.4-py3-none-any.whl", "sha256": "301956c6…2995"}` in full; `executable: ["/usr/local/bin/datachain-list"]` as an array (`benchmark/src/benchmark/runtime/build_selection.py:149-174`) |
| `tools/datachain/build/Dockerfile` and the toolbox stage | `ADD --checksum=sha256:<wheel digest> <wheel URL>`; the toolbox stage must contain both the digest and the locator (`benchmark/src/benchmark/build_image.py:297-321`). Install the lock with `--require-hashes --no-deps`, then the downloaded wheel with `--no-deps`, into `/opt/datachain-venv` on the shared Python 3.11 base; install the launcher |
| `tools/datachain/adapter/command.py` | `TOOL`, `EXECUTABLES`, `MODES` (each with `artifacts` and a `product_artifact`, as the s5cmd capsule does; `command_adapter.py:352-369`), `SUPPORTS_UNSIGNED = True`, `SUPPORTS_SIGNED = True`, the frozenset `CONFIG_KEYS`, and `build_env` returning `DATACHAIN_DIR`, the range switch and `DATACHAIN_NO_ANALYTICS=1` itself, since a custom `build_env` replaces the static `FUNCTIONAL_ENV` fallback (`command_adapter.py:905-913`); `build_command` applying the prefix rule |
| `tools/datachain/adapter/normalize.py` | Unescape, emit through the contract, bounded `count_rows`; malformed rows raise |
| `benchmark/build/Dockerfile`, `Dockerfile.dockerignore` | `datachain_install` stage; copy the venv and launcher into the toolbox; admit the build inputs |
| `benchmark/src/benchmark/build_image.py` | `TOOL_STAGES["datachain"]`; `SUPPORT_INPUTS["datachain"]` naming the lock file and launcher |
| `benchmark/src/benchmark/contract.py` | `datachain` in `TOOLBOX_TOOLS` only once stage, adapter and capsule exist |
| `benchmark/plans/tools.yaml` and plans | `default_modes: datachain: list-storage-tsv`. Every plan must then run or exclude every registered tool (`benchmark/src/benchmark/plan.py:1590-1605`). Owner's choice: one shared `exclude` entry in `tools.yaml` until qualification, or an explicit inclusion or exclusion in each campaign and canary plan |
| `benchmark/tests/test_command_adapters.py`, `test_adapters.py` | Both rosters (`TOOLS`, `PORTED`); argv per mode signed and unsigned, empty and replay endpoint, bucket root, refused prefixes, escaped keys, unframeable key as normalizer error, range switch |
| `benchmark/tests/test_build_image.py`, `test_plan.py` | Registration, default mode, and the roster check across existing plans |
| `tools/README.md` | Move the row from Research candidates to the roster |

Every launcher or lock change alters build-input hashing; every adapter change
alters the adapter digest. Build from a clean committed revision; never hand-edit
digests.

## Gates, in order

1. **Static review.** The verification loop in
   [capsule-authoring.md](../../../docs/operating/capsule-authoring.md#the-verification-loop):
   capsule validation, links, and the source-anchor check on the ledger and the
   Markdown with `--require-checked` and a source root for every pinned
   repository (DataChain 0.63.4, aiobotocore 3.10.0, botocore 1.43.117, s3fs
   2026.9.0, Swath v0.6.0), none skipped; both adapter test files;
   `build_image.py --help`. Then independent review by a different-model reviewer
   and the standard reviewer, then the owner's PR review.
2. **Container qualification (separately authorized).** On the digest-bound
   toolbox: launcher help, the imported DataChain version, and fixtures with known
   keys through the real command and normalizer, signed and unsigned. Include one
   fixture above 10,000 objects with enough pages to reach the child-start
   condition, and one run with one visible CPU or `range_listing` off, to compare
   the lifecycle with and without children. Check that children start, exit with
   the parent and stay inside the measured cgroup; that `DATACHAIN_DIR` holds
   nothing after `list-storage-tsv`; that both modes return the same key set; and
   the dropped-key population on a fixture with folder markers, leading-slash and
   `//` keys.
3. **Replay compatibility.** Confirm the replay server answers every request shape
   DataChain sends: ordinary pages, the folder-cut `delimiter=/` request,
   `max-keys=1` warm-ups and boundary probes, `start-after` with `prefix`
   (including a whole key as the prefix), and path-style addressing. These shapes
   are priced differently ([instrument](../../../docs/instrument.md)); record the
   mix, and refuse the mode on replay if any shape fails.
4. **Benchmark readiness.** Per [running](../../../benchmark/docs/running.md),
   [testing](../../../benchmark/docs/testing.md) and
   [publishing](../../../benchmark/docs/publishing.md): matched resources, visible
   CPUs (they set DataChain's width), fixture identity, output scope and timing
   boundary declared before any run; interpreter start-up and `import datachain`
   fall inside the timed boundary.

## Size estimate

Inferred: about 300 lines of launcher and adapter code, a hash-locked lock of
about 145 entries, one Dockerfile stage, registration in five harness files,
plan entries per the owner's choice, test additions in four files, and a
born-canonical capsule of about 40 claims. The closure brings pandas, pyarrow,
NumPy, litellm and huggingface_hub into the toolbox image; measure the growth at
build time. One focused change plus two reviews; qualification and replay checks
are separate work.

No execution or automation is scheduled by this checklist.
