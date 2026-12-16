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

The receipt carries each replay attempt's total request count but no timing
grade and no per-shape count; the screen's timing grades are in the campaign
report, not here.
