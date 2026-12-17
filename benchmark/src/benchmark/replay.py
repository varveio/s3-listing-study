"""The one resolved replay contract shared by plan, provider, worker, and reports."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from benchmark.contract import canonical_json

REPLAY_SPEC_VERSION = 3
# The shape of the worker's host observations in ``replay_evidence.host``.
# Evidence, not identity: it is no case input and changes no case id.
# 1: collection began with the replay phase and looked for the server's
# cgroup before its first reading. 2: collection begins at worker start,
# the first reading is host-wide, the server's cgroup is found after it.
HOST_EVIDENCE_VERSION = 2
# What each version's interval totals cover, as the summary states it. The
# collector is asynchronous, so all it can establish is the span between its
# first valid pre-launch reading and its final reading; when that first
# reading was taken is in the summary's ``first_reading``.
HOST_INTERVAL_COVERAGE = {
    1: (
        "from the first valid reading taken before launch through the final reading "
        "(after the after scrape); collection began at the start of the replay phase, "
        "so readiness, any warm-up and the before scrape may be included partly, "
        "wholly or not at all: first_reading says when that reading was taken"
    ),
    2: (
        "from the first valid reading taken before launch through the final reading "
        "(after the after scrape); collection begins at worker start, so untimed "
        "setup before launch (capsule loading, any inline setup, readiness, any "
        "warm-up, the before scrape) may be included partly, wholly or not at all: "
        "first_reading says when that reading was taken"
    ),
}
# The host's cgroup tree, bind-mounted read-only into a replay attempt's subject
# container at a path no tool uses, when the operator asks for it
# (``--replay-host-cgroup-mount``; off by default). The subject's own
# /sys/fs/cgroup (its private cgroup namespace) is untouched; the mount lets the
# worker read the server container's memory counters, which that namespace
# hides, and shows the subject the host's whole cgroup hierarchy and resource
# configuration, read-only.
HOST_CGROUP_MOUNT = "/run/s3ls-host-cgroup"
HOST_CGROUP_VOLUME = f"--volume=/sys/fs/cgroup:{HOST_CGROUP_MOUNT}:ro"
# Rendered on the subject runnable together with the bind: the worker's
# signal to collect host evidence. The worker reads it from its own
# environment; the tool's environment is built from scratch
# (measure.subject_env) and never carries it.
HOST_EVIDENCE_ENV = "S3LS_REPLAY_HOST_EVIDENCE"
REPLAY_ENDPOINT_PORT = 19090
REPLAY_METRICS_PORT = 19192
REPLAY_ENDPOINT_URL = f"http://127.0.0.1:{REPLAY_ENDPOINT_PORT}"
REPLAY_METRICS_URL = f"http://127.0.0.1:{REPLAY_METRICS_PORT}"
REPLAY_BLOCK_FIELDS = (
    "server_image_uri",
    "serving_mode",
    "latency_model",
)
REPLAY_FIXTURE_FIELDS = ("fixture_sha256", "fixture_uri")
REPLAY_OPTIONAL_FIELDS = ("warmup", "server_implementation", "head_object")
# Absent is the Java server, the only one before this field existed, so every
# earlier identity holds. Stating ``java`` is refused: one server, one spelling.
GO_SERVER = "go"
SERVER_IMPLEMENTATIONS = (GO_SERVER,)
# The Go server refuses fewer concurrent requests than this at startup.
GO_MIN_CONCURRENT_REQUESTS = 8
# ...and more than this (swath v0.6.0 internal/replay/server/server.go Validate).
GO_MAX_CONCURRENT_REQUESTS = 1 << 30
# The response budget must hold one largest response; the harness leaves the
# server's --max-response-bytes at its 64 MiB default.
GO_MAX_RESPONSE_BYTES = 64 * 1024 * 1024
GO_DEFAULT_RESPONSE_BUFFER_BUDGET = 256 * 1024 * 1024
_INT64_MAX = (1 << 63) - 1
# The listing index's retained-bytes budget when a case leaves it to the server
# (`--list-index-max-bytes` default, swath v0.6.0 serve --help).
GO_DEFAULT_LIST_INDEX_MAX_BYTES = 64 * 1024 * 1024
# Each scrape states its sample time (wall clock) and uptime (monotonic since
# start); their difference is the process start. Scrapes of one process agree on
# it to within rounding and wall-clock adjustment.
GO_START_TOLERANCE_MS = 1000
# Where every Go replay image comes from, and the target of Swath's
# Dockerfile that builds the server.
SWATH_REPOSITORY = "https://github.com/varveio/swath"
SWATH_REPLAY_TARGET = "swath-replay"
# Server options newer than v0.6.0. A case may ask for one only on an image
# whose entry below lists it, so a plan cannot ask a server for a flag it lacks.
GO_REPLAY_OPTION_HEAD_OBJECT = "head_object"
GO_REPLAY_OPTION_MAX_CHANGES = "replay_list_index_max_changes_per_page"
GO_REPLAY_OPTIONS = (GO_REPLAY_OPTION_HEAD_OBJECT, GO_REPLAY_OPTION_MAX_CHANGES)
_COMMIT_RE = re.compile(r"[0-9a-f]{40}")
# A registry path and tag: no whitespace, so nothing can ride into the derived
# build command beside it, and no digest, which the allow-list key carries.
_REFERENCE_RE = re.compile(r"[a-z0-9][a-z0-9._/:-]*:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}")


@dataclass(frozen=True)
class ReplayImage:
    """One Go replay image the harness may launch, and what it is.

    ``swath`` is a release tag for an image Swath published, or the full commit
    id for one the study built from ``SWATH_REPOSITORY`` itself (``released``
    false). A build's command is not stated, it is derived: the one canonical
    ``SWATH_REPLAY_BUILD_COMMAND`` formatted with the entry's commit and
    reference, so the record cannot name another commit or target. ``options``
    are the newer server options the image accepts. ``qualified`` is false for an
    image whose qualification (docs/methodology.md) has no committed receipt:
    only a plan in an ``instrument-qualification-*`` stage directory may name it.
    ``qualified_options`` are the newer options the qualified configuration
    sets, as its qualification record states it: outside the image's own stage
    a case on it may ask for those and no other.
    """

    reference: str
    swath: str
    released: bool
    options: frozenset[str] = frozenset()
    qualified: bool = False
    qualified_options: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        unknown = sorted(self.options - set(GO_REPLAY_OPTIONS))
        if unknown:
            raise ValueError(f"unknown Go replay option(s): {', '.join(unknown)}")
        if not self.qualified_options <= self.options:
            raise ValueError("a qualified configuration sets only options the image takes")
        if _REFERENCE_RE.fullmatch(self.reference) is None:
            raise ValueError("an image reference is one registry path and tag, no digest")
        if self.released:
            if re.fullmatch(r"v\d+\.\d+\.\d+", self.swath) is None:
                raise ValueError("a released image names its release tag")
        elif _COMMIT_RE.fullmatch(self.swath) is None:
            raise ValueError("an unreleased image names the full commit it was built from")

    @property
    def build_command(self) -> str | None:
        """The exact command that built an unreleased image; ``None`` for a release."""
        if self.released:
            return None
        return SWATH_REPLAY_BUILD_COMMAND.format(commit=self.swath, reference=self.reference)

    def describe(self) -> str:
        origin = (
            f"swath {self.swath}"
            if self.released
            else f"built from {SWATH_REPOSITORY} at {self.swath}, unreleased"
        )
        return f"{self.reference} ({origin})"


# The command that builds the server from a checkout of SWATH_REPOSITORY at a
# commit (Swath's own Dockerfile; docs/instrument.md, docs/operating/campaign-runbook.md).
SWATH_REPLAY_BUILD_COMMAND = (
    "docker buildx build --platform linux/amd64 --target "
    + SWATH_REPLAY_TARGET
    + " --build-arg SWATH_REVISION={commit} --tag {reference} --push ."
)


def built_from_swath(
    reference: str,
    commit: str,
    options: Iterable[str] = GO_REPLAY_OPTIONS,
    *,
    qualified: bool = False,
    qualified_options: Iterable[str] = (),
) -> ReplayImage:
    """The entry for an image built with SWATH_REPLAY_BUILD_COMMAND at ``commit``."""
    return ReplayImage(
        reference=reference,
        swath=commit,
        released=False,
        options=frozenset(options),
        qualified=qualified,
        qualified_options=frozenset(qualified_options),
    )


# The stage directories whose plans may name a listed but unqualified image:
# the plans that run its qualification.
QUALIFICATION_STAGE_PREFIX = "instrument-qualification-"


def qualification_stage(image: ReplayImage) -> str:
    """The one stage directory whose plans may name ``image`` before it qualifies."""
    return QUALIFICATION_STAGE_PREFIX + image.swath[:12]


def _image_entry(backend: ReplayBackend) -> tuple[str, ReplayImage] | None:
    digest = backend.server_image_uri.rpartition("@")[2]
    image = APPROVED_GO_REPLAY_IMAGES.get(digest)
    return None if image is None else (digest, image)


def in_qualification_stage(image: ReplayImage, plan_path: Path, campaigns_root: Path) -> bool:
    """Whether ``plan_path`` lies in ``image``'s own qualification stage.

    That is ``<campaigns_root>/<fixture stage>/<qualification_stage(image)>/.../<plan>``,
    with ``campaigns_root`` the repository's ``benchmark/plans/campaigns``, both
    resolved: a matching directory elsewhere, a matching file name or another
    image's stage does not count.
    """
    try:
        relative = plan_path.resolve().relative_to(campaigns_root.resolve())
    except ValueError:
        return False
    parts = relative.parts
    return len(parts) >= 3 and parts[1] == qualification_stage(image)


def qualification_grant(
    backend: ReplayBackend, plan_path: Path, campaigns_root: Path
) -> str | None:
    """The qualification stage this plan earns, or ``None``.

    The stage is the plan's ``<fixture stage>/instrument-qualification-<commit>``
    directory relative to the campaign tree, granted only when the plan names an
    unqualified image and lies in that image's own stage. The render boundary
    accepts the image only for a case one of that stage's plans defines.
    """
    entry = _image_entry(backend)
    if entry is None or entry[1].qualified:
        return None
    if not in_qualification_stage(entry[1], plan_path, campaigns_root):
        return None
    parts = plan_path.resolve().relative_to(campaigns_root.resolve()).parts
    return f"{parts[0]}/{parts[1]}"


def unqualified_refusal(image: ReplayImage) -> str:
    return (
        f"replay server {image.describe()} is listed but not qualified: until its "
        'qualification receipt is committed (docs/methodology.md, "Instrument builds from '
        'Swath main"), only a plan in its own qualification stage, '
        f"benchmark/plans/campaigns/<fixture stage>/{qualification_stage(image)}/, may name it"
    )


def unqualified_image_refusal(
    backend: ReplayBackend, plan_path: Path, campaigns_root: Path
) -> str | None:
    """Why a plan may not name its replay image yet, or ``None`` if it may."""
    entry = _image_entry(backend)
    if entry is None or entry[1].qualified:
        return None
    if in_qualification_stage(entry[1], plan_path, campaigns_root):
        return None
    return unqualified_refusal(entry[1])


def unqualified_configuration_refusal(
    config: ReplayConfig, plan_path: Path, campaigns_root: Path
) -> str | None:
    """Why a case may not ask its qualified image for a newer option, or ``None``.

    Outside the image's own qualification stage, a case may ask only for the
    newer options its entry's ``qualified_options`` lists. Values of options
    both images take are bound by review, not here (docs/methodology.md).
    """
    entry = _image_entry(config.backend)
    if entry is None or not entry[1].qualified:
        return None
    image = entry[1]
    extra = sorted(requested_go_options(config) - image.qualified_options)
    if not extra or in_qualification_stage(image, plan_path, campaigns_root):
        return None
    allowed = ", ".join(sorted(image.qualified_options)) or "none"
    return (
        f"replay server {image.describe()} is qualified in a configuration that sets "
        f"{allowed} of its newer options; this case asks for {', '.join(extra)}, which "
        "only a plan in its qualification stage, "
        f"benchmark/plans/campaigns/<fixture stage>/{qualification_stage(image)}/, may set"
    )


def require_launchable_image(backend: ReplayBackend, granted: str | None) -> ReplayImage:
    """The render boundary's first check: approved, and qualified or granted a stage.

    A granted stage must be this image's own; whether the case is one that
    stage's plans define is checked beside it, where the plans can be loaded.
    """
    image = require_approved_go_image(backend.server_image_uri)
    if image.qualified:
        return image
    if granted is None or granted.split("/")[-1] != qualification_stage(image):
        raise ReplayError(unqualified_refusal(image))
    return image


# The Go replay images this harness launches, by image digest. Stating
# `server_implementation: go` is a claim about the image; this table is what
# backs it. Adding an image is one entry here plus its build record in
# docs/instrument.md (for an unreleased build). Entries are never removed while
# a recorded attempt names them.
APPROVED_GO_REPLAY_IMAGES: dict[str, ReplayImage] = {
    "sha256:47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d": ReplayImage(
        reference="ghcr.io/varveio/swath-replay:0.6.0",
        swath="v0.6.0",
        released=True,
        qualified=True,
    ),
    # Built 2026-12-17 from Swath main; its record is in docs/instrument.md.
    # Qualified in configuration new-a, the image with its own options at their
    # defaults (receipts/nara-instrument-qualification-8506a81af0be/RECORD.md):
    # outside its qualification stage a case on it sets neither newer option.
    "sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0": built_from_swath(
        "us-east1-docker.pkg.dev/varve-oss/s3-listing-study/swath-replay:main-8506a81af0be",
        "8506a81af0beb4adbf9ab357fa06c025df5827fa",
        qualified=True,
        qualified_options=(),
    ),
}
LATENCY_MODEL_FIELDS = ("deadlines_ms", "scale", "jitter")
WARMUP_COUNT_FIELDS = ("structure_probes", "pivot_probes", "worker_pages")
WARMUP_FIELDS = (*WARMUP_COUNT_FIELDS, "in_flight")
INJECT_SHAPES = ("worker_page", "pivot_probe", "structure_probe")
# The deadline a server answering HEAD (``head_object``) holds an object HEAD
# to. It is rendered in the same profile but is not a graded listing shape.
HEAD_OBJECT_SHAPE = "head_object"
SERVING_MODES = ("sorted", "duckdb")
REPLAY_INTEGER_FIELDS = (
    "subject_vcpus",
    "replay_vcpus",
    "replay_memory_gb",
    "replay_parquet_connections",
    "replay_max_concurrent_requests",
    "replay_heap_percent",
    "replay_prefetch_max_windows",
)
REPLAY_BOOLEAN_FIELDS = ("replay_prefetch",)
REPLAY_FIELDS = (*REPLAY_INTEGER_FIELDS, *REPLAY_BOOLEAN_FIELDS)
# Stated only when a case pins it; absent means the server's own default, and an
# absent field is omitted from the identity so every earlier identity holds.
REPLAY_OPTIONAL_INTEGER_FIELDS = (
    "replay_delimiter_connections",
    "replay_response_buffer_budget_bytes",
    "replay_list_index_max_bytes",
    "replay_list_index_max_changes_per_page",
)
REPLAY_OPTIONAL_BOOLEAN_FIELDS = ("replay_list_index",)
REPLAY_OPTIONAL_ALLOCATION_FIELDS = (
    *REPLAY_OPTIONAL_INTEGER_FIELDS,
    *REPLAY_OPTIONAL_BOOLEAN_FIELDS,
)
# Each server takes flags the other does not have; a case stating one for the
# wrong server is refused rather than silently dropped from the argv.
JAVA_ONLY_ALLOCATION_FIELDS = ("replay_delimiter_connections",)
GO_ONLY_ALLOCATION_FIELDS = (
    "replay_response_buffer_budget_bytes",
    "replay_list_index",
    "replay_list_index_max_bytes",
    "replay_list_index_max_changes_per_page",
)
CAPACITY_STATUSES = ("uncalibrated", "calibrated")
_HEX64_RE = re.compile(r"[0-9a-f]{64}")
_PINNED_IMAGE_RE = re.compile(r"[^\s@]+@sha256:[0-9a-f]{64}")
_GCS_PATTERN_META = frozenset("*?[]")
# A staged fixture is either Java-era sorted Parquet parts (one object or the
# bounded ``part-*.parquet`` set) or one SeekParquet dataset, named by its
# ``manifest.json``; the dataset's parts are the ``data/`` objects it lists.
FIXTURE_LAYOUT_PARTS = "parts"
FIXTURE_LAYOUT_SEEKPARQUET = "seekparquet"
SEEKPARQUET_MANIFEST_NAME = "manifest.json"
REQUEST_COUNTER = "swath.replay.http.requests"
# The Go server's SeekParquet listing index. Its build gauges are set once at
# startup; skips and declines count while the subject runs. The Java server
# publishes none of them.
LIST_INDEX_SKIPS_COUNTER = "swath.replay.delimiter.index.skips"
LIST_INDEX_DECLINES_COUNTER = "swath.replay.delimiter.index.declines"
LIST_INDEX_DECLINE_REASONS = ("missing_group", "dense_page", "unsafe_run")
LIST_INDEX_BUILD_LATENCY_TIMER = "swath.replay.delimiter.index.build.latency"
# Published from startup by servers that take --list-index-max-changes-per-page
# (swath c78fa4f6d and later): the cap the build used, 0 without a build. A
# v0.6.0 scrape has no such gauge, and its summary has no such key.
LIST_INDEX_MAX_CHANGES_GAUGE = "swath.replay.delimiter.index.max_changes_per_page"
GO_DEFAULT_LIST_INDEX_MAX_CHANGES_PER_PAGE = 8
LIST_INDEX_BUILD_GAUGES: tuple[tuple[str, str, dict[str, str]], ...] = (
    ("groups_indexed", "swath.replay.delimiter.index.build.groups", {"outcome": "indexed"}),
    ("groups_skipped", "swath.replay.delimiter.index.build.groups", {"outcome": "skipped"}),
    ("groups_failed", "swath.replay.delimiter.index.build.groups", {"outcome": "failed"}),
    ("pages", "swath.replay.delimiter.index.build.pages", {}),
    ("entries", "swath.replay.delimiter.index.entries", {}),
    ("bytes", "swath.replay.delimiter.index.bytes", {}),
    ("max_bytes", "swath.replay.delimiter.index.max_bytes", {}),
    ("budget_exhausted", "swath.replay.delimiter.index.budget_exhausted", {}),
)
# What the retained meters establish about the index, given the case's request
# and fixture kind (swath v0.6.0 ``store/listindex.go`` states built, off,
# unsupported and failed). Positive retained gauges or index skips prove a
# build succeeded; all-zero gauges after a build are inconclusive.
LIST_INDEX_OFF = "off"
LIST_INDEX_UNSUPPORTED = "unsupported_fixture"
LIST_INDEX_IN_USE = "index_in_use"
LIST_INDEX_BUILD_RAN = "build_ran"
LIST_INDEX_OUTCOME_DETAIL = {
    LIST_INDEX_OFF: "the case turned the index off; the server built none",
    LIST_INDEX_UNSUPPORTED: (
        "requested, but the fixture is Java-era sorted parts, over which the server builds "
        "no index (its list_index line reads state=unsupported); every index meter is zero"
    ),
    LIST_INDEX_IN_USE: (
        "the build over the SeekParquet dataset succeeded: the server retains a non-empty "
        "index or skipped through it, which a failed build (whose retained gauges are "
        "cleared) cannot show"
    ),
    LIST_INDEX_BUILD_RAN: (
        "a build ran over the SeekParquet dataset and retained nothing the meters show; "
        "whether it completed empty (state=built) or failed and the server serves without "
        "it (state=failed) is on the server's list_index line in the job's Cloud Logging"
    ),
}
LIST_INDEX_NO_OUTCOME = "the index meters are missing or contradict the case; see reasons"
ERROR_COUNTER = "swath.replay.http.errors"
REQUEST_LATENCY_TIMER = "swath.replay.request.latency"
INJECT_OVERRUN_COUNTER = "swath.replay.inject.overrun"
TIMING_VALID = "TIMING_VALID"
PRESSURE_DEGRADED = "PRESSURE_DEGRADED"
CAPACITY_FAILED = "CAPACITY_FAILED"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
NOT_APPLICABLE = "NOT_APPLICABLE"
REPLAY_TIMING_STATES = (
    TIMING_VALID,
    PRESSURE_DEGRADED,
    CAPACITY_FAILED,
    INSUFFICIENT_EVIDENCE,
    NOT_APPLICABLE,
)
TIMING_GATE_VERSION = 1
TIMING_GATE_MIN_RESOURCE_SAMPLES = 5
TIMING_GATE_HIGH_CPU = 0.90
TIMING_GATE_SUSTAINED_CPU_FRACTION = 0.20
TIMING_GATE_VALID_OVERRUN_FRACTION = 0.01
TIMING_GATE_FAILED_OVERRUN_FRACTION = 0.10
TIMING_GATE_VALID_MEAN_RATIO = 1.10
TIMING_GATE_FAILED_MEAN_RATIO = 1.25


class ReplayError(ValueError):
    """A replay document is incomplete, non-canonical, or cannot run."""


def _positive(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ReplayError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class ReplayBackend:
    """The plan-wide server implementation, fixture, and latency treatment."""

    server_image_uri: str
    fixture_sha256: str
    fixture_uri: str | None
    serving_mode: str
    latency_deadlines_ms: tuple[tuple[str, int], ...] | None
    latency_scale: float | None
    latency_jitter: str | None
    warmup: tuple[tuple[str, int], ...] | None = None
    server_implementation: str | None = None
    # ``--head-object``: the server answers HEAD on the S3 route. With latency
    # injected it carries its own deadline (0 for none); never a default.
    head_object: bool = False
    head_object_deadline_ms: int | None = None

    @property
    def is_go(self) -> bool:
        """The plan states the Go server; absent means the Java one."""
        return self.server_implementation == GO_SERVER

    @property
    def fixture_layout(self) -> str | None:
        """How a staged fixture is laid out, or ``None`` for an image-bundled one."""
        return None if self.fixture_uri is None else fixture_layout(self.fixture_uri)

    @property
    def profile_spec(self) -> str | None:
        if self.latency_deadlines_ms is None:
            return None
        deadlines = list(self.latency_deadlines_ms)
        if self.head_object_deadline_ms is not None:
            deadlines.append((HEAD_OBJECT_SHAPE, self.head_object_deadline_ms))
        return ",".join(f"{shape}={delay}ms" for shape, delay in deadlines)

    def as_dict(self) -> dict[str, object]:
        latency_model: object
        if self.latency_deadlines_ms is None:
            latency_model = "none"
        else:
            deadlines: dict[str, int] = dict(self.latency_deadlines_ms)
            if self.head_object_deadline_ms is not None:
                deadlines[HEAD_OBJECT_SHAPE] = self.head_object_deadline_ms
            latency_model = {
                "deadlines_ms": deadlines,
                "scale": self.latency_scale,
                "jitter": self.latency_jitter,
            }
        document: dict[str, object] = {
            "server_image_uri": self.server_image_uri,
            "fixture_sha256": self.fixture_sha256,
            "serving_mode": self.serving_mode,
            "latency_model": latency_model,
        }
        if self.fixture_uri is not None:
            document["fixture_uri"] = self.fixture_uri
        if self.server_implementation is not None:
            # Absent is the Java server, so every Java-era identity holds.
            document["server_implementation"] = self.server_implementation
        if self.warmup is not None:
            # Declared warm-up is part of the treatment: a warmed server is a different
            # instrument from a cold one. Absent means none, so earlier identities hold.
            document["warmup"] = dict(self.warmup)
        if self.head_object:
            # Absent is off, so every earlier identity holds.
            document["head_object"] = True
        return document


@dataclass(frozen=True)
class ReplayAllocation:
    """The independent per-case server/subject execution controls."""

    subject_vcpus: int
    replay_vcpus: int
    replay_memory_gb: int
    replay_parquet_connections: int
    replay_max_concurrent_requests: int
    replay_heap_percent: int
    replay_prefetch_max_windows: int
    replay_prefetch: bool
    replay_delimiter_connections: int | None = None
    replay_response_buffer_budget_bytes: int | None = None
    replay_list_index_max_bytes: int | None = None
    replay_list_index: bool | None = None
    replay_list_index_max_changes_per_page: int | None = None

    def as_dict(self) -> dict[str, object]:
        document: dict[str, object] = {field: getattr(self, field) for field in REPLAY_FIELDS}
        for field in REPLAY_OPTIONAL_ALLOCATION_FIELDS:
            value = getattr(self, field)
            if value is not None:
                document[field] = value
        return document


@dataclass(frozen=True)
class ReplayPlan:
    """The plan-wide backend and its explicitly declared capacity eligibility."""

    backend: ReplayBackend
    capacity_status: str


@dataclass(frozen=True)
class ReplayConfig:
    """One complete resolved replay case, serializable at every boundary."""

    backend: ReplayBackend
    allocation: ReplayAllocation
    capacity_status: str

    def __post_init__(self) -> None:
        allocation = self.allocation
        if self.backend.is_go:
            for field in JAVA_ONLY_ALLOCATION_FIELDS:
                if getattr(allocation, field) is not None:
                    raise ReplayError(f"{field} is a Java replay flag; Go replay has none")
            if not (
                GO_MIN_CONCURRENT_REQUESTS
                <= allocation.replay_max_concurrent_requests
                <= GO_MAX_CONCURRENT_REQUESTS
            ):
                raise ReplayError(
                    f"Go replay requires {GO_MIN_CONCURRENT_REQUESTS} to "
                    f"{GO_MAX_CONCURRENT_REQUESTS} concurrent requests"
                )
            budget = allocation.replay_response_buffer_budget_bytes
            if budget is not None and budget < GO_MAX_RESPONSE_BYTES:
                raise ReplayError(
                    "replay_response_buffer_budget_bytes must hold one largest response "
                    f"({GO_MAX_RESPONSE_BYTES} bytes)"
                )
            # The server reads every integer flag as a signed 64-bit value.
            for field in (
                "replay_parquet_connections",
                "replay_prefetch_max_windows",
                "replay_response_buffer_budget_bytes",
                "replay_list_index_max_bytes",
                "replay_list_index_max_changes_per_page",
            ):
                value = getattr(allocation, field)
                if value is not None and value > _INT64_MAX:
                    raise ReplayError(f"{field} exceeds the server's 64-bit range")
            for field in ("replay_list_index_max_bytes", "replay_list_index_max_changes_per_page"):
                limit = getattr(allocation, field)
                if limit is not None and float(limit) != limit:
                    # The server reports each as a float64 gauge; a value it
                    # cannot represent exactly could never be confirmed.
                    raise ReplayError(f"{field} must be exactly representable as a float64")
            for field in ("replay_list_index_max_bytes", "replay_list_index_max_changes_per_page"):
                if allocation.replay_list_index is False and getattr(allocation, field) is not None:
                    raise ReplayError(f"{field} requires replay_list_index on")
        else:
            for field in GO_ONLY_ALLOCATION_FIELDS:
                if getattr(allocation, field) is not None:
                    raise ReplayError(f"{field} requires Go replay")
            if self.backend.fixture_layout == FIXTURE_LAYOUT_SEEKPARQUET:
                raise ReplayError("a SeekParquet dataset fixture requires Go replay")

    @property
    def list_index_requested(self) -> bool:
        """Whether the Go server is asked to build its SeekParquet listing index.

        Go builds it unless the case turns it off; Java has none. Over Java-era
        parts the server reports ``state=unsupported``, so this is the request,
        not the outcome.
        """
        return self.backend.is_go and self.allocation.replay_list_index is not False

    def as_dict(self) -> dict[str, object]:
        return {
            "backend": self.backend.as_dict(),
            "allocation": self.allocation.as_dict(),
            "capacity_status": self.capacity_status,
        }

    def canonical_json(self) -> str:
        return canonical_json(self.as_dict())


@dataclass(frozen=True)
class ReplayAllocationSummary:
    """Derived display and validation facts; never separate identity inputs."""

    server_cpuset: str
    subject_cpuset: str
    host_vcpus: int
    host_memory_headroom_gb: int | None


def counter_value(observation: object, name: str) -> float | None:
    """Read one untagged replay counter from a raw metrics observation."""
    if not isinstance(observation, Mapping):
        return None
    metrics = observation.get("metrics")
    if not isinstance(metrics, Mapping):
        return None
    meters = metrics.get("meters")
    if not isinstance(meters, Sequence) or isinstance(meters, str | bytes):
        return None
    # Identity first, value second: a duplicate with a malformed count is still
    # a duplicate, and makes the counter ambiguous.
    matches = [
        meter
        for meter in meters
        if isinstance(meter, Mapping)
        and meter.get("name") == name
        and meter.get("type") == "counter"
        and meter.get("tags") == {}
    ]
    if len(matches) != 1:
        return None
    return _finite_nonnegative(matches[0].get("count"))


def _meter_matches(
    observation: object, name: str, kind: str, tags: Mapping[str, str]
) -> list[Mapping[str, object]] | None:
    """Every meter of this identity in one observation; ``None`` if the observation is malformed."""
    if not isinstance(observation, Mapping):
        return None
    metrics = observation.get("metrics")
    if not isinstance(metrics, Mapping):
        return None
    meters = metrics.get("meters")
    if not isinstance(meters, Sequence) or isinstance(meters, str | bytes):
        return None
    return [
        meter
        for meter in meters
        if isinstance(meter, Mapping)
        and meter.get("name") == name
        and meter.get("type") == kind
        and meter.get("tags") == tags
    ]


def _meter(
    observation: object, name: str, kind: str, tags: Mapping[str, str]
) -> Mapping[str, object] | None:
    matches = _meter_matches(observation, name, kind, tags)
    return matches[0] if matches is not None and len(matches) == 1 else None


def _as_float(value: object) -> float | None:
    """A JSON number as a finite float; ``None`` for anything else, an oversized
    integer included (``float()`` of one raises instead of saturating)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _finite_nonnegative(value: object) -> float | None:
    number = _as_float(value)
    return number if number is not None and number >= 0 else None


