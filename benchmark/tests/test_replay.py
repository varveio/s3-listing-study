from __future__ import annotations

import hashlib
import json
import re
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
        # The request and error counters every server publishes from startup.
        meters: list[dict[str, object]] = [
            {"name": replay.REQUEST_COUNTER, "type": "counter", "tags": {}, "count": requests},
            {"name": replay.ERROR_COUNTER, "type": "counter", "tags": {}, "count": 0},
        ]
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
        ({"replay_max_concurrent_requests": 4}, "8 to"),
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


INJECTED = {
    "deadlines_ms": {"worker_page": 40, "pivot_probe": 20, "structure_probe": 30},
    "scale": 1.0,
    "jitter": "none",
}


def golden_case(**changes: object) -> replay.ReplayConfig:
    """The case the golden scrape's server was started for (see its provenance)."""
    values: dict[str, object] = {
        "latency_model": INJECTED,
        "replay_max_concurrent_requests": 64,
        "replay_list_index": True,
        "replay_list_index_max_bytes": 67108864,
    }
    values.update(changes)
    return replay.parse_document(go_document(**values))


def golden_evidence() -> dict[str, Any]:
    golden = json.loads(GO_GOLDEN.read_text())
    return {
        "readiness": {"state": "ready"},
        "before": golden["before"],
        "after": golden["after"],
        "samples": [golden["after"]],
        "resource_samples": [{"server_cpuset_utilization": 0.1}] * 5,
        "errors": [],
    }


def test_the_released_go_server_meters_satisfy_the_evidence_contract() -> None:
    """A real v0.6.0 scrape: the counters, timers, serving block and index meters
    the gate reads are where the contract expects them, and agree with the case."""
    go = golden_case()
    observed = golden_evidence()
    assert (
        replay.evidence_errors(go, observed, purpose="canary", bucket="runner-replay-canary") == ()
    )
    timing = replay.replay_timing_assessment(go, observed)
    assert timing["state"] == replay.TIMING_VALID
    shapes = timing["shapes"]
    assert isinstance(shapes, dict) and set(shapes) == set(replay.INJECT_SHAPES)
    summary = replay.list_index_summary(go, observed)
    assert summary is not None and summary["reasons"] == []
    build = summary["build"]
    assert isinstance(build, dict) and build["builds_recorded"] == 1 and build["entries"] == 16
    interval = summary["interval"]
    assert isinstance(interval, dict) and interval["skips"] > 0
    assert replay.list_index_summary(config(), observed) is None


@pytest.mark.parametrize(
    ("case", "edit", "reason"),
    [
        ({"latency_model": "none"}, None, "latency_injection='shape'"),
        ({}, ("latency_injection", "off"), "latency_injection='off'"),
        ({"replay_max_concurrent_requests": 512}, None, "max_concurrent_requests=64"),
        ({"replay_response_buffer_budget_bytes": 1 << 30}, None, "response_buffer_budget"),
        ({}, ("bucket", "another-bucket"), "bucket='another-bucket'"),
        ({}, ("fixture_identity", "f" * 64), "fixture identity changed"),
        ({"replay_list_index": False, "replay_list_index_max_bytes": None}, None, "list index"),
    ],
)
def test_a_go_scrape_that_contradicts_the_case_is_refused_and_never_graded(
    case: dict[str, object], edit: tuple[str, object] | None, reason: str
) -> None:
    """The server's own account of what it served must be the case; a proven
    contradiction refuses the evidence and keeps the grade off TIMING_VALID."""
    changes = dict(case)
    if changes.get("replay_list_index_max_bytes", 0) is None:
        changes.pop("replay_list_index_max_bytes")
        document = go_document(
            latency_model=INJECTED, replay_max_concurrent_requests=64, replay_list_index=False
        )
        go = replay.parse_document(document)
    else:
        go = golden_case(**changes)
    observed = golden_evidence()
    if edit is not None:
        field, value = edit
        observed["after"] = json.loads(json.dumps(observed["after"]))
        observed["after"]["metrics"]["serving"][field] = value
    errors = replay.evidence_errors(go, observed, purpose="canary", bucket="runner-replay-canary")
    assert any(reason in error for error in errors), errors
    timing = replay.replay_timing_assessment(go, observed, bucket="runner-replay-canary")
    assert timing["state"] != replay.TIMING_VALID


def test_a_go_launch_needs_an_approved_image_digest() -> None:
    approved = "ghcr.io/varveio/swath-replay@" + next(iter(replay.APPROVED_GO_REPLAY_IMAGES))
    replay.require_approved_go_image(approved)
    release_java = (
        "ghcr.io/varveio/swath-replay@sha256:"
        "3955f242f25294d3ebc6d63d3cf23e2a2694f7f1c9a5334dc6ec1054b0a69097"
    )
    with pytest.raises(replay.ReplayError, match="not an approved Go replay image"):
        replay.require_approved_go_image(release_java)


