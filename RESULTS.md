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
against one of the real buckets on S3. Separately, Swath listed five much
larger public buckets on live S3, from 0.70 to 10.29 billion keys, once
each.

Varve maintains this study and builds Swath, one of the tools. Swath ran
under the same rules as the others.

## The five buckets

| name here | bucket | keys | its shape |
| --- | --- | ---: | --- |
| FourCast | `noaa-nws-fourcastnetgfs-pds` | 4.08 million | the small one: 669 top-level folders |
| NARA | `nara-1950-census` | 13.5 million | a deep tree of many small folders |
| flat | `real-changesets` | 13.9 million | no folders: no key contains `/` |
| NBM | `noaa-nbm-grib2-pds` | 66.4 million | a wide tree: 118,527 distinct prefixes three levels down |
| blockchain | `aws-public-blockchain` | 143 million | lopsided: 99 % of the keys sit under one folder |

## How a tool lists a bucket

S3 returns at most 1,000 keys per request. NARA has 13,540,310 keys, so
listing it takes at least 13,541 requests. We call that the **minimum**.
Every tool has to send at least that many; they differ in how they send them
in parallel.

| approach | tools | the idea |
| --- | --- | --- |
| One request at a time | aws-cli, minio-mc, obstore, s3kor; also s5cmd, s3-fast-list and rclone's default recursive listing when run on their own | Ask for a page, wait, ask for the next. Simple, and only as fast as S3 answers one page after another. |
| Walk the folders | rclone with its folder walk forced (`--disable ListR`), s7cmd, Daft | A folder is a group of keys sharing a path that ends in `/`. These tools list different folders at once, but page through each folder in sequence. |
| Split the key space | s3p, ps3, DataChain, Swath | Cut the sorted range of keys into pieces and list the pieces at once. Needs no folders. (ps3 finds its pieces by trying successively longer prefixes.) |
| Be told where to cut | s3-fast-list with hints, s5cmd with a shard list | Parallel once someone supplies the cut points. Here the harness supplied them. |

Each tool's page under [`tools/`](tools/README.md) describes its mechanism
with links into its source.

## What happened

