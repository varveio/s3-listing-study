#!/usr/bin/env python3
"""normalize.py <mode> [prefix] — Swath v0.6.0 output adapter.

Reads one Swath ``list`` mode's native output and writes contract v2 on stdout,
one record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where null)

Every mode carries the S3 current-object row schema ``swath/s3-objects/v1``;
the contract takes five of its nine columns and ignores the owner and checksum
columns. Keys are FULL bucket keys in every mode; ``prefix`` (argv[2]) is the
listed prefix, and a key outside it is refused.

ONE VALIDATION, TWO ENTRY POINTS. ``count_rows`` (the worker, after the clock
stops) and ``normalize`` (the verifier) run the same pipeline over the same
bytes: every row is decoded and validated as a contract record in both, the
product is checked for truncation in both, and the run report is checked by
the same function wherever it can be reached. They can only differ where one
of them cannot see the report — see "The run report" below.

Text (``list-tsv`` on stdin, ``list-tsv-zst`` as the file Swath compressed).
TSV starts with one header line of column names; columns are located by NAME
from it (``docs/reference/text-rows.md`` @4428c7ce), and a header lacking a
contract column, or carrying a versions column, is refused. A field that is
exactly ``\\N`` is null (a null storage class stays null: no STANDARD is
invented). Swath escapes ``\\\\``, ``\\t``, ``\\n``, ``\\r`` and ``\\xHH``
(lowercase hex) inside a field; they are undone to the bytes they stand for,
and any other backslash sequence is refused rather than guessed at. A key that
unescapes to TAB, LF or CR is then refused at the contract's emit boundary —
never re-escaped into a key the bucket does not hold. Every record, the last
included, ends in LF: a product that stops mid-record is refused. A ``.zst``
product is decoded frame by frame; every frame must carry a content checksum,
verify against it, and end — a product that stops mid-frame is refused.

Empty input. A 0-byte stream (and, for the plain-text mode, a lone newline) is
an empty listing, exactly as for every other capsule. Swath itself always
writes the TSV header, even for zero rows; a stream with rows and no header is
refused.

mtime. Swath writes every time in UTC with six fraction digits
(``2026-01-01T00:00:00.123000Z``). Contract v2 has no sub-second field, so the
fraction is DROPPED (truncated, never rounded) and the instant restamped
``YYYY-MM-DDTHH:MM:SSZ``. That is exact for AWS S3, whose LastModified is
whole-second, and the same treatment every other capsule gives a fraction.

Dataset (``list-dataset``, ``--dataset DIR``). A SeekParquet dataset is the
parts its manifest names and nothing else (``docs/format/manifest.md``
@4428c7ce), so this reads ``manifest.json`` and refuses anything that is not a
fresh, complete, unfiltered snapshot of an S3 current-object listing written
by Swath 0.6.0: a refreshed dataset (``CURRENT``, ``manifests/``,
``patches/``) or a failed one (``error.json``); a manifest that is not exactly
SeekParquet format 0 draft revision 1 with a unique ``key`` declaration and
schema ``swath/s3-objects/v1``; a scope that contradicts its source; coverage
that is not complete, unfiltered and unexcluded; a part entry that is a slice,
an unsafe path, or lacks its key bounds; a part file whose size, SHA-256,
footer stamps, physical schema or row count disagree with the manifest; and
any row whose key is null, over 1,024 bytes, out of ascending order, outside
the part's bounds or outside the scope's prefix. Parts are read in manifest
order, each by its own path — never a glob over ``data/``.

The run report. Swath's ``--report`` (``swath-report.json`` at the sink root,
``docs/reference/run-report.md`` @4428c7ce) is the only record that a listing
finished: a stream whose reader closed early exits 0 and leaves a valid-looking
prefix of rows. :func:`check_report` requires the report to be Swath 0.6.0's,
for a fresh unfiltered listing of this schema in this mode, with a complete
outcome and exit 0, and to agree with the product: ``output.text.rows`` and
``output.text.bytes`` (delivered bytes, compressed) for text;
``output.rows_committed``, ``output.output_bytes``, the committed object
bytes, the source and the attempt (bound to the dataset's own ``run.json``)
for a dataset. The worker's ``count_rows`` always has the sink and always
requires the report. ``normalize`` requires it for a dataset (it sits beside
the dataset) and checks it for text whenever one sits beside the ``--input``
file; the verifier hands ``list-tsv`` a decompressed copy outside the sink,
where no report can be found, so for that one path the content checks above
are all that ``normalize`` can apply. That gap is the harness's, and is stated
in ``../docs/running.md``.

What these checks are, and are not. ``complete``, ``end_of_scope`` and the
row counters are Swath's own account of its run: for the S3 range engine
``complete`` is true on every run that returns without an error (claim
``coverage-complete-is-not-a-check`` in ``../data/claims.json``). They let this
adapter refuse a run Swath itself reports as stopped, filtered, resumed or
miscounted; they do not make an accepted listing complete.

The adapter runs on the HOST, AFTER the wrapper's clock stops.
"""

