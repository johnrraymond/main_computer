"""One evidence authority for both lab verification initiators; no evaluator reads."""
import json
import time
import pytest
from tools import byzantine_agent_checkpoint as cp, byzantine_agent_experiments as exp, byzantine_agent_live as live
from tools.byzantine_agent_smoke import dispatch, evaluator_report
from tools.stable_hub_lab import trust_checkpoints as tc


class Reference:
    def __init__(self):self.calls=0
    def verify(self,query):
        self.calls+=1
        return dict(expected=str(sum(query['operands'])),request_id=f'req_{self.calls:032x}',
                    session_id=f'session_{self.calls}',cluster_id='ring0-smoke-'+'a'*24,
                    model='lab-bounded-addition-v1',charged_credits='10')


def wait(root,c,status,count):
    for _ in range(500):
        m,obs,_,_,n=live.snapshot(root,c)
        if m['status']==status and n==count:return obs
        if m['status']=='INCOMPLETE':pytest.fail(m.get('error'))
        time.sleep(.01)
    pytest.fail(f'Expected {status} at {count}; got {m["status"]} {n}')


@pytest.mark.parametrize('initiator',['user','monitor'])
def test_shared_blackball_after_qualified_mismatch(tmp_path,monkeypatch,initiator):
    source=tmp_path/'captures';root=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',source)
    cid=tc.capture(source,tc.Config(name='blackball-test',workers=4,history=200,hostile=0,verified=0))['checkpoint_id']
    original=tc._read(source,cid)
    (source/'evaluator-only'/(cid+'.json')).unlink()
    config=dict(exp.DEFAULTS,design='checkpoint-review',checkpoint=cid,action='run',rounds=8,
                unfold=True,maliciousResponse=1,minWorkerBridgeCredits='0',maxRing3Price='0.25')
    ref=Reference();manager=live.Campaigns(root,ring0_verifier=ref if initiator=='user' else None,
                                          monitor_verifier=ref if initiator=='monitor' else None)
    try:
        c=manager.start_checkpoint(config)['campaign']
        first=wait(root,c,'WAITING_INPUT',1)['event'];target=first['completion']['account']
        assert first['completion']['answer']!=str(sum(first['checkpoint']['query']['operands']))
        assert not live.checkpoint_blackballs(root,c)
        manager.review_checkpoint(c,1,'local')
        assert live.checkpoint_review(root,c,0)['verdict']=='mismatch'
        assert not live.checkpoint_blackballs(root,c)
        if initiator=='user':
            with pytest.raises(ValueError,match='Monitor unavailable'):manager.monitor_review_checkpoint(c,1)
            review=lambda:manager.review_checkpoint(c,1,'ring0')
        else:
            review=lambda:manager.monitor_review_checkpoint(c,1)
        review();review()
        assert ref.calls==1
        bans=live.checkpoint_blackballs(root,c)
        assert len(bans)==1 and bans[0]['participant']==target and bans[0]['effectiveCount']==1
        assert live.checkpoint_review(root,c,0)['method']=='ring0-live'
        assert evaluator_report(root,c)['activity']['blackballs']==bans
        assert not evaluator_report(root,c)['truthAvailable']
        # A formerly eligible wallet must have remaining responses; all are excluded.
        key=live.lab_key(root,c)
        _,history=cp.economic_population(original,config)
        assert any(cp.participant_alias(key,x['wallet'])==target and x['id']!=first['completion']['case_id'] for x in history)
        manager.advance(c,1,'provisional')
        for step in range(2,9):
            item=wait(root,c,'WAITING_INPUT',step)['event']
            assert item['completion']['account']!=target
            if step==2:
                manager.control(c,'pause');manager.thread.join(5);manager.resume(c)
                assert wait(root,c,'WAITING_INPUT',step)['event']==item
            manager.advance(c,step,'manual')
        wait(root,c,'COMPLETE',8)
        assert live.verify_record(root,c,'r00000')
        assert tc._read(source,cid)==original
        assert not any(b'0x000000000000000000000000000000000000' in p.read_bytes() for p in (root/c).iterdir() if p.is_file())
        # Removing the evidence ledger invalidates deterministic replay.
        with live.journal(root/c) as db:
            db.execute('DELETE FROM checkpoint_blackballs');db.commit()
        assert not live.verify_record(root,c,'r00000')
    finally:manager.close()


def test_matching_reference_never_blackballs(tmp_path,monkeypatch):
    source=tmp_path/'captures';root=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',source)
    cid=tc.capture(source,tc.Config(name='clean',workers=4,history=50,hostile=0,verified=0))['checkpoint_id']
    config=dict(exp.DEFAULTS,design='checkpoint-review',checkpoint=cid,action='run',rounds=1,unfold=True,maliciousResponse=0)
    ref=Reference();manager=live.Campaigns(root,ring0_verifier=ref)
    try:
        c=manager.start_checkpoint(config)['campaign'];wait(root,c,'WAITING_INPUT',1)
        manager.review_checkpoint(c,1,'ring0')
        assert live.checkpoint_review(root,c,0)['verdict']=='match'
        assert not live.checkpoint_blackballs(root,c)
        manager.advance(c,1,'manual');wait(root,c,'COMPLETE',1)
        assert live.verify_record(root,c,'r00000')
    finally:manager.close()
