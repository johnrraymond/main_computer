"""Final hosted Web Studio gate. Real authenticated shell, no response substitutions.

Opt-in disposable website writes and one reviewed (never executed) Git restore.
No publication, controller, repository, or incumbent website mutations permitted.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs, urlsplit
import uuid

import pytest

from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser
from main_computer.web_studio_project_routes import BASE

ROOT = Path(__file__).resolve().parents[1]
REVIEW_SITE = 'hub-site'
HEX = re.compile(r'[0-9a-f]{40}(?:[0-9a-f]{24})?\Z')


def write_allowed(url, method, body, site, candidate=None, *, created=False, saved_body=None):
    """Deny by default; even a mistaken click cannot deploy or execute Git."""
    u = urlsplit(url)
    if (u.scheme, u.netloc) != ('https', urlsplit(ORIGIN).netloc) or u.fragment:
        return False
    if method in ('GET', 'HEAD'):
        return True
    if method != 'POST' or not isinstance(body, dict):
        return False
    if u.path == BASE + '/create' and not u.query and not created:
        return body == {'site_id': site, 'name': 'WS09F disposable ' + site}
    if u.path == BASE + '/save' and not u.query and created:
        return (set(body) == {'site_id', 'revision', 'files'} and
                body['site_id'] == site and
                saved_body is not None and body['files'] == {'css': saved_body} and
                bool(re.fullmatch('[0-9a-f]{64}', str(body['revision']))))
    if u.path == BASE + '/archive' and not u.query and created:
        return (set(body) == {'site_id', 'revision', 'confirm'} and
                body['site_id'] == site and body['confirm'] is True and
                bool(re.fullmatch('[0-9a-f]{64}', str(body['revision']))))
    if u.path == BASE + '/publishing' and not u.query and created:
        return (set(body) == {'site_id', 'revision', 'operation', 'lane'} and
                body['site_id'] == site and body['operation'] == 'plan' and body['lane'] == 'local' and
                bool(re.fullmatch('[0-9a-f]{64}', str(body['revision']))))
    if u.path == '/api/revision/intents' and candidate:
        path, oid, pid = candidate
        return (parse_qs(u.query) == {'site': [REVIEW_SITE]} and
                set(body) <= {'kind','project_id','expected_version','revision','path','historical_path'} and
                body.get('kind') == 'restore_historical_file' and body.get('project_id') == pid and
                body.get('revision') == oid and body.get('path') == path and
                body.get('historical_path', path) == path and type(body.get('expected_version')) is int)
    return False


def suppressed_desktop_observation(url, method, body, *, top_level):
    """Identify the desktop's exact Email status observation; never authorize it."""
    u = urlsplit(url)
    return (top_level and method == 'POST' and
            (u.scheme, u.netloc, u.path, u.query, u.fragment) ==
            ('https', urlsplit(ORIGIN).netloc, '/api/applications/email', '', '') and
            body == {'action':'read-start','request':{'action':'status'}})


def git(root, *args, allow_failure=False):
    result = subprocess.run(['git', '-C', str(root), '--literal-pathspecs', *args],
                            env={**os.environ, 'GIT_OPTIONAL_LOCKS':'0'}, capture_output=True, timeout=25)
    if result.returncode:
        if allow_failure:
            return None
        raise AssertionError('Read-only Git preflight failed: ' + args[0])
    return result.stdout


def historical_candidate(root, prefix):
    """Bounded local observation only; find a clean tracked file with different historical bytes."""
    paths = git(root, 'ls-files', '-z', '--', prefix).split(b'\0')
    for raw in sorted(set(paths), key=lambda p:(not p.endswith(b'/index.html'),p))[:80]:
        if not raw:
            continue
        path = raw.decode('utf-8')
        if not path.startswith(prefix + '/') or not path.endswith(('.html','.css','.js','.json')):
            continue
        dest = root / path
        if not dest.is_file() or dest.is_symlink() or dest.stat().st_size > 1024*1024:
            continue
        if git(root,'diff','--no-ext-diff','--no-textconv','HEAD','--',path):
            continue
        current = dest.read_bytes()
        if git(root,'show','HEAD:'+path,allow_failure=True) != current:
            continue
        for oid in git(root,'log','--no-show-signature','--format=%H','-n','20','--',path).decode().splitlines():
            if not HEX.fullmatch(oid):
                continue
            historical = git(root,'show',oid+':'+path,allow_failure=True)
            if historical is not None and historical != current and len(historical)<=1024*1024:
                return path,oid,hashlib.sha256(current).hexdigest()
    raise AssertionError('No bounded clean changed historical website file found; do not manufacture history or relax restore protection')


