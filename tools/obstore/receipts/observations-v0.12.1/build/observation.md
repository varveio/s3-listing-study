# Observation — obstore 0.12.1 wheel closure and toolbox stage

[OBS local build] A preserved observation, not a run receipt and not a
benchmark. It records how the two wheels of the subject's closure were checked
and what the toolbox stage that installs them reports about itself.

Date (UTC): 2026-12-16.

## Artifacts

| | |
| --- | --- |
| Subject wheel | `obstore-0.12.1-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`, from `files.pythonhosted.org` |
| Its SHA-256 | `d31b255aec88d37636d374a651f5efc684c89716ab64dea6ac89d75801933af2` |
| Dependency wheel | `typing_extensions-4.16.0-py3-none-any.whl`, from `files.pythonhosted.org` |
| Its SHA-256 | `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8` |

Both digests are the ones PyPI's JSON API (`/pypi/obstore/0.12.1/json`,
`/pypi/typing-extensions/json`) published for those files on 2026-12-16, and
both files re-hashed to them after download. The subject digest is also the one
the research entry recorded. The wheel's `METADATA` declares one runtime
dependency, `typing-extensions ; python_full_version < '3.13'`, and
`Requires-Python: >=3.11`; the toolbox Python is 3.11.2, so the closure is
those two files. typing-extensions 4.16.0 was the latest release that day;
obstore states no bound on it. Upstream publishes no lock for the library, so
[`../../../build/requirements.txt`](../../../build/requirements.txt) is the
study's: both files by exact version and hash, installed with
`--no-index --find-links --require-hashes --no-deps`, so pip verifies each hash
again and can fetch nothing else.

PyPI's attestations for the wheel and the upstream release workflow's
provenance were not checked; the digest is the only check the build makes.

## Toolbox stage

Built from this repository's `benchmark/build/Dockerfile` (the stage that
installs this capsule's closure, identical in content to
`../../../build/Dockerfile`) on linux/amd64:

```sh
docker build --platform=linux/amd64 --target obstore_install \
  -f benchmark/build/Dockerfile -t s3study-obstore-0.12.1-install:local .
```

Image ID `sha256:f2fcfbb09564aa2b2e6a6967eea5557aad9a3163ffc8eba01004235f730d9958`
(a local build; not pushed; every observation under this directory ran on it).
Rebuilding the stage later from the same inputs gave a different local image ID,
since the local exporter also writes an attestation manifest, and a
byte-identical `version.txt`. The stage's own last step imports the package
and fails the build unless it reports obstore 0.12.1 over object_store 0.14.2.
The full toolbox image was not built: only this stage was needed to run the
subject.

[`version.txt`](version.txt) is the output of [`capture.sh`](capture.sh) run
against that image: the versions the installed package reports
(`obstore 0.12.1`, `_object_store_version 0.14.2`, `_object_store_source
registry+https://github.com/rust-lang/crates.io-index`, Python 3.11.2), the
virtual environment's package list (obstore 0.12.1 and typing_extensions
4.16.0 beside the venv's own pip and setuptools), the SHA-256 of the launcher
and of both fetched wheels inside the image, and the launcher's `--help`. The
launcher in the image hashes
`a5fd6da2624ec4a63cdc42e9ad800470fe4c78ffae0cd3f50d939c3b2331abf5`, the
committed `tools/obstore/build/obstore_list.py` at the time of these
observations.
