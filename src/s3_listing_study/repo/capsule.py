"""Validate one function-grouped runnable-tool capsule.

The living contract this enforces is defined in
``docs/operating/tool-structure.md``; the frozen migration regression
(``--migration-base``) proves the capsule restructure lost nothing.

Reached as ``s3-listing-study validate-capsule``.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

try:
    import jsonschema
except ImportError:
    print("validate-capsule: Python package 'jsonschema' is required", file=sys.stderr)
    raise SystemExit(2) from None


from benchmark.contract import RETIRED_CAPSULES
from benchmark.runtime.build_selection import (
    BuildSelectionError,
    load_registered_selection,
    load_staged_selection,
)

REQUIRED_DIRS = {"data", "docs", "adapter", "research", "receipts"}
ALLOWED_ROOT = REQUIRED_DIRS | {"README.md", "build"}
REQUIRED_FILES = {
    "data/tool.json",
    "data/claims.json",
    "docs/mechanism.md",
    "docs/running.md",
    "adapter/command.py",
    "adapter/normalize.py",
}
# The migration stratum is optional: a capsule has one exactly when it appears
# in MIGRATED_TOOLS below, and its data/claims.json must then declare the
# legacy_ledger that names the legacy origins the frozen page and conservation
# map account for. A capsule with a stratum must ship both files; a
# born-canonical capsule must ship neither, so the two never drift apart.
MIGRATION_FILES = {"research/tool-page.md", "research/claims-migration.md"}
REQUIRED_H2 = {
    "At a glance",
    "How it works",
    "Modes and study coverage",
    "What we learned",
    "Limitations and open questions",
    "Navigate this directory",
    "Provenance",
    "Evidence boundary",
}
FIXTURE_TOOLS = {"s3p", "s4cmd"}

# The releases a tool page cites as current, and those it may cite only as
# history. A page's status is a fact about the study as a whole, not about the
# tool, so it is declared once here. The current releases are one family:
# register each one in CURRENT_RELEASES, and in REPLAY_RELEASES too if it ran on
# the replay instrument; check_release_family then holds its manifest to the
# block's wording, and the validator names every page whose release table lacks
# that release's rows for its tool, and no other page. A release whose ceiling
# or rows the wording below does not fit needs the wording revised first. A
# family that supersedes this one changes CURRENT_FAMILY and the block together,
# and moves these ids to HISTORICAL_RELEASES.
CURRENT_FAMILY = "2026-12"
CURRENT_RELEASES = (
    "2026-12-functional-screen",
    "2026-12-nara-timed",
    "2026-12-blockchain-diagnostics",
    "2026-12-scale-extension",
    "2026-12-live-scale",
)
# The current releases that ran on the replay instrument. The block says these,
# and only these, also permit no comparison by wall time; the others ran on
# live S3 alone, and their ceilings do not state that flag.
REPLAY_RELEASES = (
    "2026-12-functional-screen",
    "2026-12-nara-timed",
    "2026-12-blockchain-diagnostics",
    "2026-12-scale-extension",
)
HISTORICAL_RELEASES = ("2026-09-scale-diagnostics",)

# What the block's shared wording asserts, read from each release's manifest: the
# status and ceiling flags every current release shares, and the flags each
# replay release adds. A release whose manifest says otherwise fails every page
# until the wording is revised to match it.
CURRENT_RELEASE_STATUS = "diagnostic"
SHARED_CEILING = {
    "calibrated_replay_benchmark": False,
    "universal_tool_ranking": False,
    "live_s3_performance": False,
}
REPLAY_CEILING = {
    "controlled_replay_diagnostics": True,
    "wall_time_comparison": False,
}
_COUNT_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")

# The required status block, verbatim except for the one line each page fills in
# with its own outcome. It says what the current releases are, that their
# ceilings forbid reading them as a benchmark or a ranking, which of them also
# forbid a comparison by wall time, and where to find them. A release's status
# and a row's purpose are different things: the timed stages publish rows of
# purpose `measurement` inside diagnostic releases, so the block names the
# ceiling rather than claiming no row is a measurement. It links the index of
# releases rather than each report, so a release added to the family changes no
# page's block unless it changes what the block says.
STATUS_BLOCK = re.compile(
    r"^> \*\*Study status \(" + re.escape(CURRENT_FAMILY) + r" releases\)\.\*\* "
    r"This tool's standing in the current releases:\n"
    r"^> (?P<line>.+)\n"
    r"^> Each current release is diagnostic: its ceiling supports neither a calibrated\n"
    r"^> benchmark nor a ranking, and the "
    + _COUNT_WORDS[len(REPLAY_RELEASES)]
    + r" replay releases also permit no comparison\n"
    r"^> by wall time\. A row's `purpose` is a field of that row: the timed stages'\n"
    r"^> `measurement` rows keep their release's ceiling\. Every release:\n"
    r"^> \[`results/README\.md`\]"
    r"\(\.\./\.\./results/README\.md#releases\); "
    + "".join(f"`{re.escape(release)}`" for release in HISTORICAL_RELEASES)
    + r" is historical\.$",
    re.M,
)

# The release layer of a page: one H2, one table in exactly this shape, one row
# per group of attempts that share a fixture, configuration, purpose, outcome and
# grade. The validator checks every attempt id against the release it names, and
# that the table lists every attempt of this tool in the current releases.
RELEASE_SECTION = "In the current release"
RELEASE_TABLE_HEADER = (
    "| fixture | subject vCPUs | configuration | purpose | outcome | timing grade "
    "| attempts | release |"
)
NO_ROWS = "**No rows.**"
LARGEST_FIXTURE = "Largest fixture attempted:"
# No current release permits a ranking, and a tool page compares no tool with
# another whatever its release's ceiling: a release that carries a derived rate
# states it in its own report, not on a tool page. So the status line and the
# release section may not use the common words that compare or rate: comparatives,
# superlatives and per-time-unit rates. This is a backstop for common wording, not
# a proof that a page stays within a ceiling; review remains the gate.
_TIME_UNIT = r"(?:s|sec|secs|second|seconds|min|mins|minute|minutes|h|hr|hrs|hour|hours)"
COMPARISON_WORDS = re.compile(
    r"\b(?:faster|slower|fastest|slowest|quicker|quickest|outperform\w*|speed-?ups?"
    r"|rank(?:ed|s)?)\b"
    rf"|\b\w+\s*/\s*{_TIME_UNIT}\b"
    rf"|\bper\s+{_TIME_UNIT}\b",
    re.I,
)
# An attempt id anywhere in a page's release layer: tool, case hash, attempt.
ATTEMPT_ID = re.compile(r"\b[a-z0-9][a-z0-9-]*\.[0-9a-f]{12}\.s\d+\b")
# The fixture names a release table uses, by fixture id. A live row has no
# fixture: its cell is the row's target bucket, by the short name below where the
# bucket also has one as a fixture, otherwise the bucket name as code, followed by
# LIVE_SUFFIX (live_fixture_label).
FIXTURE_LABELS = {
    "noaa-nws-fourcastnetgfs-pds/seekparquet-eb0e7f5af5a2": "FourCast",
    "nara-1950-census/seekparquet-6ce6d7d12442": "NARA",
    "real-changesets/current-2908fdf": "flat",
    "noaa-nbm-grib2-pds/current-eba31d9": "NBM",
    "aws-public-blockchain/seekparquet-c4a42eb4e7fb": "blockchain",
}
LIVE_BUCKET_LABELS = {"noaa-nws-fourcastnetgfs-pds": "FourCast"}
LIVE_SUFFIX = ", live bucket"
# Keys a tool does not list by design, so its expected count is the fixture's
# staged object_count less these: the four directory markers on NARA for Daft,
# DataChain and rclone's walk (2026-12-functional-screen REPORT, "The funnel"), and the
# nine keys ending in a slash on blockchain for DataChain and rclone's walk
# (2026-12-blockchain-diagnostics and 2026-12-scale-extension REPORTs). Keyed by
# fixture, tool and mode; a mode of None covers every mode of the tool.
_NARA = "nara-1950-census/seekparquet-6ce6d7d12442"
_BLOCKCHAIN = "aws-public-blockchain/seekparquet-c4a42eb4e7fb"
EXPECTED_COUNT_EXCLUSIONS: dict[tuple[str, str, str | None], int] = {
    (_NARA, "daft", None): 4,
    (_NARA, "datachain", None): 4,
    (_NARA, "rclone", "recursive-walk"): 4,
    (_BLOCKCHAIN, "datachain", None): 9,
    (_BLOCKCHAIN, "rclone", "recursive-walk"): 9,
}
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
# Which capsules came through the legacy consolidated layout. Whether a capsule
# was migrated is a fact about its history, so it is declared here rather than
# inferred from whether data/claims.json currently declares a legacy_ledger.
# Inferring it made the stratum self-cancelling: a migrated capsule that deleted
# its ledger, every legacy_origins field and both research files reclassified
# itself as born-canonical and skipped the very preservation checks that exist to
# object. The roster and the ledger are two independent records of one fact, and
# the validator requires them to agree in both directions.
#
# What this does not close, deliberately: a change that edits both records
# together still reads as consistent. That is the subject-retirement path in
# docs/operating/tool-structure.md -- legitimate, and what happened to swath,
# whose v0.1.0-era stratum was retired with its subject. No validator can tell an
# argued retirement from an unargued deletion; what it can do is force the
# deletion to appear on this line, where an owner-reviewed tools/ PR has to see
# it. Removing a slug here is a decision, not a side effect.
MIGRATED_TOOLS = {
    "aws-cli",
    "minio-mc",
    "ps3",
    "rclone",
    "s3-fast-list",
    "s3kor",
    "s3p",
    "s4cmd",
    "s5cmd",
    "s7cmd",
}

# What a retired capsule's landing page must say before its first H2, so a
# reader who arrives there from an old link learns at once that the directory is
# a record and not the current subject (benchmark.contract.RETIRED_CAPSULES).
RETIRED_NOTICE = "> **Retired implementation"

HISTORICAL_BANNER = re.compile(
    r"^> \*\*Historical landing page \(\d{4}-\d{2}-\d{2}, capsule migration\)\.\*\* "
    r"This is the full\n"
    r"^> pre-restructure landing page\. Any `current-state` wording below is historical\n"
    r"^> as of the date it records and is superseded by the root README and `data/`\.\n"
    r"^> Only this banner and link targets changed; body prose and evidence\n"
    r"^> qualifications are preserved\.\n\n",
    re.M,
)


def repo_root() -> Path:
    """The repo root, two levels above this package — this gate reads the working tree."""
    return Path(__file__).resolve().parents[3]


def load_json(path: Path, errors: list[str]) -> object | None:
    try:
        document: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"{path}: {exc}")
        return None
    return document


def validate_schema(instance: object, schema_path: Path, label: str, errors: list[str]) -> None:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    for error in sorted(validator.iter_errors(instance), key=lambda item: list(item.path)):
        location = ".".join(str(part) for part in error.path) or "<root>"
        errors.append(f"{label}:{location}: {error.message}")


def provenance_reference(item: object) -> str | None:
    """Return a provenance reference only from the schema's expected object shape."""
    provenance = item.get("provenance") if isinstance(item, dict) else None
    reference = provenance.get("reference") if isinstance(provenance, dict) else None
    return reference if isinstance(reference, str) else None


