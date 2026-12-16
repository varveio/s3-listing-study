# disky

disky is a research candidate. It has not been installed in a study image,
run, or benchmarked. This directory is not a runnable capsule, and disky does
not appear in the published diagnostic release.

[disky](https://github.com/Open-Athena/disky) analyses storage usage. It
lists a bucket, aggregates the listing per path, and serves a treemap site over
the result. The study's candidate is its first step on its own:
`disk-tree bulk-list -a`, an adaptive range-splitting lister. It writes one
Parquet row per listed object, with key, size, ETag and last-modified time.
The command is Python, uses boto3, and takes an S3-compatible endpoint with
`-E`.

**Pinned source.** The lister has no release. The entry pins branch `cloud`
at commit `1e0b516a57c1eeac994ab158c1634f990333170f` (2026-12-15). Its locked
S3 client is boto3/botocore 1.43.75. The project was formerly
`runsascoded/disk-tree`, and its command still carries that name. There is no
LICENSE file; `pyproject.toml` declares Apache-2.0.

**How it lists, from source.**

- On a cold run the scope starts as one key range.
- After a page, a worker that has read at least two pages since its range
  started, or since its own last donation, and that sees an idle peer, puts
  the upper part of what remains on a shared queue. It keeps its paginator for the lower part, so it
  does not open a new chain for it.
- The split keys are synthesized by code-point bisection.
- S3's `StartAfter` is exclusive, so a range whose start key is not empty
  first issues a `HeadObject` on that key. A cold whole-bucket run's first
  range starts empty and sends none.
- A run ends with a duplicate-key check.
- A previous run's ranges can seed the next one.

This places disky in the study's speculative range-splitting family, beside
S3P and Swath. The [source report](research/report.md) gives the mechanism with
anchors at the pinned commit, the knobs, the output fields, the default
planned mode, and upstream's own dated performance figures, which the report
quotes and does not adopt. All of that comes from reading source; none of it is
a run record. Completeness, throughput and memory at scale are unverified by
this study.

**Varve and Swath.** Varve maintains this study and builds Swath. Both engines
split a range on the owner's side when a worker is idle, both can synthesize
split keys, and both can warm-start from a previous listing; they differ in
most details. The report compares the two mechanisms from public Swath v0.6.0
source, scoped to each tool's default S3 range listing, holds both to the same
evidence rule, names each side's costs, and ranks nothing. disky's repository
does not mention Swath.

**Before a capsule.** The [onboarding checklist](research/onboarding.md) maps
the capsule step. It sets out the one real obstacle as an owner decision: the
`HeadObject` on non-empty range starts. The study's replay server serves
`ListObjectsV2` only, and on live S3 the credential would need `s3:GetObject`
as well as `s3:ListBucket`. disky also has no anonymous mode, and its
storage-class field records only "STANDARD or not". Research readiness is not
runtime qualification.
