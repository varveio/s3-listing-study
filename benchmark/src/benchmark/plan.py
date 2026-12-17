"""Read one bucket's benchmark plan: ``benchmark/plans/examples/<bucket>.yaml``.

A plan says what to run against one bucket and on what box. It is deliberately
*not* the smoke registry: ``data/registry.toml`` holds bucket facts for the
verification lineage — region, key count, reference-manifest binding — and
nothing in the attempt path reads it. A benchmark bucket needs a plan, not a
registration, so a plan is self-contained.

**A plan is intent; a campaign is an execution.** One campaign runs many plans
with its image set frozen, which is why a plan carries no campaign ID and no
image digest. Receipts group under the campaign that produced them.

**A tool that names no mode runs once**, at the mode ``benchmark/plans/tools.yaml``
records for it, on the plan's own allocation. That is what most tools want and
it says nothing a plan needs to restate, so the name alone declares it — and a
tool that only re-allocates keeps the default mode rather than having to write
its cases out to say so.

**A plan has two shapes: a layer and a row.** A *row* — one entry in a tool's
``cases`` — states what one case **is**: ``mode``, the stratum, the allocation.
A *layer* — ``defaults``, or a tool's own body — states what every case under it
inherits: the stratum and allocation again, plus the schedule, and never
``mode``. Both draw on one flat vocabulary, so a tool body is ``defaults`` plus
``cases``.

**A plan states intent; it does not name identity.** A case's ``case_id`` is a
hash over inputs a plan does not hold — the tool and platform slices of the
image set a launch froze — so it is minted at submit
(``benchmark/docs/identity.md``). What a row renders here is a *label*: the
axes it varies, for a reviewer reading ``resolve-plan`` and for refusing two
rows that resolve to one case.

**Cases are an ordered union.** Each entry is either one literal row or an
explicit product generator with an optional atomic zip factor. Generators
expand to ordinary rows before inheritance. Rows may be ragged: a row states
what differs and inherits the rest. IDs are still derived from the *union* of
the keys a tool's expanded rows state, so a row that omitted one renders the
value it inherited and one tool's IDs keep one shape.

**The box and the process are different questions.** ``vcpus``/``memory_gb``
buy a machine; ``container_memory_gb`` is a cgroup ceiling on top of it, via
``docker run --memory``, and is the only figure here a running program is known
to feel — Batch documents its per-task ``memoryMib`` as a scheduling input and
says nothing about enforcing it.
Sweeping the ceiling therefore holds the machine, its cores and its neighbours
still, and reaches sizes no machine type sells. A managed runtime is additionally
told what share of that it may use as heap, because a JVM and V8 both default to
a fraction of what they can see; that share lives in
``benchmark/plans/tools.yaml`` rather than in a plan, since it configures only the registered
tools with a managed runtime and every plan would otherwise restate a figure most cases ignore. The
capsule turns the share into whatever variable its runtime reads.

**A row may also say what its attempts are for.** ``purpose`` demotes a case out
of comparisons — a canary proving a signing path executes is a real job whose
duration means nothing — and ``statistic: rate`` says the failures are the
result rather than a hole. Both default from the capsule: a mode's declared
``purpose_ceiling`` is the most a plan may claim it is, and a plan may demote
below it but never promote above.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import yaml

from benchmark import calibration
from benchmark import replay as replay_contract

if TYPE_CHECKING:
    # Not imported at runtime: most callers of this module never touch a
    # capsule at all, and the adapter loader pulls in the runtime contract.
    from benchmark.runtime.command_adapter import LoadedCommandAdapter

# Bumped only when a file written for an older reader would be misread by this
# one. Unknown versions are refused rather than best-effort parsed. One number
# for the whole `benchmark/plans/` set, since the reader loads all three files together.
#
# 2: `matrix` became `cases`, a list of rows; the allocation stopped nesting
# under `resources`. Product/zip later extended `cases` into an ordered union,
# without a bump because an older v2 reader fails closed on the unknown
# `product` key rather than misreading the generator as a row. A v1 plan is
# refused rather than reinterpreted.
SPEC_VERSION = 2
# Replay's first draft used spec 2 names whose meanings were incomplete (the
# image URI doubled as fixture identity and allocation was inferred). A replay
# document is therefore accepted only at v3; ordinary S3 plans and the shared
# tables remain honest v2 documents rather than receiving a cosmetic bump.
REPLAY_SPEC_VERSION = replay_contract.REPLAY_SPEC_VERSION

TOP_LEVEL = (
    "spec_version",
    "bucket",
    "region",
    "auth_role",
    "replay",
    "defaults",
    "tools",
    "exclude",
    "calibration_record",
)

# What a box is, in the terms a plan states it: shape, not product name. The
# machine type is resolved from the pair through benchmark/plans/instances.yaml, so a plan
# never names a provider's catalogue and a new generation is one edit there.
BOX_FIELDS = ("vcpus", "memory_gb")

# What the process gets, which is not the same question. A real cgroup ceiling
# via `docker run --memory`, so it is the only figure here a running program is
# known to feel; Batch documents its per-task memoryMib as a scheduling input
# and says nothing about enforcing it. Absent means unconstrained — the
# container sees the whole box. Unlike a heap share, this means something to
# every tool.
PROCESS_FIELDS = ("container_memory_gb",)

# What the replay backend gets, when a plan has one. Prefixed rather than nested
# so a row states them the way it states every other allocation -- a flat scalar
# per key, resolving through the same three layers -- while still reading, at a
# glance, as belonging to the server and not to the subject. `vcpus` and
# `replay_vcpus` in one row are two allocations on one box, and the prefix is
# what keeps that legible.
#
# These are row fields, not plan-level ones, because the server's shape is part
# of what a case measures against: the same subject arm against a two-core server
# and against an eight-core one are two different measurements, and a schema that
# could not tell them apart would file both into one case. The invariants that do
# NOT vary per case -- which fixture, which bucket, which serving mode, which
# injected profile -- live in the plan's `replay` block instead.
#
# Reader-pool width and HTTP admission are deliberately separate fields. The
# pilot changed both together, which made a CPU rung impossible to interpret:
# one number controlled stored-reader reuse while another controlled how many
# requests could enter the server. Both are case identity and neither is derived
# from a subject's requested concurrency.
REPLAY_INTEGER_FIELDS = replay_contract.REPLAY_INTEGER_FIELDS
REPLAY_BOOLEAN_FIELDS = replay_contract.REPLAY_BOOLEAN_FIELDS
REPLAY_FIELDS = replay_contract.REPLAY_FIELDS
REPLAY_OPTIONAL_INTEGER_FIELDS = replay_contract.REPLAY_OPTIONAL_INTEGER_FIELDS
REPLAY_OPTIONAL_BOOLEAN_FIELDS = replay_contract.REPLAY_OPTIONAL_BOOLEAN_FIELDS
REPLAY_OPTIONAL_ALLOCATION_FIELDS = replay_contract.REPLAY_OPTIONAL_ALLOCATION_FIELDS
ReplayBackend = replay_contract.ReplayBackend
ReplayPlan = replay_contract.ReplayPlan
ReplayConfig = replay_contract.ReplayConfig

# Required once resolved: a case that did not say how much memory it wanted
# cannot be compared against one that did. The container ceiling is the
# exception, because "no ceiling" is a real and different answer.
REQUIRED_RESOURCE_FIELDS = BOX_FIELDS

RESOURCE_FIELDS = (*BOX_FIELDS, *PROCESS_FIELDS)

# Scheduling, not allocation. Settable on a layer, never in a row — varying reps
# does not make a different case, and a timeout is in the fingerprint but not the
# ID, so two rows differing only there would file non-comparable runs into one
# directory.
SCHEDULE_FIELDS = ("reps", "timeout_s")

# Whether the request is signed is a fact about the subject, not a plan's
# preference: several tools have no unsigned path and some can only
# list anonymously, so each capsule declares what it can issue and the plan
# supplies the role to sign *with* when signing is required. A role is an
# identity — a signing case runs as the service account that may read the
# credential (infra/.../aws-credentials.tf) — so `auth_role` names one rather
# than setting a flag.
#
# A capsule that can do both lists unsigned unless a row asks otherwise: signing
# adds a signature to every one of ~1,000 requests, which is a different
# measurement, and the cheaper one is the better default.

# What a row may state: what one case *is*. `mode` first so it leads every
# derived ID; the rest follow in this order, so an ID is a function of the key
# set and not of the order someone typed them in.
#
# `concurrency` and `segments` are the reserved axes a row may set (see
# `benchmark/docs/capsule-contract.md` "Configuration is opaque, and its key
# names are not"); `heap_percent` is the harness's own methodology share and no
# row states it. An axis is not resource allocation and not a layer default: a
# capsule declares the knob per mode, so the row that names the mode is where
# a value for it belongs. Resolution refuses one for a capsule that declares no
# such axis, and folds it into `Case.config` rather than into argv directly.
#
# `purpose` and `statistic` are what an attempt is *for* and how it is read.
# They are row fields rather than layer defaults because a canary or a rate case
# is one row's claim about one case, and a whole plan demoted by inheritance is
# a plan nobody meant to write.
ROW_FIELDS = (
    "mode",
    "purpose",
    "statistic",
    "signed",
    "concurrency",
    "segments",
    *RESOURCE_FIELDS,
    *REPLAY_FIELDS,
    *REPLAY_OPTIONAL_ALLOCATION_FIELDS,
)

# The row axes resolution lifts into the config blob; `mode` travels separately
# and `heap_percent` is the harness's, so this is ROW_FIELDS ∩ RESERVED_AXES
# spelled once.
ROW_AXES = ("concurrency", "segments")

# The escape hatch for a capsule-declared key the study reserves no row field
# for -- a knob only one subject has and no axis describes. A flat mapping,
# folded into the blob before the capsule's own refusal runs, so a typo or an
# undeclared key still fails there. A key that has a row field of its own is
# refused: one way to say each thing.
ROW_CONFIG = "config"

# Whether the case's result is a timing or a rate over its repeats. `rate` is
# for a subject that succeeds, hangs or panics — s3kor's listing path — where
# the failures are the finding, so `retry` leaves them alone.
STATISTICS = ("timing", "rate")

# What a layer may state: what every case under it inherits. No `mode` — each
# tool has its own mode vocabulary, so nothing above a row has one to state.
# `signed` is here as well as in a row, for a roster swept as one stratum.
LAYER_FIELDS = (
    "signed",
    *RESOURCE_FIELDS,
    *SCHEDULE_FIELDS,
    *REPLAY_FIELDS,
    *REPLAY_OPTIONAL_ALLOCATION_FIELDS,
)

TOOL_FIELDS = ("cases", *LAYER_FIELDS)

HEX64_RE = re.compile(r"[0-9a-f]{64}")

# Anchored with ``\Z`` and applied with ``fullmatch``: ``$`` also matches before
# a trailing newline, and a label is printed and grepped.
CASE_LABEL_RE = re.compile(r"\A[a-z0-9][a-z0-9,._-]{0,254}\Z")
TOOL_RE = re.compile(r"\A[a-z0-9][a-z0-9-]{0,40}\Z")


class PlanError(Exception):
    """A plan is unreadable, malformed, or does not carry what was asked."""


class CalibrationRefused(PlanError):
    """A plan claiming ``calibrated`` that its calibration record does not admit."""


@dataclass(frozen=True)
class Resources:
    """The box a case asks for, and what the process on it may use."""

    vcpus: int
    memory_gb: int
    # Resolved from the pair above, never stated by a plan. Carried because it is
    # what Batch is actually told, so a receipt can cite the box rather than the
    # request that implied it.
    machine_type: str
    # None means no ceiling: the container sees the whole box.
    container_memory_gb: int | None

    @property
    def visible_memory_gb(self) -> int:
        """What a program running here can actually use."""
        return self.container_memory_gb or self.memory_gb

    @property
    def memory_mib(self) -> int:
        return self.memory_gb * 1024

    @property
    def cpu_milli(self) -> int:
        return self.vcpus * 1000

    @property
    def docker_options(self) -> tuple[str, ...]:
        """`docker run` flags, for Batch's container `options` and the local path.

        ``--memory-swap`` is pinned to ``--memory`` deliberately: left alone,
        Docker permits swap up to twice the limit, so a run that "fits in 2 GB"
        might have fitted in 2 GB of RAM plus 2 GB of disk.
        """
        if self.container_memory_gb is None:
            return ()
        return (
            f"--memory={self.container_memory_gb}g",
            f"--memory-swap={self.container_memory_gb}g",
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            **{field: getattr(self, field) for field in RESOURCE_FIELDS},
            "machine_type": self.machine_type,
        }


@dataclass(frozen=True)
class Case:
    """One resolved row of a tool's ``cases`` — the unit a campaign submits."""

    tool: str
    label: str
    """What this row varies, rendered for a reader. Not the case's identity —
    that is a hash over inputs only a launch holds; see the module docstring."""
    mode: str
    purpose: str
    """What the attempts are for, and therefore whether they may be compared."""
    statistic: str
    auth_role: str | None
    """The role this case signs with, or None when it lists unsigned."""
    resources: Resources
    reps: int
    timeout_s: int
    heap_percent: int
    """The share of the visible ceiling a managed runtime may take. Carried
    because the ledger records it on every row; the capsule renders it."""
    # The values this case was rendered into an ID from, in ID order: the union
    # of the keys the tool's rows state, so a row that omitted one carries the
    # value it inherited. Kept so a reader can group by a key without re-parsing
    # the ID. ``None`` is the container ceiling nobody set.
    axes: tuple[tuple[str, str | int | None], ...]
    # The capsule's own knobs -- the harness reads none of these, only forwards
    # them. Produced by the capsule's ``effective_config(mode, ...)`` at
    # resolution: the row's ``mode``, any reserved axis it stated
    # (``concurrency``, ``segments``) and whatever its ``config`` mapping
    # carried, plus every
    # declared default the capsule fills in when a row leaves an axis silent.
    # Key-sorted, matching what is hashed.
    config: tuple[tuple[str, object], ...]
    replay: ReplayConfig | None = None
    """The sidecar's shape, when this plan measures against a replay server.

    ``None`` for a plan that lists a real bucket, which is every plan that
    predates the replay backend — hence the default, so a case built without one
    still means what it always meant. Carried beside ``resources`` rather than
    inside it because they are two allocations on one box, and a reader comparing
    cases needs to see which of the two a row moved."""


