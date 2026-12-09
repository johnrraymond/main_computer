"""Independent Git witnesses for historical content and recoverable mutation."""
import base64
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlencode
import uuid

import pytest

from main_computer.revision_service import RevisionService, RevisionError
from main_computer.viewport_routes_revision_service import dispatch, ROOT
from test_revision_service_revctrl02b1 import setup, git, commit_fixture, enroll
from test_revision_service_revctrl02b2 import start, wait, plan


def oid(a,ref='HEAD'): return git(a,'rev-parse',ref).strip().decode()
def get(s,pid,kind,**q): return dispatch(s,'GET',ROOT+f'/repositories/{pid}/{kind}',urlencode(q))[1]
def intent(s,pid,kind,**q):
    return dispatch(s,'POST',ROOT+'/intents','',{'kind':kind,'project_id':pid,'expected_version':1,**q})[1]['plan']
def execute(s,p):
    op,key=start(s,p);return wait(s,op),key

def history_fixture(setup):
    s,a,b=setup;commit_fixture(a)
    binary=b'PK\0\xff'+bytes(range(256))*1050
    (a/'document.docx').write_bytes(binary);git(a,'add','document.docx');git(a,'commit','-m','Document initial checkpoint')
    before=oid(a)
    git(a,'mv','both.txt','renamed.txt')
    (a/'old.txt').write_bytes(b'edited\n');(a/'deleted.txt').unlink();(a/'document.docx').write_bytes(b'PK\0new workbook')
    (a/'added.txt').write_bytes(b'new\n');git(a,'add','-A');git(a,'commit','-m','Second milestone')
    after=oid(a);pid=enroll(s,a)['id']
    return s,a,pid,before,after,binary


