"""Published visits are read-only observations, not a deployment or snapshot."""
import json
import os
from pathlib import Path
from contextlib import contextmanager, ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit
import pytest
from main_computer import website_project_manifest as w
from main_computer import web_studio_publishing as pub
from main_computer.local_platform_registry import load_local_platform_registry, save_local_platform_registry
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws02 import BASE, call, seed, ROOT

SITE = 'alpha-site'
URL = BASE + '/publishing'


def visit(repo, lane, site=SITE):
    return call(repo, URL + '?site=' + site + '&lane=' + lane)


def successful(repo, lane, site=SITE):
    code, v = visit(repo, lane, site)
    assert code == 200, v
    assert v['site_id'] == site and v['lane'] == lane and v['read_only'] is True and v['live_verified'] is False
    return v


def inventory(repo):
    return {p.relative_to(repo).as_posix(): p.read_bytes() for p in repo.rglob('*') if p.is_file()}


def manifest(repo, site=SITE):
    return repo/'runtime/websites'/site/'site.json'


def remote(repo, domain, site=SITE):
    p = manifest(repo, site)
    data = json.loads(p.read_text(encoding='utf-8'))
    data.setdefault('publish_targets', {}).setdefault('remote_prod', {}).update(domain=domain)
    p.write_text(json.dumps(data), encoding='utf-8')


@pytest.fixture
def repo(tmp_path, monkeypatch):
    seed(tmp_path)
    for site in (SITE, 'beta-site'):
        w.ensure_website_project_local_platform(tmp_path, w.load_website_project(tmp_path, site))
    def forbidden(*args, **kwargs):
        pytest.fail('Visit invoked deployment, secret resolution or live probe')
    for name in ('publish_website', 'accepted_remote_publish_target', '_site_web_port_preflight', '_probe_text_url', '_wait_for_status_url'):
        monkeypatch.setattr(w, name, forbidden)
    monkeypatch.setattr(pub, '_scope', forbidden)
    return tmp_path


def test_lane_visit_is_read_only_and_site_bound(repo):
    remote(repo, 'alpha.example')
    remote(repo, 'https://beta.example/', 'beta-site')
    before = inventory(repo)
    for site in (SITE, 'beta-site'):
        local, dev, prod = [successful(repo, lane, site) for lane in ('local', 'dev', 'remote-prod')]
        row = load_local_platform_registry(repo, create_if_missing=False)
        assert local['port'] == row.resolve(site, 'local').port
        assert dev['port'] == row.resolve(site, 'dev').port
        assert local['url'] != dev['url']
        assert prod['url'] == 'https://' + site.split('-')[0] + '.example/'
        assert all(v['revision'] == w.read_website_project_files(repo, site)['revision'] and v['evidence'] == 'configured' for v in (local,dev,prod))
    assert inventory(repo) == before
    assert call(repo, URL + '?site=alpha-site')[0] == 200 # old inspect contract retained
    for query in ('site=alpha-site&lane=prod', 'site=alpha-site&lane=local&lane=dev', 'site=alpha-site&lane=local&url=', 'site=alpha-site&site=beta-site&lane=local', 'site=missing-site&lane=local', 'site=alpha-site&lane=', 'lane=local'):
        assert call(repo, URL+'?'+query)[0] == 400, query
    assert inventory(repo) == before


def test_recorded_evidence_is_historical_and_matches_target(repo):
    registry = load_local_platform_registry(repo, create_if_missing=False)
    row = registry.resolve(SITE, 'local')
    w._mark_lane_published(w.load_website_project(repo,SITE),'local',{'url':row.url,'service':row.service},True)
    v = successful(repo,'local'); assert v['evidence']=='recorded-verified' and v['recorded_at']
    assert successful(repo,'dev')['evidence']=='configured'
    w._mark_lane_published(w.load_website_project(repo,SITE),'local',{'url':row.url,'service':row.service},False)
    assert successful(repo,'local')['evidence']=='recorded-unverified'
    w._mark_lane_published(w.load_website_project(repo,SITE),'local',{'url':row.url,'service':'wrong-service'},True)
    assert successful(repo,'local')['evidence']=='configured'
    w._mark_lane_published(w.load_website_project(repo,SITE),'local',{'url':'http://localhost:1/','service':row.service},True)
    assert successful(repo,'local')['evidence']=='configured'
    remote(repo,'https://alpha.example/')
    assert successful(repo,'remote-prod')['evidence']=='configured'


@pytest.mark.parametrize('domain', ['', 'javascript:alert(1)', '//alpha.example', 'https://user:secret@alpha.example/', 'https://alpha.example/?token=x', 'https://alpha.example/#x', 'https://alpha.example/admin', 'https://alpha.example\\@beta.example', 'https://127.0.0.1/', 'https://alpha.localhost/', 'https://alpha.example:99999/', 'https://alpha.example/\n', 'https://alpha%2eexample/'])
def test_invalid_remote_url_refused(repo, domain):
    remote(repo, domain)
    before = inventory(repo)
    assert visit(repo,'remote-prod')[0] == 400
    assert inventory(repo) == before


