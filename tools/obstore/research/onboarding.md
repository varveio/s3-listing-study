# Continuing obstore onboarding

**Research ready; not runnable or qualified.** This checklist schedules no work
and authorizes no installation, build, subject execution or benchmark. It is a
file map for the later runnable-capsule step, checked against `main` at
`666ec62` on 2026-12-16. Recheck every path and symbol named here before
starting; a moved `main` invalidates line-level assumptions.

The subject facts it relies on are in the [source report](report.md): obstore
**0.12.1** (`py-v0.12.1`, `117240db630f181da49bc5297bb23ef3dece2b2b`), Rust
`object_store` **0.14.2**, and the official cp311-abi3 wheel checksum. A newer
obstore release, or an obstore release that adopts `object_store` 0.14.3, is a
new subject and needs its own read first.

## Decisions already made

- **Base product:** public `obstore.list()` streamed with synchronous
  iteration, over an **unprefixed** `S3Store`, current objects only, every row
  written as it arrives. Fields: key, size, ETag (nullable), modification time.
  Storage class is not parsed by the dependency, and `version` is always null
  on this path. There is no all-versions mode to offer.
- **Optional arms are separate modes,** never a variant of the base: an Arrow
  arm (`return_arrow=True`, with its own pinned `arro3-core`) and a
  materializing `collect()` arm. Both are optional and need owner approval.
- **Key identity:** returned keys pass through `Path::parse`. A key with an
  empty interior segment, a `.`/`..` segment or a control character fails its
  whole page and ends the listing. Leading and trailing slashes are stripped
  silently. Never discard, rewrite or "repair" keys, and never label a partial
  listing successful.
- **Ownership:** modes, fields, axes and config
  keys belong in the adapter. Default-mode and exclusion policy belongs in
  `benchmark/plans/tools.yaml`. Existing campaign populations must be preserved.

## Proposed adapter modes and invocations

obstore is a library, so the capsule ships a small **launcher**,
`tools/obstore/build/obstore_list.py`. It is copied into the image at
`/opt/obstore/obstore_list.py` and run by the capsule's own virtual
environment. The launcher is study-authored code inside the timed boundary: it
is reviewed like adapter code and disclosed wherever a result appears. Proposed
executable and argv, to be fixed in `adapter/command.py`:

```text
/opt/obstore-venv/bin/python -I /opt/obstore/obstore_list.py \
    --mode stream --bucket BUCKET --region REGION [--prefix PREFIX] \
    [--endpoint URL] (--unsigned | --signed) --chunk-size N
```

The launcher builds
`S3Store(bucket, region=…, skip_signature=<unsigned>, virtual_hosted_style_request=False[, endpoint=URL][, client_options={"allow_http": True} for http URLs])`.
It calls `obstore.list(store, prefix or None, chunk_size=N)` and writes one JSON
object per row to stdout (`path`, `size`, `e_tag`, `last_modified` in ISO
form, `ensure_ascii=True`). Any exception goes to stderr and exits non-zero. It
never catches an exception and keeps iterating, because the fused stream would
then look exhausted.

| Mode | Call | Product / fields | Status |
| --- | --- | --- | --- |
| `stream-jsonl` | `list(...)`, sync iteration | `text`, stdout; key, size, etag, mtime | Proposed default |
| `stream-arrow-jsonl` | `list(..., return_arrow=True)`, rows from Arrow columns | same | Optional; pins `arro3-core` |
| `collect-jsonl` | `list(...).collect()` then write | same; materializing | Optional; same memory budget as other materializing products |

- **Prefix rule:** obstore prefixes are path segments, while
  `CommandRequest.prefix` is a literal S3 prefix. An empty prefix is passed as
  none. A non-empty prefix is accepted only if it ends in `/` and, with exactly
  that one final slash removed, is non-empty and survives `Path::parse`
  unchanged. Pass that stripped form. Refuse every other non-empty prefix with
  `CommandAdapterError`. The rule rejects `foo` (not segment-terminated), `/`
  (would become a whole-bucket listing), `/foo/` (the leading slash is
  stripped) and `foo//` (the trailing slash is stripped), as well as anything
  with an empty, `.` or `..` segment or a control character.
- **Endpoint:** a non-empty `endpoint_url` is rendered explicitly, path-style,
  with `allow_http` only for `http:` URLs. Empty leaves argv byte-identical.
- **Signing:** `SUPPORTS_UNSIGNED = True` via `skip_signature=True`. Signed
  runs take the harness credential from `AWS_*` environment variables, which
  `S3Store` reads through `from_env`. The adapter never puts a secret in argv.
  Do not offer `request_payer` with unsigned runs; it is ineffective there.
