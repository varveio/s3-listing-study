"""Command-adapter and build-fact boundary tests."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import quote

import pytest

from benchmark.adapters import compile_command
from benchmark.runtime.build_selection import (
    BuildSelectionError,
    adapter_bundle_sha256,
    load_registered_selection,
)
from benchmark.runtime.command_adapter import (
    HEAP_PERCENT,
    Ceiling,
    CommandAdapterError,
    CommandRequest,
    Default,
    Fixed,
    Inert,
    LoadedCommandAdapter,
    Mode,
    Stated,
    load_command_adapter,
    shared_axis_values,
)

PRODUCT = {"listing": "listing.txt"}
LISTING = "listing"
"""What a fixture mode publishes its measured product as."""

ROOT = Path(__file__).parents[2]
TOOLS = (
    "aws-cli",
    "daft",
    "datachain",
    "disky",
    "minio-mc",
    "obstore",
    "ps3",
    "rclone",
    "s3-fast-list",
    "s3kor",
    "s3p",
    "s4cmd",
    "s5cmd",
    "s7cmd",
    "swath",
)
BUCKET = "bucket-x"
REGION = "region-y"
SINK = "/sink"
ARTIFACT = "/staged/artifact"
ENDPOINT = "http://127.0.0.1:19090"
"""Where the engine staged the artifact a consuming mode reads — the inbound
counterpart of :data:`SINK`. A consuming capsule refuses an empty one rather
than inventing a path, so every consuming mode is driven with this."""

REQUIRED_CONFIG: dict[tuple[str, str], dict[str, object]] = {
    # `-c` on `ks-tool split` is the segment count, not the listing width, so it
    # is no axis and carries no declared default: the plan states it or the
    # preparation refuses.
    ("s3-fast-list", "ks-split"): {"segments": 1000},
    ("s5cmd", "fanout-with-dirs"): {"shard_initials": ".0"},
    # disky's -P defaults to the host's processor count, so the plan states it.
    ("disky", "adaptive"): {"concurrency": 2},
}
"""Config a mode structurally cannot compile without, stated here rather than
defaulted in a capsule."""

MODE_EXECUTABLES: dict[tuple[str, str], tuple[str, ...]] = {
    ("s3-fast-list", "ks-split"): ("/usr/bin/ks-tool",),
    ("s5cmd", "fanout-with-dirs"): (
        "/usr/bin/python3",
        "/opt/benchmark/tools/s5cmd/adapter/fanout.py",
    ),
    ("s5cmd", "fanout-fixture-with-dirs"): (
        "/usr/bin/python3",
        "/opt/benchmark/tools/s5cmd/adapter/fanout.py",
    ),
}
"""Modes that run a capsule's *second* executable. Written out here, not read
from the capsule, so the binary a mode runs stays an independent expectation --
`build/image.json` registers the primary only and covers no other."""
REGIONS = (REGION, "eu-west-3")
PREFIXES = ("", "p x/雪/")
Q_CONTENTS = "Contents[].[Key,Size,ETag,LastModified,StorageClass]"
Q_VERSIONS = "Versions[].[Key,Size,ETag,LastModified,StorageClass]"


def adapter_path(tool: str) -> Path:
    return ROOT / "tools" / tool / "adapter" / "command.py"


def load_module(tool: str) -> ModuleType:
    path = adapter_path(tool)
    spec = importlib.util.spec_from_file_location(f"_command_test_{tool.replace('-', '_')}", path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _aws(mode: str, prefix: str) -> tuple[str, ...]:
    if mode == "s3api-v2-remainder":
        return (
            "s3api",
            "list-objects-v2",
            "--bucket",
            BUCKET,
            "--region",
            REGION,
            "--no-sign-request",
            "--delimiter",
            "/",
            "--query",
            Q_CONTENTS,
            "--output",
            "text",
        )
    if mode.startswith("s3-ls-"):
        recursive = ("--recursive",) if mode == "s3-ls-recursive" else ()
        return (
            "s3",
            "ls",
            f"s3://{BUCKET}/{prefix}",
            *recursive,
            "--region",
            REGION,
            "--no-sign-request",
        )
    operation, query, output = {
        "s3api-v2-text": ("list-objects-v2", Q_CONTENTS, "text"),
        "s3api-v2-json": ("list-objects-v2", None, "json"),
        "s3api-v2-yamlstream": ("list-objects-v2", None, "yaml-stream"),
        "s3api-v1-text": ("list-objects", Q_CONTENTS, "text"),
        "s3api-versions-text": ("list-object-versions", Q_VERSIONS, "text"),
        "s3api-v2-delimiter": ("list-objects-v2", None, "json"),
    }[mode]
    argv = ["s3api", operation, "--bucket", BUCKET, "--region", REGION, "--no-sign-request"]
    if mode == "s3api-v2-delimiter":
        argv.extend(("--delimiter", "/"))
    if prefix:
        argv.extend(("--prefix", prefix))
    if query:
        argv.extend(("--query", query))
    return *argv, "--output", output


def _minio(mode: str, prefix: str) -> tuple[str, ...]:
    target = f"s3/{BUCKET}/{prefix}"
    return {
        "recursive": ("ls", "--recursive", target),
        "recursive-json": ("--json", "ls", "--recursive", target),
        "shallow": ("ls", target),
        "shallow-json": ("--json", "ls", target),
        "versions-json": ("--json", "ls", "--versions", "--recursive", target),
        "find": ("find", target),
        "find-json": ("--json", "find", target),
    }[mode]


def _ps3(mode: str, prefix: str) -> tuple[str, ...]:
    if prefix:
        raise CommandAdapterError("pS3 has no prefix")
    operation = {
        "list": "list-objects-v2",
        "list-versions": "list-object-versions",
        "head": "head-objects",
    }[mode]
    return operation, "--bucket", BUCKET, "--region", REGION


def _rclone(mode: str, prefix: str) -> tuple[str, ...]:
    backend = f"s3,provider=AWS,region={REGION}" + (",list_version=1" if mode == "listv1" else "")
    remote = f":{backend}:{BUCKET}" + (f"/{prefix}" if prefix else "")
    standard = ("--files-only", "--use-server-modtime", "--no-mimetype")
    return {
        "recursive-fastlist": ("lsjson", "--fast-list", *standard, "-R", remote),
        "recursive-hierarchical": ("lsjson", *standard, "-R", remote),
        "recursive-walk": (
            "lsjson",
            *standard,
            "--disable",
            "ListR",
            "--checkers",
            "8",
            "-R",
            remote,
        ),
        "recursive-walk-with-dirs": (
            "lsjson",
            "--use-server-modtime",
            "--no-mimetype",
            "--disable",
            "ListR",
            "--checkers",
            "8",
            "-R",
            remote,
        ),
        "delimiter-shallow": ("lsjson", "--use-server-modtime", "--no-mimetype", remote),
        "listv1": ("lsjson", "--fast-list", *standard, "-R", remote),
        "lsf": (
            "lsf",
            "--fast-list",
            "--files-only",
            "--format",
            "ps",
            "--separator",
            ";",
            "-R",
            remote,
        ),
        "debug": ("lsjson", "--fast-list", *standard, "-R", "-vv", "--dump", "headers", remote),
        "walk-debug": (
            "lsjson",
            *standard,
            "--disable",
            "ListR",
            "--checkers",
            "8",
            "-R",
            "-vv",
            "--dump",
            "headers",
            remote,
        ),
    }[mode]


def _s3_fast_list(mode: str, prefix: str) -> tuple[str, ...]:
    if mode == "ks-split":
        return ("split", "-k", ARTIFACT, "-c", "1000", "-o", f"{SINK}/hints.input")
    # The hinted mode's whole point: cut points from the staged hints file, and
    # the width the capsule declares as the subject's own.
    hinted_paths = {
        "list-hinted": ARTIFACT,
        "list-hinted-fixture": "/fixtures/source/s3-fast-list-hints.input",
    }
    hinted = ("-c", "100", "-k", hinted_paths[mode]) if mode in hinted_paths else ()
    scoped = ("--prefix", prefix) if prefix else ()
    return (
        "--no-sign-request",
        # The listing is the measured product and lands in the sink under its own
        # name; it travelled as `stdout.log.gz` for as long as this said
        # `/dev/stdout`, gzipping Parquet under a name that called it a log.
        "--output-parquet-file",
        f"{SINK}/listing.parquet",
        # A sink is offered here, so the key distribution is published rather
        # than discarded — it is what `ks-split` consumes.
        "--output-ks-file",
        f"{SINK}/keyspace.ks",
        *hinted,
        *scoped,
        "list",
        "--region",
        REGION,
        "--bucket",
        BUCKET,
    )


def _s3kor(mode: str, prefix: str) -> tuple[str, ...]:
    # s3kor url.Parse-decodes its S3Uri, so the prefix travels percent-encoded.
    uri = f"s3://{BUCKET}" + (f"/{quote(prefix, safe='/')}" if prefix else "")
    versions = ("--all-versions",) if mode == "list-versions" else ()
    return "ls", *versions, "--region", REGION, uri


def _s3p(mode: str, prefix: str) -> tuple[str, ...]:
    head = {
        "ls": ("ls",),
        "ls-long": ("ls", "--long"),
        "ls-raw": ("ls", "--raw"),
        "summarize": ("summarize",),
    }[mode]
    scoped = ("--prefix", prefix) if prefix else ()
    return *head, "--bucket", BUCKET, "--region", REGION, "--list-concurrency", "100", *scoped


def _s4cmd(mode: str, prefix: str) -> tuple[str, ...]:
    url = f"s3://{BUCKET}/{prefix}"
    return {
        "recursive": ("ls", "-r", "-c", "32", url),
        "shallow": ("ls", "-c", "32", url),
        "show-directory": ("ls", "-d", "-c", "32", url),
        "du": ("du", "-r", "-c", "32", url),
    }[mode]


def _s5cmd(mode: str, prefix: str) -> tuple[str, ...]:
    target, recursive = f"s3://{BUCKET}/{prefix}", f"s3://{BUCKET}/{prefix}*"
    return {
        "recursive": ("--no-sign-request", "ls", "-e", "-s", recursive),
        "recursive-with-dirs": ("--no-sign-request", "ls", "-e", "-s", recursive),
        "fanout-with-dirs": (
            "--s5cmd",
            "/s5cmd",
            "--bucket",
            BUCKET,
            "--prefix",
            prefix,
            "--shard",
            ".",
            "--shard",
            "0",
            "--numworkers",
            "256",
            "--unsigned",
        ),
        "fanout-fixture-with-dirs": (
            "--s5cmd",
            "/s5cmd",
            "--bucket",
            BUCKET,
            "--prefix",
            prefix,
            "--shard-file",
            "/fixtures/source/s5cmd-shards.input",
            "--numworkers",
            "256",
            "--unsigned",
        ),
        "delimiter": ("--no-sign-request", "ls", "-e", "-s", target),
        "rootkeys": ("--no-sign-request", "ls", "-e", "-s", target),
        "json": ("--json", "--no-sign-request", "ls", recursive),
        "listv1": ("--no-sign-request", "--use-list-objects-v1", "ls", "-e", "-s", recursive),
        "allversions": ("--no-sign-request", "ls", "--all-versions", "-e", "-s", recursive),
        "fullpath": ("--no-sign-request", "ls", "--show-fullpath", recursive),
    }[mode]


def _s7cmd(mode: str, prefix: str) -> tuple[str, ...]:
    target = f"s3://{BUCKET}/{prefix}"
    obs = ("-vv", "--disable-color-tracing")
    parallel = (
        "--max-parallel-listings",
        "64",
        "--max-parallel-listing-max-depth",
        "2",
    )
    anon = (
        "--target-no-sign-request",
        "--target-region",
        REGION,
        "--connect-timeout-milliseconds",
        "15000",
    )
    fields = ("--tsv", "--show-storage-class", "--show-etag")
    return {
        "recursive-tsv": ("ls", "-r", *obs, *fields, *parallel, *anon, target),
        "recursive-tsv-nosort": ("ls", "-r", *obs, "--no-sort", *fields, *parallel, *anon, target),
        "recursive-aligned": ("ls", "-r", *obs, *parallel, *anon, target),
        "recursive-json": ("ls", "-r", *obs, "--json", *parallel, *anon, target),
        "recursive-one": ("ls", "-r", *obs, "-1", *parallel, *anon, target),
        "recursive-one-nosort": (
            "ls",
            "-r",
            *obs,
            "--no-sort",
            "-1",
            *parallel,
            *anon,
            target,
        ),
        "all-versions": ("ls", "-r", *obs, "--all-versions", *fields, *parallel, *anon, target),
        "max-depth": ("ls", "-r", *obs, "--max-depth", "1", *fields, *parallel, *anon, target),
        "shallow-tsv": ("ls", *obs, *fields, *anon, target),
        "bucket-list": ("ls", *obs, *anon),
    }[mode]


def _daft(mode: str, prefix: str) -> tuple[str, ...]:
    assert mode == "glob-jsonl"
    return (
        f"--bucket={BUCKET}",
        f"--region={REGION}",
        f"--prefix={prefix}",
        f"--output={SINK}/listing.jsonl",
        # No row states one here, so the capsule renders Daft's own declared 8.
        "--max-connections",
        "8",
    )


def _swath(mode: str, prefix: str) -> tuple[str, ...]:
    uri = f"s3://{BUCKET}" + (f"/{prefix}" if prefix else "")
    output = {
        "list-tsv": ("--format", "tsv", "-o", "-"),
        "list-tsv-zst": ("-o", f"{SINK}/listing.tsv.zst"),
        "list-dataset": ("-o", f"{SINK}/listing"),
    }[mode]
    return (
        "list",
        uri,
        *output,
        "--s3-region",
        REGION,
        "--anonymous",
        # No row states one here, so the capsule renders Swath's own declared 64.
        "--workers",
        "64",
        "--report",
        f"{SINK}/swath-report.json",
        "--no-progress",
        "--color",
        "never",
    )


def _obstore(mode: str, prefix: str) -> tuple[str, ...]:
    assert mode == "stream-jsonl"
    # The scope is always explicit: the literal prefix in one token, or the
    # whole bucket; an unsigned stratum; obstore's own chunk size, 50.
    return (
        "--mode",
        "stream",
        "--bucket",
        BUCKET,
        "--region",
        REGION,
        f"--prefix={prefix}" if prefix else "--whole-bucket",
        "--unsigned",
        "--chunk-size",
        "50",
    )


def _datachain(mode: str, prefix: str) -> tuple[str, ...]:
    return (mode, f"s3://{BUCKET}/{prefix}", "--region", REGION, "--anonymous")


def _disky(mode: str, prefix: str) -> tuple[str, ...]:
    widths = {"adaptive": ("-P", "2", "-w", "3"), "serial": ("-P", "1", "-w", "1")}[mode]
    return (
        "bulk-list",
        "-a",
        f"s3://{BUCKET}",
        "-o",
        f"{SINK}/listing",
        "-x",
        "error",
        *widths,
        "-r",
        REGION,
        *((f"--prefix={prefix}",) if prefix else ()),
    )


EXPECTED: dict[str, Callable[[str, str], tuple[str, ...]]] = {
    "datachain": _datachain,
    "aws-cli": _aws,
    "daft": _daft,
    "disky": _disky,
    "minio-mc": _minio,
    "obstore": _obstore,
    "ps3": _ps3,
    "rclone": _rclone,
    "s3-fast-list": _s3_fast_list,
    "s3kor": _s3kor,
    "s3p": _s3p,
    "s4cmd": _s4cmd,
    "s5cmd": _s5cmd,
    "s7cmd": _s7cmd,
    "swath": _swath,
}
FIXED_PREFIXES = {
    "aws-cli": ("/usr/local/bin/aws",),
    "daft": ("/opt/daft-venv/bin/python", "-I", "/opt/daft/daft_list.py"),
    "datachain": ("/opt/datachain/bin/datachain-list",),
    "disky": ("/opt/disky-venv/bin/disk-tree",),
    "minio-mc": ("/usr/bin/mc",),
    "obstore": ("/opt/obstore-venv/bin/python", "-I", "/opt/obstore/obstore_list.py"),
    "ps3": ("/usr/local/bin/pS3",),
    "rclone": ("/usr/local/bin/rclone",),
    "s3-fast-list": ("/usr/bin/s3-fast-list",),
    "s3kor": ("/usr/local/bin/s3kor",),
    "s3p": ("/usr/local/bin/s3p",),
    "s4cmd": ("/usr/local/bin/s4cmd",),
    "s5cmd": ("/s5cmd",),
    "s7cmd": ("/usr/local/bin/s7cmd",),
    "swath": ("/opt/swath/swath",),
}
EXPECTED_MODES = {
    "aws-cli": {
        "s3api-v2-text",
        "s3api-v2-json",
        "s3api-v2-yamlstream",
        "s3api-v1-text",
        "s3api-versions-text",
        "s3api-v2-delimiter",
        "s3api-v2-remainder",
        "s3-ls-recursive",
        "s3-ls-delimiter",
    },
    "daft": {"glob-jsonl"},
    "minio-mc": {
        "recursive",
        "recursive-json",
        "shallow",
        "shallow-json",
        "versions-json",
        "find",
        "find-json",
    },
    "obstore": {"stream-jsonl"},
    "ps3": {"list", "list-versions", "head"},
    "rclone": {
        "recursive-fastlist",
        "recursive-hierarchical",
        "recursive-walk",
        "recursive-walk-with-dirs",
        "delimiter-shallow",
        "listv1",
        "lsf",
        "debug",
        "walk-debug",
    },
    "s3-fast-list": {"list", "ks-split", "list-hinted", "list-hinted-fixture"},
    "s3kor": {"list", "list-versions"},
    "s3p": {"ls", "ls-long", "ls-raw", "summarize"},
    "s4cmd": {"recursive", "shallow", "show-directory", "du"},
    "s5cmd": {
        "recursive",
        "recursive-with-dirs",
        "fanout-with-dirs",
        "fanout-fixture-with-dirs",
        "delimiter",
        "rootkeys",
        "json",
        "listv1",
        "allversions",
        "fullpath",
    },
    "s7cmd": {
        "recursive-tsv",
        "recursive-tsv-nosort",
        "recursive-aligned",
        "recursive-json",
        "recursive-one",
        "recursive-one-nosort",
        "all-versions",
        "max-depth",
        "shallow-tsv",
        "bucket-list",
    },
    "swath": {"list-tsv", "list-tsv-zst", "list-dataset"},
    "datachain": {"list-storage-tsv", "read-storage-snapshot"},
    "disky": {"adaptive", "serial"},
}


@pytest.mark.parametrize("tool", TOOLS)
def test_registered_adapter_and_build_facts_agree(tool: str) -> None:
    selected = load_registered_selection(ROOT, tool)
    adapter = load_command_adapter(ROOT / "tools" / tool / "adapter/command.py", expected_tool=tool)
    assert adapter.fixed_command_prefix == selected.executable
    assert selected.adapter_bundle_sha256 == adapter_bundle_sha256(
        ROOT / "tools" / tool / "adapter"
    )


@pytest.mark.parametrize("tool", TOOLS)
def test_every_mode_matches_the_frozen_subject_argv_contract(tool: str) -> None:
    """Vary every live mode, prefix, and region against independent expected argv."""
    module = load_module(tool)
    adapter = load_command_adapter(adapter_path(tool))
    assert set(module.MODES) == EXPECTED_MODES[tool]
    for mode in EXPECTED_MODES[tool]:
        for prefix in PREFIXES:
            for region in REGIONS:
                request = CommandRequest(
                    mode,
                    BUCKET,
                    region,
                    prefix,
                    tool=tool,
                    # The stratum the planner would pick: unsigned wherever the
                    # capsule can issue it, since signing ~1,000 requests is a
                    # different measurement and the cheaper one is the default.
                    signed=not adapter.supports_unsigned,
                    config=REQUIRED_CONFIG.get((tool, mode), {}),
                    sink_dir=SINK,
                    artifact_path=ARTIFACT if mode in consuming_modes(adapter) else "",
                )
                try:
                    expected = EXPECTED[tool](mode, prefix)
                except CommandAdapterError:
                    with pytest.raises(CommandAdapterError):
                        adapter.compile(request)
                else:
                    expected = tuple(
                        region
                        if item == REGION
                        else item.replace(f"region={REGION}", f"region={region}")
                        for item in expected
                    )
                    executable = MODE_EXECUTABLES.get((tool, mode), FIXED_PREFIXES[tool])
                    assert adapter.compile(request) == (*executable, *expected)


@pytest.mark.parametrize("tool", TOOLS)
def test_an_empty_endpoint_is_byte_identical_for_every_capsule_mode(tool: str) -> None:
    """Adding the request field must not perturb ordinary S3 attempts."""
    adapter = load_command_adapter(adapter_path(tool))
    for mode in sorted(adapter.modes):
        common = {
            "tool": tool,
            "signed": not adapter.supports_unsigned,
            "config": REQUIRED_CONFIG.get((tool, mode), {}),
            "sink_dir": SINK,
            "artifact_path": ARTIFACT if mode in consuming_modes(adapter) else "",
            "visible_memory_gb": 2.0,
        }
        ordinary = CommandRequest(mode, BUCKET, REGION, **common)  # type: ignore[arg-type]
        explicit_empty = CommandRequest(
            mode,
            BUCKET,
            REGION,
            endpoint_url="",
            **common,  # type: ignore[arg-type]
        )
        assert adapter.compile(explicit_empty) == adapter.compile(ordinary)
        assert adapter.build_env(explicit_empty) == adapter.build_env(ordinary)


@pytest.mark.parametrize(
    ("tool", "mode", "prefix", "argv_fragment", "expected_env"),
    [
        ("aws-cli", "s3api-v2-text", "p/", ("--endpoint-url", ENDPOINT), {}),
        (
            "daft",
            "glob-jsonl",
            "p/",
            (f"--endpoint-url={ENDPOINT}",),
            {
                "DO_NOT_TRACK": "1",
                "SCARF_NO_ANALYTICS": "true",
                "DAFT_ANALYTICS_ENABLED": "0",
                "DAFT_RUNNER": "native",
                "DAFT_PROGRESS_BAR": "0",
            },
        ),
        (
            "minio-mc",
            "recursive",
            "p/",
            (),
            {"MC_HOST_s3": ENDPOINT, "MC_REGION": REGION},
        ),
        ("obstore", "stream-jsonl", "p/", ("--endpoint", ENDPOINT), {}),
        ("ps3", "list", "", ("--endpoint-url", ENDPOINT), {}),
        (
            "rclone",
            "recursive-fastlist",
            "p/",
            (
                f':s3,provider=AWS,region={REGION},endpoint="{ENDPOINT}",'
                f"force_path_style=true:{BUCKET}/p/",
            ),
            {},
        ),
        ("s3-fast-list", "list", "p/", ("--endpoint-url", ENDPOINT), {}),
        ("s3kor", "list", "p/", ("--custom-endpoint-url", ENDPOINT), {}),
        (
            "s3p",
            "ls",
            "p/",
            (),
            {"NODE_OPTIONS": "--max-old-space-size=1536", "S3_ENDPOINT": ENDPOINT},
        ),
        ("s5cmd", "recursive", "p/", ("--endpoint-url", ENDPOINT), {}),
        (
            "s7cmd",
            "recursive-tsv",
            "p/",
            ("--target-endpoint-url", ENDPOINT, "--target-force-path-style"),
            {},
        ),
        ("swath", "list-tsv", "p/", ("--endpoint-url", ENDPOINT), {"TMPDIR": SINK}),
        (
            "datachain",
            "list-storage-tsv",
            "p/",
            ("--endpoint-url", ENDPOINT),
            {
                "DATACHAIN_DIR": f"{SINK}/datachain",
                "DATACHAIN_NO_ANALYTICS": "1",
                "DATACHAIN_RANGE_LISTING": "1",
            },
        ),
        ("disky", "serial", "", ("-E", ENDPOINT), {"DT_S3_ADDRESSING_STYLE": "path"}),
    ],
)
def test_compatible_capsules_render_the_receipted_endpoint_mechanism(
    tool: str,
    mode: str,
    prefix: str,
    argv_fragment: tuple[str, ...],
    expected_env: dict[str, str],
) -> None:
    adapter = load_command_adapter(adapter_path(tool))
    request = CommandRequest(
        mode,
        BUCKET,
        REGION,
        prefix,
        tool=tool,
        signed=not adapter.supports_unsigned,
        sink_dir=SINK,
        visible_memory_gb=2.0,
        endpoint_url=ENDPOINT,
    )
    argv = adapter.compile(request)
    assert not argv_fragment or any(
        argv[index : index + len(argv_fragment)] == argv_fragment
        for index in range(len(argv) - len(argv_fragment) + 1)
    )
    assert adapter.build_env(request) == expected_env


@pytest.mark.parametrize("mode", ["list", "list-versions"])
@pytest.mark.parametrize(
    ("prefix", "rendered"),
    [
        ("plain/prefix/", "plain/prefix/"),
        ("a#b/", "a%23b/"),
        ("a?b/", "a%3Fb/"),
        ("a%2Fb/", "a%252Fb/"),
        ("a%zz/", "a%25zz/"),
        ("a b/ü/", "a%20b/%C3%BC/"),
        ("/lead//x/", "/lead//x/"),
    ],
)
def test_s3kor_spells_its_prefix_as_url_path_data(mode: str, prefix: str, rendered: str) -> None:
    """s3kor `url.Parse`-decodes its S3Uri, so the prefix must arrive percent-encoded.

    Observed on the v0.2.2 image against a local endpoint: literal `#` and `?` end
    the path and list the parent, a literal `%2F` lists under `a/b/`, and a literal
    `%zz` fails URL parsing; every encoded spelling lists exactly the prefix
    (`tools/s3kor/receipts/observations-v0.2.2/prefix-spelling/`, and its measured rerun
    `prefix-spelling-measured/`).
    """
    adapter = load_command_adapter(adapter_path("s3kor"))
    request = CommandRequest(mode, BUCKET, REGION, prefix, tool="s3kor", signed=True)
    assert adapter.compile(request)[-1] == f"s3://{BUCKET}/{rendered}"


@pytest.mark.parametrize(
    ("tool", "mode", "prefix"),
    [
        ("aws-cli", "s3api-v1-text", "prefix/"),
        ("aws-cli", "s3api-versions-text", "prefix/"),
        ("minio-mc", "versions-json", "prefix/"),
        ("minio-mc", "find", ""),
        ("ps3", "list-versions", ""),
        ("ps3", "head", ""),
        ("rclone", "listv1", "prefix/"),
        ("s3kor", "list-versions", "prefix/"),
        ("s4cmd", "recursive", "prefix/"),
        ("s5cmd", "listv1", "prefix/"),
        ("s5cmd", "allversions", "prefix/"),
        ("s7cmd", "all-versions", "prefix/"),
        ("s7cmd", "bucket-list", ""),
        # HeadObject on each split range's start, and on a prefix's seed key.
        ("disky", "adaptive", ""),
        ("disky", "serial", "prefix/"),
    ],
)
def test_a_non_v2_or_proven_incompatible_mode_refuses_the_replay_endpoint(
    tool: str, mode: str, prefix: str
) -> None:
    adapter = load_command_adapter(adapter_path(tool))
    request = CommandRequest(
        mode,
        BUCKET,
        REGION,
        prefix,
        tool=tool,
        signed=not adapter.supports_unsigned,
        sink_dir=SINK,
        visible_memory_gb=2.0,
        endpoint_url=ENDPOINT,
    )
    with pytest.raises(CommandAdapterError, match="replay endpoint"):
        adapter.compile(request)


def test_aws_custom_endpoint_stays_inside_the_receipted_ip_literal_boundary() -> None:
    adapter = load_command_adapter(adapter_path("aws-cli"))
    with pytest.raises(CommandAdapterError, match="IP-literal"):
        adapter.compile(
            CommandRequest(
                "s3api-v2-text",
                BUCKET,
                REGION,
                tool="aws-cli",
                endpoint_url="http://replay.internal:19090",
            )
        )


@pytest.mark.parametrize(
    "endpoint",
    [
        'http://127.0.0.1:19090/"quoted',
        "http://127.0.0.1:19090/back\\slash",
        "http://127.0.0.1:19090/path,field",
    ],
)
def test_rclone_refuses_an_endpoint_that_breaks_its_quoted_connection_field(
    endpoint: str,
) -> None:
    adapter = load_command_adapter(adapter_path("rclone"))
    with pytest.raises(CommandAdapterError, match="quote, backslash, or comma"):
        adapter.compile(
            CommandRequest(
                "recursive-fastlist",
                BUCKET,
                REGION,
                tool="rclone",
                endpoint_url=endpoint,
            )
        )


def test_s3_fast_list_fixture_hints_digest_is_a_declared_config_key() -> None:
    """``hints_file_sha256`` binds the staged hints companion (gcp_batch), the
    same way s5cmd declares ``shard_file_sha256`` for its fixture fanout: this
    build never reads it, but a plan setting it must not be refused as an
    unknown config key.
    """
    adapter = load_command_adapter(adapter_path("s3-fast-list"))
    command = adapter.compile(
        CommandRequest(
            "list-hinted-fixture",
            BUCKET,
            REGION,
            tool="s3-fast-list",
            config={"concurrency": 100, "segments": 1000, "hints_file_sha256": "a" * 64},
            sink_dir=SINK,
        )
    )
    assert command == adapter.compile(
        CommandRequest(
            "list-hinted-fixture",
            BUCKET,
            REGION,
            tool="s3-fast-list",
            config={"concurrency": 100, "segments": 1000},
            sink_dir=SINK,
        )
    )


def test_s3_fast_list_local_split_does_not_receive_the_remote_endpoint() -> None:
    adapter = load_command_adapter(adapter_path("s3-fast-list"))
    ordinary = adapter.compile(
        CommandRequest(
            "ks-split",
            BUCKET,
            REGION,
            tool="s3-fast-list",
            config={"segments": 8},
            sink_dir=SINK,
            artifact_path=ARTIFACT,
        )
    )
    replay = adapter.compile(
        CommandRequest(
            "ks-split",
            BUCKET,
            REGION,
            tool="s3-fast-list",
            config={"segments": 8},
            sink_dir=SINK,
            artifact_path=ARTIFACT,
            endpoint_url=ENDPOINT,
        )
    )
    assert replay == ordinary
    assert ENDPOINT not in replay


def test_s5cmd_fanout_accepts_disjoint_complete_prefixes() -> None:
    adapter = load_command_adapter(adapter_path("s5cmd"))
    command = adapter.compile(
        CommandRequest(
            "fanout-with-dirs",
            BUCKET,
            REGION,
            tool="s5cmd",
            config={
                "concurrency": 8,
                "shard_prefixes": "blend.2020,blend.2021,index.html",
            },
        )
    )
    assert command.count("--shard") == 3
    assert "blend.2020" in command
    assert "blend.2021" in command
    assert "index.html" in command
    assert command[command.index("--numworkers") + 1] == "8"


def test_s5cmd_fanout_shard_prefixes_can_contain_underscores() -> None:
    # SAFE_PREFIX admits '_', so the separator must not: a comma-separated
    # list is the only encoding that keeps an underscore-bearing S3 key
    # prefix (e.g. "index_blend") expressible as a single shard.
    adapter = load_command_adapter(adapter_path("s5cmd"))
    command = adapter.compile(
        CommandRequest(
            "fanout-with-dirs",
            BUCKET,
            REGION,
            tool="s5cmd",
            config={"shard_prefixes": "index_blend,blend.2020"},
        )
    )
    assert command.count("--shard") == 2
    assert "index_blend" in command
    assert "blend.2020" in command


def test_ps3_renders_the_prefix_discovery_cutoff() -> None:
    adapter = load_command_adapter(adapter_path("ps3"))
    command = adapter.compile(
        CommandRequest(
            "list",
            BUCKET,
            REGION,
            tool="ps3",
            signed=True,
            config={"prefix_count": 5000},
        )
    )
    assert command[command.index("--prefix-count") + 1] == "5000"


def test_rclone_endpoint_preserves_the_signed_credential_branch() -> None:
    adapter = load_command_adapter(adapter_path("rclone"))
    request = CommandRequest(
        "recursive-fastlist",
        BUCKET,
        REGION,
        tool="rclone",
        signed=True,
        endpoint_url=ENDPOINT,
    )
    remote = adapter.compile(request)[-1]
    assert "env_auth=true" in remote
    assert f'endpoint="{ENDPOINT}",force_path_style=true' in remote


def test_compile_command_forwards_endpoint_url_to_argv_and_environment() -> None:
    argv, env = compile_command(
        ROOT / "tools/s3p/adapter",
        "s3p",
        mode="ls",
        bucket=BUCKET,
        region=REGION,
        signed=True,
        visible_memory_gb=2.0,
        endpoint_url=ENDPOINT,
    )
    assert argv[:2] == ("/usr/local/bin/s3p", "ls")
    assert env == {"NODE_OPTIONS": "--max-old-space-size=1536", "S3_ENDPOINT": ENDPOINT}


def consuming_modes(adapter: LoadedCommandAdapter) -> frozenset[str]:
    """Modes fed an artifact one of this capsule's own steps produced.

    A mode declaring a chain consumes what the chain's last link published, and
    every link after the first consumes the link before it. An inline setup exec
    consumes what its consumer's chain staged, and hands the subject what it
    published — so the whole set falls out of the declarations and no roster has
    to restate it.
    """
    modes = set(adapter.requires)
    for chain in adapter.requires.values():
        modes.update(step.mode for step in chain[1:])
    modes.update(manifest.inline for manifest in adapter.modes.values() if manifest.inline)
    return frozenset(modes)


def _request(tool: str, adapter: LoadedCommandAdapter, **overrides: object) -> CommandRequest:
    """One live mode of a capsule, in the stratum the planner would pick for it."""
    return CommandRequest(
        sorted(EXPECTED_MODES[tool])[0],
        BUCKET,
        REGION,
        tool=tool,
        signed=not adapter.supports_unsigned,
        sink_dir=SINK,
        **overrides,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize("value", [0, -1, True, 1.5, "4"])
def test_s4cmd_rejects_invalid_concurrency_override(value: object) -> None:
    adapter = load_command_adapter(adapter_path("s4cmd"))
    with pytest.raises(CommandAdapterError):
        adapter.compile(
            CommandRequest(
                "recursive",
                BUCKET,
                REGION,
                tool="s4cmd",
                signed=True,
                config={"concurrency": value},
            )
        )


def test_s4cmd_accepts_every_registered_concurrency_in_the_full_matrix() -> None:
    adapter = load_command_adapter(adapter_path("s4cmd"))
    for mode in EXPECTED_MODES["s4cmd"]:
        for prefix in PREFIXES:
            for region in REGIONS:
                for concurrency in range(1, 9):
                    argv = adapter.compile(
                        CommandRequest(
                            mode,
                            BUCKET,
                            region,
                            prefix,
                            tool="s4cmd",
                            signed=True,
                            config={"concurrency": concurrency},
                        )
                    )
                    index = argv.index("-c")
                    assert argv[index + 1] == str(concurrency)
                    assert argv[0] == "/usr/local/bin/s4cmd"
                    assert argv[-1] == f"s3://{BUCKET}/{prefix}"


@pytest.mark.parametrize("tool", TOOLS)
def test_a_capsule_refuses_a_config_key_it_never_declared(tool: str) -> None:
    """A misspelled knob is an error, not a sweep whose cells are all identical."""
    adapter = load_command_adapter(adapter_path(tool))
    with pytest.raises(CommandAdapterError, match="does not accept config key"):
        adapter.compile(_request(tool, adapter, config={"concurency": 1}))


@pytest.mark.parametrize("tool", TOOLS)
def test_a_concurrency_reaches_argv_only_where_the_capsule_declares_the_axis(tool: str) -> None:
    """Declared, never pinned: a mode with a settable axis must render the value.

    Axes are per mode, so the assertion is too: a settable (Default/Ceiling)
    axis must put the value in argv; a capsule that never accepts the key must
    refuse it; an Inert or undeclared mode makes no promise either way — the
    flag may exist upstream and bound nothing, which is the capsule's business.
    Read from the capsule's own declaration rather than a roster here.
    """
    adapter = load_command_adapter(adapter_path(tool))
    if "concurrency" not in adapter.accepted_config_keys:
        with pytest.raises(CommandAdapterError, match="does not accept config key"):
            adapter.compile(_request(tool, adapter, config={"concurrency": 2}))
        return
    for mode in sorted(adapter.modes):
        axis = adapter.modes[mode].axes.get("concurrency")
        if not isinstance(axis, Default | Ceiling):
            continue
        request = CommandRequest(
            mode,
            BUCKET,
            REGION,
            tool=tool,
            signed=not adapter.supports_unsigned,
            sink_dir=SINK,
            artifact_path=ARTIFACT if mode in consuming_modes(adapter) else "",
            config={"concurrency": 2, **REQUIRED_CONFIG.get((tool, mode), {})},
        )
        assert "2" in adapter.compile(request), f"{tool} {mode} accepted 2 and dropped it"


def test_s7cmd_renders_fixture_specific_discovery_and_retry_controls() -> None:
    adapter = load_command_adapter(adapter_path("s7cmd"))

    argv = adapter.compile(
        CommandRequest(
            "recursive-one-nosort",
            BUCKET,
            REGION,
            tool="s7cmd",
            config={"aws_max_attempts": 1, "concurrency": 64, "parallel_depth": 1},
        )
    )

    assert argv[argv.index("--max-parallel-listing-max-depth") + 1] == "1"
    assert argv[argv.index("--aws-max-attempts") + 1] == "1"


@pytest.mark.parametrize(
    ("key", "flag", "maximum"),
    [
        ("concurrency", "--max-parallel-listings", 65_535),
        ("parallel_depth", "--max-parallel-listing-max-depth", 65_535),
        ("aws_max_attempts", "--aws-max-attempts", 4_294_967_295),
    ],
)
def test_s7cmd_bounds_integer_controls_to_the_binary_parser_ranges(
    key: str, flag: str, maximum: int
) -> None:
    # s3ls-rs parses the first two as u16 and --aws-max-attempts as u32; a value
    # past the type would compile here and then fail at argument parsing.
    adapter = load_command_adapter(adapter_path("s7cmd"))

    def request(value: int) -> CommandRequest:
        return CommandRequest("recursive-tsv", BUCKET, REGION, tool="s7cmd", config={key: value})

    argv = adapter.compile(request(maximum))
    assert argv[argv.index(flag) + 1] == str(maximum)
    for bad in (0, maximum + 1):
        with pytest.raises(CommandAdapterError, match=f"{key} must be an integer from 1"):
            adapter.compile(request(bad))


@pytest.mark.parametrize("mode", ["shallow-tsv", "bucket-list"])
@pytest.mark.parametrize("key", ["concurrency", "parallel_depth"])
def test_s7cmd_sequential_modes_refuse_out_of_range_controls_they_do_not_render(
    mode: str, key: str
) -> None:
    # The sequential modes omit both flags from argv; a bad value is still a bad
    # request, so it is refused rather than silently dropped.
    adapter = load_command_adapter(adapter_path("s7cmd"))
    ok = adapter.compile(CommandRequest(mode, BUCKET, REGION, tool="s7cmd", config={key: 65_535}))
    assert "--max-parallel-listings" not in ok
    with pytest.raises(CommandAdapterError, match=f"{key} must be an integer from 1"):
        adapter.compile(CommandRequest(mode, BUCKET, REGION, tool="s7cmd", config={key: 65_536}))


def test_one_rule_decides_what_a_producing_mode_inherits() -> None:
    """A chain link and an inline setup exec inherit by the same rule.

    The resolver expands the one and the worker runs the other, and two copies
    of this filter are two chances to disagree about what a sweep varied.
    """
    consumer = {"mode": "hinted", "concurrency": 8, "segments": 16, "heap_percent": HEAP_PERCENT}
    settable = Mode(
        product="text",
        fields=("key",),
        axes={
            "concurrency": Ceiling(64, "unverified"),
            "segments": Stated(),
            # The harness's own share, which no row and no producer may restate.
            "heap_percent": Fixed(HEAP_PERCENT),
        },
        artifacts=PRODUCT,
        product_artifact=LISTING,
    )
    assert shared_axis_values(settable, consumer) == {"concurrency": 8, "segments": 16}
    # A knob that does nothing here would split shared preparations over nothing.
    inert = Mode(
        product="text",
        fields=("key",),
        axes={"concurrency": Inert()},
        artifacts=PRODUCT,
        product_artifact=LISTING,
    )
    assert shared_axis_values(inert, consumer) == {}
    # An axis the producer never declares is not its business at all.
    assert (
        shared_axis_values(
            Mode(product="text", fields=("key",), artifacts=PRODUCT, product_artifact=LISTING),
            consumer,
        )
        == {}
    )


def test_commands_compile_exact_subject_argv() -> None:
    aws = load_command_adapter(ROOT / "tools/aws-cli/adapter/command.py")
    argv = aws.compile(CommandRequest("s3api-v2-json", "bucket", "us-east-1", tool="aws-cli"))
    assert argv[:2] == ("/usr/local/bin/aws", "s3api")
    assert "--no-sign-request" in argv


def test_s5cmd_fanout_execs_with_an_inherited_commands_file(tmp_path: Path) -> None:
    """Exercise the real Linux memfd/exec boundary without making an S3 request."""
    fake = tmp_path / "fake-s5cmd"
    fake.write_text(
        "#!/usr/bin/python3\n"
        "import json, sys\n"
        "with open(sys.argv[-1], encoding='utf-8') as source:\n"
        "    print(json.dumps({'argv': sys.argv[1:-1], 'commands': source.read()}))\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    wrapper = ROOT / "tools/s5cmd/adapter/fanout.py"
    done = subprocess.run(
        [
            "/usr/bin/python3",
            str(wrapper),
            "--s5cmd",
            str(fake),
            "--bucket",
            BUCKET,
            "--prefix",
            "p x/雪/",
            "--shard",
            ".",
            "--shard",
            "0",
            "--numworkers",
            "8",
            "--endpoint-url",
            ENDPOINT,
            "--unsigned",
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    observed = json.loads(done.stdout)
    assert observed["argv"] == [
        "--endpoint-url",
        ENDPOINT,
        "--no-sign-request",
        "--numworkers",
        "8",
        "run",
    ]
    assert observed["commands"].splitlines() == [
        "ls -e -s 's3://bucket-x/p x/雪/.*'",
        "ls -e -s 's3://bucket-x/p x/雪/0*'",
    ]


def test_s5cmd_fanout_reads_fixture_shards(tmp_path: Path) -> None:
    fake = tmp_path / "fake-s5cmd"
    fake.write_text(
        "#!/usr/bin/python3\n"
        "import json, sys\n"
        "with open(sys.argv[-1], encoding='utf-8') as source:\n"
        "    print(json.dumps({'commands': source.read()}))\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    shards = tmp_path / "s5cmd-shards.input"
    shards.write_text("blend.20200101\nindex.html\n", encoding="utf-8")
    wrapper = ROOT / "tools/s5cmd/adapter/fanout.py"
    done = subprocess.run(
        [
            "/usr/bin/python3",
            str(wrapper),
            "--s5cmd",
            str(fake),
            "--bucket",
            BUCKET,
            "--shard-file",
            str(shards),
            "--numworkers",
            "64",
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["commands"].splitlines() == [
        "ls -e -s 's3://bucket-x/blend.20200101*'",
        "ls -e -s 's3://bucket-x/index.html*'",
    ]


def _run_fanout_shard_file(tmp_path: Path, contents: bytes) -> subprocess.CompletedProcess[str]:
    shards = tmp_path / "s5cmd-shards.input"
    shards.write_bytes(contents)
    wrapper = ROOT / "tools/s5cmd/adapter/fanout.py"
    return subprocess.run(
        [
            "/usr/bin/python3",
            str(wrapper),
            "--s5cmd",
            "/bin/true",
            "--bucket",
            BUCKET,
            "--shard-file",
            str(shards),
            "--numworkers",
            "64",
        ],
        capture_output=True,
        check=False,
        text=True,
    )


def test_s5cmd_fanout_shard_file_refuses_duplicate_shards(tmp_path: Path) -> None:
    done = _run_fanout_shard_file(tmp_path, b"blend.2020\nindex.html\nblend.2020\n")
    assert done.returncode != 0
    assert "repeat" in done.stderr


def test_s5cmd_fanout_shard_file_tolerates_crlf_line_endings(tmp_path: Path) -> None:
    # Text-mode universal-newline reading normalizes CRLF to '\n' before
    # rstrip("\n") runs, so a CRLF-authored shard file compiles to clean
    # prefixes rather than a glob with a trailing '\r' that would silently
    # match nothing; SAFE_SHARD is the backstop for a '\r' that survives
    # regardless (e.g. a future change to the read mode).
    shards = tmp_path / "s5cmd-shards.input"
    shards.write_bytes(b"blend.2020\r\nindex.html\r\n")
    fake = tmp_path / "fake-s5cmd"
    fake.write_text(
        "#!/usr/bin/python3\n"
        "import json, sys\n"
        "with open(sys.argv[-1], encoding='utf-8') as source:\n"
        "    print(json.dumps({'commands': source.read()}))\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    wrapper = ROOT / "tools/s5cmd/adapter/fanout.py"
    done = subprocess.run(
        [
            "/usr/bin/python3",
            str(wrapper),
            "--s5cmd",
            str(fake),
            "--bucket",
            BUCKET,
            "--shard-file",
            str(shards),
            "--numworkers",
            "64",
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["commands"].splitlines() == [
        "ls -e -s 's3://bucket-x/blend.2020*'",
        "ls -e -s 's3://bucket-x/index.html*'",
    ]


def test_s5cmd_fanout_shard_file_refuses_unsafe_characters(tmp_path: Path) -> None:
    done = _run_fanout_shard_file(tmp_path, b"blend.2020\nin*dex\n")
    assert done.returncode != 0
    assert "safe prefixes" in done.stderr


@pytest.mark.parametrize("shards", ["00", "a,a", "a*", "", "雪"])
def test_s5cmd_fanout_refuses_ambiguous_shards(shards: str) -> None:
    adapter = load_command_adapter(adapter_path("s5cmd"))
    with pytest.raises(CommandAdapterError, match="shard_initials"):
        adapter.compile(
            CommandRequest(
                "fanout-with-dirs",
                BUCKET,
                REGION,
                tool="s5cmd",
                config={"shard_initials": shards},
            )
        )


@pytest.mark.parametrize("tool", TOOLS)
def test_capsule_metadata_has_exact_current_contract_and_no_legacy_parent_identity(
    tool: str,
) -> None:
    document = json.loads((ROOT / "tools" / tool / "build/image.json").read_text())
    assert set(document) == {
        "tool",
        "tool_version",
        "tool_build_sha256",
        "tool_artifact",
        "subject_workdir",
        "executable",
        "command",
        "normalizer",
        "adapter_bundle_sha256",
    }
    assert set(document["tool_artifact"]) == {"kind", "locator", "sha256"}
    assert document["tool"] == tool
    assert "shared_base_source_sha256" not in document
    assert "tool_parent_image" not in document


@pytest.mark.parametrize("slug", ["", "../aws-cli", "AWS-CLI", "aws_cli", "aws--cli"])
def test_registered_selection_rejects_invalid_slugs(slug: str) -> None:
    with pytest.raises(BuildSelectionError, match="invalid tool slug"):
        load_registered_selection(ROOT, slug)


def test_swath_asks_every_mode_for_its_run_report_and_spills_in_the_sink() -> None:
    """A text stream proves nothing about its own completeness: every mode must
    leave the run report the normalizer checks, at the sink root and never
    inside the dataset, and every mode spills on the sink's filesystem."""
    adapter = load_command_adapter(adapter_path("swath"))
    for mode in sorted(EXPECTED_MODES["swath"]):
        request = CommandRequest(mode, BUCKET, REGION, tool="swath", sink_dir=SINK + "/")
        argv = adapter.compile(request)
        assert argv.count("--report") == 1
        assert argv[argv.index("--report") + 1] == f"{SINK}/swath-report.json"
        assert adapter.build_env(request) == {"TMPDIR": SINK}
        with pytest.raises(CommandAdapterError, match="sink directory"):
            adapter.compile(CommandRequest(mode, BUCKET, REGION, tool="swath"))


