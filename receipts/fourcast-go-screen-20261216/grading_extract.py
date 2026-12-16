"""Write the grading extract for one campaign group from local copies of its result.json files.

The receipt draft (`benchmark.receipt`) freezes states, exits, counts and walls
but not the derived replay timing grade or its inputs. This script derives them
with the harness's own code: `benchmark.report.report_rows` over the ledger's
attempt rows (evidence state, replay state, timing grade and its per-shape and
resource inputs, exits, row count, wall, peak RSS) and
`benchmark.replay.list_index_summary` (the listing-index outcome), and the
server's HTTP counters through `benchmark.replay._meter_delta`. The only
substitution is where `result.json` is read from: the local copy named
`<attempt_id>.result.json` instead of the attempt's result prefix. Each copy's
sha256 is recorded so it can be checked against the receipt's `result_sha256`.

Usage (from the repository root):

    uv run python receipts/fourcast-go-screen-20261216/grading_extract.py \\
        --state <ledger.db> --group fc-screen --results <dir of result.json copies> \\
        --output receipts/fourcast-go-screen-20261216/grading.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from benchmark import replay, report
from benchmark.ledger import attempt_rows, ledger

ERROR_METER = "swath.replay.http.errors"
"""The Go server's 5xx counter: one untagged meter, no status class."""
REQUEST_METER = "swath.replay.http.requests"
STATUS_METER = "swath.replay.protocol.http.requests"
"""A different meter: every answered request, tagged by protocol and status_class."""


def _local_result(results: Path, attempt_id: str) -> Path:
    return results / f"{attempt_id}.result.json"


def _tag_sets(observation: object, name: str) -> set[str]:
    """The tag sets one counter carries in a scrape; values are read by the harness."""
    metrics = observation.get("metrics") if isinstance(observation, Mapping) else None
    meters = metrics.get("meters") if isinstance(metrics, Mapping) else None
    if not isinstance(meters, list):
        return set()
    return {
        json.dumps(meter.get("tags") or {}, sort_keys=True)
        for meter in meters
        if isinstance(meter, Mapping)
        and meter.get("name") == name
        and meter.get("type") == "counter"
    }


def _counter_deltas(evidence: Mapping[str, Any], name: str) -> list[dict[str, Any]]:
    """Every tag set of one counter, as after minus before over the subject run.

    Each delta comes from the harness's own accessor (`replay._meter_delta`),
    the one the timing gate reads; a tag set first published during the run
    counts from zero, and a malformed or duplicated meter reads as None.
    """
    before, after = evidence.get("before"), evidence.get("after")
    tag_sets = sorted(_tag_sets(before, name) | _tag_sets(after, name))
    return [
        {
            "tags": json.loads(tags),
            "delta": replay._meter_delta(
                before,
                after,
                name=name,
                kind="counter",
                tags=json.loads(tags),
                field="count",
                absent_is_zero=True,
            ),
        }
        for tags in tag_sets
    ]


def extract(state: str, group: str, results: Path) -> dict[str, Any]:
    def has_marker(prefix: str) -> bool:
        return any(
            _local_result(results, row["attempt_id"]).is_file()
            for row in db_rows
            if row["result_prefix"] == prefix
        )

    def load_at(prefix: str, name: str) -> tuple[dict[str, object], bytes] | None:
        assert name == "result.json"
        for row in db_rows:
            path = _local_result(results, row["attempt_id"])
            if row["result_prefix"] == prefix and path.is_file():
                raw = path.read_bytes()
                return json.loads(raw), raw
        return None

    # The one substitution: read result.json from the local copies.
    setattr(report, "has_result_marker", has_marker)  # noqa: B010
    setattr(report, "load_json_at", load_at)  # noqa: B010
    adapter_root = str(Path(__file__).resolve().parents[2] / "tools")
    with ledger(state, readonly=True) as con:
        db_rows = attempt_rows(con, group_id=group)
        rows = report.report_rows(db_rows, adapter_root=adapter_root)
    attempts = []
    for db_row, row in zip(db_rows, rows, strict=True):
        path = _local_result(results, db_row["attempt_id"])
        entry: dict[str, Any] = {
            "attempt_id": row["attempt_id"],
            "tool": row["tool"],
            "mode": row["mode"],
            "state": row["state"],
            "evidence_state": row["evidence_state"],
            "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest()
            if path.is_file()
            else None,
            "replay_state": row["replay_state"],
            "replay_timing": row["replay_timing"],
            "replay_timing_detail": row["replay_timing_detail"],
            "exit": row["exit"],
            "worker_exit": row["worker_exit"],
            "row_count": row["row_count"],
            "wall_seconds": row["wall_seconds"],
            "max_rss_kb": row["max_rss_kb"],
            "http_requests": None,
            "http_errors": None,
            "http_status_classes": None,
            "list_index": None,
        }
        if path.is_file() and db_row["replay"] is not None:
            result = json.loads(path.read_bytes())
            evidence = result.get("replay_evidence")
            config = replay.parse_document(str(db_row["replay"]))
            if isinstance(evidence, Mapping):
                entry["http_requests"] = _counter_deltas(evidence, REQUEST_METER)
                entry["http_errors"] = _counter_deltas(evidence, ERROR_METER)
                entry["http_status_classes"] = _counter_deltas(evidence, STATUS_METER)
                summary = replay.list_index_summary(config, evidence)
                entry["list_index"] = (
                    None
                    if summary is None
                    else {key: summary.get(key) for key in ("outcome", "requested", "build")}
                )
        attempts.append(entry)
    return {
        "kind": "campaign-grading-extract",
        "group_id": group,
        "timing_gate_version": replay.TIMING_GATE_VERSION,
        "attempts": attempts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state", required=True)
    parser.add_argument("--group", required=True)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    document = extract(args.state, args.group, args.results)
    args.output.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
