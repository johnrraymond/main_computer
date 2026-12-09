"""GS03: unconditioned numerical diagnosis, offline counterfactuals and held-out readout repair.
No raw affixes, completions, model training, live policy changes or checkpoint writes to GS01.
"""
from __future__ import annotations
import argparse, collections, json, math, os, subprocess, time, traceback
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs01 as G
from tools import nanojev_sc08b_replay as R
B,H,M,U=G.B,G.H,G.M,G.U
JS=Path(__file__).with_name('sc08b_gs03.js')
SCHEMA='sc08.gs03.unconditioned.v1'
ARMS={'original-one':'one','compact-one':'one','compact-wait':'wait','compact-responsive':'responsive','rich-responsive':'responsive'}
ROLES=('ruler','industry','military','civic','intelligence','commerce')
# Predeclared operational metrics, NOT collapsed into a new winning objective.
METRICS=('territory','capitals','population','fleet','effectiveCapacity','technology','legitimacy','capitalFood','capitalEnergy','minCapitalFood','minCapitalEnergy','minTerritory','minCapitals','verifiedReports')

def emit(*a):print('GS03',*a,flush=True)
def need(v,m):
    if not v:raise ValueError(m)
def source_hashes():return {**G.sources(),'GS03-js':B.sha(JS),'GS03-python':B.sha(__file__),'GS03-replay':B.sha(R.__file__),**{name:B.sha(Path(__file__).with_name(name+'.py')) for name in ('nanojev_ai15','nanojev_ai16')}}
def rpc(state,actor,horizon,out):
    req={'state':state,'actor':actor,'horizon':horizon}
    p=subprocess.run(['node',str(JS),str(H.LAB)],input=json.dumps(req,allow_nan=False),capture_output=True,encoding='utf-8',cwd=H.ROOT,timeout=180)
    if p.returncode:
        H.write(out/'failure-request.json',req);raise RuntimeError(p.stderr)
    return json.loads(p.stdout)

def select_positions(store):
    """Fit on neutral arithmetic campaigns; test on entire disjoint heldout worlds.
    Test selection deliberately stresses pre-capture positions, not random performance.
    """
    rows=[]
    def take(w,seat,role,turn,split,loss=None):
        actor=seat*6+role
        matches=[i for i,f in enumerate(w['frames']) if f.get('decision',{}).get('actor')==actor and f['decision']['turn']==turn+1]
        need(len(matches)==1,'MISSING_CASE '+w['run'])
        i=matches[0];before=w['frames'][i-1];after=w['frames'][i];d=after['decision'];state=before['state']
        rows.append({'id':f'{w["run"]}-t{turn:02d}-a{actor:02d}','run':w['run'],'split':split,'step':after['step'],'turn':turn,'actor':actor,'role':ROLES[role],'state':state,'stateHash':H.digest(state),'recorded':{'key':d['selected'],'source':d['source'],'policy':d['policy'],'pending':before['memory'].get(f'{actor}@{turn}'),'firstTerritoryLossStep':loss,'preLossPosition':i<loss if loss is not None else None}})
    for i,s in enumerate(G.SCENARIOS):
        w=store.load(s+'-exact');need(w['complete'],'INCOMPLETE_FIT_WORLD')
        take(w,0,i,1,'fit');take(w,0,(i+3)%6,4,'fit')
    for i in range(3):
        w=store.load(f'heldout-F-mobilization-rotation-{i}');need(w['complete'],'INCOMPLETE_TEST_WORLD')
        seat=next(int(p) for p,policy in w['spec']['policies'].items() if policy=='F')
        loss=next((k for k in range(1,len(w['frames'])) if any(a['owner']==seat and b['owner']!=seat for a,b in zip(w['frames'][k-1]['state']['systems'],w['frames'][k]['state']['systems']))),None)
        for role in (0,2,5):
            actor=seat*6+role
            if loss is None:turn=7+i
            else:
                prior=[f['decision']['turn']-1 for f in w['frames'][1:loss] if f.get('decision',{}).get('actor')==actor]
                turn=prior[-1] if prior else 0
            take(w,seat,role,turn,'test',loss)
    need(len(rows)==21 and len({r['id'] for r in rows})==21,'CASE_SELECTION_DRIFT')
    need(not {r['run'] for r in rows if r['split']=='fit'}&{r['run'] for r in rows if r['split']=='test'},'WORLD_LEAKAGE')
    return rows

