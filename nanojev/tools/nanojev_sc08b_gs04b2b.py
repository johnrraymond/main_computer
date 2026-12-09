"""GS04B2B: GPU relevance diagnostic, immutable GS04B2A fixtures."""
from __future__ import annotations
import argparse,json,os,traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04b2a as P
M=P.M; B=P.B; R=P.R; need=P.need
SCHEMA='nanojev.gs04b2b.advice-relevance.v1'
QUAL='RETROSPECTIVE_GPU_RELEVANCE_SCREEN_NOT_LIVE_ADMISSION'
CAP=400
VARIANTS=('no-advice','neural-advice','forecast-advice','shuffled-neural','shuffled-forecast')
DOMAINS=B.DOMAINS
WEIGHT=.5

def log(*a):print('GS04B2B',*a,flush=True)

def evidence(c,z):
    need(c['keys']==z['keys'] and c['id']==z['id'] and c['stateHash']==z['stateHash'],'CASE_DRIFT')
    q=M.make_prompts(c,M.forecast(c))
    need(np.allclose(q['forecastControls']['economic']['forecast-scalar'],z['forecastEconomic'],rtol=0,atol=R.EPS),'FORECAST_DRIFT')
    return {'neural':{'military':z['military'],'economic':z['economic']},'forecast':{d:q['forecastControls'][d]['forecast-scalar'] for d in DOMAINS}}

def permute(r,p):
    # Joint permutation preserves cross-domain relationships but breaks candidate association.
    n=len(r['keys']);idx=np.random.default_rng(int(r['seed'])*17+sum(map(ord,r['id']))).permutation(n)
    if np.array_equal(idx,np.arange(n)):idx=np.roll(idx,1)
    return {d:np.asarray(p[d])[idx].tolist() for d in DOMAINS}

