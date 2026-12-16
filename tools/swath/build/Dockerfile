# syntax=docker/dockerfile:1
#
# Swath v0.6.0 — upstream's published Linux x86_64 release archive, on the
# study's uniform glibc base.
#
# NOT a build from source, and not upstream's container image. The official
# `swath_linux_amd64.tar.gz` asset of the v0.6.0 GitHub release is fetched by
# URL and verified by digest before anything is extracted from it. The digest
# is the one upstream's release `SHA256SUMS` lists for that asset.
#
# How upstream signs the release (its RELEASING.md, "Verifying a release"):
# `SHA256SUMS` covers every asset; each asset and `SHA256SUMS` carry a keyless
# Sigstore (cosign) bundle, `<asset>.sigstore.json`, whose certificate identity
# is the release workflow at the tag,
# https://github.com/varveio/swath/.github/workflows/release.yml@refs/tags/v0.6.0,
# issued by https://token.actions.githubusercontent.com; and GitHub build
# provenance (SLSA v1) is attested for the archives and `SHA256SUMS`. When this
# recipe was written, `sha256sum --check` of the asset against `SHA256SUMS`,
# `cosign verify-blob` (cosign v3.1.4) of both `SHA256SUMS` and this archive
# against their bundles, and `gh attestation verify` of both against
# `--repo varveio/swath` with that certificate identity all passed; the
# attestation names source commit 4428c7ce12e173acc46a7c6965e776a58f4f7c70 at
# refs/tags/v0.6.0. The build itself checks only the digest below.
#
# The archive holds `swath`, `LICENSE`, `NOTICE` and `THIRD_PARTY_NOTICES` at
# its root. Only `swath` is installed. The binary is static (Go, CGO disabled),
# so it needs nothing from the base image but a kernel and CA certificates.

ARG SHARED_BASE_IMAGE
FROM ${SHARED_BASE_IMAGE}
USER root
# --checksum makes the digest a precondition of the fetch: a substituted or
# corrupted archive fails the build rather than being unpacked.
ADD --checksum=sha256:6d824dc1a9d590191d50138a5f1b0accc90fca0311a70a4410dc3a68b30649f1 \
    https://github.com/varveio/swath/releases/download/v0.6.0/swath_linux_amd64.tar.gz \
    /tmp/swath.tar.gz
RUN mkdir -p /tmp/swath \
    && tar xzf /tmp/swath.tar.gz -C /tmp/swath swath \
    && install -D -m 0755 /tmp/swath/swath /opt/swath/swath
ARG TOOL_BUILD_SHA256
LABEL io.varve.s3-listing-study.tool-build-sha256="${TOOL_BUILD_SHA256}"
USER 10001:10001
WORKDIR /opt/swath
