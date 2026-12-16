"""Run the production data-recovery use cases against disposable installations."""
from __future__ import annotations
from main_computer.release_diagnostics import exception_detail
import sys
import ast
import re
import argparse
import hashlib
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree
from main_computer.bootstrap import data_recovery as R
from main_computer.bootstrap.process import run_command

ROOT = Path(__file__).resolve().parents[1]
TESTS = (
    'tests/test_install_user_file_revert.py',
    'tests/test_install_recovery_inventory.py',
    'tests/test_install_software_rollback.py',
    'tests/test_install_data_recovery.py',
    'tests/test_install_migrations.py',
    'tests/test_install_state_migrations.py',
    'tests/test_managed_install_upgrade.py',
    'tests/test_install_gateway_listener_scope.py',
    'tests/test_install_root_archive_preservation.py',
    'tests/test_mcel_durable_export_receipts.py',
)


# Same disposable tests, with the existing readiness/installer suite added
# for release evidence. This never invokes Setup.exe on an installed slot.
RELEASE_TESTS = TESTS + (
    'tests/test_installed_readiness_boundary.py',
    'tests/test_post_install_verification.py',
    'tests/test_installer_recovery_integration.py',
    'tests/test_windows_nsis_installer_v7_host_requirements.py',
)
RELEASE_BASE = Path('runtime/reports/install-release-fixtures')


# This scope is for the disposable fixture campaign, not the installed
# executable or full release. The selected suite uses real bootstrap/storage
# code but not the other top-level pytest modules or certification consumers.
# Keep all shared runtime, scripts, configuration, documentation, test support
# and unknown tool inputs. In particular, do not exclude production code by app.
RELEASE_FIXTURE_SOURCE_SCOPE = 'mc.install-release-fixtures-source.v1'
_CERTIFICATION_CONSUMERS = frozenset({
    'tools/release_acceptance.py', 'tools/release_application_gate.py',
    'tools/release_certification_checks.py', 'tools/release_proof_provenance.py',
    'main_computer/mcel_acceptance_runner.py', 'main_computer/mcel_truth_audit.py',
    'pretty_docs/release-acceptance-0.1.0.md',
    'pretty_docs/release-acceptance-0.1.0-patch-plan.md',
    'pretty_docs/release-acceptance-0.1.0-evidence.md',
})


def release_fixture_includes(relative):
    path = relative.as_posix()
    if path in _CERTIFICATION_CONSUMERS:
        return False
    # All cross-imported test helpers in this campaign are themselves selected.
    # Keep nested fixtures, conftest, and all non-test-module support files.
    if (len(relative.parts) == 2 and relative.parts[0] == 'tests'
            and relative.name.startswith('test_') and relative.suffix == '.py'):
        return path in RELEASE_TESTS
    return True


def release_fixture_digest(manifest):
    from tools.release_diagnosis import source_manifest_digest
    return source_manifest_digest({'scope': RELEASE_FIXTURE_SOURCE_SCOPE,
                                   'selectors': list(RELEASE_TESTS), 'files': manifest})


def _assert_fixture_test_scope(root, manifest):
    # Fail closed if a future selected test adds a direct dependency on a
    # test module or review consumer outside this audited scope. Include the
    # known inline subprocess import form. This is not a general import tracer.
    for relative in (*RELEASE_TESTS, 'tests/conftest.py'):
        raw = (Path(root)/relative).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest.get(relative):
            raise ValueError('INSTALL_FIXTURE_TEST_INPUT_CHANGED: '+relative)
        text = raw.decode('utf-8-sig')
        modules = []
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules.append(node.module or '')
                modules.extend(f'{node.module or ""}.{alias.name}' for alias in node.names)
        modules.extend(re.findall(r'(?m)^\s*(?:from|import)\s+(test_\w+)',text))
        for name in modules:
            if name.startswith(('test_', 'tests.test_')):
                dependency = 'tests/'+name.removeprefix('tests.').split('.')[0]+'.py'
                if dependency not in RELEASE_TESTS:
                    raise ValueError('INSTALL_FIXTURE_TEST_DEPENDENCY_OUT_OF_SCOPE: '+dependency)
            elif name.startswith(('main_computer.', 'tools.')):
                dependency = name.replace('.','/')+'.py'
                if not release_fixture_includes(Path(dependency)):
                    raise ValueError('INSTALL_FIXTURE_TEST_DEPENDENCY_OUT_OF_SCOPE: '+dependency)


