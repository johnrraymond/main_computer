"""UI01A: native semantic contract, plus rendered fixture using the actual revision port.
No network publication, custom renderer or DOM relocation is used.
"""
from pathlib import Path
import json
import re

from main_computer.mcel_revision_control_application import compile_revision_control, render_revision_control_page
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace, verify_semantic_workspace_plan

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'mcel_apps/revision-control/application.js'
PORT = ROOT / 'main_computer/web/applications/scripts/mcel-revision-control-ports.js'


def test_working_units_and_authority():
    ir = compile_revision_control(ROOT)
    assert len(ir['effects']) == 112 and len(ir['intents']) == 126
    assert not ir['layouts']
    plan = plan_semantic_workspace(ir, ROOT)
    verify_semantic_workspace_plan(ir, plan, ROOT)
    zones = {z['id']: z for z in plan['zones']}
    assert set(zones) == {'navigator', 'workspace', 'status'}
    assert [r.rsplit('.', 1)[-1] for r in zones['status']['members']] == ['repository-context', 'activity']
    get_unit = lambda path: json.loads(re.search(r'const UNIT=Object.freeze\((\{.*?\})\);', path.read_text(encoding='utf-8')).group(1))
    units = get_unit(APP)
    assert units == get_unit(PORT) and len(units) == 36 and len(set(units.values())) == 14
    surface = ir['surfaces'][0]
    regions = {r['id'].rsplit('.', 1)[-1]: r for r in surface['interfaceIntent']['regions']}
    nodes = {n['id'].rsplit('.', 1)[-1]: n for n in surface['nodes']}
    for intent, unit in units.items():
        names = [m['ref'].rsplit('.', 1)[-1] for m in regions[unit]['members']]
        assert names.index(intent) < names.index(unit + '-review') < names.index(unit + '-approve') < names.index(unit + '-discard') < names.index(unit + '-run')
        assert nodes[unit + '-approve']['intent']['ref'] == 'intent:approve-plan'
        assert nodes[unit + '-discard']['intent']['ref'] == 'intent:discard-plan'
        assert nodes[unit + '-approve']['visibleWhen']
    assert 'approval' not in regions
    assert {name for name, r in regions.items() if r.get('subviewGroup') == 'remote-sections'} == {'remote', 'remote-publish', 'remote-advanced', 'remote-host'}
    assert nodes['lock-project']['visibleWhen']['equals'] == 'unlocked'
    assert nodes['unlock-project']['visibleWhen']['equals'] == 'locked'
    observer = next(i for i in ir['intents'] if i['id'] == 'intent:observe-review')
    assert observer['risk'] == 'external-read'
    effect = next(e for e in ir['effects'] if e['id'] == 'effect:observe-review.request')
    assert effect['authority']['ref'] == 'capability:revision-observer'


# Real MCEL compiler, workspace planner, renderer and port. In-memory responses
# deliberately isolate the browser presentation from the network and auth gateway.
FIXTURE = r'''() => {
 const get=id=>JSON.parse(document.getElementById(id).textContent),ir=get('mcel-workbench-ir');
 const pid='1'.repeat(32),planId='2'.repeat(32),opId='3'.repeat(32),oid='4'.repeat(40),digest='5'.repeat(64);
 let locked=true,submitted=false,phase='queued',partial=false,posts=[];
 const project=()=>({id:pid,name:'Main Computer',path:'checkout',version:1,locked,archived:false,is_main_computer:true,write_scope_admitted:true});
 const head={head_oid:oid,branch:'main',head_state:'attached'};
 const targets={origin:'github.com/example/main_computer','local-gitea':'localhost:3000/local/main_computer'};
 const response=(v)=>({ok:true,status:200,json:async()=>({ok:true,...v})});
 const port=McelRevisionControlPorts.create({confirm:()=>true,randomKey:()=> 'fixture-key',fetcher:async(path,options)=>{
  const body=options.body?JSON.parse(options.body):null;if(body)posts.push({path,body});
  if(path.startsWith('/api/revision/projects?'))return response({projects:[project()],main_project:project(),next_cursor:null});
  if(path.endsWith('/workspace'))return response({project:project(),head,repository:{supported:true},production_write_scope:!locked});
  if(path.endsWith('/remotes'))return response({project:project(),head,remotes:Object.entries(targets).map(([name,destination])=>({name,preflight_supported:true,push:[{destination}]}))});
  if(path.endsWith('/intents'))return response({plan:{...body,id:planId,digest,expires_at:Date.now()/1000+900,effects:{working_files_written:false,index_changed:false,remote_mutation:true},evidence:{destinations:{origin:{state:'blocked',code:'FIXTURE_BLOCKED'},'local-gitea':{state:'ready',evidence:{target:{destination:targets['local-gitea']},old_oid:oid,new_oid:oid,outgoing_commits:[]}}}}}});
  if(path.endsWith('/execute')){submitted=true;return response({operation:{id:opId,project_id:pid,plan_id:planId,state:phase}});}
  if(path.includes('/operation-list'))return response({project_id:pid,operations:submitted?[{id:opId,kind:'publish_all',state:phase}]:[]});
  if(path.endsWith('/operations/'+opId))return response({operation:{id:opId,project_id:pid,plan_id:planId,state:phase,destinations:{origin:{state:'succeeded',receipt:{already_synchronized:true,verified:true,new_oid:oid,outgoing_count:0}},'local-gitea':partial?{state:'failed',code:'FIXTURE_REFUSED'}:{state:phase,receipt:{verified:phase==='succeeded',new_oid:oid,outgoing_count:179}}},receipt:{kind:'publish_all'}}});
  throw Error('Unexpected fixture route '+path);
 }});
 window.fixture={pid,opId,posts,port,unlock:()=>{locked=false},finish:()=>{phase='succeeded'},partial:()=>{partial=true;phase='failed'}};
 window.fixture.app=McelSemanticOperationalRuntime.mount(document.getElementById('mcel-workbench'),ir,{capabilities:port,presentation:'expert',workspacePlan:get('mcel-workbench-plan'),labelGeneratedNodes:true,expectedAppId:'revision-control'});
}'''


