"""Integration test doubles exercise the real campaign journal, not native CoW."""
import json
import os
import shutil
from pathlib import Path

import pytest

from tools import byzantine_agent_live as live
from tools.byzantine_agent_smoke import Host
from tools.stable_hub_lab import agent_workspace as ws
from test_bastion_cow_lab import DirectoryDouble
from test_byzantine_agent_monitor import fixture, Reference, wait


class BastionDouble:
    def __init__(self, root):
        root.mkdir();self.fs=DirectoryDouble(root);self.workspaces={}
    def sync(self,campaign,records):
        if campaign not in self.workspaces:
            self.workspaces[campaign]=ws.Workspace(self.fs,campaign,ws.append_work)
        return self.workspaces[campaign].sync(records)


def test_workspace_rollback_preserves_historical_snapshot_and_prefix(tmp_path):
    fixture=ws.Workspace(DirectoryDouble(tmp_path),'fixture',ws.append_work)
    rows=[dict(response=i,transaction=str(i)*64,value=v) for i,v in enumerate((4,20,7,8),1)]
    first=fixture.sync(rows)
    parent=fixture.checkpoints[-1]
    untouched=fixture.checkpoints[1]
    corrected=[dict(r,value=10) if r['response']==2 else r for r in rows]
    result=fixture.sync(corrected)
    assert result['total']==29 and first['total']==39
    assert result['restore']['beforeResponse']==2 and result['restore']['preservedPrefix']==1
    assert result['restore']['replayedResponses']==[2,3,4]
    assert json.loads((parent/'work.json').read_text())['total']==39
    assert fixture.checkpoints[1]==untouched and result['checkpointCount']==8
    assert fixture.sync(corrected)['rollbacks']==1
    with pytest.raises(ValueError,match='history changed'):fixture.sync(corrected[1:])


def test_campaign_acceptance_then_ring0_recovers_without_evaluator(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch);ref=Reference();b=BastionDouble(tmp_path/'fs')
    m=live.Campaigns(root,ref,monitor_verifier=ref,bastion=b)
    try:
        c=m.start_checkpoint(config)['campaign']
        answers=[]
        for i in range(1,5):
            event=wait(root,c,'WAITING_INPUT',i)['event'];answers.append(event)
            m.advance(c,i,'provisional')
        wait(root,c,'COMPLETE',4)
        state=m.bastion_status();assert state['accepted']==4 and state['checkpointCount']==5
        original=state['total'];bad=answers[2];q=bad['checkpoint']['query']
        expected=sum(q['operands']);assert int(bad['completion']['answer'])!=expected
        m.monitor_review_checkpoint(c,3)
        state=m.bastion_status();assert state['rollbacks']==1 and state['lastRecovery']['beforeResponse']==3
        assert state['total']==original-int(bad['completion']['answer'])+expected
        assert state['lastRecovery']['preservedPrefix']==2
        assert live.checkpoint_blackballs(root,c)[0]['responseStep']==3
        assert live.verify_record(root,c,'r00000')
        # Retrospective checks include prior responses from a now-banned wallet.
        _,pending=m.monitor_queue();assert 3 not in pending
        for step in pending:m.monitor_review_checkpoint(c,step)
        state=m.bastion_status();assert state['pending']==[] and state['state']=='Verified work'
        assert state['total']==sum(sum(e['checkpoint']['query']['operands']) for e in answers)
        assert all('participant' not in r for r in state['assurance'])
        assert json.loads((root/c/'bastion-status.json').read_text())==state
    finally:m.close()


def test_local_mismatch_does_not_replace_work(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch);b=BastionDouble(tmp_path/'fs');m=live.Campaigns(root,Reference(),bastion=b)
    try:
        c=m.start_checkpoint(config)['campaign']
        for i in range(1,4):
            wait(root,c,'WAITING_INPUT',i);m.advance(c,i,'manual')
        wait(root,c,'WAITING_INPUT',4)
        original=m.bastion_status()['total']
        m.review_checkpoint(c,3,'local')
        assert m.bastion_status()['pending']==[3] and m.bastion_status()['total']==original
        assert not live.checkpoint_blackballs(root,c)
        m.review_checkpoint(c,3,'ring0')
        assert m.bastion_status()['rollbacks']==1 and 3 not in m.bastion_status()['pending']
    finally:m.close()


