"""What the ledger must refuse, and what it must never lose.

The model is `benchmark/docs/model.md`; these tests cover the invariants that
protect evidence — identity landing intact, a hash collision being loud, an
ordinal that cannot be raced, a settled success that cannot be quietly re-run —
rather than the shape of any particular row.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from google.api_core.exceptions import AlreadyExists, BadRequest, GoogleAPIError, NotFound
from google.cloud import batch_v1

from benchmark import (
    adapters,
    batch_client,
    campaign,
    gcs,
    identity,
    ledger,
    measure,
    replay,
    report,
)
from benchmark import plan as bench
from benchmark.contract import (
    CREDENTIAL_ENV_VAR,
    RETIRED_CAPSULES,
    TOOLBOX_TOOLS,
    registered_tool_slice,
)
from benchmark.drivers import gcp_batch
from benchmark.plan import Case, Plan
from benchmark.runtime.build_selection import load_registered_selection
from benchmark.runtime.command_adapter import HEAP_PERCENT

ROOT = Path(__file__).parents[2]
PLAN_PATH = ROOT / "benchmark/plans/examples/noaa-ghcn-pds.yaml"
# The replay instrument at HEAD is the Go server; its canary is the replay plan
# these tests render. The Java-era runner canary still loads but is refused at render.
REPLAY_CANARY = ROOT / "benchmark/plans/canaries/go-replay/noaa-nws-fourcastnetgfs-pds.yaml"
JAVA_RUNNER_CANARY = ROOT / "benchmark/plans/canaries/runner-replay-canary.yaml"
DIGEST = "a" * 64
PLATFORM = "9" * 64
AUTH_SECRET = "projects/p/secrets/aws-credentials/versions/1"
SUITE = "s3-listing-study"


def tool_image(tool: str) -> dict[str, str]:
    """A synthetic image entry; a reused id (swath) carries its registered build,
    which the campaign preflight requires of it, computed rather than pinned."""
    if tool in {record.tool for record in RETIRED_CAPSULES.values()}:
        registered = load_registered_selection(ROOT, tool)
        slice_ = registered_tool_slice(tool)
        assert slice_ is not None
        return {
            **_synthetic_image(tool),
            "tool_build_sha256": registered.tool_build_sha256,
            "adapter_bundle_sha256": registered.adapter_bundle_sha256,
            "tool_slice_sha256": slice_,
        }
    return _synthetic_image(tool)


def _synthetic_image(tool: str) -> dict[str, str]:
    return {
        "tool_version": "1.0",
        "tool_build_sha256": "b" * 64,
        "tool_artifact_kind": "release-binary",
        "tool_artifact_locator": f"https://example.test/{tool}",
        "tool_artifact_sha256": "f" * 64,
        "recipe_sha256": "7" * 64,
        "build_inputs_sha256": "8" * 64,
        "adapter_bundle_sha256": "c" * 64,
        "subject_workdir": "/",
        # Distinct per tool, as the real manifest's slices are: bumping one tool
        # must not move another tool's identity.
        "tool_slice_sha256": f"{abs(hash(tool)):064x}"[:64],
        "platform_sha256": PLATFORM,
    }


def image_set_document() -> dict[str, object]:
    return {
        "schema_version": 5,
        "image_uri": f"registry/toolbox@sha256:{DIGEST}",
        "toolbox_manifest_sha256": "9" * 64,
        "toolbox_recipe_sha256": "8" * 64,
        "harness_revision": "d" * 40,
        "tools": {tool: tool_image(tool) for tool in TOOLBOX_TOOLS},
    }


def image_set(tmp_path: Path, document: dict[str, object] | None = None) -> campaign.ImageSet:
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "images.json"
    path.write_text(json.dumps(document if document is not None else image_set_document()))
    return campaign.load_image_set(path, set())


def options(**overrides: object) -> gcp_batch.BatchOptions:
    values: dict[str, Any] = {
        "anonymous_worker_sa": "anon@example.test",
        "authenticated_worker_sa": "auth@example.test",
        "network": None,
        "subnetwork": None,
        "zone": None,
        "provisioning": "SPOT",
        "project": "p",
        "location": "us-east1",
        "aws_credential_secret": AUTH_SECRET,
    }
    values.update(overrides)
    return gcp_batch.BatchOptions(**values)


def test_boot_disk_override_is_rendered_and_recorded(tmp_path: Path) -> None:
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    images = image_set(tmp_path)
    launch = context(plan, case, images, boot_disk_size_gb=200)
    attempt = campaign.planned_attempt(case, launch)[2](1)[0]

    request = gcp_batch.render_batch_job(
        attempt,
        images.image_for(case.tool),
        suite=SUITE,
        options=launch.options,
    )

    assert request["allocationPolicy"]["instances"][0]["policy"]["bootDisk"] == {
        "type": "hyperdisk-balanced",
        "image": "batch-cos",
        "sizeGb": "200",
    }
    assert json.loads(attempt.executor_env)["boot_disk"]["size_gb"] == 200


def loaded_plan() -> Plan:
    return Plan.load(PLAN_PATH)


def any_case(plan: Plan, *, signed: bool = False) -> Case:
    return next(case for case in plan.cases if (case.auth_role is not None) is signed)


def context(
    plan: Plan,
    case: Case,
    images: campaign.ImageSet,
    *,
    group_id: str = "g20260817-000000",
    **overrides: Any,
) -> campaign.LaunchContext:
    return campaign.LaunchContext.for_tool(
        case.tool,
        suite=SUITE,
        group_id=group_id,
        plan=plan,
        image_set=images,
        results_bucket="results",
        options=options(**overrides),
    )


def submit(
    con: sqlite3.Connection,
    plan: Plan,
    case: Case,
    images: campaign.ImageSet,
    *,
    group_id: str = "g20260817-000000",
    repeat: bool = False,
) -> ledger.Attempt:
    return campaign.submit_case(
        con, case, context(plan, case, images, group_id=group_id), repeat=repeat
    )


@pytest.fixture
def submitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet]:
    """A ledger with one attempt in it, created against a provider that says yes."""
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    plan = loaded_plan()
    con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
    return con, plan, any_case(plan), image_set(tmp_path)


def test_a_row_carries_the_document_its_case_id_was_hashed_from(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
) -> None:
    """The stored inputs must re-derive the stored identity, or nothing binds."""
    con, plan, case, images = submitted
    attempt = submit(con, plan, case, images)

    row = con.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt.attempt_id,)).fetchone()
    document = json.loads(row["case_inputs"])
    assert row["case_id"] == identity.case_id(
        case.tool,
        document["environment"],
        document["config"],
        document["tool_slice_sha256"],
        document["platform_sha256"],
    )
    assert row["attempt_id"] == f"{row['case_id']}.s1"
    # The two axes a comparison is read along are projected out of the blob
    # rather than stored beside it.
    assert row["mode"] == case.mode
    assert row["config"] == json.dumps(dict(case.config), sort_keys=True, separators=(",", ":"))
    assert row["result_prefix"] == (f"gs://results/{SUITE}/{plan.bucket}/{row['attempt_id']}/")


def test_replay_case_slot_attempt_and_request_keep_one_canonical_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    assert case.replay is not None
    images = image_set(tmp_path)
    launch = context(plan, case, images)
    con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)

    restored = campaign._case_from_document(campaign._case_document(case))
    assert restored == case
    slot_number = campaign.book_slot(con, case, launch, awaiting="producer.abcdef012345.s1")
    slot = ledger.pending_rows(con, group_id=launch.group_id)[0]
    assert slot_number == 1
    assert campaign._case_from_document(json.loads(slot["known_inputs"])["case"]) == case

    attempt = campaign.submit_case(con, case, launch)
    row = con.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt.attempt_id,)).fetchone()
    expected = json.dumps(case.replay.as_dict(), sort_keys=True, separators=(",", ":"))
    assert ledger.Attempt.from_row(row).replay == expected
    request = json.loads(row["request_json"])
    task = request["taskGroups"][0]["taskSpec"]
    assert "environment" not in task
    stage, initializer, server, subject = task["runnables"]
    assert stage["container"]["commands"][0] == "-ceu"
    assert (
        "gs://s3-listing-study-results-29c02004/fixtures/noaa-nws-fourcastnetgfs-pds/"
        "1b8be9d08d1006a5dc15dd0f190862c3871d664d3a8b68b4f7d2ddd7be8b0ad4/"
        "part-00000.parquet" in stage["container"]["commands"][1]
    )
    assert initializer["container"] == {
        "imageUri": images.image_for(case.tool)["image_uri"],
        "commands": ["10001:10001", "/tmp/attempt"],
        "options": (
            "--user 0:0 --entrypoint /bin/chown "
            "--volume=/mnt/stateful_partition/attempt:/tmp/attempt"
        ),
    }
    assert server["background"] is True
    assert server["container"] == {
        "imageUri": case.replay.backend.server_image_uri,
        "commands": [
            "serve",
            "--fixture",
            "/fixtures/source",
            "--bucket",
            "noaa-nws-fourcastnetgfs-pds",
            "--host",
            "127.0.0.1",
            "--port",
            "19090",
            "--metrics-port",
            "19192",
            "--serving-mode",
            "sorted",
            "--parquet-connections",
            "8",
            "--max-concurrent-requests",
            "512",
            "--prefetch-window-rows",
            "12500",
            "--prefetch-max-windows",
            "192",
        ],
        "options": (
            "--network host --cpuset-cpus=0-1,4-5 --memory=4g --memory-swap=4g "
            "--volume=/mnt/stateful_partition/replay-fixture:/fixtures/source"
        ),
    }
    # One scheduler thread per replay vCPU; 75% of the 4 GiB ceiling as the
    # runtime's soft limit. No JVM options: HEAD launches no Java server.
    assert server["environment"] == {
        "variables": {"GOMAXPROCS": "4", "GOMEMLIMIT": str(4 * 1024**3 * 75 // 100)}
    }
    subject_commands = subject["container"]["commands"]
    assert subject_commands[-4:] == [
        "--endpoint-url",
        "http://127.0.0.1:19090",
        "--replay-config",
        expected,
    ]
    assert subject["container"]["options"] == (
        "--network host --cpuset-cpus=2,6 --memory=6g --memory-swap=6g "
        "--volume=/mnt/stateful_partition/attempt:/tmp/attempt"
    )
    assert gcp_batch.request_host_cgroup_mount(request) is False
    uncapped = replace(attempt, container_memory_gb=None)
    uncapped_request = gcp_batch.render_batch_job(
        uncapped, images.image_for(case.tool), suite=SUITE, options=launch.options
    )
    uncapped_subject = uncapped_request["taskGroups"][0]["taskSpec"]["runnables"][-1]
    assert uncapped_subject["container"]["options"] == (
        "--network host --cpuset-cpus=2,6 --volume=/mnt/stateful_partition/attempt:/tmp/attempt"
    )
    uncapped_commands = uncapped_subject["container"]["commands"]
    assert uncapped_commands[uncapped_commands.index("--container-memory-gb") + 1] == "none"
    assert attempt.secret_resource is None
    assert "environment" not in subject
    signed = replace(attempt, auth_role="public-read", secret_resource=AUTH_SECRET)
    signed_request = gcp_batch.render_batch_job(
        signed, images.image_for(case.tool), suite=SUITE, options=launch.options
    )
    signed_task = signed_request["taskGroups"][0]["taskSpec"]
    _, _, signed_server, signed_subject = signed_task["runnables"]
    assert "environment" not in signed_task
    assert "secretVariables" not in signed_server["environment"]
    assert signed_subject["environment"] == {"secretVariables": {CREDENTIAL_ENV_VAR: AUTH_SECRET}}
    assert task["computeResource"] == {"cpuMilli": "8000", "memoryMib": "16384"}
    assert task["maxRunDuration"] == "2105s"
    retried = gcp_batch.retry_request_document(
        request,
        job_name="retry-job",
        result_prefix="gs://results/retry/",
        attempt_id="swath.retry.s2",
    )
    assert retried["taskGroups"][0]["taskSpec"]["runnables"][2] == server
    assert gcp_batch.request_argument(retried, "--attempt-id") == "swath.retry.s2"
    assert gcp_batch.request_argument(retried, "--destination") == "gs://results/retry/"
    assert json.loads(row["case_inputs"])["replay"] == case.replay.as_dict()


def test_runner_canary_disables_artificial_latency(tmp_path: Path) -> None:
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    images = image_set(tmp_path)
    launch = context(plan, case, images)
    attempt = campaign.planned_attempt(case, launch)[2](1)[0]
    request = gcp_batch.render_batch_job(
        attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
    )
    runnables = request["taskGroups"][0]["taskSpec"]["runnables"]
    server = next(runnable for runnable in runnables if runnable.get("background") is True)
    commands = server["container"]["commands"]
    assert "--inject-latency" not in commands


def test_uri_fixture_is_staged_before_the_server_and_never_put_in_its_image(
    tmp_path: Path,
) -> None:
    plan = Plan.load(REPLAY_CANARY)
    base = plan.cases[0]
    assert base.replay is not None
    backend = replace(
        base.replay.backend,
        fixture_uri="gs://fixtures/sorel/part-00000.parquet",
        fixture_sha256="e" * 64,
    )
    case = replace(base, replay=replace(base.replay, backend=backend))
    images = image_set(tmp_path)
    attempt = campaign.planned_attempt(case, context(plan, case, images))[2](1)[0]
    request = gcp_batch.render_batch_job(
        attempt,
        images.image_for(case.tool),
        suite=SUITE,
        options=context(plan, case, images).options,
    )

    stage, initializer, server, subject = request["taskGroups"][0]["taskSpec"]["runnables"]
    assert stage["container"]["commands"][0] == "-ceu"
    script = stage["container"]["commands"][1]
    assert "gcloud storage cp gs://fixtures/sorel/part-00000.parquet /fixtures/source/" in script
    assert '[[ "$actual" == ' + "e" * 64 + " ]]" in script
    assert stage["container"]["options"] == (
        "--entrypoint /bin/bash --volume=/mnt/stateful_partition/replay-fixture:/fixtures/source"
    )
    assert stage["environment"] == {
        "variables": {
            "CLOUDSDK_PYTHON": ("/usr/lib/google-cloud-sdk/platform/bundledpythonunix/bin/python3")
        }
    }
    assert initializer["container"]["commands"] == ["10001:10001", "/tmp/attempt"]
    assert server["background"] is True
    fixture_index = server["container"]["commands"].index("--fixture")
    assert server["container"]["commands"][fixture_index + 1] == "/fixtures/source"
    assert (
        "--volume=/mnt/stateful_partition/replay-fixture:/fixtures/source"
        in server["container"]["options"]
    )
    assert (
        "--volume=/mnt/stateful_partition/attempt:/tmp/attempt" in subject["container"]["options"]
    )
    assert request["allocationPolicy"]["instances"][0]["policy"]["bootDisk"] == {
        "type": "hyperdisk-balanced",
        "image": "batch-cos",
        "sizeGb": "100",
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("replay_parquet_connections", 0, id="zero-reader-pool"),
        pytest.param("replay_max_concurrent_requests", 0, id="zero-admission"),
        pytest.param("replay_heap_percent", 101, id="invalid-heap-share"),
    ],
)
def test_renderer_refuses_malformed_frozen_replay_allocation(
    tmp_path: Path, field: str, value: int
) -> None:
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    images = image_set(tmp_path)
    attempt = campaign.planned_attempt(
        case,
        context(plan, case, images),
    )[2](1)[0]
    replay = json.loads(attempt.replay or "null")
    replay["allocation"][field] = value
    malformed = replace(attempt, replay=json.dumps(replay, sort_keys=True, separators=(",", ":")))

    with pytest.raises(ledger.CampaignError, match="malformed resolved replay"):
        gcp_batch.render_batch_job(
            malformed,
            images.image_for(case.tool),
            suite=SUITE,
            options=context(plan, case, images).options,
        )


def _fixture_backed_attempt(
    tmp_path: Path, *, tool: str, mode: str
) -> tuple[ledger.Attempt, campaign.ImageSet, gcp_batch.BatchOptions, Plan]:
    """A replay-backed attempt from the runner canary, respelled onto a
    fixture-companion mode and tool -- exercising `render_batch_job` in
    isolation the same way `test_renderer_refuses_malformed_frozen_replay_allocation`
    does, without depending on any other committed plan's own case shape.
    """
    plan = Plan.load(REPLAY_CANARY)
    base = plan.cases[0]
    assert base.tool == "s3-fast-list" and base.replay is not None
    images = image_set(tmp_path)
    attempt = campaign.planned_attempt(base, context(plan, base, images))[2](1)[0]
    fixture = replace(
        base.replay,
        backend=replace(
            base.replay.backend,
            fixture_uri="gs://fixtures/case/part-*.parquet",
            fixture_sha256="e" * 64,
        ),
    )
    config = json.loads(attempt.config)
    config["mode"] = mode
    respelled = replace(
        attempt,
        tool=tool,
        config=json.dumps(config, sort_keys=True, separators=(",", ":")),
        replay=fixture.canonical_json(),
    )
    return respelled, images, context(plan, base, images).options, plan


def test_a_replay_case_without_a_staged_fixture_is_refused_at_render_time(
    tmp_path: Path,
) -> None:
    """The released Go image holds the binary alone, so a case with no
    fixture_uri would start a server with nothing to serve -- and a
    fixture-companion subject would die on a path staging never mounted. It is
    refused here, before a VM is submitted.
    """
    attempt, images, options, _ = _fixture_backed_attempt(
        tmp_path, tool="s5cmd", mode="fanout-fixture-with-dirs"
    )
    assert attempt.replay is not None
    document = json.loads(attempt.replay)
    del document["backend"]["fixture_uri"]
    image_baked = replace(
        attempt, replay=json.dumps(document, sort_keys=True, separators=(",", ":"))
    )

    with pytest.raises(ledger.CampaignError, match="malformed resolved replay"):
        gcp_batch.render_batch_job(
            image_baked, images.image_for("s5cmd"), suite=SUITE, options=options
        )


def test_fixture_hints_mode_without_a_declared_digest_is_refused_at_render_time(
    tmp_path: Path,
) -> None:
    """A staged fixture is present, but no `hints_file_sha256` was declared --
    the same gap the committed nbm-replay plan has today; the operator copies
    the digest from the bundle's fixture.json before submitting.
    """
    attempt, images, options, _ = _fixture_backed_attempt(
        tmp_path, tool="s3-fast-list", mode="list-hinted-fixture"
    )

    with pytest.raises(ledger.CampaignError, match="hints_file_sha256"):
        gcp_batch.render_batch_job(
            attempt, images.image_for("s3-fast-list"), suite=SUITE, options=options
        )


def test_fixture_hints_companion_is_digest_bound_in_the_staging_script(tmp_path: Path) -> None:
    """Symmetric with the s5cmd shards companion: the hints companion is staged
    only after its own sha256 checks out, not merely on `[[ -s ]]` and a
    non-empty first line.
    """
    attempt, images, options, _ = _fixture_backed_attempt(
        tmp_path, tool="s3-fast-list", mode="list-hinted-fixture"
    )
    config = json.loads(attempt.config)
    config["hints_file_sha256"] = "c" * 64
    attempt = replace(attempt, config=json.dumps(config, sort_keys=True, separators=(",", ":")))

    request = gcp_batch.render_batch_job(
        attempt, images.image_for("s3-fast-list"), suite=SUITE, options=options
    )

    stage = request["taskGroups"][0]["taskSpec"]["runnables"][0]
    script = stage["container"]["commands"][1]
    assert "s3-fast-list-hints.input" in script
    assert '[[ "$actual" == ' + "c" * 64 + " ]]" in script
    assert "fixture hints digest mismatch" in script


def test_two_cases_hashing_to_one_case_id_are_refused(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
) -> None:
    """The refusal that makes a 48-bit identifier a question of taste, not correctness."""
    con, plan, case, images = submitted
    attempt = submit(con, plan, case, images)

    def build(ordinal: int) -> tuple[ledger.Attempt, str]:
        raise AssertionError("a colliding insert must be refused before it renders")

    with pytest.raises(ledger.CampaignError, match="hash to one case_id"):
        ledger.journal_intent(
            con,
            case_id=attempt.case_id,
            case_inputs=json.dumps({"environment": "something else"}),
            build=build,
        )


def test_an_ordinal_cannot_be_read_past_an_open_transaction(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet], tmp_path: Path
) -> None:
    """`max(attempt) + 1` is allocated under the write lock, so a race cannot share one."""
    con, plan, case, images = submitted
    first = submit(con, plan, case, images)
    other = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
    other.execute("PRAGMA busy_timeout=50")
    raced: list[Exception] = []

    def build(ordinal: int) -> tuple[ledger.Attempt, str]:
        try:
            ledger.journal_intent(
                other,
                case_id=first.case_id,
                case_inputs=first.case_inputs,
                build=lambda n: (_replaced(first, n), "{}"),
            )
        except sqlite3.OperationalError as exc:
            raced.append(exc)
        return _replaced(first, ordinal), "{}"

    second, _ = ledger.journal_intent(
        con, case_id=first.case_id, case_inputs=first.case_inputs, build=build
    )
    other.close()
    assert second.attempt == 2
    assert raced, "a concurrent journal was allowed to read the ordinal mid-transaction"


def _replaced(attempt: ledger.Attempt, ordinal: int) -> ledger.Attempt:
    attempt_id = identity.attempt_id(attempt.case_id, ordinal)
    return ledger.Attempt(
        **{
            **{name: getattr(attempt, name) for name in ledger.Attempt.__dataclass_fields__},
            "attempt": ordinal,
            "job_name": campaign.job_name_for(SUITE, attempt.case_id, ordinal),
            "result_prefix": f"gs://results/{SUITE}/b/{attempt_id}/",
        }
    )


def test_a_case_with_a_successful_attempt_is_not_resubmitted(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
) -> None:
    """Re-measuring is `reps` or an explicit flag, never an implicit repeat."""
    con, plan, case, images = submitted
    attempt = submit(con, plan, case, images)
    ledger.set_state(con, attempt.attempt_id, "SUCCEEDED")

    with pytest.raises(ledger.CampaignError, match="already has a successful attempt"):
        submit(con, plan, case, images)
    assert submit(con, plan, case, images, repeat=True).attempt == 2


def test_intent_is_durable_before_the_provider_is_called(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
    plan = loaded_plan()

    def observe(*_args: object, **_kwargs: object) -> tuple[str, str | None]:
        row = con.execute("SELECT state, request_json, settled_at FROM attempts").fetchone()
        assert row["state"] == "SUBMITTING"
        assert json.loads(row["request_json"])["taskGroups"]
        assert row["settled_at"] is None
        return "SUBMITTED", None

    monkeypatch.setattr(batch_client, "ensure_job", observe)
    attempt = submit(con, plan, any_case(plan), image_set(tmp_path))

    row = con.execute("SELECT * FROM attempts").fetchone()
    assert (row["state"], row["settled_at"]) == ("SUBMITTED", None)
    ledger.set_state(con, attempt.attempt_id, "FAILED", "the machine went away")
    settled = con.execute("SELECT state, state_detail, settled_at FROM attempts").fetchone()
    assert settled["state_detail"] == "the machine went away"
    assert settled["settled_at"] is not None


class ExistingClient:
    def __init__(self, job: batch_v1.Job) -> None:
        self.job = job

    def create_job(self, **_kwargs: object) -> batch_v1.Job:
        raise AlreadyExists("exists")  # type: ignore[no-untyped-call]

    def get_job(self, **_kwargs: object) -> batch_v1.Job:
        return self.job


def rendered_request(tmp_path: Path, **overrides: Any) -> tuple[ledger.Attempt, dict[str, Any]]:
    plan = loaded_plan()
    case = any_case(plan, signed=bool(overrides.pop("signed", False)))
    images = image_set(tmp_path)
    _, _, build = campaign.planned_attempt(case, context(plan, case, images, **overrides))
    attempt, request = build(1)
    return attempt, cast(dict[str, Any], json.loads(request))


def test_a_preparation_attempt_always_retains_products(tmp_path: Path) -> None:
    """A preparation's whole purpose is the native/ artifact its REQUIRES chain
    needs (`produced_artifact`), so its worker must not skip uploading it just
    because the operator left `--retain-products` at its false default."""
    plan = loaded_plan()
    case = any_case(plan)
    assert case.purpose == "measurement"
    images = image_set(tmp_path)
    _, _, build = campaign.planned_attempt(case, context(plan, case, images))
    attempt, _ = build(1)
    image = images.image_for(attempt.tool)

    def retain_products_flag(attempt: ledger.Attempt, *, retain_products: bool) -> str:
        pairs = dict(
            campaign.worker_argument_pairs(
                attempt,
                image,
                output="/tmp/out",
                destination="gs://d/",
                term_grace=5.0,
                retain_products=retain_products,
            )
        )
        return pairs["--retain-products"]

    assert retain_products_flag(attempt, retain_products=False) == "false"

    preparation = replace(attempt, purpose="preparation")
    assert retain_products_flag(preparation, retain_products=False) == "true"
    # The operator flag still works, and does not double up with purpose.
    assert retain_products_flag(preparation, retain_products=True) == "true"


def test_a_dry_run_renders_every_planned_attempt_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rendered request is what a unit test can check of a provider contract."""
    image_set(tmp_path)
    state = tmp_path / "campaign.db"
    assert (
        campaign.main(
            [
                "--state",
                str(state),
                "submit",
                "--suite",
                SUITE,
                "--plan",
                str(PLAN_PATH),
                "--project",
                "p",
                "--location",
                "us-east1",
                "--results-bucket",
                "results",
                "--image-set",
                str(tmp_path / "images.json"),
                "--secret-resource",
                AUTH_SECRET,
                "--anonymous-worker-sa",
                "anon@example.test",
                "--authenticated-worker-sa",
                "auth@example.test",
                "--dry-run",
            ]
        )
        == 0
    )
    rendered = capsys.readouterr().out.splitlines()
    cases = len(loaded_plan().cases)
    # The hinted s3-fast-list row waits on a bootstrap listing, and this plan's
    # own unhinted `list` row is one: the slot is paid by that measurement's
    # artifact, so no standalone preparation is minted and the bucket is listed
    # once rather than twice with byte-identical argv. Its `ks-split` runs inside
    # the hinted attempt and books nothing.
    assert (
        rendered[-1]
        == f"campaign: {cases} plan row(s) expand to {cases - 1} attempt(s) and 1 slot(s)"
    )
    # One rendered line per expanded step, and the expansion is the plan's own
    # rows: nothing was added behind them.
    assert len(rendered[:-1]) == cases
    slots = [line for line in rendered if line.startswith("slot ")]
    assert slots == [
        "slot dry-run/1 s3-fast-list list-hinted measurement awaiting step 1 (s3-fast-list list)"
    ]
    assert not state.exists()


