# Running a campaign

The operator's runbook: what to have ready, how to submit, how to watch, what
to do when a job settles badly, and how to turn finished attempts into a report.

For *what a campaign is* — and why a plan carries no campaign ID, image digest,
or date — read [`../plans/README.md`](../plans/README.md) first. For what a case
row is and how to add one, the same file's *"A layer and a row"* and *"Cases are
an ordered union"* sections are authoritative. This page does not restate either.

## Status of this procedure: `VERIFIED: no`

The committed [`replay-canary-current-20260826`](../../receipts/replay-canary-current-20260826/)
receipt exercises the bounded replay path through submit, poll/status, report,
and receipt export for three representative capsule shapes. It is not a
benchmark, content verification, recovery exercise, staged-fixture test, or
qualification of the remaining eight tools, so the whole procedure remains
`VERIFIED: no`.

Each section carries its own marker. Promote a marker to `VERIFIED: yes` only in
the commit where a real run exercised that path, and say in the message which
group did it. Do not promote a step because a neighbouring step worked.

| Step | Exercised against real Batch? |
| --- | --- |
| Toolbox build + per-executable check | **yes** — the `benchmark-toolbox` workflow, Docker |
| `submit` | **yes** — historical bounded three-tool bundled-fixture replay canary on the Java server; the Go launch path no (its canary, `plans/canaries/go-replay/`, has not run) |
| `poll` / `status` | **yes** — same canary |
| `retry` / `cancel` / `accept-failure` | no |
| `verify` | no — replay is deliberately outside its content-comparison path |
| `report` | **yes** — same canary, including bound replay evidence and row counts |
| receipt export | **yes** — same canary |
| `rules` | not a provider step; run over the 2026-12 campaign's ledger after its first rung, with provider records |

## Before you submit

`VERIFIED: no`

The submit command assumes all of this already exists. It is not a checklist the
tool enforces for you; a missing item surfaces as a provider error mid-campaign.

1. **Infrastructure applied.** Project, region, network/subnetwork, results
   bucket, and both worker service accounts. See
   [`../../infra/terraform/modules/gcp/s3-listing-study/README.md`](../../infra/terraform/modules/gcp/s3-listing-study/README.md).
   Both worker identities hold bucket-level `roles/storage.objectAdmin`: either
   can list, read, create, overwrite, or delete fixtures, campaign results, and
   receipts. Their bucket access is identical; only the authenticated worker can
   read the AWS credential secret.
2. **Toolbox built and smoked** at the exact revision you intend to run:

   ```sh
   uv run python benchmark/src/benchmark/build_image.py \
     --harness-revision "$(git rev-parse HEAD)" \
     --tag benchmark-toolbox:local
   ```

   The build refuses a dirty checkout and refuses a revision that is not `HEAD`.
   Commit first; there is no `--force`.
3. **Image published and pinned.** Push through an explicitly authorized registry
   operation, then record the *immutable* `@sha256:` URI. A tag is rejected.
4. **Image-set JSON emitted** by the same build tool, at the same revision, once
   the pushed digest is known:

   ```sh
   uv run python benchmark/src/benchmark/build_image.py \
     --harness-revision "$(git rev-parse HEAD)" \
     --image-set /secure/images.json \
     --image-uri "us-docker.pkg.dev/PROJECT/REPO/toolbox@sha256:DIGEST"
   ```

   It is emitted rather than written by hand: the set is the image's own
   metadata projected to the per-tool identity fields the controller accepts, and
   the emitted document is validated by the loader that will read it, so a set
   the campaign would refuse fails here instead. The revision must be clean and
   `HEAD`, exactly as for the build. Shape is in
   [`../README.md`](../README.md) § *Campaign image set*.
