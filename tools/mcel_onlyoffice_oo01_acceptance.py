"""OO01 real-editor acceptance; no AI, legacy workbooks or mock callbacks."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile
import time
import uuid
from urllib.parse import urlsplit

from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser
from tools.mcel_onlyoffice_full_functional_acceptance import (
    API, NAME, open_app, download_path, import_book, select_book, editor_frame, write_fixture,
    read_cells, require, reported_cleanup, failure_details,
)

REPORT = Path('runtime/reports/mcel_onlyoffice_oo01_acceptance/report.json')
STATE = 'state:workbook-capability-result'



DEPLOY_FILES = (
    'deploy/onlyoffice-editor-host.js',
    'deploy/onlyoffice-editor-host.html',
    'deploy/onlyoffice-hardened-nginx.conf',
    'docker-compose.onlyoffice.hardened.yml',
)


def source_inventory(root):
    # Local source availability is not proof of the deployed container contents.
    paths = {name: (root / name).is_file() for name in DEPLOY_FILES}
    return {'files_present': paths, 'scope': 'local-repository-only'}


def notice_category(text):
    for prefix, category in (
        ('Workbook created:', 'created'), ('Preparing editor:', 'preparing-editor'),
        ('Opening ', 'opening-editor'), ('Editor open:', 'editor-open'),
        ('Editor unavailable:', 'editor-unavailable'), ('Open failed:', 'open-failed'),
        ('Workbook saved;', 'saved-selection-failed'), ('Workbook already exists:', 'duplicate-name'),
        ('ONLYOFFICE_OPERATION_IN_PROGRESS', 'operation-in-progress'),
        ('Isolated Document Server readiness timed out', 'editor-readiness-timeout'),
    ):
        if text.startswith(prefix):
            return category
    return 'other' if text else 'empty'


def open_failure_category(reason):
    # Never emit arbitrary backend text, URLs, grants or response bodies.
    for marker, category in (
        ('settlement.isCurrent is not a function', 'missing-settlement-current'),
        ('settlement.stageDiscard is not a function', 'missing-settlement-discard'),
        ('ONLYOFFICE_READ_SETTLEMENT_REQUIRED', 'missing-settlement'),
        ('crypto.randomUUID is not a function', 'missing-uuid-api'),
        ('ONLYOFFICE_OPERATION_IN_PROGRESS', 'port-busy'),
        ('ONLYOFFICE_CAPABILITY_REFUSED', 'capability-refused'),
        ('authority-denied', 'authority-denied'),
        ('Choose a listed workbook first', 'inventory-mismatch'),
        ('Editor surface unavailable', 'missing-editor-surface'),
        ('ONLYOFFICE_OPEN_OBSOLETE', 'open-obsolete'),
        ('operational-condition-not-satisfied', 'operational-condition-not-satisfied'),
    ):
        if marker in reason:
            return category
    return 'unclassified' if reason else 'none'


def diagnostic_create(page, app, path, result):
    """Observe actual UI creation, without retrying writes or logging grants."""
    diag = result.setdefault('blank_creation', {'events': []})
    responses = {}
    routes = {'create', 'config'}
    started = time.monotonic()

    def record(step):
        diag['checkpoint'] = step
        print('OO01_BLANK', step, flush=True)

    def relevant(request):
        route = urlsplit(request.url).path
        if request.method != 'POST' or route not in {API + x for x in routes}:
            return None
        try:
            if request.post_data_json.get('path') != path:
                return None
        except Exception:
            return None
        return route.rsplit('/', 1)[-1]

    def on_request(request):
        route = relevant(request)
        if route:
            diag['events'].append({'route': route, 'event': 'request', 'elapsed_s': round(time.monotonic()-started, 2)})
            print('OO01_BLANK', route, 'request', flush=True)

    def on_response(response):
        route = relevant(response.request)
        if route:
            diag['events'].append({'route': route, 'event': 'response', 'http': response.status, 'elapsed_s': round(time.monotonic()-started, 2)})
            responses[route] = response
            print('OO01_BLANK', route, 'HTTP', response.status, flush=True)

    def wait_response(route, seconds):
        deadline = time.monotonic() + seconds
        while route not in responses and time.monotonic() < deadline:
            page.wait_for_timeout(200)
        require(route in responses, 'No matching '+route+' HTTP response')
        response = responses[route]
        require(response.ok, route+' HTTP failed: '+str(response.status))
        data = response.json()
        require(data.get('ok') is True, route+' API refused')
        return data

    page.on('request', on_request)
    page.on('response', on_response)
    try:
        record('server-status')
        status = app.evaluate("()=>__mcelWorkbench.app.readState('state:server-status')")
        diag['server_probe_reachable'] = str(status).startswith('Document Server reachable')
        record('fill-name')
        app.locator(NAME).fill(path, timeout=30000)
        record('click-new-xlsx')
        app.get_by_role('button', name='New XLSX', exact=True).click(timeout=30000)
        record('await-create-response')
        data = wait_response('create', 45)
        require(data.get('path') == path, 'Wrong created workbook path')
        record('await-config-response')
        data = wait_response('config', 45)
        require(data['config']['document']['title'] == path, 'Wrong document title')
        origin = urlsplit(data['public_url'])
        require(data.get('hardened_editor_origin') is True and origin.scheme == 'https'
                and origin.hostname == 'onlyoffice.main-computer.localhost', 'Non-isolated editor configuration')
        download_path(data, path)
        record('await-isolated-iframe')
        app.locator('#onlyoffice-editor-host > iframe').wait_for(state='attached', timeout=30000)
        record('await-editor-admission')
        app.wait_for_function("path => __mcelWorkbench.app.readState('state:active-workbook') === path",
                              arg=path, timeout=150000)
        record('await-visible-iframe')
        app.locator('#onlyoffice-editor-host > iframe').wait_for(state='visible', timeout=30000)
        record('complete')
        return data
    finally:
        # Capture the failing state before revocation and browser teardown. Never
        # persist raw status strings, URLs, cookies, request bodies or grants.
        try:
            state = app.evaluate("""path=>({
              active:__mcelWorkbench.app.readState('state:active-workbook')===path,
              inventory:__mcelWorkbench.app.readState('state:workbooks').some(row=>row.path===path),
              selected:__mcelWorkbench.app.readState('state:selected-workbook')===path,
              open_receipt:__mcelWorkbench.app.receipts().filter(r=>r.intentId==='intent:open-workbook').at(-1)||null,
              iframe:!!document.querySelector('#onlyoffice-editor-host > iframe'),
              notice:document.getElementById('onlyoffice-status')?.textContent||'',
              button: [...document.querySelectorAll('button')].find(b=>b.textContent.trim()==='New XLSX')?.disabled??null
            })""", arg=path)
            state['notice_category'] = notice_category(state.pop('notice'))
            receipt = state.pop('open_receipt', None)
            if receipt:
                state['open_receipt'] = {'disposition': receipt['disposition'],
                                         'reason_category': open_failure_category(receipt.get('reason', ''))}
            diag['final_state'] = state
        except Exception:
            diag['final_state'] = {'unavailable': True}
        page.remove_listener('request', on_request)
        page.remove_listener('response', on_response)


def execute(app, intent, args):
    return app.evaluate('''async ({intent,args})=>{
      const app=__mcelWorkbench.app;
      const receipt=await app.execute(intent,args);
      return {receipt, value:receipt.disposition==='completed'?app.readState('state:workbook-capability-result'):null};
    }''', arg={'intent': intent, 'args': args})


def read(app, op, args=None):
    response=execute(app,'intent:read-workbook',{'operation':op,'query':json.dumps(args or {})})
    require(response['receipt']['disposition']=='completed','Live '+op+' refused: '+str(response['receipt'].get('reason',''))[:160])
    return json.loads(response['value'])


def write(app, anchor, writes, approved=True, *, accepted=True, reason=None, diagnostics=None):
    request={'workbook':anchor['workbook'],'editorToken':anchor['editorToken'],'approved':approved,'writes':writes}
    result=execute(app,'intent:apply-workbook-writes',{'request':json.dumps(request)})
    receipt=result['receipt']
    disposition=str(receipt.get('disposition','missing'))[:64]
    detail=str(receipt.get('reason',''))[:160]
    if diagnostics is not None:
        diagnostics.append({'approved':approved,'expected_completed':accepted,
                            'disposition':disposition,'reason':detail})
    require((disposition=='completed')==accepted,
            'Unexpected write disposition: '+disposition+'; reason: '+(detail or '(none)'))
    if reason: require(reason in detail, 'Wrong refusal: '+detail)
    return json.loads(result['value']) if accepted else result['receipt']


def run(report=REPORT, *, authorize_disposable_writes=False, transport_only=False):
    if not authorize_disposable_writes:
        raise ValueError('Explicit --authorize-disposable-writes required')
    from playwright.sync_api import sync_playwright
    suffix=uuid.uuid4().hex[:12]; first=f'OO01-{suffix}.xlsx'; other=f'OO01-other-{suffix}.xlsx'
    result={'schema':'mcel.onlyoffice.oo01.v1','status':'FAIL','checks':[],'failed_stage':'setup','workbooks':[first,other],
            'deployment_source':source_inventory(Path(__file__).resolve().parents[1]), 'transport_only':transport_only, 'write_receipts':[]}
    def stage(name, fn):
        result['failed_stage']=name; print('OO01',name,'BEGIN',flush=True)
        value=fn();result['checks'].append(name);result['failed_stage']=None;print('OO01',name,'PASS',flush=True);return value
    try:
        with tempfile.TemporaryDirectory(prefix='mcel-oo01-') as tmp, sync_playwright() as pw:
            file=Path(tmp)/first;numbers=list(range(1,11));write_fixture(file,numbers)
            browser,_=launch_semantic_browser(pw)
            with reported_cleanup(result,'browser-close',browser.close):
                ctx=new_context(browser,ORIGIN,viewport={'width':1440,'height':900})
                with reported_cleanup(result,'session-revocation',ctx.close):
                    page=ctx.new_page();app=stage('authenticated-native-app',lambda:open_app(page,ORIGIN))
                    blank_config=stage('independent-blank',lambda:diagnostic_create(page,app,other,result))
                    stage('independent-blank-editor-ready',lambda:editor_frame(page,app,blank_config))
                    config=stage('import-disposable-xlsx',lambda:import_book(page,app,file))
                    canvas,host=stage('real-editor-ready',lambda:editor_frame(page,app,config))
                    from tools.mcel_onlyoffice_oo01a_acceptance import assert_registration, wait_plugin
                    stage('signed-plugin-registration',lambda:assert_registration(config))
                    stage('native-plugin-ready',lambda:wait_plugin(page,host,config['public_url'],result))
                    def select():
                        box=canvas.bounding_box();canvas.click(position={'x':min(140,box['width']//3),'y':min(120,box['height']//3)})
                        page.keyboard.press('Control+Home');page.keyboard.press('Shift+ArrowDown')
                        v=read(app,'getSelection');require(v['result']['sheet']=='Sheet1' and v['result']['range']=='A1:A2','Incorrect real selection');return v
                    anchor=stage('live-selection',select)
                    stage('worksheets',lambda:require(read(app,'getWorksheets')['result']['sheets']==[{'name':'Sheet1'}],'Wrong sheet list'))
                    stage('range-read',lambda:require([float(c['value']) for c in read(app,'getRange',{'sheet':'Sheet1','range':'A1:A10'})['result']['cells']]==numbers,'Wrong live range'))
                    stage('bounded-snapshot',lambda:require(len(read(app,'getWorkbookSnapshot')['result']['sheets'])==1,'Wrong snapshot'))
                    def unsaved():
                        page.keyboard.press('Control+Home');page.keyboard.press('ArrowRight');page.keyboard.type('12345');page.keyboard.press('Enter')
                        v=read(app,'getCell',{'sheet':'Sheet1','range':'B1'});require(float(v['result']['cells'][0]['value'])==12345,'Unsaved live cell not read');return v
                    live=stage('unsaved-user-edit-read',unsaved)
                    old=live['result']['cells'][0]
                    mutation={'sheet':'Sheet1','cell':'B1','kind':'formula','value':'=SUM(A1:A10)','expected':{'value':old['value'],'formula':old['formula']}}
                    stage('unapproved-refused',lambda:write(app,anchor,[mutation],False,accepted=False,reason='WORKBOOK_WRITE_NOT_APPROVED_OR_STALE',diagnostics=result['write_receipts']))
                    stage('approved-write',lambda:require(write(app,anchor,[mutation],diagnostics=result['write_receipts'])['result']['applied']==1,'Wrong write count'))
                    stage('stale-cell-refused',lambda:write(app,anchor,[mutation],accepted=False,reason='STALE_CELL',diagnostics=result['write_receipts']))
                    def formula_read():
                        c=read(app,'getCell',{'sheet':'Sheet1','range':'B1'})['result']['cells'][0];require(c['formula']=='=SUM(A1:A10)' and float(c['value'])==55,'Native recalculation failed')
                    stage('native-recalculation',formula_read)
                    def scalar_write():
                        c=read(app,'getCell',{'sheet':'Sheet1','range':'A11'})['result']['cells'][0]
                        w={'sheet':'Sheet1','cell':'A11','kind':'value','value':987,'expected':{'value':c['value'],'formula':c['formula']}}
                        require(write(app,anchor,[w],diagnostics=result['write_receipts'])['result']['applied']==1,'Scalar write count')
                        require(float(read(app,'getCell',{'sheet':'Sheet1','range':'A11'})['result']['cells'][0]['value'])==987,'Live scalar write not observed')
                    stage('approved-value-write',scalar_write)
                    def save():
                        page.wait_for_timeout(3000)
                        r=app.evaluate("async()=>await __mcelWorkbench.app.execute('intent:save-now')")
                        require(r['disposition']=='completed','Force-save refused')
                        deadline=time.monotonic()+120
                        while time.monotonic()<deadline:
                            values=read_cells(ctx,ORIGIN,config,first)
                            cached=read_cells(ctx,ORIGIN,config,first,data_only=True)
                            if values[-1]=='=SUM(A1:A10)' and cached[-1]==55 and values[10]==987:return
                            page.wait_for_timeout(1000)
                        raise AssertionError('Durable formula and cache not verified')
                    if not transport_only: stage('durable-save',save)
                    blank=stage('switch-workbooks',lambda:select_book(page,app,other))
                    stage('stale-editor-token-refused',lambda:write(app,anchor,[mutation],accepted=False,reason='WORKBOOK_WRITE_NOT_APPROVED_OR_STALE',diagnostics=result['write_receipts']))
                    stage('independent-blank-unchanged',lambda:require(read_cells(ctx,ORIGIN,blank,other)==[None]*12,'Wrong workbook modified'))
                    if not transport_only:
                        stage('reopen',lambda:select_book(page,app,first))
                        stage('reopened-live-formula',formula_read)
        result['status']='PASS_LIVE_OO01B' if transport_only else 'PASS_LIVE_OO01'
    except Exception as exc:
        result['failed_stage']=result['failed_stage'] or 'test-infrastructure';result.update(failure_details(exc));print('OO01',result['failed_stage'],'FAIL',result['failure_reason'],flush=True)
    finally:
        report=Path(report);report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--authorize-disposable-writes',action='store_true');p.add_argument('--transport-only',action='store_true');p.add_argument('--report',type=Path);args=p.parse_args()
    if not args.authorize_disposable_writes:p.error('--authorize-disposable-writes required')
    args.report=args.report or (Path('runtime/reports/mcel_onlyoffice_oo01b_acceptance/report.json') if args.transport_only else REPORT)
    result=run(args.report,authorize_disposable_writes=True,transport_only=args.transport_only);print('OO01_OVERALL',result['status'],'report=',args.report,flush=True);return 0 if result['status']==('PASS_LIVE_OO01B' if args.transport_only else 'PASS_LIVE_OO01') else 1


if __name__=='__main__':raise SystemExit(main())
