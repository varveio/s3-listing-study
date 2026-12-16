from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from benchmark import replay, replay_fixture


def config() -> replay.ReplayConfig:
    return replay.parse_document(
        {
            "backend": {
                "server_image_uri": "registry/replay@sha256:" + "a" * 64,
                "fixture_sha256": "b" * 64,
                "serving_mode": "sorted",
                "latency_model": "none",
            },
            "allocation": {
                "subject_vcpus": 2,
                "replay_vcpus": 2,
                "replay_memory_gb": 4,
                "replay_parquet_connections": 4,
                "replay_max_concurrent_requests": 32,
                "replay_heap_percent": 75,
                "replay_prefetch_max_windows": 96,
                "replay_prefetch": False,
            },
            "capacity_status": "calibrated",
        }
    )


def metrics(requests: int, errors: int = 0) -> dict[str, object]:
    return {
        "metrics": {
            "meters": [
                {
                    "name": replay.REQUEST_COUNTER,
                    "type": "counter",
                    "tags": {},
                    "count": requests,
                },
                {
                    "name": replay.ERROR_COUNTER,
                    "type": "counter",
                    "tags": {},
                    "count": errors,
                },
            ]
        }
    }


def evidence(*, after_requests: int = 1, after_errors: int = 0) -> dict[str, object]:
    return {
        "readiness": {"state": "ready"},
        "before": metrics(0),
        "samples": [metrics(1)],
        "resource_samples": [{"box_vcpus": 6, "server_cpuset": "0,3", "subject_cpuset": "1,4"}],
        "after": metrics(after_requests, after_errors),
        "errors": [],
    }


def timing_config() -> replay.ReplayConfig:
    document = config().as_dict()
    backend = document["backend"]
    assert isinstance(backend, dict)
    backend["latency_model"] = {
        "deadlines_ms": {
            "worker_page": 100,
            "pivot_probe": 50,
            "structure_probe": 50,
        },
        "scale": 1.0,
        "jitter": "none",
    }
    return replay.parse_document(document)


def timing_evidence(
    *, mean_ratio: float, overruns: int, cpu: tuple[float, ...]
) -> dict[str, object]:
    def observation(*, requests: int, sum_ms: float, overrun_count: int) -> dict[str, object]:
        meters: list[dict[str, object]] = []
        for shape in replay.INJECT_SHAPES:
            active = shape == "worker_page"
            meters.append(
                {
                    "name": replay.REQUEST_LATENCY_TIMER,
                    "type": "timer",
                    "tags": {"shape": shape},
                    "count": requests if active else 0,
                    "sum_ms": sum_ms if active else 0.0,
                }
            )
        if overrun_count:
            meters.append(
                {
                    "name": replay.INJECT_OVERRUN_COUNTER,
                    "type": "counter",
                    "tags": {"shape": "worker_page"},
                    "count": overrun_count,
                }
            )
        return {"metrics": {"meters": meters}}

    return {
        "before": observation(requests=0, sum_ms=0, overrun_count=0),
        "after": observation(
            requests=100,
            sum_ms=100 * 100 * mean_ratio,
            overrun_count=overruns,
        ),
        "resource_samples": [{"server_cpuset_utilization": utilization} for utilization in cpu],
        "errors": [],
    }


def test_replay_evidence_refuses_inactive_or_erroring_server() -> None:
    assert "did not increase" in " ".join(
        replay.evidence_errors(config(), evidence(after_requests=0), purpose="measurement")
    )
    assert "error counter changed" in " ".join(
        replay.evidence_errors(config(), evidence(after_errors=1), purpose="measurement")
    )


def test_replay_evidence_accepts_canonical_single_cpu_sets() -> None:
    document = config().as_dict()
    allocation = document["allocation"]
    assert isinstance(allocation, dict)
    allocation["subject_vcpus"] = 1
    allocation["replay_vcpus"] = 1
    observed = evidence()
    observed["resource_samples"] = [{"box_vcpus": 4, "server_cpuset": "0", "subject_cpuset": "1"}]
    assert (
        replay.evidence_errors(replay.parse_document(document), observed, purpose="measurement")
        == ()
    )


