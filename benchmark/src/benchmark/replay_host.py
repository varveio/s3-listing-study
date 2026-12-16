"""Optional host evidence beside a replay attempt: memory, pressure, disk.

Everything here is evidence, never a gate, and it is built so it cannot reach
the grading path. It runs only for an attempt rendered with the host cgroup
mount and its worker-only signal (:func:`enabled`; ``campaign.py submit
--replay-host-cgroup-mount``); any other replay attempt does nothing new. It
runs on its own
thread (:class:`HostCollector`), never on the CPU sampler in
:mod:`benchmark.replay_runtime`; it keeps its own record and its own
``errors``, never ``replay_evidence.errors``; nothing waits for it before the
subject launches (there is no discovery barrier, though a concurrent thread
has an ordinary scheduling cost), and the one bounded wait, for the last
reading, follows the ``after`` scrape; and what it hands over is checked to
serialise before it is published, so a bad reading can never break
``result.json``. A host reading that fails, stalls or returns nonsense costs
this record, not the measurement.
"""

from __future__ import annotations

import copy
import functools
import math
import os
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from benchmark import procs
from benchmark.contract import canonical_json
from benchmark.replay import (
    HOST_CGROUP_MOUNT,
    HOST_EVIDENCE_ENV,
    HOST_EVIDENCE_VERSION,
    ReplayAllocation,
    allocation_cpu_sets,
    format_cpuset,
    host_resource_summary,
)

_T = TypeVar("_T")

HOST_SAMPLE_INTERVAL_S = 10.0
# The one bounded wait, outside the subject clock and after the ``after``
# scrape: for the final observation. Past it, the worker goes on and the record
# says what it lacks. Nothing waits for discovery.
HOST_FINISH_TIMEOUT_S = 2.0
# The server's runnable starts before the subject's, so its cgroup normally
# exists when the worker starts. If the first look finds no match, the
# collector's own thread looks again for a short while before it settles.
HOST_DISCOVERY_RETRY_S = 5.0
HOST_DISCOVERY_RETRY_INTERVAL_S = 0.25
_CGROUP_SEARCH_DEPTH = 8

HOST_CGROUP_ROOTS = (Path(HOST_CGROUP_MOUNT), Path("/sys/fs/cgroup"))
"""Where the server's cgroup is looked for, in order: the host tree the provider
mounts read-only into a replay subject when asked to, then the worker's own
view, which in Docker's private cgroup namespace shows only its own container."""


