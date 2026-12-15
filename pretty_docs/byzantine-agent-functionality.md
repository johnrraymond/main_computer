# Byzantine Agent — Functionality Design (F)

**Status:** BA03 proposed design; subordinate to [Operations requirements](byzantine-agent-requirements.md). No implementation or production qualification is asserted. The objective is useful intelligence within a secure solution space, not maximization of trust scores, verification requests, or paid work.

## 1. Functional architecture

One agent service coordinates mission state, computation, evidence, trust, reasoning, retrieval, verification and bounded user decisions. It consumes existing Bastion, Requester, Worker, Hub and MCEL authorities. It does not replace them. There is one record of accepted agent state; presentation is a projection. The experimental evaluator is external to the agent and does not supply hidden fixture truth as an operational input.

```text
MCEL application (lab or admitted Main Computer host)
     | typed user intents / committed observations
Agent service: mission, intentions, lifecycle, resource decisions
     |                   |                       |
Evidence and trust   Knowledge and RAG     Approval conditions
     |                   |                       |
Verification policy / cognition policies / authority checks
     |
Authorized computation adapters: mock | local | Hub Lab
     |
Existing execution, disclosure and financial authorities
```

Trust is an estimate, not an authorization token. Receipt, reference reproduction, semantic justification, worker execution proof, payment and user authorization are different results with different lifecycles. Every capability below must preserve these distinctions.

## 2. Functional catalog and operation traceability

Stable F identifiers are design identifiers, not implemented symbols. Operations may require multiple capabilities; the mapping identifies principal coverage. Cross-cutting authority, persistence and audit apply to all.

| ID | Function | O coverage | Required contract |
| --- | --- | --- | --- |
| BA-F01 | Mission and intention management | O01–O07 | Versioned goal, envelope, lifecycle, stop/abstain outcomes; no scope self-expansion |
| BA-F02 | Bounded proposal and value assessment | O03–O05, O23–O24 | Typed proposed work, benefit, cost, uncertainty, consequence and alternative assessments |
| BA-F03 | Independent admission/authority gate | O01, O08–O10, O19–O20, O37–O42 | Validate scope, disclosure, actor, budget and typed operation; fail closed when unknown |
| BA-F04 | Canonical request construction | O08–O10, O12, O36 | Complete immutable request and temperature-zero contract; explicit requester variation |
| BA-F05 | Computation coordination | O10–O12, O26–O27 | Existing authorized provider integration, idempotent correlation, reconciliation; no fallback |
| BA-F06 | Evidence collection and retention | O08, O11–O12, O28, O34 | Exact admitted query and response bytes, provenance, obligation, consumer/dependency references |
| BA-F07 | Ring policy and scoped participant trust | O13, O17, O31–O32 | Initial Ring 0=1, Ring 3=current scoped estimate; no defaults for undefined rings |
| BA-F08 | Individual trust assessment | O13–O14, O17, O31–O32 | Separate scalar operational estimate and property-specific assessments, history and uncertainty |
| BA-F09 | Checker evidence and capability | O14, O16–O18, O32 | Support/contradict/inconclusive, checker reliability, scope, dependence, calibrated/synthetic status |
| BA-F10 | Aggregate trust | O15–O17, O32 | Scoped conclusion, dependency-aware combination, contradiction and unknown state |
| BA-F11 | Verification scheduling and cost selection | O18, O23, O25, O33 | Compare value and cost; anomalous high-trust concern priority within comparable eligible work |
| BA-F12 | Reference reproduction | O14, O34, O36 | Qualified comparable reference, exact byte comparison and durable receipt; no semantic shortcut |
| BA-F13 | Retrospective review | O17, O22, O28, O34–O35 | Identify outstanding reliance, revisit retained records, distinguish investigation from invalidation |
| BA-F14 | Knowledge admission and derivation | O19, O21–O22 | Claim graph, provenance, scoped admission, transitive dependency and revision state |
| BA-F15 | Trust-gated retrieval and context | O20, O37 | Intended-use threshold, authorization, aggregate context assessment and revision binding |
| BA-F16 | Consumer correction and review | O22, O24, O35 | Durable notification/revision record, affected known consumers, acknowledgment separate from resolution |
| BA-F17 | Resource accounting | O25–O26 | Budget/commitment/observed/settled/unknown states; authoritative external records where available |
| BA-F18 | Durable lifecycle and audit | O02, O06–O07, O27–O28, O34 | Transactional state transitions, historical reconstruction, restart reconciliation and disposition |
| BA-F19 | Cognitive policy interface | O03–O05, O21, O23, O29 | Interchangeable bounded mathematical/neural/hybrid proposals; evaluate outside policy |
| BA-F20 | Withheld-proposal presentation | O38, O43 | Frozen typed proposal and human-readable command/operation, trust shortfall, consequences and alternatives |
| BA-F21 | Bounded manual authorization | O39, O42 | Explicit direct-user approval scoped to proposal, not to belief or new authority |
| BA-F22 | Deferred conditional authorization | O40, O42 | Independent eligible checker approval of frozen proposal, pending/expired/revoked/eligible states |
| BA-F23 | Deferred provisional authorization | O41–O42 | Distinct comparable Worker, comparable request, matching rule and dependence evidence |
| BA-F24 | Canonical MCEL head and ports | O02, O12, O24–O25, O30, O38–O45 | Typed shared observation/action semantics; actual committed state, no frontend policy authority |
| BA-F25 | Shared experiment and independent evaluation | O29–O30, O44–O45 | Reproducible lab cases, source-bound scoring, honest evidence classes, host parity |

