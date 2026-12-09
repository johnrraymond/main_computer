"""GS04B3A: immutable six-turn logistics and sustainability audit, no model calls."""
from __future__ import annotations
import argparse, json, subprocess, traceback
from contextlib import ExitStack
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_gs04b3 as X

SCHEMA='nanojev.gs04b3a.logistics-audit.v1'
JS=Path(__file__).with_name('sc08b_gs04b3a.js')
EXPECTED_PLAN='24ae5d28149bef85b705e08d4bccbcc9e811d5bf5c202536c38fa50932770123'
TURNS=6
EPS=X.R.EPS
need=X.need

def log(*args):print('GS04B3A',*args,flush=True)

def read_sealed(G,path,binding):
    need(path.is_file(),'MISSING_SOURCE_RECEIPT '+str(path));return G.M.sealed(path,binding)

def verify_sources(G,source,gs04b):
    A=G.A;p=A.read(source/'plan.json');r=A.read(source/'summary-report.json');b=A.read(gs04b/'plan.json');ph=A.digest(p)
    need(p['schema']==X.SCHEMA and ph==EXPECTED_PLAN and r['schema']==X.SCHEMA and r['planHash']==ph and r['status']=='COMPLETE' and r['targetTurns']==TURNS,'SOURCE_NOT_EXACT_COMPLETED_SIX_TURN_RUN')
    need(p['coordinator']==r['coordinator'] and np.allclose(p['coordinator']['coefficients'],X.EXPECTED,rtol=0,atol=EPS),'COORDINATOR_DRIFT')
    paths={'runner':X.__file__,'worldHarness':X.W.__file__,'rank':X.R.__file__,'GS04':G.__file__,'GS04-js':G.JS,'forecast':X.M.__file__,'forecast-js':X.M.JS,'coordinator':X.Q.__file__,'features':X.B.__file__}
    need(p['sources']=={k:A.sha(v) for k,v in paths.items()},'GAMEPLAY_SOURCE_DRIFT')
    need(A.digest(b)==p['coordinator']['fitPlanHash'],'LAW_PARENT_DRIFT')
    law={k:A.sha(X.B.LAB/k) for k in ('lab.js','planning.js','policy.js')};need(all(b['sources'][k]==v for k,v in law.items()),'LAB_LAW_DRIFT')
    need([s['id'] for s in p['worlds']]==[f'{seed}-{pol}' for seed in X.SEEDS for pol in X.POLICIES] and len(r['worlds'])==4,'WORLD_SET_DRIFT')
    return p,r,law

def source_rounds(G,source,p,r):
    """Read only: never construct W.World, which would write source reports."""
    A=G.A;all_rounds=[];initials={}
    for spec,row in zip(p['worlds'],r['worlds']):
        need(row['spec']==spec and row['status']=='COMPLETE' and row['turnsComplete']==TURNS and row['actionsComplete']==108,'WORLD_SUMMARY_DRIFT')
        world=source/'worlds'/spec['id'];binding=A.digest([p,spec]);init=read_sealed(G,world/'initial.json',binding);state=init['state'];initials[spec['id']]=state
        caps=[n['id'] for n in state['systems'] if n['owner']==0 and n['kind']=='capital'];need(caps,'MISSING_INITIAL_CAPITAL')
        paths=sorted((world/'checkpoints').glob('step-*.json'));need(len(paths)==TURNS*19,'SOURCE_CHECKPOINT_COUNT_DRIFT')
        report=A.read(world/'report.json');actions=[];history=[]
        for t in range(TURNS):
            start=state;turn_actions=[];req_actions=[]
            for j in range(19):
                step=t*19+j+1;f=paths[step-1];need(f.name==f'step-{step:08d}.json','SOURCE_CHECKPOINT_SEQUENCE_DRIFT');item=read_sealed(G,f,binding);X.W.check_item(G,item,step,state,spec['policy']);state=item['state']
                if j<18:
                    d=item['decision'];actions.append(d);turn_actions.append(d);req_actions.append({k:d[k] for k in ('actor','selected','legalKeys')}|{'after':state})
                else:history.append(item['measurement'])
            all_rounds.append({'id':f"{spec['id']}-t{t+1:02d}",'spec':spec,'turn':t+1,'decisions':turn_actions,'request':{'state':start,'actions':req_actions,'afterTick':state,'capitalIDs':caps}})
        need(report['spec']==spec and report['status']=='COMPLETE' and report['actions']==actions and report['trajectory']==history,'SOURCE_WORLD_REPORT_DRIFT')
        advised=[d for d in actions if d.get('appliedPolicy')=='learned-forecast'];need(len(advised)==row['advisorDecisions'] and sum(d['selected']!=d['legalKeys'][int(np.argmax(d['components']['AB']))] for d in advised)==row['advisorChangedAB'],'SOURCE_ADVISOR_COUNT_DRIFT')
        need(sum(d['modelCalls'] for d in actions)==row['modelCalls'],'SOURCE_MODEL_CALL_COUNT_DRIFT')
        # Summary local values verified against the archived actual states, not world event totals.
        last=row['finalCompletedTurn'];own=[n for n in state['systems'] if n['owner']==0];cap=[n for n in own if n['kind']=='capital']
        need(last['territory']==len(own) and last['fleet']==sum(n['fleet'] for n in own) and last['population']==sum(n['population'] for n in own) and all(last['stocks'][g]==sum(n['stock'][g] for n in own) for g in last['stocks']) and last['local']['capitalFood']==sum(n['stock']['food'] for n in cap) and last['local']['capitalEnergy']==sum(n['stock']['energy'] for n in cap),'SOURCE_FINAL_METRIC_DRIFT')
    for seed in X.SEEDS:need(initials[f'{seed}-AB']==initials[f'{seed}-learned-forecast'],'MATCHED_START_DRIFT')
    return all_rounds

