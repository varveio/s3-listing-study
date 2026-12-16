#!/usr/bin/env python3
"""tools/s7cmd/adapter/normalize.py <mode> [prefix] — s7cmd output adapter.

Reads one s7cmd ``ls`` mode's RAW output on stdin, writes contract v2 on stdout,
one record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where unexposed)

``--json`` is NDJSON and is read with one DuckDB SELECT through ``emit_result``.
The text modes (the TSV family, the aligned default sink and ``-1``) are parsed
line by line by :func:`text_records`, the one parser both ``count_rows`` and
``normalize`` consume, so the two accept and refuse exactly the same payloads
(the count applies the emit boundary's checks without constructing records);
the JSON count likewise applies those checks in SQL to the rows the JSON
normalization would emit.

mtime is s7cmd's native ``YYYY-MM-DDTHH:MM:SSZ`` (whole-second RFC 3339, already
zoned ``Z``; s3ls-rs 1.4 renders it with ``time`` where 1.0 used chrono, to the
same spelling), passed through unchanged; containers run ``TZ=UTC``. The
ETag is UNQUOTED — the TSV formatter already trims the quotes, the JSON value
keeps them and this adapter strips them.

``prefix`` (argv[2]) is accepted per the adapter contract and unused: none of
these modes pass ``--show-relative-path``, so every key printed is already the
full bucket key. The adapter runs on the HOST, AFTER the wrapper's clock stops.

Field exposure by mode — the TSV family (``--tsv --show-storage-class
--show-etag``) carries all five. ``recursive-aligned`` is the default sink and
prints date, size and key only, so etag and storage_class are `-`.
``recursive-one`` and ``recursive-one-nosort`` (``-1``) print the key alone. A
CommonPrefix (``PRE``) row carries a key and nothing else; a delete marker
(``DELETE``, versions listings) carries a key and its timestamp.

Versions: ``all-versions`` keys on the object KEY and DISCARDS VersionId and
IsLatest, because the contract-v2 manifest and the verifier have no version axis.
On a versioned bucket that would collapse several versions of one key onto a
single record, so the mode is validated only against the non-versioned smoke
bucket. A versioned corpus needs a version-aware manifest first
(``EDGE_BUCKET=none``).

Keys are compared as TEXT here rather than as bytes under ``LC_ALL=C``. Every key
in every bucket the study lists is ASCII, so the two orderings agree.

Framing and every contract-v2 field check run before a record is counted or
emitted, in both paths; a key holding a raw TAB or CR is refused there. Every
TSV row must have exactly the mode's field count (five, six under
``--all-versions``), a ``PRE`` row must carry empty date and metadata fields, a
``DELETE`` row (versions only) a date and a version id, and an object row a
whole-second UTC date and a decimal size; anything else is refused, so a short
row can no longer surface its ETag as a key and a surplus TAB can no longer cut a
key short. The aligned sink must keep its two-space separators at the fixed
column boundaries, with a date or blank in the date column and a size or ``PRE``
in the size column.

Control characters: in every text mode s7cmd writes a control character in a key
(U+0000-U+001F, U+007F) as the four characters ``\\xNN`` with lowercase hex
(s3ls-rs ``display/mod.rs`` ``escape_control_chars``). A key whose text output
contains that exact sequence is ambiguous — it may be the escape of a control
character or those four literal characters — so it is refused here, as swath's
adapter refuses its own ``\\xHH`` escapes; ``recursive-json`` carries such a key
losslessly and is the mode to use. A key that really contains a control
character is not de-escaped either way. ``--raw-output`` is not used by any mode:
it would print the control bytes themselves, which a line-framed sink still
cannot carry for a newline.
"""

from __future__ import annotations

import re
import shutil
import sys
import tempfile
from collections.abc import Iterator, Mapping
from typing import IO

