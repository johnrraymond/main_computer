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


@pytest.mark.parametrize('argv',[[],['--suite','renewal'],['--suite','outage'],['--suite','all','--authorize-test-mail'],['--suite','core','--authorize-test-mail','--authorize-gofer-restart']])
def test_explicit_authorization(argv):
    with pytest.raises(SystemExit): f.main(argv)
