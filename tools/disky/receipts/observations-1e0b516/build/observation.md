# Observation — the toolbox stage, built from the pinned commit

[OBS local build] A preserved observation, not a run receipt. It records one
local build of the `disky_install` stage of
[`benchmark/build/Dockerfile`](../../../../../benchmark/build/Dockerfile), the
recipe [`../../../build/Dockerfile`](../../../build/Dockerfile) describes, and
what the built environment holds.

Date (UTC): 2026-12-16. Host: linux x86_64, 4 vCPUs, Docker with BuildKit.

## What ran

From the repository root:

```sh
docker build --no-cache --progress=plain --platform=linux/amd64 \
  --target disky_install -f benchmark/build/Dockerfile \
  -t s3study-disky-install:local .
```

Exit 0; resulting image ID
`sha256:4516566d260be6cfa3eee618d988a63b5ddea5070a1d9c8d4274da5ec538f835`.
Raw outputs are not committed: the build output is identified by the SHA-256
and byte size in [`summary.json`](summary.json), which also holds the command,
the fetched digests and the output lines quoted below. Every observation under
`../localstack/` and `../replay/` ran on this image.

## What the build verified and installed

| Step | What the output shows |
| --- | --- |
| Fetches | Three `ADD --checksum=sha256:` fetches succeeded, so each digest matched: uv 0.12.3 (`600cf9a7…`, as its GitHub release lists it), python-build-standalone CPython 3.12.13 release 20260807 `install_only_stripped` (`506191be…`, as that release's `SHA256SUMS` lists it) and GitHub's archive of commit `1e0b516a57c1eeac994ab158c1634f990333170f` (`b55e5f57…`). |
| Lock | `/tmp/disky/uv.lock: OK` against `65ca94de…f999`, the digest of the lock in a clone of the commit. |
| Closure | `uv sync --frozen --no-dev --extra s3 --no-install-workspace --no-build`: 38 distributions installed, none built from source. |
| Project | `uv build --wheel` with `--build-constraints build-constraints.txt --require-hashes`: `disk_tree-0.1.0-py3-none-any.whl` built and installed with `--no-deps`. |
| Consistency | `uv pip check`: 39 packages, all compatible. `disk-tree bulk-list --help` exits 0. |

[`image-facts.txt`](image-facts.txt) records, from the built image, the
console script's shebang (`#!/opt/disky-venv/bin/python`), the environment's
interpreter symlink (`/opt/disky-python/bin/python3.12`), `python -VV`
(3.12.13), `pyvenv.cfg` and `uv pip freeze` (39 distributions, among them
boto3 and botocore 1.43.75, s3fs 2026.9.0, pandas 3.0.6, pyarrow 26.0.1 and
duckdb 1.5.6). [`bulk-list-help.txt`](bulk-list-help.txt) is
`disk-tree bulk-list --help` from the image.

## Limits

The build checks the three digests and the lock's digest; it does not verify
a signature, and upstream publishes none for the commit archive. The hatchling
pins are the study's own (`build-constraints.txt` says how they were made); they
build the wheel and are not installed. The full toolbox image, which copies
`/opt/disky-python` and `/opt/disky-venv` from this stage, is built by
`benchmark/src/benchmark/build_image.py` from a clean commit; that build is
recorded separately in [`../../../docs/running.md`](../../../docs/running.md).

## Correction (2026-12-16)

The cross-reference above is wrong: `docs/running.md` records no full toolbox
build. This observation covers the `disky_install` stage only.
