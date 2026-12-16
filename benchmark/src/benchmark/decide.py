"""``campaign decide``: a functional replay screen's rules, applied to a whole campaign.

Normative reference: ``docs/methodology.md``, *Material screening change —
2026-12-16*, its addenda change, and the dated clarification of how the rules
read when applied mechanically. This module reads; it never dispatches,
retries or writes anything but the decision record it is asked for.

**Boundary.** A decision is given only from a complete, consistent campaign:
one campaign file, every rung plan it names in order (addenda in their rung),
the whole ledger, the evidence of every attempt, and the provider's record of
every job. Anything missing, partial, contradictory or ambiguous is
``undetermined`` for the cell it touches and for every decision that depends
on that cell: entrants, selection and the reserve. There is no best effort.
The module trusts what the harness and the provider produce; it is not
hardened against a ledger edited by hand.

What the rules leave to a campaign (the seed, the selection categories, the
assisted modes, the ceilings and the provisioning allowance, the rung order,
any configuration set aside by the spend ceiling) is in the campaign file.
What they leave to one plan (its staged count and exclusions, its accumulating
and serial modes, each mode's documented default) is in the plan's
``<bucket>.decisions.yaml``. Nothing about a tool is in this code.

A rule-3 projection is an input to separately labelled report prose, with the
attempt it was computed from and its assumptions; it is never a row.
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
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast

import yaml

from benchmark import fixture_rows, gcs, report
from benchmark import plan as bench
from benchmark import replay as replay_contract
from benchmark.ledger import TERMINAL_STATES, CampaignError, attempt_rows, ledger

RECORD_VERSION = "campaign-decide/2"
CAMPAIGN_VERSION = 1
DECISIONS_VERSION = 2
RATES_VERSION = 1
DECISIONS_SUFFIX = ".decisions.yaml"
SPOT_RATES = bench.bench_dir() / "spot-rates.yaml"

# Rule 1, in the methodology's words.
PASS = "pass"
TOOL_RESULT = "tool-result"
UNRESOLVED = "unresolved-infrastructure"
INCONCLUSIVE = "inconclusive"
UNDETERMINED = "undetermined"
SPOT_PREEMPTION = "spot-preemption"
INSTRUMENT_REFUSAL = "instrument-refusal"
PRESSURE_TIMEOUT = "timeout-under-instrument-pressure"
PRESSURE_GRADES = (replay_contract.PRESSURE_DEGRADED, replay_contract.CAPACITY_FAILED)
# A cell's outcome.
CELL_REPLACEMENT_OWED = "replacement-owed"
CELL_UNRESOLVED = "unresolved"
# Rule 2.
ADVANCE = "advance"
CONFIRM_ONCE = "confirm-once"
NO_FURTHER_SPEND = "no-further-spend"
# A configuration's standing toward a rung.
IN = "in"
OUT = "out"

FIVE_FIELDS = ("key", "size", "etag", "mtime", "storage_class")
PAGE_KEYS = 1000
WORKER_PAGE = "worker_page"
OTHER_SHAPES = tuple(s for s in replay_contract.INJECT_SHAPES if s != WORKER_PAGE)
STATUS_METER = "swath.replay.protocol.http.requests"
"""Every answered request, tagged by protocol and status_class (swath v0.6.0)."""
PREEMPTION_EVENT = re.compile(r"Spot VM preemption|exit code 50001")
"""Batch's terminal job event quotes the task event; 50001 is its preemption code."""
NOT_READ = "NOT_READ"
"""Evidence this run did not read (absent from the mirror, or the read failed)."""


class DecideError(CampaignError):
    """An input outside what decide accepts: malformed, contradictory, or not a screen."""


# --------------------------------------------------------------------------- small parsers


