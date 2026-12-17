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

### BA04C — Console shutdown

Ctrl+C in the runner's PowerShell console requests normal laboratory shutdown, not cancellation. The main thread uses a bounded interruptible sleep instead of an indefinite event wait. The host refuses new campaign starts and resumes during shutdown, requests pause at the next observation boundary, waits for the campaign writer, then closes its local HTTP server. Already committed events remain available and the paused campaign can be explicitly resumed after relaunch. A campaign that has already completed or been explicitly cancelled retains that terminal status. Shutdown may briefly wait for an in-progress fixture or database transaction; it does not discard committed observations. The browser tab may remain open after the local server stops.

### BA04D — Executable startup and visible controls

The experimental head opens with a bounded WEC Single simulation (one seed, 20 rounds, both WEC policies). Full BA and Hub modes remain explicitly labeled planning-only/unavailable; they cannot silently execute. Preview selects the results workspace, Run selects replay, and the visible status reports campaign progress, refusals and verification outcomes. Primary run and playback actions are visually distinguished from pause/cancel. Blank campaign IDs resolve to the latest recorded campaign; blank fixture verification run resolves to the latest completed run. Explicit incomplete run selection is refused with instructions. Resetting replay stops automatic following. All controls still dispatch canonical MCEL intents; no new execution authority or simulation policy is introduced.

The shared MCEL form runtime now sets `option.defaultSelected` when initializing enum controls, so native Reset restores the declared default rather than the first enum option. The experiment adapter preserves the original evaluator and campaign engine digest, including resumability of compatible existing campaigns.

### BA05A — Semantic circumstances and live epistemic instruments

The canonical paired MCEL source now declares typed circumstances in its derived record schema. The laboratory adapter projects the current committed observation into categorized request, returned information, policy disposition, checker assessment, scoped evidence, authorization availability and resource-accounting records. Each record can describe its source, status, assurance scope, visibility and eligibility independently. Measures carry an explicit label, value, maximum and unit. Trust, threshold and prior trust each have separate presence flags; absence must render as unknown rather than zero. Known trust values permit a bounded meter, threshold marker and signed percentage-point change. The shared experimental `mcel-semantic-instruments-shim.js` interprets `mcel.semantic-circumstances.v1` on a validated read-only MCEL collection; the host does not author card coordinates or application-specific graphical layouts. The same derived state supplies live playback and historical inspection. A settled semantic operation refreshes the instruments even if only a non-visible field changed. An expanded view is available for narrow regions, and a failed instrument projection restores the generated collection rather than hiding information.

In BA05A the actual WEC data consists of opaque synthetic query/answer pairs, synthetic account identities, screening risk signals, profile residual estimates, scoped evidence verdicts and hypothetical costs. The adapter does not expose hidden evaluator labels, infer calibrated trust from screening signals, or treat a synthetic verified disposition as factual or execution proof. No real ring admission, RAG decision, user provision, or manual/conditional/provisional authorization is available in this mode; those limitations are shown explicitly. Existing completed-fixture verification, campaign controls and replay are still canonical MCEL operations. The new view presents the selected committed observation, not a separate persistent stream or a new longitudinal trust engine. No fixture generator or journal format is changed. Actual trust estimates, aggregation, RAG and authorization actions must arrive from their future backend authorities; presentation is not an authority.

### BA05B — primary live-observation workspace

The original setup-first layout made the generated live observation region a supporting tool tab. This allowed campaigns to complete while the main area remained a parameter editor. Setup, Live Observation and Replay, Design Preview, and Campaign Control are now alternate MCEL workspace modes, using an authored renderer-local view state and the existing semantic view selection intent. A successful Run switches to the primary observation workspace after the capability result settles, then starts journal playback; a refused run does not transition. Preview switches to the design preview without executing. Campaign control returns to the primary observation view. The setup values remain mounted for subsequent experiments. Leaving replay stops display following, not computation; Follow latest resumes observation. The live region presents the existing typed semantic circumstances in responsive groups using its allocated width. No manual expansion is required. This change does not create real trust estimates, operational authorization, or Hub Lab inference: only committed synthetic WEC observations are shown.

### BA05C — Conversational observation and quiet activity

The recorded conversation is the primary live/replay instrument. A bounded recent history of up to eight preceding query/response pairs from the selected run is projected from the committed journal, in chronological order, with no observations beyond the cursor. Selected replies expose provenance, trust/eligibility and assurance; checker assessments and other instruments are available in a disclosure and the existing expanded view. Earlier records remain accessible through replay. These are synthetic exchanges, not live chat or authorized operational requests.

Automatic successful external-read observation refreshes are not user-facing operation history entries: explicit actions and failures remain visible, while settled-operation tracing and the persistent experimental journal remain intact. The host opts in only for the inspection intent and observation-follow origin. At the committed frontier polling backs off; terminal states stop following. No trust values or execution authority are inferred from presentation.


## BA05D — Semantic conversation scroll and fixture trust

The conversation is the single remaining-height scroll owner while replay controls remain stationary. The shared circumstances renderer uses semantic status, known trust and threshold comparisons for colors, icons, exact percentages and signed deltas, including compact historical exchanges. Verification status is not inferred from score.

New offline WEC runs commit `fixture-trust-v1` alongside each observation. This illustrative policy uses a per-run, per-account 4:1 positive/negative pseudo-count prior (80%). Non-abstaining checker concern reduces provisional result score by five percentage points without altering account reputation. Conclusive synthetic scoped contradiction resolves the fixture result score to 0 and adds one negative account observation; both valid scopes resolve it to 100 and add one positive observation. Partial/unavailable evidence does not update account reputation. The fixed 90% display threshold conveys no authority. Scores are uncalibrated and do not represent actual execution, factual correctness, or production trust. WEC routing is unchanged. Existing completed records remain inspectable and reconstructable without invented historical scores; older paused journals need their original engine for resumption. This is not the longitudinal repair engine, aggregate trust, authorization, or full BA Taguchi qualification.

## BA05E — Human-observed experiments first

The default **MCEL smoke head** execution mode is Interactive (wait for Next). The user starts the same bounded WEC campaign and sees the first committed query/response and its epistemic circumstances immediately in the primary conversation. The evaluator enters `WAITING_INPUT` at every nonfinal observation boundary, including boundaries between policy cells. It does not evaluate the next case while waiting. A green, canonically bound **Next query** operation advances exactly one observation. Its request identifies the campaign and the currently observed committed count; stale, repeated, historical, noninteractive or terminal requests cannot accumulate advance permits. The user can review the message and its evidence indefinitely without consuming further fixture computation. At the final observation the campaign completes without requiring an additional Next.

**Speed Run** retains the previous continuous computation and sequential display behavior; it is appropriate for automated statistical comparisons. Both modes use the identical evaluator, trust policy, evidence projection and journal format. The execution mode is recorded in the campaign manifest. Existing manifests without a mode, and legacy noninteractive CLI configurations without a mode field, retain continuous execution. The mode is selected before starting a campaign; it does not modify the WEC policy or its experimental parameters. Interactive execution requires the running smoke host. The existing `--config` batch command remains noninteractive.

Next is a distinct consequential MCEL operation scoped to the laboratory's single observation boundary, not a replay navigation operation, user acceptance of an answer, authorization of a command, or a verification request. While the campaign waits, historical inspection and replay remain read-only; returning to Follow latest restores the actionable frontier. The control is unavailable until a current waiting observation has been read, and is disabled on completion. Pause, Cancel and Ctrl+C wake the waiting evaluator without discarding committed observations. Resuming an interactive campaign reconstructs its committed prefix and restores the waiting boundary before further evaluation; no replay action grants an advance permit. Automatic observation reads remain suppressed from successful Activity receipts; Next is a visible explicit operation. The interactive gate adds no external execution authority and preserves all existing fixture limits.

