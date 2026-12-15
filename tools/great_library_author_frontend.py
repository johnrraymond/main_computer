"""GLR06D: launch both existing React sites against one disposable Great Library runtime."""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from urllib.request import Request

from tools import great_library_runtime_smoke as smoke
from tools.great_library_compose import Stack
from tools.great_library_public_frontend import port
from tools.great_library_runtime_publication import Client

REPO = Path(__file__).resolve().parents[1]
PREFIX = 'GLR06D'


def start_site(root, base, backend, directory, name, extra):
    start = root / 'node_modules/react-scripts/scripts/start.js'
    node = shutil.which('node')
    smoke.require(node and start.is_file(), f'Install dependencies in {root} first')
    env = dict(os.environ)
    env.update({'HOST':'127.0.0.1', 'PORT':base.rsplit(':',1)[1], 'BROWSER':'none',
                'CI':'true','PUBLIC_URL':'/','GLR_DEV_API':backend,'HTTPS':'false',
                'DANGEROUSLY_DISABLE_HOST_CHECK':'false',**extra})
    if '--openssl-legacy-provider' not in env.get('NODE_OPTIONS',''):
        env['NODE_OPTIONS']=(env.get('NODE_OPTIONS','')+' --openssl-legacy-provider').strip()
    log_path=directory/(name+'.log')
    with log_path.open('wb') as log:
        proc=subprocess.Popen([node,str(start)],cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT)
    print(f'{PREFIX} {name}-start {base} log={log_path}',flush=True)
    return proc,log_path


def wait_site(proc, log, base, page, probe, timeout):
    deadline=time.monotonic()+timeout
    progress=0
    last='Compiler starting'
    while True:
        smoke.require(proc.poll() is None,f'React exited: {log}')
        output=log.read_text(encoding='utf-8',errors='replace')
        smoke.require('Failed to compile' not in output,f'React compilation failed: {log}')
        if 'Compiled successfully' in output or 'Compiled with warnings' in output:
            try:
                with smoke.HTTP.open(Request(base+page,headers={'Accept':'text/html,application/xhtml+xml'}),timeout=10) as r:
                    smoke.require(r.status==200 and r.headers.get_content_type()=='text/html' and b'id="root"' in r.read(2_000_000),'React HTML shell missing')
                probe()
                return
            except Exception as exc:
                last=str(exc)
        now=time.monotonic()
        if now>=deadline:
            raise RuntimeError(f'Readiness timeout: {last}; {log}')
        if now>=progress:
            print(f'{PREFIX} WAIT {base} {last}; {log}',flush=True)
            progress=now+10
        time.sleep(min(.5,deadline-now))


