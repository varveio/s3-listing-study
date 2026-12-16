"""The worker's optional host evidence: parsers on real kernel text, the server
cgroup lookup on the layouts a worker meets, a summary that claims no more than
it read, and a collector that cannot reach the grading path."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from benchmark import replay, replay_host

# Captured from a Linux 7.0 GCP VM (/proc/pressure/io, /proc/diskstats).
PRESSURE_IO = (
    "some avg10=2.31 avg60=9.99 avg300=9.50 total=2511713176\n"
    "full avg10=2.04 avg60=8.47 avg300=8.13 total=1929631572\n"
)
DISKSTATS = (
    "   7       0 loop0 41 0 2112 7 0 0 0 0 0 20 7 0 0 0 0 0 0\n"
    " 259       0 nvme0n1 1344569 301879 44694896 845356 1869480 4650497 128860828 20831662"
    " 0 5395752 28265038 661602 0 1369079132 6588018 0 0\n"
    " 259       1 nvme0n1p1 1343215 301879 44613000 845000 1869000 4650497 128860000 20831000"
    " 0 5390000 28260000 661602 0 1369079132 6588018 0 0\n"
)
LIMITS = replay_host.ServerLimits(cpus=frozenset({0, 1, 4, 5}), memory_bytes=4 << 30)


def test_kernel_text_parses_into_the_recorded_counters_and_nonsense_is_refused() -> None:
    pressure = replay_host.parse_pressure(PRESSURE_IO)
    assert pressure["some"] == {
        "avg10": 2.31,
        "avg60": 9.99,
        "avg300": 9.50,
        "total_us": 2511713176,
    }
    assert pressure["full"]["total_us"] == 1929631572
    for bad in (
        "full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n",  # no 'some'
        "some avg10=nan avg60=0.00 avg300=0.00 total=0\n",
        "some avg10=inf avg60=0.00 avg300=0.00 total=0\n",
        "some avg10=100.5 avg60=0.00 avg300=0.00 total=0\n",
        "some avg10=0.00 avg60=0.00 avg300=0.00 total=-1\n",
    ):
        with pytest.raises(ValueError):
            replay_host.parse_pressure(bad)

    disks = replay_host.parse_diskstats(DISKSTATS, ("nvme0n1",))
    # The whole disk only: its partition would count the same bytes twice.
    assert set(disks) == {"nvme0n1"}
    assert disks["nvme0n1"]["device"] == "259:0"
    assert disks["nvme0n1"]["sectors_read"] == 44694896
    assert disks["nvme0n1"]["sectors_written"] == 128860828

    assert replay_host.parse_cpulist("0-1,4-5\n") == {0, 1, 4, 5}


def _cgroup(
    directory: Path, cpus: str, *, memory_max: str = str(4 << 30), current: int = 300 << 20
) -> Path:
    directory.mkdir(parents=True)
    (directory / "cpuset.cpus").write_text(cpus + "\n")
    (directory / "cpuset.cpus.effective").write_text(cpus + "\n")
    (directory / "memory.max").write_text(memory_max + "\n")
    (directory / "memory.swap.max").write_text("0\n")
    (directory / "memory.current").write_text(f"{current}\n")
    (directory / "memory.peak").write_text(f"{3 * current}\n")
    (directory / "memory.events").write_text("low 0\nhigh 0\nmax 3\noom 1\noom_kill 1\n")
    (directory / "memory.stat").write_text(f"anon {current // 2}\nfile {current // 2}\n")
    return directory


def _proc(root: Path) -> Path:
    proc = root / "proc"
    (proc / "self").mkdir(parents=True)
    (proc / "self" / "cgroup").write_text("0::/\n")
    (proc / "pressure").mkdir()
    (proc / "pressure" / "io").write_text(PRESSURE_IO)
    (proc / "diskstats").write_text(DISKSTATS)
    (proc / "meminfo").write_text("MemTotal:  16000000 kB\nMemAvailable: 12000000 kB\n")
    return proc


def _layout(tmp_path: Path) -> tuple[Path, Path, Path]:
    """The replay subject's layout: its own private namespace, the host tree mounted beside."""
    mount = tmp_path / "host-cgroup"
    server = _cgroup(mount / "system.slice" / ("docker-" + "a" * 64 + ".scope"), "0-1,4-5")
    subject = _cgroup(mount / "system.slice" / ("docker-" + "b" * 64 + ".scope"), "2,6")
    # The subject's own /sys/fs/cgroup is the same cgroup under another name.
    own = tmp_path / "own-cgroup"
    own.symlink_to(subject)
    return mount, server, own


