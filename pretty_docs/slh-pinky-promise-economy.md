# SLH Pinky Promise: Idle-Compute Funding and Local Secure Model Access

**Status:** Current governing economic specification, reconciled with the December 2, 2026 source. The active policy is `local_reference_20_percent_v2`. This document defines economic behavior, not a claim of live release certification. The [historical V1 specification](slh-pinky-promise-economy-v1-historical.md) is retained solely to interpret earlier records.

## Economic objective

An organization operates its own authenticated SLH. Its enrolled Workers may sell eligible idle capacity on the public marketplace, earning credits owned by the organization. Its authorized Requesters may consume private local computation. Public earnings and private use are separate transactions.

**Pinky Promise is the organization's contribution to the Main Computer Reserve for qualifying successfully fulfilled private computation.** The organization pays from its own credits. It is not a deduction from public earnings, a payment to an officer, or a charge to the individual requester or physical Worker. The Reserve is the beneficiary; its officers' authority to administer assets does not establish that their personal wallet accounts are the beneficiary.

| Operation | Trigger | Economic consequence |
| --- | --- | --- |
| Public idle-compute sale | Actual authorized marketplace fulfillment and settlement | Organization earns credits; no Pinky assessment for the public job |
| Private computation | Distinct authorized qualifying local request successfully fulfilled | One durable obligation to the Reserve under the captured policy and price |
| Periodic sweep | Outstanding obligations, current spendable credits, authorized organization signer and valid Reserve destination | Aggregate transfer of credits into the Reserve; clear only confirmed obligations |

## Current assessment — V2

- Policy ID: `local_reference_20_percent_v2`; default enabled, with explicit administrator disable/enable and revision controls.
- Reference: the selected eligible Worker's normal marketplace quote captured for the private request, not a fixed one-credit tariff. No external price lookup or prompt/token inspection is required. Current `ManagedScheduler.private_quote()` converts the quote to integer credit wei, rounding up; it computes `(reference_credit_wei + 4) // 5` (20%, rounded up).
- A 1-credit quote produces a 0.2-credit obligation; a 0.5-credit quote produces a 0.1-credit obligation. Ten distinct successful requests at a 1-credit quote produce 2 credits of obligations. These are examples, not a flat charge or a deduction from earnings.
- Persist the request identity, result hash, selected quote, policy ID/revision and exact amount atomically with successful fulfillment. No liability for admission alone, retries, failed/refused/canceled or uncertain work, public earnings, or work outside the qualifying policy.
- Historical `fixed_per_request_v1` obligations retain their original 0.1-credit amounts. Do not reprice or rewrite existing obligations or pending sweeps.
- An administrator may disable future assessments with acknowledgement and expected revision. Existing obligations remain payable. Marketplace participation and resource policy remain independent; no automatic opt-in, implied service entitlement change, or new spending authority follows from enabling Pinky Promise.

Sources: `main_computer/slh/pinky_promise.py`, `main_computer/slh/managed_gateway.py`, `main_computer/slh/private_requests.py`. See [administrator manual](secure-local-hub-administrator-manual.md) and [current backend capabilities](slh-backend-current-capabilities.md).

## Settlement: required outcome and current implementation

The required economic outcome is an actual authorized payment from the organization into the Main Computer Reserve, accurately recorded and not repeated. The existing implementation settles on the authoritative Stable Hub credit ledger; this is not a native-currency withdrawal, a burn, or an assertion that an on-chain Reserve contract received native currency. No requirement equates the Reserve's credit account with the Captain wallet, the funding source, or any other officer's account. The Hub credit recipient is the network-specific genesis Reserve contract identity resolved through the same canonical contract registry used for native settlement. This credits the Reserve’s Hub account; it does not transfer native currency or establish an outgoing credit-redemption mechanism.