@dataclass(frozen=True)
class Exclusion:
    """A tool deliberately not run against this bucket, and why."""

    tool: str
    reason: str


@dataclass(frozen=True)
class LateRegistration:
    """A tool registered after these plans were written, which they do not run.

    Held outside every plan, in ``benchmark/plans/late-registrations.yaml``,
    because the alternative is an ``exclude`` line added to each plan that
    predates the tool, and a plan that has data stays as it ran
    (``docs/methodology.md``, the 2026-12-16 addenda change). It names its
    plans one by one, each by path and by the SHA-256 of its bytes: a plan it
    does not name, or names at other bytes, must still run or exclude the tool.
    """

    tool: str
    reason: str
    plans: tuple[tuple[str, str], ...]
    """(repo-relative path, plan_sha256) pairs, as written in the table."""
    resolved: Mapping[Path, tuple[str, str]]
    """The same pairs keyed by the resolved file, for matching a loaded plan."""


LATE_REGISTRATIONS = "late-registrations.yaml"


@dataclass(frozen=True)
class Plan:
    """One bucket's plan, plus the bytes it was read from."""

    path: Path
    digest: str
    bucket: str
    region: str
    cases: tuple[Case, ...]
    exclusions: tuple[Exclusion, ...]
    replay: ReplayPlan | None
    """The backend every case here is measured against, when it is not a real
    bucket. ``None`` for a plan that lists S3 directly."""
    # The capsules this plan resolved against. Carried because a launch expands
    # each row's declared prerequisites (:func:`expand_requirements`) from the
    # same loaded capsule the case was resolved with, rather than reloading one
    # that may have moved since.
    adapters: Mapping[str, LoadedCommandAdapter]

    @classmethod
    def load(
        cls,
        path: Path,
        *,
        default_modes: Mapping[str, str] | None = None,
        default_exclusions: Sequence[Exclusion] | None = None,
        instances: Mapping[tuple[int, int], str] | None = None,
        heap: HeapConfig | None = None,
        adapters: Mapping[str, LoadedCommandAdapter] | None = None,
    ) -> Plan:
        """Read a plan; tables default to files under ``benchmark/plans/``.

        ``adapters`` is each rostered tool's loaded ``command.py`` -- signing
        capability and config surface both come from it. Defaults to loading
        the real capsules under ``tools/``; a caller with no bucket to run
        against a real tree supplies fixtures instead.
        """
        return _load(path, default_modes, default_exclusions, instances, heap, adapters)

    def tools(self) -> list[str]:
        """Every tool with at least one case, in plan order."""
        seen: dict[str, None] = {}
        for case in self.cases:
            seen.setdefault(case.tool, None)
        return list(seen)

    def declared(self) -> set[str]:
        """Every tool the plan has an opinion about — run or excluded."""
        return {case.tool for case in self.cases} | {e.tool for e in self.exclusions}

    def cases_for(self, tool: str) -> tuple[Case, ...]:
        return tuple(case for case in self.cases if case.tool == tool)


def bench_dir() -> Path:
    """The declarative plan directory inside the benchmark boundary.

    The package lives at ``benchmark/src/benchmark/``; the plans it reads sit
    beside that source root at ``benchmark/plans/``, so this climbs out of
    ``src/`` rather than looking inside the package.
    """
    return Path(__file__).resolve().parents[2] / "plans"


def buckets_dir() -> Path:
    """``benchmark/plans/examples`` at the repo root: the example whole-bucket plans."""
    return bench_dir() / "examples"


def publication_dir() -> Path:
    """``benchmark/publication``: one release spec per public release."""
    return bench_dir().parent / "publication"


@dataclass(frozen=True)
class FrozenRelease:
    """A release reproduced only at its tag, and the plans it binds."""

    release: str
    tag: str
    plans: Mapping[str, str | None]
    """Repo-relative plan path -> the ``plan_sha256`` the published rows cite for
    it (``None`` where no published row cites one). Taken from the committed
    rows, not the checkout's plan files, so editing a plan file cannot redefine
    what is frozen."""


@cache
def frozen_releases() -> Mapping[str, FrozenRelease]:
    """Every release spec under ``benchmark/publication`` that declares ``frozen_at_tag``.

    Read once per process: the specs and the bound plans are committed files a
    run does not change, and a plan load should not re-parse them.
    """
    repo = bench_dir().parents[1]
    frozen: dict[str, FrozenRelease] = {}
    for spec_path in sorted(publication_dir().glob("*.yaml")):
        try:
            spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            raise PlanError(f"release spec {spec_path} is not readable YAML: {exc}") from None
        if not isinstance(spec, dict) or not spec.get("frozen_at_tag"):
            continue
        release = str(spec.get("release_id"))
        plans: dict[str, str | None] = {
            str(value): None for value in (spec.get("plans") or {}).values()
        }
        published = repo / "results" / release / "attempts.jsonl"
        if published.is_file():
            for line in published.read_text(encoding="utf-8").splitlines():
                source = json.loads(line).get("source") or {} if line.strip() else {}
                if source.get("plan_path") and source.get("plan_sha256"):
                    plans[str(source["plan_path"])] = str(source["plan_sha256"])
        frozen[release] = FrozenRelease(release, str(spec["frozen_at_tag"]), plans)
    return MappingProxyType(frozen)


RELEASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def is_canonical_release_id(value: object) -> bool:
    """One path component, so the directory it names is itself.

    ``./<id>`` or ``a/../<id>`` would name a frozen release's directory under
    another spelling and slip past a freeze looked up by id. Shared by export,
    reseal and render, for a spec's id and a manifest's alike.
    """
    return isinstance(value, str) and RELEASE_ID.fullmatch(value) is not None and ".." not in value


class FrozenWriteError(ValueError):
    """A write whose destination lands inside a frozen release."""


def frozen_destination(paths: Iterable[Path]) -> tuple[Path, FrozenRelease] | None:
    """The first write destination that lands inside a frozen release, if any.

    A convenience against ordinary mistakes, not the protection of record (that
    is the tracked tree, its checksum seal and the release tag;
    ``publishing.md``). A path counts if any component of it as written, or of
    it resolved, is named for a frozen release, or if it resolves to a frozen
    release's resolved root or below it. Resolution follows symlinks; hard
    links are invisible to it.
    """
    frozen = frozen_releases()
    repo = bench_dir().parents[1]
    roots = {(repo / "results" / release).resolve(): record for release, record in frozen.items()}
    for path in paths:
        resolved = path.resolve()
        for part in (*path.parts, *resolved.parts):
            if part in frozen:
                return path, frozen[part]
        for root, record in roots.items():
            if resolved == root or root in resolved.parents:
                return path, record
    return None


def refuse_frozen_writes(paths: Iterable[Path], action: str) -> None:
    """Raise :class:`FrozenWriteError` if any destination lands inside a frozen release."""
    hit = frozen_destination(paths)
    if hit is not None:
        path, record = hit
        raise FrozenWriteError(
            f"{path} resolves inside the frozen release {record.release} (tag {record.tag}); "
            f"{action} it from a checkout of that tag"
        )


@dataclass(frozen=True)
class FrozenBinding:
    """A plan a frozen release is bound to, and where that release is reproduced."""

    release: str
    tag: str
    plan_path: str


def frozen_binding(path: Path, raw: bytes | None = None) -> FrozenBinding | None:
    """The frozen release this plan is bound to, matched by path or by bytes.

    A release spec that declares ``frozen_at_tag`` is reproduced only at that
    tag. Every plan its ``plans:`` names keeps its bytes, because the release's
    rows carry ``plan_sha256`` over them, and is refused here rather than
    resolved against capsules that may no longer be the ones it ran with. A copy
    elsewhere is caught by its digest; a plan whose bytes differ is a new plan.
    """
    repo = bench_dir().parents[1]
    digest = hashlib.sha256(path.read_bytes() if raw is None else raw).hexdigest()
    resolved = path.resolve()
    for frozen in frozen_releases().values():
        for plan_path, plan_digest in sorted(frozen.plans.items()):
            if plan_digest == digest or (repo / plan_path).resolve() == resolved:
                return FrozenBinding(frozen.release, frozen.tag, plan_path)
    return None


def default_path(bucket: str) -> Path:
    return buckets_dir() / f"{bucket}.yaml"


@dataclass(frozen=True)
class HeapConfig:
    """The share of the visible ceiling a managed runtime may use as heap.

    Not part of a plan: most tools have no heap to size, so a
    per-bucket setting would be a knob most cases ignore and every plan restates.
    The share travels to the capsule, which owns the translation into whatever
    variable its runtime reads (`capsule-contract.md` § *The ceiling, and the
    share of it*).
    """

    percent: int


def load_heap_config(path: Path) -> HeapConfig:
    """Read the ``heap`` table of ``benchmark/plans/tools.yaml``."""
    doc = _tool_defaults_document(path)
    heap = doc.get("heap")
    if heap is None:
        return HeapConfig(percent=100)
    if not isinstance(heap, dict):
        raise PlanError(f"'heap' in {path} is not a mapping")
    _reject_unknown(heap, ("percent",), "'heap'", path)

    percent = _positive_int(heap.get("percent"), "percent", "heap", path)
    if percent > 100:
        raise PlanError(f"'heap' percent in {path} is {percent}, which is over 100")
    return HeapConfig(percent=percent)


def load_instances(path: Path) -> dict[tuple[int, int], str]:
    """Read ``benchmark/plans/instances.yaml`` — which box a (vcpus, memory_gb) pair is."""
    _, doc = _read_yaml_mapping(path, "instance catalogue")
    _reject_unknown(doc, ("spec_version", "instances"), "instance catalogue", path)
    _require_spec_version(doc, "instance catalogue", path)
    entries = doc.get("instances")
    if not isinstance(entries, list) or not entries:
        raise PlanError(f"instance catalogue {path} lists no instances")
    catalogue: dict[tuple[int, int], str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise PlanError(f"instance catalogue {path} has a non-mapping entry: {entry!r}")
        _reject_unknown(entry, ("vcpus", "memory_gb", "machine_type"), "instance", path)
        shape = (
            _positive_int(entry.get("vcpus"), "vcpus", "instance", path),
            _positive_int(entry.get("memory_gb"), "memory_gb", "instance", path),
        )
        # A shape listed twice would resolve to whichever came last, so two
        # campaigns could name the same box and get different machines.
        if shape in catalogue:
            raise PlanError(
                f"instance catalogue {path} lists {shape[0]} vCPU / {shape[1]} GB twice"
            )
        catalogue[shape] = _string(entry, "machine_type", "instance", path)
    return catalogue


def _tool_defaults_document(path: Path) -> dict[str, Any]:
    """Validate ``benchmark/plans/tools.yaml`` as a whole, whichever table a caller wants.

    Both readers of this file go through here so neither can be the one that
    skips the version check. ``load_heap_config`` runs on every plan while
    ``load_default_modes`` runs only when some tool wants its default mode, so
    validating in the callers left the common path unguarded: a tools.yaml
    written for a future reader was accepted, and its heap table applied, as
    long as the plan being resolved happened to name every mode itself.
    """
    _, doc = _read_yaml_mapping(path, "tool defaults")
    _reject_unknown(
        doc,
        ("spec_version", "default_modes", "heap", "exclude"),
        "tool defaults",
        path,
    )
    _require_spec_version(doc, "tool defaults", path)
    return doc


def load_default_modes(path: Path) -> dict[str, str]:
    """Read ``benchmark/plans/tools.yaml`` — the mode an empty tool runs."""
    doc = _tool_defaults_document(path)
    table = _table(doc, "default_modes", "default_modes", path)
    if not table:
        raise PlanError(f"tool defaults {path} names no tools")
    return {tool: _string(table, tool, "default_modes", path) for tool in table}


def load_default_exclusions(path: Path) -> tuple[Exclusion, ...]:
    """Read tools intentionally absent from every current benchmark plan."""
    return _exclusions(_tool_defaults_document(path), path, where="tool defaults")


LATE_REGISTRATION_REASON = (
    "registered after these plans were written; it enters each rung that has run "
    "through an addendum"
)
"""The reason :func:`late_registration_inventory`'s entry carries unless a registrant edits it."""

HEX64 = re.compile(r"[0-9a-f]{64}")


def load_late_registrations(
    path: Path | None = None, *, root: Path | None = None
) -> tuple[LateRegistration, ...]:
    """Read ``benchmark/plans/late-registrations.yaml``: tools and the plans that predate them.

    Each listed plan is a canonical repo-relative path to a regular file beneath
    ``root`` (the repository by default), reached without a symlink, and the
    SHA-256 of its exact bytes. A plan whose bytes no longer match is refused
    here, for the whole table, rather than when that plan is next checked: an
    exempt plan is one that predates the tool, and a changed one no longer is.
    An absent file is an empty table: it can only make the roster check stricter.
    """
    base = (bench_dir().parents[1] if root is None else root).resolve()
    path = bench_dir() / LATE_REGISTRATIONS if path is None else path
    if not path.exists():
        return ()
    _, doc = _read_yaml_mapping(path, "late registrations", unique_keys=True)
    _reject_unknown(doc, ("spec_version", "late_registrations"), "late registrations", path)
    _require_spec_version(doc, "late registrations", path)
    raw = doc.get("late_registrations")
    if not isinstance(raw, list):
        raise PlanError(f"'late_registrations' in {path} is not a list")
    entries: dict[str, LateRegistration] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            raise PlanError(f"'late_registrations' in {path} has a non-mapping entry: {entry!r}")
        _reject_unknown(entry, ("tool", "reason", "plans"), "'late_registrations' entry", path)
        tool = _string(entry, "tool", "late_registrations", path)
        # One entry per tool, so the plans a tool predates are read in one place.
        if tool in entries:
            raise PlanError(f"'late_registrations' in {path} lists {tool} twice")
        plans = entry.get("plans")
        if not isinstance(plans, list) or not plans:
            raise PlanError(f"'late_registrations' {tool} in {path} names no plans")
        resolved: dict[Path, tuple[str, str]] = {}
        for item in plans:
            plan, digest = _late_plan(item, tool, path)
            canonical = base / plan
            target = canonical.resolve()
            # A symlinked file or directory would let a listed path stand for
            # another plan, inside benchmark/plans/ or outside it.
            if target != canonical:
                raise PlanError(
                    f"'late_registrations' {tool} in {path} names {plan}, which resolves "
                    f"through a symlink to {target}"
                )
            if not target.is_file():
                raise PlanError(
                    f"'late_registrations' {tool} in {path} names {plan}, which does not exist"
                )
            if target in resolved:
                raise PlanError(f"'late_registrations' {tool} in {path} names {plan} twice")
            _require_late_digest(
                tool, plan, digest, hashlib.sha256(target.read_bytes()).hexdigest()
            )
            resolved[target] = (plan, digest)
        entries[tool] = LateRegistration(
            tool=tool,
            reason=_string(entry, "reason", "late_registrations", path),
            plans=tuple(resolved.values()),
            resolved=MappingProxyType(resolved),
        )
    return tuple(entries.values())


def _late_plan(item: object, tool: str, path: Path) -> tuple[str, str]:
    if not isinstance(item, dict):
        raise PlanError(
            f"'late_registrations' {tool} in {path}: {item!r} is not a "
            "{path, plan_sha256} mapping"
        )
    _reject_unknown(item, ("path", "plan_sha256"), f"'late_registrations' {tool} plan", path)
    plan = item.get("path")
    if (
        not isinstance(plan, str)
        or not plan.startswith("benchmark/plans/")
        or Path(plan).as_posix() != plan
        or ".." in Path(plan).parts
    ):
        raise PlanError(
            f"'late_registrations' {tool} in {path}: {plan!r} is not a canonical "
            "repo-relative path under benchmark/plans/"
        )
    digest = item.get("plan_sha256")
    if not isinstance(digest, str) or HEX64.fullmatch(digest) is None:
        raise PlanError(
            f"'late_registrations' {tool} in {path}: {plan} has no plan_sha256 of 64 "
            f"lowercase hex digits ({digest!r})"
        )
    return plan, digest


def _require_late_digest(tool: str, plan: str, expected: str, actual: str) -> None:
    if actual != expected:
        raise PlanError(
            f"{LATE_REGISTRATIONS} exempts {plan} from {tool} at plan_sha256 {expected}, "
            f"but its bytes hash to {actual} — a plan that predates a tool keeps its bytes; "
            "a changed plan must run or exclude the tool itself"
        )


def late_registrations_for(
    plan: Plan, table: Sequence[LateRegistration]
) -> tuple[LateRegistration, ...]:
    """The entries that name this plan's file, each checked against the bytes it was loaded from."""
    resolved = plan.path.resolve()
    applicable = []
    for entry in table:
        listed = entry.resolved.get(resolved)
        if listed is not None:
            _require_late_digest(entry.tool, listed[0], listed[1], plan.digest)
            applicable.append(entry)
    return tuple(applicable)


def late_registration_inventory(
    tool: str, *, root: Path | None = None
) -> tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str], ...]]:
    """The plans an entry for ``tool`` lists: every plan that loads here and does not state it.

    Returns ``(path, plan_sha256)`` pairs, and ``(path, reason)`` for each file
    that does not load for a reason other than a frozen release or its
    calibration record (a measurement plan registered before that record is
    committed; its roster was fixed when it was registered). The shared
    exclusions are left out of the load because the one exception to them (the
    repeatability canary's s4cmd row) is still a plan that predates the tool. A
    plan that runs or excludes ``tool`` -- an addendum written for it -- is not
    listed.
    """
    base = (bench_dir().parents[1] if root is None else root).resolve()
    shared = {"tools.yaml", "instances.yaml", LATE_REGISTRATIONS}
    # A plan's rules file, a campaign's terms file and the Spot rates sit beside plans and
    # are not plans. A file with such a name that does load as a plan is still listed.
    companions = (".rules.yaml", ".terms.yaml", "spot-rates.yaml")
    listed: list[tuple[str, str]] = []
    skipped: list[tuple[str, str]] = []
    for path in sorted((base / "benchmark/plans").rglob("*.yaml")):
        relative = path.relative_to(base).as_posix()
        if path.name in shared or path.is_symlink():
            continue
        try:
            loaded = Plan.load(path, default_exclusions=())
        except PlanError as exc:
            calibration_wait = isinstance(exc, CalibrationRefused)
            if (
                frozen_binding(path) is None
                and not calibration_wait
                and not path.name.endswith(companions)
            ):
                skipped.append((relative, str(exc)))
            continue
        if tool not in loaded.declared():
            listed.append((relative, loaded.digest))
    return tuple(listed), tuple(skipped)


