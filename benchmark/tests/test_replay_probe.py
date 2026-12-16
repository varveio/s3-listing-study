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
from benchmark.plan import Plan, late_registrations_for, load_late_registrations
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
FOURCAST = {"worker_page": 85.0, "pivot_probe": 35.0, "structure_probe": 37.0}
FOURCAST_X2 = {shape: 2 * deadline for shape, deadline in FOURCAST.items()}
DESIGN = replay_probe.design(
    target_concurrency=4,
    deadlines_ms=FOURCAST,
    warmup_s=0.5,
    start_stagger_ms=10,
    min_observations=20,
    floor_s=1,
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
# Stage sizing


def test_stages_are_sized_to_reach_every_minimum_at_the_served_deadlines() -> None:
    """FourCast's deadlines: an 8:1:1 serial cycle averages 75.2 ms, 94 ms with the
    1.25 latency factor, so 10.6 requests a second and 1.06 of each minority
    shape; 1.5 x 200 of them take 282 s, rounded up to 290."""
    sized = replay_probe.design(
        target_concurrency=64,
        deadlines_ms=FOURCAST,
        warmup_s=10,
        start_stagger_ms=100,
        min_observations=200,
    )
    assert sized["duration_s"]["mixed"] == {"serial": 290.0, "half": 60.0, "target": 60.0}
    assert sized["duration_s"]["worker_page"] == {"serial": 60.0, "half": 60.0, "target": 60.0}
    assert sized["sized_for"]["deadlines_ms"] == FOURCAST
    assert replay_probe.planned_seconds(sized) == 1070.0
    with pytest.raises(replay_probe.ProbeError, match="needs 290 s"):
        replay_probe.design(
            target_concurrency=64,
            deadlines_ms=FOURCAST,
            warmup_s=10,
            start_stagger_ms=100,
            min_observations=200,
            max_stage_s=200,
        )
    with pytest.raises(replay_probe.ProbeError, match="at least 4"):
        replay_probe.design(
            target_concurrency=3,
            deadlines_ms=FOURCAST,
            warmup_s=10,
            start_stagger_ms=0,
            min_observations=1,
        )


def test_stage_sizing_is_exact_at_its_boundaries() -> None:
    """61/35/37 ms at 8:1:1 needs exactly 210 s, and 9:1:1 at 218/218/220 ms
    exactly the 900 s cap: neither may be rounded past it."""
    at_61 = replay_probe.design(
        target_concurrency=64,
        deadlines_ms={"worker_page": 61.0, "pivot_probe": 35.0, "structure_probe": 37.0},
        warmup_s=10,
        start_stagger_ms=100,
        min_observations=200,
    )
    assert at_61["duration_s"]["mixed"]["serial"] == 210.0
    at_cap = replay_probe.design(
        target_concurrency=64,
        deadlines_ms={"worker_page": 218.0, "pivot_probe": 218.0, "structure_probe": 220.0},
        warmup_s=10,
        start_stagger_ms=100,
        min_observations=200,
        mix={"worker_page": 9, "pivot_probe": 1, "structure_probe": 1},
    )
    assert at_cap["duration_s"]["mixed"]["serial"] == 900.0


# ---------------------------------------------------------------------------
# Acceptance


def meters(
    shape_count: float,
    shape_sum: float,
    http_count: float,
    errors: int = 0,
    *,
    timed: float | None = None,
    overruns: int | None = None,
) -> dict[str, Any]:
    document: dict[str, Any] = {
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
                "count": http_count if timed is None else timed,
                "sum_ms": 100.0 * http_count,
            },
            {"name": replay.REQUEST_COUNTER, "type": "counter", "tags": {}, "count": http_count},
            {"name": replay.ERROR_COUNTER, "type": "counter", "tags": {}, "count": errors},
        ]
    }
    if overruns is not None:
        document["meters"].append(
            {
                "name": replay.INJECT_OVERRUN_COUNTER,
                "type": "counter",
                "tags": {"shape": "worker_page"},
                "count": overruns,
            }
        )
    return document


SECOND = 1_000_000_000
LATENCY = {"min": 100.2, "median": 101.0, "p90": 104.0, "p99": 110.0, "max": 115.0}


