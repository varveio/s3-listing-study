"""Populate a local S3-compatible endpoint with two small buckets of awkward keys.

Usage: python populate.py ENDPOINT BUCKET UNFRAMEABLE_BUCKET OUT_KEYS_FILE

BUCKET gets 300 plain keys under data/ and the awkward keys below; its exact
key list, sorted by UTF-8 bytes, one JSON object {"key", "size"} per line, goes
to OUT_KEYS_FILE. UNFRAMEABLE_BUCKET gets three keys, one holding a TAB and one
a LF, which the study's five-field line format cannot carry.
"""

import json
import sys

import boto3
from botocore.config import Config

endpoint, bucket, unframeable, out = sys.argv[1:5]
s3 = boto3.client(
    "s3",
    endpoint_url=endpoint,
    region_name="us-east-1",
    aws_access_key_id="test",
    aws_secret_access_key="test",
    config=Config(s3={"addressing_style": "path"}),
)


def public(name: str) -> None:
    """Create a bucket that lists anonymously, as the study's public targets do."""
    s3.create_bucket(Bucket=name)
    s3.put_bucket_policy(
        Bucket=name,
        Policy=json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": "*",
                        "Action": ["s3:ListBucket", "s3:GetObject"],
                        "Resource": [f"arn:aws:s3:::{name}", f"arn:aws:s3:::{name}/*"],
                    }
                ],
            }
        ),
    )


public(bucket)
keys: list[tuple[str, bytes]] = []
for d in range(10):
    for f in range(30):
        keys.append((f"data/d{d:02d}/f{f:03d}.bin", b"x" * (f + 1)))
keys += [
    ("space in name.txt", b"spaces"),
    ("  leading and trailing  ", b"blanks"),
    ("hash#in#key", b"hash"),
    ("question?mark=key", b"question"),
    ("percent%20and+plus&amp", b"pct"),
    ("unicode/café/日本語/\U0001f600.txt", b"unicode"),
    ("double//slash//key", b"dslash"),
    ("/leading-slash", b"lead"),
    ("//two-leading-slashes", b"lead2"),
    ("marker/", b""),
    ("nonempty-marker/", b"a folder object with a body"),
    ("nested/dir/", b"another"),
    ("nested/dir/child.txt", b"child"),
    ("empty-object", b""),
    ("back\\slash\\key", b"backslash"),
    ("quote\"and'apostrophe", b"quotes"),
    ("ctrl\x01byte", b"ctrl"),
    ("del\x7fbyte", b"del"),
    ("-", b"dash"),
    ("a/b/c/d/e/f/g/h/deep.txt", b"deep"),
]
for key, body in keys:
    s3.put_object(Bucket=bucket, Key=key, Body=body)
# One multipart object, so an ETag with a part-count suffix is in the listing.
upload = s3.create_multipart_upload(Bucket=bucket, Key="multipart-object")
parts = []
for number, body in enumerate((b"a" * (5 * 1024 * 1024), b"b" * 10), start=1):
    etag = s3.upload_part(
        Bucket=bucket,
        Key="multipart-object",
        UploadId=upload["UploadId"],
        PartNumber=number,
        Body=body,
    )["ETag"]
    parts.append({"ETag": etag, "PartNumber": number})
s3.complete_multipart_upload(
    Bucket=bucket,
    Key="multipart-object",
    UploadId=upload["UploadId"],
    MultipartUpload={"Parts": parts},
)
keys.append(("multipart-object", b"a" * (5 * 1024 * 1024) + b"b" * 10))

public(unframeable)
for key in ("plain-key", "tab\there", "line\nfeed"):
    s3.put_object(Bucket=unframeable, Key=key, Body=b"u")

with open(out, "w", encoding="utf-8") as handle:
    for key, body in sorted(keys, key=lambda k: k[0].encode()):
        handle.write(json.dumps({"key": key, "size": len(body)}, ensure_ascii=False) + "\n")
print(f"{len(keys)} objects in {bucket}; 3 in {unframeable}")