def check_claim_schema_contract(schema_path: Path, errors: list[str]) -> None:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())

    ledger: dict[str, object] = {
        "source": "../research/tool-page.md",
        "migration_map": "../research/claims-migration.md",
        "expected_origins": ["M1"],
    }

    def document(
        status: str,
        evidence: list[dict[str, str]],
        legacy_ledger: dict[str, object] | None = None,
        legacy_origins: list[str] | None = None,
    ) -> dict[str, object]:
        # A None stratum argument omits the key entirely, which is how a
        # born-canonical capsule differs from a migrated one.
        claim: dict[str, object] = {
            "id": "schema-fixture",
            "statement": "A schema contract fixture.",
            "scope": "runtime",
            "status": status,
            "disposition": "retained",
            "qualification": "Used only to test schema semantics.",
        }
        if legacy_origins is not None:
            claim["legacy_origins"] = legacy_origins
        claim["evidence"] = evidence
        fixture: dict[str, object] = {
            "$schema": "../../../schemas/claims.schema.json",
            "schema_version": 1,
            "tool": "schema-fixture",
        }
        if legacy_ledger is not None:
            fixture["legacy_ledger"] = legacy_ledger
        fixture["claims"] = [claim]
        return fixture

    def migrated(status: str, evidence: list[dict[str, str]]) -> dict[str, object]:
        return document(status, evidence, legacy_ledger=ledger, legacy_origins=["M1"])

    def with_second_claim(
        fixture: dict[str, object],
        legacy_origins: list[str] | None,
    ) -> dict[str, object]:
        # The half-present stratum needs two claims to express: one document,
        # one claim conserving an origin and one not.
        claims = fixture["claims"]
        assert isinstance(claims, list)
        first = claims[0]
        assert isinstance(first, dict)
        second = dict(first)
        second["id"] = "schema-fixture-two"
        if legacy_origins is None:
            second.pop("legacy_origins", None)
        else:
            second["legacy_origins"] = legacy_origins
        return {**fixture, "claims": [first, second]}

    run_evidence = [{"kind": "run", "receipt": "../receipts/fixture"}]
    valid = {
        "confirmed-run": migrated("confirmed", run_evidence),
        "supported-source": migrated(
            "supported",
            [
                {
                    "kind": "source",
                    "subject": "upstream",
                    "repository": "https://example.com/repo",
                    "commit": "abcdef0",
                    "path": "src/main.rs",
                }
            ],
        ),
        "unverified-none": migrated("unverified", [{"kind": "none", "reason": "Not run."}]),
        "unverifiable-none": migrated(
            "unverifiable", [{"kind": "none", "reason": "No surviving evidence."}]
        ),
        "born-canonical-run": document("confirmed", run_evidence),
        "born-canonical-none": document("unverified", [{"kind": "none", "reason": "Not run."}]),
        # The stratum rule is per-document, so it must not misfire on the
        # ordinary migrated shape of several claims each conserving an origin.
        "migrated-two-claims": with_second_claim(migrated("confirmed", run_evidence), ["M1"]),
    }
    invalid = {
        "confirmed-with-none": migrated(
            "confirmed",
            [
                {"kind": "run", "receipt": "../receipts/fixture"},
                {"kind": "none", "reason": "Contradictory evidence state."},
            ],
        ),
        "supported-with-none": migrated("supported", [{"kind": "none", "reason": "Not evidence."}]),
        "unverified-with-source": migrated(
            "unverified",
            [
                {
                    "kind": "source",
                    "subject": "upstream",
                    "repository": "https://example.com/repo",
                    "commit": "abcdef0",
                    "path": "src/main.rs",
                }
            ],
        ),
        "source-with-receipt": migrated(
            "supported",
            [
                {
                    "kind": "source",
                    "subject": "upstream",
                    "repository": "https://example.com/repo",
                    "commit": "abcdef0",
                    "path": "src/main.rs",
                    "receipt": "../receipts/fixture",
                }
            ],
        ),
        "run-with-source-fields": migrated(
            "confirmed",
            [
                {
                    "kind": "run",
                    "receipt": "../receipts/fixture",
                    "repository": "https://example.com/repo",
                }
            ],
        ),
        "born-canonical-confirmed-without-run": document(
            "confirmed",
            [
                {
                    "kind": "documentation",
                    "url": "https://example.com/docs",
                }
            ],
        ),
        "ledger-missing-migration-map": document(
            "confirmed",
            run_evidence,
            legacy_ledger={"source": "../research/tool-page.md", "expected_origins": ["M1"]},
            legacy_origins=["M1"],
        ),
        "ledger-foreign-source": document(
            "confirmed",
            run_evidence,
            legacy_ledger={**ledger, "source": "../research/report.md"},
            legacy_origins=["M1"],
        ),
        "ledger-empty-origins": document(
            "confirmed",
            run_evidence,
            legacy_ledger={**ledger, "expected_origins": []},
            legacy_origins=["M1"],
        ),
        "claim-empty-legacy-origins": document(
            "confirmed",
            run_evidence,
            legacy_ledger=ledger,
            legacy_origins=[],
        ),
        # Both directions of the all-or-nothing stratum rule, including the
        # half-present shape a ledger plus a partially stripped claim set makes.
        "ledger-without-claim-origins": document(
            "confirmed",
            run_evidence,
            legacy_ledger=ledger,
            legacy_origins=None,
        ),
        "claim-origins-without-ledger": document(
            "confirmed",
            run_evidence,
            legacy_ledger=None,
            legacy_origins=["M1"],
        ),
        "ledger-with-one-claim-missing-origins": with_second_claim(
            migrated("confirmed", run_evidence),
            None,
        ),
    }
    for name, fixture in valid.items():
        if list(validator.iter_errors(fixture)):
            errors.append(f"claims schema rejects valid contract fixture: {name}")
    for name, fixture in invalid.items():
        if not list(validator.iter_errors(fixture)):
            errors.append(f"claims schema admits invalid contract fixture: {name}")


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git in ``repo`` and capture decoded output; a failure is the caller's to report."""
    return subprocess.run(["git", *args], cwd=repo, text=True, capture_output=True, check=False)


