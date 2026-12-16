# FourCast SeekParquet fixture: conversion audit

The [screen plan](noaa-nws-fourcastnetgfs-pds.yaml) beside this page serves a
SeekParquet dataset converted from the FourCast fixture of the
`2026-09-scale-diagnostics` release. This page records where the dataset came
from and what was checked. The checks were re-run on 2026-12-16 from clean
downloads of both fixtures, with DuckDB; they are local checks, not committed
run records.

## Source and original fixture

| | |
| --- | --- |
| bucket | `noaa-nws-fourcastnetgfs-pds`, `us-east-1`, whole bucket |
| fixture id | `noaa-nws-fourcastnetgfs-pds/1b8be9d08d1006a5dc15dd0f190862c3871d664d3a8b68b4f7d2ddd7be8b0ad4` |
| fixture digest | `1b8be9d0…`, recomputed over the sorted `name<TAB>size<TAB>sha256` manifest row ([plan guide](../../../README.md#a-plan-may-state-the-backend-it-measures-against)) |
| part | `part-00000.parquet`, 80,778,372 bytes, sha256 `98f043212c9111533294c638ec0a1c40b8a520f077bc919a553eb3b0b4f147e3` |
| capture | A Java Swath sorted capture: the footer carries its sort stamp (`swath.sort.format_version 1`, mode `objects`, order `key_bytes_unsigned,version_id_null_first,row_type_rank`), written by parquet-mr 1.15.1. The Swath version, capture date, image and attempt are not recorded; the release's `fixtures.json` lists them as `null`. The staged object is dated 2026-08-26. |

## Conversion

The conversion was made on 2026-11-10 (the manifest's `published_at`), before
Swath v0.6.0 was released, by a converter build that was not released. It
changed the key column's annotation from bytes to a UTF-8 string, added
SeekParquet footer metadata (format version 0, draft revision 1, schema
`swath/s3-objects/v1`, key column `key`, unique) while keeping the sort stamp,
the 12 row groups and every row, and wrote a `manifest.json` that names its
source under `extensions.swath-replay.adopted_from`.

| | |
| --- | --- |
| manifest | `manifest.json`, 1,372 bytes, sha256 `eb0e7f5af5a2dca9bf1b733572dcb3deef8b6573478021280c0627b6401f6684` (the plan's `fixture_sha256`) |
| part | `data/part-00000.parquet`, 80,778,632 bytes, sha256 `16152e99d2a05e5e7235034ef5b54b1bf9e8901b76013df03d59afa68f303015` |
| schema | `key`, `size`, `last_modified`, `etag`, `storage_class`, `version_id`, `is_latest`, `is_delete_marker`, `owner_id`, `owner_display_name`, `checksum_algorithm`, `checksum_type`, `row_type` |
| harness check | passes `benchmark.seekparquet_check` (a whole first snapshot, no slices) |

## Checks

| check | original | conversion |
| --- | ---: | ---: |
| rows | 4,081,170 | 4,081,170 |
| distinct keys | 4,081,170 | 4,081,170 |
| `row_type` | all `OBJECT` | all `OBJECT` |
| keys ending in `/` (directory markers) | 0 | 0 |
| adjacent keys not strictly ascending, in physical row order | 0 | 0 |

With the key read as bytes in both, the two files hold the same rows: zero
rows differ in either direction across all 13 columns, and zero differ when
compared row by row in physical order. The first key is
`dataset/ufs/atmos/append_tisr.py` and the last `index.html`.

The plan's staged count is the manifest's row total, 4,081,170. No
`fixture.json` is staged for this dataset, so a release export would leave its
`object_count` empty; a report citing the count cites this page.

## Companions

Generated at `cbf22d8` from the dataset's `data/` directory and staged beside
`manifest.json`.

| object | bytes | sha256 | how |
| --- | ---: | --- | --- |
| `s5cmd-shards.input` | 10,707 | `ac08e1bcaca29450c1ea1b553d5da30760580bc99abce7715755ad6a67bcae54` | `benchmark.fixture_bundle`'s s5cmd shard generator: the 670 distinct top-level prefixes, checked prefix-free |
| `s3-fast-list-hints.input` | 32,739 | `8b67bead165e9e88644f74ddc5c690e0879235cfaf5384d569e51a632a635773` | `tools/s3-fast-list/adapter/fixture_hints.py --segments 1000` |

The hints file asked for 1,000 segments and holds 486 cut points (487
ranges). The generator, like upstream's split, walks the fixture's 3,672
parent-prefix groups in key order and cuts at a group boundary each time the
running count passes rows ÷ segments (4,081 here), so a group larger than that
takes one cut however large it is; FourCast's uneven groups give 486. That is
not an error. The plan's `segments: 1000` records the request and enters the case
identity; s3-fast-list is never passed it, and its effective width is
`min(concurrency, 487)`.

## Deadlines

85 / 35 / 37 ms are the release's FourCast deadlines, derived from the capture
run's per-shape round trips and cross-checked as described in
[`docs/instrument.md`](../../../../../docs/instrument.md#where-the-deadlines-come-from).
The conversion carries no latency profile of its own.

## What does not transfer

Replay work on this conversion in November 2026 ran a pre-release Go server
build. It does not qualify the v0.6.0 server
([`docs/instrument.md`](../../../../../docs/instrument.md#two-servers-two-eras)),
and the earlier work is not a record of v0.6.0. The first rung's receipt
([`receipts/fourcast-go-screen-20261216/`](../../../../../receipts/fourcast-go-screen-20261216/README.md))
is: all twenty attempts with bound evidence record the server ready and the
listing index in use (`list_index.outcome: index_in_use`). The one attempt
without bound evidence, `ps3.0b5e4e28d5ae.s1`, is left unclassified.

## Disclosure: a Swath constant tuned on this bucket

Swath v0.6.0's range engine caps a bounded range's structure probe at two
folder levels (`structureLevels = 2`), and its source gives this bucket as the
reason: "on fourcastnetgfs the first two levels gave 93 % of the folder pivots,
so the probe stops there" (`internal/source/keyrange/structure.go:37-41`,
applied at `:103-119`, at v0.6.0). The open frontier follows a separate rule
that can probe the scope root and two further folders (`:78-94`, chosen at
`:161-165`). The cap is an implementation constant, not a command-line knob, and no cell compensates for
it; it is disclosed wherever Swath's rows on this fixture appear
([`docs/methodology.md`](../../../../../docs/methodology.md), the 2026-12-16
addenda change). The plan beside this page ran as committed and is not
edited, so the disclosure sits here.
