# DataChain

Research-only candidate: [DataChain](https://github.com/datachain-ai/datachain), a
Python data library whose `dc.list_storage()` streams a bucket listing and whose
`dc.read_storage()` writes or reuses a saved catalog snapshot. Both use one
engine in which key-range splitting is enabled by default where supported;
whether a listing actually splits depends on its length and on eligible split
points, and page fetches may go to child processes. No DataChain
subject has been installed into the toolbox, executed or benchmarked by this
study; this directory is not a runnable capsule and is absent from the published
diagnostic release.

The researched subject is release **0.63.4** (GitHub release 2026-12-14), commit
`8b7e92333caeedf6bdb4ba45c1d9b9382fcf0257`, PyPI wheel sha256
`301956c608e3f96a6aed2740aefc6335e5ea06a3e5f8440ceb97557047912995`. Upstream
ships no lockfile; on 2026-12-16 its listing dependencies resolved to s3fs
2026.9.0, aiobotocore 3.10.0 and botocore 1.43.117.

[The source report](research/report.md) explains the two entry points, which S3
list API each setting selects, the key-range engine and the guards that detect
some faults, retries and timeouts, which keys it drops, what changed since the
October entry on release 0.60.0, and which topics are left to the capsule step. Those are source findings,
**not a run record**. Completeness, throughput and memory at scale remain
unverified by this study. Upstream's published comparisons, including those that
name Swath, are recorded there as dated upstream claims.

[The continuation checklist](research/onboarding.md) proposes the capsule's modes,
invocations, output normalisation, build and registration points, and the gates
before any run. Research readiness is not runtime qualification.

Varve maintains this study and builds Swath; that affiliation grants Swath no
different evidence standard.
