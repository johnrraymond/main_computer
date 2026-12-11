"""REVCTRL-04 integration: real isolated Git/editor histories, scoped cutover,
registry migration, retirement, and shared editor browser adapter contract."""
from __future__ import annotations
import json, os, base64, hashlib, time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode
import pytest
from main_computer.revision_service import RevisionError,RevisionService
from main_computer.revision_service.cutover import production_target, retired_path, handle_retired
from main_computer.viewport_routes_revision_service import dispatch, ROOT, scope_config
from main_computer.revision_group_store import sha
from main_computer.mcel_document_candidate_host import render_document_candidate,compile_document_candidate
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page,compile_onlyoffice
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from tools.revision_control_migrate import migrate
from test_revision_service_revctrl02b1 import setup,git,commit_fixture,enroll
from test_revision_service_revctrl02e import create_group,write_doc,drain,xlsx
from test_revision_service_revctrl02b2 import plan,start,wait

def call(s,method,route,body=None,**query):
    status,value=dispatch(s,method,ROOT+route,urlencode(query),body)
    assert status<400 and value["ok"],(status,value)
    return value


def test_editor_checkpoint_pins_verified_save_and_historical_bytes(setup,tmp_path,monkeypatch):
    s,a,pid,store,backend,g,src,doc,book,_=create_group(setup,tmp_path,monkeypatch,workbook=True)
    identity='new:'+'a'*32;body={'kind':'document','path':identity,'group_id':g['id'],'expected_version':g['version'],'confirm':True}
    data=write_doc(doc,'saved A');x=call(s,'GET','/editor-revisions',kind='document',path=identity);assert x['observed_current'] is False and x['group']['id']==g['id']
    with pytest.raises(RevisionError,match='not yet verified'):call(s,'POST','/editor-revisions/checkpoint',{**body,'expected_sha256':sha(data)})
    assert src.poll()['captured']==2
    x=call(s,'GET','/editor-revisions',kind='document',path=identity);assert x['observed_current'] and x['persisted_sha256']==sha(data)
    other=call(s,'GET','/editor-revisions',kind='spreadsheet',path='Book.xlsx');assert other['observed_current'] and other['member_id']!=x['member_id']
    newer=write_doc(doc,'saved B')
    with pytest.raises(RevisionError) as e:call(s,'POST','/editor-revisions/checkpoint',{**body,'expected_sha256':sha(data)})
    assert e.value.code=='SAVE_NOT_OBSERVED'
    src.poll();j=call(s,'POST','/editor-revisions/checkpoint',{**body,'expected_sha256':sha(newer)})['job'];assert len(j['snapshots'])==2
    j=drain(store,backend,g);v=call(s,'GET','/editor-revisions',kind='document',path=identity);assert v['history'][0]['revision']==j['commit_revision'] and v['history'][0]['sha256']==sha(newer)
    hist=call(s,'GET',f'/revision-groups/{g["id"]}/restore-preview',member_id=v['member_id'],revision=j['commit_revision'],offset=0);assert base64.b64decode(hist['content_base64'])==newer and not hist['overwrites_live_source']
    book.write_bytes(xlsx('unverified external edit'));v=call(s,'GET','/editor-revisions',kind='spreadsheet',path='Book.xlsx');assert not v['observed_current']
    assert doc.read_bytes()==newer


def test_editor_unenrolled_and_invalid_identity(setup):
    s,_,_=setup;v=call(s,'GET','/editor-revisions',kind='document',path='');assert v['source']=='scratchpad.json' and v['group'] is None
    for kind,path in [('document','../escape'),('spreadsheet','../Book.xlsx'),('bad','a')]:
        with pytest.raises(RevisionError):call(s,'GET','/editor-revisions',kind=kind,path=path)


