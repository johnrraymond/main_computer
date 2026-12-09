"""GS04A1: bounded history-only, retained Wide, and compact-history diagnostics."""
from __future__ import annotations
import argparse, json, os, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np

SCHEMA='nanojev.gs04a1.history-refinement.v1'
QUAL='RETROSPECTIVE_HISTORY_DIAGNOSTIC_NOT_LIVE_ADMISSION'
CAP=199
TARGETS=('AB-t1-a2','AB-t2-a0','AB-t2-a5')
COMPACT=('AB-t1-a2','AB-t2-a5')
ARMS=('A','AB','AB0','AB1','AB2','AB3','AB4','AB5','exact')
EPS=1e-10

def need(condition,message):
    if not condition:raise ValueError(message)

def log(*args):print('GS04A1',*args,flush=True)

def ranks(v):
    v=np.asarray(v,dtype=float);need(v.ndim==1 and len(v)>0 and np.isfinite(v).all(),'INVALID_RANK_INPUT')
    d=v[:,None]-v[None,:]
    return ((d>EPS)+.5*(abs(d)<=EPS)).mean(1)

def stable(v):
    v=np.asarray(v,dtype=float).copy();need(v.ndim==1 and len(v)>0 and np.isfinite(v).all(),'INVALID_SCORE')
    v[v>=v.max()-EPS]=v.max();return v

def blend(w,b):return stable((ranks(w)+ranks(b))/2)

def retained(w,context,b):
    # Preserve B's half of the original policy; split Wide's half equally.
    # Do not re-rank the intermediate Wide blend or average unlike raw scales.
    return stable(.25*ranks(w)+.25*ranks(context)+.5*ranks(b))

def leaves(path,before,after):
    """Lossless flattening of changed dictionary leaves, with atomic lists.

    Preserve whole values for structural changes, including visibility changes.
    The original before/after endpoints are not reconstructed from hidden state.
    """
    if type(before) is type(after) and before==after:return []
    if isinstance(before,dict) and isinstance(after,dict) and before.keys()==after.keys():
        return [x for k in sorted(before) for x in leaves([*path,k],before[k],after[k])]
    return [[path,before,after]]

def compact_history(history):
    out=[]
    for event in history:
        changes=event['changes'];need(set(changes)=={'systems','polity','self','relations'},'HISTORY_SCHEMA_DRIFT');flat=[]
        for system in changes['systems']:
            for key,values in sorted(system['changes'].items()):
                need(isinstance(values,list) and len(values)==2,'BAD_OBSERVATION_DELTA')
                flat.extend(leaves(['systems',system['id'],key],*values))
        for section in ('polity','self','relations'):
            for key,values in sorted(changes[section].items()):
                need(isinstance(values,list) and len(values)==2,'BAD_OBSERVATION_DELTA')
                flat.extend(leaves([section,key],*values))
        # Retain chronological role entries, even if nothing observable changed.
        out.append({'role':event['role'],'changes':flat})
    return out

def prompts(case,arm):
    need(arm in ('AB3','AB5'),'UNKNOWN_NEW_ARM')
    hist=case['history'];need(bool(hist),'MISSING_OBSERVABLE_HISTORY')
    if arm=='AB3':
        prefix='Earlier own institutional actions, observable changes [before,after]: '+json.dumps(hist,separators=(',',':'),ensure_ascii=False)+' . '
    else:
        prefix='Earlier own institutional actions, observable changes [path,before,after]: '+json.dumps(compact_history(hist),separators=(',',':'),ensure_ascii=False)+' . '
    rows=[[i,m,prefix+p] for i,m,p in case['rows'] if m=='matched_scalar']
    need([r[0] for r in rows]==list(range(len(case['view']['candidates']))),'INCOMPLETE_WIDE_LEGAL_SET')
    return rows

def case_variants(case):
    return {arm:prompts(case,arm) for arm in ('AB3','AB5') if arm=='AB3' or case['id'] in COMPACT}

def new_prompts(cases):return {p for c in cases for rr in case_variants(c).values() for _,_,p in rr}

def score_one(scores,truth,caps,territory,keys,ranking):
    scores=stable(scores);r=ranking(scores,truth);i=int(r['best'])
    need(i==int(np.argmax(scores)),'RANK_SELECTION_DRIFT')
    return {**r,'selected':keys[i],'scores':scores.tolist(),'avoidableCapitalLoss':bool(caps[i]<max(caps)),'avoidableTerritoryLoss':bool(territory[i]<max(territory))}

