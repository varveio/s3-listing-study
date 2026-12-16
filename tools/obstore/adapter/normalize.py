#!/usr/bin/env python3
"""tools/obstore/adapter/normalize.py <mode> [prefix] — obstore output adapter.

Reads the launcher's output (``tools/obstore/build/obstore_list.py``) on stdin,
writes contract v2 on stdout, one record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where unexposed)

The launcher prints one JSON object per row, LF-terminated, with exactly four
members, ASCII-escaped::

    {"path": "...", "size": 123, "e_tag": "\\"...\\"" | null,
     "last_modified": "YYYY-MM-DDTHH:MM:SS[.ffffff]+00:00"}

Field by field:

* key: ``path``, encoded as UTF-8 bytes. The ``\\uXXXX`` escapes are JSON's,
  so decoding restores the string obstore returned exactly. The contract
  refuses a key holding TAB, LF or CR, and so does this adapter.
* size: ``size``, a non-negative JSON integer, as decimal digits.
* etag: ``e_tag`` with one pair of surrounding double quotes removed; null
  becomes ``-``. An ETag that is not wrapped in one pair is emitted as given
  and refused by the contract if it carries a quote.
* mtime: ``last_modified`` truncated to whole seconds, never rounded, and
  stamped ``Z``. obstore hands the launcher a UTC datetime; any other offset is
  refused rather than converted.
* storage_class: always ``-``. object_store does not parse it from the
  response (``src/client/s3.rs:67-89`` @279572e).

Counting and normalizing share one reader (:func:`_records`): every line is
parsed and validated in both, so a product the normalizer would refuse is never
counted. A line that is not one such object, a blank line, an unknown, missing
or repeated member, and a final line with no LF (a truncated product) are
refused.
An empty product is zero rows.

LOSSY-KEY CAVEAT (tool-side, not adapter-side). obstore parses every returned
key with object_store's ``Path::parse`` before the launcher sees it
(``src/client/s3.rs:77-89`` @279572e): one leading and one trailing ``/`` are
stripped silently, so a key ``a/b/`` arrives as ``a/b`` and a key ``/`` as the
empty string; and a key with an empty interior segment, a ``.`` or ``..``
segment, or an ASCII control character fails its whole page and ends the
listing with an error, so it never arrives at all. Nothing downstream can
restore either case. The empty string is refused here (an S3 key is at least
one byte), which turns a listed ``/`` into an adapter refusal rather than a
wrong row. Every other rewritten key is emitted as obstore returned it; that is
the tool's fidelity limit, recorded so it is not mistaken for the adapter's.

``prefix`` (argv[2]) is accepted per the adapter contract and not needed:
obstore returns full keys from an unprefixed store.

The adapter runs on the HOST, AFTER the wrapper's clock stops.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator, Mapping
from typing import IO, Any

from benchmark.runtime.contract import RECORD_SEPARATOR, Record
from benchmark.runtime.duckdb_adapter import iter_lf_lines
from benchmark.runtime.normalizer_cli import normalizer_main

UNKNOWN_MODE_EXIT = 2

MODES = frozenset({"stream-jsonl"})
"""Declared rather than inferred, so the equivalence harness can name a mode no
committed payload exercises."""

MEMBERS = frozenset({"path", "size", "e_tag", "last_modified"})

_LAST_MODIFIED = re.compile(
    r"\A([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.[0-9]{1,6})?\+00:00\Z"
)
"""What ``datetime.isoformat()`` prints for a UTC time, with or without
microseconds; the fraction is matched only to be dropped."""


class ObstoreOutputError(ValueError):
    """The launcher's output is not something this adapter can represent."""


def _reject_constant(value: str) -> Any:
    raise ObstoreOutputError(f"non-finite JSON number {value}")


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A member named twice is refused, not silently overwritten by the last one."""
    names = [name for name, _value in pairs]
    if len(set(names)) != len(names):
        raise ObstoreOutputError(f"a JSON member is repeated: {sorted(names)}")
    return dict(pairs)


def _record(line: bytes, number: int) -> Record:
    where = f"line {number}"
    try:
        value = json.loads(
            line, parse_constant=_reject_constant, object_pairs_hook=_reject_duplicates
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ObstoreOutputError(f"{where}: not a JSON object: {exc}") from None
    if not isinstance(value, dict) or set(value) != MEMBERS:
        raise ObstoreOutputError(f"{where}: expected exactly the members {sorted(MEMBERS)}")
    path, size, e_tag, last_modified = (
        value["path"],
        value["size"],
        value["e_tag"],
        value["last_modified"],
    )
    if not isinstance(path, str):
        raise ObstoreOutputError(f"{where}: path is not a string")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        raise ObstoreOutputError(f"{where}: size is not a non-negative integer")
    if e_tag is not None and not isinstance(e_tag, str):
        raise ObstoreOutputError(f"{where}: e_tag is neither a string nor null")
    if not isinstance(last_modified, str):
        raise ObstoreOutputError(f"{where}: last_modified is not a string")
    match = _LAST_MODIFIED.fullmatch(last_modified)
    if match is None:
        raise ObstoreOutputError(
            f"{where}: last_modified is not a UTC ISO 8601 time: {last_modified!r}"
        )
    try:
        key = path.encode("utf-8")
    except UnicodeEncodeError:
        raise ObstoreOutputError(f"{where}: path is not valid Unicode text") from None
    etag = e_tag
    if etag is not None and len(etag) >= 2 and etag.startswith('"') and etag.endswith('"'):
        etag = etag[1:-1]
    # The contract's own validation, so counting refuses exactly what emitting would.
    return Record(key=key, size=str(size), etag=etag, mtime=match.group(1) + "Z")


def _records(data: bytes | Any) -> Iterator[Record]:
    pending: bytes | None = None
    number = 0
    for line in iter_lf_lines(data):
        if pending is not None:
            number += 1
            if not pending:
                raise ObstoreOutputError(f"line {number}: blank line")
            yield _record(pending, number)
        pending = line
    if pending:
        raise ObstoreOutputError(f"line {number + 1}: final line has no LF (truncated product)")


def count_rows(data: bytes | Any, mode: str, prefix: str = "", native_root: str = "") -> int:
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    return sum(1 for _ in _records(data))


def normalize(
    out: IO[bytes],
    data: bytes | Any,
    mode: str,
    prefix: str = "",
    config: Mapping[str, object] | None = None,
) -> int:
    if mode not in MODES:
        print(f"normalize.py: unknown mode: {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    for record in _records(data):
        out.write(record.to_line() + RECORD_SEPARATOR)
    return 0


def _positional_first(argv: list[str]) -> list[str]:
    """Read the harness's layout: ``MODE PREFIX`` first, then options.

    The harness always invokes ``normalize.py MODE PREFIX --input … --config …``
    (``_normalizer_command`` in ``benchmark/src/benchmark/adapters.py``), with the
    prefix present even when empty. An S3 prefix can be any string (``-1/``,
    ``--config=x/``), so whatever follows a mode is the prefix, taken literally:
    the two are moved behind ``--``, where argparse reads them as positionals and
    never as options. A mode followed by nothing is left as it is.
    """
    if len(argv) >= 2 and argv[0] in MODES:
        return [*argv[2:], "--", argv[0], argv[1]]
    return argv


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize,
        modes=MODES,
        prog="obstore normalize",
        argv=_positional_first(list(sys.argv[1:] if argv is None else argv)),
        error_exit=UNKNOWN_MODE_EXIT,
    )


if __name__ == "__main__":
    sys.exit(main())
