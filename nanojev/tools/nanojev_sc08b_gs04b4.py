"""GS04B4: matched sustained gameplay with frozen D2 commerce compositions."""
from __future__ import annotations
import argparse,json,os,shutil,subprocess,time,traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04a2 as W
from tools import nanojev_sc08b_gs04b3d1 as E
from tools import nanojev_sc08b_gs04b3d2 as D2
from tools import strategic_composition as S
D,C,R,need=E.D,E.C,E.R,E.need
JS=Path(__file__).with_name('sc08b_gs04b4.js')
SCHEMA='nanojev.gs04b4.sustained-composition-gameplay.v1'
D2_PLAN='f002742ef3bbc17add463440292c38d3e7fade948dd627d9476eb8ea1de7c678'
SEEDS=(62027013,62027014)
POLICIES=('AB','math-utility','math-geometry','utility+bottleneck-50','AB+geometry','AB+math+Wide-geometric')
SOURCES=('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04b3d1','gs04b3d2')
DELTAS=('territory','fleet','population','capacity','effectiveCapacity','legitimacy','technology','inventory','credits','unrest','damage','pacts','activeRoutes')
LIMITS=['Fresh matched seeds, focal seat zero, fixed institutional and mobilization opponents. This tests sustained gameplay, not adaptive opponent switching or strategic diversity qualification.',
 'Only commerce receives D2 advice; other focal institutions retain AB. No new training, learned weights, action pruning, crisis classifier, law edits or privileged forecast. All legal candidates considered.',
 'Forecasts use the two observation-only authored continuations, not actual futures or exhaustive minimax. Fixed D2 ranks and exact scalar prompt reused. If geometric examination is noninformative, explicitly use AB+geometry and log that choice; no silent projection fallback.',
 'Compare realized common completed turns; world event counters include all civilizations. Initial capital identifiers are fixed even if lost. No automatic winner or production admission.',
 'Default 15 turns, checkpoints each action/tick; no mandatory invocation budget pauses. Optional explicit per-invocation ceiling stops before committing an incomplete decision. Interrupted in-flight inference can be repeated.']

def log(*args):print('GS04B4',*args,flush=True)
def specs():
    return [{'id':f'{s}-{p}','seed':s,'universe':str(s),'policy':p,'scenario':'heldout','policies':{'0':p,'1':'institutional','2':'mobilization'}} for s in SEEDS for p in POLICIES]
def verify_parent(G,repair,d2,identity):
    A=G.A;p=A.read(d2/'plan.json');r=A.read(d2/'summary-report.json');q=A.read(repair/'plan.json');z=A.read(repair/'summary-report.json');key=A.digest(p);dk=A.digest(q)
    need(key==D2_PLAN and p['schema']==D2.SCHEMA and r['schema']==D2.SCHEMA and r['status']=='COMPLETE' and r['planHash']==key and r['historicalParity'] and r['allInvariancePass'] and not r['liveAdmitted'],'D2_NOT_QUALIFIED_SOURCE')
    need(dk==D2.REPAIR_PLAN and q['captureIdentity']==identity and z['status']=='COMPLETE' and z['planHash']==dk and p['repairPlanHash']==dk and p['repairReportSHA']==A.sha(repair/'summary-report.json'),'D1_SOURCE_DRIFT')
    need(p['sources']=={k:A.sha(v) for k,v in [('runner',D2.__file__),('composition',S.__file__),('transfer',D2.T.__file__)]},'D2_IMPLEMENTATION_DRIFT')
    need(q['sourceHashes']=={k:A.sha(v) for k,v in [('runner',E.__file__),('previousRunner',D.__file__),('parent',C.__file__),('adapter',D.H1.__file__),('rank',R.__file__),('ridge',D.B.__file__)]},'D1_IMPLEMENTATION_DRIFT')
    law={k:A.sha(D.B.LAB/k) for k in ('lab.js','planning.js','policy.js')};need(p['law']==q['law']==law,'LAW_DRIFT')
    for name,field in [('cpu','cpuResults'),('matched','matchedResults')]:
        a=C.A0.read_sealed(G,d2/f'{name}-assessment.json',key);need(a['decisionResults']==r[field],'D2_ASSESSMENT_DRIFT')
    for k,expected in {'AB':(2.1445,1.75),'math-utility':(.134,1.5),'math-geometry':(2.5395,.25),'utility+bottleneck-50':(.651,1.),'AB+geometry':(1.6145,.75),'AB+math+Wide-geometric':(1.5295,.25)}.items():
        v=r['matchedResults'][k];need(np.allclose([v['meanUtilityRegret'],v['meanPopulationRegret']],expected,rtol=0,atol=1e-9),'D2_COMPARATOR_DRIFT '+k)
    return {'D2PlanHash':key,'D2ReportSHA':A.sha(d2/'summary-report.json'),'D1PlanHash':dk,'D1ReportSHA':A.sha(repair/'summary-report.json'),'law':law,'historicalMatched':{k:r['matchedResults'][k] for k in POLICIES}}

