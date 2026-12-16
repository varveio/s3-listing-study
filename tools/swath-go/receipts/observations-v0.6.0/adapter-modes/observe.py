"""Run every adapter mode end to end: command.py -> real binary -> normalize.py.

Usage (from the repository root, inside its uv environment):

    python observe.py IMAGE ENDPOINT BUCKET KEYS_JSONL OUT_DIR

IMAGE is the locally built toolbox stage holding /opt/swath/swath. ENDPOINT is
an S3-compatible endpoint reachable from the host network. KEYS_JSONL is the key
list the bucket was populated with. Each mode's sink is OUT_DIR/<mode>/native,
mounted at /sink, the sink layout the worker gives a subject; the capsule's
argv and environment are compiled by the harness's own loader.

A last step, `closed-early`, runs the `list-tsv` argv with its stdout piped
into a reader that exits without reading, inside the container, and keeps the
run report Swath writes for that.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

from benchmark import adapters
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/swath-go/adapter")
TOOL = "swath-go"
MODES = ("list-tsv", "list-tsv-zst", "list-dataset")
REGION = "us-east-1"
ALLOCATION = (
    "echo memory.max=$(cat /sys/fs/cgroup/memory.max); echo nproc=$(nproc); "
    "df -B1 --output=fstype,size,avail /sink | tail -1"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def docker(image: str, native: Path, env: dict[str, str], entrypoint: str, *args: str) -> list[str]:
    return [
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
        *(("--entrypoint", entrypoint) if entrypoint else ()),
        image,
        *args,
    ]


def compile_mode(mode: str, bucket: str, endpoint: str) -> tuple[tuple[str, ...], dict[str, str]]:
    return adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=mode,
        bucket=bucket,
        region=REGION,
        sink_dir="/sink",
        endpoint_url=endpoint,
    )


def run_mode(
    mode: str, image: str, endpoint: str, bucket: str, out: Path, expected: list[bytes]
) -> tuple[dict[str, object], list[bytes]]:
    attempt = out / mode
    native = attempt / "native"
    native.mkdir(parents=True)
    os.chmod(native, 0o777)
    argv, env = compile_mode(mode, bucket, endpoint)
    allocation = subprocess.run(
        docker(image, native, env, "/bin/sh", "-c", ALLOCATION),
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    manifest = adapters.mode_manifest(ADAPTER, TOOL, mode)
    product = native / manifest.product_file
    command = docker(image, native, env, "", *argv)
    # On the stdout channel fd 1 is the product, as the worker lands it.
    stdout_path = product if manifest.product_channel == "stdout" else Path(os.devnull)
    started = time.monotonic()
    with open(stdout_path, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(command, stdout=stdout, stderr=stderr, check=False)
    wall = time.monotonic() - started
    normalized = attempt / "normalized.txt"
    dataset = product if manifest.product_channel == "dataset" else None
    adapters.normalize_to_path(
        ADAPTER,
        TOOL,
        mode,
        "",
        normalized,
        input_path=None if dataset else product,
        dataset=dataset,
    )
    records = [parse_line(line) for line in normalized.read_bytes().splitlines()]
    # A dataset has no single product path; the worker hands count_rows its
    # stdout log and the sink root, as here.
    countable = attempt / "stdout.log" if dataset else product
    if dataset:
        countable.touch()
    count = adapters.count_rows(ADAPTER, TOOL, mode, "", countable, native)
    keys = [record.key for record in records]
    files = sorted(
        path.relative_to(native).as_posix() for path in native.rglob("*") if path.is_file()
    )
    report = json.loads((native / "swath-report.json").read_text())
    print(mode, done.returncode, len(records), count, keys == expected, file=sys.stderr)
    return {
        "argv": list(argv),
        "env": env,
        "allocation": allocation.strip().splitlines(),
        "exit_code": done.returncode,
        "container_wall_s": round(wall, 3),
        "normalized_rows": len(records),
        "count_rows": count,
        "keys_equal_populated": keys == expected,
        "fields_populated": {
            name: sum(getattr(record, name) is not None for record in records)
            for name in ("size", "etag", "mtime", "storage_class")
        },
        "report_outcome": report["outcome"],
        "report_invocation": report["invocation"],
        "normalized_sha256": sha256(normalized),
        "sink_files": {name: sha256(native / name) for name in files},
    }, keys


def closed_early(image: str, endpoint: str, bucket: str, out: Path) -> dict[str, object]:
    native = out / "closed-early" / "native"
    native.mkdir(parents=True)
    os.chmod(native, 0o777)
    argv, env = compile_mode("list-tsv", bucket, endpoint)
    script = f"set -o pipefail; {shlex.join(argv)} | true; echo exits=${{PIPESTATUS[*]}}"
    done = subprocess.run(
        docker(image, native, env, "/bin/bash", "-c", script),
        capture_output=True,
        check=False,
        text=True,
    )
    report = json.loads((native / "swath-report.json").read_text())
    return {
        "script": script,
        "stdout": done.stdout,
        "stderr": done.stderr,
        "report_outcome": report["outcome"],
        "report_output_text": report["output"].get("text"),
    }


def main(image: str, endpoint: str, bucket: str, keys_path: str, out_dir: str) -> int:
    expected = [
        json.loads(line).encode("utf-8") for line in Path(keys_path).read_text().splitlines()
    ]
    out = Path(out_dir).resolve()
    summary: dict[str, object] = {"image": image, "endpoint": endpoint, "bucket": bucket}
    key_sets: dict[str, list[bytes]] = {}
    for mode in MODES:
        summary[mode], key_sets[mode] = run_mode(mode, image, endpoint, bucket, out, expected)
    first = key_sets[MODES[0]]
    summary["cross_mode_keys_agree"] = all(keys == first for keys in key_sets.values())
    digests = {summary[mode]["normalized_sha256"] for mode in MODES}  # type: ignore[index]
    summary["cross_mode_normalized_identical"] = len(digests) == 1
    summary["closed-early"] = closed_early(image, endpoint, bucket, out)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:6]))
