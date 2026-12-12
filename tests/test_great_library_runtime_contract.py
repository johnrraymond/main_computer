"""GLR07C: package, existing inspector and real gateway HTTP boundary."""
import http.client
import json
import shutil
import threading
import types
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from main_computer import web_studio_glr_contract as glr
from main_computer import web_studio_runtime as runtime
from main_computer import web_studio_runtime_release as release
from test_mcel_web_studio_ws05 import repo, SITE, ROOT, files, inspect, ok, mutate
from test_mcel_web_studio_ws09d9 import declaration
from glr_external_fixture import bind_test_package
from main_computer import web_studio_glr_binding as binding

GLR = {'runtime':'great-library'}


def test_package_contract():
    v = glr.contract(bind_test_package(ROOT))
    assert v['status']=='described_not_provisioned' and v['production_commerce_enabled'] is False
    assert v['database_image']=='postgres:16-alpine'
    assert v['configuration']['secret_names']==['GLR_DB_PASSWORD']
    assert set(v['persistent_volumes'])=={'database','assets','monetary_fence'}
    assert len(v['routes'])==sum(len(ops) for ops in v['openapi']['paths'].values())==34
    rows={(r['method'],r['path']):r for r in v['routes']}
    assert rows[glr.UPLOAD]['request_bytes']==12*1024**2
    assert all(rows[k]['response_bytes']==8*1024**2 for k in glr.DOWNLOADS)
    assert rows['POST','/api/v1/culturecoin/purchases']['binding']=='commerce_locked'
    assert rows['GET','/api/v1/operator/status']['binding']=='internal'
    assert rows['GET','/api/v1/auth/scope']['binding']=='website'


def test_missing_and_damaged_contract(tmp_path,monkeypatch):
    root=tmp_path/'main';root.mkdir();target=tmp_path/'external'/'package'
    assert glr.inspect(root)['status']=='unavailable'
    shutil.copytree(bind_test_package(ROOT),target)
    binding.register(root,str(target),write=True)
    assert glr.inspect(root)['status']=='described_not_provisioned'
    p=target/'contracts/openapi-v1.json';p.write_bytes(p.read_bytes()+b' ')
    assert glr.inspect(root)['status']=='unavailable'


def test_project_inspector_no_side_effect(repo):
    source=bind_test_package(repo)
    ok(repo,'configure-backend',config=json.dumps({'runtimes':[GLR]})); before=files(repo)
    v=inspect(repo)
    assert v['config']=={'runtimes':[GLR]}
    assert v['packaged_runtime_contracts']['great-library']==glr.contract(source)
    assert not v['runtime_composition']['publication_blocked'] and v['runtime_composition']['execution']=='packaged_local_remote_admitted'
    assert files(repo)==before
    ok(repo,'configure-backend',config=json.dumps({'runtimes':[]}))
    assert inspect(repo)['packaged_runtime_contracts']=={}


@pytest.mark.parametrize('path',['/api/v1/publications','/api/v1/{resource}','/{prefix}/v1/anything','/API/V1'])
def test_namespace_collision_refused(repo,path):
    row=declaration()['runtimes'][0];row['base_path']='/';row['routes']=[{'method':'GET','path':path,'name':'collision','source':row['entry']}]
    before=files(repo)
    status,value=mutate(repo,'configure-backend',config=json.dumps({'runtimes':[row,GLR]}))
    assert status==400 and 'reserved /api/v1' in value['error']
    assert files(repo)==before
    assert runtime.validate_composition({'runtimes':[row]})


def gateway_context():
    ctx={};exec(compile(release.GATEWAY,'<gateway>','exec'),ctx);return ctx


@pytest.mark.parametrize('method,path',[('POST','/api/v1/culturecoin/purchases'),('PUT','/api/v1/editions/{eid}/offering'),('GET','/api/v1/operator/status'),('GET','/readyz')])
def test_gateway_refuses_nonwebsite_routes(method,path):
    app=types.SimpleNamespace(SiteServerHandler=BaseHTTPRequestHandler)
    with pytest.raises(ValueError,match='Unadmitted'):
        gateway_context()['attach'](app,{'runtimes':[{'runtime':'great-library','service':'runtime-great-library','routes':[{'method':method,'path':path}],'source_digest':'a'*64}]},'receipt')


