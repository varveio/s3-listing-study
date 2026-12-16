#!/usr/bin/env python3
"""normalize.py <mode> [prefix] — Swath v0.6.0 output adapter.

Reads one Swath ``list`` mode's native output and writes contract v2 on stdout,
one record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where null)

Every mode carries the S3 current-object row schema ``swath/s3-objects/v1``;
the contract takes five of its nine columns and ignores the owner and checksum
columns. Keys are FULL bucket keys in every mode, so ``prefix`` (argv[2]) is
accepted per the adapter contract and unused.

Text (``list-tsv`` on stdin, ``list-tsv-zst`` as the file Swath compressed).
TSV starts with one header line of column names; columns are located by NAME
from it, as upstream's text-row reference asks, and a header lacking a contract
column, or carrying a versions column, is refused. A field that is exactly
``\\N`` is null (a null storage class stays null: no STANDARD is invented).
Swath escapes ``\\\\``, ``\\t``, ``\\n``, ``\\r`` and ``\\xHH`` (lowercase hex)
inside a field; they are undone to the bytes they stand for, and any other
backslash sequence is refused rather than guessed at. A key that unescapes to
TAB, LF or CR is then refused at the contract's emit boundary — never
re-escaped into a key the bucket does not hold.

The stream alone never proves a text listing complete: rows written before a
failure stay written, and a stream whose reader closed early exits 0. The
worker's ``count_rows`` therefore requires the run report Swath wrote at the
sink root (``swath-report.json``) to say the listing completed and to count
exactly the rows found — see :func:`check_report`. ``normalize`` reads only the
product it is handed (the verifier passes no sink), so it relies on that
worker-side check having been recorded for the attempt.

Empty input. A 0-byte stream (and, for the plain-text modes, a lone newline)
is an empty listing, exactly as for every other capsule, so a prefix with no
objects normalizes to nothing. Swath itself always writes the TSV header, even
for zero rows; a stream with rows and no header is refused.

mtime. Swath writes every time in UTC with six fraction digits
(``2026-01-01T00:00:00.123000Z``). Contract v2 has no sub-second field, so the
fraction is DROPPED (truncated, never rounded) and the instant restamped
``YYYY-MM-DDTHH:MM:SSZ``. That is exact for AWS S3, whose LastModified is
whole-second, and the same treatment every other capsule gives a fraction
(rclone, s3p, ps3, the earlier Swath capsule). An S3-compatible store that keeps
sub-second times loses them here, on every subject alike.

Dataset (``list-dataset``, ``--dataset DIR``). A SeekParquet dataset is the
parts its manifest names and nothing else, so this reads ``manifest.json`` and
refuses anything that is not a fresh, complete, unfiltered snapshot of an S3
current-object listing:

* a ``CURRENT`` pointer, ``manifests/`` or ``patches/`` (a refreshed dataset,
  whose rows are slices and patches no plain part read reproduces);
* an ``error.json`` (an attempt that failed to commit);
* a format other than ``seekparquet`` 0 draft revision 1, a schema id other
  than ``swath/s3-objects/v1``, a ``swath`` extension version other than 1, or
  any refresh lineage member;
* coverage that is not ``complete`` with stop reason ``end_of_scope``, zero
  unreadable entries, and no filters or exclusions;
* a part entry with a slice (``first_row``/``file_rows``), an unsafe path, or a
  file that is missing, not regular, or of a different size or SHA-256 than
  the manifest records.

Parts are read in manifest order, each by its own path — never a glob over
``data/``. Every part's row count must match its manifest entry, the manifest's
total must match the run report Swath wrote beside the dataset
(``swath-report.json``: outcome committed and complete, ``rows_committed``,
nothing retained from an earlier attempt), and every refusal exits non-zero
before or instead of a partial listing.

What these checks are, and are not. ``complete``, ``end_of_scope`` and the
row counters are Swath's own account of its run: for the S3 range engine
``complete`` is true on every run that returns without an error, so it records
that no stop occurred, not that an independent check found every key (claim
``coverage-complete-is-not-a-check`` in ``../data/claims.json``). They let this
adapter refuse a run Swath itself reports as stopped, filtered, resumed or
miscounted; they do not make an accepted listing complete.

The adapter runs on the HOST, AFTER the wrapper's clock stops.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import stat
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import IO, Any

from benchmark.runtime.contract import RECORD_SEPARATOR, ContractViolation, Record
from benchmark.runtime.duckdb_adapter import FETCH_BATCH, connect, iter_lf_lines
from benchmark.runtime.normalizer_cli import normalizer_main

UNKNOWN_MODE_EXIT = 2

TEXT_MODES = frozenset({"list-tsv", "list-tsv-zst"})
DATASET_MODES = frozenset({"list-dataset"})
MODES = TEXT_MODES | DATASET_MODES
"""Declared rather than inferred, so the equivalence harness can name a mode no
committed payload exercises."""

COMPRESSED_MODES = frozenset({"list-tsv-zst"})

DATASET_NAME = "listing"
RUN_REPORT_NAME = "swath-report.json"
SCHEMA_ID = "swath/s3-objects/v1"

CONTRACT_COLUMNS = ("key", "size", "etag", "last_modified", "storage_class")
"""The schema columns contract v2 takes, in contract order."""

VERSION_COLUMNS = frozenset({"version_id", "is_latest", "is_delete_marker"})
"""Present only under ``--all-versions`` (``swath/s3-versions/v1``), whose rows
the key-only contract cannot tell apart."""

NULL = b"\\N"
TIMESTAMP_RE = re.compile(
    rb"\A([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(\.[0-9]+)?Z\Z"
)
ESCAPES = {ord("\\"): b"\\", ord("t"): b"\t", ord("n"): b"\n", ord("r"): b"\r"}
HEX = frozenset(b"0123456789abcdef")
PART_PATH_RE = re.compile(r"\A[^/\\\x00-\x1f\x7f]+(?:/[^/\\\x00-\x1f\x7f]+)*\Z")
RESERVED_FIRST_SEGMENTS = frozenset({"current", "manifest.json", "manifests"})


class SwathOutputError(ValueError):
    """Native output this adapter refuses to normalize."""


# --- text --------------------------------------------------------------------


def unescape(field: bytes) -> bytes:
    """Undo Swath's TSV field escapes; refuse any sequence it does not write."""
    if b"\\" not in field:
        return field
    out = bytearray()
    index = 0
    length = len(field)
    while index < length:
        byte = field[index]
        if byte != 0x5C:
            out.append(byte)
            index += 1
            continue
        if index + 1 >= length:
            raise SwathOutputError(f"dangling backslash in Swath TSV field: {field!r}")
        code = field[index + 1]
        if code in ESCAPES:
            out += ESCAPES[code]
            index += 2
        elif (
            code == ord("x")
            and index + 3 < length
            and field[index + 2] in HEX
            and field[index + 3] in HEX
        ):
            out.append(int(field[index + 2 : index + 4], 16))
            index += 4
        else:
            raise SwathOutputError(f"unknown escape in Swath TSV field: {field!r}")
    return bytes(out)


