"""Independent monitoring, no evaluator truth, no duplicate dispatch."""
import os
import shutil
import threading
import time
from pathlib import Path

import pytest

from tools import byzantine_agent_checkpoint as cp, byzantine_agent_experiments as exp, byzantine_agent_live as live
from tools.byzantine_agent_monitor import Monitor
from tools.byzantine_agent_smoke import Host, dispatch, evaluator_report
from tools.stable_hub_lab import trust_checkpoints as tc
from test_byzantine_agent_blackball import Reference, wait


def fixture(tmp_path, monkeypatch):
    source=tmp_path/'captures';root=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',source)
    cid=tc.capture(source,tc.Config(name='monitor-test',workers=8,history=200,hostile=0,verified=0))['checkpoint_id']
    (source/'evaluator-only'/(cid+'.json')).unlink()
    config=dict(exp.DEFAULTS,design='checkpoint-review',checkpoint=cid,action='run',rounds=4,
                unfold=True,maliciousResponse=3,minWorkerBridgeCredits='0',maxRing3Price='0.25')
    return root,config


def eventually(predicate, seconds=8):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if predicate():return
        time.sleep(.03)
    pytest.fail('Monitor condition not satisfied')


class Gated(Reference):
    def __init__(self):
        super().__init__();self.entered=threading.Event();self.release=threading.Event()
    def verify(self,query):
        self.entered.set()
        if not self.release.wait(10):raise ValueError('Test release timed out')
        return super().verify(query)


def test_monitor_and_requester_share_authority_and_do_not_block(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch)
    one,two,user=Gated(),Gated(),Reference()
    manager=live.Campaigns(root,user);monitor=Monitor(manager,[one,two])
    try:
        c=manager.start_checkpoint(config)['campaign'];wait(root,c,'WAITING_INPUT',1)
        assert one.entered.wait(5)
        with pytest.raises(ValueError,match='already in progress'):manager.review_checkpoint(c,1,'ring0')
        manager.advance(c,1,'provisional');wait(root,c,'WAITING_INPUT',2)
        assert two.entered.wait(5) # second bank Worker can run before the first completes
        manager.advance(c,2,'manual');third=wait(root,c,'WAITING_INPUT',3)['event']
        # Both monitor Workers are busy; the separate on-demand verifier works.
        manager.review_checkpoint(c,3,'ring0')
        assert user.calls==1
        assert live.checkpoint_blackballs(root,c)[0]['participant']==third['completion']['account']
        monitor.control('pause');one.release.set();two.release.set()
        eventually(lambda:monitor.status()['completed']==2)
        assert monitor.status()['state']=='Paused'
        manager.advance(c,3,'manual');fourth=wait(root,c,'WAITING_INPUT',4)['event']
        assert fourth['completion']['account']!=third['completion']['account']
        monitor.control('configure',1);monitor.control('resume')
        eventually(lambda:live.checkpoint_review(root,c,3) is not None)
        manager.advance(c,4,'manual');wait(root,c,'COMPLETE',4)
        assert live.verify_record(root,c,'r00000')
        assert user.calls==1
    finally:
        one.release.set();two.release.set();monitor.close();manager.close()


def test_monitor_discovers_forced_fault_without_user_verification(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch);ref=Reference();manager=live.Campaigns(root);monitor=Monitor(manager,[ref])
    try:
        c=manager.start_checkpoint(config)['campaign']
        for step in range(1,5):
            wait(root,c,'WAITING_INPUT',step)
            eventually(lambda:live.checkpoint_review(root,c,step-1) is not None)
            if step==3:assert live.checkpoint_blackballs(root,c)[0]['responseStep']==3
            manager.advance(c,step,'provisional')
        wait(root,c,'COMPLETE',4)
        eventually(lambda:monitor.status()['completed']==4)
        assert ref.calls==4
        assert live.verify_record(root,c,'r00000')
    finally:monitor.close();manager.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium acceptance')
