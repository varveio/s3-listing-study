from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from pathlib import Path

import pytest

from benchmark import build_image, campaign
from benchmark.contract import TOOLBOX_TOOLS

ROOT = Path(__file__).parents[2]
RECIPE = (ROOT / "benchmark/build/Dockerfile").read_text()


def slices(source: str) -> tuple[dict[str, str], str]:
    """Slice digests over one recipe text, with the capsule facts held constant."""
    facts = {
        tool: {name: f"{tool}:{name}" for name in build_image.TOOL_SLICE_FACTS}
        for tool in build_image.TOOL_STAGES
    }
    return build_image.slice_digests(
        build_image.attribute_recipe(source), facts, "a" * 64, "e" * 40
    )


def built_document(*, toolbox_digest: str = "d" * 64) -> list[dict[str, object]]:
    return [
        {
            "Architecture": "amd64",
            "Os": "linux",
            "Config": {
                "User": "10001:10001",
                "WorkingDir": "/home/s3study",
                "Entrypoint": ["/usr/bin/python3", "/opt/benchmark/benchmark/measure.py"],
                "Labels": {
                    build_image.TOOLBOX_LABEL: toolbox_digest,
                    build_image.TOOLBOX_RECIPE_LABEL: "c" * 64,
                    "io.varve.s3-listing-study.harness-revision": "e" * 40,
                },
            },
        }
    ]


def test_registered_recipes_form_the_exact_toolbox() -> None:
    selections = build_image.registered_selections(ROOT)
    assert set(selections) == TOOLBOX_TOOLS
    manifest, digest = build_image.toolbox_manifest(selections, ROOT, "e" * 40)
    assert len(digest) == 64
    assert manifest["schema_version"] == 3
    assert (
        manifest["toolbox_recipe_sha256"]
        == hashlib.sha256((ROOT / "benchmark/build/Dockerfile").read_bytes()).hexdigest()
    )
    tools = manifest["tools"]
    assert isinstance(tools, dict)
    assert all("recipe_sha256" in value for value in tools.values())
    assert all("build_inputs_sha256" in value for value in tools.values())
    metadata = build_image.final_image_metadata(manifest, selections, digest, "e" * 40)
    assert metadata["schema_version"] == 5
    assert metadata["toolbox_manifest_sha256"] == digest


def test_built_config_binds_runtime_and_aggregate_identity() -> None:
    build_image.validate_built_config(built_document(), "d" * 64, "c" * 64, "e" * 40)
    wrong = built_document(toolbox_digest="a" * 64)
    with pytest.raises(build_image.BuildError, match="toolbox label"):
        build_image.validate_built_config(wrong, "d" * 64, "c" * 64, "e" * 40)


def test_dockerfile_is_self_contained_and_checksum_pinned() -> None:
    source = (ROOT / "benchmark/build/Dockerfile").read_text()
    assert "_PARENT" not in source
    assert "SHARED_BASE" not in source
    # obstore's stage fetches two wheels: the subject's and its one dependency's.
    # DataChain's fetches one, its own; pip installs its locked closure by hash.
    # disky's fetches three: uv, CPython and its source archive.
    assert source.count("ADD --checksum=sha256:") == 18
    for stage in (
        "aws_cli_install",
        "daft_install",
        "datachain_install",
        "minio_mc_install",
        "obstore_install",
        "ps3_install",
        "rclone_install",
        "s3_fast_list_build",
        "s3kor_install",
        "s3p_install",
        "s5cmd_install",
        "s7cmd_install",
        "swath_install",
        "disky_install",
    ):
        assert f"AS {stage}" in source
    final_stage = source.index("FROM runtime_base AS toolbox")
    assert "ADD --checksum" not in source[final_stage:]


