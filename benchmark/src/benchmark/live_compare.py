"""Compare a live stage's retained listing products key by key.

Trust boundary: the inputs are local files an operator copied from a live
stage's results prefix, each checked against the sha256 the operator passes
from the stage's committed record, and this tool trusts nothing else; where the
files came from, whether the record's digests are the right ones, and anything
about the ledger, the provider or the bucket are outside its scope and are not
checked here.

Each ``--input`` names one product: a label, its format (``<tool>/<mode>``, one
of :data:`FORMATS`), its local path, its expected sha256 and its expected row
count (the ``row_count`` its ``result.json`` records). The tool reads every
product once, in one pass that both hashes the file and parses it, into a
disk-backed SQLite table keyed by the key's exact bytes, then compares every
pair of inputs. It prints one JSON record and exits:

- ``0``: every pair agrees;
- ``1``: every input was accepted and at least one pair differs;
- ``2``: ``undetermined``: some input was refused, so at least one pair was not
  compared;
- ``64``: ``undetermined``: the arguments were refused.

Fields compared: ``key`` (the exact bytes the tool printed, or for s3p the
UTF-8 encoding of the decoded JSON string; no Unicode normalisation, no case
folding, no trimming) and ``size`` (as an integer). Not compared: ``etag``,
``mtime`` and ``storage_class``, which all three formats carry but in different
spellings (quoted or not, second or millisecond precision).

Fail-closed. An input is refused, and every pair it is in is ``undetermined``,
when: the file cannot be read; its sha256 is not the one passed; it is not a
complete gzip stream; it holds no rows; it does not end with a newline; it holds
an empty line; any line does not parse in its format (see below); a key occurs
twice; or the number of rows is not the one passed. No default turns a missing
or refused input into agreement.

Parsing. ``s7cmd/recursive-tsv-nosort`` goes through the s7cmd capsule's own
``text_records``, one line at a time, and a ``PRE`` row (a common prefix, which
carries no size) is refused. The aws-cli and s3p capsule normalizers read these
two formats through DuckDB, which strips a leading byte-order mark, skips blank
lines and coerces a numeric ``Key`` or a fractional ``Size``; for a key-exact
comparison this module reads them itself, strictly: ``aws-cli/s3api-v2-text``
is exactly five TAB-separated fields with the key first and the size second;
``s3p/ls-raw`` is one UTF-8 JSON object per line with no repeated member, whose
``Key`` is a non-empty string and whose ``Size`` is a non-negative integer.
Every key and size then passes contract v2's own checks
(:class:`benchmark.runtime.contract.Record`), so a key holding TAB, LF or CR is
refused in every format, and a size must be canonical decimal digits.

The record names inputs by label, format, sha256 and counts: never a path, and
never a line's content in a refusal. It does carry a capped sample of differing
keys, which are the bucket's own object names.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import hashlib
import importlib.util
import itertools
import json
import re
import sqlite3
import sys
import tempfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import IO, Any

from benchmark.runtime.contract import ContractViolation, Record
from benchmark.runtime.duckdb_adapter import iter_lf_lines

EXIT_AGREE = 0
EXIT_DIFFER = 1
EXIT_UNDETERMINED = 2
EXIT_USAGE = 64

SAMPLE_LIMIT = 5
BATCH_ROWS = 10_000
MAX_SIZE = 2**63 - 1
FIELDS_COMPARED = ("key", "size")
FIELDS_NOT_COMPARED = ("etag", "mtime", "storage_class")

DEFAULT_ADAPTER_ROOT = Path(__file__).resolve().parents[3] / "tools"
LABEL = re.compile(r"\A[a-z0-9][a-z0-9.-]{0,63}\Z")
SHA256 = re.compile(r"\A[0-9a-f]{64}\Z")
ROWS = re.compile(r"\A[1-9][0-9]{0,11}\Z")
CANONICAL_SIZE = re.compile(r"\A(0|[1-9][0-9]*)\Z")


class Refused(Exception):
    """One input refused: a closed reason token and, where it applies, a line."""

    def __init__(self, reason: str, line: int | None = None, **detail: int) -> None:
        super().__init__(reason)
        self.reason = reason
        self.line = line
        self.detail = detail

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"reason": self.reason}
        if self.line is not None:
            out["line"] = self.line
        out.update(self.detail)
        return out


class UsageError(Exception):
    pass


Row = tuple[bytes, int]
LineParser = Callable[[bytes, int], Row]


def _row(key: bytes, size: str, number: int) -> Row:
    """Hold one parsed key and size to contract v2's checks and a canonical size."""
    try:
        Record(key=key, size=size)
    except ContractViolation:
        raise Refused("malformed-row", number) from None
    if not CANONICAL_SIZE.fullmatch(size) or int(size) > MAX_SIZE:
        raise Refused("malformed-row", number)
    return key, int(size)


