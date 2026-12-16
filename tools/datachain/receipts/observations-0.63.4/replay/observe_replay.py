"""Run both adapter modes against the pinned Go replay server, serving small fixtures.

Usage (from the repository root, inside its uv environment):

    python observe_replay.py IMAGE FIXTURES_DIR OUT_DIR

IMAGE is the locally built toolbox stage holding /opt/datachain. FIXTURES_DIR
holds the SeekParquet datasets `fixture-folders/`, `fixture-flat/` and
`fixture-flat-large/` that `swath-replay sort-fixture` made from
make_fixtures.py's captures.

The server is started with the argv and environment the harness renders for
this tool's first go-screen-addendum-datachain cell (`gcp_batch.render_batch_job`, with
the test suite's placeholder image set): the screen's allocation flags and its
FourCast deadlines, 85 / 35 / 37 ms. Two things differ, because this host is
not the screen's box: the fixture directory is a local SeekParquet dataset
mounted where the job stages one, and the CPU pinning is this host's (server
CPUs 2-3, 4 GiB; subject CPUs 0-1, as the screen's 2-vCPU subject sees two).
The server is restarted for each fixture; requests are counted per run from
the server's own /metrics, scraped before and after each run, as the worker
scrapes them.

While each subject runs, `docker top` is sampled every 0.2 s for its Python
processes, to see whether DataChain started child processes.

A last run on the folders fixture calls `dc.list_storage` with DataChain's
default `versions=True` (not an adapter mode) to record what the tool does
when it sends a request the server does not serve.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path("benchmark").resolve()))

import duckdb
from tests.test_campaign import SUITE, context, image_set

from benchmark import adapters, campaign, replay_runtime
from benchmark.drivers import gcp_batch
from benchmark.measure import subject_env
from benchmark.plan import Plan
from benchmark.runtime.contract import parse_line

ADAPTER = Path("tools/datachain/adapter")
TOOL = "datachain"
PLAN = Path(
    "benchmark/plans/campaigns/fourcast-replay/go-screen-addendum-datachain/noaa-nws-fourcastnetgfs-pds.yaml"
)
SERVER = "dc-obs-replay"
WORKDIR = "/opt/datachain"
SHAPES = ("worker_page", "pivot_probe", "structure_probe")
DEFAULT_VERSIONS_PROBE = (
    "import datachain as dc, sys\n"
    "rows = list(dc.list_storage(sys.argv[1], anon=True, client_config={\n"
    "    'region_name': 'us-east-1', 'endpoint_url': sys.argv[2],\n"
    "    'config_kwargs': {'s3': {'addressing_style': 'path'}}}))\n"
    "print(len(rows))\n"
)


def fixture_keys(fixture: Path) -> list[bytes]:
    with duckdb.connect() as connection:
        rows = connection.execute(
            "SELECT key FROM read_parquet(?)", [str(fixture / "data" / "*.parquet")]
        ).fetchall()
    return sorted(k.encode() if isinstance(k, str) else bytes(k) for (k,) in rows)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rendered_server(work: Path) -> tuple[dict[str, object], str, str, str]:
    plan = Plan.load(PLAN)
    case = plan.cases[0]
    images = image_set(work / "images")
    launch = context(plan, case, images)
    attempt = campaign.planned_attempt(case, launch)[2](1)[0]
    request = gcp_batch.render_batch_job(
        attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
    )
    runnables = request["taskGroups"][0]["taskSpec"]["runnables"]
    server = next(r for r in runnables if "serve" in r.get("container", {}).get("commands", []))
    return server, plan.bucket, plan.region, attempt.case_id


def meters(observation: object) -> list[dict[str, object]]:
    assert isinstance(observation, dict)
    metrics = observation["metrics"]
    assert isinstance(metrics, dict)
    found = metrics["meters"]
    assert isinstance(found, list)
    return found


def counts(observation: object) -> dict[str, float]:
    out: dict[str, float] = {}
    for meter in meters(observation):
        name, tags = meter["name"], meter.get("tags") or {}
        assert isinstance(tags, dict)
        if name == "swath.replay.request.latency":
            out[f"request.{tags['shape']}"] = float(meter["count"])
        elif name in ("swath.replay.http.requests", "swath.replay.http.errors"):
            out[str(name).removeprefix("swath.replay.")] = float(
                meter.get("value", meter.get("count", 0))
            )
        elif name == "swath.replay.protocol.http.requests":
            out[f"status.{tags['status_class']}"] = float(
                meter["count"] if "count" in meter else meter["value"]
            )
        elif name == "swath.replay.protocol.objects":
            out[f"objects.{tags['shape']}"] = float(
                meter["count"] if "count" in meter else meter["value"]
            )
    return out


def start_server(server: dict[str, object], fixture: Path) -> dict[str, object]:
    subprocess.run(["docker", "rm", "-f", SERVER], capture_output=True)
    container = server["container"]
    assert isinstance(container, dict)
    env = server["environment"]["variables"]  # type: ignore[index]
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            SERVER,
            "--network",
            "host",
            "--cpuset-cpus",
            "2-3",
            "--memory",
            "4g",
            "-v",
            f"{fixture}:{gcp_batch.REPLAY_FIXTURE_CONTAINER_DIR}:ro",
            *(arg for key, value in sorted(env.items()) for arg in ("-e", f"{key}={value}")),
            container["imageUri"],
            *container["commands"],
        ],
        check=True,
        capture_output=True,
    )
    return replay_runtime.wait_for_replay()


class ProcessSampler(threading.Thread):
    """Samples `docker top` for the subject container's Python processes."""

    def __init__(self, name: str) -> None:
        super().__init__(daemon=True)
        self.name_ = name
        self.stop = threading.Event()
        self.max_python = 0
        self.commands: set[str] = set()

    def run(self) -> None:
        while not self.stop.is_set():
            top = subprocess.run(
                ["docker", "top", self.name_, "-o", "pid,ppid,args"],
                capture_output=True,
                text=True,
            )
            if top.returncode == 0:
                lines = [line for line in top.stdout.splitlines()[1:] if "python" in line]
                self.max_python = max(self.max_python, len(lines))
                for line in lines:
                    self.commands.add(" ".join(line.split()[2:])[:120])
            time.sleep(0.2)


