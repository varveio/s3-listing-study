"""How many objects a replay attempt's staged fixture serves, read when a report runs.

Operator-side only. Nothing here runs in a job, touches a request or changes how
an attempt is classified: ``report`` and ``receipt`` show the number beside the
attempt's own ``row_count`` as information for the reader. A mode that omits
directory markers or adds common prefixes differs from it legitimately, and
agreement is not content verification.

The fixture is found the way staging found it, from the ``fixture_uri`` and
``fixture_sha256`` in the attempt's recorded replay document. What the digest
covers decides what can be checked without downloading the fixture:

- A **SeekParquet dataset**'s ``fixture_sha256`` is the SHA-256 of its
  ``manifest.json`` bytes (``replay_fixture.seekparquet_identity``; staging
  checks the same digest before reading the manifest). The manifest is small,
  so the count is taken only from a manifest that hashes to the digest.
- **Java-era parts** are bound by the SHA-256 of their sorted
  ``name<TAB>size<TAB>sha256`` rows, which needs every part's content SHA-256.
  The object store keeps MD5 and CRC32C, not SHA-256, so checking it means
  downloading every part. The count is read instead from each part's Parquet
  footer by a ranged read, and is reported as unverified.

Which rows count is what the Go replay server (swath v0.6.0 ``internal/replay``)
serves, so the total is the number of objects a whole, recursive listing of the
fixture returns:

- A SeekParquet dataset serves every row of every part with unique keys: the
  store refuses a manifest whose ``key.unique`` is false (``store/seek.go``,
  ``openSeek``) and a part whose footer row count differs from its manifest
  entry (seekparquet go v0.5.0 ``dataset.go``, ``CodePartMismatch``). This
  harness refuses sliced parts (``seekparquet_check``), so each entry is a whole
  file and the total is the sum of ``parts[].rows``.
- Java-era parts are served only when every non-empty row group's ``row_type``
  statistics prove it holds ``OBJECT`` rows alone (``legacy/javaera``,
  ``mixed_row_types``) and keys ascend strictly (``legacy/reader.go``), whose row
  total must equal the footer's. Every footer row is one distinct object.
- The S3 route (``s3/pager.go``) emits each row it reads as one object; only a
  delimiter folds rows into common prefixes.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
from dataclasses import dataclass
from typing import Protocol

from benchmark import gcs, seekparquet_check
from benchmark import replay as replay_contract

SOURCE_MANIFEST = "seekparquet-manifest"
SOURCE_FOOTERS = "parquet-footers"
PARQUET_MAGIC = b"PAR1"


@dataclass(frozen=True)
class FixtureRows:
    """The objects one fixture serves, or why that number is not available."""

    rows: int | None
    source: str | None
    verified: bool
    note: str


class Store(Protocol):
    """The reads this module makes of the object store; ``gcs`` by default."""

    def read(self, uri: str) -> bytes: ...

    def read_range(self, uri: str, start: int, end: int) -> bytes: ...

    def size(self, uri: str) -> int: ...

    def list(self, uri: str) -> list[tuple[str, int]]: ...


class GcsStore:
    def read(self, uri: str) -> bytes:
        return gcs.download_bytes(uri)

    def read_range(self, uri: str, start: int, end: int) -> bytes:
        return gcs.download_range(uri, start, end)

    def size(self, uri: str) -> int:
        return gcs.object_size(uri)

    def list(self, uri: str) -> list[tuple[str, int]]:
        return gcs.list_objects(uri)


def _varint(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, at
        shift += 7


def _zigzag(value: int) -> int:
    return (value >> 1) ^ -(value & 1)


def _skip(data: bytes, at: int, kind: int) -> int:
    """Skip one Thrift compact-protocol value of ``kind``; return the next offset."""
    if kind in (1, 2):  # a boolean held in a field header
        return at
    if kind == 3:
        return at + 1
    if kind in (4, 5, 6):
        return _varint(data, at)[1]
    if kind == 7:
        return at + 8
    if kind == 8:
        length, at = _varint(data, at)
        return at + length
    if kind in (9, 10):
        header = data[at]
        at += 1
        size, element = header >> 4, header & 0x0F
        if size == 15:
            size, at = _varint(data, at)
        for _ in range(size):
            at = at + 1 if element in (1, 2) else _skip(data, at, element)
        return at
    if kind == 11:
        size, at = _varint(data, at)
        if size:
            types = data[at]
            at += 1
            for _ in range(size):
                at = _skip(data, at, types >> 4)
                at = _skip(data, at, types & 0x0F)
        return at
    if kind == 12:
        while True:
            header = data[at]
            at += 1
            if header == 0:
                return at
            if not header >> 4:
                at = _varint(data, at)[1]
            at = _skip(data, at, header & 0x0F)
    raise ValueError(f"unknown Thrift compact type {kind}")


def footer_num_rows(footer: bytes) -> int:
    """``FileMetaData.num_rows`` (field 3, an i64) from a Parquet footer's Thrift bytes."""
    at, field = 0, 0
    while True:
        header = footer[at]
        at += 1
        if header == 0:
            raise ValueError("the footer states no num_rows")
        delta, kind = header >> 4, header & 0x0F
        if delta:
            field += delta
        else:
            raw, at = _varint(footer, at)
            field = _zigzag(raw)
        if field == 3 and kind == 6:
            value = _zigzag(_varint(footer, at)[0])
            if value < 0:
                raise ValueError("the footer states a negative num_rows")
            return value
        at = _skip(footer, at, kind)


