"""Run awkward prefixes through the adapter and the built stage, and record what reached the wire.

Usage (from the repository root, inside its uv environment):

    python tools/daft/receipts/observations-v0.7.26/prefix-argv/observe_prefix_argv.py \
        IMAGE OUT_DIR

For each prefix, the adapter compiles argv (a prefix it refuses is recorded as
refused); the subject runs in IMAGE, the built toolbox stage with its own
CPython 3.11.2, against a stub S3 endpoint on the host. The stub records every
request's method, path and query and answers a listing with an empty
ListObjectsV2 page and anything else with 404. The record is the ``prefix``
query parameter of the first listing request the server received, which must
equal the prefix the adapter was given.
"""

from __future__ import annotations

import json
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import daftobs

from benchmark.adapters import AdapterError

PREFIXES = [
    "",
    "--/",
    "--",
    "-/",
    "-a/",
    "--help/",
    "--prefix=x/",
    "=/",
    "-1/",
    "--output=/x/",
    "/",
    "/a/",
    "a//b/",
]
# Launcher argv the adapter never compiles, run directly in the image: each must
# be refused (exit 2) before any request is sent.
RAW_PREFIX_TOKENS = {
    "raw-leading-slash": ["--prefix=/a/"],
    "raw-repeated-slash": ["--prefix=a//b/"],
    "raw-root-slash": ["--prefix=/"],
    "raw-bare-then-equals": ["--prefix", "p/", "--prefix="],
    "raw-equals-then-bare": ["--prefix=", "--prefix", "p/"],
    "raw-no-prefix": [],
}
LAUNCHER = ("/opt/daft-venv/bin/python", "-I", "/opt/daft/daft_list.py")
BUCKET = "stub-bucket"
EMPTY = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
    "<Name>{bucket}</Name><Prefix>{prefix}</Prefix><KeyCount>0</KeyCount>"
    "<MaxKeys>1000</MaxKeys><Delimiter>/</Delimiter><IsTruncated>false</IsTruncated>"
    "</ListBucketResult>"
)
REQUESTS: list[dict[str, object]] = []


class Stub(BaseHTTPRequestHandler):
    def _record(self) -> dict[str, list[str]]:
        parsed = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        REQUESTS.append({"method": self.command, "path": parsed.path, "query": query})
        return query

    def do_GET(self) -> None:
        query = self._record()
        if query.get("list-type") == ["2"]:
            prefix = query.get("prefix", [""])[0]
            body = EMPTY.format(bucket=BUCKET, prefix=prefix).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:
        self._record()
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


def main(image: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    endpoint = f"http://127.0.0.1:{server.server_address[1]}"
    summary: dict[str, object] = {"image": image, "bucket": BUCKET}
    for index, prefix in enumerate(PREFIXES):
        name = f"p{index:02d}"
        try:
            argv, env = daftobs.compile_case(BUCKET, prefix=prefix, endpoint=endpoint)
        except AdapterError as exc:
            summary[name] = {"prefix": prefix, "refused_by_adapter": str(exc)}
            continue
        REQUESTS.clear()
        facts = daftobs.run_case(
            name, image, out, argv, env, network=("--network", "host"), timeout_s=60
        )
        listings = [r for r in REQUESTS if r["method"] == "GET" and "list-type" in r["query"]]
        first = listings[0]["query"] if listings else {}
        facts.update(
            {
                "prefix": prefix,
                "requests": list(REQUESTS),
                "first_listing_prefix": first.get("prefix", [None])[0] if first else None,
                "first_listing_delimiter": first.get("delimiter", [None])[0] if first else None,
            }
        )
        facts["prefix_reached_the_wire_unchanged"] = facts["first_listing_prefix"] == prefix
        summary[name] = facts
        print(repr(prefix), facts["exit_code"], facts["prefix_reached_the_wire_unchanged"])
    _argv, env = daftobs.compile_case(BUCKET, prefix="", endpoint=endpoint)
    for name, tokens in RAW_PREFIX_TOKENS.items():
        REQUESTS.clear()
        argv = (
            *LAUNCHER,
            f"--bucket={BUCKET}",
            "--region=us-east-1",
            *tokens,
            "--output=/sink/listing.jsonl",
            "--max-connections",
            "8",
            f"--endpoint-url={endpoint}",
        )
        facts = daftobs.run_case(
            name, image, out, argv, env, network=("--network", "host"), timeout_s=60
        )
        facts.update({"prefix_tokens": tokens, "requests": list(REQUESTS)})
        summary[name] = facts
        print(name, facts["exit_code"], len(REQUESTS))
    server.shutdown()
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
