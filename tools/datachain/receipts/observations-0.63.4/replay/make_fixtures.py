"""Write the two unsorted captures the replay observation sorts into SeekParquet.

Usage (repository root, in its uv environment): python make_fixtures.py OUT_DIR

OUT_DIR/folders.parquet: 25,000 objects, 500 in each of 50 top-level folders
(`f00/` .. `f49/`), so the first page is followed by folders a delimiter request
can name. OUT_DIR/flat.parquet: 25,000 objects under one folder (`flat/`), so
only midpoint splitting can divide it. 25,000 keys is 25 full pages: more than
the 10,000 rows DataChain hands over before it may start child processes, and
more than the two pages before the initial range may split.
OUT_DIR/flat-large.parquet: 1,000,000 objects under `big/`, a listing long
enough for started child processes to take pages before it ends. Same columns
as benchmark/fixtures/replay-canary/generate.sql.
"""

import sys
from pathlib import Path

import duckdb

COLUMNS = """
  (1024 + i)::BIGINT AS size,
  TIMESTAMP '2026-01-01 00:00:00' + i * INTERVAL 1 SECOND AS last_modified,
  printf('%032x', i) AS etag,
  'STANDARD'::VARCHAR AS storage_class,
  NULL::VARCHAR AS version_id,
  NULL::BOOLEAN AS is_latest,
  NULL::BOOLEAN AS is_delete_marker,
  NULL::VARCHAR AS owner_id,
  NULL::VARCHAR AS owner_display_name,
  NULL::VARCHAR AS checksum_algorithm,
  NULL::VARCHAR AS checksum_type,
  'OBJECT'::VARCHAR AS row_type
"""
KEYS = {
    "folders": ("printf('f%02d/object-%06d.dat', i // 500, i)", 25_000),
    "flat": ("printf('flat/object-%06d.dat', i)", 25_000),
    "flat-large": ("printf('big/object-%07d.dat', i)", 1_000_000),
}

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
with duckdb.connect() as connection:
    for name, (key, rows) in KEYS.items():
        connection.execute(
            f"COPY (SELECT encode({key}) AS key, {COLUMNS} FROM range(0, {rows}) AS rows(i)) "
            f"TO '{out / (name + '.parquet')}' (FORMAT PARQUET)"
        )
print(f"wrote {', '.join(KEYS)} under {out}")
