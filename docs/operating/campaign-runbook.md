# Running a screening campaign

This is the loop of a functional replay screen, rung by rung, written so that
an operator, or an agent following it, can run the next rung of the 2026-12
campaign or re-run a rung when tools release new versions. The rules it applies
are [`docs/methodology.md`](../methodology.md): the *Material screening change*,
the *Screening addenda and ceiling* change and the *clarification for
mechanical application*, all dated 2026-12-16. `campaign decide` applies them
([`running.md`](../../benchmark/docs/running.md#decide-what-the-rules-send-forward));
this page says when to run it and what to do with what it says. Command
reference for every step: [`running.md`](../../benchmark/docs/running.md).

**What `decide` decides from.** A decision is given only from a complete,
consistent campaign: the campaign file, every rung plan it names in order,
the whole ledger, the evidence of every attempt and the provider's record of
every job. Anything missing, partial, contradictory or ambiguous is
`undetermined` for the cell it touches and for every decision that depends on
it (entrants, selection, the reserve). An `undetermined` is a stop: find the
missing input, do not work around it. `decide` dispatches nothing.

Account specifics (project, region and zone, network, service accounts, the
credential secret, the registry, the results bucket) live in the operator's
private playbook, not here. The examples below are Bash and take them from
shell variables.

## Before a rung

A rung is committed and reviewed before any of its data exists:

- its plan, whose header says in prose what the rules leave to it;
- `<bucket>.decisions.yaml` beside the plan, the same declarations in the form
  `decide` reads, with `plan_sha256` set to `sha256sum` of the plan
  ([plan guide](../../benchmark/plans/README.md#a-screens-declarations-sit-beside-its-plan));
- the fixture audit beside them where the fixture is new; the decisions
  file's staged count is the audited count (the manifest total for a
  SeekParquet fixture, which `decide` re-reads);
- the plan's place in the campaign file
  ([`screen-2026-12.campaign.yaml`](../../benchmark/plans/campaigns/screen-2026-12.campaign.yaml)):
  a new rung, or an addendum plan inside an existing rung.

Keep the campaign's state outside the repository: one directory with
`campaign.db` (every rung of the campaign shares it, so the ceilings count all
of them), the image set, each launch's dry-run render, the provider's job
records, local manifest copies and the decision records.

```bash
# From the operator's private playbook.
ST="/path/to/state/screen-2026-12"   # outside the repository
SUITE=campaign-2026-12               # fixed for the life of the ledger
CAMPAIGN=benchmark/plans/campaigns/screen-2026-12.campaign.yaml
PLAN=benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml
GROUP=nara-screen
PROVIDER=(--project "$PROJECT" --location "$REGION" --zone "$ZONE" --provisioning SPOT
  --results-bucket "$RESULTS_BUCKET" --image-set "$ST/images.json"
  --anonymous-worker-sa "$ANON_SA" --authenticated-worker-sa "$AUTH_SA"
  --secret-resource "$SECRET_VERSION" --network "$NETWORK" --subnetwork "$SUBNETWORK")
# Every decide call reads the whole campaign: all manifests, all job records.
DECIDE=(--campaign "$CAMPAIGN" --batch-jobs "$ST/jobs.json"
  --fixture-manifest "$ST/manifests/fourcast.json" --fixture-manifest "$ST/manifests/nara.json")
```

## The loop

### 1. Build the toolbox at the submitting revision

From a clean checkout of the revision that will submit:

```bash
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$(git rev-parse HEAD)" --tag benchmark-toolbox:local
```

Push it through the registry operation in the private playbook, record the
immutable digest, and emit the image set from the same revision:

```bash
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$(git rev-parse HEAD)" \
  --image-set "$ST/images.json" --image-uri "$REGISTRY/benchmark-toolbox@sha256:$DIGEST"
```

### 2. Preflight

Each check is offline or read-only, and each must pass before anything is
submitted.

- **The plan loads**, every row resolves and the roster is complete:

  ```bash
  uv run python -m benchmark.plan_cli --path "$PLAN"
  ```

- **`decide` reads the campaign with this plan in it**, and says which
  configurations are entitled to this rung (`## Entrants for the next rung`).
  A plan row for a configuration that is not `in` (or, for an assisted mode,
  `plan-decision`) is not dispatched; select the rows that are with `--case`.

  ```bash
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
    "${DECIDE[@]}" --json "$ST/decision-before-$GROUP.json"
  ```

  Before a campaign's first launch there is no ledger; pass `--first-launch`.

- **Every cell renders against the real image set.** Keep the render: the
  reserve check reads it whole.

  ```bash
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
    --suite "$SUITE" --plan "$PLAN" --group "$GROUP" "${PROVIDER[@]}" --dry-run \
    > "$ST/dryrun-$GROUP.txt"
  ```

  Its last line counts rows, attempts and slots; a screen has no slots. Every
  request must be on Spot, carry the network and subnetwork, and say
  `"maxRetryCount":0`; every signing case runs as the authenticated worker and
  carries `"secretVariables"`:

  ```bash
  grep -c '"provisioningModel":"SPOT"' "$ST/dryrun-$GROUP.txt"
  grep -o '"secretVariables"' "$ST/dryrun-$GROUP.txt" | wc -l
  ```

- **The fixture hashes to what the plan binds.** Download the manifest and any
  companions and compare them with the plan's `fixture_sha256` and the rows'
  companion digests; keep the manifest for `decide`:

  ```bash
  gcloud storage cp "$FIXTURE_DIR/manifest.json" "$ST/manifests/nara.json"
  sha256sum "$ST/manifests/nara.json"
  ```

  `$FIXTURE_DIR` is the directory of the plan's `fixture_uri`. A Java-era
  parts fixture has no manifest; its count is the audit's.

- **Signing cells have a credential.** The runner identity may not be able to
  read the secret's metadata, by design; the evidence that it works is the last
  signed attempt that succeeded, cited by attempt id when the launch is
  reviewed.

### 3. Reserve

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
  "${DECIDE[@]}" --propose-dry-run "$ST/dryrun-$GROUP.txt"
```

The *Spend* section must say `Fits: yes`: provider-recorded spend to date plus
the reserve (each outstanding and each proposed job's `maxRunDuration` and
ten minutes, at the Spot rate) within USD 25, and attempts used plus proposed
within 100. `Fit undetermined` lists what is missing, usually a job record:
export the records again (step 5) and repeat. If it does not fit, nothing is
dispatched; the owner decides which configurations the ceiling sets aside, and
the campaign file records each one under `set_aside_by_spend_ceiling`
([below](#what-is-asked-of-the-owner)).

### 4. Submit

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
  --suite "$SUITE" --plan "$PLAN" --group "$GROUP" "${PROVIDER[@]}"
```

### 5. Monitor, and keep the provider's records

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" poll --watch --interval 60
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status
gcloud batch jobs list --project "$PROJECT" --location "$REGION" \
  --filter "labels.suite=$SUITE" --format json > "$ST/jobs.json"
```

The job records are the only record of a Spot preemption and the basis of
spend, so `$ST/jobs.json` must cover every job the ledger holds. Keep the
listing cumulative: if older jobs have aged out of the provider's list, keep
their earlier exports and pass each file with its own `--batch-jobs`.

### 6. Classify, and replace only what rule 1 allows

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
  "${DECIDE[@]}" --json "$ST/decision-$GROUP.json"
```

`decide` reads each attempt's `result.json` from its recorded prefix, so an
absent marker there is a verified `MISSING_EVIDENCE`. A local mirror
(`--evidence-dir`) is for offline review only: it must hold every attempt of
the campaign, because an attempt it lacks is `NOT_READ`, not missing.

Read the *Rule 1* tables. Then, in this order:

1. **Stop on `undetermined`.** A cell that is undetermined (a missing job
   record, an unread marker, a history with a gap, a row still running) blocks
   every decision that depends on it. Supply the input, or wait for the row,
   and run `decide` again.
2. **Enumerate what `retry` would sweep.** `retry --group` re-submits every
   case whose latest attempt in the group is `FAILED` or `NOT_CREATED`.
   `status --group "$GROUP"` lists them. Each must be the first attempt of a
   cell `decide` says is `replacement-owed`. Every other one (a `FAILED`
   attempt `decide` classes as the tool's result, or a replacement that
   settled `FAILED`) is declared absent first, so `retry` cannot re-run it:

   ```bash
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" \
     accept-failure --attempt ATTEMPT_ID
   ```

3. **Reserve every replacement together**, one `--propose-replacement` per
   owed cell (decide refuses any other):

   ```bash
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
     "${DECIDE[@]}" --propose-replacement FIRST_ATTEMPT_ID --propose-replacement OTHER_ID
   ```

4. **Replace.** First attempts that settled `FAILED`:

   ```bash
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" retry \
     --group "$GROUP" "${PROVIDER[@]}"
   ```

   A first attempt that settled `SUCCEEDED` but is owed a replacement (an
   unbound result, for instance) is re-submitted as its exact row in a new
   group; `LABEL` is the row's `case` in `plan_cli --path "$PLAN" --json`. Its
   dry run must name the first attempt's case id, which hashes the whole
   treatment, and its rendered request must match the first attempt's frozen
   request apart from the attempt's own identifiers. Then submit it:

   ```bash
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
     --suite "$SUITE" --plan "$PLAN" --case "TOOL:LABEL" --repeat --group "$GROUP-r1" \
     "${PROVIDER[@]}" --dry-run
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
     --suite "$SUITE" --plan "$PLAN" --case "TOOL:LABEL" --repeat --group "$GROUP-r1" \
     "${PROVIDER[@]}"
   ```

5. **Monitor and export the job records again** (step 5), then run `decide`
   again. It reads the whole ledger, so the replacement group is in scope
   without naming it; a cell with a second replacement is `undetermined`.

A cell whose replacement is also unresolved or inconclusive is `unresolved`:
it does not pass, both attempts stay in the data, and nothing more is spent on
it. The FourCast rung has one such cell, ps3 at `prefix_count` 5000: in its
receipt ([`receipts/fourcast-go-screen-20261216/`](../../receipts/fourcast-go-screen-20261216/README.md))
`ps3.0b5e4e28d5ae.s1` has no bound evidence and `ps3.0b5e4e28d5ae.s2` timed
out graded `PRESSURE_DEGRADED`.

### 7. Report and receipt

```bash
uv run python benchmark/src/benchmark/report.py --state "$ST/campaign.db" --group "$GROUP" \
  > "$ST/report-$GROUP.md"
uv run python -m benchmark.receipt --state "$ST/campaign.db" --group "$GROUP" \
  --output "receipts/<name>"
```

`report.py` exits 1 unless the group is final and its subjects succeeded:
every row terminal, every row `SUCCEEDED`, `CANCELLED` or `ACCEPTED` (a
`FAILED` row stays `FAILED` even after a successful replacement, until it is
accepted), and every `SUCCEEDED` row with bound evidence, a clean worker and a
subject that exited 0 with a row count. A screen with a timeout or a
preemption therefore exits 1 until those rows are accepted; the exit is about
the group's bookkeeping, not about a tool. Report the replacement group the
same way. The receipt goes into `receipts/` through a reviewed pull request,
after the plans, declarations and audits it cites are on `main`; its grading
extract follows the FourCast receipt's.

### 8. Decide, then write the next rung before its data

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
  "${DECIDE[@]}" --json "$ST/decision-$GROUP.json"
```

The *Entrants* table is what the next rung may run: `in` (with `runs once to
confirm` where rule 2 says so), `plan-decision` for an assisted mode, and
nothing else. The next rung's plan, its decisions file and its place in the
campaign file are written from that table, checked with `plan_cli --path` and
step 2's preflight, reviewed and merged to `main` before any of it is
submitted. The rule-3 rows are inputs to report prose, with the attempt ids
and assumptions they carry; they never become rows.

After the last selection rung, `decide`'s *Selection* names each category's
configuration: five contract fields first, then every stated knob at its
documented default, then `random.Random(20261216).choice` over the sorted
first-rung case ids. A category with any unsettled configuration is withheld.

## What is asked of the owner

`decide` never dispatches, and these are never the operator's to decide:

- any change to the methodology or its rules; exceeding a ceiling needs a
  dated rule change first, and the campaign file follows it;
- adding a tool to the roster or dropping one, and every change under
  `tools/` (the review and merge sequence below);
- which configurations the spend ceiling sets aside, recorded in the campaign
  file;
- the live-S3 stage: one subject at a time, each settled before the next is
  dispatched, stopping on any `SlowDown`, an unexplained count mismatch, drift
  or a budget breach.

## When tools release new versions

One variable at a time:

1. **Retarget the tool's entry** ([`tool-onboarding.md`](tool-onboarding.md),
   [`capsule-authoring.md`](capsule-authoring.md),
   [`tool-structure.md`](tool-structure.md)). The change goes through a pull
   request: an independent review by a reviewer other than its writer, then
   the owner's review, then a squash merge and the branch deleted. Give every
   tool comparable setup effort: explore the same knobs a tuned tool got, and
   disclose the tuning wherever its rows appear.
2. **Rebuild the toolbox and emit an image set** (step 1). A new version is a
   new tool slice: every case of the tool gets a new case id, and `decide`
   treats it as a new configuration with its own history. Nothing recorded for
   the old version is rewritten.
3. **Enter the first rung through an addendum**: a plan in its own stage
   directory beside the rung's (`go-screen-addendum-<what>/`), on the same
   fixture, allocation, replay settings, timeout and rules, with its decisions
   file, added to that rung in the campaign file. Run it through the loop.
4. **Later rungs only for configurations that pass rule 1** on the first rung
   at the new version, under the same rules.

## What stays a judgement

`decide` applies rules to declared inputs and to grades the harness derives;
it does not choose the inputs or interpret the grades. Each of these is
decided by a person, recorded where the next run can reuse it, and reviewed.

| Judgement | Recorded in |
| --- | --- |
| Which modes and knobs represent a tool fairly, and its documented defaults | the tool's entry (`tools/<tool>/`), then the plan's rows and header and its decisions file |
| Which modes accumulate their listing, and which are single continuation chains | the plan header and decisions file, citing the entry's claims |
| The box class per tool class | the plan header's cohort paragraph and its rows |
| Whether a second knob setting deserves an arm | the plan's rows, with the reason in its header (the addenda change for s7cmd's depth) |
| Which fixture a rung serves; its staged count and exclusions | the plan's `replay` block, its fixture audit, and its decisions file |
| Where a fixture's latency deadlines come from, and whether they are cross-checked | [`docs/instrument.md`](../instrument.md) and the plan header |
| Whether to carry assisted modes further | the next plan's rows and header |
| Which configurations the spend ceiling sets aside | the campaign file, after the owner's decision |
| How to explain a timing grade's limits (a short run too sparse to grade, a run under pressure) | the release report's prose; the grade itself is derived and is not a judgement |
| The assumptions behind a rule-3 projection, and how it is worded | the release report's prose, citing the attempt ids `decide` gives |
| When calibration controls are owed before a measurement | [`docs/methodology.md`](../methodology.md) and the capacity canary's receipt |
| The Spot rates the reserve uses | [`spot-rates.yaml`](../../benchmark/plans/spot-rates.yaml), dated, or `--spot-rate` with the rate and its source stated where the decision is reviewed |
