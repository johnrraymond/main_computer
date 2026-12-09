from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
import pytest
from main_computer.bootstrap import upgrade as U
from tools import verify_debug_setup_finalize as F


def build_fixture(tmp_path, monkeypatch):
    home=tmp_path/'home';home.mkdir();monkeypatch.setattr(Path,'home',classmethod(lambda cls:home))
    repo=tmp_path/'repo';root=home/'.main-computer-tools/installs/main_computer_test-test-debug'
    archive=U.install_archive_root(root);previous=archive/'predecessor.moved'
    run=uuid4().hex; pathid=uuid4().hex; jid=uuid4().hex
    a='a'*32;b='b'*32; now=datetime.now(timezone.utc);start=(now-timedelta(minutes=1)).isoformat();end=(now+timedelta(minutes=1)).isoformat()
    def put(p,v):
        p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(v);return F.sha(p)
    def js(p,v):U.atomic_json(p,v);return str(p)
    setup=repo/'release_reports/installer-nsis-experimental-v7/MainComputer-0.1.0-Setup.exe';es=put(setup,b'exe')
    stage=home/'.mcv'/pathid[:12];receipt=stage/'setup-verification.txt';put(receipt,b'receipt')
    js(root/F.MANIFEST,{'build_id':b});js(previous/F.MANIFEST,{'build_id':a});m=F.sha(root/F.MANIFEST)
    launcher=put(previous/F.LAUNCHER,b'old launcher');z=previous.with_suffix('.zip');put(z,b'archive')
    name='rc04-functional-'+run;rels=[f'documents/{name}.txt',f'spreadsheets/{name}.csv'];canary=f'runtime/{name}-not-user-data.py'
    vals=[b'edited document',b'edited sheet',b'# unregistered backup exclusion fixture\n'];h={}
    for rel,val in zip(rels+[canary],vals):
        h[rel]=put(root/rel,val);put(previous/rel,val)
    expected=dict(zip(('documents','spreadsheets'),[h[x] for x in rels]));orig={'documents':'c'*64,'spreadsheets':'d'*64}
    journal=archive/f'upgrade-{jid}.json'
    js(journal,{'schema':'mc.install-upgrade.v1','id':jid,'root':str(root),'mode':'debug','status':'INSTALLED_AWAITING_VERIFICATION','financial_replay':False,'previous':str(previous),'archive':str(z),'carried_files':h})
    js(root/'runtime/main-computer-install.json',{'mode':'debug','install_root':str(root),'install_action':'upgrade','upgrade_journal':str(journal)})
    nr=root/'runtime/reports/post-install-verification'/f'setup-path-{pathid}.json';js(nr,{'status':'FAIL','build_id':b,'manifest_sha256':m,'mode':'debug','checks':{'https-authenticated-operation':{'status':'FAIL','reason':'WORKER_CANONICAL_SHELL_UNAVAILABLE'}}})
    p=repo/'runtime/reports/setup-path-verification'/f'{pathid}.json'
    js(p,dict(schema='mc.setup-path-verification.v1',mode='debug',operation='upgrade',run_id=pathid,financial_replay=False,release_approval=False,setup=str(setup),setup_sha256=es,started_at=start,finished_at=end,status='FAIL',reason='SETUP_VERIFY_NATIVE_CHECK_FAILED',setup_exit_code=0,startup_exit_code=0,native_exit_code=1,before_build=a,after_build=b,upgrade_state_verified=True,migration_verified=True,native_report=str(nr),native_failures=[dict(report=str(nr),check='https-authenticated-operation',reason='WORKER_CANONICAL_SHELL_UNAVAILABLE')],manifest_sha256=m,setup_stage=str(stage),setup_receipt=str(receipt),prior_preservation=dict(moved=str(previous),archive=str(z),prior_launcher_sha256=launcher),upgrade_journal=str(journal)))
    c=repo/'runtime/reports/setup-functional'/run/'report.json'
    results={'create-fixtures':orig,'restore-verification':dict(data_committed=True,startup_verified=True,restored=orig),'upgrade':dict(build=b,before_build=a,fixtures=orig),'edit-after-upgrade':dict(document_sha256=expected['documents'],spreadsheet_deleted=False),'revert-verification':dict(build=a,upgraded_build=b,data_committed=True,startup_verified=True,fixtures=expected)}
    rows=[dict(name=n,status='FAIL' if n in ('restore','revert','reupgrade') else 'PASS',started_at=start,finished_at=end,result=results.get(n,{})) for n in F.PREFIX];rows[-1]['path_report']=str(p)
    js(c,dict(schema='mc.debug-setup-functional.v1',scope='installed-debug-executable-paths',status='FAIL',mode='debug',financial_replay=False,release_approval=False,root=str(root),run_id=run,distinct_builds_exercised=True,install_path_exercised=False,initial_build=a,setup=str(setup),setup_sha256=es,fixture_paths=rels,excluded_canary=canary,stages=rows))
    return repo,root,c,p,journal,rels,canary,previous,b,m


