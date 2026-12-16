"""The public export must be allowlisted, deterministic, and self-validating."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import pytest

import benchmark.ledger as ledger
import benchmark.public_export as public_export
import benchmark.public_render as public_render
import benchmark.public_reseal as public_reseal
import benchmark.public_validate as public_validate
import benchmark.report as report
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
