#!/usr/bin/env python3
"""Compile Swath v0.6.0 listing parameters into exact in-image argv."""

from benchmark.runtime.command_adapter import (
    Ceiling,
    CommandAdapterError,
    CommandRequest,
    Executable,
    Mode,
    command_adapter_main,
)

TOOL = "swath"
SWATH = Executable("swath", ("/opt/swath/swath",))
EXECUTABLES = (SWATH,)
SUPPORTS_UNSIGNED = True
"""`--anonymous` sends no credentials. The signed path drops the flag and leaves
credentials to the AWS SDK chain; no committed run has exercised it."""

CONCURRENCY = Ceiling(64, "source@4428c7ce")
"""Swath's own width when unsilenced: `-j, --workers N`, whose `--help` says
"normally 64; source-specific defaults may differ". For S3 the default is
`inventory.DefaultWorkers = 64` (`internal/inventory/inventory.go:417` @4428c7ce):
the S3 registry factory states no `Workers` of its own, so `defaultWorkers`
falls back to it (`internal/inventory/inventory.go:504-508`,
`internal/cli/s3.go:29-35`).

A ceiling, not a default, because the achieved width may be lower and is
data-dependent: with the default adaptive limiter each application attempt
of the listing client takes a permit under a limit that never exceeds the
worker count, and only classified throttle answers can lower it (claims
`limiter-bounds-attempts`, `limiter-cuts-only-on-throttle`); and the drainer
can list up to one range more than the workers do (claim
`workers-default-64`). What a campaign asks
for is plan content; what was achieved is a fact about the run (`diagnostics`
in the run report) and never `config`.
"""

ALL_FIELDS = ("key", "size", "etag", "mtime", "storage_class")
"""Every mode here carries the S3 current-object row schema
(`swath/s3-objects/v1`): key, size, last_modified, etag, storage_class, then
owner and checksum columns the contract does not use."""

AXES = {"concurrency": CONCURRENCY}
"""Every mode is one listing engine with a different sink, so every mode takes
`--workers`. Swath is a Go program with no heap ceiling to render, so it
declares no `heap_percent`."""

LISTING = "listing"
"""The logical name every mode here publishes its listing under."""

DATASET_NAME = "listing"
"""The dataset directory under the sink. No extension, so `-o` writes a
directory dataset (a name ending `.parquet` is refused unless it ends `/`)."""

TSV_ZST_NAME = "listing.tsv.zst"
"""`-o NAME.tsv.zst`: the file name selects TSV and Zstandard compression."""

RUN_REPORT_NAME = "swath-report.json"
"""`--report FILE`, in every mode: a text run without it leaves no record of
whether it completed, and exit 0 alone does not say so (when a stream's error is
detected as a broken pipe, the run is `stopped` and exits 0 if the report write
succeeds; claim `stdout-close-exit-0`). Written beside the product at the sink
root and never inside the dataset: what the dataset directory holds stays exactly what Swath
published there. Registered in `benchmark.measure.RUN_REPORT_NAMES` so every
attempt keeps it, retained products or not."""

MODES = {
    # Sorted TSV on stdout, header row first; the worker lands fd 1 in the file.
    "list-tsv": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=AXES,
        artifacts={LISTING: "listing.tsv"},
        product_artifact=LISTING,
    ),
    # The same TSV, compressed by Swath itself into one file it names. Already
    # compressed, so the worker uploads it as written rather than gzipping it.
    "list-tsv-zst": Mode(
        product="text",
        fields=ALL_FIELDS,
        axes=AXES,
        artifacts={LISTING: TSV_ZST_NAME},
        product_artifact=LISTING,
        product_channel="file",
        product_compress=False,
    ),
    # A sorted Parquet dataset: parts named by a manifest committed last.
    "list-dataset": Mode(
        product="parquet-sorted",
        fields=ALL_FIELDS,
        axes=AXES,
        artifacts={LISTING: DATASET_NAME},
        product_artifact=LISTING,
        product_channel="dataset",
    ),
}

