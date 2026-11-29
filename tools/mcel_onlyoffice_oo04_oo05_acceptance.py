"""Authenticated system handoff and all certified ONLYOFFICE functional lanes."""
from __future__ import annotations
import argparse
import csv
import io
import json
import posixpath
import zipfile
from xml.etree import ElementTree as ET
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser
from tools.mcel_onlyoffice_full_functional_acceptance import (
    API, assert_geometry, assert_surface, failure_details, reported_cleanup, require, wait_active,
    download_path, editor_frame,
)
from tools.mcel_onlyoffice_oo01_acceptance import read, run as oo01, notice_category, open_failure_category
from tools.mcel_onlyoffice_oo01a_acceptance import assert_registration, wait_plugin
from tools.mcel_onlyoffice_oo02_oo03_acceptance import run as oo0203
from tools.onlyoffice_interop_fixtures import two_sheet_xls, inspect_source_xls
from main_computer.onlyoffice_interop import literal_xlsx

REPORT = Path('runtime/reports/mcel_onlyoffice_oo04_oo05_acceptance/report.json')
REPO = Path(__file__).resolve().parents[1]


def frame_for(page, app_id, seconds=120):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        for frame in page.frames:
            try:
                if frame.evaluate('(id)=>window.__mcelWorkbench?.appId===id',app_id):return frame
            except Exception: pass  # navigation may replace this frame
        page.wait_for_timeout(200)
    raise AssertionError('Expected application frame unavailable: '+app_id)


def response(ctx, route, body):
    return ctx.request.post(ORIGIN+route,data=body,timeout=150000)


def checkpoint(diag, name):
    diag['checkpoint']=name
    print('OO04_HANDOFF',name,flush=True)


def select_file(manager, root, rel, diag):
    """Use only admitted entries and the real public MCEL intents."""
    checkpoint(diag,'await-roots')
    manager.wait_for_function('()=>__mcelWorkbench.app.readState("state:roots")?.length>0',timeout=60000)
    require(manager.evaluate('(r)=>__mcelWorkbench.app.readState("state:roots").some(x=>x.id===r)',root),'Authorized fixture root missing from UI')
    def execute(intent, args=None):
        receipt=manager.evaluate('async ([i,a])=>await __mcelWorkbench.app.execute(i,a)',[intent,args or {}])
        diag.setdefault('receipts',[]).append({'intent':intent,'disposition':receipt['disposition']})
        require(receipt['disposition'] in ('completed','selected'),intent+' refused')
    checkpoint(diag,'choose-root')
    if manager.evaluate('()=>__mcelWorkbench.app.readState("state:selected-root")')!=root:
        execute('intent:choose-root',{'key':root})
    manager.wait_for_function('(r)=>__mcelWorkbench.app.readState("state:selected-root")===r',arg=root,timeout=30000)
    # Root selection is not evidence of a successful listing. Wait for a real
    # browse receipt, then refresh that exact root before walking the fixture.
    checkpoint(diag,'await-root-browse')
    manager.wait_for_function('()=>__mcelWorkbench.app.receipts().some(r=>r.intentId==="intent:browse"&&r.disposition==="completed")',timeout=60000)
    checkpoint(diag,'browse-fixture-root')
    execute('intent:browse')
    directory=rel.rsplit('/',1)[0] if '/' in rel else ''
    current=''
    for part in directory.split('/') if directory else []:
        current=(current+'/' if current else '')+part
        checkpoint(diag,'observe-directory')
        manager.wait_for_function('(p)=>__mcelWorkbench.app.readState("state:entries")?.some(e=>e.id===p&&e.kind==="directory")',arg=current,timeout=30000)
        checkpoint(diag,'enter-directory')
        execute('intent:enter-directory',{'relativePath':current})
    checkpoint(diag,'observe-file')
    manager.wait_for_function('(p)=>__mcelWorkbench.app.readState("state:entries")?.some(e=>e.id===p)',arg=rel,timeout=30000)
    entry=manager.evaluate('(p)=>__mcelWorkbench.app.readState("state:entries").find(e=>e.id===p)',rel)
    diag['file_classification']={'is_file':entry['kind']=='file','onlyoffice':entry['suggestedApp']=='onlyoffice',
                                 'legacy_spreadsheet':entry['suggestedApp']=='spreadsheet'}
    require(entry['kind']=='file','Selected fixture is not a file')
    require(entry['suggestedApp']=='onlyoffice','File Manager did not classify fixture as ONLYOFFICE (check deployed assets)')
    checkpoint(diag,'choose-file')
    execute('intent:choose-entry',{'key':rel})
    require(manager.evaluate('(p)=>__mcelWorkbench.app.readState("state:selected-entry")===p',rel),'File selection did not settle')


