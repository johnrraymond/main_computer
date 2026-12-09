from __future__ import annotations

from pathlib import Path
import json
import ipaddress
import platform
import re
import socket
from urllib.request import Request, urlopen
from urllib.parse import parse_qs, urlsplit

from main_computer.viewport_state import *  # noqa: F401,F403
from main_computer.ai_control import ai_control_calls_snapshot, ai_control_handle_profile_action, ai_control_profile_catalog, ai_control_prompt_catalog, ai_control_save_prompt_override
from main_computer.dev_faucet import DevFaucetError, xlag_dev_faucet, xlag_dev_faucet_status
from main_computer.executor_service import load_executor_service_state
from main_computer.hub_networks import HubNetworkConfigError, load_hub_network_registry
from main_computer.network_safety import (
    ANVIL_DEFAULT_OFFICES,
    authority_status as network_authority_status,
    manifest_contract_address_map,
    manifest_contract_entries,
    manifest_office_entries,
)
from main_computer.service_control import control_status, enqueue_supervisor_action
from main_computer.service_supervisor import load_service_supervisor_state
from main_computer.slh.local_authenticator_api import LocalAuthenticatorAPI


HARD_HALT_PATH = "/system/hard-halt"
HARD_HALT_MESSAGE = "Viewport server hard halt requested. Restart the server to load patched code."
SYSTEM_SHUTDOWN_PATH = "/system/shutdown"
SYSTEM_SHUTDOWN_MESSAGE = "Main Computer system shutdown requested. Supervised services will stop instead of restarting."


def _hard_halt_client_is_local(self) -> bool:
    host = self.client_address[0] if self.client_address else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() in {"localhost"}


def _send_hard_halt_method_not_allowed(self) -> None:
    payload = json.dumps(
        {
            "ok": False,
            "error": "Hard halt requires POST.",
            "allowed_methods": ["POST"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
    try:
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Allow", "POST")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError) as exc:
        self.server.signal("client-disconnected", path=self.path, error=exc)


def _send_system_shutdown_method_not_allowed(self) -> None:
    payload = json.dumps(
        {
            "ok": False,
            "error": "System shutdown requires POST.",
            "allowed_methods": ["POST"],
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
    try:
        self.send_response(HTTPStatus.METHOD_NOT_ALLOWED)
        self.send_header("Allow", "POST")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError) as exc:
        self.server.signal("client-disconnected", path=self.path, error=exc)


def _supervisor_state_looks_active(state: dict[str, Any]) -> bool:
    if not isinstance(state, dict):
        return False
    if state.get("state") in {"missing", "corrupt", "invalid", "unreadable"}:
        return False
    service = state.get("service") if isinstance(state.get("service"), dict) else {}
    try:
        pid = int(service.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    return pid > 0 and str(state.get("state") or "").lower() in {
        "starting",
        "supervising",
        "degraded",
        "restarting",
        "stopping",
    }


def _handle_hard_halt_post(self) -> None:
    if not _hard_halt_client_is_local(self):
        self.server.signal(
            "api-hard-halt-rejected",
            reason="non-local-client",
            client=self.client_address[0] if self.client_address else "",
        )
        self._send_json(
            {
                "ok": False,
                "error": "Hard halt is only available to local viewport clients.",
            },
            HTTPStatus.FORBIDDEN,
        )
        return

    self.server.signal("api-hard-halt-requested")
    self._send_json(
        {
            "ok": True,
            "message": HARD_HALT_MESSAGE,
        }
    )
    try:
        self.wfile.flush()
    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError) as exc:
        self.server.signal("client-disconnected", path=self.path, error=exc)
    self.server.request_hard_halt(source="system-hard-halt-endpoint")


def _handle_system_shutdown_post(self) -> None:
    if not _hard_halt_client_is_local(self):
        self.server.signal(
            "api-system-shutdown-rejected",
            reason="non-local-client",
            client=self.client_address[0] if self.client_address else "",
        )
        self._send_json(
            {
                "ok": False,
                "error": "System shutdown is only available to local viewport clients.",
            },
            HTTPStatus.FORBIDDEN,
        )
        return

    root = self.server.debug_root
    queued = enqueue_supervisor_action(
        root,
        action="shutdown",
        target="system",
        source="viewport-system-shutdown",
        parameters={"path": SYSTEM_SHUTDOWN_PATH},
    )
    supervisor = load_service_supervisor_state(root)
    fallback_to_viewport_halt = not _supervisor_state_looks_active(supervisor)
    self.server.signal(
        "api-system-shutdown-queued",
        request=queued.get("request", {}).get("id"),
        fallback_to_viewport_halt=fallback_to_viewport_halt,
    )
    self._send_json(
        {
            "ok": True,
            "message": SYSTEM_SHUTDOWN_MESSAGE,
            "queued": queued,
            "supervisor": supervisor,
            "control": control_status(root),
            "fallback_to_viewport_halt": fallback_to_viewport_halt,
        }
    )
    try:
        self.wfile.flush()
    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError) as exc:
        self.server.signal("client-disconnected", path=self.path, error=exc)
    if fallback_to_viewport_halt:
        self.server.request_hard_halt(source="system-shutdown-endpoint-unsupervised")


def _handle_supervisor_status_get(self) -> None:
    root = self.server.debug_root
    self._send_json(
        {
            "ok": True,
            "supervisor": load_service_supervisor_state(root),
            "control": control_status(root),
        }
    )


def _handle_supervisor_action_post(self) -> None:
    if not _hard_halt_client_is_local(self):
        self.server.signal(
            "api-supervisor-action-rejected",
            reason="non-local-client",
            client=self.client_address[0] if self.client_address else "",
        )
        self._send_json(
            {
                "ok": False,
                "error": "Supervisor control is only available to local viewport clients.",
            },
            HTTPStatus.FORBIDDEN,
        )
        return

    try:
        payload = self._read_json()
    except (json.JSONDecodeError, ValueError) as exc:
        self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
        return

    action = str(payload.get("action") or "restart").strip().lower()
    target = str(payload.get("target") or payload.get("service") or "").strip().lower()
    if not target:
        self._send_json({"ok": False, "error": "target is required."}, HTTPStatus.BAD_REQUEST)
        return

    parameters = payload.get("parameters")
    if parameters is not None and not isinstance(parameters, dict):
        self._send_json({"ok": False, "error": "parameters must be an object."}, HTTPStatus.BAD_REQUEST)
        return

    queued = enqueue_supervisor_action(
        self.server.debug_root,
        action=action,
        target=target,
        source="viewport-api",
        parameters=parameters or {},
    )
    self.server.signal("api-supervisor-action-queued", action=action, target=target, request=queued.get("request", {}).get("id"))
    self._send_json(
        {
            "ok": True,
            "queued": queued,
            "supervisor": load_service_supervisor_state(self.server.debug_root),
            "control": control_status(self.server.debug_root),
        }
    )


def _runtime_bridge_status(runtime_root: Path) -> dict[str, object]:
    """Describe the same-machine production/engineering bridge for the graphical viewport."""

    current_root = runtime_root.resolve()
    workspace_root = current_root.parent

    def role_for(path: Path) -> str:
        name = path.name.lower()
        if name in {"main_computer_test", "main-computer-test"} or name.endswith("_test"):
            return "engineering-dev"
        if "production" in name:
            return "production"
        if name == "main_computer":
            return "source-planning"
        return "unknown"

    def preferred_child(names: tuple[str, ...]) -> Path:
        for name in names:
            candidate = workspace_root / name
            if candidate.exists():
                return candidate.resolve()
        return (workspace_root / names[0]).resolve()

    engineering_root = preferred_child(("main_computer_test",))
    production_root = preferred_child(("main_copmputer_production", "main_computer_production"))
    source_root = preferred_child(("main_computer",))

    current_role = role_for(current_root)
    local_port = 8765
    production_port = 8766

    return {
        "current_role": current_role,
        "current_root": str(current_root),
        "workspace_root": str(workspace_root),
        "source_root": str(source_root),
        "source_exists": source_root.exists(),
        "engineering_root": str(engineering_root),
        "engineering_exists": engineering_root.exists(),
        "production_root": str(production_root),
        "production_exists": production_root.exists(),
        "control_model": (
            "one graphical bridge, shared control code, explicit production and engineering roots"
        ),
        "coexistence_rule": (
            "run dev and production from their own roots with separate localhost ports"
        ),
        "commands": {
            "dev": f"cd {engineering_root}; .\\dev-control.ps1 start -Mode local -LocalPort {local_port}",
            "production": f"cd {production_root}; .\\dev-control.ps1 start -Mode local -LocalPort {production_port}",
            "current": f"cd {current_root}; .\\dev-control.ps1 status",
        },
        "ports": {
            "dev": local_port,
            "production": production_port,
        },
    }


def _control_panel_bytes(value: int | float | None) -> str:
    if value is None:
        return "unknown"
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return "unknown"
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if abs(amount) < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(amount)} {unit}"
            return f"{amount:.1f} {unit}"
        amount /= 1024.0
    return f"{amount:.1f} TB"


def _control_panel_connect(host: str, port: int, *, timeout_s: float = 0.25) -> dict[str, object]:
    started = time.perf_counter()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout_s):
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            return {"ok": True, "host": host, "port": int(port), "elapsed_ms": elapsed_ms, "error": ""}
    except OSError as exc:
        return {"ok": False, "host": host, "port": int(port), "elapsed_ms": None, "error": str(exc)}


def _control_panel_http_json(url: str, *, timeout_s: float = 0.6) -> dict[str, object]:
    try:
        request = Request(url, headers={"Accept": "application/json", "User-Agent": "main-computer-control-panel"})
        with urlopen(request, timeout=timeout_s) as response:
            content_type = response.headers.get("Content-Type", "")
            data = response.read(512 * 1024)
            parsed: object
            if "json" in content_type.lower():
                parsed = json.loads(data.decode("utf-8", errors="replace"))
            else:
                parsed = data.decode("utf-8", errors="replace")[:500]
            return {"ok": True, "status": response.status, "content_type": content_type, "data": parsed}
    except Exception as exc:
        return {"ok": False, "status": None, "content_type": "", "data": None, "error": str(exc)}


def _control_panel_tool_status(name: str) -> dict[str, object]:
    path = shutil.which(name)
    return {"name": name, "available": bool(path), "path": path or ""}


def _control_panel_memory() -> dict[str, object]:
    try:
        import psutil  # type: ignore
    except Exception:
        return {"available": False, "summary": "psutil is not installed", "total": None, "used": None, "percent": None}
    try:
        memory = psutil.virtual_memory()
    except Exception as exc:
        return {"available": False, "summary": str(exc), "total": None, "used": None, "percent": None}
    total = int(getattr(memory, "total", 0) or 0)
    used = int(getattr(memory, "used", 0) or 0)
    percent = round(float(getattr(memory, "percent", 0.0) or 0.0), 1)
    return {
        "available": True,
        "total": total,
        "used": used,
        "available_bytes": int(getattr(memory, "available", 0) or 0),
        "percent": percent,
        "summary": f"{_control_panel_bytes(used)} / {_control_panel_bytes(total)} ({percent}%)",
    }


def _control_panel_disk(path: Path) -> dict[str, object]:
    try:
        usage = shutil.disk_usage(path)
    except Exception as exc:
        return {"available": False, "path": str(path), "summary": str(exc), "total": None, "used": None, "free": None, "percent": None}
    total = int(usage.total)
    free = int(usage.free)
    used = int(usage.used)
    percent = round((used / total) * 100, 1) if total else None
    return {
        "available": True,
        "path": str(path),
        "total": total,
        "used": used,
        "free": free,
        "percent": percent,
        "summary": f"{_control_panel_bytes(free)} free of {_control_panel_bytes(total)}",
    }


def _control_panel_state(ok: bool | None, *, degraded: bool = False, unknown: bool = False) -> str:
    if unknown:
        return "unknown"
    if ok:
        return "degraded" if degraded else "healthy"
    return "down"


def _control_panel_url_port(raw_url: str, fallback: int) -> int:
    try:
        parsed = urlsplit(str(raw_url or ""))
        if parsed.port is not None:
            return int(parsed.port)
        if parsed.scheme == "https":
            return 443
        if parsed.scheme == "http":
            return 80
    except (TypeError, ValueError):
        pass
    return int(fallback)


def _control_panel_executor_service_payload(runtime_root: Path) -> dict[str, object]:
    try:
        payload = load_executor_service_state(runtime_root)
    except Exception as exc:  # pragma: no cover - defensive UI surface
        return {
            "ok": False,
            "state": "error",
            "service_available": False,
            "message": f"executor service state failed to load: {exc}",
        }
    return payload


def _control_panel_compact_warning(value: object, *, limit: int = 260) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "...[truncated]"


def _control_panel_executor_warning(service_payload: dict[str, object]) -> str:
    explicit = _control_panel_compact_warning(service_payload.get("warning"))
    if explicit:
        return explicit

    transient_states = {"pending", "checking", "starting", "booting"}
    for name in ("compose", "docker", "wsl"):
        component = service_payload.get(name)
        if not isinstance(component, dict) or component.get("ok"):
            continue
        component_state = str(component.get("state") or "").strip().lower()
        if component_state in transient_states:
            continue
        detail = (
            component.get("warning")
            or component.get("error")
            or component.get("message")
            or ""
        )
        compact = _control_panel_compact_warning(detail)
        if compact:
            return f"{name}: {compact}"

    return ""


def _control_panel_executor_graphical_status(
    *,
    executor_payload: dict[str, object],
    service_payload: dict[str, object],
    executor_enabled: bool,
    executor_backend: str,
) -> dict[str, object]:
    """Summarize executor service state for /graphical.

    The resident executor service owns WSL, Docker, compose, and executor shim
    keepalive. The older executor backend status is still included as supporting
    detail, but /graphical should primarily show whether that infrastructure
    service is alive and keeping the substrate ready.
    """

    service_state = str(service_payload.get("state") or "missing")
    service_ok = bool(service_payload.get("ok"))
    service_available = bool(service_payload.get("service_available", service_state != "missing"))

    transient_service_states = {"starting", "booting", "repairing"}
    if service_ok and service_state in {"ready", "watching", "healthy"}:
        state = "healthy"
    elif service_state in transient_service_states:
        state = "degraded"
    elif service_state in {"missing", "invalid", "error", "stale"}:
        if executor_payload.get("available") or executor_payload.get("ok"):
            state = "degraded"
        else:
            state = "disabled" if not executor_enabled else "down"
    else:
        state = "down" if executor_enabled else "disabled"

    wsl = service_payload.get("wsl") if isinstance(service_payload.get("wsl"), dict) else {}
    docker = service_payload.get("docker") if isinstance(service_payload.get("docker"), dict) else {}
    compose = service_payload.get("compose") if isinstance(service_payload.get("compose"), dict) else {}
    heartbeat_age = service_payload.get("heartbeat_age_s")
    warning = _control_panel_executor_warning(service_payload)

    parts = [
        f"service {service_state}",
        f"wsl {wsl.get('state', 'unknown') if isinstance(wsl, dict) else 'unknown'}",
        f"docker {docker.get('state', 'unknown') if isinstance(docker, dict) else 'unknown'}",
        f"compose {compose.get('state', 'unknown') if isinstance(compose, dict) else 'unknown'}",
    ]
    summary = " | ".join(parts)
    message = _control_panel_compact_warning(service_payload.get("message"))
    if warning and not service_ok:
        detail = f"warning: {warning} | backend {executor_backend}"
    elif service_state in transient_service_states and message:
        if heartbeat_age is not None:
            detail = f"{message} | heartbeat {heartbeat_age}s ago | backend {executor_backend}"
        else:
            detail = f"{message} | backend {executor_backend}"
    elif heartbeat_age is not None:
        detail = f"heartbeat {heartbeat_age}s ago | backend {executor_backend}"
    else:
        detail = f"{message or 'executor service state unavailable'} | backend {executor_backend}"

    return {
        "state": state,
        "summary": summary,
        "detail": detail,
        "required": bool(executor_enabled),
        "service_available": service_available,
        "warning": warning,
    }



def _control_panel_known_ports(self) -> dict[str, int]:
    server = self.server
    config = server.config
    app_port = int(getattr(server, "server_port", 8765))
    gitea = getattr(server, "gitea", None)
    gitea_web_url = str(getattr(gitea, "GIT_SERVER_WEB_URL", "") or "http://localhost:3000/")
    try:
        heartbeat_port = int(os.environ.get("MAIN_COMPUTER_HEARTBEAT_PORT") or app_port + 1)
    except (TypeError, ValueError):
        heartbeat_port = app_port + 1
    return {
        "app": app_port,
        "heartbeat": heartbeat_port,
        "hub": 8770,
        "worker": 8771,
        "ollama": int(urlsplit(config.ollama_base_url).port or 11434),
        "gitea": _control_panel_url_port(gitea_web_url, 3000),
        "blockchain": int(urlsplit(config.energy_chain_rpc_url or "http://127.0.0.1:18545").port or 18545),
    }


def _handle_control_panel_level1_telemetry(self) -> None:
    if not _hard_halt_client_is_local(self):
        self.server.signal(
            "api-control-panel-level1-telemetry-rejected",
            reason="non-local-client",
            client=self.client_address[0] if self.client_address else "",
        )
        self._send_json(
            {"ok": False, "error": "Level 1 telemetry is only available to local viewport clients."},
            HTTPStatus.FORBIDDEN,
        )
        return

    try:
        from main_computer.level1_telemetry import collect_level1_telemetry

        self.server.signal("api-control-panel-level1-telemetry")
        payload = collect_level1_telemetry(
            self.server.debug_root,
            control_root=getattr(self.server.task_manager, "control_root", self.server.debug_root),
            known_ports=_control_panel_known_ports(self),
            current_pid=os.getpid(),
        )
        self._send_json(payload)
    except Exception as exc:
        self.server.signal("api-control-panel-level1-telemetry-error", error=exc)
        self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_GATEWAY)