def _meter_delta(
    before: object,
    after: object,
    *,
    name: str,
    kind: str,
    tags: Mapping[str, str],
    field: str,
    absent_is_zero: bool = False,
) -> float | None:
    values: list[float] = []
    for observation in (before, after):
        matches = _meter_matches(observation, name, kind, tags)
        if matches is None or len(matches) > 1:
            # A malformed observation or a duplicated meter is not evidence of
            # zero; only a meter the server legitimately omits may be absent.
            return None
        if not matches and absent_is_zero:
            values.append(0.0)
            continue
        meter = matches[0] if matches else None
        value = _finite_nonnegative(meter.get(field) if meter is not None else None)
        if value is None:
            return None
        values.append(value)
    delta = values[1] - values[0]
    return delta if delta >= 0 else None


def served_deadline_ns(base_ms: int, scale: float) -> int:
    """The hold a server applies for a declared deadline, in nanoseconds.

    Both servers divide every injected delay by ``--latency-scale`` (Go v0.6.0
    ``internal/replay/latency/latency.go`` ``divide``; Java v0.3.x
    ``ServeOptions --latency-scale``), and Go truncates toward zero when it
    converts the quotient to a duration. Go saturates a quotient past the int64
    range at about 292 years; such a treatment is refused here rather than
    graded against a deadline no run can meet.
    """
    if base_ms * 1_000_000 >= 1 << 63:
        # Go's parseDuration saturates the declared deadline itself before
        # dividing (latency.go), so the hold would not be base / scale at all.
        raise ReplayError(f"a {base_ms} ms deadline saturates the server's duration range")
    quotient = base_ms * 1_000_000 / scale
    if not math.isfinite(quotient) or quotient >= float(1 << 63):
        raise ReplayError(
            f"a {base_ms} ms deadline at scale {scale} saturates the server's duration range"
        )
    return int(quotient)


