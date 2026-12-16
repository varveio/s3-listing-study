# obstore

[obstore](https://github.com/developmentseed/obstore) is a Python library, bindings over the Rust `object_store` crate, that can list an S3 bucket as a stream of Python dictionaries (or Arrow batches); on S3 its listing is one `ListObjectsV2` continuation chain, each page requested only when the previous one has been consumed.
It is the upstream project published by Development Seed, not a fork; its listing engine is the separate Apache [`object_store`](https://github.com/apache/arrow-rs-object-store) crate, 0.14.2 in the official 0.12.1 wheel the study runs unmodified, through a small launcher of its own because the library has no command line.

> **Study status (2026-09-scale-diagnostics).** This tool's standing in the current release:
> No rows: obstore was registered after the release's campaigns ran.
> The release is diagnostic: no attempt in it carries `purpose = measurement`, so
> nothing here is a calibrated benchmark or a ranking. Report and data:
> [`results/2026-09-scale-diagnostics/REPORT.md`](../../results/2026-09-scale-diagnostics/REPORT.md).

## In the current release

The current release contains no obstore rows. No version of obstore ran in
it, in any mode, on any fixture, so the largest fixture attempted is none:
this entry did not exist when the release's campaigns ran. There is no setup
asymmetry to report.

Everything below this section is the groundwork layer: a source reading of the
pinned release and local observations of it.

## At a glance

| Question | Current answer |
| --- | --- |
| Tested subject | Upstream obstore `0.12.1` (release tag `py-v0.12.1`, commit `117240d`), unmodified: the cp311-abi3 manylinux x86_64 wheel PyPI publishes for that release, pinned by its SHA-256, with `typing-extensions` 4.16.0, both hash-locked; that the wheel was built from that commit is not verified. Its extension module reports `object_store` 0.14.2. Run through this study's launcher and adapter. Canonical record: [`data/tool.json`](data/tool.json). |
| Exercised coverage | Groundwork: the one adapter mode, `stream-jsonl`, ran locally against an S3 emulator (a 321-object bucket of awkward keys, unsigned and signed, five prefixes, and a bucket of keys the library cannot parse) and against the pinned Go replay server (fixtures of 2,048 and 3,000 objects and a 128-object prefix). Nothing ran on AWS S3 or on GCP Batch. Release: none (section above). |
| Correctness and verifier | No verifier verdict exists. Locally, normalized keys matched the fixture keys one for one where the library leaves keys unchanged. |
| Smoke observation | Groundwork, one local run: the replay server counted 3 requests in all, each a 2xx page request, for a 2,048-object listing that the adapter normalized to 2,048 rows. A single local observation, not study smoke, not a receipt and not a benchmark result. |
| Results | No benchmark or comparative result exists for obstore. |

## How it works

`obstore.list` drives a single chain of `ListObjectsV2` requests linked by
continuation tokens; the next page is requested only when Python asks past the
current one, so there is at most one request in flight and no setting that
widens the listing. Each page is parsed whole, every key passes through
`object_store`'s path parser, and rows reach Python in chunks of 50 by
default. Nothing accumulates across pages unless the caller keeps it; there is
no checkpoint or resume. Full account: [`docs/mechanism.md`](docs/mechanism.md).

## Modes and study coverage

| Mode | Upstream purpose | What this study exercised |
| --- | --- | --- |
| `stream-jsonl` | `obstore.list(store, prefix)`, iterated synchronously; the launcher writes each row as one JSON line. | Groundwork: emulator and replay runs above. Default mode for plans. Release: none. |
| Arrow batches (`return_arrow=True`) | The same listing as Arrow record batches. | Not offered; needs a further pinned dependency and an owner decision. |
| `collect()` | The whole listing in memory at once. | Not offered. |
| Async iteration, `list_with_delimiter`, offset listing | Async consumption, one directory level, listing from a start key. | Not exercised in either layer. |

How the study builds and invokes it, and what each observation showed:
[`docs/running.md`](docs/running.md).

## What we learned

Claim IDs resolve in [`data/claims.json`](data/claims.json).

- **The listing is one serial chain.** One `ListObjectsV2` chain, one request
  in flight, no concurrency setting; on the replay server the mode asked for
  one request per 1,000 objects, rounded up, every one a plain page request,
  in each of its three completed local listings.
  [`One continuation chain`](docs/mechanism.md#one-continuation-chain)
  · `list-is-one-serial-chain`, `replay-pages-only`

- **It can be run unsigned against a custom endpoint.** Without signing it
  sends no `Authorization` header, and path-style requests to an `http`
  endpoint work with one client option; it sends no bucket probe or object
  request.
  [`The request`](docs/mechanism.md#the-request)
  · `skip-signature-is-unsigned`, `custom-endpoint-path-style`,
  `no-probe-requests`

- **Keys can be rewritten when they begin or end with `/`.** One leading and
  one trailing slash are removed without error, so `a/` is listed as `a`, and
  a bucket holding both lists two rows named `a`.
  [`Keys pass through a path parser`](docs/mechanism.md#keys-pass-through-a-path-parser)
  · `path-parse-strips-slashes`

- **One unparseable key ends the listing.** A key with an empty segment, a
  `.` or `..` segment, or a control character fails its whole page with
  `InvalidPathError`; that page is not delivered, nor is the unfinished
  chunk of earlier rows the error interrupts, and iterating again afterwards
  looks like a clean end.
  [`Keys pass through a path parser`](docs/mechanism.md#keys-pass-through-a-path-parser)
  · `bad-key-ends-listing`, `stream-ends-cleanly-after-error`

- **Storage class is not available.** Rows carry key, size, ETag and
  modification time only.
  [`What a row carries`](docs/mechanism.md#what-a-row-carries)
  · `fields-are-key-size-etag-mtime`

## Limitations and open questions

### Tool risks (source-derived)

- A truncated page that omits its continuation token ends the listing as if
  complete (`termination-reads-token-only`); whether a `2xx` error body would
  too is untried (`error-body-in-2xx-unchecked`).
- Listing errors arrive as `GenericError` at `object_store` 0.14.2, a missing
  bucket included (`list-errors-are-generic`); later `object_store` releases
  map them to typed errors, which this subject does not include.
- The ranked list is in
  [`docs/mechanism.md`](docs/mechanism.md#source-derived-risks).

### Unverified claims

Two propositions are recorded `unverified`: behaviour at millions of keys
(`behaviour-at-scale`) and the `2xx` error-body case above.

### Harness and verifier blockers

- The adapter cannot restore keys the library rewrote, and refuses the empty
  key a listed `/` would become.
  [`docs/running.md`](docs/running.md#what-the-normaliser-accepts-and-refuses)
- A prefix must be slash-terminated and a path the library parses unchanged;
  any other prefix is refused.
  [`docs/running.md`](docs/running.md#the-adapter-and-the-harness)

### Coverage gaps and benchmark questions

- Nothing has run on AWS S3, on GCP Batch or at scale, and retries were not
  deliberately exercised (none appeared in the observed request totals). The
  emulator and Go replay listings ran under a 2 GiB container limit (the stub
  capture under none); peak memory and how close any run came to the limit
  were not measured, and memory pressure was not deliberately tested. No
  verifier has produced a verdict.
- The 2026-12 replay screen places obstore in the serial class, on the first
  rung only; its addendum plan has not run.
  [`docs/running.md`](docs/running.md#on-the-replay-instrument)

## Navigate this directory

| If you want to… | Go to… |
| --- | --- |
| Understand how obstore lists, holds, emits and fails | [`docs/mechanism.md`](docs/mechanism.md) |
| See how the study builds, runs and checks it, and what was observed | [`docs/running.md`](docs/running.md) |
| Inspect the canonical identity and every claim with its evidence | [`data/tool.json`](data/tool.json) and [`data/claims.json`](data/claims.json) |
| Read the source research and the onboarding checklist it led to | [`research/`](research/report.md) |
| Integrate the subject with the shared harness | [`adapter/`](adapter/) |
| Inspect the pinned wheels, the lock, the launcher and the build facts | [`build/`](build/) |
| Inspect the build, emulator and replay observations | [`receipts/`](receipts/observations-v0.12.1/) |

## Provenance

This entry has no inherited layer. Its claims come from reading the source at
obstore `117240d` and `object_store` `279572e`
([`research/report.md`](research/report.md)); that reading is
**not a run record**. Separately, the pinned wheel was run in local observations
([`receipts/`](receipts/observations-v0.12.1/)), which some claims cite as
further evidence. The launcher is study code; obstore's own documentation and
upstream comparisons were not used as evidence of behaviour.

## Evidence boundary

`supported` claims rest on source at the pinned commits, on bounded local
observations, or on both (`replay-pages-only` rests on an observation alone);
none is `confirmed`, because confirming takes a
committed run record of this exact build and none exists. The local
observations show what emulator and local replay runs produced and are not
receipts. `unverified` means nobody ran it. There is no smoke run against a
public bucket, no verifier verdict and no benchmark for obstore.
