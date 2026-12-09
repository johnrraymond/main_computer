"""WS09C2: shared image admission, draft overlay, recovery and editor integration."""
import base64
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import pytest
from main_computer import website_assets as a
from main_computer import website_mutation_authority as m
from main_computer import website_project_manifest as w
from main_computer.web_studio_preview import SERVICE
from main_computer.web_studio_publishing import _fingerprint
from test_mcel_web_studio_ws02 import BASE, call, seed
from test_mcel_web_studio_ws04 import request

ROOT = Path(__file__).resolve().parents[1]
SITE = 'alpha-site'
SCRIPTS = ROOT/'main_computer/web/applications/scripts'


def png(rgb=(10,20,30)):
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+bytes(rgb)*2)*2))+chunk(b'IEND',b'')


def payload(data):
    return {'assets/ws-'+hashlib.sha256(data).hexdigest()+'.png':base64.b64encode(data).decode()}


def saved(root): return w.read_website_project_files(root,SITE)


def save(root, revision, assets, files=None):
    return call(root,BASE+'/save',{'site_id':SITE,'revision':revision,'files':files or {},'assets':assets})


@pytest.fixture
def repo(tmp_path):
    seed(tmp_path)
    return tmp_path


def test_inventory_is_site_scoped_read_only_and_revision_bound(repo):
    site=repo/'runtime/websites'/SITE
    before=saved(repo); beta=w.read_website_project_files(repo,'beta-site')
    folder=site/'assets';folder.mkdir();(folder/'nested').mkdir()
    (folder/'nested'/'photo.png').write_bytes(png());(folder/'private.png').write_bytes(png())
    (folder/'not-image.png').write_bytes(b'not image');(folder/'secret.json').write_text('secret')
    observed=saved(repo);assert observed['revision']!=before['revision']
    status,result=call(repo,BASE+'/assets?site='+SITE)
    assert status==200 and result['site_id']==SITE and result['revision']==observed['revision']
    assert result['assets']==[{'path':'assets/nested/photo.png','mime':'image/png','data':base64.b64encode(png()).decode()}]
    assert call(repo,BASE+'/assets?site=beta-site')[1]['assets']==[]
    assert w.read_website_project_files(repo,'beta-site')==beta and saved(repo)==observed
    (folder/'nested'/'photo.png').write_bytes(png((1,2,3)))
    assert save(repo,observed['revision'],payload(png()),{'css':'/* stale */'})[0]==409
    assert not (site/next(iter(payload(png())))).exists()


def test_draft_preview_then_atomic_save_and_publish_fingerprint(repo):
    before=saved(repo); beta=w.read_website_project_files(repo,'beta-site'); site=repo/'runtime/websites'/SITE
    data=png(); assets=payload(data); name=next(iter(assets)); html='<html><head><title>Asset</title></head><body><img src="'+name+'"></body></html>'
    target={'lane':'local'}; fingerprint=_fingerprint(repo,w.load_website_project(repo,SITE),target)
    preview={'site_id':SITE,'revision':before['revision'],'overlay':{'html':html},'mode':'draft','assets':assets}
    status,draft=call(repo,BASE+'/preview',preview); assert status==200,draft
    status,persistent=call(repo,BASE+'/preview',{'site_id':SITE,'revision':before['revision'],'overlay':{},'mode':'saved'});assert status==200
    try:
        assert request(draft,'/'+name)[2]==data and request(draft,'/')[2].find(name.encode())>=0
        assert request(persistent,'/'+name)[0]==404
        assert call(repo,BASE+'/preview',{**preview,'mode':'saved','overlay':{}})[0]==400
        assert saved(repo)==before and not (site/name).exists()
        status,after=save(repo,before['revision'],assets,{'html':html});assert status==200,after
        assert (site/name).read_bytes()==data and name in after['html'] and after['revision']!=before['revision']
        assert _fingerprint(repo,w.load_website_project(repo,SITE),target)!=fingerprint
        assert request(persistent,'/'+name)[0]==404 # immutable snapshot
        assert w.read_website_project_files(repo,'beta-site')==beta
        assert save(repo,before['revision'],assets,{'css':'/* stale */'})[0]==409
    finally:
        for v in (draft,persistent):SERVICE.release(repo,v['token'])


@pytest.mark.parametrize('bad', [b'<svg onload="alert(1)"/>',b'\x89PNG\r\n\x1a\n',png()+b'private suffix',png()[:-1],png()[:30]+b'bad'+png()[33:]])
def test_invalid_content_never_writes_source_or_asset(repo,bad):
    before=saved(repo)
    status,result=save(repo,before['revision'],payload(bad),{'css':'/* must not save */'})
    assert status==400,result
    assert saved(repo)==before
    assert not (repo/'runtime/websites'/SITE/'assets').exists()


