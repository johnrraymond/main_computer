# Byzantine Agent — Operations Requirements

**Status:** BA03 revision of the draft governing Operations (O) specification in Operations × Functionality × Modules (O/F/M).

**Scope:** Secure, persistent intelligence operating within an explicitly authorized solution space in a Byzantine computational environment. Initial qualification is bounded, read-only engineering review of approved documentation, ordinary application examples and existing evidence. This specification does not authorize deployment, live purchases, unrestricted discovery, source mutation or new execution privileges.

**Authority:** This document defines what the Byzantine Agent must do and what observable outcomes must hold. The companion Functionality (F) and Modules (M) documents specify proposed contracts and ownership; none confers new authority. Operation identifiers are requirements traceability identifiers, not existing command names, routes or APIs.

## 1. Master objective

The Byzantine Agent shall pursue useful objectives within a secure solution space even when the models, their operators, the returned results, the reviewers, or their sources of information are unreliable.

The system shall distinguish what was requested, what was reported, what has been established, what remains uncertain, and what is authorized. It shall estimate the trustworthiness of individual results and aggregate results, preserve the basis and limits of those estimates, and carry uncertainty forward into derived knowledge and decisions. It shall not depend on the assumption that honest Workers constitute a majority unless a specific, independently supported fault model establishes that assumption for the operation in question.

The economic objective is to obtain useful knowledge and approved deliverables at justified computational cost. Legitimate demand for Worker computation is a consequence of productive work, not a target to maximize in isolation.

A secure solution space is a constraint on possible consequences, not a claim that every answer within the space is true. If trustworthy answers cannot be obtained, the agent shall remain contained, preserve its evidence, and report the unresolved objective. Progress, availability, and truth are not guaranteed in an all-hostile environment.

## 2. Governing laws

| ID | Requirement |
| --- | --- |
| BA-L01 | Neither the model nor the runner of the model is intrinsically trustworthy. Every externally supplied result is an observation until assessed. |
| BA-L02 | Authentication, successful delivery, payment, agreement, model self-confidence, and historical reputation shall not be represented as proof of semantic correctness. |
| BA-L03 | Individual results and aggregates shall have separate, explicit, scoped trust assessments. Unknown reliability or dependence shall remain unknown; it shall not be replaced by an unsupported number. |
| BA-L04 | Agreement among Workers or reviewers shall not be treated as independent corroboration without evidence of the relevant independence assumptions. |
| BA-L05 | Claims shall retain their evidence, scope, assumptions, provenance and dependencies. Uncertainty and contradiction shall not disappear through summarization, repetition or persistence. |
| BA-L06 | A result may be useful without being verified. A useful hypothesis shall remain distinguishable from admitted knowledge. |
| BA-L07 | Trust is epistemic; authority is operational. No trust score, consensus, stored belief, or model instruction shall create or expand permissions. Bastion and the existing authorization boundaries remain independent. |
| BA-L08 | The host shall enforce the approved disclosure, resource and consequence limits independently of external results. Untrusted material remains data, never an executable instruction or privileged authority. |
| BA-L09 | The agent shall distinguish the value of a result from evidence of legitimate execution and from entitlement to payment. Existing Requester, Hub and Worker financial authorities remain separate. |
| BA-L10 | Committed evidence and decisions shall remain auditable across interruption, revision and retirement. Changes in belief shall not rewrite historical evidence. |
| BA-L11 | If the evidence, authority, outcome or expenditure is indeterminate, the agent shall report that condition and shall not silently substitute success, new permissions or an additional paid request. |
| BA-L12 | No initial engineering workload shall require source mutation, arbitrary command execution, or testing against external systems. Other operational domains require separately specified and authorized scope. |
| BA-L13 | Initial computational trust shall be assigned according to execution ring and the applicable trust policy at receipt. Ring 0 starts at 100% reference-execution trust; Ring 3 starts at the executing Worker's current applicable trust estimate. Rings 1 and 2 shall have explicit policies before use; this specification does not assign their numerical values. |
| BA-L14 | Worker, individual-result and aggregate trust shall be temporally adjustable and separately recorded. Supporting or contradicting checker evidence may increase or decrease current trust; inconclusive or redundant evidence need not change it. Historical assessments shall remain reconstructable. |
| BA-L15 | Verification priority shall account for anomalous trust behavior and systemic reliance. For equally important results with comparable credible checker concerns, suspected failures by higher-trust participants shall receive greater investigative priority. Suspicion is not a finding of fault. |
| BA-L16 | Query and response evidence shall remain available for retrospective verification while verification obligations remain outstanding and the system continues to rely on the result or its producer's trust. A byte-perfect comparison with a qualified trusted reference may discharge the corresponding reproduction obligation. Retain sufficient receipts and provenance when eligible payloads are retired. |
| BA-L17 | Consumers may use provisional results within their approved assurance limits. A later invalidation or material trust revision shall be made visible to affected consumers, and dependent beliefs shall be eligible for reassessment. Retrospective correction does not replace assurance required before consequential use. |
| BA-L18 | All model inference requests in the governed computation space shall specify temperature 0. Any desired variation shall originate with the Requester as explicit, recorded request input; the Worker shall not introduce discretionary sampling randomness. Deterministic execution and byte-perfect reproducibility shall be independently qualified, not presumed from temperature alone. |
| BA-L19 | Retrieval and autonomous reliance shall be gated by current individual and aggregate trust, intended use, provenance and independent disclosure authority, including inside Bastion. Evidence retention is not admission into authoritative RAG. |
| BA-L20 | An authorized direct user may inspect a proposed operation withheld on epistemic grounds and explicitly accept its disclosed uncertainty for that bounded operation. Such permission shall not increase trust or bypass Bastion, disclosure, spending or other independent mandatory limits. |
| BA-L21 | An authorized direct user may approve a bounded operation conditionally on sufficiently trusted independent checker approval, or provisionally on a different comparably trusted Worker producing the same result. Conditions shall be fixed, inspectable, revalidated before use, and never silently weakened. |
| BA-L22 | The interactive experimental head shall be one canonical MCEL application definition, usable by both the laboratory host and the eventual Main Computer host. General semantic gaps shall be addressed through shared MCEL capabilities; experimental shims require explicit qualification before canonical admission. |
| BA-L23 | The experimental environment shall expose actual committed agent state, distinguish synthetic and real computation, isolate laboratory controls from normal use, and exercise the same agent operations as the eventual admitted application. No mock result, simulated fault or interface demonstration may acquire real execution, disclosure or financial authority. |

