"""Run the production data-recovery use cases against disposable installations."""
from __future__ import annotations
import sys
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


def main():
    directory = ROOT / 'runtime/reports/install-recovery-smoke' / uuid4().hex
    directory.mkdir(parents=True, exist_ok=False)
    report, xml, log = (directory/n for n in ('report.json','pytest.xml','pytest.log'))
    result = {'schema':'mc.install-recovery-smoke.v1','scope':'disposable-installations-real-storage',
              'native_installed_lifecycle':False,'live_state_mutated':False,'financial_replay':False,
              'started_at':R.now(),'status':'FAIL','junit':str(xml),'log':str(log)}
    print(f'RC04R2E report={report}', flush=True)
    R.atomic_json(report,{**result,'status':'RUNNING'})
    try:
        with visible_run():
            r = run_command([sys.executable,'-u','-m','pytest','-vv','-ra','--confcutdir=tests',
                             '-p','tools.install_recovery_smoke','-o','addopts=',
                             '-o','faulthandler_timeout=60', '--durations=10',
                             *TESTS,f'--junitxml={xml}'], cwd=ROOT, timeout_seconds=None, log_path=log, check=False)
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
    except KeyboardInterrupt:
        result['status']='INTERRUPTED'
        result['error']='Interrupted by operator; inspect the last test in pytest.log'
        print('RC04R2E INTERRUPTED by operator',flush=True)
    except Exception as exc:
        result['error']=f'{type(exc).__name__}: {exc}'
        print(f'RC04R2E ERROR {result["error"]}',flush=True)
    result['finished_at']=R.now()
    R.atomic_json(report,result)
    print(f'RC04R2E {result["status"]} recovery={result.get("recovery_passed",0)}/{result.get("recovery_cases",0)} '
          f'rollback={result.get("rollback_passed",0)}/{result.get("rollback_cases",0)} cleanup={result.get("cleanup_passed",0)}/{result.get("cleanup_cases",0)} user_files={result.get("user_file_passed",0)}/{result.get("user_file_cases",0)} passed={result.get("passed",0)} skipped={len(result.get("skipped",[]))} report={report}',flush=True)
    return 0 if result['status']=='PASS' else 1


if __name__=='__main__':
    raise SystemExit(main())
