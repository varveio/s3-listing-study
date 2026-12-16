"""``campaign decide``: the screening rules, from ledgers this file constructs.

Every attempt id, digest and value here is invented. The golden test rebuilds a
first-rung-like screen whose cells exercise every rule-1 class, then asserts the
whole decision record against ``golden/decide-synthetic-screen.json``.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import benchmark.campaign as campaign
import benchmark.decide as decide
import benchmark.ledger as ledger
from benchmark.contract import registered_tool_slice
from benchmark.plan import Case

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "golden" / "decide-synthetic-screen" / "decision.json"
GO_SCREEN = (
    ROOT / "benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml"
)

# A Java-era replay plan (no server_implementation): it loads against today's
# capsules, which is all decide needs, and its evidence is the plain counter and
# timer shape the report already binds without a Go metrics payload.
SYNTHETIC = Path(__file__).parent / "golden" / "decide-synthetic-screen"

STAGED = 2500
REQUEST = '{"taskGroups":[{"taskSpec":{"maxRunDuration":"3005s"}}]}'


# --------------------------------------------------------------------------- unit: rule 1


def view(**changes: Any) -> decide.AttemptView:
    """A passing, bound, TIMING_VALID attempt; each test changes what it is about."""
    base = decide.AttemptView(
        attempt_id="tool.aaaaaaaaaaaa.s1",
        case_id="tool.aaaaaaaaaaaa",
        attempt=1,
        group_id="g",
        tool="tool",
        config={"mode": "m"},
        state="SUCCEEDED",
        machine_type="n4-highcpu-8",
        container_memory_gb=8,
        recorded_at="2026-01-01T00:00:00+00:00",
        settled_at="2026-01-01T00:10:00+00:00",
        max_run_s=3005,
        evidence_state="RESULT_BOUND",
        evidence_source="test",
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
        http_errors=0.0,
        worker_page_deadline_ms=85.0,
        fields=decide.FIVE_FIELDS,
        preempted=False,
    )
    return replace(base, **changes)


@pytest.mark.parametrize(
    ("changes", "cls", "reason"),
    [
        ({}, decide.PASS, "pass"),
        ({"row_count": STAGED - 1}, decide.TOOL_RESULT, "failed-check"),
        ({"row_count": None}, decide.TOOL_RESULT, "failed-check"),
        ({"exit_code": 1}, decide.TOOL_RESULT, "failed-check"),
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
            {"timed_out": True, "exit_code": 124, "timing": "CAPACITY_FAILED"},
            decide.UNRESOLVED,
            decide.PRESSURE_TIMEOUT,
        ),
        (
            {"preempted": True, "evidence_state": "MISSING_EVIDENCE"},
            decide.UNRESOLVED,
            decide.SPOT_PREEMPTION,
        ),
        ({"replay_state": "REFUSED"}, decide.UNRESOLVED, decide.INSTRUMENT_REFUSAL),
        (
            {"subject_started": False, "instrument_errors": ("readiness: refused",)},
            decide.UNRESOLVED,
            decide.INSTRUMENT_REFUSAL,
        ),
        ({"subject_started": False}, decide.UNDETERMINED, "subject-not-started"),
        ({"evidence_state": "MISSING_EVIDENCE"}, decide.INCONCLUSIVE, "MISSING_EVIDENCE"),
        ({"evidence_state": "RESULT_MISMATCH"}, decide.INCONCLUSIVE, "RESULT_MISMATCH"),
        ({"evidence_state": decide.NOT_READ}, decide.UNDETERMINED, "evidence-not-read"),
        ({"state": "RUNNING"}, decide.UNDETERMINED, "not-settled"),
    ],
)
def test_rule_one_classifies_each_outcome_as_the_methodology_names_it(
    changes: dict[str, Any], cls: str, reason: str
) -> None:
    got = decide.classify(view(**changes), STAGED)
    assert (got.cls, got.reason) == (cls, reason)


def test_a_count_with_no_staged_count_is_undetermined_not_a_pass() -> None:
    assert decide.classify(view(), None).cls == decide.UNDETERMINED


CONFIG = decide.Configuration("tool", "m", ())


@pytest.mark.parametrize(
    ("attempts", "outcome", "deciding"),
    [
        ([view()], decide.CELL_PASS, 1),
        ([view(row_count=1)], decide.CELL_TOOL_RESULT, 1),
        ([view(evidence_state="MISSING_EVIDENCE")], decide.CELL_REPLACEMENT_OWED, None),
        ([view(evidence_state="MISSING_EVIDENCE"), view(attempt=2)], decide.CELL_PASS, 2),
        ([view(preempted=True), view(attempt=2, row_count=1)], decide.CELL_TOOL_RESULT, 2),
        (
            [view(preempted=True), view(attempt=2, replay_state="REFUSED")],
            decide.CELL_UNRESOLVED,
            None,
        ),
        ([view(preempted=True), view(attempt=2, state="RUNNING")], decide.CELL_UNDETERMINED, None),
        # A third attempt is outside rule 1: the second is the cell's last word.
        (
            [view(preempted=True), view(attempt=2, preempted=True), view(attempt=3)],
            decide.CELL_UNRESOLVED,
            None,
        ),
        # A conclusive first attempt is the cell's outcome whatever ran after it.
        ([view(row_count=1), view(attempt=2)], decide.CELL_TOOL_RESULT, 1),
    ],
)
def test_a_cell_uses_its_one_identical_replacement_and_no_more(
    attempts: list[decide.AttemptView], outcome: str, deciding: int | None
) -> None:
    cell = decide.resolve_cell(CONFIG, attempts, STAGED)
    assert cell.outcome == outcome
    assert (None if cell.deciding is None else cell.deciding.attempt) == deciding


# --------------------------------------------------------------------------- unit: rule 2


def passed(**changes: Any) -> decide.Cell:
    return decide.resolve_cell(CONFIG, [view(**changes)], STAGED)


@pytest.mark.parametrize(
    ("percent", "verdict"),
    [
        (79.9, decide.ADVANCE),
        (80.0, decide.CONFIRM_ONCE),
        (100.0, decide.CONFIRM_ONCE),
        (100.1, decide.NO_FURTHER_SPEND),
    ],
)
def test_rule_two_scales_through_zero_against_the_ceiling_in_kib(
    percent: float, verdict: str
) -> None:
    # 8 GiB is 8,388,608 KiB; doubling N doubles the figure.
    rss = math.ceil(8 * 1024 * 1024 * percent / 100 / 2)
    entry = decide.rule2(passed(max_rss_kb=rss), STAGED, [decide.NextRung("n", 2 * STAGED, None)])
    assert entry["projections"][0]["verdict"] == verdict


def test_rule_two_does_not_guess_without_a_ceiling_or_a_pass() -> None:
    target = [decide.NextRung("n", 2 * STAGED, None)]
    assert "undetermined" in decide.rule2(passed(container_memory_gb=None), STAGED, target)
    failed = decide.resolve_cell(CONFIG, [view(row_count=1)], STAGED)
    assert "undetermined" in decide.rule2(failed, STAGED, target)


# --------------------------------------------------------------------------- unit: rule 3

SERIAL = decide.SerialMode(
    decide.ModeRef("tool", "m"), ("claim",), {"pivot_probe": 0, "structure_probe": 0}
)


def test_rule_three_projects_from_a_consistent_timing_valid_chain() -> None:
    # The FourCast aws-cli arithmetic: 4,081,170 rows in 767.356511 s at 85 ms.
    n = 4_081_170
    cell = decide.resolve_cell(
        CONFIG,
        [view(row_count=n, wall_seconds=767.356511, shape_requests={"worker_page": 4082.0})],
        n,
    )
    entry = decide.rule3(
        cell, SERIAL, n, [decide.NextRung("nara", 13_540_310, 86.0)], accumulating=False
    )
    assert entry["h_ms"] == pytest.approx(102.985, abs=1e-3)
    assert entry["projections"][0]["projected_seconds"] == pytest.approx(2559.1, abs=0.1)
    assert "not a run" in entry["label"]


@pytest.mark.parametrize(
    "changes",
    [
        {"timing": "PRESSURE_DEGRADED"},
        {"shape_requests": {"worker_page": 4.0}},
        {"shape_requests": {"worker_page": 3.0, "structure_probe": 1.0}},
        {"http_errors": 1.0},
        {"http_errors": None},
        {"worker_page_deadline_ms": None},
    ],
)
def test_rule_three_refuses_what_contradicts_the_chain_model(changes: dict[str, Any]) -> None:
    entry = decide.rule3(
        passed(**changes), SERIAL, STAGED, [decide.NextRung("n", 9000, 85.0)], accumulating=False
    )
    assert "not_projected" in entry and "projections" not in entry


def test_rule_three_does_not_project_an_accumulating_mode_to_a_size_rule_two_refuses() -> None:
    cell = passed(max_rss_kb=4 * 1024 * 1024)  # half the 8 GiB ceiling
    entry = decide.rule3(
        cell,
        SERIAL,
        STAGED,
        [decide.NextRung("small", STAGED, 85.0), decide.NextRung("large", 4 * STAGED, 85.0)],
        accumulating=True,
    )
    small, large = entry["projections"]
    assert "projected_seconds" in small and "not_projected" in large


# --------------------------------------------------------------------------- unit: spend

RATES = decide.SpotRates({"n4-highcpu-8": 3.6}, "test rates")  # USD 0.001 a second
TERMS = decide.Campaign(
    draw_seed=1, ceiling_usd=10.0, ceiling_attempts=3, provisioning_allowance_s=600
)


def test_the_reserve_holds_max_run_plus_the_allowance_for_outstanding_and_proposed() -> None:
    settled = view(provider_interval_s=1000.0)  # USD 1
    outstanding = view(attempt_id="o.s1", state="RUNNING", max_run_s=3005)  # USD 3.605
    proposed = [decide.ProposedJob("p", "n4-highcpu-8", 3005)]  # USD 3.605
    record = decide.spend([settled, outstanding], proposed, RATES, TERMS)
    assert (record["spent_usd"], record["reserve_usd"]) == (1.0, 7.21)
    assert record["fits"] is True
    record = decide.spend([settled, outstanding], proposed * 2, RATES, TERMS)
    assert (record["fits_usd"], record["fits_attempts"], record["fits"]) == (False, False, False)


def test_spend_without_a_rate_or_a_deadline_is_undetermined_never_zero() -> None:
    record = decide.spend(
        [view(machine_type="unknown", provider_interval_s=10.0)], [], RATES, TERMS
    )
    assert record["fits"] is None and "no Spot rate" in record["undetermined"][0]
    record = decide.spend([], [decide.ProposedJob("p", "n4-highcpu-8", None)], RATES, TERMS)
    assert record["fits"] is None


def test_a_dry_run_render_proposes_its_attempt_lines_only(tmp_path: Path) -> None:
    request = {
        "allocationPolicy": {"instances": [{"policy": {"machineType": "n4-highcpu-4"}}]},
        "taskGroups": [{"taskSpec": {"maxRunDuration": "3005s"}}],
    }
    render = tmp_path / "dry.txt"
    render.write_text(
        f"a.aaaaaaaaaaaa.s1 job-a {json.dumps(request)}\n"
        "slot dry-run/1 s3-fast-list list measurement awaiting step 1 (x y)\n"
        "campaign: 2 plan row(s) expand to 1 attempt(s) and 1 slot(s)\n"
    )
    (job,) = decide.proposed_from_dry_run(render)
    assert (job.machine_type, job.max_run_s) == ("n4-highcpu-4", 3005)


# --------------------------------------------------------------------------- declarations


def write_plan(tmp_path: Path) -> Path:
    plan = (SYNTHETIC / "synthetic-screen.yaml").read_bytes()
    path = tmp_path / "synthetic-screen.yaml"
    path.write_bytes(plan)
    decisions = (SYNTHETIC / "synthetic-screen.decisions.yaml").read_text()
    decide.decisions_path_for(path).write_text(
        decisions.replace("PLAN_SHA256", hashlib.sha256(plan).hexdigest())
    )
    return path


@pytest.mark.parametrize(
    ("edit", "match"),
    [
        (lambda text: text.replace("plan_sha256: ", "plan_sha256: 0"), "written for plan bytes"),
        (
            lambda text: text.replace(
                "assisted: []", "assisted: [{tool: aws-cli, mode: s3api-v2-text}]"
            ),
            "declared both",
        ),
        (
            lambda text: text.replace("assisted: []", "assisted: [{tool: aws-cli, mode: s3}]"),
            "runs no such mode",
        ),
        (lambda text: text + "surprise: 1\n", "unknown key"),
        (lambda text: text.replace("claims: [invented-claim]", "claims: []", 1), "cites its tool"),
    ],
)
def test_declarations_refuse_what_the_plan_does_not_bear_out(
    tmp_path: Path, edit: Any, match: str
) -> None:
    plan_path = write_plan(tmp_path)
    sidecar = decide.decisions_path_for(plan_path)
    sidecar.write_text(edit(sidecar.read_text()))
    with pytest.raises(decide.DecideError, match=match):
        decide.load_declarations(sidecar, campaign.load_campaign_plan(plan_path))


def test_the_committed_first_rung_declarations_bind_their_plan() -> None:
    """A drift guard: the plan's bytes are what the decisions file transcribed."""
    plan = campaign.load_campaign_plan(GO_SCREEN)
    decl = decide.load_declarations(decide.decisions_path_for(GO_SCREEN), plan)
    assert decl.first_rung and decl.staged_rows == 4_081_170
    assert set(decl.categories) == {"automatic-prefix-discovery", "automatic-range-splitting"}


