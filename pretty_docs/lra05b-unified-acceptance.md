# LRA05B — Unified bounded acceptance

`python -u -m tools.lra05b_acceptance` runs the existing offline regression
suites, checks or recovers the existing local documentation review, and writes
one report under `runtime/reports/agents/LRA05B/`. No receipt paths are required.
The offline suite includes the Requester adapter's synthetic receipt tests.
An existing verified Worker result is reused, not regenerated. If no attempt
exists, `--execute-local` explicitly permits one fixed benign Worker call.
An interrupted attempt without valid evidence fails closed; it is not rerun.
Human review remains explicit; the tool does not approve results.

This is a consolidation of local acceptance and offline Requester contract
checks, not live Hub dispatch or settlement qualification. The report always
labels live Hub and settlement NOT_TESTED; no paid requests are made. No
arbitrary repository traversal, model-directed tool execution or source edits.
