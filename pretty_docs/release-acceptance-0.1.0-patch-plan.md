# Main Computer 0.1.0 — Release Patch Plan

Revision 6 · December 8, 2026 · Functional acceptance PASS; final certification open

Governing document: [Release acceptance gate](release-acceptance-0.1.0.md). Historical and current proof: [Evidence register](release-acceptance-0.1.0-evidence.md). Certification instrumentation: [RC01B](rc01b-harness-acceptance.md).

## Objective and baseline

Finish the secure distributed compute economy release without expanding product scope, redoing completed work, or modifying working applications to satisfy bookkeeping. The December 8 RC05A2 audit (`runtime/reports/rc05a/113a8f7d33244b2fab20d837524bec3f/report.json`) admits 15/15 P0 gates, 40/40 criteria, and 42 proof records (36 historical provenance required, six scoped source-equivalent candidate binding required). It found no functional gaps, invalid proofs or changed/unclassified dependency paths. RC04 has passing scoped installer path receipts. These are not final candidate approval.

The MCEL V1 four-app architecture qualification is governed separately by [its product contract](mcel-v1-product-contract.md). The existing release application gate is mandatory for the shipped canonical inventory. Do not assume all registered experimental surfaces need new features, or silently remove a canonical route from certification. Agree any advertised-scope restriction with the operator under the existing P1/P2 rules.

## Current execution queue

This is the only active release closure queue. IDs below organize the work, not additional requirements. Each implementation patch must have a concrete defect/obligation, a bounded diff, an objective exit and a dependency-aware evidence disposition. Reuse existing authorities, tests and receipts. Do not introduce a separate registry, proof system, deployment system or application architecture.

| Work package | Disposition / next action | Exit condition |
| --- | --- | --- |
| RC04 | COMPLETE in recorded installer scope | Preserve campaign and clean-install receipts; final candidate binding remains |
| RC05A/A1/A2 | COMPLETE in recorded audit scope | 15/15 P0, 40/40 criteria; retain exact provenance requirements |
| RC05B2B1 | SKIP separate audit | Existing MCA, RC05B2A and package authority inventories suffice; only targeted current-source checks needed |
| RC05B2B2–B4 / RC05B2C | NEXT: repair existing requirements and acceptance discovery | Diagnostic comparison of central and package inputs through existing parser and proof authorities; fix actual schema/binding defects without losing requirements; resolve runner regressions; controlled cutover only after differential tests pass |
| RC05B2D–F | Application evidence and identity closure | Admit applicable existing receipts; reconcile actual canonical/advertised identities; exercise only required unproven workflows; no blanket app rewrite |
| RC05B4A/B | Clean-install and upgrade/rollback validators | `PACKAGE/clean-install` and `PACKAGE/upgrade-rollback` substantively verify matching actual RC04 receipts, artifact identity, assertions and cleanup; reject fabricated, mismatched or incomplete evidence |
| RC05B4C | Critical-defect validator | `CRITICAL/defect-review` verifies actual defect dispositions and permitted P1 restrictions; no assertion-only PASS |
| Web Studio / Revision Control | Parallel existing campaigns | Confirm replacement functionality and retire incumbent only when existing cutover acceptance supports it; no duplicate RC campaign |
| RC05B3A | Gateway isolation | Reconcile isolated real TLS proof; locate live read-only domain receipt or run only missing checks; bind candidate |
| RC05B3B/C | Email and Wallet evidence | Reconcile restart/recovery and advertised transfer evidence; no confirmed operational defect; no new mailbox ACL, legacy controls or financial replay without a demonstrated requirement and separate authorization |
| RC05B3D | Component resilience | Reuse located Gofer/SLH/SEH/backend proofs within their actual scope; test only causally necessary missing checks |
| RC05C1–C3 | Bounded integrated operation and RC05 aggregation | Representative mixed workload, resource stability, cleanup and existing mandatory operational checks; no new scale target or arbitrary combined-fault gate |
| RC06A–E | Candidate freeze, build, binding, regression and final certification | Exact source/build/deploy identities; all required proof applicability and substantive validators pass; actual release decision eligible for explicit operator approval |
| RC07 | Official publication | Publish only exact approved artifacts through existing publication authority; verify distribution hashes and version |
| RC08 | Post-release verification | Verify distributed release and recorded health; reopen only affected requirements if a defect is found |

