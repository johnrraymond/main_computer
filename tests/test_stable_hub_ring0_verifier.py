"""Real loopback HTTP/WS and Hub admission; transactional FDB fake only."""
import threading
from pathlib import Path

import pytest

from main_computer.stable_hub import create_stable_hub_server
from main_computer.stable_hub_msk import FoundationDbStableMultiSessionKeyStore
from main_computer.stable_hub_worker_sessions import FoundationDbStableWorkerSessionStore
from main_computer.stable_hub_topology import load_stable_hub_topology
from tools import stable_hub_ring0_smoke as smoke
from tools.hub_control.ring0_passes import create_pass, read_pass
from tools.stable_hub_lab.ring0_verifier import Ring0Verifier, bounded_query, execute, MODEL, OPERATION
from test_stable_hub_fdb_atomic_accounting import _FakeDatabase, _FakeFdb


@pytest.mark.parametrize('query',[{'operation':'add','operands':[True,1]}, {'operation':'add','operands':[100,1]}, {'operation':'add','operands':[1,1],'answer':'2'}, {'operation':'eval','operands':[1,1]}])
def test_worker_query_rejects_nonfixture_input(query):
    with pytest.raises(ValueError):bounded_query(query)


@pytest.mark.parametrize('price,expected_price', [(None,'10'), ('5.125','5.125')])
def test_actual_hub_roundtrip_and_reuse(tmp_path,monkeypatch,price,expected_price):
    ports=smoke._ports(3)
    path=smoke._write_topology(tmp_path,'a'*24,tmp_path/'local.cluster',ports[:2],ports[2])
    topology=load_stable_hub_topology(path)
    database,fdb=_FakeDatabase(),_FakeFdb()
    servers=[];threads=[]
    for hub in topology.hubs:
        msk=FoundationDbStableMultiSessionKeyStore(cluster_file=str(tmp_path/'local.cluster'),namespace=topology.storage['namespace'])
        worker=FoundationDbStableWorkerSessionStore(cluster_file=str(tmp_path/'local.cluster'),namespace=topology.storage['namespace'])
        for store in (msk,worker):store._opened,store._fdb,store._db=True,fdb,database
        server=create_stable_hub_server(topology=topology,hub_id=hub.hub_id,multisession_key_store=msk,worker_session_store=worker)
        servers.append(server);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();threads.append(thread)
    verifier=Ring0Verifier(path,tmp_path,timeout=5,price=price)
    registry=servers[0].multisession_key_service.ring0_registry
    # The actual CLI and FDB lifecycle are already covered by R0E01D.
    # Here only bridge pass mutations into the shared transactional fake.
    def harness(operation,*args,mutate=False):
        if operation=='get-ring0-price':return dict(registry.get_price(),registry_verified=True,cluster_id=topology.cluster_id)
        if operation=='set-ring0-price':return dict(registry.set_price(args[1]),registry_verified=True)
        if operation=='create-ring0-pass':return create_pass(network='dev',wallet=args[1],directory=tmp_path)
        record=read_pass(Path(args[0]),network='dev')
        if operation=='register-ring0-pass':return dict(registry.register(record),registry_verified=True)
        return registry.revoke({'pass_id':record['pass_id']})
    monkeypatch.setattr(verifier,'_harness',harness)
    monitors=[]
    try:
        verifier.start()
        first=verifier.verify({'operation':'add','operands':[1,11]})
        second=verifier.verify({'operation':'add','operands':[99,99]})
        assert first['expected']=='12' and second['expected']=='198'
        assert first['session_id']!=second['session_id']
        assert first['charged_credits']==second['charged_credits']==expected_price
        assert servers[1].multisession_key_service.ring0_registry.get_price()['price_credits']==expected_price
        assert set(first)=={'expected','request_id','session_id','cluster_id','model','charged_credits'}
        assert verifier.thread.is_alive()
        # Seed a durable original session (not a real Ring 3 socket execution).
        # The verification, charge, and exclusion use the real Hub HTTP/WS path.
        from tools.stable_hub_lab import run_lab as lab
        _, requester, _, _ = lab._load_or_create_wallet_private_key(tmp_path/'verification-requester-wallet.json')
        target='0x'+'ae'*20
        directory=servers[0].accepted_work_session_directory
        query={'operation':'add','operands':[1,11]}
        original_owner=requester
        verifying=verifier
        if price is not None:
            # Actual pass enrollment of a separate Ring 0 requester and two
            # disjoint Worker capabilities, sharing only the Monitor MSK.
            for i in range(2):
                m=Ring0Verifier(path,tmp_path/f'monitor-{i}',timeout=5,monitor=True,
                                requester_key=monitors[0].requester_key if monitors else None)
                monitors.append(m);monkeypatch.setattr(m,'_harness',harness);m.start()
                receipt=m.verify(query)
                assert directory.get_session(receipt['session_id'])['worker_connection_id']==m.connection
                assert receipt['charged_credits']==expected_price
            assert len({verifier.connection,*[m.connection for m in monitors]})==3
            assert len({verifier.capability,*[m.capability for m in monitors]})==3
            assert monitors[0].requester_key==monitors[1].requester_key!=verifier.requester_key
            assert registry.assigned_ring(lab._load_or_create_wallet_private_key(tmp_path/'monitor-0'/'verification-requester-wallet.json')[1])==0
            receipt=verifier.verify(query)
            assert directory.get_session(receipt['session_id'])['worker_connection_id']==verifier.connection
            verifying=monitors[0]
            original_owner='0x'+'be'*20
        directory.record_accepted(session_id='original-for-verification',run_id='original-run',request_id='original-request',
            requester_msk_id='original-key',requester_account_id=original_owner,requester_wallet_address=original_owner,
            worker_id='original-worker',worker_connection_id='original-connection',owner_hub_id=directory.hub.hub_id,
            owner_hub_url=directory.hub.hub_url,partition='ring-3',task_queue='ring-3',
            work={'ring':'ring-3','model':MODEL,'operation':OPERATION,'input':query},worker_acceptance={},
            payout={'worker_account_id':target})
        directory.record_succeeded(session_id='original-for-verification',worker_connection_id='original-connection',
            worker_result={'result':{'status':'success','response':{'model':MODEL,'content':'13'}}},payout={'worker_account_id':target})
        result=verifying.verify(query,original_session='original-for-verification')
        assert result['verification_outcome']=='blackballed'
        assert result['charged_credits']==expected_price
        assert servers[1].multisession_key_service.ring0_registry.assigned_ring(target)==-1
        assert verifying.verify(query,original_session='original-for-verification')['verification_outcome']=='already_blackballed'

    finally:
        try:
            for m in reversed(monitors):m.close()
            verifier.close()
        finally:
            for server in servers:server.shutdown();server.server_close()
            for thread in threads:thread.join(timeout=5)
