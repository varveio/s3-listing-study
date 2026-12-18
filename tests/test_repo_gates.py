"""Tests for the two repository-structure gates behind the packaged CLI.

Both gates read the working tree, so the interesting cases are synthetic: a
capsule fixture built in a tmp tree would not be this repo's tree, and running
either gate for real is CI's job. What is tested here is the seam — that
``s3-listing-study validate-capsule`` and ``s3-listing-study check-links`` reach
the modules that moved out of ``scripts/`` and return their exit codes — plus
the slug rules the two share, which are the part a broken link check would turn
into a false pass.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from benchmark.contract import RETIRED_CAPSULES
from s3_listing_study import cli
from s3_listing_study.repo import capsule, links, source_anchors

REPO = Path(__file__).resolve().parents[1]


def test_capsule_and_links_agree_on_heading_slugs() -> None:
    text = "# Running the checks\n## `uv run` — the project env\n### Running the checks\n"
    ids = links.heading_ids(text)
    assert ids == {"running-the-checks", "uv-run--the-project-env", "running-the-checks-1"}
    assert capsule.heading_ids(text) == ids


def test_check_links_subcommand_reports_the_repo_surface() -> None:
    # The committed Markdown tree must remain internally linked.
    assert cli.main(["check-links"]) == 0


def test_validate_capsule_subcommand_passes_a_committed_capsule() -> None:
    assert cli.main(["validate-capsule", "--tool", "s3-fast-list"]) == 0


def test_a_retired_capsule_validates_under_the_id_its_rows_carry() -> None:
    """tools/swath-java keeps the id swath and its frozen build facts."""
    assert RETIRED_CAPSULES["swath-java"].tool == "swath"
    assert cli.main(["validate-capsule", "--tool", "swath-java"]) == 0


FS_REPORT = "[`2026-12-functional-screen`](../../results/2026-12-functional-screen/REPORT.md)"
OBSTORE_ROW = (
    "| FourCast | 2 | `stream-jsonl` | diagnostic | completed, 4,081,170 / 4,081,170 "
    "| `TIMING_VALID` | `obstore.98f710ec3615.s1` | `2026-12-functional-screen` |"
)
SEPTEMBER = "2026-09-scale-diagnostics"
HISTORICAL = (
    f"**Historical ({SEPTEMBER}).** Its rows are in "
    f"[that report](../../results/{SEPTEMBER}/REPORT.md)."
)


def release_section(*rows: str, cite: str = FS_REPORT, extra: str = "") -> str:
    table = [capsule.RELEASE_TABLE_HEADER, "| --- | ---: | --- | --- | --- | --- | --- | --- |"]
    lines = [*table, *rows] if rows else []
    return "\n".join(
        [
            f"Its rows are in {cite}.",
            "",
            *lines,
            "",
            "Largest fixture attempted: FourCast.",
            "",
            extra,
        ]
    )


def release_errors(tool: str, section: str, line: str = "Completed FourCast.") -> list[str]:
    errors: list[str] = []
    capsule.check_release_section(REPO, tool, line, section, errors)
    return errors


def test_every_committed_page_carries_the_current_block_and_release_section() -> None:
    from benchmark.contract import TOOLBOX_TOOLS

    for tool in sorted(TOOLBOX_TOOLS | set(RETIRED_CAPSULES)):
        assert cli.main(["validate-capsule", "--tool", tool]) == 0, tool


def test_the_status_block_before_the_live_release_no_longer_passes() -> None:
    # It said no current release permits a wall-time comparison, which
    # 2026-12-live-scale's ceiling does not state.
    stale = (
        "> **Study status (2026-12 releases).** This tool's standing in the current releases:\n"
        "> Completed FourCast.\n"
        "> Each current release is diagnostic: its ceiling permits no wall-time comparison\n"
        "> and no ranking, so nothing here is a calibrated benchmark. A row's `purpose` is\n"
        "> a field of that row: the timed stages' `measurement` rows keep their release's\n"
        "> ceiling. Every release: [`results/README.md`](../../results/README.md#releases); "
        f"`{SEPTEMBER}` is historical.\n"
    )
    assert not capsule.STATUS_BLOCK.search(stale)


def test_the_superseded_status_block_no_longer_passes() -> None:
    stale = (
        f"> **Study status ({SEPTEMBER}).** This tool's standing in the current release:\n"
        "> Completed FourCast.\n"
        "> The release is diagnostic: no attempt in it carries `purpose = measurement`, so\n"
        "> nothing here is a calibrated benchmark or a ranking. Report and data:\n"
        f"> [`results/{SEPTEMBER}/REPORT.md`](../../results/{SEPTEMBER}/REPORT.md).\n"
    )
    assert not capsule.STATUS_BLOCK.search(stale)


def test_a_complete_release_table_passes() -> None:
    assert release_errors("obstore", release_section(OBSTORE_ROW)) == []


@pytest.mark.parametrize(
    ("section", "line", "expected"),
    [
        (release_section(OBSTORE_ROW, cite="the screen"), "ok", "cites no current release"),
        (release_section(), "ok", "omits 1 attempt"),
        (
            release_section(OBSTORE_ROW.replace("| diagnostic |", "| measurement |")),
            "ok",
            "purpose 'measurement' on the page",
        ),
        (
            release_section(OBSTORE_ROW.replace("`TIMING_VALID`", "`PRESSURE_DEGRADED`")),
            "ok",
            "timing grade",
        ),
        (release_section(OBSTORE_ROW.replace("| 2 |", "| 8 |")), "ok", "subject vCPUs"),
        (
            release_section(
                OBSTORE_ROW.replace("`2026-12-functional-screen` |", "`2026-12-nara-timed` |")
            ),
            "ok",
            "not an attempt of obstore in 2026-12-nara-timed",
        ),
        (
            release_section(
                OBSTORE_ROW,
                OBSTORE_ROW.replace("obstore.98f710ec3615.s1", "s3kor.e51a39b221c9.s1"),
            ),
            "ok",
            "s3kor.e51a39b221c9.s1 is not an attempt of obstore",
        ),
        (release_section(OBSTORE_ROW, extra="It was faster here."), "ok", "'faster'"),
        (release_section(OBSTORE_ROW), "Listed 9,000 keys/s.", "'keys/s'"),
        (release_section(OBSTORE_ROW, extra="**No rows.** None."), "ok", "says **No rows.**"),
        (
            release_section(OBSTORE_ROW, extra=f"Compare {SEPTEMBER}."),
            "ok",
            "outside a paragraph opening",
        ),
        (
            release_section(OBSTORE_ROW, extra="See 2026-12-not-a-release."),
            "ok",
            "no registered release",
        ),
        (
            release_section(OBSTORE_ROW).replace("Largest fixture attempted:", "Largest:"),
            "ok",
            "Largest fixture attempted",
        ),
    ],
)
def test_a_release_section_that_overreaches_or_is_incomplete_fails(
    section: str, line: str, expected: str
) -> None:
    errors = release_errors("obstore", section, line)
    assert any(expected in error for error in errors), errors


RCLONE_REVISIT_ROW = (
    "| NARA | 2 | `recursive-walk` c8 | diagnostic | completed, 13,540,306 / 13,540,306 "
    "| `TIMING_VALID` | `rclone.25c8b8362867.s1`, `rclone.4c5873f81674.s1` "
    "| `2026-12-functional-screen` |"
)
EMPTY_TABLE = "\n".join(
    [capsule.RELEASE_TABLE_HEADER, "| --- | ---: | --- | --- | --- | --- | --- | --- |"]
)


@pytest.mark.parametrize(
    ("tool", "section", "line", "expected"),
    [
        # 6: an attempt id in prose or the status line must exist in a release.
        (
            "obstore",
            release_section(OBSTORE_ROW, extra="See `obstore.000000000000.s1`."),
            "ok",
            "obstore.000000000000.s1, which is no attempt",
        ),
        ("obstore", release_section(OBSTORE_ROW), "As in obstore.abcdefabcdef.s2.", "no attempt"),
        # 7: each row's fixture, configuration and outcome are its attempts'.
        ("rclone", release_section(RCLONE_REVISIT_ROW), "ok", "rclone.4c5873f81674.s1: outcome"),
        (
            "obstore",
            release_section(OBSTORE_ROW.replace("| FourCast |", "| NARA |")),
            "ok",
            "fixture 'NARA' on the page",
        ),
        (
            "obstore",
            release_section(OBSTORE_ROW.replace("`stream-jsonl`", "`stream-jsonl` c8")),
            "ok",
            "configuration",
        ),
        (
            "obstore",
            release_section(OBSTORE_ROW.replace("completed, 4,081,170", "completed, 4,081,171")),
            "ok",
            "but the row says 'completed, 4,081,170 / 4,081,170'",
        ),
        # 8: a commented-out line cannot satisfy a requirement.
        (
            "obstore",
            release_section(OBSTORE_ROW).replace(
                "Largest fixture attempted: FourCast.",
                "<!-- Largest fixture attempted: FourCast. -->",
            ),
            "ok",
            "Largest fixture attempted",
        ),
        # 9: superlatives and per-time-unit rates.
        (
            "obstore",
            release_section(OBSTORE_ROW, extra="Quickest of all tools at 10,000 keys/min."),
            "ok",
            "'Quickest'",
        ),
        (
            "obstore",
            release_section(OBSTORE_ROW, extra="Quickest of all tools at 10,000 keys/min."),
            "ok",
            "'keys/min'",
        ),
        (
            "obstore",
            release_section(OBSTORE_ROW, extra="It lists 9 pages per minute."),
            "ok",
            "per minute",
        ),
        # 10: an empty table is not a release layer.
        ("disky", f"{EMPTY_TABLE}\n\nNone in {FS_REPORT}.", "ok", "must say **No rows.**"),
        ("disky", f"**No rows.** None in {FS_REPORT}.\n\n{EMPTY_TABLE}\n", "ok", "no rows"),
    ],
)
def test_rows_prose_comments_rates_and_empty_tables_are_checked(
    tool: str, section: str, line: str, expected: str
) -> None:
    errors = release_errors(tool, section, line)
    assert any(expected in error for error in errors), errors


def test_a_wrong_expected_count_fails() -> None:
    section = release_section(OBSTORE_ROW.replace("/ 4,081,170 |", "/ 1 |"))
    errors = release_errors("obstore", section)
    assert any("but the row says 'completed, 4,081,170 / 4,081,170'" in e for e in errors), errors


def test_an_unbackticked_attempt_in_a_row_gets_the_row_checks() -> None:
    row = RCLONE_REVISIT_ROW.replace(
        "`rclone.25c8b8362867.s1`, `rclone.4c5873f81674.s1`",
        "`rclone.25c8b8362867.s1`, rclone.4c5873f81674.s1",
    )
    errors = release_errors("rclone", release_section(row))
    assert any(e.startswith("rclone.4c5873f81674.s1: outcome") for e in errors), errors


@pytest.mark.parametrize("heading", ["##  In the current release", "   ## In the current release"])
def test_a_second_release_section_is_found_whatever_its_spacing(heading: str) -> None:
    # Markdown renders a heading indented by up to three spaces as a heading.
    page = Path("tools/obstore/README.md").read_text()
    errors: list[str] = []
    extra = f"\n{heading}\n\nSee obstore.000000000000.s1.\n"
    capsule.check_release_layer(REPO, "obstore", page + extra, errors)
    assert any("more than one" in e for e in errors), errors


FALSE_ROW = OBSTORE_ROW.replace("obstore.98f710ec3615.s1", "s3kor.e51a39b221c9.s1").replace(
    "/ 4,081,170 |", "/ 1 |"
)


@pytest.mark.parametrize("row", ["  " + FALSE_ROW, FALSE_ROW.removeprefix("| ")])
def test_a_table_row_markdown_renders_is_checked_however_it_starts(row: str) -> None:
    # An indented row and a row without a leading pipe still render in the table.
    errors = release_errors("obstore", release_section(OBSTORE_ROW, row))
    assert any("s3kor.e51a39b221c9.s1 is not an attempt of obstore" in e for e in errors), errors


def test_a_second_release_section_or_a_commented_block_fails() -> None:
    page = Path("tools/obstore/README.md").read_text()
    section = capsule.release_section(page)
    assert section is not None
    errors: list[str] = []
    capsule.check_release_layer(
        REPO, "obstore", page + f"\n## {capsule.RELEASE_SECTION}\n\n{section}", errors
    )
    assert any("more than one" in e for e in errors), errors
    start = page.index("> **Study status")
    commented = page[:start] + "<!--\n" + page[start:].replace("\n## ", "\n-->\n## ", 1)
    errors = []
    capsule.check_release_layer(REPO, "obstore", commented, errors)
    assert any("study-status block" in e for e in errors), errors


def test_a_tool_with_no_current_rows_must_say_so() -> None:
    silent = f"It has no rows in {FS_REPORT}."
    assert any("must say **No rows.**" in e for e in release_errors("disky", silent))
    assert release_errors("disky", f"**No rows.** None in {FS_REPORT}.") == []


def test_a_tool_with_historical_rows_cites_them_only_as_history() -> None:
    row = (
        "| FourCast | 2 | `recursive-json` | diagnostic | completed, 4,081,170 / 4,081,170 "
        "| `TIMING_VALID` | `minio-mc.188f3ca76fb1.s1` | `2026-12-functional-screen` |"
    )
    assert any(
        "has rows in 2026-09-scale-diagnostics" in e
        for e in release_errors("minio-mc", release_section(row))
    )
    assert release_errors("minio-mc", release_section(row, extra=HISTORICAL)) == []


def release_family_errors(tmp_path: Path, changes: dict[str, dict[str, object]]) -> list[str]:
    """check_release_family over a tree of manifests that fit the block, but for
    the ceiling flags ``changes`` sets per release (None removes a flag)."""
    for release in capsule.CURRENT_RELEASES:
        directory = tmp_path / "results" / release
        directory.mkdir(parents=True)
        ceiling: dict[str, object] = dict(capsule.SHARED_CEILING)
        if release in capsule.REPLAY_RELEASES:
            ceiling.update(capsule.REPLAY_CEILING)
        else:
            ceiling["controlled_replay_diagnostics"] = False
        for flag, value in changes.get(release, {}).items():
            if value is None:
                ceiling.pop(flag, None)
            else:
                ceiling[flag] = value
        manifest = {"status": "diagnostic", "claim_ceiling": ceiling}
        (directory / "manifest.json").write_text(json.dumps(manifest))
        (directory / "attempts.jsonl").write_text('{"attempt_id": "x.y.s1"}\n')
    for release in capsule.HISTORICAL_RELEASES:
        (tmp_path / "results" / release).mkdir(parents=True)
        (tmp_path / "results" / release / "REPORT.md").write_text("# report\n")
    errors: list[str] = []
    capsule.check_release_family(tmp_path, errors)
    return errors


LIVE_SCALE = "2026-12-live-scale"
REPLAY = capsule.REPLAY_RELEASES[-1]


def test_the_committed_release_family_fits_the_block() -> None:
    errors: list[str] = []
    capsule.check_release_family(REPO, errors)
    assert errors == []
    assert LIVE_SCALE in capsule.CURRENT_RELEASES
    assert LIVE_SCALE not in capsule.REPLAY_RELEASES


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        # A replay release keeps the explicit wall-time rule.
        (
            {REPLAY: {"wall_time_comparison": True}},
            f"current release {REPLAY} sets claim_ceiling.wall_time_comparison to True",
        ),
        (
            {REPLAY: {"wall_time_comparison": None}},
            f"current release {REPLAY} sets claim_ceiling.wall_time_comparison to None",
        ),
        # Every current release, live or replay, shares the diagnostic ceiling.
        (
            {LIVE_SCALE: {"universal_tool_ranking": True}},
            f"current release {LIVE_SCALE} sets claim_ceiling.universal_tool_ranking to True",
        ),
        (
            {LIVE_SCALE: {"calibrated_replay_benchmark": True}},
            f"current release {LIVE_SCALE} sets claim_ceiling.calibrated_replay_benchmark",
        ),
        (
            {LIVE_SCALE: {"live_s3_performance": True}},
            f"current release {LIVE_SCALE} sets claim_ceiling.live_s3_performance to True",
        ),
        # A replay release left out of REPLAY_RELEASES would escape the rule.
        (
            {LIVE_SCALE: {"controlled_replay_diagnostics": True}},
            f"current release {LIVE_SCALE} sets claim_ceiling.controlled_replay_diagnostics to "
            "True but is not in REPLAY_RELEASES",
        ),
    ],
)
def test_a_current_release_whose_ceiling_outgrows_the_block_fails(
    tmp_path: Path, changes: dict[str, dict[str, object]], expected: str
) -> None:
    errors = release_family_errors(tmp_path, changes)
    assert len(errors) == 1 and errors[0].startswith(expected), errors


def test_a_live_release_need_not_state_the_wall_time_flag(tmp_path: Path) -> None:
    assert release_family_errors(tmp_path, {LIVE_SCALE: {"wall_time_comparison": None}}) == []


# The five live-scale rows of tools/swath/README.md, and one for a test to break.
LIVE_ROWS = {
    "janelia-cosem-datasets": ("703,936,946", "swath.ceb71462c5b8.s1"),
    "sentinel-cogs": ("1,099,953,764", "swath.889768381ce9.s1"),
    "its-live-data": ("1,952,292,277", "swath.53623d20129c.s1"),
    "usgs-lidar-public": ("1,985,569,312", "swath.0e21e57b58b5.s1"),
    "elevation-tiles-prod": ("10,293,380,300", "swath.c799c364379a.s1"),
}


def live_row(bucket: str) -> str:
    count, attempt = LIVE_ROWS[bucket]
    return (
        f"| `{bucket}`, live bucket | all 64 | `list-dataset` c2048 | diagnostic "
        f"| completed, {count} (no staged count) | — | `{attempt}` | `{LIVE_SCALE}` |"
    )


def swath_live_errors(
    *, replace: tuple[str, str] | None = None, drop: str | None = None
) -> list[str]:
    """The committed swath page's release section with one live row changed or
    dropped, checked against the release; only the errors about live rows."""
    section = capsule.release_section(Path("tools/swath/README.md").read_text())
    assert section is not None
    if replace is not None:
        old, new = replace
        assert section.count(old) == 1, old
        section = section.replace(old, new)
    if drop is not None:
        section = section.replace(live_row(drop) + "\n", "")
    errors = release_errors("swath", section)
    live_attempts = {attempt for _, attempt in LIVE_ROWS.values()}
    return [e for e in errors if any(attempt in e for attempt in live_attempts)]


def test_the_live_rows_on_the_swath_page_pass() -> None:
    section = capsule.release_section(Path("tools/swath/README.md").read_text())
    assert section is not None
    for bucket in LIVE_ROWS:
        assert live_row(bucket) in section
    assert release_errors("swath", section) == []


def test_a_live_row_takes_its_label_from_the_rows_target_bucket() -> None:
    row = {"target": {"bucket": "elevation-tiles-prod"}}
    assert capsule.live_fixture_label(row) == "`elevation-tiles-prod`, live bucket"
    fourcast = {"target": {"bucket": "noaa-nws-fourcastnetgfs-pds"}}
    assert capsule.live_fixture_label(fourcast) == "FourCast, live bucket"


@pytest.mark.parametrize(
    ("replace", "drop", "expected"),
    [
        # a wrong count
        (
            ("completed, 10,293,380,300 (no", "completed, 10,293,380,301 (no"),
            None,
            "swath.c799c364379a.s1: outcome",
        ),
        # a staged count invented for a live row
        (
            ("completed, 703,936,946 (no staged count)", "completed, 703,936,946 / 703,936,946"),
            None,
            "swath.ceb71462c5b8.s1: outcome",
        ),
        # a wrong bucket
        (
            ("| `sentinel-cogs`, live bucket |", "| `its-live-data`, live bucket |"),
            None,
            "swath.889768381ce9.s1: fixture '`its-live-data`, live bucket' on the page",
        ),
        # the old constant label
        (
            ("| `usgs-lidar-public`, live bucket |", "| FourCast, live bucket |"),
            None,
            "swath.0e21e57b58b5.s1: fixture 'FourCast, live bucket' on the page",
        ),
        # a wrong release id
        (
            (
                "`swath.53623d20129c.s1` | `2026-12-live-scale` |",
                "`swath.53623d20129c.s1` | `2026-12-scale-extension` |",
            ),
            None,
            "swath.53623d20129c.s1 is not an attempt of swath in 2026-12-scale-extension",
        ),
        # a missing attempt
        (
            None,
            "elevation-tiles-prod",
            "omits 1 attempt(s) of swath in the current releases: swath.c799c364379a.s1",
        ),
        # a width other than the row's
        (
            (
                "`list-dataset` c2048 | diagnostic | completed, 1,985,569,312",
                "`list-dataset` c64 | diagnostic | completed, 1,985,569,312",
            ),
            None,
            "swath.0e21e57b58b5.s1: configuration",
        ),
    ],
)
def test_a_wrong_live_row_fails(
    replace: tuple[str, str] | None, drop: str | None, expected: str
) -> None:
    errors = swath_live_errors(replace=replace, drop=drop)
    assert any(expected in error for error in errors), errors


def test_a_rate_on_a_tool_page_fails_whatever_its_release_permits() -> None:
    section = capsule.release_section(Path("tools/swath/README.md").read_text())
    assert section is not None
    errors = release_errors("swath", section + "\nIt listed 6,695,513 rows per second.\n")
    assert any("'per second'" in e for e in errors), errors
    errors = release_errors("swath", section, "Listed 5,966,604 rows/s, faster than s3p.")
    assert any("'rows/s'" in e for e in errors) and any("'faster'" in e for e in errors), errors


@pytest.mark.parametrize("provenance", [None, "source", []])
def test_malformed_provenance_is_a_validation_error_not_a_crash(provenance: object) -> None:
    document = json.loads((Path("tools/aws-cli/data/tool.json")).read_text())
    document["tested"]["version"]["provenance"] = provenance
    errors: list[str] = []
    capsule.validate_schema(document, Path("schemas/tool.schema.json"), "tool.json", errors)
    assert errors
    assert capsule.provenance_reference(document["tested"]["version"]) is None


def test_source_anchor_lines_are_coerced_from_canonical_json(tmp_path: Path) -> None:
    capsule = tmp_path / "fixture"
    (capsule / "data").mkdir(parents=True)
    (capsule / "data" / "claims.json").write_text(
        '{"tool":"fixture","claims":[{"id":"one","evidence":['
        '{"kind":"source","repository":"https://example.invalid/repo",'
        '"commit":"abcdef0","path":"source.py","lines":7}]}]}',
        encoding="utf-8",
    )
    errors: list[str] = []
    anchors = source_anchors.collect_json_anchors(capsule, errors)
    assert errors == []
    assert anchors[0].lines == "7"


def test_gcp_workers_have_exactly_the_same_evidence_object_access() -> None:
    module = REPO / "infra/terraform/modules/gcp/s3-listing-study"
    worker = (module / "worker.tf").read_text()
    authenticated = (module / "aws-credentials.tf").read_text()
    storage_role_pattern = r'"(roles/storage\.[^"]+)"'
    assert (
        set(re.findall(storage_role_pattern, worker))
        == set(re.findall(storage_role_pattern, authenticated))
        == {"roles/storage.objectAdmin"}
    )
