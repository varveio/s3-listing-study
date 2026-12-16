"""Populate a local S3-compatible endpoint with a bucket disky's adaptive mode splits.

Usage: python populate.py ENDPOINT BUCKET OUT_KEYS_FILE

Writes the exact key list (one JSON string per line, in key-byte order) to
OUT_KEYS_FILE. The bucket holds 6,000 plain keys under `data/` (six pages of
1,000, enough for a range to reach its second page and split), five keys that
are also prefixes of those keys without their slash (`data/d01` .. `data/d05`,
the shape a code-point split key can coincide with), and the awkward keys the
study's other observations use plus `#`, `?` and folder markers.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config

endpoint, bucket, out = sys.argv[1:4]
s3 = boto3.client(
    "s3",
    endpoint_url=endpoint,
    region_name="us-east-1",
    aws_access_key_id="test",
    aws_secret_access_key="test",
    config=Config(s3={"addressing_style": "path"}, max_pool_connections=32),
)
s3.create_bucket(Bucket=bucket)

keys: list[tuple[str, bytes, str | None]] = []
for d in range(6):
    for f in range(1000):
        keys.append((f"data/d{d:02d}/f{f:04d}.bin", b"x" * (f % 7 + 1), None))
for d in range(1, 6):
    keys.append((f"data/d{d:02d}", b"sibling", None))
# Three one-character keys equal to the split keys this bucket's first three
# donations produce (code-point bisection of "  leading..." against the
# `data/` pages: "o", then "i", then "f"). A range that starts at one of them
# gets it only from the HEAD disky sends on the range's start; the listing that
# follows uses StartAfter, which excludes it.
for key in ("f", "i", "o"):
    keys.append((key, b"split-key", None))
awkward = [
    ("space in name.txt", b"spaces", None),
    ("  leading and trailing  ", b"blanks", None),
    ("unicode/café/日本語/\U0001f600.txt", b"unicode", None),
    ("double//slash//key", b"dslash", None),
    ("/leading-slash", b"lead", None),
    ("marker/", b"", None),
    ("folder/", b"", None),
    ("folder/inside.txt", b"inside", None),
    ("empty-object", b"", None),
    ("hash#key", b"hash", None),
    ("question?key", b"question", None),
    ("back\\slash\\key", b"backslash", None),
    ("percent%20and+plus&amp", b"pct", None),
    ("quote\"and'apostrophe", b"quotes", None),
    ("ctrl\x01byte", b"ctrl", None),
    ("del\x7fbyte", b"del", None),
    ("glacier-object", b"cold", "GLACIER"),
    ("ia-object", b"warm", "STANDARD_IA"),
    ("-", b"dash", None),
    ("a/b/c/d/e/f/g/h/deep.txt", b"deep", None),
    ("-a/x.bin", b"option-shaped prefix", None),
    ("--help/y.bin", b"option-shaped prefix", None),
]
keys.extend(awkward)


def put(item: tuple[str, bytes, str | None]) -> None:
    key, body, storage_class = item
    extra = {"StorageClass": storage_class} if storage_class else {}
    s3.put_object(Bucket=bucket, Key=key, Body=body, **extra)


with ThreadPoolExecutor(max_workers=16) as pool:
    list(pool.map(put, keys))

# One multipart object, so an ETag with a part-count suffix is in the listing.
mp_key = "multipart-object"
upload = s3.create_multipart_upload(Bucket=bucket, Key=mp_key)
parts = []
for number, body in enumerate((b"a" * (5 * 1024 * 1024), b"b" * 10), start=1):
    etag = s3.upload_part(
        Bucket=bucket, Key=mp_key, UploadId=upload["UploadId"], PartNumber=number, Body=body
    )["ETag"]
    parts.append({"ETag": etag, "PartNumber": number})
s3.complete_multipart_upload(
    Bucket=bucket, Key=mp_key, UploadId=upload["UploadId"], MultipartUpload={"Parts": parts}
)
keys.append((mp_key, b"", None))

listed = [
    item["Key"]
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket)
    for item in page.get("Contents", [])
]
expected = sorted((key for key, _body, _sc in keys), key=lambda k: k.encode())
if listed != expected:
    raise SystemExit(f"the endpoint lists {len(listed)} keys, {len(expected)} were written")
with open(out, "w", encoding="utf-8") as handle:
    for key in expected:
        handle.write(json.dumps(key) + "\n")
print(f"{len(expected)} objects in {bucket}")