def project(state,actor,keys,ids):
    p=subprocess.run(['node',str(JS)],input=json.dumps(dict(state=state,actor=actor,keys=keys,capitalIDs=ids),allow_nan=False).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=300)
    need(p.returncode==0,'LIVE_PROJECTION_FAILED '+p.stderr.decode('utf8','replace')[-3000:]);z=json.loads(p.stdout);cs=z['candidates'];need([v['key'] for v in cs]==keys and all(set(v)=={'key','forecast'} and len(v['forecast'])==2 for v in cs),'FORECAST_CANDIDATE_DRIFT')
    x=np.asarray([[D.faculties(h,ids) for h in c['forecast']] for c in cs]);u=np.asarray([[h['trace'][-1]['utility'] for h in c['forecast']] for c in cs]);need(x.shape==(len(keys),2,4,7),'FORECAST_TENSOR_DRIFT');return x,u

def wide_rows(keys,x):
    # Same D1 geometric-scalar prompts; no new representations or action names.
    p={'geometric':S.panels(x)['geometric']};pre='Strategic simulation. Two equally weighted observation-based hypotheses. Each row gives four successive ticks; integer capability scores from 0 to 1000, higher is better. These are conditional projections, not actual futures. '
    return [[i,'matched_scalar',pre+'Geometric capability panels: candidate '+json.dumps(p['geometric'][i].tolist(),separators=(',',':'))+'. What is the mean of the eight candidate scores? Numerical answer:'] for i in range(len(keys))]

def compose(policy,x,u,ab=None,wide=None):
    s=S.features(x,u)
    if ab is not None:s['AB']=S.vector(ab)
    f=S.fixed(s)
    if policy=='AB+math+Wide-geometric':
        need(wide is not None and ab is not None,'MISSING_NEURAL_INPUT');return .5*S.ranks(ab)+.375*f['utility+geometry-50']+.125*S.ranks(wide)
    return f[policy]

