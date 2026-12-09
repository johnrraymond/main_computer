"""GS04B1: strengths-aligned frozen readout bakeoff on immutable GS04B cases."""
from __future__ import annotations
import argparse,json,os,subprocess,traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04b as B
R=B.R;need=B.need
SCHEMA='nanojev.gs04b1.specialist-representations.v1'
QUAL='RETROSPECTIVE_SPECIALIST_SCREEN_NOT_LIVE_ADMISSION'
JS=Path(__file__).with_name('sc08b_gs04b1.js')
MODES=('matched_scalar','pairwise','component_probability','trajectory')
DOMAINS=B.DOMAINS
CAP=400
NEURAL=('formula-Wide','Wide-scalar','Wide-pairwise','Wide-probability','Wide-trajectory','Wide-blend')
NAMES=dict(zip(MODES,NEURAL[1:5]))

def log(*a):print('GS04B1',*a,flush=True)

def forecast(c):
    p=subprocess.run(['node',str(JS)],input=json.dumps({'state':c['state'],'actor':c['actor']},allow_nan=False).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180)
    need(p.returncode==0,'HYPOTHETICAL_FORECAST_FAILED '+p.stderr.decode('utf-8','replace')[-2000:]);f=json.loads(p.stdout)
    need([z['key'] for z in f]==c['keys'],'FORECAST_LEGAL_SET_DRIFT');x=np.asarray([z['hypotheses'] for z in f],dtype=float)
    need(x.shape==(len(c['keys']),2,2,2) and np.isfinite(x).all(),'FORECAST_SHAPE_DRIFT');return x

def anchor_index(c):
    n=len(c['keys']);a=c['anchor'];pair=[i for i,m,_ in c['rows'] if m=='pairwise'];missing=set(range(n))-set(pair)
    if isinstance(a,int) and not isinstance(a,bool) and 0<=a<n:return a
    if isinstance(a,str) and a in c['keys']:return c['keys'].index(a)
    if isinstance(a,dict):
        for k in ('index','i','candidateIndex','key'):
            v=a.get(k)
            if isinstance(v,int) and not isinstance(v,bool) and 0<=v<n:return v
            if isinstance(v,str) and v in c['keys']:return c['keys'].index(v)
    if len(missing)==1:return next(iter(missing))
    return None

def make_prompts(c,x):
    n=len(c['keys']);idx=anchor_index(c);a=idx if idx is not None else c['keys'].index('wait:-1:-1::')
    old=c['rows'];old_modes={m for _,m,_ in old}
    # Reuse the exact established GS04 AB mode/index layout, only when its structure is understood.
    # The direct Wide arms do not depend on the AB adapter.
    compatible=idx is not None and old_modes==set(MODES) and all(isinstance(i,int) and 0<=i<n for i,_,_ in old) and len({(i,m) for i,m,_ in old})==len(old)
    if compatible:
        for m in MODES:
            indices={i for i,k,_ in old if k==m};expected=set(range(n))
            if m=='pairwise':compatible=compatible and (indices==expected or indices==expected-{a})
            else:compatible=compatible and indices==expected
    prompts={};controls={}
    for j,d in enumerate(DOMAINS):
        vals=x[:,:,:,j];ref=vals[a];rows={m:[] for m in MODES};label='military security' if d=='military' else 'economic strength'
        pre=f'Strategic simulation. {label.capitalize()} score (0 to 100, higher is better). Two equally weighted observation-based hypotheses H0 and H1, not actual futures. Each row is [score at tick 1, score at tick 4]. '
        for i,k in enumerate(c['keys']):
            v=json.dumps(vals[i].tolist(),separators=(',',':'));w=json.dumps(ref.tolist(),separators=(',',':'))
            context=pre+f'Candidate {k}: {v}. Reference {c["keys"][a]}: {w}. '
            questions={
                'matched_scalar': 'What is the mean candidate score at tick 4 across H0 and H1? Numerical answer:',
                'pairwise':'Compare the mean tick 4 candidate score with the mean tick 4 reference score. Return 1 if candidate is greater, 0 if smaller, 0.5 if equal. Numerical answer:',
                'component_probability':'In the two equally weighted hypotheses at tick 4, what fraction favors the candidate over the reference? Count a tie as one half. Answer from 0 to 1:',
                'trajectory':'Across both hypotheses and both checkpoints, what fraction of the four candidate versus reference comparisons favors the candidate? Count a tie as one half. Answer from 0 to 1:'}
            for m in MODES:rows[m].append([i,'matched_scalar',context+questions[m]])
        prompts[d]={'wide':rows,'combined':[[i,m,rows[m][i][2]] for i,m,_ in old] if compatible else None}
        diff=vals-ref[None,:,:];terminal=vals[:,:,1].mean(1);sign=lambda z:np.where(z>R.EPS,1.,np.where(z<-R.EPS,0.,.5))
        controls[d]={'forecast-scalar':terminal.tolist(),'forecast-pairwise':sign(terminal-terminal[a]).tolist(),'forecast-probability':sign(diff[:,:,1]).mean(1).tolist(),'forecast-trajectory':sign(diff).mean((1,2)).tolist()}
    return {'id':c['id'],'anchorIndex':a,'BAdapter':compatible,'originalModeCounts':{m:sum(k==m for _,k,_ in old) for m in sorted(old_modes)},'prompts':prompts,'forecastControls':controls,'forecast':x.tolist()}

