"""Write the LocalStack bucket's listing as an unsorted capture for `swath-replay sort-fixture`.

Usage: python capture.py ENDPOINT BUCKET OUT_PARQUET

One ListObjectsV2 chain with the service's own continuation tokens (no
StartAfter), so the capture holds exactly what the endpoint lists. Columns are
the SeekParquet object schema's first five (`key`, `size`, `last_modified`,
`etag` without quotes, `storage_class`) and `row_type` `OBJECT`, which
`sort-fixture` requires; it sorts and stamps the capture.
"""

import sys

import boto3
import duckdb
from botocore.config import Config

endpoint, bucket, out = sys.argv[1:4]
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
