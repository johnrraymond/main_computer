"""Cutover safety and local-only routing contracts (no live provider writes)."""
import json
import threading
import time
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace
import pytest
from main_computer import gofer_service as g, mcel_email_public_accounts as public, mcel_email_read_jobs as jobs
from main_computer import mcel_email_gofer_atomic as migration
from tools import mcel_email_gofer_migrate as tool


def test_pinned_image_identity():
    assert g.configured_image({})==g.IMAGE
    assert g.configured_image({'image':'sha256:'+'a'*64})=='sha256:'+'a'*64
    with pytest.raises(g.GoferError): g.configured_image({'image':'latest'})


def test_cutover_gate_and_pending(tmp_path,monkeypatch):
    monkeypatch.setattr(g,'state_directory',lambda:tmp_path/'AuthBootstrap')
    d=tmp_path/'Gofer'/g.installation(tmp_path); d.mkdir(parents=True)
    assert not g.local_store_mode(tmp_path)
    (d/'atomic-migration-pending.json').write_text('{}')
    with pytest.raises(g.GoferError,match='PENDING'): g.local_store_mode(tmp_path)
    marker=d/'atomic-cutover.json'; marker.write_text('{}')
    with pytest.raises(g.GoferError,match='INVALID'): g.local_store_mode(tmp_path)
    marker.write_text(json.dumps({'schema':1,'installation':g.installation(tmp_path),'verified':True}))
    assert g.local_store_mode(tmp_path)


def test_only_local_gofer_jobs_after_cutover(tmp_path,monkeypatch):
    monkeypatch.setattr(g,'local_store_mode',lambda r:True)
    def forbidden(*a,**k): pytest.fail('direct Atomic call after cutover')
    monkeypatch.setattr(public,'atomic_operation',forbidden)
    monkeypatch.setattr(public,'atomic_inventory',forbidden)
    calls=[]
    def local(root, request, **kw):
        calls.append((request,kw))
        assert kw['local_only'] is True
        if request['action']=='status': return {'ok':True,'senders':{'g':{'email':'a@example.test'}}}
        return {'ok':True,'messages':[{'id':'1','account':'g'}],'total':1,'available':1,'offset':0,'page_size':20,'truncated':False}
    monkeypatch.setattr(g,'operation',local)
    for request in ({'action':'status'}, {'action':'list','account':'','folder':'inbox','query':'','offset':0}, {'action':'list','account':'g','folder':'sent','query':'','offset':0}, {'action':'detail','id':'1'}):
        snap=jobs.operation(tmp_path,{'action':'read-start','request':request},owner='test')
        deadline=time.monotonic()+3
        while not snap['done'] and time.monotonic()<deadline:
            time.sleep(.01); snap=jobs.operation(tmp_path,{'action':'read-poll','job':snap['job']},owner='test')
        assert snap['done'] and not snap['errors']
        if request['action']=='status': assert snap['result']['observed_sources']==['atomic','gofer']
    assert len(calls)==4
    with pytest.raises(g.GoferError,match='MIGRATED_REFRESH'):
        jobs.operation(tmp_path,{'action':'read-start','request':{'action':'list','account':'atomic:testagent','folder':'inbox','query':'','offset':0}},owner='test')
    with pytest.raises(g.GoferError,match='MIGRATED_REFRESH'):
        public.operation(tmp_path,{'action':'send','account_id':'atomic:testagent'})
    assert public.operation(tmp_path,{'action':'send','account_id':'g'})['ok']


def test_message_local_only_never_requests_download():
    c=g.Client({'installation':'a'*20,'port':18090}); paths=[]
    def call(path):
        paths.append(path); return 200,{'Content-Type':'message/rfc822','X-MC-Gofer-Local-Source':'2'},b'Message-ID: <a@test>\r\n\r\nHello'
    c.call=call
    assert c.message('1',local_only=True)['Message-ID']=='<a@test>'
    c.message('1')
    assert paths==['/api/messages/1/source?download=0','/api/messages/1/source?download=1']


def test_local_sample_checks_message_identity_and_local_only():
    class C:
        def ids(self,*args): return ([{'id':'1','account':'a'}],1,False)
        def message(self,mid,*,local_only):
            assert local_only is True
            m=EmailMessage();m['Message-ID']='<one@test>';return m
    assert migration.local_sample(C(),'a','inbox',['one@test'])
    assert migration.local_sample(C(),'a','inbox',[migration.digest('one@test')],hashed=True)
    assert not migration.local_sample(C(),'a','inbox',['wrong@test'])
    with pytest.raises(g.GoferError,match='MISMATCH'): migration.local_sample(C(),'b','inbox',['one@test'])


def test_source_patch_requires_exact_upstream_contract(tmp_path):
    source=tmp_path/'upstream'; path=source/'internal/mail/jmap'; path.mkdir(parents=True)
    p=path/'session.go'; p.write_text('package jmap\nfunc BasicAuth(username, password string) Auth {\n return nil\n}\nfunc BearerAuth(token string) Auth {\n return nil\n}\n')
    d=source/'Dockerfile'; d.write_text('FROM alpine\nUSER gofer\nCMD ["gofer"]\n')
    root=Path(__file__).resolve().parents[1]
    tool.patch_source(source,root,'1.2.3')
    assert 'mcAtomicAuth(password)' in p.read_text() and 'mcAtomicAuth(token)' in p.read_text()
    assert (path/'mc_atomic_auth.go').exists()
    assert '@atomicmail/agent-skill@1.2.3' in d.read_text()
    with pytest.raises(g.GoferError,match='SDK_VERSION_INVALID'): tool.patch_source(source,root,'latest')
    p.write_text('changed');
    with pytest.raises(g.GoferError,match='AUTH_CONTRACT_CHANGED'): tool.patch_source(source,root,'1.2.3')


def test_enrollment_journal_hook_only_before_actual_write():
    class C:
        writes=0; tested=False
        def sending_accounts(self): return {'new':{'email':'a@test'}} if self.writes else {}
        def page(self,path): pass
        def call(self,path,*a,**kw):
            if path.endswith('/test'): self.tested=True; return 200,{'X-Gofer-Connection-Test':'ok'},b''
            assert self.tested and events==['journal']; self.writes+=1
            return 200,{'X-Gofer-Account-ID':'new'},b''
    c=C(); events=[]
    assert g.enroll_fields(c,{'email_address':'a@test'},before_write=lambda:events.append('journal'))['account']=='new'
    assert c.writes==1
    c=C(); c.call=lambda *a,**k:(400,{},b''); events.clear()
    with pytest.raises(g.GoferError,match='CONNECTION_REFUSED'): g.enroll_fields(c,{'email_address':'a@test'},before_write=lambda:events.append('journal'))
    assert events==[]
