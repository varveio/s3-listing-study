"""``campaign.py rules``: the calculators at their boundaries, on invented values only."""

from __future__ import annotations

import hashlib
import json
import random
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import yaml

from benchmark import plan as bench
from benchmark import rules

ROOT = Path(__file__).resolve().parents[2]
TERMS = ROOT / "benchmark/plans/campaigns/screen-2026-12.terms.yaml"

# --------------------------------------------------------------------------- classify

PROVIDER_OK = {"state": "SUCCEEDED", "preempted": False}


def facts(**changes: Any) -> dict[str, Any]:
    """A settled, bound, passing attempt of an invented case."""
    base: dict[str, Any] = {
        "attempt_id": "tool.aaaaaaaaaaaa.s1",
        "ledger_state": "SUCCEEDED",
        "ledger_state_detail": None,
        "provider": PROVIDER_OK,
        "evidence": "RESULT_BOUND",
        "replay_state": "COMPLETE",
        "timing": "TIMING_VALID",
        "exit_code": 0,
        "worker_exit": 0,
        "worker_refusal": None,
        "timed_out": False,
        "subject_started": True,
        "instrument_failure": None,
        "row_count": 2500,
    }
    return {**base, **changes}


FAILED = {"state": "FAILED", "preempted": False}
PREEMPTED = {"state": "FAILED", "preempted": True}


@pytest.mark.parametrize(
    ("changes", "expected", "cls", "kind"),
    [
        ({}, 2500, rules.PASS, "pass"),
        ({"row_count": 2499}, 2500, rules.TOOL_RESULT, "failed-check"),
        ({"row_count": 2499}, 2499, rules.PASS, "pass"),  # a declared exclusion of one row
        ({"row_count": None}, 2500, rules.TOOL_RESULT, "failed-check"),
        ({"replay_state": "-"}, 2500, rules.TOOL_RESULT, "failed-check"),
        ({"timed_out": True, "exit_code": 124}, 2500, rules.TOOL_RESULT, "failed-check"),
        (
            {"timed_out": True, "exit_code": 124, "timing": "INSUFFICIENT_EVIDENCE"},
            2500,
            rules.TOOL_RESULT,
            "failed-check",
        ),
        (
            {"timed_out": True, "exit_code": 124, "timing": "PRESSURE_DEGRADED"},
            2500,
            rules.UNRESOLVED,
            rules.PRESSURE_TIMEOUT,
        ),
        (
            {"timed_out": True, "exit_code": 124, "timing": "CAPACITY_FAILED"},
            2500,
            rules.UNRESOLVED,
            rules.PRESSURE_TIMEOUT,
        ),
        (
            {"ledger_state": "FAILED", "provider": PREEMPTED, "evidence": "MISSING_EVIDENCE"},
            2500,
            rules.UNRESOLVED,
            rules.SPOT_PREEMPTION,
        ),
        (
            {"ledger_state": "FAILED", "provider": FAILED, "evidence": "MISSING_EVIDENCE"},
            2500,
            rules.INCONCLUSIVE,
            "MISSING_EVIDENCE",
        ),
        # Without a confirmed preemption, the recorded evidence state classifies.
        *(
            (
                {"ledger_state": "FAILED", "provider": None, "evidence": state},
                2500,
                rules.INCONCLUSIVE,
                state,
            )
            for state in (
                "MISSING_EVIDENCE",
                "RESULT_UNAVAILABLE",
                "IDENTITY_MISMATCH",
                "RESULT_MISMATCH",
            )
        ),
        ({"evidence": "RESULT_MISMATCH"}, 2500, rules.INCONCLUSIVE, "RESULT_MISMATCH"),
        ({"evidence": rules.NOT_READ}, 2500, rules.UNDETERMINED, "evidence-not-read"),
        ({"replay_state": "REFUSED"}, 2500, rules.UNRESOLVED, rules.INSTRUMENT_REFUSAL),
        (
            {"subject_started": False, "instrument_failure": "readiness 'failed'"},
            2500,
            rules.UNRESOLVED,
            rules.INSTRUMENT_REFUSAL,
        ),
        # The capsule's own setup failed: the tool's result, REFUSED meters or not.
        (
            {"subject_started": False, "replay_state": "REFUSED", "exit_code": 1},
            2500,
            rules.TOOL_RESULT,
            "subject-not-started",
        ),
        (
            {"ledger_state": "NOT_CREATED", "provider": None},
            2500,
            rules.INCONCLUSIVE,
            "MISSING_EVIDENCE",
        ),
        (
            {
                "ledger_state": "ACCEPTED",
                "ledger_state_detail": "accepted NOT_CREATED: x",
                "provider": None,
            },
            2500,
            rules.INCONCLUSIVE,
            "MISSING_EVIDENCE",
        ),
        # The provider has settled a job the ledger has not yet polled.
        ({"ledger_state": "RUNNING"}, 2500, rules.UNDETERMINED, "not-settled"),
        (
            {"provider": {"state": "conflict", "problem": "x"}},
            2500,
            rules.UNDETERMINED,
            "provider-record",
        ),
        ({}, None, rules.UNDETERMINED, "staged-count"),
    ],
)
def test_classify_names_each_outcome_as_the_methodology_does(
    changes: dict[str, Any], expected: int | None, cls: str, kind: str
) -> None:
    got = rules.classify(facts(**changes), expected)
    assert got[:2] == (cls, kind)