## Next patch boundary: RC05B2B2 / RC05B2C

The governing [application scaffolding specification](mcel-application-scaffolding.md) assigns package-local responsibility, and [acceptance evidence specification](mcel-acceptance-evidence.md) already defines central and package-local input discovery. `tools/release_application_gate.py` currently builds the central requirements registry; `main_computer/mcel_app_prove.py` already validates package-local contracts using that same parser. The latter also depends on central strict-schema readiness. Both contain real incomplete inputs; simply concatenating documents or calling the package proof runner cannot resolve duplicate identities, missing bindings or strict-schema violations.

Reuse those authorities. Establish an explicitly selected diagnostic comparison against incumbent behavior, not a second registry or wholesale replacement. Keep legacy central bindings for genuinely legacy contracts; package-local authored requirements and bindings remain package-owned. Diagnose duplicates, incompatible meanings and absent required block families without inventing requirements or silently passing malformed contracts. Compare complete requirement identities/semantics, binding coverage, scope and actual proof results, not warning counts. Keep the incumbent default until focused and adversarial regression passes. Use existing app-level proof only in the scope it actually establishes. No new application feature, runtime route, authentication, deployment, wallet, accounting or service change is authorized by this tranche.

## Evidence and change control

- Apply reviewable repository-relative patches from current source. Do not overwrite intervening parallel edits. Preserve state, credentials, ledgers and original reports. Do not restart services, alter deployed components, or run monetary operations for a documentation or registry change.
- `pretty_docs` participates in full source manifests; documentation changes can change candidate/truth fingerprints. Use existing provenance and scope validators to determine actual applicability. Do not rewrite old receipts or broaden dependency exemptions to accommodate a patch. No blanket retest or financial replay follows from a documentation-only change.
- Functional aggregation is `python -m tools.release_acceptance --version 0.1.0`. Separate exact-candidate review is `python -m tools.release_acceptance --version 0.1.0 --certify`. Neither command is an authorization to spend, publish or approve. Use existing report locations under `runtime/reports` and candidate/review paths defined by the harness. Explicit approval remains tied to the exact decision fingerprint.
- All mandatory release gates remain in force. Treat unknown evidence as unknown, not proof of failure or proof of success. For a genuine operational defect, fix the narrow causal path and rerun its affected acceptance; otherwise close evidence/authority work without changing the product.

## Immediate next action

Review the documentation-only convergence patch against the current checkout; then proceed directly to the targeted requirements/acceptance integration fix above. No new ownership inventory tranche. No repetition of R01–R05 or RC04 is ordered.

## Historical R01–R06 execution record (November 25 snapshot)

The following is preserved historical planning context, including former commands, prerequisites and exit conditions. It is not an active execution queue or authorization. December 8 disposition above governs.

### R01 — Close evidence gaps and normalize acceptance reports (no paid work)

**Historical status:** COMPLETE; P0-09, P0-13, P0-14. **Target:** `tools/slh_seh_lab/dual_employment.py`, `tools/slh_seh_lab/org_msk_passthrough.py`, related acceptance-contract tests.

- Remove only the obsolete `GREAT_LIBRARY_REQUESTER_PATH_NOT_VERIFIED` blocker. Require all 26 actual employment assertions, verified deployed transport and clean postflight for PASS. Keep the mock requester and synthetic settlement metadata. Regress true assertion failures and cleanup failures.
- Archive the operator's resident preflight before a normal authorized ORG-SLH restart. After startup, rerun the same diagnostic; compare public wallet address, Mainnet binding, authorization presence, readiness and unchanged marketplace/spending policy. Add a read-only comparison mode or helper to the existing test, not a separate browser/auth framework. Verify actual service restart, not merely two reads from one process. Never compare or print MSK secrets.
- Inspect Windows ACLs of the canonical signer directory/file using metadata only; verify no unauthorized access. Confirm existing signer recovery and renewal/outage tests remain green. No environment-variable provisioning should be necessary on the resident lane.

