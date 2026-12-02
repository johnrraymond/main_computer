"""Deterministic harness regressions only, never live delivery evidence."""
import json
from email.message import EmailMessage
from pathlib import Path
import pytest
from tools import mcel_email_gofer_functional as f


def message(subject='Test unique',sender='a@atomicmail.ai',recipient='b@atomicmail.ai',body='body'):
    m=EmailMessage(); m['Subject']=subject; m['From']=sender; m['To']=recipient
    m['Message-ID']='<one@test>'; m.set_content(body); return m


class Client:
    def __init__(self, rows, messages, truncated=False):
        self.rows=rows; self.messages=messages; self.truncated=truncated; self.calls=[]
    def ids(self,folder,query,account):
        self.calls.append(('ids',folder,query,account)); return self.rows,len(self.rows),self.truncated
    def message(self,id,*,local_only):
        assert local_only is True
        self.calls.append(('message',id,local_only))
        result=self.messages[id]
        if isinstance(result,Exception): raise result
        return result


def observe(c):
    return f.local_observation(c,'b','inbox','a@atomicmail.ai','b@atomicmail.ai','Test unique','body','unique')


def test_actual_mime_and_exact_account():
    c=Client([{'id':'1','account':'b'}],{'1':message()})
    assert observe(c)=={'rows':1,'uncached':0,'match':('1','one@test')}
    assert c.calls==[('ids','inbox','unique','b'),('message','1',True)]


def test_headers_are_not_hydration_evidence():
    c=Client([{'id':'1','account':'b'}],{'1':f.g.GoferError('GOFER_MESSAGE_UNAVAILABLE')})
    assert observe(c)=={'rows':1,'uncached':1,'match':None}
    with pytest.raises(f.Blocked,match='ORIGINAL_HYDRATION_NOT_OBSERVED'):
        f.await_local(c,'b','inbox','a@atomicmail.ai','b@atomicmail.ai','Test unique','body','unique',0)


def test_missing_header_not_confused_with_missing_original():
    c=Client([], {})
    with pytest.raises(f.Blocked,match='HEADER_SYNC_NOT_OBSERVED'):
        f.await_local(c,'b','inbox','a@atomicmail.ai','b@atomicmail.ai','Test unique','body','unique',0)


@pytest.mark.parametrize('error',['GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED','GOFER_AUTH_COOLDOWN'])
def test_missing_contract_or_auth_never_silently_ignored(error):
    c=Client([{'id':'1','account':'b'}],{'1':f.g.GoferError(error)})
    with pytest.raises(f.g.GoferError,match=error): observe(c)


def test_account_and_content_mismatch():
    with pytest.raises(f.Blocked,match='ACCOUNT_SCOPE_MISMATCH'):
        observe(Client([{'id':'1','account':'wrong'}],{'1':message()}))
    with pytest.raises(f.Blocked,match='CONTENT_MISMATCH'):
        observe(Client([{'id':'1','account':'b'}],{'1':message(body='wrong')}))


def test_duplicate_and_truncated_rejected():
    rows=[{'id':'1','account':'b'},{'id':'2','account':'b'}]
    with pytest.raises(f.Blocked,match='DUPLICATE'):
        observe(Client(rows,{'1':message(),'2':message()}))
    with pytest.raises(f.Blocked,match='TRUNCATED'):
        observe(Client(rows,{},True))


def pair_data():
    j={'accounts':{'a':{'phase':'verified','account':'10','slot':'a'*64},'b':{'phase':'verified','account':'20','slot':'b'*64}}}
    s={'20':{'email':'b@atomicmail.ai'},'10':{'email':'a@atomicmail.ai'},'30':{'email':'c@example.test'}}
    return j,s


def test_selects_migration_identity_not_inventory_order():
    j,s=pair_data(); assert [x[0] for x in f.migrated_pair(j,s)]==['10','20']


@pytest.mark.parametrize('defect',['unverified','duplicate','legacy','wrong','same_slot'])
def test_refuses_wrong_identity(defect):
    j,s=pair_data()
    if defect=='unverified': j['accounts']['a']['phase']='enrolled'
    elif defect=='duplicate': s['30']['email']='a@atomicmail.ai'
    elif defect=='legacy': s['atomic:old']={'email':'old@atomicmail.ai'}
    elif defect=='wrong': s['10']['email']='someoneelse@atomicmail.ai'
    elif defect=='same_slot': j['accounts']['b']['slot']='a'*64
    with pytest.raises(f.Blocked): f.migrated_pair(j,s)


