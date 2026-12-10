"""Actual Web Studio forms, canonical handlers and opt-in real Coolify publication.
The browser fetch bridge is the existing test transport, not a fake publisher.
"""
import contextlib
import http.client
import json
import os
import re
from pathlib import Path
import secrets
import shutil
import socket
import ssl
import time
from urllib.parse import urlsplit, parse_qs
import uuid
import pytest
from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote, web_studio_runtime_release as release
from main_computer import website_project_manifest as w
from main_computer.mcel_web_studio_application import render_web_studio_page
from main_computer.website_mutation_authority import atomic_bytes
from main_computer.website_coolify_harness import safe_status, wait
from test_mcel_web_studio_ws02 import BASE, ROOT, call
from test_mcel_web_studio_ws09d3 import CONFIG, BINDING, Client, SITE, create_via_mcel
from test_mcel_web_studio_ws09d9c import SEQUENCE, mock_components
from test_mcel_web_studio_ws09d9b import full_declaration

PLACEMENT=('controller_id','network','server_uuid','project_uuid','environment_uuid')
SEED_PATH='/api/python/ws09d9e-seed'


def fixture_source(root,site,challenge):
    create_via_mcel(root,site)
    project=w.load_website_project(root,site)
    manifest=project.manifest
    manifest['features']['blog']={'enabled':True,'selected':True,'cms':'directus','content_runtime':'directus','content':{'provider':'directus','collection':'posts'}}
    (project.path/'site.json').write_text(json.dumps(manifest),encoding='utf-8')
    (project.path/'index.html').write_text('<html><body><h1>'+site+'</h1></body></html>',encoding='utf-8')
    # Fixed seed action, admitted on revision zero only. Challenge and CMS
    # credential are required; no generic proxy or returned admin token.
    python_source='''from fastapi import FastAPI, HTTPException, Request
import hmac,json,urllib.request
app=FastAPI()
SITE=@@SITE@@
CHALLENGE=@@CHALLENGE@@
@app.get('/api/python/health')
def health():return {'runtime':'fastapi','nonce':SITE}
@app.post('/api/python/echo')
async def echo(req:Request):return {'echo':await req.json()}
@app.get('/api/python/item/{item}')
def item(item:str):return {'item':item}
@app.get('/api/python/undeclared')
def hidden():return {'private':True}
@app.post('/api/python/ws09d9e-seed')
def seed(data:dict):
    if set(data)!={'challenge','password'} or not isinstance(data['challenge'],str) or not isinstance(data['password'],str) or not hmac.compare_digest(data['challenge'],CHALLENGE):raise HTTPException(404)
    def request(path,method='GET',body=None,token=None):
        headers={'Accept':'application/json'}
        if token:headers['Authorization']='Bearer '+token
        if body is not None:headers['Content-Type']='application/json'
        req=urllib.request.Request('http://cms:8055'+path,data=json.dumps(body).encode() if body is not None else None,headers=headers,method=method)
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=2) as response:return json.loads(response.read(65536))['data']
    try:
        token=request('/auth/login','POST',{'email':'admin@example.com','password':data['password']})['access_token']
        if request('/items/posts?fields=id&limit=1',token=token):raise HTTPException(409)
        row=request('/items/posts','POST',{'slug':SITE,'status':'published','title':SITE,'body':'persistent '+SITE,'published_on':'2026-01-01'},token)
        request('/items/posts','POST',{'slug':SITE+'-draft','status':'draft','title':'private draft','body':'private draft','published_on':'2026-01-01'},token)
        return {'id':str(row['id'])}
    except HTTPException:raise
    except Exception:raise HTTPException(502,detail='Disposable seed failed') from None
'''.replace('@@SITE@@',repr(site)).replace('@@CHALLENGE@@',repr(challenge))
    node_source='''const express=require('express');const app=express();app.use(express.json());
app.get('/api/node/health',(_req,res)=>res.json({runtime:'node-express',nonce:@@SITE@@}));
app.post('/api/node/echo',(req,res)=>res.json({echo:req.body}));
app.get('/api/node/undeclared',(_req,res)=>res.json({private:true}));
app.listen(8080,'0.0.0.0');
'''.replace('@@SITE@@',json.dumps(site))
    def worker(peers):
        return '''import json,time,urllib.request
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for kind,host,path in @@PEERS@@:
    deadline=time.monotonic()+150
    while True:
        try:
            with opener.open('http://'+host+':8080'+path,timeout=3) as response:assert json.load(response)=={'runtime':kind,'nonce':@@SITE@@}
            break
        except OSError:
            if time.monotonic()>=deadline:raise
            time.sleep(1)
print('WS09D9E_WORKER_COMPLETED',flush=True)
'''.replace('@@PEERS@@',repr(peers)).replace('@@SITE@@',repr(site))
    node=('node-express','runtime-node','/api/node/health');fast=('fastapi','runtime-fastapi','/api/python/health')
    for name,source in {'backend/python/app.py':python_source,'backend/node/app.js':node_source,'backend/worker/job.py':worker([fast,node]),'backend/worker/node_only.py':worker([node])}.items():
        path=project.path/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(source,encoding='utf-8')


