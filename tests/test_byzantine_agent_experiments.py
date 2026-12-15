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
    assert {i['id'] for i in r['normalizedIr']['intents']}=={'intent:configure-experiment','intent:inspect-experiment','intent:control-campaign'}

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
def test_browser_setup_campaign_replay(tmp_path):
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
                page.get_by_role('button',name='Preview design').click()
                expect(page.get_by_text('1215',exact=True)).to_be_visible()
                assert not list(tmp_path.iterdir())
                page.locator('[name=design]').select_option('wec-single')
                page.locator('[name=seedLevels]').fill('42');page.locator('[name=rounds]').fill('12')
                page.get_by_role('button',name='Run experiment').click()
                expect(page.locator('#mcel-workbench-status')).to_contain_text('replay ',timeout=10000)
                expect(page.locator('#mcel-workbench-status')).to_have_text('Campaign COMPLETE · 24 / 24',timeout=15000)
                assert len(list(tmp_path.glob('ba-*/manifest.json')))==1
                expect(page.get_by_text('Recorded answer',exact=True)).to_be_visible()
                page.locator('[name=step]').fill('0');page.locator('[name=run]').fill('r00000')
                page.get_by_role('button',name='Inspect event / pause display').click()
                expect(page.get_by_text('Synthetic task case-000000',exact=True)).to_be_visible()
                page.get_by_role('button',name='Verify completed fixture').click()
                expect(page.get_by_text('MATCH',exact=True)).to_be_visible()
                assert not errors,errors
                page.set_viewport_size({'width':430,'height':932});assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            finally:browser.close()
    finally:h.close()
