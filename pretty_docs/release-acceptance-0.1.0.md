# Main Computer 0.1.0 — Release Acceptance Gate

**Status:** Proposed release policy; release candidate not yet certified  
**Revision:** 7 · December 8, 2026 — functional acceptance complete in recorded scope; candidate certification open  
**Owner:** Release authority / operator  
**Recommended repository path:** `pretty_docs/release-acceptance-0.1.0.md`

**Companion records:** [Release patch plan](release-acceptance-0.1.0-patch-plan.md) · [Acceptance evidence register](release-acceptance-0.1.0-evidence.md). The latter supersedes older financial-readiness status claims; historical lab runbooks remain historical.

## 1. Release objective

Main Computer 0.1.0 establishes a working, secure distributed compute economy. The release must demonstrate that Mainnet and Testnet operate correctly, that their Stable Hubs route and account for work, that an organization can enroll and manage Workers through SLH and SEH, and that authorized Requesters can purchase or obtain computation subject to enforceable financial and access constraints.

The primary release test is an operational pathway, not a collection of application-rendering checks. A Worker must be able to enter the system, authenticate, perform work, and be accounted for correctly. The organization must be able to allocate the same Worker to public marketplace work or private ORG work without conflicting reservations.

A protocol-conforming disposable marketplace requester is sufficient to represent the Great Library in the employment test. The actual Great Library application is not a dependency of the 0.1.0 employment release gate. A deterministic computation with independently verified output is sufficient for the dual-employment transport and scheduling gate; a synthetic accounting fixture does not, by itself, certify real credit settlement.

## 2. Release decision

- **P0 — mandatory:** Every applicable gate in §3 must pass for the release candidate. A failure, blocked test, unverified assertion, missing evidence, or failed cleanup blocks release. A test cannot pass solely because an HTTP response is successful or the UI renders.
- **P1 — secondary:** Application functionality and packaging in §4. Failures may be deferred only if the affected functionality is explicitly identified as experimental, disabled, or outside the advertised release scope, and the failure cannot compromise a P0 pathway.
- **P2 — deferred:** New functionality, optimization, scale expansion and optional integrations in §4. Not prerequisites for 0.1.0.

A PASS is attached to a defined environment, scope, source/deployment fingerprint and observed postconditions. Isolated lab, deployed-relay lab, live Testnet and live Mainnet evidence are not interchangeable. Retain valid evidence for unchanged components when their dependencies and contracts are unchanged; rerun affected gates after changes. Respect the existing harness's own evidence freshness requirements. Never change a test expectation simply to make a failing implementation pass.

**Release rule:** `GO = all applicable P0 gates PASS + release package verified + no unresolved critical defects + explicit release approval`.

This document defines the proposed criteria; it does not itself execute tests, authorize spending, promote deployments, or certify the current build.

## 3. P0 release gates

### P0-01 — Mainnet and Testnet chain integrity

**Pass conditions:** Both deployed chains independently report the expected network identity, correct genesis/contract deployment, advancing finalized blocks and the authoritative validator topology. Mother/Coolify observations agree with live node and RPC observations; deployed image/source identity and runtime manifests are current. Verify RPC and contract reads, transaction fee readiness and absence of unintended cross-network fallback. Confirm expected quorum resilience in Testnet or an isolated equivalent, not by disrupting Mainnet.

| Network | Expected chain ID | Required environment |
| --- | --- | --- |
| Mainnet | 42424240 | Deployed public Mainnet |
| Testnet | 42424241 | Deployed public Testnet |

Local `test` shares Testnet's chain ID in the repository configuration. Therefore the chain ID alone does not establish network identity: check genesis, configured RPC, deployment manifest, and Hub identity together. Dev and local Test are not substitutes for either deployed network.

**Evidence:** Mother deployment observations, RPC/validator/block observations, verified contract manifest, Coolify deployment identity, network-specific reports. Use the current authoritative deployed topology rather than assuming the checked-in example lists all active Hubs or validators.

**Current evidence:** Both canonical public smokes now return `PASS_READ_ONLY canonical_live=True`. Chain IDs, block reads, PUSH0 gas estimation, registry, deployed runtime presence/hashes and manifests passed. The Testnet manifest was repaired; the new Mother pre-cleanup verifier passed independently against both live chains without writes. See E-001C/E-002C and E-001D. Remaining: candidate binding, finalized-block progression, authoritative validator/quorum evidence and any required artifact equivalence not already established. Runtime presence/hash is not compiled-artifact equivalence.

**Existing starting points:** `tools.mother_deploy`, `tools.mother_coolify`, `scripts/smoke_hub_network_client.py`; the Mainnet and Testnet topology files under `deploy/hub-topology/`.

### P0-02 — Stable Hub availability and routing

**Pass conditions:** Each active Hub for each network is reachable through its intended public endpoint and identifies the correct network, cluster, version, storage namespace and protocol contract. The entry Hub can locate an eligible Worker owned by another Hub where the topology supports it; only the Worker-owning execution Hub executes the authorized session. Live WebSocket heartbeats drive availability; an expired or withdrawn Worker is no longer selectable. No cross-network offers, requests, MSKs or credits are accepted. No stale or incompatible Hub is silently treated as healthy.

**Current public API:** [Stable Hub public network API](stable-hub-public-network-api.md). The prior network-kind defect is resolved on all three deployed Hubs. Both public smokes pass; sequential redeployments and direct concrete-Hub identity checks pass. Actual cross-Hub work routing, remaining active retired-route consumers and candidate evidence are still open. Use controller-attested private configuration, not public disclosure.

**Evidence:** Per-Hub identity and health receipts, real routing correlation (request/session/connection/lease), and isolated multi-Hub tests backed by FoundationDB (FDB). Run the deployed-network wiring smoke for both networks; test paid execution separately under P0-03.

### P0-03 — Credits, paid work and settlement

**Pass conditions:** Testnet must demonstrate an authorized bounded paid request from funding through delivery, exact debit, exact earning, hold release and the supported claim/settlement pathway. Verify the contract/bridge interfaces against authoritative balances and transaction receipts for any bridge operation advertised in 0.1.0. Replay must not duplicate a charge, earning, payout or transfer; failed or canceled work must reconcile without inventing a refund or spendable earning. A settled earning must become available only at the correct settlement boundary.

For Mainnet, repeat the identity, funding/bridge configuration, ledger and settlement readiness checks read-only. **If 0.1.0 is released with live Mainnet paid work or settlement enabled, require a separately authorized, minimal Mainnet canary proving the actual advertised financial path.** A Testnet transaction or synthetic lab settlement cannot certify real Mainnet funds. If the canary is not approved, restrict the release's Mainnet economic capabilities and describe that limitation explicitly; do not label an unrestricted economic release as verified.

**Evidence:** Network-specific wallet and credit snapshots, authorized spending cap, request/charge/earning/claim IDs, hold state, and settlement/bridge receipt as applicable. Use dedicated test or release-canary accounts; never use ordinary personal funds automatically. For the resident ORG financial canary, use its existing verified wallet under explicit operator authorization, not a substitute disposable wallet. Record network-scoped funding, bridge, earnings, spends, and transfer evidence. The zero-credit Mainnet readiness PASS is not a funded-work PASS.

