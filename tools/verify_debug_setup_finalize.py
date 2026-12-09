"""RC04I4C: close a committed final Upgrade without invoking Setup again."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED
from main_computer.bootstrap import upgrade as U

REPO = Path(__file__).resolve().parents[1]
MANIFEST = 'scripts/windows/post-install-manifest.json'
LAUNCHER = 'runtime/start_stop/main-computer-launcher.json'
CHECKS = set('platform critical-file-integrity installed-launcher installation-record install-migrations python-dependencies selected-container-runtime registered-installation authentication-file-acl trusted-https-and-proof anonymous-denied authentication-and-cookie authenticated-session disposable-session-revoked canonical-worker-shell protected-backend-api https-authenticated-operation direct-backend-denial'.split())
PREFIX = ['create-fixtures','backup','modify-and-delete','restore','restore-verification','upgrade','edit-after-upgrade','revert','revert-verification','reupgrade']


@contextmanager
def progress(label):
    """Expose expensive read-only checks without imposing an unsafe deadline."""
    start = time.monotonic()
    stop = threading.Event()
    print(f'RC04I4C BEGIN {label}', flush=True)
    def heartbeat():
        while not stop.wait(10):
            print(f'RC04I4C WAIT {label} elapsed={time.monotonic()-start:.0f}s', flush=True)
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        print(f'RC04I4C END {label} elapsed={time.monotonic()-start:.1f}s', flush=True)


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def now():
    return datetime.now(timezone.utc).isoformat()


def stamp(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))


def same(a,b):
    return Path(a).resolve() == Path(b).resolve()


def read(p):
    U.check_ancestry(p)
    return U.read_json(p)


def sha(p):
    U.check_ancestry(p)
    require(p.is_file(), f'MISSING_FILE: {p}')
    return U.sha(p)


def scope_report(repo, row, campaign, op):
    p = Path(row['path_report'])
    require(same(p.parent, repo/'runtime/reports/setup-path-verification'), 'PATH_REPORT_SCOPE')
    v = read(p)
    require(v.get('schema')=='mc.setup-path-verification.v1' and v.get('mode')=='debug' and
            v.get('operation')==op and p.stem==v.get('run_id') and
            v.get('financial_replay') is False and v.get('release_approval') is False and
            v.get('setup_sha256')==campaign['setup_sha256'] and same(v['setup'],campaign['setup']) and
            stamp(row['started_at'])<=stamp(v['started_at'])<=stamp(v['finished_at'])<=stamp(row['finished_at']),
            'PATH_REPORT_IDENTITY')
    return v


def check_health(report, build, manifest):
    require(report.get('schema')=='mc.post-install-verification.v1' and report.get('scope')=='installed-baseline' and
            report.get('status')=='PASS' and report.get('mode')=='debug' and report.get('build_id')==build and
            report.get('manifest_sha256')==manifest and report.get('financial_replay') is False and
            report.get('release_approval') is False and set(report['checks'])==CHECKS and
            all(v.get('status')=='PASS' for v in report['checks'].values()), 'NATIVE_VERIFICATION_FAILED')


def native(root, build, digest):
    manifest = read(root/MANIFEST)
    for rel in ('scripts/windows/verify-main-computer-installation.ps1','scripts/windows/post-install-verify.py'):
        require(sha(root/rel)==manifest['files'][rel], 'INSTALLED_VERIFIER_HASH_MISMATCH')
    report = root/'runtime/reports/post-install-verification'/('setup-finalize-'+uuid4().hex+'.json')
    U.check_ancestry(report)
    started = datetime.now(timezone.utc)
    from main_computer.bootstrap.installed_verification import verify_installed
    verify_installed(root, 'debug', expected=digest, report=report)
    r=read(report)
    check_health(r,build,digest)
    require(stamp(r['started_at'])>=started, 'STALE_NATIVE_VERIFICATION')
    return report


def validate(repo, root, report):
    c=read(report)
    ident=c['run_id']
    require(re.fullmatch('[0-9a-f]{32}',ident) and same(report,repo/'runtime/reports/setup-functional'/ident/'report.json') and
            c.get('schema')=='mc.debug-setup-functional.v1' and c.get('scope')=='installed-debug-executable-paths' and
            c.get('status')=='FAIL' and c.get('mode')=='debug' and c.get('financial_replay') is False and
            c.get('release_approval') is False and same(c['root'],root) and c.get('distinct_builds_exercised') is True and
            c.get('install_path_exercised') is False, 'CAMPAIGN_IDENTITY_MISMATCH')
    rows=c['stages']
    require([v['name'] for v in rows]==PREFIX and all(v['status']==('FAIL' if v['name'] in ('restore','revert','reupgrade') else 'PASS') for v in rows), 'UNSUPPORTED_FINAL_CHECKPOINT')
    r={v['name']:v for v in rows}
    a=c['initial_build']; b=r['upgrade']['result']['build']; v=r['revert-verification']['result']
    require(a!=b and v['build']==a and v['upgraded_build']==b and v['data_committed'] is True and v['startup_verified'] is True and
            r['restore-verification']['result']['data_committed'] is True and r['restore-verification']['result']['startup_verified'] is True and
            r['restore-verification']['result']['restored']==r['create-fixtures']['result'] and r['upgrade']['result']['fixtures']==r['create-fixtures']['result'] and
            r['upgrade']['result']['before_build']==a, 'PRIOR_CHECKPOINT_MISMATCH')
    setup=Path(c['setup']); require(same(setup,repo/'release_reports/installer-nsis-experimental-v7/MainComputer-0.1.0-Setup.exe') and sha(setup)==c['setup_sha256'], 'SETUP_CHANGED')
    p=scope_report(repo,r['reupgrade'],c,'upgrade')
    require(p['status']=='FAIL' and p['reason']=='SETUP_VERIFY_NATIVE_CHECK_FAILED' and p['setup_exit_code']==0 and
            p['startup_exit_code']==0 and p['native_exit_code']==1 and p['before_build']==a and p['after_build']==b and
            p['upgrade_state_verified'] is True and p['migration_verified'] is True, 'REUPGRADE_NOT_COMMITTED')
    require(p.get('native_failures')==[{'report':p['native_report'],'check':'https-authenticated-operation','reason':'WORKER_CANONICAL_SHELL_UNAVAILABLE'}], 'REUPGRADE_NOT_READINESS_FAILURE')
    digest=p['manifest_sha256']; require(sha(root/MANIFEST)==digest and read(root/MANIFEST)['build_id']==b, 'ACTIVE_BUILD_MISMATCH')
    old_native=Path(p['native_report']); require(same(old_native,root/'runtime/reports/post-install-verification'/('setup-path-'+p['run_id']+'.json')), 'NATIVE_REPORT_SCOPE')
    n=read(old_native)
    require(n['status']=='FAIL' and n['build_id']==b and n['manifest_sha256']==digest and n['mode']=='debug' and
            n['checks']['https-authenticated-operation']=={'status':'FAIL','reason':'WORKER_CANONICAL_SHELL_UNAVAILABLE'},'NATIVE_FAILURE_MISMATCH')
    stage=Path(p['setup_stage']); require(same(stage,Path.home()/'.mcv'/p['run_id'][:12]) and same(p['setup_receipt'],stage/'setup-verification.txt'),'SETUP_RECEIPT_SCOPE')
    receipt_sha=sha(Path(p['setup_receipt']))
    archive=U.install_archive_root(root)
    def no_pending():
        for m in (archive/'upgrade.active',root/U.PENDING,root/'runtime/install-lifecycle/migration-pending.json'):
            U.check_ancestry(m);require(not m.exists(),'PENDING_LIFECYCLE_OPERATION')
        for j in [*archive.glob('upgrade-*.json'),*archive.glob('software-rollback-*/journal.json'),*archive.glob('data-recovery-*/journal.json')]:
            U.check_ancestry(j)
            require(datetime.fromtimestamp(j.stat().st_mtime,timezone.utc)<=stamp(p['finished_at']),'LATER_LIFECYCLE_OPERATION')
    no_pending()
    journal,j=U.journal_for_root(root,Path(p['upgrade_journal']))
    require(j['status']=='INSTALLED_AWAITING_VERIFICATION' and j['financial_replay'] is False and j.get('mode')=='debug','UPGRADE_JOURNAL_NOT_COMMITTED')
    previous=U.previous_tree(root,j); preservation=p['prior_preservation']
    require(same(previous,preservation['moved']) and same(j['archive'],preservation['archive']) and
            same(Path(j['archive']),previous.with_suffix('.zip')) and read(previous/MANIFEST)['build_id']==a and
            sha(previous/LAUNCHER)==preservation['prior_launcher_sha256'],'PREDECESSOR_IDENTITY_MISMATCH')
    U.check_ancestry(Path(j['archive']));require(Path(j['archive']).is_file() and Path(j['archive']).stat().st_size>0,'SAFETY_ARCHIVE_MISSING')
    # Verify current installation record independently of the old report.
    installed=read(root/'runtime/main-computer-install.json')
    require(installed['mode']=='debug' and same(installed['install_root'],root) and installed['install_action']=='upgrade' and
            same(installed['upgrade_journal'],journal),'ACTIVE_INSTALLATION_RECORD_MISMATCH')
    expected=v['fixtures']; require(set(expected)=={'documents','spreadsheets'},'FIXTURE_OWNERS_MISMATCH')
    edited=r['edit-after-upgrade']['result']
    require(edited.get('spreadsheet_deleted') is False and edited.get('spreadsheet_sha256',expected['spreadsheets'])==expected['spreadsheets'],'EDITED_SPREADSHEET_EVIDENCE_MISMATCH')
    name='rc04-functional-'+ident
    rels={'documents':f'documents/{name}.txt','spreadsheets':f'spreadsheets/{name}.csv'}
    canary=f'runtime/{name}-not-user-data.py'
    require(c['fixture_paths']==list(rels.values()) and c['excluded_canary']==canary and r['edit-after-upgrade']['result']['document_sha256']==expected['documents'], 'FIXTURE_SCOPE_MISMATCH')
    hashes={rel:expected[owner] for owner,rel in rels.items()}
    hashes[canary]=hashlib.sha256(b'# unregistered backup exclusion fixture\n').hexdigest()
    for rel,h in hashes.items():
        require(re.fullmatch('[0-9a-f]{64}',h) and j['carried_files'].get(rel)==h and sha(root/rel)==sha(previous/rel)==h, f'FINAL_FILE_MISMATCH: {rel}')
    # Evidence is revalidated after the native verifier, which may create reports.
    return c,p,{'build':b,'manifest_sha256':digest,'journal':str(journal),'journal_sha256':sha(journal),'predecessor':str(previous),
                'setup_receipt':str(p['setup_receipt']),'setup_receipt_sha256':receipt_sha,'fixtures':expected,'data_committed':True,
                'original_setup_exit_code':0,'original_verification_status':'FAIL'},hashes


def finalize(repo,root,report):
    with progress('validate-committed-reupgrade'):
        c,p,evidence,hashes=validate(repo,root,report)
        original_sha=sha(report)
    print('RC04I4C COMMIT AND FIXTURES PASS',flush=True)
    with progress('installed-health-verification'):
        health=native(root,evidence['build'],evidence['manifest_sha256'])
    with progress('revalidate-committed-state'):
        c2,p2,e2,h2=validate(repo,root,report)
        require(c2==c and p2==p and e2==evidence and h2==hashes and sha(report)==original_sha,'STATE_CHANGED_DURING_VERIFICATION')
    evidence.update(native_report=str(health),startup_verified=True)
    print('RC04I4C BEGIN preserve-original-report-and-cleanup',flush=True)
    before=report.with_name('report.before-i4c.json')
    U.check_ancestry(before)
    require(not before.exists(),'FINALIZE_ALREADY_STARTED: inspect preserved report')
    # Preserve all prior evidence, including original failed invocations.
    with before.open('xb') as f:
        f.write(report.read_bytes()); f.flush(); os.fsync(f.fileno())
    require(sha(before)==original_sha,'ORIGINAL_REPORT_COPY_MISMATCH')
    c['stages'].append({'name':'reupgrade-verification','status':'PASS','started_at':now(),'finished_at':now(),'result':evidence})
    c['status']='FINALIZING'; c['original_report_sha256']=original_sha
    U.atomic_json(report,c)
    # Remove only these three checked test files. Preserve the verified copies
    # in the predecessor; never touch archives, databases, or user files.
    start=now()
    for rel,h in hashes.items():
        require(sha(root/rel)==h and sha(Path(evidence['predecessor'])/rel)==h,'CLEANUP_FIXTURE_CHANGED')
    for rel,h in hashes.items():
        require(sha(root/rel)==h,'CLEANUP_FIXTURE_CHANGED')
        (root/rel).unlink()
        print(f'RC04I4C REMOVED verified test fixture {rel}',flush=True)
    c['stages'].append({'name':'remove-test-fixtures','status':'PASS','started_at':start,'finished_at':now(),'result':{'removed':list(hashes)}})
    c.update(status='PASS',finished_at=now(),final_build=evidence['build'],recovered_restore_failure=True,recovered_revert_failure=True,
             recovered_reupgrade_failure=True,functional_completion_only=True,all_executable_paths_passed=False,all_five_paths_exercised=False,release_approval=False)
    c.pop('error',None)
    U.atomic_json(report,c)
    print('RC04I4C FUNCTIONAL PASS (historical executable failures retained) report='+str(report),flush=True)


def export_sources(repo, folder):
    # Code only, never runtime data, secrets, or archives.
    paths=['tools/verify_debug_setup.py','tools/install_restore.py','tools/install_rollback.py','tools/install_backup.py',
           'main_computer/bootstrap/installed_verification.py','tests/test_installed_readiness_boundary.py',
           'main_computer/bootstrap/data_recovery.py','main_computer/bootstrap/software_rollback.py','main_computer/bootstrap/upgrade.py',
           'main_computer/bootstrap/cli.py','main_computer/bootstrap/install_state_migrations.py','main_computer/bootstrap/install_root.py',
           'scripts/windows/installer-recovery.py','scripts/windows/installer-recovery.ps1','scripts/windows/verify-main-computer-setup-path.ps1',
           'scripts/windows/verify-main-computer-installation.ps1','scripts/windows/post-install-verify.py','scripts/windows/installer-post-verification.ps1',
           'scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1','scripts/windows/install-main-computer-runtime.ps1']
    # Only a fixed set of source files and flat, specifically named tests.
    # Never walk tools/patching/reports, archive trees, venvs, or generated data.
    paths.extend(['tools/verify_debug_setup_finalize.py',
                  'tests/test_debug_setup_finalization.py','tests/test_debug_setup_functional.py',
                  'tests/test_debug_setup_revert_resume.py','tests/test_install_data_recovery.py',
                  'tests/test_install_software_rollback.py','tests/test_install_user_file_revert.py',
                  'tests/test_setup_path_verification.py','tests/test_post_install_verification.py',
                  'tests/test_installer_recovery_integration.py','tests/test_installer_live_bootstrap_output.py',
                  'tests/test_managed_install_upgrade.py'])
    print(f'RC04I4C SOURCE EXPORT BEGIN fixed_paths={len(set(paths))}',flush=True)
    missing=[];out=folder/('RC04-current-readiness-source-'+uuid4().hex[:8]+'.zip')
    U.check_ancestry(folder); folder.mkdir(parents=True,exist_ok=True)
    with ZipFile(out,'x',ZIP_DEFLATED) as z:
        for rel in sorted(set(paths)):
            p=repo/rel;U.check_ancestry(p)
            if p.is_file():
                require(p.stat().st_size <= 2_000_000, f'SOURCE_FILE_TOO_LARGE: {rel}')
                z.write(p,rel)
                print(f'RC04I4C SOURCE {rel}',flush=True)
            else:missing.append(rel)
    print(f'RC04 SOURCE EXPORT {out} missing={missing}',flush=True)
    return out


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',type=Path);p.add_argument('--apply',action='store_true');p.add_argument('--export-only',action='store_true')
    a=p.parse_args(argv)
    folder=REPO/'runtime/reports/rc04-finalization'
    if a.export_only and a.apply:p.error('--export-only and --apply are mutually exclusive')
    if not a.export_only and (not a.apply or a.report is None):p.error('--report and --apply required; removes only verified campaign fixtures')
    print(f'RC04I4C START mode={"source-export" if a.export_only else "finalize-only"}',flush=True)
    try:
        if a.export_only:
            export_sources(REPO,folder);return 0
        report=a.report.absolute()
        root=Path.home()/'.main-computer-tools/installs/main_computer_test-test-debug'
        # A previously interrupted cleanup must never be silently replayed.
        require(read(report).get('status')=='FAIL' and not report.with_name('report.before-i4c.json').exists(),
                'FINALIZATION_NOT_FRESH: inspect campaign status and preserved report before proceeding')
        finalize(REPO,root,report)
    except Exception as exc:
        print(f'RC04I4C FAIL {type(exc).__name__}: {exc}',flush=True);return 1
    return 0

if __name__=='__main__':raise SystemExit(main())
