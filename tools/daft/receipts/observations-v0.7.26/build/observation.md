# Observation — the Daft v0.7.26 wheel, its lock and the toolbox stage

[OBS local build] A preserved observation, not a run receipt and not a
benchmark. It records how the pinned wheel was checked, how the Python closure
was locked, and what the subject installed by this entry's toolbox stage reports
about itself.

Date (UTC): 2026-12-16.

## The wheel

| | |
| --- | --- |
| Artifact | `https://files.pythonhosted.org/packages/51/b3/b569a3806e64b23d1377adabb7520f0ee91f74cced28f3f244a29eac2cf9/daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl` |
| SHA-256 | `c4e47f5c2bd4d24183c79bee2d8ce340bed0478c6095cd493325d476c02cb01c`, the digest the [research entry](../../../research/onboarding.md#the-subject-to-build) names and PyPI lists for the file |
| Release | v0.7.26, tag commit `aad22b926e340b09449b4bcc61d95d9964473d31` |
| Listing crates in the installed wheel's CycloneDX SBOM | `sbom_listing_crates_and_direct_url` in [`summary.json`](summary.json): `aws-sdk-s3` 1.124.0, `aws-config` 1.8.14, `aws-smithy-runtime` 1.10.2, the versions the tag's `Cargo.lock` resolves |

PyPI serves a publish attestation for the file
(`https://pypi.org/integrity/daft/0.7.26/daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl/provenance`).
Its statement names this file and digest; its publisher is the GitHub workflow
`publish-pypi.yml` of `Eventual-Inc/Daft` in environment `pypi`; its signing
certificate's identity is
`https://github.com/Eventual-Inc/Daft/.github/workflows/publish-pypi.yml@refs/tags/v0.7.26`
with source repository digest `aad22b926e340b09449b4bcc61d95d9964473d31` and
ref `refs/tags/v0.7.26` (read with `openssl x509 -text` from the bundle).
`pypi-attestations verify pypi --repository https://github.com/Eventual-Inc/Daft`
(pypi-attestations 0.0.29, run with `uvx`) on the downloaded wheel printed
`OK`. The build itself checks only the digest: it fetches the wheel with `ADD
--checksum`, so a different file fails the build before pip sees it.

## The lock

Upstream ships no lock for the wheel's Python dependencies. The study's
[`requirements.txt`](../../../build/requirements.txt) was made by `uv pip
compile` (uv 0.12.3) of `daft==0.7.26` for CPython 3.11 on
`x86_64-manylinux_2_28` with `--exclude-newer 2026-12-16 --generate-hashes`,
which resolved `packaging` 26.4, `pyarrow` 25.0.1, `tqdm` 4.67.3 and
`typing-extensions` 4.16.0, the versions the research entry's dry resolution
found. Each lock line keeps only the hash of the one file this platform
installs, taken from PyPI's JSON API and equal to the compiled hash; the Daft
line names the wheel the stage fetched, under its own hash. pip installs the
lock with `--require-hashes --no-deps`. `pip_freeze_all` in
[`summary.json`](summary.json) is what the virtual environment holds afterwards: those five distributions plus
the `pip` and `setuptools` that `python3 -m venv` seeds.

## Toolbox stage

Built from this repository's `benchmark/build/Dockerfile` (the `daft_install`
stage, which runs the same steps as [`../../../build/Dockerfile`](../../../build/Dockerfile))
on linux/amd64:

```sh
docker build --target daft_install -f benchmark/build/Dockerfile \
  -t s3study-daft-0.7.26-install:local .
```

Image ID `sha256:3cddc9692d209d9228e2ecaf86a55ff1f788d8acbd85bb2efaa8928386d87205`
(a local build; not pushed). The full toolbox image was not built: only this
stage was needed to run the subject. Inside the image `/opt/daft/daft_list.py`
hashes `d44f337587c4437a7241abae3bd46b42fd728f44b86bd2ea95ef3f1b1eaea75c`, the
committed launcher's bytes.

Captured from that image as uid 10001 with `--network none`:

```sh
docker run --rm --network none --user 10001:10001 \
  -e DO_NOT_TRACK=1 -e SCARF_NO_ANALYTICS=true -e DAFT_ANALYTICS_ENABLED=0 \
  s3study-daft-0.7.26-install:local /opt/daft-venv/bin/python -I -c '<the probe below>'
docker run --rm --network none --user 10001:10001 s3study-daft-0.7.26-install:local \
  /opt/daft-venv/bin/python -I -m pip freeze --all
docker run --rm --network none --user 10001:10001 s3study-daft-0.7.26-install:local \
  /opt/daft-venv/bin/python -I /opt/daft/daft_list.py --help
```

The probe imported Daft, printed `daft.get_version()` and
`daft.get_build_type()`, called `daft.set_runner_native()` and printed the
runner type and class, and printed each installed distribution's version. All
three exited 0. Their output is held line by line in [`summary.json`](summary.json):
`version_probe_output` (Daft 0.7.26, build type `release`, CPython 3.11.2,
runner `native` / `NativeRunner`), `pip_freeze_all` and `launcher_help`. Raw outputs are not committed as files; the record holds their text and the
image ID they came from.
The SBOM extract was read from the installed `daft-0.7.26.dist-info/sboms/`
in the same image, together with pip's `direct_url.json`, which records the
wheel's hash.
