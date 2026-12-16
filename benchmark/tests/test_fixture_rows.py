"""What a replay attempt's staged fixture serves, read on the operator side.

Information beside `row_count` in the report and the receipt, never a verdict:
these tests hold the derivation to what the fixture digest can and cannot
establish, and hold the report and receipt to changing nothing else.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, cast

import duckdb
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


class Store:
    """An object store over a dict, counting the reads it is asked for."""

    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects
        self.reads: list[str] = []

    def read(self, uri: str) -> bytes:
        self.reads.append(uri)
        return self.objects[uri]

    def read_range(self, uri: str, start: int, end: int) -> bytes:
        self.reads.append(uri)
        return self.objects[uri][start:end]

    def size(self, uri: str) -> int:
        return len(self.objects[uri])

    def list(self, uri: str) -> list[tuple[str, int]]:
        return [(name, len(body)) for name, body in self.objects.items() if name.startswith(uri)]


class Unreachable:
    """A store the report has no access to, as on a machine without cloud credentials."""

    def read(self, uri: str) -> bytes:
        raise PermissionError("no credentials")

    def read_range(self, uri: str, start: int, end: int) -> bytes:
        raise PermissionError("no credentials")

    def size(self, uri: str) -> int:
        raise PermissionError("no credentials")

    def list(self, uri: str) -> list[tuple[str, int]]:
        raise PermissionError("no credentials")


def parquet(tmp_path: Path, rows: int) -> bytes:
    """A real Parquet file of ``rows`` keys, so its footer is a real footer."""
    path = tmp_path / f"part-{rows}.parquet"
    with duckdb.connect() as connection:
        connection.execute(
            f"COPY (SELECT range::VARCHAR AS key FROM range({rows})) TO '{path}' "
            "(FORMAT PARQUET, ROW_GROUP_SIZE 1024)"
        )
    return path.read_bytes()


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


def test_a_seekparquet_count_is_taken_only_from_the_manifest_the_digest_names() -> None:
    raw = manifest(3000, 7)
    store = Store({ROOT + "manifest.json": raw})
    digest = hashlib.sha256(raw).hexdigest()

    counted = fixture_rows.derive(backend(ROOT + "manifest.json", digest), store)
    assert (counted.rows, counted.source, counted.verified) == (3007, "seekparquet-manifest", True)

    # The object at the URI is not the one the attempt staged: no number at all.
    moved = fixture_rows.derive(backend(ROOT + "manifest.json", "0" * 64), store)
    assert (moved.rows, moved.verified) == (None, False)
    assert "does not hash" in moved.note


def test_java_era_parts_are_counted_from_their_footers_and_stay_unverified(
    tmp_path: Path,
) -> None:
    one = parquet(tmp_path, 2500)
    two = parquet(tmp_path, 3)
    store = Store(
        {
            ROOT + "part-00000.parquet": one,
            ROOT + "part-00001.parquet": two,
            # Staging copies part-*.parquet from this directory and nothing else.
            ROOT + "s3-fast-list-hints.input": b"a\n",
            ROOT + "nested/part-00002.parquet": parquet(tmp_path, 9),
        }
    )

    single = fixture_rows.derive(backend(ROOT + "part-00000.parquet", "b" * 64), store)
    assert (single.rows, single.source, single.verified) == (2500, "parquet-footers", False)
    assert "unverified" in single.note
    multipart = fixture_rows.derive(backend(ROOT + "part-*.parquet", "b" * 64), store)
    assert (multipart.rows, multipart.verified) == (2503, False)
    assert "2 part(s)" in multipart.note
    # Only each part's tail is read, never the part.
    assert all(uri.endswith(".parquet") for uri in store.reads)


@pytest.mark.parametrize(
    ("uri", "store", "note"),
    [
        pytest.param(ROOT + "manifest.json", Unreachable(), "no credentials", id="unreachable"),
        pytest.param(
            ROOT + "part-00000.parquet",
            Store({ROOT + "part-00000.parquet": b"not parquet at all"}),
            "Parquet magic",
            id="not-parquet",
        ),
        pytest.param(None, Unreachable(), "bundled in the server image", id="image-bundled"),
    ],
)
def test_a_fixture_the_report_cannot_read_is_unavailable_and_raises_nothing(
    uri: str | None, store: fixture_rows.Store, note: str
) -> None:
    counted = fixture_rows.derive(backend(uri, "c" * 64), store)
    assert counted.rows is None and note in counted.note
    assert fixture_rows.difference(5, counted) is None


def test_live_s3_has_no_fixture_and_one_fixture_is_read_once() -> None:
    raw = manifest(4)
    store = Store({ROOT + "manifest.json": raw})
    cache = fixture_rows.FixtureRowCache(store)
    document = json.loads(replay_document(Path(".")))
    document["backend"].update(
        server_implementation="go",
        fixture_uri=ROOT + "manifest.json",
        fixture_sha256=hashlib.sha256(raw).hexdigest(),
    )
    canonical = replay.parse_document(document).canonical_json()

    assert cache.for_replay(None) is None
    first = cache.for_replay(canonical)
    assert first is not None and first.rows == 4
    assert cache.for_replay(canonical) == first
    assert store.reads == [ROOT + "manifest.json"]


def staged_replay(tmp_path: Path) -> str:
    """The test ledger's replay document, staged from one Java-era part."""
    document = json.loads(replay_document(tmp_path))
    document["backend"]["fixture_uri"] = ROOT + "part-00000.parquet"
    return json.dumps(document, sort_keys=True, separators=(",", ":"))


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
    raw = staged_replay(tmp_path)
    con = fixture_ledger(tmp_path)
    replayed = record(con, tmp_path, tool="alpha", digest="aaaa", replay=raw)
    write_evidence(replayed, **complete_replay_evidence(raw))
    live = record(con, tmp_path, tool="alpha", digest="bbbb")
    write_evidence(live)
    store: fixture_rows.Store = (
        Unreachable()
        if fixture_count is None
        else Store({ROOT + "part-00000.parquet": parquet(tmp_path, fixture_count)})
    )
    db_rows = ledger.attempt_rows(con)
    rows = report.report_rows(db_rows, adapter_root=adapter_root(tmp_path, "alpha"))
    before = [
        (report.subject_succeeded(row), public_export.publication_status(row)) for row in rows
    ]
    exit_before = report.report_exit_code(rows, blocked=[])
    cache = fixture_rows.FixtureRowCache(store)

    report.attach_fixture_rows(rows, db_rows, cache)

    by_id = {row["attempt_id"]: row for row in rows}
    assert (
        by_id[replayed.attempt_id]["fixture_rows"],
        by_id[replayed.attempt_id]["rows_minus_fixture"],
    ) == (shown, delta)
    assert (
        by_id[live.attempt_id]["fixture_rows"],
        by_id[live.attempt_id]["rows_minus_fixture"],
    ) == ("-", "-")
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
    assert summary["row_count_difference"] == (None if fixture_count is None else 2 - fixture_count)
    assert attempts[live.attempt_id]["evidence"]["replay"] is None


def test_rows_built_without_the_count_render_as_before(tmp_path: Path) -> None:
    con = fixture_ledger(tmp_path)
    write_evidence(record(con, tmp_path, tool="alpha", digest="aaaa"))
    rows = report.report_rows(
        ledger.attempt_rows(con), adapter_root=adapter_root(tmp_path, "alpha")
    )
    markdown = report.render_markdown(rows, blocked=[])
    assert "## Fixture row counts" not in markdown
