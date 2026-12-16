# Daft

Daft is a data engine whose public metadata-only file discovery,
`daft.from_glob_path`, lists a bucket as a DataFrame of paths and sizes without
reading object contents. That makes it a plausible S3 listing subject; the
engine's analytics and data readers are a different workload.

**Research candidate only, checked 2026-12-16** (first prepared 2026-10-15). No
Daft subject was executed, installed, built or benchmarked for this entry.
There is no runnable capsule, build registration, adapter, qualification
receipt or result, and Daft has no rows in `2026-09-scale-diagnostics`; that
release remains diagnostic and supplies no Daft ranking.

The proposed subject is the latest stable release, **v0.7.26** (commit
`aad22b926e340b09449b4bcc61d95d9964473d31`, 2026-10-06), as its official
manylinux x86_64 wheel, which resolves `aws-sdk-s3` 1.124.0. The pre-release
v0.8.0-rc.1 and `main` are unreleased; the [source report](research/report.md)
describes what they change in a separate, dated section, and neither replaces
the pin.

What the pinned source shows (mechanisms and risks, not observations):

- **Directory walk with a serial fallback.** `s3://bucket/**` lists each
  directory with `delimiter=/` in its own task, buffering the directory's
  listing before emitting it. Once a directory shows more child prefixes than a
  shrinking share of 1,024, that buffer is discarded and the directory's whole
  subtree is listed as one flat, serial page chain. A flat bucket is a single
  serial delimiter chain, buffered in full.
- **Two of the five fields.** The emitted rows carry a full `s3://` path and an
  optional size; ETag, modification time and storage class are dropped. Zero-byte `/`
  markers and Spark/Databricks marker names (case-insensitive) are filtered out, so
  a complete glob is not an unfiltered inventory.
- **An ignored knob.** `iter_rows`, `to_arrow_iter` and `iter_partitions`
  accept `results_buffer_size`, but the native runner drops it unread.
- **A possible non-terminating walk.** For a key such as `a//b`, or a key
  starting with `/`, the walk can revisit the same prefix with no exit in the
  code when the delimiter walk reaches that level without an earlier flat
  fallback and the level holds a single child prefix; with more siblings it
  repeats work and then falls back. This is derived from source and has not
  been reproduced.
- **Defaults a capsule must state.** Retry mode defaults to adaptive, and
  the resolved SDK runtime has an adaptive-limiter defect that upstream fixed in
  a later SDK release; `import daft` and each query attempt best-effort
  telemetry unless opted out. If listing a missing bucket returns a modeled
  `NoSuchBucket`, the scan would by source yield zero rows and warnings rather
  than an error.

The [source report](research/report.md) carries the anchors, the knob table and
the unreleased-changes section. The [onboarding checklist](research/onboarding.md)
maps the runnable-capsule work for a later, separately authorized session.

Varve maintains this study and builds Swath. The same evidence rules apply to
Daft and Swath. This source research is **not a run record**; a runnable capsule
needs separately authorized implementation, execution and independent review
through the [onboarding workflow](../../docs/operating/tool-onboarding.md).