**1. On the small bucket, everything works.** All thirteen tools finished
FourCast and returned its full count of 4,081,170 keys. The one exception is a single ps3 setting (prefix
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

**3. All four tools that split the key space completed every bucket they ran
on. Three stayed within twice the minimum.** Across their completed runs,
Swath sent 1.01 to 1.37 times the minimum number of requests, DataChain
(streaming text, with its range listing on, the default) 1.02 to 1.29 times,
s3p 1.44 to 1.94 times, and ps3 (at prefix count 500) 3.65 to 7.20 times. Not all four ran on every bucket; the table below
shows which.

**4. Memory differs by more than ten times between tools.** Recorded peak
memory of the tool's process, across completed runs on the four larger
buckets. About 0.05 GiB is the floor of the measurement, so a figure there
shows only that the tool stayed near it.

| tool | peak memory | note |
| --- | --- | --- |
| s7cmd | 0.05 to 0.38 GiB | the low end is the measurement floor |
| DataChain | 0.12 to 0.15 GiB | streaming text; 0.26 to 0.27 GiB when it saves a SQLite snapshot. May not include its child processes |
| s3p | 0.19 to 0.33 GiB | |
| rclone's walk | 0.16 to 2.33 GiB | and killed on the flat bucket with recorded memory at 99.8 % of its 8 GiB limit |
| Swath | 1.07 to 2.17 GiB | its page says output passes through an ordering stage that buffers rows |
| ps3 | 1.23 to 2.80 GiB | |
| Daft | 2.11 to 2.79 GiB | its page says a flat bucket is held whole before the first row is written |

**5. At 66 and 143 million keys.** Swath, DataChain and s7cmd each listed NBM
once, on the same machine setup, and used 182, 845 and 526 seconds of CPU
time (processor time the tool consumed, which is not elapsed time). On blockchain, Swath and DataChain each completed three times with 8
vCPUs, rclone's walk once with 8, and s3p and s7cmd once each with 2.
DataChain and rclone's walk return no row for a zero-byte key ending in `/`,
so they return nine keys fewer than the others there.

**6. On real S3.** s7cmd and s3p each listed the live FourCast bucket, and
their counts matched two aws-cli listings taken before and after: 4,081,170.
The check is of counts only.

## Who completed what

✓ returned the bucket's full key count · ◐ returned the expected count after
accounting for keys the tool leaves out by design (below) · ✗ did not complete · blank: not run there

| tool | approach | FourCast 4M | NARA 13.5M | flat 13.9M | NBM 66M | blockchain 143M | live FourCast |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: |
| aws-cli | one at a time | ✓ | | | | | ✓ |
| minio-mc | one at a time | ✓ | | | | | |
| obstore | one at a time | ✓ | | | | | |
| s3kor | one at a time | ✓ | | | | | |
| s5cmd | one at a time, or supplied shards | ✓ | | | | | |
| s3-fast-list | one at a time, or supplied hints | ✓ | | | | | |
| rclone | folder walk (forced) | ✓ | ◐ ¹ | ✗ | | ◐ | |
| s7cmd | folder walk | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Daft | folder walk | ✓ | ◐ | ✓ | | | |
| s3p | splits the key space | ✓ | ✓ | ✓ | | ✓ | ✓ |
| ps3 | splits the key space | ✓ ² | ✓ | ✓ | | | |
| DataChain | splits the key space | ✓ | ◐ | ✓ | ✓ | ◐ | |
| Swath | splits the key space | ✓ | ✓ | ✓ | ✓ | ✓ | |

A blank means the study did not run that tool there. It does not mean the
tool cannot do it. The one-at-a-time tools and the tools given their cut
points ran on the smallest bucket only, by a rule set before the runs, and
the later, larger stages each admitted fewer tools under their own rules.

◐: Daft, DataChain and rclone's walk return no row for some keys by design,
so their count is checked against the bucket's total less those keys: four
on NARA and nine on blockchain, all of them zero-byte keys ending in `/`.
DataChain's page says it returns no row for any key that starts or ends
with `/`, whether or not the object holds data. If you need every object in
a bucket, a ◐ is not that. Both marks are a matching count, not a
key-by-key check.

¹ With 64 directory workers (`--checkers 64`). At rclone's default of 8 the walk ran out of time under
a limit shorter than the walk needs, and completed under a longer one.
² At prefix count 500. Prefix count 5000 is the unresolved setting in
finding 1.

## How fast was each tool?

The tables give each tool's elapsed time, CPU seconds and peak memory in the
best setup we ran for it on each bucket: of the widths, depths and modes we
tried, the one that finished soonest there. The other setups are in the
[detail page](docs/results-2026-12.md#the-rows-by-fixture). Tools are in
alphabetical order; this is not a ranking. Keep four things in mind:

- **The replay server is not S3.** It answers every request of one kind
  after the same fixed delay, with no slow tail and no throttling.
- **Most figures are one run.** The NARA figures are medians of three runs,
  or four for Swath's default.
- **The tools do different work.** s3p, s7cmd and Swath return all five
  fields (key, size, ETag, modification time and storage class). DataChain
  omits storage class, rclone's walk omits ETag, ps3 omits ETag and storage
  class, and Daft returns only key and size. Each tool's time includes
  writing its own output.
- **Machine size differs between tables.** Each heading gives the vCPUs the
  tool had.

### FourCast, 4.08 million keys, 2 vCPUs

| tool | best setup we ran | elapsed | CPU seconds | peak memory | note |
| --- | --- | ---: | ---: | ---: | --- |
| aws-cli | one request at a time | 767 s | 416 | 0.08 GiB | |
| Daft | width 32 | 364 s | 47 to 48 | 0.83 to 0.84 GiB | default width 8: 365 s |
| DataChain | streaming text, range listing on | 45 s ¹ | 84 | 0.15 GiB | range listing off: 373 s; saving a SQLite snapshot, on/off: 63/374 s |
| minio-mc | one request at a time | 474 s | 145 | 0.05 GiB | |
| obstore | one request at a time | 383 s | 32 | 0.05 GiB | |
| ps3 | prefix count 500 | 370 s | 132 | 0.12 GiB | prefix count 5000: 2,568 s |
| rclone | forced walk, width 64 | 71 s | 135 to 138 | 0.34 to 0.38 GiB | width 8: 81 s; default listing: 435 s |
| s3-fast-list | hints supplied by the harness, width 100 | 40 s ¹ | 58 | 0.82 GiB | hints at width 16: 50 s; on its own: 430 s |
| s3kor | one request at a time | 420 s | 83 | 0.05 GiB | |
| s3p | width 100 | 124 s | 138 | 0.26 GiB | width 16: 151 s |
| s5cmd | shards supplied by the harness, width 64 | 435 s | 142 | 0.11 GiB | shards at its default width 256: 449 s; on its own: 463 s |
| s7cmd | width 64, depth 4 | 25 s ¹ | 34 | 0.09 GiB | default depth 2 at widths 64/16: 244/251 s |
| Swath | width 64 | 10 s ¹ | 12 to 14 | 1.1 GiB | width 16: 26 s ¹ |

¹ Too short for the replay server to grade its own timing: it samples its
resources every ten seconds and needs five samples.

### NARA, 13.5 million keys, 8 vCPUs

| tool | best setup we ran | elapsed, median | CPU seconds | peak memory | note |
| --- | --- | ---: | ---: | ---: | --- |
| Daft | width 8 | 613 s | 134 to 144 | 2.1 GiB | |
| DataChain | streaming text, range listing on | 60 s | 152 to 170 | 0.14 GiB | |
| ps3 | prefix count 500 | 637 s | 446 to 530 | 1.2 GiB | |
| s3p | width 100 | 308 s | 329 to 373 | 0.23 GiB | |
| s7cmd | width 64, depth 2 | 347 s | 169 to 183 | 0.25 to 0.28 GiB | with 2 vCPUs, depth 4 took 403 s and depth 2 took 356 s |
| Swath | width 64 | 27 s ² | 36 to 38 | 2.1 to 2.2 GiB | width 16: 78 s |

² Median of four runs, 26.5 to 27.0 s, each returning the expected count of
13,540,310 rows. All four were too short for the replay server to grade its
own timing (two samples each, where it needs five). The earlier NARA screen
had the same result at width 64, so the stage took width 16 for Swath's
three graded runs (median 78 s) and added these four width-64 runs
separately. One of the four used a 48-vCPU replay server, the others 16.

rclone ran NARA with 2 vCPUs only: its forced walk at width 64 took 394 s,
and at its default width of 8, 3,115 s.

### Flat, NBM and blockchain

| bucket | vCPUs | tool | best setup we ran | elapsed | CPU seconds | peak memory |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| flat, 13.9M | 2 | Daft | width 8 | 1,345 s | 133 | 2.8 GiB |
| | | DataChain | streaming text, range listing on | 107 s | 196 | 0.12 GiB |
| | | ps3 | prefix count 500 | 257 s | 471 | 2.8 GiB |
| | | rclone | forced walk, width 64 | killed after 1,428 s | 228 | 7.99 GiB (99.8 % of its limit) |
| | | s3p | width 100 | 280 s | 317 | 0.24 GiB |
| | | s7cmd | width 64, depth 4 | 1,293 s | 80 | 0.05 GiB |
| | | Swath | width 64 | 36 s ³ | 38 | 1.2 GiB |
| NBM, 66.4M | 8 | DataChain | streaming text, range listing on | 295 s | 845 | 0.12 GiB |
| | | s7cmd | width 64, depth 2 | 247 s | 526 | 0.28 GiB |
| | | Swath | width 64 | 100 s | 182 | 2.1 GiB |
| blockchain, 143M | 8 | DataChain | streaming text, range listing on | 645 s (599 to 648, three runs ⁴) | 1,816 to 1,955 | 0.13 GiB |
| | | rclone | forced walk, width 64 | 772 s | 4,458 | 2.3 GiB |
| | | Swath | width 64 | 249 s (244 to 264, three runs ⁴) | 410 to 456 | 2.1 GiB |
| blockchain, 143M | 2 | s3p | width 100 | 5,601 s | 6,891 | 0.33 GiB |
| | | s7cmd | width 64, depth 2 | 7,295 s | 1,283 | 0.05 GiB |

³ Too short for the replay server to grade its own timing.
⁴ The middle and range of two calibration runs and one measurement run per
tool; only one of three planned measurement blocks ran. One calibration run
of each tool used a 48-vCPU replay server (645 s for DataChain, 244 s for
Swath); the other runs used 16-vCPU servers.

### What is not conclusive

- **Runs too short to grade.** The replay server checks its own timing from
  samples ten seconds apart. The quickest runs ended before it had five:
  Swath's on FourCast, NARA and flat, and DataChain's, s3-fast-list's and
  s7cmd's on FourCast. Their counts are complete, but the server's timing
  on them is unchecked, and on FourCast it still recorded late answers
  during s3-fast-list's, s7cmd's and Swath's.
- **s7cmd on NBM and blockchain may not be at its best.** It ran there only
  at its default depth of 2. Depth 4 was the quicker setting on FourCast and
  the slower one on NARA, and it was not tried on the two largest buckets.
- **Blockchain mixes machine sizes.** s3p and s7cmd ran it with 2 vCPUs;
  DataChain, rclone and Swath with 8.
- **Flat ran with 2 vCPUs only.** DataChain and ps3 each averaged about
  1.83 of the two vCPUs there, so the machine may have held them back.
- **We chose every setup and tried few per tool.** Swath ran at widths 16
  and 64 only, s3p at 16 and 100, rclone's walk at 8 and 64, Daft at 8 and
  32, DataChain with its range listing on and off. No tool's maintainers
  picked a configuration. The harness set s3p's Node heap ceiling to 75 % of
  container memory and gave s7cmd a 15-second connect timeout and a raised
  file-descriptor limit, and Swath carries a constant tuned on FourCast.
- **The replay server missed its own timing check on some runs**, which
  means it answered some requests late. On FourCast it failed the check
  during rclone's width-64 runs and s7cmd's depth-2 runs at width 64, and
  missed it during Daft's width-32 runs, s5cmd's runs with shards, one of
  s7cmd's two depth-2 runs at width 16 and ps3's prefix-count-5000 revisit.
  On NARA with 2 vCPUs, at width 64, it missed it during both of s7cmd's
  depth-4 runs and failed it during two of four depth-2 runs. On NBM it
  missed it on Swath's run and failed it on DataChain's. Every one of these
  runs returned the full count.
- **On the flat bucket the walkers' requests are priced lower.** The replay
  server answers the requests Daft, rclone and s7cmd send there after a
  shorter fixed delay than the other tools' requests.

The [detail tables](docs/results-2026-12.md#the-rows-by-fixture) give the
supporting attempts, and each release's `attempts.jsonl` records elapsed
time for every run that has one, other settings included.

## A billion keys and more, on live S3

On 2026-12-18 Swath v0.6.0 listed five large public buckets on live S3,
once each, unsigned. Each run wrote one globally sorted Parquet dataset,
with all five fields, to the local disk of its own fresh Spot VM in GCP
`us-east1`: an `n4-highcpu-64`, with all 64 vCPUs and 128 GiB given to
Swath. Elapsed is the whole process, from start to exit, with the dataset
written. All five runs completed.

| bucket | keys returned | elapsed | peak memory |
| --- | ---: | ---: | ---: |
| `janelia-cosem-datasets` | 703,936,946 | 118 s | 5.6 GiB |
| `sentinel-cogs` | 1,099,953,764 | 207 s | 6.3 GiB |
| `its-live-data` | 1,952,292,277 | 370 s | 7.4 GiB |
| `usgs-lidar-public` | 1,985,569,312 | 329 s | 6.0 GiB |
| `elevation-tiles-prod` | 10,293,380,300 | 1,537 s | 8.5 GiB |

`elevation-tiles-prod` is a tile pyramid, not a flat bucket: eight top-level
folders, with tiles keyed by zoom level, column and row. This run returned
10,293,380,300 rows, and the 2026-09 run of the same bucket,
`swath.52ab9213be7b.s1`, returned 10,293,380,300. Two runs returning the
same count is not a key-by-key verification and does not show the bucket
was unchanged.

What is not conclusive:

- **Single runs.** Each figure is one run on one day, not an estimate of
  what another run would take.
- **Swath only.** No other tool has been run at this size in the study, so
  nothing here compares tools.
- **2,048 workers is tuning.** Swath's default is 64. The width comes from
  Swath's own published billion-key runs, and Varve builds Swath.
- **Only sorted Parquet ran.** Varve chose it knowing that Swath's own
  published measurements report longer times for compressed text output.
  Every elapsed time includes writing the dataset.
- **Counts are what the runs returned.** A public bucket that keeps changing
  has no reference count, and the listings were not kept, so none of these
  five listings was verified key by key.
- **Two runs met S3 throttling.** Swath's own run reports record throttled
  requests on `janelia-cosem-datasets` and `its-live-data` (the stage's
  [record](receipts/swath-live-scale-20261218/RECORD.md)).

The [release report](results/2026-12-live-scale/REPORT.md) has the attempts
and the disclosures. The September 2026 release listed the same buckets
with Swath's earlier Java implementation, writing compressed TSV
([September summary](docs/results-2026-09.md)). Those runs used a different
implementation and wrote different output, and they are not compared with
these.

## What is not tested

- **Key-by-key correctness.** Replay runs were checked against expected
  counts: a run "completed" if it exited cleanly and returned the expected
  number of keys. The live scale runs exited successfully and returned
  counts for which no reference exists. No listing was verified key by key,
  so a missing key offset by a duplicate would not show, and neither would
  wrong sizes, dates or ETags.
- **The recorded listings themselves.** Each replay bucket is a listing that
  one Swath run captured from the live bucket. A key that capture missed is
  missing for every tool, and Swath matching its own capture proves little.
  The one outside check is on FourCast: aws-cli's listings of the live bucket
  returned the same count as the capture, 4,081,170.
- **What a tool saw on the wire.** The replay server grades its own work
  against its deadlines. Nothing here measures the delay a client actually
  experienced.
- **Other tools on real S3.** In December, aws-cli, s3p and s7cmd listed
  FourCast on live S3, and only counts were compared. No other tool has
  listed the four larger replay buckets on live S3, and no tool but Swath
  has been run there at a billion keys.
- **Reproduction from public files.** The rows, commands and versions are
  published; the recorded listings and raw logs are not. You can audit the
  runs but not rerun them.

## Other limits

- **We chose every setting.** The reports disclose unequal settings,
  including a Swath constant tuned using FourCast. The rule choosing Swath
  and DataChain for the later blockchain stage was written after the NARA
  results were known.
- **Different tool versions and a different replay server from September.**
  The two sets of results are not comparable with each other.

## Go deeper

| You want | Go to |
| --- | --- |
| The detailed December findings and their supporting attempts | [`docs/results-2026-12.md`](docs/results-2026-12.md) |
| The September 2026 results, including its Java-era billion-key runs | [`docs/results-2026-09.md`](docs/results-2026-09.md) |
| One release in full | [2026-12 screen](results/2026-12-functional-screen/REPORT.md), [2026-12 NARA timed](results/2026-12-nara-timed/REPORT.md), [2026-12 blockchain](results/2026-12-blockchain-diagnostics/REPORT.md), [2026-12 scale extension](results/2026-12-scale-extension/REPORT.md), [2026-12 live scale](results/2026-12-live-scale/REPORT.md), [2026-09](results/2026-09-scale-diagnostics/REPORT.md) |
| The raw rows, and how to check a release yourself | [`results/README.md`](results/README.md) |
| How one tool lists, and how we ran it | [`tools/`](tools/README.md) |
| How the replay server works and where it is wrong | [`docs/instrument.md`](docs/instrument.md) |

[How this work came together](https://sagi.org/posts/how-i-built-swath/)
tells the story behind Swath and this study. It is background, not evidence.
