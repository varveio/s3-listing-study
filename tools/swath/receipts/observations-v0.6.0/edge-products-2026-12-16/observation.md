# Observation — real products at three edges: a dash prefix, a TAB key, many parts

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. Same LocalStack endpoint (tag `localstack/localstack:4.8.1`, image ID and start command in
[`../adapter-modes/observation.md`](../adapter-modes/observation.md)) and
toolbox-stage image, resolved to
`sha256:3052164804dfbf1b8281bad3efaa8ab37e5a4f8b14d0047fb5c8caa5ad5d1a17`
(recorded in [`summary.json`](summary.json) as `image_id`). No timing claim.

Date (UTC): 2026-12-16.

## What ran

From the repository root, inside its uv environment with boto3 1.40.76:

```sh
python tools/swath/receipts/observations-v0.6.0/edge-products-2026-12-16/observe_edges.py \
  s3study-swath-v0.6.0-install:local http://127.0.0.1:4566 swath-edge-fixture OUT
```

[`observe_edges.py`](observe_edges.py) creates the bucket with the keys its
`KEYS` table names (also in `summary.json`) and lists three prefixes through
the harness's own path: argv and environment compiled by the capsule with the
prefix, the subject in the image with the sink at `/sink`, then
`benchmark.adapters.count_rows` and `benchmark.adapters.normalize_to_path`,
which invokes `normalize.py MODE PREFIX --input|--dataset …` as the harness
does. Each run's sink, stderr and normalized output are kept under
`<dash-a|tab|many>/<mode>/`; argv, environment, exit code, outcomes, report
outcome, part names and every sink file's SHA-256 are in `summary.json`.

| Prefix | Mode | Subject exit | `normalize` | `count_rows` |
| --- | --- | --- | --- | --- |
| `-a/` | `list-tsv` | 0 | 3 rows | 3 |
| `-a/` | `list-tsv-zst` | 0 | 3 rows | 3 |
| `-a/` | `list-dataset` | 0 | 3 rows | 3 |
| `tab/` | `list-tsv` | 0 | refused: key contains TAB | refused: key contains TAB |
| `tab/` | `list-tsv-zst` | 0 | refused: key contains TAB | refused: key contains TAB |
| `tab/` | `list-dataset` | 0 | refused: key contains TAB | refused: key contains TAB |
| `many/` | `list-dataset` + `--part-max-rows 100` | 0 | 250 rows | 250 |

- `swath list s3://swath-edge-fixture/-a/` parses: the prefix sits inside the
  address, and every mode exited 0 with report outcome `written` or
  `committed`. The normalizer receives `-a/` as the prefix through the
  harness's argv.
- The bucket accepted a key holding a TAB byte (`tab/with<TAB>tab`). Swath
  listed it in every mode (TSV writes it as `\t`; the dataset stores the byte);
  both of the adapter's paths read the row and refused it at the contract,
  which cannot carry a TAB. The dataset's digests and footer are Swath's own.
- `--part-max-rows 100`, a subject option the capsule does not expose,
  appended to the compiled argv only to obtain a multi-part dataset at this
  size: three parts `data/part-00000.parquet` to `data/part-00002.parquet`,
  read part by part, 250 rows.

## Limits

LocalStack, not AWS S3; unsigned only; no signing, replay server, throttling,
spilling, scale or real-S3 behaviour.

The script also leaves an empty `stdout.log` beside each dataset run, the file the dataset mode's count is handed; it is not kept.
