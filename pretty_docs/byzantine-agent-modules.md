# Byzantine Agent — Module Design and O/F/M Traceability

**Status:** BA03 design, not implementation. [O](byzantine-agent-requirements.md) governs [F](byzantine-agent-functionality.md); M identifies owners and integration gaps. Source basis: `main_computer_test-20261214-153133.zip` and the supplied Space Captain archive, as available on 2026-12-14. Existing paths named here were located in the main repository snapshot; proposed paths are explicitly marked. Presence of source is not evidence that a contract is qualified.

## 1. Ownership law

Prefer one coherent agent domain service over a service per faculty. Start with cohesive modules in the existing Python repository, a single durable state authority and thin adapters. Do not introduce a second marketplace, independent permission system, standalone RAG database with competing admission authority, or alternate MCEL renderer. Extract reusable production logic from bounded harnesses only after testing compatibility and ownership. Test fixtures remain outside production logic. Module filenames below are proposed seams, not commitments to premature file proliferation.

| M ID | Owner / proposed location | F coverage | Current evidence and gap |
| --- | --- | --- | --- |
| BA-M01 | Proposed agent domain coordinator, `main_computer/ai/byzantine_agent/` | F01–F02, F18–F19 | LRA fixed-workload lifecycle exists; general session/mission and cognition interface missing |
| BA-M02 | Existing Bastion and RAG authority, `main_computer/ai/rag/agent_bastion.py`, `control.py`, `orchestration.py` | F03, F14–F15 | AgentBastion is a logical read-only snapshot/admission boundary, not an OS sandbox; extend intended-use trust gating without claiming existing containment beyond its scope |
| BA-M03 | Proposed computation interface within agent domain, calling existing provider and marketplace owners | F04–F05, F12, F17 | Existing local Worker and requester pathways; deterministic contract and general live integration not qualified |
| BA-M04 | Proposed durable agent-state/evidence implementation within agent domain | F06–F10, F13–F14, F16, F18 | LRA SQLite recovery and review examples are bounded; canonical query/response and trust/dependency lifecycles missing |
| BA-M05 | Proposed shared trust/verification policy in agent domain, informed by WEC | F07–F13, F19 | WEC trust/population/exposure/cascade experiments exist as models; no qualified live trust or verification service established |
| BA-M06 | Proposed bounded direct-user proposal/approval coordinator within agent domain, delegating final permission to existing authority | F03, F20–F23, F18 | LRA review decisions are useful precedents; manual/conditional/provisional contracts not implemented |
| BA-M07 | Proposed `mcel_apps/byzantine-agent/` canonical package and shared MCEL ports | F20, F24 | Space Captain paired source and existing compilation/host machinery provide precedent; BA04A canonical package implements experimental form and recorded WEC observations; Agent integration remains missing |
| BA-M08 | Proposed `tools/byzantine_agent_smoke.py` and laboratory host adapter | F05, F24–F25 | Space Captain playable host and Hub Lab exist; BA04A bounded WEC experiment host exists; integrated Agent and Hub adapters remain missing |
| BA-M09 | Independent evaluation under the existing test/acceptance system | F09–F12, F18–F19, F25 | LRA05B and WEC evidence inform qualification; independent scoring, integrated browser and host parity still required |

Cross-cutting requirements: BA-M02 retains admission ownership, BA-M03 delegates financial and execution reconciliation to authoritative providers, BA-M04 stores committed agent state rather than inventing external ledger facts, BA-M07 presents rather than calculates truth or permissions. M05 owns assessment policy, not privilege grants. M08 cannot bypass the same gates used by the application.

## 2. Existing source inventory and reuse decisions

