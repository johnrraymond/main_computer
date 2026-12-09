"""Disposable external MCWP Compose deployment used by GLR00/GLR01."""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path


class Stack:
    def __init__(self, engine, root, project, cwd, *, build_timeout=600, acceptance=False, operators=None):
        if not re.fullmatch(r"mc-glr0[0145]-[0-9a-f]{32}(?:-restore|-peer)?", project):
            raise ValueError("Expected a unique disposable project name")
        self.engine, self.root, self.project, self.cwd = engine, root, project, cwd
        self.build_timeout = build_timeout
        self.secret = secrets.token_hex(32)
        self.env = dict(os.environ)
        # Do not inherit project/Compose-file selection or implicit profiles.
        for name in list(self.env):
            if name.startswith("COMPOSE_"):
                del self.env[name]
        self.env["GLR_DB_PASSWORD"] = self.secret
        self.env["GLR_NETWORK_SCOPE"] = "disposable-test"
        self.env["GLR_OPERATOR_WALLETS"] = ",".join(operators or [])
        self.temp = tempfile.TemporaryDirectory(prefix="mc-glr-compose-")
        self.override = Path(self.temp.name) / "acceptance.json"
        self.override.write_text(json.dumps({"services": {"great-library": {
            "ports": ["127.0.0.1::8080"], "environment": {"GLR_ACCEPTANCE": "1" if acceptance else "0"}}}}), encoding="utf-8")
        self.attempted = False

    def run(self, command, *, timeout=60, data=None):
        p = subprocess.run(command, cwd=self.cwd, env=self.env, input=data, capture_output=True, timeout=timeout)
        if p.returncode:
            detail = (p.stderr or p.stdout).decode("utf-8", "replace")[-2000:].replace(self.secret, "[redacted]")
            raise RuntimeError(f"Container command exited {p.returncode}: {detail}")
        return p.stdout

    def compose(self, *args, timeout=60, data=None):
        command = self.engine.compose_args("--project-name", self.project, "--project-directory", str(self.root),
                                           "-f", str(self.root / "compose.yaml"), "-f", str(self.override), *args)
        return self.run(command, timeout=timeout, data=data)

    def text(self, *args, **kwargs):
        return self.compose(*args, **kwargs).decode("utf-8", "replace").strip()

    def up(self, *services, build=True):
        self.attempted = True
        return self.text("up", "-d", *(["--build"] if build else []), *services, timeout=self.build_timeout)

    def port(self):
        value = self.text("port", "great-library", "8080")
        match = re.fullmatch(r"127\.0\.0\.1:(\d+)", value)
        if not match or not 0 < int(match[1]) < 65536:
            raise RuntimeError("Expected an exclusively loopback-bound dynamic port")
        return int(match[1])

    def base(self):
        return f"http://127.0.0.1:{self.port()}"

    def container_id(self, service):
        value = self.text("ps", "-q", service)
        if not re.fullmatch(r"[0-9a-f]{12,64}", value):
            raise RuntimeError("Expected exactly one container for " + service)
        return value

    def fixture(self, action, run_id):
        return json.loads(self.text("exec", "-T", "great-library", "python", "-m", "library.acceptance", action, run_id))

    def cleanup(self):
        try:
            if not self.attempted:
                return {"project": self.project, "started": False}
            self.text("down", "--volumes", "--rmi", "local", "--remove-orphans", timeout=180)
            label = "label=com.docker.compose.project=" + self.project
            for args in [("ps", "-aq"), ("volume", "ls", "-q"), ("network", "ls", "-q"), ("image", "ls", "-q")]:
                remaining = self.run(self.engine.container_args(*args, "--filter", label)).strip()
                if remaining:
                    raise RuntimeError("Disposable resources remain: " + args[0])
            return {"project": self.project, "resources_remaining": 0}
        finally:
            self.temp.cleanup()
