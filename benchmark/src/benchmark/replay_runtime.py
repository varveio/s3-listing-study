"""Raw worker-side replay readiness, metric, and host-resource observations."""

from __future__ import annotations

import functools
import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar
from xml.etree import ElementTree

from benchmark import gcs, procs
from benchmark.contract import canonical_json
from benchmark.replay import (
    HOST_CGROUP_MOUNT,
    HOST_EVIDENCE_VERSION,
    REPLAY_ENDPOINT_URL,
    REPLAY_METRICS_URL,
    ReplayConfig,
    allocation_cpu_sets,
    host_resource_summary,
)
from benchmark.replay import format_cpuset as format_cpuset

_T = TypeVar("_T")

REPLAY_READINESS_TIMEOUT_S = 600
REPLAY_HTTP_TIMEOUT_S = 5.0
REPLAY_READINESS_POLL_S = 1.0
REPLAY_SAMPLE_INTERVAL_S = 10.0
REPLAY_HEARTBEAT_INTERVAL_S = 60.0
WARMUP_TIMEOUT_S = 180.0
WARMUP_REQUEST_TIMEOUT_S = 30.0
WARMUP_ANCHOR_LIMIT = 4096
_S3_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"


def evidence() -> dict[str, object]:
    return {
        "readiness": None,
        "warmup": None,
        "before": None,
        "samples": [],
        "resource_samples": [],
        "after": None,
        "errors": [],
        # Host-side observations beside the CPU samples: evidence, never a gate.
        # Older attempts have no such key; readers treat its absence as "not
        # recorded" (replay.host_resource_summary).
        "host": None,
    }


def _http_get(url: str, *, expect_json: bool) -> dict[str, object] | None:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=REPLAY_HTTP_TIMEOUT_S) as response:
        if response.status != 200:
            raise OSError(f"HTTP {response.status}")
        if not expect_json:
            response.read()
            return None
        document = json.load(response)
    if not isinstance(document, dict):
        raise ValueError("metrics response is not a JSON object")
    return document


def wait_for_replay() -> dict[str, object]:
    """Wait for the sidecar before the subject clock starts."""
    started = time.monotonic()
    attempts = 0
    last_error: str | None = None
    while time.monotonic() - started < REPLAY_READINESS_TIMEOUT_S:
        attempts += 1
        try:
            _http_get(f"{REPLAY_METRICS_URL}/healthz", expect_json=False)
            return {
                "state": "ready",
                "wait_ms": round((time.monotonic() - started) * 1000),
                "attempts": attempts,
                "last_error": last_error,
            }
        except (OSError, ValueError, urllib.error.URLError) as exc:
            last_error = str(exc)
        remaining = REPLAY_READINESS_TIMEOUT_S - (time.monotonic() - started)
        if remaining > 0:
            time.sleep(min(REPLAY_READINESS_POLL_S, remaining))
    return {
        "state": "failed",
        "wait_ms": round((time.monotonic() - started) * 1000),
        "attempts": attempts,
        "last_error": last_error,
    }


def _warmup_get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": "application/xml"})
    with urllib.request.urlopen(request, timeout=WARMUP_REQUEST_TIMEOUT_S) as response:
        if response.status != 200:
            raise OSError(f"HTTP {response.status}")
        return bytes(response.read())


def _warmup_listing(body: bytes) -> tuple[list[str], list[str]]:
    """The common prefixes and object keys of one ListObjectsV2 response, in document order."""
    root = ElementTree.fromstring(body)
    # ``<Prefix>`` also names the request's own prefix at the top level; keep only children.
    prefixes = [
        element.text or ""
        for common in root.iter(f"{_S3_NS}CommonPrefixes")
        for element in common.iter(f"{_S3_NS}Prefix")
        if element.text
    ]
    keys = [element.text or "" for element in root.iter(f"{_S3_NS}Key") if element.text]
    return prefixes, keys