def test_local_registry_required_and_address_must_match_lane(tmp_path, repo):
    unregistered=tmp_path/'unregistered';seed(unregistered)
    assert visit(unregistered,'local')[0] == 400
    assert not (unregistered/'runtime/local-platform/sites.json').exists()
    registry=load_local_platform_registry(repo,create_if_missing=False).to_dict()
    row=registry['sites'][SITE]['lanes']['prod']
    for bad in ('http://localhost:1/', f'https://alpha.example:{row["port"]}/', f'http://localhost:{row["port"]}/admin'):
        row['url']=bad;save_local_platform_registry(repo,registry)
        assert visit(repo,'local')[0]==400
    row['url']=f'http://0.0.0.0:{row["port"]}/';save_local_platform_registry(repo,registry)
    assert successful(repo,'local')['url']==f'http://localhost:{row["port"]}/'


def test_browser_published_view_contract(repo):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    remote(repo,'alpha.example')
    before=inventory(repo); calls=[]
    def bridge(path,body):
        calls.append((path,body))
        return call(repo,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':900})
            page.on("dialog",lambda d:d.accept())
            page.expose_function('wsTestRequest',bridge)
            # No real published server contacted by this contract test.
            page.route('**/*',lambda r:r.abort())
            shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
            witness=install_intent_witness(page,"web-studio","WS09c3 isolated browser contract")
            run=lambda n,a=None:execute_intent(page,witness,n,a)
            assert run('choose-site',{'key':SITE})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            textarea=page.locator('form[data-intent="intent:save-file"] textarea[name="body"]');textarea.fill('<h1>Unpublished draft</h1>')
            for lane in ('local','dev','remote-prod'):
                v=successful(repo,lane)
                receipt=run('open-preview',{'mode':lane,'device':'mobile'});assert receipt['disposition']=='completed',receipt
                panel=page.locator('[data-published-lane="'+lane+'"]');assert panel.count()==1
                link=panel.locator('a');assert link.get_attribute('href')==v['url'];assert link.get_attribute('target')=='_blank';assert link.get_attribute('rel')=='noopener noreferrer'
                assert 'Current reachability and content not verified' in panel.locator('[role=status]').inner_text()
                frame=panel.locator('iframe')
                if frame.count():
                    assert frame.get_attribute('sandbox')=='allow-scripts';assert frame.get_attribute('credentialless') is not None
                    assert frame.get_attribute('referrerpolicy')=='no-referrer';assert frame.get_attribute('src')==v['url'];assert frame.get_attribute('width')=='390'
                    assert run('resize-preview',{'device':'desktop'})['disposition']=='completed';assert frame.get_attribute('width')=='1440'
                else:assert 'Embedded viewing unavailable' in panel.inner_text()
                assert textarea.input_value()=='<h1>Unpublished draft</h1>'
                assert page.locator('[data-web-studio-preview]').count()==1
            assert not any(body is not None for _,body in calls),calls
            assert not any('/preview' in path for path,_ in calls)
            assert run('choose-site',{'key':'beta-site'})['disposition']!='selected'
            assert run('discard-draft')['disposition']=='completed'
            assert run('open-preview',{'mode':'local','device':'desktop'})['disposition']=='completed'
            assert run('choose-site',{'key':'beta-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="beta-site"')
            assert page.locator('[data-web-studio-preview]').count()==0
            assert run('open-preview',{'mode':'remote-prod','device':'desktop'})['disposition']=='failed'
            assert page.locator('[data-web-studio-preview]').count()==0
            assert run('open-preview',{'mode':'dev','device':'desktop'})['disposition']=='completed'
            page.evaluate('window.__mcelWorkbench.app.unmount()');assert page.locator('[data-web-studio-preview]').count()==0
            assert inventory(repo)==before
        finally:browser.close()


@contextmanager
def serve(responder):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            code,mime,body,headers=responder(self.path)
            self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)))
            for k,v in headers.items():self.send_header(k,v)
            self.end_headers()
            try:self.wfile.write(body)
            except (ConnectionResetError,BrokenPipeError):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
    worker=Thread(target=server.serve_forever,daemon=True);worker.start()
    try:yield f'http://127.0.0.1:{server.server_port}'
    finally:server.shutdown();server.server_close();worker.join(5)


