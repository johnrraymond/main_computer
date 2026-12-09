"""MCA12G: read-only static and isolated browser conformity audit."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import uuid
from collections import Counter
from tools import mcel_mount_inventory, mcel_mount_acceptance

ROOT = Path(__file__).resolve().parents[1]
# Invocation adapters, not a second registry: membership is reconciled with MCA12A.
ADAPTERS = {
    'calculator': ('mcel-expanded-root', (), {'promoted': True}, 'operational'),
    'chat-console': ('chat-console-app', (), {'promoted': True}, 'native'),
    'code-editor': ('mcel-workbench', ('code-editor',), {'promoted': True}, 'operational'),
    'document': ('mcel-workbench', (), {}, 'operational'),
    'email': ('mcel-workbench', (), {}, 'operational'),
    'file-explorer': ('mcel-workbench', ('file-manager',), {'promoted': True}, 'operational'),
    'onlyoffice': ('mcel-onlyoffice-root', (), {}, 'operational'),
    'revision-control': ('mcel-workbench', (), {}, 'operational'),
    'slh': ('mcel-workbench', (), {}, 'operational'),
    'task-manager': ('mcel-workbench', ('task-manager',), {'promoted': True}, 'operational'),
    'terminal': ('mcel-workbench', (), {}, 'operational'),
    'wallet': ('mcel-workbench', (), {}, 'operational'),
    'web-studio': ('mcel-workbench', (), {}, 'operational'),
    'worker': ('mcel-workbench', (), {'canonical': True}, 'operational'),
}
SNAPSHOT = '''rootId=>{
 const root=document.getElementById(rootId),ctl=window.McelUnifiedPresentationController;
 if(!root)return null;
 const owner=ctl?.inspect(root),report=ctl?.operationalReport(root),mount=window.McelSemanticOperationalRuntime?.inspectMount(root);
 const diag=window.McelMountSelfTests?.snapshot(root);
 return {mount:mount||null,owner:owner?.appId||null,presentation:report?.status||null,
   diagnostic:diag?.checks?.[0]?.status||null,diagnosticDetails:diag?.checks?.[0]?.diagnostics||[],
   marker:root.getAttribute('data-mcel-semantic-operational'),form:root.hasAttribute('data-mcel-form-profile'),
   chrome:root.hasAttribute('data-mcel-semantic-chrome'),mouse:root.hasAttribute('data-mcel-mouse-buffer'),
   nativeReady:document.body.dataset.mcelChatReady==='true'};
}'''


def adapter_problems(inventory):
    ids={r['appId'] for r in inventory['applications'] if r['classification']=='semantic'}
    return ([f'Missing adapter: {app}' for app in sorted(ids-ADAPTERS.keys())]+
            [f'Unexpected adapter: {app}' for app in sorted(ADAPTERS.keys()-ids)])


def deviations(app, kind, before, cached, after):
    if before is None: return ['ROOT_MISSING']
    result=[]
    if kind=='operational' and (not before['mount'] or before['mount']['appId']!=app or before['mount']['status']!='mounted' or before['marker']!=app): result.append('OPERATIONAL_OWNER_MISSING_OR_WRONG')
    if kind=='native' and not before['nativeReady']: result.append('NATIVE_LAYOUT_NOT_READY')
    if before['owner']!=app or before['presentation']!='applied': result.append('PRESENTATION_OWNER_MISSING_OR_WRONG')
    if before['diagnostic']!='pass': result.append('PRESENTATION_SELFTEST_NOT_PASS')
    if not (before['form'] and before['chrome']): result.append('FORM_OR_CHROME_MISSING')
    if cached is None or any(cached[k]!=before[k] for k in ('mount','owner','presentation','marker','nativeReady')): result.append('PERSISTED_EXIT_OWNERSHIP_NOT_PRESERVED')
    if after is None: result.append('EXIT_ROOT_UNOBSERVABLE')
    else:
        if kind=='operational' and (after['mount'] is not None or after['marker'] is not None): result.append('OPERATIONAL_OWNER_SURVIVES_EXIT')
        if any(after[k] is not None for k in ('owner','presentation','diagnostic')) or any(after[k] for k in ('form','chrome','mouse')): result.append('PRESENTATION_RESOURCES_SURVIVE_EXIT')
    return result


def probe(browser,row,repo):
    app=row['appId']; root,args,kwargs,kind=ADAPTERS[app]; host,=row['canonicalHosts']
    module=importlib.import_module(host['path'].removesuffix('.py').replace('/','.'))
    html=getattr(module,host['renderer'])(*args,repo=repo,**kwargs)
    def scenario(persisted):
        context=browser.new_context(viewport={'width':1280,'height':800},offline=True)
        errors=[]
        try:
            context.route('**/*',lambda route:route.abort())
            page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)[:500]))
            page.evaluate('''()=>{
              for(const name of ['localStorage','sessionStorage']){const mem=new Map();Object.defineProperty(window,name,{configurable:true,value:{getItem:k=>mem.get(k)??null,setItem:(k,v)=>mem.set(k,String(v)),removeItem:k=>mem.delete(k),clear:()=>mem.clear()}})}
              window.fetch=async()=>new Response(JSON.stringify({ok:false,error:{code:'MCA12G_OFFLINE'}}),{status:503,headers:{'Content-Type':'application/json'}});
            }''')
            page.set_content(html,wait_until='domcontentloaded',timeout=45000)
            page.wait_for_timeout(300)
            before=page.evaluate(SNAPSHOT,root)
            cached=before
            if persisted:
                page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}))")
                cached=page.evaluate(SNAPSHOT,root)
                page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
            page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:false}))")
            after=page.evaluate(SNAPSHOT,root)
            return {'before':before,'persistedExit':cached if persisted else None,'nonpersistedExit':after,'pageErrors':errors,
                    'deviations':deviations(app,kind,before,cached,after)}
        finally:context.close()
    direct=scenario(False); cached=scenario(True)
    return {'kind':kind,'rootId':root,'directExit':direct,'persistedThenExit':cached,
            'deviations':sorted(set(direct['deviations']+cached['deviations']))}


def run(repo=ROOT,static_only=False):
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    out=repo/'runtime/reports/mcel_application_conformity'/stamp
    out.mkdir(parents=True,exist_ok=False)
    report={'schema':'mcel.application-conformity.v1','status':'AUDIT_INCOMPLETE','staticProblems':[],'applications':[],
            'limits':['Generated canonical host HTML in isolated offline Chromium; separate ordinary and persisted-then-ordinary synthetic pagehide scenarios, not actual BFCache or shell navigation.',
                      'Native Chat Console presentation release only; native domain/layout teardown not certified.',
                      'Offline service errors are recorded but do not by themselves establish infrastructure defects.',
                      'Navigation candidates are lexical source evidence, not proof of active ownership. Nonsemantic hosts are not certified.',
                      'No live service, pointer performance, resource-count or installed-product certification. No production source modifications.']}
    def save():
        tmp=out/'report.tmp';tmp.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');tmp.replace(out/'report.json')
    save();print('MCA12G BEGIN report='+str(out/'report.json'),flush=True)
    try:
        inv=mcel_mount_inventory.inventory(repo)
        (out/'inventory.json').write_text(json.dumps(inv,indent=2)+'\n',encoding='utf-8')
        report['staticProblems']=mcel_mount_acceptance.inventory_problems(inv)+adapter_problems(inv)
        report['aliases']=inv['aliases'];report['navigationCandidates']=inv['navigationCandidates'];report['sourceSha256']=inv['sourceSha256']
        for row in inv['applications']:
            report['applications'].append({**row,'status':'NOT_TESTED' if row['classification']=='semantic' else 'NOT_TESTED_NON_SEMANTIC','evidence':None})
        save()
        if not report['staticProblems'] and not static_only:
            from playwright.sync_api import sync_playwright
            from tools.mcel_phase2b_browser import launch_semantic_browser
            with sync_playwright() as pw:
                browser,source=launch_semantic_browser(pw);report['browser']=source
                try:
                    for row in report['applications']:
                        if row['classification']!='semantic':continue
                        try:
                            e=row['evidence']=probe(browser,row,repo)
                            row['status']='DEVIATION' if e['deviations'] else 'PASS_ISOLATED_MOUNT_EXIT'
                        except Exception as exc:
                            row['status']='NOT_CERTIFIED';row['probeError']=f'{type(exc).__name__}: {exc}'
                        print('MCA12G',row['appId'],row['status'],(row['evidence'] or {}).get('deviations',row.get('probeError','')),flush=True);save()
                finally:browser.close()
        statuses={r['status'] for r in report['applications'] if r['classification']=='semantic'}
        if not report['staticProblems']:
            if static_only:report['status']='STATIC_ONLY_NO_RUNTIME_CERTIFICATION'
            elif statuses=={'PASS_ISOLATED_MOUNT_EXIT'}:report['status']='PASS_SCOPED_APPLICATION_CONFORMITY'
            elif statuses<={'PASS_ISOLATED_MOUNT_EXIT','DEVIATION'} and 'DEVIATION' in statuses:report['status']='AUDIT_COMPLETE_WITH_DEVIATIONS'
    except Exception as exc:report['staticProblems'].append(f'{type(exc).__name__}: {exc}')
    for row in report['applications']:
        row['nextAction']={'DEVIATION':'Investigate observed deviations before targeted change','PASS_ISOLATED_MOUNT_EXIT':'Retain observed mount/exit path; verify navigation and domain behavior separately','NOT_TESTED_NON_SEMANTIC':'Separate legacy or shell host assessment','NOT_CERTIFIED':'Resolve missing or failed evidence','NOT_TESTED':'Run browser audit'}[row['status']]
    report['counts']=dict(Counter(r['status'] for r in report['applications']));save()
    print('MCA12G',report['status'],report['counts'],'report='+str(out/'report.json'),flush=True);return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--static-only',action='store_true');args=parser.parse_args(argv)
    return int(run(static_only=args.static_only)['status'] not in ('PASS_SCOPED_APPLICATION_CONFORMITY','STATIC_ONLY_NO_RUNTIME_CERTIFICATION'))

if __name__=='__main__':raise SystemExit(main())
