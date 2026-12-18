# How obstore lists

Scope: what `obstore.list` does on an S3 store, for the subject this study
runs: the cp311-abi3 wheel PyPI publishes for obstore **0.12.1** (release
tag `py-v0.12.1`, commit `117240d`), whose extension module reports Rust
`object_store` **0.14.2** (tag `v0.14.2`, commit `279572e`) (claim
`subject-is-0-12-1-over-object-store-0-14-2`). The source read here is the
tagged tree; that the wheel was built from it is not verified. Identity:
[`../data/tool.json`](../data/tool.json).

Notation: "claim `some-id`" names a record in
[`../data/claims.json`](../data/claims.json), which holds its source anchors
at the two commits above and any local observation beside them. A claim's
status says how far it is settled; none is `confirmed`, and the local
observations under [`../receipts/`](../receipts/observations-v0.12.1/) are not
run records. [`running.md`](running.md) uses the same notation.

## The library and the study's launcher

obstore is a Python library over `object_store`; it has no command line. The
study runs it through a small launcher of its own,
[`../build/obstore_list.py`](../build/obstore_list.py), which builds one
unprefixed `S3Store` for the bucket and iterates `obstore.list` synchronously.
The launcher is study code inside the timed boundary;
[`running.md`](running.md#the-launcher) owns what it does.

## One continuation chain

`obstore.list(store, prefix)` asks `object_store` for one listing stream, and
on S3 that stream is a single chain of `ListObjectsV2` requests linked by
continuation tokens. The chain is demand-driven: the request for the next page
is issued only when the consumer asks past the current page, so at most one
list request is in flight and nothing is prefetched. There is no range
splitting, no prefix discovery, and no setting that widens the listing;
iterating the Python stream from several places locks one stream rather than
starting several chains (claim `list-is-one-serial-chain`).

Against the Go replay server, the mode the study runs sent exactly one request
per 1,000 objects listed, rounded up, all of the plain-page shape, on two small
fixtures; counts like these are consistent with one chain of full pages but do
not prove it (claim `replay-pages-only`).

## The request

Each request is a path-style `GET` on the bucket with `list-type=2`, the
continuation token after the first page, and the prefix when one is given. No
`max-keys` is sent, so the page size is the server's default (1,000 on S3 and
on the replay server); no `encoding-type`, so keys arrive as XML text; no
delimiter (claim `request-shape`). Listing sends no `HeadBucket`,
`GetBucketLocation` or `GetObject` and never falls back to ListObjects v1 or
ListObjectVersions (claims `no-probe-requests`, `no-version-listing`).

With `skip_signature=True` no credential is looked up and no `Authorization`
header is sent; otherwise requests are SigV4-signed from the `AWS_*`
environment, which the store reads before its explicit settings override it
(claim `skip-signature-is-unsigned`). A custom `http://` endpoint needs the
client option `allow_http` and is addressed path-style when
`virtual_hosted_style_request` is false (claim `custom-endpoint-path-style`).

A prefix is itself parsed as an `object_store` path and sent with one `/`
appended, so it selects whole path segments: `dir/sub` lists `dir/sub/x` and
not `dir/subway` (claim `prefix-is-segment-wise`).

## What a row carries

Each listed object reaches Python as a dictionary of `path`, `last_modified`
(a UTC `datetime`), `size`, `e_tag` (as served, with S3's quotes; nullable)
and `version`. `object_store` parses only `Key`, `Size`, `LastModified` and
`ETag` from a page, so storage class is never available and `version` is
always null on this path (claim `fields-are-key-size-etag-mtime`).

### Keys pass through a path parser

Every returned key is parsed as an `object_store` path before Python sees it,
and the parser is not an identity on S3 keys:

- **One leading and one trailing `/` are removed without error.** A folder
  marker `marker/` is emitted as `marker`, `/leading-slash` as
  `leading-slash`, and a bucket holding both `a` and `a/` yields two rows
  keyed `a` (claim `path-parse-strips-slashes`).
- **Some keys cannot be parsed at all.** A key with an empty interior segment
  (`a//b`), a `.` or `..` segment, or an ASCII control character fails the
  conversion of its whole page: the listing ends with `InvalidPathError`, and
  no row of the failing page is delivered, including good keys that precede
  the bad one. Rows reach Python in chunks of `chunk_size`; chunks completed
  before the error are delivered, but the unfinished chunk the error
  interrupts is discarded with it, so rows of earlier pages can be lost too
  unless a chunk happens to end on the page boundary (claim
  `bad-key-ends-listing`).
  Upstream issue
  [developmentseed/obstore#429](https://github.com/developmentseed/obstore/issues/429)
  reports the empty-segment case.

## State and memory

Streaming holds about one response page (read whole, then deserialized) plus
up to `chunk_size` converted rows; nothing accumulates across pages unless the
consumer keeps it (claim `streaming-holds-about-one-page`). `chunk_size`
(default 50) is only how many rows cross into Python per step; it changes no
request (claim `chunk-size-is-conversion-only`). There is no checkpoint or
resume. Whether wall time and peak memory follow this one-page model at
millions of keys is unverified (claim `behaviour-at-scale`).

## Ending, errors and retries

The chain ends when a page carries no continuation token, or an empty one;
there is no `IsTruncated` check, so a truncated page that omitted its token
would end the listing as if complete (claim `termination-reads-token-only`).
Whether a `2xx` answer carrying an S3 `Error` document would be read as an
empty last page has not been tried (claim `error-body-in-2xx-unchecked`).

At its defaults a request is retried on any `5xx`, `429` or `408` answer and
on connection, request and timeout errors, with jittered backoff between
100 ms and 15 s, until 10 retries or three minutes; other `4xx` answers end the
listing at once; a request times out after 30 s (claim `retry-defaults`). A
retry repeats the same continuation token; it does not restart the chain.

At `object_store` 0.14.2 every list-request failure reaches Python as
`GenericError`, a missing bucket included (claim `list-errors-are-generic`);
an unparseable key raises `InvalidPathError`. After an error from the
listing itself (a failed request or response, or a key that does not parse)
the stream is finished: iterating it again raises `StopIteration`, so a
consumer that catches the error and keeps going sees what looks like a
complete listing (claim `stream-ends-cleanly-after-error`). An error raised
while a chunk is converted to Python objects is outside that claim and was not
exercised. The study's launcher treats any exception as a failed listing.

## Source-derived risks

In order of how directly they can change what a listing returns:

1. Keys are rewritten or collide when they begin or end with `/`, silently
   (`path-parse-strips-slashes`).
2. One unparseable key discards its page, and the unfinished chunk of earlier
   rows, and ends the listing (`bad-key-ends-listing`); a consumer that resumes iteration after the error
   sees a clean end (`stream-ends-cleanly-after-error`).
3. A page that is truncated but carries no token ends the listing without an
   error (`termination-reads-token-only`), and a `2xx` error body might too
   (`error-body-in-2xx-unchecked`, unverified).

What a later `object_store` release would change is in the research report's
[0.14.3 section](../research/report.md#what-object_store-0143-would-change):
the error mapping, the `501` retry and list-request headers, not the chain,
the fields or the path parser.
