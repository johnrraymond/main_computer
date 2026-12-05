"""Standalone scheduler/ledger, existing real save journal and compressed OOXML tests.
The fake adapter is a deliberate operation-journal witness, not executor certification.
"""
import hashlib
import io
import json
from pathlib import Path
import time
import uuid
import zipfile
import pytest
from main_computer.revision_group_store import GroupStore,GroupError,MANUAL,sha
from main_computer.revision_group_runner import GroupRunner,scheduler_lock
from main_computer.revision_group_sources import SavedSources
from main_computer.revision_office_security import inspect_office,OfficeScanError
from main_computer.onlyoffice_durable_journal import DurableSaveJournal
from tools.revision_groups_mount import route,lifecycle,security

class Clock:
    value=1000
    def __call__(self):return self.value
    def advance(self,n):self.value+=n

class Backend:
    def __init__(self,clock):self.clock=clock;self.head=None;self.plans={};self.ops={};self.data={};self.submit_count=0;self.fail_after_submit=False;self.fail_plan=0;self.remote=None
    def validate_group(self,g):return True
    def validate_policy(self,g,p):return True
    def base(self,g):return self.head
    def make(self,phase,data):
        p={'id':uuid.uuid4().hex,'digest':sha(uuid.uuid4().bytes),'expires_at':self.clock()+900,'phase':phase};self.plans[p['id']]=data;return p
    def commit_plan(self,g,j,data):
        if self.fail_plan:self.fail_plan-=1;raise GroupError('REPOSITORY_BUSY','fixture busy',409)
        if all(self.data.get(k)==v for k,v in data.items()):return None
        return self.make('commit',data)
    def publication_plan(self,g,j,prior):
        assert j['commit_revision'] in prior
        return self.make('publish',j['commit_revision'])
    def lookup(self,pid,key):return self.ops.get(key)
    def submit(self,p,key):
        if key in self.ops:return self.ops[key]
        self.submit_count+=1;v=self.plans[p['id']]
        if p['phase']=='commit':self.data.update(v);self.head=sha((self.head or '').encode()+p['id'].encode())[:40]
        else:self.remote=v
        op={'id':uuid.uuid4().hex,'plan_id':p['id'],'state':'succeeded','receipt':{'verified':True}};self.ops[key]=op
        if self.fail_after_submit:self.fail_after_submit=False;raise GroupError('RESPONSE_LOST','fixture response lost',503)
        return op
    def verify_commit(self,g,j,op,data):assert all(self.data[k]==v for k,v in data.items());return self.head
    def verify_publication(self,g,j,op):assert self.remote==j['commit_revision']

@pytest.fixture
def env(tmp_path):
    clock=Clock();s=GroupStore(tmp_path/'state',clock);b=Backend(clock);root=tmp_path/'source';root.mkdir();repo=tmp_path/'repo';repo.mkdir()
    source='created/'+'a'*32+'.json';m={'kind':'document','source':source,'path':'notes.json'}
    def validate(pid,version,ms):
        for m in ms:m['source_root']=str(root)
        return repo
    g=s.create('1'*32,1,'Documents',[m],validate=validate)
    return clock,s,b,g,root,validate

def policy(s,g,mode='on_save',quiet=0,delay=0,pub=None):return s.update_policy(g['id'],g['version'],{'commit':mode,'quiet_seconds':quiet,'max_delay_seconds':delay,'publication':pub},validate=lambda *a:None)
def capture(s,g,data,token=None):return s.capture('document',g['members'][0]['source'],token,data)
def tick(s,b,n=1):
    for _ in range(n):GroupRunner(s,b).tick()
def job(s,g):return s.jobs(g['id'])[0]

def test_manual_default_and_persistence(env):
    c,s,b,g,root,_=env;capture(s,g,b'one');tick(s,b,5);assert not s.jobs(g['id']) and b.submit_count==0
    s=GroupStore(s.root,c);j=s.enqueue(g['id'],manual=True,version=1);tick(s,b,3)
    assert job(s,g)['state']=='succeeded' and job(s,g)['id']==j['id'] and b.submit_count==1
    assert s.details(g['id'])['pending_saves']==0


def test_debounce_coalesces_and_max_delay_persists(env):
    c,s,b,g,_,_=env;g=policy(s,g,'debounced',quiet=10,delay=20);capture(s,g,b'first');c.advance(9);capture(s,g,b'second');tick(s,b);assert not s.jobs(g['id'])
    c.advance(9);capture(s,g,b'third');tick(s,b);assert not s.jobs(g['id'])
    c.advance(2);tick(s,b,3);assert job(s,g)['state']=='succeeded' and list(b.data.values())==[b'third']


def test_interval_and_later_save_preserves_next_job(env):
    c,s,b,g,_,_=env;g=policy(s,g,'interval',delay=5);capture(s,g,b'a');c.advance(4);tick(s,b);assert not s.jobs(g['id']);c.advance(1);tick(s,b)
    capture(s,g,b'b');tick(s,b,2);assert list(b.data.values())==[b'a'];c.advance(5);tick(s,b,3);assert list(b.data.values())==[b'b'] and b.submit_count==2