def test_swath_declares_one_engine_with_three_sinks() -> None:
    adapter = load_command_adapter(adapter_path("swath"))
    channels = {mode: manifest.product_channel for mode, manifest in adapter.modes.items()}
    assert channels == {"list-tsv": "stdout", "list-tsv-zst": "file", "list-dataset": "dataset"}
    assert adapter.modes["list-dataset"].product == "parquet-sorted"
    assert not adapter.modes["list-tsv-zst"].compresses_product
    assert adapter.modes["list-tsv"].compresses_product
    for manifest in adapter.modes.values():
        assert manifest.fields == ("key", "size", "etag", "mtime", "storage_class")
        assert manifest.axes["concurrency"] == Ceiling(64, "source@4428c7ce")
        assert "heap_percent" not in manifest.axes
    signed = adapter.compile(
        CommandRequest("list-tsv", BUCKET, REGION, tool="swath", signed=True, sink_dir=SINK)
    )
    assert "--anonymous" not in signed


def test_daft_renders_one_launcher_argv_and_states_signing_explicitly() -> None:
    """Unsigned is the default and renders nothing; signed renders ``--signed``,
    the launcher's cue to pass the credential explicitly, never the SDK chain."""
    adapter = load_command_adapter(adapter_path("daft"))
    manifest = adapter.modes["glob-jsonl"]
    assert manifest.fields == ("key", "size")
    assert manifest.product == "text"
    assert manifest.product_channel == "file"
    assert dict(manifest.artifacts) == {"listing": "listing.jsonl"}
    assert manifest.axes["concurrency"] == Ceiling(8, "source@aad22b9")
    assert "heap_percent" not in manifest.axes
    assert adapter.supports_unsigned and adapter.supports_signed
    unsigned = adapter.compile(
        CommandRequest("glob-jsonl", BUCKET, REGION, tool="daft", sink_dir=SINK)
    )
    signed = adapter.compile(
        CommandRequest("glob-jsonl", BUCKET, REGION, tool="daft", signed=True, sink_dir=SINK + "/")
    )
    assert "--signed" not in unsigned
    assert signed == (*unsigned, "--signed")
    with pytest.raises(CommandAdapterError, match="sink directory"):
        adapter.compile(CommandRequest("glob-jsonl", BUCKET, REGION, tool="daft"))


