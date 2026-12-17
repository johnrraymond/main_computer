"""BA06D1/D2 orchestration tests; directory copies are not native CoW evidence."""
import json
import threading

import pytest

from tools.stable_hub_lab import bastion_rag as rag
from test_bastion_cow_lab import DirectoryDouble


@pytest.fixture
def setup(tmp_path):
    root=tmp_path/'fs';root.mkdir()
    provider=rag.Corpus(tmp_path/'corpus');ledger=rag.Ledger(tmp_path/'ledger.sqlite3')
    fs=DirectoryDouble(root)
    return fs,ledger,provider,rag.Agent(fs,ledger,provider,rag.LocalWriter())


def test_full_workload_and_restart_boundaries(tmp_path,monkeypatch):
    # The qualification must never call the D1/D2 manual invalidation shortcut.
    def forbidden(*args,**kwargs):
        pytest.fail("Direct invalidation is not Monitor evidence")
    monkeypatch.setattr(rag.Ledger,"invalidate",forbidden)
    verify=rag.PinnedDocumentVerifier.verify
    thread_names=[]
    def observe(self,query):
        thread_names.append(threading.current_thread().name)
        return verify(self,query)
    monkeypatch.setattr(rag.PinnedDocumentVerifier,"verify",observe)
    root=tmp_path/'fs';root.mkdir()
    report=rag.qualification(DirectoryDouble(root),tmp_path,rag.LocalWriter())
    assert report['ok'] and not report['native_docker_btrfs_qualified']
    assert report['original_committed']==9 and report['restored_position']==5
    assert report['original_route']=='Forest trail' and report['recovered_route']=='Harbor trail'
    assert report['preserved_prefix']==5 and report['corrected_committed']==15
    assert report['retrieval_calls']==19 and report['restart_new_retrieval_calls']==0
    assert report['ledger']=={'requests':19,'invalidated':1,'pending':0}
    assert [c['position'] for c in report['restart_checks']]==list(range(16))
    assert 'coastal.html' in report['final_manifest'] and 'inland.html' not in report['final_manifest']
    monitor=report['monitor'];reviews=monitor['reviews']
    assert not monitor['live_ring0_qualified']
    assert monitor['committed_transactions']==19
    assert [r['ordinal'] for r in reviews]==[3,6,9,12,15,18]
    assert [r['committed_at_finding'] for r in reviews]==[6,9,12,15,18,19]
    assert [r['verdict'] for r in reviews]==['match','mismatch','match','match','match','match']
    assert reviews[1]['transaction']==report['invalidated_transaction']
    assert reviews[1]['original_value']=='inland' and reviews[1]['reference_value']=='coastal'
    assert len(thread_names)==6 and all(n.startswith('ba-monitor-worker') for n in thread_names)
    assert rag.Ledger(tmp_path/'ledger.sqlite3').reviews()==reviews


def test_checkpoint_provenance_and_invalidated_branch(setup):
    fs,ledger,provider,agent=setup
    checkpoints=[agent.initialize('main')]
    for _ in range(9):checkpoints.append(agent.step(checkpoints[-1],'main'))
    path,state=ledger.restore(fs,checkpoints[-1])
    stored=json.loads((path/rag.STATE).read_bytes());bad=state['receipts'][5]['transaction']
    assert stored['execution_position']==9 and stored['pending'] is None
    assert stored['next_query']['key']=='lodging-inland'
    assert bad in stored['dependencies']['inland.html']
    assert bad not in stored['dependencies']['theme.json']
    old=rag.cow.tree_manifest(path);ledger.invalidate(bad)
    with pytest.raises(ValueError,match='invalidated evidence'):agent.step(checkpoints[-1],'main')
    new=agent.step(checkpoints[5],'recovery');branch,state=ledger.restore(fs,new)
    assert 'coastal.html' in rag.cow.tree_manifest(branch)
    assert 'inland.html' not in rag.cow.tree_manifest(branch)
    assert state['receipts'][5]['transaction']!=bad
    assert rag.cow.tree_manifest(path)==old and not ledger.valid(bad)
    assert ledger.head('main')==checkpoints[-1] and ledger.head('recovery')==new


def test_interrupted_write_retains_head_and_reuses_receipt(setup):
    fs,ledger,provider,agent=setup
    checkpoint=agent.initialize('main')
    def broken(path,receipt):
        (path/'partial.txt').write_text('uncommitted')
        raise OSError('interrupted')
    with pytest.raises(OSError,match='interrupted'):
        rag.Agent(fs,ledger,provider,broken).step(checkpoint,'main')
    assert ledger.head('main')==checkpoint and provider.calls==1
    assert ledger.counts()['pending']==0
    retry=rag.Agent(fs,rag.Ledger(ledger.db),provider,rag.LocalWriter()).step(checkpoint,'main')
    path,_=ledger.restore(fs,retry)
    assert 'partial.txt' not in rag.cow.tree_manifest(path) and provider.calls==1


