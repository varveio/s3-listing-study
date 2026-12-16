"""The replay probe's plan, its acceptance arithmetic, its job and its record."""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

import duckdb
import pytest

from benchmark import campaign, replay, replay_fixture, replay_probe, replay_probe_job
from benchmark.plan import Plan
from tests.test_campaign import REPLAY_CANARY, SUITE, image_set_document, options

ROOT = Path(__file__).parents[2]
KEYS = [
    *(f"d{i % 7}/s{i % 3}/k{i:05d}.bin" for i in range(300)),
    *(f"big/k{i:04d}" for i in range(1100)),  # a directory whose first page is truncated
    "a/",  # an object whose key ends in the delimiter
    "a/b/c",
    "a/e",
    "top level+plus.txt",
    "ü/ключ",
    "ü/ä/x",  # multi-byte nested directories
    "zz",
]
DESIGN = replay_probe.design(
    target_concurrency=4,
    durations_s={"serial": 1.0, "half": 1.0, "target": 1.0},
    warmup_s=0.5,
    start_stagger_ms=10,
    min_observations=20,
)


def write_parts(directory: Path, rows: list[tuple[str, str]]) -> Path:
    """A Java-era sorted part: BLOB keys and a row_type, as Swath captures wrote them."""
    directory.mkdir(parents=True)
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE t (key BLOB, row_type VARCHAR)")
        connection.executemany("INSERT INTO t VALUES (encode(?), ?)", rows)
        connection.execute(
            "COPY (SELECT * FROM t ORDER BY key) TO ? (FORMAT PARQUET)",
            [str(directory / "part-00000.parquet")],
        )
    return directory


def write_seekparquet(directory: Path, rows: list[tuple[str, str]]) -> Path:
    """A SeekParquet dataset: a VARCHAR key, an ordinary row_type column, a manifest."""
    (directory / "data").mkdir(parents=True)
    part = directory / "data/part-00000.parquet"
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE t (key VARCHAR, row_type VARCHAR)")
        connection.executemany("INSERT INTO t VALUES (?, ?)", rows)
        connection.execute(
            "COPY (SELECT * FROM t ORDER BY encode(key)) TO ? (FORMAT PARQUET)", [str(part)]
        )
    manifest = {
        "format": "seekparquet",
        "parts": [
            {
                "path": "data/part-00000.parquet",
                "bytes": part.stat().st_size,
                "sha256": hashlib.sha256(part.read_bytes()).hexdigest(),
            }
        ],
        "key": {"column": "key"},
    }
    (directory / "manifest.json").write_text(json.dumps(manifest))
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

    def framed(items: list[bytes]) -> str:
        return hashlib.sha256(b"".join(len(i).to_bytes(8, "big") + i for i in items)).hexdigest()

    objects = [entry for entry, is_prefix in page if not is_prefix]
    prefixes = [entry for entry, is_prefix in page if is_prefix]
    return {
        "count": len(page),
        "objects": len(objects),
        "prefixes": len(prefixes),
        "first": page[0][0].decode() if page else "",
        "last": page[-1][0].decode() if page else "",
        "truncated": len(entries) > len(page),
        "objects_sha256": framed(objects),
        "prefixes_sha256": framed(prefixes),
    }


def read_plan(data: bytes) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    header, _, body = data.partition(b"\n")
    return json.loads(header), [json.loads(line) for line in body.splitlines()]


@pytest.mark.parametrize("layout", ["parts", "seekparquet"])
def test_every_expectation_agrees_with_an_independent_listing(tmp_path: Path, layout: str) -> None:
    rows = [(key, "OBJECT") for key in KEYS]
    if layout == "parts":
        fixture = write_parts(tmp_path / "fixture", rows)
        digest = replay_fixture.fixture_manifest(fixture)[0]
        served = KEYS
    else:
        # The SeekParquet reader treats row_type as an ordinary column and
        # serves every row, so this one is a key like any other.
        fixture = write_seekparquet(tmp_path / "fixture", [*rows, ("d0/", "PREFIX")])
        digest = replay_fixture.seekparquet_identity(fixture)
        served = [*KEYS, "d0/"]
    # Enough pivots and structure probes to select every anchor and directory:
    # the terminal pivot, the truncated directory and the nested ones included.
    counts = {"worker_page": 12, "pivot_probe": len(served), "structure_probe": 60}
    data = replay_probe.generate_plan(
        fixture, seed=7, run_design=DESIGN, counts=counts, max_depth=2
    )
    header, requests = read_plan(data)
    assert header["fixture_sha256"] == digest
    assert header["fixture_layout"] == layout
    assert header["design"] == DESIGN
    assert header["body_sha256"] == hashlib.sha256(data.partition(b"\n")[2]).hexdigest()
    assert header["objects"] == len(served)
    keys = [key.encode() for key in served]
    for request in requests:
        assert request["expect"] == s3_listing(keys, request), request["id"]
    structure = {r["prefix"]: r["expect"] for r in requests if r["shape"] == "structure_probe"}
    assert structure["big/"]["truncated"] and structure["big/"]["count"] == 1000
    assert structure["ü/"]["prefixes"] == 1 and "ü/ä/" in structure
    pivots = [r["expect"] for r in requests if r["shape"] == "pivot_probe"]
    assert {"count": 0, "truncated": False} in [
        {"count": p["count"], "truncated": p["truncated"]} for p in pivots
    ]
    again = replay_probe.generate_plan(
        fixture, seed=7, run_design=DESIGN, counts=counts, max_depth=2
    )
    assert again == data


