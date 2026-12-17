# Running a screening campaign

The loop of a functional replay screen, rung by rung, for an operator (a person
or an agent), under [`docs/methodology.md`](../methodology.md)'s 2026-12-16
screening, addenda and clarification changes. Commands:
[`running.md`](../../benchmark/docs/running.md).

**Who decides what.** The calculators (`campaign.py rules`) classify attempts
and do rule 2's, rule 3's, the draw's and the reserve's arithmetic. The
operator assembles the rest from their answers by the methodology's rules
(each cell's outcome and replacement, the next rung's entrants, the selection,
the spend ledger) and writes it, with attempt ids, into the next plan's header,
as the NARA header does. **The plan's review is the gate**: nothing of a rung is
dispatched before its plan is reviewed and merged.

## How to follow this page

- It is a procedure, not a program. Follow it top to bottom and keep each
  step's output in the state directory. A sitting is usually one dispatch;
  once a ledger exists it may hold several, each with its own render, reserve
  and checklist (step 3, *Several dispatches in one sitting*). Two sittings
  may share one ledger (step 3, *Two sittings in one ledger*).
- **Stop** at the first command that exits non-zero, and at the first
  checklist line that does not hold. A calculator answer of `undetermined`
  is a stop too: it names the missing input. The one exception is
  `report.py`'s exit 1 in step 7 when the report shows only the bookkeeping
  that step describes; that is reviewed and recorded, and the procedure
  continues. Any other failure of `report.py` is a stop.
- Every block that is a step starts with `set -euo pipefail` and takes what
  it needs from the private playbook's settings file or from a literal the
  operator writes in (`<like-this>`); nothing is carried from an earlier
  block. The settings file's template below is the one block that is not a
  step. The live stage's provider reading (*Before a live-S3 dispatch*) and
  its plan's inspection start with `set -uo pipefail` instead: they are
  read-only, and must print what they found rather than exit before it.
- The ceilings and the rules are enforced by reading the calculators'
  answers, as each step says. The blocks enforce nothing on their own, and
  nothing here makes a skipped step safe.

Account specifics live in the private playbook. Its settings file, which the
blocks source, has this shape; the values are the playbook's, and only
placeholders appear here. It is the one block that is a file, not a step:

```bash
# <playbook-settings.sh>
SUITE="<suite>"                       # fixed for the life of the ledger
PROJECT="<project>"
REGION="<region>"
ZONE="<zone>"
RESULTS_BUCKET="<results bucket>"
REGISTRY="<registry path>"
ANON_SA="<anonymous worker service account>"
AUTH_SA="<authenticated worker service account>"
SECRET_VERSION="<secret version resource>"
NETWORK="<network resource>"
SUBNETWORK="<subnetwork resource>"
PROVIDER=(--project "$PROJECT" --location "$REGION" --zone "$ZONE" --provisioning SPOT
  --results-bucket "$RESULTS_BUCKET" --anonymous-worker-sa "$ANON_SA"
  --authenticated-worker-sa "$AUTH_SA" --secret-resource "$SECRET_VERSION"
  --network "$NETWORK" --subnetwork "$SUBNETWORK")
```

`--image-set` is not in it: every `submit` and `retry` names the set it runs.
The state directory, outside the repository, holds `campaign.db`, one image
set per revision (`images-<revision>.json`, never overwritten), renders,
provider exports, manifests, calculator outputs and receipt drafts. The blocks
call `docker` directly, and `build_image.py` calls it too; on a host where
docker needs the operator's own invocation (a group wrapper, for instance),
each such block runs under it, as the private playbook records.

## Before a rung

