"""Independent Git witnesses for advanced local revision operations."""
import base64
import hashlib
import os
import subprocess
import sys
import time
import uuid
from urllib.parse import urlencode
import pytest
from main_computer.revision_service import RevisionService, RevisionError
from main_computer.viewport_routes_revision_service import dispatch, ROOT
from test_revision_service_revctrl02b1 import setup, git, commit_fixture, enroll
from test_revision_service_revctrl02b2 import start, wait
from test_revision_service_revctrl02b3 import oid, get, intent, execute


def fixture(setup):
    s,a,b=setup;commit_fixture(a);return s,a,enroll(s,a)['id']

def post(s,pid,route,body): return dispatch(s,'POST',ROOT+f'/repositories/{pid}/{route}','',body)[1]

def run(s,p):
    result,_=execute(s,p);assert result['state']=='succeeded',result;assert result['receipt']['verified'];return result


def test_branch_lifecycle_atomic_ref_batch(setup):
    s,a,pid=fixture(setup);head=oid(a);idx=(a/'.git/index').read_bytes()
    run(s,intent(s,pid,'create_branch',name='feature',revision=head));assert oid(a,'feature')==head
    run(s,intent(s,pid,'rename_branch',name='feature',new_name='review',revision=head))
    assert [r['ref'] for r in get(s,pid,'branches')['branches']]==['refs/heads/main','refs/heads/review']
    run(s,intent(s,pid,'retire_branch',name='review',revision=head))
    assert git(a,'branch','--list').strip()==b'* main' and oid(a)==head and (a/'.git/index').read_bytes()==idx


def test_branch_refusal_stale_and_unmerged(setup):
    s,a,pid=fixture(setup);head=oid(a)
    with pytest.raises(RevisionError) as e: intent(s,pid,'retire_branch',name='main',revision=head)
    assert e.value.code=='ACTIVE_BRANCH'
    git(a,'checkout','-b','feature');git(a,'commit','--allow-empty','-m','work');feature=oid(a);git(a,'checkout','main')
    with pytest.raises(RevisionError) as e: intent(s,pid,'retire_branch',name='feature',revision=feature)
    assert e.value.code=='UNMERGED_BRANCH'
    p=intent(s,pid,'create_branch',name='pending',revision=head);git(a,'branch','pending',feature)
    result,_=execute(s,p);assert result['state']=='failed';assert oid(a,'pending')==feature


def test_shelf_pins_exact_selected_work_and_restore(setup):
    s,a,pid=fixture(setup);head=oid(a);(a/'old.txt').write_bytes(b'draft\n');(a/'new.txt').write_bytes(b'new bytes\0');(a/'both.txt').write_bytes(b'unrelated');git(a,'add','both.txt');idx=(a/'.git/index').read_bytes()
    r=run(s,intent(s,pid,'preserve_shelf',name='campaign',paths=['old.txt','new.txt'],source='worktree',message='Keep draft'))
    shelf=r['receipt']['updates'][0]['new'];assert git(a,'show',shelf+':old.txt')==b'draft\n';assert git(a,'show',shelf+':new.txt')==b'new bytes\0';assert git(a,'show',shelf+':both.txt')==b'original\n'
    assert oid(a)==head and (a/'.git/index').read_bytes()==idx and (a/'new.txt').read_bytes()==b'new bytes\0'
    assert get(s,pid,'shelves')['shelves']==[{'ref':'refs/revision-service/shelves/campaign','oid':shelf}]
    (a/'old.txt').write_bytes(b'original\n');run(s,intent(s,pid,'restore_historical_file',revision=shelf,path='old.txt'));assert (a/'old.txt').read_bytes()==b'draft\n'
    with pytest.raises(RevisionError) as e: intent(s,pid,'retire_shelf',name='campaign',revision=shelf)
    assert e.value.code=='UNMERGED_SHELF'


