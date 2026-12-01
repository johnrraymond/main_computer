import json
from pathlib import Path
import pytest
from tools import mcel_email_gofer_flags_acceptance as f
from tools import mcel_email_gofer_functional as functional
from tools.mcel_email_full_functional_acceptance import Blocked

TAG='a'*24
TARGET=('b','2')
class Client:
    def __init__(self):
        self.rows={('a','1'),TARGET,('b','3')};self.unread={TARGET,('a','1')};self.bad=None
    def ids(self,folder,query,account):
        assert folder=='inbox'
        selected={'':self.rows,'is:unread':self.unread,'is:read':self.rows-self.unread}[query]
        if self.bad=='ignored' and query:selected=self.rows
        if self.bad=='wrong-scope' and account:account=''
        selected={x for x in selected if not account or x[0]==account}
        return [{'account':a,'id':m} for a,m in sorted(selected)],len(selected),self.bad=='truncated'

def test_independent_partition_and_counts():
    c=Client();assert f.partition(c,TARGET)=={'seen':False,'account_unread':1,'unified_unread':2}
    c.unread.remove(TARGET);assert f.partition(c,TARGET)=={'seen':True,'account_unread':0,'unified_unread':1}

@pytest.mark.parametrize('bad',['ignored','wrong-scope','truncated'])
def test_fail_closed_filter_contract(bad):
    c=Client();c.bad=bad
    with pytest.raises(Blocked):f.partition(c,TARGET)

def test_missing_fixture_is_not_read():
    with pytest.raises(Blocked,match='FLAG_FIXTURE_NOT_IN_INBOX'):f.partition(Client(),('b','99'))

def test_reject_unverified_source(tmp_path):
    p=tmp_path/'runtime/reports/mcel_email_gofer_functional'/TAG/'report.json';p.parent.mkdir(parents=True)
    saved={'schema':'mcel.email.gofer-functional.v1','run_id':TAG,'suite':'core','status':'PASS','mutations':{'forward':'UI_ACKNOWLEDGED'},'checks':{'automatic-forward-delivery-and-hydration':{'status':'PASS'}}}
    p.write_text(json.dumps(saved));assert f.prior_core(tmp_path,TAG)==saved
    saved['status']='INCOMPLETE';p.write_text(json.dumps(saved))
    with pytest.raises(Blocked,match='PASSED_CORE_RUN_REQUIRED'):f.prior_core(tmp_path,TAG)
    with pytest.raises(Blocked,match='INVALID_FLAG_SOURCE_RUN'):f.prior_core(tmp_path,'../other')

def test_wait_remote_requires_boolean_not_ack(monkeypatch):
    monkeypatch.setattr(f,'remote_seen',lambda *a:{'seen':True,'error':'FLAG_KEYWORDS_UNVERIFIED'})
    with pytest.raises(Blocked,match='REMOTE_READ_FLAG_NOT_OBSERVED'):f.wait_remote({}, {},'a','b','sub','mid',True,0)
    monkeypatch.setattr(f,'remote_seen',lambda *a:{'seen':False})
    f.wait_remote({}, {},'a','b','sub','mid',False,0)

def test_wait_local_requires_independent_membership():
    c=Client()
    with pytest.raises(Blocked,match='LOCAL_READ_FLAG_NOT_OBSERVED'):f.wait_local(c,TARGET,True,0)
    assert f.wait_local(c,TARGET,False,0)['seen'] is False

BASE=['--suite','flags','--source-flag-run',TAG,'--authorize-test-flags','--authorize-cli-restart','--authorize-gofer-restart']
@pytest.mark.parametrize('missing',['--authorize-test-flags','--authorize-cli-restart','--authorize-gofer-restart'])
def test_all_authorizations_required(missing):
    with pytest.raises(SystemExit) as e:functional.main([x for x in BASE if x!=missing])
    assert e.value.code==2

@pytest.mark.parametrize('extra',['--authorize-test-mail','--authorize-atomic-auth-denial'])
def test_no_send_or_auth_denial(extra):
    with pytest.raises(SystemExit) as e:functional.main(BASE+[extra])
    assert e.value.code==2

def test_flags_cli_dispatch(monkeypatch):
    monkeypatch.setattr(functional,'run',lambda args:args)
    args=functional.main(BASE);assert args.suite=='flags' and args.source_flag_run==TAG and not args.authorize_test_mail

def test_background_sync_scoped(monkeypatch):
    class P:
        returncode=0;stdout='jmap atomic personal receive b: cycle=sync-ok\njmap atomic personal receive b2: cycle=sync-ok\njmap atomic personal receive b: cycle=sync-error';stderr='jmap atomic personal receive b: cycle=sync-ok'
    monkeypatch.setattr(f.subprocess,'run',lambda *a,**k:P());monkeypatch.setattr(f.g,'container_name',lambda _: 'gofer')
    assert f.background_cycles({},'b','2026-11-30T00:00:00Z')==2


@pytest.mark.parametrize('host_epoch',[0,1796080799-85,1796080799+85])
def test_background_since_uses_container_clock(monkeypatch,host_epoch):
    monkeypatch.setattr(f.time,'time',lambda:host_epoch)
    monkeypatch.setattr(f.g,'container_name',lambda _: 'gofer')
    calls=[]
    def docker(*args,**kwargs):
        calls.append((args,kwargs));return '2026-11-30T23:19:59.521Z'
    monkeypatch.setattr(f.g,'docker',docker)
    assert f.background_since({})=='2026-11-30T23:19:59.521Z'
    assert calls==[(('exec','gofer','node','-e','process.stdout.write(new Date().toISOString())'),{'timeout':20})]

@pytest.mark.parametrize('stamp',['','garbage','2026-99-30T23:19:59.521Z','2026-11-30T23:19:59Z'])
def test_background_since_rejects_invalid_time(monkeypatch,stamp):
    monkeypatch.setattr(f.g,'container_name',lambda _: 'gofer')
    monkeypatch.setattr(f.g,'docker',lambda *a,**k:stamp)
    with pytest.raises(Blocked,match='GOFER_BACKGROUND_CLOCK_INVALID'):
        f.background_since({})
