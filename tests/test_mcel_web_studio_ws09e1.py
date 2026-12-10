"""WS09E1: production authorization on disposable real Git repositories only."""
import os
import time
import uuid
from pathlib import Path
import pytest
from main_computer.revision_service import RevisionService
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_service.incumbent_hook import INCUMBENT_SHA256
from test_mcel_web_studio_ws07 import websites, call, refuse, ALPHA, BETA
from test_revision_service_revctrl02b1 import setup, git
from test_revision_service_revctrl02b2 import wait

SITE={'site':'alpha-site'}

@pytest.fixture
def production(websites):
    s,a,b,p,q=websites
    old=git(a,'rev-parse','HEAD').decode().strip()
    baseline=(a/ALPHA).read_bytes()
    (a/ALPHA).write_bytes(b'new website\n')
    (a/BETA).write_bytes(b'new neighbor\n')
    (a/'old.txt').write_bytes(b'new protected code\n')
    git(a,'add','--',ALPHA,BETA,'old.txt');git(a,'commit','-m','new revisions')
    s=RevisionService(s.state_root,s.roots,main_root=a,production_paths=[a])
    body={'kind':'restore_historical_file','project_id':p,'expected_version':1,'revision':old,'path':ALPHA}
    return s,a,b,p,q,body,baseline


def prepare(s,body,scope=SITE):
    return call(s,'POST','intents',scope,body)['plan']


def execute(s,plan,scope=SITE,key=None):
    key=key or uuid.uuid4().hex
    return call(s,'POST','plans/'+plan['id']+'/execute',scope,{'digest':plan['digest'],'idempotency_key':key,'confirm':True})['operation']


def witness(s,a,body,baseline,plan):
    head=git(a,'rev-parse','HEAD');index=(a/'.git/index').read_bytes();neighbor=(a/BETA).read_bytes();protected=(a/'old.txt').read_bytes()
    key=uuid.uuid4().hex; op=execute(s,plan,key=key);result=wait(s,op['id'],timeout=90)
    assert result['state']=='succeeded',result
    assert result['receipt']['verified'] and not result['receipt']['committed']
    assert (a/ALPHA).read_bytes()==baseline and (a/BETA).read_bytes()==neighbor and (a/'old.txt').read_bytes()==protected
    assert git(a,'rev-parse','HEAD')==head and (a/'.git/index').read_bytes()==index
    assert execute(s,plan,key=key)['id']==op['id']
    assert (a/'.git'/('revision-service-restore-'+op['id'])/'previous').read_bytes()==b'new website\n'


def test_production_scoped_restore_preserves_head_index_and_unrelated_work(production):
    s,a,b,p,q,body,baseline=production
    (a/BETA).write_bytes(b'unrelated staged\n');git(a,'add','--',BETA);(a/BETA).write_bytes(b'unrelated working\n')
    plan=prepare(s,body);assert plan['website_site']=='alpha-site'
    assert plan['effects']['commit'] is False and plan['effects']['index_changed'] is False
    witness(s,a,body,baseline,plan)


def test_scope_cannot_be_removed_rebound_or_forged(production):
    s,a,b,p,q,body,baseline=production
    refuse('INSTALLATION_WORKTREE_PROTECTED',lambda:prepare(s,body,None))
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:prepare(s,{**body,'path':BETA}))
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:prepare(s,{**body,'path':'old.txt'}))
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:prepare(s,{**body,'historical_path':BETA}))
    refuse('WEBSITE_PATH_OUTSIDE_SCOPE',lambda:prepare(s,{**body,'historical_path':'old.txt'}))
    refuse('INVALID_SELECTION',lambda:prepare(s,{**body,'path':'runtime/websites/alpha-site/../beta-site/index.html'}))
    refuse('INVALID_FIELDS',lambda:prepare(s,{**body,'website_site':'alpha-site'}))
    refuse('INSTALLATION_WORKTREE_PROTECTED',lambda:prepare(s,{**body,'kind':'switch_branch'}))
    plan=prepare(s,body)
    refuse('WEBSITE_SCOPE_MISMATCH',lambda:execute(s,plan,None))
    refuse('WEBSITE_SCOPE_MISMATCH',lambda:execute(s,plan,{'site':'beta-site'}))
    assert (a/ALPHA).read_bytes()==b'new website\n'


