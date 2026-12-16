#!/usr/bin/env python3
"""Compile disky `disk-tree bulk-list -a` parameters into exact in-image argv.

Subject: Open-Athena/disky, branch `cloud`, commit
1e0b516a57c1eeac994ab158c1634f990333170f (no release exists). The command is
still named `disk-tree`, the project's former name.
"""

from benchmark.runtime.command_adapter import (
    CommandAdapterError,
    CommandRequest,
    Executable,
    Fixed,
    Mode,
    Stated,
    command_adapter_main,
)

TOOL = "disky"
DISK_TREE = Executable("disk-tree", ("/opt/disky-venv/bin/disk-tree",))
"""The console script uv installs into the environment. Its shebang names the
environment's interpreter, `/opt/disky-venv/bin/python`, a symlink to the
checksum-pinned CPython 3.12 at `/opt/disky-python`; the toolbox copies both
directories whole, so no wrapper is needed."""
EXECUTABLES = (DISK_TREE,)
SUPPORTS_UNSIGNED = False
"""disky has no anonymous mode: `S3BulkLister._client` builds a boto3 client
from the ambient credential chain or a named profile and never sets
`signature_version=UNSIGNED` (`src/disk_tree/find/bulk_s3.py:55-101`
@1e0b516). Every case signs with the plan's `auth_role`, as s3p, s3kor and ps3
do."""

CONFIG_KEYS = frozenset({"threads"})
"""`threads` is `-w/--threads`, the range threads per worker process, default 3
(`--help`; `src/disk_tree/cli/bulk_list.py:48` @1e0b516). It is a second width
knob beside `concurrency`; whatever a plan sets here is tuning and is disclosed
with the result."""

THREADS_DEFAULT = 3
"""`-w`'s default, printed by `disk-tree bulk-list --help`. Always rendered, so
the argv records the value the run used."""

CONCURRENCY = Stated()
"""`concurrency` is `-P/--procs`, the worker processes, which `--help` tells
users to scale ("Scale this with cores, not -w"). Its default is
`os.cpu_count()` (`_resolve_procs`, `src/disk_tree/cli/bulk_list.py:24-27`
@1e0b516): the host's processor count, not the container's CPU quota, so there
is no number to declare and a plan must state one.

The request fan-out is `-P` x `-w` range threads, each one ListObjectsV2 chain
over its own key range. The width the run reached is data- and timing-dependent
(a range splits only when a peer is idle, from its second page on); the final
range count is in `_SUCCESS.json`."""

FIELDS = ("key", "size", "etag", "mtime")
"""disky writes `name`, `size_bytes`, `created` and `version` (the ETag) per
object. Its fifth column, `storage_class_id`, cannot be mapped back to a class
name: the adaptive path codes S3's class string with the GCS table, so
`STANDARD` is 1 and every other class, and a class S3 omitted, is 0
(`entries_to_frame` with `SII_CLASS_IDS`, `src/disk_tree/find/bulk.py:295-334`,
`src/disk_tree/listing.py:33` @1e0b516). The normaliser emits `-` for it."""

LISTING = "listing"
"""The logical name both modes publish their listing under."""

DATASET_NAME = "listing"
"""The directory under the sink that `-o` names. disky writes
`shard-NN-NNNN.parquet` files and, last and only on success, `_SUCCESS.json`
into it."""

MODES = {
    # The researched operation: adaptive key-range splitting across -P
    # processes of -w threads.
    "adaptive": Mode(
        product="parquet",
        fields=FIELDS,
        axes={"concurrency": CONCURRENCY},
        artifacts={LISTING: DATASET_NAME},
        product_artifact=LISTING,
        product_channel="dataset",
    ),
    # The same command at -P 1 -w 1: one thread holds the one range and is
    # never idle, so it never splits, and a cold whole-bucket run sends no
    # HeadObject (a prefixed one still sends one on its seed). The one
    # configuration the adapter permits on the replay endpoint, and only without
    # a prefix. In no plan.
    "serial": Mode(
        product="parquet",
        fields=FIELDS,
        axes={"concurrency": Fixed(1)},
        artifacts={LISTING: DATASET_NAME},
        product_artifact=LISTING,
        product_channel="dataset",
        purpose_ceiling="diagnostic",
    ),
}
"""`parquet`, not `parquet-sorted`: each shard holds one sorted run per range a
process listed, so the dataset is piecewise sorted, not sorted."""

# The knob inventory, as `disk-tree bulk-list --help` (1e0b516) prints it.
#
# Exposed: `concurrency` -> `-P/--procs`; `threads` -> `-w/--threads`.
#
# Set by every mode and never by a plan: `-a` (adaptive), `-o <sink>/listing`,
# `-x error` (refuse a non-empty output directory; `reuse` can exit 0 without
# listing), `-r <region>`, `-p <prefix>` when a prefix is asked for, `-E
# <endpoint>` when one is set.
#
# Not exposed, upstream default kept: `DT_S3_MAX_ATTEMPTS` (10, botocore
# `adaptive` retry mode, `src/disk_tree/find/bulk_s3.py:81-86` @1e0b516).
#
# Not used: `-f/--profile` (the harness supplies credentials through the
# environment), `--warm-from` (seeds ranges from a prior run), `-W`
# (planned mode), `-c`, `-D`, `-l`, `-L` (GCS and Hugging Face only), and the
# planned mode (without `-a`), whose prefix discovery belongs to another
# family.
#
# Requests. Besides ListObjectsV2, the adaptive path sends one HeadObject on
# the start key of every range whose start is not empty, before that range's
# first list request (`stream_pages`, `src/disk_tree/find/bulk_s3.py:173-183`
# @1e0b516): every donated range, and a prefixed run's seed range. When
# botocore, after its own retries, raises an error coded other than 404 or
# NoSuchKey, the range fails unretried and the run exits non-zero without
# `_SUCCESS.json`.


