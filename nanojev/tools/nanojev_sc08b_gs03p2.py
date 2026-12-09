"""GS03P2: rapid matched prompt bakeoff, read-only reuse of GS03P captures."""
from __future__ import annotations
import argparse, collections, gc, os, traceback
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs03p as P
from tools import nanojev_sc08b_gs03a as A
from tools import nanojev_sc08b_gs03a_screen as S
from tools import nanojev_sc08b_gs03 as D
SCHEMA='nanojev.gs03p2.small-prompt-bakeoff.v1'
CAP=400
CACHED=('original','matched_scalar','win_probability','component_probability')
MODES=(*CACHED,'pairwise','trajectory','combined')
SPLITS=('train','exam','regression')

def log(*args): print('GS03P2',*args,flush=True)

def win(a,b):
    return np.where(a>b+1e-8,1.,np.where(a<b-1e-8,0.,.5))

def vectors(c,kind):
    p=c['forecasts'][kind];A.need(len(p)==2 and all(x is not None for x in p),'MISSING_FORECAST '+kind)
    return np.array([x['vector'] for x in p],float)

def weights(v):
    w=np.asarray(v['weights'],float);A.need((w>=0).all() and w.sum()>0,'INVALID_WEIGHTS');return w/w.sum()

def pair_prompt(v,a,b):
    x,y=vectors(a,'responsive'),vectors(b,'responsive');w=weights(v)
    prompt=(f'Objective weights (progress, security, welfare, economy, legitimacy): {v["weights"]}. '
            'Two possible forecasts have probabilities 0.65 and 0.35 in that order. '
            f'Option A forecast vectors: {x.tolist()}. Option B forecast vectors: {y.tolist()}. '
            'Utility is the weighted mean of the five components. Compare expected utility over both forecasts. '
            'Return 1 if A is better, 0 if B is better, and 0.5 if equal. Return only the number.')
    return prompt,float(win(P.W@(x@w),P.W@(y@w)))

def trajectory_prompt(v,c,wait):
    w=weights(v);x=[vectors(c,k) for k in ('one','responsive')];y=[vectors(wait,k) for k in ('one','responsive')]
    prompt=(f'Objective weights (progress, security, welfare, economy, legitimacy): {v["weights"]}. '
            'Hypothesis probabilities are 0.65 and 0.35. First checkpoint is one isolated action and tick; '
            f'second is the {v["horizon"]}-turn responsive forecast including other actors. '
            f'Candidate checkpoint vectors: {[z.tolist() for z in x]}. Wait checkpoint vectors: {[z.tolist() for z in y]}. '
            'Select either checkpoint with equal probability and one hypothesis by its probability. '
            'What is the probability the candidate has higher weighted utility than wait at that same checkpoint and hypothesis? '
            'Count ties as half. Return only the number from 0 to 1.')
    return prompt,float(np.mean([P.W@win(a@w,b@w) for a,b in zip(x,y)]))

def schedule(case):
    keys=case['keys'];A.need(len(keys)>=2 and len(set(keys))==len(keys),'INVALID_LEGAL_SET')
    options=[k for k in keys if not k.startswith('wait:')];A.need(options,'NO_NONWAIT_ANCHOR')
    anchor=min(options,key=lambda k:A.digest([case['id'],k,'anchor']))
    others=[k for k in keys if k!=anchor];reverse=min(others,key=lambda k:A.digest([case['id'],k,'reverse']))
    return anchor,others,reverse