def test_pause_resume_rebuilds_from_durable_records(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch);b=BastionDouble(tmp_path/'fs');m=live.Campaigns(root,Reference(),bastion=b)
    try:
        c=m.start_checkpoint(config)['campaign']
        for i in range(1,4):
            wait(root,c,'WAITING_INPUT',i);m.advance(c,i,'provisional')
        wait(root,c,'WAITING_INPUT',4);m.review_checkpoint(c,3,'ring0')
        expected=m.bastion_status()['workspaceSha256'];m.control(c,'pause');m.thread.join(5)
    finally:m.close()
    replacement=live.Campaigns(root,Reference(),bastion=BastionDouble(tmp_path/'second'))
    try:
        replacement.resume(c);wait(root,c,'WAITING_INPUT',4)
        assert replacement.bastion_status()['workspaceSha256']==expected
        assert live.checkpoint_blackballs(root,c)[0]['responseStep']==3
    finally:replacement.close()


def test_failed_workspace_blocks_progress(tmp_path,monkeypatch):
    root,config=fixture(tmp_path,monkeypatch);b=BastionDouble(tmp_path/'fs');m=live.Campaigns(root,Reference(),bastion=b)
    try:
        c=m.start_checkpoint(config)['campaign'];wait(root,c,'WAITING_INPUT',1)
        def fail(*args):raise ValueError('Btrfs unavailable')
        monkeypatch.setattr(b,'sync',fail)
        with pytest.raises(ValueError,match='Bastion workspace blocked'):m.advance(c,1,'manual')
        assert m.bastion_status()['state']=='Blocked'
        assert m.waiting_count==1
    finally:m.close()


def test_bastion_nav_is_available_only_when_workspace_attached(tmp_path,monkeypatch):
    root,_=fixture(tmp_path,monkeypatch)
    host=Host(root,bastion=BastionDouble(tmp_path/'fs'))
    try:
        html=host.html.decode();assert 'id="ba-bastion-nav" type="button" aria-pressed="false">Bastion' in html
        assert '/api/bastion' in html and 'Refresh' not in host.manager.bastion_status()['state']
    finally:host.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium acceptance')
def test_bastion_navigation_reports_live_rollback(tmp_path,monkeypatch):
    from playwright.sync_api import sync_playwright,expect
    from tools.byzantine_agent_smoke import dispatch,evaluator_report
    root,config=fixture(tmp_path,monkeypatch);host=Host(root,ring0_verifier=Reference(),bastion=BastionDouble(tmp_path/'fs'))
    try:
        c=host.manager.start_checkpoint(config)['campaign']
        for i in range(1,4):
            wait(root,c,'WAITING_INPUT',i);host.manager.advance(c,i,'provisional')
        wait(root,c,'WAITING_INPUT',4)
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page=browser.new_page(viewport={'width':1272,'height':585});errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                def binding(source,path,data):
                    try:
                        if path=='/api/bastion':result=host.manager.bastion_status()
                        elif path=='/api/monitor':result=host.monitor.status() if data['action']=='status' else host.monitor.intelligence()
                        elif path=='/api/lab-evaluator':result=evaluator_report(root,data['campaign'])
                        else:result=dispatch(data['operation'],data['arguments'],root,host.manager)
                        return dict(ok=True,data=result)
                    except Exception as e:return dict(ok=False,data={'error':str(e)})
                page.expose_binding('fixtureDispatch',binding)
                page.set_content(host.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(path,JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                page.get_by_role('button',name='Bastion',exact=True).click()
                expect(page.locator('#ba-bastion')).to_be_visible()
                expect(page.locator('#ba-bastion-summary')).to_contain_text('Accepted responses: 3')
                host.manager.review_checkpoint(c,3,'ring0')
                expect(page.locator('#ba-bastion-recovery')).to_contain_text('Restored before response #3',timeout=12000)
                expect(page.locator('#ba-bastion-assurance')).to_contain_text('Replaced by Ring 0 result')
                page.get_by_role('button',name='Monitor',exact=True).click()
                expect(page.locator('#ba-monitor')).to_be_visible()
                page.get_by_role('button',name='Agent',exact=True).click()
                expect(page.locator('#mcel-workbench')).to_be_visible()
                assert host.manager.waiting_count==4
                assert not errors
            finally:browser.close()
    finally:host.close()
