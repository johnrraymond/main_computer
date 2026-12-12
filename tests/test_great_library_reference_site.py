"""GLR07F: canonical project save, reference browser, opt-in live local/remote."""
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import time
import uuid
from urllib.parse import urlsplit

import pytest
from main_computer import website_project_manifest as w, web_studio_glr_provision as local
from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message, recover_personal_sign_address
from tools.great_library_reference_site import create_reference, reference_files
from test_mcel_web_studio_ws02 import ROOT, BASE, call
from test_mcel_web_studio_ws09d3 import CONFIG, ok, publish, repo
from glr_external_fixture import bind_test_package


def test_create_and_inspect(tmp_path):
    bind_test_package(tmp_path);site='open-shelf'; result=create_reference(tmp_path,site)
    assert not result['deployed']
    code,info=call(tmp_path,BASE+'/runtime?site='+site)
    assert code==200 and info['config']=={'runtimes':[{'runtime':'great-library'}]}
    contract=info['packaged_runtime_contracts']['great-library']
    assert '/api/v1/publications' in contract['openapi']['paths']
    saved=w.read_website_project_files(tmp_path,site)
    for k in ('css','js'):assert saved[k]==reference_files()[k]
    assert 'Open Shelf' in saved['html']
    assert not local.bound(tmp_path,site)
    with pytest.raises(ValueError,match='no overwrite'):create_reference(tmp_path,site)
    assert w.read_website_project_files(tmp_path,site)==saved


def test_reference_admitted_release_artifacts(tmp_path,monkeypatch):
    from main_computer import web_studio_coolify as api, web_studio_glr_remote as remote
    from test_mcel_web_studio_ws09d3 import BINDING
    bind_test_package(tmp_path);site='open-shelf';create_reference(tmp_path,site)
    # Local plan is read-only and package identity is attached. No Docker calls.
    monkeypatch.setattr(w,'_site_web_port_preflight',lambda *a:{'ok':True,'docker_checked':True,'owners':[]})
    monkeypatch.setattr(local,'check_ownership',lambda *a,**k:set())
    plan=ok(tmp_path,'plan',site,lane='local');assert plan['read_only'] and plan['target']['packaged_runtime']==local.package(tmp_path)[0]
    for n in (w.SITE_RUNTIME_SOURCE,ROOT/'deploy/coolify/remote_site_release.py'):
        n=str(n.relative_to(ROOT)) if hasattr(n,'is_absolute') and n.is_absolute() else str(n)
        dest=tmp_path/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/n,dest)
    monkeypatch.setattr(api,'context',lambda *a:(None,BINDING.copy()))
    _,target,files=api.target(tmp_path,w.load_website_project(tmp_path,site),CONFIG)
    assert remote.is_packaged(target)
    for name in ('index.html','style.css','script.js'):
        assert files[name]==(w.load_website_project(tmp_path,site).path/name).read_bytes()
    assert b'personal_sign' in files['script.js'] and b'Open Shelf' in files['index.html']
    spec=api.spec(tmp_path,target,files,'a'*32,'b'*32)
    assert set(spec['services'])=={'web',remote.API,remote.DB}
    assert not local.bound(tmp_path,site)


def signing_provider(page,key,base=None,scope=None):
    address=private_key_to_address(key).lower(); signed=[]
    def wallet_request(method,params):
        if base:
            actual,expected=urlsplit(page.url),urlsplit(base)
            assert (actual.scheme,actual.netloc)==(expected.scheme,expected.netloc)
        if method in ('eth_accounts','eth_requestAccounts'):return [address]
        assert method=='personal_sign' and params[1]==address
        text=bytes.fromhex(params[0][2:]).decode('utf-8'); message=json.loads(text)
        if scope:
            assert all(message.get(k)==v for k,v in scope.items()) and message['wallet_address']==address
            assert message['purpose'] in ('authenticate-great-library','publish-great-library-edition')
        signed.append(message)
        return sign_personal_message(text,key)
    page.expose_function('testWalletRequest',wallet_request)
    page.add_init_script("window.ethereum={request:({method,params=[]})=>window.testWalletRequest(method,params)};")
    return address,signed


def fill_author(page,scope,title,content):
    for field,value in {'deployment':scope['deployment_id'],'scope':scope['network_scope'],'author':'Reference author','title':title,'description':'Free reference edition','collection':'Open Shelf','content':content}.items():
        page.locator('#'+field).fill(value)
    page.locator('#publish').click()