def utility(vec,w):return sum(a*b for a,b in zip(vec,w))/sum(w)
def expected(c,kind,w):
    p=c['forecasts'][kind]
    return None if any(x is None for x in p) else .65*utility(p[0]['vector'],w)+.35*utility(p[1]['vector'],w)
def truth(c,kind,w):return utility(c['truth'][kind]['vector'],w)
def best_index(a):return max(range(len(a)),key=a.__getitem__)
def ranking(scores,labels):
    a=np.asarray(scores,dtype=float);y=np.asarray(labels,dtype=float)
    need(a.shape==y.shape and a.ndim==1 and len(a)>0 and np.isfinite(a).all() and np.isfinite(y).all(),'INVALID_RANK_INPUT')
    idx=best_index(a);ii,jj=np.triu_indices(len(a),1);dy=y[ii]-y[jj];ds=a[ii]-a[jj];mask=np.abs(dy)>1e-8
    correct=np.where(np.abs(ds[mask])<=1e-10,.5,(np.sign(ds[mask])==np.sign(dy[mask])).astype(float))
    regret=float(max(y)-y[idx]);random_regret=float(max(y)-y.mean())
    return {'candidates':len(a),'informativePairs':int(mask.sum()),'pairAccuracy':float(correct.mean()) if len(correct) else None,'best':int(idx),'regret':regret,'randomRegret':random_regret,'regretFractionOfRandom':regret/random_regret if random_regret>1e-8 else None,'optimal':regret<=1e-8,'targetRange':float(np.ptp(y))}

def projection_analysis(view):
    cs=view['candidates'];w=view['weights'];out={}
    for kind in ('one','wait','responsive'):
        estimated=[expected(c,kind,w) for c in cs];actual=[truth(c,kind,w) for c in cs];valid=all(x is not None for x in estimated)
        row={'legal':len(cs),'unavailable':[c['key'] for c,x in zip(cs,estimated) if x is None],'distinctTruthVectors':len({tuple(c['truth'][kind]['vector']) for c in cs}),'distinctRawOutcomes':len({tuple(c['truth'][kind]['metrics'][m] for m in METRICS) for c in cs})}
        if valid:
            row.update(utilityMAE=float(np.abs(np.array(estimated)-actual).mean()),rank=ranking(estimated,actual),chosen=cs[best_index(estimated)]['key'])
            row['metricMAE']={m:float(np.mean([abs(.65*c['forecasts'][kind][0]['metrics'][m]+.35*c['forecasts'][kind][1]['metrics'][m]-c['truth'][kind]['metrics'][m]) for c in cs])) for m in METRICS}
            if kind in ('wait','responsive'):row['againstResponsive']=ranking(estimated,[truth(c,'responsive',w) for c in cs])
        out[kind]=row
    return out

