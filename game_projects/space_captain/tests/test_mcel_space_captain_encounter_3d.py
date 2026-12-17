"""SC29J7D: native plan, real browser DOM/input, and explicitly mocked GPU.
The --browser integration command is the real WebGL/HTTP qualification;
this fixture verifies the input and lifecycle even on machines with no GPU.
"""
import json
import shutil
from threading import RLock
import pytest
from game_projects.space_captain.mcel_space_captain_play import Native, ROOT, load_surface, atomic_json
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Session, Host
from game_projects.space_captain.tools.mcel_space_captain_arrival_integration import AUTHORITY, state_identity, walk_to_choice, act
from game_projects.space_captain.tools.mcel_space_captain_holodeck_acceptance import terminal_path

SCRIPTS=ROOT/'game_projects/webgl-demo/web/scripts'

GPU_FIXTURE=r'''(() => {
    const original=HTMLCanvasElement.prototype.getContext;
    const stats=window.fixtureGpu={draws:0,vertices:0,deleted:0};
    const methods={NO_ERROR:0,getError:()=>0,createShader:()=>({}),createProgram:()=>({}),createBuffer:()=>({}),getShaderParameter:()=>true,getProgramParameter:()=>true,getAttribLocation:(_,name)=>['a_position','a_normal','a_color'].indexOf(name),getUniformLocation:()=>({}),bufferData:(_,data)=>{stats.vertices=data.length/10;},drawArrays:(_,first,count)=>{if(count>0)stats.draws++;},deleteBuffer:()=>{stats.deleted++;}};
    const gl=new Proxy(methods,{get:(obj,key)=>key in obj?obj[key]:typeof key==='string'&&key.toUpperCase()===key?1:()=>{}});
    HTMLCanvasElement.prototype.getContext=function(kind,...args){return kind==='webgl'?gl:original.call(this,kind,...args);};
})();'''

@pytest.mark.skipif(not shutil.which('node'),reason='Native Node authority required')
@pytest.mark.parametrize('end',['complete','bypass','failed'])
@pytest.mark.parametrize('context',['alliance','ordinary-flight','ordinary-default'])
def test_native_plan_spatial_browser_input(tmp_path,end,context):
    if end=='bypass' and context=='alliance': pytest.skip('Battery bypass is a rescue path')
    repair='bypass' if end=='bypass' else 'main'
    end='complete' if end=='bypass' else end
    playwright=pytest.importorskip('playwright.sync_api')
    executable=shutil.which('chromium') or shutil.which('chromium-browser')
    if not executable:pytest.skip('Chromium executable unavailable; run real --browser integration with your installed browser')
    native=Native(AUTHORITY) if context!='ordinary-default' else Native()
    try:
        surface=load_surface();session=Session(native,tmp_path,62028417,'focal-ai',0,16,surface.project,surface.changed,atomic_json)
        if context=='ordinary-flight':
            assert session.views[0]['captain']['systemId']==5
            assert session.views[0]['arrivalEncounter']['target']!=11
            act(session,'travel',11)
            assert session.views[0]['captain']['activity']['to']==11
        host=Host.__new__(Host);host.session=session;host.lock=RLock();before=state_identity(session)
        with playwright.sync_playwright() as p:
            browser=p.chromium.launch(executable_path=executable,headless=True)
            try:
                page=browser.new_page(viewport={'width':1280,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_content('<div class="sc-map"><div class="sc-instruments"></div></div>')
                page.expose_function('fixtureRequest',lambda data:host.holodeck_request(data))
                page.add_script_tag(content=GPU_FIXTURE+'''\nwindow.__scQuestionReady=Promise.resolve();window.__scQuestionToken='fixture';window.fetch=async (url,options)=>{if(url!='/api/holodeck')throw Error('Unexpected endpoint');return {ok:true,json:async()=>await fixtureRequest(JSON.parse(options.body))};};''')
                for name in ('gameplay-pack-runtime.js','scene-viewer.js','mcel-space-captain-encounter-3d.js','mcel-space-captain-holodeck.js'):
                    page.add_script_tag(content=(SCRIPTS/name).read_text(encoding='utf-8'))
                page.get_by_role('button',name='Holodeck',exact=True).click()
                panel=page.get_by_role('dialog',name='Holodeck');scene=panel.locator('[data-encounter3d="ready"]');scene.wait_for(timeout=10000)
                plan=session.holodeck_plan;scenario=plan['queue'][0];assert scenario['kind']==('contested-alliance' if context=='alliance' else 'spatial-rescue')
                if context=='ordinary-flight':
                    assert (plan['facts']['origin'],plan['facts']['target'],plan['facts']['context'])==(5,11,'committed-arrival')
                assert scene.get_attribute('data-scenario-id')==scenario['id']
                assert int(scene.get_attribute('data-vertices'))>0
                assert page.evaluate('fixtureGpu.draws')>0
                # No remote action from the spawn point, and E cannot advance the graph.
                assert not panel.locator('[data-move]').count();scene.locator('canvas').press('e')
                assert not panel.get_by_text('Navigation drill only',exact=False).count()
                assert not session.rehearsals
                at=0;steps=0
                for j in terminal_path(scenario,end,repair):
                    node=scenario['nodes'][at];steps+=walk_to_choice(panel,node,j);at=node['choices'][j]['next']
                assert steps>0
                panel.locator(f'[data-grade="{end}"]').wait_for(timeout=10000)
                assert session.rehearsals[-1]['result']==end
                assert state_identity(session)==before
                panel.get_by_role('button',name='Generate another scenario').click()
                scene.wait_for(timeout=10000)
                assert session.holodeck_generation==2
                assert scene.get_attribute('data-scenario-id')!=scenario['id']
                panel.get_by_role('button',name='Close',exact=True).click()
                assert not panel.locator('canvas').count()
                page.wait_for_function('fixtureGpu.deleted>=2')
                assert not errors,errors
            finally:browser.close()
    finally:native.close()


@pytest.mark.skipif(not shutil.which('node'),reason='Native Node authority required')
def test_default_host_includes_renderer_and_generates_rescue(tmp_path):
    native=Native()
    try:
        surface=load_surface();session=Session(native,tmp_path,62028417,'focal-ai',0,16,surface.project,surface.changed,atomic_json)
        # Exercise actual host script assembly, not just the browser fixture's
        # manually loaded scripts; normal startup must include both adapters.
        host=Host(session,lambda _:('<html><body></body></html>',{},{}),json.dumps)
        try:
            html=host.html.decode('utf-8')
            assert 'window.MainComputerEncounterGraphics = Object.freeze' in html
            assert 'global.MainComputerEncounter3D=Object.freeze' in html
            plan=host.holodeck_request({'op':'generate'})['plan']
            assert plan['queue'][0]['kind']=='spatial-rescue'
        finally:host.server.server_close()
    finally:native.close()