def test_precise_line_selection_and_remaining_changes(setup):
    s,a,pid=fixture(setup);(a/'old.txt').write_bytes(b'a\nb\nc\nd\ne\n');git(a,'add','old.txt');git(a,'commit','-m','lines')
    (a/'old.txt').write_bytes(b'A\nB\nc\nD\ne\n');(a/'both.txt').write_bytes(b'staged elsewhere');git(a,'add','both.txt')
    d=get(s,pid,'precise-diff',path='old.txt');assert len(d['edits'])==2
    p=intent(s,pid,'preserve_precise_work',path='old.txt',before_sha256=d['before_sha256'],after_sha256=d['after_sha256'],choices=[{'edit':0,'units':[1]}],message='Only B')
    run(s,p);assert git(a,'show','HEAD:old.txt')==b'a\nB\nc\nd\ne\n';assert (a/'old.txt').read_bytes()==b'A\nB\nc\nD\ne\n';assert git(a,'show',':both.txt')==b'staged elsewhere';assert git(a,'diff','--name-only').strip()==b'old.txt'
    d=get(s,pid,'precise-diff',path='old.txt');run(s,intent(s,pid,'preserve_precise_work',path='old.txt',before_sha256=d['before_sha256'],after_sha256=d['after_sha256'],choices=[{'edit':0},{'edit':1}],message='Rest'))
    assert git(a,'show','HEAD:old.txt')==(a/'old.txt').read_bytes()


def test_precise_stale_and_selected_staging_refused(setup):
    s,a,pid=fixture(setup);(a/'old.txt').write_bytes(b'change\n');d=get(s,pid,'precise-diff',path='old.txt');p=intent(s,pid,'preserve_precise_work',path='old.txt',before_sha256=d['before_sha256'],after_sha256=d['after_sha256'],choices=[{'edit':0}],message='work');(a/'old.txt').write_bytes(b'changed again\n')
    r,_=execute(s,p);assert r['state']=='failed' and r['code']=='STALE_PLAN'
    git(a,'add','old.txt');d=get(s,pid,'precise-diff',path='old.txt')
    with pytest.raises(RevisionError) as e: intent(s,pid,'preserve_precise_work',path='old.txt',before_sha256=d['before_sha256'],after_sha256=d['after_sha256'],choices=[{'edit':0}],message='work')
    assert e.value.code=='PRECISE_SELECTION_CONFLICT'


def test_changeset_persists_and_scopes_commit(setup):
    s,a,pid=fixture(setup);c=post(s,pid,'changesets',{'name':'Campaign','paths':['old.txt']})['changeset'];other=post(s,pid,'changesets',{'name':'Other','paths':['both.txt']})['changeset']
    s=RevisionService(s.state_root,s.roots,write_roots=s.write_roots);assert {r['id'] for r in get(s,pid,'changesets')['changesets']}=={c['id'],other['id']}
    c=post(s,pid,f"changesets/{c['id']}/update",{'expected_version':1,'name':'Campaign renamed','paths':['old.txt','deleted.txt']})['changeset'];assert c['version']==2
    with pytest.raises(RevisionError) as e: post(s,pid,f"changesets/{c['id']}/close",{'expected_version':1})
    assert e.value.code=='STALE_VERSION'
    (a/'old.txt').write_bytes(b'new');(a/'deleted.txt').unlink();(a/'both.txt').write_bytes(b'unrelated');git(a,'add','both.txt')
    run(s,intent(s,pid,'preserve_changeset',changeset_id=c['id'],changeset_version=2,source='worktree',message='Commit campaign'))
    assert git(a,'show','HEAD:old.txt')==b'new' and git(a,'show','HEAD:both.txt')==b'original\n' and git(a,'show',':both.txt')==b'unrelated'
    assert post(s,pid,f"changesets/{c['id']}/close",{'expected_version':2})['changeset']['closed']


