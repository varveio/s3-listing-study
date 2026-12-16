#!/usr/bin/env python3
"""normalize.py <mode> [prefix] --dataset DIR — disky `bulk-list -a` output adapter.

Reads the listing directory disky wrote and writes contract v2 on stdout, one
record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where unexposed)

The product (``src/disk_tree/find/bulk_adaptive.py`` and ``bulk.py`` @1e0b516).
``-o DIR`` receives ``shard-NN-NNNN.parquet`` files (``NN`` the worker process,
``NNNN`` its shard number), each with the columns ``bucket``, ``name``,
``size_bytes``, ``created``, ``storage_class_id``, ``generation`` and
``version``, and, written last and only when the run finished and its
duplicate-key check passed, ``_SUCCESS.json``: the bucket, the prefix as given,
``objects`` (the rows written), ``mode`` ``adaptive``, every finished range as
``[start, end, rows]`` sorted by start, and two times. An empty listing is one
shard with no rows. Both modes here write this shape.

The five fields. ``name`` is the key, ``size_bytes`` the size, ``version`` the
ETag as S3 sent it (quoted; the quotes are removed), and ``created`` the
LastModified time, truncated to the second. ``storage_class_id`` is not mapped:
the adaptive path codes S3's class string with the GCS table, so 1 is STANDARD
and 0 is every other class, an absent class and a row built from a HeadObject
answer alike; ``-`` is emitted. ``generation`` is null for S3 and is required
to be.

BOUNDARY. This adapter accepts a listing when disky marked it finished and
every check it can make passes: the directory holds exactly the marker and
shards; the marker has disky's exact member set, the requested prefix, and
ranges that tile the requested scope in order with row counts summing to
``objects``; every shard has disky's schema and the marker's bucket; the rows
number ``objects``; every key is in the requested prefix and appears once; and
every row is representable as a contract record (a key holding TAB, LF or CR
is refused, as for every capsule). It refuses a directory without the marker,
which is what a failed run and a run whose duplicate check fired both leave.
It does not establish that a listing is complete: the marker is disky's own
account of its run, and a key missing from every range is invisible to it. It
is no defence against a product crafted to be consistent.

ONE VALIDATION, TWO ENTRY POINTS. ``count_rows`` (the worker, after the clock
stops, given the sink) and ``normalize`` (the verifier, given the directory)
run the same pipeline: every row is decoded and validated in both.

Paths. DuckDB interprets the paths it reads (glob syntax selects other files,
a ``column=value`` directory adds a column), so no shard is read from the
listing directory: each is copied into a private temporary directory under a
fixed plain name and read from there with Hive partitioning and the other
discovery options off. Rows are emitted in key-byte order, so the same listing
always normalises to the same bytes whichever process wrote which shard.

The adapter runs on the HOST, AFTER the wrapper's clock stops.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import sys
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import IO, Any

from benchmark.runtime.contract import RECORD_SEPARATOR, ContractViolation, Record
from benchmark.runtime.duckdb_adapter import FETCH_BATCH, connect
from benchmark.runtime.normalizer_cli import normalizer_main

UNKNOWN_MODE_EXIT = 2

MODES = frozenset({"adaptive", "serial"})
DATASET_MODES = MODES
"""Both modes write a directory; the worker and the verifier hand over its path."""

DATASET_NAME = "listing"
"""The directory under the sink that `command.py` points `-o` at."""

MARKER = "_SUCCESS.json"
MARKER_KEYS = frozenset({"bucket", "prefix", "objects", "mode", "ranges", "started", "finished"})
SHARD_RE = re.compile(r"shard-[0-9]{2,}-[0-9]{4,}\.parquet")
COLUMNS = (
    ("bucket", "VARCHAR"),
    ("name", "VARCHAR"),
    ("size_bytes", "BIGINT"),
    ("created", "TIMESTAMP WITH TIME ZONE"),
    ("storage_class_id", "BIGINT"),
    ("generation", "BIGINT"),
    ("version", "VARCHAR"),
)
"""disky's shard schema for an S3 listing without ``-c`` (``entries_to_frame``
and ``write_empty_shard``, ``src/disk_tree/find/bulk.py`` @1e0b516), as DuckDB
reads it."""

MAX_CODE_POINT = 0x10FFFF
GLOB_SYNTAX = frozenset("*?[]{}\\")


class DiskyOutputError(ValueError):
    """The listing directory is not one this adapter can represent."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DiskyOutputError(message)


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _value in pairs]
    _require(len(keys) == len(set(keys)), f"{MARKER} repeats a member")
    return dict(pairs)


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def next_prefix(prefix: str) -> str | None:
    """The smallest key after every key under ``prefix``; disky's own rule.

    ``next_prefix`` in ``src/disk_tree/find/bulk_adaptive.py:195-205`` @1e0b516:
    bump the last code point below U+10FFFF, skipping surrogates, and drop what
    follows it. ``None`` is unbounded.
    """
    for index in reversed(range(len(prefix))):
        code = ord(prefix[index])
        if code < MAX_CODE_POINT:
            following = code + 1
            if 0xD800 <= following <= 0xDFFF:
                following = 0xE000
            return prefix[:index] + chr(following)
    return None