The purpose of this stage is human perceptual qualification before autonomous policy optimization: determine whether the user sees enough information to understand an answer, its uncertainty, evidence and cost. BA05E does not implement independent checker selection, manual/conditional/provisional result authorization, recorded human choice experiments, retrospective repair, or live Hub inference. Those are subsequent functional increments; Next simply permits the existing fixture policy to present its following completed observation. Fully autonomous default selection must be evaluated only after the human decision instruments are adequate.

## WEC05BE — Checkpoint-driven historical review (implemented experimental slice)

Requires BA05E, WEC05BC and WEC05BD. Use the same canonical MCEL head and local smoke host. In Experimental Setup select Simulation, Trust checkpoint — historical review, Interactive, a checkpoint name or exact ID from `--trust-list`, and the number of historical responses to review. Preview reports the available bounded workload; Run copies the observable checkpoint into a new campaign. All WEC policy levels, seeds and model labels are inactive for this design. A name matching more than one capture is rejected; use the exact ID. A zero-outstanding checkpoint is not executable. Up to 10,000 outstanding responses per run, in recorded chronological order. The final response waits for Next too.

- Each observation starts with the original unverified query and response, the wallet identity, and all three WEC05BC estimates recomputed from its captured wallet facts. A score is a completion/economic proxy, not a correctness probability. No arbitrary fixture 80% prior or automatic 100% score is used. The existing estimators do not consume independently verified correctness evidence; the observed historical match/mismatch counts are visible separately. Unknown scores remain unknown.
- Check arithmetic performs one explicitly requested comparison for the current committed, waiting observation. It accepts only the bounded synthetic addition task and uses the stored query, never the evaluator-only record. The comparison costs one synthetic review unit, is idempotent, and does not advance the evaluator. The user sees the matching/mismatching bytes and the verification scope. The original observation is not rewritten. No authorization, real RAG admission, settlement, Worker selection, or financial mutation is available.
- Next advances one observation. Speed Run only presents the recorded observations continuously; it does not perform checks. Pause/resume uses the original independent capture and recorded journal. A replay displays the original observation plus any separately labeled subsequent review. Fixture reconstruction validates the committed observation trajectory and recorded reviews, not actual model execution. Original captures and evaluator files remain untouched.
- The original capture is immutable by application contract. Each run has its own `checkpoint-observable.json`, digest in the campaign plan and SQLite review journal. The runner does not read the evaluator-only file. File/interface separation is not an OS security boundary. This is offline arithmetic fixture inspection; there is no live Hub or FoundationDB restoration, no live model inference, and no production admission. Trust adjustment from verified history, automatic retrospective resampling, dependent belief repair, aggregate trust, and manual/conditional/provisional authorization remain unimplemented. A mismatch is a scoped correction to a historical arithmetic response, not proof of participant intent.

Qualification: capture the mixed-economy example with WEC05BD. Launch `python -m tools.byzantine_agent_smoke --run --open`. Select the checkpoint review design and `mixed-economy` (or exact ID), with 20 rounds. Inspect the response and three proxy estimates, check arithmetic, then Next. Verify the original observation remains unchanged and the experiment waits after each response. Restart from the same checkpoint to confirm independent evidence records. Run `python -m pytest -q --confcutdir=tests tests/test_byzantine_agent_checkpoints.py tests/test_byzantine_agent_live.py tests/test_byzantine_agent_experiments.py tests/test_stable_hub_trust_checkpoints.py tests/test_stable_hub_wallet_trust.py`. Chromium test is opt-in with `BA_BROWSER_TEST=1` and uses the fixture transport for the checkpoint-specific browser test.

## WEC05BF4 — Persistent response profiles and explicit acceptance

Checkpoint interactive campaigns wait for **Provisional** or **Manual** acceptance at each committed response, including the last. Provisional records temporary acceptance subject to later verification; Manual records user authorization. Neither implies correctness, raises wallet estimates, or removes an outstanding reproduction obligation. Legacy WEC modes retain Next; Speed Run does not fabricate human decisions. Each response retains its original privacy-projected participant profile and three vertical proxy meters throughout conversation and replay. Acceptance and review receipts are separately recorded in the campaign journal, not mutations of the original observation. Historical replay shows these later annotations, not a claim that they were known at receipt time.

The per-response **Verify** button performs the existing bounded local arithmetic comparison, not an LLM call or a Hub operation. It is available on previously accepted responses as well as the active response; verification does not advance the current decision boundary. A recorded comparison is idempotent and disables further verification of that response. The scoped comparison result and one synthetic review unit are displayed on the associated response. A mismatch is recorded as a discrepancy, not production blackball enforcement. The original checkpoint, private financial inputs and evaluator-only labels remain outside the conversation. Actual model reproduction, trust-estimator updates, post-detection Hub exclusion, and dependent knowledge repair remain separate work. All committed checkpoint responses up to the selected cursor are displayed; large campaigns can therefore incur additional presentation cost.

## WEC05BF5 — Direct acceptance and conversation motion

Provisional, Manual and legacy Next are explicit decisions: the authored MCEL advance intent requires no additional confirmation dialog. Authorization, expected-committed guards and durable receipts are unchanged; setup and campaign-control confirmations retain their existing policy. New committed messages fade in over 650 ms. When the conversation is within 64 CSS pixels of its bottom, or already following new messages, it scrolls smoothly to the bottom over 2.5 seconds using an eased, cancellable animation. Explicit user scrolling interrupts the animation; readers of earlier messages retain their viewport and expanded details when the conversation updates. Verification of existing responses does not trigger an arrival animation or a new automatic scroll. Reduced-motion preferences disable the animation.

## WEC05BF6 — Inline response decisions

Checkpoint review places **Verify**, **Manual**, **Provisional** together in that order on the current actionable response. The separate decision region is hidden in checkpoint mode; the generated typed acceptance form remains the canonical submission authority and legacy WEC modes retain their separate Next query control. Historical, accepted, replay-only and speed-run responses cannot submit acceptance decisions; they retain their recorded acceptance status and per-response verification operation. The existing campaign identity and committed-count guards, local review semantics, dialog suppression and follow-tail motion are unchanged.

## WEC05BF7 — Verification method selection and evaluator view

Verify opens a method chooser for the selected committed response. Ring 0 (simulated independent arithmetic reference) and Local are available. Ring 1 and Ring 2 are disabled under collapsed Unsupported. Neither method reads evaluator ground truth or advances the campaign. Ring 0 receipts identify their simulated method; existing local receipts retain their format. The separate Lab evaluator operator dialog reads committed case labels from the evaluator-only capture and displays response ordinals, not wallet identities or future labels. It is outside the MCEL capability/state path and does not produce verification receipts. This is logical separation in a local smoke host, not an independent security boundary against browser inspection. Real Hub verification and exclusion remain unimplemented.


## R0E05A — Live Ring 0 verification in the disposable lab

With local Docker Desktop running, launch the existing Agent smoke with its optional live verifier:

```powershell
python -u -m tools.byzantine_agent_smoke --run --open --ring0-worker
```

This reuses the self-contained Ring 0 smoke provisioner (disposable FDB and two loopback Hubs). Before opening the UI, it creates and registers a wallet-bound pass through the actual mutation harness, redeems it through signed MSK enrollment, checks authoritative Ring 0 admission, connects a single lab arithmetic Worker, and executes a real startup addition request. The Worker remains connected for the interactive session. It only accepts bounded addition requests with the exact lab capability and model, after durable Hub execution authorization. The requester uses a separate disposable Ring 3 wallet and the normal authenticated session continuation. Each work request costs the configured Ring 0 price, including the startup check (R0E05B1; 10 disposable lab credits by default). No chain funds or production Hubs are involved.

