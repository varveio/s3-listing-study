# What we found

We install S3 listing tools, read how they work, and run them against staged
copies of real buckets. Each release publishes an allowlisted row for every
settled attempt, failures included; the ledger, logs, listing products and
fixture bytes stay private. This page is the short version: the December 2026
work first, then the September 2026 release as a dated historical section.
Every figure on it names its attempt, and the public rows are one click below.

Varve maintains this repository and builds Swath, one of the tools in it.
Swath ran under the same rules as every other tool.

## December 2026: thirteen tools across five bucket shapes

Four releases, each diagnostic. Every one sets `wall_time_comparison`,
`calibrated_replay_benchmark`, `live_s3_performance` and
`universal_tool_ranking` to `false` in its `manifest.json.claim_ceiling`, and
this section claims no more than that permits.

| release | what ran | subject vCPUs |
| --- | --- | ---: |
| [`2026-12-functional-screen`](results/2026-12-functional-screen/REPORT.md) (tagged) | thirteen tools, 28 configurations, each once on FourCast; fourteen of them then on NARA and thirteen on flat; the two selected configurations once on blockchain; ten controls and revisits; a four-cell live stage on the FourCast bucket | 2 (live stage: 8) |
| [`2026-12-nara-timed`](results/2026-12-nara-timed/REPORT.md) | six tools, one configuration each, three measurements per configuration on NARA, and four ungraded Swath width-64 diagnostics | 8 |
| [`2026-12-blockchain-diagnostics`](results/2026-12-blockchain-diagnostics/REPORT.md) | Swath and DataChain on blockchain; one of three registered measurement blocks ran | 8 |
| [`2026-12-scale-extension`](results/2026-12-scale-extension/REPORT.md) | single diagnostics: Swath, DataChain and s7cmd on NBM, rclone on blockchain | 8 |

### In short

Thirteen listing tools ran against replay copies of five real buckets,
served by a local server that answers `ListObjectsV2` with a fixed delay per
request shape. In a functional screen at 2 subject vCPUs, each configuration
ran on FourCast (4.08 million keys); fourteen then ran on NARA (13.54 million)
and thirteen on a flat namespace (13.87 million), the serial and
harness-assisted modes and DataChain's `range_listing` off modes stopping at
FourCast under the screen's rules; the two configurations the screen's rule selected, s7cmd and
s3p, then ran once on the 143-million-key blockchain fixture and once against
the live FourCast bucket. Later stages gave the subject 8 vCPUs: six tools ran
three measurements each on NARA, Swath and DataChain ran on blockchain,
Swath, DataChain and s7cmd ran once each on NBM (66.4 million keys), and
rclone ran once on blockchain.