def test_production_lock_and_stale_content_still_refused(production):
    s,a,b,p,q,body,baseline=production
    plan=prepare(s,body)
    locked=s.transition(p,'lock',1)
    refuse('WRITE_SCOPE_DENIED',lambda:prepare(s,{**body,'expected_version':locked['version']}))
    refuse('STALE_VERSION',lambda:execute(s,plan))
    unlocked=s.transition(p,'unlock',locked['version']);plan=prepare(s,{**body,'expected_version':unlocked['version']})
    (a/ALPHA).write_bytes(b'external edit\n')
    result=wait(s,execute(s,plan)['id'],timeout=90)
    assert result['state']=='failed' and result['code']=='STALE_PLAN',result
    assert (a/ALPHA).read_bytes()==b'external edit\n'


def test_preexisting_unscoped_plan_cannot_gain_production_authority(production):
    s,a,b,p,q,body,baseline=production
    isolated=RevisionService(s.state_root,s.roots,write_roots=s.roots,main_root=a)
    plan=prepare(isolated,body,None);assert 'website_site' not in plan
    refuse('INSTALLATION_WORKTREE_PROTECTED',lambda:execute(s,plan))
    assert (a/ALPHA).read_bytes()==b'new website\n'


def test_nested_repository_invalidates_plan(production):
    s,a,b,p,q,body,baseline=production
    plan=prepare(s,body);git(a/'runtime/websites/alpha-site','init','--template=')
    refuse('WEBSITE_REPOSITORY_UNREGISTERED',lambda:execute(s,plan))
    # Direct worker admission must not depend on a browser query.
    refuse('UNSUPPORTED_PATH',lambda:SelectedRevisions(s).execute(plan['id'],plan['digest'],uuid.uuid4().hex,True))
    assert (a/ALPHA).read_bytes()==b'new website\n'


def test_production_scoped_recovery_preserves_original(production,monkeypatch):
    s,a,b,p,q,body,baseline=production
    plan=prepare(s,body);dest=a/ALPHA;original=os.link
    def interrupt(src,dst,*args,**kwargs):
        if Path(dst)==dest:raise OSError('injected interruption')
        return original(src,dst,*args,**kwargs)
    with monkeypatch.context() as m:
        m.setattr(os,'link',interrupt);result=wait(s,execute(s,plan)['id'],timeout=90)
        assert result['state']=='recovery_required',result
    assert not dest.exists()
    restart=RevisionService(s.state_root,s.roots,main_root=a,production_paths=[a])
    for _ in range(100):
        from main_computer.revision_service import RevisionError
        try:
            recovered=call(restart,'POST','operations/'+result['id']+'/reconcile',None,{'confirm':True})['operation'];break
        except RevisionError as exc:
            if exc.code!='OPERATION_ACTIVE':raise
            time.sleep(.02)
    else:pytest.fail('operation lock not released')
    assert recovered['state']=='succeeded' and recovered['receipt']['reconciled']
    assert dest.read_bytes()==baseline
    assert (a/'.git'/('revision-service-restore-'+result['id'])/'previous').read_bytes()==b'new website\n'


def test_known_incumbent_hook_inspected_not_executed(production):
    import hashlib
    s,a,b,p,q,body,baseline=production
    hook=Path(__file__).resolve().parents[1]/'.githooks/pre-commit'
    raw=hook.read_bytes().replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()==INCUMBENT_SHA256
    (a/'.githooks').mkdir();(a/'.githooks/pre-commit').write_bytes(raw)
    git(a,'config','core.hooksPath','.githooks')
    plan=prepare(s,body);witness(s,a,body,baseline,plan)


def test_unknown_hook_still_refused(production):
    s,a,b,p,q,body,baseline=production
    (a/'.git/hooks').mkdir(exist_ok=True)
    (a/'.git/hooks/pre-commit').write_bytes(b'unknown hook\n')
    refuse('HOOK_POLICY_UNSUPPORTED',lambda:prepare(s,body))
    assert (a/ALPHA).read_bytes()==b'new website\n'


def test_worker_revalidates_scope_after_reservation(production,monkeypatch):
    s,a,b,p,q,body,baseline=production
    plan=prepare(s,body);queued=[]
    worker=SelectedRevisions.worker
    monkeypatch.setattr(SelectedRevisions,'worker',lambda self,op:queued.append(op))
    op=execute(s,plan)
    for _ in range(100):
        if queued:break
        time.sleep(.02)
    assert queued==[op['id']]
    git(a/'runtime/websites/alpha-site','init','--template=')
    # Execute the reserved worker, including its original semaphore release.
    worker(SelectedRevisions(s),op['id'])
    result=wait(s,op['id']);assert result['state']=='failed' and result['code']=='UNSUPPORTED_PATH',result
    assert (a/ALPHA).read_bytes()==b'new website\n'