@pytest.mark.parametrize(
    ("keys", "match"),
    [
        (["a", "a", "b"], "duplicate"),
        (["a", "b\x00c"], "NUL"),
        (["", "b"], "empty"),
    ],
)
def test_keys_the_probe_cannot_send_are_refused(
    tmp_path: Path, keys: list[str], match: str
) -> None:
    fixture = write_parts(tmp_path / "fixture", [(key, "OBJECT") for key in keys])
    with pytest.raises(replay_probe.ProbeError, match=match):
        replay_probe.generate_plan(fixture, seed=1, run_design=DESIGN)


def test_java_era_parts_with_other_row_types_are_refused(tmp_path: Path) -> None:
    fixture = write_parts(tmp_path / "fixture", [("a", "OBJECT"), ("b/", "PREFIX")])
    with pytest.raises(replay_probe.ProbeError, match="not OBJECT"):
        replay_probe.generate_plan(fixture, seed=1, run_design=DESIGN)


def test_every_index_of_a_stratum_is_reachable() -> None:
    reached = {i for seed in range(200) for i in replay_probe._strata(random.Random(seed), 0, 5, 3)}
    assert reached == {0, 1, 2, 3, 4}


# ---------------------------------------------------------------------------
# Acceptance


def metrics(shape_count: int, shape_sum: float, http_count: int, http_sum: float) -> dict[str, Any]:
    return {
        "meters": [
            {
                "name": replay_probe.SHAPE_TIMER,
                "type": "timer",
                "tags": {"shape": "worker_page"},
                "count": shape_count,
                "sum_ms": shape_sum,
            },
            {
                "name": replay_probe.HTTP_TIMER,
                "type": "timer",
                "tags": {},
                "count": http_count,
                "sum_ms": http_sum,
            },
            {"name": replay.ERROR_COUNTER, "type": "counter", "tags": {}, "count": 0},
        ]
    }


def stage(load: str, **overrides: Any) -> dict[str, Any]:
    """One worker-page stage at a 100 ms deadline that should pass every default."""
    shape = {
        "count": 500,
        "errors": 0,
        "mismatches": 0,
        "new_connections": 0,
        "latency_ms": {"median": 101.0, "p99": 110.0},
    }
    shape.update(overrides.pop("shape", {}))
    concurrency = {"serial": 1, "half": 2, "target": 4}[load]
    document = {
        "phase": "worker_page",
        "load": load,
        "concurrency": concurrency,
        "achieved_mean_concurrency": concurrency * 0.99,
        "at_start": {"cpu_at_ns": 0, "cpu_seconds": 1.0, "server": {"body": metrics(0, 0, 0, 0)}},
        "at_end": {
            "cpu_at_ns": 10_000_000_000,
            "cpu_seconds": 5.0,
            "server": {"body": metrics(500, 250.0, 500, 50_000.0)},
        },
        "shapes": {"worker_page": shape},
    }
    document.update(overrides)
    return document


def summary(*stages: dict[str, Any]) -> dict[str, Any]:
    one_phase = {**DESIGN, "phases": [{"name": "worker_page", "mix": {"worker_page": 1}}]}
    return {"plan": {"header": {"design": one_phase}}, "runtime": {"num_cpu": 2}, "stages": stages}


DEADLINE = {"worker_page": 100.0}


def ended(**fields: object) -> dict[str, Any]:
    return {"at_end": {**stage("target")["at_end"], **fields}}


def shaped(**fields: object) -> dict[str, Any]:
    return {"shape": fields}


NAN_LATENCY = {"latency_ms": {"median": float("nan"), "p99": 1.0}}