def cached_scores(case,result):
    keys=[c['key'] for c in case['view']['candidates']];n=len(keys);b=result['baseline'];w=np.asarray(b['wide']);br=np.asarray(b['B']);ctx=np.asarray(result['variantDetails']['AB2']['wide'])
    need(len(w)==len(br)==len(ctx)==n,'BASELINE_SHAPE_DRIFT')
    if case.get('baseline') is not None:need(case['baseline']==b,'RECORDED_BASELINE_DRIFT')
    need(set(result['arms'])=={'A','AB','AB0','AB1','AB2','exact'},'PARENT_ARM_DRIFT')
    check={'A':stable(w),'AB':blend(w,br)}
    for arm in ('AB0','AB1','AB2'):check[arm]=blend(result['variantDetails'][arm]['wide'],br)
    for arm,v in check.items():
        r=result['arms'][arm];need(np.allclose(v,r['scores'],atol=EPS,rtol=0) and keys[int(np.argmax(v))]==r['selected'],'PARENT_SCORE_DRIFT '+case['id']+' '+arm)
    need(np.allclose(check['AB'],b['scores'],atol=EPS,rtol=0),'PARENT_AB_DRIFT')
    return w,br,ctx,keys

def evaluate(case,result,capture,ranking,cache_only=False):
    w,b,ctx,keys=cached_scores(case,result);truth=result['truth'];caps=result['minCapitals'];territory=result['minTerritory'];n=len(keys)
    need(len(truth)==len(caps)==len(territory)==n,'TRUTH_SHAPE_DRIFT')
    arms={k:dict(v) for k,v in result['arms'].items()}
    def score(x):return score_one(x,truth,caps,territory,keys,ranking)
    arms['AB4']=score(retained(w,ctx,b));details={};start=0 if capture is None else capture.calls
    if not cache_only:
        for arm,rows in case_variants(case).items():
            need(capture.calls+capture.cost(rows)<=CAP,'COMPLETE_POSITION_EXCEEDS_BUDGET')
            _,detail,_,hashes=capture.score(case['view'],'A',rows,None)
            arms[arm]=score(blend(detail['wide'],b));details[arm]={'wide':detail['wide'],'inputHashes':hashes}
    return {'id':case['id'],'actor':case['actor'],'legalKeys':keys,'capitalLossOpportunity':bool(min(caps)<max(caps)),'territoryLossOpportunity':bool(min(territory)<max(territory)),'truth':truth,'minCapitals':caps,'minTerritory':territory,'arms':arms,'newDetails':details,'modelCalls':0 if capture is None else capture.calls-start}

def aggregate(results,arms):
    out={}
    for arm in arms:
        subset=[r for r in results if arm in r['arms']];z=[r['arms'][arm] for r in subset]
        if not z:continue
        out[arm]={'positions':len(z),'ids':[r['id'] for r in subset],'meanRegret':float(np.mean([a['regret'] for a in z])),'randomRegret':float(np.mean([a['randomRegret'] for a in z])),'optimal':sum(bool(a['optimal']) for a in z),'capitalLosses':sum(bool(a['avoidableCapitalLoss']) for a in z),'capitalLossOpportunities':sum(r['capitalLossOpportunity'] for r in subset),'territoryLosses':sum(bool(a['avoidableTerritoryLoss']) for a in z),'territoryLossOpportunities':sum(r['territoryLossOpportunity'] for r in subset),'changedFromAB':sum(r['arms'][arm]['selected']!=r['arms']['AB']['selected'] for r in subset)}
    return out

def summary(plan,results,calls,stage):
    all_cases=[r for r in results];compact=[r for r in results if r['id'] in COMPACT];common=tuple(a for a in ARMS if a!='AB5')
    return {'schema':SCHEMA,'status':'COMPLETE' if len(results)==len(plan['cases']) else 'PARTIAL','stage':stage,'qualification':QUAL,'parentPlanHash':plan['parentPlanHash'],'newCallsThisInvocation':calls,'newCallsUpperBound':plan['newCallsUpperBound'],'cases':plan['cases'],'results':aggregate(all_cases,common),'compactMatchedResults':aggregate(compact,ARMS),'decisions':results,'limitations':['Three previously examined decisions selected for debugging, not independent evaluation.','AB3 removes both action identity and focal role prefix while retaining the full chronological history. AB4 splits Wide weight equally between original and AB2 context-informed ranks; B stays at half. AB5 uses compact observed changes without action identity or focal role prefix.','AB5 is evaluated only on military and commerce, to retain whole legal sets under 200 new calls. Compare it only in compactMatchedResults.','Only Wide inputs change; all original readouts remain frozen. No new training, hidden information, scripted action selection, or game-law changes.','Parent replay labels are reused for assessment only; conditional counterfactuals are not observed alternatives. No capital-loss opportunities in these positions; no survival qualification.']}