5. **Replay fixture identity pinned.** The replay server image and fixture digest
   in the plan bind what is served. The server is the Go `swath-replay`
   (`replay.server_implementation: go`, image pinned by digest); a replay plan
   that does not state it is Java-era and, if otherwise valid against the
   current roster and adapters, is refused at render (or, if the 2026-09
   release binds it, already at load), naming the
   `release/2026-09-scale-diagnostics` tag to run it from. An older plan may
   fail earlier on roster or capsule checks without naming the tag. A Go case always stages its
   fixture. The image must be one listed in `APPROVED_GO_REPLAY_IMAGES`
   (`replay.py`): the released v0.6.0 image, or a build from a Swath commit once
   its digest and build record are added
   ([`docs/instrument.md`](../../docs/instrument.md#a-go-server-built-from-swath-main)).
   `replay_list_index_max_changes_per_page` and `head_object` resolve only on
   an image whose entry lists them; a build is relied on only after the paired
   qualification in [`docs/methodology.md`](../../docs/methodology.md). With `submit --replay-host-cgroup-mount` (off by default; `VERIFIED:
   no` until a Batch canary runs with it), each replay subject container
   carries one extra mount: the host's cgroup tree, read-only, at
   `/run/s3ls-host-cgroup`, so the worker can read the server container's
   memory, which the subject's private cgroup namespace hides. The same flag
   renders `S3LS_REPLAY_HOST_EVIDENCE=1` on the subject runnable, the worker's
   signal to collect host evidence (the tool's environment never carries it);
   without the flag no collector runs. The subject's
   own `/sys/fs/cgroup`, limits, argv and environment are unchanged; the mount
   lets the tool under test read the host's cgroup hierarchy and resource
   configuration and change nothing
   ([`../../docs/instrument.md`](../../docs/instrument.md#what-the-server-shares-with-the-subject)).
   The choice is recorded in the frozen request, not in case identity, and a
   retry renders the frozen choice whatever the flag says.
   A staged `fixture_uri` also requires that
   digest; staging recomputes it before the server starts. No correctness
   manifest is generated or bound. The worker counts rows inside the container
   after timing, retains logs, computes its final completion code, and publishes
   `result.json` last. Native products are uploaded only with
   `--retain-products`. Keep
   `replay.capacity_status: uncalibrated` until a real diagnostic capacity
   canary has a committed receipt. Before promotion, confirm the common
   allocation reports `TIMING_VALID` for the heaviest included request shape
   and run its paired materially overprovisioned replay control; predeclare the
   wall-time agreement band. A pressure-degraded or capacity-failed row may
   remain a functionality result but is not a timing. The staged-fixture provider path separately
   remains `VERIFIED: no` until a committed canary uses `fixture_uri`; a bundled
   fixture canary does not qualify that download and manifest-check branch. Before
   hashing or uploading a fixture, apply the separate
   [fixture-preparation and sorted-eligibility rule](../plans/README.md#fixture-preparation-and-sorted-eligibility):
   output of the Java Swath's `list --sort` is already prepared, while
   ordered-but-unstamped Parquet is not. Which tool captured a given fixture is
   that fixture's own record: in the 2026-09 release three fixture entries name
   Swath as their capture tool, four carry no capture metadata, and the
   runner replay canary's fixture is synthetic.
6. **Credential secret**, if any case signs: one
   `projects/<p>/secrets/<s>/versions/<v>` resource whose payload is the
   `KEY=VALUE` lines described in
   [`../../infra/terraform/modules/gcp/s3-listing-study/aws-credentials.tf`](../../infra/terraform/modules/gcp/s3-listing-study/aws-credentials.tf).
   Only a signing case's job carries it, and only the authenticated worker
   identity can read it.
7. **A `--suite` name.** It is the results-bucket path prefix, the job label a
   polling pass filters on, and the job-name prefix — constant for the life of
   a ledger, so it is chosen once, not per launch. `--group` is optional:
   leave it unset and `submit` mints `gYYYYMMDD-HHMMSS`, or name one yourself
   when you want a handle you chose rather than one you'll have to look up.

Keep `campaign.db` — it is authoritative controller state, not a cache, and it
is not interchangeable with attempt evidence. Back it up. What is inside it —
the tables, their keys, and every state they record — is in
[`model.md`](model.md).

For a bounded local session, `campaign.py submit --executor docker` invokes
`docker_executor.py`. The plan stays unchanged; `--image`, `--results-root`,
`--location`, and `--seed` supply the local session arguments. The runner
accepts only independent, non-replay real-S3 cases, executes them serially, and
stores the ledger, frozen schedule, logs, and attempt trees below the absolute
results root. Submission remains in the foreground until the session settles.
It shares plan compilation, case identity primitives, the measurement worker,
the ledger schema, result evidence, verification, and reporting with Batch. It
does not share Batch `poll`, `retry`, or `cancel`, prerequisite-slot resolution,
artifact transport, or replay-sidecar lifecycle. Seeded repeats of independent
real-S3 cases are supported locally. Replay and dependent work runs on GCP
Batch and will not be added to the local runner.

Docker and Batch attempts of one plan row occupy disjoint strata. The local
`docker-<arch>-<sha12 of hardware facts>` machine-family label is hashed into
case identity; the executor name itself is not. Attempts are never pooled
across executors.

If a crash leaves a Docker group unfinished, settle its frozen session before
continuing: `uv run python benchmark/src/benchmark/campaign.py --state
/absolute/results/campaign.db local-close --group GROUP --reason 'host lost
power'`. The command records the interrupted `RUNNING` row as `FAILED`, records
containers that never started as `NOT_CREATED`, and leaves terminal rows alone.
It refuses while any named subject container is still running and never stops
one automatically. It also refuses to mark a `RUNNING` row failed when that
row's `result.json` is already present: the worker wrote its marker last, so
the evidence is complete even though the session died before recording it.
Rerun with `--settle-complete` to settle exactly those rows from their
evidence. The marker is then the only witness to the lost container exit, and
the worker writes its final exit into it before publishing, so the row is
settled the way the live session would have settled it: `SUCCEEDED` only where
`result.json` records a clean worker (the record `verify` requires; see
[Verify](#verify)), and `FAILED` with the reason otherwise. Either way the row
detail states that the Docker exit code is unknown. A marker too malformed to
read settles `FAILED` the same way. Each group's frozen schedule declares this
rule in its `interruption_policy` (`version` 2). A schedule frozen before then
carries no `version` and declares `SUCCEEDED` for complete evidence
unconditionally; nothing reads the schedule back, so it stays as written, and
`local-close` settles that group under the clean-worker rule too.
Until then the group cannot be receipted, because it still holds a
non-terminal row.
Replacement is a new group with a new seed, as predeclared in that group's
frozen schedule; it is never a re-run within the old order.

Real-S3 Docker runs use Docker's ordinary bridge networking. They do not require
a host firewall change or a host-global network setup step. Subject containers
still drop all Linux capabilities and enable Docker's no-new-privileges rule.

For the small one-shot Docker canary only, pass `--include-docker-canaries` to
`verify.py`. It compares every normalized saved output with the AWS CLI canary,
checking keys plus fields both modes expose. This is an agreement result on a
mutable bucket, not independent ground truth. The option excludes GCP canaries;
large GCP benchmark reports remain row-count-only.

## Submit

`VERIFIED: yes` — `replay-canary-current-20260826`, for the historical
bundled-fixture replay canary with three independent case rows, on the Java
replay server. The Go replay launch path, the current staged-fixture plan,
real-S3, and dependency-slot submission remain unverified.

```sh
uv run python benchmark/src/benchmark/campaign.py submit \
  --suite s3-listing-study \
  --plan benchmark/plans/examples/noaa-ghcn-pds.yaml \
  --project my-project --location us-central1 \
  --results-bucket my-results --image-set /secure/images.json \
  --anonymous-worker-sa anonymous-worker@my-project.iam.gserviceaccount.com \
  --authenticated-worker-sa auth-worker@my-project.iam.gserviceaccount.com \
  --secret-resource projects/varve-oss/secrets/s3-listing-study-aws-credentials/versions/latest
```

`--group` names the launch instead of minting a timestamp. `--dry-run` renders
every attempt and slot the plan expands to and journals nothing at the
provider — use it first:

```sh
uv run python benchmark/src/benchmark/campaign.py submit \
  --suite s3-listing-study --plan benchmark/plans/examples/noaa-ghcn-pds.yaml \
  --project my-project --location us-central1 \
  --results-bucket my-results --image-set /secure/images.json \
  --anonymous-worker-sa anonymous-worker@my-project.iam.gserviceaccount.com \
  --dry-run
```

prints one line per resolvable attempt (`attempt_id`, `job_name`, the frozen
Batch request), one line per slot the plan cannot yet identify (`slot
<group>/<n> <tool> <mode> <purpose> awaiting step <m> (<tool> <mode>)`), and a
closing count — "N plan row(s) expand to M attempt(s) and K slot(s)" — so a reviewer sees
the true shape of a launch before anything is created. **Read the slot lines**:
they name the step that will pay each slot, which is where a plan that states a
knob the producing mode ignores shows up as an extra bootstrap listing rather
than as a silent duplicate hours later.

To submit only an exact resolved row from the same plan, copy its `case` value
from `resolve-plan --json` and pair it with the tool:

```sh
uv run python benchmark/src/benchmark/campaign.py submit \
  ... \
  --case 's3-fast-list:list-hinted.segments-16...'
```

Repeat `--case TOOL:LABEL` to select more than one row. Selection happens only
after the complete plan has loaded and validated; it is an operational filter,
not a way to hide an invalid row or create a second plan file. Always dry-run
the filtered submission before creating jobs.

Two flags change what a repeated `submit` does with what it finds:

- **`--repeat`** submits a case that already has a successful attempt.
  Without it, `submit` refuses: re-measuring is `reps` in the plan, or this
  flag, never a silent extra run.
- **`--reuse-preparations`** binds an artifact an *earlier launch* already
  produced instead of refusing. Reuse within one launch is always free — every
  consumer of one preparation step shares it — but reuse across launches is a
  decision, because the digest cannot tell you the corpus moved
  ([`identity.md`](identity.md) § *What identity cannot cover*). Cross-launch
  reuse also requires the same `campaign.db`: the ledger is what discovers and
  binds the earlier successful producer; this flag does not search GCS or import
  evidence from another ledger. Keep using the campaign's SQLite file and pass
  the flag when reuse is intended. The producer case must still be identical —
  changing its fixture, replay image or latency treatment mints a different
  producer even when an operator expects the resulting artifact bytes to match.
- **`--skip-measured`** binds an existing SUCCEEDED attempt of a case *from any
  group*, instead of refusing the whole launch. This is what makes one
  checked-in plan file the single source of truth across many sessions: add a
  case to the file and resubmit it whole, and only the new rows book or
  submit — everything already measured is skipped, not re-run. Refused
  together with `--repeat`: one forces a new attempt, the other avoids one.

Defaults worth knowing: `--provisioning` is `SPOT`, so preemption is expected
rather than exceptional. `--network`/`--subnetwork` must be supplied together.
N4/C4/C4D jobs use a 100-GiB Hyperdisk boot disk by default. Pass
`--boot-disk-gb N` when retained or staged products need more space; the exact
size is frozen in `executor_env` but, like project and network, deliberately
does not change case identity.

`--retain-products` uploads the native listing product in addition to logs and
the bound result marker. It is off by default. Enable it before submission for
any group intended for content verification or manual product inspection; it
does not retroactively recover a product from a settled row-count-only attempt.

**`--stagger-seconds`** sleeps that long before each submission after the
launch's first. A plan with several fan-out subjects — several
64-to-256-way parallel listers among them — otherwise converges all of them on
one bucket within the same few seconds of wall clock, which is enough
aggregate request rate to draw an S3 SlowDown even from a bucket no single
tool would trouble alone. Submission-side only: it cannot control Batch's own
queueing or Spot provisioning delay, only the one variable this harness does
control. Zero by default; use it for any bucket where a first pass shows self-
induced throttling.

Staggering is an operational guard, not the isolation rule for the real-S3
validation stage. Batch controls VM start time, so spaced submissions can still
overlap. Finalist validation runs one subject at a time: wait until the current
subject has stopped driving the bucket before submitting the next validation
case. A wide real-S3 launch is diagnostic only and cannot produce the study's
comparative S3 result.

The controller **records intent before it creates a job** — a row is journaled
`SUBMITTING` inside the same transaction that allocates its ordinal, before the
provider is ever called. If the process dies between those two steps, the
ledger knows about a submission the provider may or may not have; `poll` and
`retry` are written to resolve that, which is why they consult recorded intent
rather than trusting the provider's view. `submit` also prints
`campaign: group <id>` on the way out — the handle `retry`, `cancel`, `status`,
`verify` and `prune` all take as their scope.

## The effective-access check

`VERIFIED: yes`, for the check's execution only —
`campaign-2026-12-access-20261217-094827`
([its record](../../receipts/noaa-nws-fourcastnetgfs-pds-access-check-20261217/)):
submitted, given the credential through its secret reference, sent its six
requests and wrote its record on Batch. Its outcome was `fail`, on the signed
`HeadObject` of an existing key. No live cell has yet been dispatched through
the gate below.

A live plan whose cells sign is not dispatched until this check's gate holds
for its bucket, prefix and signing role
([`docs/methodology.md`](../../docs/methodology.md), "Live-only subjects —
2026-12-16" and "The live stage, gated on listing — 2026-12-17"): the whole
check for a plan with a cell that sends `HeadObject`, its two listing checks
for a plan with none. It is a harness job, not a tool case: no ledger row, no case
identity, nothing in a report or release. `benchmark/src/benchmark/live_access_check.py`
is the whole of it.

**Running it.** Dry-run first, read the request, then submit the same command
without `--dry-run`:

```sh
uv run python -m benchmark.live_access_check submit \
  --plan benchmark/plans/campaigns/<live stage>/<bucket>.yaml \
  --suite <suite> --image-set /secure/images.json \
  --project <project> --location <region> --zone <zone> --results-bucket <results bucket> \
  --authenticated-worker-sa <authenticated worker service account> \
  --secret-resource projects/<p>/secrets/<s>/versions/<v> \
  --network <network> --subnetwork <subnetwork> --dry-run
```

It prints the job name, where its record will land
(`gs://<results bucket>/<suite>/access-checks/<job>/access-check-record.json`)
and the request. Check that the request has one runnable on the image set's
toolbox, one secret variable, `S3_STUDY_AWS_CREDENTIAL`, naming the secret
version, the authenticated worker identity, Spot, and no retry. The plan gives
the bucket and region and the one role its signed cases resolve to; a plan
with no signed case, with cases under two roles, or with a replay backend is
refused, and so is a launch without `--authenticated-worker-sa` or a
well-formed `--secret-resource`. `--provisioning` defaults to `SPOT`;
`--anonymous-worker-sa` is accepted, so the campaign's provider flags pass
through, and not used. Follow the job with
`gcloud batch jobs describe <job> --location <region>`; nothing polls it.

The job runs this module from the toolbox. The image set's toolbox must have
been built at a revision whose `live_access_check.py` has the same bytes as the
submitting checkout's: the rendered request carries the module's digest, and
the job refuses, with a record saying so, when the toolbox carries other code.
It need not be the toolbox the live cells run on.

**Where it sends.** Only to `<bucket>.s3.<region>.amazonaws.com` on port 443
over TLS, with the bucket, region and prefix validated again in the job (a
bucket that is one DNS label of lowercase letters, digits and hyphens; a region
with the shape of AWS region names, an area code, an optional qualifier, a
compass direction and a number, checked by shape rather than against a list; a
prefix of S3's safe key characters); there is no endpoint option. Redirects are
not followed: a 3xx is a status like any other.

**How the credential reaches it.** Only as a signed case's does: the job's
`environment.secretVariables` maps `S3_STUDY_AWS_CREDENTIAL` to the secret
version, Batch resolves it as the authenticated worker identity (the only one
that can read it), and the process parses it with the worker's own parser.
Nobody fetches or handles it. The process keeps it in memory, signs with it,
and never prints, logs, hashes or stores it; a request's headers and
signature, and any response body, are never kept. The credential is parsed
before anything else, so the record's final scan always has its values.
Without the variable, or with one that does not parse, the check refuses
before sending anything.

**What it sends.** At most six requests, serially, over one connection that is
opened once and never reopened (if the server closes it, every later request
is recorded as `connection_lost`; the record counts the one attempt and,
separately, a connection only once it is established, TLS handshake included),
with no retries, under the User-Agent
`s3-listing-study-access-check/1 (+https://github.com/varveio/s3-listing-study)`:

1. an unsigned `ListObjectsV2` first page (up to 1,000 keys) of the prefix:
   passes on 200 with a well-formed page of at least one key: exactly one
   `IsTruncated`, a direct child of the result with no children, reading
   `true` or `false`; exactly one `EncodingType` reading `url`; exactly one
   `Key`, decimal `Size` and `ETag` in each `Contents`, none with children;
   every key under the prefix, in increasing UTF-8 byte order;
2. the same page signed: passes on 200 with the same (key, size, ETag) rows in
   the same order and the same truncation flag;
3. a signed `HeadObject` on the page's first key: passes on 200 with the
   listing's size and ETag;
4. a signed `HeadObject` on a key absent from the bucket: passes on 404. The
   key is the first key plus `!s3-listing-study-absent-` and 16 hex digits of
   its SHA-256, so it sorts right after the first key; it is used only if the
   page itself proves it absent: it sorts inside the page's key range and is
   not among its keys, the range ending at the last key of a truncated page
   and at the end of the prefix for a complete one. Otherwise the check fails
   without sending it;
5. and 6. the same two `HeadObject` requests unsigned, recorded whatever they
   answer: some tools send `HeadObject` unsigned.

The check passes only if 1 to 4 pass; its record keeps each check's verdict
under `checks`, which is what a listing-only gate reads. A failed request is an outcome with its
status code, never an exception: the job exits 1 and the record says which
check failed and why.

**The record.** `access-check-record.json`
(`s3-listing-study/live-access-check-record/1`), written create-only for every
outcome, refused runs included. A refusal records no string its caller wrote:
it is the schema, the job's own constants, timestamps and fixed reason tokens
(`no_secret_variable`, `credential_unparseable`, `invalid_argument:<name>`,
`target_refused`, `other_check_code`, `other_toolbox`,
`toolbox_metadata_unreadable`), and its bucket and region are null whatever
the cause. A run that was not refused
records, in fields of closed shape: the validated arguments (job name, plan and
its digest, bucket, prefix, region, the signing role's name, the toolbox digest
and harness revision), the client (Python's `http.client` and version, the
module's digest, the User-Agent), the connection attempts and connections
opened, and per request its check, method, signed or not, status,
timestamps and, without a response, one of a fixed set of error tokens; for a
listing whether the page was well formed, its key count, truncation flag and a
SHA-256 over its (key, size, ETag) rows; for a HEAD its `Content-Length` as an
integer and its `ETag` only if it has S3's ETag grammar (otherwise
`unparseable`); for a refused listing S3's error code only if it is a known
code (otherwise `other`). Then whether the constructed key was shown absent and
the proof as a token, a verdict per check, and `outcome`: `pass`, `fail` or
`refused`. No key, query, header, signature or body is recorded, and the
credential is named only as "the job's secret variable". As defence in depth,
the serialized record is searched for the credential's values and the
signatures the job generated, in these forms and no others: as is and
JSON-escaped; percent-encoded, with escapes in either case; hex in any case;
base64, standard or URL-safe, at any alignment, matched by the run of at
least eight encoded characters that the value alone determines (a value too
short to give eight is not searched for in base64); and for the worker's
credential-shaped patterns. On a match only the constants and the validated
bucket and region are written (`outcome: withheld`), and if even those match, a
fixed marker. Keys are decoded strictly: a malformed percent-escape or bytes
that are not UTF-8 make the page malformed, and the row digest is taken over
the exact decoded bytes.

**The scan's boundary.** The record's safety rests first on its closed shape,
with no free text derived from a response, and on refusals that carry no string
their caller wrote: a refusal record is fixed tokens, timestamps, the schema
and the job's own constants, with a null bucket and region, and nothing else.
The credential scan is defence in depth against a response
reflecting the credential and against an operator's mistake, and covers only
the forms listed above. The plan's own strings, its bucket and prefix, are
public by definition because the plan is committed, so the scan is not a
defence against someone deliberately committing a credential into a plan.

**What a pass means.** The signing role could list the prefix and HEAD an
existing and an absent key in it when the job ran, and unsigned and signed
requests saw the same first page. Two listing checks that pass, whatever the
HEADs answered, mean only the listing part of that: the signing role and the
unsigned reference could each list the prefix and saw the same first page. A
pass does not mean any tool will succeed, that
the whole listing agrees (only the first page is compared), that the role can
read object contents, or anything about request rates or throttling. A failed
check is a setup problem, not a result about any tool.

**Showing that it passed.** Commit every check's record, failed ones too,
unchanged (it carries no estate identifier), with a short README naming the
plan, the job and the toolbox, under
`receipts/<bucket>-access-check-<YYYYMMDD>/` (a later check of the bucket on
the same date adds `-<HHMMSS>`, both from the job's name). A live plan whose cells sign has
any of its cells dispatched only while the latest committed record for that
plan matches the plan's `plan_sha256`, bucket, prefix, region and role, is
fresh, has no request answered 503 or with an `error_code` of `SlowDown`, and
passes the plan's gate: it reads `outcome: pass` if any cell of the plan sends
`HeadObject`; for a plan none of whose cells does (its header says so, from
each mode's entry), `checks.unsigned_listing.outcome` and
`checks.signed_listing.outcome` both read `pass`, whatever `outcome` and the
`HeadObject` verdicts read, and those verdicts are disclosed with the plan's
rows. A refused or withheld record has no verdicts and passes no gate. The
check and the cells take the secret version from the same entry of the private
settings. That entry may name `latest`: the submitting identity cannot read
the secret's metadata, by design, so no numbered version can be resolved for
it, and the record does not carry the version either. Which version each
launch received is then not recorded, and every signed row of the plan
discloses it (`unpinned-credential-version`, as the signed replay rows do).
Freshness: the record finished less than 24 hours before every live submission
of the stage, and is checked again before each one; if it has expired, stop
and run the check again. The 24 hours bound submission times, not when a job
runs or when Batch resolves its credential. Otherwise run the check again. The
harness does not enforce this; the runbook's live-dispatch step does.

## Watch it

`VERIFIED: yes` — `replay-canary-current-20260826`, through `poll --watch` and
the final read-only `status` view.

```sh
# One pass, updates the ledger and exits.
uv run python benchmark/src/benchmark/campaign.py poll

# Block until every submission is terminal (default 30s between passes).
uv run python benchmark/src/benchmark/campaign.py poll --watch --interval 30

# Read the ledger only. No provider calls, no credentials needed.
uv run python benchmark/src/benchmark/campaign.py status --group g20260817-120000
```

`poll` takes no `--project`/`--location` — every non-terminal row already
carries its own `executor_env` and `location`, so a poll pass reads those from
the ledger rather than being told them again. One listing filtered by
`labels.suite=<suite>` covers every group in flight, so parallel launches need
no extra machinery. Every slot the group still owes is rechecked in the same pass
that noticed an attempt settle — the question is "does an attempt satisfying this
slot exist now", so a retry of a failed producer pays the slot its predecessor
left owed.

`status` is the safe command: it opens `campaign.db` read-only and prints one
line per attempt (`attempt_id`, `state`, `purpose`, `group_id`, `job_name`) and
one line per pending slot (`slot <group>/<n>`, its state, `purpose`, and what
it is awaiting — an earlier slot, or the shape of any producer in its group).
A slot no attempt in its group can pay any more prints `OWED, nothing can pay
it:` and the reason, because a slot blocking quietly forever is the failure it
exists to prevent. Unfiltered it prints the whole file's history; `--group` and
`--case` narrow it. A group is not understood from its attempts alone while it
still owes a slot — that is why slots print alongside attempts rather than in
a separate command.

### The states

Two vocabularies share the `state` column: the controller's own relationship
with the provider, and the provider's lifecycle passed through as seen.
Full rationale is [`model.md`](model.md) § *The state column*.

| State | Written by | Terminal | Retryable | Meaning |
| --- | --- | --- | --- | --- |
| `SUBMITTING` | intent journaling | no | no | Intent is durable; the provider has not been called yet. |
| `SUBMITTED` | submit | no | no | Created — by this run, or found already matching recorded intent. |
| *(provider states)* | poll | no | no | `QUEUED`, `SCHEDULED`, `RUNNING`, and the rest of Batch's own lifecycle. |
| `SUCCEEDED` | poll | yes | no | The job ran cleanly. Not a verdict about the listing — that is `verify`'s question. |
| `FAILED` | poll, local-close | yes | **yes** | Settled failure. |
| `NOT_CREATED` | submit, local-close | yes | **yes** | The provider refused creation, a job of that name exists and does not match recorded intent, or a Docker session closed before its container started. |
| `CANCELLED` | cancel, or the provider | yes | no | One-way. |
| `ACCEPTED` | accept-failure | yes | no | An absent measurement, never a passing one. |

A describe failure during `poll` prints to stderr and leaves the row alone
rather than inventing a state — the pass simply reports "not all terminal", so
`--watch` keeps going.

## When something settles badly

`VERIFIED: no`

Three commands, three different meanings. Choosing the wrong one is how a
campaign's evidence becomes ambiguous.

### `retry` — run it again under a fresh ordinal

```sh
uv run python benchmark/src/benchmark/campaign.py retry \
  --group g20260817-120000 \
  --project my-project --location us-central1 \
  --results-bucket my-results --image-set /secure/images.json \
  --anonymous-worker-sa anonymous-worker@my-project.iam.gserviceaccount.com
```

`--group` is required — `retry` scopes to one group and skips rows from
others rather than refusing outright. It considers only each case's latest
ordinal: a latest `FAILED` or `NOT_CREATED` row is retried once, while a live,
successful, cancelled, or accepted latest row suppresses every older failure
for that case. This prevents one sweep from launching a parallel job for every
historical preemption. `retry` applies only to GCP Batch rows and refuses a
Docker group; the bounded local session has no retry lifecycle. There is no
per-attempt form. A row whose case declared
`statistic: rate` is left alone and reported as such — its
failures are the finding, so retrying one would be resampling
([`model.md`](model.md) § *Sometimes the failures are the measurement*).

Each retry re-renders the frozen request from the recorded row with only the
new attempt's identities rewritten (`--job-name`, `--destination`,
`--attempt-id`), and refuses if that re-render disagrees with what was
recorded — a plan or image edited since submission cannot silently drift a
retry onto a different measurement; that is a new campaign, not a retry. The
new attempt gets its own ordinal, its own job name, and its own result prefix;
nothing is overwritten.

### `cancel` — stop one group now

```sh
uv run python benchmark/src/benchmark/campaign.py cancel --group g20260817-120000
```

`--group` is required — an unscoped cancel over an accumulating file is
refused rather than performed. Cancels every non-terminal attempt in that
group and marks each `CANCELLED`. There is no per-attempt form and no
confirmation prompt. `CANCELLED` is terminal and **not** retryable.

### `accept-failure` — declare one measurement absent

```sh
uv run python benchmark/src/benchmark/campaign.py accept-failure --attempt aws-cli.9f300cc4d2b1.s2
uv run python benchmark/src/benchmark/campaign.py accept-failure --slot g20260817-120000/1
```

One of the two forms is required, and they answer different questions.

**`--attempt`** moves one settled `FAILED` or `NOT_CREATED` attempt to
`ACCEPTED`. It changes no cloud state whatsoever — it is a bookkeeping
declaration that you are not going to retry this one, which takes it out of
`retry`'s sweep. Any slot **this attempt was a candidate for** and which nothing
can pay any more is recorded `ABANDONED` in the same call, along with whatever
was chained behind it. Two limits on that cascade:

- A slot is exhausted only when *every* candidate of its producer's shape has
  failed, been accepted, or published nothing usable, so accepting one failure
  while a sibling attempt of the same shape is still live leaves the slot owed.
- A slot the accepted attempt was never a candidate for is **untouched**. A
  group is what went out together, not what depends on what, and abandoning an
  unrelated hinted arm because an `aws-cli` row was accepted would take a
  decision the slot went loud precisely in order to ask you for.

**`--slot`** takes `<group>/<n>` and declares that slot's measurement absent
directly. This is the form for the case `--attempt` cannot reach: a slot whose
only candidate **succeeded** and was disqualified — it published nothing the
chain could use — has no failed attempt to accept, because the producer's timing
is honest and stays `SUCCEEDED` ([`model.md`](model.md) § *A slot nothing can pay
says so*). `status` and `report` name those slots as owed. The command refuses a
slot that is not `BLOCKED`, and refuses one anything could still pay: it is for a
measurement that cannot happen, not one that is slow.

Use either when a case genuinely cannot run. Neither is a way to make a red
campaign look green: `verify` and `report` still see the accepted state, and
an accepted failure is an absent measurement, not a passing one.

## Verify

`VERIFIED: no`

```sh
uv run python benchmark/src/benchmark/verify.py --state campaign.db --group g20260817-120000
```

`verify` is a standalone CLI, not a `campaign.py` subcommand, bound to one
group at a time via `--group` (required) and the same `--state` ledger. It
reads that group from the recorded rows — never a re-resolved plan
([`model.md`](model.md) § *What verify binds against*). It
compares every `purpose = 'measurement'` attempt within a stratum — one
target bucket, one `(product, fields)`. For real S3, attempts are compared with
the other subjects in that stratum: `PASS` means agreement over a live corpus,
not independent ground truth. Replay is outside this content-verification path:
`verify` refuses it without staging raw products, while routine replay reporting
uses the row count in bound `result.json`.

A `statistic: rate` case is reported as successes over attempts and takes no
part in real-S3 cross-tool agreement.

Exit code is worst-wins across the whole group:

| Code | Verdict | Meaning |
| --- | --- | --- |
| `0` | `PASS` / `UNCOMPARED` | Every stratum agrees, or has only one subject to agree with. |
| `1` | `FAIL` | A field mismatch beyond `mtime`. |
| `2` | `DRIFT` | The only mismatches are `mtime` — deliberately still nonzero. |
| `9` | `INCOMPLETE` | The group owes a subject — a `BLOCKED` slot, or a comparison `verify` refused. |

A refusal — a missing result marker, an identity mismatch between recorded
intent and the object it was found under, a failed or timed-out subject, a
worker that did not accept its own record, a `normalize.py` error, or a `NULL`
field in a normalized row — becomes a gap in the printed report and drives the
group to `INCOMPLETE` rather than being guessed past. Each gap line prints its
reason and its own finer-grained code (`gap <attempt> [<reason>, code <n>]`);
neither reaches the process's exit status, which stays `9`. Pass `--no-write`
to compare without writing `verify.json` back under each compared attempt's own
result prefix.

A subject that exits 0 is not enough. The subject is checked first: a subject
that timed out or did not exit 0, including a marker whose `exit_code` or
`timed_out` is missing, is a `failed-subject` gap. Only a subject that passes
those checks has its worker's record read, before its product reaches the
capsule's normalizer, and `verify` refuses that record as a `failed-worker` gap
(code `10`) unless `worker_exit_code` is the integer `0`, `row_count_error` and
`product_error` are null, the subject's `exit_code` is an integer and
`timed_out` a boolean, and — where the worker had to count, which is every
non-preparation attempt whose subject exited 0 inside its deadline —
`row_count` is a non-negative integer. A rate success is held to the
same record (`verify.check_worker_record`) and must also carry a row count, so
a capsule normalizer is never the only check between a product the worker could
not count and a comparison. That function is the one definition of a clean
worker record: `report` and the chart renderer's `best-successful-wall-per-tool`
pick read it too (below, and [`publishing.md`](publishing.md#adding-a-figure)).

## Report

`VERIFIED: yes` — `replay-canary-current-20260826` exited 0 with three bound
results, complete replay evidence, subject and worker exit 0, and 2,048 rows
counted inside each worker.

```sh
uv run python benchmark/src/benchmark/report.py --state campaign.db --group g20260817-120000
```

Omit `--group` to report the whole ledger. Prints a Markdown summary of every
attempt's state and evidence binding, and exits nonzero if the scope still
owes a `BLOCKED` slot, any row is non-terminal, any row's state is outside
`SUCCEEDED`/`CANCELLED`/`ACCEPTED` (a settled `FAILED`/`NOT_CREATED` must be
retried or accepted first), or any `SUCCEEDED` row's evidence is not bound or
its worker record is not clean (`verify.check_worker_record`, as `verify`
applies it) — or, outside preparation and rate cases, its subject did not
complete with exit 0 and a row count. A report that exits `0` is a report whose
inputs agree with the ledger and whose canary/diagnostic/timing subjects
succeeded.

For a replay attempt, `report` applies the same evidence acceptance rule as the
worker: readiness, an increase in the untagged request counter, no increase in
the error counter, and interval/cpuset samples for a calibrated measurement. It
also renders both the subject exit and `worker_exit`; a clean subject whose
postprocessing or replay evidence was refused is not shown as a clean worker.

Beside `row_count`, `fixture_rows` is the number of objects the attempt's staged
SeekParquet fixture serves, read when the report (or receipt) runs from the
manifest that hashes to its `fixture_sha256`, with `rows_minus_fixture` the
signed difference; it is information rather than a verdict (some modes
legitimately omit directory markers or add common prefixes), it is not content
verification, and it shows `unavailable` for a Java-era fixture or where the
report cannot read the manifest within a few seconds.

## Comparing a live stage's listings

`VERIFIED: no`

A live stage's record establishes completion and row counts, not key-level
agreement. `benchmark.live_compare` (`benchmark/src/benchmark/live_compare.py`)
compares the stage's retained listing products key by key. Its trust boundary:
the inputs are local files the operator copied from the stage's results
prefix, each checked against the sha256 the operator passes from the stage's
committed record, and the tool trusts nothing else. Where the files came from,
and anything about the ledger, the provider or the bucket, are outside its
scope.

Each `--input` is a label, a format, the local path of the product as uploaded
(`native/listing.*.gz`), its sha256 and its row count. Formats:
`aws-cli/s3api-v2-text`, `s7cmd/recursive-tsv-nosort` and `s3p/ls-raw`. Take
the sha256 and the count from the stage's committed receipts, not by hand; for
the stage of 2026-12-17:

```sh
R=receipts/noaa-nws-fourcastnetgfs-pds-live-20261217
P="<directory holding the four product copies>"
pin() { jq -r '.attempts[0].evidence.result | "\(.product.sha256) \(.row_count)"' "$R/receipt-live-fc-$1.json"; }
uv run python -m benchmark.live_compare \
  --input ref-open aws-cli/s3api-v2-text "$P/ref-open/listing.txt.gz" $(pin ref-open) \
  --input s7cmd s7cmd/recursive-tsv-nosort "$P/s7cmd/listing.tsv.gz" $(pin s7cmd) \
  --input s3p s3p/ls-raw "$P/s3p/listing.txt.gz" $(pin s3p) \
  --input ref-close aws-cli/s3api-v2-text "$P/ref-close/listing.txt.gz" $(pin ref-close) \
  > "$R/live-compare.json"
```

It compares every pair of inputs and prints one JSON record: each input's
label, format, sha256, expected and counted rows, or the reason it was
refused; and for each pair the keys only in one side, in both, and whose
sizes differ, with at most five sample keys of each (the bucket's own object
names, shown as text and as hex). It never prints a path. Its temporary
database holds every key of every input on disk, with its page cache bounded
at 256 MiB; pass `--workdir` to put it somewhere other than `TMPDIR`.

| Exit | Verdict | Meaning |
| --- | --- | --- |
| `0` | `agree` | Every pair has the same keys with the same sizes. |
| `1` | `differ` | Every input was accepted, and some pair differs. |
| `2` | `undetermined` | An input was refused; every pair it is in was not compared. |
| `64` | `undetermined` | The arguments were refused; nothing was read. |

Compared: the key, as the exact bytes the tool printed (for s3p, the UTF-8
encoding of the decoded JSON string), with no Unicode normalisation, case
folding or trimming; and the size, as an integer. Not compared: ETag, mtime
and storage class, which the three formats spell differently.

An input is refused when its file cannot be read, its sha256 is not the one
passed, it is not a complete gzip stream, it holds no rows, it does not end
with a newline, it holds an empty line, a line does not parse in its format, a
key occurs twice, or its row count is not the one passed. The s7cmd format is
parsed by the s7cmd capsule's own `text_records`, and a `PRE` row (a common
prefix) is refused. The aws-cli and s3p capsule normalizers read through
DuckDB, which strips a leading byte-order mark, skips blank lines and coerces
a numeric `Key` or fractional `Size`, so this tool reads those two formats
itself: aws-cli as exactly five TAB-separated fields, key first and size
second; s3p as one UTF-8 JSON object per line with no repeated member, a
non-empty string `Key` and a non-negative integer `Size`. Every key and size
then passes contract v2's checks, so a key holding TAB, LF or CR is refused in
every format.

What the formats cannot show the same way: aws-cli prints a key raw, so a key
holding TAB, LF or CR breaks its line and is refused; s7cmd prints a control
character as `\xNN`, which its capsule refuses as ambiguous with the same
literal text; s3p's JSON escapes decode, so such a key is readable there
alone. A key ending in `/` is an ordinary object key in all three.

Commit the record, whatever its verdict, beside the stage record in the same
`receipts/` directory; exit `1` and `2` are outcomes to record, not failures of
the step. Exit `64` means the command is wrong: fix it and run again.

## Export a receipt draft

`VERIFIED: yes` — `replay-canary-current-20260826`; the committed draft is
[`../../receipts/replay-canary-current-20260826/`](../../receipts/replay-canary-current-20260826/).

```sh
uv run python -m benchmark.receipt \
  --state campaign.db \
  --group g20260817-120000 \
  --output receipts/g20260817-120000
```

The group must be settled and have no blocked slot. The command writes a
deterministic `receipt.json` plus a compact `README.md`. It freezes the resolved
case documents, provider requests, attempt states and locations, bound result
digests, both exit codes, timing/RSS/row counts, replay evidence summary, and any
existing verification record. It copies no listing product and makes no claim:
the output is a factual draft for review and commit, with `diagnostic`, `canary`,
`preparation`, and `measurement` labels left intact.

## Screening-rule calculators

Not a provider step: each reads what it is given and creates nothing. Run over
the 2026-12 campaign's ledger after its first rung, with every job's provider
record, they reproduced the classes, projections and reserves the operator had
computed by hand for that rung.

`campaign.py rules` applies the arithmetic and the per-attempt classification
of the functional screen's rules ([`docs/methodology.md`](../../docs/methodology.md),
the 2026-12-16 screening change, its addenda change and its clarification for
mechanical application). Each subcommand takes explicit inputs, prints one JSON
document with those inputs echoed beside the result, and says `undetermined`,
with the reason, where evidence is missing. None reads a campaign's history to
decide anything: which cells are owed a replacement, which configurations
enter the next rung, what is selected and what has been spent are assembled by
the operator and checked when the next plan is reviewed
([`campaign-runbook.md`](../../docs/operating/campaign-runbook.md)).

```sh
uv run python benchmark/src/benchmark/campaign.py --state campaign.db rules classify \
  --plan PLAN --group GROUP --batch-jobs jobs.json --fixture-manifest manifest.json
uv run python benchmark/src/benchmark/campaign.py --state campaign.db rules project-memory \
  --plan PLAN --attempt ATTEMPT_ID --target nara=13540310
uv run python benchmark/src/benchmark/campaign.py --state campaign.db rules project-serial \
  --plan PLAN --attempt ATTEMPT_ID --target nara=13540310@86
uv run python benchmark/src/benchmark/campaign.py rules draw \
  --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml CASE_ID CASE_ID
uv run python benchmark/src/benchmark/campaign.py rules reserve \
  --terms benchmark/plans/campaigns/screen-2026-12.terms.yaml \
  --render dryrun.txt --spent-jobs jobs.json --attempts-used 21
```

- **`classify`** gives each attempt (`--attempt`, repeatable, or every attempt of
  one `--group`) its rule-1 class: `pass`, `tool-result`,
  `unresolved-infrastructure` with its kind (`spot-preemption`,
  `instrument-refusal`, `timeout-under-instrument-pressure`), or `inconclusive`
  with the report's evidence state, and the facts it rests on: both exits, the
  count against the staged count less any declared exclusion, the evidence and
  replay states, the grade, the timeout, the provider's state and the recorded
  provisioning model. It refuses an attempt that is not a case of the plan by
  its full identity. It does not say whether a replacement is owed.
- **`project-memory`** is rule 2 for one attempt of a mode the plan's rules
  file declares accumulating: `max_rss_kb × N_next / N_current` against the
  ceiling in KiB, for each `--target NAME=N`, with its band and the comparison
  made on exact rationals.
- **`project-serial`** is rule 3 for one attempt of a declared serial mode: the
  consistency checks, `h`, and the projected wall for each
  `--target NAME=N@DEADLINE_MS`, as report-prose inputs with the attempt id and
  assumptions. A projection is never a row. A mode also declared accumulating
  is withheld from the first size rule 2 refuses up.
- **`draw`** sorts the case ids it is given and applies
  `random.Random(seed).choice` with the terms file's seed.
- **`reserve`** adds spend to date (`--spent-usd`, or `--spent-jobs` to price
  settled provider records exactly, creation to terminal transition), each
  `--outstanding MACHINE=MAX_RUN_SECONDS` and each proposed job (a whole
  Spot-only `--render`, or `--propose MACHINE=MAX_RUN_SECONDS` for a retry,
  which renders no dry run), each reserved its `maxRunDuration` and the
  allowance at the Spot rate, and compares the sum and `--attempts-used` plus
  the proposal with both ceilings in exact arithmetic. Rates come from
  [`../plans/spot-rates.yaml`](../plans/spot-rates.yaml), which are estimates.

Evidence is read from each attempt's recorded prefix, where an absent marker is
`MISSING_EVIDENCE`; with `--evidence-dir` only that mirror is read, and an
attempt absent from it is `NOT_READ`. A Spot preemption is visible only in the
provider's job record (`--batch-jobs`). A plan is loaded with its rules file
(`<bucket>.rules.yaml`, [plan guide](../plans/README.md#a-screens-declarations-sit-beside-its-plan))
and without today's roster check, so a plan that ran before a tool was
registered still loads.

## Prune

`VERIFIED: no`

```sh
uv run python benchmark/src/benchmark/campaign.py prune --group g20260817-120000
```

Deletes the evidence objects of every attempt in that group that settled
*unsuccessfully* — `FAILED`, `NOT_CREATED`, `CANCELLED`, `ACCEPTED` — leaving
every row. `--group` is required, for the same reason `cancel`'s is: an
unscoped delete over a file that accumulates every group ever launched is the
one mistake with no undo. A `SUCCEEDED` attempt's evidence is never a target.

## Things that will bite

`VERIFIED: no` — inferred from the code paths, not from a real run.

- **A dirty checkout cannot build an attestable image.** Commit first.
- **A tag where a digest belongs is rejected.** Campaigns consume `@sha256:` only.
- **`poll` and `cancel` need no `--project`/`--location`** — they read each
  row's own `executor_env` and `location` — but `submit` and `retry` do, and a
  copy-pasted `--project`/`--location` aimed at the wrong estate creates a
  stray job there rather than failing closed.
- **SPOT is the default.** Preemption is a normal outcome; plan retries for it.
- **`cancel` is one group and one-way.**
- **`retry` on a `statistic: rate` case is a no-op**, by design — its failures
  are data, not an owed retry.
- **Losing `campaign.db` loses the binding**, not the evidence — but without it
  the evidence in GCS cannot be tied to intent, and `verify`/`report` will
  refuse it.
- **A ledger written before the producer-spec change is readable, not
  reportable.** Schema 1 files open read-only, so `status`, `report`, `verify`
  and `prune` can be pointed at them; nothing writes to one, and there is no
  migration. But the evidence those campaigns published is a *different shape*
  from what `report` now reads: `result.json` carried flat `stdout_gz` /
  `stdout_size` / `stdout_gz_sha256` keys where it now carries nested `stdout`
  and `product` blocks, and the marker is not versioned. So `report` on a
  pre-existing group opens the ledger, binds the rows, and then flags every one
  of them — expect `RESULT_MISMATCH`, not a clean historical report. Read those
  campaigns from the objects themselves, or re-run them.
