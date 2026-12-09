"""GLR00: verify the independent Great Library runtime via its public HTTP contract."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "mcwp.runtime.v1"
RUNTIME = "great-library"
ROUTES = {"health": "/healthz", "readiness": "/readyz", "identity": "/api/v1/runtime", "openapi": "/openapi.json"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# No environment proxies: probe the explicitly named runtime itself.
HTTP = build_opener(ProxyHandler({}), NoRedirect())


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def validate_base_url(value):
    p = urlsplit(value)
    require(p.scheme in {"http", "https"} and p.hostname and not p.username and not p.password
            and not p.query and not p.fragment and p.path in {"", "/"}, "URL must be an HTTP(S) origin without credentials or path")
    require(p.scheme == "https" or p.hostname in {"localhost", "127.0.0.1", "::1"}, "Remote runtime requires HTTPS")
    return value.rstrip("/")


def read_manifest(root):
    m = json.loads((root / "runtime.json").read_text(encoding="utf-8"))
    require(m.get("schema") == SCHEMA and m.get("runtime_id") == RUNTIME and m.get("api_version") == "v1", "Wrong runtime manifest")
    require(isinstance(m.get("runtime_version"), str) and m["runtime_version"], "Missing runtime version")
    require(isinstance(m.get("endpoints"), dict) and all(m["endpoints"].get(k) == v for k, v in ROUTES.items()), "Unexpected endpoint contract")
    require(isinstance(m.get("deployment"), dict) and all(m["deployment"].get(k) == v for k, v in {"dockerfile": "Dockerfile", "compose_file": "compose.yaml", "container_port": 8080}.items()), "Unexpected deployment contract")
    for name in ("Dockerfile", "compose.yaml"):
        require((root / name).is_file(), f"Missing {name}")
    return m


def get(base, route, timeout=5):
    try:
        with HTTP.open(base + route, timeout=timeout) as r:
            status, raw = r.status, r.read(2_000_001)
            require(len(raw) <= 2_000_000, "Response too large")
            require(r.headers.get_content_type() == "application/json", "Expected JSON response")
            return status, json.loads(raw)
    except HTTPError as e:
        with e:
            return e.code, None


def verify_http(base, manifest, check, timeout):
    base = validate_base_url(base)
    deadline = time.monotonic() + timeout
    def health():
        while True:
            try:
                status, body = get(base, ROUTES["health"], timeout=min(5, max(.1, deadline-time.monotonic())))
                if status == 200:
                    require(isinstance(body, dict) and body.get("ok") is True and body.get("runtime_id") == RUNTIME, "Wrong runtime health identity")
                    return body
                last = f"HTTP {status}"
            except OSError as e:
                last = str(e)
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Runtime did not become healthy: {last}")
            time.sleep(.5)
    check("health", health)

    def identity():
        status, body = get(base, ROUTES["identity"])
        require(status == 200 and isinstance(body, dict), "Runtime identity unavailable")
        require(body.get("schema") == SCHEMA and body.get("runtime_id") == RUNTIME and body.get("api_version") == "v1", "Wrong runtime identity or API version")
        require(isinstance(body.get("runtime_version"), str) and bool(body["runtime_version"]), "Missing runtime version")
        if manifest:
            require(body["runtime_version"] == manifest["runtime_version"], "Manifest and runtime versions differ")
        caps = body.get("capabilities", {})
        require(isinstance(caps, dict) and caps.get("runtime_foundation") is True, "Runtime foundation capability missing")
        return body
    info = check("identity", identity)

    def ready():
        deadline = time.monotonic() + timeout
        while True:
            try:
                status, body = get(base, ROUTES["readiness"], timeout=min(5, max(.1, deadline-time.monotonic())))
                if status == 200:
                    require(isinstance(body, dict) and body.get("ok") is True, "Readiness not confirmed")
                    if info["capabilities"].get("persistence") is False:
                        require(body.get("scope") == "runtime_foundation" and body.get("dependencies") == {}, "Unexpected foundation readiness scope")
                    elif info["capabilities"].get("persistence") is True:
                        deps = body.get("dependencies", {})
                        require(body.get("scope") == "persistent_foundation" and all(deps.get(k, {}).get("ok") is True for k in ("database", "assets")), "Persistent dependencies not ready")
                    return body
                last = f"HTTP {status}"
            except OSError as e:
                last = str(e)
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Runtime not ready: {last}")
            time.sleep(.5)
    check("readiness", ready)

    def openapi():
        status, body = get(base, ROUTES["openapi"])
        require(status == 200 and isinstance(body, dict) and str(body.get("openapi", "")).startswith("3."), "OpenAPI 3 document missing")
        require(body.get("info", {}).get("version") == info["runtime_version"], "OpenAPI version mismatch")
        for name in ("health", "readiness", "identity"):
            require("get" in body.get("paths", {}).get(ROUTES[name], {}), f"OpenAPI missing GET {ROUTES[name]}")
        return {"version": body["openapi"], "runtime_version": info["runtime_version"]}
    check("openapi", openapi)

    def unknown():
        status, _ = get(base, "/api/v1/__glr00_nonexistent_" + uuid.uuid4().hex)
        require(status == 404, "Unknown route did not return 404")
        return {"http_status": status}
    check("unknown-route", unknown)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-root", type=Path, help="Trusted external runtime directory containing runtime.json and Dockerfile")
    parser.add_argument("--base-url", help="Probe an existing runtime instead of building a container (read-only)")
    parser.add_argument("--timeout", type=int, default=60, help="Health/readiness timeout in seconds")
    parser.add_argument("--build-timeout", type=int, default=600)
    args = parser.parse_args(argv)
    if not (args.runtime_root or args.base_url) or min(args.timeout, args.build_timeout) < 1:
        parser.error("Provide --runtime-root or --base-url and positive timeouts")
    run_id = uuid.uuid4().hex
    report = {"schema": "mc.glr00.smoke.v1", "status": "FAIL", "run_id": run_id,
              "mode": "external-http" if args.base_url else "external-container", "checks": {},
              "not_run": ["publication", "database_persistence", "energy_credit_commerce", "website_builder", "compose_deployment", "coolify"]}
    if args.base_url:
        report["not_run"].extend(["container_build", "container_launch"])
    destination = REPO / "runtime/reports/great_library_runtime" / run_id / "report.json"
    destination.parent.mkdir(parents=True, exist_ok=True)

    def check(name, operation):
        print(f"GLR00 {name} BEGIN", flush=True)
        try:
            result = operation()
        except Exception as e:
            report["checks"][name] = {"status": "FAIL", "reason": str(e)}
            print(f"GLR00 {name} FAIL {e}", flush=True)
            raise
        report["checks"][name] = {"status": "PASS", "evidence": result}
        print(f"GLR00 {name} PASS", flush=True)
        return result

    engine = None
    stack = None
    image = container = "mc-glr00-" + run_id
    attempted_build = attempted_start = False
    def cli(*parts, timeout=60):
        result = subprocess.run(engine.container_args(*parts), cwd=command_cwd, capture_output=True, text=True, timeout=timeout, errors="replace")
        if result.returncode:
            raise RuntimeError(f"Container command {parts[0]} exited {result.returncode}: {(result.stderr or result.stdout)[-2500:]}")
        return result.stdout.strip()
    try:
        manifest = None
        if args.runtime_root:
            root = args.runtime_root.resolve()
            require(not root.is_relative_to(REPO), "Runtime source must be outside Main Computer")
            report["runtime_root"] = str(root)
            manifest = check("external-manifest", lambda: read_manifest(root))
        if args.base_url:
            base = validate_base_url(args.base_url)
        elif manifest["deployment"].get("mode") == "compose":
            from main_computer.container_runtime import podman_command_cwd, resolve_container_runtime
            from tools.great_library_compose import Stack
            engine = resolve_container_runtime(cwd=REPO, require_compose=True)
            command_cwd = podman_command_cwd(REPO) if engine.runtime == "podman" else REPO
            stack = Stack(engine, root, "mc-glr00-" + run_id, command_cwd, build_timeout=args.build_timeout)
            report["mode"] = "external-compose"
            report["not_run"].remove("compose_deployment")
            check("compose-start", stack.up)
            base = "http://127.0.0.1:" + str(check("loopback-binding", stack.port))
        else:
            from main_computer.container_runtime import podman_command_cwd, resolve_container_runtime
            engine = resolve_container_runtime(cwd=REPO, require_compose=False)
            command_cwd = podman_command_cwd(REPO) if engine.runtime == "podman" else REPO
            attempted_build = True
            check("image-build", lambda: cli("build", "-t", image, "-f", str(root / "Dockerfile"), str(root), timeout=args.build_timeout))
            attempted_start = True
            check("container-start", lambda: cli("run", "-d", "--name", container, "-p", "127.0.0.1::8080", image))
            def bound_port():
                output = cli("port", container, "8080/tcp")
                match = re.fullmatch(r"127\.0\.0\.1:(\d+)", output.strip())
                require(match is not None and 0 < int(match[1]) < 65536, "Expected dynamically allocated loopback port")
                return int(match[1])
            base = "http://127.0.0.1:" + str(check("loopback-binding", bound_port))
        report["base_url"] = base
        verify_http(base, manifest, check, args.timeout)
        report["status"] = "PASS_EXTERNAL_RUNTIME_FOUNDATION"
    except Exception as e:
        report["reason"] = str(e)
    finally:
        # Remove only names allocated by this invocation. Never act on an attached URL.
        if stack is not None:
            try:
                check("compose-cleanup", stack.cleanup)
            except Exception:
                report["status"] = "FAIL"
        if attempted_start:
            try:
                check("container-cleanup", lambda: cli("rm", "-f", container))
            except Exception:
                report["status"] = "FAIL"
        if attempted_build:
            try:
                check("image-cleanup", lambda: cli("image", "rm", image))
            except Exception:
                report["status"] = "FAIL"
        destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"GLR00 {report['status']} report={destination}", flush=True)
    return 0 if report["status"] == "PASS_EXTERNAL_RUNTIME_FOUNDATION" else 1


if __name__ == "__main__":
    raise SystemExit(main())