def validate_parent(prior,screen,parent,gs03):
    pp=A.read(prior/'plan.json');old=A.read(prior/'deck.json');report=A.read(prior/'report.json');sp=A.read(screen/'plan.json');sr=A.read(screen/'report.json');pr,_,_=S.source_parent(parent);gp=D.R.envelope(gs03/'plan.json')
    expected={**A.sources(),'GS03A1':A.sha(S.__file__),'GS03P':A.sha(P.__file__)}
    A.need(pp['schema']==P.SCHEMA and pp['sources']==expected and pp['deckHash']==A.digest(old) and report['planHash']==A.digest(pp) and report['status']=='COMPLETE','GS03P_DRIFT')
    A.need(sp['schema']==S.SCHEMA and sp['sources']=={**A.sources(),'GS03A1':A.sha(S.__file__)} and pp['screenPlan']==A.digest(sp) and pp['screenDeckSHA']==A.sha(screen/'deck.json') and pp['screenReportSHA']==A.sha(screen/'report.json') and sr['status']=='COMPLETE' and sr['planHash']==A.digest(sp),'SCREEN_DRIFT')
    A.need(pp['parentPlan']==A.digest(pr) and pp['gs03Plan']==gp['binding']==D.H.digest(gp['payload']) and pp['headIdentity']==sp['headIdentity']==pr['headIdentity']==gp['payload']['headIdentity'],'LINEAGE_DRIFT')
    A.need(pp['conditioning']=='NONE_EMPTY_TOKEN_SEQUENCE','CONDITIONING_DRIFT')
    return pp,old,sr,gp

def verify_cache(prior,pp,old):
    # Fail closed before GPU load: missing parent chunks cannot silently inflate the call budget.
    identity=A.read(prior/'capture-identity.json');cr=A.read(prior/'capture-report.json');prompts=list(dict.fromkeys(r['prompt'] for r in old))
    A.need(cr['status']=='COMPLETE' and cr['identity']==identity and identity['head']==pp['headIdentity'] and identity['deck']==A.digest(old) and identity['source']==pp['sources'],'PARENT_CAPTURE_DRIFT')
    for model in ('base','lora'):
        for start in range(0,len(prompts),32):
            ps=prompts[start:start+32];p=prior/'features'/model/f'{start:06d}.npz';r=A.read(p.with_suffix('.json'))
            A.need(r['key']==A.digest([identity,model,start,ps]) and r['conditioningTokens']==0 and len(r['inputHashes'])==len(ps) and p.exists() and A.sha(p)==r['sha256'],'PARENT_CHUNK_DRIFT '+str(p))
    return set(prompts)

def make_deck(cases,old,views):
    rows=[];schedules={};old_map={(r['group'],r['mode'],r['key']):r for r in old}
    for case in cases:
        g='strategic:'+case['id'];v=views[case['id']];cs={c['key']:c for c in v['candidates']};A.need(list(cs)==case['keys'],'LEGAL_SET_DRIFT '+g)
        anchor,others,reverse=schedule(case);schedules[g]={'anchor':anchor,'reverse':reverse,'keys':case['keys'],'split':case['split']};wait=next(c for k,c in cs.items() if k.startswith('wait:'))
        for k in case['keys']:
            base=old_map[g,'original',k];A.need(base['split']==case['split'],'SPLIT_DRIFT');c=cs[k]
            for m in CACHED:
                r=old_map[g,m,k];prompt,target=P.formulation(v,c,wait,m);A.need(r['prompt']==prompt and abs(r['target']-target)<1e-7 and r['truth']==base['truth'],'CACHED_LABEL_DRIFT');rows.append(dict(r))
            p,t=trajectory_prompt(v,c,wait);rows.append(dict(base,mode='trajectory',prompt=p,target=t))
            if k!=anchor:
                p,t=pair_prompt(v,c,cs[anchor]);rows.append(dict(base,mode='pairwise',prompt=p,target=t,reference=anchor))
                if k==reverse:
                    p,t=pair_prompt(v,cs[anchor],c);rows.append(dict(base,mode='reverse',prompt=p,target=t,reference=anchor))
    return rows,schedules

