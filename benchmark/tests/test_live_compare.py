from __future__ import annotations

import gzip
import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from benchmark import live_compare
from benchmark.contract import EXIT_FAIL, EXIT_INCOMPLETE_GROUP, EXIT_PASS, sha256_of
from tests.test_verify import LISTING, adapter_root, fixture_ledger, record, write_evidence

REAL_TOOLS = str(Path(__file__).resolve().parents[2] / "tools")


def stage(tmp_path: Path, *listings: tuple[str, ...]) -> tuple[sqlite3.Connection, list[str], str]:
    """One reference and the subjects after it, each a diagnostic in a group of
    its own, as a live stage submits them."""
    con = fixture_ledger(tmp_path)
    ids = []
    for n, listing in enumerate(listings):
        attempt = record(
            con, tmp_path, tool=f"t{n}", digest=f"{n:04d}", purpose="diagnostic", group_id=f"g{n}"
        )
        write_evidence(attempt, listing=listing, compress=True, product_retained=True)
        ids.append(attempt.attempt_id)
    return con, ids, adapter_root(tmp_path, *(f"t{n}" for n in range(len(listings))))


def run(
    tmp_path: Path, con: sqlite3.Connection, ids: list[str], root: str
) -> tuple[int, dict[str, Any], dict[str, Any]]:
    return live_compare.compare_attempts(
        con, ids[0], ids[1:], adapter_root=root, work_dir=tmp_path / "work"
    )


def edit_marker(con: sqlite3.Connection, attempt_id: str, **changes: object) -> Path:
    prefix = Path(
        con.execute(
            "SELECT result_prefix FROM attempts WHERE attempt_id = ?", (attempt_id,)
        ).fetchone()[0]
    )
    marker = json.loads((prefix / "result.json").read_text())
    (prefix / "result.json").write_text(json.dumps({**marker, **changes}))
    return prefix


def gap_tokens(report: dict[str, Any]) -> dict[str, str]:
    return {g["attempt_id"]: g["gap"] for g in report["gaps"]}


def test_diagnostic_listings_in_separate_groups_agree(tmp_path: Path) -> None:
    con, ids, root = stage(tmp_path, LISTING, LISTING, LISTING)
    code, report, _ = run(tmp_path, con, ids, root)
    assert (code, report["verdict"], report["gaps"]) == (EXIT_PASS, "PASS", [])
    assert [c["rows"] for c in report["comparisons"]] == [2, 2]


def test_differences_are_counted_and_samples_stay_private(tmp_path: Path) -> None:
    con, ids, root = stage(tmp_path, LISTING, ("a/one 1", "a/one 1", "a/three 3", "a/two 5"))
    code, report, detail = run(tmp_path, con, ids, root)
    (comparison,) = report["comparisons"]
    assert (code, comparison["verdict"]) == (EXIT_FAIL, "FAIL")
    assert (comparison["only_reference"], comparison["only_subject"]) == (0, 1)
    assert comparison["duplicate_keys"] == 1
    assert comparison["mismatches"]["size"] == comparison["mismatches"]["etag"] == 1
    public = json.dumps(report)
    assert "a/three" not in public and "a/one" not in public and str(tmp_path) not in public
    assert detail["samples"][ids[1]]["extra"] == ["a/three"]


@pytest.mark.parametrize(
    ("changes", "token"),
    [
        ({"bucket": "another-bucket"}, "binding-mismatch"),
        ({"prefix": "elsewhere/"}, "binding-mismatch"),
        ({"image": "registry/other@sha256:" + "e" * 64}, "binding-mismatch"),
        ({"row_count": 3}, "row-count-mismatch"),
        ({"product_retained": False}, "product-not-retained"),
        ({"exit_code": 1}, "failed-subject"),
    ],
)
def test_a_side_whose_marker_does_not_hold_is_a_gap(
    tmp_path: Path, changes: dict[str, object], token: str
) -> None:
    con, ids, root = stage(tmp_path, LISTING, LISTING, LISTING)
    edit_marker(con, ids[1], **changes)
    code, report, _ = run(tmp_path, con, ids, root)
    assert (code, report["verdict"]) == (EXIT_INCOMPLETE_GROUP, "INCOMPLETE")
    assert gap_tokens(report) == {ids[1]: token}
    assert [c["attempt_id"] for c in report["comparisons"]] == [ids[2]]


@pytest.mark.parametrize("damage", ["no-marker", "bad-marker", "bad-gzip", "no-product"])
def test_unreadable_evidence_is_a_sanitised_gap(tmp_path: Path, damage: str) -> None:
    con, ids, root = stage(tmp_path, LISTING, LISTING, LISTING)
    prefix = edit_marker(con, ids[1])
    expected = {
        "no-marker": "no-marker",
        "bad-marker": "marker-unreadable",
        "bad-gzip": "normalize-failed",
        "no-product": "normalize-failed",
    }[damage]
    if damage == "no-marker":
        (prefix / "result.json").unlink()
    elif damage == "bad-marker":
        (prefix / "result.json").write_text("{not json")
    elif damage == "bad-gzip":
        product = prefix / "native" / "listing.txt.gz"
        product.write_bytes(b"not gzip")
        edit_marker(con, ids[1], native_manifest={"listing.txt.gz": sha256_of(product)})
    else:
        shutil.rmtree(prefix / "native")
        edit_marker(con, ids[1], native_manifest={})
    code, report, detail = run(tmp_path, con, ids, root)
    assert code == EXIT_INCOMPLETE_GROUP
    assert gap_tokens(report)[ids[1]] in {expected, "evidence-unreadable"}
    assert [c["attempt_id"] for c in report["comparisons"]] == [ids[2]]
    assert str(tmp_path) not in json.dumps(report)
    assert detail["gaps"][0]["attempt_id"] == ids[1]