In the Verify dialog, Ring 0 uses that Worker for current or historical unverified cards, sending only the arithmetic query. Local verification remains independent and offline. Ring 1 and Ring 2 remain under Unsupported. Without `--ring0-worker`, Ring 0 is disabled; the backend also rejects the request rather than substituting simulated or local arithmetic. Previously recorded simulated receipts retain their original label and replay compatibility.

Live receipts retain the reference answer, verdict, observation digest, scoped work request/session/cluster identifiers, model and actual charge, not wallet addresses, MSKs, pass credentials, continuation tokens or evaluator labels. Replaying these records validates the local observation binding and receipt structure, not a new paid request or an independent cryptographic execution attestation. A failed request records no verification and does not advance the campaign. Successful verification also leaves the acceptance frontier unchanged.

Ctrl+C closes the Agent, disconnects the Worker, revokes the disposable pass and invokes the existing smoke cleanup. The lab startup report is under `runtime/reports/stable-hub-ring0-smoke/`; campaign receipts remain in the existing Agent report journal. Production Worker deployment, model execution attestation, blackballing and retrospective trust repair remain out of scope.

## R0E05B1 — Configurable lab Ring 0 price

Launch with `python -u -m tools.byzantine_agent_smoke --run --open --ring0-worker --ring0-price 5` to override the canonical 10-credit default for this disposable cluster. The lab uses the existing authorized operator harness to persist the override and read back the effective price before enrollment. Both the offer and requester maximum use that price; the settled amount must match. The price is fixed for the session. Historical receipts remain replayable at their recorded actual price, including earlier 0.01-credit receipts. Public pricing discovery, live repricing, verification dialog changes and financial settlement policy are deferred.


## R0E05B2 — Requester economic selection

Checkpoint campaign setup has minimum Worker current available bridge-ledger credits (interactive default 10) and maximum Ring 3 price (0.25). Historical captures do not contain asking prices: the separately editable simulated asking price (default 0.25) is a prospective fixture assumption, not historical evidence or a charge. Filter observed eligible wallets and chronological outstanding responses before pseudonymous projection, without evaluator labels. If no responses satisfy the constraints, block execution; never relax them. Persist the policy in the campaign plan. Legacy statistical sweep designs do not apply these controls. Existing captures need not be regenerated.

The Stable Hub accepts optional decimal-text `min_worker_bridge_credits` on the work object, alongside existing `max_price`. Selection uses the wallet-owned available credit ledger balance and rechecks it at durable acceptance, not advertised Worker facts or cumulative deposits. No positive minimum means no additional balance filter. Current balance is not locked collateral. The current Agent checkpoint campaign does not submit live Ring 3 work; live Ring 0 verification is unaffected. No withdrawal, refund or bounty changes.

## R0E05B3 — Incremental campaign selection and operator sidecar

New interactive campaigns launched from the MCEL setup use incremental lab selection. The checkpoint initializes the available synthetic response population; the lab selects one unused, eligible response at a time under the current requester policy. The configured response count is an upper bound, not a preselected sequence. The lab does not project an entire future response list into the Agent campaign. Responses are still drawn from the existing recorded arithmetic fixture, not generated by a newly executing Ring 3 Worker. The fixture's asking price is an experiment assumption set at initialization, not an actual historical charge.

The live workspace provides **Minimum bridged credits**, **Maximum Ring 3 price** and **Apply to next request**. Applying a change persists a new economic policy revision; earlier response cards, acceptance decisions, verification receipts and their selection policy remain unchanged. The committed response still requires the ordinary acceptance decision. If no unused response satisfies the policy, the campaign enters `WAITING_POLICY`. A valid policy change can resume selection without restarting the campaign. No constraint is silently relaxed. The policy changes and observation journal support pause, resume and replay; completed replay checks reconstruct the selections under their recorded policy revisions. Archived fixed-sequence campaigns are unchanged; older programmatic configuration without `unfold` continues to use fixed review.

The operator-only Stable Hub Lab sidecar shows current policy revision, fixture asking price, eligible wallets, unused responses satisfying the policy, remaining pool, committed selections and any evaluator-known defective committed response numbers. It does not show future defect labels or feed evaluator knowledge to the Agent. Missing evaluator data is reported as unavailable, not interpreted as zero defects. Campaign-scoped aliases are derived using a lab-side random key outside the Agent campaign directory, under the same logical local-host separation as the existing evaluator. Exact Worker balances and wallet IDs remain outside the Agent projection. The source capture remains immutable. This phase does not add live Ring 3 work generation, evolving Worker balances, automatic blackballing, withdrawal protection or financial settlement.

The setup field **Lab only: malicious response number** selects a one-based committed response ordinal (default 3; 0 = no forced fault). Resetting the setup restores the default of 3. For example, 3 guarantees the third committed bounded-addition response is incorrect; rejected selections, policy waits and verification operations do not consume ordinals. The lab substitutes the sum plus one after normal economic selection, never modifies the source capture, and never attaches a fault label to the Agent response. Natural captured defects may still occur at other ordinals. The private target is stored alongside the lab alias key outside the Agent campaign; the operator sidecar marks pending and committed injected faults. Pause/resume and completed replay preserve the target. A target outside the available campaign limit is rejected. This is synthetic fault injection only, not live Worker behavior or evidence of real malice.

## R0E05B3B — Explicit verification authorization

Verify opens the method chooser; selecting Ring 0 or Local expands that card and compacts the other. Selection, switching methods and cancellation never submit verification. Only the Proceed button inside the expanded card executes the selected method. Ring 0 displays the configured lab price read back during startup (fixed for the session, not a live price quote), and warns that the completed verification charge is nonrefundable. Original-request refunds and bounties are planned policy, not implemented settlement. If no configured price is available, paid confirmation is disabled. Local verification requires its own Proceed action and carries no Hub charge. Unsupported methods remain collapsed and disabled. Acceptance and the campaign frontier are unaffected.

## R0E06A — Shared evidence-backed blackball authority

New unfolding checkpoint campaigns exclude the campaign-scoped participant after a qualified live Ring 0 mismatch. The user verification operation and host-internal Monitor verification entry point share one journal transaction. A local comparison is not exclusion authority; a later Ring 0 comparison can supersede it while retaining the local receipt. Later selections exclude that participant, and replay checks the exclusion boundary and evidence. The operator sidecar reports the exclusion without exposing a real wallet. Synthetic checkpoint records must never be submitted as live wallet evidence. Existing campaigns without the new policy do not retroactively acquire it; start a new campaign for qualification. The Monitor UI, separate worker banks, and continuous scheduler are not included in this patch.

For real Stable Hub work, the Ring 0 request may carry `work.verification_of` naming a durable original completed Ring 3 session. The ordinary requester must own the original session and authorize the full configured Ring 0 price; an authenticated Ring 0 requester can verify other sessions. The Hub binds that privilege, the original session and price at acceptance, then evaluates the two server-owned results inside the same FoundationDB transaction as terminal settlement. Only the qualified `lab-bounded-addition-v1` / `lab.addition` exact integer contract is currently admitted for automatic exclusion. The reference must reproduce the original input and return the canonical mathematically correct answer. Malformed, missing, mismatched-contract, unqualified or revoked-reference evidence cannot cause exclusion. Arbitrary model disagreements are not automatic proof of cheating. No caller-supplied wallet, verdict or evaluator receipt authorizes a ban. The original session must still have its retained payload.

