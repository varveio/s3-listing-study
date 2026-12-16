#!/usr/bin/env python3
"""tools/datachain/adapter/normalize.py <mode> [prefix] — DataChain output adapter.

Writes contract v2 on stdout, one record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>-

DataChain keeps no storage class, so the fifth field is always ``-``.

``list-storage-tsv`` (stdin, or ``--input``)
    The launcher's stream, one physical line per row, LF-terminated::

        key<TAB>size<TAB>etag<TAB>last_modified

    The key is ``FileRow.path`` as UTF-8 with backslash, TAB, LF and CR written
    as ``\\\\``, ``\\t``, ``\\n``, ``\\r`` (``build/datachain-list.py``), so every
    row is one line and a completed listing ends in LF. ``last_modified`` is a
    Python ``datetime.isoformat()``: it must carry a UTC offset of zero, and is
    cut to whole seconds. An empty ETag (DataChain's value when a listing entry
    carries none) is written as the contract's unexposed ``-``.

``read-storage-snapshot`` (``--dataset DIR``)
    DataChain's catalog directory (``DATACHAIN_DIR``), whose SQLite ``db`` must
    hold exactly one listing snapshot: one dataset in the ``system`` namespace's
    ``listing`` project named ``lst__current__`` plus the sanitised listing URI,
    which must decode to ``s3://BUCKET/PREFIX`` for the requested prefix and
    the bucket every row names as its source, with one version whose
    status is complete (4), whose table
    ``src_<namespace>_<project>_<name>_<version with . as _>`` exists and holds
    exactly the version's ``num_objects`` rows, every one current, not deleted
    and without a version id; an empty ETag is written as ``-``. Rows come out
    in ``sys__id`` order. DataChain
    stores a time as naive UTC text, ``YYYY-MM-DD HH:MM:SS[.ffffff]``; it is cut
    to whole seconds. The database is opened read-only and immutable, and is
    refused if a non-empty write-ahead log or rollback journal lies beside it
    (an immutable reader would not see it); nothing in the directory is changed.

Refused, in counting and in normalisation alike (one decoder serves both): a
line that is not four fields, an unknown escape or a trailing backslash, a key
that decodes to TAB, LF or CR (the contract cannot frame it), an empty key, a
key outside the requested prefix, an unterminated last line, a time that is
not UTC, and any snapshot that is not exactly the one described above. A
refusal raises. Counting then fails, so the worker records a row-count error
and no count; normalisation exits 1, possibly after writing the rows that
preceded the refused one, and the harness rejects that output.

This is right for everything the pinned launcher and DataChain 0.63.4 write
under the way the harness invokes them; it is not a defence against a
hand-crafted stream or database.
"""

from __future__ import annotations

import re
import sqlite3
import sys
from collections.abc import Iterator, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, Any

from benchmark.runtime.contract import ContractViolation, Record, emit
from benchmark.runtime.duckdb_adapter import iter_lf_lines
from benchmark.runtime.normalizer_cli import normalizer_main

UNKNOWN_MODE_EXIT = 2
STREAM_MODES = frozenset({"list-storage-tsv"})
DATASET_MODES = frozenset({"read-storage-snapshot"})
MODES = STREAM_MODES | DATASET_MODES
STATE_DIR = "datachain"
"""The sink directory ``command.py`` names as ``DATACHAIN_DIR``."""

COMPLETE = 4
"""``DatasetStatus.COMPLETE`` (``src/datachain/dataset.py`` @8b7e923)."""

LISTING_NAME_PREFIX = "lst__current__"
"""A ``versions=False`` listing's dataset name: ``lst__current__`` plus the listing
URI as ``_sanitize_ds_name`` encodes it (``src/datachain/lib/listing.py:47,54,388-475``
@8b7e923)."""
_DS_DECODE_RE = re.compile(r"_y([0-9a-f]{4}|_y)|_z([0-9a-f]{6}|_z)|_x(_x|[0-9a-f]{2})")

_ESCAPES = {b"\\": b"\\", b"t": b"\t", b"n": b"\n", b"r": b"\r"}
_STORED_TIME = re.compile(r"\A(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})(?:\.\d{1,6})?\Z")


class DataChainOutputError(ValueError):
    """The product is not one the pinned launcher and DataChain write."""


def _unescape(raw: bytes, number: int) -> bytes:
    if b"\\" not in raw:
        return raw
    out = bytearray()
    index = 0
    while index < len(raw):
        byte = raw[index : index + 1]
        if byte != b"\\":
            out += byte
            index += 1
            continue
        escaped = _ESCAPES.get(raw[index + 1 : index + 2])
        if escaped is None:
            raise DataChainOutputError(f"line {number}: key has an unknown or trailing escape")
        out += escaped
        index += 2
    return bytes(out)


