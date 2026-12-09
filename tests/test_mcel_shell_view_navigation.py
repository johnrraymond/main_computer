"""MCA12B: shared route authority and embedded view continuity.

No live backend, provider, or consequential operation is used.
"""
import ast
from pathlib import Path
from urllib.parse import urlsplit, quote
import json
import re

import pytest
from main_computer.mcel_navigation_contract import TASK_MANAGER_VIEW_TABS, task_manager_navigation_routes
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_semantic_other_apps_host import render_semantic_page

ROOT = Path(__file__).resolve().parents[1]


def isolated_functions(path, assignments, functions):
    tree = ast.parse((ROOT / path).read_text(encoding='utf-8'))
    nodes = [node for node in tree.body if
             (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in assignments for t in node.targets)) or
             (isinstance(node, ast.FunctionDef) and node.name in functions)]
    ns = {'urlsplit': urlsplit, 're': re, 'TASK_MANAGER_VIEW_TABS': TASK_MANAGER_VIEW_TABS}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, 'exec'), ns)
    return ns


def test_admission_dispatch_and_host_share_route_declaration():
    state = isolated_functions('main_computer/viewport_state.py', {
        'APPLICATION_ROUTE_PREFIXES', 'APPLICATION_ROUTE_NAMES', 'APPLICATION_ROUTE_ALIASES',
        'APPLICATION_ROUTE_DEFAULT', 'APPLICATION_TASK_MANAGER_TABS',
        'APPLICATION_WEBSITE_BUILDER_ROUTE', 'APPLICATION_WEBSITE_BUILDER_SITE_RE'}, {
        '_application_route_parts', '_website_builder_route_site_id', '_application_route_target'})
    dispatch = isolated_functions('main_computer/viewport_route_dispatch.py', {
        '_SEMANTIC_CANONICAL_APPLICATIONS', '_SEMANTIC_TASK_TABS'}, {'_semantic_canonical_route'})
    assert state['APPLICATION_TASK_MANAGER_TABS'] == set(TASK_MANAGER_VIEW_TABS)
    assert dispatch['_SEMANTIC_TASK_TABS'] is TASK_MANAGER_VIEW_TABS
    for prefix in ('applications', 'apps', 'app'):
        for suffix, view in TASK_MANAGER_VIEW_TABS.items():
            path = f'/{prefix}/task-manager/{suffix}'
            assert state['_application_route_target'](path) == 'task-manager'
            assert dispatch['_semantic_canonical_route'](path) == ('task-manager', view)
        assert state['_application_route_target'](f'/{prefix}/task-manager/invalid') is None
        assert dispatch['_semantic_canonical_route'](f'/{prefix}/task-manager/invalid') is None
    routes = task_manager_navigation_routes()
    assert routes['operations'] == '/applications/task-manager/operations'
    shell = render_applications_shell_candidate(canonical_promoted=True)
    catalog = json.loads(re.search(r'id="mcel-applications-shell-registry" type="application/json">(.*?)</script>', shell).group(1))
    assert catalog['viewRoutes']['task-manager'] == routes
    assert 'navigationRoutes:'+json.dumps(routes) in render_semantic_page('task-manager', promoted=True)