def git_bytes(repo: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """As :func:`git`, but for blobs that are compared byte for byte."""
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, check=False)


def heading_ids(text: str) -> set[str]:
    ids: set[str] = set()
    counts: dict[str, int] = {}
    for match in re.finditer(r"^#{1,6}\s+(.+?)\s*#*\s*$", text, re.M):
        label = re.sub(r"[`*~]", "", match.group(1)).strip().lower()
        slug = re.sub(r"[^\w\- ]", "", label, flags=re.UNICODE)
        slug = re.sub(r"\s", "-", slug).strip("-")
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        ids.add(slug if count == 0 else f"{slug}-{count}")
    ids.update(re.findall(r"<a\s+(?:name|id)=[\"']([^\"']+)", text, re.I))
    return ids


def check_markdown_links(capsule: Path, errors: list[str]) -> None:
    pattern = re.compile(r"\[[^]]*\]\(([^)\s]+)(?:\s+[\"'][^\"']*[\"'])?\)")
    for page in capsule.rglob("*.md"):
        rel = page.relative_to(capsule)
        if "receipts" in rel.parts:
            continue
        for raw_target in pattern.findall(page.read_text(encoding="utf-8")):
            if raw_target.startswith(("http://", "https://", "mailto:")):
                continue
            path_text, separator, fragment = raw_target.partition("#")
            retired_adapter = "run" + ".sh"
            if "research" in rel.parts and Path(path_text).name == retired_adapter:
                # Frozen research preserves links into the pre-cutover tree as evidence.
                continue
            resolved = page if not path_text else (page.parent / path_text).resolve()
            if not resolved.exists():
                errors.append(f"broken link in {rel}: {raw_target}")
                continue
            if separator and fragment:
                fragment_file = resolved / "README.md" if resolved.is_dir() else resolved
                if fragment_file.suffix.lower() != ".md" or not fragment_file.is_file():
                    errors.append(f"fragment target is not Markdown in {rel}: {raw_target}")
                elif fragment not in heading_ids(fragment_file.read_text(encoding="utf-8")):
                    errors.append(f"missing fragment in {rel}: {raw_target}")


def mask_markdown_link_targets(text: str) -> str:
    pattern = re.compile(r"(!?\[[^]\n]*\]\()([^)\s]+)(\s+[\"'][^\"'\n]*[\"'])?(\))")
    return pattern.sub(
        lambda match: match.group(1) + "<TARGET>" + (match.group(3) or "") + match.group(4),
        text,
    )


@functools.cache
def release_attempts(repo: Path, release: str) -> tuple[dict[str, Any], ...]:
    """Every row of a committed release's ``attempts.jsonl``; empty if it is absent."""
    path = repo / "results" / release / "attempts.jsonl"
    if not path.is_file():
        return ()
    return tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())