@pytest.mark.parametrize(
    ("scale", "served_ms"),
    [(1.0, (100.0, 50.0, 50.0)), (2.0, (50.0, 25.0, 25.0)), (0.5, (200.0, 100.0, 100.0))],
)
def test_the_grade_reads_deadlines_as_the_server_serves_them(
    scale: float, served_ms: tuple[float, float, float]
) -> None:
    """Both servers divide a deadline by the scale; the gate must judge the hold
    the server applied, not the declared value times the scale."""
    document = timing_config().as_dict()
    backend = document["backend"]
    assert isinstance(backend, dict) and isinstance(backend["latency_model"], dict)
    backend["latency_model"]["scale"] = scale
    scaled = replay.parse_document(document)
    assessment = replay.replay_timing_assessment(
        scaled, timing_evidence(mean_ratio=0.2, overruns=0, cpu=(0.1,) * 5)
    )
    shapes = assessment["shapes"]
    assert isinstance(shapes, dict)
    assert shapes["worker_page"]["requested_ms"] == served_ms[0]
    for shape, served in zip(replay.INJECT_SHAPES, served_ms, strict=True):
        assert (
            replay.served_deadline_ns(dict(scaled.backend.latency_deadlines_ms or ())[shape], scale)
            == served * 1e6
        )
    backend["latency_model"]["scale"] = 100.0
    with pytest.raises(replay.ReplayError, match="under 1 ms"):
        replay.parse_document(document)


@pytest.mark.parametrize(
    ("allocation", "match"),
    [
        ({"replay_max_concurrent_requests": (1 << 30) + 1}, "concurrent requests"),
        ({"replay_response_buffer_budget_bytes": 32 * 1024 * 1024}, "one largest response"),
        ({"replay_list_index_max_bytes": 1 << 63}, "64-bit"),
        ({"replay_parquet_connections": 1 << 63}, "64-bit"),
    ],
)
def test_go_allocations_outside_the_servers_bounds_are_refused_at_plan_time(
    allocation: dict[str, object], match: str
) -> None:
    with pytest.raises(replay.ReplayError, match=match):
        replay.parse_document(go_document(**allocation))


