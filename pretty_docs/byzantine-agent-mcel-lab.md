# Byzantine Agent — Canonical MCEL Application and Interactive Laboratory

**Status:** BA04A partial implementation of BA03 design. The canonical MCEL experimental setup and bounded offline WEC campaign/replay host now exist. The full Agent engine, real inference, Hub Lab adapter and production admission remain pending. This document governs BA-O43–O45 and BA-F24–F25; the [Operations requirements](byzantine-agent-requirements.md) remain authoritative.

## 1. One head, two hosts, one agent

```text
Experimental smoke runner                Admitted Main Computer shell
  (permission-gated setup workspace)        (ordinary authorized user)
               \                             /
                Canonical MCEL application package
                 typed observation and action ports
                                |
                  shared agent operational authority
                                |
                 mock | local | Stable Hub Lab adapter
```

Use canonical `mcel.application-package.v1`, paired `application.html` and `application.js` (`mcel.paired-html-js.v1`), with `mcel.app.json`, package-local `requirements.md`, and package tests, following the inspected Space Captain precedent. Proposed app identity: `byzantine-agent`; display title: `Byzantine Agent`. Neither is registered by this document. Use the canonical template supported by the current compiler; the observed Space Captain manifest uses template version 2.0.0. Record source and generated artifact identity in each qualification run.

Do not implement a parallel standalone HTML app with copied business logic. The host supplies shared semantic capabilities and bound ports; the app expresses state, intents, regions and their relationships. Both hosts compile and mount the same source. The experimental environment's scenario controls may surround the generated application but are not a duplicate UI or production capability. The browser never owns trust math, user identity, permission, resource accounting or persistence.

## 2. User workspace and instruments

The primary object is the current mission and its conversation, with selected result/claim/proposal as contextual inspection. The user should understand the actual reliability situation through instruments and then inspect supporting records, not read an unstructured JSON dump.

| Region | Purpose | Required readouts and interaction |
| --- | --- | --- |
| Mission header | Identity and bounds | Goal, scope, active intention, mode, budget position, lifecycle, pending work, pause/resume/cancel where authorized |
| Conversation | Primary interaction | Bounded questions, streamed or pending status if qualified, actual responses, result identity and trust state, expandable source/evidence details, correction links |
| Trust instrument | Selected result and participant | Initial/current trust, threshold marker, history line with evidence-linked changes, ring/model scope, unknown state, separate property dimensions and verifier status |
| Aggregate/context instrument | Selected conclusion | Constituent evidence, dependence groups, contradiction, current assessment, scope and RAG eligibility; no invented global confidence |
| Participant inventory | Current population | Ring, applicable trust and trend, outstanding retained results, discrepancy and review state; known versus unknown identity and evidence |
| Verification queue | Research and cost decisions | Priority and explanation, target/result, requested/actual cost, pending/checking/resolved/unknown, anomalous high-trust concern distinguished from confirmed failure |
| Evidence/knowledge inspector | Retained query/response and beliefs | Authorized exact payload view, provenance/receipt, admitted vs provisional vs withheld, relevant context and freshness, derivation and disposition |
| Authorization region | Resolve epistemic withholding | Frozen operation, human-readable command if applicable, intended effect and trust shortfall, manual/conditional/provisional/decline choices, condition status and cancel |
| Corrections/activity | Temporal accountability | Actual committed event chronology, original and current trust, previous reliance, established vs suspected correction, affected known claims, acknowledgment and outstanding work |
| Resource instrument | Economic accountability | Budget, reserved, estimated, observed, settled and unknown amounts; distinct simulated units vs actual accounting; costs linked to computation or checking |

Use shared MCEL semantic collections, contextual selection, forms, actions, readout instruments, charts/history and accessible status semantics as available. A graph or visualization must represent real data and be accompanied by legible labels; color is never the only carrier of trust status. Unknown must not render as zero or green. Use consistent shared presentation laws, theme and navigation; responsive desktop/compact views preserve primary interaction and contextual inspection. Show actual backend revision/freshness; stale views cannot authorize new effects.