# --------------------------------------------------------------------------- project-memory


@pytest.mark.parametrize(
    ("rss", "band"),
    [
        # An 8 GiB ceiling is 8,388,608 KiB; a target of twice N doubles the figure.
        (3_355_443, rules.ADVANCE),  # 6,710,886 KiB, just under 80 %
        (3_355_444, rules.CONFIRM_ONCE),  # just over 80 %
        (4_194_304, rules.CONFIRM_ONCE),  # exactly 100 %
        (4_194_305, rules.NO_FURTHER_SPEND),  # just over 100 %
    ],
)
def test_memory_bands_are_exact_at_both_thresholds(rss: int, band: str) -> None:
    result = rules.project_memory(
        {"max_rss_kb": rss, "container_memory_gb": 8}, 1000, [("t", 2000)]
    )
    (target,) = result["targets"]
    assert target["band"] == band
    # The comparison shown never rounds onto the threshold it was decided against.
    assert ("<" in target["exact_comparison"]) != (band == rules.NO_FURTHER_SPEND)


def test_exactly_eighty_percent_confirms() -> None:
    projected = Fraction(4, 5) * 8 * 1024 * 1024
    assert rules.memory_band(projected, 8 * 1024 * 1024)[0] == rules.CONFIRM_ONCE


def test_project_memory_does_not_guess() -> None:
    assert "undetermined" in rules.project_memory(
        {"max_rss_kb": 1, "container_memory_gb": None}, 1, []
    )
    assert "undetermined" in rules.project_memory(
        {"max_rss_kb": None, "container_memory_gb": 8}, 1, []
    )


# --------------------------------------------------------------------------- project-serial

SHAPES = {"pivot_probe": 0, "structure_probe": 0}


def chain(**changes: Any) -> dict[str, Any]:
    base = {
        **facts(),
        "worker_page_deadline_ms": 85.0,
        "timing": "TIMING_VALID",
        "shape_requests": {"worker_page": 3},
        "non_2xx": 0.0,
        "http_5xx": 0.0,
        "row_count": 2500,
        "wall_seconds": 0.75,
        "max_rss_kb": 1000,
        "container_memory_gb": 8,
    }
    return {**base, **changes}


def test_serial_arithmetic_with_a_partial_last_page() -> None:
    # 2,500 rows are 3 pages; 0.75 s / 3 - 85 ms = h 165 ms; 5,001 rows are 6 pages.
    result = rules.project_serial(chain(), SHAPES, 2500, 2500, [("t", 5001, Decimal(90))], False)
    assert result["h_ms"] == "165.000"
    assert result["projections"][0]["pages"] == 6
    assert result["projections"][0]["projected_seconds"] == "1.5"
    assert "not a row" in result["label"]


def test_pages_are_counted_in_integers() -> None:
    assert rules.pages_of(17_592_186_044_416_001) == 17_592_186_044_417
    assert (rules.pages_of(1000), rules.pages_of(1001)) == (1, 2)


@pytest.mark.parametrize(
    "changes",
    [
        {"worker_exit": 1},  # every rule-3 check holds, but rule 1 does not
        {"ledger_state": "FAILED", "provider": PREEMPTED},
        {"timing": "PRESSURE_DEGRADED"},
        {"shape_requests": {"worker_page": 4}},
        {"shape_requests": {"worker_page": 3, "structure_probe": 1}},
        {"shape_requests": None},
        {"non_2xx": 1.0},
        {"non_2xx": None},
        {"http_5xx": 1.0},
        {"worker_page_deadline_ms": None},
        {"row_count": 2499},
    ],
)
def test_serial_refuses_what_contradicts_the_chain(changes: dict[str, Any]) -> None:
    result = rules.project_serial(
        chain(**changes), SHAPES, 2500, 2500, [("t", 9000, Decimal(85))], False
    )
    assert "not_projected" in result and "projections" not in result


def test_an_accumulating_chain_is_withheld_from_the_first_refused_size_up() -> None:
    # 2 GiB of 8 at N: 3 N is 75 %, 4 N is 100 % (confirm), 5 N is 125 %, 6 N is 150 %.
    sizes = [5, 3, 6, 4]
    targets = [("t", n * 2500, Decimal(85)) for n in sizes]
    result = rules.project_serial(
        chain(max_rss_kb=2 * 1024 * 1024), SHAPES, 2500, 2500, targets, True
    )
    assert ["projected_seconds" in p for p in result["projections"]] == [False, True, False, True]


# --------------------------------------------------------------------------- draw


def test_draw_sorts_then_draws_with_the_seed() -> None:
    result = rules.draw(["swath.bbb", "s3p.aaa"], 20261216)
    assert result["sorted_case_ids"] == ["s3p.aaa", "swath.bbb"]
    assert result["chosen"] == random.Random(20261216).choice(["s3p.aaa", "swath.bbb"])
    with pytest.raises(rules.RulesError):
        rules.draw(["a", "a"], 1)


# --------------------------------------------------------------------------- reserve

RATES = rules.Rates({"n4-highcpu-8": Decimal("3.60")}, "us-east1", "test")  # USD 0.001/s


def terms(usd: int = 25, attempts: int = 100) -> rules.Terms:
    return rules.Terms("t", 1, Decimal(usd), attempts, 600)