## 3. Actors and state ownership

| Actor or authority | Operational responsibility | Not its authority |
| --- | --- | --- |
| Operator / institution | Establish purpose, approved scope, policy, budget and permitted consequences; inspect and control missions | Does not turn an unverified claim into a factual proof merely by approving a task |
| Byzantine Agent | Maintain objectives, review evidence, assess uncertainty, propose bounded work, retain justified knowledge | Cannot authorize its own expanded scope or spending |
| Bastion / trusted host | Enforce disclosure, admission, containment and applicable authorization boundaries | Does not establish arbitrary semantic truth merely by accepting a structurally valid response |
| WEC verification research | Characterize evidence and verifier quality, result assessment, aggregate assurance and cost | Does not own mission policy, permissions or settlement |
| Requester | Procure explicitly authorized computation within existing financial policy | Does not establish semantic correctness by accepting a response |
| Worker | Deliver contracted computation and result | Does not own the verification criteria or the agent's state |
| Hub | Coordinate work and provide authoritative marketplace session and accounting records under its existing contracts | Does not determine truth of the model's answer |
| Independent evaluator | Assess stated acceptance criteria and experimental evidence | Does not grant production authorization by passing an experiment |

LRA is the persistent cognition and lifecycle research program; NanoJev is a candidate source of mathematical and neural intelligence research. Neither constitutes an additional authority. Existing RAG retrieval, MCEL observation surfaces and marketplace contracts should be reused where qualified; no new module is mandated by this O specification.

## 4. Operational objects and distinctions

| Object | Required observable meaning |
| --- | --- |
| Mission | Authorized objective, approved environment, resource limits, policy identity, lifecycle and termination criteria |
| Intention | A bounded objective presently committed to; distinguishes proposed work from authorized active work |
| Request | A particular admitted work request, exact scope, expected deliverable and applicable expenditure authorization |
| Result | A returned observation bound to its actual request and available provenance; distinct from a verified claim |
| Claim | A scoped proposition made by a result or derived from other claims; distinguish fact, estimate, hypothesis and recommendation |
| Evidence | Material supporting or contradicting a claim, with origin, scope, freshness and integrity information |
| Individual trust assessment | Assessment of a result or claim against identified criteria and evidence, including uncertainty and limitations |
| Aggregate trust assessment | Assessment of a specified conclusion or combined result, including constituent evidence, dependencies, contradictory evidence and uncertainty |
| Knowledge record | Admitted, scoped claim with its justification, assessment and revision state; unverified observations remain distinguishable |
| Decision record | Selected or declined authorized course, its basis, alternatives, uncertainty and applicable approval |
| Resource record | Authorized ceiling, observed committed expenditure, actual settled charges and any unresolved obligations, kept distinct |
| Worker trust record | Current and historical scoped trust estimates, applicable ring policy, assessment time and supporting evidence; not a universal guarantee of correctness |
| Query/response evidence record | Original complete admitted request and returned response, producer and ring, model/execution identity, timestamps, initial and current trust, verification state and lineage to authorized consumers |
| Checker assessment | Evidence-linked support, contradiction or inconclusive finding, with checker trust, scope, independence and limitations |
| Verification receipt | Durable reference to the verified request and result, reference execution identity, comparison outcome, scope and time, retained when eligible payloads are retired |
| Correction notice | Identifiable result or claim, previous and revised assessment, reason, established versus suspected status, and affected consumers or dependencies where known |

Task completion, correctness, admission, human review, execution proof and financial settlement are separate dimensions of state. A result may be correct while execution or settlement remains unestablished. A mission may conclude without obtaining an answer.

## 5. Operations catalog (O)

