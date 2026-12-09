"""GS04B2A: preregistered fresh-seed replication of GS04B1 economic advice."""
from __future__ import annotations
import argparse,json,os,subprocess,traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs04b1 as M
B=M.B;R=B.R;need=B.need
SCHEMA='nanojev.gs04b2a.economic-replication.v1'
QUAL='FRESH_SEED_CONDITIONAL_REPLICATION_NOT_LIVE_ADMISSION'
JS=Path(__file__).with_name('sc08b_gs04b2a.js')
SEEDS=(62027007,62027008,62027009,62027010)
CAP=400
PRIMARY='AB+economic-fixed'
SHUFFLES=32
POLICY={'economic':'Wide-scalar','militaryControl':'formula-Wide','singleAdvisorWeight':.5,'bothAdvisorWeight':.25,'shuffleCount':SHUFFLES,'minimumImprovedSeeds':3}

def log(*a):print('GS04B2A',*a,flush=True)

def prefix(s,actor):
    p=subprocess.run(['node',str(JS)],input=json.dumps({'state':s,'actor':actor},allow_nan=False).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)
    need(p.returncode==0,'PREFIX_FAILED '+p.stderr.decode('utf-8','replace')[-2000:]);return json.loads(p.stdout)

def prepare(G,H,root):
    cases=[]
    for seed in SEEDS:
        s=G.G.rpc({'op':'start','seed':seed,'scenario':'heldout','fixture':{}},root)['state'];s1=B.js('advance',s)
        for actor,state in ((1,s),(2,s1)):
            p=prefix(state,actor);c=B.make_case(G,p['state'],actor,seed,'exam',root)
            hist=H.observable_history(actor,p['frames']) if p['frames'] else []
            hr=H.history_rows(c['view'],c['rows'],hist,actor,'AB2') if hist else []
            need(not hist or [i for i,m,_ in hr if m=='matched_scalar']==list(range(len(c['keys']))),'INCOMPLETE_HISTORY_SET')
            q=M.make_prompts(c,M.forecast(c));c['economicRows']=q['prompts']['economic']['wide']['matched_scalar'];c['forecastEconomic']=q['forecastControls']['economic']['forecast-scalar'];c['history']=hist;c['historyRows']=[list(r) for r in hr]
            # Only the proven economic formulation and existing military control are evaluated.
            need(len({i for i,_,_ in c['economicRows']})==len(c['keys']),'INCOMPLETE_ECONOMIC_SET');cases.append(c)
    need(len(cases)==8 and len({c['id'] for c in cases})==8,'FIXTURE_DRIFT');return cases

def rows(c):return c['rows']+c['economicRows']+c['advisors']['military']+c['historyRows']
def prompts(cases):return {r[2] for c in cases for r in rows(c)}

def capture(c,cap,budget):
    start=cap.calls;cost=cap.cost(rows(c));need(start+cost<=budget,'WHOLE_CASE_BUDGET_EXCEEDED');v=c['view'];n=len(c['keys'])
    s,d,_,hh=cap.score(v,'AB',c['rows'],c['anchor']);w=np.asarray(d['wide']);b=np.asarray(d['B']);need(np.allclose(s,R.blend(w,b),atol=R.EPS,rtol=0),'AB_PARITY_DRIFT')
    hashes={'AB':hh};values={}
    for name,rr in [('economic',c['economicRows']),('military',c['advisors']['military']),('history',c['historyRows'])]:
        if rr:
            _,dd,_,h=cap.score(v,'A',rr,None);values[name]=np.asarray(dd['wide'],dtype=float);hashes[name]=h
        else:
            need(name=='history','MISSING_ADVISOR');values[name]=w
        need(values[name].shape==(n,) and np.isfinite(values[name]).all(),'INVALID_CAPTURE '+name)
    ab4=R.retained(w,values['history'],b);need(c['historyRows'] or np.allclose(ab4,s,rtol=0,atol=R.EPS),'NO_HISTORY_PARITY_DRIFT')
    need(cap.calls-start<=cost and cap.calls<=budget,'CALL_BUDGET_DRIFT')
    return {k:c[k] for k in ('id','seed','split','role','stateHash','keys')}|{'AB':np.asarray(s).tolist(),'AB4':ab4.tolist(),'economic':values['economic'].tolist(),'military':values['military'].tolist(),'forecastEconomic':c['forecastEconomic'],'tokenHashes':hashes,'modelCalls':cap.calls-start}

