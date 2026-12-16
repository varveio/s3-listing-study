"""``campaign.py rules``: stateless calculators for a functional replay screen's rules.

Normative reference: ``docs/methodology.md``, the 2026-12-16 screening change,
its addenda change and its clarification for mechanical application. Each
subcommand takes explicit inputs, echoes them in its output, and returns one
result; where evidence is missing the result is ``undetermined`` with the
reason. None of them reads a campaign's history to decide anything, and none
dispatches. Which cells are owed a replacement, who enters the next rung, what
is selected and what has been spent are assembled by the operator from these
results and checked when the next plan is reviewed
(``docs/operating/campaign-runbook.md``).

- ``classify``: one attempt, or the attempts of one group, to its rule-1 class.
- ``project-memory``: rule 2 for one attempt of a declared accumulating mode.
- ``project-serial``: rule 3 for one attempt of a declared serial mode, as
  report-prose inputs; a projection is never a row.
- ``draw``: the seeded draw over an explicit list of case ids.
- ``reserve``: the dispatch reserve against both ceilings.

What a plan leaves to itself (staged count and exclusions, accumulating and
serial modes) is read from ``<bucket>.rules.yaml`` beside it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import shutil
import sqlite3
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any, cast

import yaml

from benchmark import fixture_rows, gcs, report
from benchmark import plan as bench
from benchmark import replay as replay_contract
from benchmark.ledger import TERMINAL_STATES, CampaignError, attempt_rows, ledger

RULES_VERSION = 1
TERMS_VERSION = 1
RATES_VERSION = 1
SPOT_RATES = bench.bench_dir() / "spot-rates.yaml"

PASS = "pass"
TOOL_RESULT = "tool-result"
UNRESOLVED = "unresolved-infrastructure"
INCONCLUSIVE = "inconclusive"
UNDETERMINED = "undetermined"
SPOT_PREEMPTION = "spot-preemption"
INSTRUMENT_REFUSAL = "instrument-refusal"
PRESSURE_TIMEOUT = "timeout-under-instrument-pressure"
PRESSURE_GRADES = (replay_contract.PRESSURE_DEGRADED, replay_contract.CAPACITY_FAILED)

ADVANCE = "advance"
CONFIRM_ONCE = "confirm-once"
NO_FURTHER_SPEND = "no-further-spend"
CONFIRM_FLOOR = Fraction(4, 5)

PAGE_KEYS = 1000
WORKER_PAGE = "worker_page"
OTHER_SHAPES = tuple(s for s in replay_contract.INJECT_SHAPES if s != WORKER_PAGE)
STATUS_METER = "swath.replay.protocol.http.requests"
"""Every answered request, tagged by protocol and status_class (swath v0.6.0)."""
PREEMPTION_EVENT = re.compile(r"Spot VM preemption|exit code 50001")
"""Batch's terminal job event quotes the task event; 50001 is its preemption code."""
PROVIDER_TERMINAL = ("SUCCEEDED", "FAILED", "CANCELLED")
NOT_READ = "NOT_READ"


class RulesError(CampaignError):
    """An input the calculators do not accept."""


# --------------------------------------------------------------------------- small parsers


