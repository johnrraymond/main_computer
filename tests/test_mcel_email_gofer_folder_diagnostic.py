import json
import pytest
from tools import mcel_email_gofer_folder_diagnostic as d
from tools.mcel_email_full_functional_acceptance import Blocked


def local(spam=True):
    return {k: {'rows': int(present), 'uncached': 0, 'exact_original': present} for k,present in [('recipient_all', True), ('recipient_inbox', not spam), ('recipient_spam',spam), ('recipient_trash',False)]}


def remote(role):
    return {'roles':{role:1},'query_truncated':False,'exact_matches':1,'remote_id':'opaque'}


@pytest.mark.parametrize('loc,rem,expected', [(local(),remote('junk'),'MOVE_TO_SPAM_VERIFIED'),(local(),remote('inbox'),'LOCAL_REMOTE_DIVERGENCE'),(local(False),remote('inbox'),'MOVE_NOT_PERSISTED'),(local(),{'error':'SESSION_EXPIRED_OR_INVALID'},'REMOTE_WITNESS_UNAVAILABLE'),(local(),{'query_truncated':False,'exact_matches':0},'REMOTE_FIXTURE_UNVERIFIED')])
def test_decision(loc,rem,expected):
    assert d.decision(loc,rem)==expected


def test_token_metadata_no_digest():
    a={'session':{'exp':110,'digest':'secret'},'capability':None}
    b={'session':{'exp':90,'digest':'secret'},'capability':{'exp':101,'digest':'secret'}}
    out=d.credential_summary([a,b],100)
    assert out['sender']['session']=={'present':True,'seconds_remaining':10}
    assert out['recipient']['session']['seconds_remaining']==-10
    assert 'secret' not in json.dumps(out)


def test_source_gate(tmp_path):
    tag='a'*24
    dest=tmp_path/'runtime'/'reports'/'mcel_email_gofer_functional'/tag
    dest.mkdir(parents=True)
    p=dest/'report.json'
    report={'schema':'mcel.email.gofer-functional.v1','run_id':tag,'suite':'folders','checks':{k:{'status':'PASS'} for k in ('folder-disposable-fixture-submit','folder-disposable-fixture-receive','folder-provider-baseline')},'mutations':{'native-move-to-spam':'UI_ACKNOWLEDGED'}}
    report['checks']['native-move-to-spam']={'status':'FAIL','error':'REMOTE_FOLDER_MEMBERSHIP_NOT_OBSERVED'}
    p.write_text(json.dumps(report))
    assert d.prior_run(tmp_path,tag)==dest
    report['mutations']={};p.write_text(json.dumps(report))
    with pytest.raises(Blocked):d.prior_run(tmp_path,tag)


def test_local_observation_only(monkeypatch):
    class Client:
        def obj(self,path):return {'group_conversations':'false'}
    calls=[]
    def observe(client,aid,folder,*args):
        calls.append((aid,folder));present=(aid,folder) in [('a','sent'),('b','all'),('b','spam')]
        return {'rows':int(present),'uncached':0,'match':('12','fixture-mid') if present else None}
    monkeypatch.setattr(d,'local_observation',observe)
    summary,mid=d.observe_local(Client(),[('a','sender',{}),('b','recipient',{})],'a'*24)
    assert mid=='fixture-mid' and summary['recipient_spam']['exact_original'] and len(calls)==5
    assert 'fixture-mid' not in json.dumps(summary)


@pytest.mark.parametrize('host_offset',[0,-85,85,-300,300])
def test_credential_snapshot_matches_container_expiration(monkeypatch,host_offset):
    from types import SimpleNamespace
    monkeypatch.setattr(d,'time',SimpleNamespace(time=lambda:100.5+host_offset))
    rows=[{'session':{'exp':100,'digest':'secret'},'capability':{'exp':110,'digest':'secret'}}, {'session':{'exp':100,'digest':'secret'},'capability':None}]
    monkeypatch.setattr(d,'token_meta',lambda record,pair:(100.5,rows))
    out=d.credential_snapshot({},[])
    assert out['sender']['session']['seconds_remaining']==-1
    assert out['sender']['capability']['seconds_remaining']==9
    assert out['recipient']['capability']=={'present':False,'seconds_remaining':None}
    assert 'secret' not in json.dumps(out)
