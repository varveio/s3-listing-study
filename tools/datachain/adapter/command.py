#!/usr/bin/env python3
"""Compile DataChain 0.63.4 listing parameters into exact in-image argv.

DataChain is a Python library; its CLI has no command that streams a listing
with sizes, ETags and times (``datachain ls`` prints names, ``find`` five fixed
columns, and both list with ``versions=True``). The subject is therefore the
study's launcher ``build/datachain-list.py``, installed at
``/opt/datachain/bin/datachain-list``, which makes one library call per mode:

``list-storage-tsv``
    ``dc.list_storage(uri, versions=False, anon=..., client_config=...)``,
    iterated; one escaped ``key<TAB>size<TAB>etag<TAB>last_modified`` line per
    row on stdout. The library's lightweight iterator: nothing is persisted.
``read-storage-snapshot``
    ``dc.read_storage(uri, update=True, versions=False, anon=...,
    client_config=...).exec()``: DataChain lists the storage and writes the
    listing into its own catalog (SQLite, under ``DATACHAIN_DIR``) as a
    snapshot. That catalog directory is the product; ``normalize.py`` reads
    the snapshot's rows back after the subject has exited, outside its timed
    work, as the verifier reads Swath's Parquet dataset.

Both modes run one engine; neither is pooled with or ranked against the other.
"""

import re

from benchmark.runtime.command_adapter import (
    CommandAdapterError,
    CommandRequest,
    Executable,
    Mode,
    command_adapter_main,
)

TOOL = "datachain"
LAUNCHER = Executable("datachain-list", ("/opt/datachain/bin/datachain-list",))
EXECUTABLES = (LAUNCHER,)

SUPPORTS_UNSIGNED = True
"""``--anonymous`` passes ``anon=True``: unsigned requests. The signed path
passes ``anon=False`` and leaves credentials to the AWS credential chain. Both
modes were observed unsigned; only ``list-storage-tsv`` with range listing on
was also observed signed, with LocalStack's ``test``/``test`` credential, which
that emulator accepted.
``anon`` is never left at ``None``,
under which DataChain chooses unsigned requests itself when it finds no
credentials (claim ``anon-none-chooses``)."""

SUPPORTS_SIGNED = True

CONFIG_KEYS = frozenset({"range_listing"})
"""``range_listing``: ``"on"`` (DataChain's default) or ``"off"``, rendered as
``DATACHAIN_RANGE_LISTING=1`` or ``0``.

This is the only listing-width setting upstream documents (``docs/guide/env.md``
@8b7e923: set it to ``0`` or ``false`` "to list each bucket in one sequential
pass, without parallel key ranges or listing processes"). It is a switch, not a
number. With it on, the width is not settable: the engine runs up to 64 range
workers when a pool of child processes can exist and 16 otherwise, the pool's
size is ``min(8, usable CPUs)``, and whether and how far a listing splits
depends on its length and its keys (claims ``max-ranges``,
``child-process-maximum``, ``split-conditions``). Usable CPUs is the
allocation's subject vCPU count, which the plan already states and the case
already hashes; it is the second, interacting setting, held at whatever the
allocation gives and disclosed with every result. ``max_pool_connections``,
each client's HTTP connection-pool capacity, is left at its default of 64; it
is not the range-worker ceiling, and a client configuration could set it to
another value (claim ``max-pool-connections``).

There is therefore no ``concurrency`` axis: no number would be both settable and
true. An absent ``range_listing`` renders ``on``; a plan that cares states it.
"""

RANGE_LISTING = {"on": "1", "off": "0"}

FIELDS = ("key", "size", "etag", "mtime")
"""DataChain keeps a listed object's key, size, ETag and time; it does not keep
the storage class (claim ``storage-class-not-kept``)."""

LISTING = "listing"
SNAPSHOT = "snapshot"
STATE_DIR = "datachain"
"""``DATACHAIN_DIR``, under the attempt's sink so it is fresh per attempt. The
sink is uploaded only when the attempt retains its products, and only then is
what DataChain left here bound by the native manifest (or, under the minimal
replay evidence profile, sized by the native inventory). The launcher refuses
to start if it already holds anything. In
``read-storage-snapshot`` it is the product; in ``list-storage-tsv`` it is
expected to stay absent."""

MODES = {
    # Escaped TSV on stdout; the worker lands fd 1 in the file.
    "list-storage-tsv": Mode(
        product="text",
        fields=FIELDS,
        artifacts={LISTING: "listing.tsv"},
        product_artifact=LISTING,
    ),
    # DataChain's own catalog directory holding the snapshot (SQLite).
    "read-storage-snapshot": Mode(
        product="sqlite",
        fields=FIELDS,
        artifacts={SNAPSHOT: STATE_DIR},
        product_artifact=SNAPSHOT,
        product_channel="dataset",
    ),
}

