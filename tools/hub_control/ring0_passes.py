"""Ring 0 pass preparation and shared-registry operations.

Mainnet/testnet registration, revocation, and pricing go to the deployed Hub
cluster through its Captain-signed admin endpoint; the Hub applies them to
the shared registry. Direct shared-storage access remains restricted to the
explicit local dev topology.

An unregistered pass is only a candidate enrollment credential. Its ID commits
 to the local envelope; it is not an issuer signature or proof of admission.
"""
from __future__ import annotations

import json
import os
import secrets
import string
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from main_computer.hub_networks import HubNetworkConfigError, load_hub_network_registry
from main_computer.multisession_key_signing import normalize_address

from main_computer.stable_hub_ring0 import (
    SCHEMA, SLUG_RE, ID_RE, CREDENTIAL_RE, WALLET_RE, FIELDS,
    Ring0PassError, pass_id as _pass_id, public_pass as _public, validate_pass,
    Ring0Registry, parse_ring0_price_wei,
)

OPERATIONS = ("create-ring0-pass", "register-ring0-pass", "revoke-ring0-pass", "set-ring0-price", "get-ring0-price")
MAX_FILE_BYTES = 16 * 1024


def _wallet(value: object) -> str:
    if not isinstance(value, str):
        raise Ring0PassError("wallet address is required")
    try:
        result = normalize_address(value)
    except ValueError:
        raise Ring0PassError("wallet address must be 0x followed by 40 hexadecimal digits") from None
    if not WALLET_RE.fullmatch(result):
        raise Ring0PassError("wallet address must be 0x followed by 40 hexadecimal digits")
    return result


def _scope(network: str) -> tuple[str, int]:
    try:
        profile = load_hub_network_registry().get(network)
    except (HubNetworkConfigError, OSError):
        raise Ring0PassError("selected network is not in a valid local Hub network registry") from None
    if not network or profile.chain_id is None:
        raise Ring0PassError("selected network requires an explicit chain identity")
    return profile.network_key, profile.chain_id


