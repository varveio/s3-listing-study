# Observation — measured rerun of the s3kor v0.2.2 prefix-spelling probe

NOT A RECEIPT. A separately dated rerun of the 18 cases in
[`../prefix-spelling/`](../prefix-spelling/), made because that record collected neither wall time
nor peak memory. The original files are unchanged. Direct `docker run` invocations on the study
maintainer's workstation against a local [moto](https://github.com/getmoto/moto) 5.1.4 server, not
through the benchmark worker; one run per case; no verifier verdict.

**Outcome against the original: identical.** All 18 cases had the same exit code and printed the
same keys in the same order as the original record.

Date (UTC)   : 2026-12-16T12:58:16Z to 12:58:22Z
Image        : s3kor-retarget:v0.2.2, sha256:cd53bb3d2abf99ecb82bd65ab918ec436791f58e2f495804c9f7ffdd3018ff7a,
               the same image as the original probe (identity in ../image-identity/observation.md)
Box          : x86_64, 4 cores, Linux 7.0.0-1017-gcp, Docker 29.7.2
Endpoint     : a fresh `moto_server -H 0.0.0.0 -p 5055` on the same host; container run `--network host`
               with a dummy key pair and `AWS_EC2_METADATA_DISABLED=true`
Fixture      : seeded by the runner exactly as the original: bucket `s3kor-prefix`, two keys (`1`, `2`)
               under each of the nine prefixes, plus the decoys `a` and `a/decoy`
Runner       : [`rerun.py.txt`](rerun.py.txt), the host script exactly as run (`.txt` so the
               repository's linter does not police a recorded script)
Measurement  : [`measure.py.txt`](measure.py.txt), mounted read-only into the container and run with
               the image's own `python3` ahead of `/usr/local/bin/s3kor`. It records, per case, the
               subject's exit code, its wall clock (`time.monotonic` around the child), the child's
               peak RSS from `getrusage(RUSAGE_CHILDREN)` (the s3kor process alone; the same source
               the groundwork `result.json` attempts used), and the container cgroup's
               `memory.peak` (the whole container, wrapper included). The host also records the
               container's wall clock, `docker run` start to exit. GNU `time` is not in the image.
Results      : [`results.json`](results.json) — per case: the exact `docker run` command, docker and
               subject exit codes, stdout row count and printed keys, whether they are exactly the
               prefix's two keys, subject and container wall clock, child peak RSS, cgroup peak, and
               stderr. In each command the host paths of the two bind mounts are written as
               `<host>/…`; every other token is verbatim.
Wire log     : [`endpoint-requests.log`](endpoint-requests.log) — the endpoint's log of the 17 bucket
               GETs, one per case that got past URL parsing, as in the original.

| Prefix | Spelling | Exit | Rows | Exactly the prefix | Subject wall (s) | Child peak RSS (KiB) |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| `a#b/` | literal | 0 | 16 | no | 0.023 | 13,564 |
| `a#b/` | encoded | 0 | 2 | yes | 0.008 | 13,504 |
| `a?b/` | literal | 0 | 16 | no | 0.010 | 13,516 |
| `a?b/` | encoded | 0 | 2 | yes | 0.013 | 13,632 |
| `a%2Fb/` | literal | 0 | 0 | no | 0.009 | 13,500 |
| `a%2Fb/` | encoded | 0 | 2 | yes | 0.012 | 13,260 |
| `a%zz/` | literal | 2 | 0 | no | 0.006 | 10,276 |
| `a%zz/` | encoded | 0 | 2 | yes | 0.012 | 13,324 |
| `a b/` | literal | 0 | 2 | yes | 0.010 | 13,516 |
| `a b/` | encoded | 0 | 2 | yes | 0.013 | 13,400 |
| `ü/` | literal | 0 | 2 | yes | 0.012 | 13,516 |
| `ü/` | encoded | 0 | 2 | yes | 0.007 | 13,504 |
| `a+b/` | literal | 0 | 2 | yes | 0.012 | 13,628 |
| `a+b/` | encoded | 0 | 2 | yes | 0.009 | 13,636 |
| `a;b/` | literal | 0 | 2 | yes | 0.008 | 13,392 |
| `a;b/` | encoded | 0 | 2 | yes | 0.006 | 13,628 |
| `/lead/` | literal | 0 | 2 | yes | 0.007 | 13,564 |
| `/lead/` | encoded | 0 | 2 | yes | 0.006 | 13,628 |

Container wall clocks were 0.263–0.491 s and cgroup peaks 7.2–12.6 MB; both are in `results.json`.
All figures are single samples against a local process and are not measurements of anything beyond
these runs.