def test_the_server_cgroup_is_matched_corroborated_and_still_called_unverified(
    tmp_path: Path,
) -> None:
    mount, server, own = _layout(tmp_path)
    probe = replay_host.HostProbe.start(
        LIMITS,
        proc_root=_proc(tmp_path),
        sys_block=tmp_path / "block",
        cgroup_roots=(mount, own),
        own_cgroup=own,
    )
    # Starting is cheap and looks for nothing; discovery is the tree walk.
    assert probe.server_cgroup == {"state": "pending"}
    probe = probe.discover()
    lookup = probe.server_cgroup
    assert lookup["state"] == "unverified"
    assert lookup["path"] == str(server)
    assert lookup["corroborated"] == [
        "leaf cgroup",
        "cpuset.cpus",
        "cpuset_cpus_effective",
        "memory_max",
        "memory_swap_max_zero",
    ]
    observation = probe.observe()
    assert observation["server_memory"] == {
        "current_bytes": 300 << 20,
        "peak_bytes": 900 << 20,
        "oom": 1,
        "oom_kill": 1,
    }
    # The subject's own figures still come from its own cgroup.
    assert observation["subject_anon_bytes"] == 150 << 20


@pytest.mark.parametrize(
    "variant",
    ["no-server", "parent", "deep-parent", "subject-alias", "ambiguous", "unreadable", "limits"],
)
def test_a_cpuset_alone_never_names_the_server(tmp_path: Path, variant: str) -> None:
    mount, server, own = _layout(tmp_path)
    expected = "not_visible"
    if variant == "no-server":
        # An unrelated container on the cpuset but not the server's limits.
        (server / "memory.max").write_text("max\n")
    elif variant == "parent":
        # A slice holding the cpuset is a parent, never a container.
        for name in [p.name for p in server.iterdir()]:
            (server / name).unlink()
        server.rmdir()
        _cgroup(mount / "machine.slice", "0-1,4-5")
        _cgroup(mount / "machine.slice" / "child.scope", "0")
    elif variant == "subject-alias":
        # The subject's own cgroup, found under the mount by its alias, on the
        # server's cpuset: excluded by inode, not by path.
        for name in [p.name for p in server.iterdir()]:
            (server / name).unlink()
        server.rmdir()
        own.resolve().joinpath("cpuset.cpus").write_text("0-1,4-5\n")
    elif variant == "ambiguous":
        _cgroup(mount / "system.slice" / "docker-c.scope", "0-1,4-5")
        expected = "ambiguous"
    elif variant == "unreadable":
        _cgroup(mount / "system.slice" / "docker-d.scope", "7")
        # A candidate that cannot be read could be the server: no match is proved.
        (mount / "system.slice" / "docker-d.scope" / "cpuset.cpus").chmod(0)
        expected = "incomplete"
    elif variant == "deep-parent":
        # At the depth limit, a cgroup with children that could hold the server's
        # cpuset: never a leaf, and the search below it was cut, so incomplete.
        deep = mount.joinpath(*(f"level{depth}" for depth in range(8)))
        _cgroup(deep, "0-1,4-5")
        _cgroup(deep / "child.scope", "0-1,4-5")
        expected = "incomplete"
    elif variant == "limits":
        (server / "memory.swap.max").write_text("max\n")
    lookup = replay_host.find_server_cgroup(
        LIMITS, cgroup_roots=(mount, own), own_cgroup=own, proc_root=_proc(tmp_path)
    )
    assert lookup["state"] == expected, lookup