def capsule_of_row(row: dict[str, Any]) -> str:
    """The capsule directory a release row belongs to: routed by tool slice to a
    retired record (benchmark.contract.RETIRED_CAPSULES), otherwise its tool id."""
    tool = row.get("tool") or {}
    name = str(tool.get("name"))
    tool_slice = tool.get("tool_slice_sha256")
    for directory, retired in RETIRED_CAPSULES.items():
        if retired.tool == name and tool_slice in retired.tool_slices:
            return directory
    return name


def check_release_family(repo: Path, errors: list[str]) -> None:
    """Each current release exists and its manifest still says what the shared
    status block says of it; each historical release still exists."""
    for release in REPLAY_RELEASES:
        if release not in CURRENT_RELEASES:
            errors.append(f"replay release {release} is not in CURRENT_RELEASES")
    for release in CURRENT_RELEASES:
        manifest_path = repo / "results" / release / "manifest.json"
        manifest = load_json(manifest_path, errors)
        if not isinstance(manifest, dict):
            continue
        if manifest.get("status") != CURRENT_RELEASE_STATUS:
            errors.append(
                f"current release {release} has status {manifest.get('status')!r}; the "
                f"shared status block (capsule.STATUS_BLOCK) calls it {CURRENT_RELEASE_STATUS!r}"
            )
        ceiling = manifest.get("claim_ceiling")
        ceiling = ceiling if isinstance(ceiling, dict) else {}
        required = dict(SHARED_CEILING)
        if release in REPLAY_RELEASES:
            required.update(REPLAY_CEILING)
        elif ceiling.get("controlled_replay_diagnostics") is not False:
            # The block counts the replay releases; one left out of REPLAY_RELEASES
            # would escape the wall-time rule and the count.
            errors.append(
                f"current release {release} sets claim_ceiling.controlled_replay_diagnostics to "
                f"{ceiling.get('controlled_replay_diagnostics')!r} but is not in REPLAY_RELEASES"
            )
        for flag, value in required.items():
            if ceiling.get(flag) is not value:
                errors.append(
                    f"current release {release} sets claim_ceiling.{flag} to "
                    f"{ceiling.get(flag)!r}; the shared status block's wording relies on {value!r}"
                )
        if not release_attempts(repo, release):
            errors.append(f"current release {release} has no attempts.jsonl rows")
    for release in HISTORICAL_RELEASES:
        if not (repo / "results" / release / "REPORT.md").is_file():
            errors.append(f"historical release {release} has no REPORT.md")


@functools.cache
def release_fixture_counts(repo: Path, release: str) -> dict[str, int]:
    """Each fixture's object_count in a release's fixtures.json."""
    path = repo / "results" / release / "fixtures.json"
    if not path.is_file():
        return {}
    fixtures = json.loads(path.read_text(encoding="utf-8"))
    return {
        str(key): int(value["object_count"])
        for key, value in fixtures.items()
        if isinstance(value, dict) and isinstance(value.get("object_count"), int)
    }


def expected_count(repo: Path, release: str, row: dict[str, Any]) -> int | None:
    """The count a row's listing is expected to return: the fixture's staged
    object_count less the tool's documented exclusions; None for a live row."""
    fixture_id = (row.get("fixture") or {}).get("id")
    if fixture_id is None:
        return None
    total = release_fixture_counts(repo, release).get(fixture_id)
    if total is None:
        return None
    tool = row.get("tool") or {}
    name, mode = str(tool.get("name")), tool.get("mode")
    excluded = EXPECTED_COUNT_EXCLUSIONS.get(
        (fixture_id, name, mode), EXPECTED_COUNT_EXCLUSIONS.get((fixture_id, name, None), 0)
    )
    return total - excluded


def live_fixture_label(row: dict[str, Any]) -> str:
    """A release table's fixture cell for a live row, from its ``target.bucket``."""
    bucket = str((row.get("target") or {}).get("bucket"))
    return LIVE_BUCKET_LABELS.get(bucket, f"`{bucket}`") + LIVE_SUFFIX


def config_label(tool: dict[str, Any]) -> str:
    """A release table's configuration cell for a row's ``tool.config``."""
    config = tool.get("config") or {}
    label = f"`{config.get('mode')}`"
    if config.get("concurrency") is not None:
        label += f" c{config['concurrency']}"
    parts = [label]
    for key, name in (
        ("parallel_depth", "depth"),
        ("prefix_count", "prefix-count"),
        ("range_listing", "range_listing"),
    ):
        if key in config:
            parts.append(f"{name} {config[key]}")
    return ", ".join(parts)


def outcome_error(cell: str, row: dict[str, Any], expected: int | None) -> str | None:
    """Why an outcome cell misstates its row, or None. Completed is a settled,
    bound attempt with exit 0 and a count, shown against its expected count;
    anything else names its failure."""
    outcome = row.get("outcome") or {}
    state = row.get("state") or {}
    count = outcome.get("row_count")
    code = outcome.get("subject_exit_code")
    if state.get("evidence") != "RESULT_BOUND":
        want = "no bound evidence"
        return None if cell == want else f"outcome {cell!r}, but the row has {want}"
    if code == 0 and count is not None:
        if row.get("fixture") is None:
            want = f"completed, {count:,} (no staged count)"
        elif expected is None:
            return f"no expected count is known for {row.get('fixture')}"
        else:
            want = f"completed, {count:,} / {expected:,}"
        return None if cell == want else f"outcome {cell!r}, but the row says {want!r}"
    if code == 124 or outcome.get("timed_out"):
        want = "timed out (subject exit 124), no count"
    else:
        want = f"killed (subject exit {code}), no count".replace("-", "\u2212")
    return None if cell == want else f"outcome {cell!r}, but the row says {want!r}"


_BLANKS = re.compile(r"[ \t]+")
_TABLE_END = re.compile(r" {0,3}(#{1,6}(?:[ \t]|$)|>|```|~~~)")


def normalize_headings(text: str) -> str:
    """ATX headings with up to three spaces of indentation removed and runs of
    spaces or tabs collapsed, so a heading cannot escape a match by its spacing."""
    return re.sub(
        r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*$",
        lambda m: m.group(1) + " " + _BLANKS.sub(" ", m.group(2)),
        text,
        flags=re.M,
    )


def release_section(readme: str) -> str | None:
    match = re.search(
        rf"^## {re.escape(RELEASE_SECTION)}\s*$\n(?P<body>.*?)(?=^## |\Z)",
        readme,
        re.M | re.S,
    )
    return match.group("body") if match else None


