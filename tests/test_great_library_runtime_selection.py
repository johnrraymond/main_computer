"""GLR07B: selection only; real saved-project authority, no service creation."""
import json
import pytest
from main_computer import web_studio_runtime as runtime
from main_computer import website_project_manifest as websites
from main_computer import web_studio_publishing as publishing
from main_computer import web_studio_runtime_release as release
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws05 import repo, SITE, ROOT, BASE, call, files, inspect, mutate, ok, project
from test_mcel_web_studio_ws09d9 import declaration

GLR = {'runtime': 'great-library'}


def test_selection_round_trip_and_composition(repo, monkeypatch):
    beta = project(repo, 'beta-site')
    custom = declaration()['runtimes']
    config = {'runtimes': custom + [GLR]}
    monkeypatch.setattr(release, 'capture', lambda *a: pytest.fail('Packaged selection must not capture source'))
    result = ok(repo, 'configure-backend', config=json.dumps(config))
    assert result['receipt']['verified'] is False
    evidence = result['runtime']['runtime_composition']
    assert evidence == {'format': 'composition', 'runtimes': config['runtimes'], 'execution': 'packaged_provisioning_required', 'publication_blocked': True}
    assert json.loads(project(repo)['builder'])['backend'] == config
    before = files(repo)
    assert inspect(repo)['runtime_composition'] == evidence
    assert files(repo) == before and project(repo, 'beta-site') == beta
    assert not (websites.load_website_project(repo, SITE).path / 'backend').exists()
    websites.save_website_project_files(repo, SITE, css='/* saved */')
    assert inspect(repo)['config'] == config
    ok(repo, 'configure-backend', config=json.dumps({'runtimes': []}))
    assert inspect(repo)['runtime_composition']['execution'] == 'static'


@pytest.mark.parametrize('rows', [[GLR, GLR], [dict(GLR, entry='backend/fake.py')], [dict(GLR, image='untrusted')], [dict(GLR, routes=[])], [dict(GLR, config={'password':'x'})], [{'runtime':'unregistered-package'}]])
def test_invalid_package_declarations_refused(repo, rows):
    before = files(repo)
    assert mutate(repo, 'configure-backend', config=json.dumps({'runtimes': rows}))[0] == 400
    assert files(repo) == before


def test_publication_refused_before_external_effects(repo, monkeypatch):
    ok(repo, 'configure-backend', config=json.dumps({'runtimes': [GLR]}))
    monkeypatch.setattr(publishing.api, 'target', lambda *a: pytest.fail('Reached remote controller'))
    monkeypatch.setattr(publishing, 'load_local_platform_registry', lambda *a, **k: pytest.fail('Reached local placement'))
    before = files(repo)
    for lane in ('dev', 'remote-prod'):
        status, value = call(repo, BASE+'/publishing', {'site_id':SITE, 'revision':project(repo)['revision'], 'operation':'plan', 'lane':lane})
        assert status == 400, value
        assert ('not admitted' if lane=='dev' else 'External Great Library package is not registered') in value['error']
    with pytest.raises(websites.WebsiteProjectError, match='not admitted'):
        release.capture(websites.load_website_project(repo, SITE))
    assert files(repo) == before


def test_browser_package_selection(repo):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser, _ = launch_semantic_browser(pw)
        try:
            page = browser.new_page(viewport={'width':1440,'height':1050})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('dialog', lambda d: d.accept())
            page.expose_function('wsTestRequest', lambda path, body: call(repo,path,body))
            bridge = '''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',bridge+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            def run(n,a={}):return page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.site==="alpha-site"')
            page.get_by_role('tab',name='Backend and content runtime').click()
            form = page.locator('form[data-intent="intent:configure-runtimes"]')
            checkbox = form.locator('[name="greatLibrary"]')
            submit = form.get_by_role('button',name='Save runtime selection')
            expect(submit).to_be_enabled()
            checkbox.check()
            expect(form.locator('[data-ws-runtime="greatLibrary"]')).to_contain_text('Local or remote publication provisions this runtime')
            assert json.loads(form.locator('[name="config"]').input_value()) == {'runtimes':[GLR]}
            submit.click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.greatLibrary===true')
            assert inspect(repo)['config']=={'runtimes':[GLR]}
            expect(checkbox).to_be_checked()
            assert run('inspect-runtime')['disposition']=='completed'
            expect(checkbox).to_be_checked()
            checkbox.uncheck();submit.click()
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.greatLibrary===false')
            assert inspect(repo)['config']=={'runtimes':[]}
            assert not errors, errors
        finally:
            browser.close()



def test_missing_package_blocks_publication_before_effects(repo, monkeypatch):
    from main_computer import web_studio_glr_contract as contract
    from main_computer import web_studio_glr_provision as provision
    from test_mcel_web_studio_ws06 import files as all_files

    ok(repo, 'configure-backend', config=json.dumps({'runtimes': [GLR]}))
    before = all_files(repo)
    report = inspect(repo)
    assert report['packaged_runtime_contracts']['great-library']['status'] == 'unavailable'
    assert report['runtime_composition']['publication_blocked'] is True
    assert report['configuration_only'] is True
    monkeypatch.setattr(publishing.api, 'target', lambda *a: pytest.fail('Reached remote controller'))
    monkeypatch.setattr(publishing, 'load_local_platform_registry', lambda *a, **k: pytest.fail('Reached local placement'))
    monkeypatch.setattr(provision, 'prepare', lambda *a, **k: pytest.fail('Reached package preparation'))
    for lane in ('local', 'remote-prod', 'dev'):
        status, value = call(repo, BASE+'/publishing', {'site_id':SITE, 'revision':project(repo)['revision'], 'operation':'plan', 'lane':lane})
        assert status == 400, value
        assert ('not admitted' if lane == 'dev' else 'External Great Library package is not registered') in value['error']
    assert all_files(repo) == before and not provision.bound(repo, SITE)
