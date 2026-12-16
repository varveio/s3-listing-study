# Research — how this capsule's understanding was derived

This directory is history, not current state. Current facts live in
[`../data/claims.json`](../data/claims.json), explained by
[`../docs/`](../docs/) and summarised in [`../README.md`](../README.md).

Everything at the top level describes rclone **v1.74.4** (`5bc93a2a7`), the
version the groundwork derived, smoked and receipted, and the version the
`2026-09-scale-diagnostics` release ran. [`v1.76.1/`](v1.76.1/) holds the release
delta that moved the capsule to **v1.76.1** (`90b51bb9b`) on 2026-12-16.

| File | Subject | What it is |
| --- | --- | --- |
| [`v1.76.1/report.md`](v1.76.1/report.md) | v1.74.4 → v1.76.1 | The bounded delta of the listing path, the release artifact and image identity, and the paired adapter round-trip. |
| [`report.md`](report.md) | v1.74.4 | The groundwork derivation: source study, smoke runs and their reading. |
| [`codex-review.md`](codex-review.md) | v1.74.4 | The earlier independent review and the resolution of each finding. |
| [`reconciliation.md`](reconciliation.md) | v1.74.4 | How the inherited notes compared with the groundwork evidence. |
| [`tool-page.md`](tool-page.md) | v1.74.4 | The frozen pre-restructure landing page. |
| [`claims-migration.md`](claims-migration.md) | v1.74.4 | The conservation map from the frozen page to `../data/claims.json`. |

The v1.76.1 move kept the ledger and its claim IDs. Its source anchors were
re-pointed at `90b51bb9b` after each cited range was matched line for line
against `5bc93a2a7` (three ranges with an inserted or rewritten line were
re-read). Every receipt is a v1.74.4 run, so a `confirmed` claim is scoped to
v1.74.4 in its own wording and cites `5bc93a2a7`; a mechanism the receipts traced
that is stated of the current subject is `supported`, with the receipts kept as
v1.74.4 evidence beside the v1.76.1 observations. Behaviour that is new at v1.76.1 is described in
[`../docs/mechanism.md`](../docs/mechanism.md#what-changed-at-v1761) rather than
added as claims, because every claim in this ledger must name a legacy origin in
the sealed migration map, and none of these has one.
