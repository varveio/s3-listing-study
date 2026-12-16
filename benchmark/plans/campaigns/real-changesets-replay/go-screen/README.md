# Flat fixture (real-changesets): audit

The [flat rung](real-changesets.yaml) beside this page serves the
`2026-09-scale-diagnostics` release's flat fixture as staged, without
conversion: Java-era sorted parts, which the Go server reads through its
legacy reader. The checks were re-run on 2026-12-16 from clean downloads, with
DuckDB; they are local checks, not committed run records.

## Source and fixture

| | |
| --- | --- |
| bucket | `real-changesets`, `us-west-2`, whole bucket |
| fixture id | `real-changesets/current-2908fdf` |
| fixture digest | `295177c95d43a602f1bf54f9dab7f6c05bb9cff9f1822f734a8bcb190bc57edd`, recomputed over the sorted `name<TAB>size<TAB>sha256` manifest row (the plan's `fixture_sha256`) |
| part | `part-00000.parquet`, 317,666,726 bytes, sha256 `d073eafa590ffcd42fde669cd1cb950f2c846bc47fdb59984e2f893f70a7f23a`, 37 row groups |
| capture | Java Swath 0.3.1 sorted listing of the live bucket, attempt `swath.85ccd37c1b88.s1` (2026-09-01), bundled by `benchmark.fixture_bundle` at `2908fdf` without companions. The part is byte-identical to that attempt's retained `data/part-00000.parquet`. Its footer carries the sort stamp (`swath.sort.format_version 1`, mode `objects`, file index 1, final), written by parquet-mr 1.15.1. |
| bundle record | `fixture.json` (schema 2) beside the part: 13,868,442 rows, physical-order validation with zero descents and zero duplicates |

## Checks

| check | result |
| --- | ---: |
| rows | 13,868,442 |
| distinct keys | 13,868,442 |
| `row_type` | all `OBJECT` |
| keys containing `/` | 0 |
| directory markers (keys ending in `/`) | 0 |
| adjacent keys not strictly ascending | 0 |

The key column is annotated as a UTF-8 string. First key `147186571.json`,
last `32703812.json`.

## Staged count

13,868,442, the rows of the staged part, which the bundle's `fixture.json` and
the release's `fixtures.json` (`object_count`, source `staged-bundle-summary`)
also record. With no `/` in any key there is no marker to drop and no common
prefix to print, so every mode must count 13,868,442.

## On the Go server

The part carries the Java sort stamp, which is what the Go server needs to
open Java-era parts sorted, and the listing index is not built over Java-era
parts ([the plan guide](../../../README.md#fixture-preparation-and-sorted-eligibility)).
No committed run has served this fixture on v0.6.0; this rung is its first
record.

## Deadlines

122 / 88 / 88 ms are the release's real-changesets deadlines, the capture
run's per-shape round trips from the campaign zone to `us-west-2`
([`docs/instrument.md`](../../../../../docs/instrument.md#where-the-deadlines-come-from));
the bundle's `fixture.json` carries the same profile, so the capture confirms
them. The independent serial control the methodology requires ran on
2026-12-16 with every connection counted
([`serial-control-20261216-counted/`](serial-control-20261216-counted/observation.md)):
100 unsigned 1,000-key pages, all HTTP 200, two connections (the client
treated the 100th response on the first as closing it, `will_close`, and opened
a second for the next page), p50 128.5 ms, so the 122 ms worker-page deadline is
5 % below the serial median: inside the tolerance of about 15 %, and
optimistic. The instrument page's serial-control table carries the row. An
earlier attempt that day, which did not count connections, is
[kept beside it](serial-control-20261216/observation.md).
