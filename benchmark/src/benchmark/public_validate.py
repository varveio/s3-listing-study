"""Check one committed public release without any private access at all.

The exporter runs where the private ledger and the private evidence store are
reachable, which is exactly one machine. Everything after that is a repository
anyone can clone -- so the gate that says a release is integrity-checked and
structurally sound has to run on the committed files alone. This does, and CI
runs it on every change, which means a hand-edit to `attempts.jsonl`, a stale
`summary.csv`, a leaked private path, a fixture count inferred from subject
output, or a diagnostic relabelled as a measurement fails the build rather than
reaching a reader.

What it does not do, so nobody reads more into a pass than it earns: it does
not re-derive every `summary.csv` cell or chart value from the JSONL, and it
does not check the report's prose against the data. `results/README.md` says
the same to the reader.

Usage:
    python -m benchmark.public_validate --release-dir results/<release-id>
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Iterator, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import Any

from benchmark.public_export import (
    MEASUREMENT_REFUSED,
    ROW_SCHEMA_VERSION,
    STAGED_COUNT_SOURCES,
    counts_by,
    forbidden_hits,
    name_of,
    no_wall_time_row_problems,
    publication_status,
    sha256_hex,
    sort_key,
    summary_columns,
    unexpected_release_files,
)
from benchmark.public_render import forbids_wall_time, permitted_without_wall_time
from benchmark.replay import TIMING_VALID
from benchmark.runtime.command_adapter import PURPOSES

TEXT_SUFFIXES = {".json", ".jsonl", ".csv", ".svg", ".md", ".sha256", ".txt"}


def _files(directory: Path) -> list[Path]:
    return sorted(path for path in directory.rglob("*") if path.is_file())


def check_forbidden(paths: Sequence[Path], root: Path) -> Iterator[str]:
    """No generated file may carry private estate, whatever produced it."""
    for path in paths:
        if path.suffix not in TEXT_SUFFIXES:
            yield f"{path.relative_to(root)}: unexpected file type in a release"
            continue
        hits = forbidden_hits(path.read_text(encoding="utf-8", errors="replace"))
        if hits:
            yield f"{path.relative_to(root)}: publishes {', '.join(sorted(set(hits)))}"


def check_checksums(directory: Path) -> Iterator[str]:
    manifest_path = directory / "checksums.sha256"
    recorded: dict[str, str] = {}
    for line in manifest_path.read_text().splitlines():
        if not line.strip():
            continue
        digest, _, name = line.partition("  ")
        recorded[name] = digest
    present = {
        path.relative_to(directory).as_posix()
        for path in _files(directory)
        if path != manifest_path
    }
    for name in sorted(present - set(recorded)):
        yield f"checksums.sha256 does not cover {name}"
    for name in sorted(set(recorded) - present):
        yield f"checksums.sha256 names {name}, which is not in the release"
    for name in sorted(present & set(recorded)):
        actual = sha256_hex((directory / name).read_bytes())
        if actual != recorded[name]:
            yield f"{name}: sha256 {actual} does not match the recorded {recorded[name]}"


def check_manifest(manifest: Mapping[str, Any], directory: Path) -> Iterator[str]:
    for entry in manifest.get("files") or []:
        path = directory / str(entry["path"])
        if not path.is_file():
            yield f"manifest names {entry['path']}, which is not in the release"
            continue
        if sha256_hex(path.read_bytes()) != entry["sha256"]:
            yield f"manifest sha256 for {entry['path']} does not match the file"
    counts = (manifest.get("counts") or {}).get("attempts")
    if counts is None:
        yield "manifest records no attempt count"
    ceiling = manifest.get("claim_ceiling") or {}
    if not isinstance(ceiling, Mapping) or not ceiling:
        yield "manifest carries no machine-readable claim ceiling"
    else:
        # A flag a reader acts on without the prose must be a real boolean, as
        # the spec loader already requires; unknown keys are accepted, so a
        # later release can state a new one (publishing.md, "The claim ceiling").
        for key, value in ceiling.items():
            if not isinstance(value, bool):
                yield f"manifest claim_ceiling.{key} is {value!r}, not a boolean"


def _classified(field: str, row: Mapping[str, Any]) -> str:
    return name_of(row["classification"][field])


def check_classification(row: Mapping[str, Any]) -> Iterator[str]:
    """The status is what the exporter's own gate gives the row's public fields.

    Those fields must agree with one another first, or a forger could satisfy
    the gate from one copy of a field and the reader from the other. A fully
    coordinated edit of every copy is beyond a committed-files check; the Git
    tag is the authentic boundary.
    """
    attempt = row["attempt_id"]
    classification = row.get("classification") or {}
    replay = row.get("replay")
    if classification.get("purpose") not in PURPOSES:
        yield f"{attempt}: classification.purpose {classification.get('purpose')!r} is unknown"
    for field, value in classification.items():
        if value == "-" or value == "":
            yield f"{attempt}: classification.{field} is a sentinel, not null"
    evidence_state = None
    if replay is None:
        stray = [
            name
            for name, value in (
                ("capacity_status", classification.get("capacity_status")),
                ("replay_timing", classification.get("replay_timing")),
                ("fixture", row.get("fixture")),
                ("machine.subject_vcpus", (row.get("machine") or {}).get("subject_vcpus")),
            )
            if value is not None
        ]
        if stray:
            yield f"{attempt}: a live-S3 row carries replay-only {', '.join(stray)}"
    else:
        if classification.get("capacity_status") is None:
            yield f"{attempt}: a replay row carries no capacity status"
        for field, mirror in (
            ("capacity_status", "capacity_status"),
            ("replay_timing", "timing_state"),
        ):
            if classification.get(field) != replay.get(mirror):
                yield f"{attempt}: classification.{field} disagrees with replay.{mirror}"
        evidence_state = replay.get("evidence_state")
        yield from check_replay_block(row, replay)
    status = classification.get("publication_status")
    expected = publication_status({**classification, "replay_state": evidence_state})
    if status != expected:
        yield f"{attempt}: published as {status}, but its public fields give {expected}"


def check_replay_block(row: Mapping[str, Any], replay: Mapping[str, Any]) -> Iterator[str]:
    """The public slices of the replay evidence rule (`replay.evidence_errors`)."""
    attempt = row["attempt_id"]
    if (row.get("machine") or {}).get("subject_vcpus") != (replay.get("allocation") or {}).get(
        "subject_vcpus"
    ):
        yield f"{attempt}: machine.subject_vcpus disagrees with replay.allocation"
    if replay.get("timing_state") == TIMING_VALID and replay.get("timing_reasons"):
        yield f"{attempt}: replay.timing_state is {TIMING_VALID} beside a timing reason"
    if replay.get("evidence_state") != "COMPLETE":
        return
    if (row.get("state") or {}).get("evidence") != "RESULT_BOUND":
        yield f"{attempt}: replay.evidence_state is COMPLETE without a bound result"
    requests = replay.get("requests") or {}
    errors = replay.get("errors") or {}
    counters = [
        value
        for value in (
            requests.get("before"),
            requests.get("after"),
            errors.get("before"),
            errors.get("after"),
        )
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    ]
    if len(counters) != 4 or counters[1] <= counters[0] or counters[3] != counters[2]:
        yield (
            f"{attempt}: replay.evidence_state is COMPLETE, but its request counter did not "
            "rise or its error counter moved or is missing"
        )


def check_rows(
    rows: Sequence[Mapping[str, Any]], manifest: Mapping[str, Any], fixtures: Mapping[str, Any]
) -> Iterator[str]:
    identifiers = [str(row["attempt_id"]) for row in rows]
    duplicates = sorted({name for name in identifiers if identifiers.count(name) > 1})
    if duplicates:
        yield f"attempts.jsonl repeats attempt id(s): {', '.join(duplicates)}"
    if identifiers != [str(row["attempt_id"]) for row in sorted(rows, key=sort_key)]:
        yield "attempts.jsonl is not in the release's stable sort order"
    if len(rows) != (manifest.get("counts") or {}).get("attempts"):
        yield "manifest attempt count disagrees with attempts.jsonl"
    for field in ("purpose", "publication_status", "capacity_status", "replay_timing"):
        observed = counts_by(rows, partial(_classified, field))
        if (manifest.get("counts") or {}).get(f"by_{field}") != observed:
            yield f"manifest counts.by_{field} disagrees with attempts.jsonl"
    for row in rows:
        attempt = row["attempt_id"]
        if row.get("schema_version") != ROW_SCHEMA_VERSION:
            yield f"{attempt}: row schema_version is not {ROW_SCHEMA_VERSION}"
        if row.get("release_id") != manifest.get("release_id"):
            yield f"{attempt}: release_id does not match the manifest"
        yield from check_classification(row)
        for metric, value in (row.get("outcome") or {}).items():
            if value == "-" or value == "":
                yield f"{attempt}: outcome.{metric} is a sentinel, not null"
        fixture = row.get("fixture")
        if fixture and str(fixture["id"]) not in fixtures:
            yield f"{attempt}: fixture {fixture['id']} does not resolve in fixtures.json"
        elif fixture and fixture.get("sha256") != fixtures[str(fixture["id"])].get(
            "manifest_sha256"
        ):
            yield f"{attempt}: fixture {fixture['id']} digest disagrees with fixtures.json"


def check_fixtures(fixtures: Mapping[str, Any], manifest: Mapping[str, Any]) -> Iterator[str]:
    """A fixture's cardinality is staged or null; never what a subject returned.

    Staged means one of ``STAGED_COUNT_SOURCES``: the Java-era bundle summary or,
    added later and additively, a SeekParquet manifest's part counts.
    """
    for key, record in fixtures.items():
        count, source = record.get("object_count"), record.get("object_count_source")
        if source == "observed-row-count":
            yield f"fixtures.json: {key} takes its object_count from subject output"
        if count is not None and source not in STAGED_COUNT_SOURCES:
            yield f"fixtures.json: {key} carries an object_count with no staged source"
        if count is None and source is not None:
            yield f"fixtures.json: {key} names an object_count_source but has no count"
    listed = {
        str(entry["id"]): entry.get("object_count") for entry in manifest.get("fixtures") or []
    }
    for key, record in fixtures.items():
        if key in listed and listed[key] != record.get("object_count"):
            yield f"manifest.json: object_count for fixture {key} disagrees with fixtures.json"


def check_summary(directory: Path, rows: Sequence[Mapping[str, Any]]) -> Iterator[str]:
    with (directory / "summary.csv").open(newline="") as handle:
        table = list(csv.DictReader(handle))
    if len(table) != len(rows):
        yield f"summary.csv has {len(table)} row(s); attempts.jsonl has {len(rows)}"
        return
    for line, row in zip(table, rows, strict=True):
        if line["attempt_id"] != row["attempt_id"]:
            yield f"summary.csv is not in attempts.jsonl order at {line['attempt_id']}"
            return
        for field in ("purpose", "publication_status"):
            if line[field] != str(row["classification"][field]):
                yield f"summary.csv: {line['attempt_id']} {field} disagrees with attempts.jsonl"


def check_wall_time(
    directory: Path, rows: Sequence[Mapping[str, Any]], manifest: Mapping[str, Any]
) -> Iterator[str]:
    """Under `wall_time_comparison: false`, closed shapes only.

    Every row fits the public allowlist, with `derived` exactly
    ``NO_WALL_DERIVED_KEYS`` and `native_summary` within ``NO_WALL_NATIVE_KEYS``;
    the `summary.csv` header is exactly the permitted header; every chart CSV
    column is a field ``permitted_without_wall_time`` admits. A release that
    does not state the key (the 2026-09 release) is not checked here.
    `outcome.wall_seconds` stays a recorded field either way.
    """
    if not forbids_wall_time(manifest.get("claim_ceiling")):
        return
    yield from no_wall_time_row_problems(rows)
    with (directory / "summary.csv").open(newline="") as handle:
        header = next(csv.reader(handle), [])
    permitted = list(summary_columns(omit_rates=True))
    if header != permitted:
        yield (
            "summary.csv header is not the permitted header under a no-wall-time ceiling: "
            f"extra {sorted(set(header) - set(permitted))}, "
            f"missing {sorted(set(permitted) - set(header))}"
        )
    for path in sorted((directory / "charts").glob("*.csv")):
        with path.open(newline="") as handle:
            columns = next(csv.reader(handle), [])
        for column in columns:
            if not permitted_without_wall_time(column):
                yield (
                    f"charts/{path.name} lists {column}, which is not a permitted leaf field "
                    "under a no-wall-time ceiling"
                )


def check_charts(directory: Path, rows: Sequence[Mapping[str, Any]]) -> Iterator[str]:
    known = {str(row["attempt_id"]) for row in rows}
    refused = {
        str(row["attempt_id"])
        for row in rows
        if row["classification"]["publication_status"] == MEASUREMENT_REFUSED
    }
    for path in sorted((directory / "charts").glob("*.csv")):
        with path.open(newline="") as handle:
            reader = csv.DictReader(handle)
            lines = list(reader) if "attempt_id" in (reader.fieldnames or []) else None
        if lines is None:
            yield f"charts/{path.name} has no attempt_id column"
        else:
            for line in lines:
                attempt = line.get("attempt_id") or ""
                if not attempt:
                    yield f"charts/{path.name}: a row carries no attempt_id"
                elif attempt not in known:
                    yield f"charts/{path.name}: {attempt} is not in attempts.jsonl"
                elif attempt in refused:
                    yield f"charts/{path.name}: {attempt} is a refused measurement"
        svg = path.with_suffix(".svg")
        if not svg.is_file():
            yield f"charts/{path.name} has no figure beside it"
        elif "<script" in svg.read_text():
            yield f"charts/{svg.name} carries a script; release figures are static"


def validate(directory: Path) -> list[str]:
    problems: list[str] = []
    manifest = json.loads((directory / "manifest.json").read_text())
    fixtures = json.loads((directory / "fixtures.json").read_text())
    json.loads((directory / "subjects.json").read_text())
    rows = [
        json.loads(line)
        for line in (directory / "attempts.jsonl").read_text().splitlines()
        if line.strip()
    ]
    scanned = [*_files(directory)]
    for sibling in ("latest.json", "README.md"):
        candidate = directory.parent / sibling
        if candidate.is_file():
            scanned.append(candidate)
    problems.extend(
        f"{name}: not a file a release may hold" for name in unexpected_release_files(directory)
    )
    problems.extend(check_forbidden(scanned, directory.parent))
    problems.extend(check_checksums(directory))
    problems.extend(check_manifest(manifest, directory))
    problems.extend(check_rows(rows, manifest, fixtures))
    problems.extend(check_fixtures(fixtures, manifest))
    problems.extend(check_summary(directory, rows))
    problems.extend(check_charts(directory, rows))
    problems.extend(check_wall_time(directory, rows, manifest))
    return problems


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate a committed public release.")
    parser.add_argument("--release-dir", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        problems = validate(args.release_dir)
    except (OSError, ValueError, KeyError) as exc:
        print(
            f"public-validate: {args.release_dir} is not a readable release: {exc}", file=sys.stderr
        )
        return 1
    for problem in problems:
        print(f"public-validate: {problem}", file=sys.stderr)
    if problems:
        print(f"public-validate: {len(problems)} problem(s) in {args.release_dir}", file=sys.stderr)
        return 1
    print(
        f"public-validate: {args.release_dir} is integrity-checked, structurally valid, "
        "and carries nothing private"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