def declaration_for(index):
    rows=[r for r in full_declaration()['runtimes'] if r['runtime'] in SEQUENCE[index]]
    if index==0:rows[0]['routes'].append({'method':'POST','path':SEED_PATH,'name':'Disposable content seed','source':rows[0]['entry']})
    if index==2:next(r for r in rows if r['runtime']=='worker')['entry']='backend/worker/node_only.py'
    return rows


class BrowserDriver:
    def __init__(self,page,root,site):
        self.page,self.root,self.site=page,root,site;self.requests=[];self.dialogs=[];self.errors=[];self.config=None
        page.set_default_timeout(90000)
        page.on('pageerror',lambda e:self.errors.append(type(e).__name__))
        def dialog(d):
            allowed=d.type=='confirm' and (d.message.startswith('Save runtime selection for '+site+'?') or d.message.startswith('Save publishing configuration for '+site+'?') or d.message.startswith('Publish '+site+' to '))
            self.dialogs.append(allowed);d.accept() if allowed else d.dismiss()
        page.on('dialog',dialog);page.expose_function('wsTestRequest',self.bridge)
        script='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.wsTestRequest(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
        page.set_content(render_web_studio_page(ROOT).replace('</head>',script+'</head>',1),wait_until='load')
        assert page.evaluate('window.__mcelAppMountReady') is True
        assert page.evaluate('s=>window.__mcelWorkbench.app.execute("intent:choose-site",{key:s})',site)['disposition']=='selected'
        self.ready_runtime()

    def bridge(self,path,body):
        parsed=urlsplit(path);query=parse_qs(parsed.query)
        assert not parsed.scheme and not parsed.netloc and parsed.path in (BASE,BASE+'/open',BASE+'/runtime',BASE+'/publishing')
        if query:assert query.get('site')==[self.site]
        if body:
            assert body.get('site_id')==self.site
            op=body.get('operation');assert (parsed.path,op) in {(BASE+'/runtime','configure-backend'),*((BASE+'/publishing',x) for x in ('discover-controller','configure-target','plan','publish','reconcile'))}
            if op in ('plan','publish'):assert body['lane']=='remote-prod' and self.config is not None
            if op=='configure-target':assert json.loads(body['config'])==self.config
        status,value=call(self.root,path,body)
        self.requests.append((body.get('operation') if body else None,status,value));return status,value

    def form(self,intent):return self.page.locator('form[data-intent="intent:'+intent+'"]')
    def tab(self,name):self.page.get_by_role('tab',name=name).click()
    def ready_runtime(self):
        self.page.wait_for_function('s=>{const a=window.__mcelWorkbench.app;const r=a.readState("state:runtime-report"),v=a.readState("state:source");return r?.site===s&&v?.site===s&&r.revision===v.revision}',arg=self.site)

    def submit(self,intent,operation):
        from playwright.sync_api import expect
        before=len(self.requests);form=self.form(intent)
        print("WS09D9E UI ACTION",self.site,intent,flush=True)
        self.page.evaluate('id=>{window.__wsE=[];const root=document.getElementById("mcel-workbench");if(window.__wsEHandler)root.removeEventListener("mcel:parity-operation",window.__wsEHandler);window.__wsEHandler=e=>{if(e.detail?.intentId===id&&e.detail?.phase==="settled")window.__wsE.push(e.detail.disposition)};root.addEventListener("mcel:parity-operation",window.__wsEHandler)}','intent:'+intent)
        button=form.locator('button[type=submit]');expect(button).to_be_enabled(timeout=90000);button.click()
        self.page.wait_for_function('window.__wsE.length>0',timeout=180000)
        matches=[(status,value) for op,status,value in self.requests[before:] if op==operation]
        assert len(matches)==1,'Expected one route call: '+operation
        status,value=matches[0]
        if status!=200 or self.page.evaluate('window.__wsE[0]')!='completed':pytest.fail('Browser operation did not complete: '+operation+' HTTP '+str(status),pytrace=False)
        print("WS09D9E UI SETTLED",self.site,intent,flush=True)
        return value

    def refresh_runtime(self):
        # The semantic runtime expires derived evidence after 60 seconds.
        before=len(self.requests)
        self.page.evaluate('()=>{window.__wsInspect=[];const root=document.getElementById("mcel-workbench");if(window.__wsInspectHandler)root.removeEventListener("mcel:parity-operation",window.__wsInspectHandler);window.__wsInspectHandler=e=>{if(e.detail?.intentId==="intent:inspect-runtime"&&e.detail?.phase==="settled")window.__wsInspect.push(e.detail.disposition)};root.addEventListener("mcel:parity-operation",window.__wsInspectHandler)}')
        self.page.get_by_role('button',name='Inspect runtime',exact=True).click()
        self.page.wait_for_function('window.__wsInspect.length>0')
        assert self.page.evaluate('window.__wsInspect.at(-1)')=='completed','Fresh runtime inspection refused'
        assert any(op is None and status==200 and value.get('runtime_composition') is not None for op,status,value in self.requests[before:])
        self.ready_runtime()
        from playwright.sync_api import expect
        expect(self.form('configure-runtimes').locator('button[type=submit]')).to_be_enabled()

    def runtimes(self,index):
        self.tab('Backend and content runtime');self.refresh_runtime()
        form=self.form('configure-runtimes');rows=declaration_for(index);desired={r['runtime']:r for r in rows}
        for key,kind,label in [('fastapi','fastapi','FastAPI'),('express','node-express','Express'),('worker','worker','Worker')]:
            box=form.locator('[name="'+key+'"]');row=desired.get(kind)
            if not row:box.uncheck();continue
            box.check();group=form.locator('[data-ws-runtime="'+key+'"]')
            group.get_by_label(label+' entry',exact=True).fill(row['entry']);group.get_by_label(label+' base path',exact=True).fill(row['base_path'])
            for cap in row['capabilities']:group.get_by_label(label+' capability '+cap,exact=True).check()
            for _ in range(group.locator('[data-ws-route]').count()):group.get_by_role('button',name='Remove route').first.click()
            for r in row['routes']:
                group.get_by_role('button',name='Add '+label+' route').click();line=group.locator('[data-ws-route]').last
                line.get_by_label('HTTP method').select_option(r['method']);line.get_by_label('Route path').fill(r['path']);line.get_by_label('Route name').fill(r['name']);line.get_by_label('Route source').fill(r['source'])
        result=self.submit('configure-runtimes','configure-backend');assert result['runtime']['runtime_composition']['runtimes']==rows
        self.ready_runtime()

    def placement(self,config):
        from playwright.sync_api import expect
        self.config=config.copy();self.tab('Deployment and publishing');controller=self.form('discover-controller').get_by_label('Mother-registered Coolify controller')
        key=json.dumps([config['network'],config['controller_id']],separators=(',',':'))
        expect(controller.locator('option').filter(has_text=config['controller_id']+' · '+config['network'])).to_have_count(1,timeout=90000)
        controller.select_option(key);self.submit('discover-controller','discover-controller')
        form=self.form('configure-target')
        for label,k in [('Destination server','server_uuid'),('Coolify project','project_uuid'),('Coolify environment','environment_uuid')]:form.get_by_label(label).select_option(config[k])
        form.get_by_label('Website domain').fill(config['domain']);form.get_by_label('CMS target mode').select_option('managed');self.submit('configure-target','configure-target')
        assert w.load_website_project(self.root,self.site).manifest[api.KEY]==config;self.ready_runtime()

    def publish(self):
        self.tab('Deployment and publishing')
        for intent in ('plan-publishing','publish-site'):self.form(intent).locator('[name="lane"]').select_option('remote-prod')
        plan=self.submit('plan-publishing','plan');t=plan['target'];assert t['site_slug']==self.site and t['mode']=='coolify-api' and t['environment_name']=='website-harness'
        assert all(t.get(k)==v for k,v in self.config.items())
        r=self.submit('publish-site','publish')['receipt'];assert r['site_id']==self.site;return r

    def reconcile(self,r,timeout=420):
        deadline=time.monotonic()+timeout
        while not r['verified']:
            assert r['state']=='reconciliation_required','Publication refused before mutation'
            assert time.monotonic()<deadline,'Remote receipt not verified within observation budget'
            time.sleep(3);self.form('reconcile-publishing').locator('[name="receipt_id"]').fill(r['receipt_id']);r=self.submit('reconcile-publishing','reconcile')['receipt']
        return r

    def finish(self):
        assert not self.errors and all(self.dialogs);self.page.evaluate('window.__mcelWorkbench.app.unmount()')


