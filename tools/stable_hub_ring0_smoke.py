"""One-command, disposable local Ring 0 pass lifecycle qualification.

Uses the existing FDB smoke provisioner, real Hub processes and the existing
operator-to-Hub lifecycle. Never connects to an operator's running Hub cluster.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

from main_computer.stable_hub_topology import StableHubTopologyError, load_stable_hub_topology
from scripts import smoke_foundationdb_credit_ledger_primitives as fdb
from tools.stable_hub_lab import run_lab as lab
from tools.stable_hub_lab.ring0_enrollment import verify_ring0_enrollment

ROOT = Path(__file__).resolve().parents[1]
REPORT_ROOT = ROOT / "runtime/reports/stable-hub-ring0-smoke"


def _local_docker(options):
    command = fdb.docker_command(options, "version")[:-1]
    # The shared provisioner accepts arbitrary container wrappers. This test
    # deliberately admits only the local Docker CLI, not remote contexts.
    if len(command) != 1 or Path(command[0]).stem.lower() != "docker":
        raise StableHubTopologyError("Ring 0 smoke requires the local Docker CLI, not a container wrapper")
    if not shutil.which(command[0]):
        raise StableHubTopologyError("Docker CLI unavailable; install or start Docker Desktop")
    endpoint = subprocess.run([*command, "context", "inspect", "--format", '{{(index .Endpoints "docker").Host}}'],
                              capture_output=True, text=True, timeout=15, check=True).stdout.strip()
    if not all(value.startswith(("unix://", "npipe://")) for value in (endpoint, os.environ.get("DOCKER_HOST") or endpoint)):
        raise StableHubTopologyError("Remote Docker contexts are not permitted for Ring 0 smoke")
    subprocess.run([*command, "info", "--format", "{{.ServerVersion}}"], capture_output=True,
                   text=True, timeout=20, check=True)


def _ports(count):
    # Reserve simultaneously to prevent duplicates within one run. The sockets
    # are released before the real listeners bind; a bind race fails readiness.
    with ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(count)]
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]


def _write_topology(directory, run_id, cluster_file, hub_ports, rpc_port):
    # Do not inherit deployment endpoints, credentials or namespaces from an
    # operator's topology file. This campaign needs no chain RPC transaction.
    scope = "ring0-smoke-" + run_id
    urls = [f"http://127.0.0.1:{port}" for port in hub_ports]
    topology = {
        "kind": "main_computer.stable_hub_topology.v1", "cluster_id": scope,
        "network": {"network_key": "dev", "network_display_name": "Disposable Ring 0 Smoke",
                    "network_kind": "smoke", "chain_id": "42424242",
                    "chain_rpc_url": f"http://127.0.0.1:{rpc_port}"},
        "storage": {"backend": "foundationdb", "cluster_file": str(cluster_file),
                    "namespace": scope, "api_version": 740},
        "entry_urls": urls,
        "hubs": [{"hub_id": f"ring0-hub{i+1}", "hub_url": url, "public_url": url,
                  "roles": ["entry", "execution"]} for i, url in enumerate(urls)],
    }
    path = directory / "topology.json"
    path.write_text(json.dumps(topology, indent=2), encoding="utf-8")
    return path


def _child_env():
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("MAIN_COMPUTER_HUB_CONTROL_") or key in {
            "MCT", "MAIN_COMPUTER_STABLE_TEMPORAL_ADDRESS", "MAIN_COMPUTER_HUB_RUNTIME_ATTESTATION_KEY"
        }:
            env.pop(key)
    env["PYTHONUNBUFFERED"] = "1"
    return env


def _stop_hubs(children):
    try:
        lab._terminate_children(children)
    finally:
        # Reap killed children too, and do not report success unless all exited.
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)
    return all(child.poll() is not None for child in children)


def _stage(message):
    print("RING0_SMOKE " + message, flush=True)


def run(*, timeout=60.0, report_root=REPORT_ROOT, interactive_session=None):
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be positive and finite")
    run_id = secrets.token_hex(12)
    name = "ring0-smoke-" + run_id
    report = {"schema": "main-computer.stable-hub-ring0-smoke.v1", "run_id": run_id,
              "ok": False, "scope": "disposable local real FDB and Hub processes",
              "stage": "preflight", "checks": {}, "cleanup": {}}
    children = []
    fdb_attempted = False
    options = None
    with tempfile.TemporaryDirectory(prefix="ring0-smoke-") as temporary:
        directory = Path(temporary)
        try:
            ports = _ports(4)
            options = fdb.parse_args(["--fdb-container-name", name, "--fdb-port", str(ports[0]),
                                      "--cluster-file", str(directory / "isolated.cluster"),
                                      "--docker-start-timeout", str(timeout)])
            _stage("checking local Docker and FoundationDB prerequisites")
            _local_docker(options)
            # Fail before provisioning when the Python client is absent.
            import importlib.util
            if importlib.util.find_spec("fdb") is None:
                raise StableHubTopologyError("FoundationDB Python client missing from this environment")
            fdb.ensure_native_client_from_nuget(options)
            if fdb.container_exists(options, name):
                raise StableHubTopologyError("Disposable container name collision; refusing to replace it")
            report["stage"] = "foundationdb"
            _stage("starting disposable FoundationDB")
            fdb_attempted = True
            runtime = fdb.start_foundationdb_container(options)
            if Path(runtime.cluster_file).read_text(encoding="utf-8").strip() != f"docker:docker@127.0.0.1:{ports[0]}":
                raise StableHubTopologyError("Unexpected disposable FDB endpoint")
            path = _write_topology(directory, run_id, Path(runtime.cluster_file), ports[1:3], ports[3])
            topology = load_stable_hub_topology(path)
            report["stage"] = "hub-readiness"
            _stage("starting two local Hubs")
            with ExitStack() as logs:
                for hub in topology.hubs:
                    stream = logs.enter_context((directory / (hub.hub_id + ".log")).open("wb"))
                    children.append(subprocess.Popen(lab._child_command(path, hub.hub_id), cwd=ROOT,
                                                     env=_child_env(), stdout=stream, stderr=subprocess.STDOUT))
                readiness = lab.check_cluster(topology_path=path, timeout=timeout)
                # Never proceed based only on a responding TCP port. Require
                # the concrete Hub identities in our unique cluster and living children.
                # Public identity intentionally does not disclose the storage namespace.
                if (not readiness["ok"] or len(readiness["checks"]) != len(topology.hubs)
                        or any(child.poll() is not None for child in children)):
                    report["hub_readiness"] = [{"hub_id": c.get("hub_id"), "ok": bool(c.get("ok"))}
                                                for c in readiness["checks"]]
                    report["hub_exit_codes"] = [child.poll() for child in children]
                    raise StableHubTopologyError("Disposable Hub readiness failed; check FDB client and Hub startup")
                report["stage"] = "enrollment"
                _stage("running pass lifecycle")
                def progress(check, ok):
                    report["checks"][check] = bool(ok)
                    _stage(f"{check}: {'PASS' if ok else 'FAIL'}")
                if interactive_session is None:
                    result = verify_ring0_enrollment(topology_path=path, timeout=timeout, progress=progress)
                    report["checks"] = result["checks"]
                    report["not_qualified"] = result["not_qualified"]
                else:
                    # Keep this disposable environment alive for the Agent's session.
                    report["stage"] = "interactive-verifier"
                    result = interactive_session(path, directory, timeout, progress)
                    report["not_qualified"] = ["production Hub and model execution attestation"]
                report["ok"] = result["ok"] is True and bool(report["checks"]) and all(report["checks"].values())
                report["stage"] = "complete" if report["ok"] else report["stage"]
        except KeyboardInterrupt:
            report["error"] = "Interrupted by operator"
        except Exception as exc:
            report["error_class"] = type(exc).__name__
            # Enrollment exceptions can include raw API responses. Never retain
            # them: progress names identify the failed check without credentials.
            if isinstance(exc, StableHubTopologyError) and report["stage"] not in {"enrollment", "interactive-verifier"}:
                report["error"] = str(exc)
            elif report["stage"] == "preflight":
                report["error"] = "Local Docker/FDB prerequisite check failed; ensure Docker is running and the FDB client is installed"
            elif report["stage"] == "foundationdb":
                report["error"] = "Disposable FoundationDB failed to start/configure"
            else:
                report["error"] = "Hub or enrollment operation failed; see stage and completed checks"
        finally:
            _stage("cleaning up disposable resources")
            try:
                report["cleanup"]["hubs"] = _stop_hubs(children)
            except Exception:
                report["cleanup"]["hubs"] = False
            try:
                if fdb_attempted:
                    fdb.stop_foundationdb_container(options, name)
                    # Inspect failure alone does not prove absence (daemon down).
                    listing = subprocess.run(fdb.docker_command(options, "ps", "-a", "--format", "{{.Names}}"),
                                             capture_output=True, text=True, timeout=20, check=True)
                    report["cleanup"]["foundationdb"] = name not in listing.stdout.splitlines()
                else:
                    report["cleanup"]["foundationdb"] = True
            except Exception:
                report["cleanup"]["foundationdb"] = False
            report["ok"] = report["ok"] and all(report["cleanup"].values())
            if not report["cleanup"]["foundationdb"]:
                report["cleanup_container_name"] = name
    report_path = Path(report_root) / run_id / "report.json"
    report_path.parent.mkdir(parents=True, exist_ok=False)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _stage(f"{'PASS' if report['ok'] else 'FAIL'} report={report_path}")
    if report.get("error"):
        _stage(f"{report['stage']}: {report['error']}")
    if not all(report["cleanup"].values()):
        _stage("cleanup incomplete; inspect report before rerunning")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-stage readiness/request timeout in seconds")
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")
    return 0 if run(timeout=args.timeout)["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
