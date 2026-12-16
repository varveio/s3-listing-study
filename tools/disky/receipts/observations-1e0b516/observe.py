"""Run disky's adapter modes end to end against LocalStack and against the replay server.

Usage (from the repository root, inside its uv environment):

    python observe.py localstack IMAGE ENDPOINT CONTAINER BUCKET KEYS_JSONL OUT_DIR
    python observe.py replay IMAGE REPLAY_PORT METRICS_PORT BUCKET KEYS_JSONL OBJECTS_JSONL OUT_DIR

IMAGE is the locally built `disky_install` stage. For `localstack`, ENDPOINT is
the emulator's URL and CONTAINER its container name, whose request log counts
the operations each run sent. For `replay`, the Go replay server listens on
127.0.0.1:REPLAY_PORT with its meters on METRICS_PORT; every run goes through
`replay/proxy.py`, started fresh per run, which logs each request's method and
answer and, for three runs, answers HEAD itself (`400`, `404`, `fixture`).

Each run's argv and environment come from `tools/disky/adapter/command.py`
through the harness's own loader. Where the adapter refuses a run (adaptive
mode, or a prefix, on a custom endpoint), the refusal is recorded and the run
is made anyway with the argv the adapter compiles for live S3 plus `-E
ENDPOINT` and the adapter's endpoint environment, marked `direct`, so the
observation shows what the refusal prevents. The sink is OUT_DIR/<run>/native,
mounted at /sink. After each run the harness's own `normalize_to_path` and
`count_rows` read what landed, when disky marked it finished.
"""

from __future__ import annotations

import collections
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from benchmark import adapters
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/disky/adapter")
TOOL = "disky"
REGION = "us-east-1"
HERE = Path(__file__).resolve().parent
ALLOCATION = "echo memory.max=$(cat /sys/fs/cgroup/memory.max); echo nproc=$(nproc)"
CREDENTIALS = {"AWS_ACCESS_KEY_ID": "observation", "AWS_SECRET_ACCESS_KEY": "observation"}
"""disky signs every request; LocalStack and the replay server ignore the values."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def docker(image: str, native: Path, env: dict[str, str], *args: str, entry: str = "") -> list[str]:
    base_env = {"TZ": "UTC", "AWS_EC2_METADATA_DISABLED": "true", "HOME": "/home/s3study"}
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        "host",
        "--user",
        "10001:10001",
        "--workdir",
        "/tmp",
        *(
            arg
            for key, value in sorted({**base_env, **CREDENTIALS, **env}.items())
            for arg in ("-e", f"{key}={value}")
        ),
        "-v",
        f"{native}:/sink",
        "--entrypoint",
        entry or "/opt/disky-venv/bin/disk-tree",
        image,
        *args,
    ]


def compile_run(
    mode: str, bucket: str, endpoint: str, prefix: str, config: dict[str, object]
) -> tuple[tuple[str, ...], dict[str, str], str | None, bool]:
    """The adapter's argv and env, or its refusal plus the live-S3 argv with `-E` added."""
    try:
        argv, env = adapters.compile_command(
            ADAPTER,
            TOOL,
            mode=mode,
            bucket=bucket,
            region=REGION,
            prefix=prefix,
            signed=True,
            config=config,
            sink_dir="/sink",
            endpoint_url=endpoint,
        )
        return argv, env, None, False
    except adapters.AdapterError as exc:
        refusal = str(exc)
    argv, _ = adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=mode,
        bucket=bucket,
        region=REGION,
        prefix=prefix,
        signed=True,
        config=config,
        sink_dir="/sink",
    )
    return (*argv, "-E", endpoint), {"DT_S3_ADDRESSING_STYLE": "path"}, refusal, True