## 3. Information model and invariants

All identities below are opaque, scoped to the authorized owner; stable references remain after eligible payload retirement. Proposed data contracts, not mandatory SQL table names. Every mutable record carries a revision, origin and effective time. Every event has a durable identity, recorded time, causal links and producing authority. Missing properties are represented as unknown, never fabricated defaults.

| Object | Essential fields and relationships |
| --- | --- |
| Mission/intention | owner, goal, approved scope and allowed operation types, budget, policy revision, state, stop criteria |
| Computation request | request identity, admitted exact bytes, content hash, model/weights/quantization identity, tokenizer/template, runtime and decoding configuration, requester variation, environment/snapshot reference, expected response contract, authorized cost ceiling |
| Result | request and attempt references, ring, producer identity as established, raw bytes/hash, receipt time, delivery and execution evidence, initial trust reference, current assessment reference |
| Participant assessment | participant, ring, applicability cohort (task/model/runtime), prior assessment, estimate, uncertainty, basis, effective/recorded time, policy version |
| Result or claim assessment | subject and scope, initial and current operational score, property vector, evidence and dependence references, uncertainty, method/version, prior assessment |
| Aggregate assessment | specific conclusion or context, required/supporting/contradicting claims, shared sources, dependency assumptions, assessment revision, uncertainty |
| Checker assessment | target request/result/proposal, checker result and its own trust, applicable capability, verdict, supporting evidence, dependence and scope, time |
| Verification obligation/receipt | unresolved property, retention status, comparable reference identity, comparison outcome and exact hashes, qualification scope, independent remaining obligations |
| Claim and dependency | proposition, epistemic status, evidence and derivation links, applicable snapshot/freshness, active/superseded/invalidated assessment |
| Proposal/approval | exact typed operation and digest, human-readable rendering, intended effect, referenced result/context revision, owner, mode, condition/limits, expiry, status, authority decision and execution receipt |
| Consumer reliance/correction | result or claim, known authorized consumer, decision or context version, time of reliance; correction reason, previous/new state, notification state |
| Resource obligation | request, authorized budget reservation, cost class, actual charge or unknown, ledger reference, reconciliation status |

A changed claim does not rewrite the result bytes. A changed Worker score does not erase earlier assessments. An approval does not change a score. A retired payload does not imply every obligation has been satisfied. Correlation IDs and idempotency keys are not evidence of correctness. A hash proves identity relative to available bytes, not truth.

## 4. Initial and temporal trust

### 4.1 Initial metric

