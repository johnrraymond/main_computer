"""GS04B: focused numerical advisors informing the existing decision intelligence."""
from __future__ import annotations
import argparse,json,os,subprocess,traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04a1 as R

SCHEMA='nanojev.gs04b.focused-advisors.v1'
QUAL='SEED_HELDOUT_ADVISOR_DIAGNOSTIC_NOT_LIVE_POLICY_ADMISSION'
JS=Path(__file__).with_name('sc08b_gs04b.js')
LAB=JS.parents[2]/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
SEEDS=(62027003,62027004,62027005,62027006)
HORIZON=4
CAP=400
LAMBDA=.1
DOMAINS=('military','economic')
# Both targets are existing laboratory vector components, not authored action scores.
QUESTIONS={
 'military':'Predict the terminal military security score: clamp(9 * own system count + 2 * sum(min(fleet,4*energy) at each own system) - 0.3 * total own fleet,0,100).',
 'economic':'Predict the terminal economic score: clamp(5 * total effective own capacity + 0.3 * focal actor credits - 0.25 * total own resource shortages relative to production and reserve needs,0,100). Effective capacity is max(0,capacity-floor(damage/2)). For each own system and good, shortage is max(0,3*recipe input*max(1,capacity)+reserve-stock); energy reserve is 3*ceil(fleet/4)+3, capital food reserve is 9, otherwise 0.'
}
need=R.need

def log(*args):print('GS04B',*args,flush=True)
def js(op,state,actor=None):
    req={'op':op,'state':state,'actor':actor,'horizon':HORIZON}
    p=subprocess.run(['node',str(JS)],input=json.dumps(req,allow_nan=False).encode('utf-8'),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)
    need(p.returncode==0,'ADVISOR_AUTHORITY '+p.stderr.decode('utf-8','replace')[-2000:]);return json.loads(p.stdout)

def advisor_rows(desc,domain):
    need(domain in DOMAINS,'UNKNOWN_DOMAIN')
    # The same observation, legal action order and stated continuation for both specialists.
    ctx=json.dumps(desc['context'],ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False)
    prefix=('Strategic simulation. The following is the acting institution\'s observation, not hidden state. Null means unknown. '
            'The candidate order is executed now, followed by the rest of this turn and three more ticks. Other decisions use institutional policy, '
            'except polity 2 uses mobilization. '+QUESTIONS[domain]+' Observation: '+ctx+' Candidate order: ')
    return [[i,'matched_scalar',prefix+json.dumps(o,sort_keys=True,separators=(',',':'))+' Numerical score:'] for i,o in enumerate(desc['orders'])]

def prompt_strings(cases):
    return {r[2] for c in cases for rows in [c['rows'],*c['advisors'].values()] for r in rows}

def make_case(G,state,actor,seed,split,root):
    d=js('describe',state,actor);v=G.rpc(state,actor,root);keys=[c['key'] for c in v['candidates']]
    need(keys==d['keys'] and len(keys)>1 and len(set(keys))==len(keys),'LEGAL_SET_OR_COVERAGE_DRIFT')
    sh=G.A.digest(state);rows,anchor=G.prompt_set(v,'AB',G.A.digest([sh,actor]));rows=[list(r) for r in rows]
    need([r[0] for r in rows if r[1]=='matched_scalar']==list(range(len(keys))),'AB_PROMPT_COVERAGE_DRIFT')
    return {'id':f'{seed}-t{state["t"]}-a{actor}','seed':seed,'split':split,'role':d['role'],'actor':actor,'state':state,'stateHash':sh,'view':v,'keys':keys,'rows':rows,'anchor':anchor,'advisors':{k:advisor_rows(d,k) for k in DOMAINS}}

def prepare(G,root):
    # Fixed seeds and roles. No label or inferred-score access here.
    cases=[];extra=[];skipped=[];alternatives={}
    for i,seed in enumerate(SEEDS):
        split='fit' if i<2 else 'exam';s=G.G.rpc({'op':'start','seed':seed,'scenario':'heldout','fixture':{}},root)['state']
        s1=js('advance',s)
        for actor,state in ((1,s),(2,s1)):
            cases.append(make_case(G,js('prefix',state,actor),actor,seed,split,root))
        # A predeclared cheaper military position at the first-turn boundary.
        # Used only if the complete core would exceed the hard call ceiling.
        alternatives[seed]=(s,split)
        try:extra.append(make_case(G,js('prefix',s1,0),0,seed,split,root))
        except ValueError as e:skipped.append({'seed':seed,'role':'ruler','reason':str(e)})
    if len(prompt_strings(cases))>CAP:
        revised=[]
        for c in cases:
            if c['actor']==2:
                s,split=alternatives[c['seed']];alt=make_case(G,js('prefix',s,2),2,c['seed'],split,root)
                if len(prompt_strings([alt]))<len(prompt_strings([c])):
                    skipped.append({'id':c['id'],'replacement':alt['id'],'reason':'Complete-set prompt count only'});c=alt
            revised.append(c)
        cases=revised
    n=len(prompt_strings(cases));need(n<=CAP,f'CORE_COMPLETE_LEGAL_SETS_EXCEED_BUDGET {n}')
    if len(extra)==len(SEEDS) and len(prompt_strings(cases+extra))<=CAP:cases+=extra
    else:skipped.append({'role':'ruler','reason':'Optional whole four-seed block unavailable or exceeds fixed call ceiling','uniqueCallsWithAvailableBlock':len(prompt_strings(cases+extra))})
    return cases,skipped