def form(frame, intent):
    return frame.locator('form[data-intent="intent:'+intent+'"]')


def tab(frame, name):
    # The primary region can be directly visible rather than a generated tab.
    controls={'Website authoring':'open-file','Project management':'create-site',
              'Revision Control':'open-revisions','Revision history':'load-history',
              'Historical content and restoration':'restore-file','Deployment and publishing':'plan-publishing'}
    if name in controls and form(frame,controls[name]).is_visible():return
    frame.get_by_role('tab',name=name,exact=True).click()


def action(frame, intent, *, submit=False, expected='completed'):
    from playwright.sync_api import expect
    frame.evaluate('''id=>{const r=document.getElementById('mcel-workbench');window.__ws09fSettled=[];
      if(window.__ws09fListener)r.removeEventListener('mcel:parity-operation',window.__ws09fListener);
      window.__ws09fListener=e=>{if(e.detail?.intentId===id&&e.detail?.phase==='settled')window.__ws09fSettled.push(e.detail.disposition)};
      r.addEventListener('mcel:parity-operation',window.__ws09fListener)}''','intent:'+intent)
    button = form(frame,intent).locator('button[type=submit]') if submit else frame.locator('button[data-intent="intent:'+intent+'"]:visible')
    expect(button).to_be_enabled(timeout=30000)
    button.click()
    frame.wait_for_function('window.__ws09fSettled.length>0',timeout=60000)
    disposition=frame.evaluate('window.__ws09fSettled.at(-1)')
    assert disposition == expected, f'{intent}: {disposition}; receipt={latest_receipt(frame,intent)}'


def latest_receipt(frame, intent):
    return frame.evaluate('id=>__mcelWorkbench.app.receipts().filter(r=>r.intentId===id).at(-1)||null', 'intent:'+intent)


def inspect_publishing(frame, site):
    """Observe tab-triggered inspection; never overlap it with a manual click."""
    frame.evaluate("""()=>{const root=document.getElementById('mcel-workbench');
      window.__ws09fPublishing=[];
      if(window.__ws09fPublishingListener)root.removeEventListener('mcel:parity-operation',window.__ws09fPublishingListener);
      window.__ws09fPublishingListener=e=>{if(e.detail?.intentId==='intent:inspect-publishing')window.__ws09fPublishing.push({phase:e.detail.phase,disposition:e.detail.disposition})};
      root.addEventListener('mcel:parity-operation',window.__ws09fPublishingListener)}""")
    try:
        tab(frame,'Deployment and publishing')
        # The tab's click listener queues its inspect in a microtask, which runs
        # before this subsequent browser evaluation. If no auto-inspect ran
        # (already visible or already hydrated), use the explicit control.
        if frame.evaluate('window.__ws09fPublishing.length>0'):
            frame.wait_for_function('window.__ws09fPublishing.some(e=>e.phase==="settled")',timeout=60000)
            events=frame.evaluate('window.__ws09fPublishing')
            assert sum(e['phase']=='dispatch' for e in events)==1, events
            assert events[-1]['disposition']=='completed', f'Automatic publishing inspection: {latest_receipt(frame,"inspect-publishing")}'
        else:
            action(frame,'inspect-publishing')
        value=json.loads(state(frame,'publish-report'))
        assert value['site_id']==site and value['revision']==state(frame,'source')['revision']
        return value
    finally:
        frame.evaluate("""()=>document.getElementById('mcel-workbench').removeEventListener('mcel:parity-operation',window.__ws09fPublishingListener)""")


def state(frame, name):
    return frame.evaluate('n=>__mcelWorkbench.app.readState("state:"+n)',name)