def stage(load: str, **overrides: Any) -> dict[str, Any]:
    """One worker-page stage at a 100 ms deadline that should pass every default.

    The opening scrape runs from 0 to 1 s, the CPU baseline is at 1 s, load
    from 1 s to 11 s, the closing CPU reading at 11 s, its scrape after. 500
    requests were sent in the window and 2 after it.
    """
    workers = {"serial": 1, "half": 2, "target": 4}[load]
    clean = {"count": 500, "errors": 0, "mismatches": 0, "new_connections": 0}
    shape = {**clean, "latency_ms": dict(LATENCY)}
    shape.update(overrides.pop("shape", {}))
    document = {
        "phase": "worker_page",
        "load": load,
        "concurrency": workers,
        "achieved_mean_concurrency": workers * 0.99,
        "start_ns": 1 * SECOND,
        "drained_ns": 11 * SECOND,
        "warmup": {**clean, "count": 50, "new_connections": workers},
        "shapes": {"worker_page": shape},
        "all": dict(clean),
        "run": {**clean, "count": 502},
        "sent": {"worker_page": 502},
        "sent_after_stop": 2,
        "unsolicited_at_close": 0,
        "reopened_connections": 0,
        "workers_without_warmup": 0,
        "workers_not_measured": 0,
        "at_start": {
            "cpu_at_ns": 1 * SECOND,
            "cpu_seconds": 1.0,
            "server": {"start_ns": 0, "end_ns": SECOND - 1, "body": meters(0, 0, 0)},
        },
        "at_end": {
            "cpu_at_ns": 11 * SECOND,
            "cpu_seconds": 5.0,
            "server": {
                "start_ns": 11 * SECOND + 1,
                "end_ns": 12 * SECOND,
                "body": meters(502, 251.0, 502),
            },
        },
    }
    document.update(overrides)
    return document


def summary(*stages: dict[str, Any], phases: Any = None) -> dict[str, Any]:
    one_phase = {
        **DESIGN,
        "phases": phases or [{"name": "worker_page", "mix": {"worker_page": 1}}],
    }
    return {"plan": {"header": {"design": one_phase}}, "runtime": {"num_cpu": 2}, "stages": stages}


DEADLINE = {"worker_page": 100.0}


def ended(**fields: object) -> dict[str, Any]:
    return {"at_end": {**stage("target")["at_end"], **fields}}


def opened(**fields: object) -> dict[str, Any]:
    return {"at_start": {**stage("target")["at_start"], **fields}}


def shaped(**fields: object) -> dict[str, Any]:
    return {"shape": fields}


def scraped(body: dict[str, Any]) -> dict[str, Any]:
    """The closing boundary with another metrics document."""
    return ended(server={**stage("target")["at_end"]["server"], "body": body})


def without(field: str) -> dict[str, Any]:
    return {field: None}


RUN = {"count": 502, "errors": 0, "mismatches": 0, "new_connections": 0}