def build_rows(c,z,ev,observation):
    n=len(c['keys']);ab=R.ranks(z['AB']);a=int(np.argmax(R.stable(z['AB'])))
    need(len(ab)==n and n>1,'BAD_AB')
    variants={'no-advice':None,'neural-advice':ev['neural'],'forecast-advice':ev['forecast'],'shuffled-neural':permute(z,ev['neural']),'shuffled-forecast':permute(z,ev['forecast'])}
    # The exact same question and context are used in every arm. Values are ranks,
    # not probabilities or verified future outcomes. No utility/replay labels.
    ctx=json.dumps(observation,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    out={}
    for arm,v in variants.items():
        ranks=None if v is None else {d:R.ranks(v[d]) for d in DOMAINS}
        def card(i):
            x={'order':c['keys'][i],'generalRank':round(float(ab[i]),6)}
            if ranks is not None:x.update({d+'Rank':round(float(ranks[d][i]),6) for d in DOMAINS})
            return x
        out[arm]=[[i,'matched_scalar',
          "Strategic simulation. Acting institution's observation (null means unknown): "+ctx+
          '. Evaluate the candidate versus reference under the same four-tick continuation. Higher ranks favor better outcomes; ranks are imperfect advice, not future truth. '+
          'Candidate: '+json.dumps(card(i),separators=(',',':'))+'. Reference: '+json.dumps(card(a),separators=(',',':'))+
          '. Considering the situation and the institution\'s responsibilities, what is the probability that the candidate is strategically preferable to the reference? Equal merit is 0.5. Numerical answer from 0 to 1:'] for i in range(n)]
    return {'id':c['id'],'anchor':a,'rows':out,'evidence':ev}

def rows(q):return [r for k in VARIANTS for r in q['rows'][k]]
def prompt_set(qs):return {r[2] for q in qs for r in rows(q)}

def capture(c,q,cap,budget):
    start=cap.calls;cost=cap.cost(rows(q));need(start+cost<=budget,'WHOLE_CASE_BUDGET_EXCEEDED');out={};hashes={}
    for k in VARIANTS:
        _,detail,_,h=cap.score(c['view'],'A',q['rows'][k],None);v=np.asarray(detail['wide'],dtype=float)
        need(v.shape==(len(c['keys']),) and np.isfinite(v).all(),'BAD_WIDE_SCORE');out[k]=v.tolist();hashes[k]=h
    need(cap.calls-start<=cost and cap.calls<=budget,'CALL_COUNT_DRIFT')
    return {'id':c['id'],'stateHash':c['stateHash'],'keys':c['keys'],'scores':out,'tokenHashes':hashes,'modelCalls':cap.calls-start}

def inputs(r,kind):
    return {d:B.centered(r['truth'][d] if kind=='exact' else r['evidence'][kind][d]) for d in DOMAINS}

def learned(train):
    roles=sorted({r['role'] for r in train});out={}
    for kind in ('AB-only','neural','forecast','exact'):
        dom=() if kind=='AB-only' else DOMAINS
        out[kind]=B.ridge([(B.features(r,{} if not dom else inputs(r,kind),dom,roles),B.centered(r['truth']['utility'])) for r in train])
    return roles,out

def assess(train,exam):
    need(len(train)==8 and {r['seed'] for r in train}==set(B.SEEDS) and len(exam)==8 and {r['seed'] for r in exam}==set(P.SEEDS),'SPLIT_DRIFT')
    roles,coefs=learned(train);ds=[]
    for r in exam:
        ab=B.centered(r['AB']);opts=P.scores(r);opts['AB+exact-economic-fixed']=ab+.5*B.centered(r['truth']['economic'])
        for kind in ('neural','forecast','exact'):
            x=inputs(r,kind);opts['fixed-'+kind+'-both']=ab+.25*(x['military']+x['economic'])
        for kind,coef in coefs.items():
            dom=() if kind=='AB-only' else DOMAINS
            opts['learned-'+kind]=B.features(r,{} if not dom else inputs(r,kind),dom,roles)@coef
        # The GPU judgment can act alone or provide the same fixed residual as GS04B2A.
        for k in VARIANTS:
            v=r['gpu'][k];opts['Wide-'+k]=v;opts['AB+Wide-'+k]=ab+WEIGHT*B.centered(v)
        ds.append({'id':r['id'],'seed':r['seed'],'role':r['role'],'arms':{k:B.outcome(r,v) for k,v in opts.items()},'capitalLossOpportunity':min(r['truth']['minCapitals'])<max(r['truth']['minCapitals']),'territoryLossOpportunity':min(r['truth']['minTerritory'])<max(r['truth']['minTerritory'])})
    def summary(q):
        return {k:{'positions':len(q),'meanRegret':float(np.mean([r['arms'][k]['regret'] for r in q])),'optimal':sum(r['arms'][k]['optimal'] for r in q),'avoidableCapitalLosses':sum(r['arms'][k]['avoidableCapitalLoss'] for r in q),'avoidableTerritoryLosses':sum(r['arms'][k]['avoidableTerritoryLoss'] for r in q)} for k in q[0]['arms']}
    a=summary(ds);checks={}
    for kind in ('neural','forecast'):
        k='AB+Wide-'+kind+'-advice';s='AB+Wide-shuffled-'+kind;n='AB+Wide-no-advice';checks[k]={'beatsAB':a[k]['meanRegret']<a['AB']['meanRegret']-R.EPS,'beatsNoAdvice':a[k]['meanRegret']<a[n]['meanRegret']-R.EPS,'beatsShuffled':a[k]['meanRegret']<a[s]['meanRegret']-R.EPS,'newAvoidableLossCases':[r['id'] for r in ds if any(r['arms'][k][x] and not r['arms']['AB'][x] for x in ('avoidableCapitalLoss','avoidableTerritoryLoss'))]}
    return {'fitSeeds':list(B.SEEDS),'screenSeeds':list(P.SEEDS),'coordinatorCoefficients':{k:v.tolist() for k,v in coefs.items()},'featureOrder':'GS04B global and role-block centered ranks; fixed specialist representations','decisionResults':a,'meanRandomRegret':float(np.mean([r['arms']['AB']['randomRegret'] for r in ds])),'bySeed':{str(s):summary([r for r in ds if r['seed']==s]) for s in P.SEEDS},'byRole':{role:summary([r for r in ds if r['role']==role]) for role in roles},'relevanceChecks':checks,'decisions':ds,'capitalLossOpportunities':sum(r['capitalLossOpportunity'] for r in ds),'territoryLossOpportunities':sum(r['territoryLossOpportunity'] for r in ds),'liveAdmitted':False}

LIMITATIONS=['Retrospective: all eight GS04B2A positions are already examined. New GPU readouts, not independent policy qualification.','Five matched probability-style Wide probes; raw scores are ordinal judgments, not calibrated probabilities. All legal candidates including reference are scored. No generation or parsing.','Specialist inputs are fixed GS04B1 scalar economic and GS04B formula military, or exact arithmetic on observation-only hypothetical forecasts. The latter are not hidden replay truth.','CPU learned controls use all eight earlier GS04B/B1 development cases only; no GS04B2A labels used to fit coefficients or generate prompts. Exact-domain arms are offline privileged diagnostics.','One joint deterministic shuffle per case per advice source; not a significance test. Fixed residual coefficient .5 retained. No new training, legal pruning, laws, or policy admission.']

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D;p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04b','gs04b1','gs04b2a','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');p.add_argument('--max-new-calls',type=int,default=CAP);a=p.parse_args(argv);need(1<=a.max_new_calls<=CAP,'MAX_CALLS_MUST_BE_1_TO_400')
    root=a.root.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];gs04=a.gs04.resolve();br=a.gs04b.resolve();b1=a.gs04b1.resolve();parent=a.gs04b2a.resolve();sources=(*src,gs04,br,b1,parent);need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');gs=A.read(gs04/'plan.json');need(gs['captureIdentity']==identity and gs['priorPlan']==A.digest(pp) and gs['priorReportSHA']==A.sha(src[0]/'full-report.json') and gs['sources']['GS04']==A.sha(G.__file__) and gs['sources']['GS04-js']==A.sha(G.JS),'GS04_IDENTITY_DRIFT')
            prev=P.verify_parent(G,gs,br,b1);bp=A.read(parent/'plan.json');report=A.read(parent/'summary-report.json');binding=A.digest(bp);cases=A.read(parent/'cases.json')['cases'];need(bp['schema']==P.SCHEMA and report['schema']==P.SCHEMA and report['status']=='COMPLETE' and report['planHash']==binding and bp['parent']==prev and bp['gs04PlanHash']==A.digest(gs) and bp['casesHash']==A.digest(cases) and bp['policy']==P.POLICY and bp['seeds']==list(P.SEEDS),'PARENT_DRIFT');need(bp['sources']=={'runner':A.sha(P.__file__),'bridge':A.sha(P.JS),'history':A.sha(H.__file__),'historyBridge':A.sha(H.JS),'B1':A.sha(M.__file__)},'PARENT_SOURCE_DRIFT')
            captures=[];plans=[]
            for c in cases:
                z=G.M.sealed(parent/'capture'/f"{c['id']}.json",binding);ev=evidence(c,z);d=B.js('describe',c['state'],c['actor']);need(d['keys']==c['keys'],'OBSERVATION_LEGAL_DRIFT');plans.append(build_rows(c,z,ev,d['context']));captures.append(z)
            total=len(prompt_set(plans));need(total<=CAP,'TOTAL_GPU_SCREEN_EXCEEDS_400');plan={'schema':SCHEMA,'parentPlanHash':binding,'parentReportSHA':A.sha(parent/'summary-report.json'),'captureHash':A.digest(captures),'plansHash':A.digest(plans),'sources':{'runner':A.sha(__file__),'parent':A.sha(P.__file__)},'variants':list(VARIANTS),'residualWeight':WEIGHT,'fitSeeds':list(B.SEEDS),'screenSeeds':list(P.SEEDS),'uniquePromptUpperBound':total};A.seal(root/'plan.json',plan);A.seal(root/'probe-plans.json',{'plans':plans});key=A.digest(plan);A.write(root/'prepare-report.json',{'status':'READY',**plan});log('PREPARED',len(cases),'positions',total,'new GPU calls upper bound')
            if a.stage=='prepare':return 0
            import torch
            need(str(pp['device']).lower().startswith('cuda') and torch.cuda.is_available(),'CUDA_REQUIRED_ARCHIVED_EXECUTION_IDENTITY');features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native;os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])));scored=[]
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');cap=G.Capture(head,identity,pp['context'],feature,fits)
                for prompt in sorted(prompt_set(plans)):cap.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                for c,q in zip(cases,plans):
                    f=root/'capture'/f"{c['id']}.json";f.parent.mkdir(parents=True,exist_ok=True)
                    if f.exists():z=G.M.sealed(f,key)
                    else:
                        cost=cap.cost(rows(q))
                        if cap.calls+cost>a.max_new_calls:
                            A.write(root/'summary-report.json',{'schema':SCHEMA,'status':'BUDGET_PAUSE','planHash':key,'completedCases':len(scored),'newCallsThisInvocation':cap.calls,'nextCompleteCaseCost':cost});log('BUDGET_PAUSE',len(scored),'next',cost);return 0
                        z=G.M.sealed(f,key,capture(c,q,cap,a.max_new_calls))
                    need(all(z[k]==c[k] for k in ('id','stateHash','keys')),'CAPTURE_DRIFT');scored.append(z);log('CAPTURE',len(scored),len(cases),c['id'],'calls',cap.calls)
                calls=cap.calls
            # Only now load the archived examination truth. No reranking with labels.
            exam=[];original=[]
            for c,q,z,x in zip(cases,plans,scored,captures):
                t=G.M.sealed(parent/'results'/f"{c['id']}.json",binding);need(all(t[k]==x[k] for k in x),'PARENT_RECEIPT_DRIFT');original.append(t);exam.append({**t,'evidence':q['evidence'],'gpu':z['scores']})
            parity=P.assess(original);need(parity['decisionResults']==report['decisionResults'] and parity['gate']==report['gate'],'B2A_PARITY_FAILED');log('B2A_PARITY_PASS')
            # Earlier development records, fixed representations only; all labels are fit-only here.
            bplan=A.read(br/'plan.json');b1plan=A.read(b1/'plan.json');bkey=A.digest(bplan);b1key=A.digest(b1plan);oldcases=A.read(br/'cases.json')['cases'];oldplans=A.read(b1/'probe-plans.json')['plans'];train=[]
            for c,q in zip(oldcases,oldplans):
                f=f"{c['id']}.json";t=G.M.sealed(br/'results'/f,bkey);z=G.M.sealed(b1/'capture'/f,b1key);need(c['id']==q['id']==t['id']==z['id'] and c['keys']==t['keys']==z['keys'],'FIT_CASE_DRIFT');train.append({**t,'evidence':{'neural':{'military':t['advisors']['military'],'economic':z['scores']['economic']['Wide-scalar']},'forecast':{d:q['forecastControls'][d]['forecast-scalar'] for d in DOMAINS}}})
            result={'schema':SCHEMA,'qualification':QUAL,'status':'COMPLETE','planHash':key,'newCallsThisInvocation':calls,'committedNewModelCalls':sum(z['modelCalls'] for z in scored),'uniquePromptUpperBound':total,'device':str(pp['device']),**assess(train,exam),'limitations':LIMITATIONS};A.write(root/'summary-report.json',result);log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