def subject(
    image: str, native: Path, env: dict[str, str], cpus: str, name: str, *args: str
) -> list[str]:
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--network",
        "host",
        "--cpuset-cpus",
        cpus,
        "--user",
        "10001:10001",
        "--workdir",
        WORKDIR,
        *(arg for key, value in sorted(env.items()) for arg in ("-e", f"{key}={value}")),
        "-v",
        f"{native}:/sink",
        image,
        *args,
    ]


def run_mode(
    run: str,
    mode: str,
    config: dict[str, str],
    cpus: str,
    image: str,
    bucket: str,
    region: str,
    out: Path,
    expected: list[bytes],
) -> dict[str, object]:
    attempt = out / run
    native = attempt / "native"
    native.mkdir(parents=True)
    os.chmod(native, 0o777)
    argv, capsule_env = adapters.compile_command(
        ADAPTER,
        TOOL,
        mode=mode,
        bucket=bucket,
        region=region,
        config=config,
        sink_dir="/sink",
        endpoint_url=gcp_batch.replay_contract.REPLAY_ENDPOINT_URL,
    )
    env = subject_env(region, capsule_env, {})
    manifest = adapters.mode_manifest(ADAPTER, TOOL, mode)
    product = native / manifest.product_file
    stdout_path = product if manifest.product_channel == "stdout" else attempt / "stdout.txt"
    evidence = replay_runtime.evidence()
    before = replay_runtime.scrape_metrics(evidence, "before")
    container = f"dc-obs-subject-{run}"
    sampler = ProcessSampler(container)
    started = time.monotonic()
    sampler.start()
    with open(stdout_path, "wb") as stdout, open(attempt / "stderr.txt", "wb") as stderr:
        done = subprocess.run(
            subject(image, native, env, cpus, container, *argv),
            stdout=stdout,
            stderr=stderr,
            check=False,
        )
    wall = time.monotonic() - started
    sampler.stop.set()
    sampler.join()
    after = replay_runtime.scrape_metrics(evidence, "after")
    first, last = counts(before), counts(after)
    delta = {key: last.get(key, 0) - first.get(key, 0) for key in sorted(set(first) | set(last))}
    dataset = product if manifest.product_channel == "dataset" else None
    normalized = attempt / "normalized.txt"
    adapters.normalize_to_path(
        ADAPTER,
        TOOL,
        mode,
        "",
        normalized,
        input_path=None if dataset else product,
        dataset=dataset,
    )
    keys = [parse_line(line).key for line in normalized.read_bytes().splitlines()]
    countable = product if manifest.product_channel == "stdout" else stdout_path
    count = adapters.count_rows(ADAPTER, TOOL, mode, "", countable, native)
    result = {
        "mode": mode,
        "config": config,
        "subject_cpus": cpus,
        "argv": list(argv),
        "capsule_env": capsule_env,
        "exit_code": done.returncode,
        "container_wall_s": round(wall, 3),
        "count_rows": count,
        "normalized_rows": len(keys),
        "key_set_equals_fixture": sorted(keys) == expected,
        "normalized_sha256": sha256(normalized),
        "server_count_deltas": delta,
        "python_processes_max": sampler.max_python,
        "python_commands_seen": sorted(sampler.commands),
        "sink_bytes": {
            p.relative_to(native).as_posix(): p.stat().st_size
            for p in sorted(native.rglob("*"))
            if p.is_file()
        },
        "scrape_errors": evidence["errors"],
    }
    normalized.unlink()  # its digest is kept; the fixture key list reproduces it
    # 25,000 rows each: the products are kept as sizes and digests only.
    result["sink_sha256"] = {
        p.relative_to(native).as_posix(): sha256(p)
        for p in sorted(native.rglob("*"))
        if p.is_file()
    }
    if manifest.product_channel == "stdout":
        product.unlink()
    else:
        # Written by the container's uid 10001: removed by that uid.
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--user",
                "10001:10001",
                "-v",
                f"{native}:/sink",
                "--entrypoint",
                "rm",
                image,
                "-rf",
                f"/sink/{manifest.product_file}",
            ],
            check=True,
        )
    print(run, done.returncode, count, delta, sampler.max_python, file=sys.stderr)
    return result


