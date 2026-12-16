# Observation — Swath v0.6.0 release artifact and toolbox stage

[OBS local build] A preserved observation, not a run receipt and not a
benchmark. It records how the v0.6.0 release archive was checked and what the
binary installed by this capsule's toolbox stage reports about itself.

Date (UTC): 2026-12-16.

## Release artifact

| | |
| --- | --- |
| Asset | `https://github.com/varveio/swath/releases/download/v0.6.0/swath_linux_amd64.tar.gz` |
| SHA-256 | `6d824dc1a9d590191d50138a5f1b0accc90fca0311a70a4410dc3a68b30649f1` |
| Upstream checksum file | [`SHA256SUMS`](SHA256SUMS), the release's own asset, byte for byte |
| Binary in the archive (`swath`) | SHA-256 `8a12ba085743a8acd300f405e3e5e769d741183e1ee1a6ecef3da3880f8c7cbe`, ELF x86-64, statically linked |

Checks run against the downloaded assets, in the order upstream's
`RELEASING.md` § "Verifying a release" gives them. Every one exited 0.

```sh
IDENTITY="https://github.com/varveio/swath/.github/workflows/release.yml@refs/tags/v0.6.0"
ISSUER=https://token.actions.githubusercontent.com
sha256sum --check --ignore-missing SHA256SUMS            # swath_linux_amd64.tar.gz: OK
cosign verify-blob --bundle SHA256SUMS.sigstore.json \
  --certificate-identity "$IDENTITY" --certificate-oidc-issuer "$ISSUER" SHA256SUMS
cosign verify-blob --bundle swath_linux_amd64.tar.gz.sigstore.json \
  --certificate-identity "$IDENTITY" --certificate-oidc-issuer "$ISSUER" swath_linux_amd64.tar.gz
gh attestation verify SHA256SUMS --repo varveio/swath --cert-identity "$IDENTITY"
gh attestation verify swath_linux_amd64.tar.gz --repo varveio/swath --cert-identity "$IDENTITY"
```

Tools: cosign v3.1.4 (official release binary, checked against that release's
`cosign_checksums.txt`), gh 2.97.0. The archive's attestation is SLSA build
provenance v1 whose certificate names source repository digest
`4428c7ce12e173acc46a7c6965e776a58f4f7c70` at `refs/tags/v0.6.0`.

## Toolbox stage

Built from this repository's `benchmark/build/Dockerfile` (the stage that
installs this capsule's archive, identical in content to `../../../build/Dockerfile`)
on linux/amd64:

```sh
docker build --target swath_install -f benchmark/build/Dockerfile \
  -t s3study-swath-v0.6.0-install:local .
```

When this observation was made the capsule was registered provisionally as
`swath-go` and the stage was named `swath_go_install`; its instructions are
the ones the `swath_install` stage now carries, so the name is the only
difference.

Image ID `sha256:67df2e4d5d434482b0cc1c1fababb3f0e2b592f4920fef5cecd5b6ab3d041520`
(a local build; not pushed). The full toolbox image was not built: only this
stage was needed to run the subject, and the other stages are outside this
capsule. Inside the image `/opt/swath/swath` hashes
`8a12ba085743a8acd300f405e3e5e769d741183e1ee1a6ecef3da3880f8c7cbe`, the
archive's binary.

Captured from that image as uid 10001:

```sh
docker run --rm --user 10001:10001 s3study-swath-v0.6.0-install:local /opt/swath/swath --version
docker run --rm --user 10001:10001 s3study-swath-v0.6.0-install:local /opt/swath/swath list --help
```

Both exited 0; their combined stdout and stderr are [`version.txt`](version.txt) and
[`list-help.txt`](list-help.txt). `list --help` is byte-identical to the same
binary's output run directly from the extracted archive.