@pytest.mark.parametrize("prefix", ["-a/", "--help/", "-1/", "--output=/x/", "p x/雪/", "a#b%2F/"])
def test_daft_spells_a_string_value_as_one_token(prefix: str) -> None:
    """A prefix that looks like an option stays the value of ``--prefix=``."""
    adapter = load_command_adapter(adapter_path("daft"))
    argv = adapter.compile(
        CommandRequest("glob-jsonl", BUCKET, REGION, prefix, tool="daft", sink_dir=SINK)
    )
    assert argv.count(f"--prefix={prefix}") == 1
    assert sum(token.startswith("--output=") for token in argv) == 1


@pytest.mark.parametrize(
    ("prefix", "reason"),
    [
        ("p", "recursive only"),
        ("p/q", "recursive only"),
        ("p*/", "glob syntax"),
        ("p?/", "glob syntax"),
        ("p[0]/", "glob syntax"),
        ("p{a,b}/", "glob syntax"),
        ("/", "starts with '/'"),
        ("/a/", "starts with '/'"),
        ("a//b/", "holds '//'"),
        ("//", "starts with '/'"),
        ("p\\q/", "glob syntax"),
    ],
)
def test_daft_refuses_a_prefix_its_glob_would_not_list_literally(prefix: str, reason: str) -> None:
    adapter = load_command_adapter(adapter_path("daft"))
    with pytest.raises(CommandAdapterError, match=reason):
        adapter.compile(
            CommandRequest("glob-jsonl", BUCKET, REGION, prefix, tool="daft", sink_dir=SINK)
        )