The Organization Service's `PinkySweep` attempts settlement at startup and every 300 seconds while the private Worker service is active. It reconciles available credits, batches up to 1,000 whole persisted obligations within that balance, prioritizes a pending batch, and signs a stable sweep ID, amount, scope, source and recipient with the bound organization wallet. The Hub atomically debits the organization, credits the configured Reserve account, records paired ledger entries and stores the authoritative receipt. The SLH confirms only on a matching receipt. Missing or ambiguous responses leave the batch pending for the same signed intent; configuration changes must not redirect a pending payment.

**Reserve identity:** SLH and Stable Hub resolve `xlag-bridge-reserve` from the existing network contract registry using the verified network binding or trusted Hub topology. Public Testnet and Mainnet ignore the former `MAIN_COMPUTER_RESERVE_WALLET_ADDRESS` setting. No second address, wallet, private key or Captain-recipient relationship is required. A missing or invalid contract entry blocks payment without erasing debt. A previously prepared pending batch whose recipient differs from the canonical identity remains pending for reconciliation; it is never redirected. The old environment input remains only for explicitly local Dev/smoke laboratory fixtures. The live acceptance harness verifies deployed contract code and chain identity, then probes every accepted Hub and ingress with a signed nonpayable intent before funding. Existing deployed Hubs and SLH processes must run the updated code.

The payer uses the existing protected organization signer (`resolve_organization_signer`); `SLH_PINKY_SWEEP_SIGNER_FILE` is a compatibility/legacy import input, not a mandatory manually supplied file for automatic protected provisioning. A marketplace MSK is not a payment signature. Keep keys protected; neither the Worker nor SEH receives them. The recipient does not sign an incoming payment. The Captain may separately fund a disposable acceptance organization through existing authorized funding machinery; this does not determine the payment's recipient.

**Known implementation constraint:** the current Hub transfer handler accepts positive sweep totals divisible by 0.1 credit, whereas V2 assessment uses credit-wei rounding. Other totals can be refused; retain them as outstanding rather than round, forgive or misreport them. General arbitrary-price settlement is not established by the bounded 0.5-credit acceptance fixture. This is an implementation discrepancy, not authorization to change the economic assessment in a test.

## Acceptance and invariants

For release P0-12, prove the documented operation, not a particular governance arrangement:

1. Verify the current policy and qualifying fulfillment, exact assessment, exclusion of nonqualifying events and replay without duplicate obligation. Preserve privacy, prior obligations on disable and fail-closed behavior on missing authority.
2. If Reserve settlement is enabled for release, use an explicitly authorized funded Testnet organization, verify a qualifying obligation and submit the existing signed aggregate sweep to the deployed Hub's verified Reserve account.
3. Verify the Hub's confirmed atomic receipt (network, organization, Reserve destination, amount, sweep ID), corresponding payer debit and durable local confirmation/cleared obligation. Replay the exact signed intent and confirm identical receipt and unchanged payer balance, with no second local sweep. Isolated backend tests must verify both ledger entries, the actual recipient balance increment and no duplicate credit. An independent live recipient portfolio is optional corroboration, not required and not a reason to obtain Reserve signing credentials. Distinguish receipt-based live proof from independently observed recipient balance.
4. Exercise insufficient funds, failures, uncertainty, restart/retry and privacy in the appropriate existing regression scope. Do not certify synthetic local credits as live Testnet funds, nor test-only prices as economic policy. Keep Mainnet separately authorized and preserve unresolved journals before any repeat expenditure.

Current live acceptance command: `python -m tools.slh_seh_lab.live_economy --lane reserve-sweep --authorize-testnet-reserve-sweep`. A nonpayable runtime preflight must precede funding; a real deployment refusal remains a blocker. No Captain-recipient equality, independent Reserve-wallet authorization, new wallet creation, governance vote, or on-chain payout is a Pinky Promise acceptance criterion.

Related: [release acceptance](release-acceptance-0.1.0.md), [release patch plan](release-acceptance-0.1.0-patch-plan.md), [historical shared-Hub integration](slh-pinky-shared-hub-integration.md), [SLH laboratory exit](slh-seh-laboratory-exit.md).