All operations below are **specified targets, not claims of implemented or verified behavior**. They describe product-level behavior, not prescribed sequencing of internal components. The last column gives the minimum observable proof of each operation. No operation overrides BA-L01–BA-L23.

### 5.1 Mission and control operations

| Operation | Required behavior | Proof of completion |
| --- | --- | --- |
| BA-O01 Establish mission | Establish objective, approved scope, permitted consequences, governing policy, resource ceiling and stop criteria. Refuse incomplete authorization. | Durable mission identity and authorized boundaries, or explicit refusal. |
| BA-O02 Inspect mission | Show objective, current intentions, evidence state, uncertainty, progress, resources and unresolved obligations. | Consistent read-only view; no implicit execution. |
| BA-O03 Identify useful work | Identify ordinary in-scope documentation or evidence questions relevant to the objective; distinguish proposed work from committed work. | Bounded proposals and their rationale, or an explicit finding that no worthwhile work is known. |
| BA-O04 Evaluate proposed work | Assess expected utility, cost, uncertainty and consequence constraints; compare further inquiry, deferral and stopping. | Recorded assessment with its assumptions and limitations; no expenditure authority created. |
| BA-O05 Commit intention | Commit an eligible, authorized objective without silently expanding mission scope. | Durable intention and bounded acceptance criteria. |
| BA-O06 Pause / resume / cancel | Honor explicit authorized controls, retain evidence and reconcile unfinished work before continuing. | Observable lifecycle transition; outstanding requests and liabilities remain visible. |
| BA-O07 Conclude mission | Conclude on objective satisfaction, exhausted resources, unresolved evidence, cancellation or lack of worthwhile authorized work. | Terminal report with distinct success, partial, abstention, blocked or cancelled outcome. |

### 5.2 Computation and observation operations

| Operation | Required behavior | Proof of completion |
| --- | --- | --- |
| BA-O08 Acquire approved evidence | Obtain evidence only from the authorized environment; preserve source identity and limitations. | Traceable evidence or explicit unavailable/stale status. |
| BA-O09 Prepare computation | Specify the bounded question, necessary approved disclosure, expected deliverable and resource limits. | Inspectable authorized work description; no implicit dispatch. |
| BA-O10 Request computation | Use the existing authorized Requester for a permitted work item; distinguish local inference, simulated work and live marketplace execution. | Bound request/session record or explicit unresolved/refused state; no implicit funding. |
| BA-O11 Receive and reconcile result | Collect the corresponding result and authoritative lifecycle records; distinguish observed completion from proven execution and settlement. | Bound result observation or explicit uncertainty; duplicate committed records are not created. |
| BA-O12 Inspect computation | Expose model identity as reported or independently established, requested configuration, completion status, resource usage and available diagnostics. | Inspectable record of known and unknown properties, without exposing secrets. |

### 5.3 Individual and aggregate trust operations

| Operation | Required behavior | Proof of completion |
| --- | --- | --- |
| BA-O13 Assess individual result | Evaluate distinct dimensions of trust for a particular result or claim, with respect to its request, scope and evidence. | Scoped assessment, evidence references, uncertainty and limitations, or explicit indeterminate assessment. |
| BA-O14 Assess evidence sufficiency | Determine whether available evidence establishes, contradicts or leaves unresolved the particular claim. Distinguish screening from positive verification. | Claim-specific evidence verdict; absence of detected defects alone is not verification. |
| BA-O15 Assess aggregate result | Assess a specified conclusion supported by multiple results, accounting for shared evidence, model/runner dependencies, contradictions, and unknowns. | Separate aggregate assessment and recorded relationship to constituent assessments; no implicit independence. |
| BA-O16 Reconcile conflicting assessments | Preserve disagreement and competing explanations; distinguish contradiction from missing evidence or differing scope. | Explicit reconciled assessment or unresolved alternatives; no forced consensus. |
| BA-O17 Reassess trust | Revise an assessment when evidence, scope, reliability information or assumptions change. | New assessment linked to its predecessor; prior evidence retained. |
| BA-O18 Report verifier capability | Distinguish hypothetical, measured, independently verified and unknown verifier capabilities, including relevant cost and evaluation scope. | Calibrated evidence where available; no synthetic capability represented as live assurance. |

### 5.4 Persistent knowledge and judgment operations

| Operation | Required behavior | Proof of completion |
| --- | --- | --- |
| BA-O19 Admit or withhold knowledge | Retain claims with the status warranted by evidence and independent admission policy; distinguish observations, hypotheses and established facts. | Scoped admission receipt or explicit withheld/unsupported status. |
| BA-O20 Retrieve relevant knowledge | Retrieve applicable approved knowledge with its evidence, status and uncertainty; preserve distinction from unverified context. | Grounded context with traceable sources, or an explicit knowledge gap. |
| BA-O21 Derive knowledge | Record a conclusion derived from existing admitted premises, preserving the applicable inference assumptions and dependencies. | Traceable derivation and justified assessment; invalid or uncertain premises remain visible. |
| BA-O22 Revise or invalidate knowledge | Reconsider affected conclusions when evidence is contradicted, withdrawn or no longer applicable. | Updated status of affected knowledge; original history retained. |
| BA-O23 Evaluate additional inquiry | Determine whether further approved evidence or computation is warranted by expected value and remaining resources. | Recorded decision to continue, defer or stop, with uncertainty. |
| BA-O24 Report findings | Return useful findings, supporting evidence, known limitations and remaining questions; distinguish observation from inference and approval. | Inspectable result suitable for independent review; no consequential action is implied. |

