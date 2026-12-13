"""The HUD log is a visibility projection of committed game actions only."""
import copy
import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pytest
from tools import nanojev_sc26a_play as P
from test_sc26a_fog import worlds
from test_sc26a_hud import local


def make_events(s):
    obs,raw=worlds();s.observe(obs,'ADVANCING',raw)
    s.committed(obs,raw,dict(kind='action',actor=0,key='research:0:-1::',detail={'experimental':{'orderSource':'player'}}),1)
    raw['systems'][1]['fleet']=6
    s.committed(obs,raw,dict(kind='action',actor=8,key='recruit:1:-1::'),2)
    raw['systems'][0]['fleet']=2;obs=copy.deepcopy(obs);obs['systems'][0]['fleet']=2
    s.committed(obs,raw,dict(kind='action',actor=14,key='attack:1:0::'),3)
    s.committed(obs,raw,dict(kind='tick'),19)
    return obs,raw


def test_log_filters_history_without_disclosing_hidden_orders(tmp_path):
    s=P.Session(tmp_path);s.config=P.defaults();obs,raw=make_events(s)
    all_events=s.snapshot()['activityLog']
    assert [e['step'] for e in all_events]==[1,2,3,19]
    assert all_events[0]['source']=='player' and all_events[1]['key']=='recruit:1:-1::'
    assert all_events[2]['key']=='attack:1:0::' and all_events[3]['kind']=='tick'
    s.set_fog(True);visible=s.snapshot()['activityLog']
    assert [e['step'] for e in visible]==[1,3,19]
    assert visible[1]==dict(step=3,kind='observed-change',polity=None,role=None,round=1,changes=[dict(system=0,resource='fleet',before=3,after=2)])
    assert 'recruit:' not in json.dumps(visible) and 'attack:' not in json.dumps(visible)
    s.set_fog(False);assert s.snapshot()['activityLog']==all_events
    # Planning / pending orders are not commits.
    s.observe(obs,'PLANNING',raw);assert s.snapshot()['activityLog']==all_events


def test_full_campaign_history_retained_beyond_animation_window(tmp_path):
    s=P.Session(tmp_path);s.config=P.defaults();obs,raw=worlds();s.observe(obs,'ADVANCING',raw)
    for step in range(1,571):
        receipt=dict(kind='tick') if step%19==0 else dict(kind='action',actor=8,key='wait:-1:-1::')
        s.committed(obs,raw,receipt,step)
    p=s.snapshot();assert len(p['activityLog'])==570 and len(p['mapEvents'])==128
    assert p['activityLog'][0]['round']==1 and p['activityLog'][-1]['round']==30
    s.set_fog(True);assert len(s.snapshot()['activityLog'])==30


def test_browser_activity_feed(local):
    executable=os.getenv('SC26_HUD_CHROMIUM')
    if not executable:pytest.skip('Set SC26_HUD_CHROMIUM for browser smoke')
    from playwright.sync_api import sync_playwright
    s,url=local;s.pending=None;s.status='ADVANCING';obs,raw=make_events(s)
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
        log=page.locator('#activityLog');page.wait_for_function("document.querySelectorAll('#activityLog .activity-entry').length===4")
        assert 'Recruit at System 1' in log.inner_text() and 'Attack:' in log.inner_text() and 'Economic cycle complete' in log.inner_text()
        assert log.locator('.activity-entry').first.get_attribute('data-step')=='19'
        assert page.locator('.activity-feed').bounding_box()['x']<page.locator('#network').bounding_box()['x']
        # Multiple commits in one poll appear independently and in order.
        s.committed(obs,raw,dict(kind='action',actor=1,key='expand:0:-1::'),20)
        s.committed(obs,raw,dict(kind='action',actor=9,key='wait:-1:-1::'),21)
        page.wait_for_function("document.querySelectorAll('#activityLog .activity-entry').length===6")
        assert log.locator('.activity-entry').first.get_attribute('data-step')=='21'
        page.locator('#fogToggle').click();page.wait_for_function("document.querySelectorAll('#activityLog .activity-entry').length===4")
        assert 'Recruit at System 1' not in log.inner_text() and 'Attack:' not in log.inner_text() and 'Rival' not in log.inner_text()
        assert 'Observed resource changes' in log.inner_text() and 'Expand System 0' in log.inner_text()
        page.locator('#fogToggle').click();page.wait_for_function("document.querySelectorAll('#activityLog .activity-entry').length===6")
        page.locator('#replayTab').click();page.locator('#hudTab').click();assert log.locator('.activity-entry').count()==6
        assert not errors,errors
        browser.close()


def test_native_log_matches_committed_receipts(tmp_path):
    s=P.Session(tmp_path);s.config=P.defaults();s.initialize_world();game=P.G.Game()
    def planner(w,_):
        v=P.G.B.game('current','legal',state=w.state,actor=w.actor)
        i=next(i for i,o in enumerate(v['orders']) if o['k']=='wait')
        return v,dict(scores=[float(j==i) for j in range(len(v['keys']))],eligibleFinalists=[i])
    folder=tmp_path/'native'
    def commit(state,receipt,step,actor):
        s.committed(game.call('view',state=state,actor=actor),state,receipt,step)
    try:P.G.campaign(folder,'directed',P.A.SEED,1,4,'math',planner=planner,on_commit=commit)
    finally:game.close()
    receipts=[json.loads(line) for line in (folder/'records.jsonl').read_text().splitlines()]
    entries=s.snapshot()['activityLog'];assert len(entries)==len(receipts)==19
    for step,(entry,receipt) in enumerate(zip(entries,receipts),1):
        assert entry['step']==step and entry['round']==1 and entry['kind']==receipt['kind']
        if entry['kind']=='action':
            assert entry['key']==receipt['key'] and entry['polity']==receipt['actor']//6
    assert sum(e['polity'] in (1,2) for e in entries)==12
    s.set_fog(True)
    for e in s.snapshot()['activityLog']:
        assert e['polity'] not in (1,2)
        if e['kind']=='observed-change':assert 'key' not in e and e['role'] is None and e['changes']
