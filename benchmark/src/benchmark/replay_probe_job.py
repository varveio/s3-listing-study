"""Run the replay probe on the harness: one plan case's job, with the probe as its subject.

The probe is not a lister, so it is not a capsule. Registering it as one would
put it in ``TOOLBOX_TOOLS`` (every plan must then run or exclude it, and every
roster and export would carry it) and would demand a listing mode with a
product, a normaliser and a row count it does not have. Instead a probe job is
**one replay case's own rendered Batch job with its subject runnable
replaced**:

- ``render`` resolves a replay plan, takes one unsigned case, renders that
  case's job exactly as ``campaign.py submit --dry-run`` does (same fixture
  staging, the same server runnable, argv and environment, the same cpusets and
  machine), and swaps only the subject container's command for
  ``python3 -m benchmark.replay_probe_job run``, in the same toolbox image, on
  the same subject cpuset. It prints the request; it submits nothing and
  journals nothing, because a probe job is instrument qualification rather
  than a case.
- ``run`` is that subject inside the toolbox. It drives the replay evidence
  exactly as the measurement worker does for a subject (readiness, the plan's
  declared warm-up, the ``before`` scrape, the 10-second interval and cpuset
  sampler, the ``after`` scrape), runs ``/usr/local/bin/replay-probe`` between
  them, reads the server-side grade and the client-side acceptance table over
  that one interval, and publishes the probe's files and a ``result.json``
  create-only, marker last.

Nothing here enters a case identity, a ledger row or a release.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmark import replay, replay_probe, replay_runtime

PROBE_BINARY = "/usr/local/bin/replay-probe"
RESULT_SCHEMA = "s3-listing-study/replay-probe-job/1"
WORKER_MODULE = "benchmark.replay_probe_job"
# Room inside the case's timeout for the probe's drain, scrapes and output.
PROBE_SLACK_S = 60


class ProbeJobError(ValueError):
    """A probe job that cannot be rendered or run as asked."""


# ---------------------------------------------------------------------------
# Controller side


def probe_arguments(
    *, phases: str, concurrency: int, serial_s: float, warmup_s: float, duration_s: float, mix: str
) -> list[str]:
    """The probe's own flags, apart from what the worker supplies (endpoint, plan, output)."""
    return [
        "-phases",
        phases,
        "-concurrency",
        str(concurrency),
        "-serial",
        f"{serial_s}s",
        "-warmup",
        f"{warmup_s}s",
        "-duration",
        f"{duration_s}s",
        "-mix",
        mix,
    ]


def probe_seconds(*, phases: str, serial_s: float, warmup_s: float, duration_s: float) -> float:
    """The probe's planned run time, excluding the drain of each stage."""
    return len(phases.split(",")) * (serial_s + warmup_s + duration_s)


def swap_subject(
    request: Mapping[str, Any],
    *,
    image_uri: str,
    worker_arguments: Sequence[str],
) -> dict[str, Any]:
    """The case's rendered request with its subject runnable running the probe worker instead.

    Exactly one runnable runs the toolbox worker (``--tool`` first in its
    commands); it keeps its image, cpuset, memory ceiling, volume and limits.
    Every other runnable, the task's resources, run duration and allocation
    policy are the case's own, so the server is launched as it is for a case.
    """
    document: dict[str, Any] = json.loads(json.dumps(request))
    runnables = document["taskGroups"][0]["taskSpec"]["runnables"]
    subjects = [
        runnable
        for runnable in runnables
        if runnable.get("container", {}).get("imageUri") == image_uri
        and runnable["container"].get("commands", [None])[0] == "--tool"
    ]
    if len(subjects) != 1:
        raise ProbeJobError(f"expected one subject runnable, found {len(subjects)}")
    subject = subjects[0]
    if "environment" in subject:
        raise ProbeJobError("the case's subject carries a credential; pick an unsigned case")
    container = subject["container"]
    container["commands"] = ["-m", WORKER_MODULE, "run", *worker_arguments]
    container["options"] = f"{container['options']} --entrypoint /usr/bin/python3"
    document["labels"] = {**document["labels"], "role": "replay-probe"}
    return document


