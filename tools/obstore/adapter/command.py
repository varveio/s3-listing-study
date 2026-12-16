#!/usr/bin/env python3
"""Compile obstore 0.12.1 listing parameters into exact in-image argv.

obstore is a Python library, not a command, so the subject's entry point is the
study's launcher, ``tools/obstore/build/obstore_list.py``, installed at
``/opt/obstore/obstore_list.py`` and run by the subject's own virtual
environment in isolated mode. The launcher is study-authored code inside the
timed boundary; it calls ``obstore.list`` on an unprefixed ``S3Store`` and
writes one JSON object per row (``adapter/normalize.py`` reads it).

Knobs (``docs/mechanism.md``; claims in ``data/claims.json``):

* There is no width or concurrency knob. ``obstore.list`` drives one
  continuation-token chain of ``ListObjectsV2`` requests with at most one
  request in flight (claim ``list-is-one-serial-chain``), so no mode declares a
  ``concurrency`` axis: the absence means "no such knob", not "not asked".
* ``chunk_size`` is a config key, not an axis: how many rows obstore hands
  Python per iteration step. It changes no request (claim
  ``chunk-size-is-conversion-only``). ``build_command`` always renders it,
  defaulting to obstore's own 50 (``obstore/src/list.rs:351`` @117240d), so the
  recorded argv carries the value; a plan that states 50 and one that omits it
  produce different config blobs for the same argv. Stating any other value is
  tuning and is disclosed wherever the result appears.
* Retry, timeout and client options stay at obstore's defaults (claim
  ``retry-defaults``); none is exposed.
* Page size is not exposed by the library (no ``max-keys`` is sent).

Prefixes: obstore prefixes are whole path segments and are themselves parsed by
``Path::parse``, while ``CommandRequest.prefix`` is a literal S3 prefix. The
scope is always explicit: an empty prefix renders ``--whole-bucket``; a
non-empty one is accepted only when it ends in ``/`` and, with that one ``/``
removed, survives ``Path::parse`` unchanged, and is rendered literally, final
``/`` included, as one ``--prefix=PREFIX`` token. The launcher reads that token
by hand, not through argparse, removes the ``/`` and hands obstore the rest,
which obstore sends back with the ``/`` re-appended (claim
``prefix-is-segment-wise``), so the request carries exactly the literal prefix
asked for, whatever it looks like (``--/``, ``-a/``, ``--help/``). Every other
non-empty prefix is refused here, and a scope token the launcher cannot read
is refused there; nothing falls back to a whole-bucket listing.
"""

from benchmark.runtime.command_adapter import (
    CommandAdapterError,
    CommandRequest,
    Executable,
    Mode,
    command_adapter_main,
)

TOOL = "obstore"
OBSTORE = Executable(
    "obstore", ("/opt/obstore-venv/bin/python", "-I", "/opt/obstore/obstore_list.py")
)
EXECUTABLES = (OBSTORE,)
CONFIG_KEYS = frozenset({"chunk_size"})
SUPPORTS_UNSIGNED = True
"""``--unsigned`` builds the store with ``skip_signature=True``: no credential
lookup and no signature (claim ``skip-signature-is-unsigned``). ``--signed``
sets it ``False`` and leaves the credential to the ``AWS_*`` variables the
harness passes, which ``S3Store`` reads through ``from_env``; no committed run
has exercised the signed path."""

CHUNK_SIZE_DEFAULT = 50
"""obstore's own ``chunk_size`` default (``obstore/src/list.rs:351`` @117240d)."""

CHUNK_SIZE_MAX = 2**64 - 1
"""The binding takes ``chunk_size`` as a Rust ``usize`` (``obstore/src/list.rs:357``
@117240d), 64 bits on linux/amd64; a larger value fails in the launcher with
``OverflowError`` before any request, so it is refused here instead."""

FIELDS = ("key", "size", "etag", "mtime")
"""object_store parses Key, Size, LastModified and ETag from a ListObjectsV2
page and nothing else, so storage class is never exposed (claim
``fields-are-key-size-etag-mtime``)."""

LISTING = "listing"
"""The logical name the mode publishes its listing under."""

MODES = {
    # Synchronous iteration of obstore.list(); the launcher prints JSON lines on
    # stdout and the worker lands fd 1 in the declared file.
    "stream-jsonl": Mode(
        product="text",
        fields=FIELDS,
        artifacts={LISTING: "listing.jsonl"},
        product_artifact=LISTING,
    ),
}

DELIMITER = "/"


def _path_parse_unchanged(value: str) -> bool:
    """Whether object_store's ``Path::parse`` returns ``value`` byte-identical.

    ``Path::parse`` strips one leading and one trailing ``/`` and refuses an
    empty segment, a ``.`` or ``..`` segment, or a segment holding an ASCII
    control character (``src/path/mod.rs:178-202``, ``src/path/parts.rs:54-75``
    @279572e). A value that comes back unchanged therefore neither begins nor
    ends with ``/`` and has none of those segments.
    """
    if not value or value.startswith(DELIMITER) or value.endswith(DELIMITER):
        return False
    for segment in value.split(DELIMITER):
        if segment in ("", ".", ".."):
            return False
        if any(ord(char) < 0x20 or ord(char) == 0x7F for char in segment):
            return False
    return True


def _prefix(request: CommandRequest) -> tuple[str, ...]:
    if not request.prefix:
        return ("--whole-bucket",)
    stripped = request.prefix.removesuffix(DELIMITER)
    if stripped == request.prefix or not _path_parse_unchanged(stripped):
        raise CommandAdapterError(
            f"{TOOL} lists by whole path segment: a prefix must end in '/' and, without that "
            "'/', be a path obstore parses unchanged (no leading '/', no empty, '.' or '..' "
            f"segment, no control character); got: {request.prefix!r}"
        )
    # One token, the literal S3 prefix: the launcher splits it off by hand before
    # argparse, whose reading of values like "--" differs between Python versions.
    return (f"--prefix={request.prefix}",)


def _endpoint(request: CommandRequest) -> tuple[str, ...]:
    if not request.endpoint_url:
        return ()
    if not request.endpoint_url.startswith(("http://", "https://")):
        raise CommandAdapterError(
            f"{TOOL} custom endpoints must be http:// or https:// URLs: {request.endpoint_url!r}"
        )
    return ("--endpoint", request.endpoint_url)


def _chunk_size(request: CommandRequest) -> str:
    value = request.config.get("chunk_size", CHUNK_SIZE_DEFAULT)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= CHUNK_SIZE_MAX:
        raise CommandAdapterError(
            f"{TOOL} chunk_size must be a positive integer no larger than {CHUNK_SIZE_MAX} "
            f"(a 64-bit usize); got: {value!r}"
        )
    return str(value)


def build_command(request: CommandRequest) -> tuple[str, ...]:
    if request.mode not in MODES:
        raise CommandAdapterError(f"unknown mode: {request.mode}")
    return (
        *OBSTORE.argv,
        "--mode",
        "stream",
        "--bucket",
        request.bucket,
        "--region",
        request.region,
        *_prefix(request),
        *_endpoint(request),
        "--signed" if request.signed else "--unsigned",
        "--chunk-size",
        _chunk_size(request),
    )


if __name__ == "__main__":
    raise SystemExit(command_adapter_main(build_command, prog="obstore command adapter"))