@pytest.mark.parametrize("value", [0, -1, 2**32, True, 1.5, "8"])
def test_daft_refuses_a_width_its_u32_cannot_hold_at_compile_time(value: object) -> None:
    adapter = load_command_adapter(adapter_path("daft"))
    with pytest.raises(CommandAdapterError, match="concurrency"):
        adapter.compile(
            CommandRequest(
                "glob-jsonl",
                BUCKET,
                REGION,
                tool="daft",
                sink_dir=SINK,
                config={"concurrency": value},
            )
        )


def test_daft_accepts_the_largest_u32_width() -> None:
    adapter = load_command_adapter(adapter_path("daft"))
    argv = adapter.compile(
        CommandRequest(
            "glob-jsonl",
            BUCKET,
            REGION,
            tool="daft",
            sink_dir=SINK,
            config={"concurrency": 2**32 - 1},
        )
    )
    assert argv[argv.index("--max-connections") + 1] == str(2**32 - 1)


@pytest.mark.parametrize(
    "prefix",
    [
        "data",  # not segment-terminated: obstore would list data/ and not data.txt
        "/",  # the stripped form is empty: a whole-bucket listing
        "/data/",  # obstore's parser drops the leading "/"
        "data//",  # ...and the trailing one, so "data/" would be listed
        "a//b/",
        "a/./",
        "a/../",
        "ctrl\x01/",
        "del\x7f/",
    ],
)
def test_obstore_refuses_a_prefix_its_path_parser_would_change(prefix: str) -> None:
    """obstore lists by whole path segment and re-parses its prefix; only a
    slash-terminated prefix that parses unchanged means the literal S3 prefix."""
    adapter = load_command_adapter(adapter_path("obstore"))
    request = CommandRequest("stream-jsonl", BUCKET, REGION, prefix, tool="obstore")
    with pytest.raises(CommandAdapterError, match="whole path segment"):
        adapter.compile(request)