**Implemented R01 commands (run on Windows):**

```powershell
python -m tools.slh_seh_lab.org_msk_passthrough --resident --restart-baseline
```

Require `BASELINE_READY`. Perform the normal authorized ORG-SLH restart when idle and safe; allow financial readiness to become READY. Then run:

```powershell
python -m tools.slh_seh_lab.org_msk_passthrough --resident --verify-restart
python -m tools.slh_seh_lab.dual_employment
```

Require `PASS_RESTART` and `SEH_EMPLOYMENT PASS employment=PASS stage=complete`. Baseline and comparison evidence are retained separately under `runtime/reports/slh-org-msk-passthrough/`. The test does not stop ORG-SLH, change policy or spend credits; the dual-employment lane uses synthetic funds. A failed Windows ACL check remains a blocker, not an excuse to bypass or silently repair credentials. The prior live 26/26 deployed employment evidence remains valid in its historical scope.

Focused regressions:

```powershell
python -m pytest -q tests/test_slh_resident_restart_acceptance.py tests/test_slh_organization_signer.py tests/test_slh_financial_readiness.py tests/test_slh_org_msk_resident_preflight.py tests/test_slh_seh_dual_employment.py tests/test_slh_org_msk_passthrough_acceptance.py
```

**Implementation validation:** 107 passed, 1 skipped (actual Windows ACL fixture on Linux); isolated MSK/passthrough 16/16 PASS. **Exit achieved:** Windows suite 20 passed, 1 skipped; `BASELINE_READY`, `PASS_RESTART`, and corrected deployed `SEH_EMPLOYMENT PASS employment=PASS stage=complete` (26/26) observed. See E-013B and E-009B. R01 does not close P0-13's separate Testnet readiness or certify real settlement.

### R02 — Network-scoped release preflight and Hub integrity

**Priority:** IN PROGRESS — public preflight and isolated owner-Hub recovery PASS; remaining P0-01/02/04/13 evidence open. **Target:** existing network-client smoke, Mother observations, Stable Hub lab, resident diagnostic.

- Verify current Mainnet/Testnet identities, genesis/contract manifests, advancing finalized blocks, actual deployed Hub topology, network-specific health/routing and storage evidence. Chain ID alone is insufficient (local test can share Testnet ID).
- Extend resident diagnostic to explicitly select and verify the intended network and instance in the test report. Present mode is hardcoded to Mainnet. Testnet must use a separately scoped ORG state/wallet binding; do not repoint or clear the resident Mainnet binding. Reuse canonical registry and automatic signer implementation. No manual endpoint or identity ID input in normal test execution.
- Run isolated FDB crash/recovery and cross-Hub reservation/accounting tests. Do not disrupt public Hubs. Collect candidate deployment fingerprints.

**R02 disposition (no paid work):**

1. R02-A — PASS for the identity defect and targeted endpoint-removal regressions. All three deployed Hubs now return correct `network_kind`; deployment generations unchanged. Keep active retired-endpoint consumer review open, correcting only demonstrated active dependencies.
2. R02-B — PASS. The smoke now uses the established shared `JsonRpcClient`, with private routing refused for public certification. Both canonical public chains pass; no Cloudflare policy change was required. Preserve explicit API client identification; no fallback or browser impersonation.
3. R02-C — PASS for manifest repair and recurrence protection in tested scope. The metadata-only rectifier repaired Testnet's two contract addresses and three RPC fields. Both read-only smokes pass. `pre-cleanup-verify` is integrated in the Mother add-node harness before cleanup; 28/28 tests pass including resume protection. Independent live verifier runs pass on both networks with no writes. Next routine deployment supplies full harness execution evidence; do not redeploy just to collect it. Contract presence/hash does not prove independently compiled artifact equivalence.
4. R02-D — PARTIAL PASS. Both public smokes, Hub Control inspections, all three concrete identities, 35 accounting/recovery regressions, and real isolated FDB owner-process death/recovery pass. Finish active endpoint consumer review, remaining chain/topology and actual routing evidence (including cross-Hub work where supported), review remaining durability coverage and certify isolated Testnet ORG readiness. Preserve the resident Mainnet binding and R01 evidence.

