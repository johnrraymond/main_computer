"""E1 actual shell, File Explorer and OnlyOffice with isolated fixture transport.
The srcdoc fixture substitutes frame transport/address and history/storage only;
not the application preparation, capability dispatch, or commit logic.
"""
import pytest
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from tools.mcel_phase2b_browser import launch_semantic_browser
from test_mcel_onlyoffice_native import STUB

FILE_STUB = '''<script>
if(!crypto.randomUUID)Object.defineProperty(crypto,'randomUUID',{value:()=>"fixture-handoff-"+Math.random().toString(36).slice(2)});
window.fetch=async(url,opts)=>{let d={ok:true};const q=JSON.parse(opts.body||'{}');
if(url.endsWith('/roots'))d.roots=[{id:'workspace',label:'Workspace'}];
else if(url.endsWith('/list'))Object.assign(d,{root_id:q.root_id,relative_path:'',entries:[{relative_path:'Book.xlsx',name:'Book.xlsx',kind:'file',category:'spreadsheet',suggested_app:'onlyoffice',bytes:8}]});
else throw Error('Unexpected fixture '+url);return {ok:true,json:async()=>d};};
</script>'''
DEST_STUB = STUB.replace("else if(url.endsWith('/config'))", "else if(url.endsWith('/import-file')){parent.importCalls.push(a);d.path='Book.xlsx';d.disposition='managed';}\nelse if(url.endsWith('/config'))")
DEST_STUB = DEST_STUB.replace("if(url.endsWith('/files'))d.files=books;", "if(url.endsWith('/files')){if(!window.released){await new Promise(r=>parent.releaseDestination=r);window.released=true;}d.files=books;}")
STORAGE = '''() => {const data=new Map();Object.defineProperty(window,'sessionStorage',{value:{get length(){return data.size},key:i=>[...data.keys()][i]??null,getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,String(v))}});window.commits=[];window.importCalls=[];history.pushState=(s,t,url)=>{commits.push(url);};}'''

@pytest.fixture(scope='module')
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b,_=launch_semantic_browser(p)
        try:yield b
        finally:b.close()

def start(browser, *, bad_destination=False):
    page=browser.new_page(viewport={'width':1280,'height':800});page.set_default_timeout(12000)
    page.route('**/*',lambda route:route.abort())
    html=render_applications_shell_candidate(canonical_promoted=True)
    old='child.location.pathname===t.plan.route &&\n      child.location.search===(\'?\'+childOnlyKey+\'=1\')'
    assert old in html
    html=html.replace(old,'child.location.href==="about:srcdoc"',1)
    old='candidate.src=plan.route+"?"+childOnlyKey+"=1";frame.after(candidate);'
    assert old in html
    html=html.replace(old,'candidate.srcdoc=root.__pilotDestination;frame.after(candidate);',1)
    page.set_content(html,wait_until='load');page.evaluate(STORAGE)
    office=render_onlyoffice_page().replace('</head>',DEST_STUB+'</head>')
    if bad_destination:office=office.replace("if(url.endsWith('/files')){", "if(url.endsWith('/files')){throw Error('FIXTURE_INVENTORY_REFUSED');",1)
    page.evaluate('(html)=>window.__pilotDestination=html',office)
    source=render_semantic_page('file-manager',promoted=True).replace('</head>',FILE_STUB+'</head>')
    page.evaluate('''html=>{__mcelApplicationsShell.select('file-explorer',true);const f=document.querySelector('#mcel-shell-frame');f.srcdoc=html;commits.length=0;}''',source)
    frame=page.locator('#mcel-shell-frame').element_handle().content_frame()
    frame.wait_for_function("window.__mcelWorkbench?.appId==='file-explorer'")
    for intent,args,expected in [('load-roots',{},'completed'),('choose-root',{'key':'workspace'},'selected'),('browse',{},'completed'),('choose-entry',{'key':'Book.xlsx'},'selected')]:
        r=frame.evaluate('([intent,args])=>__mcelWorkbench.app.execute("intent:"+intent,args)',[intent,args])
        assert r['disposition']==expected,r
    return page,frame

def request(frame):
    frame.evaluate('()=>{window.openReceipt=__mcelWorkbench.app.execute("intent:open-with");}')

def test_actual_native_hosts_commit_only_after_confirmation_surface(browser):
    p,f=start(browser)
    try:
        request(f);p.wait_for_function('typeof releaseDestination==="function"')
        assert p.evaluate('()=>({active:__mcelApplicationsShell.getActive(),history:commits.length,source:document.querySelector("#mcel-shell-frame").contentWindow.__mcelWorkbench.appId,imports:importCalls.length})')=={'active':'file-explorer','history':0,'source':'file-explorer','imports':0}
        p.evaluate('()=>releaseDestination()')
        p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="presented"')
        child=p.frame_locator('#mcel-shell-frame');child.locator('[data-oo-navigation-handoff]').wait_for()
        assert p.evaluate('()=>({active:__mcelApplicationsShell.getActive(),commits,imports:importCalls.length,staged:document.querySelectorAll("[data-mcel-staged-resource]").length})')=={'active':'onlyoffice','commits':['/applications/onlyoffice'],'imports':0,'staged':0}
        child.get_by_role('button',name='Cancel',exact=True).click()
        assert child.locator('[data-oo-navigation-handoff]').count()==0
        assert p.evaluate('importCalls.length')==0
    finally:p.close()

