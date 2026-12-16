# syntax=docker/dockerfile:1
#
# obstore 0.12.1 (py-v0.12.1, developmentseed/obstore commit
# 117240db630f181da49bc5297bb23ef3dece2b2b), whose listing is Rust
# object_store 0.14.2 compiled into the extension module.
#
# NOT a build from source. The official PyPI wheel
# `obstore-0.12.1-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`
# is fetched by URL and verified by digest; the digest is the one PyPI publishes
# for that file. typing-extensions, obstore's one runtime dependency below
# Python 3.13, is fetched the same way. pip then installs exactly those two
# files into their own virtual environment, offline, with every hash required
# again (`requirements.txt` beside this file), so the subject's closure cannot
# touch the worker's Python.
#
# obstore is a library. The subject's entry point is the study's launcher,
# `obstore_list.py` beside this file, copied to /opt/obstore and run by the
# virtual environment's interpreter in isolated mode (`python -I`).

ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE} AS install
USER root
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
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /opt/obstore
