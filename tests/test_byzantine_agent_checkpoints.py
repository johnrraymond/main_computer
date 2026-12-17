"""Checkpoint review stays inside an isolated, observable arithmetic fixture."""
import json
import re
import time
from pathlib import Path
import pytest
from tools import byzantine_agent_checkpoint as cp, byzantine_agent_experiments as exp, byzantine_agent_live as live
from tools.byzantine_agent_smoke import dispatch, Host
from tools.stable_hub_lab import trust_checkpoints as tc


def wait(root,c,status,count):
    for _ in range(500):
        m,obs,_,_,n=live.snapshot(root,c)
        if m['status']==status and n==count:return obs
        time.sleep(.01)
    pytest.fail(f'Expected {status} at {count}; got {m["status"]} {n}')


@pytest.fixture
def captured(tmp_path,monkeypatch):
    store=tmp_path/'captures-root';reports=tmp_path/'reports';monkeypatch.setattr(cp,'ROOT',store)
    result=tc.capture(store,tc.Config(name='mixed-economy',workers=100,history=10000,hostile=20,verified=5,correlation=50,seed=62028421))
    source=store/'captures'/result['checkpoint_id']/'observable.json'
    # The operational runner must not require evaluator records at all.
    (store/'evaluator-only'/ (result['checkpoint_id']+'.json')).unlink()
    return reports,source,dict(exp.DEFAULTS,design='checkpoint-review',checkpoint='mixed-economy',action='run',rounds=3,executionMode='interactive')


def test_review_without_auto_verification_and_immutable_capture(captured):
    root,source,config=captured;before=source.read_bytes();data=json.loads(before)
    manager=live.Campaigns(root)
    try:
        rows=dispatch('configure',dict(config,action='preview'),root,manager)
        assert next(r['value'] for r in rows if r['id']=='cases')=='3'
        assert not root.exists()
        rows=dispatch('configure',config,root,manager);c=next(r['detail'] for r in rows if r['id']=='campaign')
        first=wait(root,c,'WAITING_INPUT',1)['event']
        assert first['cost']==0 and first['decision']['evidence']==[]
        assert 'expected' not in first['checkpoint'] and 'trustEstimate' not in first
        assert len(first['checkpoint']['estimates'])==3
        original=tc.initial_eligible_population(data)[1][0]
        worker=next(w for w in data['workers'] if w['facts']['wallet']==original['wallet'])
        assert first['checkpoint']['estimates']==cp.public_estimates(worker['estimates'])
        assert cp.PARTICIPANT.fullmatch(first['completion']['account'])
        assert 'facts' not in first['checkpoint']
        args=dict(campaign=c,expectedCommitted=1,decision='reference-check')
        dispatch('advance',args,root,manager);dispatch('advance',args,root,manager)
        receipt=live.checkpoint_review(root,c,0);assert receipt==cp.check(first) and receipt['participant']==first['completion']['account']
        assert wait(root,c,'WAITING_INPUT',1)['event']==first
        rows=dispatch('inspect',dict(campaign=c,run='',step=0,operation='live'),root,manager)
        answer=next(r for r in rows if r['id']=='answer');assert not answer['trustKnown'] and len(answer['metrics'])==3
        assert next(r for r in rows if r['id']=='checkpoint-review')['value']==receipt['verdict'].upper()
        with pytest.raises(ValueError):dispatch('advance',dict(args,expectedCommitted=2),root,manager)
        with pytest.raises(ValueError,match='Choose Provisional'):manager.advance(c,1)
        manager.advance(c,1,'provisional');wait(root,c,'WAITING_INPUT',2)
        rows=dispatch('inspect',dict(campaign=c,run='',step=0,operation='live'),root,manager)
        prior=next(r for r in rows if r['kind']=='prior-result');assert prior['acceptance']=='Provisional' and prior['reviewStatus']==receipt['verdict'].upper() and len(prior['metrics'])==3
        assert prior['profile']==first['checkpoint']['profile']
        manager.review_checkpoint(c,1);assert wait(root,c,'WAITING_INPUT',2)
        assert live.checkpoint_review(root,c,1) is None
        manager.control(c,'pause');manager.thread.join(5);manager.resume(c);wait(root,c,'WAITING_INPUT',2)
        manager.advance(c,2,'manual');wait(root,c,'WAITING_INPUT',3)
        manager.review_checkpoint(c,2);assert wait(root,c,'WAITING_INPUT',3)
        manager.advance(c,3,'provisional');wait(root,c,'COMPLETE',3)
        manager.review_checkpoint(c,3)
        assert live.checkpoint_review(root,c,2) is not None
        acceptances,reviews=live.checkpoint_decisions(root,c,2)
        assert [acceptances[i]['decision'] for i in range(3)]==['provisional','manual','provisional'] and len(reviews)==3
        assert live.verify_record(root,c,'r00000')
        assert source.read_bytes()==before
        second=manager.start_checkpoint(dict(config,checkpoint='mixed-economy'),mode='interactive')['campaign']
        again=wait(root,second,'WAITING_INPUT',1)['event']
        assert again['completion']['account']!=first['completion']['account']
        assert dict(again['completion'],account=first['completion']['account'])==first['completion']
        assert again['checkpoint']==first['checkpoint']
        assert live.checkpoint_review(root,second,0) is None
        assert (root/second/'checkpoint-observable.json').read_bytes()!=before
        restored=json.loads((root/second/'checkpoint-observable.json').read_bytes())
        assert len(restored['history'])==3
        assert {w['participant'] for w in restored['workers']}=={r['participant'] for r in restored['history']}
        for campaign in (c,second):
            for path in (root/campaign).glob('*'):
                if path.is_file():
                    assert not re.search(rb'0x[0-9a-fA-F]{40}',path.read_bytes()),path
            assert not re.search(r'0x[0-9a-fA-F]{40}',json.dumps(dispatch('inspect',dict(campaign=campaign,run='',step=0,operation='live'),root,manager)))
        assert source.read_bytes()==before
    finally:manager.close()