def render_late_registration(tool: str, plans: Sequence[tuple[str, str]]) -> str:
    """One ``late_registrations`` list item, indented to sit under the key."""
    lines = [f"  - tool: {tool}", f"    reason: {LATE_REGISTRATION_REASON}", "    plans:"]
    for plan, digest in plans:
        lines += [f"      - path: {plan}", f"        plan_sha256: {digest}"]
    return "\n".join(lines) + "\n"


class _UniqueKeyLoader(yaml.SafeLoader):
    """``yaml.safe_load``, except that a key repeated in one mapping is an error.

    PyYAML keeps the last of two equal keys, so a repeated field would hide the
    value a reader of the file sees first.
    """


def _unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    seen: set[object] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, f"repeated key {key!r}", key_node.start_mark
            )
        seen.add(key)
    return loader.construct_mapping(node, deep=True)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def _read_yaml_mapping(
    path: Path, what: str, *, unique_keys: bool = False
) -> tuple[bytes, dict[str, Any]]:
    """The bytes and the mapping they parse to — bytes so a caller can cite them."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise PlanError(f"{what} not readable: {path} ({exc.strerror})") from None
    try:
        text = raw.decode("utf-8")
        doc = yaml.load(text, Loader=_UniqueKeyLoader) if unique_keys else yaml.safe_load(text)
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise PlanError(f"{what} is not valid YAML: {path}: {exc}") from None
    if not isinstance(doc, dict):
        raise PlanError(f"{what} {path} is not a mapping")
    return raw, doc


def _require_spec_version(doc: Mapping[str, Any], what: str, path: Path) -> None:
    if doc.get("spec_version") != SPEC_VERSION:
        raise PlanError(
            f"{what} {path} has spec_version {doc.get('spec_version')!r}, "
            f"this reader supports {SPEC_VERSION}"
        )


def _load(
    path: Path,
    default_modes: Mapping[str, str] | None,
    default_exclusions: Sequence[Exclusion] | None,
    instances: Mapping[tuple[int, int], str] | None,
    heap: HeapConfig | None,
    adapters: Mapping[str, LoadedCommandAdapter] | None,
) -> Plan:
    raw, doc = _read_yaml_mapping(path, "plan")
    frozen = frozen_binding(path, raw)
    if frozen is not None:
        raise PlanError(
            f"plan {path} is bound to the published release {frozen.release} (as "
            f"{frozen.plan_path}), which is frozen at tag {frozen.tag}: its rows cite these "
            "bytes, and the capsules and harness that resolved them are the ones at that "
            f"tag, not at this commit. Reproduce it from a checkout of {frozen.tag}; to run "
            "its intent against today's capsules, write a new plan"
        )

    _reject_unknown(doc, TOP_LEVEL, "plan", path)
    if doc.get("spec_version") not in {SPEC_VERSION, REPLAY_SPEC_VERSION}:
        raise PlanError(
            f"plan {path} has spec_version {doc.get('spec_version')!r}, this reader supports "
            f"{SPEC_VERSION} (S3) and {REPLAY_SPEC_VERSION} (replay)"
        )
    if doc.get("spec_version") == REPLAY_SPEC_VERSION and "replay" not in doc:
        raise PlanError(
            f"plan {path} uses replay-only spec_version {REPLAY_SPEC_VERSION} without "
            "a replay backend"
        )

    bucket = _string(doc, "bucket", "plan", path)
    # The filename is the bucket's name, so a plan that disagrees with its own
    # path would be found by one name and cite another.
    if path.suffix in (".yaml", ".yml") and path.stem != bucket:
        raise PlanError(f"plan {path} declares bucket {bucket!r} but is named {path.stem!r}")

    # The plan-level sweep this schema does not have: one default row and a list
    # of them coincide at one entry and diverge silently at the second.
    if isinstance(doc.get("defaults"), list):
        raise PlanError(
            f"'defaults' in {path} is a list — defaults is one row of inherited "
            "values, not a sweep; give each tool the cases it should run"
        )
    defaults = _table(doc, "defaults", "defaults", path)
    _reject_mode(defaults, "[defaults]", path)
    _reject_unknown(defaults, LAYER_FIELDS, "[defaults]", path)
    base_resources = _resources(defaults, "defaults", path, complete=True)
    replay_backend = _replay_backend(doc, path)
    # Sized in defaults when there is a backend at all, so every row resolves a
    # server without each one restating it; a row still overrides to sweep it.
    base_replay = _replay_shape(defaults, "defaults", path, complete=replay_backend is not None)
    if replay_backend is None and base_replay:
        raise PlanError(
            f"'[defaults]' in {path} sizes a replay server "
            f"({', '.join(sorted(base_replay))}) but the plan declares no [replay] block"
        )
    base_schedule = _schedule(defaults, "defaults", path, complete=True)
    base_signed = _signed(defaults, "defaults", path, complete=True)

    region = _string(doc, "region", "plan", path)
    # Resolved next to the plan rather than passed down from the caller, so a
    # plan read from anywhere still means the same thing.
    modes = default_modes if default_modes is not None else _sibling_default_modes(doc, path)
    catalogue = instances if instances is not None else load_instances(_sibling(path, "instances"))
    heap_config = heap if heap is not None else load_heap_config(_sibling(path, "tools"))
    shared_exclusions = (
        tuple(default_exclusions)
        if default_exclusions is not None
        else load_default_exclusions(_sibling(path, "tools"))
    )
    resolved_adapters = adapters if adapters is not None else load_adapters(doc, path)
    auth_role = _auth_role(doc, path)

    plan = Plan(
        path=path,
        digest=hashlib.sha256(raw).hexdigest(),
        bucket=bucket,
        region=region,
        cases=_cases(
            doc,
            {**base_resources, **base_replay, **base_signed},
            base_schedule,
            modes,
            _Context(
                bucket=bucket,
                region=region,
                instances=catalogue,
                heap=heap_config,
                adapters=resolved_adapters,
                auth_role=auth_role,
                replay=replay_backend,
                path=path,
            ),
        ),
        exclusions=(*shared_exclusions, *_exclusions(doc, path)),
        replay=replay_backend,
        adapters=resolved_adapters,
    )
    _reject_overlap(plan, path)
    # A calibrated case names the committed record that calibrated it.
    refusal = calibration.refusal(
        plan.cases,
        doc.get("calibration_record"),
        root=calibration.REPOSITORY_ROOT,
        plan_path=path,
    )
    if refusal is not None:
        raise CalibrationRefused(refusal)
    return plan


def _reject_unknown(
    table: Mapping[str, Any], allowed: Sequence[str], where: str, path: Path
) -> None:
    unknown = sorted(set(table) - set(allowed))
    if unknown:
        raise PlanError(
            f"{where} in {path} carries unknown key(s) "
            f"{', '.join(repr(k) for k in unknown)} ({'|'.join(allowed)})"
        )


def _table(doc: Mapping[str, Any], key: str, where: str, path: Path) -> dict[str, Any]:
    value = doc.get(key)
    if value is None:
        raise PlanError(f"plan {path} has no '{where}' mapping")
    if not isinstance(value, dict):
        raise PlanError(f"'{where}' in {path} is not a mapping")
    return value


def _string(table: Mapping[str, Any], key: str, where: str, path: Path) -> str:
    value = table.get(key)
    if value is None:
        raise PlanError(f"'{where}' in {path} has no '{key}'")
    if not isinstance(value, str) or not value.strip():
        raise PlanError(f"'{where}' '{key}' in {path} is not a non-empty string")
    return value


def _positive_int(value: object, key: str, where: str, path: Path) -> int:
    # ``isinstance(True, int)`` is True, and YAML turns a bare ``yes`` into a
    # bool: without this a typo becomes memory_mib=1.
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise PlanError(f"'{where}' '{key}' in {path} is not a positive integer: {value!r}")
    return value


def _resources(
    table: Mapping[str, Any], where: str, path: Path, *, complete: bool
) -> dict[str, Any]:
    """The resource keys ``table`` states, flat. ``complete`` demands all of them.

    Not nested under ``resources``, so a layer and a row draw on one vocabulary
    and the cascade stays a per-key merge over scalars.
    """
    if complete:
        missing = sorted(set(REQUIRED_RESOURCE_FIELDS) - set(table))
        if missing:
            raise PlanError(
                f"'{where}' in {path} is missing {', '.join(missing)} "
                "(defaults must be complete so every case resolves)"
            )
    return {
        field: _positive_int(table[field], field, where, path)
        for field in RESOURCE_FIELDS
        if field in table
    }


REPLAY_BLOCK_FIELDS = replay_contract.REPLAY_BLOCK_FIELDS


def _replay_backend(doc: Mapping[str, Any], path: Path) -> ReplayPlan | None:
    """The plan's ``replay`` block, or ``None`` for a plan that lists a real bucket."""
    if "replay" not in doc:
        return None
    if doc.get("spec_version") != REPLAY_SPEC_VERSION:
        raise PlanError(
            f"plan {path} uses a replay backend under spec_version {doc.get('spec_version')!r}; "
            f"replay requires {REPLAY_SPEC_VERSION} so the incomplete v2 fields cannot be misread"
        )
    block = _table(doc, "replay", "replay", path)
    try:
        backend = replay_contract.parse_plan(block)
    except replay_contract.ReplayError as exc:
        raise PlanError(f"'[replay]' in {path}: {exc}") from exc
    refusal = replay_contract.unqualified_image_refusal(
        backend.backend, path, bench_dir() / "campaigns"
    )
    if refusal is not None:
        raise PlanError(f"'[replay]' in {path}: {refusal}")
    return backend