# --------------------------------------------------------------------------- golden


def meters(
    pages: int, structure: int, mean_ms: float, overruns: int, errors: int
) -> list[dict[str, Any]]:
    counts = {"worker_page": pages, "structure_probe": structure, "pivot_probe": 0}
    return [
        {
            "name": "swath.replay.http.requests",
            "type": "counter",
            "tags": {},
            "count": float(pages + structure),
        },
        {"name": "swath.replay.http.errors", "type": "counter", "tags": {}, "count": float(errors)},
        *(
            {
                "name": "swath.replay.request.latency",
                "type": "timer",
                "tags": {"shape": shape},
                "count": count,
                "sum_ms": count * mean_ms,
            }
            for shape, count in counts.items()
        ),
        {
            "name": "swath.replay.inject.overrun",
            "type": "counter",
            "tags": {"shape": "worker_page"},
            "count": float(overruns),
        },
    ]


def zero_meters() -> list[dict[str, Any]]:
    return meters(0, 0, 0.0, 0, 0)


def write_result(
    attempt: ledger.Attempt,
    *,
    rows: int | None = STAGED,
    wall: float = 30.0,
    rss: int = 100_000,
    exit_code: int = 0,
    timed_out: bool = False,
    pages: int = 3,
    structure: int = 0,
    mean_ms: float = 85.5,
    overruns: int = 0,
    errors: int = 0,
    config: dict[str, Any] | None = None,
    readiness_failed: bool = False,
) -> None:
    prefix = Path(attempt.result_prefix)
    prefix.mkdir(parents=True, exist_ok=True)
    evidence: dict[str, Any] = {
        "readiness": {"state": "failed" if readiness_failed else "ready"},
        "before": {"metrics": {"meters": zero_meters()}},
        "samples": [],
        "resource_samples": [{"server_cpuset_utilization": 0.1}] * 6,
        "after": {"metrics": {"meters": meters(pages, structure, mean_ms, overruns, errors)}},
        "errors": [{"phase": "readiness", "error": "connection refused"}]
        if readiness_failed
        else [],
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
    if readiness_failed:
        result.update(
            exit_code=14,
            worker_exit_code=14,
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


def journal(con: sqlite3.Connection, tmp_path: Path, case: Case, state: str) -> ledger.Attempt:
    """One attempt of an invented case id; the second call for a case is its replacement."""
    config = json.dumps(dict(case.config), sort_keys=True, separators=(",", ":"))
    case_id = f"{case.tool}.{hashlib.sha256(config.encode()).hexdigest()[:12]}"

    def build(ordinal: int) -> tuple[ledger.Attempt, str]:
        attempt_id = f"{case_id}.s{ordinal}"
        return (
            ledger.Attempt(
                case_id=case_id,
                attempt=ordinal,
                case_inputs=json.dumps({"case": case_id}),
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
                target_bucket="synthetic-screen",
                target_region="us-east-1",
                target_prefix="",
                config=config,
                input_artifact_sha256=None,
                produced_by=None,
                tool_slice_sha256=registered_tool_slice(case.tool) or "a" * 64,
                platform_sha256="b" * 64,
                image_uri="registry/toolbox@sha256:" + "c" * 64,
                image_set_sha256="d" * 64,
                executor_env="{}",
                service_account="worker@example.iam.gserviceaccount.com",
                secret_resource=None,
                job_name=f"synthetic-{attempt_id}".replace(".", "-"),
                result_prefix=str(tmp_path / "evidence" / attempt_id),
                purpose="diagnostic",
                statistic="timing",
                origin="planned" if ordinal == 1 else "retry",
                replay=None if case.replay is None else case.replay.canonical_json(),
            ),
            REQUEST,
        )

    attempt, _ = ledger.journal_intent(
        con, case_id=case_id, case_inputs=json.dumps({"case": case_id}), build=build, repeat=True
    )
    ledger.set_state(con, attempt.attempt_id, state)
    return attempt


def batch_job(
    attempt: ledger.Attempt, *, seconds: int, preempted: bool = False, failed: bool = False
) -> dict[str, Any]:
    end = f"2026-01-01T00:{seconds // 60:02d}:{seconds % 60:02d}Z"
    terminal = "Job state is set from RUNNING to FAILED." + (
        ' "Task state is updated from RUNNING to FAILED due to Spot VM preemption with exit '
        'code 50001."'
        if preempted
        else ""
    )
    return {
        "name": f"projects/p/locations/l/jobs/{attempt.job_name}",
        "createTime": "2026-01-01T00:00:00Z",
        "updateTime": end,
        "status": {
            "state": "FAILED" if preempted or failed else "SUCCEEDED",
            "statusEvents": [{"description": terminal}],
        },
    }


def synthetic_screen(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A first rung whose cells exercise every rule-1 class and every cell outcome."""
    plan_path = write_plan(tmp_path)
    plan = campaign.load_campaign_plan(plan_path)
    case = {(c.tool, json.dumps(dict(c.config), sort_keys=True)): c for c in plan.cases}

    def pick(tool: str, **config: Any) -> Case:
        return case[(tool, json.dumps(config, sort_keys=True))]

    con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite="synthetic")
    jobs: list[dict[str, Any]] = []

    def run(c: Case, state: str = "SUCCEEDED", seconds: int = 600, **result: Any) -> ledger.Attempt:
        attempt = journal(con, tmp_path, c, state)
        write_result(attempt, **result)
        jobs.append(batch_job(attempt, seconds=seconds))
        return attempt

    # Serial chains: one consistent TIMING_VALID chain, one under pressure, one
    # whose page count contradicts the model, one also accumulating (and over its
    # next-rung ceiling), and one still running.
    run(pick("aws-cli", mode="s3api-v2-text"), wall=0.6)
    run(pick("minio-mc", mode="recursive-json"), wall=0.6, mean_ms=100.0)
    run(pick("s3kor", mode="list"), wall=0.6, pages=4)
    run(pick("s3-fast-list", mode="list"), wall=0.6, rss=800_000)
    journal(con, tmp_path, pick("s5cmd", mode="recursive-with-dirs"), "RUNNING")
    # Prefix discovery: a pass that confirms once at the next rung, a count
    # mismatch, an inconclusive first attempt then a pass, a missing result
    # with its replacement still owed, a preemption then a pressure timeout,
    # and a timeout under a valid instrument.
    run(pick("rclone", mode="recursive-walk", concurrency=8), rss=2_376_772, structure=10)
    run(pick("rclone", mode="recursive-walk", concurrency=64), rows=STAGED - 1)
    s7 = pick("s7cmd", mode="recursive-tsv-nosort", concurrency=16, parallel_depth=2)
    run(s7, config={"mode": "recursive-tsv-nosort", "concurrency": 32, "parallel_depth": 2})
    run(s7)
    missing = journal(
        con,
        tmp_path,
        pick("s7cmd", mode="recursive-tsv-nosort", concurrency=64, parallel_depth=2),
        "FAILED",
    )
    jobs.append(batch_job(missing, seconds=300, failed=True))
    ps3 = pick("ps3", mode="list", concurrency=256, prefix_count=500)
    preempted = journal(con, tmp_path, ps3, "FAILED")
    jobs.append(batch_job(preempted, seconds=900, preempted=True))
    run(ps3, timed_out=True, exit_code=124, wall=1800.0, pages=100, overruns=5)
    run(
        pick("ps3", mode="list", concurrency=256, prefix_count=5000),
        timed_out=True,
        exit_code=124,
        wall=1800.0,
    )
    # Range splitting: two instrument refusals (readiness, then an HTTP error)
    # each followed by a pass, and two passes at once.
    s3p = pick("s3p", mode="ls-raw", concurrency=16, heap_percent=75)
    run(s3p, readiness_failed=True, seconds=120)
    run(s3p)
    run(pick("s3p", mode="ls-raw", concurrency=100, heap_percent=75))
    swath = pick("swath", mode="list-tsv", concurrency=16)
    run(swath, errors=1)
    run(swath)
    run(pick("swath", mode="list-tsv", concurrency=64))
    # Declared nowhere.
    run(pick("rclone", mode="recursive-fastlist"))
    con.close()
    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(json.dumps(jobs))
    return plan_path, tmp_path / "campaign.db", jobs_path


def run_decide(tmp_path: Path, *extra: str) -> dict[str, Any]:
    plan_path, state, jobs_path = synthetic_screen(tmp_path)
    out = tmp_path / "decision.json"
    code = campaign.main(
        [
            "--state",
            str(state),
            "decide",
            "--plan",
            str(plan_path),
            "--next",
            "mid=7500@90",
            "--next",
            "big=50000",
            "--batch-jobs",
            str(jobs_path),
            "--select",
            *extra,
            "--json",
            str(out),
        ]
    )
    assert code == 0
    record: dict[str, Any] = json.loads(out.read_text())
    return record


def test_the_synthetic_first_rung_decision_record_is_golden(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = (
        "s7cmd."
        + hashlib.sha256(
            b'{"concurrency":64,"mode":"recursive-tsv-nosort","parallel_depth":2}'
        ).hexdigest()[:12]
        + ".s1"
    )
    record = run_decide(tmp_path, "--propose-replacement", missing)
    rendered = capsys.readouterr().out
    (rung,) = record["rungs"]
    outcomes = {cell["configuration"]: cell["outcome"] for cell in rung["cells"]}
    assert rung["summary"] == {
        "pass": 11,
        "replacement-owed": 1,
        "tool-result": 2,
        "undetermined": 1,
        "unresolved": 1,
    }
    assert outcomes["ps3 list concurrency=256,prefix_count=500"] == "unresolved"
    classes = {a["class"] for cell in rung["cells"] for a in cell["attempts"]}
    assert classes == {
        decide.PASS,
        decide.TOOL_RESULT,
        decide.UNRESOLVED,
        decide.INCONCLUSIVE,
        decide.UNDETERMINED,
    }
    reasons = {a["reason"] for cell in rung["cells"] for a in cell["attempts"]}
    assert {decide.SPOT_PREEMPTION, decide.INSTRUMENT_REFUSAL, decide.PRESSURE_TIMEOUT} <= reasons
    assert {"MISSING_EVIDENCE", "RESULT_MISMATCH", "not-settled"} <= reasons
    selection = record["selection"]["categories"]
    assert "undetermined" in selection["automatic-prefix-discovery"]
    assert "draw" in selection["automatic-range-splitting"]
    assert record["spend"]["fits"] is True
    assert "never rows" in rendered
    assert record == json.loads(GOLDEN.read_text())


def test_offline_evidence_absent_from_the_mirror_is_not_read_never_missing(tmp_path: Path) -> None:
    plan_path, state, _ = synthetic_screen(tmp_path)
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    out = tmp_path / "decision.json"
    campaign.main(
        [
            "--state",
            str(state),
            "decide",
            "--plan",
            str(plan_path),
            "--offline",
            "--evidence-dir",
            str(mirror),
            "--json",
            str(out),
        ]
    )
    record = json.loads(out.read_text())
    states = {a["evidence"] for cell in record["rungs"][0]["cells"] for a in cell["attempts"]}
    assert states == {decide.NOT_READ}
    assert set(record["rungs"][0]["summary"]) == {"undetermined"}
