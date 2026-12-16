# Observation — s3kor v0.2.2 image identity and CLI surface

NOT A RECEIPT. Direct `docker` calls on the study maintainer's workstation, not through the
benchmark worker: no attempt record and no secret-scan pipeline. It records which binary the
capsule's build recipe installs and what that binary says about itself.

Date (UTC)    : 2026-12-16T11:50Z
Build         : `docker build --target s3kor_install -t s3kor-retarget:v0.2.2 -f benchmark/build/Dockerfile .`
                at this repository's commit `666ec62` with the v0.2.2 pin applied (the toolbox's s3kor stage alone)
Local image   : sha256:cd53bb3d2abf99ecb82bd65ab918ec436791f58e2f495804c9f7ffdd3018ff7a (amd64; local stage build, never pushed)
Artifact      : https://github.com/sethkor/s3kor/releases/download/v0.2.2/s3kor_0.2.2_Linux_amd64.tar.gz
                sha256 d0ac96d21d0922d8551274b33285a754b19d2c08f946ba8e7b1446e228e01b92 (hashed locally after download;
                equal to the GitHub asset digest and to the release's checksums.txt line)
Binary        : /usr/local/bin/s3kor sha256 e60e8b6deba67fbc30ddfa249b58a05ebaba6f78e9e8bd3eacbbffdca9c1e26d
                (equal to the `s3kor` member of the archive, hashed on the host)
Box           : x86_64, 4 cores, Linux 7.0.0-1017-gcp, Docker 29.7.2

`--version` self-reports `0.2.2 f6531dcc7d4d63e1be856025a2adbd9ec37b3e28 2026-12-15T15:25:19Z`:
the GoReleaser ldflags version, full commit and commit date. [`help.txt`](help.txt) holds the
verbatim output and exit status of `s3kor --version`, `s3kor --help`, `s3kor ls --help` and
`s3kor help ls`, each run as `docker run --rm s3kor-retarget:v0.2.2 /usr/local/bin/s3kor <args>`.

Flags the adapter emits, checked against `ls --help`: `ls`, `--all-versions`, `--region`,
`--custom-endpoint-url` — all present. New on `ls`: `-c, --concurrent=30`. New global:
`--log-file=PATH`; `-h` is now an alias of `--help`.
