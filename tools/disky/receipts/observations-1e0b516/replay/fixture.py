"""Make the replay fixture's inputs from the LocalStack bucket.

Usage:
    python fixture.py capture ENDPOINT BUCKET OUT_PARQUET
    python fixture.py objects FIXTURE_DIR OUT_JSONL

`capture` writes the bucket's listing as an unsorted capture for
`swath-replay sort-fixture`: one ListObjectsV2 chain with the service's own
continuation tokens (no StartAfter), so it holds exactly what the endpoint
lists. Columns are the SeekParquet object schema's first five (`key`, `size`,
`last_modified`, `etag` without quotes, `storage_class`) and `row_type`
`OBJECT`, which `sort-fixture` requires; it sorts and stamps the capture.

`objects` writes the sorted fixture's objects as the JSONL `proxy.py fixture`
answers HEAD from: one `{"key", "size", "etag", "last_modified"}` line per row,
the ETag quoted as S3 sends it, the time as an HTTP date (whole seconds, as
S3's Last-Modified header carries it).
"""

import json
import sys
from pathlib import Path

import duckdb


def capture(endpoint: str, bucket: str, out: str) -> None:
    import boto3
    from botocore.config import Config

    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
        config=Config(s3={"addressing_style": "path"}),
    )
    rows = [
        (o["Key"], o["Size"], o["LastModified"], o["ETag"].strip('"'), o.get("StorageClass"))
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket)
        for o in page.get("Contents", [])
    ]
    with duckdb.connect() as connection:
        connection.execute(
            "CREATE TABLE t (key VARCHAR, size BIGINT, last_modified TIMESTAMPTZ, "
            "etag VARCHAR, storage_class VARCHAR, row_type VARCHAR)"
        )
        connection.executemany("INSERT INTO t VALUES (?, ?, ?, ?, ?, 'OBJECT')", rows)
        connection.execute("COPY (SELECT * FROM t ORDER BY random()) TO ? (FORMAT PARQUET)", [out])
    print(f"{len(rows)} rows captured from {bucket}")


def objects(fixture: Path, out: str) -> None:
    with duckdb.connect() as connection:
        rows = connection.execute(
            "SELECT key, size, etag, "
            "strftime(last_modified AT TIME ZONE 'UTC', '%a, %d %b %Y %H:%M:%S GMT') "
            "FROM read_parquet(?) ORDER BY encode(key)",
            [str(fixture / "data" / "*.parquet")],
        ).fetchall()
    with open(out, "w", encoding="utf-8") as handle:
        for key, size, etag, modified in rows:
            line = {"key": key, "size": size, "etag": f'"{etag}"', "last_modified": modified}
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(f"{len(rows)} objects")


if __name__ == "__main__":
    command, *arguments = sys.argv[1:]
    if command == "capture":
        capture(*arguments)
    elif command == "objects":
        objects(Path(arguments[0]), arguments[1])
    else:
        raise SystemExit(f"unknown command {command!r}")
