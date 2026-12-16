# Continuing disky onboarding

**Research ready; not runnable or qualified.** This checklist schedules no
work. It authorizes no build, no subject execution and no benchmark. It gives
the runnable-capsule step a concrete starting point once those actions are
authorized. The mechanism, the anchors and the risks are in the
[source report](report.md). Registration points were checked against `main`
at `666ec62`.

## Subject

- **Proposed subject:** `disk-tree bulk-list -a` (adaptive mode) at `cloud`
  commit `1e0b516a57c1eeac994ab158c1634f990333170f`, 2026-12-15. The planned
  mode is not proposed. It is the prefix-discovery family, already covered by
  rclone and s7cmd.
- **No release exists.** A commit pin is therefore an exception to the
  released-version rule the current release follows. It would be disclosed the
  way the release discloses Swath's `0.2.5-SNAPSHOT` rows.
  - Accepting that exception is the owner's call.
  - Before the capsule step, check `cloud` and upstream's tags again. A newer
    commit needs its own read of `bulk_adaptive.py`, `bulk_s3.py`, `bulk.py`,
    `cli/bulk_list.py`, `listing.py`, `pyproject.toml` and `uv.lock`. The
    two listing modules, `bulk_adaptive.py` and `bulk_s3.py`, were unchanged
    from 2026-10-22 to the pin.
- **Comparison with Swath.** Keep the conflict-of-interest disclosure from the
  report wherever a disky result appears next to Swath's. disky's repository
  does not mention Swath.

## Owner decision: the HEAD on every range start

This is the one real obstacle. It is presented here without a choice.

**What the source does.**

- Every range whose start is not the keyspace origin begins with `HeadObject`
  on that start key, then lists with `StartAfter`.
- Any HEAD answer other than 200, `404` or `NoSuchKey` fails the range. The run
  then exits non-zero with no `_SUCCESS.json`.
- Splitting is what creates those ranges. A prefixed scope also starts with
  one, at `P/`. See the report: "The inclusive start on S3 costs a HEAD per
  range".

**(i) On the replay server.**

- The server serves path-style `ListObjectsV2` only, with no `GetObject`
  ([instrument](../../../docs/instrument.md)).
- The study's endpoint-compatibility pilot recorded `405 Method Not Allowed`
  for `HEAD /bucket`
  ([receipt](../../../benchmark/pilots/replay-endpoint-compat/RECEIPT.md)).
