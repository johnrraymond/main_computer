"""GS04B3B: frozen Wide logistics representation screen, on sealed commerce audits."""
from __future__ import annotations
import argparse, os, traceback, json
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04b3a as A0
X=A0.X; R=X.R; B=X.B; need=A0.need
SCHEMA='nanojev.gs04b3b.logistics-advisor.v1'
PARENT='e2131d30eb867b107ee760feb8dac44b543c9a76a277d0b6aa3ea8627f437b7c'
MODES=('scalar','probability','trajectory')
FIELDS=('capitalPopulation','capitalFood','capitalEnergy')
CAP=400; WEIGHT=.5; TURN=3; SHUFFLES=32

def log(*a): print('GS04B3B',*a,flush=True)
def sign(x):return np.where(x>R.EPS,1.,np.where(x<-R.EPS,0.,.5))
def array(c):
    need(all(h['status']=='OK' for h in c['forecast']),'INCOMPLETE_FORECAST')
    x=np.asarray([[ [v[k] for k in FIELDS] for v in h['checkpoints']] for h in c['forecast']],float)
    need(x.shape==(2,2,3) and np.isfinite(x).all(),'FORECAST_SHAPE_DRIFT');return x

def make_case(q,p,d,view):
    keys=d['legalKeys'];need(p['role']=='commerce' and d['actor']==5 and p['actor']==5 and [z['key'] for z in p['candidates']]==keys and [z['key'] for z in view['candidates']]==keys,'COMMERCE_LEGAL_SET_DRIFT')
    ab=d['scores'];n=len(keys);need(len(ab)==n and n>1 and keys[int(np.argmax(ab))]==d['selected'] and d['appliedPolicy']=='AB','AB_SOURCE_DRIFT')
    x=np.asarray([array(z) for z in p['candidates']]);i=keys.index(d['selected']);ref=x[i];diff=x-ref
    # Pure observation-derived forecast values. No suffix, true-state trajectory or replay labels enter prompts.
    pre='Strategic simulation. Capital logistics under two equally weighted observation-based hypotheses H0 and H1, not actual futures. Each row is [capital population, local food stock, local energy stock]. Each hypothesis contains tick 1 and tick 4. Higher values favor local sustainability, but are not the entire strategic objective. '
    rows={k:[] for k in MODES}
    for j,key in enumerate(keys):
        context=pre+'Candidate '+key+': '+json.dumps(x[j].tolist(),separators=(',',':'))+'. Reference '+keys[i]+': '+json.dumps(ref.tolist(),separators=(',',':'))+'. '
        questions={'scalar':'What is the mean candidate capital population at tick 4 across H0 and H1? Numerical answer:', 'probability':'At tick 4, across the two hypotheses and three components, what fraction of the six candidate versus reference component comparisons favors the candidate? Count a tie as one half. Answer from 0 to 1:', 'trajectory':'Across both hypotheses, both checkpoints and all three components, what fraction of the twelve candidate versus reference component comparisons favors the candidate? Count a tie as one half. Answer from 0 to 1:'}
        for m in MODES:rows[m].append([j,'matched_scalar',context+questions[m]])
    forecast={'scalar':x[:,:,1,0].mean(1).tolist(),'probability':sign(diff[:,:,1,:]).mean((1,2)).tolist(),'trajectory':sign(diff).mean((1,2,3)).tolist()}
    return {'id':q['id'],'seed':q['spec']['seed'],'world':q['spec']['id'],'stateHash':view['stateHash'],'keys':keys,'AB':ab,'anchor':i,'view':view,'rows':rows,'forecast':forecast,'forecastValues':x.tolist()}

def capture(c,m,cap,budget):
    rows=c['rows'][m];start=cap.calls;cost=cap.cost(rows);need(start+cost<=budget,'WHOLE_MODE_BUDGET_EXCEEDED')
    _,detail,_,hashes=cap.score(c['view'],'A',rows,None);v=np.asarray(detail['wide'],float);need(v.shape==(len(c['keys']),) and np.isfinite(v).all(),'BAD_WIDE_SCORE')
    need(cap.calls-start<=cost and cap.calls<=budget,'CALL_COUNT_DRIFT');return {'id':c['id'],'stateHash':c['stateHash'],'keys':c['keys'],'mode':m,'scores':v.tolist(),'tokenHashes':hashes,'modelCalls':cap.calls-start}