def _dataset(root: Path, **manifest: object) -> str:
    (root / "data").mkdir(parents=True)
    body = b"one part"
    (root / "data" / "part-00000.parquet").write_bytes(body)
    entry = {
        "path": "data/part-00000.parquet",
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    document: dict[str, object] = {"format": "seekparquet", "parts": [entry]}
    for key, value in manifest.items():
        if key == "part":
            assert isinstance(value, dict)
            entry.update(value)
        else:
            document[key] = value
    raw = json.dumps(document).encode()
    (root / "manifest.json").write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def test_seekparquet_identity_is_the_manifest_digest_and_checks_every_part(
    tmp_path: Path,
) -> None:
    dataset = tmp_path / "dataset"
    digest = _dataset(dataset)
    assert replay_fixture.seekparquet_identity(dataset) == digest
    assert replay_fixture.main([str(dataset), "--expect", digest]) == 0
    (dataset / "data" / "part-00000.parquet").write_bytes(b"tampered")
    with pytest.raises(replay.ReplayError, match="does not match"):
        replay_fixture.seekparquet_identity(dataset)
    (dataset / "data" / "part-00001.parquet").write_bytes(b"one part")
    with pytest.raises(replay.ReplayError, match="differ from the manifest"):
        replay_fixture.seekparquet_identity(dataset)


@pytest.mark.parametrize(
    ("manifest", "match"),
    [
        ({"extensions": {"swath": {"initial_manifest_sha256": "a" * 64}}}, "refreshed snapshot"),
        ({"extensions": {"swath": {"refreshed_ranges": []}}}, "refreshed snapshot"),
        ({"part": {"first_row": 0, "file_rows": 1}}, "sliced"),
        ({"part": {"file_rows": 1}}, "sliced"),
        ({"part": {"path": "data/part 0.parquet"}}, "data/<name>.parquet"),
        ({"part": {"path": "patches/part-00000.parquet"}}, "data/<name>.parquet"),
    ],
)
def test_only_a_whole_first_snapshot_dataset_has_an_identity(
    tmp_path: Path, manifest: dict[str, object], match: str
) -> None:
    """A refreshed or sliced manifest serves rows other than its parts' whole
    files (Swath v0.6.0 reader/snapshot.go checkInitial); local identity and job
    staging refuse it alike, because they are one check."""
    _dataset(tmp_path / "dataset", **manifest)
    with pytest.raises(replay.ReplayError, match=re.escape(match)):
        replay_fixture.seekparquet_identity(tmp_path / "dataset")


def test_a_symlinked_part_has_no_identity(tmp_path: Path) -> None:
    dataset = tmp_path / "dataset"
    _dataset(dataset)
    outside = tmp_path / "outside.parquet"
    (dataset / "data" / "part-00000.parquet").rename(outside)
    (dataset / "data" / "part-00000.parquet").symlink_to(outside)
    with pytest.raises(replay.ReplayError, match="not a regular file"):
        replay_fixture.seekparquet_identity(dataset)


def _meters(observation: dict[str, Any]) -> list[dict[str, Any]]:
    meters = observation["metrics"]["meters"]
    assert isinstance(meters, list)
    return meters


def _set_meter(observation: dict[str, Any], name: str, field: str, value: object) -> None:
    for meter in _meters(observation):
        if meter["name"] == name:
            meter[field] = value


def _forge_interval_off(observed: dict[str, Any]) -> None:
    observed["samples"][0]["metrics"]["serving"]["latency_injection"] = "off"


def _forge_interval_without_serving(observed: dict[str, Any]) -> None:
    del observed["samples"][0]["metrics"]["serving"]


def _forge_response_cap(observed: dict[str, Any]) -> None:
    observed["after"]["metrics"]["serving"]["max_response_bytes"] = 1024


def _forge_restart(observed: dict[str, Any]) -> None:
    # Uptime still rises, but the after scrape implies a later process start.
    observed["after"]["metrics"]["uptime_ms"] = 12000


def _forge_negative_uptime(observed: dict[str, Any]) -> None:
    observed["before"]["metrics"]["uptime_ms"] = -5


def _forge_missing_after_index(observed: dict[str, Any]) -> None:
    after = observed["after"]["metrics"]
    after["meters"] = [m for m in after["meters"] if "delimiter.index" not in m["name"]]


def _forge_after_build_count(observed: dict[str, Any]) -> None:
    _set_meter(observed["after"], replay.LIST_INDEX_BUILD_LATENCY_TIMER, "count", 0)


def _forge_duplicate_overrun(observed: dict[str, Any]) -> None:
    for phase in ("before", "after"):
        for _ in range(2):
            _meters(observed[phase]).append(
                {
                    "name": replay.INJECT_OVERRUN_COUNTER,
                    "type": "counter",
                    "tags": {"shape": "worker_page"},
                    "count": 0 if phase == "before" else 10,
                }
            )


def _forge_missing_request_counter(observed: dict[str, Any]) -> None:
    after = observed["after"]["metrics"]
    after["meters"] = [m for m in after["meters"] if m["name"] != replay.REQUEST_COUNTER]


@pytest.mark.parametrize(
    ("forge", "reason"),
    [
        (_forge_interval_off, "sample 0 scrape states latency_injection='off'"),
        (_forge_interval_without_serving, "sample 0 scrape is not the Go server's"),
        (_forge_response_cap, "max_response_bytes=1024"),
        (_forge_restart, "different server start times"),
        (_forge_negative_uptime, "no valid uptime_ms"),
        (_forge_missing_after_index, "build meters are missing in after"),
        (_forge_after_build_count, "build meters change between scrapes"),
        (_forge_duplicate_overrun, None),
        (_forge_missing_request_counter, "request counter is missing"),
    ],
)
def test_missing_duplicated_or_contradictory_go_evidence_never_grades_valid(
    forge: Any, reason: str | None
) -> None:
    """Required evidence that is missing, duplicated, malformed or contradictory
    keeps a run off TIMING_VALID; only the overrun counter may be absent."""
    go = golden_case()
    observed = json.loads(json.dumps(golden_evidence()))
    forge(observed)
    if reason is not None:
        errors = replay.evidence_errors(
            go, observed, purpose="canary", bucket="runner-replay-canary"
        )
        assert any(reason in error for error in errors), errors
    timing = replay.replay_timing_assessment(go, observed, bucket="runner-replay-canary")
    assert timing["state"] != replay.TIMING_VALID


def test_an_absent_overrun_counter_is_zero_but_every_other_meter_is_required() -> None:
    observed = golden_evidence()
    names = {meter["name"] for meter in _meters(observed["after"])}
    # The golden run had no overruns, so the server never published the counter.
    assert replay.INJECT_OVERRUN_COUNTER not in names
    assert replay.replay_timing_assessment(golden_case(), observed)["state"] == (
        replay.TIMING_VALID
    )


def test_index_meters_must_fit_a_disabled_index_and_an_implicit_budget() -> None:
    observed = json.loads(json.dumps(golden_evidence()))
    for phase in ("before", "after"):
        for meter in _meters(observed[phase]):
            if meter["name"] == replay.LIST_INDEX_BUILD_LATENCY_TIMER:
                meter.update(count=0, sum_ms=0.0)
            elif meter["type"] == "gauge" and "delimiter.index" in meter["name"]:
                meter["value"] = 0.0
    observed["samples"] = [observed["after"]]
    off = replay.parse_document(
        go_document(
            latency_model=INJECTED, replay_max_concurrent_requests=64, replay_list_index=False
        )
    )
    summary = replay.list_index_summary(off, observed)
    assert summary is not None
    # The golden after scrape still counts 80 skips through an index.
    assert summary["reasons"] == ["the server reports index skips or declines without an index"]

    implicit = replay.parse_document(
        go_document(latency_model=INJECTED, replay_max_concurrent_requests=64)
    )
    assert replay.list_index_summary(implicit, golden_evidence())["reasons"] == []  # type: ignore[index]
    wrong = json.loads(json.dumps(golden_evidence()))
    for observation in (wrong["before"], *wrong["samples"], wrong["after"]):
        _set_meter(observation, "swath.replay.delimiter.index.max_bytes", "value", 1024.0)
    summary = replay.list_index_summary(implicit, wrong)
    assert summary is not None
    assert summary["reasons"] == ["list-index max_bytes is 1024, the case's budget is 67108864"]
    # Meters that contradict the case establish no outcome.
    assert summary["outcome"] is None


@pytest.mark.parametrize(
    ("changes", "outcome"),
    [
        ({"replay_list_index": False}, replay.LIST_INDEX_OFF),
        # The release-era FourCast part the Go canary served: the request reads
        # "enabled", the server can build nothing over it.
        (
            {"fixture_uri": "gs://fixtures/fourcast/part-00000.parquet"},
            replay.LIST_INDEX_UNSUPPORTED,
        ),
        # The golden scrape: 16 retained entries and 80 skips prove the build.
        ({}, replay.LIST_INDEX_IN_USE),
        # A build ran and the meters show nothing retained or skipped: a failed
        # build clears its gauges, so this cannot tell built from failed.
        ({"zero_retained": True}, replay.LIST_INDEX_BUILD_RAN),
    ],
)
def test_the_index_summary_states_what_happened_not_only_what_was_asked(
    changes: dict[str, object], outcome: str
) -> None:
    changes = dict(changes)
    zero_retained = bool(changes.pop("zero_retained", False))
    observed = json.loads(json.dumps(golden_evidence()))
    if outcome in (replay.LIST_INDEX_OFF, replay.LIST_INDEX_UNSUPPORTED) or zero_retained:
        # What v0.6.0 publishes when no index is retained: every index meter
        # zero; after a build that ran, the build timer and the budget remain.
        for phase in ("before", "after"):
            for meter in _meters(observed[phase]):
                if meter["name"] == replay.LIST_INDEX_BUILD_LATENCY_TIMER:
                    if not zero_retained:
                        meter.update(count=0, sum_ms=0.0)
                elif meter["name"] == "swath.replay.delimiter.index.max_bytes" and zero_retained:
                    continue
                elif "delimiter.index" in meter["name"]:
                    meter["value" if meter["type"] == "gauge" else "count"] = 0
        observed["samples"] = [observed["after"]]
    case = replay.parse_document(
        go_document(latency_model=INJECTED, replay_max_concurrent_requests=64, **changes)
    )
    summary = replay.list_index_summary(case, observed)
    assert summary is not None and summary["reasons"] == []
    assert summary["outcome"] == outcome
    assert summary["outcome_detail"] == replay.LIST_INDEX_OUTCOME_DETAIL[outcome]


@pytest.mark.parametrize("scale", [1e-12, 1e-310])
def test_a_scale_that_saturates_the_servers_duration_is_refused(scale: float) -> None:
    document = timing_config().as_dict()
    backend = document["backend"]
    assert isinstance(backend, dict) and isinstance(backend["latency_model"], dict)
    backend["latency_model"]["scale"] = scale
    with pytest.raises(replay.ReplayError, match="saturates"):
        replay.parse_document(document)


@pytest.mark.parametrize(
    "lineage",
    ["INITIAL_MANIFEST_SHA256", "Refreshed_Ranges", "refreshed_ranges"],
)
def test_lineage_keys_are_refused_in_any_letter_case(tmp_path: Path, lineage: str) -> None:
    """Swath decodes these with Go's case-insensitive JSON matching."""
    _dataset(tmp_path / "dataset", extensions={"swath": {lineage: []}})
    with pytest.raises(replay.ReplayError, match="refreshed snapshot"):
        replay_fixture.seekparquet_identity(tmp_path / "dataset")


def test_a_symlinked_dataset_root_has_no_identity(tmp_path: Path) -> None:
    real = tmp_path / "real"
    _dataset(real)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(replay.ReplayError, match="not a directory"):
        replay_fixture.seekparquet_identity(link)
    with pytest.raises(replay.ReplayError, match="not a directory"):
        replay_fixture.seekparquet_identity(Path(str(link) + "/"))


def _duplicate_overrun(observation: dict[str, Any], count: int) -> None:
    for _ in range(2):
        _meters(observation).append(
            {
                "name": replay.INJECT_OVERRUN_COUNTER,
                "type": "counter",
                "tags": {"shape": "worker_page"},
                "count": count,
            }
        )


def _forge_interval_duplicate_overrun(observed: dict[str, Any]) -> None:
    _duplicate_overrun(observed["samples"][0], 10)


def _forge_boundary_duplicate_overrun(observed: dict[str, Any]) -> None:
    _duplicate_overrun(observed["after"], 10)


def _forge_interval_without_request_counter(observed: dict[str, Any]) -> None:
    sample = observed["samples"][0]["metrics"]
    sample["meters"] = [m for m in sample["meters"] if m["name"] != replay.REQUEST_COUNTER]


def _forge_duplicate_malformed_request_counter(observed: dict[str, Any]) -> None:
    _meters(observed["after"]).append(
        {"name": replay.REQUEST_COUNTER, "type": "counter", "tags": {}, "count": "many"}
    )


def _forge_interval_without_skips(observed: dict[str, Any]) -> None:
    sample = observed["samples"][0]["metrics"]
    sample["meters"] = [m for m in sample["meters"] if m["name"] != replay.LIST_INDEX_SKIPS_COUNTER]


def _forge_skips_fall(observed: dict[str, Any]) -> None:
    _set_meter(observed["samples"][0], replay.LIST_INDEX_SKIPS_COUNTER, "count", 81.0)


def _forge_list_identity(observed: dict[str, Any]) -> None:
    observed["after"]["metrics"]["serving"]["fixture_identity"] = ["not", "a", "string"]


@pytest.mark.parametrize(
    ("forge", "reason"),
    [
        (_forge_interval_duplicate_overrun, "sample 0 scrape has 2"),
        (_forge_boundary_duplicate_overrun, "after scrape has 2"),
        (_forge_interval_without_request_counter, "sample 0 scrape has no swath.replay.http"),
        (_forge_duplicate_malformed_request_counter, "after scrape has 2 swath.replay.http"),
        (_forge_interval_without_skips, "sample 0 scrape has no swath.replay.delimiter"),
        (_forge_skips_fall, "falls from sample 0 to after"),
        (_forge_list_identity, "after scrape states no fixture identity"),
    ],
)
def test_every_retained_scrape_is_held_to_the_meter_rules(forge: Any, reason: str) -> None:
    """Acceptance and grading share one meter rule over every scrape, interval
    samples included: each required meter once, well formed, never falling."""
    go = golden_case()
    observed = json.loads(json.dumps(golden_evidence()))
    forge(observed)
    errors = replay.evidence_errors(go, observed, purpose="canary", bucket="runner-replay-canary")
    assert any(reason in error for error in errors), errors
    timing = replay.replay_timing_assessment(go, observed, bucket="runner-replay-canary")
    assert timing["state"] == replay.INSUFFICIENT_EVIDENCE


def test_a_disabled_index_must_count_zero_skips_in_every_scrape() -> None:
    """A delta of zero is not enough: one skip throughout still means an index."""
    observed = json.loads(json.dumps(golden_evidence()))
    for observation in (observed["before"], *observed["samples"], observed["after"]):
        for meter in _meters(observation):
            if meter["name"] == replay.LIST_INDEX_BUILD_LATENCY_TIMER:
                meter.update(count=0, sum_ms=0.0)
            elif meter["type"] == "gauge" and "delimiter.index" in meter["name"]:
                meter["value"] = 0.0
            elif meter["name"] == replay.LIST_INDEX_SKIPS_COUNTER:
                meter["count"] = 1.0
    off = replay.parse_document(
        go_document(
            latency_model=INJECTED, replay_max_concurrent_requests=64, replay_list_index=False
        )
    )
    summary = replay.list_index_summary(off, observed)
    assert summary is not None
    assert summary["reasons"] == ["the server reports index skips or declines without an index"]


def test_a_deadline_that_saturates_before_division_is_refused() -> None:
    """Go saturates the declared duration first: 1e14 ms at scale 1e13 would be
    served as about 0.92 ms, not 10 ms."""
    document = timing_config().as_dict()
    backend = document["backend"]
    assert isinstance(backend, dict) and isinstance(backend["latency_model"], dict)
    backend["latency_model"] = {
        "deadlines_ms": dict.fromkeys(replay.INJECT_SHAPES, 100_000_000_000_000),
        "scale": 10_000_000_000_000.0,
        "jitter": "none",
    }
    with pytest.raises(replay.ReplayError, match="saturates"):
        replay.parse_document(document)


def test_an_index_budget_a_float64_gauge_cannot_state_is_refused() -> None:
    """The server reports 9007199254740993 as 9007199254740992.0."""
    with pytest.raises(replay.ReplayError, match="float64"):
        replay.parse_document(go_document(replay_list_index_max_bytes=(1 << 53) + 1))
    replay.parse_document(go_document(replay_list_index_max_bytes=1 << 53))


def test_counts_must_be_integral_while_timer_sums_may_be_fractional() -> None:
    go = golden_case()
    fractional_sum = json.loads(json.dumps(golden_evidence()))
    for meter in _meters(fractional_sum["after"]):
        if meter["name"] == replay.REQUEST_LATENCY_TIMER:
            assert isinstance(meter["sum_ms"], float)
    assert replay.evidence_errors(go, fractional_sum, purpose="canary") == ()
    fractional_count = json.loads(json.dumps(golden_evidence()))
    _set_meter(fractional_count["after"], replay.REQUEST_COUNTER, "count", 30.5)
    errors = replay.evidence_errors(go, fractional_count, purpose="canary")
    assert any("swath.replay.http.requests count is malformed" in error for error in errors)


def test_oversized_integers_are_refused_not_raised() -> None:
    """float() of an integer past the float range raises; both a scale and a
    meter count of that size must become controlled refusals."""
    document = timing_config().as_dict()
    backend = document["backend"]
    assert isinstance(backend, dict) and isinstance(backend["latency_model"], dict)
    backend["latency_model"]["scale"] = 10**400
    with pytest.raises(replay.ReplayError, match="finite and positive"):
        replay.parse_document(document)
    observed = json.loads(json.dumps(golden_evidence()))
    _set_meter(observed["after"], replay.REQUEST_COUNTER, "count", 10**400)
    errors = replay.evidence_errors(golden_case(), observed, purpose="canary")
    assert any("request counter is missing or ambiguous" in error for error in errors)
    timing = replay.replay_timing_assessment(golden_case(), observed)
    assert timing["state"] == replay.INSUFFICIENT_EVIDENCE


# An unreleased build entry, as the allow-list would carry one; the digest and
# commit are fixtures, not a real build.
MAIN_BUILD_DIGEST = "sha256:" + "c" * 64
MAIN_BUILD_COMMIT = "c" * 40
# The one-line form the allow-list's own entry takes (replay.built_from_swath).
MAIN_BUILD = replay.built_from_swath(
    "registry.example/swath-replay:main-cccccccccccc", MAIN_BUILD_COMMIT
)


@pytest.fixture
def main_build(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setitem(replay.APPROVED_GO_REPLAY_IMAGES, MAIN_BUILD_DIGEST, MAIN_BUILD)
    return "registry.example/swath-replay@" + MAIN_BUILD_DIGEST


GOLDEN_DEADLINES = {"worker_page": 40, "pivot_probe": 20, "structure_probe": 30}


def _with_head(deadline: int) -> dict[str, object]:
    """The golden injected treatment plus a head_object deadline."""
    return {
        "deadlines_ms": {**GOLDEN_DEADLINES, "head_object": deadline},
        "scale": 1.0,
        "jitter": "none",
    }


def _plan_case(image: str, **changes: object) -> replay.ReplayConfig:
    """Resolve a Go case the way a plan does: backend, then the row's allocation."""
    document = go_document()
    backend = dict(document["backend"], server_image_uri=image)
    allocation = dict(document["allocation"])
    for key, value in changes.items():
        (backend if key in ("head_object", "latency_model") else allocation)[key] = value
    plan = replay.parse_plan({**backend, "capacity_status": "uncalibrated"})
    return replay.make_config(plan, allocation)


def test_an_image_entry_says_what_the_image_is() -> None:
    assert MAIN_BUILD.describe() == (
        "registry.example/swath-replay:main-cccccccccccc (built from "
        f"https://github.com/varveio/swath at {MAIN_BUILD_COMMIT}, unreleased)"
    )
    assert MAIN_BUILD.build_command == (
        "docker buildx build --platform linux/amd64 --target swath-replay "
        f"--build-arg SWATH_REVISION={MAIN_BUILD_COMMIT} "
        "--tag registry.example/swath-replay:main-cccccccccccc --push ."
    )
    assert MAIN_BUILD.options == frozenset(replay.GO_REPLAY_OPTIONS)
    released = next(iter(replay.APPROVED_GO_REPLAY_IMAGES.values()))
    assert released.released and released.swath == "v0.6.0" and not released.options
    assert released.build_command is None
    for reference, swath, options in (
        ("registry.example/swath-replay:main", "main", frozenset[str]()),
        ("registry.example/swath-replay:main", "c" * 39, frozenset[str]()),
        ("registry.example/swath-replay:main", MAIN_BUILD_COMMIT, frozenset({"x"})),
        # Nothing may ride into the derived command beside the reference.
        (
            "registry.example/swath-replay:main --target swath-replay-debug",
            MAIN_BUILD_COMMIT,
            frozenset[str](),
        ),
        ("registry.example/swath-replay@sha256:" + "c" * 64, MAIN_BUILD_COMMIT, frozenset[str]()),
    ):
        with pytest.raises(ValueError):
            replay.ReplayImage(reference=reference, swath=swath, released=False, options=options)


def test_a_build_record_cannot_name_another_commit_or_target() -> None:
    """The command is derived from the entry's own commit and reference with the
    one template: there is no field through which an entry could state a command
    whose revision or target differs from what the entry declares."""
    other = "e" * 40
    # A tag that mentions another commit changes nothing about the revision built.
    entry = replay.built_from_swath(
        f"registry.example/swath-replay:main-{other}", MAIN_BUILD_COMMIT
    )
    tokens = (entry.build_command or "").split()
    assert tokens.count("--build-arg") == 1
    assert tokens[tokens.index("--build-arg") + 1] == f"SWATH_REVISION={MAIN_BUILD_COMMIT}"
    assert tokens.count("--target") == 1
    assert tokens[tokens.index("--target") + 1] == "swath-replay"
    with pytest.raises(TypeError):
        replay.ReplayImage(  # type: ignore[call-arg]
            reference="registry.example/swath-replay:main",
            swath=MAIN_BUILD_COMMIT,
            released=False,
            build_command=f"docker buildx build --target swath-replay-debug "
            f"--build-arg SWATH_REVISION={other} .",
        )


def test_newer_options_resolve_on_an_image_that_takes_them(main_build: str) -> None:
    case = _plan_case(
        main_build,
        head_object=True,
        latency_model=_with_head(0),
        replay_list_index_max_changes_per_page=64,
    )
    assert case.backend.head_object and case.backend.head_object_deadline_ms == 0
    assert case.backend.profile_spec == (
        "worker_page=40ms,pivot_probe=20ms,structure_probe=30ms,head_object=0ms"
    )
    # The HEAD deadline is in the treatment but not a graded listing shape.
    assert dict(case.backend.latency_deadlines_ms or ()) == GOLDEN_DEADLINES
    document = json.loads(case.canonical_json())
    assert document["backend"]["head_object"] is True
    assert document["backend"]["latency_model"]["deadlines_ms"]["head_object"] == 0
    assert replay.parse_document(case.canonical_json()) == case


@pytest.mark.parametrize(
    "changes",
    [
        {"replay_list_index_max_changes_per_page": 64},
        {"head_object": True},
    ],
)
def test_the_released_image_is_never_asked_for_a_flag_it_lacks(
    changes: dict[str, object],
) -> None:
    released = "ghcr.io/varveio/swath-replay@" + next(iter(replay.APPROVED_GO_REPLAY_IMAGES))
    with pytest.raises(replay.ReplayError, match="does not support"):
        _plan_case(released, **changes)
    # Nothing new is asked: the released image resolves exactly as before.
    assert "head_object" not in _plan_case(released).canonical_json()


@pytest.mark.parametrize(
    ("changes", "match"),
    [
        ({"head_object": True, "latency_model": INJECTED}, "needs latency_model.deadlines_ms"),
        ({"latency_model": _with_head(5)}, "needs head_object: true"),
        ({"head_object": False}, "omit it"),
        ({"head_object": True, "latency_model": _with_head(-1)}, "non-negative"),
        (
            {"replay_list_index": False, "replay_list_index_max_changes_per_page": 64},
            "requires replay_list_index on",
        ),
        ({"replay_list_index_max_changes_per_page": 0}, "positive"),
    ],
)
def test_newer_options_are_refused_as_the_server_refuses_them(
    main_build: str, changes: dict[str, object], match: str
) -> None:
    with pytest.raises(replay.ReplayError, match=match):
        _plan_case(main_build, **changes)


def test_head_object_without_injection_needs_no_deadline(main_build: str) -> None:
    case = _plan_case(main_build, head_object=True)
    assert case.backend.head_object and case.backend.profile_spec is None


def test_the_serving_block_states_head_object_exactly_when_asked() -> None:
    observed = json.loads(json.dumps(golden_evidence()))
    observed["after"]["metrics"]["serving"]["head_object"] = True
    errors = replay.evidence_errors(golden_case(), observed, purpose="canary")
    assert any("states head_object, which the case did not ask for" in e for e in errors)


def test_the_max_changes_gauge_is_read_where_the_server_publishes_it() -> None:
    """A v0.6.0 scrape has no such gauge and its summary no such key; a newer
    server's gauge must state the cap the case asked for (8 when unstated)."""
    v060 = replay.list_index_summary(golden_case(), golden_evidence())
    assert v060 is not None and isinstance(v060["build"], dict)
    assert "max_changes_per_page" not in v060["build"]
    newer = json.loads(json.dumps(golden_evidence()))
    for observation in (newer["before"], *newer["samples"], newer["after"]):
        _meters(observation).append(
            {
                "name": replay.LIST_INDEX_MAX_CHANGES_GAUGE,
                "type": "gauge",
                "tags": {},
                "value": 8.0,
            }
        )
    summary = replay.list_index_summary(golden_case(), newer)
    assert summary is not None and summary["reasons"] == []
    assert summary["build"]["max_changes_per_page"] == 8  # type: ignore[index]
    asked = replay.parse_document(
        go_document(
            latency_model=INJECTED,
            replay_max_concurrent_requests=64,
            replay_list_index_max_changes_per_page=64,
        )
    )
    assert replay.list_index_summary(asked, newer)["reasons"] == [  # type: ignore[index]
        "list-index max_changes_per_page is 8, the case asked 64"
    ]
    assert replay.list_index_summary(asked, golden_evidence())["reasons"] == [  # type: ignore[index]
        "the server reports no max_changes_per_page gauge for a case that set it"
    ]


def test_the_cap_gets_the_float64_guard_its_gauge_needs(main_build: str) -> None:
    """The server reports the cap as a float64 gauge, as it does the budget."""
    with pytest.raises(replay.ReplayError, match="float64"):
        _plan_case(main_build, replay_list_index_max_changes_per_page=(1 << 53) + 1)
    _plan_case(main_build, replay_list_index_max_changes_per_page=1 << 53)


def test_an_image_that_takes_the_cap_must_publish_its_gauge(main_build: str) -> None:
    """Left at its default the cap is still in force on such a server, which
    publishes the gauge from startup; a scrape without it is refused. v0.6.0
    takes no cap and may lack it."""
    case = replay.parse_document(
        go_document(
            server_image_uri=main_build,
            latency_model=INJECTED,
            replay_max_concurrent_requests=64,
        )
    )
    summary = replay.list_index_summary(case, golden_evidence())
    assert summary is not None
    assert summary["reasons"] == [
        "the server reports no max_changes_per_page gauge, which its image publishes"
    ]
    errors = replay.evidence_errors(case, golden_evidence(), purpose="canary")
    assert any("max_changes_per_page" in error for error in errors)
    assert replay.replay_timing_assessment(case, golden_evidence())["state"] == (
        replay.INSUFFICIENT_EVIDENCE
    )


def test_the_recorded_build_is_listed_as_built_and_takes_both_options() -> None:
    """A drift guard on the one build entry: its digest, commit, reference and
    the derived command match the build recorded in docs/instrument.md, and it is
    qualified in the configuration its record names (new-a: no newer option set)."""
    entry = replay.APPROVED_GO_REPLAY_IMAGES[
        "sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0"
    ]
    assert not entry.released and entry.qualified
    assert entry.qualified_options == frozenset()
    root = Path(__file__).parents[2]
    qualification = root / "receipts" / "nara-instrument-qualification-8506a81af0be"
    assert "The qualified configuration is new-a" in (qualification / "RECORD.md").read_text()
    for arm in ("old", "new-a", "new-b"):
        assert (qualification / arm / "receipt.json").is_file()
    assert all(
        image.qualified for image in replay.APPROVED_GO_REPLAY_IMAGES.values() if image.released
    )
    assert entry.swath == "8506a81af0beb4adbf9ab357fa06c025df5827fa"
    assert entry.options == frozenset(replay.GO_REPLAY_OPTIONS)
    assert entry.build_command == (
        "docker buildx build --platform linux/amd64 --target swath-replay "
        "--build-arg SWATH_REVISION=8506a81af0beb4adbf9ab357fa06c025df5827fa "
        "--tag us-east1-docker.pkg.dev/varve-oss/s3-listing-study/swath-replay:"
        "main-8506a81af0be --push ."
    )
    record = (root / "docs" / "instrument.md").read_text()
    assert "0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0" in record
    assert "8506a81af0beb4adbf9ab357fa06c025df5827fa" in record
    assert "nara-instrument-qualification-8506a81af0be/RECORD.md" in record