@pytest.mark.parametrize(
    ("mean_ratio", "overruns", "cpu", "expected"),
    (
        (1.05, 0, (0.5,) * 5, replay.TIMING_VALID),
        (1.15, 5, (0.5,) * 5, replay.PRESSURE_DEGRADED),
        (1.30, 0, (0.5,) * 5, replay.CAPACITY_FAILED),
        (1.05, 0, (0.91, 0.5, 0.5, 0.5, 0.5), replay.CAPACITY_FAILED),
        (1.05, 0, (0.5,) * 4, replay.INSUFFICIENT_EVIDENCE),
    ),
)
def test_replay_timing_gate_classifies_request_service_time_and_cpu_pressure(
    mean_ratio: float, overruns: int, cpu: tuple[float, ...], expected: str
) -> None:
    assessment = replay.replay_timing_assessment(
        timing_config(), timing_evidence(mean_ratio=mean_ratio, overruns=overruns, cpu=cpu)
    )

    assert assessment["state"] == expected
    shapes = assessment["shapes"]
    assert isinstance(shapes, dict)
    worker = shapes["worker_page"]
    assert isinstance(worker, dict)
    assert worker["requests"] == 100
    assert worker["request_mean_ms"] == pytest.approx(100 * mean_ratio)


def test_replay_timing_gate_does_not_apply_without_latency_injection() -> None:
    assert replay.replay_timing_assessment(config(), evidence())["state"] == replay.NOT_APPLICABLE


@pytest.mark.parametrize(
    ("box_vcpus", "replay_vcpus", "subject_vcpus", "expected_server", "expected_subject"),
    (
        (16, 8, 2, (0, 1, 2, 3, 8, 9, 10, 11), (4, 12)),
        (
            32,
            16,
            8,
            (*range(0, 8), *range(16, 24)),
            (*range(8, 12), *range(24, 28)),
        ),
    ),
)
def test_n4_allocation_keeps_replay_and_subject_on_separate_physical_cores(
    box_vcpus: int,
    replay_vcpus: int,
    subject_vcpus: int,
    expected_server: tuple[int, ...],
    expected_subject: tuple[int, ...],
) -> None:
    document = config().as_dict()
    allocation = document["allocation"]
    assert isinstance(allocation, dict)
    allocation["replay_vcpus"] = replay_vcpus
    allocation["subject_vcpus"] = subject_vcpus

    server, subject = replay.allocation_cpu_sets(
        replay.parse_document(document).allocation, box_vcpus=box_vcpus
    )

    assert server == expected_server
    assert subject == expected_subject
    assert set(server).isdisjoint(subject)


def test_format_cpuset_is_the_one_formatter_replay_runtime_shares() -> None:
    """The sampler's resource_samples and evidence_errors' cpuset comparison must
    read off one formatter, or a silent divergence would refuse every
    calibrated measurement (`replay_runtime.sample_metrics`,
    `replay._resource_sample_matches_allocation`).
    """
    from benchmark import replay_runtime

    assert replay.format_cpuset({4, 1, 2, 7, 8, 9}) == "1-2,4,7-9"
    assert replay_runtime.format_cpuset is replay.format_cpuset


def test_fixture_manifest_binds_names_sizes_and_bytes(tmp_path: Path) -> None:
    (tmp_path / "b.parquet").write_bytes(b"second")
    (tmp_path / "a.parquet").write_bytes(b"first")
    rows = (
        f"a.parquet\t5\t{hashlib.sha256(b'first').hexdigest()}\n",
        f"b.parquet\t6\t{hashlib.sha256(b'second').hexdigest()}\n",
    )
    digest, actual_rows = replay_fixture.fixture_manifest(tmp_path)
    assert actual_rows == rows
    assert digest == hashlib.sha256("".join(rows).encode()).hexdigest()


def test_staged_fixture_accepts_one_bounded_part_set() -> None:
    document = config().as_dict()
    backend = document["backend"]
    assert isinstance(backend, dict)
    backend["fixture_uri"] = "gs://fixtures/case/part-*.parquet"

    parsed = replay.parse_document(document)

    assert parsed.backend.fixture_uri == "gs://fixtures/case/part-*.parquet"


