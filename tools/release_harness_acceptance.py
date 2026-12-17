"""RC01 instrumentation acceptance, independent of product readiness.

Runs only the fixed, disposable regression suite. No candidate review,
financial replay, live deployment, wallet signing, release tag or publication.
This is NOT a release-certificate producer. Missing production drivers remain
explicitly reported rather than being hidden behind a green test count.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import uuid

ROOT=Path(__file__).resolve().parents[1]
BASE=Path('runtime/reports/release-harness-acceptance')
SCHEMA='mcel.release-harness-acceptance.v1'
TARGETS=(
    'tests/test_rc01_harness.py',
    'tests/test_f3g1b9d_release_candidate.py',
    'tests/test_release_acceptance.py',
    'tests/test_release_preflight.py',
    'tests/test_release_certification_checks.py',
    'tests/test_fa01_acceptance.py',
    'tests/test_fa02_financial_acceptance.py',
    'tests/test_fa03a_auth_persistence.py',
    'tests/test_fa03b_slh_acceptance.py',
    'tests/test_fa04_seh_acceptance.py',
    'tests/test_fa06_fa08_acceptance.py',
    'tests/test_fa10b_acceptance.py',
    'tests/test_fa11_acceptance.py',
    'tests/test_fa12_evidence_scope.py',
    'tests/test_fa12_reconcile_completed.py',
    'tests/test_fa12_supervisor.py',
    'tests/test_mcel_application_authority.py',
    'tests/test_mcel_truth_audit.py::test_default_check_uses_truth_gate_blocking_findings_only',
    'tests/test_mcel_truth_audit.py::test_opt_in_runtime_and_acceptance_policies_have_separate_codes',
    'tests/test_mcel_truth_audit.py::test_loader_failure_is_an_audit_integrity_failure',
    'tests/test_mcel_truth_audit.py::test_required_repository_match_rejects_unbound_evidence',
    'tests/test_mcel_truth_audit.py::test_release_gate_enables_complete_evidence_policy',
    'tests/test_mcel_truth_audit.py::test_partial_evidence_has_distinct_release_gate_reason',
    'tests/test_mcel_truth_audit.py::test_stale_runtime_evidence_has_distinct_reason',
    'tests/test_install_root_archive_preservation.py',
)
# This exact list is deliberately not derived from user supplied flags.
# Only the known OS-specific link probes may be inapplicable. No missing
# dependency, skipped proof, xfail or test deselection is a passing witness.
WINDOWS_LINK_SKIPS={
    'tests/test_release_certification_checks.py::test_source_symlink_outside_refused',
}

# These are outstanding implementation obligations, not run-time missing
# evidence. Full harness acceptance must not be claimed until removed through
# substantive implemented validators and real drivers.
UNIMPLEMENTED=(
    'complete-original-deployed-artifact-equivalence',
    'actual-clean-windows-installation-driver',
    'actual-upgrade-backup-restore-rollback-driver',
    'integrated-critical-defect-security-and-endurance-validation',
    'publication-integrity-and-postrelease-driver',
)

@contextmanager
def visible_stage(stage, *, interval=10.0):
    """Report liveness even during hashing, collection or one slow test."""
    start=time.monotonic()
    stopped=threading.Event()
    print(f'RC01 HARNESS {stage} BEGIN',flush=True)
    def heartbeat():
        while not stopped.wait(interval):
            print(f'RC01 HARNESS {stage} RUNNING elapsed={time.monotonic()-start:.0f}s',flush=True)
    thread=threading.Thread(target=heartbeat,daemon=True)
    thread.start()
    try:
        yield
    except BaseException:
        print(f'RC01 HARNESS {stage} INTERRUPTED elapsed={time.monotonic()-start:.1f}s',flush=True)
        raise
    else:
        print(f'RC01 HARNESS {stage} END elapsed={time.monotonic()-start:.1f}s',flush=True)
    finally:
        stopped.set()
        thread.join()


class Recorder:
    def __init__(self):
        self.collected=[]; self.reports={}; self.collection_errors=[]; self.deselected=[]
    def pytest_collection_finish(self,session):
        self.collected=[i.nodeid for i in session.items]
    def pytest_deselected(self,items):
        self.deselected.extend(i.nodeid for i in items)
    def pytest_collectreport(self,report):
        if report.failed:
            self.collection_errors.append(report.nodeid)
    def pytest_runtest_logreport(self,report):
        self.reports.setdefault(report.nodeid,[]).append({'phase':report.when,'outcome':report.outcome,
            'xfail':bool(getattr(report,'wasxfail',False)),
            'skip_reason':str(report.longrepr)[-300:] if report.skipped else ''})


def child(path):
    import pytest
    recorder=Recorder()
    # Ignore inherited PYTEST_ADDOPTS, plugins are required only when actually
    # used by these suites. Prevent a user selection from creating a partial PASS.
    os.environ.pop('PYTEST_ADDOPTS',None)
    code=pytest.main(['-vv','--confcutdir=tests','-o','addopts=',*TARGETS],plugins=[recorder])
    result={'returncode':int(code),'collected':recorder.collected,'reports':recorder.reports,
            'collection_errors':recorder.collection_errors,'deselected':recorder.deselected}
    path.write_text(json.dumps(result,sort_keys=True),encoding='utf-8')
    return int(code)


def validate_execution(row, *, platform):
    """Require every collected test to have exactly one passing lifecycle."""
    try:
        collected=row['collected']; reports=row['reports']
        if (type(row['returncode']) is not int or row['returncode']!=0 or row['collection_errors'] or row['deselected']
                or not collected or len(set(collected))!=len(collected) or set(reports)!=set(collected)
                or any(not any(node==t or node.startswith(t+'::') or node.startswith(t+'[') for node in collected) for t in TARGETS)
                or any(not any(node==t or node.startswith(t+'::') or node.startswith(t+'[') for t in TARGETS) for node in collected)):
            return False,[]
        skips=[]
        for node in collected:
            stages=reports[node]
            if any(x['xfail'] for x in stages): return False,[]
            phases=[(x['phase'],x['outcome']) for x in stages]
            if phases==[('setup','passed'),('call','passed'),('teardown','passed')]: continue
            if (platform=='nt' and node in WINDOWS_LINK_SKIPS and phases in (
                [('setup','passed'),('call','skipped'),('teardown','passed')],
                [('setup','skipped'),('teardown','passed')])
                and any('symlink' in x['skip_reason'].lower() for x in stages if x['outcome']=='skipped')):
                skips.append(node);continue
            return False,[]
        return True,sorted(skips)
    except (KeyError,TypeError,AttributeError,ValueError):
        return False,[]


def source_witness(root, result):
    from tools.release_harness_source import PROCESS_TIMEOUT, POLICY
    code=subprocess.run([sys.executable,'-u','-m','tools.release_harness_acceptance',
                         '--source-child',str(result)],cwd=root,timeout=PROCESS_TIMEOUT,check=False).returncode
    row=json.loads(result.read_text(encoding='utf-8'))
    if code!=0 or row.get('status')!='PASS' or row.get('policy')!=POLICY:
        raise ValueError(row.get('reason','SOURCE_WITNESS_FAILED'))
    digest=row.get('digest')
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('INVALID_SOURCE_WITNESS')
    return row


def run(root=ROOT):
    from tools.release_acceptance import write_json
    folder=root/BASE/uuid.uuid4().hex;folder.mkdir(parents=True,exist_ok=False)
    print('RC01 HARNESS report='+str(folder/'report.json'),flush=True)
    row={'schema':SCHEMA,'started_at':datetime.now(timezone.utc).isoformat(),
         'scope':'instrumentation-regression-only','targets':list(TARGETS),
         'platform':os.name,'unimplemented':list(UNIMPLEMENTED),'release_approval':False,'financial_replay':False,
         'regression_passed':False,'source_unchanged':False}
    stage='source-before'
    try:
        with tempfile.TemporaryDirectory(prefix='rc01-harness-') as tmp:
            with visible_stage(stage):
                witness=source_witness(root,Path(tmp)/'source-before.json')
            row['source_before']=witness['digest'];row['source_before_witness']=witness
            stage='regression-suite'
            result=Path(tmp)/'execution.json'
            with visible_stage('regression-suite (timeout=600s)'):
                code=subprocess.run([sys.executable,'-u','-m','tools.release_harness_acceptance','--child',str(result)],cwd=root,timeout=600,check=False).returncode
            execution=json.loads(result.read_text(encoding='utf-8'))
            ok,skips=validate_execution(execution,platform=os.name)
            row.update(execution=execution,allowed_platform_skips=skips,regression_passed=ok and code==0)
            stage='source-after'
            with visible_stage(stage):
                witness=source_witness(root,Path(tmp)/'source-after.json')
            row['source_after']=witness['digest'];row['source_after_witness']=witness
            row['source_unchanged']=row['source_before']==row['source_after']
    except (OSError,ValueError,TypeError,subprocess.SubprocessError,KeyboardInterrupt) as exc:
        row.update(error_class=type(exc).__name__,error_stage=stage,error_reason=str(exc))
        print('RC01 HARNESS execution-error='+type(exc).__name__+' stage='+stage+' reason='+str(exc),flush=True)
    row['status']=('PASS_IMPLEMENTED_HARNESS' if row.get('regression_passed') and row['source_unchanged'] else 'BLOCKED')
    row['full_harness_status']='INCOMPLETE' if UNIMPLEMENTED else row['status']
    row['finished_at']=datetime.now(timezone.utc).isoformat()
    write_json(folder/'report.json',row)
    print('RC01 HARNESS',row['status'],'full='+row['full_harness_status'],
          'tests='+str(len(row.get('execution',{}).get('collected',[]))), 'report='+str(folder/'report.json'),flush=True)
    return 0 if row['status']=='PASS_IMPLEMENTED_HARNESS' else 2


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--source-child',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args(argv)
    if args.source_child:
        from tools.release_harness_source import child as scan_child
        return scan_child(args.source_child)
    return child(args.child) if args.child else run()

if __name__=='__main__':sys.exit(main())