### P0-04 — Hub accounting durability and recovery

**Pass conditions:** In a disposable FDB namespace, show that abrupt owner-Hub process death during funded accepted work causes a surviving Hub to fence the exact dead connection and reconcile the hold once. No late completion from a fenced generation can bill; committed charges and earnings are preserved; missing or ambiguous records fail closed. Verify multi-Hub concurrent reservation, idempotent replay, restart recovery, and absence of orphaned holds. Restart and resumption must preserve committed ledger data.

**Evidence:** Actual process-death lab and FDB transaction evidence, plus Worker-cycle and integrated-market regressions. Run fault injection on isolated processes only; do not kill deployed Mainnet or Testnet Hubs to collect release evidence.

**Current evidence:** 35/35 accounting/recovery regressions and actual isolated FDB owner-Hub process-death campaign PASS (E-004A). Exactly one hold released, requester restored, no charge or earning. This closes that failure scenario, not every restart/concurrent routing or cluster-loss scenario.

**Existing tools:** `tools.stable_hub_lab.crash_recovery`, `tools.stable_hub_lab.run_lab`, and the Stable Hub lab runbook.

### P0-05 — Local security and canonical Worker surface

**Pass conditions:** The official MCEL Worker route is canonical and usable through the trusted HTTPS gateway. Anonymous protected requests are rejected. Legitimate proof-file challenge/response produces a secure, revocable session; protected shell and API access succeeds. Functional tests use this same mechanism with disposable sessions and discover LMS identities without manual ID entry. The parent shell and mounted Worker must match the expected application and build. The normal user session must survive ordinary browser/MC restarts according to the established persistence policy; revoking a test session must not revoke unrelated sessions. No TLS bypass, secret logging or unauthenticated functional test exception is allowed.

**Evidence:** Secure functional smoke, canonical Worker identity live report, and a persistence/restart check on the release candidate. The browser must not substitute a candidate URL for the canonical route.

### P0-06 — ORG-SLH authority and lifecycle

**Pass conditions:** ORG-SLH starts, observes, authenticates, stops and restarts consistently. LMS owns local identity inventory and configuration access; a local identity is not automatically an organizational member. The default administrator identity is discovered and its authority independently verified. Protected Pending/identity reads succeed only with appropriate authority. Unauthorized administrative changes are refused. Verify the identity approval/revocation lifecycle, no unauthorized elevation or removal of protected administrators, and accurate connection/deployment state in the MCEL SLH interface. Stop must not permit a surviving launcher to restart the supposedly stopped service.

**Evidence:** Live read-only and protected SLH tests, disposable mutation tests, restart/stop lifecycle evidence, and the live canonical Worker approval report under P0-08.

### P0-07 — Deployed SEH transport and lifecycle

**Pass conditions:** Canonical deployment discovery, TLS service health, readiness and primary tunnel connectivity are verified. SEH relays the appropriate authentication and work traffic without becoming an independent identity, scheduling or accounting authority. A disposable isolated authenticated channel through the deployed SEH must be usable without interrupting the primary organizational tunnel. Test reconnection, stale connection removal and revocation refusal. Demonstrate deployment lifecycle (including failure/refusal and recovery) in a disposable rehearsal, with a current read-only observation of the primary deployment.

**Evidence:** Deployed SEH preflight/postflight, deployed-channel authentication and reconnect records, and existing lifecycle acceptance evidence. A local mock relay does not qualify as deployed-SEH proof.

### P0-08 — Worker enrollment, approval and connection

**Pass conditions:** Starting with a selected local LMS identity on the canonical MCEL Worker, unapproved access is refused, the signed enrollment request appears in SLH Pending, an authorized administrator approves it, the Worker verifies its approval and authenticates, and revoked access is refused. Test direct SLH and SEH-relayed paths. Verify that an approved managed Worker can register with Worker Bank and that revoked identities cannot re-register. Local selection, a pending request or an approval record alone does not establish an active Worker connection.

**Required evidence:** Live canonical Worker → local SLH approval test plus actual deployed-SEH relayed enrollment, authentication, Worker Bank and revocation evidence. A disposable organization and managed Worker on the deployed isolated channel are sufficient for the relay/Worker Bank part of this gate. If the canonical Worker UI's remote Connect/registration operation is shipped, additionally exercise that actual UI operation; do not infer its wiring from the managed-worker lab.

**Cleanup:** Revoke and remove disposable organizational records. Revoke the test browser session. Record the retained disposable LMS identity if local deletion is not supported; ensure it has no organizational privileges. Never revoke an existing real Worker as a cleanup shortcut.

### P0-09 — Dual employment (public marketplace + private ORG)

**Pass conditions:** One enrolled physical/logical managed Worker, with the same identity and connection generation for both jobs, connects through the actual deployed SEH and performs independently verified computation for a public marketplace requester and for the ORG. A protocol-conforming mock/disposable requester represents the Great Library. Require real SLH/SEH/Hub protocol handling, not a mocked authorization or transport. Synthetic funding and an in-memory Hub are acceptable for this gate.

The Worker must be exclusively reserved for each job, removed from public availability before private execution, and readvertised afterward. Verify one public charge and one earning, the organization's ownership and availability of the earned lab credit after settlement, exactly one private Pinky Promise obligation under the fixture's configured policy, replay safety, reconnect/re-registration, revocation and primary-tunnel continuity. Private work must not be submitted as a public marketplace job or disclose its private payload to the public Hub.

**Required report:** `runtime/reports/slh-seh-dual-employment/report.json`. All 26 existing assertions must pass, together with deployed transport verification and cleanup/postflight. The historical report's `employment_status: PASS` remains valid within its scope. R01 removed the obsolete `GREAT_LIBRARY_REQUESTER_PATH_NOT_VERIFIED` blocker. The corrected deployed run on November 24 reported `SEH_EMPLOYMENT PASS employment=PASS stage=complete reason=verified` with all 26 assertions passing. The contract retains `great_library_status: REPRESENTED_BY_PROTOCOL_MOCK`; the latest console output did not separately print that field. Direct Great Library integration is not a release requirement for this gate. A local-relay PASS does not certify deployed transport.

**Required harness correction before final aggregation:** Remove the Great Library application integration requirement from the overall dual-employment decision. Preserve `great_library_status: NOT_TESTED` (or explicitly label the mock representative), the funding/settlement limitations, and every substantive employment assertion. Add a regression establishing that all valid mock-requester employment evidence yields overall `PASS`. Do not suppress any actual failure. Until the correction is installed, preserve and interpret the original report rather than rewriting it.

### P0-10 — Native Worker marketplace operation (independent of MetaMask)

**Pass conditions:** Live public Testnet managed Worker execution using the native ORG signer, fresh MSK, acknowledged offer/connection, a bounded actual supported model result, correlated charge/hold/earning claim, replay, withdrawal and disposable cleanup. Require current-source isolated native backend/adapter regressions for wrong-network and missing/revoked/expired authorization refusal, durable session cleanup and marketplace action routing. No extension onboarding, personal browser-wallet connection, or browser delivery is inferred from this composite proof. Settlement is separately required by P0-03. Candidate review must bind the historical managed execution and current guard evidence to the exact candidate and deployment.

