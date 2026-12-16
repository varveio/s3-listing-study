# Observation — prefixes shaped like options, and literal brackets and braces

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It checks that a prefix the adapter accepts but that looks like a
command-line option, or that holds a bracket or brace DataChain does not
expand, reaches the server literally, and that the harness's normalise and
count paths read the product scoped to that prefix.

Date (UTC): 2026-12-16. Same emulator instance and subject container as
[`../adapter-modes/observation.md`](../adapter-modes/observation.md), run
after it. This summary records only the image tag,
`s3study-datachain-0.63.4-install:local`; its image ID is taken from the
adjacent observation, whose summary recorded the ID that tag named on that
run (`sha256:ad88a374…`), and is not recorded here.

## What ran

```sh
uv run --with boto3==1.40.76 python \
  tools/datachain/receipts/observations-0.63.4/option-prefixes/observe_option_prefixes.py \
  s3study-datachain-0.63.4-install:local http://127.0.0.1:4566 datachain-option-prefixes OUT
```

[`observe_option_prefixes.py`](observe_option_prefixes.py) put eleven one-byte
objects into a fresh bucket: `-a/one`, `-a/two`, `--help/one`, `-1/one`,
`--config=x/one`, `--/one`, `-/one`, `=/one`, `x{a}]/one`, `x{}/one` and
`plain/one`. It then ran both modes scoped to each of the nine prefixes `-a/`,
`--help/`, `-1/`, `--config=x/`, `--/`, `-/`, `=/`, `x{a}]/` and `x{}/`, with
the subject's endpoint pointed at a recording proxy on the host that kept each
request's method and target and sent a new request to LocalStack with the same
method, request target (the prefix query parameter included), headers other
than `Host`, and body, and
passed each product to `benchmark.adapters.normalize_to_path` and
`benchmark.adapters.count_rows` with that prefix, the calls the verifier and the
worker make. It also asked the adapter to compile the prefixes `--`, `x{a,b}/`
and `x[a]/`.

## What it showed

[`summary.json`](summary.json) holds each run's argv, exit code, every request
target the proxy saw, the `prefix` values those requests carried, normalised
keys, count and normalised digest, and the three compile results.

- The prefix travels inside the URI argument (`s3://datachain-option-prefixes/--/`
  and so on), never as an argument of its own.
- All eighteen runs exited 0 and sent exactly one request, a `ListObjectsV2`
  `GET` whose `prefix` parameter was the run's prefix, percent-encoded
  (`--%2F`, `x%7Ba%7D%5D%2F`); no run sent a request without it or with
  another prefix.
- Each run normalised exactly the keys under its prefix (two for `-a/`, one
  for the others), never `plain/one` or another prefix's key; each count
  equals its normalised row count; for each prefix the two modes' normalised
  output is byte-identical.
- The adapter refused `--` (it does not end in `/`), `x{a,b}/` (DataChain would
  expand the braces into two prefixes) and `x[a]/` (DataChain would read the
  segment as a pattern), each at compile time.

Kept per run: `stderr.txt`, `normalized.txt` and `native/` as the sink held it,
except that only three of the nine snapshot catalogs are kept (for `-a/`,
`--help/` and `x{a}]/`, read by the adapter tests); [`products.sha256`](products.sha256)
records the digest of every product, kept or not. The run directories are
named by mode and the first eight hex digits of the prefix's SHA-256
(`summary.json` `run_directory`).