def test_pending_reservation_is_reused(setup,monkeypatch):
    fs,ledger,provider,agent=setup
    start=agent.initialize('main');fetch=provider.fetch;seen=[]
    def broken(query,transaction,attempt):
        seen.append(transaction);raise OSError('lost response')
    monkeypatch.setattr(provider,'fetch',broken)
    with pytest.raises(OSError):agent.step(start,'main')
    assert ledger.head('main')==start and ledger.counts()['pending']==1
    monkeypatch.setattr(provider,'fetch',fetch)
    end=agent.step(start,'main');_,state=ledger.restore(fs,end)
    assert state['receipts'][0]['transaction']==seen[0] and ledger.counts()['pending']==0


def test_snapshot_and_source_divergence_refused(setup):
    fs,ledger,provider,agent=setup
    start=agent.initialize('main');path,_=ledger.restore(fs,start)
    (path/'untracked.txt').write_text('not admitted')
    with pytest.raises(ValueError,match='diverged'):agent.step(start,'main')
    (path/'untracked.txt').unlink()
    (provider.root/'title.json').write_text('{"value":"modified"}')
    with pytest.raises(ValueError,match='revision changed'):agent.step(start,'main')


def test_native_failure_is_not_emulated(tmp_path,monkeypatch):
    def fail(*,rag):
        assert rag
        raise ValueError('Docker unavailable')
    monkeypatch.setattr(rag.cow,'docker_qualify',fail)
    result=rag.qualify(report_root=tmp_path)
    assert not result['ok'] and not result['native_docker_btrfs_qualified']
    assert 'Docker unavailable' in result['error']


def test_cli_entrypoints(monkeypatch):
    from tools.stable_hub_lab import run_lab
    from tools import byzantine_agent_smoke
    calls=[]
    monkeypatch.setattr(rag,'qualify',lambda:calls.append(1) or {'ok':True})
    assert run_lab.main(['--verify-bastion-rag'])==0
    assert byzantine_agent_smoke.main(['--verify-rag-workspace'])==0
    assert len(calls)==2
    with pytest.raises(SystemExit):run_lab.main(['--verify-bastion-rag','--verify-bastion-cow'])
    with pytest.raises(SystemExit):byzantine_agent_smoke.main(['--verify-rag-workspace','--run'])


def test_stale_branch_cannot_overwrite_new_head(setup):
    fs,ledger,provider,agent=setup
    start=agent.initialize('main');head=agent.step(start,'main')
    with pytest.raises(ValueError,match='Branch head changed'):
        agent.step(start,'main')
    assert ledger.head('main')==head
    assert provider.calls==1


def test_invalidation_during_write_blocks_publication(setup):
    fs,ledger,provider,agent=setup
    start=agent.initialize('main')
    def invalidating_writer(path,receipt):
        rag.write_step(path,receipt)
        ledger.invalidate(receipt['transaction'])
    with pytest.raises(ValueError,match='invalidated or inconsistent'):
        rag.Agent(fs,ledger,provider,invalidating_writer).step(start,'main')
    assert ledger.head('main')==start


def test_monitor_requires_pinned_source_and_durable_receipt(setup):
    fs,ledger,provider,agent=setup
    start=agent.initialize('main');end=agent.step(start,'main')
    _,state=ledger.restore(fs,end);receipt=state['receipts'][0]
    verifier=rag.PinnedDocumentVerifier(provider.root,provider.revision)
    reference=verifier.verify(receipt['query'])
    with pytest.raises(ValueError,match='Reference query mismatch'):
        ledger.record_review(receipt,{**reference,'query':{'step':99}},ordinal=1,committed=4)
    with pytest.raises(ValueError,match='durable receipt'):
        ledger.record_review({**receipt,'value':'forged'},reference,ordinal=1,committed=4)
    evidence=ledger.record_review(receipt,reference,ordinal=1,committed=4)
    assert evidence['verdict']=='match' and ledger.valid(receipt['transaction'])
    assert ledger.record_review(receipt,reference,ordinal=1,committed=5)==evidence
    assert len(ledger.reviews())==1
    (provider.root/'title.json').write_text('{"key":"title","value":"modified"}')
    with pytest.raises(ValueError,match='Reference corpus revision changed'):
        verifier.verify(receipt['query'])


def test_sample_delivery_gate_uses_commits_not_fault_labels(setup):
    _,ledger,_,_=setup
    queue=rag.SampledReviewQueue(ledger)
    for n in range(1,6):queue.commit({'sample':n})
    assert list(queue.samples)==[3] and not queue.monitor_queue(detailed=True)[1]
    queue.commit({'sample':6})
    assert [r['response'] for r in queue.monitor_queue(detailed=True)[1]]==[3]
    for n in range(7,10):queue.commit({'sample':n})
    assert [r['response'] for r in queue.monitor_queue(detailed=True)[1]]==[3,6]