def test_portable_patch_roundtrip_binary_delete_and_reverse(setup):
    s,a,pid=fixture(setup);before=oid(a);git(a,'checkout','-b','source');(a/'old.txt').write_bytes(b'new\0');(a/'deleted.txt').unlink();(a/'bin.dat').write_bytes(b'\x00\xff');git(a,'add','-A');git(a,'commit','-m','target');after=oid(a);git(a,'checkout','main')
    patch=post(s,pid,'patch-export',{'before':before,'after':after,'paths':['old.txt','deleted.txt','bin.dat']})['patch'];assert patch['format']=='revision-content-patch-v1'
    p=intent(s,pid,'apply_revision_patch',patch=patch,message='Apply patch');run(s,p)
    assert git(a,'rev-parse','HEAD^{tree}')==git(a,'rev-parse',after+'^{tree}');assert (a/'old.txt').read_bytes()==b'original\n' and not (a/'bin.dat').exists()
    with pytest.raises(RevisionError) as e: intent(s,pid,'apply_revision_patch',patch=patch,message='Repeat')
    assert e.value.code=='PATCH_CONFLICT'
    reverse=post(s,pid,'patch-export',{'before':after,'after':before,'paths':['old.txt','deleted.txt','bin.dat']})['patch'];run(s,intent(s,pid,'apply_revision_patch',patch=reverse,message='Reverse patch'));assert git(a,'rev-parse','HEAD^{tree}')==git(a,'rev-parse',before+'^{tree}')


def test_integrate_revision_and_branch_with_independent_witness(setup):
    s,a,pid=fixture(setup);base=oid(a);git(a,'checkout','-b','source');(a/'old.txt').write_bytes(b'incoming');git(a,'add','old.txt');git(a,'commit','-m','incoming');incoming=oid(a);(a/'new.txt').write_bytes(b'other');git(a,'add','new.txt');git(a,'commit','-m','next');tip=oid(a);git(a,'checkout','main');(a/'both.txt').write_bytes(b'local');git(a,'add','both.txt');git(a,'commit','-m','local')
    run(s,intent(s,pid,'integrate_revision',revision=incoming,message='Pick incoming'));local=oid(a);assert git(a,'show','HEAD:old.txt')==b'incoming' and (a/'old.txt').read_bytes()==b'original\n'
    r=run(s,intent(s,pid,'integrate_branch',revision=tip,message='Integrate branch'));assert git(a,'rev-list','--parents','-n','1','HEAD').decode().split()==[oid(a),local,tip];assert git(a,'show','HEAD:new.txt')==b'other' and git(a,'show','HEAD:both.txt')==b'local';assert not (a/'new.txt').exists()


def test_conflicting_integration_refuses_without_mutation(setup):
    s,a,pid=fixture(setup);git(a,'checkout','-b','source');(a/'old.txt').write_bytes(b'incoming');git(a,'add','old.txt');git(a,'commit','-m','incoming');incoming=oid(a);git(a,'checkout','main');(a/'old.txt').write_bytes(b'local');git(a,'add','old.txt');git(a,'commit','-m','local');head=oid(a);idx=(a/'.git/index').read_bytes()
    for kind in ('integrate_revision','integrate_branch'):
        with pytest.raises(RevisionError) as e: intent(s,pid,kind,revision=incoming,message='Integrate')
        assert e.value.code=='INTEGRATION_CONFLICT'
    assert oid(a)==head and (a/'.git/index').read_bytes()==idx


def test_reflog_recover_and_exclusions(setup):
    s,a,pid=fixture(setup);base=oid(a);git(a,'commit','--allow-empty','-m','Lost revision');lost=oid(a);git(a,'reset','--hard',base)
    assert any(r['oid']==lost for r in get(s,pid,'recovery')['revisions']);run(s,intent(s,pid,'recover_revision',name='recovered',revision=lost));assert oid(a,'recovered')==lost
    exclusions=post(s,pid,'exclusions',{'paths':['ignored.txt','old.txt']})['exclusions'];assert exclusions[0]['ignored'] and exclusions[0]['pattern']=='ignored.txt' and not exclusions[1]['ignored']