@pytest.mark.parametrize(
    ("overrides", "deadlines", "verdict"),
    [
        ({}, DEADLINE, "pass"),
        (shaped(latency_ms={"median": 2.0, "p99": 3.0}), DEADLINE, "fail"),
        (shaped(latency_ms={"median": 104.0, "p99": 130.0}), DEADLINE, "fail"),
        (shaped(errors=1), DEADLINE, "fail"),
        (shaped(new_connections=1), DEADLINE, "fail"),
        ({"achieved_mean_concurrency": 3.0}, DEADLINE, "fail"),
        # 17 CPU-seconds over 10 s on 2 CPUs is 85%: the client measured itself.
        (ended(cpu_seconds=18.0), DEADLINE, "void"),
        (ended(cpu_seconds=None), DEADLINE, "void"),
        (shaped(count=19), DEADLINE, "insufficient"),
        (shaped(**NAN_LATENCY), DEADLINE, "insufficient"),
        (ended(server=None), DEADLINE, "insufficient"),
        ({}, {}, "insufficient"),
    ],
)
def test_acceptance_never_passes_on_a_failed_or_missing_requirement(
    overrides: dict[str, Any], deadlines: dict[str, float], verdict: str
) -> None:
    target = stage("target", **overrides)
    result = replay_probe.acceptance(summary(stage("serial"), stage("half"), target), deadlines)
    rows = {row["load"]: row for row in result["rows"]}
    assert rows["target"]["verdict"] == verdict, rows["target"]["reasons"]
    assert result["overall"] == verdict
    assert result["tolerances"]["median_low"] == 0.98
    assert result["min_observations"] == DESIGN["min_observations"]


def test_a_missing_stage_is_a_row_and_the_server_view_is_this_stages_own() -> None:
    result = replay_probe.acceptance(summary(stage("serial"), stage("target")), DEADLINE)
    rows = {row["load"]: row for row in result["rows"]}
    assert rows["half"]["verdict"] == "insufficient"
    assert result["overall"] == "insufficient"
    assert rows["serial"]["server"]["shape_mean_ms"] == 0.5
    assert rows["serial"]["server"]["http_mean_ms"] == 100.0
    assert rows["serial"]["client_cpu_fraction"] == 0.2


# ---------------------------------------------------------------------------
# The job


CANARY_FIXTURE = Plan.load(REPLAY_CANARY).replay.backend  # type: ignore[union-attr]


def probe_plan(path: Path, *, fixture_sha256: str, layout: str = "parts") -> Path:
    body = b'{"id":"x"}\n'
    header = {
        "schema": replay_probe.PLAN_SCHEMA,
        "fixture_sha256": fixture_sha256,
        "fixture_layout": layout,
        "design": DESIGN,
        "body_sha256": hashlib.sha256(body).hexdigest(),
    }
    path.write_bytes(json.dumps(header).encode() + b"\n" + body)
    return path


def render_arguments(tmp_path: Path, label: str, **overrides: str) -> list[str]:
    images = tmp_path / "images.json"
    images.write_text(json.dumps(image_set_document()))
    probe_image = tmp_path / "probe-image.json"
    probe_image.write_text(
        json.dumps(
            {
                "schema": replay_probe_job.IMAGE_SCHEMA,
                "image_uri": "registry/probe@sha256:" + "b" * 64,
                "toolbox_image_uri": overrides.pop(
                    "toolbox", str(image_set_document()["image_uri"])
                ),
                "sources_sha256": "c" * 64,
                "harness_revision": "d" * 40,
            }
        )
    )
    plan = overrides.pop("plan", "")
    if not plan:
        plan = str(
            probe_plan(tmp_path / "plan.jsonl", fixture_sha256=CANARY_FIXTURE.fixture_sha256)
        )
    return [
        "render",
        *("--plan", str(REPLAY_CANARY), "--case", label, "--suite", SUITE),
        *("--image-set", str(images), "--probe-image", str(probe_image)),
        *("--probe-plan", plan, "--probe-plan-uri", "gs://results/probe/plan.jsonl"),
        *("--destination", "gs://results/probe/run-1"),
        *("--project", "p", "--location", "us-east1", "--results-bucket", "results"),
        *("--anonymous-worker-sa", "anon@example.test"),
        *("--authenticated-worker-sa", "auth@example.test"),
    ]


def canary_request(tmp_path: Path, tool: str) -> tuple[dict[str, Any], str]:
    plan = Plan.load(REPLAY_CANARY)
    (case,) = plan.cases_for(tool)
    path = tmp_path / "images.json"
    path.write_text(json.dumps(image_set_document()))
    launch = campaign.LaunchContext.for_tool(
        tool,
        suite=SUITE,
        group_id="replay-probe",
        plan=plan,
        image_set=campaign.load_image_set(path, set()),
        results_bucket="results",
        options=options(),
    )
    _attempt, request = campaign.planned_attempt(case, launch)[2](1)
    return json.loads(request), f"{tool}:{case.label}"