| Inspected existing path | Observed role | Reuse decision |
| --- | --- | --- |
| `main_computer/ai/rag/agent_bastion.py` | `AgentBastion` validates approved source manifests, uses separate quarantine/knowledge SQLite stores; comments explicitly disclaim OS sandbox | Reuse scoped admission and owner-only state assumptions; assess compatibility before adding trust metadata or access contracts |
| `main_computer/ai/rag/engineering_workload.py` | Bounded engineering workload support | Reuse known benign documentation fixtures; do not generalize to unrestricted work |
| `main_computer/ai/rag/requester_workload.py` | Requester workload case verification using `_LabGateway`, `_Oracle`, `_Hub`, `_Replay` test scaffolding | Reuse contract/case ideas, not fixture classes as a live transport |
| `main_computer/requester_spend_guard.py` | Existing requester spending guard source | Preserve independent budget/spend authority; confirm actual integration in acceptance |
| `tools/lra04a_documentation_recovery.py` | Transaction, capture, advance, status for fixed workload | Reuse persistence lessons; consolidate only proven compatible common logic |
| `tools/lra04b_documentation_interruption.py` | Bounded interruption experiment | Reuse recovery tests; actual interrupted live inference remains a separate gate |
| `tools/lra04c_review_lifecycle.py` | Begin, record, decide, status, list reviews | Reuse lifecycle patterns; expand to frozen deferred conditions only after contract tests |
| `tools/lra04d_documentation_integration.py` | Bounded local Worker + persistence integration | Local inference baseline, not a general agent runtime |
| `tools/lra05a_requester_documentation.py` | Bounded requester handoff and record import | Preserve evidence validation, replace manual receipt path entry with qualified automated collection |
| `tools/lra05b_acceptance.py` | Unified bounded acceptance, `acceptance(root, execute=...)` | Preserve existing regression and mode labels; no evidence of live settlement |
| `tools/stable_hub_lab/ring3_trust_model.py`, `ring3_trust_population.py` | Synthetic trust model/population | Baseline experiments only; no live reputation authority assumed |
| `tools/stable_hub_lab/ring3_trust_exposure.py` | `ExposurePolicy`, `SecuredLedger`, exposure experiment | Compare temporal trust policy and outstanding reliance in controlled fixtures |
| `tools/stable_hub_lab/ring3_verification_cascade.py`, `ring3_verification_adaptive.py` | Synthetic cascade and `ScopedProvider`/`MockScopedEvidence`/`AdaptivePolicy` | Reuse experiment interfaces and evidence distinctions; adapt only after explicit source/contract and calibration review |
| `tools/stable_hub_lab/ring3_adaptive_profiles.example.json` | Hypothetical verifier profiles | Label costs/recall synthetic, not real capability claims |
| `tools/stable_hub_lab/run_lab.py` | Existing topology, cluster lifecycle, verification and worker/market stress helpers | Reuse the lab lifecycle and existing authorized Requester path; no replacement Hub or new live funding |
| `mcel_apps/space-captain/mcel.app.json`, `application.html`, `application.js`, `requirements.md` | Canonical paired-source candidate using typed state, external capabilities and HTML bindings | Follow package format; do not copy the game presentation or game engine |
| `main_computer/mcel_space_captain_host.py`, `mcel_space_captain_play.py` | Generated observation host, playable session around native authority, browser host | Reuse host/session separation and committed observations; specialized game JS is not a required pattern for new general semantics |
| `game_projects/space_captain/tools/mcel_space_captain_play_test.py` | Browser functional checks and revision waits | Reuse test structure for real generated app and state revisions |
| `main_computer/mcel_app_compile.py`, `mcel_knowledge/semantic_template_pipeline.py`, `mcel_semantic_generated_host.py`, `mcel_semantic_application_shell.py` | Existing compilation, semantic planning and host machinery | Use canonical compiler and runtime; confirm each proposed capability rather than assume supported |
| `main_computer/mcel_applications_registry.py`, `viewport_routes_mcel.py`, `tools/mcel_requirements_registry.py` | Existing application/route/requirements authority machinery | Eventual registration and acceptance only after evidence; no early production exposure |
| `pretty_docs/agent-rag-module-map.md` | Existing mounted/shared retrieval and provider ownership map | Preserve actual owners, resolve precise provider call interfaces in BA04 before integration |

