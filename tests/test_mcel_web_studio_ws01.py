"""WS01 canonical foundation regression, updated for WS02 project enrollment."""
import ast
import json
from pathlib import Path
from urllib.parse import urlsplit

from main_computer.mcel_application_packages import build_application_package_catalog
from main_computer.mcel_applications_registry import read_registry, resolve_presentation
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_web_studio_application import compile_web_studio, render_web_studio_page
from main_computer.mcel_icon import get_icon

ROOT = Path(__file__).resolve().parents[1]


def test_canonical_package_and_bounded_project_authority():
    catalog = build_application_package_catalog(ROOT)
    package = next(p for p in catalog.packages if p.app_id == 'web-studio')
    assert package.valid, package.errors
    ir = compile_web_studio(ROOT)
    assert ir['application']['appId'] == 'web-studio'
    assert not ir['layouts']
    assert {c['id'] for c in ir['capabilities']} == {'capability:project-reader','capability:project-writer'}
    assert len(ir['intents']) == 32 and len(ir['effects']) == 31
    assert len(ir['surfaces']) == 1


def test_independent_launcher_and_presentation():
    registry = read_registry(ROOT)
    apps = {a['id']: a for a in registry['apps'] + registry['runtimeApps']}
    assert apps['web-studio']['route'] == '/applications/web-studio'
    assert apps['web-studio']['mount'] == 'semantic' and apps['web-studio']['launcher']
    assert apps['website-builder']['mount'] == 'legacy'
    assert apps['website-builder']['route'] == '/applications/website-builder'
    assert resolve_presentation(registry, 'web-studio')['eligible']
    assert get_icon('application.web-studio')['label'] == 'Web Studio'
    shell = render_applications_shell_candidate(ROOT, canonical_promoted=True)
    assert 'data-app="web-studio"' in shell and 'data-app="website-builder"' in shell
    assert 'href="/applications/web-studio"' in shell
    assert 'href="/applications/website-builder"' in shell


def test_dispatch_contract_from_source():
    # Execute the actual pure dispatch resolver without importing the full game-dependent SPA.
    source = ROOT / 'main_computer/viewport_route_dispatch.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    names = {'_SEMANTIC_CANONICAL_APPLICATIONS', '_semantic_canonical_route'}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names or
             isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)]
    scope = {'urlsplit': urlsplit}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), scope)
    resolve = scope['_semantic_canonical_route']
    for prefix in ('applications', 'app', 'apps'):
        assert resolve(f'/{prefix}/web-studio') == ('web-studio', None)
    assert resolve('/applications/web-studio/unknown') is None
    assert resolve('/applications/website-builder') is None
    dispatch = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'dispatch_get')
    branches = [n for n in ast.walk(dispatch) if isinstance(n, ast.If) and ast.unparse(n.test) == "name == 'web-studio'"]
    assert len(branches) == 1
    assert 'render_web_studio_page()' in ast.unparse(branches[0].body[1])


def test_host_uses_own_bootstrap_and_shared_presentation():
    html = render_web_studio_page(ROOT)
    assert 'McelWebStudioBootstrap.start()' in html
    assert 'mcel-application-presentation-selection' in html
    assert 'website-builder.js' not in html
    assert 'WebsiteBuilderRuntimeBindings' not in html


def test_isolated_browser_mount_dispose_and_remount():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as p:
        browser, _ = launch_semantic_browser(p)
        try:
            page = browser.new_page(viewport={'width': 1360, 'height': 900})
            errors = []
            requests = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: requests.append(r.url))
            # Simulate transport failure only: the canonical host must remain mounted and report failure.
            html=render_web_studio_page(ROOT).replace('</head>', '<script>window.fetch=async()=>{throw Error("Offline test transport")}</script></head>',1)
            page.set_content(html, wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            assert page.evaluate('window.__mcelWorkbench.appId') == 'web-studio'
            assert 'Refresh websites' in page.locator('#mcel-workbench').inner_text()
            assert any(r['disposition']=='failed' for r in page.evaluate('window.__mcelWorkbench.app.receipts()'))
            assert page.evaluate('McelSemanticOperationalRuntime.inspectMount(document.getElementById("mcel-workbench")).composition') == 'verified-workspace'
            page.evaluate('window.__mcelWorkbench.app.unmount()')
            assert page.evaluate('McelSemanticOperationalRuntime.inspectMount(document.getElementById("mcel-workbench"))') is None
            assert page.evaluate('McelWebStudioBootstrap.start()') is True
            page.evaluate('window.__mcelWorkbench.app.unmount()')
            assert not errors, errors
            assert not any('/api/applications/websites' in r for r in requests)
        finally:
            browser.close()
