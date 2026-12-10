"""SC15E: bounded objective realization using SC14B and SC15B, no model.
Nominal witness is never physical completion or strategic authorization.
"""
from __future__ import annotations
import argparse, json, subprocess, time, traceback
from dataclasses import asdict
from pathlib import Path
from tools import nanojev_sc15c_smoke as C
from tools import nanojev_sc15d_smoke as D
from tools import sc15b_executor as E
from tools.sc15a_bundles import Bundle, order, observe
from tools.sc15d_objective import SupplyObjective, progress
from tools.nanojev_sc14a_industrial_diagnostic import need, digest, read_campaign
HERE=Path(__file__).resolve().parent
PIN={'sc14b_network_flow.js':'6586f60d1a67a98606e0d4a8624de3618937fe918c50d7ec9961c44e7913bf01','sc14b_network_trade.js':'a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b','sc15a_bundles.py':'f6244ebf4408114f49fed4dd2b58844c17a60d6ecc9e184bd2e431fe14b1fc07','sc15b_executor.py':'53e826a68227addf9940cb500b83477a69425ac0ff8007eb87c9c24fd6fbe9c8','sc15b_bundle_bridge.js':'bc1f55b692b354928666aff4a923b6c0eeabe9138f27148d2974b381667c49f1','sc15d_objective.py':'2ad05e641e9cf49f5fbbd0fae10867bacdbec46ce70c8919702f0a84c09e1999'}


def make_bundle(state, objective, keys):
    stages=[];nodes={objective.target};seen=set()
    for k in keys:
        family,i,j,g,suffix=k.split(':');i,j=int(i),int(j)
        need(family=='route' and g==objective.good and suffix=='' and k not in seen,'BAD_REALIZATION_ORDER');seen.add(k)
        need(not E.route_present(state,objective.polity,i,j,g),'ALREADY_INSTALLED')
        need(all(state['systems'][n]['owner']==objective.polity for n in (i,j)),'NON_DOMESTIC_REALIZATION')
        nodes.update((i,j));stages.append(order('route',i,j,g,'route installed in authoritative state'))
    need(bool(stages),'EMPTY_REALIZATION')
    return Bundle('supply-objective',objective.polity,tuple(stages)+(observe('verify physical operating witness',objective.target,objective.good),),tuple(sorted(nodes)),f'Sustain {objective.good} delivery to system {objective.target}')


def physical_sample(before,after,flow,objective):
    """Conservative observed operating proxy, not exact shipment accounting.
    Fixture restricts target to a non-energy-producing fabricator with no parts
    exports. Full nominal coverage plus replenishment and production are needed.
    """
    i=objective.target;a,b=before['systems'][i],after['systems'][i];p=progress(objective,flow)
    row=next(x for x in flow['network']['rows'] if x['id']==i and x['g']==objective.good)
    goods=b['stock'];prior=a['stock'];parts=goods['parts']-prior['parts'];energy=goods['energy']-prior['energy']
    no_parts_in=not any(r['j']==i and r['g']=='parts' for r in before['routes'])
    supported=(a['kind']==b['kind']=='fabricator' and objective.good=='energy' and row['q']==0 and no_parts_in)
    flags={'supportedFixture':supported,'nominalFull':p['coverage']==1 and row['incoming']>0,'positiveReserve':goods['energy']>=row['d']>0,'energyNondecreasing':energy>=0,'observedPartsIncrease':parts>0,'fleetPreserved':b['fleet']>=a['fleet'],'populationPreserved':b['population']>=a['population'],'ownershipPreserved':a['owner']==b['owner']==objective.polity,'noBlockade':a['blockadedUntil']<=before['t'] and b['blockadedUntil']<=after['t']}
    return {'turn':after['t'],'progress':p,'energyBefore':prior['energy'],'energyAfter':goods['energy'],'energyDelta':energy,'partsDelta':parts,'fleetBefore':a['fleet'],'fleetAfter':b['fleet'],'flags':flags,'operatingWitness':all(flags.values()),'scope':'actual tick stock/production proxy; no exact per-route delivery or indefinite sustainability proof'}