def test_duplicate_and_reverted_bytes(env):
    c,s,b,g,_,_=env;g=policy(s,g);token='f'*64;r=capture(s,g,b'a',token);assert capture(s,g,b'a',token)['duplicate'];tick(s,b,3)
    with pytest.raises(GroupError) as e:capture(s,g,b'different',token)
    assert e.value.code=='SAVE_RECEIPT_CONFLICT';capture(s,g,b'b');tick(s,b,3);capture(s,g,b'a');tick(s,b,3);assert b.submit_count==3 and list(b.data.values())==[b'a']


def test_lost_submission_response_reconciles_without_duplicate(env):
    c,s,b,g,_,_=env;g=policy(s,g);capture(s,g,b'a');tick(s,b);b.fail_after_submit=True;tick(s,b);assert job(s,g)['state']=='blocked' and b.submit_count==1
    s=GroupStore(s.root,c);tick(s,b,4);assert job(s,g)['state']=='succeeded' and b.submit_count==1


def test_pause_prevents_submission_but_resolves_existing(env):
    c,s,b,g,_,_=env;g=policy(s,g);capture(s,g,b'a');tick(s,b);g=s.pause(g['id'],g['version'],True);tick(s,b,3);assert b.submit_count==0
    g=s.pause(g['id'],g['version'],False);tick(s,b);assert b.submit_count==1;g=s.pause(g['id'],g['version'],True);tick(s,b);assert job(s,g)['state']=='succeeded';capture(s,g,b'b');tick(s,b,3);assert b.submit_count==1


def test_publication_is_separate_pinned_phase_and_pause(env):
    c,s,b,g,_,_=env;g=policy(s,g,pub={'target':'fixture','binding_version':1,'policy_version':0,'branch':'main'});capture(s,g,b'a');tick(s,b,3);assert job(s,g)['phase']=='publish' and b.remote is None
    g=s.pause(g['id'],g['version'],True);tick(s,b,3);assert b.submit_count==1;g=s.pause(g['id'],g['version'],False);tick(s,b,3);assert job(s,g)['state']=='succeeded' and b.submit_count==2 and b.remote==job(s,g)['commit_revision']


def test_busy_retry_is_bounded_and_persistent(env):
    c,s,b,g,_,_=env;g=policy(s,g);capture(s,g,b'a');b.fail_plan=1;tick(s,b);assert job(s,g)['retry_count']==1 and job(s,g)['plan'] is None
    tick(s,b,3);assert b.submit_count==0;c.advance(3);s=GroupStore(s.root,c);tick(s,b,3);assert job(s,g)['state']=='succeeded'


def test_external_head_blocks_even_before_new_plan(env):
    c,s,b,g,_,_=env;g=policy(s,g);capture(s,g,b'a');b.head='a'*40;tick(s,b);assert job(s,g)['error']['code']=='GROUP_HEAD_CHANGED' and b.submit_count==0


def test_manual_completion_of_blocked_publication(env):
    c,s,b,g,_,_=env;g=policy(s,g,pub={'target':'fixture','binding_version':1,'policy_version':0,'branch':'main'});capture(s,g,b'a');tick(s,b,3);j=job(s,g);assert j['phase']=='publish'
    j=GroupRunner(s,b).finish_local_only(g['id'],j['id'],g['version']);assert j['state']=='succeeded' and j['publication_disposition']=='explicitly_skipped' and b.submit_count==1


def test_exclusive_membership_versioning_and_archive(env):
    c,s,b,g,_,validate=env
    with pytest.raises(GroupError) as e:s.create('2'*32,1,'Duplicate',[{'kind':'document','source':g['members'][0]['source'],'path':'other.json'}],validate=validate)
    assert e.value.code=='GROUP_SOURCE_IN_USE'
    with pytest.raises(GroupError):s.pause(g['id'],99,True)
    g=s.rename(g['id'],g['version'],'Renamed');g=s.archive(g['id'],g['version']);assert g['archived'] and capture(s,g,b'no') is None


def test_cross_runner_lock(env):
    c,s,b,g,_,_=env;g=policy(s,g);capture(s,g,b'a')
    with scheduler_lock(s.root) as locked:
        assert locked and GroupRunner(s,b).tick()['busy']
    tick(s,b,3);assert b.submit_count==1


def xlsx(text):
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types/>');z.writestr('xl/workbook.xml','<workbook/>');z.writestr('xl/sharedStrings.xml','<sst><si><t>'+text+'</t></si></sst>')
    return f.getvalue()


def test_persisted_document_observation_and_identity(env):
    c,s,b,g,root,_=env;p=root/g['members'][0]['source'];p.parent.mkdir();p.write_text(json.dumps({'format':1,'path':'new:'+'a'*32,'html':'<p>saved</p>','layout':{},'updated_at':'now'}))
    src=SavedSources(s,{'document':root});assert src.poll()['captured']==1 and src.poll()['duplicates']==1
    p.write_text(json.dumps({'format':1,'path':'new:'+'b'*32,'html':'wrong','layout':{},'updated_at':'now'}));assert src.poll()['errors'][0]['code']=='GROUP_DOCUMENT_IDENTITY_MISMATCH'