@pytest.mark.parametrize('fault',[None,'changed-sheet','changed-prior','pending','journal','native','setup-exit','manifest','extra-failure','later-operation','missing-receipt','changed-canary'])
def test_finalize(tmp_path,monkeypatch,fault):
    repo,root,c,p,j,rels,canary,previous,b,m=build_fixture(tmp_path,monkeypatch)
    if fault=='changed-sheet':(root/rels[1]).write_text('wrong')
    if fault=='changed-prior':(previous/rels[1]).write_text('wrong')
    if fault=='pending':(root/U.PENDING).parent.mkdir(parents=True,exist_ok=True);(root/U.PENDING).write_text('{}')
    if fault=='journal':U.atomic_json(j,{**U.read_json(j),'status':'RECOVERY_REQUIRED'})
    if fault=='setup-exit':U.atomic_json(p,{**U.read_json(p),'setup_exit_code':1})
    if fault=='manifest':U.atomic_json(root/F.MANIFEST,{'build_id':'wrong'})
    if fault=='extra-failure':U.atomic_json(p,{**U.read_json(p),'native_failures':[]})
    if fault=='later-operation':
        import os,time
        later=j.parent/'upgrade-later.json';later.write_text('{}');os.utime(later,(time.time()+120,time.time()+120))
    if fault=='missing-receipt':Path(U.read_json(p)['setup_receipt']).unlink()
    if fault=='changed-canary':(root/canary).write_text('wrong')
    def native(root,build,digest):
        assert (build,digest)==(b,m)
        if fault=='native':raise RuntimeError('NATIVE_VERIFICATION_FAILED')
        return root/'native-report.json'
    monkeypatch.setattr(F,'native',native)
    if fault:
        with pytest.raises(RuntimeError):F.finalize(repo,root,c)
        assert U.read_json(c)['status']=='FAIL'
        assert all((root/rel).exists() for rel in rels+[canary])
    else:
        original=c.read_bytes();F.finalize(repo,root,c);out=U.read_json(c)
        assert out['status']=='PASS' and out['final_build']==b and out['all_executable_paths_passed'] is False
        assert out['stages'][-3]['status']=='FAIL' and out['stages'][-2]['name']=='reupgrade-verification'
        assert c.with_name('report.before-i4c.json').read_bytes()==original
        assert all(not (root/rel).exists() and (previous/rel).exists() for rel in rels+[canary])


@pytest.mark.parametrize('fault',[None,'not-run','missing','wrong-build','approval','replay'])
def test_health_requires_all_checks(fault):
    r=dict(schema='mc.post-install-verification.v1',scope='installed-baseline',status='PASS',mode='debug',build_id='b',manifest_sha256='m',financial_replay=False,release_approval=False,checks={k:{'status':'PASS'} for k in F.CHECKS})
    if fault=='not-run':r['checks']['canonical-worker-shell']['status']='NOT_RUN'
    if fault=='missing':r['checks'].pop('canonical-worker-shell')
    if fault=='wrong-build':r['build_id']='a'
    if fault=='approval':r['release_approval']=True
    if fault=='replay':r['financial_replay']=True
    if fault:
        with pytest.raises(RuntimeError):F.check_health(r,'b','m')
    else:F.check_health(r,'b','m')


def test_main_finalizes_without_export(tmp_path,monkeypatch,capsys):
    repo,root,c,*_=build_fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(F,'REPO',repo)
    def forbidden(*args):raise AssertionError('source export must not run during finalization')
    monkeypatch.setattr(F,'export_sources',forbidden)
    called=[]
    monkeypatch.setattr(F,'finalize',lambda *args:called.append(args))
    assert F.main(['--report',str(c),'--apply'])==0
    assert called==[(repo,root,c)]
    assert 'START mode=finalize-only' in capsys.readouterr().out


def test_export_never_descends_generated_trees(tmp_path,monkeypatch,capsys):
    repo=tmp_path/'repo';folder=repo/'runtime/reports/rc04-finalization'
    source=repo/'tools/verify_debug_setup.py';source.parent.mkdir(parents=True);source.write_text('source')
    generated=repo/'tools/patching/reports/new_patch_runs/fake/bundle/secret.py'
    generated.parent.mkdir(parents=True);generated.write_text('verify-main-computer-installation.ps1')
    def forbidden(*args,**kw):raise AssertionError('recursive scan not allowed')
    monkeypatch.setattr(Path,'rglob',forbidden)
    monkeypatch.setattr(F,'REPO',repo)
    monkeypatch.setattr(F,'finalize',forbidden)
    assert F.main(['--export-only'])==0
    from zipfile import ZipFile
    with ZipFile(next(folder.glob('*.zip'))) as z:assert z.namelist()==['tools/verify_debug_setup.py']
    assert 'START mode=source-export' in capsys.readouterr().out


@pytest.mark.parametrize('state,before',[('FINALIZING',False),('PASS',False),('FAIL',True)])
def test_main_refuses_interrupted_or_completed_cleanup(tmp_path,monkeypatch,state,before):
    repo,root,c,*_=build_fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(F,'REPO',repo)
    U.atomic_json(c,{**U.read_json(c),'status':state})
    if before:c.with_name('report.before-i4c.json').write_text('{}')
    def forbidden(*args):raise AssertionError('must not replay')
    monkeypatch.setattr(F,'finalize',forbidden)
    assert F.main(['--report',str(c),'--apply'])==1
