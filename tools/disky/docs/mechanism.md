# How disky lists

**Subject.** `disk-tree bulk-list -a` (the adaptive mode) at
[Open-Athena/disky](https://github.com/Open-Athena/disky) branch `cloud`,
commit `1e0b516a57c1eeac994ab158c1634f990333170f`, on S3. The planned mode
(without `-a`) is described only as context. Identity: [`../data/tool.json`](../data/tool.json).

**Evidence.** A reference such as claim `head-on-nonempty-range-start` names a
record in [`../data/claims.json`](../data/claims.json), which holds its source
anchors and, where there are any, the local observations under
[`../receipts/`](../receipts/). Unless a claim's qualification names an
observation, the behaviour below was read from source and not run. The
derivation, with every anchor inline, is [`../research/report.md`](../research/report.md).
Nothing here is a timing or a scale result.

## Requests

The adaptive path sends `ListObjectsV2` through boto3's paginator, with an
optional prefix, an optional `StartAfter` and continuation tokens, no
delimiter and no page size, and `HeadObject` on the start key of any range
whose start is not empty (claim `adaptive-request-shapes`). Every request is
signed: there is no anonymous mode (claim `no-anonymous-mode`). `-E` selects
an S3-compatible endpoint, `DT_S3_ADDRESSING_STYLE` the addressing style and
`-r` the region (claim `endpoint-and-addressing`).

**The HEAD.** S3's `StartAfter` excludes its key, and disky's ranges include
their start, so before listing a range that starts at a non-empty key it asks
for that key with `HeadObject`. A 200 answer becomes a one-row page built from
the HEAD response; an error coded `404` or `NoSuchKey` means absent; any
other error botocore raises, after its own retries, is raised on. The range
then lists after the key (claim
`head-on-nonempty-range-start`). That HEAD is sent for every donated range, a
prefixed run's seed range and each warm seed with a non-empty start (claim
`head-on-every-donated-range`).

Three consequences follow, each observed locally on a 6,031-object bucket:

- a final error other than 404 or `NoSuchKey` fails the range, which disky
  does not retry or requeue, and the run, which exits non-zero without
  `_SUCCESS.json` (claim
  `head-refusal-fails-the-run`); the study's replay server answers HEAD with
  405 (claim `replay-server-answers-head-405`);
- a 404 for a key that exists makes disky omit that object and still finish
  with a success marker (claim `false-404-omits-split-key-object`);
- a row built from a HEAD answer can code a STANDARD object's class as 0 where
  a list row codes it 1 (claim `head-row-storage-class-differs`).

## Dividing the key space

A cold run starts with one range: the whole bucket from an empty start, or a
prefix `P/` up to the next prefix after it (claim `single-seed-cold-start`).
disky turns a prefix into a folder, stripping slashes at both ends and adding
one (claim `prefix-made-a-folder`).

`-P` processes, started with `spawn`, each run `-w` threads, and each thread
pulls ranges from one shared queue. A thread lists its range with one
paginator and, after a non-empty page that does not cross its end, can
donate when two pages have passed since the range began or since its last
donation, it has kept a key, another thread is waiting, and a split key fits
strictly between its last key and its end: it queues the upper part of what
remains and keeps its paginator for the lower part (claim `donation-rule`).
`-P` × `-w` is the most ranges listed at once; with `-P 1` the threads run in
the command's own process. The one-row HEAD page counts as a page toward that gate
(claim `head-page-counts-toward-split-gate`). The idle count is read under a
lock, but the donation reserves nothing, so several owners can donate for one
idle thread.

Split keys are synthesized by code-point bisection, between the last key and
the end on a bounded range and at the first divergence of the range's first
and last keys on an unbounded one, capped by the ASCII class of the character
there; no request looks at the bucket's structure (claim
`split-keys-synthesized`). A split key can carry a supplementary-plane code
point and be longer than the key it came from (claim
`split-keys-unbounded-length`). S3 has no end bound, so a range lists until a
page crosses its end and drops the keys past it (claim
`range-end-trimmed-client-side`).

