# NBM fixture (noaa-nbm-grib2-pds): audit

The [NBM diagnostic revisit](noaa-nbm-grib2-pds.yaml) beside this page serves the
`2026-09-scale-diagnostics` release's NBM fixture as staged, without
conversion: four Java-era sorted parts, which the Go server reads through its
legacy reader. The checks were re-run on 2026-12-16 from clean downloads, with
DuckDB; they are local checks, not committed run records.

## Source and fixture

| | |
| --- | --- |
| bucket | `noaa-nbm-grib2-pds`, `us-east-1`, whole bucket |
| fixture id | `noaa-nbm-grib2-pds/current-eba31d9` |
| fixture digest | `de7e0487fe7237590b421299853ff7f88f27a006f5d8528ece23f3be26a2624a`, recomputed over the sorted `name<TAB>size<TAB>sha256` manifest rows (the plan's `fixture_sha256`) |
| parts | `part-00000` 16,603,926 rows, 401,895,132 bytes `1e8818bf…`; `part-00001` 16,658,720 rows, 400,375,794 bytes `85b324bc…`; `part-00002` 16,726,233 rows, 408,502,969 bytes `cd836ce1…`; `part-00003` 16,417,057 rows, 403,661,734 bytes `891fcf62…` |
| capture | A Java Swath 0.2.5-SNAPSHOT sorted capture of the live bucket (image `ghcr.io/varveio/swath@sha256:771adb5d8d5f9edafe0b21f0780d6a75e4663cb2eb6e43663b9c3138361df6d3`), made and bundled by `benchmark.fixture_bundle` on 2026-08-28. The parts are that capture's own output; no separate original is staged. Each part carries the sort stamp (`swath.sort.format_version 1`, mode `objects`, file index 1 to 4, the last final), written by parquet-mr 1.15.1. |
| bundle record | `fixture.json` (schema 1) beside the parts: 66,405,936 rows, no duplicates. Schema 1 predates the bundle's physical-order validation, so the order check below is this fixture's first recorded one. |

## Checks

| check | result |
| --- | ---: |
| rows | 66,405,936 |
| distinct keys | 66,405,936 |
| `row_type` | all `OBJECT` |
| directory markers (keys ending in `/`) | 0 |
| keys with no `/` | 1 (`index.html`) |
| adjacent keys not strictly ascending, part then row order | 0 |

The key column holds raw bytes. First key
`blend.20200518/00/grib2/blend.t00z.frzspray.oc.grib2`, last `index.html`.

## Staged count

66,405,936, the rows of the staged parts, which the bundle's `fixture.json`
and the release's `fixtures.json` (`object_count`, source
`staged-bundle-summary`) also record. With no directory marker, the s7cmd cell
must count 66,405,936.

## On the Go server

The parts carry the Java sort stamp, which is what the Go server needs to
open Java-era parts sorted, and the listing index is not built over Java-era
parts ([the plan guide](../../../README.md#fixture-preparation-and-sorted-eligibility)).
No committed run has served this fixture on v0.6.0, and none has shown that a
4 GiB replay server holds it under load; this cell is its first record.

## Deadlines

87 / 37 / 51 ms are the release's NBM deadlines, the capture run's per-shape
round trips
([`docs/instrument.md`](../../../../../docs/instrument.md#where-the-deadlines-come-from));
the bundle's `fixture.json` carries the same profile.