def open_with(page, root, rel, diag):
    events=diag.setdefault('events',[]); configs={}; imports=[]; manager=None; app=None
    started=time.monotonic()
    def relevant(req):
        path=urlsplit(req.url).path
        if req.method!='POST':return None
        if path in ('/api/applications/file-explorer/roots','/api/applications/file-explorer/list',API+'import-file',API+'config'):
            return path.rsplit('/',1)[-1]
        return None
    def on_request(req):
        name=relevant(req)
        if name:events.append({'route':name,'event':'request','elapsed_s':round(time.monotonic()-started,2)})
    def on_response(resp):
        name=relevant(resp.request)
        if not name:return
        events.append({'route':name,'event':'response','http':resp.status,'elapsed_s':round(time.monotonic()-started,2)})
        print('OO04_HANDOFF',name,'HTTP',resp.status,flush=True)
        if name=='import-file':
            try:
                if resp.request.post_data_json=={'root_id':root,'relative_path':rel}:imports.append(resp)
            except Exception:pass
        if name=='config':
            try:configs[resp.request.post_data_json['path']]=resp
            except Exception:pass
    def await_response(lookup, label, seconds):
        deadline=time.monotonic()+seconds
        while lookup() is None and time.monotonic()<deadline:page.wait_for_timeout(200)
        response=lookup();require(response is not None,'No matching '+label+' HTTP response')
        require(response.status==200,label+' HTTP '+str(response.status))
        data=response.json();require(data.get('ok') is True,label+' refused');return data
    page.on('request',on_request);page.on('response',on_response)
    try:
        checkpoint(diag,'navigate-file-manager')
        nav=page.goto(ORIGIN+'/applications/file-explorer',wait_until='domcontentloaded',timeout=120000)
        require(nav is not None and nav.status==200,'File Manager route unavailable')
        checkpoint(diag,'await-file-manager-frame')
        manager=frame_for(page,'semantic-file-manager')
        select_file(manager,root,rel,diag)
        checkpoint(diag,'click-open-with')
        manager.get_by_role('button',name='Open With',exact=True).click(timeout=30000)
        checkpoint(diag,'await-onlyoffice-frame')
        app=frame_for(page,'onlyoffice')
        # Query parameters must survive the shell's native-child navigation.
        from urllib.parse import parse_qs
        query=parse_qs(urlsplit(app.url).query)
        diag['handoff_identity']={'root_matches':query.get('file_root')==[root],'path_matches':query.get('file_path')==[rel]}
        require(all(diag['handoff_identity'].values()),'File identity lost during application navigation')
        checkpoint(diag,'await-import-prompt')
        prompt=app.locator('[data-oo-file-handoff]');prompt.wait_for(state='visible',timeout=60000)
        require(rel in prompt.inner_text(),'File handoff lost selected path')
        checkpoint(diag,'confirm-import')
        prompt.get_by_role('button',name='Open / import file',exact=True).click(timeout=30000)
        checkpoint(diag,'await-import-response')
        data=await_response(lambda:imports[-1] if imports else None,'import-file',180)
        diag['imported_workbook']=data['path']
        checkpoint(diag,'await-config-response')
        config=await_response(lambda:configs.get(data['path']),'config',60)
        require(config['config']['document']['title']==data['path'],'Wrong configured workbook')
        origin=urlsplit(config['public_url'])
        require(config.get('hardened_editor_origin') is True and origin.scheme=='https' and origin.hostname=='onlyoffice.main-computer.localhost','Non-isolated editor configuration')
        download_path(config,data['path']);assert_registration(config)
        checkpoint(diag,'await-editor-admission')
        wait_active(app,data['path'])
        checkpoint(diag,'await-real-editor')
        _,host=editor_frame(page,app,config)
        checkpoint(diag,'await-native-plugin')
        wait_plugin(page,host,config['public_url'],diag)
        checkpoint(diag,'complete');return app,data,config
    finally:
        # Capture only bounded, non-secret state before the context is revoked.
        if manager is not None:
            try:
                state=manager.evaluate("""({root,rel})=>{const a=window.__mcelWorkbench?.app;
                  if(!a)return {unavailable:true};const entries=a.readState('state:entries')||[];
                  const item=entries.find(e=>e.id===rel);return {
                    root_matches:a.readState('state:selected-root')===root,
                    entry_count:entries.length,file_observed:!!item,
                    onlyoffice:item?.suggestedApp==='onlyoffice',legacy_spreadsheet:item?.suggestedApp==='spreadsheet',
                    selected:a.readState('state:selected-entry')===rel,
                    receipts:a.receipts().filter(r=>['intent:browse','intent:choose-root','intent:enter-directory','intent:choose-entry','intent:open-with'].includes(r.intentId)).slice(-8).map(r=>({intent:r.intentId,disposition:r.disposition}))};}""",{'root':root,'rel':rel})
                diag['file_manager_state']=state
            except Exception:diag['file_manager_state']={'unavailable':True}
        if app is not None:
            try:
                state=app.evaluate("""()=>({active:!!__mcelWorkbench.app.readState('state:active-workbook'),
                  iframe:!!document.querySelector('#onlyoffice-editor-host > iframe'),prompt:!!document.querySelector('[data-oo-file-handoff]'),
                  notice:document.getElementById('onlyoffice-status')?.textContent||'',
                  receipts:__mcelWorkbench.app.receipts().filter(r=>['intent:import-file','intent:open-workbook'].includes(r.intentId)).slice(-4)})""")
                state['notice_category']=notice_category(state.pop('notice'))
                state['receipts']=[{'intent':r['intentId'],'disposition':r['disposition'],'reason_category':open_failure_category(r.get('reason',''))} for r in state['receipts']]
                diag['final_state']=state
            except Exception:diag['final_state']={'unavailable':True}
        page.remove_listener('request',on_request);page.remove_listener('response',on_response)


