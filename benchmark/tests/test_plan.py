"""The bucket plan reader: cascade, case rows, case identity, refusals."""

from __future__ import annotations

import hashlib
import json
import re
import textwrap
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import TypedDict, Unpack

import pytest
import yaml

import benchmark.plan as bench
import benchmark.plan_cli as bench_cli
import benchmark.replay as replay_contract
from benchmark.contract import TOOLBOX_TOOLS
from benchmark.runtime import command_adapter as capsule

ROOT = Path(__file__).parents[2]
REPLAY_CANARY = ROOT / "benchmark/plans/canaries/runner-replay-canary.yaml"

MINIMAL = """
spec_version: 2
bucket: {bucket}
region: us-east-1
defaults:
  reps: 3
  timeout_s: 3600
  vcpus: 2
  memory_gb: 8
tools:
{tools}
"""


def write(
    tmp_path: Path,
    tools: str,
    *,
    bucket: str = "b",
    extra: str = "",
    auth_role: str | None = "fixture-role",
) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / f"{bucket}.yaml"
    body = MINIMAL.format(bucket=bucket, tools=textwrap.indent(textwrap.dedent(tools), "  "))
    if auth_role is not None:
        body = f"auth_role: {auth_role}\n" + body
    path.write_text(body + extra, encoding="utf-8")
    return path


ONE_CASE = """
aws-cli:
  cases:
    - {mode: s3api-v2-text}
"""

# Enough of a catalogue to resolve every shape these plans ask for. Passed in
# rather than read from benchmark/plans/, so a fixture plan needs no adjacent tree.
INSTANCES = {
    (2, 2): "n4-custom-2-2048",
    (2, 4): "n4-highcpu-2",
    (2, 8): "n4-standard-2",
    (2, 16): "n4-highmem-2",
    (4, 8): "n4-highcpu-4",
    (4, 16): "n4-standard-4",
}


HEAP = bench.HeapConfig(percent=75)


SIGNING = {
    "aws-cli": (True, True),
    "disky": (False, True),
    "minio-mc": (True, False),
    "ps3": (False, True),
    "rclone": (True, True),
    "s3-fast-list": (True, True),
    "s3kor": (False, True),
    "s3p": (False, True),
    "s4cmd": (False, True),
    "s5cmd": (True, True),
    "s7cmd": (True, True),
    "swath": (True, True),
}
"""(supports_unsigned, supports_signed) per capsule, as the real ones declare."""


PRODUCT = {"listing": "listing.txt"}
LISTING = "listing"
"""What a fixture mode publishes its measured product as."""

_GENERIC_MODE = capsule.Mode(
    product="text", fields=("key",), artifacts=PRODUCT, product_artifact=LISTING
)


class _AnyMode(dict[str, capsule.Mode]):
    """A fixture capsule's mode vocabulary, when the test does not name one.

    These fixtures exist to exercise plan resolution -- cascade, IDs, signing --
    never one tool's real mode vocabulary, which plan resolution and the AST
    reader already hold to the real capsules. Membership here is deliberately
    unchecked, and every name resolves to one manifest declaring nothing, so a
    test can spell any mode it likes.
    """

    def __contains__(self, item: object) -> bool:
        return True

    def __missing__(self, key: str) -> capsule.Mode:
        return _GENERIC_MODE


def fixture_capsule(
    tool: str,
    *,
    unsigned: bool,
    signed: bool,
    modes: Mapping[str, capsule.Mode] = MappingProxyType({}),
    config_keys: frozenset[str] = frozenset(),
) -> capsule.LoadedCommandAdapter:
    """A minimal stand-in for one tool's loaded ``command.py``.

    ``modes`` carries only what a config-resolution test needs to declare — an
    axis on a named mode; every other test never states one, so its case
    resolves against ``_ANY_MODE`` instead.
    """
    return capsule.LoadedCommandAdapter(
        build=lambda request: (),
        fixed_command_prefix=("/bin/true",),
        config_keys=config_keys,
        supports_unsigned=unsigned,
        supports_signed=signed,
        tool=tool,
        functional_env={},
        modes=modes or _AnyMode(),
    )


CAPSULES = {
    tool: fixture_capsule(tool, unsigned=unsigned, signed=signed)
    for tool, (unsigned, signed) in SIGNING.items()
}


class _LoadOverrides(TypedDict, total=False):
    default_modes: Mapping[str, str]
    default_exclusions: tuple[bench.Exclusion, ...]
    instances: Mapping[tuple[int, int], str]
    heap: bench.HeapConfig
    adapters: Mapping[str, capsule.LoadedCommandAdapter]


def load(path: Path, **kwargs: Unpack[_LoadOverrides]) -> bench.Plan:
    """``Plan.load`` with the fixture tables already supplied."""
    kwargs.setdefault("instances", INSTANCES)
    kwargs.setdefault("heap", HEAP)
    kwargs.setdefault("adapters", CAPSULES)
    kwargs.setdefault("default_exclusions", ())
    return bench.Plan.load(path, **kwargs)


# ── the shipped plan ─────────────────────────────────────────────────────────


def test_the_committed_plan_loads() -> None:
    """The plan in the tree is the one a campaign would submit; keep it valid."""
    loaded = bench.Plan.load(bench.default_path("noaa-ghcn-pds"))
    assert loaded.bucket == "noaa-ghcn-pds"
    assert loaded.region == "us-east-1"
    # Ten of the eleven registered tools; s4cmd is the shared owner exclusion.
    assert len(loaded.tools()) == 10
    # Nine bare tools, plus s3-fast-list's two rows.
    assert len(loaded.cases) == 11
    assert loaded.exclusions == (
        bench.Exclusion(
            tool="s4cmd",
            reason="owner decision — excluded from comparative and replay runs",
        ),
    )
    assert loaded.cases_for("swath")[0].mode == "list-tsv"
    # 75% of what the case lets the process see, carried on every case.
    assert {c.heap_percent for c in loaded.cases} == {75}


def test_the_repeatability_canary_keeps_the_full_roster() -> None:
    """The shipped exception is one canary row per registered capsule."""
    path = ROOT / "benchmark/plans/examples/repeatability/noaa-nws-rtofs-pds.yaml"
    exclusions = tuple(
        item
        for item in bench.load_default_exclusions(ROOT / "benchmark/plans/tools.yaml")
        if item.tool != "s4cmd"
    )
    loaded = bench.Plan.load(path, default_exclusions=exclusions)
    bench.check_roster(loaded, bench_cli.registered_tools())
    assert len(loaded.cases) == 11
    assert all(case.reps == 1 and case.purpose == "canary" for case in loaded.cases)


def test_runner_qualification_plans_keep_their_declared_rosters() -> None:
    root = Path(__file__).resolve().parents[2]
    replay = bench.Plan.load(root / "benchmark/plans/canaries/runner-replay-canary.yaml")
    real_s3 = bench.Plan.load(root / "benchmark/plans/canaries/noaa-ghcn-pds.yaml")

    assert {case.tool for case in replay.cases} == {"s3-fast-list", "s3p", "s7cmd"}
    assert replay.bucket == "runner-replay-canary"
    assert all(case.purpose == "canary" for case in replay.cases)
    assert all(case.replay is not None for case in replay.cases)
    assert {
        case.replay.backend.fixture_uri for case in replay.cases if case.replay is not None
    } == {
        "gs://s3-listing-study-results-29c02004/fixtures/runner-replay-canary/"
        "6e1c2d47a92bbd1062469fb323f95b1d0f127b4e601b93f0d94576ab16d7c8b4/"
        "part-00000.parquet"
    }
    assert {case.tool for case in real_s3.cases} == {
        "aws-cli",
        "rclone",
        "s3-fast-list",
    }
    assert all(case.purpose == "diagnostic" for case in real_s3.cases)


FROZEN_RELEASE = "2026-09-scale-diagnostics"
FROZEN_TAG = "release/2026-09-scale-diagnostics"


def _frozen_release_plans() -> dict[str, str]:
    """Plan path -> the plan_sha256 the published rows carry for it."""
    rows = (ROOT / "results" / FROZEN_RELEASE / "attempts.jsonl").read_text().splitlines()
    bound: dict[str, set[str]] = {}
    for line in rows:
        source = json.loads(line)["source"]
        if source["plan_path"]:
            bound.setdefault(source["plan_path"], set()).add(source["plan_sha256"])
    assert all(len(digests) == 1 for digests in bound.values())
    return {path: next(iter(digests)) for path, digests in sorted(bound.items())}


FROZEN_PLANS = _frozen_release_plans()


def test_the_frozen_release_binds_the_plans_its_spec_names() -> None:
    spec = yaml.safe_load(
        (ROOT / "benchmark/publication" / f"{FROZEN_RELEASE}.yaml").read_text(encoding="utf-8")
    )
    assert spec["frozen_at_tag"] == FROZEN_TAG
    assert set(spec["plans"].values()) == set(FROZEN_PLANS)
    assert len(FROZEN_PLANS) == 24


@pytest.mark.parametrize("plan_path", sorted(FROZEN_PLANS))
def test_a_plan_bound_to_a_frozen_release_keeps_its_bytes_and_is_refused_at_head(
    plan_path: str,
) -> None:
    """The release's rows cite these bytes; HEAD's capsules are not the ones that ran them.

    Most of these plans run Swath with Java modes and JVM config keys, and one
    inherits its mode from the shared defaults, so against a later capsule at
    tools/swath/ some would fail on an undeclared key and others would resolve
    silently to a different implementation. Refusing every one, naming the tag,
    is the only answer that cannot be wrong.
    """
    path = ROOT / plan_path
    assert hashlib.sha256(path.read_bytes()).hexdigest() == FROZEN_PLANS[plan_path]
    with pytest.raises(bench.PlanError, match=f"frozen at tag {re.escape(FROZEN_TAG)}"):
        bench.Plan.load(path)