def test_paths_hashes_replacements_and_links_refused(repo):
    before=saved(repo); data=png(); assets=payload(data); name=next(iter(assets)); encoded=assets[name]; site=repo/'runtime/websites'/SITE
    for bad in ({'../beta-site/photo.png':encoded},{'assets/private.png':encoded},{'assets/ws-'+'0'*64+'.png':encoded},{name:'!!!'},{name:encoded+'A'}):
        assert save(repo,before['revision'],bad,{'css':'/* must not write */'})[0]==400
    assert saved(repo)==before
    (site/'assets').mkdir();(site/name).write_bytes(png((200,100,50)))
    latest=saved(repo);assert save(repo,latest['revision'],assets)[0]==400
    assert (site/name).read_bytes()!=data and saved(repo)==latest
    (site/name).unlink(); (site/'assets').rmdir()
    other=repo/'runtime/websites/beta-site/assets';other.mkdir();
    try:(site/'assets').symlink_to(other,target_is_directory=True)
    except OSError:pytest.skip('Symlinks unavailable to this Windows account')
    assert call(repo,BASE+'/assets?site='+SITE)[0]==400
    assert save(repo,before['revision'],assets)[0] in (400,409)
    assert list(other.iterdir())==[]


def test_large_existing_image_does_not_break_source_revision(repo):
    site=repo/'runtime/websites'/SITE; (site/'assets').mkdir(); (site/'assets/large.png').write_bytes(b'x'*(a.MAX_IMAGE+1))
    v=saved(repo); assert call(repo,BASE+'/assets?site='+SITE)[0]==400
    assert call(repo,BASE+'/save',{'site_id':SITE,'revision':v['revision'],'files':{'css':'/* editable */'}})[0]==200


def test_asset_only_save_and_idempotent_content(repo):
    before=saved(repo); assets=payload(png()); name=next(iter(assets)); path=repo/'runtime/websites'/SITE/name
    status,v=save(repo,before['revision'],assets);assert status==200,v
    assert path.read_bytes()==png() and v['revision']!=before['revision']
    assert save(repo,v['revision'],assets)[0]==200
    assert path.read_bytes()==png()


def test_forced_process_termination_recovers_source_and_asset(repo):
    before=saved(repo);assets=payload(png()); name=next(iter(assets));path=repo/'runtime/websites'/SITE/name
    code='''import os,sys,json
from pathlib import Path
from main_computer import website_mutation_authority as m
from main_computer import website_project_manifest as w
root=Path(sys.argv[1]); revision=sys.argv[2]; assets=json.loads(sys.argv[3]); original=m.atomic_bytes
# Stop after the asset has been replaced, before subsequent source replacements.
def interrupt(path,data):
    original(path,data)
    if path.name.startswith('ws-') and path.suffix=='.png': os._exit(73)
m.atomic_bytes=interrupt
w.save_website_project_files(root,'alpha-site',html='<h1>Recovered</h1><img src="'+next(iter(assets))+'">',expected_revision=revision,assets=assets)
'''
    proc=subprocess.run([sys.executable,'-c',code,str(repo),before['revision'],json.dumps(assets)],cwd=ROOT,capture_output=True,timeout=45)
    assert proc.returncode==73,proc.stderr
    journal=repo/'runtime/.website-mutations'/f'{SITE}.json';assert journal.exists() and path.read_bytes()==png()
    recovered=saved(repo);assert 'Recovered' in recovered['html'] and name in recovered['html'] and recovered['revision']!=before['revision']
    assert path.read_bytes()==png() and not journal.exists()


def test_recovery_rejects_noncanonical_asset_journal(repo):
    before=saved(repo);site=repo/'runtime/websites'/SITE;bad=b'not an image';name=next(iter(payload(bad)))
    with m.authority(repo):
        journal=m.state_dir(repo)/(SITE+'.json')
        record={'version':1,'site':SITE,'entries':{name:{'before':None,'after':m.digest(bad),'data':payload(bad)[name]}}}
        m.atomic_bytes(journal,json.dumps(record).encode())
    with pytest.raises(m.MutationRecoveryError):saved(repo)
    assert journal.exists() and not (site/name).exists()


