# WEC05A — Stable Hub Wallet Trust Authority

Status: proposed governing requirements and static implementation census; no runtime admission. Parent specifications: [Byzantine Agent requirements](byzantine-agent-requirements.md), [functionality](byzantine-agent-functionality.md), [modules](byzantine-agent-modules.md), [laboratory](byzantine-agent-mcel-lab.md), [qualification](byzantine-agent-qualification.md), and [Stable Hub governing laws](stable-hub-governing-laws.md). This document supplements those specifications without renumbering their requirements or changing their implementation status. Existing financial, identity, privacy, authorization and retention laws continue to govern until explicitly reconciled and qualified.

## 1. Objective and authority

Establish a durable, temporally adjustable estimate of the reliability of computational participants in the Stable Hub cluster, indexed by the authenticated Worker wallet address. The Hub owns the underlying economic and work-history facts and the Worker trust estimate. The Byzantine Agent consumes that estimate as the initial assessment of a Ring 3 result and separately owns subsequent result, aggregate and knowledge assessments. MCEL describes and renders those assessments; it is not their source.

The objective is useful computation with bounded uncertainty and observable correction, not maximum reported trust, maximum credit balance, or indiscriminate verification. The participant estimate must be meaningful to a human using the Agent before it becomes an input to autonomous policy. WEC05A establishes requirements and a census only. It does not implement a reputation database, assign scores, change routing, move credits, alter retention, or qualify any live behavior.

For an authenticated wallet w in cluster/network scope c, the proposed interface is a family of estimates T[k](c,w,t) = f[k](B(c,w,t), H(c,w,t), P[k]), where B is the eligible economic observation, H is the observed history, and P is a versioned estimator policy. Exactly three experimental estimator configurations shall initially evaluate the same observations at the same committed revision. Their numerical parameters and applicable balance definition remain open. They are parallel assessments, not independent votes, and they do not require repeated original inference.

## 2. Governing laws (O)

| ID | Required property |
| --- | --- |
| WT-L01 | Participant identity is scoped by network/cluster and authenticated canonical wallet. Process, connection, advertised label and multisession key rotation must not reset or transfer wallet history. |
| WT-L02 | Trust is a time-bound assessment of observed reliability; evidence and estimation are different objects. Neither a balance nor an accepted or paid completion independently establishes correctness. |
| WT-L03 | All three estimators consume the same committed economic and historical facts. Their identity, version, assumptions, evidence scope and uncertainty shall be inspectable. Missing facts are explicit; unavailable scores are not replaced with arbitrary percentages. |
| WT-L04 | Ring 0 receives 100% reference-execution trust only under qualified, independently established ring admission. Ring 3 receives the applicable Hub wallet estimate. Ring 1 and Ring 2 policies remain open. Advertised market rings are not sufficient admission evidence. |
| WT-L05 | A terminal report, checker opinion, independently reproduced result and verified semantic conclusion have distinct evidentiary meaning. Only evidence authorized for the relevant scope may change a verified-history count. Suspicion is not culpability. |
| WT-L06 | A wallet estimate can change with new economic or historical observations. Preserve immutable snapshots applicable at prior decision points. Subsequent reassessment must not rewrite past observations. |
| WT-L07 | Independently established result assurance is not automatically invalidated by later changes in participant reputation. Unresolved results remain subject to retrospective reassessment and correction. |
| WT-L08 | Evidence recording and projection must preserve existing atomicity, idempotency, account identity, recovery and financial conservation laws. A score must not mint, transfer, hold, confiscate or settle value. |
| WT-L09 | A trust estimate cannot independently confer permissions, ring admission, model correctness, financial rights or RAG eligibility. Initial integration is shadow-only. |
| WT-L10 | Access to balances, verification records and retained content remains separately authorized. Disclose the minimum necessary assessment and provenance; no public financial history or private prompt publication. |
| WT-L11 | A deterministic reference comparison requires qualified reproducible execution of the exact recorded request. Temperature zero is required for model inference; requested variation is supplied as input. Reproduction, actual original execution and factual truth remain distinct. |
| WT-L12 | Human interactive experiments present the receipt-time estimate before discretionary verification. Later evidence updates shall be separately observable. Speed Run may use a qualified automated experimental policy over the same contracts. |

