"""SC29J7: qualify the first native contested-alliance vertical slice.
The browser arm uses the same hosted game controls, not a substitute simulator.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock, Thread
import json
import shutil
import traceback
from game_projects.space_captain.mcel_space_captain_play import Native, ROOT, load_surface, atomic_json
from game_projects.space_captain.mcel_space_captain_host import generate, safe_json
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Session, Host

AUTHORITY = ROOT/'game_projects/space_captain/native/sc29j7_resident.js'

def require(ok, message):
    if not ok: raise AssertionError(message)

def path_to(plan, end):
    scenario=plan['queue'][0]; pending=[(0,[])]
    while pending:
        i,path=pending.pop(); n=scenario['nodes'][i]
        if n.get('end')==end: return path
        pending.extend((c['next'],path+[j]) for j,c in enumerate(n['choices']))
    raise AssertionError('No trajectory to '+end)

def state_identity(session):
    return session.h,session.revision,len(session.records),len(session.decisions)

def walk_to_choice(panel, node, index, *, step_delay_ms=0, action_delay_ms=0):
    """Use actual keyboard movement and proximity interaction, never teleport or grade directly."""
    from collections import deque
    from math import hypot
    scene=panel.locator('[data-encounter3d="ready"]');scene.wait_for(timeout=15000)
    action=node['choices'][index]['action']
    station=scene.locator(f'[data-station="{action}"]')
    tx,tz=(float(station.get_attribute('data-'+axis)) for axis in ('x','z'))
    x,z=(float(scene.get_attribute('data-camera-'+axis)) for axis in ('x','z'))
    require(float(scene.get_attribute('data-camera-yaw'))==0,'Automated walk expects initial forward facing')
    obstacles=json.loads(scene.get_attribute('data-obstacles'))
    def walkable(px,pz):return -6.4<=px<=6.4 and -6.4<=pz<=6.4 and not any(hypot(px-ox,pz-oz)<.83 for ox,oz in obstacles)
    markers=scene.locator('[data-station]').evaluate_all("els => els.map(e => [Number(e.dataset.x),Number(e.dataset.z),e.dataset.station])")
    queue=deque([(x,z,[])]);seen={(x,z)}
    while queue:
        px,pz,keys=queue.popleft()
        if hypot(px-tx,pz-tz)<=1.55:
            candidates = [(hypot(px-mx,pz-mz),a) for mx,mz,a in markers]
            if min(candidates)[1] == action and sum(d == min(candidates)[0] for d,_ in candidates) == 1: break
        for key,dx,dz in [('w',0,-.5),('s',0,.5),('a',-.5,0),('d',.5,0)]:
            q=(px+dx,pz+dz)
            if q not in seen and walkable(*q):seen.add(q);queue.append((*q,keys+[key]))
    else:raise AssertionError('No physical walking path to '+action)
    canvas=scene.locator('canvas');canvas.focus()
    for key in keys:
        canvas.press(key)
        if step_delay_ms: canvas.page.wait_for_timeout(step_delay_ms)
    require(scene.get_attribute('data-near-action')==action,'Physical interaction target mismatch: '+action)
    require(panel.locator(f'[data-move="{index}"]').is_enabled(),'Nearby action not enabled')
    if action_delay_ms: canvas.page.wait_for_timeout(action_delay_ms)
    canvas.press('e')
    if action_delay_ms: canvas.page.wait_for_timeout(action_delay_ms)
    return len(keys)

def rehearse(host, end, page=None):
    s=host.session;before=state_identity(s)
    if page is None:
        plan=host.holodeck_request({'op':'generate'})['plan']
    else:
        with page.expect_response(lambda r:r.url.endswith('/api/holodeck') and r.request.post_data_json.get('op')=='generate') as response:
            page.get_by_role('button',name='Holodeck',exact=True).click()
        require(response.value.ok,'Holodeck generation HTTP failed');plan=response.value.json()['plan']
    scenario=plan['queue'][0];require(scenario['kind']=='contested-alliance','Wrong scenario family')
    path=path_to(plan,end)
    if page is None:
        receipt=host.holodeck_request(dict(op='grade',plan=plan['id'],id=scenario['id'],actions=path,elapsedMs=0))
    else:
        panel=page.get_by_role('dialog',name='Holodeck')
        panel.locator('[data-scenario-id]').wait_for();require(panel.locator('[data-scenario-id]').get_attribute('data-scenario-id')==scenario['id'],'Generated scenario did not launch')
        at=0;walk_steps=0
        scene=panel.locator('[data-encounter3d="ready"]');scene.wait_for(timeout=15000)
        require(int(scene.get_attribute('data-vertices'))>0,'No rendered WebGL geometry')
        for j in path:
            node=scenario['nodes'][at];walk_steps+=walk_to_choice(panel,node,j);at=node['choices'][j]['next']
        require(walk_steps>0,'No actual traversal')
        panel.locator(f'[data-grade="{end}"]').wait_for();receipt=s.rehearsals[-1]
        page.screenshot(path=str(s.folder/f'holodeck-{plan["facts"]["generation"]}-{end}.png'))
        panel.get_by_role('button',name='Close',exact=True).click()
    require(receipt['result']==end and receipt['kind']=='contested-alliance','Incorrect grade')
    require(state_identity(s)==before,'Rehearsal mutated the campaign')
    return dict(id=plan['id'],context=plan['facts']['context'],nodes=len(scenario['nodes']),receipt=receipt,threeDimensionalWalkSteps=walk_steps if page else None)

def act(session, kind=None, target=None, page=None):
    rev=session.revision;cur=session.current
    index=None
    if cur is not None and kind is not None:
        index=next((i for i,x in enumerate(cur['actions']) if x['kind']==kind and (target is None or x['order'].get('target')==target)),None)
        require(index is not None,'Expected native legal action: '+kind)
    action='advance' if cur is None else 'choose' if index is not None else 'pass'
    if page is None:session.command(dict(revision=rev,action=action,index=index))
    else:
        page.locator(f'[data-sc-revision="{rev}"]').wait_for(timeout=30000)
        if action=='choose':
            q=next(q for q in session.presentation['questions'] if cur['actions'][index]['value'] in q['alternatives'])
            card=page.locator('[data-question-id='+json.dumps(q['id'])+']')
            if card.locator('select').count():card.locator('select').select_option(str(index))
            b=card.locator('[data-sc-question-action]')
        else:b=page.get_by_role('button',name='Advance time' if action=='advance' else 'Pass decision',exact=True)
        with page.expect_response(lambda r:r.url.endswith('/api/order') and r.request.method=='POST',timeout=60000) as submitted:b.click()
        require(submitted.value.ok,'Native order HTTP rejected: '+submitted.value.text());page.locator(f'[data-sc-revision="{rev+1}"]').wait_for(timeout=60000)
    require(session.revision==rev+1,'Native revision did not advance')

def run_case(folder, seed, win, browser=None):
    folder.mkdir(parents=True,exist_ok=True);native=Native(AUTHORITY);host=None;thread=None;page=None;errors=[]
    try:
        surface=load_surface();s=Session(native,folder,seed,'focal-ai',0,16,surface.project,surface.changed,atomic_json)
        if browser is None:
            host=Host.__new__(Host);host.session=s;host.lock=RLock()
        else:
            host=Host(s,generate,safe_json);thread=Thread(target=host.server.serve_forever,daemon=True);thread.start()
            page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(30000);page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(host.url);page.evaluate('window.__scQuestionReady');page.locator('[data-sc-revision]').wait_for()
        target=s.state['origins']['arrivalEncounter']['target']
        initial_rehearsal=rehearse(host,'complete',page)
        act(s,'travel',target,page)
        # A committed-flight rehearsal must use the actual destination and debited fuel.
        flight_rehearsal=rehearse(host,'failed',page)
        require(flight_rehearsal['context']=='committed-arrival','Did not rehearse actual journey')
        for _ in range(120):
            if s.current and s.current['role']=='captain' and s.state['origins']['captains'][0]['systemId']==target:break
            act(s,page=page)
        else:raise AssertionError('Never reached encounter')
        e=s.state['origins']['arrivalEncounter'];require(s.state['systems'][target]['owner']==-1,'Independent authority annexed')
        require(not any(a['kind']=='claim' and a['target']==target for a in s.views[0]['legal']),'Illegal claim of sovereign settlement')
        # First player choice changes the treaty winner. The rival executes its own
        # native captain-command through the ordinary Session schedule.
        act(s,'encounter-aid' if win else 'encounter-wait',page=page)
        for _ in range(120):
            if s.current and s.current['role']=='captain' and s.state['origins']['captains'][0]['systemId']==target:break
            act(s,page=page)
        else:raise AssertionError('No second diplomatic decision')
        act(s,'encounter-alliance' if win else 'encounter-wait',page=page)
        alignment=s.state['origins']['arrivalEncounter']['local']['alignment']
        require(alignment==(0 if win else 1),'Wrong treaty winner: '+str(alignment))
        e=s.state['origins']['arrivalEncounter'];require(any(x.get('polity')==1 and x.get('event')=='aid-delivered' for x in e['events']),'Rival did not independently act')
        # Continue until a real player decision, then verify actual material rights.
        for _ in range(120):
            if s.current and s.current['role']=='captain' and s.state['origins']['captains'][0]['systemId']==target:break
            act(s,page=page)
        else:raise AssertionError('No post-treaty captain decision')
        local=s.state['origins']['arrivalEncounter']['local'];fuel=s.state['origins']['captains'][0]['fuel'];stock=local['fuelStock'];ledger=s.state['ledger']['source']['energy']
        require(local['alignment']==alignment,'Treaty did not persist')
        legal=s.views[0]['legal'];allowed=any(a['kind']=='encounter-refuel' for a in legal);require(allowed==win,'Treaty did not grant exclusive refueling')
        if win:
            act(s,'encounter-refuel',page=page);require(s.state['origins']['captains'][0]['fuel']==fuel+1,'Native fuel did not increase');require(s.state['origins']['arrivalEncounter']['local']['fuelStock']==stock-1,'Settlement stock did not decrease');require(s.state['ledger']['source']['energy']==ledger+1,'Native fuel ledger not reconciled')
        else:
            try:native.call('captain-command',state=s.state,stateHash=s.h,polity=0,action={'kind':'encounter-refuel','target':target})
            except RuntimeError:pass
            else:raise AssertionError('Rival treaty did not exclude player')
        require(not errors,'Browser errors: '+str(errors));verified=s.verify()
        result=dict(seed=seed,branch='intervene' if win else 'wait',target=target,alignment=alignment,exclusiveFuelAccess=allowed,nativeReplayVerified=verified,initialRehearsal=initial_rehearsal,flightRehearsal=flight_rehearsal,events=s.state['origins']['arrivalEncounter']['events'],finalLocal=s.state['origins']['arrivalEncounter']['local'],browser=page is not None)
        if page:page.screenshot(path=str(folder/'encounter.png'))
        atomic_json(folder/'integration.json',result);return result
    finally:
        if page:page.close()
        if thread:host.server.shutdown();host.server.server_close();thread.join(timeout=3)
        native.close()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seed',type=int,default=62028417);p.add_argument('--seeds',type=int,default=1);p.add_argument('--browser',action='store_true');p.add_argument('--headed',action='store_true');p.add_argument('--chromium',type=Path);args=p.parse_args(argv)
    if args.seeds<1:p.error('--seeds must be positive')
    folder=ROOT/'runtime/reports/space-captain/SC29J7-arrival-integration'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');folder.mkdir(parents=True)
    print('SC29J7 REPORT',folder/'report.json',flush=True);cases=[];error=None
    def run(browser=None):
        for seed in range(args.seed,args.seed+args.seeds):
            for win in (True,False):
                branch='intervene' if win else 'wait';print('SC29J7',seed,branch,'START',flush=True)
                result=run_case(folder/f'{seed}-{branch}',seed,win,browser);cases.append(result);print('SC29J7',seed,branch,'PASS',result['alignment'],'replayed',result['nativeReplayVerified'],flush=True)
    try:
        if args.browser:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                exe=args.chromium or shutil.which('chromium');browser=p.chromium.launch(headless=not args.headed,**({'executable_path':str(exe)} if exe else {}))
                try:run(browser)
                finally:browser.close()
        else:run()
    except Exception:error=traceback.format_exc();print(error,flush=True)
    report=dict(schema='sc29j7.arrival-integration.v1',status='FAIL' if error else 'PASS',browser=args.browser,cases=cases,error=error,threeDimensionalQualified=bool(args.browser and not error and cases),preparationBenefitMeasured=False)
    atomic_json(folder/'report.json',report);print('SC29J7',report['status'],len(cases),'branches',flush=True);return int(error is not None)

if __name__=='__main__':raise SystemExit(main())
