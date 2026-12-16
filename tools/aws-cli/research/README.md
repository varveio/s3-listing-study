# Research — how this capsule's understanding was derived

This directory is history, not current state. Current facts live in
[`../data/claims.json`](../data/claims.json), explained by
[`../docs/`](../docs/) and summarised in [`../README.md`](../README.md).
Everything at the top level describes aws-cli **2.36.1** (`12d962d`), the
subject of the groundwork smoke receipts and of the `2026-09-scale-diagnostics`
release; [`2.44.1/`](2.44.1/) holds the bounded-delta record that moved the
capsule to **2.44.1** (`11e5112`).

| File | Subject | What it is |
| --- | --- | --- |
| [`2.44.1/report.md`](2.44.1/report.md) | 2.36.1 → 2.44.1 | The bounded delta: tag-versus-commit resolution, the artifact pin and signature check, the byte-identical listing core, the two listing-path changes (retry defaults, content-length enforcement) with anchors at both commits, and the paired observations. |
| [`report.md`](report.md) | 2.36.1 | The source-first groundwork report: metadata, mechanism, smoke runs, and the source anchors the ledger descends from. |
| [`reconciliation.md`](reconciliation.md) | 2.36.1 | The claim-by-claim check of the inherited dossier against the groundwork. |
| [`codex-review.md`](codex-review.md) | 2.36.1 | The independent cross-model review of the groundwork and its resolutions. |
| [`tool-page.md`](tool-page.md) | 2.36.1 | The frozen pre-restructure landing page (migration stratum). |
| [`claims-migration.md`](claims-migration.md) | 2.36.1 | The frozen conservation map from that page's rows to ledger claim IDs (migration stratum). |

## How the move to 2.44.1 was made

The 2.44.1 record is a bounded delta, not a blind re-derivation. Between the two
commits the paginator, the output formatters, the response parser, `s3 ls`'s
`ListCommand` and client factory, and the S3 list models are byte-identical
(aws-cli's own code and its vendored botocore; the urllib3 and CPython layers
beneath were not audited), so re-reading them
blind would re-read the same bytes; the files on the listing path that did
change were read in full at both commits and are anchored in the record. The
ledger's claim set and IDs were kept; every source anchor in it now cites
`11e5112` and was re-checked there, the identity and retry claims were updated
under their existing IDs, and the 2.36.1 receipts were left untouched and stay
bound to 2.36.1: every claim they confirm now names 2.36.1 in its statement,
and `data/tool.json` records the 2.44.1 subject as not yet smoked or verified.
Nothing in the move retired any earlier record.