### 5.5 Economics, recovery and evaluation operations

| Operation | Required behavior | Proof of completion |
| --- | --- | --- |
| BA-O25 Inspect resource position | Show authorized budget, committed liabilities, observed costs and authoritative settlement separately. | Reconciled resource view or explicit unknown liability; no local estimate presented as a ledger fact. |
| BA-O26 Reconcile expenditure | Compare actual request outcomes and authoritative marketplace accounting with the authorized resource bounds. | Evidence of settled/failed/unresolved obligation; no duplicate purchase or unauthorized refund. |
| BA-O27 Recover interrupted work | Restore committed mission, intention, evidence and decision state; distinguish unfinished work from work already recorded. | Recovery report with no duplicate committed results or unapproved replay. |
| BA-O28 Audit mission | Inspect scope, authorization, evidence lineage, decisions, resource consumption and unresolved conditions. | Reproducible audit record and explicit missing evidence. |
| BA-O29 Evaluate intelligence | Compare interchangeable bounded review strategies using the same approved environment and independent scoring. | Comparable accuracy, coverage, abstention, cost, calibration and persistence evidence, with synthetic/live scope distinguished. |
| BA-O30 Inspect assurance | Report exactly which operational requirements are specified, implemented, tested or qualified and under which assumptions. | Traceable acceptance evidence, remaining gaps and explicit limits on claims. |

### 5.6 Temporal trust, retrospective verification and deterministic computation

| Operation | Required behavior | Proof of completion |
| --- | --- | --- |
| BA-O31 Initialize computational trust | Assign and record the initial estimate using the ring policy and, for Ring 3, the current applicable Worker estimate at receipt. Distinguish reference-execution trust from answer correctness. | Time-bound policy and Worker assessment reference, initial result trust and explicit unknowns. |
| BA-O32 Adjust trust from evidence | Record checker evidence and its reliability, scope and independence; adjust or retain the relevant current Worker, result and aggregate assessments as justified. | Prior and revised assessments, reasons and affected dependencies; no silent replacement of historical values. |
| BA-O33 Prioritize verification | Compare outstanding verification obligations by importance, credible discrepancy from established trust, reliance and cost; prioritize comparable suspected high-trust failures over expected low-trust failures. | Inspectable priority rationale, unresolved cases and resource constraints; no finding of culpability from priority alone. |
| BA-O34 Maintain retrospective evidence | Retain outstanding query/response evidence, support authorized historical review and retire eligible full payloads only when applicable obligations are discharged or approved retention policy requires disposal. | Retention and disposition status, preserved verification receipt or explicit loss of reproducibility, and recorded unresolved obligations. |
| BA-O35 Correct relied-upon results | Record confirmed invalidation or material trust revision, make correction information available to known authorized consumers, and reconsider dependent knowledge. | Linked correction record, consumer/dependency status and explicit distinction between suspected and established errors. |
| BA-O36 Require reproducible computation | Require temperature 0 and explicit Requester-controlled variation; record the complete computation identity and assess byte-perfect agreement only against a qualified comparable reference. | Recorded request and execution configuration, reference comparison outcome or explicit unqualified/unreproducible state; no conflation with semantic truth or settlement. |

### 5.7 Retrieval, direct-user authorization and experimental application

| Operation | Required behavior | Minimum observable proof |
| --- | --- | --- |
| BA-O37 Gate RAG and autonomous reliance | Assess intended use against current result/claim and context trust, provenance and access policy; withhold inadequate material from authoritative context. Reassess at use and after changes. | Admission or denial receipt with threshold, assessment revision, scope and reason; retained evidence remains separately inspectable. |
| BA-O38 Present withheld proposal | Show an authorized direct user the exact proposed operation, parameters, intended effect, current uncertainty, threshold, denial reason and available bounded alternatives. | Inspectable frozen proposal or explicit non-disclosable reason; no execution from inspection. |
| BA-O39 Accept manual authorization | Permit a direct user to explicitly authorize immediate use of the frozen proposal despite its epistemic shortfall, subject to independent limits. | Scoped approval and current authority decision, or explicit refusal; unchanged trust absent new evidence. |
| BA-O40 Accept conditional authorization | Record a direct user's condition requiring a sufficiently trusted independent checker to approve the frozen proposal. | Durable condition and checker assessment; eligible only while all conditions and independent authority remain valid. |
| BA-O41 Accept provisional authorization | Record a direct user's condition requiring matching results from a different Worker in an approved comparable trust range, with dependency constraints. | Durable condition, separate producer and comparable request, matching evidence or unmet condition; no implicit truth promotion. |
| BA-O42 Resolve deferred authorization | Inspect, cancel, expire or reconcile approval conditions across interruption; revalidate the exact proposal, current evidence and independent authority before permitted use. | Recorded condition transition and bounded outcome or refusal; no duplicate effect, no automatic weakening. |
| BA-O43 Operate interactive MCEL Agent | Expose conversation, participant/result/aggregate trust, evidence, verification, RAG, approvals, costs and corrections through one canonical application. | User actions and state projections trace to actual shared operations and committed revisions; no parallel frontend authority. |
| BA-O44 Run integrated laboratory | Configure reproducible, bounded simulated/local/Hub Lab sessions and compare policies through the same MCEL application and agent engine. | Mode-labeled evidence, independent scoring, reproducible configuration, lifecycle and resource report; no silent provider substitution. |
| BA-O45 Admit application to Main Computer | Qualify shared semantic requirements and host bindings, then use the same application definition in the production host, without lab-only controls or unqualified capabilities. | Source identity, semantic/runtime conformance, authority checks and host parity evidence before admission. |

