"""GLR08: explicit external binding, canonical UI, and unchanged release identity."""
import json
import shutil
from pathlib import Path
import pytest
from main_computer import web_studio_glr_binding as binding, web_studio_glr_provision as provision
from main_computer import web_studio_glr_contract as contract
from tools import web_studio_runtime_package as cli
from glr_external_fixture import bind_test_package
from test_mcel_web_studio_ws05 import ROOT, SITE, repo, files, inspect, mutate, ok, call
from test_mcel_web_studio_ws02 import BASE


def test_no_implicit_sibling_or_site_path(tmp_path):
    root=tmp_path/'main';root.mkdir()
    sibling=tmp_path/'Backend-Frontend/great-library-runtime';sibling.mkdir(parents=True)
    assert binding.inspect(root)['status']=='unavailable'
    with pytest.raises(ValueError,match='not registered'):provision.package(root)
    inside=root/'runtime/websites/site';inside.mkdir(parents=True)
    for path in (str(inside),'relative/package','//server/share',str(tmp_path)):
        with pytest.raises(ValueError):binding.register(root,path,write=True)
    assert not (root/binding.RELATIVE).exists()


def test_refuse_invalid_registration_without_changing_sites(repo, tmp_path):
    before=files(repo)
    for value in ('relative',str(repo),str(tmp_path/'missing')):
        status,_=mutate(repo,'register-glr-package',package_path=value)
        assert status==400
    status,_=call(repo,BASE+'/runtime',{'site_id':SITE,'revision':inspect(repo)['revision'],'operation':'register-glr-package','confirm':False,'package_path':str(repo)})
    assert status==400 and files(repo)==before
    assert not (repo/binding.RELATIVE).exists()


def test_cli_registration_relocation_and_drift(tmp_path,monkeypatch,capsys):
    root=tmp_path/'installation';root.mkdir()
    source=bind_test_package(ROOT);a=tmp_path/'packages with spaces'/'one';b=tmp_path/'another-location'/'two'
    shutil.copytree(source,a);shutil.copytree(source,b)
    expected=provision.package(ROOT)[0]
    monkeypatch.setattr(cli,'ROOT',root)
    assert cli.main(['register','--path',str(a)])==0
    assert not (root/binding.RELATIVE).exists()
    assert json.loads(capsys.readouterr().out)['write_performed'] is False
    assert cli.main(['register','--path',str(a),'--write'])==0
    assert json.loads(capsys.readouterr().out)['source_digest']==expected['source_digest']
    assert provision.package(root)[0]==expected
    before=(root/binding.RELATIVE).read_bytes()
    bad=tmp_path/'invalid';bad.mkdir()
    with pytest.raises(ValueError):binding.register(root,str(bad),write=True)
    assert (root/binding.RELATIVE).read_bytes()==before
    binding.register(root,str(b),write=True)
    assert provision.package(root)[0]==expected
    shutil.rmtree(a)
    assert cli.main(['inspect'])==0
    assert json.loads(capsys.readouterr().out)['path']==str(b)
    shutil.rmtree(b)
    assert binding.inspect(root)['status']=='unavailable'
    with pytest.raises(ValueError):provision.package(root)


def test_browser_registers_external_package(repo):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_web_studio_application import render_web_studio_page
    source=bind_test_package(ROOT)
    ok(repo,'configure-backend',config=json.dumps({'runtimes':[{'runtime':'great-library'}]}))
    before=files(repo);assert inspect(repo)['runtime_composition']['publication_blocked']
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':1050});errors=[];dialogs=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def confirm(d):dialogs.append(d.message);d.accept()
            page.on('dialog',confirm)
            page.expose_function('wsTestRequest',lambda path,body:call(repo,path,body))
            bridge="""<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>"""
            page.set_content(render_web_studio_page(ROOT).replace('</head>',bridge+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            assert page.evaluate('key=>window.__mcelWorkbench.app.execute("intent:choose-site",{key})',SITE)['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.greatLibrary===true')
            page.get_by_role('tab',name='Backend and content runtime').click()
            form=page.locator('form[data-intent="intent:register-glr-package"]')
            expect(form.locator('button[type=submit]')).to_be_enabled()
            form.locator('[name="package_path"]').fill(str(source))
            form.get_by_role('button',name='Register Great Library package').click()
            page.wait_for_function('path=>window.__mcelWorkbench.app.readState("state:runtime-report")?.packageLocation===path',arg=str(source))
            expect(page.locator('[data-ws-runtime="greatLibrary"]')).to_contain_text('34 HTTP operations')
            assert any('ALL websites' in m for m in dialogs)
            assert binding.package_root(repo)==source and files(repo)==before
            assert not inspect(repo)['runtime_composition']['publication_blocked'] and not errors,errors
        finally:browser.close()
