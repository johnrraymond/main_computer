"""Controller/transport tests use test doubles; live proof is the actual BA06D7 runner."""
import json
import threading
import time
from pathlib import Path
import pytest
from tools.stable_hub_lab.rag_observer import RagSimulation, MISSION_PROMPT, SUPPORTED_PROMPTS


def wait(sim, check):
    end=time.monotonic()+5
    while time.monotonic()<end:
        s=sim.control('status')
        if check(s):return s
        time.sleep(.01)
    raise AssertionError(s)


def successful(*, report_root, observe):
    for i in range(10):
        observe({'kind':'checkpoint','branch':'original','position':i},boundary=True)
    observe({'kind':'rollback','branch':'recovered','from_position':9,'position':5},boundary=True)
    for i in range(6,16):
        observe({'kind':'checkpoint','branch':'recovered','position':i},boundary=True)
    observe({'kind':'workspace_accepted','workspace_sha256':'fixture-digest'},boundary=True)
    return dict(ok=True,native_qemu_btrfs_qualified=True,live_ring0_qualified=True,
                original_committed=9,invalidated_step=6,restored_position=5,corrected_committed=15,
                restart_new_retrieval_calls=0,final_workspace_sha256='fixture-digest',report=str(report_root/'report.json'))


@pytest.mark.parametrize('prompt',SUPPORTED_PROMPTS)
def test_one_prompt_runs_through_rewind_and_returns_control(tmp_path,prompt):
    sim=RagSimulation(tmp_path,runner=successful)
    try:
        started=sim.control('mission',prompt)
        assert started['mode']=='run' and started['events'][0]['prompt']==prompt
        end=wait(sim,lambda s:s['status']!='running')
        assert end['status']=='passed' and end['mode']=='pause' and not end['waiting']
        assert end['events'][-1]['kind']=='mission_finished'
        assert end['events'][-1]['status']=='passed'
        assert len([e for e in end['events'] if e['kind']=='rollback'])==1
        report=json.loads((tmp_path/end['mission']['id']/'mission.json').read_text())
        assert report['mission']['prompt']==prompt and report['result']['ok']
    finally:sim.close()


def test_no_success_without_recovery_proof(tmp_path):
    sim=RagSimulation(tmp_path,runner=lambda **kw:{'ok':True})
    try:
        sim.control('mission',MISSION_PROMPT)
        end=wait(sim,lambda s:s['status']!='running')
        assert end['status']=='failed' and end['events'][-1]['status']=='failed'
        assert not end['result']['ok']
    finally:sim.close()


def test_reject_unknown_prompt_before_runner_and_return_on_failure(tmp_path):
    called=[]
    def fail(**kw):
        called.append(True);raise RuntimeError('private diagnostic')
    sim=RagSimulation(tmp_path,runner=fail)
    try:
        with pytest.raises(ValueError):sim.control('mission','unapproved task')
        assert not called and sim.control('status')['status']=='idle'
        sim.control('mission',MISSION_PROMPT)
        end=wait(sim,lambda s:s['status']!='running')
        assert end['status']=='failed' and end['mode']=='pause'
        assert 'private diagnostic' not in json.dumps(end)
    finally:sim.close()


def test_single_active_prompt(tmp_path):
    gate=threading.Event()
    def run(**kw):
        gate.wait(5);return {'ok':False}
    sim=RagSimulation(tmp_path,runner=run)
    try:
        sim.control('mission',MISSION_PROMPT)
        with pytest.raises(ValueError,match='already active'):sim.control('mission',MISSION_PROMPT)
    finally:gate.set();sim.close()


@pytest.mark.skipif(__import__('os').environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_prompt_send_once_terminal_handoff(tmp_path):
    import shutil
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text().replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text()
    gate=threading.Event();actions=[]
    def run(*,report_root,observe):
        observe(dict(kind='setup',execution_backend='qemu-guest'))
        gate.wait(10)
        def decorate(event,**kw):
            if event['kind'] in ('checkpoint','rollback'):
                event.update(files={},manifest={},checkpoint=str(event['position']),receipt=None,next_query=None)
            observe(event,**kw)
        return successful(report_root=report_root,observe=decorate)
    sim=RagSimulation(tmp_path,runner=run)
    def fixture(_source,req):
        if req['action']!='status':actions.append(req)
        return sim.control(req['action'],req.get('prompt'))
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'))
            try:
                page=browser.new_page(viewport={'width':1400,'height':850})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.expose_binding('ragFixture',fixture)
                page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
                prompt=page.locator('#ba-rag-prompt');send=page.locator('#ba-rag-send')
                expect(prompt).to_be_enabled();page.locator('#ba-rag-example').click();expect(prompt).to_have_value(SUPPORTED_PROMPTS[-1]);send.click()
                expect(prompt).to_be_hidden();expect(send).to_be_disabled();expect(page.locator('#ba-rag-chat')).to_contain_text(SUPPORTED_PROMPTS[-1]);gate.set()
                expect(prompt).to_be_visible();expect(send).to_be_enabled()
                expect(page.locator('#ba-rag-chat')).to_contain_text('Control has returned to you.')
                expect(page.locator('#ba-rag-chat details[data-group^="finished:"]')).to_have_attribute('open','')
                assert actions==[{'action':'mission','prompt':SUPPORTED_PROMPTS[-1]}]
                assert not errors
            finally:browser.close()
    finally:gate.set();sim.close()


def test_http_mission_route_and_authority(tmp_path):
    from urllib.error import HTTPError
    from urllib.request import Request,urlopen
    from tools.byzantine_agent_smoke import Host
    h=Host(tmp_path);h.rag_simulation.runner=successful
    def post(data,token=None):
        req=Request(h.url+'api/rag-simulation',data=json.dumps(data).encode(),headers={
            'Content-Type':'application/json','X-BA-Token':h.token if token is None else token,'Origin':h.url.rstrip('/')})
        with urlopen(req,timeout=10) as r:return json.load(r)
    try:
        for data,token,code in [({'action':'mission','prompt':MISSION_PROMPT},'wrong',403),
                                ({'action':'mission','prompt':'unapproved'},None,400),
                                ({'action':'mission','prompt':MISSION_PROMPT,'topology':'external'},None,400)]:
            with pytest.raises(HTTPError) as e:post(data,token)
            assert e.value.code==code
        assert post({'action':'status'})['status']=='idle'
        post({'action':'mission','prompt':MISSION_PROMPT})
        end=wait(h.rag_simulation,lambda s:s['status']!='running')
        assert end['status']=='passed' and post({'action':'status'})['events'][-1]['kind']=='mission_finished'
    finally:h.close()