def decision(G,H,w,view,actor,cap,budget,archive,forecast=project):
    keys=[v['key'] for v in view['candidates']];n=len(keys);need(n>0 and len(set(keys))==n,'LEGAL_SET_DRIFT');policy=w.policy if actor==5 and n>1 else 'AB'
    if policy=='AB':
        d=W.score_learned(G,H,view,w.state,actor,w.frames,'AB',cap,budget,archive,{})
        if 'pause' not in d:d.update(appliedPolicy='AB',composition=None)
        return d
    ids=[s['id'] for s in w.init['state']['systems'] if s['owner']==0 and s['kind']=='capital'];need(ids,'NO_INITIAL_CAPITAL')
    x,u=forecast(w.state,actor,keys,ids);s=S.features(x,u);math_only=policy in ('math-utility','math-geometry','utility+bottleneck-50');start=cap.calls
    if math_only:
        d={'scores':[],'modelCalls':0,'components':{},'prompts':[],'tokenHashes':[],'anchor':None,'archivedBaselineReuse':False};ab=None
    else:
        # Preflight the complete AB + possible Wide inference deck before executing either.
        rows,_=G.prompt_set(view,'AB',G.A.digest([G.A.digest(w.state),actor]))
        # Conservative cost includes all Wide rows. The gate below uses the original AB prompt reference.
        extra=wide_rows(keys,x) if policy=='AB+math+Wide-geometric' else []
        cost=cap.cost(([] if (G.A.digest(w.state),actor) in archive else rows)+extra)
        if cap.calls+cost>budget:return {'pause':f'complete composition requires at most {cost} new calls; {budget-cap.calls} remain'}
        if hasattr(cap,'N'):
            for _,_,p in extra:cap.N.native_ids(cap.h.tok,p,[],0,special=True,max_length=cap.context)
        d=W.score_learned(G,H,view,w.state,actor,w.frames,'AB',cap,budget,archive,{})
        if 'pause' in d:return d
        ab=d['scores']
    applied=policy;gate=None;wide=None;wr=[];wh=[]
    if policy=='AB+math+Wide-geometric':
        ref=D.H1.anchor_index({'keys':keys,'anchor':d['anchor'],'rows':d['prompts']});need(ref is not None,'REFERENCE_DRIFT');gate=E.discrimination(S.panels(x)['geometric'].mean((1,2)),ref)
        if gate['pass']:
            wr=wide_rows(keys,x);_,detail,_,wh=cap.score(view,'A',wr,None);wide=W.finite(detail['wide'],n).tolist()
        else:applied='AB+geometry'
    values=W.finite(R.stable(compose(applied,x,u,ab,wide)),n);need(cap.calls<=budget,'CALL_BUDGET_DRIFT')
    d.update(scores=values.tolist(),modelCalls=cap.calls-start,appliedPolicy=applied,composition={'requestedPolicy':policy,'gate':gate,'forecastScores':{k:v.tolist() for k,v in s.items()},'faculties':x.tolist(),'utilityHypotheses':u.tolist(),'wideScores':wide,'widePrompts':wr,'wideTokenHashes':wh,'ABScores':ab})
    return d