def invoke(req):
    p=subprocess.run(['node',str(JS)],input=json.dumps(req,allow_nan=False).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=300)
    need(p.returncode==0,'LOGISTICS_REPLAY_FAILED '+p.stderr.decode('utf-8','replace')[-3000:]);return json.loads(p.stdout)

def mean_forecast(c,t):
    if any(h['status']!='OK' for h in c['forecast']):return None
    vals=[h['checkpoints'][t] for h in c['forecast']];return {k:float(np.mean([v[k] for v in vals])) for k in ('capitalHeld','minCapitalHeld','territory','capitalPopulation','capitalFood','capitalEnergy','fleet','utility')}|{'military':float(np.mean([v['vector'][1] for v in vals])),'economic':float(np.mean([v['vector'][3] for v in vals]))}

def contrast(a,b,cap_count):
    """Componentwise capital reserve improvement, not a new strategic utility."""
    if a['capitalHeld']!=cap_count or b['capitalHeld']!=cap_count or a['territory']<b['territory']:return None
    ks=('capitalPopulation','capitalFood','capitalEnergy','fleet','territory','utility');return {k:a[k]-b[k] for k in ks}

def improves_reserve(d):return d is not None and all(d[k]>=-EPS for k in ('capitalPopulation','capitalFood','capitalEnergy')) and any(d[k]>EPS for k in ('capitalFood','capitalEnergy'))
def improves_population(d):return d is not None and d['capitalPopulation']>EPS

def pair(a,b,cap_count):
    # Exact/forecast authored continuation comparisons, identical horizon and policy.
    out={}
    for t,tag in ((0,'tick1'),(1,'tick4')):
        f,g=mean_forecast(a,t),mean_forecast(b,t);x,y=a['truth']['checkpoints'][t],b['truth']['checkpoints'][t]
        out[tag]={'truth':contrast(x,y,cap_count),'truthObjectiveDelta':x['utility']-y['utility'],'truthEconomicDelta':x['vector'][3]-y['vector'][3],'truthMilitaryDelta':x['vector'][1]-y['vector'][1],'forecast':None if f is None or g is None else contrast(f,g,cap_count),'forecastObjectiveDelta':None if f is None or g is None else f['utility']-g['utility'],'forecastEconomicDelta':None if f is None or g is None else f['economic']-g['economic'],'forecastMilitaryDelta':None if f is None or g is None else f['military']-g['military']}
    return out

