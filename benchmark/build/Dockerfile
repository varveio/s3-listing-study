# syntax=docker/dockerfile:1
# One self-contained toolbox build. External bases are digest-pinned and every
# downloaded subject artifact is checksum-verified using its capsule recipe.

FROM debian@sha256:abd67ffcfa541b485a3dff59865ab629aa048a6c613e639d36e7456b0b229241 AS runtime_base
USER root
RUN test -f /etc/apt/sources.list.d/debian.sources \
    && sed -i \
      -e 's|http://deb.debian.org/debian-security|http://snapshot.debian.org/archive/debian-security/20260803T000000Z|g' \
      -e 's|http://deb.debian.org/debian|http://snapshot.debian.org/archive/debian/20260803T000000Z|g' \
      /etc/apt/sources.list.d/debian.sources \
    && printf '%s\n' 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99snapshot \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       ca-certificates=20230311+deb12u1 libssl3=3.0.20-1~deb12u2 \
       openssl=3.0.20-1~deb12u2 python3=3.11.2-1+b1 \
       python3-minimal=3.11.2-1+b1 python3-pip=23.0.1+dfsg-1 \
       python3-venv=3.11.2-1+b1 \
    && rm -rf /var/lib/apt/lists/*

FROM runtime_base AS aws_cli_install
ADD --checksum=sha256:d0117b7eb21882a67ff52e43dcf0a3c8f15153a1142a8b9756219501ec9be702 \
    https://awscli.amazonaws.com/awscli-exe-linux-x86_64-2.44.1.zip /tmp/aws.zip
RUN /usr/bin/python3 -m zipfile -e /tmp/aws.zip /tmp/aws \
    && chmod 0755 /tmp/aws/aws/install /tmp/aws/aws/dist/aws /tmp/aws/aws/dist/aws_completer \
    && /tmp/aws/aws/install --install-dir /opt/aws-cli --bin-dir /usr/local/bin

FROM runtime_base AS daft_install
ADD --checksum=sha256:c4e47f5c2bd4d24183c79bee2d8ce340bed0478c6095cd493325d476c02cb01c \
    https://files.pythonhosted.org/packages/51/b3/b569a3806e64b23d1377adabb7520f0ee91f74cced28f3f244a29eac2cf9/daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl \
    /tmp/daft/daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl
COPY tools/daft/build/requirements.txt /tmp/daft-requirements.txt
COPY tools/daft/build/daft_list.py /opt/daft/daft_list.py
RUN /usr/bin/python3 -m venv /opt/daft-venv \
    && /opt/daft-venv/bin/python -m pip install --no-cache-dir \
      --require-hashes --no-deps -r /tmp/daft-requirements.txt \
    && /opt/daft-venv/bin/python -I -c \
      'import importlib.metadata as m; assert m.version("daft") == "0.7.26", m.version("daft")'

# dl.min.io answers 410 Gone for this release (2026-12-16); the GitHub release
# asset is the same file, verified by the same checksum. See tools/minio-mc.
FROM runtime_base AS minio_mc_install
ADD --checksum=sha256:01f866e9c5f9b87c2b09116fa5d7c06695b106242d829a8bb32990c00312e891 \
    https://github.com/minio/mc/releases/download/RELEASE.2025-08-13T08-35-41Z/mc.linux-amd64.RELEASE.2025-08-13T08-35-41Z /usr/bin/mc
RUN chmod 0755 /usr/bin/mc

# A library subject: two checksum-pinned wheels, installed offline with their
# hashes required again, into a venv of its own; the study's launcher is the
# entry point. See tools/obstore/build.
FROM runtime_base AS obstore_install
ADD --checksum=sha256:d31b255aec88d37636d374a651f5efc684c89716ab64dea6ac89d75801933af2 \
    https://files.pythonhosted.org/packages/9f/de/dc6eb84ef8d1f96af626c83b3da436b1a4d6b89aa52b560d4451f9ca8ef8/obstore-0.12.1-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl \
    /tmp/obstore-wheels/obstore-0.12.1-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl
ADD --checksum=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8 \
    https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl \
    /tmp/obstore-wheels/typing_extensions-4.16.0-py3-none-any.whl
COPY tools/obstore/build/requirements.txt /tmp/obstore-requirements.txt
COPY tools/obstore/build/obstore_list.py /opt/obstore/obstore_list.py
RUN /usr/bin/python3 -m venv /opt/obstore-venv \
    && /opt/obstore-venv/bin/python -m pip install --no-index --find-links /tmp/obstore-wheels \
      --require-hashes --no-deps -r /tmp/obstore-requirements.txt \
    && /opt/obstore-venv/bin/python -I -c 'import obstore, obstore._obstore as o; assert (obstore.__version__, o._object_store_version) == ("0.12.1", "0.14.2")'

FROM runtime_base AS ps3_install
ADD --checksum=sha256:3bc7bbbb0d45d6f96b0130f98859ea7cfe693b13a8438461240423511322a9c2 \
    https://raw.githubusercontent.com/jboothomas/ps3/9428492291ef3aa824dba0b495583279c3d33760/pS3.0-1-16 /usr/local/bin/pS3
RUN chmod 0755 /usr/local/bin/pS3

FROM runtime_base AS rclone_install
ADD --checksum=sha256:76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31 \
    https://downloads.rclone.org/v1.76.1/rclone-v1.76.1-linux-amd64.zip /tmp/rclone.zip
RUN /usr/bin/python3 -m zipfile -e /tmp/rclone.zip /tmp/rclone \
    && install -m 0755 /tmp/rclone/rclone-v1.76.1-linux-amd64/rclone /usr/local/bin/rclone

FROM rust@sha256:cf9dd0ec73e75f827fe59123fff9dc65af1a1c8363c3c31ee8d7f8ad0b6a5fb2 AS s3_fast_list_build
WORKDIR /usr/src/app
ADD --checksum=sha256:b7f02c41fdc579b9d2ea7f312a7a8a72491f364acb950606833712a6fa799cc2 \
    https://github.com/aws-samples/s3-fast-list/archive/f36fe97194cfb3cdf9a108ec237679ef257fcaa3.tar.gz /tmp/source.tar.gz
RUN tar xzf /tmp/source.tar.gz --strip-components=1
COPY tools/s3-fast-list/build/Cargo.lock ./Cargo.lock
RUN --mount=type=cache,target=/usr/local/cargo/registry \
    --mount=type=cache,target=/usr/local/cargo/git \
    cargo build --release --locked

FROM runtime_base AS s4cmd_install
ADD --checksum=sha256:42566058a74d3e1e553351966efaaffa08e4b6ac28a19e72a51be21151ea9534 \
    https://files.pythonhosted.org/packages/42/b4/0061f4930958cd790098738659c1c39f8feaf688e698142435eedaa4ae34/s4cmd-2.1.0.tar.gz \
    /tmp/s4cmd.tar.gz
COPY tools/s4cmd/build/requirements.txt /tmp/s4cmd-requirements.txt
RUN /usr/bin/python3 -m venv /opt/s4cmd-venv \
    && /opt/s4cmd-venv/bin/python -m pip install \
      --require-hashes --no-deps -r /tmp/s4cmd-requirements.txt \
    && mkdir -p /opt/s4cmd \
    && tar xzf /tmp/s4cmd.tar.gz -C /opt/s4cmd --strip-components=1 \
      s4cmd-2.1.0/s4cmd.py \
    && test -f /opt/s4cmd/s4cmd.py

FROM runtime_base AS s3kor_install
ADD --checksum=sha256:d0ac96d21d0922d8551274b33285a754b19d2c08f946ba8e7b1446e228e01b92 \
    https://github.com/sethkor/s3kor/releases/download/v0.2.2/s3kor_0.2.2_Linux_amd64.tar.gz /tmp/s3kor.tar.gz
RUN tar xzf /tmp/s3kor.tar.gz -C /tmp s3kor \
    && install -m 0755 /tmp/s3kor /usr/local/bin/s3kor

FROM node@sha256:2cf067cfed83d5ea958367df9f966191a942351a2df77d6f0193e162b5febfc0 AS s3p_install
WORKDIR /build
ADD --checksum=sha256:56e51536d2d34fa2988e53e04b2eb0a81aee695abe8fe4525ec0cc879ef24a51 \
    https://registry.npmjs.org/s3p/-/s3p-3.7.2.tgz /tmp/s3p.tgz
COPY tools/s3p/build/package.json tools/s3p/build/package-lock.json ./
RUN node - <<'JS'
const crypto = require('crypto');
const fs = require('fs');
const lock = require('/build/package-lock.json');
const expected = lock.packages['node_modules/s3p'].integrity;
const actual = 'sha512-' + crypto.createHash('sha512').update(fs.readFileSync('/tmp/s3p.tgz')).digest('base64');
if (actual !== expected) throw new Error('s3p tarball disagrees with package-lock integrity');
JS
RUN npm ci --ignore-scripts && npm cache clean --force

FROM runtime_base AS s5cmd_install
ADD --checksum=sha256:de0fdbfa3aceae55e069ba81a0fc17b2026567637603734a387b2fca06c299b4 \
    https://github.com/peak/s5cmd/releases/download/v2.3.0/s5cmd_2.3.0_Linux-64bit.tar.gz /tmp/s5cmd.tar.gz
RUN tar xzf /tmp/s5cmd.tar.gz -C / s5cmd && chmod 0755 /s5cmd

FROM runtime_base AS s7cmd_install
ADD --checksum=sha256:52800cd67a511d1b80873b8d736e122c17f6ba40b907875e5d0cf8195a0477e9 \
    https://github.com/nidor1998/s7cmd/releases/download/v1.11.0/s7cmd-1.11.0-linux-glibc2.28-x86_64.tar.gz /tmp/s7cmd.tar.gz
RUN tar xzf /tmp/s7cmd.tar.gz -C /tmp \
    && install -m 0755 /tmp/s7cmd /usr/local/bin/s7cmd

FROM runtime_base AS swath_install
ADD --checksum=sha256:6d824dc1a9d590191d50138a5f1b0accc90fca0311a70a4410dc3a68b30649f1 \
    https://github.com/varveio/swath/releases/download/v0.6.0/swath_linux_amd64.tar.gz /tmp/swath.tar.gz
RUN mkdir -p /tmp/swath \
    && tar xzf /tmp/swath.tar.gz -C /tmp/swath swath \
    && install -D -m 0755 /tmp/swath/swath /opt/swath/swath

# DataChain is a Python library: its wheel, its hash-locked dependency closure
# and the study's launcher, in one venv on the shared Python 3.11. See
# tools/datachain/build/Dockerfile.
FROM runtime_base AS datachain_install
ADD --checksum=sha256:301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995 \
    https://files.pythonhosted.org/packages/60/ed/05a8b1ac0257d9d2c2b285d321026318ed8734c1262c54ccf9bf4ead8eec/datachain-0.63.4-py3-none-any.whl \
    /tmp/datachain/datachain-0.63.4-py3-none-any.whl
COPY tools/datachain/build/requirements.txt /tmp/datachain/requirements.txt
COPY tools/datachain/build/datachain-list.py /tmp/datachain/datachain-list.py
RUN /usr/bin/python3 -m venv /opt/datachain-venv \
    && /opt/datachain-venv/bin/python -m pip install --no-cache-dir \
      --require-hashes --no-deps -r /tmp/datachain/requirements.txt \
    && /opt/datachain-venv/bin/python -m pip install --no-cache-dir --no-deps \
      /tmp/datachain/datachain-0.63.4-py3-none-any.whl \
    && /opt/datachain-venv/bin/python -m pip check \
    && /opt/datachain-venv/bin/python -I -c 'import datachain; assert datachain.__version__ == "0.63.4", datachain.__version__' \
    && install -D -m 0755 /tmp/datachain/datachain-list.py /opt/datachain/bin/datachain-list
# disky has no release: the pinned commit's source archive, its own uv.lock
# installed --frozen on a checksum-pinned CPython 3.12 (the lock requires
# >=3.12), and the project's wheel built against hash-pinned build constraints.
# See tools/disky/build/Dockerfile.
FROM runtime_base AS disky_install
ADD --checksum=sha256:600cf9a742aca00d292673b16b5acffaa7b8c269a364ad0c2e79498dcb1fe101 \
    https://github.com/astral-sh/uv/releases/download/0.12.3/uv-x86_64-unknown-linux-gnu.tar.gz /tmp/uv.tar.gz
ADD --checksum=sha256:506191be3ee7bd190a8834dcdc1b3bc70aab50608deccc711935aa007239cabd \
    https://github.com/astral-sh/python-build-standalone/releases/download/20260807/cpython-3.12.13%2B20260807-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz /tmp/python.tar.gz
ADD --checksum=sha256:b55e5f5751758c470441e8c9bd18c28cea94e86e2f530484f286ce36752959e7 \
    https://github.com/Open-Athena/disky/archive/1e0b516a57c1eeac994ab158c1634f990333170f.tar.gz /tmp/disky.tar.gz
COPY tools/disky/build/build-constraints.txt /tmp/disky-build-constraints.txt
RUN tar xzf /tmp/uv.tar.gz -C /tmp \
    && install -m 0755 /tmp/uv-x86_64-unknown-linux-gnu/uv /usr/local/bin/uv \
    && mkdir -p /opt/disky-python /tmp/disky \
    && tar xzf /tmp/python.tar.gz -C /opt/disky-python --strip-components=1 \
    && tar xzf /tmp/disky.tar.gz -C /tmp/disky --strip-components=1 \
    && echo '65ca94de4b7acd014710cfce3c25b153a3e116c56835617493acd2ebf424f999  /tmp/disky/uv.lock' | sha256sum -c - \
    && cd /tmp/disky \
    && UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/disky-venv \
       uv sync --frozen --no-dev --extra s3 --no-install-workspace --no-build \
         --python /opt/disky-python/bin/python3.12 \
    && UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never \
       uv build --wheel --out-dir /tmp/disky-dist --python /opt/disky-python/bin/python3.12 \
         --build-constraints /tmp/disky-build-constraints.txt --require-hashes \
    && UV_NO_CACHE=1 uv pip install --python /opt/disky-venv/bin/python --no-deps \
         /tmp/disky-dist/disk_tree-0.1.0-py3-none-any.whl \
    && UV_NO_CACHE=1 uv pip check --python /opt/disky-venv/bin/python \
    && /opt/disky-venv/bin/disk-tree bulk-list --help > /dev/null

# Only subject runtime binaries and closures cross into the final toolbox.
FROM runtime_base AS toolbox
COPY --from=aws_cli_install /opt/aws-cli/ /opt/aws-cli/
COPY --from=daft_install /opt/daft-venv/ /opt/daft-venv/
COPY --from=daft_install /opt/daft/ /opt/daft/
COPY --from=minio_mc_install /usr/bin/mc /usr/bin/mc
COPY --from=obstore_install /opt/obstore-venv/ /opt/obstore-venv/
COPY --from=obstore_install /opt/obstore/ /opt/obstore/
COPY --from=ps3_install /usr/local/bin/pS3 /usr/local/bin/pS3
COPY --from=rclone_install /usr/local/bin/rclone /usr/local/bin/rclone
COPY --from=s3_fast_list_build /usr/src/app/target/release/s3-fast-list /usr/bin/s3-fast-list
COPY --from=s3_fast_list_build /usr/src/app/target/release/ks-tool /usr/bin/ks-tool
COPY --from=s4cmd_install /opt/s4cmd-venv/ /opt/s4cmd-venv/
COPY --from=s4cmd_install /opt/s4cmd/ /opt/s4cmd/
COPY --from=s3kor_install /usr/local/bin/s3kor /usr/local/bin/s3kor
COPY --from=s3p_install /usr/local/bin/node /usr/local/bin/node
COPY --from=s3p_install /build/node_modules/ /opt/s3p/node_modules/
COPY --from=s5cmd_install /s5cmd /s5cmd
COPY --from=s7cmd_install /usr/local/bin/s7cmd /usr/local/bin/s7cmd
COPY --from=swath_install /opt/swath/swath /opt/swath/swath
COPY --from=datachain_install /opt/datachain-venv/ /opt/datachain-venv/
COPY --from=datachain_install /opt/datachain/ /opt/datachain/
COPY --from=disky_install /opt/disky-python/ /opt/disky-python/
COPY --from=disky_install /opt/disky-venv/ /opt/disky-venv/
# Per-tool work stays in its own instruction so a `# slice:` marker can attribute
# it; an unmarked line is platform, which over-invalidates rather than hides.
# slice: aws-cli
RUN ln -s /opt/aws-cli/v2/current/bin/aws /usr/local/bin/aws \
    && ln -s /opt/aws-cli/v2/current/bin/aws_completer /usr/local/bin/aws_completer
# slice: s3p
RUN printf '#!/bin/sh\nexec /usr/local/bin/node /opt/s3p/node_modules/s3p/bin/s3p "$@"\n' > /usr/local/bin/s3p \
    && chmod 0755 /usr/local/bin/s3p
# slice: s4cmd
RUN printf '#!/bin/sh\nexec /opt/s4cmd-venv/bin/python /opt/s4cmd/s4cmd.py "$@"\n' > /usr/local/bin/s4cmd \
    && chmod 0755 /usr/local/bin/s4cmd
# slice: s7cmd
RUN install -d -o 10001 -g 10001 /home/s7cmd
# /aws is subject_workdir for both aws-cli and s5cmd, so it is platform.
RUN install -d -o 10001 -g 10001 /aws /data /home/s3study

COPY benchmark/build/requirements-worker.txt /tmp/requirements-worker.txt
RUN /usr/bin/python3 -m pip install --break-system-packages --no-cache-dir -r /tmp/requirements-worker.txt \
    && /usr/bin/python3 -m pip check \
    && /usr/bin/python3 -c 'import duckdb, ijson, google.cloud.storage, zstandard'

# Only the importable package. Plans, tests, build inputs, and the README sit
# outside src/, so the worker image cannot pick up orchestrator-side code.
COPY benchmark/src/benchmark/ /opt/benchmark/benchmark/
COPY tools/ /opt/benchmark/tools/
ARG IMAGE_METADATA_B64
ARG TOOLBOX_MANIFEST_SHA256
ARG TOOLBOX_RECIPE_SHA256
ARG HARNESS_REVISION
RUN printf '%s\n' "${TOOLBOX_MANIFEST_SHA256}" | grep -Eq '^[0-9a-f]{64}$' \
    && printf '%s\n' "${TOOLBOX_RECIPE_SHA256}" | grep -Eq '^[0-9a-f]{64}$' \
    && printf '%s\n' "${HARNESS_REVISION}" | grep -Eq '^[0-9a-f]{40}$' \
    && printf '%s' "${IMAGE_METADATA_B64}" | base64 -d > /opt/benchmark/image-metadata.json
RUN TOOLBOX_MANIFEST_SHA256="${TOOLBOX_MANIFEST_SHA256}" \
    TOOLBOX_RECIPE_SHA256="${TOOLBOX_RECIPE_SHA256}" \
    HARNESS_REVISION="${HARNESS_REVISION}" \
    /usr/bin/python3 <<'PY'
import hashlib
import json
import os
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, "/opt/benchmark")
from benchmark.contract import TOOLBOX_TOOLS

expected_tools = set(TOOLBOX_TOOLS)
metadata_path = Path("/opt/benchmark/image-metadata.json")
metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
if set(metadata) != {
    "schema_version", "toolbox_manifest_sha256", "toolbox_recipe_sha256",
    "harness_revision", "tools",
}:
    raise SystemExit("toolbox metadata has unexpected top-level fields")
if metadata["schema_version"] != 5:
    raise SystemExit("toolbox metadata schema is not 5")
if metadata["toolbox_recipe_sha256"] != os.environ["TOOLBOX_RECIPE_SHA256"]:
    raise SystemExit("toolbox recipe does not match the build argument")
if metadata["harness_revision"] != os.environ["HARNESS_REVISION"]:
    raise SystemExit("harness revision does not match the build argument")
tools = metadata.get("tools")
if not isinstance(tools, dict) or set(tools) != expected_tools:
    raise SystemExit("toolbox metadata does not contain the exact registered roster")
adapter_roster = {
    path.parent.name for path in Path("/opt/benchmark/tools").glob("*/adapter") if path.is_dir()
}
if adapter_roster != expected_tools:
    raise SystemExit("toolbox adapters do not contain the exact registered roster")