def _desanitize(encoded: str) -> str:
    """``_desanitize_ds_name`` (``src/datachain/lib/listing.py:452-475`` @8b7e923)."""

    def replace(match: re.Match[str]) -> str:
        bmp, wide, low = match.groups()
        if bmp is not None:
            return "_y" if bmp == "_y" else chr(int(bmp, 16))
        if wide is not None:
            return "_z" if wide == "_z" else chr(int(wide, 16))
        return "_x" if low == "_x" else chr(int(low, 16))

    return _DS_DECODE_RE.sub(replace, encoded)


def _utc_seconds(value: datetime, number: int) -> str:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise DataChainOutputError(f"line {number}: time {value.isoformat()} is not UTC")
    # Zero-padded by hand: strftime's %Y drops leading zeroes on glibc.
    return (
        f"{value.year:04d}-{value.month:02d}-{value.day:02d}"
        f"T{value.hour:02d}:{value.minute:02d}:{value.second:02d}Z"
    )


def _in_scope(key: bytes, prefix: bytes, where: str) -> bytes:
    if not key.startswith(prefix):
        raise DataChainOutputError(f"{where}: key {key!r} is outside the requested prefix")
    return key


def _stream_records(data: Any, prefix: bytes) -> Iterator[Record]:
    pending: bytes | None = None
    number = 0
    for line in iter_lf_lines(data):
        if pending is not None:
            record = _stream_record(pending, number)
            _in_scope(record.key, prefix, f"line {number}")
            yield record
        number += 1
        pending = line
    if pending:
        raise DataChainOutputError(f"line {number}: the last line is not terminated")


