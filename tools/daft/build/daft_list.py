"""List one S3 bucket or prefix with Daft's public metadata API and write JSON Lines.

The study's launcher for Daft 0.7.26. Daft is a library, not a command-line
tool, so this file is the subject's command line: it calls the released public
API ``daft.from_glob_path`` on the native runner, drains the DataFrame with
``iter_rows`` and writes one JSON object per row, ``{"path": ..., "size": ...}``,
exactly as Daft emitted them. It does not filter, deduplicate, sort or rewrite
rows; the study's normaliser turns them into contract rows afterwards.

Usage (the adapter spells every string value ``--name=value``, so a value that
starts with ``-`` is never read as an option)::

    python -I daft_list.py --bucket=B --region=R --prefix=P --output=FILE \
        --max-connections N [--endpoint-url=URL] [--signed]

Unsigned is the default: ``S3Config(anonymous=True)``, no credential read. With
``--signed`` the key, secret and optional session token are read from
``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` and ``AWS_SESSION_TOKEN`` and
passed explicitly; the first two are required. Neither path leaves the choice to
the SDK's default credential chain.

Exit status: 0 when the DataFrame was drained and every row was written; 2 for
a usage error or a refused prefix; 3 when the runner is not native, the
telemetry opt-out or warning-level logging is not in force, or a row names a
path outside the requested bucket and prefix; 4 when Daft drained without error
but reported a listing not found (a missing bucket, or a prefix holding no keys
whose exact-key HEAD also found nothing: the two look the same here); 1 for any
exception. After any nonzero exit the output file may be absent (a failure
before it was opened), empty, or partial (a failure while listing, writing or
flushing); it is never a complete listing. Diagnostics go to stderr as single
lines starting ``daft_list:``, beside Daft's own log messages.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time

GLOB_SYNTAX = frozenset("*?[]{}\\")
"""Characters that are glob syntax in a ``from_glob_path`` pattern (Daft's
``GLOB_SPECIAL_CHARACTERS`` plus the backslash escape). A prefix holding one is
refused rather than escaped: escaping has not been qualified."""

MAX_CONNECTIONS_LIMIT = 2**32 - 1
"""``S3Config(max_connections=...)`` is a Rust ``u32``
(``src/common/io-config/src/python.rs:578`` @aad22b9)."""

TELEMETRY_OPT_OUT = {
    "DO_NOT_TRACK": "1",
    "SCARF_NO_ANALYTICS": "true",
    "DAFT_ANALYTICS_ENABLED": "0",
}
"""Set before ``import daft``: Daft's import and every query otherwise start a
best-effort telemetry request (``daft/scarf_telemetry.py`` @aad22b9). The
adapter declares the same values as functional environment; setting them here
too means a hand-run of this launcher cannot phone home either."""


def _log(event: str, **fields: object) -> None:
    print("daft_list: " + json.dumps({"event": event, **fields}, sort_keys=True), file=sys.stderr)


LOG_LEVELS_WITH_WARNINGS = ("WARN", "INFO", "DEBUG", "TRACE")
"""Rust ``log`` maximum levels at which Daft's not-found warnings are emitted.