@contextlib.contextmanager
def browser_driver(root,site):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:yield BrowserDriver(browser.new_page(viewport={'width':1440,'height':1050}),root,site)
        finally:browser.close()


def test_ui_publication_path_offline(tmp_path,monkeypatch):
    """Browser/route regression only; no real external controller or workloads."""
    from test_mcel_web_studio_ws09d9d2 import registry
    root=tmp_path;fixture_source(root,SITE,'offline-challenge')
    for n in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py'),Path(api.CMS_SOURCE)):
        p=root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/n,p)
    registry(monkeypatch);client=Client(root);mock_components(client,monkeypatch);config=CONFIG|{'cms_mode':'managed'}
    monkeypatch.setattr(api,'context',lambda r,c:(client,BINDING|{'environment_name':'website-harness'}))
    monkeypatch.setattr(api,'discover',lambda r,c:{**c,'read_only':True,'servers':[{'uuid':config['server_uuid'],'name':'Fixture server'}],'projects':[{'uuid':config['project_uuid'],'name':'Fixture project'}],'environments_by_project':{config['project_uuid']:[{'uuid':config['environment_uuid'],'name':'website-harness'}]}})
    ready=False
    monkeypatch.setattr(remote,'verify_public',lambda *a:client.online and ready)
    with browser_driver(root,SITE) as ui:
        for i in range(len(SEQUENCE)):
            ui.runtimes(i)
            if i==0:ui.placement(config)
            r=ui.publish()
            if i==0:
                assert not r['verified'];writes=client.calls[:];ready=True;r=ui.reconcile(r);assert client.calls==writes
                # Advance only the test page clock, not the OS clock.
                ui.page.evaluate('()=>{const now=Date.now.bind(Date);Date.now=()=>now()+61000;}')
                ui.tab('Backend and content runtime')
                assert ui.page.evaluate('window.__mcelWorkbench.app.execute("intent:inspect-publishing")')['disposition']=='completed'
                from playwright.sync_api import expect
                assert ui.page.evaluate('window.__mcelWorkbench.app.readState("state:runtime-report").canConfigureRuntimes') is True
                expect(ui.form('configure-runtimes').locator('button[type=submit]')).to_be_disabled()
            assert r['verified'];assert set(api.saved_spec(client.item)['services'])=={'web','cms'}|{release.NAMES[k] for k in SEQUENCE[i]}
        ui.finish()
    assert [op for op,_,_ in ui.requests if op in ('plan','publish')]==['plan','publish']*5
    assert len({r['resource_uuid'] for r in pub._remote_receipts(root,SITE)})==1


