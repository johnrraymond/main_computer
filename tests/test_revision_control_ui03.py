"""UI03: native semantic working unit with real isolated Git service and hook.
The browser-to-dispatch bridge substitutes only HTTP transport, never Git or authorization.
"""
from pathlib import Path
from contextlib import ExitStack
from urllib.parse import urlsplit
import json
import os
import time
import pytest
from main_computer.mcel_revision_control_application import compile_revision_control, render_revision_control_page
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace
from main_computer.viewport_routes_revision_service import dispatch
from main_computer.revision_service import RevisionError
from test_revision_control_main02a import checkout
from test_revision_control_main02b import unlock
from test_revision_control_main02e import install, SECRET
from test_revision_service_revctrl02b1 import git

ROOT = Path(__file__).resolve().parents[1]
# The Git fixture deliberately replaces the user home. A real browser must
# retain its normal launch environment, particularly on Windows.
BROWSER_HOME = {k: os.environ.get(k) for k in ('HOME','USERPROFILE','XDG_CONFIG_HOME')}


def test_changes_working_unit_contract():
    ir=compile_revision_control(ROOT)
    assert len(ir['effects'])==112 and len(ir['intents'])==126
    plan=plan_semantic_workspace(ir,ROOT)
    workspace=next(z for z in plan['zones'] if z['id']=='workspace')
    members=next(v['members'] for v in workspace['modeVariants'] if v['equals']=='changes')
    assert [v.rsplit('.',1)[-1] for v in members]==['changes','changes-preview','changes-advanced']
    assert not any(x['equals']=='changes' for x in workspace['modeSubtabs'])
    nodes={n['id'].rsplit('.',1)[-1]:n for n in ir['surfaces'][0]['nodes']}
    assert nodes['preserve-selected']['enabledWhen']
    for n in ('preserve-precise','shelf-selected','archive-selected'):
        assert nodes[n]['enabledWhen']


