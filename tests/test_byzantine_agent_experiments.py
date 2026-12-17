from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import pytest
from tools import byzantine_agent_experiments as e
from tools.byzantine_agent_smoke import dispatch, generate, Host

@pytest.mark.parametrize('dim,columns',[(3,8),(2,4),(1,1)])
def test_orthogonal_arrays(dim,columns):
    a=e.oa(dim,columns)
    assert len(a)==3**dim
    for i in range(columns):assert set(Counter(x[i] for x in a).values())=={3**(dim-1)}
    for i,j in combinations(range(columns),2):
        c=Counter((x[i],x[j]) for x in a);assert len(c)==9 and set(c.values())=={3**(dim-2)}

def small(**kw):return dict(e.DEFAULTS,**dict(dict(design='wec-single',action='run',rounds=20,seedLevels='42'),**kw))

def test_preview_and_inactive_guards(tmp_path):
    p=e.plan(e.DEFAULTS);assert (p['innerCount'],p['outerCount'],p['runs'],p['cases'])==(27,9,1215,1215000)
    assert p['blockers'];assert not list(tmp_path.iterdir())
    for cfg in [dict(e.DEFAULTS,action='run'),small(environment='hub-real'),small(recordReplay=False)]:
        with pytest.raises(ValueError):e.execute(cfg,tmp_path)
        assert not list(tmp_path.iterdir())
    assert set(e.plan(small())['inactive'])==set(e.UNIMPLEMENTED)

@pytest.mark.parametrize('kw',[dict(seedLevels='1,1'),dict(auditPctLevels='NaN'),dict(rounds=0),dict(ragThresholdLevels='101'),dict(seedLevels='1,'),dict(design='ba-taguchi',auditPctLevels='1,2'),dict(policyLevels='unknown')])
def test_bad_config(kw):
    with pytest.raises(ValueError):e.plan(small(**kw))

def test_real_wec_fixture_campaign_and_replay(tmp_path):
    m=e.execute(small(),tmp_path);c=m['campaign'];assert m['status']=='COMPLETE' and len(m['results'])==2
    _,r=e.load_run(tmp_path,c,'r00000');assert len(r['events'])==20
    assert all('kind' not in x and 'label' not in x for x in r['events'])
    assert e.verify_record(tmp_path,c,'r00000')
    file=tmp_path/c/'r00000.json';before=file.read_bytes()
    event,n=e.replay(tmp_path,c,'r00000',0);assert n==20 and event['completion']['case_id']=='case-000000'
    assert file.read_bytes()==before
    assert dispatch('inspect',dict(campaign='',run='r00000',step=0,operation='playback'),tmp_path)[3]['value']=='1 of 20'
    assert dispatch('inspect',dict(campaign=c,run='r00000',step=0,operation='fixture-replay-check'),tmp_path)[0]['value']=='MATCH'
    with pytest.raises(ValueError):e.load_run(tmp_path,'../other','r00000')
    r['events'][0]['cost']+=1;file.write_text(json.dumps(r));
    with pytest.raises(ValueError,match='digest'):e.load_run(tmp_path,c,'r00000')

def test_paired_head_compiles():
    html,r=generate('test-only');assert r['status']=='pass'
    assert b'McelSemanticOperationalRuntime.mount' in html
    assert {i['id'] for i in r['normalizedIr']['intents']}=={'intent:configure-experiment','intent:inspect-experiment','intent:control-campaign','intent:switch-workspace','intent:advance-experiment','intent:update-economic-policy'}

def test_http_authority_and_preview(tmp_path):
    from urllib.request import Request,urlopen
    from urllib.error import HTTPError
    h=Host(tmp_path)
    try:
        with urlopen(h.url,timeout=5) as response:assert b'Byzantine Agent' in response.read()
        body=json.dumps(dict(operation='configure',arguments=e.DEFAULTS)).encode()
        url=h.url+'api/experiment'
        def request(token,origin):return Request(url,data=body,headers={'Content-Type':'application/json','X-BA-Token':token,'Origin':origin})
        for token,origin in [('wrong',h.url.rstrip('/')),(h.token,'http://invalid')]:
            with pytest.raises(HTTPError) as exc:urlopen(request(token,origin),timeout=5)
            assert exc.value.code==403
        with urlopen(request(h.token,h.url.rstrip('/')),timeout=5) as res:assert json.load(res)[0]['value']=='1215'
        assert not list(tmp_path.iterdir())
    finally:h.close()

