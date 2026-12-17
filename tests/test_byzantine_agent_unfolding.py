"""Runtime policy edits apply to the next selection, never the committed prefix."""
import json
import time
import pytest
from tools import byzantine_agent_checkpoint as cp, byzantine_agent_experiments as exp, byzantine_agent_live as live
from tools.byzantine_agent_smoke import dispatch, evaluator_report
from tools.stable_hub_lab import trust_checkpoints as tc


def wait(root,c,status,count):
    for _ in range(500):
        m,obs,_,_,n=live.snapshot(root,c)
        if m['status']==status and n==count:return obs
        if m['status']=='INCOMPLETE':pytest.fail(m.get('error'))
        time.sleep(.01)
    pytest.fail(f'Expected {status} at {count}; got {m["status"]} {n}')


def test_dynamic_selection_policy_and_evaluator(tmp_path,monkeypatch):
    source=tmp_path/'captures';root=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',source)
    cid=tc.capture(source,tc.Config(name='mixed-economy',workers=20,history=400,verified=5))['checkpoint_id']
    original=tc._read(source,cid)
    config=dict(exp.DEFAULTS,design='checkpoint-review',checkpoint=cid,action='run',rounds=3,executionMode='interactive',unfold=True,minWorkerBridgeCredits='0',maxRing3Price='0.25',fixtureRing3Price='0.25')
    manager=live.Campaigns(root)
    try:
        c=next(r['detail'] for r in dispatch('configure',config,root,manager) if r['id']=='campaign')
        first=wait(root,c,'WAITING_INPUT',1)['event']
        assert first['checkpoint']['selection']['revision']==0
        assert not (root/c/'checkpoint-observable.json').exists()
        report=evaluator_report(root,c)
        assert report['committed']==1 and report['activity']['selections'][0]['revision']==0
        assert report['activity']['remainingPool']==len(tc.initial_eligible_population(original)[1])-1
        manager.update_policy(c,'0','0.24',0)
        assert wait(root,c,'WAITING_INPUT',1)['event']==first
        with pytest.raises(ValueError,match='Policy changed'):manager.update_policy(c,'0','1',0)
        manager.advance(c,1,'provisional');wait(root,c,'WAITING_POLICY',1)
        report=evaluator_report(root,c);assert report['activity']['remainingEligible']==0
        with pytest.raises(ValueError):manager.update_policy(c,'-1','0.25',1)
        # Pick an observed balance threshold that excludes some of the original pool.
        _,history=tc.initial_eligible_population(original);workers,_=tc.initial_eligible_population(original)
        by_wallet={w['facts']['wallet']:w['facts']['available_credit_wei'] for w in workers}
        minimum=str(max(by_wallet.values())//10**18)
        _,eligible=cp.economic_population(original,dict(config,minWorkerBridgeCredits=minimum))
        expected=next(x for x in eligible if x['id']!=first['completion']['case_id'])
        manager.update_policy(c,minimum,'0.25',1)
        second=wait(root,c,'WAITING_INPUT',2)['event']
        assert second['completion']['case_id']==expected['id']
        assert second['checkpoint']['selection']['revision']==2
        assert live.snapshot(root,c,'r00000',0)[1]['event']==first
        manager.control(c,'pause');manager.thread.join(5);manager.resume(c)
        assert wait(root,c,'WAITING_INPUT',2)['event']==second
        manager.update_policy(c,'0','0.25',2);manager.advance(c,2,'manual')
        third=wait(root,c,'WAITING_INPUT',3)['event']
        assert third['checkpoint']['selection']['revision']==3
        assert len({x['completion']['case_id'] for x in [first,second,third]})==3
        manager.advance(c,3,'manual');wait(root,c,'COMPLETE',3)
        assert live.verify_record(root,c,'r00000')
        assert tc._read(source,cid)==original
        assert all(b'0x000000000000000000000000000000000000' not in p.read_bytes() for p in (root/c).iterdir() if p.is_file())
        assert 'fixture_defect' not in json.dumps(dispatch('inspect',dict(campaign=c,run='',step=0,operation='live'),root,manager))
    finally:manager.close()


def test_initial_no_match_can_be_recovered_without_evaluator(tmp_path,monkeypatch):
    source=tmp_path/'captures';root=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',source)
    cid=tc.capture(source,tc.Config(name='small',workers=5,history=30,verified=0))['checkpoint_id']
    (source/'evaluator-only'/(cid+'.json')).unlink()
    manager=live.Campaigns(root)
    try:
        c=manager.start_checkpoint(dict(exp.DEFAULTS,design='checkpoint-review',checkpoint=cid,action='run',rounds=1,unfold=True,minWorkerBridgeCredits='0',maxRing3Price='0',fixtureRing3Price='0.25'))['campaign']
        wait(root,c,'WAITING_POLICY',0)
        assert not evaluator_report(root,c)['truthAvailable']
        manager.update_policy(c,'0','0.25',0);wait(root,c,'WAITING_INPUT',1)
        manager.advance(c,1,'manual');wait(root,c,'COMPLETE',1)
    finally:manager.close()


@pytest.mark.skipif(__import__('os').environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium acceptance')
def test_live_policy_browser(tmp_path,monkeypatch):
    import shutil
    from playwright.sync_api import sync_playwright,expect
    from tools.byzantine_agent_smoke import Host
    source=tmp_path/'captures';root=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',source)
    tc.capture(source,tc.Config(name='mixed-economy',workers=10,history=100,verified=0))
    host=Host(root)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(15000)
                page.on('dialog',lambda d:d.accept())
                def fixture(source,request):
                    try:
                        if 'campaign' in request:return dict(ok=True,data=evaluator_report(root,request['campaign']))
                        return dict(ok=True,data=dispatch(request['operation'],request['arguments'],root,host.manager))
                    except Exception as exc:return dict(ok=False,data={'error':str(exc)})
                page.expose_binding('fixtureDispatch',fixture)
                page.set_content(host.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                assert page.evaluate('window.__baReady')
                fault_field=page.locator('[name=maliciousResponse]')
                expect(fault_field).to_have_value('3')
                fault_field.fill('0')
                expect(fault_field).to_have_value('0')
                page.get_by_role('button',name='Reset inputs').click()
                expect(fault_field).to_have_value('3')
                page.locator('[name=rounds]').fill('2');page.locator('[name=minWorkerBridgeCredits]').fill('0');page.locator('[name=maliciousResponse]').fill('2')
                page.get_by_role('button',name='Run experiment').click()
                status=page.locator('#mcel-workbench-status');expect(status).to_contain_text('WAITING_INPUT · 1 / 2')
                sidecar=page.locator('#ba-lab-sidecar');expect(sidecar).to_be_visible();expect(sidecar).to_contain_text('Response #1');expect(sidecar).to_contain_text('Forced malicious response #2 · pending')
                page.locator('[name=maximum]').fill('0.24');page.get_by_role('button',name='Apply to next request').click()
                expect(sidecar).to_contain_text('Policy revision 1')
                page.get_by_role('button',name='Provisional',exact=True).click();expect(status).to_contain_text('WAITING_POLICY · 1 / 2')
                page.locator('[name=maximum]').fill('0.25');page.get_by_role('button',name='Apply to next request').click()
                expect(status).to_contain_text('WAITING_INPUT · 2 / 2');expect(sidecar).to_contain_text('Response #2 · policy 2 · Injected defect');expect(sidecar).to_contain_text('Forced malicious response #2 · committed')
                page.screenshot(path='/tmp/r0b3-ui.png') if __import__('os').environ.get('BA_DEBUG_SCREENSHOT') else None
                page.get_by_role('button',name='Manual',exact=True).click();expect(status).to_contain_text('COMPLETE · 2 / 2')
            finally:browser.close()
    finally:host.close()


def test_forced_fault_committed_ordinal_is_private_and_replayable(tmp_path,monkeypatch):
    source=tmp_path/'captures';root=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',source)
    cid=tc.capture(source,tc.Config(name='fault-test',workers=10,history=100,verified=0))['checkpoint_id']
    original=tc._read(source,cid)
    config=dict(exp.DEFAULTS,design='checkpoint-review',checkpoint=cid,action='run',rounds=3,executionMode='interactive',unfold=True,minWorkerBridgeCredits='0',maxRing3Price='0.25',fixtureRing3Price='0.25',maliciousResponse=3)
    manager=live.Campaigns(root)
    try:
        for invalid in (-1,4,True,'3'):
            with pytest.raises(ValueError,match='Malicious response number'):
                manager.start_checkpoint(dict(config,maliciousResponse=invalid))
        with pytest.raises(ValueError,match='unfolding'):
            manager.start_checkpoint(dict(config,unfold=False))
        c=next(r['detail'] for r in dispatch('configure',config,root,manager) if r['id']=='campaign')
        first=wait(root,c,'WAITING_INPUT',1)['event']
        assert 'maliciousResponse' not in exp.load_campaign(root,c)['plan']['config']
        assert evaluator_report(root,c)['activity']['maliciousResponse']==3
        assert not any(x.get('injected') for x in evaluator_report(root,c)['defects'])
        manager.review_checkpoint(c,1,'local')
        manager.advance(c,1,'manual');second=wait(root,c,'WAITING_INPUT',2)['event']
        manager.update_policy(c,'0','0.24',0);manager.advance(c,2,'provisional');wait(root,c,'WAITING_POLICY',2)
        manager.control(c,'pause');manager.thread.join(5);manager.resume(c);wait(root,c,'WAITING_POLICY',2)
        manager.update_policy(c,'0','0.25',1)
        third=wait(root,c,'WAITING_INPUT',3)['event']
        assert third['completion']['answer']==str(sum(third['checkpoint']['query']['operands'])+1)
        for event in (first,second):
            item=next(x for x in original['history'] if x['id']==event['completion']['case_id'])
            assert event['completion']['answer']==item['response']
        assert [x['response'] for x in evaluator_report(root,c)['defects'] if x.get('injected')]==[3]
        assert not live.checkpoint_review(root,c,2)
        rows=dispatch('inspect',dict(campaign=c,run='',step=0,operation='live'),root,manager)
        assert all(word not in json.dumps(rows) for word in ('maliciousResponse','Injected defect','Forced malicious response'))
        assert all(b'maliciousResponse' not in p.read_bytes() for p in (root/c).iterdir() if p.is_file())
        manager.review_checkpoint(c,3,'local')
        assert live.checkpoint_review(root,c,2)['verdict']=='mismatch'
        wait(root,c,'WAITING_INPUT',3)
        manager.advance(c,3,'manual');wait(root,c,'COMPLETE',3)
        assert live.verify_record(root,c,'r00000')
        assert tc._read(source,cid)==original
    finally:manager.close()
