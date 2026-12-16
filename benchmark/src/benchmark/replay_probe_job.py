"""Run the replay probe on the harness: one plan case's job, with the probe as its subject.

The probe is not a lister, so it is not a capsule. Registering it as one would
put it in ``TOOLBOX_TOOLS`` (every plan must then run or exclude it, and every
roster and export would carry it) and would demand a listing mode with a
product, a normaliser and a row count it does not have. It is not in the
toolbox either: a toolbox recipe change moves ``platform_sha256`` and with it
every case identity. Instead:

- **The probe image** (``benchmark/probe/Dockerfile``) is the pinned toolbox,
  by digest and unchanged, plus the probe binary built with a pinned Go
  toolchain. ``build-image`` builds it from a clean checkout and labels it with
  the toolbox digest, the probe sources' digest and the harness revision; it
  writes no document. ``image-doc`` inspects a pushed image's labels and
  writes the small document a probe job is rendered from.
- ``render`` resolves a replay plan, takes one unsigned case, renders that
  case's job exactly as ``campaign.py submit --dry-run`` does (fixture
  staging, the server runnable, its argv and environment, the cpusets, the
  machine), and replaces only the subject runnable's image (the probe image)
  and command. It checks that the image document names the case's toolbox
  and revision, and that the probe plan belongs to the case's fixture and
  deadlines and fits its timeout; it prints the request and submits nothing.
  It trusts the image document, which the repository's ``image-doc``
  writes from the labels ``build-image`` set, and does not inspect the
  registry: a forged document is outside
  the probe's trust boundary (``docs/instrument.md``). The worker's check of
  the toolbox metadata embedded in the image it runs in is the guard against
  a mismatched build.
- ``run`` is that subject. It drives the replay evidence as the measurement
  worker does for a subject (readiness, the declared warm-up, the ``before``
  scrape, the interval and cpuset sampler, the ``after`` scrape) around the
  probe, refuses a plan for another fixture before any load, and publishes the
  probe's files and a ``probe-record.json`` marker last, create-only. The
  record is written for every outcome, failed and refused runs included, and
  says what it is: an instrument-qualification probe record, never a
  measurement row.

Nothing here enters a case identity, a ledger row or a release.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import resource
import shutil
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
IMAGE_SCHEMA = "s3-listing-study/replay-probe-image/1"
RECORD_SCHEMA = "s3-listing-study/replay-probe-record/1"
RECORD_NAME = "probe-record.json"
# The probe image's build inputs: the recipe, its ignore file, and the sources
# the recipe copies. Tests and their testdata stay out of the image.
PROBE_INPUTS = ("Dockerfile", ".dockerignore", "go.mod", "main.go", "plan.go")
LABEL = "io.varve.s3-listing-study.replay-probe"
# Room inside the case's timeout for drains, boundaries and publication.
PROBE_SLACK_S = 60
PER_STAGE_SLACK_S = 5


_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
IMAGE_METADATA = "/opt/benchmark/image-metadata.json"


class ProbeJobError(ValueError):
    """A probe job or image that cannot be built, rendered or run as asked."""


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


# ---------------------------------------------------------------------------
# The probe image


def probe_root() -> Path:
    return Path(__file__).resolve().parents[2] / "probe"


def probe_sources_sha256(root: Path) -> str:
    """One digest over the probe image's build inputs, by path, length and bytes."""
    digest = hashlib.sha256(b"s3-listing-study-replay-probe-image-v1\0")
    for name in PROBE_INPUTS:
        payload = (root / name).read_bytes()
        digest.update(name.encode() + b"\0" + len(payload).to_bytes(8, "big") + payload)
    return digest.hexdigest()


def _pinned(uri: str, what: str) -> str:
    if replay._PINNED_IMAGE_RE.fullmatch(uri) is None:
        raise ProbeJobError(f"{what} must be pinned by @sha256 digest: {uri!r}")
    return uri