def _mtime(value: bytes | None) -> str | None:
    if value is None:
        return None
    match = TIMESTAMP_RE.fullmatch(value)
    if match is None:
        raise SwathOutputError(f"last_modified is not a Swath UTC timestamp: {value!r}")
    return match.group(1).decode("ascii") + "Z"


def _ascii(value: bytes | None, column: str) -> str | None:
    if value is None:
        return None
    try:
        return unescape(value).decode("ascii")
    except UnicodeDecodeError:
        raise SwathOutputError(f"{column} is not ASCII: {value!r}") from None


def _is_empty_stream(lines: Iterator[bytes], first: bytes) -> bool:
    """True for a 0-byte stream or a lone newline: no header and nothing after."""
    if first:
        return False
    return all(not line for line in lines)


class _Header:
    """Column positions read off the TSV header line, by name."""

    def __init__(self, line: bytes) -> None:
        names = line.split(b"\t")
        decoded = [name.decode("ascii", "replace") for name in names]
        if len(set(decoded)) != len(decoded):
            raise SwathOutputError(f"Swath TSV header repeats a column: {line!r}")
        missing = [name for name in CONTRACT_COLUMNS if name not in decoded]
        if missing:
            raise SwathOutputError(
                f"Swath TSV header lacks {', '.join(missing)} (no header line, or "
                f"--columns/--no-header output): {line[:200]!r}"
            )
        versions = sorted(VERSION_COLUMNS & set(decoded))
        if versions:
            raise SwathOutputError(
                f"Swath TSV carries version columns ({', '.join(versions)}): an "
                "--all-versions listing is not a current-object listing"
            )
        self.width = len(decoded)
        self.positions = tuple(decoded.index(name) for name in CONTRACT_COLUMNS)