def prepare(store,root,horizon):
    need(store.plan['sources']==G.sources(),'GS01_SOURCE_DRIFT')
    positions=select_positions(store)
    plan={'schema':SCHEMA,'sources':source_hashes(),'sourcePlanHash':H.digest(store.plan),'headIdentity':store.plan['headIdentity'],'execution':store.plan['execution'],'device':store.plan['device'],'threads':store.plan['threads'],'context':store.plan['context'],'ai16Plan':store.plan['ai16Plan'],'horizon':horizon,'conditioning':'NONE_EMPTY_TOKEN_SEQUENCE','arms':ARMS,'positions':[{k:v for k,v in x.items() if k!='state'} for x in positions],'qualification':'DIAGNOSTIC_ONLY'}
    binding=H.digest(plan);M.sealed(root/'plan.json',binding,plan)
    result=[]
    for p in positions:
        folder=root/'cases'/p['id'];folder.mkdir(parents=True,exist_ok=True);file=folder/'case.json'
        if file.exists():item=M.sealed(file,binding);need(item['position']=={k:v for k,v in p.items() if k!='state'},'CASE_DRIFT')
        else:
            v=rpc(p['state'],p['actor'],horizon,folder);need(p['recorded']['key'] in [c['key'] for c in v['candidates']],'RECORDED_ORDER_ABSENT')
            item={'position':{k:v for k,v in p.items() if k!='state'},'view':v,'projection':projection_analysis(v)};M.sealed(file,binding,item)
        result.append(item);emit('CASE',len(result),len(positions),p['id'],p['split'],len(item['view']['candidates']))
    budget={arm:sum(len(r['view']['candidates']) for r in result if not r['projection'][kind]['unavailable']) for arm,kind in ARMS.items()}
    summary={}
    for split in ('fit','test'):
        summary[split]={}
        for kind in ('one','wait','responsive'):
            allrows=[r['projection'][kind] for r in result if r['position']['split']==split];valid=[r for r in allrows if not r['unavailable']]
            informative=[r['rank'] for r in valid if r['rank']['informativePairs']>0]
            summary[split][kind]={'positions':len(allrows),'availablePositions':len(valid),'meanUtilityMAE':float(np.mean([r['utilityMAE'] for r in valid])) if valid else None,'meanRegret':float(np.mean([r['rank']['regret'] for r in valid])) if valid else None,'meanPairAccuracy':float(np.mean([r['pairAccuracy'] for r in informative])) if informative else None,'vectorAliasingPositions':sum(r['distinctRawOutcomes']>r['distinctTruthVectors'] for r in allrows)}
    H.write(root/'projection-report.json',{'schema':SCHEMA,'status':'COMPLETE','planHash':binding,'expectedModelCallsByArm':budget,'expectedTotalModelCalls':sum(budget.values()),'summary':summary,'cases':[{'position':r['position'],'projection':r['projection']} for r in result],'qualification':'TRUTH_ROLLOUTS_UNDER_DECLARED_POLICIES_NOT_ACTUAL_FUTURES'})
    return plan,result

def prompt(view,c,arm):
    kind=ARMS[arm];projections=c['forecasts'][kind];need(all(x is not None for x in projections),'UNAVAILABLE_PROJECTION')
    outcomes=[x['vector'] for x in projections]
    if arm=='original-one':return B.prompt(view,{'order':c['order'],'outcomes':outcomes})
    # Identical mathematical question, compact representation; no state truth,
    # affix, recorded chosen key, or arithmetic answer is injected.
    context=''
    if arm=='rich-responsive':
        context='Additional projected facts (not additional utility weights): '+json.dumps([{k:x['metrics'][k] for k in METRICS} for x in projections],separators=(',',':'))+'. '
    return (context+f'Compute weighted expected utility (0 to 100). Objective weights: {view["weights"]}. '
            f'Outcome A: {outcomes[0]}. Outcome B: {outcomes[1]}. '
            'Probability A = 65 percent. Probability B = 35 percent. '
            'Multiply each outcome by its objective weight, sum and divide by the sum of weights, then take the probability-weighted average. Return only the number.')

def infer_case(head,item,arm,folder,binding):
    v=item['view'];cs=v['candidates'];kind=ARMS[arm]
    if any(expected(c,kind,v['weights']) is None for c in cs):return None
    from tools import nanojev_ai15_native as N
    meta=folder/(arm+'.json');feature=folder/(arm+'.npz');keys=[c['key'] for c in cs]
    if meta.exists():
        m=M.sealed(meta,binding);need(m['keys']==keys and m['caseHash']==H.digest(item) and m['arm']==arm and m['featureHash']==B.sha(feature) and m['conditioningTokenCount']==0,'INFERENCE_CACHE_DRIFT');return load_feature(feature,m)
    # Preflight the entire candidate set; empty body is the actual native
    # unconditioned path (A.augmented returns the question IDs unchanged).
    prompts=[prompt(v,c,arm) for c in cs];ids=[N.native_ids(head.tok,p,[],0,special=True,max_length=head.max_length) for p in prompts]
    need(all(x==N.tok_ids(head.tok,p,special=True) for p,x in zip(prompts,ids)),'CONDITIONING_NOT_EMPTY')
    scores=[];acts=[];started=time.monotonic()
    for i,p in enumerate(prompts):
        result=head.predict({'id':item['position']['id']+'-'+arm+f'-{i}','population':'game','prompt':p},[],0)
        a=np.asarray(head.last_activation,dtype=np.float32);s=float(result['wide']);need(a.ndim==1 and a.size>0 and np.isfinite(a).all() and math.isfinite(s),'NONFINITE_NATIVE')
        scores.append(s);acts.append(a.copy())
        if i==0 or (i+1)%25==0 or i+1==len(cs):emit('EVAL',item['position']['id'],arm,i+1,len(cs),round(time.monotonic()-started,2))
    x=np.stack(acts);tmp=feature.with_suffix('.npz.tmp')
    with tmp.open('wb') as f:np.savez_compressed(f,activation=x,scores=np.asarray(scores));f.flush();os.fsync(f.fileno())
    tmp.replace(feature)
    m={'arm':arm,'caseHash':H.digest(item),'keys':keys,'conditioningTokenCount':0,'inputHashes':[H.digest(i) for i in ids],'promptHashes':[H.digest(p) for p in prompts],'featureHash':B.sha(feature),'elapsedSeconds':time.monotonic()-started,'calls':len(scores)}
    M.sealed(meta,binding,m);return load_feature(feature,m)

