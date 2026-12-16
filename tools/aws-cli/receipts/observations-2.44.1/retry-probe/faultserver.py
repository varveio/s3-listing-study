"""Tiny fault-injecting S3 ListObjectsV2 stand-in for a retry probe.

usage: python3 -I faultserver.py <port> <fault> <logfile>
fault: 500       every request answers HTTP 500 InternalError
       429       every request answers HTTP 429 with an empty body
       truncate  every request answers 200 with Content-Length 200 bytes
                 longer than the body actually sent, then closes
Each request is logged as "<monotonic seconds> <method> <path>".
"""

import socket
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, FAULT, LOG = int(sys.argv[1]), sys.argv[2], sys.argv[3]
T0 = time.monotonic()

BODY = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
    b"<Name>probe</Name><Prefix></Prefix><KeyCount>1</KeyCount><MaxKeys>1000</MaxKeys>"
    b"<IsTruncated>false</IsTruncated><Contents><Key>a</Key>"
    b"<LastModified>2026-01-01T00:00:00.000Z</LastModified>"
    b'<ETag>"00000000000000000000000000000000"</ETag><Size>1</Size>'
    b"<StorageClass>STANDARD</StorageClass></Contents></ListBucketResult>"
)
ERR500 = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>InternalError</Code>'
    b"<Message>probe</Message></Error>"
)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        with open(LOG, "a") as log:
            log.write(f"{time.monotonic() - T0:.3f} GET {self.path}\n")
        if FAULT == "500":
            self.send_response(500)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(ERR500)))
            self.end_headers()
            self.wfile.write(ERR500)
        elif FAULT == "429":
            self.send_response(429)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif FAULT == "truncate":
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(BODY) + 200))
            self.end_headers()
            self.wfile.write(BODY)
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
