"""Shared FDB authority; synthetic lab aliases cannot become live wallet bans."""
from pathlib import Path
import pytest
from main_computer import stable_hub_blackball as bb
from main_computer.stable_hub_ring0 import Ring0Registry, Ring0PassError
from main_computer.stable_hub_msk import FoundationDbStableMultiSessionKeyStore
from main_computer.stable_hub_worker_sessions import FoundationDbStableWorkerSessionStore, StableHubAcceptedWorkSessionDirectory, _work_summary
from main_computer.stable_hub_topology import load_stable_hub_topology
from test_stable_hub_fdb_atomic_accounting import _FakeDatabase, _FakeFdb
from test_stable_hub_ring0_enrollment import make_pass

TARGET='0x'+'a1'*20
REFERENCE='0x'+'b2'*20
REQUESTER='0x'+'c3'*20
MONITOR='0x'+'d4'*20
OUTSIDER='0x'+'e5'*20
QUERY={'operation':'add','operands':[1,11]}

@pytest.fixture
def economy(tmp_path):
    topology=load_stable_hub_topology(Path('deploy/hub-topology/dev-topology.json'))
    database,fdb=_FakeDatabase(),_FakeFdb()
    msk1=FoundationDbStableMultiSessionKeyStore(cluster_file='local.cluster',namespace='blackball-test')
    msk2=FoundationDbStableMultiSessionKeyStore(cluster_file='local.cluster',namespace='blackball-test')
    store=FoundationDbStableWorkerSessionStore(cluster_file='local.cluster',namespace='blackball-test')
    for obj in (msk1,msk2,store):obj._opened,obj._fdb,obj._db=True,fdb,database
    registry=Ring0Registry(topology,msk1);remote=Ring0Registry(topology,msk2)
    directory=StableHubAcceptedWorkSessionDirectory(topology=topology,hub_id=topology.hubs[0].hub_id,store=store)
    for wallet in (REFERENCE,MONITOR):
        p=make_pass(tmp_path,wallet);registry.register(p);registry.redeem(p,authenticated_wallet=wallet)
    return registry,remote,store,directory


def response(answer):
    return {'result':{'status':'success','response':{'model':bb.MODEL,'content':answer}}}


def original(directory,answer='13'):
    work={'ring':'ring-3','model':bb.MODEL,'operation':bb.OPERATION,'input':QUERY}
    directory.record_accepted(session_id='original-session',run_id='run-original',request_id='original-request',
        requester_msk_id='original-msk',requester_account_id=REQUESTER,requester_wallet_address=REQUESTER,
        worker_id='worker-original',worker_connection_id='connection-original',owner_hub_id=directory.hub.hub_id,
        owner_hub_url=directory.hub.hub_url,partition='ring-3',task_queue='ring-3',work=work,worker_acceptance={},
        payout={'worker_account_id':TARGET})
    directory.record_succeeded(session_id='original-session',worker_connection_id='connection-original',
        worker_result=response(answer),payout={'worker_account_id':TARGET})
    return {**work,'ring':'ring-0','verification_of':'original-session'}


@pytest.mark.parametrize('initiator',[REQUESTER,MONITOR])
def test_shared_automatic_exclusion(economy,initiator):
    registry,remote,store,directory=economy
    work=original(directory)
    validation={'wallet_address':initiator,'account_id':initiator,'assigned_ring':0 if initiator==MONITOR else 3}
    bb.preflight(work,directory,validation)
    def authorize():return bb.authorize(work,directory,registry,store,validation,REFERENCE,{'amount':'10','unit':'credit'})
    authority=store.atomic(authorize)
    assert remote.assigned_ring(TARGET)==3
    record={'session_id':'verification-session','status':'succeeded','partition':'ring-0','requester_account_id':initiator,
        'work':_work_summary(work),'worker_result':response('12'),'payout':{'worker_account_id':REFERENCE,'charged_credits':'10','verification_authority':authority}}
    assert store.atomic(lambda:bb.settle(record,directory,registry,store))=='blackballed'
    assert remote.assigned_ring(TARGET)==-1
    assert store.atomic(lambda:bb.settle(record,directory,registry,store))=='already_blackballed'
    with pytest.raises(Ring0PassError,match='blackballed'):
        store.atomic(lambda:remote.require_eligible_for_acceptance(TARGET,store))
    assert remote.assigned_ring(REFERENCE)==0


@pytest.mark.parametrize('fault',['unrelated','wrong_answer','wrong_query','underpaid','match','synthetic','no_authority'])
def test_invalid_evidence_cannot_exclude(economy,fault):
    registry,remote,store,directory=economy
    work=original(directory,'12' if fault=='match' else '13')
    validation={'wallet_address':REQUESTER,'account_id':REQUESTER,'assigned_ring':3}
    if fault=='unrelated':validation={'wallet_address':OUTSIDER,'account_id':OUTSIDER,'assigned_ring':3}
    if fault=='wrong_query':work['input']={'operation':'add','operands':[2,11]}
    if fault=='synthetic':work['verification_of']='worker-synthetic-alias'
    if fault in {'unrelated','wrong_query','synthetic','underpaid'}:
        with pytest.raises(Ring0PassError):
            store.atomic(lambda:bb.authorize(work,directory,registry,store,validation,REFERENCE,{'amount':'9' if fault=='underpaid' else '10','unit':'credit'}))
    else:
        authority=store.atomic(lambda:bb.authorize(work,directory,registry,store,validation,REFERENCE,{'amount':'10','unit':'credit'}))
        record={'session_id':'verification-session','status':'succeeded','partition':'ring-0','requester_account_id':REQUESTER,
            'work':work,'worker_result':response('11' if fault=='wrong_answer' else '12'),
            'payout':{'worker_account_id':REFERENCE,'charged_credits':'10','verification_authority':None if fault=='no_authority' else authority}}
        expected={'wrong_answer':'unqualified','match':'match','no_authority':None}[fault]
        assert store.atomic(lambda:bb.settle(record,directory,registry,store))==expected
    assert remote.assigned_ring(TARGET)==3
