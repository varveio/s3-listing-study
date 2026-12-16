"""What a replay attempt's staged fixture serves, read on the operator side.

Information beside `row_count` in the report and the receipt, never a verdict:
these tests hold the derivation to what the fixture digest can establish, to
its deadline, and the report and receipt to changing nothing else.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, cast

import pytest

import benchmark.fixture_rows as fixture_rows
import benchmark.ledger as ledger
import benchmark.public_export as public_export
import benchmark.receipt as receipt
import benchmark.replay as replay
import benchmark.report as report
from tests.test_report import (
    adapter_root,
    complete_replay_evidence,
    fixture_ledger,
    record,
    replay_document,
    write_evidence,
)

ROOT = "gs://fixtures/example/"
MANIFEST = ROOT + "manifest.json"


class Store:
    """An object store over a dict, counting the reads it is asked for."""

    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects
        self.reads: list[str] = []

    def read(self, uri: str) -> bytes:
        self.reads.append(uri)
        return self.objects[uri]


class Unreachable:
    """A store the report has no access to, as on a machine without cloud credentials."""

    def read(self, uri: str) -> bytes:
        raise PermissionError("no credentials")


class Stalled:
    """A read that never answers, as an SDK call stuck in a retry loop does."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.reads = 0

    def read(self, uri: str) -> bytes:
        self.reads += 1
        self.release.wait(30)
        raise TimeoutError("released")


def backend(uri: str | None, digest: str) -> replay.ReplayBackend:
    return replay.ReplayBackend(
        server_image_uri="registry/replay@sha256:" + "f" * 64,
        fixture_sha256=digest,
        fixture_uri=uri,
        serving_mode="sorted",
        latency_deadlines_ms=None,
        latency_scale=None,
        latency_jitter=None,
        server_implementation="go",
    )


def manifest(*rows: int) -> bytes:
    parts = [
        {"path": f"data/part-{index}.parquet", "rows": count, "bytes": 1, "sha256": "a" * 64}
        for index, count in enumerate(rows)
    ]
    return json.dumps({"format": "seekparquet", "parts": parts}).encode()