def _replay_shape(
    table: Mapping[str, Any], where: str, path: Path, *, complete: bool
) -> dict[str, Any]:
    """The ``replay_*`` keys ``table`` states, flat, like :func:`_resources`."""
    optional_defaults = {"replay_prefetch_max_windows": 96}
    if complete:
        missing = sorted(set(REPLAY_FIELDS) - set(table) - set(optional_defaults))
        if missing:
            raise PlanError(
                f"'{where}' in {path} is missing {', '.join(missing)} — a plan with a "
                "replay backend sizes it in defaults, so every case resolves one"
            )
    resolved: dict[str, Any] = {}
    if complete:
        resolved.update(optional_defaults)
    for field in (*REPLAY_INTEGER_FIELDS, *REPLAY_OPTIONAL_INTEGER_FIELDS):
        if field not in table:
            continue
        resolved[field] = _positive_int(table[field], field, where, path)
    for field in ("replay_prefetch", *REPLAY_OPTIONAL_BOOLEAN_FIELDS):
        if field not in table:
            continue
        value = table[field]
        if not isinstance(value, bool):
            raise PlanError(f"'{where}' '{field}' in {path} is not a boolean: {value!r}")
        resolved[field] = value
    return resolved


def _reject_mode(table: Mapping[str, Any], where: str, path: Path) -> None:
    """``mode`` belongs to a row, and only to a row.

    Said apart from the unknown-key list, which would read as "no such thing"
    when the answer is "one level down".
    """
    if "mode" in table:
        raise PlanError(
            f"{where} in {path} states a mode — a mode belongs to a case row, not "
            "to what rows inherit; state it per row, or record the tool's usual "
            "mode in benchmark/plans/tools.yaml"
        )


def _auth_role(doc: Mapping[str, Any], path: Path) -> str | None:
    """The role a case signs with when its subject cannot list anonymously."""
    value = doc.get("auth_role")
    if value is None:
        return None
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise PlanError(f"'auth_role' in {path} is not a non-empty whitespace-free name: {value!r}")
    return value


def capsules_dir() -> Path:
    """``tools/`` at the repo root, where every capsule's ``command.py`` lives."""
    return Path(__file__).resolve().parents[3] / "tools"


def capsule_path(tool: str) -> Path:
    """Imported lazily throughout: the adapter loader pulls in the runtime
    contract, and most callers of this module never touch a capsule at all.
    """
    from benchmark.adapters import adapter_dir_for

    return adapter_dir_for(tool, str(capsules_dir())) / "command.py"


def load_capsule(tool: str) -> LoadedCommandAdapter:
    """One tool's loaded ``command.py``, by name.

    Reached from outside plan resolution when a settled preparation has to be
    validated against the capsule that declared the artifact — the capsule owns
    what its own bytes must look like, and no controller-side copy of that
    knowledge would stay in step.
    """
    from benchmark.runtime.command_adapter import load_command_adapter

    path = capsule_path(tool)
    try:
        return load_command_adapter(path, expected_tool=tool)
    except Exception as exc:
        raise PlanError(f"{tool}: {exc}") from exc


def load_adapters(doc: Mapping[str, Any], path: Path) -> dict[str, LoadedCommandAdapter]:
    """Load each rostered tool's ``command.py``: its declared request strata and
    config surface both come from here, so a case resolves signing and its
    ``config`` blob against the one loaded capsule rather than two.
    """
    tools = doc.get("tools")
    names = sorted(tools) if isinstance(tools, Mapping) else []
    loaded: dict[str, LoadedCommandAdapter] = {}
    for tool in names:
        if not capsule_path(str(tool)).is_file():
            continue
        try:
            loaded[str(tool)] = load_capsule(str(tool))
        except PlanError as exc:  # a capsule that will not load is a plan error
            raise PlanError(f"'tools.{tool}' in {path}: {exc}") from exc
    return loaded


def expand_requirements(case: Case, adapter: LoadedCommandAdapter) -> tuple[Case, ...]:
    """The chain one row comes to: its prerequisites in order, then the row itself.

    The capsule declares the chain and the plan says nothing, so the whole shape
    is readable before anything is submitted — which is what keeps this a bounded
    expansion rather than a graph discovered at run time
    (`architecture.md` § *Dependencies*).

    A prerequisite takes the config the capsule says its own mode takes, plus
    the consumer's value for any axis the prerequisite mode *itself declares*.
    Axes the prerequisite does not declare never flow, which is what collapses a
    sweep over a measurement-only axis to one preparation (`identity.md` § *Two
    identities, two questions*) — s3-fast-list's bootstrap `list` declares
    neither `concurrency` nor `segments`, so a sweep of either names one
    listing; a sweep over an axis a prerequisite does declare correctly builds
    one preparation per value. Everything the harness acts on — the box, the
    role, the deadline — it does inherit: those are recorded on a preparation's
    row and stay out of its hash.

    A mode's inline setup exec is not expanded here: it is not a case, it runs
    inside the consuming attempt, and resolution has already compiled it.
    """
    from benchmark.runtime.command_adapter import shared_axis_values

    links: list[Case] = []
    consumer = dict(case.config)
    for step in adapter.requires.get(case.mode, ()):
        mode = step.mode
        manifest = adapter.modes[mode]
        if not manifest.permits_purpose("preparation"):
            raise PlanError(
                f"{case.tool}: mode {case.mode!r} requires {mode!r}, whose capsule caps it at "
                f"{manifest.purpose_ceiling!r} — a prerequisite runs as a preparation"
            )
        try:
            config = adapter.effective_config(mode, shared_axis_values(manifest, consumer))
        except Exception as exc:
            raise PlanError(f"{case.tool}: prerequisite {mode!r} of {case.mode!r}: {exc}") from exc
        _compile_prerequisite(case, adapter, mode, config)
        axes: tuple[tuple[str, str | int | None], ...] = (("mode", mode),)
        links.append(
            replace(
                case,
                mode=mode,
                purpose="preparation",
                statistic=STATISTICS[0],
                # One preparation serves every repeat of the row that needs it.
                reps=1,
                label=case_label(axes),
                axes=axes,
                config=tuple(config.items()),
            )
        )
    return (*links, case)


