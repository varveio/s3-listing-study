# s7cmd v1.11.0 / s3ls-rs v1.4.3 — re-derivation record

Subject: s7cmd **v1.11.0** (git tag `v1.11.0`, commit
`1cb6a67a8cc1a04221e848c61f5c79006c1d7a2b`, released 2026-12-07), whose `ls` subcommand is the
library crate s3ls-rs **v1.4.3** (git tag `v1.4.3`, commit
`b745ccff06bd66b5562c3cd77cb51a999389baca`, released 2026-12-06). Previous subject: s7cmd v1.5.0
(`d589df7`) with s3ls-rs v1.0.3 (`bf42067`), described by [`../report.md`](../report.md). This
record describes how the capsule was moved to the new subject and what bounds that move.

Source reading establishes mechanisms and risks only. Nothing in this file is an observation of
runtime behaviour except the image facts in [Image identity](#image-identity-observed-directly) and
[The adapter against the real binary](#the-adapter-against-the-real-binary), which say how they were
produced.

## Freezing the subject

Both repositories were cloned and the tags checked out detached on 2026-12-16; both tags were the
latest GitHub releases (`gh release list`) on that day, and neither is marked pre-release.

| Repository | Tag | Commit | Role |
| --- | --- | --- | --- |
| `nidor1998/s7cmd` | `v1.11.0` | `1cb6a67a8cc1a04221e848c61f5c79006c1d7a2b` | CLI, `ls` frontend, exit codes |
| `nidor1998/s3ls-rs` | `v1.4.3` | `b745ccff06bd66b5562c3cd77cb51a999389baca` | listing engine, output formats |
| `nidor1998/s7cmd` | `v1.5.0` | `d589df7ce691edbede05fc9a691ab1787cdb6b9e` | previous subject, kept for the diff |
| `nidor1998/s3ls-rs` | `v1.0.3` | `bf42067537da476b157b5d289a3e72d049b60db2` | previous engine, kept for the diff |

The engine version is pinned exactly by s7cmd: `s3ls-rs = "=1.4.3"`
[SRC Cargo.toml:22 @ 1cb6a67], resolved in the lock file to crates.io `s3ls-rs 1.4.3`
[SRC Cargo.lock:2685-2688 @ 1cb6a67]. The crate published to crates.io was not compared byte for
byte with the `v1.4.3` git tag; the tag's `Cargo.toml` declares `version = "1.4.3"`
[SRC Cargo.toml:3 @ b745ccf].

Release artifact: `s7cmd-1.11.0-linux-glibc2.28-x86_64.tar.gz`, sha256
`52800cd67a511d1b80873b8d736e122c17f6ba40b907875e5d0cf8195a0477e9`. That digest is the one GitHub
records for the release asset, the one in the release's own `.sha256` file, and the one computed
locally over the downloaded bytes. The archive holds a single member, `s7cmd` (29,845,040 bytes),
exactly as the v1.5.0 archive did, so the install recipe needs only a version and digest change.
The binary is a published release asset; no Rust toolchain is involved in this study's build, so
the MSRV moves in the release notes (1.94.1 → 1.99.0 → 1.100.0) do not touch the capsule.

## Bounded delta or full re-derivation

The move was planned as a full re-derivation, and the listing path was read in full at the new tags before
any comparison (the section below). The old/new comparison was then made as a cross-check, and it
is worth stating what it found, because the shape of the change is not what the line counts
suggest:

- `git diff --stat v1.0.3 v1.4.3 -- src` in s3ls-rs touches 33 files, +4,029/−250, and
  `src/storage/s3/mod.rs` alone grows by 1,564 lines. Almost all of that growth is the `#[cfg(test)]`
  module, which starts at line 1134 at `v1.4.3`.
- Comparing only the non-test part of every file on the listing path (`storage/s3/mod.rs`,
  `storage/s3/client_builder.rs`, `pipeline.rs`, `lister.rs`, `aggregate.rs`, `display_writer.rs`,
  `display/{mod,columns,tsv,json}.rs`, `config/{mod,args/mod}.rs`, `types/mod.rs`) leaves seven
  functional changes, each listed under [What changed between the two subjects](#what-changed-between-the-two-subjects).
- On the s7cmd side the `ls` frontend (`src/ls_bin/`) gained the SIGINT exit-code port and
  nothing else; `dispatch.rs` changed only in how config errors are printed; `main.rs` moved from
  `#[tokio::main]` to an explicit multi-thread runtime.

So the engine did not change architecture. The derivation below is nevertheless a full read of the
v1.4.3 listing path, not a patch of the old record, and was written before the existing capsule
pages were opened.

## The listing path at s3ls-rs v1.4.3

### Entry and exit codes (s7cmd)

`s7cmd ls` parses straight into the engine's own argument struct, `Ls(Box<s3ls_rs::CLIArgs>)`
[SRC src/cli.rs:273 @ 1cb6a67]. s7cmd's command builder removes every subcommand's `--version`
flag, so `s7cmd ls --version` no longer exists and the version is `s7cmd --version` only
[SRC src/cli.rs:486-491 @ 1cb6a67]. Dispatch converts the arguments to a `Config` and returns exit
code 2 on a config error rather than exiting the process
[SRC src/dispatch.rs:58-71,434-438 @ 1cb6a67]; a clap parse error exits through clap.

`ls_bin::run` builds a cancellation token, spawns a Ctrl+C handler, and runs the engine pipeline
[SRC src/ls_bin/mod.rs:45-72 @ 1cb6a67]. The exit code is decided in this order
[SRC src/ls_bin/mod.rs:74-104 @ 1cb6a67]:

1. if the handler recorded a SIGINT, **130**, whatever the pipeline returned;
2. success, **0**;
3. an error whose root is an `std::io::Error` of kind `BrokenPipe`, **0**;
4. the engine's own `Cancelled` error, **0**;
5. otherwise the engine's mapping: `InvalidConfig`/`InvalidUri` 2, everything else 1
   [SRC src/types/error.rs:19-37 @ b745ccf]. An AWS SDK error is not an `S3lsError`, so a failed
   list request ends at **1**.

The handler stores the SIGINT flag before cancelling the token
[SRC src/ls_bin/ctrl_c_handler.rs:36-52 @ 1cb6a67]. Only SIGINT is handled; a SIGTERM or SIGKILL
from a harness deadline terminates the process with the signal's default action.

The process runs on a default multi-thread tokio runtime [SRC src/main.rs:55-71 @ 1cb6a67]. The
`shutdown_background` at the end reads the `util_bin` Ctrl+C flag, not the `ls_bin` one, so it does
not apply to `ls`.

### Pipeline

The engine is three tasks joined by bounded channels
[SRC src/pipeline.rs:57-65 @ b745ccf]:

1. **Lister.** Spawns the storage task with its own bounded channel and applies filters and the
   `--hide-delete-markers`/`--show-objects-only` drops inline as entries arrive
   [SRC src/lister.rs:26-68 @ b745ccf].
2. **Aggregator.** With `--no-sort` it forwards each entry as it arrives
   [SRC src/aggregate.rs:41-74 @ b745ccf]. Without it, the default, it collects every entry into
   one `Vec`, sorts it once the lister finishes, and only then forwards
   [SRC src/aggregate.rs:76-132 @ b745ccf]. The default sort is by key
   [SRC src/config/args/mod.rs:807-816 @ b745ccf], compared as Rust `String`s, i.e. by UTF-8 bytes;
   at or above `--parallel-sort-threshold` entries (default 1,000,000) the sort is rayon's parallel
   sort [SRC src/aggregate.rs:144-169 @ b745ccf]. With `--all-versions` and one sort field, date is
   appended as a second key [SRC src/config/args/mod.rs:851-854 @ b745ccf].
3. **Display writer.** Formats each entry and writes it with `writeln!` to a `BufWriter` over
   process stdout, from inside the async task [SRC src/pipeline.rs:180-199 @ b745ccf]
   [SRC src/display_writer.rs:42-65 @ b745ccf].

All three channels are created with `--object-listing-queue-size` slots (default 200,000)
[SRC src/config/args/mod.rs:526-528 @ b745ccf] [SRC src/lister.rs:26 @ b745ccf].

Stage outcomes are reduced with display-writer errors first, then aggregator, then lister
[SRC src/pipeline.rs:80-127 @ b745ccf]; a failed stage cancels the token so the others stop.

### Requests

Each page is one `ListObjectsV2` (or `ListObjectVersions` with `--all-versions`) built from the
bucket, `max-keys` (default 1,000, range 1–1,000), and optionally prefix, delimiter, continuation
token, request-payer, `fetch-owner` and `OptionalObjectAttributes=RestoreStatus`
[SRC src/storage/s3/mod.rs:76-154 @ b745ccf] [SRC src/config/args/mod.rs:575-577 @ b745ccf]. No
`encoding-type` is set by s3ls-rs. Every page call increments one atomic API-call counter, which is
only logged at debug level at the end [SRC src/storage/s3/mod.rs:341 @ b745ccf]
[SRC src/pipeline.rs:70-73 @ b745ccf].

Each returned `Contents` element becomes an entry only if it has a key **and** a `LastModified`
that converts into the years −9999..9999. An element with no `LastModified` is dropped silently;
one outside the range is dropped with a `warn` [SRC src/storage/s3/mod.rs:955-978,1012-1015 @ b745ccf].
A `RestoreExpiryDate` outside that range is omitted from the entry with a `warn`
[SRC src/storage/s3/mod.rs:984-1009 @ b745ccf], and a bucket's `CreationDate` outside it is shown as
absent with a `warn` [SRC src/bucket_lister.rs:12-26 @ b745ccf]. Amazon S3 always returns
`LastModified`; the silent drop is a source-level completeness risk only against an endpoint that
omits it.

### Sequential pagination

`list_sequential` loops one page at a time on one prefix [SRC src/storage/s3/mod.rs:481-595 @ b745ccf].
Before every page it checks the token and waits on the optional rate limiter; the page is fetched
by `fetch_page_unless_cancelled`, which races the request against the token (`biased`, fetch polled
first) and returns `None` if cancellation wins [SRC src/storage/s3/mod.rs:331-355 @ b745ccf]. A
truncated page with no continuation token, or one whose next token equals the current token, is an
error, not a silent stop [SRC src/storage/s3/mod.rs:542-563 @ b745ccf].

### Parallel listing

Parallel listing is chosen when `--max-parallel-listings` is greater than 1, the listing is
recursive (no delimiter), and the bucket is not an Express One Zone directory bucket (name suffix
`--x-s3`) unless explicitly allowed [SRC src/storage/s3/mod.rs:441-478 @ b745ccf]. A non-recursive
listing, or `--max-parallel-listings 1`, is one sequential pagination with or without the `/`
delimiter.

The parallel walk is a recursion over the `/` hierarchy, one tokio task per prefix
[SRC src/storage/s3/mod.rs:598-795 @ b745ccf]:

- One semaphore with `max(--max-parallel-listings, 1)` permits gates every task
  [SRC src/storage/s3/mod.rs:838,870 @ b745ccf]. Defaults: 64 permits and
  `--max-parallel-listing-max-depth` 2 [SRC src/config/args/mod.rs:23-24,518-524 @ b745ccf].
- The root task acquires a permit and starts at depth 0 [SRC src/storage/s3/mod.rs:459-465 @ b745ccf].
- At depth `d ≤ max-parallel-listing-max-depth`, the task paginates its prefix **with delimiter
  `/`**, holding its permit; it emits the objects at that level as they arrive and accumulates
  every `CommonPrefixes` value of every page into one `Vec` [SRC src/storage/s3/mod.rs:636-723 @ b745ccf].
- When that level is exhausted it **releases its permit**, then spawns one task per collected
  sub-prefix into a `JoinSet` and awaits them all; each child acquires its own permit before doing
  anything [SRC src/storage/s3/mod.rs:725-776 @ b745ccf]. A child error or panic cancels the token
  and is returned [SRC src/storage/s3/mod.rs:778-790 @ b745ccf].
- At depth `d > max-parallel-listing-max-depth` the task runs `list_sequential` on its prefix **with
  no delimiter**, i.e. a flat scan of everything beneath it, and **holds its permit for the whole
  scan**, dropping it only after the scan returns [SRC src/storage/s3/mod.rs:620-634 @ b745ccf].

Consequences that follow from the code, none observed here:

- With the defaults, delimiter requests are issued at depths 0, 1 and 2 (three levels), and each
  prefix three `/`-components deep is a leaf scanned serially by one task. The README's wording,
  "discovers prefixes up to 2 levels deep", describes the same code
  [SRC README.md:876-884 @ b745ccf]; the delimiter phase spans "depth 0 to
  `--max-parallel-listing-max-depth`" [SRC README.md:690-701 @ b745ccf].
- The permit count is an upper bound on concurrent logical page fetches: every page fetch is
  made by a task that holds a permit (delimiter levels and leaf scans alike), and no task acquires
  a second permit, so there is no hold-and-wait between permits. It is not the achieved width.
  Tasks are spawned per prefix before they acquire a permit, so pending tasks can far outnumber
  permits; and a permit holder may be blocked on a full channel, waiting for a rate-limit token or
  handling a response with no request outstanding. Achieved width needs request instrumentation.
- The split is purely by the `/` hierarchy present in the data. A flat namespace yields no
  sub-prefixes and the whole listing is one sequential scan; a prefix tree whose objects are
  concentrated under one deep prefix is bounded by that one leaf's serial page chain. Upstream
  says the same of flat buckets [SRC README.md:145 @ b745ccf].
- Pagination is per parent. Each discovery task paginates its own prefix to the end, holding
  every common prefix it found in one `Vec`, before it spawns that prefix's children; a prefix with
  very many common prefixes is fully enumerated, and held in memory, before any of its children
  starts. There is no global level barrier: while one task is still paging its prefix, the
  descendants of a sibling that finished earlier can already be discovering or scanning, so
  branches at different depths overlap.

### The control flow, quoted

The permit handling, the split and cancellation are the parts of this engine a reader is most
likely to get wrong from a summary, so the code is quoted verbatim below (comments are upstream's).
Reading it in order:

- One semaphore of `max(--max-parallel-listings, 1)` permits is the only concurrency gate. The root
  task takes a permit in `list_dispatch` and passes it into `list_with_parallel`.
- In a discovery-level task the permit moves into `current_permit` and is held across every
  `fetch_page_unless_cancelled` and every `send_listed_entries` of that level's delimiter
  pagination; it is dropped by `drop(current_permit.take())` only after the last page.
- Only then are children spawned, one per collected sub-prefix, each acquiring its own permit
  inside its task before calling `list_with_parallel` one level deeper. The parent holds no permit
  while it awaits `join_next`, so a parent never waits on children while holding a permit.
- A leaf task (`depth > max_parallel_listing_max_depth`) at 1.4.3 awaits `list_sequential` and
  drops its permit afterwards; at 1.0.3 it dropped the permit first and then awaited the scan.
  `list_sequential` acquires no permit itself, so at 1.0.3 a leaf scan ran with no permit at all.
- With `--max-depth` set, the early return at `depth >= max_depth` releases the permit it was
  given on return; the boundary emission at `depth + 1 >= max_depth` runs after the level's permit
  has already been released.
- Every page fetch is a `tokio::select!` between the request and `cancellation_token.cancelled()`,
  `biased` toward the request; a cancelled fetch returns `Ok(None)`, and every caller treats
  `None` as "stop, successfully". The pipeline's result is then overridden by s7cmd's SIGINT
  check, so a Ctrl+C run exits 130 even though the engine returned `Ok(())`.
- A child's `Err` is not acted on at once. The parent first finishes spawning all its children,
  then awaits them with `join_next`; when it receives the error it cancels the token and returns
  it. Cancellation comes first, so siblings running concurrently may observe the token and stop
  on their own; returning then drops the `JoinSet`, which requests abortion of the siblings still
  in it, and those need not execute another token check. Tasks elsewhere in the tree stop
  cooperatively at their next token check. Ancestors see the error through their own
  `join_next` in turn [SRC src/storage/s3/mod.rs:778-790 @ b745ccf].

**Dispatch** [SRC src/storage/s3/mod.rs:447-466 @ b745ccf]:

```rust
        let use_parallel = self.max_parallel_listings > 1
            && self.delimiter.is_none() // recursive mode
            && (!self.is_express_onezone_storage()
                || self.allow_parallel_listings_in_express_one_zone);

        if use_parallel {
            debug!(
                bucket = %self.bucket,
                max_parallel = self.max_parallel_listings,
                max_depth = self.max_parallel_listing_max_depth,
                "Using parallel listing"
            );
            let permit = self
                .listing_worker_semaphore
                .clone()
                .acquire_owned()
                .await
                .expect("listing semaphore closed unexpectedly");
            self.list_with_parallel(mode, sender, max_keys, self.prefix.clone(), 0, permit)
                .await
```

**Semaphore size** [SRC src/storage/s3/mod.rs:838 @ b745ccf]:

```rust
        let semaphore_size = max_parallel_listings.max(1) as usize;
```

**Leaf branch, s3ls-rs 1.4.3** [SRC src/storage/s3/mod.rs:620-634 @ b745ccf]:

```rust
            // Beyond max parallel depth: switch to sequential with no
            // delimiter. Hold `permit` across the entire sequential scan so
            // this leaf listing counts against `max_parallel_listings`.
            // Releasing it before the scan (as this once did) let an unbounded
            // number of leaf scans run concurrently, ignoring the concurrency
            // limit. This cannot deadlock: `list_sequential` never acquires
            // another permit, and every parent task releases its own permit
            // before awaiting its children.
            if depth > self.max_parallel_listing_max_depth {
                let result = self
                    .list_sequential(mode, sender, max_keys, prefix, None)
                    .await;
                drop(permit);
                return result;
            }
```

**Leaf branch, s3ls-rs 1.0.3** [SRC src/storage/s3/mod.rs:580-586 @ bf42067]:

```rust
            // Beyond max parallel depth: switch to sequential with no delimiter
            if depth > self.max_parallel_listing_max_depth {
                drop(permit);
                return self
                    .list_sequential(mode, sender, max_keys, prefix, None)
                    .await;
            }
```

**Discovery level: the permit is held through the delimiter pagination** [SRC src/storage/s3/mod.rs:636-675 @ b745ccf] (the rest of the truncation check, lines 676–723, advances the continuation token or version markers and bails on a missing or repeated one; it is quoted in part under the sequential path above):

```rust
            let mut current_permit = Some(permit);

            // Paginate at this level with "/" delimiter to discover sub-prefixes
            let mut continuation_token: Option<String> = None;
            let mut key_marker: Option<String> = None;
            let mut version_id_marker: Option<String> = None;
            let mut all_sub_prefixes: Vec<String> = Vec::new();

            loop {
                if self.cancellation_token.is_cancelled() {
                    return Ok(());
                }

                if self.acquire_rate_limit().await {
                    return Ok(());
                }
                let Some(page) = self
                    .fetch_page_unless_cancelled(
                        mode,
                        max_keys,
                        prefix.as_deref(),
                        Some("/"),
                        continuation_token.as_deref(),
                        key_marker.as_deref(),
                        version_id_marker.as_deref(),
                    )
                    .await?
                else {
                    return Ok(());
                };

                // Send objects at this level
                if self.send_listed_entries(page.objects, sender, None).await? {
                    return Ok(());
                }

                // Collect sub-prefixes
                all_sub_prefixes.extend(page.sub_prefixes);

                if page.is_truncated {
```

**Release, then spawn and await the children** [SRC src/storage/s3/mod.rs:725-795 @ b745ccf]:

```rust
            // Release permit before spawning sub-tasks
            drop(current_permit.take());

            // At max_depth boundary: emit sub-prefixes as CommonPrefix entries
            // instead of recursing into them, mimicking non-recursive listing.
            // Send directly to avoid depth filtering in send_listed_entries.
            if let Some(max_depth) = self.max_depth
                && depth + 1 >= max_depth
                && !all_sub_prefixes.is_empty()
            {
                for sub_prefix in all_sub_prefixes {
                    if self.cancellation_token.is_cancelled() {
                        return Ok(());
                    }
                    if sender
                        .send(ListEntry::CommonPrefix(sub_prefix))
                        .await
                        .is_err()
                    {
                        return Ok(());
                    }
                }
                return Ok(());
            }

            // Spawn sub-tasks for each sub-prefix
            if !all_sub_prefixes.is_empty() {
                let mut join_set = JoinSet::new();

                for sub_prefix in all_sub_prefixes {
                    let engine = self.clone();
                    let sender = sender.clone();
                    let next_depth = depth + 1;
                    let sem = self.listing_worker_semaphore.clone();

                    join_set.spawn(async move {
                        let sub_permit = sem
                            .acquire_owned()
                            .await
                            .expect("listing semaphore closed unexpectedly");
                        engine
                            .list_with_parallel(
                                mode,
                                &sender,
                                max_keys,
                                Some(sub_prefix),
                                next_depth,
                                sub_permit,
                            )
                            .await
                    });
                }

                while let Some(result) = join_set.join_next().await {
                    match result {
                        Ok(Ok(())) => {}
                        Ok(Err(e)) => {
                            self.cancellation_token.cancel();
                            return Err(e);
                        }
                        Err(join_err) => {
                            self.cancellation_token.cancel();
                            return Err(anyhow::anyhow!("Listing sub-task panicked: {}", join_err));
                        }
                    }
                }
            }

            Ok(())
        })
    }
```

**Page fetch raced against cancellation** [SRC src/storage/s3/mod.rs:341-354 @ b745ccf]:

```rust
        self.api_call_counter.fetch_add(1, Ordering::Relaxed);
        tokio::select! {
            biased;
            page = self.fetcher.fetch_page(
                mode,
                max_keys,
                prefix,
                delimiter,
                continuation_token,
                key_marker,
                version_id_marker,
            ) => page.map(Some),
            _ = self.cancellation_token.cancelled() => Ok(None),
        }
```

**Sorted aggregation on cancellation** [SRC src/aggregate.rs:76-87 @ b745ccf]:

```rust
    async fn run_aggregate(&mut self) -> Result<()> {
        let mut entries = Vec::new();
        while let Some(entry) = self.rx.recv().await {
            if self.config.cancellation_token.is_cancelled() {
                return Ok(());
            }
            entries.push(entry);
        }

        if self.config.cancellation_token.is_cancelled() {
            return Ok(());
        }
```

**Exit-code order in s7cmd** [SRC src/ls_bin/mod.rs:71-104 @ 1cb6a67]:

```rust
    let result = pipeline.run().await;

    // Ctrl+C takes precedence over whatever the pipeline returned: once
    // SIGINT is received the run is "interrupted", even if the shutdown
    // also surfaced an error. Returned (not process::exit as upstream
    // does) so batch-run survives and buckets the line as skipped.
    if ctrl_c_handler::is_ctrl_c_received() {
        let duration_sec = format!("{:.3}", start_time.elapsed().as_secs_f32());
        debug!(duration_sec = duration_sec, "listing cancelled by user.");
        return Ok(SIGINT_EXIT_CODE);
    }

    match result {
        Ok(()) => {
            let duration_sec = format!("{:.3}", start_time.elapsed().as_secs_f32());
            debug!(duration_sec = duration_sec, "s7cmd ls has been completed.");
            Ok(0)
        }
        Err(e) => {
            // Broken pipe is expected when piped to head/tail — exit silently.
            if let Some(io_err) = e.downcast_ref::<std::io::Error>()
                && io_err.kind() == std::io::ErrorKind::BrokenPipe
            {
                return Ok(0);
            }
            let duration_sec = format!("{:.3}", start_time.elapsed().as_secs_f32());
            if is_cancelled_error(&e) {
                debug!("listing cancelled by user.");
                return Ok(0);
            }
            let code = exit_code_from_error(&e);
            error!(duration_sec = duration_sec, "s7cmd ls failed.");
            error!("{}", e);
            Ok(code)
```

### Retries, timeouts, signing

The SDK client is built from `aws_config::defaults(BehaviorVersion::latest())` with stalled-stream
protection enabled unless `--disable-stalled-stream-protection`, the region chain (explicit
`--target-region`, then profile, then the default chain), the standard retry mode with
`--aws-max-attempts` (default 10) and `--initial-backoff-milliseconds` (default 100), and the
optional `--target-endpoint-url` [SRC src/storage/s3/client_builder.rs:32-59,128-160 @ b745ccf]
[SRC src/config/args/mod.rs:27-28,545-551 @ b745ccf]. `--target-no-sign-request` installs
`no_credentials()` [SRC src/storage/s3/client_builder.rs:120-123 @ b745ccf]. s3ls-rs sets a
timeout configuration only when at least one of the four `--*-timeout-milliseconds` options is
given, and then sets only the given fields on the S3 client builder
[SRC src/storage/s3/client_builder.rs:23-25,164-191 @ b745ccf]. The SDK's own defaults under it
moved between the two subjects; see
[Dependencies on the request path](#dependencies-on-the-request-path). Retries happen inside the
SDK; the engine itself does not retry a failed page, and one failed page fails the run.

### Interruption

Since s3ls-rs 1.4.3 (s7cmd 1.11.0) a SIGINT during an object listing cancels the token, and each
page fetch races its request against the token in a `biased` select that polls the request first
[SRC src/storage/s3/mod.rs:319-355 @ b745ccf]. A fetch is abandoned only if cancellation wins
the select while its request is still pending; then the request future is dropped, which ends its
SDK retries. A request that becomes ready before the next poll — even after the token has fired —
wins the biased race instead, but `send_listed_entries` checks the token before every entry it sends, so that page can
contribute some, all or none of its entries before its loop stops
[SRC src/storage/s3/mod.rs:361-370,520-526,667-670 @ b745ccf]. Downstream, the stages
differ by phase [SRC src/aggregate.rs:76-131 @ b745ccf]: a sorted run cancelled while collecting
returns without emitting; one cancelled after sorting stops between entries, so the entries it had
already forwarded can reach stdout; the streaming path stops forwarding; the display writer, on its
next message after cancellation, flushes what it already formatted and returns
[SRC src/display_writer.rs:49-53 @ b745ccf]. s7cmd then exits 130 whatever the pipeline returned
(above). Bucket listing (no target) returns before the SIGINT handler is installed
[SRC src/ls_bin/mod.rs:45-64 @ 1cb6a67], so there a SIGINT takes the signal's default action. There
is no checkpoint or resume of any kind.

### Output

Formatter selection is `--json`, else `-1`/`--one`, else `--tsv`, else aligned text
[SRC src/pipeline.rs:183-191 @ b745ccf].

- **TSV** joins the non-key columns and then the key with tabs [SRC src/display/tsv.rs:16-21 @ b745ccf].
  For an object the columns are date, size, then the optional columns in a fixed order (storage
  class, ETag, checksum algorithm, checksum type, version id, …), key last
  [SRC src/display/columns.rs:113-141 @ b745ccf]. With `--show-etag` alone a row is
  `DATE<TAB>SIZE<TAB>ETAG<TAB>KEY`, the ETag with its surrounding quotes trimmed. The date is
  whole-second RFC 3339 in UTC with a `Z` suffix [SRC src/types/datetime.rs:49-62,90-131 @ b745ccf].
  A common-prefix row (non-recursive listing) has an empty date and `PRE` in the size column.
- **Text escaping.** Unless `--raw-output`, every control character (U+0000–U+001F, U+007F) in a
  key is written as the four characters `\xNN` [SRC src/display/mod.rs:68-108 @ b745ccf]. A key
  that literally contains the text `\x0a` and a key that contains a newline therefore print the
  same; a normalizer reading TSV cannot invert the escaping without that ambiguity.
- **NDJSON** (`--json`) writes one object per entry with `Key`, `LastModified`, `ETag` (quotes
  kept), `Size`, and `StorageClass`/checksum/owner/restore fields when present; the key is the raw
  string, escaped only by JSON [SRC src/display/json.rs:26-106 @ b745ccf]. `LastModified` uses the
  same whole-second UTC format.
- `--summarize` appends a total line (text) or a `{"Summary": …}` object (JSON)
  [SRC src/display/tsv.rs:30-44 @ b745ccf] [SRC src/display/json.rs:155-171 @ b745ccf].

### Memory

- Sorted (default) mode holds every listed entry in one `Vec` until the end
  [SRC src/aggregate.rs:76-83 @ b745ccf]; memory grows with object count.
- `--no-sort` keeps no listing-sized output buffer. Its queued entries between stages are bounded
  by three channels of `--object-listing-queue-size` messages each, which can fill under sustained
  backpressure from the output path [SRC src/pipeline.rs:57-59 @ b745ccf] [SRC src/lister.rs:26 @ b745ccf]. That bounds
  the queues, not streaming memory: each discovery level's `all_sub_prefixes` vector, one pending
  task per discovered prefix (spawned before it has a permit), every fetched page held while its
  sends are blocked, and, under `--max-depth`, the `emitted_prefixes` set are all outside it
  [SRC src/storage/s3/mod.rs:492,520-539,642-673,750-776 @ b745ccf]. How streaming memory scales is
  not established by source. Recorded samples exist — the v1.5.0 `--no-sort` smoke peaked at
  22.4 MB on 2,549 keys, and the 21 `--no-sort` rows of `2026-09-scale-diagnostics` each carry a
  `max_rss_kb` — but no memory was recorded at v1.11.0. Upstream states streaming memory "stays at ~84 MB regardless of object
  count" from its own measurement [SRC README.md:217-230 @ b745ccf]; that is upstream's run, not
  this study's.

### Environment variables

Nearly every `ls` option also reads an environment variable named after it (`RECURSIVE`,
`MAX_PARALLEL_LISTINGS`, `JSON`, `TSV`, `SORT`, …) [SRC src/config/args/mod.rs:118-581 @ b745ccf].
Since s3ls-rs 1.2.0 the positional target no longer reads `TARGET`. A container that inherits any
of these generic names changes the run without any argv difference; the capsule's
`FUNCTIONAL_ENV` and the harness base environment are what bound that.

## What changed between the two subjects

Comparison of the non-test code on the listing path, `v1.0.3..v1.4.3` (s3ls-rs) and
`v1.5.0..v1.11.0` (s7cmd `ls` frontend), each item checked against the release notes:

1. **Leaf scans hold their permit** (s3ls-rs 1.1.0, s7cmd 1.6.0). At v1.0.3 the depth check dropped
   the permit and then awaited the sequential scan [SRC src/storage/s3/mod.rs:580-586 @ bf42067];
   at v1.4.3 the permit is dropped after the scan returns
   [SRC src/storage/s3/mod.rs:620-634 @ b745ccf]. At v1.0.3, therefore, a leaf task still had to
   acquire a permit to start, but released it at once and then scanned without one, so permits
   gated only the start of leaf scans. Concurrent leaf scans were bounded by the leaf prefixes
   discovered so far, not by `--max-parallel-listings`, and the requests in flight could reach the
   permit-holding discovery requests (up to the configured width) plus every leaf scan running
   beside them. The release note for 1.1.0 describes the fix.
2. **In-flight cancellation** (s3ls-rs 1.4.3, s7cmd 1.11.0): `fetch_page_unless_cancelled` is new;
   at v1.0.3 a page request was awaited to completion, including all SDK retries, before the token
   was checked again.
3. **SIGINT exit 130** (s3ls-rs 1.3.0, ported into s7cmd 1.8.0 `ls_bin`). At s7cmd v1.5.0 there
   was no SIGINT override: an interrupted `ls` exited through the ordinary mapping — 0 when the
   pipeline returned success, an error rooted in `BrokenPipe`, or the engine's `Cancelled` error,
   otherwise the error's own code [SRC src/ls_bin/mod.rs:61-83 @ d589df7].
4. **`--rate-limit-api` exact rate** (s3ls-rs 1.1.0): the refill was `floor(rate / 10)` tokens per
   interval (one at rate 10); it is now scheduled to admit exactly the configured rate. This gates
   page fetches; SDK retries within a fetch are separate.
5. **`chrono` → `time`** (s3ls-rs 1.4.0): output format unchanged by construction
   [SRC src/types/datetime.rs:1-5 @ b745ccf]; `--filter-mtime-*` now accept only strict RFC 3339
   [SRC src/types/datetime.rs:19-29 @ b745ccf]. Timestamps now have three cases. A missing
   `LastModified` drops the entry silently at both versions. A value outside chrono's own range,
   roughly ±262,000 years, was dropped silently at v1.0.3 [SRC src/storage/s3/mod.rs:878,990-995 @ bf42067]
   and is dropped with a warning at v1.4.3. A value inside chrono's range but outside years −9999 to
   9999 was kept at v1.0.3 and is now dropped with a warning. `RestoreExpiryDate` and a bucket's
   `CreationDate` follow the same ranges, now omitted with a warning rather than dropped or omitted
   silently.
6. **Target validation** (s3ls-rs 1.2.0 and 1.4.1): `TARGET` is no longer read from the
   environment, and `s3://bucket?x` / `s3://bucket#x` are argument errors
   [SRC src/config/args/mod.rs:36-56 @ b745ccf].
7. **`s7cmd ls --version` removed** (s7cmd 1.10.0) [SRC src/cli.rs:486-491 @ 1cb6a67].

Unchanged across the two subjects **in s3ls-rs's and s7cmd's own code**, by the same comparison:
the dispatch rule, the parallel walk's shape and defaults (64 permits, depth 2, queue 200,000, sort
threshold 1,000,000, 10 attempts, 100 ms initial backoff, `max-keys` 1,000), the request builder
calls, pagination and its two loop guards, the sorted/streaming split, every formatter, and
control-character escaping. That is not a statement that request issuance is unchanged: the AWS
SDK and HTTP stack beneath those calls moved, and the next section says what that changes and
what is left unread.

## Dependencies on the request path

Versions resolved in each s7cmd lock file (`Cargo.lock` at `d589df7` and at `1cb6a67`):

| Crate | s7cmd v1.5.0 | s7cmd v1.11.0 |
| --- | --- | --- |
| `aws-config` | 1.8.18 | 1.13.4 |
| `aws-sdk-s3` | 1.137.0 | 1.163.0 |
| `aws-smithy-runtime` | 1.11.3 | 1.16.4 |
| `aws-smithy-runtime-api` | 1.12.3 | 1.22.1 |
| `aws-smithy-http-client` | 1.1.13 | 1.5.3 |
| `aws-smithy-types` | 1.5.0 | 1.9.5 |
| `aws-runtime` | 1.7.5 | 1.10.4 |
| `aws-sigv4` | 1.4.5 | 1.6.6 |
| `hyper` / `hyper-util` | 1.10.1 / 0.1.20 | 1.13.0 / 0.1.21 |
| `h2` | 0.4.15 | 0.4.21 |
| `rustls` | 0.23.41 | 0.23.48 |
| `tokio` | 1.52.3 | 1.54.1 |

The one change read on the list path is the SDK **behavior version**, because s3ls-rs asks for
`BehaviorVersion::latest()` [SRC src/storage/s3/client_builder.rs:36-46 @ b745ccf], and what
"latest" means moved with the crate (crates.io sources of `aws-smithy-runtime-api` and
`aws-smithy-runtime`, read on 2026-12-16; not git anchors, so not machine-checked here):

- `aws-smithy-runtime-api` 1.12.3, `src/client/behavior_version.rs:39-41`: `latest()` returns
  `v2026_01_12` — "enables retries by default for AWS SDK clients … sets a 3.1 second connect
  timeout for all clients".
- `aws-smithy-runtime-api` 1.22.1, `src/client/behavior_version.rs:41-77` (the function and the
  doc comments of the two versions it adds): `latest()` returns
  `v2026_11_17`, which adds a default read timeout bounding dispatch to response headers — "5
  minutes generally … and no timeout at all for services where any bound would break normal
  usage … so S3 applies none" — on top of `v2026_11_10`, which "updates retry behavior per the
  Retry Behavior 2.1 spec": 50 ms base backoff for non-throttling errors, retry token costs 14/5,
  no connection poisoning on HTTP 5xx, and a bounded `x-amz-retry-after`.
- `aws-smithy-runtime` 1.16.4, `src/client/defaults.rs:38,264-281,338-345`: the 3.1 s
  `DEFAULT_CONNECT_TIMEOUT` is applied to every client at `v2026_01_12` or later (so at both
  subjects; `aws-smithy-runtime` 1.11.3 carries the same constant at line 38), and the default
  retry configuration gains `RetrySpec::v2_1()` and `ReconnectMode::ReuseAllConnections` at
  `v2026_11_10` or later.
- `aws-smithy-types` 1.9.5, `src/retry.rs:584-592`: a `RetryConfig` whose `retry_spec` (or `reconnect_mode`) is unset
  takes it from a lower configuration layer. s3ls-rs's own `RetryConfig::standard()` leaves it
  unset (`RetryConfig::standard()`, `src/retry.rs:432-442`), so the v1.11.0 client plausibly runs the
  Retry Behavior 2.1 spec under s3ls-rs's explicit 10 attempts and 100 ms initial backoff. The layer
  order that would make that certain was not traced.
- `aws-smithy-runtime` 1.16.4, `src/client/retries/strategy/standard.rs:137-145`: when a retry spec
  is present, the backoff base for a **non-throttling** retryable error is the spec's own
  non-throttling initial backoff, and the configured `initial_backoff` applies only to throttling
  errors. So if the spec is inherited as above, s3ls-rs's `--initial-backoff-milliseconds 100`
  governs throttling retries only at v1.11.0, and other retryable errors back off from the spec's
  base (50 ms per the behavior-version note) — a difference from v1.5.0 that no flag in argv shows.

Consequences, all from source and none observed: the connect-timeout default the adapter's
`--connect-timeout-milliseconds 15000` replaces is the same 3.1 s at both subjects; S3 list
requests get no new read timeout; the retry behaviour under errors and throttling probably differs
(non-throttling backoff base, token-bucket costs, no connection poisoning on 5xx), which bears on any comparison of error-path
behaviour between the v1.5.0 rows and a v1.11.0 re-run. Not traced: the effective layer composition of the retry
configuration, the retry classification of specific errors, and the rest of the SDK and HTTP stack
changes in the table — connection pooling and reuse, HTTP/2 use, TLS, signing, response parsing.

## Image identity, observed directly

Full record: [`../../receipts/observations-v1.11.0/image/observation.md`](../../receipts/observations-v1.11.0/image/observation.md)
(an observation, not a receipt).

- The capsule recipe and the toolbox's `s7cmd_install` stage were built locally with the new pin;
  `ADD --checksum` accepted the archive.
- `s7cmd --version` prints `s7cmd 1.11.0 (1cb6a67a x86_64-unknown-linux-gnu), rustc 1.100.1`. The
  commit prefix matches the `v1.11.0` tag, so the release binary carries its own build commit
  (the v1.5.0 groundwork image, built from source without `.git`, printed a blank hash).
- `s7cmd ls --version` is an argument error (exit 2), as the source predicts.
- `s7cmd ls --help` differs from the v1.5.0 capture only in the `TARGET` env line, the removed
  `-V/--version`, a help sentence on size suffixes, and hidden credential env values. Every flag
  the adapter emits is present and every printed default is unchanged.

## The adapter against the real binary

`adapter/command.py` emits `ls`, `-r`, `-vv`, `--disable-color-tracing`, `--tsv`,
`--show-storage-class`, `--show-etag`, `--json`, `-1`, `--no-sort`, `--all-versions`,
`--max-depth`, `--max-parallel-listings`, `--max-parallel-listing-max-depth`,
`--target-no-sign-request`, `--target-region`, `--target-endpoint-url`,
`--target-force-path-style`, `--connect-timeout-milliseconds`, `--aws-max-attempts`, and a
`s3://bucket/prefix` target that always contains the `/` after the bucket, so the 1.4.1 `?`/`#`
rule cannot reject it. All are in the v1.11.0 help. `adapter/normalize.py` parses the TSV column
order date, size, storage class, ETag, [version id], key; the aligned layout's fixed 25- and
14-character columns; NDJSON `Key`/`Prefix`/`Size`/`ETag`/`LastModified`/`StorageClass`; and `-1`
lines. None of those formatters changed between the subjects (the comparison above), and
`W_DATE = 25`, `W_SIZE = 14` are unchanged [SRC src/display/aligned.rs:12,15 @ b745ccf]. No
adapter flag or query had rotted with the version move. An independent review of the retarget
change identified defects the adapter had carried since before the retarget, fixed here:

- The command adapter compiled `concurrency` and `parallel_depth` above 65,535 and
  `aws_max_attempts` above 4,294,967,295 into argv, although s3ls-rs parses them as `u16`, `u16`
  and `u32` [SRC src/config/args/mod.rs:518-524,545-547 @ b745ccf]; they are now refused before argv
  is built.
- The normalizer split TSV rows on tabs and took the last field as the key with no field-count
  check, so a row one field short emitted its ETag as the key and a surplus TAB cut a key short;
  the aligned parser skipped a short row silently. Counting and normalizing now share one framing
  check (exact field count per mode, `PRE` and `DELETE` layouts, date and decimal size on object
  rows, the aligned separators) and refuse a malformed row.
- s7cmd writes a control character in a key as `\xNN` with lowercase hex
  [SRC src/display/mod.rs:78-99 @ b745ccf], so a text-mode key holding that sequence is ambiguous
  with the literal characters. The text modes now refuse such a key, as the swath adapter refuses
  its own escapes; `recursive-json` carries it losslessly.
- Counting and normalizing had disagreed on some rows. The text modes now share one parser that
  applies the framing checks, a whole-row UTF-8 check and every emit-boundary field check; the
  JSON count applies those field checks in SQL, honouring the contract's `-` sentinel as the emit
  boundary does; and normalization spools its output so a refusal leaves none. A property test
  feeds every mode a pool of valid rows and refusal classes, alone and beside an accepted row, and
  asserts that both paths accept and refuse identically.

The docstrings were also corrected: what the concurrency ceiling bounds, `--max-depth 1` by its
actual dispatch path (parallel, or sequential at concurrency 1 or on an Express One Zone bucket)
rather than as one call, the `chrono` reference for the timestamp spelling, and the
connect-timeout comment, which had reported failures no committed record holds.

That review of the retarget change has no committed record with resolutions, as the v1.5.0
ledger's review does, so the [README](../../README.md)'s caveat that this ledger has not yet had
the earlier ledger's independent review still applies.

Every declared listing mode was then run on the capsule image against
`s3://noaa-normals-pds/normals-hourly/` and read back through the normalizer, and `bucket-list`,
which takes no target, ran as an anonymous `ListBuckets` probe:
[`../../receipts/observations-v1.11.0/adapter-modes/observation.md`](../../receipts/observations-v1.11.0/adapter-modes/observation.md).
The outcomes fall into three groups: the seven recursive listing modes (`recursive-tsv`,
`recursive-tsv-nosort`, `recursive-aligned`, `recursive-json`, `recursive-one`,
`recursive-one-nosort`, `all-versions`) normalized to 2,549 rows and one key-set digest
(`e71289eb3c4e0dc0…`, the same digest the Swath capsule's own observation records for this
prefix); `max-depth` and `shallow-tsv` normalized to the same six common prefixes; and
`bucket-list` got the anonymous `307` and exit 1 it got at v1.5.0, with no rows. An observation on
one prefix, not a receipt and not a completeness check, and no peak memory was recorded. After the
normalizer gained its framing checks, the same modes were re-run on the same image and gave the
same counts and key-set digests (see the observation's clarification). The prefix's keys are at
most two `/` levels below the start prefix, so with the default fan-out depth of 2 the walk never
reaches the leaf branch at depth 3: this observation exercises neither engine's leaf-permit
handling and cannot qualify the fix (see [`../../docs/running.md`](../../docs/running.md#coverage-needed-to-qualify-the-leaf-permit-fix)).

Not run: the full eleven-subject toolbox build, the benchmark worker, the replay endpoint path
(`--target-endpoint-url`/`--target-force-path-style`), any signed listing, any scale or timing
measurement, and any interruption.

## Reconciling the existing capsule

Read only after the derivation above. The capsule's ledger carries a frozen migration stratum
(`legacy_origins` on every claim), so the retarget follows the swath precedent of keeping every
claim ID and rewriting a statement to the current subject where it moved, rather than adding IDs:
an added claim would need a legacy origin, and none of the new facts has one. Facts that no claim
owns (the silent drop of an entry without `LastModified`, the environment-variable surface, the
level-at-a-time spawning, the escape ambiguity in text output) are stated in
[`../../docs/mechanism.md`](../../docs/mechanism.md) with inline anchors and in this record.

Rules applied:

- **No statement may lose the v1.5.0 subject.** The groundwork receipts and every s7cmd row of the
  2026-09-scale-diagnostics release ran v1.5.0 / s3ls-rs 1.0.3. Where a proposition differs
  between the subjects, the claim now states both, and its evidence cites both commits.
- **s3ls-rs anchors at `bf42067` are kept beside the new `b745ccf` anchors**, so each mechanism
  claim is checkable at both engines. Ten of them cited `config/…` or `display/…` without `src/`;
  they were corrected to `src/` at `bf42067` with their line numbers unchanged (each was checked
  to land on the cited content), the anchor debt PR #33 recorded.
- **s7cmd anchors at `d589df7` were removed from the ledger.** The validator requires every
  `tested-variant` source anchor to sit at the tested revision and every `upstream` anchor to sit
  in the s3ls-rs repository, so a v1.5.0 s7cmd anchor cannot stay in `claims.json` once the tested
  revision moves. Each affected claim gained the equivalent `1cb6a67` anchor and a documentation
  pointer to [`../report.md`](../report.md), where the `d589df7` anchors remain.
- **Receipts are untouched.** The v1.11.0 evidence is a new, version-named observation directory,
  `receipts/observations-v1.11.0/`; nothing under `receipts/smoke/` changed.

Per-claim outcome (status and disposition after the retarget; "moved" = statement rewritten):

| Claim | Status | Disposition | What changed |
| --- | --- | --- | --- |
| `version-is-1-5-0` | supported | corrected | moved: tested version is v1.11.0; v1.5.0 kept as the records' subject |
| `engine-version-is-1-0-3` | supported | corrected | moved: engine is 1.4.3; 1.0.3 kept as the records' engine |
| `ls-is-s3ls-rs-crate` | supported | corrected | moved: pin `=1.4.3` (`=1.0.3` at v1.5.0); re-anchored |
| `language-is-rust` | supported | retained | moved: rust-version 1.100.0 (1.91.1 at v1.5.0) |
| `s3ls-rs-still-released-standalone` | supported | retained | moved: latest standalone tag v1.4.3 |
| `cli-surface-omits-auto-complete-shell` | supported | contradicted | moved: per-subcommand `--version` also removed (s7cmd 1.10.0) |
| `runtime-equivalence-is-inferred` | unverified | retained | moved: "two known divergences" → "known CLI and process divergences" |
| `process-wrapper-drops-exit-helper` | supported | retained | moved: adds the 130-returned-not-exited divergence |
| `modes-and-tunables-inventoried` | supported | corrected | moved: adds the v1.11.0 help capture and round-trip observation |
| `api-calls-is-page-fetch-count` | supported | corrected | moved: increment now inside `fetch_page_unless_cancelled` |
| `sequential-path-loop` | supported | retained | moved: page fetch raced against cancellation at 1.4.3 |
| `parallel-path-algorithm` | supported | retained → **corrected** | moved: leaf permit held at 1.4.3; released early at 1.0.3 (PR #33's correction, carried) |
| `tunable-defaults` | supported | retained → **corrected** | moved: same numbers; refill facet no longer current |
| `default-mode-buffers-all` | supported | retained → **corrected** | moved: three queues bound queued messages only; other buffers listed; total streaming memory unverified (both engines) |
| `no-crash-resume` | supported | retained → **corrected** | moved: object-listing SIGINT exits 130 and abandons a pending request; phase-dependent output; v1.5.0 used its ordinary exit mapping; bucket listing has no handler |
| `bucket-listing-mode-parameters` | supported | retained → **corrected** | moved: paginated `ListBuckets`, internal `MaxBuckets=1000` omitted for custom endpoints, prefix filter the only public control (both engines) |
| `bucket-listing-internals-unread` | unverified | retained | moved: the request parameters are now read; credentialed listing and directory-bucket details remain open |
| `sort-uses-rayon-past-threshold` | supported | retained | moved: rayon at or above the threshold (`>=`), not past it |
| `max-depth-one-emits-pre-one-call` | confirmed | retained | moved: bound to the one recorded v1.5.0 root run; the mechanism is one pagination, not one call |
| `rate-limit-floor-and-refill` | supported | retained → **contradicted** | moved: refill sustains the exact rate since 1.1.0 |
| `dependency-inventory` | supported | retained | moved: `chrono` → `time`; SDK 1.137.0 → 1.163.0 |
| the remaining mechanism and output claims | unchanged | unchanged | re-read at `b745ccf`, `b745ccf` anchors added beside `bf42067` |
| 7 confirmed claims on v1.5.0 receipts | confirmed | unchanged | moved: statement and qualification name the v1.5.0 subject; receipts untouched |
| `smoke-never-crossed-sort-threshold`, `no-container-image-found-check-incomplete` | supported | unchanged | moved: the run or image they describe is named as v1.5.0 |
| `retry-uses-sdk-standard` | supported | retained | qualification: SDK connect-timeout default read; behavior-version move noted |
| identity, documentation and unverified claims | unchanged | unchanged | qualification notes where the v1.11.0 fact was or was not re-checked |

`no-crash-resume` is `corrected` rather than `contradicted` because its core proposition — one
shot, no persisted state, no resume — holds at both subjects; only its exit-code facet reversed.
`rate-limit-floor-and-refill` exists for the refill facet, which reversed, so it is
`contradicted`.

`tool.json`: the tested version is 1.11.0 (provenance: the image observation), the revision is
`1cb6a67…` (this record), `smoke_execution_status` moves from `ran` to `not-run` and
`verification_status` from `passed` to `not-attempted`, because no harness smoke and no verifier
has run against v1.11.0 — the direct observations support claims but are not smoke, and the
twelve v1.5.0 runs and their PASSes stay where they are, in `smoke-modes-all-pass` and the
README's groundwork layer — and the observation directory joins the evidence roots.

Every `confirmed` claim rests on a v1.5.0 receipt, and each now names v1.5.0 in its statement, not
only its qualification, so none can be read as a confirmation of v1.11.0. Every proposition about
v1.11.0 is `supported` at most until a committed run record of v1.11.0 exists. Claims that
describe how the study installed or ran the tool were checked against the new recipe: the build
and smoke-image claims (`builds-from-own-dockerfile`, `no-container-image-found-check-incomplete`,
`smoke-modes-all-pass`) are scoped to v1.5.0, and the v1.11.0 install path is stated in
`version-is-1-5-0` and `repo-is-canonical`.

## Cross-check against PR #33

Read after the derivation and the reconciliation table above were written. PR #33
(`research/s7cmd-update`, 2026-10-15) researched s7cmd v1.8.5 / s3ls-rs 1.3.4 and corrected the
registered ledger. Agreement and differences:

- **Old-engine correction — agreed and carried.** At `bf42067` the leaf branch drops its permit
  and then awaits `list_sequential` [SRC src/storage/s3/mod.rs:580-586 @ bf42067]; re-verified
  here. PR #33 cited lines 580–587; line 587 is blank, so the anchor here is 580–586. The claim
  keeps its ID, stays `supported`, and becomes `corrected`, as PR #33 had it. The open-questions
  caveat on how the historical records may be read is carried into
  [`docs/open-questions.md`](../../../../docs/open-questions.md#s7cmd-historical-deep-leaf-concurrency),
  rewritten for the new subject (the anchor-debt paragraph is dropped because the debt is fixed).
- **Fix version — agreed.** PR #33 placed the fix in s3ls-rs 1.1.0; the 1.1.0 release note and
  the non-test diff agree, and the 1.4.3 code still holds the permit through the scan.
- **Exit 130 — agreed.** PR #33 recorded the changed Ctrl+C exit for 1.8.5; at 1.11.0 the same
  code path also abandons a page request that is still pending when cancellation wins its select
  (new in 1.4.3, after PR #33).
- **Not carried:** the 1.8.5 research file, its separate research ledger, and its 1.8.5-specific
  README, mechanism and running text. They describe a subject this capsule never registered.
- **Carried:** PR #33's version-independent fixture-coverage analysis — why the
  one-slash replay canary, the prefix-scoped smoke and the `--max-depth 1` smoke cannot reach the
  depth-3 leaf branch, why the full-root smoke can but records no width — and its requirements for
  a fixture that could qualify the fix. Both are carried, re-anchored at both engines, in
  [`../../docs/running.md`](../../docs/running.md#coverage-needed-to-qualify-the-leaf-permit-fix),
  with the v1.11.0 `normals-hourly/` observation added to the list of records that cannot qualify
  it.
- **Differences in emphasis, not in fact:** PR #33's "current" defaults and output-compatibility
  findings were source-only; here the defaults and flag surface are additionally observed in the
  v1.11.0 help capture, and the output path in the round-trip observation.

## What this record does not establish

- Nothing about listing speed, memory at scale, or achieved request width at v1.11.0: no
  benchmark, campaign, or Batch run was made, and the 2026-09 release rows remain v1.5.0 rows.
  Whether holding the leaf permit makes s7cmd faster or slower on any fixture is open; so is
  whether the v1.5.0 rows actually ran wider than their configured width.
- Nothing about correctness beyond one 2,549-key prefix's count and key-set agreement.
- Of the SDK and HTTP stack changes between the two lock files, only the behavior-version
  defaults were read (above): the connect-timeout default, the read-timeout exemption for S3 and the
  Retry Behavior 2.1 defaults. Not traced: how the configuration layers compose into the effective
  retry policy under s3ls-rs's explicit settings, the retry classification of specific errors,
  connection pooling and reuse, HTTP/2 use, TLS, signing, and response parsing.
- Upstream's own performance and memory figures are upstream's runs, quoted as such.