**Evidence:** Validated R03A managed employment receipt (existing live paid work; do not replay solely for this gate) plus `python -m tools.fa10b_native_worker`, which writes `runtime/reports/fa06-fa08-acceptance/native-worker.json` and never makes public financial mutations. P0-15 retains the entire original browser-specific acceptance requirement.

### P0-11 — Requester authorization and spending enforcement

**Pass conditions:** The native public requester boundary is the actual Stable Hub signed-MSK admission, market price ceiling, available-credit check, durable accepted-session/hold, terminal charge/earning and replay boundary exercised by Captain's requester implementation and shared by ordinary Data requests through O3. Verify denial before execution authorization, insufficient funds, wrong or missing MSK, concurrent reservations, exact charge, failed-work release and no duplicate execution. Preserve the isolated application spending-policy regression (daily limits, consent, uncertain-spend reconciliation) as a separate witness; it is not the public Hub's account policy.

**Evidence:** `python -m tools.worker_consolidated_acceptance --native-core` runs or reuses the isolated native Worker and requester guards and reuses the original validated R03A Testnet paid-work receipt. The new loopback test exercises the real Stable Hub HTTP/WebSocket boundary with Captain's current payload builder and fixture wallets; its deterministic result is not actual inference. R03A supplies the real model result, exact accounting, claim, replay and cleanup. Data's ordinary CLI delegation to Captain is tested in isolation, not as a new live Data transaction. Neither the script nor the functional inventory makes new public financial mutations. No new requester service or Chat Console integration is required. Browser Requester settings/refusal/restoration are part of P0-15, not a freshness dependency for P0-11. The shipped Requester pane exposes policy settings and observation, not direct work submission.

**Evidence reconciliation:** A completed FA09 Reserve payment or resident purchase is a historical scoped financial event, like the earlier R03/R05 evidence. Retain the original report, source hash, exact receipt, ledger deltas and cleanup observations. Revalidate the full semantic receipt before admitting it to functional inventory; if its source hash differs, explicitly label it original-run-only and do not claim equivalence to current source or deployment. Never re-stamp an old report or repeat a payment merely because a broad aggregate hash changed. Current-source isolated and browser proofs still require matching fingerprints; browser evidence retains its 60-minute window. Candidate review and package certification remain separate and require actual candidate/deployment binding.

**Selective proof revalidation:** `python -m tools.release_acceptance --version 0.1.0 --certify` reuses admissible evidence and invokes missing, rejected or explicitly stale proof-specific producers from the existing allowlist: native Worker/Requester, isolated requester/Pinky/ORG maintenance, public read-only chain and Hub verification, isolated quorum and network isolation, isolated accounting recovery, isolated SEH lifecycle, local secure gateway and Worker identity, isolated ORG passthrough and resident read-only preflight, and source preflight. Alternative crash proof is resolved before execution; identical commands run once per certification invocation. Source preflight must match the current source manifest. Historical receipts without current applicability metadata remain historical evidence, not candidate proof. Successful commands must still pass existing receipt validators. A producer has an outer execution limit and no automatic retry after failure or timeout. Separate Testnet readiness refresh requires `--authorize-testnet-org-signing`, authorizing only disposable Testnet MSK issuance/revocation, not payment, resident changes or other campaigns. Missing or stale proofs without a safe producer remain blockers. Use `--certify --report-only` for inspection; the default functional inventory, review-template generation and explicit approval remain non-executing. The certification report records outcomes under `proof_revalidation_execution`. This does not relax candidate binding, canonical application evidence, package validation or reviewer approval.

**Release rehearsal (uncommitted working source):**

```powershell
python -u -m tools.release_acceptance --version 0.1.0 --certify --dry-run
```

This is an executing rehearsal, not `--report-only`. It uses the same selective
proof refresh allowlist, receipt validators, canonical application refresh and
truth audit as certification, but does not require clean Git status, a built
installer or candidate review. Existing bounded source fingerprints are sampled
before and after execution. Dirty Git, missing source baseline and observed
drift are reported without suppressing safe remaining producers. The rehearsal
separately records observed functional passes whose evidence cannot be admitted,
including the installation fixture JUnit and preflight step results. A failed
source binding still forbids proof admission and final certification. Only ordinary
scoped receipts can be reused later under their existing admission rules. The
full portable-source manifest uses the existing bounded scanner with its original
inventory policy (120 seconds, 512 MiB, 30,000 files and 15,000 directories);
limit/unsafe-path errors are reported, never treated as a partial manifest.
Preflight tests continue if a manifest cannot be captured.
There is no automatic Testnet signing, paid work, deployment, resident restart,
installer build/install, release tag or publication. Isolated tests may create
disposable local state and the existing secure gateway check may create/revoke
its own disposable authentication session. Existing producers write their usual
reports; the rehearsal itself writes `runtime/reports/release_acceptance/0.1.0/rehearsal.json`
without replacing `report.json`, `review.json` or `review.template.json`.
After writing the primary report, every release acceptance mode prints its
absolute native filesystem path as the final standalone output line (including
when the result is incomplete or blocked).

`REHEARSAL_COMPLETE` (exit 0) means the observed bounded source was stable,
required scoped evidence was admitted, and the application refresh and authority
checks passed. It does not mean current deployment equivalence or release
certification. `REHEARSAL_INCOMPLETE` (exit 1) distinguishes pending proof keys,
unsuccessful refresh/admission, manually authorized or unavailable producers,
application blockers and source instability. Candidate-only gaps remain explicit.
`rehearsal.proof_breakdown` partitions the outstanding proof obligations into
mutually exclusive diagnostic categories, with counts, proof identities, affected
criteria, current execution and evidence state, observed test counts (or null when
unavailable), source errors/paths, report references and recommended next actions.
Counts describe proof availability, not certified gates; overlapping test suites
are not unique test counts. The breakdown is diagnostic only and does not change
receipt admission, authorization, or candidate requirements.
The rehearsal never evaluates the operator's candidate review, emits a release
approval fingerprint or returns GO; candidate binding, exact Setup.exe lifecycle
verification, critical review and explicit release approval remain required.
`--dry-run` requires `--certify` and rejects report-only, review/template,
approval and signing options.

**Application acceptance refresh:** Executing certification invokes the existing
`main_computer.mcel_acceptance_runner --refresh --check` before application truth
and candidate assessment. The report records `application_acceptance_refresh`.
The existing canonical writer's path is used consistently for executing
certification, report-only and approval, and canonical acceptance must remain
fresh and exact-source. Independent deterministic contracts run even if hosted
receipt prerequisites are missing; no hosted mutation or live AI is invoked.
App-scoped evidence is not relabeled. Source drift blocks report replacement,
and an incomplete/blocked refresh cannot be hidden by a previously passing
report. FLOG presentation diagnostics are excluded from release certification,
including report discovery, surface/semantic maturity predicates and approval
identity. They remain independently executable. Functional acceptance, active
route and requirements authority, independent portable proof, unenrolled
application reconciliation, package and deployment qualification remain
release obligations. See [acceptance evidence](mcel-acceptance-evidence.md).