def test_git_patch_binary_reverse_scope_and_no_plan_object_mutation(setup):
    s,a,pid=fixture(setup);before=oid(a);git(a,'checkout','-b','patchsource');(a/'old.txt').write_bytes(b'changed\n');(a/'binary.dat').write_bytes(b'\x00\xff\x00');git(a,'add','-A');git(a,'commit','-m','source');after=oid(a);git(a,'checkout','main')
    patch=post(s,pid,'git-patch-export',{'before':before,'after':after,'paths':['old.txt','binary.dat']})['patch'];assert b'GIT binary patch' in base64.b64decode(patch['data'])
    def objects(): return {p.relative_to(a/'.git/objects').as_posix():p.read_bytes() for p in (a/'.git/objects').rglob('*') if p.is_file()}
    old=objects();idx=(a/'.git/index').read_bytes()
    with pytest.raises(RevisionError) as e: intent(s,pid,'apply_git_patch',data=patch['data'],paths=['old.txt'],reverse=False,message='wrong scope')
    assert e.value.code=='PATCH_SCOPE_MISMATCH' and objects()==old and (a/'.git/index').read_bytes()==idx
    p=intent(s,pid,'apply_git_patch',data=patch['data'],paths=patch['paths'],reverse=False,message='Apply standard Git patch');assert objects()==old
    run(s,p);assert git(a,'rev-parse','HEAD^{tree}')==git(a,'rev-parse',after+'^{tree}')
    run(s,intent(s,pid,'apply_git_patch',data=patch['data'],paths=patch['paths'],reverse=True,message='Reverse standard Git patch'));assert git(a,'rev-parse','HEAD^{tree}')==git(a,'rev-parse',before+'^{tree}')


def test_ignore_rules_order_preserved_and_safe_dirty_replacement(setup):
    s,a,pid=fixture(setup);(a/'.gitignore').write_bytes(b'# modified\r\nignored.txt\r\n');data=get(s,pid,'ignore-rules',path='.gitignore');assert data['newline']=='crlf' and data['lines']==['# modified','ignored.txt']
    idx=(a/'.git/index').read_bytes();head=oid(a)
    p=intent(s,pid,'edit_ignore_rules',path='.gitignore',expected_sha256=data['sha256'],lines=['# new','*.tmp','!safe.tmp'],newline='crlf',terminal_newline=True)
    r=run(s,p);assert (a/'.gitignore').read_bytes()==b'# new\r\n*.tmp\r\n!safe.tmp\r\n' and (a/'.git/index').read_bytes()==idx and oid(a)==head
    assert (a/'.git'/('revision-service-restore-'+r['id'])/'previous').read_bytes()==b'# modified\r\nignored.txt\r\n'
    data=post(s,pid,'exclusions',{'paths':['discard.tmp','safe.tmp']})['exclusions'];assert data[0]['ignored'] and not data[1]['ignored']


def test_materialize_revision_file_explicit_dirty_authority(setup):
    s,a,pid=fixture(setup);head=oid(a);(a/'old.txt').write_bytes(b'uncommitted work');sha=hashlib.sha256(b'uncommitted work').hexdigest();idx=(a/'.git/index').read_bytes()
    p=intent(s,pid,'materialize_revision_file',path='old.txt',revision=head,expected_sha256=sha);r=run(s,p)
    assert (a/'old.txt').read_bytes()==b'original\n' and oid(a)==head and (a/'.git/index').read_bytes()==idx
    assert (a/'.git'/('revision-service-restore-'+r['id'])/'previous').read_bytes()==b'uncommitted work'
    with pytest.raises(RevisionError) as e: intent(s,pid,'materialize_revision_file',path='old.txt',revision=head,expected_sha256=sha)
    assert e.value.code=='STALE_PLAN'


def test_changeset_plan_refuses_later_selection_change(setup):
    s,a,pid=fixture(setup);c=post(s,pid,'changesets',{'name':'Campaign','paths':['old.txt']})['changeset'];(a/'old.txt').write_bytes(b'new')
    p=intent(s,pid,'preserve_changeset',changeset_id=c['id'],changeset_version=1,source='worktree',message='Preserve');assert p['changeset']=={'id':c['id'],'version':1}
    post(s,pid,f"changesets/{c['id']}/update",{'expected_version':1,'name':'Other scope','paths':['both.txt']})
    with pytest.raises(RevisionError) as e: start(s,p)
    assert e.value.code=='STALE_VERSION'