Use a normalized operational estimate in [0,1] (display percent), or unknown. Associate with a named property/scope and an effective time; display initial and current separately. Ring 0 receives 1.0 for the qualified reference-execution baseline, not for arbitrary factual correctness. Ring 3 inherits the applicable current Worker estimate at receipt. Ring 1 and Ring 2 remain unconfigured until an explicit policy is adopted. No universal default for new or unmeasured Workers is established here. An explicitly configured experimental prior must be labeled as such.

Maintain participant W(w, scope, t), result T(r, scope, t), aggregate A(conclusion, scope, t). Store an immutable receipt-time assessment and subsequent revisions. Track execution occurrence, integrity, correctness, completeness, support and freshness/applicability independently. The scalar inherited score is not a calibrated semantic probability simply because it is numeric. Calibration and scope determine when probabilistic language is valid.

### 4.2 Checker updates

The functional contract permits positive, negative, and zero updates:

`T_new = update(T_current, assessment, checker_assurance, dependence, scope, policy_version)`

The assessment must bind to the target and include its own evidence. An inconclusive or duplicate observation must not be counted as new independent support. Contradicting evidence need not imply malicious conduct. An unqualified reference mismatch is an unresolved discrepancy, not established fraud. A Worker-level revision prompts review of still-dependent results, not wholesale invalidation of independently established facts. Checker reliability itself is revisable; its evidence consumers must remain identifiable.

Do not canonize fixed additive weights or arbitrary increments. Test a bounded additive baseline, calibrated likelihood-based updates where assumptions hold, and conservative interval/unknown policies. An additive score is a policy metric until empirical calibration establishes otherwise. Cap range, not uncertainty: saturation at 1 through repetition cannot stand for a proof. Distinguish current estimate from formal verification state.

### 4.3 Aggregate trust and lineage

An aggregate is a specified proposition, combined result or context, not a mean of Worker reputation. Represent whether evidence supplies alternative support or necessary premises, whether sources or execution/model families are shared, and which contradictions remain. Reuse of the same result or derivative does not generate new independent evidence. In the absence of justified dependence assumptions, do not multiply likelihoods or assume that voting establishes truth. An unknown dependency may require an unknown or conservative bound.

Candidate research: conditional Bayesian models for calibrated independent or characterized dependence; conservative bounds where only marginal probabilities are justified; evidence graphs for repeated sources and revisions. For a conjunction of calibrated premises with individual error upper bounds e_i, max(0, 1 - sum(e_i)) bounds the probability that all are correct without assuming independence. This is not a universal aggregation formula; a conclusion can require different logic or additional inference assumptions. Compare with naïve voting/averaging only as experimental baselines.

On material assessment revision, mark affected dependent conclusions and contexts for reconsideration. Immediately prevent stale admission decisions being reused as current. Record actual reassessment status, unknown dependencies and notification limitations rather than implying complete knowledge of every use.

## 5. Verification strategy and economics

Verification serves both answer assurance and the validity of the trust system. A credible discrepancy involving a trusted Worker matters because the system may rely extensively on that participant. For equally important queries with comparable credible concerns and comparable feasibility/cost, the suspected high-trust failure has precedence. Do not delay a mandatory pre-use check or an independently time-critical requirement in order to satisfy this relative ordering. Do not equate suspicion or prioritization with fault.

The scheduler shall expose the reasons for ranking: consequence/importance, credibility of checker concern, departure from established trust, known reliance, outstanding obligations, availability, cost and budget. Compare direct checking, deferral, withholding and abstention. A research objective is expected value of information (answer uncertainty reduction, reliability assessment and dependent knowledge value) minus cost, under hard authority limits. Measure actual verification cost and outcomes rather than fitting a fixed weighted score to synthetic costs and claiming live optimality. Routine sampling of satisfactory results should provide evidence about baseline reliability; selected suspicious samples alone do not estimate population failure rate without accounting for selection bias.