from __future__ import annotations

import base64
import binascii
import functools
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
from benchmark.runtime.duckdb_adapter import FETCH_BATCH, connect
from benchmark.runtime.normalizer_cli import build_parser, normalizer_main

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
SWATH_VERSION = "0.6.0"
"""The release this capsule pins; its reports and manifests say so."""

MAX_KEY_BYTES = 1024
"""``reader/schema.go:125`` (``maxObjectKeyBytes``) and ``:194`` (the
``swath/s3-objects/v1`` registration) @4428c7ce."""

CONTRACT_COLUMNS = ("key", "size", "etag", "last_modified", "storage_class")
"""The schema columns contract v2 takes, in contract order."""

VERSION_COLUMNS = frozenset({"version_id", "is_latest", "is_delete_marker"})
"""Present only under ``--all-versions`` (``swath/s3-versions/v1``)."""

NULL = b"\\N"
TIMESTAMP_RE = re.compile(
    rb"\A([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(\.[0-9]+)?Z\Z"
)
ESCAPES = {ord("\\"): b"\\", ord("t"): b"\t", ord("n"): b"\n", ord("r"): b"\r"}
HEX = frozenset(b"0123456789abcdef")
CHUNK = 1024 * 1024
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
ZSTD_MAX_FRAME_HEADER = 18

# ``docs/format/manifest.md`` @4428c7ce, "Read the selected entries": part paths
# are literal, root-relative and slash-separated; refuse an empty segment, ``.``,
# ``..``, a leading slash, backslash, U+0000-001F and U+007F, and (Swath) the
# case-folded reserved first segments.
PART_PATH_RE = re.compile(r"\A[^/\\\x00-\x1f\x7f]+(?:/[^/\\\x00-\x1f\x7f]+)*\Z")
RESERVED_FIRST_SEGMENTS = frozenset({"current", "manifest.json", "manifests", "patches"})

# ``docs/dataset.md`` @4428c7ce, "Footer stamps": every part declares these
# exactly once, with the canonical string values, matching the manifest.
FOOTER_STAMPS = {
    "seekparquet.format_version": "0",
    "seekparquet.draft_revision": "1",
    "seekparquet.schema_id": SCHEMA_ID,
    "seekparquet.key_column": "key",
    "seekparquet.key_unique": "true",
}

# ``reader/schema.go:128`` (``textKey``, required) and ``:134-143``
# (``s3Columns``, all nullable) @4428c7ce, with the physical types of
# ``docs/format/schemas.md`` "Schema registry": STRING is BYTE_ARRAY (STRING),
# int64 is INT64 unannotated or INT(64, signed), timestamp is INT64
# TIMESTAMP(MICROS, UTC). Unknown columns are ignored.
STRING, INT64, TIMESTAMP = "string", "int64", "timestamp"
REGISTERED_COLUMNS = {
    "key": (STRING, True),
    "size": (INT64, False),
    "last_modified": (TIMESTAMP, False),
    "etag": (STRING, False),
    "storage_class": (STRING, False),
    "owner_id": (STRING, False),
    "owner_display_name": (STRING, False),
    "checksum_algorithm": (STRING, False),
    "checksum_type": (STRING, False),
}

# Options whose presence makes a run something other than a fresh, complete,
# unfiltered current-object listing (``swath list --help`` v0.6.0).
FORBIDDEN_OPTIONS = frozenset(
    {
        "include",
        "exclude",
        "include-regex",
        "exclude-regex",
        "min-size",
        "max-size",
        "modified-since",
        "modified-until",
        "storage-class",
        "all-versions",
        "seed-from",
        "columns",
        "no-header",
        "overwrite",
        "s3-fetch-owner",
    }
)


class SwathOutputError(ValueError):
    """Native output this adapter refuses to normalize."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SwathOutputError(message)


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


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


def _check_key(key: bytes, prefix: bytes) -> None:
    """The row checks a key gets in every mode, beyond the contract's own."""
    _require(
        len(key) <= MAX_KEY_BYTES,
        f"key of {len(key)} bytes exceeds the S3 schema's {MAX_KEY_BYTES}: {key[:80]!r}…",
    )
    _require(key.startswith(prefix), f"key {key!r} lies outside the listed prefix {prefix!r}")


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