def resume_checkpoint(root,site,report,config):
    """Read-only admission at a verified revision boundary; never replay writes."""
    assert re.fullmatch(r'ws09d9e-[a-f0-9]{16}',site)
    assert report['schema']=='web-studio.ws09d9e.v1' and report['site']==site
    assert report['status']=='FAILED_REVIEW_EXACT_RECEIPT' and report['stage']=='ui_configuration'
    assert report['cleanup']=='NOT_ATTEMPTED' and report['domain']==config['domain']
    prefix=report['releases'];start=len(prefix)
    assert 0<start<len(SEQUENCE) and report['revision']==start,'Not a verified revision boundary'
    rows=pub._remote_receipts(root,site)
    assert len(rows)==start,'Extra/missing publication receipts; no resume'
    assert w.load_website_project(root,site).manifest[api.KEY]==config,'Saved placement changed'
    for i,(entry,receipt) in enumerate(zip(prefix,rows)):
        assert entry['revision']==i and entry['runtimes']==list(SEQUENCE[i]) and entry['verified'] is True
        assert receipt['verified'] is True and receipt['state']=='finished' and receipt['command_completed'] is True
        assert entry['receipt_id']==receipt['receipt_id'] and entry['resource_uuid']==receipt['resource_uuid']
        assert receipt['resource_uuid']==rows[0]['resource_uuid'] and receipt['remote_owner']==rows[0]['remote_owner']
        target=receipt['target']
        assert target['site_slug']==site and target['url']==config['domain'] and target['environment_name']=='website-harness'
        assert all(target.get(k)==config[k] for k in PLACEMENT+('cms_mode','cms_url'))
        assert all(entry[k]==prefix[0][k] for k in ('post_id','cms_component_uuid','storage_declaration_digest'))
    assert w.read_website_project_files(root,site)['revision']==rows[-1]['observed_revision'],'Saved revision changed'
    status,view=call(root,BASE+'/runtime?site='+site)
    assert status==200 and view['runtime_composition']['runtimes']==declaration_for(start-1),'Saved runtime differs from verified prefix'
    return start,rows[-1]