def require_approved_go_image(image_uri: str) -> ReplayImage:
    """Refuse a Go launch whose image is not one this harness has approved."""
    digest = image_uri.rpartition("@")[2]
    image = APPROVED_GO_REPLAY_IMAGES.get(digest)
    if image is None:
        approved = "; ".join(
            f"{entry.describe()} @{value}"
            for value, entry in sorted(APPROVED_GO_REPLAY_IMAGES.items())
        )
        raise ReplayError(
            f"replay server {image_uri} is not an approved Go replay image (approved: {approved})"
        )
    return image


def requested_go_options(config: ReplayConfig) -> frozenset[str]:
    """The newer server options a case asks for."""
    options: set[str] = set()
    if config.backend.head_object:
        options.add(GO_REPLAY_OPTION_HEAD_OBJECT)
    if config.allocation.replay_list_index_max_changes_per_page is not None:
        options.add(GO_REPLAY_OPTION_MAX_CHANGES)
    return frozenset(options)


def require_image_supports(config: ReplayConfig) -> None:
    """Refuse a case asking its image for an option that image does not take.

    Applied when a plan resolves its cases and again at launch. A recorded
    document is still parsed without it, so its evidence stays readable.
    """
    requested = requested_go_options(config)
    if not requested:
        return
    image = require_approved_go_image(config.backend.server_image_uri)
    missing = sorted(requested - image.options)
    if missing:
        raise ReplayError(
            f"replay server {image.describe()} does not support {', '.join(missing)}; "
            "name an approved image that lists it"
        )


