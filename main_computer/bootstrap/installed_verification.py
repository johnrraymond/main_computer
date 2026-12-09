"""One read-only verification boundary for lifecycle callers, including rollback.

Execute the selected build's own manifest-bound verifier. Keep every attempt;
never restart services, replay a mutation, alter a manifest, or synthesize PASS.
This driver is loaded from the invoking Setup package (not the restored tree).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import threading
import time
from uuid import uuid4

MANIFEST = 'scripts/windows/post-install-manifest.json'
VERIFIER = 'scripts/windows/verify-main-computer-installation.ps1'
PY_VERIFIER = 'scripts/windows/post-install-verify.py'
LAUNCHER = 'runtime/start_stop/main-computer-launcher.json'
RECORD = 'runtime/main-computer-install.json'
CHECKS = frozenset('platform critical-file-integrity installed-launcher installation-record install-migrations python-dependencies selected-container-runtime registered-installation authentication-file-acl trusted-https-and-proof anonymous-denied authentication-and-cookie authenticated-session canonical-worker-shell protected-backend-api disposable-session-revoked https-authenticated-operation direct-backend-denial'.split())
NOT_RUN = frozenset(('canonical-worker-shell', 'protected-backend-api', 'direct-backend-denial'))
OPERATION = 'https-authenticated-operation'
MODES = ('debug', 'safe', 'unleashed')


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def safe(path):
    # Reject both symlinks and Windows junctions/reparse points, including
    # ancestors of files that do not yet exist.
    for p in (path, *path.parents):
        try:
            s = p.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(s.st_mode) and not (getattr(s, 'st_file_attributes', 0) & 0x400),
                'VERIFY_READINESS_REDIRECTED_PATH')
    return path


def read(path):
    return json.loads(safe(path).read_text(encoding='utf-8-sig'))


def sha(path):
    with safe(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def snapshot(root, mode, expected):
    manifest = read(root / MANIFEST)
    digest = sha(root / MANIFEST)
    require(manifest.get('schema') == 'mc.post-install-manifest.v1' and
            re.fullmatch(r'[a-f0-9]{32}', str(manifest.get('build_id', ''))) and
            (expected is None or digest == expected), 'VERIFY_READINESS_MANIFEST_MISMATCH')
    for rel in (VERIFIER, PY_VERIFIER):
        require(sha(root / rel) == manifest['files'].get(rel), 'VERIFY_READINESS_VERIFIER_HASH_MISMATCH')
    launcher = read(root / LAUNCHER)
    record = read(root / RECORD)
    require(mode in MODES and launcher.get('schema_version') == 1 and
            launcher.get('tree_kind') == 'installed' and launcher.get('mode') == record.get('mode') == mode and
            Path(launcher['install_root']).resolve() == Path(record['install_root']).resolve() == root.resolve() and
            Path(launcher['venv_python']).resolve() == Path(record['venv_python']).resolve(),
            'VERIFY_READINESS_INSTALLATION_MISMATCH')
    return (manifest['build_id'], digest, sha(root / LAUNCHER), sha(root / RECORD))


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def receipt_kind(r, code, mode, build, digest, started):
    """Only the exact observed readiness failure is eligible for retry.

    Historical verifiers collapse incomplete HTML and HTTP errors into one
    reason. For those receipts, retry the *entire* verifier after its disposable
    session was revoked. New verifiers distinguish denial and unexpected HTTP.
    """
    require(r.get('schema') == 'mc.post-install-verification.v1' and r.get('scope') == 'installed-baseline' and
            r.get('mode') == mode and r.get('build_id') == build and r.get('manifest_sha256') == digest and
            r.get('financial_replay') is False and r.get('release_approval') is False and
            started <= stamp(r['started_at']) <= stamp(r['finished_at']) <= datetime.now(timezone.utc) and
            set(r['checks']) == CHECKS, 'VERIFY_READINESS_RECEIPT_MISMATCH')
    checks = r['checks']
    if code == 0 and r.get('status') == 'PASS' and all(v == {'status':'PASS'} for v in checks.values()):
        return 'PASS'
    if (code == 1 and r.get('status') == 'FAIL' and
            checks[OPERATION] == {'status':'FAIL','reason':'WORKER_CANONICAL_SHELL_UNAVAILABLE'} and
            all(checks[k] == {'status':'NOT_RUN'} for k in NOT_RUN) and
            all(checks[k] == {'status':'PASS'} for k in CHECKS - NOT_RUN - {OPERATION})):
        return 'READINESS'
    return 'FAIL'


def invoke(command, *, cwd):
    return subprocess.run(command, cwd=cwd, check=False).returncode


def run_with_heartbeat(runner, command, *, cwd):
    # Do not terminate a verifier mid-session: its finally block revokes the
    # disposable session. Its individual probes have their own deadlines.
    done = threading.Event()
    start = time.monotonic()
    def heartbeat():
        while not done.wait(10):
            print(f'MC READINESS WAIT native-verifier elapsed={time.monotonic()-start:.0f}s', flush=True)
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        return runner(command, cwd=cwd)
    finally:
        done.set()
        thread.join()


def verify_installed(root, mode, *, expected=None, report=None, runner=invoke,
                     clock=time.monotonic, sleep=time.sleep, retry_seconds=240, max_attempts=6):
    root = Path(root).absolute()
    print(f'MC READINESS START mode={mode} root={root}', flush=True)
    safe(root)
    bound = snapshot(root, mode, expected)
    build, digest, _, _ = bound
    directory = root / 'runtime/reports/post-install-verification'
    report = Path(report).absolute() if report else directory / (uuid4().hex + '.json')
    safe(report)
    require(report.parent == directory and not report.exists() and report.suffix == '.json',
            'VERIFY_READINESS_REPORT_PATH')
    attempts = directory / 'readiness-attempts' / uuid4().hex
    safe(attempts)
    attempts.mkdir(parents=True, exist_ok=False)
    began = clock()
    print(f'MC READINESS BEGIN mode={mode} build={build} report={report}', flush=True)
    for number in range(1, max_attempts + 1):
        require(snapshot(root, mode, digest) == bound, 'VERIFY_READINESS_INSTALLATION_CHANGED')
        attempt = attempts / f'{number:02d}.json'
        print(f'MC READINESS ATTEMPT {number}/{max_attempts} report={attempt}', flush=True)
        started = datetime.now(timezone.utc)
        code = run_with_heartbeat(runner, ['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(root / VERIFIER),
                       '-ExpectedManifestSha256',digest,'-ReportPath',str(attempt)], cwd=root)
        require(snapshot(root, mode, digest) == bound, 'VERIFY_READINESS_INSTALLATION_CHANGED')
        require(attempt.is_file(), 'VERIFY_READINESS_NATIVE_REPORT_MISSING')
        raw = safe(attempt).read_bytes()
        try:
            kind = receipt_kind(json.loads(raw.decode('utf-8-sig')), code, mode, build, digest, started)
        except (AttributeError, KeyError, TypeError, ValueError, RuntimeError):
            # Preserve malformed or launch-failure evidence as the final report,
            # but never retry it or treat it as a valid native receipt.
            kind = 'FAIL'
        remaining = retry_seconds - (clock() - began)
        if kind == 'READINESS' and number < max_attempts and remaining > 15:
            print(f'MC READINESS RETRY worker-shell; previous session revoked; next attempt in 15s', flush=True)
            sleep(15)
            if clock() - began < retry_seconds:
                continue
        # Publish the unaltered final receipt; previous attempts stay private to
        # this invocation's subdirectory and never masquerade as terminal FAIL.
        safe(report)
        with report.open('xb') as f:
            f.write(raw)
        print(f'MC READINESS {"PASS" if kind == "PASS" else "FAIL"} report={report}', flush=True)
        require(kind == 'PASS', f'VERIFY_READINESS_NATIVE_FAILED: {VERIFIER} report={report}')
        return report
    raise RuntimeError('VERIFY_READINESS_NO_ATTEMPTS')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--mode', choices=MODES, required=True)
    p.add_argument('--expected-manifest-sha256')
    p.add_argument('--report-path', type=Path)
    a = p.parse_args()
    try:
        verify_installed(a.root, a.mode, expected=a.expected_manifest_sha256, report=a.report_path)
        return 0
    except Exception as exc:
        print(f'MC READINESS FAIL {type(exc).__name__}: {exc}', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