Preflight prints each source-manifest and verification stage as it begins and ends; failed source-health output includes exact paths and syntax diagnostics. The source-size threshold is advisory: oversized maintained source files are reported as warnings with their paths and byte counts, not release blockers. Existing source selection and blocking syntax checks remain enforced, including maintained source that is Git-ignored but eligible for the release manifest; installed third-party node_modules are excluded from source-health inspection. The full source manifest remains required for candidate preflight. A fresh isolated-suite receipt that proves all required tests passed but records source changes during execution is `SOURCE_INVALIDATED`, not a functional test failure; it is never admitted as current proof. Genuine test failure or an unchanged/invalid blocked receipt remains `EXECUTION_FAILED`.

### P0-12 — Organizational economy and Pinky Promise settlement

**Pass conditions:** ORG marketplace earnings belong to the organization wallet; private authorized computation creates the obligation only when qualifying service successfully completes. No obligation for failed, canceled or duplicate requests or mere public earning. Verify exactly-once obligation and sweep accounting, reserve transfer and durable reconciliation, insufficient-credit behavior, and policy disable/enable behavior. The current authoritative policy must agree with the configured production assessment; do not assume a disposable fixture amount is the production price. Private prompts/results must remain private.

**Evidence:** Existing Pinky Promise integration and settlement tests, including the approved actual Hub-ledger transfer pathway on Testnet if Reserve settlement is enabled for release. Record which monetary effects are synthetic and which are actual. Mainnet settlement is subject to the bounded canary rule in P0-03.

**Current policy and proof boundary:** The [governing Pinky Promise specification](slh-pinky-promise-economy.md) now establishes V2: 20% of the selected Worker's quoted normal marketplace price, rounded up in credit wei. V1 records and lab fixtures are historical; validate the actual quote and assessment. Verify actual payment to the deployed Reserve account through the existing atomic Hub receipt, corresponding organization debit, durable cleared obligation and replay. The Reserve is not an officer's wallet by definition. Neither Captain-recipient equality nor Reserve signing credentials are required; independent recipient readback is optional corroboration. The canonical destination is resolved from the existing network registry `xlag-bridge-reserve`; a missing/invalid registry or a Hub still running the old configuration-dependent handler blocks the live test.

### P0-13 — Automatic ORG-SLH wallet provisioning and financial readiness

**Pass conditions:** On initial resident ORG startup, establish a cryptographically generated organizational wallet once, following the Hub administrator account pattern. Preserve the same account and protected signer across ordinary restarts and upgrades. Import a matching explicitly configured legacy signer where applicable; if existing durable authority cannot be recovered, fail closed rather than generating a replacement wallet. No manual environment variable, wallet address, Hub URL, MSK or admin ID is required for ordinary startup. The signer stays within ORG-SLH; never export it to Workers or Requesters.

Discover the configured network from the canonical network registry (Mainnet default for an unconfigured resident). Verify Hub, cluster, chain, TLS and wallet identity. Obtain or renew an MSK, establish/reconcile wallet binding, and read authoritative balances. Continuous maintenance must recover from temporary Hub outages and expired MSKs while respecting explicit revocation. A failure must block new marketplace admission, not disable local organizational services. Financial readiness must not require positive funding or enable marketplace participation or requester spending against policy. Verify Windows private-state protections without opening or printing the signer.

**Evidence:** `tests/test_slh_organization_signer.py`, `tests/test_slh_financial_readiness.py`, and `python -m tools.slh_seh_lab.org_msk_passthrough --resident`. The resident probe is read-only and checks Mainnet specifically; it is not a Testnet probe or proof of issuing a fresh MSK during that invocation. Require `--resident --restart-baseline` and `--resident --verify-restart` to yield `BASELINE_READY` and `PASS_RESTART` respectively. These modes verify a changed process creation time, old process termination, same public wallet/Hub binding, fresh READY state, unchanged marketplace and requester policy, and actual Windows signer directory/file ACL metadata. They do not restart the service or read signer/MSK contents. The baseline and comparison reports are separate; verify expiry, revocation and outage recovery in isolated fixtures. Confirm a separately scoped Testnet ORG binding without repointing the resident Mainnet wallet or silently switching networks. Verify local service continuity when financially blocked.

**Current evidence (Nov 24):** `PASS_PREFLIGHT_ONLY`, all seven resident checks true, zero blockers; Mainnet binding `CURRENT`, authorization present, financial readiness `READY`. Available, held, spent and bridged credits all zero. Marketplace disabled, zero connected Workers. Resident Mainnet startup, restart persistence and Windows ACL protection are now PASS: 20 Windows regression tests passed, one skipped; `BASELINE_READY` followed by `PASS_RESTART` with actual process replacement and unchanged wallet, Hub binding and policies. Separate Testnet readiness and candidate binding remain outstanding. The earlier `PINKY_SWEEP_CONFIGURATION_REQUIRED`, `UNBOUND` and missing-MSK results are resolved for this observed resident instance, not active blockers.

### P0-14 — ORG-owned MSK and bidirectional marketplace passthrough

**Pass conditions:** The ORG-SLH independently signs and obtains Hub-verified MSKs for its wallet. An enrolled Worker can earn marketplace credits through ORG-SLH; an enrolled Requester can purchase public marketplace work through ORG-SLH using that same organizational wallet authority. Neither receives the organizational signing key or MSK. Administrator authority controls signing operations and spending grants. Default-denied spending, request ownership, price/budget constraints, role separation, forged credentials, duplicate submissions, exact debit/earning and conservative treatment of uncertain liabilities must be verified at backend boundaries. A protocol-conforming mock requester is sufficient; no Great Library application dependency is imposed.

**Evidence:** `python -m tools.slh_seh_lab.org_msk_passthrough` and `runtime/reports/slh-org-msk-passthrough/report.json`; all 16 isolated assertions must pass, including `worker_authorization_origin: ORG_SERVICE`. This is real software/signing with synthetic funds. Require the network-specific live evidence in P0-03 and P0-12 for real economics; require a resident approved Worker account match, actual public and private employment and outbound requester evidence for the release scope. Remote ORG requester traffic over SEH was not exercised by the direct ORG TLS requester test. If remote requester passthrough is shipped, explicitly prove it using the existing relay architecture; do not open the management allowlist or expose local administration as a shortcut.

**Current evidence (Nov 24):** All 16 assertions passed on the operator's machine; resident Mainnet preflight passed separately. Live resident Worker account matching was not exercised because no Worker was connected. Real network transactions, actual live settlement and remote requester relay are not inferred from these results.

### P0-15 — Final MetaMask interoperability (mandatory, execution deferred)

Retain the complete former browser-specific P0-10 campaign, plus the original live requester-policy configuration, refusal and restoration witness: fresh disposable MetaMask onboarding, canonical Worker wallet connection, correct Testnet chain, fresh Hub-verified MSK issuance/revocation and wrong/stale authorization refusal; acknowledged offer, live connection, bounded actual supported model execution and verified delivery; withdrawal, settings/destination restoration and disposable cleanup. Use only the existing real-browser FA05 campaign and its fresh current-source receipt; R03A or isolated proofs cannot pass this gate. No waiver, synthetic provider substitution, or production functionality change.

Historical execution entry point: run only after P0-01 through P0-14 are all functionally accepted, with explicit operator authorization, and only if the existing evidence cannot satisfy the applicable proof policy. The December 8 audit admits all four P0-15 criteria for functional acceptance; it does not waive the candidate-specific browser freshness policy:

```powershell
python -m tools.fa10_acceptance --action metamask-final --authorize-metamask-final
```

This wrapper invokes the existing bounded Testnet campaign with its established safety limits and unresolved-payment refusal. It reuses a fresh fully verified result when available. Core refresh never launches browsers for marketplace acceptance, even with the older `--authorize-testnet-browser-campaign` flag (now a deprecated compatibility flag). The final wrapper runs requester-enforcement if needed before the MetaMask campaign. P0-15 has four proofs; the fourteen core gates still have 36 proofs. Candidate certification still requires all fifteen P0 gates, including P0-15, as well as package and critical-defect review. The existing browser freshness requirement is unchanged.

## 4. Secondary release scope

| Priority | Area | Acceptance disposition |
| --- | --- | --- |
| P1 | Wallet | User and ORG wallets correctly distinguished; network-specific addresses, available/held/bridged balances and any advertised transfer operations verified. Any wallet defect compromising P0 accounting or authorization is a P0 blocker. |
| P1 | MCEL application shell, File Manager, Code Editor, Calculator, Task Manager, Chat Console | Secure launch, correct application identity, fundamental advertised workflows, no unrelated privilege escalation. Existing read-only passes count for those checks only. |
| P1 | Installation and operator experience | Clean setup on the supported release platform; predictable configuration, useful errors, documented startup/stop, update and recovery. Routine testing must not require hand-entered identity IDs or repeated authentication-key uploads. |
| P2 | Direct Great Library application integration | Not required for employment certification; protocol-compatible mock requester is sufficient. |
| P2 | Additional apps, visual polish, large-scale stress targets, expanded network capacity | Defer unless a defect undermines a P0 pathway or an explicitly shipped promise. |

## 5. Existing execution entry points

Run from the repository root in the normal virtual environment. These are existing entry points identified in the supplied snapshot, subsequent patches or recorded successful commands. They are not a new release orchestrator. The November 21 Worker runbook predates the secure HTTPS and canonical-route migration; use the patched versions. For any command that performs wallet signing, spends credits, modifies organization state or injects failures, review the test scope, isolation and authorization first.

### Phase A — source and security preflight

```powershell
python -m tools.release_diagnosis --write-report
python -m tools.mcel_secure_functional_smoke
python -m tools.mcel_worker_identity_live_acceptance
python -m tools.mcel_functional_live_acceptance --app slh --protected-reads
```

### Phase B — deployed networks and Hub

```powershell
python scripts/smoke_hub_network_client.py --network testnet --skip-level4
python scripts/smoke_hub_network_client.py --network mainnet --skip-level4
python -m tools.stable_hub_lab.run_lab --verify-pathway-local --pathway-timeout 600
python -m tools.stable_hub_lab.crash_recovery --topology deploy/hub-topology/smoke-topology.json --timeout 110
```

Use current Mother observations and the Mainnet/Testnet topology configuration to complete P0-01/P0-02. The corrected public-network smoke with `--skip-level4` is read-only, needs no funded smoke wallet, and is not P0-03. Its latest results pass on both networks using the established shared RPC client. The standalone pre-cleanup verifier also passes on both networks; the harness integration and resume guards pass tests, but a complete subsequent Mother deployment has not yet exercised the new stage. Run actual paid and settlement tests under explicit bounded authorization. Follow `pretty_docs/stable-hub-lab-runbook.md` for the separate FDB smoke cluster and crash campaign; do not reuse a production namespace.

### Phase C — SLH/SEH and managed Worker employment

```powershell
python -m pytest -q tests/test_mcel_worker_slh_seh_enrollment_e2e.py
python -m tools.mcel_slh_dangerous_functional_acceptance --mode isolated
python -m tools.mcel_worker_identity_live_acceptance --approval-path --authorize-disposable-enrollment
python -m tools.slh_seh_lab.dual_employment --preflight-only
python -m tools.slh_seh_lab.dual_employment
```

The approval command creates a disposable local LMS identity and modifies only its organizational enrollment; the dual-employment lab uses a disposable ORG and synthetic funds. Verify teardown. Use the existing Pinky Promise and credit-recovery tests for P0-12; validate the current live settlement entry point before authorizing transfers.

### Phase C2 — ORG financial initialization and passthrough

```powershell
python -m pytest -q tests/test_slh_organization_signer.py tests/test_slh_financial_readiness.py tests/test_slh_public_request_gateway.py tests/test_slh_org_msk_resident_preflight.py
python -m tools.slh_seh_lab.org_msk_passthrough
python -m tools.slh_seh_lab.org_msk_passthrough --resident
```

Run the following R01 commands on Windows. The first saves a baseline; perform the normal operator-authorized ORG-SLH restart only after verifying no work or unsettled operation will be interrupted. Then run the second:

```powershell
python -m tools.slh_seh_lab.org_msk_passthrough --resident --restart-baseline
# Normal ORG-SLH restart, then wait until startup reports READY.
python -m tools.slh_seh_lab.org_msk_passthrough --resident --verify-restart
```

Evidence: `runtime/reports/slh-org-msk-passthrough/resident-restart-before.json` and `resident-restart-after.json`. A failed baseline is saved separately and cannot overwrite the successful baseline. `PASS_RESTART` requires both fresh preflight observations, actual process replacement, unchanged wallet/Hub binding and policies, and both Windows ACL checks. No automatic stop, restart, policy change or spending is performed. Exact MSK reuse/renewal is exercised in the isolated startup tests, not by reading live secret material. The current resident probe does not issue MSKs or jobs and cannot prove Testnet readiness. The existing isolated lab issues MSKs against disposable Hub software and uses synthetic credits. Neither command authorizes actual spending. See the patch plan for the proposed network-scoped canary extension, financial evidence and safety conditions.

### Phase D — native Testnet Worker and Requester, then final MetaMask

```powershell
python -m tools.fa10b_native_worker
python -m tools.fa10_acceptance --action refresh --authorize-testnet-org-signing --authorize-requester-browser
python -m tools.release_acceptance --version 0.1.0
```

Reuse the validated R03A paid receipt; core refresh does not run the MetaMask campaign. Run `python -m tools.worker_consolidated_acceptance --native-core` to reconcile the native public requester boundary with the existing paid receipt. Once the fourteen core gates pass, run the separately authorized P0-15 command above. The existing work-cycle cap is two Testnet credits; verify the plan before authorizing it. If a timeout occurs after submission, reconcile the request, override and ledger before retrying. A Mainnet canary requires separate approval.

## 6. Current acceptance disposition (December 8, 2026)

The latest supplied RC05A2 audit (`runtime/reports/rc05a/113a8f7d33244b2fab20d837524bec3f/report.json`) reports `PASS_FUNCTIONAL_ACCEPTANCE`: 15/15 P0 gates and 40/40 criteria, no functional gaps, missing or invalid proofs, unverified historical scopes, or changed/unclassified dependency paths. Of 42 proof records, 36 require candidate provenance and six have scoped source equivalence but still require candidate binding. This is functional acceptance, not a candidate GO. The earlier R01–R05 open queues are superseded for functional disposition; retain their original evidence and scope in the evidence register. Do not replay paid work, settlement or other financial operations merely to refresh evidence.