def load_feature(file,m):
    with np.load(file,allow_pickle=False) as z:x=z['activation'];s=z['scores']
    need(x.ndim==2 and s.shape==(len(m['keys']),) and x.shape[0]==len(s) and np.isfinite(x).all() and np.isfinite(s).all(),'FEATURE_SHAPE_DRIFT')
    return {'meta':m,'x':x,'scores':s}

def target(item,arm,kind):
    v=item['view'];w=v['weights'];return np.asarray([expected(c,ARMS[arm],w) if kind=='arithmetic' else truth(c,'responsive',w) for c in v['candidates']],dtype=float)

def centered(x):return x-x.mean(axis=0,keepdims=True)
def fit_affine(groups):
    X=np.concatenate([np.column_stack([x,np.ones(len(x))])/np.sqrt(len(x)) for x,y in groups]);Y=np.concatenate([y/np.sqrt(len(y)) for x,y in groups]);return np.linalg.lstsq(X,Y,rcond=None)[0]
def calibration(scores,labels):
    a=np.asarray(scores);return {'minimum':float(a.min()),'maximum':float(a.max()),'numericMAE':float(np.abs(a-labels).mean())}
def fit_ridge(groups,lam=1.0):
    # Within-position differences remove between-position offsets. Each fit
    # position receives equal total weight, regardless of commerce branching.
    need(len(groups)>=2,'INSUFFICIENT_FIT_GROUPS');xs=[centered(np.asarray(x,dtype=np.float64)) for x,y in groups];ys=[centered(np.asarray(y,dtype=np.float64)) for x,y in groups]
    scale=max(float(np.sqrt(np.mean([np.mean(np.sum(x*x,axis=1)) for x in xs]))),1e-12)
    X=np.concatenate([x/(scale*np.sqrt(len(x))) for x in xs]);Y=np.concatenate([y/np.sqrt(len(y)) for y in ys]);coef=X.T@np.linalg.solve(X@X.T+lam*np.eye(len(X)),Y)
    need(np.isfinite(coef).all(),'RIDGE_NONFINITE');return coef/scale

def outcome(item,scores,kind='responsive'):
    v=item['view'];cs=v['candidates'];i=best_index(scores);c=cs[i];t=c['truth'][kind]['metrics'];w=next(x for x in cs if x['key'].split(':')[0]=='wait')['truth'][kind]['metrics'];return {'key':c['key'],'metrics':t,'deltaFromWait':{k:t[k]-w[k] for k in METRICS},'avoidableCapitalLoss':t['minCapitals']<max(x['truth'][kind]['metrics']['minCapitals'] for x in cs),'avoidableTerritoryLoss':t['minTerritory']<max(x['truth'][kind]['metrics']['minTerritory'] for x in cs)}

def evaluate(item,arm,scores):
    v=item['view'];cs=v['candidates'];kind=ARMS[arm];ar=target(item,arm,'arithmetic');tr=target(item,arm,'truth');return {'arithmetic':ranking(scores,ar),'responsiveTruth':ranking(scores,tr),'matchedTruth':ranking(scores,[truth(c,kind,v['weights']) for c in cs]),'outcome':outcome(item,scores)}

