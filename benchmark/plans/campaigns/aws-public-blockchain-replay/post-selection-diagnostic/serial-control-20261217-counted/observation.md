# Serial latency control: aws-public-blockchain, 2026-12-17, connections counted

The post-selection diagnostic's [plan](../aws-public-blockchain.yaml) may
dispatch only after the independent latency cross-check that
[`docs/methodology.md`](../../../../../../docs/methodology.md) ("Latency-treatment
provenance, 2026-09-02") requires of a capture's deadlines. This is that
check's record. It is an observation, not a campaign attempt: it has no case
id, it ran outside the harness, and no release row derives from it.

## Method

The method of the flat fixture's counted control
([`../../../real-changesets-replay/go-screen/serial-control-20261216-counted/`](../../../real-changesets-replay/go-screen/serial-control-20261216-counted/observation.md)),
run once, by the same script byte for byte (the two copies have the same
sha256): unsigned `GET /?list-type=2&max-keys=1000` against
`aws-public-blockchain.s3.us-east-2.amazonaws.com`, the bucket's own region,
one request at a time over one keep-alive HTTPS connection, following
continuation tokens; five warm-up pages, then 100 timed pages, each timed from
request sent to last byte (and to first byte). No credentials of any kind,
nothing concurrent. The client counts every `connect()` it makes, and each
page records the running count, whether it opened a connection, its socket's
local port and the response's `will_close` flag. Client: Python 3.12.3
`http.client`.

The run took 2026-12-17T01:27:34.839Z to 01:27:47.272Z, from a host in GCP
zone `us-east1-b`, the campaign runner's zone (read from the instance metadata
server's zone path).

## Result

All 105 responses were HTTP 200, with no exception and no retry; the 100 timed
pages returned 100,000 keys.

**Two connections were opened**, as on the flat control. The first (local port
37996) served pages 0 to 99; page 99 records no port because its response had
already closed the socket when the port was read, so the JSON shows three
distinct values. The response to page 99, the 100th request on that
connection, carries `will_close: true` (the client treated it as closing the
connection), and page 100 opened the second connection (local port 42090),
which served pages 100 to 104. Pages 0 to 4 are the warm-up, so 99 of the 100
timed pages reused an open connection and one (page 100, 297.0 ms) paid the
second connection's set-up.

| pages | serial p50 | serial mean | p90 | p99 |
| --- | ---: | ---: | ---: | ---: |
| all 100 timed | 113.0 | 115.3 | 129.3 | 295.4 |
| 99 on a reused connection | 112.9 | | | |

Time to first byte over the 100 timed pages: p50 111.3 ms, range 79.34 to
160.63 ms. Total latency over the same pages: minimum 81.5 ms, maximum
297.0 ms.

**The precondition is not met.** The 94 ms worker-page deadline is 19.0 ms
below this serial p50: 16.8 % of the p50 and 20.2 % of the deadline, outside
the methodology's tolerance of about 15 % on either reading. A deadline below
the serial median is optimistic for every tool. The 2026-09-02 control on this
bucket, which is not committed, reported a p50 of 95.8 ms
([`docs/instrument.md`](../../../../../../docs/instrument.md#where-the-deadlines-come-from));
this one sample does not say which of the two is typical. The plan beside this
directory is not to be dispatched until a reviewed decision resolves this.

## Files

| file | sha256 |
| --- | --- |
| [`serial-control-connections-aws-public-blockchain.json`](serial-control-connections-aws-public-blockchain.json), the script's output as written (every page) | `42a479f10a7d3e078279b6cfdf4c8d302cbb01aa5330574f091f8361752388b5` |
| [`serial_control_connections.py.txt`](serial_control_connections.py.txt), the script as run, byte for byte | `12816edc3d4ca4f548bff5e5f31c623b9456b0e57e18e3f3678b07e36f36e43b` |

The script is stored as text so the repository's linters do not apply to a
record.
