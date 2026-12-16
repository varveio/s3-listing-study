"""Run the obstore adapter against the pinned Go replay server, counting requests by shape.

Usage (from the repository root, inside its uv environment):

    python observe_replay.py SUBJECT_IMAGE OUT_DIR

SUBJECT_IMAGE is the locally built toolbox stage holding /opt/obstore-venv and
/opt/obstore/obstore_list.py. The server is the image benchmark.replay
approves for the Go instrument, pulled by digest. OUT_DIR receives the
generated fixtures (not committed), each run's captures and summary.json.

Two fixtures, each generated with benchmark.replay_fixture's own writer
(DuckDB 1.5.5) and sorted into a SeekParquet dataset by the server image's own
``sort-fixture``:

* ``canary``: benchmark/fixtures/replay-canary/generate.sql, 2,048 objects in
  sixteen groups (the replay runner canary's fixture);
* ``f3000``: fixture-3000.sql beside this file, exactly 3,000 objects, twelve
  with characters XML or URL encoding has to carry.

The server runs as the harness renders a Go case for the serial screen cohort
(benchmark.drivers.gcp_batch): its serve flags and environment, latency
injected at the FourCast deadlines, one vCPU and 4 GiB, on host networking.
The subject runs as the worker runs it (uid 10001, the worker's base subject
environment, 2 vCPU and 2 GiB, fd 1 landed in the product file). Each run is
bracketed by two scrapes of the server's /metrics, and its record is the change
in every counter between them, so the counts are the server's own. Unsupported
requests are then sent with urllib to record what the server answers them.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import duckdb

from benchmark import adapters, replay_fixture
from benchmark.runtime.contract import parse_line

SERVER_IMAGE = (
    "ghcr.io/varveio/swath-replay@sha256:"
    "47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d"
)
ADAPTER = Path("tools/obstore/adapter")
TOOL = "obstore"
MODE = "stream-jsonl"
REGION = "us-east-1"
BUCKET = "obstore-replay-fixture"
# Overridable: another process on a shared host may already hold the default.
PORT = int(os.environ.get("OBSTORE_OBS_REPLAY_PORT", "47190"))
METRICS_PORT = PORT + 2
ENDPOINT = f"http://127.0.0.1:{PORT}"
METRICS = f"http://127.0.0.1:{METRICS_PORT}"
DEADLINES = "worker_page=85ms,pivot_probe=35ms,structure_probe=37ms"
SERVER_NAME = "obstore-obs-replay"
SERVE_FLAGS = (
    # benchmark.drivers.gcp_batch.render_batch_job for a Go case, with the go-screen
    # plan's replay defaults; ports are this observation's own.
    "--serving-mode",
    "sorted",
    "--parquet-connections",
    "64",
    "--max-concurrent-requests",
    "4096",
    "--prefetch-window-rows",
    "12500",
    "--prefetch-max-windows",
    "192",
    "--list-index=true",
    "--inject-latency",
    DEADLINES,
    "--latency-scale",
    "1.0",
)
SERVER_ENV = {"GOMAXPROCS": "1", "GOMEMLIMIT": str(4 * 1024**3 * 75 // 100)}
SUBJECT_ENV = {
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME": "/home/s3study",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "AWS_EC2_METADATA_DISABLED": "true",
    "AWS_REGION": REGION,
    "AWS_DEFAULT_REGION": REGION,
}
FIXTURES = {
    "canary": Path("benchmark/fixtures/replay-canary/generate.sql"),
    "f3000": Path("tools/obstore/receipts/observations-v0.12.1/replay/fixture-3000.sql"),
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sh(*argv: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, check=check)


def generate(name: str, out: Path) -> dict[str, object]:
    base = out / "fixtures" / name
    capture = base / "capture"
    dataset = base / "seekparquet"
    replay_fixture.generate_parquet(FIXTURES[name], capture / "part-00000.parquet")
    capture_digest, _rows = replay_fixture.fixture_manifest(capture)
    dataset.mkdir(parents=True)
    dataset.chmod(0o777)
    done = sh(
        "docker", "run", "--rm", "--user", str(os.getuid()),
        "-v", f"{capture}:/capture:ro", "-v", f"{dataset}:/out",
        SERVER_IMAGE, "sort-fixture",
        "--capture", "/capture/part-00000.parquet", "--output", "/out",
    )  # fmt: skip
    keys = [
        row[0].decode("utf-8")
        for row in duckdb.sql(
            f"SELECT key FROM read_parquet('{capture / 'part-00000.parquet'}') ORDER BY key"
        ).fetchall()
    ]
    return {
        "query": str(FIXTURES[name]),
        "query_sha256": sha256(FIXTURES[name]),
        "capture_staging_digest": capture_digest,
        "sort_fixture_stdout": done.stdout,
        "sort_fixture_stderr": done.stderr,
        "seekparquet_manifest_sha256": replay_fixture.seekparquet_identity(dataset),
        "rows": len(keys),
        "path": dataset.relative_to(out).as_posix(),
        "keys": keys,
    }


def http(url: str, method: str = "GET") -> dict[str, object]:
    request = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return {
                "status": response.status,
                "body": response.read()[:300].decode(errors="replace"),
            }
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "body": exc.read()[:300].decode(errors="replace")}


def scrape() -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
    with urllib.request.urlopen(f"{METRICS}/metrics", timeout=10) as response:
        document = json.load(response)
    values: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
    for meter in document["meters"]:
        if meter["type"] in ("counter", "timer"):
            values[(meter["name"], tuple(sorted(meter["tags"].items())))] = float(meter["count"])
    return values


def delta(before: dict, after: dict) -> dict[str, float]:  # type: ignore[type-arg]
    changed: dict[str, float] = {}
    for key in sorted(set(before) | set(after)):
        change = after.get(key, 0.0) - before.get(key, 0.0)
        if change:
            name, tags = key
            label = name + ("{" + ",".join(f"{k}={v}" for k, v in tags) + "}" if tags else "")
            changed[label] = change
    return changed


def start_server(dataset: str) -> dict[str, object]:
    sh("docker", "rm", "-f", SERVER_NAME, check=False)
    argv = (
        "serve", "--fixture", "/fixture", "--bucket", BUCKET, "--host", "127.0.0.1",
        "--port", str(PORT), "--metrics-port", str(METRICS_PORT), *SERVE_FLAGS,
    )  # fmt: skip
    sh(
        "docker", "run", "-d", "--name", SERVER_NAME, "--network", "host",
        "--cpus", "1", "--memory", "4g",
        *(arg for key, value in SERVER_ENV.items() for arg in ("-e", f"{key}={value}")),
        "-v", f"{dataset}:/fixture:ro", SERVER_IMAGE, *argv,
    )  # fmt: skip
    for _ in range(120):
        try:
            urllib.request.urlopen(f"{METRICS}/healthz", timeout=2).read()
            break
        except (OSError, urllib.error.URLError):
            time.sleep(0.25)
    else:
        raise SystemExit("replay server did not become ready")
    return {"argv": list(argv), "env": SERVER_ENV}


def stop_server() -> str:
    logs = sh("docker", "logs", SERVER_NAME, check=False)
    sh("docker", "rm", "-f", SERVER_NAME, check=False)
    return logs.stdout + logs.stderr


def run(name: str, image: str, out: Path, expected: list[str] | None, **request: object) -> dict:  # type: ignore[type-arg]
    attempt = out / "runs" / name
    attempt.mkdir(parents=True)
    argv, capsule_env = adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=MODE,
        region=REGION,
        endpoint_url=ENDPOINT,
        **request,  # type: ignore[arg-type]
    )
    product = attempt / adapters.mode_manifest(ADAPTER, TOOL, MODE).product_file
    command = [
        "docker", "run", "--rm", "--network", "host", "--user", "10001:10001",
        "--workdir", "/opt/obstore", "--cpus", "2", "--memory", "2g",
        *(arg for key, value in sorted({**SUBJECT_ENV, **capsule_env}.items())
          for arg in ("-e", f"{key}={value}")),
        image, *argv,
    ]  # fmt: skip
    before = scrape()
    with open(product, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(command, stdout=stdout, stderr=stderr, check=False)
    time.sleep(0.5)
    after = scrape()
    record: dict[str, object] = {
        "request": request,
        "argv": list(argv),
        "exit_code": done.returncode,
        "stderr": (attempt / "stderr.txt").read_text(errors="replace"),
        "server_counter_deltas": delta(before, after),
    }
    prefix = str(request.get("prefix", ""))
    if done.returncode == 0:
        normalized = attempt / "normalized.txt"
        adapters.normalize_to_path(ADAPTER, TOOL, MODE, prefix, normalized, input_path=product)
        records = [parse_line(line) for line in normalized.read_bytes().splitlines()]
        keys = [r.key.decode("utf-8") for r in records]
        record["normalized_rows"] = len(records)
        record["count_rows"] = adapters.count_rows(ADAPTER, TOOL, MODE, prefix, product, attempt)
        record["normalized_sha256"] = sha256(normalized)
        record["keys_equal_fixture_in_order"] = keys == expected
        record["first_record"] = (
            normalized.read_bytes().splitlines()[0].decode() if records else None
        )
        record["fields_populated"] = {
            field: sum(getattr(r, field) is not None for r in records)
            for field in ("size", "etag", "mtime", "storage_class")
        }
    print(name, done.returncode, record.get("normalized_rows"), file=sys.stderr)
    return record


def unsupported() -> dict[str, object]:
    before = scrape()
    answers = {
        "GET /bucket (ListObjects v1)": http(f"{ENDPOINT}/{BUCKET}"),
        "GET /bucket?location": http(f"{ENDPOINT}/{BUCKET}?location"),
        "HEAD /bucket": http(f"{ENDPOINT}/{BUCKET}", "HEAD"),
        "GET /bucket?versions": http(f"{ENDPOINT}/{BUCKET}?versions"),
        "GET /bucket/key (GetObject)": http(f"{ENDPOINT}/{BUCKET}/group-00/object-000000.dat"),
        "GET /other-bucket?list-type=2": http(f"{ENDPOINT}/no-such-bucket?list-type=2"),
    }
    after = scrape()
    return {"answers": answers, "server_counter_deltas": delta(before, after)}


def main(image: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    summary: dict[str, object] = {
        "subject_image": image,
        "subject_image_id": sh(
            "docker", "image", "inspect", image, "--format", "{{.Id}}"
        ).stdout.strip(),
        "server_image": SERVER_IMAGE,
        "server_version": sh("docker", "run", "--rm", SERVER_IMAGE, "--version").stdout.strip(),
        "deadlines": DEADLINES,
    }
    for name in FIXTURES:
        fixture = generate(name, out)
        keys = fixture.pop("keys")
        assert isinstance(keys, list)
        server = start_server(str(out / str(fixture["path"])))
        runs: dict[str, object] = {}
        runs["whole-bucket"] = run(f"{name}-whole-bucket", image, out, keys, bucket=BUCKET)
        if name == "canary":
            runs["prefix-group-03"] = run(
                "canary-prefix-group-03", image, out,
                [k for k in keys if k.startswith("group-03/")], bucket=BUCKET, prefix="group-03/",
            )  # fmt: skip
            runs["no-such-bucket"] = run(
                "canary-no-such-bucket", image, out, None, bucket="no-such-bucket"
            )
            fixture["unsupported_requests"] = unsupported()
        fixture["server"] = server
        fixture["runs"] = runs
        fixture["server_log"] = stop_server()
        summary[name] = fixture
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