## 3. Operations and acceptance obligations

| ID | Required operation | Observable completion |
| --- | --- | --- |
| WT-O01 | Resolve authenticated wallet and applicable scope. | Stable identity receipt or explicit refusal/unknown. |
| WT-O02 | Observe eligible economic facts from the existing ledger. | Versioned, scoped observation with exact denomination and timestamp; unknowns retained. |
| WT-O03 | Observe work lifecycle facts without equating success to correctness. | Unique accepted/terminal facts attributable to the correct wallet. |
| WT-O04 | Admit independent assessment evidence. | Scoped, attributable verification receipt, or recorded non-admission. |
| WT-O05 | Derive three parallel estimates from the same facts. | Three named, versioned scores or explicit unknowns, with common revision and evidence summary. |
| WT-O06 | Attach the applicable receipt-time trust snapshot to a result. | Result identity bound to immutable estimate revision and verified ring authority. |
| WT-O07 | Reassess a participant after eligible evidence or economic changes. | New revision; previous observations and historical snapshots preserved. |
| WT-O08 | Recover and reconcile assessments across sessions and Hub instances. | Same wallet, same scope, same committed facts and estimator version yield same projection. |
| WT-O09 | Support authorized historical review and correction. | Outstanding evidence availability and scoped correction references; unresolved obligations remain visible. |
| WT-O10 | Expose the three assessments to the Agent and MCEL. | Initial and current participant estimates, evidence age, and distinct result trust and verification status. |
| WT-O11 | Independently evaluate estimator utility in the laboratory. | Reproducible calibration, coverage, correction and cost reports with independent evaluator observations. |
| WT-O12 | Preserve independent authority and privacy. | No changed financial or execution effects from shadow estimation; authorized disclosure only. |

## 4. Functionality (F): common facts and projections

### 4.1 Economic and work-history observations

| Fact family | Semantics |
| --- | --- |
| Wallet and scope | Authenticated normalized address, canonical account mapping, network/cluster identity; no caller-supplied trust. |
| Economic standing | Available, held, spent, earned and bridged credit are distinct exact-integer facts. Current eligible balance and historical earned credit shall be distinct estimator inputs. No aggregation across unrelated scopes or double counting of reserved or settled amounts. |
| Work history | Accepted, completed, failed, cancelled and unresolved work counts, with unique durable work identifiers. Infrastructure failures are distinguished from established result defects. |
| Assessment history | Supporting, contradicting, inconclusive and independently established outcomes, with scope, source and observation time. Repeated observations of the same evidence do not increase the independent evidence count. |
| Outstanding liabilities | Unverified result references and evidence availability, including expired/unavailable content. Outstanding records are not confirmed failures. |
| Temporal coverage | Observation time, applicable revision, data coverage and time since last qualifying assessment. Missing history differs from a recorded zero. |

Economic standing is a candidate reliability indicator, not a proof. Eligibility of transferred credit, bridge-funded credit, pending earnings and settled amounts must be resolved from the ledger semantics before any score is admitted. Estimator inputs shall not silently substitute available balance for collateral, total earnings or proof of performance. The three estimators may differ in their treatment of these candidate features; the facts must remain identical. Where history is absent, expose the declared prior and uncertainty or an explicit unestimated state, never claim that the initial trust was earned. Ring 3 estimates shall not be presented as certainty merely because a configured score saturates.

### 4.2 Snapshot contract (proposed, not an existing API)

