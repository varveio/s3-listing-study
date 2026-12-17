# Campaign receipt draft: fc-screen

- Suite: `campaign-2026-12`
- Purpose labels: diagnostic
- Resolved cases: 20
- Attempts: 21

| attempt | tool | implementation | mode | purpose | provider | evidence | subject exit | worker exit | rows | wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| aws-cli.33f3194f1d58.s1 | aws-cli | tools/aws-cli/ | s3api-v2-text | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 767.356511 |
| minio-mc.188f3ca76fb1.s1 | minio-mc | tools/minio-mc/ | recursive-json | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 473.817123 |
| s3kor.e51a39b221c9.s1 | s3kor | tools/s3kor/ | list | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 420.48278 |
| ps3.10584f53708d.s1 | ps3 | tools/ps3/ | list | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 370.284185 |
| ps3.0b5e4e28d5ae.s1 | ps3 | tools/ps3/ | list | diagnostic | FAILED | MISSING | - | - | - | - |
| s3p.e932cd6e2002.s1 | s3p | tools/s3p/ | ls-raw | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 151.052234 |
| s3p.eb6e7222bc60.s1 | s3p | tools/s3p/ | ls-raw | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 123.815395 |
| s7cmd.8e506aee29f3.s1 | s7cmd | tools/s7cmd/ | recursive-tsv-nosort | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 251.123015 |
| s7cmd.f47bf138c161.s1 | s7cmd | tools/s7cmd/ | recursive-tsv-nosort | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 244.692154 |
| swath.f7bfce5dfec9.s1 | swath | tools/swath/ | list-tsv | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 26.072178 |
| swath.2acf57b2d50a.s1 | swath | tools/swath/ | list-tsv | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 10.383601 |
| rclone.31f17338721a.s1 | rclone | tools/rclone/ | recursive-fastlist | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 434.919421 |
| rclone.83e61925433d.s1 | rclone | tools/rclone/ | recursive-walk | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 81.199433 |
| rclone.8c9f50840322.s1 | rclone | tools/rclone/ | recursive-walk | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 70.342221 |
| s5cmd.0e182c90f9cf.s1 | s5cmd | tools/s5cmd/ | recursive-with-dirs | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 462.82431 |
| s5cmd.aa2e95836603.s1 | s5cmd | tools/s5cmd/ | fanout-fixture-with-dirs | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 435.061948 |
| s5cmd.8d2cb472a090.s1 | s5cmd | tools/s5cmd/ | fanout-fixture-with-dirs | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 448.657116 |
| s3-fast-list.a0096d44a5ba.s1 | s3-fast-list | tools/s3-fast-list/ | list | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 430.123135 |
| s3-fast-list.330a0615f9a1.s1 | s3-fast-list | tools/s3-fast-list/ | list-hinted-fixture | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 50.070872 |
| s3-fast-list.be461f30ca65.s1 | s3-fast-list | tools/s3-fast-list/ | list-hinted-fixture | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 | 40.341237 |
| ps3.0b5e4e28d5ae.s2 | ps3 | tools/ps3/ | list | diagnostic | SUCCEEDED | BOUND | 124 | 0 | None | 1800.011916 |

> Draft only: this is a factual export of recorded state and bound evidence. It does not promote a claim or turn diagnostics into measurements.

## Disclosure: a Swath constant tuned on the FourCast bucket