def test_shell_view_navigation_preserves_child_and_history():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    origin = 'http://mcel-navigation.test'
    base = '/applications/task-manager'
    shell = render_applications_shell_candidate(canonical_promoted=True)
    pages = {suffix: render_semantic_page('task-manager', promoted=True, initial_view=view)
             for suffix, view in TASK_MANAGER_VIEW_TABS.items()}
    pages[''] = render_semantic_page('task-manager', promoted=True)
    def serve(route):
        url = urlsplit(route.request.url)
        if route.request.is_navigation_request() and url.path.startswith(base):
            if 'mcel-shell-child=1' in url.query:
                suffix = url.path[len(base):].lstrip('/')
                route.fulfill(status=200, content_type='text/html', body=pages[suffix])
            else:
                route.fulfill(status=200, content_type='text/html', body=shell)
        else:
            route.fulfill(status=503, content_type='application/json', body='{"error":{"code":"TEST_INERT"}}')
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            page.route(origin+'/**', serve)
            page.goto(origin+base)
            frame = page.frame_locator('#mcel-shell-frame')
            frame.locator('[data-value="operations"][role="button"]').wait_for()
            child = page.locator('#mcel-shell-frame').element_handle().content_frame()
            child.wait_for_function('!!window.__mcelWorkbench')
            child.evaluate('window.__mountWitness = window.__mcelWorkbench.app')
            initial_child = child.url
            initial_src = page.locator('#mcel-shell-frame').get_attribute('src')
            for view in ('operations', 'cpu-gpu', 'connections'):
                if view == 'operations':
                    frame.locator(f'[data-value="{view}"][role="button"]').click()
                elif view == 'cpu-gpu':
                    receipt=child.evaluate('v=>__mcelWorkbench.app.execute("intent:switch-view",{choice:v})',view)
                    assert receipt['disposition']=='completed',receipt
                else:
                    child.evaluate('''v=>{const s=document.querySelector('[data-mcel-navigation-state-adapter]');s.value=v;s.dispatchEvent(new Event('change',{bubbles:true}));}''',view)
                page.wait_for_url(origin+task_manager_navigation_routes()[view])
                child.wait_for_function('view => __mcelWorkbench.app.readState("state:view")===view', arg=view)
                assert child.url == initial_child
                assert page.locator('#mcel-shell-frame').get_attribute('src') == initial_src
                assert child.evaluate('__mountWitness === __mcelWorkbench.app')
            assert page.evaluate('typeof __mcelApplicationsShell.navigateView')=='undefined'
            assert page.evaluate('()=>__mcelApplicationsShell.registerViewNavigation(window,()=>true)') is None
            refused=child.evaluate('()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"invalid"})')
            assert refused['disposition']=='refused-before-attempt'
            page.go_back()
            child.wait_for_function('__mcelWorkbench.app.readState("state:view")==="cpu-gpu"')
            assert child.evaluate('__mountWitness === __mcelWorkbench.app')
            page.go_forward()
            child.wait_for_function('__mcelWorkbench.app.readState("state:view")==="connections"')
            assert child.evaluate('__mountWitness === __mcelWorkbench.app')
            page.reload()
            frame.locator('[data-value="connections"][role="button"]').wait_for()
            new_child = page.locator('#mcel-shell-frame').element_handle().content_frame()
            new_child.wait_for_function('__mcelWorkbench.app.readState("state:view")==="connections"')
        finally:
            browser.close()


def test_embedded_view_bridge_with_real_shell_and_runtime():
    """Real DOM/JS in srcdoc, with history recording instead of HTTP navigation."""
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={'width': 1280, 'height': 800})
            page.set_content(render_applications_shell_candidate(), wait_until='load')
            page.evaluate('''html => {
                window.historyWitness=[];
                history.pushState=(state, unused, href)=>historyWitness.push({state,href});
                __mcelApplicationsShell.select('task-manager',true);
                document.querySelector('#mcel-shell-frame').srcdoc=html;
            }''', render_semantic_page('task-manager', promoted=True))
            frame = page.frame_locator('#mcel-shell-frame')
            frame.locator('[data-value="operations"][role="button"]').wait_for()
            child = page.locator('#mcel-shell-frame').element_handle().content_frame()
            child.wait_for_function('!!window.__mcelWorkbench')
            child.evaluate('''() => {
                window.__mountWitness=__mcelWorkbench.app;
                window.childHistoryWrites=0;
                history.pushState=()=>childHistoryWrites++;
            }''')
            for view in ('operations','cpu-gpu','connections'):
                frame.locator(f'[data-value="{view}"][role="button"]').click()
                child.wait_for_function('view=>__mcelWorkbench.app.readState("state:view")===view',arg=view)
                assert child.evaluate('__mountWitness===__mcelWorkbench.app')
                assert child.evaluate('childHistoryWrites') == 0
                assert page.evaluate('historyWitness.at(-1).href').endswith('mcel-view='+quote(task_manager_navigation_routes()[view], safe=''))
            assert page.evaluate('typeof __mcelApplicationsShell.navigateView')=='undefined'
            assert page.evaluate('()=>__mcelApplicationsShell.registerViewNavigation(window,()=>true)') is None
            refused=child.evaluate('()=>__mcelWorkbench.app.execute("intent:switch-view",{choice:"not-admitted"})')
            assert refused['disposition']=='refused-before-attempt' 
            page.evaluate('__mcelApplicationsShell.select("task-manager",true)')
            child.wait_for_function('__mcelWorkbench.app.readState("state:view")==="server-processes"')
            assert child.evaluate('__mountWitness===__mcelWorkbench.app')
            child.evaluate('__mcelWorkbench.app.unmount()')
            assert child.evaluate('''async()=>{try{await __mcelWorkbench.app.execute("intent:switch-view",{choice:"operations"});return false;}catch(e){return String(e).includes("disposed");}}''')
        finally:
            browser.close()
