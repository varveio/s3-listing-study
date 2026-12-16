# Running a screening campaign

The loop of a functional replay screen, rung by rung, for an operator (a person
or an agent) running the next rung of the 2026-12 campaign or re-running a
rung when tools release new versions. The rules are
[`docs/methodology.md`](../methodology.md): the *Material screening change*, the
*Screening addenda and ceiling* change and the *clarification for mechanical
application*, all dated 2026-12-16. Command reference:
[`running.md`](../../benchmark/docs/running.md).

**Who decides what.** The rule calculators (`campaign.py rules`,
[`running.md`](../../benchmark/docs/running.md#screening-rule-calculators))
classify each attempt and do rule 2's, rule 3's, the draw's and the reserve's
arithmetic. The operator assembles everything else from their answers, by the
methodology's rules: each cell's outcome and whether it is owed its one
replacement, which configurations enter the next rung, the selection, and the
campaign's spend ledger. Those decisions, with the attempt ids and arithmetic
they rest on, go into the next rung's plan header (the NARA plan's header is
the pattern), and **the plan's review is the gate**: nothing of a rung is
dispatched before its plan has been reviewed and merged.

## How to follow this page

- It is a procedure, not a program. Follow it top to bottom, one sitting per
  dispatch, and keep each step's output in the state directory.
- **Stop** at the first command that exits non-zero, and at the first
  checklist line that does not hold. A calculator answer of `undetermined`
  is a stop too: it names the missing input.
- Every block starts with `set -euo pipefail` and takes what it needs from
  the private playbook's settings file or from a literal the operator writes
  in (`<like-this>`); nothing is carried from an earlier block.
- The ceilings and the rules are enforced by reading the calculators'
  answers, as each step says. The blocks enforce nothing on their own, and
  nothing here makes a skipped step safe.

Account specifics (project, region and zone, network, service accounts, the
credential secret, the registry, the results bucket) live in the operator's
private playbook. Each block sources its settings file, which defines
`SUITE` (fixed for the life of the ledger), `PROJECT`, `REGION` and the
`PROVIDER` array of `submit`'s and `retry`'s provider flags, `--provisioning
SPOT` and `--image-set "$ST/images.json"` among them. The state directory, outside
the repository, holds `campaign.db` (every rung shares it), the image set, each
render, every provider export, local manifest copies, the calculators' outputs
and the receipt drafts.

## Before a rung

A rung is committed and reviewed before any of its data exists: its plan, whose
header records what the rules leave to it and, for a later rung, the decisions
that admit each row with attempt ids; `<bucket>.rules.yaml` beside it, with
`plan_sha256` set to the plan's `sha256sum`
([plan guide](../../benchmark/plans/README.md#a-screens-declarations-sit-beside-its-plan));
and the fixture audit where the fixture is new. An addendum to a rung that has
run goes in its own stage directory beside the rung's plan.

## 1. Build the toolbox at the submitting revision

From a clean checkout of the revision that will submit. Push the image through
the registry operation in the private playbook, then emit the image set with
the pushed digest:

```bash
set -euo pipefail
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$(git rev-parse HEAD)" --tag benchmark-toolbox:local
```

```bash
set -euo pipefail
ST="<state-directory>"
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$(git rev-parse HEAD)" \
  --image-set "$ST/images.json" --image-uri "<registry>/benchmark-toolbox@sha256:<digest>"
```

## 2. Preflight

1. The plan loads, every row resolves and the roster is complete:

   ```bash
   set -euo pipefail
   uv run python -m benchmark.plan_cli --path "<plan.yaml>"
   ```

2. The plan's own dispatch preconditions hold, as its header states them, and
   are recorded (the flat rung, for one, waits for its fixture's serial-control
   latency cross-check).
3. The fixture hashes to the plan's `fixture_sha256`, and companions to the
   rows' companion digests. Keep the manifest for the calculators (a Java-era
   parts fixture has none; its count is the audit's):

   ```bash
   set -euo pipefail
   ST="<state-directory>"
   gcloud storage cp "<directory of the plan's fixture_uri>/manifest.json" "$ST/manifests/<rung>.json"
   sha256sum "$ST/manifests/<rung>.json"
   ```

4. Render the admitted rows. The selectors are the reviewed plan header's
   admitted rows, each `LABEL` being the row's `case` in
   `plan_cli --path <plan.yaml> --json`. `submit` with no `--case` runs every row of
   the plan, so the block refuses an empty selection:

   ```bash
   set -euo pipefail
   ST="<state-directory>"; source "<playbook-settings.sh>"
   CASES=(--case "<tool>:<LABEL>" --case "<tool>:<LABEL>")
   test "${#CASES[@]}" -gt 0 || { echo "no admitted row: nothing to dispatch" >&2; exit 1; }
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
     --suite "$SUITE" --plan "<plan.yaml>" --group "<group>" "${CASES[@]}" "${PROVIDER[@]}" \
     --dry-run > "$ST/dryrun-<group>.txt"
   tail -n 1 "$ST/dryrun-<group>.txt"
   cut -d' ' -f1 "$ST/dryrun-<group>.txt"
   ```

   Read: the last line announces as many attempts as there are admitted rows,
   and no slot; the listed attempt ids are those rows, tool for tool. Every
   request is on Spot and says `"maxRetryCount":0`, and each signing case
   carries `"secretVariables"` (search the render for each). Cite the last
   signed attempt that succeeded as evidence the credential works.

## 3. Reserve

First read the ledger and the provider, in this sitting. (Before a campaign's
first launch there is no ledger and no provider export: skip to 3B.)

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status \
  > "$ST/status-<group>.txt"
awk '$1 != "slot"' "$ST/status-<group>.txt" | wc -l                              # attempts used
awk '$1 != "slot" && $2 != "NOT_CREATED"' "$ST/status-<group>.txt" | wc -l      # jobs created
EXPORT="$ST/jobs-$(date -u +%Y%m%dT%H%M%SZ).json"
test ! -e "$EXPORT"
gcloud batch jobs list --project "$PROJECT" --location "$REGION" \
  --filter "labels.suite=$SUITE" --format json > "$EXPORT.part"
mv "$EXPORT.part" "$EXPORT"
chmod a-w "$EXPORT"
```

`status` has no JSON form: each attempt is one line, slots begin with `slot`.
An `ACCEPTED` row whose job was never created is not a created job;
`rules classify` shows its `ledger_state_detail`.

Then run **exactly one** of:

- **3A, a campaign with a ledger.** `<attempts used>` is the first count just
  read. Every `jobs-*.json` export is passed:

  ```bash
  set -euo pipefail
  ST="<state-directory>"
  SPENT=(); for f in "$ST"/jobs-*.json; do SPENT+=(--spent-jobs "$f"); done
  uv run python benchmark/src/benchmark/campaign.py rules reserve \
    --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml \
    --render "$ST/dryrun-<group>.txt" "${SPENT[@]}" --attempts-used "<attempts used>" \
    > "$ST/reserve-<group>.json"
  jq '.result | {fits, comparison_usd, comparison_attempts, spent_basis}' "$ST/reserve-<group>.json"
  ```

- **3B, a campaign's first launch**, when no `campaign.db` exists yet:

  ```bash
  set -euo pipefail
  ST="<state-directory>"
  test ! -e "$ST/campaign.db"
  uv run python benchmark/src/benchmark/campaign.py rules reserve \
    --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml \
    --render "$ST/dryrun-<group>.txt" --spent-usd 0 --attempts-used 0 > "$ST/reserve-<group>.json"
  jq '.result | {fits, comparison_usd, comparison_attempts, spent_basis}' "$ST/reserve-<group>.json"
  ```

Read: `fits` is `true`; both comparisons hold; and, for 3A, `spent_basis`
prices as many provider jobs as the jobs created just counted. A job still
running in an export stops the reserve until it settles; a job of another
launch still outstanding is added as `--outstanding MACHINE=MAX_RUN_SECONDS`.
If `fits` is false, nothing is dispatched and the owner decides what the
ceiling sets aside.

## 4. Submit

Before this block, check that:

- the render is from step 2 of this sitting and lists exactly the reviewed
  cells: the count announced and the case ids;
- the attempts used came from the `status` run in step 3 of this sitting;
- every provider export is present, and the jobs priced equal the jobs created
  (3A), or there is no ledger (3B);
- `reserve` ran on this render with those inputs and says `fits: true`, with
  both comparisons within their ceilings.

The selectors are copied unchanged from step 2:

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
CASES=(--case "<tool>:<LABEL>" --case "<tool>:<LABEL>")
test "${#CASES[@]}" -gt 0 || { echo "no admitted row: nothing to dispatch" >&2; exit 1; }
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
  --suite "$SUITE" --plan "<plan.yaml>" --group "<group>" "${CASES[@]}" "${PROVIDER[@]}"
```

## 5. Monitor

```bash
set -euo pipefail
ST="<state-directory>"
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" poll --watch --interval 60
```

When every row is settled, export the provider's records again with the
export lines of step 3's first block: a new, read-only `jobs-*.json` each time,
never overwritten. They are the only record of a Spot preemption and the basis
of spend.

## 6. Classify, then assemble each cell's outcome

```bash
set -euo pipefail
ST="<state-directory>"
BATCH=(); for f in "$ST"/jobs-*.json; do BATCH+=(--batch-jobs "$f"); done
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" rules classify \
  --plan "<plan.yaml>" --group "<group>" "${BATCH[@]}" \
  --fixture-manifest "$ST/manifests/<rung>.json" > "$ST/classify-<group>.json"
jq -r '.result.attempts[] | [.facts.attempt_id, .class, .kind, .detail] | @tsv' \
  "$ST/classify-<group>.json"
```

`classify` reads each `result.json` from its recorded prefix, so an absent
marker is a verified `MISSING_EVIDENCE`; a local mirror (`--evidence-dir`) is
for offline review and counts an attempt it lacks as `NOT_READ`. The operator
applies rule 1 across each cell's attempts:

- a first attempt that is `pass` or `tool-result` is the cell's outcome;
- a first attempt that is `unresolved-infrastructure` or `inconclusive` is
  owed one identical replacement, whose class is the outcome if it is
  conclusive; otherwise the cell is unresolved: it does not pass, both
  attempts stay in the data, and nothing more is spent on it;
- `undetermined` is a stop until its input is supplied.

The FourCast rung's unresolved cell is ps3 at `prefix_count` 5000: its receipt
([`receipts/fourcast-go-screen-20261216/`](../../receipts/fourcast-go-screen-20261216/README.md))
records `ps3.0b5e4e28d5ae.s1` without bound evidence and `ps3.0b5e4e28d5ae.s2`
timed out, graded `PRESSURE_DEGRADED`.

### Replacements

`retry --group` re-runs every case whose latest attempt in the group is
`FAILED` or `NOT_CREATED`. A first attempt owed a replacement that settled
`SUCCEEDED` or `CANCELLED` is re-submitted instead, in a new group (a group
name is used once per ledger). The proposal is **all or nothing**: the retry
sweep and the listed re-submissions are reserved together, and if any listed
replacement does not render, none of the proposal is dispatched.

1. Read the sweep (`status --group "<group>"`, latest attempt per case). Each
   `FAILED` or `NOT_CREATED` latest attempt must be a first attempt owed its
   replacement; declare every other one absent, so the sweep leaves it:

   ```bash
   set -euo pipefail
   ST="<state-directory>"
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" \
     accept-failure --attempt "<attempt id>"
   ```

2. Render the re-submissions, if there are any:

   ```bash
   set -euo pipefail
   ST="<state-directory>"; source "<playbook-settings.sh>"
   REPLACE=(--case "<tool>:<LABEL>")
   test "${#REPLACE[@]}" -gt 0 || { echo "no re-submission listed" >&2; exit 1; }
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
     --suite "$SUITE" --plan "<plan.yaml>" --group "<group>-r1" "${REPLACE[@]}" --repeat \
     "${PROVIDER[@]}" --dry-run > "$ST/dryrun-<group>-r1.txt"
   cut -d' ' -f1 "$ST/dryrun-<group>-r1.txt"
   ```

   Read: each rendered case id is its first attempt's (`<case id>.s1`, the
   ordinal aside), and each rendered request matches its first attempt's
   frozen request (`receipt.json` or the ledger's `request_json`) apart from
   the job name, destination and attempt id.

3. Reserve the whole proposal: one `--propose MACHINE=MAX_RUN_SECONDS` per
   retried attempt (its first attempt's frozen machine type and
   `maxRunDuration`), and the re-submissions' render when there is one.
   `<attempts used>` is from a `status` run in this sitting (step 3's first
   block):

   ```bash
   set -euo pipefail
   ST="<state-directory>"
   SPENT=(); for f in "$ST"/jobs-*.json; do SPENT+=(--spent-jobs "$f"); done
   uv run python benchmark/src/benchmark/campaign.py rules reserve \
     --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml \
     --propose "<machine>=<seconds>" --render "$ST/dryrun-<group>-r1.txt" \
     "${SPENT[@]}" --attempts-used "<attempts used>" > "$ST/reserve-<group>-r1.json"
   jq '.result | {fits, comparison_usd, comparison_attempts, spent_basis}' \
     "$ST/reserve-<group>-r1.json"
   ```

4. **Retry.** Before this block, check that: the sweep read in item 1 is
   every `FAILED` and `NOT_CREATED` latest attempt in the group, and each is
   a first attempt owed its replacement; every listed re-submission rendered
   in item 2 of this sitting and its requests were compared; the reserve in
   item 3 covers the whole proposal (one `--propose` per swept attempt, the
   re-submissions' render) and says `fits: true`.

   ```bash
   set -euo pipefail
   ST="<state-directory>"; source "<playbook-settings.sh>"
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" retry \
     --group "<group>" "${PROVIDER[@]}"
   ```

5. **Re-submit.** Before this block, the same checklist as item 4, and the
   selectors are item 2's, copied unchanged:

   ```bash
   set -euo pipefail
   ST="<state-directory>"; source "<playbook-settings.sh>"
   REPLACE=(--case "<tool>:<LABEL>")
   test "${#REPLACE[@]}" -gt 0 || { echo "no re-submission listed" >&2; exit 1; }
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
     --suite "$SUITE" --plan "<plan.yaml>" --group "<group>-r1" "${REPLACE[@]}" --repeat \
     "${PROVIDER[@]}"
   ```

Then monitor, export and classify the replacements as in steps 5 and 6.

## 7. Report and receipt

```bash
set -euo pipefail
ST="<state-directory>"
uv run python -m benchmark.receipt --state "$ST/campaign.db" --group "<group>" \
  --output "$ST/receipt-<group>"
uv run python benchmark/src/benchmark/report.py --state "$ST/campaign.db" --group "<group>" \
  > "$ST/report-<group>.md"
```

`report.py` exits 1 unless every row is terminal and `SUCCEEDED`, `CANCELLED`
or `ACCEPTED`, and every `SUCCEEDED` row has bound evidence, a clean worker and
a subject that exited 0 with a row count. A `FAILED` row stays `FAILED` after a
successful replacement until it is accepted; a timeout whose job settled
`SUCCEEDED` cannot be accepted, so it keeps the exit at 1 for good. That exit
is bookkeeping, not a finding about a tool; read the report when it exits 1.

The receipt is exported privately, never straight into the repository.
Review it there; then, as the committed FourCast receipt documents, replace the
study estate's identifiers in each frozen provider request
(`attempts[].request`) with placeholders, change nothing else, and record both
digests, as generated (kept privately) and as committed. Only then does it go
into `receipts/` through a reviewed pull request, after the plans, rules files
and audits it cites are on `main`, with a grading extract made as the FourCast
receipt's was.

## 8. Assemble the next rung, then commit it before its data

For each passing cell of a mode its rules file declares accumulating, toward
the next rung's audited count:

```bash
set -euo pipefail
ST="<state-directory>"
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" rules project-memory \
  --plan "<plan.yaml>" --attempt "<attempt id>" --fixture-manifest "$ST/manifests/<rung>.json" \
  --target "<next rung>=<audited count>"
```

For each passing first-rung cell of a declared serial mode, toward each later
rung's count and worker-page deadline (a report-prose input, never a row):

```bash
set -euo pipefail
ST="<state-directory>"
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" rules project-serial \
  --plan "<first-rung plan.yaml>" --attempt "<attempt id>" \
  --fixture-manifest "$ST/manifests/<first rung>.json" --target "<rung>=<count>@<deadline ms>"
```

From these answers and the classes the operator assembles, by the
methodology's rules, which configurations of each selection category enter the
next rung (passed rule 1 on every rung entered; not stopped by rule 2, rule 3
or the spend ceiling), which assisted modes the next plan carries, and which
conditional rows wait on an addendum. The next plan's header records each
admitted and excluded configuration with the attempt ids and arithmetic behind
it. It is checked with `plan_cli` and step 2, reviewed against the
calculators' outputs, and merged before any of it is submitted.

After the last selection rung the operator lists each category's eligible
configurations and applies the preferences in order, each only when at least
one remaining configuration satisfies it: all five contract fields, then every
stated knob at its documented default; then draws among what remains, or takes
it when one remains. A place is empty only when nothing was eligible. Each
`<case id>` is a remaining configuration's first-rung case id:

```bash
set -euo pipefail
uv run python benchmark/src/benchmark/campaign.py rules draw \
  --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml "<case id>" "<case id>"
```

The selection, with each step's list, is recorded and reviewed like a plan.

## What is asked of the owner

- Any change to the methodology or its rules; exceeding a ceiling needs a
  dated rule change first, and the terms file follows it.
- Adding a tool to the roster or dropping one, and every change under
  `tools/` (below).
- Which configurations the spend ceiling sets aside.
- The live-S3 stage: one subject at a time, each settled before the next is
  dispatched, stopping on any `SlowDown`, an unexplained count mismatch, drift
  or a budget breach.

## When tools release new versions

One variable at a time:

1. **Retarget the tool's entry** ([`tool-onboarding.md`](tool-onboarding.md),
   [`capsule-authoring.md`](capsule-authoring.md),
   [`tool-structure.md`](tool-structure.md)) through a pull request: an
   independent review by a reviewer other than its writer, then the owner's
   review, a squash merge and the branch deleted. Give every tool comparable
   setup effort, and disclose the tuning wherever its rows appear.
2. **Rebuild the toolbox and emit an image set** (step 1). A new version is a
   new tool slice, so its cases get new case ids; nothing recorded for the old
   version is rewritten.
3. **Enter the first rung through an addendum**: a plan in its own stage
   directory beside the rung's, on the same fixture, allocation, replay
   settings, timeout and rules, with its rules file, reviewed before it runs.
4. **Later rungs only for configurations that pass rule 1** on the first rung
   at the new version, assembled and reviewed as in step 8.

## What stays a judgement

The calculators apply arithmetic and classification to declared inputs and to
grades the harness derives. Everything below is decided by the operator or the
owner, recorded where the next run can reuse it, and checked in review.

| Judgement | Recorded in |
| --- | --- |
| Each cell's outcome and whether it is owed its one replacement | the next plan's header, with attempt ids |
| Which configurations enter the next rung, and why each other one does not | the next plan's header and rows |
| The selection, step by step | the release report, with the draw's inputs and output |
| The campaign's spend ledger and attempt count | the reviewed launch record, priced with `rules reserve` |
| Which modes and knobs represent a tool fairly, and its documented defaults | the tool's entry (`tools/<tool>/`) and the plan's rows and header |
| Which modes accumulate their listing, and which are single continuation chains | the plan header and rules file, citing the entry's claims |
| The box class per tool class | the plan header's cohort paragraph and its rows |
| Whether a second knob setting deserves an arm | the plan's rows, with the reason in its header |
| Which fixture a rung serves; its staged count and exclusions | the plan's `replay` block, its fixture audit, and its rules file |
| Where a fixture's latency deadlines come from, and whether they are cross-checked | [`docs/instrument.md`](../instrument.md) and the plan header |
| Which configurations the spend ceiling sets aside | the owner's decision, recorded in the next plan's header |
| How to explain a timing grade's limits | the release report's prose; the grade itself is derived |
| The assumptions behind a rule-3 projection, and how it is worded | the release report's prose, citing the attempt ids |
| When calibration controls are owed before a measurement | [`docs/methodology.md`](../methodology.md) and the capacity canary's receipt |
| The Spot rates the reserve uses | [`spot-rates.yaml`](../../benchmark/plans/spot-rates.yaml), dated, or `--spot-rate` with the rate and its source stated where the launch is reviewed |