@pytest.mark.parametrize(
    "uri",
    (
        "gs://fixtures/case/*.parquet",
        "gs://fixtures/*/part-*.parquet",
        "gs://fixtures/case/part-**.parquet",
        "gs://fixtures/case/part-?.parquet",
        "gs://fixtures/case/part-[0-9].parquet",
        "gs://fixtures/case/data-*.parquet",
    ),
)
def test_staged_fixture_refuses_unbounded_patterns(uri: str) -> None:
    document = config().as_dict()
    backend = document["backend"]
    assert isinstance(backend, dict)
    backend["fixture_uri"] = uri
    with pytest.raises(replay.ReplayError, match="bounded"):
        replay.parse_document(document)


def test_generated_runner_fixture_is_small_paginated_and_digest_bound(tmp_path: Path) -> None:
    source = Path(__file__).parents[2] / "benchmark/fixtures/replay-canary"
    assert list(source.glob("*.parquet")) == []
    fixture = tmp_path / "fixture"
    parquet = fixture / "part-00000.parquet"
    replay_fixture.generate_parquet(source / "generate.sql", parquet)
    digest, rows = replay_fixture.fixture_manifest(fixture)
    assert digest == "6e1c2d47a92bbd1062469fb323f95b1d0f127b4e601b93f0d94576ab16d7c8b4"
    assert len(rows) == 1

    with duckdb.connect() as connection:
        row = connection.execute(
            "SELECT count(*), min(decode(key)), max(decode(key)), min(etag), max(etag) "
            "FROM read_parquet(?)",
            [str(parquet)],
        ).fetchone()
    assert row == (
        2048,
        "group-00/object-000000.dat",
        "group-15/object-002047.dat",
        "00000000000000000000000000000000",
        "000000000000000000000000000007ff",
    )


def test_declared_warmup_is_part_of_the_treatment_identity() -> None:
    backend = {
        "server_image_uri": "registry/replay@sha256:" + "a" * 64,
        "fixture_sha256": "b" * 64,
        "serving_mode": "sorted",
        "latency_model": "none",
    }
    cold = replay.parse_backend(backend)
    warm = replay.parse_backend(
        {
            **backend,
            "warmup": {
                "structure_probes": 2000,
                "pivot_probes": 200,
                "worker_pages": 200,
                "in_flight": 64,
            },
        }
    )
    assert cold.warmup is None and "warmup" not in cold.as_dict()
    assert warm.as_dict()["warmup"] == {
        "structure_probes": 2000,
        "pivot_probes": 200,
        "worker_pages": 200,
        "in_flight": 64,
    }
    assert cold.as_dict() != warm.as_dict()
    plan = replay.parse_plan({**backend, "capacity_status": "uncalibrated", "warmup": None})
    assert plan.backend.warmup is None


@pytest.mark.parametrize(
    "warmup",
    [
        {"structure_probes": 1},
        {"structure_probes": 0, "pivot_probes": 0, "worker_pages": 0, "in_flight": 8},
        {"structure_probes": -1, "pivot_probes": 0, "worker_pages": 0, "in_flight": 8},
        {"structure_probes": 1, "pivot_probes": 0, "worker_pages": 0, "in_flight": 0},
        {"structure_probes": True, "pivot_probes": 0, "worker_pages": 0, "in_flight": 8},
    ],
)
def test_malformed_warmup_is_refused(warmup: dict[str, object]) -> None:
    with pytest.raises(replay.ReplayError):
        replay.parse_warmup(warmup)


def test_delimiter_connections_is_optional_and_identity_bearing_only_when_stated() -> None:
    allocation = {
        "subject_vcpus": 2,
        "replay_vcpus": 2,
        "replay_memory_gb": 4,
        "replay_parquet_connections": 4,
        "replay_max_concurrent_requests": 32,
        "replay_heap_percent": 75,
        "replay_prefetch_max_windows": 96,
        "replay_prefetch": False,
    }
    absent = replay.parse_allocation(allocation)
    assert absent.replay_delimiter_connections is None
    assert "replay_delimiter_connections" not in absent.as_dict()

    stated = replay.parse_allocation({**allocation, "replay_delimiter_connections": 128})
    assert stated.replay_delimiter_connections == 128
    assert stated.as_dict()["replay_delimiter_connections"] == 128
    assert stated.as_dict() != absent.as_dict()

    with pytest.raises(replay.ReplayError):
        replay.parse_allocation({**allocation, "replay_delimiter_connections": 0})
    with pytest.raises(replay.ReplayError):
        replay.parse_allocation({**allocation, "replay_reader_width": 8})


