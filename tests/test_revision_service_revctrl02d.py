"""Run against the installed, mounted REVCTRL-02C baseline. Real bare Git remotes.
This suite requires the previously accepted local executor, not a test double.
"""
import json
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
from test_revision_service_revctrl02b2 import start, wait


def fixture(setup,monkeypatch):
    s,a,b=setup;commit_fixture(a);pid=enroll(s,a)['id'];remote=b/'bare.git';remote.mkdir();git(remote,'init','--bare','--initial-branch=main','--template=')
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_REMOTE_TEST_ROOT',str(b));monkeypatch.setenv('MAIN_COMPUTER_REVISION_REMOTE_TARGETS',json.dumps({'fixture':{'kind':'test-bare','path':str(remote)}}));monkeypatch.setenv('MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS','fixture')
    path=ROOT+'/repositories/'+pid+'/remote-binding'
    assert dispatch(s,'POST',path,'',{'target':'fixture','expected_version':1,'expected_binding_version':0})[1]['binding']['version']==1
    return s,a,remote,pid

def oid(a,ref='HEAD'):return git(a,'rev-parse',ref).strip().decode()
def get(s,pid,kind,**q):return dispatch(s,'GET',ROOT+'/repositories/'+pid+'/'+kind,urlencode(q))[1]
def intent(s,pid,kind,**params):return dispatch(s,'POST',ROOT+'/intents','',{'kind':kind,'project_id':pid,'expected_version':1,**params})[1]['plan']
def execute(s,p):
    op,key=start(s,p);result=wait(s,op,timeout=150);return result,key

def test_remote_discovery_and_binding_version_cas(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch)
    assert dispatch(s,'GET',ROOT+'/remote-capabilities','')[1]['tranche']=='REVCTRL-02D'
    assert get(s,pid,'remote-binding')['binding']=={'target':'fixture','version':1}
    with pytest.raises(RevisionError) as e:dispatch(s,'POST',ROOT+'/repositories/'+pid+'/remote-binding','',{'target':'fixture','expected_version':1,'expected_binding_version':0})
    assert e.value.code=='STALE_VERSION'
    assert get(s,pid,'remote-status',branch='main')['state']=='remote_absent'


def test_publish_exact_outgoing_and_idempotent_receipt(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch);first=oid(a);(a/'old.txt').write_bytes(b'new');git(a,'add','old.txt');git(a,'commit','-m','new');head=oid(a)
    (a/'both.txt').write_bytes(b'unrelated staged');git(a,'add','both.txt');idx=(a/'.git/index').read_bytes();refs=git(a,'show-ref')
    p=intent(s,pid,'publish_revision',branch='main',revision=head);assert set(p['evidence']['outgoing_commits'])=={first,head}
    op,key=execute(s,p);assert op['state']=='succeeded',op;assert op['receipt']['verified'] and op['remote_exit_status']=='0' and oid(r,'refs/heads/main')==head
    assert git(a,'show-ref')==refs and (a/'.git/index').read_bytes()==idx and (a/'both.txt').read_bytes()==b'unrelated staged'
    assert start(s,p,key)[0]==op['id'];assert get(s,pid,'remote-status',branch='main')['state']=='equal'


def test_fetch_then_explicit_local_integration(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch);head=oid(a);p=intent(s,pid,'publish_revision',branch='main',revision=head);assert execute(s,p)[0]['state']=='succeeded'
    git(a,'checkout','-b','incoming');(a/'old.txt').write_bytes(b'remote update');git(a,'add','old.txt');git(a,'commit','-m','incoming');incoming=oid(a);git(a,'push',str(r),'HEAD:main');git(a,'checkout','main')
    idx=(a/'.git/index').read_bytes();p=intent(s,pid,'fetch_remote_revision',branch='main');op,key=execute(s,p);assert op['state']=='succeeded',op
    assert oid(a,'refs/revision-service/remotes/fixture/main')==incoming and oid(a)==head and (a/'.git/index').read_bytes()==idx
    assert (a/'old.txt').read_bytes()==b'original\n' and get(s,pid,'remote-status',branch='main')['state']=='behind'
    op,_=execute(s,intent(s,pid,'integrate_revision',revision=incoming,message='Integrate fetched revision'));assert op['state']=='succeeded',op;assert git(a,'show','HEAD:old.txt')==b'remote update'