Committed and reviewed before any of its data exists: the plan, its
`<bucket>.rules.yaml` ([plan guide](../../benchmark/plans/README.md#a-screens-declarations-sit-beside-its-plan))
and, for a new fixture, its audit. An addendum goes in its own stage directory
beside the rung's plan. A plan without its rules file cannot be classified, so
prove it is there and loads, for every plan about to run:

```bash
set -euo pipefail
uv run python -c 'import sys; from pathlib import Path; from benchmark.rules import load_plan_rules
r = load_plan_rules(Path(sys.argv[1])); print(r.plan.path, r.staged_rows, r.staged_source)' \
  "<plan.yaml>"
```

## 1. Build the toolbox at the submitting revision

From a clean checkout of the revision that will submit: build, push, and
emit the image set for that revision with the pushed digest. A revision is
built once: if its image set already exists, it was built and pushed in an
earlier sitting, so skip this step and reuse that set. To tell:

```bash
set -euo pipefail
ST="<state-directory>"
REV=$(git rev-parse HEAD)
if [ -e "$ST/images-$REV.json" ]; then
  echo "$REV is built: skip step 1 and reuse images-$REV.json"
else
  echo "$REV is not built: run step 1"
fi
```

```bash
set -euo pipefail
REV=$(git rev-parse HEAD)
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$REV" --tag benchmark-toolbox:local
```

```bash
set -euo pipefail
source "<playbook-settings.sh>"
REV=$(git rev-parse HEAD)
docker tag benchmark-toolbox:local "$REGISTRY/benchmark-toolbox:campaign-$REV"
docker push "$REGISTRY/benchmark-toolbox:campaign-$REV"
docker buildx imagetools inspect "$REGISTRY/benchmark-toolbox:campaign-$REV"
```

The last command reads the pushed image back from the registry: its `Digest:`
line, `sha256:` and 64 hexadecimal characters, must equal the digest the push
printed. `<digest>`, here and in the replay-image section below, is the 64
hexadecimal characters alone: the templates supply `sha256:`. The
provider's own describe command for the image
(`<registry describe command> "<registry>/benchmark-toolbox:campaign-<revision>"`)
reads back the same digest. A local `docker inspect` is not a read-back: its
repo digest need not carry the registry path.

```bash
set -euo pipefail
ST="<state-directory>"
REV=$(git rev-parse HEAD)
test ! -e "$ST/images-$REV.json"
uv run python benchmark/src/benchmark/build_image.py \
  --harness-revision "$REV" \
  --image-set "$ST/images-$REV.json" --image-uri "<registry>/benchmark-toolbox@sha256:<digest>"
```

`<digest>` is the one read back above. A group's `retry` must be given
the image set that group was submitted with (`retry` re-renders the frozen
request and refuses any other), so every set is kept under its revision. A set
saved by an earlier sitting under a short revision (`images-<short
revision>.json`) is not found by the full-revision check: when a `retry` needs
one, the set is the file whose `harness_revision` field is the revision the
group ran (`jq -r --arg r "<revision the group ran>" 'select(.harness_revision
== $r) | input_filename' "$ST"/images-*.json`), passed to `retry` under the
name it has, never renamed or copied.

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
   rows' companion digests. For a SeekParquet dataset, keep the manifest for
   the calculators, once per fixture: `<rung>` is the rung the fixture serves,
   and a later stage on the same fixture (an addendum, a control) keeps the
   manifest already saved and only hashes it:

   ```bash
   set -euo pipefail
   ST="<state-directory>"
   M="$ST/manifests/<rung>.json"
   if [ -e "$M" ]; then
     echo "kept from an earlier stage: $M"
   else
     gcloud storage cp "<directory of the plan's fixture_uri>/manifest.json" "$M.part"
     mv "$M.part" "$M"
   fi
   sha256sum "$M"
   ```

   Read: the digest is the plan's `fixture_sha256` (a SeekParquet fixture's
   digest is its manifest's bytes'); a kept manifest that differs is a stop.

   A Java-era parts fixture has no manifest: download its parts and let the
   harness recompute the digest (the command fails unless it is the plan's).
   Its count is the audit's, and the calculators then run without
   `--fixture-manifest`:

   ```bash
   set -euo pipefail
   ST="<state-directory>"
   mkdir -p "$ST/fixtures/<rung>"
   gcloud storage cp "<the plan's fixture_uri>" "$ST/fixtures/<rung>/"
   uv run python -m benchmark.replay_fixture "$ST/fixtures/<rung>" --expect "<fixture_sha256>"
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
     --image-set "$ST/images-<revision>.json" --dry-run > "$ST/dryrun-<group>.txt"
   tail -n 1 "$ST/dryrun-<group>.txt"
   cut -d' ' -f1 "$ST/dryrun-<group>.txt"
   ```

   Read: the last line announces as many attempts as there are admitted rows,
   and no slot; the listed attempt ids are those rows, tool for tool. Every
   request is on Spot and says `"maxRetryCount":0`, and each signing case
   carries `"secretVariables"` (search the render for each). Record, as
   evidence the credential works, each signing tool's latest passing attempt
   that ran signed. An attempt ran signed when its case's request carried
   `"secretVariables"` in its group's render; this lists one group's signed
   passes, writes no file, and is run for each earlier group, newest first,
   until every tool that signs here has one:

   ```bash
   set -euo pipefail
   ST="<state-directory>"
   GROUP="<earlier group>"
   jq -r '.result.attempts[] | select(.class == "pass") | .facts.attempt_id' \
     "$ST/classify-$GROUP.json" \
     | awk 'FILENAME == ARGV[1] { signed[$0] = 1; next }
            { id = $1; sub(/\.s[0-9]+$/, "", id); if (id in signed) print $1 }' \
         <(awk '/"secretVariables"/ { id = $1; sub(/\.s[0-9]+$/, "", id); print id }' \
             "$ST/dryrun-$GROUP.txt" | sort -u) -
   ```

   A group with no classify output (*Stages that are not rungs*) has no
   classes: in its place, the `jq` line becomes `printf '%s\n' "<attempt id>"
   ...`, listing the attempts its stage's record judges passing. Attempts are
   listed oldest first, so the record is, per signing tool, the **last** line
   beginning with the tool's name in the newest group that has one, with that
   group. When no earlier group has one (a first launch, or a tool that has
   not signed before), record that, and ask the owner whether a signed canary
   runs before this dispatch.

## 3. Reserve

First read the ledger and the provider, in this sitting. (Before a campaign's
first launch there is no ledger and no provider export: skip to 3B.)

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
test ! -e "$ST/status-<group>-<stage>.txt"
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status \
  > "$ST/status-<group>-<stage>.txt"
awk '$1 != "slot"' "$ST/status-<group>-<stage>.txt" | wc -l                     # attempts used
awk '$1 != "slot" && $2 != "NOT_CREATED"' "$ST/status-<group>-<stage>.txt" | wc -l  # before adjustment
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
PART="$ST/reading-$STAMP-<group>-<stage>.part"
test ! -e "$PART"
gcloud batch jobs list --project "$PROJECT" --location "$REGION" \
  --filter "labels.suite=$SUITE" --format json > "$PART"
UNSETTLED='.[] | select(.status.state | IN("SUCCEEDED", "FAILED", "CANCELLED") | not)'
if [ "$(jq "[$UNSETTLED] | length" "$PART")" -eq 0 ]; then
  EXPORT="$ST/jobs-$STAMP-<group>-<stage>.json"
else
  EXPORT="$ST/provider-$STAMP-<group>-<stage>.json"
fi
test ! -e "$EXPORT"
mv "$PART" "$EXPORT"
chmod a-w "$EXPORT"
echo "$EXPORT"; jq -r "$UNSETTLED | [.name, .status.state] | @tsv" "$EXPORT"
```

`<stage>` names when it ran, so no reading overwrites another: `before`
ahead of a dispatch, `replace` ahead of replacements, and `settled-1`,
`settled-2`, ... after each settlement of the group, numbered in order (step 5
after the first dispatch is `settled-1`, after a retry `settled-2`).
`<group>` is the group the reading is taken for; a reading that serves
several groups (a sitting's `before` under *Several dispatches in one
sitting*, or the settlement of groups dispatched together) is named for the
first of them, and the launch record lists the groups it covers. The status
file and the provider reading of one run share `<group>-<stage>`.

The provider reading is kept as a `jobs-*.json` export, which every spend and
classify block passes, only when every job in it has settled; one that holds
an unsettled job is kept as `provider-*.json`, which no `--spent-jobs` glob
passes, and the block lists the unsettled jobs. `reserve` prices settled jobs
only, and refuses a job that has no terminal record in any export it is
passed: so when a job is listed, wait until it settles and run this block
again with the next stage (`before-2`, ...), unless it is another sitting's
still at work (*Two sittings in one ledger*).
`status` has no JSON form: each attempt is one line, slots begin with `slot`.
The first count is **attempts used**. **Jobs created** is the second count
less every `ACCEPTED` attempt whose job was never created: `status` shows it
as `ACCEPTED`, and its `rules classify` facts carry a `ledger_state_detail`
beginning `accepted NOT_CREATED`. List them from the classify outputs of
every group (step 6), and from the ledger for each group that has none
(*Stages that are not rungs*):

```bash
set -euo pipefail
ST="<state-directory>"
shopt -s nullglob
OUTPUTS=("$ST"/classify-*.json)
if (( ${#OUTPUTS[@]} == 0 )); then
  echo "no classify output yet: zero accepted never-created attempts, if status shows no ACCEPTED row"
else
  jq -r '.result.attempts[].facts
    | select((.ledger_state_detail // "") | startswith("accepted NOT_CREATED")) | .attempt_id' \
    "${OUTPUTS[@]}"
fi
```

With no classify output yet (a ledger's first use of the calculators), the
answer is zero when `status` shows no `ACCEPTED` row; if it shows one,
classify that row's group first.

Then run **exactly one** of:

- **3A, a campaign with a ledger.** `<attempts used>` is the first count just
  read. Every `jobs-*.json` export is passed. Exports may overlap: `reserve`
  and `classify` key each job by its full name and count it once. A terminal
  record supersedes a non-terminal one of the same job; only two terminal
  records that differ (in state, interval, machine, provisioning or
  preemption) conflict, and that job is refused.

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

Read: `fits` is `true`, both comparisons hold, and (3A) `spent_basis` prices
as many jobs as the jobs created. 3A runs on a reading whose jobs have all
settled. A job that has not settled is never priced from an export; it is
added as `--outstanding MACHINE=MAX_RUN_SECONDS` only by the two procedures
below, each with its own reading: this sitting's earlier dispatches
(*Several dispatches in one sitting*) and another sitting's jobs (*Two
sittings in one ledger*). If `fits` is false, nothing is dispatched; the
owner decides what the ceiling sets aside.

### Several dispatches in one sitting

When one sitting dispatches more than one group (addenda side by side, the
arms of a qualification), step 3's first block runs **once**, with stage
`before`, ahead of the first dispatch, and no export is taken between the
dispatches: a fresh one would hold the earlier dispatches' running jobs, which
`reserve` refuses to price. Each later dispatch renders as in step 2 and
reserves from that `before` reading:

- **Spend**: the same exports; with no new one taken, the block's glob passes
  exactly those.
- **Attempts used**: the `before` reading's count plus every attempt
  dispatched since in this sitting, each dispatch's being the count its
  render's last line announced. `--outstanding` adds money only, not
  attempts, so this sum is the operator's, made by hand.
- **Outstanding**: one `--outstanding MACHINE=SECONDS` for each job
  dispatched since in this sitting, its machine type and its
  `maxRunDuration` in seconds, read from its group's render; `reserve` prices
  each at the machine's rate for those seconds plus the allowance, as it
  prices a proposed job. This lists them, one earlier group at a time:

  ```bash
  set -euo pipefail
  ST="<state-directory>"
  GROUP="<group dispatched earlier in this sitting>"
  tail -n 1 "$ST/dryrun-$GROUP.txt"
  grep '"maxRunDuration"' "$ST/dryrun-$GROUP.txt" | cut -d' ' -f3- | jq -r \
    '"\(.allocationPolicy.instances[0].policy.machineType)=\(.taskGroups[0].taskSpec.maxRunDuration | rtrimstr("s"))"'
  ```

The `before` reading holds only while every earlier job of the sitting is
within its reservation: a job may run past it (Batch's own margin), and one
that settles past it costs more than was reserved. So before each later
dispatch, read each earlier group's attempts with their seconds from submit
to settlement, or to now while unsettled (the ledger's `recorded_at` and
`settled_at`; `status` prints no times), and the shortest reservation its
reserve output made:

```bash
set -euo pipefail
ST="<state-directory>"
GROUP="<group dispatched earlier in this sitting>"
uv run python -c 'import math, sys; from datetime import datetime, timezone
from benchmark.ledger import attempt_rows, ledger
now = datetime.now(timezone.utc)
with ledger(sys.argv[1], readonly=True) as con:
    for r in attempt_rows(con, group_id=sys.argv[2]):
        end = datetime.fromisoformat(r["settled_at"]) if r["settled_at"] else now
        print(r["attempt_id"], r["state"], math.ceil((end - datetime.fromisoformat(r["recorded_at"])).total_seconds()))' \
  "$ST/campaign.db" "$GROUP"
jq '[.result.reserve[] | select(.kind == "proposed") | .reserved_s] | min' "$ST/reserve-$GROUP.json"
```

If any attempt's seconds exceed that reservation, **stop** the frozen
reading: wait (step 5) until every earlier dispatch of the sitting has
settled, take step 3's first block again with the next stage (`before-2`,
...), and reserve as 3A, with nothing outstanding. Otherwise, in place of 3A:

```bash
set -euo pipefail
ST="<state-directory>"
SPENT=(); for f in "$ST"/jobs-*.json; do SPENT+=(--spent-jobs "$f"); done
OUTSTANDING=(--outstanding "<machine>=<seconds>" --outstanding "<machine>=<seconds>")
uv run python benchmark/src/benchmark/campaign.py rules reserve \
  --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml \
  --render "$ST/dryrun-<group>.txt" "${SPENT[@]}" "${OUTSTANDING[@]}" \
  --attempts-used "<attempts used at before + attempts dispatched since>" \
  > "$ST/reserve-<group>.json"
jq '.result | {fits, comparison_usd, comparison_attempts, spent_basis,
  outstanding: [.reserve[] | select(.kind == "outstanding")] | length}' "$ST/reserve-<group>.json"
```

Read as for 3A, against the `before` reading's jobs created, and
`outstanding` is the number of jobs dispatched since in this sitting. This
needs a ledger: a campaign's first launch (3B) is one dispatch. After
the last dispatch, step 5's settled reading is the sitting's next fresh one.

### Two sittings in one ledger

Two sittings may work in one ledger at once (a live stage beside a replay
stage, for one). `submit` allocates each attempt's ordinal under the ledger's
write lock, so their submits do not collide, and a group name the ledger
already holds is refused. The rest is the operators':

- **Each sitting acts on its own groups only.** It never cancels, retries,
  re-submits, accepts a failure of, or prunes another sitting's attempts.
- **`poll` has no group scope.** It writes the provider's state through for
  every unsettled row of the ledger, whatever its group, and in the same
  pass resolves the slots a settled attempt's group owes, which can submit
  their jobs; `poll --watch` keeps doing so, for rows submitted after it
  started too, until every row has settled. So with two sittings, step 5 is
  one pass at a time (`poll` without `--watch`), each only after this check
  lists no group but the sitting's own:

  ```bash
  set -euo pipefail
  ST="<state-directory>"
  uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status \
    | awk '$1 != "slot" && $2 !~ /^(SUCCEEDED|FAILED|NOT_CREATED|CANCELLED|ACCEPTED)$/ { print $4, $1, $2 }'
  ```

  While another sitting's row is listed, read this sitting's jobs from the
  provider (the describe block in *Before a live-S3 dispatch*); its rows are
  written when the other sitting polls, or by its own pass once the check
  lists only its own. Steps 6 and 7 start only from a ledger that shows the
  group settled.
- **Dispatches take turns.** A reserve counts the other sitting's jobs only
  as of its own reading, so the two never both stand between a reading and
  its submit, an access check (which has no ledger row) included.
  Immediately before a submit, run `status` again: its attempt count must
  still be the reading's attempts used (plus this sitting's own dispatches
  since); if it is larger, take the reading again.
- **The reading and the reserve.** `status` covers the whole ledger, so
  attempts used counts both sittings' attempts, as the ceiling does. While
  the other sitting has a job unsettled, step 3's first block keeps the
  provider reading as `provider-*.json` and lists the job, and 3A cannot run.
  In its place, spend is priced from the `jobs-*.json` exports, all settled,
  and every job of that reading with no terminal record in any of them,
  settled or not, either sitting's, is outstanding at its machine type and
  `maxRunDuration`, read from the reading. This lists them, with each one's
  seconds from creation to its terminal transition, or to now while
  unsettled:

  ```bash
  set -euo pipefail
  ST="<state-directory>"
  READING="$ST/provider-<stamp>-<group>-<stage>.json"
  shopt -s nullglob
  EXPORTS=("$ST"/jobs-*.json)
  jq -n -r --slurpfile r "$READING" '
    def t: sub("\\.[0-9]+Z$"; "Z") | fromdateiso8601;
    def settled: IN("SUCCEEDED", "FAILED", "CANCELLED");
    ([inputs[] | select(.status.state | settled) | .name] | unique) as $priced
    | $r[0][] | select(.name | IN($priced[]) | not)
    | .status.state as $s
    | ([.status.statusEvents[]? | select((.description // "") | contains("to " + $s)) | .eventTime] | last) as $end
    | [.allocationPolicy.instances[0].policy.machineType + "="
         + (.taskGroups[0].taskSpec.maxRunDuration | rtrimstr("s")),
       (.name | split("/") | last), $s,
       ((if ($s | settled) and $end then ($end | t) else now end) - (.createTime | t) | ceil)]
    | @tsv' "${EXPORTS[@]}" < /dev/null
  ```

  A settled job priced at its reservation is counted on the safe side only
  while it ran within that reservation: if any line's seconds exceed its
  `maxRunDuration` plus the terms' `provisioning_allowance_s`, **stop**: wait
  until the other sitting's jobs have settled, take step 3's first block
  again with the next stage, and reserve as 3A. Otherwise reserve with
  *Several dispatches in one sitting*'s last block, one `--outstanding` per
  line's first column and this reading's attempts used. Read as for 3A,
  except that `spent_basis` and `outstanding` together count the jobs created
  plus the access-check jobs created (*Before a live-S3 dispatch*). A reading
  taken after this sitting's own earlier dispatch lists those jobs too, so
  with two sittings this takes the place of *Several dispatches in one
  sitting*'s frozen `before` reading.

## 4. Submit

Before this block, check that:

- the render is from step 2 of this sitting and lists exactly the reviewed
  cells: the count announced and the case ids;
- for 3A: the attempts used came from the `status` run in step 3 of this
  sitting, every provider export is present, and the jobs priced equal the
  jobs created; for a later dispatch of the sitting, all of that holds of
  the `before` reading, no earlier job of the sitting has outlasted its
  reservation, the attempts dispatched since are added to its attempts used,
  and each of their jobs is outstanding; with two sittings in the ledger,
  the reserve's inputs are as *Two sittings in one ledger* lists them, and
  `status` run just now counts no attempt the reading did not; for 3B: there
  is no ledger, and the reserve states zero
  attempts used and zero spend (`--attempts-used 0`, `--spent-usd 0`);
- `reserve` ran on this render with those inputs and says `fits: true`, with
  both comparisons within their ceilings.

The selectors are copied unchanged from step 2:

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
CASES=(--case "<tool>:<LABEL>" --case "<tool>:<LABEL>")
test "${#CASES[@]}" -gt 0 || { echo "no admitted row: nothing to dispatch" >&2; exit 1; }
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
  --suite "$SUITE" --plan "<plan.yaml>" --group "<group>" "${CASES[@]}" "${PROVIDER[@]}" \
  --image-set "$ST/images-<revision>.json"
```

## 5. Monitor

```bash
set -euo pipefail
ST="<state-directory>"
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" poll --watch --interval 600
```

A rung whose cells run for tens of minutes is polled every ten minutes or less
often. `poll` covers every unsettled row of the ledger, not one group: with
another sitting at work in the same ledger, follow *Two sittings in one
ledger* instead of this block. When every row is settled, run step 3's first
block again with the next `settled-<n>` stage, for a new, read-only reading:
the only record of a Spot preemption, and spend's basis. It is a
`jobs-*.json` export only when no job of the suite is still unsettled
(another sitting's, for one); otherwise it is kept as `provider-*.json`, which
records this group's settlement for step 6, and spend is read from a later
reading.

## 6. Classify, then assemble each cell's outcome

```bash
set -euo pipefail
ST="<state-directory>"
shopt -s nullglob
BATCH=(); for f in "$ST"/jobs-*.json "$ST"/provider-*.json; do BATCH+=(--batch-jobs "$f"); done
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" rules classify \
  --plan "<plan.yaml>" --group "<group>" "${BATCH[@]}" \
  --fixture-manifest "$ST/manifests/<rung>.json" > "$ST/classify-<group>.json"
jq -r '.result.attempts[] | [.facts.attempt_id, .class, .kind, .detail] | @tsv' \
  "$ST/classify-<group>.json"
```

`classify`, unlike `reserve`, is given the `provider-*.json` readings too: it
looks up only its group's jobs, and a terminal record of a job supersedes a
running one. For a parts fixture, drop `--fixture-manifest`: the count is the
rules file's audited one. `classify` reads each `result.json` from its recorded prefix, so an absent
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
     "${PROVIDER[@]}" --image-set "$ST/images-<revision the group ran>.json" \
     --dry-run > "$ST/dryrun-<group>-r1.txt"
   cut -d' ' -f1 "$ST/dryrun-<group>-r1.txt"
   ```

   Read: each rendered case id is its first attempt's (`<case id>.s1`, the
   ordinal aside), and each rendered request matches its first attempt's
   frozen request (`receipt.json` or the ledger's `request_json`) apart from
   the job name, destination and attempt id, and the group id, which must be
   exactly the new group, `<group>-r1`.

3. Reserve the whole proposal: one `--propose MACHINE=MAX_RUN_SECONDS` per
   retried attempt (its first attempt's frozen machine type and
   `maxRunDuration`), the re-submissions' render when there is one, and an
   `--outstanding` for any job still running. First run step 3's first block
   again, in this sitting, with stage `replace`, for the attempts used, the
   jobs created and a fresh export:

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
   re-submissions' render) and every outstanding job; its attempts used came
   from step 3's `status` run in this sitting; every provider export,
   including this sitting's, is present, and the jobs it priced equal the
   jobs created; and it says `fits: true` with both comparisons within their
   ceilings.

   ```bash
   set -euo pipefail
   ST="<state-directory>"; source "<playbook-settings.sh>"
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" retry \
     --group "<group>" "${PROVIDER[@]}" --image-set "$ST/images-<revision the group ran>.json" \
     | tee "$ST/retry-<group>.txt"
   ```

   `retry` exits 0 even when it refuses a case, so read its output. Each
   swept attempt must appear exactly once as `campaign: <attempt> -> <new
   attempt>`. A line `campaign: <attempt> not retried: <reason>`, or a swept
   attempt with no line, is a stop: the dispatch is partial. Record which new
   attempts went out, monitor and classify them, and account for the refused
   ones before anything else is dispatched.

5. **Re-submit.** Before this block, the same checklist as item 4, and the
   selectors are item 2's, copied unchanged:

   ```bash
   set -euo pipefail
   ST="<state-directory>"; source "<playbook-settings.sh>"
   REPLACE=(--case "<tool>:<LABEL>")
   test "${#REPLACE[@]}" -gt 0 || { echo "no re-submission listed" >&2; exit 1; }
   uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" submit \
     --suite "$SUITE" --plan "<plan.yaml>" --group "<group>-r1" "${REPLACE[@]}" --repeat \
     "${PROVIDER[@]}" --image-set "$ST/images-<revision the group ran>.json"
   ```

Then monitor, export and classify as in steps 5 and 6. A retry stays in the
original group and a re-submission lives in `<group>-r1`, so classification,
the report and the receipt (step 7) cover the original group always, and
`<group>-r1` as well when a re-submission was dispatched, each run once per
group; a cell's outcome is assembled from its attempts in both.

## 7. Report and receipt

For each group:

```bash
set -euo pipefail
ST="<state-directory>"
uv run python -m benchmark.receipt --state "$ST/campaign.db" --group "<group>" \
  --output "$ST/receipt-<group>"
```

```bash
set -euo pipefail
ST="<state-directory>"
uv run python benchmark/src/benchmark/report.py --state "$ST/campaign.db" --group "<group>" \
  > "$ST/report-<group>.md"
```

`report.py` exits 1 unless every row is terminal and `SUCCEEDED`, `CANCELLED`
or `ACCEPTED`, and every `SUCCEEDED` row has bound evidence, a clean worker and
a subject that exited 0 with a row count. A row that fails that test keeps
the exit for good, and for a screen that is often bookkeeping rather than a
finding still to be made: step 6 has already classed the attempt. Exit 1 is
expected **only** when the report was written in full and, for **every** row
it objects to, step 6's classify in this sitting returned a settled rule-1
class for that attempt (`tool-result`, `unresolved-infrastructure` or
`inconclusive`, never `undetermined`) and any replacement that class is owed
is accounted for: dispatched and classified, or recorded with the reason it
was not dispatched.
Review it, record each objected row with its class in the launch record, and
continue. The report's `fixture_rows` column reads `unavailable` for a
Java-era parts fixture; there, `classify`'s `expected_count` against each row
count is the count check. Any other exit, a missing or partial report, or a row whose
objection classify does not explain, is a stop.

The receipt is exported privately, never straight into the repository.
Review it there; then, as the committed FourCast receipt documents, replace the
study estate's identifiers in each frozen provider request
(`attempts[].request`) with placeholders, change nothing else, and record both
digests, as generated (kept privately) and as committed. Only then does it go
into `receipts/` through a reviewed pull request, after the plans, rules files
and audits it cites are on `main`, with its grading extract. The extractor reads
a local copy of every bound `result.json`, so mirror them first (the attempts
classify found bound), then extract:

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
mkdir -p "$ST/results/<group>"
jq -r '.result.attempts[] | select(.facts.evidence == "RESULT_BOUND") | .facts.attempt_id' \
  "$ST/classify-<group>.json" > "$ST/results/<group>/bound.txt"
while read -r id; do
  gcloud storage cp "gs://$RESULTS_BUCKET/$SUITE/<target bucket>/$id/result.json" \
    "$ST/results/<group>/$id.result.json"
done < "$ST/results/<group>/bound.txt"
```

```bash
set -euo pipefail
ST="<state-directory>"
uv run python receipts/fourcast-go-screen-20261216/grading_extract.py --state "$ST/campaign.db" \
  --group "<group>" --results "$ST/results/<group>" --output "$ST/receipt-<group>/grading.json"
```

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
  --plan "<plan.yaml the attempt is a case of>" --attempt "<attempt id>" \
  --fixture-manifest "$ST/manifests/<first rung>.json" --target "<rung>=<count>@<deadline ms>"
```

In both calculators, `--plan` is the plan the attempt is a case of: the
rung's plan, or, for a cell that entered through an addendum, the addendum's
plan in its own stage directory. The fixture is the rung's either way.

From these answers the operator assembles which configurations enter the
next rung (passed rule 1 on every rung entered; not stopped by rule 2, rule 3
or the spend ceiling), which assisted modes it carries and which rows wait on
an addendum, and records each, with attempt ids and arithmetic, in the next
plan's header, reviewed and merged before any of it is submitted. For any rung
after 2026-12-17, rule 2 stops nothing: `project-memory`'s
`no-further-spend` band is a flag for sizing the next cell, not a reason to
leave a configuration out ([`methodology.md`](../methodology.md), "Limits of
the screen's rules, recorded — 2026-12-17").

A row whose plan header declares it a diagnostic of one rung only (DataChain's
`range_listing` "off" rows on FourCast, for one) does not enter the next rung,
whatever its class: the header is the authority, no calculator reads that
declaration, and none is run for it. The next plan's header records the
exclusion and cites the header that declared it, as the NARA DataChain
addendum's does.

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

### Reading the spend

`reserve` is also how the campaign's spend to date is read, once a wave has
settled. It prices settled jobs only, from the exports passed, and refuses a
job with no terminal record, so take a fresh export first (step 3's first
block, with the next `settled-<n>` stage); one kept as `provider-*.json` is
not yet a spend reading. It needs a proposal, so give it a
zero-second one and read only `spent_usd` and `spent_basis` (the probe's own
reserve, its allowance, is not spend); `spent_basis` must price as many jobs
as the jobs created that reading counted. `<attempts used>` is from the same
reading:

```bash
set -euo pipefail
ST="<state-directory>"
SPENT=(); for f in "$ST"/jobs-*.json; do SPENT+=(--spent-jobs "$f"); done
uv run python benchmark/src/benchmark/campaign.py rules reserve \
  --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml \
  --propose "<machine type>=0" "${SPENT[@]}" --attempts-used "<attempts used>" \
  > "$ST/spend-<label>.json"
jq '.result | {spent_usd, spent_basis}' "$ST/spend-<label>.json"
```

## Stages that are not rungs

An instrument qualification (`<fixture stage>/instrument-qualification-<first
12 of the commit>/`), a post-selection diagnostic and the screen controls
(`<fixture stage>/screen-controls-20261217/`) run on this page's steps, but
they are not screen rungs. Their plans have no rules file, so the check
before a rung, `rules classify` (step 6) and step 8 do not apply to them.
Unchanged: build (step 1), preflight and render (step 2, with the
preconditions the plan header states), reserve (step 3, under the same terms
and ceilings, with *Several dispatches in one sitting* for arms dispatched
together), submit (step 4), monitor and the settled export (step 5), report
and receipt (step 7), and the spend reading.

The operator judges the attempts against the paragraph that governs the stage
in [`methodology.md`](../methodology.md), with the plan header's
declarations, and reports them without classifying: "Instrument qualification
by configuration — 2026-12-17" (and the rule it amends, "Instrument builds from
Swath `main` — 2026-12-16") for a qualification, pair by pair and arm by arm;
"Post-selection diagnostics — 2026-12-17" for a diagnostic, attempt by
attempt; "Screen controls and revisits — 2026-12-17" for a control or revisit,
each against its original attempt with the readings its plan header fixes,
replaced as a diagnostic is. (A live-S3 stage replaces nothing: see *Before a
live-S3 dispatch* below.) Only the replacements the paragraph allows are
dispatched, with step
6's mechanics: a qualification gives a confirmed Spot preemption or an
instrument refusal one identical replacement; a diagnostic gives a
provider-confirmed Spot preemption one, and reports an instrument refusal for
a reviewed decision instead. The judgement, with attempt ids, goes in the
record page beside the stage's receipt. `report.py`'s exit 1 is read as in
step 7, with that judgement in place of classify's class.

Steps 2, 3 and 7 read classify outputs, which these groups do not have. Step
2's signed passes come from the stage's record, as step 2 says. Step
3's jobs-created adjustment takes, for each such group, its accepted
never-created attempts from the ledger, where `accept-failure` records them
(state `ACCEPTED`, detail `accepted NOT_CREATED`), read-only:

```bash
set -euo pipefail
ST="<state-directory>"
uv run python -c 'import sys; from benchmark.ledger import attempt_rows, ledger
with ledger(sys.argv[1], readonly=True) as con:
    for r in attempt_rows(con, group_id=sys.argv[2]):
        if r["state"] == "ACCEPTED" and str(r["state_detail"] or "").startswith("accepted NOT_CREATED"):
            print(r["attempt_id"])' "$ST/campaign.db" "<group>"
```

Step 7's mirror takes the attempts from the group's report (step 7's
`report-<group>.md`): every attempt whose `evidence_state` is `RESULT_BOUND`,
whatever its provider state, its id rebuilt from the row's `case_id` and
`attempt`:

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
mkdir -p "$ST/results/<group>"
awk -F' *[|] *' '
  /^[|]/ && /[|] case_id [|]/ { delete col; for (i = 2; i < NF; i++) col[$i] = i; next }
  /^[|] *---/ { next }
  /^[|]/ && ("evidence_state" in col) {
    print $(col["case_id"]) ".s" $(col["attempt"]), $(col["state"]), $(col["evidence_state"]) }
  !/^[|]/ { delete col }' "$ST/report-<group>.md" > "$ST/results/<group>/evidence.txt"
awk '$3 == "RESULT_BOUND" { print $1 }' "$ST/results/<group>/evidence.txt" > "$ST/results/<group>/bound.txt"
echo "not bound:"; awk '$3 != "RESULT_BOUND"' "$ST/results/<group>/evidence.txt"
while read -r id; do
  gcloud storage cp "gs://$RESULTS_BUCKET/$SUITE/<target bucket>/$id/result.json" \
    "$ST/results/<group>/$id.result.json"
done < "$ST/results/<group>/bound.txt"
```

Read: `evidence.txt` has one line per attempt of the group (`status --group
"<group>"`). Each attempt listed as not bound is recorded with the judgement
and its evidence state; a failed copy of a bound result is a stop. Then
extract as in step 7.

Nor does anything read these groups' preemptions for the operator. A
confirmed Spot preemption, the one replacement a diagnostic or control
allows, is read from the provider readings (steps 3 and 5) as `classify`
reads it: the job settled, and its status event for the transition to that
state names `Spot VM preemption` or `exit code 50001`. For one group:

```bash
set -euo pipefail
ST="<state-directory>"
shopt -s nullglob
READINGS=("$ST"/jobs-*.json "$ST"/provider-*.json)
STATUS=$(uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" \
  status --group "<group>")
mapfile -t JOBS < <(awk '$1 != "slot" { print $5 }' <<< "$STATUS")
printf '%s\n' "${JOBS[@]}"
jq -r '.[] | (.name | split("/") | last) as $job | select($job | IN($ARGS.positional[]))
  | .status.state as $s | select($s | IN("SUCCEEDED", "FAILED", "CANCELLED"))
  | [$job, $s, (if any(.status.statusEvents[]?; ((.description // "") | contains("to " + $s))
      and ((.description // "") | test("Spot VM preemption|exit code 50001")))
      then "preempted" else "not-preempted" end)]
  | @tsv' "${READINGS[@]}" --args "${JOBS[@]}" | sort -u
```

Read: after the group's job names, one line per job, and `preempted` is a
provider-confirmed preemption. A job with no line has no settled record in
any reading yet (an attempt never created has no job at all): take a settled
reading first. A job with two lines has readings that disagree, which
`classify` calls a conflict: a stop. The judgement cites the reading.

## Before a live-S3 dispatch: the effective-access check

A live plan whose cells sign is dispatched only after the effective-access
check has passed its gate for the plan's bucket, prefix and role
([`running.md`](../../benchmark/docs/running.md#the-effective-access-check)):
the whole check if a cell of the plan sends `HeadObject`, the two listing
checks if none does (the plan header says which).
Render it and read the request (one runnable, the one secret variable, the
authenticated worker, Spot):

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
OUT=$(mktemp "$ST/access-check-render.XXXXXX")
uv run python -m benchmark.live_access_check submit --plan "<live plan.yaml>" \
  --suite "$SUITE" --image-set "$ST/images-<revision>.json" "${PROVIDER[@]}" \
  --dry-run > "$OUT"
J=$(awk '$1 == "job" { print $2; exit }' "$OUT")
test -n "$J"
test ! -e "$ST/access-check-render-$J.txt"
mv "$OUT" "$ST/access-check-render-$J.txt"
echo "$ST/access-check-render-$J.txt"
```

Each output is kept under the job name it prints first
(`<suite>-access-<YYYYMMDD-HHMMSS>`, the UTC time of the render), so a second
check never overwrites the first's files. The name is minted afresh at each
run: the submitted job's differs from its render's, and the submit's file
carries the submitted job's.

Then reserve it, before it is submitted. The job carries the campaign's suite label,
so it is in every provider export the reserve prices, but it has no ledger
attempt: it runs on `n4-highcpu-4` with a 900 s `maxRunDuration`
(`benchmark/src/benchmark/live_access_check.py`), so step 3's reading is
taken as usual and the reserve is run with `--propose n4-highcpu-4=900` in
place of `--render` (the reserve adds the allowance, and counts the job as one
proposed attempt, which only makes the comparison stricter). In every later
spend reading, `spent_basis` prices the ledger's jobs created plus the
access-check jobs created: list them with
`jq -r '.[] | select(.labels.role == "live-access-check") | .name' "$ST"/jobs-*.json | sort -u`,
and read step 3's agreement check with that difference. Their cost is spend;
they are not attempts.

With a reserve that fits, submit it, in a block of its own:

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
OUT=$(mktemp "$ST/access-check-submit.XXXXXX")
echo "output: $OUT"
uv run python -m benchmark.live_access_check submit --plan "<live plan.yaml>" \
  --suite "$SUITE" --image-set "$ST/images-<revision>.json" "${PROVIDER[@]}" \
  | tee "$OUT"
J=$(awk '$1 == "job" { print $2; exit }' "$OUT")
test -n "$J"
test ! -e "$ST/access-check-submit-$J.txt"
mv "$OUT" "$ST/access-check-submit-$J.txt"
```

If this block stops after the submit, its output, the job's name on its first
line, stays in the file it named first.

The job has no ledger row and no `result.json`, so `poll` cannot settle it.
It has settled when the provider shows it terminal and its record object
exists:

```bash
set -euo pipefail
source "<playbook-settings.sh>"
gcloud batch jobs describe "<job>" --project "$PROJECT" --location "$REGION" \
  --format 'value(status.state)'
gcloud storage ls "gs://$RESULTS_BUCKET/$SUITE/access-checks/<job>/access-check-record.json"
```

The same provider confirmation (terminal, or not found once deleted) is what
settles a live attempt that was cancelled: `campaign.py cancel` records
`CANCELLED` at once while deletion runs on, so nothing further is dispatched
against the bucket until `describe` shows the job gone or terminal.

The toolbox in that image set must carry this revision's
`live_access_check.py`; the job refuses otherwise. When the job has settled,
copy its record from the path the submit printed into
`receipts/<bucket>-access-check-<YYYYMMDD>/`, unchanged, with a README, and
commit it whatever it says. `<YYYYMMDD>` is the date in the job's name; a
later check of the same bucket on that date takes
`<bucket>-access-check-<YYYYMMDD>-<HHMMSS>/`, the time in its job's name, and
the first keeps its name. The gate below reads the latest committed record,
so the commit is made before the first cell is submitted (a local commit is
enough for the gate). Read it from the commit:

```bash
set -euo pipefail
R="receipts/<record directory>/access-check-record.json"
C=$(git log -1 --format=%H -- "$R")
test -n "$C"
git diff --quiet HEAD -- "$R"
echo "committed in $C"
jq '{outcome, plan_sha256, bucket, prefix, region, auth_role, finished_at,
     checks: (.checks // {} | map_values(.outcome)),
     requests: [.requests[]? | {check, status, error_code}]}' "$R"
sha256sum "<live plan.yaml>"
```

The block stops unless the record is committed and unchanged since. Of
several committed records for the plan, the latest is the one with the
latest `finished_at`.

Before the first live submission, and on every refreshed check, check that:

- no request in the record was answered 503 or has an `error_code` of
  `SlowDown`, the `HeadObject` requests included; one that was ends the stage
  before any cell;

- the latest committed record for this plan passes the plan's gate: `outcome`
  reads `pass` if any cell sends `HeadObject`; if none does,
  `checks.unsigned_listing` and `checks.signed_listing` both read `pass`,
  whatever `outcome` and the `HeadObject` verdicts read, and those verdicts go
  into the disclosures of the plan's rows (a refused or withheld record has no
  `checks` and passes neither gate);
- its `plan_sha256`, `bucket`, `prefix`, `region` and `auth_role` equal the
  plan's (`plan_sha256` is the SHA-256 of the plan file's bytes);
- its `finished_at` is fresh. Freshness: the record finished less than 24
  hours before every live submission of the stage, and is checked again
  before each one; if it has expired, stop and run the check again. The 24 hours bound submission times, not when a
  job runs or when Batch resolves its credential;
- the check and the live cells take the secret version from the same entry of
  the private settings (`PROVIDER` carries it for both). The entry may name
  `latest`: the submitting identity cannot read the secret's metadata, by
  design, so a numbered version cannot be resolved for it. Which version each
  launch received is then not recorded, and every signed row of the plan
  discloses that (`unpinned-credential-version`).

If any line does not hold, stop. A failed check is a setup problem for the
owner, not a result about a tool.

Submit every cell of a live stage with `--retain-products`, so that its
listing product is kept beside `result.json`. The stage's record claims
observed completion and count agreement with the bracket only; a key-level
comparison of the retained products is not part of it.

The live stage has no replacements. After the access check, the stage
continues only if its job settled and was not preempted, its record matches
the plan, its two listing verdicts pass, and no request in it was answered 503
or `SlowDown`; its job's exit code is not read (it exits 1 whenever a check the
gate does not require fails). After each tool cell, it continues only if the
job settled and was not preempted; the attempt is `RESULT_BOUND` with subject
and worker exit 0, a row count and the product retained; and no `SlowDown` or
503 appears in any artifact that survives (the plan's inspection reads each
one on its own, and an absent or unreadable artifact is never read as "no
throttling"). Anything else, and any doubt in a reading, ends the stage:
nothing further is dispatched (no replacement, no next subject, no closing
reference), and the bracket is unresolved. A subject's own completion or
failure is still recorded as what it is.

Settlement and preemption are read from the provider for the access check's
job and for every cell's job, independently of any evidence that survived, and
the reading is recorded:

```bash
set -uo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
J="<job>"; O="$ST/describe-$J"
if gcloud batch jobs describe "$J" --project "$PROJECT" --location "$REGION" --format json > "$O.json" 2> "$O.err"; then
  jq -r '.status.state' "$O.json"
  jq -r '.status.statusEvents[]? | [.eventTime, .type, .description] | @tsv' "$O.json"
elif grep -q -i 'not.found' "$O.err"; then
  echo "job not found: deleted"
else
  echo "describe failed:"; cat "$O.err"
fi
```

Read: `SUCCEEDED`, `FAILED` or `CANCELLED` is settled; any other state is not
yet, so wait and read again. A status event whose description names a
preemption (`Spot VM preemption` or `exit code 50001`, what `rules classify`
matches) is a confirmed preemption, and it ends the stage even when a complete
bound result survived. A job not found was deleted after a cancellation; its
events cannot be read, and it ends the stage. A describe that keeps failing is
doubt, and ends the stage.

The stage may run again only as a whole, from the access check, in a later
sitting, in fresh groups, with `--repeat` on every cell (the ledger refuses a
case that already has a successful attempt without it). Every sitting's rows
are kept. A dry run reads no ledger and renders each case at the ordinal a
first launch would give it, so a repeat's render shows `.s1` while its submit
takes the case's next ordinal in the ledger (`.s2`, ...), and the job name and
result prefix differ from the render's in that ordinal alone.

## What is asked of the owner

- Any change to the methodology or its rules; exceeding a ceiling needs a
  dated rule change first, and the terms file follows it.
- Adding a tool to the roster or dropping one, and every change under
  `tools/` (below).
- Which configurations the spend ceiling sets aside.
- The live-S3 stage: one subject at a time, each settled before the next is
  dispatched, stopping on any `SlowDown`, an unexplained count mismatch, drift
  or a budget breach.

## Building a replay image from a Swath commit

When the instrument is to be a `swath-replay` built from an unreleased Swath
commit ([`instrument.md`](../instrument.md#a-go-server-built-from-swath-main)),
build it once, from a fresh clone of the public repository detached at the
commit, with Swath's own `Dockerfile` (the command is the harness's
`SWATH_REPLAY_BUILD_COMMAND` in `benchmark/src/benchmark/replay.py`), and keep
the build record in the state directory:

```bash
set -euo pipefail
ST="<state-directory>"; source "<playbook-settings.sh>"
COMMIT="<full 40-character Swath commit>"
RECORD="$ST/instrument-${COMMIT:0:12}"
mkdir "$RECORD"
WORK=$(mktemp -d)
git clone --quiet https://github.com/varveio/swath "$WORK/swath"
git -C "$WORK/swath" checkout --quiet --detach "$COMMIT"
HEAD=$(git -C "$WORK/swath" rev-parse HEAD)
test "$HEAD" = "$COMMIT"
STATUS=$(git -C "$WORK/swath" status --porcelain)
test -z "$STATUS"
REF="$REGISTRY/swath-replay:main-${COMMIT:0:12}"
cd "$WORK/swath"
date -u +%Y-%m-%dT%H:%M:%SZ > "$RECORD/build-started.txt"
docker buildx build --platform linux/amd64 --target swath-replay \
  --build-arg SWATH_REVISION="$COMMIT" --tag "$REF" --push . 2>&1 | tee "$RECORD/build.log"
date -u +%Y-%m-%dT%H:%M:%SZ > "$RECORD/build-finished.txt"
docker buildx imagetools inspect "$REF" | tee "$RECORD/imagetools-inspect.txt"
docker buildx version | tee "$RECORD/buildx-version.txt"
```

`mkdir` fails if the commit already has a record: a rebuild of the same
commit is a new image, qualified anew, and never overwrites the first build's
record. The `Digest:` line is the image's
digest, read back from the registry (the image index's, with the `linux/amd64`
manifest listed under it); the provider's describe command for the image
reads back the same. The record stays private with the rest of the state;
the build table's row is made from it. Check what was pushed before listing
it:

```bash
set -euo pipefail
IMAGE="<registry>/swath-replay@sha256:<digest>"
docker run --rm "$IMAGE" --version
docker run --rm "$IMAGE" serve --help 2>&1 | grep -E -- '-head-object|-list-index-max-changes-per-page'
```

`--version` prints `devel` and the commit; the `grep` lists each option the
entry will claim. Then, in one reviewed change: add the entry to
`APPROVED_GO_REPLAY_IMAGES` in `benchmark/src/benchmark/replay.py`,
`"sha256:<digest>": built_from_swath("<registry>/swath-replay:main-<first 12>", "<full commit>")`,
and its row to the build table in [`instrument.md`](../instrument.md#a-go-server-built-from-swath-main)
(digest, commit, options, the build time and the `docker buildx version`
from the record). A new entry is unqualified (`qualified` defaults to false): plan
loading refuses it in any plan outside its own stage,
`benchmark/plans/campaigns/<fixture stage>/instrument-qualification-<first 12 of
the commit>/`, and only a submit from that stage may render it. When an arm of
the qualification in [`methodology.md`](../methodology.md) qualifies, its
receipt lands in the same change as `qualified=True` on the entry, with
`qualified_options` naming the newer options the qualified configuration sets
(none for an image-only arm), and the updated expectation in the entry's
drift-guard test (`test_replay.py`), which lets other plans name the image; the
record names the configuration they use, and outside the stage a plan that
asks the image for any other newer option is refused. From then on a fresh
render of the stage's own plans earns no grant and carries no qualification
marker, so it differs from the frozen requests in the stage's receipt in that
one variable; the receipt's requests are the record of what ran
([`instrument.md`](../instrument.md#a-go-server-built-from-swath-main)).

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

Decided by the operator or the owner, recorded where the next run can reuse
it, and checked in review. One reading to keep in mind: rule 2 scales memory
by total row count, so it cannot bound a mode whose accumulation follows the
largest directory rather than the total; a low projection is not a bound for
such a mode. The methodology says as much (through-zero scaling "does not
bound the next rung's actual memory") and records the case in its dated note
on rule 2's limit: the flat rung's
[record](../../receipts/real-changesets-go-screen-20261216/RUNG.md) has a mode
projected at 2.3 % of its ceiling that peaked at 99.8 % of it.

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
| How to explain a timing grade's limits | the release report's prose; the grade itself is derived |
| The assumptions behind a rule-3 projection, and how it is worded | the release report's prose, citing the attempt ids |
| The Spot rates the reserve uses | [`spot-rates.yaml`](../../benchmark/plans/spot-rates.yaml), dated, or `--spot-rate` with the rate and its source stated where the launch is reviewed |