def cell_matches(value, expected):
    if isinstance(expected, (int, float)):
        if isinstance(value, bool):
            return False
        try:
            return float(value) == expected
        except (TypeError, ValueError, OverflowError):
            return False
    return value == expected


def cell_evidence(value, formula, expected):
    # These are exclusively the fixed synthetic fixture cells, never user data.
    return {'value': value[:120] if isinstance(value, str) else value,
            'value_type': type(value).__name__, 'formula': str(formula)[:120],
            'expected': expected, 'matches': cell_matches(value, expected)}


def verify_cell(app,sheet,cell,expected,*,literal=False,diag=None):
    value=read(app,'getCell',{'sheet':sheet,'range':cell})['result']['cells'][0]
    evidence=cell_evidence(value['value'],value['formula'],expected)
    if diag is not None:diag[sheet+'!'+cell]=evidence
    require(evidence['matches'], 'Imported cell mismatch: '+sheet+'!'+cell)
    if literal:require(value['formula']=='','Literal import interpreted as formula: '+sheet+'!'+cell)


_X = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_P = 'http://schemas.openxmlformats.org/package/2006/relationships'


def inspect_converted_xls(raw):
    """Independently inspect the converted bytes, resolving real sheet relationships."""
    expected={'Sheet1':42,'Other':17}
    diag={'worksheets':[], 'cells':{}}
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        workbook=ET.fromstring(book.read('xl/workbook.xml'))
        rels=ET.fromstring(book.read('xl/_rels/workbook.xml.rels'))
        targets={r.get('Id'):r.get('Target') for r in rels.findall('{'+_P+'}Relationship')
                 if r.get('TargetMode')!='External' and r.get('Type','').endswith('/worksheet')}
        strings=[]
        if 'xl/sharedStrings.xml' in book.namelist():
            strings=[''.join(t.text or '' for t in si.iter('{'+_X+'}t'))
                     for si in ET.fromstring(book.read('xl/sharedStrings.xml')).findall('{'+_X+'}si')]
        for sheet in workbook.findall('{'+_X+'}sheets/{'+_X+'}sheet'):
            name=sheet.get('name');diag['worksheets'].append(name)
            if name not in expected:continue
            target=targets[sheet.get('{'+_R+'}id')]
            path=posixpath.normpath(target.lstrip('/') if target.startswith('/') else posixpath.join('xl',target))
            require(path.startswith('xl/'),'Unexpected converted worksheet part')
            xml=ET.fromstring(book.read(path))
            node=xml.find('.//{'+_X+'}sheetData/{'+_X+'}row/{'+_X+'}c[@r="A1"]')
            value=None;formula='';kind=None
            if node is not None:
                kind=node.get('t','n');value=node.findtext('{'+_X+'}v')
                f=node.find('{'+_X+'}f');formula='='+(f.text or '') if f is not None else ''
                if kind=='inlineStr':value=''.join(t.text or '' for t in node.iter('{'+_X+'}t'))
                elif kind=='s' and value is not None:value=strings[int(value)]
                elif kind=='n' and value is not None:
                    try:value=float(value)
                    except ValueError:pass
            evidence=cell_evidence(value,formula,expected[name]);evidence['xlsx_type']=kind
            # The fixture consists of actual numeric constants, not strings or formulas.
            evidence['matches']=evidence['matches'] and kind=='n' and formula==''
            diag['cells'][name+'!A1']=evidence
    for name,num in expected.items():
        if name+'!A1' not in diag['cells']:
            diag['cells'][name+'!A1']={'expected':num,'matches':False,'missing_sheet':True}
    diag['matches']=all(c['matches'] for c in diag['cells'].values())
    return diag


