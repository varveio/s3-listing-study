"""The worker's host observations: parsers on real kernel text, the server
cgroup lookup on the two layouts a worker meets, and a summary that stays
evidence -- absent on older attempts and never a refusal."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from benchmark import replay, replay_runtime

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


def test_kernel_text_parses_into_the_recorded_counters() -> None:
    pressure = replay_runtime.parse_pressure(PRESSURE_IO)
    assert pressure["some"] == {
        "avg10": 2.31,
        "avg60": 9.99,
        "avg300": 9.50,
        "total_us": 2511713176,
    }
    assert pressure["full"]["total_us"] == 1929631572
    with pytest.raises(ValueError):
        replay_runtime.parse_pressure("full avg10=0.00 avg60=0.00 avg300=0.00 total=0\n")

    disks = replay_runtime.parse_diskstats(DISKSTATS, ("nvme0n1",))
    # The whole disk only: its partition would count the same bytes twice.
    assert set(disks) == {"nvme0n1"}
    assert disks["nvme0n1"]["sectors_read"] == 44694896
    assert disks["nvme0n1"]["sectors_written"] == 128860828
    assert disks["nvme0n1"]["weighted_io_ms"] == 28265038

    assert replay_runtime.parse_cpulist("0-1,4-5\n") == {0, 1, 4, 5}
    assert replay_runtime.parse_cpulist("3") == {3}


def _cgroup(directory: Path, cpus: str, current: int, peak: int) -> None:
    directory.mkdir(parents=True)
    (directory / "cpuset.cpus").write_text(cpus + "\n")
    (directory / "memory.current").write_text(f"{current}\n")
    (directory / "memory.peak").write_text(f"{peak}\n")
    (directory / "memory.stat").write_text(f"anon {current // 2}\nfile {current // 2}\n")


def _proc(root: Path, membership: str) -> Path:
    proc = root / "proc"
    (proc / "self").mkdir(parents=True)
    (proc / "self" / "cgroup").write_text(f"0::{membership}\n")
    (proc / "pressure").mkdir()
    (proc / "pressure" / "io").write_text(PRESSURE_IO)
    (proc / "diskstats").write_text(DISKSTATS)
    (proc / "meminfo").write_text("MemTotal:  16000000 kB\nMemAvailable: 12000000 kB\n")
    return proc


def test_the_server_cgroup_is_found_by_its_cpuset_where_the_tree_shows_it(
    tmp_path: Path,
) -> None:
    """Docker's layout seen from the host namespace (`--cgroupns=host`, or the
    host itself): the server is the one container holding exactly its cpuset."""
    tree = tmp_path / "cgroup"
    server = tree / "system.slice" / "docker-aaaa.scope"
    subject = tree / "system.slice" / "docker-bbbb.scope"
    _cgroup(server, "0-1,4-5", current=300 << 20, peak=900 << 20)
    _cgroup(subject, "2,6", current=100 << 20, peak=200 << 20)
    probe = replay_runtime.HostProbe.start(
        {0, 1, 4, 5},
        proc_root=_proc(tmp_path, "/system.slice/docker-bbbb.scope"),
        sys_block=tmp_path / "block",
        cgroup_root=tree,
        own_cgroup=subject,
    )
    assert probe.server_cgroup == {"state": "found", "path": str(server)}
    observation = probe.observe()
    assert observation["server_memory"] == {"current_bytes": 300 << 20, "peak_bytes": 900 << 20}
    assert observation["subject_anon_bytes"] == 50 << 20

    _cgroup(tree / "system.slice" / "docker-cccc.scope", "0-1,4-5", current=1, peak=1)
    lookup = replay_runtime.find_server_cgroup({0, 1, 4, 5}, cgroup_root=tree)
    assert lookup["state"] == "ambiguous"


def test_a_private_cgroup_namespace_says_the_server_is_not_visible(tmp_path: Path) -> None:
    """The Batch layout today: the worker's container is `/sys/fs/cgroup` itself
    (its result.json records that location), so no sibling can be read."""
    own = tmp_path / "cgroup"
    _cgroup(own, "2,6", current=100 << 20, peak=200 << 20)
    probe = replay_runtime.HostProbe.start(
        {0, 1, 4, 5},
        proc_root=_proc(tmp_path, "/"),
        sys_block=tmp_path / "block",
        cgroup_root=own,
        own_cgroup=own,
    )
    assert probe.server_cgroup["state"] == "not_visible"
    assert "private" in str(probe.server_cgroup["reason"])
    observation = probe.observe()
    assert observation["server_memory"] is None
    # No memory pressure file and no block devices here: noted, not raised.
    assert observation["pressure"]["memory"] is None  # type: ignore[index]
    assert observation["errors"] == [
        f"memory pressure: [Errno 2] No such file or directory: "
        f"'{tmp_path / 'proc' / 'pressure' / 'memory'}'"
    ]


def _observation(
    *,
    peak: int | None,
    available_kb: int,
    anon: int,
    io_total: int,
    io_avg10: float,
    sectors: tuple[int, int],
) -> dict[str, object]:
    def pressure(total: int, avg10: float) -> dict[str, object]:
        line = {"avg10": avg10, "avg60": avg10 / 2, "avg300": 0.0, "total_us": total}
        return {"some": line, "full": line}

    return {
        "mem_total_kb": 16_000_000,
        "mem_available_kb": available_kb,
        "subject_anon_bytes": anon,
        "server_memory": None if peak is None else {"current_bytes": peak, "peak_bytes": peak},
        "pressure": {"io": pressure(io_total, io_avg10), "memory": None},
        "disks": {"nvme0n1": {"sectors_read": sectors[0], "sectors_written": sectors[1]}},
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
    end = _observation(
        peak=800,
        available_kb=13_000_000,
        anon=1 << 30,
        io_total=9_000,
        io_avg10=5.0,
        sectors=(2_048, 4_096),
    )
    return {
        "errors": [],
        "resource_samples": [{"server_cpuset_utilization": 0.5, "host": middle}],
        "host": {"server_cgroup": {"state": "found"}, "start": start, "end": end},
    }


def test_the_summary_reads_peaks_pressure_and_traffic_from_the_observations() -> None:
    summary = replay.host_resource_summary(_host_evidence())
    assert summary is not None
    assert summary["server_memory"] == {
        "cgroup": "found",
        "peak_bytes": 800,
        "max_current_bytes": 800,
    }
    # Host in use less the subject's anon, at its largest (the middle sample):
    # (16.0M - 11.0M) kB - 1 GiB, larger than the start's 2.0M kB with no subject.
    assert summary["memory_outside_subject_max_bytes"] == 5_000_000 * 1024 - (1 << 30)
    io = summary["pressure"]["io"]  # type: ignore[index]
    assert io["some_avg10_max"] == 40.0 and io["some_avg60_max"] == 20.0
    assert io["some_stall_us"] == 8_000
    assert summary["pressure"]["memory"]["some_avg10_max"] is None  # type: ignore[index]
    assert summary["disks"] == {
        "nvme0n1": {"read_bytes": 2_048 * 512, "written_bytes": 4_096 * 512}
    }

    fell = _host_evidence()
    fell["host"]["end"]["disks"]["nvme0n1"]["sectors_read"] = 0  # type: ignore[index]
    fell["host"]["start"]["disks"]["nvme0n1"]["sectors_read"] = 5  # type: ignore[index]
    summary = replay.host_resource_summary(fell)
    assert summary is not None
    assert summary["disks"]["nvme0n1"]["read_bytes"] is None  # type: ignore[index]


def test_host_evidence_is_optional_to_read_and_never_a_refusal() -> None:
    """An attempt from before the worker took host observations has none, and
    reads as it always did; a failed host reading on a new attempt refuses nothing."""
    config = replay.parse_document(
        {
            "backend": {
                "server_image_uri": "registry/replay@sha256:" + "a" * 64,
                "fixture_sha256": "b" * 64,
                "serving_mode": "sorted",
                "latency_model": "none",
            },
            "allocation": {
                "subject_vcpus": 2,
                "replay_vcpus": 2,
                "replay_memory_gb": 4,
                "replay_parquet_connections": 4,
                "replay_max_concurrent_requests": 32,
                "replay_heap_percent": 75,
                "replay_prefetch_max_windows": 96,
                "replay_prefetch": False,
            },
            "capacity_status": "uncalibrated",
        }
    )

    def counters(requests: int) -> dict[str, object]:
        return {
            "metrics": {
                "meters": [
                    {
                        "name": replay.REQUEST_COUNTER,
                        "type": "counter",
                        "tags": {},
                        "count": requests,
                    },
                    {"name": replay.ERROR_COUNTER, "type": "counter", "tags": {}, "count": 0},
                ]
            }
        }

    old = {
        "readiness": {"state": "ready"},
        "before": counters(0),
        "samples": [],
        "resource_samples": [],
        "after": counters(10),
        "errors": [],
    }
    assert replay.host_resource_summary(old) is None
    assert replay.evidence_errors(config, old, purpose="diagnostic") == ()

    new = copy.deepcopy(old)
    host = _host_evidence()["host"]
    host["end"] = {"errors": ["diskstats: unreadable"], "disks": None}  # type: ignore[index]
    new["host"] = host
    assert replay.evidence_errors(config, new, purpose="diagnostic") == ()
    summary = replay.host_resource_summary(new)
    assert summary is not None and summary["disks"] == {}
