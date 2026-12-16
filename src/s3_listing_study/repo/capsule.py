"""Validate one function-grouped runnable-tool capsule.

The living contract this enforces is defined in
``docs/operating/tool-structure.md``; the frozen migration regression
(``--migration-base``) proves the capsule restructure lost nothing.

Reached as ``s3-listing-study validate-capsule``.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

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

# The one release a tool page must currently point at. A capsule page's status
# is a fact about the study as a whole, not about the tool, so it is declared
# once here and every page is required to carry the same block rather than each
# page inventing its own wording. Bump this and the block below together when a
# new release supersedes this one; the validator will then name every page that
# still points at the old release.
CURRENT_RELEASE = "2026-09-scale-diagnostics"

# The required status block, verbatim except for the one line each page fills in
# with its own outcome. The previous contract required a single stale sentence
# ("no benchmark comparison has been run"), which was true when it was written,
# stayed in eleven pages after it stopped being true, and had no way to say what
# a reader should read instead. A block is required in its place: what the
# current release is, that its ceiling forbids reading it as a benchmark, where
# to find it, and one line of this tool's own outcome in it.
STATUS_BLOCK = re.compile(
    r"^> \*\*Study status \(" + re.escape(CURRENT_RELEASE) + r"\)\.\*\* "
    r"This tool's standing in the current release:\n"
    r"^> .+\n"
    r"^> The release is diagnostic: no attempt in it carries "
    r"`purpose = measurement`, so\n"
    r"^> nothing here is a calibrated benchmark or a ranking\. Report and data:\n"
    r"^> \[`results/" + re.escape(CURRENT_RELEASE) + r"/REPORT\.md`\]"
    r"\(\.\./\.\./results/" + re.escape(CURRENT_RELEASE) + r"/REPORT\.md\)\.$",
    re.M,
)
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
        readme = readme_path.read_text(encoding="utf-8")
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
        if not STATUS_BLOCK.search(intro):
            errors.append(
                "README introduction must carry the required study-status block for "
                f"{CURRENT_RELEASE} (see capsule.STATUS_BLOCK) before the first H2"
            )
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