A participant trust snapshot must identify the scoped wallet (or an authorized opaque reference), established ring, ring authority reference, assessment revision, observation timestamp, estimator policy identities and versions, and a common input revision. For each estimator, report a bounded score or unknown, applicable scope, evidence coverage, and limitations. The internal economic observations remain private unless separately authorized. Preserve the receipt-time snapshot for an original result and allow a later current snapshot to be requested under the same access policy. Report unavailable/stale assessment explicitly rather than allowing the Agent to invent a fallback.

The Agent shall present three participant estimates together with three corresponding initial result assessments in interactive mode. Subsequent checker or reference evidence may revise result assessments without automatically changing participant estimates unless the Hub admits that evidence for the participant history. Aggregate result trust is not the arithmetic mean of these three alternative estimators. Their shared evidence means they are not independent corroboration. A manual user authorization alters permission for a bounded operation, not the score or its evidence. Conditional and provisional authorization remain separate Agent contracts, subject to independent permission checks.

### 4.3 Retrospective evidence and privacy reconciliation

Current Stable Hub continuation retention and the Agent's longer epistemic retention have different purposes. Retain compact identifiers, scoped evidence and outcome history under the existing financial/audit rules. Full request/response content for retrospective verification must be held only in an approved evidence authority with appropriate access, encryption, retention and deletion obligations. Do not simply extend all Hub terminal payload retention. The Requester/Agent may be the content custodian where authorized. The Hub needs evidence availability and outcome references, not unrestricted copies of private prompts.

A qualified byte-perfect reference receipt can discharge the corresponding reproduction obligation. Full payload retirement is subject to the applicable retention policy and any other outstanding obligations. If content is no longer available, record the limitation; neither invent historical evidence nor certify a missing result. New historical correction notices must identify affected result references and the distinction between suspicion and established invalidation. Existing continuation expiry, privacy and financial idempotency cannot be relaxed as an incidental change to trust.

## 5. Module ownership (M) and static census

Baseline: `main_computer_test-20261215-093826.zip`, supplied repository snapshot. This is a targeted static census, not a live deployment, complete endpoint audit or proof of backend parity. Source locations are identified by symbol so they can be relocated as source changes. See the accompanying [implementation census](stable-hub-wallet-trust-census.md) for observations and gaps.

| Domain | Existing authority / candidate extension | Traceability |
| --- | --- | --- |
| Identity and ring | Existing authenticated MSK and Worker owner/market directories; qualified ring admission is a separate prerequisite. | O01, O06, O08, O12 |
| Economic facts | `StableHubPayoutLedgerDirectory`; retain sole financial authority. | O02, O12 |
| Work history | Existing accepted-work directory and terminal lifecycle. | O03, O08 |
| Trust | Proposed dedicated Hub wallet trust module; versioned fact observations and pure experimental projections, no financial authority. Storage layout subject to WEC05B design. | O04–O08, O11 |
| Evidence custody | Authorized Requester/Agent evidence store and qualified reference/checker authorities; reconcile retention rather than replace existing financial audit. | O04, O09, O12 |
| Result projection | Existing Hub result delivery and Requester contract; minimal scoped snapshot. | O06, O10, O12 |
| Application | Existing canonical MCEL Byzantine Agent and smoke runner. | O09–O11 |
| Evaluation | Existing Stable Hub Lab and WEC synthetic research. Independent evaluator and controlled benign fixtures only. | O11 |

No new production service, datastore, or public endpoint is authorized by this document. Select the smallest durable extension after verifying transaction boundaries and compatibility. A separate pure estimator module is a proposal, not a decision to duplicate storage or ledger authority.

## 6. Development and qualification sequence