def create_pass(*, network: str, wallet: str, directory: Path) -> dict[str, Any]:
    network, chain_id = _scope(network)
    wallet = _wallet(wallet)
    for _ in range(32):
        slug = "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(6))
        record = {"schema": SCHEMA, "ring": 0, "network": network, "chain_id": chain_id,
                  "wallet_address": wallet, "slug": slug, "credential": secrets.token_hex(32)}
        record["pass_id"] = _pass_id(record)
        path = directory / f"ring0-pass-{wallet}-{slug}.json"
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        except OSError:
            raise Ring0PassError("could not create local pass file in the current directory") from None
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(record, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
        except OSError:
            try:
                path.unlink()
            except OSError:
                pass
            raise Ring0PassError("could not finish writing local pass file") from None
        return {**_public(record), "path": str(path.resolve()), "status": "CREATED_LOCALLY_NOT_REGISTERED"}
    raise Ring0PassError("could not allocate a unique local pass filename")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise Ring0PassError("duplicate fields in pass file")
        result[key] = value
    return result


def read_pass(path: Path, *, network: str) -> dict[str, Any]:
    network, chain_id = _scope(network)
    try:
        if not path.is_file():
            raise Ring0PassError("pass file not found or not a regular file")
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise Ring0PassError("pass file is too large")
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        raise Ring0PassError("could not read a valid Ring 0 pass file") from None
    return validate_pass(record, network=network, chain_id=chain_id)


def resolve_revocation(reference: str, *, network: str) -> dict[str, Any]:
    network, chain_id = _scope(network)
    path = Path(reference)
    is_id = ID_RE.fullmatch(reference) is not None
    is_slug = SLUG_RE.fullmatch(reference) is not None
    try:
        exists = path.exists()
    except (OSError, ValueError):
        raise Ring0PassError("invalid pass reference") from None
    if exists and (is_id or is_slug):
        raise Ring0PassError("ambiguous pass reference; use an explicit file path")
    if exists or any(char in reference for char in ("/", "\\", ":")) or path.suffix:
        return {**_public(read_pass(path, network=network)), "reference_kind": "file"}
    if is_id:
        return {"pass_id": reference, "network": network, "chain_id": chain_id, "reference_kind": "pass_id"}
    if is_slug:
        return {"slug": reference, "network": network, "chain_id": chain_id, "reference_kind": "slug"}
    raise Ring0PassError("expected a full pass ID, six-character slug or pass file path")


REMOTE_NETWORKS = ("mainnet", "testnet")
ADMIN_PATH = "/api/hub/v1/ring0/admin"


def _remote_hub_url(network: str) -> str:
    if network not in REMOTE_NETWORKS:
        raise Ring0PassError(
            "remote Ring 0 administration is available for mainnet/testnet; "
            "dev requires an explicit --ring0-topology local topology")
    profile = load_hub_network_registry().get(network)
    url = str(profile.hub_public_url or "").rstrip("/")
    if not url.startswith("https://"):
        raise Ring0PassError("configured Hub public URL for remote Ring 0 administration must be HTTPS")
    return url


def _http_json(method: str, url: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        url, data=data, method=method,
        # Same client identification as captain_cli; the public Hub edge
        # may challenge unidentified HTTP clients.
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "User-Agent": "main-computer-captain-cli/1.0 (+https://greatlibrary.io)",
                 "X-Main-Computer-Client": "captain-cli"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(1024 * 1024 + 1)
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read(1024 * 1024 + 1)
        status = exc.code
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise Ring0PassError(
            f"could not reach the Hub for Ring 0 administration: {type(exc).__name__}; "
            "no Hub mutation performed") from None
    if len(raw) > 1024 * 1024:
        raise Ring0PassError("Hub Ring 0 administration response is too large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise Ring0PassError(f"Hub Ring 0 administration returned HTTP {status} with a non-JSON body") from None
    if not isinstance(payload, dict):
        raise Ring0PassError(f"Hub Ring 0 administration returned HTTP {status} with an invalid body")
    return status, payload


def _captain_wallet(network: str):
    """Captain signing identity from verified Mother private state only."""
    from main_computer.captain_cli import CaptainCliError, _mother_officer_wallet
    deployment_path = Path.cwd() / "runtime" / "deployments" / network / "latest.json"
    try:
        return _mother_officer_wallet("captain", network=network,
                                      deployment_path=deployment_path)
    except CaptainCliError as exc:
        raise Ring0PassError(
            f"Captain signing identity unavailable for {network}: {exc}") from None


def _remote_admin(network: str, action: str, *, pass_id: str = "", slug: str = "",
                  wallet_address: str = "", price_credit_wei: str = "",
                  pass_record: dict[str, Any] | None = None) -> dict[str, Any]:
    """Submit one Captain-signed intent to the deployed Hub cluster.

    The Hub verifies the signer is office(0) on the reserve contract and
    applies the intent to the shared registry; registering through the entry
    Hub therefore sets the pass on the whole cluster, not on one process.
    """
    from main_computer.multisession_key_signing import sign_personal_message
    from main_computer.stable_hub_ring0_admin import SCHEMA as ADMIN_SCHEMA, canonical_intent
    network, chain_id = _scope(network)
    hub_url = _remote_hub_url(network)
    status, identity = _http_json("GET", hub_url + "/api/hub/v1/hub-identity")
    remote_network = identity.get("network") if isinstance(identity.get("network"), dict) else {}
    cluster_id = identity.get("cluster_id")
    if (status != 200 or identity.get("ok") is not True
            or identity.get("service") != "main_computer.stable_hub"
            or remote_network.get("network_key") != network
            or remote_network.get("network_kind") != network
            or str(remote_network.get("chain_id")) != str(chain_id)
            or not isinstance(cluster_id, str) or not cluster_id
            or not identity.get("hub_id")):
        raise Ring0PassError(
            f"Hub at {hub_url} does not identify as the {network} Stable Hub "
            f"(chain {chain_id}); refusing to send a Ring 0 admin intent")
    wallet = _captain_wallet(network)
    intent = {
        "schema": ADMIN_SCHEMA, "action": action, "cluster_id": cluster_id,
        "network": network, "chain_id": chain_id, "pass_id": pass_id,
        "slug": slug, "wallet_address": wallet_address,
        "price_credit_wei": price_credit_wei,
        "nonce": secrets.token_hex(16), "expires_at": int(time.time()) + 300,
    }
    body: dict[str, Any] = {
        "intent": intent,
        "signature": sign_personal_message(canonical_intent(intent), wallet.private_key),
    }
    if pass_record is not None:
        body["ring0_pass"] = pass_record
    status, payload = _http_json("POST", hub_url + ADMIN_PATH, body)
    if status == 404:
        raise Ring0PassError(
            f"the {network} Hub does not expose the Ring 0 admin endpoint yet; "
            "redeploy the Hub with this code first, then rerun this command; "
            "no Hub mutation performed")
    if status != 200 or payload.get("ok") is not True:
        error = payload.get("error")
        detail = error if isinstance(error, str) and error.replace("_", "").isalnum() else f"HTTP {status}"
        raise Ring0PassError(f"Hub rejected the Ring 0 {action} intent: {detail}")
    result = payload.get("result")
    if (not isinstance(result, dict) or result.get("action") != action
            or payload.get("cluster_id") != cluster_id
            or payload.get("network") != network
            or str(payload.get("chain_id")) != str(chain_id)):
        raise Ring0PassError("Hub Ring 0 administration response scope mismatch; verify registry state before retrying")
    return {**result, "hub_id": payload.get("hub_id"), "cluster_id": cluster_id,
            "hub_url": hub_url, "transport": "captain-signed-hub-admin",
            "registry_verified": True}


def _run_price(args: Any, execute: bool, topology_path) -> int:
    from main_computer.credit_units import credit_wei_to_decimal_text
    setting = args.operation == "set-ring0-price"
    if args.wallet is not None or args.pass_reference is not None:
        raise Ring0PassError("Ring 0 price commands do not accept wallet or pass reference")
    if setting:
        wei = parse_ring0_price_wei(args.price)
    elif args.price is not None or execute:
        raise Ring0PassError("get-ring0-price is read-only; no --price or mutation flags")
    network, chain = _scope(args.network)
    result = {"operation": args.operation, "network": network, "chain_id": chain}
    topology = local_ring0_topology(topology_path, network=args.network) if topology_path else None
    if topology:
        result["cluster_id"] = topology.cluster_id
    if setting and not execute:
        result.update(status="PLAN_ONLY", registry_verified=False, price_credit_wei=str(wei),
                      price_credits=credit_wei_to_decimal_text(wei))
        if topology is None and network in REMOTE_NETWORKS:
            result.update(transport="captain-signed-hub-admin", hub_url=_remote_hub_url(network))
    elif topology is None:
        row = _remote_admin(network, "set-price" if setting else "get-price",
                            price_credit_wei=str(wei) if setting else "")
        result.update(row, status="configured" if setting else "read")
    else:
        from main_computer.stable_hub_msk import stable_multisession_store_from_topology
        try:
            registry = Ring0Registry(topology, stable_multisession_store_from_topology(topology))
            row = registry.set_price(args.price) if setting else registry.get_price()
        except Ring0PassError:
            raise
        except Exception as exc:
            raise Ring0PassError(f"local shared pricing operation failed: {type(exc).__name__}") from None
        result.update(row, status="configured" if setting else "read", registry_verified=True)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def run(args: Any) -> int:
    if args.hub or args.allow_full_deletion or not args.force_git or args.require_hub_route:
        raise Ring0PassError("Hub lifecycle options do not apply to Ring 0 pass commands")
    execute = args.execute_mutations
    confirmed = args.yes_i_know_this_mutates_hub
    if execute != confirmed:
        raise Ring0PassError("requires both mutation authorization flags or neither")
    topology_path = getattr(args, "ring0_topology", None)
    if args.operation in {"set-ring0-price", "get-ring0-price"}:
        return _run_price(args, execute, topology_path)
    if getattr(args, "price", None) is not None:
        raise Ring0PassError("--price applies only to set-ring0-price")
    if args.operation == "create-ring0-pass":
        # Split work: creation only builds and saves the local pass file.
        # It is not a Hub mutation and takes no mutation flags. Setting the
        # pass on the Hub is the separate register-ring0-pass step, handed
        # off below with the exact command to run next.
        if args.pass_reference is not None or not args.wallet or execute or topology_path:
            raise Ring0PassError(
                "creation requires --wallet and no positional reference, "
                "mutation flags, or --ring0-topology; register the created "
                "file with register-ring0-pass and both mutation flags")
        network, _chain_id = _scope(args.network)
        result = create_pass(network=args.network, wallet=args.wallet, directory=Path.cwd())
        topology_arg = (" --ring0-topology deploy/hub-topology/smoke-topology.json"
                        if network not in REMOTE_NETWORKS else "")
        result["next_command"] = (
            "python .\\hub_mutate_harness.py register-ring0-pass "
            f"--network {network} \"{result['path']}\"{topology_arg} "
            "--execute-mutations --yes-i-know-this-mutates-hub")
    else:
        if args.wallet is not None or not args.pass_reference:
            raise Ring0PassError("registration/revocation requires one positional reference and no --wallet")
        record = None
        if args.operation == "register-ring0-pass":
            record = read_pass(Path(args.pass_reference), network=args.network)
            result = {**_public(record), "reference_kind": "file"}
        else:
            result = resolve_revocation(args.pass_reference, network=args.network)
        topology = None
        if topology_path:
            topology = local_ring0_topology(topology_path, network=args.network)
            result["cluster_id"] = topology.cluster_id
        network, _chain_id = _scope(args.network)
        if execute and topology is None:
            if record is not None:
                row = _remote_admin(network, "register", pass_id=record["pass_id"],
                                    slug=record["slug"],
                                    wallet_address=record["wallet_address"],
                                    pass_record=record)
                row["status"] = ("REGISTERED_IN_HUB" if row.get("status") == "registered"
                                 else row.get("status"))
            else:
                row = _remote_admin(network, "revoke",
                                    pass_id=result.get("pass_id", ""),
                                    slug=result.get("slug", ""),
                                    wallet_address=result.get("wallet_address", ""))
            result.update(row)
        elif execute:
            from main_computer.stable_hub_msk import stable_multisession_store_from_topology
            try:
                registry = Ring0Registry(topology, stable_multisession_store_from_topology(topology))
                row = registry.register(record) if record is not None else registry.revoke(result)
            except Ring0PassError:
                raise
            except Exception as exc:
                raise Ring0PassError(f"local shared registry operation failed: {type(exc).__name__}") from None
            result.update(row, registry_verified=True)
        elif topology is not None:
            result.update(status="PLAN_ONLY_LOCAL_REGISTRY", registry_verified=False)
        elif network in REMOTE_NETWORKS:
            result.update(status="PLAN_ONLY_REMOTE_REGISTRY", registry_verified=False,
                          transport="captain-signed-hub-admin",
                          hub_url=_remote_hub_url(network))
        else:
            result.update(status="PLAN_ONLY_LOCAL_REGISTRY", registry_verified=False)
    print(json.dumps({"operation": args.operation, **result}, indent=2, sort_keys=True))
    if args.operation == "create-ring0-pass":
        # Human-readable copy of the full pass file path. Stderr keeps stdout
        # as pure JSON for the lab tools that parse it.
        print(f"Ring 0 pass file: {result['path']}", file=sys.stderr)
        print("This pass is not registered on the Hub yet. "
              f"To set it on the {result['network']} Hub, run:", file=sys.stderr)
        print(f"  {result['next_command']}", file=sys.stderr)
    return 0


def local_ring0_topology(path, *, network):
    """Administrative direct FDB access is restricted to the explicit local lab.

    Never use this path for mainnet/testnet or remote topology deployment.
    The process must already have authorized access to the local FDB cluster.
    """
    from urllib.parse import urlparse
    from main_computer.stable_hub_topology import load_stable_hub_topology
    try:
        topology = load_stable_hub_topology(path)
    except (OSError, ValueError) as exc:
        raise Ring0PassError("invalid local Ring 0 topology") from None
    scope, chain_id = _scope(network)
    if (scope != "dev" or topology.network.get("network_key") != scope
            or str(topology.network.get("chain_id")) != str(chain_id)
            or topology.network.get("network_kind") not in {"dev", "smoke"}
            or topology.storage.get("backend") != "foundationdb"
            or not topology.hubs
            or any(urlparse(url).hostname not in {"127.0.0.1", "localhost", "::1"}
                   for hub in topology.hubs for url in (hub.hub_url, hub.public_url))):
        raise Ring0PassError("Ring 0 direct registry operations require a local dev FoundationDB topology")
    return topology
