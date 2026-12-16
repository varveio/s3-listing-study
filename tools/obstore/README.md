# obstore

Research-only candidate: Python bindings to Rust `object_store`, with a direct
streaming metadata-list API. No obstore subject has been executed or benchmarked
for this proposal. This directory is not a runnable capsule and is absent from
the published diagnostic release.

The proposed released subject is **0.12.1** (`py-v0.12.1`), source commit
`117240db630f181da49bc5297bb23ef3dece2b2b`, released October 27, 2026, with
its listing dependency `object_store` locked at **0.14.2**. As checked on
2026-12-16, that is the latest release on GitHub and PyPI. Upstream main has
moved past it without touching the list path, and `object_store` 0.14.3 has
not been adopted. The October entry's 0.12.0 pin is superseded; the
[report](research/report.md#identity-and-scope) records that history.

[The source report](research/report.md) covers the exact API, the single
demand-driven `ListObjectsV2` chain, path-segment prefixes, how returned keys
are parsed and when one bad key ends a listing, retry and error defaults,
authentication and endpoints, knobs and which of them do nothing, and what a
future `object_store` bump would change. Those are source findings, **not a run
record**. Completeness, throughput, memory at scale and endpoint compatibility
remain unverified by this study. The only local action beyond reading was
installing the published wheel to read its signatures and embedded dependency
version.

[The continuation checklist](research/onboarding.md) maps the proposed adapter
modes and launcher, the five-field normalization, the pinned wheel closure and
every registration point on `main` for a future authorized capsule step.
Research readiness is not runtime qualification.

Obstore is worth onboarding as an S3 library candidate because it exposes
native metadata iteration and Arrow batches without a catalog write, adding a
Python-over-Rust library boundary alongside the CLI listers. Varve maintains
this study and builds Swath; that affiliation grants Swath no different
evidence standard.