def warm_up(
    config: ReplayConfig, bucket: str, *, endpoint_url: str = REPLAY_ENDPOINT_URL
) -> dict[str, object]:
    """Drive the declared warm-up against the replay endpoint before the subject clock starts.

    Structure probes walk the delimiter tree breadth-first from the root, so the request set is a
    deterministic function of the fixture and the declared count. Keys those responses return are
    the ``start-after`` anchors for pivot probes (``max-keys=1``) and worker pages
    (``max-keys=1000``), spread evenly over the sorted anchor list. Requests run ``in_flight`` at a
    time; the whole phase is bounded by a wall-clock budget and every count actually issued is
    recorded, so a truncated warm-up is visible rather than silent.
    """
    declared = dict(config.backend.warmup or ())
    if not declared:
        return {"state": "skipped", "requested": None}
    started = time.monotonic()
    in_flight = max(1, int(declared["in_flight"]))
    base = f"{endpoint_url.rstrip('/')}/{bucket}"
    issued = dict.fromkeys(("structure_probes", "pivot_probes", "worker_pages"), 0)
    failures: list[str] = []
    anchors: list[str] = []
    seen: set[str] = set()
    queue: deque[str] = deque([""])
    truncated = False

    def budget_left() -> bool:
        return time.monotonic() - started < WARMUP_TIMEOUT_S

    def fetch(query: str) -> bytes | None:
        try:
            return _warmup_get(f"{base}?{query}")
        except (OSError, ValueError, urllib.error.URLError) as exc:
            if len(failures) < 20:
                failures.append(str(exc))
            return None

    with ThreadPoolExecutor(max_workers=in_flight, thread_name_prefix="replay-warmup") as pool:
        target = int(declared["structure_probes"])
        while issued["structure_probes"] < target and queue and budget_left():
            wave = [
                queue.popleft()
                for _ in range(min(in_flight, target - issued["structure_probes"], len(queue)))
            ]
            queries = [
                "list-type=2&delimiter=%2F&max-keys=1000&prefix=" + urllib.parse.quote(prefix)
                for prefix in wave
            ]
            for body in pool.map(fetch, queries):
                issued["structure_probes"] += 1
                if body is None:
                    continue
                try:
                    prefixes, keys = _warmup_listing(body)
                except ElementTree.ParseError as exc:
                    if len(failures) < 20:
                        failures.append(f"unparseable listing: {exc}")
                    continue
                for prefix in prefixes:
                    if prefix not in seen:
                        seen.add(prefix)
                        queue.append(prefix)
                if len(anchors) < WARMUP_ANCHOR_LIMIT:
                    anchors.extend(keys[: WARMUP_ANCHOR_LIMIT - len(anchors)])
        if issued["structure_probes"] < target:
            truncated = True

        anchors = sorted(set(anchors))
        for name, max_keys in (("pivot_probes", 1), ("worker_pages", 1000)):
            target = int(declared[name])
            if target == 0:
                continue
            if not anchors:
                truncated = True
                continue
            step = max(1, len(anchors) // target)
            chosen = [anchors[(index * step) % len(anchors)] for index in range(target)]
            queries = [
                f"list-type=2&max-keys={max_keys}&start-after=" + urllib.parse.quote(anchor)
                for anchor in chosen
            ]
            for offset in range(0, len(queries), in_flight):
                if not budget_left():
                    truncated = True
                    break
                for _body in pool.map(fetch, queries[offset : offset + in_flight]):
                    issued[name] += 1

    return {
        "state": "truncated" if truncated else "complete",
        "requested": declared,
        "issued": issued,
        "distinct_prefixes": len(seen),
        "anchors": len(anchors),
        "failures": len(failures),
        "failure_samples": failures[:5],
        "duration_ms": round((time.monotonic() - started) * 1000),
    }


def scrape_metrics(
    evidence: dict[str, object], phase: str, *, elapsed_s: float | None = None
) -> dict[str, object] | None:
    try:
        metrics = _http_get(f"{REPLAY_METRICS_URL}/metrics", expect_json=True)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        errors = evidence["errors"]
        assert isinstance(errors, list)
        errors.append({"phase": phase, "error": str(exc)})
        return None
    observation: dict[str, object] = {
        "observed_at": datetime.now(UTC).isoformat(),
        "metrics": metrics,
    }
    if elapsed_s is not None:
        observation["elapsed_s"] = round(elapsed_s, 3)
    return observation


def _cpuset_jiffies(cpus: set[int], proc_stat: Path = Path("/proc/stat")) -> tuple[int, int]:
    busy = total = 0
    found: set[int] = set()
    for line in proc_stat.read_text().splitlines():
        name, separator, rest = line.partition(" ")
        if not separator or not name.startswith("cpu") or name == "cpu":
            continue
        try:
            index = int(name.removeprefix("cpu"))
        except ValueError:
            continue
        if index not in cpus:
            continue
        fields = [int(value) for value in rest.split()]
        if len(fields) < 4:
            raise ValueError(f"{proc_stat} has a short {name} row")
        idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
        total += sum(fields)
        busy += sum(fields) - idle
        found.add(index)
    if found != cpus:
        raise ValueError(f"{proc_stat} has no rows for CPU(s) {sorted(cpus - found)}")
    return busy, total


def _host_memory_and_load(proc_root: Path = Path("/proc")) -> tuple[int, float]:
    available_kb = next(
        (
            int(line.split()[1])
            for line in (proc_root / "meminfo").read_text().splitlines()
            if line.startswith("MemAvailable:")
        ),
        None,
    )
    if available_kb is None:
        raise ValueError(f"{proc_root / 'meminfo'} has no MemAvailable row")
    load1 = float((proc_root / "loadavg").read_text().split()[0])
    if not math.isfinite(load1) or load1 < 0:
        raise ValueError(f"{proc_root / 'loadavg'} has an invalid one-minute load")
    return available_kb, load1


def parse_cpulist(text: str) -> frozenset[int]:
    """A kernel CPU list (``cpuset.cpus``: ``0-1,4-5``) as a set; empty text is the empty set."""
    cpus: set[int] = set()
    for part in text.strip().split(","):
        if not part:
            continue
        low, separator, high = part.partition("-")
        start = int(low)
        end = int(high) if separator else start
        if end < start:
            raise ValueError(f"invalid CPU range {part!r}")
        cpus.update(range(start, end + 1))
    return frozenset(cpus)


def parse_pressure(text: str) -> dict[str, dict[str, float | int]]:
    """One ``/proc/pressure/<resource>`` file: its ``some`` and ``full`` lines.

    ``avg10``/``avg60``/``avg300`` are the percentage of wall time some (or all)
    non-idle tasks stalled on the resource over that window; ``total`` is the
    cumulative stall in microseconds (``Documentation/accounting/psi.rst``).
    """
    lines: dict[str, dict[str, float | int]] = {}
    for line in text.splitlines():
        kind, *fields = line.split()
        if kind not in ("some", "full"):
            raise ValueError(f"unexpected pressure line {line!r}")
        values = dict(field.split("=", 1) for field in fields)
        lines[kind] = {
            "avg10": float(values["avg10"]),
            "avg60": float(values["avg60"]),
            "avg300": float(values["avg300"]),
            "total_us": int(values["total"]),
        }
    if "some" not in lines:
        raise ValueError("pressure file has no 'some' line")
    return lines


DISKSTATS_FIELDS = (
    "reads",
    "reads_merged",
    "sectors_read",
    "read_ms",
    "writes",
    "writes_merged",
    "sectors_written",
    "write_ms",
    "in_flight",
    "io_ms",
    "weighted_io_ms",
)
"""The first eleven counters after a device name in ``/proc/diskstats``
(``Documentation/admin-guide/iostats.rst``); a sector there is always 512 bytes."""


def parse_diskstats(text: str, devices: Iterable[str]) -> dict[str, dict[str, int]]:
    """The cumulative counters of each named device in a ``/proc/diskstats`` text."""
    wanted = set(devices)
    counters: dict[str, dict[str, int]] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3 + len(DISKSTATS_FIELDS) or fields[2] not in wanted:
            continue
        counters[fields[2]] = {
            name: int(value) for name, value in zip(DISKSTATS_FIELDS, fields[3:], strict=False)
        }
    return counters


def whole_disks(sys_block: Path = Path("/sys/block")) -> tuple[str, ...]:
    """Block devices backed by a device: ``/sys/block`` entries with a ``device`` link.

    Loop, RAM, zram and device-mapper entries have none, so a partition or a
    dm-verity root is never counted twice beside the disk under it. On the
    Batch VM the one such device is the boot disk the server and subject share.
    """
    try:
        return tuple(
            sorted(entry.name for entry in sys_block.iterdir() if (entry / "device").exists())
        )
    except OSError:
        return ()


def _own_cgroup_membership(proc_root: Path) -> str | None:
    try:
        for line in (proc_root / "self" / "cgroup").read_text().splitlines():
            if line.startswith("0::"):
                return line.removeprefix("0::")
    except OSError:
        return None
    return None


_CGROUP_SEARCH_DEPTH = 4


HOST_CGROUP_ROOTS = (Path(HOST_CGROUP_MOUNT), Path("/sys/fs/cgroup"))
"""Where the worker looks for the server's cgroup, in order: the host tree the
provider mounts read-only into a replay subject, then the worker's own view."""


def find_server_cgroup(
    server_cpus: Iterable[int],
    *,
    cgroup_roots: Sequence[Path] = HOST_CGROUP_ROOTS,
    own_cgroup: Path | None = None,
    proc_root: Path = Path("/proc"),
) -> dict[str, object]:
    """Locate the replay server container's cgroup by the cpuset Docker gave it.

    The provider starts the server with ``--cpuset-cpus`` set to the server
    cpuset, which no other container on the VM has, so a cgroup whose
    ``cpuset.cpus`` is exactly that set and which carries memory accounting is
    the server's. Only a cgroup tree that shows sibling containers can contain
    it, so the first of ``cgroup_roots`` that exists is searched: the host tree
    mounted at ``HOST_CGROUP_MOUNT`` when the provider rendered it, else the
    worker's own ``/sys/fs/cgroup``, which in Docker's default private cgroup
    namespace shows only the worker's container. Anything but one match is
    ``not_visible`` or ``ambiguous`` -- recorded as such, never guessed.
    """
    absent = [root for root in cgroup_roots if not root.is_dir()]
    cgroup_root = next((root for root in cgroup_roots if root.is_dir()), None)
    if cgroup_root is None:
        return {
            "state": "not_visible",
            "cgroup_root": None,
            "reason": "no cgroup tree is mounted at " + ", ".join(map(str, cgroup_roots)),
        }
    wanted = frozenset(server_cpus)
    matches: list[Path] = []
    for directory, subdirectories, files in os.walk(cgroup_root):
        path = Path(directory)
        if len(path.relative_to(cgroup_root).parts) >= _CGROUP_SEARCH_DEPTH:
            subdirectories.clear()
        if "cpuset.cpus" not in files or "memory.current" not in files:
            continue
        if own_cgroup is not None and path == own_cgroup:
            continue
        try:
            cpus = parse_cpulist((path / "cpuset.cpus").read_text())
        except (OSError, ValueError):
            continue
        if cpus == wanted:
            matches.append(path)
    if len(matches) == 1:
        return {"state": "found", "cgroup_root": str(cgroup_root), "path": str(matches[0])}
    if matches:
        return {
            "state": "ambiguous",
            "cgroup_root": str(cgroup_root),
            "paths": sorted(map(str, matches)),
        }
    membership = _own_cgroup_membership(proc_root)
    reason = f"no cgroup under {cgroup_root} has cpuset.cpus {format_cpuset(wanted)}"
    if absent:
        reason += f"; no host cgroup tree is mounted at {', '.join(map(str, absent))}"
    if membership == "/" and cgroup_root == cgroup_roots[-1]:
        reason += (
            "; this worker's cgroup namespace is private (its own cgroup is '/'), "
            "so sibling containers are not visible"
        )
    return {
        "state": "not_visible",
        "cgroup_root": str(cgroup_root),
        "own_membership": membership,
        "reason": reason,
    }


def _cgroup_memory(directory: Path) -> dict[str, int | None]:
    """``memory.current``; where the kernel has them, ``memory.peak`` (5.19+)
    and the ``oom`` and ``oom_kill`` counts of ``memory.events``."""
    current = int((directory / "memory.current").read_text())
    try:
        peak: int | None = int((directory / "memory.peak").read_text())
    except FileNotFoundError:
        peak = None
    events: dict[str, int] = {}
    try:
        for line in (directory / "memory.events").read_text().splitlines():
            name, _, value = line.partition(" ")
            events[name] = int(value)
    except FileNotFoundError:
        pass
    return {
        "current_bytes": current,
        "peak_bytes": peak,
        "oom": events.get("oom"),
        "oom_kill": events.get("oom_kill"),
    }


def _cgroup_anon_bytes(directory: Path) -> int:
    for line in (directory / "memory.stat").read_text().splitlines():
        name, _, value = line.partition(" ")
        if name == "anon":
            return int(value)
    raise ValueError(f"{directory / 'memory.stat'} has no anon row")


def _meminfo_kb(proc_root: Path) -> dict[str, int]:
    rows = {}
    for line in (proc_root / "meminfo").read_text().splitlines():
        name, _, rest = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            rows[name] = int(rest.split()[0])
    if set(rows) != {"MemTotal", "MemAvailable"}:
        raise ValueError(f"{proc_root / 'meminfo'} lacks MemTotal or MemAvailable")
    return rows


@dataclass(frozen=True)
class HostProbe:
    """What the worker can read about the shared VM, fixed when sampling starts.

    Every reading is evidence beside the CPU samples, never a gate: a reading
    that fails is noted in the observation's own ``errors`` and leaves the
    replay evidence's ``errors`` (which refuse the attempt) untouched.
    """

    server_cgroup: Mapping[str, object]
    own_cgroup: Path | None
    disks: tuple[str, ...]
    proc_root: Path = Path("/proc")

    @classmethod
    def start(
        cls,
        server_cpus: Iterable[int],
        *,
        proc_root: Path = Path("/proc"),
        sys_block: Path = Path("/sys/block"),
        cgroup_roots: Sequence[Path] = HOST_CGROUP_ROOTS,
        own_cgroup: Path | None = None,
    ) -> HostProbe:
        own = own_cgroup if own_cgroup is not None else procs.cgroup_v2_directory()
        return cls(
            server_cgroup=find_server_cgroup(
                server_cpus, cgroup_roots=cgroup_roots, own_cgroup=own, proc_root=proc_root
            ),
            own_cgroup=own,
            disks=whole_disks(sys_block),
            proc_root=proc_root,
        )

    def describe(self) -> dict[str, object]:
        return {
            "version": HOST_EVIDENCE_VERSION,
            "server_cgroup": dict(self.server_cgroup),
            "subject_cgroup": None if self.own_cgroup is None else str(self.own_cgroup),
            "disk_devices": list(self.disks),
        }

    def _pressure(self, resource: str) -> dict[str, dict[str, float | int]]:
        return parse_pressure((self.proc_root / "pressure" / resource).read_text())

    def observe(self) -> dict[str, object]:
        errors: list[str] = []

        def read(what: str, reader: Callable[[], _T]) -> _T | None:
            try:
                return reader()
            except (OSError, ValueError, KeyError, IndexError) as exc:
                errors.append(f"{what}: {exc}")
                return None

        meminfo = read("meminfo", lambda: _meminfo_kb(self.proc_root))
        server_path = self.server_cgroup.get("path")
        own = self.own_cgroup
        observation: dict[str, object] = {
            "observed_at": datetime.now(UTC).isoformat(),
            "mem_total_kb": None if meminfo is None else meminfo["MemTotal"],
            "mem_available_kb": None if meminfo is None else meminfo["MemAvailable"],
            "subject_anon_bytes": (
                None if own is None else read("subject cgroup", lambda: _cgroup_anon_bytes(own))
            ),
            "server_memory": (
                read("server cgroup", lambda: _cgroup_memory(Path(server_path)))
                if self.server_cgroup.get("state") == "found" and isinstance(server_path, str)
                else None
            ),
            "pressure": {
                resource: read(f"{resource} pressure", functools.partial(self._pressure, resource))
                for resource in ("io", "memory")
            },
            "disks": read(
                "diskstats",
                lambda: parse_diskstats((self.proc_root / "diskstats").read_text(), self.disks),
            ),
        }
        observation["errors"] = errors
        return observation


def _resource_sample(
    *,
    server_cpus: set[int],
    subject_cpus: set[int],
    previous_server: tuple[int, int],
    previous_subject: tuple[int, int],
    interval_s: float,
    elapsed_s: float,
    box_vcpus: int,
) -> tuple[dict[str, object], tuple[int, int], tuple[int, int]]:
    server, subject = _cpuset_jiffies(server_cpus), _cpuset_jiffies(subject_cpus)
    available_kb, load1 = _host_memory_and_load()

    def utilization(now: tuple[int, int], before: tuple[int, int]) -> float:
        total_delta, busy_delta = now[1] - before[1], now[0] - before[0]
        if total_delta <= 0 or busy_delta < 0:
            raise ValueError("host CPU counters did not advance monotonically")
        return busy_delta / total_delta

    server_util, subject_util = (
        utilization(server, previous_server),
        utilization(subject, previous_subject),
    )
    return (
        {
            "observed_at": datetime.now(UTC).isoformat(),
            "elapsed_s": round(elapsed_s, 3),
            "interval_s": round(interval_s, 3),
            "box_vcpus": box_vcpus,
            "server_cpuset": format_cpuset(server_cpus),
            "subject_cpuset": format_cpuset(subject_cpus),
            "server_cpuset_utilization": round(server_util, 6),
            "server_cores_used": round(server_util * len(server_cpus), 3),
            "subject_cpuset_utilization": round(subject_util, 6),
            "subject_cores_used": round(subject_util * len(subject_cpus), 3),
            "host_mem_available_kb": available_kb,
            "host_load1": load1,
        },
        server,
        subject,
    )


def sample_metrics(
    evidence: dict[str, object],
    stop: threading.Event,
    replay: ReplayConfig,
    box_vcpus: int,
    heartbeat_destination: str | None = None,
) -> None:
    """Poll outside the subject clock; record raw observations and no verdict."""
    started = time.monotonic()
    allocation = replay.allocation
    server_tuple, subject_tuple = allocation_cpu_sets(allocation, box_vcpus=box_vcpus)
    server_cpus, subject_cpus = set(server_tuple), set(subject_tuple)
    try:
        previous_server, previous_subject = (
            _cpuset_jiffies(server_cpus),
            _cpuset_jiffies(subject_cpus),
        )
    except (OSError, ValueError) as exc:
        errors = evidence["errors"]
        assert isinstance(errors, list)
        errors.append({"phase": "resource-sample", "error": str(exc)})
        return
    # Host evidence: the server container's memory where its cgroup is visible,
    # memory in use outside the subject container, IO and memory pressure, and
    # the boot disk's counters. Read at the start, in every resource sample and
    # at the end, so the summary can difference the cumulative counters.
    host = HostProbe.start(server_cpus)
    host_record: dict[str, object] = {**host.describe(), "start": host.observe(), "end": None}
    evidence["host"] = host_record
    try:
        _sample_loop(
            evidence,
            stop,
            host,
            server_cpus=server_cpus,
            subject_cpus=subject_cpus,
            previous_server=previous_server,
            previous_subject=previous_subject,
            started=started,
            box_vcpus=box_vcpus,
            heartbeat_destination=heartbeat_destination,
        )
    finally:
        host_record["end"] = host.observe()
        host_record["summary"] = host_resource_summary(evidence)


def _sample_loop(
    evidence: dict[str, object],
    stop: threading.Event,
    host: HostProbe,
    *,
    server_cpus: set[int],
    subject_cpus: set[int],
    previous_server: tuple[int, int],
    previous_subject: tuple[int, int],
    started: float,
    box_vcpus: int,
    heartbeat_destination: str | None,
) -> None:
    previous_at = started
    heartbeat_sequence = 0
    next_heartbeat_s = REPLAY_HEARTBEAT_INTERVAL_S
    while not stop.wait(REPLAY_SAMPLE_INTERVAL_S):
        observed = time.monotonic()
        try:
            resource, previous_server, previous_subject = _resource_sample(
                server_cpus=server_cpus,
                subject_cpus=subject_cpus,
                previous_server=previous_server,
                previous_subject=previous_subject,
                interval_s=observed - previous_at,
                elapsed_s=observed - started,
                box_vcpus=box_vcpus,
            )
        except (OSError, ValueError) as exc:
            errors = evidence["errors"]
            assert isinstance(errors, list)
            errors.append({"phase": "resource-sample", "error": str(exc)})
            return
        resource["host"] = host.observe()
        resource_samples = evidence["resource_samples"]
        assert isinstance(resource_samples, list)
        resource_samples.append(resource)
        previous_at = observed
        observation = scrape_metrics(evidence, "sample", elapsed_s=observed - started)
        if observation is not None:
            samples = evidence["samples"]
            assert isinstance(samples, list)
            samples.append(observation)
        elapsed_s = observed - started
        if heartbeat_destination is not None and elapsed_s >= next_heartbeat_s:
            heartbeat_sequence += 1
            document = {
                "schema_version": 1,
                "sequence": heartbeat_sequence,
                "observed_at": datetime.now(UTC).isoformat(),
                "elapsed_s": round(elapsed_s, 3),
                "resource_sample": resource,
                "replay_sample": observation,
            }
            uri = heartbeat_destination.rstrip("/") + f"/live/replay-{heartbeat_sequence:06d}.json"
            try:
                gcs.upload_bytes(
                    (canonical_json(document) + "\n").encode(),
                    uri,
                    content_type="application/json",
                    create_only=True,
                )
            except Exception as exc:
                errors = evidence["errors"]
                assert isinstance(errors, list)
                errors.append({"phase": "heartbeat-upload", "uri": uri, "error": str(exc)})
            next_heartbeat_s += REPLAY_HEARTBEAT_INTERVAL_S
