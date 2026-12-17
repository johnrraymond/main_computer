"""SC29J7D5: compositional viability, native receipts and spatial input."""
from copy import deepcopy
from threading import RLock
import shutil
import pytest
from game_projects.space_captain.mcel_space_captain_compound import generate_compound
from game_projects.space_captain.tools import mcel_space_captain_holodeck_acceptance as q
from game_projects.space_captain.tests.test_mcel_space_captain_holodeck_generation import observation
from game_projects.space_captain.tests.test_mcel_space_captain_encounter_3d import GPU_FIXTURE, SCRIPTS


def test_cycle_is_automatic_and_viable():
    view=observation();before=deepcopy(view);seen=set()
    for i in range(1,29):
        plan=generate_compound(view,i);sc=plan['queue'][0];comp=sc['composition']
        assert len(set(sc['components']))==2 and sc['family'] not in seen
        seen.add(sc['family'])
        assert comp['successfulPaths'] and comp['failedPaths'] and len(comp['viableFirstActions'])>=2
        assert len(q.terminal_path(sc,'complete'))>=7
        for n in sc['nodes']:
            state=n['encounter'];assert all(v>=0 for k,v in state.items() if k!='completed')
            if n.get('end')=='complete':
                assert all(state[k]>=v for k,v in sc['goal'].items())
                assert all(state[k]<=v for k,v in sc['maximum'].items())
                assert all(state[k]>0 for k in comp['decay'])
            for c in n['choices']:
                assert c['action'] in sc['layout']
                new=sc['nodes'][c['next']];assert new['ticks']==n['ticks']-1
                assert new['encounter']['serviceSupplies']<=state['serviceSupplies']
                for link in comp['crossDependencies']:
                    if c['action']=='compose-'+link['action']:
                        required=link['requires'];assert state.get(required,0)>=1 or required in state['completed']
    assert view==before and len(seen)==28
    assert generate_compound(view,1)==generate_compound(view,1)
    assert generate_compound(view,29)['queue'][0]['family']==generate_compound(view,1)['queue'][0]['family']


@pytest.mark.skipif(not shutil.which('node'),reason='Node required')
def test_native_ten_compounds(tmp_path):
    n=q.Native()
    try:
        surf=q.load_surface();s=q.Session(n,tmp_path,62028417,'focal-ai',0,16,surf.project,surf.changed,q.atomic_json)
        q.act(s,'travel',11);h=q.Host.__new__(q.Host);h.session=s;h.lock=RLock();s.compound_sample=True
        identity=q.state_identity(s);state=deepcopy(s.state);view=deepcopy(s.views[0]);seen=set()
        for i in range(10):
            plan=h.holodeck_request({'op':'generate'})['plan'];sc=plan['queue'][0]
            assert sc['family'] not in seen and plan['facts']['generation']==i+1;seen.add(sc['family'])
            assert plan['facts']['target']==11 and plan['facts']['fuel']==view['captain']['fuel']
            for end in ('complete','failed'):
                path=q.terminal_path(sc,end);receipt=h.holodeck_request(dict(op='grade',plan=plan['id'],id=sc['id'],actions=path,elapsedMs=0))
                assert receipt['result']==end and receipt['family']==sc['family']
                assert q.state_identity(s)==identity and s.state==state and s.views[0]==view
        assert s.verify()==len(s.records) and len(seen)==10
    finally:n.close()


@pytest.mark.skipif(not shutil.which('node') or not shutil.which('chromium'),reason='Native Node and Chromium required')
def test_compound_browser_input(tmp_path):
    pw=pytest.importorskip('playwright.sync_api');n=q.Native()
    try:
        surf=q.load_surface();s=q.Session(n,tmp_path,62028417,'focal-ai',0,16,surf.project,surf.changed,q.atomic_json)
        q.act(s,'travel',11);h=q.Host.__new__(q.Host);h.session=s;h.lock=RLock();s.compound_sample=True;identity=q.state_identity(s)
        with pw.sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'),headless=True)
            try:
                page=browser.new_page(viewport={'width':1280,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_content('<div class="sc-map"><div class="sc-instruments"></div></div>')
                page.expose_function('fixtureRequest',lambda body:h.holodeck_request(body))
                page.add_script_tag(content=GPU_FIXTURE+'''\nwindow.__scQuestionReady=Promise.resolve();window.__scQuestionToken='fixture';window.fetch=async (url,options)=>({ok:true,json:async()=>await fixtureRequest(JSON.parse(options.body))});''')
                for name in ('gameplay-pack-runtime.js','scene-viewer.js','mcel-space-captain-encounter-3d.js','mcel-space-captain-holodeck.js'):
                    page.add_script_tag(content=(SCRIPTS/name).read_text(encoding='utf-8'))
                for i in range(10):
                    panel=page.get_by_role('dialog',name='Holodeck')
                    if i:panel.get_by_role('button',name='Generate another scenario').click()
                    else:page.get_by_role('button',name='Holodeck',exact=True).click()
                    scene=panel.locator('[data-encounter3d="ready"]');scene.wait_for(timeout=30000)
                    sc=s.holodeck_plan['queue'][0];assert scene.get_attribute('data-scenario-id')==sc['id']
                    assert not panel.locator('[data-move]').count()
                    at=steps=0
                    for j in q.terminal_path(sc,'complete'):
                        node=sc['nodes'][at];steps+=q.walk_to_choice(panel,node,j);at=node['choices'][j]['next']
                    assert steps>0;panel.locator('[data-grade="complete"]').wait_for(timeout=10000)
                    assert s.rehearsals[-1]['family']==sc['family'] and q.state_identity(s)==identity
                    print('MOCK GPU',i+1,sc['family'],steps,flush=True)
                panel.get_by_role('button',name='Close',exact=True).click();assert not errors and not panel.locator('canvas').count()
            finally:browser.close()
    finally:n.close()
