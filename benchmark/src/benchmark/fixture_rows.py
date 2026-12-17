"""How many objects a replay attempt's staged fixture serves, read when a report runs.

Operator-side only. Nothing here runs in a job, touches a request or changes how
an attempt is classified: ``report`` and ``receipt`` show the number beside the
attempt's own ``row_count`` as information for the reader. A mode that omits
directory markers or adds common prefixes differs from it legitimately, and
agreement is not content verification.

The fixture is found the way staging found it, from the ``fixture_uri`` and
``fixture_sha256`` in the attempt's recorded replay document. The count is
derived for SeekParquet fixtures only. A SeekParquet dataset's
``fixture_sha256`` is the SHA-256 of its ``manifest.json`` bytes
(``replay_fixture.seekparquet_identity``; staging checks the same digest before
reading the manifest), and the manifest is small, so the count is taken only
from a manifest that hashes to the digest. A Java-era fixture is bound by a
digest over every part's SHA-256, which only downloading every part could
check, and is shown as unavailable.

Which rows count is what the Go replay server (swath v0.6.0 ``internal/replay``)
serves, so the total is the number of objects a whole, recursive listing of the
fixture returns. A SeekParquet dataset serves every row of every part with
unique keys: the store refuses a manifest whose ``key.unique`` is false
(``store/seek.go``, ``openSeek``) and a part whose footer row count differs
from its manifest entry (seekparquet go v0.5.0 ``dataset.go``,
``CodePartMismatch``). This harness refuses sliced parts
(``seekparquet_check``), so each entry is a whole file and the total is the sum
of ``parts[].rows``. The S3 route (``s3/pager.go``) emits each row it reads as
one object; only a delimiter folds rows into common prefixes.

Reading the manifest is optional evidence, so it never holds a report up: the
whole derivation, credential discovery and the SDK's own retries included,
runs under one deadline per fixture (``DERIVE_TIMEOUT_S``), and a fixture that
does not answer in time is shown as unavailable.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass
from typing import Protocol

from benchmark import gcs, seekparquet_check
from benchmark import replay as replay_contract
from benchmark.plan import FrozenWriteError

SOURCE_MANIFEST = "seekparquet-manifest"
DERIVE_TIMEOUT_S = 5.0
"""The most one fixture's derivation may take, everything included; paid once per report."""
SEEKPARQUET_ONLY = "count is derived for SeekParquet fixtures only"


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


class GcsStore:
    def read(self, uri: str) -> bytes:
        return gcs.download_bytes(uri)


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


def derive(backend: replay_contract.ReplayBackend, store: Store) -> FixtureRows:
    """The fixture's row total, or ``rows=None`` with the reason.

    An unreadable fixture is a reason, not an error. The one exception that
    propagates is ``FrozenWriteError``: a refused write into a frozen release
    (the evidence cache's guard) stops the caller rather than reading as an
    unavailable fixture.
    """
    if backend.fixture_uri is None:
        return FixtureRows(None, None, False, "the fixture is bundled in the server image")
    if backend.fixture_layout != replay_contract.FIXTURE_LAYOUT_SEEKPARQUET:
        return FixtureRows(None, None, False, SEEKPARQUET_ONLY)
    try:
        return _manifest_rows(store, backend)
    except FrozenWriteError:
        # A refusal to write into a frozen release (the evidence cache's guard)
        # is not an unavailable fixture.
        raise
    except Exception as exc:  # no access, no object, or bytes that are not a manifest
        return FixtureRows(None, None, False, f"unavailable: {type(exc).__name__}: {exc}")


def bounded(backend: replay_contract.ReplayBackend, store: Store, timeout: float) -> FixtureRows:
    """:func:`derive` under one overall deadline; unavailable when it expires.

    The derivation runs on a daemon thread, so a call blocked in the SDK
    (credential discovery, a stalled request, its retries) is abandoned rather
    than waited for, and cannot keep the report's process alive.
    """
    answer: list[FixtureRows] = []
    worker = threading.Thread(
        target=lambda: answer.append(derive(backend, store)),
        name="fixture-rows",
        daemon=True,
    )
    worker.start()
    worker.join(timeout)
    if not answer:
        return FixtureRows(
            None, None, False, f"unavailable: no answer from the fixture within {timeout:g} s"
        )
    return answer[0]


class FixtureRowCache:
    """One derivation per fixture digest and URI for the life of a report run."""

    def __init__(self, store: Store | None = None, *, timeout: float | None = None) -> None:
        self._store = store
        self._timeout = DERIVE_TIMEOUT_S if timeout is None else timeout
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
            self._seen[key] = bounded(backend, self._store, self._timeout)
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
