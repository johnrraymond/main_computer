# WEC05A — Implementation Census and Reconciliation Register

Companion to [Stable Hub Wallet Trust Authority](stable-hub-wallet-trust-authority.md). Static inspection of `main_computer_test-20261215-093826.zip`; paths below are repository-relative. This census identifies existing owners and gaps for defensive reliability estimation. It does not establish live service behavior or authorize implementation changes.

## Existing sources and findings

| Source / symbol | Observed source behavior | Required reconciliation |
| --- | --- | --- |
| `main_computer/stable_hub.py` — `StableHubHTTPServer.__init__` | Creates Worker session, market, accepted-work and payout ledger directories sharing `worker_session_store`; MSK service has its own store. | Reuse existing scope and transactional authorities; do not create a second ledger. |
| Same — `_handle_worker_live_session_websocket` | Validates MSK, checks wallet/account binding; Hub creates connection and Worker ID; records owner and market together. | Wallet is the persistent assessment identity, not the routing slot. |
| `main_computer/stable_hub_msk.py` — MSK store/service | Wallet-bound key records, durable variants and wallet-scoped revocation. | Preserve existing authentication; estimator does not become a key or ring authority. |
| `main_computer/stable_hub_worker_sessions.py` — `normalize_worker_market_profile`, `record_worker_live` | Normalizes advertised ring/partition profile; fallback `ring-1`; market record stores wallet, account, connection and owner fields. | Actual ring admission and Ring 3 fallback policy require separate qualified authority; do not infer Ring 0 from market claims. |
| Same — `_normalize_store`, `FoundationDbStableWorkerSessionStore`, `stable_worker_session_store_from_topology` | Existing shared document store with transaction interface and memory/JSON/FDB variants; recognized maps include accepted sessions, market workers, payout accounts and earnings. | Design bounded durable fact/history storage in WEC05B; ensure concurrent correctness, migration and performance. No new datastore selected. |
| Same — `StableHubPayoutLedgerDirectory._account_payload`, `get_account` | Exact integer-credit fields for available, held, spent, earned and bridge-completed balances; account identity and timestamps. | Read scoped facts, not display-rounded amounts. Determine eligible balance definition and distinguish earnings, available amounts and outstanding liabilities. |
| Same — `spend_request_credit`, claim/settlement methods | Existing economic identity and earnings accounting. | A paid completion is not correctness evidence; no trust-related financial mutations in shadow mode. |
| Same — `StableHubAcceptedWorkSessionDirectory.record_accepted`, `record_succeeded`, `record_failed` | Stores work, request/session IDs, connection-bound Worker, terminal status and payout information; successful terminal events retain response content. | Preserve authenticated wallet association independently of changing live slots; separate execution report from independently established reliability. |
| `main_computer/stable_hub.py` — `_handle_worker_terminal_message`, `_public_worker_result` | Terminal handler coordinates durable result and payout effects; existing public projection. | Future result snapshots require privacy and idempotency review; no trust claims derived from Worker-returned content alone. |
| Same worker-session directory — `purge_expired_terminal_payloads` | Scrubs content and selected session fields after 24-hour terminal continuation interval; retains financial and identity-related audit obligations. | Longer retrospective evidence custody is unresolved; preserve the existing sweep and privacy contract until a separate authorized retention design is qualified. |
| `main_computer/model_execution_contract.py` — `request_contract`, `market_supports`, `verify_execution_result` | Existing model/operation matching and result contract. | Do not equate structural model contract validation with deterministic byte-perfect reference or factual proof. |
| `tools/stable_hub_lab/ring3_trust_model.py` — `TrustModel` | Explicit in-memory simulation; wallet/account and key fixtures; independent host observations, economic model and invariant checks. | Research precedent, not a live wallet reputation estimator. Economic simulation policies do not automatically transfer to production. |
| `tools/stable_hub_lab/ring3_verification_adaptive.py` — `AdaptiveCascade`, `run` | Synthetic scoped evidence, comparative policy experiment and optional event sink. | Existing WEC screening results are not calibrated real Worker reliability. Use controlled fixture evidence and separate empirical qualification. |
| `tools/stable_hub_lab/run_lab.py` | Existing cluster lifecycle, live session smoke, verification and integrated market stress entry points. | Reuse authorized lab infrastructure after shared trust contracts qualify; no new lab topology required by WEC05A. |
| `pretty_docs/byzantine-agent-requirements.md` — BA-L13, BA-O31, section 6.4 | Ring 0 reference convention, Ring 3 applicable Worker estimate and explicit unknowns. | Hub becomes owner of participant estimate; Agent retains result/aggregate assessments. |
| `pretty_docs/stable-hub-governing-laws.md` | Financial conservation, identity, replay, atomicity, privacy and native correspondence obligations. | Extend without weakening current laws or claiming existing proof covers new behavior. |