def ranks(v):return R.ranks(v)
def blend(arms):return np.mean([ranks(v) for v in arms],axis=0)
def arm_scores(c,gpu):
    ab=np.asarray(c['AB']);center=B.centered(ab);out={'AB':ab}
    for kind,vs in [('Wide',gpu),('forecast',c['forecast'])]:
        for m in (*MODES,'blend'):
            v=blend([vs[k] for k in MODES]) if m=='blend' else vs[m];out[kind+'-'+m]=v;out['AB+'+kind+'-'+m]=center+WEIGHT*B.centered(v)
    return out

def truth_arrays(p):
    need(all(z['truth']['status']=='OK' for z in p['candidates']),'INCOMPLETE_TRUTH')
    x=[z['truth']['checkpoints'] for z in p['candidates']];y=np.asarray([[ [v[k] for k in FIELDS] for v in a] for a in x],float);return x,y

def outcome(c,p,scores):
    x,y=truth_arrays(p);i=int(np.argmax(R.stable(scores)));a=c['anchor'];v=x[i][-1];ref=x[a][-1];z=p['candidates'][i]['suffix'];base=p['candidates'][a]['suffix'];need(base['status']=='OK','BASE_SUFFIX_DRIFT')
    safe=lambda k: [min(t[k] for t in row) for row in x]
    cp=safe('minCapitalHeld');tt=safe('minTerritory');u=np.asarray([row[-1]['utility'] for row in x]);maxpop=float(y[:,1,0].max())
    suffix=None if z['status']!='OK' else {k:z['afterTick'][k]-base['afterTick'][k] for k in (*FIELDS,'capitalHeld','territory','fleet')}
    return {'selected':c['keys'][i],'scores':R.stable(scores).tolist(),'utilityRegret':float(u.max()-u[i]),'populationRegret':maxpop-v['capitalPopulation'],'terminal':{k:v[k] for k in (*FIELDS,'capitalFleet','fleet','territory','utility')},'deltaFromAB':{k:v[k]-ref[k] for k in (*FIELDS,'capitalFleet','fleet','territory','utility')},'avoidableCapitalLoss':cp[i]<max(cp),'avoidableTerritoryLoss':tt[i]<max(tt),'suffixStatus':z['status'],'suffixDeltaFromAB':suffix}

