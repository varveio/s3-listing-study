"""Project the private campaign ledger into one public, allowlisted release.

The private ledger carries the estate this study runs on -- service accounts,
secret resources, provider job names, full provider request JSON, executor
environment, and the result-store prefixes evidence lands under. None of that is
a result, and publishing the ledger would publish all of it. So this exporter
never serializes a ledger row: it *constructs* a public row field by field and
then refuses to emit anything whose key path is not in :data:`ALLOWLIST` or
whose rendered text matches a forbidden pattern. A deny-list applied after
serialization fails open the day a column is added; an allow-list fails closed.

Binding and classification are not reimplemented here. :mod:`benchmark.report`
already binds a ledger row to its `result.json`, refuses evidence whose recorded
identity disagrees with the row, attaches preparation chains, and classifies
replay capacity and delivered timing treatment. This module calls
`report.report_rows` and projects what comes back, so a public row cannot claim
a health the campaign reporting path would not.

Release facts -- status, claim ceiling, what is included, plan attribution --
live in `benchmark/publication/<release>.yaml`, not in this file.

Usage:
    python -m benchmark.public_export --state campaign.db \\
        --release benchmark/publication/2026-09-scale-diagnostics.yaml \\
        --output results --cache-dir .cache/public-export
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from google.api_core.exceptions import NotFound

from benchmark import contract, fixture_rows, gcs, public_render, report, seekparquet_check
from benchmark import plan as bench
from benchmark import replay as replay_contract
from benchmark.ledger import SCHEMA_VERSION as LEDGER_SCHEMA_VERSION
from benchmark.ledger import STATE_FILENAME, TERMINAL_STATES, attempt_rows, ledger

# Bumped when a committed row's meaning changes. A reader that understands
# version N must not silently reinterpret a file written at N+1.
ROW_SCHEMA_VERSION = 1
EXPORTER_VERSION = 1
# The derivation behind `derived.wall_keys_per_second`: row_count / wall_seconds.
FORMULA_VERSION = 1

SPEC_VERSION = 1

ATTEMPT_DIR = "<attempt-dir>"
REPLAY_ENDPOINT = "<replay-endpoint>"

RELEASE_DIRNAME = "results"

# Files a person writes into a release directory and the exporter never
# generates or rewrites. They are sealed and listed in the manifest like any
# other file, so a re-export after the prose changes reseals rather than
# silently leaving the report outside the checksums.
HANDWRITTEN_FILES = ("REPORT.md",)


class ExportError(RuntimeError):
    """The release cannot be produced safely from the inputs given."""


# --------------------------------------------------------------------------
# The allowlist
# --------------------------------------------------------------------------

LEAF = "leaf"  # any JSON scalar: str, int, float, bool, or null
LEAF_LIST = "leaf-list"  # a list of scalars
CONFIG_KEY = re.compile(r"\A[a-z][a-z0-9_]{0,39}\Z")
CALL_CLASS = re.compile(r"\A[a-z][a-z0-9_]{0,39}\Z")

# A free-form mapping is still bounded: keys must match a pattern and values
# must be scalars, so a nested private blob cannot ride in under one key.
FreeMap = tuple[str, re.Pattern[str]]
CONFIG_MAP: FreeMap = ("free-map", CONFIG_KEY)
PROBE_MAP = ("probe-map", CALL_CLASS)

ALLOWLIST: Mapping[str, Any] = {
    "schema_version": LEAF,
    "release_id": LEAF,
    "attempt_id": LEAF,
    "case_id": LEAF,
    "attempt": LEAF,
    "group_id": LEAF,
    "source": {
        "repository_commit": LEAF,
        "plan_path": LEAF,
        "plan_sha256": LEAF,
        "ledger_schema_version": LEAF,
        "ledger_suite": LEAF,
        "exporter_version": LEAF,
    },
    "classification": {
        "purpose": LEAF,
        "statistic": LEAF,
        "publication_status": LEAF,
        "capacity_status": LEAF,
        "replay_timing": LEAF,
    },
    "tool": {
        "name": LEAF,
        "version": LEAF,
        "mode": LEAF,
        "product": LEAF,
        "fields": LEAF,
        "concurrency": LEAF,
        "config": CONFIG_MAP,
        "image_digest": LEAF,
        "image_set_sha256": LEAF,
        "tool_slice_sha256": LEAF,
        "platform_sha256": LEAF,
    },
    "invocation": {
        "argv": LEAF_LIST,
        "provenance": LEAF,
        "paths_normalized": LEAF,
        "original_sha256": LEAF,
    },
    "target": {
        "service": LEAF,
        "bucket": LEAF,
        "region": LEAF,
        "prefix": LEAF,
        "auth_role": LEAF,
    },
    "fixture": {
        "id": LEAF,
        "sha256": LEAF,
        "serving_mode": LEAF,
        "metadata_ref": LEAF,
    },
    "replay": {
        "capacity_status": LEAF,
        "serving_mode": LEAF,
        "server_image_digest": LEAF,
        # Present only on a row whose server answered HEAD; absent otherwise.
        "head_object": LEAF,
        # Present only where the replay document states the implementation
        # (every Go row); absent on rows recorded before it did.
        "server_implementation": LEAF,
        # Go rows only: the timing gate's request count per shape, from the
        # server's own per-shape request meters in the bound evidence.
        "requests_by_shape": CONFIG_MAP,
        "latency_model": {
            "deadlines_ms": CONFIG_MAP,
            "scale": LEAF,
            "jitter": LEAF,
        },
        "allocation": CONFIG_MAP,
        "evidence_state": LEAF,
        "timing_state": LEAF,
        "timing_reasons": LEAF_LIST,
        "requests": {"before": LEAF, "after": LEAF},
        "errors": {"before": LEAF, "after": LEAF},
    },
    "machine": {
        "type": LEAF,
        "vcpus": LEAF,
        "memory_gb": LEAF,
        "container_memory_gb": LEAF,
        "subject_vcpus": LEAF,
        "executor": LEAF,
        "location": LEAF,
    },
    "state": {
        "provider": LEAF,
        "detail": LEAF,
        "evidence": LEAF,
        "recorded_at": LEAF,
        "settled_at": LEAF,
    },
    "outcome": {
        "subject_exit_code": LEAF,
        "worker_exit_code": LEAF,
        "timed_out": LEAF,
        "row_count": LEAF,
        "wall_seconds": LEAF,
        "listing_seconds": LEAF,
        "max_rss_kb": LEAF,
        "max_rss_floor_kb": LEAF,
        "user_cpu_seconds": LEAF,
        "system_cpu_seconds": LEAF,
        "started_at": LEAF,
        "finished_at": LEAF,
    },
    "derived": {
        "wall_keys_per_second": LEAF,
        "formula_version": LEAF,
    },
    "preparation": {
        "produced_by": LEAF,
        "chain": LEAF_LIST,
        "prep_seconds": LEAF,
        "crosses_group": LEAF,
    },
    "native_summary": {
        "objects": LEAF,
        "listing_duration_ms": LEAF,
        "duration_ms": LEAF,
        "keys_per_sec": LEAF,
        "peak_in_flight": LEAF,
        "api_calls": LEAF,
        "probe_latency": PROBE_MAP,
    },
    "evidence": (
        "list",
        {"kind": LEAF, "sha256": LEAF, "published": LEAF, "reason": LEAF},
    ),
}

# Text that must never reach a generated file, whatever produced it. The names
# are the ledger columns and private locations they stand for; the patterns are
# deliberately wider than the exact column so a near-miss is caught too.
FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ledger column service_account", re.compile(r"service[_-]?account", re.IGNORECASE)),
    ("ledger column secret_resource", re.compile(r"secret[_-]?resource", re.IGNORECASE)),
    ("ledger column job_name", re.compile(r"job[_-]?name", re.IGNORECASE)),
    ("ledger column request_json", re.compile(r"request[_-]?json", re.IGNORECASE)),
    ("ledger column executor_env", re.compile(r"executor[_-]?env", re.IGNORECASE)),
    ("ledger column result_prefix", re.compile(r"result[_-]?prefix", re.IGNORECASE)),
    ("private result-store URI", re.compile(r"gs://")),
    ("home-directory path", re.compile(r"/home/[A-Za-z0-9_]")),
    ("private notes repository", re.compile(r"s3-listing-study-notes")),
    ("service-account address", re.compile(r"iam\.gserviceaccount\.com")),
    ("cloud project", re.compile(r"varve-oss")),
    ("e-mail address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
)


def forbidden_hits(text: str) -> list[str]:
    """Every forbidden pattern this text carries, named by what it stands for."""
    return [name for name, pattern in FORBIDDEN_PATTERNS if pattern.search(text)]


def as_mapping(value: object) -> dict[str, Any]:
    """A mapping, or an empty one. Recorded contracts are not all the same shape."""
    return dict(value) if isinstance(value, Mapping) else {}


def _is_scalar(value: object) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def check_allowlist(value: object, spec: object, path: str) -> None:
    """Refuse any key path the release schema does not declare.

    Built by construction rather than filtered after the fact, so this is a
    second gate rather than the only one -- but it is the gate that fails the
    day someone adds a field to the row builder without adding it here.
    """
    if spec == LEAF:
        if not _is_scalar(value):
            raise ExportError(f"{path}: allowlisted as a scalar, got {type(value).__name__}")
        return
    if spec == LEAF_LIST:
        if not isinstance(value, list) or not all(_is_scalar(item) for item in value):
            raise ExportError(f"{path}: allowlisted as a list of scalars")
        return
    if isinstance(spec, tuple) and spec and spec[0] == "list":
        if not isinstance(value, list):
            raise ExportError(f"{path}: allowlisted as a list")
        for index, item in enumerate(value):
            check_allowlist(item, spec[1], f"{path}[{index}]")
        return
    if isinstance(spec, tuple) and spec and spec[0] in {"free-map", "probe-map"}:
        if value is None:
            return
        if not isinstance(value, dict):
            raise ExportError(f"{path}: allowlisted as a mapping")
        pattern = spec[1]
        for key, item in value.items():
            if not isinstance(key, str) or not pattern.match(key):
                raise ExportError(f"{path}.{key!r}: key is outside the permitted key shape")
            if spec[0] == "probe-map":
                check_allowlist(
                    item,
                    {"count": LEAF, "p50_ms": LEAF, "p90_ms": LEAF, "p99_ms": LEAF},
                    f"{path}.{key}",
                )
            elif not _is_scalar(item):
                raise ExportError(f"{path}.{key}: mapping values must be scalars")
        return
    if isinstance(spec, dict):
        if value is None:
            return
        if not isinstance(value, dict):
            raise ExportError(f"{path}: allowlisted as an object")
        for key, item in value.items():
            if key not in spec:
                raise ExportError(f"{path}.{key}: not in the public allowlist")
            check_allowlist(item, spec[key], f"{path}.{key}" if path else key)
        return
    raise ExportError(f"{path}: malformed allowlist entry")  # pragma: no cover


def vet_row(row: Mapping[str, Any]) -> None:
    """Refuse a row that carries a field or a string the release may not publish."""
    check_allowlist(dict(row), dict(ALLOWLIST), "")
    hits = forbidden_hits(json.dumps(row, ensure_ascii=True, sort_keys=True))
    if hits:
        raise ExportError(
            f"attempt {row.get('attempt_id')!r} would publish {', '.join(sorted(set(hits)))}"
        )


# --------------------------------------------------------------------------
# Evidence cache
# --------------------------------------------------------------------------


@contextmanager
def evidence_cache(directory: Path | None) -> Any:
    """Read every `gs://` object through a content-addressed local cache.

    Two exports of one settled ledger must produce byte-identical files. The
    evidence is already immutable -- an attempt prefix is written once -- so the
    cache buys determinism against a transient read failure as well as speed on
    a re-run. Without a directory this is a no-op and reads go straight out.
    """
    if directory is None:
        yield
        return
    bench.refuse_frozen_writes([directory], "cache")
    # Nor inside any release directory, frozen or draft: a blob there would
    # become a file the release does not account for.
    enclosing = enclosing_release(directory)
    if enclosing is not None:
        raise ExportError(
            f"the evidence cache {directory} is inside the release directory {enclosing}"
        )
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    download, exists = gcs.download_bytes, gcs.blob_exists

    def cached_download(uri: str) -> bytes:
        path = directory / f"{hashlib.sha256(uri.encode()).hexdigest()}.blob"
        # Raises FrozenWriteError, which every evidence-read handler re-raises.
        bench.refuse_frozen_writes([path], "cache")
        if path.exists():
            return path.read_bytes()
        # A failed read is not cached: the next read tries the store again, so a
        # transient failure is never remembered as a missing object.
        raw = download(uri)
        public_render.write_atomically(path, raw)
        return raw

    def cached_exists(uri: str) -> bool:
        try:
            return bool(cached_download(uri))
        except bench.FrozenWriteError:
            raise
        except Exception:
            return False

    gcs.download_bytes, gcs.blob_exists = cached_download, cached_exists
    try:
        yield
    finally:
        gcs.download_bytes, gcs.blob_exists = download, exists


# --------------------------------------------------------------------------
# Release spec
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ReleaseSpec:
    path: Path
    release_id: str
    title: str
    status: str
    claim_ceiling: dict[str, bool]
    include: str
    exclusions: list[dict[str, str]]
    ledger_suite: str
    ledger_schema_version: int
    plans: dict[str, str]
    withheld_workloads: dict[str, str]
    # Release-level disclosures that no row can carry: facts about how the
    # campaigns were run (an evolving harness, a shared host disk) that a reader
    # of the manifest needs and the exporter cannot derive from the ledger.
    disclosures: list[dict[str, Any]]
    # The tag this release is reproduced at, once it is frozen. A frozen release
    # is not exported or resealed at any other commit: its rows were classified
    # by the capsules at the tag, which HEAD's may no longer be.
    frozen_at_tag: str | None = None


def load_release_spec(path: Path) -> ReleaseSpec:
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ExportError(f"release spec {path} is not readable YAML: {exc}") from None
    if not isinstance(document, dict):
        raise ExportError(f"release spec {path} is not a mapping")
    if document.get("spec_version") != SPEC_VERSION:
        raise ExportError(
            f"release spec {path} has spec_version {document.get('spec_version')!r}, "
            f"this reader supports {SPEC_VERSION}"
        )
    if document.get("include") != "all-terminal":
        raise ExportError(
            f"release spec {path} declares include={document.get('include')!r}; this exporter "
            "only implements 'all-terminal', because a selective public release needs a "
            "committed selection rule this code does not have"
        )
    source = document.get("source_ledger") or {}
    # A claim-ceiling flag is the one field a reader may act on without reading
    # the prose, so it must be a real boolean: the string "false" is truthy in
    # Python, and bool("false") would publish a ceiling the spec did not declare.
    ceiling = document.get("claim_ceiling") or {}
    for key, value in ceiling.items():
        if not isinstance(value, bool):
            raise ExportError(
                f"release spec {path} claim_ceiling.{key} is {value!r}; a claim-ceiling flag "
                "must be a YAML boolean, not a string"
            )
    disclosures: list[dict[str, Any]] = []
    for entry in document.get("disclosures") or []:
        if not isinstance(entry, dict) or not {"id", "detail", "affects"} <= set(entry):
            raise ExportError(
                f"release spec {path}: every disclosure needs an id, a detail and an affects"
            )
        disclosures.append(
            {"id": str(entry["id"]), "detail": str(entry["detail"]), "affects": entry["affects"]}
        )
    return ReleaseSpec(
        path=path,
        release_id=canonical_release_id(document.get("release_id"), path),
        title=str(document["title"]),
        status=str(document["status"]),
        claim_ceiling={str(k): v for k, v in ceiling.items()},
        include=str(document["include"]),
        exclusions=[dict(entry) for entry in (document.get("exclusions") or [])],
        ledger_suite=str(source.get("suite")),
        ledger_schema_version=int(source["schema_version"]),
        plans={str(k): str(v) for k, v in (document.get("plans") or {}).items()},
        withheld_workloads={
            str(k): str(v) for k, v in (document.get("withheld_workloads") or {}).items()
        },
        disclosures=disclosures,
        frozen_at_tag=(str(document["frozen_at_tag"]) if document.get("frozen_at_tag") else None),
    )


def canonical_release_id(value: object, where: Path) -> str:
    """A release id is one path component (``plan.is_canonical_release_id``)."""
    if not bench.is_canonical_release_id(value):
        raise ExportError(f"{where} release_id {value!r} is not one canonical path component")
    return str(value)


def refuse_frozen_destinations(paths: Sequence[Path], action: str) -> None:
    """Refuse before writing if any destination resolves inside a frozen release."""
    try:
        bench.refuse_frozen_writes(paths, action)
    except bench.FrozenWriteError as exc:
        raise ExportError(str(exc)) from None


def refuse_frozen(release_id: str, spec: ReleaseSpec | None, action: str) -> None:
    """A frozen release is exported, resealed and redrawn only at its tag.

    The repository's own frozen specs are consulted by release id as well as
    the spec in hand, so an older or edited copy of a spec that lacks
    ``frozen_at_tag`` cannot reopen a frozen release.
    """
    frozen = bench.frozen_releases().get(release_id)
    tag = (spec.frozen_at_tag if spec is not None else None) or (frozen.tag if frozen else None)
    if tag:
        raise ExportError(
            f"release {release_id} is frozen at tag {tag}; {action} it from a checkout of "
            "that tag, or publish a new release that names what it supersedes"
        )


def refuse_other_implementations(db_rows: Sequence[sqlite3.Row]) -> None:
    """Refuse rows the current capsule at ``tools/<tool>/`` did not produce.

    A tool id can outlive an implementation (``RETIRED_CAPSULES``); the row's
    tool slice says which one ran it. Checked before anything consults an
    adapter, so a retired implementation's row is never classified by the
    current capsule, and a slice on no record is refused rather than guessed.
    """
    historical: dict[str, list[str]] = {}
    unknown: list[str] = []
    for row in db_rows:
        tool = str(row["tool"])
        try:
            capsule = contract.row_implementation(
                tool, row["tool_slice_sha256"], str(row["case_id"]), row["case_inputs"]
            )
        except contract.LineageError:
            unknown.append(str(row["attempt_id"]))
            continue
        if capsule != f"tools/{tool}/":
            historical.setdefault(capsule, []).append(str(row["attempt_id"]))
    if unknown:
        raise ExportError(
            f"{len(unknown)} row(s) carry a tool slice on no record for a reused tool id, or "
            f"one their own case inputs contradict: {_first(unknown)}"
        )
    for capsule, attempts in sorted(historical.items()):
        record = contract.RETIRED_CAPSULES[capsule.split("/")[1]]
        frozen = bench.frozen_releases().get(record.release)
        where = f"at tag {frozen.tag}" if frozen else "at the commit that published it"
        raise ExportError(
            f"{len(attempts)} {record.tool} row(s) ran the retired implementation kept at "
            f"{capsule} (by tool slice): {_first(attempts)}. They are published by release "
            f"{record.release}, reproduced {where}; a release exported here carries only "
            f"the implementation at tools/{record.tool}/"
        )


def refuse_unclassified(bound_rows: Sequence[Mapping[str, Any]]) -> None:
    """A (tool, mode) the current capsule does not declare is refused, not nulled."""
    unresolved = sorted(str(row["attempt_id"]) for row in bound_rows if row["product"] == "-")
    if unresolved:
        raise ExportError(
            f"{len(unresolved)} row(s) name a (tool, mode) the capsule at tools/<tool>/ "
            f"does not declare, so their product and fields cannot be classified: "
            f"{_first(unresolved)}"
        )


def _first(attempts: Sequence[str]) -> str:
    ordered = sorted(attempts)
    return ", ".join(ordered[:10]) + (" …" if len(ordered) > 10 else "")


# --------------------------------------------------------------------------
# Small projections
# --------------------------------------------------------------------------


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def repository_commit(root: Path) -> str:
    """The exporter's own commit: a release states the code that made it."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ExportError(f"cannot read the repository commit: {exc}") from None
    return out.stdout.strip()


