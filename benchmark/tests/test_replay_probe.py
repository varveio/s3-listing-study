"""The replay probe's plan, its acceptance arithmetic, and its job rendering."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from benchmark import build_image, campaign, replay_fixture, replay_probe, replay_probe_job
from benchmark.contract import TOOLBOX_TOOLS
from benchmark.plan import Plan
from tests.test_campaign import REPLAY_CANARY, SUITE, image_set_document, options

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


def canary_request(tmp_path: Path, tool: str) -> tuple[campaign.ImageSet, dict[str, Any], str]:
    plan = Plan.load(REPLAY_CANARY)
    (case,) = plan.cases_for(tool)
    path = tmp_path / "images.json"
    path.write_text(json.dumps(image_set_document()))
    images = campaign.load_image_set(path, set())
    launch = campaign.LaunchContext.for_tool(
        tool,
        suite=SUITE,
        group_id="replay-probe",
        plan=plan,
        image_set=images,
        results_bucket="results",
        options=options(),
    )
    _attempt, request = campaign.planned_attempt(case, launch)[2](1)
    return images, json.loads(request), case.label


def test_a_probe_job_is_the_cases_own_job_with_only_the_subject_replaced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    images, request, label = canary_request(tmp_path, "s7cmd")
    code = replay_probe_job.main(
        [
            "render",
            *("--plan", str(REPLAY_CANARY), "--case", f"s7cmd:{label}", "--suite", SUITE),
            *("--image-set", str(tmp_path / "images.json")),
            *("--probe-plan-uri", "gs://results/probe/plan.jsonl"),
            *("--probe-plan-sha256", "e" * 64, "--destination", "gs://results/probe/run-1"),
            *("--project", "p", "--location", "us-east1", "--results-bucket", "results"),
            *("--anonymous-worker-sa", "anon@example.test", "--concurrency", "64"),
            *("--authenticated-worker-sa", "auth@example.test"),
        ]
    )
    assert code == 0
    probe = json.loads(capsys.readouterr().out)
    before = request["taskGroups"][0]["taskSpec"]["runnables"]
    after = probe["taskGroups"][0]["taskSpec"]["runnables"]
    changed = [n for n, (old, new) in enumerate(zip(before, after, strict=True)) if old != new]
    assert changed == [len(before) - 1]
    subject = after[-1]["container"]
    assert subject["imageUri"] == images.image_uri
    assert subject["commands"][:3] == ["-m", "benchmark.replay_probe_job", "run"]
    assert subject["options"] == before[-1]["container"]["options"] + (
        " --entrypoint /usr/bin/python3"
    )
    assert probe["allocationPolicy"] == request["allocationPolicy"]
    for key in ("computeResource", "maxRunDuration"):
        assert probe["taskGroups"][0]["taskSpec"][key] == request["taskGroups"][0]["taskSpec"][key]


def test_a_probe_job_refuses_a_signed_subject_and_an_overlong_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    images, signed, _label = canary_request(tmp_path, "s3p")
    with pytest.raises(replay_probe_job.ProbeJobError, match="credential"):
        replay_probe_job.swap_subject(signed, image_uri=images.image_uri, worker_arguments=[])
    _images, _request, label = canary_request(tmp_path, "s7cmd")
    code = replay_probe_job.main(
        [
            "render",
            *("--plan", str(REPLAY_CANARY), "--case", f"s7cmd:{label}", "--suite", SUITE),
            *("--image-set", str(tmp_path / "images.json")),
            *("--probe-plan-uri", "gs://r/p", "--probe-plan-sha256", "e" * 64),
            *("--destination", "gs://r/d", "--project", "p", "--location", "us-east1"),
            *("--results-bucket", "r", "--anonymous-worker-sa", "a@example.test"),
            *("--concurrency", "64", "--duration-s", "300"),
        ]
    )
    assert code == 2
    assert "does not fit" in capsys.readouterr().err


def test_the_probe_worker_takes_the_probes_flags_after_a_separator() -> None:
    args = replay_probe_job.parse_args(
        [
            "run",
            *("--replay-config", "{}", "--bucket", "b", "--vcpus", "8"),
            *("--machine-type", "n4-standard-8", "--image", "i", "--plan-uri", "gs://p"),
            *("--plan-sha256", "e" * 64, "--timeout", "900", "--output", "/tmp/o"),
            *("--destination", "gs://d", "--"),
            *replay_probe_job.probe_arguments(
                phases="mixed", concurrency=8, serial_s=1, warmup_s=1, duration_s=5, mix="x=1"
            ),
        ]
    )
    assert args.probe_arguments[:2] == ["-phases", "mixed"]


def test_the_probe_is_built_into_the_platform_and_into_no_tool() -> None:
    """The probe is instrument, not subject: it must not move a tool's identity or join a roster."""
    recipe = (Path(__file__).parents[2] / "benchmark/build/Dockerfile").read_text()
    slices = build_image.attribute_recipe(recipe)
    assert "replay_probe_build" in slices.platform_stages
    assert any("--from=replay_probe_build" in line for line in slices.platform_lines)
    for tool in TOOLBOX_TOOLS:
        assert "replay_probe_build" not in slices.tool_stages[tool]
        assert not any("replay-probe" in line for line in slices.tool_lines[tool])
    assert not any("probe" in tool for tool in TOOLBOX_TOOLS)
