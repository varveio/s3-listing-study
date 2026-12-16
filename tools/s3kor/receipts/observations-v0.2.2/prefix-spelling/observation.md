# Observation — how s3kor v0.2.2 reads a prefix out of its S3Uri

NOT A RECEIPT. Direct `docker run` invocations on the study maintainer's workstation against a
local [moto](https://github.com/getmoto/moto) 5.1.4 server, not through the benchmark worker, made
to choose how `adapter/command.py` should spell a prefix. One run per case; no verifier verdict;
neither wall time nor peak memory was collected for any of the 18 cases (unavailable, not zero).

Date (UTC)   : 2026-12-16
Image        : s3kor-retarget:v0.2.2, sha256:cd53bb3d2abf99ecb82bd65ab918ec436791f58e2f495804c9f7ffdd3018ff7a
               (identity in ../image-identity/observation.md)
Endpoint     : `moto_server -H 0.0.0.0 -p 5055` on the same host; container run `--network host`
               with a dummy key pair and `AWS_EC2_METADATA_DISABLED=true`
Runner       : [`prefix_probe.py.txt`](prefix_probe.py.txt), the script exactly as run (stored with a
               `.txt` suffix so the repository's linter does not police a recorded script). It seeded
               bucket `s3kor-prefix` with two keys under each of nine prefixes plus the decoys `a` and
               `a/decoy`, then listed each prefix spelled two ways in the S3Uri: literally, and
               percent-encoded with Python's `urllib.parse.quote(prefix, safe="/")`.
Results      : [`prefix-results.json`](prefix-results.json) — argv URI, exit, printed keys, whether
               they were exactly the prefix's two keys, and stderr (the endpoint notice abbreviated
               to `N`).
Wire log     : [`endpoint-requests.log`](endpoint-requests.log) — the endpoint's own log of the 17
               ListObjectsV2 requests on the bucket, one per listing that got past URL parsing. The
               log is the development server's rendering of the request line; it shows the `prefix`
               query value as that server printed it, not raw bytes.

| Prefix | Literal spelling: exit, result | Encoded spelling: exit, result |
| --- | --- | --- |
| `a#b/` | 0, listed under `a` (all 16 keys starting `a`) | 0, exactly the prefix |
| `a?b/` | 0, listed under `a` | 0, exactly the prefix |
| `a%2Fb/` | 0, listed under `a/b/` (nothing) | 0, exactly the prefix |
| `a%zz/` | 2, `invalid URL escape "%zz"`, no request | 0, exactly the prefix |
| `a b/` | 0, exactly the prefix | 0, exactly the prefix |
| `ü/` | 0, exactly the prefix | 0, exactly the prefix |
| `a+b/` | 0, exactly the prefix | 0, exactly the prefix |
| `a;b/` | 0, exactly the prefix | 0, exactly the prefix |
| `/lead/` | 0, exactly the prefix | 0, exactly the prefix |

The encoded spelling listed exactly the requested prefix in all nine cases; the literal spelling
failed in four. That is why the adapter now percent-encodes the prefix, keeping `/`. For a prefix of
unreserved characters and `/` the two spellings are the same string.