def _aws_cli_text(line: bytes, number: int) -> Row:
    fields = line.split(b"\t")
    if len(fields) != 5:
        raise Refused("malformed-row", number)
    try:
        size = fields[1].decode("ascii")
    except UnicodeDecodeError:
        raise Refused("malformed-row", number) from None
    return _row(fields[0], size, number)


def _unique_members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    names = [name for name, _ in pairs]
    if len(names) != len(set(names)):
        raise ValueError("repeated member")
    return dict(pairs)


def _s3p_ls_raw(line: bytes, number: int) -> Row:
    try:
        value = json.loads(line.decode("utf-8"), object_pairs_hook=_unique_members)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Refused("malformed-row", number) from None
    if not isinstance(value, dict):
        raise Refused("malformed-row", number)
    key, size = value.get("Key"), value.get("Size")
    if not isinstance(key, str) or isinstance(size, bool) or not isinstance(size, int):
        raise Refused("malformed-row", number)
    try:
        encoded = key.encode("utf-8")
    except UnicodeEncodeError:
        raise Refused("malformed-row", number) from None
    return _row(encoded, str(size), number)


def _s7cmd_parser(adapter_root: Path, mode: str) -> LineParser:
    module = _load_capsule_normalizer(adapter_root / "s7cmd" / "adapter" / "normalize.py")

    def parse(line: bytes, number: int) -> Row:
        try:
            records = list(module.text_records(line, mode))
        except ContractViolation:
            raise Refused("malformed-row", number) from None
        if len(records) != 1:
            raise Refused("malformed-row", number)
        key, size = records[0][0], records[0][1]
        if size is None:  # a PRE row: a common prefix, not an object
            raise Refused("malformed-row", number)
        return _row(key, size, number)

    return parse


