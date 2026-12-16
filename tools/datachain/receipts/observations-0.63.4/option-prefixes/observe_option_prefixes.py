"""Prefixes shaped like options, or holding literal brackets and braces, end to end.

Usage (from the repository root, inside its uv environment, with boto3 available):

    python observe_option_prefixes.py IMAGE ENDPOINT BUCKET OUT_DIR

Creates BUCKET on the S3-compatible ENDPOINT holding one or two keys under each
prefix in PREFIXES plus one key outside them, then runs both adapter modes
scoped to each prefix exactly as adapter-modes/observe.py runs them
(harness-compiled argv and environment, the worker's subject environment, CPUs
0-1, the sink at /sink), and hands each product to the harness's normalise path
and count path with that prefix. The subject reaches ENDPOINT through a
recording proxy on 127.0.0.1:4567 that keeps each request's method and target
and sends a new request upstream with the same method, target (so the `prefix`
query parameter), headers other than Host, and body, so the summary shows the
`prefix` every request carried.
PREFIX_REFUSED are spellings the adapter refuses at compile time; the summary
records each refusal.
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import ClassVar

import boto3
from botocore.config import Config

from benchmark import adapters
from benchmark.measure import subject_env
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/datachain/adapter")
TOOL = "datachain"
REGION = "us-east-1"
PREFIXES = ("-a/", "--help/", "-1/", "--config=x/", "--/", "-/", "=/", "x{a}]/", "x{}/")
PREFIX_REFUSED = ("--", "x{a,b}/", "x[a]/")
KEYS = (
    "-a/one",
    "-a/two",
    "--help/one",
    "-1/one",
    "--config=x/one",
    "--/one",
    "-/one",
    "=/one",
    "x{a}]/one",
    "x{}/one",
    "plain/one",
)
MODES = ("list-storage-tsv", "read-storage-snapshot")
PROXY_PORT = 4567


class Recorder(http.server.BaseHTTPRequestHandler):
    """Records each request's method and target, then sends a new request upstream
    with the same method, target, body and headers other than Host."""

    upstream = ""
    seen: ClassVar[list[tuple[str, str]]] = []

    def _forward(self) -> None:
        Recorder.seen.append((self.command, self.path))
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() != "host"}
        request = urllib.request.Request(
            self.upstream + self.path, data=body, headers=headers, method=self.command
        )
        try:
            with urllib.request.urlopen(request) as response:
                status, payload, reply = response.status, response.read(), response.headers
        except urllib.error.HTTPError as exc:
            status, payload, reply = exc.code, exc.read(), exc.headers
        self.send_response(status)
        for key, value in reply.items():
            if key.lower() not in ("transfer-encoding", "connection", "content-length"):
                self.send_header(key, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_HEAD = do_PUT = do_POST = _forward

    def log_message(self, *args: object) -> None:
        return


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


def run(image: str, proxy: str, bucket: str, mode: str, prefix: str, out: Path) -> dict:
    name = hashlib.sha256(prefix.encode()).hexdigest()[:8]
    attempt = out / f"{mode}-{name}"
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
        endpoint_url=proxy,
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
    Recorder.seen.clear()
    with open(stdout_path, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(command, stdout=stdout, stderr=stderr, check=False)
    requests = list(Recorder.seen)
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
    queries = [urllib.parse.parse_qs(urllib.parse.urlsplit(t).query) for _m, t in requests]
    return {
        "mode": mode,
        "prefix": prefix,
        "run_directory": attempt.name,
        "argv": list(argv),
        "exit_code": done.returncode,
        "requests": [f"{method} {target}" for method, target in requests],
        "request_prefixes": sorted({q.get("prefix", ["<none>"])[0] for q in queries}),
        "normalized_keys": keys,
        "count_rows": count,
        "expected_keys": sorted(k for k in KEYS if k.startswith(prefix)),
        "normalized_sha256": hashlib.sha256(normalized.read_bytes()).hexdigest(),
    }


def main(image: str, endpoint: str, bucket: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    populate(endpoint, bucket)
    Recorder.upstream = endpoint.rstrip("/")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PROXY_PORT), Recorder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proxy = f"http://127.0.0.1:{PROXY_PORT}"
    try:
        runs = [run(image, proxy, bucket, m, p, out) for p in PREFIXES for m in MODES]
    finally:
        server.shutdown()
    for entry in runs:
        entry["keys_equal_expected"] = sorted(entry["normalized_keys"]) == entry["expected_keys"]
        entry["count_equals_normalized"] = entry["count_rows"] == len(entry["normalized_keys"])
        entry["every_request_carries_the_prefix"] = entry["request_prefixes"] == [entry["prefix"]]
        print(entry["mode"], repr(entry["prefix"]), entry["exit_code"], entry["count_rows"],
              entry["keys_equal_expected"], entry["request_prefixes"], file=sys.stderr)  # fmt: skip
    refused = {}
    for prefix in PREFIX_REFUSED:
        try:
            adapters.compile_command(
                ADAPTER,
                TOOL,
                mode="list-storage-tsv",
                bucket=bucket,
                region=REGION,
                prefix=prefix,
                sink_dir="/sink",
                endpoint_url=proxy,
            )
            refused[prefix] = "compiled"
        except Exception as exc:  # compile_command wraps the refusal
            refused[prefix] = f"refused: {exc}"
    summary = {
        "image": image,
        "endpoint": endpoint,
        "proxy": proxy,
        "bucket": bucket,
        "keys": KEYS,
        "runs": runs,
        "compile_refusals": refused,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:5]))
