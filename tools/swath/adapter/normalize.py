#!/usr/bin/env python3
"""normalize.py <mode> [prefix] — Swath v0.6.0 output adapter.

Reads one Swath ``list`` mode's native output and writes contract v2 on stdout,
one record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where null)

Every mode carries the S3 current-object row schema ``swath/s3-objects/v1``;
the contract takes five of its nine columns. Keys are FULL bucket keys in every
mode; ``prefix`` (argv[2]) is the listed prefix the harness asked for, and the
product must be a listing of exactly that prefix.

BOUNDARY. ``normalize`` accepts a product when every row is representable as
a contract row and the product passes every check it can make: its own format,
the requested prefix, and Swath's report for the attempt where that report is
beside it. It refuses the inconsistencies those checks detect, and it also
refuses some products Swath writes legitimately (a key holding a TAB, a time
whose year the contract cannot spell). It does not establish that a listing
is complete, it cannot tell apart products whose recorded facts coincide, and
it is no defence against a product crafted to be consistent.

TWO ENTRY POINTS. ``normalize`` (the verifier) decodes and validates every
row as a contract record, checks the product for truncation, and checks the
run report wherever it can be reached. ``count_rows`` (the worker, after the
clock stops) runs that same per-row pipeline for the two text modes, so for
text the two accept and refuse alike, except where "The run report" below
says. For a dataset ``count_rows`` does not read rows: it counts the parts the
manifest names from their Parquet metadata and checks that cardinality against
the manifest and the run report (:meth:`Dataset.count`). Row-level validation
of a dataset is the verifier's alone, so a dataset the count accepts can still
be refused by ``normalize``.

Text (``list-tsv``, ``list-tsv-zst``). TSV starts with one header line of
column names; columns are located by NAME from it (``docs/reference/text-rows.md``
@4428c7ce), and a header lacking a contract column, or carrying a versions
column, is refused. A field that is exactly ``\\N`` is null (a null storage
class stays null: no STANDARD is invented). Swath escapes ``\\\\``, ``\\t``,
``\\n``, ``\\r`` and ``\\xHH`` (lowercase hex) inside a field; every field of
every row, projected or not, must use only those, and the projected ones are
undone to the bytes they stand for. A key that unescapes to TAB, LF or CR is
refused at the contract's emit boundary — never re-escaped into a key the
bucket does not hold. Every record, the last included, ends in LF; keys ascend
strictly; times are valid UTC instants with exactly six fraction digits. A
``.zst`` product is decoded frame by frame; every frame must declare a content
checksum, verify against it, and end.

Empty input. A 0-byte stream (and, for the plain-text mode, a lone newline) is
an empty listing, exactly as for every other capsule. Swath itself always
writes the TSV header, even for zero rows.

mtime. Swath writes every time in UTC with six fraction digits. Contract v2 has
no sub-second field, so the fraction is DROPPED (truncated, never rounded) and
the instant restamped ``YYYY-MM-DDTHH:MM:SSZ``, exact for AWS S3, whose
LastModified is whole-second, and the treatment every other capsule gives a
fraction.

Dataset (``list-dataset``). A SeekParquet dataset is the parts its manifest
names and nothing else (``docs/format/manifest.md`` @4428c7ce). This reads the
fresh, local, draft-1 snapshot Swath 0.6.0 commits and refuses anything else:
a refreshed or failed dataset; a manifest outside the format's exact member
sets and integer types (``docs/dataset.md``, "Layer" table and the paragraph
after it); a scope other than the requested prefix; coverage that is not
complete, unfiltered and unexcluded; parts not named ``data/part-NNNNN.parquet``
densely from 0; a part whose size, SHA-256, footer stamps, top-level
registered schema or row count disagree; and any row whose key is null, over
1,024 bytes, out of ascending order or outside its part's bounds. Those are
``normalize``'s checks (:meth:`Dataset.records`): each part is copied, while
it is hashed, into a private temporary directory and read from that copy with
Hive partitioning and the other discovery options off, so DuckDB never sees a
dataset path. The worker's count checks the manifest, the scope, the
coverage, the part names and sizes and the run report the same way, then
reads only Parquet metadata, through a symlink with a fixed name
(:meth:`Dataset.count`); it neither hashes parts nor reads rows.

The run report. Swath's ``--report`` (``swath-report.json`` at the sink root,
``docs/reference/run-report.md`` @4428c7ce) is the only record that a listing
finished: when a stream's error is detected as a broken pipe the run is
``stopped`` and exits 0 if the report write succeeds (claim
``stdout-close-exit-0``), leaving a valid-looking prefix of rows.
:func:`check_report` requires it to be Swath 0.6.0's report of a fresh,
complete, unfiltered listing of exactly the requested prefix in this mode, with
exit 0 and its row accounting reconciled, and to agree with the
product (rows and delivered bytes for text; rows, parts, bytes, source, times
and the dataset's own ``run.json`` for a dataset). The worker's
``count_rows`` always has the sink and always requires it. ``normalize``
requires it for a dataset and for a ``list-tsv-zst`` file (both sit beside it
in the sink the verifier stages); for ``list-tsv`` it checks one beside the
``--input`` file when there is one, because the verifier hands that mode a
decompressed copy outside the sink, where no report can be found. That one
path, a ``list-tsv`` product with no report beside it, is where counting and
normalizing a text product can differ; ``../docs/running.md`` states the
consequence. For a dataset they also differ wherever only row-level
validation can see a defect (TWO ENTRY POINTS, above).

What these checks are, and are not. ``complete``, ``end_of_scope`` and the
row counters are Swath's own account of its run. In the range engine's source
coverage ``complete`` is the absence of a ``--max-keys`` truncation, not a
completeness verification, and the run's final accounting can override it
(it clears it for outcomes other than OK and incomplete, and a detected stdout
broken pipe sets it false); claim ``coverage-complete-is-not-a-check`` in
``../data/claims.json``. They let this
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
import tempfile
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
REPORT_REQUIRED_BESIDE_INPUT = frozenset({"list-tsv-zst"})
"""Text modes whose product the verifier stages in the sink, beside its report."""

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
    r"\A(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})\.(\d{6})Z\Z", re.ASCII
)
"""``docs/reference/text-rows.md:28`` @4428c7ce: every time in UTC with six
fraction digits; the report and manifest times are written the same way
(``docs/reference/run-report.md``, "Identity and invocation")."""
ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
"""``attempt.id`` and ``run.id``: random 128-bit hex (``run-report.md``)."""
ESCAPES = {ord("\\"): b"\\", ord("t"): b"\t", ord("n"): b"\n", ord("r"): b"\r"}
HEX = frozenset(b"0123456789abcdef")
CHUNK = 1024 * 1024
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
ZSTD_MAX_FRAME_HEADER = 18

# The fresh local writer's part names (``docs/format/manifest.md`` @4428c7ce,
# "Read the selected entries": ``data/part-00000.parquet`` upward, at most
# 100,000 parts). What keeps the file read the file hashed is the private
# staging in :meth:`Dataset.records`, not these names.
PART_PATH = "data/part-{:05d}.parquet"
MAX_PARTS = 100_000

# ``docs/dataset.md`` @4428c7ce: only SeekParquet's defined members at the top
# level, in ``key`` and in each part entry; these are the sets a fresh draft-1
# snapshot carries (``docs/format/manifest.md``, "Read the selected entries").
MANIFEST_MEMBERS = frozenset(
    {"format", "format_version", "draft_revision", "schema_id", "key", "parts", "extensions"}
)
KEY_MEMBERS = frozenset({"column", "unique"})
PART_MEMBERS = frozenset({"path", "rows", "bytes", "min_key_base64", "max_key_base64", "sha256"})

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
# ``docs/format/schemas.md`` "Schema registry": top-level, non-repeated;
# STRING is BYTE_ARRAY (STRING), int64 is INT64 unannotated or INT(64, signed),
# timestamp is INT64 TIMESTAMP(MICROS, UTC). Unknown columns are ignored
# (``reader/schema_check.go:64-97``) unless their name collides with a
# registered one under case folding, which the SQL reader would confuse.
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


def _count(value: Any) -> bool:
    return _int(value) and value >= 0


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


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


# Calendar arithmetic in the proleptic Gregorian calendar Go's ``time`` uses,
# without ``datetime``, whose years start at 1: Swath converts an S3
# ``LastModified`` with any offset to UTC (``internal/source/s3/client/xml.go:989-1003``)
# and formats the result with Go's time layout (``internal/textout/textout.go:349-353``),
# so a product can carry year 0000, and also -0001 or 10000 when an offset
# carries the instant past either end. Contract v2's four-digit year represents
# 0000-01-01T00:00:00Z to 9999-12-31T23:59:59.999999Z; a time outside that span
# is refused, as the early-times observation shows the release binary can
# produce.
MICROS_PER_DAY = 86_400_000_000


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _days_from_civil(year: int, month: int, day: int) -> int:
    """Days since 1970-01-01 (H. Hinnant's ``days_from_civil``)."""
    year -= month <= 2
    era = year // 400
    yoe = year - era * 400
    doy = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(days: int) -> tuple[int, int, int]:
    """The inverse of :func:`_days_from_civil`."""
    days += 719468
    era = days // 146097
    doe = days - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + (3 if mp < 10 else -9)
    return yoe + era * 400 + (month <= 2), month, day


MIN_MICROS = _days_from_civil(0, 1, 1) * MICROS_PER_DAY
MAX_MICROS = _days_from_civil(10000, 1, 1) * MICROS_PER_DAY - 1


def _instant(value: Any, what: str) -> int:
    """A Swath UTC time with six fraction digits, as epoch microseconds of a
    valid calendar instant."""
    match = TIMESTAMP_RE.fullmatch(value) if isinstance(value, str) else None
    _require(match is not None, f"{what} is not a Swath UTC time: {value!r}")
    assert match is not None
    year, month, day, hour, minute, second, micros = (int(part) for part in match.groups())
    month_days = (31, 29 if _leap(year) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    _require(
        1 <= month <= 12
        and 1 <= day <= month_days[month - 1]
        and hour <= 23
        and minute <= 59
        and second <= 59,
        f"{what} is not a valid instant: {value!r}",
    )
    seconds = hour * 3600 + minute * 60 + second
    return _days_from_civil(year, month, day) * MICROS_PER_DAY + seconds * 1_000_000 + micros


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
    try:
        text = value.decode("ascii")
    except UnicodeDecodeError:
        raise SwathOutputError(f"last_modified is not ASCII: {value!r}") from None
    _instant(text, "last_modified")
    # The validated text's own first 19 characters: Swath writes a four-digit
    # year (``internal/textout/textout.go:349-353``), and a formatter would not
    # keep the leading zeroes of a year below 1000 on every platform.
    return text[:19] + "Z"


def _epoch_us(value: Any) -> str | None:
    """A dataset timestamp (epoch microseconds) in the contract's form, with the
    same four-digit year the text modes carry; the fraction is dropped."""
    if value is None:
        return None
    _require(_int(value), f"last_modified is not epoch microseconds: {value!r}")
    _require(
        MIN_MICROS <= value <= MAX_MICROS,
        f"last_modified {value} is outside the years 0000 to 9999",
    )
    days, rest = divmod(value, MICROS_PER_DAY)
    year, month, day = _civil_from_days(days)
    seconds = rest // 1_000_000
    hour, minute, second = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}Z"


def _ascii(value: bytes | None, column: str) -> str | None:
    if value is None:
        return None
    try:
        return value.decode("ascii")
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
    whose header declares none is refused. A frame need not declare its
    content size, and any number of frames may follow one another.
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


class ObjectBytes:
    """The sum of the object sizes a traversal saw, as the report sums them:
    ``None`` once any size is null (``internal/inventory/report.go:390-397``)."""

    def __init__(self) -> None:
        self.total: int | None = 0

    def add(self, size: str | None) -> None:
        if size is None:
            self.total = None
        elif self.total is not None:
            self.total += int(size)


class TextProduct:
    """One text product, decoded and validated once, row by row.

    ``records()`` is the only path from bytes to rows, for counting and for
    normalizing alike; ``size`` is the product's byte length and
    ``object_bytes`` the sum of its object sizes, once read.
    """

    def __init__(self, data: Any, mode: str, prefix: str) -> None:
        self._reader = _Counting(data)
        self._mode = mode
        self._prefix = prefix.encode("utf-8")
        self.object_bytes = ObjectBytes()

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
            self.object_bytes.add(record.size)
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
        # Every field's escapes are Swath's, projected or not; only the
        # projected ones are kept.
        decoded = [None if field == NULL else unescape(field) for field in fields]
        key, size, etag, last_modified, storage_class = (
            decoded[position] for position in header.positions
        )
        _require(key is not None, f"line {number}: a Swath TSV row has a null key")
        assert key is not None
        _check_key(key, self._prefix)
        try:
            return Record(
                key=key,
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

STABLE_REPORT_SECTIONS = (
    "report_version",
    "build",
    "attempt",
    "run",
    "args_hash",
    "invocation",
    "outcome",
    "output",
)
"""The report's stable core (``run-report.md``: version 1 "covers the stable
core"; diagnostics, timings, requests and cost follow the implementation)."""


def _options(argv: list[Any]) -> tuple[dict[str, list[str]], list[str]]:
    options: dict[str, list[str]] = {}
    positionals: list[str] = []
    for token in argv:
        _require(isinstance(token, str), f"run report argv holds a non-string: {token!r}")
        if token.startswith("--"):
            name, _, value = token[2:].partition("=")
            options.setdefault(name, []).append(value)
        else:
            positionals.append(token)
    return options, positionals


def source_prefix(source: str) -> tuple[str, str]:
    """``s3://BUCKET`` or ``s3://BUCKET/PREFIX`` as (bucket, literal prefix)."""
    _require(source.startswith("s3://"), f"not an S3 address: {source!r}")
    bucket, slash, prefix = source[len("s3://") :].partition("/")
    _require(bucket != "" and (slash == "" or prefix != ""), f"not an S3 listing root: {source!r}")
    return bucket, prefix


def check_report(
    path: Path,
    mode: str,
    rows: int,
    prefix: str,
    *,
    product_bytes: int | None = None,
    object_bytes: int | None = None,
    dataset: Dataset | None = None,
) -> dict[str, Any]:
    """Refuse unless Swath's run report says this exact listing completed.

    Fields are those of report version 1 (``docs/reference/run-report.md``
    @4428c7ce). ``output.text.rows`` is credited by writes into the writer's
    buffer and can differ from rows delivered (claim
    ``text-rows-counts-buffered``; a reader that closed early left 318 rows and
    0 bytes), so it is compared only once
    the outcome says ``written``, and ``output.text.bytes`` — bytes delivered,
    after compression (``internal/inventory/report.go:434``) — must equal the
    product's length. On a successful fresh run fetched minus filtered equals
    emitted, and a new commit holds retained plus emitted rows
    (``run-report.md``, "Output"); both are required. ``output.object_bytes``
    sums the sizes of exactly the emitted rows on a committed or written run
    and is absent when a size is unknown (``internal/inventory/report.go:390-397``),
    so it must equal the sum of the product's own sizes (``object_bytes`` for
    text; the manifest's committed object bytes for a dataset, which only the
    verifier checks against the decoded rows' sizes; the worker's dataset count
    decodes no rows). That binds a report to its product beyond row
    count and length; a text product from another attempt whose rows, length
    and object sizes all coincide cannot be told apart from it.
    """
    report = _read_json(path, "run report")
    where = f"run report {path.name}"
    _require(
        _int(report.get("report_version")) and report.get("report_version") == 1,
        f"{where}: report_version is not 1",
    )
    build = report.get("build")
    _require(
        isinstance(build, dict)
        and build.get("tool") == "swath"
        and build.get("version") == SWATH_VERSION,
        f"{where}: not written by swath {SWATH_VERSION}: {build!r}",
    )
    attempt, run = report.get("attempt"), report.get("run")
    _require(
        isinstance(attempt, dict)
        and isinstance(attempt.get("id"), str)
        and ID_RE.fullmatch(attempt["id"]) is not None
        and isinstance(run, dict)
        and isinstance(run.get("id"), str)
        and ID_RE.fullmatch(run["id"]) is not None,
        f"{where}: attempt and run ids are not 128-bit hex",
    )
    assert isinstance(attempt, dict)
    started = _instant(attempt.get("started_at"), f"{where} attempt.started_at")
    outcome = report.get("outcome")
    output = report.get("output")
    invocation = report.get("invocation")
    _require(
        isinstance(outcome, dict) and isinstance(output, dict) and isinstance(invocation, dict),
        f"{where} has no outcome, output or invocation",
    )
    assert isinstance(outcome, dict) and isinstance(output, dict) and isinstance(invocation, dict)
    status = "committed" if mode in DATASET_MODES else "written"
    _require(
        outcome.get("status") == status
        and outcome.get("class") == "ok"
        and outcome.get("complete") is True
        and outcome.get("stop_reason") == "end_of_scope"
        and _int(outcome.get("unreadable"))
        and outcome.get("unreadable") == 0
        and _int(outcome.get("exit_code"))
        and outcome.get("exit_code") == 0
        and outcome.get("resumable") is False,
        f"{where} outcome is not a complete {status} listing: status "
        f"{outcome.get('status')!r}, class {outcome.get('class')!r}, complete "
        f"{outcome.get('complete')!r}, stop_reason {outcome.get('stop_reason')!r}, "
        f"unreadable {outcome.get('unreadable')!r}, exit_code {outcome.get('exit_code')!r}, "
        f"resumable {outcome.get('resumable')!r}",
    )
    # A fresh, unfiltered current-object listing of exactly the requested prefix.
    _require(
        invocation.get("schema_id") == SCHEMA_ID,
        f"{where} invocation.schema_id is {invocation.get('schema_id')!r}",
    )
    _require(invocation.get("resume") in (None, False), f"{where} records a resumed run")
    _require(
        invocation.get("narrowing") is None and invocation.get("prior") is None,
        f"{where} records include-narrowing or a seed",
    )
    argv = invocation.get("argv")
    _require(isinstance(argv, list) and argv[:1] == ["list"], f"{where} is not a `list` run")
    assert isinstance(argv, list)
    options, positionals = _options(argv[1:])
    source = invocation.get("source")
    _require(
        isinstance(source, str) and positionals == [source],
        f"{where} invocation.source {source!r} is not the listed address {positionals!r}",
    )
    assert isinstance(source, str)
    _bucket, listed = source_prefix(source)
    _require(
        listed == prefix,
        f"{where} lists the prefix {listed!r}; the harness asked for {prefix!r}",
    )
    forbidden = sorted(FORBIDDEN_OPTIONS & set(options))
    _require(not forbidden, f"{where} argv carries {', '.join(forbidden)}")
    reports = options.get("report", [])
    _require(
        len(reports) == 1 and reports[0].endswith(f"/{RUN_REPORT_NAME}"),
        f"{where} argv does not name {RUN_REPORT_NAME} as its report: {reports!r}",
    )
    counters = {
        name: output.get(name)
        for name in (
            "rows_fetched",
            "rows_filtered",
            "rows_emitted",
            "rows_retained",
            "rows_committed",
            "rows_durable",
            "parts_written",
            "parts_retained",
            "output_bytes",
        )
    }
    _require(
        all(_count(value) for value in counters.values()),
        f"{where} output counters are not exact counts: {counters}",
    )
    _require(
        counters["rows_filtered"] == 0
        and counters["rows_retained"] == 0
        and counters["parts_retained"] == 0
        and not output.get("replaced")
        and counters["rows_fetched"] - counters["rows_filtered"] == counters["rows_emitted"],
        f"{where} is not one fresh unfiltered attempt whose rows reconcile: {counters}",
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
        timings = report.get("timings")
        finished = _instant(
            timings.get("finished_at") if isinstance(timings, dict) else None,
            f"{where} timings.finished_at",
        )
        _require(
            started <= dataset.listing_started <= dataset.listing_finished
            and dataset.listing_finished <= dataset.published <= finished,
            f"{where}: the manifest's listing and publication times do not fall inside "
            f"this attempt (attempt.started_at .. timings.finished_at)",
        )
        expected = {
            "rows_emitted": rows,
            "rows_committed": rows,
            "rows_durable": rows,
            "parts_written": len(dataset.parts),
            "output_bytes": dataset.part_bytes,
        }
        expected_text: dict[str, int] = {}
        _require(
            output.get("committed_object_bytes") == dataset.committed_object_bytes
            and _count(output.get("committed_object_bytes")),
            f"{where} output.committed_object_bytes is "
            f"{output.get('committed_object_bytes')!r}; the manifest records "
            f"{dataset.committed_object_bytes}",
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
        expected = {
            "rows_emitted": rows,
            "rows_committed": 0,
            "rows_durable": 0,
            "parts_written": 0,
            "output_bytes": 0,
        }
        expected_text = {"rows": rows}
        if product_bytes is not None:
            expected_text["bytes"] = product_bytes
        for name, found in expected_text.items():
            _require(
                _count(text.get(name)) and text.get(name) == found,
                f"{where} output.text.{name} is {text.get(name)!r}; the product holds {found}",
            )
    for name, found in expected.items():
        _require(
            counters[name] == found,
            f"{where} output.{name} is {counters[name]!r}; the product holds {found}",
        )
    known = dataset.committed_object_bytes if dataset is not None else object_bytes
    reported = output.get("object_bytes")
    if known is None:
        _require(
            "object_bytes" not in output,
            f"{where} output.object_bytes is {reported!r}; the product has an unknown size",
        )
    else:
        _require(
            _count(reported) and reported == known,
            f"{where} output.object_bytes is {reported!r}; the product's sizes sum to {known}",
        )
    return report


# --- dataset -----------------------------------------------------------------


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
        assert isinstance(entry, dict)
        _require(
            set(entry) == PART_MEMBERS,
            f"{where} members are {sorted(entry)}, not {sorted(PART_MEMBERS)} (a slice, or "
            "not a fresh draft-1 entry)",
        )
        path, rows, size, digest = (entry[name] for name in ("path", "rows", "bytes", "sha256"))
        _require(
            path == PART_PATH.format(index),
            f"{where} path is {path!r}, not the fresh writer's {PART_PATH.format(index)!r}",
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
        """The file is a regular file of the manifest's size."""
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

    def stage(self, staged: Path) -> None:
        """Copy the part to ``staged`` while hashing the bytes copied.

        DuckDB interprets the path it is given: glob syntax anywhere in it
        selects other files, and ``key=value`` directories add or override
        columns. So the bytes read are never read from the dataset's own path:
        they are the bytes just hashed, at a literal staged path.
        """
        hasher = hashlib.sha256()
        size = 0
        try:
            source = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError as exc:
            raise SwathOutputError(f"part {self.relative} cannot be opened: {exc}") from None
        with open(source, "rb") as handle, open(staged, "wb") as copy:
            _require(
                stat.S_ISREG(os.fstat(handle.fileno()).st_mode),
                f"part is not a regular file: {self.relative}",
            )
            for chunk in iter(lambda: handle.read(CHUNK), b""):
                hasher.update(chunk)
                copy.write(chunk)
                size += len(chunk)
        _require(
            size == self.bytes,
            f"part {self.relative} is {size} bytes; the manifest records {self.bytes}",
        )
        _require(
            hasher.hexdigest() == self.sha256,
            f"part {self.relative} does not hash to the manifest's sha256",
        )

    def check_footer(self, connection: Any, staged: Path) -> None:
        """Footer stamps, registered top-level physical schema and row count."""
        path = {"path": str(staged)}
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
        nodes = connection.execute(
            "SELECT name, type, repetition_type, num_children, converted_type, logical_type "
            "FROM parquet_schema($path)",
            path,
        ).fetchall()
        _require(bool(nodes), f"part {self.relative} has no schema")
        top_level: dict[str, tuple[Any, ...]] = {}
        # Depth-first, as the footer lists it: the root, then each field with
        # its children after it. Only the root's direct children are top level.
        remaining = [nodes[0][3] or 0]
        for node in nodes[1:]:
            while remaining and remaining[-1] == 0:
                remaining.pop()
            _require(bool(remaining), f"part {self.relative} schema tree is malformed")
            if len(remaining) == 1:
                top_level.setdefault(node[0], node)
                _require(
                    top_level[node[0]] is node,
                    f"part {self.relative} repeats top-level column {node[0]!r}",
                )
            remaining[-1] -= 1
            if node[3]:
                remaining.append(node[3])
        folded: dict[str, list[str]] = {}
        for name in top_level:
            folded.setdefault(str(name).casefold(), []).append(str(name))
        for name, (kind, required) in REGISTERED_COLUMNS.items():
            _require(
                folded.get(name.casefold()) == [name],
                f"part {self.relative} top-level columns named like {name!r} are "
                f"{folded.get(name.casefold())}, not exactly [{name!r}]",
            )
            _, physical, repetition, children, converted, logical = top_level[name]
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
            _require(
                typed, f"part {self.relative} column {name!r} is not {kind}: {top_level[name]}"
            )
        row = connection.execute(
            "SELECT sum(num_rows) FROM parquet_file_metadata($path)", path
        ).fetchone()
        footer = int(row[0]) if row is not None and row[0] is not None else 0
        _require(
            footer == self.rows,
            f"part {self.relative} holds {footer} rows; the manifest records {self.rows}",
        )


def _member_types(document: Any, types: dict[str, Any], where: str) -> None:
    """Known members must have their types; unknown members are ignored."""
    _require(isinstance(document, dict), f"{where} is not an object")
    for name, kind in types.items():
        if name in document:
            value = document[name]
            ok = _count(value) if kind is int else isinstance(value, kind)
            _require(ok, f"{where}.{name} is not {getattr(kind, '__name__', kind)}: {value!r}")


class Dataset:
    """A validated fresh listing snapshot, its parts and its run report."""

    def __init__(self, root: Path, prefix: str) -> None:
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
            set(manifest) == MANIFEST_MEMBERS,
            f"manifest members are {sorted(manifest)}, not {sorted(MANIFEST_MEMBERS)}",
        )
        _require(
            manifest["format"] == "seekparquet"
            and _int(manifest["format_version"])
            and manifest["format_version"] == 0
            and _int(manifest["draft_revision"])
            and manifest["draft_revision"] == 1,
            "manifest is not SeekParquet format 0 draft revision 1: "
            f"{manifest['format']!r} {manifest['format_version']!r} "
            f"{manifest['draft_revision']!r}",
        )
        _require(
            manifest["schema_id"] == SCHEMA_ID,
            f"manifest schema_id is {manifest['schema_id']!r}, not {SCHEMA_ID}",
        )
        # ``swath/s3-objects/v1`` keys are unique (``docs/format/schemas.md``,
        # ``reader/schema.go:194``); ``reader/schema_check.go:56`` refuses a
        # declaration that disagrees.
        key = manifest["key"]
        _require(
            isinstance(key, dict)
            and set(key) == KEY_MEMBERS
            and key["column"] == "key"
            and key["unique"] is True,
            f"manifest key declaration is not {{'column': 'key', 'unique': true}}: {key!r}",
        )
        extensions = manifest["extensions"]
        _require(
            isinstance(extensions, dict) and set(extensions) == {"swath"},
            f"manifest extensions are not Swath's alone: {extensions!r}",
        )
        swath = extensions["swath"]
        self._extension(swath)
        self.source_uri, scope_prefix = self._scope(swath)
        _require(
            scope_prefix == prefix,
            f"dataset scope is the prefix {scope_prefix!r}; the harness asked for {prefix!r}",
        )
        self.prefix = prefix.encode("utf-8")
        entries = manifest["parts"]
        _require(
            isinstance(entries, list) and len(entries) <= MAX_PARTS,
            "manifest parts is not a list of at most 100,000 entries",
        )
        self.parts = [Part(root, entry, index) for index, entry in enumerate(entries)]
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
        report = check_report(
            root.parent / RUN_REPORT_NAME, "list-dataset", self.rows, prefix, dataset=self
        )
        # ``run.json`` is the same report, written into the dataset after the
        # commit (``internal/inventory/report.go:21-27``): its stable core must
        # be the external report's.
        run = _read_json(root / "run.json", "dataset run.json")
        # Compared as canonical JSON, so ``false`` never equals ``0``.
        differing = [
            name
            for name in STABLE_REPORT_SECTIONS
            if _canonical(run.get(name)) != _canonical(report.get(name))
        ]
        _require(
            not differing,
            f"dataset run.json differs from the run report in {', '.join(differing)}",
        )

    def _extension(self, swath: Any) -> None:
        """``docs/format/swath-metadata.md`` @4428c7ce: integer version 1,
        known members of their types, and a complete, unfiltered coverage."""
        _member_types(
            swath,
            {
                "source": dict,
                "scope": dict,
                "coverage": dict,
                "collected": dict,
                "written_by": dict,
                "committed_object_bytes": int,
                "published_at": str,
            },
            "swath extension",
        )
        _require(
            _int(swath.get("version")) and swath.get("version") == 1,
            f"swath extension version is {swath.get('version')!r}, not 1",
        )
        written_by = swath.get("written_by")
        if isinstance(written_by, dict):
            _member_types(written_by, {"tool": str, "version": str, "revision": str}, "written_by")
        _require(
            isinstance(written_by, dict)
            and written_by.get("tool") == "swath"
            and written_by.get("version") == SWATH_VERSION,
            f"manifest was not written by swath {SWATH_VERSION}: {written_by!r}",
        )
        lineage = sorted({"initial_manifest_sha256", "refreshed_ranges"} & set(swath))
        _require(not lineage, f"manifest carries refresh lineage: {', '.join(lineage)}")
        coverage = swath.get("coverage")
        _require(isinstance(coverage, dict), "manifest records no coverage")
        assert isinstance(coverage, dict)
        _member_types(
            coverage,
            {
                "complete": bool,
                "stop_reason": str,
                "unreadable": int,
                "exclusions": list,
                "filters": list,
                "unread_recorded": bool,
                "unread_truncated": bool,
                "own_output_exclusions": list,
                "unread": list,
                "vanished_dirs": int,
            },
            "coverage",
        )
        _require(coverage.get("complete") is True, "coverage is not complete")
        _require(
            coverage.get("stop_reason") == "end_of_scope",
            f"coverage stop_reason is {coverage.get('stop_reason')!r}, not end_of_scope",
        )
        _require(
            _int(coverage.get("unreadable")) and coverage.get("unreadable") == 0,
            f"coverage unreadable is {coverage.get('unreadable')!r}",
        )
        _require(
            coverage.get("filters") == [], f"listing was filtered: {coverage.get('filters')!r}"
        )
        _require(
            coverage.get("exclusions") == [],
            f"listing has exclusions: {coverage.get('exclusions')!r}",
        )
        self.listing_started = _instant(
            coverage.get("listing_started_at"), "coverage.listing_started_at"
        )
        self.listing_finished = _instant(
            coverage.get("listing_finished_at"), "coverage.listing_finished_at"
        )
        self.published = _instant(swath.get("published_at"), "published_at")
        collected = swath.get("collected")
        _require(
            collected is None or collected.get("columns") in (None, []),
            f"the listing collected optional columns: {collected!r}",
        )
        committed = swath.get("committed_object_bytes")
        _require(_count(committed), f"manifest committed_object_bytes is {committed!r}")
        self.committed_object_bytes: int = committed

    @staticmethod
    def _scope(swath: dict[str, Any]) -> tuple[str, str]:
        """The listed address and its prefix, consistent with each other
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
        assert isinstance(uri, str)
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
        assert isinstance(prefix, str)
        return uri, prefix

    def count(self) -> int:
        """The rows of the parts the manifest names, from their Parquet metadata.

        Constructing the dataset has already checked the manifest, each part's
        size on disk, and the run report and ``run.json`` against the
        manifest's row total. Here, for every part, each column chunk's value
        count must equal its row group's row count (every column, every group),
        and the row groups' counts must sum to the footer's row count and to
        the manifest's entry; DuckDB's ``count(*)`` over all parts must equal
        the manifest's total. A part DuckDB cannot read is refused. Nothing is
        hashed or decoded: even consistent metadata does not establish that
        every data page is readable, which is the verifier's to check
        (:meth:`records`). DuckDB
        reads each part through a symlink with a fixed name in a temporary
        directory, so no glob syntax or ``key=value`` directory in the
        dataset's own path is interpreted.
        """
        if not self.parts:
            return 0
        with tempfile.TemporaryDirectory(prefix="swath-count-", dir=_staging_root()) as staging:
            links = [str(Path(staging) / f"{index}.parquet") for index in range(len(self.parts))]
            for link, part in zip(links, self.parts, strict=True):
                os.symlink(part.path.resolve(), link)
            try:
                connection = connect()
                files = connection.execute(METADATA_COUNT_QUERY, {"paths": links}).fetchall()
                row = connection.execute(COUNT_QUERY, {"paths": links}).fetchone()
            except Exception as exc:  # DuckDB's error classes are not importable here
                raise SwathOutputError(f"a part is unreadable: {exc}") from None
        found = {name: (rows, groups, mismatched) for name, rows, groups, mismatched in files}
        for link, part in zip(links, self.parts, strict=True):
            rows, groups, mismatched = found.get(link, (None, None, None))
            _require(
                mismatched == 0,
                f"part {part.relative}: {mismatched} column chunks record a value count "
                "other than their row group's row count",
            )
            _require(
                rows == groups == part.rows,
                f"part {part.relative}: footer rows {rows} and row-group rows {groups}; "
                f"the manifest records {part.rows}",
            )
        counted = int(row[0]) if row is not None and row[0] is not None else 0
        _require(
            counted == self.rows,
            f"the parts hold {counted} rows; the manifest and run report record {self.rows}",
        )
        return counted

    def records(self) -> Iterator[Record]:
        """Every row, in manifest order, validated; one bounded batch at a time.

        Each part is copied and hashed into a private directory and read from
        there, so DuckDB opens exactly the bytes that matched the manifest's
        digest, under a path with nothing in it to interpret. A dataset with no
        parts stages nothing.
        """
        if not self.parts:
            yield from self._records(Path())
            return
        with tempfile.TemporaryDirectory(prefix="swath-part-", dir=_staging_root()) as staging:
            yield from self._records(Path(staging) / "part.parquet")

    def _records(self, staged: Path) -> Iterator[Record]:
        connection = connect()
        previous: bytes | None = None
        emitted = 0
        sizes = ObjectBytes()
        for part in self.parts:
            part.stage(staged)
            try:
                part.check_footer(connection, staged)
                result = connection.execute(PART_QUERY, {"path": str(staged)})
            except SwathOutputError:
                raise
            except Exception as exc:  # DuckDB's error classes are not importable here
                raise SwathOutputError(f"part {part.relative} is unreadable: {exc}") from None
            first: bytes | None = None
            while rows := result.fetchmany(FETCH_BATCH):
                for key, size, etag, micros, storage_class in rows:
                    _require(key is not None, f"part {part.relative} has a null key")
                    raw = key.encode("utf-8") if isinstance(key, str) else bytes(key)
                    _check_key(raw, self.prefix)
                    _require(
                        previous is None or previous < raw,
                        f"part {part.relative}: key {raw!r} does not sort after {previous!r}",
                    )
                    if first is None:
                        first = raw
                    previous = raw
                    emitted += 1
                    record = Record(
                        key=raw,
                        size=size,
                        etag=etag,
                        mtime=_epoch_us(micros),
                        storage_class=storage_class,
                    )
                    sizes.add(record.size)
                    yield record
            _require(
                first == part.min_key and previous == part.max_key,
                f"part {part.relative} rows run {first!r}..{previous!r}; the manifest "
                f"bounds are {part.min_key!r}..{part.max_key!r}",
            )
        _require(emitted == self.rows, f"read {emitted} rows; the manifest records {self.rows}")
        _require(
            sizes.total == self.committed_object_bytes,
            f"the rows' sizes sum to {sizes.total}; the manifest records "
            f"{self.committed_object_bytes} committed object bytes",
        )


COUNT_QUERY = """
    SELECT count(*)
    FROM read_parquet($paths, hive_partitioning = false, union_by_name = false)
"""

METADATA_COUNT_QUERY = """
    WITH files AS (
        SELECT file_name, num_rows FROM parquet_file_metadata($paths)
    ),
    chunks AS (
        SELECT file_name, row_group_id, row_group_num_rows, num_values
        FROM parquet_metadata($paths)
    ),
    groups AS (
        SELECT file_name, sum(row_group_num_rows) AS rows
        FROM (SELECT DISTINCT file_name, row_group_id, row_group_num_rows FROM chunks)
        GROUP BY file_name
    ),
    mismatched AS (
        SELECT file_name,
               count(*) FILTER (WHERE num_values IS DISTINCT FROM row_group_num_rows) AS chunks
        FROM chunks
        GROUP BY file_name
    )
    SELECT file_name, files.num_rows, groups.rows, mismatched.chunks
    FROM files LEFT JOIN groups USING (file_name) LEFT JOIN mismatched USING (file_name)
"""
"""Per part, from Parquet metadata alone: the footer's row count; the sum of
its row groups' row counts; and how many column chunks record a value count
other than their row group's row count. Every column of the schema is flat
and unrepeated, so each chunk holds one value, null or not, per row of its
group."""

# Every option that would let DuckDB find, rename or add columns or files is
# off: the staged path is one literal file.
PART_QUERY = """
    SELECT "key",
           CAST("size" AS VARCHAR),
           "etag",
           epoch_us("last_modified"),
           "storage_class"
    FROM read_parquet(
        $path,
        hive_partitioning = false,
        union_by_name = false,
        filename = false,
        file_row_number = false
    )
"""
GLOB_SYNTAX = frozenset("*?[]{}\\")
"""Characters DuckDB's file globbing would interpret in a path. With Hive
partitioning off, nothing else in a path (spaces, ``=``, Unicode) changes
what is read."""


def _staging_root() -> str:
    """A writable temporary root whose spelling DuckDB reads literally.

    ``TMPDIR`` first; if its path holds glob syntax or is not valid UTF-8, the
    system's own temporary directories. The private directory made under it is named by
    ``tempfile`` from letters, digits and underscores, and the part inside it
    has a fixed name.
    """
    for root in (tempfile.gettempdir(), "/tmp", "/var/tmp"):
        try:
            # DuckDB binds the path as UTF-8 text; a surrogate-escaped
            # undecodable byte cannot be bound, so such a root is passed over.
            root.encode("utf-8")
        except UnicodeEncodeError:
            continue
        if (
            not GLOB_SYNTAX & set(root)
            and not root.startswith("~")
            and os.path.isdir(root)
            and os.access(root, os.W_OK | os.X_OK)
        ):
            return root
    raise SwathOutputError("no writable temporary directory has a path DuckDB reads literally")


# --- entry points ------------------------------------------------------------


def _records(
    data: Any, mode: str, prefix: str, location: Path | None, *, require_report: bool
) -> Iterator[Record]:
    """The row pipeline: rows, then the report check. ``normalize`` runs it in
    every mode; ``count_rows`` runs it for the two text modes only (a dataset is
    counted by :meth:`Dataset.count`).

    ``location`` is the dataset directory for a dataset, and for text the
    directory where the product's report would sit (``None``: nowhere).
    """
    if mode in TEXT_MODES:
        product = TextProduct(data, mode, prefix)
        rows = 0
        for record in product.records():
            rows += 1
            yield record
        report = None if location is None else location / RUN_REPORT_NAME
        if report is not None and not require_report and not report.exists():
            report = None
        if report is not None:
            check_report(
                report,
                mode,
                rows,
                prefix,
                product_bytes=product.size,
                object_bytes=product.object_bytes.total,
            )
        return
    _require(location is not None, "a dataset is read from its directory")
    assert location is not None
    yield from Dataset(location, prefix).records()


def count_rows(data: Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    """The worker's row count. Given the sink (``native_root``), the run report
    is required in every mode, and the dataset is the sink's declared
    ``listing`` directory.

    Text (``list-tsv``, ``list-tsv-zst``): the normalizer's own pipeline with
    no output, so every row is decoded and validated as ``normalize`` does.
    Dataset: the cardinality of the parts the manifest names, from their
    Parquet metadata, checked against the manifest and the run report
    (:meth:`Dataset.count`). Rows are not decoded, so a dataset the count
    accepts can still be refused by ``normalize``, the verifier's row-level
    check.
    """
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    sink = Path(native_root) if native_root else None
    if mode in DATASET_MODES:
        _require(sink is not None, "a dataset is read from its directory")
        assert sink is not None
        return Dataset(sink / DATASET_NAME, prefix).count()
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
    """Write contract records.

    ``dataset`` is the dataset directory itself (the verifier hands the
    published ``listing``); ``report_dir`` is the ``--input`` file's directory,
    where a text product's report sits when it was staged in its sink.
    """
    if mode not in MODES:
        print(f"normalize.py: unknown mode {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    location = Path(dataset) if mode in DATASET_MODES else report_dir
    required = mode in DATASET_MODES or (
        report_dir is not None and mode in REPORT_REQUIRED_BESIDE_INPUT
    )
    try:
        _write(out, _records(data, mode, prefix, location, require_report=required))
    except (SwathOutputError, ContractViolation) as exc:
        print(f"normalize.py: {mode}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def _positional_first(argv: list[str]) -> list[str]:
    """Read the harness's layout: ``MODE PREFIX`` first, then options.

    The harness always invokes ``normalize.py MODE PREFIX --input|--dataset …
    --config …`` (``_normalizer_command`` in ``benchmark/src/benchmark/adapters.py``),
    with the prefix present even when empty. An S3 prefix can be any string —
    ``-a/``, ``--config=x/``, ``--input`` — so whatever follows a mode is the
    prefix, taken literally: the two are moved behind ``--``, where argparse
    reads them as positionals and never as options. A mode followed by nothing
    is left as it is.
    """
    if len(argv) >= 2 and argv[0] in MODES:
        return [*argv[2:], "--", argv[0], argv[1]]
    return argv


def main(argv: list[str] | None = None) -> int:
    arguments = _positional_first(list(sys.argv[1:] if argv is None else argv))
    parsed, _ = build_parser("swath normalize", MODES, UNKNOWN_MODE_EXIT).parse_known_args(
        arguments
    )
    # The lexical parent: the report beside the path the harness named, never a
    # symlink target's neighbour.
    report_dir = Path(os.path.abspath(parsed.input)).parent if parsed.input else None
    return normalizer_main(
        functools.partial(normalize, report_dir=report_dir),
        modes=MODES,
        prog="swath normalize",
        argv=arguments,
        error_exit=UNKNOWN_MODE_EXIT,
        dataset_modes=DATASET_MODES,
    )


if __name__ == "__main__":
    sys.exit(main())
