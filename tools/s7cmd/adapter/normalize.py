#!/usr/bin/env python3
"""tools/s7cmd/adapter/normalize.py <mode> [prefix] — s7cmd output adapter.

Reads one s7cmd ``ls`` mode's RAW output on stdin, writes contract v2 on stdout,
one record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where unexposed)

Every mode is a SELECT: the TSV family is tab-separated, ``--json`` is NDJSON,
and the aligned and ``-1`` sinks are regular line formats one expression reaches.
Framing and validation stay in ``contract`` via ``emit_result``.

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

Framing is validated before anything is counted or emitted, in both paths. Every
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
import sys
from collections.abc import Mapping
from typing import IO

from benchmark.runtime.contract import ContractViolation
from benchmark.runtime.duckdb_adapter import (
    connect,
    count_query,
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

LINES = "(SELECT unnest(str_split(content, chr(10))) AS line FROM read_text($path))"

# Split on tabs rather than declaring CSV columns: the TSV family's column count
# is 5 or 6 depending on `--all-versions`, and every row's key is its last field.
TSV_FIELDS = f"""
    (SELECT str_split(line, chr(9)) AS f FROM {LINES} WHERE line <> '')"""

# Default sink: fixed-width DATE (25 chars), two-space separator, SIZE/PRE
# (14 chars), two-space separator, then the unpadded key. Slice at the source
# formatter's fixed boundary instead of parsing whitespace: the key may itself
# begin with spaces, and splitting or a greedy separator would silently eat
# them. A literal tab in the key reaches contract v2's emit boundary and is
# refused there rather than rewritten into a different key.
ALIGNED_ROWS = f"""
    (SELECT line,
            trim(substr(line, 1, 25)) AS date,
            trim(substr(line, 28, 14)) AS size_or_marker,
            substr(line, 44) AS key
       FROM {LINES}
      WHERE length(line) >= 43)"""

S7CMD_JSON_COLUMNS = """{'Key': 'VARCHAR', 'Size': 'BIGINT', 'ETag': 'VARCHAR',
                         'LastModified': 'VARCHAR', 'StorageClass': 'VARCHAR',
                         'Prefix': 'VARCHAR'}"""

QUERIES = {
    # A `PRE` row is `(empty) PRE (empty) (empty) KEY` and exposes the key alone;
    # a `DELETE` row (a delete marker in a versions listing) adds its timestamp.
    "tsv": f"""
        SELECT f[-1],
               CASE WHEN f[2] NOT IN ('PRE', 'DELETE') THEN f[2] END,
               CASE WHEN f[2] NOT IN ('PRE', 'DELETE') THEN f[4] END,
               CASE WHEN f[2] <> 'PRE' THEN f[1] END,
               CASE WHEN f[2] NOT IN ('PRE', 'DELETE') THEN f[3] END
        FROM {TSV_FIELDS}
    """,
    "recursive-aligned": f"""
        SELECT key,
               CASE WHEN size_or_marker <> 'PRE' THEN size_or_marker END,
               NULL,
               CASE WHEN size_or_marker <> 'PRE' THEN date END,
               NULL
        FROM {ALIGNED_ROWS}
        WHERE key <> '' AND (size_or_marker = 'PRE' OR (date <> '' AND size_or_marker <> ''))
    """,
    # NDJSON: one object per line, `{{"Key",…}}` or `{{"Prefix":…}}` for a common
    # prefix. Columns are declared, not sniffed, so a payload of nothing but
    # CommonPrefixes still binds every column the SELECT names.
    "recursive-json": f"""
        SELECT coalesce("Prefix", "Key"),
               CASE WHEN "Prefix" IS NULL THEN CAST("Size" AS VARCHAR) END,
               CASE WHEN "Prefix" IS NULL THEN replace("ETag", '"', '') END,
               CASE WHEN "Prefix" IS NULL THEN "LastModified" END,
               CASE WHEN "Prefix" IS NULL THEN "StorageClass" END
        FROM read_json($path, format = 'newline_delimited', columns = {S7CMD_JSON_COLUMNS})
    """,
    # `-1`: the key (or prefix) alone, one per line.
    "recursive-one": f"""
        SELECT line, NULL, NULL, NULL, NULL FROM {LINES} WHERE line <> ''
    """,
}


def _sql_for(mode: str) -> str | None:
    # Every mode that count_rows counts cheaply (without SQL) must still have
    # a query here: count_rows resolves the query before choosing a counter, so
    # a count-only mode with no query would be refused instead of counted.
    if mode in TSV_MODES:
        return QUERIES["tsv"]
    if mode in ONE_MODES:
        return QUERIES["recursive-one"]
    return QUERIES.get(mode)


CONTROL_ESCAPE = re.compile(rb"\\x(?:[01][0-9a-f]|7f)")
"""s7cmd's own spelling of an escaped control character: ``\\x`` and two lowercase
hex digits in U+0000-U+001F or U+007F (``format!("\\\\x{cp:02x}")``)."""

DATE = re.compile(rb"[+-]?[0-9]{4,}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
SIZE = re.compile(rb"[0-9]+")

ALIGNED_DATE_WIDTH = 25
ALIGNED_SIZE_WIDTH = 14
ALIGNED_KEY_START = ALIGNED_DATE_WIDTH + 2 + ALIGNED_SIZE_WIDTH + 2
"""W_DATE and W_SIZE in s3ls-rs ``display/aligned.rs``, joined by two-space separators."""


def _refuse_ambiguous_key(key: bytes, number: int) -> None:
    if CONTROL_ESCAPE.search(key):
        raise ContractViolation(
            f"line {number}: text-mode key carries s7cmd's \\xNN control escape, which is "
            "ambiguous with the same literal characters; use recursive-json",
            field="key",
        )


def _tsv_row(fields: list[bytes], mode: str, number: int) -> None:
    expected = 6 if mode == "all-versions" else 5
    if len(fields) != expected:
        raise ContractViolation(
            f"native TSV line {number} has {len(fields)} fields, expected {expected}; "
            "a TAB in a key is unrepresentable",
            field="key",
        )
    date, size, key = fields[0], fields[1], fields[-1]
    middle = fields[2:-1]
    if not key:
        raise ContractViolation(f"native TSV line {number} has an empty key", field="key")
    if size == b"PRE":
        if date or any(middle):
            raise ContractViolation(f"native TSV line {number} is a malformed PRE row")
    elif size == b"DELETE":
        if mode != "all-versions" or not DATE.fullmatch(date) or any(middle[:2]) or not middle[2]:
            raise ContractViolation(f"native TSV line {number} is a malformed DELETE row")
    elif not (DATE.fullmatch(date) and SIZE.fullmatch(size)):
        raise ContractViolation(f"native TSV line {number} is not a date/size object row")
    _refuse_ambiguous_key(key, number)


def _aligned_row(line: bytes, number: int) -> None:
    if len(line) <= ALIGNED_KEY_START:
        raise ContractViolation(f"aligned line {number} is too short to carry a key")
    date_end = ALIGNED_DATE_WIDTH
    size_end = date_end + 2 + ALIGNED_SIZE_WIDTH
    if line[date_end : date_end + 2] != b"  " or line[size_end : size_end + 2] != b"  ":
        raise ContractViolation(f"aligned line {number} has overflowing fixed-width columns")
    date = line[:date_end].rstrip(b" ")
    size = line[date_end + 2 : size_end].lstrip(b" ")
    if size == b"PRE":
        if date:
            raise ContractViolation(f"aligned line {number} is a malformed PRE row")
    elif not (DATE.fullmatch(date) and SIZE.fullmatch(size)):
        raise ContractViolation(f"aligned line {number} is not a date/size object row")
    _refuse_ambiguous_key(line[ALIGNED_KEY_START:], number)


def validate_text_framing(data: bytes, mode: str) -> int:
    """Refuse malformed or ambiguous text rows; return the number of records.

    Run before counting and before normalizing, so both paths accept and refuse
    the same payloads. Empty lines are framing, not records.
    """
    if mode == "recursive-json":
        raise ValueError("recursive-json is parsed as JSON, not text framing")
    count = 0
    for number, line in enumerate(iter_lf_lines(data), 1):
        if not line:
            continue
        if mode in TSV_MODES:
            _tsv_row(line.split(b"\t"), mode, number)
        elif mode == "recursive-aligned":
            _aligned_row(line, number)
        else:
            _refuse_ambiguous_key(line, number)
        count += 1
    return count


def count_rows(data: bytes, mode: str, prefix: str = "", native_root: str = "") -> int:
    sql = _sql_for(mode)
    if sql is None:
        raise ValueError(f"unknown mode: {mode}")
    if mode == "recursive-json":
        with staged(data) as path:
            return count_query(connect(), sql, {"path": path})
    return validate_text_framing(data, mode)


def normalize(
    out: IO[bytes],
    data: bytes,
    mode: str,
    prefix: str = "",
    config: Mapping[str, object] | None = None,
) -> int:
    sql = _sql_for(mode)
    if sql is None:
        print(f"normalize.py: unknown mode {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    if mode != "recursive-json":
        validate_text_framing(data, mode)
    with staged(data) as path:
        emit_result(out, connect().execute(sql, {"path": path}))
    return 0


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize, modes=MODES, prog="s7cmd normalize", argv=argv, error_exit=UNKNOWN_MODE_EXIT
    )


if __name__ == "__main__":
    sys.exit(main())
