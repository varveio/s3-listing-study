# Observation — the FourCast screen fixture holds no key obstore would change or refuse

[OBS local fixture check] A preserved observation, not a run receipt. obstore
was not run: this is a query over the fixture the screen addendum serves, to
know before the screen whether obstore's path parser can change its count.

Date (UTC): 2026-12-16.

The fixture is the SeekParquet dataset the
[go-screen plan](../../../../../benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml)
and the obstore addendum serve. Its `manifest.json` and its one part were
downloaded from the study's results bucket; the manifest hashed
`eb0e7f5af5a2dca9bf1b733572dcb3deef8b6573478021280c0627b6401f6684` (the plans'
`fixture_sha256`) and the part
`16152e99d2a05e5e7235034ef5b54b1bf9e8901b76013df03d59afa68f303015`, the digest
its [conversion audit](../../../../../benchmark/plans/campaigns/fourcast-replay/go-screen/README.md)
records. Neither file is committed here.

```sh
uv run python tools/obstore/receipts/observations-v0.12.1/fourcast-keys/check_keys.py \
  PATH/TO/data/part-00000.parquet
```

[`check_keys.py`](check_keys.py) counts, with DuckDB 1.5.5, the keys that
begin with `/`, end with `/`, contain `//`, have a `.` or `..` segment, or
hold an ASCII control character: the keys object_store's `Path::parse` strips
silently or refuses (claims `path-parse-strips-slashes`,
`bad-key-ends-listing`). [`summary.json`](summary.json): 4,081,170 rows and
zero in every class. On this fixture, then, obstore's parser neither rewrites
nor refuses a key, and the staged count needs no per-mode exclusion for it.
