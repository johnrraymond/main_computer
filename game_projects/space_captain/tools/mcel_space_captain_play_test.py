"""Functional tests drive the actual live browser command surface on a disposable world."""
from __future__ import annotations
import json
import shutil
import time
from game_projects.space_captain.mcel_space_captain_play import Session, Host

def functional(folder,chromium=None,*,transport="direct"):
    from playwright.sync_api import sync_playwright
    folder.mkdir(parents=True,exist_ok=False)
    checks={};errors=[];screens=[];session=Session(folder/'world',turns=3);host=None
    try:
        host=Host(session)
        with sync_playwright() as p:
            exe=chromium or shutil.which('chromium')
            browser=p.chromium.launch(timeout=30000,**({'executable_path':str(exe)} if exe else {}))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(15000);page.on('pageerror',lambda e:errors.append(str(e)))
                if transport=='bridge':
                    # Test-only transport for environments where browser navigation is disabled.
                    # The request still reaches the real HTTP host, with its real authorization.
                    from urllib.request import Request,urlopen
                    from urllib.error import HTTPError
                    def bridge(source,path,options):
                        if path not in ('/api/state','/api/order'):raise ValueError('Unexpected endpoint')
                        headers=dict(options.get('headers',{}));headers['Origin']=host.url.rstrip('/')
                        req=Request(host.url.rstrip('/')+path,data=options.get('body','').encode() if options.get('method')=='POST' else None,headers=headers,method=options.get('method','GET'))
                        try:
                            with urlopen(req,timeout=30) as r:return {'status':r.status,'body':r.read().decode()}
                        except HTTPError as e:return {'status':e.code,'body':e.read().decode()}
                    page.expose_binding('__playTestHTTP',bridge)
                    shim='<script>window.fetch=async(path,options={})=>{const r=await window.__playTestHTTP(path,options);return {ok:r.status>=200&&r.status<300,json:async()=>JSON.parse(r.body)};};</script>'
                    def navigate():
                        page.goto('about:blank');page.set_content(host.html.decode().replace('<head>','<head>'+shim,1),wait_until='load',timeout=30000)
                else:
                    def navigate():page.goto(host.url,wait_until='load',timeout=30000)
                def ready():page.evaluate('Promise.race([window.__scPlayReady,new Promise((_,reject)=>setTimeout(()=>reject(Error("Play mount timeout")),15000))])')
                def snapshot():
                    with host.lock:return session.snapshot()
                def click(name):
                    before=snapshot()['revision'];page.get_by_role('button',name=name,exact=True).click();page.wait_for_function(f'Number(document.querySelector("[data-play-status]").dataset.revision)>{before}&&!document.querySelector("[data-play-status]").textContent.includes("Executing")');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL state timeout")),15000))])')
                print('MCEL PLAY TEST mount',flush=True);navigate();ready()
                checks['mount']=page.locator('[data-mcel-region]').count()==5 and page.locator('[data-system]').count()==18
                checks['mapGlyphs']=page.locator('[data-map-metric]').count()==18*8
                checks['freshRound']=snapshot()['round']==0 and snapshot()['revision']==0
                checks['adviserRecommendation']=page.locator('[data-adviser-proposal]').inner_text().startswith('Offer pact') and 'No pact yet' in page.locator('[data-adviser-effects]').inner_text()
                checks['institutionAgenda']=page.locator('.sc-agenda span').count()==6 and page.locator('.sc-agenda [aria-current=true]').inner_text()=='Ruler'
                checks['humanOrderLabels']=all(':-1:' not in t for t in page.get_by_label('Replacement order').locator('option').all_text_contents())
                checks['primaryActionVisible']=page.get_by_role('button',name='Approve recommendation').is_in_viewport() if hasattr(page.get_by_role('button',name='Approve recommendation'),'is_in_viewport') else page.evaluate('()=>{const r=document.querySelector(".sc-primary").getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight;}')
                page.screenshot(path=str(folder/'play-adviser.png'));screens.append('play-adviser.png')
                page.set_viewport_size({'width':430,'height':932})
                checks['compactLiveControls']=page.get_by_role('button',name='Approve recommendation').is_enabled() and page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                page.set_viewport_size({'width':1600,'height':1000})
                page.locator('[data-system="0"]').press('Enter');page.get_by_role('button',name='Selected system orders').click()
                checks['selectedSystemFilter']=page.get_by_role('button',name='Show all legal orders').get_attribute('aria-pressed')=='true'
                page.get_by_role('button',name='Show all legal orders').click()
                checks['legalChoices']=page.get_by_label('Replacement order').locator('option').count()==len(snapshot()['decision']['orders'])-1
                page.locator('[data-system="5"]').press('Enter')
                checks['mapSelectionNarrowsOrders']=page.get_by_role('button',name='Show all legal orders').is_visible()
                page.get_by_role('button',name='Show all legal orders').click()
                page.screenshot(path=str(folder/'play-initial.png'));screens.append('play-initial.png')
                print('MCEL PLAY TEST delegate and veto',flush=True);click('Approve recommendation')
                checks['delegate']=snapshot()['revision']==1 and len(session.surface.vetoes)==0
                order=page.get_by_label('Replacement order');options=order.locator('option').evaluate_all('(xs)=>xs.map(x=>x.value)');choice=next((k for k in options if k.startswith('expand:')),options[0]);order.select_option(choice)
                checks['alternativeForecast']=page.locator('[data-alternative-effects]').inner_text().startswith('Immediate consequences')
                click('Replace with selected order')
                snap=snapshot();checks['oneVeto']=len(session.surface.vetoes)==1 and session.surface.vetoes[0]['substituteKey']==choice and snap['round']==1
                checks['nativeRound']=snap['revision']==19 and session.surface.frames[19]['kind']=='tick'
                checks['newRoundVetoAvailable']=page.get_by_role('button',name='Replace with selected order').is_enabled()
                page.get_by_label('Committed event',exact=True).select_option('2');page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL state timeout")),15000))])')
                checks['historicalReadOnly']=page.get_by_role('button',name='Replace with selected order').is_disabled() and page.get_by_role('button',name='Delegate rest of round').is_disabled()
                checks['vetoReceiptVisible']='Captain veto' in page.locator('.sc-event').inner_text()
                page.screenshot(path=str(folder/'play-veto-replay.png'));screens.append('play-veto-replay.png')
                page.get_by_role('button',name='Return to live').click();page.wait_for_function('document.querySelector("[data-play-status]").textContent.startsWith("Live")');checks['returnToLive']=page.get_by_role('button',name='Delegate rest of round').is_enabled()
                print('MCEL PLAY TEST advance, reload, second veto',flush=True);click('Delegate rest of round');checks['roundAdvance']=snapshot()['round']==2 and len(session.surface.vetoes)==1
                navigate();ready();checks['reloadPersists']=snapshot()['revision']==38 and page.locator('[data-play-status]').get_attribute('data-revision')=='38'
                page.get_by_label('Replacement order').select_option(index=0);click('Replace with selected order')
                checks['quotaRenewal']=len(session.surface.vetoes)==2 and {x['turn'] for x in session.surface.vetoes}=={0,2}
                checks['gameComplete']=snapshot()['complete'] and snapshot()['revision']==57 and page.get_by_role('button',name='Delegate rest of round').is_disabled()
                page.screenshot(path=str(folder/'play-complete.png'));screens.append('play-complete.png')
                checks['nativeReplay']=session.verify()==57
                checks['noPageOverflow']=page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                # Exercise a compact viewport on the same completed game without advancing it.
                page.set_viewport_size({'width':430,'height':932});navigate();ready();checks['compactMap']=page.locator('[data-system]').count()==18 and page.evaluate('document.documentElement.scrollWidth<=innerWidth+2');page.screenshot(path=str(folder/'play-compact.png'),full_page=True);screens.append('play-compact.png')
                page.close()
            finally:browser.close()
    except Exception as exc:errors.append(f'{type(exc).__name__}: {exc}')
    finally:
        try:
            if host:host.close()
            else:session.close()
        except Exception as exc:errors.append(f'Close: {exc}')
    result=dict(schema='mcel.space-captain.functional.v1',status='PASS' if checks and all(checks.values()) and not errors else 'FAIL',transport=transport,checks=checks,errors=errors,screenshots=screens)
    (folder/'functional.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');return result