def _go_payload(observation: object) -> Mapping[str, object] | None:
    metrics = observation.get("metrics") if isinstance(observation, Mapping) else None
    return metrics if isinstance(metrics, Mapping) else None


def _go_observations(evidence: Mapping[str, object]) -> tuple[list[tuple[str, object]], list[str]]:
    """Every retained scrape in server order: before, each interval sample, after."""
    errors: list[str] = []
    samples = evidence.get("samples", [])
    if not isinstance(samples, list):
        errors.append("replay interval samples is not a list")
        samples = []
    observations: list[tuple[str, object]] = [("before", evidence.get("before"))]
    observations.extend((f"sample {index}", sample) for index, sample in enumerate(samples))
    observations.append(("after", evidence.get("after")))
    return observations, errors


def _nonnegative_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def go_serving_errors(
    config: ReplayConfig, evidence: object, *, bucket: str | None = None
) -> list[str]:
    """Where the Go server's own account of what it served contradicts the case.

    The schema-2 ``/metrics`` payload states the server's serving configuration
    (swath v0.6.0 ``internal/replay/server/endpoint.go`` ``Snapshot``). Every
    retained scrape (before, each interval sample, after) must be that payload
    and state this case's serving mode, injection, request ceiling, response
    budget and response cap (and bucket, when the caller knows it); all must
    name one fixture identity and one process start. A scrape that is missing,
    malformed or contradictory is an error, and so is any contradiction the
    list-index meters prove. Empty for Java.

    Restart detection rests on the start time each scrape implies (sample time
    minus uptime): it cannot see a restart whose new start falls within
    ``GO_START_TOLERANCE_MS`` of the old one, or a wall-clock step of that size
    that hides one. Counters reset by a restart are caught separately, as
    non-monotonic.
    """
    if not config.backend.is_go or not isinstance(evidence, Mapping):
        return []
    allocation = config.allocation
    budget = allocation.replay_response_buffer_budget_bytes
    expected: dict[str, object] = {
        "latency_injection": "off" if config.backend.latency_deadlines_ms is None else "shape",
        "max_concurrent_requests": allocation.replay_max_concurrent_requests,
        "response_buffer_budget": GO_DEFAULT_RESPONSE_BUFFER_BUDGET if budget is None else budget,
        "max_response_bytes": GO_MAX_RESPONSE_BYTES,
        "protocols": ["s3"],
    }
    if config.backend.head_object:
        # Stated only when on (swath endpoint.go Snapshot); a server without
        # --head-object, v0.6.0 included, omits the key.
        expected["head_object"] = True
    if bucket is not None:
        expected["bucket"] = bucket
    observations, errors = _go_observations(evidence)
    identities: set[str] = set()
    starts: list[int] = []
    previous_uptime = -1
    for phase, observation in observations:
        payload = _go_payload(observation)
        serving = payload.get("serving") if payload is not None else None
        if (
            payload is None
            or payload.get("schema_version") != 2
            or not isinstance(serving, Mapping)
        ):
            errors.append(f"{phase} scrape is not the Go server's schema-2 metrics payload")
            continue
        if payload.get("serving_mode") != "SORTED":
            errors.append(f"{phase} scrape serves {payload.get('serving_mode')!r}, not SORTED")
        for field, value in expected.items():
            if serving.get(field) != value:
                stated = serving.get(field)
                errors.append(f"{phase} scrape states {field}={stated!r}, the case asked {value!r}")
        if not config.backend.head_object and "head_object" in serving:
            errors.append(f"{phase} scrape states head_object, which the case did not ask for")
        identity = serving.get("fixture_identity")
        if not isinstance(identity, str) or not identity:
            errors.append(f"{phase} scrape states no fixture identity")
        else:
            identities.add(identity)
        uptime = _nonnegative_int(payload.get("uptime_ms"))
        sampled = _nonnegative_int(payload.get("sampled_at_epoch_ms"))
        if uptime is None or sampled is None or sampled == 0 or uptime > sampled:
            errors.append(f"{phase} scrape has no valid uptime_ms and sampled_at_epoch_ms")
            continue
        if uptime < previous_uptime:
            errors.append(f"{phase} scrape's uptime runs backwards")
        previous_uptime = uptime
        starts.append(sampled - uptime)
    if len(identities) > 1:
        errors.append("the fixture identity changed between scrapes")
    if starts and max(starts) - min(starts) > GO_START_TOLERANCE_MS:
        errors.append(
            "the scrapes imply different server start times: the server restarted "
            f"(spread {max(starts) - min(starts)} ms > {GO_START_TOLERANCE_MS} ms)"
        )
    errors.extend(_go_meter_errors(observations))
    summary = list_index_summary(config, evidence)
    reasons = summary.get("reasons") if summary is not None else None
    if isinstance(reasons, list):
        errors.extend(f"list index: {reason}" for reason in reasons)
    return errors


def _go_cumulative_meters() -> list[tuple[str, str, dict[str, str], tuple[str, ...], bool]]:
    """``(name, kind, tags, fields, may_be_absent)`` of every cumulative meter read.

    All are published from server startup (swath v0.6.0 ``server/server.go``,
    ``server/storemeters.go``) except the per-shape overrun counter, which
    appears at its first event (``metrics/defs.go``) and is zero until then.
    """
    meters: list[tuple[str, str, dict[str, str], tuple[str, ...], bool]] = [
        (REQUEST_COUNTER, "counter", {}, ("count",), False),
        (ERROR_COUNTER, "counter", {}, ("count",), False),
        (LIST_INDEX_SKIPS_COUNTER, "counter", {}, ("count",), False),
    ]
    for reason in LIST_INDEX_DECLINE_REASONS:
        meters.append(
            (LIST_INDEX_DECLINES_COUNTER, "counter", {"reason": reason}, ("count",), False)
        )
    for shape in INJECT_SHAPES:
        tags = {"shape": shape}
        meters.append((REQUEST_LATENCY_TIMER, "timer", tags, ("count", "sum_ms"), False))
        meters.append((INJECT_OVERRUN_COUNTER, "counter", tags, ("count",), True))
    return meters


def _go_meter_errors(observations: list[tuple[str, object]]) -> list[str]:
    """Every retained scrape carries each required cumulative meter exactly once,
    well formed, and no value falls from one scrape to the next.

    This is the one meter rule for Go evidence; acceptance and the timing grade
    both receive its errors through ``go_serving_errors``.
    """
    errors: list[str] = []
    previous: dict[tuple[str, str, str], tuple[str, float]] = {}
    for phase, observation in observations:
        for name, kind, tags, fields, may_be_absent in _go_cumulative_meters():
            matches = _meter_matches(observation, name, kind, tags)
            if matches is None:
                break  # the payload itself is refused by the serving checks
            label = name + (
                "{" + ",".join(f"{k}={v}" for k, v in tags.items()) + "}" if tags else ""
            )
            if len(matches) > 1:
                errors.append(f"{phase} scrape has {len(matches)} {label} meters")
                continue
            if not matches and not may_be_absent:
                errors.append(f"{phase} scrape has no {label}")
                continue
            for field in fields:
                value = 0.0 if not matches else _finite_nonnegative(matches[0].get(field))
                # Go emits every count as an integer; only a timer's sum is fractional.
                if value is None or (field == "count" and not value.is_integer()):
                    errors.append(f"{phase} scrape's {label} {field} is malformed")
                    continue
                key = (name, ",".join(f"{k}={v}" for k, v in sorted(tags.items())), field)
                if key in previous and value < previous[key][1]:
                    errors.append(f"{label} {field} falls from {previous[key][0]} to {phase}")
                previous[key] = (phase, value)
    return errors


def _counter_errors(evidence: Mapping[str, object]) -> list[str]:
    """The request and error counters every replay server publishes from startup."""
    errors: list[str] = []
    before_requests = counter_value(evidence.get("before"), REQUEST_COUNTER)
    after_requests = counter_value(evidence.get("after"), REQUEST_COUNTER)
    if before_requests is None or after_requests is None:
        errors.append("replay request counter is missing or ambiguous")
    elif after_requests <= before_requests:
        errors.append("replay request counter did not increase during the subject interval")
    before_errors = counter_value(evidence.get("before"), ERROR_COUNTER)
    after_errors = counter_value(evidence.get("after"), ERROR_COUNTER)
    if before_errors is None or after_errors is None:
        errors.append("replay error counter is missing or ambiguous")
    elif after_errors != before_errors:
        errors.append("replay error counter changed during the subject interval")
    return errors


