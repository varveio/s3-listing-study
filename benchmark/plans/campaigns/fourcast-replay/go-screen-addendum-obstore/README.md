# FourCast screen addendum: obstore

The [plan](noaa-nws-fourcastnetgfs-pds.yaml) beside this page adds one cell
to the first rung of the 2026-12 functional screen, for obstore, which was
registered after the rung ran. Under the methodology's addenda change it
enters through this plan of its own, and the
[rung's plan](../go-screen/noaa-nws-fourcastnetgfs-pds.yaml) keeps the bytes it
ran with. It serves the same fixture with the same deadlines, timeout, Spot
capacity, single attempt and `purpose: diagnostic`; the fixture's provenance
and checks are in [go-screen's README](../go-screen/README.md). Every other
registered tool is excluded here: the ten that ran in the rung's plan, and
s4cmd, which did not run there either. Not yet run.

| | |
| --- | --- |
| Cell | `obstore` `stream-jsonl`, unsigned, `chunk_size` at obstore's default 50 |
| Box | the serial cohort: `n4-highcpu-4`, subject 2 vCPU / 2 GiB, replay 1 vCPU / 4 GiB |
| Class | a single continuation chain (claim `list-is-one-serial-chain` in [`tools/obstore/data/claims.json`](../../../../../tools/obstore/data/claims.json)); serial, in neither selection category |
| Width | none: obstore has no width or concurrency setting, so the one mode is one cell |
| Staged count | 4,081,170, with no per-mode exclusion: the fixture holds no key obstore's path parser rewrites or refuses ([observation](../../../../../tools/obstore/receipts/observations-v0.12.1/fourcast-keys/observation.md)) |
| Accumulating | no |
| Expected requests | 4,082 worker pages, no pivot or structure probe, no HTTP error |
| Product | key, size, etag, mtime; no five-field mode |

Under the methodology's rule 3 a passing, `TIMING_VALID` first-rung attempt
is the only one this mode runs; later rungs are projected from it by
arithmetic and never become rows
([`docs/methodology.md`](../../../../../docs/methodology.md#stage-1--controlled-replay-screening)).
Locally, against this server image and two small fixtures, the mode sent
`ceil(N/1000)` requests in all for each completed listing, every one a
2xx worker page (a run pointed at a missing bucket drew one 404)
([observation](../../../../../tools/obstore/receipts/observations-v0.12.1/replay/observation.md)).