def test_failed_native_receiver_keeps_source(browser):
    p,f=start(browser,bad_destination=True)
    try:
        request(f);p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="refused"')
        assert p.evaluate('()=>({active:__mcelApplicationsShell.getActive(),commits,imports:importCalls.length,staged:document.querySelectorAll("[data-mcel-staged-resource]").length})')=={'active':'file-explorer','commits':[],'imports':0,'staged':0}
        assert f.evaluate('async()=> (await openReceipt).disposition')=='failed'
    finally:p.close()

def test_history_failure_preserves_source_and_no_import(browser):
    p,f=start(browser)
    try:
        request(f);p.wait_for_function('typeof releaseDestination==="function"');p.evaluate('()=>{history.pushState=()=>{throw Error("fixture history failure")};releaseDestination()}')
        p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="uncertain"')
        assert p.evaluate('()=>({active:__mcelApplicationsShell.getActive(),imports:importCalls.length,staged:document.querySelectorAll("[data-mcel-staged-resource]").length})')=={'active':'file-explorer','imports':0,'staged':0}
    finally:p.close()

def test_explicit_confirmation_calls_import_once(browser):
    p,f=start(browser)
    try:
        request(f);p.wait_for_function('typeof releaseDestination==="function"');p.evaluate('()=>releaseDestination()')
        p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="presented"')
        child=p.frame_locator('#mcel-shell-frame');child.locator('[data-oo-navigation-handoff]').wait_for()
        dest=p.locator('#mcel-shell-frame').element_handle().content_frame()
        dest.evaluate('()=>{const b=document.querySelector("[data-oo-navigation-handoff] button");b.onclick();b.onclick();}')
        p.wait_for_function('importCalls.length===1')
        assert p.evaluate('importCalls')==[{'root_id':'workspace','relative_path':'Book.xlsx'}]
    finally:p.close()


def test_user_navigation_cancels_prepared_receiver(browser):
    p,f=start(browser)
    try:
        request(f);p.wait_for_function('typeof releaseDestination==="function"')
        # A new user navigation cancels the uncommitted activation.
        p.evaluate('()=>__mcelApplicationsShell.select("file-explorer",true)')
        assert p.evaluate('()=>({status:__mcelApplicationsShell.getLastResourceActivationReceipt().status,reason:__mcelApplicationsShell.getLastResourceActivationReceipt().reason,active:__mcelApplicationsShell.getActive(),imports:importCalls.length,staged:document.querySelectorAll("[data-mcel-staged-resource]").length})')=={'status':'refused','reason':'cancelled-by-navigation','active':'file-explorer','imports':0,'staged':0}
    finally:p.close()


def test_source_document_replacement_cannot_commit(browser):
    p,f=start(browser)
    try:
        request(f);p.wait_for_function('typeof releaseDestination==="function"')
        p.evaluate('()=>document.querySelector("#mcel-shell-frame").srcdoc="<p>replacement source</p>"')
        p.frame_locator('#mcel-shell-frame').locator('p').wait_for()
        p.wait_for_function('__mcelApplicationsShell.getLastResourceActivationReceipt()?.status==="refused"')
        assert p.evaluate('()=>({active:__mcelApplicationsShell.getActive(),commits,imports:importCalls.length,staged:document.querySelectorAll("[data-mcel-staged-resource]").length})')=={'active':'file-explorer','commits':[],'imports':0,'staged':0}
    finally:p.close()


def test_activation_reservation_shares_delivery_ledger():
    import subprocess
    from pathlib import Path
    helper=Path(__file__).resolve().parents[1]/'main_computer/web/applications/scripts/mcel-resource-navigation.js'
    script=r'''const assert=require('node:assert/strict');require(process.argv[1]);const {create,schema}=globalThis.McelResourceNavigation;
const routes={'file-explorer':'/applications/file-explorer',onlyoffice:'/applications/onlyoffice'}, data=new Map(), doc={};
const storage={get length(){return data.size},key:i=>[...data.keys()][i]??null,getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
const c=create({schema,routes,fileHandlers:{spreadsheet:'onlyoffice'},slots:{}},{currentRoot:()=>true,storage:()=>storage,maxReceipts:2});
const q={schema,operation:'open',placement:'current',handoffId:'fixture-activation-1',target:{kind:'file',appId:'onlyoffice',category:'spreadsheet',rootId:'workspace',relativePath:'book.xlsx'}};
(async()=>{const a=c.reserveActivation(q);assert.equal(a.status,'reserved');assert.equal(c.reserveActivation(q).status,'reconciliation-required');assert.equal(a.complete('presented'),'presented');assert.equal(a.complete('refused'),'presented');let effects=0;const p=c.attachRoot('onlyoffice',doc,{bindingId:'book',isCurrent:()=>true,isDirty:()=>false,authorize:()=>true,deliver:()=>{effects++},dispose:()=>{}});assert.equal((await p.request(q,p.lease)).status,'reconciliation-required');assert.equal(effects,0);const b=c.reserveActivation({...q,handoffId:'fixture-activation-2'});assert.equal(b.status,'reserved');assert.equal(c.reserveActivation({...q,handoffId:'fixture-activation-3'}).reason,'receipt-budget');assert.equal(b.complete('delivered'),'uncertain');assert.deepEqual([...data.values()],['presented','uncertain']);})().catch(e=>{console.error(e);process.exitCode=1});'''
    result=subprocess.run(['node','-e',script,str(helper)],capture_output=True,text=True,timeout=10)
    assert result.returncode==0,result.stdout+result.stderr
