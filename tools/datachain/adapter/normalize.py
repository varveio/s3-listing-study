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
    cut to whole seconds.

``read-storage-snapshot`` (``--dataset DIR``)
    DataChain's catalog directory (``DATACHAIN_DIR``), whose SQLite ``db`` must
    hold exactly one listing snapshot: one dataset named ``lst__current__s3://…``
    in the ``system`` namespace's ``listing`` project, with one version whose
    status is complete (4), whose table
    ``src_<namespace>_<project>_<name>_<version with . as _>`` exists and holds
    exactly the version's ``num_objects`` rows, every one current, not deleted
    and without a version id. Rows come out in ``sys__id`` order. DataChain
    stores a time as naive UTC text, ``YYYY-MM-DD HH:MM:SS[.ffffff]``; it is cut
    to whole seconds. The database is opened read-only and immutable, and is
    refused if a non-empty write-ahead log or rollback journal lies beside it
    (an immutable reader would not see it); nothing in the directory is changed.

Refused, in counting and in normalisation alike (one decoder serves both): a
line that is not four fields, an empty ETag, an unknown escape or a trailing backslash, a key
that decodes to TAB, LF or CR (the contract cannot frame it), an empty key, an
unterminated last line, a time that is not UTC, and any snapshot that is not
exactly the one described above. A refusal raises; the harness records it as a
row-count error or a normalisation gap, never as rows.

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

LISTING_NAME_PREFIX = "lst__current__s3://"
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


def _utc_seconds(value: datetime, number: int) -> str:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise DataChainOutputError(f"line {number}: time {value.isoformat()} is not UTC")
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _stream_records(data: Any) -> Iterator[Record]:
    pending: bytes | None = None
    number = 0
    for line in iter_lf_lines(data):
        if pending is not None:
            yield _stream_record(pending, number)
        number += 1
        pending = line
    if pending:
        raise DataChainOutputError(f"line {number}: the last line is not terminated")


def _stream_record(line: bytes, number: int) -> Record:
    fields = line.split(b"\t")
    if len(fields) != 4:
        raise DataChainOutputError(f"line {number}: {len(fields)} fields, expected 4")
    raw_key, size, etag, stamp = fields
    if not etag:
        raise DataChainOutputError(f"line {number}: the row has no etag")
    try:
        when = datetime.fromisoformat(stamp.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise DataChainOutputError(f"line {number}: time is not ISO 8601: {exc}") from None
    try:
        return Record(
            key=_unescape(raw_key, number),
            size=size.decode("ascii"),
            etag=etag.decode("ascii"),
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


def _snapshot_records(directory: Path) -> Iterator[Record]:
    database = directory / "db"
    if not database.is_file():
        raise DataChainOutputError(f"{directory} holds no DataChain catalog (db)")
    for suffix in ("-wal", "-journal"):
        pending = directory / f"db{suffix}"
        if pending.exists() and pending.stat().st_size:
            # Opened immutable, the reader would not see what this file holds.
            raise DataChainOutputError(f"the catalog has an unapplied db{suffix} file")
    uri = f"file:{database.resolve().as_posix()}?mode=ro&immutable=1"
    connection = sqlite3.connect(uri, uri=True)
    try:
        dataset_id, name, namespace, project = _one(
            connection,
            "SELECT d.id, d.name, n.name, p.name FROM datasets d "
            "JOIN projects p ON p.id = d.project_id JOIN namespaces n ON n.id = p.namespace_id",
            "datasets",
        )
        if (namespace, project) != ("system", "listing") or not str(name).startswith(
            LISTING_NAME_PREFIX
        ):
            raise DataChainOutputError(
                f"the catalog's dataset {namespace}.{project}.{name} is not a current-object "
                "S3 listing snapshot"
            )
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
            "SELECT sys__id, file__path, file__size, file__etag, file__last_modified, "
            f"file__version, file__is_latest, file__is_deleted FROM {quoted} ORDER BY sys__id"
        )
        for number, path, size, etag, stamp, file_version, latest, deleted in rows:
            if file_version != "" or latest != 1 or deleted != 0:
                raise DataChainOutputError(f"row {number} is not a current, unversioned object")
            if not isinstance(path, str) or not isinstance(size, int):
                raise DataChainOutputError(f"row {number} has no text path or integer size")
            if not isinstance(stamp, str) or (match := _STORED_TIME.fullmatch(stamp)) is None:
                raise DataChainOutputError(f"row {number}: stored time {stamp!r} is not UTC text")
            if not isinstance(etag, str) or not etag:
                raise DataChainOutputError(f"row {number} has no etag")
            try:
                yield Record(
                    key=path.encode("utf-8"),
                    size=str(size),
                    etag=etag,
                    mtime=f"{match.group(1)}T{match.group(2)}Z",
                )
            except (UnicodeEncodeError, ContractViolation) as exc:
                raise DataChainOutputError(f"row {number}: {exc}") from None
    finally:
        connection.close()


def _records(data: Any, mode: str, dataset: Path | None) -> Iterator[Record]:
    if mode in DATASET_MODES:
        if dataset is None:
            raise DataChainOutputError(f"mode {mode} reads DataChain's catalog directory")
        return _snapshot_records(dataset)
    return _stream_records(data)


def count_rows(data: Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    """The worker's count: the normaliser's own decoder, with no output."""
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    dataset = Path(native_root) / STATE_DIR if native_root and mode in DATASET_MODES else None
    return sum(1 for _record in _records(data, mode, dataset))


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
        for record in _records(data, mode, Path(dataset) if dataset else None):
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
    with the prefix present even when empty. A prefix the adapter accepts can
    look like an option (``-a/``, ``--help/``), so whatever follows a mode is the
    prefix, taken literally: the two are moved behind ``--``, where argparse
    reads them as positionals. A mode followed by nothing is left as it is.
    """
    if len(argv) >= 2 and argv[0] in MODES:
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
