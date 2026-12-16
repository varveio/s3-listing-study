# syntax=docker/dockerfile:1
#
# disky (`disk-tree bulk-list`) at Open-Athena/disky branch `cloud`, commit
# 1e0b516a57c1eeac994ab158c1634f990333170f (2026-12-15), built from source.
#
# There is no release, wheel or image of the lister, so the subject is GitHub's
# source archive of the pinned commit, verified by digest before it is
# unpacked. GitHub does not promise byte-stable archives: a digest mismatch on a
# later build means the archive bytes changed, and the build fails rather than
# using them.
#
# Closure. Upstream's own `uv.lock` (sha256 65ca94de...f999, checked inside the
# archive) is installed with `uv sync --frozen`: every runtime distribution is
# the version and file the lock names, and the lock records each file's hash;
# `--no-build` refuses any distribution that would need building. The extra is
# `s3` (boto3, fsspec, s3fs); the `dev` group and the workspace member
# `dt-cloud` are not installed. 39 distributions result, disk-tree included.
# The lock requires Python >= 3.12 and the study's base has Debian's 3.11, so
# the interpreter is python-build-standalone CPython 3.12.13 (release
# 20260807, the `install_only_stripped` build, digest as its release's
# SHA256SUMS lists it) at /opt/disky-python, and uv is 0.12.3 (digest as its
# GitHub release lists it), the minor version upstream's job image uses.
#
# The project itself is built into a wheel by `uv build` with its declared
# backend, hatchling, which the lock does not cover: build-constraints.txt
# beside this file pins hatchling and its dependencies by hash, and
# `--require-hashes` makes the build refuse anything else. The wheel is
# installed into the environment with `--no-deps`, and `uv pip check` confirms
# the closure is consistent.
#
# What crosses into the toolbox: /opt/disky-python and /opt/disky-venv, whole.
# The console script's shebang is #!/opt/disky-venv/bin/python, a symlink to
# /opt/disky-python/bin/python3.12, so no launcher is needed. uv stays behind.
# Nothing is fetched at run time.

ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE}
USER root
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
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /opt/disky-venv