def all_rows(p):return [r for d in DOMAINS for m in MODES for r in p['prompts'][d]['wide'][m]]
def prompt_set(plans):return {r[2] for p in plans for r in all_rows(p)}

def capture_case(c,p,cap,budget):
    start=cap.calls;rows=all_rows(p);cost=cap.cost(rows);need(start+cost<=budget,'WHOLE_POSITION_BUDGET_EXCEEDED');n=len(c['keys']);out={};hashes={}
    for d in DOMAINS:
        group=p['prompts'][d];scores={};hh={}
        if group['combined'] is not None:
            s,detail,_,h=cap.score(c['view'],'AB',group['combined'],c['anchor'])
            need(np.allclose(s,R.blend(detail['wide'],detail['B']),atol=R.EPS,rtol=0),'SPECIALIST_AB_PARITY_DRIFT');scores['LoRA-combined']=np.asarray(detail['B'],dtype=float).tolist();hh['LoRA-combined']=h
        for m in MODES:
            _,detail,_,h=cap.score(c['view'],'A',group['wide'][m],None);scores[NAMES[m]]=np.asarray(detail['wide'],dtype=float).tolist();hh[NAMES[m]]=h
        for k,v in scores.items():need(np.asarray(v).shape==(n,) and np.isfinite(v).all(),'BAD_SPECIALIST_SCORE '+k)
        scores['Wide-blend']=np.mean([R.ranks(scores[NAMES[m]]) for m in MODES],axis=0).tolist()
        if 'LoRA-combined' in scores:scores['Wide+LoRA']=R.blend(scores['Wide-scalar'],scores['LoRA-combined']).tolist()
        out[d]=scores;hashes[d]=hh
    need(cap.calls-start<=cost and cap.calls<=budget,'NATIVE_CALL_COUNT_DRIFT');return {'id':c['id'],'stateHash':c['stateHash'],'keys':c['keys'],'scores':out,'tokenHashes':hashes,'modelCalls':cap.calls-start}

def select(train,d,arms):
    # Select on domain regret normalized by the within-position domain spread. No overall utility labels.
    def loss(k):
        z=[]
        for r in train:
            y=np.asarray(r['truth'][d]);span=float(np.ptp(y));
            if span>R.EPS:z.append(B.advisor_metrics(r,r['probes'][d][k],d)['selectedDomainRegret']/span)
        return float(np.mean(z)) if z else float('inf')
    need(any(np.ptp(r['truth'][d])>R.EPS for r in train),'NO_INFORMATIVE_FIT_DOMAIN '+d)
    return min(arms,key=lambda k:(loss(k),arms.index(k)))

