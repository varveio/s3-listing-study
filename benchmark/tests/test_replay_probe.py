"""The replay probe's plan and its acceptance arithmetic."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from benchmark import replay_fixture, replay_probe

KEYS = [
    *(f"d{i % 7}/s{i % 3}/k{i:05d}.bin" for i in range(2500)),
    "a/",  # an object whose key ends in the delimiter
    "a/b/c",
    "a/e",
    "top level+plus.txt",
    "ü/ключ",
    "zz",
]


def write_fixture(
    directory: Path, keys: list[str], *, extra: list[tuple[str, str]] | None = None
) -> Path:
    """A Java-era sorted part: BLOB keys and a row_type, as Swath captures wrote them."""
    directory.mkdir(parents=True)
    rows = [(key, "OBJECT") for key in keys] + list(extra or [])
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE t (key BLOB, row_type VARCHAR)")
        connection.executemany("INSERT INTO t VALUES (encode(?), ?)", rows)
        connection.execute(
            "COPY (SELECT * FROM t ORDER BY key) TO ? (FORMAT PARQUET)",
            [str(directory / "part-00000.parquet")],
        )
    return directory


def s3_listing(keys: list[bytes], request: dict[str, Any]) -> dict[str, Any]:
    """ListObjectsV2's first page by S3's rules, written without SQL: an oracle."""
    prefix = request["prefix"].encode()
    delimiter = request["delimiter"].encode()
    start_after = request["start_after"].encode()
    entries: list[tuple[bytes, bool]] = []
    for key in sorted(keys):
        if not key.startswith(prefix) or key <= start_after:
            continue
        rest = key[len(prefix) :]
        if delimiter and delimiter in rest:
            common = prefix + rest[: rest.index(delimiter) + len(delimiter)]
            if not entries or entries[-1] != (common, True):
                entries.append((common, True))
        else:
            entries.append((key, False))
    page = entries[: request["max_keys"]]
    return {
        "count": len(page),
        "objects": sum(1 for _entry, is_prefix in page if not is_prefix),
        "prefixes": sum(1 for _entry, is_prefix in page if is_prefix),
        "first": page[0][0].decode() if page else "",
        "last": page[-1][0].decode() if page else "",
        "truncated": len(entries) > len(page),
    }


def read_plan(data: bytes) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    header, _, body = data.partition(b"\n")
    return json.loads(header), [json.loads(line) for line in body.splitlines()]


def test_every_expectation_agrees_with_an_independent_listing(tmp_path: Path) -> None:
    fixture = write_fixture(tmp_path / "fixture", KEYS, extra=[("d0/", "PREFIX")])
    counts = {"worker_page": 6, "pivot_probe": 10, "structure_probe": 8}
    data = replay_probe.generate_plan(fixture, seed=7, counts=counts, max_depth=2)
    header, requests = read_plan(data)
    assert header["fixture_sha256"] == replay_fixture.fixture_manifest(fixture)[0]
    assert header["body_sha256"] == hashlib.sha256(data.partition(b"\n")[2]).hexdigest()
    assert header["objects"] == len(KEYS)
    assert header["counts"] == counts
    keys = [key.encode() for key in KEYS]
    for request in requests:
        assert request["expect"] == s3_listing(keys, request), request["id"]
    shapes = {(r["shape"], r["delimiter"], r["max_keys"]) for r in requests}
    assert shapes == {
        ("worker_page", "", 1000),
        ("pivot_probe", "", 1),
        ("structure_probe", "/", 1000),
    }
    assert any(r["expect"]["truncated"] for r in requests if r["shape"] == "worker_page")
    assert replay_probe.generate_plan(fixture, seed=7, counts=counts, max_depth=2) == data
    assert replay_probe.generate_plan(fixture, seed=8, counts=counts, max_depth=2) != data


def test_a_fixture_with_duplicate_keys_is_refused(tmp_path: Path) -> None:
    fixture = write_fixture(tmp_path / "fixture", ["a", "a", "b"])
    with pytest.raises(replay_probe.ProbeError, match="duplicate"):
        replay_probe.generate_plan(fixture, seed=1)


def stage(**overrides: Any) -> dict[str, Any]:
    """One concurrent stage at a 100 ms deadline that should pass every default."""
    shape = {
        "count": 1000,
        "errors": 0,
        "mismatches": 0,
        "latency_ms": {"median": 101.0, "p99": 110.0},
    }
    shape.update(overrides.pop("shape", {}))
    document = {
        "phase": "worker_page",
        "stage": "concurrent",
        "target_concurrency": 64,
        "achieved_mean_concurrency": 63.0,
        "start_ns": 0,
        "drained_ns": 10_000_000_000,
        "cpu_seconds": 4.0,
        "shapes": {"worker_page": shape},
    }
    document.update(overrides)
    return document


@pytest.mark.parametrize(
    ("stage_document", "deadlines", "verdict", "failed"),
    [
        (stage(), {"worker_page": 100.0}, "pass", set()),
        (
            stage(shape={"latency_ms": {"median": 2.0, "p99": 3.0}}),
            {"worker_page": 100.0},
            "fail",
            {"injection_seen", "median_within"},
        ),
        (
            stage(shape={"latency_ms": {"median": 104.0, "p99": 130.0}}),
            {"worker_page": 100.0},
            "fail",
            {"p99_within"},
        ),
        (stage(shape={"errors": 1}), {"worker_page": 100.0}, "fail", {"clean"}),
        (
            stage(achieved_mean_concurrency=50.0),
            {"worker_page": 100.0},
            "fail",
            {"concurrency_reached"},
        ),
        # 17 CPU-seconds over 10 s on 2 CPUs is 85%: the client measured itself.
        (stage(cpu_seconds=17.0), {"worker_page": 100.0}, "void", {"client_not_bound"}),
        (stage(), {}, "no_deadline", set()),
    ],
)
def test_acceptance_reads_each_check_against_the_served_deadline(
    stage_document: dict[str, Any], deadlines: dict[str, float], verdict: str, failed: set[str]
) -> None:
    summary = {"runtime": {"num_cpu": 2}, "stages": [stage_document]}
    result = replay_probe.acceptance(summary, deadlines)
    (row,) = result["rows"]
    assert row["verdict"] == verdict
    assert {name for name, ok in row["checks"].items() if ok is False} == failed
    assert result["tolerances"]["median_low"] == 0.98
    assert result["cpu_allocation"] == 2.0


def test_tolerances_are_parameters_and_are_recorded() -> None:
    summary = {"runtime": {"num_cpu": 2}, "stages": [stage()]}
    loose = replay_probe.Tolerances(median_high=1.005)
    result = replay_probe.acceptance(summary, {"worker_page": 100.0}, tolerances=loose)
    assert result["tolerances"]["median_high"] == 1.005
    assert result["rows"][0]["checks"]["median_within"] is False