def _text_lines(data: Any, mode: str) -> Iterator[bytes]:
    if mode not in COMPRESSED_MODES:
        yield from iter_lf_lines(data)
        return
    import zstandard

    source = io.BytesIO(data) if isinstance(data, bytes) else data
    head = source.read(4)
    if not head:
        yield b""
        return
    if head != b"\x28\xb5\x2f\xfd":
        raise SwathOutputError(f"{mode} input is not a Zstandard frame: {head!r}")
    stream = io.BufferedReader(_Prefixed(head, source))  # type: ignore[arg-type]
    reader = zstandard.ZstdDecompressor().stream_reader(stream, read_across_frames=True)
    yield from iter_lf_lines(reader)


class _Prefixed(io.RawIOBase):
    """A readable stream that replays ``head`` before the rest of ``source``."""

    def __init__(self, head: bytes, source: Any) -> None:
        self._head = head
        self._source = source

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        if self._head:
            size = min(len(buffer), len(self._head))
            buffer[:size] = self._head[:size]
            self._head = self._head[size:]
            return size
        chunk = self._source.read(len(buffer))
        buffer[: len(chunk)] = chunk
        return len(chunk)


def _tsv_rows(data: Any, mode: str) -> Iterator[list[bytes]]:
    """Yield each data row's fields, header checked and stripped."""
    lines = _text_lines(data, mode)
    first = next(lines, b"")
    if _is_empty_stream(lines, first):
        return
    header = _Header(first)
    pending_blank = False
    for number, line in enumerate(lines, start=2):
        if pending_blank:
            raise SwathOutputError(f"line {number - 1}: blank line inside Swath TSV")
        if not line:
            # The final split remainder after the last LF is empty; any other
            # blank line is not something Swath writes.
            pending_blank = True
            continue
        fields = line.split(b"\t")
        if len(fields) != header.width:
            raise SwathOutputError(
                f"line {number}: {len(fields)} fields where the header names {header.width}"
            )
        yield [fields[position] for position in header.positions]


def _tsv_record(fields: list[bytes]) -> Record:
    key, size, etag, last_modified, storage_class = (
        None if value == NULL else value for value in fields
    )
    if key is None:
        raise SwathOutputError("a Swath TSV row has a null key")
    return Record(
        key=unescape(key),
        size=_ascii(size, "size"),
        etag=_ascii(etag, "etag"),
        mtime=_mtime(last_modified),
        storage_class=_ascii(storage_class, "storage_class"),
    )


def _write(out: IO[bytes], records: Iterator[Record]) -> None:
    batch: list[bytes] = []
    for record in records:
        batch.append(record.to_line())
        if len(batch) >= FETCH_BATCH:
            out.write(RECORD_SEPARATOR.join(batch) + RECORD_SEPARATOR)
            batch.clear()
    if batch:
        out.write(RECORD_SEPARATOR.join(batch) + RECORD_SEPARATOR)


# --- dataset -----------------------------------------------------------------


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise SwathOutputError(f"duplicate JSON member {key!r}")
        result[key] = value
    return result