def release_table(section: str, errors: list[str]) -> list[list[str]] | None:
    """The cells of each row of the section's release table, or None if it has none."""
    lines = section.splitlines()
    headers = [index for index, line in enumerate(lines) if line.strip() == RELEASE_TABLE_HEADER]
    if not headers:
        if any(line.startswith("| fixture |") for line in lines):
            errors.append(
                f"release table header must be exactly {RELEASE_TABLE_HEADER!r} "
                "(capsule.RELEASE_TABLE_HEADER)"
            )
        return None
    if len(headers) > 1:
        errors.append("release section has more than one release table")
    rows: list[list[str]] = []
    for line in lines[headers[0] + 2 :]:
        # Markdown keeps a table going through every non-blank line, indented or
        # without a leading pipe, until a blank line or another block starts.
        if not line.strip() or _TABLE_END.match(line):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def check_release_section(
    repo: Path, capsule_name: str, status_line: str | None, section: str, errors: list[str]
) -> None:
    """The page's release layer cites the current releases, lists every one of
    this capsule's attempts in them against the rows, and cites a historical
    release only as history. Comments are stripped first, so a page cannot hide
    a stale row or a claim from the check. The comparison-word filter is a
    backstop for common wording, not a proof that a page stays within a
    release's ceiling; review remains the gate."""
    section = HTML_COMMENT.sub("", section)
    status_line = HTML_COMMENT.sub("", status_line or "")
    for text in (status_line, section):
        for match in COMPARISON_WORDS.finditer(text):
            errors.append(
                f"release text uses {match.group(0)!r}: a tool page neither ranks nor compares "
                "tools, and states no rate (capsule.COMPARISON_WORDS)"
            )
    cited = set(re.findall(r"\(\.\./\.\./results/([^/)#]+)/REPORT\.md", section))
    if not cited & set(CURRENT_RELEASES):
        errors.append(
            f"release section cites no current release report ({', '.join(CURRENT_RELEASES)})"
        )
    named = set(re.findall(r"\b(\d{4}-\d{2}-[a-z][a-z0-9-]*[a-z0-9])\b", section))
    for release in sorted(named - set(CURRENT_RELEASES) - set(HISTORICAL_RELEASES)):
        errors.append(f"release section names {release!r}, which is no registered release")

    expected: dict[str, tuple[str, dict[str, Any]]] = {}
    for release in CURRENT_RELEASES:
        for row in release_attempts(repo, release):
            if capsule_of_row(row) == capsule_name:
                expected[str(row.get("attempt_id"))] = (release, row)

    rows = release_table(section, errors)
    listed: set[str] = set()
    for cells in rows or []:
        if len(cells) != 8:
            errors.append(f"release table row has {len(cells)} cells, not 8: {cells}")
            continue
        fixture, vcpus, config, purpose, outcome, grade, attempts, release_cell = cells
        release = release_cell.strip("`")
        if release not in CURRENT_RELEASES:
            errors.append(f"release table row names {release_cell}, not a current release")
            continue
        # Every attempt-shaped token anywhere in the row is an attempt of the row,
        # backticked or not, so none escapes the row-level checks.
        ids = list(
            dict.fromkeys(
                re.findall(r"`([^`]+)`", attempts) + ATTEMPT_ID.findall(" | ".join(cells))
            )
        )
        if not ids:
            errors.append(f"release table row names no attempt: {cells}")
        for attempt_id in ids:
            if attempt_id in listed:
                errors.append(f"release table lists {attempt_id} twice")
            listed.add(attempt_id)
            found = expected.get(attempt_id)
            if found is None or found[0] != release:
                errors.append(f"{attempt_id} is not an attempt of {capsule_name} in {release}")
                continue
            row = found[1]
            fixture_id = (row.get("fixture") or {}).get("id")
            want_fixture = (
                live_fixture_label(row) if fixture_id is None else FIXTURE_LABELS.get(fixture_id)
            )
            if fixture != want_fixture:
                errors.append(
                    f"{attempt_id}: fixture {fixture!r} on the page, {want_fixture!r} for the "
                    "row (capsule.FIXTURE_LABELS, capsule.live_fixture_label)"
                )
            want_config = config_label(row.get("tool") or {})
            if config != want_config:
                errors.append(
                    f"{attempt_id}: configuration {config!r} on the page, {want_config!r} "
                    "in the row"
                )
            problem = outcome_error(outcome, row, expected_count(repo, release, row))
            if problem:
                errors.append(f"{attempt_id}: {problem}")
            classification = row.get("classification") or {}
            if purpose != classification.get("purpose"):
                errors.append(
                    f"{attempt_id}: purpose {purpose!r} on the page, "
                    f"{classification.get('purpose')!r} in the row"
                )
            machine = row.get("machine") or {}
            subject = machine.get("subject_vcpus")
            want_vcpus = str(subject) if subject is not None else f"all {machine.get('vcpus')}"
            if vcpus != want_vcpus:
                errors.append(
                    f"{attempt_id}: subject vCPUs {vcpus!r} on the page, {want_vcpus!r} in the row"
                )
            timing = (row.get("replay") or {}).get("timing_state")
            want_grade = f"`{timing}`" if timing else "—"
            if grade != want_grade:
                errors.append(
                    f"{attempt_id}: timing grade {grade!r} on the page, {want_grade!r} in the row"
                )
    if rows is not None and not rows:
        errors.append("release table has no rows; a tool without rows says **No rows.**")
    known = {
        str(row.get("attempt_id"))
        for release in CURRENT_RELEASES + HISTORICAL_RELEASES
        for row in release_attempts(repo, release)
    }
    for text in (status_line, section):
        for token in sorted(set(ATTEMPT_ID.findall(text)) - known):
            errors.append(
                f"release text names {token}, which is no attempt of a registered release"
            )
    missing = sorted(set(expected) - listed)
    if missing:
        errors.append(
            f"release table omits {len(missing)} attempt(s) of {capsule_name} in the current "
            f"releases: {', '.join(missing[:6])}{' ...' if len(missing) > 6 else ''}"
        )
    if expected:
        if NO_ROWS in section:
            errors.append(f"release section says {NO_ROWS} but {capsule_name} has current rows")
        if LARGEST_FIXTURE not in section:
            errors.append(f"release section does not state {LARGEST_FIXTURE!r}")
    elif NO_ROWS not in section:
        errors.append(
            f"{capsule_name} has no rows in the current releases; its release section must "
            f"say {NO_ROWS} and why"
        )

    paragraphs = re.split(r"\n\s*\n", section)
    for release in HISTORICAL_RELEASES:
        marker = f"**Historical ({release}).**"
        for paragraph in paragraphs:
            if release in paragraph and not paragraph.lstrip().startswith(marker):
                errors.append(
                    f"release section names {release} outside a paragraph opening {marker!r}"
                )
        has_rows = any(
            capsule_of_row(row) == capsule_name for row in release_attempts(repo, release)
        )
        report = f"(../../results/{release}/REPORT.md)"
        if has_rows and not any(p.lstrip().startswith(marker) and report in p for p in paragraphs):
            errors.append(
                f"{capsule_name} has rows in {release}; the release section needs one "
                f"paragraph opening {marker!r} that links its report"
            )


