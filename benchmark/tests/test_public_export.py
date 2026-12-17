"""The public export must be allowlisted, deterministic, and self-validating."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import benchmark.contract as contract
import benchmark.identity as identity
import benchmark.ledger as ledger
import benchmark.public_export as public_export
import benchmark.public_render as public_render
import benchmark.public_reseal as public_reseal
import benchmark.public_validate as public_validate
import benchmark.report as report
import benchmark.verify as verify
from tests.test_report import (
    adapter_root,
    complete_replay_evidence,
    fixture_ledger,
    record,
    replay_document,
    write_evidence,
)

GOLDEN = Path(__file__).parent / "golden" / "public-export-attempts.jsonl"
COMMIT = "0" * 40
# A synthetic ledger is stamped as it is built, so the golden holds the shape and
# the values, with the wall-clock fields of that particular build stood down.
CLOCK = re.compile(r'"(recorded_at|settled_at|started_at|finished_at)":"[^"]*"')
# The fixture's own evidence is gzip, which stamps the hour it was written, so
# the digests *of that evidence* move per run. The digests of the inputs the
# ledger froze -- image, tool slice, platform, fixture, argv -- do not, and the
# golden still holds those.
EVIDENCE_DIGEST = re.compile(
    r'("kind":"[a-z-]+","published":(?:true|false),"reason":"[^"]*","sha256":")[0-9a-f]{64}"'
)


def stable(text: str) -> str:
    return EVIDENCE_DIGEST.sub(r'\1<digest>"', CLOCK.sub(r'"\1":"<timestamp>"', text))


SPEC = """
spec_version: 1
release_id: test-release
title: Test release
status: diagnostic
claim_ceiling:
  controlled_replay_diagnostics: true
  calibrated_replay_benchmark: false
include: all-terminal
exclusions: []
source_ledger:
  suite: fixture
  schema_version: 3
plans:
  g1: benchmark/plans/tools.yaml
"""

CHARTS = """
spec_version: 1
charts:
  - id: alpha-wall
    status: rendered
    kind: bars
    title: Wall clock
    select:
      pick: best-successful-wall-per-tool
      where:
        classification.purpose: [diagnostic, measurement]
    metric: outcome.wall_seconds
    axis_label: wall seconds
    series_label: "{tool.name} {tool.mode}"
    bar_label: "[{classification.replay_timing}]"
    caption: diagnostic; not a benchmark
    csv_columns: [attempt_id, tool.name, outcome.wall_seconds]
  - id: later
    status: pending
"""


def spec_at(tmp_path: Path, body: str = SPEC) -> Path:
    path = tmp_path / "release.yaml"
    path.write_text(body)
    return path


def charts_at(tmp_path: Path) -> Path:
    path = tmp_path / "charts.yaml"
    path.write_text(CHARTS)
    return path


def tiny_campaign(tmp_path: Path) -> tuple[sqlite3.Connection, str]:
    """One replay diagnostic, one preparation, one failure with no evidence."""
    con = fixture_ledger(tmp_path)
    replay = replay_document(tmp_path)
    write_evidence(
        record(con, tmp_path, tool="alpha", digest="aaaa", purpose="diagnostic", replay=replay),
        wall_seconds=2.5,
        argv=[
            "/usr/bin/alpha",
            "--out",
            "/tmp/attempt/native",
            "--endpoint-url",
            "http://10.0.0.1:19090",
        ],
        tool_version="1.2.3",
    )
    write_evidence(
        record(con, tmp_path, tool="beta", digest="bbbb", purpose="preparation"),
        wall_seconds=0.5,
        argv=["/usr/bin/beta"],
        tool_version="0.9",
    )
    record(con, tmp_path, tool="alpha", digest="cccc", purpose="diagnostic", state="FAILED")
    return con, adapter_root(tmp_path, "alpha", "beta")


def measurement_campaign(tmp_path: Path) -> tuple[sqlite3.Connection, str]:
    """Four measurement-purpose attempts; only `gamma` passes the publication gate.

    `alpha` is a replay row with no replay evidence, `beta` ran against live S3,
    and `delta` has a valid timing grade over replay evidence that was refused
    (no interval metrics sample).
    """
    con = fixture_ledger(tmp_path)
    replay = replay_document(tmp_path)
    write_evidence(record(con, tmp_path, tool="alpha", digest="aaaa", replay=replay))
    write_evidence(record(con, tmp_path, tool="beta", digest="bbbb"))
    write_evidence(
        record(con, tmp_path, tool="gamma", digest="gggg", replay=replay),
        **complete_replay_evidence(replay),
    )
    refused = complete_replay_evidence(replay)
    refused["replay_evidence"]["samples"] = []
    write_evidence(record(con, tmp_path, tool="delta", digest="dddd", replay=replay), **refused)
    return con, adapter_root(tmp_path, "alpha", "beta", "gamma", "delta")


def export(
    tmp_path: Path, output: Path, *, body: str = SPEC, campaign: Any = tiny_campaign
) -> public_export.Release:
    con, root = campaign(tmp_path)
    release = public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path, body)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=root,
    )
    public_export.render_release(release, output, chart_spec=charts_at(tmp_path))
    return release


def test_export_matches_the_golden_rows(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out")
    written = stable((tmp_path / "out" / "test-release" / "attempts.jsonl").read_text())
    if GOLDEN.read_text() != written:  # pragma: no cover - only on an intended change
        refreshed = tmp_path / "refreshed.jsonl"
        refreshed.write_text(written)
        pytest.fail(
            "public export drifted from the golden rows. Review the diff, then refresh with:\n"
            f"  cp {refreshed} {GOLDEN}\n"
        )
    assert [row["attempt_id"] for row in release.rows] == [
        "alpha.aaaa.s1",
        "alpha.cccc.s1",
        "beta.bbbb.s1",
    ]


def test_private_locations_are_normalised_out_of_argv(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out")
    invocation = release.rows[0]["invocation"]
    assert invocation["argv"] == [
        "/usr/bin/alpha",
        "--out",
        "<attempt-dir>/native",
        "--endpoint-url",
        "<replay-endpoint>",
    ]
    assert invocation["paths_normalized"] is True
    assert invocation["provenance"] == "recorded"
    assert len(invocation["original_sha256"]) == 64


def test_a_diagnostic_never_exports_as_a_measurement(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out")
    statuses = {row["classification"]["publication_status"] for row in release.rows}
    assert statuses == {"diagnostic", "preparation"}


def test_an_absent_metric_is_null_never_zero(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out")
    failed = next(row for row in release.rows if row["attempt_id"] == "alpha.cccc.s1")
    assert failed["outcome"]["wall_seconds"] is None
    assert failed["outcome"]["row_count"] is None
    assert failed["state"]["evidence"] == "MISSING_EVIDENCE"


def test_the_allowlist_refuses_a_leaked_column(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out")
    leaked = {**release.rows[0], "job_name": "nbm-capacity-alpha-s1"}
    with pytest.raises(public_export.ExportError, match="not in the public allowlist"):
        public_export.vet_row(leaked)

    nested = json.loads(json.dumps(release.rows[0]))
    nested["state"]["service_account"] = "worker@example.iam.gserviceaccount.com"
    with pytest.raises(public_export.ExportError, match="not in the public allowlist"):
        public_export.vet_row(nested)


def test_a_private_string_in_an_allowlisted_field_is_refused(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out")
    smuggled = json.loads(json.dumps(release.rows[0]))
    smuggled["state"]["detail"] = "see gs://a-private-result-store/a-suite/"
    with pytest.raises(public_export.ExportError, match="private result-store URI"):
        public_export.vet_row(smuggled)


def test_export_is_byte_identical_when_run_twice(tmp_path: Path) -> None:
    first, second = tmp_path / "one", tmp_path / "two"
    con, root = tiny_campaign(tmp_path)
    spec = public_export.load_release_spec(spec_at(tmp_path))
    for output in (first, second):
        release = public_export.build_release(
            ledger.attempt_rows(con),
            spec=spec,
            commit=COMMIT,
            repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
            adapter_root=root,
        )
        public_export.render_release(release, output, chart_spec=charts_at(tmp_path))
    left = sorted(path.relative_to(first) for path in first.rglob("*") if path.is_file())
    right = sorted(path.relative_to(second) for path in second.rglob("*") if path.is_file())
    assert left == right
    for relative in left:
        assert (first / relative).read_bytes() == (second / relative).read_bytes(), relative


def test_a_pending_chart_is_declared_but_not_drawn(tmp_path: Path) -> None:
    export(tmp_path, tmp_path / "out")
    charts = tmp_path / "out" / "test-release" / "charts"
    assert sorted(path.name for path in charts.iterdir()) == ["alpha-wall.csv", "alpha-wall.svg"]
    assert "<script" not in (charts / "alpha-wall.svg").read_text()


def test_the_validator_passes_a_freshly_exported_release(tmp_path: Path) -> None:
    export(tmp_path, tmp_path / "out")
    assert public_validate.validate(tmp_path / "out" / "test-release") == []


def test_the_validator_catches_a_hand_edited_row(tmp_path: Path) -> None:
    export(tmp_path, tmp_path / "out")
    directory = tmp_path / "out" / "test-release"
    rows = directory.joinpath("attempts.jsonl").read_text().splitlines()
    edited = json.loads(rows[0])
    edited["outcome"]["wall_seconds"] = 0.001
    rows[0] = json.dumps(edited, sort_keys=True, separators=(",", ":"))
    directory.joinpath("attempts.jsonl").write_text("\n".join(rows) + "\n")
    problems = public_validate.validate(directory)
    assert any("sha256" in problem for problem in problems)


def test_the_validator_catches_a_leaked_path_in_a_generated_file(tmp_path: Path) -> None:
    export(tmp_path, tmp_path / "out")
    directory = tmp_path / "out" / "test-release"
    directory.joinpath("subjects.json").write_text('{"leak": "/home/someone/campaign.db"}\n')
    assert any("home-directory path" in problem for problem in public_validate.validate(directory))


PENDING_CHARTS = "spec_version: 1\ncharts:\n  - id: later\n    status: pending\n"


def rows_in(directory: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in directory.joinpath("attempts.jsonl").read_text().splitlines()
    ]


def test_a_measurement_that_fails_its_gate_is_published_refused(tmp_path: Path) -> None:
    """Failed and live runs stay in the data as refused, and the release validates."""
    release = export(tmp_path, tmp_path / "out", campaign=measurement_campaign)
    by_id = {row["attempt_id"]: row for row in release.rows}
    assert {key: row["classification"]["publication_status"] for key, row in by_id.items()} == {
        "alpha.aaaa.s1": "measurement_refused",
        "beta.bbbb.s1": "measurement_refused",
        "delta.dddd.s1": "measurement_refused",
        "gamma.gggg.s1": "measurement",
    }
    assert by_id["beta.bbbb.s1"]["replay"] is None
    delta = by_id["delta.dddd.s1"]
    assert (delta["classification"]["replay_timing"], delta["replay"]["evidence_state"]) == (
        "TIMING_VALID",
        "REFUSED",
    )
    assert public_validate.validate(tmp_path / "out" / "test-release") == []


def test_a_refused_measurement_is_never_charted(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out", campaign=measurement_campaign)
    directory = tmp_path / "out" / "test-release"
    chart_csv = directory / "charts" / "alpha-wall.csv"
    assert [line.split(",")[0] for line in chart_csv.read_text().splitlines()[1:]] == [
        "gamma.gggg.s1"
    ]

    explicit = tmp_path / "explicit.yaml"
    explicit.write_text(
        CHARTS.replace(
            "      pick: best-successful-wall-per-tool\n"
            "      where:\n"
            "        classification.purpose: [diagnostic, measurement]\n",
            "      attempt_ids: [gamma.gggg.s1, delta.dddd.s1]\n",
        )
    )
    with pytest.raises(public_render.RenderError, match="refused measurement"):
        public_render.render_charts(explicit, rows=release.rows, output_dir=tmp_path / "charts")
    unattributed = tmp_path / "unattributed.yaml"
    unattributed.write_text(CHARTS.replace("csv_columns: [attempt_id, ", "csv_columns: ["))
    with pytest.raises(public_render.RenderError, match="must cite attempt_id"):
        public_render.render_charts(unattributed, rows=release.rows, output_dir=tmp_path / "charts")

    # Derived files edited by hand, without a reseal.
    chart_csv.write_text(chart_csv.read_text() + "delta.dddd.s1,delta,1.5\n,delta,1.5\n")
    summary = directory / "summary.csv"
    summary.write_text(summary.read_text().replace("measurement_refused", "measurement", 1))
    problems = public_validate.validate(directory)
    assert any("delta.dddd.s1 is a refused measurement" in problem for problem in problems)
    assert any("a row carries no attempt_id" in problem for problem in problems)
    assert any("publication_status disagrees" in problem for problem in problems)


def _promote(row: dict[str, Any]) -> None:
    row["classification"].update(
        {"publication_status": "measurement", "replay_timing": "TIMING_VALID"}
    )


def _promote_both_copies(row: dict[str, Any]) -> None:
    _promote(row)
    row["replay"]["timing_state"] = "TIMING_VALID"


def _pass_for_live(row: dict[str, Any]) -> None:
    row["replay"] = None
    row["classification"].update(
        {"publication_status": "measurement", "capacity_status": None, "replay_timing": None}
    )


def _dash_sentinels(row: dict[str, Any]) -> None:
    row["classification"].update({"capacity_status": "-", "replay_timing": "-"})
    row["replay"].update({"capacity_status": "-", "timing_state": "-"})


def _hide(row: dict[str, Any]) -> None:
    row["classification"]["publication_status"] = "measurement_refused"


def _relabel_diagnostic(row: dict[str, Any]) -> None:
    row["classification"].update({"purpose": "diagnostic", "publication_status": "measurement"})


def _invent_purpose(row: dict[str, Any]) -> None:
    row["classification"].update({"purpose": "benchmark", "publication_status": "benchmark"})


def _live_with_fixture(row: dict[str, Any]) -> None:
    row["fixture"] = {"id": "bucket/abc", "sha256": "a" * 64, "serving_mode": "sorted"}


def _promote_with_complete_evidence(row: dict[str, Any]) -> None:
    _promote_both_copies(row)
    row["replay"]["evidence_state"] = "COMPLETE"


def _unbind(row: dict[str, Any]) -> None:
    row["state"]["evidence"] = "MISSING_EVIDENCE"


def _move_subject_vcpus(row: dict[str, Any]) -> None:
    row["machine"]["subject_vcpus"] = 8


def _regrade(row: dict[str, Any]) -> None:
    row["classification"]["replay_timing"] = "PRESSURE_DEGRADED"
    row["replay"]["timing_state"] = "PRESSURE_DEGRADED"


@pytest.mark.parametrize(
    ("attempt_id", "forge", "expected"),
    [
        ("alpha.aaaa.s1", _promote, "classification.replay_timing disagrees with replay"),
        ("alpha.aaaa.s1", _promote_both_copies, "public fields give measurement_refused"),
        ("alpha.aaaa.s1", _pass_for_live, "public fields give measurement_refused"),
        ("gamma.gggg.s1", _dash_sentinels, "classification.capacity_status is a sentinel"),
        ("gamma.gggg.s1", _hide, "public fields give measurement"),
        ("gamma.gggg.s1", _hide, "counts.by_publication_status disagrees"),
        ("gamma.gggg.s1", _relabel_diagnostic, "public fields give diagnostic"),
        ("alpha.aaaa.s1", _invent_purpose, "classification.purpose 'benchmark' is unknown"),
        ("beta.bbbb.s1", _live_with_fixture, "a live-S3 row carries replay-only fixture"),
        ("alpha.aaaa.s1", _pass_for_live, "replay-only machine.subject_vcpus"),
        ("gamma.gggg.s1", _move_subject_vcpus, "subject_vcpus disagrees with replay.allocation"),
        ("alpha.aaaa.s1", _promote_with_complete_evidence, "COMPLETE, but its request counter"),
        ("alpha.aaaa.s1", _promote_with_complete_evidence, "TIMING_VALID beside a timing reason"),
        ("gamma.gggg.s1", _unbind, "COMPLETE without a bound result"),
        ("alpha.aaaa.s1", _regrade, "counts.by_replay_timing disagrees"),
    ],
)
def test_the_validator_refuses_a_forged_and_resealed_status(
    tmp_path: Path, attempt_id: str, forge: Any, expected: str
) -> None:
    """Coordinated edits the reseal makes self-consistent, so the seal cannot catch them."""
    export(tmp_path, tmp_path / "out", campaign=measurement_campaign)
    directory = tmp_path / "out" / "test-release"
    rows = rows_in(directory)
    forge(next(row for row in rows if row["attempt_id"] == attempt_id))
    directory.joinpath("attempts.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)
    )
    # No figure is redrawn over the forged rows: the charts go, and the spec
    # declares none, so the reseal has nothing stale to refuse.
    shutil.rmtree(directory / "charts")
    pending = tmp_path / "pending.yaml"
    pending.write_text(PENDING_CHARTS)
    public_reseal.reseal(directory, spec_path=spec_at(tmp_path), charts_path=pending)
    problems = public_validate.validate(directory)
    assert not any("sha256" in problem for problem in problems)
    assert any(expected in problem for problem in problems), problems


def test_a_bound_result_that_cannot_be_reread_refuses_the_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Binding and projection read result.json separately; the second read must hold."""
    reads: dict[str, int] = {}
    real = report.load_json_at

    def flaky(prefix: str, name: str) -> Any:
        reads[prefix] = reads.get(prefix, 0) + 1
        return real(prefix, name) if reads[prefix] == 1 else None

    monkeypatch.setattr(report, "load_json_at", flaky)
    with pytest.raises(public_export.ExportError, match="could not be read again"):
        export(tmp_path, tmp_path / "out", campaign=measurement_campaign)


