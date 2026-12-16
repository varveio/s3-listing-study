"""``campaign decide``: the screening rules, over campaigns this file invents.

Every bucket, attempt, count, wall time and memory figure here is invented.
The golden test builds a two-rung campaign (an addendum in its first rung)
whose cells exercise every rule-1 class, then asserts the whole record against
``golden/decide-synthetic-campaign.json``. The other tests reproduce, one each,
the ways a plausible input could otherwise produce a wrong decision.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

import benchmark.campaign as campaign
import benchmark.decide as decide
import benchmark.ledger as ledger
from benchmark import replay
from benchmark.contract import TOOLBOX_TOOLS, registered_tool_slice
from benchmark.plan import Case

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "golden" / "decide-synthetic-campaign.json"
CAMPAIGN = ROOT / "benchmark/plans/campaigns/screen-2026-12.campaign.yaml"
GO_IMAGE = "ghcr.io/varveio/swath-replay@" + next(iter(replay.APPROVED_GO_REPLAY_IMAGES))
SUITE = "synthetic"
START_MS = 1_800_000_000_000

# --------------------------------------------------------------------------- unit: rule 1

STAGED = 2500
JOB = decide.ProviderJob("SUCCEEDED", Decimal(600), False, None)


def view(**changes: Any) -> decide.AttemptView:
    """A passing, bound, TIMING_VALID attempt with its provider record."""
    base = decide.AttemptView(
        attempt_id="tool.aaaaaaaaaaaa.s1",
        case_id="tool.aaaaaaaaaaaa",
        attempt=1,
        state="SUCCEEDED",
        machine_type="n4-highcpu-8",
        location="us-east1",
        container_memory_gb=8,
        recorded_at="2026-01-01T00:00:00+00:00",
        settled_at="2026-01-01T00:10:00+00:00",
        max_run_s=3005,
        provider=JOB,
        evidence_state="RESULT_BOUND",
        evidence_source="test",
        fields=decide.FIVE_FIELDS,
        replay_state="COMPLETE",
        timing="TIMING_VALID",
        exit_code=0,
        worker_exit=0,
        timed_out=False,
        subject_started=True,
        row_count=STAGED,
        wall_seconds=10.0,
        max_rss_kb=1000,
        shape_requests={"worker_page": 3.0},
        non_2xx=0.0,
        http_5xx=0.0,
        worker_page_deadline_ms=85.0,
    )
    return replace(base, **changes)


FAILED = decide.ProviderJob("FAILED", Decimal(600), False, None)
PREEMPTED = decide.ProviderJob("FAILED", Decimal(600), True, None)


@pytest.mark.parametrize(
    ("changes", "cls", "reason"),
    [
        ({}, decide.PASS, "pass"),
        ({"row_count": STAGED - 1}, decide.TOOL_RESULT, "failed-check"),
        ({"row_count": None}, decide.TOOL_RESULT, "failed-check"),
        # Rule 1 needs COMPLETE replay evidence; a live-S3 row's "-" is not it.
        ({"replay_state": "-"}, decide.TOOL_RESULT, "failed-check"),
        ({"timed_out": True, "exit_code": 124}, decide.TOOL_RESULT, "failed-check"),
        (
            {"timed_out": True, "exit_code": 124, "timing": "INSUFFICIENT_EVIDENCE"},
            decide.TOOL_RESULT,
            "failed-check",
        ),
        (
            {"timed_out": True, "exit_code": 124, "timing": "PRESSURE_DEGRADED"},
            decide.UNRESOLVED,
            decide.PRESSURE_TIMEOUT,
        ),
        (
            {"state": "FAILED", "provider": PREEMPTED, "evidence_state": "MISSING_EVIDENCE"},
            decide.UNRESOLVED,
            decide.SPOT_PREEMPTION,
        ),
        (
            {"state": "FAILED", "provider": FAILED, "evidence_state": "MISSING_EVIDENCE"},
            decide.INCONCLUSIVE,
            "MISSING_EVIDENCE",
        ),
        ({"replay_state": "REFUSED"}, decide.UNRESOLVED, decide.INSTRUMENT_REFUSAL),
        (
            {"subject_started": False, "instrument_failure": "readiness 'failed'"},
            decide.UNRESOLVED,
            decide.INSTRUMENT_REFUSAL,
        ),
        # The capsule's own setup failed: the tool's result, REFUSED meters or not.
        (
            {"subject_started": False, "replay_state": "REFUSED", "exit_code": 1},
            decide.TOOL_RESULT,
            "subject-not-started",
        ),
        ({"evidence_state": "RESULT_MISMATCH"}, decide.INCONCLUSIVE, "RESULT_MISMATCH"),
        ({"evidence_state": decide.NOT_READ}, decide.UNDETERMINED, "evidence-not-read"),
        ({"provider": None}, decide.UNDETERMINED, "no-provider-record"),
        ({"provider": FAILED}, decide.UNDETERMINED, "provider-record"),
        ({"state": "RUNNING"}, decide.UNDETERMINED, "not-settled"),
        ({"state": "NOT_CREATED", "provider": None}, decide.INCONCLUSIVE, "MISSING_EVIDENCE"),
    ],
)
def test_rule_one_classes_each_outcome(changes: dict[str, Any], cls: str, reason: str) -> None:
    got = decide.classify(view(**changes), STAGED)
    assert (got.cls, got.reason) == (cls, reason)


CONFIG = decide.Configuration("tool", "m", (), "a" * 64)


@pytest.mark.parametrize(
    ("attempts", "outcome", "deciding"),
    [
        ([view()], decide.PASS, 1),
        ([view(row_count=1)], decide.TOOL_RESULT, 1),
        ([view(evidence_state="RESULT_MISMATCH")], decide.CELL_REPLACEMENT_OWED, None),
        ([view(evidence_state="RESULT_MISMATCH"), view(attempt=2)], decide.PASS, 2),
        (
            [view(replay_state="REFUSED"), view(attempt=2, replay_state="REFUSED")],
            decide.CELL_UNRESOLVED,
            None,
        ),
        (
            [view(replay_state="REFUSED"), view(attempt=2, state="RUNNING")],
            decide.UNDETERMINED,
            None,
        ),
        # A failed s1 and a later passing attempt: never a pass.
        ([view(row_count=1), view(attempt=2)], decide.UNDETERMINED, None),
        # A gap in the ordinals is an incomplete history, whatever survives.
        ([view(row_count=1), view(attempt=3)], decide.UNDETERMINED, None),
        ([view(attempt=2)], decide.UNDETERMINED, None),
        # A third attempt is never promoted.
        (
            [
                view(replay_state="REFUSED"),
                view(attempt=2, replay_state="REFUSED"),
                view(attempt=3),
            ],
            decide.UNDETERMINED,
            None,
        ),
    ],
)
def test_a_cell_reads_its_whole_history_and_one_replacement(
    attempts: list[decide.AttemptView], outcome: str, deciding: int | None
) -> None:
    cell = decide.resolve_cell("r", CONFIG, attempts, STAGED)
    assert cell.outcome == outcome
    assert (None if cell.deciding is None else cell.deciding.attempt) == deciding


# --------------------------------------------------------------------------- unit: rules 2 and 3


def rung(
    name: str, rows: int | None, *, deadline: float | None = 85.0, selection: bool = True
) -> decide.Rung:
    note = "test"
    staged = decide.StagedCount(rows, "manifest" if rows else "undetermined", note)
    return decide.Rung(decide.RungSpec(name, selection, ()), [], staged, deadline)


def passed(**changes: Any) -> decide.Cell:
    return decide.resolve_cell("r", CONFIG, [view(**changes)], STAGED)


@pytest.mark.parametrize(
    ("rss", "verdict"),
    [
        # 8 GiB = 8,388,608 KiB; the target doubles N, so the projection is 2 x rss.
        (3_355_443, decide.ADVANCE),  # 79.99999 %
        (3_355_444, decide.CONFIRM_ONCE),  # 80.00002 %
        (4_194_304, decide.CONFIRM_ONCE),  # exactly 100 %
        (4_194_305, decide.NO_FURTHER_SPEND),  # 100.00002 %
    ],
)
def test_rule_two_is_exact_at_both_boundaries(rss: int, verdict: str) -> None:
    entry = decide.rule2(passed(max_rss_kb=rss), STAGED, rung("n", 2 * STAGED))
    assert entry["verdict"] == verdict


def test_rule_two_does_not_guess() -> None:
    target = rung("n", 2 * STAGED)
    assert "undetermined" in decide.rule2(passed(container_memory_gb=None), STAGED, target)
    assert "undetermined" in decide.rule2(passed(), STAGED, rung("n", None))
    assert "undetermined" in decide.rule2(passed(row_count=1), STAGED, target)


SERIAL = decide.SerialMode(("claim",), {"pivot_probe": 0, "structure_probe": 0})


def test_rule_three_projects_a_consistent_chain_to_each_target() -> None:
    # 3 pages in 0.75 s at 85 ms: h = 165 ms; 5 pages at 90 ms: 1.275 s.
    entry = decide.rule3(
        passed(wall_seconds=0.75), SERIAL, STAGED, False, [rung("n", 5000, deadline=90.0)]
    )
    assert entry["h_ms"] == 165.0
    assert entry["projections"][0]["projected_seconds"] == 1.3
    assert "not a row" in entry["label"]


@pytest.mark.parametrize(
    "changes",
    [
        {"timing": "PRESSURE_DEGRADED"},
        {"shape_requests": {"worker_page": 4.0}},
        {"shape_requests": {"worker_page": 3.0, "structure_probe": 1.0}},
        {"non_2xx": 1.0},
        {"non_2xx": None},
        {"http_5xx": 1.0},
        {"worker_page_deadline_ms": None},
    ],
)
def test_rule_three_refuses_what_contradicts_the_chain(changes: dict[str, Any]) -> None:
    entry = decide.rule3(passed(**changes), SERIAL, STAGED, False, [rung("n", 9000)])
    assert "not_projected" in entry


def test_rule_three_binds_each_projection_to_its_own_size() -> None:
    """Each size is judged as itself: withheld at a size rule 2 refuses and every larger one."""
    cell = passed(max_rss_kb=2 * 1024 * 1024)  # 25 % of 8 GiB at N
    sizes = [3, 5, 4, 6]  # 75 %, 125 % (refused), 100 % (confirm), 150 %
    targets = [rung("same-name", n * STAGED) for n in sizes]
    entry = decide.rule3(cell, SERIAL, STAGED, True, targets)
    assert ["projected_seconds" in p for p in entry["projections"]] == [True, False, True, False]


# --------------------------------------------------------------------------- unit: standing


def terms(**changes: Any) -> decide.Campaign:
    base = decide.Campaign(
        path=Path("c.yaml"),
        sha256="0" * 64,
        name="c",
        draw_seed=7,
        ceiling_usd=Decimal(10),
        ceiling_attempts=3,
        allowance_s=600,
        categories={"cat": frozenset({decide.ModeRef("tool", "m")})},
        assisted=frozenset(),
        rungs=(),
        set_aside=(),
        bound_keys=(),
    )
    return replace(base, **changes)


def with_cells(r: decide.Rung, *cells: decide.Cell) -> decide.Rung:
    for cell in cells:
        r.cells.setdefault(cell.configuration, []).append(cell)
    return r


def test_two_cells_for_one_configuration_withhold_its_category() -> None:
    first = with_cells(rung("one", STAGED), passed())
    other = decide.resolve_cell("two", CONFIG, [view(case_id="tool.bbbbbbbbbbbb")], STAGED)
    second = with_cells(rung("two", STAGED), passed(), other)
    standing = decide.walk(CONFIG, [first, second], terms())
    assert standing.state == decide.UNDETERMINED
    chosen = decide.selection([first, second], terms(), {CONFIG: standing})
    assert "withheld" in chosen["categories"]["cat"]


def test_a_stop_is_irreversible_and_a_later_cell_contradicts_it() -> None:
    first = with_cells(rung("one", STAGED), passed(row_count=1))
    second = with_cells(rung("two", STAGED), passed())
    assert decide.walk(CONFIG, [first, second], terms()).state == decide.UNDETERMINED
    assert decide.walk(CONFIG, [first, rung("two", STAGED)], terms()).stop == "rule-1"


def test_a_new_tool_version_is_a_new_configuration_with_its_own_history() -> None:
    """Cells at another tool slice never inherit a history; without a first-rung cell of
    their own (an addendum) they decide nothing."""
    newer = replace(CONFIG, tool_slice="b" * 64)
    first = with_cells(rung("one", STAGED), passed())
    second = with_cells(rung("two", STAGED), decide.resolve_cell("two", newer, [view()], STAGED))
    assert decide.walk(newer, [first, second], terms()).state == decide.UNDETERMINED


def test_an_entitled_configuration_missing_from_a_run_rung_needs_a_recorded_spend_stop() -> None:
    other = decide.Configuration("tool", "m", (("k", "1"),), "a" * 64)
    first = with_cells(
        rung("one", STAGED), passed(), decide.resolve_cell("one", other, [view()], STAGED)
    )
    second = with_cells(rung("two", STAGED), decide.resolve_cell("two", other, [view()], STAGED))
    assert decide.walk(CONFIG, [first, second], terms()).state == decide.UNDETERMINED
    stop = decide.SetAside("tool", "m", {}, "two", "the reserve did not fit")
    standing = decide.walk(CONFIG, [first, second], terms(set_aside=(stop,)))
    assert (standing.state, standing.stop) == (decide.OUT, "spend-ceiling")


# --------------------------------------------------------------------------- unit: inputs


def write(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document) if path.suffix == ".json" else yaml.safe_dump(document))
    return path


def job_record(
    name: str, state: str, create: str, end: str, preempted: bool = False
) -> dict[str, Any]:
    event = f"Job state is set from RUNNING to {state} for job {name}."
    if preempted:
        event += ' "Task state is updated ... due to Spot VM preemption with exit code 50001."'
    return {
        "name": name,
        "createTime": create,
        "status": {"state": state, "statusEvents": [{"eventTime": end, "description": event}]},
    }


def test_provider_records_reconcile_only_when_they_agree(tmp_path: Path) -> None:
    a = job_record(
        "projects/p/locations/l/jobs/a", "SUCCEEDED", "2026-01-01T00:00:00Z", "2026-01-01T00:10:00Z"
    )
    b = job_record(
        "projects/p/locations/l/jobs/b", "SUCCEEDED", "2026-01-01T00:10:00Z", "2026-01-01T00:00:00Z"
    )
    conflict = {**a, "status": {**a["status"], "state": "FAILED"}}
    conflict["status"]["statusEvents"] = [
        {"eventTime": "2026-01-01T00:10:00Z", "description": "to FAILED"}
    ]
    jobs = decide.load_provider_jobs(
        [write(tmp_path / "1.json", [a, b]), write(tmp_path / "2.json", [a])]
    )
    assert jobs["projects/p/locations/l/jobs/a"].seconds == Decimal(600)
    assert jobs["projects/p/locations/l/jobs/b"].problem is not None  # runs backwards
    jobs = decide.load_provider_jobs([write(tmp_path / "3.json", [a, conflict])])
    assert jobs["projects/p/locations/l/jobs/a"].problem is not None


RATES = decide.SpotRates({"n4-highcpu-8": Decimal("3.60")}, "us-east1", "test")  # USD 0.001/s


def test_the_ceiling_is_compared_exactly() -> None:
    """6,395.0004 s spent plus a 3,605 s reserve is USD 10.0000004: over a USD 10 ceiling."""
    spent = view(provider=decide.ProviderJob("SUCCEEDED", Decimal("6395.0004"), False, None))
    proposed = [decide.ProposedJob("p", "n4-highcpu-8", "us-east1", 3005)]
    record = decide.spend([spent], proposed, RATES, terms())
    assert record["fits_usd"] is False
    on_the_line = view(provider=decide.ProviderJob("SUCCEEDED", Decimal("6395"), False, None))
    assert decide.spend([on_the_line], proposed, RATES, terms())["fits_usd"] is True


def test_spend_needs_a_provider_record_a_rate_and_the_region() -> None:
    assert decide.spend([view(provider=None)], [], RATES, terms())["fits"] is None
    assert decide.spend([view(machine_type="other")], [], RATES, terms())["fits"] is None
    assert decide.spend([view(location="us-west2")], [], RATES, terms())["fits"] is None
    long = view(provider=decide.ProviderJob("SUCCEEDED", Decimal(4000), False, None))
    assert decide.spend([long], [], RATES, terms())["overran_reserve"] == [long.attempt_id]


@pytest.mark.parametrize(
    ("document", "override", "match"),
    [
        ({"per_hour": {"n4-highcpu-8": -1}}, [], "positive"),
        ({"per_hour": {"n4-highcpu-8": 0}}, [], "positive"),
        ({"per_hour": {"n4-highcpu-8": ".nan"}}, [], "finite"),
        ({"currency": "EUR"}, [], "currency USD"),
        ({"spot_rates_version": 2}, [], "spot_rates_version"),
        ({}, ["n4-highcpu-8=-0.5"], "positive"),
        ({}, ["n4-highcpu-8"], "MACHINE=USD"),
    ],
)
def test_spot_rates_are_finite_positive_usd(
    tmp_path: Path, document: dict[str, Any], override: list[str], match: str
) -> None:
    base = {
        "spot_rates_version": 1,
        "as_of": "2026-01-01",
        "region": "us-east1",
        "currency": "USD",
        "source": "test",
        "per_hour": {"n4-highcpu-8": 0.2},
    }
    path = write(tmp_path / "rates.yaml", {**base, **document})
    with pytest.raises(decide.DecideError, match=match):
        decide.load_spot_rates(path, override)


def dry_line(job: str, provisioning: str = "SPOT") -> str:
    request = {
        "allocationPolicy": {
            "instances": [
                {"policy": {"machineType": "n4-highcpu-8", "provisioningModel": provisioning}}
            ],
            "location": {"allowedLocations": ["zones/us-east1-b"]},
        },
        "taskGroups": [{"taskSpec": {"maxRunDuration": "3005s"}}],
    }
    return f"{job}.s1 {job}-s1 {json.dumps(request)}"


def closing(attempts: int, slots: int = 0) -> str:
    return f"campaign: {attempts} plan row(s) expand to {attempts} attempt(s) and {slots} slot(s)"


@pytest.mark.parametrize(
    ("lines", "match"),
    [
        ([dry_line("a")], "closing count"),
        ([dry_line("a"), closing(2)], "closing count"),
        ([dry_line("a"), closing(1, 1)], "closing count"),
        ([dry_line("a"), "slot g/1 t m p awaiting x", closing(1)], "neither"),
        ([dry_line("a", "STANDARD"), closing(1)], "Spot"),
        ([dry_line("a"), dry_line("a"), closing(2)], "twice"),
    ],
)
def test_a_dry_run_proposal_must_be_whole(tmp_path: Path, lines: list[str], match: str) -> None:
    path = tmp_path / "dry.txt"
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(decide.DecideError, match=match):
        decide.proposed_from_dry_run(path)


# --------------------------------------------------------------------------- a synthetic campaign

FIRST = "synthetic-first"
SECOND = "synthetic-second"
CELL_TOOLS = (
    "aws-cli",
    "minio-mc",
    "s3-fast-list",
    "s5cmd",
    "rclone",
    "s7cmd",
    "ps3",
    "s3p",
    "swath",
)


def manifest(rows: int) -> bytes:
    part = {"path": "data/part-0.parquet", "bytes": 1, "sha256": "c" * 64, "rows": rows}
    return json.dumps({"format": "seekparquet", "parts": [part]}).encode()


def plan_doc(
    bucket: str, rows: int, worker_page: int, tools: dict[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    serial_box = {"vcpus": 4, "memory_gb": 8, "container_memory_gb": 2, "replay_vcpus": 1}
    for cases in tools.values():
        for case in cases:
            case["purpose"] = "diagnostic"
            if case.pop("serial", False):
                case.update(serial_box)
    return {
        "spec_version": 3,
        "bucket": bucket,
        "region": "us-east-1",
        "auth_role": "public-read",
        "replay": {
            "capacity_status": "uncalibrated",
            "server_implementation": "go",
            "server_image_uri": GO_IMAGE,
            "fixture_uri": f"gs://fixtures/{bucket}/manifest.json",
            "fixture_sha256": hashlib.sha256(manifest(rows)).hexdigest(),
            "serving_mode": "sorted",
            "latency_model": {
                "deadlines_ms": {
                    "worker_page": worker_page,
                    "pivot_probe": 35,
                    "structure_probe": 37,
                },
                "scale": 1.0,
                "jitter": "none",
            },
        },
        "defaults": {
            "reps": 1,
            "timeout_s": 1800,
            "vcpus": 8,
            "memory_gb": 16,
            "subject_vcpus": 2,
            "container_memory_gb": 8,
            "replay_vcpus": 4,
            "replay_memory_gb": 4,
            "replay_parquet_connections": 64,
            "replay_max_concurrent_requests": 4096,
            "replay_prefetch": True,
            "replay_prefetch_max_windows": 192,
            "replay_heap_percent": 75,
            "replay_list_index": True,
        },
        "tools": {tool: {"cases": cases} for tool, cases in tools.items()},
        "exclude": [
            {"tool": tool, "reason": "not in this invented rung"}
            for tool in sorted(TOOLBOX_TOOLS - set(tools) - {"s4cmd"})
        ],
    }


DEFAULTS = [
    {"tool": "rclone", "mode": "recursive-walk", "knobs": {"concurrency": 8}, "source": "invented"},
    {
        "tool": "s7cmd",
        "mode": "recursive-tsv-nosort",
        "knobs": {"concurrency": 64, "parallel_depth": 2},
        "source": "invented",
    },
    {"tool": "ps3", "mode": "list", "knobs": {"prefix_count": 500}, "source": "invented"},
    {"tool": "s3p", "mode": "ls-raw", "knobs": {"concurrency": 100}, "source": "invented"},
    {"tool": "swath", "mode": "list-tsv", "knobs": {"concurrency": 64}, "source": "invented"},
]


def write_plan(directory: Path, document: dict[str, Any], decisions: dict[str, Any]) -> Path:
    path = write(directory / f"{document['bucket']}.yaml", document)
    write(
        decide.decisions_path_for(path),
        {
            "decisions_version": 2,
            "campaign": "synthetic",
            "plan": path.name,
            "plan_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            **decisions,
        },
    )
    return path


def write_campaign(tmp_path: Path) -> Path:
    first = write_plan(
        tmp_path / "first",
        plan_doc(
            FIRST,
            2500,
            85,
            {
                "aws-cli": [{"mode": "s3api-v2-text", "serial": True}],
                "minio-mc": [{"mode": "recursive-json", "serial": True}],
                "s3-fast-list": [{"mode": "list", "serial": True}],
                "s5cmd": [{"mode": "recursive-with-dirs", "serial": True}],
                "rclone": [
                    {"mode": "recursive-walk", "concurrency": 8},
                    {"mode": "recursive-walk", "concurrency": 64},
                ],
                "s7cmd": [
                    {
                        "mode": "recursive-tsv-nosort",
                        "concurrency": 16,
                        "config": {"parallel_depth": 2},
                    },
                    {
                        "mode": "recursive-tsv-nosort",
                        "concurrency": 64,
                        "config": {"parallel_depth": 2},
                    },
                ],
                "ps3": [
                    {"mode": "list", "config": {"prefix_count": 500}},
                    {"mode": "list", "config": {"prefix_count": 5000}},
                ],
                "s3p": [
                    {"mode": "ls-raw", "concurrency": 16},
                    {"mode": "ls-raw", "concurrency": 100},
                ],
                "swath": [
                    {"mode": "list-tsv", "concurrency": 16},
                    {"mode": "list-tsv", "concurrency": 64},
                ],
            },
        ),
        {
            "staged_count": {"rows": 2500, "source": "manifest", "exclusions": []},
            "accumulating": [
                {"tool": "s3-fast-list", "mode": "list", "basis": "invented"},
                {"tool": "rclone", "mode": "recursive-walk", "basis": "invented"},
            ],
            "serial": [
                {"tool": t, "mode": m, "claims": ["invented-claim"]}
                for t, m in (
                    ("aws-cli", "s3api-v2-text"),
                    ("minio-mc", "recursive-json"),
                    ("s3-fast-list", "list"),
                    ("s5cmd", "recursive-with-dirs"),
                )
            ],
            "defaults": DEFAULTS,
        },
    )
    addendum = write_plan(
        tmp_path / "first-addendum",
        plan_doc(
            FIRST,
            2500,
            85,
            {
                "s7cmd": [
                    {
                        "mode": "recursive-tsv-nosort",
                        "concurrency": 64,
                        "config": {"parallel_depth": 4},
                    }
                ],
            },
        ),
        {"staged_count": {"rows": 2500, "source": "manifest"}, "defaults": DEFAULTS[1:2]},
    )
    second = write_plan(
        tmp_path / "second",
        plan_doc(
            SECOND,
            5000,
            90,
            {
                "rclone": [{"mode": "recursive-walk", "concurrency": 8}],
                "s7cmd": [
                    {
                        "mode": "recursive-tsv-nosort",
                        "concurrency": 16,
                        "config": {"parallel_depth": 2},
                    },
                    {
                        "mode": "recursive-tsv-nosort",
                        "concurrency": 64,
                        "config": {"parallel_depth": 2},
                    },
                ],
                "s3p": [
                    {"mode": "ls-raw", "concurrency": 16},
                    {"mode": "ls-raw", "concurrency": 100},
                ],
                "swath": [
                    {"mode": "list-tsv", "concurrency": 16},
                    {"mode": "list-tsv", "concurrency": 64},
                ],
            },
        ),
        {
            "staged_count": {
                "rows": 5000,
                "source": "manifest",
                "exclusions": [
                    {"tool": "rclone", "mode": "recursive-walk", "rows": 1, "reason": "one marker"}
                ],
            },
            "accumulating": [{"tool": "rclone", "mode": "recursive-walk", "basis": "invented"}],
            "defaults": [d for d in DEFAULTS if d["tool"] != "ps3"],
        },
    )
    return write(
        tmp_path / "synthetic.campaign.yaml",
        {
            "campaign_version": 1,
            "name": "synthetic",
            "methodology": "invented",
            "draw_seed": 20261216,
            "ceiling_usd": 25,
            "ceiling_attempts": 100,
            "provisioning_allowance_s": 600,
            "categories": {
                "prefix": [
                    {"tool": "rclone", "mode": "recursive-walk"},
                    {"tool": "s7cmd", "mode": "recursive-tsv-nosort"},
                    {"tool": "ps3", "mode": "list"},
                ],
                "range": [{"tool": "s3p", "mode": "ls-raw"}, {"tool": "swath", "mode": "list-tsv"}],
            },
            "assisted": [],
            "rungs": [
                {"name": "first", "kind": "selection", "plans": [str(first), str(addendum)]},
                {"name": "second", "kind": "selection", "plans": [str(second)]},
            ],
            "rung_bound_config_keys": [],
            "set_aside_by_spend_ceiling": [],
        },
    )


def scrape(bucket: str, uptime: int, counts: dict[str, Any]) -> dict[str, Any]:
    """One Go v0.6.0 /metrics scrape carrying the meters decide and the report read."""

    def counter(name: str, count: float, **tags: str) -> dict[str, Any]:
        return {"name": name, "type": "counter", "tags": tags, "count": float(count)}

    def gauge(name: str, value: float, **tags: str) -> dict[str, Any]:
        return {"name": name, "type": "gauge", "tags": tags, "value": float(value)}

    shapes = counts.get("shapes", {})
    meters = [
        counter(replay.REQUEST_COUNTER, sum(n for n, _ms, _o in shapes.values())),
        counter(replay.ERROR_COUNTER, counts.get("5xx", 0)),
        counter(replay.LIST_INDEX_SKIPS_COUNTER, 0),
        *(
            counter(replay.LIST_INDEX_DECLINES_COUNTER, 0, reason=r)
            for r in replay.LIST_INDEX_DECLINE_REASONS
        ),
        *(
            {
                "name": replay.REQUEST_LATENCY_TIMER,
                "type": "timer",
                "tags": {"shape": s},
                "count": shapes.get(s, (0, 0, 0))[0],
                "sum_ms": float(shapes.get(s, (0, 0, 0))[0] * shapes.get(s, (0, 0, 0))[1]),
            }
            for s in replay.INJECT_SHAPES
        ),
        *(
            counter(replay.INJECT_OVERRUN_COUNTER, shapes.get(s, (0, 0, 0))[2], shape=s)
            for s in replay.INJECT_SHAPES
        ),
        gauge("swath.replay.delimiter.index.build.groups", 1, outcome="indexed"),
        gauge("swath.replay.delimiter.index.build.groups", 0, outcome="skipped"),
        gauge("swath.replay.delimiter.index.build.groups", 0, outcome="failed"),
        gauge("swath.replay.delimiter.index.build.pages", 1),
        gauge("swath.replay.delimiter.index.entries", 1),
        gauge("swath.replay.delimiter.index.bytes", 10),
        gauge("swath.replay.delimiter.index.max_bytes", 67108864),
        gauge("swath.replay.delimiter.index.budget_exhausted", 0),
        {
            "name": replay.LIST_INDEX_BUILD_LATENCY_TIMER,
            "type": "timer",
            "tags": {},
            "count": 1,
            "sum_ms": 1.0,
        },
        counter(decide.STATUS_METER, counts.get("2xx", 0), protocol="s3", status_class="2xx"),
        counter(decide.STATUS_METER, counts.get("4xx", 0), protocol="s3", status_class="4xx"),
    ]
    serving = {
        "latency_injection": "shape",
        "max_concurrent_requests": 4096,
        "response_buffer_budget": 268435456,
        "max_response_bytes": 67108864,
        "protocols": ["s3"],
        "bucket": bucket,
        "fixture_identity": "f" * 64,
    }
    return {
        "observed_at": "2026-01-01T00:00:00+00:00",
        "metrics": {
            "schema_version": 2,
            "serving_mode": "SORTED",
            "serving": serving,
            "uptime_ms": uptime,
            "sampled_at_epoch_ms": START_MS + uptime,
            "meters": meters,
        },
    }


def write_result(
    attempt: ledger.Attempt,
    *,
    rows: int | None,
    wall: float = 30.0,
    rss: int = 100_000,
    exit_code: int = 0,
    timed_out: bool = False,
    pages: int = 3,
    mean_ms: float = 85.5,
    overruns: int = 0,
    four_xx: int = 0,
    config: dict[str, Any] | None = None,
    readiness_failed: bool = False,
    setup_failed: bool = False,
) -> None:
    prefix = Path(attempt.result_prefix)
    prefix.mkdir(parents=True, exist_ok=True)
    counts = {"shapes": {"worker_page": (pages, mean_ms, overruns)}, "2xx": pages, "4xx": four_xx}
    evidence: dict[str, Any] = {
        "readiness": {"state": "ready"},
        "warmup": None,
        "before": scrape(attempt.target_bucket, 1000, {}),
        "samples": [],
        "resource_samples": [{"server_cpuset_utilization": 0.1}] * 6,
        "after": scrape(attempt.target_bucket, 1000 + int(wall * 1000), counts),
        "errors": [],
    }
    result: dict[str, Any] = {
        "attempt_id": attempt.attempt_id,
        "case_id": attempt.case_id,
        "group_id": attempt.group_id,
        "job_name": attempt.job_name,
        "tool": attempt.tool,
        "mode": json.loads(attempt.config)["mode"],
        "bucket": attempt.target_bucket,
        "region": attempt.target_region,
        "prefix": attempt.target_prefix,
        "auth_role": attempt.auth_role,
        "image": attempt.image_uri,
        "image_set_sha256": attempt.image_set_sha256,
        "config": config or json.loads(attempt.config),
        "replay": json.loads(str(attempt.replay)),
        "replay_evidence": evidence,
        "declared_resources": {
            "machine_type": attempt.machine_type,
            "vcpus": attempt.vcpus,
            "memory_gb": attempt.memory_gb,
            "container_memory_gb": attempt.container_memory_gb,
        },
        "evidence_profile": "minimal-replay",
        "setup": None,
        "product_error": None,
        "stdout": None,
        "stderr": {"name": "stderr.log.gz", "size_bytes": 20, "sha256": None},
    }
    if readiness_failed or setup_failed:
        if readiness_failed:
            evidence.update(
                readiness={"state": "failed"},
                before=None,
                after=None,
                errors=[{"phase": "readiness", "error": "refused"}],
            )
        else:
            evidence.update(readiness=None, before=None, after=None, resource_samples=[])
            result["setup"] = {"exit_code": 1}
        result.update(
            exit_code=14 if readiness_failed else 1,
            worker_exit_code=14 if readiness_failed else 1,
            timed_out=False,
            execution=None,
            wall_seconds=None,
            max_rss_kb=None,
            row_count=None,
            row_count_error=None,
            product=None,
        )
    else:
        result.update(
            exit_code=exit_code,
            worker_exit_code=0,
            timed_out=timed_out,
            wall_seconds=wall,
            max_rss_kb=rss,
            row_count=None if timed_out or exit_code else rows,
            row_count_error=None,
            execution={
                "timed_out": timed_out,
                "subreaper_enabled": True,
                "process_tree_clean": True,
                "process_group_empty": True,
                "descendants_empty": True,
                "max_rss_kb": rss,
                "elapsed_ns": round(wall * 1e9),
                "cgroup": {"oom_delta": 0, "oom_kill_delta": 0},
            },
            product={
                "artifact": "listing",
                "name": "native/listing.txt.gz",
                "channel": "stdout",
                "size_bytes": 10,
                "sha256": None,
            },
        )
    (prefix / "result.json").write_text(json.dumps(result))


class Ledger:
    """A synthetic campaign ledger with the provider's record of each job."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
        self.jobs: list[dict[str, Any]] = []
        self.clock = 0

    def attempt(self, plan_path: Path, tool: str, state: str, **config: Any) -> ledger.Attempt:
        plan = campaign.load_campaign_plan(plan_path)
        case = next(
            c
            for c in plan.cases
            if c.tool == tool and all(dict(c.config).get(k) == v for k, v in config.items())
        )
        return self.journal(plan_path, case, state)

    def journal(
        self, plan_path: Path, case: Case, state: str, purpose: str | None = None
    ) -> ledger.Attempt:
        plan = campaign.load_campaign_plan(plan_path)
        tool_slice = registered_tool_slice(case.tool) or "a" * 64
        case_id, inputs = campaign.case_identity(
            case,
            auth_role=case.auth_role,
            target_bucket=plan.bucket,
            target_region=plan.region,
            location="us-east1",
            tool_slice=tool_slice,
            platform="b" * 64,
        )

        def build(ordinal: int) -> tuple[ledger.Attempt, str]:
            attempt_id = f"{case_id}.s{ordinal}"
            request = {
                "allocationPolicy": {
                    "instances": [{"policy": {"machineType": case.resources.machine_type}}]
                },
                "taskGroups": [{"taskSpec": {"maxRunDuration": "3005s"}}],
            }
            return (
                ledger.Attempt(
                    case_id=case_id,
                    attempt=ordinal,
                    case_inputs=inputs,
                    group_id="g1",
                    tool=case.tool,
                    auth_role=case.auth_role,
                    executor=campaign.EXECUTOR,
                    location="us-east1",
                    machine_type=case.resources.machine_type,
                    vcpus=case.resources.vcpus,
                    memory_gb=case.resources.memory_gb,
                    container_memory_gb=case.resources.container_memory_gb,
                    heap_percent=75,
                    timeout_s=case.timeout_s,
                    target_bucket=plan.bucket,
                    target_region=plan.region,
                    target_prefix="",
                    config=json.dumps(dict(case.config), sort_keys=True, separators=(",", ":")),
                    input_artifact_sha256=None,
                    produced_by=None,
                    tool_slice_sha256=tool_slice,
                    platform_sha256="b" * 64,
                    image_uri="registry/toolbox@sha256:" + "c" * 64,
                    image_set_sha256="d" * 64,
                    executor_env='{"project":"p"}',
                    service_account="worker@example.iam.gserviceaccount.com",
                    secret_resource=None,
                    job_name=campaign.job_name_for(SUITE, case_id, ordinal),
                    result_prefix=str(self.tmp_path / "evidence" / attempt_id),
                    purpose=purpose or case.purpose,
                    statistic=case.statistic,
                    origin="planned" if ordinal == 1 else "retry",
                    replay=None if case.replay is None else case.replay.canonical_json(),
                ),
                json.dumps(request),
            )

        attempt, _ = ledger.journal_intent(
            con=self.con, case_id=case_id, case_inputs=inputs, build=build, repeat=True
        )
        ledger.set_state(self.con, attempt.attempt_id, state)
        if state in ("SUCCEEDED", "FAILED"):
            self.record(attempt, state)
        return attempt

    def record(
        self, attempt: ledger.Attempt, state: str, *, preempted: bool = False, seconds: int = 600
    ) -> None:
        self.jobs = [j for j in self.jobs if not j["name"].endswith("/" + attempt.job_name)]
        start = self.clock
        self.clock += 60
        create = f"2026-01-01T{start // 3600:02d}:{start // 60 % 60:02d}:00Z"
        end_s = start + seconds
        end = f"2026-01-01T{end_s // 3600:02d}:{end_s // 60 % 60:02d}:{end_s % 60:02d}Z"
        name = f"projects/p/locations/us-east1/jobs/{attempt.job_name}"
        self.jobs.append(job_record(name, state, create, end, preempted))