def ready(page, app, site=None):
    page.wait_for_function('''app=>window.__mcelApplicationsShell?.getActive()===app&&
      document.querySelector('#mcel-shell-frame')?.contentWindow?.__mcelWorkbench?.appId===app''',arg=app,timeout=60000)
    frame=page.locator('#mcel-shell-frame').element_handle().content_frame()
    frame.wait_for_function('!document.querySelector("#mcel-workbench").inert',timeout=60000)
    if site is not None:
        frame.wait_for_function('s=>__mcelWorkbench.app.readState("state:source")?.site===s&&!!__mcelWorkbench.app.readState("state:source")?.revision&&!document.querySelector("#mcel-workbench").inert',arg=site,timeout=60000)
    return frame


def get_json(frame,path):
    value=frame.evaluate('''async path=>{const r=await fetch(path,{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(20000)});return {http:r.status,value:await r.json()}}''',path)
    assert value['http']==200, 'Read failed: '+path.split('?')[0]+' HTTP '+str(value['http'])
    return value['value']


def note_disposal(frame, label):
    # Observe the real runtime disposal callback; do not invoke unmount ourselves.
    frame.evaluate('''label=>{const p=parent,root=document.getElementById('mcel-workbench'),runtime=McelSemanticOperationalRuntime,ctl=McelUnifiedPresentationController;
      p.__ws09fDisposed??=[];p.__ws09fChecks??={};
      p.__ws09fChecks[label]=()=>!runtime.inspectMount(root)&&!ctl.inspect(root)&&!ctl.operationalReport(root)&&!root.hasAttribute('data-mcel-semantic-chrome');
      __mcelWorkbench.app.onDispose(()=>p.__ws09fDisposed.push(label))}''',label)


def disposed(page,label):
    assert page.evaluate('''label=>{const check=window.__ws09fChecks?.[label];if(!check)return false;
      const ok=window.__ws09fDisposed.includes(label)&&check();delete window.__ws09fChecks[label];return ok}''',label), 'Mount or presentation disposal unverified: '+label


def select_app(page, app):
    assert page.evaluate('app=>__mcelApplicationsShell.select(app,true)',app), 'Shell selection refused: '+app


def test_ws09f_write_firewall():
    site='ws09f-12345678'; rev='a'*64; p='runtime/websites/hub-site/index.html'; oid='c'*40; pid='d'*32
    candidate=(p,oid,pid)
    assert write_allowed(ORIGIN+BASE+'/create','POST',{'site_id':site,'name':'WS09F disposable '+site},site)
    save={'site_id':site,'revision':rev,'files':{'css':'/* exact */'}}
    assert write_allowed(ORIGIN+BASE+'/save','POST',save,site,created=True,saved_body=save['files']['css'])
    for bad in [{**save,'site_id':REVIEW_SITE},{**save,'files':{'html':'other'}},{**save,'files':{'css':'other'}},{**save,'files':{'css':'/* exact */','html':'other'}}]:
        assert not write_allowed(ORIGIN+BASE+'/save','POST',bad,site,created=True,saved_body=save['files']['css'])
    plan={'site_id':site,'revision':rev,'operation':'plan','lane':'local'}
    assert write_allowed(ORIGIN+BASE+'/publishing','POST',plan,site,created=True)
    assert not write_allowed(ORIGIN+BASE+'/publishing','POST',{**plan,'operation':'publish'},site,created=True)
    restore={'kind':'restore_historical_file','project_id':pid,'expected_version':1,'revision':oid,'path':p}
    url=ORIGIN+'/api/revision/intents?site=hub-site'
    assert write_allowed(url,'POST',restore,site,candidate)
    for bad in [{**restore,'path':'main_computer/x.py'},{**restore,'historical_path':'runtime/websites/other/x'},{**restore,'revision':'b'*40}]:
        assert not write_allowed(url,'POST',bad,site,candidate)
    assert not write_allowed(url+'&site=other','POST',restore,site,candidate)
    assert not write_allowed(ORIGIN+'/api/revision/plans/'+'a'*32+'/execute?site=hub-site','POST',restore,site,candidate)
    assert not write_allowed('https://example.org'+BASE+'/create','POST',{},site)
    email=ORIGIN+'/api/applications/email'; status={'action':'read-start','request':{'action':'status'}}
    assert suppressed_desktop_observation(email,'POST',status,top_level=True)
    assert not write_allowed(email,'POST',status,site)
    assert not suppressed_desktop_observation(email,'POST',status,top_level=False)
    assert not suppressed_desktop_observation(email+'?extra=1','POST',status,top_level=True)
    for bad in ({'action':'send'}, {'action':'read-poll','job':'unexpected'},
                {'action':'read-start','request':{'action':'status','extra':True}},
                {'action':'read-start','request':{'action':'delete'}}):
        assert not suppressed_desktop_observation(email,'POST',bad,top_level=True)
        assert not write_allowed(email,'POST',bad,site)