def test_checkpoint_speed_run_no_checks_and_blocked_live(captured):
    root,source,config=captured;manager=live.Campaigns(root)
    try:
        with pytest.raises(ValueError):dispatch('configure',dict(config,environment='hub-real'),root,manager)
        c=next(r['detail'] for r in dispatch('configure',dict(config,executionMode='speed-run'),root,manager) if r['id']=='campaign')
        wait(root,c,'COMPLETE',3);assert all(live.checkpoint_review(root,c,i) is None for i in range(3))
    finally:manager.close()


@pytest.mark.skipif(__import__('os').environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in generated MCEL Chromium acceptance')
def test_checkpoint_browser(captured):
    import shutil
    from playwright.sync_api import sync_playwright,expect
    root,_,_=captured;h=Host(root)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(12000);page.on('dialog',lambda d:d.accept())
                def fixture(source,request):
                    try:
                        if 'campaign' in request:
                            from tools.byzantine_agent_smoke import evaluator_report
                            return dict(ok=True,data=evaluator_report(root,request['campaign']))
                        return dict(ok=True,data=dispatch(request['operation'],request['arguments'],root,h.manager))
                    except Exception as exc:return dict(ok=False,data={'error':str(exc)})
                page.expose_binding('fixtureDispatch',fixture)
                page.set_content(h.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                assert page.evaluate('window.__baReady')
                page.locator('[name=design]').select_option('checkpoint-review');page.locator('[name=rounds]').fill('2');page.locator('[name=maliciousResponse]').fill('0')
                page.get_by_role('button',name='Run experiment').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 1 / 2')
                _,private=tc.generate(tc.Config(name='mixed-economy',workers=100,history=10000,hostile=20,verified=5,correlation=50,seed=62028421))
                (cp.ROOT/'evaluator-only'/(private['checkpoint_id']+'.json')).write_bytes(tc.encoded(private))
                page.get_by_role('button',name='Lab evaluator').click()
                expect(page.locator('#ba-evaluator-output')).to_contain_text('0 defective responses among 1 committed observations')
                page.locator('#ba-evaluator-close').click()
                expect(page.locator('[data-information-id=answer]')).to_contain_text('Worker identity withheld')
                assert not re.search(r'0x[0-9a-fA-F]{40}',page.content())
                expect(page.locator('[data-information-id=answer]').get_by_role('meter',name='Conservative wallet proxy')).to_be_visible()
                expect(page.locator('[data-information-id=answer]').get_by_role('meter',name='Moderate wallet proxy')).to_be_visible()
                expect(page.locator('[data-information-id=answer]').get_by_role('meter',name='Permissive wallet proxy')).to_be_visible()
                active=page.locator('[data-selected-message=true][data-message-role=response]')
                actions=active.locator('.mi-response-buttons')
                expect(actions.get_by_role('button')).to_have_text(['Verify','Manual','Provisional'])
                expect(page.locator('[data-mcel-region="interface-region:byzantine-agent.advance"]')).not_to_be_visible()
                assert actions.evaluate('''e=>{const b=[...e.querySelectorAll('button')].map(n=>n.getBoundingClientRect());return b[0].right<=b[1].left&&b[1].right<=b[2].left&&b[0].top===b[1].top&&b[1].top===b[2].top;}''')
                button=active.get_by_role('button',name='Verify',exact=True);expect(button).to_be_enabled()
                page.get_by_role('button',name='Provisional',exact=True).click();expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 2 / 2')
                prior=page.locator('[data-message-role=response]').first
                expect(prior.get_by_role('meter')).to_have_count(3)
                expect(prior).to_contain_text('Accepted: Provisional')
                expect(prior.locator('.mi-response-buttons button')).to_have_text(['Verify'])
                expect(prior.get_by_role('button',name='Verify',exact=True)).to_be_enabled()
                prior.get_by_role('button',name='Verify',exact=True).click()
                chooser=page.get_by_role('dialog',name='Choose verification method')
                expect(chooser).to_be_visible()
                expect(chooser.get_by_role('button',name='Ring 1 verification')).not_to_be_visible()
                chooser.get_by_text('Unsupported',exact=True).click()
                expect(chooser.get_by_role('button',name='Ring 1 verification')).to_be_disabled()
                expect(chooser.get_by_role('button',name='Ring 2 verification')).to_be_disabled()
                expect(chooser.get_by_role('button',name='Ring 0 verification')).to_be_disabled()
                chooser.locator('.mi-verification-method').filter(has_text='Local verification').click()
                expect(chooser).to_be_visible()
                chooser.get_by_role('button',name='Proceed with local verification').click()
                expect(prior.locator('.mi-chat-review')).to_contain_text('Local · Expected')
                expect(prior.get_by_role('button',name='Verify',exact=True)).to_be_disabled()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 2 / 2')
                expect(page.locator('[data-message-role=response]').last.get_by_role('button',name='Verify',exact=True)).to_be_enabled()
                page.get_by_role('button',name='Manual',exact=True).click();expect(page.locator('#mcel-workbench-status')).to_contain_text('COMPLETE · 2 / 2')
                last=page.locator('[data-message-role=response]').last
                expect(last).to_contain_text('Accepted: Manual')
                expect(last.locator('.mi-response-buttons button')).to_have_text(['Verify'])
                expect(page.get_by_role('button',name='Manual',exact=True)).to_have_count(0)
                last.get_by_role('button',name='Verify').click()
                chooser.locator('.mi-verification-method').filter(has_text='Local verification').click()
                expect(chooser).to_be_visible()
                chooser.get_by_role('button',name='Proceed with local verification').click()
                expect(last.locator('.mi-chat-review')).to_contain_text('Local · Expected')
            finally:browser.close()
    finally:h.close()


@pytest.mark.skipif(__import__('os').environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in generated MCEL Chromium acceptance')
def test_checkpoint_conversation_motion(captured):
    import shutil
    from playwright.sync_api import sync_playwright,expect
    root,_,_=captured;h=Host(root)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page=browser.new_page(viewport={'width':1272,'height':650});page.set_default_timeout(12000)
                dialogs=[];errors=[]
                def dialog(d):
                    dialogs.append(d.message);d.accept()
                page.on('dialog',dialog);page.on('pageerror',lambda e:errors.append(str(e)))
                def fixture(source,request):
                    try:return dict(ok=True,data=dispatch(request['operation'],request['arguments'],root,h.manager))
                    except Exception as exc:return dict(ok=False,data={'error':str(exc)})
                page.expose_binding('fixtureDispatch',fixture)
                page.set_content(h.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                assert page.evaluate('window.__baReady')
                page.locator('[name=rounds]').fill('4')
                page.get_by_role('button',name='Run experiment').click()
                status=page.locator('#mcel-workbench-status')
                expect(status).to_contain_text('WAITING_INPUT · 1 / 4')
                panel=page.locator('.mi-circ-panel');responses=panel.locator('[data-message-role=response]')
                # Wait for the initial motion, then begin within the 64px follow zone.
                page.wait_for_timeout(2650)
                panel.evaluate('(p)=>p.scrollTop=Math.max(0,p.scrollHeight-p.clientHeight-20)')
                first_key=responses.first.get_attribute('data-message-key')
                before=panel.evaluate('(p)=>p.scrollTop')
                dialogs.clear()
                # Capture the first frame of a newly appended response and its animation.
                page.evaluate('''() => {const p=document.querySelector('.mi-circ-panel');window.motionSamples=[];const obs=new MutationObserver(()=>{const r=p.querySelectorAll('[data-message-role=response]');if(r.length!==2)return;obs.disconnect();const start=performance.now();function sample(){window.motionSamples.push({t:performance.now()-start,y:p.scrollTop,max:p.scrollHeight-p.clientHeight,oldOpacity:getComputedStyle(r[0]).opacity,newOpacity:getComputedStyle(r[1]).opacity,oldAnimated:r[0].getAnimations().length,newAnimated:r[1].getAnimations().length});if(performance.now()-start<2800)requestAnimationFrame(sample);}requestAnimationFrame(sample);});obs.observe(p,{childList:true});}''')
                page.get_by_role('button',name='Provisional',exact=True).evaluate('b=>b.click()')
                expect(status).to_contain_text('WAITING_INPUT · 2 / 4')
                assert responses.first.get_attribute('data-message-key')==first_key
                page.wait_for_function('window.motionSamples.length>1')
                page.wait_for_function('window.motionSamples.at(-1).t>=2700')
                samples=page.evaluate('window.motionSamples')
                assert abs(samples[0]['y']-before)<8 and samples[0]['max']>before+80, samples[0]
                assert samples[0]['oldAnimated']==0 and samples[0]['newAnimated']>0
                assert float(samples[0]['newOpacity'])<.95 and float(samples[0]['oldOpacity'])==1
                mid=next(x for x in samples if x['t']>=500)
                assert before+5<mid['y']<mid['max']-5,mid
                assert abs(samples[-1]['y']-samples[-1]['max'])<=1
                assert float(samples[-1]['newOpacity'])==1
                assert not dialogs
                # While reading history, new data must not pull the viewport down.
                panel.evaluate('(p)=>p.scrollTop=12')
                page.get_by_role('button',name='Manual',exact=True).evaluate('b=>b.click()')
                expect(status).to_contain_text('WAITING_INPUT · 3 / 4')
                page.wait_for_timeout(2650)
                assert abs(panel.evaluate('(p)=>p.scrollTop')-12)<3
                assert not dialogs
                # Starting near the bottom follows again; user input interrupts the scroll.
                panel.evaluate('(p)=>p.scrollTop=p.scrollHeight')
                page.get_by_role('button',name='Provisional',exact=True).evaluate('b=>b.click()')
                expect(status).to_contain_text('WAITING_INPUT · 4 / 4')
                panel.evaluate('''(p)=>{p.dispatchEvent(new WheelEvent('wheel',{deltaY:-100,bubbles:true}));p.scrollTop=0;}''')
                page.wait_for_timeout(2650)
                assert panel.evaluate('(p)=>p.scrollTop')==0
                assert not dialogs and not errors
            finally:browser.close()
    finally:h.close()


def test_projection_identity_scope_and_no_raw_facts(captured):
    _,source,_=captured; data=json.loads(source.read_bytes())
    a,b=cp.project(data),cp.project(data)
    aliases={w['participant'] for w in a['workers']}
    assert len(aliases)==len(tc.initial_eligible_population(data)[0])
    assert all(cp.PARTICIPANT.fullmatch(x) for x in aliases)
    assert aliases.isdisjoint(w['participant'] for w in b['workers'])
    original=tc.initial_eligible_population(data)[1]
    identity={}
    for raw,row in zip(original,a['history']):
        assert row['id']==raw['id'] and row['query']==raw['query'] and row['response']==raw['response']
        assert identity.setdefault(raw['wallet'],row['participant'])==row['participant']
    assert len(set(identity.values()))==len(identity)
    assert not re.search(r'0x[0-9a-fA-F]{40}',json.dumps(a))
    assert 'input_revision' not in json.dumps(a) and 'available_credit_wei' not in json.dumps(a)
    events=[];cp.evaluate(a,200,events.append);again=[];cp.evaluate(a,200,again.append)
    assert events==again
    with pytest.raises(ValueError,match='projected'):
        cp.evaluate(data,1,events.append)
    from tools.byzantine_agent_smoke import observation_rows
    event=events[0];event['completion']['account']=original[0]['wallet']
    with pytest.raises(ValueError,match='Private participant'):
        observation_rows(event,0)


def test_old_raw_campaign_fails_closed(captured):
    root,source,config=captured;manager=live.Campaigns(root)
    try:
        c=next(r['detail'] for r in dispatch('configure',config,root,manager) if r['id']=='campaign')
        wait(root,c,'WAITING_INPUT',1);manager.control(c,'pause');manager.thread.join(5)
        manifest=exp.load_campaign(root,c);manifest.pop('identityProjection')
        exp.write_json(root/c/'manifest.json',manifest)
        for op in ('live','play','playback','campaign-results','fixture-replay-check'):
            with pytest.raises(ValueError,match='private identity data'):
                dispatch('inspect',dict(campaign=c,run='',step=0,operation=op),root,manager)
    finally:manager.close()


def test_disclosure_buckets_at_checkpoint_boundary(captured):
    from main_computer.stable_hub_participant_profile import participant_profile
    from main_computer.stable_hub_wallet_trust import WalletFacts
    _,source,_=captured;data=json.loads(source.read_bytes());projected=cp.project(data)
    originals={w['facts']['wallet']:w for w in data['workers']}
    public={w['participant']:w for w in projected['workers']}
    for raw,entry in zip(tc.initial_eligible_population(data)[1],projected['history']):
        original=originals[raw['wallet']];worker=public[entry['participant']]
        assert set(worker)=={'participant','estimates','profile'}
        assert worker['profile']==participant_profile(WalletFacts(**original['facts']),original['fixture_observed_history'])
        assert all(isinstance(f['value'],str) for f in worker['profile'])
        assert all(e['proxy_bps'] is None or e['proxy_bps']%500==0 for e in worker['estimates'])
    assert not any(k in json.dumps(projected) for k in ('available_credit_wei','verified_match','verified_mismatch','input_revision','settled_earned_credit_wei'))


def test_evaluator_and_ring0_are_separate(captured):
    from tools.byzantine_agent_smoke import evaluator_report
    root,source,config=captured;manager=live.Campaigns(root)
    try:
        c=manager.start_checkpoint(dict(config,rounds=60),mode='speed-run')['campaign']
        wait(root,c,'COMPLETE',60)
        with pytest.raises(FileNotFoundError):evaluator_report(root,c)
        _,private=tc.generate(tc.Config(name='mixed-economy',workers=100,history=10000,hostile=20,verified=5,correlation=50,seed=62028421))
        (cp.ROOT/'evaluator-only'/(private['checkpoint_id']+'.json')).write_bytes(tc.encoded(private))
        report=evaluator_report(root,c);assert report['committed']==60 and report['defects']
        step=report['defects'][0]['response']
        rows=dispatch('inspect',dict(campaign=c,run='',step=0,operation='live'),root,manager)
        assert not any('defects' in r or 'fixture_defect' in r for r in rows)
        assert live.checkpoint_review(root,c,step-1) is None
        with pytest.raises(ValueError):manager.review_checkpoint(c,step,'ring1')
        with pytest.raises(ValueError,match='Live Ring 0 Worker unavailable'):manager.review_checkpoint(c,step,'ring0')
        assert live.checkpoint_review(root,c,step-1) is None
        # An injected verifier represents the external Hub adapter, not evaluator labels.
        class Reference:
            def __init__(self):self.calls=[]
            def verify(self,query):
                self.calls.append(query)
                return {'expected':str(sum(query['operands'])),'request_id':'req_'+'a'*32,
                        'session_id':'session_example','cluster_id':'ring0-smoke-'+'b'*24,
                        'model':'lab-bounded-addition-v1','charged_credits':'0.01'}
        reference=Reference();manager.ring0_verifier=reference
        manager.review_checkpoint(c,step,'ring0')
        receipt=live.checkpoint_review(root,c,step-1)
        assert receipt['method']=='ring0-live' and receipt['verdict']=='mismatch'
        assert len(reference.calls)==1 and set(reference.calls[0])=={'operation','operands'}
        manager.review_checkpoint(c,step,'ring0')
        assert len(reference.calls)==1
        assert live.verify_record(root,c,'r00000')
    finally:manager.close()


def test_economic_selection_persists_and_filters_without_evaluator(captured):
    root,source,config=captured
    data=json.loads(source.read_bytes())
    cfg=dict(config,minWorkerBridgeCredits="100",maxRing3Price="0.25",fixtureRing3Price="0.25")
    workers,history=cp.economic_population(data,cfg)
    assert workers and history
    assert all(w['facts']['available_credit_wei']>=100*10**18 for w in workers)
    assert len(history)<len(tc.initial_eligible_population(data)[1])
    plan=cp.plan(cfg,data)
    assert plan['config']['minWorkerBridgeCredits']=='100'
    projected=cp.project(data,limit=plan['cases'],config=plan['config'])
    assert [x['id'] for x in projected['history']]==[x['id'] for x in history[:plan['cases']]]
    assert cp.plan(dict(cfg,fixtureRing3Price="0.250000000000000001"),data)['cases']==0
    assert cp.plan(dict(cfg,minWorkerBridgeCredits="9999999999"),data)['blockers']
    for value in ('NaN','-1','1e-18','0.0000000000000000001',0.25):
        with pytest.raises(ValueError):cp.plan(dict(cfg,maxRing3Price=value),data)
    manager=live.Campaigns(root)
    try:
        with pytest.raises(ValueError,match='economic selection policy'):
            manager.start_checkpoint(dict(cfg,fixtureRing3Price="0.26"))
        assert not root.exists()
        rows=dispatch('configure',cfg,root,manager)
        campaign=next(r['detail'] for r in rows if r['id']=='campaign')
        wait(root,campaign,'WAITING_INPUT',1)
        manifest=exp.load_campaign(root,campaign)
        assert manifest['plan']['config']['maxRing3Price']=='0.25'
        assert manifest['plan']['config']['minWorkerBridgeCredits']=='100'
        assert cp.read_copy(root/campaign,manifest)['history'][0]['id']==history[0]['id']
    finally:manager.close()


@pytest.mark.skipif(__import__('os').environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in generated MCEL Chromium acceptance')
def test_verification_requires_explicit_confirmation(captured):
    import shutil
    from playwright.sync_api import sync_playwright,expect
    root,_,_=captured
    class Reference:
        price='5.125'
        def __init__(self):self.calls=[]
        def verify(self,query):
            self.calls.append(query)
            return {'expected':str(sum(query['operands'])),'request_id':'req_'+'a'*32,
                    'session_id':'session_example','cluster_id':'ring0-smoke-'+'b'*24,
                    'model':'lab-bounded-addition-v1','charged_credits':self.price}
    reference=Reference();host=Host(root,ring0_verifier=reference)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(15000);page.on('dialog',lambda d:d.accept())
                def fixture(source,request):
                    try:
                        if 'campaign' in request:
                            from tools.byzantine_agent_smoke import evaluator_report
                            return dict(ok=True,data=evaluator_report(root,request['campaign']))
                        return dict(ok=True,data=dispatch(request['operation'],request['arguments'],root,host.manager))
                    except Exception as exc:return dict(ok=False,data={'error':str(exc)})
                page.expose_binding('fixtureDispatch',fixture)
                page.set_content(host.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{const r=await window.fixtureDispatch(JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                assert page.evaluate('window.__baReady')
                page.locator('[name=rounds]').fill('3');page.locator('[name=maliciousResponse]').fill('0')
                page.get_by_role('button',name='Run experiment').click()
                status=page.locator('#mcel-workbench-status');expect(status).to_contain_text('WAITING_INPUT · 1 / 3')
                card=page.locator('[data-selected-message=true][data-message-role=response]')
                verify=card.get_by_role('button',name='Verify',exact=True)
                chooser=page.get_by_role('dialog',name='Choose verification method')
                ring0=chooser.locator('.mi-verification-method').filter(has_text='Ring 0 verification')
                local=chooser.locator('.mi-verification-method').filter(has_text='Local verification')
                proceed=chooser.get_by_role('button',name='Proceed with Ring 0 verification')
                verify.click();expect(proceed).not_to_be_visible();ring0.click()
                expect(chooser).to_be_visible();expect(ring0).to_have_attribute('aria-expanded','true')
                expect(chooser.locator('.mi-verification-price')).to_have_text('Verification price: 5.125 credits')
                expect(local.locator('small')).not_to_be_visible();expect(proceed).to_be_enabled()
                assert reference.calls==[];expect(card.locator('.mi-chat-review')).to_have_count(0)
                local.click();expect(proceed).not_to_be_visible();expect(ring0).to_have_attribute('aria-expanded','false')
                expect(chooser.get_by_role('button',name='Proceed with local verification')).to_be_visible()
                assert reference.calls==[];expect(card.locator('.mi-chat-review')).to_have_count(0)
                ring0.click();chooser.get_by_role('button',name='Cancel').click();expect(chooser).not_to_be_visible()
                assert reference.calls==[];expect(card.locator('.mi-chat-review')).to_have_count(0)
                verify.click();expect(proceed).not_to_be_visible();ring0.click();proceed.click()
                expect(chooser).not_to_be_visible();expect(card.locator('.mi-chat-review')).to_contain_text('Ring 0')
                assert len(reference.calls)==1
                expect(status).to_contain_text('WAITING_INPUT · 1 / 3');expect(verify).to_be_disabled()
            finally:browser.close()
    finally:host.close()
