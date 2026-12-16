"""Run the obstore adapter end to end against a local S3 emulator.

Usage (from the repository root, inside its uv environment):

    python observe.py IMAGE ENDPOINT OUT_DIR

IMAGE is the locally built toolbox stage holding /opt/obstore-venv and
/opt/obstore/obstore_list.py. ENDPOINT is the emulator populate.py filled,
reachable from the host network. OUT_DIR holds populate.py's key lists and
receives each run's captures and summary.json.

Every run compiles argv with the harness's own loader
(``benchmark.adapters.compile_command``), runs it in the image as uid 10001
with the worker's base subject environment, lands fd 1 in the mode's declared
product file as the worker does on the stdout channel, then hands the product
to ``benchmark.adapters.normalize_to_path`` (the verifier's path) and
``benchmark.adapters.count_rows`` (the worker's path). A run the subject or the
adapter refuses is recorded with what refused it.

The last step, ``fused-after-error``, is not an adapter run: it imports obstore
directly in the image (probe_fused.py) to see what the list stream does when
it is iterated again after raising.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from benchmark import adapters
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/obstore/adapter")
TOOL = "obstore"
MODE = "stream-jsonl"
REGION = "us-east-1"
FIXTURE = "obstore-adapter-fixture"
BAD = "obstore-bad-keys"
SUBJECT_ENV = {
    # benchmark.measure.SUBJECT_ENV plus the region the worker adds.
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME": "/home/s3study",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "AWS_EC2_METADATA_DISABLED": "true",
    "AWS_REGION": REGION,
    "AWS_DEFAULT_REGION": REGION,
}
DUMMY_CREDENTIAL = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}
REFUSED_PREFIXES = ("data", "/", "/data/", "data//", "a/./", "a/../", "a//b/", "ctrl\x01/")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def docker(image: str, env: dict[str, str], *args: str, mount: Path | None = None) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--network",
        "host",
        "--user",
        "10001:10001",
        "--workdir",
        "/opt/obstore",
        "--cpus",
        "2",
        "--memory",
        "2g",
        *(arg for key, value in sorted(env.items()) for arg in ("-e", f"{key}={value}")),
        *(("-v", f"{mount}:/probe:ro") if mount else ()),
        image,
        *args,
    ]


def parsed_keys(path: Path) -> list[bytes]:
    """What object_store's Path::parse makes of each populated key that it accepts."""
    keys = []
    for line in path.read_text(encoding="utf-8").splitlines():
        key = json.loads(line)
        key = key.removeprefix("/")
        key = key.removesuffix("/")
        keys.append(key.encode("utf-8"))
    return keys


