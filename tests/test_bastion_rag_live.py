"""Live loopback Hub retrieval/verification/settlement with transactional FDB and filesystem doubles.
Native Docker/FDB/Btrfs qualification is the standalone smoke, not this test.
"""
import threading
from contextlib import ExitStack

import pytest

from main_computer import stable_hub_lab_rag_contract as contract
from main_computer.stable_hub import create_stable_hub_server
from main_computer.stable_hub_msk import FoundationDbStableMultiSessionKeyStore
from main_computer.stable_hub_topology import load_stable_hub_topology
from main_computer.stable_hub_worker_sessions import FoundationDbStableWorkerSessionStore
from tools import stable_hub_ring0_smoke as smoke
from tools.hub_control.ring0_passes import create_pass, read_pass
from tools.stable_hub_lab import bastion_rag as rag, rag_live
from test_bastion_cow_lab import DirectoryDouble
from test_stable_hub_fdb_atomic_accounting import _FakeDatabase, _FakeFdb


def test_pinned_contract_scope_and_revision(tmp_path):
    source=rag.Corpus(tmp_path/'corpus')
    assert source.revision==contract.REVISION
    q={'step':6,'key':'classification','revision':source.revision}
    assert contract.reference(q)=={'value':'coastal','document_sha256':rag.cow.bytes_hash((source.root/'classification.json').read_bytes())}
    for change in ({'revision':'a'*64},{'key':'../outside'},{'step':True},{'answer':'coastal'}):
        with pytest.raises(ValueError):contract.query({**q,**change})
    with pytest.raises(ValueError):contract.require_scope(load_stable_hub_topology('deploy/hub-topology/dev-topology.json'))


@pytest.mark.parametrize("command_mode", [False, True])
def test_live_recovery_without_seeded_sessions(tmp_path,monkeypatch,command_mode):
    path=smoke._write_topology(tmp_path,'a'*24,tmp_path/'local.cluster',smoke._ports(2),smoke._ports(1)[0])
    topology=load_stable_hub_topology(path)
    database,fdb=_FakeDatabase(),_FakeFdb()
    servers=[];threads=[]
    try:
        for hub in topology.hubs:
            msk=FoundationDbStableMultiSessionKeyStore(cluster_file=str(tmp_path/'local.cluster'),namespace=topology.storage['namespace'])
            worker=FoundationDbStableWorkerSessionStore(cluster_file=str(tmp_path/'local.cluster'),namespace=topology.storage['namespace'])
            for store in (msk,worker):store._opened,store._fdb,store._db=True,fdb,database
            server=create_stable_hub_server(topology=topology,hub_id=hub.hub_id,multisession_key_store=msk,worker_session_store=worker)
            servers.append(server);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();threads.append(thread)
        registry=servers[0].multisession_key_service.ring0_registry
        def harness(self,operation,*args,mutate=False):
            if operation=='get-ring0-price':return dict(registry.get_price(),registry_verified=True,cluster_id=topology.cluster_id)
            if operation=='create-ring0-pass':return create_pass(network='dev',wallet=args[1],directory=self.directory)
            record=read_pass(args[0],network='dev')
            if operation=='register-ring0-pass':return dict(registry.register(record),registry_verified=True)
            return registry.revoke({'pass_id':record['pass_id']})
        monkeypatch.setattr(rag_live.DocumentWorker,'_harness',harness)
        # The Agent cannot obtain even a single local fixture receipt.
        def forbidden(*a,**kw):pytest.fail('Local retrieval or direct invalidation bypassed Hub')
        monkeypatch.setattr(rag.Corpus,'fetch',forbidden)
        monkeypatch.setattr(rag.PinnedDocumentVerifier,'verify',forbidden)
        monkeypatch.setattr(rag.Ledger,'invalidate',forbidden)
        with ExitStack() as stack:
            def start(label,**kwargs):
                w=rag_live.DocumentWorker(path,tmp_path/label,timeout=8,**kwargs)
                stack.callback(w.close);return w.start()
            honest=start('honest',worker_ring=3)
            bad=start('bad',worker_ring=3,inject=True,requester_key=honest.requester_key)
            monitor=start('monitor',monitor=True)
            events=[]
            def observe(event, *, boundary=False):events.append({**event,'boundary':boundary})
            economy=rag_live.Economy(honest,bad,monitor,directory=servers[0].accepted_work_session_directory,registry=registry,observe=observe)
            root=tmp_path/'fs';root.mkdir()
            report=rag.qualification(DirectoryDouble(root),tmp_path,rag.LocalWriter(),bridge=economy.dispatch,
                observe=lambda event:economy.dispatch({'op':'observe','event':event}),command_mode=command_mode)
            hub=economy.report()
            assert report['ok'] and not report['native_docker_btrfs_qualified']
            assert report['original_committed']==9 and report['restored_position']==5 and report['corrected_committed']==15
            assert report['restart_new_retrieval_calls']==0 and report['preserved_prefix']==5
            assert 'coastal.html' in report['final_manifest'] and 'inland.html' not in report['final_manifest']
            assert hub['original_sessions']==19 and hub['reference_sessions']==8
            assert hub['rejected_banned_routes']==2 and hub['ring3_charged_credits']=='4.75' and hub['ring0_charged_credits']=='80'
            assert hub['cross_hub_exclusion'] and hub['post_ban_exclusion'] and hub['retrospective_matches']==2
            reviews=report['monitor']['reviews']
            assert [r['ordinal'] for r in reviews if r.get('retrospective')]==[2,8]
            assert [r['ordinal'] for r in reviews if r['verdict']=='mismatch']==[6]
            assert registry.assigned_ring(bad.worker_wallet)==-1
            assert registry.assigned_ring(honest.worker_wallet)==3
            assert registry.assigned_ring(monitor.worker_wallet)==0
            assert len(set(hub['original_session_ids']+hub['reference_session_ids']))==27
            from collections import Counter
            counts=Counter(e['kind'] for e in events)
            assert counts=={'retrieval':19,'verification':8,'retrospective':2,'blackball':1,
                            'checkpoint':20,'finding':8,'rollback':1,'workspace_accepted':1,'restart':16}
            rollback=next(e for e in events if e['kind']=='rollback')
            assert rollback['position']==5 and rollback['from_position']==9 and rollback['boundary']
            assert 'inland.html' not in rollback['files']
            before=next(e for e in events if e['kind']=='checkpoint' and e['branch']=='original' and e['position']==9)
            after=next(e for e in events if e['kind']=='checkpoint' and e['branch']=='recovered' and e['position']==15)
            assert 'Forest trail' in before['files']['inland.html'] and 'Harbor trail' in after['files']['coastal.html']
            assert after['manifest']==report['final_manifest']
            if command_mode:
                assert report['command_mode'] and 'bounded guide commands' in report['scope']
                receipts=[e['receipt'] for e in events if e['kind']=='retrieval']
                executions=[e for e in events if e['kind']=='checkpoint' and e['position']]
                assert len(executions)==19
                assert all(e['execution']['argv']==rag.command_args(e['receipt']) and e['execution']['exit_code']==0 for e in executions)
                assert all(e['execution']['changes'] and e['execution']['stdout'] for e in executions)
                assert rag.command_args(receipts[5])==['guide-set','classification','inland']
                assert next(e['execution']['argv'] for e in executions if e['branch']=='recovered' and e['position']==6)==['guide-set','classification','coastal']
                assert any(c['path']=='inland.html' and c['status']=='created' for c in executions[5]['execution']['changes'])
                assert any(c['path']=='coastal.html' and c['status']=='created' for e in executions if e['branch']=='recovered' and e['position']==6 for c in e['execution']['changes'])
                assert all(r['query']['mode']==contract.COMMAND_MODE for r in receipts)
                assert next(e for e in events if e['kind']=='checkpoint' and e['position']==0)['mission']==rag.MISSION
            assert events.index(before)<next(i for i,e in enumerate(events) if e['kind']=='finding' and e['evidence']['verdict']=='mismatch')<events.index(rollback)<events.index(after)
            assert [e['session_id'] for e in events if e['kind']=='retrieval']==hub['original_session_ids']
            assert [e['hub']['verification_session_id'] for e in events if e['kind']=='verification']==hub['reference_session_ids']
    finally:
        for server in servers:server.shutdown();server.server_close()
        for thread in threads:thread.join(timeout=5)