def test_archive_branch_extend_and_verified_removal(setup):
    s,a,pid=fixture(setup);head=oid(a);(a/'loose.txt').write_bytes(b'untracked keep');idx=(a/'.git/index').read_bytes()
    p=intent(s,pid,'archive_selected_work',name='library',paths=['old.txt','loose.txt'],source='worktree',message='Archive selected');r=run(s,p);first=r['receipt']['updates'][0]['new']
    assert git(a,'ls-tree','--name-only',first).splitlines()==[b'loose.txt',b'old.txt'] and oid(a)==head and (a/'.git/index').read_bytes()==idx
    (a/'both.txt').write_bytes(b'new draft');r=run(s,intent(s,pid,'archive_selected_work',name='library',paths=['both.txt'],source='worktree',message='Extend archive'));tip=r['receipt']['updates'][0]['new']
    assert oid(a,'refs/heads/revision-archive/library')==tip and oid(a,tip+'^')==first and git(a,'show',tip+':loose.txt')==b'untracked keep'
    assert get(s,pid,'archives')['archives']==[{'ref':'refs/heads/revision-archive/library','oid':tip}]
    p=intent(s,pid,'remove_archived_file',name='library',revision=first,path='loose.txt',expected_sha256=hashlib.sha256(b'untracked keep').hexdigest());r=run(s,p)
    assert not (a/'loose.txt').exists() and (a/'.git'/('revision-service-restore-'+r['id'])/'previous').read_bytes()==b'untracked keep' and (a/'.git/index').read_bytes()==idx
    (a/'old.txt').write_bytes(b'newer unarchived');
    with pytest.raises(RevisionError) as e: intent(s,pid,'remove_archived_file',name='library',revision=first,path='old.txt',expected_sha256=hashlib.sha256(b'newer unarchived').hexdigest())
    assert e.value.code=='ARCHIVE_CONTENT_MISMATCH'
    (a/'old.txt').write_bytes(b'original\n');run(s,intent(s,pid,'remove_archived_file',name='library',revision=tip,path='old.txt',expected_sha256=hashlib.sha256(b'original\n').hexdigest()));assert not (a/'old.txt').exists() and git(a,'show',':old.txt')==b'original\n'


def test_clean_branch_switch_materializes_exact_tree(setup):
    s,a,pid=fixture(setup);before=oid(a);git(a,'checkout','-b','feature');(a/'old.txt').write_bytes(b'feature bytes');(a/'deleted.txt').unlink();(a/'new.txt').write_bytes(b'added');git(a,'add','-A');git(a,'commit','-m','feature');after=oid(a);git(a,'checkout','main')
    run(s,intent(s,pid,'switch_branch',name='feature',revision=after));assert oid(a)==after and git(a,'symbolic-ref','--short','HEAD').strip()==b'feature' and (a/'new.txt').read_bytes()==b'added' and not (a/'deleted.txt').exists() and (a/'old.txt').read_bytes()==b'feature bytes' and not git(a,'status','--porcelain')
    run(s,intent(s,pid,'switch_branch',name='main',revision=before));assert oid(a)==before and (a/'deleted.txt').exists() and not (a/'new.txt').exists()


@pytest.mark.parametrize('dirty',['tracked','staged','untracked','ignored'])
def test_branch_switch_refuses_dirty_state(setup,dirty):
    s,a,pid=fixture(setup);before=oid(a);git(a,'branch','feature');name={'tracked':'old.txt','staged':'old.txt','untracked':'loose','ignored':'ignored.txt'}[dirty];(a/name).write_bytes(b'preserve');
    if dirty=='staged': git(a,'add',name)
    with pytest.raises(RevisionError) as e: intent(s,pid,'switch_branch',name='feature',revision=before)
    assert e.value.code=='DIRTY_CHECKOUT' and (a/name).read_bytes()==b'preserve' and oid(a)==before


def test_stop_tracking_keeps_local_bytes_and_other_staged_changes(setup):
    s,a,pid=fixture(setup);(a/'old.txt').write_bytes(b'local kept');(a/'both.txt').write_bytes(b'unrelated staged');git(a,'add','both.txt')
    run(s,intent(s,pid,'stop_tracking_selected',paths=['old.txt'],message='Stop tracking old file'))
    assert b'old.txt' not in git(a,'ls-files','-z').split(b'\0') and (a/'old.txt').read_bytes()==b'local kept' and git(a,'show',':both.txt')==b'unrelated staged'