from benchmark.runtime.contract import MTIME_RE, UNFRAMEABLE_BYTES, ContractViolation, emit
from benchmark.runtime.duckdb_adapter import (
    connect,
    emit_result,
    iter_lf_lines,
    staged,
)
from benchmark.runtime.normalizer_cli import normalizer_main

UNKNOWN_MODE_EXIT = 3

# `--tsv --show-storage-class --show-etag`. Columns (columns.rs):
#   DATE  SIZE  STORAGE_CLASS  ETAG  [VERSION_ID]  KEY
# The key is always the LAST field, which is what makes the extra VERSION_ID
# column `--all-versions` inserts a non-event.
TSV_MODES = frozenset(
    {"recursive-tsv", "recursive-tsv-nosort", "all-versions", "max-depth", "shallow-tsv"}
)
ONE_MODES = frozenset({"recursive-one", "recursive-one-nosort"})

# Declared rather than inferred, so the equivalence harness can name a mode no
# committed payload exercises — untested by construction, and invisible otherwise.
MODES = TSV_MODES | ONE_MODES | {"recursive-aligned", "recursive-json"}

S7CMD_JSON_COLUMNS = """{'Key': 'VARCHAR', 'Size': 'BIGINT', 'ETag': 'VARCHAR',
                         'LastModified': 'VARCHAR', 'StorageClass': 'VARCHAR',
                         'Prefix': 'VARCHAR'}"""

# NDJSON: one object per line, `{"Key",…}` or `{"Prefix":…}` for a common prefix.
# Columns are declared, not sniffed, so a payload of nothing but CommonPrefixes
# still binds every column the SELECT names. The text modes are parsed in Python
# below instead, so that counting and normalizing share one record parser.
JSON_ROWS = f"""
    (SELECT coalesce("Prefix", "Key") AS k,
            CASE WHEN "Prefix" IS NULL THEN CAST("Size" AS VARCHAR) END AS s,
            CASE WHEN "Prefix" IS NULL THEN replace("ETag", '"', '') END AS e,
            CASE WHEN "Prefix" IS NULL THEN "LastModified" END AS m,
            CASE WHEN "Prefix" IS NULL THEN "StorageClass" END AS c
       FROM read_json($path, format = 'newline_delimited', columns = {S7CMD_JSON_COLUMNS}))"""
JSON_QUERY = f"SELECT k, s, e, m, c FROM {JSON_ROWS}"

# The count gates the same contract-v2 checks the emit boundary applies to the
# JSON query's rows, without constructing records: a row the normalization would
# refuse makes the count refuse too, so the two paths agree. As at the emit
# boundary (contract ``_normalize``), a non-key field holding the literal `-` is
# the "unexposed" sentinel and is not checked further; the key has no sentinel.
JSON_COUNT_QUERY = f"""
    SELECT count(*),
           count(*) FILTER (WHERE coalesce(k, '') = ''
                               OR regexp_matches(k, '[\\t\\n\\r]')
                               OR (coalesce(s, '-') <> '-'
                                   AND NOT regexp_full_match(s, '[0-9]+'))
                               OR (coalesce(e, '-') <> '-'
                                   AND NOT regexp_full_match(e, '[!-~]+'))
                               OR (coalesce(m, '-') <> '-' AND NOT regexp_full_match(
                                   m, '[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}T[0-9]{{2}}:[0-9]{{2}}:'
                                      '[0-9]{{2}}(Z|\\+00:00|\\+0000)'))
                               OR (coalesce(c, '-') <> '-'
                                   AND NOT regexp_full_match(c, '[!-~]+')))
    FROM {JSON_ROWS}
"""

CONTROL_ESCAPE = re.compile(rb"\\x(?:[01][0-9a-f]|7f)")
"""s7cmd's own spelling of an escaped control character: ``\\x`` and two lowercase
hex digits in U+0000-U+001F or U+007F (``format!("\\\\x{cp:02x}")``)."""