def scores(r):
    ab=B.centered(r['AB']);e=B.centered(r['economic']);m=B.centered(r['military']);return {'AB':r['AB'],'AB4':r['AB4'],PRIMARY:ab+.5*e,'AB+both-fixed':ab+.25*(m+e),'AB+forecast-economic-fixed':ab+.5*B.centered(r['forecastEconomic'])}

def decision(r):
    opts=scores(r);opts['AB+exact-economic-fixed']=B.centered(r['AB'])+.5*B.centered(r['truth']['economic']);arms={k:B.outcome(r,v) for k,v in opts.items()}
    # Independent permutation controls use exactly the primary policy's weight and ranks.
    rng=np.random.default_rng(r['seed']*31+sum(map(ord,r['id'])));e=B.centered(r['economic']);ab=B.centered(r['AB']);sh=[B.outcome(r,ab+.5*e[rng.permutation(len(e))]) for _ in range(SHUFFLES)]
    return {'id':r['id'],'seed':r['seed'],'role':r['role'],'arms':arms,'shuffled':sh,'capitalLossOpportunity':min(r['truth']['minCapitals'])<max(r['truth']['minCapitals']),'territoryLossOpportunity':min(r['truth']['minTerritory'])<max(r['truth']['minTerritory']),'specialists':{k:B.advisor_metrics(r,B.centered(v),'economic') for k,v in [('AB',r['AB']),('Wide-scalar',r['economic']),('forecast-scalar',r['forecastEconomic']),('constant',np.zeros(len(e)))]}}

def aggregate(ds):
    out={}
    for k in ds[0]['arms']:
        q=[d['arms'][k] for d in ds];out[k]={'positions':len(q),'meanRegret':float(np.mean([z['regret'] for z in q])),'optimal':sum(z['optimal'] for z in q),'avoidableCapitalLosses':sum(z['avoidableCapitalLoss'] for z in q),'avoidableTerritoryLosses':sum(z['avoidableTerritoryLoss'] for z in q)}
    out['random']={'meanRegret':float(np.mean([d['arms']['AB']['randomRegret'] for d in ds]))};out['shuffled-economic']={'meanRegret':float(np.mean([z['regret'] for d in ds for z in d['shuffled']])),'permutationsPerPosition':SHUFFLES};return out

def assess(records):
    need(len(records)==8 and {r['seed'] for r in records}==set(SEEDS) and all(r['split']=='exam' for r in records),'EXAM_SET_DRIFT')
    need(all(sorted(r['role'] for r in records if r['seed']==s)==['industry','military'] for s in SEEDS),'EXAM_ROLE_DRIFT')
    ds=[decision(r) for r in records];a=aggregate(ds);by={str(s):aggregate([d for d in ds if d['seed']==s]) for s in SEEDS};p=a[PRIMARY];ab=a['AB'];improved=sum(x[PRIMARY]['meanRegret']<x['AB']['meanRegret']-R.EPS for x in by.values());worse=sum(x[PRIMARY]['meanRegret']>x['AB']['meanRegret']+R.EPS for x in by.values());caps=sum(d['capitalLossOpportunity'] for d in ds);territory=sum(d['territoryLossOpportunity'] for d in ds)
    regressions=[d['id'] for d in ds if any(d['arms'][PRIMARY][k] and not d['arms']['AB'][k] for k in ('avoidableCapitalLoss','avoidableTerritoryLoss'))]
    checks={'lowerMeanRegret':p['meanRegret']<ab['meanRegret']-R.EPS,'improvesAtLeastThreeSeeds':improved>=3,'noWorseSeed':worse==0,'beatsShuffledAdvice':p['meanRegret']<a['shuffled-economic']['meanRegret']-R.EPS,'noNewAvoidableLoss':not regressions}
    spec={}
    for k in ds[0]['specialists']:
        q=[d['specialists'][k] for d in ds];inf=[z for z in q if z['informativePairs']];spec[k]={'informativePositions':len(inf),'meanPairAccuracy':float(np.mean([z['pairAccuracy'] for z in inf])) if inf else None,'meanDomainRegret':float(np.mean([z['selectedDomainRegret'] for z in q]))}
    return {'decisionResults':a,'byExamSeed':by,'byExamRole':{k:aggregate([d for d in ds if d['role']==k]) for k in ('industry','military')},'economicSpecialistResults':spec,'gate':{'status':'REPLICATED_CONDITIONALLY' if all(checks.values()) else 'NOT_REPLICATED','checks':checks,'improvedSeeds':improved,'worseSeeds':worse,'newAvoidableLossCases':regressions,'capitalLossOpportunities':caps,'territoryLossOpportunities':territory,'survivalQualified':False,'liveAdmitted':False},'decisions':ds}