def capture_case(G,c,capture):
    start=capture.calls;v=c['view'];n=len(c['keys']);cost=capture.cost(c['rows']+sum(c['advisors'].values(),[]))
    need(capture.calls+cost<=CAP,'WHOLE_CASE_BUDGET_EXCEEDED')
    s,d,_,hashes=capture.score(v,'AB',c['rows'],c['anchor']);base=np.asarray(s,dtype=float)
    need(base.shape==(n,) and np.isfinite(base).all() and np.allclose(base,R.blend(d['wide'],d['B']),rtol=0,atol=R.EPS),'AB_SCORE_DRIFT')
    advisors={};token_hashes={'AB':hashes}
    for domain in DOMAINS:
        _,detail,_,hh=capture.score(v,'A',c['advisors'][domain],None);a=np.asarray(detail['wide'],dtype=float);need(a.shape==(n,) and np.isfinite(a).all(),'ADVISOR_SCORE_DRIFT');advisors[domain]=a.tolist();token_hashes[domain]=hh
    need(capture.calls-start<=cost,'CALL_COST_DRIFT')
    return {'id':c['id'],'seed':c['seed'],'split':c['split'],'role':c['role'],'stateHash':c['stateHash'],'keys':c['keys'],'AB':base.tolist(),'advisors':advisors,'tokenHashes':token_hashes,'modelCalls':capture.calls-start}

def attach_truth(c,r):
    need(c['id']==r['id'] and c['stateHash']==r['stateHash'] and c['keys']==r['keys'],'CAPTURE_CASE_DRIFT');rows=js('truth',c['state'],c['actor'])
    need([x['key'] for x in rows]==c['keys'],'TRUTH_LEGAL_SET_DRIFT')
    return dict(r,truth={k:[x[k] for x in rows] for k in (*DOMAINS,'utility','minCapitals','minTerritory')},terminal=[x['terminal'] for x in rows])

def centered(v):return R.ranks(v)-.5

def ridge(groups):
    # Each complete decision contributes equal total weight, not one weight per action.
    need(bool(groups),'NO_FIT_POSITIONS');p=groups[0][0].shape[1];a=np.eye(p)*LAMBDA;b=np.zeros(p)
    for x,y in groups:
        need(x.shape==(len(y),p) and np.isfinite(x).all() and np.isfinite(y).all(),'BAD_FIT');a+=x.T@x/len(y)/len(groups);b+=x.T@y/len(y)/len(groups)
    return np.linalg.solve(a,b)

def fit_specialists(rows):
    return {k:float(ridge([(centered(r['advisors'][k])[:,None],centered(r['truth'][k])) for r in rows])[0]) for k in DOMAINS}

def predict_specialists(r,coef):return {k:coef[k]*centered(r['advisors'][k]) for k in DOMAINS}

def advisor_metrics(r,pred,k):
    y=np.asarray(r['truth'][k],dtype=float);x=np.asarray(pred,dtype=float);pairs=np.triu_indices(len(y),1);dy=y[pairs[0]]-y[pairs[1]];dx=x[pairs[0]]-x[pairs[1]];use=np.abs(dy)>R.EPS
    return {'informativePairs':int(use.sum()),'pairAccuracy':float(np.mean(np.where(np.abs(dx[use])<=R.EPS,.5,(dx[use]*dy[use]>0).astype(float)))) if use.any() else None,'rankMAE':float(np.mean(np.abs(x-centered(y)))),'selectedDomainRegret':float(y.max()-y[int(np.argmax(R.stable(x)))])}

def features(r,pred,domains,roles):
    x=np.column_stack([centered(r['AB']),*[pred[k] for k in domains]])
    # Learn global and role-specific adjustments, all predeclared, regularized.
    return np.column_stack([x,*[x*float(r['role']==role) for role in roles]])

def shuffled(r,pred):
    rng=np.random.default_rng(int(r['seed'])*17+sum(ord(c) for c in r['id']));idx=rng.permutation(len(r['keys']));return {k:pred[k][idx] for k in DOMAINS}

