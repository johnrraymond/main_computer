# R0E01 — Stable Hub Ring 0 pass management and MSK enrollment

Status: R0E01C implements the shared Ring 0 registry and MSK enrollment, with local operator registration/revocation and a Stable Hub Lab qualification campaign. Remote mainnet/testnet operator administration is implemented through the Captain-signed Hub admin endpoint described below; it takes effect on a deployed cluster only after the Hubs are redeployed with this code. Actual FoundationDB qualification and Worker application pass import remain pending. This document supplements [Hub control](hub.md), [Wallet Trust Authority](stable-hub-wallet-trust-authority.md), [Stable Hub governing laws](stable-hub-governing-laws.md) and [Byzantine Agent requirements](byzantine-agent-requirements.md).

## 1. Authority and scope

Ring 0 enrollment is a Hub administrative authorization of an authenticated Worker wallet. The existing repository-level `hub_mutate_harness.py` is the operator interface; `tools/hub_control/` remains an internal implementation boundary. Extend that harness rather than build a separate administration application. Reuse the existing authorized operator and MSK identity pathways. The shared Stable Hub database owns the network/cluster-scoped pass registry and derived membership; the harness submits administrative intentions, not independent membership truth. Do not put Worker membership in the accepted Hub deployment topology or modify FDB service membership to register a pass.

MSK authentication establishes wallet and session identity. A Ring 0 pass authorizes admission for one specific wallet; it is not a replacement for authentication. The Hub, not Worker-advertised ring metadata, establishes the effective ring. The Agent consumes the established assignment. Ring 0's 100% reference-execution trust convention applies only within qualified execution scope and is not a guarantee of semantic correctness.

## 2. Operator command contract