def analyze_position(p,d,cap_count):
    keys=d['legalKeys'];cands=p['candidates'];need([c['key'] for c in cands]==keys and p['selected']==d['selected'],'AUDIT_POSITION_DRIFT');i=keys.index(d['selected']);sel=cands[i];need(sel['suffix']['status']=='OK','SELECTED_SUFFIX_DRIFT')
    # Validate the exact historical forecast readout for the roles that received advice.
    parity=False
    if d.get('appliedPolicy')=='learned-forecast':
        need(all(h['status']=='OK' for c in cands for h in c['forecast']),'APPLIED_FORECAST_INCOMPLETE')
        arr=[[[[v['vector'][1],v['vector'][3]] for v in h['checkpoints']] for h in c['forecast']] for c in cands]
        expected=d['forecastAdvice']['hypotheses'];need(np.asarray(arr).shape==np.asarray(expected).shape and np.allclose(arr,expected,rtol=0,atol=EPS),'APPLIED_FORECAST_PARITY_DRIFT')
        s,e=X.forecast_scores({},d['actor'],keys,d['components']['AB'],p['role'],X.EXPECTED,lambda _:arr)
        need(np.allclose(s,d['scores'],rtol=0,atol=EPS),'APPLIED_COORDINATOR_PARITY_DRIFT');parity=True
    ab=d.get('components',{}).get('AB',d['scores']);base=sel['suffix'];missed=[];long=[];blocked=[];invalid_forecast=[]
    for j,c in enumerate(cands):
        if any(h['status']!='OK' for h in c['forecast']):invalid_forecast.append(c['key'])
        if j==i:continue
        comp=pair(c,sel,cap_count);z=comp['tick4']['truth'];delta=None
        if c['suffix']['status']=='OK':delta=contrast(c['suffix']['afterTick'],base['afterTick'],cap_count)
        else:blocked.append({'key':c['key'],**c['suffix']})
        pop=improves_population(delta);res=improves_reserve(delta);long_pop=improves_population(z);long_res=improves_reserve(z)
        if not (pop or res or long_pop or long_res):continue
        entry={'key':c['key'],'selectedScoreDelta':d['scores'][j]-d['scores'][i],'ABScoreDelta':ab[j]-ab[i],'actualSuffixDelta':delta,'actualSuffixPopulationImprovement':pop,'actualSuffixReserveImprovement':res,'authored4PopulationImprovement':long_pop,'authored4ReserveImprovement':long_res,'authored':comp}
        if pop or res:missed.append(entry)
        if long_pop or long_res:long.append(entry)
    return {'actor':p['actor'],'role':p['role'],'selected':p['selected'],'legalActions':len(keys),'appliedPolicy':d.get('appliedPolicy'),'advisorParity':parity,'advisorChangedAB':parity and d['selected']!=keys[int(np.argmax(ab))],'selectedTickPopulationLoss':base['capitalTickPopulationLoss'],'selectedTickFleetLoss':base['capitalTickFleetLoss'],'blockedSuffixAlternatives':blocked,'incompleteForecastKeys':invalid_forecast,'matchedSuffixOpportunities':missed,'authoredFourTickOpportunities':long}

def summarize_round(req,result):
    need(result['turn']==req['turn'],'ROUND_TURN_DRIFT');ds=[d for d in req['decisions'] if d['actor']<6];need([p['actor'] for p in result['positions']]==[d['actor'] for d in ds] and len(ds)==6,'FOCAL_POSITION_DRIFT')
    n=len(req['request']['capitalIDs'])
    def stock(local):
        own=local['systems'];cap=[x for x in own if x['id'] in local['capitalIDs']];other=[x for x in own if x['id'] not in local['capitalIDs']]
        return {'capitalHeld':len(cap),'capitalFood':sum(x['stock']['food'] for x in cap),'capitalEnergy':sum(x['stock']['energy'] for x in cap),'capitalPopulation':sum(x['population'] for x in cap),'capitalFleet':sum(x['fleet'] for x in cap),'foodElsewhere':sum(x['stock']['food'] for x in other),'energyElsewhere':sum(x['stock']['energy'] for x in other)}
    pre,post=stock(result['preTick']),stock(result['postTick']);actual={'start':stock(result['start']),'preTick':pre,'postTick':post,'capitalTickPopulationLoss':pre['capitalPopulation']-post['capitalPopulation'] if pre['capitalHeld']==post['capitalHeld']==n else None,'capitalTickFleetLoss':pre['capitalFleet']-post['capitalFleet'] if pre['capitalHeld']==post['capitalHeld']==n else None,'focalActions':[{'actor':x['actor'],'key':x['key'],'capitalDelta':{k:stock(x['after'])[k]-stock(x['before'])[k] for k in ('capitalFood','capitalEnergy','capitalPopulation','capitalFleet')}} for x in result['actualActions'] if x['actor']<6],'routesBeforeTick':result['preTick']['routes']}
    return {'id':req['id'],'world':req['spec']['id'],'turn':req['turn'],'actual':actual,'positions':[analyze_position(p,d,n) for p,d in zip(result['positions'],ds)]}