def browser_flow(page,base,scope,title,content):
    from playwright.sync_api import expect
    _,signed=signing_provider(page,secrets.randbelow(2**255-1)+1,base,scope)
    response=page.goto(base,wait_until='domcontentloaded');assert response and response.ok and page.url==base
    expect(page.locator('h1')).to_have_text('Open Shelf')
    fill_author(page,scope,title,content)
    expect(page.locator('#author-status')).to_have_text('Published '+title,timeout=60000)
    assert [x['purpose'] for x in signed]==['authenticate-great-library','publish-great-library-edition']
    page.reload(wait_until='domcontentloaded')
    page.locator('#query').fill(title);page.get_by_role('button',name='Search',exact=True).click()
    page.get_by_role('button',name='Read '+title,exact=True).click(timeout=30000)
    expect(page.locator('#reader-status')).to_have_text('Verified content',timeout=30000)
    expect(page.locator('#reader-content')).to_have_text(content)
    assert page.locator('#reader-content').locator('*').count()==0
    return {'browser_signed_publication':True,'anonymous_reader':True,'verified_text':True,'publication_id':signed[1]['publication_id'],'edition_id':signed[1]['edition_id']}


@pytest.mark.parametrize('fault',['none','clock_ahead','clock_behind','origin','scope','challenge','expiry_mismatch','expiry_type','expiry_negative','expired_server','manifest','bytes'])
def test_reference_browser(tmp_path,fault):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    bind_test_package(tmp_path);create_reference(tmp_path,'open-shelf');saved=w.read_website_project_files(tmp_path,'open-shelf')
    scope={'runtime_id':'great-library','deployment_id':str(uuid.uuid4()),'network_scope':'ws-local-'+'a'*32}
    key=secrets.randbelow(2**255-1)+1;state={};requests=[]
    content='<script>window.executed=true</script> café'; title='Reference book'
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(service_workers='block');address,signed=signing_provider(page,key)
            def handle(url,options):
                path=urlsplit(url).path;method=options['method'];headers={k.lower():v for k,v in options['headers'].items()}
                assert path.startswith('/api/v1/');path=path[7:];requests.append((method,path));body=json.loads(options['body']) if options.get('body') else None
                assert options['redirect']=='error' and options['credentials']=='omit'
                def send(v):return {'json':v}
                if path=='/auth/scope':return send(scope|({'deployment_id':str(uuid.uuid4())} if fault=='scope' else {}))
                if path=='/auth/challenge':
                    cid=str(uuid.uuid4());expiry=int(time.time())+120+{'clock_ahead':142,'clock_behind':-300,'expired_server':-300}.get(fault,0);assert body=={'wallet_address':address}
                    msg={'schema':'mcwp.great-library.auth.v1','purpose':'authenticate-great-library',**scope,'wallet_address':address,'challenge_id':cid,'expires_at':expiry,'nonce':'b'*64}
                    if fault=='challenge':msg['purpose']='foreign'
                    if fault=='expiry_mismatch':msg['expires_at']+=1
                    if fault=='expiry_type':msg['expires_at']=expiry=str(expiry)
                    if fault=='expiry_negative':msg['expires_at']=expiry=-1
                    state['challenge']=json.dumps(msg);return send({'challenge_id':cid,'expires_at':expiry,'message':state['challenge']})
                if path=='/auth/verify':
                    assert recover_personal_sign_address(state['challenge'],body['signature']).lower()==address
                    if fault=='expired_server':return {'json':{'detail':'Expired challenge'},'status':401}
                    return send({'access_token':'disposable','wallet_address':address,'token_type':'Bearer'})
                if method in ('POST','PUT'):assert headers.get('authorization')=='Bearer disposable'
                if path=='/authors/me':return send({'display_name':body['display_name']})
                if path=='/publications' and method=='POST':state['publication']=body;return send(body)
                if path.endswith('/editions'):
                    a=body['assets'][0];data=base64.b64decode(a['data_base64']);assert data==content.encode() and hashlib.sha256(data).hexdigest()==a['sha256']
                    meta={'role':'content','media_type':'text/plain','byte_length':len(data),'sha256':a['sha256']};state['asset']=meta;state['data']=data;state['eid']=body['edition_id']
                    manifest={'schema':'mcwp.great-library.edition.v1','purpose':'publish-great-library-edition',**scope,'wallet_address':address,**state['publication'],'edition_id':state['eid'],'edition_number':1,'access_mode':'free','assets':[meta.copy()]}
                    if fault=='manifest':manifest['assets'][0]['sha256']='c'*64
                    state['manifest']=json.dumps(manifest);return send({'edition_id':state['eid'],'edition_number':1,'access_mode':'free','published_at':None,'message':state['manifest']})
                if path.endswith('/publish'):
                    assert recover_personal_sign_address(state['manifest'],body['signature']).lower()==address;state['published']=True
                    return send({'edition_id':state['eid'],'published_at':'now','message':state['manifest']})
                if path=='/auth/logout':state['logout']=True;return send({'revoked':True})
                assert 'authorization' not in headers
                if path=='/publications':return send({'items':[{'title':title,'author_name':'Reference author','description':'Free reference edition','access_mode':'free','latest_edition_id':state['eid']}] if state.get('published') else []})
                if path.endswith('/assets'):return send({'items':[state['asset']]})
                if path.endswith('/assets/content'):return {'base64':base64.b64encode(state['data'] if fault!='bytes' else b'wrong').decode()}
                raise AssertionError((method,path))
            # Test actual saved script in a real DOM, with only browser environment
            # dependencies supplied by the fixture. No navigation/network required.
            page.expose_function('fixtureFetch',handle)
            page.expose_function('fixtureDigest',lambda data:list(hashlib.sha256(bytes(data)).digest()))
            html=saved['html'].replace('<script src="/script.js" defer></script>','').replace('<script src="/runtime.js" defer></script>','').replace('<link rel="stylesheet" href="/style.css">','')
            page.set_content(html)
            page.evaluate("""([script,secure])=>{
                const env={isSecureContext:secure,ethereum:{request:({method,params=[]})=>window.testWalletRequest(method,params)}};
                const loc={protocol:'http:',hostname:'127.0.0.1'};
                const crypt={subtle:{digest:async(alg,b)=>{if(alg!=='SHA-256')throw Error('Unexpected algorithm');return new Uint8Array(await window.fixtureDigest(Array.from(b))).buffer;}},randomUUID:()=>{const a=new Uint8Array(16);globalThis.crypto.getRandomValues(a);a[6]=(a[6]&15)|64;a[8]=(a[8]&63)|128;const h=Array.from(a,x=>x.toString(16).padStart(2,'0')).join('');return h.replace(/^(........)(....)(....)(....)(............)$/,'$1-$2-$3-$4-$5');}};
                const transport=async(url,options)=>{const r=await window.fixtureFetch(url,options);return new Response(r.base64?Uint8Array.from(atob(r.base64),x=>x.charCodeAt(0)):JSON.stringify(r.json),{status:r.status||200});};
                new Function('window','location','crypto','fetch',script)(env,loc,crypt,transport);
            }""",[saved['js'],fault!='origin'])
            fill_author(page,scope,title,content)
            if fault=='expired_server':
                expect(page.locator('#author-status')).to_contain_text('HTTP 401');assert len(signed)==1 and not state.get('published')
                assert not any(path=='/authors/me' for _,path in requests);return
            if fault in ('origin','scope','challenge','expiry_mismatch','expiry_type','expiry_negative','manifest'):
                expect(page.locator('#author-status')).to_contain_text('requires HTTPS' if fault=='origin' else 'mismatch');assert not state.get('published')
                assert len(signed)==(1 if fault=='manifest' else 0)
                if fault=='manifest':assert state['logout']
                return
            expect(page.locator('#author-status')).to_have_text('Published '+title);assert state['logout'] and len(signed)==2
            page.get_by_role('button',name='Read '+title).click()
            if fault=='bytes':expect(page.locator('#reader-status')).to_have_text('Asset integrity mismatch')
            else:
                expect(page.locator('#reader-status')).to_have_text('Verified content');expect(page.locator('#reader-content')).to_have_text(content)
                assert page.evaluate('window.executed') is None and page.locator('#reader-content *').count()==0
        finally:browser.close()


