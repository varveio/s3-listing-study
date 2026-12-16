# Observation — the s7cmd v1.11.0 recipe, built and asked for its version and help

NOT A RECEIPT. Direct `docker` calls on the study maintainer's workstation, not through the
benchmark worker: no attempt record, no toolbox build, no secret-scan pipeline. It establishes what
binary the capsule's recipe installs and what its `ls` surface is; it says nothing about listing
behaviour.

Date (UTC)    : 2026-12-16
Box           : x86_64, 4 vCPU, Linux 7.0.0-1017-gcp, Docker 29.7.2
Artifact      : https://github.com/nidor1998/s7cmd/releases/download/v1.11.0/s7cmd-1.11.0-linux-glibc2.28-x86_64.tar.gz
Artifact sha256: 52800cd67a511d1b80873b8d736e122c17f6ba40b907875e5d0cf8195a0477e9
                 (= the digest GitHub records for the release asset, = the release's own
                 `.sha256` file, = `sha256sum` of the downloaded bytes; `ADD --checksum` enforces it)
Archive member: `s7cmd`, 29,845,040 bytes (the archive's only member)
Binary sha256 : eaf52f174990eb4f7f6c23a7ec3bc7313d83fffca0a49fc68e07c8ab19ffdc8f  /usr/local/bin/s7cmd

Images built (local, never pushed; image IDs, not registry digests):

| Build | Command | Image ID |
| --- | --- | --- |
| toolbox base stage | `docker build --target runtime_base -f benchmark/build/Dockerfile benchmark/build` | `sha256:057bea46fec7513798675fd6dd1d411b483252e2a45ef62585ae94e2933702e4` |
| toolbox `s7cmd_install` stage | `docker build --target s7cmd_install -f benchmark/build/Dockerfile benchmark/build` | `sha256:6c07b6f46561238149a472151da4a4f0165943e9dbc0b0779bb66cb3c828cd1d` |
| capsule recipe | `docker build --build-arg SHARED_BASE_IMAGE=<toolbox base stage> tools/s7cmd/build` | `sha256:7fd16fe301b74b6c3ca5ff2f197eaaf058fbf6181279eeb7d503a60b94472f70` (user `10001:10001`, workdir `/home/s7cmd`) |

The full toolbox (all eleven subjects) was not built for this observation.

## `s7cmd --version`

```text
s7cmd 1.11.0 (1cb6a67a x86_64-unknown-linux-gnu), rustc 1.100.1 (20ddd0171 2026-11-25)
```

Exit 0. `1cb6a67a` is the prefix of the `v1.11.0` tag commit,
`1cb6a67a8cc1a04221e848c61f5c79006c1d7a2b`.

## `s7cmd ls --version`

```text
error: unexpected argument '--version' found

  tip: a similar argument exists: '--all-versions'

Usage: s7cmd ls --all-versions [TARGET]

For more information, try '--help'.
```

Exit 2. s7cmd 1.10.0 removed the per-subcommand `--version`.

## `s7cmd ls --help`

Captured in full in [`ls-help.txt`](ls-help.txt) (395 lines, exit 0). Against the v1.5.0 capture,
[`../../smoke/_build/help-and-version.txt`](../../smoke/_build/help-and-version.txt), the only
differences are:

- the positional `[TARGET]` no longer lists `[env: TARGET=]`;
- `-V, --version` is gone;
- `--filter-smaller-size` / `--filter-larger-size` gained the sentence "A suffix ending in a
  lowercase b means bits, not bytes (e.g. 8Mb = 1MB).";
- `TARGET_ACCESS_KEY`, `TARGET_SECRET_ACCESS_KEY` and `TARGET_SESSION_TOKEN` are listed without the
  trailing `=` (their values are hidden).

Every flag the capsule's command adapter emits is present: `-r`, `-v`, `--disable-color-tracing`,
`--tsv`, `--show-storage-class`, `--show-etag`, `--json`, `-1`, `--no-sort`, `--all-versions`,
`--max-depth`, `--max-parallel-listings`, `--max-parallel-listing-max-depth`,
`--target-no-sign-request`, `--target-region`, `--target-endpoint-url`,
`--target-force-path-style`, `--connect-timeout-milliseconds`, `--aws-max-attempts`. The printed
defaults are unchanged: `--max-parallel-listings` 64, `--max-parallel-listing-max-depth` 2,
`--object-listing-queue-size` 200000, `--parallel-sort-threshold` 1000000, `--aws-max-attempts` 10,
`--initial-backoff-milliseconds` 100, `--max-keys` 1000.