def aggregate(rows):
    def stats(ps):
        suffix=[x for p in ps for x in p['matchedSuffixOpportunities']];long=[x for p in ps for x in p['authoredFourTickOpportunities']];population=[x for x in suffix if x['actualSuffixPopulationImprovement']];reserve=[x for x in suffix if x['actualSuffixReserveImprovement']];authored_pop=[x for x in long if x['authored4PopulationImprovement']]
        # Forecast and exact utility comparisons apply to the same authored branch; no claim of observed counterfactual truth.
        def counts(xs,t):
            z=[x['authored'][t] for x in xs];available=[a for a in z if a['forecast'] is not None];return {'alternatives':len(xs),'forecastComparable':len(available),'forecastFavorsPopulation':sum(a['forecast']['capitalPopulation']>EPS for a in available),'truthComparable':sum(a['truth'] is not None for a in z),'truthFavorsPopulation':sum(a['truth'] is not None and a['truth']['capitalPopulation']>EPS for a in z),'forecastFavorsUtility':sum(a['forecastObjectiveDelta']>EPS for a in available),'forecastFavorsEconomic':sum(a['forecastEconomicDelta']>EPS for a in available),'truthFavorsUtility':sum(a['truthObjectiveDelta']>EPS for a in z),'truthFavorsEconomic':sum(a['truthEconomicDelta']>EPS for a in z),'forecastUtilityAvailable':sum(a['forecastObjectiveDelta'] is not None for a in z)}
        return {'positions':len(ps),'legalCandidates':sum(p['legalActions'] for p in ps),'advisorParityPositions':sum(p['advisorParity'] for p in ps),'advisorChangedABPositions':sum(p['advisorChangedAB'] for p in ps),'suffixBlockedAlternatives':sum(len(p['blockedSuffixAlternatives']) for p in ps),'incompleteForecastCandidates':sum(len(p['incompleteForecastKeys']) for p in ps),'populationOpportunityPositions':sum(any(x['actualSuffixPopulationImprovement'] for x in p['matchedSuffixOpportunities']) for p in ps),'reserveOpportunityPositions':sum(any(x['actualSuffixReserveImprovement'] for x in p['matchedSuffixOpportunities']) for p in ps),'authoredFourTickPopulationOpportunityPositions':sum(any(x['authored4PopulationImprovement'] for x in p['authoredFourTickOpportunities']) for p in ps),'populationAlternatives':len(population),'populationAlternativesRankedBelowSelected':sum(x['selectedScoreDelta']<-EPS for x in population),'populationAlternativesTiedSelected':sum(abs(x['selectedScoreDelta'])<=EPS for x in population),'reserveAlternatives':len(reserve),'populationAlternativeDiagnosticsTick1':counts(population,'tick1'),'authoredFourTickPopulationAlternativeDiagnostics':counts(authored_pop,'tick4')}
    ps=[p for r in rows for p in r['positions']];return {'overall':stats(ps),'byRole':{role:stats([p for p in ps if p['role']==role]) for role in ('ruler','industry','military','civic','intelligence','commerce')},'actualLocalTrajectories':[{k:r[k] for k in ('id','world','turn','actual')} for r in rows],'byWorld':{w:stats([p for r in rows if r['world']==w for p in r['positions']]) for w in sorted({r['world'] for r in rows})},'opportunityPositions':[{'round':r['id'],'actor':p['actor'],'role':p['role'],'selected':p['selected'],'populationAlternatives':[x['key'] for x in p['matchedSuffixOpportunities'] if x['actualSuffixPopulationImprovement']],'reserveAlternatives':[x['key'] for x in p['matchedSuffixOpportunities'] if x['actualSuffixReserveImprovement']],'authoredFourTickPopulationAlternatives':[x['key'] for x in p['authoredFourTickOpportunities'] if x['authored4PopulationImprovement']]} for r in rows for p in r['positions'] if p['matchedSuffixOpportunities'] or p['authoredFourTickOpportunities']]}