| Patch | Scope and release gate |
| --- | --- |
| WEC05A | O/F/M requirements and source census (this document). No runtime change. |
| WEC05B | Scoped wallet fact/history persistence design and bounded implementation, using existing durable authorities; qualify restart, duplicate neutrality, isolation and retention compatibility. |
| WEC05C | Three versioned shadow estimators from common observations; measure coverage, calibration and uncertainty. No allocation effects. |
| WEC05D | Reconcile authenticated work outcomes and independently admitted evidence with history. Qualify scope, recovery and idempotency. |
| WEC05E | Versioned receipt-time and current snapshot contract for authorized consumers. Qualify privacy and compatibility. |
| WEC05F | Multi-Hub and backend consistency; test actual shared durable storage, restart, concurrent operations and existing financial laws. |
| WEC05G | Stable Hub Lab integration using isolated, nonfinancial fixtures and actual authorized laboratory interfaces. Measure user-observable trust and correction. |
| WEC05H | Taguchi screening of estimator hyperparameters, interaction refinement and independent confirmation. |
| BA05F | Consume the qualified Hub estimates in the canonical MCEL head. Pause immediately after receipt, before optional checks; expose three parallel estimates and subsequent changes. |
| WEC06 | Consider autonomous policy qualification only after human usability, estimator validity and independent authority gates pass. No automatic production rollout. |

### Experimental methodology

Use the existing BA03A crossed orthogonal-array research plan as the methodology, not its numerical defaults. Candidate control factors include prior/uncertainty, balance relevance, history relevance, independently established failure response, age weighting, evidence sufficiency, unresolved evidence coverage and bounds on provisional scores. Select experimental ranges only after defining the input semantics and estimator family. Hold common observations fixed across the three variants to compare estimation itself; evaluate differing downstream decisions separately. Use independent seeds, controls and confirmation. Compare calibration and coverage, false adverse judgments, time to established discrepancies, exposure before correction, repair completeness, useful output and expenditure. Include an evidence-only baseline and a balance-only diagnostic control, neither automatically admitted. The independent evaluator's truth must not be supplied to the operational Agent as an observation. Screening is not security certification or a proof of a global optimum.

### Acceptance gates (all open in WEC05A)

- WT-A01 (O01/O08): same authenticated wallet retains one scoped history over reconnect/restart; different scopes remain isolated.
- WT-A02 (O02/O12): exact credit and account ownership facts are unchanged by shadow assessment; no balance/history disclosure to unauthorized users.
- WT-A03 (O03/O04): completion, failure, checker concern and independently verified outcome remain distinguishable; duplicate evidence has no additional effect.
- WT-A04 (O05/O07): three versioned projections use identical input revision and deterministic policy; unknown facts and sparse evidence are visible; new evidence can revise scores without changing old snapshots.
- WT-A05 (O06/O10): the Agent can inspect all three receipt-time estimates before discretionary verification; later changes, costs and evidence scopes remain visible. Ring authority must be established separately.
- WT-A06 (O08): shared-storage concurrency, idempotent recovery, backend parity and wallet identity continuity are independently exercised; no prior native qualification transfers automatically to changed code.
- WT-A07 (O09): an authorized historical review distinguishes available and unavailable evidence, preserves independent verification scope and produces scoped correction records; retirement honors existing privacy obligations.
- WT-A08 (O11): repeatable synthetic experiments and held-out evaluation report uncertainty, calibration and cost; actual inference/reference reproducibility separately measured.
- WT-A09 (O12): trust cannot itself alter execution authorization, financial effects, RAG access, routing or ring assignment in shadow mode.

No live or synthetic performance claim is made by the requirements. The present acceptance evidence is static source inspection and packaging checks only. Implementation must preserve Stable Hub governing laws and qualify the actual modified source and native candidate before production admission.

## Ring 0 enrollment authority (R0E01)

See [Ring 0 pass management and MSK enrollment](stable-hub-ring0-enrollment.md) for the planned wallet-bound pass and authoritative ring assignment lifecycle. Ring membership is not inferred from economic proxies or completion history. Operator wallet identifiers and pass credentials must not be disclosed in ordinary Agent participant profiles. The design does not establish live Ring 0 qualification.
