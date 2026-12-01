# Wallet redesign — implementation specification

Status: design approved for specification; implementation and live acceptance pending.
Baseline: `main_computer_test-20261129-111147.zip`, with the subsequent Wallet History navigation patch considered separately. The five supplied visual concepts are the design reference. This package adds documentation only; it does not replace the existing normative MCEL requirements or modify application behavior.

## Objective

Make the canonical Wallet a usable treasury interface for the user's wallets and authenticated ORG-SLH bindings across Mainnet, Testnet, Test and Dev. The user must be able to discover, inspect and transfer funds, understand authorization and connectivity, and retrieve evidence without having to administer the infrastructure. Navigation must not determine whether an otherwise authorized observation can execute. Preserve existing financial and security invariants; do not implement a second wallet application.

## Read in order

| Document | Role |
|---|---|
| [01 — Work areas and visual specification](01-work-areas.md) | Five views, controls, layout, transitions, empty/error states and textual layout descriptions |
| [02 — State, operations and authority](02-architecture.md) | Existing source contracts, proposed structured state, refresh, financial and security rules |
| [03 — Functional acceptance](03-acceptance.md) | Traceable test requirements, fixture/live gates, failure and recovery cases |
| [04 — Implementation and capability register](04-implementation.md) | File ownership, dependency order, gap register, rollout and completion criteria |

## Navigation contract

`portfolio` → `wallet-details` → `transfer` → `organization-slh` → `history`. Portfolio is the default. History is the last item, not a permanently visible panel. Each work area is independently useful on first entry. Portfolio contains current wallet inventory and selection; History owns the full Observed Records and event explorer. Selecting a record in History must not silently change the transfer source.

## Reading the mockups

The five approved visual concepts are external design references, distributed separately from the repository documentation patch. Their layouts are described in 01-work-areas.md; no image assets are required by this package. All values, dates, transaction hashes, names, healthy badges, policy claims, URLs, and asset labels in them are illustrative; they are not observations of the live system. Text such as “Grant HUB_READ_UNAVAILABLE_OR_NOT_AUTHORIZED” marked successful is a mockup error, not a desired behavior. Actual asset names come from the network registry (the source defaults to MCXLAG, not the illustrated MCX); no invented exchange/network, HSM, signer or treasury is implied. The application must never supply mock data to a live view. The written safety and accounting requirements override inconsistent illustrative details. The layout is a target for native MCEL semantic composition, not authority to add authored HTML, independent CSS themes, a new shell or a visual-only fallback.

## Definition of done

All five views render and perform their stated responsibilities; no dead controls, cross-view operational dependency, misleading unavailable balances or unverified success. Existing signed-intent safeguards and security gates remain effective. Fixture acceptance and real authenticated deployment acceptance are separately reported; unavailable dependencies are explicitly blocked, not passed. See 03 and 04 for promotion gates.