def advance_turn(G,H,w,cap,budget,archive,forecast=project):
    goal=min(w.turns*19,((w.step//19)+1)*19)
    while w.step<goal:
        step=w.step+1;t,j=divmod(step-1,19);state=w.state;prev=G.A.digest(state);started=time.monotonic()
        if j==18:
            r=G.G.rpc({'op':'tick','state':state},w.root);new=r['state'];item={'kind':'tick','measurement':G.G.snapshot(new,r['summary'])}
        else:
            actor=(j+t)%18;pol=W.policy_for(actor,w.policy)
            if actor<6:
                view=G.rpc(state,actor,w.root);keys=[c['key'] for c in view['candidates']];d=decision(G,H,w,view,actor,cap,budget,archive,forecast)
                if 'pause' in d:return w.report('BUDGET_PAUSE',d['pause'])
            else:
                view=G.G.rpc({'op':'gs-control','state':state,'actor':actor,'policy':pol},w.root);keys=view['rootKeys'];d={'scores':R.stable(view['scores']).tolist(),'modelCalls':0,'components':{},'prompts':[],'tokenHashes':[],'anchor':None,'appliedPolicy':pol,'composition':None}
            v=W.finite(d['scores'],len(keys));i=int(np.argmax(v));r=G.G.rpc({'op':'apply','state':state,'actor':actor,'key':keys[i],'keys':keys,'scores':v.tolist(),'stateHash':view['stateHash']},w.root);new=r['state'];d.update(actor=actor,turn=t+1,policy=pol,source='control' if actor>=6 or len(keys)==1 else ('mathematical' if d['appliedPolicy'] in ('math-utility','math-geometry','utility+bottleneck-50') else 'inferred'),selected=keys[i],legalKeys=keys,receipt=r['receipt'],numericCandidateEvaluations=len(keys),decisionSeconds=time.monotonic()-started,selectedPlan=None,observationHash=view['observationHash']);item={'kind':'action','decision':d}
        item.update(step=step,previous=prev,stateDigest=G.A.digest(new),state=new);w.commit(item)
    log('TURN',w.spec['id'],len(w.history),'calls',cap.calls,'seat0',w.history[-1]['summary']['totals'][0]);return w.report()

def sustainability(w,turn):
    # These are observations at completed tick boundaries, not forecasts.
    z=[W.metrics(w,t) for t in range(turn+1)];local=[r['local'] for r in z]
    required=('capitalCount','capitalFood','capitalEnergy','capitalPopulation')
    need(all(all(k in r for k in required) for r in local),'LOCAL_MEASUREMENT_DRIFT')
    held=local[0]['capitalCount'];p=[r['capitalPopulation'] for r in local];q=[r['population'] for r in z]
    return {'initialCapitalCount':held,'capitalLossTurns':sum(r['capitalCount']<held for r in local[1:]),'capitalFoodZeroTurns':sum(r['capitalCount']>0 and r['capitalFood']==0 for r in local[1:]),'capitalEnergyZeroTurns':sum(r['capitalCount']>0 and r['capitalEnergy']==0 for r in local[1:]),'capitalPopulationInitial':p[0],'capitalPopulationFinal':p[-1],'capitalPopulationMinimum':min(p),'capitalPopulationDeclineTurns':sum(b<a for a,b in zip(p,p[1:])),'polityPopulationInitial':q[0],'polityPopulationFinal':q[-1],'polityPopulationMinimum':min(q),'polityPopulationDeclineTurns':sum(b<a for a,b in zip(q,q[1:])),'capitalFoodMinimum':min(r['capitalFood'] for r in local),'capitalEnergyMinimum':min(r['capitalEnergy'] for r in local)}

def summary(G,root,plan,worlds,turns,calls,status=None,reason=None):
    rows=[];pairs=[]
    for w in worlds:
        r=w.report();d=[a for a in w.actions if a.get('composition')];rows.append({k:r[k] for k in ('spec','status','turnsComplete','actionsComplete','modelCalls','archivedBaselineReuses','numericCandidateEvaluations')}|{'commerceCompositions':len(d),'wideGateSkipped':sum(a['composition']['gate'] is not None and not a['composition']['gate']['pass'] for a in d),'wideEvaluated':sum(a['composition']['wideScores'] is not None for a in d),'changedAB':sum(a['composition']['ABScores'] is not None and a['selected']!=a['legalKeys'][int(np.argmax(a['composition']['ABScores']))] for a in d),'sustainability':sustainability(w,len(w.history)),'initial':W.metrics(w,0),'finalCompletedTurn':W.metrics(w,len(w.history)),'trajectory':[W.metrics(w,t) for t in range(1,len(w.history)+1)]})
    for seed in SEEDS:
        group=[w for w in worlds if w.spec['seed']==seed];a=group[0];need(all(a.init==b.init for b in group),'MATCHED_START_DRIFT');t=min(len(b.history) for b in group)
        milestones=sorted(set([t]+[m for m in (6,15) if m<=t]));pairs.append({'seed':seed,'matchedCompletedTurns':t,'milestones':{str(m):{'outcomes':{b.policy:W.metrics(b,m) for b in group},'sustainability':{b.policy:sustainability(b,m) for b in group},'deltaFromAB':{b.policy:{k:W.metrics(b,m)[k]-W.metrics(a,m)[k] for k in DELTAS} for b in group[1:]}} for m in milestones}})
    r={'schema':SCHEMA,'qualification':'EXPERIMENTAL_SUSTAINED_GAMEPLAY_NOT_PRODUCTION_ADMISSION','status':status or ('COMPLETE' if all(w.complete for w in worlds) else 'PARTIAL'),'planHash':G.A.digest(plan),'targetTurns':turns,'newCallsThisInvocation':calls,'reason':reason,'worlds':rows,'matchedComparisons':pairs,'liveAdmitted':False,'limitations':LIMITS};G.A.write(root/'summary-report.json',r);return r

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;p=argparse.ArgumentParser(description=__doc__)
    for k in (*SOURCES,'root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--turns',type=int,default=15);p.add_argument('--max-new-calls',type=int,default=None);p.add_argument('--stage',choices=('prepare','run'),default='run');a=p.parse_args(argv);need(1<=a.turns<=30 and (a.max_new_calls is None or a.max_new_calls>0),'INVALID_TARGET_OR_CEILING');budget=float('inf') if a.max_new_calls is None else a.max_new_calls
    paths={k:getattr(a,k).resolve() for k in (*SOURCES,'root')};root=paths['root'];sources=[paths[k] for k in SOURCES];need(len(set(sources))==len(sources) and all(s.is_dir() and root!=s and root not in s.parents and s not in root.parents for s in sources),'SOURCE_OR_OUTPUT_DRIFT')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            src=sources[:8];pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');gs=A.read(paths['gs04']/'plan.json');need(gs['captureIdentity']==identity and gs['priorPlan']==A.digest(pp) and gs['priorReportSHA']==A.sha(src[0]/'full-report.json') and gs['sources']['GS04']==A.sha(G.__file__) and gs['sources']['GS04-js']==A.sha(G.JS),'GS04_SOURCE_DRIFT');parent=verify_parent(G,paths['gs04b3d1'],paths['gs04b3d2'],identity)
            ss=specs();plan={'schema':SCHEMA,'worlds':ss,'parent':parent,'modelPlanHash':A.digest(pp),'captureIdentity':identity,'gs04PlanHash':A.digest(gs),'role':'commerce','sources':{k:A.sha(v) for k,v in [('runner',__file__),('bridge',JS),('trace',C.JS),('hypotheses',C.A0.JS),('worldHarness',W.__file__),('rank',R.__file__),('composition',S.__file__),('repair',E.__file__),('faculties',D.__file__),('GS04',G.__file__),('GS04-js',G.JS)]}};A.seal(root/'plan.json',plan);worlds=[W.World(G,root/'worlds'/s['id'],plan,s,a.turns) for s in ss];archive={}
            for w in worlds:archive.update(w.baseline_records)
            summary(G,root,plan,worlds,a.turns,0);log('PREPARED',len(worlds),'worlds',a.turns,'turns')
            if a.stage=='prepare' or all(w.complete for w in worlds):return 0
            import torch
            need(str(pp['device']).lower().startswith('cuda') and torch.cuda.is_available(),'CUDA_REQUIRED');need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE');features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native;os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                need(G.D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');calls=0
                while not all(w.complete for w in worlds):
                    need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE');w=min((w for w in worlds if not w.complete),key=lambda w:(len(w.history),ss.index(w.spec)))
                    # Bound prompt-cache residency to one world-turn, preserve durable AB archive.
                    cap=G.Capture(head,identity,pp['context'],feature,fits);r=advance_turn(G,H,w,cap,budget-calls,archive);calls+=cap.calls;cap=None;archive.update(w.baseline_records);summary(G,root,plan,worlds,a.turns,calls,'BUDGET_PAUSE' if r['status']=='BUDGET_PAUSE' else None,r['reason'])
                    if r['status']=='BUDGET_PAUSE':log('EXPLICIT_BUDGET_PAUSE',w.spec['id'],r['reason']);return 0
            log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:
            if 'worlds' in locals():summary(G,root,plan,worlds,a.turns,locals().get('calls',0)+(cap.calls if locals().get('cap') is not None else 0),'INTERRUPTED','in-flight calls may repeat')
            log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