def test_unsettled_side_and_repeated_name(tmp_path: Path) -> None:
    con = fixture_ledger(tmp_path)
    ref = record(con, tmp_path, tool="t0", digest="0000", purpose="diagnostic")
    write_evidence(ref, product_retained=True)
    late = record(con, tmp_path, tool="t1", digest="0001", purpose="diagnostic", state="RUNNING")
    root = adapter_root(tmp_path, "t0", "t1")
    code, report, _ = run(tmp_path, con, [ref.attempt_id, late.attempt_id], root)
    assert (code, gap_tokens(report)) == (EXIT_INCOMPLETE_GROUP, {late.attempt_id: "not-settled"})
    with pytest.raises(ValueError, match="named once"):
        run(tmp_path, con, [ref.attempt_id, ref.attempt_id], root)


# The three live modes' own product shapes, one row each, keyed by first key.
def aws_cli(key: str) -> bytes:
    return f'{key}\t12\t"beef"\t2026-03-16T14:41:50+00:00\tSTANDARD\n'.encode()


def s7cmd(key: str) -> bytes:
    return f"2026-03-16T14:41:50Z\t12\tSTANDARD\tbeef\t{key}\n".encode()


def s3p(key: str) -> bytes:
    return (
        json.dumps(
            {
                "Key": key,
                "LastModified": "2026-03-16T14:41:50.000Z",
                "ETag": '"beef"',
                "Size": 12,
                "StorageClass": "STANDARD",
            },
            ensure_ascii=False,
        )
        + "\n"
    ).encode()


MODES = {
    "aws-cli": ("s3api-v2-text", "listing.txt", aws_cli),
    "s7cmd": ("recursive-tsv-nosort", "listing.tsv", s7cmd),
    "s3p": ("ls-raw", "listing.txt", s3p),
}


def real_side(con: sqlite3.Connection, tmp_path: Path, tool: str, n: int, key: str) -> str:
    mode, name, render = MODES[tool]
    attempt = record(con, tmp_path, tool=tool, digest=f"{n:04d}", mode=mode, purpose="diagnostic")
    prefix = write_evidence(attempt, listing=("x 1",), compress=True, product_retained=True)
    shutil.rmtree(prefix / "native")
    product = prefix / "native" / f"{name}.gz"
    product.parent.mkdir()
    product.write_bytes(gzip.compress(render(key)))
    edit_marker(
        con,
        attempt.attempt_id,
        row_count=1,
        product={
            "artifact": "listing",
            "name": f"native/{name}.gz",
            "channel": "stdout",
            "size_bytes": product.stat().st_size,
            "sha256": sha256_of(product),
        },
        native_manifest={product.name: sha256_of(product)},
    )
    return attempt.attempt_id


@pytest.mark.parametrize("subject", ["s7cmd", "s3p"])
@pytest.mark.parametrize("bom_side", [None, "reference", "subject"])
def test_a_leading_byte_order_mark_is_refused_not_compared_away(
    tmp_path: Path, subject: str, bom_side: str | None
) -> None:
    con = fixture_ledger(tmp_path)
    keys = {"reference": "abc", "subject": "abc"}
    if bom_side is not None:
        keys[bom_side] = "﻿abc"
    ids = [
        real_side(con, tmp_path, "aws-cli", 0, keys["reference"]),
        real_side(con, tmp_path, subject, 1, keys["subject"]),
    ]
    code, report, _ = run(tmp_path, con, ids, REAL_TOOLS)
    if bom_side is None:
        assert (code, report["verdict"]) == (EXIT_PASS, "PASS")
    else:
        side = ids[0] if bom_side == "reference" else ids[1]
        assert (code, gap_tokens(report)) == (EXIT_INCOMPLETE_GROUP, {side: "bom-in-listing"})


def test_the_detail_file_must_live_outside_the_repository() -> None:
    inside = Path(live_compare.REPOSITORY) / "detail.json"
    argv = ["--reference", "a", "--subject", "b", "--detail", str(inside)]
    assert live_compare.main(argv) == live_compare.EXIT_USAGE
    assert not inside.exists()


def test_an_unknown_attempt_is_a_usage_error_not_an_outcome(tmp_path: Path) -> None:
    con, ids, _root = stage(tmp_path, LISTING, LISTING)
    con.close()
    argv = ["--state", str(tmp_path / "campaign.db"), "--reference", ids[0]]
    assert live_compare.main([*argv, "--subject", "nobody.0000.s1"]) == live_compare.EXIT_USAGE
