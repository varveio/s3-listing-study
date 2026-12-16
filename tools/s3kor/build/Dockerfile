# syntax=docker/dockerfile:1
# Official s3kor v0.2.2 Linux amd64 GoReleaser archive. Upstream publishes no
# container, but it does publish this binary distribution; use it instead of
# rebuilding the same tag from source.
ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE}
USER root
ADD --checksum=sha256:d0ac96d21d0922d8551274b33285a754b19d2c08f946ba8e7b1446e228e01b92 \
    https://github.com/sethkor/s3kor/releases/download/v0.2.2/s3kor_0.2.2_Linux_amd64.tar.gz \
    /tmp/s3kor.tar.gz
RUN mkdir -p /out \
    && tar xzf /tmp/s3kor.tar.gz -C /out s3kor \
    && install -m 0755 /out/s3kor /usr/local/bin/s3kor
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /
