"""Pacing changes only who submits the next authorized order and when."""
import json
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pytest
from tools import nanojev_sc26a_play as P
from test_sc25a_single_round import first_round
from test_sc26a_hud import local


def wait(pred, seconds=3):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        if pred():return
        time.sleep(.005)
    raise AssertionError('wait expired')


def start_decision(s):
    v,d,o=first_round()[0]; inc=max(range(len(d['scores'])),key=d['scores'].__getitem__)
    row=P.S.configured_row(36,20,P.S.DEFAULT_DIALS,'play');row['phaseGains']=dict.fromkeys(P.S.PHASES,0.)
    out=[]; errors=[]
    def run():
        try:out.append(s.decide(dict(d,sc25View=v,sc25Observation=o),inc,'beginning',0,None,row,1))
        except Exception as ex:errors.append(ex)
    t=threading.Thread(target=run,daemon=True);t.start();return t,out,errors,inc


def test_settings_backward_compatible():
    c=P.defaults();assert c['clockMode']=='rounds' and c['realtimeSeconds']==15
    old={k:v for k,v in c.items() if k not in ('clockMode','realtimeSeconds')};assert P.validate(old)==c
    for k,v in [('clockMode','fast'),('realtimeSeconds',-1),('realtimeSeconds',301),('realtimeSeconds',True),('realtimeSeconds',2.5)]:
        with pytest.raises(ValueError):P.validate(dict(c,**{k:v}))
    assert not P.needs_neural(dict(c,clockMode='realtime',realtimeSeconds=0))


def test_timeout_advances_without_browser(tmp_path):
    s=P.Session(tmp_path);s.config=dict(P.defaults(),clockMode='realtime',realtimeSeconds=1)
    t,out,errors,inc=start_decision(s);wait(lambda:s.pending is not None)
    p=s.snapshot();assert p['remainingSeconds']==1 and p['clockMode']=='realtime'
    serial=p['pending']['id'];t.join(3)
    assert not t.is_alive() and not errors and out[0][0]==inc and not out[0][1]
    assert out[0][4]['orderSource']=='timeout' and out[0][4]['clockModeAtSelection']=='realtime'
    with pytest.raises(ValueError):s.choose(serial,inc)
    assert s.snapshot()['pending'] is None


def test_rounds_pause_resume_and_choice(tmp_path):
    s=P.Session(tmp_path);s.config=dict(P.defaults(),clockMode='realtime',realtimeSeconds=1)
    t,out,errors,inc=start_decision(s);wait(lambda:s.pending is not None)
    p=s.snapshot()['pending'];deadline=s.deadline
    s.set_clock('realtime');assert s.deadline==deadline # same mode cannot reset clock
    s.set_clock('rounds');assert s.snapshot()['remainingSeconds'] is None
    time.sleep(1.05);assert t.is_alive() and s.pending['id']==p['id']
    s.set_clock('realtime');assert s.snapshot()['remainingSeconds']==1
    alt=next(x['index'] for x in p['choices'] if x['index']!=inc);s.choose(p['id'],alt);t.join(2)
    assert not errors and out[0][0]==alt and out[0][4]['orderSource']=='player'
    assert out[0][4]['playerOverride'] and len(s.clock_events)==2


def test_zero_window_and_autonomous(tmp_path):
    for config,source in [(dict(P.defaults(),clockMode='realtime',realtimeSeconds=0),'timeout'),(dict(P.defaults(),manual=[],mode='math'),'auto')]:
        s=P.Session(tmp_path);s.config=config
        t,out,errors,inc=start_decision(s);t.join(2)
        assert not t.is_alive() and not errors and out[0][0]==inc and out[0][4]['orderSource']==source