def test_obstore_states_signing_endpoint_and_chunk_size_explicitly() -> None:
    adapter = load_command_adapter(adapter_path("obstore"))
    manifest = adapter.modes["stream-jsonl"]
    # One continuation chain: no width axis, and no storage class to emit.
    assert dict(manifest.axes) == {}
    assert manifest.fields == ("key", "size", "etag", "mtime")
    assert manifest.product_channel == "stdout"

    def argv(**overrides: Any) -> tuple[str, ...]:
        return adapter.compile(
            CommandRequest("stream-jsonl", BUCKET, REGION, tool="obstore", **overrides)
        )

    assert argv()[-3:] == ("--unsigned", "--chunk-size", "50")
    assert argv(signed=True)[-3:] == ("--signed", "--chunk-size", "50")
    assert argv(config={"chunk_size": 1000})[-1] == "1000"
    assert argv(config={"chunk_size": 2**64 - 1})[-1] == str(2**64 - 1)
    # Beyond a 64-bit usize the binding raises OverflowError before any request.
    for bad in (0, -1, True, "50", 1.5, 2**64):
        with pytest.raises(CommandAdapterError, match="chunk_size"):
            argv(config={"chunk_size": bad})
    https = "https://s3.example.test"
    assert argv(endpoint_url=https)[-5:-3] == ("--endpoint", https)
    with pytest.raises(CommandAdapterError, match="http:// or https://"):
        argv(endpoint_url="127.0.0.1:19090")