def default_versions_probe(image: str, bucket: str, region: str, out: Path) -> dict[str, object]:
    attempt = out / "default-versions-probe"
    native = attempt / "native"
    native.mkdir(parents=True)
    os.chmod(native, 0o777)
    env = subject_env(
        region,
        {"DATACHAIN_DIR": "/sink/datachain", "DATACHAIN_NO_ANALYTICS": "1"},
        {},
    )
    evidence = replay_runtime.evidence()
    before = counts(replay_runtime.scrape_metrics(evidence, "before"))
    argv = (
        "/opt/datachain-venv/bin/python",
        "-I",
        "-c",
        DEFAULT_VERSIONS_PROBE,
        f"s3://{bucket}/",
        gcp_batch.replay_contract.REPLAY_ENDPOINT_URL,
    )
    done = subprocess.run(
        subject(image, native, env, "0-1", "dc-obs-subject-probe", *argv),
        capture_output=True,
        text=True,
        check=False,
    )
    after = counts(replay_runtime.scrape_metrics(evidence, "after"))
    (attempt / "stderr.txt").write_text(done.stderr)
    tail = [line for line in done.stderr.splitlines() if line.strip()][-4:]
    return {
        "argv": [*argv[:3], "<DEFAULT_VERSIONS_PROBE>", *argv[4:]],
        "program": DEFAULT_VERSIONS_PROBE,
        "exit_code": done.returncode,
        "stdout": done.stdout,
        "stderr_tail": tail,
        "server_count_deltas": {
            key: after.get(key, 0) - before.get(key, 0) for key in sorted(set(before) | set(after))
        },
    }


