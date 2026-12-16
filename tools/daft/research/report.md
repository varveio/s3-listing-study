# Daft: metadata discovery as a listing subject

Source research and onboarding proposal. First prepared **2026-10-15**;
re-verified at the same pin and extended on **2026-12-16**. This is **not a run
record**: no Daft subject was executed, no container was built, and no cloud
resource was used. Everything below establishes mechanisms and risks from
source, documentation and upstream discussion; none of it is observed runtime
behaviour, and nothing here supports a speed, memory or completeness claim.
Varve maintains this study and builds Swath; the evidence rules apply equally.

Anchors are labelled `SRC path:lines @ commit` and link to the same lines on
GitHub, so `uv run s3-listing-study check-source-anchors` can check every one
against a checkout at the cited commit. The December update was made with the
October text in hand, so it is a re-verification of that text, not a blind
re-derivation; every anchor was re-read at its commit rather than carried
forward. [What changed in December](#what-changed-on-2026-12-16) is listed at
the end.

## Decision and frozen subjects

**Daft can be a listing subject through its metadata discovery API.** Calling a
full data reader, fetching object bodies, decoding Parquet, or measuring a
multimodal pipeline would answer a different question. The candidate boundary
is public metadata discovery plus complete metadata export, with its filtering
and execution costs disclosed. Admission to the runnable roster is a later owner
decision after qualification.

| Reference | Identity checked 2026-12-16 | Role |
| --- | --- | --- |
| [v0.7.26](https://github.com/Eventual-Inc/Daft/releases/tag/v0.7.26), latest stable | Published 2026-10-06; commit `aad22b926e340b09449b4bcc61d95d9964473d31` | **Pinned subject** |
| [v0.8.0-rc.1](https://github.com/Eventual-Inc/Daft/releases/tag/v0.8.0-rc.1) | Pre-release, published 2026-11-04; commit `a0373800948d8e8f3c19fcebd309117dd661b98a` | Unreleased; see [its own section](#unreleased-changes-v080-rc1-and-main-checked-2026-12-16) |
| `main` | `865feff8cc479360afa5deed1645cd1338c07e29` (2026-11-09), nine commits past rc.1 | Unreleased; not substituted for the pin |

GitHub's release API marks v0.7.26 as the latest release and rc.1 as a
pre-release; PyPI's current version is also `0.7.26`, with `0.8.0rc1` the newest
upload. No stable 0.8.x exists, so the pin is unchanged. v0.7.26 is a one-commit
patch release on the `release/v0.7.26` branch (v0.7.25 plus a Ray bound bump);
rc.1 descends from `main`, not from v0.7.26, so the comparisons below are tree
diffs between the two tags.

The candidate artifact is the official PyPI wheel
`daft-0.7.26-cp310-abi3-manylinux_2_24_x86_64.whl`, sha256
`c4e47f5c2bd4d24183c79bee2d8ce340bed0478c6095cd493325d476c02cb01c` (uploaded
2026-10-06). It was downloaded and unpacked, not installed or executed. Its
Python files cited below are byte-identical to the tag, and its embedded
CycloneDX SBOM (`daft-0.7.26.dist-info/sboms/daft.cyclonedx.json`) lists the
listing dependencies at the versions the tag's lockfile resolves:

| Crate | Manifest requirement | Resolved (lockfile and wheel SBOM) |
| --- | --- | --- |
| `aws-sdk-s3` | 1.119.0 [SRC src/daft-io/Cargo.toml:7 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/Cargo.toml#L7) | **1.124.0** [SRC Cargo.lock:869-870 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/Cargo.lock#L869-L870) |
| `aws-config` | 1.8.12 [SRC src/daft-io/Cargo.toml:5 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/Cargo.toml#L5) | 1.8.14 |
| `aws-smithy-runtime` | transitive | 1.10.2 [SRC Cargo.lock:1122-1123 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/Cargo.lock#L1122-L1123) |
| `aws-smithy-runtime-api`, `aws-smithy-http-client`, `aws-smithy-types` | transitive | 1.11.5, 1.1.11, 1.4.5 |
| `hyper`, `rustls`, `tokio`, `globset`, `dashmap` | | 1.8.1, 0.23.37, 1.53.1, 0.4.18, 6.2.1 |

The October entry quoted the manifest requirement (1.119.0) as the SDK version;
the build resolves 1.124.0, and the resolved set is the subject.

## Public operation and content boundary

The released public API is `daft.from_glob_path(path, io_config=None)`
[SRC daft/io/file_path.py:12-58 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/io/file_path.py#L12-L58). It accepts one pattern or a list and builds
a lazy glob-scan DataFrame; with `io_config=None` it takes the planning
config's default IOConfig [SRC daft/io/file_path.py:51-52 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/io/file_path.py#L51-L52), so the proposed
subject always passes an explicit one. For whole-bucket recursive discovery,
`s3://bucket/**` is the proposed pattern. A pattern with no glob character
takes a separate path [SRC src/daft-io/src/object_store_glob.rs:364-398 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L364-L398). If
it does not end in `/`, Daft first calls `get_size` on it
[SRC src/daft-io/src/s3_like.rs:1382-1393 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1382-L1393), which sends a HEAD only when the
parsed key is non-empty; a bare bucket URI gets `NotAFile` without a request
[SRC src/daft-io/src/s3_like.rs:889-925 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L889-L925). A size yields that one file; `NotAFile`, `NotFound` or `UnableToDetermineSize`
falls through to a directory listing; any other error is returned. A pattern
ending in `/`, or one that fell through, is listed one level deep with
`delimiter=/`. So `s3://bucket/` is a shallow listing, and the two are not
interchangeable. A wildcard pattern ending in `/` gets `*` appended
[SRC src/daft-io/src/object_store_glob.rs:400-406 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L400-L406).

The proposal selects the **native runner** with public
`daft.set_runner_native()` before anything initializes a runner. Without that
call, `DAFT_RUNNER` decides; absent the variable, a detected Ray environment
selects Ray and anything else selects native
[SRC src/daft-runners/src/runners.rs:255-279 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-runners/src/runners.rs#L255-L279). Once created, the runner is
locked for the process [SRC daft/runners/__init__.py:22-64 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/runners/__init__.py#L22-L64). Qualification
must record which runner ran.

The pinned native dispatch chain:

| Step | Source |
| --- | --- |
| Public API calls the Python logical builder | [SRC daft/io/file_path.py:54-58 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/io/file_path.py#L54-L58) |
| Python builder calls the Rust-bound builder | [SRC daft/logical/builder.py:127-138 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/logical/builder.py#L127-L138) |
| Rust binding builds a `SourceInfo::GlobScan` source | [SRC src/daft-logical-plan/src/builder/mod.rs:1284-1291 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-logical-plan/src/builder/mod.rs#L1284-L1291), [SRC src/daft-logical-plan/src/builder/mod.rs:189-200 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-logical-plan/src/builder/mod.rs#L189-L200) |
| `NativeRunner` turns the logical plan into a local physical plan | [SRC daft/runners/native_runner.py:148-159 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/runners/native_runner.py#L148-L159) |
| Local translation maps it to `LocalPhysicalPlan::glob_scan` | [SRC src/daft-local-plan/src/translate.rs:75-87 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-plan/src/translate.rs#L75-L87) |
| Native execution instantiates `GlobScanSource` | [SRC src/daft-local-execution/src/pipeline.rs:493-512 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/pipeline.rs#L493-L512) |

Ray and distributed execution are outside this subject.

The native glob-scan source calls the object source's `glob` with no fanout,
page-size or row-limit override, builds `path` and `size` arrays, and fills
`num_rows` with nulls; it calls no file-format reader
[SRC src/daft-local-execution/src/sources/glob_scan.rs:60-134 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L60-L134). The Python
docstring's `rows` column ("the total rows of parquet object") is therefore not
populated on this path. The record a listing produces holds filepath, optional
size and file type, and nothing else [SRC src/daft-io/src/object_io.rs:269-274 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_io.rs#L269-L274):
no ETag, modification time, version ID or storage class.

**Of the study's five fields, Daft can supply `key` (by mapping the emitted
URI) and `size`; `etag`, `mtime` and `storage_class` do not exist on this
path.** The ListObjectsV2 response carries them, and the conversion drops them
[SRC src/daft-io/src/s3_like.rs:1008-1022 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1008-L1022).

### `results_buffer_size` is accepted and ignored

The public iterators `iter_rows`, `to_arrow_iter` and `iter_partitions`
[SRC daft/dataframe/dataframe.py:528-741 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/dataframe.py#L528-L741) accept `results_buffer_size`,
documented as how many partitions may wait in the result buffer, defaulting to
the CPU count. `iter_rows` resolves `"num_cpus"` and forwards the value
[SRC daft/dataframe/dataframe.py:573-602 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/dataframe.py#L573-L602); `NativeRunner.run_iter_tables`
passes it to `run_iter` [SRC daft/runners/native_runner.py:194-198 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/runners/native_runner.py#L194-L198);
`run_iter` takes the parameter and never reads it, calling
`_optimize_and_execute(builder, query_id)`, whose signature has no such
parameter [SRC daft/runners/native_runner.py:85-159 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/runners/native_runner.py#L85-L159). The Rust runner wrapper
also forwards it to the same Python method
[SRC src/daft-runners/src/runners.rs:110-140 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-runners/src/runners.rs#L110-L140), and other callers such as the
torch dataloader pass their own value to the same `run_iter`
[SRC daft/dataframe/to_torch.py:96-99 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/to_torch.py#L96-L99). The three iterators do handle the value
before `run_iter`: each resolves `"num_cpus"` and forwards it
([SRC daft/dataframe/dataframe.py:573-574 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/dataframe.py#L573-L574), [SRC daft/dataframe/dataframe.py:649-652 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/dataframe.py#L649-L652),
[SRC daft/dataframe/dataframe.py:723-726 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/dataframe.py#L723-L726)), and `to_arrow_iter` and
`iter_partitions` also validate it. It is `NativeRunner.run_iter` that ignores
it. **Setting it
resizes nothing in the native runner**, and the internal buffers that do exist
(the glob result channel, the per-directory buffer, the glob source's one-slot
output channel [SRC src/daft-local-execution/src/sources/glob_scan.rs:211 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L211))
are not controlled by it. This is a source trace, not a knob experiment.

`collect()` materializes the whole DataFrame
[SRC daft/dataframe/dataframe.py:5541-5552 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/dataframe.py#L5541-L5552); `show()`, `.limit()`, constructing
the DataFrame or counting a preview cannot establish a complete listing. The
private `daft.daft.io_glob` binding collects the entire stream into a Rust `Vec`
and a Python list [SRC src/daft-io/src/python.rs:12-66 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/python.rs#L12-L66); it exposes fanout and
page-size arguments but is not the proposed public entry point.

Metadata-only does not mean LIST-only. A non-wildcard file path is probed with
HEAD, and a delimiter listing whose first page is empty, for a key containing
`/`, falls back to a HEAD of the exact key
[SRC src/daft-io/src/s3_like.rs:1466-1490 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1466-L1490). For `s3://bucket/**` every
directory visited came from a common prefix, so that fallback should not fire
on a static bucket; a request trace must still show the LIST/HEAD mix.

### Telemetry on import and on every query

`import daft` calls a telemetry hook [SRC daft/__init__.py:54 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/__init__.py#L54), and so does
every `NativeRunner.run_iter` [SRC daft/runners/native_runner.py:90 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/runners/native_runner.py#L90). Unless
skipped, each call starts a daemon thread that makes best-effort GETs, with a
timeout and swallowed errors, to `daft.gateway.scarf.sh` and `osstelemetry.io`
carrying version, platform, Python and architecture
[SRC daft/scarf_telemetry.py:40-129 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/scarf_telemetry.py#L40-L129). The hook is skipped for dev builds,
when `SCARF_NO_ANALYTICS` or `DO_NOT_TRACK` is `true`/`1` or
`DAFT_ANALYTICS_ENABLED` is `0`/`false` [SRC daft/scarf_telemetry.py:32-37 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/scarf_telemetry.py#L32-L37),
and when creating the SSL context fails [SRC daft/scarf_telemetry.py:62-73 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/scarf_telemetry.py#L62-L73).
PyPI wheels are built with `build_type: release`
[SRC .github/workflows/publish-pypi.yml:30 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/.github/workflows/publish-pypi.yml#L30), passed to the build as
`RUST_DAFT_PKG_BUILD_TYPE` [SRC .github/workflows/build-wheel.yml:31-34 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/.github/workflows/build-wheel.yml#L31-L34),
which Daft's build-type constant reads and which defaults to `dev` when unset
[SRC src/common/version/src/lib.rs:3-9 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/version/src/lib.rs#L3-L9); the downloaded wheel's compiled
strings contain `release`. A capsule should set the opt-out as functional
environment, so that a measured run attempts no unrelated outbound requests and
does not depend on how they fail in a sandbox without egress.

## Backend, pagination and fanout

Daft lists S3 with its own Rust IO layer over the AWS SDK for Rust, not boto3,
s3fs or the `object_store` crate. The list call is `ListObjectsV2` with a
prefix, an optional delimiter, a continuation token and an optional `max-keys`
[SRC src/daft-io/src/s3_like.rs:963-1005 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L963-L1005). It sets no `EncodingType` (nothing
in `daft-io` does), so keys arrive as raw XML text; AWS documents that
characters XML 1.0 cannot carry need `EncodingType=url`
([ListObjectsV2](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html#API_ListObjectsV2_RequestSyntax)).
Whether such a key makes the SDK's parse fail is unverified.

A generic iterator requests each subsequent page from the previous page's token
[SRC src/daft-io/src/object_io.rs:351-391 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_io.rs#L351-L391), so one directory's pages are a
dependent chain. A 301 response is retried against the region named in its
`x-amz-bucket-region` header; any other service or transport error, after the
SDK's own retry handling, is returned from `list_impl` as an error
[SRC src/daft-io/src/s3_like.rs:1035-1077 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1035-L1077), handled downstream as described
under Errors below. Each page's request starts from the client's default region, for delimiter and
flat listings alike [SRC src/daft-io/src/s3_like.rs:1449-1459 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1449-L1459),
[SRC src/daft-io/src/s3_like.rs:1503-1513 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1503-L1513). With a wrong region, each page
therefore costs an extra request whenever S3 answers it with a usable 301; a
301 without the header is returned as an error. The region must be set.

The S3 source's `glob` supplies a fanout limit of 1,024
[SRC src/daft-io/src/s3_like.rs:68 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L68) and a page size of 1,000 when the caller
passes none [SRC src/daft-io/src/s3_like.rs:1395-1418 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1395-L1418),
and the native glob scan always passes none. The glob engine then works as
follows:

1. The pattern is split into fragments, and empty fragments are discarded
   [SRC src/daft-io/src/object_store_glob.rs:167-223 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L167-L223). `s3://bucket/**`
   becomes `s3://bucket` and `**`.
2. Each visit is a spawned tokio task that its parent does not await
   [SRC src/daft-io/src/object_store_glob.rs:431-437 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L431-L437).
3. At a `**` fragment the visit lists its directory with `delimiter=/` through
   `ls_with_prefix_fallback`, with the threshold `1024 / current_fanout`
   [SRC src/daft-io/src/object_store_glob.rs:447-457 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L447-L457).
4. That helper reads the directory listing page by page into a buffer,
   counting common prefixes. If the count never exceeds the threshold, the
   whole directory is buffered before anything is returned. As soon as the
   count exceeds it, the helper discards what it has buffered and returns a
   fresh flat, non-delimited prefix listing of the entire subtree, reporting
   zero directories [SRC src/daft-io/src/object_store_glob.rs:233-299 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L233-L299).
5. Each common prefix is visited as a new task at the same `**` fragment, its
   fanout multiplied by the number of directories in the listing that found it,
   and each matching file is sent to the result channel
   [SRC src/daft-io/src/object_store_glob.rs:459-488 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L459-L488),
   [SRC src/daft-io/src/object_store_glob.rs:59-66 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L59-L66).

Two consequences follow from source:

- **The flat fallback is one serial page chain over a whole subtree.** A bucket
  with more than 1,024 top-level prefixes is listed, after the root's partial
  delimiter listing is discarded, as a single non-delimited chain from the
  root. Deeper down the threshold shrinks with accumulated
  fanout (a root with 32 directories leaves each child a threshold of 32), so
  the bushy parts of a tree become serial chains. Parallelism comes only from
  directories that stay under the threshold. This is directory discovery with
  a serial fallback, not keyspace partitioning.
- **A flat namespace is one serial delimiter chain, buffered whole.** With no
  common prefix at the root the count never exceeds the threshold, so the root
  visit pages through every key with `delimiter=/` and holds all of them in the
  buffer before the first is emitted.

These are mechanisms, not measured costs.

## Concurrency, retries, credentials and memory

Concurrent S3 requests are bounded by a semaphore of
`max_connections_per_io_thread` times the IO pool's thread count
[SRC src/daft-io/src/s3_like.rs:736-750 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L736-L750). The pool has `min(8,
available_parallelism)` threads [SRC src/common/runtime/src/lib.rs:25-27 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/runtime/src/lib.rs#L25-L27),
[SRC src/common/runtime/src/lib.rs:248-259 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/runtime/src/lib.rs#L248-L259). The per-thread value is the
Python `S3Config(max_connections=…)` argument
[SRC src/common/io-config/src/python.rs:614-615 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/io-config/src/python.rs#L614-L615), default 8
[SRC src/common/io-config/src/s3.rs:239-269 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/io-config/src/s3.rs#L239-L269): 64 permits on eight or more
visible CPUs, 16 on two. A permit is held for one page request including its
SDK retries [SRC src/daft-io/src/s3_like.rs:1442-1460 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1442-L1460). Visit tasks have no
semaphore of their own. The permits and the number of live page chains are
upper bounds on concurrent requests; scheduling, backoff and channel
backpressure can keep the achieved figure lower, and it is unverified.

The default S3 configuration [SRC src/common/io-config/src/s3.rs:239-269 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/io-config/src/s3.rs#L239-L269):
`retry_mode` **adaptive**, `num_tries` 25, initial backoff 1,000 ms, connect and
read timeouts 30,000 ms, anonymous false. The client hands these to the SDK as
an explicit `RetryConfig` (standard or adaptive, max attempts, initial backoff)
and an explicit connect/read `TimeoutConfig`, on `BehaviorVersion::latest()`
[SRC src/daft-io/src/s3_like.rs:558-673 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L558-L673). Anything Daft does not set, such as
maximum backoff (20 s by SDK default), operation timeouts and the retry token
bucket, comes from the SDK.

**Adaptive is the default, and the resolved SDK runtime has a known
adaptive-limiter defect.** `aws-smithy-runtime` 1.10.2 deducts a request's cost
from the client rate limiter even when it returns a delay, so capacity can go
negative
([1.10.2 source](https://docs.rs/crate/aws-smithy-runtime/1.10.2/source/src/client/retries/client_rate_limiter.rs));
the limiter switches on only after the first throttling response. The SDK
changelog entry for the fix (smithy-rs#4632, released 2026-05-20, after the
version Daft resolves) describes the symptom: with many concurrent tasks,
sleeps grow with the number of tasks and the request rate can fall near zero
and not recover after a throttling event
([aws-sdk-rust changelog](https://github.com/awslabs/aws-sdk-rust/blob/main/CHANGELOG.md)).
For this subject that is a risk under `SlowDown`, read from source and the
changelog: replay never throttles, and no Daft run exists. `retry_mode="standard"`
avoids the limiter and is a supported setting.

Credentials [SRC src/daft-io/src/s3_like.rs:503-550 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L503-L550): `anonymous=True` builds
the client with no credentials provider; an explicit key and secret are used as
given; otherwise the SDK's default chain is probed
[SRC src/daft-io/src/s3_like.rs:438-473 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L438-L473). A "not loaded" result is logged as
a warning and the client proceeds anonymously. A provider timeout is retried by
Daft's backoff helper for at most four attempts, with jittered sleeps, and
stops early when 45 seconds have elapsed at the end of an attempt
[SRC src/daft-io/src/retry.rs:20-71 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/retry.rs#L20-L71); the helper does not bound how long one
attempt takes. A capsule must state anonymous or explicit credentials and not
rely on the probe, both for identity and because a slow probe lands inside the
timed window. A custom `endpoint_url` gets `https://` when it has no scheme,
and forces path-style addressing unless `force_virtual_addressing` is set
[SRC src/daft-io/src/s3_like.rs:478-500 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L478-L500), [SRC src/daft-io/src/s3_like.rs:677-678 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L677-L678).

Memory, from source: besides the buffer of each in-flight directory listing
(the whole listing for a directory under its threshold, the pages read so far
for one that crosses it), the glob scan keeps
a `seen_paths` `DashSet` created once per incoming `(input_id, glob_paths)`
batch and alive until that batch's tasks finish and it is flushed
[SRC src/daft-local-execution/src/sources/glob_scan.rs:64-104 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L64-L104),
[SRC src/daft-local-execution/src/sources/glob_scan.rs:178-195 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L178-L195). For one
whole-bucket pattern it retains every distinct emitted path for the whole
listing, even when the consumer iterates. The glob result channel holds up to
16,384 entries [SRC src/daft-io/src/object_store_glob.rs:423-424 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L423-L424), and
`iter_rows` converts each partition with `to_pydict()` before yielding rows
[SRC daft/dataframe/dataframe.py:599-609 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/dataframe/dataframe.py#L599-L609). A streaming consumer does not make
total memory bounded; no memory figure was observed.

Errors: a `NotFound` from any listing is logged as a warning and dropped rather
than failing the scan [SRC src/daft-local-execution/src/sources/glob_scan.rs:105-107 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L105-L107);
every other error ends it [SRC src/daft-local-execution/src/sources/glob_scan.rs:108 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L108).
A modeled `NoSuchBucket` list error is converted to `NotFound`
[SRC src/daft-io/src/s3_like.rs:361-366 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L361-L366). So for the proposed single `s3://bucket/**` pattern,
if the first listing of a missing or misspelt bucket comes back as a modeled
`NoSuchBucket`, the scan would by source log warnings and return zero rows
rather than fail. Other errors that reach the scan propagate and end it;
a successful listing (a misspelling can name a bucket that exists) and a
usable 301 follow their normal paths
[SRC src/daft-io/src/s3_like.rs:1007-1068 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1007-L1068). This needs a qualification
fixture. In a bucket that changes during the listing, a vanished
directory would likewise be a logged gap rather than an error.

## Knobs

| Knob | Where | Default at the pin | Status for this subject |
| --- | --- | --- | --- |
| `max_connections` | `S3Config` | 8 per IO thread | Effective: sizes the request semaphore |
| IO pool threads | none public | `min(8, CPUs)` | Not settable; record visible CPUs |
| `retry_mode`, `num_tries`, `retry_initial_backoff_ms` | `S3Config` | adaptive, 25, 1,000 ms | Effective (SDK retry config) |
| `connect_timeout_ms`, `read_timeout_ms` | `S3Config` | 30,000 ms each | Effective (SDK timeout config) |
| `anonymous`, `key_id`/`access_key`/`session_token`, `region_name`, `endpoint_url`, `force_virtual_addressing`, `requester_pays` | `S3Config` | see above | Effective |
| `custom_retry_msgs` | `S3Config` | none | Effective: adds a retry classifier [SRC src/daft-io/src/s3_like.rs:680-719 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L680-L719) |
| `DAFT_S3_RETRY_ERROR_MSGS` | env | unset | Read only by `s3_config_from_env` [SRC src/daft-io/src/s3_like.rs:401-435 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L401-L435); an explicitly constructed `S3Config` takes the argument or its empty default [SRC src/common/io-config/src/python.rs:595-633 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/io-config/src/python.rs#L595-L633), so it is inert for the proposed explicit config |
| `verify_ssl=False`, `check_hostname_ssl=False` | `S3Config` | true | Rejected: client construction hits `unimplemented!` [SRC src/daft-io/src/s3_like.rs:614-630 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L614-L630) |
| fanout limit, page size | private `io_glob` only | 1,024, 1,000 | Not reachable from `from_glob_path` |
| `num_threads` | `set_runner_native` | CPU count | Compute threads only [SRC daft/runners/native_runner.py:69-77 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/daft/runners/native_runner.py#L69-L77); not IO width |
| `results_buffer_size` | iterators | CPU count | **Accepted, ignored** by the native runner (traced above) |
| `use_ssl` | `S3Config` | true | **Accepted, ignored** by the native S3 client: `s3_like.rs` never reads it; the config's display [SRC src/common/io-config/src/s3.rs:199-201 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/common/io-config/src/s3.rs#L199-L201) and helpers that translate the config for other libraries do. The endpoint URL's scheme decides. |
| `multipart_size`, `multipart_max_concurrency` | `S3Config` | 8 MiB, 100 | Uploads only; inert for listing |

A fair knob exploration uses supported knobs for each subject and discloses the
differences. It must not patch Daft's engine, call the private binding under the
same identity, or sweep an ignored argument.

## Semantics that need qualification

### Filtered objects

On the wildcard path every emitted record passes `should_return`
[SRC src/daft-io/src/object_store_glob.rs:301-333 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L301-L333), which lowercases a copy of
the path for matching and drops: zero-byte keys ending in `/`; files named
`_metadata`, `_common_metadata` or `_success`; names ending `.crc`; names
starting `_started` or `_committed`; and every directory entry. The marker
constants are [SRC src/daft-io/src/object_store_glob.rs:28-33 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L28-L33). These are
valid S3 objects, and matching is case-insensitive, so `_SUCCESS` and
`Part.CRC` are dropped too; emitted paths are not lowercased. **A complete glob
is therefore not an unfiltered inventory.** A comparison has to apply the same
exclusion to the reference, or report the excluded set. (A non-wildcard
pattern whose HEAD succeeds yields that one object without the filter
[SRC src/daft-io/src/object_store_glob.rs:375-377 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L375-L377); that path is not the
proposed subject.)

### From emitted URI to key

The emitted `path` is `s3://{bucket}/{key}`, with the key as the SDK returned
it [SRC src/daft-io/src/s3_like.rs:1018-1022 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1018-L1022). Daft's own URL parser trims
every leading `/` from a key [SRC src/daft-io/src/utils.rs:43-46 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/utils.rs#L43-L46), so parsing
an emitted path back with Daft's rules would turn key `/a` into `a`. A
normalizer must strip exactly the literal prefix `s3://{bucket}/` and keep the
rest byte for byte. Directory listing also trims trailing slashes before adding
one [SRC src/daft-io/src/s3_like.rs:1437-1441 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1437-L1441), and the fragment parser drops
empty segments. Together these motivate fixtures for leading, repeated and
trailing slashes; literal glob metacharacters and backslashes in a prefix
(they are glob syntax in the pattern); percent escapes, `?` and `#`;
non-ASCII and supplementary-plane keys; and XML-1.0-invalid characters. No
such fixture has been run. Upstream's S3/MinIO tests
[SRC tests/integration/io/test_list_files_s3_minio.py @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/tests/integration/io/test_list_files_s3_minio.py) cover recursive
patterns, escaping and fallback; they are upstream's evidence, not this
study's.

### Source-derived repeated-prefix cycle

For a general-purpose bucket holding key `a//b`, the
[AWS delimiter contract](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html#API_ListObjectsV2_ResponseSyntax)
groups it under `CommonPrefix=a//` when listing `Prefix=a/` with
`Delimiter=/`. Read at the pin, the control flow is:

1. The response conversion keeps that prefix as a Directory with path
   `s3://bucket/a//` [SRC src/daft-io/src/s3_like.rs:1011-1017 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1011-L1017).
2. The `**` branch visits it at the same fragment
   [SRC src/daft-io/src/object_store_glob.rs:464-476 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L464-L476); `advance` records the
   path with no visited-set check [SRC src/daft-io/src/object_store_glob.rs:59-66 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L59-L66).
3. The next directory request trims trailing slashes and adds one
   [SRC src/daft-io/src/s3_like.rs:1437-1441 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1437-L1441), so `a//` becomes the request
   prefix `a/` again, which returns `CommonPrefix=a//` again.
4. The fanout multiplier on each revisit is the number of directories in that
   listing [SRC src/daft-io/src/object_store_glob.rs:469-473 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L469-L473). When `a/` holds
   only that one common prefix the multiplier is 1, so every revisit keeps the
   threshold the walk reached `a/` with: 1,024 divided by the fanout inherited
   from its ancestors (512 if the root held two directories). With one
   directory in the listing, the fallback fires only if that threshold is
   already 0 [SRC src/daft-io/src/object_store_glob.rs:276-291 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L276-L291).

The derivation also needs delimiter traversal to reach `a/` in the first place.
If `a/` or any ancestor switched to a flat listing, `a//b` is listed as an
ordinary key and no Directory is revisited.

The full-scan path passes `None` for the glob row limit
[SRC src/daft-local-execution/src/sources/glob_scan.rs:78-90 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L78-L90), and the
consumer reads the channel until every sender is dropped
[SRC src/daft-io/src/object_store_glob.rs:671-684 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L671-L684); each revisit holds a
sender. Under those conditions the walk has no exit in the cited code: one task
at a time re-issues the same `Prefix=a/` listing. In this shape the key `a//b`
itself is not listed, because no request uses the prefix `a//`.

Added in December, from the same lines:

- **The bucket root has the same shape.** A key starting with `/` makes the
  root listing return `CommonPrefix=/`, emitted as `s3://bucket//`. Parsing that
  path trims leading slashes [SRC src/daft-io/src/utils.rs:43-46 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/utils.rs#L43-L46), giving an
  empty key, which is the root listing again. A bucket whose only top-level
  prefix is `/` (for example, one where every key begins with a slash) meets the one-child condition
  at the root. The key is cut from the raw string after the parsed authority,
  so this step needs only that the `url` crate parses `s3://bucket//` with
  authority `bucket`; that was read, not tested.
- **With siblings beside `a//`, the loop repeats work and then falls back.**
  If the listing of `a/` holds `k ≥ 2` common prefixes, each revisit of `a//`
  re-requests the parent listing `Prefix=a/` with fanout multiplied by `k`. In
  a round whose threshold (1,024 over the accumulated fanout) is still at
  least `k`, the revisit re-dispatches a visit to every sibling. In the first
  round where the threshold drops below `k`, the count crosses it, nothing is
  dispatched, and the visit of `a//` falls back to a flat listing; that flat
  request keeps the untrimmed prefix `a//`
  [SRC src/daft-io/src/s3_like.rs:1494-1513 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/s3_like.rs#L1494-L1513), so `a//b` is listed then. With
  33 children under `a/` and an inherited fanout of 1, the first revisit
  already has threshold 31 and falls back without repeating any sibling. The
  repeated work, where there is any, is parent listings plus repeated walks of
  the siblings' subtrees at shrinking thresholds; the number of rounds depends
  on the inherited fanout and `k`, and whether each sibling branch ends depends
  on its own shape. `seen_paths` hides duplicate rows, not
  requests.
- **Stopping consumption does not cancel the walk.** Visits are detached
  `tokio::spawn` tasks [SRC src/daft-io/src/object_store_glob.rs:431-437 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L431-L437), a
  failed send is only logged [SRC src/daft-io/src/object_store_glob.rs:481-485 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-io/src/object_store_glob.rs#L481-L485),
  and a revisit is dispatched whether or not a send succeeded. The glob-scan
  task checks its remaining row limit only after it receives the next
  non-empty chunk [SRC src/daft-local-execution/src/sources/glob_scan.rs:136-171 @ aad22b9](https://github.com/Eventual-Inc/Daft/blob/aad22b926e340b09449b4bcc61d95d9964473d31/src/daft-local-execution/src/sources/glob_scan.rs#L136-L171),
  so a limit met on earlier rows does not by itself end that task while a
  one-child cycle emits nothing; whether downstream operators stop the query
  sooner was not traced. Nothing in the cited code cancels the visits: while
  revisits keep succeeding and the IO runtime is alive, the cycle keeps issuing
  LIST requests.

The `seen_paths` set deduplicates emitted file paths, not directory visits, so
it is not a cycle guard. In the cited code a fallback, an error, or the end of
the runtime ends the loop. This is a conditional derivation from source. No hang or repeated request
has been reproduced by this study, and it does not establish the cause of the
upstream report below.

### Current objects only

The list path is current-object `ListObjectsV2`. The API exposes no versions or
delete-marker mode, and the record has no version field, so comparison is on
current objects only.

## Unreleased changes: v0.8.0-rc.1 and main (checked 2026-12-16)

**Unreleased.** Nothing in this section describes the pinned subject; it says
what would change if a stable 0.8.0 shipped from these trees. The tree diff
v0.7.26 → rc.1 on the listing path:

- **Daft's own listing code is unchanged.** `s3_like.rs`, `object_io.rs`,
  `glob_scan.rs`, `native_runner.py`, `file_path.py`, `scarf_telemetry.py`,
  `io-config/src/s3.rs` and `daft-io/src/python.rs` are byte-identical.
  `object_store_glob.rs` changes one debug-log argument
  [SRC src/daft-io/src/object_store_glob.rs:438-442 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/src/daft-io/src/object_store_glob.rs#L438-L442); `utils.rs` changes one
  line inside a test. `dataframe.py` changes elsewhere in the file (writer
  methods and the `unpivot`/`melt` defaults among them), while `iter_rows`,
  `to_arrow_iter` and `iter_partitions` are unchanged and on the same lines.
  The runner changes are on the Ray side (autoscaling options among them);
  `native_runner.py` is byte-identical.
- **Both findings stand at rc.1, on the same lines.** `results_buffer_size` is
  still dropped by `run_iter` [SRC daft/runners/native_runner.py:85-129 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/daft/runners/native_runner.py#L85-L129), and
  the cycle's steps are unchanged
  [SRC src/daft-io/src/object_store_glob.rs:59-66 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/src/daft-io/src/object_store_glob.rs#L59-L66),
  [SRC src/daft-io/src/object_store_glob.rs:447-476 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/src/daft-io/src/object_store_glob.rs#L447-L476),
  [SRC src/daft-io/src/s3_like.rs:1437-1441 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/src/daft-io/src/s3_like.rs#L1437-L1441).
- **The S3 SDK moves.** [#7622, "Upgrade S3 client library"](https://github.com/Eventual-Inc/Daft/pull/7622)
  raises the requirements to `aws-sdk-s3` 1.152.0 and `aws-config` 1.12.0
  [SRC src/daft-io/Cargo.toml:5-7 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/src/daft-io/Cargo.toml#L5-L7). The lockfile resolves `aws-sdk-s3` 1.152.0
  [SRC Cargo.lock:816-817 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/Cargo.lock#L816-L817) and `aws-smithy-runtime` 1.16.0
  [SRC Cargo.lock:1076-1077 @ a037380](https://github.com/Eventual-Inc/Daft/blob/a0373800948d8e8f3c19fcebd309117dd661b98a/Cargo.lock#L1076-L1077), and the SBOM in the rc.1 manylinux x86_64 wheel
  (sha256 `6e81ff8afb915184060e06dc7b139ac50110a6b4c4a9441f49527a4b2fb15108`)
  lists the same. The release notes warn that the AWS, Azure and GCS client
  upgrades "may affect authentication or IO performance in certain edge cases".
  The Azure and GCS crates are replaced wholesale; they are outside this S3
  subject.

What the SDK bump could change for listing, read from the SDK crates at both
resolved versions and from the
[aws-sdk-rust changelog](https://github.com/awslabs/aws-sdk-rust/blob/main/CHANGELOG.md)
between `aws-sdk-s3` 1.124.0 and 1.152.0. All of it is risk; none of it is
observed:

| Change | Effect on this listing path |
| --- | --- |
| Adaptive-limiter fix (smithy-rs#4632, 2026-05-20) | Removes the negative-capacity defect described above. Because adaptive is Daft's default, behaviour under throttling can differ between v0.7.26 and an 0.8 release with no Daft diff. |
| Automatic clock-skew correction (smithy-rs#4800, 2026-09-04) | At 1.152.0 `ListObjectsV2` carries a `ServiceClockSkewClassifier` retry classifier that 1.124.0 lacks ([1.152.0 source](https://docs.rs/crate/aws-sdk-s3/1.152.0/source/src/operation/list_objects_v2.rs)). A signing failure with a server `Date` more than four minutes off is retried with an adjusted timestamp. Relevant to signed runs and to any endpoint whose `Date` header is wrong. |
| Opt-in retry behaviour 2.1 (smithy-rs#4638, 2026-05-20) | Read from `AWS_NEW_RETRIES_2026=true` by the default retry provider; changes non-throttling backoff to 50 ms and the quota costs. Daft passes an explicit `RetryConfig`, so the loader does not take that provider path ([aws-config 1.12.0 `load`](https://docs.rs/crate/aws-config/1.12.0/source/src/lib.rs)); whether the setting can reach the client another way is not established. A capsule should leave it unset and record that. |
| Endpoint rules rewritten as a BDD (`aws-sdk-s3` 1.135.0, June 2026); `AWS_IGNORE_CONFIGURED_ENDPOINT_URLS` now also suppresses service-specific endpoint variables (smithy-rs#4730, 2026-07-08) | Endpoint resolution is reimplemented, so a path-style replay endpoint or `AWS_ENDPOINT_URL_S3`-style environment could resolve differently. A capsule should pass the endpoint explicitly and keep endpoint variables out of the environment. |
| `User-Agent` now mirrors `x-amz-user-agent` (aws-sdk-rust#1433, 2026-07-08) | Request bytes change; no listing semantics. |
| Opt-in hyper 1.x connection pool; `http` 0.2 behind a named feature (September–October 2026) | The changelog states the default client is unchanged. |

`BehaviorVersion::latest()` is `v2026_01_12` in both resolved
`aws-smithy-runtime-api` versions, so the behaviour-version defaults Daft
inherits do not move with the bump, and the legacy retry token-bucket costs are
unchanged without the 2.1 opt-in. Beyond the clock-skew classifier, the
`ListObjectsV2` operation diff also wraps its interceptors, adds an opt-in
telemetry capture, and switches response parsing to a config-aware
deserializer whose header handling gains an optional non-UTF-8 skip; their
runtime effect is not inferred here.

`main` at `865feff` adds nine commits after rc.1. The S3 configuration and the
listing implementations reviewed above are unchanged; among the files named
above only `src/common/io-config/src/python.rs` changes, adding a user-agent
option to `HTTPConfig`, the separate HTTP source's configuration.

## Upstream reports and open work

The public
[DataChain comparison comment](https://github.com/datachain-ai/datachain/pull/2027#issuecomment-6128223196)
(2026-10-12, still present on 2026-12-16) reports a Daft hang on keys
containing `//`, an interrupted larger S3 listing, and an empty result for an
anonymous Azure container, and groups Daft among single-chain tools. These are
upstream reports, not study results, and the comment gives no Daft version or
exact API and options, so it does not identify a subject to reproduce. The
pinned source shows recursive directory fanout and also the serial fallback
chains above, so "single-chain" is neither simply wrong nor the whole
mechanism. The comment says other tools report folder markers that some
subjects skip; the pinned Daft source filters zero-byte slash markers. No
upstream timing is adopted.

Threads re-checked on 2026-12-16, all still open:

| Thread | Why it matters; limit of the evidence |
| --- | --- |
| [#7175, `read_text_files` hangs with a glob on local files](https://github.com/Eventual-Inc/Daft/issues/7175) | A local special-file panic followed by a hung query; not the S3 repeated-slash report. |
| [#6344, iterative scan task generation](https://github.com/Eventual-Inc/Daft/issues/6344) | Reader-path scan-task generation and limits; not the metadata glob DataFrame. |
| [#6400, eliminate the GlobScan parallel code path](https://github.com/Eventual-Inc/Daft/issues/6400) | Would fold the metadata scan into the physical scan path; a future release could move this boundary. |
| [PR #7571, object-storage key separators on Windows](https://github.com/Eventual-Inc/Daft/pull/7571) | Writer-side; says nothing about the Linux metadata API. |

GitHub searches on 2026-12-16 within `repo:Eventual-Inc/Daft` (`glob` since
2026-10-01, `from_glob_path`, `results_buffer_size`, `adaptive retry`,
`telemetry scarf`) found no report of the repeated-prefix cycle, of
`results_buffer_size` being ignored, or of the adaptive limiter. That is not a
complete census.

## Distinct coverage and future qualification

Daft overlaps the prefix-walk family the study already holds
([s7cmd and rclone](../../README.md#prefix-discovery)) but adds a different
backend and boundary: its own AWS-SDK client, recursive glob traversal with an
adaptive directory-to-flat fallback, marker filtering, path deduplication and a
DataFrame export. That is an end-to-end product worth exposing, not evidence
for a new partitioning algorithm or an expectation of speed. It is not another
Python wrapper over the `object_store` crate (compare obstore's list binding,
[checked at `abe772d`](https://github.com/developmentseed/obstore/blob/abe772d39f446a7850fa61060bc7b0c3c9792cad/obstore/src/list.rs#L350-L381)),
and it needs no persistent catalog (compare DataChain's listing dataset,
[checked at `529a5ac`](https://github.com/datachain-ai/datachain/blob/529a5ac2330a15a46ba64d446b075d01cd9daed4/src/datachain/lib/dc/storage.py#L259-L284)).
Comparing complete products would not isolate their pagination engines.

A future owner-authorized qualification should:

1. Install the pinned wheel and its hash-locked closure, bind the public API
   and the native runner, set the telemetry opt-out, and review the runnable
   capsule independently. rc.1, `main` or the private binding would each be a
   separate identity.
2. Validate a complete export and its schema without object reads; record the
   LIST/HEAD mix, signing, endpoint and region handling, exit, row count,
   elapsed time and memory through the ordinary worker, timing initialization
   through the final drain.
3. Use known keys and sizes across empty, shallow, deep, bushy, flat and skewed
   fixtures, including marker names in mixed case, nonzero slash keys, the slash
   cases above (`a//b`, a leading `/`), escaping, Unicode and XML-invalid
   characters. Give the cycle fixtures a hard timeout and keep the request
   stream; a hang or repeated work is a possible outcome. Compare normalized
   content, duplicates and explicit exclusions.
4. Explore `max_connections` and the retry mode under matched CPU and memory for
   every subject; record visible CPUs, the resolved retry and timeout settings,
   and the ignored arguments. Keep failed and timed-out attempts.
5. Predeclare diagnostic workloads before any comparative runs and compare the
   key/size surface only; other subjects' ETags and mtimes cannot be invented
   for Daft.

None of this is scheduled. There are no observed Daft speed, memory,
completeness or scale results in this study, and no change to the published
diagnostic release.

## What changed on 2026-12-16

Against the October text, at the same pin:

- **Re-verified:** every kept anchor was re-read at `aad22b9`; ranges that
  overran or stopped short were corrected (the glob filter and the directory
  helper overran; the iterator span now covers all three iterators). The two notable findings hold: `results_buffer_size` is
  dropped by `NativeRunner.run_iter`, now traced from all three iterators, and
  the one-child `a//b` cycle holds, with its preconditions now stated in full
  (inherited threshold, no earlier flat fallback); it is still unreproduced.
- **Corrected:** the SDK version is the resolved 1.124.0, not the 1.119.0
  requirement. "Flat-prefix fallback" is now stated as a single serial page
  chain over the subtree.
- **Added:** the wheel artifact and its SBOM; the leading-`/` root variant of
  the cycle, the many-sibling repeated-work variant, and the detached-task
  behaviour after the consumer stops; telemetry and its opt-out; adaptive retry
  as the default and the resolved SDK's limiter defect; the default-chain
  credential probe; conditional per-page region redirects; no `EncodingType`;
  `NotFound` (including `NoSuchBucket`) dropped as a warning; `use_ssl` and,
  for an explicit config, `DAFT_S3_RETRY_ERROR_MSGS` inert; `verify_ssl=False`
  rejected; the unreleased rc.1 and `main` section.
- **Dropped:** nothing. The comparison links to obstore and DataChain were
  re-read at their commits.
