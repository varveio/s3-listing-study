"""The load-time gate on ``capacity_status: calibrated`` (``benchmark.calibration``).

A plan claiming a calibrated instrument loads only when it names a committed
calibration record that lists a passing pair for each of its cells. The
committed timed NARA stage is the worked case: its measurement plan names a
record that does not exist yet, so it is refused at HEAD.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import benchmark.calibration as calibration
import benchmark.plan as bench

ROOT = Path(__file__).parents[2]
TIMED = ROOT / "benchmark/plans/campaigns/nara-replay/timed-20261217"
PLAN = "nara-1950-census.yaml"
RECORD = "receipts/nara-timed-calibration-20261217/calibration.json"


def _side(
    attempt: str, wall: str, *, met: bool = True, grade: str = "TIMING_VALID"
) -> dict[str, Any]:
    return {
        "attempt_id": attempt,
        "conditions_met": met,
        "replay_timing": grade,
        "wall_seconds": wall,
    }


def calibration_record(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    cells: dict[str, dict[str, Any]] | None = None,
) -> Path:
    """A calibration record under ``root`` covering every candidate cell of the
    timed stage, each pair passing unless ``cells`` overrides it; the gate reads
    records from ``root`` for the rest of the test."""
    candidate = bench.Plan.load(TIMED / "calibration-candidate" / PLAN)
    listed = []
    for case in candidate.cases:
        cell = {
            "tool": case.tool,
            "cell_sha256": calibration.cell_sha256(case),
            "verdict": "pass",
            "candidate": _side(f"{case.tool}.candidate.s1", "100.0"),
            "control": _side(f"{case.tool}.control.s1", "95.5"),
        }
        cell.update((cells or {}).get(case.tool, {}))
        listed.append(cell)
    path = root / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"calibration_version": 1, "band": "0.10", "cells": listed}), encoding="utf-8"
    )
    monkeypatch.setattr(calibration, "REPOSITORY_ROOT", root)
    return path


def _copy(tmp_path: Path, arm: str, edit: tuple[str, str] | None = None) -> Path:
    """A copy of one of the stage's plans outside the tree, optionally edited."""
    text = (TIMED / arm / PLAN).read_text(encoding="utf-8")
    if edit is not None:
        assert edit[0] in text
        text = text.replace(edit[0], edit[1], 1)
    path = tmp_path / "plans" / arm / PLAN
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_the_timed_measurement_plan_is_refused_until_its_record_is_committed() -> None:
    assert not (ROOT / RECORD).exists()
    with pytest.raises(bench.CalibrationRefused, match="not a file in this checkout"):
        bench.Plan.load(TIMED / "measurement" / PLAN)


def test_a_passing_record_admits_the_measurement_plan_whose_cells_it_lists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calibration_record(tmp_path, monkeypatch)
    plan = bench.Plan.load(TIMED / "measurement" / PLAN)
    assert len(plan.cases) == 6
    assert {case.replay.capacity_status for case in plan.cases if case.replay} == {"calibrated"}


def test_the_candidate_arm_and_its_measurement_share_a_cell_and_the_control_does_not() -> None:
    """Purpose and capacity status are what a calibration arm and its
    measurement differ in; the control's larger server is a different cell."""
    candidate = bench.Plan.load(TIMED / "calibration-candidate" / PLAN).cases
    control = bench.Plan.load(TIMED / "calibration-control" / PLAN).cases
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(calibration, "refusal", lambda *_args, **_kwargs: None)
        measurement = bench.Plan.load(TIMED / "measurement" / PLAN).cases
    for ours, theirs, larger in zip(candidate, measurement, control, strict=True):
        assert calibration.cell_sha256(ours) == calibration.cell_sha256(theirs)
        assert calibration.cell_sha256(ours) != calibration.cell_sha256(larger)


