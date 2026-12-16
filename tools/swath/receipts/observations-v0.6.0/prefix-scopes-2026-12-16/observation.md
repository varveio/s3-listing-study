# Observation — every mode over an empty prefix and a populated prefix

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. Same endpoint, bucket and harness path as
[`../adapter-modes/observation.md`](../adapter-modes/observation.md). The image
was given by its local tag `s3study-swath-v0.6.0-install:local`; this run's
summary did not record the tag's resolved ID, which the reproduction below
does. The bucket had been repopulated by `../adapter-modes/populate.py`; the
run read the committed `../adapter-modes/keys.jsonl`, and what it relies on is
the prefix keys it checked, recorded in [`summary.json`](summary.json). No
timing claim.

Date (UTC): 2026-12-16T14:35Z.

## What ran

From the repository root, inside its uv environment (the script resolves the
adapter as `tools/swath/adapter` from the working directory):

```sh
python tools/swath/receipts/observations-v0.6.0/prefix-scopes-2026-12-16/observe_prefixes.py \
  s3study-swath-v0.6.0-install:local http://127.0.0.1:4566 swath-adapter-fixture \
  tools/swath/receipts/observations-v0.6.0/adapter-modes/keys.jsonl OUT
```

[`observe_prefixes.py`](observe_prefixes.py) runs each mode with the target
prefix `nothing-here/` (no key starts with it) and with `data/d01/` (30
keys), compiling argv and environment through the harness's loader with that
prefix, then hands the prefix to both `count_rows` and `normalize`. The exact
argv, environment, exit code, keys, run-report outcome, manifest scope and
every sink file's SHA-256 are in [`summary.json`](summary.json); each run's
sink is kept under `<empty|keys>/<mode>/native/` with its `stderr.txt` and
`normalized.txt`.

| Prefix | Mode | Exit | Rows normalized | `count_rows` | Report outcome |
| --- | --- | --- | --- | --- | --- |
| `nothing-here/` | `list-tsv` | 0 | 0 | 0 | `written`, complete, `end_of_scope` |
| `nothing-here/` | `list-tsv-zst` | 0 | 0 | 0 | `written`, complete, `end_of_scope` |
| `nothing-here/` | `list-dataset` | 0 | 0 | 0 | `committed`, complete, `end_of_scope` |
| `data/d01/` | `list-tsv` | 0 | 30 | 30 | `written`, complete, `end_of_scope` |
| `data/d01/` | `list-tsv-zst` | 0 | 30 | 30 | `written`, complete, `end_of_scope` |
| `data/d01/` | `list-dataset` | 0 | 30 | 30 | `committed`, complete, `end_of_scope` |

- Over `nothing-here/` every mode printed `swath: warning: no key starts with
  "nothing-here/"` on stderr and exited 0. `list-tsv` wrote the header line
  alone (103 bytes, `output.text.rows` 0, `bytes` 103); `list-tsv-zst` wrote one
  93-byte Zstandard file holding that header; `list-dataset` committed a
  manifest whose `parts` list is empty, with no `data/` directory and no
  `cuts.txt`. All three normalize to nothing.
- Over `data/d01/` the 30 keys in every mode equal the populated keys under
  that prefix, as full bucket keys.
- In both cases the report's `invocation.source` and the manifest's
  `source.uri` are `s3://swath-adapter-fixture/<prefix>`, with
  `scope` `{"kind": "prefix", "prefix": "<prefix>"}` and `source.container`
  the bucket: the form the normalizer's scope check requires.

## Limits

As for the adapter-modes observation: LocalStack, not AWS S3; unsigned only;
nothing here exercises signing, the replay server, throttling, spilling,
scale, or real-S3 behaviour.

## Reproduced

Re-run once from the repository root by
[`../reproduce.py`](../reproduce.py), after a fresh repopulation: every run's
argv, environment, exit code, row counts, keys and report outcome equal this
summary's, with the image resolved to
`sha256:3052164804dfbf1b8281bad3efaa8ab37e5a4f8b14d0047fb5c8caa5ad5d1a17` and a
repopulated key list byte-identical to the committed one —
[`../reproduced-2026-12-16.json`](../reproduced-2026-12-16.json).

The script also leaves an empty `stdout.log` beside each dataset run, the file the dataset mode's count is handed; it is not kept.
