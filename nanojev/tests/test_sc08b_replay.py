"""Replay actual GS01 checkpoint format with injected scores (no GPU)."""
import json,hashlib,os,shutil,threading
from urllib.request import urlopen
from urllib.error import HTTPError
import pytest
from tools import nanojev_sc08b_gs01 as G
from tools import nanojev_sc08b_replay as R
from test_sc08b_gs01 import rpc,config,injected

@pytest.fixture
def recorded(tmp_path,rpc):
    p=config();p.update(schema=G.SCHEMA,sources={'lab.js':hashlib.sha256((R.LAB/'lab.js').read_bytes()).hexdigest()},screenScenarios=list(G.SCENARIOS),arithmeticAblations=list(G.ARITHMETIC_METHODS),methods=list(G.METHODS),randomSeeds=list(G.RANDOM_SEEDS),screenTurns=2)
    G.M.sealed(tmp_path/'plan.json',G.H.digest(p),p)
    spec=next(s for s in G.specs(p,'pilot') if s['id']=='supply-F')
    G.campaign(p,spec,tmp_path/'worlds'/spec['id'],object(),injected)
    return tmp_path

def test_replay(recorded):
    store=R.ReplayStore(recorded);assert store.list()[0]['steps']==38
    data=store.load('supply-F');assert data['complete'] and data['verifiedSteps']==38
    assert len(data['frames'])==39 and data['frames'][-1]['state']['t']==2
    assert any(f.get('decision',{}).get('source')=='committed' for f in data['frames'])
    cp=recorded/'worlds/supply-F/checkpoints'
    for f in data['frames'][1:]:
        p=R.read(cp/f"step-{f['step']:08d}.json")['payload']
        assert f['state']==p['state'] and f['memory']==p['memory']
    for f in sorted(cp.glob('step-*.json'))[23:]:f.unlink()
    data=store.load('supply-F');assert not data['complete'] and data['verifiedSteps']==23
    f=cp/'step-00000023.json';original=f.read_bytes();r=R.read(f);r['payload']['state']['t']=999;f.write_text(json.dumps(r))
    with pytest.raises(ValueError,match='Payload hash mismatch'):store.load('supply-F')
    r['hash']=R.digest(r['payload']);f.write_text(json.dumps(r))
    with pytest.raises(ValueError,match='Broken state'):store.load('supply-F')
    f.write_bytes(original);(cp/'step-00000002.json').unlink()
    with pytest.raises(ValueError,match='Missing or out-of-order'):store.load('supply-F')

def test_browser(recorded):
    pytest.importorskip('playwright.sync_api')
    from playwright.sync_api import sync_playwright
    with R.ThreadingHTTPServer(('127.0.0.1',0),R.handler(R.ReplayStore(recorded))) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();url=f'http://127.0.0.1:{server.server_port}/'
        try:
            with pytest.raises(HTTPError) as e:urlopen(url+'api/replay?run=..%2Ftest')
            assert e.value.code==409
            with pytest.raises(HTTPError) as e:urlopen(url+'plan.json')
            assert e.value.code==404
            with sync_playwright() as pw:
                executable=os.environ.get('SC07_CHROMIUM') or shutil.which('chromium') or shutil.which('chrome')
                browser=pw.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox'] if executable else [])
                page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                # Test rendering offline: the sandbox blocks browser loopback navigation.
                # Exercise the real HTTP server with urllib, then use its exact bytes.
                def fetch(path):
                    with urlopen(url+path) as response:return response.read().decode()
                html=fetch('')
                for name in ('lab.js','exams.js','policy.js','replay.js'):
                    html=html.replace(f'<script src="{name}"></script>', '<script>'+fetch(name)+'</script>').replace(f'<script src="/{name}"></script>', '<script>'+fetch(name)+'</script>')
                data={'/api/campaigns':json.loads(fetch('api/campaigns')),'/api/replay?run=supply-F':json.loads(fetch('api/replay?run=supply-F'))}
                page.set_content('<script>const replies='+json.dumps(data).replace('</','<\\/')+';window.fetch=async p=>({ok:true,json:async()=>replies[p]});</script>'+html)
                page.wait_for_function("document.querySelector('#rp-position')?.textContent.includes('state 0/38')",timeout=5000)
                assert page.locator('#polity option').count()==3 and page.locator('#map [data-node]').count()==12
                assert page.locator('#execute').is_disabled() and page.locator('#delegate').is_disabled()
                page.click('#rp-next');assert 'state 1/38' in page.locator('#rp-position').inner_text()
                assert 'selectedKey' in page.locator('#rp-decision').inner_text()
                page.click('#rp-nextturn');assert 'state 19/38' in page.locator('#rp-position').inner_text()
                page.select_option('#polity','2');page.select_option('#role',index=2);page.check('#observer')
                page.click('#rp-prevturn');assert 'state 0/38' in page.locator('#rp-position').inner_text()
                page.locator('#rp-seek').evaluate('(e)=>{e.value=38;e.dispatchEvent(new Event("input"));}')
                assert 'completed turns 2/2' in page.locator('#rp-position').inner_text()
                page.select_option('#rp-speed','100');page.click('#rp-play');page.wait_for_function("Number(document.querySelector('#rp-seek').value)>0");page.click('#rp-play')
                assert not errors,errors
                browser.close()
        finally: server.shutdown();thread.join(timeout=10)