A qualified discrepancy writes the first wallet exclusion into the existing shared Ring 0 registry scope; duplicate findings do not change it. Both requesting and supplying new work are denied by MSK computational validation and an acceptance-transaction fence. Ring 0 pass redemption cannot restore a blackballed wallet. Normal wallet identity and internal financial authorization are distinct from computation; this patch does not confiscate funds or implement refunds. Public work results expose only the scoped verification outcome, never the offending wallet. Monitoring funding remains unimplemented; the normal paid work settlement still applies to either initiator. Real Hub evidence and checkpoint alias evidence remain strictly separate. Live Ring 3 original execution and deployed FDB qualification are not yet demonstrated by the Agent smoke; the regression uses seeded original session records with a real loopback verification worker and a transactional FDB test double.

## R0E06B — Continuous Ring 0 Monitor

Run `python -u -m tools.byzantine_agent_smoke --run --open --ring0-worker`.
The disposable cluster starts one on-demand arithmetic Worker and, by default,
one additional monitoring Worker. `--monitor-workers 4` provisions four
monitoring Workers; `--monitor-workers 0` disables the monitor bank for manual
verification experiments. The bounded lab supports 1–8 monitoring Workers.
`--ring0-price` still configures the shared lab price.

Agent and Monitor are primary navigation areas. Agent retains the existing MCEL
workspace and its subordinate tabs; Monitor presents readiness, concurrent
work, verification history and campaign blackballs. Navigation does not start,
pause or stop monitoring. The host-owned Monitor starts enabled when its bank
is enrolled, waits without generating work when no committed observations are
available, and continues while the browser shows Agent. Pause drains in-flight
requests without dispatching new ones; Resume enables new selections. The
concurrency setting limits simultaneous work to the enrolled bank size. Failed
or ambiguous attempts are not automatically retried; an explicit Resume allows
another attempt. Shutdown drains monitoring tasks before closing the campaign
and disposable Hubs. Session monitoring activity is bounded in memory; review
receipts, initiator records and exclusions are in the campaign journal.

The monitoring requester authenticates through a separately registered,
wallet-bound Ring 0 pass and MSK. Each monitoring Worker has its own pass,
connection and lab capability, and shares the Monitor's requester MSK. The
on-demand verifier retains a separate requester and Worker. Capability-based
routing is a separation mechanism for this isolated lab, not a newly enforced
production-wide Worker bank authorization policy. Each adapter must pass a
real arithmetic round trip before the browser opens. Monitoring charges the
Monitor's disposable requester wallet at the configured lab price; ordinary
paid verification uses the separate requester wallet. No production funding,
refund or bounty authority is added.

The queue considers only committed unfolding-campaign observations with no live
Ring 0 receipt and skips already-excluded participants. No evaluator labels or
future responses are consulted. A host-local reservation prevents duplicate
concurrent verification of the same response by either initiator. The campaign
lock is released during network execution and reacquired for the receipt and
shared blackball commit. Existing receipt schemas and replay validation remain
unchanged. Local reviews may be upgraded to live Ring 0 evidence. The monitor
can verify a committed response without advancing or authorizing its acceptance.
Disqualification is scoped to the simulated checkpoint economy; actual Hub
exclusion remains subject to R0E06A's durable original-session evidence rules.
This patch does not add a production-wide historical session discovery queue or
cross-host monitoring lease protocol.

Qualification: focused concurrent monitoring and navigation tests, shared
blackball regressions, and real loopback Hub HTTP/WebSocket tests with a
transactional FoundationDB test double. The self-contained command must still
be exercised against actual FoundationDB on the operator's machine.

### R0E06C — Free suspicion reporting

In an unfolding checkpoint campaign, every eligible historical or current response card offers **Suspicious**, with response, Worker, or both scopes. This records a free operational report, without advancing the campaign, changing acceptance, granting verification assurance, or establishing a trust violation. The lab resolves the participant from the committed observation; the Agent cannot supply a wallet identifier. Reports are idempotent per campaign and scope and remain in the observation journal across pause/resume. Worker reports prioritize all outstanding responses of that participant. Already blackballed participants and Ring 0-verified responses are not queued again. Monitor history shows the dispatch reason. Explicit response reports precede Worker reports, then ordinary oldest-first work; after three priority dispatches the scheduler reserves one routine dispatch when unflagged work is available. This is an initial bounded scheduling policy, not calibrated trust mathematics. Reports do not preempt in-flight verification or consume the on-demand Worker bank. Actual Ring 0 verification and the existing blackball evidence authority remain unchanged. The smoke host's existing authenticated token scopes the reporting operation to the single lab Requester; production multi-Requester report authority, rate limits, and randomized sampling are not implemented by this change.


### R0E06D — Owner-side Monitor intelligence (laboratory only)

Ring 0 Monitor is the Hub owner's operational view. Ordinary checkpoint response
cards carry a transaction identifier rather than the participant alias and can
flag only the individual transaction. Repeated flags on the same transaction
are deduplicated. The Monitor internally prioritizes other outstanding transactions
from the reported wallet without exposing that relationship to the Requester.
New reports after qualified Ring 0 verification or wallet
exclusion are refused. Previously recorded worker-scope flags remain readable
for replay and legacy scheduling; the new Requester interface does not issue them.

The Monitor exposes synthetic wallet identities, exact captured available credit
balances (exact credit decimal strings, not protected collateral), transaction/report history and
qualified verification outcomes in its owner inspection tables. The lab has a
single authenticated local Requester. Its provisional reporting effectiveness is
confirmed flagged Ring 0 mismatches / distinct flagged transactions, including
unresolved flags in the denominator without labeling them false. Per-wallet
candidate value is effectiveness multiplied by the confirmed flagged defects
for that wallet. Legacy reports are counted by distinct recorded source steps.
No actual payouts or retrospective scoring guarantees are implemented.

Operational identities are resolved from the integrity-checked observable
checkpoint and committed transaction identities; evaluator-only ground truth
is never used. Intelligence is fetched only in the Monitor view and requires
an enabled Monitor bank in this local smoke host. This is owner-side logical
separation, not a production remote authorization boundary: the same local
operator controls both views. No private signing keys, pass credentials or
real-world wallet records are returned. Production multi-Requester reporting,
Ring 0 administrative access controls and settlement remain future work.

### BA06A — Bastioned work checkpoint and recovery qualification

This is a bounded, offline Stable Hub Lab exercise, not a replacement for the
existing LRA02 read-only engineering-fact Bastion and not a live Hub or MCEL UI
integration. The Bastion maintains a durable, integrity-checked work ledger;
the Bastioned Agent owns the reasoning, verification and reconstruction.
The fixture Hub owns wallet identities, work receipts and verification evidence.
Its Agent-facing notices identify affected transactions, not wallets.

Run from the repository root:

```powershell
python -u -m tools.stable_hub_lab.run_lab --verify-bastion-recovery
```

The six-node bounded addition assignment propagates an erroneous B into D and F.
The fixture Monitor checks B after the first complete product, excludes the
simulated Worker, and the Agent retrospectively checks C (which was correct).
A, C and E survive unchanged; B, D and F are rebuilt. The final graph is
independently checked. The evaluator's expected result is not used for Agent
decisions. Every committed checkpoint is copied and resumed in a new Python
process; each is also rolled back to from the completed run, using a new branch
with the existing bans, findings and immutable historical checkpoints retained.
The test suite includes a forced process exit before a transaction commits.

Reports and SQLite databases are stored under
`runtime/reports/stable-hub-lab/bastion-recovery/<run-id>/`. For manual inspection
and control (use a new path for initialize):