def main(image: str, fixtures_dir: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    server, bucket, region, case_id = rendered_server(out / "render")
    container = server["container"]
    assert isinstance(container, dict)
    summary: dict[str, object] = {
        "image": image,
        "image_id": subprocess.run(
            ["docker", "image", "inspect", image, "--format", "{{.Id}}"],
            capture_output=True,
            check=True,
            text=True,
        ).stdout.strip(),
        "rendered_for_case": case_id,
        "server_image": container["imageUri"],
        "server_commands": container["commands"],
        "server_environment": server["environment"]["variables"],  # type: ignore[index]
        "server_rendered_options": container.get("options"),
        "server_local_options": (
            "--network host --cpuset-cpus 2-3 --memory 4g, fixture mounted read-only"
        ),
        "fixtures": {},
        "runs": {},
    }
    runs: dict[str, object] = {}
    plans = {
        "folders": (
            ("list-storage-tsv", "list-storage-tsv", {"range_listing": "on"}, "0-1"),
            ("list-storage-tsv-range-off", "list-storage-tsv", {"range_listing": "off"}, "0-1"),
            ("read-storage-snapshot", "read-storage-snapshot", {"range_listing": "on"}, "0-1"),
            (
                "read-storage-snapshot-range-off",
                "read-storage-snapshot",
                {"range_listing": "off"},
                "0-1",
            ),
            ("list-storage-tsv-one-cpu", "list-storage-tsv", {"range_listing": "on"}, "0"),
        ),
        "flat": (
            ("list-storage-tsv", "list-storage-tsv", {"range_listing": "on"}, "0-1"),
            ("list-storage-tsv-range-off", "list-storage-tsv", {"range_listing": "off"}, "0-1"),
            ("read-storage-snapshot", "read-storage-snapshot", {"range_listing": "on"}, "0-1"),
        ),
        "flat-large": (
            ("list-storage-tsv", "list-storage-tsv", {"range_listing": "on"}, "0-1"),
            ("list-storage-tsv-range-off", "list-storage-tsv", {"range_listing": "off"}, "0-1"),
            ("read-storage-snapshot", "read-storage-snapshot", {"range_listing": "on"}, "0-1"),
        ),
    }
    fixtures: dict[str, object] = {}
    for fixture_name, cells in plans.items():
        fixture = Path(fixtures_dir).resolve() / f"fixture-{fixture_name}"
        manifest = json.loads((fixture / "manifest.json").read_text())
        expected = fixture_keys(fixture)
        fixtures[fixture_name] = {
            "manifest_sha256": sha256(fixture / "manifest.json"),
            "parts": manifest.get("parts"),
            "keys": len(expected),
        }
        readiness = start_server(server, fixture)
        fixtures[fixture_name]["readiness"] = readiness  # type: ignore[index]
        try:
            for run, mode, config, cpus in cells:
                runs[f"{fixture_name}/{run}"] = run_mode(
                    f"{fixture_name}-{run}",
                    mode,
                    config,
                    cpus,
                    image,
                    bucket,
                    region,
                    out / fixture_name,
                    expected,
                )
            if fixture_name == "folders":
                runs["folders/default-versions-probe"] = default_versions_probe(
                    image, bucket, region, out / fixture_name
                )
        finally:
            logs = subprocess.run(["docker", "logs", SERVER], capture_output=True, text=True)
            (out / f"server-{fixture_name}.txt").write_text(logs.stdout + logs.stderr)
            subprocess.run(["docker", "rm", "-f", SERVER], capture_output=True)
    summary["fixtures"] = fixtures
    summary["runs"] = runs
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:4]))