def verify_xls(app,ctx,config,path,diag):
    # Collect both independent observations even if the first one fails.
    native=diag.setdefault('converted_xlsx',{})
    try:
        download=ctx.request.get(ORIGIN+download_path(config,path),timeout=15000)
        native['http']=download.status
        if download.status==200:native.update(inspect_converted_xls(download.body()))
    except Exception as exc:
        native['error_class']=type(exc).__name__
    live=diag.setdefault('live_cells',{})
    try:
        sheets=read(app,'getWorksheets')['result']['sheets']
        diag['live_worksheets']=[s['name'] for s in sheets]
    except Exception as exc:
        diag['live_worksheets_error']=type(exc).__name__
    for sheet,expected in [('Sheet1',42),('Other',17)]:
        key=sheet+'!A1'
        try:verify_cell(app,sheet,'A1',expected,diag=live)
        except Exception as exc:
            live.setdefault(key,{'expected':expected,'matches':False})['error_class']=type(exc).__name__
    live_ok=all(live.get(s+'!A1',{}).get('matches') for s in ('Sheet1','Other'))
    require(native.get('matches') is True,'Converted XLSX numeric fixture verification failed (see source_xls, converted_xlsx and live_cells)')
    require(live_ok,'Converted XLSX correct but live cell verification failed (see live_cells)')