def test_a_dry_run_renders_repetitions_at_the_ordinals_a_first_launch_gives_them(
    tmp_path: Path,
) -> None:
    """`reps: 3` is three jobs; a dry run that printed one attempt three times hid two."""
    plan = Plan.load(REPLAY_CANARY)
    repeated = replace(plan.cases[0], reps=3)
    images = image_set(tmp_path)
    lines = campaign.render_launch(
        campaign.expand_launch((repeated,), plan.adapters),
        suite=SUITE,
        group_id="dry-run",
        plan=plan,
        image_set=images,
        results_bucket="results",
        options=options(),
    )
    rendered = [line.split(" ", 2) for line in lines]
    assert [attempt.rsplit(".", 1)[1] for attempt, _, _ in rendered] == [
        f"s{ordinal}" for ordinal in range(1, repeated.reps + 1)
    ]
    assert len({job for _, job, _ in rendered}) == repeated.reps
    for attempt, _, request in rendered:
        assert gcp_batch.request_argument(json.loads(request), "--attempt-id") == attempt


def test_submit_case_selector_names_one_fully_validated_plan_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    image_set(tmp_path)
    plan = loaded_plan()
    case = next(case for case in plan.cases if case.tool == "aws-cli")
    assert (
        campaign.main(
            [
                "--state",
                str(tmp_path / "campaign.db"),
                "submit",
                "--suite",
                SUITE,
                "--plan",
                str(PLAN_PATH),
                "--case",
                f"{case.tool}:{case.label}",
                "--project",
                "p",
                "--location",
                "us-east1",
                "--results-bucket",
                "results",
                "--image-set",
                str(tmp_path / "images.json"),
                "--secret-resource",
                AUTH_SECRET,
                "--anonymous-worker-sa",
                "anon@example.test",
                "--authenticated-worker-sa",
                "auth@example.test",
                "--dry-run",
            ]
        )
        == 0
    )
    rendered = capsys.readouterr().out.splitlines()
    assert len(rendered) == 2
    assert rendered[0].startswith("aws-cli.")
    assert rendered[1] == "campaign: 1 plan row(s) expand to 1 attempt(s) and 0 slot(s)"


@pytest.mark.parametrize("selector", ["aws-cli", "aws-cli:not-a-case"])
def test_submit_case_selector_refuses_malformed_or_unknown_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], selector: str
) -> None:
    image_set(tmp_path)
    assert (
        campaign.main(
            [
                "--state",
                str(tmp_path / "campaign.db"),
                "submit",
                "--suite",
                SUITE,
                "--plan",
                str(PLAN_PATH),
                "--case",
                selector,
                "--project",
                "p",
                "--location",
                "us-east1",
                "--results-bucket",
                "results",
                "--image-set",
                str(tmp_path / "images.json"),
                "--secret-resource",
                AUTH_SECRET,
                "--anonymous-worker-sa",
                "anon@example.test",
                "--authenticated-worker-sa",
                "auth@example.test",
                "--dry-run",
            ]
        )
        == 1
    )
    assert "campaign: --case" in capsys.readouterr().err
    assert not (tmp_path / "campaign.db").exists()