## 3. Semantic contracts and shared capability census

The existing Space Captain source declares derived typed state, external read capability operations, capability-request intents, and HTML bindings. Those patterns are reusable. The following are **proposed semantic needs**, not claims that the current DSL supports each of them. BA04/BA05 shall compile proof cases and classify existing/general-gap/specialized-extension before adding code.

| Semantic need | Generic contract | Qualification |
| --- | --- | --- |
| Selected object and contextual inspection | Stable keyed selection, state-linked regions and detail projection | Selecting a result shows its actual trust/evidence; selection cannot change permissions |
| Numeric readout with uncertainty | Numeric estimate or unknown, unit, threshold, scope, historical comparison | Ring 0 reference trust 100%, Ring 3 estimate and unknown rendered distinctly |
| Historical signal/instrument | Ordered revisioned samples, event references, accessible details | Positive/negative/zero adjustments reflect committed records |
| Evidence lineage | Typed linked objects, relations and states | Shared evidence is identifiable; no display-implied independence |
| Withheld action proposal | Frozen operation object, reason, effects, independent eligibility state | Preview does not perform action; stale proposal blocked |
| Deferred conditional interaction | Typed approval form, persistent condition state and cancellation | Real backend transition, not client simulation; condition cannot silently change |
| Correction and reliance notification | Revisioned event, affected object and consumer, acknowledged state | Previous answer remains inspectable as corrected |
| Long-lived operation lifecycle | Pending/progress/result/blocked/unknown; recovery and reattachment | Actual pending work survives browser reload and restart |

Use a general MCEL extension when a missing semantic capability applies across applications. A temporary lab shim may bind a missing shared capability to exercise its intended semantic contract, with explicit shim identity, owner, source tests, runtime tests and removal condition. It cannot bypass compiler/runtime validation, directly mutate agent state, or become the production app's private framework. Specialized presentation is justified only after assessing reuse; shared semantics remain canonical. No raw DOM business logic or bespoke direct backend access in the application source.

## 4. User operations and ports

Logical port contracts; concrete method names must follow existing MCEL conventions after source audit. Read ports return a typed versioned projection: mission, conversation/results, participant history, selected result/aggregate/evidence, verification queue, knowledge/context, approvals, corrections, resources. Action intents: submit bounded question; request an independently eligible check; inspect proposal; approve exact manual/conditional/provisional mode; defer/decline/cancel; pause/resume/cancel mission; acknowledge correction. Responses return a committed revision or explicit pending/blocked/unknown state, never a fabricated success. A later update is fetched through the shared state transport. All write intents bind authenticated host identity, expected revision, proposal and policy; authorization is resolved on backend. Lab configuration ports are separate and absent from production authority.

For an example, present a 72% result against a configured 90% autonomous threshold. The user sees its answer and exact benign fixture operation if authorized to inspect. Autonomous use is withheld. Manual approval accepts uncertainty now; conditional waits for eligible independent checker approval; provisional waits for a distinct comparable Worker to produce matching bytes in the initial lab. None confers truth, expands scope or substitutes for mandatory assurance. Use only predefined read-only fixture operations in this initial lab. Show denied permission or unavailable evidence as an actual state. A checker revision later changes RAG eligibility or produces a correction with a linked history.

## 5. Laboratory controls and modes

The same agent engine consumes a selected provider adapter. The mode is explicit and immutable for a run; mixed evidence may only be used in a separately labeled mixed experiment with source provenance for every observation. No silent fallback from real work to mock work. Start with safe fixture-only simulated computation. The host configures:

- Scenario ID, deterministic experiment seed and versioned fixture dataset; hidden evaluator truth remains outside the agent projection.
- Participant count, initial scoped trust assumptions, simulated fault and error-dependence profiles, available independent evidence and checker profile/cost. All hypothetical parameters are labeled synthetic.
- Intended-use thresholds, explicit ring policies (Ring 1/2 disabled until configured), checker minimum trust, comparable Worker tolerance, verification policy and authorized simulated budget.
- Mock, actual local model, or authorized Stable Hub Lab execution mode. Temperature fixed at zero; requester-supplied variation recorded; model/runtime identity visible.
- Controlled scenario progression, restart/recovery and independently recorded experiment outcome. Laboratory controls operate only on isolated fixtures or explicitly qualified lab resources, never on production users, funds or state.