def live_browser(base,scope,ip=None):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser, browser_launch_options
    origin=urlsplit(base);title='Open Shelf '+uuid.uuid4().hex[:12];text='A reference edition. <script>not executable</script> café.'
    with sync_playwright() as p:
        if ip:
            # Pin browser DNS to the admitted host; keep ordinary certificate verification.
            browser=None
            for _,options in browser_launch_options():
                try:browser=p.chromium.launch(headless=True,args=['--no-sandbox','--no-proxy-server',f'--host-resolver-rules=MAP {origin.hostname} {ip}'],**options);break
                except Exception:continue
            assert browser is not None,'Chromium unavailable'
        else:browser,_=launch_semantic_browser(p)
        try:
            context=browser.new_context(service_workers='block');page=context.new_page()
            def restrict(route):
                u=urlsplit(route.request.url)
                if (u.scheme,u.netloc)==(origin.scheme,origin.netloc):route.continue_()
                else:route.abort()
            context.route('**/*',restrict)
            return browser_flow(page,base,scope,title,text)
        finally:browser.close()


@pytest.mark.skipif(os.environ.get('MCEL_GLR07F_LOCAL')!='1',reason='Explicit opt-in disposable local reference site')
def test_live_local_reference(tmp_path):
    from main_computer.container_runtime import resolve_container_runtime
    shutil.copytree(ROOT/'deploy/local-platform',tmp_path/'deploy/local-platform')
    site='glr07f-'+uuid.uuid4().hex[:16];report=ROOT/'runtime/reports/great_library_runtime'/site/'reference-local.json';report.parent.mkdir(parents=True)
    result={'site':site,'status':'FAIL','cleanup':'NOT_CREATED'}
    try:
        bind_test_package(tmp_path);create_reference(tmp_path,site)
        plan=ok(tmp_path,'plan',site,lane='local');r=ok(tmp_path,'publish',site,lane='local',plan_id=plan['plan_id'],confirm=True)['receipt'];assert r['verified'],r
        s=local.read_state(tmp_path,site);scope={'runtime_id':'great-library','deployment_id':s['deployment_id'],'network_scope':local.scope_name(s)}
        result.update(scope=scope,checks=live_browser(f"http://127.0.0.1:{s['port']}/",scope),status='PASS_LOCAL_REFERENCE')
    finally:
        try:
            if local.bound(tmp_path,site):
                s=local.read_state(tmp_path,site);local.check_ownership(tmp_path,site,s['service'],s)
                cmd=resolve_container_runtime(cwd=tmp_path,probe=False).compose_args('-p',w.site_compose_project_name(site),'-f',str(w.site_generated_compose_path(tmp_path,site)),'down','--volumes')
                subprocess.run(cmd,cwd=tmp_path,capture_output=True,timeout=120,check=True);result['cleanup']='REMOVED_DISPOSABLE'
        except Exception:result['status']='FAIL_CLEANUP';raise
        finally:report.write_text(json.dumps(result,indent=2));print('GLR07F',result['status'],report,flush=True)


