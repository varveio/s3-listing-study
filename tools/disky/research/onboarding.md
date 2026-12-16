# Continuing disky onboarding

**Research ready; not runnable or qualified.** This checklist schedules no
work. It authorizes no build, no subject execution and no benchmark. It gives
the runnable-capsule step a concrete starting point once those actions are
authorized. The mechanism, the anchors and the risks are in the
[source report](report.md). Registration points and harness contracts were
checked against `main` at `666ec62`.

## Subject

- **Proposed subject:** `disk-tree bulk-list -a` (adaptive mode) at `cloud`
  commit `1e0b516a57c1eeac994ab158c1634f990333170f`, 2026-12-15. The planned
  mode is not proposed. It belongs to the prefix-discovery family, which
  rclone and s7cmd already represent.
- **No release exists.** A commit pin is therefore an exception to the
  released-version rule the current release follows. It would be disclosed the
  way the release discloses Swath's `0.2.5-SNAPSHOT` rows.
  - Accepting that exception is the owner's call.
  - Before the capsule step, check `cloud` and upstream's tags again. A newer
    commit needs its own read of `bulk_adaptive.py`, `bulk_s3.py`, `bulk.py`,
    `cli/bulk_list.py`, `listing.py`, `pyproject.toml` and `uv.lock`. The
    two listing modules, `bulk_adaptive.py` and `bulk_s3.py`, were unchanged
    from 2026-10-22 to the pin.
- **Comparison with Swath.** Keep the conflict-of-interest disclosure and the
  scope from the report wherever a disky result appears next to Swath's.
  disky's repository does not mention Swath.

## Owner decision: the HEAD on non-empty range starts

This is the one real obstacle. It is presented here without a choice.

**What the source does.**

- A range whose start is not empty begins with `HeadObject` on that start key,
  then lists with `StartAfter`. Donated ranges, a prefixed run's seed range
  (`P/`) and warm seeds with a non-empty start all qualify.
- A HEAD answer other than 200, `404` or `NoSuchKey` fails its range, and the
  run then exits non-zero without `_SUCCESS.json`.
- A split does not wait for a HEAD: the donor queues the upper range first,
  and the recipient sends the HEAD. A run can therefore split on an endpoint
  that refuses HEAD; it cannot complete there.
- The one configuration that issues no HEAD by construction is a cold,
  whole-bucket run at `-P 1 -w 1`: its single thread is not idle while it
  holds the range, so it never donates. It exercises disky's serial path, not
  the mechanism of interest. A cold whole-bucket run with more threads may or
  may not donate, so it may or may not issue HEADs.

See the report, "The inclusive start on S3 costs a HEAD per range".

**(i) On the replay server.**

- The server serves path-style `ListObjectsV2` only, with no `GetObject`
  ([instrument](../../../docs/instrument.md)).
- The study's endpoint-compatibility pilot recorded `405 Method Not Allowed`
  for `HEAD /bucket`
  ([receipt](../../../benchmark/pilots/replay-endpoint-compat/RECEIPT.md)).