class _Header:
    """Column positions read off the TSV header line, by name."""

    def __init__(self, line: bytes) -> None:
        names = line.split(b"\t")
        decoded = [name.decode("ascii", "replace") for name in names]
        if len(set(decoded)) != len(decoded):
            raise SwathOutputError(f"Swath TSV header repeats a column: {line[:200]!r}")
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


class _Counting:
    """A reader over the raw product that counts the bytes it hands on."""

    def __init__(self, data: Any) -> None:
        self._source = io.BytesIO(data) if isinstance(data, bytes) else data
        self.count = 0

    def read(self, size: int) -> bytes:
        chunk: bytes = self._source.read(size)
        self.count += len(chunk)
        return chunk


def _plain_chunks(reader: _Counting) -> Iterator[bytes]:
    while chunk := reader.read(CHUNK):
        yield chunk


def _zstd_chunks(reader: _Counting) -> Iterator[bytes]:
    """Decode every Zstandard frame to its end, checksum verified.

    ``stream_reader`` returns what it decoded from a truncated final frame
    without complaint (a product missing its 4 checksum bytes decodes in full),
    so each frame is decoded with its own ``decompressobj`` and must reach
    ``eof``; libzstd verifies the XXH64 content checksum there, and a frame
    whose header declares none is refused.
    """
    import zstandard

    dctx = zstandard.ZstdDecompressor()
    pending = b""
    exhausted = False
    while True:
        while len(pending) < ZSTD_MAX_FRAME_HEADER and not exhausted:
            chunk = reader.read(CHUNK)
            exhausted = not chunk
            pending += chunk
        if not pending:
            return
        _require(
            pending[:4] == ZSTD_MAGIC,
            f"list-tsv-zst input is not a Zstandard frame: {pending[:4]!r}",
        )
        try:
            has_checksum = zstandard.get_frame_parameters(pending).has_checksum
        except zstandard.ZstdError as exc:
            raise SwathOutputError(f"Zstandard frame header is unreadable: {exc}") from None
        _require(has_checksum, "a Zstandard frame carries no content checksum")
        frame = dctx.decompressobj()
        feed = pending
        while True:
            try:
                decoded = frame.decompress(feed)
            except zstandard.ZstdError as exc:
                raise SwathOutputError(f"Zstandard frame does not decode: {exc}") from None
            if decoded:
                yield decoded
            if frame.eof:
                pending = frame.unused_data
                break
            feed = reader.read(CHUNK)
            if not feed:
                raise SwathOutputError("the Zstandard product ends inside a frame (truncated)")


def _lines(chunks: Iterator[bytes]) -> Iterator[bytes]:
    """LF-split lines, then the final remainder (``b""`` when the input ends in LF)."""
    buffered = b""
    for chunk in chunks:
        buffered += chunk
        *complete, buffered = buffered.split(b"\n")
        yield from complete
    yield buffered


class TextProduct:
    """One text product, decoded and validated once, row by row.

    ``records()`` is the only path from bytes to rows, for counting and for
    normalizing alike; ``size`` is the product's byte length once read.
    """

    def __init__(self, data: Any, mode: str, prefix: str) -> None:
        self._reader = _Counting(data)
        self._mode = mode
        self._prefix = prefix.encode("utf-8")

    @property
    def size(self) -> int:
        return self._reader.count

    def records(self) -> Iterator[Record]:
        chunks = (
            _zstd_chunks(self._reader)
            if self._mode in COMPRESSED_MODES
            else _plain_chunks(self._reader)
        )
        lines = _lines(chunks)
        first = next(lines, b"")
        if not first:
            # A 0-byte product, or a lone LF: an empty listing, nothing after it.
            _require(all(not line for line in lines), "Swath TSV starts with a blank line")
            return
        header = _Header(first)
        terminated = False
        previous: bytes | None = None
        for number, line in enumerate(lines, start=2):
            _require(not terminated, f"line {number - 1}: blank line inside Swath TSV")
            if not line:
                terminated = True
                continue
            record = self._record(line, header, number)
            # Swath emits unique keys in ascending byte order
            # (``docs/output.md`` @4428c7ce; the schema's keys are unique).
            _require(
                previous is None or previous < record.key,
                f"line {number}: key {record.key!r} does not sort after {previous!r}",
            )
            previous = record.key
            yield record
        _require(
            terminated,
            "the last Swath TSV record has no terminating LF: the product was cut short",
        )

    def _record(self, line: bytes, header: _Header, number: int) -> Record:
        fields = line.split(b"\t")
        _require(
            len(fields) == header.width,
            f"line {number}: {len(fields)} fields where the header names {header.width}",
        )
        key, size, etag, last_modified, storage_class = (
            None if fields[position] == NULL else fields[position] for position in header.positions
        )
        _require(key is not None, f"line {number}: a Swath TSV row has a null key")
        assert key is not None
        decoded = unescape(key)
        _check_key(decoded, self._prefix)
        try:
            return Record(
                key=decoded,
                size=_ascii(size, "size"),
                etag=_ascii(etag, "etag"),
                mtime=_mtime(last_modified),
                storage_class=_ascii(storage_class, "storage_class"),
            )
        except ContractViolation as exc:
            exc.line_number = number
            raise