def test_a_failed_pair_refuses_its_cell_until_the_plan_excludes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Per configuration: s7cmd not timeable leaves the other five to run, by
    the one edit the stage allows, moving the cell to exclude."""
    calibration_record(
        tmp_path,
        monkeypatch,
        cells={"s7cmd": {"verdict": "fail", "candidate": _side("s", "1", grade="CAPACITY_FAILED")}},
    )
    with pytest.raises(bench.CalibrationRefused, match=r"s7cmd.*not timeable at this allocation"):
        bench.Plan.load(TIMED / "measurement" / PLAN)
    row = (
        "  s7cmd:\n    cases:\n      - {mode: recursive-tsv-nosort, concurrency: 64, "
        "config: {parallel_depth: 2}, purpose: measurement}\n"
    )
    edited = _copy(tmp_path, "measurement", (row, ""))
    text = edited.read_text(encoding="utf-8")
    edited.write_text(
        text.replace(
            "exclude:\n",
            'exclude:\n  - {tool: s7cmd, reason: "not timeable at this allocation (the record)"}\n',
            1,
        ),
        encoding="utf-8",
    )
    assert sorted(case.tool for case in bench.Plan.load(edited).cases) == [
        "daft",
        "datachain",
        "ps3",
        "s3p",
        "swath",
    ]


@pytest.mark.parametrize(
    ("override", "why"),
    (
        ({"control": _side("c", "95.5", grade="PRESSURE_DEGRADED")}, "not TIMING_VALID"),
        ({"candidate": _side("c", "100.0", met=False)}, "completion conditions"),
        ({"candidate": _side("c", "105.1")}, r"exceeds 0\.10 x 95\.5"),
    ),
)
def test_a_pass_its_own_readings_contradict_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override: dict[str, Any], why: str
) -> None:
    calibration_record(tmp_path, monkeypatch, cells={"ps3": override})
    with pytest.raises(bench.CalibrationRefused, match=f"ps3.*{why}"):
        bench.Plan.load(TIMED / "measurement" / PLAN)


def test_the_band_is_inclusive_and_reads_the_control_as_reference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calibration_record(
        tmp_path,
        monkeypatch,
        cells={"daft": {"candidate": _side("a", "110.0"), "control": _side("b", "100.0")}},
    )
    assert len(bench.Plan.load(TIMED / "measurement" / PLAN).cases) == 6


def test_a_record_listing_only_the_control_cell_does_not_cover_the_measurement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    control = bench.Plan.load(TIMED / "calibration-control" / PLAN).cases
    swath = next(case for case in control if case.tool == "swath")
    calibration_record(
        tmp_path, monkeypatch, cells={"swath": {"cell_sha256": calibration.cell_sha256(swath)}}
    )
    with pytest.raises(bench.CalibrationRefused, match="lists no cell"):
        bench.Plan.load(TIMED / "measurement" / PLAN)


@pytest.mark.parametrize(
    ("arm", "edit", "why"),
    (
        (
            "measurement",
            (f"calibration_record: {RECORD}\n", ""),
            "names no calibration_record",
        ),
        (
            "calibration-candidate",
            ("replay:\n", f"calibration_record: {RECORD}\n\nreplay:\n"),
            "no case claims capacity_status calibrated",
        ),
        (
            "measurement",
            (f"calibration_record: {RECORD}", "calibration_record: ../receipts/x.json"),
            "under receipts/",
        ),
        (
            "measurement",
            (f"calibration_record: {RECORD}", "calibration_record: receipts/../x.json"),
            "escapes receipts/",
        ),
    ),
)
def test_the_record_reference_is_required_exactly_where_it_means_something(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arm: str,
    edit: tuple[str, str],
    why: str,
) -> None:
    calibration_record(tmp_path, monkeypatch)
    with pytest.raises(bench.CalibrationRefused, match=why):
        bench.Plan.load(_copy(tmp_path, arm, edit))


@pytest.mark.parametrize(
    "document",
    (
        {"calibration_version": 2, "band": "0.10", "cells": []},
        {"calibration_version": 1, "band": 0.1, "cells": []},
        {"calibration_version": 1, "band": "0.10", "cells": []},
        {"calibration_version": 1, "band": "0.10", "cells": [{"tool": "daft"}]},
    ),
)
def test_a_malformed_record_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, document: dict[str, Any]
) -> None:
    path = calibration_record(tmp_path, monkeypatch)
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(bench.CalibrationRefused):
        bench.Plan.load(TIMED / "measurement" / PLAN)


def test_the_qualifications_old_side_is_not_the_calibrated_cell() -> None:
    """The build's side of each qualification pair is the calibration's
    candidate; the v0.6.0 side, differing only in the image, is another cell,
    so a record listing it would not cover a measurement on the build."""
    old = bench.Plan.load(TIMED / "qualification-v0.6.0" / PLAN).cases
    build = bench.Plan.load(TIMED / "calibration-candidate" / PLAN).cases
    for ours, theirs in zip(old, build, strict=True):
        assert calibration.cell_sha256(ours) != calibration.cell_sha256(theirs)