LIMITS=['Retrospective diagnostic on four completed six-turn games. No model calls, fitting, policy modification or production admission.','Actual recorded action/tick replay must match every archived state. Alternative matched suffix holds later actual orders fixed; an illegal later order is reported, never substituted. It is not an independent game or proof that later actors would behave identically.','Exact authored replay begins at the archived real state and uses the original GS04B authored policies for one and four ticks. It is privileged conditional truth, not the actual future. Hypotheses use GS04B1 observation-only construction and the same authored policies. Missing hypothetical actions or replay errors are reported; applied advisor parity is mandatory.','Capital population improvement and componentwise local reserve improvement are diagnostics, not new weights or decision rules. Fleet, territory and original objective tradeoffs are preserved. Positions in a turn are correlated; opportunities are not additive avoided deaths.','Original-capital comparisons require retained initial capital ownership and no lower endpoint territory. Endpoint measures do not certify survival. World counters include opponents; local action/tick deltas are separate.','For non-advised roles, GS04B1 forecast arithmetic is newly reconstructed for diagnosis; it is not proof that AB received those particular domain scores. Actual AB scores are taken from saved decisions. Applied forecast and coordinator parity are checked for every advised decision.']

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--gs04b3',required=True,type=Path);p.add_argument('--gs04b',required=True,type=Path);p.add_argument('--root',required=True,type=Path);p.add_argument('--max-turns',type=int,default=24);a=p.parse_args(argv);need(1<=a.max_turns<=24,'INVALID_TURN_BUDGET');src,fit,root=[x.resolve() for x in (a.gs04b3,a.gs04b,a.root)];need(all(root!=s and root not in s.parents and s not in root.parents for s in (src,fit)),'OUTPUT_MUST_BE_SEPARATE');need(src.is_dir() and fit.is_dir(),'SOURCE_DIRECTORY_MISSING')
    with ExitStack() as st:
        for s in (src,fit,root):st.enter_context(G.H.lock(s))
        try:
            p,r,law=verify_sources(G,src,fit);rounds=source_rounds(G,src,p,r);need(len(rounds)==24,'ROUND_COUNT_DRIFT');plan={'schema':SCHEMA,'sourcePlanHash':A.digest(p),'sourceSummarySHA':A.sha(src/'summary-report.json'),'law':law,'sources':{'runner':A.sha(__file__),'bridge':A.sha(JS)},'rounds':[{'id':q['id'],'inputHash':A.digest(q)} for q in rounds]};A.seal(root/'plan.json',plan);binding=A.digest(plan);done=[];new=0
            for q in rounds:
                f=root/'rounds'/f"{q['id']}.json";f.parent.mkdir(parents=True,exist_ok=True)
                if f.exists():z=read_sealed(G,f,binding);need(z['inputHash']==A.digest(q),'AUDIT_CACHE_DRIFT');summary=summarize_round(q,z['replay'])
                else:
                    if new>=a.max_turns:break
                    replay=invoke(q['request']);summary=summarize_round(q,replay);G.M.sealed(f,binding,{'inputHash':A.digest(q),'replay':replay});new+=1
                done.append(summary);log('ROUND',len(done),24,q['id'],'population opportunity positions',sum(any(x['actualSuffixPopulationImprovement'] for x in p['matchedSuffixOpportunities']) for p in summary['positions']))
                A.write(root/'summary-report.json',{'schema':SCHEMA,'status':'COMPLETE' if len(done)==24 else 'PARTIAL','planHash':binding,'sourcePlanHash':A.digest(p),'roundsComplete':len(done),'newRoundsThisInvocation':new,'newModelCalls':0,**aggregate(done),'limitations':LIMITS,'liveAdmitted':False})
                A.write(root/'opportunity-details.json',{'rounds':done})
            log('COMPLETE' if len(done)==24 else 'BUDGET_PAUSE',root/'summary-report.json');return 0
        except KeyboardInterrupt:return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
