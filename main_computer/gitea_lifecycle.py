"""Existing shared Gitea lifecycle, extracted from GitToolsService.
No new Compose project, service, volume or installer. Legacy callers inherit
these exact methods; standalone consumers use ExistingGitea.
"""
from __future__ import annotations
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any
from main_computer.container_runtime import command_display as _container_command_display, resolve_container_runtime

class GiteaLifecycle:
    GIT_SERVER_SERVICE = "gitea"
    GIT_SERVER_COMPOSE_FILE = "docker-compose.gitea.yml"
    GIT_SERVER_COMPOSE_PROJECT = "main-computer-gitea"
    GIT_SERVER_WEB_URL = "http://localhost:3000/"
    GIT_SERVER_SSH_AVAILABLE = False
    GIT_SERVER_LOCAL_REMOTE_NAME = "local-gitea"
    GIT_SERVER_LOCAL_USER = "local"
    GIT_SERVER_LOCAL_EMAIL = "local@main-computer.local"
    GIT_SERVER_LOCAL_PASSWORD_ENV = "MAIN_COMPUTER_GIT_SERVER_LOCAL_PASSWORD"
    GIT_SERVER_LOCAL_PASSWORD_DEFAULT = "local-main-computer-change-me"
    def git_server_capabilities(self) -> dict[str, Any]:
        compose_file = self.repo_root / self.GIT_SERVER_COMPOSE_FILE
        compose_text = ""
        if compose_file.exists():
            try:
                compose_text = compose_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                compose_text = ""
        installed = f"{self.GIT_SERVER_SERVICE}:" in compose_text
        compose_command = self._git_server_compose_command_text()
        return {
            "available": installed,
            "service": self.GIT_SERVER_SERVICE,
            "profile": "",
            "compose_project": self.GIT_SERVER_COMPOSE_PROJECT,
            "compose_file": str(compose_file),
            "web_url": self.GIT_SERVER_WEB_URL,
            "ssh_available": self.GIT_SERVER_SSH_AVAILABLE,
            "start_command": f"{compose_command} up -d {self.GIT_SERVER_SERVICE}",
            "stop_command": f"{compose_command} stop {self.GIT_SERVER_SERVICE}",
            "status_command": f"{compose_command} ps {self.GIT_SERVER_SERVICE}",
            "clone_examples": [
                "http://localhost:3000/<owner>/<repo>.git",
            ],
            "managed_server_options": [
                {
                    "name": "shared",
                    "summary": "Standalone machine-wide local Gitea Docker stack shared by every Main Computer mode.",
                    "service": self.GIT_SERVER_SERVICE,
                    "profile": "",
                    "compose_project": self.GIT_SERVER_COMPOSE_PROJECT,
                    "compose_file": str(compose_file),
                    "web_url": "http://localhost:3000/",
                    "ssh_available": False,
                    "start_command": f"{compose_command} up -d {self.GIT_SERVER_SERVICE}",
                    "stop_command": f"{compose_command} stop {self.GIT_SERVER_SERVICE}",
                    "status_command": f"{compose_command} ps {self.GIT_SERVER_SERVICE}",
                    "logs_command": f"{compose_command} logs --tail 120 {self.GIT_SERVER_SERVICE}",
                    "clone_examples": [
                        "http://localhost:3000/<owner>/<repo>.git",
                    ],
                    "persistent": True,
                    "data_volume": "main-computer-applications_gitea-data",
                },
            ],
            "default_local_remote": {
                "remote": self.GIT_SERVER_LOCAL_REMOTE_NAME,
                "owner": self.GIT_SERVER_LOCAL_USER,
                "protocol": "http",
                "url_template": "http://localhost:3000/local/<repo>.git",
                "configure_endpoint": "/api/applications/git/server/remote/configure",
                "prefunk_endpoint": "/api/applications/git/server/target-prefunk",
                "setup_endpoint": "/api/applications/git/server/setup-local",
                "push_endpoint": "/api/applications/git/server/push-local",
                "mirror_setup_endpoint": "/api/applications/git/server/mirror/setup",
                "preserve_origin_by_default": True,
            },
            "external_remote_options": [
                {
                    "name": "direct-origin",
                    "summary": "Point this local checkout directly at GitHub, GitLab, Gitea Cloud, or another HTTPS/SSH Git host.",
                    "command": "git remote set-url origin <external-url>",
                },
                {
                    "name": "direct-upstream",
                    "summary": "Keep origin as-is and add an upstream remote for the external Git host.",
                    "command": "git remote add upstream <external-url>",
                },
                {
                    "name": "local-plus-external",
                    "summary": "Keep a local Gitea remote while also keeping or adding a public service remote.",
                    "command": "git remote add local-gitea http://localhost:3000/local/<repo>.git && git remote add upstream <external-url>",
                },
            ],
            "remote_command_presets": [
                {
                    "name": "add-remote",
                    "summary": "Add the local Gitea repository as a new git remote.",
                    "command": "git remote add <remote> http://localhost:3000/<owner>/<repo>.git",
                },
                {
                    "name": "set-url",
                    "summary": "Point an existing git remote at the local Gitea repository.",
                    "command": "git remote set-url <remote> http://localhost:3000/<owner>/<repo>.git",
                },
                {
                    "name": "push-head",
                    "summary": "Push the current branch to the selected local Gitea remote and set upstream tracking.",
                    "command": "git push -u <remote> HEAD",
                },
                {
                    "name": "fetch",
                    "summary": "Fetch refs from the selected local Gitea remote.",
                    "command": "git fetch <remote>",
                },
                {
                    "name": "show-remotes",
                    "summary": "Show configured local git remotes.",
                    "command": "git remote -v",
                },
            ],
        }
    def git_server_status(self) -> dict[str, Any]:
        status = self._git_server_base_status()
        if not status["compose_file_exists"] or not status["docker_available"]:
            return status

        ps = self._run_docker_compose(["ps", self.GIT_SERVER_SERVICE], allow_failure=True)
        status["ps"] = ps
        running = self._compose_service_is_running(ps)
        status["running"] = bool(running)
        status["state"] = "running" if running else "stopped-or-not-created"
        status["ok"] = True
        return status
    def _docker_unavailable_payload(self, base_status: dict[str, Any], *, action: str = "") -> dict[str, Any]:
        compose_file = str(base_status.get("compose_file") or (self.repo_root / "docker-compose.dev.yml"))
        return {
            **base_status,
            "ok": False,
            "action": action or None,
            "error": "Docker CLI is not available in the environment running Main Computer.",
            "reason": "docker-cli-unavailable",
            "requires_docker_cli": True,
            "can_configure_local_remote_without_docker": True,
            "manual_remote_note": "Use Local Server plus Apply Command can still configure the local git remote. Starting the standalone Gitea stack, creating the local Gitea repo, and Push to Local Server require Docker.",
            "next_actions": [
                "Run Main Computer from the host/WSL environment where docker is installed and on PATH.",
                "If Main Computer is running inside a container, install/mount the Docker CLI and Docker socket or expose a valid DOCKER_HOST.",
                f"Verify from the same shell/process with: {self._git_server_compose_command_text()} ps {self.GIT_SERVER_SERVICE}",
                "Until Docker is available, use Apply Command only to configure remotes; Push to Local Server cannot start or prepare Gitea.",
            ],
        }
    def git_server_action(self, action: str) -> dict[str, Any]:
        cleaned = str(action or "").strip().lower().replace("_", "-")
        commands = {
            "status": ["ps", self.GIT_SERVER_SERVICE],
            "start": ["up", "-d", self.GIT_SERVER_SERVICE],
            "stop": ["stop", self.GIT_SERVER_SERVICE],
            "restart": ["restart", self.GIT_SERVER_SERVICE],
            "logs": ["logs", "--tail", "120", self.GIT_SERVER_SERVICE],
            "pull": ["pull", self.GIT_SERVER_SERVICE],
        }
        if cleaned not in commands:
            raise ValueError("Unsupported git server action. Use status, start, stop, restart, logs, or pull.")

        base_status = self._git_server_base_status()
        if not base_status["compose_file_exists"]:
            return {**base_status, "action": cleaned, "ok": False, "error": "docker-compose.gitea.yml is missing."}
        if not base_status["docker_available"]:
            return self._docker_unavailable_payload(base_status, action=cleaned)

        if cleaned == "start":
            start = self._ensure_git_server_started_if_missing(timeout=90)
            result = start["result"]
            payload = {
                "ok": bool(start["ok"]),
                "action": cleaned,
                "command": result["command"],
                "result": result,
                "service": self.GIT_SERVER_SERVICE,
                "profile": "",
                "compose_project": self.GIT_SERVER_COMPOSE_PROJECT,
                "web_url": self.GIT_SERVER_WEB_URL,
                "clone_examples": self.git_server_capabilities()["clone_examples"],
                "state": start["state"],
                "installed": start["installed"],
                "container_exists": start["container_exists"],
            }
        else:
            result = self._run_docker_compose(commands[cleaned], allow_failure=True, timeout=90)
            payload = {
                "ok": result["returncode"] == 0,
                "action": cleaned,
                "command": result["command"],
                "result": result,
                "service": self.GIT_SERVER_SERVICE,
                "profile": "",
                "compose_project": self.GIT_SERVER_COMPOSE_PROJECT,
                "web_url": self.GIT_SERVER_WEB_URL,
                "clone_examples": self.git_server_capabilities()["clone_examples"],
            }
        if cleaned != "logs":
            payload["status"] = self.git_server_status()
        if result["returncode"] != 0:
            payload["error"] = result["stderr"] or result["stdout"] or "Docker compose command failed."
        return payload
    def _docker_compose_exec(self, args: list[str], *, allow_failure: bool = False, timeout: int = 60) -> dict[str, Any]:
        return self._run_docker_compose(
            ["exec", "-T", "--user", "git", self.GIT_SERVER_SERVICE, *args],
            allow_failure=allow_failure,
            timeout=timeout,
        )
    def _compose_service_is_running(self, ps: dict[str, Any] | None) -> bool:
        if not ps or ps.get("returncode") != 0:
            return False
        combined = f"{ps.get('stdout', '')}\n{ps.get('stderr', '')}".lower()
        if not combined.strip():
            return False
        if "running" in combined or " up " in f" {combined} ":
            return True
        return False
    def _compose_service_container_exists(self, ps: dict[str, Any] | None) -> bool:
        if not ps or ps.get("returncode") != 0:
            return False
        return bool(str(ps.get("stdout", "")).strip())
    def _git_server_http_is_present(self, *, timeout: float = 0.75) -> bool:
        try:
            request = urllib.request.Request(self.GIT_SERVER_WEB_URL, method="GET")
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return 200 <= response.status < 500
        except Exception:
            return False
    def _ensure_git_server_started_if_missing(self, *, timeout: int = 90) -> dict[str, Any]:
        """Start existing Gitea containers and create the shared stack only when absent.

        The managed local Git server is a machine-wide service. Avoid `up -d`
        against an already-created Gitea container because that can look like an
        install/update path. Use the narrower `start` path when the container
        already exists, and reserve `up -d` for the first install/create.
        """

        if self._git_server_http_is_present():
            return {
                "ok": True,
                "state": "already-present",
                "installed": False,
                "container_exists": None,
                "result": {
                    "command": [],
                    "returncode": 0,
                    "stdout": f"Gitea already reachable at {self.GIT_SERVER_WEB_URL}; skipping install.",
                    "stderr": "",
                },
            }

        running = self._run_docker_compose(["ps", self.GIT_SERVER_SERVICE], allow_failure=True, timeout=30)
        if self._compose_service_is_running(running):
            return {
                "ok": True,
                "state": "already-running",
                "installed": False,
                "container_exists": True,
                "result": running,
            }

        existing = self._run_docker_compose(["ps", "-a", "-q", self.GIT_SERVER_SERVICE], allow_failure=True, timeout=30)
        container_exists = self._compose_service_container_exists(existing)
        if container_exists:
            result = self._run_docker_compose(["start", self.GIT_SERVER_SERVICE], allow_failure=True, timeout=timeout)
            state = "started-existing" if result["returncode"] == 0 else "start-existing-failed"
            installed = False
        else:
            result = self._run_docker_compose(["up", "-d", self.GIT_SERVER_SERVICE], allow_failure=True, timeout=timeout)
            state = "installed-missing" if result["returncode"] == 0 else "install-missing-failed"
            installed = result["returncode"] == 0

        return {
            "ok": result["returncode"] == 0,
            "state": state,
            "installed": installed,
            "container_exists": container_exists,
            "existence_check": existing,
            "running_check": running,
            "result": result,
        }
    def _git_server_logs_tail(self, *, limit: int = 160) -> dict[str, Any]:
        return self._run_docker_compose(["logs", "--tail", str(limit), self.GIT_SERVER_SERVICE], allow_failure=True, timeout=45)
    def _gitea_unreachable_error(
        self,
        last_error: str,
        ps: dict[str, Any] | None,
        logs: dict[str, Any] | None,
    ) -> str:
        ps_text = f"{(ps or {}).get('stdout', '')}\n{(ps or {}).get('stderr', '')}".strip()
        log_text = f"{(logs or {}).get('stdout', '')}\n{(logs or {}).get('stderr', '')}".strip()
        if ps and not self._compose_service_is_running(ps):
            detail = "The Gitea container is not running after Docker reported it started."
            if log_text:
                tail = "\n".join(log_text.splitlines()[-12:])
                return f"{detail} Last HTTP error: {last_error}\n\nLast Gitea log lines:\n{tail}"
            if ps_text:
                return f"{detail} Last HTTP error: {last_error}\n\nCompose ps:\n{ps_text}"
            return f"{detail} Last HTTP error: {last_error}"
        if log_text:
            tail = "\n".join(log_text.splitlines()[-12:])
            return f"{last_error}\n\nLast Gitea log lines:\n{tail}"
        return last_error
    def _wait_for_gitea_http(self, *, timeout_s: int = 60) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_s
        last_error = ""
        attempts = 0
        last_ps: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            attempts += 1
            try:
                request = urllib.request.Request(self.GIT_SERVER_WEB_URL, method="GET")
                with urllib.request.urlopen(request, timeout=4) as response:
                    if 200 <= response.status < 500:
                        return {
                            "ok": True,
                            "attempts": attempts,
                            "status": response.status,
                            "web_url": self.GIT_SERVER_WEB_URL,
                            "ps": last_ps,
                        }
            except Exception as exc:  # pragma: no cover - real Docker/network path
                last_error = str(exc)

            ps = self._run_docker_compose(["ps", self.GIT_SERVER_SERVICE], allow_failure=True, timeout=15)
            last_ps = ps
            if not self._compose_service_is_running(ps) and attempts >= 2:
                logs = self._git_server_logs_tail(limit=240)
                return {
                    "ok": False,
                    "attempts": attempts,
                    "web_url": self.GIT_SERVER_WEB_URL,
                    "error": self._gitea_unreachable_error(last_error, ps, logs),
                    "reason": "container-not-running",
                    "ps": ps,
                    "logs": logs,
                    "next_actions": [
                        "Inspect diagnostics.logs.stdout and diagnostics.logs.stderr in Git Server Output.",
                        "Run the Git Server Logs action for the full Gitea startup log.",
                        "If logs mention a bad app.ini/database/config value, reset the main-computer-gitea_gitea-data Docker volume before retrying.",
                    ],
                }
            time.sleep(2)

        logs = self._git_server_logs_tail(limit=240)
        return {
            "ok": False,
            "attempts": attempts,
            "web_url": self.GIT_SERVER_WEB_URL,
            "error": self._gitea_unreachable_error(last_error or "Timed out waiting for Gitea.", last_ps, logs),
            "reason": "http-timeout",
            "ps": last_ps,
            "logs": logs,
            "next_actions": [
                "Run the Git Server Logs action and inspect the Gitea startup output.",
                "Verify the standalone main-computer-gitea stack published localhost:3000 and that no other process is using the port.",
            ],
        }
    def _git_server_container_runtime(self):
        return resolve_container_runtime(cwd=self.repo_root, probe=False)
    def _git_server_base_status(self) -> dict[str, Any]:
        compose_file = self.repo_root / self.GIT_SERVER_COMPOSE_FILE
        capabilities = self.git_server_capabilities()
        return {
            "ok": True,
            "service": self.GIT_SERVER_SERVICE,
            "profile": "",
            "compose_project": self.GIT_SERVER_COMPOSE_PROJECT,
            "compose_file": str(compose_file),
            "compose_file_exists": compose_file.exists(),
            "docker_available": shutil.which(self._git_server_container_runtime().container_command[0]) is not None,
            "container_runtime": self._git_server_container_runtime().as_dict(),
            "configured": capabilities["available"],
            "state": "unavailable",
            "running": False,
            "web_url": self.GIT_SERVER_WEB_URL,
            "ssh_available": self.GIT_SERVER_SSH_AVAILABLE,
            "clone_examples": capabilities["clone_examples"],
            "remote_command_presets": capabilities["remote_command_presets"],
            "commands": {
                "start": capabilities["start_command"],
                "stop": capabilities["stop_command"],
                "status": capabilities["status_command"],
                "logs": f"{self._git_server_compose_command_text()} logs --tail 120 {self.GIT_SERVER_SERVICE}",
            },
        }
    def _git_server_compose_command_text(self) -> str:
        command = self._git_server_container_runtime().compose_args(
            "--project-name",
            self.GIT_SERVER_COMPOSE_PROJECT,
            "-f",
            self.GIT_SERVER_COMPOSE_FILE,
        )
        return _container_command_display(command)
    def _run_docker_compose(
        self,
        args: list[str],
        *,
        allow_failure: bool = False,
        timeout: int = 30,
    ) -> dict[str, Any]:
        compose_file = self.repo_root / self.GIT_SERVER_COMPOSE_FILE
        command = self._git_server_container_runtime().compose_args(
            "--project-name",
            self.GIT_SERVER_COMPOSE_PROJECT,
            "-f",
            str(compose_file),
            *args,
        )
        result = self._run_command(command, cwd=self.repo_root, timeout=timeout, not_found_stderr="Container Compose CLI is not available.")
        if result["returncode"] != 0 and not allow_failure:
            raise RuntimeError(result["stderr"].strip() or "container compose command failed")
        return result