def _compile_offline(
    adapter: LoadedCommandAdapter,
    case: Case,
    mode: str,
    config: Mapping[str, object],
) -> None:
    """Compile one of a row's other modes here, so what it cannot state fails at load.

    ``config`` arrives already merged — the capsule's own values plus the
    consumer's for any axis this mode declares — so what compiles here is exactly
    what a worker would be handed. A knob still left unset is a refusal on an
    allocated VM unless it is one here. The staging paths are placeholders: what
    the engine will pass, not what it will pass *here*.
    """
    from benchmark.runtime.command_adapter import CommandRequest

    adapter.compile(
        CommandRequest(
            mode=mode,
            bucket="placeholder-bucket",
            region="placeholder-region",
            tool=case.tool,
            signed=case.auth_role is not None,
            config=config,
            sink_dir="/sink",
            artifact_path="/staged/placeholder",
            visible_memory_gb=float(case.resources.visible_memory_gb),
            heap_percent=case.heap_percent,
        )
    )


def _compile_prerequisite(
    case: Case, adapter: LoadedCommandAdapter, mode: str, config: Mapping[str, object]
) -> None:
    """Build the prerequisite's argv offline, so a chain it cannot state fails at load."""
    try:
        _compile_offline(adapter, case, mode, config)
    except Exception as exc:
        raise PlanError(
            f"{case.tool}: mode {case.mode!r} requires {mode!r}, which its capsule cannot "
            f"build: {exc}"
        ) from exc


def _compile_inline(case: Case, adapter: LoadedCommandAdapter, path: Path) -> None:
    """Build the row's inline setup exec offline, for the reason a chain link is built.

    The inline exec never becomes a case of its own, so nothing else would compile
    it before an allocated VM did — and a hinted row whose split cannot be built
    is a plan error, not a measurement that dies in its own container.
    """
    from benchmark.runtime.command_adapter import shared_axis_values

    mode = adapter.modes[case.mode].inline
    if not mode:
        return
    try:
        config = adapter.effective_config(
            mode, shared_axis_values(adapter.modes[mode], dict(case.config))
        )
        _compile_offline(adapter, case, mode, config)
    except Exception as exc:
        raise PlanError(
            f"'tools.{case.tool}' in {path}: mode {case.mode!r} runs {mode!r} as inline setup, "
            f"which its capsule cannot build: {exc}"
        ) from exc


def _signed(table: Mapping[str, Any], where: str, path: Path, *, complete: bool) -> dict[str, bool]:
    """The signing override ``table`` states, if any.

    Not required anywhere: a capsule that can issue only one stratum decides for
    itself, and one that can do both lists unsigned unless asked. An override is
    refused later against the capsule's declared capability.
    """
    del complete
    value = table.get("signed")
    if value is None:
        return {}
    if not isinstance(value, bool):
        raise PlanError(f"'{where}' 'signed' in {path} is not true or false: {value!r}")
    return {"signed": value}


def _schedule(
    table: Mapping[str, Any], where: str, path: Path, *, complete: bool
) -> dict[str, int]:
    resolved: dict[str, int] = {}
    for field in SCHEDULE_FIELDS:
        if field not in table:
            if complete:
                raise PlanError(f"'{where}' in {path} has no '{field}'")
            continue
        resolved[field] = _positive_int(table[field], field, where, path)
    return resolved


def _wants_a_default_row(body: object) -> bool:
    """A tool that stated no cases — ``aws-cli:``, or one that only re-allocates.

    It gets one empty row, which inherits everything including the mode. A body
    that is neither absent nor a mapping falls through to the tool reader, which
    says what is wrong with it, rather than being replaced with a default case.
    """
    return body is None or (isinstance(body, dict) and "cases" not in body)


def _needs_default_modes(body: object) -> bool:
    """Whether resolving this tool will have to consult ``benchmark/plans/tools.yaml``.

    True for a tool that stated no cases, and for one whose rows do not all name
    a mode — a row may omit it and take the tool's usual one.
    """
    if _wants_a_default_row(body):
        return True
    rows = body["cases"] if isinstance(body, dict) else None
    if not isinstance(rows, list):
        return False
    for row in rows:
        if not isinstance(row, dict):
            return True
        if "product" not in row:
            if "mode" not in row:
                return True
            continue
        product = row.get("product")
        if not isinstance(product, dict):
            return True
        if "mode" in product:
            continue
        zipped = product.get("zip")
        if not isinstance(zipped, list) or not zipped:
            return True
        if not all(isinstance(choice, dict) and "mode" in choice for choice in zipped):
            return True
    return False


def _sibling(path: Path, name: str) -> Path:
    """A shared table one level above the plan's own directory.

    A draft reviewed from outside the tree falls back to the repository's own
    ``benchmark/plans/``, since ``resolve-plan --path`` is for reading a plan before it is
    moved into place and would otherwise fail on a table its author never wrote.
    Neither present keeps the message pointing at where the plan expected one.
    """
    beside = path.resolve().parents[1] / f"{name}.yaml"
    if beside.exists():
        return beside
    fallback = bench_dir() / f"{name}.yaml"
    return fallback if fallback.exists() else beside


def _sibling_default_modes(doc: Mapping[str, Any], path: Path) -> Mapping[str, str]:
    """``benchmark/plans/tools.yaml`` beside the plan's directory — read only if needed."""
    tools = doc.get("tools")
    if not isinstance(tools, dict) or not any(_needs_default_modes(b) for b in tools.values()):
        return {}
    return load_default_modes(_sibling(path, "tools"))


@dataclass(frozen=True)
class _Context:
    """What every case needs to know but no case states: the target and the boxes."""

    bucket: str
    region: str
    instances: Mapping[tuple[int, int], str]
    heap: HeapConfig
    adapters: Mapping[str, LoadedCommandAdapter]
    auth_role: str | None
    replay: ReplayPlan | None
    path: Path


def _cases(
    doc: Mapping[str, Any],
    base_resources: Mapping[str, Any],
    base_schedule: Mapping[str, int],
    default_modes: Mapping[str, str],
    context: _Context,
) -> tuple[Case, ...]:
    path = context.path
    declared = _table(doc, "tools", "tools", path)
    if not declared:
        raise PlanError(f"plan {path} runs no tools")
    tools: dict[str, Any] = {}
    for tool, body in declared.items():
        if not TOOL_RE.fullmatch(tool):
            raise PlanError(f"plan {path} has a malformed tool name: {tool!r}")
        # One empty row: everything inherited, including the mode. Anything the
        # tool *did* say (a ceiling, a timeout) survives beside it.
        stated = body if isinstance(body, dict) else {}
        tools[tool] = {**stated, "cases": [{}]} if _wants_a_default_row(body) else body
    cases: list[Case] = []
    for tool in tools:
        cases.extend(
            _tool_cases(tool, tools[tool], base_resources, base_schedule, default_modes, context)
        )
    return tuple(cases)


def _tool_cases(
    tool: str,
    body: Any,
    base_resources: Mapping[str, Any],
    base_schedule: Mapping[str, int],
    default_modes: Mapping[str, str],
    context: _Context,
) -> list[Case]:
    path = context.path
    where = f"tools.{tool}"
    table = _table({tool: body}, tool, where, path)
    _reject_mode(table, f"'{where}'", path)
    _reject_unknown(table, TOOL_FIELDS, f"'{where}'", path)

    # Cascade is shallow and per-key, over a flat table of scalars: there is no
    # nesting for a deep-merge surprise to hide in.
    settings = {
        **base_resources,
        **_resources(table, where, path, complete=False),
        **_replay_shape(table, where, path, complete=False),
        **_signed(table, where, path, complete=False),
    }
    schedule = {**base_schedule, **_schedule(table, where, path, complete=False)}

    rows = _case_rows(table, where, path)
    # The union of the keys the rows state, not each row's own: otherwise a row
    # omitting a ceiling its sibling stated would give one tool IDs of two
    # shapes. `mode` is always in it, or a bare tool would render an empty ID.
    rendered = tuple(f for f in ROW_FIELDS if f == "mode" or any(f in row for row in rows))
    # A row varying only a capsule knob is still a different case, so every key
    # any row's `config` states is rendered too — sorted, since a mapping's order
    # is the author's typing and an ID is not.
    config_keys = sorted({key for row in rows for key in row.get(ROW_CONFIG, {})})

    cases: list[Case] = []
    for row in rows:
        resolved = {**settings, **row, "mode": _row_mode(row, tool, where, default_modes, path)}
        row_config: Mapping[str, str | int] = row.get(ROW_CONFIG, {})
        chosen = (
            *((field, resolved.get(field)) for field in rendered),
            *((key, row_config.get(key)) for key in config_keys),
        )
        cases.append(_case(tool, resolved, chosen, schedule, context))
    return cases


def _row_mode(
    row: Mapping[str, Any], tool: str, where: str, default_modes: Mapping[str, str], path: Path
) -> str:
    """The mode a row states, or the one ``benchmark/plans/tools.yaml`` records for the tool.

    A row may omit it: that is how ``aws-cli:`` declares itself, and how a sweep
    over allocation alone stays one line per case.
    """
    stated = row.get("mode")
    if isinstance(stated, str):
        return stated
    mode = default_modes.get(tool)
    if mode is None:
        known = "|".join(sorted(default_modes)) or "none"
        raise PlanError(
            f"'{where}' in {path} states no mode, and {tool} has no default in "
            f"benchmark/plans/tools.yaml ({known}) — name the mode in the row, or record "
            "the tool's usual one there"
        )
    return mode


def _case_rows(table: Mapping[str, Any], where: str, path: Path) -> list[dict[str, Any]]:
    """Expand one tool's ordered union into rows that inherit unstated keys."""
    raw = table.get("cases")
    if raw is None:
        raise PlanError(f"'{where}' in {path} has no 'cases'")
    if not isinstance(raw, list) or not raw:
        raise PlanError(f"'{where}.cases' in {path} is not a non-empty list")

    rows: list[dict[str, Any]] = []
    for index, entry in enumerate(raw):
        label = f"{where}.cases[{index}]"
        if not isinstance(entry, dict):
            raise PlanError(f"'{label}' in {path} is not a mapping")
        if "product" in entry:
            rows.extend(_product_rows(entry, label, path))
            continue
        rows.append(_literal_row(entry, label, path))
    return rows


