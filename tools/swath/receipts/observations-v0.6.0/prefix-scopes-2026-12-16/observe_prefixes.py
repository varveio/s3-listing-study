"""Run every adapter mode over a prefix holding nothing and a prefix holding keys.

Usage (from the repository root, inside its uv environment):

    python observe_prefixes.py IMAGE ENDPOINT BUCKET KEYS_JSONL OUT_DIR

The same harness path as ``../adapter-modes/observe.py``: argv and environment
compiled by the harness's loader with the target prefix, the subject run in
IMAGE with the sink mounted at /sink, then ``count_rows`` and ``normalize``
(handed the prefix, as the worker and the verifier hand it) on what landed.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from benchmark import adapters
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/swath/adapter")
TOOL = "swath"
MODES = ("list-tsv", "list-tsv-zst", "list-dataset")
PREFIXES = {"empty": "nothing-here/", "keys": "data/d01/"}
REGION = "us-east-1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(mode: str, prefix: str, image: str, endpoint: str, bucket: str, attempt: Path) -> dict:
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
    normalized = attempt / "normalized.txt"
    dataset = product if manifest.product_channel == "dataset" else None
    adapters.normalize_to_path(
        ADAPTER,
        TOOL,
        mode,
        prefix,
        normalized,
        input_path=None if dataset else product,
        dataset=dataset,
    )
    countable = attempt / "stdout.log" if dataset else product
    if dataset:
        countable.touch()
    count = adapters.count_rows(ADAPTER, TOOL, mode, prefix, countable, native)
    records = [parse_line(line) for line in normalized.read_bytes().splitlines()]
    report = json.loads((native / "swath-report.json").read_text())
    facts = {
        "argv": list(argv),
        "env": env,
        "exit_code": done.returncode,
        "normalized_rows": len(records),
        "count_rows": count,
        "keys": [record.key.decode("utf-8") for record in records],
        "report_outcome": report["outcome"],
        "report_invocation_source": report["invocation"].get("source"),
        "report_output_text": report["output"].get("text"),
        "sink_files": {
            path.relative_to(native).as_posix(): sha256(path)
            for path in sorted(native.rglob("*"))
            if path.is_file()
        },
    }
    if dataset:
        manifest_json = json.loads((product / "manifest.json").read_text())
        extension = manifest_json["extensions"]["swath"]
        facts["manifest_parts"] = len(manifest_json["parts"])
        facts["manifest_source"] = extension["source"]
        facts["manifest_scope"] = extension["scope"]
    return facts


def main(image: str, endpoint: str, bucket: str, keys_path: str, out_dir: str) -> int:
    populated = [json.loads(line) for line in Path(keys_path).read_text().splitlines()]
    out = Path(out_dir).resolve()
    summary: dict[str, object] = {"image": image, "endpoint": endpoint, "bucket": bucket}
    for label, prefix in PREFIXES.items():
        expected = [key for key in populated if key.startswith(prefix)]
        for mode in MODES:
            facts = run(mode, prefix, image, endpoint, bucket, out / label / mode)
            facts["keys_equal_populated_under_prefix"] = facts["keys"] == expected
            summary[f"{label}/{mode}"] = facts
            print(label, mode, facts["exit_code"], facts["normalized_rows"], file=sys.stderr)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:6]))