def test_history_pinned_filters_and_graph(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    first=get(s,pid,'history',limit=1)
    assert first['anchor']==after and first['revisions'][0]['oid']==after and first['next_offset']==1
    assert first['revisions'][0]['parents']==[before]
    git(a,'commit','--allow-empty','-m','Later unrelated')
    page=get(s,pid,'history',anchor=after,offset=1,limit=1)
    assert page['revisions'][0]['oid']==before
    assert [r['oid'] for r in get(s,pid,'history',anchor=after,search='initial',author='Fixture')['revisions']]==[before]
    assert [r['oid'] for r in get(s,pid,'history',anchor=after,path='document.docx')['revisions']]==[after,before]
    detail=get(s,pid,'revision',oid=after)['revision']
    assert detail['message']=='Second milestone' and detail['author_name']=='Fixture Author'
    assert any(r['ref']=='refs/heads/main' for r in get(s,pid,'refs')['refs'])
    with pytest.raises(RevisionError) as e: get(s,pid,'history',offset=1)
    assert e.value.code=='ANCHOR_REQUIRED'


def test_follow_rename_preserves_actual_historical_paths(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    history=get(s,pid,'history',anchor=after,path='renamed.txt',follow='true')
    rows=history['revisions'];assert rows[0]['oid']==after
    assert rows[0]['path_changes'][0]['old_path']=='both.txt' and rows[0]['path_changes'][0]['path']=='renamed.txt'
    assert rows[-1]['path_changes'][0]['path']=='both.txt'
    paged=get(s,pid,'history',anchor=after,path='renamed.txt',follow='true',limit=1)
    page2=get(s,pid,'history',anchor=after,path='renamed.txt',follow='true',offset=paged['next_offset'],limit=1)
    assert page2['revisions'][0]==rows[1]
    assert base64.b64decode(get(s,pid,'content',oid=rows[-1]['oid'],path='both.txt')['data'])==b'original\n'


def test_binary_chunk_retrieval_and_readonly_state(setup):
    s,a,pid,before,after,binary=history_fixture(setup)
    (a/'old.txt').write_bytes(b'unrelated working');git(a,'add','old.txt')
    index=(a/'.git/index').read_bytes(); refs=git(a,'show-ref'); current=(a/'document.docx').read_bytes()
    data=bytearray(); offset=0
    while offset is not None:
        p=get(s,pid,'content',oid=before,path='document.docx',offset=offset,limit=65536)
        assert p['sha256']==hashlib.sha256(binary).hexdigest() and p['size']==len(binary)
        data.extend(base64.b64decode(p['data']));offset=p['next_offset']
    assert bytes(data)==binary==git(a,'show',before+':document.docx')
    assert (a/'.git/index').read_bytes()==index and git(a,'show-ref')==refs and (a/'document.docx').read_bytes()==current
    readonly=RevisionService(s.state_root,s.roots)
    assert get(readonly,pid,'revision',oid=before)['revision']['oid']==before
    with pytest.raises(RevisionError) as e: intent(readonly,pid,'restore_historical_file',revision=before,path='document.docx')
    assert e.value.code=='WRITE_SCOPE_DENIED'


def test_compare_tree_and_file(setup):
    s,a,pid,before,after,binary=history_fixture(setup)
    rows=get(s,pid,'compare',before=before,after=after)['changes']
    assert {r['status'][0] for r in rows}=={'A','D','M','R'}
    rename=next(r for r in rows if r['status'].startswith('R'))
    assert rename['old_path']=='both.txt' and rename['path']=='renamed.txt'
    text=get(s,pid,'file-compare',before=before,after=after,path='old.txt')
    assert text['classification']=='utf8_text' and '-original\n' in text['patch'] and '+edited\n' in text['patch']
    binary_diff=get(s,pid,'file-compare',before=before,after=after,path='document.docx')
    assert binary_diff['classification']=='binary_or_non_utf8' and binary_diff['before']['sha256']==hashlib.sha256(binary).hexdigest()
    unchanged=get(s,pid,'file-compare',before=before,after=after,path='renamed.txt',old_path='both.txt')
    assert not unchanged['changed'] and unchanged['patch']==''
    p=get(s,pid,'compare',before=before,after=after,limit=1)
    assert p['next_offset']==1 and get(s,pid,'compare',before=before,after=after,offset=1)['changes']==rows[1:]


@pytest.mark.parametrize('kind,query,code',[
    ('revision',{'oid':'HEAD'},'INVALID_REVISION'),('content',{'oid':'a'*40,'path':'old.txt'},'REVISION_NOT_FOUND'),
    ('history',{'path':'../outside'},'INVALID_SELECTION'),('history',{'follow':'true'},'INVALID_QUERY'),
    ('history',{'since':'2026-02-30'},'INVALID_QUERY'),('history',{'path':':(glob)*'},'INVALID_SELECTION'),
])
def test_invalid_history_requests(setup,kind,query,code):
    s,a,pid,*_=history_fixture(setup)
    with pytest.raises(RevisionError) as e: get(s,pid,kind,**query)
    assert e.value.code==code


def test_restore_working_content_commit_separate(setup):
    s,a,pid,before,after,binary=history_fixture(setup)
    (a/'old.txt').write_bytes(b'unrelated staged');git(a,'add','old.txt');(a/'old.txt').write_bytes(b'unrelated working')
    (a/'untracked').write_bytes(b'unrelated loose');index=(a/'.git/index').read_bytes()
    p=intent(s,pid,'restore_historical_file',revision=before,path='document.docx')
    assert p['effects']['commit'] is False and (a/'document.docx').read_bytes()==b'PK\0new workbook'
    result,key=execute(s,p);assert result['state']=='succeeded',result
    assert result['receipt']['verified'] and not result['receipt']['committed']
    assert (a/'document.docx').read_bytes()==binary and oid(a)==after and (a/'.git/index').read_bytes()==index
    assert (a/'old.txt').read_bytes()==b'unrelated working' and git(a,'show',':old.txt')==b'unrelated staged'
    assert (a/'untracked').read_bytes()==b'unrelated loose'
    assert (a/'.git'/('revision-service-restore-'+result['id'])/'previous').read_bytes()==b'PK\0new workbook'
    assert start(s,p,key)[0]==result['id']
    p2=plan(s,pid,['document.docx']);r,_=execute(s,p2);assert r['state']=='succeeded',r
    assert git(a,'show','HEAD:document.docx')==binary and git(a,'show',':old.txt')==b'unrelated staged'


def test_restore_deleted_path_and_rename_source(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    p=intent(s,pid,'restore_historical_file',revision=before,path='deleted.txt')
    r,_=execute(s,p);assert r['state']=='succeeded',r
    assert (a/'deleted.txt').read_bytes()==b'original\n' and oid(a)==after
    p=intent(s,pid,'restore_historical_file',revision=before,path='recovered.txt',historical_path='both.txt')
    r,_=execute(s,p);assert r['state']=='succeeded',r
    assert (a/'recovered.txt').read_bytes()==b'original\n' and (a/'renamed.txt').read_bytes()==b'original\n'


@pytest.mark.parametrize('dirty',['staged','working','untracked','deleted'])
def test_restore_refuses_dirty_destination(setup,dirty):
    s,a,pid,before,after,_=history_fixture(setup)
    dest='document.docx'
    if dirty=='deleted': (a/dest).unlink()
    elif dirty=='untracked': dest='deleted.txt';(a/dest).write_bytes(b'different untracked')
    else:
        (a/dest).write_bytes(b'dirty')
        if dirty=='staged':git(a,'add',dest)
    with pytest.raises(RevisionError) as e: intent(s,pid,'restore_historical_file',revision=before,path=dest)
    assert e.value.code=='DIRTY_RESTORE_DESTINATION' and oid(a)==after


def test_restore_stale_plan_never_overwrites(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    p=intent(s,pid,'restore_historical_file',revision=before,path='document.docx')
    (a/'document.docx').write_bytes(b'new external work')
    r,_=execute(s,p);assert r['state']=='failed' and r['code']=='STALE_PLAN',r
    assert (a/'document.docx').read_bytes()==b'new external work' and oid(a)==after


@pytest.mark.parametrize('phase',['after_move','after_link','foreign_destination'])
def test_restore_interruptions_reconcile_or_refuse(setup,monkeypatch,phase):
    s,a,pid,before,after,binary=history_fixture(setup)
    p=intent(s,pid,'restore_historical_file',revision=before,path='document.docx');dest=a/'document.docx'
    original=os.link
    def interrupt(src,dst,*args,**kwargs):
        if Path(dst)==dest:
            if phase=='after_link':original(src,dst,*args,**kwargs)
            if phase=='foreign_destination':dest.write_bytes(b'foreign editor write')
            raise OSError('injected interruption')
        return original(src,dst,*args,**kwargs)
    with monkeypatch.context() as m:
        m.setattr(os,'link',interrupt); r,key=execute(s,p)
        assert r['state']=='recovery_required',r
    restart=RevisionService(s.state_root,s.roots,write_roots=s.write_roots)
    def reconcile():
        for _ in range(100):
            try: return dispatch(restart,'POST',ROOT+'/operations/'+r['id']+'/reconcile','',{'confirm':True})[1]['operation']
            except RevisionError as e:
                if e.code!='OPERATION_ACTIVE': raise
                time.sleep(.02)
        pytest.fail('lock not released')
    backup=a/'.git'/('revision-service-restore-'+r['id'])/'previous'
    assert backup.read_bytes()==b'PK\0new workbook'
    if phase=='foreign_destination':
        with pytest.raises(RevisionError) as e: reconcile()
        assert e.value.code=='RECOVERY_BLOCKED' and dest.read_bytes()==b'foreign editor write'
    else:
        recovered=reconcile();assert recovered['state']=='succeeded' and recovered['receipt']['reconciled'];assert dest.read_bytes()==binary
    assert oid(a)==after and start(restart,p,key)[0]==r['id']


def test_reverse_selected_changes_with_no_history_rewrite(setup):
    s,a,pid,before,after,binary=history_fixture(setup)
    (a/'old.txt').write_bytes(b'unrelated staged');git(a,'add','old.txt');(a/'old.txt').write_bytes(b'unrelated later')
    p=intent(s,pid,'reverse_revision',revision=after,paths=['document.docx','added.txt','deleted.txt','both.txt','renamed.txt'],message='Reverse selected milestone changes')
    assert p['effects']['working_files_unchanged']
    r,key=execute(s,p);assert r['state']=='succeeded',r
    assert oid(a,'HEAD^')==after and git(a,'show','HEAD:document.docx')==binary
    assert git(a,'show','HEAD:deleted.txt')==b'original\n' and git(a,'show','HEAD:both.txt')==b'original\n'
    assert git(a,'ls-tree','--name-only','HEAD','added.txt','renamed.txt')==b''
    assert git(a,'show','HEAD:old.txt')==b'edited\n' and git(a,'show',':old.txt')==b'unrelated staged'
    assert (a/'document.docx').read_bytes()==b'PK\0new workbook' and (a/'added.txt').read_bytes()==b'new\n' and (a/'renamed.txt').exists()
    assert (a/'old.txt').read_bytes()==b'unrelated later' and start(s,p,key)[0]==r['id']


def test_reverse_conflict_does_not_discard_later_changes(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    (a/'old.txt').write_bytes(b'later change');git(a,'add','old.txt');git(a,'commit','-m','later')
    head=oid(a)
    with pytest.raises(RevisionError) as e: intent(s,pid,'reverse_revision',revision=after,paths=['old.txt'],message='reverse')
    assert e.value.code=='REVERSE_CONFLICT' and oid(a)==head


def test_named_checkpoint_cas_and_retry(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    p=intent(s,pid,'establish_checkpoint',revision=before,name='milestone/first')
    assert not any(r['ref']=='refs/tags/milestone/first' for r in get(s,pid,'refs')['refs'])
    result,key=execute(s,p);assert result['state']=='succeeded',result
    assert oid(a,'refs/tags/milestone/first')==before and oid(a)==after and start(s,p,key)[0]==result['id']
    with pytest.raises(RevisionError) as e: intent(s,pid,'establish_checkpoint',revision=after,name='milestone/first')
    assert e.value.code=='CHECKPOINT_EXISTS'
    p=intent(s,pid,'establish_checkpoint',revision=before,name='collision');git(a,'tag','collision',after)
    r,_=execute(s,p);assert r['state']=='failed' and oid(a,'refs/tags/collision')==after


def test_real_process_death_after_restore_relocation(setup):
    s,a,pid,before,after,binary=history_fixture(setup)
    p=intent(s,pid,'restore_historical_file',revision=before,path='document.docx');key=uuid.uuid4().hex
    script='''
import sys, os, time
from pathlib import Path
from main_computer.revision_service import RevisionService
from main_computer.revision_service.selected import SelectedRevisions
state,root,pid,digest,key=sys.argv[1:]
s=RevisionService(state,[root],write_roots=[root])
original=os.rename
def stop(src,dst,*a,**kw):
    original(src,dst,*a,**kw)
    if Path(dst).name=='previous': os._exit(74)
os.rename=stop
SelectedRevisions(s).execute(pid,digest,key,True)
while True: time.sleep(.1)
'''
    done=subprocess.run([sys.executable,'-c',script,str(s.state_root),str(s.roots[0]),p['id'],p['digest'],key],cwd=Path(__file__).resolve().parents[1],timeout=90)
    assert done.returncode==74
    r=dispatch(s,'GET',ROOT+'/operations',f'project_id={pid}&idempotency_key={key}')[1]['operation']
    assert r['state']=='prepared' and not (a/'document.docx').exists()
    r=dispatch(s,'POST',ROOT+'/operations/'+r['id']+'/reconcile','',{'confirm':True})[1]['operation']
    assert r['state']=='succeeded' and r['receipt']['reconciled'] and (a/'document.docx').read_bytes()==binary and oid(a)==after


def test_path_scoped_compare_preserves_rename_classification(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    for path in ('both.txt','renamed.txt'):
        rows=get(s,pid,'compare',before=before,after=after,path=path)['changes']
        assert len(rows)==1 and rows[0]['status']=='R100'
        assert rows[0]['old_path']=='both.txt' and rows[0]['path']=='renamed.txt'


def test_merge_graph_and_directory_history(setup):
    s,a,b=setup;commit_fixture(a);base=oid(a)
    git(a,'switch','-c','topic');(a/'folder').mkdir();(a/'folder'/'topic.txt').write_bytes(b'topic\n')
    git(a,'add','folder');git(a,'commit','-m','topic');topic=oid(a)
    git(a,'switch','main');(a/'main.txt').write_bytes(b'main\n');git(a,'add','main.txt');git(a,'commit','-m','main');main=oid(a)
    git(a,'merge','--no-ff','-m','integrated','topic');merged=oid(a);pid=enroll(s,a)['id']
    rows=get(s,pid,'history')['revisions'];assert rows[0]['parents']==[main,topic]
    assert {x['oid'] for x in rows}=={merged,main,topic,base}
    assert topic in {r['oid'] for r in get(s,pid,'history',path='folder')['revisions']}
    with pytest.raises(RevisionError) as e: intent(s,pid,'reverse_revision',revision=merged,paths=['folder/topic.txt'],message='reverse')
    assert e.value.code=='MERGE_PARENT_REQUIRED'


def test_checkpoint_process_death_after_ref_update(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    p=intent(s,pid,'establish_checkpoint',revision=before,name='checkpoint-crash');key=uuid.uuid4().hex
    script='''
import sys, os, time
from main_computer.revision_service import RevisionService
from main_computer.revision_service.selected import SelectedRevisions
state,root,pid,digest,key=sys.argv[1:]
s=RevisionService(state,[root],write_roots=[root]);original=s.git.finish_ref_writer
def stop(*args,**kw):
    original(*args,**kw);os._exit(75)
s.git.finish_ref_writer=stop
SelectedRevisions(s).execute(pid,digest,key,True)
while True: time.sleep(.1)
'''
    done=subprocess.run([sys.executable,'-c',script,str(s.state_root),str(s.roots[0]),p['id'],p['digest'],key],cwd=Path(__file__).resolve().parents[1],timeout=90)
    assert done.returncode==75 and oid(a,'refs/tags/checkpoint-crash')==before
    r=dispatch(s,'GET',ROOT+'/operations',f'project_id={pid}&idempotency_key={key}')[1]['operation']
    assert r['state']=='prepared'
    r=dispatch(s,'POST',ROOT+'/operations/'+r['id']+'/reconcile','',{'confirm':True})[1]['operation']
    assert r['state']=='succeeded' and r['receipt']['reconciled'] and oid(a)==after and start(s,p,key)[0]==r['id']


def test_explicit_full_hash_and_empty_file(setup):
    s,a,b=setup;commit_fixture(a);(a/'empty.txt').write_bytes(b'');git(a,'add','empty.txt');git(a,'commit','-m','empty')
    pid=enroll(s,a)['id'];head=oid(a)
    data=get(s,pid,'content',oid=head,path='empty.txt')
    assert data['data']=='' and data['size']==0 and data['next_offset'] is None and data['sha256']==hashlib.sha256(b'').hexdigest()
    blob_oid=git(a,'rev-parse','HEAD:empty.txt').strip().decode()
    with pytest.raises(RevisionError) as e: get(s,pid,'revision',oid=blob_oid)
    assert e.value.code=='REVISION_NOT_FOUND'
    with pytest.raises(RevisionError) as e: get(s,pid,'revision',oid=head[:12])
    assert e.value.code=='INVALID_REVISION'


def test_history_refuses_indirect_metadata(setup):
    s,a,pid,before,after,_=history_fixture(setup)
    marker=a/'.git'/'indirect'
    try: marker.symlink_to(a/'old.txt')
    except OSError: pytest.skip('symlink creation unavailable on this Windows host')
    try:
        with pytest.raises(RevisionError) as e: get(s,pid,'history')
        assert e.value.code=='INDIRECT_METADATA'
    finally: marker.unlink()
