"""Committed map activity and temporary, non-authoritative resource deltas."""
import copy
import json
import os
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import pytest
from tools import nanojev_sc26a_play as P
from test_sc26a_hud import local
from test_sc26a_fog import worlds


def test_verified_changes_and_visibility(tmp_path):
    s=P.Session(tmp_path);s.config=P.defaults();obs,raw=worlds();s.observe(obs,'ADVANCING',raw)
    first=copy.deepcopy(raw);first['systems'][1]['fleet']=6;first['systems'][1]['stock']['energy']=40
    s.committed(obs,first,{'kind':'action','actor':8},1)
    a=s.snapshot();assert a['mapEventStep']==1 and a['mapEvents']==[{'step':1,'kind':'action','polity':1,'role':'military','changes':[{'system':1,'resource':'fleet','before':5,'after':6},{'system':1,'resource':'energy','before':42,'after':40}]}]
    assert a['observation']['systems'][1]['fleet']==6
    s.set_fog(True);a=s.snapshot();assert not a['mapEvents'] and a['fogRevision']==1
    new=copy.deepcopy(obs);new['systems'][0]['fleet']=4;second=copy.deepcopy(first);second['systems'][0]['fleet']=4
    s.committed(new,second,{'kind':'tick'},2);a=s.snapshot()
    assert a['mapEvents']==[{'step':2,'kind':'tick','polity':None,'role':None,'changes':[{'system':0,'resource':'fleet','before':3,'after':4}]}]
    assert a['observation']['systems'][1]['stock'] is None
    s.set_fog(False);assert s.snapshot()['fogRevision']==2
    assert len(s.snapshot()['mapEvents'])==2


def test_native_commit_receipts(tmp_path):
    # No GPU. Run the native campaign with legal wait orders for the subject;
    # rivals and economic ticks use their existing native policy/laws.
    s=P.Session(tmp_path);s.config=P.defaults();s.initialize_world()
    game=P.G.Game();seen=[]
    def planner(w,_):
        v=P.G.B.game('current','legal',state=w.state,actor=w.actor)
        i=next(i for i,o in enumerate(v['orders']) if o['k']=='wait')
        return v,dict(scores=[float(j==i) for j in range(len(v['keys']))],eligibleFinalists=[i])
    folder=tmp_path/'native'
    def commit(state,record,step,actor):
        assert len((folder/'records.jsonl').read_text().splitlines())==step
        s.committed(game.call('view',state=state,actor=actor),state,record,step);seen.append((step,record['kind']))
    try:r=P.G.campaign(folder,'directed',P.A.SEED,1,4,'math',planner=planner,on_commit=commit)
    finally:game.close()
    assert r['replayTransitions']==19 and seen==[(i,'action' if i<19 else 'tick') for i in range(1,20)]
    a=s.snapshot();assert a['mapEventStep']==19 and len(a['mapEvents'])==19
    assert sum(e['polity'] in (1,2) for e in a['mapEvents'])==12
    assert any(e['changes'] for e in a['mapEvents'] if e['polity'] in (1,2))
    assert a['mapEvents'][-1]['kind']=='tick'
    for node,truth in zip(a['observation']['systems'],r['finalState']['systems']):assert node['stock']==truth['stock'] and node['fleet']==truth['fleet']


def test_browser_deltas_settle_and_do_not_replay(local):
    executable=os.getenv('SC26_HUD_CHROMIUM')
    if not executable:pytest.skip('Set SC26_HUD_CHROMIUM for browser smoke')
    from playwright.sync_api import sync_playwright
    s,url=local;s.pending=None;s.status='ADVANCING';obs,raw=worlds();s.observe(obs,'ADVANCING',raw)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if os.getenv('SC26_HUD_BROWSER_BRIDGE'):
            def bridge(path,opts):
                req=Request(url+path,data=opts.get('body','').encode() if opts.get('method')=='POST' else None,headers=opts.get('headers',{}),method=opts.get('method','GET'))
                try:
                    with urlopen(req) as r:return dict(status=r.status,body=r.read().decode())
                except HTTPError as e:return dict(status=e.code,body=e.read().decode())
            page.expose_function('testHTTP',bridge)
            page.evaluate("()=>{window.fetch=async(path,opts={})=>{let r=await window.testHTTP(path,opts);return {ok:r.status===200,json:async()=>JSON.parse(r.body)}};}")
            page.set_content(urlopen(url).read().decode())
        else:page.goto(url)
        badge=page.locator('[data-system="1"] [data-resource="fleet"]');badge.wait_for()
        assert badge.locator('.resource-value').text_content()=='5'
        raw['systems'][1]['fleet']=6;s.committed(obs,raw,{'kind':'action','actor':8},1)
        page.wait_for_function("document.querySelector('[data-system=\"1\"] [data-resource=\"fleet\"]').dataset.liveDelta==='1'")
        assert badge.locator('.resource-value').text_content()=='5+1' and badge.get_attribute('data-value')=='6'
        assert 'Rival 1' in page.locator('#mapActivity').inner_text()
        raw['systems'][1]['fleet']=8;raw['systems'][1]['stock']['energy']=40;s.committed(obs,raw,{'kind':'action','actor':9},2)
        page.wait_for_function("document.querySelector('[data-system=\"1\"] [data-resource=\"fleet\"]').dataset.value==='8'")
        assert badge.locator('.resource-value').text_content()=='5+3'
        assert page.locator('[data-system="1"] [data-resource="energy"] .resource-value').text_content()=='42-2'
        page.wait_for_function("!document.querySelector('[data-system=\"1\"] [data-resource=\"fleet\"]').hasAttribute('data-live-delta')",timeout=6000)
        assert badge.locator('.resource-value').text_content()=='8'
        page.wait_for_timeout(1300);assert badge.locator('.resource-value').text_content()=='8' # repeated polls cannot restart
        raw['systems'][1]['fleet']=9;s.committed(obs,raw,{'kind':'action','actor':10},3)
        page.wait_for_function("document.querySelector('[data-system=\"1\"] [data-resource=\"fleet\"]').dataset.liveDelta==='1'")
        page.locator('#fogToggle').click();page.wait_for_function("document.getElementById('fogToggle').getAttribute('aria-pressed')==='true'")
        assert page.locator('.resource-delta').count()==0
        page.locator('#fogToggle').click();page.wait_for_function("document.querySelector('[data-system=\"1\"] [data-resource=\"fleet\"]').dataset.value==='9'")
        assert badge.locator('.resource-value').text_content()=='9' and not errors,errors
        browser.close()
