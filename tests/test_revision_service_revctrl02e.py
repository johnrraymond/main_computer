"""Installed REVCTRL-02B–D integration acceptance (real Git, real operation
journal and disposable remotes). Run only after guarded 02E mount.
"""
from __future__ import annotations
import base64
import json
import os
from pathlib import Path
import time
from urllib.parse import urlencode
import pytest
from main_computer.revision_service import RevisionError
from main_computer.viewport_routes_revision_service import dispatch, ROOT
from main_computer.revision_service.group_adapter import RevisionGroupBackend
from main_computer.revision_group_store import GroupStore,sha
from main_computer.revision_group_runner import GroupRunner
from main_computer.revision_group_sources import SavedSources
from main_computer.onlyoffice_durable_journal import DurableSaveJournal
from test_revision_service_revctrl02b1 import setup,git,enroll
from test_revision_groups_core_revctrl02e import xlsx


def call(s,method,path,body=None,**query):
    status,value=dispatch(s,method,ROOT+path,urlencode(query),body)
    assert status<400 and value['ok'],(status,value)
    return value

def create_group(setup,tmp_path,monkeypatch,*,workbook=False,remote=False):
    s,a,b=setup
    git(a,'init','--template=','--initial-branch=main')
    git(a,'config','user.name','Revision group fixture');git(a,'config','user.email','fixture@example.invalid');git(a,'config','core.autocrlf','false')
    pid=enroll(s,a)['id'];store=GroupStore(s.state_root);backend=RevisionGroupBackend(s)
    docroot=tmp_path/'editor-drafts';docroot.mkdir();(docroot/'created').mkdir();source='created/'+'a'*32+'.json';doc=docroot/source
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_GROUP_DOCUMENT_ROOT',str(docroot.resolve()));monkeypatch.delenv('MAIN_COMPUTER_REVISION_GROUP_WORKBOOK_ROOT',raising=False)
    members=[{'kind':'document','source':source,'path':'draft.json'}];roots={'document':docroot.resolve()};journal=None;book=None
    if workbook:
        bookroot=tmp_path/'editor-workbooks';bookroot.mkdir();book=bookroot/'Book.xlsx';book.write_bytes(xlsx('initial'))
        monkeypatch.setenv('MAIN_COMPUTER_REVISION_GROUP_WORKBOOK_ROOT',str(bookroot.resolve()));roots['spreadsheet']=bookroot.resolve();journal=DurableSaveJournal(bookroot,b'f'*32);journal.register(book,mode='dev',key='fixture-key');members.append({'kind':'spreadsheet','source':'Book.xlsx','path':'Book.xlsx'})
    dest=None
    if remote:
        dest=b/'group-remote.git';dest.mkdir();git(dest,'init','--bare','--initial-branch=main','--template=')
        monkeypatch.setenv('MAIN_COMPUTER_REVISION_REMOTE_TEST_ROOT',str(b));monkeypatch.setenv('MAIN_COMPUTER_REVISION_REMOTE_TARGETS',json.dumps({'fixture':{'kind':'test-bare','path':str(dest)}}));monkeypatch.setenv('MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS','fixture')
        call(s,'POST','/repositories/'+pid+'/remote-binding',{'target':'fixture','expected_version':1,'expected_binding_version':0})
    g=call(s,'POST','/revision-groups',{'project_id':pid,'expected_version':1,'name':'Editor group','members':members})['group']
    return s,a,pid,store,backend,g,SavedSources(store,roots,journal,'dev'),doc,book,dest

def write_doc(path,text):
    data=json.dumps({'format':1,'path':'new:'+'a'*32,'html':text,'layout':{},'metadata':{'name':'Fixture'},'updated_at':str(time.time_ns())},sort_keys=True).encode();path.write_bytes(data);return data

def group_policy(s,g,*,pub=None,mode='on_save'):
    return call(s,'POST','/revision-groups/'+g['id']+'/policy',{'expected_version':g['version'],'policy':{'commit':mode,'quiet_seconds':0,'max_delay_seconds':0,'publication':pub}})['group']

def drain(store,backend,g,*,terminal='succeeded',timeout=240):
    deadline=time.monotonic()+timeout;summary=None
    while time.monotonic()<deadline:
        summary=GroupRunner(store,backend).tick();rows=store.jobs(g['id'])
        if rows and rows[0]['state'] in ('succeeded','blocked'):
            assert rows[0]['state']==terminal,{'expected':terminal,'observed':rows[0],'tick':summary};return rows[0]
        time.sleep(.10)
    pytest.fail(str({'error':'GROUP_ACCEPTANCE_TIMEOUT','expected':terminal,'jobs':store.jobs(g['id']),'tick':summary}))