def check_release_layer(repo: Path, capsule_name: str, readme: str, errors: list[str]) -> None:
    """The status block, the current release family and the one release section
    of a README, read with HTML comments stripped."""
    readme = normalize_headings(HTML_COMMENT.sub("", readme))
    intro = re.split(r"^##\s+", readme, maxsplit=1, flags=re.M)[0]
    status = STATUS_BLOCK.search(intro)
    if not status:
        errors.append(
            "README introduction must carry the required study-status block for the "
            f"{CURRENT_FAMILY} releases (see capsule.STATUS_BLOCK) before the first H2"
        )
    check_release_family(repo, errors)
    if len(re.findall(rf"^## {re.escape(RELEASE_SECTION)}\s*$", readme, re.M)) > 1:
        errors.append(f"README has more than one '## {RELEASE_SECTION}' section")
    section = release_section(readme)
    if section is None:
        errors.append(f"README has no '## {RELEASE_SECTION}' section")
    else:
        check_release_section(
            repo, capsule_name, status.group("line") if status else None, section, errors
        )


def check_research_preservation(
    repo: Path, capsule: Path, tool: str, base: str, errors: list[str]
) -> None:
    old_page = git(repo, "show", f"{base}:tools/{tool}/README.md")
    if old_page.returncode != 0:
        errors.append(f"cannot read historical tool page from {base}: {old_page.stderr.strip()}")
    else:
        page = capsule / "research" / "tool-page.md"
        if page.is_file():
            current = page.read_text(encoding="utf-8")
            banners = list(HISTORICAL_BANNER.finditer(current))
            if len(banners) != 1 or banners[0].start() > 200:
                errors.append(
                    "research/tool-page.md must contain one exact historical banner "
                    "immediately after its title"
                )
            else:
                banner = banners[0]
                without_banner = current[: banner.start()] + current[banner.end() :]
                if mask_markdown_link_targets(without_banner) != mask_markdown_link_targets(
                    old_page.stdout
                ):
                    errors.append(
                        "research/tool-page.md changes body content beyond the banner "
                        "and Markdown link targets"
                    )

    old_root = f"tools/{tool}/research"
    listed = git(repo, "ls-tree", "-r", "--name-only", base, "--", old_root)
    if listed.returncode != 0:
        errors.append(f"cannot inspect historical research from {base}: {listed.stderr.strip()}")
        return
    old_paths = {Path(line).relative_to(old_root) for line in listed.stdout.splitlines() if line}
    research = capsule / "research"
    current_paths = {path.relative_to(research) for path in research.rglob("*") if path.is_file()}
    expected_paths = old_paths | {Path("tool-page.md"), Path("claims-migration.md")}
    if current_paths != expected_paths:
        errors.append(
            "research file-set changed beyond adding tool-page.md and claims-migration.md: "
            f"missing={sorted(map(str, expected_paths - current_paths))} "
            f"unexpected={sorted(map(str, current_paths - expected_paths))}"
        )
    for relative in sorted(old_paths):
        current_path = research / relative
        if not current_path.is_file():
            continue
        old = git_bytes(repo, "show", f"{base}:{old_root}/{relative}")
        if old.returncode != 0:
            errors.append(f"cannot read historical research file from {base}: {relative}")
            continue
        current_bytes = current_path.read_bytes()
        if relative.suffix.lower() == ".md":
            try:
                old_text = old.stdout.decode("utf-8")
                current_text = current_bytes.decode("utf-8")
            except UnicodeDecodeError:
                errors.append(f"historical Markdown is not UTF-8: {relative}")
                continue
            if mask_markdown_link_targets(current_text) != mask_markdown_link_targets(old_text):
                errors.append(f"research/{relative} changes content beyond Markdown link targets")
        elif current_bytes != old.stdout:
            errors.append(f"research/{relative} differs from {base}")


def check_fixture_reclassification(
    repo: Path, capsule: Path, tool: str, base: str, errors: list[str]
) -> None:
    old_root = f"tools/{tool}/receipts/smoke/_adapter"
    listed = git(repo, "ls-tree", "-r", "--name-only", base, "--", old_root)
    if listed.returncode != 0:
        errors.append(f"cannot inspect base fixtures: {listed.stderr.strip()}")
        return
    old_paths = [line for line in listed.stdout.splitlines() if line]
    if not old_paths:
        errors.append(f"{tool} is a fixture exception but {base} has no {old_root} files")
        return
    destination = capsule / "adapter" / "fixtures"
    expected_rel = {Path(path).relative_to(old_root) for path in old_paths}
    actual_rel = (
        {path.relative_to(destination) for path in destination.rglob("*") if path.is_file()}
        if destination.exists()
        else set()
    )
    if expected_rel != actual_rel:
        errors.append(
            f"fixture file-set mismatch: missing={sorted(map(str, expected_rel - actual_rel))} "
            f"unexpected={sorted(map(str, actual_rel - expected_rel))}"
        )
    for old_path in old_paths:
        relative = Path(old_path).relative_to(old_root)
        new_path = destination / relative
        if not new_path.is_file():
            continue
        old = git_bytes(repo, "show", f"{base}:{old_path}")
        if old.returncode != 0:
            errors.append(f"cannot read base fixture: {old_path}")
            continue
        allowed = old.stdout
        if tool == "s3p" and relative.as_posix() == "check.sh":
            allowed = allowed.replace(b"../../../normalize.sh", b"../normalize.sh")
        if tool == "s3p" and relative.name == "README.md":
            allowed = allowed.replace(b"tools/s3p/normalize.sh", b"tools/s3p/adapter/normalize.sh")
        if new_path.read_bytes() != allowed:
            errors.append(f"fixture differs beyond named helper edit: {relative}")

    diff = git(repo, "diff", "--name-status", base, "--", f"tools/{tool}/receipts")
    if diff.returncode != 0:
        errors.append(f"cannot compare fixture receipts with {base}: {diff.stderr.strip()}")
    else:
        for line in diff.stdout.splitlines():
            status, _, path = line.partition("\t")
            if status != "D" or not path.startswith(old_root + "/"):
                errors.append(f"receipt change outside synthetic fixture removal: {line}")