def test_monitor_navigation_and_continuous_work(tmp_path,monkeypatch):
    from playwright.sync_api import sync_playwright,expect
    root,config=fixture(tmp_path,monkeypatch);ref=Gated();host=Host(root,ring0_verifier=Reference(),monitor_verifiers=[ref])
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page=browser.new_page(viewport={'width':1272,'height':585});errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.on("dialog",lambda d:d.accept())
                def binding(source,path,data):
                    try:
                        if path=='/api/monitor':result=host.monitor.status() if data['action']=='status' else host.monitor.intelligence() if data['action']=='intelligence' else host.monitor.control(data['action'],data.get('concurrency'))
                        elif path=='/api/lab-evaluator':result=evaluator_report(root,data['campaign'])
                        else:result=dispatch(data['operation'],data['arguments'],root,host.manager)
                        return dict(ok=True,data=result)
                    except Exception as e:return dict(ok=False,data={'error':str(e)})
                page.expose_binding('fixtureDispatch',binding)
                page.set_content(host.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(path,JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                assert page.evaluate('window.__baReady')
                page.locator('[name=minWorkerBridgeCredits]').fill('0')
                page.get_by_role('button',name='Run experiment').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 1 / 40',timeout=12000)
                page.get_by_role('button',name='Monitor',exact=True).click()
                expect(page.locator('#ba-monitor')).to_be_visible()
                expect(page.locator('#ba-monitor-state')).to_contain_text('Monitoring')
                expect(page.locator('#ba-monitor-active')).to_contain_text('response #1')
                ref.release.set()
                expect(page.locator('#ba-monitor-history')).to_contain_text('response #1',timeout=12000)
                page.get_by_role('button',name='Pause monitoring').click()
                expect(page.locator('#ba-monitor-state')).to_contain_text('Paused')
                page.get_by_role('button',name='Agent',exact=True).click()
                expect(page.locator('#mcel-workbench')).to_be_visible()
                expect(page.get_by_role('button',name='Provisional',exact=True)).to_be_visible()
                page.get_by_role('button',name='Provisional',exact=True).click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 2 / 40',timeout=12000)
                page.locator('.mi-response-suspicion').click()
                expect(page.locator('.mi-suspicion-status')).to_contain_text('Transaction reported',timeout=12000)
                assert 'worker-' not in page.locator('[data-information-id=answer]').inner_text()
                page.get_by_role('button',name='Monitor',exact=True).click()
                expect(page.locator('#ba-monitor-reporter')).to_contain_text('1 distinct flags',timeout=12000)
                expect(page.locator('#ba-monitor-transactions')).to_contain_text('Yes')
                expect(page.locator('#ba-monitor-wallets')).to_contain_text('0x')
                page.get_by_role('button',name='Agent',exact=True).click()
                expect(page.locator('#ba-monitor-wallets')).to_be_empty()
                expect(page.get_by_role('button',name='Provisional',exact=True)).to_be_visible()
                assert ref.calls==1
                assert not errors
            finally:browser.close()
    finally:ref.release.set();host.close()


def test_suspicion_prioritizes_without_advancing_or_verifying(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch);ref=Reference();manager=live.Campaigns(root,ref)
    monitor=Monitor(manager,[ref]);monitor.control('pause')
    try:
        c=manager.start_checkpoint(config)['campaign']
        for step in range(1,4):
            wait(root,c,'WAITING_INPUT',step);manager.advance(c,step,'provisional')
        wait(root,c,'WAITING_INPUT',4)
        before=live.checkpoint_decisions(root,c,3)
        dispatch('advance',dict(campaign=c,expectedCommitted=3,decision='suspect-response'),root,manager)
        dispatch('advance',dict(campaign=c,expectedCommitted=3,decision='suspect-response'),root,manager)
        assert live.checkpoint_decisions(root,c,3)==before
        assert live.checkpoint_blackballs(root,c)==[] and ref.calls==0
        assert live.checkpoint_suspicions(root,c)[0]=={3}
        assert not live.checkpoint_suspicions(root,c)[1]
        assert manager.monitor_queue(detailed=True)[1][0]==dict(response=3,reason='Reported response')
        with pytest.raises(ValueError,match='not committed'):manager.report_suspicion(c,5,'both')
        assert wait(root,c,'WAITING_INPUT',4)
        monitor.control('resume')
        eventually(lambda:monitor.status()['completed']>=1)
        assert monitor.status()['recent'][-1]['response']==3
        assert monitor.status()['recent'][-1]['reason']=='Reported response'
        assert live.checkpoint_blackballs(root,c)[0]['responseStep']==3
        manager.advance(c,4,'manual');wait(root,c,'COMPLETE',4)
        assert live.verify_record(root,c,'r00000')
    finally:monitor.close();manager.close()


def test_worker_suspicion_persists_and_prioritizes_unreviewed_work(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch);manager=live.Campaigns(root)
    try:
        c=manager.start_checkpoint(config)['campaign']
        wait(root,c,'WAITING_INPUT',1);manager.advance(c,1,'manual')
        second=wait(root,c,'WAITING_INPUT',2)['event']
        manager.report_suspicion(c,2,'worker')
        assert live.checkpoint_suspicions(root,c)==(set(),{second['completion']['account']})
        queue=manager.monitor_queue(detailed=True)[1]
        assert any(x==dict(response=2,reason='Reported Worker') for x in queue)
        assert queue[0]['reason']=='Reported Worker'
        manager.control(c,'pause');manager.thread.join(5)
        manager.resume(c);wait(root,c,'WAITING_INPUT',2)
        assert manager.monitor_queue(detailed=True)[1]==queue
    finally:manager.close()


def test_monitor_intelligence_transaction_scores_and_identity_boundary(tmp_path,monkeypatch):
    import json
    from fractions import Fraction
    from tools.byzantine_agent_smoke import observation_rows
    root,config=fixture(tmp_path,monkeypatch);ref=Reference();manager=live.Campaigns(root,ref)
    monitor=Monitor(manager,[ref]);monitor.control('pause')
    try:
        c=manager.start_checkpoint(config)['campaign']
        for step in (1,2,3):
            event=wait(root,c,'WAITING_INPUT',step)['event']
            manager.report_suspicion(c,step,'response');manager.report_suspicion(c,step,'response')
            assert event['completion']['account'] not in json.dumps(observation_rows(event,0))
            if step<3:manager.advance(c,step,'manual')
        before=monitor.intelligence()
        assert before['reporter']['flags']==3 and before['reporter']['unresolved']==3
        assert before['reporter']['effectiveness']=='0'
        assert all(t['verdict']=='unresolved' for t in before['transactions'])
        assert all(t['wallet'].startswith('0x') for t in before['transactions'])
        assert 'transactions' not in monitor.status() and 'workers' in monitor.status()
        manager.review_checkpoint(c,1,'ring0');manager.monitor_review_checkpoint(c,3,verifier=ref)
        after=monitor.intelligence();reporter=after['reporter']
        assert reporter['confirmedDefects']==1 and reporter['verifiedMatches']==1 and reporter['unresolved']==1
        assert reporter['effectiveness']=='1/3'
        assert sum(Fraction(w['valueAdded']) for w in after['workers'])==Fraction(1,3)
        target=after['transactions'][2]['wallet']
        assert next(w for w in after['workers'] if w['wallet']==target)['blackballed']
        assert after['transactions'][2]['initiator']=='monitor'
        with pytest.raises(ValueError,match='blackballed|already verified'):manager.report_suspicion(c,3,'response')
        with pytest.raises(ValueError,match='Unknown|Invalid|decision'):dispatch('advance',dict(campaign=c,expectedCommitted=2,decision='suspect-worker'),root,manager)
    finally:monitor.close();manager.close()


# --- Deterministic fake-manager exercise (no live AI, no Hub) ---
class FakeManager:
    """Queue source for Monitor's bounded lab adapter seam.

    Reviewed items leave the queue, as they do when a real review lands;
    failed/skipped items stay queued so retry exclusion is observable.
    """
    root = None

    def __init__(self, queue):
        self.queue = list(queue)
        self.lock = threading.Lock()

    def monitor_queue(self, detailed=True):
        with self.lock:
            return 'campaign', list(self.queue)

    def remove(self, response):
        with self.lock:
            self.queue = [x for x in self.queue if x['response'] != response]


def test_dispatch_order_reserves_one_in_four_for_routine():
    queue = [dict(response=1, reason='Reported response'),
             dict(response=2, reason='Reported response'),
             dict(response=3, reason='Reported Worker'),
             dict(response=4, reason='Reported response'),
             dict(response=5, reason='Routine')]
    manager = FakeManager(queue)
    dispatched = []

    def review(campaign, step, verifier):
        dispatched.append(step)
        manager.remove(step)
        return dict(verdict='match', hub=dict(charged_credits='0.25'))

    monitor = Monitor(manager, [object()], review=review)
    try:
        eventually(lambda: monitor.status()['completed'] == 5)
        assert dispatched == [1, 2, 3, 5, 4]
        status = monitor.status()
        assert status['failed'] == 0 and status['skipped'] == 0
        assert status['sequence'] == 5 and status['state'] == 'Idle'
        assert sorted(e['response'] for e in status['recent']) == [1, 2, 3, 4, 5]
        assert all(e['charge'] == '0.25' for e in status['recent'])
    finally:
        monitor.close()


def test_configure_bounds_pause_resume_and_unavailable_bank():
    manager = FakeManager([])
    monitor = Monitor(manager, [object(), object()],
                      review=lambda campaign, step, verifier: dict(verdict='match'))
    try:
        for bad in (0, 3, -1, True, '1', 1.5, None):
            with pytest.raises(ValueError, match='Concurrency'):
                monitor.control('configure', bad)
        with pytest.raises(ValueError, match='Unknown Monitor operation'):
            monitor.control('explode')
        assert monitor.control('configure', 2)['concurrency'] == 2
        assert monitor.control('configure', 1)['concurrency'] == 1
        assert monitor.control('pause')['state'] == 'Paused'
        assert monitor.control('resume')['state'] == 'Idle'
    finally:
        monitor.close()
    empty = Monitor(manager, [], review=lambda campaign, step, verifier: None)
    try:
        assert empty.status()['state'] == 'Unavailable'
        with pytest.raises(ValueError, match='--ring0-worker'):
            empty.control('resume')
    finally:
        empty.close()


def test_failed_review_waits_for_resume_before_retry():
    manager = FakeManager([dict(response=1, reason='Reported response')])
    calls = []

    def review(campaign, step, verifier):
        calls.append(step)
        if len(calls) == 1:
            raise ValueError('review exploded')
        manager.remove(step)
        return dict(verdict='match', hub=dict(charged_credits='0.25'))

    monitor = Monitor(manager, [object()], review=review)
    try:
        eventually(lambda: monitor.status()['failed'] == 1)
        time.sleep(.7)  # several poll cycles: no hot retry while running
        assert calls == [1]
        status = monitor.status()
        assert status['completed'] == 0 and status['error'] == 'review exploded'
        assert status['recent'][-1]['verdict'] == 'not completed'
        monitor.control('pause')
        monitor.control('resume')
        eventually(lambda: monitor.status()['completed'] == 1)
        assert calls == [1, 1]
    finally:
        monitor.close()


def test_none_receipt_is_skipped_once_not_spun():
    manager = FakeManager([dict(response=1, reason='Reported response')])
    calls = []

    def review(campaign, step, verifier):
        calls.append(step)
        return None  # origin was not the monitor / adapter returned nothing

    monitor = Monitor(manager, [object()], review=review)
    try:
        eventually(lambda: monitor.status()['skipped'] == 1)
        time.sleep(.7)  # several poll cycles: excluded, not redispatched
        assert calls == [1]
        status = monitor.status()
        assert status['completed'] == 0 and status['failed'] == 0
        assert status['sequence'] == 1
        assert status['recent'][-1]['verdict'] == 'skipped'
        monitor.control('pause')
        monitor.control('resume')
        eventually(lambda: monitor.status()['skipped'] == 2)
        assert calls == [1, 1]  # bounded: once per resume cycle
    finally:
        monitor.close()


@pytest.mark.parametrize('concurrency', [4, 8])
def test_concurrency_burst_accounting_and_verdict_recording(concurrency):
    queue = ([dict(response=i, reason='Reported response') for i in range(1, 13)]
             + [dict(response=i, reason='Routine') for i in range(13, 17)])
    manager = FakeManager(queue)
    dispatched = []
    lock = threading.Lock()

    def review(campaign, step, verifier):
        with lock:
            dispatched.append(step)
        time.sleep(.005 * ((step * 7) % 5))  # out-of-order completion
        manager.remove(step)
        return dict(verdict='match', hub=dict(charged_credits='0.25'))

    # Bank size is the initial concurrency limit, as in the CLI enrollment.
    monitor = Monitor(manager, [object()] * concurrency, review=review)
    try:
        eventually(lambda: monitor.status()['completed'] == 16)
        # Selection happens under the dispatch lock, so order is the same
        # burst-rule sequence at any concurrency; completion order is not
        # asserted, only that every verdict was recorded exactly once.
        assert dispatched == [1, 2, 3, 13, 4, 5, 6, 14,
                              7, 8, 9, 15, 10, 11, 12, 16]
        status = monitor.status()
        assert status['failed'] == 0 and status['skipped'] == 0
        assert status['sequence'] == 16
        assert sorted(e['response'] for e in status['recent']) == list(range(1, 17))
        assert monitor.priority_burst == 0
    finally:
        monitor.close()
