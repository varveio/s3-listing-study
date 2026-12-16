#!/usr/bin/env python3
"""normalize.py <mode> [prefix] — Daft 0.7.26 output adapter.

Reads the JSON Lines file the study's launcher (``build/daft_list.py``) wrote
from ``daft.from_glob_path(...).iter_rows()`` and writes contract v2 on stdout,
one record per line::

    key<TAB>size<TAB>-<TAB>-<TAB>-

Each input line is one JSON object with exactly two members, ``path`` and
``size``, as Daft emitted them: ``path`` is ``s3://<bucket>/<key>`` with the key
as the AWS SDK returned it (``src/daft-io/src/s3_like.rs:1008-1022`` @aad22b9),
and ``size`` is the object's byte count. ETag, modification time and storage
class do not exist on this path: Daft drops them before Python sees a row
(claim ``two-of-five-fields``), so the three columns are always ``-`` and are
never synthesised.

From path to key. The bucket is everything between ``s3://`` and the next
``/``; the key is the remainder, byte for byte as UTF-8. The path is never
parsed with Daft's or ``urllib``'s URL rules: Daft's own parser strips every
leading ``/`` from a key (``src/daft-io/src/utils.rs:43-46`` @aad22b9), so key
``/a`` would come back as ``a``.

BOUNDARY. This adapter is right for everything the pinned launcher can write
and every way the harness invokes it: one JSON object per line, LF-terminated,
ASCII-escaped. It refuses what it cannot represent or what contradicts the
request: a line that is not such an object; a path that is not ``s3://``, has no
key, or names a second bucket; a key outside the requested prefix; a key
holding TAB, LF or CR (which contract v2 cannot carry); a null,
negative or non-integer size (the mode declares ``size``; a null would not be
evidence of an upstream fault, but a size is never manufactured); and a file
whose last line is not terminated. It does not add or remove rows: the objects
Daft's glob filters out (zero-byte keys ending ``/`` and Spark/Databricks marker
names, claim ``glob-filters-markers``) stay absent, and a duplicate path Daft
emitted stays visible. It does not establish that a listing is complete, and it
is no defence against a file crafted to pass these checks. The normaliser is
not handed the target bucket (the harness passes mode, prefix, product and
config only), so the check against the requested bucket is the launcher's;
here every row must name the same one.

A refusal is a ``ContractViolation`` and a nonzero exit. The normaliser streams,
so rows before the refused line may already be on stdout; the harness discards
the output of a normaliser that exits nonzero.

ONE VALIDATION, TWO ENTRY POINTS. ``count_rows`` (the worker, after the clock
stops) and ``normalize`` (the verifier) run the same pipeline over the same
bytes, so they count the same rows or both refuse.

Empty input. A 0-byte file is an empty listing: the launcher writes nothing for
a scope with no rows.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator, Mapping
from typing import IO, Any

from benchmark.runtime.contract import UNFRAMEABLE_BYTES, ContractViolation, emit
from benchmark.runtime.duckdb_adapter import iter_lf_lines
from benchmark.runtime.normalizer_cli import normalizer_main

UNKNOWN_MODE_EXIT = 2
SCHEME = "s3://"
MEMBERS = frozenset({"path", "size"})
MODES = frozenset({"glob-jsonl"})


class Refused(ValueError):
    """The product is not one this adapter can turn into contract rows."""


def _members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for name, value in pairs:
        if name in found:
            raise Refused(f"member {name!r} appears twice")
        found[name] = value
    return found


def _check_prefix(prefix: str) -> None:
    if prefix and not prefix.endswith("/"):
        raise Refused(f"prefix must be empty or end with '/': {prefix!r}")


def rows(data: Any, prefix: str = "") -> Iterator[tuple[bytes, int]]:
    """Every row as ``(key bytes, size)``, validated; raises :class:`Refused`."""
    _check_prefix(prefix)
    bucket: str | None = None
    previous: bytes | None = None
    number = 0
    for line in iter_lf_lines(data):
        if previous is not None:
            number += 1
            name, raw, size = _row(previous, number, prefix)
            if bucket is None:
                bucket = name
            elif name != bucket:
                raise Refused(f"line {number}: path names bucket {name!r} after {bucket!r}")
            yield raw, size
        previous = line
    if previous:
        raise Refused(f"line {number + 1} is not terminated by LF: the file is truncated")


def _decode(line: bytes, number: int) -> Mapping[str, Any]:
    if not line:
        raise Refused(f"line {number} is empty")
    try:
        value = json.loads(line.decode("utf-8"), object_pairs_hook=_members)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Refused(f"line {number} is not one JSON object: {exc}") from None
    if not isinstance(value, dict) or set(value) != MEMBERS:
        raise Refused(f"line {number} is not an object with exactly 'path' and 'size'")
    return value


def _row(line: bytes, number: int, prefix: str) -> tuple[str, bytes, int]:
    value = _decode(line, number)
    path, size = value["path"], value["size"]
    if not isinstance(path, str) or not path.startswith(SCHEME):
        raise Refused(f"line {number}: path is not an s3:// string: {path!r}")
    name, slash, key = path[len(SCHEME) :].partition("/")
    if not name or not slash:
        raise Refused(f"line {number}: path names no bucket and key: {path!r}")
    if not key:
        raise Refused(f"line {number}: path has an empty key: {path!r}")
    if not key.startswith(prefix):
        raise Refused(f"line {number}: key {key!r} is outside the requested prefix {prefix!r}")
    try:
        raw = key.encode("utf-8")
    except UnicodeEncodeError:
        raise Refused(f"line {number}: key is not representable as UTF-8: {key!r}") from None
    if any(byte in raw for byte in UNFRAMEABLE_BYTES):
        raise Refused(f"line {number}: key holds TAB, LF or CR, which contract v2 cannot carry")
    if isinstance(size, bool) or not isinstance(size, int):
        raise Refused(f"line {number}: size is not an integer: {size!r}")
    if size < 0:
        raise Refused(f"line {number}: size is negative: {size!r}")
    return name, raw, size


def count_rows(data: Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    return sum(1 for _ in rows(data, prefix))


def normalize(
    out: IO[bytes],
    data: Any,
    mode: str,
    prefix: str = "",
    config: Mapping[str, object] | None = None,
) -> int:
    if mode not in MODES:
        print(f"normalize.py: unknown mode: {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    try:
        for key, size in rows(data, prefix):
            emit(out, key, size=size)
    except Refused as exc:
        raise ContractViolation(str(exc)) from None
    return 0


def _positional_first(argv: list[str]) -> list[str]:
    """Read the harness's layout: ``MODE PREFIX`` first, then options.

    The harness always invokes ``normalize.py MODE PREFIX --input FILE --config
    JSON`` (``_normalizer_command`` in ``benchmark/src/benchmark/adapters.py``),
    with the prefix present even when empty. An S3 prefix can be any string, such
    as ``-a/`` or ``--input/``, so whatever follows a mode is the prefix, taken
    literally: the two are moved behind ``--``, where argparse reads them as
    positionals and never as options. A mode followed by nothing is left as it is.
    """
    if len(argv) >= 2 and argv[0] in MODES:
        return [*argv[2:], "--", argv[0], argv[1]]
    return argv


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize,
        modes=MODES,
        prog="daft normalize",
        argv=_positional_first(list(sys.argv[1:] if argv is None else argv)),
        error_exit=UNKNOWN_MODE_EXIT,
    )


if __name__ == "__main__":
    sys.exit(main())