def resume_selection():
    site=os.environ.get('MCEL_GLR07F_RESUME_SITE')
    receipt=os.environ.get('MCEL_GLR07F_RESUME_RECEIPT')
    if site is None and receipt is None:return None
    assert site and re.fullmatch(r'glr07f-[a-f0-9]{16}',site), 'Exact disposable GLR07F site required'
    assert receipt and re.fullmatch(r'[a-f0-9]{32}',receipt), 'Exact latest verified receipt required'
    return site,receipt


def legacy_reference_js(fixed):
    # Exact GLR07F preimage, not a general-purpose rewrite of authored sites.
    comment='      // Expiration is issued and enforced by the server, not the browser clock.\n'
    assert fixed.count(comment)==1
    fixed=fixed.replace(comment,'')
    fixed=fixed.replace('const m=JSON.parse(challenge.message);','const m=JSON.parse(challenge.message);const now=Math.floor(Date.now()/1000);')
    return fixed.replace('Number.isSafeInteger(m.expires_at) && m.expires_at>0','Number.isInteger(m.expires_at) && m.expires_at>now && m.expires_at<=now+150')


def update_reference_source(root,site,first):
    """Only update the exact disposable reference, with the existing revision CAS."""
    saved=w.read_website_project_files(root,site);source=reference_files()
    assert saved['html']==w.ensure_page_runtime_script(source['html']) and saved['css']==source['css'], 'Reference source changed; review required'
    assert saved['js'] in (legacy_reference_js(source['js']),source['js']), 'Reference JavaScript changed; review required'
    assert saved['revision']==first['observed_revision'], 'Saved revision differs from verified receipt; review before resuming'
    if saved['js']==source['js']:return False
    w.save_website_project_files(root,site,js=source['js'],expected_revision=saved['revision'])
    return True


