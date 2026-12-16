"""Shared helpers for the Daft observations: run one adapter-compiled case in docker.

Imported by ``adapter-modes/observe.py`` and ``replay/observe_replay.py``; run
those from the repository root inside its uv environment.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import os
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from benchmark import adapters
from benchmark.measure import subject_env
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/daft/adapter")
TOOL = "daft"
MODE = "glob-jsonl"
REGION = "us-east-1"
MARKER_FILES = ("_metadata", "_common_metadata", "_success")
MARKER_PREFIXES = ("_started", "_committed")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rust_file_name(path: str) -> str | None:
    """``std::path::Path::new(path).file_name()`` for a ``/``-separated path."""
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if not parts or parts[-1] == "..":
        return None
    return parts[-1]


def glob_filters(bucket: str, key: str, size: int) -> bool:
    """Whether Daft 0.7.26's ``should_return`` drops this object from a glob.

    A transcription of ``src/daft-io/src/object_store_glob.rs:301-333`` @aad22b9,
    applied to the expected key list so an observation can say which rows Daft
    was expected to omit; it is the expectation, not the subject.
    """
    path = f"s3://{bucket}/{key}".lower()
    if path.endswith("/") and size == 0:
        return True
    name = rust_file_name(path)
    return (
        path.endswith(".crc")
        or name in MARKER_FILES
        or (name is not None and name.startswith(MARKER_PREFIXES))
    )


def expected_requests(keys: Sequence[str], page: int = 1000, limit: int = 1024) -> dict[str, int]:
    """The requests by replay shape that Daft 0.7.26's ``**`` walk should send.

    A model of ``ls_with_prefix_fallback`` and the ``**`` visit
    (``src/daft-io/src/object_store_glob.rs:233-299,447-488`` @aad22b9) over a
    static bucket: each directory is listed with ``delimiter=/`` in pages of
    ``page`` entries (keys and common prefixes together, in key order) until
    its common-prefix count exceeds ``limit // fan-out``; then the pages read
    so far stand and the whole subtree is listed flat. Each common prefix of a
    directory that stays under its threshold is visited with the fan-out
    multiplied by that directory's prefix count. Delimiter pages are the
    server's ``structure_probe``, flat pages its ``worker_page``. It models no
    retry, no HEAD and no repeated-prefix revisit; it is an expectation derived
    from source, which the replay observation checks on its fixtures.
    """
    ordered = sorted(keys)  # code-point order, which is UTF-8 byte order
    counts = {"structure_probe": 0, "worker_page": 0, "flat_chains": 0}

    def visit(prefix: str, lo: int, hi: int, fanout: int) -> None:
        threshold = limit // fanout
        entries: list[tuple[str | None, int, int]] = []
        index = lo
        while index < hi:
            rest = ordered[index][len(prefix) :]
            slash = rest.find("/")
            if slash < 0:
                entries.append((None, index, index + 1))
                index += 1
                continue
            child = prefix + rest[: slash + 1]
            end = bisect.bisect_left(ordered, child[:-1] + "0", index, hi)
            entries.append((child, index, end))
            index = end
        directories = 0
        for position, (child, _lo, _hi) in enumerate(entries):
            if child is not None:
                directories += 1
                if directories > threshold:
                    counts["structure_probe"] += position // page + 1
                    counts["worker_page"] += max(1, -(-(hi - lo) // page))
                    counts["flat_chains"] += 1
                    return
        counts["structure_probe"] += max(1, -(-len(entries) // page))
        for child, child_lo, child_hi in entries:
            if child is not None:
                visit(child, child_lo, child_hi, fanout * directories)

    visit("", 0, len(ordered), 1)
    return counts


def load_keys(path: Path) -> list[tuple[str, int]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [(row["key"], row["size"]) for row in rows]


def compile_case(
    bucket: str,
    *,
    prefix: str = "",
    endpoint: str,
    signed: bool = False,
    config: Mapping[str, object] | None = None,
) -> tuple[tuple[str, ...], dict[str, str]]:
    return adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=MODE,
        bucket=bucket,
        region=REGION,
        prefix=prefix,
        signed=signed,
        config=dict(config or {}),
        sink_dir="/sink",
        endpoint_url=endpoint,
    )


def run_case(
    name: str,
    image: str,
    out: Path,
    argv: Sequence[str],
    env: Mapping[str, str],
    *,
    network: Sequence[str],
    credentials: Mapping[str, str] | None = None,
    timeout_s: float = 120.0,
    inherited: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Run one compiled case with the worker's environment; keep what it left.

    ``inherited`` adds variables the worker would never pass, to test what the
    launcher does when its caller's environment carries them.
    """
    attempt = out / name
    native, home, tmp = attempt / "native", attempt / "home", attempt / "tmp"
    for directory in (native, home, tmp):
        directory.mkdir(parents=True)
        os.chmod(directory, 0o777)
    full_env = {**subject_env(REGION, env, dict(credentials or {})), **dict(inherited or {})}
    container = f"daft-obs-{name}"
    command = [
        "docker",
        "run",
        "--rm",
        "--name",
        container,
        *network,
        "--user",
        "10001:10001",
        "--workdir",
        "/opt/daft",
        "--read-only",
        "-v",
        f"{native}:/sink",
        "-v",
        f"{home}:/home/s3study",
        "-v",
        f"{tmp}:/tmp",
        *(arg for key, value in sorted(full_env.items()) for arg in ("-e", f"{key}={value}")),
        image,
        *argv,
    ]
    started = time.monotonic()
    timed_out = False
    with open(attempt / "stderr.txt", "wb") as stderr, open(attempt / "stdout.txt", "wb") as stdout:
        process = subprocess.Popen(command, stdout=stdout, stderr=stderr)
        try:
            exit_code: int | None = process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
            subprocess.run(["docker", "kill", container], capture_output=True, check=False)
            process.wait()
            exit_code = None
    wall = time.monotonic() - started
    product = native / "listing.jsonl"
    result: dict[str, object] = {
        "argv": list(argv),
        "env": dict(env),
        "credentials_passed": sorted(credentials or {}),
        "inherited_env": dict(inherited or {}),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "timeout_s": timeout_s,
        "container_wall_s": round(wall, 3),
        "product_present": product.exists(),
        "product_lines": (len(product.read_bytes().splitlines()) if product.exists() else None),
        "home_files": sorted(p.relative_to(home).as_posix() for p in home.rglob("*")),
        "tmp_files": sorted(p.relative_to(tmp).as_posix() for p in tmp.rglob("*")),
        "stderr_daft_list": [
            line
            for line in (attempt / "stderr.txt").read_text(errors="replace").splitlines()
            if line.startswith("daft_list:")
        ],
    }
    if product.exists():
        result["product_sha256"] = sha256(product)
    return result