class ExistingGitea(GiteaLifecycle):
    """Independent host service; calls the same existing Compose lifecycle."""
    def __init__(self, repo_root):
        self.repo_root = Path(repo_root).resolve()

    def _run_command(self, command, *, cwd, timeout=None, not_found_stderr=None):
        try:
            result = subprocess.run(command,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',timeout=timeout,check=False)
            return {'command':command,'returncode':result.returncode,'stdout':result.stdout,'stderr':result.stderr}
        except FileNotFoundError:
            return {'command':command,'returncode':127,'stdout':'','stderr':not_found_stderr or 'Container runtime unavailable.'}
        except subprocess.TimeoutExpired:
            return {'command':command,'returncode':124,'stdout':'','stderr':'Container runtime timed out.'}

    def start_existing(self):
        # Never use the install-missing branch from the compatibility API.
        existing=self._run_docker_compose(['ps','-a','-q',self.GIT_SERVER_SERVICE],allow_failure=True)
        if not self._compose_service_container_exists(existing):
            return {'ok':False,'reason':'existing-gitea-not-found','installed':False}
        result=self._run_docker_compose(['start',self.GIT_SERVER_SERVICE],allow_failure=True,timeout=90)
        return {'ok':result['returncode']==0,'installed':False,'returncode':result['returncode']}