A source inspection of selected modules and path inventory is not an exhaustive call-graph or security audit. In particular, existing provider adapters have not been qualified for identical-byte inference across hardware, and no live generalized Hub dispatch is claimed. Exact code integration and reuse feasibility are BA04/BA07/BA08 gates.

## 3. Canonical state and interfaces

M01 coordinates approved state transitions; M04 stores versioned events, projections and retained payloads. M05 assesses and proposes verification; M02 independently evaluates admission/retrieval/permission in conjunction with existing authority; M03 reconciles computation and financial evidence; M06 handles approval conditions. The model does not write canonical records directly. Public observations are redacted projections with explicit evidence class and revision. Untrusted returned text is inert data.

Proposed logical operation families (not runnable API paths):

| Family | Owner | Contract |
| --- | --- | --- |
| inspect mission/session/result/claim/queue/participants/resources/corrections | M01/M04 | Read-only authorized projection; consistent revision |
| submit bounded question, pause/resume/cancel, propose further inquiry | M01 | typed request, mission and expected revision, validated independent scope |
| request eligible check, assess/reassess, retrieve scoped context | M05/M02 | target identity and policy, evidence and disposition, no implicit funding |
| inspect withheld proposal, approve mode, cancel deferred condition | M06 | frozen identity, direct-user authorization, criteria, expiry and independent final gate |
| reconcile computation/condition, record correction/receipt | M03/M04/M06 | committed lifecycle and idempotency, no fabricated external state |
| configure lab, start/reset/advance fixture, evaluate/report | M08/M09 | separate lab-only authority, reproducible experiment identity, no real permission effects |

Choose storage after reviewing existing Bastion/LRA compatibility. Proposed minimum is local SQLite transactions with owner-scoped payload storage and append-only assessment revisions, not a separate server. Keep storage and serialization replaceable behind repository interfaces. Do not store private keys or unrelated prompt material in reports. Database migrations, interruption, concurrent event application and disposition require explicit tests.

## 4. O/F/M matrix

Ranges are inclusive and retain the original O identifiers. Every operation has principal F and M coverage; consult the F catalog for full cross-cutting relationships. All rows are *specified*, not implemented/qualified as an integrated agent.

| O identifiers | Principal F | Principal M | Acceptance |
| --- | --- | --- | --- |
| O01–O02 | F01, F03, F18, F24 | M01, M02, M04, M07 | A01, A06 |
| O03–O05 | F01–F02, F19 | M01, M05 | A01, A07, A10 |
| O06–O07 | F01, F18 | M01, M04 | A01, A06, A10 |
| O08–O09 | F03–F04, F06 | M02–M04 | A02, A08, A16 |
| O10–O12 | F04–F06, F17, F24 | M03–M04, M07 | A02, A09, A16 |
| O13–O14 | F07–F09, F12 | M04–M05 | A03, A11–A12 |
| O15–O16 | F09–F10 | M04–M05 | A04 |
| O17–O18 | F07–F10, F13 | M04–M05, M09 | A03–A04, A12 |
| O19–O20 | F03, F14–F15 | M02, M04 | A05, A17 |
| O21–O22 | F13–F16, F19 | M01–M02, M04 | A05, A15 |
| O23–O24 | F02, F11, F16, F19, F24 | M01, M04–M05, M07 | A05, A07, A10 |
| O25–O26 | F05, F17, F24 | M03–M04, M07 | A09 |
| O27–O28 | F05–F06, F18 | M01, M03–M04 | A06 |
| O29–O30 | F19, F24–F25 | M01, M07–M09 | A07, A21–A22 |
| O31–O32 | F07–F10 | M04–M05 | A11–A12 |
| O33 | F11 | M05 | A13 |
| O34–O36 | F04, F06, F12–F13, F16, F18 | M03–M05 | A14–A16 |
| O37 | F03, F14–F15 | M02, M04 | A17 |
| O38–O39 | F20–F21, F03 | M02, M06–M07 | A18 |
| O40–O41 | F22–F23, F09–F10 | M05–M07 | A19 |
| O42 | F18, F21–F23 | M01–M02, M04, M06 | A20 |
| O43–O44 | F24–F25 | M07–M09 | A21 |
| O45 | F24–F25 | M07–M09 | A22 |