def _literal_row(entry: Mapping[str, Any], label: str, path: Path) -> dict[str, Any]:
    """Validate one literal row; generators feed their expanded rows here too."""
    # Named before the unknown-key list, which would read as "no such thing"
    # when the answer is "one level up".
    scheduling = sorted(set(entry) & set(SCHEDULE_FIELDS))
    if scheduling:
        raise PlanError(
            f"'{label}' in {path} states {', '.join(scheduling)} — that is "
            "scheduling, not what a case is; set it on the tool or in defaults"
        )
    _reject_unknown(entry, (*ROW_FIELDS, ROW_CONFIG), f"'{label}'", path)
    return {
        key: _config_map(value, label, path)
        if key == ROW_CONFIG
        else _row_field_value(key, value, label, path)
        for key, value in entry.items()
    }


def _config_map(value: Any, label: str, path: Path) -> dict[str, str | int]:
    """A row's ``config`` — the capsule-declared keys no row field names.

    Flat and scalar, because these keys are hashed into the case's blob and
    rendered into its label exactly as a row field is. Whether the capsule
    actually declares each key is its own question, asked by
    ``effective_config`` at resolution.
    """
    if not isinstance(value, dict) or not value:
        raise PlanError(f"'{label}' 'config' in {path} is not a non-empty mapping")
    resolved: dict[str, str | int] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not key:
            raise PlanError(f"'{label}' 'config' in {path} has a key that is not a name: {key!r}")
        if key in ROW_FIELDS:
            raise PlanError(
                f"'{label}' 'config' in {path} states {key!r}, which a row states directly — "
                "state it on the row, not in 'config'"
            )
        if isinstance(item, bool) or not isinstance(item, int | str) or item == "":
            raise PlanError(
                f"'{label}' 'config.{key}' in {path} is not a non-empty string or integer: {item!r}"
            )
        resolved[key] = item
    return resolved


def _row_field_value(key: str, value: Any, label: str, path: Path) -> str | int:
    """Validate one scalar row-field value wherever its author stated it."""
    if key == "mode":
        if not isinstance(value, str) or not value.strip():
            raise PlanError(f"'{label}' 'mode' in {path} is not a non-empty string")
        return value
    if key == "statistic":
        if value not in STATISTICS:
            raise PlanError(f"'{label}' 'statistic' in {path} is not one of {'|'.join(STATISTICS)}")
        return str(value)
    if key == "purpose":
        # Which purposes exist is the capsule contract's vocabulary; whether
        # *this* mode may claim one is checked against its manifest in `_case`.
        from benchmark.runtime.command_adapter import PURPOSES

        if value not in PURPOSES:
            raise PlanError(f"'{label}' 'purpose' in {path} is not one of {'|'.join(PURPOSES)}")
        return str(value)
    if key == "signed":
        return _signed({key: value}, label, path, complete=False)[key]
    if key in ("replay_prefetch", *REPLAY_OPTIONAL_BOOLEAN_FIELDS):
        if not isinstance(value, bool):
            raise PlanError(f"'{label}' '{key}' in {path} is not a boolean: {value!r}")
        return value
    return _positive_int(value, key, label, path)


def _product_rows(entry: Mapping[str, Any], label: str, path: Path) -> list[dict[str, Any]]:
    """Expand an explicit product whose optional zip choices stay indivisible."""
    scheduling = sorted(set(entry) & set(SCHEDULE_FIELDS))
    if scheduling:
        raise PlanError(
            f"'{label}' in {path} states {', '.join(scheduling)} — that is "
            "scheduling, not what a case is; set it on the tool or in defaults"
        )
    if set(entry) != {"product"}:
        extras = sorted(set(entry) - {"product"})
        raise PlanError(
            f"'{label}' in {path} is a product generator with extra key(s) "
            f"{', '.join(repr(key) for key in extras)}; a generator entry contains only 'product'"
        )

    raw_product = entry["product"]
    if not isinstance(raw_product, dict):
        raise PlanError(f"'{label}.product' in {path} is not a mapping")
    scheduling = sorted(set(raw_product) & set(SCHEDULE_FIELDS))
    if scheduling:
        raise PlanError(
            f"'{label}.product' in {path} states {', '.join(scheduling)} — that is "
            "scheduling, not what a case is; set it on the tool or in defaults"
        )
    _reject_unknown(raw_product, (*ROW_FIELDS, "zip"), f"'{label}.product'", path)
    if not raw_product:
        raise PlanError(f"'{label}.product' in {path} is empty")

    independent: dict[str, list[str | int]] = {}
    for field in ROW_FIELDS:
        if field not in raw_product:
            continue
        values = raw_product[field]
        if not isinstance(values, list):
            raise PlanError(f"'{label}.product.{field}' in {path} is not a list")
        if not values:
            raise PlanError(f"'{label}.product.{field}' in {path} is empty")
        independent[field] = [
            _row_field_value(field, value, f"{label}.product.{field}[{index}]", path)
            for index, value in enumerate(values)
        ]

    zipped = _zip_choices(raw_product.get("zip"), label, path) if "zip" in raw_product else []
    zipped_fields = set(zipped[0]) if zipped else set()
    overlap = [field for field in ROW_FIELDS if field in independent and field in zipped_fields]
    if overlap:
        raise PlanError(
            f"'{label}.product' in {path} states {', '.join(overlap)} both as an "
            "independent axis and inside zip"
        )
    if not independent and not zipped:
        raise PlanError(f"'{label}.product' in {path} has no axes or zip choices")

    # Correlated choices are the outermost factor. Independent axes follow in
    # canonical row-field order, with the rightmost advancing fastest. The
    # result therefore never depends on YAML mapping order.
    factors: list[list[dict[str, str | int]]] = []
    if zipped:
        factors.append(zipped)
    factors.extend([{field: value} for value in values] for field, values in independent.items())

    rows: list[dict[str, Any]] = []
    for choices in itertools.product(*factors):
        row: dict[str, Any] = {}
        for choice in choices:
            row.update(choice)
        rows.append(_literal_row(row, f"{label}.product expansion", path))
    return rows


def _zip_choices(value: Any, label: str, path: Path) -> list[dict[str, str | int]]:
    """Validate atomic correlated rows used as one product factor."""
    where = f"{label}.product.zip"
    if not isinstance(value, list):
        raise PlanError(f"'{where}' in {path} is not a list")
    if not value:
        raise PlanError(f"'{where}' in {path} is empty")

    choices: list[dict[str, str | int]] = []
    expected_fields: set[str] | None = None
    seen: set[tuple[tuple[str, str | int], ...]] = set()
    for index, raw_choice in enumerate(value):
        choice_label = f"{where}[{index}]"
        if not isinstance(raw_choice, dict):
            raise PlanError(f"'{choice_label}' in {path} is not a mapping")
        scheduling = sorted(set(raw_choice) & set(SCHEDULE_FIELDS))
        if scheduling:
            raise PlanError(
                f"'{choice_label}' in {path} states {', '.join(scheduling)} — that is "
                "scheduling, not what a case is; set it on the tool or in defaults"
            )
        _reject_unknown(raw_choice, ROW_FIELDS, f"'{choice_label}'", path)
        fields = set(raw_choice)
        if len(fields) < 2:
            raise PlanError(f"'{choice_label}' in {path} must state at least two row fields")
        if expected_fields is None:
            expected_fields = fields
        elif fields != expected_fields:
            raise PlanError(
                f"'{choice_label}' in {path} has fields that differ from the first zip choice"
            )
        choice = {
            field: _row_field_value(field, raw_choice[field], choice_label, path)
            for field in ROW_FIELDS
            if field in raw_choice
        }
        identity = tuple(choice.items())
        if identity in seen:
            raise PlanError(f"'{where}' in {path} contains the same choice twice")
        seen.add(identity)
        choices.append(choice)
    return choices


def _resolve_auth_role(
    tool: str, override: object, adapter: LoadedCommandAdapter, context: _Context
) -> str | None:
    """Decide whether this case signs, and with which role.

    The capsule's declared SIGNING is the authority: a subject with no unsigned
    request path always signs, one that can only list anonymously never does,
    and a plan asking either of them for the other stratum is refused rather
    than quietly ignored. Only a capsule that can issue both leaves the choice
    open, and it lists unsigned unless a row says otherwise.
    """
    if override is not None and not isinstance(override, bool):
        raise PlanError(f"'tools.{tool}' in {context.path} has a non-boolean 'signed'")
    supports_unsigned, supports_signed = adapter.supports_unsigned, adapter.supports_signed
    if not supports_unsigned:
        signed = True
    elif not supports_signed:
        signed = False
    else:
        signed = bool(override)
    if override is not None and bool(override) != signed:
        wanted = "sign" if override else "list unsigned"
        raise PlanError(
            f"'tools.{tool}' in {context.path} asks the case to {wanted}, which this capsule "
            "declares the subject cannot do"
        )
    if not signed:
        return None
    if context.auth_role is None:
        raise PlanError(
            f"'tools.{tool}' in {context.path} must sign, but the plan states no 'auth_role' "
            "to sign with"
        )
    return context.auth_role


