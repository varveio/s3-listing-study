"""Shared benchmark conventions: tool roster, verifier exits, and hashing.

The byte-framed TAB listing contract lives in :mod:`benchmark.runtime.contract`
and the capsule normalizers. This module holds the smaller set of values shared
by benchmark controller, worker, verifier, and report code.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType

# verify.py's refusal ladder: a distinct code per reason a comparison did not
# reach a verdict, never folded into FAIL. Codes 0-8 are per comparison; 9 is the
# group rung, for a ledger group that never reached one.
EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_DRIFT = 2
EXIT_AMBIGUOUS_LEAVES = 3
EXIT_MISSING_MARKER = 4
EXIT_BINDING_MISMATCH = 5
EXIT_NORMALIZE_FAILED = 6
EXIT_FAILED_SUBJECT = 7
EXIT_MALFORMED_INPUT = 8
EXIT_INCOMPLETE_GROUP = 9

VERDICT_EXIT_CODES = {"PASS": EXIT_PASS, "DRIFT": EXIT_DRIFT, "FAIL": EXIT_FAIL}

# The identity fields an image set records per tool, and the whole of what the
# controller accepts. `image-metadata.json` inside the image carries one more —
# `executable`, which the worker needs to exec a subject and the controller has
# no business reading — so an image set is this projection of that document.
TOOL_IMAGE_FIELDS = frozenset(
    {
        "tool_version",
        "tool_build_sha256",
        "tool_artifact_kind",
        "tool_artifact_locator",
        "tool_artifact_sha256",
        "recipe_sha256",
        "build_inputs_sha256",
        "adapter_bundle_sha256",
        "subject_workdir",
        "tool_slice_sha256",
        "platform_sha256",
    }
)

TOOLBOX_TOOLS = frozenset(
    {
        "aws-cli",
        "minio-mc",
        "ps3",
        "rclone",
        "s3-fast-list",
        "s4cmd",
        "s3kor",
        "s3p",
        "s5cmd",
        "s7cmd",
    }
)


@dataclass(frozen=True)
class RetiredCapsule:
    """A capsule directory kept as the record of an implementation the study no longer runs.

    The directory is not a subject: it is in no roster, builds into no toolbox,
    and is excluded from the worker image. Its data files keep the id its
    published rows carry (``tool``), which is why the directory name and the id
    differ, and why every reader that equates the two consults this table.
    """

    tool: str
    """The tool id its data files and its published rows carry."""
    release: str
    """The release whose rows this capsule is the record behind."""
    retired_at: str
    """ISO-8601 instant the implementation left the roster. A ledger row of
    ``tool`` recorded before it is this lineage or cannot be told apart from it:
    seven of the release's rows carry no reported version, so neither version
    nor anything else on the row separates the two implementations."""


RETIRED_CAPSULES: Mapping[str, RetiredCapsule] = MappingProxyType(
    {
        "swath-java": RetiredCapsule(
            tool="swath",
            release="2026-09-scale-diagnostics",
            retired_at="2026-12-16T00:00:00+00:00",
        ),
    }
)


def retired_lineage(tool: str, recorded_at: str | None) -> tuple[str, RetiredCapsule] | None:
    """The retired capsule a row of ``tool`` recorded at ``recorded_at`` may belong to.

    ``None`` means the row is the current lineage's. A row with no readable,
    zone-qualified timestamp is treated as retired, since nothing then places it
    after the cutover.
    """
    for directory, retired in RETIRED_CAPSULES.items():
        if retired.tool != tool:
            continue
        try:
            when = datetime.fromisoformat(recorded_at) if recorded_at else None
        except ValueError:
            when = None
        if when is None or when.tzinfo is None or when < datetime.fromisoformat(retired.retired_at):
            return directory, retired
    return None


# The authenticated stratum's credential travels as ONE Batch secretVariable
# holding the KEY=VALUE payload documented in
# infra/terraform/modules/gcp/s3-listing-study/aws-credentials.tf: one secret,
# one grant, one rotation, and an optional session token that a per-variable
# mapping would have to model as a separate secret. The controller names the
# secret version; the worker parses the payload and never records its values.
CREDENTIAL_ENV_VAR = "S3_STUDY_AWS_CREDENTIAL"
AWS_CREDENTIAL_ENV_KEYS = frozenset(
    {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"}
)
AWS_CREDENTIAL_REQUIRED_ENV_KEYS = frozenset({"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"})


def canonical_json(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