def outcome(r,scores):
    s=R.stable(scores);i=int(np.argmax(s));y=np.asarray(r['truth']['utility']);c=r['truth']['minCapitals'];t=r['truth']['minTerritory'];return {'selected':r['keys'][i],'scores':s.tolist(),'regret':float(y.max()-y[i]),'randomRegret':float(y.max()-y.mean()),'optimal':bool(y.max()-y[i]<=R.EPS),'avoidableCapitalLoss':c[i]<max(c),'avoidableTerritoryLoss':t[i]<max(t)}

def assess(rows):
    fit=[r for r in rows if r['split']=='fit'];exam=[r for r in rows if r['split']=='exam'];fs=sorted({r['seed'] for r in fit});es=sorted({r['seed'] for r in exam});need(len(fs)==len(es)==2 and not set(fs)&set(es),'SEED_SPLIT_DRIFT')
    roles=sorted({r['role'] for r in fit});need(set(r['role'] for r in exam)<=set(roles),'EXAM_ROLE_DRIFT')
    cross={};audit={}
    for seed in fs:
        tr=[r for r in fit if r['seed']!=seed];cf=fit_specialists(tr);audit[str(seed)]={'fitSeeds':sorted({r['seed'] for r in tr}),'coefficients':cf};cross.update({r['id']:predict_specialists(r,cf) for r in fit if r['seed']==seed})
    final=fit_specialists(fit);test={r['id']:predict_specialists(r,final) for r in exam}
    configs={'learned-AB':((), 'normal'),'AB+military':(('military',),'normal'),'AB+economic':(('economic',),'normal'),'AB+both':(DOMAINS,'normal'),'shuffled-both':(DOMAINS,'shuffle'),'privileged-domain-control':(DOMAINS,'oracle')}
    def transform(r,p,mode):
        if mode=='shuffle':return shuffled(r,p)
        if mode=='oracle':return {k:centered(r['truth'][k]) for k in DOMAINS}
        return p
    coeff={}
    for arm,(dom,mode) in configs.items():coeff[arm]=ridge([(features(r,transform(r,cross[r['id']],mode),dom,roles),centered(r['truth']['utility'])) for r in fit])
    decisions=[]
    for r in exam:
        p=test[r['id']];arms={'AB':outcome(r,r['AB'])}
        for arm,(dom,mode) in configs.items():arms[arm]=outcome(r,features(r,transform(r,p,mode),dom,roles)@coeff[arm])
        specialist={k:{'advisor':advisor_metrics(r,p[k],k),'AB':advisor_metrics(r,centered(r['AB']),k),'constant':advisor_metrics(r,np.zeros(len(r['keys'])),k),'raw':advisor_metrics(r,centered(r['advisors'][k]),k)} for k in DOMAINS}
        decisions.append({'id':r['id'],'seed':r['seed'],'role':r['role'],'legalActions':len(r['keys']),'capitalLossOpportunity':min(r['truth']['minCapitals'])<max(r['truth']['minCapitals']),'territoryLossOpportunity':min(r['truth']['minTerritory'])<max(r['truth']['minTerritory']),'specialists':specialist,'predictedDomainRanks':{k:(v+.5).tolist() for k,v in p.items()},'arms':arms})
    def aggregate(ds):
        a={}
        for arm in ('AB',*configs):
            ar=[r['arms'][arm] for r in ds];a[arm]={'positions':len(ar),'meanRegret':float(np.mean([x['regret'] for x in ar])),'meanRandomRegret':float(np.mean([x['randomRegret'] for x in ar])),'optimal':sum(x['optimal'] for x in ar),'avoidableCapitalLosses':sum(x['avoidableCapitalLoss'] for x in ar),'capitalLossOpportunities':sum(x['capitalLossOpportunity'] for x in ds),'avoidableTerritoryLosses':sum(x['avoidableTerritoryLoss'] for x in ar),'territoryLossOpportunities':sum(x['territoryLossOpportunity'] for x in ds)}
        return a
    domain_summary={}
    for k in DOMAINS:
        domain_summary[k]={}
        for arm in ('advisor','AB','constant','raw'):
            xs=[d['specialists'][k][arm] for d in decisions];inf=[x for x in xs if x['informativePairs']];domain_summary[k][arm]={'informativePositions':len(inf),'positions':len(xs),'meanPairAccuracy':float(np.mean([x['pairAccuracy'] for x in inf])) if inf else None,'meanRankMAE':float(np.mean([x['rankMAE'] for x in xs])),'meanDomainRegret':float(np.mean([x['selectedDomainRegret'] for x in xs]))}
    return {'fitSeeds':fs,'examSeeds':es,'fitPositions':len(fit),'examPositions':len(exam),'crossFitAudit':audit,'specialistCoefficients':final,'roles':roles,'coordinatorFeatureOrder':'Centered AB rank, then included centered calibrated domain ranks; global block then one block for each listed role','coordinatorCoefficients':{k:v.tolist() for k,v in coeff.items()},'specialistResults':domain_summary,'decisionResults':aggregate(decisions),'byExamSeed':{str(seed):aggregate([x for x in decisions if x['seed']==seed]) for seed in es},'byExamRole':{role:aggregate([x for x in decisions if x['role']==role]) for role in sorted({x['role'] for x in decisions})},'decisions':decisions}

