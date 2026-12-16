"""Real v0.6.0 products whose objects carry years 0000, 0001 and 0987.

Usage, from the repository root inside its uv environment:

    python tools/swath/receipts/observations-v0.6.0/early-times-2026-12-16/\
observe_early_times.py IMAGE PORT OUT_DIR

Starts ``fake_s3.py`` (beside this script) on 127.0.0.1:PORT, whose objects'
LastModified values are chosen, including ``0001-01-01T00:30:00+01:00``, an
instant in year 0000 UTC, under ``t/``, and under ``u/`` two whose UTC years
fall outside 0000-9999. Then the same harness path as
``../edge-products-2026-12-16/observe_edges.py``: the capsule compiles argv and
environment for each prefix, the subject lists it in IMAGE with the sink at
/sink, and ``count_rows`` and ``normalize_to_path`` read the product. The
endpoint's request lines are kept in ``requests.txt``.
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
from benchmark.runtime.contract import parse_line

ADAPTER = Path(__file__).resolve().parents[3] / "adapter"
TOOL = "swath"
MODES = ("list-tsv", "list-tsv-zst", "list-dataset")
REGION = "us-east-1"
CASES = [(prefix, mode, ()) for prefix in ("t/", "u/") for mode in MODES]
BUCKET = "early-bucket"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(
    prefix: str,
    mode: str,
    extra: tuple[str, ...],
    image: str,
    endpoint: str,
    bucket: str,
    out: Path,
) -> dict[str, object]:
    attempt = out / prefix.strip("/") / mode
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


def main(image: str, port: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True)
    image_id = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()
    server = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).with_name("fake_s3.py")),
            port,
            str(out / "requests.txt"),
        ]
    )
    try:
        time.sleep(1)
        endpoint = f"http://127.0.0.1:{port}"
        summary: dict[str, object] = {
            "image": image,
            "image_id": image_id,
            "endpoint": endpoint,
            "bucket": BUCKET,
        }
        for prefix, mode, extra in CASES:
            summary[f"{prefix}{mode}"] = run(prefix, mode, extra, image, endpoint, BUCKET, out)
    finally:
        server.terminate()
        server.wait()
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:4]))
