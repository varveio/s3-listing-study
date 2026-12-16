# disky

disky is a research candidate. It has not been installed in a study image,
run, or benchmarked. This directory is not a runnable capsule, and disky does
not appear in the published diagnostic release.

[disky](https://github.com/Open-Athena/disky) analyses storage usage. It
lists a bucket, aggregates the listing per path, and serves a treemap site over
the result. The study's candidate is its first step on its own:
`disk-tree bulk-list -a`, an adaptive range-splitting lister. It writes one
Parquet row per object, with key, size, ETag and last-modified time. The
command is Python, uses boto3, and lists any S3-compatible endpoint given with
`-E`.

**Pinned source.** The lister has no release. The entry pins branch `cloud`
at commit `1e0b516a57c1eeac994ab158c1634f990333170f` (2026-12-15). Its locked
S3 client is boto3/botocore 1.43.75. The project was formerly
`runsascoded/disk-tree`, and its command still carries that name. There is no
LICENSE file; `pyproject.toml` declares Apache-2.0.

**How it lists, from source.**

- The whole scope starts as one key range.
- After each page, a worker that is at least two pages into its range, and
  that sees an idle peer, hands the upper half of what remains to a shared
  queue. It keeps its own continuation token.
- The split keys are synthesized by code-point bisection.
- S3's `StartAfter` is exclusive, so every new range first issues a
  `HeadObject` on its start key.
- A run ends with a duplicate-key check.
- A previous run's ranges can seed the next one.

This places disky in the study's speculative range-splitting family, beside
S3P and Swath. The [source report](research/report.md) gives the mechanism with
anchors at the pinned commit, the knobs, the output fields, the default
planned mode, and upstream's own dated performance figures, which the report
quotes and does not adopt. All of that comes from reading source; none of it is
a run record. Completeness, throughput and memory at scale are unverified by
this study.

**Varve and Swath.** Varve maintains this study and builds Swath, whose engine
shares disky's broad shape: one root range, owner-side splits on idle demand,
synthesized split keys, and a warm start. The report compares the two
mechanisms using public Swath v0.6.0 source only. It holds both sides to the
same evidence rule and ranks nothing. disky's repository does not mention
Swath.

**Before a capsule.** The [onboarding checklist](research/onboarding.md) maps
the capsule step. It sets out the one real obstacle as an owner decision: the
per-range `HeadObject`. The study's replay server serves `ListObjectsV2` only,
and on live S3 the credential would need `s3:GetObject` as well as
`s3:ListBucket`. disky also has no anonymous mode, and its storage-class field
records only "STANDARD or not". Research readiness is not runtime
qualification.