MOUNTINFO = Path("/proc/self/mountinfo")


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Whether this attempt collects host evidence at all. Never raises.

    The operator's one opt-in (``--replay-host-cgroup-mount``) renders the
    host cgroup bind and, beside it on the subject runnable, the worker-only
    variable ``HOST_EVIDENCE_ENV``; both are frozen in the request. This reads
    only that variable from the worker's own environment: a default attempt
    does nothing new at all (no file read, no thread). Whether the mount is
    really there is checked later, on the collector's own thread
    (:func:`mount_status`), off the measurement path.
    """
    try:
        source = os.environ if environ is None else environ
        return source.get(HOST_EVIDENCE_ENV) == "1"
    except Exception:
        return False


def mount_status(mountinfo: Path | None = None, mount: str = HOST_CGROUP_MOUNT) -> str:
    """What is mounted at ``mount`` in this process's mount table. Never raises.

    ``cgroup2`` for the provider's bind; ``other`` for any other filesystem;
    ``absent`` when nothing is mounted there (a directory that merely exists is
    not a mount); ``unreadable`` when the table could not be read. The table is
    parsed as bytes on its literal ASCII separators (proc(5): one line per
    mount, fields split by single spaces, ``-`` before the filesystem type), so
    a mount point that only looks like ``mount`` under Unicode whitespace never
    matches.
    """
    try:
        table = (MOUNTINFO if mountinfo is None else mountinfo).read_bytes()
    except Exception:
        return "unreadable"
    wanted = mount.encode()
    for line in table.split(b"\n"):
        fields = line.split(b" ")
        if len(fields) < 7 or fields[4] != wanted or b"-" not in fields[6:]:
            continue
        dash = fields.index(b"-", 6)
        return "cgroup2" if fields[dash + 1 : dash + 2] == [b"cgroup2"] else "other"
    return "absent"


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
    Batch VM the one such device is expected to be the boot disk the server and
    subject share, pending a Batch run that confirms it; a VM with more disks
    records each, and the reader must not assume which.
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


def _cpus_of(path: Path) -> frozenset[int]:
    """A cgroup's effective CPUs (its own ``cpuset.cpus`` may be empty: inherited)."""
    return parse_cpulist((path / "cpuset.cpus.effective").read_text())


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
    other container on the VM is given. Whether a cgroup has children is read
    before the depth limit prunes them, and a pruned cgroup whose effective
    CPUs include the server's could hide the server below it, so such a
    truncation makes the search ``incomplete``. The worker's own cgroup is
    excluded by filesystem identity (device and inode), so its alias under a
    host mount is excluded too. A candidate is then corroborated against the
    rendered limits: ``cpuset.cpus.effective``, ``memory.max`` and a zero
    ``memory.swap.max``.

    The server publishes no container identity (v0.6.0 ``/runtime-attestation``
    reports its own namespace's ``/sys/fs/cgroup``, cpuset and limits, and no
    id), so a match is at best ``unverified``, with what was corroborated.
    Otherwise the state is ``ambiguous`` (several), ``incomplete`` (something
    that could be the server could not be read or was beyond the depth) or
    ``not_visible`` (no tree, nothing matched, or the match lacks the limits).
    Never a guess. ``reason_code`` (and ``failed_checks``) are path-free and
    are what a summary publishes; ``reason`` and paths stay in the raw record.
    """
    roots = [root for root in cgroup_roots if root.is_dir()]
    absent = [str(root) for root in cgroup_roots if not root.is_dir()]
    if not roots:
        return {
            "state": "not_visible",
            "reason_code": "no_cgroup_tree",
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
    truncated: list[str] = []
    candidates: list[Path] = []

    def walk_error(exc: OSError) -> None:
        unreadable.append(str(exc.filename))

    for directory, subdirectories, files in os.walk(cgroup_root, onerror=walk_error):
        path = Path(directory)
        has_children = bool(subdirectories)
        if len(path.relative_to(cgroup_root).parts) >= _CGROUP_SEARCH_DEPTH and has_children:
            subdirectories.clear()
            try:
                if limits.cpus <= _cpus_of(path):
                    truncated.append(str(path))
            except (OSError, ValueError):
                truncated.append(str(path))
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
        if has_children:
            # A parent cgroup carries its children's charge; never a container.
            continue
        candidates.append(path)
    base: dict[str, object] = {
        "cgroup_root": str(cgroup_root),
        "search_depth": _CGROUP_SEARCH_DEPTH,
    }
    if unreadable or truncated:
        return {
            **base,
            "state": "incomplete",
            "reason_code": "unreadable_cgroups" if unreadable else "search_truncated",
            "reason": (
                f"{len(unreadable)} cgroup(s) under {cgroup_root} could not be read; "
                f"{len(truncated)} cgroup(s) that could hold the server cpuset have "
                f"children beyond depth {_CGROUP_SEARCH_DEPTH}"
            ),
            "unreadable": sorted(unreadable)[:5],
            "truncated": sorted(truncated)[:5],
        }
    if len(candidates) > 1:
        return {
            **base,
            "state": "ambiguous",
            "reason_code": "several_matches",
            "paths": sorted(map(str, candidates)),
        }
    if not candidates:
        reason = f"no leaf cgroup under {cgroup_root} has cpuset.cpus {format_cpuset(limits.cpus)}"
        code = "no_match"
        if absent:
            reason += f"; no host cgroup tree is mounted at {', '.join(absent)}"
            code = "no_host_mount"
        if _own_cgroup_membership(proc_root) == "/" and cgroup_root == cgroup_roots[-1]:
            reason += (
                "; this worker's cgroup namespace is private (its own cgroup is '/'), "
                "so sibling containers are not visible"
            )
        return {**base, "state": "not_visible", "reason_code": code, "reason": reason}
    path = candidates[0]
    checks: dict[str, object] = {}
    try:
        checks["cpuset_cpus_effective"] = _cpus_of(path) == limits.cpus
        checks["memory_max"] = _read_limit(path / "memory.max") == limits.memory_bytes
        checks["memory_swap_max_zero"] = _read_limit(path / "memory.swap.max") == 0
    except (OSError, ValueError) as exc:
        return {
            **base,
            "state": "incomplete",
            "reason_code": "limits_unreadable",
            "reason": f"the one candidate's limits could not be read: {exc}",
            "path": str(path),
        }
    if not all(checks.values()):
        failed = sorted(name for name, passed in checks.items() if not passed)
        return {
            **base,
            "state": "not_visible",
            "reason_code": "limits_mismatch",
            "failed_checks": failed,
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
    """What can be read about the shared VM; the server's cgroup is located once.

    ``start`` is cheap and does not look for the server, so the host-wide
    baseline can be read at once; ``discover`` then walks the cgroup tree
    (the slow part) and returns the probe with the server's cgroup.
    """

    server_cgroup: Mapping[str, object]
    own_cgroup: Path | None
    disks: tuple[str, ...]
    proc_root: Path = Path("/proc")
    limits: ServerLimits | None = None
    cgroup_roots: tuple[Path, ...] = HOST_CGROUP_ROOTS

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
            server_cgroup={"state": "pending"},
            own_cgroup=own,
            disks=whole_disks(sys_block),
            proc_root=proc_root,
            limits=limits,
            cgroup_roots=tuple(cgroup_roots),
        )

    def discover(self) -> HostProbe:
        """This probe with the server's cgroup looked up (:func:`find_server_cgroup`)."""
        assert self.limits is not None
        return replace(
            self,
            server_cgroup=find_server_cgroup(
                self.limits,
                cgroup_roots=self.cgroup_roots,
                own_cgroup=self.own_cgroup,
                proc_root=self.proc_root,
            ),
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

    ``start`` launches, in the background and as early as the worker can, the
    host-wide first observation and then the server's cgroup lookup (retried
    briefly while nothing matches); nothing ever waits for them.
    ``mark_launch`` is called at the subject's launch and only latches whether
    the first observation had finished: one that lands after launch is kept as
    ``late_start`` and is no interval baseline, so every delta is withheld and
    the record says so. ``finish`` stops the thread, waits at most a bound for
    the last observation, and returns a private copy; anything later is
    discarded. No exception, stall or value from here reaches the replay
    evidence the grade reads. There is no discovery barrier before launch; the
    thread itself has an ordinary scheduling cost, which is why it runs only
    for an attempt that opted in (:func:`enabled`).
    """

    def __init__(
        self,
        limits: Callable[[], ServerLimits],
        *,
        probe_factory: Callable[[ServerLimits], HostProbe] = HostProbe.start,
        mount_check: Callable[[], str] | None = None,
    ) -> None:
        self._mount_check = mount_check
        # Resolved on the collector's thread, so even a bad allocation lands
        # in this record rather than in the worker.
        self._limits = limits
        self._probe_factory = probe_factory
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._closed = False
        self._launched = False
        self._started = time.monotonic()
        self._record: dict[str, object] = {
            "version": HOST_EVIDENCE_VERSION,
            "server_cgroup": None,
            "discovery": {"state": "running", "seconds": None},
            "launch": None,
            "start": None,
            "samples": [],
            "end": None,
            "errors": [],
            "incomplete": [],
        }
        self._thread = threading.Thread(target=self._run, name="replay-host", daemon=True)

    def start(self) -> HostCollector:
        try:
            self._thread.start()
        except Exception as exc:
            self._note(f"start: {type(exc).__name__}: {exc}")
        return self

    def mark_launch(self) -> None:
        """Latch, at the subject's launch, whether discovery had finished. Never blocks
        on host collection: the lock is only ever held for in-memory updates."""
        elapsed = round(time.monotonic() - self._started, 3)

        def latch(record: dict[str, object]) -> None:
            discovery = record["discovery"]
            assert isinstance(discovery, dict)
            baseline = record["start"] is not None
            record["launch"] = {
                "elapsed_s": elapsed,
                "baseline_complete": baseline,
                "discovery_complete": discovery["state"] == "complete",
            }
            if not baseline and discovery["state"] != "mount_unavailable":
                self._incomplete(
                    record, "the first reading had not finished at launch; no interval baseline"
                )

        with self._lock:
            self._launched = True
            if not self._closed:
                latch(self._record)

    @staticmethod
    def _incomplete(record: dict[str, object], reason: str) -> None:
        incomplete = record["incomplete"]
        assert isinstance(incomplete, list)
        incomplete.append(reason)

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
        # The opt-in's mount, verified here on this thread, off the measurement
        # path. Without it there is nothing to collect: say so and stop.
        mounted = (self._mount_check or mount_status)()

        def activation(record: dict[str, object]) -> None:
            record["activation"] = {"signal": True, "mount": mounted}
            if mounted != "cgroup2":
                record["discovery"] = {"state": "mount_unavailable", "seconds": None}
                self._incomplete(record, f"host cgroup mount is {mounted}; nothing collected")

        if not self._update(activation) or mounted != "cgroup2":
            return
        # First the host-wide baseline, which is cheap (a few proc files), so
        # the interval's start endpoint is in place well before launch; then
        # the server's cgroup, whose tree walk is the slow part.
        try:
            limits = self._limits()
            probe = self._probe_factory(limits)
            first = self._observe(probe)
        except Exception as exc:
            seconds = round(time.monotonic() - self._started, 3)

            def failed(record: dict[str, object]) -> None:
                record["discovery"] = {"state": "failed", "seconds": seconds}

            self._update(failed)
            self._note(f"baseline: {type(exc).__name__}: {exc}")
            return

        def baseline(record: dict[str, object]) -> None:
            if self._launched:
                # Finished after the subject launched: not an interval endpoint.
                record["late_start"] = first
            else:
                record["start"] = first

        if not self._update(baseline):
            return
        try:
            looks = 1
            probe = probe.discover()
            # No match yet may only mean the server container is still being
            # created: look again, on this thread, within a short bound.
            while (
                probe.server_cgroup.get("reason_code") == "no_match"
                and time.monotonic() - self._started < HOST_DISCOVERY_RETRY_S
                and not self._stop.wait(HOST_DISCOVERY_RETRY_INTERVAL_S)
            ):
                looks += 1
                probe = probe.discover()
            described = probe.describe()
            seconds = round(time.monotonic() - self._started, 3)

            def found(record: dict[str, object]) -> None:
                record.update(described)
                record["discovery"] = {
                    "state": "complete",
                    "seconds": seconds,
                    "looks": looks,
                    "finished_after_launch": self._launched,
                }

            if not self._update(found):
                return
        except Exception as exc:
            seconds = round(time.monotonic() - self._started, 3)

            def lost(record: dict[str, object]) -> None:
                record["discovery"] = {"state": "failed", "seconds": seconds}

            self._update(lost)
            # The host-wide readings go on; only the server's memory is lost.
            self._note(f"discovery: {type(exc).__name__}: {exc}")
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

    def stop(self) -> None:
        """Stop collecting without a hand-over (the attempt ended before launch)."""
        self._stop.set()

    def finish(self, timeout: float) -> dict[str, object]:
        """Stop, wait at most ``timeout``, and return what was collected; never raises."""
        try:
            self._stop.set()
            self._thread.join(timeout)
            with self._lock:
                self._closed = True
                record = copy.deepcopy(self._record)
            if self._thread.is_alive():
                self._incomplete(
                    record,
                    f"host collection did not finish within {timeout:g} s; "
                    "later observations are discarded",
                )
            if record["end"] is None:
                self._incomplete(record, "no end observation; no interval endpoint")
            record["summary"] = host_resource_summary({"host": record})
            canonical_json(record)
            return record
        except Exception as exc:
            return {
                "version": HOST_EVIDENCE_VERSION,
                "state": "discarded",
                "errors": [f"host record could not be handed over: {type(exc).__name__}: {exc}"],
            }