The Swath rows here ran Swath v0.6.0, whose range engine caps a bounded
range's structure probe at two folder levels (`structureLevels = 2`), a
constant its source attributes to the FourCast bucket: "on fourcastnetgfs the
first two levels gave 93 % of the folder pivots, so the probe stops there"
(`internal/source/keyrange/structure.go:37-41`, applied at `:103-119`, at
v0.6.0). The open frontier follows a separate rule that can probe the scope
root and two further folders (`:78-94`, chosen at `:161-165`). It is an
implementation constant, not a command-line setting, and no cell compensates
for it ([`docs/methodology.md`](../../docs/methodology.md), the 2026-12-16 addenda change;
the [NARA plan's header](../../benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml)).

## Disclosure: s7cmd's inherited connect timeout

Every s7cmd attempt here (both: `s7cmd.8e506aee29f3.s1`,
`s7cmd.f47bf138c161.s1`) ran with `--connect-timeout-milliseconds 15000`, as
its recorded argv shows. That is inherited study setup, fixed in the adapter and
outside the plan's width and depth settings; it replaces the AWS SDK's default
of 3.1 s, no committed run record states why it was chosen, and it is a
non-default setting most other tools do not get
([`tools/s7cmd/docs/running.md`](../../tools/s7cmd/docs/running.md)).

## Public projection

This is the first rung of the 2026-12 functional screen, run from
[`benchmark/plans/campaigns/fourcast-replay/go-screen/`](../../benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml)
and exported by `python -m benchmark.receipt` for group `fc-screen`. Before
commit, the study estate's identifiers inside each frozen provider request
(`attempts[].request`) were replaced by placeholders: `<anonymous-worker-sa>`,
`<authenticated-worker-sa>`, `<network>`, `<subnetwork>`, `<secret-resource>`
and `<study-registry>` (the toolbox image's registry path; its digest is kept).
Nothing outside `attempts[].request` changed.

| file | sha256 |
| --- | --- |
| `receipt.json` as committed | `225162f9a9d20bf1de92a693313bc6dd1ada86a62edd61e59de16e75194726eb` |
| `receipt.json` as generated, kept by the operator | `64163ef4449d44d5d4af5ab872c84d3d77c8af870a5947c2c009390aa4b7c52b` |

The receipt's own fields carry each replay attempt's total request count but no
timing grade and no per-shape count. Those are in the grading extract below.

## Grading extract

[`grading.json`](grading.json) (sha256
`2c6b2a4fee0c474dddee19941ab823d3333ed7fc6ff23b71340d8ddfc5f73726`) gives,
for all 21 attempts: attempt id, the sha256 of its `result.json` (equal to the
receipt's `result_sha256` for each of the 20 bound attempts), evidence state,
replay state, timing grade with the inputs it is computed from (per shape:
deadline, requests, mean, mean ratio, overruns, overrun fraction; resource
sample count, high-CPU samples and fraction, and any reason the grade could not
be computed), the server's HTTP counter deltas, the listing-index outcome, exits, row count, wall and peak RSS. `ps3.0b5e4e28d5ae.s1`
has no `result.json`, so it is `MISSING_EVIDENCE` with nothing to grade.

The HTTP counters are three different meters. `http_requests` is the untagged
`swath.replay.http.requests`. `http_errors` is the untagged
`swath.replay.http.errors`, which counts 5xx answers only. `http_status_classes`
is `swath.replay.protocol.http.requests`, every answered request tagged by
protocol and `status_class` (Swath v0.6.0 `internal/replay/server/route.go:278-282`),
so it is the one that shows 4xx answers. Each delta is read with the harness's
own accessor, `benchmark.replay._meter_delta`.

It was generated by the harness's own code, `benchmark.report.report_rows`,
`benchmark.replay.list_index_summary` and `benchmark.replay._meter_delta` (timing
gate version 1), at harness revision `0d050452` (`benchmark/src` unchanged
since `a809c149aaf0ceb293b8da29cbd3ebcd51a262cd`) with the script beside it, reading
the operator's copies of each attempt's `result.json` instead of the result
prefix:

```sh
uv run python receipts/fourcast-go-screen-20261216/grading_extract.py \
  --state <campaign ledger> --group fc-screen \
  --results <directory of <attempt_id>.result.json copies> \
  --output receipts/fourcast-go-screen-20261216/grading.json
```

Running it twice gives identical bytes. It holds no account, network, registry
or secret identifier.