def job(
    name: str,
    create: str,
    end: str,
    state: str = "SUCCEEDED",
    model: str = "SPOT",
    location: str = "us-east1",
) -> dict[str, Any]:
    return {
        "name": f"projects/p/locations/{location}/jobs/{name}",
        "createTime": create,
        "allocationPolicy": {
            "instances": [{"policy": {"machineType": "n4-highcpu-8", "provisioningModel": model}}]
        },
        "status": {
            "state": state,
            "statusEvents": [{"eventTime": end, "description": f"to {state}"}],
        },
    }


def test_provider_fractions_are_kept_and_the_ceiling_compared_exactly(tmp_path: Path) -> None:
    """21,395.000000400 s spent plus a 3,605 s reserve is USD 25.0000000004: over USD 25."""
    records = tmp_path / "jobs.json"
    records.write_text(
        json.dumps([job("a", "2026-01-01T00:00:00Z", "2026-01-01T05:56:35.000000400Z")])
    )
    spent, _ = rules.spent_from_jobs([records], RATES)
    result = rules.reserve(
        terms(),
        RATES,
        spent=spent,
        spent_basis="t",
        attempts_used=1,
        outstanding=[],
        proposed=[("n4-highcpu-8", "us-east1", 3005)],
    )
    assert result["fits"] is False and result["display_usd"] == "25.0000"
    on_the_line = rules.reserve(
        terms(),
        RATES,
        spent=Fraction(21395, 1000),
        spent_basis="t",
        attempts_used=99,
        outstanding=[],
        proposed=[("n4-highcpu-8", "us-east1", 3005)],
    )
    assert on_the_line["fits"] is True  # exactly USD 25 and exactly 100 attempts


@pytest.mark.parametrize(
    ("record", "match"),
    [
        (job("a", "2026-01-01T00:10:00Z", "2026-01-01T00:00:00Z"), "backwards"),
        (job("a", "2026-01-01T00:00:00Z", "2026-01-01T00:10:00Z", state="RUNNING"), "settled"),
        (job("a", "2026-01-01T00:00:00Z", "2026-01-01T00:10:00Z", model="STANDARD"), "not SPOT"),
        (job("a", "2026-01-01T00:00:00Z", "2026-01-01T00:10:00Z", location="us-west2"), "region"),
    ],
)
def test_only_settled_spot_jobs_are_priced(
    tmp_path: Path, record: dict[str, Any], match: str
) -> None:
    records = tmp_path / "jobs.json"
    records.write_text(json.dumps([record]))
    with pytest.raises(rules.RulesError, match=match):
        rules.spent_from_jobs([records], RATES)


def test_disagreeing_terminal_records_are_a_conflict(tmp_path: Path) -> None:
    a = job("a", "2026-01-01T00:00:00Z", "2026-01-01T00:10:00Z")
    b = job("a", "2026-01-01T00:00:00Z", "2026-01-01T00:20:00Z")
    records = tmp_path / "jobs.json"
    records.write_text(json.dumps([a, b]))
    assert next(iter(rules.load_jobs([records]).values()))["state"] == "conflict"


def render_line(name: str, model: str = "SPOT") -> str:
    request = {
        "allocationPolicy": {
            "instances": [{"policy": {"machineType": "n4-highcpu-8", "provisioningModel": model}}],
            "location": {"allowedLocations": ["zones/us-east1-b"]},
        },
        "taskGroups": [{"taskSpec": {"maxRunDuration": "3005s"}}],
    }
    return f"{name}.s1 {name}-s1 {json.dumps(request)}"


def closing(n: int, slots: int = 0) -> str:
    return f"campaign: {n} plan row(s) expand to {n} attempt(s) and {slots} slot(s)"


@pytest.mark.parametrize(
    ("lines", "match"),
    [
        ([render_line("a")], "closing count"),
        ([render_line("a"), closing(2)], "closing count"),
        ([render_line("a"), closing(1, 1)], "closing count"),
        ([render_line("a"), "slot g/1 t m p awaiting x", closing(1)], "neither"),
        ([render_line("a", "STANDARD"), closing(1)], "Spot"),
        ([render_line("a"), render_line("a"), closing(2)], "twice"),
        ([closing(1), render_line("a")], "last line"),
        ([render_line("a"), closing(1), closing(1)], "last line"),
    ],
)
def test_a_render_must_be_whole_and_on_spot(tmp_path: Path, lines: list[str], match: str) -> None:
    path = tmp_path / "dry.txt"
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(rules.RulesError, match=match):
        rules.render_jobs(path)


