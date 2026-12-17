"""Compare a live stage's retained listings, key by key, with its opening reference.

`verify` compares only `purpose = measurement` attempts of one group, and a
live stage's cells are diagnostics submitted one group at a time
(`docs/methodology.md`, "The live stage, gated on listing - 2026-12-17"). This
offline step names its attempts instead: one reference and the attempts to
compare with it. Each side is bound and normalized exactly as `verify` does it
(`verify.prepare_subject`: the result marker, its identity, a clean subject and
worker record, the capsule's own normalizer over the retained product), and
compared by `verify.compare`: keys missing or extra, duplicate keys on either
side, then size, ETag, mtime and storage class wherever both sides emit a
value. Nothing is written back to the result store; the printed JSON is the
record.

Agreement is between two tools' listings of a bucket the study does not
control, not ground truth: a difference may be the bucket changing between
the two listings, either tool, or a normalizer.

Usage:
    python -m benchmark.live_compare --state campaign.db \\
        --reference <attempt id> --subject <attempt id> [--subject ...]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from benchmark import verify
from benchmark.contract import EXIT_NORMALIZE_FAILED
from benchmark.ledger import STATE_FILENAME, ledger


def _subject(con: sqlite3.Connection, attempt_id: str) -> verify.Subject:
    row = con.execute("SELECT * FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchone()
    if row is None:
        raise ValueError(f"{attempt_id}: no such attempt in the ledger")
    return verify.Subject.from_row(row)


def _refusal(subject: verify.Subject, reference: verify.Subject | None) -> str | None:
    if subject.replay is not None:
        return "a replay attempt; this compares live listings only"
    if subject.state != "SUCCEEDED":
        return f"state {subject.state}"
    if reference is not None and (subject.target_bucket, subject.target_prefix) != (
        reference.target_bucket,
        reference.target_prefix,
    ):
        return "another bucket or prefix than the reference's"
    return None


def _rows(path: Path) -> int:
    with path.open("rb") as rows:
        return sum(1 for _ in rows)


def _summary(diff: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for label in ("missing", "extra", "duplicates", "reference_duplicates"):
        out[label] = {"count": len(diff[label]), "sample": diff[label][: verify.SAMPLE_LIMIT]}
    fields = sorted({m["field"] for m in diff["mismatches"]})
    out["mismatches"] = {
        field: {
            "count": sum(m["field"] == field for m in diff["mismatches"]),
            "sample": [m for m in diff["mismatches"] if m["field"] == field][: verify.SAMPLE_LIMIT],
        }
        for field in fields
    }
    return out


def compare_attempts(
    con: sqlite3.Connection,
    reference_id: str,
    subject_ids: Sequence[str],
    *,
    adapter_root: str,
    work_dir: Path,
) -> tuple[int, dict[str, Any]]:
    """Returns (exit code, report); the code is `verify`'s, worst-wins."""
    if len({reference_id, *subject_ids}) != 1 + len(subject_ids):
        raise ValueError("each attempt may be named once, the reference included")
    reference = _subject(con, reference_id)
    gaps: list[dict[str, object]] = []
    comparisons: list[dict[str, Any]] = []
    refused = _refusal(reference, None)
    prepared_reference, gap = (
        (None, verify._gap(reference, "absent", refused))
        if refused
        else verify.prepare_subject(reference, adapter_root=adapter_root, work_dir=work_dir)
    )
    if gap is not None:
        gaps.append(gap)
    for subject_id in subject_ids:
        subject = _subject(con, subject_id)
        refused = _refusal(subject, reference)
        if refused:
            gaps.append(verify._gap(subject, "absent", refused))
            continue
        prepared, gap = verify.prepare_subject(
            subject, adapter_root=adapter_root, work_dir=work_dir
        )
        if gap is not None:
            gaps.append(gap)
        if prepared is None or prepared_reference is None:
            continue
        try:
            diff = verify.compare(prepared_reference, prepared)
        except verify.MalformedInputError as exc:
            gaps.append(verify._gap(subject, "malformed", str(exc)))
            continue
        comparisons.append(
            {
                "attempt_id": subject.attempt_id,
                "tool": subject.tool,
                "mode": subject.mode,
                "result_sha256": prepared.result_sha256,
                "rows": _rows(prepared.tsv),
                "verdict": verify.verdict_for(diff),
                **_summary(diff),
            }
        )
    verdict = "INCOMPLETE" if gaps else verify.worst_verdict(c["verdict"] for c in comparisons)
    report = {
        "reference": {
            "attempt_id": reference.attempt_id,
            "tool": reference.tool,
            "mode": reference.mode,
            "result_sha256": None
            if prepared_reference is None
            else prepared_reference.result_sha256,
            "rows": None if prepared_reference is None else _rows(prepared_reference.tsv),
        },
        "target_bucket": reference.target_bucket,
        "target_prefix": reference.target_prefix,
        "comparisons": comparisons,
        "gaps": gaps,
        "verdict": verdict,
        "caveat": "agreement between two listings of a bucket the study does not control",
    }
    return verify.GROUP_EXIT_CODES[verdict], report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare a live stage's retained listings with its opening reference."
    )
    parser.add_argument("--state", default=STATE_FILENAME, help="campaign.db path (sqlite3)")
    parser.add_argument("--reference", required=True, help="the opening reference's attempt id")
    parser.add_argument("--subject", action="append", required=True, help="an attempt id")
    parser.add_argument("--adapter-root", default=verify.DEFAULT_ADAPTER_ROOT)
    args = parser.parse_args(argv)
    if not Path(args.adapter_root).is_dir():
        print(f"live_compare: no adapter root at {args.adapter_root}", file=sys.stderr)
        return EXIT_NORMALIZE_FAILED
    with ledger(args.state, readonly=True) as con, tempfile.TemporaryDirectory() as tmp:
        code, report = compare_attempts(
            con, args.reference, args.subject, adapter_root=args.adapter_root, work_dir=Path(tmp)
        )
    print(json.dumps(report, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