def _obstore_launcher() -> dict[str, Any]:
    """The launcher's functions, executed from source rather than imported: an
    import would leave a __pycache__ in build/, whose every file is a hashed build
    input. Nothing called here imports obstore."""
    path = ROOT / "tools/obstore/build/obstore_list.py"
    launcher: dict[str, Any] = {"__name__": "_obstore_launcher"}
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), launcher)
    return launcher


@pytest.mark.parametrize(
    "prefix", ["", "--/", "-/", "=/", "-a/", "--help/", "--prefix=x/", "-1/", "--whole-bucket/"]
)
def test_obstore_every_prefix_spelling_reaches_the_launcher_literally(prefix: str) -> None:
    """The scope token is split off by hand before argparse, so a prefix shaped
    like an option or a separator is the prefix; an empty one is the explicit
    whole-bucket token. The in-image check of the queries these send is the
    observation receipts/observations-v0.12.1/replay/requests.json."""
    adapter = load_command_adapter(adapter_path("obstore"))
    argv = adapter.compile(CommandRequest("stream-jsonl", BUCKET, REGION, prefix, tool="obstore"))
    assert argv[:3] == FIXED_PREFIXES["obstore"]
    parsed = _obstore_launcher()["parse_args"](list(argv[3:]))
    assert parsed.prefix == (prefix.removesuffix("/") if prefix else None)
    assert (parsed.bucket, parsed.region, parsed.unsigned) == (BUCKET, REGION, True)


