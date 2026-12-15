"""Real Git witnesses: no production repositories, remotes or legacy service."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import threading
import time
import uuid

import pytest

from main_computer.revision_service import RevisionService, RevisionError
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.viewport_routes_revision_service import dispatch, ROOT
from test_revision_service_revctrl02b1 import setup, git, commit_fixture, enroll


def fixture(setup):
    s,a,b=setup; commit_fixture(a); pid=enroll(s,a)['id']
    return s,a,pid,SelectedRevisions(s)


def plan(s,pid,paths,source='worktree'):
    status,data=dispatch(s,'POST',ROOT+'/intents','',{'kind':'preserve_selected_work','project_id':pid,'expected_version':1,'paths':paths,'source':source,'message':'Preserve selected work'})
    assert status==201
    return data['plan']


def start(s,p,key=None):
    key=key or uuid.uuid4().hex
    status,data=dispatch(s,'POST',ROOT+'/plans/'+p['id']+'/execute','',{'digest':p['digest'],'idempotency_key':key,'confirm':True})
    assert status in (200,202)
    return data['operation']['id'],key


def wait(s,op,timeout=30):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        data=dispatch(s,'GET',ROOT+'/operations/'+op,'')[1]['operation']
        if data['state'] not in ('queued','running','prepared'): return data
        time.sleep(.025)
    pytest.fail('operation did not settle: '+str(data))


def test_exact_selected_commit_preserves_unrelated_staging_and_bytes(setup,monkeypatch):
    s,a,pid,_=fixture(setup)
    calls=[]
    run=s.git.run
    def observed(root,*args,**kwargs):
        calls.append(args)
        return run(root,*args,**kwargs)
    monkeypatch.setattr(s.git,'run',observed)
    (a/'old.txt').write_bytes(b'unrelated staged\n'); git(a,'add','old.txt')
    (a/'old.txt').write_bytes(b'unrelated later\n')
    (a/'both.txt').write_bytes(b'selected stage\n'); git(a,'add','both.txt')
    (a/'both.txt').write_bytes(b'selected worktree\n')
    (a/'new file.bin').write_bytes(b'\0\xff\r\n'); (a/'loose.txt').write_bytes(b'unrelated loose')
    (a/'deleted.txt').unlink()
    old=git(a,'rev-parse','HEAD').strip(); idx=(a/'.git/index').read_bytes()
    p=plan(s,pid,['both.txt','new file.bin','deleted.txt'])
    assert (a/'.git/index').read_bytes()==idx and git(a,'rev-parse','HEAD').strip()==old
    assert dispatch(s,'GET',ROOT+'/plans/'+p['id'],'')[1]['plan']==p
    op,key=start(s,p); result=wait(s,op)
    assert result['state']=='succeeded',result
    assert result['receipt']['verified'] and not result['receipt']['pushed']
    # Keep all nine independent HEAD/branch observations, but do not repeat
    # the local config inventory or hook discovery within a single snapshot.
    assert calls.count(('rev-parse','--verify','HEAD')) == 9
    assert calls.count(('symbolic-ref','--quiet','HEAD')) == 9
    assert calls.count(('config','--local','--no-includes','--name-only','--null','--list')) <= 12
    assert calls.count(('config','-z','--path','--get','core.hooksPath')) == 4
    assert not any(args[:2] == ('config','--global') for args in calls)
    assert calls.count(('config','--local','--bool','--get','core.filemode')) <= 3
    assert len(calls) <= 95, calls

    assert git(a,'show','HEAD:both.txt')==b'selected worktree\n'
    assert git(a,'show','HEAD:new file.bin')==b'\0\xff\r\n'
    assert git(a,'show','HEAD:old.txt')==b'original\n'
    assert git(a,'show',':old.txt')==b'unrelated staged\n'
    assert (a/'old.txt').read_bytes()==b'unrelated later\n'
    assert (a/'loose.txt').read_bytes()==b'unrelated loose'
    assert set(git(a,'diff','--name-only','HEAD^','HEAD').splitlines())=={b'both.txt',b'new file.bin',b'deleted.txt'}
    assert git(a,'diff','--cached','--name-only').splitlines()==[b'old.txt']
    assert git(a,'rev-parse','HEAD^').strip()==old
    assert start(s,p,key)[0]==op
    restarted=RevisionService(s.state_root,s.roots,write_roots=s.write_roots)
    assert wait(restarted,op)==result
    lookup=dispatch(restarted,'GET',ROOT+'/operations',f'project_id={pid}&idempotency_key={key}')[1]['operation']
    assert lookup==result
    first=dispatch(restarted,'GET',ROOT+'/operations/'+op+'/events','after_seq=0&limit=2')[1]
    rest=dispatch(restarted,'GET',ROOT+'/operations/'+op+'/events',f'after_seq={first["next_after"]}')[1]
    assert [x['state'] for x in first['events']+rest['events']]==['queued','running','prepared','succeeded']


def test_staged_source_retains_later_worktree_edit(setup):
    s,a,pid,_=fixture(setup)
    (a/'both.txt').write_bytes(b'stage\n');git(a,'add','both.txt');(a/'both.txt').write_bytes(b'worktree\n')
    p=plan(s,pid,['both.txt'],'index');op,_=start(s,p)
    assert wait(s,op)['state']=='succeeded'
    assert git(a,'show','HEAD:both.txt')==b'stage\n'
    assert (a/'both.txt').read_bytes()==b'worktree\n'
    assert not git(a,'diff','--cached','--name-only')
    assert git(a,'diff','--name-only').strip()==b'both.txt'


def test_unborn_revision(setup):
    s,a,b=setup; pid=enroll(s,a)['id']; s.initialize(pid,1,confirm=True)
    git(a,'config','user.name','Fixture Author');git(a,'config','user.email','fixture@example.invalid')
    (a/'first.txt').write_bytes(b'first');(a/'other.txt').write_bytes(b'other')
    p=plan(s,pid,['first.txt']); op,_=start(s,p); result=wait(s,op)
    assert result['state']=='succeeded',result
    assert git(a,'ls-tree','--name-only','HEAD').strip()==b'first.txt'
    assert git(a,'rev-list','--count','HEAD').strip()==b'1'
    assert (a/'other.txt').read_bytes()==b'other'


@pytest.mark.parametrize('change',['bytes','index','ref','identity','registry'])
def test_stale_evidence_refuses_before_ref_write(setup,change):
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'1234')
    p=plan(s,pid,['both.txt'])
    if change=='bytes': (a/'both.txt').write_bytes(b'5678')
    if change=='index': (a/'old.txt').write_bytes(b'changed');git(a,'add','old.txt')
    if change=='ref': git(a,'commit','--allow-empty','-m','external')
    if change=='identity': git(a,'config','user.name','Different Author')
    if change=='registry': s.transition(pid,'lock',1)
    head=git(a,'rev-parse','HEAD'); idx=(a/'.git/index').read_bytes()
    if change=='registry':
        with pytest.raises(RevisionError) as exc: start(s,p)
        assert exc.value.code=='STALE_VERSION'
    else:
        op,_=start(s,p); result=wait(s,op)
        assert result['state']=='failed' and result['code']=='STALE_PLAN',result
    assert git(a,'rev-parse','HEAD')==head and (a/'.git/index').read_bytes()==idx
    assert not (a/'.git/index.lock').exists()


def test_approval_scope_and_path_refusals(setup):
    s,a,pid,selected=fixture(setup);(a/'both.txt').write_bytes(b'new');(a/'ignored.txt').write_bytes(b'ignored')
    p=plan(s,pid,['both.txt']); key=uuid.uuid4().hex
    for digest,confirm,code in [('bad',True,'APPROVAL_MISMATCH'),(p['digest'],False,'APPROVAL_REQUIRED')]:
        with pytest.raises(RevisionError) as exc: selected.execute(p['id'],digest,key,confirm)
        assert exc.value.code==code
    readonly=RevisionService(s.state_root,s.roots)
    with pytest.raises(RevisionError) as exc: plan(readonly,pid,['both.txt'])
    assert exc.value.code=='WRITE_SCOPE_DENIED'
    for paths,code in [(['../escape'],'INVALID_SELECTION'),(['.git/config'],'INVALID_SELECTION'),(['ignored.txt'],'IGNORED_SELECTION'),(['old.txt'],'NO_SELECTED_CHANGE'),(['both.txt','both.txt'],'INVALID_SELECTION'),(['BOTH.txt'],'CASE_COLLISION')]:
        with pytest.raises(RevisionError) as exc: plan(s,pid,paths)
        assert exc.value.code==code,(paths,exc.value.code)
    assert not (a/'.git/index.lock').exists()


def test_hook_and_filter_refusal(setup):
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'new')
    hook=a/'.git/hooks/pre-commit'; hook.parent.mkdir(exist_ok=True);hook.write_text('exit 1\n')
    with pytest.raises(RevisionError) as exc: plan(s,pid,['both.txt'])
    assert exc.value.code=='HOOK_POLICY_UNSUPPORTED'
    hook.unlink();(a/'.gitattributes').write_text('both.txt text\n')
    with pytest.raises(RevisionError) as exc: plan(s,pid,['both.txt'])
    assert exc.value.code=='UNSUPPORTED_CONTENT_CONVERSION'


def test_duplicate_approval_race(setup):
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'new');p=plan(s,pid,['both.txt']);key=uuid.uuid4().hex
    with ThreadPoolExecutor(max_workers=6) as pool:
        ids=list(pool.map(lambda _:start(s,p,key)[0],range(6)))
    assert len(set(ids))==1 and wait(s,ids[0])['state']=='succeeded'
    assert git(a,'rev-list','--count','HEAD').strip()==b'2'
    with pytest.raises(RevisionError) as exc: start(s,p,uuid.uuid4().hex)
    assert exc.value.code=='IDEMPOTENCY_CONFLICT'


def test_cancel_before_publication(setup,monkeypatch):
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'new');p=plan(s,pid,['both.txt'])
    entered=threading.Event(); release=threading.Event(); finished=threading.Event()
    original=SelectedRevisions.commit
    def block(self,*args):
        entered.set(); assert release.wait(10)
        try: return original(self,*args)
        finally: finished.set()
    monkeypatch.setattr(SelectedRevisions,'commit',block)
    old=git(a,'rev-parse','HEAD'); idx=(a/'.git/index').read_bytes(); op,_=start(s,p)
    assert entered.wait(10)
    try: assert dispatch(s,'POST',ROOT+'/operations/'+op+'/cancel','',{'confirm':True})[1]['operation']['state']=='cancelled'
    finally: release.set()
    assert finished.wait(15)
    assert wait(s,op)['state']=='cancelled'
    assert git(a,'rev-parse','HEAD')==old and (a/'.git/index').read_bytes()==idx
    assert not (a/'.git/index.lock').exists()


@pytest.mark.parametrize('stage',['before_ref','after_ref','after_index'])
def test_interrupted_commit_reconciles_without_duplicate(setup,monkeypatch,stage):
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'new');(a/'old.txt').write_bytes(b'staged unrelated');git(a,'add','old.txt')
    p=plan(s,pid,['both.txt']);head=git(a,'rev-parse','HEAD').strip();idx=(a/'.git/index').read_bytes()
    original_finish=s.git.finish_ref_writer;original_replace=os.replace
    def broken_finish(*args,**kw):
        if stage=='before_ref': raise OSError('simulated interruption before ref')
        return original_finish(*args,**kw)
    def broken_replace(src,dst,*args,**kw):
        if Path(src)==a/'.git/index.lock' and stage=='after_ref': raise OSError('simulated interruption after ref')
        out=original_replace(src,dst,*args,**kw)
        if Path(src)==a/'.git/index.lock' and stage=='after_index': raise OSError('simulated interruption after index')
        return out
    with monkeypatch.context() as m:
        m.setattr(s.git,'finish_ref_writer',broken_finish);m.setattr(os,'replace',broken_replace)
        op,key=start(s,p); result=wait(s,op)
        assert result['state']=='recovery_required',result
    restarted=RevisionService(s.state_root,s.roots,write_roots=s.write_roots)
    # Worker may be releasing its OS lock just as terminal state becomes visible.
    for _ in range(100):
        try:
            result=dispatch(restarted,'POST',ROOT+'/operations/'+op+'/reconcile','',{'confirm':True})[1]['operation'];break
        except RevisionError as exc:
            assert exc.code=='OPERATION_ACTIVE';time.sleep(.02)
    else: pytest.fail('operation lock did not release')
    assert not (a/'.git/index.lock').exists()
    if stage=='before_ref':
        assert result['state']=='failed' and git(a,'rev-parse','HEAD').strip()==head and (a/'.git/index').read_bytes()==idx
    else:
        assert result['state']=='succeeded' and result['receipt']['reconciled']
        assert git(a,'show','HEAD:both.txt')==b'new'
        assert git(a,'show',':old.txt')==b'staged unrelated'
        assert git(a,'rev-list','--count','HEAD').strip()==b'2'
    assert start(restarted,p,key)[0]==op


def test_foreign_index_lock_is_never_removed(setup,monkeypatch):
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'new');p=plan(s,pid,['both.txt'])
    old=git(a,'rev-parse','HEAD'); idx=(a/'.git/index').read_bytes(); lock=a/'.git/index.lock'
    original_link=os.link
    def foreign(src,dst,*args,**kw):
        if Path(dst)==lock: lock.write_bytes(b'foreign writer owns this lock')
        return original_link(src,dst,*args,**kw)
    with monkeypatch.context() as m:
        m.setattr(os,'link',foreign)
        op,_=start(s,p);result=wait(s,op)
        assert result['state']=='recovery_required' and result['code']=='REPOSITORY_BUSY',result
    for _ in range(100):
        try:
            result=dispatch(s,'POST',ROOT+'/operations/'+op+'/reconcile','',{'confirm':True})[1]['operation'];break
        except RevisionError as exc:
            assert exc.code=='OPERATION_ACTIVE';time.sleep(.02)
    else: pytest.fail('operation lock did not release')
    assert result['state']=='failed'
    assert lock.read_bytes()==b'foreign writer owns this lock'
    assert git(a,'rev-parse','HEAD')==old and (a/'.git/index').read_bytes()==idx
    assert not list((a/'.git').glob('revision-service-*.index'))


def test_real_process_death_after_ref_publication(setup):
    import subprocess, sys
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'new');(a/'old.txt').write_bytes(b'unrelated staged');git(a,'add','old.txt')
    p=plan(s,pid,['both.txt']); key=uuid.uuid4().hex
    script='''
import sys, os, time
from main_computer.revision_service import RevisionService
from main_computer.revision_service.selected import SelectedRevisions
state,root,plan,digest,key=sys.argv[1:]
s=RevisionService(state,[root],write_roots=[root])
original=s.git.finish_ref_writer
def stop_after_ref(*args,**kwargs):
    original(*args,**kwargs)
    os._exit(73)
s.git.finish_ref_writer=stop_after_ref
SelectedRevisions(s).execute(plan,digest,key,True)
while True: time.sleep(.1)
'''
    done=subprocess.run([sys.executable,'-c',script,str(s.state_root),str(s.roots[0]),p['id'],p['digest'],key],cwd=Path(__file__).resolve().parents[1],timeout=60)
    assert done.returncode==73
    op=dispatch(s,'GET',ROOT+'/operations',f'project_id={pid}&idempotency_key={key}')[1]['operation']
    assert op['state']=='prepared',op
    assert (a/'.git/index.lock').exists()
    assert git(a,'show','HEAD:both.txt')==b'new'
    result=dispatch(s,'POST',ROOT+'/operations/'+op['id']+'/reconcile','',{'confirm':True})[1]['operation']
    assert result['state']=='succeeded' and result['receipt']['reconciled']
    assert git(a,'show',':old.txt')==b'unrelated staged'
    assert git(a,'rev-list','--count','HEAD').strip()==b'2'
    assert not (a/'.git/index.lock').exists()
    assert not list((a/'.git').glob('revision-service-*.index'))
    assert start(s,p,key)[0]==op['id']


def test_rename_is_explicit_delete_and_add(setup):
    s,a,pid,_=fixture(setup)
    (a/'both.txt').rename(a/'renamed.txt');git(a,'add','-A')
    p=plan(s,pid,['both.txt','renamed.txt'],'index');op,_=start(s,p);r=wait(s,op)
    assert r['state']=='succeeded',r
    assert git(a,'show','HEAD:renamed.txt')==b'original\n'
    assert b'both.txt' not in git(a,'ls-tree','--name-only','HEAD').splitlines()
    assert git(a,'diff','--cached','--name-only')==b''


def test_refusal_after_plan_expiry_and_stale_reverted_content(setup,monkeypatch):
    from main_computer.revision_service import selected as module
    s,a,pid,_=fixture(setup);(a/'both.txt').write_bytes(b'new');p=plan(s,pid,['both.txt'])
    with monkeypatch.context() as m:
        m.setattr(module.time,'time',lambda:p['expires_at']+1)
        with pytest.raises(RevisionError) as exc: start(s,p)
        assert exc.value.code=='PLAN_EXPIRED'
    (a/'both.txt').write_bytes(b'original\n')
    op,_=start(s,p);result=wait(s,op)
    assert result['state']=='failed' and result['code']=='STALE_PLAN'


def test_intent_to_add_is_not_staged_content(setup):
    s,a,pid,_=fixture(setup);(a/'future.txt').write_bytes(b'not yet staged');git(a,'add','-N','future.txt')
    with pytest.raises(RevisionError) as exc: plan(s,pid,['future.txt'],'index')
    assert exc.value.code=='NO_SELECTED_CHANGE'
    (a/'both.txt').write_bytes(b'actual change');p=plan(s,pid,['both.txt']);op,_=start(s,p)
    assert wait(s,op)['state']=='succeeded'
    assert b'future.txt' not in git(a,'ls-tree','--name-only','HEAD').splitlines()
    assert b'future.txt' in git(a,'diff','--name-only','--ita-invisible-in-index').splitlines()
    assert b'future.txt' not in git(a,'diff','--cached','--name-only','--ita-invisible-in-index').splitlines()


def test_configuration_drift_during_shared_admission_refused(setup,monkeypatch):
    s,a,pid,_=fixture(setup)
    (a/'both.txt').write_bytes(b'new')
    head=git(a,'rev-parse','HEAD'); index=(a/'.git/index').read_bytes()
    run=s.git.run
    def observed(root,*args,**kwargs):
        result=run(root,*args,**kwargs)
        if args == ('config','--local','--no-includes','--name-only','--null','--list'):
            git(a,'config','user.name','Changed During Admission')
        return result
    monkeypatch.setattr(s.git,'run',observed)
    with pytest.raises(RevisionError) as exc:
        plan(s,pid,['both.txt'])
    assert exc.value.code=='STALE_PLAN'
    assert git(a,'rev-parse','HEAD')==head and (a/'.git/index').read_bytes()==index
