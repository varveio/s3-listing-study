# Effective-access check, `noaa-nws-fourcastnetgfs-pds`, 2026-12-17

[`access-check-record.json`](access-check-record.json) is the record the job
wrote, committed unchanged (SHA-256
`0b9e4fce382632abb26522afe393f1a09328c99c1798e654492749d8402c42c9`), as
[`running.md`](../../benchmark/docs/running.md#the-effective-access-check)
requires for every check. It is not a measurement of any listing tool. Every
figure below is a field of the record.

- **Job**: `campaign-2026-12-access-20261217-094827`, started
  `2026-12-17T09:49:40.730394+00:00`, finished `2026-12-17T09:49:41.468009+00:00`.
- **Plan**: [`benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml`](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml)
  at `plan_sha256` `1570da265fdd076abcf0d4ad66925f894838cbc94e383512a38d7630fc9aab0b`:
  bucket `noaa-nws-fourcastnetgfs-pds`, prefix `""` (the whole bucket),
  region `us-east-1`, role `public-read`.
- **Toolbox**: image digest
  `sha256:a2ae765f5fee21d2d91f8444c35509e5a8baecde66e451268ae1b4077f204e0b`,
  manifest `2533f42973a1d8cdb39f322c919490c2ef0a5cd3f7e200631071d79b2ac1d46b`,
  harness revision `4e5ebe7d1334001819060faa96849b880008ffe9`; the module's
  digest equalled the expected one
  (`abd66331d38c622b198567191744c1c5ce07ce43c3da009fb839979e5ac278c8`).
- **Requests**: six, over one connection, no retries.

| Check | Status | Verdict |
| --- | --- | --- |
| `unsigned_listing` | 200, a well-formed page of 1,000 keys, truncated | pass |
| `signed_listing` | 200, the same (key, size, ETag) rows in the same order (same `rows_sha256`) | pass |
| `signed_head_existing` | 403 | fail |
| `signed_head_absent` | 404 (the key shown absent from the page) | pass |
| `unsigned_head_existing` | 200 | recorded |
| `unsigned_head_absent` | 404 | recorded |

**Outcome: `fail`**, because the check as written requires the signed
`HeadObject` of an existing key to answer 200. The signing role could list the
bucket and saw the unsigned reference's first page; it could not HEAD an
object. No request was answered 503 or `SlowDown`.

The plan has since been amended: the live stage is gated on the two listing
checks, since none of its cells sends `HeadObject` (docs/methodology.md, "The
live stage, gated on listing — 2026-12-17"). The amendment changes the plan's
bytes, so this record does not match it, and the check is run again against
the amended plan before the stage's first dispatch.