def build_image(args: argparse.Namespace) -> int:
    from benchmark import build_image as toolbox

    root = probe_root()
    repo = root.parents[1]
    toolbox.assert_clean_revision(repo, args.harness_revision)
    base = _pinned(args.toolbox_image, "--toolbox-image")
    # The worker inside is the toolbox's, so the probe is built at the
    # toolbox's own revision: one revision names both.
    toolbox_revision = subprocess.run(
        [
            "docker",
            "image",
            "inspect",
            "--format",
            '{{index .Config.Labels "io.varve.s3-listing-study.harness-revision"}}',
            base,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if toolbox_revision != args.harness_revision:
        raise ProbeJobError(
            f"the toolbox was built at {toolbox_revision!r}, this checkout is "
            f"{args.harness_revision}; build the probe at the toolbox's revision"
        )
    labels = {
        f"{LABEL}.toolbox-image": base,
        f"{LABEL}.sources-sha256": probe_sources_sha256(root),
        f"{LABEL}.harness-revision": args.harness_revision,
    }
    command = [
        "docker",
        "build",
        "--platform=linux/amd64",
        "--build-arg",
        f"TOOLBOX_IMAGE={base}",
        *(item for key, value in labels.items() for item in ("--label", f"{key}={value}")),
        "--tag",
        args.tag,
        str(root),
    ]
    return subprocess.run(command, check=False).returncode


def image_document(image_uri: str) -> dict[str, str]:
    """The document a probe job is rendered from, read off the image's own labels."""
    _pinned(image_uri, "--image-uri")
    inspected = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{json .Config.Labels}}", image_uri],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    labels: dict[str, str] = json.loads(inspected) or {}
    sources = labels.get(f"{LABEL}.sources-sha256")
    if sources != probe_sources_sha256(probe_root()):
        raise ProbeJobError(f"{image_uri} was built from other probe sources ({sources})")
    return {
        "schema": IMAGE_SCHEMA,
        "image_uri": image_uri,
        "toolbox_image_uri": _pinned(labels.get(f"{LABEL}.toolbox-image", ""), "toolbox label"),
        "sources_sha256": sources,
        "harness_revision": labels.get(f"{LABEL}.harness-revision", ""),
    }


def load_image_document(path: Path) -> dict[str, str]:
    document: dict[str, str] = json.loads(path.read_text())
    if (
        set(document)
        != {
            "schema",
            "image_uri",
            "toolbox_image_uri",
            "sources_sha256",
            "harness_revision",
        }
        or document["schema"] != IMAGE_SCHEMA
    ):
        raise ProbeJobError(f"{path} is not a {IMAGE_SCHEMA} document")
    _pinned(document["image_uri"], "image_uri")
    _pinned(document["toolbox_image_uri"], "toolbox_image_uri")
    if document["image_uri"].rpartition("@")[2] == document["toolbox_image_uri"].rpartition("@")[2]:
        raise ProbeJobError(f"{path} names the toolbox itself as the probe image")
    if (
        _HEX40.fullmatch(document["harness_revision"]) is None
        or _HEX64.fullmatch(document["sources_sha256"]) is None
    ):
        raise ProbeJobError(f"{path} has a malformed revision or sources digest")
    return document


# ---------------------------------------------------------------------------
# Controller side


def swap_subject(
    request: Mapping[str, Any],
    *,
    toolbox_image_uri: str,
    probe_image_uri: str,
    worker_arguments: Sequence[str],
) -> dict[str, Any]:
    """The case's rendered request with its subject runnable running the probe instead.

    Exactly one runnable runs the toolbox worker (``--tool`` first in its
    commands); it keeps its cpuset, memory ceiling, volumes and limits and takes
    the probe image, whose entrypoint is the probe worker. Every other
    runnable, the task's resources, run duration and allocation policy are the
    case's own, so the server is launched as it is for a case.
    """
    document: dict[str, Any] = json.loads(json.dumps(request))
    runnables = document["taskGroups"][0]["taskSpec"]["runnables"]
    subjects = [
        runnable
        for runnable in runnables
        if runnable.get("container", {}).get("imageUri") == toolbox_image_uri
        and runnable["container"].get("commands", [None])[0] == "--tool"
    ]
    if len(subjects) != 1:
        raise ProbeJobError(f"expected one subject runnable, found {len(subjects)}")
    subject = subjects[0]
    if "environment" in subject:
        raise ProbeJobError("the case's subject carries a credential; pick an unsigned case")
    subject["container"]["imageUri"] = probe_image_uri
    subject["container"]["commands"] = ["run", *worker_arguments]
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
    probe_plan = Path(args.probe_plan).read_bytes()
    header = replay_probe.plan_header(probe_plan)
    replay_probe.check_plan_binding(header, case.replay)
    stages = len(header["design"]["phases"]) * len(header["design"]["loads"])
    planned = replay_probe.planned_seconds(header["design"]) + stages * PER_STAGE_SLACK_S
    if planned + PROBE_SLACK_S > case.timeout_s:
        raise ProbeJobError(
            f"the probe plans {planned:.0f} s, which with {PROBE_SLACK_S} s of slack does not "
            f"fit the case's {case.timeout_s} s timeout"
        )
    image_set = campaign.load_image_set(args.image_set, {case.tool})
    probe_image = load_image_document(Path(args.probe_image))
    if probe_image["toolbox_image_uri"] != image_set.image_uri:
        raise ProbeJobError(
            f"the probe image derives from {probe_image['toolbox_image_uri']}, "
            f"the case runs on {image_set.image_uri}"
        )
    if probe_image["harness_revision"] != image_set.harness_revision:
        raise ProbeJobError(
            f"the probe image was built at {probe_image['harness_revision']}, "
            f"the toolbox at {image_set.harness_revision}"
        )
    context = campaign.LaunchContext.for_tool(
        case.tool,
        suite=validate_suite(args.suite),
        group_id="replay-probe",
        plan=plan,
        image_set=image_set,
        results_bucket=args.results_bucket,
        options=_options(args),
    )
    _case_id, _inputs, build = campaign.planned_attempt(case, context)
    attempt, request = build(1)
    assert attempt.replay is not None
    worker_arguments = [
        *("--replay-config", attempt.replay),
        *("--bucket", plan.bucket),
        *("--vcpus", str(case.resources.vcpus)),
        *("--machine-type", case.resources.machine_type),
        *("--image", probe_image["image_uri"]),
        *("--expect-harness-revision", image_set.harness_revision),
        *("--expect-toolbox-manifest-sha256", image_set.toolbox_manifest_sha256),
        *("--case", args.case),
        *("--plan-uri", args.probe_plan_uri),
        *("--plan-sha256", hashlib.sha256(probe_plan).hexdigest()),
        *("--timeout", str(case.timeout_s)),
        *("--output", f"{SUBJECT_OUTPUT_CONTAINER_DIR}/probe"),
        *("--destination", args.destination),
    ]
    return swap_subject(
        json.loads(request),
        toolbox_image_uri=attempt.image_uri,
        probe_image_uri=probe_image["image_uri"],
        worker_arguments=worker_arguments,
    )


# ---------------------------------------------------------------------------
# Worker side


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


def probe_environment() -> dict[str, str]:
    """The probe's environment: the harness's subject baseline, nothing ambient.

    Go reads GOMAXPROCS, GOGC and GOMEMLIMIT from the environment; none is set,
    so the runtime takes its defaults (GOMAXPROCS from the container's
    cpuset), and the summary records what it saw.
    """
    from benchmark import measure

    return {**measure.SUBJECT_ENV, "TZ": "UTC"}


def publish(output: Path, destination: str) -> None:
    """Every file under ``output`` but the record, create-only, then the record last."""
    from benchmark import gcs

    files = sorted(p for p in output.rglob("*") if p.is_file() and p.name != RECORD_NAME)
    if destination.startswith("gs://"):
        base = destination.rstrip("/")
        for path in files:
            gcs.upload_file(path, f"{base}/{path.relative_to(output).as_posix()}", create_only=True)
        gcs.upload_file(output / RECORD_NAME, f"{base}/{RECORD_NAME}", create_only=True)
        return
    target = Path(destination)
    if not target.is_absolute():
        raise ProbeJobError("a local destination must be an absolute path")
    target.mkdir(parents=True, exist_ok=False)
    for path in files:
        (target / path.relative_to(output)).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target / path.relative_to(output))
    shutil.copy2(output / RECORD_NAME, target / f".{RECORD_NAME}.pending")
    (target / f".{RECORD_NAME}.pending").replace(target / RECORD_NAME)