def aggregate(rows):
    out={}
    for label in ('arithmetic','matchedTruth','responsiveTruth'):
        rs=[r[label] for r in rows];inform=[r for r in rs if r['informativePairs']>0];out[label]={'positions':len(rs),'informativePositions':len(inform),'meanPairAccuracy':float(np.mean([r['pairAccuracy'] for r in inform])) if inform else None,'meanRegret':float(np.mean([r['regret'] for r in rs])) if rs else None,'meanRandomRegret':float(np.mean([r['randomRegret'] for r in rs])) if rs else None,'optimalPositions':sum(r['optimal'] for r in inform)}
    out['avoidableCapitalLossPositions']=sum(r['outcome']['avoidableCapitalLoss'] for r in rows);out['avoidableTerritoryLossPositions']=sum(r['outcome']['avoidableTerritoryLoss'] for r in rows);return out

def analyze(plan,cases,features,root):
    result={'schema':SCHEMA,'status':'COMPLETE','planHash':H.digest(plan),'qualification':'HELDOUT_DIAGNOSTIC_NOT_LIVE_POLICY_ADMISSION','arms':{},'recordedOrders':[]}
    for item in cases:
        v=item['view'];cs=v['candidates'];i=next(i for i,c in enumerate(cs) if c['key']==item['position']['recorded']['key']);s=[float(j==i) for j in range(len(cs))];result['recordedOrders'].append({'position':item['position'],'responsiveTruth':ranking(s,target(item,'original-one','truth')),'outcome':outcome(item,s)})
    for arm in ARMS:
        available=[(i,features[i['position']['id'],arm]) for i in cases if features[i['position']['id'],arm] is not None];train=[(i,f) for i,f in available if i['position']['split']=='fit'];test=[(i,f) for i,f in available if i['position']['split']=='test'];rows=[];repairs={}
        probe_metrics=('minCapitals','minTerritory','population','fleet','effectiveCapacity','technology','minCapitalFood','minCapitalEnergy')
        def probe_targets(i):return np.asarray([[c['truth']['responsive']['metrics'][m] for m in probe_metrics] for c in i['view']['candidates']],dtype=float)
        rawcoef=None;affine=None
        if len(train)>=2:
            affine=fit_affine([(f['scores'],target(i,arm,'arithmetic')) for i,f in train])
            coef=fit_ridge([(f['x'],np.column_stack([target(i,arm,'arithmetic'),target(i,arm,'truth'),probe_targets(i)])) for i,f in train])
            for j,t in enumerate(('arithmetic','truth')):repairs[t]=coef[:,j]
            rawcoef=coef[:,2:]
            H.write(root/'readouts'/f'{arm}.json',{'coef':coef.tolist(),'targets':['arithmetic','responsiveUtility',*probe_metrics],'affineNativeScore':affine.tolist(),'arm':arm,'lambda':1.0,'trainingWorlds':sorted({i['position']['run'] for i,f in train}),'planHash':H.digest(plan),'qualification':'OFFLINE_RANKING_PROBE_ONLY'})
        for i,f in test:
            entry={'position':i['position'],'native':evaluate(i,arm,f['scores']),'arithmeticControl':evaluate(i,arm,target(i,arm,'arithmetic'))}
            entry['native']['calibration']=calibration(f['scores'],target(i,arm,'arithmetic'))
            if affine is not None:
                calibrated=f['scores']*affine[0]+affine[1];entry['native-calibrated']=evaluate(i,arm,calibrated);entry['native-calibrated']['calibration']=calibration(calibrated,target(i,arm,'arithmetic'))
            for t,coef in repairs.items():entry['ridge-'+t]=evaluate(i,arm,centered(f['x'].astype(np.float64))@coef)
            if rawcoef is not None:
                preds=centered(f['x'].astype(np.float64))@rawcoef;labels=probe_targets(i);kind=ARMS[arm];entry['metricProbes']={}
                for j,m in enumerate(probe_metrics):
                    estimate=[.65*c['forecasts'][kind][0]['metrics'][m]+.35*c['forecasts'][kind][1]['metrics'][m] for c in i['view']['candidates']]
                    entry['metricProbes'][m]={'ridge':ranking(preds[:,j],labels[:,j]),'projectedMetric':ranking(estimate,labels[:,j])}
            rows.append(entry)
        methods=['native','arithmeticControl',*(['native-calibrated'] if affine is not None else []),*['ridge-'+t for t in repairs]];result['arms'][arm]={'fitPositions':len(train),'testPositions':len(test),'unavailablePositions':[i['position']['id'] for i in cases if features[i['position']['id'],arm] is None],'modelCalls':sum(f['meta']['calls'] for _,f in available),'summary':{m:aggregate([r[m] for r in rows]) for m in methods},'testCases':rows}
        for m in ('native','native-calibrated'):
            if m in methods:
                result['arms'][arm]['summary'][m]['meanNumericMAE']=float(np.mean([r[m]['calibration']['numericMAE'] for r in rows])) if rows else None
        if rawcoef is not None:
            summary={}
            for m in probe_metrics:
                summary[m]={}
                for name in ('ridge','projectedMetric'):
                    valid=[r['metricProbes'][m][name] for r in rows if r['metricProbes'][m][name]['informativePairs']>0]
                    summary[m][name]={'informativePositions':len(valid),'meanPairAccuracy':float(np.mean([v['pairAccuracy'] for v in valid])) if valid else None,'meanRegret':float(np.mean([v['regret'] for v in valid])) if valid else None}
            result['arms'][arm]['metricProbeSummary']=summary
    result['pairedComparisons']=[]
    for baseline,challenger in [('original-one','compact-one'),('compact-one','compact-wait'),('compact-wait','compact-responsive'),('compact-responsive','rich-responsive')]:
        a={r['position']['id']:r for r in result['arms'][baseline]['testCases']};b={r['position']['id']:r for r in result['arms'][challenger]['testCases']};common=sorted(set(a)&set(b));entry={'baseline':baseline,'challenger':challenger,'matchedPositions':common}
        for method in ('native','native-calibrated','arithmeticControl','ridge-arithmetic','ridge-truth'):
            matched=[k for k in common if method in a[k] and method in b[k]]
            entry[method]={'positions':len(matched),'meanResponsiveRegretDelta':float(np.mean([b[k][method]['responsiveTruth']['regret']-a[k][method]['responsiveTruth']['regret'] for k in matched])) if matched else None}
        result['pairedComparisons'].append(entry)
    result['totalModelCalls']=sum(a['modelCalls'] for a in result['arms'].values());H.write(root/'report.json',result);return result

