from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from benchmark import live_compare
from benchmark.contract import EXIT_FAIL, EXIT_INCOMPLETE_GROUP, EXIT_PASS
from tests.test_verify import LISTING, adapter_root, fixture_ledger, record, write_evidence


def stage(
    tmp_path: Path, *listings: tuple[str, ...], purpose: str = "diagnostic"
) -> tuple[sqlite3.Connection, list[str], str]:
    """One reference and the subjects after it, each in a group of its own,
    as a live stage submits them."""
    con = fixture_ledger(tmp_path)
    ids = []
    for n, listing in enumerate(listings):
        attempt = record(
            con, tmp_path, tool=f"t{n}", digest=f"{n:04d}", purpose=purpose, group_id=f"g{n}"
        )
        write_evidence(attempt, listing=listing, compress=True)
        ids.append(attempt.attempt_id)
    return con, ids, adapter_root(tmp_path, *(f"t{n}" for n in range(len(listings))))


def run(
    tmp_path: Path, con: sqlite3.Connection, ids: list[str], root: str
) -> tuple[int, dict[str, Any]]:
    return live_compare.compare_attempts(
        con,
        ids[0],
        ids[1:],
        adapter_root=root,
        work_dir=tmp_path / "work",
    )


def test_diagnostic_listings_in_separate_groups_agree(tmp_path: Path) -> None:
    con, ids, root = stage(tmp_path, LISTING, LISTING, LISTING)
    code, report = run(tmp_path, con, ids, root)
    assert (code, report["verdict"], report["gaps"]) == (EXIT_PASS, "PASS", [])
    assert [c["rows"] for c in report["comparisons"]] == [2, 2]


def test_missing_extra_duplicate_and_size_are_reported(tmp_path: Path) -> None:
    subject = ("a/one 1", "a/one 1", "a/three 3", "a/two 5")
    con, ids, root = stage(tmp_path, LISTING, subject)
    code, report = run(tmp_path, con, ids, root)
    (comparison,) = report["comparisons"]
    assert (code, comparison["verdict"]) == (EXIT_FAIL, "FAIL")
    assert comparison["extra"] == {"count": 1, "sample": ["a/three"]}
    assert comparison["duplicates"] == {"count": 1, "sample": ["a/one"]}
    assert comparison["missing"]["count"] == 0
    assert comparison["mismatches"]["size"]["count"] == 1
    assert comparison["mismatches"]["etag"]["count"] == 1


def test_an_unsettled_or_failed_side_is_a_gap_not_a_verdict(tmp_path: Path) -> None:
    con = fixture_ledger(tmp_path)
    ref = record(con, tmp_path, tool="t0", digest="0000", purpose="diagnostic", group_id="g0")
    write_evidence(ref)
    bad = record(con, tmp_path, tool="t1", digest="0001", purpose="diagnostic", group_id="g1")
    write_evidence(bad, exit_code=1)
    late = record(con, tmp_path, tool="t2", digest="0002", purpose="diagnostic", state="RUNNING")
    root = adapter_root(tmp_path, "t0", "t1", "t2")
    code, report = run(tmp_path, con, [ref.attempt_id, bad.attempt_id, late.attempt_id], root)
    assert (code, report["verdict"], report["comparisons"]) == (
        EXIT_INCOMPLETE_GROUP,
        "INCOMPLETE",
        [],
    )
    assert [g["reason"] for g in report["gaps"]] == ["failed-subject", "absent"]


def test_another_bucket_and_a_repeated_name_are_refused(tmp_path: Path) -> None:
    con = fixture_ledger(tmp_path)
    ref = record(con, tmp_path, tool="t0", digest="0000", purpose="diagnostic")
    other = record(
        con, tmp_path, tool="t1", digest="0001", purpose="diagnostic", bucket="bucket-two"
    )
    for attempt in (ref, other):
        write_evidence(attempt)
    root = adapter_root(tmp_path, "t0", "t1")
    code, report = run(tmp_path, con, [ref.attempt_id, other.attempt_id], root)
    assert code == EXIT_INCOMPLETE_GROUP
    assert "bucket" in str(report["gaps"])
    with pytest.raises(ValueError, match="named once"):
        run(tmp_path, con, [ref.attempt_id, ref.attempt_id], root)
