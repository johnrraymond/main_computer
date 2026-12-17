"""Origins replay branch of the existing MCEL smoke runner."""
from __future__ import annotations
import hashlib,json,shutil,subprocess,sys,time,webbrowser
from game_projects.space_captain.mcel_space_captain_host import ROOT,generate
from game_projects.space_captain.mcel_space_captain_origins_replay import read_origins_replay
from game_projects.space_captain.mcel_space_captain_play import atomic_json
REPORT_ROOT=ROOT/'runtime/reports/space-captain/SC29C-origins-replay'


def browser_acceptance(page_path,folder,data,chromium=None):
    from playwright.sync_api import sync_playwright
    checks,errors,screens={ },[],[]
    frames=data['worlds']['origins']
    with sync_playwright() as p:
        executable=chromium or shutil.which('chromium')
        browser=p.chromium.launch(timeout=30000,**({'executable_path':str(executable)} if executable else {}))
        try:
            for width,height in [(1600,1000),(1024,768),(430,932)]:
                print('MCEL ORIGINS BROWSER',width,height,flush=True)
                page=browser.new_page(viewport={'width':width,'height':height});page.set_default_timeout(15000);page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_content(page_path.read_text(encoding='utf-8'),wait_until='load',timeout=30000);page.evaluate('window.__scReady')
                def settled():page.evaluate('window.__scApp.settled()')
                def select(step):page.get_by_label('Committed event',exact=True).select_option(str(step));settled()
                def matches():
                    return page.evaluate('''()=>{
                    const f=window.__scApp.visual.current(),p=Number(document.querySelector('[aria-label="Discovery"]').value),k=f.knowledge.find(k=>k.polity===p),restricted=document.querySelector('[aria-label="Fog of war"]').checked,systems=restricted?f.state.systems.map(n=>k.systems.find(x=>x.id===n.id)||{id:n.id}):f.state.systems,captains=restricted?f.captains.filter(c=>c.polity===p):f.captains,fields=[...document.querySelectorAll('[data-metric-toggle]:checked')].map(n=>n.dataset.metricToggle),nodes=[...document.querySelectorAll('[data-system]')],ships=[...document.querySelectorAll('[data-captain]')],glyphs=[...document.querySelectorAll('[data-map-metric]')],expected=systems.flatMap(n=>{const values={fleet:n.fleet,population:n.population,capacity:n.capacity,...(n.stock||{})};return fields.filter(m=>Number.isSafeInteger(values[m])&&values[m]>=0).map(m=>[n.id,m,values[m]]);});
                    const lanes=[...document.querySelectorAll('[data-known-lane]')];return nodes.length===systems.length&&systems.every(n=>nodes.some(g=>g.dataset.system===String(n.id)))&&ships.length===captains.length&&glyphs.length===expected.length&&(!restricted||(lanes.length===k.lanes.length&&lanes.every(l=>l.dataset.knownLane==='true')))&&nodes.every(n=>n.dataset.discovery===(k.systems.find(x=>String(x.id)===n.dataset.system)?.level||'unknown'))&&captains.every(c=>{const g=ships.find(x=>x.dataset.captain===c.id);return g&&JSON.stringify(c.xyz)===g.dataset.nativeXyz&&String(c.fuel)===g.dataset.fuel&&g.dataset.systemId===String(c.systemId??'transit')&&g.dataset.activity===(c.activity?.kind||'idle');})&&expected.every(([id,field,value])=>glyphs.some(m=>Number(m.closest('[data-system-readout]').dataset.systemReadout)===id&&m.dataset.mapMetric===field&&Number(m.dataset.value)===value));
                    }''')
                def view(value):page.get_by_label('Fog of war',exact=True).set_checked(value=='known');settled()
                def metric_panel():
                    if page.locator('[data-origin-readouts]').get_attribute('open') is None:page.locator('[data-origin-readouts] summary').click()
                def all_metrics():metric_panel();page.get_by_role('button',name='All readouts',exact=True).click();settled()
                def clear_metrics():metric_panel();page.get_by_role('button',name='Clear readouts',exact=True).click();settled()
                def screenshot(label):
                    name=f'origins-{label}-{width}.png';page.screenshot(path=str(folder/name),full_page=True);screens.append(name)
                checks[f'{width}.initialNativeFrame']=matches()
                checks[f'{width}.initialClock']=page.locator('[data-origins-clock]').inner_text().startswith('Clock 0 /')
                checks[f'{width}.readOnly']='omniscient observer' in page.locator('body').inner_text() and not page.get_by_role('button',name='Delegate plan',exact=True).count()
                checks[f'{width}.initialTerritory']=page.evaluate("window.__scApp.app.readState('state:civilizations').length===1 && window.__scApp.app.readState('state:civilizations').every(r=>r.id==='0' && r.territory===1)")
                checks[f'{width}.minimalDefault']=page.get_by_label('Fog of war',exact=True).is_checked() and page.get_by_label('Overlay',exact=True).input_value()=='ownership' and page.locator('[data-map-metric]').count()==0 and page.locator('[data-system]').count()==len(frames[0]['state']['systems'])
                screenshot('initial')
                unknown=page.locator('[data-system][data-discovery="unknown"]').first
                unknown_id=unknown.get_attribute('data-system');unknown.click();settled()
                checks[f'{width}.unobservedSelectable']=unknown.get_attribute('aria-label')=='System '+unknown_id and page.evaluate("window.__scApp.app.readState('state:system-detail').some(r=>r.detail.includes('contents unobserved')) && !window.__scApp.app.readState('state:system-detail').some(r=>r.id.startsWith('stock-'))")
                checks[f'{width}.unobservedNoReadouts']=page.locator('[data-system-readout="'+unknown_id+'"]').count()==0
                signal=page.locator('[data-system][data-discovery="signal"]').first
                if signal.count():
                    signal.click();settled()
                    checks[f'{width}.signalNoHiddenType']=signal.get_attribute('aria-label').startswith('Signal ') and page.evaluate("window.__scApp.app.readState('state:system-detail').some(r=>r.title==='Survey required') && !window.__scApp.app.readState('state:system-detail').some(r=>r.id.startsWith('stock-'))")
                if data.get('originsVersion')==2:
                    checks[f'{width}.noInheritedLanes']=not page.locator('[data-known-lane]').count() and page.evaluate("window.__scApp.visual.current().knowledge.every(k=>k.astronomy.length===18&&k.systems.length===1)")
                metric_panel();page.get_by_label('Show Energy on map',exact=True).check();settled()
                checks[f'{width}.energyOnly']=matches() and page.locator('[data-map-metric="energy"]').count()==1
                if width==1600:
                    clear_metrics()
                    for metric in ('Fleet strength','Population','Capacity','Ore','Energy','Food','Parts','Equipment'):
                        control=page.get_by_label('Show '+metric+' on map',exact=True);control.check();settled()
                        checks['toggle.'+metric]=matches() and page.locator('[data-map-metric]').count()==1
                        control.uncheck();settled()
                all_metrics();checks[f'{width}.allKnownOnly']=matches() and page.locator('[data-map-metric]').count()==8
                screenshot('known-readouts');clear_metrics();checks[f'{width}.clearReadouts']=matches() and not page.locator('[data-map-metric]').count()
                page.locator('[data-origin-readouts] summary').click()

                page.get_by_role('button',name='Next clock',exact=True).click();settled()
                checks[f'{width}.nextClock']=page.evaluate('window.__scApp.visual.current().state.origins.clock')==1 and matches()
                page.get_by_role('button',name='Previous clock',exact=True).click();settled()
                checks[f'{width}.previousClock']=page.evaluate('window.__scApp.visual.current().step')==0 and matches()
                page.get_by_role('button',name='Play clocks',exact=True).click();page.wait_for_function('window.__scApp.visual.current().state.origins.clock>=1')
                if page.get_by_role('button',name='Pause clocks',exact=True).count():page.get_by_role('button',name='Pause clocks',exact=True).click()
                settled();checks[f'{width}.autoplay']=matches()
                transit=next((f for f in frames if any(c['systemId'] is None for c in f['captains'])),None)
                if transit:
                    select(transit['step']);checks[f'{width}.transit']=matches() and page.locator('[data-captain-route]').count()==sum(c['systemId'] is None and c['polity']==0 for c in transit['captains'])
                    checks[f'{width}.projection']=page.evaluate('''()=>{const f=window.__scApp.visual.current(),d=JSON.parse(document.getElementById('sc-replay').textContent),extent=Math.max(.1,...d.map.systems.map(n=>Math.max(Math.abs(n.anchor[0]),Math.abs(n.anchor[1]))));return f.captains.filter(c=>c.polity===0).every(c=>{const g=document.querySelector('[data-captain="'+c.id+'"]');return Math.abs(Number(g.dataset.mapX)-(410+c.xyz[0]/d.map.nativeScale/extent*210))<1e-8&&Math.abs(Number(g.dataset.mapY)-(250-c.xyz[1]/d.map.nativeScale/extent*210))<1e-8;});}''');screenshot('transit')
                for p_id in (0,1,2):
                    page.get_by_label('Discovery',exact=True).select_option(str(p_id));settled();checks[f'{width}.knowledge{p_id}']=matches()
                all_metrics();select(len(frames)-1);checks[f'{width}.finalFrame']=matches();checks[f'{width}.finalClock']=page.evaluate('window.__scApp.visual.current().state.origins.clock')==frames[-1]['state']['origins']['clock']
                if any(n['level']=='surveyed' and n.get('owner')==-1 for n in frames[-1]['knowledge'][2]['systems']):checks[f'{width}.partialSurveyReadouts']=matches() and page.evaluate('''()=>{const f=window.__scApp.visual.current(),k=f.knowledge[2],n=k.systems.find(n=>n.level==='surveyed'&&n.owner===-1);if(!n)return false;const g=document.querySelector('[data-system-readout="'+n.id+'"]');return g&&g.querySelector('[data-map-metric="capacity"]')&&!g.querySelector('[data-map-metric="energy"]')&&!g.querySelector('[data-map-metric="fleet"]');}''')
                clear_metrics();select(0);checks[f'{width}.rewindHidesDiscoveries']=matches() and page.locator('[data-system]').count()==len(frames[0]['state']['systems']) and page.locator('[data-system][data-discovery="unknown"]').count()==len(frames[0]['state']['systems'])-len(frames[0]['knowledge'][2]['systems'])
                view('observer');all_metrics();checks[f'{width}.observerRestored']=matches() and page.locator('[data-system]').count()==18 and page.locator('[data-map-metric]').count()==144
                checks[f'{width}.observerPanels']=page.evaluate("window.__scApp.app.readState('state:civilizations').length===3 && document.querySelector('.sc-event').textContent.startsWith('Observer journal:')")
                checks[f'{width}.observerEventLabels']=page.locator('[aria-label=\"Committed event\"] option').nth(1).inner_text()!='1 · Transition'
                view('known');checks[f'{width}.fogPreservesMetrics']=matches() and page.locator('[data-metric-toggle]:checked').count()==8
                checks[f'{width}.knownPanels']=page.evaluate("window.__scApp.app.readState('state:civilizations').length===1 && window.__scApp.app.readState('state:civilizations')[0].id==='2' && document.querySelector('.sc-event').textContent.startsWith('Known activity:') && [...document.querySelectorAll('[aria-label=\"Committed event\"] option')].every((o,i)=>o.textContent===i+' · Transition')")
                clear_metrics();select(len(frames)-1);checks[f'{width}.minimalRestored']=matches() and not page.locator('[data-map-metric]').count()
                page.get_by_role('tab',name='Civilizations',exact=True).click();settled();checks[f'{width}.instruments']=page.locator('[data-mcel-instrument-collection] .mi-card').count()>0
                checks[f'{width}.noOverflow']=page.evaluate('document.documentElement.scrollWidth<=innerWidth+2');screenshot('final')
                if width==1600:
                    # Exercise actual animation controls, not synthetic screenshots.
                    clear_metrics();select(0);page.get_by_label('Discovery',exact=True).select_option('0');settled()
                    page.get_by_label('Animation speed',exact=True).select_option('0.5')
                    departure=next(f for f in frames if f['kind']=='captain-command' and f['event']['polity']==0 and f['event']['action']['kind']=='travel')
                    select(departure['step']-1);page.get_by_role('button',name='Next',exact=True).click();settled()
                    checks['animation.departure']=page.locator('[data-action-animation] [data-effect="depart"]').count()>0
                    checks['animation.nonInteractive']=page.locator('[data-action-animation]').get_attribute('pointer-events')=='none'
                    notices=page.locator('[data-action-notification]')
                    checks['notification.defaultEnabled']=page.get_by_label('Floating action text',exact=True).is_checked()
                    checks['notification.departureAndFuel']=notices.count()==2 and any(t.startswith(('Departing for Signal ','Departing for System ')) for t in notices.all_text_contents()) and ('−'+str(departure['event']['action']['fuel'])+' Fuel') in notices.all_text_contents()
                    checks['notification.spatialAnchor']=page.evaluate("""()=>{const f=window.__scApp.visual.current(),g=document.querySelector('[data-action-notification=depart]'),n=document.querySelector('[data-system="'+f.event.fromSystem+'"] circle');return Number(g.dataset.anchorSystem)===f.event.fromSystem&&Number(g.dataset.anchorX)===Number(n.getAttribute('cx'))&&Number(g.dataset.anchorY)===Number(n.getAttribute('cy'));}""")
                    checks['notification.risingFade']=page.evaluate("""()=>{const g=document.querySelector('[data-action-notification] > g'),frames=g.getAnimations()[0].effect.getKeyframes();return frames[0].transform==='translateY(0px)'&&frames.at(-1).transform==='translateY(-34px)'&&Number(frames.at(-1).opacity)===0;}""")
                    checks['notification.nonInteractive']=page.locator('[data-action-notifications]').get_attribute('pointer-events')=='none'
                    page.wait_for_timeout(250);screenshot('floating-action')
                    page.get_by_label('Floating action text',exact=True).uncheck()
                    checks['notification.independentToggle']=not notices.count() and page.locator('[data-action-animation] [data-effect="depart"]').count()>0
                    page.get_by_label('Floating action text',exact=True).check()
                    rival=next(f for f in frames if f['kind']=='captain-command' and f['event']['polity']!=0 and f['event']['action']['kind']=='travel')
                    select(rival['step']-1);page.get_by_role('button',name='Next',exact=True).click();settled()
                    checks['animation.hiddenRival']=page.locator('[data-action-animation]').count()==0 and page.locator('[data-animation-status]').inner_text()=='Unobserved activity'
                    checks['notification.hiddenRival']=not notices.count()
                    checks['fog.hiddenRivalJournal']=page.evaluate("window.__scApp.app.readState('state:activity').length===1 && window.__scApp.app.readState('state:activity')[0].title==='No observed activity'")
                    rival_step=page.evaluate('window.__scApp.visual.current().step');view('observer');select(rival_step-1);page.get_by_role('button',name='Next',exact=True).click();settled()
                    checks['fog.revealedRival']=page.locator('[data-action-animation]').count()>0 and notices.count()>0 and page.locator('.sc-event').inner_text().startswith('Observer journal:')
                    view('known');checks['fog.clearsRevealedEffects']=not notices.count() and not page.locator('[data-action-animation]').count() and matches()
                    travel=next((f for f in frames if f['kind']=='origins-clock' and any(c['polity']==0 and c['xyz']!=frames[f['step']-1]['captains'][0]['xyz'] for c in f['captains'])),None)
                    if travel:
                        select(travel['step']-1);page.get_by_role('button',name='Next',exact=True).click()
                        page.wait_for_selector('[data-captain="captain-0"][data-motion-from]')
                        checks['animation.nativeMotion']=page.evaluate('''()=>{const g=document.querySelector('[data-captain="captain-0"]'),a=JSON.parse(g.dataset.motionFrom),b=JSON.parse(g.dataset.motionTo);return a.some((v,i)=>v!==b[i])&&g.getAnimations().length>0&&g.getAnimations()[0].effect.getKeyframes()[0].transform!==g.getAnimations()[0].effect.getKeyframes().at(-1).transform;}''')
                        page.wait_for_timeout(220);screenshot('animated-travel')
                        if any(a['polity']==0 and a['kind']=='travel' for a in travel['completedActivities']):checks['animation.arrival']=page.locator('[data-effect="arrive"]').count()>0
                    select(0);checks['animation.seekCancels']=page.locator('[data-action-animation]').count()==0 and page.locator('[data-motion-from]').count()==0
                    checks['notification.seekCancels']=not notices.count()
                    survey=next((f for f in frames if any(d['polity']==0 and d['level']=='surveyed' for d in f['discoveries'])),None)
                    if survey:
                        select(survey['step']-1);page.get_by_role('button',name='Next',exact=True).click();checks['animation.survey']=page.locator('[data-effect="survey"]').count()>0 and page.locator('[data-effect="surveyed"]').count()>0;screenshot('animated-survey')
                    if survey:
                        checks['notification.surveyNoInventedGains']=notices.all_text_contents()==['Survey complete']
                    for action,label in [('claim','System claimed'),('colonize','Colony established'),('load-expedition','Colony expedition loaded')]:
                        event=next((f for f in frames if f['kind']=='captain-command' and f['event']['polity']==0 and f['event']['action']['kind']==action),None)
                        if event:
                            select(event['step']-1);page.get_by_role('button',name='Next',exact=True).click();settled()
                            checks['frontier.'+action]=label in notices.all_text_contents() and matches()
                            if action=='claim':checks['frontier.claimNotColony']=page.locator('[data-system="'+str(event['event']['action']['target'])+'"] [data-claim-marker]').count()==1
                            if action=='colonize':checks['frontier.colony']=page.locator('[data-system="'+str(event['event']['action']['target'])+'"]').get_attribute('data-territory')=='Colonized'
                            screenshot(action)
                    tick=next(f for f in frames if f['kind']=='tick')
                    select(tick['step']-1);page.get_by_role('button',name='Next',exact=True).click()
                    checks['notification.realDeltas']=page.evaluate("""()=>{const fs=JSON.parse(document.getElementById('sc-replay').textContent).worlds.origins,f=window.__scApp.visual.current(),old=fs[f.step-1],expected=[];for(const n of f.knowledge[0].systems.filter(n=>n.owner===0)){const b=old.knowledge[0].systems.find(x=>x.id===n.id);for(const key of ['fleet','population','capacity','ore','energy','food','parts','equipment']){const x=n[key]??n.stock?.[key],y=b[key]??b.stock?.[key];if(Number.isFinite(x)&&Number.isFinite(y)&&x!==y)expected.push([n.id,(x>y?'+':'−')+Math.abs(x-y)+' '+key[0].toUpperCase()+key.slice(1)]);}}const got=[...document.querySelectorAll('[data-action-notification=delta]')].flatMap(g=>g.textContent.split(' · ').map(t=>[Number(g.dataset.anchorSystem),t]));return expected.length>0&&JSON.stringify(expected.map(x=>JSON.stringify(x)).sort())===JSON.stringify(got.map(x=>JSON.stringify(x)).sort());}""")
                    select(0);view('observer');page.emulate_media(reduced_motion='reduce');page.get_by_label('Animation speed',exact=True).select_option('4')
                    checks['notification.observerCoverage']=page.evaluate("""()=>{const fs=JSON.parse(document.getElementById('sc-replay').textContent).worlds.origins;return fs.slice(1).every((f,i)=>!McelSpaceCaptainVisualization.animationEffects(f,fs[i]).length||McelSpaceCaptainVisualization.actionNotifications(f,fs[i]).length>0);}""")
                    page.get_by_label('Floating action text',exact=True).uncheck();page.get_by_role('button',name='Next',exact=True).click();checks['notification.disabledNext']=not notices.count();select(0);page.get_by_label('Floating action text',exact=True).check()
                    page.evaluate('''()=>{window.__played=[];document.querySelector('.sc-map').addEventListener('sc-map-refresh',()=>{window.__played.push(window.__scApp.visual.current().step);});}''')
                    page.get_by_role('button',name='Play clocks',exact=True).click()
                    page.wait_for_function('window.__scApp.visual.current().step=== '+str(len(frames)-1),timeout=max(60000,len(frames)*150))
                    page.wait_for_function("document.querySelector('[data-origins-clock-controls] button:nth-child(2)').textContent==='Play clocks'")
                    checks['animation.everyReceiptInOrder']=page.evaluate('window.__played')==list(range(1,len(frames)))
                    checks['animation.endClean']=page.locator('[data-action-animation]').count()==0 and matches()
                    checks['notification.endClean']=not notices.count()
                    checks['animation.allObservedEffects']=page.evaluate('''()=>{const fs=JSON.parse(document.getElementById('sc-replay').textContent).worlds.origins;return fs.slice(1).every((f,i)=>McelSpaceCaptainVisualization.animationEffects(f,fs[i]).length>0||f.kind==='origins-clock'&&!f.completedActivities.length&&!f.discoveries.length&&f.captains.every((c,j)=>c.xyz.every((x,k)=>x===fs[i].captains[j].xyz[k])&&fs[i].captains[j].activity?.kind!=='survey'));}''')
                    page.emulate_media(reduced_motion='no-preference');view('known');all_metrics()
                    for f in frames:
                        select(f['step'])
                        if not matches():checks['allFrames']=False;break
                    else:checks['allFrames']=True
                page.close()
        finally:browser.close()
    return dict(status='PASS' if checks and all(checks.values()) and not errors else 'FAIL',checks=checks,pageErrors=errors,screenshots=screens)