def test_resume_checkpoint_admits_only_verified_prefix(tmp_path,monkeypatch):
    from types import SimpleNamespace
    import sys
    site='ws09d9e-'+'a'*16;config=CONFIG|{'cms_mode':'managed'}
    target=config|{'site_slug':site,'url':config['domain'],'environment_name':'website-harness'}
    receipt={'verified':True,'state':'finished','command_completed':True,'receipt_id':'b'*32,'resource_uuid':'resource1234','remote_owner':'c'*32,'target':target,'observed_revision':'d'*64}
    entry={'revision':0,'runtimes':list(SEQUENCE[0]),'verified':True,'receipt_id':receipt['receipt_id'],'resource_uuid':receipt['resource_uuid'],'post_id':'1','cms_component_uuid':'cms123','storage_declaration_digest':'e'*64}
    report={'schema':'web-studio.ws09d9e.v1','site':site,'status':'FAILED_REVIEW_EXACT_RECEIPT','stage':'ui_configuration','revision':1,'cleanup':'NOT_ATTEMPTED','domain':config['domain'],'releases':[entry]}
    monkeypatch.setattr(pub,'_remote_receipts',lambda *a:[receipt])
    monkeypatch.setattr(w,'load_website_project',lambda *a:SimpleNamespace(manifest={api.KEY:config}))
    monkeypatch.setattr(w,'read_website_project_files',lambda *a:{'revision':receipt['observed_revision']})
    monkeypatch.setattr(sys.modules[__name__],'call',lambda *a:(200,{'runtime_composition':{'runtimes':declaration_for(0)}}))
    assert resume_checkpoint(tmp_path,site,report,config)==(1,receipt)
    with pytest.raises(AssertionError):resume_checkpoint(tmp_path,site,report|{'stage':'ui_plan_publish'},config)
    monkeypatch.setattr(pub,'_remote_receipts',lambda *a:[receipt,receipt|{'verified':False}])
    with pytest.raises(AssertionError):resume_checkpoint(tmp_path,site,report,config)
    monkeypatch.setattr(pub,'_remote_receipts',lambda *a:[receipt])
    monkeypatch.setattr(w,'read_website_project_files',lambda *a:{'revision':'changed'})
    with pytest.raises(AssertionError):resume_checkpoint(tmp_path,site,report,config)