def test_ws09f_historical_candidate(tmp_path):
    def run(*a):
        subprocess.run(['git','-C',str(tmp_path),*a],check=True,capture_output=True,timeout=20)
    run('init','--template=');run('config','user.name','Fixture');run('config','user.email','fixture@example.invalid')
    prefix='runtime/websites/hub-site';path=tmp_path/prefix/'index.html';path.parent.mkdir(parents=True)
    path.write_bytes(b'old\n');run('add','.');run('commit','-m','old');old=git(tmp_path,'rev-parse','HEAD').decode().strip()
    path.write_bytes(b'new\n');run('add','.');run('commit','-m','new')
    assert historical_candidate(tmp_path,prefix)==(prefix+'/index.html',old,hashlib.sha256(b'new\n').hexdigest())
    path.write_bytes(b'dirty\n')
    with pytest.raises(AssertionError,match='No bounded clean'):
        historical_candidate(tmp_path,prefix)


def test_ws09f_browser_control_driver(tmp_path):
    """Exercise the new driver against actual controls and handlers, not a hosted witness."""
    from playwright.sync_api import sync_playwright
    from main_computer.mcel_web_studio_application import render_web_studio_page
    from test_mcel_web_studio_ws02 import seed, call
    seed(tmp_path)
    calls=[]
    def bridge(path,body):
        calls.append((path,body))
        return call(tmp_path,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(10000)
            page.expose_function('ws09fRequest',bridge)
            shim='<script>window.fetch=async(path,opt={})=>{if(String(path).includes(\"/publishing?\"))await new Promise(r=>setTimeout(r,1200));const [s,v]=await window.ws09fRequest(String(path),opt.body?JSON.parse(opt.body):null);return new Response(JSON.stringify(v),{status:s,headers:{"Content-Type":"application/json"}});};</script>'
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load')
            page.wait_for_function('!!window.__mcelWorkbench&&!document.querySelector("#mcel-workbench").inert')
            page.locator('[data-select-key="alpha-site"]:visible').click()
            page.wait_for_function('__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"&&!document.querySelector("#mcel-workbench").inert')
            tab(page,'Website authoring');form(page,'open-file').locator('[name=file]').select_option('css');action(page,'open-file',submit=True)
            draft=form(page,'save-file').locator('textarea[name=body]');edited=draft.input_value()+'\n/* ws09f driver */\n';draft.fill(edited)
            action(page,'save-file',submit=True)
            path,body=next((p,b) for p,b in calls if p.endswith('/save'))
            assert write_allowed(ORIGIN+path,'POST',body,'alpha-site',created=True,saved_body=edited)
            assert get_json(page,BASE+'/open?site=alpha-site')['css']==edited
            tab(page,'Backend and content runtime');action(page,'inspect-runtime')
            assert state(page,'runtime-report')['site']=='alpha-site'
            before=sum('/publishing?' in p for p,b in calls)
            inspect_publishing(page,'alpha-site')
            assert sum('/publishing?' in p for p,b in calls)==before+1
            # Already-visible tab uses the explicit control, also exactly once.
            inspect_publishing(page,'alpha-site')
            assert sum('/publishing?' in p for p,b in calls)==before+2
            tab(page,'Project management');assert form(page,'create-site').is_visible()
            page.evaluate('__mcelWorkbench.app.unmount()')
        finally:browser.close()


@pytest.mark.skipif(os.environ.get('MCEL_WS09F_HOSTED')!='1',reason='Explicit opt-in actual authenticated desktop and disposable website writes')
def test_ws09f_hosted_web_studio():
    from playwright.sync_api import sync_playwright, expect
    run=uuid.uuid4().hex[:16];site='ws09f-'+run
    folder=ROOT/'runtime/reports/web-studio/WS09F'/run;folder.mkdir(parents=True)
    report={'schema':'web-studio.ws09f.v1','status':'INCOMPLETE','site':site,'gates':{},'cleanup':'NOT_CREATED','session_revoked':False,'transport':'AUTHENTICATED_HOSTED_SHELL_REAL_HTTP','coolify_publication_repeated':False}
    guard={'created':False,'saved_body':None,'candidate':None};blocked=[];suppressed=[];admitted_posts=set()
    def journal():
        temp=folder/'report.tmp';temp.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');temp.replace(folder/'report.json')
    def gate(name):
        report['gates'][name]='PASS';journal();print('WS09F PASS',name,flush=True)
    def stage(name):
        report['stage']=name;journal();print('WS09F STAGE',name,flush=True)
    def firewall(route):
        r=route.request
        try: body=r.post_data_json if r.method=='POST' else None
        except Exception:body=None
        allowed=write_allowed(r.url,r.method,body,site,**guard)
        if allowed and r.method=='POST':
            key=urlsplit(r.url).path
            if key in admitted_posts:allowed=False
            else:admitted_posts.add(key)
        if allowed:route.continue_()
        else:
            u=urlsplit(r.url)
            if (u.scheme,u.netloc)==('https',urlsplit(ORIGIN).netloc):
                try: top_level=r.frame.parent_frame is None
                except Exception: top_level=False
                if suppressed_desktop_observation(r.url,r.method,body,top_level=top_level):
                    suppressed.append((r.method,u.path,'read-start/status'))
                else: blocked.append((r.method,u.path))
            route.abort()
    print('WS09F REPORT',folder/'report.json',flush=True);journal()
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        ctx=None
        try:
            stage('authenticated desktop')
            ctx=new_context(browser,ORIGIN,viewport={'width':1440,'height':1000});ctx.route('**/*',firewall)
            page=ctx.new_page();page.set_default_timeout(30000)
            response=page.goto(ORIGIN+'/applications',wait_until='domcontentloaded',timeout=60000)
            assert response and response.status==200
            page.wait_for_function('!!window.__mcelApplicationsShell');assert page.evaluate('__mcelApplicationsShell.getActive()')=='desktop'
            gate('authenticated canonical desktop')
            select_app(page,'web-studio');f=ready(page,'web-studio')
            f.wait_for_function('Array.isArray(__mcelWorkbench.app.readState("state:sites"))')
            assert any(x['id']==REVIEW_SITE for x in state(f,'sites'))
            assert not any(x['id']==site for x in state(f,'sites'))
            incumbent=get_json(f,BASE+'/open?site='+REVIEW_SITE);incumbent_revision=incumbent['revision']
            gate('canonical Web Studio and existing site inventory')
            stage('create and edit disposable site')
            tab(f,'Project management');create=form(f,'create-site');create.locator('[name=id]').fill(site);create.locator('[name=name]').fill('WS09F disposable '+site)
            page.once('dialog',lambda d:d.accept())
            report['cleanup']='CREATE_ATTEMPTED_REVIEW_ON_FAILURE';journal()
            action(f,'create-site',submit=True);guard['created']=True;report['cleanup']='RETAINED_ON_FAILURE';journal()
            f=ready(page,'web-studio',site)
            assert parse_qs(urlsplit(page.url).query)=={'site':[site]}
            gate('disposable create and exact resource address')
            tab(f,'Website authoring');op=form(f,'open-file');op.locator('[name=file]').select_option('css');action(f,'open-file',submit=True)
            text=form(f,'save-file').locator('textarea[name=body]');original=text.input_value();edited=original+'\n/* WS09F '+run+' */\n';guard['saved_body']=edited
            text.fill(edited)
            # Programmatic departure has no user discard consent; the existing shell must veto it.
            assert page.evaluate('()=>__mcelApplicationsShell.select("desktop",true)') is False
            assert page.evaluate('__mcelApplicationsShell.getActive()')=='web-studio' and text.input_value()==edited
            assert get_json(f,BASE+'/open?site='+site)['css']==original
            gate('dirty source veto and no unintended save')
            action(f,'save-file',submit=True)
            assert get_json(f,BASE+'/open?site='+site)['css']==edited
            gate('hosted save via production route')
            stage('presentation and publication planning')
            from test_mcel_web_studio_ws09c5 import transition
            initial=f.evaluate('''()=>{const a=__mcelWorkbench.app,r=document.getElementById('mcel-workbench');return [a.colorPresentation().theme,McelUnifiedPresentationController.operationalReport(r).profiles.chrome]}''')
            for theme,chrome in [('theme-civic','chrome-vulcan'),('theme-machine','chrome-tng-side-rails'),('theme-civic','chrome-vulcan'),tuple(initial)]:
                transition(f,theme,chrome)
                assert text.input_value()==edited
            gate('reversible hosted chrome and theme')
            tab(f,'Backend and content runtime');action(f,'inspect-runtime')
            assert state(f,'runtime-report')['site']==site
            expect(form(f,'configure-runtimes').locator('button[type=submit]')).to_be_enabled()
            inspect_publishing(f,site)
            plan=form(f,'plan-publishing');plan.locator('[name=lane]').select_option('local');action(f,'plan-publishing',submit=True)
            plan_report=json.loads(state(f,'publish-report'));assert plan_report['site_id']==site and plan_report['read_only'] is True and plan_report['target']['lane']=='local'
            gate('hosted runtime inspection and nonexecuting publication plan')
            stage('departure and history')
            note_disposal(f,'first-web-studio');select_app(page,'revision-control');r=ready(page,'revision-control')
            disposed(page,'first-web-studio')
            gate('actual departure disposal and independent application mount')
            page.go_back(wait_until='domcontentloaded');f=ready(page,'web-studio',site)
            tab(f,'Website authoring');form(f,'open-file').locator('[name=file]').select_option('css');action(f,'open-file',submit=True)
            assert form(f,'save-file').locator('textarea[name=body]').input_value()==edited
            page.go_forward(wait_until='domcontentloaded');ready(page,'revision-control')
            page.go_back(wait_until='domcontentloaded');f=ready(page,'web-studio',site)
            page.reload(wait_until='domcontentloaded');f=ready(page,'web-studio',site)
            assert get_json(f,BASE+'/open?site='+site)['css']==edited
            gate('back forward refresh and persisted source')
            stage('scoped restoration review')
            # Select existing versioned site by its actual hosted collection row.
            f.locator('[data-select-key="'+REVIEW_SITE+'"]:visible').click();f=ready(page,'web-studio',REVIEW_SITE)
            scope=get_json(f,'/api/revision/website-scope?site='+REVIEW_SITE+'&revision='+state(f,'source')['revision'])
            assert scope['path_prefix']=='runtime/websites/'+REVIEW_SITE
            assert Path(scope['project']['path']).resolve()==ROOT.resolve()
            path,oid,digest=historical_candidate(ROOT,scope['path_prefix']);pid=scope['project_id'];guard['candidate']=(path,oid,pid)
            head=git(ROOT,'rev-parse','HEAD');index=hashlib.sha256((ROOT/'.git/index').read_bytes()).hexdigest()
            tab(f,'Revision Control');form(f,'open-revisions').locator('[name=view]').select_option('history');note_disposal(f,'revision-handoff')
            # Handoff removes the source frame after settlement, so wait at the parent.
            form(f,'open-revisions').locator('button[type=submit]').click();r=ready(page,'revision-control')
            assert parse_qs(urlsplit(page.url).query)=={'project':[pid],'site':[REVIEW_SITE]}
            r.wait_for_function('p=>{const a=__mcelWorkbench.app;return a.readState("state:project")===p&&a.readState("state:context")?.status?.startsWith("Repository observed")&&(a.readState("state:history")||[]).length>0&&!a.workspaceOperationPending()}',arg=pid,timeout=60000)
            disposed(page,'revision-handoff')
            gate('actual scoped Revision Control handoff')
            # History view subregions use generated tab controls. Only click when needed.
            if not form(r,'load-history').is_visible():tab(r,'Revision history')
            form(r,'load-history').locator('[name=path]').fill(path);action(r,'load-history',submit=True)
            r.locator('[data-select-key="'+oid+'"]:visible').click()
            r.wait_for_function('oid=>__mcelWorkbench.app.readState("state:revision")===oid',arg=oid)
            if not form(r,'restore-file').is_visible():tab(r,'Historical content and restoration')
            restore=form(r,'restore-file');restore.locator('[name=path]').fill(path);restore.locator('[name=historical_path]').fill(path)
            action(r,'restore-file',submit=True);review=state(r,'review')
            assert review['status']=='REVIEWED' and review['effect']=='restore-file' and review['revision']==oid and path in review['targets']
            report['restoration_review']={'path':path,'revision':oid,'approved_or_executed':False};journal()
            action(r,'discard-plan');assert state(r,'review')['status']!='REVIEWED'
            assert git(ROOT,'rev-parse','HEAD')==head and hashlib.sha256((ROOT/'.git/index').read_bytes()).hexdigest()==index
            assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==digest
            gate('live scoped restoration review only; Git and file unchanged')
            page.go_back(wait_until='domcontentloaded');f=ready(page,'web-studio',REVIEW_SITE)
            assert get_json(f,BASE+'/open?site='+REVIEW_SITE)['revision']==incumbent_revision
            gate('return navigation and incumbent source unchanged')
            stage('archive disposable fixture and close')
            f.locator('[data-select-key="'+site+'"]:visible').click();f=ready(page,'web-studio',site)
            tab(f,'Project management');page.once('dialog',lambda d:d.accept());action(f,'archive-site')
            f.wait_for_function('s=>!(__mcelWorkbench.app.readState("state:sites")||[]).some(x=>x.id===s)',arg=site)
            report['cleanup']='ARCHIVED_BY_UI';gate('fixture archive')
            f.wait_for_function('!document.querySelector("#mcel-workbench").inert');note_disposal(f,'final-web-studio');select_app(page,'desktop');disposed(page,'final-web-studio')
            assert page.locator('#mcel-shell-launcher-items a[href="/applications/website-builder"]').count()==0
            gate('final disposal and legacy launcher retired')
            stage('legacy bookmark migration and API retirement')
            response=page.goto(ORIGIN+'/applications/website-builder/'+REVIEW_SITE,wait_until='domcontentloaded',timeout=60000)
            assert response and response.status==200
            assert urlsplit(page.url).path=='/applications/web-studio'
            assert parse_qs(urlsplit(page.url).query)=={'site':[REVIEW_SITE]}
            f=ready(page,'web-studio',REVIEW_SITE)
            assert get_json(f,BASE+'/open?site='+REVIEW_SITE)['revision']==incumbent_revision
            retired=f.evaluate("""async()=>{const r=await fetch('/api/applications/websites/sites',{credentials:'same-origin',cache:'no-store'});return {status:r.status,body:await r.json()}}""")
            assert retired['status']==410 and retired['body']['code']=='WEBSITE_BUILDER_RETIRED'
            note_disposal(f,'legacy-bookmark-web-studio');select_app(page,'desktop');disposed(page,'legacy-bookmark-web-studio')
            gate('legacy bookmark resolves exact incumbent and legacy API is retired')
            assert not blocked, 'Unexpected same-origin requests refused: '+repr(blocked)
            report['status']='PASS_HOSTED_WEB_STUDIO';journal()
        except BaseException as exc:
            report['status']='FAIL';report['error_class']=type(exc).__name__;journal();raise
        finally:
            report['blocked_same_origin_requests']=blocked;report['suppressed_desktop_observations']=suppressed;report['admitted_post_paths']=sorted(admitted_posts)
            try:
                if ctx is not None:
                    ctx.close();report['session_revoked']=True
            except BaseException:
                report['status']='FAIL_SESSION_REVOCATION';raise
            finally:
                browser.close();journal()
    assert report['status']=='PASS_HOSTED_WEB_STUDIO' and report['session_revoked']
    print('WS09F PASS_HOSTED_WEB_STUDIO',site,flush=True)