@pytest.mark.skipif(__import__('os').environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in actual Chromium MCEL browser acceptance')
def test_browser_setup_campaign_replay(tmp_path,monkeypatch):
    import shutil
    import os
    from playwright.sync_api import sync_playwright, expect
    transport=os.environ.get('BA_BROWSER_TRANSPORT','direct')
    h=Host(tmp_path)
    errors=[]
    try:
        with sync_playwright() as p:
            exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
            browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(15000)
                page.on('pageerror',lambda exc:errors.append(str(exc)));page.on('dialog',lambda d:d.accept())
                if transport=='fixture':
                    # Test-only in-page transport for restricted browsers: the exact generated MCEL
                    # artifact calls the real bounded fixture service; HTTP is separately tested.
                    def fixture(source,request):
                        try:return dict(ok=True,data=dispatch(request['operation'],request['arguments'],tmp_path,h.manager))
                        except Exception as exc:return dict(ok=False,data={'error':str(exc)})
                    page.expose_binding('fixtureDispatch',fixture)
                    page.set_content(h.html.decode().replace('<head>','<head><script>window.fetch=async(path,opts)=>{if(path!=="/api/experiment")throw Error("unexpected test route");const r=await window.fixtureDispatch(JSON.parse(opts.body));return {ok:r.ok,json:async()=>r.data};};</script>',1),wait_until='load')
                elif transport=='direct':page.goto(h.url,wait_until='load')
                else:raise ValueError('unknown test transport')
                assert page.evaluate('window.__baReady')
                assert page.locator('textarea').count()==15
                assert page.locator('[name=design]').input_value()=='checkpoint-review'
                page.locator('[name=design]').select_option('wec-single')
                assert page.locator('[name=rounds]').input_value()=='40'
                page.locator('[name=rounds]').fill('20')
                page.get_by_role('button',name='Preview design').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('Preview only · READY')
                expect(page.get_by_role('heading',name='Experiment design and workload preview')).to_be_visible()
                page.get_by_role('button',name='Experimental Setup',exact=True).click()
                page.locator('[name=design]').select_option('ba-taguchi')
                expect(page.get_by_role('button',name='Run experiment')).to_have_attribute('aria-disabled','true')
                page.get_by_role('button',name='Preview design').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('Preview only · BLOCKED')
                page.get_by_role('button',name='Experimental Setup',exact=True).click()
                page.locator('form:has([name=design])').get_by_role('button',name='Reset inputs').click()
                expect(page.locator('[name=design]')).to_have_value('checkpoint-review')
                page.locator('[name=design]').select_option('wec-single')
                assert not list(tmp_path.iterdir())
                expect(page.locator('[name=executionMode]')).to_have_value('interactive')
                page.locator('[name=rounds]').fill('2')
                page.get_by_role('button',name='Run experiment').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('WAITING_INPUT · 1 / 4',timeout=10000)
                next_button=page.get_by_role('button',name='Next query',exact=True)
                expect(next_button).to_be_enabled()
                page.wait_for_timeout(500)
                expect(page.locator('#mcel-workbench-status')).to_contain_text('1 / 4')
                for count in (2,3):
                    next_button.click()
                    expect(page.locator('#mcel-workbench-status')).to_contain_text(f'WAITING_INPUT · {count} / 4')
                    expect(next_button).to_be_enabled()
                next_button.click()
                expect(page.locator('#mcel-workbench-status')).to_have_text('Campaign COMPLETE · 4 / 4')
                expect(next_button).to_be_disabled()
                page.get_by_role('button',name='Experimental Setup',exact=True).click()
                page.locator('[name=executionMode]').select_option('speed-run')
                page.locator('[name=rounds]').fill('20')
                page.get_by_role('button',name='Run experiment').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('replay ',timeout=10000)
                expect(page.locator('form:has([name=design])')).to_be_hidden()
                expect(page.locator('[data-mcel-zone=workspace]').get_by_label('Information circumstances',exact=True)).to_be_visible()
                expect(page.locator('[data-mcel-zone=workspace] [data-information-id=query]')).to_be_visible()
                assert page.get_by_label('Information circumstances',exact=True).bounding_box()['width']>750
                query=page.locator('[data-information-id=query] .mi-circ-detail')
                first=query.text_content()
                expect(query).not_to_have_text(first,timeout=5000)
                expect(page.locator('#mcel-workbench-status')).to_have_text('Campaign COMPLETE · 40 / 40',timeout=15000)
                assert len(list(tmp_path.glob('ba-*/manifest.json')))==2
                # Automatic refreshes must not flood activity with successful inspections.
                assert page.evaluate("window.__baApp.receipts().filter(r=>r.intentId==='intent:inspect-experiment' && r.disposition==='completed').length")==0
                expect(page.get_by_label('Recorded conversation',exact=True)).to_be_visible()
                expect(page.locator('[data-message-role=request]')).to_have_count(9)
                expect(page.locator('[data-message-role=response]')).to_have_count(9)
                instruments=page.get_by_label('Information circumstances',exact=True)
                expect(instruments.get_by_text('Recorded answer',exact=True)).to_be_visible()
                expect(instruments.locator('[data-information-id=answer]')).to_contain_text('Trust:')
                expect(instruments.locator('[data-information-id=answer] [role=meter]')).to_have_count(1)
                assert page.locator('.mi-chat-message[data-message-role=response] .mi-chat-trust').count()==9
                assert page.locator('.mi-chat-message[data-message-role=response] .mi-chat-trust svg').count()==9
                assert page.locator('.mi-chat-message[data-message-role=response][data-trust-tone=positive]').count()>0
                assert page.locator('.mi-chat-message[data-message-role=response][data-trust-tone=caution], .mi-chat-message[data-message-role=response][data-trust-tone=negative]').count()>0
                assert page.evaluate('''() => {const p=document.querySelector('.mi-circ-panel');let owners=[];for(let e=p;e;e=e.parentElement){const s=getComputedStyle(e);if(/auto|scroll/.test(s.overflowY)&&e.scrollHeight>e.clientHeight+2)owners.push(e.className||e.dataset.mcelZone);}return owners.length===1&&owners[0]==='mi-circ-panel';}''')
                page.set_viewport_size({'width':1120,'height':600})
                page.wait_for_timeout(300)
                assert page.evaluate('''() => {const p=document.querySelector('.mi-circ-panel');return p.clientHeight>100&&p.scrollHeight>p.clientHeight&&getComputedStyle(p.closest('[data-mcel-zone=workspace]')).overflowY==='hidden';}''')
                page.set_viewport_size({'width':1600,'height':1000})
                expect(instruments.locator('[data-information-id=answer]')).to_contain_text('No operational RAG')
                expect(instruments.locator('[data-information-id=residual] [role=meter]')).to_have_count(6)
                expect(instruments.locator('[data-information-id=authorization]')).to_contain_text('Unavailable in WEC fixture mode')
                instruments.get_by_role('button',name='Expand information instruments').click()
                expect(page.get_by_role('dialog',name='Expanded information circumstances')).to_be_visible()
                page.get_by_role('dialog',name='Expanded information circumstances').get_by_role('button',name='Close').click()
                page.locator('[name=step]').fill('0');page.locator('[name=run]').fill('r00000')
                page.get_by_role('button',name='Inspect event / pause display').click()
                expect(instruments.get_by_text('Synthetic task case-000000',exact=True)).to_be_visible()
                expect(page.locator('[data-message-role=request]')).to_have_count(1)
                assert page.evaluate("window.__baApp.receipts().some(r=>r.intentId==='intent:inspect-experiment' && r.disposition==='completed')")
                page.get_by_role('button',name='Verify completed fixture').click()
                expect(instruments.get_by_text('MATCH',exact=True)).to_be_visible()
                page.get_by_role('button',name='Follow latest').click()
                expect(page.locator('#mcel-workbench-status')).to_have_text('Campaign COMPLETE · 40 / 40')
                page.locator('[name=run]').fill('');page.locator('[name=step]').fill('0')
                page.get_by_role('button',name='Play from selected event').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('replay ')
                page.get_by_role('button',name='Campaign results').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('Campaign results loaded · COMPLETE')
                page.locator('form:has([name=step])').get_by_role('button',name='Reset inputs').click()
                page.get_by_role('button',name='Verify completed fixture').click()
                expect(page.locator('#mcel-workbench-status')).to_have_text('Fixture verification: MATCH')
                expect(page.locator('[name=run]')).to_have_value('r00001')
                # Exercise the actual lifecycle buttons against a long enough
                # synthetic campaign to observe pause/resume/cancel transitions.
                import time
                original=e.evaluate
                def slow(cfg,cell,sink):
                    def commit(event):
                        sink(event);time.sleep(.025)
                    return original(cfg,cell,commit)
                monkeypatch.setattr(e,'evaluate',slow)
                page.get_by_role('button',name='Experimental Setup',exact=True).click()
                page.locator('[name=rounds]').fill('400')
                page.get_by_role('button',name='Run experiment').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('Campaign RUNNING')
                page.get_by_role('button',name='Campaign Control',exact=True).click()
                page.get_by_role('button',name='Pause campaign').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('Campaign PAUSED')
                page.get_by_role('button',name='Campaign Control',exact=True).click()
                page.get_by_role('button',name='Resume campaign').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('Campaign RUNNING')
                page.get_by_role('button',name='Campaign Control',exact=True).click()
                page.get_by_role('button',name='Cancel campaign').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('Campaign CANCELLED')
                # Independent renderer fixture, not a real Worker trust measurement.
                probe=page.evaluate("""() => {
                  const ir=JSON.parse(document.getElementById('ba-ir').textContent);
                  const node=ir.surfaces.flatMap(s=>s.nodes||[]).find(n=>n.sourceName==='recorded-evidence'&&n.nodeKind==='collection');
                  const root=document.createElement('div'), list=document.createElement('div');
                  list.dataset.collection=node.id;root.append(list);document.body.append(root);
                  let rows=[{id:'sample',title:'Renderer fixture',detail:'',value:'',kind:'result',status:'disputed',source:'Test only',assurance:'',visibility:'',eligibility:'',trustKnown:true,trust:72,thresholdKnown:true,threshold:90,previousKnown:true,previousTrust:96,metrics:[]}];
                  const view=McelSemanticInstrumentsShim.mountCircumstances(root,ir,{readState:()=>rows},{schema:'mcel.semantic-circumstances.v1',collection:node.id});
                  const first={value:root.querySelector('[role=meter]').getAttribute('aria-valuenow'),delta:root.querySelector('.mi-circ-delta').textContent,threshold:root.querySelector('.mi-circ-threshold').style.left};
                  rows=[{...rows[0],trust:98,previousTrust:72}];
                  root.dispatchEvent(new CustomEvent('mcel:parity-operation',{detail:{phase:'settled'}}));
                  const next={value:root.querySelector('[role=meter]').getAttribute('aria-valuenow'),delta:root.querySelector('.mi-circ-delta').textContent};
                  view.dispose();root.remove();return {first,next};
                }""")
                assert probe=={'first':{'value':'72','delta':'-24 pp','threshold':'90%'},'next':{'value':'98','delta':'+26 pp'}}
                assert not errors,errors
                page.set_viewport_size({'width':430,'height':932});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            finally:browser.close()
    finally:h.close()


def test_semantic_circumstances_from_recorded_observations(tmp_path):
    from tools.byzantine_agent_smoke import observation_rows
    m=e.execute(small(),tmp_path);c=m['campaign']
    _,record=e.load_run(tmp_path,c,'r00000')
    for i,event in enumerate(record['events']):
        rows=dispatch('inspect',dict(campaign=c,run='r00000',step=i,operation='playback'),tmp_path)
        by_id={r['id']:r for r in rows}
        assert by_id['answer']['detail']==event['completion']['answer']
        assert by_id['answer']['status']==event['decision']['disposition']
        assert by_id['answer']['trustKnown'] and by_id['answer']['trust']==event['trustEstimate']['current']
        assert by_id['answer']['previousTrust']==event['trustEstimate']['initial']
        assert by_id['worker-trust']['trust']==event['trustEstimate']['workerAfter']
        assert 'No operational RAG' in by_id['answer']['eligibility']
        assert by_id['authorization']['status']=='Unavailable'
        assert [m['value'] for m in by_id['residual']['metrics']]==[x*100 for x in event['decision']['residual']]
        for j,obs in enumerate(event['decision']['observations']):
            assert [m['value'] for m in by_id[f'obs{j}']['metrics']]==[x*100 for x in obs['risk']]
        for j,proof in enumerate(event['decision']['evidence']):
            assert by_id[f'proof{j}']['status']==proof['verdict']
        assert not any('truth' in r or 'label' in r for r in rows)
    # Presentation does not change the journal or grant authority.
    assert e.verify_record(tmp_path,c,'r00000')


def test_conversation_history_bounded_by_replay_cursor(tmp_path):
    m=e.execute(small(),tmp_path);c=m['campaign']
    def at(step):return dispatch('inspect',dict(campaign=c,run='r00000',step=step,operation='playback'),tmp_path)
    assert not [r for r in at(0) if r['kind'].startswith('prior-')]
    history=[r for r in at(19) if r['kind'].startswith('prior-')]
    assert [r['kind'] for r in history]==['prior-query','prior-result']*8
    assert [r['id'] for r in history]==[f'history-r00000-{i}-{k}' for i in range(11,19) for k in ('query','answer')]
    _,record=e.load_run(tmp_path,c,'r00000')
    for i in range(8):
        assert history[2*i]['detail']==record['events'][11+i]['completion']['prompt']
        assert history[2*i+1]['detail']==record['events'][11+i]['completion']['answer']
    assert e.verify_record(tmp_path,c,'r00000')


def test_fixture_trust_is_temporal_scoped_and_reproducible(tmp_path):
    estimator=e.FixtureTrust()
    def observed(account, evidence=(), risk=.0, abstain=False):
        return estimator.observe(dict(completion=dict(account=account),decision=dict(evidence=list(evidence),observations=[dict(abstain=abstain,risk=[risk])])))
    first=observed('a',risk=.9)
    assert (first['initial'],first['current'],first['workerAfter'])==(80,75,80)
    fail=observed('a',[dict(scope='execution',verdict='invalid')])
    assert fail['current']==0 and fail['workerAfter']<80
    assert observed('a')['initial']==fail['workerAfter']
    assert observed('b')['initial']==80
    valid=observed('a',[dict(scope='semantic',verdict='valid'),dict(scope='execution',verdict='valid')])
    assert valid['current']==100 and valid['workerAfter']>valid['workerBefore']
    partial=observed('a',[dict(scope='semantic',verdict='valid')])
    assert partial['workerBefore']==partial['workerAfter']
    m=e.execute(small(rounds=60),tmp_path)
    _,record=e.load_run(tmp_path,m['campaign'],'r00000')
    assert record['events'][20]['trustEstimate']['initial']==record['events'][0]['trustEstimate']['workerAfter']
    assert e.verify_record(tmp_path,m['campaign'],'r00000')


def test_legacy_completed_record_remains_replayable(tmp_path):
    m=e.execute(small(),tmp_path);c=m['campaign'];folder=tmp_path/c
    m.pop('trustPolicy')
    for meta in m['results']:
        _,record=e.load_run(tmp_path,c,meta['run'])
        for event in record['events']:event.pop('trustEstimate')
        e.write_json(folder/(meta['run']+'.json'),record)
        meta['recordDigest']=e.digest(record)
    e.write_json(folder/'manifest.json',m)
    assert e.verify_record(tmp_path,c,'r00000')
    rows=dispatch('inspect',dict(campaign=c,run='r00000',step=0,operation='playback'),tmp_path)
    assert not next(r for r in rows if r['id']=='answer')['trustKnown']