def test_a_byte_identical_copy_of_a_frozen_plan_is_refused(tmp_path: Path) -> None:
    plan_path = (
        "benchmark/plans/campaigns/fourcast-replay/screen-no-latency/"
        "noaa-nws-fourcastnetgfs-pds.yaml"
    )
    copy = tmp_path / "noaa-nws-fourcastnetgfs-pds.yaml"
    copy.write_bytes((ROOT / plan_path).read_bytes())
    binding = bench.frozen_binding(copy)
    assert binding == bench.FrozenBinding(FROZEN_RELEASE, FROZEN_TAG, plan_path)
    with pytest.raises(bench.PlanError, match=re.escape(FROZEN_TAG)):
        bench.Plan.load(copy)
    # One byte different is a new plan, judged on its own against today's tree.
    copy.write_bytes(copy.read_bytes() + b"# a new plan\n")
    assert bench.frozen_binding(copy) is None


def test_resolve_plan_names_the_tag_for_a_frozen_plan(capsys: pytest.CaptureFixture[str]) -> None:
    plan_path = next(iter(FROZEN_PLANS))
    assert bench_cli.resolve_plan_main(["--path", str(ROOT / plan_path)]) == 1
    err = capsys.readouterr().err
    assert FROZEN_RELEASE in err
    assert f"checkout of {FROZEN_TAG}" in err


@pytest.mark.parametrize(
    "malformed",
    ("fixed", "false", "null", "{}"),
)
def test_replay_latency_model_refuses_other_scalars_and_malformed_mappings(
    tmp_path: Path, malformed: str
) -> None:
    source = REPLAY_CANARY
    document = source.read_text(encoding="utf-8").replace(
        "latency_model: none", f"latency_model: {malformed}", 1
    )
    path = tmp_path / source.name
    path.write_text(document, encoding="utf-8")
    with pytest.raises(bench.PlanError, match="latency_model"):
        bench.Plan.load(path)


def test_the_committed_plan_matches_the_registered_tools() -> None:
    """The roster rule only means anything if the shipped plan actually obeys it."""
    bench.check_roster(
        bench.Plan.load(bench.default_path("noaa-ghcn-pds")), bench_cli.registered_tools()
    )


def test_every_default_mode_is_one_its_adapter_implements() -> None:
    """The drift guard for benchmark/plans/tools.yaml, read from the adapters themselves.

    A mode renamed in an adapter would otherwise leave a default that only fails
    once a campaign is already submitting work.
    """
    root = Path(__file__).resolve().parents[2]
    defaults = bench.load_default_modes(bench.bench_dir() / "tools.yaml")
    for tool, mode in defaults.items():
        # Through the loader rather than the source text, so a mode declared in a
        # shape this guard does not know about still counts.
        adapter = capsule.load_command_adapter(root / "tools" / tool / "adapter" / "command.py")
        assert mode in adapter.modes, f"{tool}: {mode!r} not in {sorted(adapter.modes)}"


def test_the_committed_catalogue_offers_no_shared_core_machines() -> None:
    """E2 picks Intel or AMD for you, so you cannot know which chip you timed on."""
    catalogue = bench.load_instances(bench.bench_dir() / "instances.yaml")
    assert catalogue
    assert not [m for m in catalogue.values() if m.startswith("e2-")]


def test_a_memory_sweep_holds_vcpus_constant() -> None:
    """What makes memory the only variable: same vCPU count, three memory sizes.

    If the catalogue ever offered a shape whose family changed vCPU alongside
    memory, a memory axis would silently be measuring two things.
    """
    catalogue = bench.load_instances(bench.bench_dir() / "instances.yaml")
    by_vcpu: dict[int, set[int]] = {}
    for vcpus, memory_gb in catalogue:
        by_vcpu.setdefault(vcpus, set()).add(memory_gb)
    assert all(len(sizes) > 1 for sizes in by_vcpu.values())


def test_a_shape_listed_twice_is_refused(tmp_path: Path) -> None:
    """It would resolve to whichever came last, so two campaigns could differ."""
    path = tmp_path / "instances.yaml"
    path.write_text(
        "spec_version: 2\ninstances:\n"
        "  - {vcpus: 2, memory_gb: 4, machine_type: n4-highcpu-2}\n"
        "  - {vcpus: 2, memory_gb: 4, machine_type: c4-highcpu-2}\n",
        encoding="utf-8",
    )
    with pytest.raises(bench.PlanError):
        bench.load_instances(path)


def test_a_shape_the_catalogue_lacks_is_refused(tmp_path: Path) -> None:
    """Caught while resolving, not when Batch rejects the job."""
    path = write(tmp_path, ONE_CASE)
    with pytest.raises(bench.PlanError, match="does not offer"):
        load(path, instances={(64, 512): "n4-highmem-64"})


def test_a_draft_outside_the_tree_resolves_against_the_repo_tables(tmp_path: Path) -> None:
    """Reviewing a plan before moving it into place is the point of `--path`.

    The tables are looked for beside the plan's directory first; a draft written
    anywhere else would otherwise fail on a `tools.yaml` its author never wrote.
    """
    path = write(tmp_path, "s5cmd:\n", bucket="noaa-ghcn-pds")
    case = bench.Plan.load(path).cases[0]
    assert case.mode == "recursive"  # from the repository's benchmark/plans/tools.yaml
    assert case.resources.machine_type == "n4-standard-2"  # from its instances.yaml


# ── expansion and cascade ────────────────────────────────────────────────────


def test_an_empty_tool_runs_once_at_its_default_mode(tmp_path: Path) -> None:
    """Writing the name and stopping is the whole declaration."""
    path = write(tmp_path, "s5cmd:\ns3p:\n")
    loaded = load(path, default_modes={"s5cmd": "recursive", "s3p": "ls"})
    assert [(c.tool, c.label, c.mode) for c in loaded.cases] == [
        ("s5cmd", "recursive", "recursive"),
        ("s3p", "ls", "ls"),
    ]
    # An empty tool takes the plan's allocation, not one of its own.
    assert {c.resources.machine_type for c in loaded.cases} == {"n4-standard-2"}


def test_an_empty_tool_with_no_default_mode_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, "s5cmd:\n")
    with pytest.raises(bench.PlanError):
        load(path, default_modes={"s3p": "ls"})


def test_unindented_cases_do_not_silently_become_a_default_case(tmp_path: Path) -> None:
    """The cost of the empty-tool shorthand, and why it is affordable.

    Losing a level of indentation turns ``cases`` into a sibling tool rather
    than swath's body. That refuses, instead of quietly running swath once.
    """
    path = write(tmp_path, "swath:\ncases:\n  - {mode: recursive-tsv}\n")
    with pytest.raises(bench.PlanError):
        load(path, default_modes={"swath": "recursive-tsv"})


def test_each_row_is_one_case(tmp_path: Path) -> None:
    """The number of cases is the number of lines; nothing is multiplied."""
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - {mode: recursive-tsv, memory_gb: 4}
            - {mode: recursive-tsv, memory_gb: 8}
            - {mode: recursive-parquet, memory_gb: 8}
        """,
    )
    ids = [case.label for case in load(path).cases]
    assert ids == [
        "recursive-tsv.memory_gb-4",
        "recursive-tsv.memory_gb-8",
        "recursive-parquet.memory_gb-8",
    ]


def test_a_row_overrides_the_tool_which_overrides_the_defaults(tmp_path: Path) -> None:
    """Three layers, shallow and per-key: the nearest statement of a key wins."""
    path = write(
        tmp_path,
        """
        swath:
          memory_gb: 8
          vcpus: 4
          cases:
            - {mode: recursive-tsv, memory_gb: 16}
        """,
    )
    case = load(path).cases[0]
    assert case.resources.memory_gb == 16  # the row beats the tool
    assert case.resources.vcpus == 4  # the tool beats the defaults
    assert case.timeout_s == 3600  # defaults, unmentioned by either
    # Resolved from the pair, never stated by any layer.
    assert case.resources.machine_type == "n4-standard-4"


def test_a_tool_may_override_the_schedule(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        """
        ps3:
          timeout_s: 7200
          cases:
            - {mode: list}
        """,
    )
    case = load(path).cases[0]
    assert (case.timeout_s, case.reps) == (7200, 3)


def test_rows_are_ragged_so_one_mode_can_be_swept_alone(tmp_path: Path) -> None:
    """The point of rows: only the mode that cares about memory is written twice."""
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - {mode: recursive-tsv, memory_gb: 4}
            - {mode: recursive-parquet-sorted, memory_gb: 8, vcpus: 4}
            - {mode: recursive-parquet-sorted, memory_gb: 16, vcpus: 4}
        """,
    )
    cases = load(path).cases
    assert [c.label for c in cases] == [
        "recursive-tsv.vcpus-2.memory_gb-4",
        "recursive-parquet-sorted.vcpus-4.memory_gb-8",
        "recursive-parquet-sorted.vcpus-4.memory_gb-16",
    ]
    # The first row never mentions vcpus, so it inherits the plan's 2 — and says
    # so in its ID anyway, because a sibling put vcpus in the union.
    assert cases[0].resources.machine_type == "n4-highcpu-2"
    assert [c.resources.vcpus for c in cases[1:]] == [4, 4]
    assert [c.resources.machine_type for c in cases[1:]] == ["n4-highcpu-4", "n4-standard-4"]


