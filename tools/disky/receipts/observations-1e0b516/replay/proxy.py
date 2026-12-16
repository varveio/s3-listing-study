"""A pass-through HTTP proxy that logs every request and can answer HEAD itself.

Usage: python proxy.py LISTEN_PORT UPSTREAM_PORT LOG_JSONL [HEAD_MODE [OBJECTS_JSONL]]

Listens on 127.0.0.1:LISTEN_PORT and forwards each request unchanged (method,
target, headers, body) to 127.0.0.1:UPSTREAM_PORT, returning the upstream's
status, headers and body unchanged. One JSON line per request goes to
LOG_JSONL: `{"method", "target", "status", "answered_by"}`. It exists because
the replay server's meters count answers by status class, not by method, and
this observation needs to know which requests were HEADs.

HEAD_MODE decides who answers a HEAD (every other method is always forwarded):

- `forward` (the default): the upstream server answers it.
- `400` or `404`: the proxy answers every HEAD with that status and an empty
  body, as a server that does not serve HeadObject might.
- `fixture`: the proxy answers from OBJECTS_JSONL (one
  `{"key", "size", "etag", "last_modified"}` object per line, `etag` quoted,
  `last_modified` an HTTP date): 200 with Content-Length, ETag and
  Last-Modified for a listed key, 404 for any other. This is what a server
  would need to answer for disky's adaptive mode; the replay server does not.

The proxy is an observation tool, not part of the study's instrument.
"""

import http.client
import json
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

listen_port, upstream_port, log_path = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
head_mode = sys.argv[4] if len(sys.argv) > 4 else "forward"
if head_mode not in ("forward", "400", "404", "fixture"):
    raise SystemExit(f"unknown HEAD mode {head_mode!r}")
objects: dict[str, dict[str, object]] = {}
if head_mode == "fixture":
    with open(sys.argv[5], encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            objects[row["key"]] = row
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _record(self, status: int, answered_by: str) -> None:
        line = {
            "method": self.command,
            "target": self.path,
            "status": status,
            "answered_by": answered_by,
        }
        with lock, open(log_path, "a", encoding="utf-8") as log:
            log.write(json.dumps(line) + "\n")

    def _answer_head(self) -> None:
        if head_mode in ("400", "404"):
            status, headers = int(head_mode), {}
        else:
            path = urllib.parse.urlsplit(self.path).path
            bucket_and_key = urllib.parse.unquote(path.lstrip("/"))
            key = bucket_and_key.split("/", 1)[1] if "/" in bucket_and_key else ""
            row = objects.get(key)
            if row is None:
                status, headers = 404, {}
            else:
                status = 200
                headers = {
                    "ETag": str(row["etag"]),
                    "Last-Modified": str(row["last_modified"]),
                    "Content-Length": str(row["size"]),
                }
        self.send_response_only(status)
        for name, value in headers.items():
            self.send_header(name, value)
        if "Content-Length" not in headers:
            self.send_header("Content-Length", "0")
        self.end_headers()
        self._record(status, "proxy")

    def _forward(self) -> None:
        if self.command == "HEAD" and head_mode != "forward":
            self._answer_head()
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        upstream = http.client.HTTPConnection("127.0.0.1", upstream_port, timeout=60)
        headers = {k: v for k, v in self.headers.items() if k.lower() != "connection"}
        upstream.request(self.command, self.path, body=body, headers=headers)
        answer = upstream.getresponse()
        payload = answer.read()
        self.send_response_only(answer.status, answer.reason)
        for key, value in answer.getheaders():
            if key.lower() in ("connection", "transfer-encoding", "content-length"):
                continue
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)
        upstream.close()
        self._record(answer.status, "upstream")

    do_GET = do_HEAD = do_PUT = do_POST = do_DELETE = _forward

    def log_message(self, format: str, *args: object) -> None:
        return


ThreadingHTTPServer(("127.0.0.1", listen_port), Handler).serve_forever()