The Hub Lab uses its existing lifecycle and Requester interface, not a reimplementation. No manual receipt entry in the normal runner; collect authoritative evidence through qualified adapters. If a receipt, result, budget or reference is missing, report blocked/unknown. Do not substitute fixtures or infer settlement. Live mode remains disabled until separate authorization and adapter qualification. No real spending is authorized by BA03.

## 6. Runner contract

Implemented BA04A local candidate invocation:

```powershell
python -m tools.byzantine_agent_smoke --run --open
```

The full intended smoke runner opens the local generated MCEL application, sets up a disposable isolated fixture session by default, persists state in the run's owned storage, and provides reproducible noninteractive acceptance using the same agent operations. Proposed additional mode/resume/report parameters must be defined in BA04 against existing conventions; no undocumented flags are asserted runnable. Do not require independent manual scripts to transfer result files between phases. Use the existing report convention under `runtime/reports/byzantine-agent/<run-id>/` with configuration, versions, committed event summary, independent scoring, redacted logs, test outcomes, browser captures and evidence-class markers. Keep private payloads in the authorized evidence store, not public report bundles. Stop and clean up only resources owned by the lab; preserve state needed for explicitly requested resume. Local browser host is confined to its intended local session, with existing authenticated/authorized state-changing contracts; it is not a production public API.

## 7. First integrated experience and promotion

A single scenario should exercise question → observed answer → provisional use or withholding → checker update → displayed trust history → high-trust disputed result priority → scoped user approval choice → permitted fixture outcome → later correction of prior reliance → context/knowledge revision → restart and inspection. The same actions must be tested automatically against the actual generated head and shared service. Compare report records with displayed state; use fixture truth for independent scoring. No static UI demonstration counts as functional evidence.

Production admission is a separate gate: canonical package registry and requirements bindings, compiled semantic graph, qualified shared extensions, real browser host parity, authority and lifecycle tests, accessible presentation, and evidence of no lab control leakage. The application source must remain the same; host differences are in qualified adapters/configuration, not a rewrite. See [qualification plan](byzantine-agent-qualification.md).

## 8. Experimental Setup and campaign inspection (BA04A)

Experimental Setup is an authored region of the canonical paired MCEL package, not a parallel HTML frontend or an external command-line-only configurator. The compiled semantic form binds to a typed capability. The host supplies a narrowly scoped, reusable multiline form presentation option for CSV levels, and the existing shared renderer owns controls, receipts, layout, tabs and confirmation. The application does not compute trust or decide permissions. Keep administrative environment controls permission-gated in any future production host; never expose evaluator ground truth to the Agent.

Enter comma-separated, unique numeric or categorical levels; one value fixes the factor. Seeds, rounds, design, environment, policies, model candidates, critical fixture percentage, evidence availability and replay retention have their own controls. Numeric lists are finite and bounded. Invalid lists are refused. Taguchi varied factors require exactly three levels in this initial implementation. Factorial preview counts without materializing a large grid. Range shorthand, mixed-level arrays, saving named presets, factor interaction plots, campaign pause/resume and direct result-row-to-replay navigation are subsequent enhancements. The present host does not implement an editable conversation or the persistent Agent.

The initial design selection `ba-taguchi` previews L27 × L9 × seeds (1,215 runs for the five default seeds); `ba-factorial` previews the complete factor grid. These BA designs deliberately cannot execute yet: seven inner policy parameters lack an operational authority. `wec-taguchi` runs L3 audit sampling × L9 environmental screening × seeds × selected adaptive/strict policies. `wec-factorial` crosses the supported factors and `wec-single` uses the first level of each supported factor, with the selected seeds and policies. Active WEC parameters are audit sampling, fixture defect percentage, error dependence, hypothetical verifier capability and evidence cost. Model names are planning metadata only; a defect fraction is not a simulated population of persistent Workers. All other inner factors are labeled inactive for WEC. `hub-mock`, `hub-real` and `mixed` are represented but execution is blocked. No real provider is called.