def run(
    name: str,
    image: str,
    endpoint: str,
    out: Path,
    *,
    bucket: str,
    prefix: str = "",
    signed: bool = False,
    config: dict[str, object] | None = None,
) -> tuple[dict[str, object], list[bytes] | None]:
    attempt = out / "runs" / name
    attempt.mkdir(parents=True)
    argv, capsule_env = adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=MODE,
        bucket=bucket,
        region=REGION,
        prefix=prefix,
        signed=signed,
        config=config,
        endpoint_url=endpoint,
    )
    env = {**SUBJECT_ENV, **capsule_env, **(DUMMY_CREDENTIAL if signed else {})}
    manifest = adapters.mode_manifest(ADAPTER, TOOL, MODE)
    product = attempt / manifest.product_file
    with open(product, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(docker(image, env, *argv), stdout=stdout, stderr=stderr, check=False)
    record: dict[str, object] = {
        "bucket": bucket,
        "prefix": prefix,
        "signed": signed,
        "config": config or {},
        "argv": list(argv),
        "capsule_env": capsule_env,
        "credential_env_keys": sorted(DUMMY_CREDENTIAL) if signed else [],
        "exit_code": done.returncode,
        "stderr": (attempt / "stderr.txt").read_text(encoding="utf-8", errors="replace"),
        "product_lines": product.read_bytes().count(b"\n"),
        "product_sha256": sha256(product),
    }
    normalized = attempt / "normalized.txt"
    keys: list[bytes] | None = None
    try:
        adapters.normalize_to_path(ADAPTER, TOOL, MODE, prefix, normalized, input_path=product)
        records = [parse_line(line) for line in normalized.read_bytes().splitlines()]
        keys = [r.key for r in records]
        record["normalized_rows"] = len(records)
        record["normalized_sha256"] = sha256(normalized)
        record["fields_populated"] = {
            name: sum(getattr(r, name) is not None for r in records)
            for name in ("size", "etag", "mtime", "storage_class")
        }
        record["count_rows"] = adapters.count_rows(ADAPTER, TOOL, MODE, prefix, product, attempt)
    except adapters.AdapterError as exc:
        record["adapter_refused"] = str(exc)
    print(name, done.returncode, record.get("normalized_rows"), file=sys.stderr)
    return record, keys


def refusals() -> dict[str, str]:
    refused: dict[str, str] = {}
    for prefix in REFUSED_PREFIXES:
        try:
            adapters.compile_command(
                ADAPTER, TOOL, mode=MODE, bucket=FIXTURE, region=REGION, prefix=prefix
            )
        except adapters.AdapterError as exc:
            refused[prefix] = str(exc)
        else:
            refused[prefix] = "ACCEPTED"
    return refused


def fused(image: str, endpoint: str, out: Path) -> dict[str, object]:
    probe = Path(__file__).resolve().parent
    done = subprocess.run(
        docker(
            image,
            SUBJECT_ENV,
            "/opt/obstore-venv/bin/python",
            "-I",
            "/probe/probe_fused.py",
            endpoint,
            BAD,
            "page-two",
            mount=probe,
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    return {"exit_code": done.returncode, "stdout": json.loads(done.stdout), "stderr": done.stderr}


def main(image: str, endpoint: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    image_id = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    summary: dict[str, object] = {"image": image, "image_id": image_id, "endpoint": endpoint}
    expected = parsed_keys(out / "keys-adapter-fixture.jsonl")
    runs: dict[str, object] = {}
    keysets: dict[str, list[bytes] | None] = {}
    plan: list[tuple[str, dict[str, object]]] = [
        ("fixture-unsigned", {"bucket": FIXTURE}),
        ("fixture-signed", {"bucket": FIXTURE, "signed": True}),
        ("fixture-chunk-size-1", {"bucket": FIXTURE, "config": {"chunk_size": 1}}),
        ("fixture-chunk-size-50-stated", {"bucket": FIXTURE, "config": {"chunk_size": 50}}),
        ("fixture-prefix-data-d03", {"bucket": FIXTURE, "prefix": "data/d03/"}),
        ("fixture-prefix-unicode", {"bucket": FIXTURE, "prefix": "unicode/café/"}),
        ("fixture-prefix-none-match", {"bucket": FIXTURE, "prefix": "absent/"}),
        ("fixture-prefix-dash-a", {"bucket": FIXTURE, "prefix": "-a/"}),
        ("fixture-prefix-dash-dash-help", {"bucket": FIXTURE, "prefix": "--help/"}),
        ("bad-empty-segment", {"bucket": BAD, "prefix": "empty-segment/"}),
        ("bad-dot-segment", {"bucket": BAD, "prefix": "dot-segment/"}),
        ("bad-dotdot-segment", {"bucket": BAD, "prefix": "dotdot-segment/"}),
        ("bad-control-0x01", {"bucket": BAD, "prefix": "control-0x01/"}),
        ("bad-control-0x7f", {"bucket": BAD, "prefix": "control-0x7f/"}),
        ("bad-page-two", {"bucket": BAD, "prefix": "page-two/"}),
        # 1,000 is not a multiple of 60: the unfinished chunk is lost with the error.
        (
            "bad-page-two-chunk-size-60",
            {"bucket": BAD, "prefix": "page-two/", "config": {"chunk_size": 60}},
        ),
        ("bad-whole-bucket", {"bucket": BAD}),
    ]
    for name, options in plan:
        runs[name], keysets[name] = run(name, image, endpoint, out, **options)  # type: ignore[arg-type]
    unsigned = keysets["fixture-unsigned"]
    summary["runs"] = runs
    summary["fixture_keys_equal_parsed_populated_sorted"] = unsigned is not None and sorted(
        unsigned
    ) == sorted(expected)
    summary["fixture_keys_in_byte_order"] = unsigned is not None and unsigned == sorted(unsigned)
    summary["fixture_duplicate_keys"] = (
        sorted({k.decode() for k in unsigned if unsigned.count(k) > 1}) if unsigned else None
    )
    summary["normalized_identical_across_fixture_runs"] = (
        len(
            {
                runs[name]["normalized_sha256"]  # type: ignore[index]
                for name in (
                    "fixture-unsigned",
                    "fixture-signed",
                    "fixture-chunk-size-1",
                    "fixture-chunk-size-50-stated",
                )
            }
        )
        == 1
    )
    summary["adapter_refusals"] = refusals()
    summary["fused-after-error"] = fused(image, endpoint, out)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:4]))