GO_GOLDEN = Path(__file__).parent / "golden" / "go-replay-v0.6.0-metrics.json"
FIXTURE_ROOT = "gs://fixtures/runner-replay-canary/sorted/"


def go_document(**changes: object) -> dict[str, Any]:
    """`config()` as a Go case over a staged SeekParquet dataset."""
    document: dict[str, Any] = json.loads(config().canonical_json())
    document["backend"].update(
        server_implementation="go", fixture_uri=FIXTURE_ROOT + "manifest.json"
    )
    for key, value in changes.items():
        section = "backend" if key in document["backend"] or key == "warmup" else "allocation"
        document[section][key] = value
    return document


def test_a_recorded_java_document_keeps_its_bytes_and_go_is_its_own_identity() -> None:
    """Absent means the Java server every recorded attempt ran on, so no recorded
    document gains a key; Go is stated, and a stated Go case is a different case."""
    java = config()
    assert "server_implementation" not in java.canonical_json()
    assert not java.backend.is_go
    go = replay.parse_document(go_document())
    assert go.backend.is_go
    assert replay.parse_document(go.canonical_json()) == go
    assert '"server_implementation":"go"' in go.canonical_json()
    spelled = json.loads(java.canonical_json())
    spelled["backend"]["server_implementation"] = "java"
    with pytest.raises(replay.ReplayError, match="omit it for the Java server"):
        replay.parse_document(spelled)


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"serving_mode": "duckdb"}, "only sorted"),
        ({"fixture_uri": None}, "staged fixture_uri"),
        ({"replay_delimiter_connections": 16}, "Java replay flag"),
        ({"replay_max_concurrent_requests": 4}, "at least 8"),
        ({"replay_list_index": False, "replay_list_index_max_bytes": 1024}, "requires"),
        ({"replay_list_index": 1}, "boolean"),
        ({"fixture_uri": FIXTURE_ROOT}, "manifest.json"),
        ({"fixture_uri": "gs://fixtures/manifest.json"}, "manifest.json"),
        ({"fixture_uri": "gs://fixtures/a/../manifest.json"}, "manifest.json"),
        ({"fixture_uri": "gs://fixtures/*/manifest.json"}, "manifest.json"),
    ],
)
def test_go_cases_refuse_what_the_go_server_cannot_run(
    changes: dict[str, object], match: str
) -> None:
    document = go_document(**changes)
    if document["backend"].get("fixture_uri") is None:
        del document["backend"]["fixture_uri"]
    with pytest.raises(replay.ReplayError, match=match):
        replay.parse_document(document)


@pytest.mark.parametrize(
    "allocation",
    [
        {"replay_response_buffer_budget_bytes": 1024},
        {"replay_list_index": True},
        {"replay_list_index_max_bytes": 1024},
    ],
)
def test_go_controls_are_refused_for_a_java_document(allocation: dict[str, object]) -> None:
    document = json.loads(config().canonical_json())
    document["allocation"].update(allocation)
    with pytest.raises(replay.ReplayError, match="requires Go replay"):
        replay.parse_document(document)
    java = json.loads(config().canonical_json())
    java["backend"]["fixture_uri"] = FIXTURE_ROOT + "manifest.json"
    with pytest.raises(replay.ReplayError, match="SeekParquet dataset fixture requires Go"):
        replay.parse_document(java)