``DAFT_LOG`` takes precedence over the Python logger's level
(``src/lib.rs:68-101`` @aad22b9), so an inherited ``DAFT_LOG=error`` would hide
the warning the launcher fails on. The launcher sets ``DAFT_LOG=warn`` before
importing Daft and checks ``get_max_log_level()`` afterwards."""


class _EqualsHelpFormatter(argparse.HelpFormatter):
    """List each option with a value as ``--name=VALUE``, the only accepted spelling."""

    def _format_action_invocation(self, action: argparse.Action) -> str:
        if not action.option_strings or action.nargs == 0:
            return super()._format_action_invocation(action)
        metavar = self._format_args(action, self._get_default_metavar_for_optional(action))
        return ", ".join(f"{option}={metavar}" for option in action.option_strings)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daft_list",
        allow_abbrev=False,
        formatter_class=_EqualsHelpFormatter,
        usage=(
            "%(prog)s --bucket=BUCKET --region=REGION --prefix=PREFIX --output=OUTPUT\n"
            "       --max-connections=N [--endpoint-url=URL] [--signed]"
        ),
        epilog=(
            "Every string option must be spelled --name=VALUE, exactly once; a bare "
            "--name VALUE is refused."
        ),
    )
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-connections", type=int, required=True)
    parser.add_argument("--endpoint-url", default="")
    parser.add_argument("--signed", action="store_true")
    return parser


STRING_OPTIONS = ("bucket", "region", "prefix", "output", "endpoint_url")
BARE_STRING_FLAGS = frozenset("--" + name.replace("_", "-") for name in STRING_OPTIONS)


def bare_flag_refusal(argv: list[str]) -> str | None:
    """Refuse a string option spelled as a bare flag, before argparse sees it.

    A bare ``--prefix p/`` beside a ``--prefix=`` would let argparse keep the
    last one while the exact-once check below counted only the ``=`` spelling.
    """
    bare = [token for token in argv if token in BARE_STRING_FLAGS]
    if bare:
        return f"string options must be spelled --name=VALUE; got bare {bare!r}"
    return None


def _spelling_refusal(argv: list[str], args: argparse.Namespace) -> str | None:
    """Refuse unless every string value is exactly the text after ``--name=``.

    argparse's handling of values that look like options, or of ``--``, differs
    between Python versions; this launcher never trusts it with a value. Each
    string option given must appear exactly once, as one ``--name=VALUE``
    token, and the parsed value must equal that token's text, so a prefix such
    as ``--/`` can never be read as something else, and never as no prefix.
    """
    for name in STRING_OPTIONS:
        flag = "--" + name.replace("_", "-") + "="
        raw = [token[len(flag) :] for token in argv if token.startswith(flag)]
        value = getattr(args, name)
        given = name != "endpoint_url" or value != ""
        if given and raw != [value]:
            return (
                f"{flag[:-1]} must be given exactly once as {flag}VALUE and parse to that "
                f"VALUE; got tokens {raw!r}, parsed {value!r}"
            )
        if not given and raw:
            return f"{flag[:-1]} was given as {raw!r} but parsed as empty"
    return None


def prefix_refusal(prefix: str) -> str | None:
    """Why a prefix cannot be listed literally as ``s3://b/<prefix>**``, or None.

    The adapter applies the same rule (``tools/daft/adapter/command.py``); a test
    holds the two to the same verdicts. Daft splits the pattern on ``/`` and
    discards empty fragments (``src/daft-io/src/object_store_glob.rs:189-205``
    @aad22b9), so a leading or repeated ``/`` would list a different prefix.
    """
    if prefix and not prefix.endswith("/"):
        return (
            f"prefix must be empty or end with '/': {prefix!r} "
            "(a pattern 'p**' is not a recursive listing of 'p')"
        )
    if prefix.startswith("/") or "//" in prefix:
        return (
            f"prefix starts with '/' or holds '//', which Daft's glob drops as empty "
            f"fragments, listing another prefix: {prefix!r}"
        )
    if set(prefix) & GLOB_SYNTAX:
        return f"prefix holds glob syntax, which this launcher does not escape: {prefix!r}"
    return None


def _refusal(args: argparse.Namespace) -> str | None:
    if not args.bucket or "/" in args.bucket or set(args.bucket) & GLOB_SYNTAX:
        return f"bucket must be a bare bucket name: {args.bucket!r}"
    refused = prefix_refusal(args.prefix)
    if refused is not None:
        return refused
    if not 1 <= args.max_connections <= MAX_CONNECTIONS_LIMIT:
        return (
            f"--max-connections must be between 1 and {MAX_CONNECTIONS_LIMIT} "
            f"(Daft holds it as a u32): {args.max_connections}"
        )
    return None


class NotFoundRecorder(logging.Handler):
    """Counts the not-found listings Daft's glob scan reports, and echoes every record.

    The scan logs a ``NotFound`` from a listing as the warning ``File not found:
    <path>`` and drops it (``src/daft-local-execution/src/sources/glob_scan.rs:105-107``
    @aad22b9); a modeled ``NoSuchBucket`` arrives as ``NotFound``
    (``src/daft-io/src/s3_like.rs:361-366``). Rust's ``log`` records reach Python
    logging through ``pyo3_log`` (``src/lib.rs:44-51``), under the crate's module
    path, so a handler on the root logger sees them. Installing it replaces
    Python's last-resort stderr output, so it writes each record's message to
    stderr itself.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.not_found: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if record.name.startswith("daft_local_execution") and message.startswith(
            "File not found: "
        ):
            self.not_found.append(message.removeprefix("File not found: "))
        print(message, file=sys.stderr)


def in_scope(path: object, bucket: str, prefix: str) -> bool:
    """Whether a row Daft emitted names a key in the requested bucket and prefix.

    The comparison is on the literal ``s3://<bucket>/<prefix>`` string, never
    through a URL parser, and the key after ``s3://<bucket>/`` must not be
    empty. Only the launcher can make this check: the normaliser is never
    handed the bucket.
    """
    root = f"s3://{bucket}/"
    return isinstance(path, str) and path.startswith(root + prefix) and len(path) > len(root)


def _credentials(signed: bool) -> dict[str, str]:
    if not signed:
        return {}
    key_id = os.environ.get("AWS_ACCESS_KEY_ID", "")
    secret = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
    if not key_id or not secret:
        raise SystemExit(
            "daft_list: --signed needs AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY in the "
            "environment"
        )
    found = {"key_id": key_id, "access_key": secret}
    token = os.environ.get("AWS_SESSION_TOKEN", "")
    if token:
        found["session_token"] = token
    return found


