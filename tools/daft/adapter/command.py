#!/usr/bin/env python3
"""Compile Daft v0.7.26 listing parameters into exact in-image argv.

Daft is a library, so the subject's command line is the study's launcher,
``build/daft_list.py``, run by the virtual environment's interpreter in isolated
mode (``-I``: no ``PYTHONPATH``, no user site, no script directory on
``sys.path``). The launcher calls the public ``daft.from_glob_path`` on the
native runner and writes Daft's rows as JSON Lines; ``normalize.py`` turns them
into contract rows.
"""

from benchmark.runtime.command_adapter import (
    Ceiling,
    CommandAdapterError,
    CommandRequest,
    Executable,
    Mode,
    command_adapter_main,
)

TOOL = "daft"
DAFT = Executable("daft", ("/opt/daft-venv/bin/python", "-I", "/opt/daft/daft_list.py"))
EXECUTABLES = (DAFT,)
SUPPORTS_UNSIGNED = True
"""Unsigned renders ``S3Config(anonymous=True)``: the client is built with no
credentials provider (``src/daft-io/src/s3_like.rs:503-550`` @aad22b9)."""

SUPPORTS_SIGNED = True
"""Signed renders ``--signed``: the launcher reads ``AWS_ACCESS_KEY_ID`` and
``AWS_SECRET_ACCESS_KEY`` (required) and ``AWS_SESSION_TOKEN`` (optional) from
the environment the worker gives the subject and passes them to ``S3Config``
explicitly, so the SDK's default credential chain is never probed. No committed
run has exercised the signed path."""

CONCURRENCY = Ceiling(8, "source@aad22b9")
"""Daft's ``S3Config(max_connections=...)``, default 8
(``src/common/io-config/src/s3.rs:239-269`` @aad22b9; the Python argument maps
to ``max_connections_per_io_thread``, ``src/common/io-config/src/python.rs:614-615``).

The recorded number is PER IO THREAD. The S3 source's request semaphore holds
``max_connections * IO-pool threads`` permits, and the pool has
``min(8, available parallelism)`` threads (``src/daft-io/src/s3_like.rs:736-750``,
``src/common/runtime/src/lib.rs:25-27,248-259``): 16 permits at the default on a
2-vCPU subject, 64 on eight or more visible CPUs. A permit is held for one page
request including its SDK retries. A ceiling, not a default, because the
achieved width is lower and data-dependent: requests are also bounded by the
number of live page chains the walk has, and a directory that falls back to a
flat listing is one serial chain (claims ``max-connections-per-io-thread``,
``flat-fallback-is-serial``).
"""

FIELDS = ("key", "size")
"""``from_glob_path`` emits a path and an optional size per object; ETag,
modification time and storage class are dropped by Daft's conversion of the
``ListObjectsV2`` response (claim ``two-of-five-fields``). The three are ``-``
in every row and are never synthesised."""

LISTING = "listing"
LISTING_FILE = "listing.jsonl"
"""The launcher writes the listing to this file in the sink itself, so nothing
Daft or its dependencies print on stdout can enter the product."""

MODES = {
    # daft.from_glob_path("s3://<bucket>/<prefix>**") on the native runner,
    # drained with iter_rows into one JSON object per row.
    "glob-jsonl": Mode(
        product="text",
        fields=FIELDS,
        axes={"concurrency": CONCURRENCY},
        artifacts={LISTING: LISTING_FILE},
        product_artifact=LISTING,
        product_channel="file",
    ),
}

FUNCTIONAL_ENV = {
    "DO_NOT_TRACK": "1",
    "SCARF_NO_ANALYTICS": "true",
    "DAFT_ANALYTICS_ENABLED": "0",
    "DAFT_RUNNER": "native",
    "DAFT_PROGRESS_BAR": "0",
}
"""Structural, not tuning. The first three are Daft's telemetry opt-outs:
without them ``import daft`` and every query start a best-effort request to
``daft.gateway.scarf.sh`` and ``osstelemetry.io`` (``daft/scarf_telemetry.py:32-129``
@aad22b9); the launcher sets them again before importing Daft and refuses to
run if Daft does not report them in force. ``DAFT_RUNNER=native`` names the
runner the launcher also selects with ``daft.set_runner_native()`` and checks.
``DAFT_PROGRESS_BAR=0`` turns off the native executor's progress display
(``src/daft-local-execution/src/runtime_stats/mod.rs:78-91`` @aad22b9), as
other capsules turn off theirs."""

