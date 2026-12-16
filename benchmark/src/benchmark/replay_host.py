"""Optional host evidence beside a replay attempt: memory, pressure, disk.

Everything here is evidence, never a gate, and it is built so it cannot reach
the grading path. It runs on its own thread (:class:`HostCollector`), never on
the CPU sampler in :mod:`benchmark.replay_runtime`; it keeps its own record and
its own ``errors``, never ``replay_evidence.errors``; the worker waits for it
only for bounded times, before timing starts and after the ``after`` scrape;
and what it hands over is checked to serialise before it is published, so a
bad reading can never break ``result.json``. A host reading that fails, stalls
or returns nonsense costs this record, not the measurement.
"""

from __future__ import annotations

import copy
import functools
import math
import os
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from benchmark import procs
from benchmark.contract import canonical_json
from benchmark.replay import (
    HOST_CGROUP_MOUNT,
    HOST_EVIDENCE_VERSION,
    ReplayAllocation,
    allocation_cpu_sets,
    format_cpuset,
    host_resource_summary,
)

_T = TypeVar("_T")

HOST_SAMPLE_INTERVAL_S = 10.0
# Bounded waits, outside the subject clock: discovery before timing starts,
# the final observation after the ``after`` scrape. Past either, the worker
# goes on and the record says what it lacks.
HOST_DISCOVERY_TIMEOUT_S = 5.0
HOST_FINISH_TIMEOUT_S = 2.0
_CGROUP_SEARCH_DEPTH = 4

HOST_CGROUP_ROOTS = (Path(HOST_CGROUP_MOUNT), Path("/sys/fs/cgroup"))
"""Where the server's cgroup is looked for, in order: the host tree the provider
mounts read-only into a replay subject when asked to, then the worker's own
view, which in Docker's private cgroup namespace shows only its own container."""


def parse_cpulist(text: str) -> frozenset[int]:
    """A kernel CPU list (``cpuset.cpus``: ``0-1,4-5``) as a set; empty text is the empty set."""
    cpus: set[int] = set()
    for part in text.strip().split(","):
        if not part:
            continue
        low, separator, high = part.partition("-")
        start = int(low)
        end = int(high) if separator else start
        if start < 0 or end < start:
            raise ValueError(f"invalid CPU range {part!r}")
        cpus.update(range(start, end + 1))
    return frozenset(cpus)


