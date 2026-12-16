# Daft continuation checklist

**Research prepared; integration not implemented; runtime not qualified.**
Checked on 2026-12-16 against the study's `main` at `666ec62`. This checklist
makes a later, separately authorized implementation session concrete; it
schedules nothing and authorizes no installation into the toolbox, subject
execution, Docker build, benchmark or cloud resource. Mechanism claims and
their anchors are in the [source report](report.md); this page cites them
rather than repeating them.

## The subject to build

| Item | Value |
| --- | --- |
| Release | v0.7.26, commit `aad22b926e340b09449b4bcc61d95d9964473d31`, latest stable on 2026-12-16 |
| Artifact | `https://files.pythonhosted.org/packages/51/b3/b569a3806e64b23d1377adabb7520f0ee91f74cced28f3f244a29eac2cf9/daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl`, sha256 `c4e47f5c2bd4d24183c79bee2d8ce340bed0478c6095cd493325d476c02cb01c` |
| Listing dependencies inside the wheel | `aws-sdk-s3` 1.124.0, `aws-config` 1.8.14, `aws-smithy-runtime` 1.10.2 (wheel SBOM and tag lockfile agree) |
| Python closure | `daft` plus `pyarrow`, `tqdm`, `packaging`, `typing-extensions` (Python < 3.12). A dry `uv pip compile` on 2026-12-16 for CPython 3.11 / manylinux x86_64 with `--exclude-newer 2026-12-16` resolved `packaging` 26.4, `pyarrow` 25.0.1, `tqdm` 4.67.3, `typing-extensions` 4.16.0; re-resolve and hash-lock in the session, keeping only the hashes of the files actually installed. |
| Runtime | The toolbox `runtime_base` is Debian 12 with CPython 3.11.2, which satisfies `Requires-Python >=3.10` and the manylinux_2_24 tag. |

Not substitutes: v0.8.0-rc.1, `main`, the private `daft.daft.io_glob` binding,
the Ray runner, `collect()` or a preview. Each would be a separate identity.

## Product definition

This is the part that needs decisions before code.

**Mode `glob-jsonl` (the base arm).** A thin driver calls the public API and
drains it completely:

```python
import daft
from daft.io import IOConfig, S3Config

daft.set_runner_native()                     # before anything creates a runner
df = daft.from_glob_path(f"s3://{bucket}/{prefix}**", io_config=IOConfig(s3=S3Config(
    region_name=region, endpoint_url=endpoint or None, anonymous=not signed,
    key_id=..., access_key=..., session_token=...,   # signed only, read from the
    max_connections=concurrency, retry_mode=retry_mode)))  # credential env, explicit
with open(out, "w", encoding="utf-8") as sink:
    for row in df.iter_rows():               # results_buffer_size left unset: inert
        sink.write(json.dumps({"path": row["path"], "size": row["size"]}) + "\n")
```

The driver writes Daft's own rows, not the study contract, so normalization
stays in `normalize.py`. It must also refuse to start unless the runner it got
is native, exit nonzero on any exception so a partial file is not taken as a result,
and exit nonzero if a row's `path` does not start with `s3://{bucket}/` for the
requested bucket: only the driver is handed the target bucket (see the URI row
below).