def pinned_request(target,path,method='GET',body=None):
    from tools.web_studio_ws09d2a import public_request
    if method=='GET':return public_request({'domain':target['url'],'server_ip':target['server_ip']},path)
    assert method=='POST' and body is not None
    host=remote._public_https(target['url']);ip=target['server_ip']
    assert {a[4][0] for a in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}=={ip}
    class Pinned(http.client.HTTPSConnection):
        def connect(self):
            raw=socket.create_connection((ip,443),timeout=self.timeout)
            try:self.sock=self._context.wrap_socket(raw,server_hostname=host)
            except BaseException:raw.close();raise
    conn=Pinned(host,443,timeout=20,context=ssl.create_default_context())
    try:
        conn.request('POST',path,body=json.dumps(body).encode(),headers={'Content-Type':'application/json','Cache-Control':'no-cache'})
        response=conn.getresponse();data=response.read(1024*1024+1);assert len(data)<=1024*1024;return response.status,data
    finally:conn.close()


def live_config(site):
    missing=['MCEL_WS09D3_'+k.upper() for k in PLACEMENT if not os.environ.get('MCEL_WS09D3_'+k.upper())]
    assert not missing,'Missing existing website-harness placement variables: '+', '.join(missing)
    config={k:os.environ['MCEL_WS09D3_'+k.upper()] for k in PLACEMENT}
    url,token,_,_,_=api.registered_controller(ROOT/'runtime/state',config['network'],config['controller_id'],site)
    client=api.Coolify(url,token,registered_controller=True)
    server=client.request('GET','/servers/'+config['server_uuid']);host=server['ip']
    if host in ('localhost','127.0.0.1','::1','host.docker.internal'):host=urlsplit(client.url).hostname
    ips=api.addresses(host);assert len(ips)==1;ip=next(iter(ips));assert ':' not in ip
    config.update(domain='https://'+site+'.'+ip+'.sslip.io/',cms_url='',cms_mode='managed')
    client,binding=api.context(ROOT,config)
    assert binding['environment_name']=='website-harness','Only dedicated website-harness admitted'
    return config,client