def _load_capsule_normalizer(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location("_live_compare_normalizer", path)
    if spec is None or spec.loader is None:
        raise UsageError("capsule normalizer not found")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except OSError:
        raise UsageError("capsule normalizer not found") from None
    return module


FORMATS = ("aws-cli/s3api-v2-text", "s7cmd/recursive-tsv-nosort", "s3p/ls-raw")


def parser_for(fmt: str, adapter_root: Path) -> LineParser:
    if fmt == "aws-cli/s3api-v2-text":
        return _aws_cli_text
    if fmt == "s7cmd/recursive-tsv-nosort":
        return _s7cmd_parser(adapter_root, "recursive-tsv-nosort")
    if fmt == "s3p/ls-raw":
        return _s3p_ls_raw
    raise UsageError("unknown format")


@dataclass(frozen=True)
class Input:
    label: str
    fmt: str
    path: Path
    sha256: str
    rows: int


class _HashingReader:
    """A read-only file wrapper that hashes every byte read through it."""

    def __init__(self, source: IO[bytes]) -> None:
        self._source = source
        self.digest = hashlib.sha256()

    def read(self, size: int = -1, /) -> bytes:
        chunk = self._source.read(size)
        self.digest.update(chunk)
        return chunk

    def seek(self, offset: int, /) -> object:
        """Refused: a re-read would hash bytes twice, so the digest would not be the file's."""
        raise OSError("the hashed input is read once, forward")

    def drain(self) -> None:
        while self.read(1 << 20):
            pass


def _parsed_lines(stream: Any, parse: LineParser) -> Iterator[Row]:
    """Parse every LF-terminated line; the last remainder must be empty."""
    previous: bytes | None = None
    number = 0
    for line in iter_lf_lines(stream):
        if previous is not None:
            number += 1
            if not previous:
                raise Refused("empty-line", number)
            yield parse(previous, number)
        previous = line
    if previous:
        raise Refused("no-final-newline", number + 1)


def load(db: sqlite3.Connection, table: str, item: Input, parse: LineParser) -> int:
    """Hash, decompress, parse and store one input; return its row count."""
    db.execute(f"CREATE TABLE {table} (key BLOB PRIMARY KEY, size INTEGER NOT NULL) WITHOUT ROWID")
    try:
        source = item.path.open("rb")
    except OSError:
        raise Refused("unreadable") from None
    count = 0
    with source:
        reader = _HashingReader(source)
        try:
            try:
                with gzip.GzipFile(fileobj=reader, mode="rb") as stream:
                    rows = _parsed_lines(stream, parse)
                    while batch := list(itertools.islice(rows, BATCH_ROWS)):
                        db.execute("SAVEPOINT batch")
                        try:
                            db.executemany(f"INSERT INTO {table} VALUES (?, ?)", batch)
                        except sqlite3.IntegrityError:
                            db.execute("ROLLBACK TO batch")
                            db.execute("RELEASE batch")
                            line = _duplicate_line(batch, db, table, count)
                            raise Refused("duplicate-key", line) from None
                        db.execute("RELEASE batch")
                        count += len(batch)
            except (gzip.BadGzipFile, EOFError, zlib.error):
                raise Refused("not-gzip") from None
            except OSError:
                raise Refused("unreadable") from None
        except Refused:
            with contextlib.suppress(OSError):
                reader.drain()
            if reader.digest.hexdigest() != item.sha256:
                raise Refused("digest-mismatch") from None
            raise
        reader.drain()
    if reader.digest.hexdigest() != item.sha256:
        raise Refused("digest-mismatch")
    if count == 0:
        raise Refused("empty")
    if count != item.rows:
        raise Refused("row-count-mismatch", counted=count, expected=item.rows)
    return count


def _duplicate_line(batch: list[Row], db: sqlite3.Connection, table: str, before: int) -> int:
    """The line of the first row in a rolled-back batch whose key is a duplicate."""
    seen: set[bytes] = set()
    for offset, (key, _) in enumerate(batch):
        known = db.execute(f"SELECT 1 FROM {table} WHERE key = ?", (key,)).fetchone()
        if known is not None or key in seen:
            return before + offset + 1
        seen.add(key)
    return before + 1  # pragma: no cover - IntegrityError implies one of the above


def _sample_key(key: bytes) -> dict[str, str]:
    return {"key": key.decode("utf-8", "backslashreplace"), "key_hex": key.hex()}


def compare_pair(db: sqlite3.Connection, a: str, b: str) -> dict[str, Any]:
    def scalar(sql: str) -> int:
        value = db.execute(sql).fetchone()[0]
        assert isinstance(value, int)
        return value

    def keys(sql: str) -> list[dict[str, str]]:
        return [
            _sample_key(row[0]) for row in db.execute(f"{sql} ORDER BY key LIMIT {SAMPLE_LIMIT}")
        ]

    only_a = f"SELECT key FROM {a} WHERE NOT EXISTS (SELECT 1 FROM {b} WHERE {b}.key = {a}.key)"
    only_b = f"SELECT key FROM {b} WHERE NOT EXISTS (SELECT 1 FROM {a} WHERE {a}.key = {b}.key)"
    differ = f"FROM {a} JOIN {b} ON {a}.key = {b}.key WHERE {a}.size <> {b}.size"
    counts = {
        "only_in_a": scalar(f"SELECT count(*) FROM ({only_a})"),
        "only_in_b": scalar(f"SELECT count(*) FROM ({only_b})"),
        "in_both": scalar(f"SELECT count(*) FROM {a} JOIN {b} ON {a}.key = {b}.key"),
        "size_differs": scalar(f"SELECT count(*) {differ}"),
    }
    size_rows = db.execute(
        f"SELECT {a}.key, {a}.size, {b}.size {differ} ORDER BY {a}.key LIMIT {SAMPLE_LIMIT}"
    )
    agree = counts["only_in_a"] == counts["only_in_b"] == counts["size_differs"] == 0
    return {
        "verdict": "agree" if agree else "differ",
        **counts,
        "sample_only_in_a": keys(only_a),
        "sample_only_in_b": keys(only_b),
        "sample_size_differs": [
            {**_sample_key(key), "size_a": size_a, "size_b": size_b}
            for key, size_a, size_b in size_rows
        ],
    }


def run(inputs: list[Input], adapter_root: Path, workdir: Path) -> dict[str, Any]:
    parsers = {item.fmt: parser_for(item.fmt, adapter_root) for item in inputs}
    # Autocommit, so each batch is its own savepoint; the database is scratch.
    db = sqlite3.connect(workdir / "live-compare.sqlite3", isolation_level=None)
    try:
        db.execute("PRAGMA journal_mode = MEMORY")
        db.execute("PRAGMA synchronous = OFF")
        db.execute("PRAGMA cache_size = -262144")  # 256 MiB: the page cache's bound
        reports: list[dict[str, Any]] = []
        accepted: dict[str, str] = {}
        for index, item in enumerate(inputs):
            table = f"input_{index}"
            entry: dict[str, Any] = {
                "label": item.label,
                "format": item.fmt,
                "sha256": item.sha256,
                "expected_rows": item.rows,
            }
            try:
                entry["rows"] = load(db, table, item, parsers[item.fmt])
                entry["status"] = "accepted"
                accepted[item.label] = table
            except Refused as refusal:
                entry["status"] = "refused"
                entry["refusal"] = refusal.to_json()
            reports.append(entry)
        pairs = []
        for first, second in itertools.combinations(inputs, 2):
            pair: dict[str, Any] = {"a": first.label, "b": second.label}
            if first.label in accepted and second.label in accepted:
                pair.update(compare_pair(db, accepted[first.label], accepted[second.label]))
            else:
                pair["verdict"] = "undetermined"
            pairs.append(pair)
    finally:
        db.close()
    return {"inputs": reports, "pairs": pairs}


def _record(verdict: str, **body: Any) -> dict[str, Any]:
    return {
        "kind": "live-listing-comparison",
        "verdict": verdict,
        "fields_compared": list(FIELDS_COMPARED),
        "fields_not_compared": list(FIELDS_NOT_COMPARED),
        "sample_limit": SAMPLE_LIMIT,
        **body,
    }


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise UsageError("arguments refused")


def parse_args(argv: list[str] | None) -> tuple[list[Input], Path, Path | None]:
    parser = _ArgumentParser(
        prog="python -m benchmark.live_compare",
        description="Compare a live stage's retained listing products key by key.",
    )
    parser.add_argument(
        "--input",
        nargs=5,
        action="append",
        required=True,
        metavar=("LABEL", "FORMAT", "PATH", "SHA256", "ROWS"),
        help=f"one retained product; FORMAT is one of {', '.join(FORMATS)}",
    )
    parser.add_argument("--adapter-root", default=str(DEFAULT_ADAPTER_ROOT))
    parser.add_argument("--workdir", help="where the temporary database goes (default: TMPDIR)")
    args = parser.parse_args(argv)
    inputs = []
    for label, fmt, path, sha256, rows in args.input:
        if not LABEL.fullmatch(label):
            raise UsageError("label must match [a-z0-9][a-z0-9.-]{0,63}")
        if fmt not in FORMATS:
            raise UsageError("unknown format")
        if not SHA256.fullmatch(sha256):
            raise UsageError("sha256 must be 64 lowercase hex digits")
        if not ROWS.fullmatch(rows):
            raise UsageError("rows must be a positive integer")
        inputs.append(Input(label, fmt, Path(path), sha256, int(rows)))
    if len(inputs) < 2:
        raise UsageError("at least two inputs are needed")
    if len({item.label for item in inputs}) != len(inputs):
        raise UsageError("labels must be distinct")
    return inputs, Path(args.adapter_root), None if args.workdir is None else Path(args.workdir)


def main(argv: list[str] | None = None, out: IO[str] | None = None) -> int:
    out = sys.stdout if out is None else out
    try:
        inputs, adapter_root, workdir = parse_args(argv)
        with tempfile.TemporaryDirectory(prefix="live-compare-", dir=workdir) as scratch:
            body = run(inputs, adapter_root, Path(scratch))
    except UsageError as exc:
        out.write(json.dumps(_record("undetermined", usage_error=str(exc)), indent=2) + "\n")
        return EXIT_USAGE
    except Exception:  # never a traceback, which could quote an input
        out.write(json.dumps(_record("undetermined", internal_error=True), indent=2) + "\n")
        return EXIT_UNDETERMINED
    verdicts = {pair["verdict"] for pair in body["pairs"]}
    verdict = next(v for v in ("undetermined", "differ", "agree") if v in verdicts)
    out.write(json.dumps(_record(verdict, **body), indent=2) + "\n")
    return {"agree": EXIT_AGREE, "differ": EXIT_DIFFER}.get(verdict, EXIT_UNDETERMINED)


if __name__ == "__main__":
    sys.exit(main())