| Area | Latest disposition | Remaining work |
| --- | --- | --- |
| P0-01 through P0-15 | Functional PASS, 40/40 criteria | Candidate applicability, original source/deployment provenance, exact binding and applicable freshness policies |
| RC04 installer | Scoped receipts PASS, clean install and lifecycle observed | Substantive candidate-bound receipt validators and exact artifact binding; no routine repeat |
| Application certification | Blocked in the existing machine gate | Repair existing requirements/acceptance integration; resolve advertised scope and canonical identities; reconcile receipts and prove genuinely missing required workflows |
| Security and resilience | Isolated real TLS and component receipts located | Check applicability and live domain evidence; close only required missing recovery and bounded integrated workload proofs |
| Critical-defect review | Candidate gate and known-findings validator implemented | Complete candidate-bound operator review; unsupported P1 restrictions remain blocked |
| Web Studio / Revision Control | Separate active replacement campaigns | Verify their final existing receipts and incumbent retirement; do not duplicate campaigns |
| Final release | NOT YET CERTIFIED | Candidate freeze, package verification, evidence binding, decision, explicit approval, publication and post-release verification |

The MCEL V1 four-app architectural qualification is a separate product target, not an additional 0.1.0 release gate. The existing release application gate remains mandatory. A canonical route is treated as advertised by that machine gate; do not silently exclude an active route or waive proof. For 0.1.0 the operator explicitly grants AI Control, Astrometric, Conductor, WebGL, Browser, Desktop and Game Editor a non-MCEL enrollment dispensation while their migration is pending. These remain canonical advertised surfaces, not retired applications or certified MCEL applications. Only missing MCEL truth/requirements/acceptance enrollment is deferred; existing blocking truth findings, global registry integrity, source and route authority, security, installation, functional release obligations and critical-defect review remain mandatory. The dispensation ceases when source evidence shows semantic routing, required MCEL conformance or acceptance enrollment; semantic rollback does not restore it. No other application or release version inherits this policy. Space Captain remains a separate unresolved disposition, not included in this exemption. Reconcile the actual advertised release inventory with the P1/P2 policy in section 4; any restriction requires explicit operator disposition and proof that P0 is unaffected. Missing evidence, malformed requirements, or a registration mismatch are not by themselves evidence of an operational defect. See the [release patch plan](release-acceptance-0.1.0-patch-plan.md) for the only active release work queue.

## 7. Release evidence, packaging and final approval

Use one release candidate (for example, `0.1.0-rc.1`) with a recorded source commit, clean or explicitly enumerated working-tree changes, client artifact hash, Hub/SLH/SEH deployment identities and contract manifest hashes. Capture each gate's test command, start/end time, environment and network, evidence path, exit status, assertion outcomes, authorized spending and observed ledger delta, cleanup result, and responsible reviewer. Store only redacted evidence; private keys, proof files, MSK secrets, cookies, user data, runtime balances that are not needed for certification, and local browser profiles must not be included in the release archive.

Use `tools.release_diagnosis --write-report` as an existing source/package preflight; its candidate report is not a substitute for this functional gate matrix. Verify the actual release package on a clean supported installation, its version, dependency requirements, startup/stop, configuration compatibility, and ability to recover or roll back without losing funds, identity authority or durable accounting. Production deployment changes remain separate, authorized operations.

Maintain a consolidated release report (proposed location `release_reports/0.1.0-rc.N/`) with one entry per gate, evidence links and an explicit `PASS`, `FAIL`, `BLOCKED`, or `NOT_RUN`. A gate with an approved conditional restriction must state exactly what is disabled and why; it cannot claim the restricted feature was tested. Known secondary defects must have an owner and a disposition. No release if there is unresolved unauthorized access, wrong-network operation, incorrect credit accounting, double execution/billing, loss of durable state, irreconcilable holds, or unverified required cleanup.

**Final decision record:**

| Item | Value |
| --- | --- |
| Release candidate / source fingerprint | Pending |
| Mainnet and Testnet deployment fingerprints | Pending |
| P0 gates passed / applicable | Pending |
| P1 exceptions / disabled capabilities | Pending |
| Release package verification | Pending |
| Mainnet paid canary authorization and outcome | Historical functional evidence admitted; candidate binding and original authorization evidence pending |
| Operator approval and date | Pending |
| Release decision | NOT YET CERTIFIED |

Once the evidence is complete and the operator approves, tag and publish the exact accepted build as `0.1.0`. Verify post-release health and record the deployed version. A later change to a core component reopens only affected gates, plus any integration gates whose assumptions changed.

## 8. Basis and next implementation task

This document is based on the November 23 repository snapshot `main_computer_test-20261123-103953.zip`, subsequent secure-functional, Worker approval and SEH dual-employment patches through November 24, and the operator's posted live acceptance results. Revision 2 additionally uses `main_computer_test-20261123-235635(6).zip`, the MSK/passthrough implementation, resident LMS auth fix, financial-startup and automatic-wallet provisioning patches dated November 24, and the latest posted resident and isolated acceptance results. The repository references include `pretty_docs/hub-chain-testnet-mainnet-architecture.md`, `pretty_docs/stable-hub-pathway-assurance.md`, `pretty_docs/stable-hub-lab-runbook.md`, `pretty_docs/worker-mcel-live-functional-acceptance-20261121.md`, `pretty_docs/seh-real-relay-deployment-and-acceptance.md`, `pretty_docs/slh-pinky-promise-economy.md`, and `tools/release_diagnosis.py`. Historical runbooks must be interpreted in light of the subsequent patches. No new live network checks were performed in drafting this document.

**Next implementation:** Follow the [release patch plan](release-acceptance-0.1.0-patch-plan.md). Repair the existing application certification and substantive receipt validation paths; preserve completed functional and installer evidence. Historical revision notes below are not active work orders. No spending, reconfiguration, signer replacement or fault injection is authorized.


**Revision 3 implementation evidence:** R01 is based on `main_computer_test-20261124-155306.zip` plus the previously accepted wallet-provisioning patch (the export lacks that patch and the release documents). 107 targeted tests passed on Linux; one actual-Windows ACL fixture skipped. Isolated ORG MSK/passthrough passed 16/16; local real-relay dual employment passed with the corrected final result. Actual resident restart/ACL and corrected deployed SEH rerun remain pending; full P0-13 remains open for Testnet readiness.


**Revision 4 closure:** Based on `main_computer_test-20261124-171737.zip` and the operator-posted Windows restart report and deployed SEH console results. R01 is complete. P0-09 passes its defined mock-requester, deployed-isolated-channel scope; P0-13 Mainnet readiness/persistence/ACL subgates pass. P0-13 remains open for separate Testnet readiness; funded settlement, full release candidate fingerprint and remaining gates are not certified. Earlier R01 pending statements above are historical. No new live tests were executed while recording this closure.


**Revision 6 (November 25):** Based on `main_computer_test-20261125-153007.zip`, subsequent targeted patches and operator-posted acceptance results. See E-001C/E-002C, E-001D and E-004A. Earlier blocked public preflight observations are historical, not current blockers. No new live tests were executed while recording this revision.


### F3E1 — Installation source evidence versus executable certification