@pytest.mark.parametrize(
    "scope",
    [
        (),
        ("--whole-bucket", "--prefix=a/"),
        ("--prefix=a/", "--prefix=b/"),
        ("--prefix=",),
        ("--prefix=/",),
        ("--prefix=abc",),
        ("--prefix", "a/"),
        # Paths object_store's parser would change: listed as something else.
        ("--prefix=//",),
        ("--prefix=a//",),
        ("--prefix=/a/",),
        ("--prefix=/a//",),
        ("--prefix=a/./",),
        ("--prefix=a/../",),
        ("--prefix=a\x01/",),
        ("--prefix=a\x7f/",),
    ],
)
def test_obstore_launcher_refuses_any_scope_but_exactly_one(scope: tuple[str, ...]) -> None:
    """No silent fallback to the whole bucket: a missing, doubled, empty or
    unterminated scope is a usage error before anything is listed."""
    base = ["--mode", "stream", "--bucket", BUCKET, "--region", REGION, "--unsigned"]
    with pytest.raises(SystemExit) as exited:
        _obstore_launcher()["parse_args"]([*base, *scope, "--chunk-size", "50"])
    assert exited.value.code == 2


OBSTORE_PREFIX_SPELLINGS = (
    "a/", "a/b/", "--/", "-/", "=/", "-a/", "--help/", "--prefix=x/", "-1/", "caf\u00e9/",
    "a b/", "a", "/", "//", "a//", "/a/", "/a//", "a//b/", "./", "a/./", "a/../", "../",
    "a\x01/", "a\x7f/", "a\t/",
)  # fmt: skip


@pytest.mark.parametrize("prefix", OBSTORE_PREFIX_SPELLINGS)
def test_obstore_launcher_and_adapter_accept_exactly_the_same_prefixes(prefix: str) -> None:
    """The launcher repeats the adapter's unchanged-path rule; on every spelling
    the two agree, and what both accept the launcher passes on as the adapter
    rendered it."""
    from benchmark.runtime.command_adapter import CommandAdapterError as Refused

    adapter = load_command_adapter(adapter_path("obstore"))
    try:
        adapter.compile(CommandRequest("stream-jsonl", BUCKET, REGION, prefix, tool="obstore"))
        adapter_accepts = True
    except Refused:
        adapter_accepts = False
    launcher = _obstore_launcher()
    try:
        parsed = launcher["scope_prefix"]([f"--prefix={prefix}"])
        launcher_accepts = True
    except launcher["ScopeError"]:
        launcher_accepts = False
    assert adapter_accepts == launcher_accepts
    if launcher_accepts:
        assert parsed == prefix.removesuffix("/")


