"""Ring 0 pass preparation and explicit local shared-registry operations.

An unregistered pass is only a candidate enrollment credential. Its ID commits
 to the local envelope; it is not an issuer signature or proof of admission.
"""
from __future__ import annotations

import json
import os
import secrets
import string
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
    else:
        if topology is None:
            raise Ring0PassError("remote pricing transport not implemented; explicit --ring0-topology required for local qualification; no Hub mutation performed")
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
        if args.pass_reference is not None or not args.wallet or execute or topology_path:
            raise Ring0PassError("creation requires --wallet and no positional reference or mutation flags")
        result = create_pass(network=args.network, wallet=args.wallet, directory=Path.cwd())
    else:
        if args.wallet is not None or not args.pass_reference:
            raise Ring0PassError("registration/revocation requires one positional reference and no --wallet")
        record = None
        if args.operation == "register-ring0-pass":
            record = read_pass(Path(args.pass_reference), network=args.network)
            result = {**_public(record), "reference_kind": "file"}
        else:
            result = resolve_revocation(args.pass_reference, network=args.network)
        if topology_path:
            topology = local_ring0_topology(topology_path, network=args.network)
            result["cluster_id"] = topology.cluster_id
        if execute:
            if not topology_path:
                raise Ring0PassError("remote pass registry transport not implemented; explicit --ring0-topology required for local qualification; no Hub mutation performed")
            from main_computer.stable_hub_msk import stable_multisession_store_from_topology
            try:
                registry = Ring0Registry(topology, stable_multisession_store_from_topology(topology))
                row = registry.register(record) if record is not None else registry.revoke(result)
            except Ring0PassError:
                raise
            except Exception as exc:
                raise Ring0PassError(f"local shared registry operation failed: {type(exc).__name__}") from None
            result.update(row, registry_verified=True)
        else:
            result.update(status="PLAN_ONLY_REGISTRY_NOT_IMPLEMENTED" if not topology_path else "PLAN_ONLY_LOCAL_REGISTRY", registry_verified=False)
    print(json.dumps({"operation": args.operation, **result}, indent=2, sort_keys=True))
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
