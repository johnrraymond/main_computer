"""SC29J7D5: generate ten compound encounters through the real Holodeck UI."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
from threading import Thread
from time import perf_counter
import traceback
from game_projects.space_captain.tools import mcel_space_captain_holodeck_acceptance as q


def run_sample(browser, folder, seed, report, count):
    native=q.Native();host=thread=page=None;errors=[]
    try:
        surface=q.load_surface()
        session=q.Session(native,folder,seed,'focal-ai',0,16,surface.project,surface.changed,q.atomic_json)
        session.compound_sample=True
        host=q.Host(session,q.generate,q.safe_json)
        thread=Thread(target=host.server.serve_forever,daemon=True);thread.start()
        page=browser.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(30000)
        page.on('pageerror',lambda e:errors.append(str(e)))
        response=page.goto(host.url,wait_until='domcontentloaded');q.require(response and response.ok,'Hosted game did not load')
        page.evaluate('window.__scQuestionReady');page.locator('[data-sc-revision]').wait_for()
        q.act(session,'travel',11,page)
        previous=None
        for i in range(count):
            start=perf_counter();print('SC29J7D5',i+1,'START',flush=True)
            case=folder/f'case-{i+1:02d}';case.mkdir()
            result=q.run_rehearsal(page,session,case,'ordinary-flight','complete',regenerate=previous is not None,previous=previous,compound=True)
            comp=result['composition'];q.require(comp['successfulPaths']>0 and comp['failedPaths']>0,'Missing viable or failed trajectory')
            q.require(len(comp['viableFirstActions'])>=2,'No alternate viable opening')
            q.require(len(result['actions'])>=7,'Incomplete compound execution')
            q.require(not errors,'Browser errors: '+str(errors))
            q.require(result['family'] not in {x['family'] for x in report['scenarios']},'Repeated composition')
            result.update(elapsedSeconds=round(perf_counter()-start,3));report['scenarios'].append(result);previous=result
            q.atomic_json(folder/'report.json',report)
            print('SC29J7D5',i+1,result['family'],'PASS',len(result['actions']),'actions',result['walkSteps'],'walk steps',comp['decisionStates'],'states',result['elapsedSeconds'],'s',flush=True)
        page.get_by_role('dialog',name='Holodeck').get_by_role('button',name='Close',exact=True).click()
        q.require(not page.locator('.sc-encounter-3d').count(),'Encounter not disposed')
    finally:
        try:
            if page is not None:page.close()
        finally:
            try:
                if thread is not None:host.server.shutdown();host.server.server_close();thread.join(timeout=3)
                elif host is not None:host.server.server_close()
            finally:native.close()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--headed',action='store_true');p.add_argument('--count',type=int,default=10,choices=range(1,29),metavar='1..28')
    p.add_argument('--seed',type=int,default=62028417)
    p.add_argument('--chromium',type=Path);p.add_argument('--channel',choices=('chrome','msedge'))
    args=p.parse_args(argv)
    if args.chromium and args.channel:p.error('Choose either --chromium or --channel')
    folder=q.ROOT/'runtime/reports/space-captain/SC29J7D5-holodeck-compound'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');folder.mkdir(parents=True)
    report=dict(schema='sc29j7d5.holodeck-compound.v1',status='RUNNING',seed=args.seed,requested=args.count,scenarios=[],realWebGLQualified=False,artReviewed=False,error=None)
    q.atomic_json(folder/'report.json',report);print('SC29J7D5 REPORT',folder/'report.json',flush=True);start=perf_counter()
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe=args.chromium or (shutil.which('chromium') if not args.channel else None)
            opts={'executable_path':str(exe)} if exe else {'channel':args.channel} if args.channel else {}
            browser=pw.chromium.launch(headless=not args.headed,**opts)
            try:run_sample(browser,folder,args.seed,report,args.count)
            finally:browser.close()
    except Exception:report['error']=traceback.format_exc();print(report['error'],flush=True)
    rows=report['scenarios'];report['distinctCompositions']=len({r['family'] for r in rows});report['decisionStates']=sum(r['composition']['decisionStates'] for r in rows)
    report['crossLinkedCompositions']=sum(bool(r['composition']['crossDependencies']) for r in rows)
    passed=not report['error'] and len(rows)==args.count==report['distinctCompositions'] and all(r['realWebGL'] and r['campaignUnchanged'] and r['result']=='complete' for r in rows)
    report.update(status='PASS' if passed else 'FAIL',realWebGLQualified=bool(passed),elapsedSeconds=round(perf_counter()-start,3))
    q.atomic_json(folder/'report.json',report);print('SC29J7D5',report['status'],'distinct compounds',report['distinctCompositions'],'states',report['decisionStates'],'cross-linked',report['crossLinkedCompositions'],flush=True)
    return 0 if passed else 1

if __name__=='__main__':raise SystemExit(main())