# --- the run report ----------------------------------------------------------

TEXT_PRODUCT = {
    "list-tsv": ("-", "none"),
    "list-tsv-zst": (f"/{DATASET_NAME}.tsv.zst", "zstd"),
}
"""Per text mode: what ``output.text.destination`` is (or ends with) and its
``output.text.compression``."""


def _options(argv: list[Any]) -> dict[str, list[str]]:
    options: dict[str, list[str]] = {}
    for token in argv:
        _require(isinstance(token, str), f"run report argv holds a non-string: {token!r}")
        if token.startswith("--"):
            name, _, value = token[2:].partition("=")
            options.setdefault(name, []).append(value)
    return options


def check_report(
    path: Path,
    mode: str,
    rows: int,
    *,
    product_bytes: int | None = None,
    dataset: Dataset | None = None,
) -> None:
    """Refuse unless Swath's run report says this exact listing completed.

    Fields are those of report version 1 (``docs/reference/run-report.md``
    @4428c7ce). ``rows_emitted`` is not an output count and is never compared;
    ``output.text.rows`` counts rows handed to the writer (a reader that closed
    early left 318 rows and 0 bytes), so it is compared only once the outcome
    says ``written``, and ``output.text.bytes`` — bytes delivered, after
    compression (``internal/inventory/report.go:434``) — must equal the
    product's length.
    """
    report = _read_json(path, "run report")
    where = f"run report {path.name}"
    _require(report.get("report_version") == 1, f"{where}: report_version is not 1")
    build = report.get("build")
    _require(
        isinstance(build, dict)
        and build.get("tool") == "swath"
        and build.get("version") == SWATH_VERSION,
        f"{where}: not written by swath {SWATH_VERSION}: {build!r}",
    )
    outcome = report.get("outcome")
    output = report.get("output")
    invocation = report.get("invocation")
    _require(
        isinstance(outcome, dict) and isinstance(output, dict) and isinstance(invocation, dict),
        f"{where} has no outcome, output or invocation",
    )
    status = "committed" if mode in DATASET_MODES else "written"
    _require(
        outcome.get("status") == status
        and outcome.get("class") == "ok"
        and outcome.get("complete") is True
        and outcome.get("stop_reason") == "end_of_scope"
        and outcome.get("unreadable") == 0
        and outcome.get("exit_code") == 0,
        f"{where} outcome is not a complete {status} listing: status "
        f"{outcome.get('status')!r}, class {outcome.get('class')!r}, complete "
        f"{outcome.get('complete')!r}, stop_reason {outcome.get('stop_reason')!r}, "
        f"unreadable {outcome.get('unreadable')!r}, exit_code {outcome.get('exit_code')!r}",
    )
    # A fresh, unfiltered current-object listing of S3, in this mode.
    _require(
        invocation.get("schema_id") == SCHEMA_ID,
        f"{where} invocation.schema_id is {invocation.get('schema_id')!r}",
    )
    _require(not invocation.get("resume"), f"{where} records a resumed run")
    _require(
        invocation.get("narrowing") is None and invocation.get("prior") is None,
        f"{where} records include-narrowing or a seed",
    )
    source = invocation.get("source")
    _require(
        isinstance(source, str) and source.startswith("s3://"),
        f"{where} invocation.source is not an S3 address: {source!r}",
    )
    argv = invocation.get("argv")
    _require(isinstance(argv, list) and argv[:1] == ["list"], f"{where} is not a `list` run")
    assert isinstance(argv, list)
    options = _options(argv)
    forbidden = sorted(FORBIDDEN_OPTIONS & set(options))
    _require(not forbidden, f"{where} argv carries {', '.join(forbidden)}")
    reports = options.get("report", [])
    _require(
        len(reports) == 1 and reports[0].endswith(f"/{RUN_REPORT_NAME}"),
        f"{where} argv does not name {RUN_REPORT_NAME} as its report: {reports!r}",
    )
    _require(
        output.get("rows_filtered") == 0
        and output.get("rows_retained") == 0
        and not output.get("replaced"),
        f"{where} records filtered or retained rows, or a replaced dataset: not one fresh "
        f"unfiltered attempt (rows_filtered {output.get('rows_filtered')!r}, rows_retained "
        f"{output.get('rows_retained')!r})",
    )
    outputs = options.get("output", [])
    if mode in DATASET_MODES:
        _require(dataset is not None, "a dataset report is checked against its dataset")
        assert dataset is not None
        _require(
            outputs == [invocation.get("out")]
            and str(invocation.get("out")).endswith(f"/{DATASET_NAME}"),
            f"{where} does not write the {DATASET_NAME} dataset: {outputs!r}",
        )
        _require(
            source == dataset.source_uri,
            f"{where} lists {source!r}; the dataset records {dataset.source_uri!r}",
        )
        run = _read_json(dataset.root / "run.json", "dataset run.json")
        attempt = report.get("attempt")
        _require(
            isinstance(attempt, dict)
            and isinstance(attempt.get("id"), str)
            and attempt == run.get("attempt")
            and report.get("run") == run.get("run"),
            f"{where} is not the attempt that committed this dataset (its run.json)",
        )
        counters = (
            ("output.rows_committed", output.get("rows_committed"), rows),
            ("output.output_bytes", output.get("output_bytes"), dataset.part_bytes),
            (
                "output.committed_object_bytes",
                output.get("committed_object_bytes"),
                dataset.committed_object_bytes,
            ),
        )
    else:
        text = output.get("text")
        _require(isinstance(text, dict), f"{where} has no output.text for a text mode")
        assert isinstance(text, dict)
        destination, compression = TEXT_PRODUCT[mode]
        _require(
            text.get("format") == "tsv"
            and text.get("compression") == compression
            and isinstance(text.get("destination"), str)
            and (
                text["destination"] == destination
                if destination == "-"
                else text["destination"].endswith(destination)
            )
            and outputs == [text.get("destination")],
            f"{where} output.text is {text.get('format')!r}/{text.get('compression')!r} to "
            f"{text.get('destination')!r}, not tsv/{compression} to {destination!r}",
        )
        counters = (("output.text.rows", text.get("rows"), rows),)
        if product_bytes is not None:
            counters += (("output.text.bytes", text.get("bytes"), product_bytes),)
    for counter, reported, found in counters:
        _require(
            _int(reported) and reported == found,
            f"{where} {counter} is {reported!r}; the product holds {found}",
        )


