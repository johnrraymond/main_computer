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

## BA06D4 relationship and next gate (2026-12-16)

The separate BA06D4 live disposable Hub experiment passed; see the
[lab closeout](byzantine-agent-mcel-lab.md#ba06d1d4--hub-lab-research-closeout-2026-12-16).
This does not change the LRA05B evidence classification or command behavior.
The Engineering Agent has not yet consumed that recovery mechanism in its
own qualified workload. The [BA07 Engineering Agent handoff](ba07-engineering-agent-handoff.md)
defines the next bounded documentation-workload integration and acceptance gate.
Do not report LRA05B as live Hub qualified on the strength of a separate fixture.