def integration(result):
    from playwright.sync_api import sync_playwright
    suffix=uuid.uuid4().hex[:12]
    # Use only our uniquely named temporary fixture directory inside an observed root.
    runtime=REPO/'runtime';runtime.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='oo04-'+suffix+'-',dir=runtime) as tmp,sync_playwright() as pw:
        source=Path(tmp)
        result['failed_stage']='source-xls-preflight'
        print('OO04_05 source-xls-preflight BEGIN',flush=True)
        fixtures={'.xlsx':literal_xlsx([['42','0012','=1+2']]),'.csv':b'42,0012,=1+2\r\n', '.tsv':b'42\t0012\t=1+2\r\n', '.xls':two_sheet_xls()}
        for ext,data in fixtures.items():(source/('OO04'+ext)).write_bytes(data)
        # Independently certify the exact bytes File Manager will read. A source
        # failure must not be reported as a Document Server conversion failure.
        result['source_xls']=inspect_source_xls((source/'OO04.xls').read_bytes())
        require(result['source_xls']['matches'],'Source XLS fixture failed independent BIFF8 readback')
        result['checks'].append('source-xls-preflight')
        print('OO04_05 source-xls-preflight PASS',flush=True)
        result['failed_stage']='system-integration'
        browser,_=launch_semantic_browser(pw)
        with reported_cleanup(result,'browser-close',browser.close):
            ctx=new_context(browser,ORIGIN,viewport={'width':1440,'height':900})
            with reported_cleanup(result,'session-revocation',ctx.close):
                roots=response(ctx,'/api/applications/file-explorer/roots',{});require(roots.status==200,'File roots denied')
                candidates=[]
                for item in roots.json()['roots']:
                    try:
                        rel=source.resolve().relative_to(Path(item['path_display']).resolve()).as_posix()
                        candidates.append((len(rel),item['id'],rel))
                    except (ValueError,OSError):pass
                require(candidates,'No authorized root contains the disposable fixture directory')
                _,root,rel=min(candidates)
                page=ctx.new_page()
                for ext,original in fixtures.items():
                    name='file-manager-'+ext[1:];result['failed_stage']=name;print('OO04_05',name,'BEGIN',flush=True)
                    diag=result.setdefault('handoff',{}).setdefault(name,{})
                    app,data,config=open_with(page,root,rel+'/OO04'+ext,diag)
                    checkpoint(diag,'verify-imported-values')
                    require(data['disposition']=='copy','Outside file was not imported as copy')
                    result['workbooks'].append(data['path'])
                    if ext=='.xls':verify_xls(app,ctx,config,data['path'],diag)
                    else:
                        live=diag.setdefault('live_cells',{})
                        verify_cell(app,'Sheet1','A1',42,diag=live)
                        verify_cell(app,'Sheet1','B1','0012',literal=True,diag=live)
                        verify_cell(app,'Sheet1','C1','=1+2',literal=True,diag=live)
                    require((source/('OO04'+ext)).read_bytes()==original,'Source file modified')
                    assert_surface(app);assert_geometry(app)
                    checkpoint(diag,'verified');result['checks'].append(name);print('OO04_05',name,'PASS',flush=True)
                result['failed_stage']='path-traversal-and-invalid-grant'
                denied=response(ctx,API+'import-file',{'root_id':root,'relative_path':'../OO04.xlsx'})
                require(denied.status==400,'Traversal not refused')
                denied=ctx.request.get(ORIGIN+API+'file?conversion='+'0'*64)
                require(denied.status in (401,403),'Forged conversion capability not refused')
                result['checks'].append('path-traversal-and-invalid-grant')
                result['failed_stage']='selected-range-csv-export'
                # Select the exact known cell using the real editor canvas, not a fixture API.
                host=app.locator('#onlyoffice-editor-host > iframe').element_handle().content_frame()
                canvas=None
                for child in host.child_frames:
                    if 'spreadsheeteditor' in child.url:
                        for selector in ('#editor_sdk','.sdk-canvas','canvas'):
                            candidate=child.locator(selector).first
                            if candidate.count() and candidate.is_visible():
                                box=candidate.bounding_box()
                                if box and box['width']>60 and box['height']>60:canvas=candidate;break
                    if canvas:break
                require(canvas is not None,'Real spreadsheet canvas unavailable')
                box=canvas.bounding_box();canvas.click(position={'x':min(140,box['width']//3),'y':min(120,box['height']//3)})
                page.keyboard.press('Control+Home')
                selection=read(app,'getSelection')['result'];require(selection['range']=='A1','CSV export test did not select A1')
                expected=read(app,'getCell',{'sheet':selection['sheet'],'range':'A1'})['result']['cells'][0]['value']
                require(float(expected) in (42,17),'CSV export selection not fixture data')
                # A real browser download from the actual MCEL header.
                with page.expect_download(timeout=30000) as downloaded:
                    app.get_by_role('button',name='Export selected range (CSV)',exact=True).click()
                require(downloaded.value.suggested_filename=='selection.csv','CSV filename mismatch')
                content=Path(downloaded.value.path()).read_text(encoding='utf-8')
                rows=list(csv.reader(io.StringIO(content)));require(len(rows)==1 and len(rows[0])==1 and float(rows[0][0])==float(expected),'CSV live value mismatch')
                result['checks'].append('selected-range-csv-export')
                result['failed_stage']='anonymous-import-denied'
                anonymous=browser.new_context()
                try:
                    p=anonymous.new_page();p.goto(ORIGIN+'/api/auth/bootstrap/session',wait_until='domcontentloaded',timeout=30000)
                    denied=p.evaluate('''async body=>{const r=await fetch('/api/applications/onlyoffice/import-file',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),redirect:'manual'});return {status:r.status,type:r.type};}''',{'root_id':root,'relative_path':rel+'/OO04.xlsx'})
                    require(denied['status'] in (401,403),'Anonymous import not explicitly denied')
                finally:anonymous.close()
                result['checks'].append('anonymous-import-denied')
    result['failed_stage']=None


def run(report=REPORT,*,authorize_disposable_writes=False,live_ai=False):
    if not authorize_disposable_writes:raise ValueError('Explicit --authorize-disposable-writes required')
    report=Path(report);result={'schema':'mcel.onlyoffice.oo04-oo05.v1','status':'FAIL','checks':[],'workbooks':[],'failed_stage':'system-integration','live_ai':'NOT_RUN','lanes':{}}
    try:
        integration(result)
        for name,runner,expected in [('OO01',oo01,'PASS_LIVE_OO01'),('OO02-OO03',oo0203,'PASS_LIVE_OO02_OO03' if live_ai else 'PASS_LIVE_OO02_OO03_INTEGRATION')]:
            result['failed_stage']=name
            sub=report.parent/(name.lower()+'-report.json')
            kwargs={'authorize_disposable_writes':True}
            if name=='OO02-OO03':kwargs['live_ai']=live_ai
            lane=runner(sub,**kwargs)
            result['lanes'][name]={'status':lane['status'],'checks':len(lane.get('checks',[])),'report':str(sub)}
            require(lane['status']==expected,name+' regression failed')
            result['checks'].append(name+'-regression')
        result['failed_stage']=None;result['live_ai']='PASS' if live_ai else 'NOT_RUN'
        result['status']='PASS_LIVE_OO04_OO05' if live_ai else 'PASS_LIVE_OO04_OO05_INTEGRATION'
    except Exception as exc:
        result.update(failure_details(exc));print('OO04_05',result['failed_stage'],'FAIL',result['failure_reason'],flush=True)
    finally:
        report.parent.mkdir(parents=True,exist_ok=True);report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--authorize-disposable-writes',action='store_true');parser.add_argument('--live-ai',action='store_true');parser.add_argument('--report',type=Path,default=REPORT)
    args=parser.parse_args();data=run(args.report,authorize_disposable_writes=args.authorize_disposable_writes,live_ai=args.live_ai)
    print('OO04_05_OVERALL',data['status'],'report=',args.report,flush=True);raise SystemExit(0 if data['status'].startswith('PASS_') else 1)