def replay_timing_assessment(
    config: ReplayConfig, evidence: object, *, bucket: str | None = None
) -> dict[str, object]:
    """Classify replay pressure without changing the attempt's functional verdict.

    This is a derived reporting gate over the raw meters retained in
    ``result.json``. It deliberately does not become another persisted verdict:
    historical and future evidence are classified by the same code.
    """
    assessment: dict[str, object] = {
        "gate_version": TIMING_GATE_VERSION,
        "state": INSUFFICIENT_EVIDENCE,
        "shapes": {},
        "resource": None,
        "reasons": [],
    }
    deadlines = config.backend.latency_deadlines_ms
    if deadlines is None:
        return {**assessment, "state": NOT_APPLICABLE, "reasons": []}
    if not isinstance(evidence, Mapping):
        return {**assessment, "reasons": ["replay evidence is not an object"]}

    reasons: list[str] = []
    recorded_errors = evidence.get("errors")
    if not isinstance(recorded_errors, list):
        reasons.append("replay evidence errors is not a list")
    elif recorded_errors:
        reasons.append("replay evidence records collection errors")
    # A Go server that says it served something other than the case, or whose
    # index meters contradict the request, cannot be graded at all.
    reasons.extend(go_serving_errors(config, evidence, bucket=bucket))
    # Missing, duplicated or contradictory required meters refuse the evidence
    # and therefore the grade too.
    reasons.extend(_counter_errors(evidence))

    before, after = evidence.get("before"), evidence.get("after")
    shapes: dict[str, object] = {}
    assert config.backend.latency_scale is not None
    for shape, base_deadline_ms in deadlines:
        requested_ms = served_deadline_ns(base_deadline_ms, config.backend.latency_scale) / 1e6
        tags = {"shape": shape}
        requests = _meter_delta(
            before,
            after,
            name=REQUEST_LATENCY_TIMER,
            kind="timer",
            tags=tags,
            field="count",
        )
        total_ms = _meter_delta(
            before,
            after,
            name=REQUEST_LATENCY_TIMER,
            kind="timer",
            tags=tags,
            field="sum_ms",
        )
        overruns = _meter_delta(
            before,
            after,
            name=INJECT_OVERRUN_COUNTER,
            kind="counter",
            tags=tags,
            field="count",
            # The one meter a server legitimately omits: Micrometer (Java) and
            # Go v0.6.0 (metrics/defs.go, "on first use") publish a tagged
            # overrun counter only at its first event. Absence means zero; a
            # duplicate is still refused. Every other meter read here is
            # published from startup, so its absence is missing evidence.
            absent_is_zero=True,
        )
        if requests is None or total_ms is None or overruns is None:
            reasons.append(f"{shape} request-latency meters are missing or non-monotonic")
            continue
        if requests == 0:
            continue
        if overruns > requests:
            reasons.append(f"{shape} overrun count exceeds request count")
            continue
        request_mean_ms = total_ms / requests
        shapes[shape] = {
            "requested_ms": requested_ms,
            "requests": requests,
            "request_mean_ms": request_mean_ms,
            "mean_ratio": request_mean_ms / requested_ms,
            "overruns": overruns,
            "overrun_fraction": overruns / requests,
        }
    if not shapes:
        reasons.append("injected replay attempt has no observed request shape")

    raw_resources = evidence.get("resource_samples")
    utilizations: list[float] = []
    if not isinstance(raw_resources, list):
        reasons.append("replay resource samples is not a list")
    else:
        for sample in raw_resources:
            utilization = (
                _finite_nonnegative(sample.get("server_cpuset_utilization"))
                if isinstance(sample, Mapping)
                else None
            )
            if utilization is None or utilization > 1:
                reasons.append("replay resource sample has invalid server utilization")
                break
            utilizations.append(utilization)
    high_cpu_samples = sum(value >= TIMING_GATE_HIGH_CPU for value in utilizations)
    high_cpu_fraction = high_cpu_samples / len(utilizations) if utilizations else 0.0
    resource = {
        "samples": len(utilizations),
        "high_cpu_samples": high_cpu_samples,
        "high_cpu_fraction": round(high_cpu_fraction, 6),
        "high_cpu_threshold": TIMING_GATE_HIGH_CPU,
    }
    if len(utilizations) < TIMING_GATE_MIN_RESOURCE_SAMPLES:
        reasons.append(f"replay has fewer than {TIMING_GATE_MIN_RESOURCE_SAMPLES} resource samples")

    assessment.update({"shapes": shapes, "resource": resource, "reasons": reasons})
    if reasons:
        return assessment

    capacity_failed = high_cpu_fraction >= TIMING_GATE_SUSTAINED_CPU_FRACTION or any(
        isinstance(shape, Mapping)
        and (
            float(shape["overrun_fraction"]) > TIMING_GATE_FAILED_OVERRUN_FRACTION
            or float(shape["mean_ratio"]) > TIMING_GATE_FAILED_MEAN_RATIO
        )
        for shape in shapes.values()
    )
    timing_valid = high_cpu_fraction < TIMING_GATE_SUSTAINED_CPU_FRACTION and all(
        isinstance(shape, Mapping)
        and float(shape["overrun_fraction"]) < TIMING_GATE_VALID_OVERRUN_FRACTION
        and float(shape["mean_ratio"]) <= TIMING_GATE_VALID_MEAN_RATIO
        for shape in shapes.values()
    )
    assessment["state"] = (
        CAPACITY_FAILED if capacity_failed else TIMING_VALID if timing_valid else PRESSURE_DEGRADED
    )
    return assessment


def _gauge(observation: object, name: str, tags: Mapping[str, str]) -> int | float | None:
    meter = _meter(observation, name, "gauge", tags)
    value = _finite_nonnegative(meter.get("value") if meter is not None else None)
    if value is None:
        return None
    return int(value) if value.is_integer() else value


def _index_startup(observation: object) -> dict[str, object] | None:
    """The startup-fixed index meters of one scrape, or ``None`` if any is missing."""
    build: dict[str, object] = {}
    for field, name, tags in LIST_INDEX_BUILD_GAUGES:
        value = _gauge(observation, name, tags)
        if value is None:
            return None
        build[field] = value
    latency = _meter(observation, LIST_INDEX_BUILD_LATENCY_TIMER, "timer", {})
    recorded = _finite_nonnegative(latency.get("count") if latency is not None else None)
    total_ms = _finite_nonnegative(latency.get("sum_ms") if latency is not None else None)
    if recorded is None or total_ms is None or not recorded.is_integer():
        return None
    build["builds_recorded"] = int(recorded)
    build["sum_ms"] = total_ms
    changes = _meter_matches(observation, LIST_INDEX_MAX_CHANGES_GAUGE, "gauge", {})
    if changes:
        value = _gauge(observation, LIST_INDEX_MAX_CHANGES_GAUGE, {})
        if value is None:
            return None
        build["max_changes_per_page"] = value
    return build


def list_index_summary(config: ReplayConfig, evidence: object) -> dict[str, object] | None:
    """The Go server's listing index as the retained raw meters show it.

    Derived, like the timing assessment, from the observations the worker
    already keeps; never persisted as a verdict. The build gauges and build
    timer are fixed at server startup (swath v0.6.0
    ``server/storemeters.go`` ``initListIndexMeters``), so every scrape must
    carry them, and carry the same values; skips and declines are published
    from startup and read as deltas over the subject run. ``None`` for the Java
    server, which has no listing index.

    The build timer records a failed build as well as a completed one, but a
    failed build clears its retained gauges (seekparquet go v0.5.0
    ``BuildListIndex``), so positive indexed groups, entries or bytes, or a skip
    taken through the index, prove the build succeeded (``index_in_use``). All
    zeros after a build are inconclusive (``build_ran``): built empty or failed
    is on the server's ``list_index`` stderr line, which reaches the job's Cloud
    Logging and not the worker. ``reasons`` lists only contradictions the
    meters prove.
    """
    if not config.backend.is_go:
        return None
    observations: list[tuple[str, object]] = [("before", None), ("after", None)]
    if isinstance(evidence, Mapping):
        observations, _ = _go_observations(evidence)
    before, after = observations[0][1], observations[-1][1]
    reasons: list[str] = []
    startups = [(phase, _index_startup(observation)) for phase, observation in observations]
    missing = [phase for phase, startup in startups if startup is None]
    if missing:
        reasons.append(f"list-index build meters are missing in {', '.join(missing)}")
    distinct = {
        tuple(sorted(startup.items())) for _phase, startup in startups if startup is not None
    }
    if len(distinct) > 1:
        reasons.append("list-index build meters change between scrapes")
    build = dict(startups[0][1] or {})
    total_ms = build.pop("sum_ms", None)
    recorded = build.get("builds_recorded")
    build["seconds"] = (
        round(float(total_ms) / 1000, 6) if recorded == 1 and isinstance(total_ms, float) else None
    )
    skips = _meter_delta(
        before, after, name=LIST_INDEX_SKIPS_COUNTER, kind="counter", tags={}, field="count"
    )
    declines = {
        reason: _meter_delta(
            before,
            after,
            name=LIST_INDEX_DECLINES_COUNTER,
            kind="counter",
            tags={"reason": reason},
            field="count",
        )
        for reason in LIST_INDEX_DECLINE_REASONS
    }
    interval: dict[str, object] = {"skips": skips, "declines": declines}
    if skips is None or any(value is None for value in declines.values()):
        reasons.append("list-index skip or decline counters are missing or non-monotonic")
    requested_max = config.allocation.replay_list_index_max_bytes
    seekparquet = config.backend.fixture_layout == FIXTURE_LAYOUT_SEEKPARQUET
    expects_build = config.list_index_requested and seekparquet
    if not missing:
        if expects_build and recorded != 1:
            reasons.append("list index was requested over a SeekParquet dataset but no build ran")
        elif not expects_build:
            # Off, or a Java-era fixture: the server builds nothing, so every
            # build gauge is zero and no rollup can skip through an index.
            if recorded != 0:
                reasons.append("the server recorded a list-index build that was not requested")
            if any(build[field] != 0 for field, _name, _tags in LIST_INDEX_BUILD_GAUGES) or (
                build.get("max_changes_per_page", 0) != 0
            ):
                reasons.append("list-index build gauges are not zero without a build")
            counted = [
                _finite_nonnegative(meter.get("count"))
                for _phase, observation in observations
                for name, tags in [(LIST_INDEX_SKIPS_COUNTER, {})]
                + [(LIST_INDEX_DECLINES_COUNTER, {"reason": r}) for r in LIST_INDEX_DECLINE_REASONS]
                for meter in (_meter_matches(observation, name, "counter", tags) or [])
            ]
            if any(value != 0 for value in counted):
                reasons.append("the server reports index skips or declines without an index")
        else:
            budget = GO_DEFAULT_LIST_INDEX_MAX_BYTES if requested_max is None else requested_max
            if build["max_bytes"] != budget:
                reasons.append(
                    f"list-index max_bytes is {build['max_bytes']}, the case's budget is {budget}"
                )
            requested_changes = config.allocation.replay_list_index_max_changes_per_page
            if "max_changes_per_page" in build:
                cap = (
                    GO_DEFAULT_LIST_INDEX_MAX_CHANGES_PER_PAGE
                    if requested_changes is None
                    else requested_changes
                )
                if build["max_changes_per_page"] != cap:
                    reasons.append(
                        f"list-index max_changes_per_page is {build['max_changes_per_page']}, "
                        f"the case asked {cap}"
                    )
    # An image whose entry takes the cap publishes its gauge from startup, set
    # or not; only a server that predates it (v0.6.0) may lack it.
    image = APPROVED_GO_REPLAY_IMAGES.get(config.backend.server_image_uri.rpartition("@")[2])
    takes_cap = image is not None and GO_REPLAY_OPTION_MAX_CHANGES in image.options
    if (
        not missing
        and (takes_cap or config.allocation.replay_list_index_max_changes_per_page is not None)
        and "max_changes_per_page" not in build
    ):
        reasons.append(
            "the server reports no max_changes_per_page gauge, which its image publishes"
            if takes_cap
            else "the server reports no max_changes_per_page gauge for a case that set it"
        )
    outcome: str | None = None
    if not reasons:
        # A failed build clears its retained gauges (seekparquet go v0.5.0
        # ``BuildListIndex`` zeroes groups indexed, entries and bytes on error),
        # so a positive one, or a skip taken through the index, proves it built.
        retained = any(build.get(field) for field in ("groups_indexed", "entries", "bytes"))
        outcome = (
            (LIST_INDEX_IN_USE if retained or (skips or 0) > 0 else LIST_INDEX_BUILD_RAN)
            if expects_build
            else LIST_INDEX_UNSUPPORTED
            if config.list_index_requested
            else LIST_INDEX_OFF
        )
    return {
        "requested": {
            "enabled": config.list_index_requested,
            "max_bytes": requested_max,
            "seekparquet": seekparquet,
        },
        # What happened, in one word: the request alone reads "enabled" for a
        # Java-era fixture the server can build no index over.
        "outcome": outcome,
        "outcome_detail": LIST_INDEX_OUTCOME_DETAIL.get(outcome or "", LIST_INDEX_NO_OUTCOME),
        "build": build,
        "interval": interval,
        "reasons": reasons,
        "provenance": (
            "replay /metrics swath.replay.delimiter.index.* meters in replay_evidence; "
            "whether a build that ran succeeded is on the server's list_index line "
            "in the job's Cloud Logging"
        ),
    }