```powershell
$db = 'runtime/reports/stable-hub-lab/bastion-recovery/manual/work.sqlite3'
python -m tools.stable_hub_lab.bastion_recovery initialize $db
python -m tools.stable_hub_lab.bastion_recovery step $db
python -m tools.stable_hub_lab.bastion_recovery inspect $db
python -m tools.stable_hub_lab.bastion_recovery finish $db
python -m tools.stable_hub_lab.bastion_recovery rollback $db --checkpoint 3
python -m tools.stable_hub_lab.bastion_recovery finish $db
```

Rollback moves only the active work branch; historical receipts and findings
are not reversed. SQLite atomicity here covers local simulated work and
verification, not distributed payment or network-side effects. Restart and
rollback are qualified at committed work boundaries only; real Hub dispatch
reconciliation, financial accounting, arbitrary work graphs, parallel work,
trusted Bastion authorization and the interactive Bastion work area remain
separate qualifications. No production behavior or existing Ring 0 workflow is
changed.

### BA06B2 — Docker-only native Btrfs workspace qualification

From PowerShell with Docker Desktop running in Linux container mode:

```powershell
python -u -m tools.stable_hub_lab.run_lab --verify-bastion-cow
```

The host launcher calls Docker directly. It does not launch a WSL distribution,
request sudo, require host Linux packages, bind the repository into the running
container, or change the Docker storage driver. The build context contains only
fixed fixture modules and a generated Dockerfile installing Btrfs utilities.
The first build requires access to the base image and package repository.

A disposable trusted controller container has mount privileges (`--privileged`)
solely for this fixed lab fixture. It runs with networking disabled, no host bind
mounts and no Docker socket. It formats a new 512 MiB regular-file image inside
its container and mounts it as Btrfs. It does not select or format a host disk.
The fixture executes in fresh non-root processes with capabilities dropped and
no-new-privileges within that container. The controller owns the snapshots and
ledger. This does not establish a production security boundary or separate
Agent containers. It must not execute untrusted Agent code. The Docker Linux
kernel must support Btrfs and loop mounts; failure is explicit, not a copy
fallback. The former `--btrfs-root` host-path option is no longer supported.

The smoke retains the 24 committed checkpoint checks, read-only parent hashes,
shared versus exclusive extent accounting, writable recovery branches, preserved
bans and findings, and independent final workspace evaluation. It verifies
native Btrfs from inside each fixture process. Restart here means a new fixture
process, not a separate container. Checkpoint atomicity with external Hub/RAG
operations and production isolation remain separate qualifications.

A JSON report is retained on the Windows/Linux host under
`runtime/reports/stable-hub-lab/bastion-cow/`. The disposable controller and its
uniquely tagged image are removed after execution; base image/build layers may
remain cached. Reports distinguish container count from fixture process count.

### BA06C — Bastioned Agent interactive workspace integration

With Docker Desktop in Linux container mode, the existing smoke command now
starts an independent, disposable native Btrfs controller:

```powershell
python -u -m tools.byzantine_agent_smoke --run --open --ring0-worker
```

`--no-bastion` retains the earlier Ring 0 smoke without a work filesystem.
`--bastion` can explicitly attach the workspace to the offline smoke, but
qualified Ring 0 corrections require the live verifier. No WSL invocation,
host mount, Docker socket mount or host sudo is required. The trusted controller
formats a new regular-file image inside Docker. The fixed arithmetic work
steps run as fresh non-root, capability-dropped processes. This is not a
production sandbox for arbitrary Agent-generated commands.

The Bastion navigation area displays the work ledger, running total, checkpoint
history, verification status, pending reassessment and latest rollback. The
initial work product is deliberately simple: a dependent running total across
explicitly accepted checkpoint responses. The immutable initial filesystem
checkpoint precedes the first accepted result; each subsequent accepted work
step ends with a read-only Btrfs snapshot. Unaccepted observations do not change
work. Speed runs without explicit acceptance do not materialize a work product.
The Monitor runs independently and does not acquire a workspace.

A qualified Ring 0 correction from either verification pathway updates the
Agent's effective input, restores the snapshot before the earliest changed
transaction, and replays the affected dependent suffix with retained inputs.
Unchanged earlier checkpoints and the original historical branch are retained
for the lifetime of the controller. Other outstanding transactions from an
excluded wallet remain eligible for retrospective Ring 0 checks, rather than
being silently removed from the monitoring queue. Unresolved affected work is
marked for reassessment. A local mismatch does not automatically replace the
input or blackball a wallet. The ordinary Agent/Bastion projection contains
opaque transaction digests, values and evidence status, not wallet identities
or evaluator truth. A running total with any provisional or manual unverified
inputs is not a certified answer.

Acceptance, verification, bans and policy are durable in the existing journal
outside the filesystem. Workspace updates happen before the waiting Agent is
released to the next request. On an error, the workspace is reported blocked;
recorded acceptance and verification facts are not undone. Status is written to
`bastion-status.json` in the campaign report directory. The controller refuses
non-Btrfs execution and stops on a partially applied filesystem operation.
After host restart, explicitly resuming a campaign reconstructs the effective
accepted work from durable receipts in a new disposable controller. Native
snapshot branches are retained only during that controller's lifetime; they
are not durable across host/container destruction. Full crash-atomic coupling
of the journal and snapshot lifecycle, general RAG/inference integration,
persistent snapshot volumes, and production sandbox isolation remain separate
qualification objectives.

To observe actual rollback rather than correction before incorporation, start
with `--monitor-workers 0`, accept the third (default injected faulty) response
provisionally, and then select Verify / Ring 0 / Proceed on that historical
response. The Bastion view should report the restored checkpoint and rebuilt
suffix. Repeat with monitoring enabled to exercise continuous recovery. The
qualification tests use a directory double and the existing reference adapter;
native Docker/Btrfs behavior must be checked using the actual smoke command.

## BA06D1/D2 — Document-driven workspace and transactional checkpoints

Run the standalone bounded RAG workspace qualification from the repository root:

```powershell
python -u -m tools.byzantine_agent_smoke --verify-rag-workspace
```

The same qualification is exposed as `python -u -m tools.stable_hub_lab.run_lab --verify-bastion-rag`. It uses the BA06B2 Docker-only controller and native Btrfs; neither command starts a WSL distribution, prompts for sudo, nor substitutes filesystem copies when Docker/Btrfs is unavailable. The existing interactive BA06C arithmetic campaign is unchanged. Reports are stored under `runtime/reports/stable-hub-lab/bastion-rag/`.

The fixed experimental assignment creates a small field-guide website using 15 typed exact-key document retrievals against a pinned immutable corpus. The sixth receipt contains an incorrect classification; receipts 7–9 consequently request inland rather than coastal information, and the workspace contains `inland.html`. An explicit lab invalidation after step 9 permits branching from checkpoint 5. The Agent requests the corrected classification, replans the remaining document requests, and produces the coastal guide. This explicit invalidation is a fixture action, not a Ring 0 finding. The evaluator independently checks the completed file set and expected knowledge/content. The writer consumes only bounded typed receipts, never executable model output. No real Hub wallet or account is affected.

Every committed checkpoint contains the filesystem, execution position, pinned corpus revision, receipt identities, next query and file-to-transaction dependencies. The SQLite ledger lives outside the snapshot filesystem: it reserves transaction identities before dispatch, retains completed receipts and invalidations, and publishes checkpoint metadata and branch heads atomically. The active writable branch is derived from the prior immutable checkpoint; its read-only snapshot is verified before publication. A stale branch head or invalidated receipt prevents publication. A failed edit cannot advance the committed head, and completed receipts can be reused on restart. A pending deterministic fixture retrieval can be retried with the same transaction identity; exactly-once live Hub transport is not claimed. At committed boundaries there is no pending operation in the filesystem state; pending reservations are reconciled against the external ledger.