def check_image(metadata_path: Path, harness_revision: str, manifest_sha256: str) -> None:
    """Refuse to run unless this image carries the toolbox the request was rendered for."""
    try:
        metadata = json.loads(metadata_path.read_text())
    except (OSError, ValueError) as exc:
        raise ProbeJobError(f"the image's toolbox metadata is unreadable: {exc}") from None
    if not isinstance(metadata, dict):
        raise ProbeJobError("the image's toolbox metadata is not an object")
    found = (metadata.get("harness_revision"), metadata.get("toolbox_manifest_sha256"))
    if found != (harness_revision, manifest_sha256):
        raise ProbeJobError(
            f"this image carries toolbox {found}, the request expects "
            f"{(harness_revision, manifest_sha256)}"
        )


def run(args: argparse.Namespace) -> int:
    """Refuse, fail or complete, and in every case write and publish the record."""
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    evidence = replay_runtime.evidence()
    record: dict[str, Any] = {
        "schema": RECORD_SCHEMA,
        "record_type": "replay-probe",
        "measurement": False,
        "about": "instrument qualification evidence for the replay server; not a measurement "
        "of any listing tool, and outside every ledger, report and release",
        "outcome": "failed",
        "reasons": [],
        "started_at": datetime.now(UTC).isoformat(),
        "case": args.case,
        "machine_type": args.machine_type,
        "vcpus": args.vcpus,
        "probe_image": args.image,
        "probe_binary_sha256": _sha256(Path(args.probe_binary)),
        "plan_uri": args.plan_uri,
        "plan_sha256": args.plan_sha256,
        "replay_evidence": evidence,
    }
    reasons: list[str] = record["reasons"]
    probe_exit: int | None = None
    config: replay.ReplayConfig | None = None
    plan_path: Path | None = None
    try:
        check_image(
            Path(args.image_metadata),
            args.expect_harness_revision,
            args.expect_toolbox_manifest_sha256,
        )
        config = replay.parse_document(args.replay_config)
        record["replay"] = config.as_dict()
        plan_path = _stage_plan(args.plan_uri, args.plan_sha256, output.parent / "plan")
        header = replay_probe.plan_header(plan_path.read_bytes())
        record["plan_header"] = {key: value for key, value in header.items() if key != "counts"}
        replay_probe.check_plan_binding(header, config)
    except Exception as exc:  # staging raises the storage client's own errors too
        record["outcome"] = "refused"
        reasons.append(f"{type(exc).__name__}: {exc}")
    if config is not None and plan_path is not None and record["outcome"] != "refused":
        try:
            probe_exit = _drive(args, config, plan_path, output, evidence, record)
        except Exception as exc:  # the record still says what happened
            reasons.append(f"{type(exc).__name__}: {exc}")
    record["probe_exit_code"] = probe_exit
    record["probe_max_rss_kb"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    if config is not None and record["outcome"] != "refused":
        try:
            _evaluate(args, config, output, evidence, record, probe_exit)
        except Exception as exc:
            record["outcome"] = "failed"
            reasons.append(f"evaluating the evidence failed: {type(exc).__name__}: {exc}")
    record["qualification"] = replay_probe.qualification_outcome(record)
    record["finished_at"] = datetime.now(UTC).isoformat()
    (output / RECORD_NAME).write_text(
        json.dumps(record, indent=2, sort_keys=True, default=str) + "\n"
    )
    publish(output, args.destination)
    return 0 if record["outcome"] == "complete" else 1


def _evaluate(
    args: argparse.Namespace,
    config: replay.ReplayConfig,
    output: Path,
    evidence: dict[str, object],
    record: dict[str, Any],
    probe_exit: int | None,
) -> None:
    """The server-side grade, the replay refusals and, after a completed probe, acceptance."""
    reasons: list[str] = record["reasons"]
    record["replay_refusals"] = list(
        replay.replay_refusals(config, evidence, purpose="diagnostic", bucket=args.bucket)
    )
    record["server_grade"] = replay.replay_timing_assessment(config, evidence, bucket=args.bucket)
    reasons.extend(record["replay_refusals"])
    # Read whatever the probe logged, finished or not: a failure it recorded
    # stands even when the run did not complete.
    record["request_failures"] = replay_probe.request_failures(output / "probe" / "requests.jsonl")
    summary = replay_probe.read_summary(output / "probe" / "summary.json")
    if probe_exit != 0 or summary is None:
        reasons.append(f"the probe did not complete (exit {probe_exit})")
        return
    server_cpus, _subject = replay.allocation_cpu_sets(config.allocation, box_vcpus=args.vcpus)
    record["acceptance"] = replay_probe.acceptance(
        summary,
        replay_probe.served_deadlines_ms(config),
        cpu_allocation=config.allocation.subject_vcpus,
        server_cpus=server_cpus,
    )
    record["outcome"] = "complete"


def _drive(
    args: argparse.Namespace,
    config: replay.ReplayConfig,
    plan_path: Path,
    output: Path,
    evidence: dict[str, object],
    record: dict[str, Any],
) -> int | None:
    """Readiness, warm-up and the ``before`` scrape, the probe under the sampler, ``after``."""
    readiness = replay_runtime.wait_for_replay()
    evidence["readiness"] = readiness
    if readiness.get("state") != "ready":
        record["reasons"].append("the replay server was not ready")
        return None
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
        args.probe_binary,
        *("-endpoint", replay.REPLAY_ENDPOINT_URL),
        *("-bucket", args.bucket),
        *("-plan", str(plan_path)),
        *("-plan-sha256", args.plan_sha256),
        *("-out", str(output / "probe")),
        *("-metrics-url", f"{replay.REPLAY_METRICS_URL}/metrics"),
    ]
    environment = probe_environment()
    record["probe_argv"], record["probe_environment"] = argv, environment
    began = time.monotonic()
    exit_code: int | None = None
    with (output / "probe.stderr").open("wb") as stderr:
        try:
            exit_code = subprocess.run(
                argv, stdout=stderr, stderr=stderr, env=environment, timeout=args.timeout
            ).returncode
        except subprocess.TimeoutExpired:
            record["reasons"].append(f"the probe ran past {args.timeout} s and was killed")
    record["probe_wall_seconds"] = round(time.monotonic() - began, 3)
    stop.set()
    sampler.join(replay_runtime.REPLAY_HTTP_TIMEOUT_S + 1.0)
    evidence["after"] = replay_runtime.scrape_metrics(evidence, "after")
    return exit_code