def _host_value(observation: object, path: Sequence[str]) -> object:
    value = observation
    for key in path:
        value = value.get(key) if isinstance(value, Mapping) else None
    return value


def _host_int(observation: object, *path: str) -> int | None:
    return _nonnegative_int(_host_value(observation, path))


def _host_float(observation: object, *path: str) -> float | None:
    return _finite_nonnegative(_host_value(observation, path))


def _maximum(values: Iterable[int | float | None]) -> int | float | None:
    present = [value for value in values if value is not None]
    return max(present) if present else None


def _series_growth(values: Sequence[int | None]) -> int | None:
    """A cumulative counter's change over a series of readings, first to last.

    ``None`` unless both ends were read and no reading falls below the one
    before it: a counter that went backwards was reset or replaced, and its
    endpoints no longer measure the interval.
    """
    present = [value for value in values if value is not None]
    if not values or values[0] is None or values[-1] is None:
        return None
    if any(later < earlier for earlier, later in itertools.pairwise(present)):
        return None
    return present[-1] - present[0]


_DOCKER_SCOPE = re.compile(r"docker-([0-9a-f]{64})\.scope")
_REASON_CODES = frozenset(
    {
        "no_cgroup_tree",
        "no_host_mount",
        "no_match",
        "limits_mismatch",
        "limits_unreadable",
        "unreadable_cgroups",
        "search_truncated",
        "several_matches",
    }
)
_HOST_CHECKS = frozenset({"cpuset_cpus_effective", "memory_max", "memory_swap_max_zero"})


def _opaque_cgroup(path: object) -> str | None:
    """A path-free name for a matched cgroup: a Docker scope's id cut to 12, else a digest.

    The raw path stays in the restricted evidence record; nothing a summary
    publishes names the host's other scopes or its layout.
    """
    if not isinstance(path, str):
        return None
    match = _DOCKER_SCOPE.fullmatch(path.rsplit("/", 1)[-1])
    if match is not None:
        return f"docker-{match.group(1)[:12]}"
    return "cgroup-" + hashlib.sha256(path.encode()).hexdigest()[:12]


def _lookup_source(lookup: object) -> dict[str, object] | None:
    """The server cgroup lookup as a summary may publish it: codes and ids, no text or paths."""
    if not isinstance(lookup, Mapping):
        return None
    state = lookup.get("state")
    if state == "unverified":
        checks = lookup.get("corroborated")
        return {
            "match": _opaque_cgroup(lookup.get("path")),
            "corroborated": sorted(
                check
                for check in (checks if isinstance(checks, list) else [])
                if check in _HOST_CHECKS
            ),
        }
    code = lookup.get("reason_code")
    source: dict[str, object] = {"reason_code": code if code in _REASON_CODES else "unknown"}
    failed = lookup.get("failed_checks")
    if isinstance(failed, list):
        source["failed_checks"] = sorted(check for check in failed if check in _HOST_CHECKS)
    paths = lookup.get("paths")
    if state == "ambiguous" and isinstance(paths, list):
        source["candidates"] = len(paths)
    return source


def host_resource_summary(evidence: object) -> dict[str, object] | None:
    """What the worker's host observations say about the shared VM, summarised.

    Evidence beside the timing grade, never an input to it or to any refusal.
    ``None`` for evidence with no ``host`` record -- every attempt from before
    the worker took one -- so an older attempt reads exactly as it did.

    ``server_memory`` comes from the server container's cgroup when one was
    matched (``cgroup`` is the match state; ``source`` is path-free: an opaque
    match id and the checks it passed, or a reason code). Interval totals need
    a ``start`` taken before launch and an ``end``; a late start or a missing
    end withholds them and ``incomplete`` says why. Maxima and the peak use
    every valid reading, a late start included. ``peak_bytes`` is the largest
    ``memory.peak`` read: the cgroup's lifetime high-water charge, from fixture
    load and warm-up on, including page cache and kernel memory charged to it --
    not a minimum safe limit. ``peak_coverage`` says whether the last read
    reached the end of the attempt. ``max_current_bytes`` is the largest
    ten-second ``memory.current``; ``oom_kills`` the change in ``oom_kill``
    over the interval, as every version has defined it (from version 2 the
    server's cgroup is found after the first reading, so it is usually
    ``None`` there). Version 2 adds ``oom_kills_lifetime``, the cgroup's
    lifetime ``oom_kill`` count, with ``oom_kills_lifetime_coverage`` decided by
    the final reading as for the peak. ``interval_coverage`` says what span the
    interval totals cover: from the first valid pre-launch reading through the
    final reading, which may include untimed setup partly, wholly or not at all;
    ``first_reading`` gives that reading's time after the collector started
    and before launch, so a reader can tell which. Only an absent version is
    read as version 1; an unknown or malformed one is reported as unsupported.

    ``host_residual_estimate_max_bytes`` is a sampled host residual estimate,
    not a bound on anything: host memory in use (``MemTotal - MemAvailable``)
    less the subject container's anonymous memory, at its largest over the
    observations that read all three. ``MemAvailable`` is the kernel's estimate
    and counts reclaimable cache (the server's fixture pages among it) as
    available, so the figure must not be used to size the server.

    Pressure maxima are the kernel's ``avg10``/``avg60`` stall percentages over
    every observation; stall and disk totals are cumulative counters' change
    from the first observation to the last, ``None`` if a counter fell or a
    disk's ``major:minor`` changed in between.
    """
    if not isinstance(evidence, Mapping):
        return None
    host = evidence.get("host")
    if not isinstance(host, Mapping):
        return None
    start, end = host.get("start"), host.get("end")
    samples = host.get("samples")
    observations: list[Mapping[str, object]] = [
        observation
        for observation in (
            start,
            host.get("late_start"),
            *(samples if isinstance(samples, list) else ()),
            end,
        )
        if isinstance(observation, Mapping)
    ]
    # Two uses, kept apart. Every valid reading, a late first one included,
    # feeds maxima and the peak. Interval totals run only between endpoints:
    # a start taken before launch and the end; an absent endpoint is absent,
    # never a late start or the last sample standing in for it.
    series = [start, *(samples if isinstance(samples, list) else ()), end]
    lookup = host.get("server_cgroup")
    residuals: list[int] = []
    for observation in observations:
        total = _host_int(observation, "mem_total_kb")
        available = _host_int(observation, "mem_available_kb")
        anon = _host_int(observation, "subject_anon_bytes")
        if total is None or available is None or anon is None or available > total:
            continue
        residual = (total - available) * 1024 - anon
        if residual >= 0:
            residuals.append(residual)
    pressure: dict[str, object] = {}
    for resource in ("io", "memory"):
        summary: dict[str, object] = {}
        for kind in ("some", "full"):
            for window in ("avg10", "avg60"):
                averages = [
                    _host_float(observation, "pressure", resource, kind, window)
                    for observation in observations
                ]
                # A percentage past 100 is not a reading; drop it, never cap it.
                summary[f"{kind}_{window}_max"] = _maximum(
                    value for value in averages if value is not None and value <= 100
                )
            summary[f"{kind}_stall_us"] = _series_growth(
                [_host_int(item, "pressure", resource, kind, "total_us") for item in series]
            )
        pressure[resource] = summary
    disks: dict[str, object] = {}
    start_disks = _host_value(start, ("disks",))
    if isinstance(start_disks, Mapping):
        for name in sorted(map(str, start_disks)):
            devices = {_host_value(item, ("disks", name, "device")) for item in series}
            moved: dict[str, object] = {"device": _host_value(start, ("disks", name, "device"))}
            for field, counter in (
                ("read_bytes", "sectors_read"),
                ("written_bytes", "sectors_written"),
            ):
                sectors = (
                    _series_growth([_host_int(item, "disks", name, counter) for item in series])
                    if len(devices) == 1
                    else None
                )
                # /proc/diskstats counts 512-byte sectors whatever the device's own.
                moved[field] = None if sectors is None else sectors * 512
            disks[name] = moved
    state = lookup.get("state") if isinstance(lookup, Mapping) else None
    source = _lookup_source(lookup)
    # Only an absent version is historical (version 1, written before the
    # field existed); any other value this reader does not know is said to be
    # unsupported rather than read as some version's coverage.
    raw_version = host.get("version", 1)
    version = (
        raw_version
        if isinstance(raw_version, int)
        and not isinstance(raw_version, bool)
        and raw_version in HOST_INTERVAL_COVERAGE
        else None
    )
    # When the first valid pre-launch reading was taken: seconds after the
    # collector started (at worker start, from version 2) and before launch.
    start_at = _host_float(start, "elapsed_s")
    launch_at = _host_float(host.get("launch"), "elapsed_s")
    first_reading = {
        "after_collector_start_s": start_at,
        "before_launch_s": (
            round(launch_at - start_at, 3)
            if start_at is not None and launch_at is not None
            else None
        ),
    }
    peaks = [_host_int(item, "server_memory", "peak_bytes") for item in observations]
    if not any(value is not None for value in peaks):
        coverage = None
    elif _host_int(end, "server_memory", "peak_bytes") is not None:
        coverage = "complete"
    else:
        # memory.peak only rises, so an earlier read is a valid floor of it.
        coverage = "incomplete: the final read failed or is missing; peak_bytes ends earlier"
    server_memory: dict[str, object] = {}
    if version is not None and version >= 2:
        # A lifetime count, like the peak: the largest the cgroup reported,
        # and whether the final reading had it.
        kills = [_host_int(item, "server_memory", "oom_kill") for item in observations]
        server_memory["oom_kills_lifetime"] = _maximum(kills)
        server_memory["oom_kills_lifetime_coverage"] = (
            None
            if not any(value is not None for value in kills)
            else "complete"
            if _host_int(end, "server_memory", "oom_kill") is not None
            else "incomplete: the final read failed or is missing; the count ends earlier"
        )
    return {
        "observations": len(observations),
        "incomplete": host.get("incomplete"),
        "server_memory": {
            "cgroup": state,
            "source": source,
            "peak_bytes": _maximum(peaks),
            "peak_coverage": coverage,
            "max_current_bytes": _maximum(
                _host_int(observation, "server_memory", "current_bytes")
                for observation in observations
            ),
            # The interval's change, as every version defines it.
            "oom_kills": _series_growth(
                [_host_int(item, "server_memory", "oom_kill") for item in series]
            ),
            **server_memory,
        },
        "interval_coverage": (
            HOST_INTERVAL_COVERAGE[version]
            if version is not None
            else "unsupported host evidence version; coverage not stated"
        ),
        "first_reading": first_reading,
        "host_residual_estimate_max_bytes": max(residuals) if residuals else None,
        "pressure": pressure,
        "disks": disks,
        "provenance": (
            "worker host observations in replay_evidence.host: /proc/meminfo, "
            "/proc/pressure/{io,memory}, /proc/diskstats, the subject container's cgroup "
            "memory.stat, and the matched server cgroup under the host cgroup mount"
        ),
    }


