#!/opt/datachain-venv/bin/python -I
"""datachain-list: one DataChain 0.63.4 listing, run the way the study needs it.

DataChain is a Python library. Its CLI has no command that streams a listing
with sizes, ETags and times, so the study runs the library through this
launcher. It makes exactly one library call per mode and adds nothing to the
listing:

  list-storage-tsv       dc.list_storage(URI, versions=False, anon=..., client_config=...)
                         iterated, one line per row on stdout:
                         key<TAB>size<TAB>etag<TAB>last_modified
                         key: FileRow.path as UTF-8, with backslash, TAB, LF and CR
                         written as \\\\, \\t, \\n and \\r; last_modified: the
                         datetime's isoformat(). Nothing else reaches stdout.

  read-storage-snapshot  dc.read_storage(URI, update=True, versions=False,
                         anon=..., client_config=...).exec(): DataChain lists the
                         storage and saves the listing as a snapshot in its own
                         catalog under $DATACHAIN_DIR. Nothing reaches stdout; the
                         snapshot is the product, read back afterwards by the
                         study's normaliser.

Usage:
  datachain-list MODE URI --region REGION (--anonymous | --signed)
                 [--endpoint-url URL]

--anonymous passes anon=True (unsigned requests); --signed passes anon=False
(the AWS credential chain). client_config carries region_name and, with
--endpoint-url, that endpoint and path-style addressing. No retry setting is
passed.

The environment must name a fresh DATACHAIN_DIR (absent, or an empty
directory) and set DATACHAIN_NO_ANALYTICS; anything else is refused with exit 2
before DataChain is imported. Exit 0 means the library call returned and, for
the stream, every row was written and flushed. An exception from DataChain
propagates: the interpreter prints it and exits 1.
"""

import argparse
import os
import sys

MODES = ("list-storage-tsv", "read-storage-snapshot")
_ESCAPES = str.maketrans({"\\": "\\\\", "\t": "\\t", "\n": "\\n", "\r": "\\r"})


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="datachain-list", allow_abbrev=False)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("uri")
    parser.add_argument("--region", required=True)
    signing = parser.add_mutually_exclusive_group(required=True)
    signing.add_argument("--anonymous", action="store_true")
    signing.add_argument("--signed", action="store_true")
    parser.add_argument("--endpoint-url", default="")
    return parser.parse_args(argv)


def _refuse(message: str) -> None:
    print(f"datachain-list: {message}", file=sys.stderr)
    raise SystemExit(2)


def _check_environment() -> None:
    state = os.environ.get("DATACHAIN_DIR", "")
    if not state or not os.path.isabs(state):
        _refuse("DATACHAIN_DIR must name an absolute, per-attempt directory")
    if os.path.lexists(state) and (not os.path.isdir(state) or os.listdir(state)):
        _refuse(f"DATACHAIN_DIR {state} is not fresh: it must be absent or an empty directory")
    if not os.environ.get("DATACHAIN_NO_ANALYTICS"):
        _refuse("DATACHAIN_NO_ANALYTICS must be set")


def _client_config(args: argparse.Namespace) -> dict[str, object]:
    config: dict[str, object] = {"region_name": args.region}
    if args.endpoint_url:
        config["endpoint_url"] = args.endpoint_url
        config["config_kwargs"] = {"s3": {"addressing_style": "path"}}
    return config


def _write_rows(listing) -> None:
    out = sys.stdout.buffer
    for row in listing:
        key = row.path.translate(_ESCAPES)
        line = f"{key}\t{row.size}\t{row.etag}\t{row.last_modified.isoformat()}\n"
        out.write(line.encode("utf-8"))
    out.flush()


def main(argv: list[str] | None = None) -> int:
    args = _parse(sys.argv[1:] if argv is None else argv)
    _check_environment()

    import datachain as dc

    anon = bool(args.anonymous)
    config = _client_config(args)
    if args.mode == "list-storage-tsv":
        _write_rows(dc.list_storage(args.uri, versions=False, anon=anon, client_config=config))
    else:
        dc.read_storage(
            args.uri, update=True, versions=False, anon=anon, client_config=config
        ).exec()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