def assess(cases,positions,captures):
    need(len(cases)==len(positions)==len(captures)>0,'ASSESSMENT_COUNT_DRIFT');ds=[]
    for c,p,gpu in zip(cases,positions,captures):
        need(set(gpu)==set(MODES) and all(np.asarray(gpu[m]).shape==(len(c['keys']),) and np.isfinite(gpu[m]).all() for m in MODES),'CAPTURE_SHAPE_DRIFT')
        x,y=truth_arrays(p);a=c['anchor'];delta=y-y[a];exact={'scalar':y[:,1,0],'probability':sign(delta[:,1,:]).mean(1),'trajectory':sign(delta).mean((1,2))};opts=arm_scores(c,gpu)
        # Offline privileged controls only, not candidates for live policy.
        for m,v in exact.items():opts['exact-'+m]=v;opts['AB+exact-'+m]=B.centered(c['AB'])+WEIGHT*B.centered(v)
        opts['AB+exact-blend']=B.centered(c['AB'])+WEIGHT*B.centered(blend(list(exact.values())))
        arms={k:outcome(c,p,v) for k,v in opts.items()};rng=np.random.default_rng(c['seed']*17+sum(map(ord,c['id'])));sh={}
        for kind,vs in [('Wide',gpu),('forecast',c['forecast'])]:
            v=B.centered(blend([vs[k] for k in MODES]));sh[kind]=[outcome(c,p,B.centered(c['AB'])+WEIGHT*v[rng.permutation(len(v))]) for _ in range(SHUFFLES)]
        # Score each neural/forecast representation against its matching exact target.
        spec={}
        for kind,vs in [('Wide',gpu),('forecast',c['forecast']),('AB',{m:c['AB'] for m in MODES}),('constant',{m:np.zeros(len(c['keys'])) for m in MODES})]:
            for m in MODES:spec[kind+'-'+m]=B.advisor_metrics({'truth':{'target':exact[m]}},B.centered(vs[m]),'target')
        ds.append({'id':c['id'],'seed':c['seed'],'world':c['world'],'legalActions':len(c['keys']),'arms':arms,'shuffled':sh,'specialists':spec})
    def aggregate(z):
        def summarize(a):
            suff=[d['suffixDeltaFromAB'] for d in a if d['suffixDeltaFromAB'] is not None]
            return {'positions':len(a),'meanUtilityRegret':float(np.mean([d['utilityRegret'] for d in a])),'meanPopulationRegret':float(np.mean([d['populationRegret'] for d in a])),'meanTerminalDeltaFromAB':{k:float(np.mean([d['deltaFromAB'][k] for d in a])) for k in a[0]['deltaFromAB']},'avoidableCapitalLosses':sum(d['avoidableCapitalLoss'] for d in a),'avoidableTerritoryLosses':sum(d['avoidableTerritoryLoss'] for d in a),'suffixComparable':len(suff),'suffixPopulationImproved':sum(d['capitalPopulation']>0 for d in suff),'suffixPopulationWorse':sum(d['capitalPopulation']<0 for d in suff),'meanSuffixDeltaFromAB':{k:float(np.mean([d[k] for d in suff])) for k in suff[0]} if suff else None}
        out={k:summarize([d['arms'][k] for d in z]) for k in z[0]['arms']}
        for kind in ('Wide','forecast'):out['AB+shuffled-'+kind+'-blend']=summarize([a for d in z for a in d['shuffled'][kind]])
        return out
    spec={}
    for k in ds[0]['specialists']:
        z=[d['specialists'][k] for d in ds];inf=[v for v in z if v['informativePairs']];spec[k]={'informativePositions':len(inf),'meanPairAccuracy':float(np.mean([v['pairAccuracy'] for v in inf])) if inf else None,'meanDomainRegret':float(np.mean([v['selectedDomainRegret'] for v in z]))}
    return {'decisionResults':aggregate(ds),'bySeed':{str(s):aggregate([d for d in ds if d['seed']==s]) for s in sorted({d['seed'] for d in ds})},'specialistResults':spec,'decisions':ds,'liveAdmitted':False}

