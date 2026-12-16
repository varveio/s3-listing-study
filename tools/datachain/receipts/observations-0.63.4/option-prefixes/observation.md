# Observation — prefixes shaped like options, and literal brackets and braces

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It checks that a prefix the adapter accepts but that looks like a
command-line option, or that holds a bracket or brace DataChain does not
expand, reaches the server literally, and that the harness's normalise and
count paths read the product scoped to that prefix.

Date (UTC): 2026-12-16. The same emulator instance as
[`../adapter-modes/observation.md`](../adapter-modes/observation.md), run after
it, and the same subject container configuration, each run in a new container.
This capture recorded the image tag only,
`s3study-datachain-0.63.4-install:local`, not the image ID it named.

## What ran

```sh
uv run --with boto3==1.40.76 python \
  tools/datachain/receipts/observations-0.63.4/option-prefixes/observe_option_prefixes.py \
  s3study-datachain-0.63.4-install:local http://127.0.0.1:4566 datachain-option-prefixes OUT
```

[`observe_option_prefixes.py`](observe_option_prefixes.py) put eleven one-byte
objects into a fresh bucket: `-a/one`, `-a/two`, `--help/one`, `-1/one`,
`--config=x/one`, `--/one`, `-/one`, `=/one`, `x{a}]/one`, `x{}/one` and
`plain/one`. It then ran both modes scoped to each of the nine prefixes in the
table below, with the subject's endpoint pointed at a recording proxy on the
host. The proxy kept each request's method and request target and sent a new
request to LocalStack with that method and request target (the prefix query
parameter included); only those two are claimed to reach LocalStack unchanged.
Each product was passed to `benchmark.adapters.normalize_to_path` and
`benchmark.adapters.count_rows` with that prefix, the calls the verifier and
the worker make. The script also asked the adapter to compile the prefixes
`--`, `x{a,b}/` and `x[a]/`.

## What it showed

[`summary.json`](summary.json) is the record: per run the mode, prefix, argv,
exit code, every request target the proxy saw, the `prefix` values those
requests carried, the normalised keys, count and normalised-output SHA-256,
and under `outputs` the byte size and SHA-256 of the normalised output,
stderr and stdout (the product in stream mode, empty in snapshot mode); `subject_command` is the
container command the script builds, and `compile_refusals` the three compile
results. Each snapshot run's `catalog` holds the catalog file's SHA-256; for
`-a/`, `--help/` and `x{a}]/` it also holds the catalog's size and what was
read from it (dataset, version and project rows, listing table name, DDL and
row count). Raw outputs are not committed; they are identified by the digests
in the record. `run_directory` names each run by mode and the first eight hex
digits of the prefix's SHA-256.

| Prefix | `prefix` sent (both modes) | Requests per run | Exit (stream, snapshot) | Keys normalised (both modes) | Count (stream, snapshot) | Normalised SHA-256 (both modes) |
| --- | --- | ---: | --- | --- | --- | --- |
| `-a/` | `-a%2F` | 1 | 0, 0 | `-a/one`, `-a/two` | 2, 2 | `a99a1e30…` |
| `--help/` | `--help%2F` | 1 | 0, 0 | `--help/one` | 1, 1 | `462f2f59…` |
| `-1/` | `-1%2F` | 1 | 0, 0 | `-1/one` | 1, 1 | `aabd19cb…` |
| `--config=x/` | `--config%3Dx%2F` | 1 | 0, 0 | `--config=x/one` | 1, 1 | `0be508ca…` |
| `--/` | `--%2F` | 1 | 0, 0 | `--/one` | 1, 1 | `268fd39c…` |
| `-/` | `-%2F` | 1 | 0, 0 | `-/one` | 1, 1 | `18474ee3…` |
| `=/` | `%3D%2F` | 1 | 0, 0 | `=/one` | 1, 1 | `97c07ab6…` |
| `x{a}]/` | `x%7Ba%7D%5D%2F` | 1 | 0, 0 | `x{a}]/one` | 1, 1 | `3d87dd78…` |
| `x{}/` | `x%7B%7D%2F` | 1 | 0, 0 | `x{}/one` | 1, 1 | `54b6db0b…` |
| `--` | — | — | refused at compile time | — | — | — |
| `x{a,b}/` | — | — | refused at compile time | — | — | — |
| `x[a]/` | — | — | refused at compile time | — | — | — |

- The prefix travels inside the URI argument (`s3://datachain-option-prefixes/--/`
  and so on), never as an argument of its own.
- All eighteen runs exited 0 and sent exactly one request, a `ListObjectsV2`
  `GET` whose `prefix` parameter was the run's prefix, percent-encoded; no run
  sent a request without it or with another prefix.
- Each run normalised exactly the keys under its prefix, never `plain/one` or
  another prefix's key; each count equals its normalised row count; for each
  prefix the two modes' normalised output is byte-identical.
- The adapter refused `--` (it does not end in `/`), `x{a,b}/` (DataChain would
  expand the braces into two prefixes) and `x[a]/` (DataChain would read the
  segment as a pattern), each at compile time.
