# Observation — the FourCast screen fixture against Daft's glob filter

[OBS local fixture audit] A preserved observation of the fixture, not of Daft.
It reads every key of the SeekParquet dataset the FourCast screen serves and
applies the transcription of Daft 0.7.26's `should_return` that the other
observations use for their expectations (`daftobs.glob_filters`, from
`src/daft-io/src/object_store_glob.rs:301-333` @aad22b9), together with the
key shapes the source reading names as hazards. It is the basis of the staged
count in the screen addendum's plan.

Date (UTC): 2026-12-16.

## What ran

From the repository root, on a local copy of the dataset whose `manifest.json`
hashes to `eb0e7f5af5a2dca9bf1b733572dcb3deef8b6573478021280c0627b6401f6684`
(the plan's `fixture_sha256`; `audit.py` refuses any other) and whose one part
hashes to `16152e99d2a05e5e7235034ef5b54b1bf9e8901b76013df03d59afa68f303015`,
the conversion the screen plan's audit page records:

```sh
uv run python tools/daft/receipts/observations-v0.7.26/fourcast-filter-audit/audit.py \
  DATASET_DIR tools/daft/receipts/observations-v0.7.26/fourcast-filter-audit/summary.json
```

## Result

The fixture is not committed; `audit.py` checks its manifest digest, and the
record, [`summary.json`](summary.json), holds every count below.

[`summary.json`](summary.json): 4,081,170 rows; **0** that Daft's glob filter
drops (no key ends in `/`, and no file name is `_metadata`, `_common_metadata`
or `_success`, ends `.crc`, or starts `_started` or `_committed`, in any case);
0 keys with a repeated or leading `/`; 0 keys holding a character XML 1.0 cannot
carry; 0 null sizes; every key valid UTF-8. One object sits at the root; the
rest fall under 669 top-level prefixes, every one of which has sub-prefixes
(three have one, eight have two, 28 have three, 630 have four).

So the expected Daft count on this fixture is the manifest's 4,081,170, with
no exclusion. That is an expectation computed from source and the fixture;
whether Daft reaches it is what the screen cell observes.

The audit also applies `daftobs.expected_requests`, a model of the `**` walk
read from source (delimiter pages of 1,000 entries until a directory's
common-prefix count exceeds 1,024 over its fan-out, then one flat chain for the
subtree). On this entry's replay fixtures the model gives exactly the requests
the server counted (34 delimiter for `daft-awkward`; 2 delimiter and 2 plain for
`daft-wide`; 111 delimiter and 10 plain for `daft-tree`;
[`../replay/observation.md`](../replay/observation.md)). On FourCast it gives
**673 delimiter requests (`structure_probe`) and 4,536 plain pages
(`worker_page`) in 667 flat chains**: the root's 669 prefixes stay under the
root threshold, each child's threshold is 1,024 / 669 = 1, and every child with
two or more sub-prefixes falls back to a flat chain of its own subtree. That is
a model's expectation for a run with no retries, not an observation.