GLOB_MAGIC = re.compile(r"[*?[]")
"""``glob.has_magic``'s test: DataChain reads the first path segment holding
``*``, ``?`` or ``[`` as a pattern (claim ``uri-patterns``). A ``]`` alone is
not magic and is listed literally."""

BRACE_RANGE = re.compile(r"([0-9]+|[A-Za-z])\.\.([0-9]+|[A-Za-z])")


def _brace_range(body: str) -> bool:
    """Whether ``{body}`` is a range DataChain expands (``{1..3}``, ``{a..c}``)."""
    match = BRACE_RANGE.fullmatch(body)
    return match is not None and match.group(1).isalpha() == match.group(2).isalpha()


def _braces_expand(text: str) -> bool:
    """Whether DataChain's brace expansion would change ``text``.

    The decision of ``expand_brace_pattern``
    (``src/datachain/lib/dc/storage_pattern.py:54-118`` @8b7e923): a ``{`` that
    never closes is a character; a closed group expands when it holds a comma at
    its own depth or its body is a letter or number range; any other closed
    group (``{a}``, ``{}``) stays literal, though braces inside it can still
    expand.
    """
    start = 0
    while (open_ := text.find("{", start)) >= 0:
        start = open_ + 1
        depth, comma = 0, False
        for close in range(open_, len(text)):
            if text[close] == "{":
                depth += 1
            elif text[close] == "}":
                depth -= 1
                if not depth:
                    break
            elif text[close] == "," and depth == 1:
                comma = True
        else:
            continue
        if comma or _brace_range(text[open_ + 1 : close]):
            return True
    return False


# Not set by the study, each at its upstream default:
#   retries: DataChain's session default is `adaptive` mode, 11 attempts, which
#     botocore uses only when nothing earlier in its resolution sets them; the
#     subject's environment carries no AWS_RETRY_MODE, AWS_MAX_ATTEMPTS,
#     AWS_DEFAULTS_MODE or config file, and no `retries` is passed (claims
#     `retry-defaults`, `retry-precedence`);
#   timeouts: s3fs's 5 s connect and 15 s read (claim `s3fs-timeouts`);
#   DATACHAIN_LISTING_REPLY_TIMEOUT: 300 s (claim `child-reply-timeout`);
#   max_pool_connections: 64 (claim `max-pool-connections`).
# Any of these, once a plan sets it, is tuning: disclosed wherever the result
# appears and matched by equivalent exploration on the other subjects.
#
# The subject environment holds AWS_REGION (the harness sets it), which keeps
# DataChain from turning on s3fs's bucket-region cache (claim
# `region-cache-default`).


def _range_listing(request: CommandRequest) -> str:
    value = request.config.get("range_listing", "on")
    if not isinstance(value, str) or value not in RANGE_LISTING:
        raise CommandAdapterError(f"{TOOL} range_listing must be 'on' or 'off'; got: {value!r}")
    return RANGE_LISTING[value]


def _sink(request: CommandRequest) -> str:
    if not request.sink_dir:
        raise CommandAdapterError(
            f"mode {request.mode!r} keeps DataChain's state directory in the sink and "
            "requires a sink directory"
        )
    return request.sink_dir.rstrip("/")


def _uri(request: CommandRequest) -> str:
    prefix = request.prefix
    if prefix and (
        not prefix.endswith("/")
        or prefix.startswith("/")
        or GLOB_MAGIC.search(prefix)
        or _braces_expand(prefix)
    ):
        raise CommandAdapterError(
            f"{TOOL} lists a prefix only when it ends in '/', does not start with '/', "
            "holds none of '*', '?' and '[' and holds no brace group DataChain expands: "
            f"DataChain would read {prefix!r} as another scope"
        )
    return f"s3://{request.bucket}/{prefix}"


def build_env(request: CommandRequest) -> dict[str, str]:
    """DataChain's state directory, telemetry off, and the range switch.

    A custom ``build_env`` replaces ``FUNCTIONAL_ENV``, so everything the
    subject needs is here. ``result.json`` records the argv, not this
    environment; ``range_listing`` reaches the record through ``config``.
    """
    return {
        "DATACHAIN_DIR": f"{_sink(request)}/{STATE_DIR}",
        "DATACHAIN_NO_ANALYTICS": "1",
        "DATACHAIN_RANGE_LISTING": _range_listing(request),
    }


def build_command(request: CommandRequest) -> tuple[str, ...]:
    if request.mode not in MODES:
        raise CommandAdapterError(f"unknown mode: {request.mode}")
    _sink(request)
    _range_listing(request)
    return (
        *LAUNCHER.argv,
        request.mode,
        _uri(request),
        "--region",
        request.region,
        "--signed" if request.signed else "--anonymous",
        *(("--endpoint-url", request.endpoint_url) if request.endpoint_url else ()),
    )


if __name__ == "__main__":
    raise SystemExit(command_adapter_main(build_command, prog="datachain command adapter"))