def test_a_probe_job_is_the_cases_own_job_with_only_the_subjects_image_and_command_replaced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    request, label = canary_request(tmp_path, "s7cmd")
    assert replay_probe_job.main(render_arguments(tmp_path, label)) == 0
    probe = json.loads(capsys.readouterr().out)
    before = request["taskGroups"][0]["taskSpec"]["runnables"]
    after = probe["taskGroups"][0]["taskSpec"]["runnables"]
    changed = [n for n, (old, new) in enumerate(zip(before, after, strict=True)) if old != new]
    assert changed == [len(before) - 1]
    subject, original = after[-1]["container"], before[-1]["container"]
    assert subject["imageUri"] == "registry/probe@sha256:" + "b" * 64
    assert subject["commands"][0] == "run"
    assert subject["options"] == original["options"]
    assert probe["allocationPolicy"] == request["allocationPolicy"]
    for key in ("computeResource", "maxRunDuration"):
        assert probe["taskGroups"][0]["taskSpec"][key] == request["taskGroups"][0]["taskSpec"][key]


@pytest.mark.parametrize(
    ("tool", "overrides", "message"),
    [
        ("s3p", {}, "auth role"),
        ("s7cmd", {"toolbox": "registry/other@sha256:" + "e" * 64}, "derives from"),
        ("s7cmd", {"plan": "other-fixture"}, "derived from fixture"),
        ("s7cmd", {"plan": "too-long"}, "does not fit"),
    ],
)
def test_a_probe_job_refuses_what_it_cannot_honestly_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    tool: str,
    overrides: dict[str, str],
    message: str,
) -> None:
    _request, label = canary_request(tmp_path, tool)
    overrides = dict(overrides)
    if overrides.get("plan") == "other-fixture":
        overrides["plan"] = str(probe_plan(tmp_path / "other.jsonl", fixture_sha256="f" * 64))
    elif overrides.get("plan") == "too-long":
        long_design = replay_probe.design(
            target_concurrency=4,
            durations_s={"serial": 300.0, "half": 300.0, "target": 300.0},
            warmup_s=10,
            start_stagger_ms=10,
            min_observations=20,
        )
        path = probe_plan(tmp_path / "long.jsonl", fixture_sha256=CANARY_FIXTURE.fixture_sha256)
        head, _, body = path.read_bytes().partition(b"\n")
        path.write_bytes(
            json.dumps({**json.loads(head), "design": long_design}).encode() + b"\n" + body
        )
        overrides["plan"] = str(path)
    assert replay_probe_job.main(render_arguments(tmp_path, label, **overrides)) == 2
    assert message in capsys.readouterr().err


def test_a_plan_for_another_fixture_is_refused_before_any_load_and_recorded(
    tmp_path: Path,
) -> None:
    (case,) = Plan.load(REPLAY_CANARY).cases_for("s7cmd")
    assert case.replay is not None
    plan = probe_plan(tmp_path / "plan.jsonl", fixture_sha256="f" * 64)
    destination = tmp_path / "published"
    code = replay_probe_job.main(
        [
            "run",
            *("--replay-config", case.replay.canonical_json(), "--bucket", "b"),
            *("--vcpus", "8", "--machine-type", "n4-standard-8", "--image", "i"),
            *("--case", "s7cmd:x", "--plan-uri", str(plan)),
            *("--plan-sha256", hashlib.sha256(plan.read_bytes()).hexdigest()),
            *("--timeout", "60", "--output", str(tmp_path / "work/probe")),
            *("--destination", str(destination)),
            *("--probe-binary", "/nonexistent/replay-probe"),
        ]
    )
    assert code == 1
    record = json.loads((destination / replay_probe_job.RECORD_NAME).read_text())
    assert record["record_type"] == "replay-probe" and record["measurement"] is False
    assert record["outcome"] == "refused"
    assert "derived from fixture" in record["reasons"][0]
    assert record["replay_evidence"]["readiness"] is None
    assert "probe_argv" not in record


def test_the_toolbox_recipe_does_not_carry_the_probe() -> None:
    """The probe lives in its own image so no toolbox slice, and no case id, moves."""
    toolbox = (ROOT / "benchmark/build/Dockerfile").read_text()
    assert "probe" not in toolbox
    recipe = (ROOT / "benchmark/probe/Dockerfile").read_text()
    assert "ARG TOOLBOX_IMAGE" in recipe and "FROM ${TOOLBOX_IMAGE}" in recipe
