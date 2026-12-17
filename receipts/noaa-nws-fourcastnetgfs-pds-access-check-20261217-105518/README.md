# Effective-access check, `noaa-nws-fourcastnetgfs-pds`, 2026-12-17, second check

[`access-check-record.json`](access-check-record.json) is the record the job
wrote, committed unchanged (SHA-256
`3ffd9df8500026c1f9ee97054806fa814bd943bcf9acc4510062edba937b583d`), as
[`running.md`](../../benchmark/docs/running.md#the-effective-access-check)
requires for every check. It is not a measurement of any listing tool. Every
figure below is a field of the record, except the job's exit code, whose
source is named where it appears.

This is the second check of the day on this bucket. The first,
[`../noaa-nws-fourcastnetgfs-pds-access-check-20261217/`](../noaa-nws-fourcastnetgfs-pds-access-check-20261217/README.md),
ran against the plan before its amendment and does not match the plan's
current bytes. The runbook names a check's directory by its date only, and
that name was taken, so this directory adds the job's time.

- **Job**: `campaign-2026-12-access-20261217-105518`, started
  `2026-12-17T10:56:36.281870+00:00`, finished `2026-12-17T10:56:37.088339+00:00`.
- **Plan**: [`benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml`](../../benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml)
  at `plan_sha256` `25cfdc17ac15aed6b35fa74f3b5586cac22af55af0afaf993ebcfb2396cfc8db`,
  the plan as amended (docs/methodology.md, "The live stage, gated on
  listing — 2026-12-17"): bucket `noaa-nws-fourcastnetgfs-pds`, prefix `""`
  (the whole bucket), region `us-east-1`, role `public-read`.
- **Toolbox**: image digest
  `sha256:8cb9a4f92a9844238c94be22556a44421c2fa2ce79584735d2760b2e0f4b317c`,
  manifest `57d9bab54d6f851bf365fcaea0cfebd4aa2f2cdfa0778636bb85df7c1037cc70`,
  harness revision `a4447c19ddadf1b885bad301fda43a7b296ad085`; the module's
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
`HeadObject` of an existing key to answer 200. The job exited 1, as it does
whenever a check fails; that exit is not a field of the record but the
provider's, from the operator's reading of the job's settlement
([`../noaa-nws-fourcastnetgfs-pds-live-20261217/operator-readings.json`](../noaa-nws-fourcastnetgfs-pds-live-20261217/operator-readings.json),
`provider.task_exit_code`). The plan's gate is listing (no cell of the plan sends
`HeadObject`): `checks.unsigned_listing` and `checks.signed_listing` both read
`pass`, and the record's `plan_sha256`, bucket, prefix, region and role equal
the plan's. No request was answered 503 or `SlowDown`. The `HeadObject`
verdicts are disclosed with the stage's rows.

The check and the signed cell named the credential secret's latest version,
not a numbered one; the record does not carry the version, so which version
the check received is not recorded (`unpinned-credential-version`).
