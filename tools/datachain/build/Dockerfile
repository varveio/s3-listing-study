# syntax=docker/dockerfile:1
#
# DataChain 0.63.4 — upstream's PyPI wheel, its hash-locked dependency closure
# and the study's launcher, in one virtual environment on the study's shared
# Python 3.11 (Debian's python3 3.11.2 in runtime_base).
#
# NOT a build from source. The wheel `datachain-0.63.4-py3-none-any.whl` is
# fetched from its PyPI file URL and verified by digest before pip sees it; the
# digest is the one PyPI's JSON API lists for that file, and the wheel's
# `datachain/` package is byte-identical to `src/datachain/` at the 0.63.4 tag,
# commit 8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257 (research/report.md).
#
# Upstream ships no lockfile. `requirements.txt` beside this file is the
# closure uv resolved for CPython 3.11 on x86-64 Linux with packages published
# before 2026-12-16, every entry pinned by hash (its header records the
# command); pip installs it with --require-hashes --no-deps, then the wheel with
# --no-deps, so nothing is resolved at build time and nothing at run time.
#
# `datachain-list.py` is the subject's executable: DataChain's CLI has no
# command that streams a listing with sizes, ETags and times, so the launcher
# makes the library call each mode names (see the file's docstring). Its
# shebang is the venv's interpreter with -I.
#
# The consolidated toolbox (benchmark/build/Dockerfile, stage datachain_install)
# runs this recipe's steps; the final stage copies /opt/datachain-venv and
# /opt/datachain.

ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE}
USER root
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
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /opt/datachain