def test_without_the_host_mount_the_server_is_not_visible(tmp_path: Path) -> None:
    """Every attempt rendered without the opt-in mount: the worker sees only its
    own container, `/sys/fs/cgroup` (as result.json records), and says why."""
    own = _cgroup(tmp_path / "own-cgroup", "2,6")
    lookup = replay_host.find_server_cgroup(
        LIMITS,
        cgroup_roots=(tmp_path / "host-cgroup", own),
        own_cgroup=own,
        proc_root=_proc(tmp_path),
    )
    assert lookup["state"] == "not_visible"
    reason = str(lookup["reason"])
    assert "no host cgroup tree is mounted" in reason and "private" in reason


def _observation(
    *,
    peak: int | None,
    available_kb: int,
    anon: int,
    io_total: int,
    io_avg10: float,
    sectors: tuple[int, int],
    device: str = "259:0",
) -> dict[str, object]:
    def pressure(total: int, avg10: float) -> dict[str, object]:
        line = {"avg10": avg10, "avg60": avg10 / 2, "avg300": 0.0, "total_us": total}
        return {"some": line, "full": line}

    return {
        "mem_total_kb": 16_000_000,
        "mem_available_kb": available_kb,
        "subject_anon_bytes": anon,
        "server_memory": None
        if peak is None
        else {"current_bytes": peak, "peak_bytes": peak, "oom": 0, "oom_kill": peak // 400},
        "pressure": {"io": pressure(io_total, io_avg10), "memory": None},
        "disks": {
            "nvme0n1": {"device": device, "sectors_read": sectors[0], "sectors_written": sectors[1]}
        },
        "errors": [],
    }


def _host_evidence() -> dict[str, object]:
    start = _observation(
        peak=10, available_kb=14_000_000, anon=0, io_total=1_000, io_avg10=0.5, sectors=(0, 0)
    )
    middle = _observation(
        peak=700,
        available_kb=11_000_000,
        anon=1 << 30,
        io_total=5_000,
        io_avg10=40.0,
        sectors=(10, 20),
    )
    negative = _observation(
        peak=750,
        available_kb=15_900_000,
        anon=8 << 30,
        io_total=6_000,
        io_avg10=1.0,
        sectors=(20, 30),
    )
    end = _observation(
        peak=800,
        available_kb=13_000_000,
        anon=1 << 30,
        io_total=9_000,
        io_avg10=5.0,
        sectors=(2_048, 4_096),
    )
    return {
        "host": {
            "server_cgroup": {
                "state": "unverified",
                "cgroup_root": "/run/s3ls-host-cgroup",
                "path": "/run/s3ls-host-cgroup/system.slice/docker-" + "a" * 64 + ".scope",
            },
            "start": start,
            "samples": [middle, negative],
            "end": end,
        }
    }


def test_the_summary_claims_only_what_the_observations_read() -> None:
    summary = replay.host_resource_summary(_host_evidence())
    assert summary is not None
    assert summary["server_memory"] == {
        "cgroup": "unverified",
        # Relative to the mount, container id cut to twelve characters.
        # Path-free: a Docker scope's id cut to twelve, nothing of the layout.
        "source": {"match": "docker-" + "a" * 12, "corroborated": []},
        "peak_bytes": 800,
        "peak_coverage": "complete",
        "max_current_bytes": 800,
        "oom_kills": 2,
    }
    # The residual's largest valid value; the observation where it would be
    # negative is dropped, not clamped.
    assert summary["host_residual_estimate_max_bytes"] == 5_000_000 * 1024 - (1 << 30)
    io = summary["pressure"]["io"]  # type: ignore[index]
    assert io["some_avg10_max"] == 40.0 and io["some_stall_us"] == 8_000
    assert summary["disks"] == {
        "nvme0n1": {"device": "259:0", "read_bytes": 2_048 * 512, "written_bytes": 4_096 * 512}
    }


def test_a_reset_counter_a_replaced_disk_or_a_lost_final_read_is_said_not_smoothed() -> None:
    evidence = _host_evidence()
    host = evidence["host"]
    assert isinstance(host, dict)
    host["samples"][1]["disks"]["nvme0n1"]["sectors_read"] = 0  # a reset in between
    host["samples"][1]["pressure"]["io"]["some"]["total_us"] = 0
    host["end"]["server_memory"] = None  # the final read failed
    summary = replay.host_resource_summary(evidence)
    assert summary is not None
    assert summary["disks"]["nvme0n1"]["read_bytes"] is None  # type: ignore[index]
    assert summary["pressure"]["io"]["some_stall_us"] is None  # type: ignore[index]
    assert str(summary["server_memory"]["peak_coverage"]).startswith("incomplete")  # type: ignore[index]

    replaced = _host_evidence()
    replaced["host"]["end"]["disks"]["nvme0n1"]["device"] = "259:3"  # type: ignore[index]
    summary = replay.host_resource_summary(replaced)
    assert summary is not None
    assert summary["disks"]["nvme0n1"]["written_bytes"] is None  # type: ignore[index]


class _Probe:
    """A HostProbe stand-in whose observe can fail, stall or return nonsense."""

    def __init__(self, behaviour: str, gate: threading.Event) -> None:
        self.behaviour, self.gate, self.calls = behaviour, gate, 0
        self.server_cgroup: dict[str, object] = {"state": "not_visible"}

    def describe(self) -> dict[str, object]:
        return {"version": 1, "server_cgroup": self.server_cgroup, "disk_devices": []}

    def discover(self) -> _Probe:
        return self

    def observe(self) -> dict[str, object]:
        self.calls += 1
        if self.calls > 1 and self.behaviour == "raise":
            raise PermissionError("injected")
        if self.calls > 1 and self.behaviour == "stall":
            self.gate.wait(5)
        value = float("nan") if self.behaviour == "nan" else 1.0
        return {"pressure": {"io": {"some": {"avg10": value}}}, "errors": []}


@pytest.mark.parametrize("behaviour", ["raise", "stall", "nan", "discovery"])
def test_a_failing_or_stalled_host_reading_costs_only_its_own_record(
    monkeypatch: pytest.MonkeyPatch, behaviour: str
) -> None:
    monkeypatch.setattr(replay_host, "HOST_SAMPLE_INTERVAL_S", 0.01)
    gate = threading.Event()
    probe = _Probe(behaviour, gate)

    def factory(_limits: replay_host.ServerLimits) -> _Probe:
        if behaviour == "discovery":
            raise PermissionError("injected discovery failure")
        return probe

    collector = replay_host.HostCollector(
        lambda: LIMITS,
        probe_factory=factory,  # type: ignore[arg-type]
        mount_check=lambda: "cgroup2",
    ).start()
    time.sleep(0.05)
    collector.mark_launch()
    time.sleep(0.05)
    started = time.monotonic()
    record = collector.finish(0.2)
    assert time.monotonic() - started < 1.0
    # Whatever happened, the record is JSON a result.json can hold.
    json.dumps(record, allow_nan=False)
    if behaviour == "stall":
        assert record["incomplete"]
        held = json.dumps(record, sort_keys=True)
        gate.set()
        time.sleep(0.05)
        # The late observation lands nowhere the published record can see.
        assert json.dumps(record, sort_keys=True) == held
    elif behaviour == "nan":
        assert record["state"] == "discarded"
    else:
        errors = record["errors"]
        assert isinstance(errors, list) and any("injected" in str(e) for e in errors)


def test_a_late_first_reading_feeds_maxima_and_the_peak_but_no_interval_total() -> None:
    """Discovery that completes during finalisation: its reading is kept as
    late_start and is no interval baseline, yet its valid values still feed
    the maxima and the peak; a final read that lost the peak marks coverage
    incomplete rather than dropping the earlier, valid peak."""
    stop_signal: list[threading.Event] = []

    def reading(current: int, peak: int | None, avg10: float, sectors: int) -> dict[str, object]:
        line = {"avg10": avg10, "avg60": avg10, "avg300": 0.0, "total_us": sectors}
        return {
            "server_memory": {
                "current_bytes": current,
                "peak_bytes": peak,
                "oom": 0,
                "oom_kill": 0,
            },
            "pressure": {"io": {"some": line, "full": line}, "memory": None},
            "disks": {"nvme0n1": {"device": "259:0", "sectors_read": sectors}},
            "errors": [],
        }

    class Late(_Probe):
        def describe(self) -> dict[str, object]:
            return {"version": 1, "server_cgroup": {"state": "unverified"}, "disk_devices": []}

        def observe(self) -> dict[str, object]:
            self.calls += 1
            if self.calls == 1:
                # Completes only once finish() has raised the stop signal.
                assert stop_signal[0].wait(5)
                return reading(300 << 20, 900 << 20, 2.31, 100)
            return reading(128, None, 0.01, 200)

    probe = Late("ok", threading.Event())
    collector = replay_host.HostCollector(
        lambda: LIMITS,
        probe_factory=lambda _limits: probe,  # type: ignore[arg-type,return-value]
        mount_check=lambda: "cgroup2",
    )
    stop_signal.append(collector._stop)
    collector.start()
    collector.mark_launch()
    record = collector.finish(2.0)

    assert record["start"] is None and record["late_start"] is not None
    assert record["end"] is not None
    discovery = record["discovery"]
    assert isinstance(discovery, dict)
    assert discovery["state"] == "complete" and discovery["finished_after_launch"]
    assert record["launch"] == {
        "elapsed_s": record["launch"]["elapsed_s"],  # type: ignore[index]
        "baseline_complete": False,
        "discovery_complete": False,
    }
    incomplete = record["incomplete"]
    assert isinstance(incomplete, list)
    assert any("first reading had not finished at launch" in str(item) for item in incomplete)
    summary = record["summary"]
    assert isinstance(summary, dict)
    memory = summary["server_memory"]
    assert isinstance(memory, dict)
    assert memory["max_current_bytes"] == 300 << 20
    assert memory["peak_bytes"] == 900 << 20
    assert str(memory["peak_coverage"]).startswith("incomplete")
    io = summary["pressure"]["io"]
    assert io["some_avg10_max"] == 2.31
    # No baseline before launch: every interval total is withheld.
    assert io["some_stall_us"] is None and summary["disks"] == {}


def test_a_failed_limit_read_publishes_a_code_not_a_path(tmp_path: Path) -> None:
    mount, server, own = _layout(tmp_path)
    (server / "memory.swap.max").unlink()
    lookup = replay_host.find_server_cgroup(
        LIMITS, cgroup_roots=(mount, own), own_cgroup=own, proc_root=_proc(tmp_path)
    )
    assert lookup["state"] == "incomplete" and str(server) in str(lookup["reason"])
    summary = replay.host_resource_summary({"host": {"server_cgroup": lookup}})
    assert summary is not None
    memory = summary["server_memory"]
    assert isinstance(memory, dict) and memory["source"] == {"reason_code": "limits_unreadable"}
    published = json.dumps(summary)
    assert str(tmp_path) not in published and "a" * 64 not in published


class _Denied:
    """A mount table whose read is refused, whoever runs the test (root included)."""

    def read_bytes(self) -> bytes:
        raise PermissionError("injected denial")


def _table(mount: str, filesystem: str) -> bytes:
    """Mount-table lines as Docker writes them for the rendered bind (captured in a container)."""
    return (
        b"376 300 0:40 / / rw,relatime - overlay overlay rw\n"
        + f"385 376 0:30 /../.. {mount} ro,nosuid,nodev,noexec,relatime - "
        f"{filesystem} {filesystem} rw\n".encode()
    )


def test_only_the_worker_signal_switches_collection_on(monkeypatch: pytest.MonkeyPatch) -> None:
    assert replay_host.enabled({}) is False
    assert replay_host.enabled({replay.HOST_EVIDENCE_ENV: "1"}) is True
    assert replay_host.enabled({replay.HOST_EVIDENCE_ENV: "0"}) is False
    monkeypatch.delenv(replay.HOST_EVIDENCE_ENV, raising=False)
    assert replay_host.enabled() is False


@pytest.mark.parametrize(
    ("mounted_at", "filesystem", "expected"),
    [
        ("{mount}", "cgroup2", "cgroup2"),
        ("{mount}", "ext4", "other"),
        # Only the literal path counts: a name that looks like it under
        # Unicode whitespace is another mount point.
        ("{mount}\u00a0", "cgroup2", "absent"),
        ("{mount}\u2003x", "cgroup2", "absent"),
        ("/elsewhere", "cgroup2", "absent"),
    ],
)
def test_the_mount_check_reads_the_table_not_the_filesystem(
    tmp_path: Path, mounted_at: str, filesystem: str, expected: str
) -> None:
    # The path exists as an ordinary directory, so an existence check would
    # pass where only the mount table should decide.
    mount = tmp_path / "host-cgroup"
    mount.mkdir()
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_bytes(_table(mounted_at.format(mount=mount), filesystem))
    assert replay_host.mount_status(mountinfo, mount=str(mount)) == expected
    assert replay_host.mount_status(_Denied(), mount=str(mount)) == "unreadable"  # type: ignore[arg-type]


def test_a_signal_without_the_mount_records_that_and_collects_nothing() -> None:
    probe_calls: list[object] = []
    collector = replay_host.HostCollector(
        lambda: LIMITS,
        probe_factory=lambda limits: probe_calls.append(limits),  # type: ignore[arg-type,return-value]
        mount_check=lambda: "absent",
    ).start()
    collector.mark_launch()
    record = collector.finish(1.0)
    assert record["activation"] == {"signal": True, "mount": "absent"}
    assert probe_calls == [] and record["start"] is None and record["samples"] == []
    incomplete = record["incomplete"]
    assert isinstance(incomplete, list)
    assert any("host cgroup mount is absent" in str(item) for item in incomplete)


def test_a_version_one_record_reads_as_it_always_did() -> None:
    """Records written before the lifetime figures (version 1, or no version)
    keep their interval oom_kills; version 2 adds the lifetime count under its
    own name, and each says what span its interval totals cover."""
    old = _host_evidence()
    old["host"]["start"]["server_memory"]["oom_kill"] = 7  # type: ignore[index]
    old["host"]["end"]["server_memory"]["oom_kill"] = 9  # type: ignore[index]
    for sample in old["host"]["samples"]:  # type: ignore[index]
        sample["server_memory"]["oom_kill"] = 8
    for version in (None, 1):
        if version is not None:
            old["host"]["version"] = version  # type: ignore[index]
        summary = replay.host_resource_summary(old)
        assert summary is not None
        memory = summary["server_memory"]
        assert isinstance(memory, dict)
        assert memory["oom_kills"] == 2 and "oom_kills_lifetime" not in memory
        assert summary["interval_coverage"] == replay.HOST_INTERVAL_COVERAGE[1]

    new = _host_evidence()
    new["host"]["version"] = 2  # type: ignore[index]
    new["host"]["end"]["server_memory"]["oom_kill"] = None  # type: ignore[index]
    summary = replay.host_resource_summary(new)
    assert summary is not None
    memory = summary["server_memory"]
    assert isinstance(memory, dict)
    assert memory["oom_kills_lifetime"] == 1
    assert str(memory["oom_kills_lifetime_coverage"]).startswith("incomplete")
    assert "worker start" in str(summary["interval_coverage"])


@pytest.mark.parametrize("version", [3, "2", [2], {"v": 2}, True])
def test_an_unknown_or_malformed_version_is_said_to_be_unsupported(version: object) -> None:
    record = _host_evidence()
    record["host"]["version"] = version  # type: ignore[index]
    summary = replay.host_resource_summary(record)
    assert summary is not None
    assert summary["interval_coverage"] == (
        "unsupported host evidence version; coverage not stated"
    )
    memory = summary["server_memory"]
    assert isinstance(memory, dict) and "oom_kills_lifetime" not in memory