def resume_reference(root,site,first,client,reconcile):
    from main_computer import web_studio_coolify as api, web_studio_glr_remote as glr, web_studio_publishing as pub
    item=api.owned(client,first['target'],first['remote_owner'],first['resource_uuid'])
    assert item and api.observed_spec(item)==first['compose_digest']
    prior=api.saved_spec(item)
    if not update_reference_source(root,site,first):return first
    second=reconcile(publish(root,site))
    assert second['verified'] and second['receipt_id']!=first['receipt_id'] and second['resource_uuid']==first['resource_uuid']
    assert second['packaged_runtime_verify']==first['packaged_runtime_verify']
    stored=pub._remote_receipts(root,site)[-1];assert stored['receipt_id']==second['receipt_id'] and stored['remote_owner']==first['remote_owner']
    item=api.owned(client,stored['target'],stored['remote_owner'],stored['resource_uuid'])
    assert item and api.observed_spec(item)==stored['compose_digest']
    current=api.saved_spec(item)
    assert current['volumes']==prior['volumes'] and all(current['services'][k]==prior['services'][k] for k in (glr.API,glr.DB)), 'Backend topology changed'
    return second


@pytest.mark.parametrize('site,receipt,valid',[(None,None,True),('glr07f-'+'a'*16,'b'*32,True),('glr07f-'+'a'*16,None,False),(None,'b'*32,False),('open-shelf','b'*32,False),('glr07e-'+'a'*16,'b'*32,False),('glr07f-'+'a'*16,'bad',False)])
def test_reference_resume_selection(monkeypatch,site,receipt,valid):
    for name,value in [('MCEL_GLR07F_RESUME_SITE',site),('MCEL_GLR07F_RESUME_RECEIPT',receipt)]:
        if value is None:monkeypatch.delenv(name,raising=False)
        else:monkeypatch.setenv(name,value)
    if valid:assert resume_selection()==(None if site is None else (site,receipt))
    else:
        with pytest.raises(AssertionError):resume_selection()


@pytest.mark.parametrize('change',['none','fixed','html','css','js','revision'])
def test_reference_resume_source(tmp_path,change):
    bind_test_package(tmp_path);site='glr07f-'+'a'*16;create_reference(tmp_path,site);source=reference_files()
    w.save_website_project_files(tmp_path,site,js=legacy_reference_js(source['js']) if change!='fixed' else source['js'])
    saved=w.read_website_project_files(tmp_path,site);first={'observed_revision':saved['revision']}
    if change in ('html','css','js'):w.save_website_project_files(tmp_path,site,**{change:'edited'})
    if change=='revision':first['observed_revision']='wrong'
    before=w.read_website_project_files(tmp_path,site)
    if change in ('none','fixed'):
        assert update_reference_source(tmp_path,site,first)==(change=='none')
        after=w.read_website_project_files(tmp_path,site)
        assert after['js']==source['js'] and all(after[k]==before[k] for k in ('html','css','builder'))
    else:
        with pytest.raises(AssertionError):update_reference_source(tmp_path,site,first)
        assert w.read_website_project_files(tmp_path,site)==before


def test_reference_resume_republish(repo,monkeypatch):
    from test_great_library_runtime_remote import setup, resume_receipt
    from test_mcel_web_studio_ws09d3 import SITE, RID
    from main_computer import web_studio_publishing as pub
    root,c,_=setup(repo,monkeypatch);source=reference_files()
    w.save_website_project_files(root,SITE,html=source['html'],css=source['css'],js=legacy_reference_js(source['js']))
    first=publish(root,SITE);assert first['verified']
    rows=pub._remote_receipts(root,SITE);stored=rows[-1]
    binding={k:stored['target'][k] for k in ('origin_digest','generation','environment_id','environment_name','server_ip','management_transport')}
    binding['environment_name']='website-harness';stored['target']['environment_name']='website-harness'
    # Exercise common read-only admission against the reference report; then
    # restore the fixture's ordinary smoke placement for the actual publisher.
    anchor=root/'runtime/reports/great_library_runtime'/SITE/'reference-remote.json';anchor.parent.mkdir(parents=True)
    anchor.write_text(json.dumps({'site':SITE,'url':CONFIG['domain'],'resource_uuid':RID,'receipt_id':first['receipt_id'],'status':'FAIL'}));original=anchor.read_bytes();writes=c.calls[:]
    with monkeypatch.context() as m:
        m.setattr(pub,'_remote_receipts',lambda *a:rows)
        admitted=resume_receipt(root,SITE,first['receipt_id'],CONFIG,c,binding,report_name='reference-remote.json')
    assert c.calls==writes and anchor.read_bytes()==original
    admitted['target']['environment_name']='smoke'
    second=resume_reference(root,SITE,admitted,c,lambda r:r)
    assert second['verified'] and c.calls[len(writes):]==[('PATCH','/services/'+RID),('POST','/services/'+RID+'/restart?latest=false')]
    assert w.read_website_project_files(root,SITE)['js']==source['js'] and anchor.read_bytes()==original
    writes=c.calls[:];assert resume_reference(root,SITE,pub._remote_receipts(root,SITE)[-1],c,lambda r:r)['receipt_id']==second['receipt_id'];assert c.calls==writes


