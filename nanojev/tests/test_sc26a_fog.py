"""Player-only visibility; never change the native observation or decision authority."""
import copy
import json
import os
import re
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import pytest
from tools import nanojev_sc26a_play as P
from test_sc26a_hud import local


def worlds():
    obs=dict(t=2,actor={'id':2,'role':'military'},polity={'id':0},systems=[
        dict(id=0,owner=0,verified=True,observedAt=2,capacity=1,stock={'energy':10},fleet=3),
        dict(id=1,owner=1,verified=False,observedAt=1,capacity=1,stock=None,fleet=99)],links=[])
    actual=dict(t=2,systems=[dict(id=0,owner=0,capacity=1,stock={'energy':10},fleet=3,population=10,damage=0,project=None),
        dict(id=1,owner=1,capacity=2,stock={'energy':42,'food':0},fleet=5,population=20,damage=0,project=None)])
    return obs,actual


def test_defaults_and_projection():
    c=P.defaults();assert c['fogOfWar'] is False
    old=dict(c);del old['fogOfWar'];assert P.validate(old)==c
    for v in (None,0,1,'false',[]):
        with pytest.raises(ValueError):P.validate(dict(c,fogOfWar=v))
    obs,actual=worlds();before=copy.deepcopy((obs,actual));full=P.full_map_observation(obs,actual)
    assert full['visibilityMode']=='full-map' and full['systems'][1]['fleet']==5
    assert full['systems'][1]['stock']['food']==0 and full['systems'][1]['stock']['energy']==42
    assert full['systems'][1]['observedAt']==2 and full['systems'][1]['verified'] is True
    assert (obs,actual)==before
    full['systems'][1]['stock']['energy']=100;assert actual['systems'][1]['stock']['energy']==42
    assert P.full_map_observation(obs,dict(actual,t=3)) is None
    assert P.full_map_observation(obs,dict(actual,systems=actual['systems'][:1])) is None


def test_live_switch_preserves_authority_and_clock(tmp_path):
    s=P.Session(tmp_path);s.config=P.defaults();obs,actual=worlds();s.observe(obs,'AWAITING_ORDER',actual)
    s.pending=dict(id=1,observation=obs,choices=[{'index':0}],recommended=0)
    s.set_clock('realtime');deadline=s.deadline
    p=s.snapshot();assert p['fogOfWar'] is False and p['pending']['observation']['systems'][1]['fleet']==5
    s.set_fog(True);p=s.snapshot();assert p['pending']['observation']==obs and p['observation']==obs
    assert 'full-map' not in json.dumps(p) and s.pending['observation']==obs
    s.set_fog(False);assert s.snapshot()['observation']['systems'][1]['stock']['energy']==42
    assert s.deadline==deadline and s.pending['id']==1 and s.answer is None
    # A changed native observation is a fresh projection, not a retained reveal.
    actual['systems'][1]['fleet']=8;s.pending=None;s.observe(obs,'PLANNING',actual)
    assert s.snapshot()['observation']['systems'][1]['fleet']==8
    s.set_fog(True);assert s.snapshot()['observation']['systems'][1]['fleet']==99
    with pytest.raises(ValueError):s.set_fog(1)


def test_native_initial_and_next_state(tmp_path):
    # Native repository source is needed for this integration, not a model/GPU.
    s=P.Session(tmp_path);s.config=P.defaults();actual=s.initialize_world();full=s.snapshot()['observation'];limited=s.observation
    assert len(full['systems'])==18 and sum(n['owner']!=0 for n in full['systems'])==12
    for n,truth in zip(full['systems'],actual['systems']):
        assert all(n[k]==truth[k] for k in ('stock','fleet','capacity','population'))
    assert all(n['stock'] is None for n in limited['systems'] if n['owner']!=0)
    # Execute a real native action and observe the new state without changing law.
    view=P.G.B.game('current','legal',state=actual,actor=0)
    key=next(k for k in view['keys'] if k.startswith('research:'))
    result=P.G.B.game('current','apply',state=actual,actor=0,key=key,keys=view['keys'],scores=[float(k==key) for k in view['keys']],stateHash=view['stateHash'])
    game=P.G.Game()
    try:observed=game.call('view',state=result['state'],actor=1)
    finally:game.close()
    s.observe(observed,'PLANNING',result['state']);assert s.snapshot()['observation']['polity']['technology']==observed['polity']['technology']==1
    s.set_fog(True);assert s.snapshot()['observation']==observed


def test_browser_and_http_toggle(local):
    s,url=local;pending=s.pending;obs=pending['observation'];obs['t']=2
    raw={'t':2,'systems':copy.deepcopy(obs['systems'])}
    rival=raw['systems'][2];rival.update(owner=1,capacity=2,fleet=19,population=30,stock=dict(energy=42,food=0,ore=8,parts=2,equipment=3))
    s.observe(obs,'AWAITING_ORDER',raw)
    html=urlopen(url).read().decode();token=json.loads(re.search(r'<script[^>]+id="boot">(.*?)</script>',html,re.S).group(1))['token']
    def toggle(enabled,auth=True):return urlopen(Request(url+'/api/fog',data=json.dumps({'enabled':enabled}).encode(),headers={'X-SC26-Token':token if auth else 'wrong'},method='POST'))
    with pytest.raises(HTTPError) as e:toggle(True,False)
    assert e.value.code==403
    with toggle(True) as r:assert json.load(r)['ok']
    assert s.snapshot()['pending']['observation']['systems'][2]['stock'] is None
    with toggle(False) as r:assert json.load(r)['ok']
    assert s.snapshot()['pending']['observation']['systems'][2]['stock']['energy']==42
    executable=os.getenv('SC26_HUD_CHROMIUM')
    if not executable:return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1360,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if os.getenv('SC26_HUD_BROWSER_BRIDGE'):
            def bridge(path,opts):
                req=Request(url+path,data=opts.get('body','').encode() if opts.get('method')=='POST' else None,headers=opts.get('headers',{}),method=opts.get('method','GET'))
                try:
                    with urlopen(req) as r:return dict(status=r.status,body=r.read().decode())
                except HTTPError as e:return dict(status=e.code,body=e.read().decode())
            page.expose_function('testHTTP',bridge)
            page.evaluate("()=>{window.fetch=async(path,opts={})=>{let r=await window.testHTTP(path,opts);return {ok:r.status===200,json:async()=>JSON.parse(r.body)}};}")
            page.set_content(html)
        else:page.goto(url)
        page.locator('#decision').wait_for();assert not page.locator('#fogSetup').is_checked()
        badge=page.locator('[data-system="2"] [data-resource="energy"]')
        assert badge.get_attribute('data-value')=='42'
        page.locator('[data-system="2"] .node-hit').click();assert '42' in page.locator('#systemInfo').inner_text()
        page.locator('#fogToggle').click();page.wait_for_function("document.querySelector('[data-system=\"2\"] [data-resource=\"energy\"]').dataset.value==='unknown'")
        assert page.locator('[data-system="2"]').get_attribute('aria-pressed')=='true'
        assert s.pending['id']==5 and s.answer is None
        page.locator('#fogToggle').click();page.wait_for_function("document.querySelector('[data-system=\"2\"] [data-resource=\"energy\"]').dataset.value==='42'")
        assert page.locator('.resource-badge[data-delta]').count()==0
        assert page.locator('#network .resource-badge').count()==21
        assert not errors,errors;browser.close()