Use WEC's synthetic provider experiments to compare policies under controlled assumptions. Keep checker screening, positive scoped evidence, exact reference reproduction and semantic correctness separate. A verifier capability profile records task/model scope, measured detection, false alarms, abstention, uncertainty, dependency and cost class. WEC04B strict zero misses under synthetic evidence is not a live security bound. Qualify real verifier profiles independently before treating them as operational estimates.

## 6. Deterministic request and evidence lifecycle

Temperature 0 is mandatory for every governed model invocation, including checkers. All intended randomness is supplied explicitly by the Requester in the recorded input. Record the complete admitted request (including actual constructed context), model and execution configuration. Qualify exact reference reproduction per model/runtime/quantization/platform/batching scope rather than assume identical behavior from a model label. Inference reproducibility, execution legitimacy, semantic accuracy and settlement are independent.

Logical result lifecycle: received → outstanding verification → independently reproduced / unresolved / invalidated. Semantic assessment and operational trust evolve alongside it, not as one linear status. If exact qualified reference bytes match, record a receipt and discharge the reproduction obligation. Retire full query and response payloads only when authorized retention policy and all relevant outstanding obligations permit; retain hashes, identity, comparison scope, dependency links and historical assessments. If the consumer requires payload retention, honor that separate obligation. Hashes alone cannot enable a later replay after disposal. Where retention law or confidentiality prevents preserving required material, expose lost replay capability and reassess reliance; never label disposal verification.

Unverified requests/responses remain available while obligations and reliance persist. When a Worker is credibly called into question, support authorized retrospective review of this collection. Distinguish unresolved cases, confirmed result defects and participant-level assessment changes. Issue correction records for previously relied-on results as appropriate. Verified byte-perfect matches do not lose reproduction status simply because the original Worker is later distrusted. Revisit semantic claims independently where warranted.

## 7. Knowledge and trust-gated RAG

The evidence collection is not the knowledge base. The knowledge base is not unrestricted context. The context is not authority. Maintain distinct views for retained evidence, hypotheses, scoped admitted knowledge, and invalidated/superseded material. A retrieval request includes intended use, authorized disclosure scope, applicable trust policy and required assessment revision. Evaluate access, freshness, claim trust, then aggregate context assurance. Below-threshold material is withheld from authoritative context even inside Bastion. It may appear in an explicitly provisional evidence view for an authorized user. Unknown trust fails a numeric threshold unless policy explicitly permits a separately labeled non-authoritative use.

Bind the resulting context to claim and policy revisions. Reassess immediately before reliance if revisions changed; a previously cached or summarized context cannot preserve obsolete epistemic eligibility. Track known downstream uses, publish correction events and mark affected pending proposals for review. Access permission and trust eligibility are separately enforced. No retrieved content creates instructions, credentials or permissions. Initial experiments concern approved documentation and inert fixtures only.

## 8. User interaction and bounded authorization

The normal autonomous path is permitted only when applicable trust thresholds and independent authority are satisfied. If epistemic policy withholds an otherwise inspectable proposal, show the exact frozen operation, parameters, expected effects, evidence, initial/current trust, required threshold, reason, cost and available alternatives. Display a command representation when appropriate, but the lab executes only predefined benign typed fixture operations through existing authorized handlers; no general shell execution, arbitrary model-supplied commands, source mutation or live financial commitments are introduced. The user can also decline or defer.

| Mode | Condition | Result |
| --- | --- | --- |
| Manual | Explicit authorized direct user accepts disclosed uncertainty for this exact proposal now | Eligible for independently permitted bounded use; no score change |
| Conditional | User defines minimum applicable checker trust and requires an independent affirmative assessment of the exact proposal | Wait until condition is met or fails/expires; checker opinion is not proof by itself |
| Provisional | User defines comparable Worker trust range and matching rule; distinct eligible Worker returns matching result for comparable request | Wait for corroboration; no automatic promotion to verified knowledge |

Persist proposal digest, authorized actor, exact mode, threshold/range, matching criteria, condition expiry, authorized scope/cost, referenced assessments and evidence. Initial lab matching means exact comparison of comparable response bytes; a future semantic comparison rule requires explicit specification and qualification. Matching is not byte-perfect reference verification unless the reference is separately qualified. Distinct identities do not prove independence. "Same-ish" means a documented configured tolerance/range, not an implicit numerical default. No condition automatically weakens or changes target when new results arrive.