def verify_parent(G,gs04,broot,b1root):
    A=G.A;bp=A.read(broot/'plan.json');br=A.read(broot/'summary-report.json');p=A.read(b1root/'plan.json');r=A.read(b1root/'summary-report.json');key=A.digest(p);binding=A.digest(bp)
    need(bp['schema']==B.SCHEMA and br['status']=='COMPLETE' and br['planHash']==binding and bp['gs04PlanHash']==A.digest(gs04),'GS04B_PARENT_DRIFT')
    need(p['schema']==M.SCHEMA and r['status']=='COMPLETE' and r['planHash']==key and p['parentPlanHash']==binding and p['parentReportSHA']==A.sha(broot/'summary-report.json'),'GS04B1_PARENT_DRIFT')
    need(p['sources']=={'runner':A.sha(M.__file__),'bridge':A.sha(M.JS)} and bp['sources']['runner']==A.sha(B.__file__) and bp['sources']['bridge']==A.sha(B.JS) and bp['sources']['GS04A1']==A.sha(R.__file__),'PARENT_SOURCE_DRIFT')
    need(all(bp['sources'][k]==A.sha(B.LAB/k) for k in ('lab.js','planning.js','policy.js')),'PARENT_LAW_DRIFT')
    need(r['selectedOnFitOnly']=={'military':'formula-Wide','economic':'Wide-scalar'} and not set(SEEDS)&set(r['fitSeeds']+r['examSeeds']),'PARENT_POLICY_OR_SEED_DRIFT')
    cases=A.read(broot/'cases.json')['cases'];plans=A.read(b1root/'probe-plans.json')['plans'];need(bp['casesHash']==A.digest(cases) and p['plansHash']==A.digest(plans) and len(cases)==len(plans),'PARENT_CASE_DRIFT')
    rec=[];orig=[]
    for c,q in zip(cases,plans):
        f=f"{c['id']}.json";x=G.M.sealed(broot/'capture'/f,binding);t=G.M.sealed(broot/'results'/f,binding);z=G.M.sealed(b1root/'capture'/f,key);need(all(t[k]==x[k] for k in x) and c['id']==q['id']==z['id']==x['id'] and z['stateHash']==c['stateHash'] and z['keys']==c['keys'],'PARENT_RECEIPT_DRIFT');orig.append(x)
        probes={d:{**z['scores'][d],**q['forecastControls'][d],'formula-Wide':x['advisors'][d],'AB':x['AB'],'constant':[0.]*len(c['keys'])} for d in B.DOMAINS};rec.append({**t,'probes':probes})
    need(p['parentCaptureHash']==A.digest(orig),'PARENT_CAPTURE_HASH_DRIFT');re=M.assess(rec);need(re['decisionResults']==r['decisionResults'] and re['selectedOnFitOnly']==r['selectedOnFitOnly'],'HISTORICAL_POLICY_PARITY_FAILED')
    need([{k:d[k] for k in ('id','seed','role')}|{'primary':d['arms'][PRIMARY]} for d in re['decisions']]==[{k:d[k] for k in ('id','seed','role')}|{'primary':d['arms'][PRIMARY]} for d in r['decisions']],'HISTORICAL_DECISION_PARITY_FAILED')
    return {'planHash':key,'reportSHA':A.sha(b1root/'summary-report.json'),'historicalAB':r['decisionResults']['AB'],'historicalEconomic':r['decisionResults'][PRIMARY]}