def test_the_validator_catches_a_summary_that_lost_a_row(tmp_path: Path) -> None:
    export(tmp_path, tmp_path / "out")
    directory = tmp_path / "out" / "test-release"
    lines = directory.joinpath("summary.csv").read_text().splitlines()
    directory.joinpath("summary.csv").write_text("\n".join(lines[:-1]) + "\n")
    assert any("summary.csv has" in problem for problem in public_validate.validate(directory))


def test_the_release_spec_refuses_a_selective_release(tmp_path: Path) -> None:
    body = SPEC.replace("include: all-terminal", "include: hand-picked")
    with pytest.raises(public_export.ExportError, match="only implements 'all-terminal'"):
        public_export.load_release_spec(spec_at(tmp_path, body))


def test_a_withheld_workload_leaves_the_release_entirely(tmp_path: Path) -> None:
    con = fixture_ledger(tmp_path)
    write_evidence(
        record(con, tmp_path, tool="alpha", digest="aaaa", purpose="diagnostic"),
        wall_seconds=2.5,
        argv=["/usr/bin/alpha"],
        tool_version="1.2.3",
    )
    write_evidence(
        record(con, tmp_path, tool="alpha", digest="dddd", purpose="diagnostic", bucket="licensed"),
        wall_seconds=3.5,
        argv=["/usr/bin/alpha"],
        tool_version="1.2.3",
    )
    body = SPEC + "withheld_workloads:\n  licensed: the dataset licence forbids publication\n"
    release = public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path, body)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=adapter_root(tmp_path, "alpha"),
    )
    assert [row["target"]["bucket"] for row in release.rows] == ["bucket-one"]
    assert release.manifest["counts"]["attempts"] == 1
    assert release.manifest["counts"]["withheld_attempts"] == 1
    assert "licensed" not in json.dumps(release.manifest)
    withheld = [d for d in release.manifest["disclosures"] if d["id"] == "workloads-withheld"]
    assert withheld and withheld[0]["affects"] == "1 attempt(s) across 1 workload(s)"


def test_an_unstaged_fixture_count_stays_null() -> None:
    """Subject output is recorded as observed, never promoted to fixture truth."""

    def row(count: int | None, state: str = "SUCCEEDED") -> dict[str, Any]:
        return {
            "fixture": {"id": "bucket/abc", "sha256": "0" * 64, "serving_mode": "sorted"},
            "outcome": {"row_count": count},
            "state": {"provider": state},
            "target": {"bucket": "bucket", "region": "us-east-1"},
        }

    rows = [row(4081170), row(4081171), row(None), row(9, state="FAILED")]
    catalog = public_export.build_fixtures(rows, fetch=lambda identifier: None)
    record = catalog["bucket/abc"]
    assert record["object_count"] is None
    assert record["object_count_source"] is None
    assert record["observed_row_counts"] == {
        "min": 4081170,
        "max": 4081171,
        "distinct": [4081170, 4081171],
    }
    staged = public_export.build_fixtures(
        rows, fetch=lambda identifier: {"fixture": {"distinct_keys": 4081170}}
    )["bucket/abc"]
    assert staged["object_count"] == 4081170
    assert staged["object_count_source"] == "staged-bundle-summary"


def test_the_validator_refuses_a_fixture_count_taken_from_a_subject() -> None:
    fixtures = {"f1": {"object_count": 4081171, "object_count_source": "observed-row-count"}}
    manifest = {"fixtures": [{"id": "f1", "object_count": 4081170}]}
    problems = list(public_validate.check_fixtures(fixtures, manifest))
    assert any("from subject output" in problem for problem in problems)
    assert any("disagrees with fixtures.json" in problem for problem in problems)
    staged = {"f1": {"object_count": 10, "object_count_source": "staged-bundle-summary"}}
    assert (
        list(
            public_validate.check_fixtures(staged, {"fixtures": [{"id": "f1", "object_count": 10}]})
        )
        == []
    )


def test_the_release_spec_refuses_a_string_claim_ceiling(tmp_path: Path) -> None:
    body = SPEC.replace(
        "calibrated_replay_benchmark: false", 'calibrated_replay_benchmark: "false"'
    )
    with pytest.raises(public_export.ExportError, match="must be a YAML boolean"):
        public_export.load_release_spec(spec_at(tmp_path, body))


def test_spec_disclosures_reach_the_manifest(tmp_path: Path) -> None:
    body = (
        SPEC
        + "disclosures:\n  - id: shared-host-disk\n    detail: one disk\n    affects: every row\n"
    )
    release = export(tmp_path, tmp_path / "out", body=body)
    ids = [entry["id"] for entry in release.manifest["disclosures"]]
    assert "shared-host-disk" in ids


# ── guards against publishing a row under the wrong subject ──────────────────

REPO_ROOT = Path(__file__).resolve().parents[2]
FROZEN = "2026-09-scale-diagnostics"
FROZEN_TAG = "release/2026-09-scale-diagnostics"
JAVA_SLICE = "07cef940d84c4fafaf57b5e4997970f41005bdc88e903e157fe867ecac14ab03"


def build(con: sqlite3.Connection, root: str, body: str = SPEC) -> public_export.Release:
    return public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(Path(root).parent, body)),
        commit=COMMIT,
        repo_root=REPO_ROOT,
        adapter_root=root,
    )


def reuse(
    monkeypatch: pytest.MonkeyPatch, *, retired: set[str], current: str | None = None
) -> None:
    """Make `alpha` a reused id: a retired `alpha-old` capsule with these slices,
    and `current` the slice its registered build computes."""
    record_ = contract.RetiredCapsule(tool="alpha", release=FROZEN, tool_slices=frozenset(retired))
    monkeypatch.setattr(contract, "RETIRED_CAPSULES", {"alpha-old": record_})
    monkeypatch.setattr(contract, "registered_tool_slice", lambda tool: current)