def prepare(prior,screen,parent,gs03,root):
    pp,old,sr,gp=validate_parent(prior,screen,parent,gs03);cached=verify_cache(prior,pp,old);cases=pp['cases'];counts=collections.Counter(c['split'] for c in cases)
    A.need(counts=={'train':3,'exam':4,'regression':2},'EXPECTED_3_4_2_POSITIONS');views={}
    for c in cases:
        cid=c['id'];reg=c['split']=='regression';path=gs03/'cases'/cid/'case.json' if reg else parent/'strategic'/f'{cid}.json';item=D.M.sealed(path,gp['binding'] if reg else pp['parentPlan']);A.need(A.digest(item)==c['hash'],'CASE_DRIFT '+cid);views[cid]=item['view']
    deck,schedules=make_deck(cases,old,views);new={r['prompt'] for r in deck}-cached;A.need(2*len(new)<=CAP,'NEW_CALL_BUDGET_EXCEEDED')
    # The prior exact model/tokenizer identity is rechecked by cache_capture itself.
    plan={**{k:pp[k] for k in ('headIdentity','context','device','threads','readoutHashes','conditioning')},'schema':SCHEMA,'sources':{**pp['sources'],'GS03P2':A.sha(__file__)},'priorPlan':A.digest(pp),'priorReportSHA':A.sha(prior/'report.json'),'priorCaptureSHA':A.sha(prior/'capture-report.json'),'cases':cases,'schedules':schedules,'deckHash':A.digest(deck),'newCallsUpperBound':2*len(new),'qualification':'MATCHED_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION'}
    A.seal(root/'plan.json',plan);A.seal(root/'deck.json',deck);A.write(root/'prepare-report.json',{'status':'COMPLETE','planHash':A.digest(plan),'positions':dict(counts),'candidates':sum(len(c['keys']) for c in cases),'newCallsUpperBound':2*len(new),'reusedUniquePrompts':len({r['prompt'] for r in deck}&cached),'uniquePrompts':len({r['prompt'] for r in deck})});log('PREPARED',dict(counts),'new calls <=',2*len(new));return plan,deck,pp,old,sr

def fit_groups(deck,mode):
    # Any repeated evaluation wording is excluded from fitting, including reversal rows.
    held={r['prompt'] for r in deck if r['split']!='train'};out=[];removed=0
    for j in P.groups(deck,mode,'train').values():
        keep=[i for i in j if deck[i]['prompt'] not in held];removed+=len(j)-len(keep)
        if keep:out.append(keep)
    return out,removed

def pair_scores(deck,plan,pred):
    # Complete legal set scored against a non-wait anchor. The anchor itself is a tie.
    out=np.zeros(len(deck));checks={}
    for split in SPLITS:
        rev=[];edge_correct=[];oor=0;edges=0
        for g,j in P.groups(deck,'original',split).items():
            sc=plan['schedules'][g];forward={deck[i]['key']:i for i in P.groups(deck,'pairwise',split)[g]};reverse=P.groups(deck,'reverse',split)[g][0]
            A.need(set(forward)==set(sc['keys'])-{sc['anchor']},'PAIR_COVERAGE_DRIFT');a=forward[sc['reverse']];f=float(pred[a]);r=float(pred[reverse]);rev.append(abs(f+r-1));
            for k,i in forward.items():
                val=float(pred[i]);t=deck[i]['target'];edges+=1;oor+=int(not 0<=val<=1);edge_correct.append(int((0 if val<.25 else 1 if val>.75 else .5)==t))
            for i in j:out[i]=.5 if deck[i]['key']==sc['anchor'] else pred[forward[deck[i]['key']]]
        checks[split]={'forwardEdges':edges,'ternaryAccuracy':float(np.mean(edge_correct)),'outOfRange':oor,'reversalPairs':len(rev),'meanReversalError':float(np.mean(rev))}
    return out,checks

def strip_absolute(rr):
    for s in rr.values():
        for k in ('numericMAE','probabilityOutOfRange','probabilityMSEClipped','formulationRank'):s[k]=None
    return rr

def combine(deck,pair,p):
    # Equal midrank blend: direct comparison, component probability and trajectory.
    out=np.zeros(len(deck))
    for split in SPLITS:
        for g,j in P.groups(deck,'original',split).items():
            vs=[pair[j]]
            for m in ('component_probability','trajectory'):
                k=P.groups(deck,m,split)[g];A.need([deck[i]['key'] for i in k]==[deck[i]['key'] for i in j],'ORDER_DRIFT');vs.append(p[m][k])
            ranks=[]
            for v in vs:
                d=v[:,None]-v[None,:];ranks.append(((d>1e-10)+.5*(abs(d)<=1e-10)).mean(1))
            out[j]=np.mean(ranks,axis=0)
    return out

