# Serial latency control 3 of 3: aws-public-blockchain, 2026-12-17, connections counted

The third of the three controls the methodology's "Post-selection
diagnostics — 2026-12-17" requires before the [plan](../aws-public-blockchain.yaml)
beside this directory dispatches. The method, script and client are those of
[the first control](../serial-control-20261217-counted/observation.md), run
once more (the script's sha256 is the same); nothing else ran against the
bucket in between. It is an observation, not a campaign attempt: it has no
case id, it ran outside the harness, and no release row derives from it.

The run took 2026-12-17T02:32:00.996Z to 02:32:12.271Z, from a host in GCP zone `us-east1-b` (read
from the instance metadata server's zone path). The previous control ended
at 02:00:11.996Z.

## Result

All 105 responses were HTTP 200, with no exception and no retry; the 100
timed pages returned 100,000 keys. Two connections were opened: the
first (local port 36250) served pages 0 to 99; the
response to page 99 carries `will_close: true`, page
100 opened the second connection (local port 43436,
361.6 ms), so 99 of the 100 timed pages reused an open
connection.

| pages | serial p50 | serial mean | p90 | p99 |
| --- | ---: | ---: | ---: | ---: |
| all 100 timed | 94.5 | 105.4 | 114.7 | 433.2 |
| 99 on a reused connection | 94.5 | | | |

Time to first byte over the 100 timed pages: p50 93.0 ms, range
80.04 to 187.99 ms. Total latency: minimum 81.1 ms,
maximum 433.4 ms. The three controls are compared with the deadline
together, in [`../README.md`](../README.md#deadlines).

## Files

| file | sha256 |
| --- | --- |
| [`serial-control-connections-aws-public-blockchain.json`](serial-control-connections-aws-public-blockchain.json), the script's output as written (every page) | `d99b2d1ed24e8c67c0b8b845ef93e7777fba7ebd2806c78988121bd7a38ac422` |
| [`serial_control_connections.py.txt`](serial_control_connections.py.txt), the script as run, byte for byte | `12816edc3d4ca4f548bff5e5f31c623b9456b0e57e18e3f3678b07e36f36e43b` |