DATACHAIN_ENV = {
    "DATACHAIN_DIR": f"{SINK}/datachain",
    "DATACHAIN_NO_ANALYTICS": "1",
}


@pytest.mark.parametrize("mode", ["list-storage-tsv", "read-storage-snapshot"])
@pytest.mark.parametrize(
    ("config", "switch"),
    [({}, "1"), ({"range_listing": "on"}, "1"), ({"range_listing": "off"}, "0")],
)
def test_datachain_renders_signing_state_directory_and_range_switch(
    mode: str, config: dict[str, object], switch: str
) -> None:
    """Signing is explicit both ways, DataChain's state lives in a fresh directory
    in the sink, telemetry is off, and the one documented range switch reaches the
    environment; nothing reaches argv but the mode, URI, region and signing."""
    adapter = load_command_adapter(adapter_path("datachain"))
    for signed, flag in ((False, "--anonymous"), (True, "--signed")):
        request = CommandRequest(
            mode, BUCKET, REGION, tool="datachain", signed=signed, config=config, sink_dir=SINK
        )
        assert adapter.compile(request) == (
            "/opt/datachain/bin/datachain-list",
            mode,
            f"s3://{BUCKET}/",
            "--region",
            REGION,
            flag,
        )
        assert adapter.build_env(request) == {**DATACHAIN_ENV, "DATACHAIN_RANGE_LISTING": switch}
    with pytest.raises(CommandAdapterError, match="sink directory"):
        adapter.compile(CommandRequest(mode, BUCKET, REGION, tool="datachain"))


@pytest.mark.parametrize(
    "prefix",
    [
        "p",
        "--",
        "/p/",
        "p*/",
        "p?/",
        "p[0]/",
        "p[/",
        "p{a,b}/",
        "p{1..3}/",
        "p{a..c}/",
        "{{a,b}}/",
        "a/b",
    ],
)
def test_datachain_refuses_a_prefix_it_would_read_as_another_scope(prefix: str) -> None:
    adapter = load_command_adapter(adapter_path("datachain"))
    for mode in sorted(adapter.modes):
        with pytest.raises(CommandAdapterError, match="another scope"):
            adapter.compile(
                CommandRequest(mode, BUCKET, REGION, prefix, tool="datachain", sink_dir=SINK)
            )


@pytest.mark.parametrize("value", ["true", "ON", "0", 0, 1, True])
def test_datachain_range_switch_takes_only_on_or_off(value: object) -> None:
    adapter = load_command_adapter(adapter_path("datachain"))
    with pytest.raises(CommandAdapterError, match="range_listing"):
        adapter.compile(
            CommandRequest(
                "list-storage-tsv",
                BUCKET,
                REGION,
                tool="datachain",
                config={"range_listing": value},
                sink_dir=SINK,
            )
        )


def test_datachain_declares_two_products_and_no_width_axis() -> None:
    """A text stream and DataChain's own SQLite catalog: different products, four
    fields each, and no concurrency axis, since upstream documents no width."""
    adapter = load_command_adapter(adapter_path("datachain"))
    stream, snapshot = adapter.modes["list-storage-tsv"], adapter.modes["read-storage-snapshot"]
    assert (stream.product, stream.product_channel, stream.product_file) == (
        "text",
        "stdout",
        "listing.tsv",
    )
    assert stream.compresses_product
    assert (snapshot.product, snapshot.product_channel, snapshot.product_file) == (
        "sqlite",
        "dataset",
        "datachain",
    )
    assert not snapshot.compresses_product
    for manifest in (stream, snapshot):
        assert manifest.fields == ("key", "size", "etag", "mtime")
        assert dict(manifest.axes) == {}
    assert adapter.accepted_config_keys == {"mode", "range_listing"}
    assert adapter.supports_signed and adapter.supports_unsigned


@pytest.mark.parametrize(
    "prefix",
    [
        "-a/",
        "--help/",
        "-1/",
        "--config=x/",
        "--/",
        "-/",
        "=/",
        # Literal to DataChain: a lone `]` is not glob magic, and a brace group
        # with no comma and no range body, or one never closed, is not expanded.
        "x{a}]/",
        "x]/",
        "x{}/",
        "x{/",
        "x}/",
        "a{a..9}/",
    ],
)
def test_datachain_carries_an_option_shaped_prefix_inside_its_uri(prefix: str) -> None:
    adapter = load_command_adapter(adapter_path("datachain"))
    argv = adapter.compile(
        CommandRequest("list-storage-tsv", BUCKET, REGION, prefix, tool="datachain", sink_dir=SINK)
    )
    assert argv[2] == f"s3://{BUCKET}/{prefix}"
    assert prefix not in argv[3:]


def _disky_request(
    mode: str, prefix: str = "", config: Mapping[str, object] | None = None
) -> CommandRequest:
    return CommandRequest(
        mode, BUCKET, REGION, prefix, tool="disky", signed=True, sink_dir=SINK, config=config or {}
    )


@pytest.mark.parametrize("prefix", ["/lead/", "no-slash", "two//", "/", "//", "a//"])
def test_disky_refuses_a_prefix_it_would_rewrite(prefix: str) -> None:
    """disky lists `p.strip("/") + "/"`; any other spelling names another scope."""
    adapter = load_command_adapter(adapter_path("disky"))
    for mode, config in (("adaptive", {"concurrency": 2}), ("serial", {})):
        with pytest.raises(CommandAdapterError, match="only a prefix"):
            adapter.compile(_disky_request(mode, prefix, config))


@pytest.mark.parametrize(
    ("config", "match"),
    [
        ({}, "stated concurrency"),
        ({"concurrency": 0}, "positive integer"),
        ({"concurrency": -1}, "positive integer"),
        ({"concurrency": True}, "positive integer"),
        ({"concurrency": 2, "threads": 0}, "positive integer"),
        ({"concurrency": 2, "threads": "3"}, "positive integer"),
    ],
)
def test_disky_adaptive_refuses_a_width_that_is_not_positive(
    config: dict[str, object], match: str
) -> None:
    """`-P 0` falls back to the host's processor count and `-w 0` starts no range
    thread, which writes an empty listing and exits 0."""
    adapter = load_command_adapter(adapter_path("disky"))
    with pytest.raises(CommandAdapterError, match=match):
        adapter.compile(_disky_request("adaptive", config=config))


def test_disky_renders_threads_and_serial_refuses_them() -> None:
    adapter = load_command_adapter(adapter_path("disky"))
    argv = adapter.compile(_disky_request("adaptive", config={"concurrency": 4, "threads": 8}))
    assert argv[argv.index("-P") : argv.index("-P") + 4] == ("-P", "4", "-w", "8")
    with pytest.raises(CommandAdapterError, match="takes no threads"):
        adapter.compile(_disky_request("serial", config={"threads": 2}))


def test_disky_declares_two_dataset_modes_of_four_fields() -> None:
    adapter = load_command_adapter(adapter_path("disky"))
    for manifest in adapter.modes.values():
        assert manifest.product == "parquet"
        assert manifest.product_channel == "dataset"
        assert manifest.fields == ("key", "size", "etag", "mtime")
    assert adapter.modes["adaptive"].axes["concurrency"] == Stated()
    assert adapter.modes["serial"].axes["concurrency"] == Fixed(1)
    assert adapter.modes["serial"].purpose_ceiling == "diagnostic"
    assert not adapter.supports_unsigned


@pytest.mark.parametrize("prefix", ["-a/", "--help/", "-1/", "a=b/"])
def test_disky_passes_an_option_shaped_prefix_as_one_argument(prefix: str) -> None:
    """`--prefix=VALUE` is one token, so click cannot read the prefix as an option."""
    adapter = load_command_adapter(adapter_path("disky"))
    argv = adapter.compile(_disky_request("serial", prefix))
    assert f"--prefix={prefix}" in argv
    assert prefix not in argv


@pytest.mark.parametrize(
    ("mode", "config", "match"),
    [
        ("serial", {"concurrency": 5}, "serial runs at -P 1"),
        ("serial", {"concurrency": True}, "serial runs at -P 1"),
        ("adaptive", {"concurrency": 1, "threads": 1}, "use mode serial"),
    ],
)
def test_disky_keeps_the_one_thread_command_to_serial(
    mode: str, config: dict[str, object], match: str
) -> None:
    adapter = load_command_adapter(adapter_path("disky"))
    with pytest.raises(CommandAdapterError, match=match):
        adapter.compile(_disky_request(mode, config=config))