## Critical gaps and decisions

1. **Ring admission:** the inspected market profile is not an independent ring admission receipt. The default observed in this snapshot is `ring-1`, not the desired Ring 3 fallback. Establish the actual admission contract separately before treating any returned score as privileged reference assurance.
2. **Identity continuity:** authenticated wallet binding exists, but live Worker routing is deliberately connection-scoped. Durable participant history needs canonical wallet scope independently of those slots.
3. **Evidence versus payment:** financial settlement and model result contracts do not provide independently established semantic correctness or actual execution proof. Historical verified counts must not be fabricated from completed-work totals.
4. **Retention:** the 24-hour terminal content scrub conflicts with indefinite retrospective verification if the Hub is assumed to be the sole content custodian. Define authorized evidence custody before changing retention. Existing expired payloads cannot be retroactively restored by this design.
5. **Economic semantics:** exact ledger fields exist, but the proposed eligible balance and its predictive relationship to reliability are not established. Neither wealth nor an observed balance can substitute for independent evidence.
6. **Projection:** no three-estimator wallet snapshot contract was established in the inspected pathways. Existing Agent synthetic trust is not an authoritative Hub estimate. WEC05B–E must establish the contract before BA05F consumes it.
7. **Persistence and qualification:** shared store reuse is a candidate, not proof that unbounded history is appropriate for its document layout. Assess record growth, transaction cost and privacy; retain old accounting behavior. Live FDB, native correspondence and cross-Hub consistency require new tests.

## Existing regression anchors for later implementation

The following source tests were located, not executed by WEC05A. Their current scopes do not establish the new requirements.

- `tests/test_stable_hub_worker_live_session.py`: `test_same_wallet_concurrent_connections_have_independent_hub_slots`, `test_wallet_is_economic_identity_across_connection_slots`, `test_payout_claim_authority_is_wallet_not_connection_or_client_label`.
- `tests/test_stable_hub_fdb_atomic_accounting.py`: existing concurrent accounting, owner/market atomicity, recovery and receipt replay tests; deterministic fake FDB does not substitute for a live cluster.
- `tests/test_stable_hub_backend_parity.py`: shared directory mutation and idempotency controls.
- `tests/test_stable_hub_payload_retention.py`: old terminal payload scrubbing without deleting economic facts.
- `tests/test_stable_hub_financial_privacy.py`: canonical result digest rather than semantic payload in earnings; public discovery and attestation privacy.
- `tests/test_stable_hub_lab_ring3_trust_model.py`: deterministic model and independent evidence fixtures.
- `tests/test_stable_hub_lab_ring3_verification_adaptive.py`: existing synthetic screening controls.
- `tests/test_law_stable_hub.py` and the law/native qualification described in `pretty_docs/stable-hub-governing-laws.md`: reassess law and executable correspondence after code changes.

## WEC05A scope boundary

Only the two new Markdown documents are added. Existing documents, source files, tests, production behavior and deployment state are unchanged. The requirements supplement BA03/BA03A and subsequent BA smoke work without depending on their exact file revisions. Later implementation must reconcile the relevant current source snapshot and governing contracts before editing. Static findings describe the supplied archive, not necessarily the current live repository. No claims are made about deployed model capability, current Worker balances, real participant reliability, live ring admission, production security or performance.