def _table(
    value: object, allowed: Sequence[str], required: Sequence[str], where: str
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RulesError(f"{where} must be a mapping")
    unknown, missing = sorted(set(value) - set(allowed)), sorted(set(required) - set(value))
    if unknown or missing:
        raise RulesError(f"{where}: unknown key(s) {unknown}, missing key(s) {missing}")
    return cast(dict[str, Any], value)


def _int(value: object, where: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise RulesError(f"{where} must be an integer >= {minimum}")
    return value


def _amount(value: object, where: str, *, positive: bool) -> Decimal:
    """An exact, finite amount from its decimal spelling: a string or an integer, never a float.

    YAML reads an unquoted ``3.6000000000000001`` as the float 3.6, so a monetary
    scalar is written quoted (or as an integer) and parsed here digit for digit.
    """
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise RulesError(f"{where} must be a quoted decimal or an integer, not {value!r}")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise RulesError(f"{where} must be a number") from None
    if not amount.is_finite() or amount < 0 or (positive and amount == 0):
        raise RulesError(f"{where} must be finite and {'positive' if positive else 'non-negative'}")
    return amount


def _money(value: object, where: str) -> Decimal:
    return _amount(value, where, positive=True)


_STAMP = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)")


def instant(value: str) -> Decimal:
    """A timestamp as exact epoch seconds, keeping every fractional digit given."""
    match = _STAMP.fullmatch(value)
    if match is None:
        raise RulesError(f"not an RFC 3339 timestamp: {value!r}")
    zone = "+00:00" if match.group(3) == "Z" else match.group(3)
    whole = Decimal(int(datetime.fromisoformat(match.group(1) + zone).timestamp()))
    return whole + (Decimal("0." + match.group(2)) if match.group(2) else Decimal(0))


@dataclass(frozen=True, order=True)
class ModeRef:
    tool: str
    mode: str


def _ref(entry: Mapping[str, Any]) -> ModeRef:
    return ModeRef(str(entry["tool"]), str(entry["mode"]))


# --------------------------------------------------------------------------- plan and rules file


@dataclass(frozen=True)
class PlanRules:
    plan: bench.Plan
    sha256: str
    staged_rows: int
    staged_source: str
    exclusions: Mapping[ModeRef, int]
    accumulating: frozenset[ModeRef]
    serial: Mapping[ModeRef, Mapping[str, int]]


def rules_path_for(plan_path: Path) -> Path:
    return plan_path.with_name(plan_path.stem + ".rules.yaml")


def load_plan_rules(plan_path: Path) -> PlanRules:
    """A screen plan (loaded without today's roster) and its rules file, bound by digest."""
    plan = bench.Plan.load(plan_path)
    replay = plan.replay
    if (
        replay is None
        or not replay.backend.is_go
        or replay.capacity_status != "uncalibrated"
        or replay.backend.latency_deadlines_ms is None
        or any(c.purpose != "diagnostic" or c.statistic != "timing" for c in plan.cases)
    ):
        raise RulesError(f"{plan_path} is not an uncalibrated, latency-injected Go screen plan")
    path = rules_path_for(plan.path)
    if not path.is_file():
        raise RulesError(
            f"{plan.path.name} has no {path.name} beside it: a screen plan's staged count, "
            "exclusions and accumulating and serial modes are declared there, bound to the "
            "plan's bytes by plan_sha256"
        )
    raw = path.read_bytes()
    keys = ("rules_version", "plan", "plan_sha256", "staged_count", "accumulating", "serial")
    doc = _table(yaml.safe_load(raw), keys, keys[:4], f"rules file {path}")
    if doc["rules_version"] != RULES_VERSION or doc["plan"] != plan.path.name:
        raise RulesError(f"{path}: rules_version {RULES_VERSION} for {plan.path.name}")
    if doc["plan_sha256"] != plan.digest:
        raise RulesError(f"{path} was written for other plan bytes; review the two together")
    staged = _table(
        doc["staged_count"], ("rows", "source", "exclusions"), ("rows", "source"), "staged_count"
    )
    seekparquet = replay.backend.fixture_layout == "seekparquet"
    if staged["source"] != ("manifest" if seekparquet else "audit"):
        raise RulesError(f"{path}: a SeekParquet count's source is manifest; any other, audit")
    exclusions = {
        _ref(
            _table(
                e,
                ("tool", "mode", "rows", "reason"),
                ("tool", "mode", "rows", "reason"),
                "exclusion",
            )
        ): _int(e["rows"], "exclusion rows", 1)
        for e in staged.get("exclusions") or []
    }
    accumulating = frozenset(
        _ref(_table(e, ("tool", "mode", "basis"), ("tool", "mode", "basis"), "accumulating"))
        for e in doc.get("accumulating") or []
    )
    serial: dict[ModeRef, Mapping[str, int]] = {}
    for entry in doc.get("serial") or []:
        item = _table(
            entry, ("tool", "mode", "claims", "other_shapes"), ("tool", "mode", "claims"), "serial"
        )
        if not isinstance(item["claims"], list) or not item["claims"]:
            raise RulesError(f"{path}: a serial mode cites its tool entry's claims")
        others = _table(item.get("other_shapes") or {}, OTHER_SHAPES, (), "other_shapes")
        serial[_ref(item)] = {s: _int(others.get(s, 0), s) for s in OTHER_SHAPES}
    modes = {ModeRef(c.tool, c.mode) for c in plan.cases}
    for ref in [*exclusions, *accumulating, *serial]:
        if ref not in modes:
            raise RulesError(f"{path}: {ref.tool} {ref.mode} is declared but not planned")
    return PlanRules(
        plan,
        hashlib.sha256(raw).hexdigest(),
        _int(staged["rows"], "staged rows", 1),
        str(staged["source"]),
        exclusions,
        accumulating,
        serial,
    )


class _Bytes:
    def __init__(self, data: bytes) -> None:
        self.data = data

    def read(self, uri: str) -> bytes:
        return self.data


def staged_rows(rules: PlanRules, manifests: Sequence[Path]) -> tuple[int | None, str]:
    """The fixture's full row total: a SeekParquet manifest re-read, or the audited count."""
    if rules.staged_source == "audit":
        return rules.staged_rows, "audited count, declared in the rules file"
    replay = rules.plan.replay
    assert replay is not None
    backend = replay.backend
    local = {hashlib.sha256(p.read_bytes()).hexdigest(): p.read_bytes() for p in manifests}
    derived = (
        fixture_rows.derive(backend, _Bytes(local[backend.fixture_sha256]))
        if backend.fixture_sha256 in local
        else fixture_rows.bounded(backend, fixture_rows.GcsStore(), fixture_rows.DERIVE_TIMEOUT_S)
    )
    if derived.rows is None:
        return None, f"manifest not read: {derived.note}"
    if derived.rows != rules.staged_rows:
        return None, f"rules file says {rules.staged_rows}, manifest {derived.rows}"
    return derived.rows, "manifest total, re-read"


# --------------------------------------------------------------------------- one attempt


def load_jobs(paths: Sequence[Path]) -> dict[str, dict[str, Any]]:
    """Batch job records by full name, reduced to state, preemption and interval.

    Several records of one job must agree; a terminal record supersedes a
    non-terminal one (the provider moved on), and two terminal records that
    disagree make the job ``conflict``.
    """
    found: dict[str, list[dict[str, Any]]] = {}
    for path in paths:
        document = json.loads(path.read_text(encoding="utf-8"))
        for job in document if isinstance(document, list) else [document]:
            if not isinstance(job, dict) or not isinstance(job.get("name"), str):
                raise RulesError(f"{path}: not a Batch job record")
            status = job.get("status") if isinstance(job.get("status"), dict) else {}
            assert isinstance(status, dict)
            state = str(status.get("state"))
            record: dict[str, Any] = {"state": state, "create": job.get("createTime")}
            policy = (
                (((job.get("allocationPolicy") or {}).get("instances") or [{}])[0]).get("policy")
                or {}
            )
            record["provisioning"] = policy.get("provisioningModel")
            record["machine_type"] = policy.get("machineType")
            if state in PROVIDER_TERMINAL:
                events = [
                    e
                    for e in status.get("statusEvents") or []
                    if isinstance(e, dict) and f"to {state}" in str(e.get("description", ""))
                ]
                record["end"] = events[-1].get("eventTime") if len(events) == 1 else None
                record["preempted"] = any(
                    PREEMPTION_EVENT.search(str(e.get("description"))) for e in events
                )
            found.setdefault(job["name"], []).append(record)
    jobs: dict[str, dict[str, Any]] = {}
    for name, records in found.items():
        terminal = [r for r in records if r["state"] in PROVIDER_TERMINAL]
        distinct = {json.dumps(r, sort_keys=True) for r in terminal}
        if len(distinct) > 1:
            jobs[name] = {"state": "conflict", "problem": "terminal records of this job disagree"}
        else:
            jobs[name] = terminal[0] if terminal else records[-1]
    return jobs


def provider_name(row: sqlite3.Row) -> str:
    project = json.loads(str(row["executor_env"])).get("project")
    return f"projects/{project}/locations/{row['location']}/jobs/{row['job_name']}"


def _snapshot(row: sqlite3.Row, mirror: Path | None, scratch: Path) -> tuple[Path | None, str]:
    """One copy of the attempt's ``result.json``; a mirror's absence is NOT_READ, never missing."""
    attempt_id = str(row["attempt_id"])
    local = scratch / attempt_id
    local.mkdir(parents=True, exist_ok=True)
    if mirror is not None:
        for candidate in (
            mirror / attempt_id / "result.json",
            mirror / f"{attempt_id}.result.json",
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
    except Exception as exc:  # a failed read is evidence not read, never evidence absent
        return None, f"the recorded prefix could not be read: {type(exc).__name__}"
    return local, "recorded prefix"


def _status_non_2xx(evidence: Mapping[str, Any]) -> float | None:
    tags: set[str] = set()
    for phase in ("before", "after"):
        metrics = (evidence.get(phase) or {}).get("metrics") or {}
        for meter in metrics.get("meters") or []:
            if isinstance(meter, Mapping) and meter.get("name") == STATUS_METER:
                tags.add(json.dumps(meter.get("tags") or {}, sort_keys=True))
    if not tags:
        return None
    total = 0.0
    for raw in sorted(tags):
        tag = json.loads(raw)
        delta = replay_contract._meter_delta(
            evidence.get("before"),
            evidence.get("after"),
            name=STATUS_METER,
            kind="counter",
            tags=tag,
            field="count",
            absent_is_zero=True,
        )
        if delta is None:
            return None
        total += 0.0 if tag.get("status_class") == "2xx" else delta
    return total


def facts(
    row: sqlite3.Row,
    *,
    mirror: Path | None,
    scratch: Path,
    adapter_root: str,
    jobs: Mapping[str, Any],
) -> dict[str, Any]:
    """What the rules read of one attempt, from its row, one evidence snapshot and its job."""
    request = json.loads(str(row["request_json"]))
    policy = ((request.get("allocationPolicy") or {}).get("instances") or [{}])[0].get(
        "policy"
    ) or {}
    out: dict[str, Any] = {
        "attempt_id": str(row["attempt_id"]),
        "case_id": str(row["case_id"]),
        "ordinal": int(row["attempt"]),
        "ledger_state": str(row["state"]),
        "ledger_state_detail": row["state_detail"],
        "recorded_provisioning": policy.get("provisioningModel"),
        "machine_type": str(row["machine_type"]),
        "container_memory_gb": row["container_memory_gb"],
        "provider": jobs.get(provider_name(row)),
        "evidence": NOT_READ,
    }
    if out["ledger_state"] not in TERMINAL_STATES:
        return out
    local, source = _snapshot(row, mirror, scratch)
    out["evidence_source"] = source
    if local is None:
        return out
    bound = report.row_for(
        cast(sqlite3.Row, {**dict(row), "result_prefix": str(local)}), adapter_root=adapter_root
    )
    out["evidence"] = str(bound["evidence_state"])
    if out["evidence"] != "RESULT_BOUND":
        return out
    result = json.loads((local / "result.json").read_bytes())
    evidence = (
        result.get("replay_evidence") if isinstance(result.get("replay_evidence"), dict) else {}
    )
    detail = bound.get("replay_timing_detail") or {}
    readiness = evidence.get("readiness")
    errors = [
        replay_contract.counter_value(evidence.get(p), replay_contract.ERROR_COUNTER)
        for p in ("before", "after")
    ]
    backend = replay_contract.parse_document(str(row["replay"])).backend
    deadlines = dict(backend.latency_deadlines_ms or ())
    out.update(
        replay_state=bound["replay_state"],
        timing=bound["replay_timing"],
        exit_code=result.get("exit_code"),
        worker_exit=result.get("worker_exit_code"),
        worker_refusal=bound["worker_refusal"],
        timed_out=result.get("timed_out"),
        subject_started=result.get("execution") is not None,
        instrument_failure=(
            f"readiness {readiness.get('state')!r}"
            if isinstance(readiness, dict) and readiness.get("state") != "ready"
            else next(
                (
                    f"{e.get('phase')}: {e.get('error')}"
                    for e in evidence.get("errors") or []
                    if isinstance(e, dict) and e.get("phase") in ("readiness", "before")
                ),
                None,
            )
        ),
        row_count=result.get("row_count"),
        wall_seconds=result.get("wall_seconds"),
        max_rss_kb=result.get("max_rss_kb"),
        shape_requests={s: v["requests"] for s, v in (detail.get("shapes") or {}).items()},
        non_2xx=_status_non_2xx(evidence),
        http_5xx=None if None in errors else cast(float, errors[1]) - cast(float, errors[0]),
        worker_page_deadline_ms=(
            replay_contract.served_deadline_ns(deadlines[WORKER_PAGE], backend.latency_scale or 1.0)
            / 1e6
            if WORKER_PAGE in deadlines
            else None
        ),
    )
    return out


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def classify(f: Mapping[str, Any], expected: int | None) -> tuple[str, str, str]:
    """``(class, kind, detail)`` for one attempt, as rule 1 and its clarification read."""
    state = f["ledger_state"]
    provider = f.get("provider")
    never_created = state == "NOT_CREATED" or str(f.get("ledger_state_detail") or "").startswith(
        "accepted NOT_CREATED"
    )
    if never_created:
        return INCONCLUSIVE, "MISSING_EVIDENCE", "the job was never created: nothing is bound"
    if state not in TERMINAL_STATES:
        lag = provider is not None and provider.get("state") in PROVIDER_TERMINAL
        return (
            UNDETERMINED,
            "not-settled",
            "ledger not settled" + ("; the provider is: poll" if lag else ""),
        )
    if provider is not None and provider.get("state") == "conflict":
        return UNDETERMINED, "provider-record", provider["problem"]
    if provider is not None and provider.get("preempted"):
        return UNRESOLVED, SPOT_PREEMPTION, "the provider's record confirms a Spot preemption"
    if f["evidence"] == NOT_READ:
        return UNDETERMINED, "evidence-not-read", str(f.get("evidence_source"))
    if f["evidence"] != "RESULT_BOUND":
        confirmed = (
            "no provider record" if provider is None else "the supplied record does not confirm one"
        )
        return INCONCLUSIVE, f["evidence"], f"evidence {f['evidence']}; preemption: {confirmed}"
    if f["subject_started"] is False:
        if f["instrument_failure"]:
            return (
                UNRESOLVED,
                INSTRUMENT_REFUSAL,
                f"before the subject started: {f['instrument_failure']}",
            )
        return (
            TOOL_RESULT,
            "subject-not-started",
            "the subject did not start; no instrument failure recorded",
        )
    if f["replay_state"] == "REFUSED":
        return UNRESOLVED, INSTRUMENT_REFUSAL, "replay evidence REFUSED"
    if f["timed_out"] is True and f["timing"] in PRESSURE_GRADES:
        return UNRESOLVED, PRESSURE_TIMEOUT, f"timed out; graded {f['timing']}"
    if expected is None:
        return UNDETERMINED, "staged-count", "the staged count is undetermined"
    failed = [
        message
        for broken, message in (
            (f["exit_code"] != 0, f"subject exit {f['exit_code']}"),
            (f["timed_out"] is True, f"timed out, graded {f['timing']}"),
            (f["worker_exit"] != 0, f"worker exit {f['worker_exit']}"),
            (not _is_count(f["row_count"]), "no recorded row count"),
            (
                _is_count(f["row_count"]) and f["row_count"] != expected,
                f"count {f['row_count']} != {expected}",
            ),
            (f["worker_refusal"] is not None, f"worker record: {f['worker_refusal']}"),
            (f["replay_state"] != "COMPLETE", f"replay evidence {f['replay_state']}"),
        )
        if broken
    ]
    if failed:
        return TOOL_RESULT, "failed-check", "; ".join(failed)
    return PASS, "pass", f"count {f['row_count']} = {expected}; graded {f['timing']}"


# --------------------------------------------------------------------------- rules 2 and 3


def _kib(value: Fraction) -> str:
    """A KiB figure to 28 significant digits: enough that a rounding never lands on a bound."""
    return f"{Decimal(value.numerator) / Decimal(value.denominator):f}"


def memory_band(projected_kib: Fraction, ceiling_kib: int) -> tuple[str, str]:
    """The band, and the comparison that put the projection in it (made on exact rationals)."""
    shown, ceiling = _kib(projected_kib), _kib(Fraction(ceiling_kib))
    if projected_kib > ceiling_kib:
        return NO_FURTHER_SPEND, f"{shown} KiB > {ceiling} KiB"
    floor = CONFIRM_FLOOR * ceiling_kib
    if projected_kib >= floor:
        return CONFIRM_ONCE, f"{_kib(floor)} KiB <= {shown} KiB <= {ceiling} KiB"
    return ADVANCE, f"{shown} KiB < {_kib(floor)} KiB"


def project_memory(
    f: Mapping[str, Any], n_current: int, targets: Sequence[tuple[str, int]]
) -> dict[str, Any]:
    """``max_rss_kb * N_next / N_current`` against ``container_memory_gb`` in KiB, exactly."""
    if not _is_count(f.get("max_rss_kb")) or f.get("container_memory_gb") is None:
        return {"undetermined": "no bound max_rss_kb, or no container_memory_gb ceiling"}
    ceiling = int(f["container_memory_gb"]) * 1024 * 1024
    out = []
    for name, n_next in targets:
        projected = Fraction(int(f["max_rss_kb"]) * n_next, n_current)
        band, comparison = memory_band(projected, ceiling)
        out.append(
            {
                "target": name,
                "n_next": n_next,
                "projected_kib": f"{float(projected):.3f}",
                "percent_of_ceiling": f"{float(projected / ceiling * 100):.6f}",
                "band": band,
                "exact_comparison": comparison,
            }
        )
    return {
        "max_rss_kb": f["max_rss_kb"],
        "n_current": n_current,
        "ceiling_kib": ceiling,
        "targets": out,
    }


ASSUMPTIONS = (
    "full 1,000-key pages, except the last, and one unbroken continuation chain, as the mode's "
    "tool entry documents from source; the aggregate counts only rule out what contradicts that",
    "start-up and exit cost are attributed to pages, which over-states h slightly",
    "N is each fixture's full manifest row total; each target's worker-page deadline is as given",
    "a projection is not a run and never a row: report prose only, with the attempt id",
)


def pages_of(n: int) -> int:
    """``ceil(n / 1000)`` in integers: a float division loses a page past 2**53 keys."""
    return (n + PAGE_KEYS - 1) // PAGE_KEYS


def project_serial(
    f: Mapping[str, Any],
    allowed: Mapping[str, int],
    n_current: int,
    expected: int,
    targets: Sequence[tuple[str, int, Decimal]],
    accumulating: bool,
) -> dict[str, Any]:
    """Rule 3's checks, ``h`` and the projected wall per target, or which check stops it.

    Only an attempt that passed rule 1 is projected; anything else says why not.
    """
    cls, kind, detail = classify(f, expected)
    if cls != PASS:
        return {"not_projected": f"rule 1: the attempt is {cls} ({kind}: {detail})"}
    pages = pages_of(n_current)
    shapes = f.get("shape_requests")
    checks = [
        (
            "latency injected",
            f.get("worker_page_deadline_ms") is not None,
            f.get("worker_page_deadline_ms"),
        ),
        ("graded TIMING_VALID", f.get("timing") == replay_contract.TIMING_VALID, f.get("timing")),
        (
            f"worker-page requests = ceil(N/1000) = {pages}",
            shapes is not None and shapes.get(WORKER_PAGE) == pages,
            None if shapes is None else shapes.get(WORKER_PAGE),
        ),
        *(
            (
                f"{s} requests <= {n}",
                shapes is not None and shapes.get(s, 0) <= n,
                None if shapes is None else shapes.get(s, 0),
            )
            for s, n in sorted(allowed.items())
        ),
        ("no answer outside 2xx", f.get("non_2xx") == 0, f.get("non_2xx")),
        ("no 5xx", f.get("http_5xx") == 0, f.get("http_5xx")),
        (f"row count = {expected}", f.get("row_count") == expected, f.get("row_count")),
    ]
    out: dict[str, Any] = {
        "checks": [{"check": n, "ok": bool(ok), "observed": seen} for n, ok, seen in checks]
    }
    if not all(ok for _, ok, _ in checks):
        return {**out, "not_projected": "a check fails or cannot be shown"}
    deadline = Decimal(str(f["worker_page_deadline_ms"]))
    h_ms = Decimal(str(f["wall_seconds"])) * 1000 / pages - deadline
    refused_from: int | None = None
    if accumulating:
        memory = project_memory(f, n_current, [(name, n) for name, n, _ in targets])
        if "undetermined" in memory:
            return {**out, "not_projected": f"rule 2: {memory['undetermined']}"}
        refused = [t["n_next"] for t in memory["targets"] if t["band"] == NO_FURTHER_SPEND]
        refused_from = min(refused) if refused else None
    projections = []
    for name, n_next, target_deadline in targets:
        entry: dict[str, Any] = {
            "target": name,
            "n_next": n_next,
            "worker_page_deadline_ms": str(target_deadline),
        }
        if refused_from is not None and n_next >= refused_from:
            entry["not_projected"] = "accumulating: rule 2 refuses this size or a smaller one"
        else:
            next_pages = pages_of(n_next)
            entry.update(
                pages=next_pages,
                projected_seconds=f"{next_pages * (target_deadline + h_ms) / 1000:.1f}",
            )
        projections.append(entry)
    return {
        **out,
        "label": "projected serial wall: report prose input, not a run and not a row",
        "inputs": {
            "wall_seconds": f["wall_seconds"],
            "worker_pages": pages,
            "worker_page_deadline_ms": str(deadline),
        },
        "h_ms": f"{h_ms:.3f}",
        "projections": projections,
        "assumptions": list(ASSUMPTIONS),
    }


# --------------------------------------------------------------------------- terms, draw, reserve


@dataclass(frozen=True)
class Terms:
    name: str
    draw_seed: int
    ceiling_usd: Decimal
    ceiling_attempts: int
    allowance_s: int


def load_terms(path: Path) -> Terms:
    keys = (
        "terms_version",
        "name",
        "draw_seed",
        "ceiling_usd",
        "ceiling_attempts",
        "provisioning_allowance_s",
    )
    doc = _table(yaml.safe_load(path.read_text(encoding="utf-8")), keys, keys, f"terms {path}")
    if doc["terms_version"] != TERMS_VERSION:
        raise RulesError(f"{path}: terms_version must be {TERMS_VERSION}")
    return Terms(
        str(doc["name"]),
        _int(doc["draw_seed"], "draw_seed"),
        _money(doc["ceiling_usd"], "ceiling_usd"),
        _int(doc["ceiling_attempts"], "ceiling_attempts", 1),
        _int(doc["provisioning_allowance_s"], "allowance"),
    )


def draw(case_ids: Sequence[str], seed: int) -> dict[str, Any]:
    if len(set(case_ids)) != len(case_ids) or not case_ids:
        raise RulesError("draw takes one or more distinct case ids")
    ordered = sorted(case_ids)
    return {"seed": seed, "sorted_case_ids": ordered, "chosen": random.Random(seed).choice(ordered)}


@dataclass(frozen=True)
class Rates:
    per_hour: Mapping[str, Decimal]
    region: str
    source: str


def load_rates(path: Path, overrides: Sequence[str]) -> Rates:
    keys = ("spot_rates_version", "as_of", "region", "currency", "source", "per_hour")
    doc = _table(yaml.safe_load(path.read_text(encoding="utf-8")), keys, keys, f"spot rates {path}")
    if doc["spot_rates_version"] != RATES_VERSION or doc["currency"] != "USD":
        raise RulesError(f"{path}: spot_rates_version must be {RATES_VERSION}, currency USD")
    rates = {str(k): _money(v, f"{path}: {k}") for k, v in dict(doc["per_hour"]).items()}
    source = (
        f"{path.name}: {doc['region']}, USD/h, as of {doc['as_of']}; estimates; {doc['source']}"
    )
    for override in overrides:
        machine, sep, value = override.partition("=")
        if not sep or not machine:
            raise RulesError(f"--spot-rate takes MACHINE=USD_PER_HOUR, not {override!r}")
        rates[machine] = _money(value, f"--spot-rate {machine}")
        source += f"; {machine} set to {value} by --spot-rate"
    return Rates(rates, str(doc["region"]), source)


def _max_run(request: Mapping[str, Any]) -> int | None:
    try:
        value = request["taskGroups"][0]["taskSpec"]["maxRunDuration"]
    except (KeyError, IndexError, TypeError):
        return None
    match = re.fullmatch(r"(\d+)s", str(value))
    return int(match.group(1)) if match else None


def render_jobs(path: Path) -> list[tuple[str, str, str, int]]:
    """``(job, machine, region, maxRunDuration)`` of every attempt of a whole, Spot-only render."""
    jobs: list[tuple[str, str, str, int]] = []
    announced: tuple[int, int] | None = None
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for index, line in enumerate(lines):
        shape = re.fullmatch(
            r"campaign: \d+ plan row\(s\) expand to (\d+) attempt\(s\) and (\d+) slot\(s\)", line
        )
        if shape:
            if index != len(lines) - 1:
                raise RulesError(f"{path}: the closing count must be the render's last line, once")
            announced = (int(shape.group(1)), int(shape.group(2)))
            continue
        parts = line.split(" ", 2)
        if len(parts) != 3 or not parts[2].startswith("{"):
            raise RulesError(
                f"{path}: neither an attempt line nor the closing count: {line[:60]!r}"
            )
        request = json.loads(parts[2])
        try:
            policy = request["allocationPolicy"]["instances"][0]["policy"]
            zone = str(request["allocationPolicy"]["location"]["allowedLocations"][-1]).rsplit(
                "/", 1
            )[-1]
        except (KeyError, IndexError, TypeError):
            raise RulesError(f"{path}: {parts[0]} lacks its machine or location") from None
        max_run = _max_run(request)
        if (
            policy.get("provisioningModel") != "SPOT"
            or not policy.get("machineType")
            or max_run is None
        ):
            raise RulesError(
                f"{path}: {parts[0]} is not a Spot job with a machine type and maxRunDuration"
            )
        jobs.append((parts[1], str(policy["machineType"]), zone.rsplit("-", 1)[0], max_run))
    if announced != (len(jobs), 0):
        raise RulesError(
            f"{path}: the closing count does not announce its {len(jobs)} attempt(s) and no slot"
        )
    if len({j[0] for j in jobs}) != len(jobs):
        raise RulesError(f"{path}: a job name appears twice")
    return jobs


def _machine_seconds(value: str) -> tuple[str, int]:
    machine, sep, seconds = value.partition("=")
    if not sep or not machine or not seconds.isdigit():
        raise RulesError(f"takes MACHINE=MAX_RUN_SECONDS, not {value!r}")
    return machine, int(seconds)


def spent_from_jobs(paths: Sequence[Path], rates: Rates) -> tuple[Fraction, list[dict[str, Any]]]:
    """Exact Spot cost of every job in the records, creation to terminal transition.

    Every job must be settled, on Spot, with a rate and an interval; the
    timestamps keep every fractional digit the provider gave.
    """
    total, rows = Fraction(0), []
    for name, job in sorted(load_jobs(paths).items()):
        if job.get("state") not in PROVIDER_TERMINAL:
            raise RulesError(f"{name}: {job.get('state')}; price settled jobs, reserve the rest")
        if job.get("provisioning") != "SPOT":
            raise RulesError(f"{name}: provisioned {job.get('provisioning')}, not SPOT")
        location = re.fullmatch(r"projects/[^/]+/locations/([^/]+)/jobs/[^/]+", name)
        if location is None or location.group(1) != rates.region:
            raise RulesError(f"{name}: not a job in {rates.region}, the rate table's region")
        rate = rates.per_hour.get(str(job.get("machine_type")))
        if rate is None:
            raise RulesError(f"{name}: no Spot rate for {job.get('machine_type')}")
        if not job.get("end") or not job.get("create"):
            raise RulesError(f"{name}: no creation-to-terminal interval")
        seconds = instant(str(job["end"])) - instant(str(job["create"]))
        if seconds < 0:
            raise RulesError(f"{name}: its interval runs backwards")
        cost = Fraction(rate) * Fraction(seconds) / 3600
        total += cost
        rows.append({"job": name.rsplit("/", 1)[-1], "seconds": str(seconds), "usd": usd(cost)})
    return total, rows


def usd(amount: Fraction) -> str:
    """An exact amount as a decimal to 12 places, for reading; comparisons use the fraction."""
    return f"{Decimal(amount.numerator) / Decimal(amount.denominator):.12f}"


def reserve(
    terms: Terms,
    rates: Rates,
    *,
    spent: Fraction,
    spent_basis: str,
    attempts_used: int,
    outstanding: Sequence[tuple[str, int]],
    proposed: Sequence[tuple[str, str, int]],
) -> dict[str, Any]:
    """Spent plus each outstanding and proposed job's maxRunDuration and allowance, exactly."""
    if spent < 0 or attempts_used < 0:
        raise RulesError("spend to date and attempts used cannot be negative")
    lines = []
    total = Fraction(0)
    for kind, machine, region, max_run in [
        ("outstanding", m, rates.region, s) for m, s in outstanding
    ] + [("proposed", m, r, s) for m, r, s in proposed]:
        if region != rates.region or machine not in rates.per_hour:
            raise RulesError(f"no {rates.region} Spot rate for {machine} in {region}")
        cost = Fraction(rates.per_hour[machine]) * (max_run + terms.allowance_s) / 3600
        total += cost
        lines.append(
            {
                "kind": kind,
                "machine": machine,
                "reserved_s": max_run + terms.allowance_s,
                "usd": usd(cost),
            }
        )
    amount = spent + total
    ceiling = Fraction(terms.ceiling_usd)
    attempts = attempts_used + len(proposed)
    return {
        "terms": terms.name,
        "rates": rates.source,
        "spent_usd": usd(spent),
        "spent_basis": spent_basis,
        "reserve": lines,
        "reserve_usd": usd(total),
        "spent_plus_reserve_usd": usd(amount),
        "comparison_usd": f"{amount} {'<=' if amount <= ceiling else '>'} {ceiling} (exact)",
        "comparison_attempts": f"{attempts_used} + {len(proposed)} = {attempts} "
        f"{'<=' if attempts <= terms.ceiling_attempts else '>'} {terms.ceiling_attempts}",
        "fits": amount <= ceiling and attempts <= terms.ceiling_attempts,
        "display_usd": f"{float(amount):.4f}",
    }


# --------------------------------------------------------------------------- the command line


def _rows(state: str, attempt_ids: Sequence[str], group: str | None) -> list[sqlite3.Row]:
    if not Path(state).is_file():
        raise RulesError(f"no ledger at {state}")
    with ledger(state, readonly=True) as con:
        rows = attempt_rows(con, group_id=group) if group else attempt_rows(con)
    if attempt_ids:
        by_id = {str(r["attempt_id"]): r for r in rows}
        missing = [a for a in attempt_ids if a not in by_id]
        if missing:
            raise RulesError(f"not in the ledger: {', '.join(missing)}")
        rows = [by_id[a] for a in attempt_ids]
    if not rows:
        raise RulesError("no attempt selected")
    return rows


def _check_in_plan(rows: Sequence[sqlite3.Row], rules: PlanRules) -> dict[str, ModeRef]:
    """Each row's mode, after checking it is a case of the plan by its full identity."""
    from benchmark.campaign import case_identity

    plan, modes = rules.plan, {}
    for row in rows:
        for case in plan.cases:
            if case.tool != row["tool"] or plan.bucket != row["target_bucket"]:
                continue
            case_id, inputs = case_identity(
                case,
                auth_role=case.auth_role,
                target_bucket=plan.bucket,
                target_region=plan.region,
                location=str(row["location"]),
                tool_slice=str(row["tool_slice_sha256"]),
                platform=str(row["platform_sha256"]),
            )
            if (case_id, inputs, case.purpose, case.statistic) == (
                row["case_id"],
                row["case_inputs"],
                row["purpose"],
                row["statistic"],
            ):
                modes[str(row["attempt_id"])] = ModeRef(case.tool, case.mode)
                break
        else:
            raise RulesError(f"{row['attempt_id']} is not a case of {plan.path.name}")
    return modes


def require_spot(found: Mapping[str, Mapping[str, Any]]) -> None:
    """The screen runs on Spot only: an attempt recorded otherwise yields no screening result."""
    for attempt_id, f in found.items():
        if f.get("recorded_provisioning") != "SPOT":
            raise RulesError(
                f"{attempt_id} was provisioned {f.get('recorded_provisioning')}: the screen runs "
                "on Spot only, so its attempts are not screening results"
            )


def _attempt_facts(
    args: argparse.Namespace,
) -> tuple[PlanRules, list[sqlite3.Row], dict[str, Any], dict[str, ModeRef], int | None, str]:
    rules = load_plan_rules(Path(args.plan))
    rows = _rows(args.state, list(args.attempt or []), getattr(args, "group", None))
    modes = _check_in_plan(rows, rules)
    n, basis = staged_rows(rules, [Path(p) for p in args.fixture_manifest or []])
    jobs = load_jobs([Path(p) for p in args.batch_jobs or []])
    scratch = Path(tempfile.mkdtemp(prefix="rules-"))
    try:
        mirror = None if args.evidence_dir is None else Path(args.evidence_dir)
        found = {
            str(r["attempt_id"]): facts(
                r, mirror=mirror, scratch=scratch, adapter_root=args.adapter_root, jobs=jobs
            )
            for r in rows
        }
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    require_spot(found)
    return rules, rows, found, modes, n, basis


def _inputs(args: argparse.Namespace) -> dict[str, Any]:
    skip = ("func", "func_rules", "command", "rules_command")
    return {k: v for k, v in sorted(vars(args).items()) if k not in skip}


def cmd_classify(args: argparse.Namespace) -> dict[str, Any]:
    rules, rows, found, modes, n, basis = _attempt_facts(args)
    out = []
    for row in rows:
        f = found[str(row["attempt_id"])]
        mode = modes[str(row["attempt_id"])]
        expected = None if n is None else n - rules.exclusions.get(mode, 0)
        cls, kind, detail = classify(f, expected)
        out.append(
            {"class": cls, "kind": kind, "detail": detail, "expected_count": expected, "facts": f}
        )
    return {
        "staged_count": n,
        "staged_basis": basis,
        "exclusions": {f"{k.tool} {k.mode}": v for k, v in rules.exclusions.items()},
        "attempts": out,
    }


def _one(
    args: argparse.Namespace, declared: str
) -> tuple[PlanRules, dict[str, Any], ModeRef, int | None, str]:
    rules, rows, found, modes, n, basis = _attempt_facts(args)
    if len(rows) != 1:
        raise RulesError("a projection takes exactly one attempt")
    (row,) = rows
    mode = modes[str(row["attempt_id"])]
    if mode not in (rules.accumulating if declared == "accumulating" else rules.serial):
        raise RulesError(
            f"{mode.tool} {mode.mode} is not declared {declared} in its plan's rules file"
        )
    return rules, found[str(row["attempt_id"])], mode, n, basis


def _target(value: str, with_deadline: bool) -> tuple[str, int, Decimal]:
    match = re.fullmatch(r"([A-Za-z0-9._-]+)=(\d+)(?:@(\d+(?:\.\d+)?))?", value)
    if match is None or int(match.group(2)) < 1 or (with_deadline and match.group(3) is None):
        raise RulesError(
            f"a target is NAME=N{'@DEADLINE_MS' if with_deadline else ''}, not {value!r}"
        )
    return match.group(1), int(match.group(2)), Decimal(match.group(3) or "0")


def cmd_project_memory(args: argparse.Namespace) -> dict[str, Any]:
    _rules, f, _mode, n, basis = _one(args, "accumulating")
    targets = [_target(t, False)[:2] for t in args.target]
    if n is None:
        return {"attempt_id": f["attempt_id"], "undetermined": f"staged count: {basis}"}
    return {
        "attempt_id": f["attempt_id"],
        "note": "arithmetic only: rule 1 is classify's",
        **project_memory(f, n, targets),
    }


def cmd_project_serial(args: argparse.Namespace) -> dict[str, Any]:
    rules, f, mode, n, basis = _one(args, "serial")
    targets = [_target(t, True) for t in args.target]
    if n is None:
        return {"attempt_id": f["attempt_id"], "undetermined": f"staged count: {basis}"}
    expected = n - rules.exclusions.get(mode, 0)
    return {
        "attempt_id": f["attempt_id"],
        **project_serial(f, rules.serial[mode], n, expected, targets, mode in rules.accumulating),
    }


def cmd_draw(args: argparse.Namespace) -> dict[str, Any]:
    return draw(list(args.case_id), load_terms(Path(args.terms)).draw_seed)


def cmd_reserve(args: argparse.Namespace) -> dict[str, Any]:
    terms = load_terms(Path(args.terms))
    rates = load_rates(Path(args.spot_rates), list(args.spot_rate or []))
    if (args.spent_usd is None) == (not args.spent_jobs):
        raise RulesError("give the spend as exactly one of --spent-usd or --spent-jobs")
    if args.spent_jobs:
        spent, priced = spent_from_jobs([Path(p) for p in args.spent_jobs], rates)
        basis = f"{len(priced)} provider job record(s), creation to terminal transition"
    else:
        stated = _amount(args.spent_usd, "--spent-usd", positive=False)
        spent, basis = Fraction(stated), "stated by the operator"
    proposed = [(m, rates.region, s) for m, s in map(_machine_seconds, args.propose or [])]
    if args.render:
        proposed += [(m, r, s) for _job, m, r, s in render_jobs(Path(args.render))]
    if not proposed:
        raise RulesError("nothing proposed: give --render or --propose")
    return reserve(
        terms,
        rates,
        spent=spent,
        spent_basis=basis,
        attempts_used=args.attempts_used,
        outstanding=[_machine_seconds(o) for o in args.outstanding or []],
        proposed=proposed,
    )


def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="rules_command", required=True)

    def attempt_inputs(p: argparse.ArgumentParser, *, many: bool) -> None:
        p.add_argument("--plan", required=True, help="the plan the attempt is a case of")
        if many:
            target = p.add_mutually_exclusive_group(required=True)
            target.add_argument("--attempt", action="append", help="an attempt id; repeat for more")
            target.add_argument("--group", help="every attempt of one submission group")
        else:
            p.add_argument("--attempt", action="append", required=True, help="one attempt id")
        p.add_argument("--evidence-dir", help="read result.json only from this mirror")
        p.add_argument("--batch-jobs", action="append", help="Batch job records (JSON)")
        p.add_argument("--fixture-manifest", action="append", help="a local fixture manifest.json")
        p.add_argument("--adapter-root", default=report.DEFAULT_ADAPTER_ROOT)

    classify_ = sub.add_parser("classify", help="rule 1 for attempts, from their own evidence")
    attempt_inputs(classify_, many=True)
    classify_.set_defaults(func_rules=cmd_classify)
    memory = sub.add_parser("project-memory", help="rule 2 for one attempt of an accumulating mode")
    attempt_inputs(memory, many=False)
    memory.add_argument("--target", action="append", required=True, metavar="NAME=N")
    memory.set_defaults(func_rules=cmd_project_memory)
    serial = sub.add_parser("project-serial", help="rule 3 for one attempt of a serial mode")
    attempt_inputs(serial, many=False)
    serial.add_argument("--target", action="append", required=True, metavar="NAME=N@DEADLINE_MS")
    serial.set_defaults(func_rules=cmd_project_serial)
    draw_ = sub.add_parser("draw", help="the seeded draw over explicit case ids")
    draw_.add_argument("--terms", required=True)
    draw_.add_argument("case_id", nargs="+")
    draw_.set_defaults(func_rules=cmd_draw)
    reserve_ = sub.add_parser("reserve", help="the dispatch reserve against both ceilings")
    reserve_.add_argument("--terms", required=True)
    reserve_.add_argument("--render", help="a whole submit --dry-run render")
    reserve_.add_argument("--propose", action="append", metavar="MACHINE=MAX_RUN_SECONDS")
    reserve_.add_argument("--spent-usd", help="spend to date, stated exactly")
    reserve_.add_argument(
        "--spent-jobs", action="append", help="settled Batch job records to price"
    )
    reserve_.add_argument("--outstanding", action="append", metavar="MACHINE=MAX_RUN_SECONDS")
    reserve_.add_argument("--attempts-used", type=int, required=True)
    reserve_.add_argument("--spot-rates", default=str(SPOT_RATES))
    reserve_.add_argument("--spot-rate", action="append", metavar="MACHINE=USD_PER_HOUR")
    reserve_.set_defaults(func_rules=cmd_reserve)


def cmd_rules(args: argparse.Namespace) -> int:
    result = args.func_rules(args)
    json.dump(
        {"inputs": _inputs(args), "result": result},
        sys.stdout,
        indent=2,
        sort_keys=True,
        default=str,
    )
    print()
    return 0