# ---------------------------------------------------------------------------
# Command line


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m benchmark.replay_probe_job")
    commands = parser.add_subparsers(dest="command", required=True)

    building = commands.add_parser("build-image", help="build the probe image on a toolbox")
    building.add_argument("--toolbox-image", required=True, help="toolbox@sha256:...")
    building.add_argument("--harness-revision", required=True)
    building.add_argument("--tag", required=True)

    describing = commands.add_parser("image-doc", help="write a pushed probe image's document")
    describing.add_argument("--image-uri", required=True, help="probe@sha256:...")
    describing.add_argument("--output", type=Path, required=True)

    rendering = commands.add_parser("render", help="print a probe job's Batch request")
    rendering.add_argument("--plan", required=True, help="a Go replay plan")
    rendering.add_argument("--case", required=True, metavar="TOOL:LABEL")
    rendering.add_argument("--suite", required=True)
    rendering.add_argument("--image-set", required=True)
    rendering.add_argument("--probe-image", required=True, help="the probe image document")
    rendering.add_argument("--probe-plan", required=True, help="the probe plan, local")
    rendering.add_argument("--probe-plan-uri", required=True, help="where the job stages it")
    rendering.add_argument("--destination", required=True, help="gs:// prefix for the record")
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

    running = commands.add_parser("run", help="the probe job's subject, inside the probe image")
    running.add_argument("--replay-config", required=True)
    running.add_argument("--bucket", required=True)
    running.add_argument("--vcpus", type=int, required=True)
    running.add_argument("--machine-type", required=True)
    running.add_argument("--image", required=True)
    running.add_argument("--case", required=True)
    running.add_argument("--plan-uri", required=True)
    running.add_argument("--plan-sha256", required=True)
    running.add_argument("--timeout", type=float, required=True)
    running.add_argument("--output", required=True)
    running.add_argument("--destination", required=True)
    running.add_argument("--expect-harness-revision", required=True)
    running.add_argument("--expect-toolbox-manifest-sha256", required=True)
    running.add_argument("--probe-binary", default=PROBE_BINARY, help=argparse.SUPPRESS)
    running.add_argument("--image-metadata", default=IMAGE_METADATA, help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "run":
        return run(args)
    from benchmark.build_image import BuildError
    from benchmark.ledger import CampaignError

    try:
        if args.command == "build-image":
            return build_image(args)
        if args.command == "image-doc":
            document = image_document(args.image_uri)
            args.output.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
            return 0
        print(json.dumps(render(args), indent=2))
    except (
        ProbeJobError,
        replay_probe.ProbeError,
        CampaignError,
        BuildError,
        replay.ReplayError,
        OSError,
        subprocess.CalledProcessError,
    ) as exc:
        print(f"replay_probe_job: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