def browser_flow(author, public, directory, commerce=None):
    """Real browser writes, no backend fixture creation or private keys in reports."""
    from playwright.sync_api import sync_playwright, expect
    expect.set_options(timeout=30000)
    title='GLR06D Browser Book '+uuid.uuid4().hex[:10]
    text='GLR06D manuscript: created and signed through the author portal.'
    revision='GLR06D restricted revision, not public.'
    preview='GLR06D public revision preview.'
    # Small valid PNG, uploaded via the actual author UI.
    cover=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR3sAAAAASUVORK5CYII=')
    def button(page,name): return page.get_by_role('button',name=name,exact=True)
    def catalogue(q):
        from urllib.parse import urlencode
        status,data=smoke.get(public,'/glr-api/v1/publications?'+urlencode({'q':q,'limit':24,'offset':0}))
        smoke.require(status==200,'Public catalogue request failed')
        return data['items']
    def fill_assets(page,content,preview_text=''):
        page.get_by_label('Manuscript text',exact=True).fill(content)
        page.get_by_label('Preview text',exact=True).fill(preview_text)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True)
        ctx=browser.new_context(accept_downloads=True)
        a=ctx.new_page(); p=ctx.new_page()
        a.set_default_timeout(30000); p.set_default_timeout(30000)
        try:
            a.goto(author+'/',wait_until='domcontentloaded')
            button(a,'Create disposable author wallet').click()
            expect(a.get_by_test_id('author-wallet')).to_be_visible(timeout=60000)
            a.get_by_label('Display name',exact=True).fill('GLR06D Browser Author')
            button(a,'Save author profile').click(); expect(a.get_by_role('status')).to_have_text('Author profile saved')
            a.get_by_label('Book title',exact=True).fill(title)
            a.get_by_label('Description',exact=True).fill('Created through the real author portal')
            a.get_by_label('Collection',exact=True).fill('GLR06D')
            button(a,'Create book').click(); expect(a.get_by_role('status')).to_have_text('Book created')
            fill_assets(a,text)
            a.get_by_label('Cover',exact=True).set_input_files({'name':'cover.png','mimeType':'image/png','buffer':cover})
            button(a,'Save draft').click(); expect(a.get_by_role('status')).to_contain_text('Draft saved')
            smoke.require(not catalogue(title),'Unpublished draft escaped into catalogue')
            # Changed asset must be refused before signing.
            fill_assets(a,text+' changed')
            button(a,'Sign and publish').click(); expect(a.get_by_role('alert')).to_contain_text('Draft differs')
            smoke.require(not catalogue(title),'Changed draft was published')
            fill_assets(a,text)
            button(a,'Sign and publish').click(); expect(a.get_by_role('status')).to_have_text('Published edition 1')
            rows=catalogue(title); smoke.require(len(rows)==1 and rows[0]['edition_number']==1,'Published book not discoverable')
            pid=rows[0]['publication_id']; eid=rows[0]['latest_edition_id']
            p.goto(public+'/books',wait_until='domcontentloaded')
            p.get_by_label('Search books',exact=True).fill(title); button(p,'Search').click()
            p.get_by_role('link',name=title,exact=True).click()
            button(p,'Read content').click(); expect(p.locator('.glr-reader pre')).to_have_text(text)
            with p.expect_download() as download:
                p.get_by_role('link',name='Download content',exact=True).click()
            smoke.require(Path(download.value.path()).read_bytes()==text.encode(),'Download differs from manuscript')
            with smoke.HTTP.open(public+'/glr-api/v1/editions/'+eid+'/assets/cover',timeout=10) as r:
                smoke.require(r.read()==cover,'Cover bytes differ')
            button(a,'New edition').click(); a.get_by_label('Access mode',exact=True).select_option('restricted')
            fill_assets(a,revision,preview); button(a,'Save draft').click(); expect(a.get_by_role('status')).to_contain_text('Draft saved')
            smoke.require(catalogue(title)[0]['edition_number']==1,'Draft displaced published edition')
            # Reopen stored draft and independently reselect original manuscript.
            button(a,'Review draft 2').click(); fill_assets(a,revision,preview)
            button(a,'Sign and publish').click(); expect(a.get_by_role('status')).to_have_text('Published edition 2')
            rows=catalogue(title); smoke.require(len(rows)==1 and rows[0]['edition_number']==2 and rows[0]['access_mode']=='restricted','Revision not discoverable')
            smoke.require(smoke.get(public,'/glr-api/v1/editions/'+rows[0]['latest_edition_id']+'/assets/content')[0]==403,'Restricted content exposed')
            p.goto(public+'/books/'+pid,wait_until='domcontentloaded')
            button(p,'Read preview').click(); expect(p.locator('.glr-reader pre')).to_have_text(preview)
            expect(button(p,'Read content')).to_have_count(0)
            commerce_evidence=commerce.browser_purchase(a,p,public,rows[0]['latest_edition_id'],revision,expect) if commerce else None
            button(a,'Sign out').click(); expect(button(a,'Create disposable author wallet')).to_be_visible()
            return {'publication_id':pid,'first_edition':eid,'latest_edition':rows[0]['latest_edition_id'],
                    'draft_hidden':True,'changed_asset_refused':True,'download_verified':True,'restricted_denied':True,'revision_visible':True,**({'commerce':commerce_evidence} if commerce else {})}
        except Exception:
            # No DOM dump or credential/token logs. Screenshots are local and fixture-only.
            for label,page in [('author',a),('public',p)]:
                try: page.screenshot(path=str(directory/(label+'-failure.png')),timeout=5000)
                except Exception: pass
            raise
        finally:
            ctx.close();browser.close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout',type=int,default=360)
    parser.add_argument('--build-timeout',type=int,default=900)
    parser.add_argument('--browser',action='store_true',help='Run real author-to-reader Playwright acceptance')
    parser.add_argument('--check-only',action='store_true',help='Close disposable stack after checks')
    parser.add_argument('--commerce',action='store_true',help='Run disposable commerce browser acceptance; no real funds')
    args=parser.parse_args(argv)
    if args.commerce and not args.browser: parser.error('--commerce requires --browser')
    global PREFIX
    PREFIX='GLR06E' if args.commerce else 'GLR06D'
    if min(args.timeout,args.build_timeout)<1: parser.error('Positive timeouts required')
    run=uuid.uuid4().hex; directory=REPO/'runtime/reports/great_library_runtime'/run; directory.mkdir(parents=True)
    report={'schema':'mc.glr06d.author.v1','status':'FAIL','checks':{},'not_run':['production_wallet','commerce','production_deployment']}
    if not args.browser: report['not_run'].append('automated_browser_ui')
    processes=[];stack=None;commerce=None
    if args.commerce:
        report['schema']='mc.glr06e.commerce.v1';report['not_run']=['production_wallet','live_settlement','production_deployment','browser_exchange_submission'];report['fixture_only']=True
    def save(): (directory/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    def check(name,fn):
        print(f'{PREFIX} {name} BEGIN',flush=True)
        try: result=fn()
        except Exception as exc:
            report['checks'][name]={'status':'FAIL','reason':str(exc)};print(f'{PREFIX} {name} FAIL {exc}',flush=True);save();raise
        report['checks'][name]={'status':'PASS'};print(f'{PREFIX} {name} PASS',flush=True);save();return result
    try:
        from tools.great_library_source import source_checkout
        external,runtime=check('source-checkout',lambda:source_checkout(REPO))
        report['source_checkout']=str(external)
        roots={'public':external/'react-frontend','author':external/'react-dashboard-main'}
        for name,root in roots.items(): smoke.require((root/'node_modules/react-scripts/scripts/start.js').is_file(),f'Install dependencies in {root} first')
        if args.browser:
            from playwright.sync_api import sync_playwright  # fail early if unavailable
        from main_computer.container_runtime import podman_command_cwd,resolve_container_runtime
        engine=resolve_container_runtime(cwd=REPO,require_compose=True);cwd=podman_command_cwd(REPO) if engine.runtime=='podman' else REPO
        manifest=smoke.read_manifest(runtime);stack=Stack(engine,runtime,'mc-glr04-'+run,cwd,build_timeout=args.build_timeout)
        if args.commerce:
            from tools.great_library_commerce_frontend import CommerceFixture
            smoke.require(engine.runtime=='docker','Disposable Hub witness requires Docker Desktop')
            commerce=check('isolated-commerce-authority',lambda:CommerceFixture(REPO));commerce.configure(stack)
        check('compose-start',stack.up);backend=stack.base();smoke.verify_http(backend,manifest,check,args.timeout)
        scope=Client(backend).call('GET','/auth/scope'); smoke.require(scope['runtime_id']=='great-library' and scope['network_scope']=='disposable-test','Non-disposable runtime refused')
        if commerce: check('settlement-backed-fixture-funding',lambda:commerce.fund(backend,scope,manifest))
        public=f'http://127.0.0.1:{port()}';author=f'http://127.0.0.1:{port()}'
        smoke.require(public!=author,'Port collision')
        report['sites']={'public':public+'/books','author':author+'/'};save()
        def public_probe():
            s,data=smoke.get(public,'/glr-api/v1/publications?limit=4&offset=0');smoke.require(s==200 and data['items']==[],'Expected empty disposable catalogue')
            smoke.require(smoke.get(public,'/glr-api/v1/auth/scope')[0]==404,'Public proxy exposes authentication')
        def author_probe():
            s,data=smoke.get(author,'/glr-author-api/v1/auth/scope');smoke.require(s==200 and data==scope,'Author proxy deployment mismatch')
            smoke.require(smoke.get(author,'/glr-author-api/v1/authors/me/publications')[0]==401,'Unauthenticated author list exposed')
            smoke.require(smoke.get(author,'/glr-author-api/v1/commerce')[0]==404,'Author proxy exposed unrelated route')
        for name,base,page,probe,extra in [('public',public,'/books',public_probe,{}),('author',author,'/',author_probe,{'REACT_APP_GLR_AUTHOR':'1','REACT_APP_GLR_DEPLOYMENT':scope['deployment_id'],'REACT_APP_GLR_PUBLIC_ORIGIN':public})]:
            extra={**extra,'REACT_APP_GLR_COMMERCE':'1' if commerce else '0','REACT_APP_GLR_DEPLOYMENT':scope['deployment_id']}
            proc,log=start_site(roots[name],base,backend,directory,name,extra);processes.append(proc)
            check(name+'-ready',lambda:wait_site(proc,log,base,page,probe,args.timeout))
        if args.browser: report['browser_evidence']=check('author-to-reader-browser',lambda:browser_flow(author,public,directory,commerce))
        report['status']='PASS_DISPOSABLE_COMMERCE_BROWSER' if commerce else ('PASS_AUTHOR_TO_READER_BROWSER' if args.browser else 'PASS_AUTHOR_PUBLIC_HTTP_READY');save()
        print(f'{PREFIX} {report["status"]} author={author}/ public={public}/books',flush=True)
        if not args.check_only:
            print('Open both sites; Ctrl+C removes disposable resources.',flush=True)
            while all(p.poll() is None for p in processes): time.sleep(1)
            raise RuntimeError('React server exited unexpectedly')
    except KeyboardInterrupt:
        if not report['status'].startswith('PASS'): report['reason']='Interrupted before acceptance'
    except Exception as exc:
        report.update(status='FAIL',reason=str(exc));print(f'{PREFIX} FAIL {exc}',flush=True)
    finally:
        for proc in reversed(processes):
            if proc.poll() is None:
                try:
                    proc.terminate()
                    try: proc.wait(timeout=15)
                    except subprocess.TimeoutExpired: proc.kill();proc.wait(timeout=15)
                except Exception as exc: report.update(status='FAIL',frontend_cleanup_error=str(exc))
        if stack:
            try: check('compose-cleanup',stack.cleanup)
            except Exception: report['status']='FAIL'
        if commerce:
            try: check('commerce-witness-cleanup',commerce.close)
            except Exception: report['status']='FAIL'
        save();print(f'{PREFIX} {report["status"]} report={directory / "report.json"}',flush=True)
    return 0 if report['status'].startswith('PASS') else 1


if __name__=='__main__': raise SystemExit(main())