| Decision | Proposal |
| --- | --- |
| Product | `text`; channel `file` (the driver writes `<sink_dir>/listing.jsonl`, so stray library output on stdout cannot corrupt it); `artifacts={"listing": "listing.jsonl"}`, `product_artifact="listing"`; compressed on upload by the `text` default |
| Fields | `("key", "size")`. `etag`, `mtime`, `storage_class` emit `-`: Daft drops them before Python sees a row. |
| URI → key | Every `path` must start with `s3://`; the bucket is everything up to the next `/`, the key is the remainder, encoded to UTF-8 bytes unchanged. Never parse it with Daft's or `urllib`'s URL rules: Daft's parser strips leading `/` from keys. The normalizer is not given the target bucket: the harness passes it mode, prefix, product and config only (`benchmark/src/benchmark/adapters.py` `_normalizer_command`; `benchmark/src/benchmark/verify.py` where it calls `normalize_to_path`). So the normalizer can refuse a file whose rows name more than one bucket, while the check against the requested bucket lives in the driver, unless a reviewed harness change passes the trusted bucket to normalization. |
| Null size | Proposed product requirement: refuse the row (normalizer error, not a `-`), because the mode declares `size`. The S3 API model marks `Size` optional and Daft keeps it optional, so a null is not by itself evidence of an upstream fault. Never manufacture a size. |
| Keys the contract cannot frame | TAB, LF or CR in a key is a `ContractViolation` from `benchmark.runtime.contract.emit`, as for every capsule. |
| Prefix | Accept an empty prefix or one ending in `/`; refuse any other, because `foo**` is not a recursive glob. Refuse a prefix containing glob syntax (`*?[]{}\`) rather than escaping it until escaping is qualified. |
| Marker filter | On the wildcard path Daft drops zero-byte `/` keys and the Spark/Databricks marker names, case-insensitively. The normalizer must not add or remove rows to hide this. Replay campaigns are row-count-only (`benchmark/src/benchmark/verify.py` docstring), so the plain fixture count is not the right expectation for Daft. The owner chooses before qualification: an owner-approved expected count per fixture, computed from the fixture listing with the declared filter and then tested, or fixtures known to hold no such objects. Whether Daft actually reaches that count is unverified: deduplication, traversal errors, dropped `NotFound`s and the cycle in the report can all move it. The excluded count is reported either way. |
| Duplicates | Daft deduplicates emitted paths in-process; the normalizer does not deduplicate, so any duplicate remains visible. |

An Arrow export (`to_arrow_iter()` written as Parquet) would be a separate,
later mode with product `parquet` and its own conversion cost. It is not part
of the first capsule.

**Axes and config.** `concurrency` is Daft's `max_connections`, which is *per
IO thread*: the effective request ceiling is that times `min(8, visible CPUs)`.
Declare it as `Ceiling(8, "source@aad22b9")` and say in the capsule that the
recorded number is per thread. `retry_mode` is a `CONFIG_KEYS` entry with
default `adaptive` (`source@aad22b9`), so a sweep can state `standard` given the
SDK limiter defect in the report. Page size and the fanout limit are not
reachable from the public API; record them as constants in the capsule's
docs, not as axes. `results_buffer_size` and `use_ssl` are not exposed.

**Signing.** `SUPPORTS_UNSIGNED = True` (`anonymous=True`, no provider).
`SUPPORTS_SIGNED = True` only if the driver reads the harness's credential
variables and passes them explicitly: `AWS_ACCESS_KEY_ID` and
`AWS_SECRET_ACCESS_KEY` are required (fail when either is absent) and
`AWS_SESSION_TOKEN` is optional, as `benchmark/src/benchmark/contract.py`
documents. Never leave `anonymous=False` with no keys: the SDK default-chain
probe then decides; a "not loaded" result is logged and the client proceeds
anonymously, and a provider timeout is retried for at most four attempts,
with a check after each attempt, before sleeping, that stops retrying once 45
seconds have elapsed; all of it inside the timed window.

**Endpoint.** `CommandRequest.endpoint_url` goes to `S3Config.endpoint_url`;
empty must leave argv and environment byte-identical, per the
[capsule contract](../../../benchmark/docs/capsule-contract.md#a-custom-endpoint-is-a-request-not-a-global-redirect).
A custom endpoint forces path-style addressing, which the replay server needs.

**Functional environment.** `DO_NOT_TRACK=1`, `SCARF_NO_ANALYTICS=true`,
`DAFT_ANALYTICS_ENABLED=0` (otherwise best-effort telemetry is attempted on
import and on each query), `DAFT_RUNNER=native`, and no `AWS_NEW_RETRIES_2026` or
`AWS_ENDPOINT_URL*`. Run the driver with `python -I` so the toolbox's
`PYTHONPATH=/opt/benchmark` and user site cannot reach the subject.

## Files to add or change

Paths are on today's `main`; none exists for Daft yet.

| Path | Change |
| --- | --- |
| `tools/daft/data/tool.json`, `data/claims.json` | Born-canonical: no migration stratum, so `daft` stays out of `MIGRATED_TOOLS` in `src/s3_listing_study/repo/capsule.py`. Claims are written first from the report; every one is `supported` or `unverified` until a receipt exists. `tool.json` needs at least one `evidence_roots` entry under `receipts/` (`schemas/tool.schema.json`). |
| `tools/daft/receipts/README.md` | Required: `receipts/` is a required capsule directory (`REQUIRED_DIRS` in `src/s3_listing_study/repo/capsule.py`), and Git does not track an empty one. The README states that no receipts exist yet. |
| `tools/daft/docs/mechanism.md`, `docs/running.md`, `README.md` | Derived from the ledger, in the order [capsule authoring](../../../docs/operating/capsule-authoring.md) gives. |
| `tools/daft/adapter/command.py` | `TOOL`, `EXECUTABLES`, `MODES` (`glob-jsonl` as above), `build_command`, `SUPPORTS_UNSIGNED`, `SUPPORTS_SIGNED`, `CONFIG_KEYS`, `FUNCTIONAL_ENV`. Argv: `["/opt/daft-venv/bin/python", "-I", "/opt/daft/daft_list.py", "--bucket", …, "--region", …, "--prefix", …, "--output", "<sink_dir>/listing.jsonl", "--max-connections", …, "--retry-mode", …]` plus `--endpoint-url` and `--signed` only when set. |
| `tools/daft/adapter/normalize.py` | JSONL to contract v2 with the mapping and refusals above; `count_rows` counts non-empty lines. |
| `tools/daft/adapter/fixtures/` | Synthetic JSONL with a leading-slash key, `a//b`, Unicode, a null size and rows naming two buckets, each with its expected result or refusal. The foreign-bucket case against the requested bucket is a driver test, since the normalizer never sees that bucket. |
| `tools/daft/build/Dockerfile`, `build/image.json`, `build/requirements.txt`, `build/daft_list.py` | The one-tool recipe; `image.json` with `executable` equal to the argv prefix above and `subject_workdir`; the hash-locked closure; the driver. Every file in `build/` except `image.json` feeds `tool_build_sha256` (`benchmark/src/benchmark/runtime/build_selection.py`, `load_registered_selection`). |
| `benchmark/src/benchmark/runtime/build_selection.py` | The artifact kinds are a closed set (`container-image`, `release-archive`, `release-binary`, `npm-package`, `source-archive`). Either record the wheel as `release-archive` (it is the zip release PyPI serves) or add a `python-wheel` kind; the second is a harness change with its own review. |
| `benchmark/build/Dockerfile` | A `daft_install` stage from `runtime_base`: `ADD --checksum=sha256:c4e4…` of the wheel URL (the checksum and locator must appear in the stage, as `validate_executed_sources` in `build_image.py` checks), a venv at `/opt/daft-venv`, `pip install --require-hashes --no-deps` of the wheel and the lock, and the driver copied to `/opt/daft/daft_list.py`. The `toolbox` stage copies `/opt/daft-venv/` and `/opt/daft/`; any extra `RUN` there carries `# slice: daft`. |
| `benchmark/build/Dockerfile.dockerignore` | Allow `tools/daft/build/`, `requirements.txt` and `daft_list.py`. |
| `benchmark/src/benchmark/build_image.py` | `TOOL_STAGES["daft"] = "daft_install"`; `SUPPORT_INPUTS["daft"] = ("tools/daft/build/requirements.txt", "tools/daft/build/daft_list.py")`, so the bytes the image executes reach the toolbox recipe identity. |
| `benchmark/src/benchmark/contract.py` | Add `daft` to `TOOLBOX_TOOLS`. The image's own metadata check refuses a roster that disagrees with the adapters present. |
| `benchmark/plans/tools.yaml` | `default_modes: daft: glob-jsonl`. Whether existing campaigns keep their populations is an **owner decision** with three options. A shared `exclude` entry keeps them unchanged but also blocks the ordinary qualification plan, because `Plan.load` merges shared exclusions into every plan and refuses a plan that both runs and excludes a tool (`benchmark/src/benchmark/plan.py`, `load` and `_reject_overlap`); today only s4cmd has an exception, in `benchmark/src/benchmark/campaign.py`. The alternatives are explicit exclusions in each existing campaign plan instead of a shared one, or a reviewed, narrowly scoped qualification exception like s4cmd's. |
| `benchmark/tests/test_command_adapters.py` (`TOOLS`, `EXPECTED`, `EXPECTED_MODES`), `benchmark/tests/test_adapters.py` (`PORTED`, `UNEXERCISED`) | Add `daft` and its expected argv; cover empty/signed/unsigned/endpoint argv, refused prefixes, and every normalizer refusal. Register `glob-jsonl` in `UNEXERCISED`, since no committed payload reaches it; add `FIXTURES[("daft", "glob-jsonl")]` (every declared non-dataset mode needs one, `test_every_declared_mode_has_a_fixture`) and `FIXED_PREFIXES["daft"]` (the argv prefix the compile test expects). |
| `benchmark/tests/adapters/equivalence.py` | `EXPECTED_PAYLOADS["daft"] = 0`; `corpus_shortfall` refuses a tool with no pinned count, so adding `daft` to `PORTED` without it fails `test_the_committed_payload_corpus_is_the_pinned_one`. |
| `benchmark/tests/test_build_image.py`, `test_build_selection.py`, `test_plan.py` | Keep the exact-roster, recipe-slice and default-mode checks true; never loosen one to pass. |
| `tools/README.md` | Move the row from Research candidates into "Prefix discovery" when the capsule lands. |
| Docs that count "eleven" tools (`benchmark/docs/capsule-contract.md`, `model.md`, `docs/operating/tool-structure.md`) | Update the counts and lists in the same change. |

Estimated size: about 20 files and 1,500 to 2,000 changed lines, most of them
the ledger, the docs and tests; the adapter, normalizer and driver together are
a few hundred lines. The `release-archive`-versus-new-kind choice and the
marker-count policy are the two decisions that can grow it.

## Checks before any qualification

```sh
git diff --check
uv run s3-listing-study validate-capsule --tool daft
uv run s3-listing-study check-links
uv run s3-listing-study check-source-anchors --tool daft --require-checked \
    --source-root Eventual-Inc/Daft=<checkout at aad22b9>
uv run s3-listing-study check-source-anchors --tool daft --markdown tools/daft/ --require-checked \
    --source-root <checkout at aad22b9> --source-root <checkout at a037380>
    # the research pages cite both tags; require zero skipped labels
uv run pytest -q benchmark/tests/test_command_adapters.py benchmark/tests/test_adapters.py \
    benchmark/tests/test_build_image.py benchmark/tests/test_build_selection.py benchmark/tests/test_plan.py
uv run python benchmark/src/benchmark/build_image.py --help
uv run ruff check
```

Static success says the integration is internally consistent. It does not say
the wheel imports, the runner is native, no object bodies are read, or the listing
is complete.

## Review

Independent review split by concern, per
[capsule authoring](../../../docs/operating/capsule-authoring.md#split-the-independent-review-by-concern):
evidence (`data/`), prose (`README.md`, `docs/`), adapter (argv against the real
`--help` of the driver, and the normalizer's refusals), machinery (the
`benchmark/` registration and any new artifact kind). Then the owner's PR
review; `tools/` changes are squash-merged.

## Qualification, separately authorized

Only after a separate authorization, through the ordinary
[toolbox build](../../../benchmark/src/benchmark/build_image.py) and the
[harness runbook](../../../benchmark/docs/running.md):

1. In the built image: the driver imports Daft 0.7.26, reports the native
   runner, and the venv's `daft` wheel hash matches the lock.
2. Content on a small known bucket or replay fixture: empty, shallow, deep,
   flat and bushy shapes; mixed-case markers; nonzero `/` keys; `a//b` and a
   leading-`/` key under a hard timeout with the request stream kept; Unicode.
   Record exclusions and any hang as results, and compare the count with the
   owner-approved expectation rather than assuming it.
3. Request shape: the mix of `ListObjectsV2` requests (themselves HTTP GETs)
   and HEAD probes, and that no `GetObject` or other object-body read is
   issued; keep telemetry traffic, if any, apart from S3 traffic in the trace.
   The replay server serves `ListObjectsV2` only, so an unexpected HEAD fails
   visibly there. Include a missing-bucket case: by source, if the first
   listing returns a modeled `NoSuchBucket`, Daft yields zero rows and warnings
   rather than an error, while other errors reaching the scan end it with an error.
4. Instrument interaction, to state before any replay comparison: replay prices
   every `delimiter=/` request at the structure deadline
   ([instrument](../../../docs/instrument.md#known-skews)), and Daft's walk sends
   `delimiter=/` on each page of a directory listing that has not fallen back
   to a flat listing, so its replay cost model differs from
   the flat-chain tools. The small-directory structure-probe defect recorded
   for 2026-09-scale-diagnostics would touch Daft directly.
5. Failed, partial and timed-out attempts stay in the data. Nothing here makes
   Daft a calibrated result or changes the published release.

The status steps are **research prepared → integration implemented and
statically checked → container and content qualification recorded**, each
advanced only by its own evidence.