def test_an_existing_job_is_submitted_only_when_it_matches_recorded_intent(
    tmp_path: Path,
) -> None:
    """`SUBMITTED` covers what we created and what we found; `NOT_CREATED` covers the rest."""
    attempt, request = rendered_request(tmp_path)
    name = f"projects/p/locations/us-east1/jobs/{attempt.job_name}"
    matching = batch_client._job_from_dict(request)
    matching.name = name

    found = batch_client.ensure_job(
        "p", "us-east1", attempt.job_name, request, client=cast(Any, ExistingClient(matching))
    )
    assert found[0] == "SUBMITTED"

    different = batch_client._job_from_dict(request)
    different.name = name
    different.task_groups[0].task_spec.runnables[0].container.commands.append("--extra")
    state, detail = batch_client.ensure_job(
        "p", "us-east1", attempt.job_name, request, client=cast(Any, ExistingClient(different))
    )
    assert state == "NOT_CREATED"
    assert detail is not None


def test_a_refused_creation_is_not_created(tmp_path: Path) -> None:
    attempt, request = rendered_request(tmp_path)

    class Refusing:
        def create_job(self, **_kwargs: object) -> batch_v1.Job:
            raise BadRequest("machine type unavailable")  # type: ignore[no-untyped-call]

    state, detail = batch_client.ensure_job(
        "p", "us-east1", attempt.job_name, request, client=cast(Any, Refusing())
    )
    assert state == "NOT_CREATED"
    assert detail is not None and "machine type unavailable" in detail


def test_the_rendered_job_carries_the_attempt_identity_and_its_prefix(tmp_path: Path) -> None:
    """The worker is told which row it is, so `result.json` can name it back."""
    attempt, request = rendered_request(tmp_path)
    commands = request["taskGroups"][0]["taskSpec"]["runnables"][-1]["container"]["commands"]
    pairs = dict(zip(commands[::2], commands[1::2], strict=True))
    assert pairs["--attempt-id"] == attempt.attempt_id
    assert pairs["--case-id"] == attempt.case_id
    assert pairs["--destination"] == attempt.result_prefix
    assert pairs["--config"] == attempt.config
    assert request["labels"] == {"suite": SUITE}
    # An unsigned case has no credential anywhere in its request.
    assert AUTH_SECRET not in json.dumps(request)


def test_a_signing_case_carries_one_secret_and_the_signing_identity(tmp_path: Path) -> None:
    attempt, request = rendered_request(tmp_path, signed=True)
    task_spec = request["taskGroups"][0]["taskSpec"]
    assert task_spec["environment"]["secretVariables"] == {CREDENTIAL_ENV_VAR: AUTH_SECRET}
    assert request["allocationPolicy"]["serviceAccount"]["email"] == "auth@example.test"
    assert attempt.auth_role is not None


def test_a_signing_case_without_a_signing_account_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ledger.CampaignError):
        rendered_request(tmp_path, signed=True, authenticated_worker_sa=None)


def test_a_job_name_that_batch_cannot_take_is_refused() -> None:
    name = campaign.job_name_for(SUITE, "aws-cli.9f300cc4d2b1", 2)
    assert name == f"{SUITE}-aws-cli-9f300cc4d2b1-s2"
    with pytest.raises(ledger.CampaignError):
        campaign.job_name_for("s" * 40, "aws-cli.9f300cc4d2b1", 1)
    with pytest.raises(ledger.CampaignError):
        campaign.job_name_for(SUITE, "aws_cli.9f300cc4d2b1", 1)


def test_a_ledger_whose_schema_version_is_unknown_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "campaign.db"
    ledger.open_ledger(str(path), suite=SUITE).close()
    con = sqlite3.connect(path)
    con.execute("UPDATE meta SET schema_version = ?", (ledger.SCHEMA_VERSION + 1,))
    con.commit()
    con.close()
    with pytest.raises(ledger.CampaignError):
        ledger.open_ledger(str(path))
    # Unknown in both directions: a version this code cannot read is not read.
    with pytest.raises(ledger.CampaignError):
        ledger.open_ledger(str(path), readonly=True)


def test_a_superseded_ledger_still_opens_for_reading_and_never_for_writing(
    tmp_path: Path,
) -> None:
    """Bumping the schema must not lock away the campaigns that came before it.

    Every settled ledger in the state directory is schema 1, and `status`,
    `report`, `verify` and `prune` only ask them what happened. The columns
    schema 2 added are projected in as NULL, which is what they mean: a slot
    booked before producer specs named one attempt id and disqualified nothing.
    """
    path = tmp_path / "campaign.db"
    ledger.open_ledger(str(path), suite=SUITE).close()
    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE old AS SELECT group_id, slot, tool, purpose, known_inputs, "
        "awaiting, state, became, recorded_at, settled_at FROM pending;"
        "DROP TABLE pending;"
        "ALTER TABLE old RENAME TO pending;"
        "INSERT INTO pending VALUES ('g1', 1, 's3-fast-list', 'measurement', '{}', "
        "'s3-fast-list.abcdef012345.s1', 'BLOCKED', NULL, '2026-08-17T21:38:32+00:00', NULL);"
        "UPDATE meta SET schema_version = 1;"
    )
    con.commit()
    con.close()

    with pytest.raises(ledger.CampaignError, match="does not migrate"):
        ledger.open_ledger(str(path))
    reading = ledger.open_ledger(str(path), readonly=True)
    slot = ledger.pending_rows(reading)[0]
    assert (slot["producer"], slot["disqualified"]) == (None, None)
    assert slot["awaiting"] == "s3-fast-list.abcdef012345.s1"
    # And the readers that matter can still ask a slot their question.
    assert ledger.slot_owed_reason(reading, slot) == (
        "no attempt in this group produces what it consumes"
    )
    reading.close()


def test_schema_two_attempts_are_read_only_with_replay_null(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    path = tmp_path / "campaign.db"
    con = ledger.open_ledger(str(path), suite=SUITE)
    plan = loaded_plan()
    submit(con, plan, any_case(plan), image_set(tmp_path))
    con.close()
    old = sqlite3.connect(path)
    old.execute("ALTER TABLE attempts DROP COLUMN replay")
    old.execute("UPDATE meta SET schema_version = 2")
    old.commit()
    old.close()

    with pytest.raises(ledger.CampaignError, match="does not migrate"):
        ledger.open_ledger(str(path))
    reading = ledger.open_ledger(str(path), readonly=True)
    assert ledger.Attempt.from_row(ledger.attempt_rows(reading)[0]).replay is None
    reading.close()


def test_a_group_id_is_unique_within_an_accumulating_file(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
) -> None:
    con, plan, case, images = submitted
    minted = ledger.mint_group_id(con)
    submit(con, plan, case, images, group_id=minted)
    assert ledger.mint_group_id(con, "second-launch") == "second-launch"
    with pytest.raises(ledger.CampaignError):
        ledger.mint_group_id(con, minted)
    # The minted form is a timestamp an operator can type, suffixed rather than
    # reused when two launches land in one second.
    assert ledger.mint_group_id(con).startswith(minted.rsplit("-", 1)[0][:9])


def test_retry_leaves_other_groups_and_rate_cases_alone(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    con, plan, case, images = submitted
    mine = submit(con, plan, case, images, group_id="mine")
    sampled = submit(con, plan, plan.cases[1], images, group_id="mine")
    theirs = submit(con, plan, plan.cases[2], images, group_id="theirs")
    for attempt in (mine, sampled, theirs):
        ledger.set_state(con, attempt.attempt_id, "FAILED", "settled failure")
    con.execute("UPDATE attempts SET statistic='rate' WHERE attempt_id=?", (sampled.attempt_id,))
    retried: list[str] = []

    def observe(con: sqlite3.Connection, row: sqlite3.Row, **kwargs: object) -> ledger.Attempt:
        retried.append(row["attempt_id"])
        return mine

    monkeypatch.setattr(gcp_batch, "retry_attempt", observe)
    monkeypatch.setattr(gcp_batch, "load_image_set", lambda *a, **k: images)
    gcp_batch.cmd_retry(
        cast(
            argparse.Namespace,
            SimpleNamespace(
                state=str(tmp_path / "campaign.db"),
                group="mine",
                results_bucket="results",
                image_set="unused",
                **vars(_provider_namespace()),
            ),
        )
    )
    assert retried == [mine.attempt_id]


def test_one_rows_retry_refusal_does_not_abort_the_sweep(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first live sweep died on a case whose later ordinal had succeeded,
    leaving a preempted sibling behind it unretried — a refusal answers one
    row, never the rows after it."""
    con, plan, case, images = submitted
    answered = submit(con, plan, case, images, group_id="mine")
    preempted = submit(con, plan, plan.cases[1], images, group_id="mine")
    for attempt in (answered, preempted):
        ledger.set_state(con, attempt.attempt_id, "FAILED", "spot reclaimed the machine")
    retried: list[str] = []

    def observe(con: sqlite3.Connection, row: sqlite3.Row, **kwargs: object) -> ledger.Attempt:
        if row["attempt_id"] == answered.attempt_id:
            raise ledger.CampaignError("already has a successful attempt")
        retried.append(row["attempt_id"])
        return preempted

    monkeypatch.setattr(gcp_batch, "retry_attempt", observe)
    monkeypatch.setattr(gcp_batch, "load_image_set", lambda *a, **k: images)
    gcp_batch.cmd_retry(
        cast(
            argparse.Namespace,
            SimpleNamespace(
                state=str(tmp_path / "campaign.db"),
                group="mine",
                results_bucket="results",
                image_set="unused",
                **vars(_provider_namespace()),
            ),
        )
    )
    assert retried == [preempted.attempt_id]


def test_retry_uses_only_a_cases_latest_attempt_and_never_duplicates_a_live_retry(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One case is one owed measurement, however many failed ordinals it keeps.

    Retrying every historical failure creates parallel duplicates. A live latest
    ordinal also means the older failure already has its retry.
    """
    con, plan, case, images = submitted
    first = submit(con, plan, case, images, group_id="mine")
    ledger.set_state(con, first.attempt_id, "FAILED", "spot reclaimed the machine")
    latest_failed = submit(con, plan, case, images, group_id="mine", repeat=True)
    ledger.set_state(con, latest_failed.attempt_id, "FAILED", "spot reclaimed it again")

    other = plan.cases[1]
    older_failure = submit(con, plan, other, images, group_id="mine")
    ledger.set_state(con, older_failure.attempt_id, "FAILED", "spot reclaimed the machine")
    live_retry = submit(con, plan, other, images, group_id="mine", repeat=True)

    retried: list[str] = []

    def observe(con: sqlite3.Connection, row: sqlite3.Row, **kwargs: object) -> ledger.Attempt:
        retried.append(row["attempt_id"])
        return latest_failed

    monkeypatch.setattr(gcp_batch, "retry_attempt", observe)
    monkeypatch.setattr(gcp_batch, "load_image_set", lambda *a, **k: images)
    gcp_batch.cmd_retry(
        cast(
            argparse.Namespace,
            SimpleNamespace(
                state=str(tmp_path / "campaign.db"),
                group="mine",
                results_bucket="results",
                image_set="unused",
                **vars(_provider_namespace()),
            ),
        )
    )

    assert retried == [latest_failed.attempt_id]
    assert live_retry.attempt_id not in retried


def _provider_namespace() -> SimpleNamespace:
    return SimpleNamespace(
        project="p",
        location="us-east1",
        anonymous_worker_sa="anon@example.test",
        authenticated_worker_sa="auth@example.test",
        network=None,
        subnetwork=None,
        zone=None,
        provisioning="SPOT",
        secret_resource=AUTH_SECRET,
    )


def test_a_retry_that_would_change_the_frozen_request_is_refused(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet], tmp_path: Path
) -> None:
    """A retry re-runs an attempt; changing the image set is a new campaign."""
    con, plan, case, images = submitted
    attempt = submit(con, plan, case, images)
    ledger.set_state(con, attempt.attempt_id, "FAILED", "settled failure")
    row = con.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt.attempt_id,)).fetchone()

    moved = image_set_document()
    tools = cast(dict[str, dict[str, str]], moved["tools"])
    tools[case.tool]["tool_version"] = "2.0"
    with pytest.raises(ledger.CampaignError, match="new campaign, not a retry"):
        gcp_batch.retry_attempt(
            con,
            row,
            suite=SUITE,
            image_set=image_set(tmp_path / "moved", moved),
            results_bucket="results",
            options=options(),
        )


def test_a_retry_replays_the_deadline_its_ledger_was_frozen_under(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet],
) -> None:
    """The provider deadline is a safety net, and widening it is not a new campaign.

    A fresh launch gets the current flat slack; an in-flight ledger's frozen
    request keeps the figure it was launched with, or every attempt frozen
    before the change would be refused as "a new campaign".
    """
    con, plan, case, images = submitted
    attempt = submit(con, plan, case, images)
    ledger.set_state(con, attempt.attempt_id, "FAILED", "settled failure")
    stored = "SELECT request_json FROM attempts WHERE attempt_id=?"
    frozen = json.loads(con.execute(stored, (attempt.attempt_id,)).fetchone()[0])
    assert gcp_batch.request_max_run_duration(frozen) == (
        f"{attempt.timeout_s + int(options().term_grace) + gcp_batch.DEADLINE_SLACK_S}s"
    )

    # The same row as an older, narrower slack would have frozen it.
    frozen["taskGroups"][0]["taskSpec"]["maxRunDuration"] = "999s"
    con.execute(
        "UPDATE attempts SET request_json=? WHERE attempt_id=?",
        (json.dumps(frozen), attempt.attempt_id),
    )
    row = con.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt.attempt_id,)).fetchone()
    retried = gcp_batch.retry_attempt(
        con, row, suite=SUITE, image_set=images, results_bucket="results", options=options()
    )
    replayed = json.loads(con.execute(stored, (retried.attempt_id,)).fetchone()[0])
    assert gcp_batch.request_max_run_duration(replayed) == "999s"


def test_accept_failure_records_which_failure_was_accepted(
    submitted: tuple[sqlite3.Connection, Plan, Case, campaign.ImageSet], tmp_path: Path
) -> None:
    con, plan, case, images = submitted
    attempt = submit(con, plan, case, images)
    ledger.set_state(con, attempt.attempt_id, "NOT_CREATED", "Forbidden: no quota")
    con.close()

    gcp_batch.cmd_accept_failure(
        cast(
            argparse.Namespace,
            SimpleNamespace(
                state=str(tmp_path / "campaign.db"), attempt=attempt.attempt_id, slot=None
            ),
        )
    )
    reopened = ledger.open_ledger(str(tmp_path / "campaign.db"), readonly=True)
    row = reopened.execute("SELECT state, state_detail FROM attempts").fetchone()
    assert row["state"] == "ACCEPTED"
    assert "NOT_CREATED" in row["state_detail"] and "no quota" in row["state_detail"]