def _staging_root() -> str:
    """A writable temporary root whose spelling DuckDB reads literally."""
    for root in (tempfile.gettempdir(), "/tmp", "/var/tmp"):
        try:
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
    raise DiskyOutputError("no writable temporary directory has a path DuckDB reads literally")


class Listing:
    """One disky listing directory, its marker checked on construction."""

    def __init__(self, root: Path, prefix: str, mode: str) -> None:
        _require(root.is_dir() and not root.is_symlink(), f"listing directory is missing: {root}")
        entries = sorted(os.listdir(root))
        _require(
            MARKER in entries,
            f"no {MARKER}: disky did not mark this listing finished (a failed range, an "
            "interrupted run, or a duplicate-key check that fired leaves shards without it)",
        )
        shards = [name for name in entries if name != MARKER]
        for name in shards:
            _require(SHARD_RE.fullmatch(name) is not None, f"unexpected entry in listing: {name!r}")
        for name in entries:
            _require(stat.S_ISREG(os.lstat(root / name).st_mode), f"{name} is not a regular file")
        _require(bool(shards), "the listing holds no shard")
        self.root = root
        self.shards = shards
        self.prefix = prefix
        try:
            marker = json.loads(
                (root / MARKER).read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicates
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DiskyOutputError(f"{MARKER} is unreadable: {exc}") from None
        _require(isinstance(marker, dict), f"{MARKER} is not an object")
        _require(
            set(marker) == MARKER_KEYS,
            f"{MARKER} members are {sorted(marker)}, not {sorted(MARKER_KEYS)}",
        )
        _require(marker["mode"] == "adaptive", f"{MARKER} mode is {marker['mode']!r}")
        _require(
            isinstance(marker["bucket"], str) and bool(marker["bucket"]),
            f"{MARKER} names no bucket",
        )
        _require(
            marker["prefix"] == (prefix or None),
            f"{MARKER} lists prefix {marker['prefix']!r}; the harness asked for {prefix!r}",
        )
        _require(_count(marker["objects"]), f"{MARKER} objects is not a count")
        for name in ("started", "finished"):
            _require(isinstance(marker[name], str), f"{MARKER} {name} is not a time")
        self.bucket: str = marker["bucket"]
        self.objects: int = marker["objects"]
        self.ranges: list[tuple[str, str | None, int]] = []
        self._check_ranges(marker["ranges"])
        if mode == "serial":
            # -P 1 -w 1 never donates, so its one seed range is its only range.
            _require(
                len(self.ranges) == 1,
                f"{MARKER} records {len(self.ranges)} ranges; a serial run records one",
            )

    def _check_ranges(self, ranges: Any) -> None:
        """The finished ranges tile the requested scope, in order, and sum to ``objects``."""
        _require(isinstance(ranges, list) and bool(ranges), f"{MARKER} records no range")
        expected = self.prefix
        total = 0
        for index, entry in enumerate(ranges):
            _require(
                isinstance(entry, list) and len(entry) == 3,
                f"{MARKER} range {index} is not [start, end, rows]",
            )
            start, end, rows = entry
            _require(
                start == expected,
                f"{MARKER} range {index} starts at {start!r}; the scope continues at {expected!r}",
            )
            _require(
                end is None or (isinstance(end, str) and end > start),
                f"{MARKER} range {index} ends at {end!r}",
            )
            _require(_count(rows), f"{MARKER} range {index} rows is not a count")
            self.ranges.append((start, end, rows))
            total += rows
            expected = end
            if end is None:
                _require(index == len(ranges) - 1, f"{MARKER} range {index} is unbounded early")
        _require(
            expected == next_prefix(self.prefix),
            f"{MARKER} ranges end at {expected!r}, not at the end of the scope",
        )
        _require(
            total == self.objects,
            f"{MARKER} ranges hold {total} rows; it records {self.objects} objects",
        )

    def records(self) -> Iterator[Record]:
        with tempfile.TemporaryDirectory(prefix="disky-shards-", dir=_staging_root()) as staging:
            yield from self._records(Path(staging))

    def _records(self, staging: Path) -> Iterator[Record]:
        connection = connect()
        spill = staging / "spill"
        spill.mkdir()
        connection.execute("SET temp_directory = ?", [str(spill)])
        staged: list[str] = []
        for number, name in enumerate(self.shards):
            path = staging / f"shard-{number:06d}.parquet"
            shutil.copyfile(self.root / name, path)
            try:
                described = connection.execute(
                    "SELECT column_name, column_type FROM (DESCRIBE SELECT * FROM "
                    "read_parquet($path, hive_partitioning = false, union_by_name = false, "
                    "filename = false, file_row_number = false))",
                    {"path": str(path)},
                ).fetchall()
            except Exception as exc:  # DuckDB's error classes are not importable here
                raise DiskyOutputError(f"{name} is unreadable: {exc}") from None
            _require(
                tuple(described) == COLUMNS,
                f"{name} has columns {described}, not disky's {list(COLUMNS)}",
            )
            staged.append(str(path))
        try:
            result = connection.execute(QUERY, {"paths": staged})
        except Exception as exc:
            raise DiskyOutputError(f"the shards are unreadable: {exc}") from None
        prefix = self.prefix.encode("utf-8")
        previous: bytes | None = None
        emitted = 0
        # The range each key falls in, walked in step with the sorted keys:
        # every half-open range must hold exactly the rows the marker gives it.
        ranges = iter(enumerate(self.ranges))
        current = next(ranges)
        held = 0

        def close(index: int, entry: tuple[str, str | None, int], count: int) -> None:
            start, end, rows = entry
            _require(
                count == rows,
                f"range {index} [{start!r}, {end!r}) holds {count} keys; {MARKER} records {rows}",
            )

        while rows := result.fetchmany(FETCH_BATCH):
            for bucket, name, size, etag, mtime, generation in rows:
                _require(bucket == self.bucket, f"a row names bucket {bucket!r}")
                _require(name is not None, "a row has no key")
                _require(generation is None, f"key {name!r} carries a generation")
                key = name.encode("utf-8")
                _require(key.startswith(prefix), f"key {key!r} is outside the prefix {prefix!r}")
                _require(
                    previous is None or previous < key,
                    f"key {key!r} is listed more than once",
                )
                previous = key
                _require(size is not None, f"key {key!r} has no size")
                while current[1][1] is not None and name >= current[1][1]:
                    close(*current, held)
                    following = next(ranges, None)
                    _require(following is not None, f"key {key!r} is past the last range")
                    assert following is not None
                    current, held = following, 0
                held += 1
                emitted += 1
                yield Record(
                    key=key,
                    size=size,
                    etag=_etag(etag, key),
                    mtime=mtime,
                    storage_class=None,
                )
        close(*current, held)
        for rest in ranges:
            close(*rest, 0)
        _require(
            emitted == self.objects,
            f"the shards hold {emitted} rows; {MARKER} records {self.objects}",
        )


def _etag(value: str | None, key: bytes) -> str | None:
    """S3's ETag without its quotes; a null stays unexposed."""
    if value is None:
        return None
    _require(
        len(value) > 2 and value[0] == value[-1] == '"' and '"' not in value[1:-1],
        f"key {key!r} has ETag {value!r}, not one quoted value",
    )
    return value[1:-1]


# Every option that would let DuckDB find, rename or add columns or files is
# off; the paths are the staged copies. `created` is truncated to the second.
QUERY = """
    SELECT "bucket",
           "name",
           CAST("size_bytes" AS VARCHAR),
           "version",
           strftime(make_timestamp(epoch_us("created")), '%Y-%m-%dT%H:%M:%SZ'),
           "generation"
    FROM read_parquet(
        $paths,
        hive_partitioning = false,
        union_by_name = false,
        filename = false,
        file_row_number = false
    )
    ORDER BY encode("name")
"""


def count_rows(data: Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    """The worker's row count: the normaliser's own pipeline, with no output."""
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    _require(bool(native_root), "a disky listing is read from the sink")
    listing = Listing(Path(native_root) / DATASET_NAME, prefix, mode)
    return sum(1 for _record in listing.records())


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
) -> int:
    """Write contract records for the listing directory ``dataset``."""
    if mode not in MODES:
        print(f"normalize.py: unknown mode {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    try:
        _write(out, Listing(Path(dataset), prefix, mode).records())
    except (DiskyOutputError, ContractViolation) as exc:
        print(f"normalize.py: {mode}: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def _positional_first(argv: list[str]) -> list[str]:
    """``MODE PREFIX`` first, then options: the prefix is taken literally.

    The harness always passes the prefix, empty or not, right after the mode;
    an S3 prefix may be spelled like an option, so both are moved behind
    ``--``. A prefix the adapter accepts is empty or ends in ``/``, which no
    option does, so a second argument of any other spelling is left to be
    parsed as an option and the prefix may be omitted: ``MODE --dataset DIR``.
    """
    if len(argv) >= 2 and argv[0] in MODES and (argv[1] == "" or argv[1].endswith("/")):
        return [*argv[2:], "--", argv[0], argv[1]]
    return argv


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize,
        modes=MODES,
        prog="disky normalize",
        argv=_positional_first(list(sys.argv[1:] if argv is None else argv)),
        error_exit=UNKNOWN_MODE_EXIT,
        dataset_modes=DATASET_MODES,
    )


if __name__ == "__main__":
    sys.exit(main())