The mainnet examples below describe the operator contract. For mainnet/testnet, registration, revocation, and pricing are submitted to the deployed Hub cluster (the network's configured Hub public URL) as a short-lived Captain-signed intent to `POST /api/hub/v1/ring0/admin`; the Hub verifies the signer is office(0) on the network's XLagBridgeReserve contract through its own chain RPC and applies the intent to the shared registry, so the pass is set on the whole cluster, not on one Hub process or the operator's machine. The Captain signing identity comes from verified Mother private state. Intents are scoped to the cluster/network/chain the Hub identifies as, expire within five minutes, and carry a single-use nonce consumed in the registry transaction. A Hub that has not been redeployed with this code returns 404 and the harness refuses with a redeploy instruction. Local dev registration and revocation use the explicit topology option below. Run from the repository root. Replace the example wallet and file with actual operator-owned values. Registration and revocation require both existing mutation authorization flags for a live mutation; without them, the operation is a nonmutating plan. Creation is split from registration: `create-ring0-pass` takes no mutation flags, generates the local pass file only, and does not register or admit a wallet. On completion it hands off by printing the exact `register-ring0-pass` command (with both mutation flags, plus `--ring0-topology` for dev) to run next, both as human-readable stderr lines and as a `next_command` field in the JSON output.

```powershell
$wallet = '0x1111111111111111111111111111111111111111' # illustrative address only
python .\hub_mutate_harness.py create-ring0-pass --network mainnet --wallet $wallet
```

Example generated filename (the six-character suffix is illustrative):

```text
ring0-pass-0x1111111111111111111111111111111111111111-k7m4x9.json
```

The harness writes the file in the current working directory and reports the actual generated path and administrative identifiers without printing the admission credential. Creation prints the JSON result (including the full `path`) on stdout, followed on stderr by a plain `Ring 0 pass file: <full .json path>` line and the exact `register-ring0-pass` handoff command to run next, so both are easy to copy without breaking tools that parse the JSON. Keep these files in a private, access-controlled directory outside version control; on Windows the directory ACL governs access. Creation uses exclusive file creation and retries local filename collisions without overwriting.

```powershell
$pass = '.\ring0-pass-0x1111111111111111111111111111111111111111-k7m4x9.json'
python .\hub_mutate_harness.py register-ring0-pass --network mainnet $pass
python .\hub_mutate_harness.py register-ring0-pass --network mainnet $pass --execute-mutations --yes-i-know-this-mutates-hub
```

Revocation accepts a single positional reference: pass file, full canonical pass ID, or short slug. Each form addresses the same authoritative revocation operation. For example, use one of the following (not three separate revocations):

```powershell
python .\hub_mutate_harness.py revoke-ring0-pass --network mainnet $pass --execute-mutations --yes-i-know-this-mutates-hub
python .\hub_mutate_harness.py revoke-ring0-pass --network mainnet k7m4x9 --execute-mutations --yes-i-know-this-mutates-hub
# $passId is the full pass ID returned by creation or registration.
python .\hub_mutate_harness.py revoke-ring0-pass --network mainnet $passId --execute-mutations --yes-i-know-this-mutates-hub
```

Validate the positional reference before performing a mutation. Recognize the canonical ID and short-slug formats, and recognize existing files or file-like inputs (path components, path separators, or a pass-file extension). A file-like input is read as a file; an absent file is reported as missing, not silently interpreted as an ID. Ambiguous references are refused rather than guessed. For a file, use the canonical ID from its validated contents, not the name alone; verify its network and wallet binding against the registry. Reject malformed files, invalid IDs, unresolved slugs and network mismatches explicitly. Registration takes the file directly as a positional argument. No additional administrative UI is required. Creation emits `CREATED_LOCALLY_NOT_REGISTERED`. Remote plans emit `PLAN_ONLY_REMOTE_REGISTRY` with the target Hub URL and transport; local topology plans emit `PLAN_ONLY_LOCAL_REGISTRY`. Both flags on mainnet/testnet register/revoke through the Captain-signed Hub admin endpoint and emit `REGISTERED_IN_HUB` (or `revoked`) with `registry_verified: true`, the answering Hub ID, and the cluster ID. Both flags plus an explicit local dev topology enable registration/revocation against the shared FDB registry directly. No separate local membership registry substitutes for shared Hub authority.

## 3. Wallet-bound pass identity and naming

Every pass requires the authorized wallet address at creation (`--wallet` is mandatory). Validate and canonicalize it using the existing wallet identity authority. The wallet binding is immutable. No unbound or transferable pass and no first-redeemer binding is allowed.

The canonical filename is `ring0-pass-<full-wallet-id>-<short-random-slug>.json`. It includes the entire canonical wallet address, never an abbreviated address. The full wallet ID and short slug together make a recognizable administrative name; the random suffix distinguishes multiple passes for the same wallet. The short slug is also recorded in the authoritative registry and must be unique within the target cluster, including revoked records. Registration rejects collisions rather than replacing a different pass. Creation must not overwrite an existing file.

The pass record has a full canonical pass ID, short slug, immutable wallet binding, target network/cluster scope and cryptographic admission credential. The slug and filename are administrative identifiers, not authentication secrets or proof of authority. The credential and registered record must authenticate the immutable binding; editing the filename, wallet or scope cannot transfer admission. R0E01B defines a local candidate envelope (`main-computer.ring0-pass.v1`) with ring 0, canonical wallet address, configured network and chain ID, six lowercase alphanumeric slug characters, a 256-bit random credential encoded as hexadecimal, and an `r0p-` prefixed SHA-256 commitment to the entire canonical envelope excluding the pass ID. The commitment detects changes to the envelope against its original ID; it is not an issuer signature, and recalculating it cannot grant membership. The R0E01C registry stores only the public commitment in the effective cluster/network/chain namespace and checks unique slugs, immutable binding, active registration and the authenticated wallet. Local administrative writes require operator access to the shared FDB cluster, the explicit local dev topology and both mutation flags. Remote mainnet/testnet writes require both mutation flags and the Captain-signed Hub admin transport above; the pass envelope is sent to the Hub over HTTPS so it can verify the commitment, and only the public commitment is stored. Local plans verify file contents or reference syntax only; they do not establish that a pass or slug exists in a registry.

Treat pass files as sensitive enrollment material; do not copy admission credentials into logs, ordinary reports or Agent data. The operator filename deliberately includes a wallet ID. This does not authorize disclosure of the wallet address to Requesters or the Agent's participant profiles, which remain pseudonymous.

## 4. Enrollment and revocation lifecycle

| State or operation | Required effect |
|---|---|
| Create | Produce a wallet-bound local pass; no Hub registration or Ring 0 membership yet. |
| Register | Authorize the specific pass in the shared registry; no membership until authenticated redemption. |
| Redeem during MSK enrollment | Require active registration, correct network/cluster, valid credential and exact authenticated wallet match; establish persistent Ring 0 membership atomically. |
| Reconnect or rotate MSK | Recognize current active membership from shared authority; no need to present the pass again. |
| No pass and no active membership | Default an otherwise eligible wallet to Ring 3. |
| Invalid supplied pass | Refuse that enrollment explicitly; never silently admit as Ring 0 or silently ignore an invalid pass. |
| Revoke | Persist revocation and withdraw membership derived from the revoked pass across the cluster; do not require redeployment. |
| Blackballed wallet | Refuse computational participation regardless of pass validity or previous ring. |

A registered pass is single-redemption for its bound wallet. Retry after a lost acknowledgement must not create duplicate membership or resurrect a revoked pass. Revocation is idempotent and terminal for that pass. A wallet may return to ordinary Ring 3 eligibility following Ring 0 revocation if no other active Ring 0 authority or exclusion applies. Ring revocation and wallet blackballing are distinct actions; neither implies a financial confiscation. Multiple passes may be registered for one wallet, but only one pass may establish active membership at a time. A second pass cannot replace active membership; revoke the active pass first. A revoked pass and its slug remain reserved and cannot be reactivated. Repeated revocation of a former pass cannot revoke membership derived from another pass.

All Hubs in the target cluster must enforce current authoritative assignment at admission and work selection. A stale session, offer, advertised ring or cache cannot authorize new Ring 0 work after revocation. When the current membership authority cannot be established, privileged work must not be admitted. The registry and membership transitions must preserve the Hub's identity, authorization, atomicity, recovery and privacy laws. In-flight work disposition is a separate qualification requirement; do not infer cancellation or settlement behavior from pass revocation alone.

## 5. Implementation and qualification gates

| Phase | Scope |
|---|---|
| R0E01 | Harness create/register/revoke commands, authorized shared registry and pass lifecycle qualification. |
| R0E02 | MSK redemption, persistent wallet membership and authoritative effective-ring enforcement. |
| R0E03 | Existing Worker enrollment control for optional pass import and Hub-assigned ring status. |
| R0E04 | Cross-Hub enrollment, reconnection, revocation and admission consistency qualification. |
| R0E05 | Genuine Ring 0 verification from the Byzantine Agent using qualified admitted Workers. |

Acceptance must cover mandatory wallet binding and filename, unique slug and collision refusal, local creation without admission, mutation authorization, equivalent file/ID/slug revocation, malformed or missing inputs, wrong-wallet and wrong-network refusal, unregistered/revoked-pass refusal, single redemption and retry safety, no-pass Ring 3 default, persistent membership across reconnect/MSK rotation, cross-Hub revocation and stale-offer rejection, and preservation of identity/privacy boundaries. Blackball precedence is a governing requirement; production blackball discovery and retrospective repair are separate work and are not claimed implemented by this design. Verify actual shared storage and live MSK/Worker selection paths before claiming Ring 0 enrollment or live reference execution is qualified. Offline simulated Ring 0 verification does not meet that gate.


## 6. R0E01C local functional qualification

Use the existing running disposable smoke cluster, not mainnet/testnet. From the repository root, start the lab cluster in its own console using the normal FoundationDB prerequisites:

```powershell
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --serve-cluster --check-after-start
```

Then run the lifecycle campaign in a second console:

```powershell
python -u -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --verify-ring0-enrollment
```

The campaign uses fresh throwaway wallets and invokes the actual `hub_mutate_harness.py` CLI in subprocesses. It checks no-pass Ring 3, refusal of self-advertised Ring 0, unregistered/wrong-wallet denial, registration without admission, MSK redemption, cross-Hub validation, same-wallet retry, reconnection without a pass, revocation by file/slug/full ID, and Ring 3 after revocation. It attempts revocation on failure and reports the pass ID if cleanup cannot be confirmed. No live funds or existing user wallets are involved. Revoked records are retained as terminal registry history. The report excludes pass credentials and MSK identifiers.

For manual local registration and enrollment, use the actual wallet address and file paths:

```powershell
python hub_mutate_harness.py create-ring0-pass --network dev --wallet $wallet
python hub_mutate_harness.py register-ring0-pass --network dev $passFile --ring0-topology deploy/hub-topology/smoke-topology.json --execute-mutations --yes-i-know-this-mutates-hub
python -m tools.stable_hub_lab.run_lab --topology deploy/hub-topology/smoke-topology.json --smoke-worker-live-session --wallet $walletFile --ring0-pass $passFile --request-hub-id smoke-hub1 --validate-hub-id smoke-hub3 --worker-hub-id smoke-hub3 --owner-check-hub-id smoke-hub1
python hub_mutate_harness.py revoke-ring0-pass --network dev $passFile --ring0-topology deploy/hub-topology/smoke-topology.json --execute-mutations --yes-i-know-this-mutates-hub
```

`--ring0-pass` also works with `--smoke-msk`. The MSK wallet signature commits to `ring0_pass_id`; the pass envelope is sent separately in the issue request. The raw credential is not saved or returned. Subsequent MSK validation derives `assigned_ring` from current membership, never from a client's claimed ring. Existing ordinary MSK bearer-key semantics are unchanged. Privileged Ring 0 work admission rechecks membership in the same FDB transaction as accepted-session/credit-hold creation; a nontransactional store cannot authorize Ring 0 execution. Work committed before revocation is in-flight, whose disposition remains a separate policy. Unprivileged legacy market partition labels are retained for compatibility; they are not the authoritative trust assignment (Ring 3). Ring 0 is never accepted based solely on advertisement.

The `--verify-pathway-local` lane now includes the Ring 0 harness and enrollment regression tests. These cover in-memory shared registry, real local HTTP and WebSocket calls, subprocess creation and plans, and a simulated FDB transaction conflict. They do not certify an actual FDB process, live paid Ring 0 execution, concurrent revocation on real FDB, production deployment or blackball enforcement. The full local lifecycle command is the next real-storage acceptance gate. Remote operator mutation uses the Captain-signed Hub admin endpoint; there is no unauthenticated admin API or SSH fallback.

## 7. R0E01D one-command Ring 0 smoke

From the repository root, with the normal Python environment and local Docker Desktop running:

```powershell
python -u -m tools.stable_hub_ring0_smoke
```

The smoke provisions its own disposable FoundationDB container using the existing FDB smoke helper, generates a unique topology and storage namespace, starts two real local Hub processes on fresh loopback ports, waits for their identities and readiness, and runs the same operator-to-Hub lifecycle as `--verify-ring0-enrollment`. It prints individual check results and always attempts to stop its own processes and remove its own database. It never uses the regular smoke topology, existing wallets, production Hubs, or a live chain. No second console is needed. Reports are saved under `runtime/reports/stable-hub-ring0-smoke/<run-id>/report.json`. Failure and unconfirmed cleanup return nonzero; the report identifies the stage and last completed checks without storing credentials.

The existing `--verify-ring0-enrollment` remains the explicit mode for qualifying an already-running local cluster. Docker, the FoundationDB Python binding and compatible native client are prerequisites for the self-contained smoke; it does not silently substitute an in-memory database. The normal native-client helper may cache the client under `.foundationdb/native-client`. Use `--timeout 120` if the initial readiness window is too short. Scope remains enrollment and Worker advertisement, not paid Ring 0 execution or deployed Hub administration.

## R0E05B1 — Ring 0 price configuration

The canonical default is 10 credits. The operator harness stores an optional positive, exact credit-wei override in the existing shared Ring 0 registry, scoped by cluster, network and chain. No separate local policy file is authoritative. A missing policy row uses the default; an invalid stored row is an error.

`set-ring0-price --network dev --price 5 --ring0-topology <local-topology> --execute-mutations --yes-i-know-this-mutates-hub` persists the override. Without both mutation flags a set produces only a plan. `get-ring0-price --network dev --ring0-topology <local-topology>` reads the effective price without mutation flags. Both commands return `price_credits`, `price_credit_wei`, and (for actual reads and writes) `source` (`default` or `configured`). Remote mainnet/testnet price reads and writes use the same Captain-signed Hub admin transport: `get-ring0-price --network mainnet` and `set-ring0-price --network mainnet --price 5 --execute-mutations --yes-i-know-this-mutates-hub`.

The disposable Agent smoke accepts `--ring0-price 5` alongside `--run --open --ring0-worker`. It sets the override through the actual operator harness if supplied, then reads the stored price before Worker enrollment, uses that value for the lab Worker offer and requester maximum, and checks the settled charge. Without an override it reads the canonical default. The startup price is fixed for that disposable Worker session; live repricing, public price discovery and universal Hub-side pricing enforcement are not implemented in this phase. Restart the disposable session to change its price. Each run uses a fresh cluster and namespace. Historical receipts retain their original actual price. No financial coverage, collateral, withdrawal delay, refunds or bounty settlement are introduced.


## Entitlement model (worker ring selection)

Users do not apply for Ring 0 and there is no redemption ritual in the
worker flow. Entitlement is derived server-side from the registry: a wallet
with an active registered Ring 0 pass is entitled to Ring 0; every other
eligible wallet is Ring 3; a blackballed wallet has no ring access.
Registration alone establishes entitlement (passes registered before the
wallet entitlement index existed are backfilled by idempotent
re-registration). The older redeem/membership path remains for compatibility
and counts the same as a registered pass.

`POST /api/hub/v1/ring-entitlement` takes the MSK authorization, validates
it, and returns `{wallet_address, blackballed, entitled_ring,
available_rings, passes}` (`[0, 3]` when entitled, `[3]` otherwise). The
worker page populates its ring dropdown from this once the user has an MSK;
new installs default to the lowest ring they are entitled to, a saved
selection is kept unless entitlement shrinks beneath it, and Hub-side
enforcement at enrollment/request acceptance remains authoritative.