@pytest.mark.parametrize(
    ("document", "override", "match"),
    [
        ({"per_hour": {"n4-highcpu-8": -1}}, [], "positive"),
        ({"per_hour": {"n4-highcpu-8": 0}}, [], "positive"),
        ({"per_hour": {"n4-highcpu-8": ".nan"}}, [], "finite|number"),
        ({"currency": "EUR"}, [], "currency USD"),
        ({}, ["n4-highcpu-8=-0.5"], "positive"),
        ({"per_hour": {"n4-highcpu-8": 3.6000000000000001}}, [], "quoted decimal"),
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
        "per_hour": {"n4-highcpu-8": "0.2"},
    }
    path = tmp_path / "rates.yaml"
    path.write_text(yaml.safe_dump({**base, **document}))
    with pytest.raises(rules.RulesError, match=match):
        rules.load_rates(path, override)


def test_a_rate_for_another_region_is_refused() -> None:
    with pytest.raises(rules.RulesError, match="Spot rate"):
        rules.reserve(
            terms(),
            RATES,
            spent=Fraction(0),
            spent_basis="t",
            attempts_used=0,
            outstanding=[],
            proposed=[("n4-highcpu-8", "us-west2", 3005)],
        )


# --------------------------------------------------------------------------- committed inputs


def test_the_committed_rules_files_bind_their_screen_plans() -> None:
    """A drift guard: every rules file loads against the plan bytes it transcribes.

    A plan bound to a frozen release is refused at load, naming its tag: its
    rules are read at that tag, where it still loads."""
    paths = sorted((ROOT / "benchmark/plans/campaigns").rglob("*.rules.yaml"))
    assert len(paths) >= 5
    for path in paths:
        plan = path.with_name(path.name.removesuffix(".rules.yaml") + ".yaml")
        frozen = bench.frozen_binding(plan)
        if frozen is None:
            rules.load_plan_rules(plan)
            continue
        with pytest.raises(bench.PlanError, match=f"frozen at tag {re.escape(frozen.tag)}"):
            rules.load_plan_rules(plan)


def _unfrozen_pair(tmp_path: Path, relative: str) -> Path:
    """A copy of a committed screen plan, one comment line added, and its rules
    file rebound to the copy's bytes: a new plan the freeze does not touch, with
    the committed declarations."""
    source = ROOT / "benchmark/plans/campaigns" / relative
    plan = tmp_path / relative
    plan.parent.mkdir(parents=True)
    plan.write_bytes(source.read_bytes() + b"# A test copy: not the bytes any release cites.\n")
    digest = hashlib.sha256(plan.read_bytes()).hexdigest()
    committed = rules.rules_path_for(source).read_text(encoding="utf-8")
    old = yaml.safe_load(committed)["plan_sha256"]
    rules.rules_path_for(plan).write_text(committed.replace(old, digest), encoding="utf-8")
    return plan


def test_a_rules_file_declares_serial_and_accumulating_modes_over_a_manifest_count(
    tmp_path: Path,
) -> None:
    plan = _unfrozen_pair(tmp_path, "fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml")
    loaded = rules.load_plan_rules(plan)
    assert (loaded.staged_rows, loaded.staged_source) == (4081170, "manifest")
    assert loaded.exclusions == {}
    assert loaded.accumulating == {
        rules.ModeRef("s3-fast-list", "list"),
        rules.ModeRef("s3-fast-list", "list-hinted-fixture"),
        rules.ModeRef("rclone", "recursive-walk"),
    }
    assert set(loaded.serial) == {
        rules.ModeRef("aws-cli", "s3api-v2-text"),
        rules.ModeRef("minio-mc", "recursive-json"),
        rules.ModeRef("s3kor", "list"),
        rules.ModeRef("rclone", "recursive-fastlist"),
        rules.ModeRef("s5cmd", "recursive-with-dirs"),
        rules.ModeRef("s3-fast-list", "list"),
    }
    assert all(set(shapes.values()) == {0} for shapes in loaded.serial.values())


def test_a_rules_file_declares_a_per_mode_exclusion(tmp_path: Path) -> None:
    plan = _unfrozen_pair(tmp_path, "nara-replay/go-screen/nara-1950-census.yaml")
    loaded = rules.load_plan_rules(plan)
    assert (loaded.staged_rows, loaded.staged_source) == (13540310, "manifest")
    assert loaded.exclusions == {rules.ModeRef("rclone", "recursive-walk"): 4}
    assert loaded.accumulating == {rules.ModeRef("rclone", "recursive-walk")}
    assert loaded.serial == {}


def test_a_rules_file_bound_to_other_plan_bytes_is_refused(tmp_path: Path) -> None:
    plan = _unfrozen_pair(tmp_path, "nara-replay/go-screen/nara-1950-census.yaml")
    plan.write_bytes(plan.read_bytes() + b"# edited after the rules were written\n")
    with pytest.raises(rules.RulesError, match="written for other plan bytes"):
        rules.load_plan_rules(plan)


def test_every_screen_plan_has_its_rules_file() -> None:
    """A rung or addendum of the screen cannot be classified without one, so none lands without."""
    plans = [
        path
        for stage in sorted((ROOT / "benchmark/plans/campaigns").glob("*/go-screen*"))
        for path in sorted(stage.glob("*.yaml"))
        if not path.name.endswith(".rules.yaml")
    ]
    assert len(plans) >= 6
    missing = [
        p.relative_to(ROOT).as_posix() for p in plans if not rules.rules_path_for(p).is_file()
    ]
    assert missing == []


def test_a_plan_outside_the_screen_is_refused() -> None:
    with pytest.raises(rules.RulesError, match="not an uncalibrated"):
        rules.load_plan_rules(ROOT / "benchmark/plans/canaries/noaa-ghcn-pds.yaml")


def test_the_terms_are_the_methodologys_dated_ceiling_change() -> None:
    """The ceilings are read from the addenda change's own paragraph, not the superseded one."""
    methodology = (ROOT / "docs/methodology.md").read_text()
    change = methodology[methodology.index("**Screening addenda and ceiling — 2026-12-16.**") :]
    change = change[: change.index("\n**", 10)]
    terms_ = rules.load_terms(TERMS)
    stated = re.search(r"ceiling rises to USD (\d+) or (\d+) attempts", change)
    assert stated is not None
    assert (Decimal(stated.group(1)), int(stated.group(2))) == (
        terms_.ceiling_usd,
        terms_.ceiling_attempts,
    )
    assert f"random.Random({terms_.draw_seed}).choice" in methodology
    assert terms_.allowance_s == 600 and "ten-minute provisioning" in methodology


def _timed_nara_change() -> str:
    methodology = (ROOT / "docs/methodology.md").read_text()
    change = methodology[methodology.index("**A timed comparative stage on NARA — 2026-12-17.**") :]
    # One space for every run of whitespace, so a sentence reads the same however it wraps.
    return " ".join(change[: change.index("\n### Stage 2")].split())


def test_the_timed_nara_terms_are_the_remainder_of_the_campaigns() -> None:
    """The stage's own ledger runs under the remainder of the campaign's
    ceilings: USD 25 less the screen campaign's settled spend, to the cent
    below, and 130 less its 78 attempts, as its methodology change states; the
    screen's terms are unchanged."""
    change = _timed_nara_change()
    terms_ = rules.load_terms(ROOT / "benchmark/plans/campaigns/timed-nara-2026-12.terms.yaml")
    spent = Decimal("3.214477770898")
    remainder = Decimal(25) - spent
    assert f"USD {remainder}" in change
    assert terms_.ceiling_usd == remainder.quantize(Decimal("0.01"), rounding="ROUND_DOWN")
    assert f"stated as USD {terms_.ceiling_usd}" in change
    assert terms_.ceiling_attempts == 130 - 78 == 52
    assert "130 less its 78 attempts is 52 attempts" in change
    assert terms_.allowance_s == rules.load_terms(TERMS).allowance_s == 600
    assert (rules.load_terms(TERMS).ceiling_usd, rules.load_terms(TERMS).ceiling_attempts) == (
        Decimal(25),
        100,
    )


def test_the_timed_nara_budget_is_the_reserve_of_its_planned_jobs() -> None:
    """The change's arithmetic, as `rules reserve` computes it under the
    stage's terms in its own ledger (nothing spent, no attempt used): 15 jobs
    of 3,005 s on n4-highcpu-64 fit at the start and 16 do not; the
    qualification's 12 fit up to USD 4.40 of the stage's spend and a 6-job
    dispatch up to USD 13.09; if the canary and the qualification ran to their
    limits (USD 18.82), the control's six would not fit. The 37 planned
    attempts fit the attempts ceiling. The rate is eight times n4-highcpu-8's."""
    change = _timed_nara_change()
    rates = rules.load_rates(ROOT / "benchmark/plans/spot-rates.yaml", [])
    assert rates.per_hour["n4-highcpu-64"] == 8 * rates.per_hour["n4-highcpu-8"]
    assert f"USD {rates.per_hour['n4-highcpu-64']} an hour" in change
    terms_ = rules.load_terms(ROOT / "benchmark/plans/campaigns/timed-nara-2026-12.terms.yaml")

    def reserve(jobs: int, spend: Fraction = Fraction(0), used: int = 0) -> dict[str, Any]:
        result: dict[str, Any] = rules.reserve(
            terms_,
            rates,
            spent=spend,
            spent_basis="the stage's ledger",
            attempts_used=used,
            outstanding=[],
            proposed=[("n4-highcpu-64", "us-east1", 3005)] * jobs,
        )
        return result

    assert reserve(15)["fits"] is True and reserve(16)["fits"] is False
    assert "the largest dispatch that fits is 15 jobs" in change
    each = Decimal(reserve(1)["reserve"][0]["usd"])
    assert reserve(1)["reserve"][0]["reserved_s"] == 3605
    assert f"USD {each:.4f} a job" in change
    for jobs, limit in ((12, "4.40"), (6, "13.09")):
        assert reserve(jobs, Fraction(limit))["fits"] is True
        assert reserve(jobs, Fraction(limit) + Fraction(1, 100))["fits"] is False
        assert f"USD {limit}" in change
    worst = 13 * Fraction(str(each))
    assert f"{Decimal(worst.numerator) / Decimal(worst.denominator):.2f}" == "18.82"
    assert "USD 18.82" in change
    assert reserve(6, worst, 13)["fits"] is False
    assert reserve(37)["comparison_attempts"] == "0 + 37 = 37 <= 52"
    assert "most 37 attempts (1 + 6 + 6 + 6 + 18)" in change


def test_the_timed_nara_expected_spend_is_the_screens_durations_at_the_rate() -> None:
    """Expected spend: each admitted cell's NARA screen wall plus 212 s, at the
    n4-highcpu-64 rate; the canary is DataChain's cell, then six sets of six
    (two qualification sides, control, three blocks)."""
    change = _timed_nara_change()
    rates = rules.load_rates(ROOT / "benchmark/plans/spot-rates.yaml", [])
    rate = Fraction(str(rates.per_hour["n4-highcpu-64"])) / 3600
    walls = {}
    attempts = {
        "daft.0f81b7ab0de8.s1",
        "datachain.6ea4a3a203a0.s1",
        "ps3.34539fc09381.s1",
        "s3p.f65153832eb5.s1",
        "s7cmd.13d9eeb44e9a.s1",
        "swath.f73a59bbbafe.s1",
    }
    for line in (ROOT / "results/2026-12-functional-screen/attempts.jsonl").open():
        row = json.loads(line)
        if row["attempt_id"] in attempts:
            walls[row["tool"]["name"]] = Fraction(str(row["outcome"]["wall_seconds"]))
    assert len(walls) == 6
    one_set = sum(((wall + 212) * rate for wall in walls.values()), Fraction(0))
    canary = (walls["datachain"] + 212) * rate
    stage = canary + 6 * one_set

    def cents(value: Fraction) -> str:
        return f"{Decimal(value.numerator) / Decimal(value.denominator):.2f}"

    assert f"USD {cents(canary)} for the canary" in change
    assert f"USD {cents(one_set)} for each set of six" in change
    assert f"USD {cents(stage)} for the stage" in change
    campaign = stage + Fraction("3.214477770898")
    assert f"about USD {cents(campaign)} for the campaign" in change


def test_a_quoted_rate_keeps_every_digit(tmp_path: Path) -> None:
    base = {
        "spot_rates_version": 1,
        "as_of": "2026-01-01",
        "region": "us-east1",
        "currency": "USD",
        "source": "test",
        "per_hour": {"n4-highcpu-8": "3.6000000000000001"},
    }
    path = tmp_path / "rates.yaml"
    path.write_text(yaml.safe_dump(base))
    assert rules.load_rates(path, []).per_hour["n4-highcpu-8"] == Decimal("3.6000000000000001")


@pytest.mark.parametrize(("spent", "used"), [(Fraction(-1), 0), (Fraction(0), -1)])
def test_negative_spend_or_attempts_are_refused(spent: Fraction, used: int) -> None:
    with pytest.raises(rules.RulesError, match="negative"):
        rules.reserve(
            terms(),
            RATES,
            spent=spent,
            spent_basis="t",
            attempts_used=used,
            outstanding=[],
            proposed=[("n4-highcpu-8", "us-east1", 3005)],
        )


def test_a_non_spot_attempt_yields_no_screening_result() -> None:
    rules.require_spot({"a": {"recorded_provisioning": "SPOT"}})
    with pytest.raises(rules.RulesError, match="Spot only"):
        rules.require_spot({"a": {"recorded_provisioning": "STANDARD"}})


def test_a_plan_without_its_rules_file_says_what_it_needs(tmp_path: Path) -> None:
    source = ROOT / "benchmark/plans/campaigns/nbm-replay/go-screen/noaa-nbm-grib2-pds.yaml"
    plan = tmp_path / source.name
    plan.write_bytes(source.read_bytes())
    with pytest.raises(rules.RulesError, match="plan_sha256"):
        rules.load_plan_rules(plan)


def test_an_unreadable_staged_count_is_an_undetermined_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def one(args: Any, declared: str) -> Any:
        return None, {"attempt_id": "a.s1"}, None, None, "manifest not read"

    monkeypatch.setattr(rules, "_one", one)
    args = type("Args", (), {"target": ["t=10@85"]})()
    assert rules.cmd_project_serial(args)["undetermined"] == "staged count: manifest not read"


def test_the_timed_nara_default_width_addendum_fits_the_stages_terms() -> None:
    """The addendum's four attempts, with the stage's 19 used and 18 planned,
    are 41 of its 52; each is reserved at the stage's per-job figure; and its
    expected spend is the screen's width-64 wall plus 212 s at the rate."""
    change = _timed_nara_change()
    addendum = change[change.index("**The timed NARA stage: the documented default") :]
    terms_ = rules.load_terms(ROOT / "benchmark/plans/campaigns/timed-nara-2026-12.terms.yaml")
    assert 19 + 18 + 4 == 41 and terms_.ceiling_attempts - 41 == 11
    assert "so 41 of the stage's 52 with the 19 used and the 18 measurements planned" in addendum
    assert "which leaves 11 for replacements" in addendum
    rates = rules.load_rates(ROOT / "benchmark/plans/spot-rates.yaml", [])
    rate = Fraction(str(rates.per_hour["n4-highcpu-64"])) / 3600
    wall = None
    for line in (ROOT / "results/2026-12-functional-screen/attempts.jsonl").open():
        row = json.loads(line)
        if row["attempt_id"] == "swath.8e11eb1e0c13.s1":
            wall = Fraction(str(row["outcome"]["wall_seconds"]))
    assert wall is not None
    each = (wall + 212) * rate

    def cents(value: Fraction) -> str:
        return f"{Decimal(value.numerator) / Decimal(value.denominator):.2f}"

    assert f"about USD {cents(each)} an attempt, USD {cents(4 * each)} for the four" in addendum
    assert f"the screen attempt's {float(wall):.1f} s plus 212 s" in addendum


def _blockchain_timed_change() -> str:
    methodology = (ROOT / "docs/methodology.md").read_text()
    start = methodology.index("**A timed stage on the blockchain fixture — 2026-12-17.**")
    return " ".join(methodology[start : methodology.index("\n### Stage 2", start)].split())


def test_the_blockchain_timed_terms_are_what_the_campaign_has_left() -> None:
    """USD 25 less the screen campaign's settled spend and the timed NARA
    stage's, to the cent below; 130 less 78 and 41 attempts; as stated."""
    change = _blockchain_timed_change()
    terms_ = rules.load_terms(
        ROOT / "benchmark/plans/campaigns/timed-blockchain-2026-12.terms.yaml"
    )
    remainder = Decimal(25) - Decimal("3.214477770898") - Decimal("8.91")
    assert f"USD {remainder}" in change
    assert terms_.ceiling_usd == remainder.quantize(Decimal("0.01"), rounding="ROUND_DOWN")
    assert f"stated as USD {terms_.ceiling_usd}" in change
    assert terms_.ceiling_attempts == 130 - 78 - 41 == 11
    assert "130 less 78 and 41 is 11" in change
    assert terms_.allowance_s == 600


def test_the_blockchain_timed_reserves_are_the_calculators() -> None:
    """Swath's job (3,005 s) and DataChain's (4,205 s) as `rules reserve`
    prices them under the stage's terms in its own ledger; a two-job dispatch
    fits up to USD 9.49 of the stage's spend; the ten planned attempts fit the
    attempts ceiling with one to spare; a runaway costs at most its
    maxRunDuration at the rate."""
    change = _blockchain_timed_change()
    rates = rules.load_rates(ROOT / "benchmark/plans/spot-rates.yaml", [])
    terms_ = rules.load_terms(
        ROOT / "benchmark/plans/campaigns/timed-blockchain-2026-12.terms.yaml"
    )

    def reserve(durations: list[int], spend: Fraction = Fraction(0)) -> dict[str, Any]:
        result: dict[str, Any] = rules.reserve(
            terms_,
            rates,
            spent=spend,
            spent_basis="the stage's ledger",
            attempts_used=0,
            outstanding=[],
            proposed=[("n4-highcpu-64", "us-east1", seconds) for seconds in durations],
        )
        return result

    swath, datachain = (reserve([s])["reserve"][0] for s in (3005, 4205))
    assert (swath["reserved_s"], datachain["reserved_s"]) == (3605, 4805)
    assert f"reserved 3,605 s (USD {Decimal(swath['usd']):.4f})" in change
    assert f"4,805 s (USD {Decimal(datachain['usd']):.4f})" in change
    assert reserve([3005, 4205], Fraction("9.49"))["fits"] is True
    assert reserve([3005, 4205], Fraction("9.50"))["fits"] is False
    assert "fits while the stage's spend is at or under USD 9.49" in change
    assert reserve([3005] * 10)["comparison_attempts"] == "0 + 10 = 10 <= 11"
    assert "The stage plans ten attempts (2 + 2 + 6)" in change
    rate = Fraction(str(rates.per_hour["n4-highcpu-64"])) / 3600
    for seconds, stated in ((3005, "1.21"), (4205, "1.69")):
        cost = seconds * rate
        assert f"{Decimal(cost.numerator) / Decimal(cost.denominator):.2f}" == stated
        assert f"USD {stated}" in change


def _scale_extension_change() -> str:
    methodology = (ROOT / "docs/methodology.md").read_text()
    start = methodology.index("**A scale extension: four single diagnostics — 2026-12-17.**")
    return " ".join(methodology[start : methodology.index("\n### Stage 2", start)].split())


SCALE_EXTENSION_TERMS = ROOT / "benchmark/plans/campaigns/scale-extension-2026-12.terms.yaml"


def test_the_scale_extension_terms_are_what_the_campaign_has_left() -> None:
    """USD 25 less the screen's, the timed NARA stage's and the blockchain
    timed stage's settled spend, to the cent below; 130 less their 78, 41 and
    6 attempts; as the change and the blockchain stage's record state them."""
    change = _scale_extension_change()
    terms_ = rules.load_terms(SCALE_EXTENSION_TERMS)
    remainder = Decimal(25) - Decimal("3.214477770898") - Decimal("8.91") - Decimal("5.95")
    assert f"USD {remainder}" in change
    assert terms_.ceiling_usd == remainder.quantize(Decimal("0.01"), rounding="ROUND_DOWN")
    assert f"stated as USD {terms_.ceiling_usd}" in change
    assert terms_.ceiling_attempts == 130 - 78 - 41 - 6 == 5
    assert "130 less 78, 41 and 6 is 5 attempts" in change
    assert terms_.allowance_s == 600
    record = " ".join(
        (ROOT / "receipts/blockchain-timed-measurement-20261217/RECORD.md").read_text().split()
    )
    assert "Six attempts of the terms' 11" in record
    assert "settled spend USD 5.95 over six provider job records" in record
    assert terms_.name not in {"screen-2026-12", "timed-nara-2026-12", "timed-blockchain-2026-12"}
    assert len(terms_.name) <= 37
    assert f"with the suite label `{terms_.name}`" in change


def test_the_scale_extension_reserves_are_the_calculators() -> None:
    """The NBM dispatch (Swath and DataChain at 3,005 s, s7cmd at 8,405 s, the
    renders test_campaign.py checks) fits the stage's terms from nothing
    spent; rclone's 4,205 s job, after those three, fits while the stage's
    spend is at or under USD 4.99."""
    change = _scale_extension_change()
    rates = rules.load_rates(ROOT / "benchmark/plans/spot-rates.yaml", [])
    terms_ = rules.load_terms(SCALE_EXTENSION_TERMS)

    def reserve(durations: list[int], spend: Fraction, used: int) -> dict[str, Any]:
        result: dict[str, Any] = rules.reserve(
            terms_,
            rates,
            spent=spend,
            spent_basis="the stage's ledger",
            attempts_used=used,
            outstanding=[],
            proposed=[("n4-highcpu-64", "us-east1", seconds) for seconds in durations],
        )
        return result

    nbm = reserve([3005, 3005, 8405], Fraction(0), 0)
    assert nbm["fits"] is True and nbm["comparison_attempts"] == "0 + 3 = 3 <= 5"
    swath, datachain, s7cmd = nbm["reserve"]
    assert (swath["reserved_s"], datachain["reserved_s"], s7cmd["reserved_s"]) == (
        3605,
        3605,
        9005,
    )
    assert f"3,605 s for Swath and for DataChain (USD {Decimal(swath['usd']):.4f} each)" in change
    assert f"9,005 s for s7cmd (USD {Decimal(s7cmd['usd']):.4f})" in change
    assert f"USD {Decimal(nbm['reserve_usd']):.4f} in all, which fits" in change
    rclone = reserve([4205], Fraction("4.99"), 3)
    assert rclone["fits"] is True and rclone["comparison_attempts"] == "3 + 1 = 4 <= 5"
    assert reserve([4205], Fraction("5.00"), 3)["fits"] is False
    assert rclone["reserve"][0]["reserved_s"] == 4805
    assert f"reserved 4,805 s (USD {Decimal(rclone['reserve'][0]['usd']):.4f})" in change
    assert "at or under USD 4.99" in change


def _live_scale_change() -> str:
    methodology = (ROOT / "docs/methodology.md").read_text()
    start = methodology.index("**A live scale stage: five single runs of Swath on live S3")
    return " ".join(methodology[start : methodology.index("\n### Stage 2", start)].split())


LIVE_SCALE_TERMS = ROOT / "benchmark/plans/campaigns/swath-live-scale-2026-12.terms.yaml"
LIVE_SCALE_RENDERS = [2405, 2405, 3005, 3005, 9605]
"""The five runs' rendered maxRunDuration, in dispatch order (test_campaign.py
checks the renders)."""


def test_the_live_scale_terms_are_its_own() -> None:
    """USD 20 and five attempts, under a name no other stage's ledger uses."""
    change = _live_scale_change()
    terms_ = rules.load_terms(LIVE_SCALE_TERMS)
    assert (terms_.ceiling_usd, terms_.ceiling_attempts, terms_.allowance_s) == (
        Decimal("20.00"),
        5,
        600,
    )
    assert "USD 20 and 5 attempts" in change
    assert f"with the suite label `{terms_.name}`" in change
    assert len(terms_.name) <= 37
    others = (ROOT / "benchmark/plans/campaigns").glob("*.terms.yaml")
    names = {rules.load_terms(path).name for path in others if path != LIVE_SCALE_TERMS}
    assert terms_.name not in names


def test_the_live_scale_reserves_are_the_calculators() -> None:
    """Each run's reservation, as the methodology's table states it; all five
    fit from nothing; the last fits while the stage's spend is at or under
    USD 15.90, with four attempts used."""
    change = _live_scale_change()
    rates = rules.load_rates(ROOT / "benchmark/plans/spot-rates.yaml", [])
    terms_ = rules.load_terms(LIVE_SCALE_TERMS)

    def reserve(durations: list[int], spend: Fraction, used: int) -> dict[str, Any]:
        result: dict[str, Any] = rules.reserve(
            terms_,
            rates,
            spent=spend,
            spent_basis="the stage's ledger",
            attempts_used=used,
            outstanding=[],
            proposed=[("n4-highcpu-64", "us-east1", seconds) for seconds in durations],
        )
        return result

    whole = reserve(LIVE_SCALE_RENDERS, Fraction(0), 0)
    assert whole["fits"] is True and whole["comparison_attempts"] == "0 + 5 = 5 <= 5"
    assert f"reserves USD {Decimal(whole['reserve_usd']):.4f} for all five" in change
    for render, entry in zip(LIVE_SCALE_RENDERS, whole["reserve"], strict=True):
        assert entry["reserved_s"] == render + 600
        row = f"| {render:,} s | {render + 600:,} s | {Decimal(entry['usd']):.4f} |"
        assert row in change
    last = reserve([9605], Fraction("15.90"), 4)
    assert last["fits"] is True and last["comparison_attempts"] == "4 + 1 = 5 <= 5"
    assert reserve([9605], Fraction("15.91"), 4)["fits"] is False
    assert "fits at USD 15.90 of prior spend and fails at USD 15.91" in change


def test_the_live_scale_claim_ceiling_is_the_september_releases() -> None:
    """The stage registers the 2026-09 release's ceiling, key for key, with
    controlled_replay_diagnostics false (no replay row), and, as 2026-09, does
    not state wall_time_comparison, so its rows keep their derived rate."""
    change = _live_scale_change()
    publishing = (ROOT / "benchmark/docs/publishing.md").read_text()
    september = json.loads((ROOT / "results/2026-09-scale-diagnostics/manifest.json").read_text())[
        "claim_ceiling"
    ]
    assert september == {
        "calibrated_replay_benchmark": False,
        "controlled_replay_diagnostics": True,
        "live_s3_performance": False,
        "universal_tool_ranking": False,
    }
    for key in september:
        assert f"| `{key}` |" in publishing
        assert f"`{key}`" in change
    assert (
        "`calibrated_replay_benchmark`, `live_s3_performance` and "
        "`universal_tool_ranking` false, and `controlled_replay_diagnostics` false here"
    ) in change
    assert "does not state `wall_time_comparison`" in change
    assert "A key a release does not state claims nothing" in publishing