def load_parent(H,root):
    G=H.G;A=G.A
    p=A.read(root/'plan.json');cases=A.read(root/'cases.json');rep=A.read(root/'summary-report.json');binding=A.digest(p)
    need(p['schema']==H.SCHEMA and rep['schema']==H.SCHEMA and rep['status']=='COMPLETE' and rep['planHash']==binding and p['casesHash']==A.digest(cases),'PARENT_LINEAGE_DRIFT')
    need(p['sourceGS04']==A.sha(G.__file__) and p['sources']=={'GS04A':A.sha(H.__file__),'GS04A-js':A.sha(H.JS)},'PARENT_SOURCE_DRIFT')
    need(p['cases']==rep['cases'] and len(cases)==len(rep['decisions'])==6,'PARENT_CASE_COVERAGE_DRIFT')
    lookup={c['id']:c for c in cases};records={r['id']:r for r in rep['decisions']};picked=[]
    need(set(TARGETS)<=set(lookup),'TARGET_CASE_MISSING')
    for name in lookup:
        c=lookup[name];r=G.M.sealed(root/'results'/f'{name}.json',binding);need(r==records[name],'PARENT_RECEIPT_DRIFT '+name)
        need(c['stateHash']==A.digest(c['state']) and c['id']==r['id'] and c['actor']==r['actor'],'PARENT_CASE_DRIFT')
        rows,anchor,variants=H.rows_for(c['view'],{'state':c['state'],'actor':c['actor']},c['history'])
        need(c['rows']==[list(row) for row in rows] and c['anchor']==anchor,'PARENT_BASELINE_PROMPT_DRIFT')
        for arm,rr in variants.items():need(c['variants'][arm]==[list(row) for row in rr],'PARENT_PROMPT_DRIFT')
        cached_scores(c,r);picked.append((c,r))
    return p,rep,picked

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;D=G.D
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('prior','p4','p3','p2','p1','screen','parent','gs03','gs04','gs04a','root'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','cache','run'),default='run');a=p.parse_args(argv);root=a.root.resolve();gs04=a.gs04.resolve();parent=a.gs04a.resolve();src=[getattr(a,k).resolve() for k in ('prior','p4','p3','p2','p1','screen','parent','gs03')];sources=(*src,gs04,parent)
    need(all(root!=s and root not in s.parents and s not in root.parents for s in sources),'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            pp,deck,sr,gp,_,old_report=G.X.validate(*src);identity=A.read(src[0]/'capture-identity.json');source=A.read(gs04/'plan.json');prior,rep,all_picked=load_parent(H,parent);by_id={c['id']:(c,r) for c,r in all_picked};picked=[by_id[k] for k in TARGETS]
            expected={'schema':G.SCHEMA,'seed':G.SEED,'randomSeed':G.SEED+1,'horizon':G.HORIZON,'policies':list(G.POLICIES),'priorPlan':A.digest(pp),'priorReportSHA':A.sha(src[0]/'full-report.json'),'captureIdentity':identity,'feature':sr['representations']['lora']['selectedByDev'],'sources':{**pp['sources'],'GS04':A.sha(G.__file__),'GS04-js':A.sha(G.JS)}}
            need(source==expected and prior['sourcePlanHash']==A.digest(source),'GS04_LINEAGE_DRIFT')
            cases=[c for c,r in picked];budget=len(new_prompts(cases));need(budget<=CAP,'FULL_LEGAL_SETS_EXCEED_BUDGET')
            plan={'schema':SCHEMA,'parentPlanHash':A.digest(prior),'parentSummarySHA':A.sha(parent/'summary-report.json'),'sourcePlanHash':A.digest(source),'implementation':A.sha(__file__),'cases':[{'id':c['id'],'actor':c['actor'],'stateHash':c['stateHash'],'legalActions':len(c['view']['candidates']),'newArms':list(case_variants(c)),'inputHash':A.digest(case_variants(c)),'parentResultHash':A.digest(r)} for c,r in picked],'newCallsUpperBound':budget,'hardCeiling':CAP,'cacheCases':prior['cases'],'cacheResultHashes':{c['id']:A.digest(r) for c,r in all_picked}}
            A.seal(root/'plan.json',plan);A.write(root/'prepare-report.json',{'status':'READY',**plan});log('PREPARED',len(cases),'positions',budget,'new calls upper bound')
            if a.stage=='prepare':return 0
            cached=[evaluate(c,r,None,D.ranking,True) for c,r in all_picked];cache_report=summary(dict(plan,cases=plan['cacheCases']),cached,0,'cache');cache_report['limitations'][0]='All six previously examined GS04A cases; no independent evaluation.';A.write(root/'cached-summary-report.json',cache_report);log('CACHE_COMPLETE',root/'cached-summary-report.json')
            if a.stage=='cache':return 0
            features,native=G.T.read_cache(src[0],pp,deck);feature,fits=G.fit_frozen(pp,deck,features['lora'],native,sr,old_report);del features,native
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=G.B.native_head(SimpleNamespace(device=pp['device'],threads=pp['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                need(D.U.configure(head,pp['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');capture=G.Capture(head,identity,pp['context'],feature,fits);binding=A.digest(plan);results=[]
                for prompt in sorted(new_prompts(cases)):capture.N.native_ids(head.tok,prompt,[],0,special=True,max_length=pp['context'])
                for c,r in picked:
                    path=root/'results'/f"{c['id']}.json";path.parent.mkdir(parents=True,exist_ok=True)
                    result=G.M.sealed(path,binding) if path.exists() else G.M.sealed(path,binding,evaluate(c,r,capture,D.ranking));results.append(result)
                    need(capture.calls<=budget,'CALL_BUDGET_DRIFT');A.write(root/'summary-report.json',dict(summary(plan,results,capture.calls,'run'),allPriorCasesCacheOnly=cache_report['results']));log('CASE',len(results),len(cases),c['id'],'calls',capture.calls)
            log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