def inspect_live(site,client,r,kinds):
    from tools.web_studio_ws09d2a import PRIVATE
    from deploy.coolify import remote_site_release as protocol
    target=r['target'];stored=next(x for x in pub._remote_receipts(ROOT,site) if x['receipt_id']==r['receipt_id'])
    item=api.owned(client,target,stored['remote_owner'],r['resource_uuid']);assert item is not None
    spec=api.saved_spec(item);assert api.observed_spec(item)==stored['compose_digest']
    active={'web','cms'}|{release.NAMES[k] for k in kinds};assert set(spec['services'])==active
    rows=item['applications']+(item.get('databases') or []);statuses={row['name']:safe_status(row.get('status')).split(':')[0] for row in rows}
    assert set(statuses)>=active and all(statuses[n]=='running' for n in active)
    assert all(statuses[n] in ('stopped','exited','dead') for n in statuses.keys()-active)
    for kind,base,entry in [('fastapi','python','backend/python/app.py'),('node-express','node','backend/node/app.js')]:
        code,body=pinned_request(target,'/api/'+base+'/health')
        if kind in kinds:
            assert code==200 and json.loads(body)=={'runtime':kind,'nonce':site}
            code,body=pinned_request(target,'/api/'+base+'/echo','POST',{'site':site});assert code==200 and json.loads(body)=={'echo':{'site':site}}
        else:assert code==404
        assert pinned_request(target,'/api/'+base+'/undeclared')[0]==404
        assert pinned_request(target,'/'+entry)[0]==404
    for path in (*PRIVATE,'site.json',protocol.MARKER,'backend/worker/job.py','backend/worker/node_only.py'):
        assert pinned_request(target,'/'+path)[0]==404
    assert remote.verify_public(target,r['receipt_id'])
    if 'fastapi' in kinds:
        code,body=pinned_request(target,'/api/python/item/fixture');assert code==200 and json.loads(body)=={'item':'fixture'}
    if kinds:
        code,body=pinned_request(target,'/api/site/runtime-composition');assert code==200 and set(json.loads(body)['runtimes'])==active-{'web','cms'}
    else:assert pinned_request(target,'/api/site/runtime-composition')[0]==404
    return spec,{'components':statuses,'cms_component_uuid':next(x for x in rows if x['name']=='cms').get('uuid'),'storage_declaration_digest':api.sha({'cms':spec['services']['cms'],'volumes':spec['volumes']})}