def run(args):
    from game_projects.space_captain.tools.mcel_space_captain_origins_math import pilot
    from game_projects.space_captain.tools.mcel_space_captain_origins_intelligence import run as intelligent_campaign
    folder=REPORT_ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';folder.mkdir(parents=True)
    result=dict(schema='mcel.space-captain.origins-replay.v1',status='RUNNING',productionAdmitted=False,playerCommandsEnabled=False,earlyIntelligenceQualified=False)
    print('MCEL ORIGINS REPLAY REPORT',folder/'report.json',flush=True);atomic_json(folder/'report.json',result)
    try:
        source=args.source_report
        if source is None:
            native_folder=folder/'native';native_folder.mkdir()
            if getattr(args,'origins_policy','math')=='fixture':pilot(native_folder,args.seed,args.clocks,settlement=True)
            else:intelligent_campaign(native_folder,args.seed,args.clocks)
            source=native_folder/'report.json'
        source=source.resolve();data=read_origins_replay(source)
        result.update(sourceReport=str(source),sourceSHA256=hashlib.sha256(source.read_bytes()).hexdigest(),frames=len(data['worlds']['origins']),nativeReplayVerified=data['replayVerified'],sourceMode=data['sourceMode'],activeTechniques=data['activeTechniques'])
        markup,compiled,plan=generate(data);output=folder/'space-captain.html';output.write_text(markup,encoding='utf-8');atomic_json(folder/'compile.json',compiled);atomic_json(folder/'workspace-plan.json',plan)
        result.update(status='GENERATED',semanticFingerprint=compiled['semanticFingerprint'],workspaceFingerprint=plan['fingerprint']);atomic_json(folder/'report.json',result);print('MCEL SPACE CAPTAIN APP',output,flush=True)
        if args.open:webbrowser.open(output.resolve().as_uri())
        job=folder/'browser-acceptance.json';cmd=[sys.executable,'-u','-m','game_projects.space_captain.tools.mcel_space_captain_smoke','--acceptance-worker',str(job),'--source-report',str(source)]
        if args.chromium:cmd.extend(['--chromium',str(args.chromium)])
        subprocess.run(cmd,cwd=ROOT,timeout=args.browser_timeout,check=True)
        result['browser']=json.loads(job.read_text(encoding='utf-8'));result['status']='ORIGINS_REPLAY_COMPLETE' if result['browser']['status']=='PASS' else 'VISUAL_ACCEPTANCE_FAILED'
    except subprocess.TimeoutExpired:result.update(status='VISUAL_ACCEPTANCE_TIMEOUT',error='Browser acceptance timed out; generated replay retained')
    except Exception as e:result.update(status='BLOCKED',error=f'{type(e).__name__}: {e}')
    atomic_json(folder/'report.json',result);print('MCEL SPACE CAPTAIN',result['status'],folder/'report.json',result.get('error',''),flush=True)
    return int(result['status']!='ORIGINS_REPLAY_COMPLETE')
