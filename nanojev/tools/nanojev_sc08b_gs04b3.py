"""GS04B3: matched actual campaigns with frozen GS04B2B learned forecast advice."""
from __future__ import annotations
import argparse, os, shutil, time, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04b2b as Q
from tools import nanojev_sc08b_gs04a2 as W
B=Q.B; M=Q.M; P=Q.P; R=Q.R; need=Q.need
SCHEMA='nanojev.gs04b3.learned-forecast-gameplay.v1'
QUAL='EXPERIMENTAL_MATCHED_GAMEPLAY_NOT_PRODUCTION_OR_SURVIVAL_ADMISSION'
SEEDS=(62027011,62027012)
ROLES=('industry','military')
POLICIES=('AB','learned-forecast')
EXPECTED=np.array([0.07557133140317675,0.09427383111190668,0.13052176512895744,-0.018171893324536503,-0.08043135897174147,0.19511777175542652,0.09374322472771328,0.17470519008364802,-0.06459600662646911])

def log(*a):print('GS04B3',*a,flush=True)

def forecast_scores(state,actor,keys,ab,role,coef,forecast=M.forecast):
    need(role in ROLES,'UNQUALIFIED_ADVISOR_ROLE')
    x=np.asarray(forecast({'state':state,'actor':actor,'keys':keys}),float)
    need(x.shape==(len(keys),2,2,2) and np.isfinite(x).all(),'FORECAST_SHAPE_DRIFT')
    # Identical to GS04B1 forecast-scalar, then GS04B2B inputs and features.
    ev={d:x[:,:,1,j].mean(1).tolist() for j,d in enumerate(B.DOMAINS)}
    r={'AB':ab,'role':role,'evidence':{'forecast':ev}}
    pred=Q.inputs(r,'forecast');scores=R.stable(B.features(r,pred,B.DOMAINS,list(ROLES))@coef)
    return scores.tolist(),{'hypotheses':x.tolist(),'terminalDomainScores':ev,'centeredDomainRanks':{d:v.tolist() for d,v in pred.items()}}

