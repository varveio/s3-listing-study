# What we found

The short version. Every figure here comes from a published run; the tables,
attempt ids and caveats behind it are in the
[December detail](docs/results-2026-12.md) and the release reports linked at
the end.

In December 2026 we took thirteen tools that can list an S3 bucket and ran
them against copies of five real public buckets, from 4 million to 143
million keys. The copies are served by a replay server: a local program that
answers S3's list requests from a recorded listing, with a fixed delay per
request, so every tool sees the same bucket. Two tools were also checked
against one of the real buckets on S3.

Varve maintains this study and builds Swath, one of the tools. Swath ran
under the same rules as the others.

## The five buckets

| name here | bucket | keys | its shape |
| --- | --- | ---: | --- |
| FourCast | `noaa-nws-fourcastnetgfs-pds` | 4.08 million | the small one: 670 top-level folders |
| NARA | `nara-1950-census` | 13.5 million | a deep tree of many small folders |
| flat | `real-changesets` | 13.9 million | no folders: no key contains `/` |
| NBM | `noaa-nbm-grib2-pds` | 66.4 million | a wide tree, 118,527 folders three levels down |
| blockchain | `aws-public-blockchain` | 143 million | lopsided: 99 % of the keys sit under one folder |

## How a tool lists a bucket

S3 returns at most 1,000 keys per request, so a bucket of 13.5 million keys
takes at least 13,541 requests. We call that the **minimum**. Every tool has
to send at least that many; they differ in how they send them in parallel.

| approach | tools | the idea |
| --- | --- | --- |
| One request at a time | aws-cli, minio-mc, obstore, s3kor; also s5cmd, s3-fast-list and rclone's `--fast-list` when run on their own | Ask for a page, wait, ask for the next. Simple, and only as fast as S3 answers one page after another. |
| Walk the folders | rclone's default walk, s7cmd, Daft | List each folder separately, many at once. Needs the bucket to have folders, of a reasonable size. |
| Split the key space | s3p, ps3, DataChain, Swath | Cut the sorted range of keys into pieces and list the pieces at once. Needs no folders. |
| Be told where to cut | s3-fast-list with hints, s5cmd with a shard list | Parallel once someone supplies the cut points. Here the harness supplied them. |

Each tool's page under [`tools/`](tools/README.md) describes its mechanism
with links into its source.

## What happened

**1. On the small bucket, everything works.** All thirteen tools returned all
4,081,170 keys of FourCast. The one exception is a single ps3 setting (prefix
count 5000), which is unresolved: when it did complete, on a later attempt
with a longer time limit, it had sent 163 times the minimum number of
requests.

**2. For the folder walkers, the bucket's shape decides.**

- *No folders (flat).* There is nothing to fan out over. s7cmd and Daft each
  listed the bucket as a single chain of 13,869 requests. rclone's walk was
  killed, with its memory at 99.8 % of the 8 GiB limit.
- *Many small folders (NARA).* s7cmd at depth 2 sent 18.65 times the minimum
  number of requests, and rclone's walk 35.62 times. Daft sent 1.04 times.
- *Lopsided (blockchain).* s7cmd and rclone's walk both completed. s7cmd's
  page says it walks folders to a set depth and then scans each folder below
  it serially; on this bucket two of those folders hold 99 % of the keys.

**3. The key-space splitters completed every bucket they ran on, close to the
minimum.** Across their completed runs, Swath sent 1.01 to 1.37 times the
minimum number of requests, DataChain (with its range listing on, the
default) 1.02 to 1.31 times, s3p 1.44 to 1.94 times, and ps3 (at prefix count
500) 3.65 to 7.20 times. Not all four ran on every bucket; the table below
shows which.

**4. Memory differs by more than ten times between tools.** Peak memory of
the tool's process, across completed runs on the four larger buckets:

| tool | peak memory | note |
| --- | --- | --- |
| s7cmd | 0.05 to 0.38 GiB | |
| DataChain | 0.12 to 0.27 GiB | may not include its child processes |
| s3p | 0.19 to 0.33 GiB | |
| rclone's walk | 0.16 to 2.33 GiB | and killed at 8 GiB on the flat bucket |
| Swath | 1.07 to 2.17 GiB | its page says output passes through an ordering stage that buffers rows |
| ps3 | 1.23 to 2.80 GiB | |
| Daft | 2.11 to 2.79 GiB | its page says a flat bucket is held whole before the first row is written |

**5. At 66 and 143 million keys.** Swath, DataChain and s7cmd each listed NBM
once, on the same machine setup, and used 182, 845 and 526 seconds of CPU
time. On blockchain, Swath and DataChain each completed three times with 8
vCPUs, rclone's walk once with 8, and s3p and s7cmd once each with 2.
DataChain and rclone's walk return no row for a zero-byte key ending in `/`,
so they return nine keys fewer than the others there.

