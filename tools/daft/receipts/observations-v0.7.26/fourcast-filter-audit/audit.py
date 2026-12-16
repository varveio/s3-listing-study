"""Audit the FourCast screen fixture against Daft 0.7.26's glob filter and walk hazards.

Usage (from the repository root, inside its uv environment):

    python tools/daft/receipts/observations-v0.7.26/fourcast-filter-audit/audit.py \
        DATASET_DIR OUT_JSON

DATASET_DIR is the SeekParquet dataset the FourCast screen serves (its
manifest.json must hash to eb0e7f5a…, checked here). Every key is read as bytes
and tested with the transcription of Daft's ``should_return`` in ``daftobs.py``
(``src/daft-io/src/object_store_glob.rs:301-333`` @aad22b9), and for the shapes
the source reading names as hazards: a repeated ``/`` or a leading ``/`` (the
repeated-prefix cycle), a character XML 1.0 cannot carry unescaped (the SDK's
parse, with no EncodingType), a null size, and a key that is not UTF-8. It also
counts the directory fan-out Daft's walk would meet: top-level prefixes, and
second-level prefixes per top-level prefix, and applies ``daftobs.expected_requests``
to give the requests by replay shape the source model expects.
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import daftobs

MANIFEST_SHA256 = "eb0e7f5af5a2dca9bf1b733572dcb3deef8b6573478021280c0627b6401f6684"
BUCKET = "noaa-nws-fourcastnetgfs-pds"
XML_INVALID = {c for c in range(0x20) if c not in (0x09, 0x0A, 0x0D)}


def main(dataset_dir: str, out_json: str) -> int:
    dataset = Path(dataset_dir)
    manifest = dataset / "manifest.json"
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    if digest != MANIFEST_SHA256:
        raise SystemExit(f"manifest.json hashes to {digest}, not the screen fixture")
    parts = sorted(str(p) for p in (dataset / "data").glob("*.parquet"))
    connection = duckdb.connect()
    cursor = connection.execute(
        "SELECT CAST(key AS BLOB), size FROM read_parquet(?) ORDER BY key", [parts]
    )
    counts: Counter[str] = Counter()
    filtered: list[str] = []
    top: Counter[bytes] = Counter()
    second: dict[bytes, set[bytes]] = {}
    keys: list[str] = []
    while rows := cursor.fetchmany(100_000):
        for raw, size in rows:
            counts["rows"] += 1
            try:
                key = raw.decode("utf-8")
            except UnicodeDecodeError:
                counts["not_utf8"] += 1
                continue
            keys.append(key)
            if size is None:
                counts["null_size"] += 1
            elif daftobs.glob_filters(BUCKET, key, size):
                filtered.append(key)
            if "//" in key:
                counts["repeated_slash"] += 1
            if key.startswith("/"):
                counts["leading_slash"] += 1
            if key.endswith("/"):
                counts["trailing_slash"] += 1
            if any(byte in XML_INVALID for byte in raw):
                counts["xml_invalid_char"] += 1
            segments = raw.split(b"/")
            if len(segments) == 1:
                counts["root_level_objects"] += 1
            else:
                top[segments[0]] += 1
                if len(segments) > 2:
                    second.setdefault(segments[0], set()).add(segments[1])
    fanout = Counter(len(children) for children in second.values())
    result = {
        "manifest_sha256": digest,
        "parts": [Path(p).name for p in parts],
        "rows": counts["rows"],
        "dropped_by_daft_glob_filter": len(filtered),
        "dropped_keys_first_20": filtered[:20],
        "trailing_slash_keys": counts["trailing_slash"],
        "repeated_slash_keys": counts["repeated_slash"],
        "leading_slash_keys": counts["leading_slash"],
        "xml_invalid_char_keys": counts["xml_invalid_char"],
        "null_sizes": counts["null_size"],
        "not_utf8_keys": counts["not_utf8"],
        "root_level_objects": counts["root_level_objects"],
        "top_level_prefixes": len(top),
        "top_level_prefixes_with_subprefixes": len(second),
        "subprefix_count_histogram": dict(sorted(fanout.items())),
        # Derived from source by daftobs.expected_requests, not observed.
        "expected_requests_by_source_model": daftobs.expected_requests(keys),
    }
    Path(out_json).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