def test_cancel_and_prune_refuse_to_run_over_a_whole_file() -> None:
    """An unscoped delete over an accumulating file is the one mistake with no undo."""
    for verb in ("cancel", "prune", "retry"):
        with pytest.raises(SystemExit):
            campaign.parse_args([verb])


def test_an_image_set_without_slices_cannot_identify_a_case(tmp_path: Path) -> None:
    document = image_set_document()
    tools = cast(dict[str, dict[str, str]], document["tools"])
    del tools["aws-cli"]["tool_slice_sha256"]
    with pytest.raises(ledger.CampaignError):
        image_set(tmp_path, document)

    disagreeing = image_set_document()
    tools = cast(dict[str, dict[str, str]], disagreeing["tools"])
    tools["aws-cli"]["platform_sha256"] = "1" * 64
    with pytest.raises(ledger.CampaignError):
        image_set(tmp_path / "other", disagreeing)


HINTED = """
spec_version: 2
bucket: b
region: us-east-1
defaults:
  reps: 1
  timeout_s: 3600
  vcpus: 2
  memory_gb: 8
tools:
  s3-fast-list:
    cases:
      - {mode: list-hinted, concurrency: 8, segments: 16}
"""


def hinted_capsule() -> Any:
    """The real s3-fast-list capsule, untouched.

    The row states `segments`, the axis the capsule declares `Stated`, and the
    hinted mode carries it into the `ks-split` its own attempt runs inline. The
    chain, the modes and the artifact validators all stay the capsule's, so these
    tests still fail when its `REQUIRES` moves.
    """
    return bench.load_capsule("s3-fast-list")


def hinted_plan(tmp_path: Path, body: str = HINTED, *, tools: tuple[str, ...] = ()) -> Plan:
    """A plan asking for the one shipped mode with a declared prerequisite chain.

    Loaded against the real capsule, so the arithmetic below is a drift guard on
    `s3-fast-list`'s own `REQUIRES` rather than on a fixture repeating it.
    """
    path = tmp_path / "b.yaml"
    path.write_text(body, encoding="utf-8")
    return Plan.load(
        path,
        default_modes={},
        instances={(2, 8): "n4-standard-2"},
        heap=bench.HeapConfig(percent=75),
        adapters={
            "s3-fast-list": hinted_capsule(),
            **{tool: bench.load_capsule(tool) for tool in tools},
        },
    )


def test_the_suite_filter_quotes_its_value() -> None:
    class Client:
        def list_jobs(self, *, request: dict[str, str], **_kwargs: object) -> list[batch_v1.Job]:
            assert request["filter"] == 'labels.suite="c-2026-08-17-x"'
            return []

    batch_client.list_job_states(
        "p",
        "us-east1",
        "c-2026-08-17-x",
        client=Client(),  # type: ignore[arg-type]
    )


def test_cancel_is_idempotent_after_provider_deletion() -> None:
    class Client:
        def delete_job(self, **_kwargs: object) -> None:
            raise NotFound("already deleted")  # type: ignore[no-untyped-call]

    batch_client.cancel_job(
        "p",
        "us-east1",
        "gone",
        client=Client(),  # type: ignore[arg-type]
    )


class Evidence:
    """The results bucket, as much of it as a settling preparation is read from."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def publish(self, result_prefix: str, name: str, content: bytes) -> str:
        """Add one file to an attempt's sink, keeping whatever it published before."""
        marker = f"{result_prefix}result.json"
        digest = hashlib.sha256(content).hexdigest()
        published = (
            json.loads(self.objects[marker])["native_manifest"] if marker in self.objects else {}
        )
        self.objects[marker] = json.dumps({"native_manifest": {**published, name: digest}}).encode()
        self.objects[f"{result_prefix}native/{name}"] = content
        return digest

    def download(self, uri: str) -> bytes:
        return self.objects[uri]


SWEEP = """
spec_version: 2
bucket: b
region: us-east-1
defaults:
  reps: 1
  timeout_s: 3600
  vcpus: 2
  memory_gb: 8
tools:
  s3-fast-list:
    cases:
      - {mode: list-hinted, concurrency: 8, segments: 8}
      - {mode: list-hinted, concurrency: 8, segments: 16}
      - {mode: list}
"""
"""Two hinted cells and the unhinted arm they can be paid by — with the consumers
written first, because plan row order is exactly what must not decide this."""


def hinted_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    body: str = HINTED,
    con: sqlite3.Connection | None = None,
    group_id: str = "g20260817-000000",
    tools: tuple[str, ...] = (),
) -> sqlite3.Connection:
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    plan = hinted_plan(tmp_path, body, tools=tools)
    con = con or ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
    launch = campaign.Launch(con, SUITE, group_id, plan, image_set(tmp_path), "results", options())
    launch.run(campaign.expand_launch(plan.cases, plan.adapters))
    return con


def test_a_declared_chain_expands_into_one_preparation_and_one_slot(tmp_path: Path) -> None:
    """`list-hinted` requires `list`, and the split it also needs books nothing:
    an inline setup exec runs inside the measurement's own attempt."""
    plan = hinted_plan(tmp_path)
    steps = campaign.expand_launch(plan.cases, plan.adapters)

    assert [(step.case.mode, step.case.purpose, step.waits_for) for step in steps] == [
        ("list", "preparation", None),
        ("list-hinted", "measurement", 0),
    ]
    rendered = campaign.render_launch(
        steps,
        suite=SUITE,
        group_id="dry-run",
        plan=plan,
        image_set=image_set(tmp_path),
        results_bucket="results",
        options=options(),
    )
    assert len(rendered) == 2
    assert rendered[1].startswith("slot dry-run/1 s3-fast-list list-hinted measurement awaiting ")


def test_a_preparation_is_identified_by_content_and_not_by_the_consumer(tmp_path: Path) -> None:
    """It answers "do we already have this artifact?", so the box and the role stay out."""
    plan = hinted_plan(tmp_path)
    (preparation, _) = campaign.expand_launch(plan.cases, plan.adapters)
    images = image_set(tmp_path)
    minted, inputs = campaign.case_identity(
        preparation.case,
        auth_role=None,
        target_bucket=plan.bucket,
        target_region=plan.region,
        location="us-east1",
        tool_slice=images.image_for("s3-fast-list")["tool_slice_sha256"],
        platform=PLATFORM,
    )

    environment = json.loads(inputs)["environment"]
    assert set(environment) == {"target_bucket", "target_region", "target_prefix"}
    # The prerequisite runs the capsule's own mode at the capsule's own config:
    # the consumer's concurrency 8 is an axis of the hinted listing, not of this.
    assert json.loads(inputs)["config"] == {"mode": "list"}
    # A bigger box produces the same hints, so it is the same preparation.
    on_a_bigger_box = replace(
        preparation.case, resources=replace(preparation.case.resources, vcpus=4, memory_gb=16)
    )
    assert (
        campaign.case_identity(
            on_a_bigger_box,
            auth_role="fixture-role",
            target_bucket=plan.bucket,
            target_region=plan.region,
            location="europe-west1",
            tool_slice=images.image_for("s3-fast-list")["tool_slice_sha256"],
            platform=PLATFORM,
        )[0]
        == minted
    )


def test_a_settled_preparation_resolves_the_measurement_that_waited_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Digest the artifact, mint the identity that was waiting on it, submit."""
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    assert [row["state"] for row in ledger.pending_rows(con)] == ["BLOCKED"]

    keyspace = evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")
    # A second file in the same sink, which is what a listing publishing its
    # product lands beside its key distribution: the chain binds the artifact
    # `REQUIRES` named, not the one the sink happens to hold.
    evidence.publish(listing.result_prefix, "listing.parquet", b"PAR1" * 64)
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)

    hinted = ledger.Attempt.from_row(attempt_row(con, "list-hinted"))
    slot = ledger.pending_rows(con)[0]
    assert (slot["state"], slot["became"]) == ("RESOLVED", hinted.attempt_id)
    # The measurement consumes the key distribution directly: the cut points it
    # lists under are made by its own inline setup exec, so no second attempt
    # stands between the listing and the hinted run.
    assert (hinted.input_artifact_sha256, hinted.produced_by) == (keyspace, listing.attempt_id)
    # What the worker is told to stage, and what it must digest to before use.
    request = json.loads(
        con.execute(
            "SELECT request_json FROM attempts WHERE attempt_id=?", (hinted.attempt_id,)
        ).fetchone()["request_json"]
    )
    assert gcp_batch.request_argument(request, "--input-artifact") == (
        f"{listing.result_prefix}native/keyspace.ks"
    )
    assert gcp_batch.request_argument(request, "--input-artifact-sha256") == keyspace


def test_an_artifact_is_validated_against_the_mode_that_produced_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A capsule with two producers has two structures, and neither check reads
    the other's file: the validator is looked up by producing mode, and a mode
    with no entry has nothing structural to say."""
    evidence = Evidence()
    # An empty first cut point: a full-range serial scan beside every segment.
    evidence.publish("gs://results/prep/", "hints.input", b"\nz/\n")
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    uri = "gs://results/prep/native/hints.input"
    with pytest.raises(ledger.CampaignError, match="first cut point is empty"):
        campaign.validate_artifact("s3-fast-list", "ks-split", uri)
    # The same bytes under the mode that publishes a key distribution: the capsule
    # declares no check for it, so there is nothing to refuse.
    campaign.validate_artifact("s3-fast-list", "list", uri)


def test_a_preparation_with_no_consumable_artifact_fails_and_abandons_what_awaited_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A preparation whose sink does not hold the named artifact must not resolve
    the measurement waiting on it — and the slot survives the failure, because a
    retry may still pay it.

    One file under a plausible name is the case a count could never catch: the
    listing published something, and it is not the key distribution the hinted
    run is compiled against.
    """
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "listing.parquet", b"PAR1")
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)

    row = con.execute(
        "SELECT state, state_detail FROM attempts WHERE attempt_id=?", (listing.attempt_id,)
    ).fetchone()
    assert row["state"] == "FAILED" and "keyspace.ks" in row["state_detail"]
    assert ledger.pending_rows(con)[0]["state"] == "BLOCKED"

    ledger.set_state(con, listing.attempt_id, "ACCEPTED", "accepted FAILED")
    campaign.settle_dependents(con, listing, "ACCEPTED", suite=SUITE)
    assert ledger.pending_rows(con)[0]["state"] == "ABANDONED"


def test_a_preparation_another_launch_made_is_bound_only_when_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reuse is free within a launch and a decision across them: the corpus moves."""
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    keyspace = evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")

    plan = hinted_plan(tmp_path)
    steps = campaign.expand_launch(plan.cases, plan.adapters)
    again = campaign.Launch(
        con, SUITE, "g20260817-000001", plan, image_set(tmp_path), "results", options()
    )
    with pytest.raises(ledger.CampaignError, match="reusing a preparation across launches"):
        again.run(steps)

    reusing = campaign.Launch(
        con,
        SUITE,
        "g20260817-000002",
        plan,
        image_set(tmp_path),
        "results",
        options(),
        reuse_preparations=True,
    )
    reusing.run(steps)
    # No second listing was submitted, and the measurement it unblocks is an
    # attempt rather than a slot: its identity is complete the moment the digest
    # is known.
    assert len(ledger.attempt_rows(con, case_id=listing.case_id)) == 1
    hinted = ledger.Attempt.from_row(attempt_row(con, "list-hinted", group_id="g20260817-000002"))
    assert (hinted.input_artifact_sha256, hinted.produced_by) == (keyspace, listing.attempt_id)


def test_a_managed_runtime_job_names_its_heap_variable_once_and_the_worker_takes_it(
    tmp_path: Path,
) -> None:
    """The seam this closed: the plan rendered the heap variable into `--case-env`
    while the capsule rendered it too, and the worker refuses two sources for one
    key — so every attempt of the JVM subject (the retired Java Swath, where this
    was found) died before its subject started. s3p's V8 heap is the managed
    runtime on the roster today.
    """
    plan = loaded_plan()
    case = next(c for c in plan.cases if c.tool == "s3p")
    images = image_set(tmp_path)
    _, _, build = campaign.planned_attempt(case, context(plan, case, images))
    _, request = build(1)
    subject = json.loads(request)["taskGroups"][0]["taskSpec"]["runnables"][-1]
    argv = subject["container"]["commands"]

    args = measure.parse_args(argv)
    # The capsule the image would carry, read from the tree it is built from.
    command, functional_env = adapters.compile_command(
        adapters.adapter_dir_for(args.tool, str(ROOT / "tools")),
        args.tool,
        mode=args.mode,
        bucket=args.bucket,
        region=args.region,
        prefix=args.prefix,
        signed=args.auth_role is not None,
        config=json.loads(args.config),
        sink_dir=str(tmp_path / "native"),
        artifact_path="",
        visible_memory_gb=float(args.container_memory_gb or args.memory_gb),
        heap_percent=HEAP_PERCENT,
    )
    assert measure.validate_environment_inputs(functional_env) is None
    assert functional_env["NODE_OPTIONS"].startswith("--max-old-space-size=")
    # The subject's whole environment, assembled as the worker assembles it: the
    # share reaches the runtime once, from the capsule that knows the flag.
    env = {
        **measure.SUBJECT_ENV,
        "AWS_REGION": args.region,
        "AWS_DEFAULT_REGION": args.region,
        **functional_env,
    }
    assert [name for name in env if "NODE" in name] == ["NODE_OPTIONS"]
    assert not [token for token in (*argv, *command) if "max-old-space-size" in token]


def test_a_slot_resolves_once_however_many_passes_see_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two passes over one settled preparation must not submit one measurement twice."""
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")
    stale = ledger.blocked_slots(con, listing.group_id)[0]

    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)
    hinted = ledger.Attempt.from_row(attempt_row(con, "list-hinted"))

    # The row a concurrent pass read before this one claimed the slot.
    inbound = campaign.Inbound(
        artifact_sha256=hinted.input_artifact_sha256,
        produced_by=listing.attempt_id,
        artifact_uri=f"{listing.result_prefix}native/keyspace.ks",
    )
    assert campaign.resolve_slot(con, stale, inbound, suite=SUITE) is None
    assert [row["attempt_id"] for row in ledger.attempt_rows(con, case_id=hinted.case_id)] == [
        hinted.attempt_id
    ]


def test_a_slot_whose_submission_never_landed_is_finished_by_the_next_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A provider call that raises must not wedge the slot it was claimed for.

    The claim is written with the attempt it names, so the next pass finishes it
    from the row rather than finding a claim nothing can redeem — the failure
    mode a claim written before the journal had, silently and forever.
    """
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")

    def unreachable(*args: object, **kwargs: object) -> tuple[str, str]:
        raise ledger.CampaignError("the provider is unreachable")

    monkeypatch.setattr(batch_client, "ensure_job", unreachable)
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)

    hinted = ledger.Attempt.from_row(attempt_row(con, "list-hinted"))
    slot = con.execute("SELECT * FROM pending WHERE group_id=?", (listing.group_id,)).fetchone()
    # Intent is durable and the slot names it: the row is the campaign's, and
    # chasing an unresolved provider call is what `poll` does.
    assert (slot["state"], slot["became"]) == ("BLOCKED", hinted.attempt_id)
    assert attempt_row(con, "list-hinted")["state"] == "SUBMITTING"

    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    campaign.resolve_blocked_slots(con, listing.group_id, suite=SUITE)

    slot = con.execute("SELECT * FROM pending WHERE group_id=?", (listing.group_id,)).fetchone()
    assert (slot["state"], slot["became"]) == ("RESOLVED", hinted.attempt_id)
    # Finished, not re-run: one measurement, one attempt, whatever a pass saw.
    assert [row["attempt_id"] for row in ledger.attempt_rows(con, case_id=hinted.case_id)] == [
        hinted.attempt_id
    ]


