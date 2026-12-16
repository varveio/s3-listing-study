# Running a screening campaign

This is the loop the 2026-12 campaign ran for its first rung, written so that an
operator, or an agent following it, can run the next rung or re-run a rung when
tools release new versions. The rules it applies are
[`docs/methodology.md`](../methodology.md), the *Material screening change —
2026-12-16*: rule 1 (function), rule 2 (memory), rule 3 (serial chains),
selection, and the spend ceiling with its reserve. `campaign decide` applies
those rules mechanically
([`running.md`](../../benchmark/docs/running.md#decide-what-the-rules-send-forward));
this page says when to run it and what to do with what it says. The command
reference for every step is [`running.md`](../../benchmark/docs/running.md).

Account specifics (project, region and zone, network, service accounts, the
credential secret, the registry) live in the operator's private playbook, not
here. The commands below take them from shell variables.

## Before the rung

A rung is one plan and its declarations, committed and reviewed before any of
its data exists:

- the plan, whose header says in prose what the rules leave to it
  ([`go-screen`](../../benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml)
  is the first rung's);
- `<bucket>.decisions.yaml` beside it, the same declarations in the form
  `decide` reads ([plan guide](../../benchmark/plans/README.md#a-screens-declarations-sit-beside-its-plan)),
  with `plan_sha256` set to the plan's digest (`sha256sum PLAN`);
- the fixture audit beside them, where the fixture is new
  ([the first rung's](../../benchmark/plans/campaigns/fourcast-replay/go-screen/README.md)).

Keep the campaign's state outside the repository: one directory holding
`campaign.db`, the image set, each launch's dry-run render, logs, the Batch
job records and the decision records. The ledger is the campaign's; every
rung of one campaign shares it, so the ceilings are counted over all of them.

```sh
# From the operator's private playbook.
ST=/path/to/state/<campaign>            # outside the repository
SUITE=campaign-2026-12                  # fixed for the life of the ledger
PLAN=benchmark/plans/campaigns/fourcast-replay/go-screen/noaa-nws-fourcastnetgfs-pds.yaml
GROUP=fc-screen
PROVIDER=(--project "$PROJECT" --location "$REGION" --zone "$ZONE" --provisioning SPOT
  --results-bucket "$RESULTS_BUCKET" --image-set "$ST/images.json"
  --anonymous-worker-sa "$ANON_SA" --authenticated-worker-sa "$AUTH_SA"
  --secret-resource "$SECRET_VERSION" --network "$NETWORK" --subnetwork "$SUBNETWORK")
```

## The loop

### 1. Build the toolbox at the submitting revision

From a clean checkout at the revision that will submit (`origin/main`):

```sh
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$(git rev-parse HEAD)" --tag benchmark-toolbox:local
```

Push it through the registry operation in the private playbook and record the
immutable digest, then emit the image set from the same revision:

```sh
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$(git rev-parse HEAD)" \
  --image-set "$ST/images.json" --image-uri "$REGISTRY/benchmark-toolbox@sha256:$DIGEST"
```

### 2. Preflight

Every check below is offline or read-only, and every one must pass before
anything is submitted.

- **The plan loads**, every row resolves, and the roster is complete:

  ```sh
  uv run python -m benchmark.plan_cli --path "$PLAN"
  ```

- **Every cell renders against the real image set.** Keep the render; the
  reserve check reads it.

  ```sh
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
    --suite "$SUITE" --plan "$PLAN" --group "$GROUP" "${PROVIDER[@]}" --dry-run \
    > "$ST/dryrun-$GROUP.txt"
  ```

  Its last line counts rows, attempts and slots; a screen has no slots. Each
  rendered request must say `"provisioningModel":"SPOT"`, carry the network
  and subnetwork, and have `"maxRetryCount":0`; each signing case (a row whose
  capsule has no unsigned path) must run as the authenticated worker and carry
  `"secretVariables"`. Count them:

  ```sh
  grep -c '"provisioningModel":"SPOT"' "$ST/dryrun-$GROUP.txt"
  grep -o '"secretVariables"' "$ST/dryrun-$GROUP.txt" | wc -l
  ```

- **The fixture hashes to what the plan binds.** Download the manifest and any
  companions from clean and compare with `fixture_sha256` and the rows'
  `shard_file_sha256` / `hints_file_sha256`:

  ```sh
  gcloud storage cp "$FIXTURE_DIR/manifest.json" "$FIXTURE_DIR/s5cmd-shards.input" \
    "$FIXTURE_DIR/s3-fast-list-hints.input" "$ST/fixture-check/"
  sha256sum "$ST/fixture-check/"*
  ```

  `$FIXTURE_DIR` is the directory of the plan's `fixture_uri`. Keep the copy:
  `decide` reads the staged count from it.

- **Signing cells have a credential.** The runner identity may not be able to
  read the secret's metadata; that is by design. The evidence that it works is
  the last signed attempt that succeeded: cite its attempt id when the launch
  is reviewed.

### 3. Reserve check

```sh
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
  --plan "$PLAN" --offline --propose-dry-run "$ST/dryrun-$GROUP.txt" \
  --json "$ST/reserve-$GROUP.json"
```

The *Spend* section must say `Fits: yes`: spent to date plus each outstanding
job's and each proposed job's `maxRunDuration` and ten minutes, at the Spot
rate, within USD 10, and attempts used plus proposed within 46. On the first
rung this reserved USD 3.076 for twenty jobs against nothing spent. If it does
not fit, nothing is dispatched; that is the owner's call
([below](#what-is-asked-of-the-owner)).

### 4. Submit

```sh
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
  --suite "$SUITE" --plan "$PLAN" --group "$GROUP" "${PROVIDER[@]}"
```

### 5. Monitor

```sh
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" poll --watch --interval 60
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status --group "$GROUP"
```

When every row is terminal, keep the provider's job records: they are the only
place a Spot preemption is recorded, and they give each job's exact interval.

```sh
gcloud batch jobs list --project "$PROJECT" --location "$REGION" \
  --filter "labels.suite=$SUITE" --format json > "$ST/jobs-$GROUP.json"
```

### 6. Classify, and replace what rule 1 allows

Mirror the results locally (the bound `result.json` of each attempt, as
`<attempt_id>.result.json`), then:

```sh
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
  --plan "$PLAN" --group "$GROUP" --evidence-dir "$ST/results/$GROUP" --offline \
  --fixture-manifest "$ST/fixture-check/manifest.json" --batch-jobs "$ST/jobs-$GROUP.json" \
  --json "$ST/decision-$GROUP.json"
```

Read the *Rule 1* table. A cell whose outcome is `replacement-owed` gets its one
identical replacement, and nothing else does:

- before `retry`, accept every `FAILED` attempt that `decide` classes as the
  tool's result, and every replacement that settled `FAILED`
  (`campaign.py accept-failure --attempt ATTEMPT_ID`), because `retry`
  replaces every latest `FAILED` row of the group and rule 1 allows one
  replacement per cell;
- a first attempt that settled `FAILED` (a preemption, a missing result) is
  replaced by `retry`:

  ```sh
  # The reserve first, for the replacement about to go.
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
    --plan "$PLAN" --offline --propose-replacement ATTEMPT_ID
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" retry \
    --group "$GROUP" "${PROVIDER[@]}"
  ```

- a first attempt that settled `SUCCEEDED` but is unresolved (a timeout under
  instrument pressure) is replaced by re-submitting its exact row in a new
  group; `LABEL` is the row's `case` in `plan_cli --path "$PLAN" --json`. The
  dry run must name the same case id as the first attempt, which is what makes
  it the same cell:

  ```sh
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
    --suite "$SUITE" --plan "$PLAN" --case "TOOL:LABEL" --repeat --group "$GROUP-r1" \
    "${PROVIDER[@]}" --dry-run
  ```

Re-run step 5's job export and this step until no cell is `replacement-owed`
or `undetermined`. A cell with no conclusive attempt after its replacement is
`unresolved`: it does not pass, both attempts stay in the data, and nothing
more is spent on it. On the first rung that was ps3 at `prefix_count` 5000: a
Spot preemption, then a timeout graded `PRESSURE_DEGRADED`.

`report.py` exits 1 while a `FAILED` row is neither retried nor accepted. The
first rung left its preempted attempt `FAILED`; that exit is expected then and
says nothing about the tool.

### 7. Report and receipt

```sh
uv run python benchmark/src/benchmark/report.py --state "$ST/campaign.db" --group "$GROUP" \
  > "$ST/results/$GROUP/report.md"
uv run python -m benchmark.receipt --state "$ST/campaign.db" --group "$GROUP" \
  --output "receipts/<name>"
```

The receipt goes into `receipts/` through a reviewed pull request, after the
plan, declarations and fixture audit it cites are on `main`.

### 8. Decide the next rung

Name every size the decision should reach: the next rung first (its entrant set
is computed against it), then any later one the projections should cover. A
size with `@MS` also gets rule 3's projected wall at that worker-page deadline.

```sh
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" decide \
  --plan "$PLAN" --evidence-dir "$ST/results/$GROUP" --offline \
  --fixture-manifest "$ST/fixture-check/manifest.json" --batch-jobs "$ST/jobs-$GROUP.json" \
  --next nara=13540310@86 --next flat=13870000 --next nbm=66400000 \
  --select --json "$ST/decision-$GROUP.json"
```

The sizes above are the 2026-09 release's NARA, flat and NBM fixture counts
(`results/2026-09-scale-diagnostics/fixtures.json`), and 86 ms is NARA's
worker-page deadline ([`docs/instrument.md`](../instrument.md)); a fixture with
no capture-derived deadline gets none, or a stated assumption.

For a later rung, pass every rung's plan in campaign order (`--plan FIRST
--plan SECOND ...`); rule 1 must hold on every rung a configuration entered,
and the draw reads first-rung case ids. The rule-3 rows are report prose
inputs: they carry the attempt id and assumptions they need, and they never
become rows.

### 9. Write the next rung's plan, then commit it before its data

From the decision record's *Entrants* table: each configuration marked `in`
gets a row in the next plan; `confirm-once` means it runs once there; assisted
configurations marked `plan-decision` run only if the plan says they do and
why. Write the plan's header in prose, its `<bucket>.decisions.yaml` beside
it, and the fixture audit if the fixture is new; check it with
`plan_cli --path` and step 2's dry run. It goes through review and lands on
`main` before anything of it is submitted. Then the loop starts again at
step 1.

### 10. Selection

After the last rung, `decide --select` over every rung's plan gives each
category's configuration: five contract fields first, then the documented
default width, then `random.Random(seed).choice` over the sorted first-rung
case ids. A category whose eligibility is not settled is `undetermined`, and
an empty one stays empty.

## What is asked of the owner

`decide` never dispatches, and some things are not the operator's to decide:

- any change to the methodology or its rules, including the ceilings;
- adding a tool to the roster or dropping one;
- the live-S3 stage, which is dispatched one subject at a time and only on the
  owner's word;
- anything past a ceiling: a dispatch the reserve check says does not fit,
  or an overrun found afterwards.

## When tools release new versions

One variable at a time, in this order:

1. **Retarget the tool's entry** through a reviewed pull request: the capsule's
   pin and build ([`tool-onboarding.md`](tool-onboarding.md),
   [`capsule-authoring.md`](capsule-authoring.md),
   [`tool-structure.md`](tool-structure.md)). A new version is a new tool
   slice, so every case of that tool gets a new case id; nothing recorded
   against the old version is rewritten.
2. **Rebuild the toolbox and emit an image set** (step 1).
3. **Run the first rung's rows for that tool as addendum cells**: the same
   plan rows, in their own group (`submit --case TOOL:LABEL --group
   <group>-<tool>-<version>`), through the same loop. Pass `--group` to
   `decide` so that the new version's cells, not the old ones, are read;
   with both in scope a configuration has two cells and `decide` says so.
4. **Later rungs only for configurations that pass rule 1** on the first rung
   at the new version, under the rules above.

## What stays a judgement

The code applies rules to declared inputs; it does not choose the inputs.
Each of these is decided by a person, written down where the next run can
reuse it, and reviewed.

| Judgement | Recorded in |
| --- | --- |
| Which modes and knobs represent a tool fairly, and its documented default width | the tool's entry (`tools/<tool>/README.md`, `data/claims.json`), then the plan's rows, header and `decisions.yaml` categories |
| Which modes accumulate their listing, and which are single continuation chains | the plan header and `decisions.yaml`, citing the tool entry's claims |
| The box class per tool class (the smallest box that fits) | the plan header's cohort paragraph and its rows |
| Whether a second knob setting deserves an arm | the plan's rows, with the reason in its header |
| Which fixture a rung serves, and its staged count and exclusions | the plan's `replay` block, its fixture audit, and `decisions.yaml` |
| Whether to carry assisted modes to the next rung | the next plan's rows and header |
| Reading a pressure grade on a short run (too few samples to grade, or graded under pressure) | the release report's prose, which may not use such a row for timing; rule 1 does not read the grade except for a timeout |
| The Spot rates the reserve uses | [`spot-rates.yaml`](../../benchmark/plans/spot-rates.yaml), dated, or `--spot-rate`, with the rate and its source stated where the decision is reviewed |
