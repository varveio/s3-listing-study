# Serial latency control: real-changesets, 2026-12-16, connections counted

The flat rung's [plan](../real-changesets.yaml) may dispatch only after the
independent latency cross-check that
[`docs/methodology.md`](../../../../../../docs/methodology.md) ("Latency-treatment
provenance, 2026-09-02") requires of a capture's deadlines. This is the record
the plan cites. It repeats the [earlier attempt the same day](../serial-control-20261216/observation.md),
whose client counted only exception-driven retries and so could not show
whether the listing stayed on one connection; this client counts every TCP
connection it opens. It is an observation, not a campaign attempt: it has no
case id, it ran outside the harness, and no release row derives from it.

## Method

The 2026-09-02 method, run by the script beside this page: unsigned
`GET /?list-type=2&max-keys=1000` against
`real-changesets.s3.us-west-2.amazonaws.com`, one request at a time over one
keep-alive HTTPS connection, following continuation tokens; five warm-up pages,
then 100 timed pages, each timed from request sent to last byte (and to first
byte). No credentials of any kind, nothing concurrent. The connection class
counts every `connect()`, including the reconnect `http.client` makes silently
when it opens a new connection for a later request, and each page records the
running count, whether it opened a connection, its socket's local port and the
response's `will_close` flag (whether the client treated the response as
closing the connection). Client: Python 3.12.3 `http.client`.

The run took 2026-12-16T20:32:20.938Z to 20:32:35.790Z, from a host in GCP
zone `us-east1-b`, the campaign runner's zone (read from the instance metadata
server's zone path).

## Result

All 105 responses were HTTP 200, with no exception and no retry; the 100 timed
pages returned 100,000 keys.

**Two connections were opened.** The first served pages 0 to 99 (local port
51002; page 99 records no port because its response had already closed the
socket when the port was read, so the JSON shows three distinct values). The
response to page 99, the 100th request on that connection, carries
`will_close: true`, meaning the client treated it as closing the connection
(`http.client` can infer that without an explicit close header, and the record
does not show which), and page 100 opened the second connection
(local port 34082), which served pages 100 to 104. Pages 0 to 4 are the
warm-up, so 99 of the 100 timed pages reused an open connection and one
(page 100, 475.1 ms) paid the second connection's set-up.

| pages | serial p50 | serial mean | p90 | p99 |
| --- | ---: | ---: | ---: | ---: |
| all 100 timed | 128.5 | 137.0 | 162.1 | 472.4 |
| 99 on a reused connection | 128.4 | | | |

Time to first byte over the 100 timed pages: p50 125.6 ms, range 110.15 to
270.69 ms. Total latency over the same pages: minimum 111.0 ms, maximum
475.1 ms.

The 122 ms worker-page deadline is 5.0 % below this serial p50 (6.5 ms, 5.3 %
of the deadline), inside the methodology's tolerance of about 15 %. A deadline
below the serial median is optimistic for every tool, as the Ohio deadlines are
in the earlier controls.

## Files

| file | sha256 |
| --- | --- |
| [`serial-control-connections-real-changesets.json`](serial-control-connections-real-changesets.json), the script's output as written (every page) | `9fbf2cb47850ccc59c8935d125e936a0229548b3141faee105a7e35f87b20999` |
| [`serial_control_connections.py.txt`](serial_control_connections.py.txt), the script as run, byte for byte | `12816edc3d4ca4f548bff5e5f31c623b9456b0e57e18e3f3678b07e36f36e43b` |

The script is stored as text so the repository's linters do not apply to a
record.
