#!/usr/bin/env python3
"""tools/s3kor/adapter/normalize.py <mode> [prefix] — s3kor output adapter.

Reads s3kor's raw stdout for one mode on stdin, writes contract v2 on stdout, one
record per line::

    key<TAB>size<TAB>etag<TAB>mtime<TAB>storage_class   (`-` where unexposed)

Both modes are one physical line per entry. Framing and validation stay in the
shared contract through ``emit``.

s3kor's ``ls`` output contract at v0.2.2 (``list.go:180-196`` @ f6531dc)::

    list           one line per object: the FULL object key, nothing else.
    list-versions  one line per version or delete marker: "<versionId> <key>",
                   one space between.

Nothing else reaches stdout at v0.2.2: the custom-endpoint notice, errors and
the log-file notice all go to stderr. v0.0.37 printed the custom-endpoint notice
on stdout ahead of the keys, and the adapter that shipped with that subject
discarded it; this one does not, because on v0.2.2 output such a line can only
be a key.

Every physical line is a record; the only line that is not is the empty
remainder after the final LF. The adapter requires a non-empty key in ``list``,
and a non-empty version id, one space and a non-empty key in ``list-versions``.
Any other line is refused rather than skipped, in counting and in normalization
alike. v0.2.2 prints fields through ``aws.ToString`` (``list.go:185,191`` @
f6531dc), so a field the SDK left unset prints as an empty string where v0.0.37
would have panicked on the nil pointer: an entry without ``Key`` is an empty
``list`` line; in ``list-versions`` an entry without ``VersionId`` is a space and
the key, one without ``Key`` is the id and a space, and one with neither is a
lone space. The API model marks these response fields optional, so the adapter
does not assume they are present; it refuses every one of those shapes. A key
made only of spaces is non-empty and is kept.

In ``list-versions`` the version id is dropped (contract v2 has no version axis)
by taking everything after the FIRST space, so a key containing spaces survives
intact.

CAVEAT (``list-versions``): ListObjectVersions returns every version AND every
delete marker, so dropping the version id makes this mode comparable to a
current-object manifest ONLY on an UNVERSIONED bucket (one version per key, no
markers). On a versioned bucket it legitimately emits duplicate and marker keys
the current-object manifest lacks — a property of the mode, not a tool fault.

``prefix`` (argv[2]) is accepted per the adapter contract and unused: s3kor
prints absolute keys. The adapter runs on the HOST, AFTER the wrapper's clock
stops. It carries each key as the bytes the tool printed and keeps memory bounded
by one input chunk plus the longest physical line.

The committed payloads are refused
----------------------------------
s3kor's only committed receipts are v0.0.37 capability probes that failed to
authenticate, so the stream the corpus selects for them is a Go stack trace. Both
modes refuse it at its blank second line, an empty record, before reaching the
TAB-indented frames. Those frames could not be carried either: TAB is reserved
by the five-column framing (a framing limitation, not a rule about which keys S3
allows). A refusal is a ``normalize.py`` error, which ``verify`` records as a gap
and reports the group ``INCOMPLETE`` rather than comparing a stack trace as a
listing.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from collections.abc import Iterator, Mapping
from typing import IO

from benchmark.runtime.contract import ContractViolation, Record, emit
from benchmark.runtime.duckdb_adapter import iter_lf_lines
from benchmark.runtime.normalizer_cli import normalizer_main

UNKNOWN_MODE_EXIT = 2

# Declared rather than inferred, so the equivalence harness can name a mode no
# committed payload exercises — untested by construction, and invisible otherwise.
MODES = frozenset({"list", "list-versions"})


def _keys(data: bytes, mode: str) -> Iterator[bytes]:
    """Yield each record's key, refusing any line that is not a record."""
    pending: bytes | None = None
    number = 0
    for line in iter_lf_lines(data):
        if pending is not None:
            yield _key(pending, mode, number)
        number += 1
        pending = line
    if pending:  # an unterminated last line is a record; the empty remainder is not
        yield _key(pending, mode, number)


def _key(line: bytes, mode: str, number: int) -> bytes:
    if mode == "list-versions":
        version, separator, key = line.partition(b" ")
        if not separator or not version:
            raise ContractViolation(
                "list-versions line is not '<versionId> <key>' with a non-empty version id",
                line_number=number,
            )
        line = key
    if not line:
        raise ContractViolation(
            "key is empty; an S3 key is at least one byte", field="key", line_number=number
        )
    return line


def count_rows(data: bytes, mode: str, prefix: str = "", native_root: str = "") -> int:
    if mode not in MODES:
        raise ValueError(f"unknown mode: {mode}")
    count = 0
    for key in _keys(data, mode):
        Record(key=key)  # the same key validation the emit boundary applies
        count += 1
    return count


def normalize(
    out: IO[bytes],
    data: bytes,
    mode: str,
    prefix: str = "",
    config: Mapping[str, object] | None = None,
) -> int:
    if mode not in MODES:
        print(f"normalize.py: unknown mode: {mode}", file=sys.stderr)
        return UNKNOWN_MODE_EXIT
    with tempfile.TemporaryFile() as staged:
        for key in _keys(data, mode):
            emit(staged, key)
        staged.seek(0)
        shutil.copyfileobj(staged, out)
    return 0


def main(argv: list[str] | None = None) -> int:
    return normalizer_main(
        normalize, modes=MODES, prog="s3kor normalize", argv=argv, error_exit=UNKNOWN_MODE_EXIT
    )


if __name__ == "__main__":
    sys.exit(main())