def unset(value: object) -> Any:
    """`report`'s "-" sentinel becomes a JSON null.

    An unavailable metric is null, never 0 and never an empty string: a zero
    that means "not measured" is the single most damaging thing this export
    could ship.
    """
    return None if value == "-" else value


def image_digest(uri: object) -> str | None:
    """Only the content digest of an image, never the registry path it sits at."""
    if not isinstance(uri, str) or "@" not in uri:
        return None
    return uri.rsplit("@", 1)[1]


def normalize_argv(argv: Sequence[str]) -> list[str]:
    """Replace the two private locations a recorded argv can carry.

    The attempt working directory and the replay server's loopback endpoint are
    facts about where this ran, not about the command. Everything else is the
    tool-native invocation and is published verbatim.
    """
    normalized = []
    for token in argv:
        # Bounded so the substitution stops at the end of the URL rather than
        # eating the rest of a token that embeds one (rclone's connection string).
        token = re.sub(r"https?://[^\s\"',]+", REPLAY_ENDPOINT, token)
        token = re.sub(r"/tmp/attempt(?=/|\Z)", ATTEMPT_DIR, token)
        normalized.append(token)
    return normalized


def fixture_ref(replay_document: Mapping[str, Any] | None) -> tuple[str | None, str | None]:
    """`(fixture id, digest)` from a replay contract, without the store URI."""
    if not replay_document:
        return None, None
    backend = as_mapping(replay_document.get("backend"))
    uri = str(backend.get("fixture_uri", ""))
    digest = backend.get("fixture_sha256")
    marker = "/fixtures/"
    identifier = None
    if marker in uri:
        identifier = uri.split(marker, 1)[1].rsplit("/", 1)[0]
    return identifier, (str(digest) if digest else None)