# --- dataset -----------------------------------------------------------------


def dataset_root(path: str) -> Path:
    """The dataset directory: ``path`` itself, or its ``listing`` child (a sink root)."""
    root = Path(path)
    if not (root / "manifest.json").exists() and (root / DATASET_NAME).is_dir():
        root = root / DATASET_NAME
    return root


def _base64_key(entry: dict[str, Any], name: str, where: str) -> bytes:
    value = entry.get(name)
    _require(isinstance(value, str), f"{where} {name} is missing")
    try:
        key = base64.b64decode(value, validate=True)
    except (TypeError, ValueError, binascii.Error):
        raise SwathOutputError(f"{where} {name} is not base64") from None
    _require(
        base64.b64encode(key).decode("ascii") == value,
        f"{where} {name} is not canonical standard base64",
    )
    _require(0 < len(key) <= MAX_KEY_BYTES, f"{where} {name} is not a key of the schema")
    return key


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
            and segments[0].casefold() not in RESERVED_FIRST_SEGMENTS,
            f"{where} path is reserved or traverses: {path!r}",
        )
        # A committed part holds rows: an empty listing has no parts at all.
        _require(_int(rows) and rows > 0, f"{where} rows is not a positive count: {rows!r}")
        _require(_int(size) and size > 0, f"{where} bytes is not a size: {size!r}")
        _require(
            isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
            f"{where} sha256 is not 64 lowercase hex digits: {digest!r}",
        )
        self.min_key = _base64_key(entry, "min_key_base64", where)
        self.max_key = _base64_key(entry, "max_key_base64", where)
        _require(self.min_key <= self.max_key, f"{where} min key sorts after its max key")
        self.path = root / path
        self.relative = path
        self.rows: int = rows
        self.bytes: int = size
        self.sha256: str = digest

    def check_file(self) -> None:
        """Size and SHA-256 of the whole file, read in bounded chunks."""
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
        hasher = hashlib.sha256()
        with open(self.path, "rb") as handle:
            for chunk in iter(lambda: handle.read(CHUNK), b""):
                hasher.update(chunk)
        _require(
            hasher.hexdigest() == self.sha256,
            f"part {self.relative} does not hash to the manifest's sha256",
        )

    def check_footer(self, connection: Any) -> None:
        """Footer stamps, registered physical schema and row count."""
        path = {"path": str(self.path)}
        stamps: dict[str, list[str]] = {}
        for key, value in connection.execute(
            "SELECT key, value FROM parquet_kv_metadata($path)", path
        ).fetchall():
            name = bytes(key).decode("utf-8", "replace")
            if name.startswith("seekparquet."):
                stamps.setdefault(name, []).append(bytes(value).decode("utf-8", "replace"))
        expected = {name: [value] for name, value in FOOTER_STAMPS.items()}
        _require(
            {name: stamps.get(name) for name in FOOTER_STAMPS} == expected,
            f"part {self.relative} footer stamps are not exactly {FOOTER_STAMPS}: {stamps}",
        )
        columns: dict[str, tuple[Any, ...]] = {}
        for row in connection.execute(
            "SELECT name, type, repetition_type, num_children, converted_type, logical_type "
            "FROM parquet_schema($path)",
            path,
        ).fetchall()[1:]:
            _require(row[0] not in columns, f"part {self.relative} repeats column {row[0]!r}")
            columns[row[0]] = row
        for name, (kind, required) in REGISTERED_COLUMNS.items():
            _require(name in columns, f"part {self.relative} lacks registered column {name!r}")
            _, physical, repetition, children, converted, logical = columns[name]
            logical = str(logical or "")
            _require(
                children is None and repetition in {"REQUIRED", "OPTIONAL"},
                f"part {self.relative} column {name!r} is nested or repeated",
            )
            _require(
                not required or repetition == "REQUIRED",
                f"part {self.relative} column {name!r} is not physically required",
            )
            if kind == STRING:
                typed = physical == "BYTE_ARRAY" and (
                    converted == "UTF8" or logical.startswith("StringType")
                )
            elif kind == INT64:
                typed = (
                    physical == "INT64"
                    and converted in {None, "INT_64"}
                    and ("isSigned=1" in logical or not logical)
                )
            else:
                typed = (
                    physical == "INT64"
                    and logical.startswith("TimestampType")
                    and "isAdjustedToUTC=1" in logical
                    and "MICROS=MicroSeconds()" in logical
                )
            _require(typed, f"part {self.relative} column {name!r} is not {kind}: {columns[name]}")
        row = connection.execute(
            "SELECT sum(num_rows) FROM parquet_file_metadata($path)", path
        ).fetchone()
        footer = int(row[0]) if row is not None and row[0] is not None else 0
        _require(
            footer == self.rows,
            f"part {self.relative} holds {footer} rows; the manifest records {self.rows}",
        )


