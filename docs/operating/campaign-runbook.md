# Running a screening campaign

This is the loop of a functional replay screen, rung by rung, written so that
an operator, a person or an agent, can run the next rung of the 2026-12
campaign or re-run a rung when tools release new versions. The rules are
[`docs/methodology.md`](../methodology.md): the *Material screening change*, the
*Screening addenda and ceiling* change and the *clarification for mechanical
application*, all dated 2026-12-16. Command reference for every step:
[`running.md`](../../benchmark/docs/running.md).

**Who decides what.** The rule calculators (`campaign.py rules`,
[`running.md`](../../benchmark/docs/running.md#screening-rule-calculators)) do the
arithmetic and the per-attempt classification: each attempt's rule-1 class,
rule 2's memory band, rule 3's projection, the seeded draw and the reserve.
Everything else is assembled by the operator from those results, by the
methodology's rules: which cells are owed their one replacement, each cell's
outcome, which configurations enter the next rung, the selection, and the
campaign's spend ledger. The operator writes those decisions, with the attempt
ids and arithmetic they rest on, into the next rung's plan header (the NARA
plan's header is the pattern), and **the plan's review is the gate**: nothing
of a rung is dispatched until its plan, carrying those decisions, has been
reviewed and merged. A calculator that says `undetermined` names a missing
input; supply it, do not work around it.

Account specifics (project, region and zone, network, service accounts, the
credential secret, the registry, the results bucket) live in the operator's
private playbook. The examples are Bash and take them from shell variables.

## Before a rung

A rung is committed and reviewed before any of its data exists:

- its plan, whose header records what the rules leave to it and, for a later
  rung, the decisions that admit each row, with attempt ids;
- `<bucket>.rules.yaml` beside the plan: its staged count and exclusions, its
  accumulating and serial modes, with `plan_sha256` set to `sha256sum` of the
  plan ([plan guide](../../benchmark/plans/README.md#a-screens-declarations-sit-beside-its-plan));
- the fixture audit beside them where the fixture is new; an addendum to a rung
  that has run goes in its own stage directory beside the rung's plan.

Keep the campaign's state outside the repository: one directory with
`campaign.db` (every rung shares it), the image set, each launch's dry-run
render, every export of the provider's job records, local manifest copies, the
calculators' outputs and the receipt drafts.

```bash
# From the operator's private playbook.
ST="/path/to/state/screen-2026-12"   # outside the repository
SUITE=campaign-2026-12               # fixed for the life of the ledger
TERMS=benchmark/plans/campaigns/screen-2026-12.terms.yaml
PLAN=benchmark/plans/campaigns/nara-replay/go-screen/nara-1950-census.yaml
GROUP=nara-screen
PROVIDER=(--project "$PROJECT" --location "$REGION" --zone "$ZONE" --provisioning SPOT
  --results-bucket "$RESULTS_BUCKET" --image-set "$ST/images.json"
  --anonymous-worker-sa "$ANON_SA" --authenticated-worker-sa "$AUTH_SA"
  --secret-resource "$SECRET_VERSION" --network "$NETWORK" --subnetwork "$SUBNETWORK")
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

Each check must pass before the reserve is computed or anything is submitted.

- **The plan loads**, every row resolves and the roster is complete:

  ```bash
  uv run python -m benchmark.plan_cli --path "$PLAN"
  ```

- **The plan's own dispatch preconditions hold**, as its header states them,
  and are recorded. The flat rung, for one, is not dispatched until its
  fixture's serial-control latency cross-check has been run and recorded.

- **The rows to dispatch are named once.** Build the selectors from the
  reviewed plan header's admitted rows (each `LABEL` is the row's `case` in
  `plan_cli --path "$PLAN" --json`) and pass the same array, unchanged, to the
  dry run and to the submission. `submit` with no `--case` at all runs every
  row of the plan, so an empty array is never passed: when nothing qualifies,
  nothing is dispatched and the plan's review records why.

  ```bash
  CASES=(--case "rclone:LABEL" --case "s7cmd:LABEL")   # the admitted rows only
  ADMITTED=$(( ${#CASES[@]} / 2 ))
  ```

- **Every admitted cell, and only those, renders against the real image set.**
  Keep the render: the reserve reads it whole.

  ```bash
  rm -f "$ST/dryrun-$GROUP.txt"   # only a render that succeeded is kept
  if (( ADMITTED == 0 )); then
    echo "no admitted row: nothing to dispatch" >&2
  elif uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
      --suite "$SUITE" --plan "$PLAN" --group "$GROUP" "${CASES[@]}" "${PROVIDER[@]}" \
      --dry-run > "$ST/dryrun-$GROUP.txt.part"; then
    mv "$ST/dryrun-$GROUP.txt.part" "$ST/dryrun-$GROUP.txt"
    tail -n 1 "$ST/dryrun-$GROUP.txt"   # must announce $ADMITTED attempt(s) and 0 slot(s)
    grep -v '^campaign: ' "$ST/dryrun-$GROUP.txt" | cut -d' ' -f1   # the rendered attempts
    grep -c '"provisioningModel":"SPOT"' "$ST/dryrun-$GROUP.txt"
    grep -o '"secretVariables"' "$ST/dryrun-$GROUP.txt" | wc -l
  else
    rm -f "$ST/dryrun-$GROUP.txt.part"
    echo "the dry run failed: nothing to dispatch" >&2
  fi
  ```

  The closing line must announce exactly `$ADMITTED` attempts and no slot, and
  the rendered attempts must be the admitted rows, tool for tool; anything
  else is a stop. (A screen has no slots.)
  Every request is on Spot, carries the network and subnetwork and says
  `"maxRetryCount":0`; every signing case runs as the authenticated worker
  and carries `"secretVariables"`.

- **The fixture hashes to what the plan binds.** Download the manifest and any
  companions and compare them with `fixture_sha256` and the rows' companion
  digests; keep the manifest for the calculators:

  ```bash
  gcloud storage cp "$FIXTURE_DIR/manifest.json" "$ST/manifests/nara.json"
  sha256sum "$ST/manifests/nara.json"
  ```

  `$FIXTURE_DIR` is the directory of the plan's `fixture_uri`. A Java-era
  parts fixture has no manifest; its count is the audit's.

- **Signing cells have a credential.** The runner identity may not read the
  secret's metadata, by design; cite the last signed attempt that succeeded
  when the launch is reviewed.

### 3. Reserve

```bash
rm -f "$ST/reserve-$GROUP.json"   # only a reserve computed now is read by step 4
unset USED
if uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status \
    > "$ST/status-now.txt"; then
  USED=$(grep -vc '^slot ' "$ST/status-now.txt") || true   # grep -c exits 1 on a zero count
  SPENT=(); for f in "$ST"/jobs-*.json; do SPENT+=(--spent-jobs "$f"); done
  uv run python benchmark/src/benchmark/campaign.py rules reserve --terms "$TERMS" \
    --render "$ST/dryrun-$GROUP.txt" "${SPENT[@]}" --attempts-used "${USED:?no attempt count}" \
    > "$ST/reserve-$GROUP.json.part" && mv "$ST/reserve-$GROUP.json.part" "$ST/reserve-$GROUP.json"
else
  echo "status failed: no attempt count, so no reserve and no dispatch" >&2
fi
```

The operator supplies what the reserve cannot know. Attempts used is every
attempt row of the ledger, counted only from a `status` run that succeeded in
this block; otherwise there is no reserve file, and step 4 does not submit. Spend to date is every settled
job of the campaign, priced exactly from every provider export; the reserve
names how many jobs it priced, which must equal the attempt rows the
provider created (every row of `status` except those never created), and a
job still running in an export blocks the reserve until it settles. A job
of another launch still outstanding is reserved with
`--outstanding MACHINE=MAX_RUN_SECONDS` from its render. `fits` must be true:
spent plus every reserve within USD 25, and attempts used plus the proposal
within 100, both compared exactly. If it is false, nothing is dispatched, and
the owner decides what the ceiling sets aside.

Before a campaign's first launch there is no ledger and nothing spent:

```bash
rm -f "$ST/reserve-$GROUP.json"
if [ ! -e "$ST/campaign.db" ]; then
  uv run python benchmark/src/benchmark/campaign.py rules reserve --terms "$TERMS" \
    --render "$ST/dryrun-$GROUP.txt" --spent-usd 0 --attempts-used 0 \
    > "$ST/reserve-$GROUP.json.part" && mv "$ST/reserve-$GROUP.json.part" "$ST/reserve-$GROUP.json"
else
  echo "a ledger exists: this is not a first launch" >&2
fi
```

### 4. Submit

Only after a successful render of the admitted rows and a reserve computed
from it that fits:

```bash
if (( ADMITTED > 0 )) && [ -s "$ST/dryrun-$GROUP.txt" ] \
    && jq -e '.result.fits == true' "$ST/reserve-$GROUP.json" > /dev/null; then
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
    --suite "$SUITE" --plan "$PLAN" --group "$GROUP" "${CASES[@]}" "${PROVIDER[@]}"
else
  echo "not submitted: no admitted row, no render, or no reserve that fits" >&2
fi
```

### 5. Monitor, and keep the provider's records

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" poll --watch --interval 60
TMP=$(mktemp "$ST/.jobs-export-XXXXXX")
if gcloud batch jobs list --project "$PROJECT" --location "$REGION" \
    --filter "labels.suite=$SUITE" --format json > "$TMP"; then
  EXPORT=$(mktemp --suffix=.json "$ST/jobs-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
  mv "$TMP" "$EXPORT" && chmod a-w "$EXPORT"
else
  rm -f "$TMP"
  echo "the export failed: nothing published" >&2
fi
BATCH=(); for f in "$ST"/jobs-*.json; do BATCH+=(--batch-jobs "$f"); done
```

The job records are the only record of a Spot preemption and the basis of
spend. An export is collected under a temporary name and published as a
uniquely named, read-only `jobs-*.json` only once the collection succeeded; it
is never overwritten: a job that
ages out of the provider's list stays in an earlier file, and every export is
passed to `classify` (`BATCH`) and to the reserve (`SPENT`).

### 6. Classify, then assemble each cell's outcome

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" rules classify \
  --plan "$PLAN" --group "$GROUP" "${BATCH[@]}" \
  --fixture-manifest "$ST/manifests/nara.json" > "$ST/classify-$GROUP.json"
```

`classify` reads each attempt's `result.json` from its recorded prefix, so an
absent marker there is a verified `MISSING_EVIDENCE`; a local mirror
(`--evidence-dir`) is for offline review and counts an attempt it lacks as
`NOT_READ`. Each attempt gets its class and the facts behind it. The operator
then applies rule 1 across each cell's attempts:

- a first attempt that is `pass` or `tool-result` is the cell's outcome;
- a first attempt that is `unresolved-infrastructure` or `inconclusive` is owed
  one identical replacement, and the replacement's class is the outcome if it
  is conclusive; if it is not, the cell is unresolved: it does not pass, both
  attempts stay in the data, and nothing more is spent on it;
- an `undetermined` attempt is a stop until its input is supplied.

The FourCast rung has one unresolved cell, ps3 at `prefix_count` 5000: its
receipt ([`receipts/fourcast-go-screen-20261216/`](../../receipts/fourcast-go-screen-20261216/README.md))
records `ps3.0b5e4e28d5ae.s1` without bound evidence and `ps3.0b5e4e28d5ae.s2`
timed out, graded `PRESSURE_DEGRADED`.

To replace, in this order:

1. **See what `retry` would sweep.** `retry --group` re-submits every case
   whose latest attempt in the group is `FAILED` or `NOT_CREATED`
   (`uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db"
   status --group "$GROUP"` lists them). Each must be a first attempt owed its
   replacement; accept every other one first, so `retry` cannot re-run it:

   ```bash
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" \
     accept-failure --attempt ATTEMPT_ID
   ```

2. **Render the re-submissions.** Every first attempt owed a replacement that
   `retry` does not sweep, one settled `SUCCEEDED` (a timeout under
   instrument pressure, an unbound result) or `CANCELLED` (unbound evidence),
   goes in one new group, with one array of its exact selectors, guarded like
   `CASES`. A later round takes a new group name; a group name is used once
   per ledger. `FIRST` lists the first attempts' case ids:

   ```bash
   REPLACE=(--case "TOOL:LABEL")
   FIRST=(TOOL.CASEHASH)
   rm -f "$ST/dryrun-$GROUP-r1.txt"
   if (( ${#REPLACE[@]} > 0 )) && uv run python benchmark/src/benchmark/campaign.py \
       --state "$ST/campaign.db" submit --suite "$SUITE" --plan "$PLAN" --group "$GROUP-r1" \
       "${REPLACE[@]}" --repeat "${PROVIDER[@]}" --dry-run > "$ST/dryrun-$GROUP-r1.txt.part"; then
     mv "$ST/dryrun-$GROUP-r1.txt.part" "$ST/dryrun-$GROUP-r1.txt"
     diff <(printf '%s\n' "${FIRST[@]}" | sort) \
       <(grep -v '^campaign: ' "$ST/dryrun-$GROUP-r1.txt" | cut -d' ' -f1 | sed 's/\.s[0-9]*$//' | sort) \
       && echo "the rendered case ids are the first attempts'"
   else
     rm -f "$ST/dryrun-$GROUP-r1.txt.part"
     echo "no re-submission rendered" >&2
   fi
   ```

   The rendered case ids must be the first attempts' (the case id hashes the
   whole treatment), and each rendered request must match its first attempt's
   frozen request apart from the attempt's own identifiers. Only when both
   hold does the operator set `REQUESTS_MATCH=yes`.

3. **Reserve every replacement together**, in one call: the retries with one
   `--propose MACHINE=MAX_RUN_SECONDS` each (the first attempt's frozen
   `maxRunDuration`), and the re-submissions' render when there is one.

   ```bash
   RETRIES=(--propose n4-highcpu-8=3005)   # one per FAILED first attempt retry sweeps
   PROPOSAL=("${RETRIES[@]}")
   [ -s "$ST/dryrun-$GROUP-r1.txt" ] && PROPOSAL+=(--render "$ST/dryrun-$GROUP-r1.txt")
   rm -f "$ST/reserve-$GROUP-r1.json"
   unset USED
   if uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status \
       > "$ST/status-now.txt"; then
     USED=$(grep -vc '^slot ' "$ST/status-now.txt") || true
     SPENT=(); for f in "$ST"/jobs-*.json; do SPENT+=(--spent-jobs "$f"); done
     uv run python benchmark/src/benchmark/campaign.py rules reserve --terms "$TERMS" \
       "${PROPOSAL[@]}" "${SPENT[@]}" --attempts-used "${USED:?no attempt count}" \
       > "$ST/reserve-$GROUP-r1.json.part" \
       && mv "$ST/reserve-$GROUP-r1.json.part" "$ST/reserve-$GROUP-r1.json"
   else
     echo "status failed: no reserve, no replacement" >&2
   fi
   ```

4. **Retry** the `FAILED` first attempts, only under a reserve that fits:

   ```bash
   if (( ${#RETRIES[@]} > 0 )) \
       && jq -e '.result.fits == true' "$ST/reserve-$GROUP-r1.json" > /dev/null; then
     uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" retry \
       --group "$GROUP" "${PROVIDER[@]}"
   else
     echo "not retried: nothing to retry, or no reserve that fits" >&2
   fi
   ```

5. **Re-submit**, only after the render, the comparison and a reserve that
   fits:

   ```bash
   if (( ${#REPLACE[@]} > 0 )) && [ -s "$ST/dryrun-$GROUP-r1.txt" ] \
       && [ "${REQUESTS_MATCH:-no}" = yes ] \
       && jq -e '.result.fits == true' "$ST/reserve-$GROUP-r1.json" > /dev/null; then
     uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
       --suite "$SUITE" --plan "$PLAN" --group "$GROUP-r1" "${REPLACE[@]}" --repeat \
       "${PROVIDER[@]}"
   else
     echo "not re-submitted: no render, no comparison, or no reserve that fits" >&2
   fi
   ```

6. **Monitor, export the job records again, and classify the replacement
   group** the same way, then reassemble the affected cells.

### 7. Report and receipt

```bash
uv run python benchmark/src/benchmark/report.py --state "$ST/campaign.db" --group "$GROUP" \
  > "$ST/report-$GROUP.md"
uv run python -m benchmark.receipt --state "$ST/campaign.db" --group "$GROUP" \
  --output "$ST/receipt-$GROUP"
```

`report.py` exits 1 unless every row is terminal and `SUCCEEDED`, `CANCELLED`
or `ACCEPTED`, and every `SUCCEEDED` row has bound evidence, a clean worker and
a subject that exited 0 with a row count. A `FAILED` row stays `FAILED` after a
successful replacement until it is accepted. A timeout whose job the provider
settled `SUCCEEDED` cannot be accepted (`accept-failure` takes only `FAILED`
or `NOT_CREATED`), so it keeps the exit at 1 for good; that is bookkeeping, not
a finding about the tool. Report each replacement group the same way.

The receipt is exported privately, into the state directory, never straight
into the repository. Review it there; then, as the committed FourCast receipt
documents, replace the study estate's identifiers in each frozen provider
request (`attempts[].request`) with placeholders, change nothing else, and
record both digests: the receipt as generated, kept privately, and as
committed. Only then does it go into `receipts/` through a reviewed pull
request, after the plans, rules files and audits it cites are on `main`, with
a grading extract made as the FourCast receipt's was.

### 8. Assemble the next rung, then commit it before its data

For each passing cell of a mode the plan's rules file declares accumulating:

```bash
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" rules project-memory \
  --plan "$PLAN" --attempt ATTEMPT_ID --fixture-manifest "$ST/manifests/nara.json" \
  --target flat=13868442
```

For each passing first-rung cell of a declared serial mode, rule 3's
projection is a report-prose input, never a row:

```bash
FIRST=benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" rules project-serial \
  --plan "$FIRST" --attempt ATTEMPT_ID --fixture-manifest "$ST/manifests/fourcast.json" \
  --target nara=13540310@86
```

The targets' sizes and deadlines are the later rungs' audited counts and plan
deadlines. From the classes and these results the operator assembles, by the
methodology's rules, which configurations of each selection category enter
the next rung (passed rule 1 on every rung entered; not stopped by rule 2,
rule 3 or the spend ceiling), which assisted modes the next plan carries, and
which conditional rows wait on an addendum. The next plan's header records
each admitted and excluded configuration with the attempt ids and arithmetic
behind it; its rules file and audit sit beside it. It is checked with
`plan_cli --path` and step 2, reviewed against the calculators' outputs, and
merged to `main` before any of it is submitted.

After the last selection rung the operator lists each category's eligible
configurations and applies the preferences in order, each only when at least
one remaining configuration satisfies it (the methodology's dated
clarification): if any has all five contract fields, keep those; then, if any
has every stated knob at its documented default, keep those; draw among what
remains, or take it when one remains. A place is empty only when no
configuration was eligible:

```bash
uv run python benchmark/src/benchmark/campaign.py rules draw --terms "$TERMS" CASE_ID CASE_ID
```

Each `CASE_ID` is the configuration's first-rung case id. The selection, with
each step's list, is recorded and reviewed like a plan.

## What is asked of the owner

These are never the operator's to decide:

- any change to the methodology or its rules; exceeding a ceiling needs a
  dated rule change first, and the terms file follows it;
- adding a tool to the roster or dropping one, and every change under
  `tools/` (the review and merge sequence below);
- which configurations the spend ceiling sets aside;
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
   tool comparable setup effort, and disclose the tuning wherever its rows
   appear.
2. **Rebuild the toolbox and emit an image set** (step 1). A new version is a
   new tool slice, so every case of the tool gets a new case id; nothing
   recorded for the old version is rewritten.
3. **Enter the first rung through an addendum**: a plan in its own stage
   directory beside the rung's, on the same fixture, allocation, replay
   settings, timeout and rules, with its rules file, reviewed before it runs.
4. **Later rungs only for configurations that pass rule 1** on the first rung
   at the new version, assembled and reviewed as in step 8.

## What stays a judgement

The calculators apply arithmetic and classification to declared inputs and to
grades the harness derives. Everything below is decided by a person (or an
agent acting as the operator), recorded where the next run can reuse it, and
checked in review.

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