Select Preview or Run explicitly. Preview has no filesystem or external computational side effect. Run requires confirmation and is limited to 512 cells and 30,000 fixture cases per campaign in this release. Replay recording is mandatory. The report manifest records configuration and digest, evidence class, cell identifiers, per-cell outcomes, and hashes of committed records. Results show cost, advisory misses, false rejects and verified improper results separately. Fixture invariants are not security certification. A partially completed campaign remains incomplete and readable; it is not automatically restarted.

Historical replay reads a recorded case by campaign, run ID and zero-based event index. An empty campaign ID selects the latest recorded campaign; an explicit ID pins a particular historical campaign. The Recorded Evidence tab shows the original query, response, observed screening and evidence, and disposition. Fixture replay check recomputes the same synthetic WEC case sequence and compares the recorded object digest. This is distinct from actual verification of a model answer, which would require a separately qualified reference execution or checker. It does not confer truth or permission. Campaign Results reloads summaries without recomputation. Branching, user-directed verification, trust histories, correction notices, and real Hub Lab receipts remain requirements, not implemented behavior.

Run from the repository root:

```powershell
python -m tools.byzantine_agent_smoke --run --open
```

For CLI parity, `--defaults` emits the same form defaults and `--config <file.json>` previews or executes a bounded configuration through the same backend. Reports are under `runtime/reports/byzantine-agent/ba-<id>/`. No new production routes, financial authority or external command execution are introduced. The browser host binds to loopback, requires session token and exact origin for operations, and serializes fixture requests. It is a local experiment candidate, not a public service. The browser's ordinary consequential confirmation is retained even for preview in this first combined form.

## 9. BA04B — Live observation is incremental replay

Supersedes the combined submit control and separate Recorded Evidence tab described in §8. The canonical MCEL form exposes distinct Preview design and Run experiment buttons through a reusable enum-submit presentation option. Preview is side-effect free and reports READY or BLOCKED. A blocked run is refused, not a successful preview. The host retains the existing local session authority and semantic capability checks. A valid Run starts a bounded offline WEC campaign and returns the assigned campaign ID without waiting for the results. The application automatically selects Live observation and replay and begins sequential playback from the first committed observation; the observation view is populated through the same semantic inspection intent used for historical reads. The display can trail a fast fixture run. Follow latest jumps to the newest committed event. Inspect event / pause display selects a run and zero-based index and stops automatic advancement without stopping the campaign. Play from selected event advances from the selected run/index (blank run means campaign-wide index). Campaign results reloads recorded summaries. Verify completed fixture compares a completed record, its observation journal and independently recomputed synthetic observations. This does not verify a live model response.

The Campaign control region exposes explicit Pause campaign, Resume campaign and Cancel campaign operations. Pause/cancel take effect at the next observation boundary; the terminal status, rather than the control acknowledgement, confirms the outcome. Resume uses the same campaign ID and exact engine/configuration; it checks already committed prefixes and does not duplicate events. Cancel is terminal. Closing the local smoke host requests a pause and waits for the worker thread. After a process failure an unfinished manifest may still say RUNNING; explicit Resume checks the OS writer lease before restarting deterministic fixture computation. Reopening the application and selecting Follow latest with a blank campaign ID observes the most recent persisted campaign. No automatic paid requests or real model execution occurs.

Progress shows committed cases and completed cells separately. The current observation includes original query/answer, screening, evidence, disposition, per-event cost and run cumulative cost. The timeline can advance even after computation is complete until it reaches the end. The initial replay interval is 150 ms plus request/render overhead, or 300 ms for following latest; neither governs computation. The full BA design remains preview-only and actual Hub Lab transport remains unqualified. The same journal contract is intended for future real lab adapters, but must not be interpreted as an existing live Hub Lab connection. Rich delta graphs, branching and long-running Agent trust/recovery state remain future work.
