"""Run both adapter modes end to end against a local S3 emulator.

Usage (from the repository root, inside its uv environment):

    python observe.py IMAGE ENDPOINT BUCKET UNFRAMEABLE_BUCKET KEYS_JSONL OUT_DIR

IMAGE is the locally built toolbox stage holding /opt/datachain. ENDPOINT is an
S3-compatible endpoint reachable from the host network. Each run's sink is
OUT_DIR/<run>/native, mounted at /sink as the worker mounts it; argv and the
capsule environment are compiled by the harness's own loader, and the subject's
environment is the worker's (`benchmark.measure.subject_env`). Every run's
container sees CPUs 0-1 (`--cpuset-cpus 0-1`), as a 2-vCPU subject allocation
would. The worker's paths are used for the product: fd 1 lands in the declared
file on the stdout channel; `normalize_to_path` (the verifier's path) and
`count_rows` (the worker's path) read what landed.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from benchmark import adapters
from benchmark.measure import subject_env
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/datachain/adapter")
TOOL = "datachain"
REGION = "us-east-1"
WORKDIR = "/opt/datachain"
ALLOCATION = (
    "echo memory.max=$(cat /sys/fs/cgroup/memory.max); "
    "/opt/datachain-venv/bin/python -I -c "
    "'import datachain.utils as u; print(\"usable_cpu_count=\", u.usable_cpu_count())'"
)
# A test credential LocalStack accepts; it is not a secret.
TEST_CREDENTIAL = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}

RUNS = (
    # (name, mode, bucket key, prefix, config, signed)
    ("list-storage-tsv", "list-storage-tsv", "main", "", {}, False),
    ("read-storage-snapshot", "read-storage-snapshot", "main", "", {}, False),
    ("list-storage-tsv-range-off", "list-storage-tsv", "main", "", {"range_listing": "off"}, False),
    (
        "read-storage-snapshot-range-off",
        "read-storage-snapshot",
        "main",
        "",
        {"range_listing": "off"},
        False,
    ),
    ("list-storage-tsv-signed", "list-storage-tsv", "main", "", {}, True),
    ("list-storage-tsv-prefix", "list-storage-tsv", "main", "data/d01/", {}, False),
    ("read-storage-snapshot-prefix", "read-storage-snapshot", "main", "data/d01/", {}, False),
    ("list-storage-tsv-unframeable", "list-storage-tsv", "unframeable", "", {}, False),
    ("read-storage-snapshot-unframeable", "read-storage-snapshot", "unframeable", "", {}, False),
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def docker(image: str, native: Path, env: dict[str, str], *args: str) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        "host",
        "--cpuset-cpus",
        "0-1",
        "--user",
        "10001:10001",
        "--workdir",
        WORKDIR,
        *(arg for key, value in sorted(env.items()) for arg in ("-e", f"{key}={value}")),
        "-v",
        f"{native}:/sink",
        image,
        *args,
    ]


def run(
    spec: tuple[str, str, str, str, dict[str, str], bool],
    image: str,
    endpoint: str,
    buckets: dict[str, str],
    out: Path,
) -> tuple[dict[str, object], list[bytes] | None]:
    name, mode, bucket_key, prefix, config, signed = spec
    bucket = buckets[bucket_key]
    attempt = out / name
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
        signed=signed,
        config=config,
        sink_dir="/sink",
        endpoint_url=endpoint,
    )
    env = subject_env(REGION, capsule_env, TEST_CREDENTIAL if signed else {})
    allocation = subprocess.run(
        [*docker(image, native, env, "/bin/sh", "-c", ALLOCATION)],
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    manifest = adapters.mode_manifest(ADAPTER, TOOL, mode)
    product = native / manifest.product_file
    stdout_path = product if manifest.product_channel == "stdout" else attempt / "stdout.txt"
    started = time.monotonic()
    with open(stdout_path, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(
            docker(image, native, env, *argv), stdout=stdout, stderr=stderr, check=False
        )
    wall = time.monotonic() - started
    dataset = product if manifest.product_channel == "dataset" else None
    normalized = attempt / "normalized.txt"
    result: dict[str, object] = {
        "mode": mode,
        "bucket": bucket,
        "prefix": prefix,
        "config": config,
        "signed": signed,
        "argv": list(argv),
        "capsule_env": capsule_env,
        "subject_env_keys": sorted(env),
        "allocation": allocation.strip().splitlines(),
        "exit_code": done.returncode,
        "container_wall_s": round(wall, 3),
        "stdout_bytes": stdout_path.stat().st_size,
    }
    keys: list[bytes] | None = None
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
        keys = [record.key for record in records]
        result["normalized_rows"] = len(records)
        result["normalized_sha256"] = sha256(normalized)
        result["fields_populated"] = {
            field: sum(getattr(record, field) is not None for record in records)
            for field in ("size", "etag", "mtime", "storage_class")
        }
    except adapters.AdapterError as exc:
        result["normalize_error"] = str(exc)
        normalized.unlink(missing_ok=True)
    try:
        countable = product if manifest.product_channel == "stdout" else stdout_path
        result["count_rows"] = adapters.count_rows(ADAPTER, TOOL, mode, prefix, countable, native)
    except adapters.AdapterError as exc:
        result["count_rows_error"] = str(exc)
    files = sorted(p.relative_to(native).as_posix() for p in native.rglob("*") if p.is_file())
    result["sink_files"] = {
        path: {"bytes": (native / path).stat().st_size, "sha256": sha256(native / path)}
        for path in files
    }
    result["sink_dirs"] = sorted(
        p.relative_to(native).as_posix() for p in native.rglob("*") if p.is_dir()
    )
    print(name, done.returncode, result.get("normalized_rows"), file=sys.stderr)
    return result, keys


def main(
    image: str, endpoint: str, bucket: str, unframeable: str, keys_path: str, out_dir: str
) -> int:
    populated = [json.loads(line) for line in Path(keys_path).read_text().splitlines()]
    all_keys = [entry["key"].encode("utf-8") for entry in populated]
    # DataChain drops keys ending in "/" and keys starting with "/".
    expected = [k for k in all_keys if not k.endswith(b"/") and not k.startswith(b"/")]
    expected_prefix = [k for k in expected if k.startswith(b"data/d01/")]
    out = Path(out_dir).resolve()
    image_id = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()
    summary: dict[str, object] = {
        "image": image,
        "image_id": image_id,
        "endpoint": endpoint,
        "buckets": {"main": bucket, "unframeable": unframeable},
        "populated_keys": len(all_keys),
        "dropped_by_rule": [k.decode() for k in all_keys if k not in expected],
        "runs": {},
    }
    runs: dict[str, object] = {}
    key_sets: dict[str, list[bytes] | None] = {}
    for spec in RUNS:
        runs[spec[0]], key_sets[spec[0]] = run(
            spec, image, endpoint, {"main": bucket, "unframeable": unframeable}, out
        )
    for name, keys in key_sets.items():
        if keys is None:
            continue
        want = expected_prefix if name.endswith("-prefix") else expected
        entry = runs[name]
        assert isinstance(entry, dict)
        entry["key_set_equals_expected"] = sorted(keys) == sorted(want)
        entry["keys_in_byte_order"] = keys == sorted(keys)
    summary["runs"] = runs
    whole = [n for n in key_sets if not n.endswith(("-prefix", "-unframeable"))]
    digests = {hashlib.sha256(b"\n".join(sorted(key_sets[n] or []))).hexdigest() for n in whole}
    summary["whole_bucket_runs_agree_on_key_set"] = len(digests) == 1
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:7]))
