# aws-public-blockchain SeekParquet fixture: audit

The [post-selection diagnostic](aws-public-blockchain.yaml) beside this page
serves a SeekParquet dataset converted from the `aws-public-blockchain`
fixture of the `2026-09-scale-diagnostics` release, the same way as the
FourCast and NARA datasets of the 2026-12 screen
([NARA's audit](../../nara-replay/go-screen/README.md)). The checks below were
run on 2026-12-17 over every row of a local copy whose manifest and part
digests match the staged dataset, and of the release's parts; they are local
checks, not committed run records. Each query is given with the result it
produced.

## Source and original fixture

| | |
| --- | --- |
| bucket | `aws-public-blockchain`, `us-east-2`, whole bucket |
| fixture id | `aws-public-blockchain/current-eba31d9` |
| fixture digest | `f4a839f23a1be94047491339dfd1ae5dd40d075c5a7c2eac1e07156dd985d4b0`, recomputed over the sorted `name<TAB>size<TAB>sha256` rows of the four parts below; the release's `fixtures.json` records the same digest |
| parts | `part-00000` 859,747,531 bytes `e57a4b98…`; `part-00001` 824,468,961 bytes `0c28d5cd…`; `part-00002` 725,811,299 bytes `6e71c89a…`; `part-00003` 771,608,127 bytes `64727a01…` |
| capture | The release's `fixtures.json`: capture tool `swath` 0.2.5-SNAPSHOT (Java), captured 2026-08-28T22:50:25Z, 143,008,674 objects. Each part carries Java Swath's sort stamp (`swath.sort.format_version 1`, mode `objects`, order `key_bytes_unsigned,version_id_null_first,row_type_rank`, file index 1 to 4, the last marked final), written by parquet-mr 1.15.1. |

## Conversion

Made on 2026-11-10 (the manifest's `published_at`, 13:19:07Z), before Swath
v0.6.0 was released, by a converter build that was not released, as the
FourCast and NARA conversions were. Per part it changed the key column's
annotation from bytes to a UTF-8 string and added SeekParquet footer metadata
(format version 0, draft revision 1, schema `swath/s3-objects/v1`, key column
`key`, unique), keeping the sort stamp. `manifest.json` names the source under
`extensions.swath-replay.adopted_from`: the release fixture id and each input
part's size and sha256, which match the release's parts above.

| | |
| --- | --- |
| manifest | `gs://s3-listing-study-results-29c02004/fixtures/aws-public-blockchain/seekparquet-c4a42eb4e7fb/manifest.json`, 3,516 bytes, sha256 `c4a42eb4e7fb2a9627972cc1e457ed55d60ef3d3560813eff8e13e65ef182b29` (the plan's `fixture_sha256`; the staged object's bytes give the same digest) |
| parts | `data/part-00000` 35,787,465 rows, 859,748,407 bytes `910d40e8…`; `data/part-00001` 36,095,271 rows, 824,469,809 bytes `802a42b9…`; `data/part-00002` 35,107,047 rows, 725,812,070 bytes `88c2e0ae…`; `data/part-00003` 36,018,891 rows, 771,608,933 bytes `24d38728…`; 3,181,639,219 bytes in all |
| row groups | 100, 96, 85 and 90 |
| companions | none beside `manifest.json`; neither tool in the plan needs one |
| harness check | passes `benchmark.seekparquet_check verify` ("seekparquet fixture verified: 4 part(s)"); `benchmark.replay_fixture` prints the manifest digest above |

**The rows are the release's rows.** In every part, the bytes before the
Parquet footer are identical in the release's part and the converted part:
each release part's footer starts at the offset the manifest records as its
`data_bytes` (859,570,208; 824,297,178; 725,662,510; 771,451,271), the
converted part's footer starts at the same offset, and the two files are
byte-identical up to it. Only the footers differ.

## Checks

Over the converted dataset, with DuckDB 1.5.5 over
`read_parquet('<dataset>/data/*.parquet')`, and a byte-order scan with
pyarrow 26.0.1:

| check | query | result |
| --- | --- | ---: |
| rows | `SELECT count(*)` | 143,008,674 (the manifest's total) |
| `row_type` | `SELECT row_type, count(*) … GROUP BY 1` | all `OBJECT` |
| adjacent keys not strictly ascending, as bytes, part then row order (part boundaries included) | the scan: `key` read as binary, each adjacent pair compared | 0, so every key is distinct |
| zero-byte objects | `WHERE size = 0` | 9 |
| keys ending in `/` | `WHERE suffix(key, '/')` | 9, all zero bytes (below) |
| keys with no `/` | `WHERE strpos(key, '/') = 0` | 3 (below) |
| keys starting with `/` | `WHERE prefix(key, '/')` | 0 |
| keys containing `//` | `WHERE strpos(key, '//') > 0` | 0 |
| keys with a byte outside printable ASCII | `WHERE regexp_matches(key, '[^\x20-\x7E]')` | 0 |
| `/` per key | `GROUP BY length(key) - length(replace(key, '/', ''))` | 0: 3; 1: 2; 4: 213,214; 5: 65,230,811; 6: 76,855,480; 8: 709,164 |

The nine keys ending in `/`, all zero bytes: `v1.0/`, `v1.1/`,
`v1.1/stellar/ledgers/testnet/`, and
`v1.0/eth/{blocks,contracts,logs,token_transfers,traces,transactions}/date=2025-09-30/`.
The three keys with no `/`: `aws-public-blockchain-with-crawlers.yaml`
(24,316 bytes), `index.html` (44,170) and `manifest.json` (5,545).

## Shape

Directory prefixes by depth, counting a key under its prefix through its
`d`-th `/` (a key with fewer than `d` slashes has no depth-`d` prefix). The
query groups every row by its prefixes through depth 5 and its slash count:

```sql
WITH k AS (SELECT key, length(key) - length(replace(key, '/', '')) AS s
           FROM read_parquet('<dataset>/data/*.parquet'))
SELECT CASE WHEN s >= 1 THEN array_to_string(list_slice(string_split(key, '/'), 1, 1), '/') || '/' END AS p1,
       -- p2 to p5 the same, through 2 to 5 components
       least(s, 5) AS sl, count(*) AS n
FROM k GROUP BY ALL
```

| depth | distinct prefixes | largest | its keys | share of all keys |
| ---: | ---: | --- | ---: | ---: |
| 1 | 2 | `v1.1/` | 142,971,387 | 99.97 % |
| 2 | 7 | `v1.1/stellar/` | 141,734,565 | 99.11 % |
| 3 | 37 | `v1.1/stellar/ledgers/` | 71,019,189 | 49.66 % |

The second-largest depth-3 prefix is `v1.1/stellar/parquet/`, 70,715,376 keys
(49.45 %); the third is `v1.1/sonarx/base/`, 435,280. The release's
`fixtures.json` gives 5, 12 and 42 "distinct prefixes" at depths 1 to 3: those
figures also count the keys shorter than the depth (the 3 keys with no `/` and
the 2 with one), so they reconcile with 2, 7 and 37.

What this means for the plan's two configurations, as expectations, not
checks:

- **s7cmd, depth 2.** Its walk lists with delimiter `/` at depths 0 to 2 (the
  root is depth 0) and scans each depth-3 prefix serially without one
  ([`tools/s7cmd/docs/mechanism.md`](../../../../../tools/s7cmd/docs/mechanism.md),
  claim `parallel-path-algorithm`). Applied to these groups, with one page per
  1,000 entries of a listing (objects plus common prefixes for a delimiter
  listing, keys for a scan), that gives 10 delimiter listings of one page each
  (`structure_probe`) and 37 leaf scans of 143,030 pages (`worker_page`),
  two of which hold almost all of them: `v1.1/stellar/ledgers/`, 71,020 pages,
  and `v1.1/stellar/parquet/`, 70,716 pages; no other leaf exceeds 436. The
  same arithmetic on the screen's datasets gives exactly the counts the
  server recorded for every s7cmd attempt there (table below).
- **s3p.** It lists without a delimiter and splits key ranges at computed
  midpoints, so its count follows the keys, not this prefix shape (see the
  plan header).

| fixture, depth | modelled `structure_probe` / `worker_page` | recorded | attempts |
| --- | --- | --- | --- |
| FourCast, 2 | 3,293 / 3,870 | 3,293 / 3,870 | `s7cmd.8e506aee29f3.s1`, `s7cmd.f47bf138c161.s1` |
| FourCast, 4 | 3,305 / 3,915 | 3,305 / 3,915 | `s7cmd.7737a126156f.s1` |
| NARA, 2 | 475 / 252,100 | 475 / 252,100 | `s7cmd.cc80ceb60bce.s1`, `s7cmd.13d9eeb44e9a.s1` |
| NARA, 4 | 482,313 / 0 | 482,313 / 0 | `s7cmd.89d899bd1301.s1` |
| flat, 2 and 4 | 13,869 / 0 | 13,869 / 0 | `s7cmd.4f01a872d32f.s1`, `s7cmd.f0e29f24ea95.s1`, `s7cmd.e8bc3a595ffb.s1` |

The recorded counts are the grading extracts' (`receipts/fourcast-go-screen-20261216/`,
`receipts/fourcast-go-screen-addendum-s7cmd-depth-20261216/`,
`receipts/nara-go-screen-20261216/`, `receipts/real-changesets-go-screen-20261216/`).
The model was applied to the local FourCast and NARA datasets with the same
query; the flat fixture has no `/`, so its walk is one root listing of
13,868,442 objects.

## Staged count and exclusions

The manifest's row total is 143,008,674, and both configurations in the plan
must count it; neither has an exclusion. The reasons, per tool, are in the
plan's header. In short: the nine zero-byte keys ending in `/` are ordinary
listed objects to both, as the four on NARA were (both tools' NARA rows
counted 13,540,310, the total with its markers;
[its record](../../../../../receipts/nara-go-screen-20261216/RUNG.md)), and the
three keys with no `/` are objects of the root listing. In the 2026-09
release, s3p 3.7.2 counted 143,008,674 on this key set
(`results/2026-09-scale-diagnostics/attempts.jsonl`, `s3p.1b77f20ed931.s1`).

## Deadlines

94 / 46 / 55 ms are the release's blockchain deadlines, from the capture
run's per-shape round trips
([`docs/instrument.md`](../../../../../docs/instrument.md#where-the-deadlines-come-from)).
The conversion carries no latency profile of its own. The cross-check the
methodology requires before this stage dispatches ("Post-selection
diagnostics — 2026-12-17") is three counted serial controls, each started at
least 30 minutes after the previous one ended, compared with the 94 ms
worker-page deadline by the median of their p50s. All three ran on
2026-12-17 from zone `us-east1-b`, each with two connections opened and 99 of
its 100 timed pages on a reused connection:

| control | window (UTC) | serial p50 | mean | p90 | p99 |
| --- | --- | ---: | ---: | ---: | ---: |
| [1](serial-control-20261217-counted/observation.md) | 01:27:34.839 to 01:27:47.272 | 113.0 | 115.3 | 129.3 | 295.4 |
| [2](serial-control-20261217-2-counted/observation.md) | 02:00:00.768 to 02:00:11.996 | 96.8 | 104.1 | 115.7 | 400.8 |
| [3](serial-control-20261217-3-counted/observation.md) | 02:32:00.997 to 02:32:12.272 | 94.5 | 105.4 | 114.7 | 433.2 |

The median of the three p50s is 96.8 ms. The deadline is 2.8 ms below it,
3.0 % of the deadline, within the tolerance of at most 15 %: the
precondition is met. The first control alone was outside it (its page says
so and is kept as recorded); the rule compares the median.

## What does not transfer

Replay work on this conversion in November 2026 ran pre-release Go server
builds and does not qualify any server used here
([`docs/instrument.md`](../../../../../docs/instrument.md#two-servers-two-eras)).
No committed run has served this dataset on the Go server; the plan's
attempts would be its first record. No `fixture.json` is staged for it, so a
report citing the count cites this page.