def domain_summary(rows,d,k):
    q=[B.advisor_metrics(r,r['probes'][d][k],d) for r in rows];use=[x for x in q if x['informativePairs']]
    return {'positions':len(q),'informativePositions':len(use),'meanPairAccuracy':float(np.mean([x['pairAccuracy'] for x in use])) if use else None,'meanDomainRegret':float(np.mean([x['selectedDomainRegret'] for x in q]))}

def residual_fit(train,pred):
    # Keep original AB positive and unchanged. Learn only nonnegative residual advice.
    groups=[]
    for r in train:
        x=np.column_stack([B.centered(pred[r['id']][d]) for d in DOMAINS]);y=B.centered(r['truth']['utility'])-B.centered(r['AB']);groups.append((x,y))
    candidates=[np.zeros(2)]
    w=B.ridge(groups)
    if np.all(w>=0):candidates.append(w)
    for j in range(2):
        w=np.zeros(2);w[j]=max(0.,B.ridge([(x[:,j:j+1],y) for x,y in groups])[0]);candidates.append(w)
    return min(candidates,key=lambda w:float(np.mean([np.mean((x@w-y)**2) for x,y in groups])+B.LAMBDA*(w@w)))

def assess(records):
    fit=[r for r in records if r['split']=='fit'];exam=[r for r in records if r['split']=='exam'];fs=sorted({r['seed'] for r in fit});es=sorted({r['seed'] for r in exam});need(len(fs)==len(es)==2 and not set(fs)&set(es),'FIT_SPLIT_DRIFT')
    arms=list(NEURAL)
    for k in ('LoRA-combined','Wide+LoRA'):
        if all(k in r['probes'][d] for r in records for d in DOMAINS):arms.append(k)
    cross={};audit={}
    for seed in fs:
        tr=[r for r in fit if r['seed']!=seed];selected={d:select(tr,d,arms) for d in DOMAINS};audit[str(seed)]={'fitSeeds':sorted({r['seed'] for r in tr}),'selected':selected}
        for r in fit:
            if r['seed']==seed:cross[r['id']]={d:r['probes'][d][selected[d]] for d in DOMAINS}
    selected={d:select(fit,d,arms) for d in DOMAINS};w=residual_fit(fit,cross)
    shuffle={r['id']:B.shuffled(r,{d:np.asarray(cross[r['id']][d]) for d in DOMAINS}) for r in fit};ws=residual_fit(fit,shuffle)
    actual=[]
    for r in exam:
        p={d:r['probes'][d][selected[d]] for d in DOMAINS};ab=B.centered(r['AB']);x=np.column_stack([B.centered(p[d]) for d in DOMAINS]);sh=B.shuffled(r,{d:np.asarray(p[d]) for d in DOMAINS});xs=np.column_stack([B.centered(sh[d]) for d in DOMAINS]);xf=np.column_stack([B.centered(r['probes'][d]['forecast-scalar']) for d in DOMAINS]);xt=np.column_stack([B.centered(r['truth'][d]) for d in DOMAINS])
        options={'AB':r['AB'],'AB+military-fixed':ab+.5*x[:,0],'AB+economic-fixed':ab+.5*x[:,1],'AB+both-fixed':ab+.25*x.sum(1),'AB+residual':ab+x@w,'shuffled-fixed':ab+.25*xs.sum(1),'shuffled-residual':ab+xs@ws,'forecast-fixed':ab+.25*xf.sum(1),'exact-domain-fixed':ab+.25*xt.sum(1)}
        actual.append({'id':r['id'],'seed':r['seed'],'role':r['role'],'arms':{k:B.outcome(r,v) for k,v in options.items()},'domainProbes':{d:{k:B.advisor_metrics(r,v,d) for k,v in r['probes'][d].items()} for d in DOMAINS},'capitalLossOpportunity':min(r['truth']['minCapitals'])<max(r['truth']['minCapitals']),'territoryLossOpportunity':min(r['truth']['minTerritory'])<max(r['truth']['minTerritory'])})
    def aggregate(rows):
        return {k:{'positions':len(rows),'meanRegret':float(np.mean([r['arms'][k]['regret'] for r in rows])),'meanRandomRegret':float(np.mean([r['arms'][k]['randomRegret'] for r in rows])),'optimal':sum(r['arms'][k]['optimal'] for r in rows),'avoidableCapitalLosses':sum(r['arms'][k]['avoidableCapitalLoss'] for r in rows),'avoidableTerritoryLosses':sum(r['arms'][k]['avoidableTerritoryLoss'] for r in rows)} for k in rows[0]['arms']}
    return {'fitSeeds':fs,'examSeeds':es,'neuralArms':arms,'selectedOnFitOnly':selected,'crossFitAudit':audit,'residualWeights':w.tolist(),'shuffledResidualWeights':ws.tolist(),'specialistResults':{d:{k:domain_summary(exam,d,k) for k in (*arms,'AB','constant','forecast-scalar','forecast-pairwise','forecast-probability','forecast-trajectory')} for d in DOMAINS},'decisionResults':aggregate(actual),'byExamSeed':{str(s):aggregate([r for r in actual if r['seed']==s]) for s in es},'byExamRole':{k:aggregate([r for r in actual if r['role']==k]) for k in sorted({r['role'] for r in actual})},'decisions':actual}

