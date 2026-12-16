# Observation — DataChain 0.63.4 wheel, dependency lock and toolbox stage

[OBS local build] A preserved observation, not a run receipt and not a
benchmark. It records how the pinned wheel was checked, how the dependency
lock was made, and what the environment this entry's toolbox stage installs
reports about itself.

Date (UTC): 2026-12-16.

## Subject artifact

| | |
| --- | --- |
| Wheel | `https://files.pythonhosted.org/packages/60/ed/05a8b1ac0257d9d2c2b285d321026318ed8734c1262c54ccf9bf4ead8eec/datachain-0.63.4-py3-none-any.whl` |
| SHA-256 | `301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995`, the digest PyPI lists for that file (research/report.md § Identity and pin) and the digest of the bytes downloaded here |
| Source | Extracted with `python3 -m zipfile -e`, the wheel's `datachain/` directory and `src/datachain/` of a clone of `datachain-ai/datachain` checked out at tag `0.63.4` (commit `8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257`) compare equal under `diff -rq`. No build attestation or signature was checked: the comparison shows identical package bytes, not how or from what the wheel was built |

## Dependency lock

Upstream ships no lockfile. [`../../../build/requirements.txt`](../../../build/requirements.txt)
was produced with uv 0.12.3 by the command its header records
(`uv pip compile` of `datachain==0.63.4` for CPython 3.11 on
`x86_64-manylinux_2_36`, `--exclude-newer 2026-12-16T00:00:00Z`,
`--generate-hashes`). The resolution held 145 packages, as the research entry
recorded (s3fs 2026.9.0, aiobotocore 3.10.0, botocore 1.43.117, fsspec
2026.9.0, aiohttp 3.14.5); its `datachain==0.63.4` entry, whose hashes include
the wheel digest above, was removed, leaving 144 entries. File SHA-256 at the
time of the build below: `0672afccd3374977d1fb11ef2e6f654e68fd39f31107e612e842aef927903e93`.

## Toolbox stage

Built from this repository's `benchmark/build/Dockerfile` on linux/amd64:

```sh
docker build --platform linux/amd64 --target datachain_install \
  -f benchmark/build/Dockerfile -t s3study-datachain-0.63.4-install:local .
```

Image ID `sha256:ad88a3744a1c35fefee0ad040b19750127d4e57e39c7f8acde8389bc4cc0d892`
(a local build from the committed tree; not pushed). An earlier build,
`sha256:f9af204c…`, differed only in the launcher source file's mode bits
(644 then, 755 now) in the stage's `/tmp/datachain`; the installed tree and
every capture below were identical in both, and every observation in this
directory was re-run on this build. The stage runs `pip install --require-hashes
--no-deps -r requirements.txt`, then `pip install --no-deps` of the wheel, then
`pip check` and an import that asserts the version, all of which exited 0. The
full toolbox image was not built: only this stage was needed to run the
subject.

Captured from that image as uid 10001, each exiting 0:

| File | Command |
| --- | --- |
| [`version.txt`](version.txt) | the venv's Python (`-I`) printing `datachain.__version__`, `sys.version` and the installed versions of s3fs, aiobotocore, botocore, fsspec and aiohttp |
| [`pip-freeze.txt`](pip-freeze.txt) | `/opt/datachain-venv/bin/python -m pip freeze --all` |
| [`pip-check.txt`](pip-check.txt) | `/opt/datachain-venv/bin/python -m pip check` |
| [`launcher-help.txt`](launcher-help.txt) | `/opt/datachain/bin/datachain-list --help` |

pip printed one warning to stderr before each of the two pip commands' output
(its cache directory under `/` is not writable for uid 10001); that line was
removed from the two files and nothing else.

- `version.txt`: DataChain 0.63.4 on Python 3.11.2 (Debian's `python3`
  3.11.2-1+b1 in the shared base), s3fs 2026.9.0, aiobotocore 3.10.0, botocore
  1.43.117, fsspec 2026.9.0, aiohttp 3.14.5.
- `pip-freeze.txt` holds the 144 locked packages at their locked versions
  (`jaraco-functools` appears as `jaraco.functools`), DataChain from the wheel
  file, and the venv's own `pip` 23.0.1 and `setuptools` 66.1.1, which come with
  Debian's `python3-venv` and are not in the lock.
- `/opt/datachain/bin/datachain-list` hashes
  `a4b6ad67ed7a0b6f8109071d14882037d2e1fd1824102c5e44416aac0c65ced9`, the same
  bytes as `build/datachain-list.py`.
- Size on disk (`du -sb`): `/opt/datachain-venv` 958,137,956 bytes,
  `/opt/datachain` 12,612 bytes. This is what the stage adds to the toolbox;
  the closure includes pandas, pyarrow, NumPy, litellm and huggingface_hub.
