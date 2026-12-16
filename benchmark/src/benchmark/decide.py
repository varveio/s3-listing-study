"""``campaign decide``: the screening rules of a functional replay screen, applied to a ledger.

Normative reference: ``docs/methodology.md``, *Material screening change —
2026-12-16* (rules 1 to 3, selection, the spend ceiling and its reserve). This
module applies those rules as written to what a campaign recorded; it reads the
ledger, the attempts' bound ``result.json`` and, when given, the provider's job
records, and it never dispatches, retries or writes anything but its own
decision record.

What the rules leave to a plan — which modes accumulate, which are single
continuation chains, the selection categories and their documented default
widths, per-mode count exclusions, the staged count — is read from the plan's
decisions file (``<bucket>.decisions.yaml`` beside the plan), never from code.
A fact the inputs do not settle is reported ``undetermined`` with its reason.

A projected figure (rule 3) is emitted as an input to report prose, with the
attempt it was computed from and its assumptions. It is never a row: ``purpose``
has no value for it and publication has no status for it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import yaml

from benchmark import fixture_rows, report, verify
from benchmark import plan as bench
from benchmark import replay as replay_contract
from benchmark.ledger import TERMINAL_STATES, CampaignError, attempt_rows, ledger

RECORD_VERSION = "campaign-decide/1"
DECISIONS_VERSION = 1
DECISIONS_SUFFIX = ".decisions.yaml"
SPOT_RATES = bench.bench_dir() / "spot-rates.yaml"

# Rule 1's vocabulary, as the methodology enumerates it.
PASS = "pass"
TOOL_RESULT = "tool-result"
UNRESOLVED = "unresolved-infrastructure"
INCONCLUSIVE = "inconclusive"
UNDETERMINED = "undetermined"

SPOT_PREEMPTION = "spot-preemption"
INSTRUMENT_REFUSAL = "instrument-refusal"
PRESSURE_TIMEOUT = "timeout-under-instrument-pressure"
PRESSURE_GRADES = (replay_contract.PRESSURE_DEGRADED, replay_contract.CAPACITY_FAILED)

# A cell's resolved outcome.
CELL_PASS = "pass"
CELL_TOOL_RESULT = "tool-result"
CELL_UNRESOLVED = "unresolved"
CELL_REPLACEMENT_OWED = "replacement-owed"
CELL_UNDETERMINED = "undetermined"

# Rule 2's three verdicts.
ADVANCE = "advance"
CONFIRM_ONCE = "confirm-once"
NO_FURTHER_SPEND = "no-further-spend"
CONFIRM_FLOOR = 0.80

FIVE_FIELDS = ("key", "size", "etag", "mtime", "storage_class")
PAGE_KEYS = 1000
SHAPES = replay_contract.INJECT_SHAPES
WORKER_PAGE = "worker_page"
# Batch's documented exit code for a task whose Spot VM was preempted; the job's
# terminal status event quotes the task event that carries it.
PREEMPTION_EVENT = re.compile(r"preemption|exit code 50001", re.IGNORECASE)
# What the evidence state is when this run did not read an attempt's evidence
# at all (offline, and absent from the local mirror). Not a report state.
NOT_READ = "NOT_READ"


class DecideError(CampaignError):
    """An input the rules cannot be applied to: a malformed or contradictory declaration."""


# --------------------------------------------------------------------------- declarations


@dataclass(frozen=True)
class ModeRef:
    tool: str
    mode: str

    def label(self) -> str:
        return f"{self.tool} {self.mode}"


@dataclass(frozen=True)
class CountExclusion:
    ref: ModeRef
    rows: int
    reason: str


@dataclass(frozen=True)
class SerialMode:
    ref: ModeRef
    claims: tuple[str, ...]
    other_shapes: Mapping[str, int]


@dataclass(frozen=True)
class CategoryEntry:
    ref: ModeRef
    default: Mapping[str, object] | None
    source: str


@dataclass(frozen=True)
class Campaign:
    draw_seed: int
    ceiling_usd: float
    ceiling_attempts: int
    provisioning_allowance_s: int


@dataclass(frozen=True)
class Declarations:
    """What one rung's plan leaves to itself, read from its decisions file."""

    path: Path
    sha256: str
    plan_sha256: str
    rung: str
    first_rung: bool
    staged_rows: int
    exclusions: tuple[CountExclusion, ...]
    accumulating: Mapping[ModeRef, str]
    serial: Mapping[ModeRef, SerialMode]
    categories: Mapping[str, tuple[CategoryEntry, ...]]
    assisted: tuple[ModeRef, ...]
    rung_bound_config_keys: tuple[str, ...]
    campaign: Campaign

    def category_of(self, ref: ModeRef) -> tuple[str, CategoryEntry] | None:
        for name, entries in self.categories.items():
            for entry in entries:
                if entry.ref == ref:
                    return name, entry
        return None

    def excluded_rows(self, ref: ModeRef) -> int:
        return sum(item.rows for item in self.exclusions if item.ref == ref)


def decisions_path_for(plan_path: Path) -> Path:
    """``<bucket>.decisions.yaml`` beside ``<bucket>.yaml``."""
    return plan_path.with_name(plan_path.stem + DECISIONS_SUFFIX)


def _keys(
    table: object, allowed: Sequence[str], required: Sequence[str], where: str
) -> dict[str, Any]:
    if not isinstance(table, dict):
        raise DecideError(f"{where} must be a mapping")
    unknown = sorted(set(table) - set(allowed))
    missing = sorted(set(required) - set(table))
    if unknown or missing:
        raise DecideError(f"{where}: unknown key(s) {unknown}, missing key(s) {missing}")
    return cast(dict[str, Any], table)