# Browser tests exercise the real adapter, ports and project routes. The default
# explicitly labeled protocol double does NOT certify actual GrapesJS behavior.
DOUBLE=r'''({init(opts){let html='',css='',select=null,selected=null;const library=new Map(opts.assetManager.assets.map(x=>[x.src,x]));const d=document.implementation.createHTMLDocument('double');const events={};const changed=()=>{for(const f of events.update||[])f()};const editor={Canvas:{getDocument:()=>d},onReady(f){f()},on(n,f){(events[n]??=[]).push(f)},setComponents(v){html=v;changed()},setStyle(v){css=v;changed()},getHtml(){return html},getCss(){return css},BlockManager:{add(){}},AssetManager:{add(x){library.set(x.src,x)},open(opts){select=opts.select},close(){},getAll(){return [...library.values()]}},getSelected(){return selected},testSelectFirst(){selected={get:k=>k==='tagName'?'img':null,addAttributes(){},set(k,v){const t=document.createElement('template');t.innerHTML=html;t.content.querySelector('img').setAttribute(k,v);html=t.innerHTML;changed()}}},addComponents(x){const el=document.createElement('img');for(const [k,v] of Object.entries(x.attributes))el.setAttribute(k,v);html+=el.outerHTML;changed()},destroy(){opts.container.replaceChildren()},testPick(name){const row=[...library.values()].find(x=>x.name===name);select({getSrc:()=>row.src},true)}};window.wsAssetEditor=editor;return editor}})'''