def test_toolbox_context_contains_only_runtime_adapters_and_exact_build_inputs() -> None:
    policy = (ROOT / "benchmark/build/Dockerfile.dockerignore").read_text().splitlines()
    assert policy == [
        "*",
        # Only the importable package and the one build input the image needs;
        # plans/, tests/, and the README stay out of the worker image.
        "!benchmark/src/benchmark/",
        "!benchmark/src/benchmark/**",
        "!benchmark/build/requirements-worker.txt",
        "!tools/",
        "!tools/*/",
        "!tools/*/adapter/",
        "!tools/*/adapter/*.py",
        # The retired Java Swath capsule is history, not a subject: its adapter
        # stays out of the worker image.
        "tools/swath-java",
        "!tools/daft/build/",
        "!tools/daft/build/requirements.txt",
        "!tools/daft/build/daft_list.py",
        "!tools/s3-fast-list/build/",
        "!tools/s3-fast-list/build/Cargo.lock",
        "!tools/obstore/build/",
        "!tools/obstore/build/requirements.txt",
        "!tools/obstore/build/obstore_list.py",
        "!tools/s4cmd/build/",
        "!tools/s4cmd/build/requirements.txt",
        "!tools/s3p/build/",
        "!tools/s3p/build/package.json",
        "!tools/s3p/build/package-lock.json",
        "!tools/datachain/build/",
        "!tools/datachain/build/requirements.txt",
        "!tools/datachain/build/datachain-list.py",
        "!tools/disky/build/",
        "!tools/disky/build/build-constraints.txt",
        "**/__pycache__",
        "**/*.pyc",
    ]
    required_inputs = {
        "tools/daft/build/requirements.txt",
        "tools/daft/build/daft_list.py",
        "tools/obstore/build/requirements.txt",
        "tools/obstore/build/obstore_list.py",
        "tools/s3-fast-list/build/Cargo.lock",
        "tools/s3p/build/package.json",
        "tools/s3p/build/package-lock.json",
        "tools/datachain/build/requirements.txt",
        "tools/datachain/build/datachain-list.py",
        "tools/disky/build/build-constraints.txt",
    }
    assert all((ROOT / path).is_file() for path in required_inputs)
    assert all((ROOT / "tools" / tool / "adapter").is_dir() for tool in TOOLBOX_TOOLS)


def test_consolidated_recipe_and_s3p_lock_are_manifest_inputs(tmp_path: Path) -> None:
    selections = build_image.registered_selections(ROOT)
    manifest, _ = build_image.toolbox_manifest(selections, ROOT, "e" * 40)
    tools = manifest["tools"]
    assert isinstance(tools, dict)
    s3p = tools["s3p"]
    assert isinstance(s3p, dict)
    copied: list[Path] = []
    for relative in (
        "tools/s3p/build/image.json",
        "tools/s3p/build/Dockerfile",
        "tools/s3p/build/package.json",
        "tools/s3p/build/package-lock.json",
    ):
        source = ROOT / relative
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())
        copied.append(destination)
    before = build_image._input_digest(tmp_path, copied)
    assert s3p["build_inputs_sha256"] == before
    lock = copied[-1]
    lock.write_bytes(lock.read_bytes() + b"\n")
    assert build_image._input_digest(tmp_path, copied) != before


def test_declared_artifact_must_appear_in_executed_stage() -> None:
    selections = build_image.registered_selections(ROOT)
    source = (ROOT / "benchmark/build/Dockerfile").read_text()
    broken = source.replace(selections["aws-cli"].tool_artifact_locator, "https://invalid.test/aws")
    with pytest.raises(build_image.BuildError, match="aws-cli"):
        build_image.validate_executed_sources(selections, ROOT, broken)


def test_a_container_image_artifact_must_be_the_pinned_parent_of_its_stage() -> None:
    """The container-image branch, with no registered capsule currently shipping one.

    The retired Java Swath capsule was the one container-image subject; until a
    registered capsule declares that kind again, s3-fast-list's digest-pinned
    `rust` base stands in for it so the check keeps a test.
    """
    selections = dict(build_image.registered_selections(ROOT))
    source = (ROOT / "benchmark/build/Dockerfile").read_text()
    match = re.search(
        r"^FROM (?P<base>\S+)@sha256:(?P<digest>[0-9a-f]{64}) AS s3_fast_list_build$",
        source,
        re.MULTILINE,
    )
    assert match is not None
    selections["s3-fast-list"] = dataclasses.replace(
        selections["s3-fast-list"],
        tool_artifact_kind="container-image",
        tool_artifact_locator=match.group("base"),
        tool_artifact_sha256=match.group("digest"),
    )
    build_image.validate_executed_sources(selections, ROOT, source)
    broken = source.replace(match.group("digest"), "0" * 64)
    with pytest.raises(build_image.BuildError, match="s3-fast-list"):
        build_image.validate_executed_sources(selections, ROOT, broken)


