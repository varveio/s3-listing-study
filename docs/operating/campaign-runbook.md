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

**The 2026-12 screen's own plans are frozen.** Its rungs, addenda,
qualification, post-selection diagnostic, controls and live stage are bound
to the `2026-12-functional-screen` release and are refused at load at HEAD;
they are reproduced from a checkout of the tag
`release/2026-12-functional-screen`
([`publishing.md`](../../benchmark/docs/publishing.md#freezing-a-release-at-its-tag)).
This page's steps apply to them there, and at HEAD to a new plan: running
any of those stages again against today's capsules, a later live sitting
included, starts from a new plan, reviewed like any other. The commands below
that name `screen-2026-12.terms.yaml` read the terms at HEAD, which are not a
plan and are not frozen.

**So are the later 2026-12 stages' plans.** The timed NARA stage, the
blockchain timed stage and the scale extension (their procedures are below)
are bound to the `2026-12-nara-timed`, `2026-12-blockchain-diagnostics` and
`2026-12-scale-extension` releases; each plan is refused at load at HEAD and
reproduced from a checkout of its release's tag, `release/<release-id>`.
Their procedures below record how they ran and apply at HEAD only to a new
plan; their terms files are not plans and are not frozen.

## How to follow this page

- It is a procedure, not a program. Follow it top to bottom and keep each
  step's output in the state directory. A sitting is usually one dispatch;
  once a ledger exists it may hold several, each with its own render, reserve
  and checklist (step 3, *Several dispatches in one sitting*). A ledger has
  one sitting at a time (step 3, *One sitting at a time in a ledger*).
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
     | awk 'FILENAME == ARGV[1] {
              if (/"secretVariables"/) { id = $1; sub(/\.s[0-9]+$/, "", id); signed[id] = 1 }
              next }
            { id = $1; sub(/\.s[0-9]+$/, "", id); if (id in signed) print $1 }' \
         "$ST/dryrun-$GROUP.txt" -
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
EXPORT="$ST/jobs-$STAMP-<group>-<stage>.json"
test ! -e "$EXPORT"
gcloud batch jobs list --project "$PROJECT" --location "$REGION" \
  --filter "labels.suite=$SUITE" --format json > "$EXPORT.part"
mv "$EXPORT.part" "$EXPORT"
chmod a-w "$EXPORT"
```

`<stage>` names when it ran, so no reading overwrites another: `before`
ahead of a dispatch, `replace` ahead of replacements, and `settled-1`,
`settled-2`, ... after each settlement of the group, numbered in order (step 5
after the first dispatch is `settled-1`, after a retry `settled-2`).
`<group>` is the group the reading is taken for; a reading that serves
several groups (a sitting's `before` under *Several dispatches in one
sitting*, or the settlement of groups dispatched together) is named for the
first of them, and the launch record lists the groups it covers. The status
file and the export of one run share `<group>-<stage>`.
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
as many jobs as the jobs created. A job still running in an export stops the
reserve until it settles: `reserve` prices settled jobs only, so wait, and
take the reading again with the next stage. `--outstanding
MACHINE=MAX_RUN_SECONDS` is only for this sitting's own jobs, in the one
place this page uses it: the earlier dispatches of *Several dispatches in one
sitting*, priced from a reading taken before them. If `fits` is false, nothing is
dispatched; the owner decides what the ceiling sets aside.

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

### One sitting at a time in a ledger

A ledger has one sitting at a time, whatever the stage. A second sitting
starts only when every job of the campaign's suite has settled, as the
provider reports it, and the ledger shows no unsettled attempt. Overlap is
unsafe for three reasons in the code:

- `poll` writes the provider's state through for every unsettled row of the
  ledger, whatever its group, and when an attempt settles it resolves the
  slots its group owes, which can submit their jobs.
- `reserve` prices settled jobs only and refuses a job with no terminal
  record in the exports it is passed, so another sitting's running job stops
  every reserve.
- `reserve` and `status` are readings taken apart from `submit`, which checks
  no ceiling: nothing makes a reading and the submit it allows one step.

The new sitting's first reading (step 3's first block, stage `before`) shows
whether it may start:

```bash
set -euo pipefail
ST="<state-directory>"
jq -r '.[] | select(.status.state | IN("SUCCEEDED", "FAILED", "CANCELLED") | not)
  | [.name, .status.state] | @tsv' "$ST/jobs-<stamp>-<group>-before.json"
awk '$1 != "slot" && $2 !~ /^(SUCCEEDED|FAILED|NOT_CREATED|CANCELLED|ACCEPTED)$/' \
  "$ST/status-<group>-before.txt"
```

Read: both print nothing. Anything printed means the earlier sitting is still
at work: nothing is dispatched; wait, and take the reading again with the next
stage (`before-2`, ...). The export counts access-check jobs too, which have
no ledger row. A slot still `BLOCKED` in a group whose attempts have all
settled is not dispatched by `poll`, which resolves a group's slots only when
one of that group's attempts settles; a retry of that group pays it, and that
retry is a dispatch of its own sitting.

## 4. Submit

Before this block, check that:

- the render is from step 2 of this sitting and lists exactly the reviewed
  cells: the count announced and the case ids;
- for 3A: the attempts used came from the `status` run in step 3 of this
  sitting, every provider export is present, and the jobs priced equal the
  jobs created; for a later dispatch of the sitting, all of that holds of
  the `before` reading, no earlier job of the sitting has outlasted its
  reservation, the attempts dispatched since are added to its attempts used,
  and each of their jobs is outstanding; the reading showed no other
  sitting at work (*One sitting at a time in a ledger*); for 3B: there is no
  ledger, and the reserve states zero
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
uv run python benchmark/src/benchmark/campaign.py --state "$ST/campaign.db" status --group "<group>" \
  | awk '($1 != "slot" && $2 !~ /^(SUCCEEDED|FAILED|NOT_CREATED|CANCELLED|ACCEPTED)$/) || ($1 == "slot" && $3 == "BLOCKED")'
```

A rung whose cells run for tens of minutes is polled every ten minutes or less
often. `poll --watch` stops once every attempt that was unsettled when a pass
began has settled; an attempt that a slot submitted during that pass is not
among them. So, for every stage, the group is settled only when the `status`
after the poll prints no attempt line; if it prints one, run the block again.
A `BLOCKED` slot printed once every attempt has settled is owed, and step 6
accounts for it (a retry pays it; `accept-failure` declares it absent). A
slot `status` marks `OWED, nothing can pay it`, with no failed producer to
accept, is declared absent with `accept-failure --slot <group>/<n>`; check
that `status` then shows it `ABANDONED`. With
several groups, the block runs for each. When every row is settled, run step 3's first block again with the
next `settled-<n>` stage, for a new, read-only `jobs-*.json` export: the only
record of a Spot preemption, and spend's basis.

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

For a parts fixture, drop `--fixture-manifest`: the count is the rules file's
audited one. `classify` reads each `result.json` from its recorded prefix, so an absent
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

3. Wait until every job of the suite has settled: a fresh export holding a
   running job stops the reserve. Then reserve the whole proposal: one
   `--propose MACHINE=MAX_RUN_SECONDS` per retried attempt (its first
   attempt's frozen machine type and `maxRunDuration`) and the
   re-submissions' render when there is one. First run step 3's first block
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
   re-submissions' render); its attempts used came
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
block, with the next `settled-<n>` stage). It needs a proposal, so give it a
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

**The timed NARA stage** (`nara-replay/timed-20261217/`, governed by the
methodology's "A timed comparative stage on NARA — 2026-12-17") is such a
stage, with three differences from the steps above. It has a ledger of its
own: a new state directory and a new suite label in the settings file, at
most 37 characters. Every reserve it takes, step 3's and step 6's replacement
reserve alike, passes
`--terms benchmark/plans/campaigns/timed-nara-2026-12.terms.yaml` in place of
the screen's terms file wherever a block names that file; no step of the
stage falls back to the screen's terms. And step 1 runs once, at the
revision of the stage's first dispatch: every later dispatch, replacements
included, names that revision's `images-<revision>.json`, and before each one
the operator reads the pinned digest back from the registry (step 1's
read-back) and confirms `git diff --quiet <that revision> HEAD -- tools
benchmark/src`. Its sittings, one at a time, in order: the `canary/` plan's
DataChain case, and its s3p case only as the registered fallback; the build's
qualification, `qualification-v0.6.0/` (with `--repeat`: the canary's tool
is one of its cases) and `calibration-candidate/` in one dispatch, as
*Several dispatches in one sitting*; then, with no dispatch, the
qualification record committed through review; then `calibration-control/`
with `--case` for the qualified cells only; then the calibration record and
the measurement plan, written from the methodology for the calibrated cells,
committed together through review; then that plan, one sitting per block,
each cell rendered (step 2), reserved (step 3) and submitted (step 4) as its
own launch in the block's registered order, with `--repeat` from block 2.
One launch per cell is a procedure, not a harness check: the Batch path keeps
plan order and does not shuffle. A block's replacements are dispatched after
it settles and before the next block starts.
The stage's default-width addendum adds one launch after each block and its
replacements have settled, before the next block: `default-width-candidate/`
(with `--repeat` from block 2), and after block 3 `default-width-control/`
too, each with the stage's terms and image set.

**The blockchain timed stage** (`aws-public-blockchain-replay/timed-20261217/`,
governed by the methodology's "A timed stage on the blockchain fixture —
2026-12-17") follows the timed NARA stage's procedure: its own state
directory and suite, `--terms benchmark/plans/campaigns/timed-blockchain-2026-12.terms.yaml`
for every reserve, one image set built at its first dispatch and verified
before each. Its sittings: `calibration-candidate/` (both tools, one
dispatch); `calibration-control/` with `--case` for each tool whose
candidate met rule 1's conditions (completion, with its staged count) and
was graded `TIMING_VALID`; the calibration record and measurement plan
through review; then three blocks, one launch per cell, each block
dispatched only after a preflight reserve of both its launches (the second
with the first outstanding) fits.

**The scale extension** (`nbm-replay/scale-extension-20261217/` and
`aws-public-blockchain-replay/scale-extension-20261217/`, governed by the
methodology's "A scale extension: four single diagnostics — 2026-12-17") is
the leanest such stage: four single attempts. It has no rules files, no
`classify`, no advancement or selection, no qualification or calibration
pairs, no controls, no repeats, no canary and no replacements. It keeps:
review of its plans before any dispatch; step 1 once, at the revision of its
first dispatch, that image set reused for the second, with the digest read
back and `git diff --quiet <that revision> HEAD -- tools benchmark/src`
confirmed before it; step 2's digest preflight of each fixture (the NBM parts
recomputed with `benchmark.replay_fixture --expect`, the blockchain manifest
hashed) and its dry-render, read for Spot and `"maxRetryCount":0` on every
request; step 3's reserve before each dispatch, in its own state directory
and suite, with
`--terms benchmark/plans/campaigns/scale-extension-2026-12.terms.yaml`; step
5's settled export, which is also the preemption reading below; and step 7's
report and receipt, with one reviewed record for the stage. Its sittings: the
NBM plan's three cases in one dispatch; after they settle, a fresh reading
and the blockchain plan's one case, only if its reserve fits. A refused
reserve, a preempted attempt or one without bound evidence is recorded as
such, and nothing is re-run.

**The live scale stage** (`swath-live-scale-20261218/`, governed by the
methodology's "A live scale stage: five single runs of Swath on live S3 —
2026-12-18") keeps the scale extension's procedure, with these differences.
It is live S3 and unsigned, so it has no replay fixture to preflight and no
effective-access check (that check gates signing cells). Before its first
dispatch, confirm that the `swath` capsule at the dispatch revision counts a
dataset by its parts' row total (varveio/s3-listing-study#109); without that
change the run outlasts its job and leaves no result. Every dry render and
every submit passes `--boot-disk-gb 1500` and no `--retain-products`, and
every reserve passes
`--terms benchmark/plans/campaigns/swath-live-scale-2026-12.terms.yaml`, in
its own state directory and suite. The stage is exempt from the live-product
retention below (*Before a live-S3 dispatch*: "Submit every cell of a live
stage with `--retain-products`") and from the replacement procedures on this
page, including the one replacement a diagnostic is allowed after a confirmed
Spot preemption. Its sittings: one run at a time, in the methodology's table
order (`janelia-cosem-datasets`, `sentinel-cogs`, `its-live-data`,
`usgs-lidar-public`, `elevation-tiles-prod`). The next bucket is dispatched
only after the run before it has settled with provider success and no
preemption (read from the provider export with the block below), a
`RESULT_BOUND` result, subject and worker exit 0, and a row count. Anything
else ends the stage. A confirmed preemption ends it even if a bound result
survives: that run is recorded as unresolved infrastructure, and no
replacement or later bucket is dispatched. A refused reserve ends it too.

Nor does `classify` read these groups' preemptions: it needs a rules file.
A confirmed Spot preemption, the one replacement a diagnostic or control
allows, is read from the exports with the harness's own reader, as `classify`
reads it:

```bash
set -euo pipefail
ST="<state-directory>"
EXPORTS=("$ST"/jobs-*.json)
uv run python -c 'import sys; from pathlib import Path
from benchmark.ledger import attempt_rows, ledger
from benchmark.rules import PROVIDER_TERMINAL, load_jobs, provider_name
jobs = load_jobs([Path(p) for p in sys.argv[3:]])
undetermined = 0
with ledger(sys.argv[1], readonly=True) as con:
    for r in attempt_rows(con, group_id=sys.argv[2]):
        if r["state"] == "NOT_CREATED" or str(r["state_detail"] or "").startswith("accepted NOT_CREATED"):
            print(r["attempt_id"], "never-created")
            continue
        job = jobs.get(provider_name(r)) or {"state": "no record"}
        if job["state"] not in PROVIDER_TERMINAL:
            undetermined += 1
            print(r["attempt_id"], "undetermined:", job["state"])
            continue
        print(r["attempt_id"], job["state"], "preempted" if job["preempted"] else "not-preempted")
sys.exit(1 if undetermined else 0)' "$ST/campaign.db" "<group>" "${EXPORTS[@]}"
```

Read: one line per attempt of the group; `preempted` is a provider-confirmed
preemption, and an attempt never created has no job. The block exits 1 when
an attempt has no settled record in any export, or its exports' terminal
records disagree (`conflict`): the reading is undetermined, and the stage
stops for a person. The judgement cites the exports read.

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
(`<suite>-access-<YYYYMMDD-HHMMSS>`, from the UTC time it ran), so a second
check never overwrites the first's files. The name is minted at each run, so
the submitted job's name may differ from the render's: the job is the one
the submit printed.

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
the first keeps its name. The README names the plan and the job, as the
submit printed it. The gate below reads the latest committed record, so the
commit is made before the first cell is submitted (a local commit is enough
for the gate). Read it from the commit:

```bash
set -euo pipefail
R="receipts/<record directory>/access-check-record.json"
git cat-file -e "HEAD:$R"
git diff --quiet HEAD -- "$R"
git show "HEAD:$R" | jq '{outcome, job_name, plan_sha256, bucket, prefix, region, auth_role,
     finished_at, checks: (.checks // {} | map_values(.outcome)),
     requests: [.requests[]? | {check, status, error_code}]}'
sha256sum "<live plan.yaml>"
```

The block stops unless the record is committed and the working tree holds
the same bytes. A record that is withheld carries no plan, job or time, so
checks are ordered by the job each README names, whose name carries the time
its submit ran, and tied to a plan by the plan each README names; where the
record carries `job_name`, it must be that job. The latest committed record
for a plan is the one whose job is latest among the checks whose README names
the plan. If a check of the bucket has no README naming its plan and job, it
cannot be ordered: stop.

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
listing product is kept beside `result.json` (the live scale stage is exempt:
see its paragraph under *Stages that are not rungs*). The stage's record claims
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
