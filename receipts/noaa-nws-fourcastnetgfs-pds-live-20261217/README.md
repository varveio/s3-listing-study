# Campaign receipt drafts: the live stage on `noaa-nws-fourcastnetgfs-pds`

- Suite: `campaign-2026-12`
- Purpose labels: diagnostic
- Groups: four, one attempt each, dispatched one at a time in this order

| group | attempt | tool | implementation | mode | purpose | provider | evidence | subject exit | worker exit | rows |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `live-fc-ref-open` | aws-cli.c1e164fa98c1.s1 | aws-cli | tools/aws-cli/ | s3api-v2-text | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 |
| `live-fc-s7cmd` | s7cmd.d5f1ebeb2873.s1 | s7cmd | tools/s7cmd/ | recursive-tsv-nosort | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 |
| `live-fc-s3p` | s3p.62877bf517c9.s1 | s3p | tools/s3p/ | ls-raw | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 |
| `live-fc-ref-close` | aws-cli.c1e164fa98c1.s2 | aws-cli | tools/aws-cli/ | s3api-v2-text | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 4081170 |

Disclosures the plan requires wherever these rows appear:

- **Subject allocation.** Every cell ran on `n4-highcpu-8` on Spot with an
  8 GiB container ceiling and no replay server, so the subject saw all 8
  vCPUs. The FourCast screen's cells for the two selected configurations
  (s7cmd and s3p) ran on the same machine type with the subject given 2 of
  its 8 vCPUs; aws-cli's screen cell ran on `n4-highcpu-4`.
- **s7cmd's connect timeout.** Every s7cmd adapter mode passes
  `--connect-timeout-milliseconds 15000`, inherited study setup whose reason
  no committed record states (the SDK default is 3.1 s;
  [`tools/s7cmd/docs/mechanism.md`](../../tools/s7cmd/docs/mechanism.md)).
- **Gated on listing.** The stage was dispatched on the access check's two
  listing verdicts, both `pass`. Its `HeadObject` verdicts, as its record
  gives them: signed, existing key 403 (fail), absent key 404 (pass);
  unsigned, existing key 200, absent key 404 (recorded, not judged). Its
  `outcome` is `fail`
  ([`../noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/`](../noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/README.md)).
- **s3p, `unpinned-credential-version`.** The check and the signed s3p cell
  named the credential secret's latest version, not a numbered one, and
  which version each received is not recorded.

> Draft only: this is a factual export of recorded state and bound evidence. It does not promote a claim or turn diagnostics into measurements.

## Public projection

The record of the live-S3 stage on the first rung's real bucket, run from
[`fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml`](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml)
(`plan_sha256`
`25cfdc17ac15aed6b35fa74f3b5586cac22af55af0afaf993ebcfb2396cfc8db`) at harness
revision `a4447c19ddadf1b885bad301fda43a7b296ad085` with toolbox
`<study-registry>/benchmark-toolbox@sha256:8cb9a4f92a9844238c94be22556a44421c2fa2ce79584735d2760b2e0f4b317c`
(both in each frozen request). Each group was exported by
`python -m benchmark.receipt`. The study estate's identifiers in
`attempts[].request` were replaced by the placeholders the first rung's
receipt uses
([`../fourcast-go-screen-20261216/README.md`](../fourcast-go-screen-20261216/README.md#public-projection));
nothing else changed. There is no replay server in this stage. The
effective-access check that gated it is
[`../noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/`](../noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/README.md).

| file | sha256 |
| --- | --- |
| `receipt-live-fc-ref-open.json` as committed | `2aeea75cd21221b611e7fc5cbf938d03893ece1f4bdfb0999d3de1fda1e7a175` |
| `receipt-live-fc-ref-open.json` as generated, kept by the operator | `eff423b070ff8ffb38387bb51d719fa2c41f2e4f67490e36900728033c909030` |
| `receipt-live-fc-s7cmd.json` as committed | `a50c998e9b73cc97c913badf6995674c3db724d850f1d85289dca9ebdb1b4f96` |
| `receipt-live-fc-s7cmd.json` as generated, kept by the operator | `0ba3c929650135ec3780ba442d1c3efc3c3ae53d1dc3e8a113877acad21fee70` |
| `receipt-live-fc-s3p.json` as committed | `a82ae9aa08cec8bdcab8c66f8f78701f4f4284f29985d46cac6546683597f157` |
| `receipt-live-fc-s3p.json` as generated, kept by the operator | `b99b6e74a98d588f961fdbd559e78c8000edf5e470c27aa560b4403035dc030b` |
| `receipt-live-fc-ref-close.json` as committed | `e7776bf953f8a08551b86aa21bec23ff84578373d11a5beb6eb1bbeb6680bd23` |
| `receipt-live-fc-ref-close.json` as generated, kept by the operator | `dd0587e88a5fa7e90e9b4d981a64e5bbe38faf9af069f9b6f5e8d74190e6adae` |
| [`grading-live-fc-ref-open.json`](grading-live-fc-ref-open.json) | `6bca7f92c4d352fdd3a2122eaf766a97ec05d01a78c7084d291344f829db0028` |
| [`grading-live-fc-s7cmd.json`](grading-live-fc-s7cmd.json) | `8b58c2d5442b99c817c34ee20581c0c1a078d8c4e70a24093f3700f988c92911` |
| [`grading-live-fc-s3p.json`](grading-live-fc-s3p.json) | `cb3cd375e863c24dca101507cb9aa8ba3fda9553fc1ee78a31c7f93f17b3399b` |
| [`grading-live-fc-ref-close.json`](grading-live-fc-ref-close.json) | `15b80f4b6a136d8a2d3f2692d7637ff757687645d001d00e1d02fafb541150fc` |

Each `grading-<group>.json` was generated by
`receipts/fourcast-go-screen-20261216/grading_extract.py` at revision
`a4447c19ddadf1b885bad301fda43a7b296ad085` from the operator's copy of the
group's `result.json`. With no replay server, its replay, timing-grade,
HTTP-counter and list-index fields are empty (`-` or `null`); it carries the
attempt id, the sha256 of its `result.json` (equal to the receipt's
`result_sha256`), evidence state, exits, row count, wall seconds and peak RSS.

Two extracts carry the operator's readings that the receipts do not, reduced
to closed fields with no account identifier and no provider free text; the
raw readings stay private:

- [`operator-readings.json`](operator-readings.json): for the access check's
  job and each cell's job, the provider's terminal state, its status events
  as (time, type, state transition), whether any event named a preemption,
  and the exit code the terminal event quotes; for each cell, the plan's
  inspection of each artifact (present, copied, decompressed, searched,
  matching lines, the copy's sha256, when the search finished) and the
  inspected `result.json`'s exits, row count, errors and
  `product_retained`, with its sha256, which equals `result_sha256` in the
  grading extract.
- [`spend-readings.json`](spend-readings.json): the reserve reading before
  each dispatch, the access check included, and the spend reading after the
  stage, as `campaign.py rules reserve` printed them, against the campaign's
  two ceilings.

| file | sha256 |
| --- | --- |
| [`operator-readings.json`](operator-readings.json) | `165e6a1320c4c4ed82a2ad19c6b5c6e2b6439b538ca920cbf095f7cd63912daf` |
| [`spend-readings.json`](spend-readings.json) | `2c04065d4652a7e957406e3f6d4910d8eb656170fcb5aab8412122d7012b1046` |

What the stage recorded is in [`RECORD.md`](RECORD.md).
