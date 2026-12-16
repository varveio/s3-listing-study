"""Write a SeekParquet fixture's objects as the JSONL `proxy.py fixture` answers HEAD from.

Usage: python objects.py FIXTURE_DIR OUT_JSONL

One `{"key", "size", "etag", "last_modified"}` line per fixture row: the ETag
quoted as S3 sends it, the time as an HTTP date (whole seconds, as S3's
Last-Modified header carries it).
"""

import json
import sys
from pathlib import Path

import duckdb

fixture, out = Path(sys.argv[1]), sys.argv[2]
with duckdb.connect() as connection:
    rows = connection.execute(
        "SELECT key, size, etag, "
        "strftime(last_modified AT TIME ZONE 'UTC', '%a, %d %b %Y %H:%M:%S GMT') "
        "FROM read_parquet(?) ORDER BY encode(key)",
        [str(fixture / "data" / "*.parquet")],
    ).fetchall()
with open(out, "w", encoding="utf-8") as handle:
    for key, size, etag, modified in rows:
        handle.write(
            json.dumps(
                {
                    "key": key,
                    "size": size,
                    "etag": f'"{etag}"',
                    "last_modified": modified,
                },
                ensure_ascii=False,
            )
            + "\n"
        )
print(f"{len(rows)} objects")
