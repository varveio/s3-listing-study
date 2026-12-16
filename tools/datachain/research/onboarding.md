# Continuing DataChain onboarding

**Research ready; not runnable or qualified.** This checklist schedules no work
and authorizes no build, subject execution or benchmark. It is the file map a
later, separately authorized change would follow to turn DataChain 0.63.4 into a
runnable capsule, checked against `main` at `666ec62` on 2026-12-16.

The subject, its mechanism and its risks are in the [source report](report.md):
release 0.63.4, commit `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257`, wheel sha256
`301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995`. A newer
release needs its own read before it replaces this one.

## Product decisions to make first

**Which invocation is the listing.** DataChain has no listing CLI: `datachain ls`
prints one level from the catalog. The subject is a Python call, so the capsule
needs a small launcher script that the command adapter runs as its executable.

| Proposed mode | Call | Product | Fields | Why |
| --- | --- | --- | --- | --- |
| `list-storage-tsv` (base) | `dc.list_storage(uri, versions=False, anon=<not signed>, client_config=cfg)`, iterated page by page and written to stdout | `text` | key, size, etag, mtime | Database-free streaming listing of current objects: the product other text listers produce. `versions=False` keeps it to `ListObjectsV2` |
| `read-storage-tsv` (optional, separate arm) | `dc.read_storage(uri, update=True, versions=False, anon=..., client_config=cfg)`, then the snapshot's `file` rows written to stdout | `text`, but timed over listing + SQLite snapshot + read-back | key, size, etag, mtime | Upstream's own timings use this path. It is a different product and must never be pooled with, or ranked against, the base mode |

Not proposed: the default `versions=True` (adds `GetBucketVersioning` and, on a
once-versioned bucket, a version listing; the replay server serves neither) and
`versions="all"`. A default-settings arm on live S3 would be a separate, disclosed
decision.

**Fixed invocation rules for both modes.**