def test_a_pinned_base_digest_moves_only_the_slice_that_reaches_it() -> None:
    match = re.search(r"^FROM (?P<base>\S+) AS s3_fast_list_build$", RECIPE, re.MULTILINE)
    assert match is not None
    base = match.group("base")
    bumped = RECIPE.replace(base, f"{base.split('@')[0]}@sha256:{'0' * 64}")
    before, before_platform = slices(RECIPE)
    after, after_platform = slices(bumped)
    assert after["s3-fast-list"] != before["s3-fast-list"]
    assert after_platform == before_platform
    assert {tool: after[tool] for tool in after if tool != "s3-fast-list"} == {
        tool: before[tool] for tool in before if tool != "s3-fast-list"
    }


@pytest.mark.parametrize(
    ("before", "after", "error"),
    [
        ("# slice: s7cmd", "# slice: s8cmd", "unregistered tool"),
        ("COPY --from=s5cmd_install", "COPY --from=absent_stage", "unknown stage"),
        (
            "COPY --from=s5cmd_install",
            "# slice: s5cmd\nCOPY --from=s5cmd_install",
            "attributes itself",
        ),
    ],
)
def test_unpartitionable_recipe_is_refused(before: str, after: str, error: str) -> None:
    with pytest.raises(build_image.BuildError, match=error):
        build_image.attribute_recipe(RECIPE.replace(before, after))


def test_a_tool_whose_stage_is_unreachable_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(build_image.TOOL_STAGES, "s5cmd", "absent_stage")
    with pytest.raises(build_image.BuildError, match="unreachable"):
        build_image.attribute_recipe(RECIPE)


def test_a_twelfth_tool_leaves_the_platform_and_every_slice_byte_identical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before, before_platform = slices(RECIPE)
    extended = RECIPE.replace(
        "FROM runtime_base AS toolbox",
        "FROM runtime_base AS twelfth_install\n"
        "RUN install -m 0755 /bin/true /usr/local/bin/twelfth\n\n"
        "FROM runtime_base AS toolbox",
    ).replace(
        "COPY --from=aws_cli_install",
        "COPY --from=twelfth_install /usr/local/bin/twelfth /usr/local/bin/twelfth\n"
        "COPY --from=aws_cli_install",
        1,
    )
    monkeypatch.setitem(build_image.TOOL_STAGES, "twelfth", "twelfth_install")
    after, after_platform = slices(extended)
    assert after_platform == before_platform
    assert {tool: after[tool] for tool in before} == before


def test_schema_5_image_set_round_trips_through_the_controller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The build emits the controller's set, so nothing hand-filters it.

    `image-metadata.json` carries `executable` and an image set carrying it is
    refused — the projection is the build's job, and this is the round trip that
    says so.
    """
    monkeypatch.setattr(build_image, "assert_clean_revision", lambda root, revision: None)
    uri = f"us-docker.pkg.dev/p/r/toolbox@sha256:{'1' * 64}"
    document = build_image.image_set_document(ROOT, "e" * 40, uri)
    tools = document["tools"]
    assert isinstance(tools, dict)
    assert not any("executable" in facts for facts in tools.values())
    path = tmp_path / "images.json"
    path.write_text(json.dumps(document))
    image_set = campaign.load_image_set(path, set(TOOLBOX_TOOLS))
    assert image_set.image_uri == uri
    assert set(image_set.tools) == TOOLBOX_TOOLS
    assert len({image["platform_sha256"] for image in image_set.tools.values()}) == 1
    assert len({image["tool_slice_sha256"] for image in image_set.tools.values()}) == len(
        TOOLBOX_TOOLS
    )