def part_rows(store: Store, uri: str, size: int) -> int:
    """One part's footer row count, from two ranged reads of its tail."""
    if size < 12:
        raise ValueError(f"{uri} is too small to be a Parquet file")
    tail = store.read_range(uri, size - 8, size)
    if tail[4:] != PARQUET_MAGIC:
        raise ValueError(f"{uri} does not end in the Parquet magic")
    length = int.from_bytes(tail[:4], "little")
    if not 0 < length <= size - 12:
        raise ValueError(f"{uri} states an impossible footer length {length}")
    return footer_num_rows(store.read_range(uri, size - 8 - length, size - 8))


def _manifest_rows(store: Store, backend: replay_contract.ReplayBackend) -> FixtureRows:
    assert backend.fixture_uri is not None
    raw = store.read(backend.fixture_uri)
    if hashlib.sha256(raw).hexdigest() != backend.fixture_sha256:
        return FixtureRows(
            None,
            SOURCE_MANIFEST,
            False,
            "the manifest now at fixture_uri does not hash to the attempt's fixture_sha256",
        )
    parts = seekparquet_check.manifest_parts(json.loads(raw))
    counts = [part.get("rows") for part in parts]
    if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in counts):
        raise ValueError("a manifest part states no row count")
    return FixtureRows(
        sum(n for n in counts if isinstance(n, int)),
        SOURCE_MANIFEST,
        True,
        "manifest parts[].rows; the manifest hashes to fixture_sha256",
    )


def _parts(store: Store, uri: str) -> list[tuple[str, int]]:
    """The objects staging would copy for a Java-era ``fixture_uri``."""
    parent, _, leaf = uri.rpartition("/")
    if "*" not in leaf:
        return [(uri, store.size(uri))]
    # One path segment, as `gcloud storage cp` expands it.
    matched = [
        (name, size)
        for name, size in store.list(f"{parent}/{leaf.split('*', 1)[0]}")
        if "/" not in name.removeprefix(parent + "/")
        and fnmatch.fnmatchcase(name.rpartition("/")[2], leaf)
    ]
    if not matched:
        raise FileNotFoundError(f"no object matches {uri}")
    return sorted(matched)


def _footer_rows(store: Store, backend: replay_contract.ReplayBackend) -> FixtureRows:
    assert backend.fixture_uri is not None
    parts = _parts(store, backend.fixture_uri)
    total = sum(part_rows(store, uri, size) for uri, size in parts)
    return FixtureRows(
        total,
        SOURCE_FOOTERS,
        False,
        f"footer num_rows of {len(parts)} part(s); unverified: fixture_sha256 covers every "
        "part's SHA-256, which only downloading every part could check",
    )


def derive(backend: replay_contract.ReplayBackend, store: Store) -> FixtureRows:
    """The fixture's row total, or ``rows=None`` with the reason; never raises."""
    if backend.fixture_uri is None:
        return FixtureRows(None, None, False, "the fixture is bundled in the server image")
    try:
        if backend.fixture_layout == replay_contract.FIXTURE_LAYOUT_SEEKPARQUET:
            return _manifest_rows(store, backend)
        return _footer_rows(store, backend)
    except Exception as exc:  # no access, no object, or bytes that are not a fixture
        return FixtureRows(None, None, False, f"unavailable: {type(exc).__name__}: {exc}")


class FixtureRowCache:
    """One derivation per fixture digest and URI for the life of a report run."""

    def __init__(self, store: Store | None = None) -> None:
        self._store = store
        self._seen: dict[tuple[str, str | None], FixtureRows] = {}

    def for_replay(self, replay_document: str | None) -> FixtureRows | None:
        """``None`` for a live-S3 attempt; otherwise what its fixture serves."""
        if replay_document is None:
            return None
        try:
            backend = replay_contract.parse_document(replay_document).backend
        except replay_contract.ReplayError as exc:
            return FixtureRows(None, None, False, f"unavailable: {exc}")
        key = (backend.fixture_sha256, backend.fixture_uri)
        if key not in self._seen:
            if self._store is None:
                self._store = GcsStore()
            self._seen[key] = derive(backend, self._store)
        return self._seen[key]

    def derived(self) -> dict[tuple[str, str | None], FixtureRows]:
        return dict(self._seen)


def difference(row_count: object, fixture: FixtureRows | None) -> int | None:
    """``row_count`` minus the fixture's rows, where both are known."""
    if fixture is None or fixture.rows is None:
        return None
    if isinstance(row_count, bool) or not isinstance(row_count, int):
        return None
    return row_count - fixture.rows
