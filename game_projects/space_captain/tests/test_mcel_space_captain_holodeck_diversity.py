"""SC29J7D4: sample mechanics, native receipts, and actual input path (mock GPU)."""
from copy import deepcopy
from threading import RLock
import shutil
import pytest
from game_projects.space_captain.mcel_space_captain_diversity import SAMPLE, FAMILIES, generate_composed
from game_projects.space_captain.tools import mcel_space_captain_holodeck_acceptance as q
from game_projects.space_captain.tests.test_mcel_space_captain_holodeck_generation import observation
from game_projects.space_captain.tests.test_mcel_space_captain_encounter_3d import GPU_FIXTURE, SCRIPTS


def traverse(scenario, path):
    at=0
    for i in path:at=scenario['nodes'][at]['choices'][i]['next']
    return scenario['nodes'][at]

@pytest.mark.parametrize('family', FAMILIES)
def test_generated_objective_and_consequences(family):
    source=observation();before=deepcopy(source)
    plan=generate_composed(source,1,family);sc=plan['queue'][0];spec=FAMILIES[family]
    assert source==before and plan==generate_composed(source,1,family)
    assert sc['id']!=generate_composed(source,2,family)['selected']
    good=traverse(sc,q.terminal_path(sc,'complete'))['encounter']
    bad=traverse(sc,q.terminal_path(sc,'failed'))['encounter']
    assert all(good[k]>=v for k,v in spec['goal'].items())
    assert all(good[k]<=v for k,v in spec.get('maximum',{}).items())
    assert not (all(bad[k]>=v for k,v in spec['goal'].items()) and all(bad[k]<=v for k,v in spec.get('maximum',{}).items()))
    for n in sc['nodes']:
        assert n['encounter']['serviceSupplies']>=0
        assert all(v>=0 for k,v in n['encounter'].items() if k!='completed')
        for c in n['choices']:
            assert c['action'] in sc['layout']
            assert sc['nodes'][c['next']]['ticks']==n['ticks']-1
    assert set(sc['layout'])=={c['action'] for n in sc['nodes'] for c in n['choices']}

@pytest.mark.skipif(not shutil.which('node'),reason='Node required')
def test_full_native_sample(tmp_path):
    actions=[];families=[]
    for alliance in (False,True):
        n=q.Native(q.AUTHORITY) if alliance else q.Native()
        try:
            folder=tmp_path/str(alliance);folder.mkdir();surf=q.load_surface()
            s=q.Session(n,folder,62028417,'focal-ai',0,16,surf.project,surf.changed,q.atomic_json)
            q.act(s,'travel',s.views[0]['arrivalEncounter']['target'] if alliance else 11)
            h=q.Host.__new__(q.Host);h.session=s;h.lock=RLock();identity=q.state_identity(s);state=deepcopy(s.state)
            for family in (('alliance',) if alliance else SAMPLE[:-1]):
                s.diversity_family=family if family in FAMILIES else None
                plan=h.holodeck_request({'op':'generate'})['plan'];sc=plan['queue'][0]
                for end in ('complete','failed'):
                    path=q.terminal_path(sc,end);receipt=h.holodeck_request(dict(op='grade',plan=plan['id'],id=sc['id'],actions=path,elapsedMs=0))
                    assert receipt['result']==end and q.state_identity(s)==identity and s.state==state
                    if end=='complete':actions.append(tuple(x['action'] for x in receipt['trajectory']));families.append(family)
            assert s.verify()==len(s.records)
        finally:n.close()
    # Receipts use human-readable labels; labels and objectives must differ,
    # not merely generated identifiers or shuffled station positions.
    assert families==list(SAMPLE) and len(set(actions))==10

@pytest.mark.skipif(not shutil.which('node') or not shutil.which('chromium'),reason='Native Node and Chromium required')
def test_composed_browser_input(tmp_path):
    pw=pytest.importorskip('playwright.sync_api');n=q.Native()
    try:
        surf=q.load_surface();s=q.Session(n,tmp_path,62028417,'focal-ai',0,16,surf.project,surf.changed,q.atomic_json)
        q.act(s,'travel',11);h=q.Host.__new__(q.Host);h.session=s;h.lock=RLock();identity=q.state_identity(s)
        with pw.sync_playwright() as p:
            browser=p.chromium.launch(executable_path=shutil.which('chromium'),headless=True)
            try:
                page=browser.new_page(viewport={'width':1280,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_content('<div class="sc-map"><div class="sc-instruments"></div></div>')
                page.expose_function('fixtureRequest',lambda body:h.holodeck_request(body))
                page.add_script_tag(content=GPU_FIXTURE+'''\nwindow.__scQuestionReady=Promise.resolve();window.__scQuestionToken='fixture';window.fetch=async (url,options)=>({ok:true,json:async()=>await fixtureRequest(JSON.parse(options.body))});''')
                for name in ('gameplay-pack-runtime.js','scene-viewer.js','mcel-space-captain-encounter-3d.js','mcel-space-captain-holodeck.js'):
                    page.add_script_tag(content=(SCRIPTS/name).read_text(encoding='utf-8'))
                for i,family in enumerate(FAMILIES):
                    s.diversity_family=family
                    panel=page.get_by_role('dialog',name='Holodeck')
                    if i:panel.get_by_role('button',name='Generate another scenario').click()
                    else:page.get_by_role('button',name='Holodeck',exact=True).click()
                    scene=panel.locator('[data-encounter3d="ready"]');scene.wait_for(timeout=15000)
                    plan=s.holodeck_plan;sc=plan['queue'][0];assert sc['family']==family
                    assert scene.get_attribute('data-scenario-id')==sc['id'];assert not panel.locator('[data-move]').count()
                    at=steps=0
                    for j in q.terminal_path(sc,'complete'):
                        node=sc['nodes'][at];steps+=q.walk_to_choice(panel,node,j);at=node['choices'][j]['next']
                    assert steps>0;panel.locator('[data-grade="complete"]').wait_for(timeout=10000)
                    assert s.rehearsals[-1]['family']==family and q.state_identity(s)==identity
                panel.get_by_role('button',name='Close',exact=True).click()
                assert not errors and not panel.locator('canvas').count()
            finally:browser.close()
    finally:n.close()