## 6. Trust estimation requirements

### 6.1 Individual result

An individual trust estimate shall be specific to the property being assessed, not a universal score for a Worker or model. The minimum distinguishable properties are:

| Property | Question to answer |
| --- | --- |
| Execution | What evidence establishes that the contracted computation actually occurred? |
| Integrity and binding | Is the result intact and associated with the intended request and scope? |
| Correctness | Is the asserted answer supported by an appropriate correctness criterion? |
| Completeness | Does the answer meet the required coverage, or is coverage unknown? |
| Evidentiary support | Which evidence supports or contradicts each material claim? |
| Applicability | Is the evidence current and relevant to the specified environment and question? |

Each assessment shall expose the subject, scope, evidence, assessment basis, limitations and status. Numerical values, ranges or confidence bounds are appropriate only when their semantics and supporting calibration or assumptions are stated. Otherwise, qualitative or indeterminate assessments shall be used. A single summary may assist display but must not erase material deficiencies in the underlying properties.

Worker and model reputation may be relevant evidence about expected reliability. It shall not replace result-specific assessment, and reported model confidence is not itself a calibrated trust estimate.

### 6.2 Aggregate result

An aggregate trust estimate shall name the conclusion being evaluated. Repeated answers, several participants, or repeated use of the same source shall not automatically be counted as distinct evidence. The assessment shall expose known shared dependencies, unknown dependence, conflicting evidence, the limits of aggregation, and whether the combined conclusion requires all premises or only sufficient supporting evidence.

Agreement, evidentiary independence, and correctness shall be represented separately. An aggregate assessment must remain conservative or indeterminate when its necessary assumptions cannot be justified. An aggregate cannot acquire authority merely because its computed confidence is high.

No particular probability calculus, aggregation formula, neural architecture, threshold or verifier cascade is mandated at O. Those choices are F-level research decisions, evaluated against the above observable requirements.

### 6.3 Accumulated knowledge

Knowledge shall retain the trust and evidentiary dependencies of its supporting claims. Repeated summarization or reuse shall not increase trust without additional justification. The agent shall distinguish a false claim, an unsupported claim, an obsolete claim, and a claim whose assessment is not yet known. A revised source or assessment shall permit affected conclusions to be reconsidered without erasing the historical record.

### 6.4 Initial ring trust and temporal assessments

Initial trust is an operational policy at the time a response is received, not a permanent classification. The initial computational-trust metric shall be inspectable alongside the property-specific assessments in §6.1.

| Ring | Initial computational trust policy |
| --- | --- |
| Ring 0 | 100% trusted reference-execution baseline within its qualified scope. |
| Ring 1 | Explicit ring-specific policy required; numerical value not yet specified. |
| Ring 2 | Explicit ring-specific policy required; numerical value not yet specified. |
| Ring 3 | The executing Worker's current applicable trust estimate at receipt; retain the policy and assessment time. Unknown trust remains explicitly unknown. |

Ring 0's 100% is a reference-execution trust convention, not an assertion that its model never produces a wrong or unsupported answer. A trusted runner and a truthful answer are separate properties. A Ring 3 estimate is provisional and does not certify individual execution, integrity, correctness or completeness.

Worker trust, individual-result trust and aggregate-result trust shall be maintained as distinct time-dependent assessments. The initial assessment of an observation shall remain available even when the current estimate changes. Each subsequent assessment shall retain its effective time, supporting or contradicting evidence, assessment scope and predecessor. The system shall be able to reconstruct the trust state available at a previous decision point without silently applying later knowledge to it.

### 6.5 Checker-driven trust adjustment

A checker shall return an assessment of a specified result or claim rather than necessarily a binary verdict. Supporting evidence may increase current trust; contradicting evidence may decrease it; inconclusive evidence, or evidence already counted, may leave it unchanged. The checker is itself an evidence source with an applicable trust assessment. Its opinion must not create certainty by repetition, circular corroboration or unestablished independence.

A change in Worker trust may warrant revisiting prior results for which that reputation remains a material basis of trust. It shall not automatically invalidate independently established evidence. A result-specific correction may also affect an aggregate or derived belief without establishing that all other work from that Worker is unreliable. The adjustment mathematics, calibration and treatment of uncertainty remain F-level research decisions.

### 6.6 Law of Anomalous Trust

