"""The load-time gate on ``capacity_status: calibrated``.

A replay case may claim a calibrated instrument only by naming the committed
calibration record that calibrated it (docs/methodology.md, Stage 1: "a
committed diagnostic receipt showing ... that its subject wall time agrees,
within a predeclared uncertainty band, with a paired materially
overprovisioned replay control"). Without this gate a plan could state the
status before any record existed, and nothing but review would notice.

The plan names the record once, at its top level (``calibration_record``, a
path under ``receipts/``). The record lists each calibrated cell by a digest of
everything that would have to match between the calibration's candidate arm
and the measurement (:func:`cell_sha256`), with the pair's readings and its
verdict. A case is admitted only if its cell is listed with verdict ``pass``
and the listed readings support it: both sides met their completion
conditions, both were graded ``TIMING_VALID``, and the candidate's wall is
within the record's band of the control's. The verdict is the record's; the
gate re-checks the arithmetic it states, it does not re-read evidence.

Like the qualification gate on replay images (``replay.py``), it protects
against a plan claiming calibration by mistake. It does not establish that the
record's readings are true: review of the record does that, and the record
must be committed for that review to have happened, which a load cannot see.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - import for types only
    from benchmark.plan import Case

CALIBRATION_VERSION = 1
# Where ``calibration_record`` paths are resolved: the repository checkout.
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
RECORD_KEYS = ("calibration_version", "band", "cells")
CELL_KEYS = ("tool", "cell_sha256", "verdict", "candidate", "control")
SIDE_KEYS = ("attempt_id", "conditions_met", "replay_timing", "wall_seconds")
VERDICTS = ("pass", "fail")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class CalibrationError(Exception):
    """A calibration record that cannot be read, or a case it does not cover."""


def cell_sha256(case: Case) -> str:
    """The digest a calibration record lists a cell under.

    Everything that defines the cell except what a calibration arm and its
    measurement are meant to differ in: the purpose (and the label and
    repetitions that carry it) and the replay capacity status. So the
    candidate arm's case and the measurement case of one cell share a digest,
    and the control arm's, whose server allocation differs, does not.
    """
    if case.replay is None:
        raise CalibrationError(f"{case.tool} {case.label}: a real-S3 case has no calibration")
    replay = case.replay.as_dict()
    replay.pop("capacity_status", None)
    document = {
        "tool": case.tool,
        "mode": case.mode,
        "config": [list(pair) for pair in case.config],
        "auth_role": case.auth_role,
        "resources": {
            "vcpus": case.resources.vcpus,
            "memory_gb": case.resources.memory_gb,
            "machine_type": case.resources.machine_type,
            "container_memory_gb": case.resources.container_memory_gb,
        },
        "timeout_s": case.timeout_s,
        "heap_percent": case.heap_percent,
        "replay": replay,
    }
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _mapping(value: object, keys: tuple[str, ...], where: str) -> Mapping[str, Any]:
    if not isinstance(value, dict) or set(value) != set(keys):
        raise CalibrationError(f"{where} must be a mapping with exactly the keys {', '.join(keys)}")
    return value


def _decimal(value: object, where: str) -> Decimal:
    if not isinstance(value, str):
        raise CalibrationError(f"{where} must be a quoted decimal string")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise CalibrationError(f"{where} is not a decimal: {value!r}") from None
    if not number.is_finite() or number <= 0:
        raise CalibrationError(f"{where} must be finite and positive")
    return number


def load_record(path: Path) -> tuple[Decimal, dict[tuple[str, str], Mapping[str, Any]]]:
    """The band and the cells, keyed ``(tool, cell_sha256)``; refuses a malformed record."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CalibrationError(f"calibration record {path} cannot be read: {exc}") from None
    record = _mapping(document, RECORD_KEYS, f"calibration record {path}")
    if record["calibration_version"] != CALIBRATION_VERSION:
        raise CalibrationError(f"{path}: calibration_version must be {CALIBRATION_VERSION}")
    band = _decimal(record["band"], f"{path}: band")
    if not isinstance(record["cells"], list) or not record["cells"]:
        raise CalibrationError(f"{path}: cells must be a non-empty list")
    cells: dict[tuple[str, str], Mapping[str, Any]] = {}
    for index, item in enumerate(record["cells"]):
        where = f"{path}: cells[{index}]"
        cell = _mapping(item, CELL_KEYS, where)
        if not isinstance(cell["tool"], str) or not _SHA256.fullmatch(str(cell["cell_sha256"])):
            raise CalibrationError(f"{where}: tool must be a name and cell_sha256 64 hex digits")
        if cell["verdict"] not in VERDICTS:
            raise CalibrationError(f"{where}: verdict must be one of {', '.join(VERDICTS)}")
        for side in ("candidate", "control"):
            reading = _mapping(cell[side], SIDE_KEYS, f"{where}.{side}")
            if not isinstance(reading["conditions_met"], bool):
                raise CalibrationError(f"{where}.{side}: conditions_met must be a boolean")
            _decimal(reading["wall_seconds"], f"{where}.{side}.wall_seconds")
        key = (cell["tool"], cell["cell_sha256"])
        if key in cells:
            raise CalibrationError(f"{where}: lists {key[0]} {key[1][:12]} twice")
        cells[key] = cell
    return band, cells