def _control_panel_level4_add(
    checks: list[dict[str, object]],
    status: str,
    area: str,
    message: str,
    evidence: dict[str, object] | None = None,
) -> None:
    checks.append(
        {
            "status": status,
            "area": area,
            "message": message,
            "evidence": evidence or {},
        }
    )


def _control_panel_level4_lock_overreads(roots: list[Path]) -> tuple[list[dict[str, object]], int]:
    observations: list[dict[str, object]] = []
    warning_count = 0
    seen: set[str] = set()
    for root in roots:
        lock_dir = (root / ".main_computer_ollama.lock").resolve()
        lock_key = str(lock_dir)
        if lock_key in seen:
            continue
        seen.add(lock_key)
        observation: dict[str, object] = {
            "lock": lock_key,
            "present": lock_dir.exists(),
            "owner_read": False,
            "mutated": False,
        }
        if lock_dir.exists():
            try:
                stat = lock_dir.stat()
                observation["age_s"] = round(max(0.0, time.time() - stat.st_mtime), 3)
            except OSError as exc:
                observation["stat_error"] = str(exc)
                warning_count += 1
            owner_path = lock_dir / "owner.json"
            if owner_path.exists():
                try:
                    owner = json.loads(owner_path.read_text(encoding="utf-8"))
                    observation["owner_read"] = True
                    observation["owner"] = owner if isinstance(owner, dict) else {"raw": owner}
                except Exception as exc:
                    observation["owner_error"] = str(exc)
                    warning_count += 1
        observations.append(observation)
    return observations, warning_count


def _control_panel_level4_diagnostic(self) -> dict[str, object]:
    """Return a focused Level 4 report for the system directly under /graphical.

    This intentionally does not inspect the Applications app catalog or frontend app
    contracts. It checks the repo root, current Python/viewport process, local
    service ports, provider configuration, process visibility, and lock state by
    overreading lock metadata only.
    """

    checks: list[dict[str, object]] = []
    repo_root = self.server.debug_root.resolve()
    config = self.server.config
    started = time.perf_counter()

    repo_ok = repo_root.exists() and repo_root.is_dir() and (repo_root / "main_computer").is_dir()
    _control_panel_level4_add(
        checks,
        "PASS" if repo_ok else "FAIL",
        "repo",
        "Repository root is readable and contains main_computer.",
        {
            "repo_root": str(repo_root),
            "main_computer_dir": str(repo_root / "main_computer"),
            "new_patch": (repo_root / "new_patch.py").is_file(),
            "pyproject": (repo_root / "pyproject.toml").is_file(),
        },
    )

    python_ok = bool(sys.executable) and sys.version_info >= (3, 10)
    _control_panel_level4_add(
        checks,
        "PASS" if python_ok else "FAIL",
        "python",
        "Current Python runtime is available to the viewport process.",
        {
            "executable": sys.executable,
            "version": sys.version.split()[0],
            "minimum": "3.10",
        },
    )

    server_port = int(getattr(self.server, "server_port", 0) or 0)
    _control_panel_level4_add(
        checks,
        "PASS" if server_port > 0 else "FAIL",
        "viewport",
        "The /graphical backend is running in this process and can answer its own diagnostic endpoint.",
        {
            "server_port": server_port,
            "pid": os.getpid(),
            "debug_root": str(repo_root),
        },
    )

    known_ports = _control_panel_known_ports(self)
    port_probes = {name: _control_panel_connect("127.0.0.1", port, timeout_s=0.3) for name, port in known_ports.items()}
    for name, probe in port_probes.items():
        required = name in {"app", "heartbeat"}
        ok = bool(probe.get("ok"))
        _control_panel_level4_add(
            checks,
            "PASS" if ok else ("FAIL" if name == "app" else "WARN"),
            "ports",
            f"{name} port {'is reachable' if ok else 'is not reachable'} on 127.0.0.1.",
            {
                "service": name,
                "required": required,
                "port": probe.get("port"),
                "elapsed_ms": probe.get("elapsed_ms"),
                "error": probe.get("error"),
            },
        )

    provider_configured = bool(getattr(config, "provider", "") and getattr(config, "model", ""))
    _control_panel_level4_add(
        checks,
        "PASS" if provider_configured else "WARN",
        "provider",
        "Provider and model are configured for the underlying chat system.",
        {
            "provider": getattr(config, "provider", ""),
            "model": getattr(config, "model", ""),
            "ollama_base_url": getattr(config, "ollama_base_url", ""),
        },
    )

    try:
        task_snapshot = self.server.task_manager.snapshot(limit=12, include_connections=True)
        overview = task_snapshot.get("overview") if isinstance(task_snapshot.get("overview"), dict) else {}
        process_count = int(overview.get("main_computer_process_count") or overview.get("process_count") or 0)
        _control_panel_level4_add(
            checks,
            "PASS" if process_count > 0 else "WARN",
            "processes",
            "Viewport task manager can observe the current process family.",
            {
                "main_computer_process_count": overview.get("main_computer_process_count"),
                "process_count": overview.get("process_count"),
                "connection_count": overview.get("connection_count"),
            },
        )
    except Exception as exc:
        _control_panel_level4_add(
            checks,
            "WARN",
            "processes",
            "Viewport task manager snapshot was not readable.",
            {"error": str(exc)},
        )

    roots = [repo_root]
    workspace = getattr(config, "workspace", None)
    if isinstance(workspace, Path):
        roots.append(workspace.resolve())
    lock_observations, lock_warning_count = _control_panel_level4_lock_overreads(roots)
    present_locks = [lock for lock in lock_observations if lock.get("present")]
    if present_locks:
        _control_panel_level4_add(
            checks,
            "WARN" if lock_warning_count else "INFO",
            "locks",
            "Ollama diagnostic locks were overread without acquiring, refreshing, or deleting them.",
            {
                "observed": present_locks,
                "warning_count": lock_warning_count,
            },
        )
    else:
        _control_panel_level4_add(
            checks,
            "PASS",
            "locks",
            "No Ollama diagnostic lock is currently present; overread completed without mutation.",
            {"observed": lock_observations},
        )

    summary = {status: 0 for status in ("PASS", "INFO", "WARN", "FAIL")}
    for check in checks:
        status = str(check.get("status") or "INFO").upper()
        summary[status] = summary.get(status, 0) + 1

    scored = [check for check in checks if str(check.get("status") or "").upper() != "INFO"]
    if scored:
        points = 0.0
        for check in scored:
            status = str(check.get("status") or "").upper()
            if status == "PASS":
                points += 1.0
            elif status == "WARN":
                points += 0.5
        operational_percent = round((points / len(scored)) * 100)
    else:
        operational_percent = 100

    if summary.get("FAIL", 0):
        overall_status = "FAIL"
        headline = "Underlying system has blocking failures"
    elif summary.get("WARN", 0):
        overall_status = "WARN"
        headline = "Underlying system is operational with warnings"
    else:
        overall_status = "PASS"
        headline = "Underlying system is operational"

    return {
        "ok": True,
        "level": 4,
        "scope": "graphical-underlying-system",
        "headline": headline,
        "overall_status": overall_status,
        "operational_percent": operational_percent,
        "summary": summary,
        "finding_count": len(checks),
        "checks": checks,
        "lock_count": len(present_locks),
        "lock_warning_count": lock_warning_count,
        "locks": lock_observations,
        "ports": port_probes,
        "repo_root": str(repo_root),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_s": round(time.perf_counter() - started, 3),
        "config": {
            "provider": getattr(config, "provider", ""),
            "model": getattr(config, "model", ""),
            "workspace": str(getattr(config, "workspace", "")),
            "runtime_root": str(repo_root),
        },
    }


def _handle_control_panel_level4_diagnostic(self) -> None:
    if not _hard_halt_client_is_local(self):
        self.server.signal(
            "api-control-panel-level4-diagnostic-rejected",
            reason="non-local-client",
            client=self.client_address[0] if self.client_address else "",
        )
        self._send_json(
            {"ok": False, "error": "Level 4 system check is only available to local viewport clients."},
            HTTPStatus.FORBIDDEN,
        )
        return

    try:
        self.server.signal("api-control-panel-level4-diagnostic")
        self._send_json(_control_panel_level4_diagnostic(self))
    except Exception as exc:
        self.server.signal("api-control-panel-level4-diagnostic-error", error=exc)
        self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_GATEWAY)



_CONTROL_PANEL_NETWORK_ORDER = ("mainnet", "testnet", "test", "dev")
_CONTROL_PANEL_ANVIL_DEFAULT_OFFICES = ANVIL_DEFAULT_OFFICES
_CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK_TTL_S = 45.0
_CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK: dict[str, dict[str, object]] = {}


def _control_panel_reset_network_status_cache_for_tests() -> None:
    _CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK.clear()


def _control_panel_local_chain_cache_key(profile: object, network_key: str) -> str:
    return "|".join(
        [
            str(network_key or ""),
            str(getattr(profile, "chain_rpc_url", "") or ""),
            str(getattr(profile, "chain_id", "") or ""),
            str(getattr(profile, "deployment_manifest_path", "") or ""),
        ]
    )


def _control_panel_record_local_chain_ok(cache_key: str, rpc_probe: object) -> None:
    _CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK[cache_key] = {
        "monotonic": time.monotonic(),
        "rpc_probe": dict(rpc_probe) if isinstance(rpc_probe, dict) else {},
    }


def _control_panel_recent_local_chain_ok(cache_key: str, *, ttl_s: float = _CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK_TTL_S) -> dict[str, object] | None:
    cached = _CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK.get(cache_key)
    if not isinstance(cached, dict):
        return None
    try:
        age_s = time.monotonic() - float(cached.get("monotonic", 0.0))
    except (TypeError, ValueError):
        _CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK.pop(cache_key, None)
        return None
    if age_s > ttl_s:
        _CONTROL_PANEL_LOCAL_CHAIN_RECENT_OK.pop(cache_key, None)
        return None
    result = dict(cached)
    result["age_s"] = round(age_s, 3)
    result["ttl_s"] = ttl_s
    return result


def _control_panel_endpoint_parts(raw_url: str | None) -> tuple[str, int | None]:
    try:
        parsed = urlsplit(str(raw_url or ""))
    except (TypeError, ValueError):
        return "", None
    host = parsed.hostname or ""
    if not host:
        return "", None
    try:
        port = parsed.port
    except ValueError:
        port = None
    if port is None:
        if parsed.scheme == "https":
            port = 443
        elif parsed.scheme == "http":
            port = 80
    return host, port


def _control_panel_network_label(network_key: str) -> str:
    if network_key == "mainnet":
        return "Energy Credits mainnet"
    if network_key == "testnet":
        return "Energy Credits testnet"
    if network_key == "test":
        return "Energy Credits local test"
    if network_key == "dev":
        return "Energy Credits local dev"
    return f"Energy Credits {network_key}"


def _control_panel_network_down_summary(network_key: str, hub_endpoint: str) -> str:
    if network_key == "dev":
        return "Blockchain / Anvil is down"
    if network_key == "test":
        return "Local BESU+QBFT is down"
    if network_key == "testnet":
        return f"remote Energy Credits testnet hub unreachable at {hub_endpoint}"
    if network_key == "mainnet":
        return f"remote Energy Credits mainnet hub unreachable at {hub_endpoint}"
    return f"Energy Credits network hub unreachable at {hub_endpoint}"


