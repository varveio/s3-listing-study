"""Populate a local S3-compatible endpoint with a small bucket of awkward keys.

Usage: python populate.py ENDPOINT BUCKET OUT_KEYS_FILE
Writes the exact key list (one JSON string per line) to OUT_KEYS_FILE, and what
the endpoint did with two keys the S3 API cannot name to OUT_KEYS_FILE.probes.json.
"""

import json
import sys
import urllib.error
import urllib.request

import boto3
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
s3.create_bucket(Bucket=bucket)
# Anonymous listing on the target, as the study lists public buckets.
s3.put_bucket_policy(
    Bucket=bucket,
    Policy=json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": "*",
                    "Action": ["s3:ListBucket", "s3:GetObject"],
                    "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
                }
            ],
        }
    ),
)

keys: list[tuple[str, bytes, str | None]] = []
for d in range(10):
    for f in range(30):
        keys.append((f"data/d{d:02d}/f{f:03d}.bin", b"x" * (f + 1), None))
awkward = [
    ("space in name.txt", b"spaces", None),
    ("  leading and trailing  ", b"blanks", None),
    ("unicode/café/日本語/\U0001f600.txt", b"unicode", None),
    ("double//slash//key", b"dslash", None),
    ("/leading-slash", b"lead", None),
    ("marker/", b"", None),
    ("empty-object", b"", None),
    ("back\\slash\\key", b"backslash", None),
    ("percent%20and+plus&amp", b"pct", None),
    ("quote\"and'apostrophe", b"quotes", None),
    ("ctrl\x01byte", b"ctrl", None),
    ("del\x7fbyte", b"del", None),
    ("glacier-object", b"cold", "GLACIER"),
    ("ia-object", b"warm", "STANDARD_IA"),
    ("-", b"dash", None),
    ("a/b/c/d/e/f/g/h/deep.txt", b"deep", None),
]
keys.extend(awkward)
for key, body, storage_class in keys:
    extra = {"StorageClass": storage_class} if storage_class else {}
    s3.put_object(Bucket=bucket, Key=key, Body=body, **extra)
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

# Two keys the S3 API cannot name, attempted with a raw unsigned PUT so no SDK
# validates them first: one whose path carries a byte that is not UTF-8 (%FF),
# and one of 1,100 bytes (S3's limit is 1,024). What the endpoint did with each
# is recorded beside the key list; a key it stored is listed back by prefix and
# joins the expected keys exactly as the endpoint spelled it.
probes = {}
for label, raw, prefix in (
    ("non_utf8", "probe-%FF-key", "probe-"),
    ("over_1024_bytes", "L" * 1100, "L" * 1100),
):
    request = urllib.request.Request(f"{endpoint}/{bucket}/{raw}", data=b"probe", method="PUT")
    try:
        with urllib.request.urlopen(request) as response:
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    stored = [
        item["Key"] for item in s3.list_objects_v2(Bucket=bucket, Prefix=prefix).get("Contents", [])
    ]
    probes[label] = {"request_path": raw, "http_status": status, "stored_keys": stored}
    keys.extend((key, b"probe", None) for key in stored)
with open(out, "w", encoding="utf-8") as handle:
    for key, _body, _sc in sorted(keys, key=lambda k: k[0].encode()):
        handle.write(json.dumps(key) + "\n")
with open(out + ".probes.json", "w", encoding="utf-8") as handle:
    handle.write(json.dumps(probes, indent=2) + "\n")
print(f"{len(keys)} objects in {bucket}; probes: {json.dumps(probes)[:300]}")
