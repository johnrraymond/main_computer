"""UI04: native working-unit ownership and scoped direct action results."""
import json,re
from pathlib import Path
from main_computer.mcel_revision_control_application import compile_revision_control,render_revision_control_page
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace,verify_semantic_workspace_plan
from test_revision_control_ui01a import FIXTURE
ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'mcel_apps/revision-control/application.js'
PORT=ROOT/'main_computer/web/applications/scripts/mcel-revision-control-ports.js'
def mapping(path,name):
    return json.loads(re.search(r'const '+name+r'=Object.freeze\((\{.*?\})\);',path.read_text(encoding='utf-8')).group(1))
def test_all_working_units_own_their_results():
    ir=compile_revision_control(ROOT); plan=plan_semantic_workspace(ir,ROOT); verify_semantic_workspace_plan(ir,plan,ROOT)
    assert len(ir['effects'])==112 and len(ir['intents'])==126 and not ir['layouts']
    units=mapping(APP,'UNIT');direct=mapping(APP,'DIRECT')
    assert units==mapping(PORT,'UNIT') and direct==mapping(PORT,'DIRECT')
    assert len(units)==36 and len(direct)==23
    surface=ir['surfaces'][0];nodes={n['id'].rsplit('.',1)[-1]:n for n in surface['nodes']}
    regions={r['id'].rsplit('.',1)[-1]:[m['ref'].rsplit('.',1)[-1] for m in r['members']] for r in surface['interfaceIntent']['regions']}
    actual={i['id'].split(':')[1] for i in ir['intents'] if any(b['target']['ref']=='state:result' for b in i.get('resultBindings',[]))}
    assert actual==set(direct)
    for intent,unit in direct.items():
        assert intent in regions[unit]
        assert nodes[unit+'-direct-result']['visibleWhen']['equals']==unit
        assert unit+'-direct-result' in regions[unit]
    for intent,unit in units.items():
        assert nodes[intent].get('enabledWhen') or nodes[intent].get('visibleWhen'),intent
        assert unit+'-approve' in regions[unit]
        assert nodes[unit+'-approve']['labelByState']['labels']
    assert 'operation-result' not in nodes
    assert regions['activity']==['activity-progress','activity']
    assert 'binary-state' in regions['binaries']

def test_direct_result_scoped_in_rendered_workspace():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    fixture=FIXTURE.replace("throw Error('Unexpected fixture route '+path);", """
    if(path.endsWith('/changesets')&&body)return response({changeset:{id:'8'.repeat(32),name:body.name,paths:body.paths}});
    if(path.endsWith('/projects/'+pid+'/lock')){locked=true;return response({project:project()});}
    if(path.endsWith('/projects')&&body)return response({project:{...project(),name:body.name,path:body.path}});
    throw Error('Unexpected fixture route '+path);""")
    fixture=fixture.replace("if(path.endsWith('/intents'))return", """if(path.endsWith('/intents')&&body.kind==='preserve_changeset')return response({plan:{id:planId,digest,kind:'preserve_selected_work',project_id:pid,expected_version:1,expires_at:Date.now()/1000+900,changeset:{id:body.changeset_id,version:body.changeset_version},source:body.source,message:body.message,evidence:{selected:[{path:'file.txt'}],pre_commit_hook:{configured:true}},push:false}});
    if(path.endsWith('/changesets')&&!body)return response({changesets:[{id:'8'.repeat(32),name:'Selection A',paths:['file.txt'],version:1,closed:false}]});
    if(path.endsWith('/intents'))return""")
    fixture=fixture.replace("expectedAppId:'revision-control'}", "expectedAppId:'revision-control',collectionSelectionResets:{'intent:choose-project':['state:result','state:context','state:review','state:operation-progress']}}")
    html=render_revision_control_page(ROOT,initial_view='change-sets').replace('window.__mcelAppMountReady=McelRevisionControlBootstrap.start();','')
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw);page=browser.new_page(viewport={'width':1560,'height':1000});page.set_default_timeout(5000)
        try:
            page.set_content(html,wait_until='load');page.evaluate('window.confirm=()=>true');page.evaluate(fixture)
            def execute(n,args=None):
                r=page.evaluate('([n,a])=>fixture.app.execute("intent:"+n,a)',[n,args or {}]);assert r['disposition'] in ('completed','selected','transitioned'),r
            def read(n):return page.evaluate('n=>fixture.app.readState("state:"+n)',n)
            def node(n):return page.locator(f'[data-mcel-node="surface-node:revision-control.{n}"]')
            execute('load-projects');execute('choose-project',{'key':'1'*32});page.evaluate('fixture.unlock()');execute('read-context');execute('observe-review');execute('refresh-operation-result');execute('switch-view',{'choice':'change-sets'})
            assert not node('change-sets-direct-result').is_visible()
            execute('create-changeset',{'name':'Selection A','paths':'file.txt'})
            r=read('result');assert r['scope']=='change-sets' and r['outcome']=='Request accepted' and 'Selection A' in r['subject'];assert 'Selection A' in r['evidenceRaw']
            assert node('change-sets-direct-result').is_visible();assert not node('repository-context-direct-result').is_visible()
            execute('load-changesets');execute('choose-changeset',{'key':'8'*32});execute('preserve-changeset',{'message':'Commit named selection','source':'worktree'})
            review=read('review');assert review['scope']=='change-sets' and review['targets']=='1 exact path(s) · file.txt'
            assert review['hook'].startswith('Incumbent pre-commit hook will run')
            assert node('change-sets-approve').is_visible() and not node('changes-preview-approve').is_visible()
            assert 'change-set commit' in node('change-sets-approve').inner_text()
            execute('discard-plan');assert not node('change-sets-approve').is_visible()
            execute('switch-view',{'choice':'repositories'});assert not node('repositories-direct-result').is_visible()
            execute('register-project',{'name':'Other checkout','path':'other'})
            assert read('result')['scope']=='repositories' and node('repositories-direct-result').is_visible()
            assert not node('change-sets-direct-result').is_visible()
            execute('lock-project');assert read('result')['scope']=='repository-context';assert node('repository-context-direct-result').is_visible()
            execute('choose-project',{'key':''});assert not node('repository-context-direct-result').is_visible()
            assert page.evaluate('fixture.posts.length')==4
        finally:browser.close()
