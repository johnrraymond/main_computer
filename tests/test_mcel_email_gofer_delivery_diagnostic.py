import json
from email.message import EmailMessage
import pytest
from tools import mcel_email_gofer_delivery_diagnostic as d
TAG='a'*24
class Client:
    def __init__(self, native, search, messages):
        self.native=native;self.search=search;self.messages=messages
    def obj(self,path):
        rows=self.search if '/search/' in path else self.native
        return {'ids':rows,'total':len(rows)}
    def message(self,id,*,local_only):
        assert local_only is True
        value=self.messages[id]
        if isinstance(value,Exception):raise value
        return value

def row(id,aid='2'):return {'id':id,'account':aid}
def msg():
    m=EmailMessage();m['Subject']='MCEL functional '+TAG;m['From']='a@example.test';m['To']='b@example.test';m.set_content('private');return m

def scan(c,**kw):return d.local_scan(c,'2','inbox',TAG,'a@example.test','b@example.test',**kw)

def test_unindexed_cached_message_found():
    x=scan(Client([row('1')],[],{'1':msg()}));assert x['cached_exact_in_folder']==1 and x['cached_exact_in_search']==0
    assert 'private' not in json.dumps(x)

def test_cached_search_match_in_different_folder():
    x=scan(Client([], [row('1')],{'1':msg()}));assert x['cached_exact_matches']==1 and x['cached_exact_in_folder']==0

def test_uncached_is_not_absence_proof():
    x=scan(Client([row('1')],[row('1')],{'1':d.g.GoferError('GOFER_MESSAGE_UNAVAILABLE')}));assert x['uncached']==1 and x['folder_search_intersection']==1

def test_account_scope_and_scan_bound():
    x=scan(Client([row('1','other'),row('2'),row('3')],[],{'3':msg()}),limit=1);assert x['folder_rows']==2 and x['scan_incomplete'] and x['cached_exact_matches']==1

def test_contract_failure_not_hidden():
    with pytest.raises(d.g.GoferError,match='CONTRACT'):
        scan(Client([row('1')],[],{'1':d.g.GoferError('GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED')}))

def test_report_only_existing_acknowledged_core_run(tmp_path):
    path=tmp_path/'runtime'/'reports'/'mcel_email_gofer_functional'/TAG/'report.json';path.parent.mkdir(parents=True)
    data={'schema':'mcel.email.gofer-functional.v1','run_id':TAG,'suite':'core','mutations':{'forward':'UI_ACKNOWLEDGED'}};path.write_text(json.dumps(data))
    assert d.validate_report(tmp_path,TAG)==path
    data['mutations']['forward']='ATTEMPTED_NO_AUTO_RETRY';path.write_text(json.dumps(data))
    with pytest.raises(ValueError):d.validate_report(tmp_path,TAG)
    with pytest.raises(ValueError):d.validate_report(tmp_path,'../other')

@pytest.mark.parametrize('report',[{'error':'SESSION_EXPIRED_OR_INVALID'}, {'error':'MINT_FAILED','mint':{'http':401}}, {'session':{'http':403}}])
def test_auth_blocked(report):
    assert d.auth_blocked(report)

@pytest.mark.parametrize('report',[{'exact_matches':0}, {'error':'EMAIL_QUERY_UNVERIFIED','email_query':{'http':503}}, {'error':'REMOTE_PROBE_TIMEOUT'}])
def test_not_auth_blocked(report):
    assert not d.auth_blocked(report)

def test_isolated_renewal_uses_token_not_slot(monkeypatch):
    monkeypatch.setattr(d.g,'container_name',lambda r:'container')
    monkeypatch.setattr(d,'renew_blob_token',lambda *a:'private-token')
    def fake_remote(record,entry,expected,sender,recipient,subject,*,token):
        assert token=='private-token';return {'exact_matches':1,'roles':{'sent':1}}
    monkeypatch.setattr(d,'remote',fake_remote)
    result=d.renewed_witness({}, {'slot':'a'*64},'a@atomicmail.ai','a@atomicmail.ai','b@atomicmail.ai','MCEL functional '+TAG)
    assert result=={'isolated_renewal':True,'exact_matches':1,'roles':{'sent':1}}
    assert 'private-token' not in json.dumps(result)

