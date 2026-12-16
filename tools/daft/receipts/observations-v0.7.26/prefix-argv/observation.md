# Observation — prefixes spelled like options, from the adapter to the wire

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It checks, inside the built stage's own interpreter (CPython 3.11.2),
that a prefix which looks like an option reaches the server as the request's
`prefix` exactly as the adapter was given it.

Date (UTC): 2026-12-16.

## What ran

From the repository root:

```sh
uv run python tools/daft/receipts/observations-v0.7.26/prefix-argv/observe_prefix_argv.py \
  s3study-daft-0.7.26-install:local OUT
```

Subject image `s3study-daft-0.7.26-install:local`, image ID
`sha256:3cddc9692d209d9228e2ecaf86a55ff1f788d8acbd85bb2efaa8928386d87205` (see
[`../build/observation.md`](../build/observation.md)). For each prefix,
[`observe_prefix_argv.py`](observe_prefix_argv.py) compiles argv with the
harness's loader and runs the subject exactly as
[`../adapter-modes/observation.md`](../adapter-modes/observation.md) describes,
against a stub endpoint on the host that records every request's method, path
and query, answers a `ListObjectsV2` request with an empty page and anything
else with 404. [`summary.json`](summary.json) holds each case's argv, exit code,
every request the stub received and `stderr_lines`. Raw outputs are not
committed; each case's `raw_outputs` give the SHA-256 and byte size of each.

## Result

| Prefix given to the adapter | Outcome | `prefix` of the listing request the stub received |
| --- | --- | --- |
| (empty) | exit 0, no rows | empty, with `delimiter=/` |
| `--` | refused at compile time: not empty and not ending in `/` | no request |
| `--/` | exit 4 | `--/` |
| `-/` | exit 4 | `-/` |
| `-a/` | exit 4 | `-a/` |
| `--help/` | exit 4 | `--help/` |
| `--prefix=x/` | exit 4 | `--prefix=x/` |
| `=/` | exit 4 | `=/` |
| `-1/` | exit 4 | `-1/` |
| `--output=/x/` | exit 4 | `--output=/x/` |
| `/`, `/a/`, `a//b/` | refused at compile time: Daft's glob would drop the empty fragments and list another prefix | no request |

Then, bypassing the adapter, the launcher itself was run in the image with
argv the adapter never compiles. Each exited 2 before any request reached the
stub: `--prefix=/a/`, `--prefix=a//b/` and `--prefix=/` (the same prefix rule
as the adapter); `--prefix p/ --prefix=` and `--prefix= --prefix p/` (a bare
string-option spelling beside an `=` spelling); and no `--prefix` at all
(argparse's own refusal, also exit 2).

Every prefix the adapter accepted reached the wire unchanged, and no case fell
back to listing the whole bucket. Each non-empty prefix holds no keys on the
stub, so after the empty delimiter page Daft sent one HEAD for the exact key
(for `-a/`, `HEAD /stub-bucket/-a`), which the stub answered 404; Daft then
reported the prefix not found and the launcher exited 4, as designed. The empty
prefix lists the bucket root, which Daft does not report as not found when it is
empty, so that case exited 0.

## Limits

A stub endpoint, not S3: it shows what the subject sent, not how S3 answers.
One run per prefix.
