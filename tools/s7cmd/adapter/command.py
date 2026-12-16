#!/usr/bin/env python3
"""Compile s7cmd listing parameters into exact in-image argv."""

from benchmark.runtime.command_adapter import (
    Ceiling,
    CommandAdapterError,
    CommandRequest,
    Executable,
    Inert,
    Mode,
    command_adapter_main,
)

TOOL = "s7cmd"
S7CMD = Executable("s7cmd", ("/usr/local/bin/s7cmd",))
EXECUTABLES = (S7CMD,)
CONFIG_KEYS = frozenset({"aws_max_attempts", "parallel_depth"})
SUPPORTS_UNSIGNED = True
"""--target-no-sign-request lists anonymously. The signed path drops the flag
and has not been exercised by a committed run."""

CONCURRENCY = Ceiling(64, "help")
"""s7cmd's own width when unsilenced: `--max-parallel-listings [default: 64]`
(`receipts/observations-v1.11.0/image/ls-help.txt:326`; the same default at
v1.5.0, `receipts/smoke/_build/help-and-version.txt:328`).

A ceiling because the number only sizes the `Arc<Semaphore>` a listing task
holds while it pages: since s3ls-rs 1.1.0 that includes the sequential leaf
scans below `--max-parallel-listing-max-depth` (default 2), so it is an upper
bound on concurrent logical page fetches. It is not the achieved width: tasks
are spawned per prefix before they acquire a permit, so pending tasks can far
exceed it, and a permit holder may be sending entries downstream, waiting for a
rate-limit token or handling a response with no request outstanding. A bucket
with no `/` hierarchy discovers no prefixes and pages sequentially. Achieved
width is a fact about a run and needs request instrumentation to establish.
(At s3ls-rs 1.0.3, the engine behind every v1.5.0 record, a leaf scan released
its permit before paging, so the number bounded neither leaf scans nor the
total of leaf and discovery requests.)

What a campaign asks s7cmd for is plan content -- the historical cap of 16 is a
`concurrency` row field in `benchmark/plans/buckets/*.yaml`, where it is visible
and reviewable, not a number this capsule decides. The smoke receipts that ran
at 16 are read against that in `docs/running.md`.
"""

ALL_FIELDS = ("key", "size", "etag", "mtime", "storage_class")
"""What `--tsv --show-storage-class --show-etag` and `--json` both carry."""
ALIGNED_FIELDS = ("key", "size", "mtime")
"""The default formatter prints date, size and key only."""
KEY_FIELDS = ("key",)

PARALLEL = {"concurrency": CONCURRENCY}
"""Recursive modes: `-r` sets no delimiter, which is what arms the parallel path
(`use_parallel = max_parallel_listings > 1 && delimiter.is_none() && (not an
Express One Zone `--x-s3` bucket || opted in)`). This adapter passes no Express
One Zone opt-in, so on such a bucket every recursive mode dispatches
sequentially whatever `concurrency` says."""
SEQUENTIAL = {"concurrency": Inert()}
"""Without `-r` the engine always sets `delimiter = "/"`, so the same flag reaches
a listing that is one sequential paginated call whatever it says."""

LISTING = "listing"
"""The logical name every mode here publishes its listing under."""

TSV = {LISTING: "listing.tsv"}
JSON = {LISTING: "listing.json"}
TEXT = {LISTING: "listing.txt"}
"""What `--tsv` / `--json` / neither render on stdout. s7cmd takes no output
destination, so the worker lands fd 1 in the declared file, and `-vv` tracing
goes to stderr and leaves the product alone."""

MODES = {
    # Sorted: the Aggregator buffers every entry into a Vec and emits nothing
    # until the last page, so output is key-ordered and time-to-first-byte is
    # end-of-listing. `product` has no vocabulary for sorted text -- only
    # parquet-sorted -- so the fact lives here.
    "recursive-tsv": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=PARALLEL,
        artifacts=TSV,
        product_artifact=LISTING,
    ),
    # The full-fidelity mode that reaches `--no-sort`: the Aggregator streams,
    # so records arrive in listing order (lexicographic within one op,
    # interleaved across parallel ops) and no listing-sized Vec is held. That
    # does not make memory constant: the channel queues, prefix lists, pending
    # tasks and blocked pages still grow with the walk (docs/mechanism.md).
    "recursive-tsv-nosort": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=PARALLEL,
        artifacts=TSV,
        product_artifact=LISTING,
    ),
    "recursive-aligned": Mode(
        product="text",
        fields=ALIGNED_FIELDS,
        axes=PARALLEL,
        artifacts=TEXT,
        product_artifact=LISTING,
    ),
    "recursive-json": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=PARALLEL,
        artifacts=JSON,
        product_artifact=LISTING,
    ),
    "recursive-one": Mode(
        product="text",
        fields=KEY_FIELDS,
        axes=PARALLEL,
        artifacts=TEXT,
        product_artifact=LISTING,
    ),
    # The cheapest native enumeration product with the same streaming memory
    # behavior as recursive-tsv-nosort. Keep the sorted `recursive-one`
    # vocabulary separate: output shape alone does not make its buffering inert.
    "recursive-one-nosort": Mode(
        product="text",
        fields=KEY_FIELDS,
        axes=PARALLEL,
        artifacts=TEXT,
        product_artifact=LISTING,
    ),
    "all-versions": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=PARALLEL,
        artifacts=TSV,
        product_artifact=LISTING,
    ),
    # `--max-depth 1` takes the path dispatch picks (see PARALLEL). On parallel
    # dispatch the root task paginates the target prefix with delimiter `/` and
    # emits its common prefixes as boundary entries instead of spawning
    # children (one call per page of that level). On sequential dispatch --
    # concurrency 1, or an Express One Zone bucket, which this adapter never
    # opts in -- there is NO delimiter: every object beneath the prefix is
    # paged, and each one deeper than the limit is replaced by a synthesized
    # boundary prefix, emitted once (s3ls-rs storage/s3/mod.rs list_dispatch
    # and send_listed_entries).
    "max-depth": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=PARALLEL,
        artifacts=TSV,
        product_artifact=LISTING,
    ),
    "shallow-tsv": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=SEQUENTIAL,
        artifacts=TSV,
        product_artifact=LISTING,
    ),
    # `ls` with no target is ListBuckets, not a listing: `normalize.py` has no
    # query for it, and anonymously S3 answers 307 and the tool exits 1.
    "bucket-list": Mode(
        product="text",
        fields=KEY_FIELDS,
        axes=SEQUENTIAL,
        purpose_ceiling="diagnostic",
        artifacts=TEXT,
        product_artifact=LISTING,
    ),
}