def normalize_case(
    attempt: Path, prefix: str, bucket: str, expected: list[tuple[str, int]]
) -> dict[str, object]:
    """Normalise and count what one case wrote, and compare it with the key list."""
    native = attempt / "native"
    product = native / "listing.jsonl"
    normalized = attempt / "normalized.txt"
    facts: dict[str, object] = {}
    try:
        adapters.normalize_to_path(ADAPTER, TOOL, MODE, prefix, normalized, input_path=product)
        records = [parse_line(line) for line in normalized.read_bytes().splitlines()]
        facts["normalized_rows"] = len(records)
        facts["normalized_sha256"] = sha256(normalized)
    except Exception as exc:  # recorded, not raised: a refusal is an observation
        facts["normalize_error"] = str(exc)
        records = []
    try:
        facts["count_rows"] = adapters.count_rows(ADAPTER, TOOL, MODE, prefix, product, native)
    except Exception as exc:
        facts["count_rows_error"] = str(exc)
    got = {record.key: int(record.size) for record in records if record.size is not None}
    in_scope = [(k, s) for k, s in expected if k.startswith(prefix)]
    filtered = [(k, s) for k, s in in_scope if glob_filters(bucket, k, s)]
    kept = {k.encode(): s for k, s in in_scope if not glob_filters(bucket, k, s)}
    keys = [record.key for record in records]
    facts.update(
        {
            "expected_in_scope": len(in_scope),
            "expected_filtered_by_glob": [k for k, _ in filtered],
            "expected_after_filter": len(kept),
            "duplicate_keys": len(keys) - len(set(keys)),
            "missing_after_filter": sorted(
                k.decode(errors="backslashreplace") for k in kept if k not in got
            ),
            "unexpected": sorted(k.decode(errors="backslashreplace") for k in got if k not in kept),
            "size_mismatches": sorted(
                k.decode(errors="backslashreplace") for k in got if k in kept and got[k] != kept[k]
            ),
            "fields_populated": {
                name: sum(getattr(record, name) is not None for record in records)
                for name in ("size", "etag", "mtime", "storage_class")
            },
        }
    )
    facts["equals_expected_after_filter"] = (
        "normalize_error" not in facts
        and not facts["missing_after_filter"]
        and not facts["unexpected"]
        and not facts["size_mismatches"]
        and facts["duplicate_keys"] == 0
    )
    return facts
