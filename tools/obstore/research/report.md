# obstore listing: source research and onboarding proposal

First read 2026-10-15 at obstore 0.12.0; re-derived against **0.12.1** on
2026-12-16 with every anchor re-checked at the new commits. This is **not a run
record**. No subject execution, Docker build, harness integration or cloud run
was performed. All behavioral descriptions below are source contracts or
upstream reports; study observations of runtime behavior remain unverified.
The one local action beyond reading was installing the published 0.12.1 wheel
into a scratch virtual environment to read its signatures and embedded
dependency-version constants (see [Identity](#identity-and-scope)); nothing was
listed.

Source anchors are bracketed `SRC path:lines @ commit` labels, the form the
repository's `check-source-anchors --markdown` gate reads, each linking to the
same lines.
Two commits are cited: obstore `117240d` and the Rust `object_store` dependency
`279572e`; three labels cite `object_store` 0.14.3 at `f6b63d9` to show what a
future bump would change.

## Identity and scope

| Item | Value |
| --- | --- |
| Subject | obstore **0.12.1**, tag [`py-v0.12.1`](https://github.com/developmentseed/obstore/releases/tag/py-v0.12.1), commit `117240db630f181da49bc5297bb23ef3dece2b2b`, GitHub release published 2026-10-27 22:22:43 UTC |
| Latest release, checked 2026-12-16 | `py-v0.12.1` on GitHub releases and `0.12.1` on PyPI |
| Listing dependency | Rust `object_store` **0.14.2**, crates.io checksum `f1796bc93603f78c5760a69f2d58badc9618d22adade0a95385bb2adbae4eb94`; upstream tag `v0.14.2` = `279572ea60f3a7a6e5237e066a6f4a35eee611e0` |
| Binding layer | `pyo3-object_store` 0.13.0, a path dependency built from the same obstore tree |
| Official wheel (x86_64 Linux) | `obstore-0.12.1-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`, sha256 `d31b255aec88d37636d374a651f5efc684c89716ab64dea6ac89d75801933af2` |
| Source distribution | `obstore-0.12.1.tar.gz`, sha256 `80549c9ea5478fd5d5bd75a3c9178841c7108a76d8139db05407a25a55a6a476` |
| Python | `requires-python >=3.11`; one runtime dependency, `typing-extensions` below Python 3.13 (PyPI metadata) |

**What 0.12.1 changed against 0.12.0.** Three commits
([compare](https://github.com/developmentseed/obstore/compare/py-v0.12.0...py-v0.12.1)):
[#807](https://github.com/developmentseed/obstore/pull/807) stops the
store-prefix wrapper from discarding `version` in metadata,
[#803](https://github.com/developmentseed/obstore/pull/803) bumps `rustls-webpki`
in the lockfile, and the last prepares the release. `obstore/src/list.rs`,
`_list.pyi`, `_aws.pyi` and `pyo3-object_store/src/path.rs` are byte-identical
across the two tags, and `Cargo.lock` resolves `object_store` 0.14.2 at both.
#807 does sit on the list path: the wrapper's `strip_meta` now passes the inner
`version` through
[SRC pyo3-object_store/src/prefix.rs:116-125 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/pyo3-object_store/src/prefix.rs#L116-L125).
For S3 listing that changes nothing, because the dependency already sets
`version` to null for every listed object (see [Output](#output-and-fields)).

**Upstream main, checked 2026-12-16.** `main` is `6b9d8d7` (2026-12-15), 18
commits past 0.12.1. None touches `obstore/src/list.rs`, `_list.pyi` or the
locked `object_store` version. The main-only changes near this subject are S3
dual-stack hostnames in `S3Store.from_url`
([#826](https://github.com/developmentseed/obstore/pull/826)) and type-hint
additions for existing client and S3 config keys
([#827](https://github.com/developmentseed/obstore/pull/827)); both are
**unreleased**. The changelog's Unreleased section is empty and no
release-preparation pull request is open, so nothing indicates an imminent
release (inferred from those two facts only).

**Which `object_store` source the pinned build compiles.** The workspace
manifest asks for `object_store` `0.14.0` (that is, `^0.14`) with the `aws`,
`azure`, `gcp` and `http` features
[SRC Cargo.toml:29-34 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/Cargo.toml#L29-L34),
and the lockfile resolves 0.14.2 from the crates.io registry
[SRC Cargo.lock:1424-1427 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/Cargo.lock#L1424-L1427).
The manifest's leading comment still says `object_store` must be patched from
git to export a list stream
[SRC Cargo.toml:3-10 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/Cargo.toml#L3-L10);
that comment is stale. No manifest in the tree has a `[patch]` section, and the
only `git+` source in `Cargo.lock` is `pyo3-file` (Python file-object
wrapping, not on the list path). The crates.io `object_store-0.14.2.crate`
archive, downloaded 2026-12-16, has a sha256 equal to the lockfile checksum,
and its `src/` tree is byte-identical (`diff -r`) to `src/` at tag `v0.14.2`;
so the dependency anchors below describe the exact source the lockfile selects.
(The archive carries no `.cargo_vcs_info.json`; the commit equivalence rests on
that tree comparison.)

**What the published wheel says about itself.** The build script reads the
lockfile and compiles the resolved `object_store` version and source into the
extension module
[SRC obstore/build.rs:7-16 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/build.rs#L7-L16);
[SRC obstore/src/lib.rs:20-22,50-52 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/lib.rs#L20-L52).
The checksum-verified cp311-abi3 wheel above, installed locally with no
listing performed, reports `_object_store_version` `0.14.2` and
`_object_store_source` `registry+https://github.com/rust-lang/crates.io-index`
(local wheel inspection, 2026-12-16). That identifies the lock entry the wheel
build saw. It is not a byte-level provenance proof of the compiled code; wheels
are built by maturin without `--locked`
[SRC .github/workflows/wheels.yml:66-70 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/.github/workflows/wheels.yml#L66-L70).

**`object_store` 0.14.3 is not in the subject.** Upstream tagged `v0.14.3`
(`f6b63d9`) on 2026-12-09 and published it to crates.io on 2026-12-13. obstore
has adopted it neither in 0.12.1 nor on main; its upstream-tracking issue
[#823](https://github.com/developmentseed/obstore/issues/823) still records
0.14.2 as the latest release. [What a bump would change](#what-object_store-0143-would-change)
is listed separately below.

**History of this entry.** The October entry pinned `py-v0.12.0`
(`bbf158a79dca6ee61f78b8f0d218dbda591bfe40`), a tag that had moved once on
release day from `abe772d` by a workflow-only commit
([#800](https://github.com/developmentseed/obstore/pull/800)). This refresh
supersedes that pin; nothing below depends on either 0.12.0 commit.

Obstore is in scope as a potential current-object S3 metadata lister. It also
supports other backends; this proposal does not expand the study to them.

## Public API

The [Python contract][list-pyi] and [Rust binding][list-rs-fn]
([SRC obstore/python/obstore/_list.pyi:171-270 @ 117240d][list-pyi];
[SRC obstore/src/list.rs:350-382 @ 117240d][list-rs-fn]) give this signature,
which the installed wheel reports identically:

[list-pyi]: https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/python/obstore/_list.pyi#L171-L270
[list-rs-fn]: https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L350-L382

```python
obstore.list(store, prefix=None, *, offset=None, chunk_size=50, return_arrow=False)
```

It returns a `ListStream`: synchronous or asynchronous iteration yields chunks
of metadata dictionaries, or Arrow record batches with `return_arrow=True`.
`chunk_size` is Python emission batch size, not a request-page size or
network-concurrency setting. `collect()` and `collect_async()` collect all
remaining rows into one result and ignore `chunk_size`. The Python contract
states that ordering is not guaranteed.

`list_with_delimiter(store, prefix=None, *, return_arrow=False)` and its async
counterpart return one directory level of objects and common prefixes; the
dependency collects every page of that level before returning
[SRC src/client/list.rs:112-131 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/list.rs#L112-L131).
It is neither streaming nor recursive.

The S3 constructor contract
[SRC obstore/python/obstore/_store/_aws.pyi:558-596 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/python/obstore/_store/_aws.pyi#L558-L596)
is:

```python
S3Store(bucket=None, *, prefix=None, config=None, client_options=None,
        retry_config=None, credential_provider=None, **kwargs)
S3Store.from_url(url, *, config=None, client_options=None,
                 retry_config=None, credential_provider=None, **kwargs)
```

`kwargs` accepts the typed S3 configuration fields. Every S3 store wraps the
dependency's `AmazonS3` in a `MaybePrefixedStore`
[SRC pyo3-object_store/src/aws/store.rs:65-67,98,130 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/pyo3-object_store/src/aws/store.rs#L65-L130);
a store prefix (or a URL path given to `from_url`) is prepended to request
prefixes and stripped from returned paths
[SRC pyo3-object_store/src/prefix.rs:161-180 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/pyo3-object_store/src/prefix.rs#L161-L180).
A full-key output contract should use an unprefixed bucket store so the adapter
never has to reverse that stripping.

This hypothetical example has **not been executed**; it is an API sketch, not
a tested command or harness adapter:

```python
import json
import obstore
from obstore.store import S3Store

store = S3Store("example-bucket", region="us-east-1", skip_signature=True)
for batch in obstore.list(store, prefix="example-folder", chunk_size=1000):
    for row in batch:
        print(json.dumps({
            "key": row["path"], "size": row["size"],
            "etag": row["e_tag"],
            "last_modified": row["last_modified"].isoformat(),
        }, ensure_ascii=True))
```

For a whole bucket, omit `prefix`. `example-folder` means a directory segment,
not a literal S3 string prefix such as the start of a filename.

## S3 request mechanism

**Entry.** `obstore.list` constructs one stream, `list()` or, when `offset` is
given, `list_with_offset()`, detached from the Python interpreter while doing so
[SRC obstore/src/list.rs:372-381 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L372-L381).
`AmazonS3::list` delegates to the shared list client
[SRC src/aws/mod.rs:379-381 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/mod.rs#L379-L381).

**One pagination chain, demand-driven.** The list client appends `/` to a
non-empty prefix and drives a single continuation-token chain
[SRC src/client/list.rs:63-99 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/list.rs#L63-L99).
That chain is a `stream::unfold`: the request for page *n+1* is issued only when
the consumer polls past page *n*, and pagination ends when the response carries
no continuation token or an empty one
[SRC src/client/pagination.rs:38-80 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/pagination.rs#L38-L80).
So a stream has at most one list request in flight, no prefetch, and the
network waits while Python consumes a chunk. There is no range splitting,
recursive prefix discovery or concurrency knob on this path. Async iteration
does not create independent chains: every `__next__`, `__anext__` and `collect`
locks the same stream mutex
[SRC obstore/src/list.rs:76-95,146-152,198-202 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L76-L202).
(The lack of overlap is source-derived structure; its timing cost is unmeasured.)

**The request.** `list_request` issues `GET` on the bucket endpoint with
`list-type=2`, optional `continuation-token`, `prefix`, `start-after` and
`max-keys`, and `delimiter` only for `list_with_delimiter`
[SRC src/aws/client.rs:978-1044 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/client.rs#L978-L1044).
This is current-object `ListObjectsV2`, not `ListObjectVersions`. Three
consequences:

- **Page size is the server default.** `list()` builds `PaginatedListOptions`
  with `max_keys: None`
  [SRC src/client/list.rs:80-85 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/list.rs#L80-L85);
  [SRC src/list.rs:25-42 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/list.rs#L25-L42),
  and no obstore Python API exposes `max-keys`.
- **No `encoding-type=url`.** Keys arrive as raw XML text. AWS's
  [ListObjectsV2 reference](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html)
  recommends URL encoding for keys containing characters XML 1.0 cannot carry;
  how this client fares with such a key is unverified.
- **No per-object enrichment.** The response is parsed in one go after the
  whole body is read; there is no HEAD or GET per object.

**Termination reads only the token.** `ListResponse` deserializes `Contents`,
`CommonPrefixes` and `NextContinuationToken`, each defaulted when absent, and
has no `IsTruncated` field
[SRC src/client/s3.rs:26-35 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/s3.rs#L26-L35).
A truncated page that omitted its token would end the listing as if complete.
Inferred, unverified: if the XML deserializer accepts a 2xx body of a different
shape (an `<Error>` document), it would likewise parse as an empty final page,
because list requests do not opt into the client's error-in-2xx-body check
[SRC src/client/retry.rs:357-364 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/retry.rs#L357-L364).
Whether that can occur against S3 or the replay server is an open question for
qualification, not a finding.

**S3 Express.** For directory buckets `list_with_offset` cannot send
`start-after`; it lists everything under the prefix and filters on the client
[SRC src/aws/mod.rs:383-399 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/mod.rs#L383-L399).

## Output and fields

The binding emits five keys per object, `path`, `last_modified`, `size`,
`e_tag` and `version`
[SRC obstore/src/list.rs:42-58 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L42-L58);
the Arrow form has the same columns (`path` Utf8, `last_modified`
timestamp(µs, UTC), `size` UInt64, nullable `e_tag` and `version`)
[SRC obstore/src/list.rs:259-300 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L259-L300).
The S3 response type parses only `Key`, `Size`, `LastModified` and `ETag`, and
conversion sets `version: None` for every listed object
[SRC src/client/s3.rs:67-89 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/s3.rs#L67-L89).
Against the study's five-field contract:

| Contract field | obstore source | Note |
| --- | --- | --- |
| key | `path` | After `Path::parse`; not always the raw key (below) |
| size | `size` | Required in the response |
| etag | `e_tag` | Passed through as delivered; S3 quotes it, so the normalizer unquotes |
| mtime | `last_modified` | UTC; contract wants whole seconds |
| storage_class | — | Not parsed; always unexposed |

`version` is structurally present but always null on this path, and the list
API has no all-versions switch. Null `e_tag` must stay null in output.

## Prefixes, unusual keys and what is dropped

Prefix matching is by path segment: `foo/bar` includes `foo/bar/x` and
descendants, not `foo/bar_baz/x`. Python prefix and offset arguments are
themselves parsed with `Path::parse`, raising `ValueError` when they cannot be
[SRC pyo3-object_store/src/path.rs:11-19 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/pyo3-object_store/src/path.rs#L11-L19).
An offset restricts the starting position; it is not an upper bound and cannot
by itself define a bounded partition.

Every returned key goes through `Path::parse`
[SRC src/client/s3.rs:77-89 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/s3.rs#L77-L89),
which strips one leading and one trailing `/` and rejects empty interior
segments, `.`/`..` segments and segments containing ASCII control characters
[SRC src/path/mod.rs:178-202 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/path/mod.rs#L178-L202);
[SRC src/path/parts.rs:54-75 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/path/parts.rs#L54-L75).
Source-derived consequences, none observed by this study:

- **Identity changes without error.** A key `a/b/` is emitted as `a/b` and can
  collide with a real `a/b`; a folder-marker object is emitted under its
  slash-less name, not dropped; a key `/` becomes the empty path.
- **One bad key fails a whole page and ends the listing.** Page conversion
  collects every object's conversion into a single `Result`
  [SRC src/client/s3.rs:37-58 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/s3.rs#L37-L58),
  so a key like `a//b`, `a/./b` or one holding a control character discards
  that entire page, and after any error the pagination state is `Done`
  [SRC src/client/pagination.rs:67-70 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/pagination.rs#L67-L70).
- **The binding drops the partial chunk with the error.** `next_stream` returns
  the error and discards rows already gathered toward the current chunk
  [SRC obstore/src/list.rs:146-196 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L146-L196).
  The stream is fused, so a consumer that catches the exception and keeps
  iterating would next see ordinary exhaustion (inferred from the fuse and the
  `Done` state; to be checked in qualification). An adapter must treat any
  exception as a failed attempt and never treat a later clean stop as
  completion.

Upstream [#429](https://github.com/developmentseed/obstore/issues/429)
("Empty segment in path error", still open on 2026-12-16) reports exactly that
failure class, with an S3 example among its comments; it is an upstream report,
not reproduced here.

Unicode keys pass through as UTF-8 strings; that is not a measured round-trip
guarantee. Literal percent sequences and canonically equivalent Unicode keys
still need byte-exact fixtures.

## Memory, concurrency and interruption

The sync `__next__` blocks on the shared Tokio runtime with the interpreter
detached; `__anext__` returns a Python awaitable over the same stream
[SRC obstore/src/list.rs:107-137 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L107-L137).
In streaming mode the live metadata is about one response page (the whole body
is read into memory, then deserialized) plus up to `chunk_size` converted rows
plus whatever the consumer retains. `collect_stream` instead appends until
exhaustion, so it grows with listing size
[SRC obstore/src/list.rs:198-220 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L198-L220).
Arrow conversion does not make collection bounded. No peak RSS has been
measured.

There is no checkpoint or resume. `offset` (`start-after`, exclusive) can
restart from a known key, but emitted paths are post-`Path::parse`, so resuming
from the last emitted path is exact only for keys that parse unchanged
(inferred).

## Retries, timeouts and errors

Defaults, all in the dependency:

- **Retry:** defaults of `max_retries` 10 and `retry_timeout` 3 minutes
  [SRC src/client/retry.rs:96-100,252-260 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/retry.rs#L96-L260).
  These are a retry-exhaustion threshold, not a deadline. The loop checks
  `exhausted()` only after a failure, then sleeps and sends again
  [SRC src/client/retry.rs:346-457 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/retry.rs#L346-L457).
  So a backoff plus one more attempt (up to the 30 s request timeout) can run
  past 3 minutes. Backoff uses decorrelated jitter
  [SRC src/client/backoff.rs:21-28,97-106 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/backoff.rs#L21-L106),
  starting at 100 ms, capped at 15 s, base 2
  [SRC src/client/backoff.rs:40-48 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/backoff.rs#L40-L48).
- **What retries:** any 5xx (501 included), 429 and 408; connect and request
  transport errors; timeouts, because `GET` is idempotent
  [SRC src/client/retry.rs:405-447 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/retry.rs#L405-L447).
  The response body is read after the retry loop returns, so a body-read
  failure is not retried (`ListResponseBody`)
  [SRC src/aws/client.rs:1015-1033 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/client.rs#L1015-L1033).
  A retry repeats the same continuation token; one page's retries do not
  restart the chain.
- **Timeouts:** 30 s per request, 5 s connect, HTTP/1 only by default
  [SRC src/client/mod.rs:372-410 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/client/mod.rs#L372-L410).
- **Error types:** at 0.14.2 every list-request error, including a 403 or a
  missing bucket, is converted to `Generic`
  [SRC src/aws/client.rs:129-139 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/client.rs#L129-L139),
  which Python raises as `GenericError`, not `PermissionDeniedError` or
  `FileNotFoundError`
  [SRC pyo3-object_store/src/error.rs:104-116 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/pyo3-object_store/src/error.rs#L104-L116).
  A bad returned key raises `InvalidPathError`.

The 501 retry and the `Generic` mapping are exactly what 0.14.3 changes.

## Authentication and endpoints

The S3 constructor starts from `AmazonS3Builder::from_env()`, so `AWS_*`
environment variables apply; explicit `config` and keyword fields override them
[SRC pyo3-object_store/src/aws/store.rs:98-127 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/pyo3-object_store/src/aws/store.rs#L98-L127).
A custom sync/async credential provider is supported. `skip_signature=True`
(or `AWS_SKIP_SIGNATURE`) disables credential lookup and signing
[SRC obstore/python/obstore/_store/_aws.pyi:348-354 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/python/obstore/_store/_aws.pyi#L348-L354);
[SRC src/aws/client.rs:223-243 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/client.rs#L223-L243).
Two settings are accepted but ineffective or harmful on list requests at the
pinned version:

- `request_payer` is applied only by the request signer
  [SRC src/aws/client.rs:262-267 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/client.rs#L262-L267);
  [SRC src/aws/credential.rs:252-258 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/credential.rs#L252-L258),
  so combined with `skip_signature=True` no `x-amz-request-payer` header is sent.
- `client_options.default_headers` are not added before signing in
  `list_request`, unlike the get/put/multipart paths
  [SRC src/aws/client.rs:1015-1023 @ 279572e](https://github.com/apache/arrow-rs-object-store/blob/279572ea60f3a7a6e5237e066a6f4a35eee611e0/src/aws/client.rs#L1015-L1023).
  Upstream [object_store #877](https://github.com/apache/arrow-rs-object-store/issues/877)
  reports that an `x-amz-*` default header then breaks signed list requests;
  an upstream report, fixed only in 0.14.3.

Custom `endpoint` and `virtual_hosted_style_request` must agree; path-style is
the default, and virtual-hosted mode expects the bucket inside the endpoint
[SRC obstore/python/obstore/_store/_aws.pyi:233-253,406-418 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/python/obstore/_store/_aws.pyi#L233-L418).
`aws_endpoint_url_s3` takes precedence over `endpoint`
[SRC obstore/python/obstore/_store/_aws.pyi:93-100 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/python/obstore/_store/_aws.pyi#L93-L100).
An HTTP endpoint such as a local replay server needs
`client_options={"allow_http": True}`. Open
[#754](https://github.com/developmentseed/obstore/issues/754) records the
virtual-hosted confusion. These options make endpoint qualification plausible,
not proven.

## Knobs

| Knob (Python) | Default | Effect on the list path | Status |
| --- | --- | --- | --- |
| `prefix` | none | Segment-wise `prefix=` with trailing `/` | Effective; not a literal S3 prefix |
| `offset` | none | `start-after`; client-side filter on S3 Express | Effective |
| `chunk_size` | 50 | Rows per Python chunk | Conversion only; no request effect |
| `return_arrow` | `False` | Arrow batch instead of dicts; requires `arro3-core`, checked at call time [SRC obstore/src/list.rs:360-370 @ 117240d](https://github.com/developmentseed/obstore/blob/117240db630f181da49bc5297bb23ef3dece2b2b/obstore/src/list.rs#L360-L370) | Conversion only |
| `retry_config` (`max_retries`, `retry_timeout`, `backoff`) | 10, 3 min exhaustion threshold (not a deadline), 100 ms/15 s/2 | Per-request retry | Effective |
| `client_options` `timeout`, `connect_timeout`, pool, proxy, `http1_only`/`http2_only` | 30 s, 5 s, HTTP/1 | Transport | Effective; some keys parse but are missing from 0.12.1 type hints ([#827](https://github.com/developmentseed/obstore/pull/827), unreleased) |
| `client_options.default_headers` | none | Sent unsigned on list | Harmful with signing at 0.14.2 |
| `request_payer` | `False` | Header added only when signing | Ineffective with `skip_signature` |
| page size (`max-keys`) | server default | Not exposed | Absent |
| list concurrency | one chain | Not exposed | Absent |

## What `object_store` 0.14.3 would change

Not part of the pinned subject; listed from the
[0.14.3 changelog](https://github.com/apache/arrow-rs-object-store/blob/f6b63d9be6524fdf5af0a7fd6142ea9318c16cd7/CHANGELOG.md)
and the commits themselves:

- [#907](https://github.com/apache/arrow-rs-object-store/pull/907): list
  requests add `default_headers` before signing
  [SRC src/aws/client.rs:1000-1055 @ f6b63d9](https://github.com/apache/arrow-rs-object-store/blob/f6b63d9be6524fdf5af0a7fd6142ea9318c16cd7/src/aws/client.rs#L1000-L1055).
- [#940](https://github.com/apache/arrow-rs-object-store/pull/940): list-request
  errors carry the prefix and map HTTP status to typed errors
  [SRC src/aws/client.rs:130-134 @ f6b63d9](https://github.com/apache/arrow-rs-object-store/blob/f6b63d9be6524fdf5af0a7fd6142ea9318c16cd7/src/aws/client.rs#L130-L134),
  so Python would raise `PermissionDeniedError` and the like instead of
  `GenericError`.
- [#933](https://github.com/apache/arrow-rs-object-store/pull/933): 501 is no
  longer retried
  [SRC src/client/retry.rs:535-542 @ f6b63d9](https://github.com/apache/arrow-rs-object-store/blob/f6b63d9be6524fdf5af0a7fd6142ea9318c16cd7/src/client/retry.rs#L535-L542).
- [#921](https://github.com/apache/arrow-rs-object-store/pull/921) parses an XML
  `<Error>` root in 2xx bodies, but only for operations that opt into
  error-body checking; `list_request` still does not, so the termination
  question above is unchanged by 0.14.3.
- [#929](https://github.com/apache/arrow-rs-object-store/pull/929) exposes
  terminal retry response details (diagnostics); the minimum supported Rust
  version rises to 1.95.

A bump would be a new subject version requiring its own read; it would touch
the error/retry path, not pagination, fields or key parsing.

## Relevant open upstream work, checked 2026-12-16

- [#545](https://github.com/developmentseed/obstore/pull/545) proposes
  paginated list with substring prefixes (addressing
  [#494](https://github.com/developmentseed/obstore/issues/494)); still open at
  head `231ac4d`. Segment semantics remain.
- [#791](https://github.com/developmentseed/obstore/pull/791) (fsspec
  `ls(detail=True)` keeps mtime and version) is still open; it concerns the
  fsspec wrapper, not the native list proposed here.
- [#762](https://github.com/developmentseed/obstore/pull/762)
  (`replace_prefix`) is still open; not an available knob.
- [#577](https://github.com/developmentseed/obstore/issues/577) (which Tokio
  runtime drives `object_store` tasks) is still open; relevant to a future
  async arm.
- [#816](https://github.com/developmentseed/obstore/issues/816), opened
  2026-11-13, reports that timed-out requests can leave DNS lookups occupying
  Tokio's blocking threads, eventually starving a long-running list poller. An
  upstream report, not reproduced; a matrix with short timeouts and many
  attempts per process should keep it in mind.
- [#823](https://github.com/developmentseed/obstore/issues/823) is obstore's
  upstream-tracking issue through November 2026.

The [DataChain comparison comment](https://github.com/datachain-ai/datachain/pull/2027#issuecomment-6128223196)
(checked 2026-10-15) does not identify its obstore version; its numbers are an
upstream claim and cannot be attributed to this subject.

## Onboarding recommendation and future decisions

Recommend a separate released obstore subject using native `list()` streaming.
Its boundary is a library call, not a CLI, so the study must write a small
launcher; that launcher is study-authored code inside the timed boundary and
must be reviewed and disclosed as such. The listing path is one serial
`ListObjectsV2` chain. Swath, which Varve builds and which this study also
measures, instead splits the keyspace into ranges
([`../../swath/docs/mechanism.md`](../../swath/docs/mechanism.md)); neither
source structure nor any upstream table establishes which is faster, and both
subjects are held to the same evidence rules.

Before any runnable capsule or execution is authorized:

1. Recheck the release, then pin the checksummed cp311-abi3 wheel above plus
   `typing-extensions` (and `arro3-core` for an Arrow arm) by hash. Prefer the
   official wheel to a source build. Record image identities only when actually
   built.
2. Derive a born-canonical claims ledger and capsule under the onboarding
   workflow, with independent review. The concrete file map is in
   [`onboarding.md`](onboarding.md).
3. Qualify full-key identity on an unprefixed store, exact output escaping,
   nullable fields, error-after-partial-output, endpoint/auth behavior, and the
   identity and failure cases above. Do not add manufactured substring prefixes
   or parallel ranges to the base mode.
4. Declare each knob fixed or explored: `chunk_size`, dict versus Arrow, sync
   versus async consumption, client timeouts and retry configuration.
   `chunk_size` is a conversion knob, not S3 concurrency. An optional collect
   arm must be labeled materializing and given the same memory budget as other
   materializing products.

Possible later workloads, subject to separate execution authorization: a flat
namespace, a bushy namespace, a highly skewed directory, small buckets where
initialization dominates, directory-segment and partial-filename prefix
queries, and adversarial identity fixtures (interior double slash, `.`/`..`
segments, leading/trailing slash, folder markers, percent literals, Unicode and
controls). Version-history listing is unsupported by this API and should not
become a failed current-object comparison. Correctness checks should compare
exact expected keys and metadata, not only counts. Any measured result requires
a committed run record; this candidate contributes none to the published
release.
