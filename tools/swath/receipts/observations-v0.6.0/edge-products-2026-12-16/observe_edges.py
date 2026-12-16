"""Real v0.6.0 products for three edges the adapter must get right.

Usage, from the repository root inside its uv environment:

    python tools/swath/receipts/observations-v0.6.0/edge-products-2026-12-16/observe_edges.py \
        IMAGE ENDPOINT BUCKET OUT_DIR

Populates BUCKET at ENDPOINT (an S3-compatible endpoint on the host network)
with three prefixes, then lists them through the harness's own path: argv and
environment compiled by the capsule with the prefix, the subject run in IMAGE
with the sink at /sink, then ``count_rows`` and ``normalize_to_path`` — the
latter invoking ``normalize.py MODE PREFIX --input|--dataset ...`` exactly as
the harness does.

- ``-a/``: a prefix that begins with ``-``, every mode.
- ``tab/``: one key holding a TAB byte, which contract v2 cannot carry; every
  mode, where both paths must refuse.
- ``many/``: 250 keys written by ``list-dataset`` with ``--part-max-rows 100``
  appended to the compiled argv, so the dataset has three parts. The flag is a
  subject option the capsule does not expose; it is used only to obtain a
  multi-part dataset at this size.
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
from benchmark.runtime.contract import parse_line

ADAPTER = Path(__file__).resolve().parents[3] / "adapter"
TOOL = "swath"
MODES = ("list-tsv", "list-tsv-zst", "list-dataset")
REGION = "us-east-1"
KEYS = {
    "-a/": ["-a/one", "-a/two", "-a/x-y"],
    "tab/": ["tab/plain", "tab/with\ttab"],
    "many/": [f"many/{n:04d}" for n in range(250)],
}
CASES = [(prefix, mode, ()) for prefix in ("-a/", "tab/") for mode in MODES] + [
    ("many/", "list-dataset", ("--part-max-rows", "100"))
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
    for keys in KEYS.values():
        for key in keys:
            s3.put_object(Bucket=bucket, Key=key, Body=key.encode())


def run(
    prefix: str,
    mode: str,
    extra: tuple[str, ...],
    image: str,
    endpoint: str,
    bucket: str,
    out: Path,
) -> dict[str, object]:
    attempt = out / prefix.strip("/").replace("-", "dash-") / mode
    native = attempt / "native"
    native.mkdir(parents=True)
    os.chmod(native, 0o777)
    argv, env = adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=mode,
        bucket=bucket,
        region=REGION,
        prefix=prefix,
        sink_dir="/sink",
        endpoint_url=endpoint,
    )
    argv = (*argv, *extra)
    command = [
        "docker",
        "run",
        "--rm",
        "--network",
        "host",
        "--user",
        "10001:10001",
        "--workdir",
        "/opt/swath",
        "-e",
        "TZ=UTC",
        "-e",
        "AWS_EC2_METADATA_DISABLED=true",
        *(arg for key, value in sorted(env.items()) for arg in ("-e", f"{key}={value}")),
        "-v",
        f"{native}:/sink",
        image,
        *argv,
    ]
    manifest = adapters.mode_manifest(ADAPTER, TOOL, mode)
    product = native / manifest.product_file
    stdout_path = product if manifest.product_channel == "stdout" else Path(os.devnull)
    with open(stdout_path, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(command, stdout=stdout, stderr=stderr, check=False)
    dataset = product if manifest.product_channel == "dataset" else None
    facts: dict[str, object] = {"argv": list(argv), "env": env, "exit_code": done.returncode}
    normalized = attempt / "normalized.txt"
    try:
        adapters.normalize_to_path(
            ADAPTER,
            TOOL,
            mode,
            prefix,
            normalized,
            input_path=None if dataset else product,
            dataset=dataset,
        )
        records = [parse_line(line) for line in normalized.read_bytes().splitlines()]
        facts["normalize"] = {"rows": len(records), "keys": [r.key.decode() for r in records]}
    except adapters.AdapterError as exc:
        facts["normalize"] = {"refused": str(exc)}
    countable = attempt / "stdout.log" if dataset else product
    if dataset:
        countable.touch()
    try:
        facts["count_rows"] = adapters.count_rows(ADAPTER, TOOL, mode, prefix, countable, native)
    except adapters.AdapterError as exc:
        facts["count_rows"] = {"refused": str(exc)}
    report = json.loads((native / "swath-report.json").read_text())
    facts["report_outcome"] = report["outcome"]
    facts["report_invocation_source"] = report["invocation"].get("source")
    if dataset:
        manifest_json = json.loads((product / "manifest.json").read_text())
        facts["manifest_parts"] = [part["path"] for part in manifest_json["parts"]]
    facts["sink_files"] = {
        path.relative_to(native).as_posix(): sha256(path)
        for path in sorted(native.rglob("*"))
        if path.is_file()
    }
    print(prefix, mode, done.returncode, facts["count_rows"], file=sys.stderr)
    return facts


def main(image: str, endpoint: str, bucket: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    image_id = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()
    populate(endpoint, bucket)
    summary: dict[str, object] = {
        "image": image,
        "image_id": image_id,
        "endpoint": endpoint,
        "bucket": bucket,
        "keys": KEYS,
    }
    for prefix, mode, extra in CASES:
        summary[f"{prefix}{mode}"] = run(prefix, mode, extra, image, endpoint, bucket, out)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:5]))