def _table(
    value: object, allowed: Sequence[str], required: Sequence[str], where: str
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise DecideError(f"{where} must be a mapping")
    unknown, missing = sorted(set(value) - set(allowed)), sorted(set(required) - set(value))
    if unknown or missing:
        raise DecideError(f"{where}: unknown key(s) {unknown}, missing key(s) {missing}")
    return cast(dict[str, Any], value)


def _int(value: object, where: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise DecideError(f"{where} must be an integer >= {minimum}")
    return value


def _str(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DecideError(f"{where} must be a non-empty string")
    return value


def _money(value: object, where: str) -> Decimal:
    """A finite, positive amount, read exactly from its decimal spelling."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise DecideError(f"{where} must be a number")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise DecideError(f"{where} must be a number") from None
    if not amount.is_finite() or amount <= 0:
        raise DecideError(f"{where} must be finite and positive")
    return amount


def _yaml(path: Path) -> tuple[Any, str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DecideError(f"{path} is not readable: {exc}") from None
    return yaml.safe_load(raw), hashlib.sha256(raw).hexdigest()


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _seconds(start: str, end: str) -> Decimal:
    delta = _instant(end) - _instant(start)
    return Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / 10**6


@dataclass(frozen=True, order=True)
class ModeRef:
    tool: str
    mode: str

    def label(self) -> str:
        return f"{self.tool} {self.mode}"


def _ref(entry: Mapping[str, Any], where: str) -> ModeRef:
    return ModeRef(
        _str(entry.get("tool"), f"{where}.tool"), _str(entry.get("mode"), f"{where}.mode")
    )


# --------------------------------------------------------------------------- declarations


@dataclass(frozen=True)
class RungSpec:
    name: str
    selection: bool
    plans: tuple[Path, ...]


@dataclass(frozen=True)
class SetAside:
    tool: str
    mode: str
    knobs: Mapping[str, object]
    rung: str
    note: str


@dataclass(frozen=True)
class Campaign:
    path: Path
    sha256: str
    name: str
    draw_seed: int
    ceiling_usd: Decimal
    ceiling_attempts: int
    allowance_s: int
    categories: Mapping[str, frozenset[ModeRef]]
    assisted: frozenset[ModeRef]
    rungs: tuple[RungSpec, ...]
    set_aside: tuple[SetAside, ...]
    bound_keys: tuple[str, ...]
    """Config keys that bind a fixture, not a knob (a companion's digest)."""

    def category_of(self, ref: ModeRef) -> str | None:
        return next((name for name, refs in self.categories.items() if ref in refs), None)


def load_campaign(path: Path, repo: Path) -> Campaign:
    doc, digest = _yaml(path)
    keys = (
        "campaign_version", "name", "methodology", "draw_seed", "ceiling_usd",
        "ceiling_attempts", "provisioning_allowance_s", "categories", "assisted", "rungs",
        "rung_bound_config_keys",
        "set_aside_by_spend_ceiling",
    )  # fmt: skip
    doc = _table(doc, keys, keys[:-1], f"campaign file {path}")
    if doc["campaign_version"] != CAMPAIGN_VERSION:
        raise DecideError(f"{path}: campaign_version must be {CAMPAIGN_VERSION}")
    categories: dict[str, frozenset[ModeRef]] = {}
    for name, entries in _table(
        doc["categories"], list(doc["categories"] or {}), (), "categories"
    ).items():
        if not isinstance(entries, list) or not entries:
            raise DecideError(f"{path}: category {name!r} must list its eligible modes")
        categories[_str(name, "category")] = frozenset(_ref(e, f"{path}: {name}") for e in entries)
    assisted = frozenset(_ref(e, f"{path}: assisted") for e in doc["assisted"] or [])
    placed = [ref for refs in categories.values() for ref in refs] + list(assisted)
    if len(placed) != len(set(placed)):
        raise DecideError(f"{path}: a mode is in more than one category or also assisted")
    rungs: list[RungSpec] = []
    for entry in doc["rungs"] or []:
        item = _table(entry, ("name", "kind", "plans"), ("name", "kind", "plans"), f"{path}: rung")
        if item["kind"] not in ("selection", "diagnostic"):
            raise DecideError(f"{path}: a rung's kind is selection or diagnostic")
        if not isinstance(item["plans"], list) or not item["plans"]:
            raise DecideError(f"{path}: rung {item['name']!r} names no plan")
        rungs.append(
            RungSpec(
                _str(item["name"], "rung name"),
                item["kind"] == "selection",
                tuple(repo / _str(p, "plan path") for p in item["plans"]),
            )
        )
    names = [rung.name for rung in rungs]
    if len(names) != len(set(names)) or not rungs or not rungs[0].selection:
        raise DecideError(f"{path}: rung names must be unique and the first rung a selection rung")
    plans = [p for rung in rungs for p in rung.plans]
    if len(plans) != len(set(plans)):
        raise DecideError(f"{path}: a plan is named twice")
    set_aside = tuple(
        SetAside(
            _str(item["tool"], "tool"),
            _str(item["mode"], "mode"),
            dict(_table(item["knobs"], list(item["knobs"] or {}), (), "knobs")),
            _str(item["rung"], "rung"),
            _str(item["note"], "note"),
        )
        for item in (
            _table(
                e,
                ("tool", "mode", "knobs", "rung", "note"),
                ("tool", "mode", "knobs", "rung", "note"),
                f"{path}: set aside",
            )
            for e in doc.get("set_aside_by_spend_ceiling") or []
        )
    )
    for aside in set_aside:
        if aside.rung not in names:
            raise DecideError(
                f"{path}: a configuration is set aside at unknown rung {aside.rung!r}"
            )
    return Campaign(
        path=path,
        sha256=digest,
        name=_str(doc["name"], "name"),
        draw_seed=_int(doc["draw_seed"], "draw_seed"),
        ceiling_usd=_money(doc["ceiling_usd"], "ceiling_usd"),
        ceiling_attempts=_int(doc["ceiling_attempts"], "ceiling_attempts", 1),
        allowance_s=_int(doc["provisioning_allowance_s"], "provisioning_allowance_s"),
        categories=categories,
        assisted=assisted,
        rungs=tuple(rungs),
        set_aside=set_aside,
        bound_keys=tuple(_str(k, "rung-bound key") for k in doc["rung_bound_config_keys"] or []),
    )


@dataclass(frozen=True)
class SerialMode:
    claims: tuple[str, ...]
    other_shapes: Mapping[str, int]


@dataclass(frozen=True)
class PlanDecl:
    """One plan and what its decisions file declares for it."""

    plan: bench.Plan
    path: Path
    sha256: str
    staged_rows: int
    staged_source: str
    exclusions: Mapping[ModeRef, int]
    accumulating: frozenset[ModeRef]
    serial: Mapping[ModeRef, SerialMode]
    defaults: Mapping[ModeRef, Mapping[str, object]]

    def modes(self) -> set[ModeRef]:
        return {ModeRef(case.tool, case.mode) for case in self.plan.cases}


def decisions_path_for(plan_path: Path) -> Path:
    return plan_path.with_name(plan_path.stem + DECISIONS_SUFFIX)


def load_decl(plan: bench.Plan, campaign: Campaign) -> PlanDecl:
    """A plan's decisions file, checked against the plan bytes and the screen contract."""
    path = decisions_path_for(plan.path)
    doc, digest = _yaml(path)
    keys = ("decisions_version", "campaign", "plan", "plan_sha256", "staged_count",
            "accumulating", "serial", "defaults")  # fmt: skip
    doc = _table(doc, keys, keys[:5], f"decisions file {path}")
    if doc["decisions_version"] != DECISIONS_VERSION:
        raise DecideError(f"{path}: decisions_version must be {DECISIONS_VERSION}")
    if doc["campaign"] != campaign.name or doc["plan"] != plan.path.name:
        raise DecideError(f"{path} declares for another campaign or plan")
    if doc["plan_sha256"] != plan.digest:
        raise DecideError(
            f"{path} was written for plan bytes {doc['plan_sha256']}, not {plan.digest}: "
            "a changed plan is a new plan, and its declarations are reviewed again"
        )
    _screen_contract(plan)
    staged = _table(
        doc["staged_count"],
        ("rows", "source", "exclusions"),
        ("rows", "source"),
        f"{path}: staged_count",
    )
    seekparquet = plan.replay is not None and plan.replay.backend.fixture_layout == "seekparquet"
    if staged["source"] != ("manifest" if seekparquet else "audit"):
        raise DecideError(
            f"{path}: the staged count of a SeekParquet fixture is its manifest's total "
            "(source: manifest); of any other fixture, its audited count (source: audit)"
        )
    exclusions: dict[ModeRef, int] = {}
    for entry in staged.get("exclusions") or []:
        item = _table(
            entry,
            ("tool", "mode", "rows", "reason"),
            ("tool", "mode", "rows", "reason"),
            f"{path}: exclusion",
        )
        exclusions[_ref(item, f"{path}: exclusion")] = _int(item["rows"], "exclusion rows", 1)
        _str(item["reason"], "exclusion reason")
    accumulating = frozenset(
        _ref(
            _table(
                e, ("tool", "mode", "basis"), ("tool", "mode", "basis"), f"{path}: accumulating"
            ),
            path.name,
        )
        for e in doc.get("accumulating") or []
    )
    serial: dict[ModeRef, SerialMode] = {}
    for entry in doc.get("serial") or []:
        item = _table(
            entry,
            ("tool", "mode", "claims", "other_shapes"),
            ("tool", "mode", "claims"),
            f"{path}: serial",
        )
        claims = item["claims"]
        if not isinstance(claims, list) or not claims:
            raise DecideError(f"{path}: a serial mode cites its tool entry's claims")
        others = _table(item.get("other_shapes") or {}, OTHER_SHAPES, (), f"{path}: other_shapes")
        serial[_ref(item, path.name)] = SerialMode(
            tuple(_str(c, "claim") for c in claims),
            {shape: _int(others.get(shape, 0), shape) for shape in OTHER_SHAPES},
        )
    defaults: dict[ModeRef, Mapping[str, object]] = {}
    for entry in doc.get("defaults") or []:
        item = _table(
            entry,
            ("tool", "mode", "knobs", "source"),
            ("tool", "mode", "knobs", "source"),
            f"{path}: defaults",
        )
        if not isinstance(item["knobs"], dict) or not item["knobs"]:
            raise DecideError(f"{path}: a documented default names its knobs")
        defaults[_ref(item, path.name)] = dict(item["knobs"])
        _str(item["source"], "default source")
    decl = PlanDecl(
        plan, path, digest, _int(staged["rows"], "staged rows", 1), str(staged["source"]),
        exclusions, accumulating, serial, defaults,
    )  # fmt: skip
    modes = decl.modes()
    for ref in [*exclusions, *accumulating, *serial, *defaults]:
        if ref not in modes:
            raise DecideError(f"{path}: {ref.label()} is declared but the plan runs no such mode")
    for ref in modes:
        classes = [ref in serial, campaign.category_of(ref) is not None, ref in campaign.assisted]
        if sum(classes) != 1:
            raise DecideError(
                f"{path}: {ref.label()} must be exactly one of serial (here), a selection "
                "category or assisted (in the campaign file)"
            )
        if campaign.category_of(ref) is not None and ref not in defaults:
            raise DecideError(
                f"{path}: {ref.label()} is in a category but has no documented default"
            )
    return decl


def _screen_contract(plan: bench.Plan) -> None:
    """A diagnostic, uncalibrated, latency-injected Go replay screen, and nothing else."""
    replay = plan.replay
    if (
        replay is None
        or not replay.backend.is_go
        or replay.capacity_status != "uncalibrated"
        or replay.backend.latency_deadlines_ms is None
    ):
        raise DecideError(
            f"{plan.path} is not a functional replay screen: an uncalibrated, "
            "latency-injected Go replay plan"
        )
    for case in plan.cases:
        if case.purpose != "diagnostic" or case.statistic != "timing":
            raise DecideError(f"{plan.path}: every screen row is a diagnostic timing row")


def _check_across(
    decls: Sequence[PlanDecl], rungs: Sequence[tuple[RungSpec, list[PlanDecl]]]
) -> None:
    """Classifications and defaults agree everywhere; a rung's plans share one fixture."""
    for name, field_of in (
        ("accumulating", lambda d: d.accumulating),
        ("serial", lambda d: set(d.serial)),
    ):
        declared = set().union(*(field_of(d) for d in decls))
        for decl in decls:
            for ref in declared & decl.modes():
                if ref not in field_of(decl):
                    raise DecideError(
                        f"{decl.path}: {ref.label()} is {name} elsewhere in the campaign"
                    )
    seen: dict[ModeRef, Mapping[str, object]] = {}
    for decl in decls:
        for ref, knobs in decl.defaults.items():
            if seen.setdefault(ref, knobs) != knobs:
                raise DecideError(
                    f"{decl.path}: {ref.label()}'s documented default differs elsewhere"
                )
    for index, (spec, members) in enumerate(rungs):
        if index > 0 and any(d.serial for d in members):
            raise DecideError(f"rung {spec.name}: a serial chain runs on the first rung only")
        facts = {
            (
                d.plan.bucket,
                None if d.plan.replay is None else d.plan.replay.backend.fixture_sha256,
                None if d.plan.replay is None else d.plan.replay.backend.latency_deadlines_ms,
                d.staged_rows,
            )
            for d in members
        }
        if len(facts) != 1:
            raise DecideError(
                f"rung {spec.name}: its plans disagree on fixture, deadlines or count"
            )


# --------------------------------------------------------------------------- rates, jobs, evidence


@dataclass(frozen=True)
class SpotRates:
    rates: Mapping[str, Decimal]
    region: str
    source: str


def load_spot_rates(path: Path, overrides: Sequence[str]) -> SpotRates:
    doc, _ = _yaml(path)
    keys = ("spot_rates_version", "as_of", "region", "currency", "source", "per_hour")
    doc = _table(doc, keys, keys, f"spot rates {path}")
    if doc["spot_rates_version"] != RATES_VERSION or doc["currency"] != "USD":
        raise DecideError(f"{path}: spot_rates_version must be {RATES_VERSION}, currency USD")
    rates = {str(k): _money(v, f"{path}: {k}") for k, v in dict(doc["per_hour"]).items()}
    source = f"{path.name}: {doc['region']}, USD/h, as of {doc['as_of']}; {doc['source']}"
    for override in overrides:
        machine, sep, value = override.partition("=")
        if not sep or not machine:
            raise DecideError(f"--spot-rate takes MACHINE=USD_PER_HOUR, not {override!r}")
        rates[machine] = _money(value, f"--spot-rate {machine}")
        source += f"; {machine} set to {value} by --spot-rate"
    return SpotRates(rates, _str(doc["region"], "region"), source)


@dataclass(frozen=True)
class ProviderJob:
    """One job as the provider recorded it, or why its records cannot be used."""

    state: str | None
    seconds: Decimal | None
    preempted: bool
    problem: str | None


def load_provider_jobs(paths: Sequence[Path]) -> dict[str, ProviderJob]:
    """Batch job records (``gcloud batch jobs list|describe --format=json``) by full name.

    A record is reduced to its creation, its terminal transition (the status
    event that set the terminal state) and whether that event names a Spot
    preemption. Several records of one job reconcile only if they agree; a
    record that is not yet terminal adds nothing. Two terminal records that
    disagree, or an interval that runs backwards, make the job unusable.
    """
    found: dict[str, list[tuple[str, str, str, bool]]] = {}
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        for job in document if isinstance(document, list) else [document]:
            if not isinstance(job, dict) or not isinstance(job.get("name"), str):
                raise DecideError(f"{path}: not a Batch job record")
            raw_status = job.get("status")
            status: dict[str, Any] = raw_status if isinstance(raw_status, dict) else {}
            state = status.get("state")
            if state not in ("SUCCEEDED", "FAILED", "CANCELLED"):
                continue
            terminal = [
                e
                for e in status.get("statusEvents") or []
                if isinstance(e, dict) and str(e.get("description", "")).find(f"to {state}") >= 0
            ]
            if len(terminal) != 1 or not job.get("createTime") or not terminal[0].get("eventTime"):
                found.setdefault(job["name"], []).append(("", "", "unreadable", False))
                continue
            event = terminal[0]
            found.setdefault(job["name"], []).append(
                (
                    str(job["createTime"]),
                    str(event["eventTime"]),
                    str(state),
                    bool(PREEMPTION_EVENT.search(str(event.get("description", "")))),
                )
            )
    jobs: dict[str, ProviderJob] = {}
    for name, records in found.items():
        distinct = set(records)
        if len(distinct) != 1 or records[0][2] == "unreadable":
            jobs[name] = ProviderJob(
                None, None, False, "the provider's records of this job disagree or are unreadable"
            )
            continue
        create, end, state, preempted = records[0]
        seconds = _seconds(create, end)
        if seconds < 0:
            jobs[name] = ProviderJob(None, None, False, "the provider's interval runs backwards")
            continue
        jobs[name] = ProviderJob(state, seconds, preempted, None)
    return jobs


def provider_name(row: sqlite3.Row) -> str:
    project = json.loads(str(row["executor_env"])).get("project")
    return f"projects/{project}/locations/{row['location']}/jobs/{row['job_name']}"


LEDGER_TO_PROVIDER = {
    "SUCCEEDED": "SUCCEEDED",
    "FAILED": "FAILED",
    "ACCEPTED": "FAILED",
    "CANCELLED": "CANCELLED",
}


class Evidence:
    """One immutable snapshot of each attempt's ``result.json``, under a scratch directory.

    With a mirror, only the mirror is read, and an attempt absent from it is
    ``NOT_READ``: an incomplete mirror is never a missing marker. Without one,
    the attempt's recorded prefix is read, and an absent marker there is the
    report's ``MISSING_EVIDENCE``. A read that fails is ``NOT_READ``.
    """

    def __init__(self, mirror: Path | None, scratch: Path) -> None:
        self.mirror = mirror
        self.scratch = scratch

    def snapshot(self, row: sqlite3.Row) -> tuple[Path | None, str]:
        attempt_id = str(row["attempt_id"])
        local = self.scratch / attempt_id
        local.mkdir(parents=True, exist_ok=True)
        if self.mirror is not None:
            for candidate in (
                self.mirror / attempt_id / "result.json",
                self.mirror / f"{attempt_id}.result.json",
            ):
                if candidate.is_file():
                    shutil.copyfile(candidate, local / "result.json")
                    return local, "local mirror"
            return None, "absent from the local mirror (not a verified missing marker)"
        prefix = str(row["result_prefix"])
        try:
            if prefix.startswith("gs://"):
                uri = prefix.rstrip("/") + "/result.json"
                if gcs.blob_exists(uri):
                    (local / "result.json").write_bytes(gcs.download_bytes(uri))
            elif (Path(prefix) / "result.json").is_file():
                shutil.copyfile(Path(prefix) / "result.json", local / "result.json")
        except Exception as exc:  # any failed read is evidence not read, never evidence absent
            return None, f"the recorded prefix could not be read: {type(exc).__name__}"
        return local, "recorded prefix"


# --------------------------------------------------------------------------- attempts and rule 1


@dataclass(frozen=True)
class AttemptView:
    """What rule 1 and the spend account read of one ledger row, its evidence and its job."""

    attempt_id: str
    case_id: str
    attempt: int
    state: str
    machine_type: str
    location: str
    container_memory_gb: int | None
    recorded_at: str
    settled_at: str | None
    max_run_s: int | None
    provider: ProviderJob | None
    evidence_state: str = NOT_READ
    evidence_source: str = "not read"
    fields: tuple[str, ...] | None = None
    replay_state: str = "-"
    timing: str = "-"
    exit_code: object = None
    worker_exit: object = None
    worker_refusal: str | None = None
    timed_out: object = None
    subject_started: bool | None = None
    instrument_failure: str | None = None
    row_count: object = None
    wall_seconds: object = None
    max_rss_kb: object = None
    shape_requests: Mapping[str, float] | None = None
    non_2xx: float | None = None
    http_5xx: float | None = None
    worker_page_deadline_ms: float | None = None


@dataclass(frozen=True)
class Classification:
    cls: str
    reason: str
    detail: str


def _max_run_s(request: object) -> int | None:
    try:
        value = request["taskGroups"][0]["taskSpec"]["maxRunDuration"]  # type: ignore[index]
    except (KeyError, IndexError, TypeError):
        return None
    match = re.fullmatch(r"(\d+)s", str(value))
    return int(match.group(1)) if match else None


def _instrument_failure(evidence: object) -> str | None:
    """A replay instrument failure the evidence itself records before the subject started.

    Readiness that was attempted and failed, or a failed ``before`` scrape. A
    readiness never attempted (the capsule's setup failed first) is not one.
    """
    if not isinstance(evidence, Mapping):
        return None
    readiness = evidence.get("readiness")
    if isinstance(readiness, Mapping) and readiness.get("state") != "ready":
        return f"server readiness {readiness.get('state')!r}"
    for error in evidence.get("errors") or []:
        if isinstance(error, Mapping) and error.get("phase") in ("readiness", "before"):
            return f"{error.get('phase')}: {error.get('error')}"
    return None


def _status_classes(evidence: object) -> float | None:
    """Answers outside 2xx over the subject run, from the status-class counter; None if absent."""
    if not isinstance(evidence, Mapping):
        return None
    tags: set[str] = set()
    for phase in ("before", "after"):
        observation = evidence.get(phase)
        metrics = observation.get("metrics") if isinstance(observation, Mapping) else None
        for meter in (metrics or {}).get("meters") or [] if isinstance(metrics, Mapping) else []:
            if isinstance(meter, Mapping) and meter.get("name") == STATUS_METER:
                tags.add(json.dumps(meter.get("tags") or {}, sort_keys=True))
    if not tags:
        return None
    total = 0.0
    for raw in tags:
        tag = json.loads(raw)
        delta = replay_contract._meter_delta(
            evidence.get("before"), evidence.get("after"), name=STATUS_METER, kind="counter",
            tags=tag, field="count", absent_is_zero=True,
        )  # fmt: skip
        if delta is None:
            return None
        total += 0.0 if tag.get("status_class") == "2xx" else delta
    return total


def _served_worker_page_ms(document: str) -> float | None:
    backend = replay_contract.parse_document(document).backend
    deadlines = dict(backend.latency_deadlines_ms or ())
    if WORKER_PAGE not in deadlines or backend.latency_scale is None:
        return None
    return replay_contract.served_deadline_ns(deadlines[WORKER_PAGE], backend.latency_scale) / 1e6


def observe(
    row: sqlite3.Row,
    *,
    evidence: Evidence | None,
    adapter_root: str,
    provider: Mapping[str, ProviderJob],
) -> AttemptView:
    """One row through the report's own binding, read from one snapshot of its evidence."""
    base = AttemptView(
        attempt_id=str(row["attempt_id"]),
        case_id=str(row["case_id"]),
        attempt=int(row["attempt"]),
        state=str(row["state"]),
        machine_type=str(row["machine_type"]),
        location=str(row["location"]),
        container_memory_gb=row["container_memory_gb"],
        recorded_at=str(row["recorded_at"]),
        settled_at=row["settled_at"],
        max_run_s=_max_run_s(json.loads(str(row["request_json"]))),
        provider=provider.get(provider_name(row)),
    )
    if base.state not in TERMINAL_STATES or evidence is None:
        return base
    local, source = evidence.snapshot(row)
    if local is None:
        return replace(base, evidence_source=source)
    bound = report.row_for(
        cast(sqlite3.Row, {**dict(row), "result_prefix": str(local)}), adapter_root=adapter_root
    )
    view = replace(
        base,
        evidence_state=str(bound["evidence_state"]),
        evidence_source=source,
        fields=None if bound["fields"] == "-" else tuple(str(bound["fields"]).split(",")),
    )
    if bound["evidence_state"] != "RESULT_BOUND":
        return view
    result = json.loads((local / "result.json").read_bytes())  # the snapshot row_for bound
    replay_evidence = result.get("replay_evidence")
    detail = bound.get("replay_timing_detail")
    shapes = detail.get("shapes") if isinstance(detail, dict) else None
    before = replay_evidence.get("before") if isinstance(replay_evidence, Mapping) else None
    after = replay_evidence.get("after") if isinstance(replay_evidence, Mapping) else None
    errors = [
        replay_contract.counter_value(o, replay_contract.ERROR_COUNTER) for o in (before, after)
    ]
    return replace(
        view,
        replay_state=str(bound["replay_state"]),
        timing=str(bound["replay_timing"]),
        exit_code=result.get("exit_code"),
        worker_exit=result.get("worker_exit_code"),
        worker_refusal=bound["worker_refusal"],
        timed_out=result.get("timed_out"),
        subject_started=result.get("execution") is not None,
        instrument_failure=_instrument_failure(replay_evidence),
        row_count=result.get("row_count"),
        wall_seconds=result.get("wall_seconds"),
        max_rss_kb=result.get("max_rss_kb"),
        shape_requests=(
            {s: float(v["requests"]) for s, v in shapes.items() if isinstance(v, dict)}
            if isinstance(shapes, dict)
            else None
        ),
        non_2xx=_status_classes(replay_evidence),
        http_5xx=None if None in errors else cast(float, errors[1]) - cast(float, errors[0]),
        worker_page_deadline_ms=_served_worker_page_ms(str(row["replay"])),
    )


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def classify(view: AttemptView, staged: int | None) -> Classification:
    """Rule 1 for one attempt, as the methodology and its 2026-12-16 clarification read."""
    if view.state not in TERMINAL_STATES:
        return Classification(UNDETERMINED, "not-settled", f"ledger state {view.state}")
    if view.state == "NOT_CREATED":
        # Never created, so never bound: the report's MISSING_EVIDENCE, which rule 1
        # calls inconclusive. There is no provider job to consult.
        return Classification(INCONCLUSIVE, "MISSING_EVIDENCE", "the job was never created")
    if view.provider is None:
        return Classification(UNDETERMINED, "no-provider-record", "no provider record of this job")
    if view.provider.problem is not None:
        return Classification(UNDETERMINED, "provider-record", view.provider.problem)
    if view.provider.state != LEDGER_TO_PROVIDER.get(view.state):
        return Classification(
            UNDETERMINED, "provider-record",
            f"the provider says {view.provider.state}, the ledger {view.state}",
        )  # fmt: skip
    if view.provider.preempted:
        return Classification(
            UNRESOLVED, SPOT_PREEMPTION, "the provider confirms a Spot preemption"
        )
    if view.evidence_state == NOT_READ:
        return Classification(UNDETERMINED, "evidence-not-read", view.evidence_source)
    if view.evidence_state != "RESULT_BOUND":
        return Classification(INCONCLUSIVE, view.evidence_state, f"evidence {view.evidence_state}")
    if view.subject_started is False:
        if view.instrument_failure is not None:
            return Classification(
                UNRESOLVED, INSTRUMENT_REFUSAL,
                f"failure before the subject started: {view.instrument_failure}",
            )  # fmt: skip
        return Classification(
            TOOL_RESULT, "subject-not-started",
            "the subject did not start and no instrument failure is recorded",
        )  # fmt: skip
    if view.replay_state == "REFUSED":
        return Classification(UNRESOLVED, INSTRUMENT_REFUSAL, "replay evidence REFUSED")
    if view.timed_out is True and view.timing in PRESSURE_GRADES:
        return Classification(UNRESOLVED, PRESSURE_TIMEOUT, f"timed out; graded {view.timing}")
    if staged is None:
        return Classification(
            UNDETERMINED, "staged-count", "the rung's staged count is undetermined"
        )
    failed = [
        message
        for broken, message in (
            (view.exit_code != 0, f"subject exit {view.exit_code}"),
            (view.timed_out is True, f"timed out, graded {view.timing}"),
            (view.worker_exit != 0, f"worker exit {view.worker_exit}"),
            (not _is_count(view.row_count), "no recorded row count"),
            (
                _is_count(view.row_count) and view.row_count != staged,
                f"count {view.row_count} != {staged}",
            ),
            (view.worker_refusal is not None, f"worker record: {view.worker_refusal}"),
            (view.replay_state != "COMPLETE", f"replay evidence {view.replay_state}"),
        )
        if broken
    ]
    if failed:
        return Classification(TOOL_RESULT, "failed-check", "; ".join(failed))
    return Classification(PASS, "pass", f"count {view.row_count}; graded {view.timing}")


# --------------------------------------------------------------------------- cells


@dataclass(frozen=True, order=True)
class Configuration:
    """A tool at one version, one mode and its knobs: what a category chooses between."""

    tool: str
    mode: str
    knobs: tuple[tuple[str, str], ...]
    tool_slice: str

    @property
    def ref(self) -> ModeRef:
        return ModeRef(self.tool, self.mode)

    def label(self) -> str:
        knobs = ",".join(f"{k}={v}" for k, v in self.knobs)
        return (
            f"{self.tool} {self.mode}"
            + (f" {knobs}" if knobs else "")
            + f" @{self.tool_slice[:12]}"
        )

    def matches(self, tool: str, mode: str, knobs: Mapping[str, object]) -> bool:
        wanted = {k: json.dumps(v, sort_keys=True) for k, v in knobs.items()}
        return (self.tool, self.mode) == (tool, mode) and all(
            dict(self.knobs).get(k) == v for k, v in wanted.items()
        )


def configuration_of(case: bench.Case, tool_slice: str, bound: Sequence[str]) -> Configuration:
    """Its knobs are the case's config less ``mode`` and the campaign's rung-bound keys."""
    knobs = ((k, json.dumps(v, sort_keys=True)) for k, v in case.config if k != "mode")
    return Configuration(
        case.tool, case.mode, tuple(sorted(kv for kv in knobs if kv[0] not in bound)), tool_slice
    )


def planned_key(
    case: bench.Case, bound: Sequence[str]
) -> tuple[str, str, tuple[tuple[str, str], ...]]:
    probe = configuration_of(case, "", bound)
    return probe.tool, probe.mode, probe.knobs


def key_label(key: tuple[str, str, tuple[tuple[str, str], ...]]) -> str:
    return f"{key[0]} {key[1]} " + ",".join(f"{k}={v}" for k, v in key[2])


@dataclass(frozen=True)
class Cell:
    """One case id on one rung: its whole history, and what rule 1 makes of it."""

    rung: str
    configuration: Configuration
    case_id: str
    attempts: tuple[AttemptView, ...]
    classes: tuple[Classification, ...]
    outcome: str
    reason: str
    deciding: AttemptView | None
    staged: int | None

    @property
    def settled(self) -> bool:
        return self.outcome in (PASS, TOOL_RESULT, CELL_UNRESOLVED)


def resolve_cell(
    rung: str, configuration: Configuration, attempts: Sequence[AttemptView], staged: int | None
) -> Cell:
    """The first attempt decides, or its one identical replacement; a third never does."""
    ordered = tuple(sorted(attempts, key=lambda v: v.attempt))
    classes = tuple(classify(view, staged) for view in ordered)

    def cell(outcome: str, reason: str, deciding: AttemptView | None) -> Cell:
        return Cell(
            rung,
            configuration,
            ordered[0].case_id,
            ordered,
            classes,
            outcome,
            reason,
            deciding,
            staged,
        )

    if [v.attempt for v in ordered] != list(range(1, len(ordered) + 1)):
        return cell(
            UNDETERMINED, "the case's ordinals are not 1..n: its history is incomplete", None
        )
    first = classes[0]
    if first.cls in (PASS, TOOL_RESULT):
        if len(ordered) > 1:
            return cell(
                UNDETERMINED, "attempts after a conclusive first attempt: rule 1 allows none", None
            )
        return cell(first.cls, first.detail, ordered[0])
    if first.cls == UNDETERMINED:
        return cell(UNDETERMINED, f"{ordered[0].attempt_id}: {first.detail}", None)
    if len(ordered) == 1:
        return cell(
            CELL_REPLACEMENT_OWED, f"{ordered[0].attempt_id} is {first.cls} ({first.reason})", None
        )
    if len(ordered) > 2:
        return cell(UNDETERMINED, "more than one replacement: rule 1 allows one", None)
    second = classes[1]
    if second.cls in (PASS, TOOL_RESULT):
        return cell(second.cls, second.detail, ordered[1])
    if second.cls == UNDETERMINED:
        return cell(UNDETERMINED, f"{ordered[1].attempt_id}: {second.detail}", None)
    return cell(
        CELL_UNRESOLVED, f"{first.reason}, then {second.reason}: no conclusive attempt", None
    )


@dataclass(frozen=True)
class StagedCount:
    rows: int | None
    source: str
    note: str


class _Bytes:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def read(self, uri: str) -> bytes:
        return self.data


def staged_count(decl: PlanDecl, manifests: Mapping[str, bytes]) -> StagedCount:
    """The full manifest row total, re-read for a SeekParquet fixture; the audit's otherwise."""
    if decl.staged_source == "audit":
        return StagedCount(
            decl.staged_rows, "audit", "declared from the fixture audit; decide cannot re-read it"
        )
    assert decl.plan.replay is not None
    backend = decl.plan.replay.backend
    data = manifests.get(backend.fixture_sha256)
    derived = (
        fixture_rows.derive(backend, _Bytes(data))
        if data is not None
        else fixture_rows.bounded(backend, fixture_rows.GcsStore(), fixture_rows.DERIVE_TIMEOUT_S)
    )
    if derived.rows is None:
        return StagedCount(None, "undetermined", f"manifest not read: {derived.note}")
    if derived.rows != decl.staged_rows:
        return StagedCount(
            None, "undetermined", f"declared {decl.staged_rows}, manifest {derived.rows}"
        )
    return StagedCount(derived.rows, "manifest", derived.note)


@dataclass
class Rung:
    spec: RungSpec
    decls: list[PlanDecl]
    staged: StagedCount
    deadline_ms: float | None
    cells: dict[Configuration, list[Cell]] = field(default_factory=dict)
    not_attempted: list[tuple[str, str, tuple[tuple[str, str], ...]]] = field(default_factory=list)

    @property
    def ran(self) -> bool:
        return bool(self.cells)

    def accumulating(self, ref: ModeRef) -> bool:
        return any(ref in d.accumulating for d in self.decls)

    def serial(self, ref: ModeRef) -> SerialMode | None:
        return next((d.serial[ref] for d in self.decls if ref in d.serial), None)


def assign_cells(
    rungs: Sequence[Rung],
    rows: Sequence[sqlite3.Row],
    views: Mapping[str, AttemptView],
    bound: Sequence[str],
) -> list[str]:
    """Each ledger row to the one plan case its full identity is; rows of no plan are listed."""
    from benchmark.campaign import case_identity

    histories: dict[tuple[str, str], tuple[Configuration, list[AttemptView]]] = {}
    outside: list[str] = []
    for row in rows:
        matches = []
        for rung in rungs:
            for decl in rung.decls:
                plan = decl.plan
                for case in plan.cases:
                    if case.tool != row["tool"] or plan.bucket != row["target_bucket"]:
                        continue
                    case_id, inputs = case_identity(
                        case, auth_role=case.auth_role, target_bucket=plan.bucket,
                        target_region=plan.region, location=str(row["location"]),
                        tool_slice=str(row["tool_slice_sha256"]),
                        platform=str(row["platform_sha256"]),
                    )  # fmt: skip
                    if (
                        case_id == row["case_id"]
                        and inputs == row["case_inputs"]
                        and (case.purpose, case.statistic) == (row["purpose"], row["statistic"])
                    ):
                        matches.append(
                            (
                                rung.spec.name,
                                configuration_of(case, str(row["tool_slice_sha256"]), bound),
                            )
                        )
        if len(set(matches)) != 1:
            outside.append(str(row["attempt_id"]))
            continue
        rung_name, configuration = matches[0]
        histories.setdefault((rung_name, str(row["case_id"])), (configuration, []))[1].append(
            views[str(row["attempt_id"])]
        )
    for rung in rungs:
        for (rung_name, _case_id), (configuration, attempts) in sorted(histories.items()):
            if rung_name != rung.spec.name:
                continue
            staged = None
            if rung.staged.rows is not None:
                staged = rung.staged.rows - max(
                    d.exclusions.get(configuration.ref, 0) for d in rung.decls
                )
            rung.cells.setdefault(configuration, []).append(
                resolve_cell(rung.spec.name, configuration, attempts, staged)
            )
        attempted = {(c.tool, c.mode, c.knobs) for c in rung.cells}
        for decl in rung.decls:
            for case in decl.plan.cases:
                if planned_key(case, bound) not in attempted:
                    rung.not_attempted.append(planned_key(case, bound))
    return outside


# --------------------------------------------------------------------------- rules 2 and 3


def memory_verdict(ratio: Decimal) -> str:
    """Above the ceiling, no further spend; from 80 % to 100 % inclusive, confirm once."""
    if ratio > 1:
        return NO_FURTHER_SPEND
    return CONFIRM_ONCE if ratio >= Decimal("0.8") else ADVANCE


def rule2(cell: Cell, n_current: int | None, target: Rung) -> dict[str, Any]:
    """``max_rss_kb * N_next / N_current`` against ``container_memory_gb`` in KiB, exactly."""
    entry: dict[str, Any] = {
        "configuration": cell.configuration.label(),
        "rung": cell.rung,
        "toward": target.spec.name,
    }
    view = cell.deciding
    if cell.outcome != PASS or view is None:
        return {**entry, "undetermined": f"the cell did not pass rule 1 ({cell.outcome})"}
    entry["attempt_id"] = view.attempt_id
    if not _is_count(view.max_rss_kb) or view.container_memory_gb is None:
        return {**entry, "undetermined": "no max_rss_kb, or no container_memory_gb ceiling"}
    if n_current is None or target.staged.rows is None:
        return {**entry, "undetermined": "a staged count is undetermined"}
    ceiling = int(view.container_memory_gb) * 1024 * 1024
    ratio = Decimal(cast(int, view.max_rss_kb)) * target.staged.rows / n_current / ceiling
    return {
        **entry,
        "max_rss_kb": view.max_rss_kb,
        "n_current": n_current,
        "n_next": target.staged.rows,
        "ceiling_kib": ceiling,
        "percent_of_ceiling": f"{ratio * 100:.4f}",
        "verdict": memory_verdict(ratio),
    }


PROJECTION_ASSUMPTIONS = (
    "full 1,000-key pages, except the last, and one unbroken continuation chain, as the "
    "mode's tool entry documents from source; the aggregate counts only rule out what "
    "contradicts that",
    "start-up and exit cost are attributed to pages, which over-states h slightly",
    "each target's worker-page deadline is its plan's; N is each fixture's full row total",
    "a projection is not a run and never a row: report prose only, with the attempt id",
)


def rule3(
    cell: Cell,
    serial: SerialMode,
    n_current: int | None,
    accumulating: bool,
    targets: Sequence[Rung],
) -> dict[str, Any]:
    """The serial-chain projection from a first-rung cell, or which check stops it."""
    entry: dict[str, Any] = {
        "configuration": cell.configuration.label(),
        "claims": list(serial.claims),
    }
    view = cell.deciding
    if cell.outcome != PASS or view is None:
        return {**entry, "not_projected": f"the cell did not pass rule 1 ({cell.outcome})"}
    entry["attempt_id"] = view.attempt_id
    if n_current is None:
        return {**entry, "not_projected": "the rung's staged count is undetermined"}
    pages = math.ceil(n_current / PAGE_KEYS)
    shapes = view.shape_requests or {}
    checks = [
        (
            "latency injected",
            view.worker_page_deadline_ms is not None,
            view.worker_page_deadline_ms,
        ),
        ("graded TIMING_VALID", view.timing == replay_contract.TIMING_VALID, view.timing),
        (
            f"worker-page requests = {pages}",
            view.shape_requests is not None and shapes.get(WORKER_PAGE) == pages,
            shapes.get(WORKER_PAGE),
        ),
        *(
            (
                f"{s} requests <= {allowed}",
                view.shape_requests is not None and shapes.get(s, 0.0) <= allowed,
                shapes.get(s, 0.0),
            )
            for s, allowed in sorted(serial.other_shapes.items())
        ),
        ("no answer outside 2xx", view.non_2xx == 0, view.non_2xx),
        ("no 5xx", view.http_5xx == 0, view.http_5xx),
        ("the staged count", view.row_count == cell.staged, view.row_count),
    ]
    entry["checks"] = [{"check": n, "ok": ok, "observed": seen} for n, ok, seen in checks]
    failing = [f"{n} (observed {seen})" for n, ok, seen in checks if not ok]
    if failing:
        return {**entry, "not_projected": "fails or cannot show: " + "; ".join(failing)}
    deadline = cast(float, view.worker_page_deadline_ms)
    h_ms = float(cast(float, view.wall_seconds)) * 1000 / pages - deadline
    entry.update(
        label="projected serial wall: report prose input, not a run and not a row",
        inputs={
            "wall_seconds": view.wall_seconds,
            "worker_pages": pages,
            "worker_page_deadline_ms": deadline,
        },
        h_ms=round(h_ms, 3),
        assumptions=list(PROJECTION_ASSUMPTIONS),
        projections=[],
    )
    refused_at: int | None = None
    for target in targets:
        n_next = target.staged.rows
        record: dict[str, Any] = {
            "rung": target.spec.name,
            "n_next": n_next,
            "worker_page_deadline_ms": target.deadline_ms,
        }
        if n_next is None or target.deadline_ms is None:
            entry["projections"].append(
                {**record, "not_projected": "the target's count or deadline is undetermined"}
            )
            continue
        if accumulating:
            memory = rule2(cell, n_current, target)
            if "undetermined" in memory:
                entry["projections"].append(
                    {**record, "not_projected": f"rule 2: {memory['undetermined']}"}
                )
                continue
            if memory["verdict"] == NO_FURTHER_SPEND:
                refused_at = n_next if refused_at is None else min(refused_at, n_next)
        if refused_at is not None and n_next >= refused_at:
            entry["projections"].append(
                {
                    **record,
                    "not_projected": "accumulating: rule 2 refuses this size or a smaller one",
                }
            )
            continue
        next_pages = math.ceil(n_next / PAGE_KEYS)
        record.update(
            pages=next_pages,
            projected_seconds=round(next_pages * (target.deadline_ms + h_ms) / 1000, 1),
        )
        entry["projections"].append(record)
    return entry


# --------------------------------------------------------------------------- standing and selection


@dataclass
class Standing:
    """Where one configuration stands after walking the selection rungs in order."""

    state: str  # IN, OUT or UNDETERMINED
    reason: str
    stop: str | None = None  # rule-1 | rule-2 | rule-3 | spend-ceiling | plan-decision
    confirm_once: bool = False
    history: list[Cell] = field(default_factory=list)


def walk(configuration: Configuration, rungs: Sequence[Rung], campaign: Campaign) -> Standing:
    """Carry a configuration through every selection rung; stops are irreversible."""
    selection = [r for r in rungs if r.spec.selection]
    ref = configuration.ref
    assisted = ref in campaign.assisted
    standing = Standing(IN, "first rung")
    for index, rung in enumerate(selection):
        cells = rung.cells.get(configuration, [])
        if standing.state == OUT:
            if cells:
                return Standing(
                    UNDETERMINED,
                    f"ran on {rung.spec.name} after it was stopped ({standing.reason})",
                    history=standing.history,
                )
            continue
        if standing.state == UNDETERMINED:
            return standing
        if index > 0 and not rung.ran:
            return standing  # its standing toward the next rung to run
        if len(cells) > 1:
            return Standing(
                UNDETERMINED,
                f"{len(cells)} cells on {rung.spec.name}: ambiguous",
                history=standing.history,
            )
        if not cells:
            if index == 0:
                return Standing(UNDETERMINED, "no cell on the first rung", history=standing.history)
            if any(
                s.rung == rung.spec.name and configuration.matches(s.tool, s.mode, s.knobs)
                for s in campaign.set_aside
            ):
                standing = Standing(
                    OUT,
                    f"set aside by the spend ceiling at {rung.spec.name}",
                    "spend-ceiling",
                    history=standing.history,
                )
                continue
            if assisted:
                standing = Standing(
                    OUT,
                    f"not carried to {rung.spec.name} (plan decision)",
                    "plan-decision",
                    history=standing.history,
                )
                continue
            return Standing(
                UNDETERMINED,
                f"entitled to {rung.spec.name}, which ran without it; a spend-ceiling "
                "stop would be recorded in the campaign file",
                history=standing.history,
            )
        cell = cells[0]
        standing.history.append(cell)
        if cell.outcome in (UNDETERMINED, CELL_REPLACEMENT_OWED):
            return Standing(
                UNDETERMINED,
                f"rule 1 on {rung.spec.name}: {cell.outcome} ({cell.reason})",
                history=standing.history,
            )
        if cell.outcome != PASS:
            standing = Standing(
                OUT,
                f"rule 1 on {rung.spec.name}: {cell.outcome}",
                "rule-1",
                history=standing.history,
            )
            continue
        if rung.serial(ref) is not None:
            standing = Standing(
                OUT,
                "rule 3: a serial chain runs on the first rung only",
                "rule-3",
                history=standing.history,
            )
            continue
        following = selection[index + 1] if index + 1 < len(selection) else None
        if following is None:
            standing = Standing(
                IN, "passed rule 1 on every rung it entered", history=standing.history
            )
            continue
        if rung.accumulating(ref):
            memory = rule2(cell, rung.staged.rows, following)
            if "undetermined" in memory:
                return Standing(
                    UNDETERMINED, f"rule 2: {memory['undetermined']}", history=standing.history
                )
            share = f"{memory['percent_of_ceiling']} % of the ceiling at {following.spec.name}"
            if memory["verdict"] == NO_FURTHER_SPEND:
                standing = Standing(OUT, f"rule 2: {share}", "rule-2", history=standing.history)
                continue
            standing = Standing(
                IN,
                f"rule 2: {share}",
                confirm_once=memory["verdict"] == CONFIRM_ONCE,
                history=standing.history,
            )
            continue
        standing = Standing(IN, f"passed rule 1 on {rung.spec.name}", history=standing.history)
    return standing


def configurations(rungs: Sequence[Rung]) -> list[Configuration]:
    return sorted({c for r in rungs if r.spec.selection for c in r.cells})


def entrants(
    rungs: Sequence[Rung], campaign: Campaign, standings: Mapping[Configuration, Standing]
) -> dict[str, Any]:
    """The next selection rung to run, and each configuration's standing toward it."""
    pending = [r for r in rungs if r.spec.selection and not r.ran]
    if not pending:
        return {"next_rung": None, "note": "every selection rung has run"}
    target = pending[0]
    bound = campaign.bound_keys
    planned = {planned_key(c, bound) for d in target.decls for c in d.plan.cases}
    out: dict[str, Any] = {"next_rung": target.spec.name, "configurations": []}
    if target is next(r for r in rungs if r.spec.selection):
        out["configurations"] = [
            {
                "configuration": key_label(k),
                "kind": campaign.category_of(ModeRef(k[0], k[1])) or "-",
                "status": IN,
                "stop": None,
                "reason": "a row of the first rung's plans",
                "in_next_plan": True,
            }
            for k in sorted(planned)
        ]
        return out
    for configuration in configurations(rungs):
        standing = standings[configuration]
        ref = configuration.ref
        kind = campaign.category_of(ref) or ("assisted" if ref in campaign.assisted else "serial")
        state = standing.state
        reason = standing.reason + ("; runs once to confirm" if standing.confirm_once else "")
        if state == IN and kind == "assisted":
            state, reason = "plan-decision", reason + "; assisted fills no selection place"
        out["configurations"].append(
            {
                "configuration": configuration.label(),
                "kind": kind,
                "status": state,
                "stop": standing.stop,
                "reason": reason,
                "in_next_plan": (configuration.tool, configuration.mode, configuration.knobs)
                in planned,
            }
        )
    for rung in rungs:
        if rung.spec.selection and rung.ran:
            for key in sorted(set(rung.not_attempted)):
                out["configurations"].append(
                    {
                        "configuration": key_label(key),
                        "kind": campaign.category_of(ModeRef(key[0], key[1])) or "-",
                        "status": UNDETERMINED,
                        "stop": None,
                        "reason": f"planned on {rung.spec.name}, which has not attempted it",
                        "in_next_plan": key in planned,
                    }
                )
    known = {(c.tool, c.mode, c.knobs) for c in configurations(rungs)} | {
        k for r in rungs if r.spec.selection and r.ran for k in r.not_attempted
    }
    out["next_plan_rows_without_history"] = sorted(key_label(k) for k in planned - known)
    return out


def selection(
    rungs: Sequence[Rung], campaign: Campaign, standings: Mapping[Configuration, Standing]
) -> dict[str, Any]:
    """Among the eligible: five fields, then every stated knob at its default, then the draw."""
    unrun = [r.spec.name for r in rungs if r.spec.selection and not r.ran]
    if unrun:
        return {"withheld": f"selection rungs not yet run: {', '.join(unrun)}"}
    first = next(r for r in rungs if r.spec.selection)
    defaults = {ref: knobs for r in rungs for d in r.decls for ref, knobs in d.defaults.items()}
    out: dict[str, Any] = {"seed": campaign.draw_seed, "categories": {}}
    for name, refs in campaign.categories.items():
        members = [c for c in configurations(rungs) if c.ref in refs]
        unknown = [
            f"{c.label()}: {standings[c].reason}"
            for c in members
            if standings[c].state == UNDETERMINED
        ] + [
            f"{key_label(k)}: planned on {r.spec.name}, not attempted"
            for r in rungs
            if r.spec.selection
            for k in r.not_attempted
            if ModeRef(k[0], k[1]) in refs
        ]
        considered = [
            {
                "configuration": c.label(),
                "status": standings[c].state,
                "reason": standings[c].reason,
            }
            for c in members
        ]
        if unknown:
            out["categories"][name] = {"considered": considered, "withheld": "; ".join(unknown)}
            continue
        remaining = [c for c in members if standings[c].state == IN]
        fields = {
            c: next(
                (v.fields for cell in standings[c].history for v in cell.attempts if v.fields), None
            )
            for c in remaining
        }
        if any(f is None for f in fields.values()):
            out["categories"][name] = {
                "considered": considered,
                "withheld": "a product's fields are unreadable",
            }
            continue
        steps = []
        for label, keep in (
            ("five contract fields", lambda c, f=fields: set(FIVE_FIELDS) <= set(f[c] or ())),
            (
                "every stated knob at its documented default",
                lambda c: c.matches(c.tool, c.mode, defaults[c.ref]),
            ),
        ):
            kept = [c for c in remaining if keep(c)]
            if kept:
                steps.append(f"{label}: {len(kept)} of {len(remaining)}")
                remaining = kept
        record: dict[str, Any] = {"considered": considered, "steps": steps}
        if not remaining:
            record["selected"] = None
        elif len(remaining) == 1:
            record["selected"] = remaining[0].label()
        else:
            ids = {first.cells[c][0].case_id: c for c in remaining}
            draw = sorted(ids)
            chosen = random.Random(campaign.draw_seed).choice(draw)
            record.update(draw={"case_ids": draw, "chosen": chosen}, selected=ids[chosen].label())
        out["categories"][name] = record
    return out


# --------------------------------------------------------------------------- spend


@dataclass(frozen=True)
class ProposedJob:
    label: str
    machine_type: str
    region: str
    max_run_s: int


def proposed_from_dry_run(path: Path) -> list[ProposedJob]:
    """Every attempt of a ``submit --dry-run`` render, which must be whole and on Spot."""
    jobs: list[ProposedJob] = []
    announced: tuple[int, int] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        shape = re.fullmatch(
            r"campaign: \d+ plan row\(s\) expand to (\d+) attempt\(s\) and (\d+) slot\(s\)", line
        )
        if shape:
            announced = (int(shape.group(1)), int(shape.group(2)))
            continue
        parts = line.split(" ", 2)
        if len(parts) != 3 or not parts[2].startswith("{"):
            raise DecideError(
                f"{path}: a line that is neither an attempt nor the closing count: {line[:60]!r}"
            )
        request = json.loads(parts[2])
        try:
            policy = request["allocationPolicy"]["instances"][0]["policy"]
            locations = request["allocationPolicy"]["location"]["allowedLocations"]
        except (KeyError, IndexError, TypeError):
            raise DecideError(f"{path}: {parts[0]} lacks its machine or location") from None
        max_run = _max_run_s(request)
        if (
            policy.get("provisioningModel") != "SPOT"
            or not policy.get("machineType")
            or max_run is None
        ):
            raise DecideError(
                f"{path}: {parts[0]} is not a Spot job with a machine type and maxRunDuration"
            )
        zone = str(locations[-1]).rsplit("/", 1)[-1]
        jobs.append(
            ProposedJob(parts[1], str(policy["machineType"]), zone.rsplit("-", 1)[0], max_run)
        )
    if announced is None or announced != (len(jobs), 0):
        raise DecideError(
            f"{path}: the closing count does not announce its {len(jobs)} attempt(s) and no slot"
        )
    if len({job.label for job in jobs}) != len(jobs):
        raise DecideError(f"{path}: a job name appears twice")
    return jobs


def proposed_replacements(attempt_ids: Sequence[str], rungs: Sequence[Rung]) -> list[ProposedJob]:
    """One replacement per cell, and only where rule 1 owes it."""
    owed = {
        cell.attempts[0].attempt_id: cell.attempts[0]
        for r in rungs
        for cells in r.cells.values()
        for cell in cells
        if cell.outcome == CELL_REPLACEMENT_OWED
    }
    if len(set(attempt_ids)) != len(attempt_ids):
        raise DecideError("--propose-replacement names an attempt twice")
    jobs = []
    for attempt_id in attempt_ids:
        view = owed.get(attempt_id)
        if view is None or view.max_run_s is None:
            raise DecideError(
                f"{attempt_id} is not the first attempt of a cell that is owed a replacement"
            )
        jobs.append(
            ProposedJob(
                f"replacement of {attempt_id}", view.machine_type, view.location, view.max_run_s
            )
        )
    return jobs


def _usd(rate: Decimal, seconds: Decimal) -> Decimal:
    return rate * seconds / 3600


def spend(
    views: Sequence[AttemptView],
    proposed: Sequence[ProposedJob],
    rates: SpotRates,
    campaign: Campaign,
) -> dict[str, Any]:
    """Spent (provider intervals), the reserve (outstanding and proposed), and both ceilings."""
    problems: list[str] = []
    allowance = campaign.allowance_s

    def rate(machine: str, region: str, who: str) -> Decimal | None:
        if region != rates.region:
            problems.append(f"{who}: runs in {region}, the rates are for {rates.region}")
            return None
        if machine not in rates.rates:
            problems.append(f"{who}: no Spot rate for {machine}")
            return None
        return rates.rates[machine]

    spent: list[dict[str, Any]] = []
    reserve: list[dict[str, Any]] = []
    total_spent, total_reserve, estimated = Decimal(0), Decimal(0), Decimal(0)
    for view in views:
        if view.state == "NOT_CREATED":
            continue  # never created: nothing ran, nothing to price
        if view.state not in TERMINAL_STATES:
            r = rate(view.machine_type, view.location, view.attempt_id)
            if r is None or view.max_run_s is None:
                problems.append(f"{view.attempt_id}: outstanding with no rate or maxRunDuration")
                continue
            cost = _usd(r, Decimal(view.max_run_s + allowance))
            total_reserve += cost
            reserve.append({"job": view.attempt_id, "kind": "outstanding", "usd": f"{cost:.6f}"})
            continue
        r = rate(view.machine_type, view.location, view.attempt_id)
        job = view.provider
        if job is None or job.problem is not None or job.seconds is None:
            ledger_s = _seconds(view.recorded_at, view.settled_at) if view.settled_at else None
            problems.append(
                f"{view.attempt_id}: no usable provider record "
                f"({'none' if job is None else job.problem})"
            )
            if r is not None and ledger_s is not None:
                estimated += _usd(r, ledger_s)
            continue
        if r is None:
            continue
        cost = _usd(r, job.seconds)
        total_spent += cost
        row: dict[str, Any] = {
            "job": view.attempt_id,
            "seconds": f"{job.seconds}",
            "usd": f"{cost:.6f}",
        }
        if view.max_run_s is not None and job.seconds > view.max_run_s + allowance:
            row["exceeded_reserve"] = True
        spent.append(row)
    for job_ in proposed:
        r = rate(job_.machine_type, job_.region, job_.label)
        if r is None:
            continue
        cost = _usd(r, Decimal(job_.max_run_s + allowance))
        total_reserve += cost
        reserve.append({"job": job_.label, "kind": "proposed", "usd": f"{cost:.6f}"})
    record: dict[str, Any] = {
        "basis": "provider creation-to-terminal intervals; Spot rates are estimates",
        "rates": rates.source,
        "ceiling_usd": str(campaign.ceiling_usd),
        "ceiling_attempts": campaign.ceiling_attempts,
        "attempts_used": len(views),
        "attempts_proposed": len(proposed),
        "spent": spent,
        "reserve": reserve,
        "overran_reserve": [row["job"] for row in spent if row.get("exceeded_reserve")],
    }
    if problems:
        return {
            **record,
            "fits": None,
            "undetermined": problems,
            "ledger_estimate_usd_unrecorded": f"{estimated:.4f} (estimate, no stated bound)",
        }
    fits_usd = total_spent + total_reserve <= campaign.ceiling_usd
    fits_attempts = len(views) + len(proposed) <= campaign.ceiling_attempts
    return {
        **record,
        "spent_usd": f"{total_spent:.4f}",
        "reserve_usd": f"{total_reserve:.4f}",
        "spent_plus_reserve_usd": f"{total_spent + total_reserve:.4f}",
        "fits_usd": fits_usd,
        "fits_attempts": fits_attempts,
        "fits": fits_usd and fits_attempts,
    }


# --------------------------------------------------------------------------- the command


def _shown(path: Path, repo: Path) -> str:
    """A path as the record shows it: relative to the repository where it is inside it."""
    return str(path.relative_to(repo)) if path.is_relative_to(repo) else str(path)


@contextmanager
def _scratch() -> Iterator[Path]:
    directory = Path(tempfile.mkdtemp(prefix="decide-"))
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def _cell_record(cell: Cell) -> dict[str, Any]:
    return {
        "configuration": cell.configuration.label(),
        "case_id": cell.case_id,
        "outcome": cell.outcome,
        "reason": cell.reason,
        "deciding_attempt": None if cell.deciding is None else cell.deciding.attempt_id,
        "attempts": [
            {
                "attempt_id": v.attempt_id,
                "evidence": v.evidence_state,
                "timing": v.timing,
                "class": c.cls,
                "reason": c.reason,
                "detail": c.detail,
            }
            for v, c in zip(cell.attempts, cell.classes, strict=True)
        ],
    }


def decide(args: argparse.Namespace) -> dict[str, Any]:
    """The decision record for the whole campaign. Reads only."""
    from benchmark.campaign import load_campaign_plan

    repo = bench.bench_dir().parents[1]
    campaign = load_campaign(Path(args.campaign), repo)
    grouped: list[tuple[RungSpec, list[PlanDecl]]] = [
        (spec, [load_decl(load_campaign_plan(p), campaign) for p in spec.plans])
        for spec in campaign.rungs
    ]
    _check_across([d for _, members in grouped for d in members], grouped)
    manifests = {
        hashlib.sha256(d).hexdigest(): d
        for d in (Path(p).read_bytes() for p in args.fixture_manifest or [])
    }
    rungs = []
    for spec, members in grouped:
        replay = members[0].plan.replay
        assert replay is not None
        deadlines = dict(replay.backend.latency_deadlines_ms or ())
        scale = replay.backend.latency_scale or 1.0
        rungs.append(
            Rung(spec, members, staged_count(members[0], manifests),
                 replay_contract.served_deadline_ns(deadlines[WORKER_PAGE], scale) / 1e6)
        )  # fmt: skip

    state = Path(args.state)
    if state.is_file() == bool(args.first_launch):
        raise DecideError(
            "--first-launch is for a campaign with no ledger yet; this ledger exists"
            if state.is_file()
            else f"no ledger at {state}: pass --first-launch only before a campaign's first launch"
        )
    rows: list[sqlite3.Row] = []
    if state.is_file():
        with ledger(str(state), readonly=True) as con:
            rows = attempt_rows(con)
    provider = load_provider_jobs([Path(p) for p in args.batch_jobs or []])
    with _scratch() as scratch:
        evidence = Evidence(None if args.evidence_dir is None else Path(args.evidence_dir), scratch)
        views = {
            str(row["attempt_id"]): observe(
                row, evidence=evidence, adapter_root=args.adapter_root, provider=provider
            )
            for row in rows
        }
    outside = assign_cells(rungs, rows, views, campaign.bound_keys)

    standings = {c: walk(c, rungs, campaign) for c in configurations(rungs)}
    first = rungs[0]
    later = rungs[1:]
    rule2_rows = []
    for index, rung in enumerate(rungs):
        following = (
            next((r for r in rungs[index + 1 :] if r.spec.selection), None)
            if rung.spec.selection
            else None
        )
        for configuration, cells in sorted(rung.cells.items()):
            if following is not None and len(cells) == 1 and rung.accumulating(configuration.ref):
                rule2_rows.append(rule2(cells[0], rung.staged.rows, following))
    rule3_rows = [
        rule3(
            cells[0],
            cast(SerialMode, first.serial(c.ref)),
            first.staged.rows,
            first.accumulating(c.ref),
            later,
        )
        for c, cells in sorted(first.cells.items())
        if first.serial(c.ref) is not None and len(cells) == 1
    ]
    proposed = proposed_from_dry_run(Path(args.propose_dry_run)) if args.propose_dry_run else []
    proposed += proposed_replacements(list(args.propose_replacement or []), rungs)
    rates = load_spot_rates(Path(args.spot_rates), list(args.spot_rate or []))
    settled = [v for v in views.values() if v.state in TERMINAL_STATES and v.state != "NOT_CREATED"]
    covered = sum(1 for v in settled if v.provider is not None and v.provider.problem is None)
    return {
        "record": RECORD_VERSION,
        "inputs": {
            "campaign": {"file": campaign.path.name, "sha256": campaign.sha256},
            "plans": [
                {
                    "rung": spec.name,
                    "plan": _shown(d.plan.path, repo),
                    "plan_sha256": d.plan.digest,
                    "decisions_sha256": d.sha256,
                }
                for spec, members in grouped
                for d in members
            ],
            "ledger": f"{len(rows)} attempt row(s)"
            if state.is_file()
            else "none yet (--first-launch)",
            "evidence": "local mirror" if args.evidence_dir else "recorded prefixes",
            "provider_records": f"{covered} of {len(settled)} settled job(s) have a usable record",
            "rows_outside_the_campaign_plans": outside,
        },
        "rungs": [
            {
                "rung": r.spec.name,
                "kind": "selection" if r.spec.selection else "diagnostic (outside eligibility)",
                "staged_count": dict(r.staged.__dict__),
                "worker_page_deadline_ms": r.deadline_ms,
                "cells": [
                    _cell_record(cell) for _, cells in sorted(r.cells.items()) for cell in cells
                ],
                "ambiguous": sorted(c.label() for c, cells in r.cells.items() if len(cells) > 1),
                "not_attempted": sorted({key_label(k) for k in r.not_attempted}),
            }
            for r in rungs
        ],
        "rule2": rule2_rows,
        "rule3_report_prose_inputs": rule3_rows,
        "standings": [
            {"configuration": c.label(), "state": s.state, "stop": s.stop, "reason": s.reason}
            for c, s in sorted(standings.items())
        ],
        "entrants": entrants(rungs, campaign, standings),
        "selection": selection(rungs, campaign, standings),
        "spend": spend(list(views.values()), proposed, rates, campaign),
    }


# --------------------------------------------------------------------------- rendering and the CLI


def _md_table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    def cell(value: object) -> str:
        return "-" if value is None else str(value).replace("|", "\\|")

    return [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
        *("| " + " | ".join(cell(v) for v in row) + " |" for row in rows),
    ]


def render_markdown(record: Mapping[str, Any]) -> str:
    inputs = record["inputs"]
    lines = [
        "# Screening decision",
        "",
        f"- campaign `{inputs['campaign']['file']}` ({inputs['campaign']['sha256'][:12]})",
        f"- ledger: {inputs['ledger']}; evidence: {inputs['evidence']}",
        f"- provider records: {inputs['provider_records']}",
        "- rows outside the campaign's plans: "
        + (", ".join(inputs["rows_outside_the_campaign_plans"]) or "none"),
        "",
    ]
    for rung in record["rungs"]:
        staged = rung["staged_count"]
        lines += [
            f"## Rule 1 — `{rung['rung']}`, {rung['kind']}",
            "",
            f"Staged count {staged['rows']} ({staged['source']}: {staged['note']}); "
            f"worker-page deadline {rung['worker_page_deadline_ms']} ms.",
            "",
        ]
        rows: list[tuple[object, ...]] = [
            (
                cell["configuration"] if i == 0 else "",
                a["attempt_id"],
                a["class"],
                a["detail"],
                cell["outcome"] if i == 0 else "",
            )
            for cell in rung["cells"]
            for i, a in enumerate(cell["attempts"])
        ]
        lines += [
            *_md_table(("configuration", "attempt", "class", "detail", "cell outcome"), rows),
            "",
        ]
        for key in ("ambiguous", "not_attempted"):
            if rung[key]:
                lines += [f"{key.replace('_', ' ')}: {', '.join(rung[key])}", ""]
    lines += ["## Rule 2", ""]
    lines += _md_table(
        ("configuration", "rung", "toward", "max_rss_kb", "% of ceiling", "verdict"),
        [
            (
                e["configuration"],
                e["rung"],
                e["toward"],
                e.get("max_rss_kb"),
                e.get("percent_of_ceiling"),
                e.get("verdict", e.get("undetermined")),
            )
            for e in record["rule2"]
        ],
    )
    lines += ["", "## Rule 3 — report prose inputs, never rows", ""]
    lines += [f"Assumptions: {'; '.join(PROJECTION_ASSUMPTIONS)}.", ""]
    rows = []
    for e in record["rule3_report_prose_inputs"]:
        projected = "; ".join(
            f"{p['rung']} (N {p['n_next']}, {p['worker_page_deadline_ms']} ms): "
            + (f"{p['projected_seconds']} s" if "projected_seconds" in p else p["not_projected"])
            for p in e.get("projections", [])
        )
        rows.append(
            (
                e["configuration"],
                e.get("attempt_id"),
                e.get("h_ms"),
                projected or e.get("not_projected"),
            )
        )
    lines += _md_table(("configuration", "from attempt", "h ms", "projected wall"), rows)
    lines += ["", "## Standing of each configuration", ""]
    lines += _md_table(
        ("configuration", "state", "stop", "reason"),
        [(e["configuration"], e["state"], e["stop"], e["reason"]) for e in record["standings"]],
    )
    entrants_ = record["entrants"]
    lines += ["", f"## Entrants for the next rung: {entrants_.get('next_rung')}", ""]
    if entrants_.get("note"):
        lines.append(entrants_["note"] + ".")
    lines += _md_table(
        ("configuration", "kind", "status", "reason", "in its plan"),
        [
            (e["configuration"], e["kind"], e["status"], e["reason"], e["in_next_plan"])
            for e in entrants_.get("configurations", [])
        ],
    )
    if entrants_.get("next_plan_rows_without_history"):
        lines += [
            "",
            "Next-plan rows with no history: "
            + "; ".join(entrants_["next_plan_rows_without_history"]),
        ]
    sel = record["selection"]
    lines += ["", "## Selection", ""]
    if "withheld" in sel:
        lines.append(f"Withheld: {sel['withheld']}.")
    else:
        for name, entry in sel["categories"].items():
            if "withheld" in entry:
                lines.append(f"- {name}: withheld ({entry['withheld']})")
                continue
            how = "; ".join(entry["steps"])
            if "draw" in entry:
                how += f"; draw over {entry['draw']['case_ids']} chose {entry['draw']['chosen']}"
            lines.append(f"- {name}: {entry['selected']} ({how})")
    money = record["spend"]
    lines += ["", "## Spend", "", f"Basis: {money['basis']}. Rates: {money['rates']}.", ""]
    if money["fits"] is None:
        lines.append("Fit undetermined: " + "; ".join(money["undetermined"]))
    else:
        lines.append(
            f"Spent ${money['spent_usd']} + reserve ${money['reserve_usd']} = "
            f"${money['spent_plus_reserve_usd']} against ${money['ceiling_usd']}; attempts "
            f"{money['attempts_used']} + {money['attempts_proposed']} "
            f"against {money['ceiling_attempts']}. Fits: {'yes' if money['fits'] else 'no'}."
        )
    if money["overran_reserve"]:
        lines.append("Jobs that outlasted their reserve: " + ", ".join(money["overran_reserve"]))
    return "\n".join(lines) + "\n"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--campaign", required=True, help="the campaign file: rungs, categories, terms"
    )
    parser.add_argument(
        "--evidence-dir", help="read result.json only from this mirror; absence is NOT_READ"
    )
    parser.add_argument(
        "--fixture-manifest",
        action="append",
        help="a local manifest.json, used where it hashes to a plan's fixture_sha256",
    )
    parser.add_argument(
        "--batch-jobs",
        action="append",
        help="Batch job records as JSON; every job of the ledger must be covered",
    )
    parser.add_argument(
        "--first-launch",
        action="store_true",
        help="no ledger exists yet: nothing spent, nothing run",
    )
    parser.add_argument(
        "--propose-dry-run", help="a whole submit --dry-run render: the dispatch to reserve for"
    )
    parser.add_argument(
        "--propose-replacement",
        action="append",
        metavar="ATTEMPT_ID",
        help="the first attempt of a cell owed its replacement",
    )
    parser.add_argument("--spot-rates", default=str(SPOT_RATES))
    parser.add_argument("--spot-rate", action="append", metavar="MACHINE=USD_PER_HOUR")
    parser.add_argument("--adapter-root", default=report.DEFAULT_ADAPTER_ROOT)
    parser.add_argument("--json", help="write the decision record here")


def cmd_decide(args: argparse.Namespace) -> int:
    record = decide(args)
    if args.json:
        Path(args.json).write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(render_markdown(record), end="")
    return 0