def test_renewal_must_be_new_and_valid():
    old={'digest':'old','exp':100}
    assert f.renewed(old,{'digest':'new','exp':200},150)
    assert not f.renewed(old,{'digest':'old','exp':200},150)
    assert not f.renewed(old,{'digest':'new','exp':100},90)
    assert not f.renewed(old,{'digest':'new','exp':200},201)
    assert not f.renewed(None,{'digest':'new','exp':200},150)


def test_outage_owned_cleanup_on_error(monkeypatch):
    calls=[]; monkeypatch.setattr(f.g,'docker',lambda *a,**kw:calls.append(a))
    with pytest.raises(RuntimeError,match='test'):
        with f.atomic_auth_denial({'installation':'x'},'a'*24): raise RuntimeError('test')
    assert len(calls)==2 and 'set -C' in calls[0][4]
    assert 'cat' in calls[1][4] and calls[1][-1]=='a'*24


def test_failed_marker_creation_never_removes_existing_marker(monkeypatch):
    calls=[]
    def fail(*a,**kw): calls.append(a); raise f.g.GoferError('MARKER_EXISTS')
    monkeypatch.setattr(f.g,'docker',fail)
    with pytest.raises(f.g.GoferError):
        with f.atomic_auth_denial({'installation':'x'},'a'*24): pytest.fail('must refuse')
    assert len(calls)==1


def test_report_and_no_mutation_retry(tmp_path):
    r=f.Results(tmp_path,'core'); r.attempt('send')
    with pytest.raises(f.Blocked,match='NO_RETRY'): r.attempt('send')
    r.confirmed('send'); r.check('delivery','FAIL',error='TEST')
    assert r.finish()==1
    row=json.loads(r.path.read_text()); assert row['mutations']['send']=='UI_ACKNOWLEDGED' and row['status']=='INCOMPLETE'
    assert not row['manual_sync'] and not row['manual_prefetch'] and not row['manual_provider_renewal']


@pytest.mark.parametrize('argv',[[],['--suite','renewal'],['--suite','outage'],['--suite','all','--authorize-test-mail']])
def test_explicit_authorization(argv):
    with pytest.raises(SystemExit): f.main(argv)


def _token_pair():
    return [('10','sender',{'slot':'a'*64}),('20','recipient',{'slot':'b'*64})]


def _token_rows(exp, digest):
    return [{key:{'exp':exp,'digest':digest} for key in ('session','capability')} for _ in range(2)]


def test_token_meta_reads_clock_and_tokens_in_one_exec(monkeypatch):
    rows=_token_rows(200,'new'); calls=[]
    monkeypatch.setattr(f.g,'container_name',lambda record:'gofer')
    def docker(*args,**kwargs):
        calls.append((args,kwargs))
        return json.dumps({'container_unix_seconds':150.125,'rows':rows})
    monkeypatch.setattr(f.g,'docker',docker)
    assert f.token_meta({},_token_pair())==(150.125,rows)
    assert calls==[(('exec','gofer','node','-e',f.TOKEN_META_JS,'a'*64,'b'*64),{'timeout':15})]
    assert 'Date.now()/1000' in f.TOKEN_META_JS


@pytest.mark.parametrize('sample',[{}, {'container_unix_seconds':None}, {'container_unix_seconds':True}, {'container_unix_seconds':'150'}, {'container_unix_seconds':0}, {'container_unix_seconds':float('nan')}, {'container_unix_seconds':float('inf')}])
def test_token_meta_requires_container_clock(monkeypatch,sample):
    monkeypatch.setattr(f.g,'container_name',lambda record:'gofer')
    monkeypatch.setattr(f.g,'docker',lambda *args,**kwargs:json.dumps({'rows':_token_rows(200,'new'),**sample}))
    with pytest.raises(f.Blocked,match='TOKEN_CONTAINER_TIME_INVALID'):
        f.token_meta({},_token_pair())


@pytest.mark.parametrize('raw',['not json','[]','{"container_unix_seconds":150,"rows":[]}'])
def test_token_meta_rejects_malformed_sample(monkeypatch,raw):
    monkeypatch.setattr(f.g,'container_name',lambda record:'gofer')
    monkeypatch.setattr(f.g,'docker',lambda *args,**kwargs:raw)
    with pytest.raises(f.Blocked,match='TOKEN_METADATA_INVALID'):
        f.token_meta({},_token_pair())


