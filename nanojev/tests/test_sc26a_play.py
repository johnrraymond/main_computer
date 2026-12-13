import copy
import json
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import pytest
from tools import nanojev_sc26a_play as P
from test_sc25_game_smoke import native_fixture
from test_sc25a_single_round import MockReader, first_round


def wait(pred, timeout=15):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        if pred():return
        time.sleep(.01)
    raise AssertionError('test wait timed out')


def test_settings():
    c=P.defaults();assert P.validate(c)==c
    for k,v in [('turns',2),('seed',True),('manual',['military','military']),('mode','other'),('dials',{}),('targetsPP',{'beginning':float('nan'),'middle':33,'endgame':51})]:
        with pytest.raises(ValueError):P.validate(dict(c,**{k:v}))


def test_manual_choice_and_stale_frontier(tmp_path):
    s=P.Session(tmp_path);s.config=P.defaults();s.config['mode']='math'
    v,d,o=first_round()[0];inc=max(range(len(d['scores'])),key=d['scores'].__getitem__)
    row=P.S.configured_row(36,20,P.S.DEFAULT_DIALS,'play');row['phaseGains']=dict.fromkeys(P.S.PHASES,20.)
    out=[];thr=threading.Thread(target=lambda:out.append(s.decide(dict(d,sc25View=v,sc25Observation=o),inc,'beginning',0,None,row,1)),daemon=True);thr.start()
    wait(lambda:s.pending);p=s.snapshot()['pending'];assert p['recommended']==inc
    with pytest.raises(ValueError):s.choose(p['id']+1,inc)
    with pytest.raises(ValueError):s.choose(p['id'],-1)
    alt=next(i['index'] for i in p['choices'] if i['index']!=inc);s.choose(p['id'],alt);thr.join(2)
    assert out[0][0]==alt and out[0][4]['playerOverride'] and out[0][4]['orderSource']=='player'
    assert not out[0][4]['strategicChanged'] and not out[0][4]['executionChanged']
    with pytest.raises(ValueError):s.choose(p['id'],inc)


def test_full_play_gate_and_replay(tmp_path,monkeypatch):
    native_fixture(monkeypatch);reader=MockReader();reader.identity={'fixture':True}
    monkeypatch.setattr(P.T.S.B.S,'law_hashes',lambda:{})
    monkeypatch.setattr(P.T.X.P,'source_hashes',lambda:{})
    monkeypatch.setattr(P.T.X,'source_hashes',lambda:{})
    monkeypatch.setattr(P.T.A,'load_reader',lambda args:reader)
    c=P.defaults();c.update(turns=3,mode='math',targetsPP=dict.fromkeys(P.S.PHASES,0),manual=['ruler'])
    s=P.Session(tmp_path);s.start(c);wait(lambda:s.pending or s.status=='BLOCKED');assert s.pending,s.snapshot()
    assert s.snapshot()['precheck']=='PASS' and s.snapshot()['calibration']=='PASS'
    p=s.pending;alt=next(x['index'] for x in p['choices'] if x['index']!=p['math']);s.choose(p['id'],alt);s.set_auto(True)
    s.worker.join(15);assert s.status=='COMPLETE',s.snapshot()
    r=json.loads((s.folder/'report.json').read_text());assert r['smokeChecks']['play']['playerReceipts']=='PASS'
    assert r['runs'][0]['game']['replayTransitions']==57 and r['runs'][0]['summary']['player']['overrides']==1
    assert r['runs'][0]['modelCalls']==0 and r['modelCalls']==r['precheck']['modelCalls']
    assert s.snapshot()['replay'] and len(s.snapshot()['rounds'])==3
    assert 'AI recommendation' in (s.folder/'replay.html').read_text()
    import os, shutil
    if os.getenv('SC26_PLAY_TEST_REPLAY'):shutil.copyfile(s.folder/'replay.html',os.environ['SC26_PLAY_TEST_REPLAY'])


def test_http_local_token(tmp_path):
    s=P.Session(tmp_path);server=P.server_for(s);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url=f'http://127.0.0.1:{server.server_port}'
    try:
        html=urlopen(url).read().decode();assert 'Run precheck and start game' in html and '__BOOT__' not in html
        assert json.load(urlopen(url+'/api/state'))['status']=='READY'
        for req in [Request(url+'/api/start',data=b'{}',method='POST'),Request(url+'/api/state',headers={'Host':'evil.invalid'})]:
            with pytest.raises(HTTPError) as e:urlopen(req)
            assert e.value.code==403
        with pytest.raises(HTTPError) as e:urlopen(url+'/../AGENTS.md')
        assert e.value.code==404
    finally:server.shutdown();server.server_close();thread.join(2)


def test_browser_play(tmp_path,monkeypatch):
    import os
    executable=os.getenv('SC26_PLAY_CHROMIUM')
    if not executable:pytest.skip('Set SC26_PLAY_CHROMIUM for real browser smoke')
    from playwright.sync_api import sync_playwright
    native_fixture(monkeypatch);reader=MockReader();reader.identity={'fixture':True}
    monkeypatch.setattr(P.T.S.B.S,'law_hashes',lambda:{})
    monkeypatch.setattr(P.T.X.P,'source_hashes',lambda:{})
    monkeypatch.setattr(P.T.X,'source_hashes',lambda:{})
    monkeypatch.setattr(P.T.A,'load_reader',lambda args:reader)
    s=P.Session(tmp_path);server=P.server_for(s);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url=f'http://127.0.0.1:{server.server_port}'
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=executable,args=['--no-sandbox']);page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            bridge_mode=bool(os.getenv('SC26_PLAY_BROWSER_BRIDGE'))
            if bridge_mode:
                def bridge(path,opts):
                    request=Request(url+path,data=opts.get('body','').encode() if opts.get('method')=='POST' else None,headers=opts.get('headers',{}),method=opts.get('method','GET'))
                    try:
                        with urlopen(request) as response:return dict(status=response.status,body=response.read().decode())
                    except HTTPError as ex:return dict(status=ex.code,body=ex.read().decode())
                page.expose_function('testHTTP',bridge)
                page.evaluate("()=>{window.fetch=async (path,opts={})=>{let r=await window.testHTTP(path,opts);return {ok:r.status===200,json:async()=>JSON.parse(r.body)}};}")
                page.set_content(urlopen(url).read().decode())
            else:page.goto(url)
            page.locator('#turns').fill('3');page.locator('#mode').select_option('math')
            for phase in P.S.PHASES:page.locator('#target-'+phase).fill('0')
            page.locator('#start').click();page.locator('#decision').wait_for(state='visible',timeout=30000)
            assert 'ruler' in page.locator('#heading').inner_text() and page.locator('#network svg').count()==1
            page.locator('#orders input[type=radio]').nth(1).check();page.locator('#commit').click()
            page.locator('#auto').click();page.locator('#replay').wait_for(state='visible',timeout=30000)
            if bridge_mode:
                assert page.locator('#replay').get_attribute('href')=='/replay.html'
                page.close();page=browser.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(urlopen(url+'/replay.html').read().decode())
            else:
                page.locator('#replay').click();page.wait_for_url('**/replay.html')
            assert 'AI recommendation' in page.locator('#decisions').inner_text()
            page.locator('#playback').click();page.wait_for_timeout(1200);assert page.locator('#round').input_value()=='1'
            assert not errors,errors;browser.close()
    finally:s.close();server.shutdown();server.server_close();thread.join(2)