def verify_coordinator(G,gs,br,b1,b2a,b2b):
    A=G.A;parent=P.verify_parent(G,gs,br,b1);p=A.read(b2a/'plan.json');r=A.read(b2a/'summary-report.json');q=A.read(b2b/'plan.json');s=A.read(b2b/'summary-report.json');pk=A.digest(p);qk=A.digest(q)
    need(p['schema']==P.SCHEMA and p['parent']==parent and p['gs04PlanHash']==A.digest(gs) and r['status']=='COMPLETE' and r['planHash']==pk,'B2A_PARENT_DRIFT')
    need(q['schema']==Q.SCHEMA and q['parentPlanHash']==pk and q['parentReportSHA']==A.sha(b2a/'summary-report.json') and q['sources']=={'runner':A.sha(Q.__file__),'parent':A.sha(P.__file__)} and s['status']=='COMPLETE' and s['planHash']==qk,'B2B_PARENT_DRIFT')
    need(s['fitSeeds']==list(B.SEEDS) and s['screenSeeds']==list(P.SEEDS) and not set(SEEDS)&set(s['fitSeeds']+s['screenSeeds']),'SEED_DRIFT')
    bp=A.read(br/'plan.json');mp=A.read(b1/'plan.json');cases=A.read(br/'cases.json')['cases'];plans=A.read(b1/'probe-plans.json')['plans'];train=[]
    need(bp['casesHash']==A.digest(cases) and mp['plansHash']==A.digest(plans),'FIT_PLAN_DRIFT')
    for c,z in zip(cases,plans):
        t=G.M.sealed(br/'results'/f"{c['id']}.json",A.digest(bp));need(c['id']==z['id']==t['id'] and c['keys']==t['keys'],'FIT_RECEIPT_DRIFT')
        train.append({**t,'evidence':{'forecast':{d:z['forecastControls'][d]['forecast-scalar'] for d in B.DOMAINS}}})
    need(len(train)==8 and {r['seed'] for r in train}==set(B.SEEDS),'FIT_SET_DRIFT')
    roles=sorted({r['role'] for r in train});need(roles==list(ROLES),'ROLE_ORDER_DRIFT')
    coef=B.ridge([(B.features(t,Q.inputs(t,'forecast'),B.DOMAINS,roles),B.centered(t['truth']['utility'])) for t in train]);need(np.allclose(coef,s['coordinatorCoefficients']['forecast'],rtol=0,atol=R.EPS) and np.allclose(coef,EXPECTED,rtol=0,atol=R.EPS),'FROZEN_COEFFICIENT_DRIFT')
    # Reproduce all eight previous selections and scores using sealed observations/captures,
    # before a new game is started. Prior truth is used only for the historical audit.
    scases=A.read(b2a/'cases.json')['cases'];splans=A.read(b2b/'probe-plans.json')['plans'];need(p['casesHash']==A.digest(scases) and q['plansHash']==A.digest(splans),'SCREEN_PLAN_DRIFT')
    ds={d['id']:d for d in s['decisions']};out=[];caps=[]
    for c,z in zip(scases,splans):
        f=f"{c['id']}.json";x=G.M.sealed(b2a/'capture'/f,pk);t=G.M.sealed(b2a/'results'/f,pk);caps.append(x);need(c['id']==z['id']==t['id'] and all(t[k]==x[k] for k in x),'SCREEN_RECEIPT_DRIFT')
        scores=R.stable(B.features(t,Q.inputs({'evidence':z['evidence']},'forecast'),B.DOMAINS,roles)@coef);d=B.outcome(t,scores);old=ds[c['id']]['arms']['learned-forecast'];need(d['selected']==old['selected'] and np.allclose(d['scores'],old['scores'],rtol=0,atol=R.EPS) and abs(d['regret']-old['regret'])<=R.EPS,'HISTORICAL_FORECAST_PARITY_FAILED');out.append(d)
    need(len(out)==8 and q['captureHash']==A.digest(caps),'SCREEN_CAPTURE_DRIFT');regret=float(np.mean([d['regret'] for d in out]));need(abs(regret-s['decisionResults']['learned-forecast']['meanRegret'])<=R.EPS and sum(d['optimal'] for d in out)==7,'HISTORICAL_REGRET_DRIFT')
    log('HISTORICAL_COORDINATOR_PARITY_PASS',regret,'7/8')
    return coef,{'planHash':qk,'reportSHA':A.sha(b2b/'summary-report.json'),'fitPlanHash':A.digest(bp),'fitRepresentationsPlanHash':A.digest(mp),'screenPlanHash':pk,'coefficients':coef.tolist(),'roles':roles,'historicalRegret':regret,'historicalOptimal':7}

def score(G,H,w,view,actor,cap,budget,coef,archive):
    # All roles retain the exact AB inference path. Only two trained roles receive advice.
    d=W.score_learned(G,H,view,w.state,actor,w.frames,'AB',cap,budget,archive,{})
    if 'pause' in d:return d
    keys=[c['key'] for c in view['candidates']];role=G.D.ROLES[actor%6];d['appliedPolicy']='AB';d['advisorRole']=role;d['forecastAdvice']=None
    if w.policy=='learned-forecast' and role in ROLES and len(keys)>1:
        v,e=forecast_scores(w.state,actor,keys,d['scores'],role,coef);d['components']['AB']=d['scores'];d['scores']=v;d['forecastAdvice']=e;d['appliedPolicy']='learned-forecast'
    return d