def _int(value: object, where: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise DecideError(f"{where} must be an integer >= {minimum}")
    return value


def _str(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DecideError(f"{where} must be a non-empty string")
    return value


def _ref(entry: Mapping[str, Any], where: str) -> ModeRef:
    return ModeRef(
        _str(entry.get("tool"), f"{where}.tool"), _str(entry.get("mode"), f"{where}.mode")
    )


def load_declarations(path: Path, plan: bench.Plan) -> Declarations:
    """Read and check one rung's decisions file against the plan it declares for."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DecideError(f"decisions file {path} is not readable: {exc}") from None
    doc = _keys(
        yaml.safe_load(raw),
        (
            "decisions_version",
            "plan",
            "plan_sha256",
            "rung",
            "staged_count",
            "accumulating",
            "serial",
            "categories",
            "assisted",
            "rung_bound_config_keys",
            "campaign",
        ),
        ("decisions_version", "plan", "plan_sha256", "rung", "staged_count", "campaign"),
        f"decisions file {path}",
    )
    if doc["decisions_version"] != DECISIONS_VERSION:
        raise DecideError(f"{path}: decisions_version must be {DECISIONS_VERSION}")
    if doc["plan"] != plan.path.name:
        raise DecideError(f"{path} declares for {doc['plan']!r}, not {plan.path.name!r}")
    if doc["plan_sha256"] != plan.digest:
        raise DecideError(
            f"{path} was written for plan bytes {doc['plan_sha256']}; {plan.path} is now "
            f"{plan.digest}. A changed plan is a new plan: review its declarations again"
        )
    rung = _keys(doc["rung"], ("name", "first"), ("name", "first"), f"{path}: rung")
    if not isinstance(rung["first"], bool):
        raise DecideError(f"{path}: rung.first must be a boolean")
    staged = _keys(doc["staged_count"], ("rows", "exclusions"), ("rows",), f"{path}: staged_count")
    exclusions = tuple(
        CountExclusion(
            _ref(item, f"{path}: staged_count.exclusions"),
            _int(item.get("rows"), f"{path}: exclusion rows"),
            _str(item.get("reason"), f"{path}: exclusion reason"),
        )
        for item in (
            _keys(
                entry,
                ("tool", "mode", "rows", "reason"),
                ("tool", "mode", "rows", "reason"),
                f"{path}: exclusion",
            )
            for entry in staged.get("exclusions") or []
        )
    )
    accumulating: dict[ModeRef, str] = {}
    for entry in doc.get("accumulating") or []:
        item = _keys(
            entry, ("tool", "mode", "basis"), ("tool", "mode", "basis"), f"{path}: accumulating"
        )
        accumulating[_ref(item, f"{path}: accumulating")] = _str(item["basis"], "basis")
    serial: dict[ModeRef, SerialMode] = {}
    for entry in doc.get("serial") or []:
        item = _keys(
            entry,
            ("tool", "mode", "claims", "other_shapes"),
            ("tool", "mode", "claims"),
            f"{path}: serial",
        )
        claims = item["claims"]
        if not isinstance(claims, list) or not claims:
            raise DecideError(
                f"{path}: a serial mode cites its tool entry's claims (non-empty list)"
            )
        others = _keys(
            item.get("other_shapes") or {},
            [s for s in SHAPES if s != WORKER_PAGE],
            (),
            f"{path}: other_shapes",
        )
        ref = _ref(item, f"{path}: serial")
        serial[ref] = SerialMode(
            ref,
            tuple(_str(claim, "claim") for claim in claims),
            {
                shape: _int(others.get(shape, 0), f"{path}: other_shapes.{shape}")
                for shape in SHAPES
                if shape != WORKER_PAGE
            },
        )
    categories: dict[str, tuple[CategoryEntry, ...]] = {}
    raw_categories = doc.get("categories") or {}
    if not isinstance(raw_categories, dict):
        raise DecideError(f"{path}: categories must map a name to its eligible modes")
    for name, entries in raw_categories.items():
        if not isinstance(entries, list):
            raise DecideError(f"{path}: category {name!r} must list its eligible modes")
        parsed = []
        for entry in entries:
            item = _keys(
                entry,
                ("tool", "mode", "default", "source"),
                ("tool", "mode", "source"),
                f"{path}: {name}",
            )
            default = item.get("default")
            if default is not None and not isinstance(default, dict):
                raise DecideError(f"{path}: {name} default must be a mapping of config keys")
            parsed.append(
                CategoryEntry(
                    _ref(item, f"{path}: {name}"), default, _str(item["source"], "source")
                )
            )
        categories[_str(name, "category name")] = tuple(parsed)
    assisted = tuple(
        _ref(
            _keys(entry, ("tool", "mode"), ("tool", "mode"), f"{path}: assisted"),
            f"{path}: assisted",
        )
        for entry in doc.get("assisted") or []
    )
    bound_keys = doc.get("rung_bound_config_keys") or []
    if not isinstance(bound_keys, list) or not all(isinstance(key, str) for key in bound_keys):
        raise DecideError(f"{path}: rung_bound_config_keys must be a list of config keys")
    campaign = _keys(
        doc["campaign"],
        ("draw_seed", "ceiling_usd", "ceiling_attempts", "provisioning_allowance_s"),
        ("draw_seed", "ceiling_usd", "ceiling_attempts", "provisioning_allowance_s"),
        f"{path}: campaign",
    )
    ceiling = campaign["ceiling_usd"]
    if isinstance(ceiling, bool) or not isinstance(ceiling, int | float) or ceiling <= 0:
        raise DecideError(f"{path}: campaign.ceiling_usd must be a positive number")

    # Every declared mode is one the plan runs, and a mode sits in at most one of
    # serial, a category, or assisted: those three are what selects it.
    planned = {ModeRef(case.tool, case.mode) for case in plan.cases}
    placed: dict[ModeRef, str] = {}
    declared: list[tuple[ModeRef, str]] = [
        *((ref, "serial") for ref in serial),
        *(
            (entry.ref, f"category {name}")
            for name, entries in categories.items()
            for entry in entries
        ),
        *((ref, "assisted") for ref in assisted),
    ]
    for ref, where in declared:
        if ref in placed:
            raise DecideError(f"{path}: {ref.label()} is declared both {placed[ref]} and {where}")
        placed[ref] = where
    for ref in [*placed, *accumulating, *(item.ref for item in exclusions)]:
        if ref not in planned:
            raise DecideError(f"{path}: {ref.label()} is declared but the plan runs no such mode")
    return Declarations(
        path=path,
        sha256=hashlib.sha256(raw).hexdigest(),
        plan_sha256=str(doc["plan_sha256"]),
        rung=_str(rung["name"], "rung.name"),
        first_rung=bool(rung["first"]),
        staged_rows=_int(staged["rows"], f"{path}: staged_count.rows", minimum=1),
        exclusions=exclusions,
        accumulating=accumulating,
        serial=serial,
        categories=categories,
        assisted=assisted,
        rung_bound_config_keys=tuple(bound_keys),
        campaign=Campaign(
            draw_seed=_int(campaign["draw_seed"], "draw_seed"),
            ceiling_usd=float(ceiling),
            ceiling_attempts=_int(campaign["ceiling_attempts"], "ceiling_attempts", minimum=1),
            provisioning_allowance_s=_int(campaign["provisioning_allowance_s"], "allowance"),
        ),
    )


# --------------------------------------------------------------------------- configurations


@dataclass(frozen=True, order=True)
class Configuration:
    """A tool, a mode and its knobs: what a selection category chooses between.

    The same configuration on two rungs is two cells (two case ids). Config keys
    the decisions file names as rung-bound (a companion's digest) are left out,
    so a configuration is recognised across fixtures.
    """

    tool: str
    mode: str
    knobs: tuple[tuple[str, str], ...]

    @property
    def ref(self) -> ModeRef:
        return ModeRef(self.tool, self.mode)

    def label(self) -> str:
        knobs = ",".join(f"{key}={value}" for key, value in self.knobs)
        return f"{self.tool} {self.mode}" + (f" {knobs}" if knobs else "")

    def knob(self, key: str) -> str | None:
        return dict(self.knobs).get(key)


def configuration_of(
    tool: str, config: Mapping[str, object], bound: Sequence[str]
) -> Configuration:
    return Configuration(
        tool,
        str(config.get("mode")),
        tuple(
            sorted(
                (str(key), json.dumps(value, sort_keys=True))
                for key, value in config.items()
                if key != "mode" and key not in bound
            )
        ),
    )


def at_default(config: Configuration, default: Mapping[str, object] | None) -> bool | None:
    if default is None:
        return None
    return all(
        config.knob(key) == json.dumps(value, sort_keys=True) for key, value in default.items()
    )


# --------------------------------------------------------------------------- staged count


@dataclass(frozen=True)
class StagedCount:
    rows: int | None
    declared: int
    manifest_rows: int | None
    source: str
    note: str


class _BytesStore:
    """A fixture_rows store that answers from bytes already on disk."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self, uri: str) -> bytes:
        return self._data


def staged_count(
    plan: bench.Plan, decl: Declarations, manifests: Mapping[str, bytes], *, offline: bool
) -> StagedCount:
    """The rung's staged count: its fixture manifest's row total, checked against the declaration.

    The methodology defines the staged count as the manifest's row total, so the
    manifest is read when it can be (a local copy that hashes to the plan's
    ``fixture_sha256``, else the staged object unless ``--offline``). Where it
    cannot be read, the declared value is used and labelled as such; where the
    two disagree, the count is undetermined.
    """
    backend = None if plan.replay is None else plan.replay.backend
    if backend is None:
        return StagedCount(
            decl.staged_rows, decl.staged_rows, None, "declared", "plan has no replay fixture"
        )
    if backend.fixture_sha256 in manifests:
        derived = fixture_rows.derive(backend, _BytesStore(manifests[backend.fixture_sha256]))
    elif offline:
        derived = fixture_rows.FixtureRows(
            None, None, False, "not read (--offline, no local manifest)"
        )
    else:
        derived = fixture_rows.bounded(
            backend, fixture_rows.GcsStore(), fixture_rows.DERIVE_TIMEOUT_S
        )
    if derived.rows is None:
        return StagedCount(
            decl.staged_rows,
            decl.staged_rows,
            None,
            "declared",
            f"manifest not read: {derived.note}",
        )
    if derived.rows != decl.staged_rows:
        return StagedCount(
            None,
            decl.staged_rows,
            derived.rows,
            "undetermined",
            f"declared {decl.staged_rows}, but the manifest totals {derived.rows}",
        )
    return StagedCount(derived.rows, decl.staged_rows, derived.rows, "manifest", derived.note)


# --------------------------------------------------------------------------- attempts


@dataclass(frozen=True)
class AttemptView:
    """What rule 1 and the spend account read of one ledger row and its evidence."""

    attempt_id: str
    case_id: str
    attempt: int
    group_id: str
    tool: str
    config: Mapping[str, object]
    state: str
    machine_type: str
    container_memory_gb: int | None
    recorded_at: str
    settled_at: str | None
    max_run_s: int | None
    evidence_state: str
    evidence_source: str
    replay_state: str = "-"
    replay_refusals: tuple[str, ...] = ()
    timing: str = "-"
    exit_code: object = None
    worker_exit: object = None
    worker_refusal: str | None = None
    timed_out: object = None
    subject_started: bool | None = None
    instrument_errors: tuple[str, ...] = ()
    row_count: object = None
    wall_seconds: object = None
    max_rss_kb: object = None
    shape_requests: Mapping[str, float] | None = None
    http_errors: float | None = None
    worker_page_deadline_ms: float | None = None
    fields: tuple[str, ...] | None = None
    preempted: bool | None = None
    provider_interval_s: float | None = None


@dataclass(frozen=True)
class Classification:
    cls: str
    reason: str
    detail: str


def _phase_errors(evidence: object) -> tuple[str, ...]:
    errors = evidence.get("errors") if isinstance(evidence, Mapping) else None
    if not isinstance(errors, list):
        return ()
    return tuple(
        f"{item.get('phase')}: {item.get('error')}" if isinstance(item, Mapping) else str(item)
        for item in errors
    )


def _counter_delta(evidence: object, name: str) -> float | None:
    if not isinstance(evidence, Mapping):
        return None
    before = replay_contract.counter_value(evidence.get("before"), name)
    after = replay_contract.counter_value(evidence.get("after"), name)
    return None if before is None or after is None else after - before


def _served_worker_page_ms(document: str | None) -> float | None:
    if document is None:
        return None
    try:
        backend = replay_contract.parse_document(document).backend
    except replay_contract.ReplayError:
        return None
    deadlines = dict(backend.latency_deadlines_ms or ())
    if WORKER_PAGE not in deadlines or backend.latency_scale is None:
        return None
    return replay_contract.served_deadline_ns(deadlines[WORKER_PAGE], backend.latency_scale) / 1e6


def _max_run_s(request_json: str) -> int | None:
    try:
        value = json.loads(request_json)["taskGroups"][0]["taskSpec"]["maxRunDuration"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        return None
    match = re.fullmatch(r"(\d+)s", str(value))
    return int(match.group(1)) if match else None


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(frozen=True)
class ProviderJob:
    """The parts of a Batch job record decide reads: its interval and whether it was preempted."""

    preempted: bool
    interval_s: float | None


def load_provider_jobs(paths: Sequence[Path]) -> dict[str, ProviderJob]:
    """Batch job records (``gcloud batch jobs list|describe --format=json``), by job name."""
    jobs: dict[str, ProviderJob] = {}
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        for job in document if isinstance(document, list) else [document]:
            if not isinstance(job, dict) or not isinstance(job.get("name"), str):
                raise DecideError(f"{path}: not a Batch job record")
            raw_status = job.get("status")
            status: dict[str, Any] = raw_status if isinstance(raw_status, dict) else {}
            events = [e for e in status.get("statusEvents") or [] if isinstance(e, dict)]
            preempted = any(PREEMPTION_EVENT.search(str(e.get("description", ""))) for e in events)
            interval = None
            # A terminal job's last update is its terminal transition.
            if (
                status.get("state") in ("SUCCEEDED", "FAILED", "CANCELLED")
                and job.get("createTime")
                and job.get("updateTime")
            ):
                interval = (
                    _instant(str(job["updateTime"])) - _instant(str(job["createTime"]))
                ).total_seconds()
            jobs[job["name"].rsplit("/", 1)[-1]] = ProviderJob(preempted, interval)
    return jobs


class Evidence:
    """Where each attempt's ``result.json`` is read from: a local mirror, or its recorded prefix.

    A mirror holds ``<attempt_id>/result.json`` or ``<attempt_id>.result.json``.
    The file is copied under a scratch directory named for the attempt, so the
    report's binding (which checks that the prefix's leaf is the attempt id)
    applies to it unchanged. With ``offline``, nothing is read from the cloud: an
    attempt absent from the mirror is ``NOT_READ``, never ``MISSING_EVIDENCE``.
    """

    def __init__(self, mirror: Path | None, *, offline: bool, scratch: Path) -> None:
        self.mirror = mirror
        self.offline = offline
        self.scratch = scratch

    def prefix_for(self, row: sqlite3.Row) -> tuple[str | None, str]:
        attempt_id = str(row["attempt_id"])
        if self.mirror is not None:
            for candidate in (
                self.mirror / attempt_id / "result.json",
                self.mirror / f"{attempt_id}.result.json",
            ):
                if candidate.is_file():
                    local = self.scratch / attempt_id
                    local.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(candidate, local / "result.json")
                    return str(local), "local mirror"
        if self.offline:
            return None, "not read (offline; not in the local mirror)"
        return str(row["result_prefix"]), "recorded prefix"


def observe(
    row: sqlite3.Row,
    *,
    evidence: Evidence | None,
    adapter_root: str,
    jobs: Mapping[str, ProviderJob],
    as_of: str | None,
) -> AttemptView:
    """One ledger row and what its evidence says, through the report's own binding.

    With ``evidence`` None only the ledger and provider facts are read: enough
    for the spend account, which covers every row of the ledger.
    """
    job = jobs.get(str(row["job_name"]))
    settled_at = row["settled_at"]
    state = str(row["state"])
    if as_of is not None and (settled_at is None or _instant(settled_at) > _instant(as_of)):
        state, settled_at = "RUNNING", None
    base = AttemptView(
        attempt_id=str(row["attempt_id"]),
        case_id=str(row["case_id"]),
        attempt=int(row["attempt"]),
        group_id=str(row["group_id"]),
        tool=str(row["tool"]),
        config=json.loads(row["config"]),
        state=state,
        machine_type=str(row["machine_type"]),
        container_memory_gb=row["container_memory_gb"],
        recorded_at=str(row["recorded_at"]),
        settled_at=settled_at,
        max_run_s=_max_run_s(str(row["request_json"])),
        evidence_state=NOT_READ,
        evidence_source="not read (attempt not settled)",
        preempted=None if job is None else job.preempted,
        provider_interval_s=None if job is None else job.interval_s,
    )
    if state not in TERMINAL_STATES or evidence is None:
        return base
    prefix, source = evidence.prefix_for(row)
    if prefix is None:
        return AttemptView(**{**base.__dict__, "evidence_source": source})
    bound = report.row_for(
        cast(sqlite3.Row, {**dict(row), "result_prefix": prefix}), adapter_root=adapter_root
    )
    fields = None if bound["fields"] == "-" else tuple(str(bound["fields"]).split(","))
    view = AttemptView(
        **{
            **base.__dict__,
            "evidence_state": str(bound["evidence_state"]),
            "evidence_source": source,
            "fields": fields,
        }
    )
    if bound["evidence_state"] != "RESULT_BOUND":
        return view
    result = json.loads(verify.read_bytes_at(prefix, "result.json"))
    replay_evidence = result.get("replay_evidence")
    detail = bound.get("replay_timing_detail")
    shapes = detail.get("shapes") if isinstance(detail, dict) else None
    refusals: tuple[str, ...] = ()
    if bound["replay_state"] == "REFUSED" and row["replay"] is not None:
        try:
            refusals = replay_contract.replay_refusals(
                str(row["replay"]),
                replay_evidence,
                purpose=str(row["purpose"]),
                bucket=str(row["target_bucket"]),
            )
        except replay_contract.ReplayError as exc:
            refusals = (str(exc),)
    return AttemptView(
        **{
            **view.__dict__,
            "replay_state": str(bound["replay_state"]),
            "replay_refusals": refusals,
            "timing": str(bound["replay_timing"]),
            "exit_code": result.get("exit_code"),
            "worker_exit": result.get("worker_exit_code"),
            "worker_refusal": bound["worker_refusal"],
            "timed_out": result.get("timed_out"),
            "subject_started": result.get("execution") is not None,
            "instrument_errors": _phase_errors(replay_evidence),
            "row_count": result.get("row_count"),
            "wall_seconds": result.get("wall_seconds"),
            "max_rss_kb": result.get("max_rss_kb"),
            "shape_requests": (
                None
                if not isinstance(shapes, dict)
                else {
                    shape: float(value["requests"]) if isinstance(value, dict) else 0.0
                    for shape, value in shapes.items()
                }
            ),
            "http_errors": _counter_delta(replay_evidence, replay_contract.ERROR_COUNTER),
            "worker_page_deadline_ms": _served_worker_page_ms(row["replay"]),
        }
    )


# --------------------------------------------------------------------------- rule 1


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def classify(view: AttemptView, staged: int | None) -> Classification:
    """Rule 1 for one attempt, in the methodology's own classes."""
    if view.state not in TERMINAL_STATES:
        return Classification(UNDETERMINED, "not-settled", f"ledger state {view.state}")
    if view.preempted:
        return Classification(
            UNRESOLVED, SPOT_PREEMPTION, "the provider's job record names a Spot preemption"
        )
    if view.evidence_state == NOT_READ:
        detail = view.evidence_source
        if view.preempted is None:
            detail += "; no provider job record was given to say whether it was preempted"
        return Classification(UNDETERMINED, "evidence-not-read", detail)
    if view.evidence_state != "RESULT_BOUND":
        detail = f"evidence {view.evidence_state}"
        if view.preempted is None:
            detail += "; no provider job record was given to say whether it was preempted"
        return Classification(INCONCLUSIVE, view.evidence_state, detail)
    if view.replay_state == "REFUSED":
        reasons = "; ".join(view.replay_refusals) or "replay evidence REFUSED"
        return Classification(UNRESOLVED, INSTRUMENT_REFUSAL, reasons)
    if view.subject_started is False:
        if view.instrument_errors:
            return Classification(
                UNRESOLVED,
                INSTRUMENT_REFUSAL,
                "failure before the subject started: " + "; ".join(view.instrument_errors),
            )
        return Classification(
            UNDETERMINED,
            "subject-not-started",
            "the subject never started and the record names no staging, fixture or "
            "readiness failure, which is all rule 1 counts as an instrument refusal",
        )
    if view.timed_out is True and view.timing in PRESSURE_GRADES:
        return Classification(
            UNRESOLVED, PRESSURE_TIMEOUT, f"timed out; delivered treatment graded {view.timing}"
        )
    if staged is None:
        return Classification(
            UNDETERMINED, "staged-count-undetermined", "no staged count to compare"
        )
    failed: list[str] = []
    if view.exit_code != 0:
        failed.append(f"subject exit {view.exit_code}")
    if view.timed_out is True:
        failed.append(f"timed out (graded {view.timing}, not a pressure grade)")
    if view.worker_exit != 0:
        failed.append(f"worker exit {view.worker_exit}")
    if not _is_count(view.row_count):
        failed.append("no recorded row count")
    elif view.row_count != staged:
        failed.append(f"count {view.row_count} != staged {staged}")
    if view.worker_refusal is not None and _is_count(view.row_count):
        failed.append(view.worker_refusal)
    if view.replay_state not in ("COMPLETE", "-"):
        failed.append(f"replay evidence {view.replay_state}")
    if failed:
        return Classification(TOOL_RESULT, "failed-check", "; ".join(failed))
    return Classification(PASS, "pass", f"count {view.row_count} = staged; graded {view.timing}")


@dataclass(frozen=True)
class Cell:
    """One case id on one rung: its attempts, and what rule 1 makes of them."""

    configuration: Configuration
    case_id: str
    attempts: tuple[AttemptView, ...]
    classes: tuple[Classification, ...]
    outcome: str
    reason: str
    deciding: AttemptView | None
    replacement_used: bool
    staged: int | None
    """The count this cell's mode must list: the staged count less its declared exclusion."""


def resolve_cell(
    configuration: Configuration, attempts: Sequence[AttemptView], staged: int | None
) -> Cell:
    """A cell's outcome: its first attempt, or its one identical replacement."""
    ordered = tuple(sorted(attempts, key=lambda view: view.attempt))
    classes = tuple(classify(view, staged) for view in ordered)
    first, second = classes[0], classes[1] if len(classes) > 1 else None
    extra = len(ordered) > 2
    note = "; attempts beyond the one replacement rule 1 allows are not read" if extra else ""

    def cell(outcome: str, reason: str, deciding: AttemptView | None) -> Cell:
        return Cell(
            configuration,
            ordered[0].case_id,
            ordered,
            classes,
            outcome,
            reason + note,
            deciding,
            len(ordered) > 1,
            staged,
        )

    if first.cls in (PASS, TOOL_RESULT):
        if len(ordered) > 1:
            note = "; attempts after a conclusive first attempt are outside rule 1 and not read"
        return cell(first.cls, first.detail, ordered[0])
    if first.cls == UNDETERMINED:
        return cell(CELL_UNDETERMINED, f"{ordered[0].attempt_id}: {first.detail}", None)
    if second is None:
        return cell(
            CELL_REPLACEMENT_OWED,
            f"{ordered[0].attempt_id} is {first.cls} ({first.reason}); the cell's one identical "
            "replacement has not run",
            None,
        )
    if second.cls in (PASS, TOOL_RESULT):
        return cell(second.cls, second.detail, ordered[1])
    if second.cls == UNDETERMINED:
        return cell(CELL_UNDETERMINED, f"{ordered[1].attempt_id}: {second.detail}", None)
    return cell(
        CELL_UNRESOLVED,
        f"no conclusive attempt: {ordered[0].attempt_id} {first.reason}, then "
        f"{ordered[1].attempt_id} {second.reason}",
        None,
    )


# --------------------------------------------------------------------------- rule 2


@dataclass(frozen=True)
class NextRung:
    name: str
    objects: int
    worker_page_deadline_ms: float | None


def parse_next(value: str) -> NextRung:
    """``NAME=OBJECTS`` or ``NAME=OBJECTS@WORKER_PAGE_DEADLINE_MS``."""
    match = re.fullmatch(r"([a-z0-9][a-z0-9._-]*)=(\d+)(?:@(\d+(?:\.\d+)?))?", value)
    if match is None:
        raise argparse.ArgumentTypeError(
            f"--next takes NAME=OBJECTS[@WORKER_PAGE_DEADLINE_MS], not {value!r}"
        )
    deadline = None if match.group(3) is None else float(match.group(3))
    return NextRung(match.group(1), int(match.group(2)), deadline)


def memory_verdict(ratio: float) -> str:
    if ratio > 1.0:
        return NO_FURTHER_SPEND
    if ratio >= CONFIRM_FLOOR:
        return CONFIRM_ONCE
    return ADVANCE


def rule2(cell: Cell, n_current: int | None, targets: Sequence[NextRung]) -> dict[str, Any]:
    """``max_rss_kb * N_next / N_current`` against ``container_memory_gb`` in KiB, per target."""
    entry: dict[str, Any] = {
        "configuration": cell.configuration.label(),
        "case_id": cell.case_id,
    }
    view = cell.deciding
    if cell.outcome != CELL_PASS or view is None:
        return {**entry, "undetermined": f"the cell did not pass rule 1 ({cell.outcome})"}
    entry["attempt_id"] = view.attempt_id
    if not _is_count(view.max_rss_kb):
        return {**entry, "undetermined": "the passing attempt recorded no max_rss_kb"}
    if view.container_memory_gb is None:
        return {**entry, "undetermined": "the cell has no container_memory_gb ceiling"}
    if n_current is None:
        return {**entry, "undetermined": "the rung's staged count is undetermined"}
    rss = int(cast(int, view.max_rss_kb))
    ceiling_kib = int(view.container_memory_gb) * 1024 * 1024
    entry.update(max_rss_kb=rss, ceiling_kib=ceiling_kib, n_current=n_current, projections=[])
    for target in targets:
        projected = rss * target.objects / n_current
        ratio = projected / ceiling_kib
        entry["projections"].append(
            {
                "rung": target.name,
                "n_next": target.objects,
                "projected_kib": round(projected, 1),
                "percent_of_ceiling": round(100 * ratio, 1),
                "verdict": memory_verdict(ratio),
            }
        )
    return entry


def refused_at(rule2_entry: Mapping[str, Any] | None, rung: str) -> bool:
    if rule2_entry is None:
        return False
    for projection in rule2_entry.get("projections", []):
        if projection["rung"] == rung:
            return bool(projection["verdict"] == NO_FURTHER_SPEND)
    return False


# --------------------------------------------------------------------------- rule 3


PROJECTION_ASSUMPTIONS = (
    "every page holds 1,000 keys and the mode lists one unbroken continuation chain, as its "
    "tool entry documents from source; the aggregate counts only rule out what contradicts that",
    "start-up and exit cost are attributed to pages, which over-states h slightly",
    "the next rung's worker-page deadline is the stated input; a fixture with no capture-derived "
    "deadline makes that an assumption",
    "a projected figure is not a run and never becomes a row; it may appear only as separately "
    "labelled prose in a release report, with the attempt id it was computed from",
)


def rule3(
    cell: Cell,
    serial: SerialMode,
    n_current: int | None,
    targets: Sequence[NextRung],
    *,
    accumulating: bool,
) -> dict[str, Any]:
    """The serial-chain projection from a first-rung cell, as report prose inputs, or why not.

    A mode also declared accumulating is not projected to a size rule 2 refuses;
    the memory projection is linear in N, so it is checked at each size asked.
    """
    entry: dict[str, Any] = {
        "configuration": cell.configuration.label(),
        "case_id": cell.case_id,
        "claims": list(serial.claims),
    }
    view = cell.deciding
    if cell.outcome != CELL_PASS or view is None:
        return {**entry, "not_projected": f"the cell did not pass rule 1 ({cell.outcome})"}
    entry["attempt_id"] = view.attempt_id
    if n_current is None:
        return {**entry, "not_projected": "the rung's staged count is undetermined"}
    pages = math.ceil(n_current / PAGE_KEYS)
    shapes = view.shape_requests
    checks: list[tuple[str, bool | None, str]] = [
        (
            "injected latency",
            view.worker_page_deadline_ms is not None,
            f"worker-page deadline {view.worker_page_deadline_ms} ms",
        ),
        ("graded TIMING_VALID", view.timing == replay_contract.TIMING_VALID, view.timing),
        (
            f"worker-page requests = ceil(N/1000) = {pages}",
            None if shapes is None else shapes.get(WORKER_PAGE, 0.0) == pages,
            "no per-shape meters" if shapes is None else f"{shapes.get(WORKER_PAGE, 0.0):g}",
        ),
        *(
            (
                f"{shape} requests <= {allowed} (declared)",
                None if shapes is None else shapes.get(shape, 0.0) <= allowed,
                "no per-shape meters" if shapes is None else f"{shapes.get(shape, 0.0):g}",
            )
            for shape, allowed in sorted(serial.other_shapes.items())
        ),
        (
            "no HTTP error",
            None if view.http_errors is None else view.http_errors == 0,
            "error counter unreadable" if view.http_errors is None else f"{view.http_errors:g}",
        ),
        ("the staged count", view.row_count == cell.staged, f"{view.row_count} / {cell.staged}"),
    ]
    entry["checks"] = [
        {"check": name, "ok": ok, "observed": observed} for name, ok, observed in checks
    ]
    failing = [f"{name} (observed {seen})" for name, ok, seen in checks if ok is not True]
    if failing:
        return {**entry, "not_projected": "fails or cannot show: " + "; ".join(failing)}
    assert view.worker_page_deadline_ms is not None
    wall = float(cast(float, view.wall_seconds))
    h_ms = wall * 1000 / pages - view.worker_page_deadline_ms
    entry.update(
        inputs={
            "wall_seconds": wall,
            "worker_pages": pages,
            "worker_page_deadline_ms": view.worker_page_deadline_ms,
        },
        h_ms=round(h_ms, 3),
        projections=[],
        assumptions=list(PROJECTION_ASSUMPTIONS),
        label="projected serial wall: report prose input, not a run and not a row",
    )
    memory = rule2(cell, n_current, targets) if accumulating else None
    for target in targets:
        if refused_at(memory, target.name):
            entry["projections"].append(
                {
                    "rung": target.name,
                    "not_projected": "the mode is also declared accumulating and rule 2 "
                    "refuses this size",
                }
            )
            continue
        if memory is not None and "undetermined" in memory:
            entry["projections"].append(
                {"rung": target.name, "not_projected": f"rule 2: {memory['undetermined']}"}
            )
            continue
        if target.worker_page_deadline_ms is None:
            entry["projections"].append(
                {"rung": target.name, "not_projected": "no worker-page deadline stated for it"}
            )
            continue
        next_pages = math.ceil(target.objects / PAGE_KEYS)
        seconds = next_pages * (target.worker_page_deadline_ms + h_ms) / 1000
        entry["projections"].append(
            {
                "rung": target.name,
                "n_next": target.objects,
                "pages": next_pages,
                "worker_page_deadline_ms": target.worker_page_deadline_ms,
                "projected_seconds": round(seconds, 1),
            }
        )
    return entry


# --------------------------------------------------------------------------- spend


@dataclass(frozen=True)
class SpotRates:
    rates: Mapping[str, float]
    source: str


def load_spot_rates(path: Path, overrides: Sequence[str]) -> SpotRates:
    doc = _keys(
        yaml.safe_load(path.read_text(encoding="utf-8")),
        ("spot_rates_version", "as_of", "region", "currency", "source", "per_hour"),
        ("spot_rates_version", "as_of", "region", "currency", "source", "per_hour"),
        f"spot rates {path}",
    )
    rates = {str(k): float(v) for k, v in dict(doc["per_hour"]).items()}
    source = (
        f"{path.name} ({doc['region']}, {doc['currency']}/h, as of {doc['as_of']}): {doc['source']}"
    )
    for override in overrides:
        machine, _, value = override.partition("=")
        try:
            rates[machine] = float(value)
        except ValueError:
            raise DecideError(f"--spot-rate takes MACHINE=USD_PER_HOUR, not {override!r}") from None
        source += f"; {machine} overridden to {value} by --spot-rate"
    return SpotRates(rates, source)


@dataclass(frozen=True)
class ProposedJob:
    label: str
    machine_type: str
    max_run_s: int | None


def proposed_from_dry_run(path: Path) -> list[ProposedJob]:
    """Each attempt line of a ``submit --dry-run`` render: ``attempt_id job_name {request}``."""
    jobs: list[ProposedJob] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split(" ", 2)
        if len(parts) != 3 or not parts[2].startswith("{"):
            continue
        request = json.loads(parts[2])
        try:
            machine = request["allocationPolicy"]["instances"][0]["policy"]["machineType"]
        except (KeyError, IndexError, TypeError):
            raise DecideError(f"{path}: {parts[0]} names no machine type") from None
        jobs.append(ProposedJob(parts[0], str(machine), _max_run_s(parts[2])))
    if not jobs:
        raise DecideError(f"{path} holds no rendered attempt line")
    return jobs


def spend(
    views: Sequence[AttemptView],
    proposed: Sequence[ProposedJob],
    rates: SpotRates,
    campaign: Campaign,
) -> dict[str, Any]:
    """Spent to date, the reserve for everything outstanding plus the proposal, and the fit."""
    allowance = campaign.provisioning_allowance_s
    undetermined: list[str] = []
    spent_rows: list[dict[str, Any]] = []
    reserve_rows: list[dict[str, Any]] = []

    def rate_for(machine: str, who: str) -> float | None:
        rate = rates.rates.get(machine)
        if rate is None:
            undetermined.append(f"{who}: no Spot rate for {machine}")
        return rate

    def reserve(label: str, machine: str, max_run_s: int | None, kind: str) -> None:
        rate = rate_for(machine, label)
        if max_run_s is None:
            undetermined.append(f"{label}: no rendered maxRunDuration")
        seconds = None if max_run_s is None else max_run_s + allowance
        reserve_rows.append(
            {
                "job": label,
                "kind": kind,
                "machine_type": machine,
                "reserved_seconds": seconds,
                "usd": None if rate is None or seconds is None else round(rate * seconds / 3600, 6),
            }
        )

    for view in views:
        if view.state == "NOT_CREATED":
            spent_rows.append({"job": view.attempt_id, "usd": 0.0, "interval": "not created"})
            continue
        if view.state not in TERMINAL_STATES:
            reserve(view.attempt_id, view.machine_type, view.max_run_s, "outstanding")
            continue
        if view.provider_interval_s is not None:
            seconds, basis = (
                view.provider_interval_s,
                "provider job record: createTime to updateTime",
            )
        elif view.settled_at is not None:
            seconds = (_instant(view.settled_at) - _instant(view.recorded_at)).total_seconds()
            basis = "ledger: journaled to observed settled (over-states by up to one poll interval)"
        else:
            undetermined.append(f"{view.attempt_id}: no interval")
            continue
        rate = rate_for(view.machine_type, view.attempt_id)
        spent_rows.append(
            {
                "job": view.attempt_id,
                "machine_type": view.machine_type,
                "seconds": round(seconds, 3),
                "interval": basis,
                "usd": None if rate is None else round(rate * seconds / 3600, 6),
            }
        )
    for job in proposed:
        reserve(job.label, job.machine_type, job.max_run_s, "proposed")

    attempts_used = len(views)
    result: dict[str, Any] = {
        "rates": rates.source,
        "rates_are_estimates": True,
        "provisioning_allowance_s": allowance,
        "ceiling_usd": campaign.ceiling_usd,
        "ceiling_attempts": campaign.ceiling_attempts,
        "attempts_used": attempts_used,
        "attempts_proposed": len(proposed),
        "spent": spent_rows,
        "reserve": reserve_rows,
    }
    if undetermined:
        return {**result, "fits": None, "undetermined": undetermined}
    spent_usd = sum(float(row["usd"]) for row in spent_rows)
    reserve_usd = sum(float(row["usd"]) for row in reserve_rows)
    fits_usd = spent_usd + reserve_usd <= campaign.ceiling_usd
    fits_attempts = attempts_used + len(proposed) <= campaign.ceiling_attempts
    return {
        **result,
        "spent_usd": round(spent_usd, 4),
        "reserve_usd": round(reserve_usd, 4),
        "spent_plus_reserve_usd": round(spent_usd + reserve_usd, 4),
        "fits_usd": fits_usd,
        "fits_attempts": fits_attempts,
        "fits": fits_usd and fits_attempts,
    }


# --------------------------------------------------------------------------- the rungs


@dataclass
class RungResult:
    plan: bench.Plan
    decl: Declarations
    staged: StagedCount
    cells: list[Cell] = field(default_factory=list)
    unplanned: list[str] = field(default_factory=list)
    not_attempted: list[str] = field(default_factory=list)
    ambiguous: dict[Configuration, list[str]] = field(default_factory=dict)
    rule2: dict[Configuration, dict[str, Any]] = field(default_factory=dict)

    def cell_for(self, configuration: Configuration) -> Cell | None:
        for cell in self.cells:
            if cell.configuration == configuration:
                return cell
        return None


def _matches(case: bench.Case, row: sqlite3.Row) -> bool:
    replay = None if case.replay is None else case.replay.as_dict()
    recorded = None if row["replay"] is None else json.loads(row["replay"])
    return bool(
        row["tool"] == case.tool
        and json.loads(row["config"]) == dict(case.config)
        and row["vcpus"] == case.resources.vcpus
        and row["memory_gb"] == case.resources.memory_gb
        and row["container_memory_gb"] == case.resources.container_memory_gb
        and row["timeout_s"] == case.timeout_s
        and recorded == replay
    )


def build_rung(
    plan: bench.Plan,
    decl: Declarations,
    staged: StagedCount,
    rows: Sequence[sqlite3.Row],
    views: Mapping[str, AttemptView],
) -> RungResult:
    """Cells of one rung: ledger rows of this bucket that are one of the plan's cases."""
    rung = RungResult(plan, decl, staged)
    by_case: dict[Configuration, dict[str, list[AttemptView]]] = {}
    order: list[Configuration] = []
    for case in plan.cases:
        configuration = configuration_of(case.tool, dict(case.config), decl.rung_bound_config_keys)
        if configuration in order:
            raise DecideError(
                f"{plan.path}: two plan rows are one configuration ({configuration.label()}); "
                "name the knob that separates them outside rung_bound_config_keys"
            )
        order.append(configuration)
        by_case[configuration] = {}
    for row in rows:
        if row["target_bucket"] != plan.bucket:
            continue
        matched = next((case for case in plan.cases if _matches(case, row)), None)
        if matched is None:
            rung.unplanned.append(str(row["attempt_id"]))
            continue
        configuration = configuration_of(
            matched.tool, dict(matched.config), decl.rung_bound_config_keys
        )
        by_case[configuration].setdefault(str(row["case_id"]), []).append(
            views[str(row["attempt_id"])]
        )
    for configuration in order:
        cells = by_case[configuration]
        if not cells:
            rung.not_attempted.append(configuration.label())
            continue
        if len(cells) > 1:
            rung.ambiguous[configuration] = sorted(cells)
            continue
        (attempts,) = cells.values()
        staged_rows = (
            None if staged.rows is None else staged.rows - decl.excluded_rows(configuration.ref)
        )
        rung.cells.append(resolve_cell(configuration, attempts, staged_rows))
    return rung


def _cell_record(cell: Cell) -> dict[str, Any]:
    return {
        "configuration": cell.configuration.label(),
        "case_id": cell.case_id,
        "attempts": [
            {
                "attempt_id": view.attempt_id,
                "ledger_state": view.state,
                "evidence": view.evidence_state,
                "evidence_source": view.evidence_source,
                "timing": view.timing,
                "class": item.cls,
                "reason": item.reason,
                "detail": item.detail,
            }
            for view, item in zip(cell.attempts, cell.classes, strict=True)
        ],
        "replacement_used": cell.replacement_used,
        "outcome": cell.outcome,
        "outcome_reason": cell.reason,
        "deciding_attempt": None if cell.deciding is None else cell.deciding.attempt_id,
    }


# --------------------------------------------------------------------------- entrants and selection


def entrants(rungs: Sequence[RungResult], target: NextRung | None) -> dict[str, Any]:
    """Who enters the next rung, per selection category, and why each configuration is in or out."""
    current = rungs[-1]
    decl = current.decl
    out: dict[str, Any] = {
        "next_rung": None if target is None else target.name,
        "categories": {name: [] for name in decl.categories},
        "assisted": [],
        "serial": [],
        "undeclared": [],
    }
    for cell in current.cells:
        configuration = cell.configuration
        ref = configuration.ref
        history = _history(rungs, configuration)
        record: dict[str, Any] = {"configuration": configuration.label(), "case_id": cell.case_id}
        if ref in decl.serial:
            out["serial"].append(
                {
                    **record,
                    "status": "out",
                    "reason": "rule 3: a declared single continuation "
                    "chain runs only on the first rung",
                }
            )
            continue
        status, reason = _status(history, current.rule2.get(configuration), target)
        placed = decl.category_of(ref)
        if placed is not None:
            out["categories"][placed[0]].append({**record, "status": status, "reason": reason})
        elif ref in decl.assisted:
            if status == "in":
                status, reason = (
                    "plan-decision",
                    reason + "; assisted modes fill no selection place, and carrying one "
                    "further is the next rung's plan's declaration",
                )
            out["assisted"].append({**record, "status": status, "reason": reason})
        else:
            out["undeclared"].append(
                {
                    **record,
                    "status": "out",
                    "reason": "declared in no selection category, "
                    "assisted or serial set of the decisions file",
                }
            )
    for configuration, case_ids in sorted(current.ambiguous.items()):
        out["undeclared"].append(
            {
                "configuration": configuration.label(),
                "status": "undetermined",
                "reason": f"{len(case_ids)} cells ({', '.join(case_ids)}) for one configuration; "
                "restrict the ledger with --group",
            }
        )
    for label in current.not_attempted:
        out["undeclared"].append(
            {
                "configuration": label,
                "status": "undetermined",
                "reason": "planned, no attempt in the ledger",
            }
        )
    return out


def _history(rungs: Sequence[RungResult], configuration: Configuration) -> list[tuple[str, Cell]]:
    return [
        (rung.decl.rung, cell)
        for rung in rungs
        if (cell := rung.cell_for(configuration)) is not None
    ]


def cell_passed(history: Sequence[tuple[str, Cell]]) -> bool:
    return all(cell.outcome == CELL_PASS for _, cell in history)


def _status(
    history: Sequence[tuple[str, Cell]],
    rule2_entry: Mapping[str, Any] | None,
    target: NextRung | None,
) -> tuple[str, str]:
    for rung, earlier in history:
        if earlier.outcome == CELL_UNDETERMINED:
            return "undetermined", f"rule 1 on {rung}: {earlier.reason}"
        if earlier.outcome == CELL_REPLACEMENT_OWED:
            return "undetermined", f"rule 1 on {rung}: {earlier.reason}"
        if earlier.outcome != CELL_PASS:
            return "out", f"rule 1 on {rung}: {earlier.outcome} ({earlier.reason})"
    if rule2_entry is None:
        return "in", "passed rule 1 on every rung it entered"
    if "undetermined" in rule2_entry:
        return "undetermined", f"rule 2: {rule2_entry['undetermined']}"
    if target is None:
        return "undetermined", "no next rung named (--next)"
    for projection in rule2_entry["projections"]:
        if projection["rung"] != target.name:
            continue
        verdict = projection["verdict"]
        share = f"{projection['percent_of_ceiling']}% of its ceiling at {target.name}"
        if verdict == NO_FURTHER_SPEND:
            return "out", f"rule 2: {share}; no further spend on this mode"
        if verdict == CONFIRM_ONCE:
            return "in", f"rule 2: {share}; runs once to confirm"
        return "in", f"passed rule 1; rule 2: {share}, advances"
    return "undetermined", f"rule 2 has no projection for {target.name}"


def selection(rungs: Sequence[RungResult], seed: int) -> dict[str, Any]:
    """Among the eligible per category: five fields, then documented default, then the draw."""
    first = rungs[0]
    current = rungs[-1]
    out: dict[str, Any] = {
        "provisional": "computed over the rungs given; final only after the last rung",
        "seed": seed,
        "categories": {},
    }
    for name, entries in current.decl.categories.items():
        defaults = {entry.ref: entry.default for entry in entries}
        refs = set(defaults)
        configurations = sorted(
            {
                cell.configuration
                for rung in rungs
                for cell in rung.cells
                if cell.configuration.ref in refs
            }
        )
        eligible: list[Configuration] = []
        considered: list[dict[str, Any]] = []
        unknown: list[str] = []
        for configuration in configurations:
            history = _history(rungs, configuration)
            unknown += [
                f"{configuration.label()} on {rung}: {cell.outcome}"
                for rung, cell in history
                if cell.outcome in (CELL_UNDETERMINED, CELL_REPLACEMENT_OWED)
            ]
            reasons = [
                f"rule 1 on {rung}: {cell.outcome}"
                for rung, cell in history
                if cell.outcome != CELL_PASS
            ]
            for rung in rungs:
                # A rung's first projection is toward the rung after it (or the first --next).
                entry = rung.rule2.get(configuration)
                if entry is not None and "undetermined" in entry and cell_passed(history):
                    unknown.append(f"{configuration.label()} rule 2: {entry['undetermined']}")
                if entry is not None and any(
                    p["verdict"] == NO_FURTHER_SPEND for p in entry.get("projections", [])[:1]
                ):
                    reasons.append(f"rule 2 stopped it after {rung.decl.rung}")
            considered.append(
                {
                    "configuration": configuration.label(),
                    "eligible": not reasons,
                    "reasons": reasons,
                }
            )
            if not reasons and history:
                eligible.append(configuration)
        if unknown:
            out["categories"][name] = {
                "considered": considered,
                "undetermined": "eligibility is not settled: " + "; ".join(unknown),
            }
            continue
        steps: list[str] = []
        remaining = eligible
        fields = {c: _fields_of(rungs, c) for c in remaining}
        if any(value is None for value in fields.values()):
            out["categories"][name] = {
                "considered": considered,
                "undetermined": "a product's fields could not be read from its capsule",
            }
            continue
        five = [c for c in remaining if set(FIVE_FIELDS) <= set(fields[c] or ())]
        if five:
            steps.append(f"five contract fields: {len(five)} of {len(remaining)}")
            remaining = five
        default_hits = [c for c in remaining if at_default(c, defaults.get(c.ref))]
        if default_hits:
            steps.append(f"documented default width: {len(default_hits)} of {len(remaining)}")
            remaining = default_hits
        record: dict[str, Any] = {"considered": considered, "steps": steps}
        if not remaining:
            record["selected"] = None
            record["note"] = "no eligible configuration; the category's place stays empty"
        elif len(remaining) == 1:
            record["selected"] = remaining[0].label()
        else:
            ids: dict[str, Configuration] = {}
            for configuration in remaining:
                cell = first.cell_for(configuration)
                if cell is None:
                    record["undetermined"] = f"{configuration.label()} has no first-rung case id"
                    break
                ids[cell.case_id] = configuration
            else:
                draw = sorted(ids)
                chosen = random.Random(seed).choice(draw)
                record["draw"] = {"case_ids": draw, "seed": seed, "chosen": chosen}
                record["selected"] = ids[chosen].label()
        out["categories"][name] = record
    return out


def _fields_of(rungs: Sequence[RungResult], configuration: Configuration) -> tuple[str, ...] | None:
    for rung in rungs:
        cell = rung.cell_for(configuration)
        if cell is not None:
            for view in cell.attempts:
                if view.fields is not None:
                    return view.fields
    return None


# --------------------------------------------------------------------------- the command


@contextmanager
def _scratch() -> Iterator[Path]:
    directory = tempfile.mkdtemp(prefix="decide-")
    try:
        yield Path(directory)
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def _following(
    rungs: Sequence[RungResult], index: int, targets: Sequence[NextRung]
) -> list[NextRung]:
    """What rule 2 projects rung ``index`` toward: the rung after it, or ``--next`` for the last."""
    if index + 1 == len(rungs):
        return list(targets)
    after = rungs[index + 1]
    return [] if after.staged.rows is None else [NextRung(after.decl.rung, after.staged.rows, None)]


def _within(row: sqlite3.Row, as_of: str | None) -> bool:
    return as_of is None or _instant(str(row["recorded_at"])) <= _instant(as_of)


def decide(args: argparse.Namespace) -> dict[str, Any]:
    """Build the decision record. Reads only; dispatches nothing and writes nothing itself."""
    from benchmark.campaign import load_campaign_plan

    plans = [load_campaign_plan(Path(path)) for path in args.plan]
    overrides = list(args.decisions or [])
    if overrides and len(overrides) != len(plans):
        raise DecideError("--decisions, when given, names one file per --plan, in order")
    decisions = [
        load_declarations(Path(overrides[i]) if overrides else decisions_path_for(plan.path), plan)
        for i, plan in enumerate(plans)
    ]
    if not decisions[0].first_rung or any(decl.first_rung for decl in decisions[1:]):
        raise DecideError("the first --plan must be the campaign's first rung, and only it")
    manifests = {
        hashlib.sha256(data).hexdigest(): data
        for data in (Path(path).read_bytes() for path in args.fixture_manifest or [])
    }
    jobs = load_provider_jobs([Path(path) for path in args.batch_jobs or []])
    targets: list[NextRung] = list(args.next or [])
    groups = set(args.group or [])

    # Before a campaign's first launch there is no ledger: nothing spent, nothing run.
    recorded: list[sqlite3.Row] = []
    if Path(args.state).is_file():
        with ledger(args.state, readonly=True) as con:
            recorded = attempt_rows(con)
    with _scratch() as scratch:
        everything = [row for row in recorded if _within(row, args.as_of)]
        scoped = [row for row in everything if not groups or row["group_id"] in groups]
        evidence = Evidence(
            None if args.evidence_dir is None else Path(args.evidence_dir),
            offline=args.offline,
            scratch=scratch,
        )
        views = {
            str(row["attempt_id"]): observe(
                row, evidence=evidence, adapter_root=args.adapter_root, jobs=jobs, as_of=args.as_of
            )
            for row in scoped
        }
        # The ceilings are campaign-wide: every row of the ledger is spent or reserved.
        accounted = [
            views.get(str(row["attempt_id"]))
            or observe(
                row, evidence=None, adapter_root=args.adapter_root, jobs=jobs, as_of=args.as_of
            )
            for row in everything
        ]
        rungs = [
            build_rung(
                plan, decl, staged_count(plan, decl, manifests, offline=args.offline), scoped, views
            )
            for plan, decl in zip(plans, decisions, strict=True)
        ]

    for index, rung in enumerate(rungs):
        following = _following(rungs, index, targets)
        for cell in rung.cells:
            if cell.configuration.ref in rung.decl.accumulating:
                rung.rule2[cell.configuration] = rule2(cell, rung.staged.rows, following)

    first, current = rungs[0], rungs[-1]
    rule3_records = [
        rule3(
            cell,
            first.decl.serial[cell.configuration.ref],
            first.staged.rows,
            targets,
            accumulating=cell.configuration.ref in first.decl.accumulating,
        )
        for cell in first.cells
        if cell.configuration.ref in first.decl.serial
    ]

    proposed: list[ProposedJob] = []
    if args.propose_dry_run:
        proposed.extend(proposed_from_dry_run(Path(args.propose_dry_run)))
    for attempt_id in args.propose_replacement or []:
        view = next((v for v in accounted if v.attempt_id == attempt_id), None)
        if view is None:
            raise DecideError(f"--propose-replacement {attempt_id}: no such attempt in the ledger")
        proposed.append(
            ProposedJob(f"replacement of {attempt_id}", view.machine_type, view.max_run_s)
        )
    rates = load_spot_rates(Path(args.spot_rates), args.spot_rate or [])

    return {
        "record": RECORD_VERSION,
        "inputs": {
            "plans": [
                {
                    "rung": rung.decl.rung,
                    "plan": rung.plan.path.name,
                    "plan_sha256": rung.plan.digest,
                    "decisions": rung.decl.path.name,
                    "decisions_sha256": rung.decl.sha256,
                }
                for rung in rungs
            ],
            "ledger": "read" if Path(args.state).is_file() else "absent (nothing recorded yet)",
            "groups": sorted(groups),
            "as_of": args.as_of,
            "evidence": "local mirror" if args.evidence_dir else "recorded prefixes",
            "offline": bool(args.offline),
            "provider_job_records": len(jobs),
            "next": [
                {
                    "rung": target.name,
                    "objects": target.objects,
                    "worker_page_deadline_ms": target.worker_page_deadline_ms,
                }
                for target in targets
            ],
        },
        "rungs": [
            {
                "rung": rung.decl.rung,
                "bucket": rung.plan.bucket,
                "staged_count": dict(rung.staged.__dict__),
                "count_exclusions": [
                    {"mode": item.ref.label(), "rows": item.rows, "reason": item.reason}
                    for item in rung.decl.exclusions
                ],
                "cells": [_cell_record(cell) for cell in rung.cells],
                "summary": _summary(rung),
                "unplanned_attempts_in_bucket": rung.unplanned,
                "not_attempted": rung.not_attempted,
                "ambiguous": {c.label(): ids for c, ids in sorted(rung.ambiguous.items())},
            }
            for rung in rungs
        ],
        "rule2": [
            {"rung": rung.decl.rung, "basis": rung.decl.accumulating[c.ref], **entry}
            for rung in rungs
            for c, entry in rung.rule2.items()
        ],
        "rule3_report_prose_inputs": rule3_records,
        "entrants": entrants(rungs, targets[0] if targets else None),
        "selection": selection(rungs, current.decl.campaign.draw_seed) if args.select else None,
        "spend": spend(accounted, proposed, rates, current.decl.campaign),
    }


def _summary(rung: RungResult) -> dict[str, int]:
    counts: dict[str, int] = {}
    for cell in rung.cells:
        counts[cell.outcome] = counts.get(cell.outcome, 0) + 1
    return dict(sorted(counts.items()))


# --------------------------------------------------------------------------- rendering


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    def cell(value: object) -> str:
        return "-" if value is None else str(value).replace("|", "\\|")

    return [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
        *("| " + " | ".join(cell(value) for value in row) + " |" for row in rows),
    ]


def render_markdown(record: Mapping[str, Any]) -> str:
    """The decision record as tables a reviewer reads; the JSON is the record itself."""
    lines = ["# Screening decision", ""]
    for plan in record["inputs"]["plans"]:
        lines.append(
            f"- rung `{plan['rung']}`: `{plan['plan']}` ({plan['plan_sha256'][:12]}), "
            f"declarations `{plan['decisions']}` ({plan['decisions_sha256'][:12]})"
        )
    lines.append("")
    for rung in record["rungs"]:
        staged = rung["staged_count"]
        lines += [
            f"## Rule 1 — `{rung['rung']}` ({rung['bucket']})",
            "",
            f"Staged count: {staged['rows']} ({staged['source']}; {staged['note']}).",
            "",
        ]
        rows: list[tuple[object, ...]] = []
        for cell in rung["cells"]:
            for index, attempt in enumerate(cell["attempts"]):
                rows.append(
                    (
                        cell["configuration"] if index == 0 else "",
                        attempt["attempt_id"],
                        attempt["class"],
                        attempt["detail"],
                        ("yes" if cell["replacement_used"] else "no") if index == 0 else "",
                        cell["outcome"] if index == 0 else "",
                    )
                )
        lines += _table(
            ("configuration", "attempt", "class", "detail", "replacement used", "outcome"), rows
        )
        lines += ["", "Outcomes: " + ", ".join(f"{k} {v}" for k, v in rung["summary"].items()), ""]
        for name in ("unplanned_attempts_in_bucket", "not_attempted"):
            if rung[name]:
                lines += [f"{name.replace('_', ' ')}: {', '.join(rung[name])}", ""]
        for label, ids in rung["ambiguous"].items():
            lines += [f"undetermined, several cells for {label}: {', '.join(ids)}", ""]
    lines += ["## Rule 2 — accumulating modes", ""]
    rows = []
    for entry in record["rule2"]:
        if "undetermined" in entry:
            rows.append(
                (entry["rung"], entry["configuration"], "-", "-", "-", entry["undetermined"])
            )
            continue
        for projection in entry["projections"]:
            rows.append(
                (
                    entry["rung"],
                    entry["configuration"],
                    entry["max_rss_kb"],
                    f"{entry['ceiling_kib']} KiB",
                    f"{projection['rung']}: {projection['percent_of_ceiling']}%",
                    projection["verdict"],
                )
            )
    lines += _table(
        ("rung", "configuration", "max_rss_kb", "ceiling", "projected", "verdict"), rows
    )
    lines += [
        "",
        "## Rule 3 — serial chains (report prose inputs, never rows)",
        "",
    ]
    rows = []
    for entry in record["rule3_report_prose_inputs"]:
        if "not_projected" in entry:
            rows.append(
                (entry["configuration"], entry.get("attempt_id"), "-", entry["not_projected"])
            )
            continue
        projected = "; ".join(
            f"{p['rung']}: {p['projected_seconds']} s"
            if "projected_seconds" in p
            else f"{p['rung']}: {p['not_projected']}"
            for p in entry["projections"]
        )
        rows.append((entry["configuration"], entry["attempt_id"], entry["h_ms"], projected or "-"))
    lines += _table(("configuration", "from attempt", "h ms", "projected wall"), rows)
    entrants_record = record["entrants"]
    lines += ["", f"## Entrants for `{entrants_record['next_rung']}`", ""]
    rows = []
    for name, members in entrants_record["categories"].items():
        rows += [(name, m["configuration"], m["status"], m["reason"]) for m in members]
    for group in ("assisted", "serial", "undeclared"):
        rows += [
            (group, m["configuration"], m["status"], m["reason"]) for m in entrants_record[group]
        ]
    lines += _table(("category", "configuration", "status", "reason"), rows)
    if record["selection"] is not None:
        lines += ["", "## Selection (provisional over the rungs given)", ""]
        rows = []
        for name, entry in record["selection"]["categories"].items():
            how = "; ".join(entry.get("steps", []))
            if "draw" in entry:
                how += f"; draw over {entry['draw']['case_ids']} -> {entry['draw']['chosen']}"
            rows.append((name, entry.get("selected"), how or "-", entry.get("undetermined", "")))
        lines += _table(("category", "selected", "how", "undetermined"), rows)
    money = record["spend"]
    lines += ["", "## Spend", "", f"Rates: {money['rates']} (estimates).", ""]
    if money["fits"] is None:
        lines.append("Fit undetermined: " + "; ".join(money["undetermined"]))
    else:
        lines.append(
            f"Spent ${money['spent_usd']} + reserve ${money['reserve_usd']} = "
            f"${money['spent_plus_reserve_usd']} against ${money['ceiling_usd']}; attempts "
            f"{money['attempts_used']} + {money['attempts_proposed']} against "
            f"{money['ceiling_attempts']}. Fits: {'yes' if money['fits'] else 'no'}."
        )
    return "\n".join(lines) + "\n"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--plan",
        action="append",
        required=True,
        help="a rung's plan; repeat in campaign order, the first rung first and the rung "
        "being decided last. Its declarations are <bucket>.decisions.yaml beside it",
    )
    parser.add_argument(
        "--decisions", action="append", help="a decisions file per --plan, in the same order"
    )
    parser.add_argument(
        "--next",
        action="append",
        type=parse_next,
        metavar="NAME=OBJECTS[@WORKER_PAGE_DEADLINE_MS]",
        help="a later rung's fixture size, and its worker-page deadline for rule 3; the "
        "first is the next rung the entrant set is for",
    )
    parser.add_argument("--group", action="append", help="read only these ledger groups")
    parser.add_argument(
        "--evidence-dir",
        help="a local mirror of result.json files (<attempt_id>/result.json or "
        "<attempt_id>.result.json), read before the recorded prefix",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="read nothing from the cloud: evidence absent from the mirror is NOT_READ",
    )
    parser.add_argument(
        "--fixture-manifest",
        action="append",
        help="a local copy of a rung's fixture manifest.json; used when it hashes to the "
        "plan's fixture_sha256",
    )
    parser.add_argument(
        "--batch-jobs",
        action="append",
        help="Batch job records as JSON (gcloud batch jobs list|describe --format=json): "
        "exact job intervals, and Spot preemptions",
    )
    parser.add_argument(
        "--as-of",
        help="ISO time: read the ledger as it stood then (rows recorded later are absent, "
        "rows settled later are outstanding)",
    )
    parser.add_argument(
        "--select", action="store_true", help="also apply selection among the eligible"
    )
    parser.add_argument(
        "--propose-dry-run",
        help="a submit --dry-run render whose attempts are the proposed dispatch",
    )
    parser.add_argument(
        "--propose-replacement",
        action="append",
        metavar="ATTEMPT_ID",
        help="propose the one identical replacement of this attempt",
    )
    parser.add_argument("--spot-rates", default=str(SPOT_RATES))
    parser.add_argument(
        "--spot-rate",
        action="append",
        metavar="MACHINE=USD_PER_HOUR",
        help="override one machine type's Spot rate",
    )
    parser.add_argument("--adapter-root", default=report.DEFAULT_ADAPTER_ROOT)
    parser.add_argument("--json", help="write the decision record here as JSON")


def cmd_decide(args: argparse.Namespace) -> int:
    record = decide(args)
    if args.json:
        Path(args.json).write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(render_markdown(record), end="")
    return 0
