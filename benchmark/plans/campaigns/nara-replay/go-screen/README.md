# NARA SeekParquet fixture: conversion audit

The [NARA rung](nara-1950-census.yaml) beside this page serves a SeekParquet
dataset converted from the NARA fixture of the `2026-09-scale-diagnostics`
release, the same way as the FourCast screen's dataset
([its audit](../../fourcast-replay/go-screen/README.md)). The checks were re-run
on 2026-12-16 from clean downloads of both fixtures, with DuckDB; they are
local checks, not committed run records.

## Source and original fixture

| | |
| --- | --- |
| bucket | `nara-1950-census`, `us-east-2`, whole bucket |
| fixture id | `nara-1950-census/current-eba31d9` |
| fixture digest | `48468b7c1ea8bf657fcb089dbcb1d940d3af62b748a7cb66f6dccc8876905db4`, recomputed over the sorted `name<TAB>size<TAB>sha256` manifest rows |
| parts | `part-00000` 75,632,567 bytes `9c41ddac…`; `part-00001` 79,154,638 bytes `d568ee01…`; `part-00002` 84,705,763 bytes `66365929…`; `part-00003` 85,530,521 bytes `7a4408a9…` |
| capture | A Java Swath sorted capture: each part carries its sort stamp (`swath.sort.format_version 1`, mode `objects`, file index 1 to 4, the last marked final), written by parquet-mr 1.15.1. The Swath version, capture date, image and attempt are not recorded; the release's `fixtures.json` lists them as `null` and stages no count. The staged objects are dated 2026-08-28. |

## Conversion

Made on 2026-11-10 (the manifest's `published_at`), before Swath v0.6.0 was
released, by a converter build that was not released. Per part it changed the
key column's annotation from bytes to a UTF-8 string and added SeekParquet
footer metadata (format version 0, draft revision 1, schema
`swath/s3-objects/v1`, key column `key`, unique), keeping the sort stamp, the
row groups and every row; its `manifest.json` names the source under
`extensions.swath-replay.adopted_from`.

| | |
| --- | --- |
| manifest | `manifest.json`, 3,493 bytes, sha256 `6ce6d7d12442a6b6ab9524644666b95e3e8bf4ff800a12c040d3373269c2c5a0` (the plan's `fixture_sha256`) |
| parts | `data/part-00000` 3,301,120 rows, 75,632,806 bytes `b2d7d206…`; `data/part-00001` 3,380,005 rows, 79,154,884 bytes `5bc7931d…`; `data/part-00002` 3,414,242 rows, 84,706,009 bytes `d6090354…`; `data/part-00003` 3,444,943 rows, 85,530,774 bytes `a96f5167…` |
| schema | the 13 columns of the FourCast conversion |
| harness check | passes `benchmark.seekparquet_check` |

## Checks

| check | original | conversion |
| --- | ---: | ---: |
| rows | 13,540,310 | 13,540,310 |
| distinct keys | 13,540,310 | 13,540,310 |
| `row_type` | all `OBJECT` | all `OBJECT` |
| directory markers (keys ending in `/`) | 4, all zero bytes | 4, all zero bytes |
| adjacent keys not strictly ascending, part then row order | 0 | 0 |
| rows per part | equal | equal |

With the key read as bytes in both, the two hold the same rows: zero differ in
either direction across all 13 columns. Both are unique and strictly ascending,
so the order is the same too. The four markers are
`1950census-descriptions/{Arkansas,New_York,Rhode_Island,Utah}/extra/`.

## Staged count and exclusions

The manifest's row total is 13,540,310, and every mode in the rung must count
that, except rclone. At its pinned v1.76.1, rclone's S3 backend treats a
listed object whose key ends in `/` and whose size is zero as a directory
marker and returns it as a directory, not a file (`backend/s3/s3.go:2602-2617`),
and `lsjson --files-only`, which the capsule runs, returns no directory entries
(`fs/operations/lsjson.go:160-166`). All four of this fixture's markers are zero
bytes, so rclone's staged count is 13,540,306 (source reading and the fixture,
not a run of this pin). The rule covers zero-byte markers only; a non-empty
object ending in `/` would still be listed. In the 2026-09 release, four
of rclone v1.74.4's six rows on this fixture returned that count and two
returned 13,540,116 (`results/2026-09-scale-diagnostics/attempts.jsonl`:
`rclone.247aac45c4bd.s1`, `rclone.444a698e1208.s1`, `rclone.c683315f368a.s1`,
`rclone.f98977525d8a.s1`; `rclone.3ed3192ccd78.s1`, `rclone.b3d02745fddd.s1`).
No other entrant's entry or capsule documents leaving such objects out, so
their staged count is 13,540,310.

## Deadlines

86 / 44 / 50 ms are the release's NARA deadlines, from the capture run's
per-shape round trips, cross-checked as described in
[`docs/instrument.md`](../../../../../docs/instrument.md#where-the-deadlines-come-from).
The conversion carries no latency profile of its own.

## What does not transfer

Replay work on this conversion in November 2026 ran a pre-release Go server
build and does not qualify the v0.6.0 server
([`docs/instrument.md`](../../../../../docs/instrument.md#two-servers-two-eras)).
No committed run has served this dataset on v0.6.0; this rung is its first
record. No `fixture.json` is staged for it, so a report citing the count cites
this page.