def build_campaign(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    campaign_path = write_campaign(tmp_path)
    first = tmp_path / "first" / f"{FIRST}.yaml"
    addendum = tmp_path / "first-addendum" / f"{FIRST}.yaml"
    second = tmp_path / "second" / f"{SECOND}.yaml"
    book = Ledger(tmp_path)

    def run(
        plan: Path,
        tool: str,
        state: str = "SUCCEEDED",
        result: dict[str, Any] | None = None,
        **config: Any,
    ) -> ledger.Attempt:
        attempt = book.attempt(plan, tool, state, **config)
        write_result(attempt, **{"rows": 2500 if plan != second else 5000, **(result or {})})
        return attempt

    # First rung. Serial chains: a consistent TIMING_VALID chain; one with an
    # answer outside 2xx; one also accumulating, over its ceiling at the second
    # rung; one still running.
    run(first, "aws-cli", result={"wall": 0.75})
    run(first, "minio-mc", result={"wall": 0.6, "four_xx": 1})
    run(first, "s3-fast-list", result={"wall": 0.6, "rss": 1_200_000})
    book.attempt(first, "s5cmd", "RUNNING")
    # Prefix discovery: a pass that confirms once at the second rung; a count
    # mismatch; an inconclusive attempt then its replacement; a pass that the
    # second rung lacks; a provider-confirmed preemption then a pressure
    # timeout; the capsule's own setup failing.
    run(first, "rclone", result={"rss": 3_565_159}, concurrency=8)
    run(first, "rclone", result={"rows": 2499}, concurrency=64)
    # The first attempt's evidence names another config: RESULT_MISMATCH.
    other = {"mode": "recursive-tsv-nosort", "concurrency": 32, "parallel_depth": 2}
    run(first, "s7cmd", result={"config": other}, concurrency=16, parallel_depth=2)
    run(first, "s7cmd", concurrency=16, parallel_depth=2)
    run(first, "s7cmd", concurrency=64, parallel_depth=2)
    preempted = book.attempt(first, "ps3", "FAILED", prefix_count=500)
    book.record(preempted, "FAILED", preempted=True, seconds=300)
    run(
        first,
        "ps3",
        result={"timed_out": True, "exit_code": 124, "wall": 1800.0, "pages": 100, "overruns": 5},
        prefix_count=500,
    )
    run(first, "ps3", "FAILED", result={"setup_failed": True}, prefix_count=5000)
    # Range splitting: a readiness refusal then its replacement, and passes.
    run(first, "s3p", "FAILED", result={"readiness_failed": True}, concurrency=16)
    run(first, "s3p", concurrency=16)
    run(first, "s3p", concurrency=100)
    run(first, "swath", concurrency=16)
    run(first, "swath", concurrency=64)
    # The addendum: a missing result, its replacement still owed.
    book.attempt(addendum, "s7cmd", "FAILED", concurrency=64, parallel_depth=4)
    # A canary of a planned row is another treatment and supplies nothing.
    plan = campaign.load_campaign_plan(first)
    canary_case = next(
        c for c in plan.cases if c.tool == "swath" and dict(c.config)["concurrency"] == 64
    )
    book.journal(first, replace(canary_case, purpose="canary"), "SUCCEEDED", purpose="canary")
    # Second rung: everything except s7cmd at c64.
    run(second, "rclone", result={"rows": 4999}, concurrency=8)
    run(second, "s7cmd", concurrency=16, parallel_depth=2)
    for tool, width in (("s3p", 16), ("s3p", 100), ("swath", 16), ("swath", 64)):
        run(second, tool, concurrency=width)
    book.con.close()
    jobs = write(tmp_path / "jobs.json", book.jobs)
    manifests = tmp_path / "manifests"
    manifests.mkdir()
    (manifests / "first.json").write_bytes(manifest(2500))
    (manifests / "second.json").write_bytes(manifest(5000))
    return campaign_path, tmp_path / "campaign.db", jobs, manifests


def run_decide(tmp_path: Path, *extra: str) -> tuple[int, dict[str, Any] | None, str]:
    campaign_path, state, jobs, manifests = build_campaign(tmp_path)
    out = tmp_path / "decision.json"
    argv = [
        "--state",
        str(state),
        "decide",
        "--campaign",
        str(campaign_path),
        "--batch-jobs",
        str(jobs),
        "--fixture-manifest",
        str(manifests / "first.json"),
        "--fixture-manifest",
        str(manifests / "second.json"),
        *extra,
        "--json",
        str(out),
    ]
    code = campaign.main(argv)
    return code, json.loads(out.read_text()) if out.exists() else None, str(tmp_path)


def stable(record: dict[str, Any], tmp: str) -> dict[str, Any]:
    """The record with what moves with the checkout masked: the temporary directory, the
    campaign file's digest (it names that directory), tool slices and the case ids
    minted from them. Sorting by case id keeps its order, which starts at the tool."""
    text = json.dumps(record, sort_keys=True).replace(tmp, "<tmp>")
    text = re.sub(r'"sha256": "[0-9a-f]{64}"', '"sha256": "<sha256>"', text)
    text = re.sub(r"@[0-9a-f]{12}", "@<slice>", text)
    return dict(json.loads(re.sub(r"(?<=[a-z0-9]\.)[0-9a-f]{12}", "<id>", text)))


def test_the_synthetic_campaign_decision_record_is_golden(tmp_path: Path) -> None:
    code, record, tmp = run_decide(tmp_path)
    assert code == 0 and record is not None
    first, second = record["rungs"]
    outcomes = {c["configuration"].split(" @")[0]: c["outcome"] for c in first["cells"]}
    assert outcomes["ps3 list concurrency=256,prefix_count=500"] == decide.CELL_UNRESOLVED
    assert outcomes["ps3 list concurrency=256,prefix_count=5000"] == decide.TOOL_RESULT
    assert (
        outcomes["s7cmd recursive-tsv-nosort concurrency=64,parallel_depth=4"]
        == decide.CELL_REPLACEMENT_OWED
    )
    assert outcomes["s5cmd recursive-with-dirs"] == decide.UNDETERMINED
    classes = {a["class"] for c in first["cells"] for a in c["attempts"]}
    assert classes == {
        decide.PASS,
        decide.TOOL_RESULT,
        decide.UNRESOLVED,
        decide.INCONCLUSIVE,
        decide.UNDETERMINED,
    }
    assert len(record["inputs"]["rows_outside_the_campaign_plans"]) == 1  # the canary
    assert {c["outcome"] for c in second["cells"]} == {decide.PASS}  # rclone counts 4,999 of 5,000
    projected = {e["configuration"].split(" @")[0]: e for e in record["rule3_report_prose_inputs"]}
    assert projected["aws-cli s3api-v2-text"]["projections"][0]["projected_seconds"] == 1.3
    assert "not_projected" in projected["minio-mc recursive-json"]
    assert "not_projected" in projected["s3-fast-list list"]["projections"][0]
    chosen = record["selection"]["categories"]
    assert "withheld" in chosen["prefix"]  # the addendum's owed replacement, s7cmd c64's gap
    assert chosen["range"]["draw"]["case_ids"] and chosen["range"]["selected"].startswith(
        ("s3p", "swath")
    )
    assert record["spend"]["fits"] is True and len(record["spend"]["reserve"]) == 1  # s5cmd
    assert stable(record, tmp) == json.loads(GOLDEN.read_text())


def test_an_absent_ledger_is_an_error_unless_the_first_launch_is_declared(tmp_path: Path) -> None:
    campaign_path = write_campaign(tmp_path)
    argv = ["--state", str(tmp_path / "missing.db"), "decide", "--campaign", str(campaign_path)]
    assert campaign.main(argv) == 1
    sqlite3.connect(tmp_path / "exists.db").close()
    assert (
        campaign.main(
            [
                "--state",
                str(tmp_path / "exists.db"),
                "decide",
                "--campaign",
                str(campaign_path),
                "--first-launch",
            ]
        )
        == 1
    )


def test_a_replacement_is_proposed_only_where_rule_one_owes_one(tmp_path: Path) -> None:
    _code, record, _ = run_decide(tmp_path)
    assert record is not None
    cells = {c["configuration"].split(" @")[0]: c for c in record["rungs"][0]["cells"]}
    owed = cells["s7cmd recursive-tsv-nosort concurrency=64,parallel_depth=4"]["attempts"][0][
        "attempt_id"
    ]
    used = cells["ps3 list concurrency=256,prefix_count=500"]["attempts"][0]["attempt_id"]
    passing = cells["swath list-tsv concurrency=64"]["attempts"][0]["attempt_id"]
    campaign_path, state = tmp_path / "synthetic.campaign.yaml", tmp_path / "campaign.db"
    base = [
        "--state",
        str(state),
        "decide",
        "--campaign",
        str(campaign_path),
        "--batch-jobs",
        str(tmp_path / "jobs.json"),
        "--fixture-manifest",
        str(tmp_path / "manifests/first.json"),
        "--fixture-manifest",
        str(tmp_path / "manifests/second.json"),
    ]
    assert campaign.main([*base, "--propose-replacement", owed]) == 0
    for wrong in ([used], [passing], [owed, owed]):
        assert (
            campaign.main([*base, *(a for w in wrong for a in ("--propose-replacement", w))]) == 1
        )


# --------------------------------------------------------------------------- declarations


def test_campaign_and_plan_declarations_refuse_contradictions(tmp_path: Path) -> None:
    campaign_path = write_campaign(tmp_path)
    repo = Path("/")

    def load(document: dict[str, Any]) -> None:
        decide.load_campaign(write(tmp_path / "c.yaml", document), repo)

    good = yaml.safe_load(campaign_path.read_text())
    duplicate = {**good, "rungs": [good["rungs"][0], {**good["rungs"][1], "name": "first"}]}
    for bad, match in (
        (duplicate, "unique"),
        ({**good, "assisted": [{"tool": "swath", "mode": "list-tsv"}]}, "more than one"),
        ({**good, "ceiling_usd": -1}, "positive"),
        ({**good, "surprise": 1}, "unknown key"),
    ):
        with pytest.raises(decide.DecideError, match=match):
            load(bad)
    # A plan edited after its declarations is refused until they are reviewed.
    first = tmp_path / "first" / f"{FIRST}.yaml"
    first.write_text(first.read_text() + "\n# edited\n")
    with pytest.raises(decide.DecideError, match="written for plan bytes"):
        decide.load_decl(
            campaign.load_campaign_plan(first), decide.load_campaign(campaign_path, repo)
        )


def test_a_plan_outside_the_screen_contract_is_refused(tmp_path: Path) -> None:
    plan = campaign.load_campaign_plan(ROOT / "benchmark/plans/canaries/noaa-ghcn-pds.yaml")
    with pytest.raises(decide.DecideError, match="not a functional replay screen"):
        decide._screen_contract(plan)


def test_the_committed_campaign_states_the_methodologys_terms() -> None:
    """A drift guard: the 2026-12 campaign file and docs/methodology.md say the same."""
    methodology = (ROOT / "docs/methodology.md").read_text()
    terms_ = decide.load_campaign(CAMPAIGN, ROOT)
    assert f"random.Random({terms_.draw_seed}).choice" in methodology
    assert f"USD {terms_.ceiling_usd} or {terms_.ceiling_attempts} attempts" in methodology
    assert terms_.allowance_s == 600 and "ten-minute provisioning" in methodology
    for spec in terms_.rungs:
        for path in spec.plans:
            decide.load_decl(campaign.load_campaign_plan(path), terms_)