def _stream_record(line: bytes, number: int) -> Record:
    fields = line.split(b"\t")
    if len(fields) != 4:
        raise DataChainOutputError(f"line {number}: {len(fields)} fields, expected 4")
    raw_key, size, etag, stamp = fields
    try:
        when = datetime.fromisoformat(stamp.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise DataChainOutputError(f"line {number}: time is not ISO 8601: {exc}") from None
    try:
        return Record(
            key=_unescape(raw_key, number),
            size=size.decode("ascii"),
            etag=etag.decode("ascii") or None,
            mtime=_utc_seconds(when, number),
        )
    except UnicodeDecodeError:
        raise DataChainOutputError(f"line {number}: size or etag is not ASCII") from None
    except ContractViolation as exc:
        raise DataChainOutputError(f"line {number}: {exc}") from None


def _one(connection: sqlite3.Connection, sql: str, what: str) -> tuple[Any, ...]:
    rows = connection.execute(sql).fetchall()
    if len(rows) != 1:
        raise DataChainOutputError(f"the catalog holds {len(rows)} {what}, expected exactly one")
    return tuple(rows[0])


def _snapshot_records(directory: Path, prefix: str) -> Iterator[Record]:
    database = directory / "db"
    if not database.is_file():
        raise DataChainOutputError(f"{directory} holds no DataChain catalog (db)")
    for suffix in ("-wal", "-journal"):
        pending = directory / f"db{suffix}"
        if pending.exists() and pending.stat().st_size:
            # Opened immutable, the reader would not see what this file holds.
            raise DataChainOutputError(f"the catalog has an unapplied db{suffix} file")
    # as_uri() percent-encodes the path, so `%`, `?` and `#` in it stay path.
    uri = f"{database.resolve().as_uri()}?mode=ro&immutable=1"
    connection = sqlite3.connect(uri, uri=True)
    try:
        dataset_id, name, namespace, project = _one(
            connection,
            "SELECT d.id, d.name, n.name, p.name FROM datasets d "
            "JOIN projects p ON p.id = d.project_id JOIN namespaces n ON n.id = p.namespace_id",
            "datasets",
        )
        listing = _desanitize(str(name).removeprefix(LISTING_NAME_PREFIX))
        if (
            (namespace, project) != ("system", "listing")
            or not str(name).startswith(LISTING_NAME_PREFIX)
            or not listing.startswith("s3://")
        ):
            raise DataChainOutputError(
                f"the catalog's dataset {namespace}.{project}.{name} is not a current-object "
                "S3 listing snapshot"
            )
        bucket, slash, scope = listing.removeprefix("s3://").partition("/")
        if not bucket or not slash or scope != prefix:
            raise DataChainOutputError(
                f"the snapshot lists {listing!r}, not the requested prefix {prefix!r}"
            )
        source = f"s3://{bucket}"
        version, status, objects = _one(
            connection,
            f"SELECT version, status, num_objects FROM datasets_versions "
            f"WHERE dataset_id = {int(dataset_id)}",
            "snapshot versions",
        )
        if status != COMPLETE:
            raise DataChainOutputError(f"snapshot version {version} has status {status}")
        table = f"src_{namespace}_{project}_{name}_{str(version).replace('.', '_')}"
        quoted = '"' + table.replace('"', '""') + '"'
        if not connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone():
            raise DataChainOutputError(f"snapshot table {table} is absent")
        (count,) = _one(connection, f"SELECT count(*) FROM {quoted}", "counts")
        if count != objects:
            raise DataChainOutputError(f"snapshot holds {count} rows, its version says {objects}")
        rows = connection.execute(
            "SELECT sys__id, file__source, file__path, file__size, file__etag, "
            "file__last_modified, file__version, file__is_latest, file__is_deleted "
            f"FROM {quoted} ORDER BY sys__id"
        )
        scope_bytes = prefix.encode("utf-8")
        for number, row_source, path, size, etag, stamp, file_version, latest, deleted in rows:
            if row_source != source:
                raise DataChainOutputError(f"row {number} names source {row_source!r}")
            if file_version != "" or latest != 1 or deleted != 0:
                raise DataChainOutputError(f"row {number} is not a current, unversioned object")
            if not isinstance(path, str) or not isinstance(size, int):
                raise DataChainOutputError(f"row {number} has no text path or integer size")
            if not isinstance(stamp, str) or (match := _STORED_TIME.fullmatch(stamp)) is None:
                raise DataChainOutputError(f"row {number}: stored time {stamp!r} is not UTC text")
            if not isinstance(etag, str):
                raise DataChainOutputError(f"row {number} has no text etag")
            try:
                yield Record(
                    key=_in_scope(path.encode("utf-8"), scope_bytes, f"row {number}"),
                    size=str(size),
                    etag=etag or None,
                    mtime=f"{match.group(1)}T{match.group(2)}Z",
                )
            except (UnicodeEncodeError, ContractViolation) as exc:
                raise DataChainOutputError(f"row {number}: {exc}") from None
    finally:
        connection.close()


def _records(data: Any, mode: str, prefix: str, dataset: Path | None) -> Iterator[Record]:
    if mode in DATASET_MODES:
        if dataset is None:
            raise DataChainOutputError(f"mode {mode} reads DataChain's catalog directory")
        return _snapshot_records(dataset, prefix)
    return _stream_records(data, prefix.encode("utf-8"))


def count_rows(data: Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    """The worker's count: the normaliser's own decoder, with no output."""
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    dataset = Path(native_root) / STATE_DIR if native_root and mode in DATASET_MODES else None
    return sum(1 for _record in _records(data, mode, prefix, dataset))


def normalize(
    out: IO[bytes],
    data: Any,
    mode: str,
    prefix: str = "",
    dataset: str = "",
    config: Mapping[str, object] | None = None,
) -> int:
    if mode not in MODES:
        print(f"normalize.py: unknown mode: {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    try:
        for record in _records(data, mode, prefix, Path(dataset) if dataset else None):
            emit(
                out,
                record.key,
                size=record.size,
                etag=record.etag,
                mtime=record.mtime,
            )
    except (DataChainOutputError, ContractViolation, sqlite3.Error) as exc:
        print(f"normalize.py: {mode}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def _positional_first(argv: list[str]) -> list[str]:
    """Read the harness's layout: ``MODE PREFIX`` first, then options.

    The harness always invokes ``normalize.py MODE PREFIX --input|--dataset ...
    --config ...`` (``_normalizer_command`` in ``benchmark/src/benchmark/adapters.py``),
    with the prefix present even when empty. A prefix the adapter accepts is
    empty or ends in ``/`` and can look like an option (``-a/``, ``--help/``), so
    such a token after a mode is the prefix, taken literally: the two are moved
    behind ``--``, where argparse reads them as positionals. Any other token
    after the mode (``--dataset``, ``--input``) is an option, and the prefix was
    left out.
    """
    if len(argv) >= 2 and argv[0] in MODES and (argv[1] == "" or argv[1].endswith("/")):
        return [*argv[2:], "--", argv[0], argv[1]]
    return argv


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize,
        modes=MODES,
        prog="datachain normalize",
        argv=_positional_first(list(sys.argv[1:] if argv is None else argv)),
        error_exit=UNKNOWN_MODE_EXIT,
        dataset_modes=DATASET_MODES,
    )


if __name__ == "__main__":
    sys.exit(main())