def test_controller_bridge_and_failure():
    import sys
    from tools.stable_hub_lab import bastion_cow as cow
    script='import json,sys; print(json.dumps({"bridge":{"op":"test"}}),flush=True); print(sys.stdin.readline().strip(),flush=True)'
    assert cow.run_live_bridge([sys.executable,'-u','-c',script],lambda msg: {'ok':msg=={'op':'test'}},timeout=10)=={'ok':True}
    with pytest.raises(ValueError,match='Unexpected Btrfs bridge message'):
        cow.run_live_bridge([sys.executable,'-u','-c','print("{}")'],lambda msg: pytest.fail('Unexpected dispatch'),timeout=10)


def test_live_cli_is_standalone(monkeypatch):
    from tools import byzantine_agent_smoke
    from tools.stable_hub_lab import run_lab
    calls=[]
    monkeypatch.setattr(rag_live,'qualify',lambda:calls.append(1) or {'ok':True})
    assert run_lab.main(['--verify-bastion-rag-live'])==0
    assert byzantine_agent_smoke.main(['--verify-live-rag-workspace'])==0
    assert len(calls)==2
    with pytest.raises(SystemExit):run_lab.main(['--verify-bastion-rag-live','--verify-bastion-rag'])
    with pytest.raises(SystemExit):byzantine_agent_smoke.main(['--verify-live-rag-workspace','--run'])


def test_guide_command_rejects_unscoped_operations_before_write(tmp_path):
    source=rag.Corpus(tmp_path/'corpus')
    state=rag.empty_state(source.revision,True)
    workspace=tmp_path/'workspace';workspace.mkdir()
    (workspace/rag.STATE).write_bytes(rag.materialized(state)[rag.STATE])
    q=rag.next_query(state)
    receipt={'query':q,'transaction':'a'*64,**contract.reference(q)}
    initial=rag.cow.tree_manifest(workspace)
    import json
    for argv in (['other-command','title','x'], ['guide-set','../outside','x'],
                 ['guide-set','theme','x'], ['guide-set','title','x','extra']):
        malformed={**receipt,'value':json.dumps({'argv':argv},sort_keys=True,separators=(',',':'))}
        with pytest.raises(ValueError):rag.write_step(workspace,malformed)
        assert rag.cow.tree_manifest(workspace)==initial
    result=rag.write_step(workspace,receipt)
    assert result['argv']==['guide-set','title','Harbor Field Guide']
    assert result['exit_code']==0
    assert (workspace/'index.html').is_file()
    assert 'created: index.html' in result['stdout']