def _control_panel_network_state(network_key: str, hub_reachable: bool) -> tuple[str, str, str]:
    if hub_reachable:
        if network_key == "mainnet":
            return "healthy", "green", "reachable"
        return "degraded", "yellow", "reachable"
    if network_key == "mainnet":
        return "down", "red", "unreachable"
    if network_key == "testnet":
        return "degraded", "yellow", "unreachable"
    if network_key in {"test", "dev"}:
        return "disabled", "gray", "not running"
    return "unknown", "gray", "unknown"


def _control_panel_rpc_probe(raw_url: str | None, *, attempts: int = 1) -> dict[str, object] | None:
    host, port = _control_panel_endpoint_parts(raw_url)
    if not host or port is None:
        return None
    local_hosts = {"127.0.0.1", "localhost", "::1"}
    is_local = str(host).lower() in local_hosts
    attempts = max(1, int(attempts or 1))
    timeout_s = 0.75 if is_local else 0.35
    probes: list[dict[str, object]] = []
    for attempt in range(1, attempts + 1):
        probe = _control_panel_connect(host, port, timeout_s=timeout_s)
        probe["attempt"] = attempt
        probe["attempts"] = attempts
        probes.append(probe)
        if probe.get("ok"):
            if attempt > 1:
                probe["retries"] = attempt - 1
                probe["previous_errors"] = probes[:-1]
            return probe
        if attempt < attempts:
            time.sleep(0.08)
    result = dict(probes[-1])
    result["attempts"] = attempts
    result["errors"] = probes
    return result


def _control_panel_repo_root_from_profile(profile: object) -> Path:
    source_path = Path(getattr(profile, "source_path", "") or "")
    if source_path.name == "hub_networks.json" and len(source_path.parents) >= 3:
        return source_path.parents[2]
    return Path.cwd()


def _control_panel_unique_paths(paths: list[Path]) -> list[Path]:
    unique: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        try:
            marker = str(path.resolve(strict=False))
        except OSError:
            marker = str(path)
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(path)
    return unique


def _control_panel_deployment_manifest_candidates(profile: object, runtime_root: Path | None = None) -> list[Path]:
    network_key = str(getattr(profile, "network_key", "") or "").strip()
    raw_path = getattr(profile, "deployment_manifest_path", None)
    explicit_path = Path(raw_path) if raw_path is not None else Path("runtime") / "deployments" / network_key / "latest.json"
    repo_root = _control_panel_repo_root_from_profile(profile)
    cwd = Path.cwd()
    code_repo_root = Path(__file__).resolve().parents[1]

    roots: list[Path] = []
    direct_candidates: list[Path] = []
    if runtime_root is not None:
        runtime_root = Path(runtime_root)
        roots.append(runtime_root)
        if runtime_root.name == "runtime":
            roots.append(runtime_root.parent)
            if network_key:
                direct_candidates.append(runtime_root / "deployments" / network_key / "latest.json")
        elif network_key:
            direct_candidates.append(runtime_root / "runtime" / "deployments" / network_key / "latest.json")
    roots.extend([repo_root, cwd, code_repo_root])

    candidates: list[Path] = list(direct_candidates)
    if explicit_path.is_absolute():
        candidates.append(explicit_path)
    else:
        for root in roots:
            candidates.append(root / explicit_path)
        if network_key:
            for root in roots:
                candidates.append(root / "runtime" / "deployments" / network_key / "latest.json")
                candidates.append(root / "deployments" / network_key / "latest.json")
    return _control_panel_unique_paths(candidates)


def _control_panel_deployment_manifest_path(profile: object, runtime_root: Path | None = None) -> tuple[Path, list[Path]]:
    candidates = _control_panel_deployment_manifest_candidates(profile, runtime_root)
    for candidate in candidates:
        if candidate.exists():
            return candidate, candidates
    fallback = candidates[0] if candidates else Path("runtime") / "deployments" / str(getattr(profile, "network_key", "")) / "latest.json"
    return fallback, candidates


def _control_panel_manifest_contract_entries(payload: object) -> dict[str, dict[str, object]]:
    return manifest_contract_entries(payload, require_address=True)


def _control_panel_manifest_contract_address_map(entries: dict[str, dict[str, object]]) -> dict[str, str]:
    return manifest_contract_address_map(entries)


def _control_panel_manifest_office_entries(payload: object) -> list[dict[str, object]]:
    return manifest_office_entries(payload)


def _control_panel_authority_status(profile: object, payload: object) -> dict[str, object]:
    authority = dict(network_authority_status(profile, payload))
    authority.pop("authority_unsafe", None)
    return authority


def _control_panel_deployment_contracts(profile: object, runtime_root: Path | None = None) -> dict[str, object]:
    manifest_path, candidates = _control_panel_deployment_manifest_path(profile, runtime_root)
    result: dict[str, object] = {
        "ok": False,
        "path": str(manifest_path),
        "source": "deployment-manifest",
        "contracts": {},
        "contract_addresses": {},
        "count": 0,
        "error": "",
        "candidates": [str(path) for path in candidates],
        "offices": [],
        "authority_status": "unknown",
        "authority_warning": "",
        "authority_default_offices": [],
    }

    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        result["error"] = "deployment manifest not found"
        return result
    except json.JSONDecodeError as exc:
        result["error"] = f"deployment manifest is not valid JSON: {exc}"
        return result
    except OSError as exc:
        result["error"] = f"deployment manifest could not be read: {exc}"
        return result

    if not isinstance(payload, dict):
        result["error"] = "deployment manifest root is not an object"
        return result

    manifest_environment = str(payload.get("environment") or "").strip()
    network_key = str(getattr(profile, "network_key", "") or "").strip()
    if manifest_environment and network_key and manifest_environment != network_key:
        result["error"] = (
            f"deployment manifest environment {manifest_environment!r} does not match network {network_key!r}"
        )
        return result

    chain = payload.get("chain")
    manifest_chain_id = chain.get("chain_id") if isinstance(chain, dict) else None
    profile_chain_id = getattr(profile, "chain_id", None)
    if manifest_chain_id is not None and profile_chain_id is not None:
        try:
            manifest_chain_id_int = int(str(manifest_chain_id), 0)
            profile_chain_id_int = int(str(profile_chain_id), 0)
        except (TypeError, ValueError):
            result["error"] = (
                f"deployment manifest chain_id {manifest_chain_id!r} or network chain_id {profile_chain_id!r} is invalid"
            )
            return result
        if manifest_chain_id_int != profile_chain_id_int:
            result["error"] = (
                f"deployment manifest chain_id {manifest_chain_id!r} does not match network chain_id {profile_chain_id!r}"
            )
            return result

    entries = _control_panel_manifest_contract_entries(payload)
    addresses = _control_panel_manifest_contract_address_map(entries)
    authority = _control_panel_authority_status(profile, payload)
    result.update(
        {
            "ok": bool(addresses),
            "environment": manifest_environment,
            "chain_id": manifest_chain_id,
            "created_at": payload.get("created_at"),
            "contracts": entries,
            "contract_addresses": addresses,
            "count": len(addresses),
            "error": "" if addresses else "deployment manifest contains no contract addresses",
            **authority,
        }
    )
    return result


def _control_panel_network_status_cards(runtime_root: Path | None = None) -> dict[str, object]:
    try:
        registry = load_hub_network_registry()
    except HubNetworkConfigError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "default_network": "",
            "network_order": list(_CONTROL_PANEL_NETWORK_ORDER),
            "networks": [],
        }

    ordered_keys = [key for key in _CONTROL_PANEL_NETWORK_ORDER if key in registry.networks]
    ordered_keys.extend(key for key in registry.networks if key not in ordered_keys)

    cards: list[dict[str, object]] = []
    for key in ordered_keys:
        profile = registry.networks[key]
        hub_url = profile.hub_url.rstrip("/")
        hub_endpoint = hub_url
        local_chain_cache_key = _control_panel_local_chain_cache_key(profile, key)
        hub_host, hub_port = _control_panel_endpoint_parts(hub_url)
        if hub_host and hub_port is not None:
            hub_tcp_probe = _control_panel_connect(hub_host, hub_port, timeout_s=0.18)
        else:
            hub_tcp_probe = {"ok": False, "error": "hub public URL is not configured"}
        hub_status_probe: dict[str, object] = {
            "ok": False,
            "status": None,
            "content_type": "",
            "data": None,
            "error": "hub TCP endpoint is closed",
        }
        hub_health_probe: dict[str, object] = {
            "ok": False,
            "status": None,
            "content_type": "",
            "data": None,
            "error": "hub TCP endpoint is closed",
        }
        if hub_tcp_probe.get("ok"):
            hub_status_probe = _control_panel_http_json(f"{hub_url}/api/hub/v1/hub-identity", timeout_s=0.6)
            hub_health_probe = _control_panel_http_json(f"{hub_url}/health", timeout_s=0.6)

        status_data = hub_status_probe.get("data") if isinstance(hub_status_probe, dict) else None
        hub_network = status_data.get("network") if isinstance(status_data, dict) and isinstance(status_data.get("network"), dict) else {}
        health_data = hub_health_probe.get("data")
        expected_service = "main_computer.stable_hub" if key in {"mainnet", "testnet"} else "main_computer.exp_fdb_hub"
        hub_reachable = bool(
            hub_status_probe.get("ok") and hub_health_probe.get("ok")
            and isinstance(status_data, dict) and status_data.get("ok") is True
            and isinstance(health_data, dict) and health_data.get("ok") is True
            and status_data.get("service") == health_data.get("service") == expected_service
            and hub_network.get("network_key") == key
            and str(hub_network.get("chain_id")) == str(profile.chain_id)
            and bool(status_data.get("cluster_id"))
            and status_data.get("cluster_id") == health_data.get("cluster_id")
        )
        state, severity, status_text = _control_panel_network_state(key, hub_reachable)
        rpc_probe = _control_panel_rpc_probe(profile.chain_rpc_url)
        rpc_reachable = rpc_probe.get("ok") if isinstance(rpc_probe, dict) else None
        deployment_contracts = _control_panel_deployment_contracts(profile, runtime_root)
        contracts_known = bool(deployment_contracts.get("ok"))
        recent_chain_ok = _control_panel_recent_local_chain_ok(local_chain_cache_key) if key in {"test", "dev"} else None
        if key in {"test", "dev"} and contracts_known and rpc_reachable is False and not recent_chain_ok:
            retry_probe = _control_panel_rpc_probe(profile.chain_rpc_url, attempts=3)
            if isinstance(retry_probe, dict):
                retry_probe["initial_probe"] = rpc_probe
                rpc_probe = retry_probe
                rpc_reachable = rpc_probe.get("ok")
        if key in {"test", "dev"} and bool(rpc_reachable):
            _control_panel_record_local_chain_ok(local_chain_cache_key, rpc_probe)
        elif key in {"test", "dev"} and contracts_known and recent_chain_ok:
            fresh_rpc_probe = dict(rpc_probe) if isinstance(rpc_probe, dict) else {"ok": False, "error": "RPC probe was unavailable"}
            rpc_probe = {
                "ok": True,
                "cached_ok": True,
                "source": "recent-success",
                "recent_success_age_s": recent_chain_ok.get("age_s"),
                "recent_success_ttl_s": recent_chain_ok.get("ttl_s"),
                "fresh_probe": fresh_rpc_probe,
                "error": (
                    "using recent successful local chain probe to avoid transient /graphical demotion; "
                    f"fresh probe failed: {fresh_rpc_probe.get('error') or 'not ok'}"
                ),
            }
            rpc_reachable = True
        chain_reachable = bool(rpc_reachable and contracts_known)
        authority_status = str(deployment_contracts.get("authority_status") or "unknown")
        authority_warning = str(deployment_contracts.get("authority_warning") or "")
        authority_unsafe = authority_status == "unsafe"
        local_chain_label = "Local BESU+QBFT" if key == "test" else "Blockchain / Anvil"
        if key in {"test", "dev"} and rpc_reachable is False:
            state = "disabled"
            severity = "gray"
            status_text = "not running"
            summary = _control_panel_network_down_summary(key, hub_endpoint)
        elif key in {"test", "dev"} and rpc_reachable is True and not hub_reachable:
            state = "degraded"
            severity = "yellow"
            if contracts_known:
                status_text = "chain running"
                summary = f"{local_chain_label} is running; hub not running at {hub_endpoint}"
            else:
                status_text = "rpc reachable"
                contract_error = str(deployment_contracts.get("error") or "").strip()
                if contract_error:
                    summary = f"{local_chain_label} RPC is reachable; contracts unknown: {contract_error}"
                else:
                    summary = f"{local_chain_label} RPC is reachable; hub not running at {hub_endpoint}"
        elif hub_reachable:
            if hub_network:
                reported_key = hub_network.get("network_key") or "unknown"
                reported_chain = hub_network.get("chain_id", profile.chain_id)
                summary = f"hub reachable; reports {reported_key} chain {reported_chain if reported_chain is not None else 'unknown'}"
            else:
                summary = "hub reachable; network identity endpoint responded"
        else:
            summary = _control_panel_network_down_summary(key, hub_endpoint)

        if authority_unsafe:
            state = "unsafe"
            severity = "red"
            status_text = "reachable but unsafe" if hub_reachable else "unsafe"
            if authority_warning:
                summary = f"{summary}; {authority_warning}"

        card = profile.as_status_payload()
        card.update(
            {
                "name": key.upper(),
                "label": _control_panel_network_label(key),
                "is_default": key == registry.default_network,
                "hub_url": hub_url,
                "hub_endpoint": hub_endpoint,
                "hub_reachable": hub_reachable,
                "hub_probe": hub_tcp_probe,
                "hub_status_probe": hub_status_probe,
                "hub_health_probe": hub_health_probe,
                "reported_network": hub_network,
                "rpc_probe": rpc_probe,
                "rpc_reachable": rpc_reachable,
                "chain_reachable": chain_reachable,
                "contracts": deployment_contracts.get("contract_addresses") or {},
                "contracts_status": "known" if contracts_known else "unknown",
                "contracts_count": deployment_contracts.get("count", 0),
                "contracts_source": deployment_contracts.get("source"),
                "contracts_manifest_path": deployment_contracts.get("path"),
                "contracts_manifest_error": deployment_contracts.get("error"),
                "contracts_manifest_candidates": deployment_contracts.get("candidates") or [],
                "authority_status": authority_status,
                "authority_warning": authority_warning,
                "authority_default_offices": deployment_contracts.get("authority_default_offices") or [],
                "offices": deployment_contracts.get("offices") or [],
                "contracts_manifest": deployment_contracts,
                "state": state,
                "severity": severity,
                "status_text": status_text,
                "summary": summary,
            }
        )
        cards.append(card)

    return {
        "ok": True,
        "default_network": registry.default_network,
        "network_order": ordered_keys,
        "networks": cards,
        "source_path": str(registry.source_path),
    }


