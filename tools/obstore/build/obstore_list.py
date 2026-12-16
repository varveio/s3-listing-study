"""List one S3 bucket or prefix with obstore 0.12.1 and print one JSON object per row.

Study-authored launcher for a library subject: obstore has no command line, so
this file is the subject's entry point inside the toolbox and runs inside the
timed boundary. It is reviewed like adapter code and disclosed wherever an
obstore result appears. ``tools/obstore/adapter/command.py`` compiles its argv;
nothing else calls it.

What it does, and nothing more:

1. builds an unprefixed ``S3Store`` for the bucket, path-style, with the
   region, the signing choice and (for replay) the endpoint taken from argv;
2. calls ``obstore.list(store, prefix, chunk_size=N)`` and iterates it
   synchronously, over exactly the scope argv names (below);
3. writes each row to stdout as it arrives, one JSON object per line: ``path``,
   ``size``, ``e_tag`` (null stays null) and ``last_modified`` in ISO 8601 with
   its UTC offset, ASCII-escaped.

The scope is one token, and it is required: ``--whole-bucket``, or
``--prefix=P`` where ``P`` is the literal S3 prefix, ending in ``/``. That
token is read here, by hand, before argparse sees the rest: whatever follows
``--prefix=`` is the prefix, character for character, so a prefix shaped like
an option or a separator (``--/``, ``-a/``, ``--help/``) is never
reinterpreted. One final ``/`` is removed (obstore lists by path segment and
appends it again); a prefix with no final ``/``, or whose remainder
``object_store``'s path parser would change (a leading or further trailing
``/``, an empty, ``.`` or ``..`` segment, a control character), is refused,
since it would list something other than what was asked. No scope token, or
more than one, is refused too: the launcher never falls back to listing the
whole bucket.

The launcher stops at the first exception, whatever its class, with a non-zero
exit and the message on stderr; it never iterates again. (For an error from
the listing itself, such as a key that does not parse, obstore's stream would
look exhausted if iterated again; that is established for those errors only.)

Retry, timeout and client settings stay at obstore's defaults. The launcher
reads no environment of its own; ``S3Store`` itself starts from the ``AWS_*``
variables (``AmazonS3Builder::from_env``), and the explicit arguments here
override them. A signed run takes its credential from those variables.

Exit codes: 0 when the stream ended; 1 when obstore raised (the listing is
incomplete); 2 for a usage error; 3 when the installed library is not the
pinned subject.
"""

from __future__ import annotations

import argparse
import json
import sys

EXPECTED_OBSTORE = "0.12.1"
EXPECTED_OBJECT_STORE = "0.14.2"

EXIT_LISTING_FAILED = 1
EXIT_USAGE = 2
EXIT_WRONG_SUBJECT = 3

PREFIX_TOKEN = "--prefix="
WHOLE_BUCKET_TOKEN = "--whole-bucket"


class ScopeError(ValueError):
    """The argv does not name exactly one valid listing scope."""


def split_scope(argv: list[str]) -> tuple[list[str], list[str]]:
    """Separate the scope tokens from the rest of argv, by hand rather than by
    argparse, whose handling of values that look like options or ``--`` differs
    between Python versions."""
    scopes = [arg for arg in argv if arg.startswith(PREFIX_TOKEN) or arg == WHOLE_BUCKET_TOKEN]
    return scopes, [arg for arg in argv if arg not in scopes]


def path_parse_unchanged(value: str) -> bool:
    """Whether object_store's ``Path::parse`` returns ``value`` byte-identical.

    ``Path::parse`` strips one leading and one trailing ``/`` and refuses an empty
    segment, a ``.`` or ``..`` segment, or a segment holding an ASCII control
    character (``src/path/mod.rs:178-202``, ``src/path/parts.rs:54-75`` @279572e),
    and the list client drops an empty parsed prefix (``src/client/list.rs:70-72``),
    so any other value would be listed as something other than what was asked.
    The adapter applies the same predicate (``_path_parse_unchanged`` in
    ``tools/obstore/adapter/command.py``); a test holds the two equal.
    """
    if not value or value.startswith("/") or value.endswith("/"):
        return False
    for segment in value.split("/"):
        if segment in ("", ".", ".."):
            return False
        if any(ord(char) < 0x20 or ord(char) == 0x7F for char in segment):
            return False
    return True