def test_a_slot_whose_attempt_was_never_journaled_keeps_no_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other half of the same invariant: no row, no claim.

    A claim is written inside the journaling transaction, so a failure before the
    row exists rolls the claim back with it and the slot stays plainly owed.
    """
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")

    def unrenderable(*args: object, **kwargs: object) -> dict[str, object]:
        raise ledger.CampaignError("the request cannot be rendered")

    monkeypatch.setattr(gcp_batch, "render_batch_job", unrenderable)
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)

    slot = con.execute("SELECT * FROM pending WHERE group_id=?", (listing.group_id,)).fetchone()
    assert (slot["state"], slot["became"]) == ("BLOCKED", None)
    assert con.execute("SELECT count(*) FROM attempts").fetchone()[0] == 1

    monkeypatch.undo()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    campaign.resolve_blocked_slots(con, listing.group_id, suite=SUITE)

    hinted = ledger.Attempt.from_row(attempt_row(con, "list-hinted"))
    slot = con.execute("SELECT * FROM pending WHERE group_id=?", (listing.group_id,)).fetchone()
    assert (slot["state"], slot["became"]) == ("RESOLVED", hinted.attempt_id)


def test_a_slot_whose_case_was_already_prepared_binds_it_rather_than_deadlocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ledger refuses a second attempt of a settled success, so the slot must
    bind the one that exists — a repeat of the listing produces the same hints."""
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)
    hinted = ledger.Attempt.from_row(attempt_row(con, "list-hinted"))
    ledger.set_state(con, hinted.attempt_id, "SUCCEEDED")

    plan = hinted_plan(tmp_path)
    again = campaign.Launch(
        con,
        SUITE,
        "g20260817-000001",
        plan,
        image_set(tmp_path),
        "results",
        options(),
        repeat=True,
    )
    again.run(campaign.expand_launch(plan.cases, plan.adapters))
    repeated = ledger.Attempt.from_row(attempt_row(con, "list", group_id="g20260817-000001"))
    evidence.publish(repeated.result_prefix, "keyspace.ks", b"a/\nb/\n")
    ledger.set_state(con, repeated.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, repeated, "SUCCEEDED", suite=SUITE)

    slot = ledger.pending_rows(con, group_id="g20260817-000001")[0]
    assert (slot["state"], slot["became"]) == ("RESOLVED", hinted.attempt_id)
    # No second attempt of a case that has already succeeded: the slot bound the
    # one that exists rather than asking the ledger for a run it refuses.
    assert len(ledger.attempt_rows(con, case_id=hinted.case_id)) == 1


def test_skip_measured_binds_an_existing_success_instead_of_refusing_the_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan file that grows over many sessions must be resubmittable whole:
    a case already measured (in any group) is skipped, not a refusal that
    aborts every row after it."""
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    plan = loaded_plan()
    case = any_case(plan)
    images = image_set(tmp_path)
    con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
    first = submit(con, plan, case, images, group_id="g1")
    ledger.set_state(con, first.attempt_id, "SUCCEEDED")

    launch = campaign.Launch(
        con, SUITE, "g2", plan, images, "results", options(), skip_measured=True
    )
    launch.run(campaign.expand_launch([case], plan.adapters))

    # No second attempt of the same case -- the launch bound the one that
    # exists, exactly as a slot would, rather than raising.
    assert [row["attempt_id"] for row in ledger.attempt_rows(con, case_id=first.case_id)] == [
        first.attempt_id
    ]


def test_skip_measured_and_repeat_are_refused_together(tmp_path: Path) -> None:
    """--repeat forces a new attempt; --skip-measured avoids one. Contradictory
    intents, refused before either does anything."""
    args = argparse.Namespace(
        repeat=True,
        skip_measured=True,
        suite=SUITE,
        plan=str(PLAN_PATH),
        state=str(tmp_path / "campaign.db"),
    )
    with pytest.raises(ledger.CampaignError, match="pick one"):
        campaign.cmd_submit(args)


def attempt_row(
    con: sqlite3.Connection,
    mode: str,
    *,
    group_id: str = "g20260817-000000",
    tool: str = "s3-fast-list",
) -> sqlite3.Row:
    row = con.execute(
        "SELECT * FROM attempts WHERE mode=? AND group_id=? AND tool=? "
        "ORDER BY attempt DESC LIMIT 1",
        (mode, group_id, tool),
    ).fetchone()
    assert row is not None, f"no {tool} {mode} attempt in {group_id}"
    return cast(sqlite3.Row, row)


def test_a_retry_pays_the_slot_its_failed_producer_left_owed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slot survives its producer's failure so that a retry can still pay it —
    which is what `settle_dependents` promises and what nominating one attempt id
    cannot deliver: the retry settles under a new ordinal the slot never named.
    """
    con = hinted_launch(tmp_path, monkeypatch)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    failed = attempt_row(con, "list")
    ledger.set_state(con, failed["attempt_id"], "FAILED", "preempted")
    campaign.settle_dependents(con, ledger.Attempt.from_row(failed), "FAILED", suite=SUITE)
    assert ledger.pending_rows(con)[0]["state"] == "BLOCKED"

    replacement = gcp_batch.retry_attempt(
        con,
        failed,
        suite=SUITE,
        image_set=image_set(tmp_path),
        results_bucket="results",
        options=options(),
    )
    keyspace = evidence.publish(replacement.result_prefix, "keyspace.ks", b"a/\nb/\n")
    ledger.set_state(con, replacement.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, replacement, "SUCCEEDED", suite=SUITE)

    hinted = ledger.Attempt.from_row(attempt_row(con, "list-hinted"))
    slot = ledger.pending_rows(con)[0]
    assert (slot["state"], slot["became"]) == ("RESOLVED", hinted.attempt_id)
    assert (hinted.input_artifact_sha256, hinted.produced_by) == (
        keyspace,
        replacement.attempt_id,
    )


def test_a_sweep_binds_the_measurement_arm_and_lists_the_bucket_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The unhinted arm publishes exactly the artifact the hinted chain needs, so
    no standalone preparation is minted and both cells of the sweep bind that one
    producer — one corpus snapshot, one listing, and a measurement is still a
    measurement.
    """
    plan = hinted_plan(tmp_path, SWEEP)
    steps = campaign.expand_launch(plan.cases, plan.adapters)
    # The producer runs first though the plan writes it last: a launch dying
    # between booking a slot and journaling its candidate must not leave a slot
    # nothing in its group can pay.
    assert [(step.case.mode, step.case.purpose, step.waits_for) for step in steps] == [
        ("list", "measurement", None),
        ("list-hinted", "measurement", 0),
        ("list-hinted", "measurement", 0),
    ]

    con = hinted_launch(tmp_path, monkeypatch, body=SWEEP)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    keyspace = evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)

    slots = ledger.pending_rows(con)
    assert [slot["state"] for slot in slots] == ["RESOLVED", "RESOLVED"]
    hinted = [ledger.Attempt.from_row(row) for row in ledger.attempt_rows(con)][1:]
    assert {attempt.produced_by for attempt in hinted} == {listing.attempt_id}
    assert {attempt.input_artifact_sha256 for attempt in hinted} == {keyspace}
    # The producer was measured, not prepared: its purpose and its state are
    # untouched by having also paid two slots.
    assert (listing.purpose, attempt_row(con, "list")["state"]) == ("measurement", "SUCCEEDED")


def test_a_slot_is_not_paid_by_a_producer_from_another_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unscoped spec would bind an earlier launch's hours-old bytes silently,
    which is the decision `--reuse-preparations` exists to force an operator to
    make. So the match carries the slot's own group, and the later launch waits
    for its own preparation.
    """
    con = hinted_launch(tmp_path, monkeypatch, body=SWEEP, group_id="g20260817-000000")
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "keyspace.ks", b"a/\nb/\n")
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)

    hinted_launch(tmp_path, monkeypatch, con=con, group_id="g20260817-000001")
    campaign.resolve_blocked_slots(con, "g20260817-000001", suite=SUITE)
    later = ledger.pending_rows(con, group_id="g20260817-000001")[0]
    assert later["state"] == "BLOCKED"
    # Nothing is owed: its own preparation is live, so it is waiting rather than
    # unsatisfiable.
    assert ledger.slot_owed_reason(con, later) is None

    own = ledger.Attempt.from_row(attempt_row(con, "list", group_id="g20260817-000001"))
    assert own.purpose == "preparation"
    evidence.publish(own.result_prefix, "keyspace.ks", b"c/\nd/\n")
    ledger.set_state(con, own.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, own, "SUCCEEDED", suite=SUITE)
    paid = ledger.pending_rows(con, group_id="g20260817-000001")[0]
    assert paid["state"] == "RESOLVED"
    assert (
        ledger.Attempt.from_row(
            attempt_row(con, "list-hinted", group_id="g20260817-000001")
        ).produced_by
        == own.attempt_id
    )


def test_a_succeeded_producer_that_published_nothing_usable_leaves_the_slot_loudly_owed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A measurement's timing number is honest whatever its sink holds, so an
    unusable artifact disqualifies the candidate against the slot and never flips
    the producer to FAILED. What must not happen is the slot blocking quietly
    forever: with every candidate settled and none usable, it says so.
    """
    con = hinted_launch(tmp_path, monkeypatch, body=SWEEP)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "listing.parquet", b"PAR1")
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)

    settled = attempt_row(con, "list")
    assert (settled["state"], settled["state_detail"]) == ("SUCCEEDED", None)
    slots = ledger.pending_rows(con)
    assert [slot["state"] for slot in slots] == ["BLOCKED", "BLOCKED"]
    for slot in slots:
        assert listing.attempt_id in json.loads(slot["disqualified"])
        reason = ledger.slot_owed_reason(con, slot)
        assert reason is not None and "keyspace.ks" in reason
    assert report.slot_note(con, slots[0]).count("UNSATISFIABLE") == 1

    campaign.cmd_status(
        argparse.Namespace(state=str(tmp_path / "campaign.db"), group=None, case=None)
    )
    assert capsys.readouterr().out.count("OWED, nothing can pay it") == 2


REPEATED = """
spec_version: 2
bucket: b
region: us-east-1
defaults:
  reps: 2
  timeout_s: 3600
  vcpus: 2
  memory_gb: 8
tools:
  s3-fast-list:
    cases:
      - {mode: list-hinted, concurrency: 8, segments: 16}
      - {mode: list}
"""
"""Two attempts of one producer shape, so exhaustion is a question with an
answer other than "the one attempt someone named"."""


UNRELATED = """
spec_version: 2
bucket: b
region: us-east-1
defaults:
  reps: 1
  timeout_s: 3600
  vcpus: 2
  memory_gb: 8
tools:
  s3-fast-list:
    cases:
      - {mode: list-hinted, concurrency: 8, segments: 8}
      - {mode: list-hinted, concurrency: 8, segments: 16}
      - {mode: list}
  aws-cli:
    cases:
      - {mode: s3api-v2-text}
"""
"""One launch holding a hinted chain and a subject with nothing to do with it —
a group is what went out together, not what depends on what."""


def test_accepting_an_unrelated_failure_leaves_an_owed_slot_owed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Abandoning is the deliberate step an owed slot exists to force.

    A group holds slots owed by shapes the accepted attempt is not one of. If
    `accept-failure` swept those too, an operator declaring `aws-cli`'s failure
    final would silently declare s3-fast-list's hinted arm absent in the same
    call — taking the decision the slot went loud in order to ask for.
    """
    con = hinted_launch(tmp_path, monkeypatch, body=UNRELATED, tools=("aws-cli",))
    state = str(tmp_path / "campaign.db")
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)

    # The hinted slots' only candidate succeeds and publishes no `.ks`, so they
    # are owed with nothing left that could pay them.
    listing = ledger.Attempt.from_row(attempt_row(con, "list"))
    evidence.publish(listing.result_prefix, "listing.parquet", b"PAR1")
    ledger.set_state(con, listing.attempt_id, "SUCCEEDED")
    campaign.settle_dependents(con, listing, "SUCCEEDED", suite=SUITE)
    owed = ledger.pending_rows(con)
    assert [slot["state"] for slot in owed] == ["BLOCKED", "BLOCKED"]
    assert all(ledger.slot_owed_reason(con, slot) is not None for slot in owed)

    unrelated = attempt_row(con, "s3api-v2-text", tool="aws-cli")
    ledger.set_state(con, unrelated["attempt_id"], "FAILED", "preempted")
    gcp_batch.cmd_accept_failure(
        argparse.Namespace(state=state, attempt=unrelated["attempt_id"], slot=None)
    )
    assert [slot["state"] for slot in ledger.pending_rows(con)] == ["BLOCKED", "BLOCKED"]

    # And the deliberate step is available: the producer SUCCEEDED, so there is
    # no failure to accept and the slot is named directly.
    gcp_batch.cmd_accept_failure(
        argparse.Namespace(state=state, attempt=None, slot="g20260817-000000/1")
    )
    assert [slot["state"] for slot in ledger.pending_rows(con)] == ["ABANDONED", "BLOCKED"]


