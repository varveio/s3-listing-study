# Research — how this capsule's understanding was derived

This directory is history, not current state. Current facts live in
[`../data/claims.json`](../data/claims.json), explained by [`../docs/`](../docs/) and summarised in
[`../README.md`](../README.md). Two subjects are described here, and each file belongs to one:

| File | Subject | What it is |
| --- | --- | --- |
| [`v0.2.2/report.md`](v0.2.2/report.md) | **v0.2.2** (`f6531dc`), current | The full re-derivation after upstream's move to `aws-sdk-go-v2`: the freeze, why a re-derivation rather than a bounded delta, the listing path read at `f6531dc`, the adapter check against the real CLI, the local observations, and the per-claim verdicts. |
| [`report.md`](report.md) | v0.0.37 (`844fe3d`) | The groundwork derivation: source-first investigation and the blocked capability smoke. |
| [`reconciliation.md`](reconciliation.md) | v0.0.37 | How the inherited one-line seed compared with the groundwork evidence, row by row. |
| [`codex-review.md`](codex-review.md) | v0.0.37 | The earlier independent review and the resolution of each finding. |
| [`tool-page.md`](tool-page.md) | v0.0.37 | The frozen pre-restructure landing page (migration stratum). |
| [`claims-migration.md`](claims-migration.md) | v0.0.37 | The frozen conservation map from the legacy ledger to the claim IDs, written at v0.0.37; its ID mapping persists, because every later version keeps those IDs. |

## How the current ledger descends

The v0.0.37 ledger came from the groundwork derivation and the capsule migration. When upstream
released v0.2.2 on 2026-12-15, the listing path was re-read blind at `f6531dc` before the existing
pages were opened, then every claim was taken to the new subject under its existing ID: behaviour
that reversed is recorded as `contradicted`, and statements the v0.0.37 receipts confirmed are now
`supported` where the v0.2.2 evidence is an observation rather than a receipt. No claim was added,
because the frozen migration stratum requires every claim to name a legacy origin; see
[`v0.2.2/report.md`](v0.2.2/report.md#per-claim-verdicts).

The v0.0.37 receipts under [`../receipts/smoke/`](../receipts/smoke/) are kept as that subject's
record. Whether to retire the v0.0.37 era is a separate owner decision under
[`tool-structure.md`](../../../docs/operating/tool-structure.md) § Lifecycle; v0.0.37 was a public
release and is the subject of the published `2026-09-scale-diagnostics` rows, so the
never-released-subject retirement path does not apply as written.
