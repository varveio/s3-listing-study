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
from functools import cache
from pathlib import Path
from types import MappingProxyType

# verify.py's refusal ladder: a distinct code per reason a comparison did not
# reach a verdict, never folded into FAIL. Codes 0-8 and 10 are per comparison; 9
# is the group rung, for a ledger group that never reached one.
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
EXIT_FAILED_WORKER = 10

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
        "daft",
        "datachain",
        "disky",
        "minio-mc",
        "obstore",
        "ps3",
        "rclone",
        "s3-fast-list",
        "s4cmd",
        "s3kor",
        "s3p",
        "s5cmd",
        "s7cmd",
        "swath",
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
    tool_slices: frozenset[str]
    """Every ``tool_slice_sha256`` a row of this implementation carries. The
    slice is on every ledger row and every published row, including rows that
    report no version, and it changes with any change to what ran."""


RETIRED_CAPSULES: Mapping[str, RetiredCapsule] = MappingProxyType(
    {
        "swath-java": RetiredCapsule(
            tool="swath",
            release="2026-09-scale-diagnostics",
            # The eleven slices results/2026-09-scale-diagnostics/subjects.json
            # lists for swath; all 163 of its swath rows carry one of them.
            tool_slices=frozenset(
                {
                    "07cef940d84c4fafaf57b5e4997970f41005bdc88e903e157fe867ecac14ab03",
                    "0b7c91c88bff32fb90fe34dc0f4c4985605a85306ff4baee3071bb9dc72df871",
                    "2aede465b57b2e6144fb24ad434d43026f6d91cdd4552e764a05049b5612c966",
                    "52ed7d8880d61d8772b13b8850a61877487fadceb54dc6de0307d0313be0b93e",
                    "602c1037dc1f21e3f3140b73d9e1733b2bf0df3f4b127206bd1258199b8c0af3",
                    "8842dab3c9c8a949325fe903cd8ac7dfb4e3d4442fa2e94d39551e5fc3ff3bc8",
                    "8cebd8bd016e801ccc512c21768eb9f61f3313e67c04f209f82d45da8ee44556",
                    "9c30ed00b33bdaf7c934f5c933b91dfaee414118f9c91d47ff7e0d0aba7a98db",
                    "a2afdc9fc37d85e139d487a31f5f2a3869454e107c8ec354dec8bcdeec0f5a14",
                    "def380d6d128fbca857fea9d8821e1d3b06e1bcbe2802f4612c9b6c0be67618b",
                    "ed124931dedb697b4a88fa85873274c2bc9bedfb46e8d1471fb37a8e894b04b3",
                }
            ),
        ),
    }
)


class LineageError(ValueError):
    """A row of a reused tool id whose tool slice belongs to no known implementation."""


@cache
def registered_tool_slice(tool: str) -> str | None:
    """The tool slice the registered build of ``tool`` computes now, or ``None``.

    Offline and revision-independent: a tool slice covers the capsule's build
    facts and its lines of the toolbox recipe, not the harness revision.
    """
    if tool not in TOOLBOX_TOOLS:
        return None
    from benchmark import build_image  # build_image imports this module

    root = Path(__file__).resolve().parents[3]
    try:
        manifest, _ = build_image.toolbox_manifest(
            build_image.registered_selections(root), root, "0" * 40
        )
    except Exception:  # a tree that cannot compute it vouches for nothing
        return None
    tools = manifest["tools"]
    entry = tools.get(tool) if isinstance(tools, dict) else None
    return str(entry["tool_slice_sha256"]) if isinstance(entry, dict) else None


def implementation(tool: str, tool_slice: str | None) -> str:
    """The capsule directory, ``tools/<dir>/``, whose implementation ran a row.

    A tool id no retired capsule reuses is its own directory. For a reused id
    the row's tool slice decides, positively: a retired capsule's recorded
    slice, or exactly the slice the current registered build computes. Any
    other slice is refused rather than guessed, so a build nobody recorded, of
    either implementation, cannot pass as current. Rows of an earlier build of
    the current implementation are therefore refused too; admitting them needs
    an explicit, reviewed lineage record, not a looser rule here.
    """
    reusing = [(name, record) for name, record in RETIRED_CAPSULES.items() if record.tool == tool]
    if not reusing:
        return f"tools/{tool}/"
    for name, record in reusing:
        if tool_slice in record.tool_slices:
            return f"tools/{name}/"
    if tool_slice is not None and tool_slice == registered_tool_slice(tool):
        return f"tools/{tool}/"
    raise LineageError(
        f"{tool} tool slice {str(tool_slice)[:12]} is neither a recorded slice of the retired "
        f"implementation at tools/{reusing[0][0]}/ nor the current registered build's"
    )


def row_implementation(
    tool: str, tool_slice: str | None, case_id: str, case_inputs: str | None
) -> str:
    """:func:`implementation`, after checking the row agrees with its own identity.

    A ledger row stores the canonical document its case id was hashed from
    (``case_inputs``), and that document names the tool slice. Where it does, the
    row's slice column must be the one in it and the case id must be its hash,
    or the row is refused before anything dispatches on it. This catches honest
    mismatches (a row copied between ledgers, a column rewritten by a migration);
    it is not a defence against a ledger edited by hand (``identity.md``).
    """
    from benchmark.identity import CASE_HASH_V2  # identity imports this module

    try:
        document = json.loads(case_inputs) if case_inputs else None
    except json.JSONDecodeError:
        document = None
    if isinstance(document, dict) and "tool_slice_sha256" in document:
        digest = hashlib.sha256(CASE_HASH_V2 + str(case_inputs).encode()).hexdigest()[:12]
        if document["tool_slice_sha256"] != tool_slice or case_id != f"{tool}.{digest}":
            raise LineageError(
                f"{case_id}: the row's tool slice or case id disagrees with the case inputs "
                "it was hashed from"
            )
    return implementation(tool, tool_slice)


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