@pytest.mark.parametrize(
    ("overrides", "deadlines", "verdict"),
    [
        ({}, DEADLINE, "pass"),
        # Checks that fail.
        (shaped(latency_ms=dict.fromkeys(LATENCY, 2.0)), DEADLINE, "fail"),  # no hold
        (shaped(latency_ms={**LATENCY, "p99": 130.0, "max": 130.0}), DEADLINE, "fail"),
        ({"run": {**RUN, "errors": 1}}, DEADLINE, "fail"),  # an error after the window
        ({"warmup": {**RUN, "mismatches": 1, "new_connections": 4}}, DEADLINE, "fail"),
        ({"reopened_connections": 1}, DEADLINE, "fail"),
        # Workers that missed a run are a concurrency shortfall, and the
        # connections they did not open are not reopenings.
        ({"workers_not_measured": 1, "run": {**RUN, "new_connections": 0}}, DEADLINE, "fail"),
        ({"workers_without_warmup": 2}, DEADLINE, "fail"),
        ({"unsolicited_at_close": 1}, DEADLINE, "fail"),
        ({"achieved_mean_concurrency": 3.0}, DEADLINE, "fail"),
        (scraped(meters(502, 251.0, 502, errors=1)), DEADLINE, "fail"),
        # Measured saturation: 17 CPU-seconds over 10 s on 2 CPUs is 85%.
        (ended(cpu_seconds=18.0), DEADLINE, "void"),
        # Unreadable CPU evidence is insufficient, not saturation.
        (ended(cpu_seconds=None), DEADLINE, "insufficient"),
        (ended(cpu_seconds=0.5), DEADLINE, "insufficient"),  # the counter went backwards
        (ended(cpu_at_ns=None), DEADLINE, "insufficient"),
        (opened(cpu_at_ns=SECOND // 2), DEADLINE, "insufficient"),  # inside the scrape
        # Server evidence that is missing or does not add up.
        (ended(server=None), DEADLINE, "insufficient"),
        (scraped({}), DEADLINE, "insufficient"),
        (scraped(meters(400, 200.0, 502)), DEADLINE, "insufficient"),  # does not reconcile
        (scraped(meters(502, 251.0, 502, timed=1)), DEADLINE, "insufficient"),
        (scraped(meters(502.5, 251.0, 502)), DEADLINE, "insufficient"),
        (scraped(meters(502, 251.0, 502, overruns=503)), DEADLINE, "insufficient"),
        # A summary that does not add up, or is partial.
        (shaped(count=19), DEADLINE, "insufficient"),
        (shaped(count=999_999), DEADLINE, "insufficient"),
        ({"sent_after_stop": 1}, DEADLINE, "insufficient"),
        (shaped(latency_ms={**LATENCY, "p99": -1.0}), DEADLINE, "insufficient"),
        (shaped(latency_ms={**LATENCY, "median": float("nan")}), DEADLINE, "insufficient"),
        ({"concurrency": 1, "achieved_mean_concurrency": 1.0}, DEADLINE, "insufficient"),
        ({"achieved_mean_concurrency": 9.0}, DEADLINE, "insufficient"),
        (without("run"), DEADLINE, "insufficient"),
        (without("achieved_mean_concurrency"), DEADLINE, "insufficient"),
        (without("drained_ns"), DEADLINE, "insufficient"),
        ({}, {}, "insufficient"),
    ],
)  # fmt: skip
def test_acceptance_never_passes_on_a_failed_requirement_or_unusable_evidence(
    overrides: dict[str, Any], deadlines: dict[str, float], verdict: str
) -> None:
    target = stage("target", **overrides)
    result = replay_probe.acceptance(
        summary(stage("serial"), stage("half"), target), deadlines, server_cpus={0}
    )
    rows = {row["load"]: row for row in result["rows"]}
    assert rows["target"]["verdict"] == verdict, rows["target"]["reasons"]
    assert rows["serial"]["verdict"] == ("pass" if deadlines else "insufficient")
    assert result["overall"] == verdict
    assert result["tolerances"]["median_low"] == 0.98


@pytest.mark.parametrize(
    "broken",
    [
        {"stages": "x"},
        summary(stage("serial"), stage("half"), stage("target"), stage("target")),
        summary(stage("serial"), phases=[{"name": "worker_page"}]),
        summary(stage("serial"), phases=[{"name": "worker_page", "mix": {}}]),
        summary(stage("serial"), phases=[{"name": "a", "mix": {"worker_page": 1}}] * 2),
    ],
)
def test_a_summary_that_cannot_be_read_is_insufficient_and_never_raises(
    broken: dict[str, Any],
) -> None:
    result = replay_probe.acceptance(broken, DEADLINE)
    assert result["overall"] == "insufficient"


def test_the_accept_command_reads_a_cut_short_summary_as_insufficient(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    whole = json.dumps(summary(stage("serial"), stage("half"), stage("target")))
    cut = tmp_path / "summary.json"
    cut.write_text(whole[: len(whole) // 2])
    code = replay_probe.main(["accept", str(cut), "--deadlines-ms", "worker_page=100", "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out)["overall"] == "insufficient"


def test_the_stagger_must_fit_inside_the_warm_up_and_the_shortest_sized_stage() -> None:
    def sized(warmup_s: float, stagger_ms: float, floor_s: float) -> dict[str, Any]:
        return replay_probe.design(
            target_concurrency=4,
            deadlines_ms=FOURCAST,
            warmup_s=warmup_s,
            start_stagger_ms=stagger_ms,
            min_observations=1,
            floor_s=floor_s,
        )

    with pytest.raises(replay_probe.ProbeError, match="inside the warm-up"):
        sized(1, 120_000, 60)
    with pytest.raises(replay_probe.ProbeError, match="shortest measured stage"):
        sized(20, 12_000, 2)  # stages round up to 10 s
    # Two seconds fits a five-second warm-up and ten-second stages, whatever
    # the floor below them.
    assert sized(5, 2_000, 10)["start_stagger_ms"] == 2_000


def test_a_missing_stage_is_a_row_and_each_row_reports_this_stage() -> None:
    short = stage("serial", at_start={**stage("serial")["at_start"], "proc_stat": ["cpu0 1 2"]})
    result = replay_probe.acceptance(summary(short, stage("target")), DEADLINE, server_cpus={0})
    rows = {row["load"]: row for row in result["rows"]}
    assert rows["half"]["verdict"] == "insufficient"
    assert result["overall"] == "insufficient"
    assert rows["serial"]["server"]["shape_mean_ms"] == 0.5
    assert rows["serial"]["server_cpu_fraction"] is None  # a short /proc/stat line
    assert rows["serial"]["client_cpu_fraction"] == 0.2
    assert set(result["ratios"]["worker_page/worker_page"]) == {"serial", "half", "target"}


def scrape_with_errors(count: int) -> dict[str, Any]:
    meter = {"name": replay.ERROR_COUNTER, "type": "counter", "tags": {}, "count": count}
    return {"metrics": {"meters": [meter]}}


# An interrupted run whose server counted 27,904 5xx answers.
FIVE_XX = {"before": scrape_with_errors(0), "after": scrape_with_errors(27_904)}


def record(grade: str = "TIMING_VALID", **changes: Any) -> dict[str, Any]:
    rows = [{"verdict": "pass", "checks": {"clean": True}}] * 3
    document: dict[str, Any] = {
        "outcome": "complete",
        "replay_refusals": [],
        "server_grade": {"state": grade},
        "acceptance": {"rows": rows},
    }
    document.update(changes)
    return document


def rows(*verdicts: str, clean: bool = True, slow: bool = True) -> dict[str, Any]:
    """Rows of these verdicts; a fail row fails latency unless ``slow`` is false."""

    def checks(verdict: str) -> dict[str, bool]:
        return {"clean": clean, "median_within": not (verdict == "fail" and slow)}

    return {"rows": [{"verdict": v, "checks": checks(v)} for v in verdicts]}


def test_a_correctness_only_failure_is_not_also_a_latency_failure() -> None:
    wrong_answers = record(acceptance=rows("pass", "fail", clean=False, slow=False))
    assert replay_probe.qualification_outcome(wrong_answers)["applies"] == ["correctness_failure"]
    interrupted = record(outcome="failed", acceptance=None, replay_evidence=FIVE_XX)
    assert replay_probe.qualification_outcome(interrupted)["applies"] == [
        "correctness_failure",
        "invalid_evidence",
    ]


@pytest.mark.parametrize(
    ("evidence", "outcome"),
    [
        (record(), "qualified"),
        (record("INSUFFICIENT_EVIDENCE"), "invalid_evidence"),
        (record("NOT_APPLICABLE"), "invalid_evidence"),
        (record(server_grade=None), "invalid_evidence"),
        (record(replay_refusals=["x"]), "invalid_evidence"),
        (record(outcome="refused", acceptance=None), "invalid_evidence"),
        (record(acceptance=rows()), "invalid_evidence"),
        (record(acceptance=rows("pass", "insufficient")), "invalid_evidence"),
        (record(acceptance="garbage"), "invalid_evidence"),
        (record(acceptance=rows("pass", "fail", clean=False)), "correctness_failure"),
        (record("NOT_APPLICABLE", acceptance=rows("fail", clean=False)), "correctness_failure"),
        (record(acceptance=rows("pass", "void")), "client_saturation"),
        (record("PRESSURE_DEGRADED"), "server_pressure"),
        (record("CAPACITY_FAILED", acceptance=rows("pass", "fail")), "server_pressure"),
        (record(acceptance=rows("pass", "fail")), "latency_failure"),
        # Independent evidence of a failure survives an interrupted run.
        (
            record(outcome="failed", acceptance=None, request_failures={"errors": 3}),
            "correctness_failure",
        ),
        (record(outcome="failed", acceptance=None, replay_evidence=FIVE_XX), "correctness_failure"),
    ],
)  # fmt: skip
def test_every_record_lands_in_exactly_one_ordered_outcome(
    evidence: dict[str, Any], outcome: str
) -> None:
    result = replay_probe.qualification_outcome(evidence)
    assert result["outcome"] == outcome
    assert result["outcome"] in replay_probe.OUTCOMES


# ---------------------------------------------------------------------------
# The job


# The Go canary's fixture digest, read from the plan rather than loading it at
# import, which would load every capsule while the suite is collected.
CANARY_FIXTURE_SHA256 = next(
    line.split(":", 1)[1].strip()
    for line in REPLAY_CANARY.read_text().splitlines()
    if line.strip().startswith("fixture_sha256:")
)
CANARY_DEADLINES = {"worker_page": 85.0, "pivot_probe": 35.0, "structure_probe": 37.0}


def injected_canary(tmp_path: Path) -> Path:
    """The Go canary plan with the FourCast deadlines injected: a probe qualifies a treatment."""
    text = REPLAY_CANARY.read_text().replace(
        "  latency_model: none\n",
        "  latency_model:\n"
        "    deadlines_ms: {worker_page: 85, pivot_probe: 35, structure_probe: 37}\n"
        "    scale: 1.0\n"
        "    jitter: none\n",
    )
    # The copy is a new plan at other bytes, so the committed canary's exemption from
    # tools registered after it does not carry over: the copy excludes them itself.
    late = late_registrations_for(Plan.load(REPLAY_CANARY), load_late_registrations())
    assert (
        text.rstrip().splitlines()[-1].startswith("  - {tool: ")
    )  # the exclude block ends the file
    text = (
        text.rstrip()
        + "".join(
            f"\n  - {{tool: {entry.tool}, reason: registered after the canary was written}}"
            for entry in late
        )
        + "\n"
    )
    path = tmp_path / "injected" / REPLAY_CANARY.name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    return path


def probe_plan(
    path: Path,
    *,
    fixture_sha256: str,
    layout: str = "parts",
    deadlines: dict[str, float] = CANARY_DEADLINES,
    min_observations: int = 1,
) -> Path:
    body = b'{"id":"x"}\n'
    sized = replay_probe.design(
        target_concurrency=4,
        deadlines_ms=deadlines,
        warmup_s=1,
        start_stagger_ms=10,
        min_observations=min_observations,
        floor_s=1,
    )
    header = {
        "schema": replay_probe.PLAN_SCHEMA,
        "fixture_sha256": fixture_sha256,
        "fixture_layout": layout,
        "design": sized,
        "body_sha256": hashlib.sha256(body).hexdigest(),
    }
    path.write_bytes(json.dumps(header).encode() + b"\n" + body)
    return path


def image_document(**overrides: str) -> dict[str, str]:
    images = image_set_document()
    return {
        "schema": replay_probe_job.IMAGE_SCHEMA,
        "image_uri": "registry/probe@sha256:" + "b" * 64,
        "toolbox_image_uri": str(images["image_uri"]),
        "sources_sha256": "c" * 64,
        "harness_revision": str(images["harness_revision"]),
        **overrides,
    }


def render_arguments(tmp_path: Path, label: str, *, plan: str = "", **image: str) -> list[str]:
    images = tmp_path / "images.json"
    images.write_text(json.dumps(image_set_document()))
    probe_image = tmp_path / "probe-image.json"
    probe_image.write_text(json.dumps(image_document(**image)))
    if not plan:
        plan = str(probe_plan(tmp_path / "plan.jsonl", fixture_sha256=CANARY_FIXTURE_SHA256))
    return [
        "render",
        *("--plan", str(injected_canary(tmp_path)), "--case", label, "--suite", SUITE),
        *("--image-set", str(images), "--probe-image", str(probe_image)),
        *("--probe-plan", plan, "--probe-plan-uri", "gs://results/probe/plan.jsonl"),
        *("--destination", "gs://results/probe/run-1"),
        *("--project", "p", "--location", "us-east1", "--results-bucket", "results"),
        *("--anonymous-worker-sa", "anon@example.test"),
        *("--authenticated-worker-sa", "auth@example.test"),
    ]


def case_request(tmp_path: Path, tool: str) -> tuple[dict[str, Any], str]:
    plan = Plan.load(injected_canary(tmp_path))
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
    request, label = case_request(tmp_path, "s7cmd")
    assert replay_probe_job.main(render_arguments(tmp_path, label)) == 0
    probe = json.loads(capsys.readouterr().out)
    before = request["taskGroups"][0]["taskSpec"]["runnables"]
    after = probe["taskGroups"][0]["taskSpec"]["runnables"]
    changed = [n for n, (old, new) in enumerate(zip(before, after, strict=True)) if old != new]
    assert changed == [len(before) - 1]
    subject, original = after[-1]["container"], before[-1]["container"]
    assert subject["imageUri"] == "registry/probe@sha256:" + "b" * 64
    assert subject["commands"][0] == "run"
    revision = subject["commands"][subject["commands"].index("--expect-harness-revision") + 1]
    assert revision == image_set_document()["harness_revision"]
    assert subject["options"] == original["options"]
    assert probe["allocationPolicy"] == request["allocationPolicy"]
    for key in ("computeResource", "maxRunDuration"):
        assert probe["taskGroups"][0]["taskSpec"][key] == request["taskGroups"][0]["taskSpec"][key]


@pytest.mark.parametrize(
    ("tool", "case", "message"),
    [
        ("s3p", {}, "auth role"),
        ("s7cmd", {"toolbox_image_uri": "registry/other@sha256:" + "e" * 64}, "derives from"),
        ("s7cmd", {"harness_revision": "e" * 40}, "was built at"),
        ("s7cmd", {"image_uri": "registry/probe@sha256:" + "a" * 64}, "toolbox itself"),
        ("s7cmd", {"plan": "other-fixture"}, "derived from fixture"),
        ("s7cmd", {"plan": "other-deadlines"}, "sized for deadlines"),
        ("s7cmd", {"plan": "too-long"}, "does not fit"),
    ],
)
def test_a_probe_job_refuses_what_it_cannot_honestly_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    tool: str,
    case: dict[str, str],
    message: str,
) -> None:
    _request, label = case_request(tmp_path, tool)
    image = dict(case)
    plan = image.pop("plan", "")
    fixture = CANARY_FIXTURE_SHA256
    if plan == "other-fixture":
        plan = str(probe_plan(tmp_path / "other.jsonl", fixture_sha256="f" * 64))
    elif plan == "other-deadlines":
        plan = str(
            probe_plan(tmp_path / "other.jsonl", fixture_sha256=fixture, deadlines=FOURCAST_X2)
        )
    elif plan == "too-long":
        plan = str(
            probe_plan(tmp_path / "long.jsonl", fixture_sha256=fixture, min_observations=300)
        )
    code = replay_probe_job.main(render_arguments(tmp_path, label, plan=plan, **image))
    assert code == 2
    assert message in capsys.readouterr().err


def worker_arguments(tmp_path: Path, plan: Path, **overrides: str) -> list[str]:
    (case,) = Plan.load(injected_canary(tmp_path)).cases_for("s7cmd")
    assert case.replay is not None
    metadata = tmp_path / "image-metadata.json"
    metadata.write_text(
        json.dumps({"harness_revision": "d" * 40, "toolbox_manifest_sha256": "9" * 64})
    )
    values = {
        "--replay-config": case.replay.canonical_json(),
        "--bucket": "b",
        "--vcpus": "8",
        "--machine-type": "n4-standard-8",
        "--image": "i",
        "--case": "s7cmd:x",
        "--plan-uri": str(plan),
        "--plan-sha256": hashlib.sha256(plan.read_bytes()).hexdigest(),
        "--timeout": "60",
        "--output": str(tmp_path / "work/probe"),
        "--destination": str(tmp_path / "published"),
        "--expect-harness-revision": "d" * 40,
        "--expect-toolbox-manifest-sha256": "9" * 64,
        "--image-metadata": str(metadata),
        "--probe-binary": "/nonexistent/replay-probe",
        **overrides,
    }
    return ["run", *(item for pair in values.items() for item in pair)]


def published_record(tmp_path: Path) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(
        (tmp_path / "published" / replay_probe_job.RECORD_NAME).read_text()
    )
    return record


@pytest.mark.parametrize(
    ("setup", "outcome", "message"),
    [
        ("other-fixture", "refused", "derived from fixture"),
        ("other-image", "refused", "this image carries toolbox"),
        ("staging-error", "refused", "NotFound"),
        ("not-an-object", "refused", "not a s3-listing-study/replay-probe-plan/2 object"),
        ("acceptance-error", "failed", "evaluating the evidence failed"),
    ],
)
def test_every_worker_outcome_publishes_a_probe_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setup: str, outcome: str, message: str
) -> None:
    fixture = CANARY_FIXTURE_SHA256
    plan = probe_plan(tmp_path / "plan.jsonl", fixture_sha256=fixture)
    overrides: dict[str, str] = {}
    if setup == "other-fixture":
        plan = probe_plan(tmp_path / "plan.jsonl", fixture_sha256="f" * 64)
    elif setup == "other-image":
        overrides["--expect-harness-revision"] = "e" * 40
    elif setup == "staging-error":

        class NotFound(Exception):  # the storage client's own error type, not OSError
            pass

        def missing(*_args: object) -> Path:
            raise NotFound("gs://results/probe/plan.jsonl")

        monkeypatch.setattr(replay_probe_job, "_stage_plan", missing)
    elif setup == "not-an-object":
        plan.write_bytes(b"[1, 2]\n" + plan.read_bytes().partition(b"\n")[2])
    elif setup == "acceptance-error":

        def drove(
            _args: object, _config: object, _plan: object, output: Path, *_rest: object
        ) -> int:
            (output / "probe").mkdir()
            (output / "probe" / "summary.json").write_text("{}")
            return 0

        def broken(*_args: object, **_kwargs: object) -> dict[str, Any]:
            raise RuntimeError("boom")

        monkeypatch.setattr(replay_probe_job, "_drive", drove)
        monkeypatch.setattr(replay_probe, "acceptance", broken)
    assert replay_probe_job.main(worker_arguments(tmp_path, plan, **overrides)) == 1
    record = published_record(tmp_path)
    assert record["record_type"] == "replay-probe" and record["measurement"] is False
    assert record["outcome"] == outcome
    assert any(message in reason for reason in record["reasons"]), record["reasons"]
    assert record["qualification"]["outcome"] == "invalid_evidence"
    if outcome == "refused":
        assert record["replay_evidence"]["readiness"] is None
        assert "probe_argv" not in record


def test_the_toolbox_recipe_does_not_carry_the_probe() -> None:
    """The probe lives in its own image so no toolbox slice, and no case id, moves."""
    toolbox = (ROOT / "benchmark/build/Dockerfile").read_text()
    assert "probe" not in toolbox
    recipe = (ROOT / "benchmark/probe/Dockerfile").read_text()
    assert "ARG TOOLBOX_IMAGE" in recipe and "FROM ${TOOLBOX_IMAGE}" in recipe


GENERATED_PLAN = ROOT / "benchmark/probe/testdata/generated-plan.jsonl"


def test_the_probe_reads_the_plans_this_generator_writes(tmp_path: Path) -> None:
    """benchmark/probe parses this committed plan in its own tests; it must stay what the
    generator writes, or the two languages have drifted (the fixture digest aside, which
    depends on the Parquet writer's bytes)."""
    fixture = write_parts(tmp_path / "fixture", [(key, "OBJECT") for key in KEYS[-20:]])
    counts = {"worker_page": 2, "pivot_probe": 3, "structure_probe": 3}
    data = replay_probe.generate_plan(fixture, seed=3, run_design=DESIGN, counts=counts)
    header, _, body = data.partition(b"\n")
    committed_header, _, committed_body = GENERATED_PLAN.read_bytes().partition(b"\n")
    assert body == committed_body
    assert {**json.loads(header), "fixture_sha256": ""} == {
        **json.loads(committed_header),
        "fixture_sha256": "",
    }