def test_a_frozen_release_is_not_exported_resealed_or_redrawn_here(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    with pytest.raises(public_export.ExportError, match="frozen at tag release/x"):
        export(tmp_path / "a", tmp_path / "a" / "out", body=SPEC + "frozen_at_tag: release/x\n")
    # An older copy of the spec without frozen_at_tag cannot reopen the release:
    # the repository's frozen specs are consulted by release id.
    stale = SPEC.replace("release_id: test-release", f"release_id: {FROZEN}")
    with pytest.raises(public_export.ExportError, match=FROZEN_TAG):
        export(tmp_path / "b", tmp_path / "b" / "out", body=stale)
    release = REPO_ROOT / "results" / FROZEN
    before = {path: path.read_bytes() for path in release.rglob("*") if path.is_file()}
    with pytest.raises(public_export.ExportError, match=FROZEN_TAG):
        public_reseal.reseal(
            release,
            spec_path=spec_at(tmp_path, stale),
            charts_path=REPO_ROOT / "benchmark/publication/charts.yaml",
        )
    assert public_render.main(["--release-dir", str(release)]) == 1
    assert before == {path: path.read_bytes() for path in release.rglob("*") if path.is_file()}


def test_a_mode_the_current_capsule_does_not_declare_is_refused_not_nulled(
    tmp_path: Path,
) -> None:
    con = fixture_ledger(tmp_path)
    write_evidence(record(con, tmp_path, tool="alpha", digest="aaaa", purpose="diagnostic"))
    write_evidence(
        record(con, tmp_path, tool="alpha", digest="dddd", purpose="diagnostic", mode="gone")
    )
    root = adapter_root(tmp_path, "alpha")
    with pytest.raises(public_export.ExportError, match=r"alpha\.dddd\.s1"):
        build(con, root)


def test_a_reused_tool_id_is_routed_by_tool_slice_and_unknown_slices_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Java and Go Swath share the id; the slice every row carries tells them apart."""
    con = fixture_ledger(tmp_path)
    write_evidence(record(con, tmp_path, tool="alpha", digest="aaaa", purpose="diagnostic"))
    root = adapter_root(tmp_path, "alpha")

    reuse(monkeypatch, retired={"a" * 64})
    with pytest.raises(public_export.ExportError) as refused:
        build(con, root)
    assert "alpha.aaaa.s1" in str(refused.value)
    assert "tools/alpha-old/" in str(refused.value)
    assert f"at tag {FROZEN_TAG}" in str(refused.value)
    # The current capsule is never consulted for it.
    assert report.stratum_for(ledger.attempt_rows(con)[0], root) == ("-", "-")

    reuse(monkeypatch, retired={"f" * 64})
    with pytest.raises(public_export.ExportError, match="on no record"):
        build(con, root)

    reuse(monkeypatch, retired={"f" * 64}, current="a" * 64)
    release = build(con, root)
    assert release.subjects["alpha"]["capsule_path"] == "tools/alpha/"

    # A row whose slice column disagrees with the case inputs it was hashed from
    # is refused before any adapter, whatever the slice says.
    inputs = identity.case_inputs_document({"e": 1}, {"mode": "text-full"}, "9" * 64, "b" * 64)
    con.execute("UPDATE attempts SET case_inputs = ?", (inputs,))
    con.commit()
    with pytest.raises(public_export.ExportError, match="contradict"):
        build(con, root)


def test_the_published_swath_rows_resolve_to_the_retired_capsule_by_slice() -> None:
    rows = [
        json.loads(line)
        for line in (REPO_ROOT / "results" / FROZEN / "attempts.jsonl").read_text().splitlines()
    ]
    swath = [row for row in rows if row["tool"]["name"] == "swath"]
    assert len(swath) == 163
    assert sum(row["tool"]["version"] is None for row in swath) == 7
    assert {
        contract.implementation("swath", row["tool"]["tool_slice_sha256"]) for row in swath
    } == {"tools/swath-java/"}
    subjects = json.loads((REPO_ROOT / "results" / FROZEN / "subjects.json").read_text())
    assert (
        set(subjects["swath"]["tool_slice_sha256"])
        == contract.RETIRED_CAPSULES["swath-java"].tool_slices
    )


# What a public row of a clean, counted listing records about its outcome.
CLEAN_OUTCOME = {"subject_exit_code": 0, "worker_exit_code": 0, "timed_out": False, "row_count": 2}


@pytest.mark.parametrize(
    ("outcome", "chosen"),
    [
        pytest.param({}, "alpha.fast.s1", id="clean"),
        pytest.param({"subject_exit_code": 1, "row_count": None}, "alpha.slow.s1", id="crashed"),
        pytest.param(
            {"timed_out": True, "subject_exit_code": 124, "row_count": None},
            "alpha.slow.s1",
            id="timed-out",
        ),
        pytest.param({"worker_exit_code": 11, "row_count": None}, "alpha.slow.s1", id="uncounted"),
        pytest.param({"row_count": None}, "alpha.slow.s1", id="count-missing"),
    ],
)
def test_best_successful_reads_the_worker_record_not_the_provider_state(
    monkeypatch: pytest.MonkeyPatch, outcome: dict[str, object], chosen: str
) -> None:
    """A worker publishes a crashed or timed-out subject and exits 0, so a job the
    provider calls SUCCEEDED can hold a failed listing; that run is never the
    fastest successful one, however short its wall clock."""
    monkeypatch.setattr(contract, "registered_tool_slice", lambda tool: "e" * 64)

    def row(attempt: str, wall: float, changes: dict[str, object]) -> dict[str, Any]:
        return {
            "attempt_id": attempt,
            "tool": {"name": "alpha", "tool_slice_sha256": "e" * 64},
            "state": {"provider": "SUCCEEDED"},
            "classification": {"purpose": "diagnostic", "publication_status": "diagnostic"},
            "outcome": {**CLEAN_OUTCOME, "wall_seconds": wall, **changes},
        }

    chart = {"id": "c", "select": {"pick": "best-successful-wall-per-tool"}}
    rows = [row("alpha.fast.s1", 1.0, outcome), row("alpha.slow.s1", 9.0, {})]
    assert [r["attempt_id"] for r in public_render.select(chart, rows, {})] == [chosen]


def test_chart_selection_does_not_cross_implementations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def row(attempt: str, tool_slice: str, wall: float) -> dict[str, Any]:
        return {
            "attempt_id": attempt,
            "tool": {"name": "swath", "tool_slice_sha256": tool_slice},
            "state": {"provider": "SUCCEEDED"},
            "classification": {"purpose": "diagnostic", "publication_status": "diagnostic"},
            "outcome": {**CLEAN_OUTCOME, "wall_seconds": wall},
        }

    java = row("swath.java.s1", JAVA_SLICE, 10.0)
    go = row("swath.go.s1", "e" * 64, 20.0)
    chart = {"id": "c", "select": {"pick": "best-successful-wall-per-tool"}}
    with pytest.raises(public_render.RenderError, match="neither a recorded slice"):
        public_render.select(chart, [go], {})
    monkeypatch.setattr(contract, "registered_tool_slice", lambda tool: "e" * 64)
    assert public_render.select(chart, [go], {}) == [go]
    # A homogeneous historical selection is accepted: one implementation.
    assert public_render.select(chart, [java], {}) == [java]
    with pytest.raises(public_render.RenderError, match="more than one implementation"):
        public_render.select(chart, [java, go], {})
    explicit = {"id": "c", "select": {"attempt_ids": ["swath.java.s1", "swath.go.s1"]}}
    with pytest.raises(public_render.RenderError, match="more than one implementation"):
        public_render.select(explicit, [java, go], {})


def test_no_attempt_of_a_retired_or_unknown_implementation_is_journaled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Submit, retry, a resolved slot and the Docker session all journal through here."""
    con = fixture_ledger(tmp_path)
    reuse(monkeypatch, retired={"a" * 64})
    with pytest.raises(
        ledger.CampaignError, match="retired implementation kept at tools/alpha-old/"
    ):
        record(con, tmp_path, tool="alpha", digest="aaaa")
    reuse(monkeypatch, retired={"f" * 64})
    with pytest.raises(ledger.CampaignError, match="neither a recorded slice"):
        record(con, tmp_path, tool="alpha", digest="bbbb")
    assert ledger.attempt_rows(con) == []
    # Swath itself: a slice that is neither a Java build's nor the registered
    # Go build's is refused.
    monkeypatch.undo()
    with pytest.raises(ledger.CampaignError, match="swath"):
        record(con, tmp_path, tool="swath", digest="cccc")


def test_verify_does_not_normalize_another_implementations_row(tmp_path: Path) -> None:
    subject = verify.Subject(
        attempt_id="swath.java.s1",
        case_id="swath.java",
        tool="swath",
        mode="recursive-tsv",
        purpose="measurement",
        statistic="timing",
        state="SUCCEEDED",
        target_bucket="b",
        target_prefix="",
        result_prefix=str(tmp_path / "nowhere"),
        config={},
        replay=None,
        result_binding={},
        tool_slice_sha256=JAVA_SLICE,
    )
    prepared, gap = verify.prepare_subject(subject, adapter_root="/nonexistent", work_dir=tmp_path)
    assert prepared is None
    assert gap is not None and gap["reason"] == "identity"
    assert "tools/swath-java/" in str(gap["detail"])


def test_a_row_agrees_with_its_case_inputs_or_is_refused() -> None:
    env, config, tool_slice, platform = {"e": 1}, {"mode": "m"}, "a" * 64, "b" * 64
    inputs = identity.case_inputs_document(env, config, tool_slice, platform)
    case = identity.case_id("rclone", env, config, tool_slice, platform)
    assert contract.row_implementation("rclone", tool_slice, case, inputs) == "tools/rclone/"
    with pytest.raises(contract.LineageError):
        contract.row_implementation("rclone", "c" * 64, case, inputs)
    with pytest.raises(contract.LineageError):
        contract.row_implementation("rclone", tool_slice, "rclone.000000000000", inputs)
    # Rows that store no slice in their inputs (fixtures) are judged on the slice alone.
    assert contract.row_implementation("rclone", tool_slice, case, '{"case": 1}') == "tools/rclone/"


def test_a_release_id_must_be_one_component_and_no_write_lands_in_a_frozen_directory(
    tmp_path: Path,
) -> None:
    body = SPEC.replace("release_id: test-release", f"release_id: ./{FROZEN}")
    with pytest.raises(public_export.ExportError, match="one canonical path component"):
        public_export.load_release_spec(spec_at(tmp_path, body))
    # A destination that resolves to a frozen release's name is refused before writing.
    frozen_dir = tmp_path / "out" / FROZEN
    frozen_dir.mkdir(parents=True)
    (tmp_path / "out" / "test-release").symlink_to(frozen_dir)
    with pytest.raises(public_export.ExportError, match=f"frozen release {FROZEN}"):
        export(tmp_path, tmp_path / "out")
    assert list(frozen_dir.iterdir()) == []


def test_verify_keeps_another_implementations_rate_attempt_out_of_the_rate(
    tmp_path: Path,
) -> None:
    subject = verify.Subject(
        attempt_id="swath.java.s1",
        case_id="swath.java",
        tool="swath",
        mode="recursive-tsv",
        purpose="measurement",
        statistic="rate",
        state="SUCCEEDED",
        target_bucket="b",
        target_prefix="",
        result_prefix=str(tmp_path / "nowhere"),
        config={},
        replay=None,
        result_binding={},
        tool_slice_sha256="not-a-slice",
    )
    prepared, gaps, rates = verify._triage(
        [subject], adapter_root="/nonexistent", work_dir=tmp_path
    )
    assert prepared == [] and rates == []
    assert [gap["reason"] for gap in gaps] == ["identity"]
    row = {"product": "-", "statistic": "rate", "purpose": "measurement", "case_id": "x"}
    assert report.rate_lines([row]) == []


def test_the_launch_preflight_refuses_a_stale_build_of_a_reused_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before anything renders or journals, so no other tool's attempt goes out first."""
    from benchmark import campaign
    from tests.test_campaign import image_set_document

    reused = contract.RetiredCapsule(tool="aws-cli", release="r", tool_slices=frozenset())
    monkeypatch.setattr(campaign, "RETIRED_CAPSULES", {"aws-cli-old": reused})
    document = image_set_document()
    entry = document["tools"]["aws-cli"]  # type: ignore[index]
    registered = SimpleNamespace(
        tool_build_sha256=entry["tool_build_sha256"],
        adapter_bundle_sha256=entry["adapter_bundle_sha256"],
    )
    monkeypatch.setattr(campaign, "load_registered_selection", lambda _root, _tool: registered)
    monkeypatch.setattr(campaign, "registered_tool_slice", lambda _tool: entry["tool_slice_sha256"])
    path = tmp_path / "images.json"
    path.write_text(json.dumps(document))
    campaign.load_image_set(path, {"aws-cli", "rclone"})
    for field in ("tool_slice_sha256", "tool_build_sha256", "adapter_bundle_sha256"):
        stale = json.loads(json.dumps(document))
        stale["tools"]["aws-cli"][field] = "0" * 64
        path.write_text(json.dumps(stale))
        with pytest.raises(ledger.CampaignError, match=field):
            campaign.load_image_set(path, {"aws-cli", "rclone"})
    # A plan that does not run the tool is not held to it.
    campaign.load_image_set(path, {"rclone"})


def test_frozen_plan_digests_come_from_the_published_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An edited plan file cannot redefine what is frozen."""
    import benchmark.plan as bench

    plans = tmp_path / "benchmark" / "plans"
    (tmp_path / "benchmark" / "publication").mkdir(parents=True)
    (plans / "campaigns").mkdir(parents=True)
    (tmp_path / "results" / "r1").mkdir(parents=True)
    published = b"spec_version: 2\n# the bytes the rows cite\n"
    (plans / "campaigns" / "b.yaml").write_bytes(b"spec_version: 2\n# edited since\n")
    (tmp_path / "benchmark" / "publication" / "r1.yaml").write_text(
        "release_id: r1\nfrozen_at_tag: release/r1\nplans:\n  g: benchmark/plans/campaigns/b.yaml\n"
    )
    row = {
        "source": {
            "plan_path": "benchmark/plans/campaigns/b.yaml",
            "plan_sha256": hashlib.sha256(published).hexdigest(),
        }
    }
    (tmp_path / "results" / "r1" / "attempts.jsonl").write_text(json.dumps(row) + "\n")
    monkeypatch.setattr(bench, "bench_dir", lambda: plans)
    bench.frozen_releases.cache_clear()
    try:
        copy = tmp_path / "copy.yaml"
        copy.write_bytes(published)
        assert bench.frozen_binding(copy) == bench.FrozenBinding(
            "r1", "release/r1", "benchmark/plans/campaigns/b.yaml"
        )
        copy.write_bytes((plans / "campaigns" / "b.yaml").read_bytes())
        assert bench.frozen_binding(copy) is None
        # The bound path itself stays refused, whatever its bytes now are.
        assert bench.frozen_binding(plans / "campaigns" / "b.yaml") is not None
    finally:
        bench.frozen_releases.cache_clear()


# ── no write lands inside a frozen release, under any spelling ───────────────


def _frozen_dir(tmp_path: Path) -> Path:
    frozen = tmp_path / "elsewhere" / FROZEN
    (frozen / "charts").mkdir(parents=True)
    (frozen / "attempts.jsonl").write_text("published\n")
    return frozen


def _snapshot(directory: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in directory.rglob("*") if path.is_file()}


def test_an_export_whose_output_root_is_a_frozen_release_writes_nothing(tmp_path: Path) -> None:
    frozen = _frozen_dir(tmp_path)
    before = _snapshot(frozen)
    with pytest.raises(public_export.ExportError, match=f"inside the frozen release {FROZEN}"):
        export(tmp_path, frozen)
    assert _snapshot(frozen) == before
    assert not (frozen / "latest.json").exists() and not (frozen / "test-release").exists()


def test_a_symlinked_release_file_cannot_carry_an_export_into_a_frozen_release(
    tmp_path: Path,
) -> None:
    frozen = _frozen_dir(tmp_path)
    before = _snapshot(frozen)
    target = tmp_path / "out" / "test-release"
    target.mkdir(parents=True)
    (target / "attempts.jsonl").symlink_to(frozen / "attempts.jsonl")
    with pytest.raises(public_export.ExportError, match=r"attempts\.jsonl resolves inside"):
        export(tmp_path, tmp_path / "out")
    assert _snapshot(frozen) == before


def test_chart_ids_are_one_component_and_chart_writes_stay_out_of_frozen_releases(
    tmp_path: Path,
) -> None:
    frozen = _frozen_dir(tmp_path)
    before = _snapshot(frozen)
    rows: list[dict[str, Any]] = []
    traversal = tmp_path / "traversal.yaml"
    traversal.write_text(
        CHARTS.replace("id: alpha-wall", f"id: ../../elsewhere/{FROZEN}/charts/alpha-wall")
    )
    out = tmp_path / "release" / "charts"
    with pytest.raises(public_render.RenderError, match="one canonical path component"):
        public_render.render_charts(traversal, rows=rows, output_dir=out)
    linked = tmp_path / "linked" / "charts"
    linked.parent.mkdir()
    linked.symlink_to(frozen / "charts")
    with pytest.raises(public_render.RenderError, match="is a symlink"):
        public_render.render_charts(charts_at(tmp_path), rows=rows, output_dir=linked)
    assert _snapshot(frozen) == before


def test_a_reseal_refuses_a_child_symlink_into_a_frozen_release(tmp_path: Path) -> None:
    export(tmp_path, tmp_path / "out")
    release = tmp_path / "out" / "test-release"
    frozen = _frozen_dir(tmp_path)
    (frozen / "summary.csv").write_text("published\n")
    before = _snapshot(frozen)
    (release / "summary.csv").unlink()
    (release / "summary.csv").symlink_to(frozen / "summary.csv")
    with pytest.raises(public_export.ExportError, match=r"summary\.csv resolves inside"):
        public_reseal.reseal(release, spec_path=spec_at(tmp_path), charts_path=charts_at(tmp_path))
    assert _snapshot(frozen) == before


def test_an_unclassified_success_is_an_attempt_but_not_a_successful_timing() -> None:
    timing = {
        "purpose": "measurement",
        "statistic": "timing",
        "capacity_status": "-",
        "replay_timing": "-",
        "state": "SUCCEEDED",
        "evidence_state": "RESULT_BOUND",
        "exit": 0,
        "worker_exit": 0,
        "worker_refusal": None,
        "replay_state": "-",
        "row_count": 4,
        "wall_seconds": 1.5,
    }
    assert "1 successful timing(s)" in report.summary_line([{**timing, "product": "text"}])
    uncounted = report.summary_line([{**timing, "product": "-"}])
    assert "**1 attempt(s)**" in uncounted
    assert "0 successful timing(s)" in uncounted


def test_the_evidence_cache_never_writes_into_a_frozen_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmark.gcs as gcs
    import benchmark.plan as bench

    frozen = _frozen_dir(tmp_path)
    before = _snapshot(frozen)
    monkeypatch.setattr(gcs, "download_bytes", lambda uri: b'{"a": 1}')
    with pytest.raises(bench.FrozenWriteError), public_export.evidence_cache(frozen / "cache"):
        pass
    assert not (frozen / "cache").exists()
    # A dangling blob symlink inside an ordinary cache, pointing into the
    # frozen release: the refusal propagates through every read handler.
    cache = tmp_path / "cache"
    cache.mkdir()
    uri = "gs://bucket/prefix/result.json"
    blob = cache / f"{hashlib.sha256(uri.encode()).hexdigest()}.blob"
    blob.symlink_to(frozen / "stolen.blob")
    with public_export.evidence_cache(cache):
        with pytest.raises(bench.FrozenWriteError):
            gcs.blob_exists(uri)
        with pytest.raises(bench.FrozenWriteError):
            report.load_json_at("gs://bucket/prefix", "result.json")
    assert _snapshot(frozen) == before


def test_a_dotdot_through_a_frozen_release_creates_nothing_inside_it(tmp_path: Path) -> None:
    frozen = _frozen_dir(tmp_path)
    before = sorted(frozen.rglob("*"))
    with pytest.raises(public_export.ExportError, match="frozen release"):
        export(tmp_path, frozen / "newdir" / ".." / ".." / "other")
    assert sorted(frozen.rglob("*")) == before


def test_a_frozen_release_root_reached_through_a_symlink_is_still_frozen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmark.plan as bench

    plans = tmp_path / "repo" / "benchmark" / "plans"
    plans.mkdir(parents=True)
    (tmp_path / "repo" / "benchmark" / "publication").mkdir()
    (tmp_path / "repo" / "benchmark" / "publication" / "r1.yaml").write_text(
        "release_id: r1\nfrozen_at_tag: release/r1\nplans: {}\n"
    )
    storage = tmp_path / "storage" / "blobstore"
    storage.mkdir(parents=True)
    (tmp_path / "repo" / "results").mkdir()
    (tmp_path / "repo" / "results" / "r1").symlink_to(storage)
    monkeypatch.setattr(bench, "bench_dir", lambda: plans)
    bench.frozen_releases.cache_clear()
    try:
        hit = bench.frozen_destination([storage / "attempts.jsonl"])
        assert hit is not None and hit[1].release == "r1"
        assert bench.frozen_destination([tmp_path / "storage" / "other"]) is None
    finally:
        bench.frozen_releases.cache_clear()


def test_chart_destinations_are_refused_before_any_release_file_is_written(
    tmp_path: Path,
) -> None:
    bad = tmp_path / "bad-charts.yaml"
    bad.write_text(CHARTS.replace("id: alpha-wall", "id: ../escape"))
    con, root = tiny_campaign(tmp_path)
    release = public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=root,
    )
    with pytest.raises(public_render.RenderError, match="one canonical path component"):
        public_export.render_release(release, tmp_path / "out", chart_spec=bad)
    assert not (tmp_path / "out").exists()
    # The reseal CLI refuses the same spec cleanly, before rewriting anything.
    (tmp_path / "second").mkdir()
    export(tmp_path / "second", tmp_path / "second" / "out")
    sealed = tmp_path / "second" / "out" / "test-release"
    before = _snapshot(sealed)
    argv = ["--release-dir", str(sealed), "--spec", str(spec_at(tmp_path)), "--charts", str(bad)]
    assert public_reseal.main(argv) == 1
    assert _snapshot(sealed) == before


def test_render_refuses_a_manifest_id_an_older_exporter_could_have_written(
    tmp_path: Path,
) -> None:
    """The pre-guard exporter accepted `./<id>`; its scratch copy names a frozen release."""
    export(tmp_path, tmp_path / "out")
    scratch = tmp_path / "out" / "test-release"
    manifest = json.loads((scratch / "manifest.json").read_text())
    manifest["release_id"] = f"./{FROZEN}"
    (scratch / "manifest.json").write_text(json.dumps(manifest))
    before = _snapshot(scratch)
    assert (
        public_render.main(["--release-dir", str(scratch), "--charts", str(charts_at(tmp_path))])
        == 1
    )
    assert _snapshot(scratch) == before
    with pytest.raises(public_export.ExportError, match="canonical path component"):
        public_reseal.reseal(scratch, spec_path=spec_at(tmp_path), charts_path=charts_at(tmp_path))


def test_every_declared_chart_id_is_checked_and_a_linked_charts_dir_is_refused_up_front(
    tmp_path: Path,
) -> None:
    pending = tmp_path / "pending.yaml"
    pending.write_text(CHARTS.replace("id: later", "id: ../later"))
    with pytest.raises(public_render.RenderError, match="one canonical path component"):
        public_render.chart_paths(pending, tmp_path / "charts")
    # A charts symlink to a harmless place is still refused before any release write.
    con, root = tiny_campaign(tmp_path)
    release = public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=root,
    )
    target = tmp_path / "out" / "test-release"
    target.mkdir(parents=True)
    (tmp_path / "harmless").mkdir()
    (target / "charts").symlink_to(tmp_path / "harmless")
    with pytest.raises(public_render.RenderError, match="is a symlink"):
        public_export.render_release(release, tmp_path / "out", chart_spec=charts_at(tmp_path))
    assert sorted(path.name for path in target.iterdir()) == ["charts"]


def test_a_chart_symlink_is_seen_through_a_dotdot_output_spelling(tmp_path: Path) -> None:
    """`missing/../out` hides an existing link from is_symlink() on the path as written."""
    con, root = tiny_campaign(tmp_path)
    release = public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=root,
    )
    spelled = tmp_path / "missing" / ".." / "out"
    target = tmp_path / "out" / "test-release"
    target.mkdir(parents=True)
    (tmp_path / "harmless").mkdir()
    (target / "charts").symlink_to(tmp_path / "harmless")
    with pytest.raises(public_render.RenderError, match="is a symlink"):
        public_export.render_release(release, spelled, chart_spec=charts_at(tmp_path))
    assert sorted(path.name for path in target.iterdir()) == ["charts"]
    # A chart-file symlink inside a real charts directory, same spelling.
    (target / "charts").unlink()
    (target / "charts").mkdir()
    (target / "charts" / "alpha-wall.svg").symlink_to(tmp_path / "harmless" / "x.svg")
    with pytest.raises(public_render.RenderError, match="is a symlink"):
        public_export.render_release(release, spelled, chart_spec=charts_at(tmp_path))
    assert sorted(path.name for path in target.iterdir()) == ["charts"]


def test_the_registered_swath_build_is_the_current_implementation(tmp_path: Path) -> None:
    """With Swath (Go) v0.6.0 registered, the slice the harness computes for it is
    the current implementation everywhere a row is routed, and a Java slice still
    routes to the retired record. The slice is computed, never a literal: it
    changes with any change to the capsule's build facts or toolbox lines."""
    go = contract.registered_tool_slice("swath")
    assert go is not None and re.fullmatch(r"[0-9a-f]{64}", go)
    assert go not in contract.RETIRED_CAPSULES["swath-java"].tool_slices
    assert contract.implementation("swath", go) == "tools/swath/"
    assert contract.implementation("swath", JAVA_SLICE) == "tools/swath-java/"
    with pytest.raises(contract.LineageError):
        contract.implementation("swath", "f" * 64)

    # The journal takes the Go build's attempt and refuses a Java build's.
    con = fixture_ledger(tmp_path)
    record(con, tmp_path, tool="swath", digest="go", mode="list-tsv", tool_slice=go)
    with pytest.raises(ledger.CampaignError, match="tools/swath-java/"):
        record(con, tmp_path, tool="swath", digest="java", mode="list-tsv", tool_slice=JAVA_SLICE)
    [row] = ledger.attempt_rows(con)
    assert row["tool_slice_sha256"] == go

    # The report classifies it through the capsule at tools/swath/.
    assert report.stratum_for(row, str(REPO_ROOT / "tools")) == (
        "text",
        "key,size,etag,mtime,storage_class",
    )

    # The exporter publishes it under the current capsule path.
    (tmp_path / "export").mkdir()
    exported = fixture_ledger(tmp_path / "export")
    write_evidence(record(exported, tmp_path, tool="swath", digest="gox", tool_slice=go))
    release = build(exported, adapter_root(tmp_path / "export", "swath"))
    assert [r["tool"]["name"] for r in release.rows] == ["swath"]
    assert release.subjects["swath"]["capsule_path"] == "tools/swath/"

    # Verification does not stop it at the identity rung.
    subject = verify.Subject(
        attempt_id="swath.go.s1",
        case_id="swath.go",
        tool="swath",
        mode="list-tsv",
        purpose="measurement",
        statistic="timing",
        state="SUCCEEDED",
        target_bucket="b",
        target_prefix="",
        result_prefix=str(tmp_path / "nowhere"),
        config={},
        replay=None,
        result_binding={},
        tool_slice_sha256=go,
    )
    prepared, gap = verify.prepare_subject(
        subject, adapter_root=str(REPO_ROOT / "tools"), work_dir=tmp_path
    )
    assert prepared is None
    assert gap is not None and gap["reason"] == "missing-evidence"

    # Chart selection takes Go rows alone and refuses to mix them with Java rows.
    def chart_row(attempt: str, tool_slice: str) -> dict[str, Any]:
        return {
            "attempt_id": attempt,
            "tool": {"name": "swath", "tool_slice_sha256": tool_slice},
            "state": {"provider": "SUCCEEDED"},
            "classification": {"purpose": "diagnostic", "publication_status": "diagnostic"},
            "outcome": {**CLEAN_OUTCOME, "wall_seconds": 1.0},
        }

    chart = {"id": "c", "select": {"pick": "best-successful-wall-per-tool"}}
    current = chart_row("swath.go.s1", go)
    assert public_render.select(chart, [current], {}) == [current]
    with pytest.raises(public_render.RenderError, match="more than one implementation"):
        public_render.select(chart, [chart_row("swath.java.s1", JAVA_SLICE), current], {})


def test_a_head_object_server_is_disclosed_and_other_rows_keep_their_keys() -> None:
    """The image digest names the binary, not whether it answered HEAD; with no
    latency injected nothing else in the block would show the setting."""
    backend = {
        "server_image_uri": "registry.example/swath-replay@sha256:" + "c" * 64,
        "serving_mode": "sorted",
        "latency_model": "none",
    }
    bound = {"capacity_status": "uncalibrated", "replay_state": "COMPLETE", "replay_timing": "-"}

    def block(**extra: object) -> dict[str, Any]:
        document = {"backend": {**backend, **extra}, "allocation": {}}
        projected = public_export._replay_block(document, bound, None, None)
        assert projected is not None
        public_export.check_allowlist(projected, public_export.ALLOWLIST["replay"], "replay")
        return projected

    assert "head_object" not in block()
    assert block(head_object=True)["head_object"] is True


# ── the results index with more than one release ─────────────────────────────


def _manifest_copy(root: Path, release_id: str, published_at: str) -> Path:
    directory = root / release_id
    directory.mkdir(parents=True)
    source = json.loads((REPO_ROOT / "results" / FROZEN / "manifest.json").read_text())
    source.update(release_id=release_id, published_at=published_at)
    (directory / "manifest.json").write_text(json.dumps(source))
    return directory / "manifest.json"


def test_the_index_lists_every_release_and_touches_none_but_its_own(tmp_path: Path) -> None:
    """A second export keeps the first release in the index, newest first, and
    `latest` names the release just exported."""
    out = tmp_path / "out"
    frozen_copy = out / FROZEN
    frozen_copy.mkdir(parents=True)
    committed = REPO_ROOT / "results" / FROZEN / "manifest.json"
    (frozen_copy / "manifest.json").write_bytes(committed.read_bytes())
    later = _manifest_copy(out, "2999-12-later", "2999-01-01T00:00:00+00:00")
    before = {path: path.read_bytes() for path in out.rglob("*") if path.is_file()}

    release = export(tmp_path, out)

    readme = (out / "README.md").read_text()
    listed = re.findall(r"^- \[`([^`]+)/`\]", readme, flags=re.MULTILINE)
    assert listed == ["2999-12-later", "test-release", FROZEN]
    assert "Scale-study replay diagnostics" in readme
    latest = json.loads((out / "latest.json").read_text())
    assert latest["release_id"] == "test-release"
    assert latest["published_at"] == release.manifest["data_as_of"]
    # The other releases' files are read, never written.
    assert {path: path.read_bytes() for path in before} == before
    assert later.read_bytes() == before[later]
    assert public_validate.validate(out / "test-release") == []


def test_an_unreadable_release_manifest_refuses_the_index(tmp_path: Path) -> None:
    out = tmp_path / "first" / "out"
    broken = out / "2026-01-broken"
    broken.mkdir(parents=True)
    (broken / "manifest.json").write_text("{not json")
    with pytest.raises(public_export.ExportError, match="cannot be listed in the index"):
        export(tmp_path / "first", out)
    misnamed = tmp_path / "second" / "out"
    _manifest_copy(misnamed, "elsewhere", "2026-01-01T00:00:00+00:00")
    (misnamed / "elsewhere").rename(misnamed / "renamed")
    with pytest.raises(public_export.ExportError, match="names release 'elsewhere'"):
        export(tmp_path / "second", misnamed)


# ── staged counts for SeekParquet fixtures ───────────────────────────────────

SEEKPARQUET_MANIFEST = json.dumps(
    {
        "format": "seekparquet",
        "parts": [
            {"path": "data/part-0.parquet", "rows": 3, "bytes": 1, "sha256": "a" * 64},
            {"path": "data/part-1.parquet", "rows": 4, "bytes": 1, "sha256": "b" * 64},
        ],
    }
).encode()
SEEKPARQUET_URI = "gs://store/fixtures/example/seekparquet-0123456789ab/manifest.json"


class _ManifestStore:
    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = objects

    def read(self, uri: str) -> bytes:
        return self.objects[uri]


def _seekparquet_backend(uri: str, digest: str) -> Any:
    import benchmark.replay as replay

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


def test_a_seekparquet_manifest_gives_the_staged_count_only_when_it_hashes_to_the_digest() -> None:
    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    store = _ManifestStore({SEEKPARQUET_URI: SEEKPARQUET_MANIFEST})
    count = public_export.verified_manifest_count
    assert count("f", _seekparquet_backend(SEEKPARQUET_URI, digest), store) == 7

    class Missing:
        def read(self, uri: str) -> bytes:
            raise FileNotFoundError(uri)

    class Denied:
        def read(self, uri: str) -> bytes:
            raise PermissionError("no access")

    # Each failure refuses the export and says which it is.
    with pytest.raises(public_export.ExportError, match="manifest digest mismatch"):
        count("f", _seekparquet_backend(SEEKPARQUET_URI, "0" * 64), store)
    with pytest.raises(public_export.ExportError, match="manifest missing"):
        count("f", _seekparquet_backend(SEEKPARQUET_URI, digest), Missing())
    with pytest.raises(public_export.ExportError, match=r"manifest not readable \(PermissionError"):
        count("f", _seekparquet_backend(SEEKPARQUET_URI, digest), Denied())
    garbage = b'{"format": "something-else"}'
    with pytest.raises(public_export.ExportError, match="not a SeekParquet manifest"):
        count(
            "f",
            _seekparquet_backend(SEEKPARQUET_URI, hashlib.sha256(garbage).hexdigest()),
            _ManifestStore({SEEKPARQUET_URI: garbage}),
        )


def test_the_fixture_record_names_which_staged_record_its_count_came_from() -> None:
    def row(count: int, digest: str = "0" * 64) -> dict[str, Any]:
        return {
            "fixture": {"id": "bucket/abc", "sha256": digest, "serving_mode": "sorted"},
            "outcome": {"row_count": count},
            "state": {"provider": "SUCCEEDED"},
            "target": {"bucket": "bucket", "region": "us-east-1"},
        }

    rows = [row(7), row(8)]
    from_manifest = public_export.build_fixtures(
        rows, fetch=lambda identifier: None, manifest_rows=lambda identifier: 7
    )["bucket/abc"]
    assert from_manifest["object_count"] == 7
    assert from_manifest["object_count_source"] == "seekparquet-manifest"
    assert from_manifest["observed_row_counts"]["distinct"] == [7, 8]
    # The verified manifest is the count; a summary found beside it is not read.
    both = public_export.build_fixtures(
        rows,
        fetch=lambda identifier: {"fixture": {"distinct_keys": 123}},
        manifest_rows=lambda identifier: 7,
    )["bucket/abc"]
    assert (both["object_count"], both["object_count_source"]) == (7, "seekparquet-manifest")
    # A parts fixture keeps its staged bundle summary.
    parts = public_export.build_fixtures(
        rows, fetch=lambda identifier: {"fixture": {"distinct_keys": 6}}
    )["bucket/abc"]
    assert (parts["object_count"], parts["object_count_source"]) == (6, "staged-bundle-summary")
    # Neither: null, as before.
    neither = public_export.build_fixtures(rows, fetch=lambda identifier: None)["bucket/abc"]
    assert (neither["object_count"], neither["object_count_source"]) == (None, None)
    # Two digests for one fixture id are refused, never attributed to one of them.
    with pytest.raises(public_export.ExportError, match="more than one digest"):
        public_export.build_fixtures(
            [row(7), row(7, "1" * 64)], fetch=lambda identifier: None, manifest_rows=lambda i: 7
        )


def test_the_validator_accepts_a_manifest_count_and_still_refuses_subject_output() -> None:
    def check(source: str | None, count: int | None) -> list[str]:
        fixtures = {"f1": {"object_count": count, "object_count_source": source}}
        manifest = {"fixtures": [{"id": "f1", "object_count": count}]}
        return list(public_validate.check_fixtures(fixtures, manifest))

    assert check("seekparquet-manifest", 7) == []
    assert check("staged-bundle-summary", 7) == []
    assert check(None, None) == []
    assert any("from subject output" in problem for problem in check("observed-row-count", 7))
    assert any("no staged source" in problem for problem in check("a-guess", 7))
    assert any("no staged source" in problem for problem in check(None, 7))


def test_the_frozen_release_still_validates_and_carries_only_the_old_source() -> None:
    release = REPO_ROOT / "results" / FROZEN
    assert public_validate.validate(release) == []
    fixtures = json.loads((release / "fixtures.json").read_text())
    assert {record["object_count_source"] for record in fixtures.values()} == {
        None,
        "staged-bundle-summary",
    }


def test_an_export_publishes_a_seekparquet_fixtures_manifest_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end: a Go replay row on a SeekParquet fixture, whose store holds a
    manifest and no Java-era fixture.json, exports a count the validator accepts."""
    import benchmark.gcs as gcs

    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    document = json.loads(replay_document(tmp_path))
    document["backend"].update(
        server_implementation="go", fixture_uri=SEEKPARQUET_URI, fixture_sha256=digest
    )
    replay = json.dumps(document, sort_keys=True, separators=(",", ":"))
    reads: list[str] = []

    def download(uri: str) -> bytes:
        reads.append(uri)
        if uri == SEEKPARQUET_URI:
            return SEEKPARQUET_MANIFEST
        raise FileNotFoundError(uri)

    monkeypatch.setattr(gcs, "download_bytes", download)

    def campaign(directory: Path) -> tuple[sqlite3.Connection, str]:
        con = fixture_ledger(directory)
        write_evidence(
            record(
                con, directory, tool="alpha", digest="aaaa", purpose="diagnostic", replay=replay
            ),
            wall_seconds=2.5,
        )
        return con, adapter_root(directory, "alpha")

    release = export(tmp_path, tmp_path / "out", campaign=campaign)
    identifier = "example/seekparquet-0123456789ab"
    record_ = release.fixtures[identifier]
    assert (record_["object_count"], record_["object_count_source"]) == (7, "seekparquet-manifest")
    assert record_["metadata_staged"] is False
    assert SEEKPARQUET_URI in reads
    manifest = json.loads((tmp_path / "out" / "test-release" / "manifest.json").read_text())
    assert manifest["fixtures"] == [{"id": identifier, "sha256": digest, "object_count": 7}]
    assert public_validate.validate(tmp_path / "out" / "test-release") == []


# ── per-release chart specs ───────────────────────────────────────────────────


def _export_cli(tmp_path: Path, *extra: str) -> Path:
    con, root = tiny_campaign(tmp_path)
    con.close()
    out = tmp_path / "out"
    argv = [
        "--state",
        str(tmp_path / "campaign.db"),
        "--release",
        str(spec_at(tmp_path)),
        "--output",
        str(out),
        "--adapter-root",
        root,
        "--repo-root",
        str(REPO_ROOT),
        *extra,
    ]
    assert public_export.main(argv) == 0
    return out / "test-release"


def test_a_release_with_no_chart_spec_publishes_no_figures_and_validates(tmp_path: Path) -> None:
    release = _export_cli(tmp_path)
    assert not (release / "charts").exists()
    assert public_validate.validate(release) == []
    manifest = json.loads((release / "manifest.json").read_text())
    assert not any(entry["path"].startswith("charts/") for entry in manifest["files"])
    # A reseal with no chart spec leaves it so, and the release still validates.
    public_reseal.reseal(release, spec_path=spec_at(tmp_path), charts_path=None)
    assert not (release / "charts").exists()
    assert public_validate.validate(release) == []


def test_the_release_chart_spec_beside_its_release_spec_is_the_default(tmp_path: Path) -> None:
    (tmp_path / "test-release.charts.yaml").write_text(CHARTS)
    assert public_render.release_chart_spec("test-release", tmp_path) == (
        tmp_path / "test-release.charts.yaml"
    )
    assert public_render.release_chart_spec("other-release", tmp_path) is None
    release = _export_cli(tmp_path)
    assert sorted(path.name for path in (release / "charts").iterdir()) == [
        "alpha-wall.csv",
        "alpha-wall.svg",
    ]
    assert public_validate.validate(release) == []
    # The reseal finds the same spec without being told, and the seal holds.
    (release / "charts" / "alpha-wall.svg").unlink()
    public_reseal.reseal(release, spec_path=spec_at(tmp_path), charts_path=None)
    assert (release / "charts" / "alpha-wall.svg").is_file()
    assert public_validate.validate(release) == []


def test_another_releases_chart_spec_is_not_picked_up(tmp_path: Path) -> None:
    """The shared 2026-09 file names that release's attempts; a later release
    takes only its own spec, so a release with none draws none."""
    (tmp_path / "charts.yaml").write_text(CHARTS)
    (tmp_path / "2026-09-scale-diagnostics.charts.yaml").write_text(CHARTS)
    release = _export_cli(tmp_path)
    assert not (release / "charts").exists()


def test_render_draws_nothing_for_a_release_that_declares_no_charts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    export(tmp_path, tmp_path / "out")
    release = tmp_path / "out" / "test-release"
    before = _snapshot(release)
    monkeypatch.setattr(public_render, "PUBLICATION_DIR", tmp_path / "publication")
    assert public_render.main(["--release-dir", str(release)]) == 0
    assert "declares no charts" in capsys.readouterr().out
    assert _snapshot(release) == before
    (tmp_path / "publication").mkdir()
    (tmp_path / "publication" / "test-release.charts.yaml").write_text(CHARTS)
    assert public_render.main(["--release-dir", str(release)]) == 0


# ── additive row fields ───────────────────────────────────────────────────────


def test_a_go_row_states_its_server_and_its_requests_by_shape_and_older_rows_do_not() -> None:
    backend = {
        "server_image_uri": "registry.example/swath-replay@sha256:" + "c" * 64,
        "serving_mode": "sorted",
        "latency_model": "none",
    }
    bound = {"capacity_status": "uncalibrated", "replay_state": "COMPLETE", "replay_timing": "-"}
    detail = {
        "state": "TIMING_VALID",
        "shapes": {
            "worker_page": {"requests": 252100.0, "overruns": 0.0},
            "structure_probe": {"requests": 475.0, "overruns": 2.0},
        },
        "reasons": [],
    }

    def block(detail: object, **extra: object) -> dict[str, Any]:
        document = {"backend": {**backend, **extra}, "allocation": {}}
        projected = public_export._replay_block(document, bound, detail, None)
        assert projected is not None
        public_export.check_allowlist(projected, public_export.ALLOWLIST["replay"], "replay")
        return projected

    go = block(detail, server_implementation="go")
    assert go["server_implementation"] == "go"
    assert go["requests_by_shape"] == {"structure_probe": 475.0, "worker_page": 252100.0}
    # A Go row the gate could not read has no per-shape counts, never zeros.
    assert block(None, server_implementation="go")["requests_by_shape"] is None
    assert block({"shapes": {}}, server_implementation="go")["requests_by_shape"] is None
    # A row whose document predates the field keeps exactly the keys it had.
    older = block(detail)
    assert "server_implementation" not in older and "requests_by_shape" not in older


def test_the_subjects_cpu_seconds_come_from_the_bound_result_or_are_null(tmp_path: Path) -> None:
    def campaign(directory: Path) -> tuple[sqlite3.Connection, str]:
        con = fixture_ledger(directory)
        execution = {
            "timed_out": False,
            "subreaper_enabled": True,
            "process_tree_clean": True,
            "process_group_empty": True,
            "descendants_empty": True,
            "max_rss_kb": 1024,
            "elapsed_ns": 2_500_000_000,
            "cgroup": {"oom_delta": 0, "oom_kill_delta": 0},
            "user_cpu_seconds": 1.25,
            "system_cpu_seconds": 0.5,
        }
        write_evidence(
            record(con, directory, tool="alpha", digest="aaaa", purpose="diagnostic"),
            wall_seconds=2.5,
            execution=execution,
        )
        record(con, directory, tool="alpha", digest="cccc", purpose="diagnostic", state="FAILED")
        return con, adapter_root(directory, "alpha")

    release = export(tmp_path, tmp_path / "out", campaign=campaign)
    by_id = {row["attempt_id"]: row["outcome"] for row in release.rows}
    assert (
        by_id["alpha.aaaa.s1"]["user_cpu_seconds"],
        by_id["alpha.aaaa.s1"]["system_cpu_seconds"],
    ) == (
        1.25,
        0.5,
    )
    assert by_id["alpha.cccc.s1"]["user_cpu_seconds"] is None
    assert public_validate.validate(tmp_path / "out" / "test-release") == []
    assert public_export._seconds(True) is None and public_export._seconds("1") is None


def test_no_new_field_is_a_rate() -> None:
    """The fields added after 2026-09 are counts and seconds; the rates the row
    schema already carries are named so a release spec can decide about them."""
    added = {
        ("replay", "server_implementation"),
        ("replay", "requests_by_shape"),
        ("outcome", "user_cpu_seconds"),
        ("outcome", "system_cpu_seconds"),
    }
    for block, field in added:
        assert field in public_export.ALLOWLIST[block]
        assert "per_second" not in field and "per_sec" not in field
    rates = {
        f"{block}.{field}"
        for block, spec in public_export.ALLOWLIST.items()
        if isinstance(spec, dict)
        for field in spec
        if "per_sec" in field
    }
    assert rates == {"derived.wall_keys_per_second", "native_summary.keys_per_sec"}


# ── the claim ceiling ─────────────────────────────────────────────────────────


NO_WALL_SPEC = SPEC.replace(
    "  calibrated_replay_benchmark: false\n",
    "  calibrated_replay_benchmark: false\n  wall_time_comparison: false\n",
)
RSS_CHART = """
spec_version: 1
charts:
  - id: alpha-rss
    status: rendered
    kind: bars
    title: Peak memory
    select:
      attempt_ids: [alpha.aaaa.s1]
    metric: outcome.max_rss_kb
    axis_label: peak RSS (KiB)
    series_label: "{tool.name} {tool.mode}"
    caption: diagnostic; a recorded property, not a comparison of speed
    csv_columns: [attempt_id, tool.name, outcome.max_rss_kb]
"""


def _no_wall_export(tmp_path: Path, charts: str) -> tuple[public_export.Release, Path]:
    con, root = tiny_campaign(tmp_path)
    release = public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path, NO_WALL_SPEC)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=root,
    )
    spec = tmp_path / "charts-under-test.yaml"
    spec.write_text(charts)
    return release, spec


def test_a_release_that_forbids_wall_time_comparison_carries_no_rate_and_no_wall_figure(
    tmp_path: Path,
) -> None:
    release, rss_chart = _no_wall_export(tmp_path, RSS_CHART)
    public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
    directory = tmp_path / "out" / "test-release"
    assert release.manifest["claim_ceiling"]["wall_time_comparison"] is False
    for row in release.rows:
        assert "wall_keys_per_second" not in row["derived"]
        assert row["derived"]["formula_version"] == public_export.FORMULA_VERSION
        # The wall clock is a recorded property of the run and stays in the row.
        assert "wall_seconds" in row["outcome"]
    header = directory.joinpath("summary.csv").read_text().splitlines()[0].split(",")
    assert "wall_keys_per_second" not in header and "wall_seconds" in header
    assert sorted(path.name for path in (directory / "charts").iterdir()) == [
        "alpha-rss.csv",
        "alpha-rss.svg",
    ]
    assert public_validate.validate(directory) == []


@pytest.mark.parametrize(
    ("change", "use"),
    [
        (("metric: outcome.max_rss_kb", "metric: outcome.wall_seconds"), "outcome.wall_seconds"),
        (
            ("metric: outcome.max_rss_kb", "metric: derived.wall_keys_per_second"),
            "derived.wall_keys_per_second",
        ),
        (
            ("attempt_ids: [alpha.aaaa.s1]", "pick: best-successful-wall-per-tool"),
            "best-successful-wall-per-tool",
        ),
        (
            (
                'series_label: "{tool.name} {tool.mode}"',
                'series_label: "{outcome.listing_seconds}"',
            ),
            "outcome.listing_seconds",
        ),
        (
            ("outcome.max_rss_kb]", "outcome.max_rss_kb, native_summary.keys_per_sec]"),
            "native_summary.keys_per_sec",
        ),
    ],
    ids=["wall metric", "rate metric", "fastest pick", "wall label", "rate column"],
)
def test_a_wall_time_chart_is_refused_under_that_ceiling_before_anything_is_written(
    tmp_path: Path, change: tuple[str, str], use: str
) -> None:
    release, spec = _no_wall_export(tmp_path, RSS_CHART.replace(*change))
    with pytest.raises(public_render.RenderError, match=re.escape(use)):
        public_export.render_release(release, tmp_path / "out", chart_spec=spec)
    assert not (tmp_path / "out").exists()


def test_the_same_chart_draws_under_a_ceiling_that_does_not_forbid_it(tmp_path: Path) -> None:
    """The frozen release states no such key, and its wall-clock figures stand."""
    export(tmp_path, tmp_path / "out")
    assert (tmp_path / "out" / "test-release" / "charts" / "alpha-wall.svg").is_file()
    assert public_validate.validate(tmp_path / "out" / "test-release") == []
    assert public_validate.validate(REPO_ROOT / "results" / FROZEN) == []


def test_a_reseal_and_a_redraw_keep_to_the_ceiling(tmp_path: Path) -> None:
    release, rss_chart = _no_wall_export(tmp_path, RSS_CHART)
    public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
    directory = tmp_path / "out" / "test-release"
    wall = tmp_path / "wall.yaml"
    wall.write_text(RSS_CHART.replace("outcome.max_rss_kb", "outcome.wall_seconds"))
    before = _snapshot(directory)
    with pytest.raises(public_render.RenderError, match="wall_time_comparison: false"):
        public_reseal.reseal(directory, spec_path=spec_at(tmp_path, NO_WALL_SPEC), charts_path=wall)
    assert public_render.main(["--release-dir", str(directory), "--charts", str(wall)]) == 1
    assert _snapshot(directory) == before
    public_reseal.reseal(
        directory, spec_path=spec_at(tmp_path, NO_WALL_SPEC), charts_path=rss_chart
    )
    header = directory.joinpath("summary.csv").read_text().splitlines()[0]
    assert "wall_keys_per_second" not in header
    assert public_validate.validate(directory) == []


def test_the_validator_holds_a_no_wall_time_release_to_its_ceiling(tmp_path: Path) -> None:
    release, rss_chart = _no_wall_export(tmp_path, RSS_CHART)
    public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
    directory = tmp_path / "out" / "test-release"
    rows = rows_in(directory)
    rows[0]["derived"]["wall_keys_per_second"] = 1.0
    directory.joinpath("attempts.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)
    )
    directory.joinpath("summary.csv").write_text(
        public_export.summary_csv(rows, json.loads((directory / "fixtures.json").read_text()))
    )
    chart = directory / "charts" / "alpha-rss.csv"
    chart.write_text(chart.read_text().replace("outcome.max_rss_kb", "outcome.wall_seconds"))
    problems = public_validate.validate(directory)
    assert any("derived must hold exactly ['formula_version']" in problem for problem in problems)
    assert any("summary.csv header is not the permitted header" in problem for problem in problems)
    assert any("lists outcome.wall_seconds" in problem for problem in problems)


def test_the_validator_refuses_a_ceiling_flag_that_is_not_a_boolean() -> None:
    def problems(ceiling: object) -> list[str]:
        manifest = {"files": [], "counts": {"attempts": 0}, "claim_ceiling": ceiling}
        return list(public_validate.check_manifest(manifest, Path("/nonexistent")))

    assert problems({"wall_time_comparison": False, "a_later_key": True}) == []
    assert any("not a boolean" in problem for problem in problems({"live_s3_performance": "false"}))
    assert any("no machine-readable" in problem for problem in problems({}))
    # The frozen release's four flags are booleans, so it still validates.
    frozen = json.loads((REPO_ROOT / "results" / FROZEN / "manifest.json").read_text())
    assert set(frozen["claim_ceiling"]) == {
        "controlled_replay_diagnostics",
        "calibrated_replay_benchmark",
        "live_s3_performance",
        "universal_tool_ranking",
    }
    assert problems(frozen["claim_ceiling"]) == []


# ── review fixes: bound CPU figures, the rusage fallback, fixture digests ─────


def built(tmp_path: Path, campaign: Any) -> public_export.Release:
    """The release a campaign projects to, without drawing any figure."""
    con, root = campaign(tmp_path)
    return public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=root,
    )


BASE_EXECUTION = {
    "timed_out": False,
    "subreaper_enabled": True,
    "process_tree_clean": True,
    "process_group_empty": True,
    "descendants_empty": True,
    "max_rss_kb": 1024,
    "elapsed_ns": 2_500_000_000,
    "cgroup": {"oom_delta": 0, "oom_kill_delta": 0},
}


@pytest.mark.parametrize(
    ("override", "state"),
    [
        ({"case_id": "someone.else"}, "IDENTITY_MISMATCH"),
        ({"bucket": "elsewhere"}, "RESULT_MISMATCH"),
    ],
)
def test_cpu_seconds_come_only_from_the_result_binding_accepted(
    tmp_path: Path, override: dict[str, Any], state: str
) -> None:
    def campaign(directory: Path) -> tuple[sqlite3.Connection, str]:
        con = fixture_ledger(directory)
        write_evidence(
            record(con, directory, tool="alpha", digest="aaaa", purpose="diagnostic"),
            execution={**BASE_EXECUTION, "user_cpu_seconds": 9.0, "system_cpu_seconds": 3.0},
            **override,
        )
        return con, adapter_root(directory, "alpha")

    [row] = built(tmp_path, campaign).rows
    assert row["state"]["evidence"] == state
    assert row["outcome"]["user_cpu_seconds"] is None
    assert row["outcome"]["system_cpu_seconds"] is None


@pytest.mark.parametrize(
    ("user", "system", "rss", "expected"),
    [
        # The worker's no-rusage fallback: all three zero, so none is a measurement.
        (0.0, 0.0, 0, (None, None, None)),
        # A measured zero beside a real peak RSS stays a zero.
        (0.0, 0.01, 1024, (0.0, 0.01, 1024)),
        (0.0, 0.0, 1024, (0.0, 0.0, 1024)),
    ],
)
def test_the_rusage_fallback_publishes_null_and_a_measured_zero_stays(
    tmp_path: Path, user: float, system: float, rss: int, expected: tuple[object, ...]
) -> None:
    def campaign(directory: Path) -> tuple[sqlite3.Connection, str]:
        con = fixture_ledger(directory)
        write_evidence(
            record(con, directory, tool="alpha", digest="aaaa", purpose="diagnostic"),
            wall_seconds=2.5,
            max_rss_kb=rss,
            execution={
                **BASE_EXECUTION,
                "max_rss_kb": rss,
                "user_cpu_seconds": user,
                "system_cpu_seconds": system,
            },
        )
        return con, adapter_root(directory, "alpha")

    [row] = built(tmp_path, campaign).rows
    outcome = row["outcome"]
    assert row["state"]["evidence"] == "RESULT_BOUND", row["state"]
    assert (
        outcome["user_cpu_seconds"],
        outcome["system_cpu_seconds"],
        outcome["max_rss_kb"],
    ) == expected


def _seekparquet_campaign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, store: dict[str, bytes], digests: list[str]
) -> Any:
    import benchmark.gcs as gcs

    def download(uri: str) -> bytes:
        if uri in store:
            return store[uri]
        raise FileNotFoundError(uri)

    monkeypatch.setattr(gcs, "download_bytes", download)

    def campaign(directory: Path) -> tuple[sqlite3.Connection, str]:
        con = fixture_ledger(directory)
        for index, digest in enumerate(digests):
            document = json.loads(replay_document(directory))
            document["backend"].update(
                server_implementation="go", fixture_uri=SEEKPARQUET_URI, fixture_sha256=digest
            )
            replay = json.dumps(document, sort_keys=True, separators=(",", ":"))
            write_evidence(
                record(
                    con,
                    directory,
                    tool="alpha",
                    digest=f"a{index:03d}",
                    purpose="diagnostic",
                    replay=replay,
                ),
                wall_seconds=2.5,
            )
        return con, adapter_root(directory, "alpha")

    return campaign


SEEKPARQUET_SUMMARY_URI = SEEKPARQUET_URI.replace("manifest.json", "fixture.json")
STALE_SUMMARY = json.dumps({"fixture": {"distinct_keys": 123}}).encode()


def test_a_seekparquet_count_never_comes_from_a_summary_beside_its_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    store = {SEEKPARQUET_URI: SEEKPARQUET_MANIFEST, SEEKPARQUET_SUMMARY_URI: STALE_SUMMARY}
    campaign = _seekparquet_campaign(tmp_path, monkeypatch, store, [digest])
    release = export(tmp_path, tmp_path / "out", campaign=campaign)
    [record_] = release.fixtures.values()
    assert (record_["object_count"], record_["object_count_source"]) == (7, "seekparquet-manifest")


@pytest.mark.parametrize(
    ("store", "reason"),
    [
        (
            {SEEKPARQUET_URI: b"{}", SEEKPARQUET_SUMMARY_URI: STALE_SUMMARY},
            "manifest digest mismatch",
        ),
        ({SEEKPARQUET_SUMMARY_URI: STALE_SUMMARY}, "manifest missing"),
    ],
    ids=["mismatched manifest beside a stale summary", "no manifest"],
)
def test_an_unverifiable_seekparquet_manifest_refuses_the_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, store: dict[str, bytes], reason: str
) -> None:
    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    campaign = _seekparquet_campaign(tmp_path, monkeypatch, store, [digest])
    with pytest.raises(public_export.ExportError, match=reason):
        export(tmp_path, tmp_path / "out", campaign=campaign)
    assert not (tmp_path / "out").exists()


def test_one_fixture_id_with_two_digests_is_refused_before_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    store = {SEEKPARQUET_URI: SEEKPARQUET_MANIFEST}
    campaign = _seekparquet_campaign(tmp_path, monkeypatch, store, [digest, "0" * 64])
    with pytest.raises(public_export.ExportError, match="more than one digest"):
        export(tmp_path, tmp_path / "out", campaign=campaign)


def test_the_validator_refuses_a_row_whose_fixture_digest_disagrees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    campaign = _seekparquet_campaign(
        tmp_path, monkeypatch, {SEEKPARQUET_URI: SEEKPARQUET_MANIFEST}, [digest]
    )
    release = built(tmp_path, campaign)
    public_export.render_release(release, tmp_path / "out", chart_spec=None)
    directory = tmp_path / "out" / "test-release"
    assert public_validate.validate(directory) == []
    rows = rows_in(directory)
    rows[0]["fixture"]["sha256"] = "0" * 64
    problems = list(
        public_validate.check_rows(
            rows,
            json.loads((directory / "manifest.json").read_text()),
            json.loads((directory / "fixtures.json").read_text()),
        )
    )
    assert any("digest disagrees with fixtures.json" in problem for problem in problems)


def test_derive_does_not_swallow_a_frozen_write_refusal() -> None:
    import benchmark.fixture_rows as fixture_rows
    import benchmark.plan as plan

    class Frozen:
        def read(self, uri: str) -> bytes:
            raise plan.FrozenWriteError("cache write inside a frozen release")

    with pytest.raises(plan.FrozenWriteError):
        fixture_rows.derive(_seekparquet_backend(SEEKPARQUET_URI, "0" * 64), Frozen())


# ── review fixes: the write guard, the index and stale figures ───────────────


def test_an_export_never_writes_through_a_link_into_another_release(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    export(tmp_path / "a", tmp_path / "a" / "out")
    other = tmp_path / "a" / "out" / "test-release"
    before = _snapshot(other)

    # A file link in the new release's directory is refused before any write.
    (tmp_path / "b").mkdir()
    linked = tmp_path / "b" / "out" / "test-release"
    linked.mkdir(parents=True)
    (linked / "summary.csv").symlink_to(other / "summary.csv")
    with pytest.raises(public_export.ExportError, match="is a symlink"):
        export(tmp_path / "b", tmp_path / "b" / "out")
    assert _snapshot(other) == before

    # So is a release directory that is itself a link.
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "out").mkdir()
    (tmp_path / "c" / "out" / "test-release").symlink_to(other)
    with pytest.raises(public_export.ExportError, match="is a symlink"):
        export(tmp_path / "c", tmp_path / "c" / "out")
    assert _snapshot(other) == before

    # A hard link is replaced, not written through: the other copy keeps its bytes.
    (tmp_path / "d").mkdir()
    hard = tmp_path / "d" / "out" / "test-release"
    hard.mkdir(parents=True)
    os.link(other / "summary.csv", hard / "summary.csv")
    export(tmp_path / "d", tmp_path / "d" / "out")
    assert _snapshot(other) == before


def test_an_unreadable_or_private_sibling_refuses_the_index_before_any_write(
    tmp_path: Path,
) -> None:
    out = tmp_path / "first" / "out"
    broken = out / "2026-01-broken"
    broken.mkdir(parents=True)
    (broken / "manifest.json").write_text("{not json")
    with pytest.raises(public_export.ExportError, match="cannot be listed in the index"):
        export(tmp_path / "first", out)
    assert sorted(path.name for path in out.iterdir()) == ["2026-01-broken"]

    leaky = tmp_path / "second" / "out"
    path = _manifest_copy(leaky, "2026-01-leaky", "2026-01-01T00:00:00+00:00")
    manifest = json.loads(path.read_text())
    manifest["title"] = "see gs://a-private-store/somewhere"
    path.write_text(json.dumps(manifest))
    with pytest.raises(public_export.ExportError, match="private result-store URI"):
        export(tmp_path / "second", leaky)
    assert sorted(item.name for item in leaky.iterdir()) == ["2026-01-leaky"]


def test_figures_no_spec_declares_are_refused_not_resealed(tmp_path: Path) -> None:
    release = export(tmp_path, tmp_path / "out")
    directory = tmp_path / "out" / "test-release"
    before = _snapshot(directory)
    # The chart spec is gone; its figures are not sealed again by a reseal ...
    with pytest.raises(public_export.ExportError, match="no chart spec declares"):
        public_reseal.reseal(directory, spec_path=spec_at(tmp_path), charts_path=None)
    # ... nor by a re-export, which refuses before writing anything.
    with pytest.raises(public_export.ExportError, match="no chart spec declares"):
        public_export.render_release(release, tmp_path / "out", chart_spec=None)
    assert _snapshot(directory) == before
    # Removing the figures with their spec lets both seal a release that validates.
    shutil.rmtree(directory / "charts")
    public_export.render_release(release, tmp_path / "out", chart_spec=None)
    assert public_validate.validate(directory) == []


# ── second review: fixture identity and layout ───────────────────────────────


def _fixture_campaign(
    monkeypatch: pytest.MonkeyPatch, store: dict[str, bytes], references: list[tuple[str, str]]
) -> Any:
    import benchmark.gcs as gcs

    def download(uri: str) -> bytes:
        if uri in store:
            return store[uri]
        raise FileNotFoundError(uri)

    monkeypatch.setattr(gcs, "download_bytes", download)

    def campaign(directory: Path) -> tuple[sqlite3.Connection, str]:
        con = fixture_ledger(directory)
        for index, (uri, digest) in enumerate(references):
            document = json.loads(replay_document(directory))
            document["backend"].update(
                server_implementation="go", fixture_uri=uri, fixture_sha256=digest
            )
            replay = json.dumps(document, sort_keys=True, separators=(",", ":"))
            write_evidence(
                record(
                    con,
                    directory,
                    tool="alpha",
                    digest=f"f{index:03d}",
                    purpose="diagnostic",
                    replay=replay,
                ),
                wall_seconds=2.5,
            )
        return con, adapter_root(directory, "alpha")

    return campaign


def test_a_seekparquet_fixture_without_a_public_identity_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    uri = "gs://store/elsewhere/seekparquet-0123456789ab/manifest.json"
    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    campaign = _fixture_campaign(monkeypatch, {uri: SEEKPARQUET_MANIFEST}, [(uri, digest)])
    with pytest.raises(public_export.ExportError, match=r"alpha\.f000\.s1: .*no public fixture"):
        built(tmp_path, campaign)


def test_one_fixture_id_with_two_layouts_is_refused_before_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reviewer's case: a parts row and a SeekParquet row share an id and a
    digest, and the parts summary's count was published unverified."""
    digest = hashlib.sha256(SEEKPARQUET_MANIFEST).hexdigest()
    parts = SEEKPARQUET_URI.replace("manifest.json", "part-*.parquet")
    store = {SEEKPARQUET_SUMMARY_URI: STALE_SUMMARY}
    campaign = _fixture_campaign(monkeypatch, store, [(parts, digest), (SEEKPARQUET_URI, digest)])
    with pytest.raises(public_export.ExportError, match="more than one layout"):
        built(tmp_path, campaign)


# ── second review: the false ceiling is a closed shape ───────────────────────


def test_the_chart_allowlist_admits_leaves_and_refuses_parents_and_wall_time() -> None:
    permitted = public_render.permitted_without_wall_time
    for path in (
        "outcome.max_rss_kb",
        "outcome.user_cpu_seconds",
        "replay.requests.after",
        "replay.requests_by_shape.worker_page",
        "tool.config.parallel_depth",
        "classification.replay_timing",
    ):
        assert permitted(path), path
    refused: tuple[str | None, ...] = (
        "outcome",
        "replay",
        "replay.requests",
        "replay.requests_by_shape",
        "tool.config",
        "outcome.wall_seconds",
        "outcome.listing_seconds",
        "derived.wall_keys_per_second",
        "derived.keys_per_sec",
        "native_summary.keys_per_sec",
        "preparation.prep_seconds",
        "outcome.started_at",
        "tool.config.a.b",
        "",
        None,
    )
    for reference in refused:
        assert not permitted(reference), reference


@pytest.mark.parametrize(
    ("change", "complaint"),
    [
        (('series_label: "{tool.name} {tool.mode}"', 'series_label: "{outcome}"'), "'outcome'"),
        (("outcome.max_rss_kb]", "outcome.max_rss_kb, outcome]"), "'outcome'"),
        (
            ("      attempt_ids: [alpha.aaaa.s1]", "      where:\n        outcome: [1]"),
            "'outcome'",
        ),
        (
            ("      attempt_ids: [alpha.aaaa.s1]", "      pick: all\n      order: outcome"),
            "unknown select key 'order'",
        ),
        (("    kind: bars\n", "    kind: bars\n    sort_by: outcome.wall_seconds\n"), "sort_by"),
        (("metric: outcome.max_rss_kb", "metric: outcome.started_at"), "outcome.started_at"),
    ],
    ids=["parent in a label", "parent column", "parent filter", "order key", "sort key", "time"],
)
def test_a_chart_reaching_a_parent_or_an_unknown_key_is_refused(
    tmp_path: Path, change: tuple[str, str], complaint: str
) -> None:
    release, spec = _no_wall_export(tmp_path, RSS_CHART.replace(*change))
    with pytest.raises(public_render.RenderError, match=re.escape(complaint)):
        public_export.render_release(release, tmp_path / "out", chart_spec=spec)
    assert not (tmp_path / "out").exists()


def _hand_edit(directory: Path, edit: Any) -> None:
    rows = rows_in(directory)
    for row in rows:
        edit(row)
    directory.joinpath("attempts.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in rows)
    )


def test_hand_edited_rates_are_refused_by_the_validator_the_reseal_and_the_renderer(
    tmp_path: Path,
) -> None:
    release, rss_chart = _no_wall_export(tmp_path, RSS_CHART)
    public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
    directory = tmp_path / "out" / "test-release"
    _hand_edit(directory, lambda row: row["derived"].update(keys_per_sec=4.0))
    assert any(
        "derived.keys_per_sec: not in the public allowlist" in problem
        for problem in public_validate.validate(directory)
    )
    with pytest.raises(public_export.ExportError, match="does not fit a no-wall-time release"):
        public_reseal.reseal(
            directory, spec_path=spec_at(tmp_path, NO_WALL_SPEC), charts_path=rss_chart
        )
    assert public_render.main(["--release-dir", str(directory), "--charts", str(rss_chart)]) == 1
    # An unknown top-level field is refused by the closed row shape too.
    _hand_edit(directory, lambda row: (row["derived"].pop("keys_per_sec"), row.update(rate=1)))
    assert any("not in the public allowlist" in p for p in public_validate.validate(directory))


def test_the_summary_header_must_be_exactly_the_permitted_one(tmp_path: Path) -> None:
    release, rss_chart = _no_wall_export(tmp_path, RSS_CHART)
    public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
    directory = tmp_path / "out" / "test-release"
    summary = directory / "summary.csv"
    lines = summary.read_text().splitlines()
    summary.write_text(
        "\n".join([lines[0] + ",keys_per_sec", *(line + ",1" for line in lines[1:])]) + "\n"
    )
    assert any(
        "summary.csv header is not the permitted header" in problem
        for problem in public_validate.validate(directory)
    )
    columns = directory / "charts" / "alpha-rss.csv"
    columns.write_text(columns.read_text().replace("outcome.max_rss_kb", "outcome"))
    assert any("lists outcome," in p for p in public_validate.validate(directory))


# ── second review: one anchored output root ──────────────────────────────────


def test_a_dotdot_output_spelling_is_anchored_before_every_check(tmp_path: Path) -> None:
    release, rss_chart = _no_wall_export(tmp_path, RSS_CHART)
    public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
    written = tmp_path / "out" / "test-release"
    spelled = tmp_path / "missing" / ".." / "out"

    # An existing symlink is seen through the spelling.
    target = tmp_path / "elsewhere.csv"
    target.write_text("keep\n")
    (written / "summary.csv").unlink()
    (written / "summary.csv").symlink_to(target)
    with pytest.raises(public_export.ExportError, match="is a symlink"):
        public_export.render_release(release, spelled, chart_spec=rss_chart)
    assert target.read_text() == "keep\n"
    (written / "summary.csv").unlink()

    # A malformed sibling manifest is found and refuses the index.
    broken = tmp_path / "out" / "2026-01-broken"
    broken.mkdir()
    (broken / "manifest.json").write_text("{not json")
    with pytest.raises(public_export.ExportError, match="cannot be listed in the index"):
        public_export.render_release(release, spelled, chart_spec=rss_chart)
    shutil.rmtree(broken)

    # A changed chart spec's stale figures are found before anything is written.
    other = tmp_path / "other-charts.yaml"
    other.write_text(RSS_CHART.replace("id: alpha-rss", "id: alpha-other"))
    with pytest.raises(public_export.ExportError, match="no chart spec declares"):
        public_export.render_release(release, spelled, chart_spec=other)


# ── second review: the cache, the second read and temporary names ────────────


def test_a_failed_evidence_read_is_not_cached_as_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmark.gcs as gcs

    calls: list[str] = []

    def flaky(uri: str) -> bytes:
        calls.append(uri)
        if len(calls) == 1:
            raise PermissionError("transient")
        return b"bytes"

    monkeypatch.setattr(gcs, "download_bytes", flaky)
    with public_export.evidence_cache(tmp_path / "cache"):
        with pytest.raises(PermissionError):
            gcs.download_bytes("gs://store/object")
        assert gcs.download_bytes("gs://store/object") == b"bytes"
        assert gcs.download_bytes("gs://store/object") == b"bytes"
    assert len(calls) == 2


def test_a_result_that_changes_between_binding_and_projection_refuses_the_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = report.load_json_at
    reads: dict[str, int] = {}

    def changing(prefix: str, name: str) -> Any:
        loaded = real(prefix, name)
        if loaded is None or name != "result.json":
            return loaded
        reads[prefix] = reads.get(prefix, 0) + 1
        if reads[prefix] == 1:
            return loaded
        result, raw = loaded
        return {**result, "row_count": 999}, raw + b" "

    monkeypatch.setattr(report, "load_json_at", changing)
    with pytest.raises(public_export.ExportError, match="changed between binding and projection"):
        built(tmp_path, tiny_campaign)


def test_a_temporary_file_is_created_exclusively_and_never_left_behind(tmp_path: Path) -> None:
    target = tmp_path / "file.txt"
    target.write_text("old")
    trap = tmp_path / "trap.txt"
    trap.write_text("untouched")
    # A link at the name the old scheme would have used changes nothing now.
    (tmp_path / f".file.txt.{os.getpid()}.pending").symlink_to(trap)
    public_render.write_atomically(target, b"new")
    assert target.read_bytes() == b"new" and trap.read_text() == "untouched"
    leftovers = {path.name for path in tmp_path.iterdir()} - {
        "file.txt",
        "trap.txt",
        f".file.txt.{os.getpid()}.pending",
    }
    assert leftovers == set()


# ── third review: templates, the closed file set, other releases' directories ─


def test_one_parser_reads_label_templates_and_refuses_malformed_ones() -> None:
    parse = public_render.parse_template
    assert parse("{tool.name} c{tool.concurrency}") == [
        ("", "tool.name"),
        (" c", None),
        ("", "tool.concurrency"),
    ]
    assert parse("plain") == [("plain", None)]
    for malformed in ("{outcome.wall_seconds", "{outcome", "x}", "{a{b}}", "{}", "{ }", "}{"):
        with pytest.raises(public_render.RenderError):
            parse(malformed)


@pytest.mark.parametrize(
    "template", ["{outcome.wall_seconds", "{outcome", "{tool.name}}", "{{tool.name}", "{}"]
)
@pytest.mark.parametrize("ceiling", [SPEC, NO_WALL_SPEC], ids=["any ceiling", "no wall time"])
def test_a_malformed_label_is_refused_before_anything_is_written(
    tmp_path: Path, template: str, ceiling: str
) -> None:
    con, root = tiny_campaign(tmp_path)
    release = public_export.build_release(
        ledger.attempt_rows(con),
        spec=public_export.load_release_spec(spec_at(tmp_path, ceiling)),
        commit=COMMIT,
        repo_root=Path(report.DEFAULT_ADAPTER_ROOT).parent.resolve(),
        adapter_root=root,
    )
    spec = tmp_path / "labels.yaml"
    spec.write_text(
        RSS_CHART.replace('series_label: "{tool.name} {tool.mode}"', f"series_label: {template!r}")
    )
    with pytest.raises(public_render.RenderError, match="label template"):
        public_export.render_release(release, tmp_path / "out", chart_spec=spec)
    assert not (tmp_path / "out").exists()


def test_a_release_holds_its_closed_file_set_and_nothing_else(tmp_path: Path) -> None:
    assert public_export.unexpected_release_files(REPO_ROOT / "results" / FROZEN) == []
    release, rss_chart = _no_wall_export(tmp_path, RSS_CHART)
    public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
    directory = tmp_path / "out" / "test-release"
    assert public_validate.validate(directory) == []
    for extra in ("rates.csv", "charts/notes.txt", "charts/sub/x.csv", ".summary.csv.pending"):
        path = directory / extra
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("derived.keys_per_sec,outcome.wall_seconds\n4.0,1.0\n")
        before = _snapshot(directory)
        with pytest.raises(public_export.ExportError, match="holds files a release may not"):
            public_reseal.reseal(
                directory, spec_path=spec_at(tmp_path, NO_WALL_SPEC), charts_path=rss_chart
            )
        assert _snapshot(directory) == before
        assert any(
            "not a file a release may hold" in problem
            for problem in public_validate.validate(directory)
        )
        with pytest.raises(public_export.ExportError, match="holds files a release may not"):
            public_export.render_release(release, tmp_path / "out", chart_spec=rss_chart)
        path.unlink()
        if extra == "charts/sub/x.csv":
            path.parent.rmdir()
    assert public_validate.validate(directory) == []


def test_an_export_never_lands_inside_or_over_another_release(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    export(tmp_path / "a", tmp_path / "a" / "out")
    other = tmp_path / "a" / "out" / "test-release"
    before = _snapshot(other)

    # An output root that is, or lies in, another release's directory, as
    # written or through a link.
    (tmp_path / "b").mkdir()
    for root in (other, other / "charts", tmp_path / "b" / "linked"):
        if root.name == "linked":
            root.symlink_to(other)
        with pytest.raises(public_export.ExportError, match="is inside the release directory"):
            export(tmp_path / "b", root)
        assert _snapshot(other) == before

    # A destination that already holds another release's manifest.
    (tmp_path / "c").mkdir()
    taken = tmp_path / "c" / "out" / "test-release"
    taken.mkdir(parents=True)
    manifest = json.loads((other / "manifest.json").read_text())
    manifest["release_id"] = "someone-else"
    (taken / "manifest.json").write_text(json.dumps(manifest))
    held = _snapshot(taken)
    with pytest.raises(public_export.ExportError, match="holds release 'someone-else'"):
        export(tmp_path / "c", tmp_path / "c" / "out")
    assert _snapshot(taken) == held


def test_the_evidence_cache_never_lands_inside_a_release(tmp_path: Path) -> None:
    export(tmp_path, tmp_path / "out")
    release = tmp_path / "out" / "test-release"
    before = _snapshot(release)
    linked = tmp_path / "cache-link"
    linked.symlink_to(release)
    for cache in (release / "cache", linked / "cache", release):
        with (
            pytest.raises(public_export.ExportError, match="is inside the release directory"),
            public_export.evidence_cache(cache),
        ):
            pass
    assert _snapshot(release) == before
    assert not (release / "cache").exists()


def _bar_row(attempt: str, value: float | None, evidence: str = "RESULT_BOUND") -> dict[str, Any]:
    return {
        "attempt_id": attempt,
        "tool": {"name": "s3p", "mode": "ls-raw", "concurrency": 100},
        "state": {"provider": "SUCCEEDED", "evidence": evidence},
        "classification": {"replay_timing": "TIMING_VALID"},
        "outcome": {"max_rss_kb": value},
    }


BAR_CHART = {
    "id": "rss",
    "kind": "bars",
    "title": "t",
    "caption": "one two three four five six seven eight nine ten",
    "axis_label": "KiB",
    "metric": "outcome.max_rss_kb",
    "series_label": "{tool.name} c{tool.concurrency}",
    "bar_label": "{attempt_id}",
    "select": {"attempt_ids": ["s3p.a.s1", "s3p.b.s1", "s3p.c.s1"]},
}


def test_a_missing_bar_value_draws_no_bar_and_says_why() -> None:
    rows = [
        _bar_row("s3p.a.s1", 1000.0),
        _bar_row("s3p.b.s1", None, evidence="MISSING_EVIDENCE"),
        _bar_row("s3p.c.s1", None),
    ]
    svg = public_render.render_bars(BAR_CHART, rows, {})
    # One background rect and one bar: neither missing value is drawn as a stub.
    assert svg.count("<rect") == 2
    assert "no bound evidence  s3p.b.s1" in svg
    assert "no value  s3p.c.s1" in svg


def test_a_chart_without_layout_keeps_its_geometry() -> None:
    svg = public_render.render_bars(BAR_CHART, [_bar_row("s3p.a.s1", 1000.0)], {})
    assert 'width="900"' in svg
    assert svg.count(str(BAR_CHART["caption"])) == 2  # the description and one caption line
    assert ">s3p c100<" in svg


def test_layout_and_row_labels_set_the_columns_wrap_the_caption_and_name_rows() -> None:
    chart = {
        **BAR_CHART,
        "layout": {"label_width": 300, "annotation_width": 250, "caption_chars": 20},
        "row_labels": {"s3p.a.s1": "s3p c100 · NARA"},
    }
    svg = public_render.render_bars(chart, [_bar_row("s3p.a.s1", 1234567.0)], {})
    assert 'width="1190"' in svg  # 300 + 10 + 630 + 250
    assert ">s3p c100 · NARA<" in svg
    assert ">1,234,567  s3p.a.s1<" in svg
    assert ">one two three four<" in svg and ">nine ten<" in svg


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"layout": {"label_width": 0}}, "positive integer"),
        ({"layout": {"margin": 10}}, "layout takes only"),
        ({"row_labels": {"s3p.z.s1": "x"}}, "does not list"),
        ({"row_labels": {"s3p.a.s1": "{tool.name}"}}, "without braces"),
    ],
)
def test_a_bad_layout_or_row_label_is_refused(extra: dict[str, Any], message: str) -> None:
    with pytest.raises(public_render.RenderError, match=message):
        public_render.render_bars({**BAR_CHART, **extra}, [_bar_row("s3p.a.s1", 1.0)], {})