# The knob inventory (claims and `docs/running.md` § "What the launcher sets").
#
# Exposed: `concurrency` -> `S3Config(max_connections=...)`, and nothing else.
#
# Defaults are listed, not tuned: none is exposed as configuration, and
# `retry_mode` in particular is not a config key.
#
# Defaults NOT set by the study, as `S3Config` resolves them when the launcher
# leaves them out (`src/common/io-config/src/s3.rs:239-269` @aad22b9; the
# launcher logs the resolved values on stderr): `retry_mode` adaptive,
# `num_tries` 25, `retry_initial_backoff_ms` 1000, `connect_timeout_ms` and
# `read_timeout_ms` 30000. The adaptive retry mode runs the resolved SDK's
# client rate limiter, which has a known defect upstream fixed in a later SDK
# release (claim `adaptive-retry-default`); replay never throttles, so the
# screen does not reach it.
#
# Not reachable from the public API, so constants rather than axes: the glob
# fanout limit (1,024) and the page size (1,000, sent as `max-keys`). The IO
# pool's thread count is `min(8, visible CPUs)` and not settable.
#
# Accepted and ignored, never swept: `results_buffer_size` on the iterators
# (the native runner drops it; claim `results-buffer-size-ignored`) and
# `S3Config(use_ssl=...)` (the endpoint URL's scheme decides).
#
# Any of the defaults, once a plan sets it, is tuning: it is disclosed wherever
# the result appears and matched by equivalent exploration on the other
# subjects.

GLOB_SYNTAX = frozenset("*?[]{}\\")

MAX_CONCURRENCY = 2**32 - 1
"""``S3Config(max_connections=...)`` is a Rust ``u32``
(``src/common/io-config/src/python.rs:578`` @aad22b9); a larger value would fail
inside the launcher, so it is refused here, at compile time."""


def _concurrency(request: CommandRequest) -> str:
    """Render the asked-for ceiling; declared in :data:`MODES`, never pinned here."""
    value = request.config.get("concurrency", CONCURRENCY.value)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_CONCURRENCY:
        raise CommandAdapterError(
            f"{TOOL} concurrency must be an integer from 1 to {MAX_CONCURRENCY}; got: {value!r}"
        )
    return str(value)


def _prefix(request: CommandRequest) -> str:
    prefix = request.prefix
    if prefix and not prefix.endswith("/"):
        raise CommandAdapterError(
            f"{TOOL} lists a prefix as the glob '<prefix>**', which is recursive only for an "
            f"empty prefix or one ending in '/': {prefix!r}"
        )
    if prefix.startswith("/") or "//" in prefix:
        raise CommandAdapterError(
            f"{TOOL} prefix starts with '/' or holds '//', which Daft's glob drops as empty "
            f"fragments (src/daft-io/src/object_store_glob.rs:189-205 @aad22b9), listing "
            f"another prefix: {prefix!r}"
        )
    if set(prefix) & GLOB_SYNTAX:
        raise CommandAdapterError(
            f"{TOOL} prefix holds glob syntax, which the launcher does not escape: {prefix!r}"
        )
    return prefix


def build_command(request: CommandRequest) -> tuple[str, ...]:
    """The launcher's argv. Every string value is spelled ``--name=value``, so a
    prefix such as ``-a/`` is never read as an option; the integer width is a
    separate token."""
    if request.mode not in MODES:
        raise CommandAdapterError(f"unknown mode: {request.mode}")
    if not request.sink_dir:
        raise CommandAdapterError(
            f"mode {request.mode!r} writes its listing into the sink and requires a sink directory"
        )
    sink = request.sink_dir.rstrip("/")
    return (
        *DAFT.argv,
        f"--bucket={request.bucket}",
        f"--region={request.region}",
        f"--prefix={_prefix(request)}",
        f"--output={sink}/{LISTING_FILE}",
        "--max-connections",
        _concurrency(request),
        *((f"--endpoint-url={request.endpoint_url}",) if request.endpoint_url else ()),
        *(("--signed",) if request.signed else ()),
    )


if __name__ == "__main__":
    raise SystemExit(command_adapter_main(build_command, prog="daft command adapter"))