def read_product(native: Path, mode: str, prefix: str, expected: list[bytes]) -> dict[str, object]:
    listing = native / "listing"
    files = sorted(p.relative_to(native).as_posix() for p in native.rglob("*") if p.is_file())
    result: dict[str, object] = {"sink_files": {name: sha256(native / name) for name in files}}
    marker = listing / "_SUCCESS.json"
    if marker.exists():
        document = json.loads(marker.read_text())
        result["marker"] = {
            "objects": document["objects"],
            "prefix": document["prefix"],
            "range_starts": [entry[0] for entry in document["ranges"]],
            "range_rows": [entry[2] for entry in document["ranges"]],
        }
    normalized = native.parent / "normalized.txt"
    try:
        adapters.normalize_to_path(ADAPTER, TOOL, mode, prefix, normalized, dataset=listing)
    except adapters.AdapterError as exc:
        result["normalize"] = {"refused": str(exc)[-400:]}
        if normalized.exists():
            normalized.unlink()
        return result
    records = [parse_line(line) for line in normalized.read_bytes().splitlines()]
    stdout_log = native.parent / "stdout.log"
    stdout_log.touch()
    count = adapters.count_rows(ADAPTER, TOOL, mode, prefix, stdout_log, native)
    keys = [record.key for record in records]
    scoped = [key for key in expected if key.startswith(prefix.encode())]
    result["normalize"] = {
        "rows": len(records),
        "count_rows": count,
        "keys_equal_expected": keys == scoped,
        "missing": [key.decode("utf-8", "replace") for key in sorted(set(scoped) - set(keys))],
        "unexpected": [key.decode("utf-8", "replace") for key in sorted(set(keys) - set(scoped))],
        "fields_populated": {
            name: sum(getattr(record, name) is not None for record in records)
            for name in ("size", "etag", "mtime", "storage_class")
        },
        "normalized_sha256": sha256(normalized),
    }
    return result