def test_layout_and_row_labels_are_permitted_under_the_no_wall_ceiling() -> None:
    chart = {
        **BAR_CHART,
        "status": "rendered",
        "csv_columns": ["attempt_id"],
        "layout": {"label_width": 300},
        "row_labels": {"s3p.a.s1": "s3p c100"},
    }
    assert public_render.no_wall_chart_problems(chart) == []


def test_colour_by_gives_each_value_one_colour_and_a_legend() -> None:
    def row(attempt: str, bucket: str) -> dict[str, Any]:
        return {**_bar_row(attempt, 10.0), "target": {"bucket": bucket}}

    chart = {**BAR_CHART, "colour_by": "target.bucket"}
    svg = public_render.render_bars(
        chart, [row("s3p.a.s1", "one"), row("s3p.b.s1", "two"), row("s3p.c.s1", "one")], {}
    )
    first, second = public_render.PALETTE[0], public_render.PALETTE[1]
    # Two legend swatches and three bars: "one" twice in the first colour.
    assert svg.count(f'fill="{first}"') == 3
    assert svg.count(f'fill="{second}"') == 2
    assert ">one<" in svg and ">two<" in svg


def test_colour_by_is_a_field_reference_checked_under_the_no_wall_ceiling() -> None:
    chart = {**BAR_CHART, "status": "rendered", "csv_columns": ["attempt_id"]}
    assert public_render.no_wall_chart_problems({**chart, "colour_by": "target.bucket"}) == []
    assert public_render.no_wall_chart_problems({**chart, "colour_by": "outcome.wall_seconds"})