def wait_for_revision(page, revision, timeout, *, page_errors=None, progress_reader=None):
    """Wait for a successful command OR stop on a terminal UI/host error.

    The overall budget permits slow sequential institutional decisions. An
    explicit error must never consume the remainder of that budget.
    """
    deadline=time.monotonic()+timeout
    last_progress=None
    while True:
        if page_errors:
            raise RuntimeError('Browser error: '+str(page_errors[-1]))
        status=page.locator('[data-play-status]').evaluate("e=>({revision:Number(e.dataset.revision),busy:e.dataset.busy==='true',failed:e.dataset.failed==='true',error:e.dataset.error||'',text:e.textContent})")
        if status['error'] or status['failed']:
            raise RuntimeError('Game command failed: '+(status['error'] or status['text']))
        if status['revision']==revision and not status['busy']:return
        if status['revision']>revision:raise RuntimeError('Unexpected committed revision: '+str(status['revision']))
        if progress_reader is not None:
            # In-process host owns the snapshot; don't open its published file
            # while the command thread is attempting atomic replacement.
            current=progress_reader()
            if current is not None and current!=last_progress:
                print('MCEL INTELLIGENT PLAY PROGRESS',current,flush=True);last_progress=current
        if time.monotonic()>=deadline:raise TimeoutError(f'Game command timed out: {status}; last progress: {last_progress}')
        page.wait_for_timeout(500)