@pytest.mark.skipif(os.environ.get('MCEL_WS09C3_LIVE_VISIT')!='1',reason='Opt-in real loopback browser transport; no Docker or real site')
def test_live_published_local_dev_visit(repo):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    html=render_web_studio_page(ROOT).encode('utf-8');calls=[]
    def host(path):
        if path=='/applications/web-studio':return 200,'text/html; charset=utf-8',html,{}
        if urlsplit(path).path in (BASE,BASE+'/open',URL):
            calls.append(path);code,value=call(repo,path);return code,'application/json',json.dumps(value).encode(),{}
        return 404,'text/plain',b'Not admitted',{}
    def website(label,blocked=False):
        return lambda path:(200,'text/html; charset=utf-8',f'<h1>{label}</h1><script>try{{parent.document.body;document.body.dataset.parent="accessible"}}catch(e){{document.body.dataset.parent="blocked"}}</script>'.encode(),{'X-Frame-Options':'DENY'} if blocked else {})
    with ExitStack() as stack:
        local=stack.enter_context(serve(website('Published Local')));dev=stack.enter_context(serve(website('Published Dev',True)));host_origin=stack.enter_context(serve(host))
        registry=load_local_platform_registry(repo,create_if_missing=False).to_dict()
        for key,origin in [('prod',local),('dev',dev)]:
            registry['sites'][SITE]['lanes'][key].update(port=urlsplit(origin).port,url=origin+'/',status_url=origin+'/status')
        save_local_platform_registry(repo,registry);before=inventory(repo)
        with sync_playwright() as pw:
            browser,label=launch_semantic_browser(pw)
            try:
                page=browser.new_page(viewport={'width':1440,'height':900});response=page.goto(host_origin+'/applications/web-studio',wait_until='load',timeout=20000)
                assert response.ok and response.server_addr()['ipAddress']=='127.0.0.1';print('WS09C3 HOST TRANSPORT',response.server_addr(),label,flush=True)
                assert page.evaluate('window.__mcelAppMountReady') is True
                run=lambda n,a={}:page.evaluate('([n,a])=>window.__mcelWorkbench.app.execute("intent:"+n,a)',[n,a])
                assert run('choose-site',{'key':SITE})['disposition']=='selected';page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
                assert run('open-preview',{'mode':'local','device':'mobile'})['disposition']=='completed'
                panel=page.locator('[data-published-lane=local]');frame=panel.frame_locator('iframe')
                expect(frame.locator('h1')).to_have_text('Published Local');expect(frame.locator('body')).to_have_attribute('data-parent','blocked')
                assert run('open-preview',{'mode':'dev','device':'desktop'})['disposition']=='completed'
                panel=page.locator('[data-published-lane=dev]');expect(panel.locator('[role=status]')).to_contain_text('Frame load signal only')
                # XFO denial does not get represented as successful rendering.
                assert panel.locator('iframe').count()==1
                expect(panel.frame_locator('iframe').locator('h1')).to_have_count(0)
                with page.context.expect_page() as popup:panel.locator('a').click(force=True)
                direct=popup.value;direct.wait_for_load_state('load');expect(direct.locator('h1')).to_have_text('Published Dev');assert direct.evaluate('window.opener===null');direct.close()
                assert run('close-preview')['disposition']=='completed';assert page.locator('[data-web-studio-preview]').count()==0
                assert inventory(repo)==before and any('lane=local' in p for p in calls) and any('lane=dev' in p for p in calls)
            finally:browser.close()


def test_browser_snapshot_release_and_invalid_receipts():
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page();page.route('**/*',lambda r:r.abort());page.set_content('<div id="host"></div>')
            page.add_script_tag(content=(ROOT/'main_computer/web/applications/scripts/mcel-web-studio-preview.js').read_text(encoding='utf-8'))
            result=page.evaluate('''()=>{
              const released=[],rev='a'.repeat(64),token='b'.repeat(48),site='alpha-site';
              const preview=McelWebStudioPreview.create({host:()=>document.querySelector('#host'),release:t=>released.push(t)});
              const snapshot={site,revision:rev,mode:'saved',token,digest:rev,origin:'http://'+token+'.localhost:18101',expires_in:900,resources:1};
              const published={site_id:site,revision:rev,lane:'local',url:'http://localhost:18102/',port:18102,evidence:'configured',recorded_at:'',read_only:true,live_verified:false};
              preview.open(snapshot,site,rev,'saved','desktop');preview.openPublished(published,site,rev,'local','mobile');
              const count=document.querySelectorAll('[data-web-studio-preview]').length;
              const refused=[];
              for(const bad of [{site_id:'beta-site'},{revision:'c'.repeat(64)},{lane:'dev'},{url:'javascript:alert(1)'},{url:'http://localhost:18103/'},{live_verified:true},{evidence:'recorded-verified'}]){
                try{preview.openPublished({...published,...bad},site,rev,'local','desktop');refused.push(false);}catch(e){refused.push(true);}
              }
              preview.close();preview.open(snapshot,site,rev,'saved','desktop');preview.dispose();
              return {released,token,count,refused,remaining:document.querySelectorAll('[data-web-studio-preview]').length};
            }''')
            assert result['count']==1 and result['released']==[result['token']]*2 and all(result['refused']) and result['remaining']==0
        finally:browser.close()
