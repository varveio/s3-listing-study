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
   synchronously;
3. writes each row to stdout as it arrives, one JSON object per line: ``path``,
   ``size``, ``e_tag`` (null stays null) and ``last_modified`` in ISO 8601 with
   its UTC offset, ASCII-escaped.

Any exception ends the run with a non-zero exit and its message on stderr. The
loop never catches an exception and keeps iterating: obstore's list stream is
fused and its pagination state is done after an error, so a further ``next``
would look like a clean end of the listing.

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
EXIT_WRONG_SUBJECT = 3


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="obstore_list", allow_abbrev=False)
    parser.add_argument("--mode", required=True, choices=("stream",))
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--prefix", default="", help="already in obstore's path form")
    parser.add_argument("--endpoint", default="")
    signing = parser.add_mutually_exclusive_group(required=True)
    signing.add_argument("--unsigned", action="store_true")
    signing.add_argument("--signed", action="store_true")
    parser.add_argument("--chunk-size", type=int, required=True)
    args = parser.parse_args(argv)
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
        stream = obstore.list(store, args.prefix or None, chunk_size=args.chunk_size)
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