def test_failed_renewal_does_not_probe(monkeypatch):
    monkeypatch.setattr(d.g,'container_name',lambda r:'container')
    monkeypatch.setattr(d,'renew_blob_token',lambda *a:None)
    monkeypatch.setattr(d,'remote',lambda *a,**kw:pytest.fail('must not probe'))
    assert d.renewed_witness({}, {'slot':'a'*64},'a@atomicmail.ai','a@atomicmail.ai','b@atomicmail.ai','MCEL functional '+TAG)=={'error':'ISOLATED_SESSION_RENEWAL_NOT_VERIFIED'}

def test_remote_with_explicit_token_uses_stdin_only(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(d.g,'container_name',lambda r:'container')
    def fake_run(args,**kw):
        assert 'private-token' not in ' '.join(args)
        data=json.loads(kw['input']);assert data['token']=='private-token' and 'slot' not in data
        return SimpleNamespace(returncode=0,stdout='{"exact_matches":0}')
    monkeypatch.setattr(d.subprocess,'run',fake_run)
    assert d.remote({}, {'slot':'a'*64},'a@atomicmail.ai','a@atomicmail.ai','b@atomicmail.ai','MCEL functional '+TAG,token='private-token')=={'exact_matches':0}


def attachment_report(root, *, mutation='UI_ACKNOWLEDGED'):
    path=root/'runtime'/'reports'/'mcel_email_gofer_functional'/TAG/'report.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps({'schema':'mcel.email.gofer-functional.v1','run_id':TAG,'suite':'attachments','mutations':{'attachments':mutation}}))
    return path


def test_attachment_target_validated_and_core_only_callers_unchanged(tmp_path):
    path=attachment_report(tmp_path)
    assert d.diagnostic_target(tmp_path,TAG)==(path,'MCEL attachment '+TAG)
    with pytest.raises(ValueError,match='ACKNOWLEDGED_CORE_RUN_REQUIRED'):
        d.validate_report(tmp_path,TAG)
    attachment_report(tmp_path,mutation='ATTEMPTED_NO_AUTO_RETRY')
    with pytest.raises(ValueError,match='ACKNOWLEDGED_ATTACHMENT_RUN_REQUIRED'):
        d.diagnostic_target(tmp_path,TAG)


def test_attachment_subject_exact_local_scan():
    original=msg(); original.replace_header('Subject','MCEL attachment '+TAG)
    c=Client([row('1'),row('2')],[row('1'),row('2')],{'1':original,'2':msg()})
    assert scan(c,subject='MCEL attachment '+TAG)['cached_exact_matches']==1
    assert scan(c)['cached_exact_matches']==1
    assert scan(Client([row('2')],[row('2')],{'2':msg()}),subject='MCEL attachment '+TAG)['cached_exact_matches']==0


def test_report_error_is_closed():
    assert d.report_error(ValueError('ACKNOWLEDGED_ATTACHMENT_RUN_REQUIRED'))=='ACKNOWLEDGED_ATTACHMENT_RUN_REQUIRED'
    assert d.report_error(ValueError('private server content'))=='ValueError'


def test_attachment_delivery_run_routes_correct_subject(tmp_path,monkeypatch):
    attachment_report(tmp_path)
    monkeypatch.setattr(d.g,'state',lambda root: ({},{}))
    monkeypatch.setattr(d,'require_blob_image',lambda record:None)
    class Local:
        def sending_accounts(self):return []
    monkeypatch.setattr(d.g,'authenticated',lambda *args:Local())
    monkeypatch.setattr(d.migration,'load',lambda path:{})
    monkeypatch.setattr(d.migration,'journal_path',lambda root:root/'unused.json')
    monkeypatch.setattr(d,'migrated_pair',lambda *args:[('a','a@example.test',{}),('b','b@example.test',{})])
    monkeypatch.setattr(d.migration,'report_sync_signals',lambda record:{})
    subjects=[]
    def local(*args,subject):subjects.append(subject);return {'cached_exact_matches':0}
    def remote(*args):subjects.append(args[-1]);return {'exact_matches':1}
    monkeypatch.setattr(d,'local_scan',local)
    monkeypatch.setattr(d,'remote',remote)
    assert d.run(tmp_path,TAG)==0
    assert subjects==['MCEL attachment '+TAG]*4