def main(argv: list[str] | None = None) -> int:
    tokens = list(sys.argv[1:] if argv is None else argv)
    refused = bare_flag_refusal(tokens)
    if refused is not None:
        print(f"daft_list: {refused}", file=sys.stderr)
        return 2
    args = _parser().parse_args(tokens)
    refused = _spelling_refusal(tokens, args) or _refusal(args)
    if refused is not None:
        print(f"daft_list: {refused}", file=sys.stderr)
        return 2
    credentials = _credentials(args.signed)
    os.environ.update(TELEMETRY_OPT_OUT)
    os.environ["DAFT_LOG"] = "warn"
    recorder = NotFoundRecorder()
    logging.getLogger().addHandler(recorder)
    logging.getLogger().setLevel(logging.WARNING)
    try:
        return _list(args, credentials, recorder)
    except Exception as exc:  # whatever fails outside the listing also fails the run
        print(f"daft_list: failed before or after listing: {exc!r}", file=sys.stderr)
        return 1


def _list(args: argparse.Namespace, credentials: dict[str, str], recorder: NotFoundRecorder) -> int:
    started = time.monotonic()
    import daft
    from daft import scarf_telemetry
    from daft.daft import get_max_log_level
    from daft.io import IOConfig, S3Config
    from daft.runners import get_or_infer_runner_type

    # Before anything creates a runner: once created it is locked for the process.
    runner = daft.set_runner_native()
    runner_type = get_or_infer_runner_type()
    if runner_type != "native" or type(runner).__name__ != "NativeRunner":
        print(
            f"daft_list: runner is {runner_type!r} ({type(runner).__name__}), not native",
            file=sys.stderr,
        )
        return 3
    if not scarf_telemetry.opted_out():
        print("daft_list: Daft does not report the telemetry opt-out in force", file=sys.stderr)
        return 3
    daft.refresh_logger()
    log_level = get_max_log_level()
    if log_level not in LOG_LEVELS_WITH_WARNINGS:
        print(
            f"daft_list: Daft's log level is {log_level!r}; its not-found warnings would be hidden",
            file=sys.stderr,
        )
        return 3

    s3 = S3Config(
        region_name=args.region,
        endpoint_url=args.endpoint_url or None,
        anonymous=not args.signed,
        max_connections=args.max_connections,
        **credentials,
    )
    root = f"s3://{args.bucket}/"
    scope = root + args.prefix
    pattern = scope + "**"
    _log(
        "start",
        daft_version=daft.get_version(),
        build_type=daft.get_build_type(),
        runner=runner_type,
        log_level=log_level,
        pattern=pattern,
        visible_cpus=len(os.sched_getaffinity(0)),
        s3={
            "region_name": s3.region_name,
            "endpoint_url": s3.endpoint_url,
            "anonymous": s3.anonymous,
            "max_connections_per_io_thread": s3.max_connections,
            "retry_mode": s3.retry_mode,
            "num_tries": s3.num_tries,
            "retry_initial_backoff_ms": s3.retry_initial_backoff_ms,
            "connect_timeout_ms": s3.connect_timeout_ms,
            "read_timeout_ms": s3.read_timeout_ms,
        },
        import_seconds=round(time.monotonic() - started, 3),
    )

    rows = 0
    with open(args.output, "w", encoding="utf-8", newline="\n") as sink:
        try:
            frame = daft.from_glob_path(pattern, io_config=IOConfig(s3=s3))
            for row in frame.iter_rows():
                path = row["path"]
                if not in_scope(path, args.bucket, args.prefix):
                    print(f"daft_list: row outside {scope!r}: {path!r}", file=sys.stderr)
                    return 3
                sink.write(json.dumps({"path": path, "size": row["size"]}) + "\n")
                rows += 1
        except Exception as exc:  # any listing failure fails the run, never a short file
            print(f"daft_list: listing failed after {rows} rows: {exc!r}", file=sys.stderr)
            return 1
    _log(
        "done",
        rows=rows,
        not_found=len(recorder.not_found),
        seconds=round(time.monotonic() - started, 3),
    )
    if recorder.not_found:
        # Daft dropped these listings instead of failing. On a static bucket every
        # directory the walk visits came from a common prefix, so a whole-bucket
        # listing that happened meets none; the bucket root of a missing bucket
        # is one. A prefix holding no keys whose exact-key HEAD finds nothing is
        # reported the same way, and this launcher cannot tell it from a missing
        # bucket, so it fails too.
        print(
            f"daft_list: Daft reported {len(recorder.not_found)} listing(s) not found "
            f"(first: {recorder.not_found[0]!r}); the listing is not a complete result",
            file=sys.stderr,
        )
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