def test_actual_ordered_workbook_save_journal_and_mismatch(tmp_path):
    c=Clock();s=GroupStore(tmp_path/'state',c);root=tmp_path/'workbooks';root.mkdir();p=root/'Book.xlsx';p.write_bytes(xlsx('initial'));journal=DurableSaveJournal(root,b'x'*32,clock=c)
    def validate(pid,version,ms):ms[0]['source_root']=str(root);return tmp_path/'repo'
    g=s.create('3'*32,1,'Workbook',[{'kind':'spreadsheet','source':'Book.xlsx','path':'Book.xlsx'}],validate=validate);src=SavedSources(s,{'spreadsheet':root},journal,'dev')
    assert src.poll()['captured']==0;journal.register(p,mode='dev',key='key');assert src.poll()['captured']==1
    token=journal.issue(p,mode='dev',key='key');new=xlsx('new saved bytes');journal.commit(p,mode='dev',key='key',userdata=token,data=new)
    assert src.poll()['captured']==1 and src.poll()['duplicates']==1
    p.write_bytes(xlsx('unverified external write'));assert src.poll()['errors'][0]['code']=='GROUP_SAVE_FENCE_CONFLICT'
    j=s.enqueue(g['id'],manual=True,version=1);assert list(s.snapshots(j).values())==[new]


def test_compressed_office_secret_and_redacted_entry():
    raw=xlsx('fixture-secret-marker');assert b'fixture-secret-marker' not in raw
    n,f=inspect_office('Book.xlsx',raw,{'fixture':b'fixture-secret-marker'},set());assert n>0 and f[0]['rule']=='fixture' and 'fixture-secret-marker' not in json.dumps(f)


def test_office_external_relationship_and_opaque_archives_refused():
    with pytest.raises(OfficeScanError):inspect_office('archive.zip',xlsx('clean'),{},set())
    f=io.BytesIO()
    with zipfile.ZipFile(f,'w') as z:
        z.writestr('[Content_Types].xml','<Types/>');z.writestr('xl/workbook.xml','<workbook/>');z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship TargetMode="External"/></Relationships>')
    with pytest.raises(OfficeScanError):inspect_office('Book.xlsx',f.getvalue(),{},set())
    with pytest.raises(OfficeScanError):inspect_office('Book.xlsx',b'not-a-package',{},set())


def test_guarded_mount_syntax_and_idempotence():
    import ast
    r="""def dispatch_remote(service,method,parts,query,body):
    with translated():
        return {'tranche':'REVCTRL-02D'}
""";assert route(route(r))==route(r);ast.parse(route(r))
    l="""def serve():
    server.worker_runtime_supervisor.start(wait_for_initial_reconcile=True)
    try:
        pass
    finally:
        server.server_close()
""";assert lifecycle(lifecycle(l))==lifecycle(l);ast.parse(lifecycle(l))
    t="""class GitRemote:
    def scan(self):
        for x in y:
            for z in w:
                raw=self.run(repo,'cat-file','blob',blob,limit=MAX_BLOB)[1]
""";assert security(security(t))==security(t);ast.parse(security(t))
    with pytest.raises(RuntimeError):route(r.replace('with translated():','with other():'))


def test_decoded_editor_html_split_secret():
    from main_computer.revision_office_security import inspect_saved_content
    data=json.dumps({'format':1,'html':'<p>fixture&#45;<b>secret</b>&#45;marker</p>','layout':{}}).encode()
    assert b'fixture-secret-marker' not in data
    n,rows=inspect_saved_content('draft.json',data,{'fixture':b'fixture-secret-marker'},set())
    assert n>0 and rows==[{'rule':'fixture','entry_id':'decoded-draft'}]


def test_member_addition_and_archive_pending_refusal(env):
    c,s,b,g,root,_=env
    def validate(g,ms):ms[0]['source_root']=str(root)
    g=s.add_members(g['id'],g['version'],[{'kind':'document','source':'created/'+'b'*32+'.json','path':'second.json'}],validate=validate)
    assert len(g['members'])==2 and g['version']==2
    s.capture('document',g['members'][1]['source'],None,b'second')
    with pytest.raises(GroupError) as e:s.archive(g['id'],g['version'])
    assert e.value.code=='GROUP_BUSY'


def test_terminal_prepared_failure_never_replays(env):
    c,s,b,g,_,_=env;g=policy(s,g);capture(s,g,b'a');tick(s,b);tick(s,b);j=job(s,g);key=GroupRunner(s,b).key(j)
    b.ops[key]['state']='recovery_required';b.ops[key]['receipt']={'verified':False};tick(s,b);assert job(s,g)['state']=='blocked'
    with pytest.raises(GroupError) as e:GroupRunner(s,b).retry(g['id'],j['id'],g['version'])
    assert e.value.code=='GROUP_RECONCILIATION_REQUIRED';tick(s,b,5);assert b.submit_count==1