def _read_json(path: Path, what: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_bytes(), object_pairs_hook=_reject_duplicates)
    except FileNotFoundError:
        raise SwathOutputError(f"{what} is missing: {path}") from None
    except (OSError, ValueError) as exc:
        raise SwathOutputError(f"{what} is unreadable: {path}: {exc}") from None
    if not isinstance(value, dict):
        raise SwathOutputError(f"{what} is not a JSON object: {path}")
    return value


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SwathOutputError(message)


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def dataset_root(path: str) -> Path:
    """The dataset directory: ``path`` itself, or its ``listing`` child (a sink root)."""
    root = Path(path)
    if not (root / "manifest.json").exists() and (root / DATASET_NAME).is_dir():
        root = root / DATASET_NAME
    return root


class Part:
    def __init__(self, root: Path, entry: Any, index: int) -> None:
        where = f"manifest parts[{index}]"
        _require(isinstance(entry, dict), f"{where} is not an object")
        sliced = {"first_row", "file_rows"} & set(entry)
        _require(not sliced, f"{where} is a slice ({', '.join(sorted(sliced))})")
        path, rows, size, digest = (entry.get(name) for name in ("path", "rows", "bytes", "sha256"))
        _require(
            isinstance(path, str) and PART_PATH_RE.fullmatch(path) is not None,
            f"{where} path is not a safe relative path: {path!r}",
        )
        segments = path.split("/")
        _require(
            all(segment not in {".", ".."} for segment in segments)
            and segments[0].casefold() not in RESERVED_FIRST_SEGMENTS
            and segments[0].casefold() != "patches",
            f"{where} path is reserved or traverses: {path!r}",
        )
        _require(_int(rows) and rows >= 0, f"{where} rows is not a count: {rows!r}")
        _require(_int(size) and size >= 0, f"{where} bytes is not a size: {size!r}")
        _require(
            isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
            f"{where} sha256 is not 64 lowercase hex digits: {digest!r}",
        )
        self.path = root / path
        self.relative = path
        self.rows: int = rows
        self.bytes: int = size
        self.sha256: str = digest
        for name in ("min_key_base64", "max_key_base64"):
            if name in entry:
                try:
                    base64.b64decode(entry[name], validate=True)
                except (TypeError, ValueError):
                    raise SwathOutputError(f"{where} {name} is not base64") from None

    def check_file(self, *, digest: bool) -> None:
        try:
            info = os.lstat(self.path)
        except FileNotFoundError:
            raise SwathOutputError(
                f"part named by the manifest is missing: {self.relative}"
            ) from None
        _require(stat.S_ISREG(info.st_mode), f"part is not a regular file: {self.relative}")
        _require(
            info.st_size == self.bytes,
            f"part {self.relative} is {info.st_size} bytes; the manifest records {self.bytes}",
        )
        if digest:
            hasher = hashlib.sha256()
            with open(self.path, "rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    hasher.update(chunk)
            _require(
                hasher.hexdigest() == self.sha256,
                f"part {self.relative} does not hash to the manifest's sha256",
            )


def load_dataset(path: str, *, digest: bool) -> tuple[list[Part], int]:
    """Validate a dataset for normalization; return its parts and total rows."""
    root = dataset_root(path)
    _require(root.is_dir(), f"dataset directory is missing: {root}")
    for name in ("CURRENT", "manifests", "patches"):
        _require(
            not os.path.lexists(root / name),
            f"dataset has {name}: a refreshed dataset is not a fresh listing snapshot",
        )
    _require(
        not os.path.lexists(root / "error.json"),
        "dataset has error.json: the attempt did not commit a listing",
    )
    manifest = _read_json(root / "manifest.json", "manifest")
    _require(
        (manifest.get("format"), manifest.get("format_version"), manifest.get("draft_revision"))
        == ("seekparquet", 0, 1),
        "manifest is not SeekParquet format 0 draft revision 1: "
        f"{manifest.get('format')!r} {manifest.get('format_version')!r} "
        f"{manifest.get('draft_revision')!r}",
    )
    _require(
        manifest.get("schema_id") == SCHEMA_ID,
        f"manifest schema_id is {manifest.get('schema_id')!r}, not {SCHEMA_ID}",
    )
    key = manifest.get("key")
    _require(
        isinstance(key, dict) and key.get("column") == "key",
        f"manifest key column is not 'key': {key!r}",
    )
    extensions = manifest.get("extensions")
    swath = extensions.get("swath") if isinstance(extensions, dict) else None
    _require(isinstance(swath, dict), "manifest has no swath extension")
    _require(
        _int(swath.get("version")) and swath.get("version") == 1,
        f"swath extension version is {swath.get('version')!r}, not 1",
    )
    lineage = sorted({"initial_manifest_sha256", "refreshed_ranges"} & set(swath))
    _require(not lineage, f"manifest carries refresh lineage: {', '.join(lineage)}")
    source = swath.get("source")
    _require(
        isinstance(source, dict) and source.get("kind") == "s3",
        f"dataset source is not S3: {source!r}",
    )
    coverage = swath.get("coverage")
    _require(isinstance(coverage, dict), "manifest records no coverage")
    _require(coverage.get("complete") is True, "coverage is not complete")
    _require(
        coverage.get("stop_reason") == "end_of_scope",
        f"coverage stop_reason is {coverage.get('stop_reason')!r}, not end_of_scope",
    )
    _require(
        coverage.get("unreadable") == 0, f"coverage unreadable is {coverage.get('unreadable')!r}"
    )
    _require(coverage.get("filters") == [], f"listing was filtered: {coverage.get('filters')!r}")
    _require(
        coverage.get("exclusions") == [], f"listing has exclusions: {coverage.get('exclusions')!r}"
    )
    entries = manifest.get("parts")
    _require(isinstance(entries, list), "manifest parts is not a list")
    parts = [Part(root, entry, index) for index, entry in enumerate(entries)]
    relatives = [part.relative for part in parts]
    _require(len(set(relatives)) == len(relatives), "manifest names one part twice")
    for part in parts:
        part.check_file(digest=digest)
    total = sum(part.rows for part in parts)
    check_report(root.parent / RUN_REPORT_NAME, "list-dataset", total)
    return parts, total


TEXT_COMPRESSION = {"list-tsv": "none", "list-tsv-zst": "zstd"}
"""What ``output.text.compression`` says for each text mode's product."""


def check_report(path: Path, mode: str, rows: int) -> None:
    """Refuse unless Swath's run report says this exact listing completed.

    Exit 0 is not enough on its own: a text stream whose reader closes early
    exits 0 with ``status: stopped`` and ``stop_reason: downstream_closed``, and
    rows already written to a stream carry nothing that marks them incomplete.
    So the outcome must be the mode's success status (``written`` for text,
    ``committed`` for a dataset), class ``ok``, ``complete`` and
    ``end_of_scope``, and the mode's own output counter must equal the rows
    found: ``output.text.rows`` (data rows, header excluded) for text,
    ``output.rows_committed`` for a dataset. ``rows_emitted`` is not an output
    count and is never compared. For text, ``output.text.rows`` counts rows
    handed to the writer, not rows delivered (a reader that closed early saw 318
    counted with 0 bytes delivered), so it is compared only once the outcome
    says the text was ``written``.
    """
    report = _read_json(path, "run report")
    outcome = report.get("outcome")
    output = report.get("output")
    _require(
        isinstance(outcome, dict) and isinstance(output, dict),
        f"run report {path.name} has no outcome or output",
    )
    status = "committed" if mode in DATASET_MODES else "written"
    _require(
        outcome.get("status") == status
        and outcome.get("class") == "ok"
        and outcome.get("complete") is True
        and outcome.get("stop_reason") == "end_of_scope",
        f"run report outcome is not a complete {status} listing: status "
        f"{outcome.get('status')!r}, class {outcome.get('class')!r}, complete "
        f"{outcome.get('complete')!r}, stop_reason {outcome.get('stop_reason')!r}",
    )
    if mode in DATASET_MODES:
        _require(
            output.get("rows_retained") == 0 and not output.get("replaced"),
            "run report records retained rows or a replaced dataset: not one fresh attempt",
        )
        counter, reported = "output.rows_committed", output.get("rows_committed")
    else:
        text = output.get("text")
        _require(isinstance(text, dict), "run report has no output.text for a text mode")
        _require(
            text.get("format") == "tsv" and text.get("compression") == TEXT_COMPRESSION[mode],
            f"run report output.text is {text.get('format')!r}/{text.get('compression')!r}, "
            f"not tsv/{TEXT_COMPRESSION[mode]}",
        )
        counter, reported = "output.text.rows", text.get("rows")
    _require(
        _int(reported) and reported == rows,
        f"run report {counter} is {reported!r}; the listing holds {rows} rows",
    )


PART_QUERY = """
    SELECT "key",
           CAST("size" AS VARCHAR),
           "etag",
           strftime("last_modified" AT TIME ZONE 'UTC', '%Y-%m-%dT%H:%M:%SZ'),
           "storage_class"
    FROM read_parquet($path)
"""


def _footer_rows(connection: Any, part: Part) -> int:
    row = connection.execute(
        "SELECT sum(num_rows) FROM parquet_file_metadata($path)", {"path": str(part.path)}
    ).fetchone()
    return int(row[0]) if row is not None and row[0] is not None else 0


def _dataset_records(parts: list[Part]) -> Iterator[Any]:
    connection = connect()
    for part in parts:
        footer = _footer_rows(connection, part)
        _require(
            footer == part.rows,
            f"part {part.relative} holds {footer} rows; the manifest records {part.rows}",
        )
        if part.rows == 0:
            continue
        result = connection.execute(PART_QUERY, {"path": str(part.path)})
        while rows := result.fetchmany(FETCH_BATCH):
            yield from rows


def _dataset_line(row: Any) -> bytes:
    key, size, etag, mtime, storage_class = row
    if key is None:
        raise SwathOutputError("a dataset row has a null key")
    return Record(
        key=key.encode("utf-8") if isinstance(key, str) else key,
        size=size,
        etag=etag,
        mtime=mtime,
        storage_class=storage_class,
    ).to_line()


# --- entry points ------------------------------------------------------------


def count_rows(data: Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    """Bounded row count for the worker, without constructing contract records.

    Text modes count data lines after the checked header. The dataset mode is
    counted off the validated manifest and each part's Parquet footer; no row
    is read. Wherever the worker hands over its sink (``native_root``), the run
    report beside the product must agree — see :func:`check_report` — so a
    clean exit over an incomplete listing yields no count.
    """
    if mode in TEXT_MODES:
        rows = sum(1 for _fields in _tsv_rows(data, mode))
        if native_root:
            check_report(Path(native_root) / RUN_REPORT_NAME, mode, rows)
        return rows
    if mode in DATASET_MODES:
        parts, total = load_dataset(native_root, digest=False)
        connection = connect()
        for part in parts:
            footer = _footer_rows(connection, part)
            _require(
                footer == part.rows,
                f"part {part.relative} holds {footer} rows; the manifest records {part.rows}",
            )
        return total
    raise ValueError(f"unknown mode: {mode}")


def normalize(
    out: IO[bytes],
    data: Any,
    mode: str,
    prefix: str = "",
    dataset: str = "",
    config: Mapping[str, object] | None = None,
) -> int:
    if mode not in MODES:
        print(f"normalize.py: unknown mode {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    try:
        if mode in TEXT_MODES:
            _write(out, (_tsv_record(fields) for fields in _tsv_rows(data, mode)))
        else:
            parts, total = load_dataset(dataset, digest=True)
            emitted = 0
            batch: list[bytes] = []
            for row in _dataset_records(parts):
                batch.append(_dataset_line(row))
                emitted += 1
                if len(batch) >= FETCH_BATCH:
                    out.write(RECORD_SEPARATOR.join(batch) + RECORD_SEPARATOR)
                    batch.clear()
            if batch:
                out.write(RECORD_SEPARATOR.join(batch) + RECORD_SEPARATOR)
            _require(emitted == total, f"read {emitted} rows; the manifest records {total}")
    except (SwathOutputError, ContractViolation) as exc:
        print(f"normalize.py: {mode}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize,
        modes=MODES,
        prog="swath normalize",
        argv=argv,
        error_exit=UNKNOWN_MODE_EXIT,
        dataset_modes=DATASET_MODES,
    )


if __name__ == "__main__":
    sys.exit(main())
