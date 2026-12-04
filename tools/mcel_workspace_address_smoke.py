"""MCEL workspace-address smoke, version 2: hierarchical address ownership. Run from main_computer root.

No production edits, no live service calls. Real generated hosts, actual shell,
Chromium and a disposable browser context. Network/API/DocsAPI fixtures only.
Default checks actual top-level HTTP addresses through intercepted responses.
--isolated is a diagnostic control using srcdoc; it never certifies HTTP.
Default runs both the reference composition smoke and HTTP acceptance.
--model-only exercises the proposed persistence adapter on the actual coordinator
with synthetic declared slots. It is feasibility evidence, not production acceptance.
Exit 0 for passing selected scope; 1 for a failure/blocker.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import traceback
import subprocess
import tempfile
import copy
from urllib.parse import urlencode, urlsplit, parse_qs
import uuid

ROOT = Path.cwd().resolve()
if not (ROOT / 'main_computer/mcel_navigation_contract.py').is_file():
    raise SystemExit('Run this script from the main_computer repository root.')
sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
from playwright.sync_api import sync_playwright
from tools.mcel_phase2b_browser import launch_semantic_browser
from main_computer.mcel_applications_shell_host import render_applications_shell_candidate
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from main_computer.mcel_chat_console_host import render_chat_console_page
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from main_computer.mcel_navigation_contract import task_manager_navigation_routes, validate_destination
from tools.mcel_task_manager_functional_parity_frob import FIXTURE_JS
from test_mcel_onlyoffice_native import STUB
from test_mcel_nested_navigation_enrollment import mock_office

ORIGIN = 'http://mcel-navigation.test'
TM = '/applications/task-manager/all-processes'
OO = '/applications/onlyoffice'
CHAT = '/applications/chat-console'
A, B = 'Probe.xlsx', 'Book.xlsx'
T1, T2, T3 = 'thread-workspace-smoke-a', 'thread-workspace-smoke-b', 'thread-workspace-smoke-c'
FILTER1 = {'query':'python','limit':'17','includeConnections':'false'}
FILTER2 = {'query':'python & worker + β','limit':'23','includeConnections':'false'}
# Proposed portable contract, not a claim that these parameters work today.
# Parameter order is immaterial; defaults may be elided only if their meaning
# remains the same. No internal shell-child marker or operation/authority token.
PRIVATE = {'mcel-shell-child','mcel-shell-preview','mcel-task','editorToken',
           'csrf','token','session','chat_vars','file_root','file_path'}
REPORT = {'schema':'mcel.workspace-address-smoke.v2','cases':[], 'apiAttempts':[]}
TIMEOUT = 7000


def check(name, actual, expected, *, note=None):
    status = 'PASS' if actual == expected else 'FAIL'
    row = {'case':name,'status':status,'expected':expected,'observed':actual}
    if note:row['note']=note
    row['scope']=REPORT.get('scope','production');REPORT['cases'].append(row)
    print('WORKSPACE ADDRESS',name,status,json.dumps({'expected':expected,'observed':actual,**({'note':note} if note else {})},ensure_ascii=True,default=str),flush=True)
    return status == 'PASS'


def guarded(name, fn):
    try: return fn()
    except Exception as exc:
        msg=str(exc)
        status='BLOCKED' if 'ERR_BLOCKED_BY_ADMINISTRATOR' in msg or 'ERR_NAME_NOT_RESOLVED' in msg else 'FAIL'
        REPORT['cases'].append({'case':name,'scope':REPORT.get('scope','production'),'status':status,'error':msg[:2000]})
        print('WORKSPACE ADDRESS',name,status,msg.splitlines()[0][:500],flush=True)
        return None


def expect_event(name, frame, expression, arg, expected=True):
    try:frame.wait_for_function(expression,arg=arg,timeout=TIMEOUT);return check(name,True,expected)
    except Exception as exc:
        return check(name,False,expected,note=str(exc).splitlines()[0][:300])


def address(path, params):return ORIGIN+path+'?'+urlencode(params)


def address_state(url):
    u=urlsplit(url);q=parse_qs(u.query,keep_blank_values=True)
    return {'origin':u.scheme+'://'+u.netloc,'path':u.path,'parameters':{k:v[0] if len(v)==1 else v for k,v in q.items()},'privateKeys':sorted(PRIVATE.intersection(q)),'fragment':u.fragment}


def verify_address(name, url, path, params):
    return check(name,address_state(url),{'origin':ORIGIN,'path':path,'parameters':params,'privateKeys':[],'fragment':''})


def inject(html, content):
    if html.count('</head>') != 1:raise RuntimeError('fixture host head changed')
    return html.replace('</head>',content+'</head>',1)


AUDIT = '''<script>const priorSmokeFetch=window.fetch.bind(window);window.fetch=async(url,opts={})=>{
  const body=typeof opts.body==='string'?(()=>{try{return JSON.parse(opts.body)}catch(_){return null}})():null;
  const rec={path:new URL(String(url),'http://mcel-navigation.test').pathname,method:String(opts.method||'GET').toUpperCase(),body};
  await (window.__smokeRecord||parent.__smokeRecord)(rec);return priorSmokeFetch(url,opts);
};</script>'''
# The native fixture defines in-memory storage for about:blank only. Real HTTP
# must use real browser storage, otherwise thread/bookmark restoration is fake.
STUB_HTTP = '\n'.join(line for line in STUB.splitlines() if not line.startswith("for(const name of ['localStorage'"))
# Actual workbook program API fixture: one shared durable-in-test service, not
# a new copy of the original association in every loaded HTML document.
# No new generic embedding store is injected into the production browser witness.
PROGRAM_BRANCH = "else if(url.endsWith('/program')){let current=programs[a.path]||{revision:'',thread:'',cells:{}};if(a.document){if(a.revision!==current.revision)return {ok:false,status:400,json:async()=>({ok:false,error:'PROGRAM_REVISION_CONFLICT'})};current=programs[a.path]={...a.document,revision:String(Date.now())};}d.document=current;}"
PROGRAM_REPLACEMENT = "else if(url.endsWith('/program')){const result=await (window.__smokeProgram||parent.__smokeProgram)(a);if(!result.ok)return {ok:false,status:400,json:async()=>result};programs[a.path]=result.document;d.document=result.document;}"


def office_html(isolated=False):
    stub=STUB if isolated else STUB_HTTP
    if stub.count(PROGRAM_BRANCH)!=1:raise RuntimeError('OnlyOffice fixture program API changed')
    return inject(mock_office(render_onlyoffice_page()),stub.replace(PROGRAM_BRANCH,PROGRAM_REPLACEMENT)+AUDIT)


def task_html(view, isolated=False):
    return inject(render_semantic_page('task-manager',promoted=True,initial_view=view),'<script>('+FIXTURE_JS+')();window.__taskCase.allowMutations=false;</script>'+AUDIT)


def chat_html(isolated=False):
    # No outbound API effects. All actual requests are intercepted by routing.
    return render_chat_console_page(promoted=True)


class Harness:
    def __init__(self,browser,isolated=False):
        self.isolated=isolated
        self.context=browser.new_context(viewport={'width':1280,'height':900},service_workers='block')
        self.context.set_default_timeout(TIMEOUT)
        self.phase='restore-or-navigation'
        self.programs={A:{'revision':'fixture-a','thread':T1,'cells':{}},B:{'revision':'fixture-b','thread':T2,'cells':{}},'Book2.xlsx':{'revision':'fixture-c','thread':'thread-workspace-smoke-missing','cells':{}}}
        self.revision=0
        self.context.expose_function('__smokeRecord',self.record)
        self.context.expose_function('__smokeProgram',self.program)
        self.context.route('**/*',self.route)
        self.shell=render_applications_shell_candidate(canonical_promoted=True)
        self.pages=[]
    def record(self,r):
        REPORT['apiAttempts'].append({**r,'phase':self.phase})
    def program(self,a):
        current=self.programs.get(a.get('path'),{'revision':'','thread':'','cells':{}})
        if 'document' in a:
            if a.get('revision')!=current['revision']:return {'ok':False,'error':'PROGRAM_REVISION_CONFLICT'}
            # Only the explicit link selection may mutate this disposable API.
            # All other writes are still recorded and refused.
            if self.phase!='explicit-relink' or a.get('path')!=A or a['document'].get('thread')!=T3:return {'ok':False,'error':'SMOKE_UNEXPECTED_PROGRAM_WRITE'}
            self.revision+=1
            current={**copy.deepcopy(a['document']),'revision':'fixture-update-'+str(self.revision)}
            self.programs[a['path']]=current
        return {'ok':True,'document':copy.deepcopy(current)}
    def route(self,route):
        req=route.request;u=urlsplit(req.url);q=parse_qs(u.query)
        if req.is_navigation_request() and (u.scheme+'://'+u.netloc)==ORIGIN and u.path.startswith('/applications'):
            if q.get('mcel-shell-child')==['1']:
                if u.path.startswith('/applications/task-manager'):
                    view=next((v for v,p in task_manager_navigation_routes().items() if p==u.path),None)
                    html=task_html(view)
                elif u.path==OO:html=office_html()
                elif u.path==CHAT:html=chat_html()
                else:route.fulfill(status=404,body='Unknown fixture child');return
            else:html=self.shell
            route.fulfill(status=200,content_type='text/html; charset=utf-8',body=html);return
        # No external page or service can be reached, even if buggy code tries.
        if req.method!='GET':
            try:body=req.post_data_json
            except Exception:body=None
            self.record({'path':u.path,'method':req.method,'body':body})
        route.fulfill(status=503,content_type='application/json',body='{"ok":false,"error":"WORKSPACE_SMOKE_INERT"}')
    def child(self,p,app):
        p.wait_for_function('app=>window.__mcelApplicationsShell?.getActive()===app',arg=app)
        f=p.locator('#mcel-shell-frame').element_handle().content_frame()
        if app=='chat-console':f.wait_for_function('typeof chatConsoleState!=="undefined"&&!!chatConsoleState?.id')
        else:f.wait_for_function('app=>window.__mcelWorkbench?.appId===app',arg=app)
        if app=='onlyoffice':f.wait_for_function('__mcelWorkbench.app.readState("state:server-status")?.startsWith("Document Server reachable")')
        return f
    def page(self,app,params=None,path=None):
        p=self.context.new_page();self.pages.append(p)
        p.on('dialog',lambda d:d.accept()) # disposable fixtures only; no real editor
        if not self.isolated:
            path=path or {'task-manager':TM,'onlyoffice':OO,'chat-console':CHAT}[app]
            p.goto(address(path,params) if params else ORIGIN+path,wait_until='domcontentloaded',timeout=TIMEOUT)
            return p,self.child(p,app)
        # Diagnostic transport: never pretend this is browser URL restoration.
        p.set_content(render_applications_shell_candidate(),wait_until='load')
        p.evaluate('''app=>{window.outerWrites=[];history.pushState=(s,t,u)=>outerWrites.push(String(u));history.replaceState=(s,t,u)=>outerWrites.push(String(u));__mcelApplicationsShell.select(app,true);}''',app)
        if app=='task-manager':html=task_html('all-processes',True)
        elif app=='onlyoffice':html=office_html(True)
        else:
            storage='''<script>for(const name of ['localStorage','sessionStorage']){const values=new Map();Object.defineProperty(window,name,{configurable:true,value:{getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,String(v)),removeItem:k=>values.delete(k),clear:()=>values.clear(),key:i=>[...values.keys()][i]??null,get length(){return values.size;}}});}</script>'''
            html=inject(chat_html(True),storage)
        p.evaluate('html=>document.querySelector("#mcel-shell-frame").srcdoc=html',html)
        f=self.child(p,app);p.evaluate('outerWrites.length=0');return p,f
    def close(self):self.context.close()


def filters(f):
    form=f.locator('form[data-intent="intent:refresh-all"]')
    return {k:form.locator('[name="'+k+'"]').input_value() for k in FILTER1}


def apply_filters(f,params):
    form=f.locator('form[data-intent="intent:refresh-all"]');form.wait_for()
    for k,v in params.items():form.locator('[name="'+k+'"]').fill(v)
    form.locator('button[type=submit]').click()
    wait_filter_request(f,params)


def wait_filter_request(f,params):
    f.wait_for_function('''p=>(()=>{const r=window.__taskRequests?.filter(r=>r.path.endsWith('/overview')).at(-1);return !!r&&r.body.query===p.query&&String(r.body.limit)===p.limit&&r.body.include_connections===(p.includeConnections==='true')&&r.body.include_all===true;})()''',arg=params,timeout=TIMEOUT)


def check_filter_restore(name,h,p,f,params):
    guarded(name+'.read-parameters',lambda:(wait_filter_request(f,params),check(name+'.read-parameters',True,True)))
    check(name+'.controls',filters(f),params)
    verify_address(name+'.top-address',p.url,TM,params)


def task_case(h):
    p,f=h.page('task-manager');f.wait_for_function('__mcelWorkbench.app.readState("state:view")==="all-processes"')
    apply_filters(f,FILTER1);check('task.edit-controls',filters(f),FILTER1)
    if h.isolated:
        check('task.outer-address-commit',len(p.evaluate('outerWrites'))>0,True,note='Diagnostic: real UI and shell; no HTTP history certification.')
        return
    first=p.url;ok1=verify_address('task.ui-to-address',first,TM,FILTER1)
    apply_filters(f,FILTER2);second=p.url;ok2=verify_address('task.encoding-and-second-address',second,TM,FILTER2)
    # Run the decoder independently even when the encoder is defective.
    q,g=h.page('task-manager',FILTER1);check_filter_restore('task.fresh-tab',h,q,g,FILTER1)
    q.reload(wait_until='domcontentloaded');g=h.child(q,'task-manager');check_filter_restore('task.refresh',h,q,g,FILTER1)
    q.close()
    if ok1 and ok2 and first!=second:
        p.go_back(wait_until='domcontentloaded');g=h.child(p,'task-manager');check_filter_restore('task.back',h,p,g,FILTER1)
        p.go_forward(wait_until='domcontentloaded');g=h.child(p,'task-manager');check_filter_restore('task.forward',h,p,g,FILTER2)
    else:check('task.history-two-addresses',False,True,note='No distinct canonical addresses to traverse.')


def active_book(f):return f.evaluate('__mcelWorkbench.app.readState("state:active-workbook")')


def select_book(f,book):
    result=f.evaluate('book=>__mcelWorkbench.app.execute("intent:select-workbook",{key:book})',book)
    if result['disposition']!='selected':raise AssertionError(result)
    f.wait_for_function('b=>__mcelWorkbench.app.readState("state:active-workbook")===b',arg=book)
    f.locator('#onlyoffice-editor-host iframe').wait_for()


def book_restore(name,h,p,f,book,params):
    try:f.wait_for_function('b=>__mcelWorkbench.app.readState("state:active-workbook")===b',arg=book,timeout=TIMEOUT)
    except Exception:pass
    check(name+'.workbook',active_book(f),book)
    config=f.evaluate('()=>calls.filter(([u])=>u.endsWith("/config")).map(([,a])=>a.path)')
    check(name+'.editor-target',config[-1] if config else None,book)
    verify_address(name+'.top-address',p.url,OO,params)


def office_case(h):
    p,f=h.page('onlyoffice');select_book(f,A);check('office.editor-open',active_book(f),A)
    if h.isolated:
        check('office.outer-address-commit',len(p.evaluate('outerWrites'))>0,True);return
    first=p.url;ok1=verify_address('office.ui-to-address',first,OO,{'workbook':A})
    select_book(f,B);second=p.url;ok2=verify_address('office.second-address',second,OO,{'workbook':B})
    q,g=h.page('onlyoffice',{'workbook':A});book_restore('office.fresh-tab',h,q,g,A,{'workbook':A})
    q.reload(wait_until='domcontentloaded');g=h.child(q,'onlyoffice');book_restore('office.refresh',h,q,g,A,{'workbook':A});q.close()
    if ok1 and ok2 and first!=second:
        # Consent is explicit, only for disposable fixture state. A refused
        # destructive traversal is also valid if URL and editor both stay B.
        p.go_back(wait_until='domcontentloaded');g=h.child(p,'onlyoffice')
        # An editor with unknown save state can veto history traversal. It must
        # restore the retained address, not silently leave a mismatched editor.
        try:p.wait_for_function('''([a,b])=>{const f=document.querySelector('#mcel-shell-frame');const id=f?.contentWindow?.__mcelWorkbench?.app.readState('state:active-workbook');const address=new URL(location.href).searchParams.get('workbook');return (id===a&&address===a)||(id===b&&address===b)}''',arg=[A,B],timeout=TIMEOUT)
        except Exception:pass
        if parse_qs(urlsplit(p.url).query).get('workbook')==[B] and active_book(g)==B:
            book_restore('office.back-veto-coherent',h,p,g,B,{'workbook':B})
        else:
            book_restore('office.back',h,p,g,A,{'workbook':A})
            p.go_forward(wait_until='domcontentloaded');g=h.child(p,'onlyoffice');book_restore('office.forward',h,p,g,B,{'workbook':B})
    else:check('office.history-two-addresses',False,True,note='Workbook selections have not produced distinct addresses.')
    q,g=h.page('onlyoffice',{'workbook':'missing-smoke.xlsx'})
    check('office.missing-workbook-no-misattribution',bool(active_book(g) not in (None,'','No workbook open') and active_book(g)!='missing-smoke.xlsx'),False)
    check('office.missing-workbook-not-opened',g.evaluate('()=>calls.filter(([u])=>u.endsWith("/config")).length'),0)
    q.close()


def seed_threads(f):
    f.evaluate('''([a,b])=>{const s=MainComputerChatThreads;s.load();for(const [id,title] of [[a,'Address smoke A'],[b,'Address smoke B'],['thread-workspace-smoke-c','Address smoke C']])if(!s.get(id))s.create({id,title,makeActive:false,variables:{marker:id}});renderChatConsoleThreadSelector();}''',[T1,T2])


def select_thread(f,id):
    f.evaluate('id=>switchChatConsoleThread(id)',id)
    f.wait_for_function('id=>chatConsoleState.id===id',arg=id)


def chat_restore(name,p,f,id):
    check(name+'.thread',f.evaluate('chatConsoleState.id'),id)
    check(name+'.content-marker',f.evaluate('chatConsoleState.variables?.marker||null'),id)
    verify_address(name+'.top-address',p.url,CHAT,{'thread':id})


def chat_case(h):
    p,f=h.page('chat-console');seed_threads(f);select_thread(f,T1);check('chat.thread-selection',f.evaluate('chatConsoleState.id'),T1)
    if h.isolated:
        check('chat.outer-address-commit',len(p.evaluate('outerWrites'))>0,True);return
    first=p.url;ok1=verify_address('chat.ui-to-address',first,CHAT,{'thread':T1})
    copied=f.evaluate('()=>chatConsoleBuildThreadLink(chatConsoleState)');verify_address('chat.copy-link-is-canonical',copied,CHAT,{'thread':T1})
    select_thread(f,T2);second=p.url;ok2=verify_address('chat.second-address',second,CHAT,{'thread':T2})
    # Last active thread is B, so accidental active-thread fallback cannot pass.
    q,g=h.page('chat-console',{'thread':T1});chat_restore('chat.fresh-tab',q,g,T1)
    q.reload(wait_until='domcontentloaded');g=h.child(q,'chat-console');chat_restore('chat.refresh',q,g,T1);q.close()
    if ok1 and ok2 and first!=second:
        p.go_back(wait_until='domcontentloaded');g=h.child(p,'chat-console');chat_restore('chat.back',p,g,T1)
        p.go_forward(wait_until='domcontentloaded');g=h.child(p,'chat-console');chat_restore('chat.forward',p,g,T2)
    else:check('chat.history-two-addresses',False,True,note='Thread changes have not produced distinct canonical addresses.')
    # Invalid identity must never silently show a different thread at that URL.
    q=h.context.new_page()
    q.goto(address(CHAT,{'thread':'thread-smoke-nonexistent'}),wait_until='domcontentloaded',timeout=TIMEOUT)
    q.frame_locator('#mcel-shell-frame').locator('body').wait_for()
    g=q.locator('#mcel-shell-frame').element_handle().content_frame()
    g.wait_for_load_state('domcontentloaded')
    # An explicit refusal may leave no active thread. A legitimate fallback
    # must commit its own identity, rather than lie about the address.
    actual=g.evaluate('typeof chatConsoleState!=="undefined"?chatConsoleState?.id||null:null')
    check('chat.missing-thread-no-misattribution',bool(actual and actual!='thread-smoke-nonexistent' and parse_qs(urlsplit(q.url).query).get('thread')==['thread-smoke-nonexistent']),False)
    q.close()


def embedded_thread(f):
    return f.evaluate('typeof chatConsoleState!=="undefined"?chatConsoleState?.id||null:null')


def open_advanced(f):
    # Visibility policy is deliberately not prescribed: auto-restore and an
    # explicit reveal of a remembered child are both valid. No child identity
    # is supplied by the harness after navigation.
    button=f.get_by_role('button',name='Advanced',exact=True)
    if button.get_attribute('aria-expanded')!='true':button.click()


def verify_child(name,f,book,thread,*,portable=True):
    expect_event(name+'.child-live',f,'()=>__mcelWorkbench.navigationReport().child?.live===true',None)
    expect_event(name+'.child-thread-ready',f,'t=>typeof chatConsoleState!=="undefined"&&chatConsoleState?.id===t',thread)
    expect_event(name+'.child-settled',f,'()=>document.querySelector(".mcel-oo-programs")?.dataset.ooBusy==="false"',None)
    check(name+'.parent-binding',f.evaluate('MainComputerChatConsole.getActiveEmbeddedContext()?.target_path||null'),book)
    check(name+'.thread',embedded_thread(f),thread)
    check(name+'.content',f.evaluate('typeof chatConsoleState!=="undefined"?chatConsoleState?.variables?.marker||null:null'),thread)
    if not portable:return
    copied=f.evaluate('()=>typeof chatConsoleState!=="undefined"&&chatConsoleState?.id?chatConsoleBuildThreadLink(chatConsoleState):null')
    if copied:verify_address(name+'.child-independent-address',copied,CHAT,{'thread':thread})
    else:check(name+'.child-independent-address',copied,address(CHAT,{'thread':thread}))


def nested_restore(name,h,p,f,book,thread):
    book_restore(name,h,p,f,book,{'workbook':book})
    if active_book(f)!=book:
        # Do not manually select the requested workbook to conceal a failed
        # parent restoration. Record each downstream requirement as failed.
        check(name+'.restored-association',False,True,note='Parent resource failed to restore; no child injected.')
        return
    open_advanced(f)
    verify_child(name,f,book,thread)
    verify_address(name+'.parent-only-address',p.url,OO,{'workbook':book})


def nested_case(h):
    seed,chat=h.page('chat-console');seed_threads(chat);seed.close()
    p,f=h.page('onlyoffice');select_book(f,A)
    if h.isolated:seed_threads(f)
    open_advanced(f)
    expect_event('nested.initial-child',f,'()=>__mcelWorkbench.navigationReport().child?.live===true',None)
    f.wait_for_function('document.querySelector(".mcel-oo-programs").dataset.ooBusy==="false"')
    check('nested.active-workbook',active_book(f),A)
    check('nested.bound-workbook',f.evaluate('MainComputerChatConsole.getActiveEmbeddedContext()?.target_path'),A)
    check('nested.linked-thread',embedded_thread(f),T1)
    if h.isolated:check('nested.outer-address-commit',len(p.evaluate('outerWrites'))>0,True)
    parent_url=p.url;history_length=p.evaluate('history.length')
    if not h.isolated:verify_address('nested.parent-only-address',parent_url,OO,{'workbook':A})
    verify_child('nested.initial',f,A,T1,portable=not h.isolated)
    # Explicitly choose an existing, different conversation, not a new one.
    # Use the actual embedded controller's selection operation (the same one
    # invoked by its thread row); only this phase permits a program write.
    before=copy.deepcopy(h.programs);start=len(REPORT['apiAttempts']);h.phase='explicit-relink'
    try:
        f.evaluate('id=>{const controller=chatConsoleEmbeddedThreadControllers.get(document.getElementById("onlyoffice-advanced-chat-panel"));if(!controller?.select)throw Error("embedded controller unavailable");return controller.select(id)?.id||null;}',T3)
        f.wait_for_function('t=>chatConsoleState?.id===t',arg=T3)
        f.wait_for_function('t=>programs["Probe.xlsx"]?.thread===t&&document.querySelector(".mcel-oo-programs").dataset.ooBusy==="false"',arg=T3)
    except Exception as exc:check('nested.explicit-relink-settled',False,True,note=str(exc).splitlines()[0])
    finally:h.phase='restore-or-navigation'
    writes=[r for r in REPORT['apiAttempts'][start:] if r['path'].endswith('/program') and (r.get('body') or {}).get('document') is not None]
    check('nested.one-explicit-link-write',len(writes),1)
    check('nested.link-persisted-in-owner',h.programs[A]['thread'],T3)
    check('nested.other-workbook-unchanged',h.programs[B],before[B])
    check('nested.child-navigation-does-not-change-parent-url',p.url,parent_url)
    verify_child('nested.relinked',f,A,T3,portable=not h.isolated)
    if not h.isolated:check('nested.child-navigation-no-top-history-entry',p.evaluate('history.length'),history_length)
    # Hide/reveal the panel. Neither its visibility nor its thread belongs in
    # the browser address. A host may preserve its mount or recreate it.
    f.get_by_role('button',name='Advanced',exact=True).click()
    check('nested.hidden-panel',f.get_by_role('button',name='Advanced',exact=True).get_attribute('aria-expanded'),'false')
    check('nested.hide-conserves-parent',p.url,parent_url)
    open_advanced(f);verify_child('nested.reveal',f,A,T3,portable=not h.isolated)
    # Different workbook, same embedded application and declared slot, distinct
    # persistent association. A stale child must not be able to overwrite it.
    f.evaluate('window.__oldWorkspaceLease=witnessChildren.at(-1)')
    try:
        select_book(f,B);check('nested.switch-after-relink',True,True)
    except Exception as exc:
        check('nested.switch-after-relink',False,True,note=str(exc)[:500])
        check('nested.refused-switch-retains-owner',active_book(f),A)
        # Independent corner case: do not clear the stuck marker or force a
        # transition in the same mount. Open a separate fixture document so
        # ordinary rebind can still be tested despite this failure.
        p.close();p,f=h.page('onlyoffice');select_book(f,A)
        if h.isolated:seed_threads(f)
        open_advanced(f);verify_child('nested.reopen-after-refusal',f,A,T3,portable=not h.isolated)
        f.evaluate('window.__oldWorkspaceLease=witnessChildren.at(-1)')
        select_book(f,B)
    open_advanced(f);verify_child('nested.other-workbook',f,B,T2,portable=not h.isolated)
    if not h.isolated:verify_address('nested.other-parent-address',p.url,OO,{'workbook':B})
    check('nested.old-lease-invalidated',f.evaluate('!__oldWorkspaceLease.isLive()&&!__oldWorkspaceLease.release()'),True)
    select_book(f,A);open_advanced(f);verify_child('nested.return-to-owner',f,A,T3,portable=not h.isolated)
    if not h.isolated:verify_address('nested.return-parent-address',p.url,OO,{'workbook':A})
    if h.isolated:
        check('nested.persisted-sibling-associations',{k:h.programs[k]['thread'] for k in (A,B)},{A:T3,B:T2});return
    copied=f.evaluate('()=>chatConsoleBuildThreadLink(chatConsoleState)')
    if address_state(copied)==address_state(address(CHAT,{'thread':T3})):
        independent=h.context.new_page();independent.goto(copied,wait_until='domcontentloaded',timeout=TIMEOUT);child=h.child(independent,'chat-console');chat_restore('nested.detached-child',independent,child,T3);independent.close()
    else:check('nested.detached-child-address-valid',False,True,note='Embedded child copy link does not identify Chat Console; no incorrect link followed.')
    # Close source before restoration so no live parent can supply the link.
    f.get_by_role('button',name='Advanced',exact=True).click();p.close()
    # New top-level document and reload. No seed of the NEW linked thread from
    # the URL, no test-injected embed identity. Only the parent address is used.
    q,g=h.page('onlyoffice',{'workbook':A});nested_restore('nested.fresh-tab',h,q,g,A,T3)
    q.reload(wait_until='domcontentloaded');g=h.child(q,'onlyoffice');nested_restore('nested.refresh',h,q,g,A,T3);q.close()
    q,g=h.page('onlyoffice',{'workbook':B});nested_restore('nested.other-fresh-tab',h,q,g,B,T2);q.close()
    # Missing linked resource: do not silently bind to globally active T3/T2.
    r,j=h.page('onlyoffice');select_book(j,'Book2.xlsx');open_advanced(j)
    try:j.wait_for_function('()=>!!programs["Book2.xlsx"]&&document.querySelector(".mcel-oo-programs").dataset.ooBusy==="false"')
    except Exception as exc:check('nested.missing-link-read',False,True,note=str(exc).splitlines()[0])
    check('nested.missing-link-no-fallback',j.evaluate('!__mcelWorkbench.navigationReport().child?.live'),True)
    check('nested.missing-link-preserved',h.programs['Book2.xlsx']['thread'],'thread-workspace-smoke-missing')
    r.close()
    check('nested.persisted-sibling-associations',{k:h.programs[k]['thread'] for k in (A,B)},{A:T3,B:T2})


def forbidden_effects():
    bad=[]
    for r in REPORT['apiAttempts']:
        path=r.get('path','');body=r.get('body') or {}
        if r.get('method')=='GET':continue
        allowed=path.endswith(('/overview','/schedules','/files','/status','/config')) or (path.endswith('/program') and isinstance(body,dict) and 'document' not in body)
        if (path.endswith('/program') and r.get('phase')=='explicit-relink' and isinstance(body,dict) and body.get('path')==A and (body.get('document') or {}).get('thread')==T3):continue
        if not allowed:bad.append({'path':path,'method':r.get('method'),'phase':r.get('phase')})
    if not REPORT['apiAttempts']:
        REPORT['cases'].append({'case':'restoration-no-consequential-requests','status':'BLOCKED','error':'No API witness was reached.'})
        print('WORKSPACE ADDRESS restoration-no-consequential-requests BLOCKED no API witness',flush=True)
    else:check('restoration-no-consequential-requests',bad,[])



REFERENCE_MODEL = r'''
// Reference extension only: actual MCEL lease coordinator + owner/slot address
// persistence. Synthetic extra slots are intentional; no production enrollment
// or network operation is added. The file store has one writer in this lab.
const fs=require('node:fs'),assert=require('node:assert/strict');
const [asset,file,phase]=process.argv.slice(2);require(asset);
const {create,schema}=globalThis.McelResourceNavigation;
const routes={'file-explorer':'/applications/file-explorer',onlyoffice:'/applications/onlyoffice','chat-console':'/applications/chat-console','code-editor':'/applications/code-editor'};
const slots={onlyoffice:{'workbook-chat':['chat-console'],'review-chat':['chat-console']},'chat-console':{'code-preview':['code-editor']}};
const catalog={schema,routes,fileHandlers:{spreadsheet:'onlyoffice',code:'code-editor'},slots};
const A='/applications/onlyoffice?workbook=Probe.xlsx',B='/applications/onlyoffice?workbook=Book.xlsx';
const C1='/applications/chat-console?thread=one',C2='/applications/chat-console?thread=two',C3='/applications/chat-console?thread=three',C4='/applications/chat-console?thread=four';
const G='/applications/code-editor?file=sheet.js',M='/applications/chat-console?thread=missing';
const inventory=new Set([A,B,C1,C2,C3,C4,G]);
let state=fs.existsSync(file)?JSON.parse(fs.readFileSync(file,'utf8')):{};
let effects=0,serial=0;const sessions=new Map();
const emit=(name,fn)=>{try{fn();console.log(JSON.stringify({name,pass:true}));}catch(e){console.log(JSON.stringify({name,pass:false,error:String(e.stack||e)}));process.exitCode=1;}};
function appOf(address){const u=new URL(address,'https://model.invalid');if(u.origin!=='https://model.invalid'||u.hash||u.username||u.password||!address.startsWith('/applications/'))throw Error('noncanonical-address');const app=Object.keys(routes).find(k=>routes[k]===u.pathname);if(!app)throw Error('app-not-declared');const key={onlyoffice:'workbook','chat-console':'thread','code-editor':'file'}[app];if(!key||[...u.searchParams.keys()].length!==1||!u.searchParams.get(key))throw Error('address-parameters-invalid');return app;}
function storageKey(authority,address){return JSON.stringify([authority,address]);}
function read(owner){return structuredClone(state[storageKey(owner.authority,owner.address)]||{});}
function write(owner,slot,address){const key=storageKey(owner.authority,owner.address);state[key]={...(state[key]||{}),[slot]:address};const tmp=file+'.tmp';fs.writeFileSync(tmp,JSON.stringify(state));fs.renameSync(tmp,file);}
function adapter(){return {bindingId:'fixture-binding-'+(++serial),isCurrent:()=>true,isDirty:()=>false,authorize:()=>false,deliver:()=>{effects++;throw Error('unexpected effect');},dispose:()=>{}};}
function root(address,authority='local-owner'){
  const doc={},app=appOf(address);if(authority!=='local-owner'||!inventory.has(address))throw Error('resource-not-authorized');
  const coordinator=create(catalog,{currentRoot:(d,a)=>d===doc&&a===app,storage:()=>({length:0,getItem:()=>null,setItem:()=>{effects++;}})});
  const port=coordinator.attachRoot(app,doc,adapter());const owner={address,authority,app,port,coordinator};sessions.set(port,owner);return owner;
}
function admit(owner,slot,address){if(!owner.port.isLive()||sessions.get(owner.port)!==owner)throw Error('stale-owner');const app=appOf(address);if(!inventory.has(address))throw Error('resource-not-authorized');const port=owner.port.admit(slot,app,adapter());const child={address,authority:owner.authority,app,port,owner,slot};sessions.set(port,child);return child;}
function publish(child,address){if(sessions.get(child.port)!==child||!child.port.isLive()||!child.owner.port.isLive())throw Error('stale-child');if(appOf(address)!==child.app||!inventory.has(address))throw Error('resource-not-authorized');write(child.owner,child.slot,address);child.address=address;}
function restore(owner,slot){if(!owner.port.isLive()||sessions.get(owner.port)!==owner)throw Error('stale-owner');const saved=read(owner)[slot];return saved?admit(owner,slot,saved):null;}
if(phase==='write'){
  const a=root(A),left=admit(a,'workbook-chat',C1),right=admit(a,'review-chat',C2);
  emit('two-live-same-app-slots',()=>{assert(left.port.isLive()&&right.port.isLive());assert.notEqual(left.port.lease.instanceId,right.port.lease.instanceId);publish(left,C1);publish(right,C2);assert.deepEqual(read(a),{'workbook-chat':C1,'review-chat':C2});});
  emit('child-address-change-conserves-parent-and-sibling',()=>{publish(left,C3);assert.equal(a.address,A);assert.equal(right.address,C2);assert.deepEqual(read(a),{'workbook-chat':C3,'review-chat':C2});});
  let revealed;
  emit('hidden-child-address-survives-release',()=>{assert(left.port.release());assert(!left.port.isLive());assert.equal(read(a)['workbook-chat'],C3);assert.throws(()=>publish(left,C4),/stale-child/);revealed=restore(a,'workbook-chat');assert.equal(revealed.address,C3);assert.notEqual(revealed.port.lease.instanceId,left.port.lease.instanceId);});
  emit('nested-owner-is-independent',()=>{const g=admit(revealed,'code-preview',G);publish(g,G);assert.deepEqual(read(revealed),{'code-preview':G});assert.equal(a.address,A);assert(!Object.values(read(a)).includes(G));});
  emit('different-parent-conserves-separate-associations',()=>{const b=root(B),bc=admit(b,'workbook-chat',C4);publish(bc,C4);assert.equal(read(a)['workbook-chat'],C3);assert.equal(read(b)['workbook-chat'],C4);assert(a.port.release());assert(!revealed.port.isLive());assert.throws(()=>publish(revealed,C1),/stale-child/);assert(bc.port.isLive());});
  emit('no-runtime-authority-in-storage',()=>{assert(!/fixture-binding-|instance-|handoff|grant|token/i.test(fs.readFileSync(file,'utf8')));assert.equal(effects,0);});
}else if(phase==='restore'){
  const before=fs.readFileSync(file,'utf8'),a=root(A);
  let left,right;
  emit('fresh-process-restores-both-slots-from-parent-only',()=>{left=restore(a,'workbook-chat');right=restore(a,'review-chat');assert.equal(left.address,C3);assert.equal(right.address,C2);assert(left.port.isLive()&&right.port.isLive());assert.equal(a.address,A);});
  emit('recursive-child-restore-without-root-url-expansion',()=>{const g=restore(left,'code-preview');assert.equal(g.address,G);assert(g.port.isLive());assert.equal(a.address,A);});
  emit('extract-child-standalone-address',()=>{const detached=root(left.address);assert.equal(detached.address,C3);assert.equal(detached.app,'chat-console');assert.equal(restore(detached,'code-preview').address,G);});
  emit('second-parent-restore-does-not-pick-global-active-child',()=>{const b=root(B);assert.equal(restore(b,'workbook-chat').address,C4);assert.equal(restore(b,'review-chat'),null);});
  emit('wrong-authority-and-missing-resource-refused',()=>{assert.throws(()=>root(A,'foreign-owner'),/not-authorized/);assert.throws(()=>admit(a,'review-chat',M),/not-authorized/);assert.throws(()=>admit(a,'unregistered-slot',C1),/slot-incompatible/);});
  emit('restore-is-read-only-no-replayed-effects',()=>{assert.equal(effects,0);assert.equal(fs.readFileSync(file,'utf8'),before);});
}else throw Error('unknown phase');
'''


def reference_smoke():
    REPORT['scope']='reference-model'
    with tempfile.TemporaryDirectory(prefix='mcel-address-reference-') as d:
        work=Path(d);script=work/'reference.cjs';script.write_text(REFERENCE_MODEL,encoding='utf-8')
        asset=ROOT/'main_computer/web/applications/scripts/mcel-resource-navigation.js'
        store=work/'workspace-addresses.json'
        for phase in ('write','restore'):
            try:r=subprocess.run(['node',str(script),str(asset),str(store),phase],capture_output=True,text=True,encoding='utf-8',timeout=25)
            except (OSError,subprocess.TimeoutExpired) as exc:
                REPORT['cases'].append({'case':'model.'+phase,'scope':'reference-model','status':'BLOCKED','error':str(exc)});return
            n=0
            for line in r.stdout.splitlines():
                try:row=json.loads(line)
                except ValueError:continue
                if 'name' not in row:continue
                n+=1;check('model.'+row['name'],row['pass'],True,note=row.get('error'))
            check('model.'+phase+'-complete',{'returncode':r.returncode,'cases':n},{'returncode':0,'cases':6},note=r.stderr[:1000] or None)
    REPORT['scope']='production'

def main():
    parser=argparse.ArgumentParser(description=__doc__);modes=parser.add_mutually_exclusive_group();modes.add_argument('--isolated',action='store_true');modes.add_argument('--model-only',action='store_true');args=parser.parse_args()
    REPORT['mode']='REFERENCE_MODEL_ONLY' if args.model_only else ('ISOLATED_DIAGNOSTIC' if args.isolated else 'HTTP_ADDRESS_ACCEPTANCE')
    REPORT['contract']={'task':FILTER1,'workbook':{'workbook':A},'chat':{'thread':T1},'nested':{'parent':{'workbook':A},'embeddedOwnerSlot':'workbook-chat','initialChild':{'path':CHAT,'thread':T1},'updatedChild':{'path':CHAT,'thread':T3},'otherWorkbookChild':{'path':CHAT,'thread':T2}}}
    try:
        reference_smoke()
        REPORT['scope']='production'
        if args.model_only:return finish_report(args)
        base={'schema':'mcel.navigation-destination.v1','id':'workspace.smoke','href':TM+'?query=python','openModes':['same-tab','new-tab','new-window'],'access':'authenticated'}
        try:validate_destination(base);admitted=True
        except ValueError as exc:admitted=False;REPORT['contractRejection']=str(exc)
        check('shared-contract-admits-workspace-query',admitted,True)
        with sync_playwright() as pw:
            browser,label=launch_semantic_browser(pw);REPORT['browser']=label
            try:
                for name,fn in [('task-manager',task_case),('onlyoffice',office_case),('chat-console',chat_case),('nested-workbook-chat',nested_case)]:
                    print('WORKSPACE ADDRESS',name,'BEGIN',flush=True)
                    h=Harness(browser,args.isolated)
                    try:guarded(name+'.scenario',lambda:fn(h))
                    finally:h.close()
            finally:browser.close()
        forbidden_effects()
    except Exception as exc:
        REPORT['cases'].append({'case':'harness','status':'BLOCKED','error':str(exc)[:2000],'traceback':traceback.format_exc()})
    return finish_report(args)


def finish_report(args):
    counts={s:sum(c['status']==s for c in REPORT['cases']) for s in ('PASS','FAIL','BLOCKED')}
    REPORT['counts']=counts
    REPORT['byScope']={scope:{s:sum(c.get('scope','production')==scope and c['status']==s for c in REPORT['cases']) for s in ('PASS','FAIL','BLOCKED')} for scope in ('reference-model','production')}
    passed=counts['PASS']>0 and not counts['FAIL'] and not counts['BLOCKED']
    REPORT['status']=('PASS_REFERENCE_MODEL_ONLY' if passed else 'FAIL_OR_BLOCKED') if args.model_only else ('DIAGNOSTIC_ONLY' if args.isolated else ('PASS' if passed else 'FAIL_OR_BLOCKED'))
    REPORT['limits']=['Synthetic extra slots in reference model only; no new production store installed.','Actual app HTTP witness uses disposable API/editor fixtures; same browser profile for Chat Console storage.','Reference store single-writer test file; no production durability, concurrent-writer or authorization certification.']
    dest=ROOT/'runtime/reports/mcel_workspace_address_smoke'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])/'report.json';dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(REPORT,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('WORKSPACE ADDRESS',REPORT['status'],json.dumps(counts),'report='+str(dest),flush=True)
    return 0 if REPORT['status'] in ('PASS','PASS_REFERENCE_MODEL_ONLY') else 1

if __name__=='__main__':sys.exit(main())
