# syntax=docker/dockerfile:1
#
# rclone — upstream's published release binary, on the study's uniform glibc base.
#
# NOT a build from source. The official `linux-amd64` release archive is fetched
# by URL and verified by digest before anything is extracted from it, so what
# runs is the artifact upstream ships to any Linux user.
#
# Why this repository packages rclone at all. Upstream's own image
# (`rclone/rclone`) is Alpine, and the study's payload carries its own CPython
# which links the base image's libc. Compiled Python wheels are published per
# libc, and DuckDB — imported by every `normalize.py` adapter — publishes
# manylinux wheels only, with no musllinux build at any version. On a musl base
# the worker cannot run the study's own code. Rather than trim what the worker
# needs, the subject's packaging stops deciding the harness runtime.
#
# Why the release archive rather than upstream's image. They are not the same
# artifact: at v1.76.1 the binary inside `rclone/rclone@sha256:62dae32d…`
# (linux/amd64) hashes
# d69718ba75f5b02f1779362f2222a5ca265202bf95ac58f8c6df31f2743619fa, while this
# release binary hashes
# 61cf690cecc327eb3d9cfa0fcb2555f1a068c580ab59ae2bbd87f15ddd9c2192. The same
# was true at v1.74.4, the version the 2026-09 release ran. The release archive
# is preferred because it is a content-addressed artifact a reader can fetch and
# verify without pulling and unpacking someone's container image.
#
# Safe on a glibc base because the binary is static: Go with CGO disabled needs
# nothing from the base but a kernel. Verified by running it at v1.74.4 and again
# at v1.76.1 (`receipts/observations-v1.76.1/build/observation.md`).

ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE}
USER root
# --checksum makes the digest a precondition of the fetch: a substituted or
# corrupted archive fails the build rather than being unpacked.
ADD --checksum=sha256:76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31 \
    https://downloads.rclone.org/v1.76.1/rclone-v1.76.1-linux-amd64.zip /tmp/rclone.zip
RUN /usr/bin/python3 -m zipfile -e /tmp/rclone.zip /tmp/rclone \
    && install -m 0755 /tmp/rclone/rclone-v1.76.1-linux-amd64/rclone \
        /usr/local/bin/rclone \
    && install -d -o 10001 -g 10001 /data
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /data