# The knob inventory, as `swath list --help` (v0.6.0) prints it.
#
# Exposed: `concurrency` -> `-j/--workers`, and nothing else.
#
# Machine-derived defaults, NOT set by the study, so a result is read against
# the allocation it ran on (CPUs, cgroup memory limit, free disk):
#   `--sort-buffer` (reorder budget: 1/16 of the lowest of physical memory,
#   cgroup limit and GOMEMLIMIT, between 128 KiB and 1 GiB, 128 MiB if none is
#   detected; claim `sort-buffer-default`), `--encoders` (Parquet encoders:
#   the encoder memory allowance over each encoder's need, bounded by the
#   descriptor limit and GOMAXPROCS; a .zst file's compression jobs: the
#   allowance over a job's working set, capped at GOMAXPROCS, no descriptor
#   bound; a text file's rows are formatted by that many goroutines, a stream's
#   by one — `internal/inventory/inventory.go:542-557`, `:605-621`,
#   `:1078-1083` @4428c7ce),
#   `--spill-budget` (0 selects the automatic spill cap: a share of the spill
#   filesystem's free space less a reserve, none if free space cannot be
#   measured at the start, claim `spill-cap-default`; the local observation
#   recorded half, `disk_half`, with a 1 GiB reserve). The run
#   report's `invocation` and `diagnostics` record what each resolved to.
#
# Fixed defaults, NOT set by the study: `--part-size` (64 MiB),
# `--part-interval` (30s), `--part-max-rows` (0), `--request-timeout` (30s),
# `--stall-timeout` (10m; its stop maps to 75 when no higher-precedence error
# applies, claim `stall-watchdog`), `--spill-wait-timeout` (0, wait),
# `--max-duration` (0, none), `--request-rate` (0, no cap), the adaptive
# concurrency limit (on; `--no-adaptive-limit` turns it off), `--s3-listing`
# (auto: key ranges), `--s3-compat` (auto).
#
# Any of these, once a plan sets it, is tuning: it is disclosed wherever the
# result appears and matched by equivalent exploration on the other subjects.
#
# Not exercised by any mode here: `swath resume`, `swath du`, `--seed-from`, a
# bucket `-o`, `--all-versions`, every filter flag, and `--format jsonl` (a key
# that is not valid UTF-8 reaches JSONL with U+FFFD substituted and, for S3, no
# exact companion member, so it is not offered as a key-exact listing:
# `internal/textout/sink.go:250-253` @4428c7ce).
#
# Exit codes reach the harness as ordinary non-zero exits (the contract has no
# per-capsule exit mapping): 1 fatal, 2 usage or refused, 3 incomplete, 74 disk
# full or spill wait, 75 stuck or unreachable, 124 `--max-duration`
# (`internal/command/supervise.go:30-44` @4428c7ce; claim `exit-codes`). Exit 0
# alone is not a complete listing: when a stdout run's error is detected as a
# broken pipe, the run is `stopped` and exits 0 if the report write succeeds
# (claim `stdout-close-exit-0`), which is why every mode writes the run
# report. Read from source, not observed here: the first SIGINT or SIGTERM, or
# SIGHUP unless it was ignored at start, cancels the run gracefully; if it has
# not finished 15 s later a forced exit begins with a further 5 s backstop; and
# on Unix exit codes 130, 143 and 129 re-raise their signal, with os.Exit after
# 1 s as a fallback (claim `signal-handling`). The worker's timeout path sends
# SIGTERM and allows `--term-grace` (5 s by default) before SIGKILL, shorter
# than that 15 s threshold; a timed-out run can therefore leave no report
# (inferred, not observed).


def _concurrency(request: CommandRequest) -> str:
    """Render the asked-for ceiling; declared in :data:`MODES`, never pinned here."""
    value = request.config.get("concurrency", CONCURRENCY.value)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise CommandAdapterError(f"{TOOL} concurrency must be a positive integer; got: {value!r}")
    return str(value)


def build_env(request: CommandRequest) -> dict[str, str]:
    """Point Swath's temporary directory at the sink, for every mode.

    Every writing `swath list` run goes through an ordering stage that can
    spill buffered rows (claim `all-outputs-through-order-stage`). A dataset
    spills under its own `.swath/spill` and a text file in a scratch directory
    beside itself, both in the sink; a stream (stdout) spills in a scratch
    directory under `os.TempDir()`, `$TMPDIR` on Unix (claim
    `spill-locations`). Setting `TMPDIR` to the sink puts all three on the
    filesystem the harness provisions for output, rather than leaving the
    stream's spill on the container's root filesystem (or on a tmpfs, where
    spilled rows would be held in memory outside the peak RSS; with a warning
    sink, Swath warns at the first successful spill).
    Upstream's comment says a killed attempt leaves its text scratch directory
    (`internal/inventory/inventory.go:1400-1408` @4428c7ce); here that is the
    sink, which the worker uploads only when the
    attempt retains its products (otherwise only the run report leaves the
    sink). A disclosed part of the invocation, not a tuning knob; note that
    `result.json` records the argv, not this environment.
    """
    return {"TMPDIR": _sink(request)}


def _sink(request: CommandRequest) -> str:
    if not request.sink_dir:
        raise CommandAdapterError(
            f"mode {request.mode!r} writes its run report into the sink and requires a sink "
            "directory"
        )
    return request.sink_dir.rstrip("/")


def _output(request: CommandRequest, sink: str) -> tuple[str, ...]:
    outputs = {
        "list-tsv": ("--format", "tsv", "-o", "-"),
        "list-tsv-zst": ("-o", f"{sink}/{TSV_ZST_NAME}"),
        "list-dataset": ("-o", f"{sink}/{DATASET_NAME}"),
    }
    try:
        return outputs[request.mode]
    except KeyError:
        raise CommandAdapterError(f"unknown mode: {request.mode}") from None


def build_command(request: CommandRequest) -> tuple[str, ...]:
    sink = _sink(request)
    uri = f"s3://{request.bucket}" + (f"/{request.prefix}" if request.prefix else "")
    return (
        *SWATH.argv,
        "list",
        uri,
        *_output(request, sink),
        "--s3-region",
        request.region,
        *(() if request.signed else ("--anonymous",)),
        "--workers",
        _concurrency(request),
        *(("--endpoint-url", request.endpoint_url) if request.endpoint_url else ()),
        "--report",
        f"{sink}/{RUN_REPORT_NAME}",
        "--no-progress",
        "--color",
        "never",
    )


if __name__ == "__main__":
    raise SystemExit(command_adapter_main(build_command, prog="swath command adapter"))
