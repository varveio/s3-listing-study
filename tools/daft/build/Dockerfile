# syntax=docker/dockerfile:1
#
# Daft v0.7.26 — upstream's published PyPI wheel for CPython >= 3.10 on
# manylinux_2_24 x86_64, installed unmodified into a virtual environment on the
# study's uniform glibc base, with the study's launcher beside it.
#
# NOT a build from source, and not a Daft container image. The wheel
# `daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl` (uploaded 2026-10-06, from
# the v0.7.26 tag, commit aad22b926e340b09449b4bcc61d95d9964473d31) is fetched
# by URL and verified by digest before pip sees it; its Rust core, including
# the AWS SDK for Rust that lists S3 (aws-sdk-s3 1.124.0 per the wheel's
# embedded CycloneDX SBOM), is compiled into the wheel. Its four Python
# dependencies come from requirements.txt beside this file, a hash lock the
# study made because upstream ships none for the wheel; pip installs the wheel
# and the lock with --require-hashes --no-deps.
#
# PyPI serves a publish attestation for the wheel whose signing certificate
# names https://github.com/Eventual-Inc/Daft/.github/workflows/publish-pypi.yml@refs/tags/v0.7.26
# and source commit aad22b926e340b09449b4bcc61d95d9964473d31. When this recipe
# was written, `pypi-attestations verify pypi --repository
# https://github.com/Eventual-Inc/Daft` (pypi-attestations 0.0.29) of the
# downloaded wheel passed. The build itself checks only the digest below.
#
# Daft is a library. `daft_list.py`, beside this file, is the study's launcher
# and the subject's entry point: it calls the public `daft.from_glob_path` on
# the native runner and writes Daft's rows as JSON Lines. It is part of what
# runs, so its bytes are part of this tool's build identity.

ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE}
USER root
# --checksum makes the digest a precondition of the fetch: a substituted or
# corrupted wheel fails the build rather than being installed.
ADD --checksum=sha256:c4e47f5c2bd4d24183c79bee2d8ce340bed0478c6095cd493325d476c02cb01c \
    https://files.pythonhosted.org/packages/51/b3/b569a3806e64b23d1377adabb7520f0ee91f74cced28f3f244a29eac2cf9/daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl \
    /tmp/daft/daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl
COPY tools/daft/build/requirements.txt /tmp/daft-requirements.txt
COPY tools/daft/build/daft_list.py /opt/daft/daft_list.py
RUN /usr/bin/python3 -m venv /opt/daft-venv \
    && /opt/daft-venv/bin/python -m pip install --no-cache-dir \
      --require-hashes --no-deps -r /tmp/daft-requirements.txt \
    && /opt/daft-venv/bin/python -I -c \
      'import importlib.metadata as m; assert m.version("daft") == "0.7.26", m.version("daft")' \
    && rm -rf /tmp/daft /tmp/daft-requirements.txt
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /opt/daft