- Swath v0.6.0's replay documentation documents a `405 MethodNotAllowed`
  answer to any method but GET
  [SRC docs/internals/swath-replay.md:192 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/docs/internals/swath-replay.md#L192).
- Nobody has probed `HEAD /bucket/key` against the replay server.

On that evidence, the first split's HEAD is expected to be refused, and the
run to fail.

The only configuration that issues no HEAD is a whole-bucket run at
`-P 1 -w 1`. Its single thread is never idle, so it never splits. It
exercises disky's serial path, not the mechanism of interest.

**(ii) On live S3.**

- AWS documents that `HeadObject` needs `s3:GetObject`. The study's signed
  stratum uses a credential that [`tools/README.md`](../../README.md)
  describes as list-only.
- So the credential needs `s3:GetObject` as well as `s3:ListBucket`. Without
  it, the first HEAD is answered 403 and the run fails.

**Options and what each costs.**

| Option | What it takes | Cost |
| --- | --- | --- |
| **(a) The replay instrument answers HeadObject.** It serves `HEAD /bucket/key` from the fixture: 200 with size, ETag and `Last-Modified` for a fixture key, 404 otherwise. | A change to `swath-replay`, which lives in the Swath repository that Varve maintains. HEAD becomes a fourth request shape, with its own deadline and overrun counters. | An instrument change, which must be qualified on its own first: the released tools, old server against new, one variable at a time, before any disky row. No fixture capture recorded a HEAD round trip, so the HEAD deadline needs a new derivation before it can be declared. It is a change to a Varve-maintained instrument made for a candidate's request shape, and has to be disclosed as such. In return, disky runs unmodified on the same fixtures as the other subjects. |
| **(b) disky runs on live S3 only.** | A credential, or an added policy statement, granting `s3:GetObject` on the fixture buckets, in addition to `s3:ListBucket`. | Live-S3 rows are not comparable to replay rows: they carry S3's latency variance and throttling, and the HEADs are billed requests. Billion-scale runs need their own authorization. disky stays absent from every replay comparison. In return, there is no instrument change and the subject is unmodified. |
| **(c) A disclosed study patch.** | A capsule-owned source change that keeps the inclusive start exact without HEAD. For example, `ListObjectsV2` with `prefix=start` and `max-keys=1`, which the replay classifies and prices as a `pivot_probe`. | The subject is no longer what disky's users run, and every row carries the patch. Comparable setup effort is strained, since no other subject is modified. A simpler patch that reads `405` as "absent" would lose any real key equal to a split key, so it is unsafe. The patch itself needs review as source. |

Each option leaves the other choices below unchanged. With (b), the replay
registration would exclude disky. With (a) or (c), the `adaptive` mode runs on
replay.

## Adapter: proposed modes and invocations

Write `tools/disky/adapter/command.py` against `benchmark.runtime.command_adapter`:

- `TOOL = "disky"`.
- `EXECUTABLES = (Executable("disk-tree", ("/opt/disky-venv/bin/disk-tree",)),)`.
  The console script is a `/bin/sh` trampoline that names its environment's
  interpreter by absolute path. The build must therefore put that interpreter
  at the same path in the toolbox (see the build section).
- `SUPPORTS_UNSIGNED = False`. There is no anonymous mode; every case signs
  with the plan's `auth_role`, as s3p, s3kor and ps3 do today.
- `CONFIG_KEYS = ("threads",)` for `-w`, with a default of 3 from `--help`.
- `FUNCTIONAL_ENV = {"AWS_EC2_METADATA_DISABLED": "true"}`.
- `build_env` adds `DT_S3_ADDRESSING_STYLE=path` when `endpoint_url` is set,
  because the replay is path-style.

| Mode | argv after the executable | Manifest |
| --- | --- | --- |
| `adaptive` | `bulk-list -a s3://{bucket} -o {sink_dir}/listing -x error -P {concurrency} -w {threads} -r {region}`, plus `-E {endpoint_url}` when set | `product="parquet"` (never `parquet-sorted`: the shards are only piecewise sorted). `product_channel="dataset"`. `fields=("key", "size", "etag", "mtime")`. `concurrency` is `Stated`, with no default recorded. |
| `serial` | the same with `-P 1 -w 1` | Same product and fields. `purpose_ceiling="diagnostic"`. `concurrency` is `Fixed(1)`. This is the only arm the replay can serve before the decision above, and it shows disky's serial path only. |

Rules the builder must enforce:

- **Always pass `-P`.** The default, `os.cpu_count()`, counts the host's
  processors and not the container's quota, so a silent default would spawn
  host-many interpreters. That is why `concurrency` is `Stated`, not a
  `Default`. Deciding whether `concurrency` maps to `-P` (upstream's advice:
  scale processes with cores) or to the product `-P × -w` is part of the
  capsule review. Whichever is chosen, the other knob is explored under the
  comparable-setup-effort rule and disclosed.
- **Pass `-x error` into a fresh sink.** Never pass `reuse`: it can exit 0
  without listing.
- **Prefixes.** Refuse a prefix that does not end in `/`. disky makes every
  prefix a folder (`P/`), so a literal string prefix cannot be represented.
  Note that a prefixed run issues one HEAD even in `serial`. Today's plans
  carry no prefix.

## Normalization: the five fields

Write `tools/disky/adapter/normalize.py`, modelled on Swath's Parquet path
(`PARQUET_QUERY` in [`../../swath/adapter/normalize.py`](../../swath/adapter/normalize.py)):

- **The product** is the directory `{sink_dir}/listing/`, holding
  `shard-*.parquet` and `_SUCCESS.json`.
- **A product without `_SUCCESS.json` is refused, never counted.** A failed run
  leaves shards without one, and so does a run whose duplicate check fired.
- **Native row count:** `_SUCCESS.json.objects`, checked against
  `count(*)` over the shards.
- **The query:**
  `SELECT name, CAST(size_bytes AS VARCHAR), trim(version, '"'), strftime(created AT TIME ZONE 'UTC', '%Y-%m-%dT%H:%M:%SZ'), NULL FROM read_parquet('<dir>/shard-*.parquet')`.
  Derive the exact column types from real output before freezing it.
  - **etag:** S3 returns the ETag quoted, and the contract refuses quotes.
  - **mtime:** truncated to the second.
  - **key:** `name` is UTF-8 text. Keys holding TAB, LF or CR are refused at
    the contract boundary, as in every adapter.
- **The storage class is lossy against the five-field contract.**
  `storage_class_id` is 1 for `STANDARD` and 0 for every other S3 class.
  It is also 0 when the class is absent: a boundary row built from a HEAD on a
  STANDARD object, or a service that omits the element. Proposed: declare four
  fields and emit `-` for `storage_class`. Emitting `STANDARD` for 1 and `-`
  for 0 would expose the field on some rows of a bucket and not others, which
  is half a field. The capsule review decides.

## Pinned artifact, dependency closure and build stage

- **Artifact.** There is no release artifact, so build from the pinned commit
  in an isolated `disky_install` stage of
  [`benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile).
  - Fetch the source either by commit (a `git` checkout of `1e0b516a5…`, whose
    tree is content-addressed), or as a GitHub archive pinned with
    `ADD --checksum=sha256:…`.
  - Be aware that GitHub does not promise byte-stable archives. Record the
    choice in `build/image.json` `tool_artifact`. s4cmd's `source-archive`
    entry shows the field shape.
- **Closure.** Inside the stage, run
  `uv sync --frozen --extra s3 --no-dev --no-editable` with
  `UV_PROJECT_ENVIRONMENT=/opt/disky-venv`:
  - `--frozen` takes upstream's `uv.lock` exactly;
  - `--extra s3` adds boto3 and s3fs;
  - `--no-dev` drops the `dev` group, which `uv sync` otherwise installs;
  - `--no-editable` makes the environment self-contained.

  On a workstation, this installed 39 distributions, among them `disk-tree`
  0.1.0, boto3/botocore 1.43.75, s3fs 2026.9.0, pandas 3.0.6, pyarrow 26.0.1
  and duckdb 1.5.6, and no `dt-cloud` and no pytest. Pin `uv` itself by
  checksum or by image digest.
- **Python.** `uv.lock` requires Python 3.12 or later, because the workspace
  includes `cloud/`. The toolbox's `runtime_base` installs Debian 12's 3.11.2.
  - The stage needs its own checksum-pinned 3.12+ interpreter, for example a
    uv-managed standalone build.
  - It must be copied into the toolbox at the path the environment's
    trampoline names.
  - Re-locking for 3.11 would replace upstream's closure, so it is not an
    option.
- **Launcher.** No wrapper is needed if `/opt/disky-venv/bin/disk-tree` is
  copied whole. If one is added, it goes in a `# slice: disky` instruction like
  s3p's and s4cmd's.

## Registration points in `benchmark/` (checked on `666ec62`)

| File | Change |
| --- | --- |
| `benchmark/build/Dockerfile` | `disky_install` stage; `COPY --from=disky_install` of the environment and the interpreter into `toolbox`; any launcher under `# slice: disky`. |
| `benchmark/build/Dockerfile.dockerignore` | Allow any capsule build inputs the stage copies. |
| `benchmark/src/benchmark/build_image.py` | `TOOL_STAGES["disky"] = "disky_install"`. `SUPPORT_INPUTS` only if the capsule adds files beside the pinned source, such as a launcher or a vendored lock. |
| `benchmark/src/benchmark/contract.py` | Add `"disky"` to `TOOLBOX_TOOLS` once the stage builds. |
| `benchmark/plans/tools.yaml` | `default_modes: {disky: adaptive}`. Add an `exclude` entry with its reason until the HEAD decision lands, so existing campaigns keep their populations. |
| `benchmark/tests/test_command_adapters.py` | Roster, executables, the modes map, and argv/endpoint cases for both modes, including the refused non-folder prefix and the always-present `-P`. |
| `benchmark/tests/test_adapters.py` | Roster and normalizer cases: quoted ETag, sub-second `created`, missing `_SUCCESS.json` refused, shards without a marker refused, empty-bucket shard. |
| `benchmark/tests/test_build_image.py`, `benchmark/tests/test_plan.py` | Stage list; `SIGNING["disky"] = (False, True)`. |
| `src/s3_listing_study/repo/capsule.py` | Nothing: disky is born canonical, so it stays out of `MIGRATED_TOOLS`. |
| `tools/README.md` | Move the row from "Research candidates" into "Speculative range splitting" only when the capsule is runnable. |

The capsule itself follows
[`tool-structure.md`](../../../docs/operating/tool-structure.md) and
[`capsule-authoring.md`](../../../docs/operating/capsule-authoring.md):
`data/claims.json` and `data/tool.json` first, then `docs/mechanism.md`,
`docs/running.md`, the adapter, `build/Dockerfile` and `build/image.json`, and
the runnable `README.md` last. Source claims stay `supported` and run claims
stay `unverified`; no receipt is invented.

## Gates, in order

1. **Static review.** Run `validate-capsule --tool disky`, `check-links`,
   `check-source-anchors` against the disky and Swath checkouts with no
   skipped anchors, both shared adapter suites, and
   `build_image.py --help`. Then an independent review by a different
   reviewer, then the owner's `tools/` PR review.
2. **Container qualification, separately authorized.**
   - In the built toolbox, capture `disk-tree bulk-list --help`.
   - Run `serial` on a small, independently known replay fixture and round-trip
     its product through the normalizer.
   - Then, under the chosen option, run `adaptive`, and record per run:
     - the HEAD count and its answers;
     - the final range count from `_SUCCESS.json`;
     - whether the endpoint accepts supplementary-plane split keys in
       `StartAfter` and HEAD;
     - folder markers and the prefix HEAD;
     - the empty-bucket shard;
     - the failure shape when HEAD is refused (non-zero exit, no marker,
       normalizer refusal);
     - peak memory including the closing DuckDB check.
   - Nothing runs on the host.
3. **Benchmark readiness.** Follow [running](../../../benchmark/docs/running.md),
   [testing](../../../benchmark/docs/testing.md) and
   [publishing](../../../benchmark/docs/publishing.md).
   - Declare `-P` and `-w` and how they were explored, the commit-pin
     exception and, under (a) or (c), the instrument or subject change.
   - Qualification is not comparative evidence. This entry adds no row to any
     release.

**Size estimate once the decision is made:**

- the capsule (ledger, docs, adapter, build stage, registration, tests):
  about two days of work;
- under (a), the instrument change and its qualification on top, as separate
  work in the Swath repository and the study.
