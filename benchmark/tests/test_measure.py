from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from typing import Any, NoReturn

import pytest

import benchmark.adapters as adapters
import benchmark.gcs as gcs
import benchmark.measure as measure
import benchmark.procs as procs
import benchmark.replay as replay
import benchmark.replay_host as replay_host
import benchmark.replay_runtime as replay_runtime
import benchmark.verify as verify
from benchmark.contract import CREDENTIAL_ENV_VAR, TOOLBOX_TOOLS, sha256_of
from benchmark.runtime.command_adapter import HEAP_PERCENT

ROOT = Path(__file__).parents[2]


def image_metadata(workdir: str | None = None) -> dict[str, object]:
    selected_workdir = workdir or os.getcwd()
    tools = {
        tool: {
            "tool_version": "1",
            "tool_build_sha256": "b" * 64,
            "tool_artifact_kind": "release-binary",
            "tool_artifact_locator": f"https://example.test/{tool}",
            "tool_artifact_sha256": "e" * 64,
            "recipe_sha256": "f" * 64,
            "build_inputs_sha256": "a" * 64,
            "adapter_bundle_sha256": "c" * 64,
            "subject_workdir": selected_workdir,
            "executable": [sys.executable],
            "tool_slice_sha256": "1" * 64,
            "platform_sha256": "2" * 64,
        }
        for tool in TOOLBOX_TOOLS
    }
    projection = {
        "schema_version": 3,
        "toolbox_recipe_sha256": "9" * 64,
        "tools": {
            tool: {
                name: value for name, value in registered.items() if name != "adapter_bundle_sha256"
            }
            for tool, registered in tools.items()
        },
    }
    digest = hashlib.sha256(
        json.dumps(projection, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        **projection,
        "schema_version": 5,
        "tools": tools,
        "toolbox_manifest_sha256": digest,
        "toolbox_recipe_sha256": "9" * 64,
        "harness_revision": "d" * 40,
    }


def replay_document() -> dict[str, object]:
    return {
        "backend": {
            "server_image_uri": "registry/replay@sha256:" + "f" * 64,
            "fixture_sha256": "1" * 64,
            "serving_mode": "sorted",
            "latency_model": {
                "deadlines_ms": {
                    "worker_page": 107,
                    "pivot_probe": 41,
                    "structure_probe": 49,
                },
                "scale": 1.0,
                "jitter": "none",
            },
        },
        "allocation": {
            "subject_vcpus": 1,
            "replay_vcpus": 2,
            "replay_memory_gb": 2,
            "replay_parquet_connections": 64,
            "replay_max_concurrent_requests": 64,
            "replay_prefetch": False,
            "replay_prefetch_max_windows": 96,
            "replay_heap_percent": 75,
        },
        "capacity_status": "calibrated",
    }


GO_REPLAY_BUCKET = "runner-replay-canary"


def go_replay_document() -> dict[str, object]:
    """The Go case the golden v0.6.0 scrape's server was started for (its provenance):
    the approved image over a staged SeekParquet dataset, shape latency 40/20/30 ms,
    64 concurrent requests and the listing index at its 64 MiB default budget."""
    document = replay_document()
    backend = document["backend"]
    allocation = document["allocation"]
    assert isinstance(backend, dict) and isinstance(allocation, dict)
    approved = next(iter(replay.APPROVED_GO_REPLAY_IMAGES))
    backend.update(
        server_image_uri=f"ghcr.io/varveio/swath-replay@{approved}",
        server_implementation="go",
        fixture_uri=f"gs://fixtures/{GO_REPLAY_BUCKET}/sorted/manifest.json",
        latency_model={
            "deadlines_ms": {"worker_page": 40, "pivot_probe": 20, "structure_probe": 30},
            "scale": 1.0,
            "jitter": "none",
        },
    )
    allocation.update(
        replay_max_concurrent_requests=64,
        replay_list_index=True,
        replay_list_index_max_bytes=67108864,
    )
    return document


def basic_worker_argv(
    tmp_path: Path, *, replay: bool = False, replay_doc: dict[str, object] | None = None
) -> list[str]:
    replay = replay or replay_doc is not None
    backend = (replay_doc or {}).get("backend")
    go = isinstance(backend, dict) and backend.get("server_implementation") == "go"
    metadata = image_metadata()
    tools = metadata["tools"]
    assert isinstance(tools, dict)
    selected = tools["aws-cli"]
    assert isinstance(selected, dict)
    metadata_path = tmp_path / "image-metadata.json"
    metadata_path.write_text(json.dumps(metadata))
    argv = [
        "--tool",
        "aws-cli",
        "--mode",
        "recursive",
        "--purpose",
        "measurement",
        "--bucket",
        # A Go scrape states its bucket, and the worker refuses one that is not the case's.
        GO_REPLAY_BUCKET if go else "bucket",
        "--region",
        "region",
        "--output",
        str(tmp_path / "attempt"),
        "--destination",
        "gs://results/job/",
        "--image",
        "registry/derived@sha256:" + "a" * 64,
        "--toolbox-manifest-sha256",
        str(metadata["toolbox_manifest_sha256"]),
        "--toolbox-recipe-sha256",
        str(metadata["toolbox_recipe_sha256"]),
        "--tool-recipe-sha256",
        str(selected["recipe_sha256"]),
        "--tool-build-inputs-sha256",
        str(selected["build_inputs_sha256"]),
        "--tool-version",
        str(selected["tool_version"]),
        "--tool-build-sha256",
        str(selected["tool_build_sha256"]),
        "--adapter-bundle-sha256",
        str(selected["adapter_bundle_sha256"]),
        "--harness-revision",
        str(metadata["harness_revision"]),
        "--subject-workdir",
        str(selected["subject_workdir"]),
        "--group-id",
        "g20260816-000000",
        "--job-name",
        "suite-aws-cli-9f300cc4d2b1-s1",
        "--case-id",
        "aws-cli.9f300cc4d2b1",
        "--attempt-id",
        "aws-cli.9f300cc4d2b1.s1",
        "--image-set-sha256",
        "1" * 64,
        "--machine-type",
        "machine",
        "--vcpus",
        "4" if replay else "2",
        "--memory-gb",
        "8" if replay else "4",
        "--container-memory-gb",
        "4" if replay else "none",
        "--config",
        '{"mode":"recursive"}',
        "--adapter-root",
        str(ROOT / "tools"),
        "--image-metadata",
        str(metadata_path),
    ]
    if replay:
        document = replay_document() if replay_doc is None else replay_doc
        raw = json.dumps(document, sort_keys=True, separators=(",", ":"))
        argv.extend(["--endpoint-url", measure.REPLAY_ENDPOINT_URL, "--replay-config", raw])
    return argv


def test_worker_requirement_versions_match_repository_lock() -> None:
    locked = {
        package["name"].lower(): package["version"]
        for package in tomllib.loads((ROOT / "uv.lock").read_text())["package"]
    }
    for line in (ROOT / "benchmark/build/requirements-worker.txt").read_text().splitlines():
        name, version = line.split("==", 1)
        assert locked[name.lower()] == version


def test_normalize_to_path_always_forwards_the_config_blob() -> None:
    """The subprocess boundary carries ``--config`` unconditionally, never a
    Python-level default silently swallowed before the flag reaches argv."""
    command = adapters._normalizer_command(
        "adapter", "recursive", "prefix/", {"mode": "recursive", "concurrency": 4}
    )
    assert command[-2:] == ["--config", '{"concurrency":4,"mode":"recursive"}']

    empty = adapters._normalizer_command("adapter", "recursive", "prefix/", {})
    assert empty[-2:] == ["--config", "{}"]


def test_native_parquet_count_and_normalize_are_file_backed(tmp_path: Path) -> None:
    """The worker's dataset-sink path, driven through a real Parquet dataset adapter.

    Swath's ``list-dataset`` mode, on the sink its v0.6.0 binary actually wrote
    (the capsule's preserved observation): the count and the normalization run
    one pipeline over the manifest, the parts and the run report beside the
    dataset.
    """
    observed = ROOT / "tools/swath/receipts/observations-v0.6.0/adapter-modes/list-dataset/native"
    native = tmp_path / "native"
    shutil.copytree(observed, native)
    adapter = ROOT / "tools/swath/adapter"
    stdout = tmp_path / "stdout.log"
    stdout.write_bytes(b"")
    assert adapters.count_rows(adapter, "swath", "list-dataset", "", stdout, native) == 318
    normalized = tmp_path / "normalized.tsv"
    adapters.normalize_to_path(
        adapter,
        "swath",
        "list-dataset",
        "",
        normalized,
        dataset=native / "listing",
    )
    assert normalized.read_bytes() == (observed.parent.parent / "normalized.txt").read_bytes()


def test_timeout_kills_process_group_and_records_cgroup_oom(tmp_path: Path) -> None:
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    (cgroup / "memory.current").write_text("10")
    (cgroup / "memory.peak").write_text("20")
    (cgroup / "memory.events").write_text("oom 1\noom_kill 0\n")
    script = (
        "import pathlib,subprocess,sys,time; "
        "p=pathlib.Path(sys.argv[1]); "
        "subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
        "p.joinpath('memory.events').write_text('oom 3\\noom_kill 1\\n'); "
        "time.sleep(60)"
    )
    old = os.environ.get("BENCHMARK_CGROUP_DIR")
    os.environ["BENCHMARK_CGROUP_DIR"] = str(cgroup)
    try:
        result = measure.run_tool(
            (sys.executable, "-c", script, str(cgroup)),
            tmp_path,
            timeout=1,
            term_grace=0.1,
            env=dict(os.environ),
        )
    finally:
        if old is None:
            os.environ.pop("BENCHMARK_CGROUP_DIR", None)
        else:
            os.environ["BENCHMARK_CGROUP_DIR"] = old
    assert result["timed_out"] is True
    assert result["process_group_empty"] is True
    assert result["descendants_empty"] is True
    assert result["subreaper_enabled"] is True
    elapsed_ns = result["elapsed_ns"]
    assert isinstance(elapsed_ns, int)
    assert elapsed_ns >= 1_000_000
    cgroup_result = result["cgroup"]
    assert isinstance(cgroup_result, dict)
    assert cgroup_result["oom_delta"] == 2
    assert cgroup_result["oom_kill_delta"] == 1


def test_each_exec_reports_its_own_peak_rss(tmp_path: Path) -> None:
    """Two execs share one worker, and RSS must not travel between them.

    ``RUSAGE_CHILDREN`` is a process-lifetime high-water mark: with an untimed
    setup exec ahead of the subject, a fat setup would publish its own peak as
    the subject's measurement. Per-invocation ``os.wait4`` rusage is what
    separates them (Linux semantics; this suite is Linux-only).

    Every figure here is read against the lean baseline rather than an absolute
    bound: a forked child starts at the floor the worker was reset to, which is
    whatever process ran this suite, and the fat child is sized to clear it.
    """

    def peak(name: str, script: str) -> int:
        directory = tmp_path / name
        directory.mkdir()
        execution = measure.run_tool(
            (sys.executable, "-c", script),
            directory,
            timeout=60,
            term_grace=0.1,
            env=dict(os.environ),
        )
        value = execution["max_rss_kb"]
        assert isinstance(value, int)
        return value

    before = peak("before", "pass")
    # Written to, not merely allocated: a calloc this size is untouched zero
    # pages that never become resident.
    fatten = f"b = bytearray({before + 300_000} * 1024); b[::4096] = b'x' * (len(b) // 4096)"
    fat = peak("fat", fatten)
    after = peak("after", "pass")
    assert fat > before + 200_000
    # The claim: the fat exec's peak did not follow the lean one that came next.
    assert after < before + 20_000


def test_a_workers_own_balloon_does_not_become_the_next_subjects_peak(tmp_path: Path) -> None:
    """The floor a fork inherits is the parent's mark, so the worker drops it first.

    A child inherits ``mm->hiwater_rss`` rather than the parent's live
    footprint, so a worker that ever ballooned would publish that balloon as
    every later subject's measurement: 300 MB touched and freed here makes
    ``python -c pass`` report 318 MB without the pre-fork reset. Linux
    semantics; this suite is Linux-only.

    The worker is a fresh interpreter importing only ``benchmark.measure``, as
    the real worker does, so its floor is the worker's (about 57 MB measured
    on Linux x86-64), not this suite's.
    """
    # Probed against the kernel directly rather than read off the recorded
    # flag: a worker that stopped resetting must fail this test, not skip it.
    if not procs.reset_self_peak_rss():
        pytest.skip("this kernel refuses the clear_refs peak reset")

    worker = """
import json, os, sys
from pathlib import Path
import benchmark.measure as measure

def lean_exec(name):
    directory = Path(sys.argv[1]) / name
    directory.mkdir()
    return measure.run_tool(
        (sys.executable, "-c", "pass"), directory, timeout=60, term_grace=0.1,
        env=dict(os.environ),
    )

before = lean_exec("before")
# Written to, not merely allocated, and then released: the worker's live
# footprint returns to lean while its high-water mark stays fat.
balloon = bytearray(300_000 * 1024)
balloon[::4096] = b"x" * (len(balloon) // 4096)
del balloon
after = lean_exec("after")
print(json.dumps({"before": before, "after": after}, default=str))
"""
    completed = subprocess.run(
        (sys.executable, "-c", worker, str(tmp_path)),
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    runs = json.loads(completed.stdout.splitlines()[-1])
    before, after = runs["before"], runs["after"]
    baseline = before["max_rss_kb"]
    assert isinstance(baseline, int)
    assert before["max_rss_floor_reset"] is True

    peak = after["max_rss_kb"]
    assert isinstance(peak, int)
    # The claim: a balloon this worker has already freed did not follow it into
    # the child and get published as that child's peak.
    assert peak < baseline + 100_000

    floor = after["max_rss_floor_kb"]
    assert isinstance(floor, int)
    assert 0 < floor < 150_000


def test_a_refused_peak_reset_is_recorded_rather_than_assumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The figure publishes either way, so the flag is what qualifies the floor.

    Where procfs refuses the write the floor stays the fattest this worker has
    ever been, and a reader given the number alone would read a stale balloon as
    the subject's own footprint.
    """
    monkeypatch.setattr(procs, "reset_self_peak_rss", lambda: False)
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    execution = measure.run_tool(
        (sys.executable, "-c", "pass"),
        attempt,
        timeout=30,
        term_grace=0.1,
        env=dict(os.environ),
    )
    assert execution["max_rss_floor_reset"] is False
    floor = execution["max_rss_floor_kb"]
    assert isinstance(floor, int)
    assert floor > 0


def test_the_container_peak_records_whether_it_could_be_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cgroup peak is per container, so it is the setup exec's too.

    A kernel that takes the reset write leaves the subject a fresh high-water
    mark; one that refuses leaves the larger of the two phases, and the flag is
    what tells a reader which of the two the number is.
    """
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    (cgroup / "memory.current").write_text("10")
    (cgroup / "memory.peak").write_text("2048")
    (cgroup / "memory.events").write_text("oom 0\noom_kill 0\n")
    monkeypatch.setenv("BENCHMARK_CGROUP_DIR", str(cgroup))
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    execution = measure.run_tool(
        (sys.executable, "-c", "pass"),
        attempt,
        timeout=30,
        term_grace=0.1,
        env=dict(os.environ),
        reset_peak=True,
    )
    cgroup_result = execution["cgroup"]
    assert isinstance(cgroup_result, dict)
    assert cgroup_result["memory_peak_reset"] is True
    assert (cgroup / "memory.peak").read_text() == "reset"

    assert procs.reset_memory_peak(tmp_path / "absent") is False
    assert procs.reset_memory_peak(None) is False


def test_unknown_cgroup_events_produce_unknown_oom_deltas(tmp_path: Path) -> None:
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    snapshot = procs.cgroup_snapshot(cgroup)
    assert snapshot["memory_events"] is None
    assert procs._event_delta(snapshot["memory_events"], {}, "oom") is None
    assert procs._event_delta({}, snapshot["memory_events"], "oom_kill") is None


def test_environment_boundary_rejects_reserved_collisions() -> None:
    assert "reserved" in (measure.validate_environment_inputs({"HOME": "/tmp"}) or "")
    assert "reserved" in (measure.validate_environment_inputs({"AWS_ACCESS_KEY_ID": "x"}) or "")


def test_credential_payload_parses_and_refuses_the_wrong_stratum() -> None:
    parsed = measure.resolve_credential_env(
        "public-read",
        {
            CREDENTIAL_ENV_VAR: (
                "AWS_ACCESS_KEY_ID=AKIAEXAMPLE\nAWS_SECRET_ACCESS_KEY=secret/value+with=padding\n\n"
            )
        },
    )
    # A secret access key may itself contain '=', so only the first one splits.
    assert parsed == {
        "AWS_ACCESS_KEY_ID": "AKIAEXAMPLE",
        "AWS_SECRET_ACCESS_KEY": "secret/value+with=padding",
    }
    assert measure.resolve_credential_env(None, {}) == {}
    with pytest.raises(ValueError, match="missing required key"):
        measure.resolve_credential_env(
            "public-read", {CREDENTIAL_ENV_VAR: "AWS_ACCESS_KEY_ID=AKIAEXAMPLE"}
        )
    with pytest.raises(ValueError, match="unsupported key"):
        measure.resolve_credential_env("authenticated", {CREDENTIAL_ENV_VAR: "GOOGLE_TOKEN=nope"})
    with pytest.raises(ValueError, match="requires"):
        measure.resolve_credential_env("public-read", {})
    with pytest.raises(ValueError, match="no auth role"):
        measure.resolve_credential_env(None, {CREDENTIAL_ENV_VAR: "AWS_ACCESS_KEY_ID=AKIAEXAMPLE"})


def test_image_metadata_claim_mismatch_refuses(tmp_path: Path) -> None:
    metadata = image_metadata()
    tools = metadata["tools"]
    assert isinstance(tools, dict)
    selected = tools["aws-cli"]
    assert isinstance(selected, dict)
    metadata_path = tmp_path / "image-metadata.json"
    metadata_path.write_text(json.dumps(metadata))
    args = type(
        "Args",
        (),
        {
            "image_metadata": str(metadata_path),
            "tool": "aws-cli",
            "tool_version": "wrong",
            "tool_build_sha256": "b" * 64,
            "adapter_bundle_sha256": "c" * 64,
            "harness_revision": "d" * 40,
            "tool_recipe_sha256": selected["recipe_sha256"],
            "tool_build_inputs_sha256": selected["build_inputs_sha256"],
            "image": "registry/derived@sha256:" + "f" * 64,
            "subject_workdir": os.getcwd(),
            "toolbox_manifest_sha256": metadata["toolbox_manifest_sha256"],
            "toolbox_recipe_sha256": metadata["toolbox_recipe_sha256"],
        },
    )()
    assert "does not match" in (measure.validate_image_metadata(args) or "")

    selected["executable"] = ["/tampered"]
    metadata_path.write_text(json.dumps(metadata))
    assert "invalid toolbox manifest hash" in (measure.validate_image_metadata(args) or "")


def test_subject_runs_in_registered_cwd_without_moving_attempt_paths(tmp_path: Path) -> None:
    subject_workdir = tmp_path / "subject"
    subject_workdir.mkdir()
    attempt = (tmp_path / "attempt").resolve()
    attempt.mkdir()
    execution = measure.run_tool(
        (sys.executable, "-c", "import os; print(os.getcwd())"),
        attempt,
        timeout=5,
        term_grace=0.1,
        env=dict(os.environ),
        cwd=str(subject_workdir),
    )
    assert execution["exit_code"] == 0
    assert (attempt / "stdout.log").read_text().strip() == str(subject_workdir)


def test_count_failure_is_distinct_postprocessing_failure() -> None:
    assert measure.final_exit_code(0, False, "count failed") == 11
    assert measure.final_exit_code(1, False, None) == 0
    assert measure.final_exit_code(124, True, None) == 0
    assert measure.final_exit_code(0, False, None, oom_kill_delta=1) == 1
    assert measure.final_exit_code(0, False, None, process_group_empty=False) == 1
    assert measure.final_exit_code(0, False, None, descendants_empty=False) == 1
    assert measure.final_exit_code(0, False, None, process_tree_clean=False) == 1


def test_setsid_descendant_is_killed_and_marks_process_tree_unclean(tmp_path: Path) -> None:
    pid_file = tmp_path / "child.pid"
    script = (
        "import pathlib,subprocess,sys; "
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'], "
        "start_new_session=True); pathlib.Path(sys.argv[1]).write_text(str(p.pid))"
    )
    result = measure.run_tool(
        (sys.executable, "-c", script, str(pid_file)),
        tmp_path,
        timeout=5,
        term_grace=0.1,
        env=dict(os.environ),
    )
    child_pid = int(pid_file.read_text())
    assert result["exit_code"] == 0
    assert result["timed_out"] is False
    assert result["process_tree_clean"] is False
    assert result["descendants_empty"] is True
    with pytest.raises(ProcessLookupError):
        os.kill(child_pid, signal.SIGCONT)


def test_count_failure_uploads_result_marker_before_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    metadata = image_metadata()
    tools = metadata["tools"]
    assert isinstance(tools, dict)
    selected = tools["aws-cli"]
    assert isinstance(selected, dict)
    metadata_path = tmp_path / "image-metadata.json"
    metadata_path.write_text(json.dumps(metadata))
    attempt = tmp_path / "attempt"
    uploaded: list[tuple[str, bytes]] = []
    monkeypatch.setattr(
        adapters,
        "compile_command",
        lambda *_args, **_kwargs: ((sys.executable, "-c", "print('one')"), {}),
    )
    monkeypatch.setattr(measure, "row_count_for", lambda *_args: (None, "count failed"))
    monkeypatch.setattr(
        gcs,
        "upload_file",
        lambda path, uri, **_kwargs: uploaded.append((uri, Path(path).read_bytes())),
    )
    code = measure.main(
        [
            "--tool",
            "aws-cli",
            "--mode",
            "recursive",
            "--purpose",
            "measurement",
            "--bucket",
            "bucket",
            "--region",
            "region",
            "--output",
            str(attempt),
            "--destination",
            "gs://results/job/",
            "--image",
            "registry/derived@sha256:" + "a" * 64,
            "--toolbox-manifest-sha256",
            str(metadata["toolbox_manifest_sha256"]),
            "--toolbox-recipe-sha256",
            str(metadata["toolbox_recipe_sha256"]),
            "--tool-recipe-sha256",
            str(selected["recipe_sha256"]),
            "--tool-build-inputs-sha256",
            str(selected["build_inputs_sha256"]),
            "--tool-version",
            str(selected["tool_version"]),
            "--tool-build-sha256",
            str(selected["tool_build_sha256"]),
            "--adapter-bundle-sha256",
            str(selected["adapter_bundle_sha256"]),
            "--harness-revision",
            str(metadata["harness_revision"]),
            "--subject-workdir",
            str(selected["subject_workdir"]),
            "--group-id",
            "g20260816-000000",
            "--job-name",
            "suite-aws-cli-9f300cc4d2b1-s1",
            "--case-id",
            "aws-cli.9f300cc4d2b1",
            "--attempt-id",
            "aws-cli.9f300cc4d2b1.s1",
            "--image-set-sha256",
            "1" * 64,
            "--machine-type",
            "machine",
            "--vcpus",
            "2",
            "--memory-gb",
            "4",
            "--container-memory-gb",
            "none",
            "--config",
            '{"mode": "recursive"}',
            "--adapter-root",
            str(ROOT / "tools"),
            "--image-metadata",
            str(metadata_path),
        ]
    )
    assert code == measure.EXIT_POSTPROCESSING_FAILED
    assert uploaded[-1][0].endswith("/result.json")
    result = json.loads(uploaded[-1][1])
    assert result["exit_code"] == 0
    assert result["row_count"] is None
    assert result["row_count_error"] == "count failed"
    assert result["tool_recipe_sha256"] == selected["recipe_sha256"]
    assert result["toolbox_manifest_sha256"] == metadata["toolbox_manifest_sha256"]
    assert result["applied_subject_workdir"] == selected["subject_workdir"]


def test_the_cases_config_and_heap_share_reach_the_capsule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The case's ``config`` blob and the visible ceiling reach the compiled request.

    ``visible_memory_gb`` is the container ceiling when the case set one, else
    the whole box; ``heap_percent`` is the harness's one methodology constant,
    never a per-case choice.
    """
    metadata = image_metadata()
    tools = metadata["tools"]
    assert isinstance(tools, dict)
    selected = tools["aws-cli"]
    assert isinstance(selected, dict)
    metadata_path = tmp_path / "image-metadata.json"
    metadata_path.write_text(json.dumps(metadata))
    attempt = tmp_path / "attempt"

    calls: list[dict[str, object]] = []

    def record_call(*_args: object, **kwargs: object) -> tuple[tuple[str, ...], dict[str, str]]:
        calls.append(kwargs)
        return (sys.executable, "-c", "print('one')"), {}

    monkeypatch.setattr(adapters, "compile_command", record_call)
    monkeypatch.setattr(measure, "row_count_for", lambda *_args: (0, None))
    monkeypatch.setattr(gcs, "upload_file", lambda *_args, **_kwargs: None)

    argv = [
        "--tool",
        "aws-cli",
        "--mode",
        "recursive",
        "--purpose",
        "measurement",
        "--bucket",
        "bucket",
        "--region",
        "region",
        "--output",
        str(attempt),
        "--destination",
        "gs://results/job/",
        "--image",
        "registry/derived@sha256:" + "a" * 64,
        "--toolbox-manifest-sha256",
        str(metadata["toolbox_manifest_sha256"]),
        "--toolbox-recipe-sha256",
        str(metadata["toolbox_recipe_sha256"]),
        "--tool-recipe-sha256",
        str(selected["recipe_sha256"]),
        "--tool-build-inputs-sha256",
        str(selected["build_inputs_sha256"]),
        "--tool-version",
        str(selected["tool_version"]),
        "--tool-build-sha256",
        str(selected["tool_build_sha256"]),
        "--adapter-bundle-sha256",
        str(selected["adapter_bundle_sha256"]),
        "--harness-revision",
        str(metadata["harness_revision"]),
        "--subject-workdir",
        str(selected["subject_workdir"]),
        "--group-id",
        "g20260816-000000",
        "--job-name",
        "suite-aws-cli-9f300cc4d2b1-s1",
        "--case-id",
        "aws-cli.9f300cc4d2b1",
        "--attempt-id",
        "aws-cli.9f300cc4d2b1.s1",
        "--image-set-sha256",
        "1" * 64,
        "--machine-type",
        "machine",
        "--vcpus",
        "2",
        "--memory-gb",
        "4",
        "--container-memory-gb",
        "2",
        "--config",
        '{"mode": "recursive", "concurrency": 8}',
        "--adapter-root",
        str(ROOT / "tools"),
        "--image-metadata",
        str(metadata_path),
    ]
    assert measure.main(argv) == 0
    assert len(calls) == 1
    assert calls[0]["config"] == {"mode": "recursive", "concurrency": 8}
    assert calls[0]["visible_memory_gb"] == 2.0  # the container ceiling, not the 4 GB box
    assert calls[0]["heap_percent"] == HEAP_PERCENT

    # The same answer arrives twice in one request; disagreement is a controller
    # bug, and the config is what the case hashed.
    assert argv[2:4] == ["--mode", "recursive"]
    assert measure.main([*argv[:3], "recursive-jsonl", *argv[4:]]) == 2
    assert len(calls) == 1


def test_replay_flags_are_paired_canonical_and_reach_the_capsule() -> None:
    document = replay_document()
    raw = json.dumps(document, sort_keys=True, separators=(",", ":"))
    parsed = measure.parse_replay_config(measure.REPLAY_ENDPOINT_URL, raw)
    assert parsed is not None and parsed.as_dict() == document
    with pytest.raises(ValueError, match="stated together"):
        measure.parse_replay_config(measure.REPLAY_ENDPOINT_URL, "")
    with pytest.raises(ValueError, match="canonical"):
        measure.parse_replay_config(measure.REPLAY_ENDPOINT_URL, json.dumps(document))


def _fake_replay_worker(
    monkeypatch: pytest.MonkeyPatch,
    events: list[str],
    compiled: list[dict[str, object]],
    times: dict[str, float] | None = None,
    subject_envs: list[dict[str, str]] | None = None,
    subject_seconds: float = 0.03,
) -> None:
    """A replay worker whose server, CPU counters and upload are stand-ins.

    ``times`` gets the monotonic time each phase (``before``, ``timer``, ...)
    first happened, for launch-boundary checks.
    """
    times = {} if times is None else times

    def compile_subject(*_args: object, **kwargs: object) -> tuple[tuple[str, ...], dict[str, str]]:
        compiled.append(kwargs)
        sleep = f"import time; time.sleep({subject_seconds}); print('one')"
        return (sys.executable, "-c", sleep), {}

    monkeypatch.setattr(adapters, "compile_command", compile_subject)

    def replay_ready() -> dict[str, object]:
        events.append("ready")
        times.setdefault("ready", time.monotonic())
        return {"state": "ready", "wait_ms": 1, "attempts": 1, "last_error": None}

    monkeypatch.setattr(replay_runtime, "wait_for_replay", replay_ready)

    def scrape(
        evidence: dict[str, object], phase: str, *, elapsed_s: float | None = None
    ) -> dict[str, object]:
        events.append(phase)
        times.setdefault(phase, time.monotonic())
        requests = 3 if phase == "before" else 4
        result: dict[str, object] = {
            "observed_at": "2026-08-20T00:00:00+00:00",
            "metrics": {
                "server": {"jvm": {"heap_bytes": 7}},
                "meters": [
                    {
                        "name": "swath.replay.http.requests",
                        "type": "counter",
                        "tags": {},
                        "count": requests,
                    },
                    {
                        "name": "swath.replay.http.errors",
                        "type": "counter",
                        "tags": {},
                        "count": 0,
                    },
                ],
            },
        }
        if elapsed_s is not None:
            result["elapsed_s"] = elapsed_s
        return result

    monkeypatch.setattr(replay_runtime, "scrape_metrics", scrape)
    monkeypatch.setattr(replay_runtime, "REPLAY_SAMPLE_INTERVAL_S", 0.005)
    ticks: dict[frozenset[int], int] = {}

    def cpuset_jiffies(cpus: set[int], *_args: object) -> tuple[int, int]:
        key = frozenset(cpus)
        ticks[key] = ticks.get(key, 0) + 10
        return ticks[key] // 2, ticks[key]

    monkeypatch.setattr(replay_runtime, "_cpuset_jiffies", cpuset_jiffies)
    monkeypatch.setattr(replay_runtime, "_host_memory_and_load", lambda: (1024, 0.25))
    real_run_tool = measure.run_tool

    def timed(
        argv: tuple[str, ...],
        attempt_dir: Path,
        timeout: int,
        term_grace: float,
        env: dict[str, str],
        *,
        cwd: str | None = None,
        reset_peak: bool = False,
        stdout_path: Path | None = None,
    ) -> dict[str, object]:
        events.append("timer")
        times.setdefault("timer", time.monotonic())
        if subject_envs is not None:
            subject_envs.append(dict(env))
        return real_run_tool(
            argv,
            attempt_dir,
            timeout,
            term_grace,
            env,
            cwd=cwd,
            reset_peak=reset_peak,
            stdout_path=stdout_path,
        )

    monkeypatch.setattr(measure, "run_tool", timed)
    monkeypatch.setattr(measure, "row_count_for", lambda *_args: (1, None))
    monkeypatch.setattr(gcs, "upload_file", lambda *_args, **_kwargs: None)


def test_replay_readiness_precedes_timer_and_metrics_persist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    compiled: list[dict[str, object]] = []
    _fake_replay_worker(monkeypatch, events, compiled)
    argv = basic_worker_argv(tmp_path, replay=True)
    argv[argv.index("--purpose") + 1] = "diagnostic"
    assert measure.main(argv) == 0
    assert events[:3] == ["ready", "before", "timer"]
    assert events[-1] == "after"
    assert compiled[0]["endpoint_url"] == measure.REPLAY_ENDPOINT_URL
    result = json.loads((tmp_path / "attempt/result.json").read_text())
    assert result["replay"] == replay_document()
    assert result["replay_evidence"]["readiness"]["state"] == "ready"
    assert result["replay_evidence"]["before"]["metrics"]["meters"][0]["count"] == 3
    assert result["replay_evidence"]["samples"]
    assert result["replay_evidence"]["resource_samples"]
    assert result["replay_evidence"]["after"]["metrics"]["server"]["jvm"] == {"heap_bytes": 7}
    assert result["replay_evidence"]["errors"] == []
    assert result["worker_exit_code"] == 0
    assert result["evidence_profile"] == "minimal-replay"
    assert result["product"] is None
    assert result["stderr"]["sha256"] is None
    assert result["native_manifest"] == {}
    assert result["native_files"] == {}
    assert "native_inventory" in result["postprocessing_seconds"]
    assert "native_manifest" not in result["postprocessing_seconds"]
    assert verify.result_semantic_errors(result) == []


GO_GOLDEN = Path(__file__).parent / "golden" / "go-replay-v0.6.0-metrics.json"


@pytest.mark.parametrize("activation", ["off", "denied", "stalled"])
def test_host_activation_never_holds_the_worker_or_reaches_the_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, activation: str
) -> None:
    """With the signal set, the mount check runs on the collector's own
    ``replay-host`` thread: a denied or stalled mount table delays neither
    readiness, sampling nor launch, and holds publication no longer than the
    documented bound on the final host reading (``HOST_FINISH_TIMEOUT_S``,
    after the ``after`` scrape). The grade over the golden v0.6.0 scrape, read
    under the Go configuration that scrape was taken for, stays TIMING_VALID.
    Without the signal nothing new happens at all. The signal is the worker's
    only: the tool's environment never carries it."""
    golden = json.loads(GO_GOLDEN.read_text())
    times: dict[str, float] = {}
    subject_envs: list[dict[str, str]] = []
    _fake_replay_worker(monkeypatch, [], [], times, subject_envs, subject_seconds=0.15)

    def scrape(
        _evidence: dict[str, object], phase: str, *, elapsed_s: float | None = None
    ) -> dict[str, object]:
        times.setdefault(phase, time.monotonic())
        observation = dict(golden["after" if phase == "sample" else phase])
        if elapsed_s is not None:
            observation["elapsed_s"] = elapsed_s
        return observation

    monkeypatch.setattr(replay_runtime, "scrape_metrics", scrape)
    gate = threading.Event()
    readers: list[str] = []

    class Table:
        def read_bytes(self) -> bytes:
            readers.append(threading.current_thread().name)
            if activation == "denied":
                raise PermissionError("injected denial")
            gate.wait(10)
            return b""

    monkeypatch.setattr(replay_host, "MOUNTINFO", Table())
    real_start = replay_host.HostCollector.start

    def start(collector: replay_host.HostCollector) -> replay_host.HostCollector:
        times.setdefault("activation", time.monotonic())
        return real_start(collector)

    monkeypatch.setattr(replay_host.HostCollector, "start", start)
    real_write = measure.write_result_atomic

    def write(path: Path, result: dict[str, object]) -> None:
        times.setdefault("published", time.monotonic())
        real_write(path, result)

    monkeypatch.setattr(measure, "write_result_atomic", write)
    if activation == "off":
        # Explicitly absent, so an ambient variable cannot switch collection on.
        monkeypatch.delenv(replay.HOST_EVIDENCE_ENV, raising=False)
    else:
        monkeypatch.setenv(replay.HOST_EVIDENCE_ENV, "1")
    document = go_replay_document()
    argv = basic_worker_argv(tmp_path, replay_doc=document)
    argv[argv.index("--purpose") + 1] = "diagnostic"
    try:
        assert measure.main(argv) == 0
    finally:
        gate.set()

    result = json.loads((tmp_path / "attempt/result.json").read_text())
    evidence = result["replay_evidence"]
    assert evidence["errors"] == [] and evidence["after"] is not None
    assert len(evidence["resource_samples"]) >= 5
    config = replay.parse_document(document)
    assert config.backend.is_go
    assert (
        replay.replay_refusals(config, evidence, purpose="diagnostic", bucket=GO_REPLAY_BUCKET)
        == ()
    )
    assert (
        replay.replay_timing_assessment(config, evidence, bucket=GO_REPLAY_BUCKET)["state"]
        == replay.TIMING_VALID
    )
    assert times["timer"] - times["before"] < 0.5
    # Publication waits at most the final reading's bound after the `after` scrape.
    assert times["published"] - times["after"] < replay_host.HOST_FINISH_TIMEOUT_S + 1.0
    assert all(replay.HOST_EVIDENCE_ENV not in env for env in subject_envs) and subject_envs
    if activation == "off":
        assert "host" not in evidence and "activation" not in times and readers == []
    else:
        # Readiness follows activation at once: nothing on the worker's own
        # thread waits for the mount table, which only the collector reads.
        assert times["ready"] - times["activation"] < 0.5
        assert readers == ["replay-host"]
        host = evidence["host"]
        assert host["start"] is None and host["incomplete"]
        if activation == "denied":
            assert host["activation"] == {"signal": True, "mount": "unreadable"}


def test_host_collection_started_at_worker_start_has_its_baseline_before_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The case that used to lose the interval: the server is ready on the first
    poll and no warm-up is declared, so the replay phase reaches launch within a
    few milliseconds. The collector starts before the worker's image checks and
    reads its host-wide baseline first (a few proc files), so the interval has
    its start endpoint before launch even though the server's cgroup lookup is
    slower than the way to launch and the server's counters only exist once it
    has finished."""
    times: dict[str, float] = {}
    _fake_replay_worker(monkeypatch, [], [], times)
    validate = measure.validate_image_metadata
    start_collector = replay_host.HostCollector.start

    def validated(args: Any) -> str | None:
        times.setdefault("image_validation", time.monotonic())
        return validate(args)

    def started(collector: replay_host.HostCollector) -> replay_host.HostCollector:
        times.setdefault("collector", time.monotonic())
        return start_collector(collector)

    monkeypatch.setattr(measure, "validate_image_metadata", validated)
    monkeypatch.setattr(replay_host.HostCollector, "start", started)
    ready = replay_runtime.wait_for_replay
    scrape = replay_runtime.scrape_metrics

    def first_poll() -> dict[str, object]:
        time.sleep(0.001)  # one loopback HTTP poll
        return ready()

    def scrape_once(evidence: dict[str, object], phase: str, **kwargs: Any) -> object:
        time.sleep(0.0015)  # one /metrics scrape and parse
        return scrape(evidence, phase, **kwargs)

    monkeypatch.setattr(replay_runtime, "wait_for_replay", first_poll)
    monkeypatch.setattr(replay_runtime, "scrape_metrics", scrape_once)
    monkeypatch.setenv(replay.HOST_EVIDENCE_ENV, "1")
    monkeypatch.setattr(replay_host, "mount_status", lambda: "cgroup2")
    monkeypatch.setattr(replay_host, "HOST_SAMPLE_INTERVAL_S", 0.01)

    def discover(*_args: object, **_kwargs: object) -> dict[str, object]:
        time.sleep(0.03)  # slower than the way to launch below
        return {"state": "unverified", "path": "/run/s3ls-host-cgroup/x.scope"}

    readings = iter(range(1, 10_000))

    def observe(probe: replay_host.HostProbe) -> dict[str, object]:
        time.sleep(0.0002)  # eight small proc and cgroup files
        n = next(readings)
        line = {"avg10": 1.0, "avg60": 1.0, "avg300": 0.0, "total_us": 100 * n}
        # The server's counters exist only once the lookup has found its cgroup.
        found = probe.server_cgroup.get("state") == "unverified"
        return {
            "server_memory": (
                {"current_bytes": n, "peak_bytes": 10 * n, "oom": 3, "oom_kill": 3}
                if found
                else None
            ),
            "pressure": {"io": {"some": line, "full": line}, "memory": None},
            "disks": {"nvme0n1": {"device": "259:0", "sectors_read": n, "sectors_written": n}},
            "errors": [],
        }

    monkeypatch.setattr(replay_host, "find_server_cgroup", discover)
    monkeypatch.setattr(replay_host.HostProbe, "observe", observe)
    argv = basic_worker_argv(tmp_path, replay=True)
    argv[argv.index("--purpose") + 1] = "diagnostic"
    assert measure.main(argv) == 0

    host = json.loads((tmp_path / "attempt/result.json").read_text())["replay_evidence"]["host"]
    assert times["collector"] < times["image_validation"]
    # The reported case: launch came before the lookup finished.
    assert host["launch"]["discovery_complete"] is False, host["launch"]
    assert host["discovery"]["finished_after_launch"] is True
    # Yet the baseline was in place, without server counters.
    assert host["launch"]["baseline_complete"] is True
    assert host["start"] is not None and host["start"]["server_memory"] is None
    assert host["incomplete"] == [] and host["version"] == replay.HOST_EVIDENCE_VERSION
    summary = host["summary"]
    assert summary["disks"]["nvme0n1"]["read_bytes"] is not None
    assert summary["pressure"]["io"]["some_stall_us"] is not None
    assert summary["interval_coverage"] == replay.HOST_INTERVAL_COVERAGE[2]
    first = summary["first_reading"]
    assert first["after_collector_start_s"] is not None and first["before_launch_s"] >= 0
    memory = summary["server_memory"]
    # No interval start for the server's counters; their lifetime figures stand.
    assert memory["oom_kills"] is None
    assert memory["oom_kills_lifetime"] == 3
    assert memory["oom_kills_lifetime_coverage"] == "complete"
    assert memory["peak_coverage"] == "complete"


@pytest.mark.parametrize(
    "fault", ["discovery-raises", "discovery-stalls", "observe-raises", "observe-stalls"]
)
def test_host_collection_faults_leave_the_graded_evidence_as_without_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    """Optional host evidence cannot reach the grading path or move the launch:
    an exception or a stall in it leaves `errors`, the after scrape, the
    refusals, the grade and the subject's launch after the before scrape
    exactly as a worker with no host collection at all."""
    monkeypatch.setattr(replay_host, "HOST_SAMPLE_INTERVAL_S", 0.005)
    monkeypatch.setattr(replay_host, "HOST_FINISH_TIMEOUT_S", 0.2)

    def run(directory: Path) -> tuple[dict[str, Any], float]:
        times: dict[str, float] = {}
        _fake_replay_worker(monkeypatch, [], [], times)
        directory.mkdir()
        argv = basic_worker_argv(directory, replay=True)
        argv[argv.index("--purpose") + 1] = "diagnostic"
        assert measure.main(argv) == 0
        result = json.loads((directory / "attempt/result.json").read_text())
        return dict(result["replay_evidence"]), times["timer"] - times["before"]

    # The default: no host cgroup mount, so no collector thread at all and no
    # host record -- exactly the worker before host evidence existed.
    baseline, baseline_launch = run(tmp_path / "baseline")
    assert "host" not in baseline
    # The opt-in, as the mount in the subject container switches it on.
    monkeypatch.setenv(replay.HOST_EVIDENCE_ENV, "1")
    monkeypatch.setattr(replay_host, "mount_status", lambda: "cgroup2")

    gate = threading.Event()

    def raises(*_args: object, **_kwargs: object) -> NoReturn:
        raise PermissionError("injected")

    def stalls(*_args: object, **_kwargs: object) -> dict[str, object]:
        gate.wait(10)
        return {}

    if fault == "discovery-raises":
        monkeypatch.setattr(replay_host, "find_server_cgroup", raises)
    elif fault == "discovery-stalls":
        monkeypatch.setattr(replay_host, "find_server_cgroup", stalls)
    elif fault == "observe-raises":
        monkeypatch.setattr(replay_host.HostProbe, "observe", raises)
    else:
        monkeypatch.setattr(replay_host.HostProbe, "observe", stalls)
    try:
        faulty, faulty_launch = run(tmp_path / "faulty")
    finally:
        gate.set()

    # Nothing waits for discovery: the launch follows the before scrape as
    # promptly with a stalled or failed host collection as with none.
    assert baseline_launch < 0.5 and faulty_launch < 0.5, (baseline_launch, faulty_launch)
    config = replay.parse_document(replay_document())
    assert faulty["errors"] == baseline["errors"] == []
    assert faulty["after"] is not None and baseline["after"] is not None
    assert faulty["resource_samples"] and baseline["resource_samples"]
    assert set(faulty) - {"host"} == set(baseline) - {"host"}
    for evidence in (faulty, baseline):
        assert replay.replay_refusals(config, evidence, purpose="diagnostic") == ()
    assert (
        replay.replay_timing_assessment(config, faulty)["state"]
        == replay.replay_timing_assessment(config, baseline)["state"]
    )
    host = faulty["host"]
    assert host["errors"] or host["incomplete"]


def test_missing_replay_metrics_publish_an_explicit_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        adapters,
        "compile_command",
        lambda *_args, **_kwargs: ((sys.executable, "-c", "print('must not run')"), {}),
    )
    monkeypatch.setattr(
        replay_runtime,
        "wait_for_replay",
        lambda: {"state": "ready", "wait_ms": 1, "attempts": 1, "last_error": None},
    )

    def missing(evidence: dict[str, object], phase: str, **_kwargs: object) -> None:
        errors = evidence["errors"]
        assert isinstance(errors, list)
        errors.append({"phase": phase, "error": "metrics unavailable"})
        return None

    monkeypatch.setattr(replay_runtime, "scrape_metrics", missing)
    monkeypatch.setattr(
        measure,
        "run_tool",
        lambda *_args, **_kwargs: pytest.fail("missing before evidence must precede timing"),
    )
    monkeypatch.setattr(gcs, "upload_file", lambda *_args, **_kwargs: None)

    assert (
        measure.main(basic_worker_argv(tmp_path, replay=True))
        == measure.EXIT_REPLAY_EVIDENCE_FAILED
    )
    result = json.loads((tmp_path / "attempt/result.json").read_text())
    assert result["execution"] is None
    assert result["wall_seconds"] is None
    assert result["replay_evidence"]["before"] is None
    assert result["replay_evidence"]["errors"] == [
        {"phase": "before", "error": "metrics unavailable"}
    ]


def test_worker_refuses_uncalibrated_replay_measurement(
    tmp_path: Path,
) -> None:
    argv = basic_worker_argv(tmp_path, replay=True)
    config_index = argv.index("--replay-config") + 1
    replay = json.loads(argv[config_index])
    replay["capacity_status"] = "uncalibrated"
    argv[config_index] = json.dumps(replay, sort_keys=True, separators=(",", ":"))

    assert measure.main(argv) == 2


def test_missing_credential_fails_before_adapter_or_subject(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(CREDENTIAL_ENV_VAR, raising=False)
    monkeypatch.setattr(
        adapters,
        "compile_command",
        lambda *_args, **_kwargs: pytest.fail("adapter must not be loaded"),
    )
    required = [
        "--tool",
        "x",
        "--mode",
        "x",
        "--purpose",
        "measurement",
        "--bucket",
        "b",
        "--region",
        "r",
        "--auth-role",
        "public-read",
        "--output",
        str(tmp_path),
        "--destination",
        "gs://x/",
        "--image",
        "x@sha256:" + "a" * 64,
        "--toolbox-manifest-sha256",
        "9" * 64,
        "--toolbox-recipe-sha256",
        "8" * 64,
        "--tool-recipe-sha256",
        "7" * 64,
        "--tool-build-inputs-sha256",
        "6" * 64,
        "--tool-version",
        "1",
        "--tool-build-sha256",
        "b" * 64,
        "--adapter-bundle-sha256",
        "c" * 64,
        "--harness-revision",
        "d" * 40,
        "--subject-workdir",
        os.getcwd(),
        "--group-id",
        "g20260816-000000",
        "--job-name",
        "suite-aws-cli-9f300cc4d2b1-s1",
        "--case-id",
        "aws-cli.9f300cc4d2b1",
        "--attempt-id",
        "aws-cli.9f300cc4d2b1.s1",
        "--image-set-sha256",
        "f" * 64,
        "--machine-type",
        "m",
        "--vcpus",
        "2",
        "--memory-gb",
        "4",
        "--container-memory-gb",
        "none",
        "--config",
        "{}",
    ]
    assert measure.main(required) == 2


def test_recursive_upload_preserves_native_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = tmp_path / "attempt"
    (attempt / "native/listing/data").mkdir(parents=True)
    (attempt / "native/listing/data/part.parquet").write_bytes(b"part")
    (attempt / "result.json").write_text("{}")
    uploaded: list[tuple[str, bool, bytes]] = []
    monkeypatch.setattr(
        gcs,
        "upload_file",
        lambda path, uri, *, create_only=False: uploaded.append(
            (uri, create_only, Path(path).read_bytes())
        ),
    )
    timings: dict[str, float] = {}
    assert measure.upload(attempt, "gs://bucket/leaf/", timings, retain_products=True)
    assert any(
        uri == "gs://bucket/leaf/native/listing/data/part.parquet" and create_only
        for uri, create_only, _body in uploaded
    )
    assert timings["artifact_upload"] >= 0
    # Create-only, and the marker last: a deterministic prefix plus overwrite
    # semantics would let a second execution merge into the first.
    result_uri, create_only, result_body = uploaded[-1]
    assert (result_uri, create_only) == ("gs://bucket/leaf/result.json", True)
    assert json.loads(result_body)["postprocessing_seconds"] == timings


def test_default_upload_omits_native_product_but_keeps_logs_and_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = tmp_path / "attempt"
    (attempt / "native").mkdir(parents=True)
    (attempt / "native/listing.txt").write_text("key\n")
    (attempt / "stderr.log.gz").write_bytes(b"log")
    (attempt / "result.json").write_text("{}")
    uploaded: list[str] = []
    monkeypatch.setattr(
        gcs,
        "upload_file",
        lambda _path, uri, **_kwargs: uploaded.append(uri),
    )
    monkeypatch.setattr(
        gcs,
        "upload_tree",
        lambda _path, uri, **_kwargs: uploaded.append(uri),
    )

    assert measure.upload(attempt, "gs://bucket/leaf/")

    assert "gs://bucket/leaf/stderr.log.gz" in uploaded
    assert "gs://bucket/leaf/result.json" in uploaded
    assert all("/native" not in uri for uri in uploaded)


def test_default_upload_keeps_the_run_report_out_of_a_dropped_native_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dataset stays behind; the subject's own run report travels, at the
    native-relative path a retained tree would have given it.

    No registered subject names a run report today, so the test names one."""
    monkeypatch.setattr(measure, "RUN_REPORT_NAMES", frozenset({"_run_report.json"}))
    attempt = tmp_path / "attempt"
    (attempt / "native/listing/data").mkdir(parents=True)
    (attempt / "native/listing/data/part-0.tsv.zst").write_bytes(b"rows")
    (attempt / "native/listing/_run_report.json").write_text('{"objects": 4}')
    (attempt / "stderr.log.gz").write_bytes(b"log")
    (attempt / "result.json").write_text("{}")
    uploaded: list[str] = []
    monkeypatch.setattr(gcs, "upload_file", lambda _path, uri, **_kwargs: uploaded.append(uri))
    monkeypatch.setattr(gcs, "upload_tree", lambda _path, uri, **_kwargs: uploaded.append(uri))

    assert measure.upload(attempt, "gs://bucket/leaf/")

    assert "gs://bucket/leaf/native/listing/_run_report.json" in uploaded
    assert not any(uri.endswith("part-0.tsv.zst") or uri.endswith("/native") for uri in uploaded)
    assert uploaded[-1] == "gs://bucket/leaf/result.json"
    assert measure.run_report_manifest(attempt / "native") == {
        "listing/_run_report.json": sha256_of(attempt / "native/listing/_run_report.json")
    }

    local = tmp_path / "results" / "leaf"
    assert measure.upload(attempt, str(local))
    assert (local / "native/listing/_run_report.json").read_text() == '{"objects": 4}'
    assert not (local / "native/listing/data").exists()


def test_local_publication_is_create_only(tmp_path: Path) -> None:
    """A second execution cannot merge with or replace a local evidence leaf."""
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    (attempt / "stdout.log.gz").write_bytes(b"first")
    (attempt / "result.json").write_text("{}")
    destination = tmp_path / "results" / "tool.case.s1"

    assert measure.upload(attempt, str(destination))
    assert (destination / "stdout.log.gz").read_bytes() == b"first"
    assert not measure.upload(attempt, str(destination))
    assert (destination / "stdout.log.gz").read_bytes() == b"first"


def test_a_staged_artifact_whose_digest_moved_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The case hashed this content, so other bytes are a different case in its clothes."""
    monkeypatch.setattr(gcs, "download_bytes", lambda _uri: b"cut/\npoints/\n")
    staged = measure.stage_artifact(
        "gs://results/suite/b/tool.abc.s1/native/hints.input",
        hashlib.sha256(b"cut/\npoints/\n").hexdigest(),
        tmp_path / "inbound",
    )
    assert staged.read_bytes() == b"cut/\npoints/\n"

    with pytest.raises(ValueError, match=r"not the \S+ this case consumes"):
        measure.stage_artifact(
            "gs://results/suite/b/tool.abc.s1/native/hints.input", "0" * 64, tmp_path / "inbound"
        )


INLINE_CAPSULE = '''\
"""A fixture capsule whose measurement runs a setup exec before the timed subject."""

import sys
import threading
from pathlib import Path

from benchmark.runtime.command_adapter import (
    CommandAdapterError,
    CommandRequest,
    Executable,
    Mode,
    Stated,
)

TOOL = "s3-fast-list"
EXECUTABLES = (Executable("fixture", (sys.executable,)),)
SUPPORTS_UNSIGNED = True
PRODUCT = {"listing": "listing.txt"}
LISTING = "listing"
"""What a fixture mode publishes its measured product as."""

MODES = {
    "split": Mode(
        product="text",
        fields=("key",),
        axes={"segments": Stated()},
        purpose_ceiling="preparation",
    ),
    "hinted": Mode(
        product="text",
        fields=("key",),
        axes={"segments": Stated()},
        inline="split",
        artifacts=PRODUCT,
        product_artifact=LISTING,
    ),
    # The two classes of subject, side by side: one that only prints, and one
    # with an output flag of its own.
    "prints": Mode(
        product="text",
        fields=("key",),
        axes={"segments": Stated()},
        artifacts=PRODUCT,
        product_artifact=LISTING,
    ),
    "writes": Mode(
        product="parquet",
        fields=("key",),
        axes={"segments": Stated()},
        artifacts={"listing": "listing.parquet"},
        product_artifact="listing",
        product_channel="file",
    ),
    "silent": Mode(
        product="parquet",
        fields=("key",),
        axes={"segments": Stated()},
        artifacts={"listing": "listing.parquet"},
        product_artifact="listing",
        product_channel="file",
    ),
    "dies": Mode(
        product="parquet",
        fields=("key",),
        axes={"segments": Stated()},
        artifacts={"listing": "listing.parquet"},
        product_artifact="listing",
        product_channel="file",
    ),
    "symlinks": Mode(
        product="parquet",
        fields=("key",),
        axes={"segments": Stated()},
        artifacts={"listing": "listing.parquet"},
        product_artifact="listing",
        product_channel="file",
    ),
}


def build_command(request: CommandRequest) -> tuple[str, ...]:
    here = Path(__file__).parent
    if request.mode == "split":
        return (
            sys.executable,
            str(here / "split.py"),
            request.artifact_path,
            request.sink_dir,
            str(request.config["segments"]),
        )
    if request.mode == "prints":
        return (sys.executable, str(here / "prints.py"), request.artifact_path)
    if request.mode == "writes":
        return (
            sys.executable,
            str(here / "writes.py"),
            request.artifact_path,
            request.sink_dir + "/listing.parquet",
        )
    if request.mode == "silent":
        return (sys.executable, "-c", "pass")
    if request.mode == "dies":
        return (sys.executable, "-c", "raise SystemExit(9)")
    if request.mode == "symlinks":
        return (
            sys.executable,
            str(here / "symlinks.py"),
            request.artifact_path,
            request.sink_dir + "/listing.parquet",
        )
    return (sys.executable, str(here / "subject.py"), request.artifact_path, request.sink_dir)


def _cut_points(path: Path) -> None:
    if not path.read_text().strip():
        raise CommandAdapterError("hints file holds no cut point at all")


VALIDATE_ARTIFACT = {"split": _cut_points}
'''

ENV_NAMES = """\
import os
import sys
import threading

# Names only, never values: what an exec was handed is the claim under test, and
# printing the credential itself would be the leak.
print(sorted(n for n in os.environ if n.startswith("AWS_")), file=sys.stderr)
"""

INLINE_SUBJECT = (
    """\
import sys
import threading
from pathlib import Path

# The subject lists under whatever the setup exec published, and publishes into
# its own native sink -- which is not where the setup wrote.
hints = Path(sys.argv[1]).read_text()
Path(sys.argv[2], "listing.txt").write_text(hints)
print(hints, end="")
"""
    + ENV_NAMES
)

PRINTS_SUBJECT = """\
import sys
import threading
from pathlib import Path

# The nine subjects that only print: no output flag, diagnostics on stderr.
print(Path(sys.argv[1]).read_text(), end="")
print("listed", file=sys.stderr)
"""

WRITES_SUBJECT = """\
import sys
import threading
from pathlib import Path

# The two subjects with an output flag: the capsule points it at the declared
# path, and stdout is left free to be the log it claims to be.
Path(sys.argv[2]).write_text(Path(sys.argv[1]).read_text())
print("wrote the listing")
"""

SYMLINKS_SUBJECT = """\
import sys
import threading
from pathlib import Path

# Writes its declared product like any other file-channel subject, then also
# leaves a symlink beside it in native/ -- the shape a misbehaving (or hostile)
# subject can leave behind that `retained_files` refuses to publish.
product = Path(sys.argv[2])
product.write_text(Path(sys.argv[1]).read_text())
product.with_name("stray-link").symlink_to(product)
print("wrote the listing")
"""

INLINE_SPLIT = (
    """\
import sys
import threading
import time
from pathlib import Path

time.sleep(0.2)
keyspace = Path(sys.argv[1]).read_text()
Path(sys.argv[2], "hints.input").write_text(keyspace)
"""
    + ENV_NAMES
)


def inline_capsule(tmp_path: Path, split: str = INLINE_SPLIT) -> Path:
    """A capsule root whose `hinted` mode declares `split` as its inline setup."""
    adapter = tmp_path / "tools" / "s3-fast-list" / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "command.py").write_text(INLINE_CAPSULE, encoding="utf-8")
    (adapter / "subject.py").write_text(INLINE_SUBJECT, encoding="utf-8")
    (adapter / "split.py").write_text(split, encoding="utf-8")
    (adapter / "prints.py").write_text(PRINTS_SUBJECT, encoding="utf-8")
    (adapter / "writes.py").write_text(WRITES_SUBJECT, encoding="utf-8")
    (adapter / "symlinks.py").write_text(SYMLINKS_SUBJECT, encoding="utf-8")
    return tmp_path / "tools"


def run_inline_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    mode: str = "hinted",
    purpose: str = "measurement",
    split: str = INLINE_SPLIT,
    auth_role: str | None = None,
    uploaded: list[tuple[str, bytes]] | None = None,
) -> int:
    """Run one attempt of the fixture capsule against a staged `.ks`.

    ``row_count_for`` is stubbed only for the measurement: a preparation must not
    reach it at all, and this capsule ships no normalizer for it to reach.
    """
    metadata = image_metadata()
    tools = metadata["tools"]
    assert isinstance(tools, dict)
    selected = tools["s3-fast-list"]
    assert isinstance(selected, dict)
    metadata_path = tmp_path / "image-metadata.json"
    metadata_path.write_text(json.dumps(metadata))
    keyspace = b"a/\nb/\n"
    monkeypatch.setattr(gcs, "download_bytes", lambda _uri: keyspace)
    if mode != "split":
        monkeypatch.setattr(measure, "row_count_for", lambda *_args: (2, None))
    monkeypatch.setattr(
        gcs,
        "upload_file",
        lambda path, uri, **_kwargs: (uploaded if uploaded is not None else []).append(
            (uri, Path(path).read_bytes())
        ),
    )
    monkeypatch.setattr(gcs, "upload_tree", lambda *_args, **_kwargs: None)
    return measure.main(
        [
            "--tool",
            "s3-fast-list",
            *(() if auth_role is None else ("--auth-role", auth_role)),
            "--mode",
            mode,
            "--purpose",
            purpose,
            "--bucket",
            "bucket",
            "--region",
            "region",
            "--output",
            str(tmp_path / "attempt"),
            "--destination",
            "gs://results/job/",
            "--image",
            "registry/derived@sha256:" + "a" * 64,
            "--toolbox-manifest-sha256",
            str(metadata["toolbox_manifest_sha256"]),
            "--toolbox-recipe-sha256",
            str(metadata["toolbox_recipe_sha256"]),
            "--tool-recipe-sha256",
            str(selected["recipe_sha256"]),
            "--tool-build-inputs-sha256",
            str(selected["build_inputs_sha256"]),
            "--tool-version",
            str(selected["tool_version"]),
            "--tool-build-sha256",
            str(selected["tool_build_sha256"]),
            "--adapter-bundle-sha256",
            str(selected["adapter_bundle_sha256"]),
            "--harness-revision",
            str(metadata["harness_revision"]),
            "--subject-workdir",
            str(selected["subject_workdir"]),
            "--group-id",
            "g20260816-000000",
            "--job-name",
            "suite-s3-fast-list-9f300cc4d2b1-s1",
            "--case-id",
            "s3-fast-list.9f300cc4d2b1",
            "--attempt-id",
            "s3-fast-list.9f300cc4d2b1.s1",
            "--image-set-sha256",
            "1" * 64,
            "--machine-type",
            "machine",
            "--vcpus",
            "2",
            "--memory-gb",
            "4",
            "--container-memory-gb",
            "none",
            "--config",
            json.dumps({"mode": mode, "segments": 2}),
            "--retain-products",
            "true",
            "--input-artifact",
            "gs://results/prep/native/keyspace.ks",
            "--input-artifact-sha256",
            hashlib.sha256(keyspace).hexdigest(),
            "--adapter-root",
            str(inline_capsule(tmp_path, split)),
            "--image-metadata",
            str(metadata_path),
        ]
    )


def test_an_inline_setup_runs_untimed_before_the_subject_it_feeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole point of folding the split in: one attempt, two execs, one clock.

    The subject lists under what the setup published, the setup's own duration is
    recorded beside the measurement rather than inside it, and what it wrote is
    setup evidence rather than a listing the counter would read.
    """
    uploaded: list[tuple[str, bytes]] = []
    assert run_inline_worker(tmp_path, monkeypatch, uploaded=uploaded) == 0
    result = json.loads((tmp_path / "attempt/result.json").read_bytes())

    setup = result["setup"]
    hints = tmp_path / "attempt/inline/sink/hints.input"
    assert setup["mode"] == "split"
    assert setup["exit_code"] == 0
    assert setup["output"] == {"hints.input": hashlib.sha256(hints.read_bytes()).hexdigest()}
    assert setup["validated"] is True
    # The setup exec's argv carries the segment count the consumer stated, and
    # the subject's carries what the setup published.
    assert setup["command"][-1] == "2"
    assert result["argv"][2] == str(hints)
    # Untimed with respect to the measurement: the setup slept longer than the
    # subject ran, and the recorded timing is the subject's alone.
    assert setup["wall_s"] > result["wall_seconds"]
    # Setup evidence is not the subject's product: the native manifest is what
    # the counter reads, and the inline sink is not in it.
    assert result["native_manifest"] == {
        "listing.txt.gz": sha256_of(tmp_path / "attempt/native/listing.txt.gz"),
    }
    assert (tmp_path / "attempt/inline/stdout.log").exists()
    assert uploaded[-1][0].endswith("/result.json")


def test_the_setup_exec_is_bounded_well_inside_the_containers_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two phases, one provider deadline over the container: a setup exec given
    the subject's whole timeout could get the measurement hard-killed."""
    deadlines: list[int] = []
    run_tool = measure.run_tool

    def recording(
        argv: tuple[str, ...], attempt_dir: Path, timeout: int, *rest: Any, **kwargs: Any
    ) -> object:
        deadlines.append(timeout)
        return run_tool(argv, attempt_dir, timeout, *rest, **kwargs)

    monkeypatch.setattr(measure, "run_tool", recording)
    assert run_inline_worker(tmp_path, monkeypatch) == 0
    # The subject keeps `--timeout`, which this attempt leaves at its default.
    assert deadlines == [measure.SETUP_TIMEOUT_S, 3600]


def test_the_credential_reaches_the_subject_and_not_the_setup_exec(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A setup exec transforms staged bytes locally: it has nothing to sign with.

    Both execs print the names of the AWS variables they were handed — names, so
    that the check itself cannot be the leak.
    """
    monkeypatch.setenv(
        CREDENTIAL_ENV_VAR, "AWS_ACCESS_KEY_ID=fixture-key\nAWS_SECRET_ACCESS_KEY=fixture-secret\n"
    )
    assert run_inline_worker(tmp_path, monkeypatch, auth_role="public-read") == 0

    setup_env = (tmp_path / "attempt/inline/stderr.log").read_text()
    with gzip.open(tmp_path / "attempt/stderr.log.gz", "rt") as handle:
        subject_env = handle.read()
    assert "AWS_ACCESS_KEY_ID" in subject_env
    assert "AWS_ACCESS_KEY_ID" not in setup_env
    assert "AWS_SECRET_ACCESS_KEY" not in setup_env
    # What it does still get: the region, and the harness base it shares.
    assert "AWS_REGION" in setup_env


def test_a_preparation_is_not_asked_for_a_row_count_it_has_no_answer_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The canary's finding: a mode capped at `preparation` publishes cut points,
    not a listing, so its normalizer rightly refuses the mode — and counting it
    anyway turned a perfect preparation into a failed task."""
    assert run_inline_worker(tmp_path, monkeypatch, mode="split") == 0
    result = json.loads((tmp_path / "attempt/result.json").read_bytes())
    assert result["exit_code"] == 0
    assert result["row_count"] is None
    assert result["row_count_error"] is None
    # The artifact is still evidence, digested like any other native output.
    assert set(result["native_manifest"]) == {"hints.input"}


def test_an_inline_setup_that_fails_fails_the_whole_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A subject run on hints that were never made measures something else.

    The attempt still publishes: what the setup captured is the only account of
    why there is no measurement, and the worker's own rule is that captured
    output stays evidence. The subject's fields are null rather than absent, so
    a reader sees an attempt that ran nothing rather than a shape it must guess
    at.
    """
    uploaded: list[tuple[str, bytes]] = []
    failing = "import sys\n\nprint('no keyspace here', file=sys.stderr)\nsys.exit(3)\n"
    code = run_inline_worker(tmp_path, monkeypatch, split=failing, uploaded=uploaded)
    assert code == measure.EXIT_SETUP_FAILED
    assert uploaded[-1][0] == "gs://results/job/result.json"

    result = json.loads((tmp_path / "attempt/result.json").read_bytes())
    assert result["attempt_id"] == "s3-fast-list.9f300cc4d2b1.s1"
    assert result["exit_code"] == measure.EXIT_SETUP_FAILED
    assert result["execution"] is None
    assert result["timed_out"] is False
    assert (result["argv"], result["wall_seconds"], result["max_rss_kb"]) == (None, None, None)
    assert (result["row_count"], result["row_count_error"]) == (None, None)
    assert result["native_manifest"] == {}
    setup = result["setup"]
    assert (setup["mode"], setup["exit_code"], setup["validated"]) == ("split", 3, False)
    assert setup["output"] == {}
    assert isinstance(setup["wall_s"], float)
    assert (tmp_path / "attempt/inline/stderr.log").read_text() == "no keyspace here\n"


def test_an_inline_setup_publishing_more_than_one_file_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one-artifact contract a consumed preparation holds to: the harness has
    no way to choose between two, and choosing wrong runs the wrong measurement."""
    two_files = (
        "import sys\nfrom pathlib import Path\n\n"
        'Path(sys.argv[2], "hints.input").write_text("a/\\n")\n'
        'Path(sys.argv[2], "hints.extra").write_text("b/\\n")\n'
    )
    assert run_inline_worker(tmp_path, monkeypatch, split=two_files) == measure.EXIT_SETUP_FAILED


def test_an_inline_artifact_the_capsule_refuses_is_unusable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same claim as a preparation's, one location over: the bytes exist, digest
    cleanly, and mean nothing."""
    empty = (
        "import sys\nfrom pathlib import Path\n\n"
        'Path(sys.argv[2], "hints.input").write_text("\\n")\n'
    )
    assert run_inline_worker(tmp_path, monkeypatch, split=empty) == measure.EXIT_ARTIFACT_UNUSABLE


def test_a_product_lands_under_its_declared_name_whichever_channel_carries_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both classes of subject publish one file, named for what is in it.

    A subject that only prints has fd 1 landed in the declared path, so the
    attempt has no stdout log — those bytes *are* the product. A subject with an
    output flag has been pointed at the same path by its capsule, which leaves
    stdout free to be the log it always claimed to be. Neither publishes a
    131 MB listing as `stdout.log.gz`.
    """
    keyspace = "a/\nb/\n"

    (tmp_path / "prints").mkdir()
    (tmp_path / "writes").mkdir()
    assert run_inline_worker(tmp_path / "prints", monkeypatch, mode="prints") == 0
    printed = json.loads((tmp_path / "prints/attempt/result.json").read_bytes())
    # Text, so it lands compressed — and the block describes the file the sink
    # holds, under the name that says what it is.
    product = tmp_path / "prints/attempt/native/listing.txt.gz"
    assert gzip.decompress(product.read_bytes()).decode() == keyspace
    assert not (tmp_path / "prints/attempt/native/listing.txt").exists()
    assert printed["product"] == {
        "artifact": "listing",
        "name": "native/listing.txt.gz",
        "channel": "stdout",
        "size_bytes": product.stat().st_size,
        "sha256": sha256_of(product),
    }
    assert printed["stdout"] is None
    assert not (tmp_path / "prints/attempt/stdout.log.gz").exists()
    assert printed["native_manifest"] == {"listing.txt.gz": printed["product"]["sha256"]}
    timings = printed["postprocessing_seconds"]
    assert set(timings) == {
        "replay_evidence_finalize",
        "secret_scan",
        "row_count",
        "capture_finalize",
        "native_manifest",
        "pre_upload_total",
        "artifact_upload",
    }
    assert all(isinstance(value, float) and value >= 0 for value in timings.values())

    assert run_inline_worker(tmp_path / "writes", monkeypatch, mode="writes") == 0
    written = json.loads((tmp_path / "writes/attempt/result.json").read_bytes())
    # Parquet, so it is uploaded as the subject wrote it: gzip over columnar
    # data spends CPU to make the evidence bigger.
    assert (tmp_path / "writes/attempt/native/listing.parquet").read_text() == keyspace
    assert written["product"]["name"] == "native/listing.parquet"
    assert written["product"]["channel"] == "file"
    assert written["product"]["sha256"] == hashlib.sha256(keyspace.encode()).hexdigest()
    # Its stdout is a genuine log, and is captured as one.
    assert written["stdout"]["name"] == "stdout.log.gz"
    assert (tmp_path / "writes/attempt/stdout.log.gz").exists()


def test_a_symlink_left_in_native_refuses_cleanly_instead_of_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`native_manifest`/`artifacts_size_bytes` walk retained_files after the timed
    run, which raises ArtifactSafetyError on a symlink a subject left in native/.
    Uncaught, that is a traceback after the run with no result.json published at
    all; the worker must instead give the same classified refusal an unusable
    product gets, on EXIT_ARTIFACT_UNUSABLE, with nothing uploaded.

    The restored secret scan also walks native/ when products are retained and
    would refuse this same symlink first (a real, and separately tested,
    defense) -- disabled here to isolate the guard this test targets.
    """
    monkeypatch.setattr(measure, "scan_for_secrets", lambda _paths: None)
    code = run_inline_worker(tmp_path, monkeypatch, mode="symlinks")
    assert code == measure.EXIT_ARTIFACT_UNUSABLE
    assert "measure: retained output is not publishable" in capsys.readouterr().err
    # The marker-last contract: a refusal this late publishes nothing, rather
    # than a marker describing bytes nothing proved safe.
    assert not (tmp_path / "attempt/result.json").exists()


def test_a_symlink_left_in_native_is_refused_by_the_secret_scan_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With both guards live, the earlier secret scan is what a real run hits:
    it also walks native/ under retain-products, fails closed on the same
    unprovable symlink, and refuses before the run ever reaches
    `native_manifest`/`artifacts_size_bytes`."""
    code = run_inline_worker(tmp_path, monkeypatch, mode="symlinks")
    assert code == measure.EXIT_SECRET_DETECTED
    assert "measure: possible secret in" in capsys.readouterr().err
    assert not (tmp_path / "attempt/result.json").exists()


def test_a_preparation_publishes_no_measured_product_even_in_a_measuring_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A product is measured output, and a preparation has no consumer for one.

    The bootstrap listing a hinted-only plan mints runs `list` — a mode whose
    product is the listing — as a `preparation`. Publishing that product uploads
    a 131 MB parquet nothing reads, and asks for a row count on an attempt no
    comparison contains. What the chain wants is the artifact beside it, which
    `native_manifest` binds either way.
    """
    assert run_inline_worker(tmp_path, monkeypatch, mode="writes", purpose="preparation") == 0
    result = json.loads((tmp_path / "attempt/result.json").read_bytes())
    assert (result["product"], result["product_error"]) == (None, None)
    assert (result["row_count"], result["row_count_error"]) == (None, None)
    # The file itself is still published and still bound: it is the artifact.
    listing = tmp_path / "attempt/native/listing.parquet"
    assert result["native_manifest"] == {"listing.parquet": sha256_of(listing)}


def test_a_subject_that_died_before_writing_its_product_publishes_no_product_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed attempt is a failure, and must not be dressed up as bad evidence.

    s3-fast-list OOMs on the 20M-object bucket before `--output-parquet-file`
    ever opens. Describing that as a product with a null digest is what made
    `report` call the marker corrupt (`test_report.py`) and suppress the exit
    code, the wall clock and the RSS peak — hiding the one thing the row says.
    """
    # Zero from the worker: the subject's nonzero exit is a captured outcome.
    assert run_inline_worker(tmp_path, monkeypatch, mode="dies") == 0
    result = json.loads((tmp_path / "attempt/result.json").read_bytes())
    assert result["exit_code"] == 9
    assert result["product"] is None
    # Not a gap either: the gap is what a *clean* exit with nothing published is.
    assert result["product_error"] is None
    assert result["native_manifest"] == {}


def test_a_clean_subject_that_never_wrote_its_declared_product_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exit zero is not evidence. A mode says where its listing lands, and an
    attempt with nothing there has published no measurement however good its
    timing looks — so it settles unusable rather than counting as a run."""
    code = run_inline_worker(tmp_path, monkeypatch, mode="silent")
    assert code == measure.EXIT_ARTIFACT_UNUSABLE
    result = json.loads((tmp_path / "attempt/result.json").read_bytes())
    assert result["exit_code"] == 0
    assert result["product_error"] == "declared product listing.parquet was not written"
    assert result["row_count"] is None
