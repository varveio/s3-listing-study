# The live stage on `noaa-nws-fourcastnetgfs-pds`, 2026-12-17: what was recorded

The two configurations the selection sends forward
([`../2026-12-screen-selection.md`](../2026-12-screen-selection.md)), s7cmd
`recursive-tsv-nosort` at width 64, depth 2, and s3p `ls-raw` at width 100,
ran once each against the live bucket, inside a bracket of two aws-cli
`s3api-v2-text` reference listings, under the methodology's "Live
diagnostics of the selected configurations — 2026-12-17", "Live-only
subjects — 2026-12-16" and "The live stage, gated on listing — 2026-12-17"
([`docs/methodology.md`](../../docs/methodology.md)), in the order the
[plan](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml)'s
header fixes. Every row is purpose `diagnostic`. A live-S3 row is never a
measurement ([`publishing.md`](../../benchmark/docs/publishing.md#publication-status)),
and this stage is not the Stage 2 validation. Every figure below is a field
of a committed file, named with its path, unless it says otherwise:

- [`../noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/access-check-record.json`](../noaa-nws-fourcastnetgfs-pds-access-check-20261217-105518/access-check-record.json):
  the gating check;
- `receipt-<group>.json`, one per group (see [`README.md`](README.md)):
  per attempt, the state, the ledger's `recorded_at` (submission) and
  `settled_at`, and `evidence.result` (exits, row count, start and finish,
  peak RSS, the product's name and size);
- `grading-<group>.json`: evidence state, exits, row count, and the sha256 of
  each attempt's `result.json`;
- [`operator-readings.json`](operator-readings.json): the operator's recorded
  readings, reduced to closed fields: per job, the provider's terminal state,
  status events and preemption reading; per cell, the plan's inspection of
  each artifact and the inspected `result.json`'s fields, bound to its
  `result_sha256`;
- [`spend-readings.json`](spend-readings.json): the reserve reading before
  each dispatch and the spend reading after the stage.

## Order and outcome

The stage ran to its end: the access check, then the four cells. By the
operator's recorded readings ([`operator-readings.json`](operator-readings.json)),
each was dispatched only after the one before it had settled per the
provider with no preemption event and, for a cell, had passed the plan's
inspection: each cell's inspection finished (`inspection.searched_by`)
before the next submission's `recorded_at`. Nothing else was dispatched
against the bucket by this stage, no attempt was replaced, and every attempt
is in the data.

| step | what | attempt or job | group | submitted (`recorded_at`) | settled (`settled_at`) |
| --- | --- | --- | --- | --- | --- |
| 0 | effective-access check | `campaign-2026-12-access-20261217-105518` | (none: a harness job) | 2026-12-17T10:55:18Z (runner log) | finished 10:56:37.088339Z (record) |
| 1 | aws-cli, opening reference | `aws-cli.c1e164fa98c1.s1` | `live-fc-ref-open` | 10:59:11.774087Z | 11:16:47.613292Z |
| 2 | s7cmd, unsigned | `s7cmd.d5f1ebeb2873.s1` | `live-fc-s7cmd` | 11:17:29.230084Z | 11:26:48.274816Z |
| 3 | s3p, signed | `s3p.62877bf517c9.s1` | `live-fc-s3p` | 11:27:38.281981Z | 11:34:09.615469Z |
| 4 | aws-cli, closing reference (`--repeat`) | `aws-cli.c1e164fa98c1.s2` | `live-fc-ref-close` | 11:34:45.215859Z | 11:50:33.644463Z |

Every submission was less than 24 hours after the check's `finished_at`, as
the freshness rule requires. Every cell was submitted with
`--retain-products`.

## The gate

The check's job settled `FAILED` with exit code 1 and no preemption event
(`operator-readings.json`, its `provider` reading); its exit code is not read, since the
job exits 1 whenever a check the gate does not require fails. Its record
matches the plan (`plan_sha256`, bucket, prefix `""`, region `us-east-1`,
role `public-read`), and no request in it was answered 503 or `SlowDown`.

| request | signed | status | verdict |
| --- | --- | --- | --- |
| `unsigned_listing` | no | 200, 1,000 keys, truncated | pass |
| `signed_listing` | yes | 200, the same rows (same `rows_sha256`) | pass |
| `signed_head_existing` | yes | 403 | fail |
| `signed_head_absent` | yes | 404 | pass |
| `unsigned_head_existing` | no | 200 | recorded |
| `unsigned_head_absent` | no | 404 | recorded |

The gate is listing, since no cell sends `HeadObject`: both listing verdicts
pass. Its `outcome` is `fail`, on the signed `HeadObject` of an existing key.

## Completion

Every attempt **completed**: the provider settled its job `SUCCEEDED` with no
preemption event (`operator-readings.json`, `provider`); evidence
`RESULT_BOUND`; subject and worker exit 0; not timed out; a row count with no
row-count or product error; and the product retained (`product_retained:
true` in each inspected `result.json`, recorded in `operator-readings.json`
under `result`, whose `result_sha256` equals the one in
`grading-<group>.json`).

| | `aws-cli.c1e164fa98c1.s1` | `s7cmd.d5f1ebeb2873.s1` | `s3p.62877bf517c9.s1` | `aws-cli.c1e164fa98c1.s2` |
| --- | --- | --- | --- | --- |
| role in the stage | opening reference | subject | subject | closing reference |
| configuration | s3api-v2-text, serial | recursive-tsv-nosort, width 64, depth 2 | ls-raw, width 100 | s3api-v2-text, serial |
| signing | unsigned (`--no-sign-request`) | unsigned (`--target-no-sign-request`) | signed, role `public-read` | unsigned (`--no-sign-request`) |
| tool version | 2.44.1 | 1.11.0 | 3.7.2 | 2.44.1 |
| subject / worker exit | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| evidence | `RESULT_BOUND` | `RESULT_BOUND` | `RESULT_BOUND` | `RESULT_BOUND` |
| rows | 4,081,170 | 4,081,170 | 4,081,170 | 4,081,170 |
| subject `started_at` | 11:00:25.159120Z | 11:18:31.552843Z | 11:28:46.749045Z | 11:35:46.691322Z |
| subject `finished_at` | 11:12:23.812032Z | 11:22:20.286050Z | 11:30:50.864600Z | 11:47:52.689099Z |
| product (retained) | `native/listing.txt.gz`, 109,132,614 bytes | `native/listing.tsv.gz`, 112,739,252 bytes | `native/listing.txt.gz`, 114,755,221 bytes | `native/listing.txt.gz`, 109,132,614 bytes |
| peak RSS (KiB) | 87,844 | 54,028 | 286,184 | 88,104 |

Tool versions are each frozen request's `--tool-version` in
`receipt-<group>.json`. Signing is the recorded invocation and
authentication configuration: each receipt's `evidence.argv` carries
`--no-sign-request` (aws-cli) or `--target-no-sign-request` (s7cmd), and the
s3p receipt resolves its case's `environment.auth_role` to `public-read`, its
frozen request passes `--auth-role public-read` and maps the one secret
variable `S3_STUDY_AWS_CREDENTIAL`.

## Inspection

The plan's inspection read each attempt's three artifacts on its own:
`result.json` and the product for status-line shapes, `stderr.log.gz` for the
broad throttling pattern. All twelve artifacts were present, copied and
searched, the eight gzip artifacts decompressed first, and **none had a
matching line**, so no reading needed to be recorded for a match. This is the
operator's reading of artifacts in the results prefix, recorded per artifact
in `operator-readings.json` (`inspection`); the stderr logs are not
committed, and the line counts in the table below are the operator's
observation, not a field of that file.

| attempt | `result.json` | `stderr.log.gz` | product |
| --- | --- | --- | --- |
| `aws-cli.c1e164fa98c1.s1` | read, no match | read, no match (empty) | read, no match |
| `s7cmd.d5f1ebeb2873.s1` | read, no match | read, no match (8 lines) | read, no match |
| `s3p.62877bf517c9.s1` | read, no match | read, no match (9 lines) | read, no match |
| `aws-cli.c1e164fa98c1.s2` | read, no match | read, no match (empty) | read, no match |

s7cmd's stderr ends with `Listing pipeline completed api_calls=7163`, the
figure the plan header gave as its expectation from the FourCast fixture;
`api_calls` counts logical page fetches, not HTTP requests, so it says
nothing about retries. s3p's stderr held only the AWS SDK's Node.js
version-support warning, and no heartbeat or final `requests` line, which the
plan header describes from the entry; this attempt's stderr does not show
them. (Both from the operator's reading of the stderr logs.) Throttling that
an SDK absorbed without a record is not observable for any of these tools.

## The bracket

Both references are usable (settled, `RESULT_BOUND`, exits 0, a row count
with no error) and **agree: 4,081,170 rows each**. Their settlement, and the
absence of a preemption or throttling signal that would have ended the stage
before the bracket closed, rest on the operator's recorded readings in
`operator-readings.json`. The bracket ran from the
opening reference's `started_at`, 2026-12-17T11:00:25.159120Z, to the closing
reference's `finished_at`, 11:47:52.689099Z: 2,847.5 s, inside the plan's
maximum of 10,800 s. So, on those readings, the bracket is resolved, and:

| subject | rows | agrees with both references |
| --- | ---: | --- |
| `s7cmd.d5f1ebeb2873.s1` | 4,081,170 | yes |
| `s3p.62877bf517c9.s1` | 4,081,170 | yes |

Agreement is cardinality only. Equal counts hide churn that nets out and an
error both share, and the reference is another tool's listing, not ground
truth. **Key-level agreement is not established**: the four products are
retained beside each `result.json`, and no step of this stage compared them;
a comparison is made only by a separately reviewed step.

None of the stop conditions arose: no `SlowDown` or 503 in the access
check's record or in any artifact the recorded inspection read
(`operator-readings.json`, `inspection`); no unexplained count mismatch; no
drift between the references; and no budget breach: before every dispatch,
the access check included, the reserve fit both ceilings, and after the stage
the campaign's spend was USD 3.214477770898 over 80 provider job records
(78 attempts and two access-check jobs), with 78 of 100 attempts used
([`spend-readings.json`](spend-readings.json)).

## Wall seconds

The methodology forbids comparing live rows by wall time, with each other or
with any replay row. Each attempt's `wall_seconds` is listed here once, as a
property of that attempt only:

| attempt | `wall_seconds` |
| --- | ---: |
| `aws-cli.c1e164fa98c1.s1` | 718.7 |
| `s7cmd.d5f1ebeb2873.s1` | 228.7 |
| `s3p.62877bf517c9.s1` | 124.1 |
| `aws-cli.c1e164fa98c1.s2` | 726.0 |

They support no statement about rate, timing, throttling headroom or request
volume on this bucket, and no comparison.

## What this stage shows and does not

It shows that each selected configuration completed against the live bucket
in this window and that its count agreed with both references. It does not
show key-level agreement, anything about rate or timing, or any validation
of the replay screen: the order was fixed, one subject signed and the others
did not, the subject's CPU allocation differs from the screen's, and each
cell is a single observation.

## Disclosures

- **Subject allocation.** Every cell ran on `n4-highcpu-8` on Spot with an
  8 GiB container ceiling and no replay server, so the subject saw all 8
  vCPUs. The FourCast screen's cells for the two selected configurations
  (s7cmd and s3p) ran on the same machine type with the subject given 2 of its
  8 vCPUs, so for them what changed is the subject's CPU allocation, not the
  box; aws-cli's screen cell ran on `n4-highcpu-4`.
- **s7cmd.** Every s7cmd adapter mode passes
  `--connect-timeout-milliseconds 15000`, inherited study setup whose reason
  no committed record states (the SDK default is 3.1 s;
  [`tools/s7cmd/docs/mechanism.md`](../../tools/s7cmd/docs/mechanism.md)).
- **Gated on listing.** The gating check's `HeadObject` verdicts, as its
  record gives them: signed `HeadObject` of an existing key 403 (fail),
  signed `HeadObject` of an absent key 404 (pass); unsigned, 200 and 404
  (recorded). Its `outcome` is `fail`.
- **s3p, `unpinned-credential-version`.** The check and the signed cell
  named the credential secret's latest version, not a numbered one, and
  which version each received is not recorded.
