"""Local operator-to-Hub pass lifecycle qualification, never a remote mutation."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from main_computer.stable_hub_topology import StableHubTopologyError
from tools.hub_control.ring0_passes import local_ring0_topology, Ring0PassError
from tools.stable_hub_lab import run_lab as lab


def verify_ring0_enrollment(*, topology_path, timeout, progress=None):
    root = Path(__file__).resolve().parents[2]
    topology_path = Path(topology_path).resolve()
    try:
        topology = local_ring0_topology(topology_path, network="dev")
    except Ring0PassError as exc:
        raise StableHubTopologyError(str(exc)) from None
    if len(topology.hubs) < 2:
        raise StableHubTopologyError("Ring 0 qualification requires two local Hubs")
    issue_hub, validate_hub = topology.hubs[0].hub_id, topology.hubs[-1].hub_id
    flags = ["--execute-mutations", "--yes-i-know-this-mutates-hub"]
    checks = {}
    def require(name, condition):
        checks[name] = bool(condition)
        if progress is not None:
            progress(name, checks[name])
        if not condition:
            raise StableHubTopologyError(f"Ring 0 qualification failed: {name}")
    def harness(operation, *args, cwd=root, mutate=False):
        command = [sys.executable, str(root / "hub_mutate_harness.py"), operation, "--network", "dev", *map(str, args)]
        if mutate:
            command += ["--ring0-topology", str(topology_path), *flags]
        completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=max(30, timeout))
        if completed.returncode:
            raise StableHubTopologyError(f"Ring 0 harness {operation} failed (exit {completed.returncode}); no credential output retained")
        return json.loads(completed.stdout)
    with tempfile.TemporaryDirectory(prefix="ring0-enrollment-") as directory:
        folder = Path(directory)
        wallet_path, other_path = folder / "wallet.json", folder / "other.json"
        _, wallet, _, _ = lab._load_or_create_wallet_private_key(wallet_path)
        _, other, _, _ = lab._load_or_create_wallet_private_key(other_path)
        created = harness("create-ring0-pass", "--wallet", wallet, cwd=folder)
        pass_file = Path(created["path"])
        require("local_pass_filename", pass_file.name == f"ring0-pass-{wallet}-{created['slug']}.json")
        def msk(path=wallet_path, pass_path=None, expected=None):
            return lab.build_stable_msk_smoke_result(topology_path=topology_path, wallet_path=path,
                request_hub_id=issue_hub, validate_hub_id=validate_hub,
                ring0_pass_path=pass_path, expected_ring=expected, timeout=timeout)
        def worker(expected):
            return lab.build_worker_live_session_smoke_result(topology_path=topology_path, wallet_path=wallet_path,
                request_hub_id=issue_hub, validate_hub_id=validate_hub,
                worker_hub_id=validate_hub, owner_check_hub_id=issue_hub,
                expected_ring=expected, timeout=timeout)
        def denied(name, wallet_file, reason):
            # A network failure is not a successful denial; require the exact
            # explicit server error after the wallet signed the requested pass.
            try:
                msk(wallet_file, pass_file)
            except StableHubTopologyError as exc:
                require(name, "HTTP 400" in str(exc) and reason in str(exc))
            else:
                require(name, False)
        require("no_pass_defaults_ring3", msk(expected=3)["ok"])
        require("unauthorized_ring0_advertisement_stripped", worker(3)["ok"])
        denied("unregistered_pass_refused", wallet_path, "not registered and active")
        registered = False
        try:
            # Always attempt cleanup after a registration attempt, including a
            # lost acknowledgement; a never-registered pass cannot be revoked.
            registered = True
            result = harness("register-ring0-pass", pass_file, mutate=True)
            require("registered_in_shared_registry", result.get("registry_verified") and result.get("status") == "registered")
            require("registration_alone_not_membership", msk(expected=3)["ok"])
            denied("wrong_wallet_refused", other_path, "does not belong to authenticated wallet")
            require("redeemed_cross_hub_ring0", msk(pass_path=pass_file, expected=0)["ok"])
            require("same_wallet_retry_idempotent", msk(pass_path=pass_file, expected=0)["ok"])
            require("reconnection_without_pass", worker(0)["ok"])
            before = msk(expected=0)
            revoked = harness("revoke-ring0-pass", pass_file, mutate=True)
            require("revoke_by_file", revoked.get("status") == "revoked")
            require("revoke_by_slug", harness("revoke-ring0-pass", created["slug"], mutate=True).get("status") == "revoked")
            require("revoke_by_id", harness("revoke-ring0-pass", created["pass_id"], mutate=True).get("status") == "revoked")
            for hub in (topology.hubs[0], topology.hubs[-1]):
                validation = lab._post_json_url(f"{hub.hub_url.rstrip('/')}/api/hub/v1/credits/multisession-keys/validate",
                    {"multisession_authorization": {"kind": "multisession_key", "multisession_key_id": before["multisession_key_id"]}}, timeout=timeout)
                require(f"existing_msk_revocation_visible_{hub.hub_id}", validation.get("valid") is True and validation.get("assigned_ring") == 3)
            denied("revoked_pass_refused", wallet_path, "not registered and active")
            require("worker_reconnects_ring3_after_revocation", worker(3)["ok"])
            registered = False
        finally:
            if registered:
                try:
                    harness("revoke-ring0-pass", pass_file, mutate=True)
                except StableHubTopologyError as exc:
                    # Public identifier only, so operator can explicitly clean up.
                    print(f"Ring 0 lab cleanup unconfirmed; revoke pass ID {created['pass_id']}", file=sys.stderr)
                    raise
    return {"ok": all(checks.values()), "mode": "verify-ring0-enrollment", "cluster_id": topology.cluster_id,
            "checks": checks, "scope": "local running Hubs; shared FDB; enrollment and Worker advertisement only",
            "not_qualified": ["remote administrative transport", "live Ring 0 work execution and concurrent revocation fencing", "blackball enforcement"]}