class Dataset:
    """A validated fresh listing snapshot, its parts and its run report."""

    def __init__(self, path: str) -> None:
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
        # A run that dies before its commit leaves parts and no manifest: there
        # is no dataset (``docs/format/manifest.md``, "What is in a dataset").
        manifest = _read_json(root / "manifest.json", "manifest")
        _require(
            manifest.get("format") == "seekparquet"
            and _int(manifest.get("format_version"))
            and manifest.get("format_version") == 0
            and _int(manifest.get("draft_revision"))
            and manifest.get("draft_revision") == 1,
            "manifest is not SeekParquet format 0 draft revision 1: "
            f"{manifest.get('format')!r} {manifest.get('format_version')!r} "
            f"{manifest.get('draft_revision')!r}",
        )
        _require(
            manifest.get("schema_id") == SCHEMA_ID,
            f"manifest schema_id is {manifest.get('schema_id')!r}, not {SCHEMA_ID}",
        )
        # ``swath/s3-objects/v1`` keys are unique (``docs/format/schemas.md``,
        # ``reader/schema.go:194``); ``reader/schema_check.go:56`` refuses a
        # declaration that disagrees.
        key = manifest.get("key")
        _require(
            isinstance(key, dict) and key.get("column") == "key" and key.get("unique") is True,
            f"manifest key declaration is not {{'column': 'key', 'unique': true}}: {key!r}",
        )
        extensions = manifest.get("extensions")
        swath = extensions.get("swath") if isinstance(extensions, dict) else None
        _require(isinstance(swath, dict), "manifest has no swath extension")
        assert isinstance(swath, dict)
        _require(
            _int(swath.get("version")) and swath.get("version") == 1,
            f"swath extension version is {swath.get('version')!r}, not 1",
        )
        written_by = swath.get("written_by")
        _require(
            isinstance(written_by, dict)
            and written_by.get("tool") == "swath"
            and written_by.get("version") == SWATH_VERSION,
            f"manifest was not written by swath {SWATH_VERSION}: {written_by!r}",
        )
        lineage = sorted({"initial_manifest_sha256", "refreshed_ranges"} & set(swath))
        _require(not lineage, f"manifest carries refresh lineage: {', '.join(lineage)}")
        self.source_uri, self.prefix = self._scope(swath)
        coverage = swath.get("coverage")
        _require(isinstance(coverage, dict), "manifest records no coverage")
        assert isinstance(coverage, dict)
        _require(coverage.get("complete") is True, "coverage is not complete")
        _require(
            coverage.get("stop_reason") == "end_of_scope",
            f"coverage stop_reason is {coverage.get('stop_reason')!r}, not end_of_scope",
        )
        _require(
            coverage.get("unreadable") == 0,
            f"coverage unreadable is {coverage.get('unreadable')!r}",
        )
        _require(
            coverage.get("filters") == [], f"listing was filtered: {coverage.get('filters')!r}"
        )
        _require(
            coverage.get("exclusions") == [],
            f"listing has exclusions: {coverage.get('exclusions')!r}",
        )
        committed = swath.get("committed_object_bytes")
        _require(_int(committed), f"manifest committed_object_bytes is {committed!r}")
        self.committed_object_bytes: int = committed
        entries = manifest.get("parts")
        _require(isinstance(entries, list), "manifest parts is not a list")
        assert isinstance(entries, list)
        self.parts = [Part(root, entry, index) for index, entry in enumerate(entries)]
        relatives = [part.relative for part in self.parts]
        _require(len(set(relatives)) == len(relatives), "manifest names one part twice")
        for previous, part in zip(self.parts, self.parts[1:], strict=False):
            _require(
                previous.max_key < part.min_key,
                f"part {part.relative} does not start after {previous.relative} ends",
            )
        for part in self.parts:
            part.check_file()
        self.root = root
        self.rows = sum(part.rows for part in self.parts)
        self.part_bytes = sum(part.bytes for part in self.parts)
        check_report(root.parent / RUN_REPORT_NAME, "list-dataset", self.rows, dataset=self)

    @staticmethod
    def _scope(swath: dict[str, Any]) -> tuple[str, bytes]:
        """The listed address and prefix, consistent with each other
        (``docs/format/swath-metadata.md`` @4428c7ce: ``whole`` omits the
        empty prefix; ``prefix`` starts every key)."""
        source, scope = swath.get("source"), swath.get("scope")
        _require(
            isinstance(source, dict) and source.get("kind") == "s3",
            f"dataset source is not S3: {source!r}",
        )
        _require(isinstance(scope, dict), "manifest records no scope")
        assert isinstance(source, dict) and isinstance(scope, dict)
        container, uri = source.get("container"), source.get("uri")
        _require(
            isinstance(container, str) and container != "" and isinstance(uri, str),
            f"dataset source has no bucket or address: {source!r}",
        )
        prefix = scope.get("prefix")
        if scope.get("kind") == "whole":
            _require(prefix is None, f"a whole-bucket scope carries a prefix: {prefix!r}")
            expected, prefix = f"s3://{container}", ""
        else:
            _require(
                scope.get("kind") == "prefix" and isinstance(prefix, str) and prefix != "",
                f"dataset scope is neither whole nor a prefix: {scope!r}",
            )
            expected = f"s3://{container}/{prefix}"
        _require(uri == expected, f"dataset source {uri!r} contradicts its scope ({expected!r})")
        return uri, prefix.encode("utf-8")

    def records(self, prefix: str) -> Iterator[Record]:
        """Every row, in manifest order, validated; one bounded batch at a time."""
        listed = prefix.encode("utf-8")
        connection = connect()
        connection.execute("SET TimeZone = 'UTC'")
        previous: bytes | None = None
        emitted = 0
        for part in self.parts:
            try:
                part.check_footer(connection)
                result = connection.execute(PART_QUERY, {"path": str(part.path)})
            except SwathOutputError:
                raise
            except Exception as exc:  # DuckDB's error classes are not importable here
                raise SwathOutputError(f"part {part.relative} is unreadable: {exc}") from None
            first: bytes | None = None
            while rows := result.fetchmany(FETCH_BATCH):
                for key, size, etag, mtime, storage_class in rows:
                    _require(key is not None, f"part {part.relative} has a null key")
                    raw = key.encode("utf-8") if isinstance(key, str) else bytes(key)
                    _check_key(raw, self.prefix)
                    _check_key(raw, listed)
                    _require(
                        previous is None or previous < raw,
                        f"part {part.relative}: key {raw!r} does not sort after {previous!r}",
                    )
                    if first is None:
                        first = raw
                    previous = raw
                    emitted += 1
                    yield Record(
                        key=raw, size=size, etag=etag, mtime=mtime, storage_class=storage_class
                    )
            _require(
                first == part.min_key and previous == part.max_key,
                f"part {part.relative} rows run {first!r}..{previous!r}; the manifest "
                f"bounds are {part.min_key!r}..{part.max_key!r}",
            )
        _require(emitted == self.rows, f"read {emitted} rows; the manifest records {self.rows}")