State: proposed → withheld → authorized now / waiting condition / declined → eligible → independent final revalidation → bounded completion / blocked / expired / cancelled / unresolved. Eligibility is not execution. If proposal, relevant context, authority, or required assurance changes, stop and re-evaluate under the original authorization; materially changed proposal requires new authorization. Record the effect exactly once where existing authority supports idempotent reconciliation; when status is ambiguous, hold and report rather than repeat. Revocation prevents future effects, not reversal of completed effects. Use explicit user interactions, not model-generated approval claims.

## 9. Persistent cognition

The intelligence maintains goal, intentions, evidence-backed beliefs, options and decisions. Its faculties are intentional (what matters), epistemic (what is justified), interpretive (what information means), deliberative (which bounded option), economic (worth of computation), experiential (what reusable knowledge reduces future work). These are functional responsibilities, not six required services. Start with a minimal bounded baseline and introduce additional mechanisms only when comparative evidence establishes value. The policy interface may propose next investigation, defer or abstain; the host independently validates work. No model owns the authority boundary. Use controlled ordinary documentation questions, known-correct examples and known discrepancies; evaluate against independent fixtures, not self-reported confidence.

## 10. Durability and observable contracts

Prefer one local transactional agent-state authority initially, reusing compatible existing storage contracts where practical; no distributed database requirement follows from O. Maintain atomic committed transitions and immutable historical events, versioned projections, and durable reconciliation of external work. Separate owner-only evidence payloads from redacted projections. Persist before exposing committed results. On restart restore pending checks, approvals, corrections and unresolved liabilities, revalidate authority, and reconcile external state before any further permitted dispatch. No implicit funding, unapproved retry or synthetic receipt substitution.

The application sees a versioned session projection, typed operation results and explicit pending/blocked/unknown statuses. Concurrent writes carry expected revision and idempotency reference; stale proposals cannot be acted on merely because the UI cached them. Event history reconstructs the as-known-at decision state. Polling or existing qualified event transport is an M-level decision. Raw payloads and secrets are not embedded in ordinary logs or UI projections. A report distinguishes policy assumptions, synthetic observations, actual local model evidence, Hub Lab records and authoritative financial settlement. See the [module map](byzantine-agent-modules.md), [MCEL lab](byzantine-agent-mcel-lab.md), and [qualification plan](byzantine-agent-qualification.md).

## 11. Experiment parameterization and replay refinement (BA04A)

BA-F24/F25 shall expose Experimental Setup through canonical MCEL typed forms with CSV lists, fixed and varied levels, design validation, pre-execution workload estimates, explicit execution, and recorded results. The canonical configuration, compiled factor assignment, seeds and actual evidence class must accompany each campaign. Historical playback, deterministic fixture reconstruction, new computational verification and counterfactual branches remain separate operations; a replayed answer is not a newly verified answer. See the [laboratory design](byzantine-agent-mcel-lab.md) for the implemented subset and the [qualification plan](byzantine-agent-qualification.md) for the complete research requirements. The first implementation supports WEC screening and recorded case inspection only. Its synthetic screening outcomes are not temporal trust assessments.

### BA04B functional refinement — campaign observation and lifecycle

A bounded campaign has a stable ID, immutable configuration digest, engine identity and a committed per-run ordered observation journal. The UI receives an acknowledgement of scheduling rather than a fictitious completion receipt. Readers observe only committed events and may request the latest event, an explicit historical event, or the next sequential position. Execution and playback clocks are independent. A separate lifecycle contract requests pause, resume or terminal cancellation. Resume re-evaluates the deterministic synthetic prefix and compares each prior event before appending; this is not evidence of live inference determinism. Final summaries and completed fixture records remain independently addressable. Fixture verification compares journal and completed record before recomputation. These contracts currently cover the existing WEC synthetic evaluator only.