LIMITS=['Retrospective turn-three commerce screen in four archived worlds, two correlated matched seeds. Turn chosen after observing shortage onset, not independent qualification.','All legal candidates, three frozen Wide numerical questions, no generated text, training, scripted shipments or game-law edits. Each complete representation/case is checkpointed, at most 400 new GPU calls per invocation.','Scalar measures terminal population. Probability and trajectory count componentwise comparisons of local population, food and energy versus AB reference. They are not calibrated probabilities or complete logistics objectives; no explicit production/consumption rate estimate is introduced.','Forecasts use archived observation-only hypotheses, with authored continuation. Exact and actual recorded-suffix counterfactuals are offline diagnostics. Illegal suffixes are excluded and counted; no replacement actions.','Fixed residual .5 retained as screen; compare forecast arithmetic and privileged exact advice, and 32 shuffled blend permutations. Report tradeoffs, not a new imposed priority or automatic admission.']

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D;p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04b','gs04b3','gs04b3a','root'):p.add_argument('--'+k,required=True,type=Path)
    p.add_argument('--stage',choices=('prepare','run'),default='run');p.add_argument('--max-new-calls',type=int,default=CAP);a=p.parse_args(argv);need(1<=a.max_new_calls<=CAP,'INVALID_BUDGET')
    src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];gs04,fit,game,audit,root=[getattr(a,k).resolve() for k in ('gs04','gs04b','gs04b3','gs04b3a','root')];sources=(*src,gs04,fit,game,audit);need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE');need(all(s.is_dir() for s in sources),'SOURCE_DIRECTORY_MISSING')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');p,r,law=A0.verify_sources(G,game,fit);gs=A.read(gs04/'plan.json');need(p['gs04PlanHash']==A.digest(gs) and gs['captureIdentity']==identity and gs['priorPlan']==A.digest(pp) and gs['priorReportSHA']==A.sha(src[0]/'full-report.json'),'MODEL_SOURCE_DRIFT');rounds=A0.source_rounds(G,game,p,r);ap=A.read(audit/'plan.json');ar=A.read(audit/'summary-report.json');ak=A.digest(ap)
            need(ak==PARENT and ar['schema']==A0.SCHEMA and ar['status']=='COMPLETE' and ar['planHash']==ak and ap['sourcePlanHash']==A.digest(p) and ap['sourceSummarySHA']==A.sha(game/'summary-report.json') and ap['law']==law and ap['sources']=={'runner':A.sha(A0.__file__),'bridge':A.sha(A0.JS)},'AUDIT_PARENT_DRIFT')
            need(ap['rounds']==[{'id':q['id'],'inputHash':A.digest(q)} for q in rounds],'AUDIT_ROUND_PLAN_DRIFT');cases=[];positions=[]
            for q in rounds:
                if q['turn']!=TURN:continue
                z=A0.read_sealed(G,audit/'rounds'/f"{q['id']}.json",ak);need(z['inputHash']==A.digest(q),'AUDIT_RECEIPT_DRIFT');replay=z['replay'];A0.summarize_round(q,replay)
                i=next(i for i,d in enumerate(q['decisions']) if d['actor']==5);d=q['decisions'][i];state=q['request']['state'] if i==0 else q['request']['actions'][i-1]['after'];pos=next(t for t in replay['positions'] if t['actor']==5);view=G.rpc(state,5,root);need(view['observationHash']==d['observationHash'],'OBSERVATION_DRIFT');cases.append(make_case(q,pos,d,view));positions.append(pos)
            need(len(cases)==4 and {c['seed'] for c in cases}==set(X.SEEDS),'SCREEN_SET_DRIFT');total=len({row[2] for c in cases for m in MODES for row in c['rows'][m]});need(all(len({r[2] for r in c['rows'][m]})<=CAP for c in cases for m in MODES),'MODE_EXCEEDS_HARD_CAP')
            plan={'schema':SCHEMA,'auditPlanHash':ak,'auditReportSHA':A.sha(audit/'summary-report.json'),'gamePlanHash':A.digest(p),'priorPlanHash':A.digest(pp),'captureIdentity':identity,'sourceHashes':{'runner':A.sha(__file__),'audit':A.sha(A0.__file__)},'casesHash':A.digest(cases),'modes':list(MODES),'weight':WEIGHT,'turn':TURN,'uniquePromptUpperBound':total};A.seal(root/'plan.json',plan);key=A.digest(plan);A.seal(root/'cases.json',{'cases':cases});A.write(root/'prepare-report.json',{'status':'READY','planHash':key,'cases':[{'id':c['id'],'legalActions':len(c['keys'])} for c in cases],'uniquePromptUpperBound':total});log('PREPARED',len(cases),'positions',total,'new calls upper bound')
            if a.stage=='prepare':return 0
            import torch
            need(str(pp['device']).lower().startswith('cuda') and torch.cuda.is_available(),'CUDA_REQUIRED');features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native;os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])));scored=[];committed=0
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');cap=G.Capture(head,identity,pp['context'],feature,fits)
                for prompt in sorted({row[2] for c in cases for m in MODES for row in c['rows'][m]}):cap.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                for c in cases:
                    v={}
                    for m in MODES:
                        f=root/'capture'/f"{c['id']}-{m}.json";f.parent.mkdir(parents=True,exist_ok=True)
                        if f.exists():z=G.M.sealed(f,key)
                        else:
                            cost=cap.cost(c['rows'][m])
                            if cap.calls+cost>a.max_new_calls:A.write(root/'summary-report.json',{'schema':SCHEMA,'status':'BUDGET_PAUSE','planHash':key,'newCallsThisInvocation':cap.calls,'completedCases':len(scored),'nextMode':m,'nextModeCost':cost});log('BUDGET_PAUSE',c['id'],m,cost);return 0
                            z=G.M.sealed(f,key,capture(c,m,cap,a.max_new_calls))
                        need(all(z[k]==c[k] for k in ('id','stateHash','keys')) and z['mode']==m,'CAPTURE_DRIFT');v[m]=z['scores'];committed+=z['modelCalls'];log('CAPTURE',c['id'],m,'calls',cap.calls)
                    scored.append(v)
                calls=cap.calls
            result={'schema':SCHEMA,'status':'COMPLETE','qualification':'RETROSPECTIVE_LOGISTICS_SCREEN','planHash':key,'newCallsThisInvocation':calls,'committedNewModelCalls':committed,'uniquePromptUpperBound':total,**assess(cases,positions,scored),'limitations':LIMITS};A.write(root/'summary-report.json',result);log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