def test_manual_group_exact_mixed_document_workbook_history(setup,tmp_path,monkeypatch):
    s,a,pid,store,b,g,src,doc,book,_=create_group(setup,tmp_path,monkeypatch,workbook=True)
    cap=call(s,'GET','/group-capabilities');assert cap['tranche']=='REVCTRL-02E'
    text=write_doc(doc,'<p>Manual preserved</p>');workbook=book.read_bytes();assert src.poll()['captured']==2
    GroupRunner(store,b).tick();assert not store.jobs(g['id'])
    response=call(s,'POST','/revision-groups/'+g['id']+'/checkpoint',{'expected_version':g['version'],'confirm':True});assert response['disposition']=='queued'
    j=drain(store,b,g);head=git(a,'rev-parse','HEAD').strip().decode();assert j['commit_revision']==head and j['commit_operation_id']
    assert git(a,'show','HEAD:draft.json')==text and git(a,'show','HEAD:Book.xlsx')==workbook
    assert doc.read_bytes()==text and book.read_bytes()==workbook
    m=g['members'][0];h=call(s,'GET','/revision-groups/'+g['id']+'/history',member_id=m['id'])['history'];assert h[0]['sha256']==sha(text) and h[0]['revision']==head
    v=call(s,'GET','/revision-groups/'+g['id']+'/restore-preview',member_id=m['id'],revision=head,offset=0);assert base64.b64decode(v['content_base64'])==text and v['overwrites_live_source'] is False


def test_automatic_commit_preserves_claimed_bytes_across_new_save(setup,tmp_path,monkeypatch):
    s,a,pid,store,b,g,src,doc,_,_=create_group(setup,tmp_path,monkeypatch);g=group_policy(s,g)
    first=write_doc(doc,'first');assert src.poll()['captured']==1;GroupRunner(store,b).tick();j=store.jobs(g['id'])[0];assert j['plan'] is not None,j
    second=write_doc(doc,'second');assert src.poll()['captured']==1;first_job=drain(store,b,g);assert git(a,'show',first_job['commit_revision']+':draft.json')==first and doc.read_bytes()==second
    # Reopen durable state and run next scheduled batch; never replay first.
    store=GroupStore(s.state_root);GroupRunner(store,b).tick();second_job=drain(store,b,g)
    assert second_job['id']!=first_job['id'] and git(a,'show','HEAD:draft.json')==second and git(a,'rev-list','--count','HEAD').strip()==b'2'


def test_group_publication_reuses_exact_remote_authority(setup,tmp_path,monkeypatch):
    s,a,pid,store,b,g,src,doc,_,remote=create_group(setup,tmp_path,monkeypatch,remote=True)
    g=group_policy(s,g,pub={'target':'fixture','binding_version':1,'policy_version':0,'branch':'main'});content=write_doc(doc,'published group content');src.poll();j=drain(store,b,g)
    assert j['publication_operation_id'] and j['commit_operation_id'] and j['publication_operation_id']!=j['commit_operation_id']
    assert git(remote,'rev-parse','refs/heads/main').strip().decode()==j['commit_revision'] and git(remote,'show','refs/heads/main:draft.json')==content


def test_compressed_workbook_security_blocks_push_preserves_local_commit(setup,tmp_path,monkeypatch):
    s,a,pid,store,b,g,src,doc,book,remote=create_group(setup,tmp_path,monkeypatch,workbook=True,remote=True)
    call(s,'POST','/repositories/'+pid+'/publication-policy',{'expected_version':1,'expected_policy_version':0,'blocked_names':[],'deny_patterns':{'fixture':'fixture-compressed-marker'}})
    g=group_policy(s,g,pub={'target':'fixture','binding_version':1,'policy_version':1,'branch':'main'})
    raw=xlsx('fixture-compressed-marker');assert b'fixture-compressed-marker' not in raw
    token=src.journal.issue(book,mode='dev',key='fixture-key');src.journal.commit(book,mode='dev',key='fixture-key',userdata=token,data=raw)
    write_doc(doc,'safe');src.poll();j=drain(store,b,g,terminal='blocked')
    assert j['error']['code']=='SECURITY_SCAN_BLOCKED' and j['commit_revision'] and git(a,'show','HEAD:Book.xlsx')==raw and not git(remote,'for-each-ref')
    value=call(s,'POST','/revision-groups/'+g['id']+'/jobs/'+j['id']+'/finish-local-only',{'expected_version':g['version'],'confirm':True})['job'];assert value['publication_disposition']=='explicitly_skipped'


def test_foreign_repository_changes_refused_and_source_preserved(setup,tmp_path,monkeypatch):
    s,a,pid,store,b,g,src,doc,_,_=create_group(setup,tmp_path,monkeypatch);g=group_policy(s,g);data=write_doc(doc,'source stays intact');src.poll();(a/'foreign.txt').write_bytes(b'foreign')
    j=drain(store,b,g,terminal='blocked');assert j['error']['code']=='GROUP_FOREIGN_WORKTREE' and (a/'foreign.txt').read_bytes()==b'foreign' and doc.read_bytes()==data


def test_development_repository_cannot_be_enrolled_as_group(setup,tmp_path,monkeypatch):
    s,a,b=setup;git(a,'init','--template=','--initial-branch=main');git(a,'config','user.name','Fixture');git(a,'config','user.email','fixture@example.invalid');(a/'existing.txt').write_bytes(b'existing');git(a,'add','existing.txt');git(a,'commit','-m','development');pid=enroll(s,a)['id']
    source=tmp_path/'documents';source.mkdir();monkeypatch.setenv('MAIN_COMPUTER_REVISION_GROUP_DOCUMENT_ROOT',str(source.resolve()))
    with pytest.raises(RevisionError) as e:dispatch(s,'POST',ROOT+'/revision-groups','',{'project_id':pid,'expected_version':1,'name':'Refuse development','members':[{'kind':'document','source':'scratchpad.json','path':'draft.json'}]})
    assert e.value.code=='GROUP_REPOSITORY_NOT_EMPTY'