SEQUENTIAL_MODES = frozenset({"shallow-tsv", "bucket-list"})
"""Modes that take no `--max-parallel-listings`, because it governs nothing they
do; the flag is accepted and declared :data:`SEQUENTIAL` rather than rendered."""


U16_MAX = 65_535
"""`--max-parallel-listings` and `--max-parallel-listing-max-depth` parse as `u16`
(s3ls-rs `config/args/mod.rs`), so a larger value would fail at argument parsing."""
U32_MAX = 4_294_967_295
"""`--aws-max-attempts` parses as `u32`."""


def _bounded(name: str, value: object, maximum: int) -> str:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise CommandAdapterError(
            f"{TOOL} {name} must be an integer from 1 to {maximum}; got: {value!r}"
        )
    return str(value)


def _concurrency(request: CommandRequest) -> str:
    """Render the asked-for ceiling; declared in :data:`MODES`, never pinned here."""
    return _bounded("concurrency", request.config.get("concurrency", CONCURRENCY.value), U16_MAX)


def _parallel_depth(request: CommandRequest) -> str:
    """Render the prefix-discovery depth when a plan makes it fixture-specific."""
    return _bounded("parallel_depth", request.config.get("parallel_depth", 2), U16_MAX)


def _retry_flags(request: CommandRequest) -> tuple[str, ...]:
    value = request.config.get("aws_max_attempts")
    if value is None:
        return ()
    return "--aws-max-attempts", _bounded("aws_max_attempts", value, U32_MAX)


def _build_tail(request: CommandRequest) -> tuple[str, ...]:
    if request.endpoint_url and request.mode in {"all-versions", "bucket-list"}:
        raise CommandAdapterError(
            f"{TOOL} mode {request.mode!r} cannot run against the replay endpoint because "
            "it does not issue ListObjectsV2"
        )
    target = f"s3://{request.bucket}/{request.prefix}"
    obs = ("-vv", "--disable-color-tracing")
    # Validated in every mode, so an out-of-range value is refused even where a
    # sequential mode would not render it.
    concurrency, depth = _concurrency(request), _parallel_depth(request)
    parallel = (
        ()
        if request.mode in SEQUENTIAL_MODES
        else (
            "--max-parallel-listings",
            concurrency,
            "--max-parallel-listing-max-depth",
            depth,
        )
    )
    stratum = () if request.signed else ("--target-no-sign-request",)
    # Inherited study setup, carried unchanged across the v1.11.0 retarget: a
    # 15 s connect timeout in place of the AWS SDK's 3.1 s default, which this
    # capsule has used since the harness rework. No committed run record says
    # why it was chosen, so no cause is claimed. Under the comparable-setup rule
    # it must be disclosed wherever s7cmd results appear (docs/running.md says
    # so); that is an obligation, not a statement that every page does. Fixed
    # rather than plan-tunable; every mode gets it.
    resilient = ("--connect-timeout-milliseconds", "15000")
    retry = _retry_flags(request)
    endpoint = (
        ("--target-endpoint-url", request.endpoint_url, "--target-force-path-style")
        if request.endpoint_url
        else ()
    )
    anonymous = (*stratum, "--target-region", request.region, *endpoint, *resilient, *retry)
    tsv = ("--tsv", "--show-storage-class", "--show-etag")
    commands = {
        "recursive-tsv": ("ls", "-r", *obs, *tsv, *parallel, *anonymous, target),
        "recursive-tsv-nosort": (
            "ls",
            "-r",
            *obs,
            "--no-sort",
            *tsv,
            *parallel,
            *anonymous,
            target,
        ),
        "recursive-aligned": ("ls", "-r", *obs, *parallel, *anonymous, target),
        "recursive-json": ("ls", "-r", *obs, "--json", *parallel, *anonymous, target),
        "recursive-one": ("ls", "-r", *obs, "-1", *parallel, *anonymous, target),
        "recursive-one-nosort": (
            "ls",
            "-r",
            *obs,
            "--no-sort",
            "-1",
            *parallel,
            *anonymous,
            target,
        ),
        "all-versions": ("ls", "-r", *obs, "--all-versions", *tsv, *parallel, *anonymous, target),
        "max-depth": (
            "ls",
            "-r",
            *obs,
            "--max-depth",
            "1",
            *tsv,
            *parallel,
            *anonymous,
            target,
        ),
        "shallow-tsv": ("ls", *obs, *tsv, *anonymous, target),
        "bucket-list": ("ls", *obs, *anonymous),
    }
    try:
        return commands[request.mode]
    except KeyError:
        raise CommandAdapterError(f"unknown mode: {request.mode}") from None


def build_command(request: CommandRequest) -> tuple[str, ...]:
    return *S7CMD.argv, *_build_tail(request)


if __name__ == "__main__":
    raise SystemExit(command_adapter_main(build_command, prog="s7cmd command adapter"))