def evidence_errors(
    config: ReplayConfig, evidence: object, *, purpose: str, bucket: str | None = None
) -> tuple[str, ...]:
    """Return every reason raw replay evidence cannot support this attempt.

    This is the one acceptance rule shared by the worker and readers. Raw
    observations remain raw; the returned reasons are derived and need not be
    persisted as a second verdict protocol.
    """
    if not isinstance(evidence, Mapping):
        return ("replay_evidence is not an object",)
    errors: list[str] = []
    readiness = evidence.get("readiness")
    if not isinstance(readiness, Mapping) or readiness.get("state") != "ready":
        errors.append("replay server was not ready before timing")
    recorded_errors = evidence.get("errors")
    if not isinstance(recorded_errors, list):
        errors.append("replay evidence errors is not a list")
    elif recorded_errors:
        errors.append("replay evidence records collection errors")
    errors.extend(go_serving_errors(config, evidence, bucket=bucket))
    errors.extend(_counter_errors(evidence))

    if purpose == "measurement" and config.capacity_status == "calibrated":
        samples = evidence.get("samples")
        resources = evidence.get("resource_samples")
        if not isinstance(samples, list) or not samples:
            errors.append("calibrated replay measurement has no interval metrics sample")
        legacy_server = format_cpuset(range(config.allocation.replay_vcpus))
        legacy_subject = format_cpuset(
            range(
                config.allocation.replay_vcpus,
                config.allocation.replay_vcpus + config.allocation.subject_vcpus,
            )
        )
        if not isinstance(resources, list) or not any(
            isinstance(sample, Mapping)
            and _resource_sample_matches_allocation(
                config.allocation,
                sample,
                legacy_server=legacy_server,
                legacy_subject=legacy_subject,
            )
            for sample in resources
        ):
            errors.append("calibrated replay measurement has no matching cpuset resource sample")
    return tuple(errors)


def replay_refusals(
    document: str | Mapping[str, object] | ReplayConfig,
    evidence: object,
    *,
    purpose: str,
    bucket: str | None = None,
) -> tuple[str, ...]:
    """Parse recorded replay intent and return its evidence refusals."""
    config = document if isinstance(document, ReplayConfig) else parse_document(document)
    return evidence_errors(config, evidence, purpose=purpose, bucket=bucket)


def fixture_layout(uri: str) -> str:
    """``seekparquet`` for a dataset named by its ``manifest.json``, else ``parts``."""
    if uri.endswith("/" + SEEKPARQUET_MANIFEST_NAME):
        return FIXTURE_LAYOUT_SEEKPARQUET
    return FIXTURE_LAYOUT_PARTS


def fixture_root(uri: str) -> str:
    """The directory a staged fixture's objects and companions live in, with a trailing slash.

    For Java-era parts it is the parts' parent; for a SeekParquet dataset it is
    the dataset root that holds ``manifest.json`` and ``data/``.
    """
    if fixture_layout(uri) == FIXTURE_LAYOUT_SEEKPARQUET:
        return uri.removesuffix(SEEKPARQUET_MANIFEST_NAME)
    parent, separator, _leaf = uri.rpartition("/")
    if not separator:
        raise ReplayError("replay fixture_uri has no parent directory")
    return parent + "/"


def _valid_fixture_uri(uri: object) -> bool:
    if (
        not isinstance(uri, str)
        or not uri.startswith("gs://")
        or any(character.isspace() for character in uri)
    ):
        return False
    pattern_meta = {character for character in uri if character in _GCS_PATTERN_META}
    if fixture_layout(uri) == FIXTURE_LAYOUT_SEEKPARQUET:
        # One dataset root below a bucket: no wildcard, no empty or dot segment.
        root = uri.removeprefix("gs://").removesuffix("/" + SEEKPARQUET_MANIFEST_NAME)
        segments = root.split("/")
        return (
            not pattern_meta
            and len(segments) >= 2
            and all(segment not in ("", ".", "..") for segment in segments)
        )
    if not uri.endswith(".parquet"):
        return False
    return not pattern_meta or (
        pattern_meta == {"*"} and uri.count("*") == 1 and uri.endswith("/part-*.parquet")
    )


def parse_backend(value: object) -> ReplayBackend:
    if not isinstance(value, Mapping):
        raise ReplayError("replay backend is not an object")
    allowed = {*REPLAY_BLOCK_FIELDS, *REPLAY_FIXTURE_FIELDS, *REPLAY_OPTIONAL_FIELDS}
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ReplayError(f"replay backend has unknown field(s): {', '.join(map(str, unknown))}")
    warmup = parse_warmup(value.get("warmup"))
    missing = sorted(set(REPLAY_BLOCK_FIELDS) - set(value))
    if missing:
        raise ReplayError(f"replay backend is missing {', '.join(missing)}")
    image = value.get("server_image_uri")
    if not isinstance(image, str) or _PINNED_IMAGE_RE.fullmatch(image) is None:
        raise ReplayError("replay server_image_uri is not digest-pinned")
    fixture_sha256 = value.get("fixture_sha256")
    fixture_uri = value.get("fixture_uri")
    if not isinstance(fixture_sha256, str) or _HEX64_RE.fullmatch(fixture_sha256) is None:
        raise ReplayError("replay fixture_sha256 is not a sha256 digest")
    if fixture_uri is not None and not _valid_fixture_uri(fixture_uri):
        raise ReplayError(
            "replay fixture_uri must name one exact gs://*.parquet object, one bounded "
            "gs://.../part-*.parquet set, or one SeekParquet dataset's gs://.../manifest.json"
        )
    mode = value.get("serving_mode")
    if mode not in SERVING_MODES:
        raise ReplayError(f"replay serving_mode must be one of {', '.join(SERVING_MODES)}")
    implementation = value.get("server_implementation")
    if "server_implementation" in value and implementation not in SERVER_IMPLEMENTATIONS:
        raise ReplayError("replay server_implementation must be 'go'; omit it for the Java server")
    if implementation == GO_SERVER:
        if mode != "sorted":
            raise ReplayError("Go replay serves only sorted fixtures")
        if fixture_uri is None:
            # The released Go image is the binary alone: no fixture is bundled.
            raise ReplayError("Go replay requires a staged fixture_uri")
    head_object = value.get("head_object")
    if "head_object" in value:
        if head_object is not True:
            raise ReplayError("replay head_object must be true; omit it for a server without HEAD")
        if implementation != GO_SERVER:
            raise ReplayError("replay head_object requires Go replay")
    latency = value.get("latency_model")
    if latency == "none":
        return ReplayBackend(
            server_image_uri=image,
            fixture_sha256=fixture_sha256,
            fixture_uri=fixture_uri,
            serving_mode=mode,
            latency_deadlines_ms=None,
            latency_scale=None,
            latency_jitter=None,
            warmup=warmup,
            server_implementation=implementation,
            head_object=head_object is True,
        )
    if not isinstance(latency, Mapping) or set(latency) != set(LATENCY_MODEL_FIELDS):
        raise ReplayError("replay latency_model has invalid fields")
    profile = latency.get("deadlines_ms")
    if not isinstance(profile, Mapping):
        raise ReplayError("replay latency_model.deadlines_ms has invalid shapes")
    head_deadline: int | None = None
    if HEAD_OBJECT_SHAPE in profile:
        # The server refuses a head_object latency without --head-object.
        if head_object is not True:
            raise ReplayError(
                "replay latency_model.deadlines_ms.head_object needs head_object: true"
            )
        head_deadline = profile[HEAD_OBJECT_SHAPE]
        if (
            isinstance(head_deadline, bool)
            or not isinstance(head_deadline, int)
            or head_deadline < 0
        ):
            raise ReplayError(
                "replay head_object deadline must be a non-negative integer (0 for none)"
            )
        profile = {key: item for key, item in profile.items() if key != HEAD_OBJECT_SHAPE}
    elif head_object is True:
        # The server refuses --head-object with an injected profile that names no
        # head_object deadline: there is no default, so the plan states one.
        raise ReplayError(
            "replay head_object with latency injection needs "
            "latency_model.deadlines_ms.head_object (0 for none); the server will not "
            "start without one"
        )
    if set(map(str, profile)) != set(INJECT_SHAPES):
        raise ReplayError("replay latency_model.deadlines_ms has invalid shapes")
    deadlines = tuple(
        (shape, _positive(profile[shape], f"latency deadline {shape}")) for shape in INJECT_SHAPES
    )
    scale = _as_float(latency.get("scale"))
    if scale is None or scale <= 0:
        raise ReplayError("replay latency_model.scale must be finite and positive")
    checked = list(deadlines)
    if head_deadline:
        # 0 asks for no HEAD delay; any other HEAD deadline meets the same floor.
        checked.append((HEAD_OBJECT_SHAPE, head_deadline))
    for shape, deadline in checked:
        # The server divides by the scale; a hold under a millisecond is no
        # treatment, and one that truncates to zero injects nothing at all.
        if served_deadline_ns(deadline, float(scale)) < 1_000_000:
            raise ReplayError(
                f"replay {shape} deadline {deadline} ms at scale {scale} is served as under 1 ms"
            )
    if latency.get("jitter") != "none":
        raise ReplayError("replay latency_model.jitter must be 'none'")
    return ReplayBackend(
        server_image_uri=image,
        fixture_sha256=fixture_sha256,
        fixture_uri=fixture_uri,
        serving_mode=mode,
        latency_deadlines_ms=deadlines,
        latency_scale=float(scale),
        latency_jitter="none",
        warmup=warmup,
        server_implementation=implementation,
        head_object=head_object is True,
        head_object_deadline_ms=head_deadline,
    )


