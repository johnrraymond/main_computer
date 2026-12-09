"""Exercise the shared caller with old and new manifest-bound native receipts."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import pytest
from main_computer.bootstrap import installed_verification as V


def put(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding='utf-8')


def install(root, mode='debug'):
    for rel in (V.VERIFIER, V.PY_VERIFIER):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        # Represents historical verifier bytes. Never replace them at runtime.
        p.write_text('old verifier', encoding='utf-8')
    put(root / V.MANIFEST, {'schema':'mc.post-install-manifest.v1','build_id':'a'*32,
                            'files':{rel:V.sha(root/rel) for rel in (V.VERIFIER,V.PY_VERIFIER)}})
    launcher = dict(schema_version=1,tree_kind='installed',mode=mode,install_root=str(root),venv_python=str(root/'venv/python.exe'))
    put(root/V.LAUNCHER, launcher)
    put(root/V.RECORD, launcher)
    return V.sha(root/V.MANIFEST)


@pytest.mark.parametrize('mode', ['debug','safe','unleashed'])
def test_legacy_verifier_retries_without_mutating_installation(tmp_path, mode):
    digest = install(tmp_path,mode)
    calls, waits = [], []
    elapsed = [0]
    def runner(command, *, cwd):
        assert cwd == tmp_path and command[0]=='powershell.exe' and command[5]==str(tmp_path/V.VERIFIER)
        assert command[7]==digest
        p = Path(command[-1]);calls.append(p)
        assert not p.exists()
        checks = {k:{'status':'PASS'} for k in V.CHECKS}
        started = datetime.now(timezone.utc).isoformat()
        if len(calls)==1:
            for k in V.NOT_RUN: checks[k]={'status':'NOT_RUN'}
            checks[V.OPERATION]={'status':'FAIL','reason':'WORKER_CANONICAL_SHELL_UNAVAILABLE'}
        ok = len(calls)>1
        put(p, dict(schema='mc.post-install-verification.v1',scope='installed-baseline',status='PASS' if ok else 'FAIL',mode=mode,
                    build_id='a'*32,manifest_sha256=digest,financial_replay=False,release_approval=False,
                    started_at=started,finished_at=datetime.now(timezone.utc).isoformat(),checks=checks))
        return 0 if ok else 1
    def sleep(seconds):
        waits.append(seconds);elapsed[0]+=seconds
    report=V.verify_installed(tmp_path,mode,expected=digest,runner=runner,clock=lambda:elapsed[0],sleep=sleep)
    assert len(calls)==2 and waits==[15]
    assert V.read(calls[0])['status']=='FAIL' and report.read_bytes()==calls[1].read_bytes()
    assert V.sha(tmp_path/V.MANIFEST)==digest and (tmp_path/V.VERIFIER).read_text()=='old verifier'


@pytest.mark.parametrize('fault', ['persistent','deadline','auth','unexpected-http','revocation','wrong-build','wrong-manifest','wrong-mode','stale','missing-check','bad-exit','bad-schema','no-report','corrupt-report','changed-record','changed-verifier','changed-manifest'])
def test_retries_fail_closed(tmp_path, fault):
    digest=install(tmp_path);calls=[];waits=[];elapsed=[0]
    def runner(command,*,cwd):
        p=Path(command[-1]);calls.append(p)
        checks={k:{'status':'PASS'} for k in V.CHECKS}
        for k in V.NOT_RUN: checks[k]={'status':'NOT_RUN'}
        checks[V.OPERATION]={'status':'FAIL','reason':'WORKER_CANONICAL_SHELL_UNAVAILABLE'}
        r=dict(schema='mc.post-install-verification.v1',scope='installed-baseline',status='FAIL',mode='debug',build_id='a'*32,manifest_sha256=digest,
               financial_replay=False,release_approval=False,started_at=datetime.now(timezone.utc).isoformat(),finished_at=datetime.now(timezone.utc).isoformat(),checks=checks)
        if fault=='auth':checks[V.OPERATION]['reason']='WORKER_SHELL_ACCESS_DENIED'
        if fault=='unexpected-http':checks[V.OPERATION]['reason']='WORKER_SHELL_UNEXPECTED_STATUS'
        if fault=='revocation':checks['disposable-session-revoked']={'status':'FAIL','reason':'CLEANUP_FAILED'}
        if fault=='wrong-build':r['build_id']='b'*32
        if fault=='wrong-manifest':r['manifest_sha256']='c'*64
        if fault=='wrong-mode':r['mode']='safe'
        if fault=='stale':r['started_at']=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
        if fault=='missing-check':checks.pop('platform')
        if fault=='bad-schema':r['schema']='other'
        if fault=='changed-record':put(tmp_path/V.RECORD,{**V.read(tmp_path/V.RECORD),'changed':True})
        if fault=='changed-verifier':(tmp_path/V.VERIFIER).write_text('tampered')
        if fault=='changed-manifest':put(tmp_path/V.MANIFEST,{**V.read(tmp_path/V.MANIFEST),'build_id':'b'*32})
        if fault=='corrupt-report':p.write_text('not JSON')
        elif fault!='no-report':put(p,r)
        if fault=='deadline':elapsed[0]=240
        return 0 if fault=='bad-exit' else 1
    def sleep(n):waits.append(n);elapsed[0]+=n
    with pytest.raises(RuntimeError):
        V.verify_installed(tmp_path,'debug',expected=digest,runner=runner,clock=lambda:elapsed[0],sleep=sleep,max_attempts=3)
    assert len(calls)==(3 if fault=='persistent' else 1)
    assert len(waits)==(2 if fault=='persistent' else 0)
    if fault=='persistent':assert all(V.read(p)['status']=='FAIL' for p in calls)


def test_wrong_target_never_executes(tmp_path):
    install(tmp_path,'safe')
    with pytest.raises(RuntimeError,match='INSTALLATION_MISMATCH'):
        V.verify_installed(tmp_path,'debug',runner=lambda *a,**k:pytest.fail('must not invoke'))


def test_existing_report_never_overwritten(tmp_path):
    install(tmp_path)
    report=tmp_path/'runtime/reports/post-install-verification/old.json';put(report,{'original':True})
    with pytest.raises(RuntimeError,match='REPORT_PATH'):
        V.verify_installed(tmp_path,'debug',report=report,runner=lambda *a,**k:pytest.fail('must not invoke'))
    assert V.read(report)=={'original':True}


def test_packaged_and_acceptance_paths_use_common_boundary():
    root=Path(__file__).resolve().parents[1]
    def text(p):return (root/p).read_text()
    assert 'from .installed_verification import verify_installed' in text('main_computer/bootstrap/data_recovery.py')
    assert 'verify_installed(self.root, self.mode, runner=native)' in text('main_computer/bootstrap/data_recovery.py')
    assert 'Invoke-InstalledReadiness -Root $installed' in text('scripts/windows/installer-post-verification.ps1')
    assert 'Invoke-InstalledReadiness -Root $root' in text('scripts/windows/verify-main-computer-setup-path.ps1')
    assert 'verify_installed(self.root, \'debug\'' in text('tools/verify_debug_setup.py')
    assert 'verify_installed(root, \'debug\'' in text('tools/verify_debug_setup_finalize.py')
    assert 'RelativePath = "main_computer/bootstrap/installed_verification.py"' in text('scripts/windows/build-main-computer-nsis-installer.experimental-v7.ps1')


def test_windows_native_powershell_driver_and_caller(tmp_path):
    """Disposable actual PowerShell invocation, no application or install mutation."""
    import os
    import sys
    import subprocess
    if os.name != 'nt':
        pytest.skip('Windows PowerShell required')
    root = tmp_path / 'selected older build'
    root.mkdir()
    install(root)
    # Simulate an old installed verifier that cannot poll the Worker route.
    # It emits the same schema and exact failure pattern observed on Windows.
    keys = ','.join("'"+k+"'" for k in sorted(V.CHECKS))
    not_run = ','.join("'"+k+"'" for k in sorted(V.NOT_RUN))
    (root/V.VERIFIER).write_text('''param([string]$ExpectedManifestSha256,[string]$ReportPath)
$ErrorActionPreference='Stop'
$started=(Get-Date).ToUniversalTime().ToString('o')
$checks=@{}
foreach ($k in @('''+keys+''')) { $checks[$k]=@{status='PASS'} }
$flag=Join-Path $PSScriptRoot 'fixture-verified.txt'
$ok=Test-Path -LiteralPath $flag
if (-not $ok) {
    foreach ($k in @('''+not_run+''')) { $checks[$k]=@{status='NOT_RUN'} }
    $checks['https-authenticated-operation']=@{status='FAIL';reason='WORKER_CANONICAL_SHELL_UNAVAILABLE'}
    Set-Content -LiteralPath $flag -Value 'first invocation'
}
$status=if ($ok) {'PASS'} else {'FAIL'}
@{schema='mc.post-install-verification.v1';scope='installed-baseline';status=$status;mode='debug';build_id='''+"'"+'a'*32+"'"+''';manifest_sha256=$ExpectedManifestSha256;
financial_replay=$false;release_approval=$false;checks=$checks;started_at=$started;finished_at=(Get-Date).ToUniversalTime().ToString('o')} |
ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $ReportPath -Encoding UTF8
if ($ok) {exit 0} else {exit 1}
''', encoding='utf-8')
    m=V.read(root/V.MANIFEST);m['files'][V.VERIFIER]=V.sha(root/V.VERIFIER);put(root/V.MANIFEST,m)
    for rel in (V.LAUNCHER,V.RECORD):put(root/rel,{**V.read(root/rel),'venv_python':sys.executable})
    digest=V.sha(root/V.MANIFEST)
    report=V.verify_installed(root,'debug',expected=digest,sleep=lambda _:None)
    assert V.read(report)['status']=='PASS'
    attempts=list(report.parent.glob('readiness-attempts/*/*.json'))
    assert sorted(V.read(p)['status'] for p in attempts)==['FAIL','PASS']
    # Exercise the exact PowerShell helper used by both installer acceptance
    # callers, selecting the same registered interpreter and external driver.
    helper=Path(__file__).resolve().parents[1]/'scripts/windows/installer-post-verification.ps1'
    harness=tmp_path/'caller.ps1'
    harness.write_text('''param($Helper,$Root,$Digest,$Report)
$ErrorActionPreference='Stop'
. $Helper
Invoke-InstalledReadiness -Root $Root -Mode debug -ManifestSha256 $Digest -ReportPath $Report
exit $LASTEXITCODE
''',encoding='utf-8')
    final=report.parent/'caller.json'
    completed=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(harness),str(helper),str(root),digest,str(final)],check=False)
    assert completed.returncode==0 and V.read(final)['status']=='PASS'
