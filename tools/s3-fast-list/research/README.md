# Research — how this directory's understanding was derived

This directory is history, not current state. Current facts live in
[`../data/claims.json`](../data/claims.json), explained by [`../docs/`](../docs/) and summarised in
[`../README.md`](../README.md). Two subjects share it: the groundwork derivation describes the
study's fork `sagiba/s3-fast-list` at checkout **`6c72f59`** (upstream `b11e385` plus a 51-line
`--no-sign-request` patch), and [`f36fe97/`](f36fe97/) records the 2026-12-16 move to unmodified
upstream **`f36fe97`**, which carries the same git tree.

| File | Subject | What it is |
| --- | --- | --- |
| [`f36fe97/report.md`](f36fe97/report.md) | upstream `f36fe97` | The retarget: what "version" means here, the pull-request merge and identical-tree proof, why the move is a bounded delta of zero, the anonymous-access mechanism, the build, and why the receipts stay bound to the fork. |
| [`report.md`](report.md) | fork `6c72f59` | The blind, source-first groundwork derivation and the smoke runs. |
| [`reconciliation.md`](reconciliation.md) | fork `6c72f59` | How the inherited notes compared with the groundwork evidence. |
| [`codex-review.md`](codex-review.md) | fork `6c72f59` | The 2026-07-17 independent cross-model review and its resolutions. |
| [`tool-page.md`](tool-page.md) | fork `6c72f59` | The frozen pre-restructure landing page. |
| [`claims-migration.md`](claims-migration.md) | fork `6c72f59` | The conservation map from the old page to the canonical ledger. |

The mechanism claims were derived and reviewed at `6c72f59` and were not re-read at `f36fe97`; the
anchors moved to `f36fe97` because the cited bytes are identical. See
[`f36fe97/report.md`](f36fe97/report.md) for the limit that places on them.