def release_fixture_snapshot(root):
    from tools.release_harness_source import scan
    result = scan(root, progress=lambda message: print(message, flush=True),
                  include_file_digests=True, include_path=release_fixture_includes)
    manifest = result['file_digests']
    if not set((*RELEASE_TESTS, 'tests/conftest.py')) <= manifest.keys():
        raise ValueError('INSTALL_FIXTURE_SOURCE_SELECTORS_MISSING')
    _assert_fixture_test_scope(root, manifest)
    return {'digest': release_fixture_digest(manifest), 'manifest': manifest}


def release_source_digest(root):
    # Compatibility only: v1 historical receipts recorded the whole harness
    # digest with no per-file manifest. Never reinterpret it as a scoped hash.
    from tools.release_harness_source import scan
    return scan(root, progress=lambda message: print(message, flush=True))['digest']


# Loaded as a pytest plugin in the child. A newline is essential because the
# shared subprocess runner streams complete lines, not partial terminal dots.
def pytest_runtest_logstart(nodeid, location):
    print(f'RC04R2E TEST BEGIN {nodeid}', flush=True)


@contextmanager
def visible_run(*, interval=10.0):
    start = time.monotonic()
    done = threading.Event()
    def heartbeat():
        while not done.wait(interval):
            print(f'RC04R2E pytest RUNNING elapsed={time.monotonic()-start:.0f}s '
                  ' (see last TEST BEGIN; no execution deadline)', flush=True)
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-fixtures', action='store_true',
                        help='Run the existing recovery and installed-readiness fixtures with source-bound evidence (Windows only).')
    args = parser.parse_args(argv)
    if args.release_fixtures and sys.platform != 'win32':
        print('RC04R2E BLOCKED RELEASE_FIXTURES_REQUIRE_WINDOWS', flush=True)
        return 2
    tests = RELEASE_TESTS if args.release_fixtures else TESTS
    directory = ROOT / (RELEASE_BASE if args.release_fixtures else Path('runtime/reports/install-recovery-smoke')) / uuid4().hex
    directory.mkdir(parents=True, exist_ok=False)
    report, xml, log = (directory/n for n in ('report.json','pytest.xml','pytest.log'))
    result = {'schema':'mc.install-recovery-smoke.v1','scope':'disposable-installations-real-storage',
              'native_installed_lifecycle':False,'live_state_mutated':False,'financial_replay':False,
              'started_at':R.now(),'status':'FAIL','junit':str(xml),'log':str(log)}
    if args.release_fixtures:
        result.update(release_fixtures=True, platform=sys.platform, selectors=list(tests))
    print(f'RC04R2E report={report}', flush=True)
    R.atomic_json(report,{**result,'status':'RUNNING'})
    before = None
    try:
        if args.release_fixtures:
            try:
                before = release_fixture_snapshot(ROOT)
                result.update(source_scope=RELEASE_FIXTURE_SOURCE_SCOPE,
                              source_before=before['digest'], source_manifest=before['manifest'])
            except (OSError, ValueError, RuntimeError) as exc:
                result['source_baseline_error'] = f'{type(exc).__name__}: {exc}'
                print('RC04R2E SOURCE_UNVERIFIED; continuing tests: '+result['source_baseline_error'],flush=True)
        # Prevent a user-local pytest filter from silently deselecting release
        # cases. Normal standalone recovery invocation retains its environment.
        kwargs = {'env': {k:v for k,v in os.environ.items() if k != 'PYTEST_ADDOPTS'}} if args.release_fixtures else {}
        with visible_run():
            r = run_command([sys.executable,'-u','-m','pytest','-vv','-ra','--confcutdir=tests',
                             '-p','tools.install_recovery_smoke','-o','addopts=',
                             '-o','faulthandler_timeout=60', '--durations=10',
                             *tests,f'--junitxml={xml}'], cwd=ROOT, timeout_seconds=None, log_path=log, check=False, **kwargs)
        result['exit_code'] = r.exit_code
        cases = ElementTree.parse(xml).getroot().findall('.//testcase')
        failures, skipped = [], []
        for case in cases:
            name = case.attrib.get('classname','')+'::'+case.attrib.get('name','')
            bad = case.find('failure')
            if bad is None: bad = case.find('error')
            if bad is not None:
                failures.append({'test':name,'reason':bad.attrib.get('message',''),'detail':bad.text})
            elif case.find('skipped') is not None:
                skipped.append(name)
        recovery = [case for case in cases if case.attrib.get('classname','').endswith('test_install_data_recovery')]
        recovery_pass = sum(not any(case.find(k) is not None for k in ('failure','error','skipped')) for case in recovery)
        rollback = [case for case in cases if case.attrib.get('classname','').endswith('test_install_software_rollback')]
        rollback_pass = sum(not any(case.find(k) is not None for k in ('failure','error','skipped')) for case in rollback)
        cleanup = [case for case in cases if case.attrib.get('classname','').endswith('test_install_recovery_inventory')]
        cleanup_pass = sum(not any(case.find(k) is not None for k in ('failure','error','skipped')) for case in cleanup)
        file_cases = [case for case in cases if case.attrib.get('classname','').endswith('test_install_user_file_revert')]
        file_pass = sum(not any(case.find(k) is not None for k in ('failure','error','skipped')) for case in file_cases)
        result.update(user_file_cases=len(file_cases),user_file_passed=file_pass,cleanup_cases=len(cleanup),cleanup_passed=cleanup_pass,rollback_cases=len(rollback),rollback_passed=rollback_pass,total=len(cases),passed=len(cases)-len(failures)-len(skipped),skipped=skipped,
                      failures=failures,recovery_cases=len(recovery),recovery_passed=recovery_pass)
        if r.exit_code==0 and recovery_pass==len(recovery) and len(recovery)>=22 and rollback_pass==len(rollback) and len(rollback)>=34 and cleanup_pass==len(cleanup) and len(cleanup)>=15 and file_pass==len(file_cases) and len(file_cases)>=12 and not failures and not skipped:
            result['status']='PASS'
        result['functional_result'] = result['status']
        if args.release_fixtures:
            # Bind the exact executed XML and reject source drift even on a
            # successful suite. No installed-executable claim is made here.
            result['junit_sha256'] = hashlib.sha256(xml.read_bytes()).hexdigest()
            after = None
            try:
                after = release_fixture_snapshot(ROOT)
                result['source_after'] = after['digest']
            except (OSError, ValueError, RuntimeError) as exc:
                result['source_final_error'] = f'{type(exc).__name__}: {exc}'
            if before is None or after is None:
                result.update(status='FAIL', error='SOURCE_STABILITY_UNVERIFIED')
            elif result['source_before'] != result['source_after']:
                old, new = before['manifest'], after['manifest']
                result.update(status='FAIL', error='SOURCE_CHANGED_DURING_RUN',
                              changed_paths_during_run=sorted(p for p in old.keys() | new.keys()
                                                              if old.get(p) != new.get(p)))
    except KeyboardInterrupt:
        result['status']='INTERRUPTED'
        result['error']='Interrupted by operator; inspect the last test in pytest.log'
        print('RC04R2E INTERRUPTED by operator',flush=True)
    except Exception as exc:
        result['status']='FAIL'
        result.update(exception_detail(exc)); result['error']=result['error_message']
        print(f'RC04R2E ERROR {result["error"]}',flush=True)
    result['finished_at']=R.now()
    R.atomic_json(report,result)
    print(f'RC04R2E {result["status"]} functional={result.get("functional_result","NOT_VERIFIED")} evidence={result.get("error",result["status"])} recovery={result.get("recovery_passed",0)}/{result.get("recovery_cases",0)} '
          f'rollback={result.get("rollback_passed",0)}/{result.get("rollback_cases",0)} cleanup={result.get("cleanup_passed",0)}/{result.get("cleanup_cases",0)} user_files={result.get("user_file_passed",0)}/{result.get("user_file_cases",0)} passed={result.get("passed",0)} skipped={len(result.get("skipped",[]))} report={report}',flush=True)
    return 0 if result['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