@pytest.mark.parametrize('blocked',[False,True])
def test_rendered_commit_uses_real_hook(checkout,blocked,monkeypatch):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    s,root,p=checkout;p=unlock(s,p);install(root)
    # Exclude hook and secret fixture from the changed-file list, without
    # modifying the checked-in ignore rules.
    (root/'.git/info').mkdir(exist_ok=True)
    (root/'.git/info/exclude').write_text('.githooks/\nlocal.secrets\n')
    (root/'local.secrets').write_bytes(SECRET+b'\n')
    (root/'both.txt').write_bytes(SECRET+b'\n' if blocked else b'clean selected bytes\n')
    (root/'old.txt').write_bytes(b'unrelated staged bytes\n');git(root,'add','old.txt')
    before=git(root,'rev-parse','HEAD').strip().decode();requests=[];errors=[];operations=[];navigations=[];navigation_requests=[];crashes=[]
    def bridge(path,body):
        u=urlsplit(path);requests.append((path,body))
        try:status,value=dispatch(s,'POST' if body is not None else 'GET',u.path,u.query,body)
        except RevisionError as exc:status=exc.status;value={'ok':False,'code':exc.code,'message':str(exc)}
        if u.path.endswith('/execute') and status<400:
            operations.append(value['operation']['id'])
        return {'status':status,'value':value}
    html=render_revision_control_page(ROOT,initial_view='changes').replace('window.__mcelAppMountReady=McelRevisionControlBootstrap.start();','')
    with ExitStack() as browser_stack:
        with monkeypatch.context() as browser_env:
            for key,value in BROWSER_HOME.items():
                if value is None:browser_env.delenv(key,raising=False)
                else:browser_env.setenv(key,value)
            pw=browser_stack.enter_context(sync_playwright())
            browser,browser_source=launch_semantic_browser(pw)
        page=browser.new_page(viewport={'width':1560,'height':1000})
        # Explicitly finish startup navigation before installing the fixture.
        # No external URL or real network transport is needed.
        address='about:blank'
        page.goto(address,wait_until='load')
        context_events=[]
        cdp=page.context.new_cdp_session(page)
        cdp.on('Runtime.executionContextDestroyed',lambda event:context_events.append({'destroyed':event.get('executionContextId')}))
        cdp.on('Runtime.executionContextsCleared',lambda _:context_events.append({'cleared':True}))
        cdp.send('Runtime.enable')
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('framenavigated',lambda frame:navigations.append(frame.url) if frame==page.main_frame else None)
        page.on('crash',lambda _:crashes.append('page crashed'))
        def observe_request(request):
            if request.is_navigation_request() and request.frame==page.main_frame:
                navigation_requests.append({'url':request.url,'method':request.method})
        page.on('request',observe_request)
        try:
            page.expose_function('revisionFixtureApi',bridge)
            page.set_content(html,wait_until='load')
            assert page.url==address
            context_events.clear()
            page.evaluate('''() => {
              window.confirm=()=>true;
              const get=id=>JSON.parse(document.getElementById(id).textContent);
              const port=McelRevisionControlPorts.create({confirm:()=>true,fetcher:async(path,opts)=>{
                const r=await revisionFixtureApi(path,opts.body?JSON.parse(opts.body):null);
                return {ok:r.status<400,status:r.status,json:async()=>r.value};
              }});
              const ir=get('mcel-workbench-ir');ir.states.find(s=>s.id==='state:view').initial='changes';
              window.app=McelSemanticOperationalRuntime.mount(document.getElementById('mcel-workbench'),ir,{capabilities:port,presentation:'expert',workspacePlan:get('mcel-workbench-plan'),labelGeneratedNodes:true,expectedAppId:'revision-control'});
            }''')
            def execute(n,args=None):
                # Do not keep a DevTools Runtime.callFunctionOn awaiting the
                # whole browser->Python->Git->browser promise. Keep the task
                # and settlement in the page, just as a normal UI action does.
                # A lost document still fails; never retry an intent here.
                page.evaluate('''([n,a])=>{
                    const task={intent:n,settled:false};window.__ui03Task=task;
                    task.promise=app.execute("intent:"+n,a).then(
                        value=>{task.value=value;task.settled=true;},
                        error=>{task.error=String(error);task.settled=true;});
                }''',[n,args or {}])
                handle=page.wait_for_function('()=>window.__ui03Task?.settled===true',timeout=120000)
                handle.dispose()
                outcome=page.evaluate('()=>({value:window.__ui03Task.value,error:window.__ui03Task.error})')
                assert not outcome.get('error'),outcome
                result=outcome['value'];assert result['disposition'] in ('completed','selected','transitioned'),result
            def read(n):return page.evaluate('n=>app.readState("state:"+n)',n)
            def node(n):return page.locator(f'[data-mcel-node="surface-node:revision-control.{n}"]')
            execute('load-projects');execute('choose-project',{'key':p['id']});execute('read-context');execute('observe-review');execute('refresh-operation-result');execute('load-changes')
            assert not node('changes-preview-review').is_visible()
            rows=read('changes');key=next(r['id'] for r in rows if r['title']=='both.txt')
            execute('choose-file',{'key':key});execute('preview-diff');execute('toggle-file');assert [r['title'] for r in read('basket')]==['both.txt']
            execute('preserve-selected',{'message':'UI03 selected commit','source':'worktree'})
            r=read('review');assert r['scope']=='changes-preview' and r['targets']=='1 exact path(s) · both.txt' and r['message']=='UI03 selected commit' and r['source']=='Working files'
            assert 'will run on approval' in r['hook'] and 'passed' not in r['hook'].lower()
            assert git(root,'rev-parse','HEAD').strip().decode()==before
            assert node('changes-preview-approve').is_visible() and not node('changes-advanced-approve').is_visible()
            assert 'Approve and commit selected files' in node('changes-preview-approve').inner_text()
            node('changes-preview-approve').locator('button').click()
            page.wait_for_function('()=>app.readState("state:review")?.status==="SUBMITTED"')
            assert not node('changes-preview-approve').is_visible()
            end=time.monotonic()+120
            while time.monotonic()<end:
                execute('refresh-operation-result');execute('observe-review');result=read('operation-progress')
                if result['phase'] in ('succeeded','failed','recovery'):break
                page.wait_for_timeout(150)
            assert node('changes-preview-run').is_visible()
            if blocked:
                assert result['phase']=='failed' and 'refused' in result['hook'].lower() and not result['revision'],result
                assert git(root,'rev-parse','HEAD').strip().decode()==before
            else:
                assert result['phase']=='succeeded' and result['hook']=='Passed' and result['files']=='1 committed path(s)',result
                assert result['revision']==git(root,'rev-parse','HEAD').strip().decode()!=before
                assert git(root,'show','HEAD:both.txt')==b'clean selected bytes\n'
            assert git(root,'show','HEAD:old.txt')==b'original\n' and git(root,'show',':old.txt')==b'unrelated staged bytes\n'
            assert sum(path.endswith('/execute') for path,body in requests)==1
            assert not errors,errors
            assert not crashes and not navigations and not navigation_requests and page.url==address, (navigations,navigation_requests,crashes)
            assert not context_events,context_events
        except Exception as exc:
            # Read the existing operation without resubmitting a commit.
            observed=[]
            for op in operations:
                try:
                    _,value=dispatch(s,'GET','/api/revision/operations/'+op,'')
                    record=value['operation'];observed.append({k:record.get(k) for k in ('id','state','code')})
                except Exception as read_error:
                    observed.append({'id':op,'read_error':type(read_error).__name__})
            diagnostics={'browser':browser_source,'url':page.url,'navigations':navigations,
                         'navigation_requests':navigation_requests,'crashes':crashes,'context_events':context_events,
                         'page_errors':errors,'operations':observed,
                         'api_requests':[path for path,_ in requests]}
            raise AssertionError('UI03 browser lifecycle: '+json.dumps(diagnostics,ensure_ascii=False)) from exc
        finally:
            page.close();browser.close()
