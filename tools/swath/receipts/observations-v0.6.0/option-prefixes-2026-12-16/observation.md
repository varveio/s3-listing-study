# Observation — prefixes spelled like the normalizer's own options

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. Same LocalStack endpoint and toolbox-stage image as
[`../edge-products-2026-12-16/observation.md`](../edge-products-2026-12-16/observation.md),
resolved to `sha256:3052164804dfbf1b8281bad3efaa8ab37e5a4f8b14d0047fb5c8caa5ad5d1a17`
(`image_id` in [`summary.json`](summary.json)). No timing claim.

Date (UTC): 2026-12-16.

## What ran

From the repository root, inside its uv environment with boto3 1.40.76:

```sh
python tools/swath/receipts/observations-v0.6.0/option-prefixes-2026-12-16/observe_option_prefixes.py \
  s3study-swath-v0.6.0-install:local http://127.0.0.1:4566 swath-option-fixture OUT
```

[`observe_option_prefixes.py`](observe_option_prefixes.py) is
`../edge-products-2026-12-16/observe_edges.py` with its key table and cases
replaced: the bucket holds `--input/a`, `--dataset/a`, `--config/a`,
`--config=x/a`, `--help/a` and `-h/a`, and every mode lists each of the
prefixes `--input`, `--dataset`, `--config`, `--help`, `-h` and `--config=x/`
through the harness's path, ending in `count_rows` and `normalize_to_path`
(`normalize.py MODE PREFIX --input|--dataset …`). Each run's sink, stderr and
normalized output are under `opt-<name>/<mode>/`; argv, outcomes and sink
hashes are in `summary.json`.

All 18 runs exited 0 with a complete report whose `invocation.source` is
`s3://swath-option-fixture/<prefix>`, and in each both `normalize` and
`count_rows` returned the prefix's keys: one row, or two for `--config`
(`--config/a` and `--config=x/a`). The normalizer received every one of these
strings as the prefix, not as an option.

## Limits

LocalStack, not AWS S3; unsigned only. These products exist to test the
normalizer's argument handling; nothing here is about listing behaviour.

The script also leaves an empty `stdout.log` beside each dataset run, the file the dataset mode's count is handed; it is not kept.