def test_abandoning_a_slot_something_could_still_pay_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--slot` declares a measurement impossible, not merely slow. While its
    producer is still live the slot is waiting, and waiting is not absence."""
    con = hinted_launch(tmp_path, monkeypatch, body=SWEEP)
    state = str(tmp_path / "campaign.db")
    with pytest.raises(ledger.CampaignError, match="can still be paid"):
        gcp_batch.cmd_accept_failure(
            argparse.Namespace(state=state, attempt=None, slot="g20260817-000000/1")
        )
    with pytest.raises(ledger.CampaignError, match="no slot"):
        gcp_batch.cmd_accept_failure(
            argparse.Namespace(state=state, attempt=None, slot="g20260817-000000/9")
        )
    assert [slot["state"] for slot in ledger.pending_rows(con)] == ["BLOCKED", "BLOCKED"]


def test_sibling_slots_bind_one_producer_even_when_they_resolve_on_different_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sweep is an A/B over one corpus snapshot, so its cells must share a producer.

    Two candidates of the producing shape settle, and the two slots resolve on
    two separate passes because the provider refuses the second submission once.
    Ordering candidates by `settled_at` is what makes the late slot bind the
    same listing the early one did — otherwise the later pass is free to pick
    the other attempt, and the sweep compares two listings of a bucket that grew
    in between.

    What this does *not* prove is that the winner cannot move: it is the
    earliest candidate the pass can read, and an unreadable marker disqualifies
    one for that pass only (`model.md` § *What a slot waits for is a shape*).
    """
    con = hinted_launch(tmp_path, monkeypatch, body=REPEATED)
    evidence = Evidence()
    monkeypatch.setattr(gcs, "download_bytes", evidence.download)
    first, second = (
        ledger.Attempt.from_row(row)
        for row in ledger.attempt_rows(con, case_id=attempt_row(con, "list")["case_id"])
    )
    evidence.publish(first.result_prefix, "keyspace.ks", b"a/\nb/\n")
    evidence.publish(second.result_prefix, "keyspace.ks", b"c/\nd/\n")
    ledger.set_state(con, first.attempt_id, "SUCCEEDED")
    ledger.set_state(con, second.attempt_id, "SUCCEEDED")

    # The second slot is held back for one pass, at the seam `resolve_blocked_slots`
    # already treats as "still owed", so the two slots resolve against two
    # separate reads of the candidate set rather than one.
    resolve = campaign.resolve_slot

    def held_back(
        con: sqlite3.Connection, slot: sqlite3.Row, inbound: campaign.Inbound, *, suite: str
    ) -> ledger.Attempt | None:
        if int(slot["slot"]) == 2:
            raise GoogleAPIError("the provider is busy")
        return resolve(con, slot, inbound, suite=suite)

    monkeypatch.setattr(campaign, "resolve_slot", held_back)
    campaign.settle_dependents(con, first, "SUCCEEDED", suite=SUITE)
    assert [slot["state"] for slot in ledger.pending_rows(con)] == ["RESOLVED", "BLOCKED"]

    monkeypatch.setattr(campaign, "resolve_slot", resolve)
    campaign.resolve_blocked_slots(con, "g20260817-000000", suite=SUITE)
    assert [slot["state"] for slot in ledger.pending_rows(con)] == ["RESOLVED", "RESOLVED"]
    hinted = [
        ledger.Attempt.from_row(row)
        for row in ledger.attempt_rows(con)
        if json.loads(row["config"])["mode"] == "list-hinted"
    ]
    assert len(hinted) == 2
    assert {attempt.produced_by for attempt in hinted} == {first.attempt_id}


def test_a_slot_abandons_only_once_every_candidate_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Accepting one failure does not owe the measurement while another attempt of
    the same shape is still live — a slot is owed by a shape, so exhaustion is
    per slot rather than off the attempt id someone accepted."""
    con = hinted_launch(tmp_path, monkeypatch, body=REPEATED)
    state = str(tmp_path / "campaign.db")
    first, second = ledger.attempt_rows(con, case_id=attempt_row(con, "list")["case_id"])
    ledger.set_state(con, first["attempt_id"], "FAILED", "preempted")
    gcp_batch.cmd_accept_failure(
        argparse.Namespace(state=state, attempt=first["attempt_id"], slot=None)
    )
    assert [slot["state"] for slot in ledger.pending_rows(con)] == ["BLOCKED", "BLOCKED"]

    ledger.set_state(con, second["attempt_id"], "FAILED", "preempted")
    gcp_batch.cmd_accept_failure(
        argparse.Namespace(state=state, attempt=second["attempt_id"], slot=None)
    )
    assert [slot["state"] for slot in ledger.pending_rows(con)] == ["ABANDONED", "ABANDONED"]


def _respelled_replay(attempt: ledger.Attempt, **allocation: object) -> ledger.Attempt:
    document = json.loads(attempt.replay or "null")
    document["allocation"].update(allocation)
    return replace(attempt, replay=json.dumps(document, sort_keys=True, separators=(",", ":")))


def test_the_host_cgroup_mount_is_opt_in_and_a_retry_keeps_the_launch_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Off by default; on, only the replay subject gains the read-only bind, the
    case id is the one it would have had, and a retry reads the choice back from
    the frozen request rather than from today's flag, both ways."""
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    images = image_set(tmp_path)
    attempts = {}
    for choice in (False, True):
        con = ledger.open_ledger(str(tmp_path / f"campaign-{choice}.db"), suite=SUITE)
        launch = context(plan, case, images, replay_host_cgroup_mount=choice)
        attempt = campaign.submit_case(con, case, launch)
        row = con.execute(
            "SELECT * FROM attempts WHERE attempt_id=?", (attempt.attempt_id,)
        ).fetchone()
        request = json.loads(row["request_json"])
        stage, initializer, server, subject = request["taskGroups"][0]["taskSpec"]["runnables"]
        mounted = "--volume=/sys/fs/cgroup:/run/s3ls-host-cgroup:ro"
        assert (mounted in subject["container"]["options"]) is choice
        # The worker's signal rides with the bind, on the subject runnable only.
        variables = subject.get("environment", {}).get("variables", {})
        assert variables == ({replay.HOST_EVIDENCE_ENV: "1"} if choice else {})
        assert all(
            replay.HOST_EVIDENCE_ENV not in json.dumps(runnable)
            for runnable in (stage, initializer, server)
        )
        assert gcp_batch.request_host_cgroup_mount(request) is choice
        assert all(
            "/sys/fs/cgroup" not in runnable["container"].get("options", "")
            for runnable in (stage, initializer, server)
        )
        attempts[choice] = attempt
        # A retry under the opposite flag still renders the frozen choice.
        ledger.set_state(con, attempt.attempt_id, "FAILED", "settled failure")
        retried = gcp_batch.retry_attempt(
            con,
            row,
            suite=SUITE,
            image_set=images,
            results_bucket="results",
            options=options(replay_host_cgroup_mount=not choice),
        )
        stored = con.execute(
            "SELECT request_json FROM attempts WHERE attempt_id=?", (retried.attempt_id,)
        ).fetchone()[0]
        assert gcp_batch.request_host_cgroup_mount(json.loads(stored)) is choice
    assert attempts[True].case_id == attempts[False].case_id
    assert attempts[True].attempt_id == attempts[False].attempt_id


@pytest.mark.parametrize("prefetch,window_rows", [(True, "12500"), (False, "0")])
def test_go_renderer_states_only_the_go_flags_the_case_states(
    tmp_path: Path, prefetch: bool, window_rows: str
) -> None:
    """Every flag rendered here was accepted by the released v0.6.0 binary;
    optional controls stay off the argv unless the case states them, so the
    server's own default applies and the identity does not move."""
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    images = image_set(tmp_path)
    launch = context(plan, case, images)
    attempt = campaign.planned_attempt(case, launch)[2](1)[0]

    def server_commands(candidate: ledger.Attempt) -> list[str]:
        request = gcp_batch.render_batch_job(
            candidate, images.image_for(case.tool), suite=SUITE, options=launch.options
        )
        return list(request["taskGroups"][0]["taskSpec"]["runnables"][2]["container"]["commands"])

    plain = server_commands(_respelled_replay(attempt, replay_prefetch=prefetch))
    assert plain[plain.index("--prefetch-window-rows") + 1] == window_rows
    for flag in ("--response-buffer-budget", "--list-index", "--list-index-max-bytes"):
        assert not any(item.startswith(flag) for item in plain)
    stated = server_commands(
        _respelled_replay(
            attempt,
            replay_response_buffer_budget_bytes=1073741824,
            replay_list_index=False,
        )
    )
    assert stated[stated.index("--response-buffer-budget") + 1] == "1073741824"
    # A separate "false" after a Go boolean flag is a positional argument.
    assert "--list-index=false" in stated
    with pytest.raises(ledger.CampaignError, match="malformed resolved replay"):
        server_commands(_respelled_replay(attempt, replay_delimiter_connections=16))


def test_a_java_replay_plan_the_release_binds_is_refused_already_at_load() -> None:
    """The 2026-09 release's own plans never reach render: the freeze refuses them
    at load (benchmark.plan.frozen_binding), naming the same tag."""
    frozen = (
        ROOT
        / "benchmark/plans/campaigns/fourcast-replay/screen-s3-latency"
        / "noaa-nws-fourcastnetgfs-pds.yaml"
    )
    with pytest.raises(bench.PlanError, match=gcp_batch.JAVA_REPLAY_RELEASE_TAG):
        Plan.load(frozen)


@pytest.mark.parametrize("plan_path", [JAVA_RUNNER_CANARY])
def test_a_java_replay_plan_loads_but_is_refused_before_anything_is_launched(
    tmp_path: Path, plan_path: Path
) -> None:
    """Java-era plans the release does not bind, and recorded attempts, stay
    readable at HEAD; launching one would run on a server this harness no longer
    describes, so the render that every submit, dry run and retry goes through
    refuses it and names the tag."""
    plan = Plan.load(plan_path)
    case = plan.cases[0]
    assert case.replay is not None and not case.replay.backend.is_go
    images = image_set(tmp_path)
    with pytest.raises(ledger.CampaignError, match=gcp_batch.JAVA_REPLAY_RELEASE_TAG):
        campaign.planned_attempt(case, context(plan, case, images))[2](1)


def _seekparquet_dataset(root: Path, parts: int = 2) -> str:
    """A dataset shaped like v0.6.0 `sort-fixture` output; returns its manifest digest."""
    (root / "data").mkdir(parents=True)
    entries = []
    for index in range(parts):
        name = f"part-{index:05d}.parquet"
        body = b"seekparquet part %d" % index
        (root / "data" / name).write_bytes(body)
        entries.append(
            {
                "path": f"data/{name}",
                "rows": 1,
                "bytes": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
            }
        )
    raw = json.dumps({"format": "seekparquet", "format_version": 0, "parts": entries}).encode()
    (root / "manifest.json").write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def test_a_seekparquet_fixture_is_staged_manifest_first_with_companions_at_its_root(
    tmp_path: Path,
) -> None:
    attempt, images, options, _ = _fixture_backed_attempt(
        tmp_path, tool="s3-fast-list", mode="list-hinted-fixture"
    )
    document = json.loads(attempt.replay or "null")
    document["backend"].update(
        fixture_uri="gs://fixtures/case/seekparquet/manifest.json", fixture_sha256="d" * 64
    )
    config = json.loads(attempt.config)
    config["hints_file_sha256"] = "c" * 64
    staged = replace(
        attempt,
        replay=json.dumps(document, sort_keys=True, separators=(",", ":")),
        config=json.dumps(config, sort_keys=True, separators=(",", ":")),
    )
    request = gcp_batch.render_batch_job(
        staged, images.image_for("s3-fast-list"), suite=SUITE, options=options
    )
    script = request["taskGroups"][0]["taskSpec"]["runnables"][0]["container"]["commands"][1]
    manifest_check = script.index('[[ "$actual" == ' + "d" * 64)
    # Nothing the manifest names is fetched before its digest is checked.
    assert script.index("--read-paths-from-stdin") > manifest_check
    assert "gcloud storage cp gs://fixtures/case/seekparquet/s3-fast-list-hints.input" in script


def test_the_seekparquet_staging_check_refuses_parts_outside_the_manifest(tmp_path: Path) -> None:
    """The embedded staging script is run, not just rendered."""
    dataset = tmp_path / "dataset"
    _seekparquet_dataset(dataset)

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", gcp_batch.SEEKPARQUET_STAGING_PY, *args],
            capture_output=True,
            text=True,
        )

    listed = run("list", "gs://fixtures/ds/", str(dataset))
    assert listed.stdout.split() == [
        "gs://fixtures/ds/data/part-00000.parquet",
        "gs://fixtures/ds/data/part-00001.parquet",
    ]
    assert run("verify", str(dataset)).returncode == 0
    (dataset / "data" / "part-00001.parquet").write_bytes(b"tampered")
    assert "does not match" in run("verify", str(dataset)).stderr
    (dataset / "data" / "part-00001.parquet").unlink()
    assert "differ from the manifest" in run("verify", str(dataset)).stderr

    # A refreshed snapshot or a sliced part serves rows other than its parts'
    # whole files; staging refuses it before downloading anything it names.
    manifest = json.loads((dataset / "manifest.json").read_text())
    for refreshed in (
        {**manifest, "extensions": {"swath": {"initial_manifest_sha256": "a" * 64}}},
        {**manifest, "parts": [{**manifest["parts"][0], "first_row": 0, "file_rows": 9}]},
    ):
        (dataset / "manifest.json").write_text(json.dumps(refreshed))
        listed = run("list", "gs://fixtures/ds/", str(dataset))
        assert listed.returncode != 0 and listed.stdout == ""
        assert "refused" in listed.stderr


def test_staging_refuses_case_variant_lineage_and_a_symlinked_root(tmp_path: Path) -> None:
    """The staging half of the paired regressions in test_replay."""
    dataset = tmp_path / "dataset"
    _seekparquet_dataset(dataset)

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", gcp_batch.SEEKPARQUET_STAGING_PY, *args],
            capture_output=True,
            text=True,
        )

    link = tmp_path / "link"
    link.symlink_to(dataset, target_is_directory=True)
    for command in (("list", "gs://fixtures/ds/", str(link)), ("verify", str(link))):
        refused = run(*command)
        assert refused.returncode == 1 and "not a directory" in refused.stderr
    manifest = json.loads((dataset / "manifest.json").read_text())
    manifest["extensions"] = {"swath": {"INITIAL_MANIFEST_SHA256": "a" * 64}}
    (dataset / "manifest.json").write_text(json.dumps(manifest))
    for command in (("list", "gs://fixtures/ds/", str(dataset)), ("verify", str(dataset))):
        refused = run(*command)
        assert refused.returncode == 1 and "refreshed snapshot" in refused.stderr


def test_a_go_case_on_an_unapproved_image_is_refused_at_render_time(tmp_path: Path) -> None:
    """Stating Go is a claim about the image: the release's Java image under a Go
    label must not launch."""
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    images = image_set(tmp_path)
    launch = context(plan, case, images)
    attempt = campaign.planned_attempt(case, launch)[2](1)[0]
    document = json.loads(attempt.replay or "null")
    document["backend"]["server_image_uri"] = (
        "ghcr.io/varveio/swath-replay@sha256:"
        "3955f242f25294d3ebc6d63d3cf23e2a2694f7f1c9a5334dc6ec1054b0a69097"
    )
    relabelled = replace(
        attempt, replay=json.dumps(document, sort_keys=True, separators=(",", ":"))
    )
    with pytest.raises(ledger.CampaignError, match="not an approved Go replay image"):
        gcp_batch.render_batch_job(
            relabelled, images.image_for(case.tool), suite=SUITE, options=launch.options
        )


def test_the_go_canary_launches_the_released_go_image_by_digest() -> None:
    plan = Plan.load(REPLAY_CANARY)
    backends = {case.replay.backend for case in plan.cases if case.replay is not None}
    assert len(backends) == 1 and len(plan.cases) == 3
    (backend,) = backends
    assert backend.is_go
    assert backend.server_image_uri == (
        "ghcr.io/varveio/swath-replay@sha256:"
        "47009ce38b4e375849c27260c679a1842fc37527370d027c31b6edfe95e97b0d"
    )
    assert backend.latency_deadlines_ms is None
    assert all(case.purpose == "canary" for case in plan.cases)


GO_SCREEN = (
    ROOT / "benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml"
)
GO_SCREEN_SHARDS = "ac08e1bcaca29450c1ea1b553d5da30760580bc99abce7715755ad6a67bcae54"
GO_SCREEN_HINTS = "8b67bead165e9e88644f74ddc5c690e0879235cfaf5384d569e51a632a635773"
SERIAL_BOX = ("n4-highcpu-4", 2, 2, 1, 4)
WIDE_BOX = ("n4-highcpu-8", 8, 2, 4, 4)
# (tool, mode, width, the rest of the stated config, signs, box): every cell.
GO_SCREEN_MATRIX = {
    ("aws-cli", "s3api-v2-text", None, (), False, SERIAL_BOX),
    ("minio-mc", "recursive-json", None, (), False, SERIAL_BOX),
    ("s3kor", "list", None, (), True, SERIAL_BOX),
    ("rclone", "recursive-fastlist", None, (), False, SERIAL_BOX),
    ("s5cmd", "recursive-with-dirs", None, (), False, SERIAL_BOX),
    ("s3-fast-list", "list", None, (), False, SERIAL_BOX),
    ("ps3", "list", 256, (("prefix_count", 500),), True, WIDE_BOX),
    ("ps3", "list", 256, (("prefix_count", 5000),), True, WIDE_BOX),
    ("rclone", "recursive-walk", 8, (), False, WIDE_BOX),
    ("rclone", "recursive-walk", 64, (), False, WIDE_BOX),
    ("s7cmd", "recursive-tsv-nosort", 16, (("parallel_depth", 2),), False, WIDE_BOX),
    ("s7cmd", "recursive-tsv-nosort", 64, (("parallel_depth", 2),), False, WIDE_BOX),
    ("s3p", "ls-raw", 16, (), True, WIDE_BOX),
    ("s3p", "ls-raw", 100, (), True, WIDE_BOX),
    (
        "s5cmd",
        "fanout-fixture-with-dirs",
        64,
        (("shard_file_sha256", GO_SCREEN_SHARDS),),
        False,
        WIDE_BOX,
    ),
    (
        "s5cmd",
        "fanout-fixture-with-dirs",
        256,
        (("shard_file_sha256", GO_SCREEN_SHARDS),),
        False,
        WIDE_BOX,
    ),
    (
        "s3-fast-list",
        "list-hinted-fixture",
        16,
        (("hints_file_sha256", GO_SCREEN_HINTS), ("segments", 1000)),
        False,
        WIDE_BOX,
    ),
    (
        "s3-fast-list",
        "list-hinted-fixture",
        100,
        (("hints_file_sha256", GO_SCREEN_HINTS), ("segments", 1000)),
        False,
        WIDE_BOX,
    ),
    ("swath", "list-tsv", 16, (), False, WIDE_BOX),
    ("swath", "list-tsv", 64, (), False, WIDE_BOX),
}


def _go_screen_cell(case: Case) -> tuple[object, ...]:
    assert case.replay is not None
    config = dict(case.config)
    knobs = tuple(
        sorted(
            (k, v) for k, v in config.items() if k not in {"mode", "concurrency", "heap_percent"}
        )
    )
    allocation = case.replay.allocation
    box = (
        case.resources.machine_type,
        case.resources.container_memory_gb,
        allocation.subject_vcpus,
        allocation.replay_vcpus,
        allocation.replay_memory_gb,
    )
    return (
        case.tool,
        case.mode,
        config.get("concurrency"),
        knobs,
        case.auth_role is not None,
        box,
    )


def test_the_go_screen_declares_its_twenty_cells_exactly() -> None:
    """The first-rung screen under the methodology's 2026-12-16 change: the whole
    tool, mode, width, knob, signing, companion and box matrix, one diagnostic
    attempt per cell, one Go backend with the release's FourCast deadlines."""
    plan = Plan.load(GO_SCREEN)
    cells = [_go_screen_cell(case) for case in plan.cases]
    assert len(cells) == 20
    assert set(cells) == GO_SCREEN_MATRIX
    assert {case.purpose for case in plan.cases} == {"diagnostic"}
    assert {(case.reps, case.timeout_s) for case in plan.cases} == {(1, 1800)}
    (backend,) = {case.replay.backend for case in plan.cases if case.replay is not None}
    assert backend.is_go
    assert backend.fixture_uri is not None and backend.fixture_uri.endswith(
        "/seekparquet-eb0e7f5af5a2/manifest.json"
    )
    assert backend.fixture_sha256 == (
        "eb0e7f5af5a2dca9bf1b733572dcb3deef8b6573478021280c0627b6401f6684"
    )
    assert dict(backend.latency_deadlines_ms or ()) == {
        "worker_page": 85,
        "pivot_probe": 35,
        "structure_probe": 37,
    }
    assert (backend.latency_scale, backend.latency_jitter) == (1.0, "none")
    for case in plan.cases:
        assert case.replay is not None and case.replay.capacity_status == "uncalibrated"
        assert case.replay.allocation.replay_list_index is True
    assert "s4cmd" not in plan.tools()
    assert any(e.tool == "s4cmd" and "ListObjects v1" in e.reason for e in plan.exclusions)


def test_the_committed_go_screen_renders_every_cell_on_spot(tmp_path: Path) -> None:
    plan = Plan.load(GO_SCREEN)
    images = image_set(tmp_path)
    for case in plan.cases:
        launch = context(plan, case, images)
        attempt = campaign.planned_attempt(case, launch)[2](1)[0]
        request = gcp_batch.render_batch_job(
            attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
        )
        policy = request["allocationPolicy"]["instances"][0]["policy"]
        assert policy["provisioningModel"] == "SPOT"
        assert policy["machineType"] == case.resources.machine_type
        staging = request["taskGroups"][0]["taskSpec"]["runnables"][0]["container"]["commands"][1]
        for digest in (GO_SCREEN_SHARDS, GO_SCREEN_HINTS):
            assert (digest in staging) is (digest in dict(case.config).values())


GO_SCREEN_DATACHAIN = GO_SCREEN.parent.parent / "go-screen-addendum-datachain" / GO_SCREEN.name
GO_SCREEN_DATACHAIN_MATRIX = {
    ("datachain", "list-storage-tsv", None, (("range_listing", "on"),), False, WIDE_BOX),
    ("datachain", "read-storage-snapshot", None, (("range_listing", "on"),), False, WIDE_BOX),
    ("datachain", "list-storage-tsv", None, (("range_listing", "off"),), False, SERIAL_BOX),
    ("datachain", "read-storage-snapshot", None, (("range_listing", "off"),), False, SERIAL_BOX),
}


def test_the_datachain_addendum_shares_the_go_screen_rung_and_declares_four_cells() -> None:
    """Both modes at DataChain's default (range listing on, the range-splitting
    cohort) and as one chain (off, the serial cohort), on the go-screen rung's own
    fixture, backend, deadlines, schedule and boxes; go-screen itself is left as
    it ran."""
    plan = Plan.load(GO_SCREEN_DATACHAIN)
    screen = Plan.load(GO_SCREEN)
    assert {_go_screen_cell(case) for case in plan.cases} == GO_SCREEN_DATACHAIN_MATRIX
    assert len(plan.cases) == 4
    assert {case.purpose for case in plan.cases} == {"diagnostic"}
    assert {(case.reps, case.timeout_s) for case in plan.cases} == {(1, 1800)}
    (backend,) = {case.replay.backend for case in plan.cases if case.replay is not None}
    (screen_backend,) = {case.replay.backend for case in screen.cases if case.replay is not None}
    assert backend == screen_backend
    assert (plan.bucket, plan.region) == (screen.bucket, screen.region)
    assert list(plan.tools()) == ["datachain"]
    assert "datachain" not in screen.tools()


def test_the_committed_datachain_addendum_renders_every_cell_on_spot(tmp_path: Path) -> None:
    plan = Plan.load(GO_SCREEN_DATACHAIN)
    images = image_set(tmp_path)
    for case in plan.cases:
        launch = context(plan, case, images)
        attempt = campaign.planned_attempt(case, launch)[2](1)[0]
        request = gcp_batch.render_batch_job(
            attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
        )
        policy = request["allocationPolicy"]["instances"][0]["policy"]
        assert policy["provisioningModel"] == "SPOT"
        assert policy["machineType"] == case.resources.machine_type


def test_a_go_screen_copy_without_its_companion_digests_refuses_the_assisted_cells(
    tmp_path: Path,
) -> None:
    text = GO_SCREEN.read_text(encoding="utf-8")
    stripped = "\n".join(
        line
        for line in text.splitlines()
        if "shard_file_sha256" not in line and "hints_file_sha256" not in line
    )
    copy = tmp_path / "draft" / "go-screen" / GO_SCREEN.name
    copy.parent.mkdir(parents=True)
    copy.write_text(stripped + "\n", encoding="utf-8")
    plan = Plan.load(copy)
    images = image_set(tmp_path / "images")
    companions = {
        "fanout-fixture-with-dirs": "shard_file_sha256",
        "list-hinted-fixture": "hints_file_sha256",
    }
    refused = 0
    for case in plan.cases:
        companion = companions.get(case.mode)
        build = campaign.planned_attempt(case, context(plan, case, images))[2]
        if companion is None:
            build(1)
            continue
        with pytest.raises(ledger.CampaignError, match=f"requires config.{companion}"):
            build(1)
        refused += 1
    assert refused == 4


# The later rungs carry the non-assisted selection-category configurations that
# FourCast passed; only the fixture (with its deadlines and, past NARA, timeout)
# moves. Each: (fixture_sha256, fixture_uri suffix, deadlines, timeout, cells).
_DEPTH2 = (("parallel_depth", 2),)
_RUNG_CELLS = {
    ("rclone", "recursive-walk", 8, (), False, WIDE_BOX),
    ("rclone", "recursive-walk", 64, (), False, WIDE_BOX),
    ("s7cmd", "recursive-tsv-nosort", 16, _DEPTH2, False, WIDE_BOX),
    ("s7cmd", "recursive-tsv-nosort", 64, _DEPTH2, False, WIDE_BOX),
    ("ps3", "list", 256, (("prefix_count", 500),), True, WIDE_BOX),
    ("s3p", "ls-raw", 16, (), True, WIDE_BOX),
    ("s3p", "ls-raw", 100, (), True, WIDE_BOX),
    ("swath", "list-tsv", 16, (), False, WIDE_BOX),
    ("swath", "list-tsv", 64, (), False, WIDE_BOX),
}
_DEPTH4_C64 = ("s7cmd", "recursive-tsv-nosort", 64, (("parallel_depth", 4),), False, WIDE_BOX)
# Every configuration that can be eligible by the flat rung enters it.
_FLAT_CELLS = _RUNG_CELLS | {_DEPTH4_C64}
_DAFT_CELLS = {
    ("daft", "glob-jsonl", 8, (), False, WIDE_BOX),
    ("daft", "glob-jsonl", 32, (), False, WIDE_BOX),
}
_DATACHAIN_ON_CELLS = {
    ("datachain", "list-storage-tsv", None, (("range_listing", "on"),), False, WIDE_BOX),
    ("datachain", "read-storage-snapshot", None, (("range_listing", "on"),), False, WIDE_BOX),
}
GO_SCREEN_RUNGS = {
    "fourcast-replay/go-screen-addendum-s7cmd-depth/noaa-nws-fourcastnetgfs-pds.yaml": (
        "eb0e7f5af5a2dca9bf1b733572dcb3deef8b6573478021280c0627b6401f6684",
        "/noaa-nws-fourcastnetgfs-pds/seekparquet-eb0e7f5af5a2/manifest.json",
        {"worker_page": 85, "pivot_probe": 35, "structure_probe": 37},
        1800,
        {_DEPTH4_C64},
    ),
    "nara-replay/go-screen/nara-1950-census.yaml": (
        "6ce6d7d12442a6b6ab9524644666b95e3e8bf4ff800a12c040d3373269c2c5a0",
        "/nara-1950-census/seekparquet-6ce6d7d12442/manifest.json",
        {"worker_page": 86, "pivot_probe": 44, "structure_probe": 50},
        1800,
        _RUNG_CELLS | {_DEPTH4_C64},
    ),
    "real-changesets-replay/go-screen/real-changesets.yaml": (
        "295177c95d43a602f1bf54f9dab7f6c05bb9cff9f1822f734a8bcb190bc57edd",
        "/real-changesets/current-2908fdf/part-*.parquet",
        {"worker_page": 122, "pivot_probe": 88, "structure_probe": 88},
        5400,
        _FLAT_CELLS,
    ),
    "nbm-replay/go-screen/noaa-nbm-grib2-pds.yaml": (
        "de7e0487fe7237590b421299853ff7f88f27a006f5d8528ece23f3be26a2624a",
        "/noaa-nbm-grib2-pds/current-eba31d9/part-*.parquet",
        {"worker_page": 87, "pivot_probe": 37, "structure_probe": 51},
        7200,
        {("s7cmd", "recursive-tsv-nosort", 64, _DEPTH2, False, WIDE_BOX)},
    ),
    # The NARA and flat addenda for the tools registered after those rungs ran.
    "nara-replay/go-screen-addendum-daft/nara-1950-census.yaml": (
        "6ce6d7d12442a6b6ab9524644666b95e3e8bf4ff800a12c040d3373269c2c5a0",
        "/nara-1950-census/seekparquet-6ce6d7d12442/manifest.json",
        {"worker_page": 86, "pivot_probe": 44, "structure_probe": 50},
        1800,
        _DAFT_CELLS,
    ),
    "nara-replay/go-screen-addendum-datachain/nara-1950-census.yaml": (
        "6ce6d7d12442a6b6ab9524644666b95e3e8bf4ff800a12c040d3373269c2c5a0",
        "/nara-1950-census/seekparquet-6ce6d7d12442/manifest.json",
        {"worker_page": 86, "pivot_probe": 44, "structure_probe": 50},
        1800,
        _DATACHAIN_ON_CELLS,
    ),
    "real-changesets-replay/go-screen-addendum-daft/real-changesets.yaml": (
        "295177c95d43a602f1bf54f9dab7f6c05bb9cff9f1822f734a8bcb190bc57edd",
        "/real-changesets/current-2908fdf/part-*.parquet",
        {"worker_page": 122, "pivot_probe": 88, "structure_probe": 88},
        5400,
        _DAFT_CELLS,
    ),
    "real-changesets-replay/go-screen-addendum-datachain/real-changesets.yaml": (
        "295177c95d43a602f1bf54f9dab7f6c05bb9cff9f1822f734a8bcb190bc57edd",
        "/real-changesets/current-2908fdf/part-*.parquet",
        {"worker_page": 122, "pivot_probe": 88, "structure_probe": 88},
        5400,
        _DATACHAIN_ON_CELLS,
    ),
}


@pytest.mark.parametrize("relative", sorted(GO_SCREEN_RUNGS))
def test_a_later_go_screen_rung_declares_its_cells_and_renders_each(
    relative: str, tmp_path: Path
) -> None:
    digest, uri_suffix, deadlines, timeout, cells = GO_SCREEN_RUNGS[relative]
    plan = Plan.load(ROOT / "benchmark/plans/campaigns" / relative)
    assert {_go_screen_cell(case) for case in plan.cases} == cells
    assert len(plan.cases) == len(cells)
    assert {(case.purpose, case.reps, case.timeout_s) for case in plan.cases} == {
        ("diagnostic", 1, timeout)
    }
    (backend,) = {case.replay.backend for case in plan.cases if case.replay is not None}
    assert backend.is_go and backend.fixture_sha256 == digest
    assert backend.fixture_uri is not None and backend.fixture_uri.endswith(uri_suffix)
    assert dict(backend.latency_deadlines_ms or ()) == deadlines
    assert (backend.latency_scale, backend.latency_jitter) == (1.0, "none")
    images = image_set(tmp_path)
    for case in plan.cases:
        assert case.replay is not None and case.replay.capacity_status == "uncalibrated"
        assert case.replay.allocation.replay_list_index is True
        launch = context(plan, case, images)
        attempt = campaign.planned_attempt(case, launch)[2](1)[0]
        request = gcp_batch.render_batch_job(
            attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
        )
        policy = request["allocationPolicy"]["instances"][0]["policy"]
        assert (policy["provisioningModel"], policy["machineType"]) == ("SPOT", "n4-highcpu-8")


# The screen-controls stage: each plan's cells, keyed (tool, mode, width or
# prefix count, discovery depth), and the maxRunDuration each renders, the
# figure the reserve prices.
_TSV = "recursive-tsv-nosort"
SCREEN_CONTROLS: dict[str, dict[tuple[str, str, object, object], int]] = {
    "fourcast-replay/screen-controls-20261217/noaa-nws-fourcastnetgfs-pds.yaml": {
        ("ps3", "list", 5000, None): 8405,
        ("s7cmd", _TSV, 16, 2): 3005,
        ("s7cmd", _TSV, 64, 2): 3005,
        ("s7cmd", _TSV, 64, 4): 3005,
        ("rclone", "recursive-walk", 64, None): 3005,
        ("daft", "glob-jsonl", 32, None): 3005,
        ("swath", "list-tsv", 64, None): 3005,
    },
    "nara-replay/screen-controls-20261217/nara-1950-census.yaml": {
        ("rclone", "recursive-walk", 8, None): 6605,
        ("s7cmd", _TSV, 64, 4): 3005,
        ("daft", "glob-jsonl", 32, None): 3005,
    },
}


@pytest.mark.parametrize("relative", sorted(SCREEN_CONTROLS))
def test_the_screen_controls_render_on_spot_with_their_stated_limits(
    relative: str, tmp_path: Path
) -> None:
    """Both plans load on the qualified build outside its qualification stage,
    and every cell renders as one Spot n4-highcpu-8 job whose maxRunDuration is
    the one the plan header states."""
    plan = Plan.load(ROOT / "benchmark/plans/campaigns" / relative)
    images = image_set(tmp_path)
    rendered: list[tuple[tuple[str, str, object, object], int]] = []
    for case in plan.cases:
        assert (case.purpose, case.reps) == ("diagnostic", 1)
        assert case.replay is not None and case.replay.capacity_status == "uncalibrated"
        launch = context(plan, case, images)
        attempt = campaign.planned_attempt(case, launch)[2](1)[0]
        request = gcp_batch.render_batch_job(
            attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
        )
        policy = request["allocationPolicy"]["instances"][0]["policy"]
        assert (policy["provisioningModel"], policy["machineType"]) == ("SPOT", "n4-highcpu-8")
        config = dict(case.config)
        knob = config.get("prefix_count", config.get("concurrency"))
        cell = (case.tool, case.mode, knob, config.get("parallel_depth"))
        duration = request["taskGroups"][0]["taskSpec"]["maxRunDuration"]
        rendered.append((cell, int(duration.removesuffix("s"))))
    assert len(rendered) == len(SCREEN_CONTROLS[relative])
    assert dict(rendered) == SCREEN_CONTROLS[relative]


GO_SCREEN_DAFT = GO_SCREEN.parent.parent / "go-screen-addendum-daft" / GO_SCREEN.name


def test_the_daft_screen_addendum_declares_two_cells_on_the_go_screen_backend() -> None:
    """Daft's addendum to the FourCast rung: its default width and one other, on
    the n4-highcpu-8 cohort, unsigned, against the rung's own backend; the rung's
    own plan keeps its population and both cover the registered roster."""
    plan = Plan.load(GO_SCREEN_DAFT)
    rung = Plan.load(GO_SCREEN)
    cells = {_go_screen_cell(case) for case in plan.cases}
    assert len(plan.cases) == 2
    assert cells == {
        ("daft", "glob-jsonl", 8, (), False, WIDE_BOX),
        ("daft", "glob-jsonl", 32, (), False, WIDE_BOX),
    }
    assert {case.purpose for case in plan.cases} == {"diagnostic"}
    assert {(case.reps, case.timeout_s) for case in plan.cases} == {(1, 1800)}
    (backend,) = {case.replay.backend for case in plan.cases if case.replay is not None}
    (rung_backend,) = {case.replay.backend for case in rung.cases if case.replay is not None}
    assert backend == rung_backend
    for case in plan.cases:
        assert case.replay is not None and case.replay.capacity_status == "uncalibrated"
        assert case.replay.allocation.replay_list_index is True
    assert plan.tools() == ["daft"]
    assert "daft" not in rung.tools()
    assert {_go_screen_cell(case) for case in rung.cases} == GO_SCREEN_MATRIX
    bench.check_roster(plan, TOOLBOX_TOOLS)
    bench.check_roster(rung, TOOLBOX_TOOLS)


def test_the_committed_daft_screen_addendum_renders_every_cell_on_spot(tmp_path: Path) -> None:
    plan = Plan.load(GO_SCREEN_DAFT)
    images = image_set(tmp_path)
    for case in plan.cases:
        launch = context(plan, case, images)
        attempt = campaign.planned_attempt(case, launch)[2](1)[0]
        request = gcp_batch.render_batch_job(
            attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
        )
        policy = request["allocationPolicy"]["instances"][0]["policy"]
        assert policy["provisioningModel"] == "SPOT"
        assert policy["machineType"] == "n4-highcpu-8"


GO_SCREEN_OBSTORE = GO_SCREEN.parents[1] / "go-screen-addendum-obstore" / GO_SCREEN.name


def test_the_obstore_screen_addendum_is_one_serial_cell_on_the_same_backend(
    tmp_path: Path,
) -> None:
    """The addendum adds obstore's one mode on the serial box, unsigned, with
    go-screen's backend, and renders on Spot; every other tool is excluded."""
    plan = Plan.load(GO_SCREEN_OBSTORE)
    screen = Plan.load(GO_SCREEN)
    # No width and no stated knob: chunk_size stays obstore's own, rendered by the
    # adapter, so the config blob carries the mode alone.
    assert [_go_screen_cell(case) for case in plan.cases] == [
        ("obstore", "stream-jsonl", None, (), False, SERIAL_BOX)
    ]
    (case,) = plan.cases
    assert (case.purpose, case.reps, case.timeout_s) == ("diagnostic", 1, 1800)
    assert case.replay is not None and case.replay.capacity_status == "uncalibrated"
    assert {c.replay.backend for c in screen.cases if c.replay is not None} == {case.replay.backend}
    # A tool registered after this addendum was written is covered by its entry in
    # late-registrations.yaml; the plan itself does not name it.
    late = {
        entry.tool for entry in bench.late_registrations_for(plan, bench.load_late_registrations())
    }
    assert {e.tool for e in plan.exclusions} == set(TOOLBOX_TOOLS) - {"obstore"} - late
    images = image_set(tmp_path)
    launch = context(plan, case, images)
    attempt = campaign.planned_attempt(case, launch)[2](1)[0]
    request = gcp_batch.render_batch_job(
        attempt, images.image_for(case.tool), suite=SUITE, options=launch.options
    )
    policy = request["allocationPolicy"]["instances"][0]["policy"]
    assert (policy["provisioningModel"], policy["machineType"]) == ("SPOT", "n4-highcpu-4")


def test_a_main_build_renders_the_newer_options_and_the_released_image_refuses_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fixture entry stands for an unreleased build that takes both newer
    options; the same request on the released v0.6.0 image is refused at render
    as at plan load, so the old server is never asked for a flag it lacks."""
    commit = "d" * 40
    digest = "sha256:" + "d" * 64
    monkeypatch.setitem(
        replay.APPROVED_GO_REPLAY_IMAGES,
        digest,
        replay.built_from_swath(
            "registry.example/swath-replay:main-dddddddddddd", commit, qualified=True
        ),
    )
    plan = Plan.load(REPLAY_CANARY)
    case = plan.cases[0]
    images = image_set(tmp_path)
    launch = context(plan, case, images)
    attempt = campaign.planned_attempt(case, launch)[2](1)[0]
    document = json.loads(attempt.replay or "null")
    document["backend"]["head_object"] = True
    document["allocation"]["replay_list_index_max_changes_per_page"] = 64
    released_image = document["backend"]["server_image_uri"]

    def render(image: str) -> list[str]:
        document["backend"]["server_image_uri"] = image
        respelled = replace(
            attempt, replay=json.dumps(document, sort_keys=True, separators=(",", ":"))
        )
        request = gcp_batch.render_batch_job(
            respelled, images.image_for(case.tool), suite=SUITE, options=launch.options
        )
        return list(request["taskGroups"][0]["taskSpec"]["runnables"][2]["container"]["commands"])

    commands = render("registry.example/swath-replay@" + digest)
    assert commands[commands.index("--list-index-max-changes-per-page") + 1] == "64"
    assert "--head-object=true" in commands
    with pytest.raises(ledger.CampaignError, match="does not support"):
        render(released_image)


STAGE = "nara-replay/instrument-qualification-8506a81af0be"


def test_an_unqualified_image_renders_only_under_its_stages_grant_and_retry_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The plan-load check is carried to the render boundary: a request for an
    unqualified image renders only with the grant its qualification stage earns
    at load, carries the grant in the frozen request, and a retry reads it back.
    The same case constructed without the grant is refused."""
    from dataclasses import replace as replaced

    digest = "sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0"
    monkeypatch.setitem(
        replay.APPROVED_GO_REPLAY_IMAGES,
        digest,
        replaced(replay.APPROVED_GO_REPLAY_IMAGES[digest], qualified=False),
    )
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    path = (
        ROOT
        / "benchmark/plans/campaigns/nara-replay/instrument-qualification-8506a81af0be"
        / "new-a/nara-1950-census.yaml"
    )
    plan = Plan.load(path)
    case = plan.cases[0]
    images = image_set(tmp_path)
    plain = context(plan, case, images)
    with pytest.raises(ledger.CampaignError, match="is listed but not qualified"):
        campaign.planned_attempt(case, plain)[2](1)
    granted = campaign.qualified_launch_options(plain.options, plan, path)
    assert granted.replay_qualification == STAGE
    assert campaign.qualified_launch_options(plain.options, plan, tmp_path / "x.yaml") == (
        plain.options
    )
    launch = replace(plain, options=granted)
    con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
    attempt = campaign.submit_case(con, case, launch)
    row = con.execute("SELECT * FROM attempts WHERE attempt_id=?", (attempt.attempt_id,)).fetchone()
    frozen = json.loads(row["request_json"])
    assert gcp_batch.request_replay_qualification(frozen) == STAGE
    ledger.set_state(con, attempt.attempt_id, "FAILED", "settled failure")
    retried = gcp_batch.retry_attempt(
        con, row, suite=SUITE, image_set=images, results_bucket="results", options=options()
    )
    assert retried.attempt == 2
    # A case built outside the stage carries no grant and never renders.
    with pytest.raises(ledger.CampaignError, match="is listed but not qualified"):
        gcp_batch.render_batch_job(
            attempt, images.image_for(case.tool), suite=SUITE, options=options()
        )


def test_a_stage_grant_does_not_transfer_to_an_unrelated_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real grant from the NARA qualification stage, carried on options, is
    dropped by a launch of another plan, refused at render for a case its stage's
    plans do not define, and refused at retry for a journaled case that is not
    one of them, whatever the frozen request says."""
    from dataclasses import replace as replaced

    digest = "sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0"
    monkeypatch.setitem(
        replay.APPROVED_GO_REPLAY_IMAGES,
        digest,
        replaced(replay.APPROVED_GO_REPLAY_IMAGES[digest], qualified=False),
    )
    monkeypatch.setattr(batch_client, "ensure_job", lambda *a, **k: ("SUBMITTED", None))
    stage_plan_path = (
        ROOT
        / "benchmark/plans/campaigns/nara-replay/instrument-qualification-8506a81af0be"
        / "new-a/nara-1950-census.yaml"
    )
    stage_plan = Plan.load(stage_plan_path)
    granted = campaign.qualified_launch_options(options(), stage_plan, stage_plan_path)
    assert granted.replay_qualification == STAGE
    images = image_set(tmp_path)

    # Submit: a launch of another plan derives its own grant, here none.
    canary = Plan.load(REPLAY_CANARY)
    assert campaign.qualified_launch_options(granted, canary, REPLAY_CANARY) == options()

    # Render: an unrelated case put on the build, under the genuine grant.
    case = canary.cases[0]
    attempt = campaign.planned_attempt(case, context(canary, case, images))[2](1)[0]
    document = json.loads(attempt.replay or "null")
    document["backend"]["server_image_uri"] = (
        "us-east1-docker.pkg.dev/varve-oss/s3-listing-study/swath-replay@" + digest
    )
    forged_replay = json.dumps(document, sort_keys=True, separators=(",", ":"))
    with pytest.raises(ledger.CampaignError, match="is not a case of the qualification stage"):
        gcp_batch.render_batch_job(
            replace(attempt, replay=forged_replay),
            images.image_for(case.tool),
            suite=SUITE,
            options=granted,
        )

    # Retry: a journaled attempt whose case is not the stage's, with the
    # grant in its frozen request, is re-checked against the stage's plans.
    stage_case = stage_plan.cases[0]
    launch = replace(context(stage_plan, stage_case, images), options=granted)
    con = ledger.open_ledger(str(tmp_path / "campaign.db"), suite=SUITE)
    submitted = campaign.submit_case(con, stage_case, launch)
    ledger.set_state(con, submitted.attempt_id, "FAILED", "settled failure")
    con.execute(
        "UPDATE attempts SET replay=? WHERE attempt_id=?", (forged_replay, submitted.attempt_id)
    )
    row = con.execute(
        "SELECT * FROM attempts WHERE attempt_id=?", (submitted.attempt_id,)
    ).fetchone()
    assert gcp_batch.request_replay_qualification(json.loads(row["request_json"])) == STAGE
    with pytest.raises(ledger.CampaignError, match="is not a case of the qualification stage"):
        gcp_batch.retry_attempt(
            con, row, suite=SUITE, image_set=images, results_bucket="results", options=options()
        )