def check_receipts(repo: Path, capsule: Path, tool: str, base: str, errors: list[str]) -> None:
    if tool in FIXTURE_TOOLS:
        check_fixture_reclassification(repo, capsule, tool, base, errors)
        return
    receipts = f"tools/{tool}/receipts"
    diff = git(repo, "diff", "--name-only", base, "--", receipts)
    if diff.returncode != 0:
        errors.append(f"could not compare receipts with {base}: {diff.stderr.strip()}")
    elif diff.stdout.strip():
        errors.append(f"receipts differ from {base}: {diff.stdout.strip()}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="s3-listing-study validate-capsule")
    parser.add_argument("--tool", required=True, help="tool directory slug")
    parser.add_argument(
        "--migration-base",
        "--base",
        dest="migration_base",
        help=(
            "pre-capsule git ref for the frozen migration regression; "
            "--base remains as a compatibility alias for the sealed migration playbook"
        ),
    )
    args = parser.parse_args(None if argv is None else list(argv))
    repo = repo_root()
    capsule = repo / "tools" / args.tool
    errors: list[str] = []
    if not capsule.is_dir():
        print(f"validate-capsule: missing {capsule}", file=sys.stderr)
        return 1
    # A retired capsule's directory name is not its id: its data files keep the
    # id its published rows carry, and its build facts are frozen as recorded.
    retired = RETIRED_CAPSULES.get(args.tool)
    tool_id = retired.tool if retired is not None else args.tool

    tool_data = load_json(capsule / "data" / "tool.json", errors)
    claims_data = load_json(capsule / "data" / "claims.json", errors)
    has_migration = args.tool in MIGRATED_TOOLS
    declares_ledger = isinstance(claims_data, dict) and "legacy_ledger" in claims_data
    if isinstance(claims_data, dict) and declares_ledger != has_migration:
        if has_migration:
            errors.append(
                f"{args.tool} is listed as a migrated capsule (MIGRATED_TOOLS in "
                "s3_listing_study.repo.capsule) but data/claims.json declares no legacy_ledger: a "
                "migration stratum is removed only with its whole subject under "
                "the subject-retirement rule, which removes the slug from that "
                "roster in the same reviewed change"
            )
        else:
            errors.append(
                f"{args.tool} is not listed as a migrated capsule (MIGRATED_TOOLS "
                "in s3_listing_study.repo.capsule) but data/claims.json declares a "
                "legacy_ledger: a "
                "capsule that acquires a migration stratum records it in that roster"
            )
    migration_regression = bool(args.migration_base) and has_migration
    if args.migration_base and not has_migration:
        errors.append(
            f"--migration-base {args.migration_base} given for a capsule with no "
            f"migration stratum: {args.tool} is not in MIGRATED_TOOLS, so either it "
            "is born canonical or its stratum was retired with its subject, and "
            "there is no legacy base to regress against"
        )

    actual_root = {entry.name for entry in capsule.iterdir()}
    for name in sorted(REQUIRED_DIRS - actual_root):
        errors.append(f"missing required root directory: {name}/")
    for name in sorted(actual_root - ALLOWED_ROOT):
        errors.append(f"unexpected item at capsule root: {name}")
    for relative in sorted(REQUIRED_FILES | (MIGRATION_FILES if has_migration else set())):
        if not (capsule / relative).is_file():
            errors.append(f"missing required file: {relative}")
    if not has_migration:
        for relative in sorted(MIGRATION_FILES):
            if (capsule / relative).is_file():
                errors.append(f"migration stratum file without a legacy ledger: {relative}")
    for name in sorted(
        {
            "mechanism.md",
            "running.md",
            "run" + ".sh",  # retired legacy adapter, checked only during migration audit
            "normalize.sh",
            "normalize.py",
            "Dockerfile",
        }
        & actual_root
    ):
        errors.append(f"legacy mixed-responsibility root file remains: {name}")
    if (capsule / "docs" / "claims-migration.md").is_file():
        errors.append(
            "legacy docs/claims-migration.md remains; the conservation audit lives in research/"
        )

    build_exists = (capsule / "build").exists()
    build_files = {"Dockerfile", "image.json"}
    if build_exists and not any((capsule / "build" / name).is_file() for name in build_files):
        errors.append("build/ exists without Dockerfile or image.json")
    image_metadata = capsule / "build" / "image.json"
    if retired is not None:
        # The full structural contract -- exact field set, the retired id, the
        # adapter bundle digest over the preserved adapter, the adapter loading
        # and its executable prefix -- but not tool_build_sha256, which hashes
        # the repo-relative paths the capsule had when registered and so cannot
        # match a moved directory; rewriting it would turn the record into a
        # new claim. Missing metadata is an error, not a skip.
        try:
            load_staged_selection(image_metadata, capsule / "adapter", expected_tool=tool_id)
        except BuildSelectionError as exc:
            errors.append(f"build/image.json (retired record): {exc}")
    elif image_metadata.is_file():
        try:
            load_registered_selection(repo, args.tool)
        except BuildSelectionError as exc:
            errors.append(f"build/image.json: {exc}")
    if migration_regression:
        base_has_dockerfile = (
            git(
                repo,
                "cat-file",
                "-e",
                f"{args.migration_base}:tools/{args.tool}/Dockerfile",
            ).returncode
            == 0
        )
        if base_has_dockerfile and not (capsule / "build" / "Dockerfile").is_file():
            errors.append("migration base contains Dockerfile but build/Dockerfile is missing")
        if not base_has_dockerfile and (capsule / "build" / "Dockerfile").is_file():
            errors.append("build/ exists even though the migration-base tool has no Dockerfile")

    check_claim_schema_contract(repo / "schemas" / "claims.schema.json", errors)
    if tool_data is not None:
        validate_schema(tool_data, repo / "schemas" / "tool.schema.json", "tool.json", errors)
    if claims_data is not None:
        validate_schema(claims_data, repo / "schemas" / "claims.schema.json", "claims.json", errors)

    if isinstance(tool_data, dict):
        if tool_data.get("slug") != tool_id:
            errors.append(f"tool.json slug does not match {tool_id!r}")
        for value in tool_data.get("evidence_roots", []):
            if not (capsule / "data" / value).resolve().exists():
                errors.append(f"tool.json evidence root does not exist: {value}")
        tested = tool_data.get("tested", {})
        for field in ("version", "revision", "upstream_base"):
            item = tested.get(field) if isinstance(tested, dict) else None
            reference = provenance_reference(item)
            if (
                reference
                and not reference.startswith("https://")
                and not (capsule / "data" / reference).resolve().exists()
            ):
                errors.append(f"tool.json {field} provenance reference does not exist: {reference}")

    if isinstance(claims_data, dict):
        if claims_data.get("tool") != tool_id:
            errors.append(f"claims.json tool does not match {tool_id!r}")
        claims = claims_data.get("claims", [])
        ids = [claim.get("id") for claim in claims if isinstance(claim, dict)]
        if len(ids) != len(set(ids)):
            errors.append("claim IDs are not unique")
        if not has_migration:
            stray = [
                claim.get("id")
                for claim in claims
                if isinstance(claim, dict) and "legacy_origins" in claim
            ]
            if stray:
                errors.append(f"claims declare legacy_origins without a legacy ledger: {stray}")
        if migration_regression:
            ledger = claims_data.get("legacy_ledger", {})
            expected = ledger.get("expected_origins", []) if isinstance(ledger, dict) else []
            seen = {
                origin
                for claim in claims
                if isinstance(claim, dict)
                for origin in claim.get("legacy_origins", [])
            }
            if set(expected) != seen:
                errors.append(
                    "legacy origin conservation mismatch: "
                    f"missing={sorted(set(expected) - seen)} "
                    f"unexpected={sorted(seen - set(expected))}"
                )
            migration = capsule / "research" / "claims-migration.md"
            if migration.exists():
                parsed: dict[str, set[str]] = {}
                for match in re.finditer(
                    r"^\| ([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*) \| [^|]* \| ([^|]*) \|$",
                    migration.read_text(encoding="utf-8"),
                    re.M,
                ):
                    origin, claim_cell = match.groups()
                    if origin in parsed:
                        errors.append(f"claims-migration.md repeats origin: {origin}")
                    parsed[origin] = set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)*)`", claim_cell))
                if set(parsed) != set(expected):
                    errors.append(
                        "claims-migration.md must contain each declared legacy origin exactly once"
                    )
                known_ids = {claim.get("id") for claim in claims if isinstance(claim, dict)}
                for origin, mapped_ids in parsed.items():
                    unknown = mapped_ids - known_ids
                    if unknown:
                        errors.append(
                            f"claims-migration.md {origin} names unknown claims: {sorted(unknown)}"
                        )
                    expected_ids = {
                        claim.get("id")
                        for claim in claims
                        if isinstance(claim, dict) and origin in claim.get("legacy_origins", [])
                    }
                    if mapped_ids != expected_ids:
                        errors.append(
                            f"claims-migration.md {origin} disagrees with legacy_origins: "
                            f"map={sorted(mapped_ids)} claims={sorted(map(str, expected_ids))}"
                        )
        tested = tool_data.get("tested", {}) if isinstance(tool_data, dict) else {}
        upstream = tool_data.get("upstream", {}) if isinstance(tool_data, dict) else {}
        revision = tested.get("revision", {}).get("value", "") if isinstance(tested, dict) else ""
        for claim in claims:
            if not isinstance(claim, dict):
                continue
            for evidence in claim.get("evidence", []):
                if not isinstance(evidence, dict):
                    continue
                for key in ("receipt", "artifact"):
                    value = evidence.get(key)
                    if value and not (capsule / "data" / value).resolve().exists():
                        errors.append(f"claim {claim.get('id')} has missing {key}: {value}")
                if evidence.get("kind") == "documentation" and evidence.get("path"):
                    value = evidence["path"]
                    if not (capsule / "data" / value).resolve().exists():
                        errors.append(
                            f"claim {claim.get('id')} has missing documentation path: {value}"
                        )
                if evidence.get("kind") == "source" and evidence.get("subject") == "tested-variant":
                    if evidence.get("repository") != tested.get("repository"):
                        errors.append(
                            f"claim {claim.get('id')} tested-variant source repository "
                            "disagrees with tool.json"
                        )
                    if revision and not revision.startswith(evidence.get("commit", "")):
                        errors.append(
                            f"claim {claim.get('id')} source commit disagrees with tested revision"
                        )
                if (
                    evidence.get("kind") == "source"
                    and evidence.get("subject") == "upstream"
                    and evidence.get("repository") != upstream.get("repository")
                ):
                    errors.append(
                        f"claim {claim.get('id')} upstream source repository "
                        "disagrees with tool.json"
                    )

    readme_path = capsule / "README.md"
    if readme_path.exists() and isinstance(tool_data, dict):
        readme = normalize_headings(HTML_COMMENT.sub("", readme_path.read_text(encoding="utf-8")))
        intro = re.split(r"^##\s+", readme, maxsplit=1, flags=re.M)[0]
        upstream_url = tool_data.get("upstream", {}).get("repository", "")
        if not upstream_url or upstream_url not in intro:
            errors.append(
                "README introduction must link the tool.json upstream repository "
                "before the first H2"
            )
        if retired is not None and RETIRED_NOTICE not in intro:
            errors.append(
                f"README introduction of retired capsule {args.tool} must open with the "
                f"retirement notice ({RETIRED_NOTICE!r}) before the first H2"
            )
        check_release_layer(repo, args.tool, readme, errors)
        h2 = set(re.findall(r"^## ([^#\n]+?)\s*$", readme, re.M))
        missing_h2 = REQUIRED_H2 - h2
        if missing_h2:
            errors.append(f"README contract missing H2 sections: {sorted(missing_h2)}")
        provenance_match = re.search(
            r"^## Provenance\s*$\n(?P<body>.*?)(?=^## |\Z)",
            readme,
            re.M | re.S,
        )
        if provenance_match:
            provenance = provenance_match.group("body")
            # "not a run record" is required of every capsule: the page must
            # distinguish what was read from what was executed, whatever its
            # lineage. The other two are migration-era by nature -- "Mixed
            # provenance" exists to flag a firsthand layer sitting on an
            # inherited one, and reconciliation.md is the inherited notes'
            # audit -- so requiring them of a born-canonical capsule would
            # force it to describe a seed it does not have.
            required_provenance = ["not a run record"]
            if has_migration:
                required_provenance += [
                    "Mixed provenance",
                    "research/reconciliation.md",
                    "research/tool-page.md",
                ]
            for required in required_provenance:
                if required not in provenance:
                    errors.append(f"README Provenance section does not name {required}")
        required_navigation = ["data/claims.json", "receipts/"]
        if has_migration:
            required_navigation += sorted(MIGRATION_FILES)
        for required in required_navigation:
            if required not in readme:
                errors.append(f"README navigation does not name {required}")
        for directory in sorted(REQUIRED_DIRS | ({"build"} if build_exists else set())):
            if f"{directory}/" not in readme:
                errors.append(f"README navigation does not name {directory}/")

    forbidden_names = {"claims.md", "tool.md", "catalog.json", "index.html"}
    for path in capsule.rglob("*"):
        if "receipts" in path.relative_to(capsule).parts:
            continue
        if path.is_file() and (path.name in forbidden_names or path.suffix == ".html"):
            errors.append(f"forbidden committed generated view: {path.relative_to(capsule)}")
    for path in (capsule / "data").glob("*"):
        if path.is_file() and path.suffix != ".json":
            errors.append(f"data/ contains non-JSON source: {path.name}")

    if migration_regression:
        check_receipts(repo, capsule, args.tool, args.migration_base, errors)
        check_research_preservation(
            repo,
            capsule,
            args.tool,
            args.migration_base,
            errors,
        )
    check_markdown_links(capsule, errors)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"validate-capsule: {len(errors)} error(s)", file=sys.stderr)
        return 1
    if args.migration_base:
        print(
            f"validate-capsule: {args.tool} current contract and frozen "
            f"migration regression passed against {args.migration_base}"
        )
    else:
        print(f"validate-capsule: {args.tool} current contract passed")
    return 0