def test_policy_refuses_outgoing_historical_secret(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch);head=oid(a);assert execute(s,intent(s,pid,'publish_revision',branch='main',revision=head))[0]['state']=='succeeded'
    (a/'old.txt').write_bytes(b'-----BEGIN PRIVATE KEY-----\nfixture');git(a,'add','old.txt');git(a,'commit','-m','fixture secret');(a/'old.txt').write_bytes(b'clean');git(a,'add','old.txt');git(a,'commit','-m','remove fixture')
    p=intent(s,pid,'publish_revision',branch='main',revision=oid(a));assert p['evidence']['security']['status']=='blocked'
    op,_=execute(s,p);assert op['state']=='failed' and op['code']=='SECURITY_SCAN_BLOCKED',op;assert oid(r,'refs/heads/main')==head


def test_policy_change_invalidates_existing_plan(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch);p=intent(s,pid,'publish_revision',branch='main',revision=oid(a));path=ROOT+'/repositories/'+pid+'/publication-policy'
    result=dispatch(s,'POST',path,'',{'expected_version':1,'expected_policy_version':0,'blocked_names':['unused.txt'],'deny_patterns':{'fixture':'not-a-real-secret'}})[1]['policy'];assert result['version']==1 and 'not-a-real-secret' not in json.dumps(result)
    op,_=execute(s,p);assert op['state']=='failed' and op['code']=='STALE_PLAN',op;assert not git(r,'for-each-ref')


def test_remote_mutation_requires_explicit_disposable_target(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch);monkeypatch.delenv('MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS')
    with pytest.raises(RevisionError) as e:intent(s,pid,'publish_revision',branch='main',revision=oid(a))
    assert e.value.code=='REMOTE_WRITE_SCOPE_DENIED'


def test_checkpoint_publication(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch);head=oid(a);git(a,'tag','milestone',head)
    op,_=execute(s,intent(s,pid,'publish_checkpoint',tag='milestone',revision=head));assert op['state']=='succeeded',op;assert oid(r,'refs/tags/milestone')==head
    assert git(r,'for-each-ref','refs/heads')==b''


def test_real_process_death_after_remote_push(setup,monkeypatch):
    s,a,r,pid=fixture(setup,monkeypatch);head=oid(a);p=intent(s,pid,'publish_revision',branch='main',revision=head);key=uuid.uuid4().hex
    script='''import os,sys,time
from main_computer.revision_service import RevisionService
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_service.remote_ops import RemoteOperations
state,root,plan,digest,key=sys.argv[1:]
s=RevisionService(state,[root],write_roots=[root]);original=RemoteOperations.gated
def stop(self,*args,**kw):
    original(self,*args,**kw);os._exit(76)
RemoteOperations.gated=stop
SelectedRevisions(s).execute(plan,digest,key,True)
while True:time.sleep(.1)
'''
    done=subprocess.run([sys.executable,'-c',script,str(s.state_root),str(s.roots[0]),p['id'],p['digest'],key],cwd=Path(__file__).resolve().parents[1],timeout=180)
    assert done.returncode==76 and oid(r,'refs/heads/main')==head
    op=dispatch(s,'GET',ROOT+'/operations',f'project_id={pid}&idempotency_key={key}')[1]['operation'];assert op['state']=='prepared'
    result=dispatch(s,'POST',ROOT+'/operations/'+op['id']+'/reconcile','',{'confirm':True})[1]['operation'];assert result['state']=='succeeded' and result['receipt']['reconciled'];assert start(s,p,key)[0]==op['id']