**6. On real S3.** s7cmd and s3p each listed the live FourCast bucket, and
their counts matched two aws-cli listings taken before and after: 4,081,170.
The check is of counts only.

## Who completed what

✓ completed with the expected count · ✗ did not complete · blank: not run there

| tool | approach | FourCast 4M | NARA 13.5M | flat 13.9M | NBM 66M | blockchain 143M | live FourCast |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: |
| aws-cli | one at a time | ✓ | | | | | ✓ |
| minio-mc | one at a time | ✓ | | | | | |
| obstore | one at a time | ✓ | | | | | |
| s3kor | one at a time | ✓ | | | | | |
| s5cmd | one at a time, or supplied shards | ✓ | | | | | |
| s3-fast-list | one at a time, or supplied hints | ✓ | | | | | |
| rclone | folder walk | ✓ | ✓ ¹ | ✗ | | ✓ | |
| s7cmd | folder walk | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Daft | folder walk | ✓ | ✓ | ✓ | | | |
| s3p | splits the key space | ✓ | ✓ | ✓ | | ✓ | ✓ |
| ps3 | splits the key space | ✓ ² | ✓ | ✓ | | | |
| DataChain | splits the key space | ✓ | ✓ | ✓ | ✓ | ✓ | |
| Swath | splits the key space | ✓ | ✓ | ✓ | ✓ | ✓ | |

A blank means the study did not run that tool there. It does not mean the
tool cannot do it. The one-at-a-time tools and the tools given their cut
points ran on the smallest bucket only, by a rule set before the runs, and
the later, larger stages admitted fewer tools each.

"Expected count" is the bucket's key count, less the zero-byte keys ending
in `/` that Daft, DataChain and rclone's walk do not return (four on NARA,
nine on blockchain).

¹ At width 64. At rclone's default width of 8 the walk ran out of time under
a limit shorter than the walk needs, and completed under a longer one.
² At prefix count 500. Prefix count 5000 is the unresolved setting in
finding 1.

## Which tool is fastest?

This page does not say, and the December releases do not allow it to. Every
run's elapsed time is recorded and shown in the
[detail tables](docs/results-2026-12.md#the-rows-by-fixture), but it is a
fact about that one run, not a ranking:

- **The replay server is not S3.** It answers every request of one kind
  after the same fixed delay, with no slow tail and no throttling.
- **Most runs happened once.** One stage ran each of its six tools three
  times on NARA; nearly everything else is a single run.
- **The tools do different work.** Some return five fields per key and some
  two, and each tool's time includes writing its own output.
- **The stages used different machines.** The first gave each tool 2 vCPUs,
  the later ones 8.

## What about a billion keys?

December did not run one. The September 2026 release did, with Swath's
earlier Java implementation on live S3: single runs from one 64-vCPU VM
returned 1.07 billion keys in 3 minutes 44 seconds and 10.29 billion in 18
minutes 45 seconds. No other tool ran at that size, and the current Go
implementation of Swath has not been run at that size in this study. The
[September summary](docs/results-2026-09.md) has those runs, and that
release's ten-tool results on buckets up to 143 million keys.

## Other limits

- **Counts, not keys.** A run "completed" if it exited cleanly and returned
  the expected number of keys. No listing was compared key by key.
- **We chose every setting.** Where a tool needed help, or got a setting the
  others did not, the release report discloses it.
- **Different tool versions and a different replay server from September.**
  The two sets of results are not comparable with each other.
- **You can audit the runs but not rerun them.** The rows, commands and
  versions are published; the recorded listings and raw logs are not.

## Go deeper

| You want | Go to |
| --- | --- |
| Every December table, with the attempt behind each cell | [`docs/results-2026-12.md`](docs/results-2026-12.md) |
| The September 2026 results, including the billion-key runs | [`docs/results-2026-09.md`](docs/results-2026-09.md) |
| One release in full | [2026-12 screen](results/2026-12-functional-screen/REPORT.md), [2026-12 NARA timed](results/2026-12-nara-timed/REPORT.md), [2026-12 blockchain](results/2026-12-blockchain-diagnostics/REPORT.md), [2026-12 scale extension](results/2026-12-scale-extension/REPORT.md), [2026-09](results/2026-09-scale-diagnostics/REPORT.md) |
| The raw rows, and how to check a release yourself | [`results/README.md`](results/README.md) |
| How one tool lists, and how we ran it | [`tools/`](tools/README.md) |
| How the replay server works and where it is wrong | [`docs/instrument.md`](docs/instrument.md) |

[How this work came together](https://sagi.org/posts/how-i-built-swath/)
tells the story behind Swath and this study. It is background, not evidence.