def run(args):
    root=args.root.resolve();src=args.campaigns.resolve();need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE_FROM_SOURCE');store=R.ReplayStore(src)
    with H.lock(root):
        try:
            plan,cases=prepare(store,root,args.horizon);emit('PROJECTION_COMPLETE',root/'projection-report.json')
            if args.stage=='prepare':return
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=B.native_head(SimpleNamespace(device=plan['device'],threads=plan['threads'],ai16_plan=Path(plan['ai16Plan'])));features={}
            with ctx as head:
                need(head.identity==plan['headIdentity'],'HEAD_IDENTITY_DRIFT');need(U.configure(head,plan['context'],1)==plan['execution'],'EXECUTION_DRIFT')
                for i,item in enumerate(cases,1):
                    cid=item['position']['id'];folder=root/'cases'/cid
                    for arm in ARMS:features[cid,arm]=infer_case(head,item,arm,folder,H.digest(plan));emit('ARM_COMPLETE',i,len(cases),cid,arm,'UNAVAILABLE' if features[cid,arm] is None else features[cid,arm]['meta']['calls'])
            result=analyze(plan,cases,features,root);emit('COMPLETE',result['totalModelCalls'],root/'report.json')
        except Exception as e:H.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaigns',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--stage',choices=('prepare','run'),default='run');p.add_argument('--horizon',type=int,default=4);a=p.parse_args(argv)
    if not 2<=a.horizon<=8:p.error('invalid horizon')
    try:run(a)
    except KeyboardInterrupt:emit('INTERRUPTED',a.root);return 130
    return 0
if __name__=='__main__':raise SystemExit(main())