@pytest.mark.skipif(os.environ.get('MCEL_WS09D9E_LIVE')!='1',reason='Explicit opt-in: real UI to disposable Coolify website')
def test_live_ui_coolify_publication():
    resume=os.environ.get('MCEL_WS09D9E_RESUME','')
    assert not resume or re.fullmatch(r'[a-f0-9]{16}',resume),'Use exact existing WS09D9E run id'
    run=resume or uuid.uuid4().hex[:16];site='ws09d9e-'+run;challenge=secrets.token_hex(32)
    folder=ROOT/'runtime/reports/web-studio/WS09D9E'/run
    first=None;cms_id=None;post_id=None;owner=None;start=0
    if resume:
        assert folder.is_dir() and not folder.is_symlink() and (folder/'report.json').is_file()
        report=json.loads((folder/'report.json').read_text(encoding='utf-8'))
        config,client=live_config(site)
        start,prior=resume_checkpoint(ROOT,site,report,config)
        _,current,_=api.target(ROOT,w.load_website_project(ROOT,site),config)
        assert all(prior['target'].get(k)==v for k,v in current.items()),'Saved artifacts or controller placement changed; no resume'
        _,evidence=inspect_live(site,client,prior,SEQUENCE[start-1])
        first=prior['resource_uuid'];owner=prior['remote_owner'];cms_id=evidence['cms_component_uuid'];storage=evidence['storage_declaration_digest']
        initial=report['releases'][0];post_id=initial['post_id']
        assert cms_id==initial['cms_component_uuid'] and storage==initial['storage_declaration_digest']
        code,data=pinned_request(prior['target'],'/api/site/blog/posts/'+site);assert code==200
        post=json.loads(data)['post'];assert str(post['id'])==post_id and post['body']=='persistent '+site
        assert pinned_request(prior['target'],'/api/site/blog/posts/'+site+'-draft')[0]==404
        report.setdefault('resumes',[]).append({'from_revision':start,'prior_receipt':prior['receipt_id']})
        print('WS09D9E RESUME VERIFIED',start,prior['receipt_id'],first,flush=True)
    else:
        folder.mkdir(parents=True)
        report={'schema':'web-studio.ws09d9e.v1','status':'INCOMPLETE','site':site,'transport':'BROWSER_REAL_HANDLERS_MOTHER_COOLIFY','releases':[],'cleanup':'NOT_ATTEMPTED','stage':'preflight','physical_container_inventory':False,'physical_volume_inventory':False}
    def journal():atomic_bytes(folder/'report.json',(json.dumps(report,indent=2)+'\n').encode())
    report['status']='INCOMPLETE';journal();print('WS09D9E REPORT',folder/'report.json',flush=True)
    try:
        if not resume:
            config,client=live_config(site);report['domain']=config['domain'];journal()
            assert not (ROOT/'runtime/websites'/site).exists() and not pub._remote_receipts(ROOT,site),'Disposable site collision'
            report['stage']='fixture_source';journal();fixture_source(ROOT,site,challenge)
        with browser_driver(ROOT,site) as ui:
            if resume:ui.config=config.copy()
            for i in range(start,len(SEQUENCE)):
                kinds=SEQUENCE[i]
                report.update(stage='ui_configuration',revision=i);journal();ui.runtimes(i)
                if i==0:ui.placement(config)
                print('WS09D9E UI PUBLISH',i,kinds,flush=True);report['stage']='ui_plan_publish';journal()
                r=ui.publish();report['releases'].append({'revision':i,'runtimes':list(kinds),'receipt_id':r['receipt_id'],'resource_uuid':r.get('resource_uuid'),'verified':False});journal()
                report['stage']='ui_reconcile';journal();r=ui.reconcile(r);target=r['target'];assert target['url']==config['domain'] and target['environment_name']=='website-harness'
                report['stage']='functional_observation';journal();spec,evidence=inspect_live(site,client,r,kinds)
                stored=next(x for x in pub._remote_receipts(ROOT,site) if x['receipt_id']==r['receipt_id'])
                if first is None:
                    first=r['resource_uuid'];owner=stored['remote_owner'];cms_id=evidence['cms_component_uuid'];storage=evidence['storage_declaration_digest']
                    report['stage']='disposable_content_seed';journal()
                    assert pinned_request(target,SEED_PATH,'POST',{'challenge':'invalid','password':'invalid'})[0]==404
                    password=spec['services']['cms']['environment']['ADMIN_PASSWORD']
                    code,data=pinned_request(target,SEED_PATH,'POST',{'challenge':challenge,'password':password});del password
                    assert code==200,'Disposable CMS seed failed; no retry';post_id=json.loads(data)['id'];assert post_id
                else:
                    assert r['resource_uuid']==first and stored['remote_owner']==owner
                    assert evidence['cms_component_uuid']==cms_id and evidence['storage_declaration_digest']==storage
                    if i==1:assert pinned_request(target,SEED_PATH,'POST',{})[0]==404
                code,data=pinned_request(target,'/api/site/blog/posts/'+site);assert code==200
                post=json.loads(data)['post'];assert str(post['id'])==post_id and post['body']=='persistent '+site
                assert pinned_request(target,'/api/site/blog/posts/'+site+'-draft')[0]==404
                report['releases'][-1].update(evidence,verified=True,resource_uuid=r['resource_uuid'],post_id=post_id);journal()
                print('WS09D9E VERIFIED',i,r['receipt_id'],r['resource_uuid'],flush=True)
            ui.finish()
        assert len({x['receipt_id'] for x in report['releases']})==len(SEQUENCE)
        last=pub._remote_receipts(ROOT,site)[-1];item=api.owned(client,last['target'],owner,first);assert item and item['uuid']==first
        report['stage']='owned_fixture_stop';report['cleanup']='STOP_INTENT';journal();client.request('POST','/services/'+first+'/stop?docker_cleanup=false')
        wait(lambda:safe_status(client.request('GET','/services/'+first).get('status')).split(':')[0] in ('exited','stopped'),180,'DISPOSABLE_STOP_NOT_VERIFIED')
        report.update(status='PASS_UI_COOLIFY_PUBLICATION',cleanup='STOPPED_STORAGE_RETAINED',stage='complete');journal();print('WS09D9E PASS_UI_COOLIFY_PUBLICATION',site,flush=True)
    except BaseException:
        report['status']='FAILED_REVIEW_EXACT_RECEIPT';journal();print('WS09D9E REVIEW',site,folder/'report.json',flush=True);raise
