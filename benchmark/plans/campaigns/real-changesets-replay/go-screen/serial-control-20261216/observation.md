# Serial latency control: real-changesets, 2026-12-16 (earlier attempt)

The flat rung's [plan](../real-changesets.yaml) may dispatch only after the
independent latency cross-check that
[`docs/methodology.md`](../../../../../../docs/methodology.md) ("Latency-treatment
provenance, 2026-09-02") requires of a capture's deadlines. This is the
earlier of two attempts at it that day. Its client did not count connections,
so it cannot show that the listing stayed on one connection; the plan cites the
[later control, which counts every connection](../serial-control-20261216-counted/observation.md).
This record is kept as it was taken. It is an observation, not a campaign
attempt: it has no case id, it ran outside the harness, and no release row
derives from it.

The earlier serial controls (FourCast, NBM, NARA, blockchain; 2026-09-02) were
kept in the study's working notes only; [`docs/instrument.md`](../../../../../../docs/instrument.md#where-the-deadlines-come-from)
quotes their figures. This one is committed here, beside the plan it gates.

## Method

The 2026-09-02 method, as the script beside this page runs it: unsigned
`GET /?list-type=2&max-keys=1000` against
`real-changesets.s3.us-west-2.amazonaws.com`, one request at a time over one
keep-alive HTTPS connection, following continuation tokens; five warm-up pages,
then 100 timed pages, each timed from request sent to last byte (and to first
byte). Client: Python 3.12.3 `http.client`.

The JSON records the run from 2026-12-16T19:43:33.767Z to 19:43:46.932Z. It
does not record the host; that the run came from the campaign runner's zone,
`us-east1-b`, is the operator's statement.

## Result

All 105 responses were HTTP 200; the 100 timed pages returned 100,000 keys.
The JSON's `reconnects: 0` counts only reconnects after an exception. A
reconnect `http.client` makes silently for a later request is not counted, so
this record does not establish single-connection reuse. In the later control
the client treated the 100th response on its first connection as closing
(`will_close`), and the next page (page 100) opened a new connection; here page
100 took 497.7 ms against a median of 114.2, which is consistent with the same
pattern but does not show it.

| fixture | deadline | serial p50 | serial mean | p90 | p99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| real-changesets | 122 | 114.2 | 121.1 | 130 | 494 |

Recomputed from the 100 timed `total_ms` values in the JSON: median 114.22 ms,
mean 121.1, p90 129.9, p99 494.4, minimum 102.4, maximum 497.7. The 122 ms
worker-page deadline is 6.8 % above the serial p50, inside the methodology's
tolerance of about 15 %: conservative, like the Virginia deadlines in the
earlier controls.

## Files

| file | sha256 |
| --- | --- |
| [`serial-control-real-changesets.json`](serial-control-real-changesets.json), the script's output as written (every page's latency and send time) | `b2865290aba705fe7aa71da12e20c4696b6e38a229620fc7d1ef04928d2aa2f9` |
| [`serial_control.py.txt`](serial_control.py.txt), the script | `ad5b075435806d6858f448f0e674368be24ca6842404a863f649afd5cf54c841` |

The script is stored as text so the repository's linters do not apply to a
record. One change was made to it: the first docstring line named the private
location of the 2026-09-02 script, and that reference was removed. Every other
line is as run; the file as run has sha256
`7b5bc820eecdd7dbf8d1d7477cb792f0ac2c59603c1fb7dfc3b94ba511c9d021`, kept by the
operator.