- **Axes and config:** there is no concurrency knob, so the `concurrency` axis
  is absent, not `Inert`. `CONFIG_KEYS = frozenset({"chunk_size"})`, since
  `load_command_adapter` requires a `frozenset[str]`. `chunk_size` is not one of
  `RESERVED_AXES` (`concurrency`, `heap_percent`, `segments`), so `Mode.axes`
  cannot declare it and `Default(...)` cannot record it. Instead, follow s7cmd's
  `parallel_depth` pattern. `build_command` reads
  `request.config.get("chunk_size", 50)` (upstream default, source@117240d),
  validates it as a positive int, and always renders `--chunk-size N`
  explicitly, so the recorded exact command carries the value. The provenance
  goes in a module docstring. The cost: an omitted key and an explicit `50`
  produce different config blobs. Reserving a new axis name instead is an
  owner decision, not part of this step. Retry and timeout settings stay at
  upstream defaults unless the owner approves an explored knob.

## Five-field normalization (`adapter/normalize.py`)

Contract v2 is `key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class`
(`benchmark/src/benchmark/runtime/contract.py`), always emitted through
`emit`.

| Field | From | Rule |
| --- | --- | --- |
| key | `path` | `path.encode("utf-8")`; the contract rejects TAB, LF and CR |
| size | `size` | Decimal digits |
| etag | `e_tag` | Strip one pair of surrounding double quotes; null becomes `-` |
| mtime | `last_modified` | UTC, truncated to `YYYY-MM-DDTHH:MM:SSZ` as the aws-cli normalizer does |
| storage_class | none | Always `-` |

Document a **lossy-key caveat** in the normalizer docstring, as s4cmd does. Keys
with a leading or trailing `/` reach the normalizer already rewritten by the
tool, and keys that fail parsing never reach it. Fidelity for those cases is
the tool's limit, not the adapter's. Round-trip each mode against real output
during qualification, not only against synthetic fixtures.

## Pinned artifact and dependency closure

- `tools/obstore/build/requirements.txt`, hash-locked and installed with
  `--require-hashes --no-deps`: the official
  `obstore-0.12.1-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`
  (sha256 `d31b255aec88d37636d374a651f5efc684c89716ab64dea6ac89d75801933af2`),
  and `typing-extensions`, required because the toolbox Python is 3.11.
  Add `arro3-core` only for the Arrow arm. Pin exact versions and hashes when
  the step runs; none are fixed here.
- Install into its own `/opt/obstore-venv`, not the worker's system Python, so
  the subject closure cannot perturb `requirements-worker.txt`.
- `data/tool.json` and `build/image.json` record the wheel as `tool_artifact`.
  **Decision needed:** `benchmark/src/benchmark/runtime/build_selection.py`
  accepts only the kinds `container-image`, `release-archive`,
  `release-binary`, `npm-package` and `source-archive`. A wheel needs either a
  new kind (for example `python-wheel`, with tests) or an owner-approved mapping
  onto an existing one.
- After the image is built, qualification should assert
  `obstore._obstore._object_store_version == "0.14.2"` inside the container,
  the same constant the report read from the local wheel.

## Files and registration points on `main`

The procedure is owned by the
[onboarding sequence](../../../docs/operating/tool-onboarding.md), the
[capsule authoring procedure](../../../docs/operating/capsule-authoring.md) and
the [directory/build contract](../../../docs/operating/tool-structure.md); this
table only names where obstore lands.