- `anon` is always explicit: `True` for an unsigned case, `False` for a signed one.
  `None` would auto-select anonymous access when no credentials are found
  ([report](report.md#credentials-and-anonymous-access)).
- `DATACHAIN_DIR` points at a fresh per-attempt directory, so no catalog,
  snapshot or ancestor `.datachain` is shared between attempts;
  `DATACHAIN_NO_ANALYTICS=1`.
- The URI ends in `/`. The adapter refuses a target prefix that does not end in
  `/` until a glob spelling with the same population as a literal S3 prefix has
  been qualified ([report](report.md#which-requests-it-sends-on-s3)).
- `client_config` carries `region_name` from the request, and for a non-empty
  `endpoint_url` also that endpoint and path-style addressing
  (`config_kwargs={"s3": {"addressing_style": "path"}}`). An empty endpoint
  leaves both argv and environment unchanged.
- No `AWS_RETRY_MODE` or `AWS_MAX_ATTEMPTS`, so DataChain's own retry defaults
  apply.

**Tuning surface.** There is no range-count or page-size knob: the range slots
follow the CPU count (16 on one CPU, 64 with `min(8, CPUs)` child processes). The
S3 connection pool (`config_kwargs` `max_pool_connections`, default 64) is
settable but can only narrow that width
([report](report.md#parallel-key-range-listing)). Propose no `concurrency` axis,
leave the pool at its default, record the visible CPU count as a run fact, and expose one
`CONFIG_KEYS` entry, `range_listing` (default on), rendered as
`DATACHAIN_RANGE_LISTING=0` for a single-chain control arm.

**Five-field normalisation.** The launcher writes
`key<TAB>size<TAB>etag<TAB>mtime<TAB>-` per row: the key as UTF-8 bytes of
`FileRow.path`, size as an integer, the ETag as DataChain already strips it, mtime
as `last_modified` in UTC to whole seconds with a `Z`, and `-` for storage class,
which DataChain does not expose. A key containing TAB, LF or CR makes the launcher
exit non-zero rather than write a record the contract cannot frame
(`benchmark/src/benchmark/runtime/contract.py`). `normalize.py` then parses and
re-emits through the shared contract and owns bounded counting.

**Expected population.** DataChain does not emit keys ending in `/` or starting
with `/` ([report](report.md#what-it-drops)). Before qualification, decide whether
the verifier treats those keys as a declared exclusion or as a failure, and say
which in the capsule.

## Files a later change creates or edits

Follow the [onboarding sequence](../../../docs/operating/tool-onboarding.md),
[capsule authoring procedure](../../../docs/operating/capsule-authoring.md),
[directory and build contract](../../../docs/operating/tool-structure.md) and
[capsule contract](../../../benchmark/docs/capsule-contract.md).

| Surface | Work |
| --- | --- |
| `tools/datachain/data/claims.json`, `data/tool.json` | Born-canonical ledger and identity built from the report's anchors; no migration stratum. Source claims stay `supported` or `unverified` until receipts exist |
| `tools/datachain/docs/mechanism.md`, `docs/running.md`, `README.md` | Replace this candidate page with the capsule pages once the contracts exist; keep `research/report.md` as the derivation record and add a `research/README.md` router |
| `tools/datachain/build/datachain-list.py` (new) | The launcher: argument parsing for URI, mode, signing, endpoint and region; the two calls above; streaming output; exit codes for refusal and failure |
| `tools/datachain/build/requirements.txt` (new) | Hash-locked closure for CPython 3.11 on x86-64 Linux. Upstream has no lockfile; the 2026-12-16 resolution was 145 packages (s3fs 2026.9.0, aiobotocore 3.10.0, botocore 1.43.117, fsspec 2026.9.0). Install with `--require-hashes --no-deps` as the s4cmd recipe does |
| `tools/datachain/build/Dockerfile`, `build/image.json` | Venv under `/opt/datachain-venv` from the shared runtime base (Debian `python3` 3.11.2), launcher at `/usr/local/bin/datachain-list`; `executable` is that absolute path. The artifact is the PyPI wheel, sha256 above |
| `tools/datachain/adapter/command.py` | `TOOL`, `EXECUTABLES`, `MODES` as in the table, `SUPPORTS_UNSIGNED = True`, `SUPPORTS_SIGNED = True`, `CONFIG_KEYS = {"range_listing"}`, `FUNCTIONAL_ENV` for analytics, `build_env` for `DATACHAIN_DIR` and the range switch, `build_command` refusing a non-`/` prefix |
| `tools/datachain/adapter/normalize.py` | Contract parse and re-emit; reject malformed rows |
| `benchmark/build/Dockerfile`, `benchmark/build/Dockerfile.dockerignore` | A `datachain_install` stage and the copies of its venv and launcher into the toolbox; admit the build inputs to the context |
| `benchmark/src/benchmark/build_image.py` | `TOOL_STAGES["datachain"]` and `SUPPORT_INPUTS["datachain"]` naming the lock file and launcher |
| `benchmark/src/benchmark/contract.py` | Add `datachain` to `TOOLBOX_TOOLS` only when the stage, adapter and capsule all exist; CI then validates the capsule |
| `benchmark/plans/tools.yaml` | `default_modes: datachain: list-storage-tsv`; an `exclude` entry if the owner wants it out of existing campaigns until qualified |
| `benchmark/tests/test_command_adapters.py`, `benchmark/tests/test_adapters.py` | Add to both tool rosters (`TOOLS`, `PORTED`) with expected argv per mode, signed and unsigned, empty and replay endpoint, refused prefix, unframeable key, and the range-listing switch |
| `benchmark/tests/test_build_image.py`, `benchmark/tests/test_plan.py` | Registration and default-mode coverage, without weakening existing guards |
| `tools/README.md` | Move the row from Research candidates to the roster under its listing strategy |

Every launcher or lock change alters build-input hashing; every adapter change
alters the adapter digest. Build from a clean committed revision; never hand-edit
digests.

## Gates, in order

1. **Static review.** The verification loop in
   [capsule-authoring.md](../../../docs/operating/capsule-authoring.md#the-verification-loop):
   capsule validation, links, source anchors against a `0.63.4` checkout with none
   skipped, both adapter test files, `build_image.py --help`. Then an independent
   review by a different reviewer, then the owner's PR review.
2. **Container qualification (separately authorized).** On the digest-bound
   toolbox: launcher `--help`, `import datachain` version, and small fixtures with
   known keys through the real command and normalizer, signed and unsigned. Check
   that child processes start, exit with the parent and are inside the measured
   cgroup; that `DATACHAIN_DIR` holds nothing after `list-storage-tsv`; that both
   modes return the same key set; and the dropped-key population against a fixture
   that contains folder markers, leading-slash and `//` keys.
3. **Replay compatibility.** On the replay endpoint, confirm the server answers
   every request shape DataChain sends: ordinary pages, the folder-cut
   `delimiter=/` request after the first page, `max-keys=1` warm-ups and seam
   probes, `start-after` with `prefix` (including a whole key used as the prefix), and path-style addressing. These shapes are
   priced differently by the replay model ([instrument](../../../docs/instrument.md));
   record the mix. Refuse the mode on replay if any shape fails rather than letting
   it fall back.
4. **Benchmark readiness.** Per [running](../../../benchmark/docs/running.md),
   [testing](../../../benchmark/docs/testing.md) and
   [publishing](../../../benchmark/docs/publishing.md): matched resources, visible
   CPUs (they set DataChain's width), fixture identity, output scope and timing
   boundary declared before any run. Interpreter start-up and `import datachain`
   are inside the timed boundary and should be stated.

## Size estimate

Inferred from the surfaces above: about 300 lines of launcher and adapter code,
a hash-locked lock file of roughly 145 entries, a Dockerfile stage, registration
in five harness files, test additions in four, and a born-canonical capsule of
roughly 40 claims. The closure brings pandas, pyarrow, NumPy, litellm and
huggingface_hub into the toolbox image, which will grow it noticeably; measure
that at build time. One focused change plus review; qualification and replay
checks are separate work.

No execution or automation is scheduled by this checklist.