def test_gateway_route_specific_byte_limits():
    limit=1024**2; servers=[]; ports={}; counts=[]; witness='receipt'
    def server(cls):
        s=ThreadingHTTPServer(('127.0.0.1',0),cls);servers.append(s);threading.Thread(target=s.serve_forever,daemon=True).start();return s.server_port
    class Common(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def send(self,body,code=200):
            self.send_response(code);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    class Backend(Common):
        def do_POST(self):
            body=self.rfile.read(int(self.headers['Content-Length']));counts.append(len(body));self.send(str(len(body)).encode())
        def do_GET(self):
            self.send(b'x'*(8*limit+int('too-big' in self.path)))
    def ready(kind):
        class Witness(Common):
            def do_GET(self):self.send(json.dumps({'receipt':witness,'runtime':kind,'source_digest':'a'*64}).encode())
        return Witness
    class Web(Common):
        def _send_json(self,v,code=200):self.send(json.dumps(v).encode(),code)
        def do_GET(self):self.send(b'static')
    def row(kind,service,routes):return {'runtime':kind,'service':service,'source_digest':'a'*64,'routes':[{'method':method,'path':path} for method,path in routes]}
    rows=[row('great-library','runtime-great-library',[glr.UPLOAD,*sorted(glr.DOWNLOADS),('POST','/api/v1/auth/challenge')]),row('fastapi','runtime-fastapi',[('POST','/api/custom/upload'),('GET','/api/custom/download')])]
    ctx=gateway_context()
    try:
        for r in rows:
            ports[r['service'],8080]=server(Backend);ports[r['service'],8081]=server(ready(r['runtime']))
        ctx['http']=types.SimpleNamespace(client=types.SimpleNamespace(HTTPConnection=lambda host,port,timeout:http.client.HTTPConnection('127.0.0.1',ports[host,port],timeout=timeout),HTTPException=http.client.HTTPException))
        app=types.SimpleNamespace(SiteServerHandler=Web,read_remote_release=lambda:{'ready':True});ctx['attach'](app,{'runtimes':rows,'digest':'d'*64},witness);port=server(app.SiteServerHandler)
        def request(method,path,size=0):
            c=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
            try:
                headers={'Content-Length':str(size)} if size else {}
                body=b'x'*size if size<=12*limit and size else None
                c.request(method,path,body=body,headers=headers);r=c.getresponse();return r.status,r.read()
            finally:c.close()
        assert request('POST','/api/v1/publications/book/editions',12*limit)==(200,str(12*limit).encode())
        assert request('POST','/api/v1/publications/book/editions',12*limit+1)[0]==413
        assert request('GET','/api/v1/editions/book/content')==(200,b'x'*(8*limit))
        assert request('GET','/api/v1/editions/too-big/content')[0]==502
        assert request('GET','/api/custom/download')[0]==502
        for path in ('/api/custom/upload','/api/v1/auth/challenge'):
            c=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
            try:c.request('POST',path,headers={'Content-Length':str(limit+1)});assert c.getresponse().status==413
            finally:c.close()
        assert request('GET','/api/v1/unknown')[0]==404
        assert counts==[12*limit]
    finally:
        for s in servers:s.shutdown();s.server_close()


def test_browser_displays_saved_contract(repo):
    source=bind_test_package(repo)
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_web_studio_application import render_web_studio_page
    from test_mcel_web_studio_ws05 import call
    ok(repo,'configure-backend',config=json.dumps({'runtimes':[GLR]}))
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_function('wsTestRequest',lambda path,body:call(repo,path,body))
            bridge="""<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>"""
            page.set_content(render_web_studio_page(ROOT).replace('</head>',bridge+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            assert page.evaluate('key=>window.__mcelWorkbench.app.execute("intent:choose-site",{key})',SITE)['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:runtime-report")?.greatLibrary===true')
            page.get_by_role('tab',name='Backend and content runtime').click()
            group=page.locator('[data-ws-runtime="greatLibrary"]')
            expect(group).to_contain_text('34 HTTP operations')
            group.get_by_text('API, configuration and transport contract',exact=True).click();group.get_by_text('Full OpenAPI JSON',exact=True).click()
            assert json.loads(group.get_by_role('textbox',name='Great Library OpenAPI JSON').input_value())==glr.contract(source)['openapi']
            assert not errors,errors
        finally:browser.close()