def test_list_index_line_parser_reads_the_released_server_and_refuses_ambiguity() -> None:
    golden = json.loads(GO_GOLDEN.read_text())
    real = next(line for line in golden["server_lines"] if "list_index" in line)
    parsed = replay.parse_list_index_line("2026-12-16T11:00:00Z " + real + "\n")
    assert parsed is not None
    assert (parsed["state"], parsed["groups_indexed"], parsed["has_index"]) == ("built", 1, True)
    assert replay.parse_list_index_line("\n".join(golden["server_lines"][:1])) is None
    failed = real.replace("state=built", "state=failed") + ' error="open: \\"x\\" gone"'
    assert replay.parse_list_index_line(failed)["error"] == 'open: "x" gone'  # type: ignore[index]
    unsupported = real.replace("state=built", "state=unsupported")
    assert replay.parse_list_index_line(unsupported)["state"] == "unsupported"  # type: ignore[index]
    for bad in (
        real + "\n" + real,
        real.replace("state=built", "state=maybe"),
        real.replace(" pages=2", ""),
        real.replace(" has_index=true", ""),
        real + " surprise=1",
        real + ' error="not failed"',
        real.replace("state=built", "state=failed"),
        real.replace("has_index=true", "has_index=1"),
        real.replace("seconds=0.000", "seconds=NaN"),
        real.replace("entries=16", "entries=-16"),
    ):
        with pytest.raises(replay.ReplayError):
            replay.parse_list_index_line(bad)


def test_the_released_go_server_meters_satisfy_the_evidence_contract() -> None:
    """A real v0.6.0 scrape: the counters, timers and index meters the gate and
    the list-index summary read are where the Java server kept them."""
    golden = json.loads(GO_GOLDEN.read_text())
    go = replay.parse_document(
        go_document(
            latency_model={
                "deadlines_ms": {"worker_page": 40, "pivot_probe": 20, "structure_probe": 30},
                "scale": 1.0,
                "jitter": "none",
            },
            replay_list_index=True,
            replay_list_index_max_bytes=67108864,
        )
    )
    observed = {
        "readiness": {"state": "ready"},
        "before": golden["before"],
        "after": golden["after"],
        "samples": [golden["after"]],
        "resource_samples": [{"server_cpuset_utilization": 0.1}] * 5,
        "errors": [],
    }
    assert replay.evidence_errors(go, observed, purpose="canary") == ()
    timing = replay.replay_timing_assessment(go, observed)
    assert timing["state"] == replay.TIMING_VALID
    shapes = timing["shapes"]
    assert isinstance(shapes, dict) and set(shapes) == set(replay.INJECT_SHAPES)
    summary = replay.list_index_summary(go, observed)
    assert summary is not None and summary["reasons"] == []
    line = replay.parse_list_index_line("\n".join(golden["server_lines"]))
    assert line is not None
    build = summary["build"]
    assert isinstance(build, dict)
    for field in ("groups_indexed", "pages", "entries", "bytes", "max_bytes"):
        assert build[field] == line[field]
    assert build["builds_recorded"] == 1
    interval = summary["interval"]
    assert isinstance(interval, dict) and interval["skips"] > 0
    off = replay.parse_document(go_document(replay_list_index=False))
    assert replay.list_index_summary(off, observed)["reasons"] == [  # type: ignore[index]
        "the server recorded a list-index build that was not requested"
    ]
    assert replay.list_index_summary(config(), observed) is None


def test_seekparquet_identity_is_the_manifest_digest_and_checks_every_part(
    tmp_path: Path,
) -> None:
    dataset = tmp_path / "dataset"
    (dataset / "data").mkdir(parents=True)
    body = b"one part"
    entry = {
        "path": "data/part-00000.parquet",
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    (dataset / "data" / "part-00000.parquet").write_bytes(body)
    raw = json.dumps({"format": "seekparquet", "parts": [entry]}).encode()
    (dataset / "manifest.json").write_bytes(raw)

    assert replay_fixture.seekparquet_identity(dataset) == hashlib.sha256(raw).hexdigest()
    assert replay_fixture.main([str(dataset), "--expect", hashlib.sha256(raw).hexdigest()]) == 0
    (dataset / "data" / "part-00000.parquet").write_bytes(b"tampered")
    with pytest.raises(replay.ReplayError, match="does not match"):
        replay_fixture.seekparquet_identity(dataset)
    (dataset / "data" / "part-00001.parquet").write_bytes(body)
    with pytest.raises(replay.ReplayError, match="differ from the manifest"):
        replay_fixture.seekparquet_identity(dataset)