def _supports_pass(cell: Mapping[str, Any], band: Decimal) -> str | None:
    """Why the record's own readings do not support its ``pass``, or ``None``."""
    candidate, control = cell["candidate"], cell["control"]
    for name, side in (("candidate", candidate), ("control", control)):
        if side["conditions_met"] is not True:
            return f"its {name} did not meet its completion conditions"
        if side["replay_timing"] != "TIMING_VALID":
            return f"its {name} was graded {side['replay_timing']}, not TIMING_VALID"
    wall = Decimal(candidate["wall_seconds"])
    reference = Decimal(control["wall_seconds"])
    if abs(wall - reference) > band * reference:
        return (
            f"|{wall} - {reference}| = {abs(wall - reference)} s exceeds "
            f"{band} x {reference} = {band * reference} s"
        )
    return None


def _record_path(reference: object, root: Path, plan_path: Path) -> Path:
    if not isinstance(reference, str) or not reference.startswith("receipts/"):
        raise CalibrationError(
            f"plan {plan_path}: calibration_record must be a repository-relative path under "
            f"receipts/, not {reference!r}"
        )
    relative = Path(reference)
    if ".." in relative.parts or relative.is_absolute():
        raise CalibrationError(
            f"plan {plan_path}: calibration_record {reference!r} escapes receipts/"
        )
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise CalibrationError(
            f"plan {plan_path} claims a calibrated replay instrument and names the calibration "
            f"record {reference}, which is not a file in this checkout: a calibrated plan is "
            "dispatched only after its calibration record is committed (docs/methodology.md)"
        )
    return path


def refusal(cases: Iterable[Case], reference: object, *, root: Path, plan_path: Path) -> str | None:
    """Why this plan may not load as written, or ``None``.

    Every case claiming ``calibrated`` must be covered by a passing cell of the
    named record; a record named by a plan with no calibrated case is refused
    too, so the field never sits on a plan it says nothing about.
    """
    calibrated = [
        case
        for case in cases
        if case.replay is not None and case.replay.capacity_status == "calibrated"
    ]
    if not calibrated:
        if reference is None:
            return None
        return (
            f"plan {plan_path} names a calibration_record but no case claims "
            "capacity_status calibrated"
        )
    if reference is None:
        return (
            f"plan {plan_path} claims capacity_status calibrated but names no "
            "calibration_record: a calibrated case needs the committed record that "
            "calibrated it (docs/methodology.md, Stage 1)"
        )
    try:
        band, cells = load_record(_record_path(reference, root, plan_path))
    except CalibrationError as exc:
        return str(exc)
    for case in calibrated:
        digest = cell_sha256(case)
        cell = cells.get((case.tool, digest))
        if cell is None:
            return (
                f"'tools.{case.tool}' {case.label} in {plan_path} claims calibration, but "
                f"{reference} lists no cell {digest[:12]} for it"
            )
        if cell["verdict"] != "pass":
            return (
                f"'tools.{case.tool}' {case.label} in {plan_path}: {reference} records its "
                "calibration pair as failed, so it is not timeable at this allocation"
            )
        why = _supports_pass(cell, band)
        if why is not None:
            return (
                f"'tools.{case.tool}' {case.label} in {plan_path}: {reference} records a pass "
                f"its own readings do not support: {why}"
            )
    return None