def advance_turn(G,H,w,cap,budget,coef,archive):
    goal=min(w.turns*19,((w.step//19)+1)*19)
    while w.step<goal:
        step=w.step+1;t,j=divmod(step-1,19);state=w.state;prev=G.A.digest(state);started=time.monotonic()
        if j==18:
            r=G.G.rpc({'op':'tick','state':state},w.root);new=r['state'];item={'kind':'tick','measurement':G.G.snapshot(new,r['summary'])}
        else:
            actor=(j+t)%18;pol=W.policy_for(actor,w.policy)
            if actor<6:
                view=G.rpc(state,actor,w.root);keys=[c['key'] for c in view['candidates']]
                try:d=score(G,H,w,view,actor,cap,budget,coef,archive)
                except ValueError as e:
                    if not any(k in str(e) for k in ('INCOMPLETE_','HYPOTHETICAL_FORECAST_FAILED','FORECAST_LEGAL_SET_DRIFT')):raise
                    G.A.write(w.root/'blocked-projection.json',{'stateHash':prev,'actor':actor,'error':str(e)});return w.report('BLOCKED_PROJECTION',str(e))
                if 'pause' in d:return w.report('BUDGET_PAUSE',d['pause'])
            else:
                view=G.G.rpc({'op':'gs-control','state':state,'actor':actor,'policy':pol},w.root);keys=view['rootKeys'];d={'scores':R.stable(view['scores']).tolist(),'modelCalls':0,'components':{},'prompts':[],'tokenHashes':[],'anchor':None,'appliedPolicy':pol,'forecastAdvice':None}
            v=W.finite(d['scores'],len(keys));i=int(np.argmax(v));r=G.G.rpc({'op':'apply','state':state,'actor':actor,'key':keys[i],'keys':keys,'scores':v.tolist(),'stateHash':view['stateHash']},w.root);new=r['state'];d.update(actor=actor,turn=t+1,policy=pol,source='inferred' if actor<6 and len(keys)>1 else 'control',selected=keys[i],legalKeys=keys,receipt=r['receipt'],numericCandidateEvaluations=len(keys),decisionSeconds=time.monotonic()-started,selectedPlan=None,observationHash=view['observationHash']);item={'kind':'action','decision':d}
        item.update(step=step,previous=prev,stateDigest=G.A.digest(new),state=new);w.commit(item)
    log('TURN',w.spec['id'],len(w.history),'calls',cap.calls,'seat0',w.history[-1]['summary']['totals'][0]);return w.report()

LIMITATIONS=['Experimental gameplay only, two unused seeds, same starting state and fixed opponents per pair. No production or survival admission.','Learned coordinator applies only to industry and military; other focal roles retain AB. Forced single actions need no inference. No role extrapolation, no silent forecast fallback.','Forecasts are arithmetic on two observation-only hypotheses with fixed authored continuations, not true future trajectories. No new fitting on gameplay or examination labels.','All legal actions, unchanged law, complete action/tick checkpoints. Comparison uses only matched completed turns. World event counters include all civilizations.','AB is neural and uses the existing frozen CUDA readout. Forecast arithmetic and the learned linear coordinator are CPU operations; no additional neural specialist probes.']

def summary(G,root,plan,worlds,reports,turns,calls):
    rows=[];pairs=[]
    for w in worlds:
        r=reports.get(w.spec['id']) or w.report();rows.append({k:r[k] for k in ('spec','status','reason','turnsComplete','actionsComplete','modelCalls','archivedBaselineReuses','numericCandidateEvaluations','logicalUniquePromptsByDecision')}|{'advisorDecisions':sum(d.get('appliedPolicy')=='learned-forecast' for d in w.actions),'advisorChangedAB':sum(d.get('appliedPolicy')=='learned-forecast' and d['selected']!=d['legalKeys'][int(np.argmax(d['components']['AB']))] for d in w.actions),'initial':W.metrics(w,0),'finalCompletedTurn':W.metrics(w,len(w.history)),'trajectory':[W.metrics(w,t) for t in range(1,len(w.history)+1)]})
    for seed in SEEDS:
        a,b=[w for w in worlds if w.spec['seed']==seed];need(a.init==b.init,'MATCHED_START_DRIFT');t=min(len(a.history),len(b.history));x,y=W.metrics(a,t),W.metrics(b,t);pairs.append({'seed':seed,'matchedCompletedTurns':t,'AB':x,'learnedForecast':y,'deltaForecastMinusAB':{k:y[k]-x[k] for k in ('territory','fleet','population','capacity','effectiveCapacity','legitimacy','technology','inventory','credits','unrest','damage','pacts','activeRoutes')}})
    r={'schema':SCHEMA,'qualification':QUAL,'status':'COMPLETE' if all(w.complete for w in worlds) else 'PARTIAL','planHash':G.A.digest(plan),'targetTurns':turns,'newCallsThisInvocation':calls,'worlds':rows,'matchedComparisons':pairs,'coordinator':plan['coordinator'],'limitations':LIMITATIONS,'liveAdmitted':False};G.A.write(root/'summary-report.json',r);return r

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D;p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04b','gs04b1','gs04b2a','gs04b2b','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--turns',type=int,default=2);p.add_argument('--max-new-calls',type=int,default=800);p.add_argument('--stage',choices=('prepare','run'),default='run');a=p.parse_args(argv);need(2<=a.turns<=15 and 1<=a.max_new_calls<=4000,'INVALID_TURNS_OR_BUDGET');root=a.root.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];gs04,br,b1,b2a,b2b=[getattr(a,k).resolve() for k in ('gs04','gs04b','gs04b1','gs04b2a','gs04b2b')];sources=(*src,gs04,br,b1,b2a,b2b);need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');gs=A.read(gs04/'plan.json');need(gs['captureIdentity']==identity and gs['priorPlan']==A.digest(pp) and gs['priorReportSHA']==A.sha(src[0]/'full-report.json') and gs['sources']['GS04']==A.sha(G.__file__) and gs['sources']['GS04-js']==A.sha(G.JS),'GS04_IDENTITY_DRIFT');coef,parent=verify_coordinator(G,gs,br,b1,b2a,b2b)
            specs=[{'id':f'{seed}-{pol}','universe':str(seed),'seed':seed,'policy':pol,'scenario':'heldout','policies':{'0':pol,'1':'institutional','2':'mobilization'}} for seed in SEEDS for pol in POLICIES];plan={'schema':SCHEMA,'worlds':specs,'gs04PlanHash':A.digest(gs),'coordinator':parent,'advisorRoles':list(ROLES),'sources':{k:A.sha(v) for k,v in {'runner':__file__,'worldHarness':W.__file__,'rank':R.__file__,'GS04':G.__file__,'GS04-js':G.JS,'forecast':M.__file__,'forecast-js':M.JS,'coordinator':Q.__file__,'features':B.__file__}.items()}};A.seal(root/'plan.json',plan)
            worlds=[W.World(G,root/'worlds'/s['id'],plan,s,a.turns) for s in specs];reports={w.spec['id']:w.report() for w in worlds};archive={}
            for w in worlds:archive.update(w.baseline_records)
            summary(G,root,plan,worlds,reports,a.turns,0);log('PREPARED',len(worlds),'worlds',list(SEEDS))
            if a.stage=='prepare' or all(w.complete for w in worlds):return 0
            import torch
            need(str(pp['device']).lower().startswith('cuda') and torch.cuda.is_available(),'CUDA_REQUIRED_ARCHIVED_EXECUTION_IDENTITY');need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE');features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native;os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');cap=G.Capture(head,identity,pp['context'],feature,fits)
                while not all(w.complete for w in worlds):
                    w=min((w for w in worlds if not w.complete),key=lambda w:(len(w.history),specs.index(w.spec)));r=advance_turn(G,H,w,cap,a.max_new_calls,coef,archive);archive.update(w.baseline_records);reports[w.spec['id']]=r;summary(G,root,plan,worlds,reports,a.turns,cap.calls)
                    if r['status'] in ('BUDGET_PAUSE','BLOCKED_PROJECTION'):log(r['status'],w.spec['id'],r['reason']);return 0
            log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