def scope_prefix(scopes: list[str]) -> str | None:
    """The obstore prefix the one scope token names, or None for the whole bucket."""
    if len(scopes) != 1:
        raise ScopeError(
            f"exactly one of {WHOLE_BUCKET_TOKEN} or {PREFIX_TOKEN}PREFIX/ is required; "
            f"got {len(scopes)}"
        )
    if scopes[0] == WHOLE_BUCKET_TOKEN:
        return None
    literal = scopes[0][len(PREFIX_TOKEN) :]
    stripped = literal.removesuffix("/")
    if stripped == literal or not path_parse_unchanged(stripped):
        raise ScopeError(
            "a prefix must end in '/' and, without exactly that one '/', be a path "
            "object_store parses unchanged (no leading or further trailing '/', no empty, "
            f"'.' or '..' segment, no control character); got {literal!r}"
        )
    return stripped


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    raw = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="obstore_list",
        allow_abbrev=False,
        epilog=(
            f"scope, exactly one, read before the options above: {WHOLE_BUCKET_TOKEN}, or "
            f"{PREFIX_TOKEN}PREFIX/ with the literal S3 prefix ending in '/'"
        ),
    )
    parser.add_argument("--mode", required=True, choices=("stream",))
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--endpoint", default="")
    signing = parser.add_mutually_exclusive_group(required=True)
    signing.add_argument("--unsigned", action="store_true")
    signing.add_argument("--signed", action="store_true")
    parser.add_argument("--chunk-size", type=int, required=True)
    scopes, rest = split_scope(raw)
    args = parser.parse_args(rest)
    try:
        args.prefix = scope_prefix(scopes)
    except ScopeError as exc:
        parser.error(str(exc))
    if args.chunk_size < 1:
        parser.error("--chunk-size must be a positive integer")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    import obstore
    from obstore import _obstore
    from obstore.store import S3Store

    versions = (obstore.__version__, _obstore._object_store_version)
    if versions != (EXPECTED_OBSTORE, EXPECTED_OBJECT_STORE):
        print(
            f"obstore_list: expected obstore {EXPECTED_OBSTORE} over object_store "
            f"{EXPECTED_OBJECT_STORE}, found {versions[0]} over {versions[1]}",
            file=sys.stderr,
        )
        return EXIT_WRONG_SUBJECT

    options: dict[str, object] = {
        "region": args.region,
        "skip_signature": args.unsigned,
        "virtual_hosted_style_request": False,
    }
    client_options: dict[str, object] | None = None
    if args.endpoint:
        options["endpoint"] = args.endpoint
        if args.endpoint.startswith("http://"):
            client_options = {"allow_http": True}

    out = sys.stdout
    rows = 0
    try:
        store = S3Store(args.bucket, client_options=client_options, **options)
        stream = obstore.list(store, args.prefix, chunk_size=args.chunk_size)
        for chunk in stream:
            out.write(
                "".join(
                    json.dumps(
                        {
                            "path": row["path"],
                            "size": row["size"],
                            "e_tag": row["e_tag"],
                            "last_modified": row["last_modified"].isoformat(),
                        },
                        ensure_ascii=True,
                    )
                    + "\n"
                    for row in chunk
                )
            )
            rows += len(chunk)
        out.flush()
    except Exception as exc:  # every failure is a failed listing, whatever its class
        print(
            f"obstore_list: listing failed after {rows} rows written: "
            f"{type(exc).__module__}.{type(exc).__qualname__}: {exc}",
            file=sys.stderr,
        )
        return EXIT_LISTING_FAILED
    print(f"obstore_list: stream ended after {rows} rows", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