@pytest.mark.skipif(os.environ.get('MCEL_GLR07F_REMOTE')!='1',reason='Explicit opt-in fresh or resumed remote website-harness reference site')
def test_live_remote_reference():
    from main_computer import web_studio_coolify as api, web_studio_publishing as pub
    from main_computer.website_coolify_harness import wait
    config=CONFIG|{k:os.environ['MCEL_WS09D3_'+k.upper()] for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid')}
    resume=resume_selection()
    site=resume[0] if resume else 'glr07f-'+uuid.uuid4().hex[:16]
    url,token,_,_,_=api.registered_controller(ROOT/'runtime/state',config['network'],config['controller_id'],site)
    client=api.Coolify(url,token,registered_controller=True)
    host=client.request('GET','/servers/'+config['server_uuid'])['ip']
    if host in ('localhost','127.0.0.1','::1','host.docker.internal'):host=api.urlsplit(client.url).hostname
    ips=api.addresses(host);assert len(ips)==1;ip=next(iter(ips));assert ':' not in ip
    config['domain']='https://'+site+'.'+ip+'.sslip.io/'
    client,binding=api.context(ROOT,config);assert binding['environment_name']=='website-harness'
    folder=ROOT/'runtime/reports/great_library_runtime'/site
    if resume:
        from test_great_library_runtime_remote import resume_receipt
        first=resume_receipt(ROOT,site,resume[1],config,client,binding,report_name='reference-remote.json')
        report=folder/('reference-resume-'+uuid.uuid4().hex+'.json')
    else:
        assert not (ROOT/'runtime/websites'/site).exists()
        folder.mkdir(parents=True);report=folder/'reference-remote.json'
    result={'site':site,'url':config['domain'],'status':'FAIL','cleanup':'NOT_CREATED'}
    if resume:result.update(mode='resume',resume_receipt_id=resume[1],receipt_id=first['receipt_id'],resource_uuid=first['resource_uuid'],cleanup='EXISTING_RETAINED')
    def journal():report.write_text(json.dumps(result,indent=2),encoding='utf-8')
    def reconcile(r):
        result.update(receipt_id=r['receipt_id'],resource_uuid=r.get('resource_uuid'));journal();print('GLR07F RECEIPT',r['receipt_id'],r.get('resource_uuid'),flush=True)
        if not r['verified']:
            assert r['state']=='reconciliation_required',r.get('verification_error')
            def observe():
                v=ok(ROOT,'reconcile',site,receipt_id=r['receipt_id'])['receipt'];result['verification_error']=v.get('verification_error');journal()
                return v if v['verified'] else None
            r=wait(observe,600,'GLR07F_REMOTE_NOT_VERIFIED')
        return r
    try:
        if resume:
            print('GLR07F RESUME',site,config['domain'],flush=True);journal()
            r=resume_reference(ROOT,site,first,client,reconcile)
        else:
            create_reference(ROOT,site);ok(ROOT,'configure-target',site,config=json.dumps(config),confirm=True)
            r=reconcile(publish(ROOT,site))
        result.update(receipt_id=r['receipt_id'],resource_uuid=r['resource_uuid']);journal()
        proof=r['packaged_runtime_verify'];scope={'runtime_id':'great-library','deployment_id':proof['deployment_id'],'network_scope':proof['network_scope']}
        result.update(scope=scope,checks=live_browser(config['domain'],scope,ip));journal()
        stored=pub._remote_receipts(ROOT,site)[-1];assert stored['receipt_id']==r['receipt_id']
        item=api.owned(client,stored['target'],stored['remote_owner'],stored['resource_uuid']);assert item and api.observed_spec(item)==stored['compose_digest']
        client.request('POST','/services/'+item['uuid']+'/stop?docker_cleanup=false')
        wait(lambda:client.request('GET','/services/'+item['uuid']).get('status','').split(':')[0] in ('exited','stopped'),180,'GLR07F_STOP_NOT_VERIFIED')
        result.update(status='PASS_REMOTE_REFERENCE',cleanup='STOPPED_VOLUMES_RETAINED')
    finally:journal();print('GLR07F',result['status'],report,flush=True)
