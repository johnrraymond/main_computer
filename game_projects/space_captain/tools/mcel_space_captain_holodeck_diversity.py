"""SC29J7D4: ten distinct generated 3D encounters, no pacing delays.

Use the production host and Holodeck controls; the sample selects the family
on the server side and never changes the live universe. Real WebGL required.
"""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
from threading import Thread
import traceback
from time import perf_counter
from game_projects.space_captain.tools import mcel_space_captain_holodeck_acceptance as q
from game_projects.space_captain.mcel_space_captain_diversity import SAMPLE


def run_sample(browser, folder, seed, report):
    for alliance in (False, True):
        native=q.Native(q.AUTHORITY) if alliance else q.Native()
        host=thread=page=None; errors=[]
        cases=('alliance',) if alliance else SAMPLE[:-1]
        try:
            directory=folder / ('alliance' if alliance else 'ordinary'); directory.mkdir()
            surface=q.load_surface()
            session=q.Session(native,directory,seed,'focal-ai',0,16,surface.project,surface.changed,q.atomic_json)
            host=q.Host(session,q.generate,q.safe_json)
            thread=Thread(target=host.server.serve_forever,daemon=True); thread.start()
            page=browser.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(15000)
            page.on('pageerror',lambda e:errors.append(str(e)))
            response=page.goto(host.url,wait_until='domcontentloaded');q.require(response and response.ok,'Hosted game did not load')
            page.evaluate('window.__scQuestionReady');page.locator('[data-sc-revision]').wait_for()
            target=session.views[0]['arrivalEncounter']['target'] if alliance else 11
            q.act(session,'travel',target,page)
            previous=None
            for name in cases:
                start=perf_counter(); print('SC29J7D4',name,'START',flush=True)
                case=directory/name;case.mkdir()
                family=None if name in ('rescue','alliance') else name
                session.diversity_family=family
                result=q.run_rehearsal(page,session,case,'alliance' if alliance else 'ordinary-flight','complete',regenerate=previous is not None,previous=previous,family=family)
                result.update(sample=name,elapsedSeconds=round(perf_counter()-start,3))
                q.require(not errors,'Browser errors: '+str(errors))
                report['scenarios'].append(result);previous=result
                q.atomic_json(folder/'report.json',report)
                print('SC29J7D4',name,'PASS',len(result['actions']),'actions',result['walkSteps'],'walk steps',result['elapsedSeconds'],'s',flush=True)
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
    p.add_argument('--headed',action='store_true')
    p.add_argument('--chromium',type=Path);p.add_argument('--channel',choices=('chrome','msedge'))
    args=p.parse_args(argv)
    if args.chromium and args.channel:p.error('Choose either --chromium or --channel')
    folder=q.ROOT/'runtime/reports/space-captain/SC29J7D4-holodeck-diversity'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');folder.mkdir(parents=True)
    report=dict(schema='sc29j7d4.holodeck-diversity.v1',status='RUNNING',seed=62028417,requested=list(SAMPLE),scenarios=[],realWebGLQualified=False,artReviewed=False,error=None)
    q.atomic_json(folder/'report.json',report);print('SC29J7D4 REPORT',folder/'report.json',flush=True);start=perf_counter()
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            exe=args.chromium or (shutil.which('chromium') if not args.channel else None)
            opts={'executable_path':str(exe)} if exe else {'channel':args.channel} if args.channel else {}
            browser=pw.chromium.launch(headless=not args.headed,**opts)
            try:run_sample(browser,folder,report['seed'],report)
            finally:browser.close()
    except Exception:report['error']=traceback.format_exc();print(report['error'],flush=True)
    rows=report['scenarios'];report['distinctFamilies']=len({r['sample'] for r in rows});report['distinctActionSequences']=len({tuple(r['actions']) for r in rows})
    passed=not report['error'] and [r['sample'] for r in rows]==list(SAMPLE) and report['distinctActionSequences']==len(SAMPLE) and all(r['realWebGL'] and r['campaignUnchanged'] and r['result']=='complete' for r in rows)
    report.update(status='PASS' if passed else 'FAIL',realWebGLQualified=bool(passed),elapsedSeconds=round(perf_counter()-start,3))
    q.atomic_json(folder/'report.json',report);print('SC29J7D4',report['status'],'distinct families',report['distinctFamilies'],'distinct action sequences',report['distinctActionSequences'],flush=True)
    return 0 if passed else 1

if __name__=='__main__':raise SystemExit(main())