def frozen_heads(plan,features,native,screen,sr,torch):
    out={'lora-native-wide':native}
    for model,raw in features.items():
        name=sr['representations'][model]['selectedByDev'];x=A.feature(raw,name);geo=screen/'readouts'/f'{model}-{name}-geometric.npz';A.need(A.sha(geo)==plan['readoutHashes'][model+'-geometric'],'GEOMETRIC_DRIFT')
        with np.load(geo,allow_pickle=False) as z:out[model+'-geometric']=P.geometric_frozen(x,{k:z[k] for k in z.files})
        if model=='lora':
            p=screen/'training/lora-joint/best.pt';meta=sr['arms']['lora-joint'];A.need(A.sha(p)==meta['sha256']==plan['readoutHashes']['lora-joint'] and meta['representation']==name,'JOINT_DRIFT');nn=torch.nn;width=x.shape[1]
            class Joint(nn.Module):
                def __init__(self):
                    super().__init__();self.body=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,512),nn.GELU(),nn.Linear(512,128),nn.GELU());self.value=nn.Linear(128,1);self.sign=nn.Linear(128,3);self.mag=nn.Linear(128,1)
                def forward(self,x):return self.value(self.body(x)).flatten()
            st=torch.load(p,map_location='cpu',weights_only=True);A.need(st['inputWidth']==width and st['kind']=='joint','JOINT_ARCHITECTURE_DRIFT');net=Joint();net.load_state_dict(st['net']);net.eval()
            with torch.inference_mode():out['lora-joint']=A.inv(net(torch.tensor(x,dtype=torch.float32)).numpy())
    return out

