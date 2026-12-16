"""Populate a local S3-compatible endpoint with the buckets the emulator observation lists.

Usage: python populate.py ENDPOINT OUT_DIR

Two buckets, each written to OUT_DIR as the sorted list of keys the endpoint
stored (read back with ListObjectsV2), one JSON string per line:

* ``obstore-adapter-fixture`` (``keys-adapter-fixture.jsonl``): 300 plain keys
  and the awkward keys that object_store's ``Path::parse`` accepts, among them
  the three it rewrites (a trailing-slash marker, a key with a leading ``/``,
  and a pair that collides once the trailing ``/`` is gone).
* ``obstore-bad-keys`` (``keys-bad-keys.jsonl``): one prefix per class of key
  ``Path::parse`` refuses, each with five good keys beside one bad key, and
  ``page-two/``, 1,500 good keys with one bad key on the second page.

A key that is exactly ``/`` is not attempted, so nothing here observes what
obstore does with it.

Every bucket gets a policy that allows anonymous listing, as the study lists
public buckets.
"""

import json
import sys
from pathlib import Path

import boto3
from botocore.config import Config

endpoint, out_dir = sys.argv[1:3]
out = Path(out_dir)
s3 = boto3.client(
    "s3",
    endpoint_url=endpoint,
    region_name="us-east-1",
    aws_access_key_id="test",
    aws_secret_access_key="test",
    config=Config(s3={"addressing_style": "path"}),
)


def bucket(name: str) -> None:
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


def stored(name: str) -> list[str]:
    keys: list[str] = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=name):
        keys.extend(item["Key"] for item in page.get("Contents", []))
    return sorted(keys, key=lambda key: key.encode())


def write_keys(name: str, filename: str) -> int:
    keys = stored(name)
    with open(out / filename, "w", encoding="utf-8") as handle:
        for key in keys:
            handle.write(json.dumps(key) + "\n")
    return len(keys)


# --- obstore-adapter-fixture ------------------------------------------------
fixture = "obstore-adapter-fixture"
bucket(fixture)
plain = [
    (f"data/d{d:02d}/f{f:03d}.bin", b"x" * (f + 1), None) for d in range(10) for f in range(30)
]
awkward = [
    ("space in name.txt", b"spaces", None),
    ("  leading and trailing  ", b"blanks", None),
    ("unicode/café/日本語/\U0001f600.txt", b"unicode", None),
    ("hash#key", b"hash", None),
    ("question?key", b"question", None),
    ("hash#and?query=1&x", b"both", None),
    ("percent%20and+plus&amp", b"pct", None),
    ("xml<special>&chars", b"xml", None),
    ("quote\"and'apostrophe", b"quotes", None),
    ("back\\slash\\key", b"backslash", None),
    ("-", b"dash", None),
    # Under prefixes shaped like options, for the adapter's prefix rendering.
    ("-a/x", b"opt", None),
    ("--help/y", b"opt", None),
    ("a/b/c/d/e/f/g/h/deep.txt", b"deep", None),
    ("empty-object", b"", None),
    ("glacier-object", b"cold", "GLACIER"),
    # Rewritten by Path::parse: the trailing or leading "/" goes.
    ("marker/", b"", None),
    ("/leading-slash", b"lead", None),
    ("collide", b"plain", None),
    ("collide/", b"", None),
]
for key, body, storage_class in plain + awkward:
    extra = {"StorageClass": storage_class} if storage_class else {}
    s3.put_object(Bucket=fixture, Key=key, Body=body, **extra)
# One multipart object, so an ETag with a part-count suffix is in the listing.
mp_key = "multipart-object"
upload = s3.create_multipart_upload(Bucket=fixture, Key=mp_key)
parts = []
for number, body in enumerate((b"a" * (5 * 1024 * 1024), b"b" * 10), start=1):
    etag = s3.upload_part(
        Bucket=fixture, Key=mp_key, UploadId=upload["UploadId"], PartNumber=number, Body=body
    )["ETag"]
    parts.append({"ETag": etag, "PartNumber": number})
s3.complete_multipart_upload(
    Bucket=fixture, Key=mp_key, UploadId=upload["UploadId"], MultipartUpload={"Parts": parts}
)

# --- obstore-bad-keys --------------------------------------------------------
bad = "obstore-bad-keys"
bucket(bad)
classes = {
    "empty-segment/": "empty-segment/x//y",
    "dot-segment/": "dot-segment/a/./b",
    "dotdot-segment/": "dotdot-segment/a/../b",
    "control-0x01/": "control-0x01/a\x01b",
    "control-0x7f/": "control-0x7f/a\x7fb",
}
for prefix, bad_key in classes.items():
    for index in range(5):
        s3.put_object(Bucket=bad, Key=f"{prefix}ok-{index}", Body=b"ok")
    s3.put_object(Bucket=bad, Key=bad_key, Body=b"bad")
for index in range(1500):
    s3.put_object(Bucket=bad, Key=f"page-two/k{index:04d}", Body=b"ok")
# Sorts after page-two/k1200, inside the second 1,000-key page.
s3.put_object(Bucket=bad, Key="page-two/k1200//bad", Body=b"bad")

counts = {
    fixture: write_keys(fixture, "keys-adapter-fixture.jsonl"),
    bad: write_keys(bad, "keys-bad-keys.jsonl"),
}
print(json.dumps(counts))