def _positive(value: object, what: str) -> str:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise CommandAdapterError(f"{TOOL} {what} must be a positive integer; got: {value!r}")
    return str(value)


def _sink(request: CommandRequest) -> str:
    if not request.sink_dir:
        raise CommandAdapterError(f"{TOOL} writes its listing into the sink and requires one")
    return request.sink_dir.rstrip("/")


def _prefix(request: CommandRequest) -> tuple[str, ...]:
    """`--prefix=PREFIX`, one argument, only for a prefix disky lists exactly as given.

    disky rewrites a prefix `p` to `p.strip("/") + "/"` and an empty or
    all-slash one to none (`list_bucket_adaptive`,
    `src/disk_tree/find/bulk_adaptive.py:428` @1e0b516). A prefix that rewrite
    would change names a different scope, so it is refused.
    """
    prefix = request.prefix
    if not prefix:
        return ()
    stripped = prefix.strip("/")
    if not stripped or stripped + "/" != prefix:
        listed = repr(stripped + "/") if stripped else "the whole bucket"
        raise CommandAdapterError(
            f"{TOOL} lists prefix {prefix!r} as {listed}; only a prefix with no leading '/' "
            "and exactly one trailing '/' is listed as given"
        )
    return (f"--prefix={prefix}",)


def _widths(request: CommandRequest) -> tuple[str, str]:
    if request.mode == "serial":
        if "threads" in request.config:
            raise CommandAdapterError(f"{TOOL} serial runs at -w 1; it takes no threads")
        concurrency = request.config.get("concurrency", 1)
        if isinstance(concurrency, bool) or concurrency != 1:
            raise CommandAdapterError(
                f"{TOOL} serial runs at -P 1; got concurrency {concurrency!r}"
            )
        return "1", "1"
    if request.mode != "adaptive":
        raise CommandAdapterError(f"unknown mode: {request.mode}")
    if "concurrency" not in request.config:
        raise CommandAdapterError(f"{TOOL} adaptive needs a stated concurrency (-P)")
    procs = _positive(request.config["concurrency"], "concurrency (-P)")
    threads = _positive(request.config.get("threads", THREADS_DEFAULT), "threads (-w)")
    if (procs, threads) == ("1", "1"):
        # One thread in all never donates: that is the serial mode, with its own
        # purpose ceiling and endpoint rule, and it is spelled only as such.
        raise CommandAdapterError(f"{TOOL} adaptive at -P 1 -w 1 never splits; use mode serial")
    return procs, threads


def _refuse_endpoint(request: CommandRequest) -> None:
    """Refuse a mode that would send HeadObject to a custom endpoint.

    The study's replay endpoint serves ListObjectsV2 only and answers HeadObject
    405, which disky treats as a failed range (see `receipts/`). The adaptive
    mode sends one HEAD per donated range, so it is refused there; `serial`
    sends one only for a prefixed seed range.
    """
    if not request.endpoint_url:
        return
    if request.mode == "adaptive":
        raise CommandAdapterError(
            f"{TOOL} adaptive sends HeadObject on each split range's start key; the "
            "ListObjectsV2-only replay endpoint cannot answer it"
        )
    if request.prefix:
        raise CommandAdapterError(
            f"{TOOL} serial sends HeadObject on a prefix's seed key before listing it; the "
            "ListObjectsV2-only replay endpoint cannot answer it"
        )


def build_env(request: CommandRequest) -> dict[str, str]:
    """Path-style addressing for a custom endpoint, which the replay server needs.

    boto's `auto` addressing is path-style for an IP-literal endpoint anyway;
    disky's `DT_S3_ADDRESSING_STYLE` states it (`src/disk_tree/find/bulk_s3.py:93-95`
    @1e0b516). Empty for ordinary S3, so its environment is unchanged.
    """
    return {"DT_S3_ADDRESSING_STYLE": "path"} if request.endpoint_url else {}


def build_command(request: CommandRequest) -> tuple[str, ...]:
    _refuse_endpoint(request)
    procs, threads = _widths(request)
    return (
        *DISK_TREE.argv,
        "bulk-list",
        "-a",
        f"s3://{request.bucket}",
        "-o",
        f"{_sink(request)}/{DATASET_NAME}",
        "-x",
        "error",
        "-P",
        procs,
        "-w",
        threads,
        "-r",
        request.region,
        *_prefix(request),
        *(("-E", request.endpoint_url) if request.endpoint_url else ()),
    )


if __name__ == "__main__":
    raise SystemExit(command_adapter_main(build_command, prog="disky command adapter"))