def observe_tick(e,before,after,flow,objective,streak):
    sample=physical_sample(before,after,flow,objective)
    if e.status=='completed':return e,sample,streak
    if e.status!='active' or e.bundle.stages[e.cursor].key is not None: return e,sample,[]
    installed=all(E.route_present(after,e.bundle.polity,*s.parameters) for s in e.bundle.stages if s.key is not None)
    streak=(streak+[sample]) if installed and sample['operatingWitness'] else []
    if len(streak)>=3:
        # Same SC15B stage advance, after stricter domain-specific observation.
        e=E._advance(e,{'type':'physical-operating-witness','samples':streak[-3:],'stateDigest':digest(after)})
    return e,sample,streak


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--math',type=Path,required=True);p.add_argument('--sc15c',type=Path,required=True);p.add_argument('--root',type=Path,required=True);a=p.parse_args(argv)
    root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not any(root.iterdir()),'OUTPUT_NOT_EMPTY')
    began=time.perf_counter();report={'schema':'sc15e.objective-solver-smoke.v1','status':'STARTED','scope':'bounded domestic energy realization, diagnostic authorization, passive actors, no autonomous campaign','modelCalls':0,'seconds':{},'gameRPCs':0,'searches':[]};timing=report['seconds']
    def game(op,state,**kw):
        report['gameRPCs']+=1;t=time.perf_counter()
        try:return C.B.game(op,state,**kw)
        finally:timing['game_'+op]=timing.get('game_'+op,0)+time.perf_counter()-t
    def write(name,x):C.write(root/name,x)
    def current(s):return (len(s['acted'])+s['t'])%len(s['actors'])
    def apply(s,actor,v,key):
        need(key in v['keys'] and v['orders'][0]['k']=='wait','LEGAL_ORDER_DRIFT')
        r=game('apply',s,actor=actor,key=key,keys=v['keys'],scores=[int(k==key) for k in v['keys']],stateHash=v['stateHash']);need(r['receipt']['invariants'] is True and r['receipt']['key']==key,'ORDER_RECEIPT');return r
    def wait_to_actor(s,actor):
        records=[]
        while current(s)!=actor:
            who=current(s);v=game('legal',s,actor=who);r=apply(s,who,v,v['keys'][0]);s=r['state'];records.append(r['receipt'])
        return s,records
    def solve(s,actor,o,label):
        v=game('legal',s,actor=actor);q={'state':s,'actor':actor,'keys':v['keys'],'stateHash':v['stateHash'],'objective':asdict(o),'budget':{'maxStages':5,'maxHops':4,'maxEvaluations':256}}
        t=time.perf_counter();proc=subprocess.run(['node',str(HERE/'sc15e_supply_solver.js')],input=json.dumps(q,allow_nan=False),encoding='utf8',capture_output=True,timeout=300);need(proc.returncode==0,'SOLVER_REFUSED '+proc.stderr[-6000:]);x=json.loads(proc.stdout);need(x['stateHash']==v['stateHash'],'SOLVER_ROOT_DRIFT');write(label+'-solver.json',x)
        report['searches'].append({'case':label,'status':x['status'],'initialCoverage':x['initialCoverage'],'paths':x['paths'],'evaluations':x['evaluations'],'selected':x['selected'],'bestCoverage':max([x['initialCoverage']]+[r['coverage'] for r in x['candidates']]),'seconds':x['seconds'],'processSeconds':time.perf_counter()-t});return x
    try:
        need(C.sha(a.math)==C.ARCHIVE,'MATH_ARCHIVE_DRIFT');old,_,_=D.read_baseline(a.sc15c,root/'baseline-checkpoints');plan,_,records=read_campaign(a.math);need(plan['law']==old['law']==C.A.S.law_hashes() and plan['runtimeSources']==C.A.source_hashes(),'LAW_OR_SOURCE_DRIFT');need(all(C.sha(HERE/n)==h for n,h in PIN.items()),'DEPENDENCY_DRIFT')
        report['sources']={n:C.sha(HERE/n) for n in (*PIN,'sc15e_supply_solver.js','nanojev_sc15e_solver_smoke.py')};report['law']=plan['law'];report['mathSHA256']=C.ARCHIVE;report['baselineSHA256']=D.BASELINE
        state,item=records[90];actor=item['decision']['actor'];o=SupplyObjective(state['actors'][actor]['p'],15);need(actor==17 and o.polity==2,'ROOT_IDENTITY_DRIFT');x=solve(state,actor,o,'original')
        # A second, explicitly separate case retains already installed routes
        # from the historical forced benchmark. Never pretend it is a root win.
        label='original'
        if x['status']!='NOMINAL_WITNESS':
            later=json.loads((root/'baseline-checkpoints'/'step-0046.json').read_text(encoding='utf8'))['payload']['state'];state,receipts=wait_to_actor(later,actor);write('later-root.json',{'state':state,'receipts':receipts,'scope':'SC15C forced-installation final state advanced by legal waits'});label='committed';x=solve(state,actor,o,label)
        report['executionCase']=label
        if x['status']!='NOMINAL_WITNESS':
            report.update(status='NO_NOMINAL_WITNESS',qualification={'physicalCompletion':'NOT_TESTED','autonomousSelection':'NOT_TESTED','replay':'NOT_RUN'});timing['total']=time.perf_counter()-began;write('summary.json',report);print('SC15E',json.dumps(report,allow_nan=False),flush=True);return
        keys=x['selected']['keys'];bundle=make_bundle(state,o,keys);initial=state;start=state['t'];ticks=len(keys)+1+4;report['plannedTicks']=ticks;report['realization']=keys
        # One authoritative execution, plus exact independent replay of the same
        # transition path. The deliberate interruption exercises the existing executor.
        def run_execution(s,output):
            e=E.authorize(bundle,{'commerce'});previous=None;idx=0;streak=[];selected=[];samples=[];controls=[]
            def save(event):
                nonlocal previous,idx,e
                if output is not None:previous,e=C.B.seal(output,idx,s,e,event,previous)
                else:
                    recorded=json.loads((root/'execution'/f'step-{idx:04d}.json').read_text(encoding='utf8'));payload=recorded['payload'];need(digest(payload)==recorded['hash'] and payload['previous']==previous and payload['step']==idx and digest(payload['state'])==digest(s) and digest(payload['undertaking'])==digest(e.snapshot()) and digest(payload['event'])==digest(event),'REPLAY_DRIFT '+str(idx));previous=recorded['hash'];e=E.Execution.restore(payload['undertaking'])
                idx+=1
            save({'type':'authorization','scope':'diagnostic only'})
            for offset in range(ticks):
                while len(s['acted'])<len(s['actors']):
                    who=current(s);v=game('legal',s,actor=who)
                    if who==actor and offset in (1,2) and len(keys)>1 and e.status in ('active','interrupted'):
                        command='interrupt' if offset==1 else 'resume';e=E.command(e,command,'SC15E controlled '+command);controls.append(command);save({'type':command})
                    token=E.propose(e,s,who,v);key=token['key'] if token['status']=='ready' else v['keys'][0]
                    r=apply(s,who,v,key)
                    if token['status']=='ready':e=E.accept(e,token,s,r['state'],r['receipt'],r['afterHash']);selected.append({'turn':s['t'],'key':key})
                    s=r['state'];save({'type':'action','receipt':r['receipt'],'admission':token['status']})
                before=s;r=game('tick',s);s=r['state'];need(r['summary']['invariants'] is True,'TICK_INVARIANTS');f=game('flow',s,polity=o.polity)['flow'];e,sample,streak=observe_tick(e,before,s,f,o,streak);samples.append(sample);save({'type':'tick','summary':r['summary'],'flow':f,'sample':sample})
            return {'selected':selected,'controls':controls,'samples':samples,'finalTransient':e.transient(),'checkpoints':idx,'lastHash':previous,'metrics':s['metrics']}
        out=root/'execution';out.mkdir();t=time.perf_counter();result=run_execution(initial,out);timing['execution']=time.perf_counter()-t;report['execution']=result;write('execution.json',result);need(C.verify_chain(out)==(result['checkpoints'],result['lastHash']),'CHAIN_DRIFT')
        # Replay entire authoritative run, not the nominal overlay.
        t=time.perf_counter();replayed=run_execution(initial,None);need(digest(result)==digest(replayed),'REPLAY_SUMMARY_DRIFT');timing['replay']=time.perf_counter()-t
        # Matched passive control: same root and duration, no new routes.
        s=initial;control=[];t=time.perf_counter()
        for offset in range(ticks):
            while len(s['acted'])<len(s['actors']):
                who=current(s);v=game('legal',s,actor=who);s=apply(s,who,v,v['keys'][0])['state']
            before=s;r=game('tick',s);s=r['state'];need(r['summary']['invariants'] is True,'CONTROL_TICK_INVARIANTS');f=game('flow',s,polity=o.polity)['flow'];control.append(physical_sample(before,s,f,o)|{'stateDigest':digest(s)})
        timing['control']=time.perf_counter()-t;write('passive-control.json',{'samples':control,'metrics':s['metrics']});report['control']={'samples':control,'metrics':s['metrics']}
        all_installed=[r['key'] for r in result['selected']]==keys;complete=result['finalTransient']['status']=='completed';report['qualification']={'nominalSolver':'WITNESS','allOrdersInstalled':all_installed,'interruption':result['controls']==['interrupt','resume'] if len(keys)>1 else 'NOT_APPLICABLE','physicalCompletion':'THREE_TICK_OPERATING_WITNESS' if complete else 'NOT_PROVEN','finalTickOperatingWitness':result['samples'][-1]['operatingWitness'],'exactDeliveryAccounting':'NOT_AVAILABLE','autonomousSelection':'NOT_TESTED','reversalCost':'UNMEASURED','replay':'PASS'};report['status']='PASS_OPERATING_WITNESS' if complete and all_installed else ('PASS_SOLVER_EXECUTION_PHYSICAL_UNPROVEN' if all_installed else 'INCOMPLETE_EXECUTION');timing['total']=time.perf_counter()-began;write('summary.json',report);print('SC15E',json.dumps(report,allow_nan=False),flush=True)
    except Exception as exc:
        timing['total']=time.perf_counter()-began;report.update(status='FAIL',error=str(exc),traceback=traceback.format_exc());write('failure.json',report);raise

if __name__=='__main__':main()
