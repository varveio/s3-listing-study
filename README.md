# S3 Listing Study

A community notebook on one narrow question: **how do the various tools that
list an S3 bucket actually behave when the bucket is big?**

Listing sounds trivial until a bucket has a hundred million objects. Then it
matters whether a tool pages through the keys one request at a time, splits
the work across prefixes, or splits it across the keyspace, and whether it
keeps every key in memory while it does so. There are a lot of opinions
about this in blog posts and issue trackers, and not many runs anyone can
check. This repo is an attempt to fix that: install each tool, read how it
works, run it, and write down what happened, with enough detail that you can
check us.

## What we found

In December 2026 we ran thirteen tools against copies of five real buckets,
from 4 million to 143 million keys.

- **On a small bucket every tool works.** All thirteen returned the full
  count on the 4-million-key bucket.
- **Past that, what matters is how a tool splits the work**: one request at
  a time, folder by folder, or by cutting the key space into ranges.
- **Tools that walk folders depend on the bucket's shape.** On a bucket with
  no folders one of them was killed with its memory at 99.8 % of the limit
  and two fell back to a single chain of requests; on a bucket of many small folders two of them sent 18
  to 36 times the minimum number of requests.
- **Tools that split the key space completed every bucket they ran on**,
  three of the four within twice the minimum number of requests.
- **Memory differs by more than ten times between tools**: recorded peaks
  ran from the measurement floor of about 50 MiB to nearly 3 GiB on the same
  buckets.

There is no speed ranking, on purpose; the results page says why.
**[Read what we found →](RESULTS.md)**

In December, Swath (the Go implementation, and the only tool run at this
size) listed five public buckets on live S3, from 0.70 to 10.29 billion
keys. Each ran once on its own 64-vCPU VM at a tuned 2,048 workers (Swath's
default is 64), writing one globally sorted Parquet dataset; the largest
took 1,537 seconds.
**[The live scale runs →](RESULTS.md#a-billion-keys-and-more-on-live-s3)**
September 2026's Java-era runs of the same buckets are in the
**[September summary →](docs/results-2026-09.md)**

## Who is behind this

We are the people who build [Swath](https://github.com/varveio/swath), one of
the tools in the study. We started this because we kept repeating claims
about other tools that we could not back up with a run, and that bothered us.
So, yes, we have a horse in this race, and every page says so. What we can
offer instead of neutrality is transparency: the same harness and the same
rules for every tool, every run published including the ones where Swath
looks bad or the instrument broke, and an open invitation to anyone who knows
a tool better than we do to fix our setup.

For the story of how Swath and this study grew out of the same work, read
[How I built swath: listing a billion S3 objects in 4 minutes](https://sagi.org/posts/how-i-built-swath/).
The post provides background; the committed run records and release report
remain the evidence for the findings.

This is a side project run out of curiosity, not a sales comparison. Nobody
is being crowned. If you maintain one of these tools and we got it wrong,
[please tell us](CONTRIBUTING.md); that is the most useful contribution this
repo can get.

## What you can and cannot take from it

- **Take:** which tool completed which bucket, how many keys it returned,
  how many requests it sent, how much memory it used, and where the study
  chose not to go further.
- **Do not take a speed ranking.** Most runs went through a replay server
  that imitates S3 with a fixed delay per request, most ran once, and the
  tools were not set up identically. Each release's `manifest.json` states
  what the release may be read to claim.
- **Do not take a promise of reproducibility.** You can audit every run (its
  command, versions, image digests, outcome), but the recorded listings and
  the raw logs are not published, so you cannot rerun the identical
  experiment from this repo alone.

## How to read this repo

| You want | Go to |
| --- | --- |
| The short version | [`RESULTS.md`](RESULTS.md) |
| The detailed findings and their supporting attempts | [December 2026](docs/results-2026-12.md), [September 2026](docs/results-2026-09.md) |
| One release in full | the reports under [`results/`](results/README.md) |
| How one tool lists, and how it did here | [`tools/`](tools/README.md), one page per tool |
| How the replay server works and where it is wrong | [`docs/instrument.md`](docs/instrument.md) |
| The plan, written before the runs, and its dated changes | [`docs/methodology.md`](docs/methodology.md) |
| The harness itself | [`benchmark/`](benchmark/README.md) |

Every tool page has the same shape: what the tool is, how its listing works
under the hood (with links into its source), what we saw when we ran it, and
what is still open.

## How we work

- **Read first, run second.** Documentation, then source when the docs are
  silent, then a real run. A claim from source stays labelled as a claim
  from source until a run confirms it.
- **The plan came before the runs.** [`docs/methodology.md`](docs/methodology.md)
  was written before the comparative runs, and later changes are dated and
  explained.
- **Every run is a record.** Version, image digest, exact command, machine,
  fixture, exit code, row count, wall clock, peak memory. Failed and
  cancelled runs stay in the data.
- **Swath gets no special treatment.** Same harness, same limits, same
  publishing rules. When the instrument broke, it broke against Swath, and
  the numbers are published as they are.
- **We try to find a good setup for every tool**, not just defaults. Where a
  tool needs help the harness gives it (shards for s5cmd, cut-points for
  s3-fast-list), and that help is disclosed wherever the result appears.
- **Maintainers get the benefit of the doubt.** If something surprises us we
  ask before we write it up, and reproducible problems get filed upstream.

## Running the checks

Everything here is Python. The tests use committed synthetic fixtures and
need no bucket, no credentials and no network.

```sh
uv sync            # or: python3 -m venv .venv && .venv/bin/pip install -e .
uv run pytest      # the whole suite
uv run python -m benchmark.public_validate --release-dir results/2026-12-functional-screen
uv run python -m benchmark.public_validate --release-dir results/2026-09-scale-diagnostics
```

The last line checks a published release from the committed files alone:
checksums, structure, and that no row is labelled a measurement without
earning it.

## Contributing

Corrections beat additions. If a tool page describes your tool wrongly, if
we ran it in a silly configuration, or if a claim on a page does not match
the row it cites, open an issue or a pull request.
[`CONTRIBUTING.md`](CONTRIBUTING.md) says how to tell us we got your tool
wrong, what helps us reproduce a result, and the few rules we keep.

## License

[Apache-2.0](LICENSE). Copyright 2026 Varve Systems Ltd.

The tools evaluated here belong to their respective authors and are used
under their own licenses; no third-party source is vendored, save one
upstream build recipe carried verbatim
(`tools/s3-fast-list/build/Dockerfile`, MIT-0). See [`NOTICE`](NOTICE) and
[`THIRD-PARTY.md`](THIRD-PARTY.md).