def browser_workflow(repo, actual):
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from test_mcel_web_studio_ws03 import TEST_URL, is_editor_resource
    site=repo/'runtime/websites'/SITE;(site/'assets').mkdir();(site/'assets/a.png').write_bytes(png());(site/'assets/b.png').write_bytes(png())
    w.save_website_project_files(repo,SITE,html='<html><head><title>Assets</title></head><body><main><h1>Existing</h1><img src="assets/a.png"><img src="./assets/b.png"></main></body></html>',css='h1 {color:blue}')
    initial=saved(repo); beta=w.read_website_project_files(repo,'beta-site')
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw);page=browser.new_page(viewport={'width':1440,'height':900});errors=[];unexpected=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.expose_function('wsRequest',lambda path,body:call(repo,path,body))
        html='<html><head><title>Asset acceptance</title></head><body><textarea id="draft"></textarea><div id="design"></div><div id="status"></div></body></html>'
        try:
            if actual:
                page.route(TEST_URL,lambda r:r.fulfill(status=200,content_type='text/html',body=html))
                page.on('request',lambda r:unexpected.append(r.url) if r.url.startswith(('http:','https:')) and r.url!=TEST_URL and not is_editor_resource(r,page.main_frame) else None)
                page.goto(TEST_URL,wait_until='load')
                page.evaluate('''()=>{const append=document.head.append.bind(document.head);document.head.append=(...nodes)=>{for(const n of nodes)if(n.tagName==='SCRIPT'&&n.src.includes('/grapesjs/')){const loaded=n.onload;n.onload=e=>{const init=window.grapesjs.init.bind(window.grapesjs);window.grapesjs.init=opts=>{const ed=init(opts);window.wsAssetEditor=ed;return ed};loaded(e)}}return append(...nodes)}}''')
            else:
                page.set_content(html)
                # The local protocol-double harness has an opaque origin. Use
                # native Python SHA-256 for that one browser API only; actual
                # engine acceptance uses secure-context browser WebCrypto.
                page.expose_function('testHash',lambda values:list(hashlib.sha256(bytes(values)).digest()))
                page.evaluate('''()=>{if(!crypto.subtle)Object.defineProperty(crypto,'subtle',{value:{digest:async(_,v)=>new Uint8Array(await testHash(Array.from(new Uint8Array(v)))).buffer}})}''')
                page.evaluate('window.testEngine='+DOUBLE)
            for name in ('mcel-web-studio-design.js','mcel-web-studio-ports.js'):page.add_script_tag(content=(SCRIPTS/name).read_text(encoding='utf-8'))
            page.evaluate('''actual=>{const draft=document.querySelector('#draft'),status=document.querySelector('#status');const notice=s=>status.textContent=s;window.design=McelWebStudioDesign.create({host:()=>document.querySelector('#design'),notice,...(actual?{}:{loader:async()=>testEngine})});window.port=McelWebStudioPorts.create({design,notice,readDraft:()=>draft.value,restoreDraft:v=>{draft.value=v},confirm:()=>true,fetcher:async(path,opts={})=>{const [s,v]=await wsRequest(path,opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(v),{status:s})}});window.run=async(n,a={})=>{const args={site:'alpha-site',...a};const risk=n==='save-file'?'consequential':'external-read';return port.invoke({appId:'web-studio',intentId:'intent:'+n,effectId:'effect:'+n+'.request',capabilityId:'capability:project-'+(risk==='consequential'?'writer':'reader'),runtimeMethod:n.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),risk,operation:n,arguments:args})};port.beforeCollectionSelection('intent:choose-site','alpha-site')}''',actual)
            page.evaluate("run('open-site')");page.evaluate("run('open-design')")
            assert page.evaluate("design.serialize('alpha-site')")=={'html':initial['html'],'css':initial['css']}
            if actual:
                page.wait_for_function("()=>{const imgs=[...wsAssetEditor.Canvas.getDocument().querySelectorAll('img')];return imgs.length===2&&imgs.every(i=>i.complete&&i.naturalWidth>0)}")
                assert page.evaluate("window.grapesjs.version")=="0.22.14"
            assert page.evaluate('wsAssetEditor.getHtml().includes("#wsasset=")')
            # Validate temporary aliases as real raster URLs even in the double.
            assert page.evaluate("""async()=>{const t=document.createElement('template');t.innerHTML=wsAssetEditor.getHtml();const images=[...t.content.querySelectorAll('img')];return images.length===2&&(await Promise.all(images.map(async image=>{const live=new Image();live.src=image.getAttribute("src");await live.decode();return live.naturalWidth===2}))).every(Boolean)}""")
            page.locator('[aria-label="Import project image"]').set_input_files({'name':'local.png','mimeType':'image/png','buffer':png((99,10,20))})
            page.wait_for_function('()=>document.querySelector("#status").textContent.includes("Image staged in project library")')
            imported=page.evaluate('design.pendingAssets()');assert len(imported)==1;name=next(iter(imported));data=base64.b64decode(imported[name]);a.validate_import(name,data)
            assert not (site/name).exists() and saved(repo)==initial
            assert page.evaluate('port.dirty()') is True
            page.get_by_role('button',name='Insert or replace project image').click()
            if actual:
                # Real asset manager UI, double-click confirms selection.
                assert page.locator('.gjs-am-add-asset').count()==0
                page.locator('.gjs-am-asset').filter(has_text=name).dblclick(timeout=15000)
            else:page.evaluate('n=>wsAssetEditor.testPick(n)',name)
            edited=page.evaluate("design.serialize('alpha-site')")['html'];assert name in edited and 'assets/a.png' in edited and './assets/b.png' in edited and '#wsasset=' not in edited
            assert saved(repo)==initial
            # Select the first existing image, then replace it without adding another image.
            if actual:page.evaluate("wsAssetEditor.select(wsAssetEditor.getWrapper().find('img')[0])")
            else:page.evaluate('wsAssetEditor.testSelectFirst()')
            page.get_by_role('button',name='Insert or replace project image').click()
            if actual:page.locator('.gjs-am-asset').filter(has_text=name).dblclick(timeout=15000)
            else:page.evaluate('n=>wsAssetEditor.testPick(n)',name)
            replacement=page.evaluate("design.serialize('alpha-site').html")
            assert 'src=\"assets/a.png\"' not in replacement and replacement.count(name)==2 and './assets/b.png' in replacement
            assert saved(repo)==initial
            page.evaluate("run('stage-design')");assert page.evaluate('port.dirty()') is True
            # A stale source write must retain both staged image and HTML.
            w.save_website_project_files(repo,SITE,css='/* competing */')
            with pytest.raises(Exception,match='Website changed'):
                page.evaluate("run('save-file',{body:document.querySelector('#draft').value})")
            assert name in page.locator('#draft').input_value() and not (site/name).exists()
            page.evaluate("run('discard-draft')");assert not page.evaluate('port.dirty()') and not (site/name).exists()
            page.evaluate("run('open-design')")
            page.locator('[aria-label="Import project image"]').set_input_files({'name':'local.png','mimeType':'image/png','buffer':png((99,10,20))})
            page.wait_for_function('()=>document.querySelector("#status").textContent.includes("Image staged in project library")')
            page.get_by_role('button',name='Insert or replace project image').click()
            if actual:page.locator('.gjs-am-asset').filter(has_text=name).dblclick(timeout=15000)
            else:page.evaluate('n=>wsAssetEditor.testPick(n)',name)
            page.evaluate("run('stage-design')");page.evaluate("run('save-file',{body:document.querySelector('#draft').value})")
            assert (site/name).read_bytes()==data and name in saved(repo)['html'] and '#wsasset=' not in saved(repo)['html']
            assert w.read_website_project_files(repo,'beta-site')==beta and not page.evaluate('port.dirty()')
            page.evaluate('port.dispose()');assert page.locator('[data-web-studio-canvas]').count()==0
            assert not errors,errors
            assert not unexpected,unexpected
        finally:browser.close()


def test_browser_asset_contract_double(repo):browser_workflow(repo,False)


@pytest.mark.skipif(os.environ.get('MCEL_WS09C2_LIVE_GRAPES')!='1',reason='Opt-in actual pinned GrapesJS engine')
def test_browser_actual_grapes_asset_workflow(repo):browser_workflow(repo,True)