def _control_panel_energy_credits_service(network_topology: dict[str, object]) -> dict[str, object]:
    networks = network_topology.get("networks") if isinstance(network_topology, dict) else []
    if not isinstance(networks, list):
        networks = []
    ordered = [network for network in networks if isinstance(network, dict)]

    def network_key(network: dict[str, object]) -> str:
        return str(network.get("network_key") or "").lower()

    def network_reachable(network: dict[str, object]) -> bool:
        return bool(network.get("hub_reachable") or network.get("chain_reachable"))

    def network_authority_unsafe(network: dict[str, object]) -> bool:
        return (
            str(network.get("authority_status") or "").lower() == "unsafe"
            or str(network.get("state") or "").lower() == "unsafe"
        )

    mainnet = next((network for network in ordered if network_key(network) == "mainnet"), {})
    mainnet_reachable = bool(mainnet and network_reachable(mainnet))
    supporting_networks = [
        network
        for network in ordered
        if network_key(network) != "mainnet" and network_reachable(network)
    ]
    unsafe_networks = [network for network in ordered if network_authority_unsafe(network)]

    if unsafe_networks:
        state = "unsafe"
        severity = "red"
        summary = (
            "Energy Credits authority is unsafe on "
            + ", ".join(network_key(network) or "unknown" for network in unsafe_networks)
        )
    elif mainnet_reachable:
        state = "healthy"
        severity = "green"
        summary = "Energy Credits mainnet is reachable"
    elif supporting_networks:
        state = "degraded"
        severity = "yellow"
        summary = (
            "Energy Credits mainnet is unreachable; non-mainnet activity is reachable on "
            + ", ".join(network_key(network) or "unknown" for network in supporting_networks)
        )
    elif ordered:
        state = "down"
        severity = "red"
        summary = "No Energy Credits networks are reachable"
    else:
        state = "unknown"
        severity = "gray"
        summary = str(network_topology.get("error") or "Energy Credits network config unavailable")

    badges = [
        {
            "key": str(network.get("network_key") or ""),
            "label": str(network.get("network_key") or "").upper(),
            "state": str(network.get("state") or "unknown"),
            "severity": str(network.get("severity") or "gray"),
            "status_text": str(network.get("status_text") or "unknown"),
        }
        for network in ordered
    ]
    detail = " · ".join(f"{badge['key']} {badge['status_text']}" for badge in badges) or "no Energy Credits networks loaded"
    return {
        "id": "blockchain",
        "label": "Energy Credits",
        "state": state,
        "severity": severity,
        "required": True,
        "summary": summary,
        "detail": detail,
        "port": None,
        "network_badges": badges,
    }


def _control_panel_slh_service() -> dict[str, object]:
    """Read only the fixed loopback SLH status; do not start or authenticate it."""
    from main_computer.mcel_slh_application import _local_status
    from main_computer.slh.ports import DEFAULT_SLH_API_PORT

    condition, payload = _local_status(timeout=0.6)
    local_service = payload.get("local_service", {}) if isinstance(payload, dict) else {}
    org = payload.get("organization_service", {}) if isinstance(payload, dict) else {}
    if not isinstance(local_service, dict):
        local_service = {}
    if not isinstance(org, dict):
        org = {}

    if condition == "RUNNING":
        state = "healthy"
        summary = "Local management service responding on loopback."
        detail = f"SLH running | organization {org.get('state') or 'not observed'}"
    elif condition == "UNREACHABLE":
        # An intentionally stopped SLH is a valid policy on this Windows host.
        state = "disabled"
        summary = "Local SLH not running or not reachable."
        detail = "On-demand local service; no automatic startup required."
    else:
        state = "unknown"
        summary = "Local SLH endpoint responded without verified SLH status."
        detail = "Service identity or status did not meet the local SLH contract."
    return {
        "id": "slh", "label": "Secure Local Hub (SLH)", "state": state,
        "required": False, "summary": summary, "detail": detail,
        "port": DEFAULT_SLH_API_PORT, "scope": "loopback",
    }


def _control_panel_seh_service() -> dict[str, object]:
    """Observe public SEH health only; no tunnel, credentials, or deployment actions."""
    url = "https://external.greatlibrary.io/healthz"
    response = _control_panel_http_json(url, timeout_s=0.8)
    data = response.get("data")
    # The WebSocket relay may return JSON with a text/plain content type.
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            data = None
    valid = (response.get("ok") is True and isinstance(data, dict)
             and data.get("service") == "main_computer.seh"
             and type(data.get("live")) is bool)
    if not valid:
        state = "unknown"
        summary = "SEH public health not verified."
        detail = "Read-only HTTPS health probe unavailable or unexpected response."
    elif not data["live"]:
        state = "down"
        summary = "SEH reports it is not live."
        detail = "Remote health endpoint responded; relay is not live."
    elif data.get("ready") is True and data.get("slh_connected") is True:
        state = "healthy"
        summary = "SEH live and ready; SLH tunnel connected."
        detail = "Remote public health response; not administrator authentication proof."
    else:
        state = "degraded"
        summary = "SEH live, but relay is not fully ready."
        tunnel = data.get("slh_connected")
        detail = ("SLH tunnel connected" if tunnel is True else
                  "SLH tunnel disconnected" if tunnel is False else
                  "SLH tunnel not reported")
    return {
        "id": "seh", "label": "Secure External Hub (SEH)", "state": state,
        "required": False, "summary": summary, "detail": detail,
        "port": 443, "scope": "public-https", "endpoint": url,
    }


def _control_panel_status(self) -> dict[str, object]:
    """Aggregate live machine/service status for the graphical control panel."""

    server = self.server
    runtime_root = server.debug_root
    config = server.config
    task_snapshot: dict[str, object]
    try:
        task_snapshot = server.task_manager.snapshot(limit=32, include_connections=True)
    except Exception as exc:
        task_snapshot = {"ok": False, "error": str(exc), "overview": {}, "server": {}, "hardware": {}, "processes": [], "connections": []}

    app_port = int(getattr(server, "server_port", 8765))
    configured_ports = _control_panel_known_ports(self)
    port_probes = {name: _control_panel_connect("127.0.0.1", port) for name, port in configured_ports.items()}
    network_topology = _control_panel_network_status_cards(runtime_root)

    git_payload: dict[str, object]
    try:
        from main_computer.gitea_lifecycle import ExistingGitea
        gitea = getattr(server,"gitea",None) or ExistingGitea(runtime_root)
        observed = gitea.git_server_status()
        git_payload = {k: observed.get(k) for k in ("ok","running","state","service","compose_project","compose_file_exists","docker_available","web_url")}
    except Exception as exc:
        git_payload = {"ok": False, "error": str(exc)}

    executor_payload: dict[str, object]
    try:
        executor_payload = server.executor_backend.status()
    except Exception as exc:
        executor_payload = {"ok": False, "error": str(exc)}
    executor_service_payload = _control_panel_executor_service_payload(runtime_root)
    executor_graphical = _control_panel_executor_graphical_status(
        executor_payload=executor_payload,
        service_payload=executor_service_payload,
        executor_enabled=bool(config.executor_enabled),
        executor_backend=config.executor_backend,
    )

    ollama_base = config.ollama_base_url.rstrip("/")
    ollama_tags = _control_panel_http_json(f"{ollama_base}/api/tags")
    ollama_models: list[str] = []
    if ollama_tags.get("ok") and isinstance(ollama_tags.get("data"), dict):
        models = ollama_tags["data"].get("models", [])  # type: ignore[index]
        if isinstance(models, list):
            for model in models:
                if isinstance(model, dict) and model.get("name"):
                    ollama_models.append(str(model["name"]))

    server_status = task_snapshot.get("server") if isinstance(task_snapshot, dict) else {}
    if not isinstance(server_status, dict):
        server_status = {}
    overview = task_snapshot.get("overview") if isinstance(task_snapshot, dict) else {}
    if not isinstance(overview, dict):
        overview = {}
    hardware = task_snapshot.get("hardware") if isinstance(task_snapshot, dict) else {}
    if not isinstance(hardware, dict):
        hardware = {}

    app_running = bool(server_status.get("running") or port_probes["app"].get("ok"))
    heartbeat_running = bool(server_status.get("heartbeat_running") or server_status.get("heartbeat_ready"))
    worker_reachable = bool(port_probes["worker"].get("ok"))
    ollama_reachable = bool(port_probes["ollama"].get("ok") or ollama_tags.get("ok"))
    gitea_reachable = bool(port_probes["gitea"].get("ok") or git_payload.get("running"))

    services = [
        {
            "id": "app",
            "label": "Main Computer App",
            "state": _control_panel_state(app_running),
            "required": True,
            "summary": f"Viewport/API on 127.0.0.1:{app_port}",
            "detail": f"pid {server_status.get('pid') or os.getpid()} | heartbeat {'running' if heartbeat_running else 'not running'}",
            "port": app_port,
            "probe": port_probes["app"],
        },
        {
            "id": "supervisor",
            "label": "Supervisor / Heartbeat",
            "state": _control_panel_state(heartbeat_running, unknown=not server_status),
            "required": True,
            "summary": "Keeps the viewport discoverable and restartable.",
            "detail": f"heartbeat pid {server_status.get('heartbeat_pid') or 'not detected'} | port {server_status.get('heartbeat_port') or app_port + 1} | tracking {server_status.get('heartbeat_control_tracking') or 'unknown'}",
            "port": server_status.get("heartbeat_port") or app_port + 1,
            "ready": bool(server_status.get("heartbeat_ready")),
            "control_tracking": server_status.get("heartbeat_control_tracking"),
            "evidence": server_status.get("heartbeat_evidence") or [],
        },
        {
            "id": "runtime",
            "label": "User Runtime",
            "state": "healthy",
            "required": True,
            "summary": f"{config.path_mode} path mode on {platform.system() or sys.platform}",
            "detail": f"repo {runtime_root}",
            "port": app_port,
            "probe": port_probes["app"],
        },
        {
            "id": "ollama",
            "label": "Ollama",
            "state": _control_panel_state(ollama_reachable, degraded=config.model not in ollama_models and bool(ollama_models)),
            "required": config.provider in {"ollama", "hub"},
            "summary": f"{config.model} via {ollama_base}",
            "detail": f"{len(ollama_models)} local models visible" if ollama_models else str(ollama_tags.get("error") or "no model list available"),
            "port": configured_ports["ollama"],
            "probe": port_probes["ollama"],
            "models": ollama_models[:12],
        },
        {
            "id": "worker",
            "label": "Hub Worker",
            "state": _control_panel_state(worker_reachable, unknown=not config.hub_worker_endpoint),
            "required": config.provider == "hub",
            "summary": config.hub_worker_endpoint or "default worker endpoint not configured",
            "detail": f"node {config.hub_worker_node_id}",
            "port": configured_ports["worker"],
            "probe": port_probes["worker"],
        },
        {
            "id": "gitea",
            "label": "Git Server / Gitea",
            "state": _control_panel_state(gitea_reachable, unknown=not bool(git_payload)),
            "required": False,
            "summary": "Local project mirror and recovery Git server.",
            "detail": str(git_payload.get("state") or git_payload.get("reason") or git_payload.get("error") or "status checked"),
            "port": configured_ports["gitea"],
            "probe": port_probes["gitea"],
            "payload": git_payload,
        },
        _control_panel_slh_service(),
        _control_panel_seh_service(),
        _control_panel_energy_credits_service(network_topology),
        {
            "id": "executor",
            "label": "Executor Service",
            "state": executor_graphical["state"],
            "required": executor_graphical["required"],
            "summary": str(executor_graphical["summary"]),
            "detail": str(executor_graphical["detail"]),
            "port": None,
            "payload": {
                "service": executor_service_payload,
                "backend": executor_payload,
            },
        },
    ]

    service_states = [str(item.get("state")) for item in services if item.get("required")]
    if any(state == "down" for state in service_states):
        overall_state = "broken"
    elif any(state in {"degraded", "unknown", "disabled"} for state in service_states):
        overall_state = "degraded"
    else:
        overall_state = "healthy"

    dependencies = [
        _control_panel_tool_status("python"),
        _control_panel_tool_status("py"),
        _control_panel_tool_status("ollama"),
        _control_panel_tool_status("wsl.exe" if os.name == "nt" else "wsl"),
        _control_panel_tool_status("docker"),
        _control_panel_tool_status("git"),
    ]

    runtime_indicators = {
        "is_windows": os.name == "nt",
        "is_wsl": bool(os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP")),
        "wsl_distro": os.environ.get("WSL_DISTRO_NAME") or "",
        "username": os.environ.get("USERNAME") or os.environ.get("USER") or "",
        "home": str(Path.home()),
    }

    activity_snapshot: dict[str, object]
    try:
        activity_snapshot = server.activity.snapshot()
    except Exception as exc:
        activity_snapshot = {"ok": False, "error": str(exc), "events": []}

    memory = _control_panel_memory()
    disk = _control_panel_disk(runtime_root)
    cpu = hardware.get("cpu") if isinstance(hardware.get("cpu"), dict) else {}

    return {
        "ok": True,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "overall": {
            "state": overall_state,
            "message": {
                "healthy": "Core services look reachable from this user session.",
                "degraded": "Main Computer is partially available; one or more optional/required services need attention.",
                "broken": "A required service is down or unreachable.",
            }[overall_state],
        },
        "config": {
            "provider": config.provider,
            "active_provider": server.provider_name,
            "model": config.model,
            "patch_level": config.patch_level,
            "workspace": str(config.workspace),
            "runtime_root": str(runtime_root),
            "path_mode": config.path_mode,
            "host_os": config.host_os,
        },
        "machine": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "executable": sys.executable,
            "cwd": str(Path.cwd()),
            "runtime": runtime_indicators,
            "cpu": cpu,
            "memory": memory,
            "disk": disk,
            "process_count": overview.get("process_count"),
            "main_computer_process_count": overview.get("main_computer_process_count"),
            "connection_count": overview.get("connection_count"),
        },
        "ports": port_probes,
        "dependencies": dependencies,
        "services": services,
        "service_order": ["runtime", "supervisor", "app", "worker", "slh", "seh", "ollama", "gitea", "blockchain", "executor"],
        "network_topology": network_topology,
        "network_order": network_topology.get("network_order", list(_CONTROL_PANEL_NETWORK_ORDER)),
        "networks": network_topology.get("networks", []),
        "task": {
            "overview": overview,
            "server": server_status,
            "hardware": hardware,
            "processes": task_snapshot.get("processes", []) if isinstance(task_snapshot, dict) else [],
            "connections": task_snapshot.get("connections", []) if isinstance(task_snapshot, dict) else [],
        },
        "activity": activity_snapshot,
    }



