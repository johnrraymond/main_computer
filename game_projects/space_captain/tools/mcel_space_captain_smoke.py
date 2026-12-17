"""Generate and exercise an actual MCEL Space Captain surface from native smoke evidence."""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, subprocess, sys, time, webbrowser
from pathlib import Path
from game_projects.space_captain.mcel_space_captain_host import ROOT, read_replay, generate, VIS, INSTRUMENTS, INSTRUMENT_SPEC, INSTRUMENT_STYLE

REPORT_ROOT=ROOT/'runtime/reports/space-captain/SC28B-mcel-smoke'
LAB=ROOT/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'

def browser_acceptance(page_path,folder,data,chromium=None):
    from playwright.sync_api import sync_playwright
    checks={};screens=[];errors=[]
    with sync_playwright() as p:
        executable=chromium or shutil.which('chromium')
        browser=p.chromium.launch(timeout=30000,**({'executable_path':str(executable)} if executable else {}))
        try:
            for width,height in [(1600,1000),(1024,768),(430,932)]:
                print('MCEL BROWSER viewport',width,height,flush=True)
                page=browser.new_page(viewport={'width':width,'height':height});page.set_default_timeout(15000);page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_content(page_path.read_text(encoding='utf-8'),wait_until='load',timeout=30000);page.evaluate('Promise.race([window.__scReady,new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                checks[f'{width}.generatedRegions']=page.locator('[data-mcel-region]').count()==5
                checks[f'{width}.mapIdentity']=page.locator('[data-system]').count()==len(data['map']['systems'])
                def check_map_glyphs():
                    return page.evaluate("""()=>{const f=window.__scApp.visual.current(),spec=JSON.parse(document.getElementById('sc-instruments').textContent).mapGlyphs,groups=[...document.querySelectorAll('[data-system-readout]')];return groups.length===f.state.systems.length&&f.state.systems.every(n=>{const g=groups.find(x=>x.dataset.systemReadout===String(n.id));return g&&g.querySelectorAll('[data-map-metric]').length===spec.length&&!g.querySelector('rect,foreignObject')&&spec.every(m=>{const pair=g.querySelector('[data-map-metric="'+m.field+'"]'),value=({fleet:n.fleet,population:n.population,capacity:n.capacity,...n.stock})[m.field];return pair&&pair.querySelector('path')&&pair.querySelector('text').textContent===String(value)&&Number(pair.dataset.value)===value;});});}""")
                checks[f'{width}.mapGlyphValues']=check_map_glyphs()
                checks[f'{width}.mapGlyphLayerNoninteractive']=page.locator('[data-spatial-instruments]').get_attribute('pointer-events')=='none'
                if width==1600:
                    checks['map.unchangedGeometryAndControls']=page.evaluate("""()=>{const d=JSON.parse(document.getElementById('sc-replay').textContent),region=document.createElement('div');document.body.append(region);McelSpaceCaptainVisualization.mount(region,d,()=>{});const old=region.querySelector('svg'),now=document.querySelector('.sc-map-stage svg'),copy=now.cloneNode(true);copy.querySelector('[data-spatial-instruments]').remove();const equal=old.outerHTML===copy.outerHTML&&region.querySelector('.sc-toolbar').outerHTML===document.querySelector('.sc-toolbar').outerHTML;region.remove();return equal;}""")
                    page.screenshot(path=str(folder/'map-glyphs-1600.png'),full_page=True);screens.append('map-glyphs-1600.png')
                checks[f'{width}.actionVocabulary']=set(page.evaluate('McelSpaceCaptainVisualization.actionKinds'))==set(re.findall(r"case'([^']+)'",LAB.read_text(encoding='utf-8').split('function execute(',1)[1].split('function tick(',1)[0]))
                checks[f'{width}.everyFrame']=page.evaluate('''()=>{const d=JSON.parse(document.getElementById('sc-replay').textContent);return Object.values(d.worlds).every(fs=>fs.every(f=>{const x=McelSpaceCaptainVisualization.observations(f,f.state.systems[0].id);return x.activity.length===1+(f.changes||[]).length+(f.captainEvents||[]).length;}));}''')
                page.get_by_role('tab',name='Civilizations',exact=True).click()
                host=page.locator('[data-mcel-instrument-collection]')
                page.wait_for_function("document.querySelector('[data-mcel-instrument-collection]').dataset.instrumentLayout")
                def check_instruments():
                    return page.evaluate("""()=>{const spec=JSON.parse(document.getElementById('sc-instruments').textContent),rows=window.__scApp.app.readState('state:civilizations'),panel=document.querySelector('[data-mcel-instrument-collection] > .mi-content');return spec.metrics.every(m=>{const card=panel.querySelector('[data-instrument="'+m.field+'"]');return card&&Number(card.dataset.scaleMax)>=Math.max(...rows.map(r=>r[m.field]))&&rows.every(r=>{const line=card.querySelector('[data-entity="'+r.id+'"]');return line&&Number(line.dataset.value)===r[m.field]&&line.dataset.delta===(r.hasPrevious?String(r[m.delta]):'');});});}""")
                checks[f'{width}.instrumentValues']=check_instruments()
                checks[f'{width}.instrumentVisible']=host.locator('.mi-card').first.is_visible() and host.locator('.mi-icon').first.is_visible()
                checks[f'{width}.rawFallbackHidden']=not page.locator('[data-collection="surface-node:space-captain.civilization-list"]').is_visible()
                page.screenshot(path=str(folder/f'civilizations-{width}.png'),full_page=True);screens.append(f'civilizations-{width}.png')
                page.get_by_role('button',name='Expand instruments').click()
                wide=page.locator('.mi-wide');wide.wait_for(state='visible')
                page.wait_for_function("document.querySelector('.mi-wide').dataset.instrumentLayout")
                checks[f'{width}.expandedValues']=wide.locator('.mi-card').count()==host.locator('.mi-content').first.locator('.mi-card').count() and wide.locator('.mi-card').first.is_visible()
                checks[f'{width}.expandedNoOverflow']=wide.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2')
                if width==1600:
                    checks['instruments.expandedLayout']=wide.get_attribute('data-instrument-layout')=='expanded'
                    page.screenshot(path=str(folder/'instruments-expanded.png'));screens.append('instruments-expanded.png')
                    page.locator('.mi-dialog').evaluate("e=>e.style.width='560px'")
                    page.wait_for_function("document.querySelector('.mi-wide').dataset.instrumentLayout==='standard'")
                    checks['instruments.standardLayout']=wide.get_attribute('data-instrument-layout')=='standard'
                    page.screenshot(path=str(folder/'instruments-standard.png'));screens.append('instruments-standard.png')
                    page.locator('.mi-dialog').evaluate("e=>e.style.width=''")
                if width==430:checks['instruments.compactLayout']=wide.get_attribute('data-instrument-layout')=='compact'
                page.get_by_role('button',name='Close',exact=True).click()
                page.get_by_label('Committed event',exact=True).select_option(str(len(data['worlds']['control'])-1));page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                checks[f'{width}.mapGlyphUpdated']=check_map_glyphs()
                checks[f'{width}.instrumentUpdated']=check_instruments() and page.evaluate("window.__scApp.app.readState('state:civilizations').every(r=>r.hasPrevious)")
                page.get_by_label('World',exact=True).select_option('captain-fixture');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                page.get_by_label('Committed event',exact=True).select_option('1');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                checks[f'{width}.mapGlyphWorldSwitch']=check_map_glyphs()
                checks[f'{width}.captains']=page.locator('[data-captain]').count()==len(data['worlds']['captain-fixture'][1]['captains'])
                checks[f'{width}.event']=page.locator('.sc-event').inner_text().startswith('Hold position') if data['worlds']['captain-fixture'][1]['event']['order']['k']=='wait' else bool(page.locator('.sc-event').inner_text())
                star=page.locator('[data-system]').first;star.focus();star.press('Enter');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                page.get_by_label('Overlay',exact=True).select_option('routes');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                checks[f'{width}.mapGlyphOverlay']=check_map_glyphs()
                checks[f'{width}.routeOverlay']=page.locator('[data-route]').count()==len(data['worlds']['captain-fixture'][1]['state']['routes'])
                page.get_by_label('Overlay',exact=True).select_option('fleet');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                activity=page.get_by_role('tab',name='Committed activity and consequences',exact=True)
                if activity.count():activity.click()
                checks[f'{width}.vetoVisible']=page.get_by_text('Captain veto',exact=True).is_visible() and 'Captain veto' in page.locator('.sc-event').inner_text()
                # Keep the map and the selected event in view, capture actual rendered browser output.
                page.screenshot(path=str(folder/f'captain-event-{width}.png'),full_page=True);screens.append(f'captain-event-{width}.png')
                checks[f'{width}.noPageOverflow']=page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+2')
                if width==1600:
                    # Paint every observed action type at least once in the real renderer.
                    seen=set()
                    for arm,frames in data['worlds'].items():
                        page.get_by_label('World',exact=True).select_option(arm)
                        for frame in frames:
                            kind=frame['event']['order']['k'] if frame['kind']=='action' else frame['kind']
                            if kind in seen:continue
                            seen.add(kind);page.get_by_label('Committed event',exact=True).select_option(str(frame['step']));page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                            checks['paint.'+kind]=page.locator('[data-system]').count()==len(data['map']['systems']) and bool(page.locator('.sc-event').inner_text())
                    page.get_by_label('World',exact=True).select_option('control');page.get_by_label('Committed event',exact=True).select_option(str(len(data['worlds']['control'])-1));page.get_by_label('Overlay',exact=True).select_option('intelligence');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL hydration timeout")),15000))])')
                    checks['1600.reconOverlay']=page.locator('[data-recon]').count()==sum(len(x) for x in data['worlds']['control'][-1]['state']['reports'].values())
                    page.screenshot(path=str(folder/'intelligence-overlay-1600.png'),full_page=True);screens.append('intelligence-overlay-1600.png')
                page.close()
        finally:browser.close()
    return {'checks':checks,'pageErrors':errors,'screenshots':screens,'status':'PASS' if all(checks.values()) and not errors else 'FAIL'}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--origins',action='store_true',help='Replay an early-game mathematical exploration pilot');p.add_argument('--clocks',type=int,default=16,help='Origins campaign clock steps');p.add_argument('--origins-policy',choices=('math','fixture'),default='math',help='Mathematical development or historical mechanics control');p.add_argument('--source-report',type=Path);p.add_argument('--turns',type=int,default=3);p.add_argument('--engine',choices=('script','fast-3'),default='script');p.add_argument('--chromium',type=Path);p.add_argument('--nanojev-python',type=Path);p.add_argument('--open',action='store_true');p.add_argument('--browser-timeout',type=int,default=180);p.add_argument('--acceptance-worker',type=Path,help=argparse.SUPPRESS);p.add_argument('--play',action='store_true');p.add_argument('--play-test',action='store_true');p.add_argument('--play-test-transport',choices=('direct','bridge'),default='direct',help='Explicit test-only HTTP bridge if direct browser is blocked');p.add_argument('--seed',type=int,default=62028417);p.add_argument('--polity',type=int,choices=(0,1,2),default=0);p.add_argument('--play-turns',type=int,choices=range(1,31),default=30);p.add_argument('--advisers',choices=('script','math','fast-3'));p.add_argument('--adviser-reference',type=Path);p.add_argument('--adviser-timeout',type=int,default=300);a=p.parse_args(argv)
    if a.adviser_timeout<1:p.error('Adviser timeout must be positive')
    if a.clocks<1:p.error('Origins clocks must be positive')
    from game_projects.space_captain.mcel_space_captain_origins_replay import SCHEMAS, read_origins_replay
    origin_source=False
    if a.source_report and a.source_report.is_file():
        origin_source=json.loads(a.source_report.read_text(encoding='utf-8')).get('schema') in SCHEMAS
    if a.origins or origin_source:
        if a.play or a.play_test:p.error('Origins is currently a read-only replay, not live MCEL play')
        from game_projects.space_captain.tools.mcel_space_captain_origins_replay import run, browser_acceptance as origins_acceptance
        if a.acceptance_worker:
            job=a.acceptance_worker;folder=job.parent;data=read_origins_replay(a.source_report);browser=origins_acceptance(folder/'space-captain.html',folder,data,a.chromium);job.write_text(json.dumps(browser,indent=2),encoding='utf-8');return 0
        if not a.run:p.error('Use --run --origins or --run --source-report <origins report.json>')
        if a.engine!='script' or a.advisers not in (None,'math'):p.error('Origins replay supports mathematics only; no neural adviser admission')
        return run(a)
    if a.play or a.play_test:
        from game_projects.space_captain.mcel_space_captain_play import run_play
        return run_play(a)
    if a.acceptance_worker:
        job=a.acceptance_worker; folder=job.parent; data=read_replay(a.source_report); browser=browser_acceptance(folder/'space-captain.html',folder,data,a.chromium);job.write_text(json.dumps(browser,indent=2),encoding='utf-8');return 0
    if not a.run:print('Use --run [--source-report <SC28A report.json>] [--open]');return 0
    folder=REPORT_ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';folder.mkdir(parents=True,exist_ok=False)
    result={'schema':'mcel.space-captain.smoke.v2','status':'RUNNING','productionAdmitted':False,'hostRouteAdopted':False,'playerCommandsEnabled':False,'sourceReport':None}
    def checkpoint():
        (folder/'report.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    checkpoint();print('MCEL SPACE CAPTAIN REPORT',folder/'report.json',flush=True)
    try:
        source=a.source_report
        if source is None:
            proc=subprocess.Popen([str(a.nanojev_python.resolve()) if a.nanojev_python else sys.executable,'-u','-m','tools.nanojev_sc28a_captain_smoke','--run','--turns',str(a.turns),'--engine',a.engine],cwd=ROOT/'nanojev',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
            for line in proc.stdout:
                print(line,end='',flush=True)
                if line.startswith('SC28A REPORT '):source=Path(line.strip()[len('SC28A REPORT '):])
            if proc.wait()!=0 or source is None:raise RuntimeError('Native smoke did not complete')
        source=source.resolve();data=read_replay(source);result['sourceReport']=str(source);result['sourceSHA256']=hashlib.sha256(source.read_bytes()).hexdigest();result['frames']={k:len(v) for k,v in data['worlds'].items()};result['observedActionKinds']=sorted({f['event']['order']['k'] for fs in data['worlds'].values() for f in fs if f['kind']=='action'})
        print('MCEL COMPILE AND GENERATE',flush=True)
        markup,compile_report,plan=generate(data);output=folder/'space-captain.html';output.write_text(markup,encoding='utf-8');(folder/'compile.json').write_text(json.dumps(compile_report,indent=2),encoding='utf-8');(folder/'workspace-plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
        result['semanticFingerprint']=compile_report['semanticFingerprint'];result['workspaceFingerprint']=plan['fingerprint'];result['visualizationSHA256']=hashlib.sha256((ROOT/VIS).read_bytes()).hexdigest();result['nativeLawSHA256']=hashlib.sha256(LAB.read_bytes()).hexdigest();result['instrumentSources']={str(p):hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in (INSTRUMENTS,INSTRUMENT_SPEC,INSTRUMENT_STYLE)};result['status']='GENERATED';checkpoint();print('MCEL SPACE CAPTAIN APP',output,flush=True)
        if a.open:webbrowser.open(output.resolve().as_uri())
        print('MCEL BROWSER ACCEPTANCE',flush=True);job=folder/'browser-acceptance.json';cmd=[sys.executable,'-u','-m','game_projects.space_captain.tools.mcel_space_captain_smoke','--acceptance-worker',str(job),'--source-report',str(source)]
        if a.chromium:cmd.extend(['--chromium',str(a.chromium)])
        try:
            subprocess.run(cmd,cwd=ROOT,timeout=a.browser_timeout,check=True)
            result['browser']=json.loads(job.read_text(encoding='utf-8'));result['status']='SMOKE_COMPLETE' if result['browser']['status']=='PASS' else 'VISUAL_ACCEPTANCE_FAILED'
        except subprocess.TimeoutExpired:result.update(status='VISUAL_ACCEPTANCE_TIMEOUT',error='Browser acceptance exceeded configured timeout; generated application is retained')
    except Exception as exc:result.update(status='BLOCKED',error=f'{type(exc).__name__}: {exc}')
    (folder/'report.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print('MCEL SPACE CAPTAIN',result['status'],folder/'report.json',result.get('error',''),flush=True);return int(result['status']!='SMOKE_COMPLETE')

if __name__=='__main__':raise SystemExit(main())