def parse_warmup(value: object) -> tuple[tuple[str, int], ...] | None:
    """Parse the optional declared warm-up the worker drives before the subject clock starts.

    The request counts are issued against the replay endpoint after readiness and before the
    ``before`` metrics snapshot, so they warm the server's JIT, reader pools, and page indexes
    without entering any treatment meter. ``structure_probes`` walk the fixture's delimiter tree
    breadth-first from the root; ``pivot_probes`` and ``worker_pages`` use keys that walk returned
    as ``start-after`` anchors.
    """
    if value is None:
        return None
    if not isinstance(value, Mapping) or set(map(str, value)) != set(WARMUP_FIELDS):
        raise ReplayError(f"replay warmup must contain exactly {', '.join(WARMUP_FIELDS)}")
    counts: list[tuple[str, int]] = []
    for name in WARMUP_COUNT_FIELDS:
        count = value[name]
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise ReplayError(f"replay warmup {name} must be a non-negative integer")
        counts.append((name, count))
    if all(count == 0 for _, count in counts):
        raise ReplayError("replay warmup must request at least one request; omit it for none")
    counts.append(("in_flight", _positive(value["in_flight"], "replay warmup in_flight")))
    return tuple(counts)


def parse_allocation(value: object) -> ReplayAllocation:
    if not isinstance(value, Mapping) or not (
        set(REPLAY_FIELDS) <= set(value) <= {*REPLAY_FIELDS, *REPLAY_OPTIONAL_ALLOCATION_FIELDS}
    ):
        raise ReplayError("replay allocation has invalid fields")
    integers = {field: _positive(value[field], field) for field in REPLAY_INTEGER_FIELDS}
    optional = {
        field: _positive(value[field], field)
        for field in REPLAY_OPTIONAL_INTEGER_FIELDS
        if field in value
    }
    for field in ("replay_prefetch", *REPLAY_OPTIONAL_BOOLEAN_FIELDS):
        if field in value and not isinstance(value[field], bool):
            raise ReplayError(f"{field} must be a boolean")
    if integers["replay_heap_percent"] > 100:
        raise ReplayError("replay_heap_percent must be between 1 and 100")
    return ReplayAllocation(
        **integers,
        **optional,
        replay_prefetch=value["replay_prefetch"],
        replay_list_index=value.get("replay_list_index"),
    )


def parse_document(raw: str | Mapping[str, object]) -> ReplayConfig:
    try:
        value: object = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except json.JSONDecodeError as exc:
        raise ReplayError("replay document is not JSON") from exc
    if not isinstance(value, Mapping) or set(value) != {"backend", "allocation", "capacity_status"}:
        raise ReplayError("replay document has invalid fields")
    capacity_status = value["capacity_status"]
    if capacity_status not in CAPACITY_STATUSES:
        raise ReplayError(f"replay capacity_status must be one of {', '.join(CAPACITY_STATUSES)}")
    config = ReplayConfig(
        parse_backend(value["backend"]), parse_allocation(value["allocation"]), capacity_status
    )
    if isinstance(raw, str) and raw != config.canonical_json():
        raise ReplayError("replay document is not canonical JSON")
    return config


def parse_plan(value: object) -> ReplayPlan:
    if not isinstance(value, Mapping):
        raise ReplayError("replay plan block is not an object")
    allowed = {
        *REPLAY_BLOCK_FIELDS,
        *REPLAY_FIXTURE_FIELDS,
        *REPLAY_OPTIONAL_FIELDS,
        "capacity_status",
    }
    required = {*REPLAY_BLOCK_FIELDS, "capacity_status"}
    if set(value) - allowed or required - set(value):
        unknown = sorted(set(value) - allowed)
        missing = sorted(required - set(value))
        detail = []
        if unknown:
            detail.append(f"unknown field(s): {', '.join(map(str, unknown))}")
        if missing:
            detail.append(f"missing field(s): {', '.join(missing)}")
        raise ReplayError("replay plan block has " + "; ".join(detail))
    status = value["capacity_status"]
    if status not in CAPACITY_STATUSES:
        raise ReplayError(f"replay capacity_status must be one of {', '.join(CAPACITY_STATUSES)}")
    return ReplayPlan(
        parse_backend(
            {
                field: value[field]
                for field in allowed
                if field in value and field != "capacity_status"
            }
        ),
        status,
    )


def make_config(plan: ReplayPlan, values: Mapping[str, object]) -> ReplayConfig:
    config = ReplayConfig(
        backend=plan.backend,
        allocation=parse_allocation(values),
        capacity_status=plan.capacity_status,
    )
    # A plan cannot ask its image for an option the image does not take.
    require_image_supports(config)
    return config


def allocation_summary(
    config: ReplayConfig,
    *,
    box_vcpus: int,
    box_memory_gb: int,
    container_memory_gb: int | None,
) -> ReplayAllocationSummary:
    """Refuse impossible sidecar allocation and derive the unowned host remainder."""
    allocation = config.allocation
    host_vcpus = box_vcpus - allocation.replay_vcpus - allocation.subject_vcpus
    if host_vcpus < 1:
        raise ReplayError("replay and subject cpusets leave no host CPU remainder")
    memory_outside_replay = box_memory_gb - allocation.replay_memory_gb
    if memory_outside_replay < 1:
        raise ReplayError("replay memory ceiling leaves no memory outside the sidecar")
    host_memory = (
        None if container_memory_gb is None else memory_outside_replay - container_memory_gb
    )
    if host_memory is not None and host_memory < 1:
        raise ReplayError("replay and subject memory ceilings leave no host memory headroom")
    server_cpus, subject_cpus = allocation_cpu_sets(allocation, box_vcpus=box_vcpus)
    return ReplayAllocationSummary(
        server_cpuset=format_cpuset(server_cpus),
        subject_cpuset=format_cpuset(subject_cpus),
        host_vcpus=host_vcpus,
        host_memory_headroom_gb=host_memory,
    )


def allocation_cpu_sets(
    allocation: ReplayAllocation, *, box_vcpus: int
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Allocate whole N4 physical cores to replay and subject where possible.

    GCP Batch exposes N4 SMT siblings in two equal logical-CPU halves (for
    example 0,16 on n4-highcpu-32). Contiguous first-half/second-half cpusets
    therefore colocate the two controlled processes on the same physical cores.
    Each group receives both threads of consecutive cores; an odd requested
    count receives one thread of its final core, whose sibling is not assigned
    to the other controlled group.
    """
    if box_vcpus < 2 or box_vcpus % 2:
        raise ReplayError("replay CPU isolation requires an even N4 vCPU count")
    sibling_stride = box_vcpus // 2

    def group(start_core: int, count: int) -> tuple[tuple[int, ...], int]:
        whole_cores, odd_thread = divmod(count, 2)
        cores_used = whole_cores + odd_thread
        if start_core + cores_used > sibling_stride:
            raise ReplayError("replay and subject allocations exceed the N4 physical cores")
        first_threads = list(range(start_core, start_core + whole_cores))
        cpus = first_threads + [cpu + sibling_stride for cpu in first_threads]
        if odd_thread:
            cpus.append(start_core + whole_cores)
        return tuple(sorted(cpus)), start_core + cores_used

    server_cpus, next_core = group(0, allocation.replay_vcpus)
    subject_cpus, _ = group(next_core, allocation.subject_vcpus)
    return server_cpus, subject_cpus


def _resource_sample_matches_allocation(
    allocation: ReplayAllocation,
    sample: Mapping[str, object],
    *,
    legacy_server: str,
    legacy_subject: str,
) -> bool:
    box_vcpus = sample.get("box_vcpus")
    if isinstance(box_vcpus, int) and not isinstance(box_vcpus, bool):
        try:
            server, subject = allocation_cpu_sets(allocation, box_vcpus=box_vcpus)
        except ReplayError:
            return False
        return sample.get("server_cpuset") == format_cpuset(server) and sample.get(
            "subject_cpuset"
        ) == format_cpuset(subject)
    # Receipts written before topology-aware allocation did not retain the box
    # width. Continue to read those historical resource samples; new samples
    # always carry box_vcpus and must match the topology-aware allocation above.
    return (
        sample.get("server_cpuset") == legacy_server
        and sample.get("subject_cpuset") == legacy_subject
    )


def format_cpuset(cpus: Iterable[int]) -> str:
    """Render a cpuset as the compact ``N,M-K`` string docker/the sampler expect.

    Public and shared: evidence_errors above and replay_runtime's resource
    sampler both format a cpuset from the same allocation, and a divergence
    between two copies would silently refuse every calibrated measurement.
    """
    ordered = sorted(set(cpus))
    if not ordered:
        raise ReplayError("cpuset cannot be empty")
    ranges: list[str] = []
    start = previous = ordered[0]
    for cpu in ordered[1:]:
        if cpu == previous + 1:
            previous = cpu
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = cpu
    ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(ranges)