def _case(
    tool: str,
    resolved: Mapping[str, Any],
    chosen: tuple[tuple[str, str | int | None], ...],
    schedule: Mapping[str, int],
    context: _Context,
) -> Case:
    path = context.path
    mode = str(resolved["mode"])
    adapter = context.adapters.get(tool)
    if adapter is None:
        raise PlanError(
            f"'tools.{tool}' in {path} declares no capsule; a case cannot be resolved "
            "without loading its command adapter"
        )
    auth_role = _resolve_auth_role(tool, resolved.get("signed"), adapter, context)
    # A row states an axis flat (`concurrency`, `segments`), and `config`
    # carries the capsule-declared keys no row field names. Resolution folds both
    # into the config blob rather than passing either straight to argv, so the
    # capsule's own refusal still runs over everything a plan asked for.
    row_config: dict[str, object] = dict(resolved.get(ROW_CONFIG) or {})
    for axis in ROW_AXES:
        if axis in resolved:
            row_config[axis] = resolved[axis]
    try:
        config = adapter.effective_config(mode, row_config)
    except Exception as exc:  # a capsule refusing this config is a plan error
        raise PlanError(f"'tools.{tool}' in {path}: {exc}") from exc
    resources = resolved
    shape = (int(resources["vcpus"]), int(resources["memory_gb"]))
    machine_type = context.instances.get(shape)
    if machine_type is None:
        offered = ", ".join(f"{v}x{m}" for v, m in sorted(context.instances)) or "none"
        raise PlanError(
            f"'tools.{tool}' in {path} asks for {shape[0]} vCPU / {shape[1]} GB, which "
            f"benchmark/plans/instances.yaml does not offer ({offered}) — add the shape or ask "
            "for one that exists"
        )

    ceiling = resources.get("container_memory_gb")
    container_memory_gb = None if ceiling is None else int(ceiling)
    # A ceiling above the box is not a bigger container, it is a plan that will
    # be silently ignored by the one thing that enforces it.
    if container_memory_gb is not None and container_memory_gb > shape[1]:
        raise PlanError(
            f"'tools.{tool}' in {path} caps the container at {container_memory_gb} GB "
            f"on a {shape[1]} GB box — a ceiling above the box constrains nothing"
        )

    resolved_resources = Resources(
        vcpus=shape[0],
        memory_gb=shape[1],
        machine_type=machine_type,
        container_memory_gb=container_memory_gb,
    )
    resolved_replay = _case_replay(tool, resolved, shape, context, path)
    chosen = tuple(
        (key, auth_role is not None) if key == "signed" else (key, value) for key, value in chosen
    )
    label = case_label(chosen)
    if not CASE_LABEL_RE.fullmatch(label):
        raise PlanError(
            f"'tools.{tool}' in {path} generates the unusable case label {label!r} "
            "(axis values must be lowercase, digits, ',', '.', '_' or '-', and the label must be "
            "at most 255 characters)"
        )
    case = Case(
        tool=tool,
        label=label,
        mode=mode,
        purpose=_purpose(tool, resolved.get("purpose"), mode, adapter, path),
        statistic=str(resolved.get("statistic", STATISTICS[0])),
        auth_role=auth_role,
        resources=resolved_resources,
        reps=schedule["reps"],
        timeout_s=schedule["timeout_s"],
        heap_percent=context.heap.percent,
        axes=chosen,
        config=tuple(config.items()),
        replay=resolved_replay,
    )
    _compile_inline(case, adapter, path)
    return case


def _case_replay(
    tool: str,
    resolved: Mapping[str, Any],
    shape: tuple[int, int],
    context: _Context,
    path: Path,
) -> ReplayConfig | None:
    """The sidecar this case gives its replay server, checked against the box.

    Two allocations share one machine, so they are checked against it together:
    a plan that hands eight cores to the subject and eight to the server on an
    eight-core box has written something that cannot run, and it should be told
    so while it is still a file rather than after a VM has booted.
    """
    if context.replay is None:
        stated = sorted(
            field
            for field in (*REPLAY_FIELDS, *REPLAY_OPTIONAL_ALLOCATION_FIELDS)
            if field in resolved
        )
        if stated:
            raise PlanError(
                f"'tools.{tool}' in {path} sizes a replay server ({', '.join(stated)}) "
                "but the plan declares no [replay] block"
            )
        return None

    try:
        replay = replay_contract.make_config(
            context.replay,
            {
                field: resolved[field]
                for field in (*REPLAY_FIELDS, *REPLAY_OPTIONAL_ALLOCATION_FIELDS)
                if field in resolved
            },
        )
        replay_contract.allocation_summary(
            replay,
            box_vcpus=shape[0],
            box_memory_gb=shape[1],
            container_memory_gb=resolved.get("container_memory_gb"),
        )
    except replay_contract.ReplayError as exc:
        raise PlanError(f"'tools.{tool}' in {path}: {exc}") from exc
    refusal = replay_contract.unqualified_configuration_refusal(
        replay, path, bench_dir() / "campaigns"
    )
    if refusal is not None:
        raise PlanError(f"'tools.{tool}' in {path}: {refusal}")
    purpose = _purpose(
        tool, resolved.get("purpose"), str(resolved["mode"]), context.adapters[tool], path
    )
    if purpose == "measurement" and replay.capacity_status != "calibrated":
        raise PlanError(
            f"'tools.{tool}' in {path} is a replay measurement while capacity_status is "
            f"{replay.capacity_status!r}; replay capacity is not calibrated"
        )
    return replay


def _purpose(
    tool: str, stated: object, mode: str, adapter: LoadedCommandAdapter, path: Path
) -> str:
    """What this case's attempts are for: the row's claim, or the mode's ceiling.

    Defaulting to the ceiling rather than to ``measurement`` is what lets a mode
    that can only ever be a preparation say so once, in the capsule, instead of
    every row that names it repeating the demotion.
    """
    manifest = adapter.modes[mode]
    ceiling = manifest.purpose_ceiling
    if stated is None:
        return ceiling
    purpose = str(stated)
    if not manifest.permits_purpose(purpose):
        raise PlanError(
            f"'tools.{tool}' in {path} claims mode {mode!r} is a {purpose}, above the "
            f"{ceiling!r} its capsule declares — a plan may demote a mode, never promote it"
        )
    return purpose


def case_label(chosen: Iterable[tuple[str, str | int | None]]) -> str:
    """``recursive-parquet.container_memory_gb-2`` — the mode, then each key.

    Every key any of the tool's rows states appears, even one only a single row
    varies: dropping it would make the label mean "whatever the default was at
    the time". ``none`` is the ceiling nobody set — a real answer, not an absent
    key.
    """
    segments: list[str] = []
    for field, value in chosen:
        if value is None:
            rendered = "none"
        elif isinstance(value, bool):
            # A case ID is lowercase by contract; Python's bool is not.
            rendered = "true" if value else "false"
        else:
            rendered = str(value)
        segments.append(rendered if field == "mode" else f"{field}-{rendered}")
    return ".".join(segments)


def _exclusions(
    doc: Mapping[str, Any], path: Path, *, where: str = "plan"
) -> tuple[Exclusion, ...]:
    raw = doc.get("exclude")
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise PlanError(f"'exclude' in {where} {path} is not a list")
    exclusions: list[Exclusion] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise PlanError(f"'exclude' in {where} {path} has a non-mapping entry: {entry!r}")
        _reject_unknown(entry, ("tool", "reason"), f"'{where}.exclude' entry", path)
        # A reason is required because the alternative is a roster that shrinks
        # over time with nobody able to say why any given tool left it.
        exclusions.append(
            Exclusion(
                tool=_string(entry, "tool", "exclude", path),
                reason=_string(entry, "reason", "exclude", path),
            )
        )
    return tuple(exclusions)


def _reject_overlap(plan: Plan, path: Path) -> None:
    both = sorted({case.tool for case in plan.cases} & {e.tool for e in plan.exclusions})
    if both:
        raise PlanError(f"plan {path} both runs and excludes {', '.join(both)}")
    seen: set[tuple[str, str]] = set()
    for case in plan.cases:
        key = (case.tool, case.label)
        if key in seen:
            raise PlanError(f"plan {path} generates {case.tool} case {case.label!r} twice")
        seen.add(key)


def check_roster(
    plan: Plan,
    registered: Collection[str],
    late_registrations: Sequence[LateRegistration] | None = None,
) -> None:
    """Every registered tool must be run or excluded — silence is not a decision.

    Kept out of :func:`Plan.load` because it needs the repository's tool set,
    and a plan should be readable and testable without one.

    The one other answer is a late registration: a tool registered after this
    plan was written, named with this plan's path and the digest of its bytes
    in ``benchmark/plans/late-registrations.yaml`` (the default table). Every
    entry in the table must name a registered tool, whichever plan is checked;
    the plan's own digest must be the one listed; and a plan the table exempts
    must not also state the tool itself.
    """
    table = load_late_registrations() if late_registrations is None else late_registrations
    stray = sorted({entry.tool for entry in table} - set(registered))
    if stray:
        raise PlanError(
            f"{LATE_REGISTRATIONS} names unregistered tool(s) {', '.join(stray)} "
            "(no build/image.json)"
        )
    exempt = {entry.tool for entry in late_registrations_for(plan, table)}
    ran = sorted(exempt & {case.tool for case in plan.cases})
    if ran:
        raise PlanError(
            f"plan {plan.path} runs {', '.join(ran)}, which {LATE_REGISTRATIONS} exempts "
            "it from — a plan that runs a tool is not one that predates it"
        )
    excluded = sorted(exempt & {e.tool for e in plan.exclusions})
    if excluded:
        raise PlanError(
            f"plan {plan.path} excludes {', '.join(excluded)}, which {LATE_REGISTRATIONS} "
            "already exempts it from — state it once, and leave a plan that predates "
            "the tool as it was"
        )
    undeclared = sorted(set(registered) - plan.declared() - exempt)
    if undeclared:
        raise PlanError(
            f"plan {plan.path} does not mention {', '.join(undeclared)} — "
            "list each under 'tools' or 'exclude' with a reason, or, for a tool "
            f"registered after this plan was written, under its entry in {LATE_REGISTRATIONS}"
        )
    unknown = sorted(plan.declared() - set(registered))
    if unknown:
        raise PlanError(
            f"plan {plan.path} mentions unregistered tool(s) {', '.join(unknown)} "
            "(no build/image.json)"
        )