LIMITATIONS=['Focused scalar probes use frozen Wide, with independently fitted one-dimensional rank calibration; no new backbone or head gradient training.','Advisors receive the acting institution observation and candidate, never hidden state, replay labels or executed future. Scores are numeric ranks, not calibrated probabilities.','Conditional truth uses four ticks with the existing observation-only institutional/mobilization policy continuation; existing LabPlanning security and economic components and role-weighted value are the targets. This is an explicit alternate conditional benchmark, not the GS04 responsive scoring convention or an observed alternative outcome.','Whole legal sets only; core positions industry on turn one and military on turn two (or turn one only for a lower complete-set prompt count), after the scheduled authored action prefix; optional ruler block selected by prompt count only. Two fit and two exam seeds, not a population estimate.','Coordinator fit uses leave-one-fit-seed-out specialist predictions; test predictions use only fit seeds. Privileged domain control receives exact outcome component ranks offline and is not deployable.','No game-law changes, affixes, scripted advisor decisions or production/live admission.']

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');a=p.parse_args(argv);root=a.root.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];gs04=a.gs04.resolve();sources=(*src,gs04)
    need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');source=A.read(gs04/'plan.json');expected={'schema':G.SCHEMA,'seed':G.SEED,'randomSeed':G.SEED+1,'horizon':G.HORIZON,'policies':list(G.POLICIES),'priorPlan':A.digest(pp),'priorReportSHA':A.sha(src[0]/'full-report.json'),'captureIdentity':identity,'feature':sr['representations']['lora']['selectedByDev'],'sources':{**pp['sources'],'GS04':A.sha(G.__file__),'GS04-js':A.sha(G.JS)}};need(source==expected and G.SEED not in SEEDS,'GS04_PLAN_OR_SEED_DRIFT')
            cases,skips=prepare(G,root);budget=len(prompt_strings(cases));plan={'schema':SCHEMA,'gs04PlanHash':A.digest(source),'seeds':list(SEEDS),'horizon':HORIZON,'hardCeiling':CAP,'newCallsUpperBound':budget,'regularization':LAMBDA,'sources':{'runner':A.sha(__file__),'bridge':A.sha(JS),'GS04A1':A.sha(R.__file__),**{name:A.sha(LAB/name) for name in ('lab.js','planning.js','policy.js')}},'casesHash':A.digest(cases),'cases':[{k:c[k] for k in ('id','seed','split','role','actor','stateHash')}|{'legalActions':len(c['keys'])} for c in cases],'skipped':skips}
            A.seal(root/'plan.json',plan);A.seal(root/'cases.json',{'cases':cases});binding=A.digest(plan);A.write(root/'prepare-report.json',{'status':'READY',**plan});log('PREPARED',len(cases),'positions',budget,'new calls upper bound')
            if a.stage=='prepare':return 0
            features_cache,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features_cache['lora'],native,sr,old_report);del features_cache,native
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            records=[]
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');capture=G.Capture(head,identity,pp['context'],feature,fits)
                for prompt in sorted(prompt_strings(cases)):capture.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                for c in cases:
                    path=root/'capture'/f"{c['id']}.json";path.parent.mkdir(parents=True,exist_ok=True);r=G.M.sealed(path,binding) if path.exists() else G.M.sealed(path,binding,capture_case(G,c,capture));records.append(r);need(capture.calls<=budget,'CALL_BUDGET_DRIFT');log('CAPTURE',len(records),len(cases),c['id'],'calls',capture.calls)
                new_calls=capture.calls
            # Scores irrevocably committed before replay labels enter the Python analysis.
            results=[]
            for c,r in zip(cases,records):
                f=root/'results'/f"{c['id']}.json";f.parent.mkdir(parents=True,exist_ok=True);z=attach_truth(c,r);results.append(G.M.sealed(f,binding,z));log('REPLAY',len(results),len(cases),c['id'])
            report={'schema':SCHEMA,'qualification':QUAL,'status':'COMPLETE','planHash':binding,'newCallsThisInvocation':new_calls,'newCallsUpperBound':budget,'cases':plan['cases'],'skipped':skips,**assess(results),'limitations':LIMITATIONS};A.write(root/'summary-report.json',report);log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
