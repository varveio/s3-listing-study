"""A minimal ListObjectsV2 endpoint serving a fixed set of objects.

Usage: python fake_s3.py PORT REQUEST_RECORD

S3 emulators stamp LastModified with their own clock, so a listing whose
objects carry early years needs an endpoint that answers with chosen times.
This one serves the objects in ``OBJECTS`` for any bucket, honouring
``prefix``, ``start-after``, ``continuation-token`` and ``max-keys`` in byte
order, and records every request line it receives in REQUEST_RECORD.
"""

from __future__ import annotations

import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

# (key, LastModified exactly as the endpoint sends it, size)
OBJECTS = [
    ("t/a-year-zero", "0001-01-01T00:30:00+01:00", 5),
    ("t/b-year-one", "0001-01-01T00:00:00.000Z", 6),
    ("t/c-year-987", "0987-01-01T11:11:12.456Z", 7),
    ("t/d-recent", "2026-12-16T12:00:00.000Z", 8),
    # Instants whose UTC year has no four-digit spelling: one before 0000 and
    # one after 9999 once the offset is applied.
    ("u/a-before-year-zero", "0000-01-01T00:30:00+01:00", 9),
    ("u/b-after-year-9999", "9999-12-31T23:30:00-01:00", 10),
]


class Handler(BaseHTTPRequestHandler):
    log_path = ""

    def _log(self) -> None:
        with open(self.log_path, "a", encoding="utf-8") as log:
            log.write(f"{self.command} {self.path}\n")

    def do_HEAD(self) -> None:
        self._log()
        self.send_response(200)
        self.send_header("x-amz-bucket-region", "us-east-1")
        self.end_headers()

    def do_GET(self) -> None:
        self._log()
        query = {name: values[0] for name, values in parse_qs(urlsplit(self.path).query).items()}
        bucket = urlsplit(self.path).path.strip("/").split("/")[0]
        prefix = query.get("prefix", "")
        after = query.get("continuation-token") or query.get("start-after", "")
        limit = int(query.get("max-keys", "1000"))
        keys = [o for o in OBJECTS if o[0].startswith(prefix) and o[0].encode() > after.encode()]
        page, truncated = keys[:limit], len(keys) > limit
        contents = "".join(
            f"<Contents><Key>{escape(key)}</Key><LastModified>{stamp}</LastModified>"
            f'<ETag>"{size:032x}"</ETag><Size>{size}</Size>'
            "<StorageClass>STANDARD</StorageClass></Contents>"
            for key, stamp, size in page
        )
        token = (
            f"<NextContinuationToken>{escape(page[-1][0])}</NextContinuationToken>"
            if truncated
            else ""
        )
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            f"<Name>{escape(bucket)}</Name><Prefix>{escape(prefix)}</Prefix>"
            f"<KeyCount>{len(page)}</KeyCount><MaxKeys>{limit}</MaxKeys>"
            f"<IsTruncated>{'true' if truncated else 'false'}</IsTruncated>"
            f"{contents}{token}</ListBucketResult>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        return


def main(port: str, log_path: str) -> None:
    Handler.log_path = log_path
    ThreadingHTTPServer(("127.0.0.1", int(port)), Handler).serve_forever()


if __name__ == "__main__":
    main(*sys.argv[1:3])
