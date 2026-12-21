# Hub control surface

**Current public API and runtime projection contract:** [Stable Hub public network API and release preflight](stable-hub-public-network-api.md). Stable Hub health is `/health`; public identity and topology use `/api/hub/v1/hub-identity` and `/api/hub/v1/topology`. Private FDB/RPC configuration is controller-attested, not published in public identity. The R02 source audit found a `kind` versus `network_kind` projection defect that must be reconciled by Hub Control; a public health response does not certify correct runtime identity or membership.

Status: architecture baseline; first-Hub `unborn -> 1` lifecycle slice implemented.

**Current deployment boundary:** Hub Control (`hub_mutate_harness.py`,
`tools/hub_control/`) alone owns Hub birth, topology, placement, and death.
Mother may deploy a chain-only testnet under an explicit profile, or an
integrated first-node stack by default. The legacy embedded Hub in the
integrated stack is not accepted Hub Control membership. Hub birth depends on
verified network-matching Chain and FDB consumer contracts and is not an
automatic consequence of Besu genesis. See [network operations](mother-network-operations.md).


## Purpose

The Hub is a consumer-facing runtime that depends on two independently operated substrate systems: the chain and FoundationDB.

```text
CHAIN ------------------\
                         > HUB
FDB --------------------/
```

Hub Control owns Hub membership and placement. It does not own either dependency.

The effective Hub runtime projection is:

```text
accepted Hub topology
+ accepted FDB consumer contract
+ accepted Chain consumer contract
= Hub runtime projection
```

A change to one source does not transfer ownership of another source. FDB changes do not authorize Hub membership mutation. Chain changes do not authorize Hub membership mutation. Hub Control never writes FDB accepted membership directly: on the first `add-hub`, the authorized operator harness can delegate missing FDB birth to the independently verified FDB harness, whose own transaction and proof rules remain authoritative. Hub admission is still blocked until FDB is accepted and verified.

## Authority model

Hub Control owns:

- which Hub identities are accepted;
- where each accepted Hub is placed;
- accepted Hub generation;
- birth, addition, removal, and terminal deletion of Hub membership;
- proving the deployed Hub matches the frozen lifecycle target;
- recording which dependency contracts were installed into a newly created Hub.

Hub Control does not own:

- FDB service membership or coordinators;
- FDB cluster-file truth or namespace authority;
- Besu validator or RPC topology;
- chain contract deployment identities;
- the canonical FDB consumer contract;
- the canonical Chain consumer contract;
- rectifying already-accepted Hubs after a dependency contract changes.

The two dependency edges have separate rectification authorities documented in `hub-fdb*.md` and `hub-chain*.md`.

## Accepted topology

Accepted Hub state is deliberately small. It records Hub membership and placement plus references to consumed dependency contracts. It must not become a second authority for dependency internals.

Conceptually:

```json
{
  "schema": "main-computer.hub-accepted.v1",
  "network": "mainnet",
  "generation": 4,
  "hubs": [
    {"hub_id": "mainneta-hub1", "host_id": "coolify-a"},
    {"hub_id": "mainnetc-hub1", "host_id": "coolify-c"}
  ],
  "fdb_contract": {"generation": 8, "sha256": "..."},
  "chain_contract": {"generation": 12, "sha256": "..."}
}
```

Copied coordinator lists, copied RPC URLs, copied deployed-contract addresses, Coolify UUIDs, and runtime file paths are evidence or runtime projection, not accepted Hub topology authority.

## Lifecycle

The lifecycle is cardinality-independent:

```text
0 -> 1     ordinary add-hub rebirth
N -> N+1   ordinary add-hub
N -> N-1   ordinary remove-hub
1 -> 0     remove-hub with explicit --allow-full-deletion acknowledgement
```

`0 -> 1` requires no special rebirth command. `add-hub` is the operator intent; the harness determines whether the transition is a rebirth.

### One-command first-Hub bootstrap

For an unborn network with a functioning Mother chain, the operator uses the same Hub command whether or not FoundationDB already exists:

```powershell
python .\hub_mutate_harness.py add-hub --network testnet --hub testnetb-hub1
python .\hub_mutate_harness.py add-hub --network testnet --hub testnetb-hub1 --execute-mutations --yes-i-know-this-mutates-hub
```

The first invocation is a nonmutating dependency plan. The authorized invocation
checks the Hub topology; only a missing/empty FDB dependency permits automatic
`create-cluster`/first `add-service` via the existing `fdb_mutate_harness.py`.
The FDB service name is derived from the Hub placement (`testnetb-fdb1` for
`testnetb-hub1`) and remains within the same network. FDB Control retains the
cluster ID, accepted state, proof, and restart authority. The Hub harness then
rechecks live Hub topology and runs its usual prepare/do/proof/finalize steps.