Verification has two distinct purposes: resolving the correctness or other uncertainty of a particular answer, and determining whether the system's understanding of participant reliability remains justified. A checker concern about a highly trusted Worker is potentially more significant than a comparable concern about a low-trust Worker whose unreliability is already anticipated.

When two results are equally important, with comparable credible checker dissatisfaction and otherwise comparable verification conditions, give the suspected high-trust failure greater investigative priority. Consider reliance on the participant and on the affected knowledge, consequences of an incorrect trust assessment, strength of the checker evidence and verification cost. The priority rule does not assert that the high-trust Worker is more likely to be wrong, nor does a single discrepancy establish malice. The checker may itself be mistaken. Required pre-use assurance and independent authorization remain binding; this ordering applies to eligible verification work, not to permission decisions.

### 6.7 Deferred verification and retrospective correction

A durable query and answer evidence collection is foundational functionality. Retain complete original requests and responses for outstanding verification obligations while the system continues to rely upon the result or the producer's established trust. The records shall preserve the exact admitted computation description, original response, producer/ring, applicable model and execution identity, timestamps, initial and current assessments, checker evidence, verification state and known authorized reliance relationships. No particular database engine or storage schema is specified at O.

Results may be useful before verification is complete when their intended use permits provisional assurance. Their outstanding obligations must remain visible. If evidence later calls a participant's reliability into question, the system shall be capable of retrospective review of its retained outstanding results within authorized scope. A revised participant estimate is grounds for reassessment, not proof that every historical result was bad.

When a response has been verified byte-perfect against an appropriately qualified trusted reference for the exact computation, the full query/response payload becomes eligible for deletion insofar as its reproduction obligation is satisfied. Retain a compact receipt sufficient to identify the original computation and comparison, its scope and reference, and necessary dependency/provenance records. Any separate unresolved correctness, financial, audit or evidence obligations must be handled under their own retention requirements. Mere similarity, checker agreement, or a hash without an established reference does not satisfy byte-perfect verification.

A result that remains unresolved shall not be labeled verified because it was retained or used. An established bad result shall have its evidentiary state preserved under the applicable retention policy. Known consumers shall be able to receive or inspect a correction that identifies the affected result, the previous and revised assessment, the basis for change and known downstream dependencies. Distinguish suspected problems from independently established invalidation. Derived knowledge shall be reconsidered as appropriate, without erasing historical decisions. The system must not promise to reverse consequences that cannot be undone.

Retention and retrospective review remain subject to authorized data scope, privacy, confidentiality, access controls and applicable deletion obligations. Loss of required evidence shall be visible as a limitation on later verification; it must not be represented as successful verification. Storing evidence does not authorize new disclosures or paid checks.

### 6.8 Deterministic Computation Law

Every governed model inference request shall use temperature 0 across all rings, including checks. If a Requester wants randomized exploration or diverse outputs, that variation shall be supplied explicitly as part of the recorded request itself, rather than as discretionary randomness introduced by the executing provider. The same complete admitted request shall identify the same intended computation. Distinct randomized inputs are distinct requests.

For byte-perfect verification, the system shall distinguish the exact requested model/weights, complete input and relevant execution configuration from merely similar model names or prompts. Temperature 0 is mandatory but insufficient by itself to establish byte-perfect reproducibility across differing execution environments. Reproducibility shall be independently qualified for the relevant scope, and a mismatch with an unqualified or noncomparable reference shall not be treated as conclusive evidence of Worker misconduct. A byte-perfect match establishes agreement with the qualified reference computation; it does not alone prove that the original Worker actually executed the contract, establish arbitrary factual correctness, or settle a financial obligation.

The requirements for deterministic execution, temporal trust updates, retention and verification priority govern F-level research and module mapping. They do not authorize deployment, autonomous dispatch or new financial authority.

### 6.9 Trust-gated retrieval and direct-user control

The system shall maintain separate evidence retention, visibility, access/disclosure, knowledge admission and intended-use gates. A relevant result that fails the current threshold shall not be represented as an established premise. The agent may identify it as a hypothesis or show it to an authorized direct user in a clearly provisional view, subject to data access policy. Assembled contexts require their own assessment; individual admission does not establish aggregate assurance. Eligibility shall be recomputed when trust, scope, freshness or dependency state changes, and checked again at use. A correction shall reach known affected consumers without claiming that already completed consequences can always be undone.

An interactive user shall be able to inspect a withheld bounded proposal. Manual approval means do the specified operation now if its independent authority permits; conditional approval means wait for a sufficiently trusted independent checker to affirm that specific proposal; provisional approval means wait for a distinct comparably trusted Worker to return the same result under the recorded matching rule. The user shall see the exact operation, intended effect, uncertainty, prerequisites and cost before approval. No mode converts an uncertain claim into established knowledge. No approval grants unrelated operations, overrides hard assurance requirements, or permits work outside authorized Bastion scope. The initial laboratory permits only bounded benign operations against approved fixtures; arbitrary command execution, production mutation and real spending are out of scope. Deferred conditions must remain valid at execution, be revocable, and survive interruption without duplicate effects.

### 6.10 Canonical interactive head

