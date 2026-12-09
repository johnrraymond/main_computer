"""GLR01 isolated external-runtime storage and recovery acceptance (no public writes)."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import io
import json
import tarfile
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError

from tools import great_library_runtime_smoke as smoke
from tools.great_library_compose import Stack

REPO = Path(__file__).resolve().parents[1]


def poll(operation, timeout):
    deadline = time.monotonic() + timeout
    while True:
        try:
            return operation()
        except Exception as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Condition did not become true: {exc}") from exc
            time.sleep(.5)


def ready(base, expected, schema_version=1):
    try:
        with smoke.HTTP.open(base + "/readyz", timeout=12) as response:
            status, raw = response.status, response.read(65536)
    except HTTPError as exc:
        with exc:
            status, raw = exc.code, exc.read(65536)
    body = json.loads(raw)
    smoke.require(status == (200 if expected else 503) and body.get("ok") is expected, "Unexpected readiness: " + str(status))
    smoke.require(body.get("scope") == "persistent_foundation", "Wrong readiness scope")
    deps = body["dependencies"]
    smoke.require(deps["database"]["ok"] is expected and deps["assets"]["ok"] is True, "Wrong dependency readiness")
    if expected:
        smoke.require(deps["database"]["schema_version"] == schema_version, "Wrong schema version")
    return body


def equal(actual, expected):
    smoke.require(actual == expected, "Persisted witness changed")
    return actual


def backup(stack, witness):
    database = stack.compose("exec", "-T", "database", "sh", "-c", 'export PGPASSWORD="$POSTGRES_PASSWORD"; exec pg_dump -h 127.0.0.1 -U great_library -d great_library -Fc', timeout=120)
    assets = stack.compose("exec", "-T", "great-library", "tar", "-C", "/var/lib/great-library/assets", "-cf", "-", witness["sha256"], timeout=120)
    smoke.require(database.startswith(b"PGDMP"), "Invalid PostgreSQL backup")
    # This is a complete backup of the single disposable fixture's asset volume.
    # Never restore arbitrary tar members or accept a user-provided archive.
    with tarfile.open(fileobj=io.BytesIO(assets), mode="r:") as archive:
        members = archive.getmembers()
        smoke.require(len(members) == 1 and members[0].isfile() and members[0].name == witness["sha256"], "Unexpected asset backup contents")
        blob = archive.extractfile(members[0]).read()
        smoke.require(hashlib.sha256(blob).hexdigest() == witness["sha256"], "Asset backup integrity failure")
    return database, assets


def restore_database(stack, data):
    stack.compose("exec", "-T", "database", "sh", "-c", 'export PGPASSWORD="$POSTGRES_PASSWORD"; exec pg_restore -h 127.0.0.1 -U great_library -d great_library --exit-on-error --single-transaction --no-owner --no-privileges', data=data, timeout=120)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-root", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--build-timeout", type=int, default=900)
    args = parser.parse_args(argv)
    if min(args.timeout, args.build_timeout) < 1:
        parser.error("Positive timeouts required")
    run_id = uuid.uuid4().hex
    report = {"schema": "mc.glr01.persistence.v1", "status": "FAIL", "run_id": run_id, "checks": {},
              "not_run": ["publication_api", "identity_authorization", "energy_credit_commerce", "website_builder", "coolify", "production_online_backup"]}
    path = REPO / "runtime/reports/great_library_runtime" / run_id / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    stacks = []

    def check(name, fn):
        print(f"GLR01 {name} BEGIN", flush=True)
        try:
            value = fn()
        except Exception as exc:
            report["checks"][name] = {"status": "FAIL", "reason": str(exc)}
            print(f"GLR01 {name} FAIL {exc}", flush=True)
            raise
        report["checks"][name] = {"status": "PASS", "evidence": value}
        print(f"GLR01 {name} PASS", flush=True)
        return value

    try:
        root = args.runtime_root.resolve()
        smoke.require(not root.is_relative_to(REPO), "Runtime source must remain external")
        report["runtime_root"] = str(root)
        manifest = check("external-manifest", lambda: smoke.read_manifest(root))
        smoke.require(manifest["deployment"].get("mode") == "compose", "GLR01 requires a Compose runtime")
        from main_computer.container_runtime import podman_command_cwd, resolve_container_runtime
        engine = resolve_container_runtime(cwd=REPO, require_compose=True)
        cwd = podman_command_cwd(REPO) if engine.runtime == "podman" else REPO
        def make_stack(suffix=""):
            stack = Stack(engine, root, "mc-glr01-" + run_id + suffix, cwd, build_timeout=args.build_timeout, acceptance=True)
            stacks.append(stack)
            return stack
        schema_version = manifest.get("schema_version", 1)
        source = make_stack()
        check("compose-clean-install", lambda: source.up())
        base = "http://127.0.0.1:" + str(check("loopback-binding", source.port))
        smoke.verify_http(base, manifest, check, args.timeout)
        check("schema-and-assets-ready", lambda: poll(lambda: ready(base, True, schema_version), args.timeout))
        def migrations():
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                result = list(executor.map(lambda _: source.fixture("migrate", run_id), range(2)))
            return equal(result, [{"schema_version": schema_version, "applied": []}] * 2)
        check("migration-concurrent-idempotence", migrations)
        witness = check("persist-record-and-asset", lambda: source.fixture("create", run_id))
        def verify(stack=source):
            return equal(stack.fixture("verify", run_id), witness)
        check("relational-constraints", lambda: source.fixture("constraints", run_id))
        check("read-back-integrity", verify)
        check("database-stop", lambda: source.text("stop", "database"))
        check("database-unavailable-readiness-503", lambda: poll(lambda: ready(base, False, schema_version), args.timeout))
        check("liveness-independent-of-database", lambda: equal(smoke.get(base, "/healthz"), (200, {"ok": True, "runtime_id": "great-library"}))[1])
        check("database-restart", lambda: source.text("start", "database"))
        check("database-recovery", lambda: poll(lambda: ready(base, True, schema_version), args.timeout))
        check("database-recovery-integrity", verify)
        def recreate_app():
            old = source.container_id("great-library")
            source.text("up", "-d", "--no-deps", "--force-recreate", "great-library", timeout=args.build_timeout)
            new = source.container_id("great-library")
            smoke.require(new != old, "Application container was not recreated")
            return {"before": old, "after": new}
        check("application-recreation", recreate_app)
        base = source.base()
        check("application-recreation-ready", lambda: poll(lambda: ready(base, True, schema_version), args.timeout))
        check("application-recreation-integrity", verify)
        def recreate_stack():
            old = [source.container_id(s) for s in ("great-library", "database")]
            source.text("down", timeout=180)  # Deliberately retain named volumes.
            source.up(build=False)
            new = [source.container_id(s) for s in ("great-library", "database")]
            smoke.require(all(a != b for a, b in zip(old, new)), "Stack containers were not recreated")
            return {"before": old, "after": new}
        check("stack-recreation-retain-volumes", recreate_stack)
        base = source.base()
        check("stack-recreation-ready", lambda: poll(lambda: ready(base, True, schema_version), args.timeout))
        check("stack-recreation-integrity", verify)
        snapshots = []
        def capture():
            # No writers exist: only this harness can create the fixture, and it has finished.
            snapshots.extend(backup(source, witness))
            return {"database_sha256": hashlib.sha256(snapshots[0]).hexdigest(), "assets_sha256": hashlib.sha256(snapshots[1]).hexdigest(), "scope": "quiescent-disposable-stack"}
        check("backup-database-and-assets", capture)
        target = make_stack("-restore")
        check("restore-fresh-database", lambda: target.up("database", build=False))
        check("restore-database-ready", lambda: poll(lambda: target.text("exec", "-T", "database", "pg_isready", "-h", "127.0.0.1", "-U", "great_library", "-d", "great_library"), args.timeout))
        check("restore-database-backup", lambda: restore_database(target, snapshots[0]))
        check("restore-application-start", lambda: target.up("great-library"))
        restore_base = target.base()
        check("restore-application-ready", lambda: poll(lambda: ready(restore_base, True, schema_version), args.timeout))
        check("restore-asset-backup", lambda: target.text("exec", "-T", "great-library", "tar", "-C", "/var/lib/great-library/assets", "-xf", "-", data=snapshots[1], timeout=120))
        check("restore-complete-integrity", lambda: verify(target))
        check("source-still-intact", verify)
        report["status"] = "PASS_PERSISTENT_RUNTIME_FOUNDATION"
    except Exception as exc:
        report["reason"] = str(exc)
    finally:
        for stack in reversed(stacks):
            try:
                check("cleanup-" + ("restore" if stack.project.endswith("-restore") else "source"), stack.cleanup)
            except Exception:
                report["status"] = "FAIL"
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"GLR01 {report['status']} report={path}", flush=True)
    return 0 if report["status"] == "PASS_PERSISTENT_RUNTIME_FOUNDATION" else 1


if __name__ == "__main__":
    raise SystemExit(main())