Qualification exercises the original trajectory through nine committed results, corrected continuation through fifteen, and a fresh Agent/ledger/provider handle resuming one step from each of the sixteen corrected committed boundaries (including the initial and final states). It checks unchanged historical snapshots, no reissue of completed retrievals, and the continued presence of the invalidation after rollback. Unit tests exercise interruption after receipt creation, pending reservation retry, stale publication and invalidation during editing. Directory-backed test doubles are explicitly not native CoW evidence.

BA06D1/D2 does **not** yet start the concurrent Monitor, use live Ring 0 verification of document retrieval, deliver asynchronous Hub invalidation notices, or expose this workload in interactive navigation. Those are BA06D3–D6. The first fixture uses fixed experiment parameters and exact-key retrieval instead of a model or production RAG service. Snapshot and ledger persistence are scoped to the disposable controller's lifetime; the report is retained after cleanup. Non-root fixture processes in a trusted controller are not a production Bastion security boundary.


## BA06D3 — Concurrent sampled Monitor in the RAG workspace qualification

Run the same standalone Docker/Btrfs command:

```powershell
python -u -m tools.byzantine_agent_smoke --verify-rag-workspace
```

BA06D3 replaces the explicit D1/D2 invalidation shortcut with the existing Monitor dispatcher and a bounded RAG reference adapter. Sampling uses the monotonic committed transaction count, including reconstructed work. The fixture samples every third committed result. A controlled delivery gate makes each sample eligible for independent reference checking after three further commits. At a due boundary, the Agent waits for the Monitor finding rather than racing past it. Transaction 3 is checked after commit 6; transaction 6 is checked after commit 9. The latter finding comes from a separate Monitor worker thread reading the original pinned corpus document, not from the injected fault setting or final evaluator. The reference comparison and transaction invalidation are persisted together in the external SQLite ledger. The Agent finds the earliest invalidated receipt in its committed state and restores the preceding checkpoint; the laboratory asserts (but does not select) checkpoint 5. It replans the remaining queries, flushes outstanding sampled reviews before final evaluation, and reuses completed receipts when testing corrected restart boundaries.

The report schema is `ba06d3.rag-monitor.v1`. It contains the sampled transaction ordinals, original/reference values, pinned reference digest, verdict, and number of committed transactions when each finding was delivered. Expected defaults: 9 original commits, 5 preserved prefix transactions, 15 final logical work steps, 19 total commits and 6 independent reviews. The sampling delay is a deterministic experimental gate, not a measured network latency.

Scope: the scheduler is reused, but the reference adapter runs offline in the trusted Docker controller. No live Ring 0 enrollment or Hub RAG verification, wallet blackball, settlement, or multi-actor identity authority is claimed by this standalone RAG workload. The existing interactive live arithmetic Monitor continues to use its normal review path. The new RAG adapter has no evaluator API or fault label input; the isolation is logical within the laboratory controller, not a production security boundary. Actual Docker/Btrfs execution must be qualified separately from directory-backed tests.

## BA06D4 — Live Stable Hub mediated recovery

Run the complete local Hub Lab experiment with Docker Desktop running:

```powershell
python -u -m tools.byzantine_agent_smoke --verify-live-rag-workspace
```

The equivalent standalone Hub Lab operation is `python -u -m tools.stable_hub_lab.run_lab --verify-bastion-rag-live`. The offline BA06D3 commands remain available. The new mode starts and cleans up its own FoundationDB and two Hub processes using the existing Ring 0 smoke lifecycle. It enrolls two real Ring 3 document Workers, an independent Ring 0 requester and an enrolled Ring 0 reference Worker. It does not require a manually launched WSL distribution or a production Hub.

The trusted host laboratory routes the bounded fixture's retrievals to the two Ring 3 Workers. The deliberately defective Worker supplies correct answers for original transactions 2 and 8 and the incorrect classification at transaction 6. These are fixture assignments, not Agent or Monitor inputs. Original work and verification use real authenticated work requests, durable Worker authorization, result settlement and continuation retrieval. The pinned document verification contract is explicitly restricted to the disposable loopback `dev`/`smoke` topology; it is not an arbitrary RAG or neural inference blackball authority. The existing arithmetic contract is unchanged. The Hub checks the original durable session, reference contract, requester authority, independent verifier membership and settled charge before automatic exclusion. No direct accusation endpoint is introduced.

The Btrfs controller remains network-disabled, with no host bind mounts or Docker socket. It exchanges bounded JSON retrieval and review messages with the trusted host over the subprocess stream. The host checks the actual Hub session records. Wallet identities and MSKs remain host-side. At the ninth committed result the existing Monitor's sixth-transaction review triggers the Hub's atomic wallet exclusion. The host resolves the other historical work transactions from authoritative original-session wallet associations and verifies them individually. The experiment checks existing MSK refusal and actual marketplace rejection on both Hubs. It delivers transaction-scoped findings to the external workspace ledger. The Bastioned Agent preserves the valid prefix, restores checkpoint 5, and replans the remaining queries. Correct retrospective matches remain valid; matching the original query does not make abandoned-branch work appropriate to the corrected branch.

Expected qualification: 19 settled Ring 3 retrievals, six scheduled plus two retrospective Ring 0 checks, one excluded wallet, two rejected post-ban routing probes, five preserved prefix steps, fifteen final logical steps, sixteen corrected restart boundaries with no new retrievals, and independent final-content correctness. Default test expenditure is 4.75 disposable Ring 3 credits and 80 disposable Ring 0 credits. Monitoring funding remains the normal laboratory credit settlement; refunds, bounties and retention are not introduced. The report at `runtime/reports/stable-hub-lab/bastion-rag-live/<run>/report.json` includes original and reference session IDs, charges, verification outcomes, reassessment, workspace hashes and the nested Hub lifecycle report. It cannot qualify live Ring 0 unless both the native Docker/Btrfs controller and the disposable Hub smoke succeed.

Scope: fixed deterministic document corpus, controlled sampling gate and laboratory host session mapping; not a general multi-Requester notification API, arbitrary model verification, host-crash persistence or production sandbox qualification. The controller and host mapping last for this disposable run. Loopback HTTP/WebSocket tests use transactional FDB and directory-backed filesystem doubles; the standalone command is the real FoundationDB/Docker/Btrfs qualification.

## BA06D1–D4 — Hub Lab research closeout (2026-12-16)

**PASS — bounded live Hub recovery; research milestone closed.** The operator's
2026-12-16 transcript for `--verify-live-rag-workspace` reports
`ba06d4.live-rag-recovery.v1`, `ok: true`, native Docker/Btrfs qualification,
and PASS for Worker enrollment, live RAG recovery, cross-Hub blackball and
retrospective verification. Two local Hubs and a disposable FoundationDB
7.4.6 cluster were used. The Hub lifecycle report is
`runtime/reports/stable-hub-ring0-smoke/7dfd21c6eabc4ea64807b3ea/report.json`.

| Observable | Observed result |
| --- | --- |
| Scheduled Monitor reviews (transaction ordinals / committed attempts) | 3/6 MATCH; 6/9 MISMATCH; 9/12 MATCH; 12/15 MATCH; 15/18 MATCH; 18/19 MATCH |
| Invalidated logical step / restoration | 6 / 5 |
| Original / corrected committed logical steps | 9 / 15 |
| Preserved original steps | 5 |
| Retrieval requests / invalidated / pending | 19 / 1 / 0 |
| Additional retrievals vs fault-free 15-step workload | 4 (26.7% retrieval-count overhead) |
| Restart boundaries / receipt reuse | 16/16 / 16/16; zero new retrieval calls |
| Original / recovered route | Forest trail / Harbor trail |
| Final content | All seven final file SHA-256 values match the standalone BA06D1/D2 reference run |

