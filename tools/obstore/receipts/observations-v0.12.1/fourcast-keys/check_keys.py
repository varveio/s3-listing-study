"""Count the FourCast screen fixture's keys that obstore's path parser would change or refuse.

Usage (from the repository root, inside its uv environment):

    python check_keys.py PART_PARQUET

PART_PARQUET is the screen fixture's one part, ``data/part-00000.parquet`` of
the SeekParquet dataset whose ``manifest.json`` has SHA-256
``eb0e7f5af5a2dca9bf1b733572dcb3deef8b6573478021280c0627b6401f6684``. Prints
one JSON document: the row count, and how many keys begin with ``/``, end with
``/``, have an empty interior segment (``//``), have a ``.`` or ``..``
segment, or hold an ASCII control character (0x00-0x1F, 0x7F), the cases
object_store's ``Path::parse`` strips silently or refuses
(``src/path/mod.rs:178-202``, ``src/path/parts.rs:54-75`` @279572e).
"""

import hashlib
import json
import sys

import duckdb

path = sys.argv[1]
with open(path, "rb") as part:
    digest = hashlib.sha256(part.read()).hexdigest()
segments = "string_split(key, '/')"
query = f"""
SELECT
  count(*) AS rows,
  count(*) FILTER (WHERE starts_with(key, '/')) AS leading_slash,
  count(*) FILTER (WHERE ends_with(key, '/')) AS trailing_slash,
  count(*) FILTER (WHERE contains(key, '//')) AS empty_interior_segment,
  count(*) FILTER (WHERE list_contains({segments}, '.')
                      OR list_contains({segments}, '..')) AS dot_segment,
  count(*) FILTER (WHERE regexp_matches(key, '[\\x00-\\x1f\\x7f]')) AS control_character
FROM read_parquet(?)
"""
row = duckdb.execute(query, [path]).fetchone()
assert row is not None
names = ("rows", "leading_slash", "trailing_slash", "empty_interior_segment", "dot_segment",
         "control_character")  # fmt: skip
print(json.dumps({"part_sha256": digest, **dict(zip(names, row, strict=True))}, indent=2))