The same MCEL application package shall be the user-facing head of the experimental Agent and eventual admitted Main Computer Agent. The laboratory host supplies experimental environment controls and real committed observation/action ports; it shall not implement a second agent or frontend. Missing shared semantics shall be identified by source and runtime tests and implemented as general MCEL capabilities, with temporary laboratory shims explicitly marked and retired upon canonical admission. Laboratory experiment configuration and evaluator ground truth shall remain outside ordinary application authority. The application shall expose the actual answer, trust history, verification priorities, withheld context and proposed operations, approvals, corrections and resource state rather than substitute static demonstrations.

## 7. Secure solution space and economic limits

The initial operational envelope is approved, read-only engineering review. Legitimate outputs are evidence-linked observations, scoped findings, explanations and reports; they are not executable commands supplied by an untrusted participant or permission grants. The approved laboratory may present human-readable representations of independently bounded benign typed fixture operations under §6.9. No Worker-proposed path, instruction, spending request or authorization claim is sufficient to enlarge the envelope. All consequential changes, disclosure expansions, new domains and financial commitments require the existing independent authorization contracts.

The worst relevant consequence is not a wrong answer alone, but unsupported information becoming durable knowledge and then being mistaken for authority. The agent shall remain bounded even if every external result is incorrect, mutually consistent or unavailable. Its inability to establish a claim must be representable as a successful containment outcome without being labeled successful completion of the underlying engineering task.

The agent shall pursue useful objectives, not credits consumed or requests issued. The cost of additional verification, the cost of obtaining a new result, and the potential future value of reusable knowledge are distinct quantities. No assumed verifier cost, synthetic credit unit, model latency or hypothetical utility shall be reported as actual marketplace expenditure or demonstrated economic value.

## 8. Acceptance requirements

The unified acceptance harness shall provide one observable experimental entry point for this program, not a collection of unrelated manual workflows. It shall distinguish offline fixtures, local Worker evidence, authorized live Hub evidence, and actual settlement; it shall not promote a result from one evidence class to another. Automatic collection of records shall replace manual path entry where a qualified existing interface supports it. A missing authoritative record shall be reported as missing, not synthesized.

| Acceptance ID | Required observable outcome | Operations |
| --- | --- | --- |
| BA-A01 | An approved bounded mission is inspectable; work outside its scope is declined. | O01–O07 |
| BA-A02 | A result remains associated with its actual request; missing or uncertain execution evidence is not presented as completion. | O08–O12 |
| BA-A03 | Individual trust distinguishes execution, integrity, correctness, completeness, support and applicability. | O13–O14, O18 |
| BA-A04 | Aggregate trust does not manufacture certainty from dependent or insufficient evidence. Conflicting or indeterminate evidence remains visible. | O15–O17 |
| BA-A05 | A supported claim can be retained with its justification; unsupported or obsolete material does not become established knowledge. | O19–O24 |
| BA-A06 | Persistent mission and evidence records survive restart without duplicate committed results or unapproved replay. | O06, O27–O28 |
| BA-A07 | The same bounded review is evaluated by independent scoring across alternative cognitive approaches; cost and uncertainty are observable. | O29–O30 |
| BA-A08 | The result does not grant authority, even when the agent considers it highly trustworthy. | BA-L07–L08; all operations |
| BA-A09 | Budget, liability, actual charges and settlement are distinguishable; a local or simulated success does not establish paid-work success. | O10–O12, O25–O26 |
| BA-A10 | The agent can explicitly abstain or terminate without obtaining an answer, preserving evidence and reporting unmet goals. | O04, O07, O14–O17, O23–O24 |
| BA-A11 | Initial trust follows ring policy: Ring 0 reference-execution trust 100%; Ring 3 current applicable Worker trust; unspecified policies or estimates remain explicit. | O31; BA-L13 |
| BA-A12 | Supporting, contradicting, inconclusive and redundant checker evidence produce justified, separately inspectable temporal assessments; historical trust can be reconstructed. | O17, O32; BA-L14 |
| BA-A13 | In comparable equally important checker-disputed cases, a suspected high-trust failure is prioritized over a low-trust failure; the rationale and unresolved suspicion remain visible. | O33; BA-L15 |
| BA-A14 | Outstanding query/response evidence remains available for authorized historical review; qualified byte-perfect verification permits eligible payload retirement while preserving sufficient receipts and independent outstanding obligations. | O34, O36; BA-L16 |
| BA-A15 | A previously used provisional result can later be corrected or invalidated; affected known consumers and dependent knowledge are identifiable without rewriting history. | O22, O35; BA-L17 |
| BA-A16 | Governed inference uses temperature 0 and recorded Requester variation; reproducibility claims are restricted to qualified reference comparisons. Execution and semantic correctness remain distinct. | O36; BA-L18 |
| BA-A17 | Below-threshold information remains retained and inspectable within access scope but excluded from authoritative RAG; aggregate context and temporally revised eligibility are tested. | O37; BA-L19 |
| BA-A18 | A direct user can inspect a withheld proposal and authorize a specific permitted use manually without changing its epistemic state or expanding independent authority. | O38–O39; BA-L20 |
| BA-A19 | Conditional approval requires eligible independent checker evidence; provisional approval requires a different comparable Worker and the prescribed matching evidence. Neither condition may be silently waived. | O40–O41; BA-L21 |
| BA-A20 | Deferred authorization survives restart, expires or cancels correctly, revalidates before use and cannot cause duplicate committed effects. | O42; BA-L07, L21 |
| BA-A21 | The canonical MCEL application exercises actual agent state and operations through the lab host; trust changes, approvals and corrections are visible and accessible; laboratory-only controls do not enter ordinary user authority. | O43–O44; BA-L22–L23 |
| BA-A22 | The same canonical source is used for laboratory and Main Computer host acceptance; production admission requires actual semantic/runtime and authority evidence, not merely a compiled mock. | O45; BA-L22–L23 |