**Existing entry points:**

```powershell
python scripts/smoke_hub_network_client.py --network testnet --skip-level4
python scripts/smoke_hub_network_client.py --network mainnet --skip-level4
python -m tools.stable_hub_lab.run_lab --verify-pathway-local --pathway-timeout 600
python -m tools.stable_hub_lab.crash_recovery --topology deploy/hub-topology/smoke-topology.json --timeout 110
```

The corrected public read-only smokes use the canonical HTTPS registry and compare the deployment manifest independently; they do not require a funded smoke-client wallet or its key. Reports, including blocked results, are written to `runtime/hub/hub_network_client_smoke_testnet.json` and `runtime/hub/hub_network_client_smoke_mainnet.json`. These checks passed on both public networks. They alone do not prove finalized-block progress, actual work routing or the candidate topology. The concrete-Hub identity checks and isolated process-death campaign also passed separately. Review FDB lab runbook and isolated namespace before executing recovery tests. The smoke skips paid work. **Exit:** independently verified network/Hub observations, recovery evidence, separate Testnet financial readiness. No production funds moved.

### R03 — Resident Worker enrollment, connection and public earning

**Priority:** P0-07/08/09/10/14. **Depends on:** R01, relevant R02 preflight. **Target:** existing MCEL Worker identity/live acceptance, managed Worker runtime, ORG marketplace controller and lab helpers. Inspect actual candidate before changing any route.

- Reuse secure HTTPS session and automatic LMS administrator discovery. Use an approved disposable Worker identity for the live test; keep ordinary members intact. Verify actual canonical Worker → deployed SEH primary organizational tunnel → resident ORG → Worker Bank registration and account mapping. If the persistent managed Connect UI is missing, implement only that missing bridge; do not claim the lab proves it.
- Record prior marketplace/scheduler policy and obtain operator authorization before enabling public offers. Offer only bounded, eligible test capacity. Require Hub acknowledgement and prove the public offer belongs to the resident ORG wallet, not the individual Worker wallet.
- Use a protocol-conforming mock public requester with explicitly bounded funding and an independently checked result. First certify Testnet. For Mainnet, require separate authorization for the payer, offer, maximum liability, allowed model and duration; use the actual resident ORG wallet as earning beneficiary. No auto-funding or fallback between networks. Compare request, session, Worker identity, connection generation, owning Hub, charge and earning receipts. Verify claimed/settled spendable credit only at its real authoritative boundary.
- Withdraw the canary offer, restore policy, remove only disposable enrollment and revoke the test session. Record unsettled obligations, holds and cleanup. Keep the organization wallet itself persistent.

**Existing baseline commands:** `python -m tools.mcel_worker_identity_live_acceptance --approval-path --authorize-disposable-enrollment` (local approval only); `python -m tools.slh_seh_lab.dual_employment` (isolated ORG/deployed SEH); existing Worker live `wallet-msk`, `offer-registration`, `work-cycle` gates (see governing document). Extend these, not a parallel harness. **Exit:** actual resident managed registration and network-specific public earning verified. A synthetic job or merely opening a WebSocket is not a financial pass.

### R04 — Resident ORG requester passthrough and private employment

**Priority:** P0-09/11/14. **Depends on:** R03 or independently authorized funding, current wallet readiness. **Target:** `main_computer/slh/public_requests.py`, existing ORG MSK passthrough lab, requester integration and SEH relay where required. Fix only exposed functional gaps.

- Enroll a disposable requester; verify requester role and organization spending policy, default deny, price and daily/budget limits, request ownership and credential confidentiality. Grant a minimal explicit spending allowance. Submit through ORG-SLH (not directly to the Hub). Prove the actual organizational account debit, verified computation, delivery, exact charge and idempotent replay. Verify unauthorized requests are denied for the intended reason, not simply because the wallet has no funds.
- Use the approved SEH-connected Worker for private ORG computation. Verify acknowledged withdrawal before private reservation, correct result, one qualifying Pinky obligation, readvertisement and no leaked private payload. The mock requester remains sufficient for public employment. Retain the successful R03 Worker connection when testing same-generation dual employment.
- If remote requester passthrough over SEH is shipped, exercise its actual approved data lane. Existing direct ORG TLS requester proof does not certify this. Do not widen the SEH management allowlist; preserve authentication and role enforcement.
- Reconcile all holds and restore test-specific grants/settings, respecting concurrent operator revisions. Do not retry ambiguous submissions using a fresh request ID.