- In Swath v0.6.0's replay source, the S3 route parses each request with its
  method, and a method other than `GET` is refused with `405 MethodNotAllowed`
  [SRC internal/replay/server/route.go:97 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/replay/server/route.go#L97);
  [SRC internal/replay/s3/request.go:191-194 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/replay/s3/request.go#L191-L194);
  [SRC internal/replay/s3/error.go:50 @ 4428c7ce1](https://github.com/varveio/swath/blob/4428c7ce12e173acc46a7c6965e776a58f4f7c70/internal/replay/s3/error.go#L50).
  The study's pinned server build has to be checked for the same behaviour.
- No study receipt records a `HEAD /bucket/key` against the replay server.

On that evidence the first HEAD a run sends is expected to be refused, and the
run to fail `[inferred]`.

**(ii) On live S3.**

- AWS documents that `HeadObject` needs `s3:GetObject`. The study's signed
  stratum uses a credential that [`tools/README.md`](../../README.md)
  describes as list-only.
- A disky run that sends a HEAD therefore needs `s3:GetObject` as well as
  `s3:ListBucket`. What a HEAD returns without it is not settled: for a
  missing split key the answer may be a 404, which disky accepts. The run
  fails at the first HEAD whose final answer is something other than 200,
  `404` or `NoSuchKey`. Which HEAD that is, if any, has not been run.

**Options and what each costs.**

| Option | What it takes | Cost |
| --- | --- | --- |
| **(a) The replay instrument answers HeadObject.** It serves `HEAD /bucket/key` from the fixture: 200 with size, ETag and `Last-Modified` for a fixture key, 404 otherwise. | A change to `swath-replay`, which lives in the Swath repository that Varve maintains. HEAD becomes a fourth request shape, with its own deadline and overrun counters. | An instrument change, which must be qualified on its own first: the released tools, old server against new, one variable at a time, before any disky row. No fixture capture recorded a HEAD round trip, so the HEAD deadline needs a new derivation before it can be declared. It is a change to a Varve-maintained instrument made for a candidate's request shape, and has to be disclosed as such. In return, disky runs unmodified on the same fixtures as the other subjects. |
| **(b) disky runs on live S3 only.** | A credential, or an added policy statement, granting `s3:GetObject` on the fixture buckets, in addition to `s3:ListBucket`. | Live-S3 rows are not comparable to replay rows: they carry S3's latency variance and throttling, and the HEADs are billed requests. Billion-scale runs need their own authorization. disky stays out of replay comparisons. In return, there is no instrument change and the subject is unmodified. |
| **(c) A disclosed study patch.** | A capsule-owned source change that keeps the inclusive start exact without HEAD. For example, `ListObjectsV2` with `prefix=start` and `max-keys=1`, which the replay classifies and prices as a `pivot_probe`. | The subject is no longer what disky's users run, and every row carries the patch. The study has a precedent: s3-fast-list runs as an anonymous-access fork ([its page](../../s3-fast-list/README.md)). That patch changed authentication; this one would change the listing algorithm's request sequence, which is the thing being studied. A simpler patch that reads `405` as "absent" would lose a real key equal to a split key, so it is unsafe. The patch itself needs review as source. |

Under (b), the replay registration excludes disky. Under (a) or (c), the
`adaptive` mode can run on replay once the change is qualified.

## Adapter: proposed modes and invocations

Write `tools/disky/adapter/command.py` against
`benchmark.runtime.command_adapter`:

- `TOOL = "disky"`.
- `EXECUTABLES = (Executable("disk-tree", ("/opt/disky-venv/bin/disk-tree",)),)`.
  The installed console script names its environment's interpreter by absolute
  path. On the workstation install it was a `/bin/sh` trampoline, likely because
  the interpreter's path there is long `[inferred]`; a shorter toolbox path may
  give a plain shebang. Inspect the launcher in the built image, and put the
  interpreter it names at that path in the toolbox (see the build section).
- `SUPPORTS_UNSIGNED = False`. disky has no anonymous mode; each case signs
  with the plan's `auth_role`, as s3p, s3kor and ps3 do today.
- `CONFIG_KEYS = frozenset({"threads"})` for `-w`, with a default of 3 from
  `--help`. The loader refuses a `CONFIG_KEYS` that is not a frozenset
  (`benchmark/src/benchmark/runtime/command_adapter.py`).
- No `FUNCTIONAL_ENV`. `AWS_EC2_METADATA_DISABLED`, the credential variables
  and the region variables are reserved by the worker's own environment and are
  refused if a capsule returns them (`validate_environment_inputs` in
  `benchmark/src/benchmark/measure.py`).
- `build_env` returns `{"DT_S3_ADDRESSING_STYLE": "path"}` when `endpoint_url`
  is set, because the replay is path-style, and `{}` otherwise.

| Mode | argv after the executable | Manifest |
| --- | --- | --- |
| `adaptive` | `bulk-list -a s3://{bucket} -o {sink_dir}/listing -x error -P {concurrency} -w {threads} -r {region}`, then `-p {prefix}` when a prefix is given, then `-E {endpoint_url}` when one is set | `product="parquet"` (not `parquet-sorted`: the shards are piecewise sorted). `product_channel="dataset"`. `artifacts={"listing": "listing"}`, `product_artifact="listing"`. `fields=("key", "size", "etag", "mtime")`. `concurrency` is `Stated`, with no default recorded. |
| `serial` | `bulk-list -a s3://{bucket} -o {sink_dir}/listing -x error -P 1 -w 1 -r {region}`, then `-p {prefix}` when a prefix is given, then `-E {endpoint_url}` when one is set | The same product, channel, artifacts and fields. `purpose_ceiling="diagnostic"`. `concurrency` is `Fixed(1)`. It shows disky's serial path only. |

Rules `build_command` enforces:

- **`-P` and `-w` are positive integers, always passed.** The default `-P` is
  `os.cpu_count()`, which counts the host's processors and not the
  container's quota. `-P 0` falls back to that default, and `-w 0` or a
  negative `-w` starts no range threads, so the run can write an empty listing
  and exit 0 (see the report's "Knobs"). Refuse anything below 1. Deciding
  whether `concurrency` maps to `-P` (upstream's advice: scale processes with
  cores) or to the product `-P × -w` is part of the capsule review. Whichever
  is chosen, the other knob is explored under the comparable-setup-effort rule
  and disclosed.
- **`serial` refuses a `threads` value**, since its `-w` is fixed.
- **`-x error` into a fresh sink.** `reuse` is not used: it can exit 0
  without listing.
- **Prefixes.** disky rewrites a prefix `p` to `p.strip("/") + "/"`. In both
  modes, an accepted prefix is always passed with `-p`; leaving it out would
  widen the listing to the whole bucket. Accept a prefix only when that
  rewrite leaves it unchanged: non-empty, no
  leading `/`, exactly one trailing `/`. Refuse any other prefix, since disky
  would list a different scope. The current plans set no prefix.
- **Endpoints that refuse HEAD.** Until the owner's option enables HEAD on the
  replay endpoint, refuse `adaptive` when `endpoint_url` is set, and refuse
  `serial` with a prefix when `endpoint_url` is set: a prefixed seed sends a
  HEAD before its first `LIST`.

## Normalization: the five fields

Write `tools/disky/adapter/normalize.py`, modelled on Swath's Parquet path
(`PARQUET_QUERY` in [`../../swath/adapter/normalize.py`](../../swath/adapter/normalize.py)):

- **The product** is the directory `{sink_dir}/listing/`, holding
  `shard-*.parquet` and `_SUCCESS.json`.
- **A product without `_SUCCESS.json` is refused, not counted.** A failed run
  leaves shards without one, and so does a run whose duplicate check fired.
- **Native row count:** `_SUCCESS.json.objects`, checked against
  `count(*)` over the shards. A marker with `objects: 0` over a non-empty
  scope is the `-w 0` failure shape; the `build_command` rule above is what
  prevents it.
- **The query:**
  `SELECT name, CAST(size_bytes AS VARCHAR), trim(version, '"'), strftime(created AT TIME ZONE 'UTC', '%Y-%m-%dT%H:%M:%SZ'), NULL FROM read_parquet('<dir>/shard-*.parquet')`.
  Derive the exact column types from real output before freezing it.
  - **etag:** S3 returns the ETag quoted, and the contract refuses quotes.
  - **mtime:** truncated to the second.
  - **key:** `name` is UTF-8 text. The contract refuses keys holding TAB, LF or
    CR, for this adapter as for the others.
- **The storage class is lossy against the five-field contract.**
  `storage_class_id` is 1 for `STANDARD` and 0 for any other S3 class. It is
  also 0 when the class is absent: a boundary row built from a HEAD on a
  STANDARD object, or a service that omits the element. Proposed: declare four
  fields and emit `-` for `storage_class`. Emitting `STANDARD` for 1 and `-`
  for 0 would expose the field on some rows of a bucket and not others, which
  is half a field. The capsule review decides.

## Pinned artifact, dependency closure and build stage

- **Artifact.** There is no release artifact, so build from the pinned commit
  in an isolated `disky_install` stage of
  [`benchmark/build/Dockerfile`](../../../benchmark/build/Dockerfile).
  - The harness accepts these `tool_artifact` kinds: `container-image`,
    `release-archive`, `release-binary`, `npm-package` and `source-archive`,
    each with a SHA-256 (`benchmark/src/benchmark/runtime/build_selection.py`).
    The build also requires the stage to carry the declared locator and its
    `--checksum=sha256:` value (`benchmark/src/benchmark/build_image.py`).
  - So the artifact is a `source-archive` of the commit,
    `https://github.com/Open-Athena/disky/archive/1e0b516a57c1eeac994ab158c1634f990333170f.tar.gz`,
    fetched with `ADD --checksum=sha256:…`. Compute the digest at the capsule
    step. GitHub does not promise byte-stable archives, so a digest mismatch on
    a later build means the archive changed, not the commit.
  - A plain `git` checkout of the commit is not an accepted artifact today.
    Using one would first need a harness extension: a new artifact kind and its
    stage check.
- **Closure.** Inside the stage, run
  `uv sync --frozen --extra s3 --no-dev --no-editable` with
  `UV_PROJECT_ENVIRONMENT=/opt/disky-venv`:
  - `--frozen` takes upstream's `uv.lock` as it stands;
  - `--extra s3` adds boto3 and s3fs;
  - `--no-dev` drops the `dev` group, which `uv sync` otherwise installs;
  - `--no-editable` makes the environment self-contained.

  On a workstation, this installed 39 distributions, among them `disk-tree`
  0.1.0, boto3/botocore 1.43.75, s3fs 2026.9.0, pandas 3.0.6, pyarrow 26.0.1
  and duckdb 1.5.6, and neither `dt-cloud` nor pytest. Pin `uv` itself by
  checksum or by image digest.
- **Python.** `uv.lock` requires Python 3.12 or later, because the workspace
  includes `cloud/`. The toolbox's `runtime_base` installs Debian 12's 3.11.2.
  - The stage needs its own checksum-pinned 3.12+ interpreter, for example a
    uv-managed standalone build.
  - It must be copied into the toolbox at the path the installed launcher
    names.
  - Re-locking for 3.11 would replace upstream's closure, so it is not proposed.
- **Launcher.** No wrapper is needed if `/opt/disky-venv/bin/disk-tree` and its
  interpreter are copied whole. If one is added, it goes in a
  `# slice: disky` instruction like s3p's and s4cmd's.

## Registration points (checked on `666ec62`)

| File | Change |
| --- | --- |
| `benchmark/build/Dockerfile` | `disky_install` stage; `COPY --from=disky_install` of the environment and the interpreter into `toolbox`; any launcher under `# slice: disky`. |
| `benchmark/build/Dockerfile.dockerignore` | Allow any capsule build inputs the stage copies. |
| `benchmark/src/benchmark/build_image.py` | `TOOL_STAGES["disky"] = "disky_install"`. `SUPPORT_INPUTS` only if the capsule adds files beside the pinned source, such as a launcher. |
| `benchmark/src/benchmark/contract.py` | Add `"disky"` to `TOOLBOX_TOOLS` once the stage builds. CI then runs `validate-capsule` on it. |
| `benchmark/plans/tools.yaml` | `default_modes: {disky: adaptive}`. Add an `exclude` entry with its reason until the HEAD decision lands, so existing campaigns keep their populations. Removing that exclusion later means each existing plan either runs disky or excludes it explicitly. |
| `benchmark/tests/test_command_adapters.py` | Roster, executables, the modes map, and argv/endpoint cases for both modes: an accepted prefix appearing as `-p` in both modes' argv, the refused prefixes, the refused endpoint modes, the refused `threads` in `serial`, and refused non-positive `-P`/`-w`. |
| `benchmark/tests/test_adapters.py` | Roster and normalizer cases: quoted ETag, sub-second `created`, shards without `_SUCCESS.json` refused, the empty-bucket shard. |
| `benchmark/tests/test_plan.py` | `SIGNING["disky"] = (False, True)`; the exact exclusion tuple asserted for the loaded plan (lines 176–182 on `666ec62`) gains disky's entry; the registered-tool count asserted at line 1421 goes from 11 to 12. |
| `benchmark/tests/test_build_image.py` | The stage list. |
| `src/s3_listing_study/repo/capsule.py` | No change: disky is born canonical, so it stays out of `MIGRATED_TOOLS`. |
| `tools/README.md` | Move the row from "Research candidates" into "Speculative range splitting" when the capsule is runnable. |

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
   - In the built toolbox, capture `disk-tree bulk-list --help` and inspect
     the launcher.
   - Run `serial` without a prefix on a small, independently known replay
     fixture and round-trip its product through the normalizer.
   - Then, under the chosen option, run `adaptive`, and record per run:
     - the HEAD count and its answers;
     - the final range count from `_SUCCESS.json`;
     - whether the endpoint accepts supplementary-plane split keys, and keys
       near the length limit, in `StartAfter` and HEAD;
     - folder markers and the prefix HEAD;
     - the empty-bucket shard;
     - the failure shape when HEAD is refused (non-zero exit, no marker,
       normalizer refusal);
     - peak memory including the closing DuckDB check.
   - Subjects do not run on the host.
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