@pytest.mark.parametrize('host_offsets',[(0,0,0),(-85,-85,-85),(85,85,85),(-300,-300,-300),(300,300,300),(-300,300,-85),(300,-300,85)])
def test_renewal_uses_container_time_despite_host_skew_and_jumps(monkeypatch,host_offsets):
    from contextlib import contextmanager
    from types import SimpleNamespace
    # Replacement observed before the old session expires, then an expired
    # replacement, then a valid replacement. Only the last sample may pass.
    samples=iter([(80,_token_rows(100,'old')),(99,_token_rows(110,'new')),(111,_token_rows(110,'new')),(112,_token_rows(200,'newer'))])
    polls=[]; host=[80]; elapsed=[0]; sleeps=[]; stages=[]
    def snapshot(record,pair):
        now,rows=next(samples); polls.append(now)
        host[0]=now+host_offsets[max(0,len(polls)-2)]
        return now,rows
    def sleep(seconds):
        sleeps.append(seconds); elapsed[0]+=seconds
    monkeypatch.setattr(f,'token_meta',snapshot)
    monkeypatch.setattr(f,'time',SimpleNamespace(time=lambda:host[0],monotonic=lambda:elapsed[0],sleep=sleep))
    class StopBeforeSend(Exception): pass
    class Report:
        run_id='test'
        @contextmanager
        def stage(self,name):
            stages.append(name)
            if name=='post-renewal-native-send':raise StopBeforeSend
            yield
    with pytest.raises(StopBeforeSend):
        f.renewal(Report(),None,None,{},_token_pair(),60,30)
    assert polls==[80,99,111,112]
    assert sleeps==[15,15]
    assert stages==['autonomous-session-and-capability-renewal','post-renewal-native-send']


@pytest.mark.parametrize('exact',[True,False])
@pytest.mark.parametrize('state,retry,blocked',[('failed',True,False),('failed',False,True),('ambiguous',True,True),('ambiguous',False,True),('retrying',True,False)])
def test_outgoing_observer_distinguishes_scheduled_retry(tmp_path,monkeypatch,exact,state,retry,blocked):
    row={'id':'new','account_id':'a','state':state,'attempts':1,'last_error':'authentication failed'}
    if exact: row['subject']='target'
    if retry: row['next_attempt_at']='2026-11-30T23:59:00Z'
    monkeypatch.setattr(f,'outgoing_snapshot',lambda client,account:{'new':row})
    report=f.Results(tmp_path,'attachments')
    observer=f.outgoing_observer(report,'attachments',None,'a','target',{})
    if blocked:
        with pytest.raises(f.Blocked,match='OUTGOING_JOB_FAILED' if exact else 'OUTGOING_CANDIDATE_FAILED'):observer()
    else:observer()
    evidence=report.data['outgoing_observations']['attachments']
    assert evidence['jobs'][0]['next_retry_scheduled'] is retry
    assert evidence['scope']==('exact-subject' if exact else 'new-account-job-candidates')


@pytest.mark.parametrize('delivered',[True,False])
def test_retry_waits_for_actual_delivery_or_bounded_timeout(tmp_path,monkeypatch,delivered):
    from types import SimpleNamespace
    elapsed=[0]; observations=[]
    monkeypatch.setattr(f,'time',SimpleNamespace(monotonic=lambda:elapsed[0]))
    def poll(*args):
        observations.append(elapsed[0])
        return {'rows':1,'uncached':0,'match':('1','mid')} if delivered and elapsed[0]>=10 else {'rows':0,'uncached':0,'match':None}
    monkeypatch.setattr(f,'local_observation',poll)
    monkeypatch.setattr(f,'outgoing_snapshot',lambda *args:{'new':{'id':'new','state':'failed','attempts':1,'next_retry_at':'scheduled','last_error':'authentication failed'}})
    r=f.Results(tmp_path,'attachments')
    observer=f.outgoing_observer(r,'attachments',None,'a','target',{})
    def pause(seconds): elapsed[0]+=seconds
    def run():return f.await_local(None,'b','inbox','sender','recipient','target','body','target',15,pause=pause,outgoing_observer=observer)
    if delivered:
        assert run()==(('1','mid'),{'candidate_header_ms':10000,'local_original_ms':10000})
        assert observations==[0,5,10]
    else:
        with pytest.raises(f.Blocked,match='AUTOMATIC_HEADER_SYNC_NOT_OBSERVED'):run()
        assert observations==[0,5,10,15]
    assert r.data['outgoing_observations']['attachments']['jobs'][0]['next_retry_scheduled']


def test_authorized_core_preflight_recovery_option(monkeypatch):
    monkeypatch.setattr(f,'run',lambda args: args.authorize_gofer_restart)
    assert f.main(['--suite','core','--authorize-test-mail','--authorize-gofer-restart']) is True
    assert f.main(['--suite','core','--authorize-test-mail']) is False