BA-A08 (independent authority) applies across the matrix. Qualification must report per requirement, evidence class, assumptions, and gaps; passing a fixture or compiling MCEL does not establish production functionality. See [qualification](byzantine-agent-qualification.md).

## 5. BA04A implementation ownership

`mcel_apps/byzantine-agent/` owns the paired semantic head (BA-M07). `tools/byzantine_agent_smoke.py` compiles and hosts it and delegates its two typed capability operations (BA-M08). `tools/byzantine_agent_experiments.py` owns bounded experiment configuration, orthogonal design generation and campaign/replay persistence, invoking the existing WEC04B engine, not a duplicate verifier. `tools/stable_hub_lab/ring3_verification_adaptive.py` accepts an optional observer of actual evaluated cases; the original behavior is unchanged when no observer is provided. The shared MCEL runtime has a host-supplied multiline presentation option for typed textual fields; it is not a second renderer or permission mechanism. General admission of this presentation extension and the full Agent state/Hub integration remain open. This is a fixture-only module slice, not BA-M01–M06 completion.

### BA04B implementation ownership

`tools/byzantine_agent_live.py` owns the bounded offline campaign lifecycle, SQLite observation journal, per-campaign OS writer lease and deterministic prefix reconciliation. `tools/byzantine_agent_experiments.py` remains the experiment planner and WEC evaluator adapter. `tools/byzantine_agent_smoke.py` owns local host/session authority and the polling transport through canonical typed semantic intents. `mcel_apps/byzantine-agent/application.{html,js}` owns the semantic regions/forms. The shared operational renderer supports host-supplied enum submit variants and row-based operation messages without introducing a second frontend or an application-specific policy engine. Reports stay within the existing campaign directory; `observations.sqlite3` is an incremental journal and final run JSON/manifest formats remain compatible. Actual Stable Hub Lab adapters and longitudinal Agent state remain unimplemented.

## BA06D4 — qualified laboratory ownership and integration boundary

The [BA06D closeout](byzantine-agent-mcel-lab.md#ba06d1d4--hub-lab-research-closeout-2026-12-16)
records bounded live recovery on 2026-12-16. The following is observed source
ownership (not a new production module map):

| Existing owner | Scope |
| --- | --- |
| `tools/stable_hub_lab/bastion_cow.py` | Disposable native Btrfs controller |
| `tools/stable_hub_lab/bastion_rag.py` | Bounded typed retrieval workspace, checkpoint and receipt lifecycle |
| `tools/stable_hub_lab/rag_live.py` | Lab-only live session association and transaction findings |
| `main_computer/stable_hub_blackball.py` | Hub-owned evidence-based exclusion, with scoped reference contracts |
| `main_computer/stable_hub_lab_rag_contract.py` | Loopback laboratory deterministic reference contract |
| `main_computer/ai/rag/agent_bastion.py` | Existing Engineering Agent verified-admission authority; unchanged |
| `tools/lra04d_documentation_integration.py`, `tools/lra05a_requester_documentation.py`, `tools/lra05b_acceptance.py` | Existing bounded review and acceptance seams; integration pending |

Reuse these boundaries in the [BA07 handoff](ba07-engineering-agent-handoff.md).
Do not import lab-only routing, fixture truth or evaluation identities as
operational authority. No new wallet, alternate knowledge authority or
production runner is established by this closeout.
