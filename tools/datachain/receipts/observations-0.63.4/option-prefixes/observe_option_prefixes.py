"""Prefixes shaped like options, through the adapter, the launcher and the normaliser.

Usage (from the repository root, inside its uv environment, with boto3 available):

    python observe_option_prefixes.py IMAGE ENDPOINT BUCKET OUT_DIR

Creates BUCKET on the S3-compatible ENDPOINT holding one or two keys under each
of the prefixes `-a/`, `--help/`, `-1/` and `--config=x/`, plus one key outside
them, then runs both adapter modes scoped to each prefix exactly as
adapter-modes/observe.py runs them (harness-compiled argv and environment, the
worker's subject environment, CPUs 0-1, the sink at /sink), and hands each
product to the harness's normalise path and count path with that prefix.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import boto3
from botocore.config import Config

from benchmark import adapters
from benchmark.measure import subject_env
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/datachain/adapter")
TOOL = "datachain"
REGION = "us-east-1"
PREFIXES = ("-a/", "--help/", "-1/", "--config=x/")
KEYS = ("-a/one", "-a/two", "--help/one", "-1/one", "--config=x/one", "plain/one")
MODES = ("list-storage-tsv", "read-storage-snapshot")


def populate(endpoint: str, bucket: str) -> None:
    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=REGION,
        aws_access_key_id="test",
        aws_secret_access_key="test",
        config=Config(s3={"addressing_style": "path"}),
    )
    s3.create_bucket(Bucket=bucket)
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
    for key in KEYS:
        s3.put_object(Bucket=bucket, Key=key, Body=b"o")


def run(image: str, endpoint: str, bucket: str, mode: str, prefix: str, out: Path) -> dict:
    attempt = out / f"{mode}{prefix.replace('/', '').replace('=', '_')}"
    native = attempt / "native"
    native.mkdir(parents=True)
    os.chmod(native, 0o777)
    argv, capsule_env = adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=mode,
        bucket=bucket,
        region=REGION,
        prefix=prefix,
        sink_dir="/sink",
        endpoint_url=endpoint,
    )
    env = subject_env(REGION, capsule_env, {})
    manifest = adapters.mode_manifest(ADAPTER, TOOL, mode)
    product = native / manifest.product_file
    stdout_path = product if manifest.product_channel == "stdout" else attempt / "stdout.txt"
    command = [
        "docker", "run", "--rm", "--network", "host", "--cpuset-cpus", "0-1",
        "--user", "10001:10001", "--workdir", "/opt/datachain",
        *(arg for key, value in sorted(env.items()) for arg in ("-e", f"{key}={value}")),
        "-v", f"{native}:/sink", image, *argv,
    ]  # fmt: skip
    with open(stdout_path, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(command, stdout=stdout, stderr=stderr, check=False)
    dataset = product if manifest.product_channel == "dataset" else None
    normalized = attempt / "normalized.txt"
    adapters.normalize_to_path(
        ADAPTER,
        TOOL,
        mode,
        prefix,
        normalized,
        input_path=None if dataset else product,
        dataset=dataset,
    )
    keys = [parse_line(line).key.decode() for line in normalized.read_bytes().splitlines()]
    count = adapters.count_rows(ADAPTER, TOOL, mode, prefix, stdout_path, native)
    return {
        "mode": mode,
        "prefix": prefix,
        "argv": list(argv),
        "exit_code": done.returncode,
        "normalized_keys": keys,
        "count_rows": count,
        "expected_keys": sorted(k for k in KEYS if k.startswith(prefix)),
        "normalized_sha256": hashlib.sha256(normalized.read_bytes()).hexdigest(),
    }


def main(image: str, endpoint: str, bucket: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    populate(endpoint, bucket)
    runs = [run(image, endpoint, bucket, m, p, out) for p in PREFIXES for m in MODES]
    for entry in runs:
        entry["keys_equal_expected"] = sorted(entry["normalized_keys"]) == entry["expected_keys"]
        entry["count_equals_normalized"] = entry["count_rows"] == len(entry["normalized_keys"])
        print(entry["mode"], entry["prefix"], entry["exit_code"], entry["count_rows"],
              entry["keys_equal_expected"], file=sys.stderr)  # fmt: skip
    summary = {"image": image, "endpoint": endpoint, "bucket": bucket, "keys": KEYS, "runs": runs}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:5]))
