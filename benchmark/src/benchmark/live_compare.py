"""Compare a live stage's retained listings, key by key, with its opening reference.

`verify` compares only `purpose = measurement` attempts of one group, and a
live stage's cells are diagnostics submitted one group at a time
(`docs/methodology.md`, "The live stage, gated on listing - 2026-12-17"). This
offline step names its attempts instead. Each side is accepted only if its
marker binds to its ledger row as `report` requires (`verify.result_binding_errors`
on the same bytes), its subject and worker are clean, it retained its product,
and the normalized rows number the recorded row count; it is then normalized
by its capsule and compared by `verify.compare`: keys on one side only,
duplicate keys, and size, ETag, mtime and storage class where both emit one.

A listing holding U+FEFF is refused: DuckDB drops a byte-order mark at the
start of a file, so a key that begins with one could compare equal to a key
without it.

The printed report is meant for a public receipt and has a closed shape:
attempt ids, tools, counts, digests and fixed gap tokens; no key, path, prefix
or error text. `--detail` writes samples and gap detail to a private file,
outside the repository.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sqlite3
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from benchmark import verify
from benchmark.contract import EXIT_NORMALIZE_FAILED, sha256_of
from benchmark.ledger import STATE_FILENAME, ledger

EXIT_USAGE = 64
BOM = b"\xef\xbb\xbf"
REPOSITORY = Path(__file__).resolve().parents[3]
# verify's gap reasons, as this report's closed tokens.
VERIFY_GAPS = {
    "missing-evidence": "no-marker",
    "identity": "binding-mismatch",
    "failed-subject": "failed-subject",
    "failed-worker": "failed-worker",
    "normalize": "normalize-failed",
}


class Gap(Exception):
    def __init__(self, token: str, detail: str = "") -> None:
        super().__init__(token)
        self.token, self.detail = token, detail


def _holds_bom(path: Path) -> bool:
    opener = gzip.open if path.name.endswith(".gz") else open
    tail = b""
    with opener(path, "rb") as stream:
        while chunk := stream.read(1 << 20):
            if BOM in tail + chunk:
                return True
            tail = chunk[-2:]
    return False


def _rows(path: Path) -> int:
    with path.open("rb") as rows:
        return sum(1 for _ in rows)


def _prepare(
    subject: verify.Subject, reference: verify.Subject, *, adapter_root: str, work_dir: Path
) -> verify.Prepared:
    if subject.replay is not None:
        raise Gap("replay-attempt")
    if subject.state != "SUCCEEDED":
        raise Gap("not-settled", subject.state)
    if (subject.target_bucket, subject.target_prefix) != (
        reference.target_bucket,
        reference.target_prefix,
    ):
        raise Gap("other-target")
    try:
        if not verify.has_result_marker(subject.result_prefix):
            raise Gap("no-marker")
        raw = verify.read_bytes_at(subject.result_prefix, "result.json")
        result = json.loads(raw)
    except Gap:
        raise
    except Exception as exc:
        raise Gap("marker-unreadable", repr(exc)) from exc
    if not isinstance(result, dict):
        raise Gap("marker-unreadable", "not an object")
    if verify.check_failed_subject(result):
        raise Gap("failed-subject", str(verify.check_failed_subject(result)))
    errors = verify.result_binding_errors(subject.result_binding, result, purpose=subject.purpose)
    if errors:
        raise Gap("binding-mismatch", ", ".join(errors))
    product = result.get("product")
    if (
        result.get("product_retained") is not True
        or not isinstance(product, dict)
        or not isinstance(product.get("name"), str)
    ):
        raise Gap("product-not-retained")
    try:
        prepared, gap = verify.prepare_subject(
            subject, adapter_root=adapter_root, work_dir=work_dir
        )
    except Exception as exc:
        raise Gap("evidence-unreadable", repr(exc)) from exc
    if gap is not None or prepared is None:
        detail = "" if gap is None else str(gap["detail"])
        reason = "" if gap is None else str(gap["reason"])
        raise Gap(VERIFY_GAPS.get(reason, "evidence-unreadable"), detail)
    if prepared.result_sha256 != hashlib.sha256(raw).hexdigest():
        raise Gap("binding-mismatch", "result.json changed between reads")
    local = (
        work_dir / subject.attempt_id
        if subject.result_prefix.startswith("gs://")
        else Path(subject.result_prefix)
    )
    try:
        bom = _holds_bom(prepared.tsv) or _holds_bom(local / product["name"])
    except Exception as exc:
        raise Gap("evidence-unreadable", repr(exc)) from exc
    if bom:
        raise Gap("bom-in-listing")
    if _rows(prepared.tsv) != result.get("row_count"):
        raise Gap("row-count-mismatch", f"{_rows(prepared.tsv)} != {result.get('row_count')}")
    return prepared


def compare_attempts(
    con: sqlite3.Connection,
    reference_id: str,
    subject_ids: Sequence[str],
    *,
    adapter_root: str,
    work_dir: Path,
) -> tuple[int, dict[str, Any], dict[str, Any]]:
    """Returns (exit code, public report, private detail); the code is `verify`'s."""
    if len({reference_id, *subject_ids}) != 1 + len(subject_ids):
        raise ValueError("each attempt may be named once, the reference included")
    subjects = []
    for attempt_id in (reference_id, *subject_ids):
        row = con.execute("SELECT * FROM attempts WHERE attempt_id = ?", (attempt_id,)).fetchone()
        if row is None:
            raise ValueError(f"{attempt_id}: no such attempt in the ledger")
        subjects.append(verify.Subject.from_row(row))
    gaps: list[dict[str, str]] = []
    detail: dict[str, Any] = {"gaps": [], "samples": {}}
    prepared: dict[str, verify.Prepared] = {}
    for subject in subjects:
        try:
            prepared[subject.attempt_id] = _prepare(
                subject, subjects[0], adapter_root=adapter_root, work_dir=work_dir
            )
        except Gap as gap:
            gaps.append({"attempt_id": subject.attempt_id, "gap": gap.token})
            detail["gaps"].append({"attempt_id": subject.attempt_id, "detail": gap.detail})
    reference = prepared.get(reference_id)
    comparisons: list[dict[str, Any]] = []
    for subject in subjects[1:]:
        actual = prepared.get(subject.attempt_id)
        if reference is None or actual is None:
            continue
        try:
            diff = verify.compare(reference, actual)
        except verify.MalformedInputError as exc:
            gaps.append({"attempt_id": subject.attempt_id, "gap": "malformed-rows"})
            detail["gaps"].append({"attempt_id": subject.attempt_id, "detail": str(exc)})
            continue
        comparisons.append(
            {
                "attempt_id": subject.attempt_id,
                "tool": subject.tool,
                "verdict": verify.verdict_for(diff),
                "rows": _rows(actual.tsv),
                "only_reference": len(diff["missing"]),
                "only_subject": len(diff["extra"]),
                "duplicate_keys": len(diff["duplicates"]),
                "reference_duplicate_keys": len(diff["reference_duplicates"]),
                "mismatches": {
                    field: sum(m["field"] == field for m in diff["mismatches"])
                    for field in verify.MISMATCH_FIELDS
                },
                "fields_compared": sorted(set(reference.fields) & set(actual.fields)),
                "result_sha256": actual.result_sha256,
                "rows_sha256": sha256_of(actual.tsv),
            }
        )
        detail["samples"][subject.attempt_id] = {
            kind: diff[kind][: verify.SAMPLE_LIMIT]
            for kind in ("missing", "extra", "duplicates", "reference_duplicates", "mismatches")
        }
    verdict = "INCOMPLETE" if gaps else verify.worst_verdict(c["verdict"] for c in comparisons)
    report = {
        "reference": {
            "attempt_id": reference_id,
            "tool": subjects[0].tool,
            "rows": None if reference is None else _rows(reference.tsv),
            "result_sha256": None if reference is None else reference.result_sha256,
            "rows_sha256": None if reference is None else sha256_of(reference.tsv),
        },
        "comparisons": comparisons,
        "gaps": gaps,
        "verdict": verdict,
    }
    return verify.GROUP_EXIT_CODES[verdict], report, detail


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare a live stage's retained listings with its opening reference."
    )
    parser.add_argument("--state", default=STATE_FILENAME, help="campaign.db path (sqlite3)")
    parser.add_argument("--reference", required=True, help="the opening reference's attempt id")
    parser.add_argument("--subject", action="append", required=True, help="an attempt id")
    parser.add_argument("--detail", type=Path, help="private file for samples and gap detail")
    parser.add_argument("--adapter-root", default=verify.DEFAULT_ADAPTER_ROOT)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else 0
    if args.detail is not None and args.detail.resolve().is_relative_to(REPOSITORY):
        print("live_compare: --detail must be outside the repository", file=sys.stderr)
        return EXIT_USAGE
    if not Path(args.adapter_root).is_dir():
        print(f"live_compare: no adapter root at {args.adapter_root}", file=sys.stderr)
        return EXIT_NORMALIZE_FAILED
    try:
        with ledger(args.state, readonly=True) as con, tempfile.TemporaryDirectory() as tmp:
            code, report, detail = compare_attempts(
                con,
                args.reference,
                args.subject,
                adapter_root=args.adapter_root,
                work_dir=Path(tmp),
            )
    except Exception as exc:  # never an exit code that reads as a comparison outcome
        print(f"live_compare: {exc!r}", file=sys.stderr)
        return EXIT_USAGE
    if args.detail is not None:
        args.detail.write_text(json.dumps(detail, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