PART_QUERY = """
    SELECT "key",
           CAST("size" AS VARCHAR),
           "etag",
           strftime("last_modified" AT TIME ZONE 'UTC', '%Y-%m-%dT%H:%M:%SZ'),
           "storage_class"
    FROM read_parquet($path)
"""


# --- entry points ------------------------------------------------------------


def _text_report(product: TextProduct, mode: str, rows: int, report: Path | None) -> None:
    if report is not None:
        check_report(report, mode, rows, product_bytes=product.size)


def _records(
    data: Any, mode: str, prefix: str, sink: Path | None, *, require_report: bool
) -> Iterator[Record]:
    """The one pipeline both entry points run: rows, then the report check."""
    if mode in TEXT_MODES:
        product = TextProduct(data, mode, prefix)
        rows = 0
        for record in product.records():
            rows += 1
            yield record
        report = None if sink is None else sink / RUN_REPORT_NAME
        if report is not None and not require_report and not report.exists():
            report = None
        _text_report(product, mode, rows, report)
        return
    _require(sink is not None, "a dataset is read from its directory")
    assert sink is not None
    yield from Dataset(str(sink)).records(prefix)


def count_rows(data: Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    """The worker's row count: the normalizer's own pipeline, with no output.

    Every row is decoded and validated exactly as ``normalize`` does, so a
    product one refuses the other refuses. Given the sink (``native_root``), the
    run report is required in every mode.
    """
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    sink = Path(native_root) if native_root else None
    return sum(1 for _record in _records(data, mode, prefix, sink, require_report=True))


def _write(out: IO[bytes], records: Iterator[Record]) -> None:
    batch: list[bytes] = []
    for record in records:
        batch.append(record.to_line())
        if len(batch) >= FETCH_BATCH:
            out.write(RECORD_SEPARATOR.join(batch) + RECORD_SEPARATOR)
            batch.clear()
    if batch:
        out.write(RECORD_SEPARATOR.join(batch) + RECORD_SEPARATOR)


def normalize(
    out: IO[bytes],
    data: Any,
    mode: str,
    prefix: str = "",
    dataset: str = "",
    config: Mapping[str, object] | None = None,
    report_dir: Path | None = None,
) -> int:
    """Write contract records; ``report_dir`` is where a text product's report
    may sit (the ``--input`` file's directory), checked when one is there."""
    if mode not in MODES:
        print(f"normalize.py: unknown mode {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    sink = Path(dataset) if mode in DATASET_MODES else report_dir
    try:
        _write(out, _records(data, mode, prefix, sink, require_report=mode in DATASET_MODES))
    except (SwathOutputError, ContractViolation) as exc:
        print(f"normalize.py: {mode}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parsed, _ = build_parser("swath normalize", MODES, UNKNOWN_MODE_EXIT).parse_known_args(argv)
    report_dir = Path(parsed.input).resolve().parent if parsed.input else None
    return normalizer_main(
        functools.partial(normalize, report_dir=report_dir),
        modes=MODES,
        prog="swath normalize",
        argv=argv,
        error_exit=UNKNOWN_MODE_EXIT,
        dataset_modes=DATASET_MODES,
    )


if __name__ == "__main__":
    sys.exit(main())