def _control_panel_sse_write(self, event: str, data: dict[str, object]) -> bool:
    payload = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, sort_keys=True)}\n\n".encode("utf-8")
    try:
        self.wfile.write(payload)
        self.wfile.flush()
        return True
    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError) as exc:
        self.server.signal("client-disconnected", path=self.path, error=exc)
        return False


def _system_sanity_report_path(repo_root: Path) -> Path:
    return repo_root / "diagnostics_output_viewport" / "system_sanity" / "deep_sanity_report.json"


def _system_sanity_command(repo_root: Path, report_path: Path) -> list[str]:
    script = Path(__file__).resolve().parent.parent / "tools" / "deep_sanity_check.py"
    return [
        sys.executable,
        str(script),
        "--repo-root",
        str(repo_root),
        "--json-out",
        str(report_path),
        "--no-fail-exit",
    ]


def _summarize_system_sanity_report(report: dict[str, object], report_path: Path, returncode: int | None) -> dict[str, object]:
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    findings = report.get("findings") if isinstance(report.get("findings"), list) else []
    environment = report.get("environment") if isinstance(report.get("environment"), dict) else {}
    machine = report.get("machine_environments") if isinstance(report.get("machine_environments"), dict) else {}
    return {
        "ok": True,
        "returncode": returncode,
        "overall_status": report.get("overall_status") or "UNKNOWN",
        "summary": summary,
        "finding_count": len(findings),
        "repo_root": environment.get("repo_root") or "",
        "report_path": str(report_path),
        "active_non_current_environment_count": machine.get("active_non_current_environment_count", 0),
        "active_coolify_root_count": machine.get("active_coolify_root_count", 0),
        "active_onlyoffice_root_count": machine.get("active_onlyoffice_root_count", 0),
        "unattributed_project_container_count": machine.get("unattributed_project_container_count", 0),
    }


