# Research — how this capsule's understanding was derived

This directory is history, not current state. Current facts live in
[`../data/claims.json`](../data/claims.json), explained by [`../docs/`](../docs/) and summarised in
[`../README.md`](../README.md). Two subjects are described here, and each file says which:

- **s7cmd v1.11.0** (`1cb6a67`), engine **s3ls-rs v1.4.3** (`b745ccf`) — the capsule's current
  subject since 2026-12-16.
- **s7cmd v1.5.0** (`d589df7`), engine **s3ls-rs v1.0.3** (`bf42067`) — the subject of the
  groundwork smoke receipts under [`../receipts/smoke/`](../receipts/smoke/) and of every s7cmd
  row in the `2026-09-scale-diagnostics` release.

| File | Subject | What it is |
| --- | --- | --- |
| [`v1.11.0/report.md`](v1.11.0/report.md) | v1.11.0 / 1.4.3 | The re-derivation: the frozen pins and artifact digest, the full read of the listing path at the new tags, the non-test diff against the old subject, the image and adapter observations, the per-claim reconciliation, and the cross-check against the earlier 1.8.5 research. |
| [`report.md`](report.md) | v1.5.0 / 1.0.3 | The original source-first and smoke investigation, with its `d589df7` and `bf42067` anchors. |
| [`tool-page.md`](tool-page.md) | v1.5.0 / 1.0.3 | The frozen pre-restructure landing page; the legacy ledger the migration stratum conserves. |
| [`claims-migration.md`](claims-migration.md) | v1.5.0 / 1.0.3 | The frozen conservation map from legacy origins to claim IDs. The IDs still resolve; several of their statements now describe v1.11.0 (see the v1.11.0 report). |
| [`reconciliation.md`](reconciliation.md) | v1.5.0 / 1.0.3 | How the inherited notes compared with groundwork evidence. |
| [`codex-review.md`](codex-review.md) | v1.5.0 / 1.0.3 | The earlier independent review and its resolutions. |

The v1.5.0 files are not edited for the new subject; where a v1.5.0 statement no longer holds at
v1.11.0, the claim in `data/claims.json` says so, and the v1.11.0 report says why.