`python -m tools.install_recovery_smoke --release-fixtures` runs the existing
recovery (including all migration cases) and installed-readiness/NSIS integration
suites on Windows against disposable fixtures. It does not install or replace a
live slot. The producer records before/after bounded harness source digests,
exact selectors, Windows platform, and the hash of its JUnit XML in
`runtime/reports/install-release-fixtures/<run>/report.json`. No old unbound
report is upgraded to a source-bound result. A failed latest run, incomplete or
skipped suite, changed source or modified XML cannot certify the fixture scope.

`--certify` discovers/reuses this evidence when current, or runs the same
producer once for both package criteria when missing or stale; report-only and
approval remain non-executing. This is a prerequisite, not sufficient evidence
for either package criterion. A portable source ZIP remains a source-only candidate identity. Clean install and native upgrade/rollback require the exact Setup.exe build receipt and lifecycle evidence described in F3F4B, even when all fixtures pass. The critical-defect-review gate requires a separate candidate-bound review.


### F3F1 — Proof-specific installation fixture scope

The disposable installation fixture producer records a versioned per-file
manifest of its source inputs and binds both execution endpoints to that
manifest's digest. It includes the selected tests, test support, all production
runtime, installer and bootstrap inputs, shared configuration and unclassified
sources in the existing bounded harness inventory. Nonselected top-level test
modules and the explicitly named certification-only readers and release review
records are excluded. A direct new import from a selected test into an excluded
module blocks the snapshot pending scope review. This is an audited fixture
scope, not a generic dependency resolver or an installed executable witness.
Relevant additions, removals, or edits invalidate the fixture result; the
revalidation plan reports the exact affected paths. The original JUnit and
coverage requirements remain unchanged. Legacy reports containing only the
full-harness digest remain historical when that digest differs; no scoped
manifest can be retroactively inferred from the digest.

The existing FA12 comparison also recognizes modifications to the application
acceptance runner and truth-audit readers as certification-only changes for the
isolated financial/native guard proofs. It does not excuse additions/deletions,
changes to shared application authority, or changes to any other unclassified
path. Canonical application evidence, source preflight, the full certification
stability guard, deployment identities, exact candidate artifacts and final
approval retain their original requirements. No financial operation is replayed
or approved by a scoped equivalence decision.

### F3F3 — Critical-defect review

The existing `--certify --report-only --write-review-template` command includes the current critical-review context and a NOT_RUN review entry. It performs no tests or financial operations. `report.json` includes `critical_review_context`: the exact non-critical gate-result digest (including admitted evidence and reviewed decisions), existing central/package requirements findings and their individual hashes, and the three P1 areas from §4 with their required gate IDs. No new defect database is maintained.

Complete this review only after the other mandatory criteria pass on the exact candidate. Use the template's `critical_context_sha256`, actual admitted evidence references and existing reviewer metadata. All open registry findings require an explicit `finding_dispositions` entry with the supplied finding hash, owner, reason, `resolved` or `noncritical` disposition, relevant passed gate IDs (including application authority), and confirmation that P0 is unaffected. Verified/deprecated findings remain visible; unresolved registry critical findings block regardless of review assertions. An open finding's reviewed disposition does not rewrite the source registry. Record other known findings in `additional_findings` (mapping of stable finding IDs to severity, problem, disposition, owner, reason, relevant passed gate IDs and `p0_unaffected`); use an empty object only after checking there are none. `unresolved_critical_defects` must explicitly be empty for PASS.

Each `p1_reviews` area requires `status: verified`, owner, reason covering the actual advertised workflows, the specified gate IDs and `p0_unaffected: true`. The operator must inspect the referenced evidence and any additional required scoped evidence; gate PASS alone does not establish every advertised operation. The current release policy authorizes MCEL enrollment dispensations, not arbitrary feature restrictions. Nonempty `p1_exceptions` remain blocked until an actual restriction and P0 noninterference are established through a substantive verifier. The validator requires current, exact gate results and at least one linked admitted evidence reference; changing the candidate, relevant decisions or finding inventory invalidates the review. Existing final explicit approval remains separate. This is a structured review of known defects, not an independent test oracle or proof that unknown defects do not exist.


### F3F4B — Exact Windows Setup.exe candidate evidence

After all source corrections, commit the exact release tree and use a clean checkout. From that repository, with its Python environment available, build with the existing NSIS builder's opt-in `-ReleaseCandidate` switch and a new output directory under `release_reports`. It captures the existing source manifest and Git identity, verifies staged payload files against tracked checkout bytes, binds the generated NSIS definition, wrapper and package metadata, and checks source and staging again after compilation. The adjacent `<Setup.exe>.release.json` binds the build ID, package inventory, post-install manifest and executable SHA-256. Preserve both files; do not rebuild or replace the executable after lifecycle verification. Untracked staged files, drift or a missing receipt block candidate admission. The ordinary development build is unchanged.

Use the existing `scripts/windows/verify-main-computer-setup-path.ps1` with `-ReleaseCandidate -Apply` and the same exact executable for `Install`, `Upgrade` and `Revert`. These are **real Debug-slot operations**, not fixtures; use a disposable supported Windows host or VM. Do not run against a Debug slot containing valuable data. Clean install requires an empty slot, not fresh replacement. Separately establish a different supported predecessor build with representative disposable state before Upgrade; the candidate must differ from the predecessor. Revert must restore that exact predecessor using the same candidate Setup.exe. No automatic installation, upgrade, rollback, deletion or financial replay is authorized by certification. The existing runner verifies the Setup operation receipt, extracted bytes, installed package inventory and bytes before startup, migration, native installed readiness, carried state and rollback preview/apply. It reuses the existing selected-installation stop authority to verify quiescence after each operation. The release-only path retains hash-bound subordinate reports and journals in a private per-run directory under `runtime/reports/setup-path-verification`; do not publish these local reports or include them in the installer. Keep the top-level `<run>.json` and its detail directory together.

For release review, set `candidate.package.path` to the repository-relative Setup.exe and `candidate.package.sha256` to its exact hash. The validator reads the adjacent build receipt and includes its hash in the candidate identity. Retain the current installation-fixture report and its JUnit references in both package gate reviews. Add the exact release-mode Install report to `PACKAGE/clean-install` and the matching Upgrade and Revert reports to `PACKAGE/upgrade-rollback`, each as the existing `{path, sha256}` reference. Complete the normal reviewer metadata and candidate binding. The validator refuses missing or changed details, a source ZIP, a fresh replacement, failed installed readiness or stop, a different executable/build or an unlinked upgrade/rollback sequence. Review remains explicit; these local receipts are not signed third-party attestation and do not prove a clean OS or all Windows/runtime configurations. Installation fixture evidence remains a separate prerequisite, and the rest of the release gates and final approval are unchanged.

### F3G1B4 — Retain observed application failures

Every canonical acceptance refresh writes a unique diagnostic JSON under
`runtime/reports/mcel-acceptance/diagnostics/<run-id>/observations.json`.
The release report embeds that run's diagnostic in
`application_acceptance_refresh.diagnostic`, including all contract outcomes,
commands, timing, execution origin, and complete captured pytest stdout/stderr
for nonpassing executions. Rehearsal additionally summarizes nonpassing
contracts. Passing output retains the existing bounded tail. Reports are local
diagnostics and may contain test output; review before sharing.