def functional_advisers(folder,chromium=None,*,mode='math',python=None,reference=None,timeout=300,transport='direct'):
    """Exercise actual planner-backed decisions through the browser, not test policy injection."""
    from playwright.sync_api import sync_playwright
    folder.mkdir(parents=True,exist_ok=False);checks={};errors=[];screens=[];session=host=None
    try:
        session=Session(folder/'world',turns=1,adviser_mode=mode,adviser_python=python,reference=reference,adviser_timeout=timeout)
        host=Host(session)
        with sync_playwright() as p:
            exe=chromium or shutil.which('chromium');browser=p.chromium.launch(timeout=30000,**({'executable_path':str(exe)} if exe else {}))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(15000);page.on('pageerror',lambda e:errors.append(str(e)))
                if transport=='bridge':
                    from urllib.request import Request,urlopen
                    from urllib.error import HTTPError
                    def bridge(source,path,options):
                        if path not in ('/api/state','/api/order'):raise ValueError('Unexpected endpoint')
                        headers=dict(options.get('headers',{}));headers['Origin']=host.url.rstrip('/')
                        req=Request(host.url.rstrip('/')+path,data=options.get('body','').encode() if options.get('method')=='POST' else None,headers=headers,method=options.get('method','GET'))
                        try:
                            with urlopen(req,timeout=timeout*20+30) as r:return {'status':r.status,'body':r.read().decode()}
                        except HTTPError as e:return {'status':e.code,'body':e.read().decode()}
                    page.expose_binding('__playTestHTTP',bridge)
                    shim='<script>window.fetch=async(path,options={})=>{const r=await window.__playTestHTTP(path,options);return {ok:r.status>=200&&r.status<300,json:async()=>JSON.parse(r.body)};};</script>'
                    page.goto('about:blank');page.set_content(host.html.decode().replace('<head>','<head>'+shim,1),wait_until='load',timeout=30000)
                else:page.goto(host.url,wait_until='load',timeout=30000)
                page.evaluate('Promise.race([window.__scPlayReady,new Promise((_,reject)=>setTimeout(()=>reject(Error("Play mount timeout")),15000))])')
                initial=session.snapshot();d=initial['decision'];plan=d['planning'];checks['realPlanner']=plan is not None and 'SC27' in d['adviceSource'] and d['proposed'] in plan['eligible']
                checks['noncommittingPreview']=session.verify()==0
                checks['conditionalForecast']=page.locator('[data-adviser-forecast]').inner_text().find('conditional forecast')>=0
                checks['rankedAlternatives']=page.locator('[data-shortlist-key]').count()>0
                checks['mapPreserved']=page.locator('[data-system]').count()==18 and page.locator('[data-map-metric]').count()==144
                checks['npcProfilesAtStart']=all(c.get('controller')=='independent preference AI' and c.get('preferenceId') for c in initial['frames'][0]['captains'] if c['polity']!=session.polity)
                page.screenshot(path=str(folder/'intelligent-adviser.png'),full_page=True);screens.append('intelligent-adviser.png')
                page.get_by_role('button',name='Hide detailed advice',exact=True).click();checks['mapFirstToggle']=not page.locator('.sc-advice').is_visible() and page.get_by_role('button',name='Delegate rest of round').is_enabled()
                page.screenshot(path=str(folder/'intelligent-map.png'),full_page=True);screens.append('intelligent-map.png')
                page.get_by_role('button',name='Show detailed advice',exact=True).click();checks['adviceRestored']=page.locator('[data-adviser-forecast]').is_visible()
                first=page.locator('[data-shortlist-key]').first;choice=first.get_attribute('data-shortlist-key');first.click()
                checks['shortlistSelection']=page.get_by_label('Replacement order').input_value()==choice and 'conditional forecast' in page.locator('[data-alternative-forecast]').inner_text()
                page.get_by_role('button',name='Replace with selected order',exact=True).click()
                print('MCEL INTELLIGENT PLAY TEST delegating remaining institutions',flush=True)
                wait_for_revision(page,19,timeout*20+30,page_errors=errors,progress_reader=lambda:session.progress)
                page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL state timeout")),15000))])')
                end=session.snapshot();player_vetoes=[v for v in session.surface.vetoes if v['polity']==session.polity];checks['veto']=len(player_vetoes)==1 and player_vetoes[0]['substituteKey']==choice
                checks['complete']=end['complete'] and end['revision']==19
                own=[r for r in session.records if r['kind']=='action' and session.state['actors'][r['actor']]['p']==session.polity]
                checks['allOwnInstitutionsPlanned']=len(own)==session.advice_by_polity[session.polity]==6 and all('SC27' in r['adviserSource'] for r in own)
                checks['allCivilizationsPlanned']=session.advice_count==18 and session.advice_by_polity=={0:6,1:6,2:6} and all('SC27' in r['adviserSource'] for r in session.records if r['kind']=='action')
                checks['independentCaptainReview']={r['polity'] for r in session.captain_reviews}=={1,2} and len({r['preferenceId'] for r in session.captain_reviews})==2
                checks['captainQuota']=len({(v['polity'],v['turn']) for v in session.surface.vetoes})==len(session.surface.vetoes)
                step=next(i for i,f in enumerate(session.surface.frames) if f.get('event',{}).get('captainReview'))
                page.get_by_label('Committed event',exact=True).select_option(str(step));page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL state timeout")),15000))])');checks['npcReviewVisible']='NPC captain reviewed' in page.locator('.sc-event').inner_text()
                page.get_by_role('button',name='Return to live').click();page.evaluate('Promise.race([window.__scApp.settled(),new Promise((_,reject)=>setTimeout(()=>reject(Error("MCEL state timeout")),15000))])')
                checks['modelAccounting']=all(session.calls_by_polity.get(p,0)>0 for p in (0,1,2)) if mode=='fast-3' else session.model_calls==0
                checks['modelReceiptAccounting']=session.model_calls==sum(r.get('modelCalls',0) for r in session.records)
                if mode=='fast-3':
                    ident=session.adviser.identity;profile=ident['profile'];spec=ident['executor']
                    checks['fast3Profile']=profile['scales']==[120,100,80] and profile['channels']==['phase','short','long'] and profile['reverse'] and profile['directed'] and profile['mode']=='combined' and spec['precision']=='fp16-autocast' and spec['engine']=='gather' and spec['form']=='original' and ident['batchWidth']==16
                checks['nativeReplay']=session.verify()==19
                checks['completedCommandsDisabled']=page.get_by_role('button',name='Delegate rest of round').is_disabled()
                page.screenshot(path=str(folder/'intelligent-complete.png'),full_page=True);screens.append('intelligent-complete.png');page.close()
            except Exception:
                try:
                    page.screenshot(path=str(folder/'intelligent-failure.png'),full_page=True,timeout=5000);screens.append('intelligent-failure.png')
                except Exception:pass
                raise
            finally:browser.close()
    except Exception as exc:errors.append(f'{type(exc).__name__}: {exc}')
    finally:
        try:
            if host:host.close()
            elif session:session.close()
        except Exception as exc:errors.append(f'Close: {exc}')
    result=dict(schema='mcel.space-captain.intelligent-functional.v1',status='PASS' if checks and all(checks.values()) and not errors else 'FAIL',transport=transport,adviserMode=mode,checks=checks,errors=errors,screenshots=screens,failure=session.failure if session else None,lastProgress=session.progress if session else None,telemetryErrors=session.telemetry_errors if session else None,lastTelemetryError=session.last_telemetry_error if session else None)
    (folder/'functional.json').write_text(json.dumps(result,indent=2),encoding='utf-8');return result
