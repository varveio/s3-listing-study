# Observation — prefixes shaped like options

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. It checks that a prefix the adapter accepts but that looks like a
command-line option reaches DataChain literally, and that the harness's
normalise and count paths read the product scoped to that prefix.

Date (UTC): 2026-12-16. Same subject image, emulator and subject container as
[`../adapter-modes/observation.md`](../adapter-modes/observation.md).

## What ran

```sh
uv run --with boto3==1.40.76 python \
  tools/datachain/receipts/observations-0.63.4/option-prefixes/observe_option_prefixes.py \
  s3study-datachain-0.63.4-install:local http://127.0.0.1:4566 datachain-option-prefixes OUT
```

[`observe_option_prefixes.py`](observe_option_prefixes.py) put six one-byte
objects into a fresh bucket, `-a/one`, `-a/two`, `--help/one`, `-1/one`,
`--config=x/one` and `plain/one`, then ran both modes scoped to each of the
prefixes `-a/`, `--help/`, `-1/` and `--config=x/`, and passed each product to
`benchmark.adapters.normalize_to_path` and `benchmark.adapters.count_rows`
with that prefix, the calls the verifier and the worker make.

## What it showed

[`summary.json`](summary.json) holds each run's argv, exit code, normalised
keys, count and normalised digest.

- The prefix never travels as an argument of its own: argv carries it inside
  the URI, `s3://datachain-option-prefixes/-a/` and so on, after the mode.
- All eight runs exited 0. Each normalised exactly the keys under its prefix
  (2, 1, 1 and 1), never `plain/one` or another prefix's key, and each count
  equals its normalised row count.
- For each prefix the two modes' normalised output is byte-identical.

Kept per run: `stderr.txt`, `normalized.txt` and, for the stream mode, the
product `listing.tsv`. The snapshot catalogs are not kept; their normalised
views are. The empty `stdout.txt` each snapshot run's count was handed is not
kept either.