def render(args: argparse.Namespace) -> dict[str, Any]:
    from benchmark import campaign
    from benchmark.drivers.gcp_batch import SUBJECT_OUTPUT_CONTAINER_DIR, _options
    from benchmark.ledger import validate_suite

    plan = campaign.load_campaign_plan(Path(args.plan))
    cases = campaign.selected_cases(plan.cases, [args.case])
    if len(cases) != 1:
        raise ProbeJobError(f"--case {args.case} selects {len(cases)} cases")
    case = cases[0]
    if case.replay is None or not case.replay.backend.is_go:
        raise ProbeJobError("a probe job needs a Go replay case")
    if case.auth_role is not None:
        raise ProbeJobError("the probe lists unsigned; pick a case with no auth role")
    planned = probe_seconds(
        phases=args.phases,
        serial_s=args.serial_s,
        warmup_s=args.warmup_s,
        duration_s=args.duration_s,
    )
    if planned + PROBE_SLACK_S > case.timeout_s:
        raise ProbeJobError(
            f"the probe plans {planned:.0f} s, which with {PROBE_SLACK_S} s of slack does not "
            f"fit the case's {case.timeout_s} s timeout"
        )
    options = _options(args)
    image_set = campaign.load_image_set(args.image_set, {case.tool})
    context = campaign.LaunchContext.for_tool(
        case.tool,
        suite=validate_suite(args.suite),
        group_id="replay-probe",
        plan=plan,
        image_set=image_set,
        results_bucket=args.results_bucket,
        options=options,
    )
    _case_id, _inputs, build = campaign.planned_attempt(case, context)
    attempt, request = build(1)
    assert attempt.replay is not None
    worker_arguments = [
        "--replay-config",
        attempt.replay,
        "--bucket",
        plan.bucket,
        "--vcpus",
        str(case.resources.vcpus),
        "--machine-type",
        case.resources.machine_type,
        "--image",
        attempt.image_uri,
        "--plan-uri",
        args.probe_plan_uri,
        "--plan-sha256",
        args.probe_plan_sha256,
        "--timeout",
        str(case.timeout_s),
        "--output",
        f"{SUBJECT_OUTPUT_CONTAINER_DIR}/probe",
        "--destination",
        args.destination,
        "--",
        *probe_arguments(
            phases=args.phases,
            concurrency=args.concurrency,
            serial_s=args.serial_s,
            warmup_s=args.warmup_s,
            duration_s=args.duration_s,
            mix=args.mix,
        ),
    ]
    return swap_subject(
        json.loads(request), image_uri=attempt.image_uri, worker_arguments=worker_arguments
    )


# ---------------------------------------------------------------------------
# Worker side


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _stage_plan(uri: str, expected_sha256: str, into: Path) -> Path:
    """The probe plan, staged and checked: a ``gs://`` object as the worker stages
    any artifact, or an absolute local path for a run outside Batch."""
    from benchmark import measure

    if uri.startswith("gs://"):
        return measure.stage_artifact(uri, expected_sha256, into)
    source = Path(uri)
    if not source.is_absolute():
        raise ProbeJobError("a local probe plan must be an absolute path")
    if _sha256(source) != expected_sha256:
        raise ProbeJobError(f"probe plan {uri} does not digest to {expected_sha256}")
    return source