Unrelated Hub topology UNKNOWN/DRIFT is never auto-sealed. Automatic FDB birth
is forbidden when accepted Hub membership or Mother's active Hub membership is
nonempty. A previously accepted but unverified FDB cluster is never overwritten. If an unaccepted FDB birth's
Coolify service was manually deleted, its frozen birth transaction is safely
reused only after verified service absence; persistent database storage is not
deleted. A service-level `running` label without both running FDB containers is
not a successful deployment, and a bounded one-time forced dispatch may recover
a completely unmaterialized FDB deployment. Every Hub step remains contingent
on independently verified FDB acceptance.

`1 -> 0` is intentionally destructive and requires a separate acknowledgement in addition to ordinary mutation authorization.

## First live lifecycle slice

The first implemented mutation is deliberately vertical rather than broad:

```text
unborn
  + add-hub <hub-id>
  -> resolve placement
  -> freeze current FDB consumer contract
  -> freeze and validate current Chain consumer contract
  -> deploy one Hub
  -> prove Hub identity + FDB-backed status + exact chain projection
  -> publish accepted Hub generation 1
```

An unborn Hub layer is therefore a valid `add-hub` prestate with virtual starting generation `0`. No `create-hub` command or rebirth flag exists. The first accepted state is generation `1`.

This first slice also relaxes stable Hub topology validation to permit one concrete Hub. Multi-Hub topology remains valid; one-Hub topology is required for birth.

## Dependency rule at birth

A newly added Hub must be built from the current accepted dependency contracts. Birth therefore proves all of the following before accepted Hub authority advances:

```text
Hub deployment exists
Hub process is healthy
Hub identity/placement matches the frozen target
current FDB consumer contract is installed and usable
current Chain consumer contract is installed and usable
```

A running container alone is not proof of a valid Hub.

## Rectification boundary

Once a Hub is accepted, later dependency changes are not Hub membership changes.

```text
FDB contract changes   -> Hub-FDB rectifier
Chain contract changes -> Hub-Chain rectifier
```

The rectifiers may change dependency-facing Hub runtime projection but may not add or remove Hubs.

## Shared private infrastructure

Hub Control may read the canonical private infrastructure source needed to reach deployment targets. That source supplies physical/controller facts and credentials. It is not Hub membership authority.

The current legacy private/network material also contains Hub and dependency values mixed together. Those fields are migration evidence only once canonical Hub accepted state and consumer contracts exist.

## Current operator and reusable runtime evidence

The active hosted Hub lifecycle operator is `hub_mutate_harness.py`, backed by
`tools/hub_control/`. Hub deployment and identity mutations must pass through
that control surface and its Mother-backed infrastructure bindings.

The older `tools/coolify_hub_service.py` and Hub runtime implementations remain
useful historical/local implementation evidence, but are **not** a substitute
for the hosted Hub mutation authority:

```text
hub_mutate_harness.py
tools/hub_control/
tools/coolify_hub_service.py
main_computer/hub.py
main_computer/stable_hub.py
main_computer/stable_hub_topology.py
```

The removed `retired tools/coolify_hub_cluster.py` must not be invoked or reintroduced
as an independent deployment controller. The legacy combined Hub/FDB placement
model and manually copied dependency values are not new authority.

## Forward-only operating rule

After a partial mutation, Hub Control first establishes observed state and then continues or chooses a safe forward action. It does not promise that a distributed deployment can always be rolled back byte-for-byte.

The normal mutation protocol is:

```text
pre-inspect -> prep -> mutation gate -> do -> operation-inspect -> finalize -> final-inspect
```

Only the repository-level harness exposes operator intent. Internal stages and operation IDs are implementation details.

## Worker Ring 0 pass administration (R0E01)

The existing operator harness is the intended Ring 0 pass creation, registration and revocation surface. See [Ring 0 pass management and MSK enrollment](stable-hub-ring0-enrollment.md) for the wallet-bound filename, positional file/ID/slug reference, authorization, shared registry and enrollment contract. Mainnet/testnet registration, revocation, and pricing are submitted to the deployed cluster as Captain-signed intents to the Hub admin endpoint and applied to the shared registry; local dev uses the explicit topology path. Deployed Hubs must be redeployed with the admin endpoint before remote commands succeed. Worker ring admission is distinct from Hub deployment membership.