The correct coastal branch replaces the inland branch; subsequent queries change,
not just a stored value. Earlier valid checkpoints remain intact. The complete
corrected workspace digest is recorded in the standalone reference report as
`64e004509576e38056c64ecf4201c7940bd30916ad835fd361e0c6c54a5e6a45`;
the live transcript's final digest line is truncated, so equivalence is established
here by the seven complete per-file hashes and the final restart hash, not by
an independently recovered top-level report. The standalone reference is
`runtime/reports/stable-hub-lab/bastion-rag/da42e67c263649d9b67346b4b979cd83/report.json`.
The supplied earlier BA06D3 result establishes controlled concurrent recovery.

Six scheduled reviews are visible. Cross-Hub exclusion and retrospective review
are reported PASS. The precise retrospective review count, routing rejection
count and settled credit totals remain expected rather than independently
confirmed in this closeout: the supplied live transcript ends before its nested
Hub evidence. Consult the original complete reports for those totals. Retrieval
count overhead is not total economic overhead or an inference speed benchmark.

No new Hub Lab feature is required for this milestone. Keep the three existing
workspace qualification modes as regression gates. Do not promote the loopback
fixture comparator, laboratory notification mapping or controller to production.
The next implementation phase is the bounded Engineering Agent integration
specified in [BA07 Engineering Agent handoff](ba07-engineering-agent-handoff.md).
This does not close the wider BA requirements or authorize live production work.

### BA06D6 — Observe the qualified live recovery in Agent Smoke

Launch `python -u -m tools.byzantine_agent_smoke --run --open` with Docker Desktop
in Linux container mode. **RAG recovery** opens by default; select **Start fresh
run** to provision the disposable lab. Select **Arithmetic verification** in
the left navigation to access the earlier arithmetic simulation, or select
**Bastioned RAG recovery** to return. This launches the same disposable BA06D4 Hub/FDB and
native Btrfs qualification, with separate operator-only observations. There is
no need to start the separate arithmetic Ring 0 bank (`--ring0-worker`).

The run starts paused at the initial committed checkpoint. Step one boundary
or run continuously. Pause is a request to stop at the next observed controller
boundary, not a suspension of in-flight Hub settlement or the Monitor thread.
The Monitor still uses the original controlled sampling and lag. Individual
Ring 0 and retrospective findings are visible as they settle, before the
controller's durable finding/rollback observations. Historical original and
recovered snapshots can be selected to inspect actual file contents and hashes;
these are text previews, not a second execution engine. Credit totals come from
settled sessions; final acceptance requires the original qualification to pass
and the disposable Hub/FDB lifecycle to clean up.

The view uses the smoke host's existing loopback origin and session token.
It accepts only fixed lifecycle actions, not arbitrary Worker queries, paths,
credentials or topology. The trusted controller emits bounded observations;
Agent inputs, retrieval decisions, verification and evaluation are unchanged.
The live history is retained in the UI host for the current run; the existing
qualification report is written under `runtime/reports/byzantine-agent/rag-live`.
Switching experiments leaves the run active; Ctrl+C closes the host and unwinds the
owned qualification. A pause expires after five minutes, and the existing
bounded Docker run deadline still applies. No production isolation or model
inference qualification is implied by this UI.

### BA06D6B — Persistent laboratory shell

The laboratory, rather than either experiment, owns the application navigation.
The default CLI opens Bastioned RAG recovery in a full-page workspace, not a
modal. The collapsible left navigation selects an experiment and then its
observation perspective. The older arithmetic MCEL workbench retains its
existing forms, campaign controls, Monitor and evaluator inspection.

The RAG workspace has persistent live execution controls, an observation
region, an operator-only consequences region and a shared original/recovered
checkpoint timeline. Configuration describes the fixed fixture. Overview, Agent,
Monitor, Stable Hub, Workspace, Lab evaluator, Qualification, Economics and
Run history present the same actual event stream from different perspectives.
The participant views are filtered operator observations, not independent
participant security principals. The Agent perspective does not display the
Hub or evaluator event payloads as Agent evidence.

Selecting a historical checkpoint limits perspective events and consequences
to that observed sequence; the toolbar continues to show the live execution
frontier and the timeline retains all known checkpoints. Follow live returns
to the current frontier. Navigation and historical inspection never issue
execution-control commands. A running experiment stays active when arithmetic
is selected. Start fresh run replaces the current in-memory run only after the
previous run ends; historical qualification files remain on disk. There is no
mid-run reset/cancel action or cross-run report browser in this change.

BA06D6B is a presentation-only change. It does not alter Hub, Agent, Monitor,
Btrfs or recovery qualification semantics. The existing loopback HTTP controls
and participant/evaluator authority boundaries remain unchanged.

### BA06D6C — Agent conversation default

Bastioned RAG recovery opens on the Agent conversation, not the operator event
log. The transcript presents actual settled retrieval keys as right-aligned
Agent requests, actual returned values as left-aligned Worker responses, and
workspace commits and recovery notices inline. A planned next query comes
from the latest observed checkpoint and is explicitly distinguished from a
settled request. Receipt details are available on response cards.

The conversation is a read-only projection of the existing deterministic
fixture's events, not generated dialogue. Invalidation and discarded workspace
annotations only appear after the corresponding rollback is observable. Other
receipts on the discarded branch are not automatically labeled invalid. The
operator-only Monitor findings and wallet exclusion remain in their respective
perspectives and the consequences panel. Execution overview and Run history
retain the raw event stream. Historical observation and all controls retain
their existing semantics. No change to the native qualification is made.

### BA06D7 — Command-driven Bastioned RAG recovery

The interactive RAG recovery experiment now requests a bounded `guide-set`
operation from each Worker. The paid Hub response contains canonical structured
arguments (`argv`) rather than only a retrieved value. A command has the form
`guide-set <requested-guide-field> <value>`. The isolated writer validates the
operation and exact requested field before modifying the workspace. It does not
launch arbitrary executable names, interpret shell syntax, accept filesystem
paths or access the network. The existing guide materializer is the bounded
command handler; its actual writes and measured before/after file hashes are
returned with the execution result. This is a deterministic command language,
not a general shell or neural Worker.

The command-mode query is explicitly bound to the pinned document contract;
Ring 0 compares the settled command with the canonical reference command for
that same query. The injected command at transaction six sets the classification
to inland; it executes successfully but is semantically incorrect. The Agent
continues through checkpoint nine, receives the invalidation, restores checkpoint
five and obtains the corrected coastal command. The original and recovered
branches remain observable. Valid receipts are reused during restart tests.

The Agent transcript distinguishes the fixed user instruction, deterministic
Agent narrative, structured RAG queries and command responses, execution output,
file changes and checkpoint notices. The Monitor perspective displays its own
reference responses and findings. Historical views retain the observation
boundary and do not show later Agent invalidation notices prematurely. The
operator can inspect raw transaction and execution details. No actual user text
entry or model-generated dialogue is implied by the fixed lab instruction.

The existing `--verify-live-rag-workspace` headless qualification remains the
BA06D4 value-retrieval regression baseline. The interactive native controller
selects the new BA06D7 command mode and reports its distinct schema. No
production integration or general-purpose execution authority is introduced.
The command-mode loopback test uses transactional FDB and filesystem doubles;
Chromium projection tests use fixture observations. Native Docker/FDB/Btrfs
execution of the new mode requires operator qualification.


