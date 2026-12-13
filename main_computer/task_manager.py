from __future__ import annotations

import json
import hashlib
import threading
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from main_computer.system_telemetry import SystemTelemetry
from main_computer.heartbeat import HEARTBEAT_PID_FILENAME, HeartbeatConfig, ensure_heartbeat_service, status_payload

try:
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None

SERVER_ACTIONS = {"server_status", "server_shutdown", "server_start", "server_restart"}
PROCESS_ACTIONS = {"terminate_pid", "kill_pid"}
POWERSHELL_JSON_TIMEOUT_SECONDS = 1.5
# Win32_Process CIM enumeration is substantially slower than connection checks.
POWERSHELL_PROCESS_TIMEOUT_SECONDS = 5.0


def _env_int(name: str) -> int | None:
    value = os.environ.get(name, "").strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


class TaskManagerService:
    """Local operations control deck for Main Computer.

    The service is intentionally conservative. It surfaces process state,
    connection state, server lifecycle controls, schedule planning, and
    AI-ready operational briefs without pretending to be a full OS supervisor.
    """

    def __init__(self, repo_root: Path, *, default_port: int = 8765, control_root: Path | None = None,
                 isolated_server_executor=None) -> None:
        # Test-only dependency injection. Never selected by HTTP input, environment,
        # or production configuration. The caller must supply an isolated control
        # root and a non-production port; otherwise refuse the executor entirely.
        if isolated_server_executor is not None:
            if not callable(isolated_server_executor) or int(default_port) == 8765 or control_root is None:
                raise ValueError('Isolated server executor requires explicit isolated root and port')
            if Path(control_root).resolve() == repo_root.resolve():
                raise ValueError('Isolated server executor cannot share repository control root')
        self._isolated_server_executor = isolated_server_executor
        self.repo_root = repo_root.resolve()
        self.default_port = default_port
        control_root_env = os.environ.get("MAIN_COMPUTER_CONTROL_ROOT", "").strip()
        # An explicitly injected test controller must not inherit the production
        # root from ambient environment configuration.
        self.control_root = (Path(control_root) if isolated_server_executor is not None else
                             (Path(control_root_env) if control_root_env else (control_root or self.repo_root))).expanduser().resolve()
        self.data_root = self.repo_root / "tools" / "task_manager"
        self.schedule_path = self.data_root / "schedules.json"
        self.manual_action_journal = self.data_root / "manual_schedule_requests.json"
        self.consequential_action_journal = self.data_root / "consequential_requests.json"
        self._schedule_lock = threading.RLock()
        self._schedule_action_receipts: dict[str, tuple[str, dict[str, Any]]] = {}
        self.control_script = self.repo_root / "control-main-computer.ps1"
        self.pid_file = self.control_root / ".main_computer_viewport.pid"
        self.heartbeat_pid_file = self.control_root / HEARTBEAT_PID_FILENAME
        env_port = None if isolated_server_executor is not None else _env_int("MAIN_COMPUTER_CONTROL_PORT")
        detected_port = self._detect_port() if isolated_server_executor is None and int(default_port) == 8765 else None
        self.port = int(default_port) if isolated_server_executor is not None else (env_port or detected_port or default_port)
        self.heartbeat_port = (self.port + 1 if isolated_server_executor is not None else
                               (_env_int("MAIN_COMPUTER_HEARTBEAT_PORT") or self.port + 1))

        self.telemetry: SystemTelemetry | None = None

    def start_telemetry(self) -> None:
        if self.telemetry is None:
            self.telemetry = SystemTelemetry({
                "processes": (60, self._collect_process_inventory),
                "connections": (120, self._collect_connection_inventory),
                "cpu": (30, self._collect_cpu),
                "gpu": (30, self._collect_gpu),
                "server": (60, self._collect_server),
            })
        self.telemetry.start()

    def stop_telemetry(self) -> None:
        if self.telemetry is not None:
            self.telemetry.stop()

    def _collect_process_inventory(self):
        diagnostic = {}
        rows = self._process_rows(query="", limit=sys.maxsize, include_all=True, diagnostic=diagnostic)
        if diagnostic.get("status") != "ok":
            raise RuntimeError("process inventory unavailable")
        return rows, diagnostic

    def _collect_connection_inventory(self):
        return self._connection_rows(relevant_pids=set(), limit=sys.maxsize, include_all=True, strict=True)

    def _collect_cpu(self):
        value = self._cpu_summary()
        if not value.get("available") or value.get("overall_percent") is None:
            raise RuntimeError("CPU telemetry unavailable")
        return value

    def _collect_gpu(self):
        value = self._gpu_summary()
        if not value.get("available"):
            raise RuntimeError("GPU telemetry unavailable")
        return value

    def _collect_server(self):
        values, _ = self.telemetry.read()
        processes = (values["processes"] or ([], {}))[0]
        return self._server_summary(processes=processes, connections=values["connections"] or [])

    def _cached_monitoring(self, *, query, limit, include_all, include_connections):
        values, freshness = self.telemetry.read()
        inventory, diagnostic = values["processes"] or ([], {"status": "source-unavailable"})
        q = str(query or "").strip().lower()
        processes = [row for row in inventory
                     if (not q or q in row["name"].lower() or q in row["cmdline"].lower() or q in str(row["pid"]))
                     and (include_all or row.get("is_main_computer") or self.repo_root.name.lower() in row["cmdline"].lower())]
        matching_count = len(processes)
        processes = processes[:limit]
        relevant_pids = {row["pid"] for row in processes if row.get("is_main_computer")}
        connections = [row for row in (values["connections"] or [])
                       if include_all or row.get("pid") in relevant_pids or str(row.get("local", "")).endswith(f":{self.port}")][:limit] if include_connections else []
        cpu = values["cpu"] or {"available": False, "overall_percent": None, "per_core": []}
        gpu = values["gpu"] or {"available": False, "overall_percent": None, "devices": []}
        times = [freshness[k]["collected_at"] for k in ("cpu", "gpu") if freshness[k]["collected_at"]]
        hardware = {"updated_at": min(times) if times else None, "cpu": cpu, "gpu": gpu,
                    "summary": self._hardware_summary_text(cpu=cpu, gpu=gpu)}
        producer = {**diagnostic, "matchingCount": matching_count, "servedCount": len(processes),
                    "boundedByFilter": not include_all or bool(q)}
        if freshness["processes"]["status"] != "current":
            producer["status"] = "source-unavailable"
        return processes, connections, values["server"] or {"running": None, "port": self.port}, hardware, producer, freshness

    def capabilities(self) -> dict[str, Any]:
        return {
            "process_listing": psutil is not None,
            "connection_watch": psutil is not None,
            "hardware_watch": psutil is not None,
            "gpu_watch": True,
            "server_control": True,
            "schedule_planning": True,
            "ai_brief": True,
        }

    def snapshot(
        self,
        *,
        query: str = "",
        limit: int = 24,
        include_all: bool = False,
        include_connections: bool = True,
        process_diagnostics: bool = False,
    ) -> dict[str, Any]:
        limit = max(5, min(100, int(limit)))
        producer_diagnostic: dict[str, Any] | None = {} if process_diagnostics else None
        freshness = None
        if self.telemetry is not None:
            processes, connections, server, hardware, producer, freshness = self._cached_monitoring(
                query=query, limit=limit, include_all=include_all, include_connections=include_connections)
            if producer_diagnostic is not None:
                producer_diagnostic.update(producer)
        else:
            # Standalone service consumers retain their explicit live observation contract.
            processes = self._process_rows(query=query, limit=limit, include_all=include_all,
                                           diagnostic=producer_diagnostic)
            relevant_pids = {row["pid"] for row in processes if row.get("is_main_computer")}
            connections = self._connection_rows(relevant_pids=relevant_pids, limit=limit, include_all=include_all) if include_connections else []
            server = self._server_summary(processes=processes, connections=connections)
            hardware = self._hardware_snapshot()
        schedules = self._schedules_with_revisions(self._read_schedules())
        overview = {
            "main_computer_process_count": sum(1 for row in processes if row.get("is_main_computer")),
            "process_count": len(processes),
            "connection_count": len(connections),
            "schedule_count": len(schedules),
            "cpu_percent": hardware["cpu"].get("overall_percent"),
            "gpu_percent": hardware["gpu"].get("overall_percent"),
            "watch_hint": "watch listeners, established sockets, CPU or GPU pressure, memory-heavy workers, and server lifecycle actions from one deck.",
        }
        result = {
            "ok": True,
            "repo_root": str(self.repo_root),
            "platform": sys.platform,
            "current_pid": os.getpid(),
            "overview": overview,
            "server": server,
            "processes": processes,
            "connections": connections,
            "hardware": hardware,
            "schedules": schedules,
            "capabilities": self.capabilities(),
        }
        # Opt-in diagnostics only. Do not change the default response shape. A
        # failed CIM command must not masquerade as an authoritative empty OS.
        if freshness is not None:
            result["freshness"] = freshness
        if producer_diagnostic is not None:
            result["_mcel_task_process_producer"] = producer_diagnostic
        return result

    def perform_action(
        self,
        *,
        action: str,
        pid: int | None = None,
        force: bool = False,
        confirm: bool = False,
        expected_created_at: str | None = None,
    ) -> dict[str, Any]:
        action = str(action or "").strip()
        if action not in SERVER_ACTIONS | PROCESS_ACTIONS:
            raise ValueError(f"Unsupported task action: {action}")
        if action == "server_status":
            snapshot = self.snapshot(limit=16, include_connections=True)
            return {
                "ok": True,
                "action": action,
                "message": "Latest observed server status." if self.telemetry is not None else "Server status refreshed.",
                "server": snapshot["server"],
                "snapshot": snapshot,
            }
        if action in PROCESS_ACTIONS:
            return self._process_action(action=action, pid=pid, confirm=confirm,
                                        expected_created_at=expected_created_at)
        return self._server_action(action=action, confirm=confirm)

    def perform_action_idempotent(self, *, request_id: str, action: str, pid: int | None = None,
                                  force: bool = False, confirm: bool = False,
                                  expected_created_at: str | None = None) -> dict[str, Any]:
        """Durable request identity for confirmed lifecycle/process actions.

        A reservation is written before dispatch. Crashes produce an explicit
        unknown outcome and never silently replay the effect.
        """
        if not confirm or action not in (SERVER_ACTIONS | PROCESS_ACTIONS) - {"server_status"}:
            raise ValueError("Idempotent dispatch requires an admitted confirmed action.")
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{12,96}", request_id):
            raise ValueError("Confirmed actions require a valid unique request ID.")
        key = hashlib.sha256(json.dumps({"action": action, "pid": pid,
                "expected_created_at": expected_created_at, "force": bool(force)},
                sort_keys=True).encode()).hexdigest()
        with self._schedule_lock:
            original = self.consequential_action_journal
            try:
                self.manual_action_journal = original
                known = self._read_manual_journal().get(request_id)
                if known:
                    if known["key"] != key:
                        raise ValueError("Request ID replay with a different action or target.")
                    return dict(known["receipt"])
                unknown = {"ok": False, "outcome": "unknown", "action": action,
                    "request_id": request_id, "message": "Outcome unverified; automatic replay refused."}
                self._store_manual_journal(request_id, key, unknown)
                receipt = self.perform_action(action=action, pid=pid,force=force,confirm=True,
                                               expected_created_at=expected_created_at)
                receipt["request_id"] = request_id
                receipt["outcome"] = "accepted-deferred" if receipt.get("deferred") else "command-returned"
                self._store_manual_journal(request_id, key, receipt)
                return receipt
            finally:
                self.manual_action_journal = original

    def list_schedules(self) -> dict[str, Any]:
        data = self._read_schedules()
        return {"ok": True, "schedules": self._schedules_with_revisions(data)}

    @staticmethod
    def _schedule_revision(item: dict[str, Any]) -> str:
        # Legacy entries have no revision. Derive one from the exact persisted record,
        # so clients cannot select a previously observed version after it changes.
        return hashlib.sha256(json.dumps({k: v for k, v in item.items() if k != "revision"},
                                         sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def _schedules_with_revisions(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return [{**item, "revision": self._schedule_revision(item)} for item in data.get("schedules", [])]

    def create_schedule(self, *, action: str, run_at: str, note: str = "", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        action = str(action or "").strip()
        if action not in SERVER_ACTIONS:
            raise ValueError("Task schedules support only declared server lifecycle actions.")
        run_at_text = str(run_at or "").strip()
        try:
            run_at_dt = datetime.fromisoformat(run_at_text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("run_at must be a valid offset-aware ISO-8601 instant.") from exc
        if run_at_dt.tzinfo is None or run_at_dt.utcoffset() is None:
            raise ValueError("run_at must contain an explicit UTC offset.")
        payload = {} if payload is None else payload
        if not isinstance(payload, dict) or len(json.dumps(payload)) > 4096:
            raise ValueError("Invalid bounded schedule payload.")
        if len(str(note)) > 1024:
            raise ValueError("Schedule note too long.")
        with self._schedule_lock:
            data = self._read_schedules()
            item = {
                "id": uuid.uuid4().hex[:12], "action": action,
                "run_at": run_at_dt.astimezone(timezone.utc).isoformat(),
                "note": str(note or ""), "payload": payload,
                "created_at": datetime.now(timezone.utc).isoformat(), "enabled": True,
            }
            data.setdefault("schedules", []).append(item)
            data["schedules"] = sorted(data["schedules"], key=lambda entry: entry.get("run_at", ""))
            self._write_schedules(data)
            return {"ok": True, "message": "Scheduled action recorded (not executed).",
                    "schedule": {**item, "revision": self._schedule_revision(item)},
                    "schedules": self._schedules_with_revisions(data)}

    def delete_schedule(self, *, schedule_id: str, expected_revision: str | None = None) -> dict[str, Any]:
        schedule_id = str(schedule_id or "").strip()
        if not schedule_id or not expected_revision:
            raise ValueError("Schedule ID and observed revision are required.")
        with self._schedule_lock:
            data = self._read_schedules()
            selected = next((v for v in data["schedules"] if v.get("id") == schedule_id), None)
            if not selected:
                raise ValueError("Unknown schedule ID.")
            if self._schedule_revision(selected) != expected_revision:
                raise ValueError("Schedule revision changed; deletion refused.")
            data["schedules"] = [v for v in data["schedules"] if v.get("id") != schedule_id]
            self._write_schedules(data)
            return {"ok": True, "message": "Scheduled action deleted.",
                    "schedules": self._schedules_with_revisions(data)}

    def run_recorded_schedule(self, *, schedule_id: str, expected_revision: str,
                              expected_action: str, request_id: str, confirm: bool) -> dict[str, Any]:
        """Manually invoke the current recorded action, not a scheduler run."""
        if not confirm:
            raise ValueError("Manual recorded action requires confirmation.")
        if not isinstance(request_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{12,96}", request_id):
            raise ValueError("A unique request ID is required.")
        with self._schedule_lock:
            data = self._read_schedules()
            item = next((v for v in data["schedules"] if v.get("id") == schedule_id), None)
            if item is None or item.get("enabled") is not True:
                raise ValueError("Recorded action is unavailable or disabled.")
            revision = self._schedule_revision(item)
            if revision != expected_revision or item.get("action") != expected_action:
                raise ValueError("Recorded action changed; manual invocation refused.")
            action = item["action"]
            if action not in SERVER_ACTIONS:
                raise ValueError("Recorded action is not admitted.")
            request_key = f"{schedule_id}:{revision}:{action}"
            existing = self._schedule_action_receipts.get(request_id)
            if not existing:
                stored = self._read_manual_journal().get(request_id)
                if stored:
                    existing = (stored["key"], stored["receipt"])
            if existing:
                if existing[0] != request_key:
                    raise ValueError("Request ID replay with different target refused.")
                return dict(existing[1])
            # Commit an unknown-outcome record *before* dispatch. A process exit
            # or restart cannot cause an automatic duplicate execution on retry.
            unknown = {"ok": False, "outcome": "unknown", "request_id": request_id,
                       "message": "Dispatch outcome not independently known; do not replay automatically."}
            self._store_manual_journal(request_id, request_key, unknown)
            self._schedule_action_receipts[request_id] = (request_key, unknown)
            receipt = self.perform_action(action=action, confirm=True)
            result = {"ok": receipt.get("ok") is True, "action": action,
                      "schedule_id": schedule_id, "schedule_revision": revision,
                      "request_id": request_id, "manual_invocation": True,
                      "deferred": receipt.get("deferred") is True,
                      "outcome": "accepted-deferred" if receipt.get("deferred") else (
                         "command-returned" if receipt.get("ok") else "refused"),
                      "receipt": receipt}
            self._schedule_action_receipts[request_id] = (request_key, result)
            self._store_manual_journal(request_id, request_key, result)
            if len(self._schedule_action_receipts) > 512:
                self._schedule_action_receipts.pop(next(iter(self._schedule_action_receipts)))
            return result

    def _read_manual_journal(self) -> dict[str, dict[str, Any]]:
        if not self.manual_action_journal.exists():
            return {}
        try:
            data = json.loads(self.manual_action_journal.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError("Manual action journal unreadable; replay refused.") from exc
        if not isinstance(data, dict):
            raise ValueError("Manual action journal invalid; replay refused.")
        return data

    def _store_manual_journal(self, request_id: str, key: str, receipt: dict[str, Any]) -> None:
        data = self._read_manual_journal()
        data[request_id] = {"key": key, "receipt": receipt}
        # Deliberately bounded journal; the newest entries survive server restart.
        if len(data) > 2048:
            for old in list(data)[:len(data)-2048]:
                del data[old]
        self._atomic_json(self.manual_action_journal, data)

    def _atomic_json(self, path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, pending = tempfile.mkstemp(prefix=".mcel-task-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                json.dump(data, output, indent=2)
                output.flush()
                os.fsync(output.fileno())
            os.replace(pending, path)
        finally:
            if os.path.exists(pending):
                os.unlink(pending)

    def ai_brief(
        self,
        *,
        instruction: str,
        query: str = "",
        limit: int = 24,
        include_all: bool = False,
        include_connections: bool = True,
    ) -> dict[str, Any]:
        snapshot = self.snapshot(query=query, limit=limit, include_all=include_all, include_connections=include_connections)
        focused = {
            "overview": snapshot["overview"],
            "server": snapshot["server"],
            "hardware": snapshot["hardware"],
            "processes": snapshot["processes"][: min(12, len(snapshot["processes"]))],
            "connections": snapshot["connections"][: min(12, len(snapshot["connections"]))],
            "schedules": snapshot["schedules"],
        }
        prompt = (
            "You are assisting with the Main Computer task manager. "
            "Treat this as an operations and safety review. "
            "Focus on what should be watched, killed, restarted, scheduled, or left alone.\n\n"
            f"Operator instruction:\n{instruction}\n\n"
            f"Task manager snapshot:\n{json.dumps(focused, indent=2)}\n"
        )
        return {"ok": True, "prompt": prompt, "snapshot": snapshot}

    def _server_action(self, *, action: str, confirm: bool) -> dict[str, Any]:
        verb = action.replace("server_", "")
        plan = ['isolated-lab-only', verb] if self._isolated_server_executor is not None else self._server_command(verb)
        server = self._server_summary(
            processes=self._process_rows(query="", limit=16, include_all=True),
            connections=self._connection_rows(relevant_pids=set(), limit=16, include_all=True),
        )
        if not confirm:
            return {"ok": True, "planned": True, "action": action, "message": f"Planned {verb} for the Main Computer server.", "command": plan, "server": server}

        if self._isolated_server_executor is not None:
            # The callback is supplied only from trusted Python construction,
            # never through an HTTP body. It independently checks target ownership.
            result = self._isolated_server_executor(verb)
            if not isinstance(result, dict) or not isinstance(result.get('ok'), bool):
                raise ValueError('Isolated server controller returned an invalid receipt')
            return {'action': action, **result}

        if verb in {"shutdown", "restart"} and server.get("is_current_process"):
            self._launch_detached(self._deferred_server_command(verb))
            return {
                "ok": True,
                "deferred": True,
                "action": action,
                "message": f"Scheduled {verb} for the running Main Computer server.",
                "command": plan,
                "server": server,
            }

        if verb == "start" and not self.control_script.exists() and sys.platform != "win32":
            raise ValueError("Server start requires control-main-computer.ps1 or a platform-specific start hook.")

        completed = subprocess.run(plan, cwd=self.repo_root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        return {
            "ok": completed.returncode == 0,
            "action": action,
            "message": completed.stdout.strip() or completed.stderr.strip() or f"Server {verb} finished.",
            "command": plan,
            "exit_code": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "server": self.snapshot(limit=16, include_connections=True)["server"],
        }

    def _process_action(self, *, action: str, pid: int | None, confirm: bool,
                        expected_created_at: str | None = None) -> dict[str, Any]:
        if pid is None or pid <= 0:
            raise ValueError("A positive pid is required.")
        if not confirm:
            return {"ok": True, "planned": True, "action": action, "message": f"Planned {action} for pid {pid}.", "pid": pid}
        verified_created_at = None
        if expected_created_at is None or not isinstance(expected_created_at, str) or not expected_created_at:
            raise ValueError("Process generation is required for destructive actions.")
        if expected_created_at is not None:
            # Semantic operations require an OS-validated creation generation at
            # execution time. A PID alone can identify a different process later.
            if psutil is None or not expected_created_at:
                raise ValueError("Process generation verification unavailable.")
            try:
                observed = psutil.Process(pid)
                verified_created_at = self._format_epoch(observed.create_time())
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as exc:
                raise ValueError("Process generation unavailable before action.") from exc
            try:
                expected_time = datetime.fromisoformat(expected_created_at.replace("Z", "+00:00"))
                if expected_time.utcoffset() is None:
                    raise ValueError("Process generation must include a UTC offset.")
                expected_epoch = expected_time.timestamp()
            except (ValueError, OverflowError) as exc:
                raise ValueError("Invalid process generation timestamp.") from exc
            # Windows PowerShell ConvertTo-Json serializes CIM CreationDate in
            # whole milliseconds, whereas psutil exposes finer OS precision.
            # Compare at the *reported* precision without weakening PID+birth
            # verification to seconds or accepting arbitrary date strings.
            precise = re.search(r"\.\d{4,}(?:[+-]\d{2}:\d{2})?$", expected_created_at)
            max_delta = 0.000001 if precise else 0.002
            if not verified_created_at or abs(observed.create_time() - expected_epoch) > max_delta:
                raise ValueError("Process generation mismatch; action refused.")
            if not precise:
                # The verified receipt must use the generation precision that
                # the OS-backed producer actually supplied. The shared semantic
                # port compares it with the selected process identity exactly.
                verified_created_at = datetime.fromtimestamp(
                    expected_epoch, timezone.utc).isoformat(timespec="milliseconds")
        if action == "terminate_pid" and pid == os.getpid():
            self._launch_detached(self._deferred_kill_command(pid=pid, force=False))
            return {"ok": True, "deferred": True, "action": action, "message": f"Scheduled graceful termination for current pid {pid}.", "pid": pid, "verified_created_at": verified_created_at}
        if action == "kill_pid" and pid == os.getpid():
            self._launch_detached(self._deferred_kill_command(pid=pid, force=True))
            return {"ok": True, "deferred": True, "action": action, "message": f"Scheduled force kill for current pid {pid}.", "pid": pid, "verified_created_at": verified_created_at}
        if psutil is None:
            raise ValueError("psutil is required for generation-checked termination.")
        proc = observed if verified_created_at is not None else psutil.Process(pid)
        if action == "kill_pid":
            proc.kill()
        else:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        return {"ok": True, "action": action, "message": f"Process {pid} handled via {action}.",
                "pid": pid, **({"verified_created_at": verified_created_at} if verified_created_at else {})}

    def _control_script_args(self, verb: str) -> list[str]:
        return [
            verb,
            "--auto-allow",
            "-Port",
            str(self.port),
            "-HeartbeatPort",
            str(self.heartbeat_port),
            "-Workspace",
            str(self.repo_root),
            "-ControlRoot",
            str(self.control_root),
            "-PythonPath",
            sys.executable,
        ]

    def _server_command(self, verb: str) -> list[str]:
        if self.control_script.exists():
            legacy_args = self._control_script_args(verb)
            if sys.platform == "win32":
                return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.control_script), *legacy_args]
            return ["pwsh", "-NoProfile", "-File", str(self.control_script), *legacy_args]
        server = self._server_summary(
            processes=self._process_rows(query="", limit=16, include_all=True),
            connections=self._connection_rows(relevant_pids=set(), limit=16, include_all=True),
        )
        pid = server.get("pid")
        if verb == "status":
            return [sys.executable, "-c", f"print({json.dumps(server)})"]
        if verb == "shutdown" and pid:
            if sys.platform == "win32":
                return ["taskkill", "/PID", str(pid), "/T", "/F"]
            return ["kill", "-TERM", str(pid)]
        raise ValueError("Server lifecycle command requires control-main-computer.ps1 on this platform.")

    def _deferred_server_command(self, verb: str) -> list[str]:
        if self.control_script.exists() and sys.platform == "win32":
            script = json.dumps(str(self.control_script))
            args = " ".join(json.dumps(value) for value in self._control_script_args(verb))
            return [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                f"Start-Sleep -Seconds 1; & {script} {args}",
            ]
        server = self._server_summary(
            processes=self._process_rows(query="", limit=16, include_all=True),
            connections=self._connection_rows(relevant_pids=set(), limit=16, include_all=True),
        )
        pid = server.get("pid")
        if not pid:
            raise ValueError("Cannot schedule a deferred server action when no server pid is known.")
        return ["sh", "-lc", f"sleep 1; kill -TERM {int(pid)}"]

    def _deferred_kill_command(self, *, pid: int, force: bool) -> list[str]:
        if sys.platform == "win32":
            if force:
                return ["powershell", "-NoProfile", "-Command", f"Start-Sleep -Seconds 1; taskkill /PID {pid} /T /F"]
            return ["powershell", "-NoProfile", "-Command", f"Start-Sleep -Seconds 1; taskkill /PID {pid} /T"]
        return ["sh", "-lc", f"sleep 1; kill -{'KILL' if force else 'TERM'} {pid}"]

    def _launch_detached(self, command: list[str]) -> None:
        kwargs: dict[str, Any] = {
            "cwd": self.repo_root,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            flags = 0
            flags |= getattr(subprocess, "DETACHED_PROCESS", 0)
            flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            kwargs["creationflags"] = flags
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen(command, **kwargs)

    def _process_rows(self, *, query: str, limit: int, include_all: bool,
                      diagnostic: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if sys.platform == "win32":
            # CIM is the incumbent Windows producer. Its bounded subprocess may
            # time out, fail to launch, return invalid JSON, or return no matches.
            # Such a result must not be treated as proof that Windows has no
            # processes. Use a second, OS-backed producer when available.
            primary: dict[str, Any] = {}
            rows = self._powershell_process_rows(query=query, limit=limit,
                                                  include_all=include_all, diagnostic=primary)
            # Numeric process searches are also used to establish a specific
            # OS identity. A non-empty CIM answer might contain only unrelated
            # command lines mentioning that number, or a PID without a usable
            # generation. Neither proves the requested process identity.
            target = int(query.strip()) if str(query or '').strip().isdecimal() else None
            has_target_generation = target is None or any(
                item.get('pid') == target and item.get('created_at')
                for item in rows
            )
            if rows and has_target_generation:
                if diagnostic is not None:
                    diagnostic.update(primary)
                return rows
            if psutil is not None:
                backup: dict[str, Any] = {}
                fallback = self._psutil_process_rows(query=query, limit=limit,
                                                     include_all=include_all, diagnostic=backup)
                if diagnostic is not None:
                    # Record the source that actually supplied returned rows.
                    diagnostic.update(backup if fallback or not rows else primary)
                    diagnostic['primarySourceKind'] = primary.get('sourceKind', 'win32-cim-creation-date')
                    diagnostic['primaryStatus'] = primary.get('status', 'unknown')
                    diagnostic['primaryElapsedMs'] = primary.get('elapsedMs')
                    diagnostic['primaryMissingRequestedPid'] = bool(rows and target is not None and not has_target_generation)
                    diagnostic['fallbackStatus'] = backup.get('status', 'unknown')
                    diagnostic['fallbackUsed'] = True
                    if fallback:
                        diagnostic['sourceKind'] = 'psutil-create-time-fallback'
                return fallback if fallback else rows
            if diagnostic is not None:
                diagnostic.update(primary)
                diagnostic['fallbackUsed'] = False
                diagnostic['fallbackReason'] = 'psutil-unavailable'
            return rows
        return self._psutil_process_rows(query=query, limit=limit,
                                         include_all=include_all, diagnostic=diagnostic)

    def _psutil_process_rows(self, *, query: str, limit: int, include_all: bool,
                             diagnostic: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if diagnostic is not None:
            diagnostic.update(sourceKind='psutil-create-time', status='pending')
        if psutil is None:
            if diagnostic is not None:
                diagnostic['status'] = 'unavailable'
            return []
        query_text = str(query or "").strip().lower()
        rows: list[dict[str, Any]] = []
        discovered = 0
        try:
            for proc in psutil.process_iter(["pid", "name", "status", "cmdline", "memory_info", "create_time"]):
                try:
                    info = proc.info
                    pid = int(info.get("pid") or 0)
                    if pid <= 0:
                        continue
                    discovered += 1
                    name = str(info.get("name") or "")
                    cmdline = " ".join(info.get("cmdline") or [])
                    is_main = self._is_main_computer_process(name=name, cmdline=cmdline)
                    if query_text and query_text not in name.lower() and query_text not in cmdline.lower() and query_text not in str(pid):
                        continue
                    if not include_all and not is_main and self.repo_root.name.lower() not in cmdline.lower():
                        continue
                    memory_info = info.get("memory_info")
                    memory_rss = int(memory_info.rss) if memory_info is not None and getattr(memory_info, "rss", None) is not None else None
                    rows.append({
                        "pid": pid,
                        "name": name,
                        "status": str(info.get("status") or ""),
                        "cmdline": cmdline,
                        "command_preview": self._command_preview(cmdline),
                        "memory_rss": memory_rss,
                        "memory_human": self._human_bytes(memory_rss) if memory_rss is not None else "n/a",
                        "memory_availability": "present" if memory_rss is not None else "unavailable",
                        "status_availability": "present" if info.get("status") else "unavailable",
                        "is_main_computer": is_main,
                        "is_current_process": pid == os.getpid(),
                        "created_at": (datetime.fromtimestamp(
                            float(info.get("create_time")), tz=timezone.utc
                        ).isoformat(timespec="milliseconds")
                            if sys.platform == "win32" and info.get("create_time") is not None
                            else self._format_epoch(info.get("create_time"))),
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
        except (OSError, RuntimeError, ValueError) as exc:
            if diagnostic is not None:
                diagnostic.update(status='enumeration-error', reason=type(exc).__name__,
                                  discoveredCount=discovered, matchingCount=len(rows))
            # Partial enumeration must never be presented as authoritative.
            return []
        rows.sort(key=lambda item: (not item.get("is_main_computer"), -(item.get("memory_rss") or 0), item.get("pid") or 0))
        if diagnostic is not None:
            diagnostic.update(status='ok' if discovered else 'empty-psutil-result',
                              discoveredCount=discovered, matchingCount=len(rows),
                              servedCount=min(len(rows), limit),
                              boundedByFilter=not include_all or bool(query_text))
        return rows[:limit]

    def _connection_rows(self, *, relevant_pids: set[int], limit: int, include_all: bool, strict: bool = False) -> list[dict[str, Any]]:
        if psutil is None:
            if sys.platform == "win32":
                return self._powershell_connection_rows(relevant_pids=relevant_pids, limit=limit, include_all=include_all, strict=strict)
            if strict:
                raise RuntimeError("connection inventory unavailable")
            return []
        rows: list[dict[str, Any]] = []
        try:
            connections = psutil.net_connections(kind="inet")
        except Exception:
            if strict:
                raise
            return []
        for conn in connections:
            pid = getattr(conn, "pid", None)
            status = str(getattr(conn, "status", "") or "")
            laddr = getattr(conn, "laddr", None)
            local_port = getattr(laddr, "port", None)
            relevant = include_all or (pid in relevant_pids) or (local_port == self.port)
            if not relevant:
                continue
            if status not in {"LISTEN", "ESTABLISHED", "CLOSE_WAIT", "TIME_WAIT", "SYN_SENT", "SYN_RECV"}:
                continue
            rows.append(
                {
                    "pid": pid,
                    "process_name": self._process_name(pid),
                    "status": status,
                    "local": self._format_address(laddr),
                    "remote": self._format_address(getattr(conn, "raddr", None)),
                }
            )
        rows.sort(key=lambda item: (item.get("status") != "LISTEN", item.get("pid") or 0, item.get("local") or ""))
        return rows[:limit]

    def _hardware_snapshot(self) -> dict[str, Any]:
        cpu = self._cpu_summary()
        gpu = self._gpu_summary()
        return {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "cpu": cpu,
            "gpu": gpu,
            "summary": self._hardware_summary_text(cpu=cpu, gpu=gpu),
        }

    def _cpu_summary(self) -> dict[str, Any]:
        if psutil is None:
            return {
                "available": False,
                "message": "CPU telemetry requires psutil.",
                "overall_percent": None,
                "logical_cores": None,
                "physical_cores": None,
                "frequency_mhz": None,
                "max_frequency_mhz": None,
                "load_average": [],
                "per_core": [],
            }
        try:
            per_core_raw = psutil.cpu_percent(interval=0.05, percpu=True)
        except Exception:
            per_core_raw = []
        per_core: list[dict[str, Any]] = []
        utilization_values: list[float] = []
        for index, value in enumerate(per_core_raw if isinstance(per_core_raw, list) else []):
            try:
                percent = max(0.0, min(100.0, float(value)))
            except Exception:
                percent = 0.0
            percent = round(percent, 1)
            utilization_values.append(percent)
            per_core.append(
                {
                    "index": index,
                    "label": f"CPU {index}",
                    "percent": percent,
                }
            )
        overall_percent = round(sum(utilization_values) / len(utilization_values), 1) if utilization_values else None
        logical_cores = None
        physical_cores = None
        try:
            logical_cores = psutil.cpu_count(logical=True)
        except Exception:
            logical_cores = None
        try:
            physical_cores = psutil.cpu_count(logical=False)
        except Exception:
            physical_cores = None
        frequency_mhz = None
        max_frequency_mhz = None
        if hasattr(psutil, "cpu_freq"):
            try:
                frequency = psutil.cpu_freq()
            except Exception:
                frequency = None
            if frequency is not None:
                try:
                    frequency_mhz = round(float(getattr(frequency, "current", 0.0) or 0.0), 1)
                except Exception:
                    frequency_mhz = None
                try:
                    max_frequency_mhz = round(float(getattr(frequency, "max", 0.0) or 0.0), 1)
                except Exception:
                    max_frequency_mhz = None
        load_average: list[float] = []
        if hasattr(os, "getloadavg"):
            try:
                load_average = [round(float(value), 2) for value in os.getloadavg()]
            except Exception:
                load_average = []
        return {
            "available": True,
            "message": "CPU telemetry current.",
            "overall_percent": overall_percent,
            "logical_cores": logical_cores or len(per_core) or None,
            "physical_cores": physical_cores,
            "frequency_mhz": frequency_mhz,
            "max_frequency_mhz": max_frequency_mhz,
            "load_average": load_average,
            "per_core": per_core,
        }

    def _gpu_summary(self) -> dict[str, Any]:
        nvidia_summary = self._nvidia_smi_gpu_summary()
        if nvidia_summary is not None:
            return nvidia_summary
        return {
            "available": False,
            "message": "GPU telemetry unavailable on this host.",
            "overall_percent": None,
            "devices": [],
        }

    def _nvidia_smi_gpu_summary(self) -> dict[str, Any] | None:
        binary = shutil.which("nvidia-smi") or "nvidia-smi"
        command = [
            binary,
            "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
            "--format=csv,noheader,nounits",
        ]
        try:
            completed = subprocess.run(
                command,
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=2,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if completed.returncode != 0:
            return None
        lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
        devices: list[dict[str, Any]] = []
        utilization_values: list[float] = []
        for index, line in enumerate(lines):
            parts = [part.strip() for part in line.split(",")]
            if len(parts) < 5:
                continue
            name = parts[0]
            utilization_percent = self._parse_float(parts[1])
            memory_used_mb = self._parse_float(parts[2])
            memory_total_mb = self._parse_float(parts[3])
            temperature_c = self._parse_float(parts[4])
            if utilization_percent is not None:
                utilization_values.append(utilization_percent)
            devices.append(
                {
                    "index": index,
                    "name": name,
                    "utilization_percent": utilization_percent,
                    "memory_used_mb": memory_used_mb,
                    "memory_total_mb": memory_total_mb,
                    "temperature_c": temperature_c,
                }
            )
        if not devices:
            return {
                "available": False,
                "message": "No GPU rows were returned by nvidia-smi.",
                "overall_percent": None,
                "devices": [],
            }
        overall_percent = round(sum(utilization_values) / len(utilization_values), 1) if utilization_values else None
        return {
            "available": True,
            "message": "GPU telemetry current via nvidia-smi.",
            "overall_percent": overall_percent,
            "devices": devices,
        }

    def _hardware_summary_text(self, *, cpu: dict[str, Any], gpu: dict[str, Any]) -> str:
        cpu_percent = cpu.get("overall_percent")
        cpu_text = f"CPU {cpu_percent:.1f}%" if isinstance(cpu_percent, (int, float)) else "CPU unavailable"
        gpu_percent = gpu.get("overall_percent")
        if isinstance(gpu_percent, (int, float)):
            gpu_text = f"GPU {gpu_percent:.1f}%"
        elif gpu.get("available"):
            gpu_text = "GPU ready"
        else:
            gpu_text = "GPU unavailable"
        return f"{cpu_text} | {gpu_text}"

    def _parse_float(self, value: Any) -> float | None:
        try:
            return round(float(str(value).strip()), 1)
        except Exception:
            return None

    def _normalize_windows_creation_date(self, value: Any) -> str:
        """Normalize OS-supplied CIM birth evidence to offset-aware UTC ISO.

        Windows PowerShell 5.1 ConvertTo-Json commonly emits
        /Date(1793595519217)/; forwarding that raw value makes a genuine
        PID unusable by the generation-checked action contract.
        """
        raw = str(value or "").strip()
        match = re.fullmatch(r"/Date\((-?\d+)(?:[+-]\d{4})?\)/", raw)
        if match:
            try:
                milliseconds = int(match.group(1))
                return datetime.fromtimestamp(milliseconds / 1000.0, tz=timezone.utc).isoformat(timespec="milliseconds")
            except (ValueError, OverflowError, OSError):
                return ""
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed.utcoffset() is None:
                return ""
            return parsed.astimezone(timezone.utc).isoformat()
        except (ValueError, OverflowError):
            return ""

    def _powershell_process_rows(self, *, query: str, limit: int, include_all: bool,
                                 diagnostic: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if diagnostic is not None:
            diagnostic['sourceKind'] = 'win32-cim-creation-date'
        script = ("$ErrorActionPreference = 'SilentlyContinue'; $items = Get-CimInstance Win32_Process | "
                  "Select-Object ProcessId, Name, CommandLine, CreationDate; "
                  "$items | ConvertTo-Json -Depth 3 -Compress")
        # Preserve the legacy one-argument process reader used by existing
        # producer tests and callers. Timeout selection is in the runner.
        data = (self._run_powershell_json(script) if diagnostic is None else
                self._run_powershell_json(script, timeout_seconds=POWERSHELL_PROCESS_TIMEOUT_SECONDS,
                                          diagnostic=diagnostic))
        rows: list[dict[str, Any]] = []
        query_text = str(query or "").strip().lower()
        items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
        if diagnostic is not None:
            diagnostic['discoveredCount'] = len(items)
            if diagnostic.get('status') == 'ok' and not isinstance(data, (list, dict)):
                diagnostic['status'] = 'invalid-output-shape'
            elif diagnostic.get('status') == 'ok' and not items:
                diagnostic['status'] = 'empty-cim-result'
        for item in items:
            pid = int(item.get("ProcessId") or 0)
            name = str(item.get("Name") or "")
            cmdline = str(item.get("CommandLine") or "")
            is_main = self._is_main_computer_process(name=name, cmdline=cmdline)
            if query_text and query_text not in name.lower() and query_text not in cmdline.lower() and query_text not in str(pid):
                continue
            if not include_all and not is_main and self.repo_root.name.lower() not in cmdline.lower():
                continue
            rows.append(
                {
                    "pid": pid,
                    "name": name,
                    "status": "",
                    "cmdline": cmdline,
                    "command_preview": self._command_preview(cmdline),
                    "memory_rss": None,
                    "memory_human": "n/a",
                    "memory_availability": "unavailable",
                    "status_availability": "unavailable",
                    "is_main_computer": is_main,
                    "is_current_process": pid == os.getpid(),
                    "created_at": self._normalize_windows_creation_date(item.get("CreationDate")),
                }
            )
        rows.sort(key=lambda item: (not item.get("is_main_computer"), item.get("pid") or 0))
        if diagnostic is not None:
            diagnostic['matchingCount'] = len(rows)
            diagnostic['servedCount'] = min(len(rows), limit)
            diagnostic['boundedByFilter'] = not include_all or bool(query_text)
        return rows[:limit]

    def _powershell_connection_rows(self, *, relevant_pids: set[int], limit: int, include_all: bool, strict: bool = False) -> list[dict[str, Any]]:
        script = "$ErrorActionPreference = 'Stop'; $items = @(Get-NetTCPConnection | Select-Object LocalAddress, LocalPort, RemoteAddress, RemotePort, State, OwningProcess); ConvertTo-Json -InputObject $items -Depth 3 -Compress"
        diagnostic = {} if strict else None
        data = self._run_powershell_json(script, diagnostic=diagnostic) if strict else self._run_powershell_json(script)
        if strict and (diagnostic.get("status") != "ok" or not isinstance(data, (list, dict))):
            raise RuntimeError("connection inventory unavailable")
        rows: list[dict[str, Any]] = []
        items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
        for item in items:
            pid = item.get("OwningProcess")
            try:
                pid_int = int(pid) if pid not in {None, ""} else None
            except Exception:
                pid_int = None
            local_port = item.get("LocalPort")
            relevant = include_all or (pid_int in relevant_pids) or (str(local_port) == str(self.port))
            if not relevant:
                continue
            rows.append(
                {
                    "pid": pid_int,
                    "process_name": self._process_name(pid_int),
                    "status": str(item.get("State") or ""),
                    "local": f"{item.get('LocalAddress')}:{item.get('LocalPort')}",
                    "remote": f"{item.get('RemoteAddress')}:{item.get('RemotePort')}",
                }
            )
        rows.sort(key=lambda item: (item.get("status") != "Listen", item.get("pid") or 0, item.get("local") or ""))
        return rows[:limit]

    def _run_powershell_json(self, script: str, *, timeout_seconds: float | None = None,
                             diagnostic: dict[str, Any] | None = None) -> Any:
        if timeout_seconds is None:
            timeout_seconds = POWERSHELL_JSON_TIMEOUT_SECONDS
        started = time.monotonic()
        if diagnostic is not None:
            diagnostic.update(status='pending', timeoutSeconds=timeout_seconds)
        try:
            completed = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                cwd=self.repo_root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            if diagnostic is not None:
                diagnostic.update(status='timeout', elapsedMs=round((time.monotonic()-started)*1000),
                                  reason='PowerShell/CIM query exceeded its bounded deadline')
            return []
        except OSError as exc:
            if diagnostic is not None:
                diagnostic.update(status='launch-error', elapsedMs=round((time.monotonic()-started)*1000),
                                  reason=type(exc).__name__)
            return []
        if diagnostic is not None:
            diagnostic.update(elapsedMs=round((time.monotonic()-started)*1000),
                              returnCode=completed.returncode)
        if completed.returncode != 0:
            if diagnostic is not None:
                diagnostic.update(status='command-error', stderr=(completed.stderr or '')[:280])
            return []
        payload = completed.stdout.strip()
        if not payload:
            if diagnostic is not None:
                diagnostic['status'] = 'empty-output'
            return []
        try:
            result = json.loads(payload)
            if diagnostic is not None:
                diagnostic['status'] = 'ok'
            return result
        except (ValueError, TypeError):
            if diagnostic is not None:
                diagnostic['status'] = 'invalid-json'
            return []

    def _server_summary(self, *, processes: list[dict[str, Any]], connections: list[dict[str, Any]]) -> dict[str, Any]:
        server_pid = self._read_pid_file()
        if not server_pid:
            for item in processes:
                if "main_computer.cli viewport" in (item.get("cmdline") or ""):
                    server_pid = item.get("pid")
                    break
        listener = next((item for item in connections if item.get("status") in {"LISTEN", "Listen"} and str(item.get("local", "")).endswith(f":{self.port}")), None)
        heartbeat_config = HeartbeatConfig(
            workspace=self.repo_root,
            bind_host="127.0.0.1",
            server_port=self.port,
            heartbeat_port=self.heartbeat_port,
            python_executable=sys.executable,
            verbose=False,
            control_root=self.control_root,
        )
        status = status_payload(heartbeat_config)
        heartbeat = status["heartbeat"]
        return {
            "running": bool(server_pid),
            "pid": server_pid,
            "port": self.port,
            "listener": listener.get("local") if listener else "",
            "control_script": str(self.control_script) if self.control_script.exists() else "",
            "pid_file": str(self.pid_file),
            "control_root": str(self.control_root),
            "is_current_process": server_pid == os.getpid(),
            "available_actions": sorted(SERVER_ACTIONS),
            "heartbeat_running": bool(heartbeat.get("running") or heartbeat.get("ready")),
            "heartbeat_pid": heartbeat.get("pid"),
            "heartbeat_port": heartbeat.get("port"),
            "heartbeat_url": heartbeat.get("url"),
            "heartbeat_pid_file": heartbeat.get("pid_file"),
            "heartbeat_ready": bool(heartbeat.get("ready")),
            "heartbeat_pid_file_pid": heartbeat.get("pid_file_pid"),
            "heartbeat_control_tracking": heartbeat.get("control_tracking"),
            "heartbeat_evidence": list(heartbeat.get("evidence") or []),
        }

    def _read_schedules(self) -> dict[str, Any]:
        if not self.schedule_path.exists():
            return {"schedules": []}
        try:
            data = json.loads(self.schedule_path.read_text(encoding="utf-8", errors="surrogateescape"))
        except (OSError, ValueError) as exc:
            raise ValueError("Schedule storage unreadable; refusing mutation or false empty list.") from exc
        if not isinstance(data, dict):
            raise ValueError("Schedule storage must contain an object.")
        schedules = data.get("schedules")
        if not isinstance(schedules, list) or not all(isinstance(v, dict) for v in schedules):
            raise ValueError("Schedule storage must contain a list of records.")
        return {"schedules": schedules}

    def _write_schedules(self, data: dict[str, Any]) -> None:
        self.data_root.mkdir(parents=True, exist_ok=True)
        # Same-filesystem atomic replacement; lock serializes service writers.
        self._atomic_json(self.schedule_path, data)

    def _detect_port(self) -> int | None:
        if not self.control_script.exists():
            return None
        try:
            text = self.control_script.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return None
        match = re.search(r"\[int\]\$Port\s*=\s*(\d+)", text)
        if not match:
            return None
        try:
            return int(match.group(1))
        except ValueError:
            return None

    def _read_pid_file(self) -> int | None:
        if not self.pid_file.exists():
            return None
        try:
            pid = int(self.pid_file.read_text(encoding="utf-8", errors="ignore").strip())
        except Exception:
            return None
        if psutil is None:
            return pid
        try:
            proc = psutil.Process(pid)
            proc.status()
            return pid
        except Exception:
            return None

    def _is_main_computer_process(self, *, name: str, cmdline: str) -> bool:
        haystack = f"{name} {cmdline}".lower()
        markers = [
            "main_computer",
            "main-computer",
            "control-main-computer",
            str(self.repo_root).lower(),
        ]
        return any(marker in haystack for marker in markers)

    def _process_name(self, pid: int | None) -> str:
        if pid in {None, 0} or psutil is None:
            return ""
        try:
            return str(psutil.Process(int(pid)).name())
        except Exception:
            return ""

    def _format_address(self, value: Any) -> str:
        if not value:
            return ""
        host = getattr(value, "ip", None) or getattr(value, "host", None)
        port = getattr(value, "port", None)
        if host is None and isinstance(value, tuple) and value:
            host = value[0]
            port = value[1] if len(value) > 1 else None
        return f"{host}:{port}" if port is not None else str(host)

    def _format_epoch(self, value: Any) -> str:
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()
        except Exception:
            return ""

    def _command_preview(self, cmdline: str) -> str:
        text = str(cmdline or "").strip()
        if len(text) <= 120:
            return text
        return text[:117] + "..."

    def _human_bytes(self, value: int) -> str:
        size = float(value or 0)
        units = ["B", "KB", "MB", "GB", "TB"]
        idx = 0
        while size >= 1024 and idx < len(units) - 1:
            size /= 1024
            idx += 1
        if idx == 0:
            return f"{int(size)} {units[idx]}"
        return f"{size:.1f} {units[idx]}"