def test_late_selection_does_not_win_deadline_race(tmp_path):
    s=P.Session(tmp_path);s.config=dict(P.defaults(),clockMode='realtime',realtimeSeconds=30)
    t,out,errors,inc=start_decision(s);wait(lambda:s.pending is not None)
    # Hold the lock while making the deadline expire, before the worker wakes.
    with s.cv:
        serial=s.pending['id'];s.deadline=time.monotonic()-1
        with pytest.raises(ValueError):s.choose(serial,inc)
        assert s.answer==(inc,'timeout')
        s.set_clock('rounds')
    t.join(2);assert not errors and out[0][4]['orderSource']=='timeout' and out[0][4]['clockModeAtSelection']=='realtime'


def test_clock_http_and_browser(local):
    import os,re
    s,url=local;html=urlopen(url).read().decode();assert 'Game pace' in html and 'Realtime' in html
    token=json.loads(re.search(r'<script[^>]+id="boot">(.*?)</script>',html,re.S).group(1))['token']
    def post(mode,auth=True):
        return urlopen(Request(url+'/api/clock',data=json.dumps({'mode':mode}).encode(),headers={'X-SC26-Token':token if auth else 'wrong'},method='POST'))
    with pytest.raises(HTTPError) as e:post('realtime',False)
    assert e.value.code==403
    with post('realtime') as r:assert json.load(r)['ok']
    assert s.snapshot()['remainingSeconds']==15
    with post('rounds') as r:assert json.load(r)['ok']
    assert s.pending['id']==5 and s.answer is None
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
        page.locator('#decision').wait_for();assert 'Rounds' in page.locator('#clockStatus').inner_text()
        page.locator('#liveClock').click();page.wait_for_function("document.getElementById('clockStatus').textContent.includes('Realtime')")
        assert s.current_clock()=='realtime' and s.pending['id']==5 and s.answer is None
        deadline=s.deadline;page.locator('#replayTab').click();page.locator('#hudTab').click();assert s.deadline==deadline
        page.locator('#liveClock').click();page.wait_for_function("document.getElementById('clockStatus').textContent.includes('Rounds')")
        assert s.pending['id']==5 and s.answer is None and s.deadline is None and not errors,errors
        browser.close()


def test_three_round_realtime_campaign_no_user_or_model(tmp_path,monkeypatch):
    from test_sc25_game_smoke import native_fixture
    initial=native_fixture(monkeypatch);old=P.G.Game
    class Game(old):
        def call(self,op,**kw):
            if op=='start':return initial
            return super().call(op,**kw)
    monkeypatch.setattr(P.G,'Game',Game)
    # Native receipts are newline-terminated; the old fixture omits the last newline.
    campaign=P.G.campaign
    def terminated(folder,*args,**kwargs):
        r=campaign(folder,*args,**kwargs)
        with (folder/'records.jsonl').open('a',encoding='utf-8') as f:f.write('\n')
        return r
    monkeypatch.setattr(P.G,'campaign',terminated)
    monkeypatch.setattr(P.T.S.B.S,'law_hashes',lambda:{})
    monkeypatch.setattr(P.T.X.P,'source_hashes',lambda:{})
    monkeypatch.setattr(P.T.X,'source_hashes',lambda:{})
    monkeypatch.setattr(P.T.A,'load_reader',lambda _:pytest.fail('Manual math delegation loaded neural model'))
    s=P.Session(tmp_path);s.start(dict(P.defaults(),clockMode='realtime',realtimeSeconds=0,turns=3))
    s.worker.join(15);assert s.status=='COMPLETE',s.snapshot()
    r=json.loads((s.folder/'report.json').read_text());run=r['runs'][0]
    assert r['modelCalls']==0 and r['precheck']['status']=='NOT_REQUIRED'
    assert run['summary']['player']['timeouts']==18 and run['summary']['player']['orders']==0
    assert run['game']['replayTransitions']==57 and r['smokeChecks']['play']['clockReceipts']=='PASS'
    assert all(d['appliedWinner']==d['incumbent'] and d['orderSource']=='timeout' for d in run['decisions'])
    assert s.snapshot()['replay'] and len(s.snapshot()['rounds'])==3
    assert len(s.snapshot()['committedOrders'])==18