@pytest.mark.parametrize('continuing',[False,True])
def test_open_inbox_timeout_preserves_failure_and_sanitized_witness(tmp_path,continuing):
    from types import SimpleNamespace
    from playwright.sync_api import TimeoutError as BrowserTimeout
    class Frame:
        def wait_for_function(self,*a,**kw):
            assert kw['polling']==250
            raise BrowserTimeout('private fixture subject')
        def evaluate(self,*a):return {'state_exact_match':True,'dom_visible':False}
    receiver=SimpleNamespace(frame=Frame(),completed_searches=[({'account':'b','folder':'inbox','query':''},{'messages':[{'id':'1','subject':'private fixture subject'}]}),({'account':'a','folder':'inbox','query':''},{'messages':[{'id':'1','subject':'private fixture subject'}]})])
    report=f.Results(tmp_path,'core')
    def run():f.wait_open_inbox_update(report,receiver,'b','1','private fixture subject',1,continue_after_live_update_failure=continuing)
    if continuing:run()
    else:
        with pytest.raises(BrowserTimeout):run()
    assert report.data['checks']['open-inbox-autonomous-ui-update']['status']=='FAIL'
    assert report.data['open_inbox_update_timeout']['completed_inbox_snapshots']==1
    assert report.data['open_inbox_update_timeout']['snapshot_contains_exact_message']
    assert 'private fixture subject' not in report.path.read_text()
    report.check('later-independent-test','PASS')
    assert report.finish()==1


def test_open_inbox_non_timeout_not_deferred(tmp_path):
    from types import SimpleNamespace
    class Frame:
        def wait_for_function(self,*a,**kw):raise RuntimeError('unexpected')
    with pytest.raises(RuntimeError):
        f.wait_open_inbox_update(f.Results(tmp_path,'core'),SimpleNamespace(frame=Frame()),'b','1','subject',1,continue_after_live_update_failure=True)


@pytest.mark.parametrize('failure', ['before-send','attempted','acknowledged','sender-close','receiver-focus','receiver-close','projection','no-failure'])
def test_rfc_live_update_lane_isolated_and_never_resends(tmp_path,monkeypatch,failure):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from playwright.sync_api import Error as BrowserError
    events=[]
    class Frame:
        def wait_for_function(self,*a,**kw):
            if 'polling' in kw and failure=='projection':raise BrowserError('private subject or credential')
        def evaluate(self,*a):return {'state_exact_match':False}
    class Receiver:
        frame=Frame()
        completed_searches=[]
        def folder(self,*a):events.append('receiver-ready')
        def bring_to_front(self):
            if failure=='receiver-focus':raise BrowserError('private')
            events.append('focus')
        @property
        def page(self):return self
    class Sender:
        def send(self,report,lane,*a):
            events.append('send')
            if failure=='before-send':raise BrowserError('private')
            report.attempt(lane)
            if failure=='attempted':raise BrowserError('private')
            report.confirmed(lane)
            if failure=='acknowledged':raise BrowserError('private')
    @contextmanager
    def native(*a):
        role='receiver' if not events else 'sender'
        yield Receiver() if role=='receiver' else Sender()
        if failure==role+'-close':raise BrowserError('private')
    def observe(report,lane,*a,**kw):
        with report.stage(lane):events.append('delivery')
        return ('1','mid')
    monkeypatch.setattr(f,'native',native)
    monkeypatch.setattr(f,'outgoing_snapshot',lambda *a:{})
    monkeypatch.setattr(f,'observe_delivery',observe)
    report=f.Results(tmp_path,'rfc')
    f.live_update(report,None,None,[('a','a@example.test',{}),('b','b@example.test',{})],'original',1,1,continue_after_live_update_failure=True)
    assert events.count('send')==1
    assert events.count('delivery')==(0 if failure=='before-send' else 1)
    if failure in ('attempted','acknowledged','sender-close','before-send'):
        assert report.data['checks']['live-update-submission']['status']=='FAIL'
    if failure=='before-send':assert report.data['checks']['live-update-local-delivery']['status']=='BLOCKED'
    if failure=='receiver-focus':assert report.data['checks']['open-inbox-autonomous-ui-update']['status']=='BLOCKED'
    if failure=='projection':assert report.data['checks']['open-inbox-autonomous-ui-update']['status']=='FAIL'
    report.check('subsequent-attachment-test','PASS')
    assert report.finish()==(0 if failure=='no-failure' else 1)
    assert 'private' not in report.path.read_text()


def test_atomic_live_update_still_fails_fast(tmp_path,monkeypatch):
    from contextlib import contextmanager
    from playwright.sync_api import Error as BrowserError
    @contextmanager
    def native(*a):
        raise BrowserError('unavailable')
        yield
    monkeypatch.setattr(f,'native',native)
    with pytest.raises(BrowserError):
        f.live_update(f.Results(tmp_path,'core'),None,None,[('a','a@example.test',{}),('b','b@example.test',{})],'original',1,1)