At `-P 1 -w 1` the one thread holding the range is never idle, so a cold
whole-bucket run never donates, sends no HEAD and is one continuation chain
(claim `serial-mode-sends-no-head`). The study's `serial` mode is that
configuration.

## Widths

`-P` defaults to `os.cpu_count()`, the host's processor count rather than a
container's quota, and `-w` to 3; the help text says to scale `-P` with cores
(claim `widths-default`). Neither is bounded below: `-P 0` falls back to the
default, and `-w 0` starts no thread and exits 0 with an empty listing and a
success marker (claim `zero-threads-false-success`). Upstream's help text
quotes per-process rates measured on its own infrastructure; they are
upstream's figures (claim `upstream-throughput-figures`), and the study has
timed nothing (claim `throughput-unverified`).

## Buffers and memory

Each thread hands its rows on once it holds at least 200,000, and hands on
the rest when a range ends, through a queue of at most `-w` frames; each
process writes a shard once it holds at least 1,000,000 rows and, at the
end, one more shard of the rows still buffered if there are any, so a process
that emits no rows writes no shard
(claim `shard-buffer-bounds-memory`). The run then reads every
shard back through DuckDB for its duplicate check. How peak memory grows with
the listing, `-P` and `-w` is unknown (claim `memory-scaling-unverified`).

## Output

Each process that emits rows writes `shard-<process>-<n>.parquet`; the parent writes
`_SUCCESS.json` last, with the bucket, the prefix as given, the object count
and every finished range as `[start, end, rows]`; an empty listing gets one
empty shard (claim `output-shards-and-marker`). The listing is piecewise
sorted (claim `output-piecewise-sorted`). Per object it keeps the key, size,
the ETag with its quotes and LastModified as a UTC timestamp (claim
`etag-quoted-in-version`). The storage class is coded with Google Cloud
Storage's table, so on S3 only STANDARD survives as 1 and every other class,
or none, is 0 (claim `storage-class-lossy`).

## Failure, checks and restarts

Each thread's boto3 client retries with botocore's adaptive mode, 10 retries
by default, for the requests botocore classes as retryable, `HeadObject`
included. A request botocore finally raises on ends its range, which disky
does not retry or requeue, and the run exits non-zero (claim
`retries-per-thread-client`).
Before writing the marker every run compares the row count with the distinct
key count and fails on a mismatch (claim `duplicate-check-closes-every-run`).
Nothing detects a missing key (claim `no-omission-check`). There is no resume;
over an existing output directory `-x` refuses, clears or reuses (claim
`exists-policy`). `--warm-from` seeds a run from a previous run's ranges
without checking its bucket or prefix
[SRC src/disk_tree/find/bulk_adaptive.py:549-561 @ 1e0b516](https://github.com/Open-Athena/disky/blob/1e0b516a57c1eeac994ab158c1634f990333170f/src/disk_tree/find/bulk_adaptive.py#L549-L561);
the study does not use it.

## The planned mode

Without `-a`, `bulk-list` discovers folders with a two-level delimiter listing
and packs them across processes, optionally cut by a prior listing's weights:
prefix discovery, a different family, which the study does not run (claim
`planned-mode-other-family`).

## Source-derived risks

- **Endpoints that do not answer HEAD as S3 does.** A refusal fails the run;
  a false 404 loses keys silently (claims `head-refusal-fails-the-run`,
  `false-404-omits-split-key-object`).
- **Permissions on AWS S3.** AWS documents that `HeadObject` needs
  `s3:GetObject`
  [DOC HeadObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html);
  a list-only credential may therefore fail a run once it splits. Not run.
- **A false success.** `-w 0` reports an empty listing as complete (claim
  `zero-threads-false-success`).
- **Key length.** Split keys near S3's 1,024-byte limit can exceed it (claim
  `split-keys-unbounded-length`).
- **Completeness at scale** is unverified (claim
  `completeness-at-scale-unverified`).