LIMITATIONS=['Eight predetermined positions, four new seeds, two roles. No fitting, selection, or new neural training. No live gameplay admission.','GS04B conditional four-tick replay and GS04B1 observation-only hypothesis prompts are unchanged. No actual future state or truth enters model scoring.','Survival crises are not guaranteed by these ordinary scheduled prefixes. Survival qualification is explicitly deferred even if accidental loss opportunities occur.','AB4 uses the existing history representation and retained blend, under the same authored prefix. The economic and both fixed arms retain the original AB rank and coefficients.','A single-domain exact control is privileged and is not the original GS04B learned two-domain privileged control. Shuffled comparisons are matched to the economic-only arm.','Complete legal sets, no pruning. The cap applies per invocation; an interrupted uncommitted case may be repeated. No new weights, laws, affixes, or production policy.']

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D;p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04b','gs04b1','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');p.add_argument('--max-new-calls',type=int,default=CAP);a=p.parse_args(argv);need(1<=a.max_new_calls<=CAP,'MAX_CALLS_MUST_BE_1_TO_400');root=a.root.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];gs04=a.gs04.resolve();broot=a.gs04b.resolve();b1root=a.gs04b1.resolve();sources=(*src,gs04,broot,b1root);need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');gs=A.read(gs04/'plan.json');need(gs['captureIdentity']==identity and gs['priorPlan']==A.digest(pp) and gs['priorReportSHA']==A.sha(src[0]/'full-report.json') and gs['sources']['GS04']==A.sha(G.__file__) and gs['sources']['GS04-js']==A.sha(G.JS),'GS04_IDENTITY_DRIFT')
            parent=verify_parent(G,gs,broot,b1root);log('HISTORICAL_POLICY_PARITY_PASS',parent['historicalEconomic']['meanRegret']);cases=prepare(G,H,root);total=len(prompts(cases));need(all(len(prompts([c]))<=CAP for c in cases),'CASE_EXCEEDS_HARD_CAP');plan={'schema':SCHEMA,'parent':parent,'gs04PlanHash':A.digest(gs),'seeds':list(SEEDS),'policy':POLICY,'casesHash':A.digest(cases),'sources':{'runner':A.sha(__file__),'bridge':A.sha(JS),'history':A.sha(H.__file__),'historyBridge':A.sha(H.JS),'B1':A.sha(M.__file__)},'cases':[{k:c[k] for k in ('id','seed','role','actor','stateHash')}|{'legalActions':len(c['keys']),'uniquePrompts':len(prompts([c]))} for c in cases],'uniquePromptUpperBound':total,'hardInvocationCeiling':CAP};A.seal(root/'plan.json',plan);A.seal(root/'cases.json',{'cases':cases});key=A.digest(plan);A.write(root/'prepare-report.json',{'status':'READY',**plan});log('PREPARED',len(cases),'positions',total,'new calls upper bound')
            if a.stage=='prepare':return 0
            features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native;os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])));scored=[]
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');cap=G.Capture(head,identity,pp['context'],feature,fits)
                for prompt in sorted(prompts(cases)):cap.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                for c in cases:
                    f=root/'capture'/f"{c['id']}.json";f.parent.mkdir(parents=True,exist_ok=True)
                    if f.exists():z=G.M.sealed(f,key)
                    else:
                        cost=cap.cost(rows(c))
                        if cap.calls+cost>a.max_new_calls:
                            A.write(root/'summary-report.json',{'schema':SCHEMA,'qualification':QUAL,'status':'BUDGET_PAUSE','planHash':key,'completedCases':len(scored),'totalCases':len(cases),'newCallsThisInvocation':cap.calls,'nextCompleteCaseCost':cost,'remaining':a.max_new_calls-cap.calls});log('BUDGET_PAUSE',len(scored),len(cases),'next',cost);return 0
                        z=G.M.sealed(f,key,capture(c,cap,a.max_new_calls))
                    need(all(z[k]==c[k] for k in ('id','seed','role','stateHash','keys')),'CAPTURE_DRIFT');scored.append(z);log('CAPTURE',len(scored),len(cases),c['id'],'calls',cap.calls)
                calls=cap.calls
            # Fresh truth is computed only after all candidate scores have been sealed.
            rec=[]
            for c,z in zip(cases,scored):
                f=root/'results'/f"{c['id']}.json";f.parent.mkdir(parents=True,exist_ok=True);rec.append(G.M.sealed(f,key,B.attach_truth(c,z)));log('REPLAY',len(rec),len(cases),c['id'])
            report={'schema':SCHEMA,'qualification':QUAL,'status':'COMPLETE','planHash':key,'parent':parent,'newCallsThisInvocation':calls,'committedNewModelCalls':sum(z['modelCalls'] for z in scored),'uniquePromptUpperBound':total,'cases':plan['cases'],**assess(rec),'limitations':LIMITATIONS};A.write(root/'summary-report.json',report);log('COMPLETE',report['gate']['status'],root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
