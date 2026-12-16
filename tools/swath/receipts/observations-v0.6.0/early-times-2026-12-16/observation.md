# Observation — objects in years 0000, 0001 and 0987, and outside 0000–9999

[OBS local adapter run] A preserved observation, not a run receipt and not a
benchmark. Toolbox-stage image resolved to
`sha256:3052164804dfbf1b8281bad3efaa8ab37e5a4f8b14d0047fb5c8caa5ad5d1a17`
(`image_id` in [`summary.json`](summary.json)). No timing claim.

Date (UTC): 2026-12-16.

## Why a fake endpoint

S3 emulators stamp LastModified with their own clock. To see what the release
binary writes for early and out-of-range years, [`fake_s3.py`](fake_s3.py)
answers ListObjectsV2 on the loopback interface with objects whose
LastModified values it chooses. Under `t/`: `0001-01-01T00:30:00+01:00` (an
instant in year 0000 UTC), `0001-01-01T00:00:00.000Z`,
`0987-01-01T11:11:12.456Z` and `2026-12-16T12:00:00.000Z`. Under `u/`:
`0000-01-01T00:30:00+01:00` and `9999-12-31T23:30:00-01:00`, whose UTC years
are -1 and 10000. Every request the endpoint received is in
[`requests.txt`](requests.txt).

## What ran

From the repository root, inside its uv environment:

```sh
python tools/swath/receipts/observations-v0.6.0/early-times-2026-12-16/observe_early_times.py \
  s3study-swath-v0.6.0-install:local 4599 OUT
```

The harness's path, as in the other observations: argv and environment
compiled by the capsule for each prefix, the subject in the image with the
sink at `/sink`, then `count_rows` and `normalize_to_path`. Each run's sink,
stderr and normalized output are under `<t|u>/<mode>/`.

| Prefix | Mode | Subject exit | `normalize` and `count_rows` |
| --- | --- | --- | --- |
| `t/` | all three | 0 | 4 rows each |
| `u/` | `list-tsv`, `list-tsv-zst` | 0 | both refuse: `last_modified is not a Swath UTC time: '-0001-12-31T23:30:00.000000Z'` |
| `u/` | `list-dataset` | 0 | both refuse: `last_modified -62167221000000000 is outside the years 0000 to 9999` |

- Under `t/`, the binary wrote the year-0000 object as
  `0000-12-31T23:30:00.000000Z` in TSV and as the equivalent Parquet
  microseconds in the dataset; the three normalized outputs are byte-identical
  and carry `0000-12-31T23:30:00Z`, `0001-01-01T00:00:00Z`,
  `0987-01-01T11:11:12Z` and `2026-12-16T12:00:00Z`.
- Under `u/`, every mode exited 0 with a complete report. The TSV holds
  `-0001-12-31T23:30:00.000000Z` and `10000-01-01T00:30:00.000000Z`, which the
  five-field contract's four-digit year cannot represent, and the dataset the
  equivalent microseconds; both paths refuse each product, for the same
  reason within a mode.

## Limits

An endpoint written for this observation, not S3 or an emulator of it: it
serves one page per prefix and answers every bucket alike. Nothing here is
about listing behaviour.

The script also leaves an empty `stdout.log` beside each dataset run, the file the dataset mode's count is handed; it is not kept.
