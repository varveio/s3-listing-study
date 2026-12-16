"""Record the exact HTTP requests the obstore adapter's argv sends.

Usage (from the repository root, inside its uv environment):

    python capture_requests.py SUBJECT_IMAGE OUT_JSON

Starts a one-file HTTP server on 127.0.0.1 that answers every request with a
two-page ListObjectsV2 sequence (two objects, then one, the first page carrying
a continuation token) and records each request's method, target and header
names, plus whether an Authorization header was present. Then runs the
adapter's argv unsigned, signed (dummy credential), and with a prefix, in the
subject image, as observe_replay.py does. Header values are not recorded.

``prefix-spellings`` compiles the adapter's argv for prefixes shaped like options
or separators and runs each in the image, by the image's own interpreter, so
the query the stub received shows what prefix each spelling reached S3 as; a
spelling the adapter refuses records the refusal. ``launcher-refusals`` runs
the launcher directly with scope tokens the adapter never writes, and records
its exit code and that no request reached the stub.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar
from urllib.parse import parse_qs, urlsplit

from benchmark import adapters

ADAPTER = Path("tools/obstore/adapter")
PORT = 47193
BUCKET = "capture-bucket"
SUBJECT_ENV = {
    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME": "/home/s3study",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "AWS_EC2_METADATA_DISABLED": "true",
    "AWS_REGION": "us-east-1",
    "AWS_DEFAULT_REGION": "us-east-1",
}
NS = "http://s3.amazonaws.com/doc/2006-03-01/"


def page(keys: list[str], token: str | None) -> bytes:
    contents = "".join(
        f"<Contents><Key>{key}</Key><LastModified>2026-01-01T00:00:00.000Z</LastModified>"
        f'<ETag>"0123456789abcdef0123456789abcdef"</ETag><Size>1</Size>'
        "<StorageClass>STANDARD</StorageClass></Contents>"
        for key in keys
    )
    truncated = "true" if token else "false"
    next_token = f"<NextContinuationToken>{token}</NextContinuationToken>" if token else ""
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><ListBucketResult xmlns="{NS}">'
        f"<Name>{BUCKET}</Name><KeyCount>{len(keys)}</KeyCount><MaxKeys>1000</MaxKeys>"
        f"<IsTruncated>{truncated}</IsTruncated>{contents}{next_token}</ListBucketResult>"
    ).encode()


class Handler(BaseHTTPRequestHandler):
    seen: ClassVar[list[dict[str, object]]] = []

    def do_GET(self) -> None:
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        Handler.seen.append(
            {
                "method": "GET",
                "target": self.path,
                "query": dict(sorted(query.items())),
                "header_names": sorted(name.lower() for name in self.headers),
                "authorization_present": "Authorization" in self.headers,
            }
        )
        prefix = query.get("prefix", [""])[0]
        if "continuation-token" in query:
            body = page([f"{prefix}c"], None)
        else:
            body = page([f"{prefix}a", f"{prefix}b"], "token-1")
        self.send_response(200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> None:
        Handler.seen.append({"method": "HEAD", "target": self.path})
        self.send_response(405)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


PREFIX_SPELLINGS = ("", "--/", "--", "-/", "=/", "-a/", "--help/", "--prefix=x/", "-1/")
LAUNCHER = ("/opt/obstore-venv/bin/python", "-I", "/opt/obstore/obstore_list.py")
REFUSED_SCOPES = {
    "no-scope-token": (),
    "prefix-without-final-slash": ("--prefix=--",),
    "empty-prefix": ("--prefix=",),
    "prefix-of-only-a-slash": ("--prefix=/",),
    "two-scope-tokens": ("--whole-bucket", "--prefix=a/"),
    # Remainders object_store's path parser would change, listing something else.
    "double-slash-only": ("--prefix=//",),
    "further-trailing-slash": ("--prefix=a//",),
    "leading-slash": ("--prefix=/a/",),
    "leading-and-further-trailing-slash": ("--prefix=/a//",),
    "empty-interior-segment": ("--prefix=a//b/",),
    "dot-segment": ("--prefix=a/./",),
    "dotdot-segment": ("--prefix=a/../",),
    "control-0x01": ("--prefix=a\x01/",),
    "control-0x7f": ("--prefix=a\x7f/",),
}


def docker_run(
    image: str, env: dict[str, str], argv: tuple[str, ...]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "host",
            "--user",
            "10001:10001",
            *(arg for key, value in sorted(env.items()) for arg in ("-e", f"{key}={value}")),
            image,
            *argv,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def prefix_spellings(image: str) -> dict[str, object]:
    record: dict[str, object] = {}
    for prefix in PREFIX_SPELLINGS:
        try:
            record[prefix] = run(image, "prefix", prefix=prefix)
        except adapters.AdapterError as exc:
            record[prefix] = {"adapter_refused": str(exc)}
    return record


def launcher_refusals(image: str) -> dict[str, object]:
    record: dict[str, object] = {}
    base = (
        *LAUNCHER, "--mode", "stream", "--bucket", BUCKET, "--region", "us-east-1",
        "--endpoint", f"http://127.0.0.1:{PORT}", "--unsigned", "--chunk-size", "50",
    )  # fmt: skip
    for name, scope in REFUSED_SCOPES.items():
        Handler.seen = []
        done = docker_run(image, SUBJECT_ENV, (*base, *scope))
        record[name] = {
            "argv": [*base, *scope],
            "exit_code": done.returncode,
            "stderr": done.stderr,
            "requests": list(Handler.seen),
        }
    return record


def run(image: str, name: str, **request: object) -> dict[str, object]:
    Handler.seen = []
    argv, capsule_env = adapters.compile_command(
        ADAPTER,
        "obstore",
        mode="stream-jsonl",
        bucket=BUCKET,
        region="us-east-1",
        endpoint_url=f"http://127.0.0.1:{PORT}",
        **request,  # type: ignore[arg-type]
    )
    env = {**SUBJECT_ENV, **capsule_env}
    if request.get("signed"):
        env |= {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}
    done = docker_run(image, env, argv)
    return {
        "argv": list(argv),
        "exit_code": done.returncode,
        "stdout_lines": done.stdout.splitlines(),
        "stderr": done.stderr,
        "requests": list(Handler.seen),
    }


def main(image: str, out: str) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        record = {
            "unsigned": run(image, "unsigned"),
            "signed-dummy-credential": run(image, "signed", signed=True),
            "unsigned-prefix": run(image, "prefix", prefix="dir/sub/"),
            "prefix-spellings": prefix_spellings(image),
            "launcher-refusals": launcher_refusals(image),
        }
    finally:
        server.shutdown()
    Path(out).write_text(json.dumps(record, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:3]))