def native_summary_block(summary: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The allowlisted slice of a retained `_swath_summary.json`."""
    if not summary:
        return None
    efficiency = as_mapping(summary.get("efficiency"))
    engine = as_mapping(summary.get("engine"))
    cost = as_mapping(summary.get("cost"))
    probes: dict[str, Any] = {}
    for entry in summary.get("probe_latency") or []:
        if not isinstance(entry, Mapping) or entry.get("phase") != "total":
            continue
        call_class = str(entry.get("call_class", ""))
        if not CALL_CLASS.match(call_class):
            continue
        probes[call_class] = {
            "count": entry.get("count"),
            "p50_ms": entry.get("p50_ms"),
            "p90_ms": entry.get("p90_ms"),
            "p99_ms": entry.get("p99_ms"),
        }
    return {
        "objects": summary.get("objects"),
        "listing_duration_ms": summary.get("listing_duration_ms"),
        "duration_ms": summary.get("duration_ms"),
        "keys_per_sec": efficiency.get("keys_per_sec"),
        "peak_in_flight": engine.get("peak_in_flight"),
        "api_calls": cost.get("api_calls"),
        "probe_latency": probes,
    }


MEASUREMENT_REFUSED = report.MEASUREMENT_REFUSED


def publication_status(bound: Mapping[str, Any]) -> str:
    """`measurement` only where the campaign's own gate already says so.

    A measurement-purpose row that fails the gate is published as
    `measurement_refused`, never dropped and never as its purpose. Takes a bound
    report row, or the validator's view of a public row: its `classification`
    plus `replay_state` from `replay.evidence_state`.
    """
    if bound["purpose"] != "measurement":
        return str(bound["purpose"])
    if report.is_publishable_measurement(bound):
        return "measurement"
    return MEASUREMENT_REFUSED


def wall_keys_per_second(row_count: object, wall_seconds: object) -> float | None:
    if isinstance(row_count, bool) or isinstance(wall_seconds, bool):
        return None
    if not isinstance(row_count, int) or not isinstance(wall_seconds, (int, float)):
        return None
    if wall_seconds <= 0:
        return None
    return round(row_count / wall_seconds, 3)


# --------------------------------------------------------------------------
# One public row
# --------------------------------------------------------------------------


def public_row(
    db_row: sqlite3.Row,
    bound: Mapping[str, Any],
    *,
    spec: ReleaseSpec,
    commit: str,
    plan_digests: Mapping[str, str | None],
    result: Mapping[str, Any] | None,
    native: Mapping[str, Any] | None,
) -> dict[str, Any]:
    result = result or {}
    replay_document: dict[str, Any] | None = (
        json.loads(str(db_row["replay"])) if db_row["replay"] is not None else None
    )
    fixture_id, fixture_sha = fixture_ref(replay_document)
    argv = result.get("argv")
    original_argv = list(argv) if isinstance(argv, list) else None
    detail = bound.get("replay_timing_detail")
    evidence = result.get("replay_evidence") if isinstance(result, Mapping) else None
    native_block = native_summary_block(native)
    listing_seconds = (
        round(float(native_block["listing_duration_ms"]) / 1000.0, 6)
        if native_block and isinstance(native_block.get("listing_duration_ms"), (int, float))
        else None
    )
    row_count = unset(bound["row_count"])
    wall_seconds = unset(bound["wall_seconds"])
    # Only the result `report.row_for` accepted: an identity or binding mismatch
    # leaves the CPU fields null rather than another result's figures.
    execution = (
        as_mapping(result.get("execution")) if bound["evidence_state"] == "RESULT_BOUND" else {}
    )
    rusage_missing = rusage_unavailable(execution, bound.get("max_rss_kb"))
    forbid_wall = public_render.forbids_wall_time(spec.claim_ceiling)
    if forbid_wall and native_block is not None:
        native_block = {key: value for key, value in native_block.items() if key != "keys_per_sec"}
    plan_path = spec.plans.get(str(db_row["group_id"]))
    row: dict[str, Any] = {
        "schema_version": ROW_SCHEMA_VERSION,
        "release_id": spec.release_id,
        "attempt_id": str(db_row["attempt_id"]),
        "case_id": str(db_row["case_id"]),
        "attempt": int(db_row["attempt"]),
        "group_id": str(db_row["group_id"]),
        "source": {
            "repository_commit": commit,
            "plan_path": plan_path,
            "plan_sha256": plan_digests.get(plan_path) if plan_path else None,
            "ledger_schema_version": spec.ledger_schema_version,
            "ledger_suite": spec.ledger_suite,
            "exporter_version": EXPORTER_VERSION,
        },
        "classification": {
            "purpose": str(db_row["purpose"]),
            "statistic": str(db_row["statistic"]),
            "publication_status": publication_status(bound),
            "capacity_status": unset(bound["capacity_status"]),
            "replay_timing": unset(bound["replay_timing"]),
        },
        "tool": {
            "name": str(db_row["tool"]),
            "version": result.get("tool_version"),
            "mode": unset(bound["mode"]),
            "product": unset(bound["product"]),
            "fields": unset(bound["fields"]),
            "concurrency": unset(bound["concurrency"]),
            "config": json.loads(str(db_row["config"])),
            "image_digest": image_digest(db_row["image_uri"]),
            "image_set_sha256": str(db_row["image_set_sha256"]),
            "tool_slice_sha256": str(db_row["tool_slice_sha256"]),
            "platform_sha256": str(db_row["platform_sha256"]),
        },
        "invocation": {
            "argv": normalize_argv(original_argv) if original_argv is not None else [],
            # `recorded` because this argv came out of the attempt's own
            # result.json. Nothing here is reconstructed from a pinned adapter.
            "provenance": "recorded" if original_argv is not None else "unavailable",
            "paths_normalized": original_argv is not None,
            "original_sha256": (
                sha256_hex(json.dumps(original_argv, ensure_ascii=True).encode())
                if original_argv is not None
                else None
            ),
        },
        "target": {
            "service": "s3",
            "bucket": str(db_row["target_bucket"]),
            "region": str(db_row["target_region"]),
            "prefix": str(db_row["target_prefix"]),
            "auth_role": db_row["auth_role"],
        },
        "fixture": (
            None
            if fixture_id is None
            else {
                "id": fixture_id,
                "sha256": fixture_sha,
                "serving_mode": as_mapping(as_mapping(replay_document).get("backend")).get(
                    "serving_mode"
                ),
                "metadata_ref": f"fixtures.json#{fixture_id}",
            }
        ),
        "replay": _replay_block(replay_document, bound, detail, evidence),
        "machine": {
            "type": str(db_row["machine_type"]),
            "vcpus": int(db_row["vcpus"]),
            "memory_gb": int(db_row["memory_gb"]),
            "container_memory_gb": db_row["container_memory_gb"],
            "subject_vcpus": as_mapping(as_mapping(replay_document).get("allocation")).get(
                "subject_vcpus"
            ),
            "executor": str(db_row["executor"]),
            "location": str(db_row["location"]),
        },
        "state": {
            "provider": str(db_row["state"]),
            "detail": db_row["state_detail"],
            "evidence": str(bound["evidence_state"]),
            "recorded_at": str(db_row["recorded_at"]),
            "settled_at": db_row["settled_at"],
        },
        "outcome": {
            "subject_exit_code": unset(bound["exit"]),
            "worker_exit_code": unset(bound["worker_exit"]),
            "timed_out": result.get("timed_out"),
            "row_count": row_count,
            "wall_seconds": wall_seconds,
            "listing_seconds": listing_seconds,
            "max_rss_kb": None if rusage_missing else unset(bound["max_rss_kb"]),
            "max_rss_floor_kb": unset(bound["max_rss_floor_kb"]),
            # The subject's own CPU time, as the worker's rusage recorded it in
            # the bound result; null where the subject never ran, where the
            # evidence is not bound, or where the worker had no rusage.
            "user_cpu_seconds": (
                None if rusage_missing else _seconds(execution.get("user_cpu_seconds"))
            ),
            "system_cpu_seconds": (
                None if rusage_missing else _seconds(execution.get("system_cpu_seconds"))
            ),
            "started_at": result.get("started_at"),
            "finished_at": result.get("finished_at"),
        },
        # A release whose ceiling forbids wall-time comparison carries no rate.
        "derived": (
            {"formula_version": FORMULA_VERSION}
            if forbid_wall
            else {
                "wall_keys_per_second": wall_keys_per_second(row_count, wall_seconds),
                "formula_version": FORMULA_VERSION,
            }
        ),
        "preparation": (
            None
            if db_row["produced_by"] is None and not bound.get("preparations")
            else {
                "produced_by": db_row["produced_by"],
                "chain": list(bound.get("preparations") or []),
                "prep_seconds": unset(bound["prep_seconds"]),
                "crosses_group": bound.get("crosses_group"),
            }
        ),
        "native_summary": native_block,
        "evidence": _evidence_entries(result, native),
    }
    vet_row(row)
    return row


def _replay_block(
    replay_document: Mapping[str, Any] | None,
    bound: Mapping[str, Any],
    detail: object,
    evidence: object,
) -> dict[str, Any] | None:
    if replay_document is None:
        return None
    backend = as_mapping(replay_document.get("backend"))
    latency = as_mapping(backend.get("latency_model"))
    reasons = detail.get("reasons") if isinstance(detail, Mapping) else None
    block: dict[str, Any] = {
        "capacity_status": unset(bound["capacity_status"]),
        "serving_mode": backend.get("serving_mode"),
        "server_image_digest": image_digest(backend.get("server_image_uri")),
        "latency_model": {
            "deadlines_ms": as_mapping(latency.get("deadlines_ms")),
            "scale": latency.get("scale"),
            "jitter": latency.get("jitter"),
        },
        "allocation": as_mapping(replay_document.get("allocation")),
        "evidence_state": unset(bound["replay_state"]),
        "timing_state": unset(bound["replay_timing"]),
        "timing_reasons": [str(reason) for reason in (reasons or [])]
        if isinstance(reasons, list)
        else [],
        "requests": {
            "before": replay_contract.counter_value(
                (evidence or {}).get("before") if isinstance(evidence, Mapping) else None,
                replay_contract.REQUEST_COUNTER,
            ),
            "after": replay_contract.counter_value(
                (evidence or {}).get("after") if isinstance(evidence, Mapping) else None,
                replay_contract.REQUEST_COUNTER,
            ),
        },
        "errors": {
            "before": replay_contract.counter_value(
                (evidence or {}).get("before") if isinstance(evidence, Mapping) else None,
                replay_contract.ERROR_COUNTER,
            ),
            "after": replay_contract.counter_value(
                (evidence or {}).get("after") if isinstance(evidence, Mapping) else None,
                replay_contract.ERROR_COUNTER,
            ),
        },
    }
    if backend.get("head_object") is True:
        # The digest names the binary, not this setting. A row that never set it
        # keeps exactly the keys it always had.
        block["head_object"] = True
    implementation = backend.get("server_implementation")
    if isinstance(implementation, str) and implementation:
        # A row recorded before the document stated it keeps its keys.
        block["server_implementation"] = implementation
        if implementation == "go":
            block["requests_by_shape"] = _requests_by_shape(detail)
    return block


NO_WALL_DERIVED_KEYS = frozenset({"formula_version"})
"""`derived` under `wall_time_comparison: false`: formula version 1 defines
`wall_keys_per_second` and `formula_version`; the rate is left out."""
NO_WALL_NATIVE_KEYS = frozenset(
    {
        "objects",
        "listing_duration_ms",
        "duration_ms",
        "peak_in_flight",
        "api_calls",
        "probe_latency",
    }
)
"""`native_summary` under that ceiling: the exporter's own fixed projection
(`native_summary_block`) without `keys_per_sec`. It is closed because the
projection is, whatever a tool's native file holds."""


def no_wall_time_row_problems(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """What a row of a no-wall-time release carries beyond its closed shape.

    Every row must fit the public allowlist, `derived` must be exactly
    ``NO_WALL_DERIVED_KEYS`` and `native_summary` (when present) within
    ``NO_WALL_NATIVE_KEYS``. Shared by the validator, the reseal and the
    renderer, which check it before using a row.
    """
    problems: list[str] = []
    for row in rows:
        attempt = row.get("attempt_id")
        try:
            check_allowlist(dict(row), dict(ALLOWLIST), "")
        except ExportError as exc:
            problems.append(f"{attempt}: {exc}")
            continue
        derived = row.get("derived")
        if not isinstance(derived, Mapping) or set(derived) != NO_WALL_DERIVED_KEYS:
            problems.append(
                f"{attempt}: derived must hold exactly {sorted(NO_WALL_DERIVED_KEYS)} under a "
                "no-wall-time ceiling"
            )
        native = row.get("native_summary")
        if native is not None and not set(native) <= NO_WALL_NATIVE_KEYS:
            problems.append(
                f"{attempt}: native_summary carries {sorted(set(native) - NO_WALL_NATIVE_KEYS)} "
                "under a no-wall-time ceiling"
            )
    return problems


def rusage_unavailable(execution: Mapping[str, Any], max_rss_kb: object) -> bool:
    """Whether the worker recorded its no-rusage fallback rather than a measurement.

    When the worker cannot read the subject's resource usage it writes 0.0 for
    both CPU times and 0 for peak RSS. A subject that ran has a non-zero peak
    RSS, so that exact signature (both CPU values zero and RSS zero) is read as
    unavailable; a single measured zero beside a real RSS stays a zero.
    """
    user, system = execution.get("user_cpu_seconds"), execution.get("system_cpu_seconds")
    numbers = [value for value in (user, system, max_rss_kb) if not isinstance(value, bool)]
    return (
        len(numbers) == 3
        and all(isinstance(value, (int, float)) for value in numbers)
        and all(value == 0 for value in numbers)
    )


def _seconds(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _requests_by_shape(detail: object) -> dict[str, float] | None:
    """The timing gate's per-shape request counts, or ``None`` where it has none.

    Read from the assessment `report.report_rows` bound to the row, which takes
    them from the server's own per-shape request meters. A shape the gate saw no
    request of is absent; no figure is computed here.
    """
    shapes = detail.get("shapes") if isinstance(detail, Mapping) else None
    if not isinstance(shapes, Mapping):
        return None
    counts = {
        str(shape): float(figures["requests"])
        for shape, figures in sorted(shapes.items())
        if isinstance(figures, Mapping)
        and isinstance(figures.get("requests"), (int, float))
        and not isinstance(figures.get("requests"), bool)
    }
    return counts or None


WITHHELD = "private result store; the public fields are projected into this row"


def _evidence_entries(
    result: Mapping[str, Any] | None, native: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    """What evidence exists, named and digested, without saying where it lives."""
    entries: list[dict[str, Any]] = []
    if result:
        entries.append(
            {
                "kind": "result-json",
                "sha256": sha256_hex(
                    json.dumps(result, sort_keys=True, ensure_ascii=True).encode()
                ),
                "published": False,
                "reason": WITHHELD,
            }
        )
        for kind, key in (("stdout-log", "stdout"), ("stderr-log", "stderr")):
            marker = result.get(key)
            if isinstance(marker, Mapping):
                entries.append(
                    {
                        "kind": kind,
                        "sha256": marker.get("sha256"),
                        "published": False,
                        "reason": "subject console output is not published in this release",
                    }
                )
        product = result.get("product")
        if isinstance(product, Mapping):
            entries.append(
                {
                    "kind": "listing-product",
                    "sha256": product.get("sha256"),
                    "published": False,
                    "reason": "listing products are gigabytes of third-party object keys",
                }
            )
    if native:
        entries.append(
            {
                "kind": "swath-native-summary",
                "sha256": sha256_hex(
                    json.dumps(native, sort_keys=True, ensure_ascii=True).encode()
                ),
                "published": False,
                "reason": "allowlisted fields are projected into native_summary",
            }
        )
    return entries


# --------------------------------------------------------------------------
# Release-level files
# --------------------------------------------------------------------------

SUMMARY_COLUMNS = (
    "release_id",
    "workload",
    "tool",
    "version",
    "mode",
    "concurrency",
    "purpose",
    "statistic",
    "publication_status",
    "capacity_status",
    "replay_timing",
    "state",
    "state_detail",
    "subject_exit",
    "worker_exit",
    "row_count",
    "wall_seconds",
    "listing_seconds",
    "wall_keys_per_second",
    "max_rss_kb",
    "max_rss_floor_kb",
    "fixture_id",
    "fixture_objects",
    "replay_requests",
    "replay_errors",
    "machine_type",
    "subject_vcpus",
    "container_memory_gb",
    "group_id",
    "case_id",
    "attempt_id",
)


def _cell(value: object) -> str:
    """A missing metric is an empty cell. Never a zero, never a dash."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


RATE_COLUMNS = ("wall_keys_per_second",)
"""`summary.csv` columns that are rates; absent when the ceiling forbids wall time."""


def summary_columns(*, omit_rates: bool = False) -> tuple[str, ...]:
    return tuple(name for name in SUMMARY_COLUMNS if not (omit_rates and name in RATE_COLUMNS))


def summary_csv(
    rows: Sequence[Mapping[str, Any]], fixtures: Mapping[str, Any], *, omit_rates: bool = False
) -> str:
    """The flat convenience view, generated from the JSONL and nothing else."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    columns = summary_columns(omit_rates=omit_rates)
    writer.writerow(columns)
    for row in rows:
        fixture = row.get("fixture") or {}
        replay = row.get("replay") or {}
        values = dict(
            zip(
                SUMMARY_COLUMNS,
                (
                    row["release_id"],
                    row["target"]["bucket"],
                    row["tool"]["name"],
                    row["tool"]["version"],
                    row["tool"]["mode"],
                    row["tool"]["concurrency"],
                    row["classification"]["purpose"],
                    row["classification"]["statistic"],
                    row["classification"]["publication_status"],
                    row["classification"]["capacity_status"],
                    row["classification"]["replay_timing"],
                    row["state"]["provider"],
                    row["state"]["detail"],
                    row["outcome"]["subject_exit_code"],
                    row["outcome"]["worker_exit_code"],
                    row["outcome"]["row_count"],
                    row["outcome"]["wall_seconds"],
                    row["outcome"]["listing_seconds"],
                    row["derived"].get("wall_keys_per_second"),
                    row["outcome"]["max_rss_kb"],
                    row["outcome"]["max_rss_floor_kb"],
                    fixture.get("id"),
                    (fixtures.get(str(fixture.get("id"))) or {}).get("object_count"),
                    (replay.get("requests") or {}).get("after"),
                    (replay.get("errors") or {}).get("after"),
                    row["machine"]["type"],
                    row["machine"]["subject_vcpus"],
                    row["machine"]["container_memory_gb"],
                    row["group_id"],
                    row["case_id"],
                    row["attempt_id"],
                ),
                strict=True,
            )
        )
        writer.writerow([_cell(values[name]) for name in columns])
    return buffer.getvalue()


def staged_count(bundle: Mapping[str, Any], report_block: Mapping[str, Any]) -> int | None:
    for value in (bundle.get("distinct_keys"), report_block.get("objects")):
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


STAGED_BUNDLE_SUMMARY = "staged-bundle-summary"
STAGED_COUNT_SOURCES = (STAGED_BUNDLE_SUMMARY, fixture_rows.SOURCE_MANIFEST)
"""Where a fixture's public ``object_count`` may come from, and nowhere else.

``staged-bundle-summary``: the Java-era bundle's staged ``fixture.json``.
``seekparquet-manifest``: the sum of ``parts[].rows`` in a SeekParquet
``manifest.json`` whose SHA-256 is the fixture digest the rows carry
(``fixture_rows.derive``). Never what a subject returned."""


MANIFEST_MISSING = "manifest missing"
MANIFEST_UNREADABLE = "manifest not readable"
MANIFEST_DIGEST_MISMATCH = "manifest digest mismatch"


def verified_manifest_count(
    identifier: str, backend: replay_contract.ReplayBackend, store: fixture_rows.Store
) -> int:
    """A SeekParquet fixture's row total from manifest bytes that hash to its digest.

    Refuses the export, naming which of three failures it is: the manifest is
    missing from the store, it cannot be read (or is not a SeekParquet manifest
    with a row count per part), or its bytes do not hash to the fixture digest
    the rows carry. A release does not ship a count it could not verify.
    """
    assert backend.fixture_uri is not None
    try:
        raw = store.read(backend.fixture_uri)
    except bench.FrozenWriteError:
        raise
    except (FileNotFoundError, NotFound):
        raise ExportError(f"fixture {identifier}: {MANIFEST_MISSING} from the store") from None
    except Exception as exc:
        raise ExportError(
            f"fixture {identifier}: {MANIFEST_UNREADABLE} ({type(exc).__name__})"
        ) from None
    if sha256_hex(raw) != backend.fixture_sha256:
        raise ExportError(
            f"fixture {identifier}: {MANIFEST_DIGEST_MISMATCH}: the store's manifest does not "
            f"hash to the digest {backend.fixture_sha256} the rows carry"
        )
    try:
        parts = seekparquet_check.manifest_parts(json.loads(raw))
    except (ValueError, seekparquet_check.ManifestError):
        raise ExportError(
            f"fixture {identifier}: {MANIFEST_UNREADABLE} (not a SeekParquet manifest)"
        ) from None
    counts = [part.get("rows") for part in parts]
    if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in counts):
        raise ExportError(
            f"fixture {identifier}: {MANIFEST_UNREADABLE} (a part states no row count)"
        )
    return sum(n for n in counts if isinstance(n, int))


@dataclass(frozen=True)
class FixtureSource:
    """One fixture as the rows reference it: its one digest, layout, URI and backend."""

    digest: str
    layout: str
    uri: str
    backend: replay_contract.ReplayBackend | None


def fixture_catalog(db_rows: Sequence[sqlite3.Row]) -> dict[str, FixtureSource]:
    """Each referenced fixture's one digest and one layout, checked before projection.

    Refused before any row is projected: a staged SeekParquet fixture with no
    public fixture identity (its count could not be verified and published),
    and a fixture id named with two digests or two layouts (a count verified
    against one would otherwise be published beside the other).
    """
    seen: dict[str, list[tuple[str, str, str, replay_contract.ReplayBackend | None]]] = {}
    for db_row in db_rows:
        if db_row["replay"] is None:
            continue
        document = json.loads(str(db_row["replay"]))
        uri = as_mapping(document.get("backend")).get("fixture_uri")
        if not uri:
            continue
        identifier, digest = fixture_ref(document)
        layout = replay_contract.fixture_layout(str(uri))
        if identifier is None:
            if layout == replay_contract.FIXTURE_LAYOUT_SEEKPARQUET:
                raise ExportError(
                    f"{db_row['attempt_id']}: its SeekParquet fixture has no public fixture "
                    "identity (the fixture URI is not under /fixtures/), so its count cannot be "
                    "verified or published"
                )
            continue
        backend: replay_contract.ReplayBackend | None = None
        with suppress(replay_contract.ReplayError):
            backend = replay_contract.parse_document(str(db_row["replay"])).backend
        seen.setdefault(identifier, []).append((str(digest), layout, str(uri), backend))
    catalog: dict[str, FixtureSource] = {}
    for identifier, references in sorted(seen.items()):
        digests = sorted({digest for digest, _layout, _uri, _backend in references})
        layouts = sorted({layout for _digest, layout, _uri, _backend in references})
        if len(digests) > 1:
            raise ExportError(
                f"a fixture id is referenced with more than one digest: {identifier}: "
                f"{', '.join(digests)}"
            )
        if len(layouts) > 1:
            raise ExportError(
                f"a fixture id is referenced with more than one layout: {identifier}: "
                f"{', '.join(layouts)}"
            )
        digest, layout, uri, _backend = references[0]
        backend = next((item[3] for item in references if item[3] is not None), None)
        catalog[identifier] = FixtureSource(digest, layout, uri, backend)
    return catalog


def build_fixtures(
    rows: Sequence[Mapping[str, Any]],
    *,
    fetch: Callable[[str], Mapping[str, Any] | None],
    manifest_rows: Callable[[str], int | None] = lambda _identifier: None,
) -> dict[str, Any]:
    """One record per replay fixture the release depends on.

    Digests and reproduction metadata, never the fixture itself: the bundles are
    tens of gigabytes of third-party object keys. `availability` says so rather
    than leaving a reader to guess a download exists.
    """
    # What successful attempts returned off each fixture. This is subject output
    # and is recorded as such; it is never promoted to the fixture's cardinality,
    # because a subject that over-counts (one did, by one row) would otherwise
    # define the truth it is then judged against.
    observed: dict[str, set[int]] = {}
    for row in rows:
        fixture = row.get("fixture")
        count = row["outcome"]["row_count"]
        if fixture and row["state"]["provider"] == "SUCCEEDED" and isinstance(count, int):
            observed.setdefault(str(fixture["id"]), set()).add(count)

    catalog: dict[str, Any] = {}
    for row in rows:
        fixture = row.get("fixture")
        if not fixture or fixture["id"] in catalog:
            continue
        identifier = str(fixture["id"])
        staged = fetch(identifier)
        capture = as_mapping(as_mapping(staged).get("capture"))
        report_block = as_mapping(capture.get("report"))
        shape = as_mapping(report_block.get("shape"))
        bundle = as_mapping(as_mapping(staged).get("fixture"))
        latency = as_mapping(as_mapping(staged).get("latency_model"))
        digests = {
            str((other.get("fixture") or {}).get("sha256"))
            for other in rows
            if (other.get("fixture") or {}).get("id") == identifier
        }
        if len(digests) != 1:
            raise ExportError(
                f"fixture {identifier} is referenced with more than one digest: "
                f"{', '.join(sorted(digests))}"
            )
        # The source follows the layout: a SeekParquet fixture's count is its
        # verified manifest's and nothing else (a summary beside it is not
        # read); a parts fixture keeps the staged bundle summary.
        count = manifest_rows(identifier)
        source = fixture_rows.SOURCE_MANIFEST if count is not None else None
        if count is None:
            count = staged_count(bundle, report_block)
            source = STAGED_BUNDLE_SUMMARY if count is not None else None
        catalog[identifier] = {
            "id": identifier,
            "source": {
                "bucket": as_mapping(as_mapping(staged).get("source")).get("bucket")
                or row["target"]["bucket"],
                "region": as_mapping(as_mapping(staged).get("source")).get("region")
                or row["target"]["region"],
                "prefix": as_mapping(as_mapping(staged).get("source")).get("prefix"),
            },
            # Every fixture in this release was captured on the study host, not
            # by a campaign attempt, so there is no capture attempt to cite.
            "capture_attempt_id": None,
            "captured_at": (staged or {}).get("generated_at"),
            # The fixture's cardinality comes from a staged record (the bundle
            # summary, or a SeekParquet manifest that hashes to the fixture
            # digest) or it is null. Where neither exists the column stays empty
            # and `observed_row_counts` says what the runs returned, so no row
            # can be judged "matched the fixture" against its own output.
            "object_count": count,
            "object_count_source": source,
            "observed_row_counts": (
                {
                    "min": min(observed[identifier]),
                    "max": max(observed[identifier]),
                    "distinct": sorted(observed[identifier]),
                }
                if observed.get(identifier)
                else None
            ),
            "manifest_sha256": row["fixture"]["sha256"],
            "capture_tool": "swath" if staged else None,
            "capture_tool_version": as_mapping(shape.get("fingerprint")).get("git_sha"),
            "capture_image_digest": image_digest(capture.get("swath_image")),
            "shape": {
                "distinct_keys": bundle.get("distinct_keys"),
                "duplicate_keys": bundle.get("duplicate_keys"),
                "bytes": bundle.get("bytes"),
                "first_characters": bundle.get("first_characters"),
                "distinct_prefixes_by_depth": bundle.get("distinct_prefixes_by_depth"),
                "mass_skew_gini": shape.get("mass_skew_gini"),
                "alphabet_positions_observed": shape.get("alphabet_positions_observed"),
                "delimiter_fanout_max": as_mapping(shape.get("delimiter_fanout")).get("max"),
                "divergence_depth_histogram": shape.get("divergence_depth_histogram"),
            },
            "serving_mode": row["fixture"]["serving_mode"],
            "latency_model": {
                "deadlines_ms": latency.get("deadlines_ms")
                or as_mapping(as_mapping(row.get("replay")).get("latency_model")).get(
                    "deadlines_ms"
                ),
                "scale": as_mapping(as_mapping(row.get("replay")).get("latency_model")).get(
                    "scale"
                ),
                "jitter": as_mapping(as_mapping(row.get("replay")).get("latency_model")).get(
                    "jitter"
                ),
            },
            "metadata_staged": staged is not None,
            "availability": "not-published",
            "recapture": (
                "Re-list the source bucket with the pinned capture tool at the recorded "
                "version and sorted output; the manifest digest identifies the bundle."
            ),
        }
    return {key: catalog[key] for key in sorted(catalog)}


ROLE_NOTE = (
    "Roles and dispositions are a later layer; this release states only what ran and how it "
    "settled."
)


def build_subjects(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    catalog: dict[str, dict[str, Any]] = {}
    for row in rows:
        tool = row["tool"]
        entry = catalog.setdefault(
            tool["name"],
            {
                "tool": tool["name"],
                "capsule_path": f"tools/{tool['name']}/",
                "versions": set(),
                "modes": set(),
                "image_digests": set(),
                "image_set_sha256": set(),
                "tool_slice_sha256": set(),
                "platform_sha256": set(),
                "attempts": 0,
                "note": ROLE_NOTE,
            },
        )
        entry["attempts"] += 1
        for key, value in (
            ("versions", tool["version"]),
            ("modes", tool["mode"]),
            ("image_digests", tool["image_digest"]),
            ("image_set_sha256", tool["image_set_sha256"]),
            ("tool_slice_sha256", tool["tool_slice_sha256"]),
            ("platform_sha256", tool["platform_sha256"]),
        ):
            if value is not None:
                entry[key].add(value)
    return {
        name: {
            key: (sorted(value) if isinstance(value, set) else value)
            for key, value in catalog[name].items()
        }
        for name in sorted(catalog)
    }


def name_of(value: object) -> str:
    """A tally key. An absent classification is `null`, not the string `None`."""
    return "null" if value is None else str(value)


def counts_by(
    rows: Sequence[Mapping[str, Any]], key: Callable[[Mapping[str, Any]], str]
) -> dict[str, int]:
    tally: dict[str, int] = {}
    for row in rows:
        name = key(row)
        tally[name] = tally.get(name, 0) + 1
    return {name: tally[name] for name in sorted(tally)}


def json_bytes(document: object) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()


def jsonl_bytes(rows: Iterable[Mapping[str, Any]]) -> bytes:
    return b"".join(
        (json.dumps(row, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
        for row in rows
    )


def sort_key(row: Mapping[str, Any]) -> tuple[str, str, str, int]:
    """Stable order: workload, tool, case, attempt ordinal."""
    return (
        str(row["target"]["bucket"]),
        str(row["tool"]["name"]),
        str(row["case_id"]),
        int(row["attempt"]),
    )


# --------------------------------------------------------------------------
# The release
# --------------------------------------------------------------------------

DISCLOSURE_NO_MEASUREMENT = (
    "No attempt in this release carries purpose=measurement. Every row is a diagnostic or a "
    "preparation, and no row may be read as a calibrated benchmark result."
)


def _fixture_metadata_uri(fixture_uri: str) -> str:
    return fixture_uri.rsplit("/", 1)[0] + "/fixture.json"


NATIVE_SUMMARY_TOOLS: frozenset[str] = frozenset()
"""Tools whose retained run report :func:`native_summary_block` may project.

Empty: the projection reads the run-report shape of the retired Java Swath
(``_swath_summary.json``), the only subject that ever wrote one, and nothing
registered today writes that shape. Gating on the tool name alone would hand
whatever a later ``swath`` writes to a parser written for a different
implementation. A capsule whose report this projection is verified to fit
names its tool here."""


def _load_native_summary(
    db_row: sqlite3.Row, result: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    """The run summary, wherever the attempt published one.

    A full-evidence attempt lists it in ``native_manifest`` (hashes); a
    minimal-evidence replay attempt lists it in ``native_files`` (sizes). The
    two are read together, because the first release read only the second and
    so carried a listing phase for one replay capture and no live-S3 row.
    """
    if not result or db_row["tool"] not in NATIVE_SUMMARY_TOOLS:
        return None
    names: set[str] = set()
    for field in ("native_manifest", "native_files"):
        listed = result.get(field)
        if isinstance(listed, Mapping):
            names.update(str(name) for name in listed)
    for name in sorted(names):
        if str(name).endswith("_swath_summary.json"):
            loaded = report.load_json_at(str(db_row["result_prefix"]), f"native/{name}")
            return loaded[0] if loaded else None
    return None


def _repo_relative(path: Path, repo_root: Path) -> str:
    """A committed path is cited by its repository-relative name, never absolutely."""
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo_root).as_posix()
    except ValueError:
        return resolved.name


@dataclass
class Release:
    spec: ReleaseSpec
    rows: list[dict[str, Any]]
    fixtures: dict[str, Any]
    subjects: dict[str, Any]
    manifest: dict[str, Any]
    skipped: list[str]


def build_release(
    db_rows: Sequence[sqlite3.Row],
    *,
    spec: ReleaseSpec,
    commit: str,
    repo_root: Path,
    adapter_root: str,
) -> Release:
    # A withheld workload leaves the release entirely: its rows, its fixture and
    # its groups. The manifest counts what was withheld so the omission is not
    # silent, without naming the workload, because the withholding reason is
    # that the name and its data may not be published.
    withheld = [row for row in db_rows if str(row["target_bucket"]) in spec.withheld_workloads]
    releasable = [
        row for row in db_rows if str(row["target_bucket"]) not in spec.withheld_workloads
    ]
    refuse_frozen(spec.release_id, spec, "export")
    terminal = [row for row in releasable if row["state"] in TERMINAL_STATES]
    skipped = sorted(
        str(row["attempt_id"]) for row in releasable if row["state"] not in TERMINAL_STATES
    )
    refuse_other_implementations(terminal)
    bound_rows = report.report_rows(list(terminal), adapter_root=adapter_root)
    refuse_unclassified(bound_rows)
    bound_by_id = {str(bound["attempt_id"]): bound for bound in bound_rows}

    plan_digests: dict[str, str | None] = {}
    for plan_path in sorted(set(spec.plans.values())):
        candidate = repo_root / plan_path
        plan_digests[plan_path] = (
            sha256_hex(candidate.read_bytes()) if candidate.is_file() else None
        )

    # Every fixture's one digest, checked before any row is projected.
    fixtures_seen = fixture_catalog(terminal)
    rows: list[dict[str, Any]] = []
    for db_row in terminal:
        bound = bound_by_id[str(db_row["attempt_id"])]
        result: dict[str, Any] | None = None
        if bound["evidence_state"] == "RESULT_BOUND":
            loaded = report.load_json_at(str(db_row["result_prefix"]), "result.json")
            if loaded is None:
                # Binding read it a moment ago; a row projected without it would
                # keep the bound statuses and lose the evidence behind them.
                raise ExportError(
                    f"{db_row['attempt_id']}: result.json was bound but could not be read again"
                )
            if sha256_hex(loaded[1]) != bound.get("result_sha256"):
                raise ExportError(
                    f"{db_row['attempt_id']}: result.json changed between binding and "
                    "projection; the evidence is meant to be immutable"
                )
            result = loaded[0]
        # Evidence binding did not accept projects nothing from its result:
        # every result-derived field of that row is null.
        native = _load_native_summary(db_row, result)
        row = public_row(
            db_row,
            bound_by_id[str(db_row["attempt_id"])],
            spec=spec,
            commit=commit,
            plan_digests=plan_digests,
            result=result,
            native=native,
        )
        rows.append(row)
    rows.sort(key=sort_key)

    def seekparquet(identifier: str) -> bool:
        source = fixtures_seen.get(identifier)
        return source is not None and source.layout == replay_contract.FIXTURE_LAYOUT_SEEKPARQUET

    def fetch(identifier: str) -> Mapping[str, Any] | None:
        source = fixtures_seen.get(identifier)
        uri = None if source is None else source.uri
        if uri is None or seekparquet(identifier):
            # A SeekParquet fixture has no bundle summary to read; one found
            # beside it is not its record.
            return None
        try:
            return dict(json.loads(gcs.download_bytes(_fixture_metadata_uri(uri))))
        except bench.FrozenWriteError:
            raise
        except Exception:
            return None

    def manifest_rows(identifier: str) -> int | None:
        if not seekparquet(identifier):
            return None
        backend = fixtures_seen[identifier].backend
        if backend is None:
            raise ExportError(
                f"fixture {identifier}: {MANIFEST_UNREADABLE} (its replay document does not parse)"
            )
        return verified_manifest_count(identifier, backend, fixture_rows.GcsStore())

    fixtures = build_fixtures(rows, fetch=fetch, manifest_rows=manifest_rows)
    subjects = build_subjects(rows)

    groups = counts_by(rows, lambda row: name_of(row["group_id"]))
    unattributed = sorted(name for name in groups if name not in spec.plans)
    unstaged = sorted(key for key, value in fixtures.items() if not value["metadata_staged"])
    unbound = sorted(
        row["attempt_id"] for row in rows if row["state"]["evidence"] != "RESULT_BOUND"
    )
    with_native = [row["attempt_id"] for row in rows if row["native_summary"]]

    disclosures: list[dict[str, Any]] = [
        {
            "id": "no-measurement-rows",
            "detail": DISCLOSURE_NO_MEASUREMENT,
            "affects": "every row",
        }
        if not any(row["classification"]["purpose"] == "measurement" for row in rows)
        else {
            "id": "measurement-rows-present",
            "detail": (
                "Some rows carry purpose=measurement. Only those published as measurement passed "
                f"the campaign's publishable-measurement gate; a {MEASUREMENT_REFUSED} row did not."
            ),
            "affects": "see classification.publication_status",
        },
        {
            "id": "plan-path-not-recorded",
            "detail": (
                "The ledger records no plan path, so plan attribution is declared in the release "
                "spec. Groups with no confident attribution carry source.plan_path = null rather "
                "than a guess."
            ),
            "affects": unattributed,
        },
        {
            "id": "evidence-not-bound",
            "detail": (
                "These attempts have no result.json bound to them, so every outcome metric is "
                "null. The rows are kept: a settled attempt with no evidence is data."
            ),
            "affects": unbound,
        },
        {
            "id": "fixture-metadata-not-staged",
            "detail": (
                "No staged fixture bundle summary was found for these fixtures, so their shape "
                "metrics are null, and so is their object_count unless object_count_source "
                "names another staged record (a SeekParquet manifest that hashes to the "
                "fixture digest). observed_row_counts records the distinct row counts "
                "successful attempts returned off the fixture; that is subject output, not "
                "fixture cardinality, and no count-match judgement rests on it."
            ),
            "affects": unstaged,
        },
        {
            "id": "native-summary-rarely-retained",
            "detail": (
                "The Swath run summary is only present where the run's products were retained. "
                "Every other Swath row carries native_summary = null."
            ),
            "affects": sorted(with_native),
        },
        {
            "id": "real-s3-rows-are-single-observations",
            "detail": (
                "Rows with replay = null ran against the live bucket, uncontrolled and n=1. They "
                "are observations, not performance measurements."
            ),
            "affects": sorted(row["attempt_id"] for row in rows if row["replay"] is None),
        },
        {
            "id": "non-terminal-attempts-skipped",
            "detail": "Attempts that had not settled when the release was cut are not included.",
            "affects": skipped,
        },
        {
            "id": "workloads-withheld",
            "detail": (
                "Attempts against workloads whose dataset licence does not permit publishing "
                "derived results are withheld: their rows, groups and fixture records are absent. "
                "The release spec names the workloads and the reason."
            ),
            "affects": (
                f"{len(withheld)} attempt(s) across {len(spec.withheld_workloads)} workload(s)"
                if withheld
                else []
            ),
        },
    ]

    disclosures.extend(spec.disclosures)

    manifest = {
        "schema_version": ROW_SCHEMA_VERSION,
        "release_id": spec.release_id,
        "title": spec.title,
        "status": spec.status,
        "claim_ceiling": spec.claim_ceiling,
        "include": spec.include,
        "exclusions": spec.exclusions,
        "source": {
            "repository_commit": commit,
            "release_spec": _repo_relative(spec.path, repo_root),
            "exporter_version": EXPORTER_VERSION,
            "row_schema_version": ROW_SCHEMA_VERSION,
            "formula_version": FORMULA_VERSION,
            "ledger_suite": spec.ledger_suite,
            "ledger_schema_version": spec.ledger_schema_version,
            "reader_ledger_schema_version": LEDGER_SCHEMA_VERSION,
        },
        "groups": [
            {
                "group_id": name,
                "attempts": count,
                "plan_path": spec.plans.get(name),
                "plan_sha256": plan_digests.get(spec.plans.get(name, "")),
            }
            for name, count in groups.items()
        ],
        "fixtures": [
            {"id": key, "sha256": value["manifest_sha256"], "object_count": value["object_count"]}
            for key, value in fixtures.items()
        ],
        "images": {
            "toolbox_image_digests": sorted(
                {row["tool"]["image_digest"] for row in rows if row["tool"]["image_digest"]}
            ),
            "image_set_sha256": sorted({row["tool"]["image_set_sha256"] for row in rows}),
            "replay_server_image_digests": sorted(
                {
                    row["replay"]["server_image_digest"]
                    for row in rows
                    if row["replay"] and row["replay"]["server_image_digest"]
                }
            ),
        },
        "counts": {
            "attempts": len(rows),
            "by_state": counts_by(rows, lambda row: name_of(row["state"]["provider"])),
            "by_purpose": counts_by(rows, lambda row: name_of(row["classification"]["purpose"])),
            "by_publication_status": counts_by(
                rows, lambda row: name_of(row["classification"]["publication_status"])
            ),
            "by_tool": counts_by(rows, lambda row: name_of(row["tool"]["name"])),
            "by_workload": counts_by(rows, lambda row: name_of(row["target"]["bucket"])),
            "by_capacity_status": counts_by(
                rows, lambda row: name_of(row["classification"]["capacity_status"])
            ),
            "by_replay_timing": counts_by(
                rows, lambda row: name_of(row["classification"]["replay_timing"])
            ),
            "skipped_non_terminal": len(skipped),
            "withheld_attempts": len(withheld),
        },
        "disclosures": [entry for entry in disclosures if entry.get("affects") != []],
        "files": [],
        "data_as_of": max((str(row["state"]["settled_at"] or "") for row in rows), default=""),
        "published_at": None,
    }
    return Release(
        spec=spec,
        rows=rows,
        fixtures=fixtures,
        subjects=subjects,
        manifest=manifest,
        skipped=skipped,
    )


@dataclass(frozen=True)
class IndexEntry:
    """One release as the index lists it, read from its own committed manifest."""

    release_id: str
    title: str
    status: str
    published_at: str


def release_index(output_root: Path, current: IndexEntry) -> list[IndexEntry]:
    """Every release under ``output_root``, the one being exported included.

    Called before anything is written. Each other release is read from its
    committed ``manifest.json`` and nothing else; its directory is never
    written. Newest first by ``published_at``, then by release id. An output
    root, a release directory or a manifest that cannot be read refuses the
    export rather than dropping a release from the index silently: the
    directory listing reports its errors, and a directory with no manifest at
    all is simply not a release.
    """
    entries = {current.release_id: current}
    try:
        with os.scandir(output_root) as listing:
            directories = sorted(entry.name for entry in listing if entry.is_dir())
    except FileNotFoundError:
        directories = []
    except OSError as exc:
        raise ExportError(f"{output_root} cannot be listed for the index: {exc}") from None
    for name in directories:
        if name == current.release_id:
            continue
        manifest_path = output_root / name / "manifest.json"
        try:
            raw = manifest_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ExportError(f"{manifest_path} cannot be listed in the index: {exc}") from None
        try:
            manifest = json.loads(raw)
            entry = IndexEntry(
                release_id=str(manifest["release_id"]),
                title=str(manifest["title"]),
                status=str(manifest["status"]),
                published_at=str(manifest["published_at"]),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise ExportError(f"{manifest_path} cannot be listed in the index: {exc}") from None
        if entry.release_id != name:
            raise ExportError(
                f"{manifest_path} names release {entry.release_id!r} in directory {name!r}"
            )
        entries[entry.release_id] = entry

    def newest_first(entry: IndexEntry) -> tuple[float, str]:
        try:
            moment = datetime.fromisoformat(entry.published_at).timestamp()
        except ValueError:
            raise ExportError(
                f"release {entry.release_id} has no ISO published_at ({entry.published_at!r})"
            ) from None
        return (-moment, entry.release_id)

    return sorted(entries.values(), key=newest_first)


def readme_text(release: Release, index: Sequence[IndexEntry] | None = None) -> str:
    listed = (
        list(index)
        if index is not None
        else [
            IndexEntry(
                release.spec.release_id,
                release.spec.title,
                release.spec.status,
                str(release.manifest.get("published_at") or release.manifest["data_as_of"]),
            )
        ]
    )
    releases = "\n".join(
        f"- [`{entry.release_id}/`]({entry.release_id}/) — {entry.title}\n"
        f"  (`{entry.status}`, published {entry.published_at[:10]})"
        for entry in listed
    )
    return f"""# Public results

Each directory below is one release: the run records of one part of this
study, with a handwritten report (`REPORT.md`) that says what ran, what it
returned and what the release may not be read to say. Start with a release's
report; [`RESULTS.md`](../RESULTS.md) summarises the findings across
releases. What a release may be used to claim is set by its
`manifest.json.claim_ceiling`.

## Releases

{releases}

## Release contract

- **Public projection, not original evidence.** `attempts.jsonl` is the
  canonical *public* dataset: an allowlisted projection of the private
  campaign ledger, generated by code. The campaign ledger, the provider
  request, the per-attempt `result.json`, the console logs and the listing
  products stay private. Each row's `evidence[]` lists the evidence recorded
  for the attempt, why it is withheld, and its SHA-256 digest where one was
  recorded; an attempt with missing evidence has an empty array.
- **Auditable, not independently reproducible.** A reader can inspect the
  published configurations, image digests, fixture digests and recorded
  outcomes. A row whose evidence is missing says so (`state.evidence`), and a
  disclosure that rests on a private operational record names it. A reader
  cannot rerun the identical replay experiment from this repository alone: the
  fixture bytes and the original evidence store are not published, and the
  source buckets are mutable, so re-listing one yields a new fixture, not the
  old digest.
- **Generated, with one exception.** `attempts.jsonl`, `summary.csv`,
  `fixtures.json`, `subjects.json` and, where a release has figures, the SVGs
  in `charts/` and the CSV rows behind them are written by the exporter.
  Never edit them; regenerate. `REPORT.md` is the exception: it is written by
  hand and sealed with the rest.
- **Bounded claims.** `manifest.json.claim_ceiling` states in machine-readable
  form what the release may be used to claim. Prose and figures are bounded by
  it.
- **Mutable until tagged, immutable after.** A release directory may be
  regenerated or resealed while it lives on a draft branch. It becomes
  immutable when an annotated tag or GitHub Release names it; from then on a
  correction is a new release whose manifest names what it supersedes, and the
  old directory is not touched.

## Files in a release

| File | Role |
| --- | --- |
| `REPORT.md` | Written companion: what ran, what it returned, the limits. Handwritten, sealed |
| `manifest.json` | Identity, status, claim ceiling, commit, counts, checksums, disclosures |
| `attempts.jsonl` | One compact JSON object per attempt — the canonical public dataset |
| `summary.csv` | Flat scalar view of the same rows, for spreadsheets |
| `fixtures.json` | Per fixture: source, digest, staged count or null, observed counts, shape |
| `subjects.json` | Per tool: versions, image and slice digests, modes seen, capsule path |
| `charts/*.svg`, `charts/*.csv` | Figures, where a release has them, and the rows behind each |
| `checksums.sha256` | SHA-256 of every other file in the release |

`checksums.sha256` and the manifest's file digests are integrity metadata:
they let a reader confirm the files they hold are the files that were sealed
together. They are not a signature. Anyone editing a release can regenerate
them, so the authentic boundary is the Git commit or tag, not the checksum
file.

`results/latest.json` points at the release exported most recently; the list
under [Releases](#releases) holds every release, newest first by its
`published_at`. Durable claims should cite a release path, not `latest`.

## Schema versions

- Row schema: `{ROW_SCHEMA_VERSION}` (`attempts.jsonl`, field `schema_version`)
- Exporter: `{EXPORTER_VERSION}` (`manifest.json.source.exporter_version`)
- Derived-rate formula: `{FORMULA_VERSION}`
  (`derived.wall_keys_per_second` is `row_count / wall_seconds` rounded to
  three decimal places, computed only when the row count is available and
  wall seconds are positive, and `null` otherwise). A release whose claim
  ceiling sets `wall_time_comparison` to `false` leaves this rate out of both
  `attempts.jsonl` and `summary.csv`.

A reader that understands version *N* must refuse a file at *N+1* rather than
reinterpret it.

## Nulls, failures, and diagnostics

An unavailable metric is `null` in `attempts.jsonl` and an empty field in
`summary.csv`, never `0` and never `"-"`; a recorded zero is a value. Failed,
cancelled and evidence-less attempts are rows, not omissions.
`classification.publication_status` says `measurement` only when the row
passed the campaign's own measurement gate: a replay row with `purpose ==
measurement`, `capacity_status == CALIBRATED`, `replay_timing ==
TIMING_VALID` and `replay.evidence_state == COMPLETE`. That status is about
the instrument behind one row. What a release may be read to say is set by its
`claim_ceiling`, and a diagnostic release can hold `measurement` rows. A
live-S3 row is not yet publishable as a measurement. A measurement-purpose row
that fails the gate stays in the data as `measurement_refused`: the run is
recorded, its timing is not a measurement, and no figure draws it.

A fixture's `object_count` is the staged count or `null`, and
`object_count_source` says which record it came from: `staged-bundle-summary`
(the bundle's staged `fixture.json`) or `seekparquet-manifest` (the sum of the
part row counts in a SeekParquet manifest whose SHA-256 is the fixture digest).
It is never inferred from what a tool returned; `observed_row_counts` carries
that separately, and "count matched the fixture" is only ever said against a
staged count. A report may state a lower expected count for a tool or mode
that leaves out certain keys, such as directory markers, and says which keys
and why. A matching count is not key-by-key agreement.

## Correction policy

1. Never rewrite a tagged release.
2. Publish a new release with `status: erratum` (or a normal release naming the
   supersession) and record what changed in its manifest.
3. Record the supersession in the new release and in this index, not in the
   old directory.

## Regenerating and validating

```
uv run python -m benchmark.public_export \\
    --state <campaign.db> \\
    --release benchmark/publication/{release.spec.release_id}.yaml \\
    --output results
uv run python -m benchmark.public_validate --release-dir results/{release.spec.release_id}
```

The exporter needs the private ledger and the private evidence store, and it
refuses a release whose spec sets `frozen_at_tag`: a tagged release is
regenerated only from a checkout of its tag (`benchmark/docs/publishing.md`,
"Freezing a release at its tag"). The validator needs neither: it reads only
the committed files, and CI runs it on every change. What it checks is
integrity and structure: every file is checksummed
and the digests match, rows are unique and in stable order, `summary.csv` and
the chart CSVs cite rows that exist, no row is relabelled a measurement, no
fixture's count is inferred from subject output, and no file carries a private
pattern. It does not re-derive every CSV cell or chart value from the JSONL,
and it does not check prose against the data; the release report is reviewed
by hand for that.
"""


RELEASE_FILES = (
    "attempts.jsonl",
    "summary.csv",
    "fixtures.json",
    "subjects.json",
    "manifest.json",
    "checksums.sha256",
)
"""Every generated file of a release directory; charts are checked by the renderer."""


def refuse_aliased_destinations(
    directory: Path, paths: Sequence[Path], index: Sequence[Path]
) -> None:
    """Refuse, before any write, a destination that is a link or lies outside its place.

    Every release file must be a plain entry inside the release directory, which
    is itself no link; the index files must be plain entries at the output
    root. A link left in the tree (a stale path, a copy made with ``cp -s``)
    would otherwise carry this export's writes into another release.
    """
    if directory.is_symlink():
        raise ExportError(f"{directory} is a symlink; a release directory must be its own")
    root = directory.parent.resolve()
    own = root / directory.name
    for path in [*paths, *index]:
        if path.is_symlink():
            raise ExportError(f"{path} is a symlink; every destination must be a plain file")
    for path in paths:
        parent = path.parent.resolve()
        if parent != own and own not in parent.parents:
            raise ExportError(f"{path} resolves outside the release directory {own}")
    for path in index:
        if path.parent.resolve() != root:
            raise ExportError(f"{path} resolves outside the results root {root}")


RELEASE_ROOT_FILES = frozenset(
    {
        "attempts.jsonl",
        "summary.csv",
        "fixtures.json",
        "subjects.json",
        "manifest.json",
        "checksums.sha256",
        *HANDWRITTEN_FILES,
    }
)
"""Every file a release directory may hold at its root; the rest is `charts/`."""


def unexpected_release_files(directory: Path) -> list[str]:
    """What a release directory holds beyond its closed file set.

    The set: ``RELEASE_ROOT_FILES`` at the root, and in ``charts/`` only a
    chart's figure and CSV (``charts/<chart id>.svg``, ``.csv``). Nothing else is
    sealed or passes validation, whatever the release's ceiling.
    """
    found: list[str] = []
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory)
        name = relative.as_posix()
        if path.is_dir() and not path.is_symlink():
            if name != "charts":
                found.append(f"{name}/")
            continue
        if len(relative.parts) == 1 and name in RELEASE_ROOT_FILES:
            continue
        if (
            len(relative.parts) == 2
            and relative.parts[0] == "charts"
            and relative.suffix in {".svg", ".csv"}
            and public_render.CHART_ID.fullmatch(relative.stem) is not None
        ):
            continue
        found.append(name)
    return found


def refuse_unexpected_release_files(directory: Path) -> None:
    """Refuse, before sealing, a release directory holding a file it may not."""
    if not directory.is_dir():
        return
    unexpected = unexpected_release_files(directory)
    if unexpected:
        raise ExportError(
            f"{directory} holds files a release may not ({', '.join(unexpected)}); "
            "remove them before sealing"
        )


def enclosing_release(path: Path) -> Path | None:
    """The release directory ``path`` lies in or is, judged by a release manifest.

    ``path`` is resolved and it and every ancestor are looked at for a
    ``manifest.json`` that names a release.
    """
    resolved = path.resolve()
    for candidate in (resolved, *resolved.parents):
        manifest = candidate / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            document = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(document, Mapping) and "release_id" in document:
            return candidate
    return None


def refuse_destination_of_another_release(
    output_root: Path, directory: Path, release_id: str
) -> None:
    """Refuse an output root inside a release, or a directory holding another one.

    The output root may not be, or lie inside, any existing release directory;
    and if the release directory already holds a manifest, it must name the
    release being exported.
    """
    enclosing = enclosing_release(output_root)
    if enclosing is not None:
        raise ExportError(
            f"the output root {output_root} is inside the release directory {enclosing}; "
            "a release is written beside the others, never inside one"
        )
    manifest = directory / "manifest.json"
    if manifest.exists():
        try:
            existing = json.loads(manifest.read_text(encoding="utf-8")).get("release_id")
        except (OSError, ValueError, AttributeError):
            raise ExportError(f"{manifest} cannot be read to confirm whose release it is") from None
        if existing != release_id:
            raise ExportError(
                f"{directory} holds release {existing!r}, not {release_id!r}; refusing to "
                "write over another release"
            )


def refuse_undeclared_figures(spec: Path | None, charts: Path) -> None:
    """Refuse a charts directory holding figures the chart spec no longer declares.

    Sealing them would authenticate figures no spec stands behind; remove them,
    or declare them again, first.
    """
    stale = public_render.undeclared_figures(spec, charts)
    if stale:
        raise ExportError(
            f"{charts} holds figures no chart spec declares ({', '.join(stale)}); "
            "remove them or declare them before sealing"
        )


def render_release(release: Release, output_root: Path, *, chart_spec: Path | None) -> list[Path]:
    """Write every file of the release, then seal it with its own checksums.

    Everything that can refuse runs before the first write: the frozen-release
    and link guards, stale figures, the chart spec against the claim ceiling,
    and the results index (every sibling manifest read, the index text checked
    for private patterns). Each file is then replaced atomically in its own
    directory.
    """
    release_id = canonical_release_id(release.spec.release_id, release.spec.path)
    refuse_frozen(release.spec.release_id, release.spec, "export")

    def destinations(root: Path, chart_files: Sequence[Path]) -> list[Path]:
        directory = root / release_id
        return [
            root,
            directory,
            root / "latest.json",
            root / "README.md",
            *(directory / name for name in (*RELEASE_FILES, "charts")),
            *chart_files,
        ]

    # The frozen-release guard sees the paths as written, as before.
    written_as = output_root / release_id
    refuse_frozen_destinations(
        destinations(
            output_root,
            public_render.chart_paths(chart_spec, written_as / "charts")
            if chart_spec is not None
            else [],
        ),
        "export",
    )
    # Then the output root is resolved once, and every later check and write is
    # anchored to it, final components unresolved so a link there is seen.
    output_root = output_root.resolve()
    directory = output_root / release_id
    chart_files = (
        public_render.chart_paths(chart_spec, directory / "charts")
        if chart_spec is not None
        else []
    )
    refuse_frozen_destinations(destinations(output_root, chart_files), "export")
    refuse_aliased_destinations(
        directory,
        [*(directory / name for name in (*RELEASE_FILES, "charts")), *chart_files],
        [output_root / "latest.json", output_root / "README.md"],
    )
    refuse_destination_of_another_release(output_root, directory, release_id)
    refuse_unexpected_release_files(directory)
    refuse_undeclared_figures(chart_spec, directory / "charts")
    if chart_spec is not None and public_render.forbids_wall_time(release.spec.claim_ceiling):
        public_render.refuse_wall_time_charts(chart_spec)

    manifest = dict(release.manifest)
    manifest["published_at"] = manifest["published_at"] or manifest["data_as_of"]
    # The index lists every release present; `latest` is the one being exported.
    index = release_index(
        output_root,
        IndexEntry(
            release.spec.release_id,
            release.spec.title,
            release.spec.status,
            str(manifest["published_at"]),
        ),
    )
    latest = json_bytes(
        {
            "schema_version": ROW_SCHEMA_VERSION,
            "release_id": release.spec.release_id,
            "status": release.spec.status,
            "path": f"{RELEASE_DIRNAME}/{release.spec.release_id}/",
            "source_commit": release.manifest["source"]["repository_commit"],
            "published_at": manifest["published_at"],
        }
    )
    readme = readme_text(release, index).encode()
    for name, payload in (("latest.json", latest), ("README.md", readme)):
        hits = forbidden_hits(payload.decode())
        if hits:
            raise ExportError(f"results/{name} would publish {', '.join(sorted(set(hits)))}")

    # Created along the anchored path every check above was made on.
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    def write(relative: str, payload: bytes) -> None:
        path = directory / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        public_render.write_atomically(path, payload)
        written.append(path)

    write("attempts.jsonl", jsonl_bytes(release.rows))
    write(
        "summary.csv",
        summary_csv(
            release.rows,
            release.fixtures,
            omit_rates=public_render.forbids_wall_time(release.spec.claim_ceiling),
        ).encode(),
    )
    write("fixtures.json", json_bytes(release.fixtures))
    write("subjects.json", json_bytes(release.subjects))
    if chart_spec is not None:
        written.extend(
            public_render.render_charts(
                chart_spec,
                rows=release.rows,
                output_dir=directory / "charts",
                fixtures=release.fixtures,
                claim_ceiling=release.spec.claim_ceiling,
            )
        )

    # The report is written by hand, not generated, and the exporter must not
    # touch its text -- but it is part of the release a reader receives, so it
    # is sealed with everything else. Leaving it outside the seal would mean a
    # release whose prose could be edited without the checksums noticing, and
    # would fail `public_validate`'s "checksums cover every file" rule the
    # moment the report was added.
    for companion in HANDWRITTEN_FILES:
        path = directory / companion
        if path.is_file():
            written.append(path)

    manifest["files"] = [
        {
            "path": path.relative_to(directory).as_posix(),
            "sha256": sha256_hex(path.read_bytes()),
            "bytes": path.stat().st_size,
        }
        for path in sorted(written, key=lambda item: item.relative_to(directory).as_posix())
    ]
    write("manifest.json", json_bytes(manifest))

    checksums = "".join(
        f"{sha256_hex(path.read_bytes())}  {path.relative_to(directory).as_posix()}\n"
        for path in sorted(written, key=lambda item: item.relative_to(directory).as_posix())
    )
    public_render.write_atomically(directory / "checksums.sha256", checksums.encode())
    public_render.write_atomically(output_root / "latest.json", latest)
    public_render.write_atomically(output_root / "README.md", readme)
    return [*written, directory / "checksums.sha256"]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export one public result release.")
    parser.add_argument("--state", default=STATE_FILENAME, help="campaign.db path (sqlite3).")
    parser.add_argument("--release", type=Path, required=True, help="release spec YAML.")
    parser.add_argument("--output", type=Path, default=Path(RELEASE_DIRNAME))
    parser.add_argument(
        "--charts",
        type=Path,
        default=None,
        help=(
            "chart spec YAML; default <release-id>.charts.yaml beside the release spec, if "
            "present. A release with no chart spec publishes no figures."
        ),
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Content-addressed evidence cache; makes a re-export cheap and stable.",
    )
    parser.add_argument("--adapter-root", default=report.DEFAULT_ADAPTER_ROOT)
    parser.add_argument("--repo-root", type=Path, default=Path(report.DEFAULT_ADAPTER_ROOT).parent)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        spec = load_release_spec(args.release)
        with ledger(args.state, readonly=True) as con, evidence_cache(args.cache_dir):
            release = build_release(
                attempt_rows(con),
                spec=spec,
                commit=repository_commit(args.repo_root),
                repo_root=args.repo_root.resolve(),
                adapter_root=args.adapter_root,
            )
        charts = args.charts or public_render.release_chart_spec(
            spec.release_id, args.release.parent
        )
        written = render_release(release, args.output, chart_spec=charts)
    except (ExportError, public_render.RenderError, OSError, KeyError, ValueError) as exc:
        print(f"public-export: {exc}", file=sys.stderr)
        return 1
    print(
        f"public-export: {len(release.rows)} attempt(s), {len(written)} file(s) under "
        f"{args.output / spec.release_id}"
    )
    if release.skipped:
        print(f"public-export: skipped {len(release.skipped)} non-terminal attempt(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
