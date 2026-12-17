"""Walk the attempts ledger plus each attempt's evidence and print one Markdown report.

Opens campaign.db read-only (mode=ro): report.py only ever reads the ledger, so
a stray write here is a bug this should fail loudly on, not tolerate.

Evidence lands directly under an attempt's `result_prefix` -- there is no leaf
to resolve -- and a row's evidence is refused unless the identity recorded in
`result.json` agrees with the row and with the prefix it was found under
(`verify.identity_errors`).

`state` is the ledger's attempt state; `exit`, `row_count`, timing, and RSS come
from the bound `result.json`. Routine reporting deliberately reads no raw
listing and no derived `verify.json`: raw products are retained for manual
investigation, not consumed by the campaign reporting path.

What a comparison is scoped to, and what it is not:

- **Per target bucket.** Listings of different corpora are not comparable, so
  attempts are sectioned by bucket and never pooled.
- **`purpose = 'measurement'` only.** A preparation, canary or diagnostic is not
  in the population -- but a preparation's duration IS recorded, and every
  measurement it stands behind carries that cost, because publishing a 60-second
  listing that needed 40 seconds of hinting states something false.
- **A `statistic: rate` case renders as a rate over its attempts and a sample
  size**, never a mean duration over the survivors, which would be a
  survivorship result dressed as a timing.

Usage:
    report.py --state campaign.db [--group g20260817-120000]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmark import adapters, contract
from benchmark import fixture_rows as fixture_counts
from benchmark import replay as replay_contract
from benchmark.ledger import (
    STATE_FILENAME,
    TERMINAL_STATES,
    attempt_rows,
    ledger,
    pending_rows,
    producer_summary,
    slot_owed_reason,
)
from benchmark.plan import FrozenWriteError
from benchmark.verify import (
    check_worker_record,
    expected_result_binding,
    has_result_marker,
    identity_errors,
    read_bytes_at,
    result_binding_errors,
)

COLUMNS = (
    "tool",
    "mode",
    "product",
    "fields",
    "concurrency",
    "case_id",
    "attempt",
    "machine_type",
    "vcpus",
    "memory_gb",
    "container_memory_gb",
    "declared_server_allocation",
    "declared_subject_allocation",
    "derived_host_headroom",
    "capacity_status",
    "purpose",
    "statistic",
    "state",
    "evidence_state",
    "replay_state",
    "replay_timing",
    "exit",
    "worker_exit",
    "row_count",
    # Operator-side information beside the attempt's count, never a verdict
    # (`attach_fixture_rows`); `-` where nothing derived it.
    "fixture_rows",
    "rows_minus_fixture",
    "wall_seconds",
    "prep_seconds",
    "max_rss_kb",
    # The fork-inherited floor under the figure beside it. Rendered rather than
    # left in the marker because the reset that shrinks it can fail on a kernel
    # or a procfs that refuses the write, and a contaminated RSS column that
    # says so is worth more than a clean-looking one that does not.
    "max_rss_floor_kb",
)
FINAL_REPORT_STATES = {"SUCCEEDED", "CANCELLED", "ACCEPTED"}
BOUND_EVIDENCE_STATES = {"RESULT_BOUND"}


def load_json_at(result_prefix: str, name: str) -> tuple[dict[str, object], bytes] | None:
    try:
        raw = read_bytes_at(result_prefix, name)
        value = json.loads(raw)
        return (value, raw) if isinstance(value, dict) else None
    except FrozenWriteError:  # a refused cache write is not an unavailable read
        raise
    except Exception:
        # Any read failure degrades to "unavailable" rather than crashing a
        # summary over one bad prefix.
        return None


def stratum_for(row: sqlite3.Row, adapter_root: str) -> tuple[str, str]:
    """`(product, fields)` from the capsule, which is where they are defined.

    Unresolvable -- a capsule that no longer declares the mode -- renders as "-"
    and drops the attempt out of every stratum: what cannot be classified must
    not be ranked. A row the capsule at ``tools/<tool>/`` did not produce (its
    tool slice names a retired implementation, or none on record) is
    unresolvable before any adapter is consulted, under any adapter root.
    """
    try:
        if contract.row_implementation(
            row["tool"], row["tool_slice_sha256"], row["case_id"], row["case_inputs"]
        ) != (f"tools/{row['tool']}/"):
            return "-", "-"
    except contract.LineageError:
        return "-", "-"
    try:
        manifest = adapters.mode_manifest(
            adapters.adapter_dir_for(row["tool"], adapter_root), row["tool"], row["mode"]
        )
    except adapters.AdapterError:
        return "-", "-"
    return manifest.product, ",".join(manifest.fields)


def _declared_replay_allocations(row: sqlite3.Row) -> tuple[str, str, str, str]:
    raw = row["replay"]
    if raw is None:
        return "-", "-", "-", "-"
    try:
        config = replay_contract.parse_document(str(raw))
        summary = replay_contract.allocation_summary(
            config,
            box_vcpus=int(row["vcpus"]),
            box_memory_gb=int(row["memory_gb"]),
            container_memory_gb=row["container_memory_gb"],
        )
        subject_memory = (
            "uncapped" if row["container_memory_gb"] is None else f"{row['container_memory_gb']}GiB"
        )
        host_memory = (
            "unreserved"
            if summary.host_memory_headroom_gb is None
            else f"{summary.host_memory_headroom_gb}GiB"
        )
        return (
            f"cpus={summary.server_cpuset};memory={config.allocation.replay_memory_gb}GiB",
            f"cpus={summary.subject_cpuset};memory={subject_memory}",
            f"vcpus={summary.host_vcpus};memory={host_memory}",
            config.capacity_status.upper(),
        )
    except (TypeError, ValueError, replay_contract.ReplayError):
        return "malformed", "malformed", "malformed", "malformed"


def row_for(row: sqlite3.Row, *, adapter_root: str) -> dict[str, Any]:
    product, fields = stratum_for(row, adapter_root)
    declared_server, declared_subject, host_headroom, capacity_status = (
        _declared_replay_allocations(row)
    )
    base: dict[str, Any] = {
        "tool": row["tool"],
        "mode": row["mode"],
        "product": product,
        "fields": fields,
        "concurrency": "-" if row["concurrency"] is None else row["concurrency"],
        "case_id": row["case_id"],
        "attempt": row["attempt"],
        "attempt_id": row["attempt_id"],
        "bucket": row["target_bucket"],
        "machine_type": row["machine_type"],
        "vcpus": row["vcpus"],
        "memory_gb": row["memory_gb"],
        "container_memory_gb": (
            "-" if row["container_memory_gb"] is None else row["container_memory_gb"]
        ),
        "declared_server_allocation": declared_server,
        "declared_subject_allocation": declared_subject,
        "derived_host_headroom": host_headroom,
        "capacity_status": capacity_status,
        "purpose": row["purpose"],
        "statistic": row["statistic"],
        "produced_by": row["produced_by"],
        "state": row["state"],
        "evidence_state": "UNAVAILABLE",
        "replay_state": "-",
        "replay_timing": "-",
        "replay_timing_detail": None,
        "exit": "-",
        "worker_exit": "-",
        "row_count": "-",
        "wall_seconds": "-",
        "prep_seconds": "-",
        "max_rss_kb": "-",
        "max_rss_floor_kb": "-",
        # Why the worker's record is not a clean one (`verify.check_worker_record`),
        # or None when it is. Without a bound result there is no record to accept.
        "worker_refusal": "no bound result.json",
    }
    if not has_result_marker(row["result_prefix"]):
        return {**base, "evidence_state": "MISSING_EVIDENCE"}
    loaded_result = load_json_at(row["result_prefix"], "result.json")
    if loaded_result is None:
        return {**base, "evidence_state": "RESULT_UNAVAILABLE"}
    result, result_raw = loaded_result
    if identity_errors(
        result,
        attempt_id=row["attempt_id"],
        case_id=row["case_id"],
        result_prefix=row["result_prefix"],
    ):
        return {**base, "evidence_state": "IDENTITY_MISMATCH"}
    if result_binding_errors(expected_result_binding(row), result, purpose=str(row["purpose"])):
        return {**base, "evidence_state": "RESULT_MISMATCH"}
    execution = result.get("execution")
    replay_evidence = result.get("replay_evidence")
    replay_state = "-"
    replay_timing = "-"
    replay_timing_detail: dict[str, object] | None = None
    if row["replay"] is not None:
        try:
            replay_config = replay_contract.parse_document(str(row["replay"]))
            replay_refusals = replay_contract.replay_refusals(
                replay_config,
                replay_evidence,
                purpose=str(row["purpose"]),
                bucket=str(row["target_bucket"]),
            )
            replay_timing_detail = replay_contract.replay_timing_assessment(
                replay_config, replay_evidence, bucket=str(row["target_bucket"])
            )
            replay_timing = str(replay_timing_detail["state"])
        except replay_contract.ReplayError:
            replay_refusals = ("recorded replay document is malformed",)
            replay_timing = "MALFORMED"
        replay_state = "REFUSED" if replay_refusals else "COMPLETE"
    measured = {
        **base,
        "replay_state": replay_state,
        "replay_timing": replay_timing,
        "replay_timing_detail": replay_timing_detail,
        "exit": result.get("exit_code", "-"),
        "worker_exit": result.get("worker_exit_code", "-"),
        "worker_refusal": check_worker_record(result, purpose=str(row["purpose"])),
        "row_count": result.get("row_count", "-"),
        "wall_seconds": result.get("wall_seconds", "-"),
        "max_rss_kb": result.get("max_rss_kb", "-"),
        # Only the execution block carries the floor: it is a fact about the
        # invocation, like the cgroup peak beside it, and never mirrored onto
        # the subject fields.
        "max_rss_floor_kb": (
            execution.get("max_rss_floor_kb", "-") if isinstance(execution, dict) else "-"
        ),
    }
    # The digest of the bytes bound here, so a later reader (the public export)
    # can check that it projects this very result and not a re-read that changed.
    return {
        **measured,
        "evidence_state": "RESULT_BOUND",
        "result_sha256": hashlib.sha256(result_raw).hexdigest(),
    }


def attach_preparations(rows: list[dict[str, Any]]) -> None:
    """Fill `prep_seconds` with the cost of the chain behind each attempt.

    A preparation is measured though never compared, so the total cost of a path
    that needs one is recoverable -- and the report says which attempts had one.
    """
    by_attempt = {row["attempt_id"]: row for row in rows}
    for row in rows:
        chain: list[str] = []
        current, outside = row["produced_by"], None
        while current is not None and current not in chain:
            if current not in by_attempt:
                # A preparation another group made, reused by this one: the rows
                # it would be summed from are not in this report, and a sum over
                # the links that are is a smaller number wearing a total's name.
                outside = current
                break
            chain.append(current)
            current = by_attempt[current]["produced_by"]
        if not chain and outside is None:
            continue
        durations = [by_attempt[a]["wall_seconds"] for a in chain]
        row["preparations"] = chain
        row["crosses_group"] = outside
        row["prep_seconds"] = (
            round(sum(durations), 6)
            if outside is None
            and all(isinstance(d, (int, float)) and not isinstance(d, bool) for d in durations)
            else "-"
        )


def report_rows(db_rows: list[sqlite3.Row], *, adapter_root: str) -> list[dict[str, Any]]:
    rows = [row_for(db_row, adapter_root=adapter_root) for db_row in db_rows]
    attach_preparations(rows)
    return rows


MEASUREMENT_REFUSED = "measurement_refused"


def counts_as_measurement(row: Mapping[str, Any]) -> bool:
    """Whether this report counts a row in its timings and rates.

    A replay timing must be calibrated and pass its delivered-treatment gate. A
    live-S3 row has no replay instrument, so it carries neither field.
    """
    if row["purpose"] != "measurement":
        return False
    if row["capacity_status"] in ("-", None):
        return row["replay_timing"] in ("-", None)
    return bool(
        row["capacity_status"] == "CALIBRATED"
        and row["replay_timing"] == replay_contract.TIMING_VALID
    )


def is_publishable_measurement(row: Mapping[str, Any]) -> bool:
    """The public gate, which the exporter and the validator both apply.

    Stricter than `counts_as_measurement`: the replay evidence must be COMPLETE,
    and a live-S3 row fails closed, because nothing in the model yet records
    that the attempt ran isolated and that its listing passed correctness
    verification. Absent is `-` in a report row and `null` in a public one.

    It is a gate on the instrument, not on the outcome, so it deliberately does
    not ask whether the attempt succeeded (`subject_succeeded`, over
    `verify.check_worker_record`): a failed attempt measured on a valid
    instrument is a failed measurement, published with its exit codes, not a
    refused one. The validator must also be able to recompute it from a public
    row, which carries no worker record.
    """
    return bool(
        counts_as_measurement(row)
        and row["capacity_status"] not in ("-", None)
        and row["replay_state"] == "COMPLETE"
    )


def is_timing(row: dict[str, Any]) -> bool:
    return bool(counts_as_measurement(row) and row["statistic"] == "timing")


def subject_succeeded(row: dict[str, Any]) -> bool:
    """Whether a settled listing produced one complete, accepted result.

    The worker's acceptance is `verify.check_worker_record`, the one definition
    the verifier, the rate check and `local-close` already apply, read when the
    row was bound; the subject must also have exited 0.
    """
    return bool(
        row["state"] == "SUCCEEDED"
        and row["evidence_state"] == "RESULT_BOUND"
        and row["exit"] == 0
        and row["worker_refusal"] is None
        and row["replay_state"] in {"-", "COMPLETE"}
        and not isinstance(row["row_count"], bool)
        and isinstance(row["row_count"], int)
    )


def rate_lines(rows: list[dict[str, Any]]) -> list[str]:
    """One line per rate case: successes over settled attempts, and the size.

    Never a mean duration over the survivors -- for these cases the failures are
    the measurement, so a mean over what happened to succeed would be a
    survivorship result dressed as a timing.
    """
    cases: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        # An unclassified row (another implementation's, or an undeclared mode)
        # is no more a rate data point than it is a timing.
        if row.get("product") == "-":
            continue
        if counts_as_measurement(row) and row["statistic"] == "rate":
            cases.setdefault(row["case_id"], []).append(row)
    lines = []
    for case_id, attempts in sorted(cases.items()):
        settled = [a for a in attempts if a["state"] in TERMINAL_STATES]
        successes = sum(subject_succeeded(attempt) for attempt in settled)
        rate = f"{successes / len(settled):.4f}" if settled else "-"
        first = attempts[0]
        lines.append(
            f"- `{case_id}` ({first['tool']} {first['mode']}): {successes}/{len(settled)} "
            f"succeeded, rate {rate} over {len(attempts)} attempt(s)"
        )
    return lines


def preparation_lines(rows: list[dict[str, Any]]) -> list[str]:
    lines = []
    for row in rows:
        if not row.get("preparations") and row.get("crosses_group") is None:
            continue
        behind = ", ".join(row["preparations"]) or "no attempt in this report"
        line = f"- `{row['attempt_id']}` ran behind {behind} "
        if row.get("crosses_group") is not None:
            line += (
                f"and `{row['crosses_group']}`, which is outside this report — the chain "
                "crosses a group boundary, so its preparation cost is unknown"
            )
        else:
            line += f"({row['prep_seconds']}s of preparation)"
        lines.append(line)
    return lines


def replay_timing_lines(rows: list[dict[str, Any]]) -> list[str]:
    """Render the delivered treatment; the state alone is not an audit trail."""
    lines: list[str] = []
    for row in rows:
        detail = row.get("replay_timing_detail")
        if not isinstance(detail, dict):
            continue
        shapes = detail.get("shapes")
        rendered_shapes: list[str] = []
        if isinstance(shapes, dict):
            for name, raw in sorted(shapes.items()):
                if not isinstance(raw, dict):
                    continue
                rendered_shapes.append(
                    f"{name}: n={float(raw['requests']):g}, "
                    f"request-mean={float(raw['request_mean_ms']):.3f}ms/"
                    f"{float(raw['requested_ms']):g}ms, "
                    f"overrun={100 * float(raw['overrun_fraction']):.3f}%"
                )
        resource = detail.get("resource")
        rendered_resource = "resource evidence not applicable"
        if isinstance(resource, dict):
            rendered_resource = (
                f"replay CPU >=90% in {resource['high_cpu_samples']}/{resource['samples']} samples"
            )
        observations = "; ".join((*rendered_shapes, rendered_resource))
        reasons = detail.get("reasons")
        if isinstance(reasons, list) and reasons:
            observations += "; " + "; ".join(map(str, reasons))
        lines.append(f"- `{row['attempt_id']}`: **{detail['state']}** — {observations}")
    return lines


def slot_note(con: sqlite3.Connection, slot: sqlite3.Row) -> str:
    """One blocked slot, and whether anything can still pay it.

    A slot no attempt in its group can ever satisfy is a measurement quietly
    absent -- the failure a slot exists to make visible -- so it is reported as
    owed rather than as merely waiting.
    """
    owed = slot["awaiting"] or producer_summary(str(slot["producer"]))
    note = f"{slot['slot']} ({slot['tool']}) awaiting {owed}"
    reason = slot_owed_reason(con, slot)
    if reason is None:
        return note
    return f"{note} -- UNSATISFIABLE, nothing in this group can pay it: {reason}"


FIXTURE_ROWS_LEGEND = (
    "`fixture_rows` is the number of objects the attempt's staged SeekParquet fixture "
    "serves, read when this report ran from the manifest its `fixture_sha256` names, and "
    "`rows_minus_fixture` is the attempt's `row_count` minus it. It is information, not a "
    "verdict: a mode that omits directory markers or adds common prefixes differs "
    "legitimately, and agreement is not content verification."
)


def attach_fixture_rows(
    rows: list[dict[str, Any]],
    db_rows: list[sqlite3.Row],
    fixtures: fixture_counts.FixtureRowCache,
) -> None:
    """Fill `fixture_rows` and `rows_minus_fixture` for every replay attempt.

    Read from the fixture each attempt's replay document names, once per fixture,
    and shown beside `row_count` without changing any classification. A fixture
    the report cannot read (no cloud access, an image-bundled fixture) shows as
    `unavailable`, and the fixture section says why.
    """
    for row, db_row in zip(rows, db_rows, strict=True):
        fixture = fixtures.for_replay(db_row["replay"])
        if fixture is None:
            row["fixture_rows"] = row["rows_minus_fixture"] = "-"
            continue
        row["fixture_rows"] = "unavailable" if fixture.rows is None else fixture.rows
        delta = fixture_counts.difference(row["row_count"], fixture)
        row["rows_minus_fixture"] = "-" if delta is None else f"{delta:+d}"


def fixture_lines(
    fixtures: Mapping[tuple[str, str | None], fixture_counts.FixtureRows],
) -> list[str]:
    """One line per fixture this report read: its count and what was checked."""
    lines = []
    for (digest, _uri), fixture in sorted(fixtures.items(), key=lambda item: item[0][0]):
        count = "unavailable" if fixture.rows is None else f"{fixture.rows:,} rows"
        lines.append(f"- fixture `{digest[:12]}`: {count} — {fixture.note}")
    return lines


def render_markdown(
    rows: list[dict[str, Any]],
    *,
    blocked: list[str],
    fixtures: Mapping[tuple[str, str | None], fixture_counts.FixtureRows] | None = None,
) -> str:
    header = "| " + " | ".join(COLUMNS) + " |"
    separator = "| " + " | ".join("---" for _ in COLUMNS) + " |"
    lines = [f"# Campaign report ({datetime.now(UTC).isoformat()})", ""]
    for slot in blocked:
        lines.append(f"> **Blocked slot**: {slot} -- this group is incomplete.")
    if blocked:
        lines.append("")
    for bucket in sorted({str(row["bucket"]) for row in rows}):
        members = [row for row in rows if row["bucket"] == bucket]
        lines.extend([f"## {bucket}", "", header, separator])
        lines.extend(
            "| " + " | ".join(str(row.get(c, "-")) for c in COLUMNS) + " |" for row in members
        )
        for title, section in (
            ("Rate cases", rate_lines(members)),
            ("Preparations", preparation_lines(members)),
            ("Replay timing treatment", replay_timing_lines(members)),
        ):
            if section:
                lines.extend(["", f"### {title}", "", *section])
        lines.append("")
    if fixtures:
        lines.extend(["## Fixture row counts", "", FIXTURE_ROWS_LEGEND, ""])
        lines.extend([*fixture_lines(fixtures), ""])
    lines.append(summary_line(rows))
    return "\n".join(lines)


def summary_line(rows: list[dict[str, Any]]) -> str:
    successful_timings = sum(
        1
        for row in rows
        if row.get("product") != "-"  # unclassified: counted as an attempt, never a timing
        and is_timing(row)
        and subject_succeeded(row)
        and not isinstance(row["wall_seconds"], bool)
        and isinstance(row["wall_seconds"], (int, float))
        and math.isfinite(row["wall_seconds"])
    )
    return (
        f"**{len(rows)} attempt(s)** -- {successful_timings} successful timing(s); "
        "row counts are reported from result.json; no content comparison"
    )


def report_exit_code(rows: list[dict[str, Any]], *, blocked: list[str]) -> int:
    """Gate finality separately from the operational outcomes being reported."""
    if not rows or blocked:
        return 1
    if any(row["state"] not in TERMINAL_STATES for row in rows):
        return 1
    if any(row["state"] not in FINAL_REPORT_STATES for row in rows):
        return 1
    if any(
        row["state"] == "SUCCEEDED" and row["evidence_state"] not in BOUND_EVIDENCE_STATES
        for row in rows
    ):
        return 1
    if any(
        row["state"] == "SUCCEEDED"
        and (row["worker_refusal"] is not None or row["replay_state"] not in {"-", "COMPLETE"})
        for row in rows
    ):
        return 1
    if any(
        row["state"] == "SUCCEEDED"
        and row["purpose"] == "measurement"
        and row["capacity_status"] != "-"
        and not counts_as_measurement(row)
        for row in rows
    ):
        return 1
    if any(
        row["state"] == "SUCCEEDED"
        and row["purpose"] != "preparation"
        and row["statistic"] != "rate"
        and not subject_succeeded(row)
        for row in rows
    ):
        return 1
    return 0


# Anchored to the repository, not the working directory. A relative default
# resolves against wherever the operator happened to stand, and a missing
# adapter directory then leaves every attempt unclassified -- which is
# indistinguishable from a capsule that dropped the mode.
DEFAULT_ADAPTER_ROOT = str(Path(__file__).resolve().parents[3] / "tools")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Print a Markdown summary of a campaign's attempts."
    )
    parser.add_argument("--state", default=STATE_FILENAME, help="campaign.db path (sqlite3).")
    parser.add_argument("--group", help="Report one group; omitted reports the whole file.")
    parser.add_argument("--adapter-root", default=DEFAULT_ADAPTER_ROOT)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not Path(args.adapter_root).is_dir():
        print(
            f"report: adapter root {args.adapter_root} is not a directory; refusing to "
            "report every attempt as unclassified",
            file=sys.stderr,
        )
        return 1

    fixtures = fixture_counts.FixtureRowCache()
    with ledger(args.state, readonly=True) as con:
        db_rows = attempt_rows(con, group_id=args.group)
        rows = report_rows(db_rows, adapter_root=args.adapter_root)
        attach_fixture_rows(rows, db_rows, fixtures)
        blocked = [
            slot_note(con, slot)
            for slot in pending_rows(con, group_id=args.group)
            if slot["state"] == "BLOCKED"
        ]

    print(render_markdown(rows, blocked=blocked, fixtures=fixtures.derived()))
    return report_exit_code(rows, blocked=blocked)


if __name__ == "__main__":
    sys.exit(main())