def evaluate(plan,deck,features,native,screen,sr,torch):
    y=np.array([r['target'] for r in deck]);report={'schema':SCHEMA,'status':'COMPLETE','planHash':A.digest(plan),'qualification':plan['qualification'],'controls':{},'arms':{},'pairDiagnostics':{},'fitAudit':{},'skipped':{},'limitations':['Previously examined positions, 3 fit/4 exam/2 historical regression. No independent qualification.','Pairwise uses a deterministic non-wait anchor with one reversal per position. Ordinal ties lose magnitude and can be uninformative; exact control exposes that loss.','Trajectory uses one isolated tick and a responsive horizon, not a full path under the same policy. Probabilities describe two assumed hypotheses and two checkpoints, not calibrated future risk.','No neural gradient training; matched scalar ridge and centered ridge fit only on train. Frozen scalar heads are transfer diagnostics, not calibrated probabilities.','Combined is a fixed equal-rank blend; no exam-selected weights.']}
    # P.score applies the same strategic truth and regret even for new modes. For
    # trajectory add range/MSE explicitly rather than changing GS03P source.
    def scores(mode,p):
        rr=P.score(deck,mode,p)
        if mode=='trajectory':
            for s,v in rr.items():
                j=[i for i,r in enumerate(deck) if r['mode']==mode and r['split']==s];v['probabilityOutOfRange']=int(np.sum((p[j]<0)|(p[j]>1)));v['probabilityMSEClipped']=float(np.mean((y[j]-np.clip(p[j],0,1))**2))
        return rr
    def record(name,preds,section,centered=False):
        for m,p in preds.items():
            if m=='pairwise':continue
            rr=scores(m,p)
            if centered:
                for v in rr.values():
                    for k in ('numericMAE','probabilityOutOfRange','probabilityMSEClipped'):v[k]=None
            report[section][name+m]=rr
        if 'pairwise' in preds:
            pair,diag=pair_scores(deck,plan,preds['pairwise']);report['pairDiagnostics'][name+'pairwise']=diag;report[section][name+'pairwise']=strip_absolute(P.score(deck,'original',pair))
            if all(m in preds for m in ('component_probability','trajectory')):report[section][name+'combined']=strip_absolute(P.score(deck,'original',combine(deck,pair,preds)))
    record('',{m:y for m in (*CACHED,'pairwise','trajectory')},'controls')
    for name,p in frozen_heads(plan,features,native,screen,sr,torch).items():record(name+'/',{m:p for m in (*CACHED,'pairwise','trajectory')},'arms')
    for model,raw in features.items():
        x=A.feature(raw,sr['representations'][model]['selectedByDev']);matched={};centered={}
        for m in (*CACHED,'pairwise','trajectory'):
            fit,removed=fit_groups(deck,m);report['fitAudit'][m]={'groups':len(fit),'rows':sum(map(len,fit)),'evaluationPromptOverlapsRemoved':removed}
            if len(fit)<2:report['skipped'][model+'/'+m]='fewer than two disjoint fit groups';continue
            # Include reverse examples only if they do not match any held-out wording.
            if m=='pairwise':
                reverse_fit,_=fit_groups(deck,'reverse');by={deck[j[0]]['group']:j for j in reverse_fit};fit=[j+by.get(deck[j[0]]['group'],[]) for j in fit]
            matched[m]=P.fit_scalar(x,y,fit)
            if m!='pairwise':
                coef=D.fit_ridge([(x[j],y[j]) for j in fit]);p=np.zeros(len(deck))
                for s in SPLITS:
                    for j in P.groups(deck,m,s).values():p[j]=D.centered(x[j].astype(float))@coef
                centered[m]=p
        record(model+'-matched-ridge/',matched,'arms');record(model+'-centered-ridge/',centered,'arms',True)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('prior','screen','parent','gs03','root'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');a=p.parse_args(argv);prior,screen,parent,gs03,root=[getattr(a,k).resolve() for k in ('prior','screen','parent','gs03','root')]
    for src in (prior,screen,parent,gs03):A.need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    with D.H.lock(screen),D.H.lock(parent),D.H.lock(prior),D.H.lock(root):
        try:
            plan,deck,pp,old,sr=prepare(prior,screen,parent,gs03,root)
            if a.stage=='prepare':return 0
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';gp=D.R.envelope(gs03/'plan.json')['payload'];log('LOADING_NATIVE_MODEL');ctx,_=D.B.native_head(SimpleNamespace(device=plan['device'],threads=plan['threads'],ai16_plan=Path(gp['ai16Plan'])))
            with ctx as head:
                A.need(D.U.configure(head,plan['context'],1)==gp['execution'],'EXECUTION_DRIFT');log('VERIFY_AND_REUSE_CAPTURE');features,native=S.cache_capture(head,deck,root,plan,prior,old,pp);torch=head.torch
            del head,ctx;gc.collect()
            if torch.cuda.is_available():torch.cuda.empty_cache()
            capture=A.read(root/'capture-report.json')['modes'];A.need(sum(v['liveCallsThisInvocation'] for v in capture.values())<=plan['newCallsUpperBound'],'LIVE_CALL_BUDGET_DRIFT');log('EVALUATING_HEADS');report=evaluate(plan,deck,features,native,screen,sr,torch);report['capture']=capture;A.write(root/'report.json',report)
            summary={k:report[k] for k in ('schema','status','planHash','qualification','capture','limitations','fitAudit','skipped','pairDiagnostics')};summary['positions']=A.read(root/'prepare-report.json');summary['results']=[]
            for sec in ('controls','arms'):
                for name,splits in report[sec].items():
                    e,r=splits['exam'],splits['regression'];summary['results'].append({'arm':name,'exactControl':sec=='controls','examRegret':e['meanRegret'],'examTruthRank':e['truthRank'],'examOptimal':e['optimal'],'regressionRegret':r['meanRegret'],'regressionCapitalLosses':r['capitalLosses'],'regressionTerritoryLosses':r['territoryLosses'],'examProbabilityMAE':e['numericMAE'] if name.endswith(('probability','trajectory')) else None,'examProbabilityOutOfRange':e['probabilityOutOfRange'],'examProbabilityMSEClipped':e['probabilityMSEClipped']})
            A.write(root/'summary-report.json',summary);log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