def test_the_id_renders_the_union_of_the_keys_the_rows_state(tmp_path: Path) -> None:
    """Ragged rows, one ID shape — otherwise a tool's IDs could not be compared.

    A row stating no ceiling still renders one, because a sibling did: its
    resolved answer is *no ceiling*, which is a real answer and not an absent key.
    """
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - {mode: recursive-tsv}
            - {mode: recursive-parquet-sorted, container_memory_gb: 2}
        """,
    )
    cases = load(path).cases
    assert [c.label for c in cases] == [
        "recursive-tsv.container_memory_gb-none",
        "recursive-parquet-sorted.container_memory_gb-2",
    ]
    assert cases[0].resources.container_memory_gb is None


def test_two_rows_that_resolve_to_one_case_are_refused(tmp_path: Path) -> None:
    """The second would append into the first's evidence.

    Not written identically: the second states a value it would have inherited
    anyway, which is how this is actually mistyped.
    """
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - {mode: recursive-tsv, memory_gb: 8}
            - {mode: recursive-tsv, memory_gb: 8, vcpus: 2}
        """,
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_a_row_may_omit_the_mode_and_inherit_the_tool_default(tmp_path: Path) -> None:
    """What keeps a sweep over allocation alone at one line per case."""
    path = write(
        tmp_path,
        """
        s5cmd:
          cases:
            - {vcpus: 2}
            - {vcpus: 4}
        """,
    )
    cases = load(path, default_modes={"s5cmd": "recursive"}).cases
    assert [(c.mode, c.label) for c in cases] == [
        ("recursive", "recursive.vcpus-2"),
        ("recursive", "recursive.vcpus-4"),
    ]


def test_two_independent_product_axes_multiply(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - product:
                mode: [recursive-tsv, recursive-jsonl]
                container_memory_gb: [2, 4]
        """,
    )
    assert [(case.mode, case.resources.container_memory_gb) for case in load(path).cases] == [
        ("recursive-tsv", 2),
        ("recursive-tsv", 4),
        ("recursive-jsonl", 2),
        ("recursive-jsonl", 4),
    ]


def test_zip_keeps_only_the_resource_shapes_that_were_authored(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - product:
                mode: [recursive-tsv]
                zip:
                  - {vcpus: 2, memory_gb: 2}
                  - {vcpus: 2, memory_gb: 4}
                  - {vcpus: 4, memory_gb: 8}
        """,
    )
    shapes = [(case.resources.vcpus, case.resources.memory_gb) for case in load(path).cases]
    assert shapes == [(2, 2), (2, 4), (4, 8)]
    assert (4, 4) not in shapes


def test_a_product_may_inherit_the_default_mode(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        """
        s5cmd:
          cases:
            - product:
                memory_gb: [4, 8]
        """,
    )
    cases = load(path, default_modes={"s5cmd": "recursive"}).cases
    assert [(case.mode, case.resources.memory_gb) for case in cases] == [
        ("recursive", 4),
        ("recursive", 8),
    ]


@pytest.mark.parametrize(
    "case_entry",
    [
        "- {product: {}}",
        "- {product: {mode: []}}",
        "- {product: {mode: recursive-tsv}}",
        "- {product: {zip: []}}",
        "- {product: {zip: nope}}",
        "- {product: {zip: [nope]}}",
        "- {product: nope}",
        "- {product: {unknown: [1]}}",
        "- {product: {timeout_s: [60]}}",
        "- product: {mode: [recursive-tsv]}\n  timeout_s: 60",
        (
            "- product:\n    mode: [recursive-tsv]\n    zip:\n"
            "      - {vcpus: 2, memory_gb: 4, timeout_s: 60}"
        ),
        "- product:\n    vcpus: [2]\n    zip:\n      - {vcpus: 2, memory_gb: 4}",
        (
            "- product:\n    zip:\n      - {vcpus: 2, memory_gb: 4}\n"
            "      - {vcpus: 4, container_memory_gb: 2}"
        ),
        "- product:\n    zip:\n      - {vcpus: 2}",
        (
            "- product:\n    zip:\n      - {vcpus: 2, memory_gb: 4}\n"
            "      - {memory_gb: 4, vcpus: 2}"
        ),
        "- product:\n    zip:\n      - {vcpus: 2, mystery: 4}",
        "- {product: {mode: [[recursive-tsv]]}}",
        '- {product: {signed: ["yes"]}}',
        "- {product: {memory_gb: [false]}}",
        "- {product: {mode: [recursive-tsv]}, mystery: 1}",
    ],
)
def test_invalid_product_structures_are_refused(tmp_path: Path, case_entry: str) -> None:
    path = write(
        tmp_path,
        "swath:\n  cases:\n" + textwrap.indent(case_entry, "    ") + "\n",
    )
    with pytest.raises(bench.PlanError):
        load(path, default_modes={"swath": "recursive-tsv"})


def test_a_duplicate_resolved_case_across_literal_and_product_is_refused(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - {mode: recursive-tsv, memory_gb: 8}
            - product:
                mode: [recursive-tsv]
                memory_gb: [8]
        """,
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_duplicate_values_on_an_independent_axis_are_refused_as_one_case(
    tmp_path: Path,
) -> None:
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - product:
                mode: [recursive-tsv, recursive-tsv]
        """,
    )
    with pytest.raises(bench.PlanError):
        load(path)


@pytest.mark.parametrize("bucket", ["noaa-rtma-pds"])
def test_large_bucket_campaign_plans_resolve_eleven_cases(bucket: str) -> None:
    loaded = bench.Plan.load(bench.default_path(bucket))
    assert len(loaded.cases) == 11
    assert [case.mode for case in loaded.cases_for("swath")] == ["list-tsv"]


# ── the container ceiling and the heap ───────────────────────────────────────


def test_no_ceiling_means_no_docker_flags(tmp_path: Path) -> None:
    """Absent is a real answer: the container sees the whole box."""
    case = load(write(tmp_path, ONE_CASE)).cases[0]
    assert case.resources.container_memory_gb is None
    assert case.resources.docker_options == ()
    assert case.resources.visible_memory_gb == 8  # the box


def test_a_ceiling_is_enforced_as_a_cgroup_limit(tmp_path: Path) -> None:
    """Batch's memoryMib constrains nothing; `docker run --memory` does.

    Swap is pinned to the same value on purpose — left alone Docker allows twice
    the limit, so "it fitted in 2 GB" could mean 2 GB of RAM plus 2 GB of disk.
    """
    path = write(tmp_path, "swath:\n  container_memory_gb: 2\n")
    case = load(path, default_modes={"swath": "recursive-tsv"}).cases[0]
    assert case.resources.docker_options == ("--memory=2g", "--memory-swap=2g")
    assert case.resources.visible_memory_gb == 2


def test_a_ceiling_above_the_box_is_refused(tmp_path: Path) -> None:
    """It would constrain nothing, so it is a plan that does not mean what it says."""
    path = write(tmp_path, "swath:\n  container_memory_gb: 64\n")
    with pytest.raises(bench.PlanError):
        load(path, default_modes={"swath": "recursive-tsv"})


def test_the_share_reaches_every_case_and_the_capsule_renders_it(tmp_path: Path) -> None:
    """The plan states one share; which variable carries it is the capsule's business."""
    swath = load(
        write(tmp_path, "swath:\n  container_memory_gb: 2\n"),
        default_modes={"swath": "recursive-tsv"},
    ).cases[0]
    go_tool = load(
        write(tmp_path, "s5cmd:\n", bucket="c"), default_modes={"s5cmd": "recursive"}
    ).cases[0]
    assert (swath.heap_percent, go_tool.heap_percent) == (75, 75)


def test_an_impossible_heap_percentage_is_refused(tmp_path: Path) -> None:
    """A share over 100 is a heap larger than the memory it must fit in."""
    path = tmp_path / "tools.yaml"
    path.write_text(
        "spec_version: 2\ndefault_modes: {swath: recursive-tsv}\nheap:\n  percent: 150\n",
        encoding="utf-8",
    )
    with pytest.raises(bench.PlanError):
        bench.load_heap_config(path)


def test_a_plan_may_not_set_a_heap_share(tmp_path: Path) -> None:
    """It configures two tools out of eleven, so it is not a plan's business."""
    path = write(tmp_path, ONE_CASE)
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "  memory_gb: 8", "  memory_gb: 8\n  heap_percent: 50"
        ),
        encoding="utf-8",
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_the_committed_heap_share_is_the_one_the_capsules_declare() -> None:
    """The share a managed-runtime capsule pins as a Fixed axis is this number."""
    from benchmark.runtime.command_adapter import HEAP_PERCENT

    heap = bench.load_heap_config(bench.bench_dir() / "tools.yaml")
    # Not in any plan: nine tools have no heap to size, so a per-bucket setting
    # would be restated and ignored.
    assert heap.percent == HEAP_PERCENT


def test_a_tools_file_from_a_future_reader_is_refused(tmp_path: Path) -> None:
    """The heap table is read on every plan; the mode table only sometimes.

    Validating in each caller left the common path unguarded, so a tools.yaml
    written for a later reader was accepted whenever the plan happened to name
    every mode itself.
    """
    path = tmp_path / "tools.yaml"
    body = "default_modes: {swath: recursive-tsv}\nheap:\n  percent: 75\n  tools: {}\n"
    path.write_text(f"spec_version: 99\n{body}", encoding="utf-8")
    with pytest.raises(bench.PlanError):
        bench.load_heap_config(path)

    path.write_text(f"spec_version: 2\nstray_key: true\n{body}", encoding="utf-8")
    with pytest.raises(bench.PlanError):
        bench.load_heap_config(path)


# ── the capsule config blob ──────────────────────────────────────────────────


def test_a_rows_axis_lands_in_the_cases_config(tmp_path: Path) -> None:
    """The row states the axis; resolution folds it into the blob the loader hashes."""
    modes = {
        "recursive-tsv": capsule.Mode(
            product="text",
            fields=("key",),
            axes={"concurrency": capsule.Ceiling(64, "unverified")},
            artifacts=PRODUCT,
            product_artifact=LISTING,
        )
    }
    adapters = {
        **CAPSULES,
        "swath": fixture_capsule("swath", unsigned=True, signed=True, modes=modes),
    }
    path = write(tmp_path, "swath:\n  cases:\n    - {mode: recursive-tsv, concurrency: 4}\n")
    case = load(path, adapters=adapters).cases[0]
    assert dict(case.config) == {"concurrency": 4, "mode": "recursive-tsv"}


def test_an_undeclared_config_key_is_refused_at_resolution(tmp_path: Path) -> None:
    """A capsule that never declared the axis would silently ignore it."""
    path = write(tmp_path, "swath:\n  cases:\n    - {mode: recursive-tsv, concurrency: 4}\n")
    with pytest.raises(bench.PlanError):
        load(path)  # the default swath fixture declares no axes at all


