"""Tests for ``benchmark.live_compare``: every native format and every fail-closed path."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from benchmark import live_compare

Rows = list[tuple[str, int]]


def aws_cli(rows: Rows) -> bytes:
    return b"".join(
        f'{key}\t{size}\t"deadbeef"\t2026-03-16T14:41:50+00:00\tSTANDARD\n'.encode()
        for key, size in rows
    )


def s7cmd(rows: Rows) -> bytes:
    return b"".join(
        f"2026-03-16T14:41:50Z\t{size}\tSTANDARD\tdeadbeef\t{key}\n".encode() for key, size in rows
    )


def s3p(rows: Rows) -> bytes:
    return b"".join(
        json.dumps(
            {
                "Key": key,
                "LastModified": "2026-03-16T14:41:50.000Z",
                "ETag": '"deadbeef"',
                "Size": size,
                "StorageClass": "STANDARD",
            },
            ensure_ascii=False,
        ).encode()
        + b"\n"
        for key, size in rows
    )


RENDER: dict[str, Callable[[Rows], bytes]] = {
    "aws-cli/s3api-v2-text": aws_cli,
    "s7cmd/recursive-tsv-nosort": s7cmd,
    "s3p/ls-raw": s3p,
}

ROWS: Rows = [("a/b.csv", 12), ("c.csv", 0), ("dir/", 0), ("é/ü.nc", 3184153)]


def product(tmp_path: Path, name: str, payload: bytes, *, compress: bool = True) -> Path:
    path = tmp_path / name
    path.write_bytes(gzip.compress(payload) if compress else payload)
    return path


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def arg(label: str, fmt: str, path: Path, rows: int, digest: str | None = None) -> list[str]:
    return ["--input", label, fmt, str(path), digest or sha(path), str(rows)]


def run(argv: list[str]) -> tuple[int, dict[str, Any]]:
    out = io.StringIO()
    code = live_compare.main(argv, out)
    return code, json.loads(out.getvalue())


def two(
    tmp_path: Path, a: bytes, b: bytes, fmt_a: str, fmt_b: str, rows_a: int, rows_b: int
) -> tuple[int, dict[str, Any]]:
    pa = product(tmp_path, "a.gz", a)
    pb = product(tmp_path, "b.gz", b)
    return run([*arg("a", fmt_a, pa, rows_a), *arg("b", fmt_b, pb, rows_b)])


def refusal(record: dict[str, Any], label: str) -> dict[str, Any]:
    entry = next(item for item in record["inputs"] if item["label"] == label)
    assert entry["status"] == "refused"
    refused: dict[str, Any] = entry["refusal"]
    return refused


# --- each native format, against every other ---------------------------------------------


@pytest.mark.parametrize("fmt_a", sorted(RENDER))
@pytest.mark.parametrize("fmt_b", sorted(RENDER))
def test_every_format_pair_agrees_on_the_same_listing(
    tmp_path: Path, fmt_a: str, fmt_b: str
) -> None:
    code, record = two(tmp_path, RENDER[fmt_a](ROWS), RENDER[fmt_b](ROWS[::-1]), fmt_a, fmt_b, 4, 4)
    assert code == live_compare.EXIT_AGREE
    assert record["verdict"] == "agree"
    assert record["fields_compared"] == ["key", "size"]
    assert record["fields_not_compared"] == ["etag", "mtime", "storage_class"]
    (pair,) = record["pairs"]
    assert pair | {"a": "", "b": ""} == {
        "a": "",
        "b": "",
        "verdict": "agree",
        "only_in_a": 0,
        "only_in_b": 0,
        "in_both": 4,
        "size_differs": 0,
        "sample_only_in_a": [],
        "sample_only_in_b": [],
        "sample_size_differs": [],
    }


@pytest.mark.parametrize("fmt", sorted(RENDER))
def test_each_format_reports_missing_extra_and_resized_keys(tmp_path: Path, fmt: str) -> None:
    other = [("a/b.csv", 13), ("c.csv", 0), ("dir/", 0), ("new.csv", 1)]
    code, record = two(
        tmp_path, aws_cli(ROWS), RENDER[fmt](other), "aws-cli/s3api-v2-text", fmt, 4, 4
    )
    assert code == live_compare.EXIT_DIFFER
    assert record["verdict"] == "differ"
    (pair,) = record["pairs"]
    assert (pair["only_in_a"], pair["only_in_b"], pair["in_both"], pair["size_differs"]) == (
        1,
        1,
        3,
        1,
    )
    assert pair["sample_only_in_a"] == [{"key": "é/ü.nc", "key_hex": "é/ü.nc".encode().hex()}]
    assert pair["sample_only_in_b"] == [{"key": "new.csv", "key_hex": b"new.csv".hex()}]
    assert pair["sample_size_differs"] == [
        {"key": "a/b.csv", "key_hex": b"a/b.csv".hex(), "size_a": 12, "size_b": 13}
    ]


def test_keys_compare_as_exact_bytes(tmp_path: Path) -> None:
    """A leading byte-order mark and a decomposed accent are different keys, not the same."""
    a = [("\ufeffabc", 1), ("e\u0301", 1)]
    b = [("abc", 1), ("\u00e9", 1)]
    code, record = two(tmp_path, aws_cli(a), s3p(b), "aws-cli/s3api-v2-text", "s3p/ls-raw", 2, 2)
    assert code == live_compare.EXIT_DIFFER
    assert record["pairs"][0]["in_both"] == 0


def test_samples_are_capped(tmp_path: Path) -> None:
    a = [(f"k{i:02d}", 1) for i in range(20)]
    code, record = two(
        tmp_path,
        aws_cli(a),
        aws_cli([("z", 1)]),
        "aws-cli/s3api-v2-text",
        "aws-cli/s3api-v2-text",
        20,
        1,
    )
    assert code == live_compare.EXIT_DIFFER
    pair = record["pairs"][0]
    assert pair["only_in_a"] == 20
    assert len(pair["sample_only_in_a"]) == live_compare.SAMPLE_LIMIT


def test_four_inputs_make_six_pairs_and_a_refused_one_spoils_only_its_own(
    tmp_path: Path,
) -> None:
    good = {
        "ref-open": ("aws-cli/s3api-v2-text", aws_cli(ROWS)),
        "s7cmd": ("s7cmd/recursive-tsv-nosort", s7cmd(ROWS)),
        "ref-close": ("aws-cli/s3api-v2-text", aws_cli(ROWS)),
    }
    argv: list[str] = []
    for label, (fmt, payload) in good.items():
        argv += arg(label, fmt, product(tmp_path, f"{label}.gz", payload), 4)
    bad = product(tmp_path, "s3p.gz", s3p(ROWS))
    argv += arg("s3p", "s3p/ls-raw", bad, 5)
    code, record = run(argv)
    assert code == live_compare.EXIT_UNDETERMINED
    assert record["verdict"] == "undetermined"
    assert len(record["pairs"]) == 6
    for pair in record["pairs"]:
        expected = "undetermined" if "s3p" in (pair["a"], pair["b"]) else "agree"
        assert pair["verdict"] == expected
    assert refusal(record, "s3p") == {"reason": "row-count-mismatch", "counted": 4, "expected": 5}


def test_the_record_names_no_path(tmp_path: Path) -> None:
    code, record = two(
        tmp_path,
        aws_cli(ROWS),
        aws_cli(ROWS),
        "aws-cli/s3api-v2-text",
        "aws-cli/s3api-v2-text",
        4,
        4,
    )
    assert code == live_compare.EXIT_AGREE
    assert str(tmp_path) not in json.dumps(record)


# --- fail-closed paths ----------------------------------------------------------------------

REFUSED_PAYLOADS: list[tuple[str, str, bytes, int, dict[str, Any]]] = [
    ("empty", "aws-cli/s3api-v2-text", b"", 1, {"reason": "empty"}),
    (
        "blank-line",
        "aws-cli/s3api-v2-text",
        b"\n" + aws_cli(ROWS),
        4,
        {"reason": "empty-line", "line": 1},
    ),
    (
        "lf-in-key",  # aws-cli prints a key's LF raw: the record splits in two
        "aws-cli/s3api-v2-text",
        b'\nabc\t1\t"e"\t2026-03-16T14:41:50+00:00\tSTANDARD\n',
        1,
        {"reason": "empty-line", "line": 1},
    ),
    (
        "no-final-newline",
        "aws-cli/s3api-v2-text",
        aws_cli(ROWS)[:-1],
        4,
        {"reason": "no-final-newline", "line": 4},
    ),
    (
        "aws-short-row",
        "aws-cli/s3api-v2-text",
        b'abc\t1\t"e"\t2026-03-16T14:41:50+00:00\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "aws-tab-in-key",
        "aws-cli/s3api-v2-text",
        aws_cli([("a\tb", 1)]),
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "aws-cr-in-key",
        "aws-cli/s3api-v2-text",
        aws_cli([("a\rb", 1)]),
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "aws-size-none",
        "aws-cli/s3api-v2-text",
        aws_cli(ROWS) + b'k\tNone\t"e"\t2026-03-16T14:41:50+00:00\tSTANDARD\n',
        5,
        {"reason": "malformed-row", "line": 5},
    ),
    (
        "aws-size-leading-zero",
        "aws-cli/s3api-v2-text",
        b'k\t012\t"e"\t2026-03-16T14:41:50+00:00\tSTANDARD\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "aws-size-overflow",
        "aws-cli/s3api-v2-text",
        aws_cli([("k", 2**63)]),
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s7cmd-pre-row",
        "s7cmd/recursive-tsv-nosort",
        s7cmd(ROWS) + b"\tPRE\t\t\tdir/\n",
        5,
        {"reason": "malformed-row", "line": 5},
    ),
    (
        "s7cmd-control-escape",
        "s7cmd/recursive-tsv-nosort",
        s7cmd([("a\\x01b", 1)]),
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s7cmd-not-utf8",
        "s7cmd/recursive-tsv-nosort",
        b"2026-03-16T14:41:50Z\t1\tSTANDARD\te\t\xff\n",
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s7cmd-wrong-field-count",
        "s7cmd/recursive-tsv-nosort",
        b"2026-03-16T14:41:50Z\t1\tSTANDARD\tkey\n",
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s3p-not-json",
        "s3p/ls-raw",
        b"Error: no credentials\n",
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s3p-numeric-key",
        "s3p/ls-raw",
        b'{"Key":123,"Size":1}\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s3p-fractional-size",
        "s3p/ls-raw",
        b'{"Key":"k","Size":12.1}\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s3p-boolean-size",
        "s3p/ls-raw",
        b'{"Key":"k","Size":true}\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s3p-negative-size",
        "s3p/ls-raw",
        b'{"Key":"k","Size":-1}\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    ("s3p-no-size", "s3p/ls-raw", b'{"Key":"k"}\n', 1, {"reason": "malformed-row", "line": 1}),
    (
        "s3p-empty-key",
        "s3p/ls-raw",
        b'{"Key":"","Size":1}\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    ("s3p-array", "s3p/ls-raw", b'["k",1]\n', 1, {"reason": "malformed-row", "line": 1}),
    (
        "s3p-repeated-member",
        "s3p/ls-raw",
        b'{"Key":"a","Key":"b","Size":1}\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s3p-lone-surrogate",
        "s3p/ls-raw",
        b'{"Key":"\\ud800","Size":1}\n',
        1,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "s3p-leading-bom",
        "s3p/ls-raw",
        b"\xef\xbb\xbf" + s3p(ROWS),
        4,
        {"reason": "malformed-row", "line": 1},
    ),
    (
        "duplicate-key",
        "aws-cli/s3api-v2-text",
        aws_cli([*ROWS, ("c.csv", 0)]),
        5,
        {"reason": "duplicate-key", "line": 5},
    ),
    (
        "row-count-mismatch",
        "aws-cli/s3api-v2-text",
        aws_cli(ROWS),
        3,
        {"reason": "row-count-mismatch", "counted": 4, "expected": 3},
    ),
]


@pytest.mark.parametrize(
    ("fmt", "payload", "rows", "expected"),
    [case[1:] for case in REFUSED_PAYLOADS],
    ids=[case[0] for case in REFUSED_PAYLOADS],
)
def test_a_refused_input_is_undetermined(
    tmp_path: Path, fmt: str, payload: bytes, rows: int, expected: dict[str, Any]
) -> None:
    code, record = two(tmp_path, aws_cli(ROWS), payload, "aws-cli/s3api-v2-text", fmt, 4, rows)
    assert code == live_compare.EXIT_UNDETERMINED
    assert record["verdict"] == "undetermined"
    assert record["pairs"][0]["verdict"] == "undetermined"
    assert refusal(record, "b") == expected


def test_a_duplicate_key_is_found_across_batches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live_compare, "BATCH_ROWS", 2)
    payload = aws_cli([("a", 1), ("b", 1), ("c", 1), ("a", 1), ("d", 1)])
    code, record = two(
        tmp_path, aws_cli(ROWS), payload, "aws-cli/s3api-v2-text", "aws-cli/s3api-v2-text", 4, 5
    )
    assert code == live_compare.EXIT_UNDETERMINED
    assert refusal(record, "b") == {"reason": "duplicate-key", "line": 4}


def test_a_digest_mismatch_is_refused_even_when_the_rows_agree(tmp_path: Path) -> None:
    pa = product(tmp_path, "a.gz", aws_cli(ROWS))
    pb = product(tmp_path, "b.gz", aws_cli(ROWS))
    code, record = run(
        [
            *arg("a", "aws-cli/s3api-v2-text", pa, 4),
            *arg("b", "aws-cli/s3api-v2-text", pb, 4, "0" * 64),
        ]
    )
    assert code == live_compare.EXIT_UNDETERMINED
    assert refusal(record, "b") == {"reason": "digest-mismatch"}


def test_a_digest_mismatch_outranks_a_parse_refusal(tmp_path: Path) -> None:
    pa = product(tmp_path, "a.gz", aws_cli(ROWS))
    pb = product(tmp_path, "b.gz", b"not a listing\n")
    code, record = run(
        [
            *arg("a", "aws-cli/s3api-v2-text", pa, 4),
            *arg("b", "aws-cli/s3api-v2-text", pb, 1, "0" * 64),
        ]
    )
    assert code == live_compare.EXIT_UNDETERMINED
    assert refusal(record, "b") == {"reason": "digest-mismatch"}


def test_an_uncompressed_product_is_refused(tmp_path: Path) -> None:
    pa = product(tmp_path, "a.gz", aws_cli(ROWS))
    pb = product(tmp_path, "b.txt", aws_cli(ROWS), compress=False)
    code, record = run(
        [*arg("a", "aws-cli/s3api-v2-text", pa, 4), *arg("b", "aws-cli/s3api-v2-text", pb, 4)]
    )
    assert code == live_compare.EXIT_UNDETERMINED
    assert refusal(record, "b") == {"reason": "not-gzip"}


def test_a_truncated_gzip_is_refused(tmp_path: Path) -> None:
    pa = product(tmp_path, "a.gz", aws_cli(ROWS))
    pb = tmp_path / "b.gz"
    pb.write_bytes(gzip.compress(aws_cli(ROWS))[:-12])
    code, record = run(
        [*arg("a", "aws-cli/s3api-v2-text", pa, 4), *arg("b", "aws-cli/s3api-v2-text", pb, 4)]
    )
    assert code == live_compare.EXIT_UNDETERMINED
    assert refusal(record, "b") == {"reason": "not-gzip"}


def test_a_missing_file_is_refused_without_naming_it(tmp_path: Path) -> None:
    pa = product(tmp_path, "a.gz", aws_cli(ROWS))
    missing = tmp_path / "absent.gz"
    code, record = run(
        [
            *arg("a", "aws-cli/s3api-v2-text", pa, 4),
            *arg("b", "aws-cli/s3api-v2-text", missing, 4, "0" * 64),
        ]
    )
    assert code == live_compare.EXIT_UNDETERMINED
    assert refusal(record, "b") == {"reason": "unreadable"}
    assert str(tmp_path) not in json.dumps(record)


USAGE: list[tuple[str, list[str]]] = [
    ("no-inputs", []),
    ("one-input", ["--input", "a", "aws-cli/s3api-v2-text", "x", "0" * 64, "1"]),
    ("unknown-format", ["--input", "a", "aws-cli/s3api-v2-json", "x", "0" * 64, "1"] * 2),
    ("bad-sha256", ["--input", "a", "aws-cli/s3api-v2-text", "x", "0" * 63, "1"]),
    ("upper-sha256", ["--input", "a", "aws-cli/s3api-v2-text", "x", "A" * 64, "1"]),
    ("zero-rows", ["--input", "a", "aws-cli/s3api-v2-text", "x", "0" * 64, "0"]),
    ("signed-rows", ["--input", "a", "aws-cli/s3api-v2-text", "x", "0" * 64, "+1"]),
    ("free-text-label", ["--input", "s3://bucket/x", "aws-cli/s3api-v2-text", "x", "0" * 64, "1"]),
    ("short-input", ["--input", "a", "aws-cli/s3api-v2-text", "x"]),
    ("unknown-flag", ["--compare-etag"]),
]


@pytest.mark.parametrize("argv", [case[1] for case in USAGE], ids=[case[0] for case in USAGE])
def test_refused_arguments_are_undetermined(argv: list[str]) -> None:
    code, record = run(argv)
    assert code == live_compare.EXIT_USAGE
    assert record["verdict"] == "undetermined"
    assert "usage_error" in record


def test_repeated_labels_are_refused(tmp_path: Path) -> None:
    pa = product(tmp_path, "a.gz", aws_cli(ROWS))
    code, record = run([*arg("a", "aws-cli/s3api-v2-text", pa, 4)] * 2)
    assert code == live_compare.EXIT_USAGE
    assert record["usage_error"] == "labels must be distinct"


def test_a_missing_s7cmd_capsule_is_refused(tmp_path: Path) -> None:
    pa = product(tmp_path, "a.gz", s7cmd(ROWS))
    argv = arg("a", "s7cmd/recursive-tsv-nosort", pa, 4)
    argv += arg("b", "s7cmd/recursive-tsv-nosort", pa, 4)
    code, record = run([*argv, "--adapter-root", str(tmp_path / "no-tools")])
    assert code == live_compare.EXIT_USAGE
    assert record["verdict"] == "undetermined"


def test_an_unexpected_error_is_undetermined_and_quotes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_: object) -> None:
        raise RuntimeError("secret-looking text from an input")

    monkeypatch.setattr(live_compare, "compare_pair", explode)
    code, record = two(
        tmp_path,
        aws_cli(ROWS),
        aws_cli(ROWS),
        "aws-cli/s3api-v2-text",
        "aws-cli/s3api-v2-text",
        4,
        4,
    )
    assert code == live_compare.EXIT_UNDETERMINED
    assert record["verdict"] == "undetermined"
    assert record["internal_error"] is True
    assert "secret-looking" not in json.dumps(record)