manifest_tools = {}
for tool, facts in tools.items():
    if not isinstance(facts, dict):
        raise SystemExit(f"{tool}: metadata facts are malformed")
    workdir = facts.get("subject_workdir")
    if not isinstance(workdir, str) or not PurePosixPath(workdir).is_absolute():
        raise SystemExit(f"{tool}: subject_workdir is not absolute")
    if not Path(workdir).is_dir():
        raise SystemExit(f"{tool}: subject_workdir does not exist")
    executable = facts.get("executable")
    if not isinstance(executable, list) or not executable or not all(
        isinstance(token, str) and token for token in executable
    ):
        raise SystemExit(f"{tool}: executable is malformed")
    command = Path(executable[0])
    if not command.is_absolute() or not command.is_file() or not os.access(command, os.X_OK):
        raise SystemExit(f"{tool}: executable path is absent or not executable")
    for token in executable[1:]:
        if token.startswith("/") and not Path(token).exists():
            raise SystemExit(f"{tool}: absolute executable argument does not exist: {token}")
    manifest_tools[tool] = {
        key: value for key, value in facts.items() if key != "adapter_bundle_sha256"
    }
manifest = {
    "schema_version": 3,
    "toolbox_recipe_sha256": metadata["toolbox_recipe_sha256"],
    "tools": manifest_tools,
}
canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
computed_manifest = hashlib.sha256(canonical).hexdigest()
if computed_manifest != metadata["toolbox_manifest_sha256"]:
    raise SystemExit("toolbox metadata manifest digest is internally inconsistent")
if computed_manifest != os.environ["TOOLBOX_MANIFEST_SHA256"]:
    raise SystemExit("toolbox manifest does not match the build argument")
PY
RUN chown -R root:root /opt/benchmark \
    && find /opt/benchmark -type f -exec chmod 0444 {} + \
    && find /opt/benchmark -type d -exec chmod 0555 {} +
LABEL io.varve.s3-listing-study.toolbox-manifest-sha256="${TOOLBOX_MANIFEST_SHA256}" \
      io.varve.s3-listing-study.toolbox-recipe-sha256="${TOOLBOX_RECIPE_SHA256}" \
      io.varve.s3-listing-study.harness-revision="${HARNESS_REVISION}"
ENV PYTHONPATH=/opt/benchmark TZ=UTC HOME=/home/s3study
USER 10001:10001
WORKDIR /home/s3study
ENTRYPOINT ["/usr/bin/python3", "/opt/benchmark/benchmark/measure.py"]
CMD []