DATE = re.compile(rb"[+-]?[0-9]{4,}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
SIZE = re.compile(rb"[0-9]+")
TOKEN = re.compile(rb"[!-~]+")
"""Contract v2's shape for an ETag or storage class: printable ASCII, no spaces."""

ALIGNED_DATE_WIDTH = 25
ALIGNED_SIZE_WIDTH = 14
ALIGNED_KEY_START = ALIGNED_DATE_WIDTH + 2 + ALIGNED_SIZE_WIDTH + 2
"""W_DATE and W_SIZE in s3ls-rs ``display/aligned.rs``, joined by two-space separators."""

Fields = tuple[bytes, str | None, str | None, str | None, str | None]
"""One parsed record: key, size, etag, mtime, storage_class (``None`` = unexposed)."""


def _refuse(number: int, message: str, field: str | None = None) -> ContractViolation:
    return ContractViolation(message, field=field, line_number=number)


def _fields(
    number: int,
    key: bytes,
    size: bytes | None = None,
    etag: bytes | None = None,
    mtime: bytes | None = None,
    storage_class: bytes | None = None,
) -> Fields:
    """Apply every contract-v2 check the emit boundary applies, without a Record.

    Mirrors ``contract._check_*``: a non-empty key with no TAB, LF or CR; a
    decimal size; an ETag and storage class of printable ASCII with no quote in
    the ETag; an mtime matching ``MTIME_RE``. Plus the two text-mode rules: the
    key must be UTF-8 (s7cmd prints Rust strings) and must not hold s7cmd's own
    ``\\xNN`` escape, which is ambiguous with the same literal characters.
    """
    if not key:
        raise _refuse(number, "key is empty", "key")
    for byte in UNFRAMEABLE_BYTES:
        if byte in key:
            raise _refuse(
                number, f"key contains {bytes([byte])!r}, which contract v2 cannot carry", "key"
            )
    try:
        key.decode("utf-8")
    except UnicodeDecodeError:
        raise _refuse(number, "s7cmd prints keys as UTF-8 text; this one is not", "key") from None
    if CONTROL_ESCAPE.search(key):
        raise _refuse(
            number,
            "text-mode key carries s7cmd's \\xNN control escape, which is ambiguous "
            "with the same literal characters; use recursive-json",
            "key",
        )
    if size is not None and not SIZE.fullmatch(size):
        raise _refuse(number, f"size must be decimal digits: {size!r}", "size")
    if etag is not None and (b'"' in etag or not TOKEN.fullmatch(etag)):
        raise _refuse(number, f"etag must be unquoted printable ASCII: {etag!r}", "etag")
    if mtime is not None and not MTIME_RE.fullmatch(mtime.decode("ascii", "replace")):
        raise _refuse(number, f"mtime is not a contract-v2 instant: {mtime!r}", "mtime")
    if storage_class is not None and not TOKEN.fullmatch(storage_class):
        raise _refuse(
            number, f"storage_class must be printable ASCII: {storage_class!r}", "storage_class"
        )

    def text(value: bytes | None) -> str | None:
        return None if value is None else value.decode("ascii")

    return key, text(size), text(etag), text(mtime), text(storage_class)


def _tsv_fields(fields: list[bytes], mode: str, number: int) -> Fields:
    expected = 6 if mode == "all-versions" else 5
    if len(fields) != expected:
        raise _refuse(
            number,
            f"native TSV line has {len(fields)} fields, expected {expected}; "
            "a TAB in a key is unrepresentable",
            "key",
        )
    date, size, storage_class, etag, key = fields[0], fields[1], fields[2], fields[3], fields[-1]
    middle = fields[2:-1]
    if size == b"PRE":
        if date or any(middle):
            raise _refuse(number, "native TSV line is a malformed PRE row")
        return _fields(number, key)
    if size == b"DELETE":
        if mode != "all-versions" or not DATE.fullmatch(date) or any(middle[:2]) or not middle[2]:
            raise _refuse(number, "native TSV line is a malformed DELETE row")
        return _fields(number, key, mtime=date)
    if not (DATE.fullmatch(date) and SIZE.fullmatch(size)):
        raise _refuse(number, "native TSV line is not a date/size object row")
    return _fields(number, key, size, etag, date, storage_class)


def _aligned_fields(line: bytes, number: int) -> Fields:
    if len(line) <= ALIGNED_KEY_START:
        raise _refuse(number, "aligned line is too short to carry a key")
    date_end = ALIGNED_DATE_WIDTH
    size_end = date_end + 2 + ALIGNED_SIZE_WIDTH
    if line[date_end : date_end + 2] != b"  " or line[size_end : size_end + 2] != b"  ":
        raise _refuse(number, "aligned line has overflowing fixed-width columns")
    date = line[:date_end].rstrip(b" ")
    size = line[date_end + 2 : size_end].lstrip(b" ")
    key = line[ALIGNED_KEY_START:]
    if size == b"PRE":
        if date:
            raise _refuse(number, "aligned line is a malformed PRE row")
        return _fields(number, key)
    if not (DATE.fullmatch(date) and SIZE.fullmatch(size)):
        raise _refuse(number, "aligned line is not a date/size object row")
    return _fields(number, key, size=size, mtime=date)


def text_records(data: bytes, mode: str) -> Iterator[Fields]:
    """Parse and check every record of a text mode: the one parser both callers use.

    ``count_rows`` counts what this yields and ``normalize`` emits what it yields,
    so the two accept and refuse exactly the same payloads — framing (field
    counts, ``PRE``/``DELETE``/object layouts, aligned separators), the ambiguous
    ``\\xNN`` escape, and every contract-v2 field check (a key with a raw TAB or
    CR, an empty ETag, an unspellable date) — without the count constructing a
    record. Empty lines are framing, not records.
    """
    for number, line in enumerate(iter_lf_lines(data), 1):
        if not line:
            continue
        try:
            line.decode("utf-8")
        except UnicodeDecodeError:
            # Every field s7cmd prints is a Rust string, including the version id
            # the versions layout discards, so the whole row is refused, not a key.
            raise _refuse(number, "s7cmd prints UTF-8 text; this line is not") from None
        if mode in TSV_MODES:
            yield _tsv_fields(line.split(b"\t"), mode, number)
        elif mode == "recursive-aligned":
            yield _aligned_fields(line, number)
        else:
            yield _fields(number, line)


def count_rows(data: bytes, mode: str, prefix: str = "", native_root: str = "") -> int:
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    if mode == "recursive-json":
        with staged(data) as path:
            row = connect().execute(JSON_COUNT_QUERY, {"path": path}).fetchone()
        if row is None or not isinstance(row[0], int):  # pragma: no cover - DuckDB invariant
            raise RuntimeError("DuckDB count query returned no integer row")
        if row[1]:
            raise ContractViolation(
                f"{row[1]} NDJSON row(s) carry a value contract v2 refuses; "
                "the normalization would refuse them too"
            )
        return int(row[0])
    return sum(1 for _ in text_records(data, mode))


def normalize(
    out: IO[bytes],
    data: bytes,
    mode: str,
    prefix: str = "",
    config: Mapping[str, object] | None = None,
) -> int:
    if mode not in MODES:
        print(f"normalize.py: unknown mode {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    # Emit into a spool and copy it out only once every record has passed, so a
    # refusal on a late row never leaves a partial listing on ``out``.
    with tempfile.TemporaryFile() as spool:
        if mode == "recursive-json":
            with staged(data) as path:
                emit_result(spool, connect().execute(JSON_QUERY, {"path": path}))
        else:
            for key, size, etag, mtime, storage_class in text_records(data, mode):
                emit(spool, key, size=size, etag=etag, mtime=mtime, storage_class=storage_class)
        spool.seek(0)
        shutil.copyfileobj(spool, out)
    return 0


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize, modes=MODES, prog="s7cmd normalize", argv=argv, error_exit=UNKNOWN_MODE_EXIT
    )


if __name__ == "__main__":
    sys.exit(main())