def _percent(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 100.0:
        raise ValueError(f"pressure average {value!r} is not a percentage")
    return number


def _count(value: str) -> int:
    number = int(value)
    if number < 0:
        raise ValueError(f"counter {value!r} is negative")
    return number


def parse_pressure(text: str) -> dict[str, dict[str, float | int]]:
    """One ``/proc/pressure/<resource>`` file: its ``some`` and ``full`` lines.

    ``avg10``/``avg60``/``avg300`` are the percentage of wall time some (or all)
    non-idle tasks stalled on the resource over that window; ``total`` is the
    cumulative stall in microseconds (``Documentation/accounting/psi.rst``).
    Anything not a finite percentage or a non-negative count is refused.
    """
    lines: dict[str, dict[str, float | int]] = {}
    for line in text.splitlines():
        kind, *fields = line.split()
        if kind not in ("some", "full") or kind in lines:
            raise ValueError(f"unexpected pressure line {line!r}")
        values = dict(field.split("=", 1) for field in fields)
        lines[kind] = {
            "avg10": _percent(values["avg10"]),
            "avg60": _percent(values["avg60"]),
            "avg300": _percent(values["avg300"]),
            "total_us": _count(values["total"]),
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


def parse_diskstats(text: str, devices: Iterable[str]) -> dict[str, dict[str, int | str]]:
    """The cumulative counters of each named device, with its ``major:minor``."""
    wanted = set(devices)
    counters: dict[str, dict[str, int | str]] = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 3 + len(DISKSTATS_FIELDS) or fields[2] not in wanted:
            continue
        row: dict[str, int | str] = {"device": f"{int(fields[0])}:{int(fields[1])}"}
        row.update(
            (name, _count(value)) for name, value in zip(DISKSTATS_FIELDS, fields[3:], strict=False)
        )
        counters[fields[2]] = row
    return counters


def whole_disks(sys_block: Path = Path("/sys/block")) -> tuple[str, ...]:
    """Block devices backed by a device: ``/sys/block`` entries with a ``device`` link.

    Loop, RAM, zram and device-mapper entries have none, so a partition or a
    dm-verity root is never counted twice beside the disk under it. On the
    Batch VM the one such device is the boot disk the server and subject share;
    a VM with more disks records each, and the reader must not assume which.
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


def _read_limit(path: Path) -> int | None:
    """A cgroup limit file: bytes, or ``None`` for ``max``."""
    text = path.read_text().strip()
    return None if text == "max" else _count(text)


@dataclass(frozen=True)
class ServerLimits:
    """What the provider rendered for the server container, to corroborate a match."""

    cpus: frozenset[int]
    memory_bytes: int


def server_limits(allocation: ReplayAllocation, box_vcpus: int) -> ServerLimits:
    """The server's ``--cpuset-cpus`` and ``--memory`` as the provider renders them."""
    server_cpus, _subject = allocation_cpu_sets(allocation, box_vcpus=box_vcpus)
    return ServerLimits(
        cpus=frozenset(server_cpus), memory_bytes=allocation.replay_memory_gb * 1024**3
    )


def find_server_cgroup(
    limits: ServerLimits,
    *,
    cgroup_roots: Sequence[Path] = HOST_CGROUP_ROOTS,
    own_cgroup: Path | None = None,
    proc_root: Path = Path("/proc"),
) -> dict[str, object]:
    """Look for the replay server container's cgroup, and say how sure the match is.

    The first of ``cgroup_roots`` that exists is searched to a fixed depth. A
    candidate is a leaf cgroup (no child cgroups: a slice is a parent, never a
    container) whose ``cpuset.cpus`` is exactly the server cpuset, which no
    other container on the VM is given. The worker's own cgroup is excluded by
    filesystem identity (device and inode), so its alias under a host mount is
    excluded too. A candidate is then corroborated against the rendered limits:
    ``cpuset.cpus.effective``, ``memory.max`` and a zero ``memory.swap.max``.

    The server publishes no container identity (v0.6.0 ``/runtime-attestation``
    reports its own namespace's ``/sys/fs/cgroup``, cpuset and limits, and no
    id), so a match is at best ``unverified``, with what was corroborated.
    Otherwise the state is ``ambiguous`` (several), ``incomplete`` (a candidate
    or directory could not be read, so a single match proves nothing) or
    ``not_visible`` (no tree, or nothing matched). Never a guess.
    """
    roots = [root for root in cgroup_roots if root.is_dir()]
    absent = [str(root) for root in cgroup_roots if not root.is_dir()]
    if not roots:
        return {
            "state": "not_visible",
            "cgroup_root": None,
            "reason": "no cgroup tree at " + ", ".join(map(str, cgroup_roots)),
        }
    cgroup_root = roots[0]
    own_identity: tuple[int, int] | None = None
    if own_cgroup is not None:
        try:
            own_stat = own_cgroup.stat()
            own_identity = (own_stat.st_dev, own_stat.st_ino)
        except OSError:
            own_identity = None
    unreadable: list[str] = []
    candidates: list[Path] = []

    def walk_error(exc: OSError) -> None:
        unreadable.append(str(exc.filename))

    for directory, subdirectories, files in os.walk(cgroup_root, onerror=walk_error):
        path = Path(directory)
        if len(path.relative_to(cgroup_root).parts) >= _CGROUP_SEARCH_DEPTH:
            subdirectories.clear()
        if "cpuset.cpus" not in files or "memory.current" not in files:
            continue
        try:
            cpus = parse_cpulist((path / "cpuset.cpus").read_text())
            stat = path.stat()
        except (OSError, ValueError):
            unreadable.append(str(path))
            continue
        if cpus != limits.cpus or (stat.st_dev, stat.st_ino) == own_identity:
            continue
        if subdirectories:
            # A parent cgroup carries its children's charge; never a container.
            continue
        candidates.append(path)
    base: dict[str, object] = {
        "cgroup_root": str(cgroup_root),
        "search_depth": _CGROUP_SEARCH_DEPTH,
    }
    if unreadable:
        return {
            **base,
            "state": "incomplete",
            "reason": f"{len(unreadable)} cgroup(s) under {cgroup_root} could not be read",
            "unreadable": sorted(unreadable)[:5],
        }
    if len(candidates) > 1:
        return {**base, "state": "ambiguous", "paths": sorted(map(str, candidates))}
    if not candidates:
        reason = f"no leaf cgroup under {cgroup_root} has cpuset.cpus {format_cpuset(limits.cpus)}"
        if absent:
            reason += f"; no host cgroup tree is mounted at {', '.join(absent)}"
        if _own_cgroup_membership(proc_root) == "/" and cgroup_root == cgroup_roots[-1]:
            reason += (
                "; this worker's cgroup namespace is private (its own cgroup is '/'), "
                "so sibling containers are not visible"
            )
        return {**base, "state": "not_visible", "reason": reason}
    path = candidates[0]
    checks: dict[str, object] = {}
    try:
        checks["cpuset_cpus_effective"] = (
            parse_cpulist((path / "cpuset.cpus.effective").read_text()) == limits.cpus
        )
        checks["memory_max"] = _read_limit(path / "memory.max") == limits.memory_bytes
        checks["memory_swap_max_zero"] = _read_limit(path / "memory.swap.max") == 0
    except (OSError, ValueError) as exc:
        return {
            **base,
            "state": "incomplete",
            "reason": f"the one candidate's limits could not be read: {exc}",
            "path": str(path),
        }
    if not all(checks.values()):
        failed = sorted(name for name, passed in checks.items() if not passed)
        return {
            **base,
            "state": "not_visible",
            "reason": "the one cpuset match lacks the server's limits: " + ", ".join(failed),
            "path": str(path),
        }
    return {
        **base,
        "state": "unverified",
        "path": str(path),
        "corroborated": ["leaf cgroup", "cpuset.cpus", *sorted(checks)],
        "identity": "the server publishes no container id; the match rests on its limits",
    }


def _cgroup_memory(directory: Path) -> dict[str, int | None]:
    """``memory.current``; where the kernel has them, ``memory.peak`` (5.19+)
    and the ``oom`` and ``oom_kill`` counts of ``memory.events``."""
    current = _count((directory / "memory.current").read_text().strip())
    try:
        peak: int | None = _count((directory / "memory.peak").read_text().strip())
    except FileNotFoundError:
        peak = None
    events: dict[str, int] = {}
    try:
        for line in (directory / "memory.events").read_text().splitlines():
            name, _, value = line.partition(" ")
            events[name] = _count(value)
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
            return _count(value)
    raise ValueError(f"{directory / 'memory.stat'} has no anon row")


def _meminfo_kb(proc_root: Path) -> dict[str, int]:
    rows = {}
    for line in (proc_root / "meminfo").read_text().splitlines():
        name, _, rest = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            rows[name] = _count(rest.split()[0])
    if set(rows) != {"MemTotal", "MemAvailable"}:
        raise ValueError(f"{proc_root / 'meminfo'} lacks MemTotal or MemAvailable")
    return rows


@dataclass(frozen=True)
class HostProbe:
    """What can be read about the shared VM, with the server's cgroup located once."""

    server_cgroup: Mapping[str, object]
    own_cgroup: Path | None
    disks: tuple[str, ...]
    proc_root: Path = Path("/proc")

    @classmethod
    def start(
        cls,
        limits: ServerLimits,
        *,
        proc_root: Path = Path("/proc"),
        sys_block: Path = Path("/sys/block"),
        cgroup_roots: Sequence[Path] = HOST_CGROUP_ROOTS,
        own_cgroup: Path | None = None,
    ) -> HostProbe:
        own = own_cgroup if own_cgroup is not None else procs.cgroup_v2_directory()
        return cls(
            server_cgroup=find_server_cgroup(
                limits, cgroup_roots=cgroup_roots, own_cgroup=own, proc_root=proc_root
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
        matched = self.server_cgroup.get("state") == "unverified" and isinstance(server_path, str)
        observation: dict[str, object] = {
            "observed_at": datetime.now(UTC).isoformat(),
            "mem_total_kb": None if meminfo is None else meminfo["MemTotal"],
            "mem_available_kb": None if meminfo is None else meminfo["MemAvailable"],
            "subject_anon_bytes": (
                None if own is None else read("subject cgroup", lambda: _cgroup_anon_bytes(own))
            ),
            "server_memory": (
                read("server cgroup", lambda: _cgroup_memory(Path(str(server_path))))
                if matched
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


class HostCollector:
    """Host evidence on its own thread, handed over once, never touching grading state.

    ``start`` launches discovery and the first observation; ``wait_ready``
    lets the worker hold timing for at most a bound until they finish;
    ``finish`` stops the thread, waits at most a bound for the last
    observation, and returns a private copy. Anything the thread does after
    that is discarded. No exception, stall or value from here can reach the
    replay evidence the grade reads.
    """

    def __init__(
        self,
        limits: Callable[[], ServerLimits],
        *,
        probe_factory: Callable[[ServerLimits], HostProbe] = HostProbe.start,
    ) -> None:
        # Resolved on the collector's thread, so even a bad allocation lands
        # in this record rather than in the worker.
        self._limits = limits
        self._probe_factory = probe_factory
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._closed = False
        self._started = time.monotonic()
        self._record: dict[str, object] = {
            "version": HOST_EVIDENCE_VERSION,
            "server_cgroup": None,
            "start": None,
            "samples": [],
            "end": None,
            "errors": [],
        }
        self._thread = threading.Thread(target=self._run, name="replay-host", daemon=True)

    def start(self) -> HostCollector:
        try:
            self._thread.start()
        except Exception as exc:
            self._note(f"start: {type(exc).__name__}: {exc}")
            self._ready.set()
        return self

    def wait_ready(self, timeout: float) -> bool:
        return self._ready.wait(timeout)

    def _update(self, apply: Callable[[dict[str, object]], None]) -> bool:
        with self._lock:
            if self._closed:
                return False
            apply(self._record)
            return True

    def _note(self, error: str) -> None:
        def append(record: dict[str, object]) -> None:
            errors = record["errors"]
            assert isinstance(errors, list)
            errors.append(error)

        self._update(append)

    def _observe(self, probe: HostProbe) -> dict[str, object]:
        observation = probe.observe()
        observation["elapsed_s"] = round(time.monotonic() - self._started, 3)
        return observation

    def _run(self) -> None:
        try:
            probe = self._probe_factory(self._limits())
            described = probe.describe()
            first = self._observe(probe)
            if not self._update(lambda record: record.update(described, start=first)):
                return
        except Exception as exc:
            self._note(f"discovery: {type(exc).__name__}: {exc}")
            return
        finally:
            self._ready.set()
        try:
            while not self._stop.wait(HOST_SAMPLE_INTERVAL_S):
                observation = self._observe(probe)

                def append(record: dict[str, object], item: object = observation) -> None:
                    samples = record["samples"]
                    assert isinstance(samples, list)
                    samples.append(item)

                if not self._update(append):
                    return
            last = self._observe(probe)
            self._update(lambda record: record.update(end=last))
        except Exception as exc:
            self._note(f"sample: {type(exc).__name__}: {exc}")

    def finish(self, timeout: float) -> dict[str, object]:
        """Stop, wait at most ``timeout``, and return what was collected; never raises."""
        try:
            self._stop.set()
            self._thread.join(timeout)
            with self._lock:
                self._closed = True
                record = copy.deepcopy(self._record)
            if self._thread.is_alive():
                incomplete = record.setdefault("incomplete", [])
                assert isinstance(incomplete, list)
                incomplete.append(
                    f"host collection did not finish within {timeout:g} s; "
                    "later observations are discarded"
                )
            record["summary"] = host_resource_summary({"host": record})
            canonical_json(record)
            return record
        except Exception as exc:
            return {
                "version": HOST_EVIDENCE_VERSION,
                "state": "discarded",
                "errors": [f"host record could not be handed over: {type(exc).__name__}: {exc}"],
            }