def test_a_silent_row_gets_the_capsules_declared_default(tmp_path: Path) -> None:
    """Absent means the tool has no such knob; a value means this is what it ran at.

    A row that never mentions the axis still resolves to the capsule's declared
    default, not an absent key, and its provenance travels with the axis, not
    the case.
    """
    modes = {
        "recursive-tsv": capsule.Mode(
            product="text",
            fields=("key",),
            axes={"concurrency": capsule.Default(4, provenance="help")},
            artifacts=PRODUCT,
            product_artifact=LISTING,
        )
    }
    adapters = {
        **CAPSULES,
        "swath": fixture_capsule("swath", unsigned=True, signed=True, modes=modes),
    }
    path = write(tmp_path, "swath:\n  cases:\n    - {mode: recursive-tsv}\n")
    case = load(path, adapters=adapters).cases[0]
    assert dict(case.config) == {"concurrency": 4, "mode": "recursive-tsv"}
    # A row silent on the axis carries no opinion in its ID -- only a row that
    # states it does.
    assert case.label == "recursive-tsv"


def test_a_rows_config_key_reaches_the_blob_and_the_cases_identity(tmp_path: Path) -> None:
    """The escape hatch for a capsule key the study reserves no row field for.

    It is hashed and labelled like a row field, so two rows differing only there
    are two cases rather than one refused duplicate.
    """
    modes = {
        "ks-split": capsule.Mode(
            product="text", fields=("key",), artifacts=PRODUCT, product_artifact=LISTING
        )
    }
    adapters = {
        **CAPSULES,
        "s3-fast-list": fixture_capsule(
            "s3-fast-list",
            unsigned=True,
            signed=True,
            modes=modes,
            config_keys=frozenset({"page_size"}),
        ),
    }
    path = write(
        tmp_path,
        "s3-fast-list:\n  cases:\n"
        "    - {mode: ks-split, config: {page_size: 16}}\n"
        "    - {mode: ks-split, config: {page_size: 32}}\n",
    )
    cases = load(path, adapters=adapters).cases
    assert [dict(case.config) for case in cases] == [
        {"mode": "ks-split", "page_size": 16},
        {"mode": "ks-split", "page_size": 32},
    ]
    assert [case.label for case in cases] == ["ks-split.page_size-16", "ks-split.page_size-32"]


