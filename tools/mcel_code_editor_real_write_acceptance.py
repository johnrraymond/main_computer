"""Canonical browser, real editor endpoints, disposable filesystem. No production mutation."""
from __future__ import annotations
import hashlib,json,shutil,tempfile,threading
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from main_computer.config import MainComputerConfig
from main_computer.mcel_semantic_other_apps_host import render_semantic_page
from tools.mcel_code_editor_functional_parity_frob import MONACO_JS,click,receipt,ROOT
from tools.mcel_phase2b_browser import launch_semantic_browser

ENDPOINTS={'/api/applications/editor/'+s for s in ('files','read','project/file/save','project/transaction/prepare','project/transaction/apply')}
def require(ok,message):
    if not ok: raise RuntimeError(message)
def sha(b): return hashlib.sha256(b).hexdigest()
def run(repo=ROOT):
    from playwright.sync_api import sync_playwright
    from main_computer.viewport import ViewportServer
    checks=[]; requests=[]
    def check(name,condition):
        require(condition,name); checks.append(name)
    with tempfile.TemporaryDirectory(prefix='mcel-editor-write-') as directory:
        workspace=Path(directory)/'main_computer_test'; source=workspace/'src/a.js'; other=workspace/'src/b.js'
        source.parent.mkdir(parents=True); source.write_bytes(b'before();\n'); other.write_bytes(b'other();\n')
        shutil.copy2(repo/'new_patch.py',workspace/'new_patch.py')
        server=ViewportServer(('127.0.0.1',0),MainComputerConfig(workspace=workspace)); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        def backend(_,data):
            path=data['path']; require(path in ENDPOINTS,'Unexpected endpoint '+path)
            body=json.loads(data['body']); require(body.get('repo_dir','.')=='.','Workspace escape')
            req=Request(f'http://127.0.0.1:{server.server_port}'+path,data=data['body'].encode(),headers={'Content-Type':'application/json'},method='POST')
            try:
                with urlopen(req,timeout=30) as res: status,text=res.status,res.read().decode()
            except HTTPError as exc: status,text=exc.code,exc.read().decode()
            requests.append({'path':path,'body':body,'status':status,'response':json.loads(text)})
            return {'status':status,'text':text}
        def last(suffix): return next(r for r in reversed(requests) if r['path'].endswith(suffix))
        def count(suffix): return sum(r['path'].endswith(suffix) for r in requests)
        def verify(suffix,before,after):
            r=last(suffix)['response']['receipt']; fs=r['files']; require(len(fs)==1,'Receipt count'); f=fs[0]
            return r['ok'] is True and r['rollback_required'] is False and f['path']=='src/a.js' and f['before_sha256']==sha(before) and f['after_sha256']==f['written_sha256']==sha(after)
        try:
            with sync_playwright() as pw:
                browser,_=launch_semantic_browser(pw); page=browser.new_page(viewport={'width':1272,'height':900}); page.set_default_timeout(15000)
                errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
                try:
                    page.expose_binding('__realBackend',backend); page.expose_binding('__realSha',lambda _,b:list(hashlib.sha256(bytes(b)).digest()))
                    html=render_semantic_page('code-editor',repo,promoted=True); token='const port=McelSemanticReadPorts.create({appId:ir.application.appId,editorRepository:repositoryWorkspace?.repository});'; require(html.count(token)==1,'Port mount drift')
                    bootstrap='''<script>window.__allow=true;window.confirm=()=>window.__allow;Object.defineProperty(window.crypto,'subtle',{configurable:true,value:{digest:async(alg,buf)=>{if(alg!=='SHA-256')throw Error('unexpected digest');return new Uint8Array(await window.__realSha(Array.from(new Uint8Array(buf)))).buffer;}}});window.fetch=async(uri,opts={})=>{const r=await window.__realBackend({path:String(uri),body:opts.body||'{}'});return new Response(r.text,{status:r.status,headers:{'Content-Type':'application/json'}});};</script>'''
                    page.set_content(html.replace('<head>','<head>'+bootstrap,1).replace(token,MONACO_JS+'\n'+token,1))
                    check('canonical-mounted',page.locator('#mcel-workbench-status').inner_text()=='Semantic application ready')
                    page.locator('[data-mcel-native-file-tree] [data-record-key="src"] button').click(); page.locator('[data-record-key="src/a.js"] button').click()
                    a=page.locator('[data-fake-monaco-path="src/a.js"]'); a.wait_for(); check('real-open',a.input_value()=='before();\n')
                    a.fill('after();\n'); page.evaluate('window.__allow=false'); n=count('/file/save'); page.locator('[data-mcel-document-save]').click(); check('cancel-save',count('/file/save')==n and source.read_bytes()==b'before();\n')
                    page.evaluate('window.__allow=true'); page.locator('[data-mcel-document-save]').click(); page.wait_for_function('window.__mcelWorkbench.app.receipts().some(x=>x.intentId==="intent:save-source"&&x.disposition==="completed")')
                    check('real-save',source.read_bytes()==b'after();\n' and other.read_bytes()==b'other();\n'); check('save-receipt',verify('/file/save',b'before();\n',b'after();\n'))
                    a.fill('stale();\n'); source.write_bytes(b'concurrent();\n'); page.locator('[data-mcel-document-save]').click(); page.wait_for_function('window.__mcelWorkbench.app.receipts().filter(x=>x.intentId==="intent:save-source").length>=2')
                    check('stale-save-refused',last('/file/save')['status']>=400 and receipt(page,'save-source')['disposition']!='completed' and source.read_bytes()==b'concurrent();\n')
                    page.locator('[data-mcel-close-tab="src/a.js"]').click(); page.locator('[data-record-key="src/a.js"] button').click(); a.wait_for(); check('reopen-current',a.input_value()=='concurrent();\n')
                    a.fill('reviewed();\n'); click(page,'prepare-reviewed-change'); page.wait_for_function('window.__mcelWorkbench.app.receipts().some(x=>x.intentId==="intent:prepare-reviewed-change"&&x.disposition==="completed")')
                    check('prepare-nonmutating',source.read_bytes()==b'concurrent();\n'); n=count('/transaction/apply'); page.evaluate('window.__allow=false'); click(page,'apply-reviewed-change'); check('unapproved-no-write',count('/transaction/apply')==n and source.read_bytes()==b'concurrent();\n')
                    denied=backend(None,{'path':'/api/applications/editor/project/transaction/apply','body':json.dumps({'repo_dir':'.','handle':last('/transaction/prepare')['response']['handle'],'reviewed':True,'approved':False})}); check('server-refuses-unapproved',denied['status']>=400 and source.read_bytes()==b'concurrent();\n')
                    page.evaluate('window.__allow=true'); click(page,'apply-reviewed-change'); page.wait_for_function('window.__mcelWorkbench.app.receipts().some(x=>x.intentId==="intent:apply-reviewed-change"&&x.disposition==="completed")')
                    check('real-reviewed-apply',source.read_bytes()==b'reviewed();\n' and other.read_bytes()==b'other();\n'); check('review-receipt',verify('/transaction/apply',b'concurrent();\n',b'reviewed();\n')); check('no-page-errors',not errors)
                finally: browser.close()
        finally: server.shutdown(); thread.join(timeout=5); server.server_close()
    return {'schema':'mcel.code-editor-real-write-acceptance.v1','status':'PASS_ISOLATED_REAL_FILES','checks':checks,'requestPaths':[r['path'] for r in requests],'scope':'canonical-browser-real-editor-endpoints-disposable-workspace','nativeMonaco':'UNVERIFIED','liveGateway':'UNVERIFIED','realAider':'UNVERIFIED','promotionEligible':False}
def main():
    path=ROOT/'runtime/reports/mcel-code-editor-real-write-acceptance/report.json'
    try: report=run()
    except Exception as exc: report={'status':'FAIL_OR_BLOCKED','error':str(exc)}
    path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8'); print('MCEL_CODE_EDITOR_REAL_WRITE',report['status'],report.get('error',''),path)
    return 0 if report['status']=='PASS_ISOLATED_REAL_FILES' else 1
if __name__=='__main__': raise SystemExit(main())
