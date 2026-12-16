# syntax=docker/dockerfile:1
# Official s7cmd v1.11.0 Linux x86_64 glibc release archive. The archive is
# pinned by the digest GitHub records for the upstream release asset; no source
# compiler or upstream container is needed for the uniform study image.
ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE}
USER root
ADD --checksum=sha256:52800cd67a511d1b80873b8d736e122c17f6ba40b907875e5d0cf8195a0477e9 \
    https://github.com/nidor1998/s7cmd/releases/download/v1.11.0/s7cmd-1.11.0-linux-glibc2.28-x86_64.tar.gz \
    /tmp/s7cmd.tar.gz
RUN mkdir -p /out \
    && tar xzf /tmp/s7cmd.tar.gz -C /out \
    && install -m 0755 /out/s7cmd /usr/local/bin/s7cmd \
    && install -d -o 10001 -g 10001 /home/s7cmd
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /home/s7cmd