LIMITATIONS=['Same GS04B positions and targets; examination seeds have been examined before. This is a retrospective screen, not independent admission.','Hypothetical trajectories start from the retained observation-only LabPlanning prior, restricted to the public campaign topology. They are not actual counterfactual truth. Exact forecast arithmetic controls isolate information in the supplied features from numerical extraction.','Four probe formulations: context-matched terminal scalar, pairwise mean comparison, terminal hypothesis win fraction, and two-checkpoint trajectory win fraction. They are distinct targets; domain regret evaluates transfer to actual conditional terminal component. Fractions are not calibrated probabilities.','Frozen Wide and, when the actual archived mode/index schema is compatible, existing LoRA combined ridge readout. No gradient training or generated text parsing.','Whole legal sets, no pruning. Max 400 unique new backbone evaluations per invocation; four formulations across eight positions may require a second invocation. No partial case is committed. A crash can repeat uncommitted evaluations.','Specialist arm choice uses only fit domain labels. Residual coordinator fitted on leave-one-fit-seed-out predictions with fixed positive AB contribution and nonnegative weights. Exact advice is privileged. No live policy admission.']

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04b','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');p.add_argument('--max-new-calls',type=int,default=CAP);a=p.parse_args(argv);need(1<=a.max_new_calls<=CAP,'MAX_CALLS_MUST_BE_1_TO_400');root=a.root.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];gs04=a.gs04.resolve();parent=a.gs04b.resolve();sources=(*src,gs04,parent);need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');bp=A.read(parent/'plan.json');br=A.read(parent/'summary-report.json');cases=A.read(parent/'cases.json')['cases'];binding=A.digest(bp);gs=A.read(gs04/'plan.json')
            need(bp['schema']==B.SCHEMA and br['schema']==B.SCHEMA and br['status']=='COMPLETE' and br['planHash']==binding and bp['casesHash']==A.digest(cases),'PARENT_PLAN_DRIFT')
            need(bp['gs04PlanHash']==A.digest(gs) and bp['sources']['runner']==A.sha(B.__file__) and bp['sources']['bridge']==A.sha(B.JS) and bp['sources']['GS04A1']==A.sha(R.__file__),'PARENT_SOURCE_DRIFT')
            need(all(bp['sources'][k]==A.sha(B.LAB/k) for k in ('lab.js','planning.js','policy.js')),'PARENT_LAW_DRIFT')
            need(gs['captureIdentity']==identity and gs['priorPlan']==A.digest(pp) and gs['priorReportSHA']==A.sha(src[0]/'full-report.json') and gs['sources']['GS04']==A.sha(G.__file__) and gs['sources']['GS04-js']==A.sha(G.JS),'GS04_IDENTITY_DRIFT')
            captures=[];plans=[]
            for c in cases:
                z=G.M.sealed(parent/'capture'/f"{c['id']}.json",binding);need(z['id']==c['id'] and z['stateHash']==c['stateHash'] and z['keys']==c['keys'],'PARENT_CAPTURE_DRIFT');captures.append(z);plans.append(make_prompts(c,forecast(c)))
            # If any original pairwise schema is unsupported, omit combined transfer on all positions; no inconsistent sample.
            adapter=all(q['BAdapter'] for q in plans)
            if not adapter:
                for q in plans:
                    for d in DOMAINS:q['prompts'][d]['combined']=None
            total=len(prompt_set(plans));plan={'schema':SCHEMA,'parentPlanHash':binding,'parentReportSHA':A.sha(parent/'summary-report.json'),'parentCaptureHash':A.digest(captures),'plansHash':A.digest(plans),'sources':{'runner':A.sha(__file__),'bridge':A.sha(JS)},'cases':bp['cases'],'BAdapterAllPositions':adapter,'adapterAudit':[{k:q[k] for k in ('id','anchorIndex','BAdapter','originalModeCounts')} for q in plans],'hardInvocationCeiling':CAP,'uniquePromptUpperBound':total};A.seal(root/'plan.json',plan);A.seal(root/'probe-plans.json',{'plans':plans});key=A.digest(plan);A.write(root/'prepare-report.json',{'status':'READY',**plan});log('PREPARED',len(cases),'positions',total,'unique prompts; combined adapter',adapter)
            if a.stage=='prepare':return 0
            old_features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,old_features['lora'],native,sr,old_report);del old_features,native
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            scored=[]
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');cap=G.Capture(head,identity,pp['context'],feature,fits)
                for prompt in sorted(prompt_set(plans)):cap.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                for c,q in zip(cases,plans):
                    f=root/'capture'/f"{c['id']}.json";f.parent.mkdir(parents=True,exist_ok=True)
                    if f.exists():r=G.M.sealed(f,key)
                    else:
                        cost=cap.cost(all_rows(q))
                        if cap.calls+cost>a.max_new_calls:
                            A.write(root/'summary-report.json',{'schema':SCHEMA,'qualification':QUAL,'status':'BUDGET_PAUSE','planHash':key,'completedCases':len(scored),'totalCases':len(cases),'newCallsThisInvocation':cap.calls,'nextCompleteCaseCost':cost,'remaining':a.max_new_calls-cap.calls});log('BUDGET_PAUSE',len(scored),len(cases),'next case',cost,'remaining',a.max_new_calls-cap.calls);return 0
                        r=G.M.sealed(f,key,capture_case(c,q,cap,a.max_new_calls))
                    need(r['id']==c['id'] and r['stateHash']==c['stateHash'] and r['keys']==c['keys'],'CAPTURE_DRIFT');scored.append(r);log('CAPTURE',len(scored),len(cases),c['id'],'calls',cap.calls)
                calls=cap.calls
            # Do not read any replay targets until every new score is sealed.
            records=[];parent_records=[]
            for c,q,z,orig in zip(cases,plans,scored,captures):
                t=G.M.sealed(parent/'results'/f"{c['id']}.json",binding);need(all(t[k]==orig[k] for k in orig),'PARENT_TRUTH_CAPTURE_DRIFT');parent_records.append(t)
                probes={d:{**z['scores'][d],**q['forecastControls'][d],'formula-Wide':orig['advisors'][d],'AB':orig['AB'],'constant':[0.]*len(c['keys'])} for d in DOMAINS};records.append({**t,'probes':probes})
            original=B.assess(parent_records);need(original['decisionResults']==br['decisionResults'] and original['specialistResults']==br['specialistResults'],'PARENT_REPORT_PARITY_FAILED')
            report={'schema':SCHEMA,'qualification':QUAL,'status':'COMPLETE','planHash':key,'parentPlanHash':binding,'newCallsThisInvocation':calls,'committedNewModelCalls':sum(z['modelCalls'] for z in scored),'uniquePromptUpperBound':total,'BAdapterAllPositions':adapter,'originalGS04B':{'specialistResults':br['specialistResults'],'decisionResults':br['decisionResults']},**assess(records),'limitations':LIMITATIONS};A.write(root/'summary-report.json',report);log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
