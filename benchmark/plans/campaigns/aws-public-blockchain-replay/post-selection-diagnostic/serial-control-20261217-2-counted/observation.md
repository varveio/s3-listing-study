# Serial latency control 2 of 3: aws-public-blockchain, 2026-12-17, connections counted

The second of the three controls the methodology's "Post-selection
diagnostics — 2026-12-17" requires before the [plan](../aws-public-blockchain.yaml)
beside this directory dispatches. The method, script and client are those of
[the first control](../serial-control-20261217-counted/observation.md), run
once more (the script's sha256 is the same); nothing else ran against the
bucket in between. It is an observation, not a campaign attempt: it has no
case id, it ran outside the harness, and no release row derives from it.

The run took 2026-12-17T02:00:00.768Z to 02:00:11.996Z, from a host in GCP zone `us-east1-b` (read
from the instance metadata server's zone path). The previous control ended
at 01:27:47.272Z.

## Result

All 105 responses were HTTP 200, with no exception and no retry; the 100
timed pages returned 100,000 keys. Two connections were opened: the
first (local port 49106) served pages 0 to 99; the
response to page 99 carries `will_close: true`, page
100 opened the second connection (local port 36978,
337.4 ms), so 99 of the 100 timed pages reused an open
connection.

| pages | serial p50 | serial mean | p90 | p99 |
| --- | ---: | ---: | ---: | ---: |
| all 100 timed | 96.8 | 104.1 | 115.7 | 400.8 |
| 99 on a reused connection | 96.8 | | | |

Time to first byte over the 100 timed pages: p50 95.0 ms, range
80.01 to 197.25 ms. Total latency: minimum 80.9 ms,
maximum 401.4 ms. The three controls are compared with the deadline
together, in [`../README.md`](../README.md#deadlines).

## Files

| file | sha256 |
| --- | --- |
| [`serial-control-connections-aws-public-blockchain.json`](serial-control-connections-aws-public-blockchain.json), the script's output as written (every page) | `dc8f8edcfd6266dae8a3efd45a7cab17643501ce7f642f8267651ef4f0a940d9` |
| [`serial_control_connections.py.txt`](serial_control_connections.py.txt), the script as run, byte for byte | `12816edc3d4ca4f548bff5e5f31c623b9456b0e57e18e3f3678b07e36f36e43b` |