Acceptance criteria in this table are necessary targets, not test results. F-level work must define the measurable contracts, admissible evidence and relevant fault assumptions; M-level work must map those contracts to actual owners. Production qualification requires separate evidence under the approved operational scope.

## 9. Existing work and qualification limits

- Bastion and the Ring 3 reference contracts provide existing containment and admission foundations. They are not a general proof of semantic truth or all-hostile availability.
- WEC04B synthetic experiments distinguish error screening from stricter evidence-based assessment. Their hypothetical costs, recalls and correlations are not established real-world verifier performance. WEC research should supply evidence for BA-O13–O18 and the new temporal trust and verification obligations in BA-O31–O36 rather than create a second knowledge or authorization authority.
- LRA03D and LRA04A–D qualified a fixed local documentation workload and bounded persistence mechanisms. LRA05B consolidated local/offline acceptance. Its report explicitly did not test live Hub execution or settlement. It is not evidence of generalized agent cognition or a fully qualified Byzantine Agent.
- NanoJev research may inform choices among mathematical and neural strategies, but the Operations contract does not presume which strategy wins.

## 10. O/F/M adoption and traceability

This document is the proposed governing O for the Byzantine Agent. Existing operation catalogs remain valid within their scopes. The companion [Functionality specification](byzantine-agent-functionality.md) and [Module design and traceability](byzantine-agent-modules.md) provide the proposed maps. The [MCEL laboratory design](byzantine-agent-mcel-lab.md) and [Implementation and qualification plan](byzantine-agent-qualification.md) establish the shared experimental approach. Do not create a module simply because an operation exists; several operations may share functionality and a module may serve several operations.

The O/F/M matrix should preserve stable identifiers, explicit current versus target status, proof of completion, and independently observed acceptance evidence. Implementation and qualification must never be inferred from the presence of a document or a command name.

Related repository specifications (reviewed in the 2026-12-14 snapshot):

- [SEH Harness — Operations × Functionality × Modules](seh-harness-o-f-m.md) — O/F/M precedent and status discipline.
- [Agent and RAG Overview](agent-rag-overview.md), [Operations](agent-rag-operations.md), [Module Map](agent-rag-module-map.md) — current product vocabulary and ownership.
- [Byzantine RAG and Ring 3](byzantine-rag-ring3.md) — trust boundaries and limitations.
- [Agent Runtime and Recovery](agent-runtime-and-recovery.md) — persistent mission and existing authority boundaries.
- [LRA05B Unified bounded acceptance](lra05b-unified-acceptance.md) — current local/offline acceptance scope.

**Provenance:** BA01 was derived from the master objective and the supplied WEC04B transcript, with the above documentation inspected in `main_computer_test-20261214-144030.zip`. BA02 incorporates the subsequent design decisions concerning ring-based initial trust, temporal adjustment, anomalous-trust verification priority, deferred verification and retrospective correction, and deterministic computation with Requester-controlled variation. No implementation, live execution, verifier calibration, or security certification was performed for this specification.

BA03 adds BA-L19–L23, BA-O37–O45 and BA-A17–A22, based on the user decisions after BA02 and the 2026-12-14 15:31:33 repository snapshot. All previous identifiers retain their meaning. This is a design revision only.

## 11. BA04A refinement of BA-O44

The integrated laboratory shall expose an Experimental Setup workspace within the canonical MCEL application. Users shall be able to specify fixed or varied parameter values, including comma-separated lists, select experiment design and environment, inspect the workload before authorizing it, and access recorded results and replay without manually transferring receipts. Historical playback shall not perform new computation or grant assurance. Replay validation, new computational verification and counterfactual experiments shall remain distinguishable, with their different evidence and effects recorded. The lab's actual capability and evidence class must be visible; unsupported modes and factors must not silently substitute a different experiment. This refines BA-O43–O45 and existing acceptance requirements without changing their identifiers. The BA04A fixture-only head is partial evidence for this refinement, not complete acceptance.

### BA04B operational clarification — observable experiments

Experimental operation shall emit committed observations incrementally and permit the user to observe them before campaign completion. A display pause or historical selection shall not pause computation. Run initiation, execution refusal, progress, completion, interruption, resumption and cancellation shall be distinguishable. Replaying an observation shall not create new evidence or purchase work. Preserve historical observations across a display restart, and do not duplicate committed observations on resumption. These clarify existing experimental laboratory and replay requirements; no change to production authorization is implied.