def test_exact_production_scope_and_running_installation_protection(tmp_path,monkeypatch):
    install=tmp_path/'installation';install.mkdir();commit_fixture(install);other=tmp_path/'other';other.mkdir();commit_fixture(other)
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS',str(install));monkeypatch.setenv('MAIN_COMPUTER_REVISION_READ_ROOTS',str(tmp_path));monkeypatch.delenv('MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS',raising=False)
    s=scope_config(SimpleNamespace(debug_root=install));pid=enroll(s,install)['id'];other_id=enroll(s,other)['id'];assert s.writable(install) and not s.writable(other)
    (install/'both.txt').write_bytes(b'production selected\n');(other/'both.txt').write_bytes(b'not authorized\n')
    with pytest.raises(RevisionError) as e:plan(s,other_id,['both.txt'])
    assert e.value.code=='WRITE_SCOPE_DENIED'
    with pytest.raises(RevisionError) as e:call(s,'POST','/intents',{'kind':'switch_branch','project_id':pid,'expected_version':1,'name':'main','revision':git(install,'rev-parse','HEAD').decode().strip()})
    assert e.value.code=='INSTALLATION_WORKTREE_PROTECTED'
    # Keep revision state outside tracked selection; genuine local selected commit.
    op,_=start(s,plan(s,pid,['both.txt']));r=wait(s,op,timeout=90);assert r['state']=='succeeded',r
    assert git(install,'show','HEAD:both.txt')==b'production selected\n'
    monkeypatch.delenv('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS');s=scope_config(SimpleNamespace(debug_root=install));assert not s.writable(install)


def test_production_remote_pins_exact_private_repository_identity(setup,monkeypatch):
    s,a,b=setup;s.production_paths=(a,);target={'alias':'incumbent','kind':'gitea','owner':'local','repo':'project'}
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_PRODUCTION_GITEA_TARGETS',json.dumps({'incumbent':{'project':str(a),'repository_id':123}}))
    assert production_target(s,a,target,{'id':123,'private':True})
    for root,info in [(b,{'id':123,'private':True}),(a,{'id':456,'private':True}),(a,{'id':123,'private':False}),(a,None)]:
        with pytest.raises(RevisionError) as e:production_target(s,root,target,info)
        assert e.value.code=='REMOTE_WRITE_SCOPE_DENIED'


def test_legacy_import_preview_atomic_apply_and_preservation(tmp_path):
    root=tmp_path/'install';root.mkdir();a=tmp_path/'a';a.mkdir();b=tmp_path/'b';b.mkdir();legacy=root/'.main-computer/git-tools-projects.json';legacy.parent.mkdir();raw=json.dumps({'projects':[{'path':str(a),'name':'Active','locked':True}],'archived_projects':[{'path':str(b),'name':'Archive','locked':False}]});legacy.write_text(raw)
    s=RevisionService(tmp_path/'state',[tmp_path],main_root=root);r=migrate(s,root);assert r['ok'] and not r['applied'] and len(s.list()['projects'])==0
    r=migrate(s,root,True);assert r['applied'] and len(s.list()['projects'])==3;rows={p['path']:p for p in s.list()['projects']};assert rows[str(a)]['locked'] and rows[str(b)]['archived'] and rows[str(root)]['locked'];assert legacy.read_text()==raw
    r=migrate(s,root,True);assert r['applied'] and all(p['disposition']=='existing' for p in r['projects'])
    s.transition(rows[str(a)]['id'],'unlock',rows[str(a)]['version']);r=migrate(s,root,True);assert not r['ok'] and not r['applied'] and r['errors'][0]['code']=='EXISTING_RESTRICTION_CONFLICT'


@pytest.mark.parametrize('legacy_flag', [None, '', '0', '1'])
def test_retirement_denies_legacy_routes_and_keeps_native_launcher(monkeypatch, legacy_flag):
    from html.parser import HTMLParser
    class Icons(HTMLParser):
        def __init__(self):super().__init__();self.ids=[]
        def handle_starttag(self,tag,attrs):
            d=dict(attrs)
            if tag=='a' and 'data-shell-launch' in d:self.ids.append(d['data-shell-launch'])
    if legacy_flag is None:
        monkeypatch.delenv('MAIN_COMPUTER_REVISION_LEGACY_RETIRED', raising=False)
    else:
        monkeypatch.setenv('MAIN_COMPUTER_REVISION_LEGACY_RETIRED', legacy_flag)
    from main_computer.revision_service.cutover import retired
    assert retired() is True
    for path in ('/applications/git-tools', '/applications/git-tools?mcel-shell-child=1',
                 '/apps/git-tools', '/app/git-tools', '/api/applications/git',
                 '/api/applications/git/status?x=y', '/api/applications/%67it/status',
                 '/api/applications/git/console/run'):
        assert retired_path(path)
        out = []
        assert handle_retired(SimpleNamespace(path=path, _send_json=lambda payload,status:out.append((status,payload))))
        assert len(out) == 1 and out[0][0] == 410
        assert out[0][1]['code'] == 'GIT_TOOLS_RETIRED'
        assert out[0][1]['replacement'] == '/applications/revision-control'
    for path in ('/api/revision/version', '/api/revisions/status', '/applications/revision-control',
                 '/api/applications/docs/files', '/applications/web-studio'):
        assert not retired_path(path)
        assert not handle_retired(SimpleNamespace(path=path))
    page=Icons();page.feed(render_applications_shell_candidate(canonical_promoted=True));assert 'git-tools' not in page.ids and 'revision-control' in page.ids