def test_rendered_publication_working_unit():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    html = render_revision_control_page(ROOT, initial_view='remote').replace('window.__mcelAppMountReady=McelRevisionControlBootstrap.start();', '')
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        page = browser.new_page(viewport={'width': 1560, 'height': 1000})
        page.set_default_timeout(5000)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        try:
            page.set_content(html, wait_until='load')
            page.evaluate("window.confirm=()=>true"); page.evaluate(FIXTURE)
            from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
            witness=install_intent_witness(page,"revision-control","UI01A publication fixture",app_owner="fixture")
            def execute(name, args=None):
                result = execute_intent(page,witness,name,args)
                assert result['disposition'] in ('completed', 'selected'), result
            def read(name):
                return page.evaluate('name=>fixture.app.readState("state:"+name)', name)
            def node(name):
                return page.locator(f'[data-mcel-node="surface-node:revision-control.{name}"]')
            execute('load-projects')
            execute('choose-project', {'key': '1'*32})
            execute('read-context'); execute('observe-review'); execute('refresh-operation-result')
            execute('switch-view', {'choice':'remote'})
            page.get_by_text('Publish', exact=True).first.click()
            assert node('unlock-project').is_visible() and not node('lock-project').is_visible()
            assert node('remote-publish-unlock').is_visible() and not node('publish-all').is_visible()
            assert not node('remote-publish-review').is_visible() and not node('remote-publish-approve').is_visible()
            page.evaluate('fixture.unlock()'); execute('read-context')
            assert node('lock-project').is_visible() and not node('unlock-project').is_visible()
            assert node('publish-all').is_visible() and not node('remote-publish-unlock').is_visible()
            node('publish-all').locator('button').click()
            page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="REVIEWED"')
            assert read('review')['scope']=='remote-publish'
            assert node('remote-publish-review').is_visible() and node('remote-publish-approve').is_visible()
            assert node('remote-publish-approve').inner_text() == 'Approve and push to both destinations'
            assert not node('remote-advanced-approve').is_visible()
            order=page.locator('[data-mcel-region="interface-region:revision-control.remote-publish"] [data-mcel-node]').evaluate_all('(els)=>els.map(e=>e.getAttribute("data-mcel-node").split(".").at(-1))')
            assert order.index('publish-all') < order.index('remote-publish-review') < order.index('remote-publish-approve') < order.index('remote-publish-discard')
            assert 'FIXTURE_BLOCKED' in read('review')['evidenceRaw']
            assert 'Blocked' in read('review')['origin'] and 'will not be pushed' in read('review')['origin']
            assert 'verify only' in read('review')['gitea']
            execute('observe-review'); assert read('review')['status']=='REVIEWED'
            node('remote-publish-discard').locator('button').click()
            page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="NO PLAN"')
            assert not node('remote-publish-approve').is_visible()
            node('publish-all').locator('button').click()
            page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="REVIEWED"')
            node('remote-publish-approve').locator('button').click()
            page.wait_for_function('()=>fixture.app.readState("state:review")?.status==="SUBMITTED"')
            assert not node('remote-publish-approve').is_visible() and node('remote-publish-submission').is_visible()
            execute('refresh-operation-result'); execute('observe-review')
            assert read('operation-progress')['phase']=='queued' and node('remote-publish-run').is_visible()
            assert not node('publish-all').is_visible() and node('activity-progress').is_visible()
            page.evaluate('fixture.finish()'); execute('refresh-operation-result'); execute('observe-review')
            result=read('operation-progress'); assert result['phase']=='succeeded'
            assert 'Already synchronized' in result['origin'] and '179 commits' in result['gitea']
            assert node('remote-publish-run').is_visible() and not node('activity-progress').is_visible()
            assert node('publish-all').is_visible()
            page.evaluate('fixture.partial()'); execute('refresh-operation-result')
            assert read('operation-progress')['phase']=='partial' and 'FIXTURE_REFUSED' in read('operation-progress')['gitea']
            posts=page.evaluate('fixture.posts'); assert len(posts)==3 and sum(p['path'].endswith('/execute') for p in posts)==1
            assert posts[-1]['body']=={'digest':'5'*64,'idempotency_key':'fixture-key','confirm':True}
            assert not errors, errors
        finally:
            page.close(); browser.close()