| Surface | Work |
| --- | --- |
| `tools/obstore/README.md` | Replace the candidate page with the capsule README and its required H2 set (`src/s3_listing_study/repo/capsule.py` `REQUIRED_H2`) only when the capsule exists. |
| `tools/obstore/data/tool.json`, `data/claims.json` | Born-canonical: no migration stratum, so do not add `obstore` to `MIGRATED_TOOLS`. Source-only claims stay unverified as appropriate. Once `claims.json` exists, every `REQUIRED_FILES` entry must exist too, so land them together. |
| `tools/obstore/docs/mechanism.md`, `docs/running.md` | Required capsule docs; carry the report's anchors over as ledger evidence. |
| `tools/obstore/adapter/command.py`, `adapter/normalize.py` | Modes, fields, axes, `CONFIG_KEYS`, `SUPPORTS_UNSIGNED`, executables, refusal rules and the normalizer above. |
| `tools/obstore/build/Dockerfile`, `build/image.json`, `build/requirements.txt`, `build/obstore_list.py` | Capsule recipe, registration, closure and launcher. Keep the capsule recipe and the shared stage consistent. |
| `benchmark/build/Dockerfile` | Add an `obstore_install` stage `FROM runtime_base` (venv, hash-locked install, launcher copy). In `toolbox`, add `COPY --from=obstore_install` for `/opt/obstore-venv/` and `/opt/obstore/`. Add a `# slice: obstore` marker for any per-tool line. |
| `benchmark/build/Dockerfile.dockerignore` | Allow `tools/obstore/build/`, `requirements.txt` and `obstore_list.py`. |
| `benchmark/src/benchmark/build_image.py` | `TOOL_STAGES["obstore"] = "obstore_install"`; `SUPPORT_INPUTS["obstore"]` names the requirements file and the launcher, so both are build-input hashed. |
| `benchmark/src/benchmark/contract.py` | Add `"obstore"` to `TOOLBOX_TOOLS`. `build_image.py` requires the set to equal `TOOL_STAGES`. Land it together with the `tools.yaml` exclusion below. |
| `benchmark/plans/tools.yaml` | `default_modes: obstore: stream-jsonl`, which `test_every_default_mode_is_one_its_adapter_implements` checks against the adapter. Also add a shared `exclude` entry with a reason. `load_campaign_plan` runs `check_roster` against `TOOLBOX_TOOLS`, so the shared exclusion keeps every committed plan valid with unchanged populations and digests. Because `_reject_overlap` forbids a plan that both runs and excludes a tool, no plan can run obstore until the owner lifts that exclusion. Lifting it is the admission decision. |
| `benchmark/tests/test_command_adapters.py` | Add to `TOOLS`, the per-tool argv builder table, the executable table and the mode expectations. Test prefix refusal, endpoint rendering, unsigned and signed argv, and the empty-endpoint byte identity. |
| `benchmark/tests/test_adapters.py` | Add to the roster and mode sets. Add field-order samples covering null ETag, quoted ETag, fractional mtime, UTF-8 keys and unframeable-key rejection. |
| `benchmark/tests/test_build_image.py`, `test_plan.py`, `benchmark/tests/adapters/equivalence.py` | Registration and roster checks. Do not weaken historical campaign guards. |
| `tools/README.md` | Move the row from "Research candidates" into the strategy tables (serial pagination) only once runnable and owner-approved. |

The consolidated toolbox is the execution artifact, not a separate obstore
parent image. Build only from a clean committed revision, as `build_image.py`
requires. Never hand-edit image digests or attest a dirty tree.

## Gates, in order

1. **Static checks and review.**
   `uv run s3-listing-study validate-capsule --tool obstore` (no
   `--migration-base`), `check-links`, and
   `check-source-anchors --tool obstore --require-checked` with `--source-root`
   checkouts at obstore `117240d` and `object_store` `279572e`, plus the
   `--markdown` pass, with no skipped anchors. Then `uv run pytest`,
   `uv run ruff check` and `uv run python benchmark/src/benchmark/build_image.py --help`.
   Independent review as step 4 of
   [`tool-onboarding.md`](../../../docs/operating/tool-onboarding.md)
   prescribes precedes the owner's squash-merged `tools/` PR.
2. **Separately authorized container qualification.** Use a digest-bound
   toolbox. Check the package import and the `_object_store_version`
   assertion. Run small, independently known fixtures through the real command
   and normalizer. Keep errors and partial products. Compare exact keys and
   metadata. Give each report risk an explicit outcome: slash-edge identity,
   bad-key page loss, exception followed by clean exhaustion, token-only
   termination, `GenericError` mapping, anonymous and signed access, and
   replay-endpoint (`allow_http`, path-style) compatibility. Do not execute the
   subject on the host.
3. **Benchmark readiness.** Follow
   [running](../../../benchmark/docs/running.md),
   [testing](../../../benchmark/docs/testing.md) and
   [publishing](../../../benchmark/docs/publishing.md). Declare matched
   resources, CPU visibility, `chunk_size` and any explored knobs, fixture
   identity, output scope and timing boundary before runs. Qualification is not
   comparative evidence, and nothing here adds rows to the diagnostic release.

**Estimated size:** comparable to the s4cmd capsule. That is a launcher of
about 100 lines, an adapter and normalizer of a few hundred, a hash-locked
two-wheel closure, about 15 lines of shared-build changes, roster and test
updates in five test files, plus the ledger and docs. The `tool_artifact` kind
decision is the only harness-code change beyond rosters.

No execution or automation is scheduled by this checklist.