Source drift or an unavailable final provenance scan never promotes these
observations into canonical evidence. The prior canonical report remains
unchanged and the existing nonzero exit and release blockers remain in force.
The diagnostic schema and noncanonical scope are deliberately distinct from
acceptance evidence. No test or live operation is replayed to obtain a traceback.

### F3G1B5 — Proof-producer and interrupted campaign diagnostics

Every executed proof producer has its own run directory under
`runtime/reports/release_acceptance/0.1.0/diagnostics/<run-id>/command-XX/`.
The two live streams are retained separately in `stdout.log` and `stderr.log`;
`proof_revalidation_execution` records their paths, exact command, working
folder, Python version, platform, duration, return code, exceptions and newly
written receipt references and selected diagnostics. Non-admitted executions
also include captured output. Shared isolated pytest producers retain failing
JUnit case messages and details before temporary XML disappears. Installation
fixture report/log/JUnit paths remain associated with the run. Portable source
preflight receipts still exclude host-specific output; local step diagnostics
are stored under `runtime/reports/release-preflight-diagnostics/`.

The proof journal `proofs.json` and campaign `campaign.json` are atomically
checkpointed during execution. Application refresh also checkpoints completed
contracts in its own `partial.json`; the campaign records that location before
execution. A controlled interrupt or unexpected evaluation error leaves the
prior final release report untouched and prints the native campaign diagnostic
path. These partial reports are not release evidence. No test is automatically
retried. An abrupt process kill can still lose the active test's unflushed
output; missing or incomplete capture is not a passing result. Logs are local
and apply best-effort credential redaction (no environment or locals dump).
Inspect before sharing; redaction cannot guarantee removal of arbitrary
secrets printed by a child. Existing test, receipt, and final candidate
admission requirements remain unchanged.

### RC05B10F3G1B8 — Receipt admission diagnostics and installation fixture scope

The rehearsal runs the existing read-only receipt validators against newly
written producer receipts immediately after each command, then repeats normal
historical discovery for admission after the refresh batch. `receipt_validation_after_producer`
and `receipt_validation` in `proof_revalidation_execution` retain validator decisions,
source comparison, rejection details and references. The latter is also projected
into the outstanding proof breakdown. A successful producer or diagnostic does
not grant certification. Boolean-only validators report the failed validation
boundary when they cannot identify a narrower predicate. No additional live
operation is authorized.

The disposable installation fixture validator retains the original complete v1
source manifest and verifies its hash and JUnit witnesses as before. Reviewed
existing Chat Console browser-controller and standalone game/agent campaign leaf
revisions can be exempted in the *comparison* only. The full changed-path list,
explicit exemptions and blocking paths are retained. Additions, deletions,
unknown files, installer/export sources, shared runtime and test infrastructure
remain blocking. The producer's before/after source guard is unchanged. No
exemption applies to exact candidate package, native installed lifecycle or
release approval. A valid historical but stale installation receipt is retained
in the proof plan rather than described as missing.


### RC05B10F3G1B9 — Portable preflight inventory correction

The full portable-source manifest and working-source witness share virtual
environment directory exclusions (including named `.venv-*`, `.venv_*`,
`venv-*`, and `venv_*` environments). The root
`graphify-vs-website-editor-rag-artifacts/` experiment output is explicitly
pruned before traversal. No similarly named nested source tree is exempted.

Preflight, portable ZIP verification and candidate source binding continue to
use the full portable-source manifest; they do not adopt the narrower working-
source roots. Unknown inputs, component source, real source changes, unsafe
included paths, and scan limit failures retain their existing treatment. The
exact package inventory must still match; excluded local outputs in a package
are unexpected members. A fresh preflight receipt is needed after this policy
and source change. Run `python -m tools.release_diagnosis --write-report
--timeout 900` independently before another complete rehearsal.

### RC05B10F3G1B9A — Shared generated-artifact inventory policy

Both bounded scanners now use the same directory-pruning and generated-path
rules in `tools/release_diagnosis.py`. The working-source witness advances to
`mcel.release-harness-working-source.v5`. The full portable manifest keeps its
broader source roots, including component and unclassified inputs. The narrower
working witness retains its distinct scope and installation-owned configuration
exclusions. Portable ZIP validation derives the exact expected inventory from
the full manifest, so excluded dependency or report files cannot be added to
an otherwise valid source ZIP.

The shared policy prunes installed `node_modules`, Python packaging metadata
(`*.egg-info`, `.eggs`), coverage output (`htmlcov`), local FoundationDB client
cache, chat variable and spreadsheet state, named virtual environments and
known generated browser acceptance output, contract build/transaction outputs,
local-platform generated compose files, scheduler lab output, generated
component-doc work/archive and metadata, Supercut output, and the named root
Graphify report/archive family. A directory named `env` is excluded only with
an ordinary `pyvenv.cfg` and a recognizable Windows or POSIX venv layout.
Browser cache/report and project-specific paths are matched at their known
locations; arbitrary `build`, `dist`, `cache`, `env` and similarly named source
paths remain eligible. Dependency declarations, lockfiles, source fixtures and
unclassified inputs remain covered. Native installed dependencies require their
separate package/lifecycle verification; excluding a local download cache is
not a native dependency certification.

The Windows installer and test export are distinct package profiles, not the
portable source ZIP. In particular, the test export intentionally preserves
selected `runtime/websites` source, whereas the portable ZIP verifier and
installer exclude runtime state. This patch does not silently change those
package profiles or claim website certification. No generic installer/export
exclusions for `build`, `dist` or `cache` are imported into the Python source
scanner. Scan bounds and included-path safety checks are unchanged. Run fresh
isolated preflight after applying this policy before relying on its receipt.

### RC05B10F3G1B9B — Local state boundary and exact preflight drift

The full portable source inventory and portable ZIP verifier use the same
`build_source_manifest` authority. Both bounded source scanners now exclude
confirmed root-local state (including wallet/session state, heartbeat output,
worker session logs, smoke-run worktrees, root reports, nested test exports and
patch metadata). Location-specific rules preserve similarly named source/test
fixtures elsewhere. The reserved worker multi-session key cache name is excluded
at every depth, as required by the repository ignore policy. No secret values
are read or copied. Unclassified inputs and actual component sources remain
covered. The working-source policy revision is v6; do not reinterpret earlier
receipts as having been collected with the new policy.

Preflight retains the bounded baseline manifest in memory until the final
scan. `source_manifest_drift` records `UNCHANGED`, `CHANGED` with sorted
`added_paths`, `removed_paths`, and `modified_paths`, or `UNVERIFIED` if either
inventory is unavailable/invalid. A same-size byte change is a modification.
The existing baseline digest and complete-step admission checks remain
mandatory. The rehearsal retains these observations in the receipt validation
and proof breakdown; valid historical preflight receipts also report current
source differences. No additional full scan is needed to compute the diff.

The native installer and component test exporter remain separate package
profiles. Their actual staged payloads require independent lifecycle/package
verification; this change does not silently alter their selection rules. The
available exporter baseline differs from the live Windows manifest; reconcile
its additional native staging rules only against its current source.