def test_materialize_absence_preserves_original(setup):
    s,a,pid=fixture(setup);(a/'old.txt').unlink();git(a,'add','old.txt');git(a,'commit','-m','Remove file');head=oid(a);(a/'old.txt').write_bytes(b'working only');idx=(a/'.git/index').read_bytes()
    r=run(s,intent(s,pid,'materialize_revision_absence',revision=head,path='old.txt',expected_sha256=hashlib.sha256(b'working only').hexdigest()))
    assert not (a/'old.txt').exists() and (a/'.git'/('revision-service-restore-'+r['id'])/'previous').read_bytes()==b'working only' and (a/'.git/index').read_bytes()==idx


def test_real_process_death_after_branch_ref_transaction(setup):
    from pathlib import Path
    s,a,pid=fixture(setup);head=oid(a);git(a,'branch','old');p=intent(s,pid,'rename_branch',name='old',new_name='new',revision=head);key=uuid.uuid4().hex
    script='''
import os,sys,time
from main_computer.revision_service import RevisionService
from main_computer.revision_service.selected import SelectedRevisions
state,root,plan,digest,key=sys.argv[1:]
s=RevisionService(state,[root],write_roots=[root]);original=s.git.finish_ref_transaction
def stop(*args,**kw):
    original(*args,**kw);os._exit(75)
s.git.finish_ref_transaction=stop
SelectedRevisions(s).execute(plan,digest,key,True)
while True: time.sleep(.1)
'''
    done=subprocess.run([sys.executable,'-c',script,str(s.state_root),str(s.roots[0]),p['id'],p['digest'],key],cwd=Path(__file__).resolve().parents[1],timeout=90)
    assert done.returncode==75 and oid(a,'new')==head and b'old' not in git(a,'branch','--list')
    r=dispatch(s,'GET',ROOT+'/operations',f'project_id={pid}&idempotency_key={key}')[1]['operation'];assert r['state']=='prepared'
    r=dispatch(s,'POST',ROOT+'/operations/'+r['id']+'/reconcile','',{'confirm':True})[1]['operation'];assert r['state']=='succeeded' and r['receipt']['reconciled'] and start(s,p,key)[0]==r['id']


def test_real_process_death_after_checkout_publication(setup):
    from pathlib import Path
    s,a,pid=fixture(setup);git(a,'checkout','-b','feature');(a/'old.txt').write_bytes(b'feature');git(a,'add','old.txt');git(a,'commit','-m','feature');target=oid(a);git(a,'checkout','main');p=intent(s,pid,'switch_branch',name='feature',revision=target);key=uuid.uuid4().hex
    script='''
import os,sys,time
from main_computer.revision_service import RevisionService
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_service.checkout import Checkout
state,root,plan,digest,key=sys.argv[1:]
s=RevisionService(state,[root],write_roots=[root]);original=Checkout.observe
def stop(self,*args,**kw):
    result=original(self,*args,**kw)
    if result: os._exit(75)
    return result
Checkout.observe=stop
SelectedRevisions(s).execute(plan,digest,key,True)
while True: time.sleep(.1)
'''
    done=subprocess.run([sys.executable,'-c',script,str(s.state_root),str(s.roots[0]),p['id'],p['digest'],key],cwd=Path(__file__).resolve().parents[1],timeout=120)
    assert done.returncode==75 and oid(a)==target and (a/'old.txt').read_bytes()==b'feature'
    r=dispatch(s,'GET',ROOT+'/operations',f'project_id={pid}&idempotency_key={key}')[1]['operation'];assert r['state']=='prepared'
    r=dispatch(s,'POST',ROOT+'/operations/'+r['id']+'/reconcile','',{'confirm':True})[1]['operation'];assert r['state']=='succeeded' and r['receipt']['reconciled'] and start(s,p,key)[0]==r['id']