def run(args: argparse.Namespace) -> int:
    from benchmark import measure

    config = replay.parse_document(args.replay_config)
    binary = Path(args.probe_binary)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    # measure.upload publishes run reports from native/; the probe has none.
    (output / "native").mkdir()
    started_at = datetime.now(UTC).isoformat()
    evidence = replay_runtime.evidence()
    result: dict[str, Any] = {
        "schema": RESULT_SCHEMA,
        "started_at": started_at,
        "machine_type": args.machine_type,
        "vcpus": args.vcpus,
        "toolbox_image": args.image,
        "probe_binary_sha256": _sha256(binary),
        "plan_uri": args.plan_uri,
        "plan_sha256": args.plan_sha256,
        "replay": config.as_dict(),
        "replay_evidence": evidence,
    }
    probe_exit: int | None = None
    timed_out = False
    argv: list[str] = []
    try:
        plan_path = _stage_plan(args.plan_uri, args.plan_sha256, output.parent / "plan")
        readiness = replay_runtime.wait_for_replay()
        evidence["readiness"] = readiness
        if readiness.get("state") == "ready":
            if config.backend.warmup is not None:
                evidence["warmup"] = replay_runtime.warm_up(config, args.bucket)
            evidence["before"] = replay_runtime.scrape_metrics(evidence, "before")
            stop = threading.Event()
            sampler = threading.Thread(
                target=replay_runtime.sample_metrics,
                args=(evidence, stop, config, args.vcpus, None),
                daemon=True,
            )
            sampler.start()
            argv = [
                str(binary),
                "-endpoint",
                replay.REPLAY_ENDPOINT_URL,
                "-bucket",
                args.bucket,
                "-plan",
                str(plan_path),
                "-plan-sha256",
                args.plan_sha256,
                "-out",
                str(output / "probe"),
                "-metrics-url",
                f"{replay.REPLAY_METRICS_URL}/metrics",
                *args.probe_arguments,
            ]
            began = time.monotonic()
            with (output / "probe.stderr").open("wb") as stderr:
                try:
                    probe_exit = subprocess.run(
                        argv, stdout=stderr, stderr=stderr, timeout=args.timeout, check=False
                    ).returncode
                except subprocess.TimeoutExpired:
                    timed_out = True
            result["probe_wall_seconds"] = round(time.monotonic() - began, 3)
            stop.set()
            sampler.join(replay_runtime.REPLAY_HTTP_TIMEOUT_S + 1.0)
            evidence["after"] = replay_runtime.scrape_metrics(evidence, "after")
    except Exception as exc:  # the marker still says what happened
        result["error"] = f"{type(exc).__name__}: {exc}"
    result["probe_argv"] = argv
    result["probe_exit_code"] = probe_exit
    result["timed_out"] = timed_out
    result["probe_max_rss_kb"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    result["replay_refusals"] = list(
        replay.replay_refusals(config, evidence, purpose="diagnostic", bucket=args.bucket)
    )
    result["server_grade"] = replay.replay_timing_assessment(config, evidence, bucket=args.bucket)
    summary_path = output / "probe" / "summary.json"
    if probe_exit == 0 and summary_path.is_file():
        result["acceptance"] = replay_probe.acceptance(
            json.loads(summary_path.read_text()),
            replay_probe.served_deadlines_ms(config),
            cpu_allocation=config.allocation.subject_vcpus,
        )
    result["finished_at"] = datetime.now(UTC).isoformat()
    (output / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    if not measure.upload(output, args.destination):
        return 1
    return 0 if probe_exit == 0 and "error" not in result else 1


# ---------------------------------------------------------------------------
# Command line


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=f"python -m {WORKER_MODULE}")
    commands = parser.add_subparsers(dest="command", required=True)

    rendering = commands.add_parser("render", help="print a probe job's Batch request")
    rendering.add_argument("--plan", required=True, help="a Go replay plan")
    rendering.add_argument("--case", required=True, metavar="TOOL:LABEL")
    rendering.add_argument("--suite", required=True)
    rendering.add_argument("--image-set", required=True)
    rendering.add_argument("--probe-plan-uri", required=True)
    rendering.add_argument("--probe-plan-sha256", required=True)
    rendering.add_argument("--destination", required=True, help="gs:// prefix for the evidence")
    rendering.add_argument("--project", required=True)
    rendering.add_argument("--location", required=True)
    rendering.add_argument("--results-bucket", required=True)
    rendering.add_argument("--anonymous-worker-sa", required=True)
    rendering.add_argument("--authenticated-worker-sa")
    rendering.add_argument("--secret-resource")
    rendering.add_argument("--network")
    rendering.add_argument("--subnetwork")
    rendering.add_argument("--zone")
    rendering.add_argument("--provisioning", choices=("SPOT", "STANDARD"), default="SPOT")
    rendering.add_argument("--boot-disk-gb", type=int, default=100)
    rendering.add_argument("--phases", default="worker_page,pivot_probe,structure_probe,mixed")
    rendering.add_argument("--concurrency", type=int, required=True)
    rendering.add_argument("--serial-s", type=float, default=10.0)
    rendering.add_argument("--warmup-s", type=float, default=5.0)
    rendering.add_argument("--duration-s", type=float, default=30.0)
    rendering.add_argument("--mix", default="worker_page=8,pivot_probe=1,structure_probe=1")

    running = commands.add_parser("run", help="the probe job's subject, inside the toolbox")
    running.add_argument("--replay-config", required=True)
    running.add_argument("--bucket", required=True)
    running.add_argument("--vcpus", type=int, required=True)
    running.add_argument("--machine-type", required=True)
    running.add_argument("--image", required=True)
    running.add_argument("--plan-uri", required=True)
    running.add_argument("--plan-sha256", required=True)
    running.add_argument("--timeout", type=float, required=True)
    running.add_argument("--output", required=True)
    running.add_argument("--destination", required=True)
    running.add_argument("--probe-binary", default=PROBE_BINARY, help=argparse.SUPPRESS)
    running.add_argument("probe_arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == "run" and args.probe_arguments[:1] == ["--"]:
        args.probe_arguments = args.probe_arguments[1:]
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "run":
        return run(args)
    from benchmark.ledger import CampaignError

    try:
        print(json.dumps(render(args), indent=2))
    except (ProbeJobError, CampaignError, replay.ReplayError, OSError) as exc:
        print(f"replay_probe_job: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