def digest_of(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def test_a_seekparquet_count_is_taken_only_from_the_manifest_the_digest_names() -> None:
    raw = manifest(3000, 7)
    store = Store({MANIFEST: raw})

    counted = fixture_rows.derive(backend(MANIFEST, digest_of(raw)), store)
    assert (counted.rows, counted.source, counted.verified) == (3007, "seekparquet-manifest", True)

    # The object at the URI is not the one the attempt staged: no number at all.
    moved = fixture_rows.derive(backend(MANIFEST, "0" * 64), store)
    assert (moved.rows, moved.verified) == (None, False)
    assert "does not hash" in moved.note


@pytest.mark.parametrize(
    ("uri", "store", "note"),
    [
        pytest.param(MANIFEST, Unreachable(), "no credentials", id="unreachable"),
        pytest.param(
            ROOT + "part-*.parquet",
            Unreachable(),
            "count is derived for SeekParquet fixtures only",
            id="java-era-parts",
        ),
        pytest.param(None, Unreachable(), "bundled in the server image", id="image-bundled"),
    ],
)
def test_a_fixture_without_a_derivable_count_is_unavailable_and_raises_nothing(
    uri: str | None, store: fixture_rows.Store, note: str
) -> None:
    counted = fixture_rows.derive(backend(uri, "c" * 64), store)
    assert counted.rows is None and note in counted.note
    assert fixture_rows.difference(5, counted) is None


def test_live_s3_has_no_fixture_and_one_fixture_is_read_once() -> None:
    raw = manifest(4)
    store = Store({MANIFEST: raw})
    cache = fixture_rows.FixtureRowCache(store)
    canonical = go_document(Path("."), digest_of(raw))

    assert cache.for_replay(None) is None
    first = cache.for_replay(canonical)
    assert first is not None and first.rows == 4
    assert cache.for_replay(canonical) == first
    assert store.reads == [MANIFEST]


def go_document(tmp_path: Path, digest: str) -> str:
    """The test ledger's replay document as a Go case over a staged SeekParquet dataset."""
    document = json.loads(replay_document(tmp_path))
    document["backend"].update(
        server_implementation="go", fixture_uri=MANIFEST, fixture_sha256=digest
    )
    return replay.parse_document(document).canonical_json()


def replay_ledger(tmp_path: Path, digest: str) -> tuple[Any, Any, Any]:
    """One replay attempt over the staged dataset (two rows) and one live-S3 attempt."""
    raw = go_document(tmp_path, digest)
    con = fixture_ledger(tmp_path)
    replayed = record(con, tmp_path, tool="alpha", digest="aaaa", replay=raw)
    write_evidence(replayed, **complete_replay_evidence(raw))
    live = record(con, tmp_path, tool="alpha", digest="bbbb")
    write_evidence(live)
    return con, replayed, live


@pytest.mark.parametrize(
    ("fixture_count", "shown", "delta"),
    [
        pytest.param(2, 2, "+0", id="same"),
        pytest.param(3, 3, "-1", id="fewer-rows-than-the-fixture"),
        pytest.param(None, "unavailable", "-", id="unreachable"),
    ],
)
def test_the_report_and_receipt_show_the_count_and_change_nothing_else(
    tmp_path: Path, fixture_count: int | None, shown: object, delta: str
) -> None:
    raw = manifest(fixture_count or 0)
    con, replayed, live = replay_ledger(tmp_path, digest_of(raw))
    store: fixture_rows.Store = Unreachable() if fixture_count is None else Store({MANIFEST: raw})
    db_rows = ledger.attempt_rows(con)
    rows = report.report_rows(db_rows, adapter_root=adapter_root(tmp_path, "alpha"))
    before = [
        (report.subject_succeeded(row), public_export.publication_status(row)) for row in rows
    ]
    exit_before = report.report_exit_code(rows, blocked=[])
    cache = fixture_rows.FixtureRowCache(store)

    report.attach_fixture_rows(rows, db_rows, cache)

    by_id = {row["attempt_id"]: row for row in rows}
    replay_row, live_row = by_id[replayed.attempt_id], by_id[live.attempt_id]
    assert (replay_row["fixture_rows"], replay_row["rows_minus_fixture"]) == (shown, delta)
    assert (live_row["fixture_rows"], live_row["rows_minus_fixture"]) == ("-", "-")
    assert [
        (report.subject_succeeded(row), public_export.publication_status(row)) for row in rows
    ] == before
    assert report.report_exit_code(rows, blocked=[]) == exit_before
    markdown = report.render_markdown(rows, blocked=[], fixtures=cache.derived())
    assert report.FIXTURE_ROWS_LEGEND in markdown
    assert "| fixture_rows | rows_minus_fixture |" in markdown

    document = receipt.build_receipt(con, "g1", fixtures=cache)
    attempts = {a["attempt_id"]: a for a in cast(list[dict[str, Any]], document["attempts"])}
    summary = attempts[replayed.attempt_id]["evidence"]["replay"]["fixture_rows"]
    assert summary["rows"] == fixture_count
    expected = None if fixture_count is None else 2 - fixture_count
    assert summary["row_count_difference"] == expected
    assert attempts[live.attempt_id]["evidence"]["replay"] is None


def test_a_stalled_fixture_read_costs_the_report_one_deadline_and_shows_unavailable(
    tmp_path: Path,
) -> None:
    """A read that never returns is abandoned at the deadline, once per fixture:
    the report completes, with the column unavailable on every attempt of it."""
    con, replayed, _live = replay_ledger(tmp_path, "d" * 64)
    second = record(con, tmp_path, tool="alpha", digest="aaaa", replay=replayed.replay)
    write_evidence(second, **complete_replay_evidence(str(replayed.replay)))
    store = Stalled()
    cache = fixture_rows.FixtureRowCache(store, timeout=0.3)
    db_rows = ledger.attempt_rows(con)
    rows = report.report_rows(db_rows, adapter_root=adapter_root(tmp_path, "alpha"))
    try:
        started = time.monotonic()
        report.attach_fixture_rows(rows, db_rows, cache)
        markdown = report.render_markdown(rows, blocked=[], fixtures=cache.derived())
        elapsed = time.monotonic() - started
    finally:
        store.release.set()

    assert elapsed < 0.3 + 1.0
    assert store.reads == 1
    replayed_rows = [row for row in rows if row["attempt_id"] != _live.attempt_id]
    assert [row["fixture_rows"] for row in replayed_rows] == ["unavailable", "unavailable"]
    assert "no answer from the fixture within 0.3 s" in markdown


def test_rows_built_without_the_count_render_as_before(tmp_path: Path) -> None:
    con = fixture_ledger(tmp_path)
    write_evidence(record(con, tmp_path, tool="alpha", digest="aaaa"))
    rows = report.report_rows(
        ledger.attempt_rows(con), adapter_root=adapter_root(tmp_path, "alpha")
    )
    markdown = report.render_markdown(rows, blocked=[])
    assert "## Fixture row counts" not in markdown