**Existing isolated control:** `python -m tools.slh_seh_lab.org_msk_passthrough` (16 assertions). **Exit:** real network ORG spending, private computation and accounting, authorized/denied boundaries proven. Keep P0-11 backend requester guard checks in addition to ORG gateway policy tests; they are distinct surfaces.

### R05 — Settlement, bridge, wallet transfers and Pinky Promise

**Priority:** P0-03/12. **Depends on:** verified network and wallet authority, actual earned/funded balance, explicit monetary authorization. **Target:** `main_computer/slh/organization_wallet.py`, `main_computer/slh/pinky_sweep.py`, existing Hub settlement/bridge and wallet tests, governing Pinky policy. No new wallet architecture.

- Reconcile actual credit earnings, claims, payout settlement, available/held/spent/earned balances. Verify restart durability and exactly-once settlement. Distinguish ledger credits, bridged credits and on-chain assets; a claim or pending batch is not a completed bridge.
- Use the reconciled [governing V2 policy](slh-pinky-promise-economy.md): 20% of the selected Worker quote, rounded up in credit wei, for qualifying fulfilled private requests. Do not reprice historical obligations or treat fixture amounts as policy. Verify one qualifying private obligation, no double assessment, sweep into the canonical network Reserve account resolved from `xlag-bridge-reserve`, authoritative atomic receipt, payer ledger debit, durable reconciliation/replay and insufficient-credit behavior. Do not equate the Reserve with the Captain or funding wallet or require recipient signing credentials. No public-earning percentage deduction invented by the test.
- Certify advertised bridge directions and wallet transfer operations with exact network/contract/recipient, amounts, fees and before/after authoritative balances. Run bounded Testnet first, then a separately approved minimal Mainnet canary if those capabilities are enabled for release. Never assume Testnet proof certifies Mainnet. No uncontrolled transfer, chain switch or spending from personal accounts.

**Exit:** actual receipts for all advertised economic effects; no irreconcilable holds or ambiguous transfers. If Mainnet paid canary is not authorized, record an explicit release restriction rather than certifying unrestricted economics.

### R06 — Executable 0.1.0 release gate and packaging

**Priority:** P0 aggregation; begin schema work early, finish after R01–R05. **Historical target:** `tools/release_diagnosis.py` and then-proposed `tools/release_acceptance.py` (now implemented; remaining validators are listed above).

- Reuse existing tests and reports. Add a gate inventory keyed by P0-01 through P0-14 and subgate IDs. Bind evidence to source/build/deployment fingerprints, network, scope, test outcome, authorized effects, cleanup and report hash. Keep `PASS_PREFLIGHT_ONLY`, isolated PASS, deployed-channel PASS and funded-live PASS distinct. Preserve historical evidence without silently rewriting it. Fail closed on missing or stale affected evidence.
- Default to read-only planning/aggregation; make mutation and monetary authorizations explicit and bounded. The aggregator must never silently enable offers, issue a transfer, redeploy, rotate signer authority, or change networks. Report the next actionable blocker and existing command, not a generic incomplete status. Store versioned redacted evidence and an explicit final GO/NO-GO decision.
- Verify clean installation/update on supported Windows, durable wallet/identity and ledger state preservation, actual release package hash and rollback. Respect existing test freshness policies; recertify only affected paths. Tag exactly the accepted candidate after operator approval.

**Historical proposed command (now implemented):**

```powershell
python -m tools.release_acceptance --version 0.1.0
```

**Exit:** all applicable P0 gates pass on the candidate; no unresolved critical defect; package verified; explicit operator release approval. The documentation patch does not authorize or execute any of these future operations.