def _handle_control_panel_system_sanity_stream(self) -> None:
    if not _hard_halt_client_is_local(self):
        self.server.signal(
            "api-control-panel-system-sanity-rejected",
            reason="non-local-client",
            client=self.client_address[0] if self.client_address else "",
        )
        self._send_json(
            {"ok": False, "error": "System sanity streaming is only available to local viewport clients."},
            HTTPStatus.FORBIDDEN,
        )
        return

    repo_root = self.server.debug_root.resolve()
    report_path = _system_sanity_report_path(repo_root)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    command = _system_sanity_command(repo_root, report_path)

    try:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError) as exc:
        self.server.signal("client-disconnected", path=self.path, error=exc)
        return

    self.server.signal("api-control-panel-system-sanity-start", repo_root=repo_root)
    if not _control_panel_sse_write(
        self,
        "start",
        {
            "ok": True,
            "message": "Starting Main Computer deep system sanity check.",
            "repo_root": str(repo_root),
            "report_path": str(report_path),
            "command": " ".join(command),
        },
    ):
        return

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"

    process: subprocess.Popen[str] | None = None
    try:
        process = subprocess.Popen(
            command,
            cwd=str(repo_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        if process.stdout is not None:
            for raw_line in process.stdout:
                line = raw_line.rstrip("\r\n")
                if not line:
                    continue
                if not _control_panel_sse_write(self, "line", {"line": line}):
                    try:
                        process.terminate()
                    except Exception:
                        pass
                    return

        returncode = process.wait()
        if not report_path.exists():
            _control_panel_sse_write(
                self,
                "failed",
                {
                    "ok": False,
                    "message": "System sanity check finished without writing its JSON report.",
                    "returncode": returncode,
                    "report_path": str(report_path),
                },
            )
            return

        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("system sanity report was not a JSON object")

        _control_panel_sse_write(self, "summary", _summarize_system_sanity_report(report, report_path, returncode))
        for finding in report.get("findings", []) if isinstance(report.get("findings"), list) else []:
            if isinstance(finding, dict):
                if not _control_panel_sse_write(self, "finding", finding):
                    return
        _control_panel_sse_write(
            self,
            "done",
            {
                "ok": True,
                "returncode": returncode,
                "overall_status": report.get("overall_status") or "UNKNOWN",
                "report_path": str(report_path),
            },
        )
        self.server.signal(
            "api-control-panel-system-sanity-complete",
            returncode=returncode,
            overall_status=report.get("overall_status"),
            findings=len(report.get("findings", []) if isinstance(report.get("findings"), list) else []),
        )
    except Exception as exc:
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except Exception:
                pass
        self.server.signal("api-control-panel-system-sanity-error", error=exc)
        _control_panel_sse_write(self, "failed", {"ok": False, "message": str(exc)})



def _handle_main_computer_authenticator(self, method: str, route_path: str) -> None:
    """Viewport's own localhost-bound backend for per-user identities.

    Uses exactly the same API implementation as the resident host SLH local
    service, but executes in the interactive application's user context.
    """
    if not _hard_halt_client_is_local(self):
        self._send_json({'error': {'code': 'LOCAL_TRANSPORT_ONLY'}}, HTTPStatus.FORBIDDEN)
        return
    # Do not make this endpoint callable by a remote website via Origin requests.
    origin = self.headers.get('Origin')
    if origin:
        parsed = urlsplit(origin)
        host = (self.headers.get('Host') or '').lower()
        if parsed.scheme not in ('http', 'https') or parsed.netloc.lower() != host:
            self._send_json({'error': {'code': 'CROSS_ORIGIN_DENIED'}}, HTTPStatus.FORBIDDEN)
            return
    if method == 'POST':
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size < 0 or size > 8192:
                self._send_json({'error': {'code': 'BODY_TOO_LARGE'}}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                return
            if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
                self._send_json({'error': {'code': 'JSON_REQUIRED'}}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
                return
            body = json.loads(self.rfile.read(size)) if size else {}
        except (ValueError, UnicodeDecodeError):
            self._send_json({'error': {'code': 'INVALID_REQUEST'}}, HTTPStatus.BAD_REQUEST)
            return
    else:
        body = {}
    endpoint = '/v1/local/authenticator' + route_path[len('/api/local/authenticator'):]
    code, result = LocalAuthenticatorAPI().call(method, endpoint, body, loopback=True)
    self._send_json(result, HTTPStatus(code))


# Canonical application routes now use the four visually accepted, source-verified
# semantic implementations. Incumbent application source is retained for rollback.
# Resolve all three existing application route prefixes so aliases cannot silently
# continue serving the former shell.
_SEMANTIC_CANONICAL_APPLICATIONS = {
    "calculator": "calculator",
    "file-explorer": "file-manager",
    "task-manager": "task-manager",
    "code-editor": "code-editor",
    "chat-console": "chat-console",
    "wallet": "wallet",
    "document": "document",
    "terminal": "terminal",
    "onlyoffice": "onlyoffice",
    "email": "email",
    "worker": "worker",
    "revision-control": "revision-control",
    "web-studio": "web-studio",
}
from main_computer.mcel_navigation_contract import TASK_MANAGER_VIEW_TABS

_SEMANTIC_TASK_TABS = TASK_MANAGER_VIEW_TABS


def _semantic_canonical_route(path: str) -> tuple[str, str | None] | None:
    parts = [part for part in urlsplit(path).path.rstrip("/").split("/") if part]
    if len(parts) < 2 or parts[0] not in {"applications", "apps", "app"}:
        return None
    semantic = _SEMANTIC_CANONICAL_APPLICATIONS.get(parts[1])
    if semantic is None:
        return None
    if len(parts) == 2:
        return semantic, None
    if semantic == "revision-control" and len(parts) == 3:
        from main_computer.mcel_navigation_contract import REVISION_CONTROL_VIEWS
        return (semantic, parts[2]) if parts[2] in REVISION_CONTROL_VIEWS[1:] else None
    if semantic == "task-manager" and len(parts) == 3 and parts[2] in _SEMANTIC_TASK_TABS:
        return semantic, _SEMANTIC_TASK_TABS[parts[2]]
    return None


def _is_mcel_native_shell_child(self) -> bool:
    """Native app content inside our same-origin shell, even after JS rewrites its URL.

    Explicit child query supports direct inspection and non-browser acceptance.
    Browsers also mark same-origin iframe navigations; this protects children
    whose original routers intentionally replace URL query strings or move
    between app routes without retaining the query parameter.
    """
    query = parse_qs(urlsplit(self.path).query)
    if query.get("mcel-shell-child") == ["1"]:
        return True
    headers = getattr(self, "headers", {})
    return (headers.get("Sec-Fetch-Dest", "").lower() == "iframe" and
            headers.get("Sec-Fetch-Site", "").lower() == "same-origin")


def _legacy_app_child_html() -> str:
    """Keep legacy app behavior, but don't duplicate the host-owned launcher."""
    # The native header is removed from layout; main becomes the first grid
    # item. A zero-height first grid row would clip every legacy app child.
    # Give that one remaining row the full iframe height instead.
    child_css = ('<style id="mcel-native-child-chrome">'
                 '.viewport>header,.launcher{display:none!important;}'
                 '.viewport{height:100dvh;min-height:0;grid-template-rows:minmax(0,1fr)!important;}'
                 'body[data-has-app-taskbar="true"] main{padding-left:16px!important;}'
                 '</style>')
    if '</head>' not in APPLICATIONS_INDEX_HTML:
        raise RuntimeError('Legacy application child HTML is missing its head')
    return APPLICATIONS_INDEX_HTML.replace('</head>', child_css + '</head>', 1)


def dispatch_get(self) -> None:
    from main_computer.revision_service.cutover import handle_retired
    if handle_retired(self):return
    route_path = urlsplit(self.path).path
    if route_path == "/api/applications/browser/frame":
        from main_computer.mcel_backend_browser_route import handle_browser_get
        handle_browser_get(self)
        return
    if route_path != "/api/activity/snapshot":
        self.server.signal("http-request", method="GET", path=route_path if route_path == "/api/applications/onlyoffice/file" else self.path)
    if route_path.startswith("/api/local/authenticator/"):
        _handle_main_computer_authenticator(self, "GET", route_path)
        return
    if route_path == HARD_HALT_PATH:
        self.server.signal("api-hard-halt-method-rejected", method="GET")
        _send_hard_halt_method_not_allowed(self)
        return
    if route_path == SYSTEM_SHUTDOWN_PATH:
        self.server.signal("api-system-shutdown-method-rejected", method="GET")
        _send_system_shutdown_method_not_allowed(self)
        return
    if route_path == "/api/control-panel/supervisor/status":
        _handle_supervisor_status_get(self)
        return
    if route_path == "/api/control-panel/system-sanity/stream":
        _handle_control_panel_system_sanity_stream(self)
        return
    if route_path == "/api/control-panel/level-4-diagnostic":
        _handle_control_panel_level4_diagnostic(self)
        return
    if route_path == "/api/control-panel/level-1-telemetry":
        _handle_control_panel_level1_telemetry(self)
        return
    if route_path == "/api/applications/slh/identities":
        # This is identity metadata, not an authorization or signing endpoint.
        # Guard the browser-facing proxy against remote callers, DNS rebinding,
        # and cross-origin reads before contacting the loopback LMS-SLH API.
        host = (self.headers.get("Host") or "").strip().lower()
        origin = (self.headers.get("Origin") or "").strip().lower()
        fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if (not _hard_halt_client_is_local(self) or
                not re.fullmatch(r"(?:127\.0\.0\.1|localhost):[0-9]{1,5}", host) or
                (origin and origin != "http://" + host) or
                fetch_site not in ("", "same-origin", "none")):
            self._send_json({"ok": False, "error": "LMS-SLH identities are local-only."},
                            HTTPStatus.FORBIDDEN)
            return
        if urlsplit(self.path).query:
            self._send_json({"ok": False, "error": "Unexpected identity query."},
                            HTTPStatus.BAD_REQUEST)
            return
        from main_computer.mcel_slh_application import observe_lms_slh_identities
        self._send_json(observe_lms_slh_identities())
        return
    if route_path == "/api/applications/slh/observe":
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "SLH observation is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_slh_application import observe_slh
        from main_computer.mcel_slh_worker_bridge import validate_admin_bearer, WorkerBridgeError
        query = parse_qs(urlsplit(self.path).query)
        if set(query) != {"view"} or len(query["view"]) != 1 or query["view"][0] not in {"overview", "workers"}:
            self._send_json({"ok": False, "error": "Invalid SLH observation view."}, HTTPStatus.BAD_REQUEST)
            return
        token = ""
        if query["view"][0] == "workers":
            authorization = self.headers.get("Authorization", "")
            if authorization:
                try:
                    if not authorization.startswith("Bearer "):
                        raise WorkerBridgeError("ADMIN_SESSION_REQUIRED", 401)
                    token = validate_admin_bearer(authorization[7:])
                except WorkerBridgeError:
                    self._send_json({"ok": False, "error": "Invalid administrator session."}, HTTPStatus.UNAUTHORIZED)
                    return
        self._send_json(observe_slh(query["view"][0], admin_token=token))
        return
    if route_path == "/applications/mcel-semantic-wallet":
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Wallet application is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_wallet_application import render_wallet_page
        try:
            page = render_wallet_page()
        except (OSError, ValueError) as exc:
            self.server.signal("mcel-wallet-render-failed", error=str(exc))
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, "Wallet semantic application unavailable")
            return
        self._send_text(page, "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-worker":
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Worker semantic preview is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_worker_application import render_worker_page
        self._send_text(render_worker_page(), "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-shell":
        # Isolated, local-only MCEL parent-shell candidate. No route promotion.
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Semantic shell preview is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
        self._send_text(render_applications_shell_candidate(), "text/html; charset=utf-8")
        return
    # Explicit opt-in, route-faithful shell continuity preview.  Canonical
    # applications without this flag retain their accepted standalone hosts.
    # Children mount the plain canonical route, so preview rendering cannot
    # recurse into itself.  Never expose this diagnostic preview remotely.
    if parse_qs(urlsplit(self.path).query).get("mcel-shell-preview") == ["1"]:
        target = _application_route_target(route_path)
        if target is not None:
            if not _hard_halt_client_is_local(self):
                self._send_json({"ok": False, "error": "Shell route preview is local-only."}, HTTPStatus.FORBIDDEN)
                return
            from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
            self._send_text(render_applications_shell_candidate(route_preview=True), "text/html; charset=utf-8")
            return
    # Canonical parent-shell promotion: application URLs retain the host-owned
    # launcher. An explicit child flag renders the already-accepted native
    # implementation inside the iframe, preventing recursive shell mounting.
    # Candidate and explicit opt-in preview routes above remain independent.
    if route_path == "/applications" or (
        route_path.startswith("/applications/") and
        _application_route_target(route_path) is not None
    ):
        if not _is_mcel_native_shell_child(self):
            if not _hard_halt_client_is_local(self):
                self._send_json({"ok": False, "error": "MCEL application shell is local-only."}, HTTPStatus.FORBIDDEN)
                return
            from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
            self._send_text(render_applications_shell_candidate(canonical_promoted=True), "text/html; charset=utf-8")
            return
    if route_path == "/applications/browser" or route_path.startswith("/applications/browser/"):
        from main_computer.mcel_backend_browser_route import browser_request_authorized
        if not browser_request_authorized(self, write=False):
            self._send_json({"ok": False, "error": "Browser application is local-only"}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_browser_host import render_browser_page
        self._send_text(render_browser_page(), "text/html; charset=utf-8")
        return
    # Native SLH application: the shared shell now owns its launcher.
    # This block is reached only for the canonical native iframe child.
    if route_path in {"/applications/slh", "/applications/slh/local",
                      "/applications/slh/workers", "/applications/slh/local/workers",
                      "/applications/slh/network", "/applications/slh/network/workers",
                      "/applications/slh/remote-seh"}:
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "SLH application is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_slh_application import ROUTES, SlhApplicationError, render_slh_page
        try:
            page = render_slh_page(ROUTES[route_path])
        except SlhApplicationError as exc:
            # A broken semantic source must not terminate an HTTP request with
            # an empty response. No SLH startup or configuration is attempted.
            self.server.signal("mcel-slh-render-failed", path=route_path, error=str(exc))
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, "SLH semantic application unavailable")
            return
        self._send_text(page, "text/html; charset=utf-8")
        return
    # Promotion is a route replacement, not a second embedded panel in the
    # incumbent SPA. Keep the local-only authority boundary of the accepted
    # semantic routes and leave their opt-in URLs available for diagnosis.
    promoted = _semantic_canonical_route(route_path)
    if promoted is not None:
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Semantic applications are local-only."}, HTTPStatus.FORBIDDEN)
            return
        name, initial_view = promoted
        if name == "calculator":
            from main_computer.mcel_calculator_expanded_host import render_expanded_page
            page = render_expanded_page(promoted=True)
        elif name == "chat-console":
            from main_computer.mcel_chat_console_host import render_chat_console_page
            page = render_chat_console_page(promoted=True)
        elif name == "wallet":
            from main_computer.mcel_wallet_application import render_wallet_page
            page = render_wallet_page()
        elif name == "terminal":
            from main_computer.mcel_terminal_application import render_terminal_page
            page = render_terminal_page()
        elif name == "document":
            from main_computer.mcel_document_candidate_host import render_document_candidate
            page = render_document_candidate()
        elif name == "email":
            from main_computer.mcel_email_application import render_email_page
            page = render_email_page()
        elif name == "onlyoffice":
            from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
            page = render_onlyoffice_page()
        elif name == "web-studio":
            from main_computer.mcel_web_studio_application import render_web_studio_page
            page = render_web_studio_page()
        elif name == "revision-control":
            from main_computer.mcel_revision_control_application import render_revision_control_page
            page = render_revision_control_page(initial_view=initial_view)
        elif name == "worker":
            from main_computer.mcel_worker_application import render_worker_page
            page = render_worker_page(canonical=True)
        else:
            from main_computer.mcel_semantic_other_apps_host import render_semantic_page
            page = render_semantic_page(name, promoted=True, initial_view=initial_view)
        self.server.signal("route-mcel-canonical", path=route_path, app=name)
        self._send_text(page, "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-code-editor":
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Semantic applications are local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_semantic_other_apps_host import render_semantic_page
        self._send_text(render_semantic_page("code-editor", promoted=True), "text/html; charset=utf-8")
        return
    if route_path in (
        "/applications/mcel-semantic-file-manager",
        "/applications/mcel-semantic-task-manager",
    ):
        # Opt-in, local-only semantic workbench candidates. Production apps untouched.
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Semantic workbench is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_semantic_other_apps_host import render_semantic_page
        name = route_path.removeprefix("/applications/mcel-semantic-")
        self._send_text(render_semantic_page(name), "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-document":
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Semantic Document Editor is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_document_candidate_host import render_document_candidate
        self._send_text(render_document_candidate(), "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-chat-console":
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Semantic Chat Console is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_chat_console_host import render_chat_console_page
        self._send_text(render_chat_console_page(), "text/html; charset=utf-8")
        return
    if route_path == "/api/applications/task/authority/session":
        from main_computer.task_http_authority import issue
        issue(self)
        return
    if route_path == "/applications/mcel-semantic-task-manager-generated-p3":
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "P3 candidate is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_semantic_generated_host import render_p3_generated_page
        self._send_text(render_p3_generated_page(), "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-task-monitor-generated":
        # P1 pure composition proof, protected by the same local-only boundary.
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "P1 semantic proof is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_semantic_generated_host import render_generated_page
        self._send_text(render_generated_page(), "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-calculator-expanded":
        # Compatibility URL: same canonical Calculator, no alternate presentation.
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Semantic Calculator is local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_calculator_expanded_host import render_expanded_page
        self._send_text(render_expanded_page(promoted=True), "text/html; charset=utf-8")
        return
    if route_path == "/applications/mcel-semantic-calculator-candidate":
        self.send_error(HTTPStatus.GONE, "Calculator candidate retired")
        return
    if (
        route_path.startswith("/applications/mcel-packages/")
        or route_path == "/applications/scripts/mcel-application-package-catalog.js"
    ):
        self._handle_mcel_generated_asset()
        return
    if route_path.startswith("/applications/vendor/"):
        self._handle_applications_vendor_asset()
        return
    if route_path == "/api/applications/onlyoffice/file":
        self._handle_onlyoffice_file_get()
        return
    if route_path == "/api/applications/astrometric/status":
        self._handle_astrometric_status()
        return
    if route_path == "/api/applications/astrometric/diagnostics":
        self._handle_astrometric_diagnostics()
        return
    if route_path == "/api/applications/astrometric/frame.jpg":
        self._handle_astrometric_frame()
        return
    if route_path == "/api/applications/astrometric/stream.mjpg":
        self._handle_astrometric_stream()
        return
    if self.path in {"/", "/index.html", "/text"}:
        self.server.signal("route-text-console", path=self.path)
        self._send_text(TEXT_INDEX_HTML, "text/html; charset=utf-8")
        return
    if self.path in {"/graphical", "/widgets"}:
        self.server.signal("route-graphical-test", path=self.path)
        self._send_text(GRAPHICAL_INDEX_HTML, "text/html; charset=utf-8")
        return
    if self.path in {"/debug/text", "/text-debug"}:
        self.server.signal("route-debug-text", path=self.path)
        self._send_text(DEBUG_TEXT_INDEX_HTML, "text/html; charset=utf-8")
        return
    if self.path in {"/debug/graphical", "/graphical-debug", "/debug"}:
        self.server.signal("route-debug-graphical", path=self.path)
        self._send_text(DEBUG_GRAPHICAL_INDEX_HTML, "text/html; charset=utf-8")
        return
    if self.path in {"/energy", "/energy-credits"}:
        self.server.signal("route-energy-credits", path=self.path)
        self._send_text(ENERGY_INDEX_HTML, "text/html; charset=utf-8")
        return
    if _is_website_builder_application_route(self.path):
        self.server.signal(
            "route-applications-website-builder",
            path=self.path,
            app="website-builder",
            site_id=_website_builder_route_site_id(self.path) or "",
        )
        native_child = _is_mcel_native_shell_child(self)
        self._send_text(_legacy_app_child_html() if native_child else APPLICATIONS_INDEX_HTML,
                        "text/html; charset=utf-8")
        return
    application_target = _application_route_target(self.path)
    if application_target is not None:
        self.server.signal("route-applications", path=self.path, app=application_target)
        native_child = _is_mcel_native_shell_child(self)
        self._send_text(_legacy_app_child_html() if native_child else APPLICATIONS_INDEX_HTML,
                        "text/html; charset=utf-8")
        return
    if self.path in {"/revisions", "/revision", "/revision-control"}:
        self.server.signal("route-revision-control", path=self.path)
        self._send_text(REVISION_INDEX_HTML, "text/html; charset=utf-8")
        return
    if self.path == "/api/applications/aider/context":
        self._handle_aider_context_status()
        return
    if self.path == "/api/applications/aider/jobs":
        self._handle_aider_jobs_status()
        return
    if route_path == "/api/applications/deployment/controllers":
        self._handle_deployment_controllers()
        return
    if route_path in {"/api/applications/web-studio/projects", "/api/applications/web-studio/projects/open", "/api/applications/web-studio/projects/runtime", "/api/applications/web-studio/projects/publishing", "/api/applications/web-studio/projects/assets"}:
        from main_computer.web_studio_project_routes import handle_web_studio_projects
        handle_web_studio_projects(self, "GET")
        return
    if route_path == "/api/applications/websites/sites":
        self._handle_websites_sites()
        return
    if route_path == "/api/applications/websites/site":
        self._handle_websites_site_read()
        return
    if route_path.startswith("/api/sites/") and route_path.endswith("/blog/install-assumptions"):
        self._handle_blog_install_assumptions()
        return
    route_path = urlsplit(self.path).path
    if route_path == "/api/path-mounts":
        self._handle_path_mounts()
        return
    if route_path == "/api/executor/status":
        self._handle_executor_status()
        return
    if route_path == "/api/executor/uploads":
        self._handle_executor_uploads_list()
        return
    if route_path.startswith("/api/executor/artifacts/"):
        self._handle_executor_artifact_get()
        return
    if route_path == "/api/applications/ai-control/prompts":
        self.server.signal("api-applications-ai-control-prompts")
        self._send_json(ai_control_prompt_catalog(self.server.debug_root))
        return
    if route_path == "/api/applications/ai-control/profiles":
        self.server.signal("api-applications-ai-control-profiles")
        self._send_json(ai_control_profile_catalog(self.server.debug_root))
        return
    if route_path == "/api/applications/ai-control/calls":
        self.server.signal("api-applications-ai-control-calls")
        self._send_json(ai_control_calls_snapshot(self.server.debug_root))
        return
    if route_path == "/api/activity/snapshot":
        self.server.signal("api-activity-snapshot")
        self._send_json(self.server.activity.snapshot(self.server))
        return
    if route_path == "/api/activity/events":
        query = parse_qs(urlsplit(self.path).query)
        filter_id = str(query.get("filter", ["live"])[0] or "live")
        try:
            limit = int(query.get("limit", ["120"])[0])
        except (TypeError, ValueError):
            limit = 120
        self.server.signal("api-activity-events", filter=filter_id, limit=limit)
        self._send_json({"ok": True, "events": self.server.activity.events(limit=limit, filter_id=filter_id)})
        return
    if route_path == "/api/control-panel/status":
        self.server.signal("api-control-panel-status")
        self._send_json(_control_panel_status(self))
        return
    if route_path == "/api/applications/conductor/status":
        self._handle_conductor_status()
        return
    if route_path == "/api/activity/meta-model":
        self.server.signal("api-activity-meta-model")
        self._send_json({"ok": True, "meta_model": self.server.activity.meta_model(self.server)})
        return
    if self.path == "/api/projects":
        projects = [
            {
                "name": project.name,
                "path": str(project.path),
                "markers": list(project.markers),
                "child_count": project.child_count,
                "file_count": project.file_count,
            }
            for project in self.server.computer.catalog.list_projects()
        ]
        self.server.signal(
            "api-projects",
            count=len(projects),
            provider=self.server.provider_name,
            model=self.server.config.model,
            patch_level=self.server.config.patch_level,
        )
        self._send_json(
            {
                "workspace": str(self.server.config.workspace),
                "provider": self.server.provider_name,
                "model": self.server.config.model,
                "patch_level": self.server.config.patch_level,
                "ollama_timeout_s": self.server.config.ollama_timeout_s,
                "runtime_bridge": _runtime_bridge_status(self.server.debug_root),
                "count": len(projects),
                "projects": projects,
            }
        )
        return
    if self.path == "/api/workspace-timestamp":
        timestamp = self._workspace_timestamp()
        self.server.signal(
            "api-workspace-timestamp",
            latest_mtime_iso=timestamp["latest_mtime_iso"],
            latest_path=timestamp["latest_path"],
            patch_level=timestamp["patch_level"],
        )
        self._send_json(timestamp)
        return
    if self.path == "/api/ollama-debug/status":
        self.server.signal("api-ollama-debug-status", active=self.server.ollama_debug_active)
        self._send_json(self._debug_status())
        return
    if self.path == "/api/activity/ollama-ps":
        self._handle_activity_ollama_ps()
        return
    if self.path == "/api/debug-assets":
        self.server.signal("api-debug-assets-list")
        self._send_json(
            {
                "assets": self._list_debug_assets(),
                "root": str(self.server.debug_assets_root),
                "history": self.server.debug_asset_revisions.status(),
            }
        )
        return
    if self.path == "/api/debug-assets/history":
        self.server.signal("api-debug-assets-history")
        self._send_json(self.server.debug_asset_revisions.status())
        return
    if route_path == "/api/energy/networks/status":
        self._handle_energy_networks_status()
        return
    if self.path == "/api/energy/status":
        self.server.signal("api-energy-status")
        self._send_json(self.server.energy_ledger.status())
        return
    if self.path == "/api/hub/config":
        self._handle_hub_config_status()
        return
    if urlsplit(self.path).path == "/api/applications/chat-console/ai/capacity":
        self._handle_chat_console_ai_capacity()
        return
    if urlsplit(self.path).path == "/api/applications/chat-console/ai/run-result":
        self._handle_chat_console_ai_run_result()
        return
    if urlsplit(self.path).path.startswith("/api/applications/chat-console/attachments/"):
        self._handle_chat_console_attachment_get()
        return
    if self.path == "/api/energy/chain/status":
        self.server.signal("api-energy-chain-status")
        self._send_json(self.server.energy_chain.status())
        return
    if self.path == "/api/bridge/governance":
        self.server.signal("api-bridge-governance")
        self._send_json(bridge_governance_status())
        return
    if self.path == "/api/xlag/contract/status":
        self.server.signal("api-xlag-contract-status")
        self._send_json(xlag_contract_status(self.server.config))
        return
    if route_path == "/api/xlag/dev/faucet":
        self.server.signal("api-xlag-dev-faucet-status")
        self._send_json(xlag_dev_faucet_status(self.server.config, self.server.energy_chain))
        return
    if route_path == "/api/applications/worker/wallet-funding/config":
        self._handle_worker_wallet_funding_config()
        return
    if route_path == "/api/applications/wallet/agent-credit-grants":
        self._handle_wallet_agent_credit_grants_load()
        return
    if route_path == "/api/applications/wallet/dns-control":
        self._handle_wallet_dns_control_profiles_load()
        return
    if route_path == "/api/applications/worker/network-session":
        self._handle_worker_network_session_load()
        return
    if route_path == "/api/applications/worker/mcel-observation":
        self._handle_worker_mcel_observation()
        return
    if route_path == "/api/applications/worker/runtime-status":
        self._handle_worker_runtime_status()
        return
    if route_path == "/api/applications/worker/settings":
        self._handle_worker_settings_load()
        return
    if route_path == "/api/applications/game/tactical-ai/status":
        self._handle_tactical_ai_status()
        return
    if urlsplit(self.path).path == "/api/applications/game-editor/asset/read":
        self._handle_game_asset_read()
        return
    if urlsplit(self.path).path == "/api/applications/git/project/secrets-filter/stream":
        self._handle_git_project_secrets_filter_stream()
        return
    if urlsplit(self.path).path == "/api/applications/git/project/commit/stream":
        self._handle_git_project_commit_stream()
        return
    if route_path == "/api/mcel/diagnostics/events":
        self._handle_mcel_diagnostics_events_get()
        return
    if route_path == "/api/mcel/diagnostics/summary":
        self._handle_mcel_diagnostics_summary_get()
        return
    if self.path == "/api/revisions/status":
        self.server.signal("api-revisions-status")
        self._send_json(self.server.revisions.status())
        return
    self.server.signal("route-not-found", method="GET", path=self.path)
    self.send_error(HTTPStatus.NOT_FOUND)

def _chat_console_native_execution_allowed(self) -> bool:
    """Do not expose notebook native execution outside the local semantic host.

    The canonical Chat Console page is local-only; its native execution API
    must maintain the same boundary, including same-origin browser requests.
    This is a transport boundary, not a general-purpose user permission token.
    """
    if not _hard_halt_client_is_local(self):
        self._send_json({"ok": False, "error": "Chat Console execution is local-only."}, HTTPStatus.FORBIDDEN)
        return False
    origin = (self.headers.get("Origin") or "").strip()
    if origin:
        parsed = urlsplit(origin)
        host = (self.headers.get("Host") or "").strip().lower()
        if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() != host or parsed.username or parsed.password:
            self._send_json({"ok": False, "error": "Chat Console cross-origin execution denied."}, HTTPStatus.FORBIDDEN)
            return False
    return True


def dispatch_post(self) -> None:
    from main_computer.revision_service.cutover import handle_retired
    if handle_retired(self):return
    if urlsplit(self.path).path == "/api/applications/worker/enrollment":
        from main_computer.mcel_worker_enrollment import handle_worker_enrollment
        handle_worker_enrollment(self)
        return
    if urlsplit(self.path).path == "/api/applications/browser/control":
        from main_computer.mcel_backend_browser_route import handle_browser_post
        handle_browser_post(self)
        return
    # mcel.slh.target-tabs.v2: strictly local bridge, read-only remote TLS probe.
    if urlsplit(self.path).path == "/api/applications/slh/seh/deployment":
        from main_computer.mcel_slh_seh_deployment_route import handle_seh_deployment
        handle_seh_deployment(self)
        return
    if urlsplit(self.path).path == "/api/applications/slh/seh/lifecycle":
        from main_computer.mcel_slh_seh_lifecycle_route import handle_seh_lifecycle
        handle_seh_lifecycle(self)
        return
    if urlsplit(self.path).path == "/api/applications/slh/remote-seh/connect":
        from main_computer.mcel_slh_remote_seh_route import handle_remote_seh_connect
        handle_remote_seh_connect(self)
        return
    if urlsplit(self.path).path == "/api/applications/slh/software-authenticator":
        from main_computer.mcel_slh_software_authenticator_route import handle_software_authenticator
        handle_software_authenticator(self)
        return
    if urlsplit(self.path).path == "/api/applications/wallet/backend":
        from main_computer.mcel_wallet_backend import handle
        handle(self)
        return
    if urlsplit(self.path).path == "/api/applications/wallet/portfolio":
        from main_computer.mcel_wallet_route import handle_wallet_portfolio
        handle_wallet_portfolio(self)
        return
    if urlsplit(self.path).path == "/api/applications/wallet/org":
        from main_computer.mcel_wallet_route import handle_wallet_org
        handle_wallet_org(self)
        return
    if urlsplit(self.path).path == "/api/applications/slh/identity-notebook":
        from main_computer.mcel_slh_identity_notebook_route import handle_identity_notebook
        handle_identity_notebook(self)
        return
    if urlsplit(self.path).path == "/api/applications/slh/network/connect":
        from main_computer.mcel_slh_network_route import handle_network_slh_connect
        handle_network_slh_connect(self)
        return
    if urlsplit(self.path).path == "/api/applications/slh/network/inspect":
        from main_computer.mcel_slh_network_route import handle_network_slh_inspect
        handle_network_slh_inspect(self)
        return
    self.server.signal("http-request", method="POST", path=self.path)
    route_path = urlsplit(self.path).path
    if route_path in {
        "/api/applications/chat-console/cell/evaluate",
        "/api/applications/chat-console/rag-assisted-thinking/evaluate",
    } and not _chat_console_native_execution_allowed(self):
        return
    if route_path.startswith("/api/local/authenticator/"):
        _handle_main_computer_authenticator(self, "POST", route_path)
        return
    if route_path == "/api/applications/slh/setup/action":
        from main_computer.mcel_slh_first_run import SlhFirstRunController, FirstRunError
        # Consequential machine-local operations must not be accessible by
        # cross-site forms, DNS rebinding, a remote client or an iframe origin.
        host = (self.headers.get("Host") or "").strip().lower()
        origin = (self.headers.get("Origin") or "").strip().lower()
        if (not _hard_halt_client_is_local(self) or
                not __import__("re").fullmatch(r"(?:127\.0\.0\.1|localhost):[0-9]{1,5}", host) or
                origin != "http://" + host or
                self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json" or
                (self.headers.get("Sec-Fetch-Site", "").lower() not in ("", "same-origin"))):
            self._send_json({"ok": False, "error": "SLH local setup origin denied."}, HTTPStatus.FORBIDDEN)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 4096:
                raise FirstRunError("INVALID_SETUP_REQUEST")
            payload = self._read_json()
            if not isinstance(payload, dict) or set(payload) != {"action", "arguments"}:
                raise FirstRunError("INVALID_SETUP_REQUEST")
            action = payload["action"]
            if (not isinstance(action, str) or
                    self.headers.get("X-MCEL-SLH-Operation") != action):
                raise FirstRunError("INVALID_SETUP_REQUEST")
            authorization = self.headers.get('Authorization', '')
            token = authorization[7:] if authorization.startswith('Bearer ') else ''
            result = SlhFirstRunController().execute(action, payload["arguments"], token=token)
        except FirstRunError as exc:
            self._send_json({"ok": False, "error": exc.code}, exc.status)
            return
        except (TypeError, ValueError, UnicodeError):
            self._send_json({"ok": False, "error": "Invalid SLH setup request."}, HTTPStatus.BAD_REQUEST)
            return
        self._send_json(result)
        return
    if route_path == "/api/applications/slh/worker/rename":
        from main_computer.mcel_slh_worker_bridge import (
            OrganizationWorkerClient, WorkerBridgeError, validate_admin_bearer,
        )
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "SLH worker mutation is local-only."}, HTTPStatus.FORBIDDEN)
            return
        # A JSON POST with an explicit same-origin Origin and non-simple
        # operation header prevents cross-site form/CSRF requests.
        origin = (self.headers.get("Origin") or "").strip()
        target = (self.headers.get("Host") or "").lower()
        if (origin != "http://" + target or
                self.headers.get("X-MCEL-SLH-Operation") != "rename" or
                self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json"):
            self._send_json({"ok": False, "error": "SLH cross-origin mutation denied."}, HTTPStatus.FORBIDDEN)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 2048:
                raise WorkerBridgeError("INVALID_REQUEST", 400)
            authorization = self.headers.get("Authorization", "")
            if not authorization.startswith("Bearer "):
                raise WorkerBridgeError("ADMIN_SESSION_REQUIRED", 401)
            token = validate_admin_bearer(authorization[7:])
            payload = self._read_json()
            if set(payload) != {"device_id", "label"}:
                raise WorkerBridgeError("INVALID_REQUEST", 400)
            result = OrganizationWorkerClient().rename(token, payload["device_id"], payload["label"])
        except WorkerBridgeError as exc:
            self._send_json({"ok": False, "error": exc.code}, exc.status)
            return
        except (TypeError, ValueError, UnicodeError):
            self._send_json({"ok": False, "error": "Invalid SLH mutation body."}, HTTPStatus.BAD_REQUEST)
            return
        self._send_json(result)
        return
    if route_path == HARD_HALT_PATH:
        _handle_hard_halt_post(self)
        return
    if route_path == SYSTEM_SHUTDOWN_PATH:
        _handle_system_shutdown_post(self)
        return
    if route_path == "/api/control-panel/supervisor/action":
        _handle_supervisor_action_post(self)
        return
    if route_path == "/api/executor/ai":
        self._handle_executor_ai()
        return
    if route_path == "/api/executor/run":
        self._handle_executor_run()
        return
    if route_path == "/api/executor/uploads":
        self._handle_executor_upload_create()
        return
    if route_path == "/api/applications/astrometric/action":
        self._handle_astrometric_action()
        return
    if route_path == "/api/applications/astrometric/camera":
        self._handle_astrometric_camera()
        return
    if self.path == "/api/activity/event":
        body = self._read_json()
        event = self.server.activity.record(**body)
        self.server.signal("api-activity-event", source=event.get("source"), kind=event.get("kind"))
        self._send_json({"ok": True, "event": event})
        return
    if self.path == "/api/activity/filter":
        body = self._read_json()
        activity_filter = self.server.activity.register_filter(body)
        self.server.signal("api-activity-filter", filter=activity_filter.get("id"))
        self._send_json({"ok": True, "filter": activity_filter})
        return
    if self.path == "/api/chat":
        self._handle_chat()
        return
    if self.path == "/api/diagnostics":
        self._handle_diagnostics()
        return
    if self.path == "/api/applications/terminal/run":
        self._handle_terminal_run()
        return
    if self.path == "/api/applications/terminal/suggest":
        self._handle_terminal_suggest()
        return
    if route_path == "/api/applications/ai-control/prompts/override":
        try:
            body = self._read_json()
        except (json.JSONDecodeError, ValueError) as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        result = ai_control_save_prompt_override(
            self.server.debug_root,
            prompt_id=str(body.get("id") or body.get("prompt_id") or ""),
            content=body.get("content") if "content" in body else None,
            reset=bool(body.get("reset")),
        )
        status = HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST
        self.server.signal("api-applications-ai-control-prompt-override", prompt_id=body.get("id") or body.get("prompt_id"), reset=bool(body.get("reset")))
        self._send_json(result, status)
        return
    if route_path == "/api/applications/ai-control/profiles/action":
        try:
            body = self._read_json()
        except (json.JSONDecodeError, ValueError) as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
            return
        result = ai_control_handle_profile_action(self.server.debug_root, body)
        status = HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST
        self.server.signal("api-applications-ai-control-profile-action", action=body.get("action"))
        self._send_json(result, status)
        return
    if route_path == "/api/applications/email":
        from main_computer.mcel_email_route import handle_email
        handle_email(self)
        return
    if route_path == "/api/applications/deployment/controller/save":
        self._handle_deployment_controller_save()
        return
    if route_path == "/api/applications/website-builder/chat/apply-rag-proposal":
        self._handle_website_builder_rag_apply()
        return
    if route_path in {"/api/applications/website-builder/chat", "/api/applications/website-builder/chat/edit"}:
        self._handle_website_builder_chat_edit()
        return
    if route_path in {"/api/applications/web-studio/projects/ai/propose", "/api/applications/web-studio/projects/create", "/api/applications/web-studio/projects/save", "/api/applications/web-studio/projects/archive", "/api/applications/web-studio/projects/preview", "/api/applications/web-studio/projects/preview/release", "/api/applications/web-studio/projects/runtime", "/api/applications/web-studio/projects/publishing"}:
        from main_computer.web_studio_project_routes import handle_web_studio_projects
        handle_web_studio_projects(self, "POST")
        return
    if route_path == "/api/applications/websites/site/create":
        self._handle_websites_site_create()
        return
    if route_path == "/api/applications/websites/site/save":
        self._handle_websites_site_save()
        return
    if route_path == "/api/applications/websites/site/archive":
        self._handle_websites_site_archive()
        return
    if route_path == "/api/applications/websites/site/git":
        self._handle_websites_site_git()
        return
    if route_path == "/api/applications/websites/site/publish-target":
        self._handle_websites_site_publish_target()
        return
    if route_path == "/api/applications/websites/site/publish":
        self._handle_websites_site_publish()
        return
    if route_path.startswith("/api/sites/") and route_path.endswith("/blog/intent"):
        self._handle_blog_intent()
        return
    if route_path.startswith("/api/sites/") and "/blog/layers/" in route_path and route_path.endswith("/install"):
        self._handle_blog_layer_install()
        return
    if self.path == "/api/applications/calculator/mathics/prepare":
        self._handle_calculator_mathics_prepare()
        return
    if self.path == "/api/applications/calculator/mathics/evaluate":
        self._handle_calculator_mathics_evaluate()
        return
    if self.path == "/api/applications/calculator/mathics/ask":
        self._handle_calculator_mathics_ask()
        return
    if self.path == "/api/applications/calculator/qa":
        self._handle_calculator_qa()
        return
    if self.path == "/api/applications/chat-console/cell/evaluate":
        self._handle_chat_console_cell_evaluate()
        return
    if self.path == "/api/applications/chat-console/rag-assisted-thinking/evaluate":
        self._handle_chat_console_rag_assisted_thinking_evaluate()
        return
    if self.path == "/api/applications/chat-console/ai/stop":
        self._handle_chat_console_ai_stop()
        return
    if route_path == "/api/applications/chat-console/ai/remote-overflow/assess":
        self._handle_chat_console_remote_overflow_assess()
        return
    if route_path == "/api/applications/chat-console/ai/remote-overflow/hub-readiness":
        self._handle_chat_console_remote_overflow_hub_readiness()
        return
    if route_path == "/api/applications/chat-console/ai/remote-overflow/requester-authorize":
        self._handle_chat_console_requester_authorize()
        return
    if route_path == "/api/applications/chat-console/ai/remote-overflow/requester-verify":
        self._handle_chat_console_requester_guard_verify()
        return
    if route_path == "/api/applications/chat-console/ai/remote-overflow/hub-submit":
        self._handle_chat_console_remote_overflow_hub_submit()
        return
    if route_path == "/api/applications/chat-console/ai/remote-overflow/mock-submit":
        self._handle_chat_console_remote_overflow_mock_submit()
        return
    if self.path == "/api/applications/chat-console/shared-variables/export":
        self._handle_chat_console_shared_variables_export()
        return
    if self.path == "/api/applications/chat-console/attachments":
        self._handle_chat_console_attachment_upload()
        return
    if route_path == "/api/applications/conductor/action":
        self._handle_conductor_action()
        return
    if route_path == "/api/applications/conductor/run-due":
        self._handle_conductor_run_due()
        return
    if self.path == "/api/applications/task/overview":
        self._handle_task_overview()
        return
    if route_path in {"/api/applications/task/action",
                      "/api/applications/task/schedule/create",
                      "/api/applications/task/schedule/delete",
                      "/api/applications/task/schedule/run",
                      "/api/applications/task/ai"}:
        from main_computer.task_http_authority import require
        if not require(self):
            return
    if self.path == "/api/applications/task/schedule/run":
        self._handle_task_schedule_run()
        return
    if self.path == "/api/applications/task/action":
        self._handle_task_action()
        return
    if self.path == "/api/applications/task/schedules":
        self._handle_task_schedules()
        return
    if self.path == "/api/applications/task/schedule/create":
        self._handle_task_schedule_create()
        return
    if self.path == "/api/applications/task/schedule/delete":
        self._handle_task_schedule_delete()
        return
    if self.path == "/api/applications/task/ai":
        self._handle_task_ai()
        return
    if self.path == "/api/applications/worker/settings":
        self._handle_worker_settings_save()
        return
    if route_path == "/api/applications/wallet/agent-credit-grants":
        self._handle_wallet_agent_credit_grant_create()
        return
    if route_path == "/api/applications/wallet/dns-control":
        self._handle_wallet_dns_control_profile_save()
        return
    if self.path == "/api/applications/worker/network-session":
        self._handle_worker_network_session_select()
        return
    if self.path == "/api/applications/worker/work-now":
        self._handle_worker_network_work_now()
        return
    if self.path == "/api/applications/worker/runtime-sync":
        self._handle_worker_runtime_sync()
        return
    if self.path == "/api/applications/worker/offer-sync":
        self._handle_worker_offer_sync()
        return
    if self.path == "/api/applications/worker/hub-health":
        self._handle_worker_hub_health()
        return
    if self.path == "/api/applications/worker/multisession-key/request":
        self._handle_worker_multisession_key_request()
        return
    if self.path == "/api/applications/worker/multisession-key/revoke":
        self._handle_worker_multisession_key_revoke()
        return
    if self.path == "/api/applications/worker/multisession-keys/load":
        self._handle_worker_multisession_keys_load()
        return
    if self.path == "/api/applications/worker/wallet-balance":
        self._handle_worker_wallet_balance()
        return
    if self.path == "/api/applications/worker/wallet-funding/balance":
        self._handle_worker_wallet_funding_balance()
        return
    if self.path == "/api/applications/worker/wallet-funding/complete":
        self._handle_worker_wallet_funding_complete()
        return
    if self.path == "/api/applications/git/status":
        self._handle_git_status()
        return
    if self.path == "/api/applications/git/projects":
        self._handle_git_projects()
        return
    if self.path == "/api/applications/git/project/add":
        self._handle_git_project_add()
        return
    if self.path == "/api/applications/git/project/select":
        self._handle_git_project_select()
        return
    if self.path == "/api/applications/git/project/archive":
        self._handle_git_project_archive()
        return
    if self.path == "/api/applications/git/project/restore":
        self._handle_git_project_restore()
        return
    if self.path == "/api/applications/git/project/lock":
        self._handle_git_project_lock()
        return
    if self.path == "/api/applications/git/project/unlock":
        self._handle_git_project_unlock()
        return
    if self.path == "/api/applications/git/project/inspect":
        self._handle_git_project_inspect()
        return
    if self.path == "/api/applications/git/project/archive-files/status":
        self._handle_git_project_archive_files_status()
        return
    if self.path == "/api/applications/git/project/archive-files":
        self._handle_git_project_archive_files()
        return
    if self.path == "/api/applications/git/project/action/run":
        self._handle_git_project_action_run()
        return
    if self.path == "/api/applications/git/project/gitignore/save":
        self._handle_git_project_gitignore_save()
        return
    if self.path == "/api/applications/git/project/commit/start":
        self._handle_git_project_commit_start()
        return
    if self.path == "/api/applications/git/project/commit/cancel":
        self._handle_git_project_commit_cancel()
        return
    if self.path == "/api/applications/git/patches":
        self._handle_git_patches()
        return
    if self.path == "/api/applications/git/patch/read":
        self._handle_git_patch_read()
        return
    if self.path == "/api/applications/git/patch/apply":
        self._handle_git_patch_apply()
        return
    if self.path == "/api/applications/git/dry-run/read":
        self._handle_git_dry_run_read()
        return
    if self.path == "/api/applications/git/shims":
        self._handle_git_shims()
        return
    if self.path == "/api/applications/git/shim/read":
        self._handle_git_shim_read()
        return
    if self.path == "/api/applications/git/shim/run":
        self._handle_git_shim_run()
        return
    if self.path == "/api/applications/git/shim/delete":
        self._handle_git_shim_delete()
        return
    if self.path == "/api/applications/git/shim/ordination":
        self._handle_git_shim_ordination()
        return
    if self.path == "/api/applications/git/console/extract":
        self._handle_git_console_extract()
        return
    if self.path == "/api/applications/git/console/run":
        self._handle_git_console_run()
        return
    if self.path == "/api/applications/git/control/plan":
        self._handle_git_control_plan()
        return
    if self.path == "/api/applications/git/ai-shim":
        self._handle_git_ai_shim()
        return
    if self.path == "/api/applications/git/server/status":
        self._handle_git_server_status()
        return
    if self.path == "/api/applications/git/server/operation/status":
        self._handle_git_operation_status()
        return
    if self.path == "/api/applications/git/server/operation/cancel":
        self._handle_git_operation_cancel()
        return
    if self.path == "/api/applications/git/server/action":
        self._handle_git_server_action()
        return
    if self.path == "/api/applications/git/server/target-prefunk":
        self._handle_git_server_target_prefunk()
        return
    if self.path == "/api/applications/git/server/remote/configure":
        self._handle_git_server_remote_configure()
        return
    if self.path == "/api/applications/git/server/setup-local":
        self._handle_git_server_setup_local()
        return
    if self.path == "/api/applications/git/server/push-local":
        self._handle_git_server_push_local()
        return
    if self.path == "/api/applications/git/server/external/remote":
        self._handle_git_server_external_remote()
        return
    if self.path == "/api/applications/git/server/mirror/plan":
        self._handle_git_server_mirror_plan()
        return
    if self.path == "/api/applications/git/server/mirror/setup":
        self._handle_git_server_mirror_setup()
        return
    if self.path == "/api/applications/editor/repository/resolve":
        self._handle_editor_repository_resolve()
        return
    if self.path == "/api/applications/editor/files":
        self._handle_editor_files()
        return
    if self.path == "/api/applications/editor/read":
        self._handle_editor_read()
        return
    if self.path == "/api/applications/editor/project/manifest":
        self._handle_editor_project_manifest()
        return
    if self.path == "/api/applications/editor/project/file/save":
        self._handle_editor_project_file_save()
        return
    if self.path == "/api/applications/editor/project/transaction/prepare":
        self._handle_editor_project_transaction_prepare()
        return
    if self.path == "/api/applications/editor/project/transaction/apply":
        self._handle_editor_project_transaction_apply()
        return
    if self.path == "/api/applications/file-explorer/roots":
        self._handle_file_explorer_roots()
        return
    if self.path == "/api/applications/file-explorer/list":
        self._handle_file_explorer_list()
        return
    if self.path == "/api/applications/file-explorer/code-address":
        self._handle_file_explorer_code_address()
        return
    if self.path == "/api/applications/file-explorer/read":
        self._handle_file_explorer_read()
        return
    if self.path == "/api/applications/file-explorer/search":
        self._handle_file_explorer_search()
        return
    if self.path == "/api/applications/docs/files":
        self._handle_docs_files()
        return
    if self.path == "/api/applications/docs/read":
        self._handle_docs_read()
        return
    if route_path in ("/api/applications/docs/candidate-draft/read", "/api/applications/docs/candidate-draft/write"):
        if not _hard_halt_client_is_local(self):
            self._send_json({"ok": False, "error": "Document drafts are local-only."}, HTTPStatus.FORBIDDEN)
            return
        from main_computer.mcel_document_candidate_drafts import handle_candidate_draft
        handle_candidate_draft(self, write=route_path.endswith("/write"))
        return
    if self.path == "/api/applications/docs/draft/read":
        self._handle_docs_draft_read()
        return
    if self.path == "/api/applications/docs/draft/write":
        self._handle_docs_draft_write()
        return
    if self.path == "/api/applications/docs/draft/delete":
        self._handle_docs_draft_delete()
        return
    if self.path == "/api/applications/docs/ai":
        self._handle_docs_ai()
        return
    if self.path == "/api/applications/docs/export/pdf":
        self._handle_docs_export_pdf()
        return
    if self.path == "/api/applications/docs/export/pdf-vector":
        self._handle_docs_export_pdf_vector()
        return
    if self.path == "/api/applications/docs/export/pdf-smoke":
        self._handle_docs_export_pdf_smoke()
        return
    if self.path == "/api/applications/docs/export/pdf-raster-smoke":
        self._handle_docs_export_pdf_raster_smoke()
        return
    if self.path == "/api/applications/docs/export/pdf-vector-fit-smoke":
        self._handle_docs_export_pdf_vector_fit_smoke()
        return
    if route_path == "/api/mcel/diagnostics/events":
        self._handle_mcel_diagnostics_event_post()
        return
    if route_path == "/api/applications/mcel/annotations/read":
        self._handle_mcel_annotations_read()
        return
    if route_path == "/api/applications/mcel/annotations/save":
        self._handle_mcel_annotations_save()
        return
    if route_path == "/api/applications/mcel/annotations/delete":
        self._handle_mcel_annotations_delete()
        return
    if self.path == "/api/applications/component-docs/manifest":
        self._handle_component_docs_manifest()
        return
    if self.path == "/api/applications/component-docs/read":
        self._handle_component_docs_read()
        return
    if self.path == "/api/applications/component-docs/viewport-config":
        self._handle_component_docs_viewport_config()
        return
    if route_path == "/api/applications/onlyoffice/status":
        self._handle_onlyoffice_status()
        return
    if route_path == "/api/applications/onlyoffice/status":
        self._handle_onlyoffice_status()
        return
    if route_path == "/api/applications/onlyoffice/files":
        self._handle_onlyoffice_files()
        return
    if route_path == "/api/applications/onlyoffice/import-file":
        self._handle_onlyoffice_import_file()
        return
    if route_path == "/api/applications/onlyoffice/upload":
        self._handle_onlyoffice_upload()
        return
    if route_path == "/api/applications/onlyoffice/create":
        self._handle_onlyoffice_create()
        return
    if route_path == "/api/applications/onlyoffice/program":
        self._handle_onlyoffice_program()
        return
    if route_path == "/api/applications/onlyoffice/import-chat-variables":
        self._handle_onlyoffice_import_chat_variables()
        return
    if route_path == "/api/applications/onlyoffice/config":
        self._handle_onlyoffice_config()
        return
    if route_path == "/api/applications/onlyoffice/callback":
        self._handle_onlyoffice_callback()
        return
    if route_path == "/api/applications/onlyoffice/force-save":
        self._handle_onlyoffice_force_save()
        return
    if self.path.startswith("/api/applications/game/tactical-ai/"):
        self._handle_tactical_ai_post()
        return
    if self.path.startswith("/api/applications/game-editor/"):
        self._handle_game_editor_post()
        return
    if self.path == "/api/applications/editor/aider/status":
        self._handle_editor_aider_status()
        return
    if self.path == "/api/applications/aider/prepare":
        self._handle_aider_prepare()
        return
    if self.path == "/api/applications/aider/run":
        self._handle_aider_run()
        return
    if self.path == "/api/applications/aider/context/archive":
        self._handle_aider_context_archive()
        return
    if self.path == "/api/applications/aider/context/load":
        self._handle_aider_context_load()
        return
    if self.path == "/api/applications/aider/context/reset":
        self._handle_aider_context_reset()
        return
    if self.path == "/api/ollama-debug/session":
        self._handle_ollama_debug_session()
        return
    if self.path == "/api/ollama-debug/chat":
        self._handle_ollama_debug_chat()
        return
    if self.path == "/api/ollama-debug/read":
        self._handle_ollama_debug_read()
        return
    if self.path == "/api/ollama-debug/write":
        self._handle_ollama_debug_write()
        return
    if self.path == "/api/ollama-debug/revise":
        self._handle_ollama_debug_revise()
        return
    if self.path == "/api/debug-assets/write":
        self._handle_debug_asset_write()
        return
    if self.path == "/api/debug-assets/read":
        self._handle_debug_asset_read()
        return
    if self.path == "/api/debug-assets/delete":
        self._handle_debug_asset_delete()
        return
    if self.path == "/api/debug-assets/history/snapshot":
        self._handle_debug_asset_snapshot()
        return
    if self.path == "/api/debug-assets/history/restore":
        self._handle_debug_asset_restore()
        return
    if self.path == "/api/debug-assets/reset":
        self._handle_debug_asset_reset()
        return
    if self.path == "/api/revisions/snapshot":
        self._handle_revision_snapshot()
        return
    if self.path == "/api/revisions/diff":
        self._handle_revision_diff()
        return
    if self.path == "/api/revisions/restore":
        self._handle_revision_restore()
        return
    if self.path == "/api/revisions/restore-system":
        self._handle_revision_restore_system()
        return
    if self.path == "/api/xlag/dev/faucet":
        try:
            self.server.signal("api-xlag-dev-faucet")
            payload = self._read_json()
            self._send_json(
                xlag_dev_faucet(
                    self.server.config,
                    self.server.energy_chain,
                    payload,
                    remote_addr=self.client_address[0] if self.client_address else None,
                )
            )
        except DevFaucetError as exc:
            self._send_json({"ok": False, "error": str(exc)}, HTTPStatus(exc.status))
        return
    if self.path == "/api/energy/nodes/register":
        self._handle_energy_register_node()
        return
    if self.path == "/api/energy/credits/issue":
        self._handle_energy_issue()
        return
    if self.path == "/api/energy/credits/spend":
        self._handle_energy_spend()
        return
    if self.path == "/api/hub/config":
        self._handle_hub_config_save()
        return
    else:
        self.server.signal("route-not-found", method="POST", path=self.path)
        self.send_error(HTTPStatus.NOT_FOUND)
        return