def run(
    name: str,
    image: str,
    out: Path,
    mode: str,
    bucket: str,
    endpoint: str,
    prefix: str,
    config: dict[str, object],
    expected: list[bytes],
    threads_override: str = "",
) -> tuple[dict[str, object], Path]:
    attempt = out / name
    native = attempt / "native"
    native.mkdir(parents=True)
    os.chmod(native, 0o777)
    argv, env, refusal, direct = compile_run(mode, bucket, endpoint, prefix, config)
    if threads_override:
        # A width the adapter refuses: its compiled argv with `-w` replaced.
        at = argv.index("-w") + 1
        argv = (*argv[:at], threads_override, *argv[at + 1 :])
        direct = True
    allocation = subprocess.run(
        docker(image, native, env, "-c", ALLOCATION, entry="/bin/sh"),
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    started = time.monotonic()
    with open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(
            docker(image, native, env, *argv[1:]), stdout=subprocess.DEVNULL, stderr=stderr
        )
    wall = time.monotonic() - started
    record: dict[str, object] = {
        "mode": mode,
        "prefix": prefix,
        "config": config,
        "argv": list(argv),
        "env": env,
        "adapter_refusal": refusal,
        "direct": direct,
        "threads_override": threads_override or None,
        "allocation": allocation.strip().splitlines(),
        "exit_code": done.returncode,
        "container_wall_s": round(wall, 3),
    }
    record.update(read_product(native, mode, prefix, expected))
    print(name, done.returncode, record.get("normalize"), file=sys.stderr)
    return record, attempt


def localstack_ops(container: str) -> list[str]:
    logs = subprocess.run(["docker", "logs", container], capture_output=True, text=True, check=True)
    return [
        line.split("AWS ", 1)[1].strip()
        for line in (logs.stdout + logs.stderr).splitlines()
        if "localstack.request.aws" in line and "AWS s3." in line
    ]


def localstack(
    image: str, endpoint: str, container: str, bucket: str, keys: str, out_dir: str
) -> int:
    expected = [json.loads(line).encode() for line in Path(keys).read_text().splitlines()]
    out = Path(out_dir).resolve()
    summary: dict[str, object] = {"image": image, "endpoint": endpoint, "bucket": bucket}
    runs = (
        ("adaptive", "adaptive", "", {"concurrency": 2}),
        ("serial", "serial", "", {}),
        ("adaptive-prefix-folder", "adaptive", "folder/", {"concurrency": 2}),
        ("adaptive-prefix-data", "adaptive", "data/", {"concurrency": 2}),
        # Prefixes spelled like options must reach disky literally.
        ("adaptive-prefix-option", "adaptive", "-a/", {"concurrency": 2}),
        ("serial-prefix-option", "serial", "--help/", {}),
        # -w 0, which the adapter refuses: the adaptive argv at -P 1 with -w 0.
        ("threads-0", "adaptive", "", {"concurrency": 1}),
    )
    for name, mode, prefix, config in runs:
        before = len(localstack_ops(container))
        override = "0" if name == "threads-0" else ""
        record, _ = run(
            name, image, out, mode, bucket, endpoint, prefix, config, expected, override
        )
        ops = localstack_ops(container)[before:]
        record["requests"] = dict(collections.Counter(ops))
        summary[name] = record
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


def meters(metrics_port: int) -> dict[str, float]:
    with urllib.request.urlopen(f"http://127.0.0.1:{metrics_port}/metrics") as response:
        document = json.load(response)
    found: dict[str, float] = {}
    for meter in document["meters"]:
        if meter["name"] in (
            "swath.replay.http.requests",
            "swath.replay.protocol.http.requests",
            "swath.replay.request.latency",
        ):
            tags = ",".join(f"{k}={v}" for k, v in sorted(meter["tags"].items()))
            found[f"{meter['name']}{{{tags}}}"] = float(meter.get("count") or 0)
    return found


def replay(
    image: str,
    replay_port: str,
    metrics_port: str,
    bucket: str,
    keys: str,
    objects: str,
    out_dir: str,
) -> int:
    expected = [json.loads(line).encode() for line in Path(keys).read_text().splitlines()]
    out = Path(out_dir).resolve()
    summary: dict[str, object] = {"image": image, "replay_port": int(replay_port), "bucket": bucket}
    runs = (
        ("serial", "serial", "", {}, "forward"),
        ("adaptive", "adaptive", "", {"concurrency": 2}, "forward"),
        ("serial-prefix-folder", "serial", "folder/", {}, "forward"),
        ("adaptive-head-400", "adaptive", "", {"concurrency": 2}, "400"),
        ("adaptive-head-404", "adaptive", "", {"concurrency": 2}, "404"),
        ("adaptive-head-fixture", "adaptive", "", {"concurrency": 2}, "fixture"),
    )
    proxy_port = int(replay_port) + 10
    endpoint = f"http://127.0.0.1:{proxy_port}"
    for name, mode, prefix, config, head in runs:
        log = out / name / "proxy.jsonl"
        log.parent.mkdir(parents=True)
        proxy = subprocess.Popen(
            [
                sys.executable,
                str(HERE / "replay" / "proxy.py"),
                str(proxy_port),
                replay_port,
                str(log),
                head,
                *((objects,) if head == "fixture" else ()),
            ]
        )
        time.sleep(1.5)
        try:
            before = meters(int(metrics_port))
            record, _ = run(name, image, out, mode, bucket, endpoint, prefix, config, expected)
            after = meters(int(metrics_port))
        finally:
            proxy.terminate()
            proxy.wait()
        lines = [json.loads(line) for line in log.read_text().splitlines()]
        record["head_answered_by"] = "replay server" if head == "forward" else f"proxy ({head})"
        record["requests"] = {
            f"{method} {status}": count
            for (method, status), count in sorted(
                collections.Counter((line["method"], line["status"]) for line in lines).items()
            )
        }
        record["head_targets"] = [
            f"{line['target']} -> {line['status']}" for line in lines if line["method"] == "HEAD"
        ]
        record["server_meters_delta"] = {
            key: after[key] - before.get(key, 0.0)
            for key in sorted(after)
            if after[key] - before.get(key, 0.0)
        }
        summary[name] = record
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    command, *arguments = sys.argv[1:]
    if command == "localstack":
        raise SystemExit(localstack(*arguments))
    if command == "replay":
        raise SystemExit(replay(*arguments))
    raise SystemExit(f"unknown command {command!r}")