### BA06D7A — Shared conversation interaction

The RAG Agent view uses a fixed bottom composer: send advances to the next
committed checkpoint or rollback rather than each internal observation. The
operator can still step individual events in other views. Pending requests are
shown in the composer, not represented as settled conversation history.
Arithmetic uses the same composer treatment and conversation styling, but
retains its existing arithmetic evidence cards and typed acceptance authority.
Select Manual or Provisional explicitly before sending at an acceptance boundary;
verification and suspicion actions remain on the response card. The non-RAG
experiment does not show RAG commands or execution cards. Historical observations
cannot advance either experiment. The arithmetic workbench's advanced policy
and replay controls remain available. No new command authority is introduced.

### BA06D7B — QEMU-backed shared conversation checkpoint

BA07A1 qualified persistent Btrfs on `/dev/vda` across three independent
Docker/QEMU boots. BA06D7B changes the actual interactive BA06D7A RAG Agent
backend, not its conversation or retrieval logic. Start the existing lab with
`python -u -m tools.byzantine_agent_smoke --run --open`, then Start fresh run.
For unattended qualification use `python -u -m tools.byzantine_agent_smoke
--verify-qemu-rag-workspace` (one command on a single line).

A single networkless QEMU guest runs the existing `Agent`, bounded guide
command writer (non-root), Btrfs, Ledger, and sampled Monitor scheduling
adapter. The original and corrected trajectories use read-only native
Btrfs checkpoints on a dedicated 512 MiB virtual disk. Docker is an
unprivileged, capability-dropped, read-only carrier; the runtime mount is
read-only and the only writable host bind is the run-specific disk directory.
The guest does not mount any host directory. The Hub, settlement, actual Ring 0
verification, wallet authority and UI observation gate remain host-side. The
existing bounded JSON bridge runs over a dedicated virtio serial channel;
serial console diagnostics are recorded separately.

The guest ledger is root-owned outside the checkpointed subvolumes (on the
same private disk, not outside the VM). The Monitor's authoritative Hub
findings are not reverted by filesystem rewind. The original bad branch is
retained, the recovery chooses its ancestor using invalidated transaction
evidence, and subsequent requests are recomputed from the restored state.
The same 9 → 5 → 15 acceptance and 16 logical restart checks still apply.
The UI labels measured guest execution and checkpoints with the actual
filesystem UUID. `native_qemu_btrfs_qualified` is distinct from
`native_docker_btrfs_qualified` and no fallback can satisfy it.

Each RAG run retains `qemu-bastion/disk/workspace.img` and
`qemu-bastion/disk/guest-console.log` alongside `qemu-bastion/backend.json`
under its existing report directory. A successful run deletes generated
runtime/build files, not the disk; each retained raw image is 512 MiB logical
size. A new run allocates a new disk and never formats a retained disk.
Failed runs retain available diagnostics. The headless BA06D4 value-retrieval
and arithmetic experiments retain their existing Docker backend as regression
baselines. This does not yet qualify VM restart/resumption of the full Agent,
crash recovery, hostile guest isolation, or general-purpose execution. The
16 restart checks reopen the logical Agent inside one guest, not 16 VM boots.

### BA06D7C — Live infrastructure observations in the conversation

The shared RAG conversation displays host-originated, non-boundary infrastructure observations during Docker/FDB preflight, native client bootstrap, disposable FDB startup and Hub readiness, Worker enrollment, QEMU guest build and runtime extraction, carrier build, virtual disk allocation, boot, qualification and cleanup. The existing status polling carries the events while these operations are running; the current startup stage and elapsed time are visible without waiting for checkpoint zero. These observations do not consume an Agent turn, advance COW state, change verification authority, or expose arbitrary subprocess logs. Explicit local resource identities and failure classes are reported; raw exception text remains in local diagnostics. Terminal output is retained. No live QEMU qualification is implied by host-side UI tests.


### BA06D7D — Conversation turn accordion

The Agent perspective groups observed infrastructure events, mission and checkpoint zero, each retrieval/receipt/execution/checkpoint transaction, and rollback notices into independently expandable groups. Auto-shrink is enabled by default: the newest group remains open and earlier groups collapse to a summary. Operators may override an individual group, expand or collapse all, or disable auto-shrink; manual group and nested evidence selections survive live event updates and view changes within a run. Re-enabling auto-shrink resets group overrides. New runs clear previous group selections. Original and recovered transactions remain distinct; collapsed summaries retain invalidated/discarded/recovery status based on the observed recovery notice, not private Monitor findings. Historical checkpoint selection still restricts the underlying observations. This is a presentation-only change: no changes to Agent execution, QEMU, COW, settlement or verification.

### BA06D7E — Recursive conversation compression and authority reconciliation

The Agent conversation is a lossless presentation tree over existing observed
records, not a second event store or a model-context compactor. Closed widgets
occupy one 20-pixel text line (`>`); a turn or infrastructure section is a
second-level fold (`>>`). Four adjacent completed historical turns with the
same branch and disposition form a higher-level fold. Repeat the rule at each
level without a fixed depth limit. Do not group across gaps, recovery boundaries,
branch changes, invalidation/discard disposition changes or the active turn.
Manual selections persist across polling, and the newest turn is open by
default. Expand all and collapse all operate at every level. The original
observations, receipt identities, execution details, checkpoint identities and
historical cutoff remain unchanged. The grouping factor of four is a UI policy,
not a trust, verification or recovery parameter. The fixed 15-step workload is
unchanged; longer histories in browser tests are synthetic projection fixtures.

The lab remains a bounded command retrieval experiment, not a substitute for
mounted RAG V4 or the Engineering Agent. See the [RAG integration gap and
qualification gates](agent-rag-evaluation.md#ba06d7e-integration-gap-and-qualification-gates).

### BA08A — deterministic prompt-to-completion mission

Launch the same laboratory with `python -u -m tools.byzantine_agent_smoke --run --open`. In the Agent conversation, enter `Build the travel guide and prepare it for review.` (or choose **Use example**) and press Send once. This is an explicitly bounded natural-language mission alias for the existing guide-command fixture, not general intent classification or live neural inference. Unsupported prompts are rejected before infrastructure starts. The existing Start stepped run / empty Send diagnostic remains available. A prompt starts the existing server runner in continuous mode; the user need not release each checkpoint. The existing Pause controls retain their diagnostic meaning.

The unchanged BA06D7 live runner owns actual disposable local FDB, Hub, deterministic Worker receipts and settlement, independent Ring 0 verification, QEMU guest execution and native Btrfs COW. The experimental fault is the wrong classification command at step six. The Monitor's delayed finding invalidates the transaction after checkpoint nine; the Agent branches at five, rederives its dependent queries and completes corrected checkpoint fifteen. The mission controller does not provide an answer key or a second recovery algorithm. It requires the runner's positive live qualification, the observed rewind and corrected final checkpoint, and a matching independently evaluated workspace digest before returning a success response. Logical restart/receipt reuse remains part of the existing qualification. Failure also returns control, with a diagnostic rather than a fabricated success. The user prompt and terminal outcome are projected into the same recursively compressed conversation; the terminal result stays visible until a successor replaces it. The next prompt begins a fresh disposable mission, not a continuation of the prior VM. Mission metadata and terminal result are stored in `runtime/reports/byzantine-agent/rag-live/ba08-*/mission.json`; underlying runner reports and retained disk are in that mission directory. This is not general RAG V4 integration, production security qualification, or a demonstration of recovery across guest process death. Host and browser fixture tests do not count as a live Hub/QEMU pass.