Every tool completed FourCast with the full count, apart from ps3 at prefix
count 5000, whose cell is unresolved. Every configuration of Daft, DataChain,
ps3, s3p, s7cmd and Swath that ran on a larger fixture completed it with its
expected count; for DataChain and rclone's walk that count leaves out the
zero-byte keys ending in `/`, which they return no row for (four on NARA, nine
on blockchain), and for Daft NARA's four. rclone's directory walk is the one
mode past FourCast that did not complete everywhere: at width 64 it completed
NARA and, at 8 vCPUs, blockchain, but it was killed on the flat fixture with
its recorded peak memory at 99.8 % of the 8 GiB ceiling, and at width 8 it
timed out on NARA under a limit below the walk's least possible time. The rows
also show request counts following each tool's mechanism and the fixture's
shape, from one request per 1,000-key page to 35.62 times that among
completed rung attempts (rclone's walk and s7cmd at depth 4 on NARA), and
163.32 times on the revisit of ps3's unresolved cell; recorded peak memory in
the screen from the worker's floor (s7cmd and the serial chains) up to
2,937,384 KiB (ps3 on flat) among completed attempts; and on NBM, where three
tools ran once each in one release and allocation, subject CPU seconds of
181.52 (Swath), 526.25 (s7cmd) and 845.42 (DataChain).

None of this is a speed result: every December release forbids comparing
attempts by wall time, the replay server is a fixed-latency instrument with
known skews rather than S3, most cells ran once, the screen's subject had 2
vCPUs and the later stages' 8, and the tools return different fields. Varve,
which maintains this study, builds Swath.

### Completion matrix

"Completed" means the attempt exited 0 and returned its expected count: the
fixture's staged count, less the keys a tool leaves out by design (marked ¹).
A count is cardinality, not key-by-key verification. A dash means no December
stage registered that tool on that fixture; the reasons are under the table.

| tool | FourCast 4.08M · 2 vCPU | NARA 13.54M · 2 vCPU | NARA 13.54M · 8 vCPU | flat 13.87M · 2 vCPU | NBM 66.4M · 8 vCPU | blockchain 143M | live FourCast · 8 vCPU |
| --- | --- | --- | --- | --- | --- | --- | --- |
| aws-cli | completed | not run: serial (rule 3) | — | not run: serial (rule 3) | — | — | completed, twice (the references) |
| Daft | completed, widths 8 and 32 | completed¹, widths 8 and 32 | completed¹, 3 of 3, width 8 | completed, widths 8 and 32 | — | — | — |
| DataChain | completed, all four modes | completed¹, both `range_listing` on modes | completed¹, 3 of 3 | completed, both `range_listing` on modes | completed | completed¹, three attempts (8 vCPU) | — |
| minio-mc | completed | not run: serial (rule 3) | — | not run: serial (rule 3) | — | — | — |
| obstore | completed | not run: serial (rule 3) | — | not run: serial (rule 3) | — | — | — |
| ps3 | prefix count 500 completed; 5000 unresolved (no bound evidence, then a timeout; its revisit completed) | prefix count 500 completed | completed, 3 of 3, prefix count 500 | prefix count 500 completed | — | — | — |
| rclone | completed: fast-list, walk widths 8 and 64 | walk width 64 completed¹; width 8 timed out at 1,800 s, below its least possible time (its revisit completed¹) | — | walk width 64 killed (exit −9), peak at 99.8 % of 8 GiB | — | walk width 64 completed¹ (8 vCPU) | — |
| s3-fast-list | completed: serial and two assisted modes | not run: rules 2 and 3; assisted | — | not run | — | — | — |
| s3kor | completed | not run: serial (rule 3) | — | not run: serial (rule 3) | — | — | — |
| s3p | completed, widths 16 and 100 | completed, widths 16 and 100 | completed, 3 of 3, width 100 | completed, widths 16 and 100 | — | width 100 completed (2 vCPU) | completed |
| s5cmd | completed: serial and two assisted modes | not run: serial (rule 3); assisted | — | not run: serial (rule 3); assisted | — | — | — |
| s7cmd | completed, three configurations | completed, three configurations | completed, 3 of 3, width 64 depth 2 | completed, three configurations | completed | width 64 depth 2 completed (2 vCPU) | completed |
| Swath | completed, widths 16 and 64 | completed, widths 16 and 64 | width 16 completed, 3 of 3; width 64 completed four times, ungraded | completed, widths 16 and 64 | completed | width 64 completed, three attempts (8 vCPU) | — |

¹ Expected count below the staged count, by design: Daft, DataChain and
rclone's walk return no row for NARA's four zero-byte directory markers
(13,540,306 of 13,540,310), and DataChain and rclone's walk none for the
blockchain fixture's nine zero-byte keys ending in `/` (143,008,665 of
143,008,674). DataChain's mechanism page states that it produces no row for
any key ending or starting in `/`
([claim `drops-slash-keys`](tools/datachain/docs/mechanism.md#output)); for
rclone the reason is a source reading recorded in the
[NARA fixture audit](benchmark/plans/campaigns/nara-replay/go-screen/README.md).

Why a cell was not run:

- **The screen's rules** ([report](results/2026-12-functional-screen/REPORT.md#outcome-matrix)):
  rule 3 runs a serial continuation chain on the first rung only; modes whose
  cut points or shards the harness supplied ("assisted") fill no selection
  place and were not carried further; s3-fast-list's serial mode was also set
  aside by rule 2's memory projection; rclone's walk at width 8 did not pass
  NARA, so it did not enter flat; DataChain's two `range_listing` off modes
  were a first-rung diagnostic of that knob.
- **NARA at 8 vCPUs** admitted the six tools with a configuration that passed
  all three screen rungs, one configuration each
  ([`docs/methodology.md`](docs/methodology.md), "A timed comparative stage on
  NARA — 2026-12-17").
- **Blockchain** ran the screen's two selected configurations (post-selection
  diagnostic), the two tools of the blockchain stage, chosen by a rule written
  with the NARA stage's results known (that release's disclosure
  `who-advances-rule-written-with-outcome-known`), and rclone's walk in the
  scale extension.
- **NBM** ran the three cells the scale extension registered.
- **Live** ran the two selected configurations between two aws-cli reference
  listings.

<details>
<summary>The attempts behind each cell</summary>

- **FourCast, 2 vCPU.** aws-cli `aws-cli.33f3194f1d58.s1`; Daft
  `daft.b27d791aa664.s1`, `daft.43c7f5bcbb73.s1`; DataChain
  `datachain.74de785c6be6.s1`, `datachain.c1e2e04545e5.s1` (`range_listing`
  on), `datachain.8a6158b9732b.s1`, `datachain.88763da0ac6b.s1` (off);
  minio-mc `minio-mc.188f3ca76fb1.s1`; obstore `obstore.98f710ec3615.s1`;
  ps3 `ps3.10584f53708d.s1` (500), `ps3.0b5e4e28d5ae.s1`,
  `ps3.0b5e4e28d5ae.s2` (5000), revisit `ps3.e6de221da23e.s1`; rclone
  `rclone.31f17338721a.s1`, `rclone.83e61925433d.s1`,
  `rclone.8c9f50840322.s1`; s3-fast-list `s3-fast-list.a0096d44a5ba.s1`,
  `s3-fast-list.330a0615f9a1.s1`, `s3-fast-list.be461f30ca65.s1`; s3kor
  `s3kor.e51a39b221c9.s1`; s3p `s3p.e932cd6e2002.s1`, `s3p.eb6e7222bc60.s1`;
  s5cmd `s5cmd.0e182c90f9cf.s1`, `s5cmd.aa2e95836603.s1`,
  `s5cmd.8d2cb472a090.s1`; s7cmd `s7cmd.8e506aee29f3.s1`,
  `s7cmd.f47bf138c161.s1`, `s7cmd.7737a126156f.s1`; Swath
  `swath.f7bfce5dfec9.s1`, `swath.2acf57b2d50a.s1`.
- **NARA, 2 vCPU.** Daft `daft.0f81b7ab0de8.s1`, `daft.0027edd13866.s1`;
  DataChain `datachain.6ea4a3a203a0.s1`, `datachain.bb91f1c3ef51.s1`; ps3
  `ps3.34539fc09381.s1`; rclone `rclone.be6a4c234f71.s1` (width 64),
  `rclone.4c5873f81674.s1` (width 8), revisit `rclone.25c8b8362867.s1`; s3p
  `s3p.8f4c619f29ab.s1`, `s3p.f65153832eb5.s1`; s7cmd `s7cmd.cc80ceb60bce.s1`,
  `s7cmd.13d9eeb44e9a.s1`, `s7cmd.89d899bd1301.s1`; Swath
  `swath.f73a59bbbafe.s1`, `swath.8e11eb1e0c13.s1`.
- **NARA, 8 vCPU** (blocks 1 to 3). Daft `daft.2517619b61a1.s1`–`.s3`;
  DataChain `datachain.49c913ada219.s1`–`.s3`; ps3 `ps3.57d25bb903a3.s1`–`.s3`;
  s3p `s3p.99961d31e0a9.s1`–`.s3`; s7cmd `s7cmd.7c090b86e151.s1`–`.s3`; Swath
  `swath.af9f61eb2eda.s1`–`.s3`, and at width 64 `swath.824f0d8c3ba3.s1`–`.s3`
  and `swath.6f1734f3b26d.s1`.
- **Flat, 2 vCPU.** Daft `daft.f92a0a6ac942.s1`, `daft.6d8ed0a5ba35.s1`;
  DataChain `datachain.d2bece0e8879.s1`, `datachain.176b440bae8c.s1`; ps3
  `ps3.9f9017fe3119.s1`; rclone `rclone.e730bce12faf.s1`; s3p
  `s3p.378ecfcaee33.s1`, `s3p.43e7d667dda5.s1`; s7cmd `s7cmd.4f01a872d32f.s1`,
  `s7cmd.f0e29f24ea95.s1`, `s7cmd.e8bc3a595ffb.s1`; Swath
  `swath.e930e4ed97f4.s1`, `swath.089535cb4e74.s1`.
- **NBM, 8 vCPU.** DataChain `datachain.43e98ba5f0de.s1`; s7cmd
  `s7cmd.6114b2766a9d.s1`; Swath `swath.084d2fb2af17.s1`.
- **Blockchain.** At 2 vCPU: s3p `s3p.38cc6330df3c.s1`; s7cmd
  `s7cmd.66ceb4eaabe2.s1`. At 8 vCPU: DataChain `datachain.741c9dbedbd5.s1`,
  `datachain.10812c7a2aee.s1`, `datachain.0b8ab8d7ebf6.s1`; Swath
  `swath.2e2c8875337c.s1`, `swath.624889baeab3.s1`, `swath.0e3c76073a6c.s1`;
  rclone `rclone.b8b585c7d1a9.s1`.
- **Live FourCast, 8 vCPU.** aws-cli `aws-cli.c1e164fa98c1.s1`,
  `aws-cli.c1e164fa98c1.s2`; s3p `s3p.62877bf517c9.s1`; s7cmd
  `s7cmd.d5f1ebeb2873.s1`.

The screen's controls and the instrument's qualification pairs repeated some
of these cells; they change no outcome above and are in the
[screen report](results/2026-12-functional-screen/REPORT.md#controls-and-revisits)
and the [NARA timed report](results/2026-12-nara-timed/REPORT.md#qualification-and-calibration).

</details>

### The rows, by fixture

The five fixtures, with their shape from the fixture audits and the release
`fixtures.json` files. The minimum page count is one page per 1,000 keys of
the staged count.

| fixture | bucket | staged keys | minimum pages | shape |
| --- | --- | ---: | ---: | --- |
| FourCast | `noaa-nws-fourcastnetgfs-pds` | 4,081,170 | 4,082 | 670 distinct top-level prefixes and 3,672 parent-prefix groups of uneven size; no key ends in `/` ([audit](benchmark/plans/campaigns/fourcast-replay/go-screen/README.md)) |
| NARA | `nara-1950-census` | 13,540,310 | 13,541 | a hierarchy of many small directories, which a full `delimiter=/` walk listed in 482,313 requests (`rclone.be6a4c234f71.s1`); four zero-byte directory markers ([audit](benchmark/plans/campaigns/nara-replay/go-screen/README.md)) |
| flat | `real-changesets` | 13,868,442 | 13,869 | no `/` in any key ([audit](benchmark/plans/campaigns/real-changesets-replay/go-screen/README.md)) |
| NBM | `noaa-nbm-grib2-pds` | 66,405,936 | 66,406 | `fixtures.json` gives 2,292, 54,931 and 118,527 distinct prefixes at depths 1 to 3; no key ends in `/` ([audit](benchmark/plans/campaigns/nbm-replay/go-screen/README.md)) |
| blockchain | `aws-public-blockchain` | 143,008,674 | 143,009 | 99.11 % of keys under one depth-2 prefix, `v1.1/stellar/`, and two depth-3 prefixes below it holding 49.66 % and 49.45 % of all keys; nine zero-byte keys end in `/` ([audit](benchmark/plans/campaigns/aws-public-blockchain-replay/post-selection-diagnostic/README.md#shape)) |

How to read the tables below:

- One row per tool for its principal configuration: its documented default
  where that ran, plus any configuration whose outcome differs. Every other
  configuration's row is in its release report.
- **Requests** are those the replay server answered, then by shape: page
  (`worker_page`), delimiter (`structure_probe`), pivot (`pivot_probe`).
  **× minimum** divides the total by the fixture's minimum page count; an
  attempt that did not complete gets none ("partial").
- **Subject CPU s** is `user_cpu_seconds` plus `system_cpu_seconds`.
- **Peak RSS** is `outcome.max_rss_kb`: the subject invocation's peak resident
  set as the kernel recorded it
  ([`benchmark/docs/model.md`](benchmark/docs/model.md#a-memory-figure-is-a-figure-of-one-invocation-above-a-floor)).
  It may not cover child processes, and it sits on a sampled floor, 52,960 to
  54,724 KiB across the December rows, so a figure at that floor shows only
  that the subject stayed near it.
- **Grade** is the replay server's grade of its own work against its
  deadlines. It says nothing about whether the tool succeeded.
- **`wall_seconds`** is each attempt's recorded subject wall time, rounded to
  0.1 s. It is a property of that attempt under its own image, fixture,
  deadlines and allocation; the releases' ceilings permit no comparison by it,
  within a tool or across tools, and none is made here.
- Tools are in the releases' canonical order, alphabetical, which is not an
  order by any measure.

#### FourCast, 2 subject vCPUs (`2026-12-functional-screen`)

| tool | configuration | attempt | rows / expected | requests: total (page / delimiter / pivot) | × minimum | subject CPU s | peak RSS KiB | grade | `wall_seconds` |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | ---: |
| aws-cli | s3api-v2-text, serial | `aws-cli.33f3194f1d58.s1` | 4,081,170 / 4,081,170 | 4,082 (4,082 / 0 / 0) | ×1.00 | 416.30 | 86,380 | TIMING_VALID | 767.4 |
| Daft | glob-jsonl, width 8 | `daft.b27d791aa664.s1` | 4,081,170 / 4,081,170 | 5,209 (4,536 / 673 / 0) | ×1.28 | 43.40 | 865,084 | TIMING_VALID | 364.6 |
| DataChain | list-storage-tsv, `range_listing` on | `datachain.74de785c6be6.s1` | 4,081,170 / 4,081,170 | 5,273 (5,270 / 1 / 2) | ×1.29 | 84.17 | 155,860 | INSUFFICIENT_EVIDENCE | 45.3 |
| minio-mc | recursive-json, serial | `minio-mc.188f3ca76fb1.s1` | 4,081,170 / 4,081,170 | 4,082 (4,082 / 0 / 0) | ×1.00 | 144.70 | 53,584 | TIMING_VALID | 473.8 |
| obstore | stream-jsonl, serial | `obstore.98f710ec3615.s1` | 4,081,170 / 4,081,170 | 4,082 (4,082 / 0 / 0) | ×1.00 | 32.20 | 53,516 | TIMING_VALID | 382.8 |
| ps3 | list, prefix count 500 | `ps3.10584f53708d.s1` | 4,081,170 / 4,081,170 | 18,372 (18,371 / 0 / 0) | ×4.50 | 131.95 | 123,960 | TIMING_VALID | 370.3 |
| ps3 | list, prefix count 5000, replacement | `ps3.0b5e4e28d5ae.s2` | — / 4,081,170 | 502,469 (502,486 / 0 / 0) | partial | 456.88 | 227,544 | PRESSURE_DEGRADED | 1,800.0 |
| ps3 | list, prefix count 5000, revisit at a 7,200 s limit | `ps3.e6de221da23e.s1` | 4,081,170 / 4,081,170 | 666,667 (666,666 / 0 / 0) | ×163.32 | 686.65 | 1,934,952 | PRESSURE_DEGRADED | 2,568.1 |
| rclone | recursive-walk, width 8 | `rclone.83e61925433d.s1` | 4,081,170 / 4,081,170 | 7,684 (0 / 7,684 / 0) | ×1.88 | 134.42 | 130,912 | TIMING_VALID | 81.2 |
| rclone | recursive-fastlist, serial | `rclone.31f17338721a.s1` | 4,081,170 / 4,081,170 | 4,082 (4,082 / 0 / 0) | ×1.00 | 99.72 | 78,932 | TIMING_VALID | 434.9 |
| s3-fast-list | list, serial | `s3-fast-list.a0096d44a5ba.s1` | 4,081,170 / 4,081,170 | 4,082 (4,082 / 0 / 0) | ×1.00 | 831.88 | 795,224 | TIMING_VALID | 430.1 |
| s3kor | list, serial | `s3kor.e51a39b221c9.s1` | 4,081,170 / 4,081,170 | 4,082 (4,082 / 0 / 0) | ×1.00 | 82.95 | 53,936 | TIMING_VALID | 420.5 |
| s3p | ls-raw, width 100 | `s3p.eb6e7222bc60.s1` | 4,081,170 / 4,081,170 | 6,708 (6,708 / 0 / 0) | ×1.64 | 138.45 | 269,496 | TIMING_VALID | 123.8 |
| s5cmd | recursive-with-dirs, serial | `s5cmd.0e182c90f9cf.s1` | 4,081,170 / 4,081,170 | 4,082 (4,082 / 0 / 0) | ×1.00 | 150.87 | 53,900 | TIMING_VALID | 462.8 |
| s7cmd | recursive-tsv-nosort, width 64, depth 2 | `s7cmd.f47bf138c161.s1` | 4,081,170 / 4,081,170 | 7,163 (3,870 / 3,293 / 0) | ×1.75 | 34.35 | 53,608 | CAPACITY_FAILED | 244.7 |
| Swath | list-tsv, width 64 | `swath.2acf57b2d50a.s1` | 4,081,170 / 4,081,170 | 5,512 (4,894 / 617 / 1) | ×1.35 | 13.86 | 1,126,144 | INSUFFICIENT_EVIDENCE | 10.4 |

The serial chains (rclone's fast-list among them) and DataChain's
`range_listing` off modes ran on an `n4-highcpu-4` box with a 2 GiB subject ceiling; every other
replay row in the screen had an 8 GiB ceiling. ps3's first prefix-count 5000
attempt, `ps3.0b5e4e28d5ae.s1`, has no bound evidence. Each completed ps3
attempt's request total is one above its page count, and the replacement's
page count exceeds its total; the screen report leaves both unexplained.

#### NARA, 2 subject vCPUs (`2026-12-functional-screen`)

| tool | configuration | attempt | rows / expected | requests: total (page / delimiter / pivot) | × minimum | subject CPU s | peak RSS KiB | grade | `wall_seconds` |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | ---: |
| Daft | glob-jsonl, width 8 | `daft.0f81b7ab0de8.s1` | 13,540,306 / 13,540,306 | 14,052 (13,456 / 596 / 0) | ×1.04 | 158.36 | 2,215,932 | TIMING_VALID | 646.4 |
| DataChain | list-storage-tsv, `range_listing` on | `datachain.6ea4a3a203a0.s1` | 13,540,306 / 13,540,306 | 15,699 (15,696 / 1 / 2) | ×1.16 | 258.00 | 145,396 | TIMING_VALID | 137.6 |
| ps3 | list, prefix count 500 | `ps3.34539fc09381.s1` | 13,540,310 / 13,540,310 | 96,370 (96,369 / 0 / 0) | ×7.12 | 497.17 | 1,837,588 | TIMING_VALID | 753.7 |
| rclone | recursive-walk, width 8 | `rclone.4c5873f81674.s1` | — / 13,540,306 | 279,263 (0 / 279,271 / 0) | partial | 253.10 | 169,552 | TIMING_VALID | 1,800.0 |
| rclone | recursive-walk, width 8, revisit at a 5,400 s limit | `rclone.25c8b8362867.s1` | 13,540,306 / 13,540,306 | 482,313 (0 / 482,313 / 0) | ×35.62 | 538.39 | 170,380 | TIMING_VALID | 3,115.1 |
| rclone | recursive-walk, width 64 | `rclone.be6a4c234f71.s1` | 13,540,306 / 13,540,306 | 482,313 (0 / 482,313 / 0) | ×35.62 | 443.35 | 187,392 | TIMING_VALID | 394.0 |
| s3p | ls-raw, width 100 | `s3p.f65153832eb5.s1` | 13,540,310 / 13,540,310 | 26,216 (26,216 / 0 / 0) | ×1.94 | 451.99 | 249,988 | TIMING_VALID | 397.8 |
| s7cmd | recursive-tsv-nosort, width 64, depth 2 | `s7cmd.13d9eeb44e9a.s1` | 13,540,310 / 13,540,310 | 252,575 (252,100 / 475 / 0) | ×18.65 | 146.43 | 264,656 | CAPACITY_FAILED | 353.5 |
| s7cmd | recursive-tsv-nosort, width 64, depth 4 | `s7cmd.89d899bd1301.s1` | 13,540,310 / 13,540,310 | 482,313 (0 / 482,313 / 0) | ×35.62 | 217.72 | 340,580 | PRESSURE_DEGRADED | 402.9 |
| Swath | list-tsv, width 64 | `swath.8e11eb1e0c13.s1` | 13,540,310 / 13,540,310 | 14,404 (14,327 / 64 / 13) | ×1.06 | 44.72 | 1,445,376 | INSUFFICIENT_EVIDENCE | 30.1 |

rclone's width-8 walk reached its 1,800 s timeout on a `TIMING_VALID`
attempt, so the screen counts it as the tool's result; the screen report
shows that limit was below the walk's least possible time on this fixture
(482,313 requests at a 50 ms deadline, eight in flight: 3,014.5 s), and the
revisit under a longer limit completed. Its timed-out attempt's per-shape
count exceeds its total, also unexplained.

#### NARA, 8 subject vCPUs (`2026-12-nara-timed`)

Three measurements per configuration, blocks 1 / 2 / 3, every one `CALIBRATED`
and `TIMING_VALID`, on a 64-vCPU host with a 16 GiB subject ceiling and a
16 vCPU replay server. The median and range are the stage's registered
description of each configuration's three `wall_seconds`; each line describes
one configuration, and the release compares none with another.

| tool | configuration | attempts | rows / expected | requests, blocks 1 / 2 / 3 | × minimum | subject CPU s | peak RSS KiB | `wall_seconds` | median (range) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Daft | glob-jsonl, width 8 | `daft.2517619b61a1.s1`–`.s3` | 13,540,306 / 13,540,306 | 14,052 / 14,052 / 14,052 | ×1.04 | 143.73 / 134.17 / 135.85 | 2,249,656 / 2,238,104 / 2,222,592 | 614.0 / 612.2 / 613.2 | 613.201460 (612.222056 – 614.017506) |
| DataChain | list-storage-tsv, `range_listing` on | `datachain.49c913ada219.s1`–`.s3` | 13,540,306 / 13,540,306 | 15,421 / 15,496 / 15,540 | ×1.14–1.15 | 168.07 / 151.80 / 169.56 | 146,176 / 141,564 / 148,736 | 60.4 / 54.8 / 59.6 | 59.630262 (54.831798 – 60.439438) |
| ps3 | list, prefix count 500 | `ps3.57d25bb903a3.s1`–`.s3` | 13,540,310 / 13,540,310 | 96,575 / 97,417 / 97,487 | ×7.13–7.20 | 530.41 / 446.24 / 461.20 | 1,292,764 / 1,291,156 / 1,290,836 | 636.7 / 590.9 / 657.5 | 636.692821 (590.852201 – 657.523509) |
| s3p | ls-raw, width 100 | `s3p.99961d31e0a9.s1`–`.s3` | 13,540,310 / 13,540,310 | 26,216 / 26,216 / 26,216 | ×1.94 | 328.52 / 373.39 / 368.26 | 240,668 / 239,904 / 242,972 | 276.2 / 311.8 / 308.2 | 308.238750 (276.224969 – 311.838564) |
| s7cmd | recursive-tsv-nosort, width 64, depth 2 | `s7cmd.7c090b86e151.s1`–`.s3` | 13,540,310 / 13,540,310 | 252,575 / 252,575 / 252,575 | ×18.65 | 183.17 / 169.20 / 171.54 | 263,344 / 271,324 / 297,672 | 346.5 / 346.6 / 346.9 | 346.557291 (346.528302 – 346.858691) |
| Swath | list-tsv, width 16 | `swath.af9f61eb2eda.s1`–`.s3` | 13,540,310 / 13,540,310 | 13,807 / 13,818 / 13,787 | ×1.02 | 30.02 / 30.24 / 31.37 | 2,172,060 / 2,147,188 / 2,148,668 | 78.0 / 78.3 / 78.2 | 78.153866 (77.995246 – 78.332900) |

Swath runs at width 16 here, not its default 64, by the stage's admission
rule: its default's NARA screen attempt could not be graded. Swath at width
64 ran four times as diagnostics. **Each completed with the staged count;
each is ungraded, `INSUFFICIENT_EVIDENCE`, with two resource samples where the
gate requires five** (the count is from the measurement record's grading
extract, not the rows). Their raw `wall_seconds` are recorded fields only:

| Swath width 64 | attempt | server vCPU | rows / expected | requests | subject CPU s | peak RSS KiB | grade | `wall_seconds`, raw, ungraded |
| --- | --- | ---: | --- | ---: | ---: | ---: | --- | ---: |
| candidate, after block 1 | `swath.824f0d8c3ba3.s1` | 16 | 13,540,310 / 13,540,310 | 14,439 | 37.18 | 2,230,016 | INSUFFICIENT_EVIDENCE | 27.0 |
| candidate, after block 2 | `swath.824f0d8c3ba3.s2` | 16 | 13,540,310 / 13,540,310 | 14,408 | 37.39 | 2,271,740 | INSUFFICIENT_EVIDENCE | 26.5 |
| candidate, after block 3 | `swath.824f0d8c3ba3.s3` | 16 | 13,540,310 / 13,540,310 | 14,421 | 36.48 | 2,270,720 | INSUFFICIENT_EVIDENCE | 26.8 |
| control | `swath.6f1734f3b26d.s1` | 48 | 13,540,310 / 13,540,310 | 14,404 | 37.51 | 2,277,376 | INSUFFICIENT_EVIDENCE | 27.0 |

Every ps3 attempt of this stage recorded one 4xx answer, which the
[measurement record](receipts/nara-timed-measurement-20261217/RECORD.md)
leaves unexplained.

#### Flat, 2 subject vCPUs (`2026-12-functional-screen`)

| tool | configuration | attempt | rows / expected | requests: total (page / delimiter / pivot) | × minimum | subject CPU s | peak RSS KiB | grade | `wall_seconds` |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | ---: |
| Daft | glob-jsonl, width 8 | `daft.f92a0a6ac942.s1` | 13,868,442 / 13,868,442 | 13,869 (0 / 13,869 / 0) | ×1.00 | 132.86 | 2,907,884 | TIMING_VALID | 1,345.1 |
| DataChain | list-storage-tsv, `range_listing` on | `datachain.d2bece0e8879.s1` | 13,868,442 / 13,868,442 | 14,429 (14,426 / 1 / 2) | ×1.04 | 196.10 | 122,392 | TIMING_VALID | 107.0 |
| ps3 | list, prefix count 500 | `ps3.9f9017fe3119.s1` | 13,868,442 / 13,868,442 | 50,620 (50,619 / 0 / 0) | ×3.65 | 470.67 | 2,937,384 | TIMING_VALID | 256.7 |
| rclone | recursive-walk, width 64 | `rclone.e730bce12faf.s1` | — / 13,868,442 | 13,869 (0 / 13,869 / 0) | partial | 228.19 | 8,375,600 | TIMING_VALID | 1,428.1 |
| s3p | ls-raw, width 100 | `s3p.43e7d667dda5.s1` | 13,868,442 / 13,868,442 | 19,940 (19,940 / 0 / 0) | ×1.44 | 316.76 | 248,292 | TIMING_VALID | 280.3 |
| s7cmd | recursive-tsv-nosort, width 64, depth 2 | `s7cmd.f0e29f24ea95.s1` | 13,868,442 / 13,868,442 | 13,869 (0 / 13,869 / 0) | ×1.00 | 80.72 | 54,040 | TIMING_VALID | 1,293.9 |
| Swath | list-tsv, width 64 | `swath.089535cb4e74.s1` | 13,868,442 / 13,868,442 | 14,090 (14,088 / 1 / 1) | ×1.02 | 38.10 | 1,264,444 | INSUFFICIENT_EVIDENCE | 35.7 |

rclone's walk was killed: subject exit −9, worker exit 1, no row count. The
[flat record](receipts/real-changesets-go-screen-20261216/RUNG.md) puts its
peak at 99.8 % of the 8 GiB ceiling and attributes no cause. On this fixture
a `delimiter=/` request is priced at the structure deadline, lower than the
page deadline, so the delimiter-paging modes (rclone's walk, s7cmd, Daft)
were priced less per page than the others
([known skews](docs/instrument.md#known-skews), "Priced by syntax").

#### NBM, 8 subject vCPUs (`2026-12-scale-extension`)

| tool | configuration | attempt | rows / expected | requests: total (page / delimiter / pivot) | × minimum | subject CPU s | peak RSS KiB | grade | `wall_seconds` |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | ---: |
| DataChain | list-storage-tsv, `range_listing` on | `datachain.43e98ba5f0de.s1` | 66,405,936 / 66,405,936 | 68,928 (68,919 / 1 / 8) | ×1.04 | 845.42 | 126,560 | CAPACITY_FAILED | 294.6 |
| s7cmd | recursive-tsv-nosort, width 64, depth 2 | `s7cmd.6114b2766a9d.s1` | 66,405,936 / 66,405,936 | 197,281 (140,057 / 57,224 / 0) | ×2.97 | 526.25 | 291,172 | TIMING_VALID | 246.7 |
| Swath | list-tsv, width 64 | `swath.084d2fb2af17.s1` | 66,405,936 / 66,405,936 | 66,971 (66,839 / 131 / 1) | ×1.01 | 181.52 | 2,222,592 | PRESSURE_DEGRADED | 99.9 |

One attempt each, on one allocation (subject 8 vCPU, 16 GiB ceiling; server
16 vCPU, 32 GiB). The grades are the server's, from the stage
[record](receipts/scale-extension-20261217/RECORD.md)'s grading extract:
DataChain's one structure probe overran its deadline, so that shape's
overruns were 100 % (`CAPACITY_FAILED`); 2 of Swath's 131 structure probes
overran (`PRESSURE_DEGRADED`); 2 of s7cmd's 57,224 did (`TIMING_VALID`). The
NBM fixture is Java-era Parquet parts read by the Go server's legacy reader;
these are the first committed attempts to serve it on a Go server, and
nothing here qualifies that reader.

#### Blockchain (three releases, three allocations)

The rows of different releases are not compared with each other. The
screen's rows ran on a different server image from the later ones, and the
subject and server vCPUs were 2 and 4 in the screen, 8 and 16 in the later
stages' candidate allocation, and 8 and 48 in the blockchain stage's two
control attempts.

At 2 subject vCPUs, the post-selection diagnostic (`2026-12-functional-screen`):

| tool | configuration | attempt | rows / expected | requests: total (page / delimiter / pivot) | × minimum | subject CPU s | peak RSS KiB | grade | `wall_seconds` |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | ---: |
| s3p | ls-raw, width 100 | `s3p.38cc6330df3c.s1` | 143,008,674 / 143,008,674 | 271,952 (271,952 / 0 / 0) | ×1.90 | 6,890.75 | 349,100 | TIMING_VALID | 5,600.8 |
| s7cmd | recursive-tsv-nosort, width 64, depth 2 | `s7cmd.66ceb4eaabe2.s1` | 143,008,674 / 143,008,674 | 143,040 (143,030 / 10 / 0) | ×1.00 | 1,282.84 | 57,464 | TIMING_VALID | 7,294.8 |

At 8 subject vCPUs, the blockchain stage (`2026-12-blockchain-diagnostics`).
**One of its three registered measurement blocks ran, so no elapsed-time
result and no median is published for either tool.** The calibration
candidate and control are diagnostics; the block-1 rows are single runs.

| tool | configuration | attempt | rows / expected | requests: total (page / delimiter / pivot) | × minimum | subject CPU s | peak RSS KiB | grade | `wall_seconds` |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | ---: |
| DataChain | list-storage-tsv, `range_listing` on; calibration candidate | `datachain.741c9dbedbd5.s1` | 143,008,665 / 143,008,665 | 146,236 (146,227 / 1 / 8) | ×1.02 | 1,815.94 | 136,452 | TIMING_VALID | 598.6 |
| DataChain | the same; calibration control | `datachain.10812c7a2aee.s1` | 143,008,665 / 143,008,665 | 146,475 (146,466 / 1 / 8) | ×1.02 | 1,931.00 | 134,204 | TIMING_VALID | 645.2 |
| DataChain | the same; block 1 | `datachain.0b8ab8d7ebf6.s1` | 143,008,665 / 143,008,665 | 146,450 (146,441 / 1 / 8) | ×1.02 | 1,954.88 | 135,936 | TIMING_VALID | 648.1 |
| Swath | list-tsv, width 64; calibration candidate | `swath.2e2c8875337c.s1` | 143,008,674 / 143,008,674 | 146,450 (145,323 / 1,117 / 10) | ×1.02 | 456.08 | 2,248,720 | TIMING_VALID | 263.8 |
| Swath | the same; calibration control | `swath.624889baeab3.s1` | 143,008,674 / 143,008,674 | 146,457 (145,369 / 1,071 / 17) | ×1.02 | 410.19 | 2,243,868 | TIMING_VALID | 244.4 |
| Swath | the same; block 1 | `swath.0e3c76073a6c.s1` | 143,008,674 / 143,008,674 | 146,438 (145,284 / 1,137 / 17) | ×1.02 | 447.56 | 2,228,160 | TIMING_VALID | 248.9 |

At 8 subject vCPUs, a single diagnostic (`2026-12-scale-extension`):

| tool | configuration | attempt | rows / expected | requests: total (page / delimiter / pivot) | × minimum | subject CPU s | peak RSS KiB | grade | `wall_seconds` |
| --- | --- | --- | --- | --- | --- | ---: | ---: | --- | ---: |
| rclone | recursive-walk, width 64 | `rclone.b8b585c7d1a9.s1` | 143,008,665 / 143,008,665 | 295,111 (0 / 295,111 / 0) | ×2.06 | 4,458.28 | 2,442,412 | TIMING_VALID | 772.1 |

rclone's width 64 is not its documented default (8); it is the width of the
screen's NARA pass and of the 2026-09 release's completed blockchain row.

#### Live FourCast bucket, 8 subject vCPUs (`2026-12-functional-screen`)

| step | tool | configuration | attempt | rows | peak RSS KiB |
| ---: | --- | --- | --- | ---: | ---: |
| 1 | aws-cli | s3api-v2-text, serial; opening reference | `aws-cli.c1e164fa98c1.s1` | 4,081,170 | 87,844 |
| 2 | s7cmd | recursive-tsv-nosort, width 64, depth 2 | `s7cmd.d5f1ebeb2873.s1` | 4,081,170 | 54,028 |
| 3 | s3p | ls-raw, width 100, signed | `s3p.62877bf517c9.s1` | 4,081,170 | 286,184 |
| 4 | aws-cli | s3api-v2-text, serial; closing reference | `aws-cli.c1e164fa98c1.s2` | 4,081,170 | 88,104 |

Both selected configurations' counts agreed with both references. That is
all the stage shows: the release sets `live_s3_performance: false`, so this
page gives no live timing, and the listings were compared by count, not key
by key.

### Where each tool holds up and where it breaks

From the rows above and the records they cite. A mechanism is named only
where the tool's own page states it, and no row is read as proving it.

**Daft** (`glob-jsonl`; returns key and size; launcher written by the study)
completed every fixture it ran on: FourCast, NARA and flat at widths 8 and
32, and NARA three times at 8 vCPUs. Its requests by shape: 673 delimiter listings and 4,536 pages on FourCast, 596 and 13,456
on NARA, and on flat 13,869 delimiter listings and nothing else. Its recorded
peak RSS was 865,084 KiB on FourCast, 2,215,932 KiB on NARA and 2,907,884 KiB
on flat at width 8 (`daft.f92a0a6ac942.s1`), which the screen report puts at
34.7 % of the 8 GiB ceiling, above the 27.1 % its rule 2 had projected from
NARA; at 8 vCPUs on NARA it was 2,222,592 to 2,249,656 KiB. Its
[mechanism page](tools/daft/docs/mechanism.md#the-walk) states that a flat
root is paged with `delimiter=/` as one chain and held whole before its first
row is emitted (claim `flat-namespace-buffered`).

**DataChain** (`list-storage-tsv`, `range_listing` on; key, size, ETag and
mtime; launcher written by the study) completed every fixture it ran on, at
both allocations: FourCast, NARA and flat in the screen, NARA three times,
NBM, and blockchain three times. Its requests stayed close to the minimum
page count on each: 5,273 on FourCast (×1.29), 15,699 on NARA (×1.16), 14,429
on flat (×1.04), 68,928 on NBM (×1.04) and 146,236 to 146,475 on blockchain
(×1.02), with one delimiter request per run. Its counts are the staged count
less the keys ending in `/`: 13,540,306 on NARA and 143,008,665 on
blockchain. Its recorded peak RSS was between 122,392 and 155,860 KiB in the
screen (this mode, `range_listing` on) and between 126,560 and 148,736 KiB in
the 8-vCPU attempts above; its
[mechanism page](tools/datachain/docs/mechanism.md#concurrency) states that it
can hand page fetches to child processes, which that figure may not cover.
Subject CPU seconds were 845.42 on NBM and 1,815.94 to 1,954.88 on
blockchain. Its NBM attempt completed with a `CAPACITY_FAILED` grade, from
its single structure probe overrunning on the server.

**ps3** (`list`, prefix count 500; key, size and mtime) completed FourCast,
NARA and flat, and NARA three times at 8 vCPUs. Its request multiple moved
with the fixture: ×4.50 on FourCast (18,372), ×7.12 on NARA (96,370) and
×3.65 on flat (50,620), and the same configuration's three NARA measurements
answered 96,575, 97,417 and 97,487. Its recorded peak RSS was 123,960 KiB on
FourCast, 1,837,588 KiB on NARA and 2,937,384 KiB on flat, the largest among
the flat fixture's completed rows (`ps3.9f9017fe3119.s1`), and 1,290,836 to
1,292,764 KiB in the NARA measurements. At prefix count 5000 on FourCast its
cell is unresolved: the first attempt has no bound evidence, the replacement
timed out at 1,800 s on a pressure-graded attempt after 502,469 requests, and
a revisit under a 7,200 s limit completed with 666,667 requests (×163.32) and
a peak of 1,934,952 KiB, which leaves the cell unresolved as registered. Its
[mechanism page](tools/ps3/docs/mechanism.md) states that it discovers
prefixes by listing each candidate one character longer, over a fixed
81-character alphabet.

**rclone** (`recursive-walk`; key, size, mtime and storage class) completed
FourCast at widths 8 and 64, NARA at width 64 with 482,313 delimiter
listings (×35.62), and blockchain at width 64 and 8 vCPUs with 295,111
delimiter listings (×2.06), 4,458.28 CPU seconds and a peak of 2,442,412 KiB. It broke twice.
On flat at width 64 it was killed (exit −9) in an attempt in which the server
answered 13,869 requests, the fixture's minimum page count, with a recorded
peak of 8,375,600 KiB, 99.8 % of the 8 GiB ceiling; the release attributes no
cause. On NARA at width 8 it timed out at
1,800 s, a limit below the least time the walk could take there, and under a
5,400 s limit the same walk completed with the same 482,313 requests. Its
counts leave out zero-byte keys ending in `/`, four on NARA and nine on
blockchain. Its serial fast-list mode ran on FourCast only.

**s3p** (`ls-raw`, width 100; all five fields; its adapter fixes the Node heap
ceiling at 75 % of the container) completed every fixture it ran on: FourCast,
NARA and flat at widths 16 and 100, blockchain at width 100 and 2 vCPUs with
143,008,674 rows, NARA three times at 8 vCPUs, and the live bucket. Its
request multiple was ×1.64 on FourCast, ×1.94 on NARA, ×1.44 on flat and ×1.90
on blockchain, the same count at both widths on each screen fixture and in
all three NARA measurements. Its
[mechanism page](tools/s3p/docs/mechanism.md) states that it bisects key
ranges at computed midpoint keys, with two listings per range node (claim
`two-lists-per-node`). Its recorded peak RSS ran from 200,388 KiB to 349,100
KiB in the screen and 239,904 to 242,972 KiB in the NARA measurements; on
blockchain its subject CPU seconds were 6,890.75.

**s7cmd** (`recursive-tsv-nosort`, width 64, depth 2; all five fields; a
15,000 ms connect timeout and a descriptor limit no other subject gets)
completed every fixture it ran on: FourCast, NARA and flat in three
configurations, NARA three times at 8 vCPUs, NBM, blockchain at 2 vCPUs, and
the live bucket. Its
[mechanism page](tools/s7cmd/docs/mechanism.md#parallel-discovery-and-flat-drain)
states that it lists with `delimiter=/` down to depth 2 and then scans each
deeper prefix serially without one (claim `parallel-path-algorithm`), and its
request counts move with each fixture's tree: 3,293 delimiter listings and
3,870 pages on FourCast (×1.75), 475 and 252,100 on NARA (×18.65), 57,224 and
140,057 on NBM (×2.97), 10 and 143,030 on blockchain (×1.00), and on flat one
chain of 13,869 delimiter listings at the root (×1.00). At depth 4 on NARA it
made 482,313 delimiter listings (×35.62). On blockchain the fixture audit
models 37 leaf scans, two of which hold 71,020 and 70,716 of the 143,030
pages, and the screen report records that the counts matched the plan's
expectation exactly. Its recorded peak RSS sat at the worker's floor on
FourCast and flat, close to it on blockchain (57,464 KiB), and was 264,656
KiB on NARA, 291,172 KiB on NBM and 263,344 to 297,672 KiB in the NARA
measurements. Its rung attempts
at the selected configuration on FourCast and NARA were graded
`CAPACITY_FAILED`, a reading of the server's own overruns; each completed with
the staged count.

**Swath** (`list-tsv`, width 64 by default; all five fields) completed every
fixture it ran on: FourCast, NARA and flat at widths 16 and 64, NARA three
times at width 16 and four more at width 64, NBM, and blockchain three times
at 8 vCPUs. Its requests stayed close to the minimum page count: ×1.35 on
FourCast at width 64 (617 delimiter requests), ×1.06 on NARA, ×1.02 on flat,
×1.02 in the NARA measurements, ×1.01 on NBM and ×1.02 on blockchain, where
it sent 1,071 to 1,137 delimiter requests per run. Its recorded peak RSS was
1,126,144 KiB on FourCast, 1,445,376 KiB on NARA and 1,264,444 KiB on flat in
the screen, and between 2,147,188 and 2,277,376 KiB in the 8-vCPU attempts
above; on NBM, 2,222,592 KiB against s7cmd's 291,172 and DataChain's 126,560
in the same release and allocation. Its
[mechanism page](tools/swath/docs/mechanism.md#ordering-memory-and-spill)
states that every writing output passes through an order stage that buffers
rows, with a budget set from detected memory (claims
`all-outputs-through-order-stage`, `sort-buffer-default`). Subject CPU
seconds were 30.02 to 31.37 in the NARA measurements, 181.52 on NBM and
410.19 to 456.08 on blockchain. Several of its runs recorded fewer than the
five resource samples the server's gate needs and are ungraded
(`INSUFFICIENT_EVIDENCE`), including the screen's width-64 rows on all three
fixtures; its NBM attempt was `PRESSURE_DEGRADED`. Swath v0.6.0 caps a bounded range's structure probe at
two folder levels, a constant its source attributes to the FourCast bucket,
and no cell compensates for it (the screen's disclosure
`swath-fourcast-tuned-constant`).

**The serial chains and the assisted modes** ran on FourCast only, by the
screen's rules. aws-cli, minio-mc, obstore, s3kor, rclone's fast-list,
s3-fast-list's `list` and s5cmd's `recursive-with-dirs` each completed with
4,081,170 rows in 4,082 requests (×1.00), on a 2 GiB subject ceiling. Their
recorded peak RSS ran from the worker's floor (minio-mc, obstore, s3kor,
s5cmd) to 795,224 KiB (s3-fast-list), and their subject CPU seconds from
32.20 (obstore) to 831.88 (s3-fast-list). s3-fast-list's two hinted modes
(4,288 requests) and s5cmd's two fan-out modes (4,539) listed ranges the
harness supplied. aws-cli also listed the live bucket twice as the stage's
reference, 4,081,170 rows each time.

### What may and may not be read from this

- **The ceilings.** All four December releases are diagnostic: no ranking,
  no calibrated benchmark, nothing about performance on live S3, and no
  comparison of attempts by wall time or by any rate derived from it. The
  NARA measurements are calibrated rows, but their release still forbids
  comparing them; its medians describe each configuration on its own.
  Completion, counts, request counts, CPU seconds and peak RSS are recorded
  per attempt and are stated here as recorded.
- **Replay is not S3.** Each request shape has one fixed deadline per
  fixture, with no tail, no throttling and no rise under load; a
  `delimiter=/` page on a flat namespace is priced at the structure deadline;
  the server and the subject share one disk
  ([how the instrument works](docs/instrument.md#known-skews)).
- **The grades are the server's.** A grade reads the server's own work
  against its deadlines, not the tool and not what a client saw, and a run
  shorter than five ten-second resource samples is not graded at all. On NBM
  the gate graded DataChain `CAPACITY_FAILED` for its single structure probe
  and Swath `PRESSURE_DEGRADED` for 2 of its 131 structure probes, on a
  reader no attempt has qualified.
- **Mostly single runs.** Each screen cell ran once (one replacement, ten
  controls and revisits), each scale-extension cell once, and each
  blockchain-stage arm once. The NARA stage's three runs per configuration
  describe; they estimate no variance.
- **Different allocations.** The screen's subject had 2 vCPUs and an 8 GiB
  ceiling (2 GiB for the serial chains and DataChain's `range_listing` off
  modes); the NARA, blockchain and NBM stages
  gave it 8 vCPUs and 16 GiB on a larger host; the live stage 8 vCPUs. Two
  server images served the rows. No row of one release is compared here with
  a row of another.
- **Unequal products.** s3p, s7cmd and Swath return all five contract fields
  (key, size, ETag, mtime, storage class); DataChain omits storage class;
  rclone's walk returns key, size, mtime and storage class; ps3 key, size and
  mtime; Daft key and size. Wall seconds and CPU seconds include each tool's
  own output work.
- **Counts, not keys.** Every count is cardinality against an expected
  count; no listing was verified key by key.
- **Unequal setup.** The study chose every configuration; only s7cmd got a
  second discovery depth; s7cmd's connect timeout and descriptor limit, s3p's
  heap ceiling, the launchers around Daft, DataChain and obstore, and Swath's
  FourCast-tuned constant are each disclosed in the release manifests. The
  blockchain stage's two tools were chosen by a rule written with the NARA
  stage's results known.
- **Not comparable with September.** The 2026-09 release ran on the
  Java-era replay server with Swath's Java implementation and other tool
  versions; its rows and the December rows are not comparable, and this page
  does not compare them.
- **Who runs this.** Varve maintains the study and builds Swath.

### Drill down

- The release reports, each with every row, setup and disclosure:
  [2026-12-functional-screen](results/2026-12-functional-screen/REPORT.md),
  [2026-12-nara-timed](results/2026-12-nara-timed/REPORT.md),
  [2026-12-blockchain-diagnostics](results/2026-12-blockchain-diagnostics/REPORT.md),
  [2026-12-scale-extension](results/2026-12-scale-extension/REPORT.md), and
  for the historical section below
  [2026-09-scale-diagnostics](results/2026-09-scale-diagnostics/REPORT.md).
- The tool pages, one per tool, with how each lists and how the study ran it:
  [`tools/`](tools/README.md). Their release sections still describe the
  2026-09 standing; for December, a tool's rows are the tables above and its
  releases' reports.
- [How the instrument works](docs/instrument.md) and
  [the measurement plan with its dated changes](docs/methodology.md).

## September 2026: Java-era scale diagnostics (historical)

The `2026-09-scale-diagnostics` release's summary, kept as it was published.
It ran on the Java-era replay server, with other tool versions and Swath's
Java implementation; nothing in it is compared with the December section
above, and its wording is bounded by its own release's ceiling.

Every Swath figure in this section is the **Java implementation** of Swath
(0.3.2 and earlier builds), the only one that ran in that release. Swath has
since been rewritten in Go; nothing in this section describes the Go
implementation. The Java capsule is kept at
[`tools/swath-java/`](tools/swath-java/README.md) as the record behind these rows.

### A billion objects in four minutes, ten billion in twenty

On 2026-09-03 we pointed Swath 0.3.2 at five large public buckets, one run
each, from one 64-vCPU VM in GCP `us-east1`, writing compressed TSV to the
VM's disk. It returned 1.07 billion rows from `sentinel-cogs` in 3 minutes 44
seconds and 10.29 billion rows from `elevation-tiles-prod` in 18 minutes 45
seconds. Those times are the whole process, from start to exit, with the
output on disk. Nothing here is a comparison: no other tool ran on live S3,
and no reference count exists for a public bucket that keeps changing, so
each count is what the run returned.

| bucket | rows returned | process wall | time per billion rows | peak RSS | attempt |
| --- | ---: | ---: | ---: | ---: | --- |
| `elevation-tiles-prod` | 10,293,380,300 | 18 m 45 s | 1 m 49 s | 11.9 GB | `swath.52ab9213be7b.s1` |
| `usgs-lidar-public` | 1,950,065,411 | 6 m 42 s | 3 m 26 s | 12.3 GB | `swath.2e269c9f9dd4.s1` |
| `its-live-data` | 1,917,546,508 | 6 m 13 s | 3 m 14 s | 13.0 GB | `swath.693fc5f2ffbf.s1` |
| `sentinel-cogs` | 1,068,996,570 | 3 m 44 s | 3 m 29 s | 13.3 GB | `swath.9dcd956bbc5c.s1` |
| `janelia-cosem-datasets` | 959,831,933 | 2 m 58 s | 3 m 06 s | 9.6 GB | `swath.29b5a8610a12.s1` |

All five: Swath 0.3.2, one `n4-highcpu-64`, 2,048 requests in flight
allowed, 32 writer lanes, TSV + zstd, one run each. Memory stays around 10 to
13 GB whatever the bucket size because Swath streams its output.

What to read into it, and what not to:

- **The flat bucket differs in shape.** `elevation-tiles-prod` has ten
  billion keys in one flat namespace, so every request returns a full page
  and there is no directory structure to probe. Its single run came in under
  two minutes per billion, and the hierarchical buckets' single runs at three
  to three and a half; one run per bucket says nothing about another bucket.
- **Why 0.3.2 is faster than the day before.** The same five buckets on
  Swath 0.3.1, same machine, took 1.35 to 4.4 times longer (the ten-billion
  run: 1 hour 22 minutes). Swath 0.3.2 fixes a wakeup storm in the pipeline
  channel that hands pages from the fetch workers to the writer, which had
  kept most workers idle behind the sink; the fix is upstream #206 and #209,
  and the report shows the before-and-after pairs.
- **Single runs.** Every row is one run on one day. Where we repeated a shape
  we show the spread: the 32-vCPU, 16-writer `sentinel-cogs` run that
  headlined the previous version of this page (1.07 billion in 5 m 41 s on
  0.3.1) was repeated three times on 0.3.2 the same day and came in between
  4 m 53 s and 5 m 56 s, around the old figure. At that smaller shape the
  fix is inside run-to-run variance; the gains above are at 64 vCPU.
- **One tool, one region, public internet.** All runs read a `us-west-2` or
  `us-east-1` bucket from GCP `us-east1`, unsigned. Several of the 0.3.2 runs
  on different buckets ran at the same time from the same project; the
  report discloses which.

Every live run, including the earlier 0.3.0 and 0.3.1 ones, is in the
[report](results/2026-09-scale-diagnostics/REPORT.md#swath-on-live-s3).

### What we did

Ten tools were pinned by image digest and driven through versions of one
harness against **replay fixtures**: staged copies of real buckets' key
listings, served back by a local server that imitates S3's `ListObjectsV2`
with a fixed per-request latency taken from the real bucket. Fixtures rose
from 4.08 million objects to 143 million. A separate, smaller set of runs went
against live S3.

The release combines several diagnostic campaigns run over one week while the
harness, the replay server and Swath were evolving. Every attempt pins its
exact tool, image, fixture and replay identities; rows from different
campaigns are not comparable merely because they share a release.

The question was not "which tool is fastest". This release cannot answer that.
It asks: **what could each listing approach complete in the campaigns we ran,
what happened at the largest fixture we attempted, and why did we or did we
not carry it further?**

A few terms: a *rung* is one fixture size; an *arm* is one tool in one
configuration on one rung; *c64* means 64 requests in flight; *fan-out* is a
tool splitting the listing across prefixes; *cut-points* are keyspace
boundaries handed to a tool that cannot find its own; *RSS* is resident
memory.

### What we found

Eleven tools were researched, counting Swath's Java implementation. Ten have attempts in this release; s4cmd lists
through the legacy v1 API, which the replay server does not serve, and needs
credentials on live S3. Ten tools completed the 4.08-million-object rung. Four
were taken to 143 million. Where a tool was not taken further, that was a
study decision with a stated reason, not a measured limit of the tool.

The tools split into four strategies, and the strategy predicts the wall
better than the tool does: **serial** pagination follows one continuation
chain; **prefix discovery** fans out across `/`-separated directories;
**speculative range splitting** invents keyspace boundaries and lists the
ranges in parallel; **supplied partitions** list ranges someone else
provides. Swath is range splitting that keeps re-splitting while it runs.

| tool | strategy | largest fixture attempted | what happened there | why no larger fixture was scheduled |
| --- | --- | ---: | --- | --- |
| aws-cli, minio-mc, s3kor | serial | 4.08M | Completed; count matched (three of s3kor's nine rows returned one row more) | One page at a time; the tool has no listing-parallelism control |
| ps3 | speculative range splitting (character expansion) | 4.08M | Completed at c256; the wide arm hit the 30-minute cap | 18,372 replay requests for 4,082 pages in the completed attempt (`ps3.55c79d26bce0.s1`); the wide arm had sent 469,241 when it hit the cap (`ps3.31a9e4da68b2.s1`) |
| s5cmd | supplied partitions (serial on its own) | 66.4M | Completed; count matched | No listing fan-out of its own; it ran on shard lists the harness supplied |
| s3-fast-list | supplied partitions (serial on its own) | 66.4M | One of three attempts completed, at 10.8 GiB resident; one was killed at an 8 GiB limit; one failed at 16 GiB with exit 0 | Memory; study decision |
| s7cmd | prefix discovery | 143M | Timed out at the 2-hour cap with no count | Paginates each directory serially; that one dominant directory was still draining is a runner-log diagnosis |
| s3p | speculative range splitting (bisection) | 143M | Completed, in its key-only mode; count matched | Largest fixture in the release |
| rclone | prefix discovery (walk) | 143M | Completed; nine rows short of the fixture count | Largest fixture in the release |
| Swath | adaptive range splitting | 143M | Completed; count matched | Largest fixture in the release |

Two more findings:

- **Counts are checked where a staged count exists.** For the 66.4M, 143M and
  flat fixtures the release carries the staged bundle's object count and says
  whether each run matched it. For the 4.08M, 13.5M and 56.3M fixtures no
  bundle summary was staged, so the release records what each run returned and
  never infers the fixture's count from a tool's output; where this page says
  "count matched" for those, the reference is the capture's own count from the
  study's working notes, not a release field. Either way it is count
  agreement, not key-by-key verification, and nothing is sampled.
- **A flat namespace separates the designs.** With no directories to fan out
  across, rclone's per-directory walk filled an 8 GiB memory cap and was
  killed; s7cmd's prefix discovery collapsed to one serial drain; Swath's
  range splitting completed the cell in one run whose delivered-timing grade
  is `INSUFFICIENT_EVIDENCE`, so its wall clock is a functional result, not a
  timing.

The figures live in the report beside the rows they draw, each captioned
with what it is and is not. None of them is a ranking.

### Swath on live S3

Thirty single runs of three Swath builds against seven public buckets, from
13.9 million rows to 10.3 billion, on 16-, 32- and 64-vCPU VMs; the 0.3.2 rows
of 2026-09-03 repeat the earlier shapes on the released fix for upstream #206. No other tool ran on live S3 in
this release, so nothing here compares tools. The wall clocks are whole
process, start to exit, including writing the output; the listing phase
inside each run is shorter; for the 2026-09-02 and 2026-09-03 rows it is in
the public row (`listing_seconds`, read from the retained run report), and
for the earlier rows it is a private figure the report labels as such. Two runs of
`sentinel-cogs` returned different counts because the bucket changed
between them; neither was checked against a manifest, because none exists for a
live bucket. The full ladder is
[in the report](results/2026-09-scale-diagnostics/REPORT.md#swath-on-live-s3).

### What this does not mean

- **Not a ranking, not a benchmark.** No run here is measurement-grade. The
  release's `manifest.json` says so in machine-readable form
  (`calibrated_replay_benchmark: false`).
- **The instrument has a known defect, and it slows our own tool.** The replay
  server misses its latency budget on directory-rollup requests under load.
  Swath is the tool that issues those at volume, so every Swath timing on the
  three small-directory fixtures failed the study's own timing gate. See
  [how the instrument works](docs/instrument.md).
- **Replay is not S3.** Its per-request latency is a fixed number per bucket
  with no tail, no throttling and no rise under load. An internal check from
  the study's working notes, not a release field, put it within 2 to 14% of
  what a serial client sees on the same bucket, on the slow side in Virginia.
  It flatters a client fast enough to push S3, and a few rows ran at request
  rates where live S3 would have started to. The replay server and the tool
  under test also share one VM's boot disk and page cache.
- **The setup was not equal everywhere.** Swath's fastest 143M rows ran
  against a replay server three times larger than the other tools', on a
  larger host. Its rows on the same server as the others took 209 to 284 s
  across widths, but those are an older build, so nothing separates the build
  from the server size for the fastest row. s5cmd and s3-fast-list
  ran on shards and cut-points the harness generated. The tools write
  different outputs (text, JSON, Parquet, compressed TSV), so a wall clock is
  never one common operation. The report lists every such asymmetry.
- **"Ran" and "verified" are separate facts.** Counts are checked against a
  staged fixture count where one exists, not key by key.
- **Auditable, not independently reproducible.** Every configuration, digest
  and outcome is public. The fixture bytes and the original evidence store are
  not, and the source buckets change, so the identical experiment cannot be
  rerun from this repository alone.
- **We build Swath and we run this study.** Every page says so.

### The runs behind this page

"Row" means the fact is a field of the public row; "row + log" means the
number is in the row and the explanation is a diagnosis from the runner log
or the tool's source.

| claim | attempt | source |
| --- | --- | --- |
| aws-cli, 4.08M, count matched | `aws-cli.a7d9377bd706.s1` | row |
| ps3 wide arm, 4.08M, timed out at 1,800 s | `ps3.31a9e4da68b2.s1` | row |
| s5cmd on harness shards, 66.4M, count matched | `s5cmd.962211b4b344.s1` | row |
| s3-fast-list, 66.4M, count matched, 11,347,320 KiB peak RSS | `s3-fast-list.246cf7252988.s1` | row |
| s3-fast-list killed at 8 GiB; failed at 16 GiB with exit 0 | `s3-fast-list.500509011e5c.s1`, `s3-fast-list.540930a67436.s1` | row + log |
| s7cmd, 143M, timed out at 7,200 s | `s7cmd.a9b999169187.s1` | row + log |
| s3p, 143M, count matched | `s3p.1b77f20ed931.s1` | row |
| rclone, 143M, 143,008,665 of 143,008,674 | `rclone.6319ec57665d.s1` | row |
| Swath, 143M, count matched, on a 64-vCPU replay server | `swath.be4140354dd1.s1` | row |
| Swath (older build), 143M, count matched, on the 20-vCPU replay server the other tools had | `swath.9ad793f7eea7.s1` | row |
| rclone walk killed at 8 GiB on the flat fixture | `rclone.795fbd66217b.s1` | row + log |
| s7cmd serial drain on the flat fixture | `s7cmd.97b265107a89.s1` | row + source |
| Swath on the flat fixture, `INSUFFICIENT_EVIDENCE` | `swath.666e471aac76.s1` | row |
| Swath 0.3.2, 10,293,380,300 rows returned on live S3, 1,124.7 s | `swath.52ab9213be7b.s1` | row |
| Swath 0.3.1, the same bucket, 4,907.6 s | `swath.644f4a4a175b.s1` | row |
| Swath 0.3.2 at 64 vCPU: 1.95 B in 402.3 s, 1.92 B in 372.6 s, 1.07 B in 223.6 s, 960 M in 178.1 s | `swath.2e269c9f9dd4.s1`, `swath.693fc5f2ffbf.s1`, `swath.9dcd956bbc5c.s1`, `swath.29b5a8610a12.s1` | rows |
| Swath, 1,068,477,307 rows returned on live S3, 341.4 s, and its 0.3.2 repeats at 293.1 s, 355.6 s and 337.1 s | `swath.7b028bd8c692.s1`, `swath.6bdbca2ec124.s1`, `swath.8d806cdc14d5.s1`, `swath.8d806cdc14d5.s2` | rows |
| Swath, 959,831,933 rows returned on live S3, 585.1 s | `swath.0d01af45ef74.s1` | row |
| Swath, 522,925,693 rows returned on live S3, 187.3 s | `swath.a0f1b2c053d8.s1` | row |

## The public rows

Each release directory holds `attempts.jsonl` (one object per run,
canonical), `summary.csv` (the same rows, flat), `fixtures.json`,
`manifest.json` (claim ceiling and disclosures) and its `REPORT.md`;
[`results/README.md`](results/README.md) gives the release contract and what
stays private. Check a release from a clone, with no private access:

```
uv run python -m benchmark.public_validate --release-dir results/2026-12-functional-screen
uv run python -m benchmark.public_validate --release-dir results/2026-12-nara-timed
uv run python -m benchmark.public_validate --release-dir results/2026-12-blockchain-diagnostics
uv run python -m benchmark.public_validate --release-dir results/2026-12-scale-extension
uv run python -m benchmark.public_validate --release-dir results/2026-09-scale-diagnostics
```

[How this work came together](https://sagi.org/posts/how-i-built-swath/)
tells the story behind Swath, the tool survey, the replay instrument and this
study. It provides context; result provenance is in the tables above.