def test_a_config_key_the_capsule_never_declared_is_refused(tmp_path: Path) -> None:
    """The hatch does not bypass the capsule: it is folded in before it refuses."""
    path = write(
        tmp_path, "swath:\n  cases:\n    - {mode: recursive-tsv, config: {page_size: 16}}\n"
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_a_config_key_that_has_a_row_field_of_its_own_is_refused(tmp_path: Path) -> None:
    """One way to say each thing: a reserved axis is a row field, not config."""
    path = write(
        tmp_path, "swath:\n  cases:\n    - {mode: recursive-tsv, config: {concurrency: 4}}\n"
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_a_row_stating_segments_compiles_the_real_capsules_split(tmp_path: Path) -> None:
    """`segments` is a reserved axis, stated flat on the row like `concurrency`."""
    adapter = bench.load_capsule("s3-fast-list")
    path = write(tmp_path, "s3-fast-list:\n  cases:\n    - {mode: ks-split, segments: 16}\n")
    case = load(path, adapters={**CAPSULES, "s3-fast-list": adapter}).cases[0]
    argv = adapter.compile(
        capsule.CommandRequest(
            case.mode,
            "b",
            "us-east-1",
            tool="s3-fast-list",
            config=dict(case.config),
            sink_dir="/sink",
            artifact_path="/staged/keyspace.ks",
        )
    )
    assert argv[-6:] == ("-k", "/staged/keyspace.ks", "-c", "16", "-o", "/sink/hints.input")


def test_a_hinted_row_without_segments_is_refused_at_resolution(tmp_path: Path) -> None:
    """`list-hinted` declares `segments` as `Stated`: the capsule has no number of
    its own to fold in, so a silent row is refused at load, not on a VM."""
    adapter = bench.load_capsule("s3-fast-list")
    path = write(tmp_path, "s3-fast-list:\n  cases:\n    - {mode: list-hinted, concurrency: 8}\n")
    with pytest.raises(bench.PlanError, match="segments"):
        load(path, adapters={**CAPSULES, "s3-fast-list": adapter})


def test_a_hinted_row_expands_to_the_listing_it_needs_and_nothing_else(tmp_path: Path) -> None:
    """The split the hinted mode also needs is its own attempt's inline setup, so
    the chain is the one link that produces a *shared* artifact — and the stated
    `segments` stays in the measurement's identity, which is where the cut count
    the run listed under belongs."""
    adapter = bench.load_capsule("s3-fast-list")
    path = write(tmp_path, "s3-fast-list:\n  cases:\n    - {mode: list-hinted, segments: 16}\n")
    case = load(path, adapters={**CAPSULES, "s3-fast-list": adapter}).cases[0]
    links = bench.expand_requirements(case, adapter)
    assert [link.mode for link in links] == ["list", "list-hinted"]
    # The bootstrap listing takes the capsule's own config: `segments` cuts the
    # artifact it produces, not the listing that produces it.
    assert dict(links[0].config) == {"mode": "list"}
    assert dict(case.config)["segments"] == 16


def test_an_inline_setup_the_capsule_cannot_build_is_refused_at_resolution(
    tmp_path: Path,
) -> None:
    """The inline exec never becomes a case of its own, so nothing else would
    compile it before an allocated VM did."""
    modes = {
        "split": capsule.Mode(
            product="text",
            fields=("key",),
            axes={"segments": capsule.Stated()},
            purpose_ceiling="preparation",
        ),
        "hinted": capsule.Mode(
            product="text",
            fields=("key",),
            inline="split",
            artifacts=PRODUCT,
            product_artifact=LISTING,
        ),
    }

    def refuse_split(request: capsule.CommandRequest) -> tuple[str, ...]:
        if request.mode == "split":
            raise capsule.CommandAdapterError("ks-tool split takes no such count")
        return ()

    adapter = capsule.LoadedCommandAdapter(
        build=refuse_split,
        fixed_command_prefix=("/bin/true",),
        config_keys=frozenset(),
        supports_unsigned=True,
        supports_signed=True,
        tool="s3-fast-list",
        functional_env={},
        modes=modes,
    )
    path = write(tmp_path, "s3-fast-list:\n  cases:\n    - {mode: hinted, segments: 16}\n")
    with pytest.raises(bench.PlanError, match="inline setup"):
        load(path, adapters={**CAPSULES, "s3-fast-list": adapter})


# ── what a row resolves to ───────────────────────────────────────────────────


def test_every_key_a_row_may_state_changes_the_case_it_resolves_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The law that makes the row vocabulary checkable rather than remembered.

    A row key that reaches neither the label nor the resolved case is a key two
    rows can differ on while the campaign files them as one attempt of one case.
    Adding a key to ``ROW_FIELDS`` without wiring it through fails here rather
    than in a campaign.
    """
    # Two legal values per key, both resolving to a shape the catalogue offers.
    pairs: dict[str, tuple[object, object]] = {
        "mode": ("recursive-tsv", "recursive-jsonl"),
        "purpose": ("measurement", "canary"),
        "statistic": ("timing", "rate"),
        "signed": (False, True),
        "concurrency": (4, 8),
        "segments": (16, 32),
        "vcpus": (4, 6),
        "memory_gb": (8, 16),
        "container_memory_gb": (4, 8),
        # The replay backend's own allocation. Two cases against differently
        # sized servers are two measurements, so these have to reach the case
        # exactly as the subject's own allocation does.
        "subject_vcpus": (1, 2),
        "replay_vcpus": (1, 2),
        "replay_memory_gb": (2, 4),
        "replay_parquet_connections": (64, 128),
        "replay_max_concurrent_requests": (32, 64),
        "replay_prefetch": (False, True),
        "replay_prefetch_max_windows": (96, 1024),
        "replay_heap_percent": (50, 75),
        "replay_delimiter_connections": (16, 32),
        "replay_response_buffer_budget_bytes": (268435456, 1073741824),
        "replay_list_index": (False, True),
        "replay_list_index_max_bytes": (33554432, 67108864),
        "replay_list_index_max_changes_per_page": (8, 64),
    }
    # An option newer than v0.6.0 resolves only on an image that takes it: the
    # fixture backend's digest stands for a build that takes every one, qualified
    # in a configuration that may set every one.
    monkeypatch.setitem(
        replay_contract.APPROVED_GO_REPLAY_IMAGES,
        "sha256:" + "b" * 64,
        replay_contract.ReplayImage(
            reference="example/replay-server:fixture",
            swath="v0.0.0",
            released=True,
            options=frozenset(replay_contract.GO_REPLAY_OPTIONS),
            qualified=True,
            qualified_options=frozenset(replay_contract.GO_REPLAY_OPTIONS),
        ),
    )
    assert set(pairs) == set(bench.ROW_FIELDS), "a row key with no coverage here"

    # Only this test sweeps the row axes, so only here does swath need to
    # declare them; every other test's default fixture stays axis-free.
    # `segments` is `Default` rather than `Stated` so the rows sweeping the
    # other keys may leave it silent.
    modes = {
        "recursive-tsv": capsule.Mode(
            product="text",
            fields=("key",),
            axes={
                "concurrency": capsule.Ceiling(64, "unverified"),
                "segments": capsule.Default(64, "unverified"),
            },
            artifacts=PRODUCT,
            product_artifact=LISTING,
        ),
        "recursive-jsonl": capsule.Mode(
            product="text", fields=("key",), artifacts=PRODUCT, product_artifact=LISTING
        ),
    }
    adapters = {
        **CAPSULES,
        "swath": fixture_capsule("swath", unsigned=True, signed=True, modes=modes),
    }

    # Every plan here carries a replay backend, so the `replay_*` rows have one
    # to size. It changes nothing for the other keys: a backend the rows do not
    # vary is a constant, exactly like the bucket.
    replay_block = (
        "replay:\n"
        "  capacity_status: calibrated\n"
        f"  server_image_uri: example/replay-server@sha256:{'b' * 64}\n"
        f"  fixture_sha256: {'a' * 64}\n"
        "  serving_mode: sorted\n"
        "  latency_model:\n"
        "    deadlines_ms: {worker_page: 247, pivot_probe: 41, structure_probe: 49}\n"
        "    scale: 1.0\n"
        "    jitter: none\n"
    )
    replay_defaults = (
        "  subject_vcpus: 1\n"
        "  replay_vcpus: 1\n  replay_memory_gb: 2\n"
        "  replay_parquet_connections: 64\n  replay_max_concurrent_requests: 32\n"
        "  replay_prefetch: false\n  replay_heap_percent: 50\n"
        "  container_memory_gb: 4\n"
    )

    def case(field: str, value: object, index: int) -> bench.Case:
        def integer_value() -> int:
            assert isinstance(value, int) and not isinstance(value, bool)
            return value

        directory = tmp_path / f"{field}-{index}"
        directory.mkdir()
        path = directory / "b.yaml"
        row = {"mode": "recursive-tsv"} | {field: value}
        # A server's share is carved out of the box, so a row sweeping the
        # server's size needs a box with room to sweep it in.
        if field in bench.REPLAY_FIELDS or field in {"container_memory_gb", "vcpus"}:
            box_vcpus = integer_value() if field == "vcpus" else 4
            row |= {"vcpus": box_vcpus, "memory_gb": 16}
            # Keep positive derived host CPU and memory headroom while the
            # independent server/subject allocation under test changes.
            subject_vcpus = integer_value() if field == "subject_vcpus" else 1
            replay_vcpus = integer_value() if field == "replay_vcpus" else 1
            subject_memory = integer_value() if field == "container_memory_gb" else 4
            replay_memory = integer_value() if field == "replay_memory_gb" else 2
            case_defaults = replay_defaults
            for name, setting in {
                "subject_vcpus": subject_vcpus,
                "replay_vcpus": replay_vcpus,
                "container_memory_gb": subject_memory,
                "replay_memory_gb": replay_memory,
            }.items():
                case_defaults = (
                    "\n".join(
                        f"  {name}: {setting}" if line.startswith(f"  {name}:") else line
                        for line in case_defaults.splitlines()
                    )
                    + "\n"
                )
        else:
            case_defaults = replay_defaults
        body = "swath:\n  cases:\n    - {" + ", ".join(f"{k}: {v}" for k, v in row.items()) + "}\n"
        document = MINIMAL.format(bucket="b", tools=textwrap.indent(body, "  "))
        document = document.replace("spec_version: 2", "spec_version: 3")
        document = document.replace("  vcpus: 2\n  memory_gb: 8\n", "  vcpus: 4\n  memory_gb: 16\n")
        document = document.replace("tools:\n", case_defaults + "tools:\n", 1)
        # A Go-only key is refused for the Java server, so its rows state Go,
        # which serves only a staged fixture.
        go = field in replay_contract.GO_ONLY_ALLOCATION_FIELDS
        backend = (
            replay_block
            + "  server_implementation: go\n"
            + "  fixture_uri: gs://fixtures/b/part-*.parquet\n"
            if go
            else replay_block
        )
        path.write_text(
            "auth_role: fixture-role\n" + backend + document,
            encoding="utf-8",
        )
        return load(path, adapters=adapters, instances={**INSTANCES, (6, 16): "six-vcpu"}).cases[0]

    for field, (before, after) in pairs.items():
        first, second = case(field, before, 0), case(field, after, 1)
        assert first.label != second.label, f"{field} does not reach the label"
        assert first != second, f"{field} does not reach the resolved case"


@pytest.mark.parametrize(
    ("before", "after"),
    (
        ("subject_vcpus: 1", "subject_vcpus: 2"),
        ("container_memory_gb: 2", "container_memory_gb: 7"),
        ("  replay_max_concurrent_requests: 16\n", ""),
        ("replay_prefetch: false", "replay_prefetch: 1"),
    ),
)
def test_replay_allocation_refuses_ambiguous_or_impossible_cases(
    tmp_path: Path, before: str, after: str
) -> None:
    """Protect exact allocation, non-overcommit, separate admission, and bool typing."""
    source = REPLAY_CANARY
    document = source.read_text(encoding="utf-8").replace(before, after, 1)
    path = tmp_path / source.name
    path.write_text(document, encoding="utf-8")
    with pytest.raises(bench.PlanError):
        bench.Plan.load(path)


def test_replay_measurement_refuses_uncalibrated_capacity(tmp_path: Path) -> None:
    source = REPLAY_CANARY
    path = tmp_path / source.name
    source_text = source.read_text(encoding="utf-8")
    path.write_text(source_text.replace("purpose: canary", "purpose: measurement", 1))
    with pytest.raises(bench.PlanError, match="capacity is not calibrated"):
        bench.Plan.load(path)


def test_a_row_may_demote_a_mode_below_its_ceiling_and_never_promote_it(
    tmp_path: Path,
) -> None:
    """`purpose` answers "should this timing be compared?", and the capsule caps it."""
    modes = {
        "recursive-tsv": capsule.Mode(
            product="text", fields=("key",), artifacts=PRODUCT, product_artifact=LISTING
        ),
        "hints": capsule.Mode(product="text", fields=("key",), purpose_ceiling="preparation"),
    }
    adapters = {
        **CAPSULES,
        "swath": fixture_capsule("swath", unsigned=True, signed=True, modes=modes),
    }
    body = "swath:\n  cases:\n    - {mode: recursive-tsv}\n    - {mode: hints}\n"
    measurement, preparation = load(write(tmp_path, body), adapters=adapters).cases
    # The default is the mode's own ceiling, so a mode that can only ever be a
    # preparation says so once, in the capsule.
    assert (measurement.purpose, preparation.purpose) == ("measurement", "preparation")

    demoted = write(
        tmp_path / "demoted", "swath:\n  cases:\n    - {mode: recursive-tsv, purpose: canary}\n"
    )
    assert load(demoted, adapters=adapters).cases[0].purpose == "canary"

    promoted = write(
        tmp_path / "promoted", "swath:\n  cases:\n    - {mode: hints, purpose: measurement}\n"
    )
    with pytest.raises(bench.PlanError, match="never promote"):
        load(promoted, adapters=adapters)


def test_a_purpose_or_statistic_outside_the_vocabulary_is_refused(tmp_path: Path) -> None:
    for row, expected in (
        ("{mode: recursive-tsv, purpose: important}", "purpose"),
        ("{mode: recursive-tsv, statistic: median}", "statistic"),
    ):
        path = write(tmp_path / expected, f"swath:\n  cases:\n    - {row}\n")
        with pytest.raises(bench.PlanError):
            load(path)


# ── refusals ─────────────────────────────────────────────────────────────────


def test_an_unknown_key_is_refused(tmp_path: Path) -> None:
    """An unknown key is a misspelling of a real one, and would silently do nothing."""
    path = write(tmp_path, ONE_CASE, extra="concurrency: 8\n")
    with pytest.raises(bench.PlanError):
        load(path)


def test_an_unsupported_spec_version_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, ONE_CASE)
    path.write_text(
        path.read_text(encoding="utf-8").replace("spec_version: 2", "spec_version: 3"),
        encoding="utf-8",
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_a_filename_that_disagrees_with_the_bucket_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, ONE_CASE, bucket="b")
    renamed = path.with_name("other.yaml")
    path.rename(renamed)
    with pytest.raises(bench.PlanError):
        load(renamed)


def test_a_row_without_a_mode_and_no_tool_default_is_refused(tmp_path: Path) -> None:
    """Omitting the mode means "the usual one", which has to exist somewhere."""
    path = write(tmp_path, "swath:\n  cases:\n    - {memory_gb: 4}\n")
    with pytest.raises(bench.PlanError):
        load(path, default_modes={"s3p": "ls"})


def test_a_subject_with_no_unsigned_path_must_be_given_a_role(tmp_path: Path) -> None:
    """s4cmd cannot list anonymously, so a plan with no role cannot run it."""
    path = write(tmp_path, "s4cmd:\n  cases:\n    - {mode: recursive}\n", auth_role=None)
    with pytest.raises(bench.PlanError):
        load(path, adapters={"s4cmd": fixture_capsule("s4cmd", unsigned=False, signed=True)})


def test_a_capsule_that_cannot_list_unsigned_signs_without_being_asked(tmp_path: Path) -> None:
    path = write(tmp_path, "s4cmd:\n  cases:\n    - {mode: recursive}\n", auth_role="a-role")
    adapters = {"s4cmd": fixture_capsule("s4cmd", unsigned=False, signed=True)}
    assert load(path, adapters=adapters).cases[0].auth_role == "a-role"


def test_a_capsule_that_can_do_both_lists_unsigned_unless_asked(tmp_path: Path) -> None:
    """Signing every one of ~1,000 requests is a different measurement, so it is opt-in."""
    body = (
        "aws-cli:\n  cases:\n"
        "    - {mode: s3api-v2-text}\n"
        "    - {mode: s3api-v2-text, signed: true}\n"
    )
    path = write(tmp_path, body, auth_role="a-role")
    adapters = {"aws-cli": fixture_capsule("aws-cli", unsigned=True, signed=True)}
    first, second = load(path, adapters=adapters).cases
    assert (first.auth_role, second.auth_role) == (None, "a-role")
    # The union rule: one row states `signed`, so both IDs render it.
    assert [c.label for c in (first, second)] == [
        "s3api-v2-text.signed-false",
        "s3api-v2-text.signed-true",
    ]
    # Signing is a different measurement, so the two rows are two cases.
    assert first != second


def test_asking_a_subject_for_a_stratum_it_cannot_issue_is_refused(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        "minio-mc:\n  cases:\n    - {mode: recursive, signed: true}\n",
        auth_role="a-role",
    )
    with pytest.raises(bench.PlanError):
        load(path, adapters={"minio-mc": fixture_capsule("minio-mc", unsigned=True, signed=False)})


def test_a_row_stating_the_schedule_is_refused(tmp_path: Path) -> None:
    """``timeout_s`` is in the fingerprint but not the ID, so two rows differing
    only there would render one ID and two fingerprints."""
    path = write(tmp_path, "swath:\n  cases:\n    - {mode: recursive-tsv, timeout_s: 60}\n")
    with pytest.raises(bench.PlanError):
        load(path)


def test_a_layer_stating_a_mode_is_refused(tmp_path: Path) -> None:
    """Eleven tools have eleven mode vocabularies, so nothing above a row has one."""
    tool_level = write(tmp_path, "swath:\n  mode: recursive-tsv\n  cases:\n    - {memory_gb: 4}\n")
    with pytest.raises(bench.PlanError):
        load(tool_level, default_modes={"swath": "recursive-tsv"})

    plan_level = write(tmp_path, ONE_CASE, bucket="c")
    plan_level.write_text(
        plan_level.read_text(encoding="utf-8").replace("  reps: 3", "  reps: 3\n  mode: list"),
        encoding="utf-8",
    )
    with pytest.raises(bench.PlanError):
        load(plan_level)


def test_defaults_given_as_a_list_is_refused(tmp_path: Path) -> None:
    """The plan-level sweep this schema does not have.

    A one-entry list and a fallback row mean the same thing; a two-entry list
    could mean either a cascade or a cross-product over every tool at once.
    """
    path = tmp_path / "b.yaml"
    path.write_text(
        "spec_version: 2\n"
        "bucket: b\n"
        "region: us-east-1\n"
        "defaults:\n"
        "  - {reps: 3, timeout_s: 3600, vcpus: 2, memory_gb: 8}\n"
        "  - {reps: 3, timeout_s: 3600, vcpus: 4, memory_gb: 8}\n"
        "tools:\n"
        "  aws-cli:\n"
        "    cases:\n"
        "      - {mode: s3api-v2-text}\n",
        encoding="utf-8",
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_a_tool_body_is_the_defaults_vocabulary_plus_its_rows() -> None:
    """``defaults`` and a tool body are the same shape; the tool body also carries
    the rows. Asserted so the sentence cannot rot away from the tuples."""
    assert ("cases", *bench.LAYER_FIELDS) == bench.TOOL_FIELDS
    assert not set(bench.ROW_FIELDS) & set(bench.SCHEDULE_FIELDS)
    assert "mode" not in bench.LAYER_FIELDS
    # The overlap is what a case is *and* can sensibly be defaulted: the
    # allocation -- the subject's and, where there is one, the replay backend's --
    # and which stratum it ran in.
    assert set(bench.ROW_FIELDS) & set(bench.LAYER_FIELDS) == {
        *bench.RESOURCE_FIELDS,
        *bench.REPLAY_FIELDS,
        *bench.REPLAY_OPTIONAL_ALLOCATION_FIELDS,
        "signed",
    }


def test_case_label_accepts_a_comma_delimited_capsule_value() -> None:
    label = bench.case_label(
        (("mode", "fanout-with-dirs"), ("shard_prefixes", "blend.2020,blend.2021"))
    )

    assert bench.CASE_LABEL_RE.fullmatch(label)


def test_incomplete_defaults_are_refused(tmp_path: Path) -> None:
    path = write(tmp_path, ONE_CASE)
    path.write_text(
        path.read_text(encoding="utf-8").replace("  memory_gb: 8\n", ""), encoding="utf-8"
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_a_yaml_bool_is_not_a_memory_size(tmp_path: Path) -> None:
    """YAML 1.1 reads a bare ``yes`` as True, and ``isinstance(True, int)`` holds."""
    path = write(
        tmp_path,
        """
        swath:
          cases:
            - {mode: recursive-tsv, memory_gb: yes}
        """,
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_running_and_excluding_the_same_tool_is_refused(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        ONE_CASE,
        extra="exclude:\n  - tool: aws-cli\n    reason: contradicts itself\n",
    )
    with pytest.raises(bench.PlanError):
        load(path)


def test_an_exclusion_without_a_reason_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, ONE_CASE, extra="exclude:\n  - tool: s3p\n")
    with pytest.raises(bench.PlanError):
        load(path)


# ── cross-checks ─────────────────────────────────────────────────────────────


def test_a_registered_tool_the_plan_ignores_is_refused(tmp_path: Path) -> None:
    """Registering a tool and forgetting a campaign is the mistake this catches."""
    loaded = load(write(tmp_path, ONE_CASE))
    with pytest.raises(bench.PlanError):
        bench.check_roster(loaded, {"aws-cli", "s5cmd"}, ())


def test_an_excluded_tool_satisfies_the_roster(tmp_path: Path) -> None:
    loaded = load(
        write(tmp_path, ONE_CASE, extra="exclude:\n  - tool: s5cmd\n    reason: not yet built\n")
    )
    bench.check_roster(loaded, {"aws-cli", "s5cmd"}, ())


def test_an_unregistered_tool_is_refused(tmp_path: Path) -> None:
    loaded = load(write(tmp_path, ONE_CASE))
    with pytest.raises(bench.PlanError):
        bench.check_roster(loaded, set(), ())


# ── late registrations ───────────────────────────────────────────────────────

LATE_TOOL = "late-tool"
"""A tool registered after every plan in the tree, which no plan mentions."""

FOURCAST_RUNG = (
    "benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml"
)
REPEATABILITY = "benchmark/plans/examples/repeatability/noaa-nws-rtofs-pds.yaml"


def _late_table(
    tmp_path: Path, body: str, *, root: Path = ROOT
) -> tuple[bench.LateRegistration, ...]:
    path = tmp_path / bench.LATE_REGISTRATIONS
    path.write_text(f"spec_version: 2\nlate_registrations:\n{body}")
    return bench.load_late_registrations(path, root=root)


def _entry(tool: str, *plans: str, root: Path = ROOT) -> str:
    """An entry binding each plan to its bytes now, as the helper renders it."""
    return bench.render_late_registration(tool, [(plan, _sha256(root / plan)) for plan in plans])


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "f" * 64


def _load_committed(plan: str) -> bench.Plan:
    if plan != REPEATABILITY:
        return bench.Plan.load(ROOT / plan)
    # The one plan that runs s4cmd, loaded as its own test above loads it.
    shared = bench.load_default_exclusions(bench.bench_dir() / "tools.yaml")
    return bench.Plan.load(
        ROOT / plan, default_exclusions=tuple(e for e in shared if e.tool != "s4cmd")
    )


def test_a_tool_registered_later_leaves_every_committed_plan_as_it_is(tmp_path: Path) -> None:
    """What a pending tool's branch does: one generated entry, and no plan file touched.

    Without the entry every committed plan refuses the new roster, so the entry
    is what passes it; with it, each plan keeps the bytes it is cited by. The
    committed table stays in force on both sides of the check.
    """
    inventory, skipped = bench.late_registration_inventory(LATE_TOOL)
    assert skipped == ()
    plans = [plan for plan, _ in inventory]
    assert {FOURCAST_RUNG, REPEATABILITY} <= set(plans)
    assert any("/go-screen-addendum-" in plan for plan in plans)
    before = {plan: (ROOT / plan).read_bytes() for plan in plans}
    registered = {*TOOLBOX_TOOLS, LATE_TOOL}
    committed = bench.load_late_registrations()
    table = (
        *committed,
        *_late_table(tmp_path, bench.render_late_registration(LATE_TOOL, inventory)),
    )
    for plan in plans:
        loaded = _load_committed(plan)
        with pytest.raises(bench.PlanError, match=f"does not mention {LATE_TOOL}"):
            bench.check_roster(loaded, registered, committed)
        bench.check_roster(loaded, registered, table)
    assert {plan: (ROOT / plan).read_bytes() for plan in plans} == before


def test_a_late_tool_enters_a_rung_through_an_addendum_and_nowhere_else(tmp_path: Path) -> None:
    """The rung's plan is exempt at its bytes; its addendum runs the tool; others must say."""
    root = tmp_path / "repo"
    stage = root / "benchmark/plans/campaigns/b-replay"
    adapters = {**CAPSULES, LATE_TOOL: fixture_capsule(LATE_TOOL, unsigned=True, signed=True)}
    rung = load(write(stage / "go-screen", ONE_CASE))
    addendum = load(
        write(
            stage / "go-screen-addendum-late",
            f"{LATE_TOOL}:\n  cases:\n    - {{mode: list}}\n",
            extra="exclude:\n  - {tool: aws-cli, reason: ran in the rung's own plan}\n",
        ),
        adapters=adapters,
    )
    later = load(write(stage / "next-rung", ONE_CASE))
    registered = {"aws-cli", LATE_TOOL}
    rung_path = "benchmark/plans/campaigns/b-replay/go-screen/b.yaml"
    addendum_path = "benchmark/plans/campaigns/b-replay/go-screen-addendum-late/b.yaml"
    entry = _entry(LATE_TOOL, rung_path, root=root)
    table = _late_table(tmp_path, entry, root=root)

    bench.check_roster(rung, registered, table)
    bench.check_roster(addendum, registered, table)
    with pytest.raises(bench.PlanError, match=f"does not mention {LATE_TOOL}"):
        bench.check_roster(later, registered, table)

    # A plan the entry names may not also run the tool, or state it a second time.
    both = _late_table(tmp_path, _entry(LATE_TOOL, rung_path, addendum_path, root=root), root=root)
    with pytest.raises(bench.PlanError, match=f"runs {LATE_TOOL}"):
        bench.check_roster(addendum, registered, both)
    restated = load(
        write(
            stage / "go-screen",
            ONE_CASE,
            extra=f"exclude:\n  - {{tool: {LATE_TOOL}, reason: added to a plan that ran}}\n",
        )
    )
    # Its bytes changed, so the exemption no longer holds, at load and at the check.
    with pytest.raises(bench.PlanError, match=f"exempts {rung_path} from {LATE_TOOL}"):
        bench.check_roster(restated, registered, table)
    with pytest.raises(bench.PlanError, match="its bytes hash to"):
        _late_table(tmp_path, entry, root=root)
    restamped = _late_table(tmp_path, _entry(LATE_TOOL, rung_path, root=root), root=root)
    with pytest.raises(bench.PlanError, match=f"excludes {LATE_TOOL}"):
        bench.check_roster(restated, registered, restamped)


def test_a_replaced_exempt_plan_loses_its_exemption(tmp_path: Path) -> None:
    """One field moved is a different plan, which must state the tool itself."""
    root = tmp_path / "repo"
    rung = write(root / "benchmark/plans/campaigns/b-replay/go-screen", ONE_CASE)
    rung_path = "benchmark/plans/campaigns/b-replay/go-screen/b.yaml"
    table = _late_table(tmp_path, _entry(LATE_TOOL, rung_path, root=root), root=root)
    rung.write_text(rung.read_text().replace("timeout_s: 3600", "timeout_s: 3599"))
    replaced = load(rung)
    with pytest.raises(bench.PlanError, match=f"at plan_sha256 {table[0].plans[0][1]}"):
        bench.check_roster(replaced, {"aws-cli", LATE_TOOL}, table)


@pytest.mark.parametrize("kind", ("file", "directory"))
def test_a_listed_path_that_is_a_symlink_is_refused(tmp_path: Path, kind: str) -> None:
    """Through a link, a listed path would stand for a plan the table does not name."""
    root = tmp_path / "repo"
    outside = write(tmp_path / "elsewhere", ONE_CASE)
    stage = root / "benchmark/plans/campaigns/b-replay"
    stage.mkdir(parents=True)
    if kind == "file":
        (stage / "go-screen").mkdir()
        (stage / "go-screen/b.yaml").symlink_to(outside)
    else:
        (stage / "go-screen").symlink_to(outside.parent, target_is_directory=True)
    rung_path = "benchmark/plans/campaigns/b-replay/go-screen/b.yaml"
    with pytest.raises(bench.PlanError, match="through a symlink"):
        _late_table(tmp_path, _entry(LATE_TOOL, rung_path, root=root), root=root)


def test_a_late_registration_naming_an_unregistered_tool_is_refused(tmp_path: Path) -> None:
    """Checked over the whole table, whichever plan is being checked."""
    table = _late_table(tmp_path, _entry("obstor", FOURCAST_RUNG))
    loaded = load(write(tmp_path, ONE_CASE))
    with pytest.raises(bench.PlanError, match=r"unregistered tool\(s\) obstor"):
        bench.check_roster(loaded, {"aws-cli"}, table)


_DIGEST = _sha256(ROOT / FOURCAST_RUNG)


@pytest.mark.parametrize(
    ("body", "match"),
    (
        (_entry(LATE_TOOL, FOURCAST_RUNG.replace("/go-screen/", "/go-screen-x/")), "not exist"),
        (_entry(LATE_TOOL, "/" + FOURCAST_RUNG), "canonical"),
        (_entry(LATE_TOOL, "benchmark/plans/../plans/tools.yaml"), "canonical"),
        (_entry(LATE_TOOL, "benchmark/plans/campaigns/*/go-screen/*.yaml"), "not exist"),
        (_entry(LATE_TOOL, FOURCAST_RUNG, FOURCAST_RUNG), "twice"),
        (_entry(LATE_TOOL, FOURCAST_RUNG) + _entry(LATE_TOOL, FOURCAST_RUNG), "twice"),
        (f"  - tool: {LATE_TOOL}\n    reason: r\n    plans: []\n", "names no plans"),
        (f"  - tool: {LATE_TOOL}\n    plans: [{{path: {FOURCAST_RUNG}}}]\n", "plan_sha256"),
        (f"  - tool: {LATE_TOOL}\n    reason: r\n    plans: [{FOURCAST_RUNG}]\n", "mapping"),
        (_entry(LATE_TOOL, FOURCAST_RUNG).replace(_DIGEST, _DIGEST.upper()), "lowercase"),
        (_entry(LATE_TOOL, FOURCAST_RUNG).replace(_DIGEST, "f" * 64), "its bytes hash to"),
        (
            _entry(LATE_TOOL, FOURCAST_RUNG).replace(
                f"  - tool: {LATE_TOOL}\n", f"  - tool: {LATE_TOOL}\n    tool: s5cmd\n"
            ),
            "repeated key 'tool'",
        ),
    ),
)
def test_a_malformed_late_registration_is_refused(tmp_path: Path, body: str, match: str) -> None:
    with pytest.raises(bench.PlanError, match=match):
        _late_table(tmp_path, body)


def test_the_committed_late_registrations_name_registered_tools() -> None:
    """The loader checks paths and bytes; this holds the tools to the registered set."""
    table = bench.load_late_registrations()
    assert {entry.tool for entry in table} <= bench_cli.registered_tools()


def test_the_helper_prints_an_entry_the_loader_accepts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bench_cli.resolve_plan_main(["--late-registration", LATE_TOOL]) == 0
    (entry,) = _late_table(tmp_path, capsys.readouterr().out)
    assert entry.plans == bench.late_registration_inventory(LATE_TOOL)[0]


def test_a_mode_the_adapter_lacks_is_refused(tmp_path: Path) -> None:
    """Caught before submission rather than at Batch runtime."""
    adapters = dict(CAPSULES)
    adapters["aws-cli"] = fixture_capsule(
        "aws-cli",
        unsigned=True,
        signed=True,
        modes={"s3-ls-recursive": _GENERIC_MODE},
    )
    with pytest.raises(bench.PlanError):
        load(write(tmp_path, ONE_CASE), adapters=adapters)


# ── the resolve-plan dry run ─────────────────────────────────────────────────


def test_resolve_plan_expands_the_committed_plan(capsys: pytest.CaptureFixture[str]) -> None:
    assert bench_cli.resolve_plan_main(["--bucket", "noaa-ghcn-pds"]) == 0
    out = capsys.readouterr().out
    assert "11 cases, 11 attempts" in out
    assert "list-hinted.segments-16" in out


def test_resolve_plan_emits_machine_readable_cases(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bench_cli.resolve_plan_main(["--bucket", "noaa-ghcn-pds", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["cases"]) == 11
    # The plan digest travels with the resolution so a submission can cite the
    # exact bytes it expanded.
    assert len(payload["plan_sha256"]) == 64


def test_resolve_plan_reports_a_bad_plan_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path, ONE_CASE, extra="concurrency: 8\n")
    assert bench_cli.resolve_plan_main(["--path", str(path), "--skip-roster"]) == 1
    assert "unknown key" in capsys.readouterr().err


def test_every_registered_tool_is_discoverable() -> None:
    """The roster check is only as good as the set it compares against.

    Fifteen, with Swath's Go capsule at ``tools/swath/``, obstore, Daft at
    ``tools/daft/``, DataChain and disky; the retired Java capsule keeps its build
    declaration as a record and is excluded by name.
    """
    assert bench_cli.registered_tools() == set(TOOLBOX_TOOLS)
    assert len(bench_cli.registered_tools()) == 15
    assert "daft" in bench_cli.registered_tools()
    assert "datachain" in bench_cli.registered_tools()
    assert "disky" in bench_cli.registered_tools()
    assert "swath" in bench_cli.registered_tools()
    assert "swath-java" not in bench_cli.registered_tools()


def test_the_frozen_release_tag_and_the_java_replay_refusal_name_one_tag() -> None:
    """Load-time and render-time refusals send an operator to the same place."""
    from benchmark.drivers import gcp_batch

    assert bench.frozen_releases()[FROZEN_RELEASE].tag == gcp_batch.JAVA_REPLAY_RELEASE_TAG
    assert FROZEN_TAG == gcp_batch.JAVA_REPLAY_RELEASE_TAG


@pytest.mark.parametrize("bucket", ["public.rules", "public.terms", "spot-rates"])
def test_the_inventory_lists_a_plan_named_like_a_companion_file(
    tmp_path: Path, bucket: str
) -> None:
    """A rules, terms or rates file beside plans is not a plan; a plan with such a name is one."""
    stage = tmp_path / "benchmark/plans/stage"
    stage.mkdir(parents=True)
    plan = (ROOT / REPEATABILITY).read_text().replace("noaa-nws-rtofs-pds", bucket)
    (stage / f"{bucket}.yaml").write_text(plan)
    (stage / "other.rules.yaml").write_text("plan_sha256: abc\n")
    (stage / "screen.terms.yaml").write_text("ceiling_usd: '25'\n")
    listed, skipped = bench.late_registration_inventory(LATE_TOOL, root=tmp_path)
    assert [path for path, _ in listed] == [f"benchmark/plans/stage/{bucket}.yaml"]
    assert skipped == ()


def test_the_instrument_qualification_arms_differ_only_as_declared() -> None:
    """A drift guard on the committed qualification plans: the old arm resolves
    to the NARA rung's own settings, new-a differs from it only in the server
    image, and new-b only in the image and the two declared index fields.

    It compares resolved settings (replay document, mode, config, resources,
    timeout, role, purpose, repetitions), and then recomputes the old arm's
    case ids with the tool and platform slices the NARA receipt records for
    the rung's two cells: they are the rung's recorded ids. Under a rebuilt
    toolbox both arms get new ids."""
    nara = ROOT / "benchmark/plans/campaigns/nara-replay"
    stage = nara / "instrument-qualification-8506a81af0be"

    def cases(path: Path) -> dict[tuple[str, str], dict[str, object]]:
        loaded = bench.Plan.load(path)
        resolved: dict[tuple[str, str], dict[str, object]] = {}
        for case in loaded.cases:
            assert case.replay is not None
            resolved[(case.tool, case.label)] = {
                "replay": json.loads(case.replay.canonical_json()),
                "rest": (
                    case.mode,
                    json.dumps(dict(case.config), sort_keys=True),
                    case.resources,
                    case.timeout_s,
                    case.auth_role,
                    case.purpose,
                    case.reps,
                ),
            }
        return resolved

    rung = cases(nara / "go-screen/nara-1950-census.yaml")
    old = cases(stage / "old/nara-1950-census.yaml")
    new_a = cases(stage / "new-a/nara-1950-census.yaml")
    new_b = cases(stage / "new-b/nara-1950-census.yaml")
    assert set(old) == set(new_a) == set(new_b) and len(old) == 2
    build = (
        "us-east1-docker.pkg.dev/varve-oss/s3-listing-study/swath-replay"
        "@sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0"
    )
    for key, cell in old.items():
        assert rung[key]["replay"] == cell["replay"] and rung[key]["rest"] == cell["rest"]
        expected_a = json.loads(json.dumps(cell["replay"]))
        expected_a["backend"]["server_image_uri"] = build
        assert new_a[key]["replay"] == expected_a and new_a[key]["rest"] == cell["rest"]
        expected_b = json.loads(json.dumps(expected_a))
        expected_b["allocation"].update(
            replay_list_index_max_changes_per_page=1000000,
            replay_list_index_max_bytes=268435456,
        )
        assert new_b[key]["replay"] == expected_b and new_b[key]["rest"] == cell["rest"]

    from benchmark import campaign

    receipt = json.loads((ROOT / "receipts/nara-go-screen-20261216/receipt.json").read_text())
    resolved = receipt["resolved_cases"]
    plan = bench.Plan.load(stage / "old/nara-1950-census.yaml")
    recorded = {"s7cmd": "s7cmd.13d9eeb44e9a", "s3p": "s3p.f65153832eb5"}
    for case in plan.cases:
        inputs = resolved[recorded[case.tool]]
        minted, _ = campaign.case_identity(
            case,
            auth_role=case.auth_role,
            target_bucket=plan.bucket,
            target_region=plan.region,
            location=inputs["environment"]["location"],
            tool_slice=inputs["tool_slice_sha256"],
            platform=inputs["platform_sha256"],
        )
        assert minted == recorded[case.tool]


_CAMPAIGNS = ROOT / "benchmark/plans/campaigns"
# Each screen-controls plan, and the plans whose cells it repeats.
_SCREEN_CONTROLS = {
    "fourcast-replay/screen-controls-20261217/noaa-nws-fourcastnetgfs-pds.yaml": (
        "fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml",
        "fourcast-replay/go-screen-addendum-s7cmd-depth/noaa-nws-fourcastnetgfs-pds.yaml",
        "fourcast-replay/go-screen-addendum-daft/noaa-nws-fourcastnetgfs-pds.yaml",
    ),
    "nara-replay/screen-controls-20261217/nara-1950-census.yaml": (
        "nara-replay/go-screen/nara-1950-census.yaml",
        "nara-replay/go-screen-addendum-daft/nara-1950-census.yaml",
    ),
}
# The two revisits, the only cells whose limit moves: (tool, mode, width or prefix count).
_REVISIT_TIMEOUTS: dict[tuple[str, str, object], int] = {
    ("ps3", "list", 5000): 7200,
    ("rclone", "recursive-walk", 8): 5400,
}


@pytest.mark.parametrize("relative", sorted(_SCREEN_CONTROLS))
def test_a_screen_control_repeats_its_original_cell_on_the_qualified_build(relative: str) -> None:
    """A drift guard on the screen-controls plans: each cell resolves to exactly
    one original cell, with the same mode, config, resources, role, purpose and
    repetitions, and the same replay document except the server image, which is
    the build in its qualified configuration; the limit moves only for the two
    revisits."""
    build = (
        "us-east1-docker.pkg.dev/varve-oss/s3-listing-study/swath-replay"
        "@sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0"
    )
    originals = [
        case
        for path in _SCREEN_CONTROLS[relative]
        for case in bench.Plan.load(_CAMPAIGNS / path).cases
    ]

    def key(case: bench.Case) -> tuple[str, str, str]:
        return case.tool, case.mode, json.dumps(dict(case.config), sort_keys=True)

    controls = bench.Plan.load(_CAMPAIGNS / relative).cases
    assert controls
    for control in controls:
        (original,) = [case for case in originals if key(case) == key(control)]
        assert control.replay is not None and original.replay is not None
        expected = json.loads(original.replay.canonical_json())
        expected["backend"]["server_image_uri"] = build
        assert json.loads(control.replay.canonical_json()) == expected
        assert (
            control.resources,
            control.auth_role,
            control.purpose,
            control.reps,
            control.heap_percent,
        ) == (
            original.resources,
            original.auth_role,
            original.purpose,
            original.reps,
            original.heap_percent,
        )
        assert original.timeout_s == 1800
        config = dict(control.config)
        knob = config.get("prefix_count", config.get("concurrency"))
        assert control.timeout_s == _REVISIT_TIMEOUTS.get((control.tool, control.mode, knob), 1800)


QUALIFICATION_STAGE = (
    ROOT / "benchmark/plans/campaigns/nara-replay/instrument-qualification-8506a81af0be"
)
BUILD_DIGEST = "sha256:0ab7ef2227fe923b76ac0efbc303c42ea3358b31c15745cf150d0f53acc191a0"


@pytest.fixture
def unqualified_build(monkeypatch: pytest.MonkeyPatch) -> replay_contract.ReplayImage:
    """The build's entry as unqualified, whatever its committed state is."""
    from dataclasses import replace

    entry = replace(replay_contract.APPROVED_GO_REPLAY_IMAGES[BUILD_DIGEST], qualified=False)
    monkeypatch.setitem(replay_contract.APPROVED_GO_REPLAY_IMAGES, BUILD_DIGEST, entry)
    return entry


def test_an_unqualified_image_loads_only_in_its_own_qualification_stage(
    tmp_path: Path, unqualified_build: replay_contract.ReplayImage
) -> None:
    """Its own stage under the repository's campaign tree, and nowhere else: not a
    matching directory outside the tree, nor a screen stage inside it."""
    source = QUALIFICATION_STAGE / "new-a/nara-1950-census.yaml"
    assert len(bench.Plan.load(source).cases) == 2
    outside = (
        tmp_path
        / "benchmark/plans/campaigns/nara-replay/instrument-qualification-8506a81af0be"
        / "new-a/nara-1950-census.yaml"
    )
    outside.parent.mkdir(parents=True)
    outside.write_bytes(source.read_bytes())
    with pytest.raises(bench.PlanError) as refused:
        bench.Plan.load(outside)
    message = str(refused.value)
    assert "is listed but not qualified" in message
    assert "swath-replay:main-8506a81af0be" in message
    assert "docs/methodology.md" in message
    assert "instrument-qualification-8506a81af0be/" in message
    # The released image is qualified: its plans load wherever they sit.
    released = tmp_path / "anywhere/nara-1950-census.yaml"
    released.parent.mkdir(parents=True)
    released.write_bytes(
        (
            ROOT / "benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml"
        ).read_bytes()
    )
    assert bench.Plan.load(released).cases


@pytest.mark.parametrize(
    ("relative", "inside"),
    [
        ("nara-replay/instrument-qualification-8506a81af0be/new-a/nara-1950-census.yaml", True),
        ("nara-replay/instrument-qualification-8506a81af0be/nara-1950-census.yaml", True),
        # The stage name as a file, not a directory.
        ("nara-replay/instrument-qualification-8506a81af0be", False),
        # Another build's stage, or the stage one level too deep or too shallow.
        ("nara-replay/instrument-qualification-000000000000/nara-1950-census.yaml", False),
        ("instrument-qualification-8506a81af0be/nara-replay/nara-1950-census.yaml", False),
        ("nara-replay/go-screen/instrument-qualification-8506a81af0be/x.yaml", False),
    ],
)
def test_the_qualification_stage_is_one_directory_of_the_campaign_tree(
    unqualified_build: replay_contract.ReplayImage, relative: str, inside: bool
) -> None:
    campaigns = ROOT / "benchmark/plans/campaigns"
    assert (
        replay_contract.in_qualification_stage(unqualified_build, campaigns / relative, campaigns)
        is inside
    )


def test_the_qualified_build_takes_only_its_qualified_configuration_outside_its_stage(
    tmp_path: Path,
) -> None:
    """The committed build is qualified as new-a, the image with its own options
    at their defaults: a plan anywhere may name it, but only its stage's plans may
    ask it for a newer option, as new-b does."""
    entry = replay_contract.APPROVED_GO_REPLAY_IMAGES[BUILD_DIGEST]
    assert entry.qualified and entry.qualified_options == frozenset()
    for arm, refused in (("new-a", False), ("new-b", True)):
        source = QUALIFICATION_STAGE / arm / "nara-1950-census.yaml"
        assert len(bench.Plan.load(source).cases) == 2
        moved = tmp_path / arm / "nara-1950-census.yaml"
        moved.parent.mkdir(parents=True)
        moved.write_bytes(source.read_bytes())
        if not refused:
            assert len(bench.Plan.load(moved).cases) == 2
            continue
        with pytest.raises(bench.PlanError) as refusal:
            bench.Plan.load(moved)
        message = str(refusal.value)
        assert "qualified in a configuration that sets none of its newer options" in message
        assert "replay_list_index_max_changes_per_page" in message
        assert "instrument-qualification-8506a81af0be/" in message


def test_a_qualified_configuration_sets_only_options_its_image_takes() -> None:
    with pytest.raises(ValueError, match="only options the image takes"):
        replay_contract.ReplayImage(
            reference="example/replay-server:fixture",
            swath="v0.0.0",
            released=True,
            qualified=True,
            qualified_options=frozenset({replay_contract.GO_REPLAY_OPTION_HEAD_OBJECT}),
        )