def test_native_editor_intents_compile_and_mount():
    for compiler,renderer in [(compile_document_candidate,render_document_candidate),(compile_onlyoffice,render_onlyoffice_page)]:
        ir=compiler();intents={i['id']:i for i in ir['intents']};assert intents['intent:editor-revision-history']['risk']=='external-read';assert intents['intent:editor-revision-copy']['confirmationRequired'] is True;assert intents['intent:editor-revision-checkpoint']['confirmationRequired'] is True
        html=renderer();assert 'McelEditorRevisionPort' in html and 'Restore revision as new copy' in html


def test_editor_history_chunk_integrity_and_declined_checkpoint():
    import subprocess,shutil
    root=Path(__file__).resolve().parents[1]
    js=root/'main_computer/web/applications/scripts/mcel-editor-revision-port.js'
    script=r'''
const assert=require('node:assert/strict');global.crypto=require('node:crypto').webcrypto;require(process.argv[1]);
(async()=>{
const api=global.McelEditorRevisionPort,raw=Buffer.alloc(70000,65),hash=require('node:crypto').createHash('sha256').update(raw).digest('hex'),revision='a'.repeat(40),gid='b'.repeat(32),mid='c'.repeat(32);let posted=0,corrupt=false;
const fetcher=async(path,opts)=>{let v;if(path.includes('/checkpoint')){posted++;v={ok:true,job:{id:'job'}};}else if(path.includes('editor-revisions?')){v={ok:true,kind:'spreadsheet',path:'Book.xlsx',source:'Book.xlsx',group:{id:gid,name:'Fixture',version:1,policy:{commit:'manual'}},member_id:mid,observed_current:true,persisted_sha256:hash,history:[{revision,sha256:hash,size:raw.length,at:1000}]};}else{const o=Number(new URL('https://fixture'+path).searchParams.get('offset')),end=Math.min(raw.length,o+65536),chunk=Buffer.from(raw.subarray(o,end));if(corrupt)chunk[0]=66;v={ok:true,revision,member_id:mid,sha256:hash,size:raw.length,offset:o,next_offset:end<raw.length?end:null,content_base64:chunk.toString('base64'),overwrites_live_source:false};}return {ok:true,json:async()=>v};};
const h=await api.historical(fetcher,'spreadsheet','Book.xlsx',revision);assert.equal(h.sha256,hash);assert.deepEqual(Buffer.from(h.bytes),raw);
corrupt=true;await assert.rejects(api.historical(fetcher,'spreadsheet','Book.xlsx',revision),/digest mismatch/);
await assert.rejects(api.checkpoint(fetcher,'spreadsheet','Book.xlsx',()=>false),/declined/);assert.equal(posted,0);
await assert.rejects(api.checkpoint(fetcher,'spreadsheet','Book.xlsx',()=>true,'0'.repeat(64)),/token changed/);assert.equal(posted,0);
assert.match(await api.checkpoint(fetcher,'spreadsheet','Book.xlsx',()=>true),/queued/);assert.equal(posted,1);
})().catch(e=>{console.error(e);process.exitCode=1});
'''
    r=subprocess.run([shutil.which('node') or 'node','-e',script,str(js)],capture_output=True,text=True,timeout=30)
    assert r.returncode==0,{'exit_status':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
