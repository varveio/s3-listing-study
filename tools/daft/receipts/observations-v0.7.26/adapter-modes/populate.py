"""Populate a local S3-compatible endpoint with the buckets the Daft observations list.

Usage: python populate.py ENDPOINT OUT_DIR

Creates six buckets and writes, for each, the exact key list it holds (one
JSON object per line, {"key": ..., "size": ...}, sorted by key bytes) to
OUT_DIR/<bucket>.keys.jsonl:

  daft-awkward       300 plain keys plus awkward ones: marker objects and the
                     marker names Daft's glob filters, trailing-slash objects of
                     zero and nonzero size, '#', '?', '%', spaces, non-ASCII,
                     glob metacharacters, control bytes, an empty object, a deep
                     path, and directories whose names hold those characters
  daft-wide          1,100 top-level prefixes of one key each, more than the
                     glob's fanout limit of 1,024
  daft-double-slash  one key, 'a//b'
  daft-lead-slash    one key, '/lead'
  daft-ctrl-byte     'ctrl<U+0001>byte', a key XML 1.0 cannot carry unescaped,
                     beside one plain key
  daft-head-shadow   one key, 'p': the prefix 'p/' holds nothing, but the exact
                     key Daft HEADs after an empty listing of it exists

Every bucket gets a policy allowing anonymous listing, as the study lists public
buckets. Bucket names are fixed; the endpoint must start empty of them.
"""

import json
import sys
from pathlib import Path

import boto3
from botocore.config import Config

endpoint, out_dir = sys.argv[1:3]
out = Path(out_dir)
out.mkdir(parents=True, exist_ok=True)
s3 = boto3.client(
    "s3",
    endpoint_url=endpoint,
    region_name="us-east-1",
    aws_access_key_id="test",
    aws_secret_access_key="test",
    config=Config(s3={"addressing_style": "path"}),
)


def bucket(name: str, keys: list[tuple[str, bytes]]) -> None:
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
    for key, body in keys:
        s3.put_object(Bucket=name, Key=key, Body=body)
    stored = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=name):
        stored.extend((item["Key"], item["Size"]) for item in page.get("Contents", []))
    expected = sorted(((k, len(b)) for k, b in keys), key=lambda kv: kv[0].encode())
    got = sorted(stored, key=lambda kv: kv[0].encode())
    if got != expected:
        raise SystemExit(f"{name}: the endpoint does not hold exactly the keys written")
    with open(out / f"{name}.keys.jsonl", "w", encoding="utf-8") as handle:
        for key, size in got:
            handle.write(json.dumps({"key": key, "size": size}) + "\n")
    print(f"{name}: {len(got)} objects")


awkward: list[tuple[str, bytes]] = [
    (f"data/d{d:02d}/f{f:03d}.bin", b"x" * (f + 1)) for d in range(10) for f in range(30)
]
awkward += [
    # Marker objects and marker names (the glob's filter, object_store_glob.rs:28-33,301-333)
    ("marker/", b""),
    ("dir-with-marker/", b""),
    ("dir-with-marker/child.txt", b"child"),
    ("nonzero-slash/", b"not empty"),
    ("_SUCCESS", b""),
    ("spark/_SUCCESS", b""),
    ("spark/_metadata", b"meta"),
    ("spark/_Common_Metadata", b"common"),
    ("spark/part-00000.parquet", b"PAR1"),
    ("spark/.part-00000.parquet.crc", b"crc"),
    ("spark/Part-00001.CRC", b"crc"),
    ("spark/_started_123", b"s"),
    ("spark/_COMMITTED_456", b"c"),
    ("spark/x_success", b"not a marker name"),
    ("spark/_success.txt", b"not a marker name"),
    ("crc.dir.crc/file.txt", b"a directory named .crc"),
    # Characters a URL parser reserves, in file names and in directory names
    ("hash#key", b"hash"),
    ("question?key", b"question"),
    ("percent%20and+plus&amp", b"pct"),
    ("dir#1/file.txt", b"hashdir"),
    ("dir?x/file.txt", b"qdir"),
    ("pct%2Fdir/file.txt", b"pctdir"),
    ("space in name.txt", b"spaces"),
    ("space dir/file.txt", b"spacedir"),
    ("  leading and trailing  ", b"blanks"),
    # Non-ASCII, including a 4-byte character, in a key and a directory
    ("unicode/café/日本語/\U0001f600.txt", b"unicode"),
    ("ünï/file.txt", b"unidir"),
    # Glob metacharacters in keys (the pattern is the prefix; keys are data)
    ("glob[1].txt", b"bracket"),
    ("star*.txt", b"star"),
    ("brace{a,b}.txt", b"brace"),
    ("back\\slash", b"backslash"),
    # A control byte XML 1.0 allows (DEL), quotes, an empty object, a key that is '-', a deep path
    ("del\x7fbyte", b"del"),
    ("quote\"and'apostrophe", b"quotes"),
    ("empty-object", b""),
    ("-", b"dash"),
    ("a/b/c/d/e/f/g/h/deep.txt", b"deep"),
    ("-a/file.txt", b"option-shaped prefix"),
]
bucket("daft-awkward", awkward)
bucket("daft-wide", [(f"p{i:04d}/k", b"w") for i in range(1100)])
bucket("daft-double-slash", [("a//b", b"dd")])
bucket("daft-lead-slash", [("/lead", b"ll")])
bucket("daft-ctrl-byte", [("ctrl\x01byte", b"ctrl"), ("plain", b"plain")])
bucket("daft-head-shadow", [("p", b"an object named like the prefix")])
