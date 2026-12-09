"""GS03P3: bounded complementary strategic readouts, offline diagnostics only."""
from __future__ import annotations
import argparse, collections, gc, os, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs03p2 as Q
from tools import nanojev_sc08b_gs03p as P
from tools import nanojev_sc08b_gs03a as A
from tools import nanojev_sc08b_gs03a_screen as S
from tools import nanojev_sc08b_gs03 as D
SCHEMA='nanojev.gs03p3.complementary-intelligence.v1'
CAP=400
SPLITS=('train','exam','regression','fresh_ordinary','fresh_crisis')
MODES=(*Q.CACHED,'pairwise','trajectory','worst_case')

def log(*a): print('GS03P3',*a,flush=True)

def worst_prompt(v,c,wait):
    x=Q.vectors(c,'responsive');w=Q.weights(v)
    def detail(z):return [{'vector':f['vector'],'minimumCapitals':f['metrics']['minCapitals'],'minimumTerritory':f['metrics']['minTerritory']} for f in P.forecast(z)]
    text=(f'Objective weights for progress, security, welfare, economy, legitimacy: {v["weights"]}. '
          f'Two possible responsive forecasts for the candidate: {A.json.dumps(detail(c),separators=(",",":"))}. '
          f'Two possible responsive forecasts for waiting: {A.json.dumps(detail(wait),separators=(",",":"))}. '
          f'Initial capitals: {v["initial"]["capitals"]}; initial territory: {v["initial"]["territory"]}. '
          'Utility is the weighted mean of the five vector entries. Consider the less favorable of the two candidate forecasts, regardless of its probability. '
          'What is the candidate utility in that worst case? Return only the number.')
    return text,float(np.min(x@w))

def validate(prior,previous,screen,parent,gs03):
    pp,old,sr,gp=Q.validate_parent(previous,screen,parent,gs03)
    plan=A.read(prior/'plan.json');deck=A.read(prior/'deck.json');rep=A.read(prior/'report.json')
    A.need(plan['schema']==Q.SCHEMA and plan['sources']=={**pp['sources'],'GS03P2':A.sha(Q.__file__)} and plan['priorPlan']==A.digest(pp) and plan['priorReportSHA']==A.sha(previous/'report.json') and plan['priorCaptureSHA']==A.sha(previous/'capture-report.json') and plan['deckHash']==A.digest(deck) and rep['planHash']==A.digest(plan) and rep['status']=='COMPLETE','GS03P2_DRIFT')
    A.need(plan['cases']==pp['cases'] and all(plan[k]==pp[k] for k in ('headIdentity','context','device','threads','readoutHashes','conditioning')),'GS03P2_LINEAGE_DRIFT')
    cached=Q.verify_cache(prior,plan,deck)
    return plan,deck,sr,gp,cached

def read_cache(prior,plan,deck):
    Q.verify_cache(prior,plan,deck);prompts=list(dict.fromkeys(r['prompt'] for r in deck));lookup={p:i for i,p in enumerate(prompts)};idx=[lookup[r['prompt']] for r in deck];features={};native=None
    for model in ('lora','base'):
        xx=[];ss=[]
        for start in range(0,len(prompts),32):
            with np.load(prior/'features'/model/f'{start:06d}.npz',allow_pickle=False) as z:x=z['x'];s=z['scores']
            A.need(x.ndim==3 and x.shape[:2]==(len(prompts[start:start+32]),4) and s.shape==(len(x),) and np.isfinite(x).all() and np.isfinite(s).all(),'CACHE_SHAPE_DRIFT');xx.append(x);ss.append(s)
        features[model]=np.concatenate(xx)[idx]
        if model=='lora':native=np.concatenate(ss)[idx]
    return features,native

def row(c,v,case,mode,p,t,**extra):
    m=c['truth']['responsive']['metrics'];return dict(split=case['split'],group='strategic:'+case['id'],mode=mode,prompt=p,target=float(t),truth=D.truth(c,'responsive',v['weights']),key=c['key'],minCapitals=m['minCapitals'],minTerritory=m['minTerritory'],**extra)

def fresh_rows(case,v):
    cs={c['key']:c for c in v['candidates']};A.need(list(cs)==case['keys'],'FRESH_LEGAL_DRIFT');wait=next(c for k,c in cs.items() if k.startswith('wait:'));anchor,others,rev=Q.schedule(case);rows=[]
    for k,c in cs.items():
        for mode in Q.CACHED:
            p,t=P.formulation(v,c,wait,mode);rows.append(row(c,v,case,mode,p,t))
        for mode,fn in [('trajectory',Q.trajectory_prompt),('worst_case',worst_prompt)]:
            p,t=fn(v,c,wait);rows.append(row(c,v,case,mode,p,t))
        if k!=anchor:
            p,t=Q.pair_prompt(v,c,cs[anchor]);rows.append(row(c,v,case,'pairwise',p,t,reference=anchor))
            if k==rev:
                p,t=Q.pair_prompt(v,cs[anchor],c);rows.append(row(c,v,case,'reverse',p,t,reference=anchor))
    return rows,{'anchor':anchor,'reverse':rev,'keys':case['keys'],'split':case['split']}

def prior_views(plan,parent,gs03,gp):
    pp=A.read(parent/'plan.json');out={}
    for c in plan['cases']:
        cid=c['id'];reg=c['split']=='regression';p=gs03/'cases'/cid/'case.json' if reg else parent/'strategic'/f'{cid}.json';item=D.M.sealed(p,gp['binding'] if reg else A.digest(pp));A.need(A.digest(item)==c['hash'],'PRIOR_CASE_DRIFT');out[cid]=item['view']
    return out

def available_frames(w,kind,seen,limit):
    """Only archived decision metadata, not counterfactual labels, determines candidates."""
    frames=w['frames'];seat=0;loss=None
    if kind=='fresh_crisis':
        seats=[int(k) for k,p in w['spec']['policies'].items() if p=='F'];A.need(len(seats)==1,'NO_F_SEAT');seat=seats[0]
        loss=next((i for i in range(1,len(frames)) if any(a['owner']==seat and b['owner']!=seat for a,b in zip(frames[i-1]['state']['systems'],frames[i]['state']['systems']))),None)
        if loss is None:return []
    choices=[]
    for i,f in enumerate(frames[1:],1):
        d=f.get('decision');
        if not d:continue
        a=d['actor'];s=frames[i-1]['state'];h=D.H.digest(s);n=d['legalCount']
        if h in seen or not 2<=n<=limit:continue
        if kind=='fresh_crisis':
            if a//6!=seat or a%6 not in (0,2) or i>=loss:continue
            key=(loss-i,a%6!=2,n,i)
        else:
            if a!=1 or s['t']<1:continue
            key=(s['t'],n,i)
        choices.append((key,i,a,s,h,n,loss))
    return sorted(choices,key=lambda x:x[0])

def make_full(plan,old,root,parent,gs03,gp,cached,campaigns):
    views=prior_views(plan,parent,gs03,gp);deck=[dict(r) for r in old];schedules=dict(plan['schedules']);cases=list(plan['cases']);fresh=[];skipped=[]
    for c in cases:
        v=views[c['id']];wait=next(x for x in v['candidates'] if x['key'].startswith('wait:'))
        for x in v['candidates']:
            p,t=worst_prompt(v,x,wait);deck.append(row(x,v,c,'worst_case',p,t))
    store=D.R.ReplayStore(campaigns);A.need(D.H.digest(store.plan)==gp['payload']['sourcePlanHash'] and store.plan['sources']==D.G.sources(),'CAMPAIGN_SOURCE_DRIFT')
    seen={p['stateHash'] for p in gp['payload']['positions']};pp=A.read(parent/'plan.json')
    for path in sorted((parent/'strategic').glob('*.json')):seen.add(D.M.sealed(path,A.digest(pp))['position']['stateHash'])
    # Predetermined ordinary world and two independently archived crisis rotations.
    # At most three added positions, no action pruning and no outcome-selected alternatives.
    for run,kind,limit in [('competition-passive','fresh_ordinary',4),('heldout-F-mobilization-rotation-2','fresh_crisis',8),('heldout-F-mobilization-rotation-1','fresh_crisis',8)]:
        remain=(CAP//2-len({r['prompt'] for r in deck}-cached))//7
        if remain<2:skipped.append({'run':run,'reason':'budget'});continue
        log('FRESH_ARCHIVE',run,'candidate cap',min(limit,remain));w=store.load(run);A.need(w['complete'],'INCOMPLETE_FRESH_ARCHIVE '+run);choices=available_frames(w,kind,seen,min(limit,remain));selected=False
        for _,i,a,s,h,n,loss in choices[:4]:
            cid=f'P3-{run}-step{i:05d}-a{a:02d}';binding=A.digest([A.digest(plan),w['binding'],h,a]);path=root/'fresh-cases'/f'{cid}.json';path.parent.mkdir(parents=True,exist_ok=True)
            if path.exists():item=D.M.sealed(path,binding);v=item['view']
            else:
                v=D.rpc(s,a,4,path.parent);D.M.sealed(path,binding,{'stateHash':h,'actor':a,'view':v})
            A.need(len(v['candidates'])==n,'FRESH_LEGAL_COUNT_DRIFT')
            if any(any(f is None for f in c['forecasts'][k]) for c in v['candidates'] for k in ('one','responsive')):continue
            case=dict(id=cid,split=kind,role=D.ROLES[a%6],world=run,stateHash=h,step=i,archivedLossStep=loss,keys=[c['key'] for c in v['candidates']],hash=A.digest(v));rr,sc=fresh_rows(case,v)
            if 2*len({r['prompt'] for r in deck+rr}-cached)>CAP:continue
            deck.extend(rr);schedules['strategic:'+cid]=sc;cases.append(case);fresh.append(case);seen.add(h);selected=True;break
        if not selected:skipped.append({'run':run,'reason':'no complete affordable new position with available projections'})
    new=2*len({r['prompt'] for r in deck}-cached);A.need(new<=CAP,'NEW_CALL_BUDGET_EXCEEDED')
    out={**plan,'schema':SCHEMA,'sources':{**plan['sources'],'GS03P3':A.sha(__file__)},'p2Plan':A.digest(plan),'cases':cases,'schedules':schedules,'deckHash':A.digest(deck),'newCallsUpperBound':new,'freshCases':fresh,'freshSkipped':skipped,'qualification':'SMALL_COMPLEMENTARY_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION'}
    A.seal(root/'plan.json',out);A.seal(root/'deck.json',deck);A.write(root/'prepare-report.json',{'status':'COMPLETE','newCallsUpperBound':new,'freshCases':fresh,'freshSkipped':skipped,'positions':dict(collections.Counter(c['split'] for c in cases))});log('PREPARED','fresh',len(fresh),'new calls <=',new);return out,deck

def grouped(deck,mode):
    return {(s,g):j for s in SPLITS for g,j in P.groups(deck,mode,s).items()}

def pairs(deck,plan,p):
    out=np.zeros(len(deck));forwards=grouped(deck,'pairwise')
    for (s,g),j in grouped(deck,'original').items():
        sc=plan['schedules'][g];lookup={deck[i]['key']:i for i in forwards[s,g]};A.need(set(lookup)==set(sc['keys'])-{sc['anchor']},'PAIR_SET_DRIFT')
        for i in j:out[i]=.5 if deck[i]['key']==sc['anchor'] else p[lookup[deck[i]['key']]]
    return out

def aligned(deck,mode,p):
    out=np.zeros(len(deck));other=grouped(deck,mode)
    for key,j in grouped(deck,'original').items():
        k=other[key];A.need([deck[i]['key'] for i in j]==[deck[i]['key'] for i in k],'ALIGNMENT_DRIFT');out[j]=p[k]
    return out

def blend(deck,*preds):
    out=np.zeros(len(deck))
    for j in grouped(deck,'original').values():
        vs=[]
        for p in preds:
            v=p[j];d=v[:,None]-v[None,:];vs.append(((d>1e-10)+.5*(abs(d)<=1e-10)).mean(1))
        out[j]=np.mean(vs,axis=0)
    return out

def evaluate(plan,deck,features,native,screen,sr,torch):
    y=np.array([r['target'] for r in deck]);modes=[m for m in MODES if any(r['mode']==m for r in deck)];pred={};fit_audit={};heads=Q.frozen_heads(plan,features,native,screen,sr,torch)
    for model,raw in features.items():
        x=A.feature(raw,sr['representations'][model]['selectedByDev'])
        for m in modes:
            fit,removed=Q.fit_groups(deck,m);A.need(len(fit)>=2,'INSUFFICIENT_TRAIN_GROUPS');fit_audit[m]={'groups':len(fit),'rows':sum(map(len,fit)),'heldoutPromptOverlapRemoved':removed}
            if m=='pairwise':
                rv,_=Q.fit_groups(deck,'reverse');by={deck[j[0]]['group']:j for j in rv};fit=[j+by.get(deck[j[0]]['group'],[]) for j in fit]
            pred[model,m]=P.fit_scalar(x,y,fit)
    def get(model,m):return pairs(deck,plan,pred[model,m]) if m=='pairwise' else aligned(deck,m,pred[model,m])
    def comp(model):return blend(deck,*[get(model,m) for m in ('pairwise','component_probability','trajectory')])
    wide=aligned(deck,'matched_scalar',heads['lora-native-wide']);joint=aligned(deck,'original',heads['lora-joint']);tr=get('lora','trajectory');lc=comp('lora');bc=comp('base')
    arms={'A/wide-context':wide,'B/lora-combined':lc,'C/base-combined':bc,'D/lora-trajectory':tr,'E/wide-plus-trajectory':blend(deck,wide,tr),'F/joint-plus-crisis':blend(deck,joint,tr),'F2/wide-plus-lora-combined':blend(deck,wide,lc),'control/exact-scalar':aligned(deck,'original',y),'control/exact-trajectory':aligned(deck,'trajectory',y),'control/exact-combined':blend(deck,pairs(deck,plan,y),aligned(deck,'component_probability',y),aligned(deck,'trajectory',y)),'reference/joint-original':joint}
    if 'worst_case' in modes:
        for model in ('lora','base'):
            w=get(model,'worst_case');arms['G/'+model+'-worst-case']=w;arms['G/'+model+'-wide-plus-worst']=blend(deck,wide,w);arms['G/'+model+'-combined-plus-worst']=blend(deck,lc if model=='lora' else bc,w)
        arms['G/wide-worst-case-frozen']=aligned(deck,'worst_case',heads['lora-native-wide']);arms['control/exact-worst-case']=aligned(deck,'worst_case',y)
    result={}
    for name,p in arms.items():
        rs={}
        for split in SPLITS:
            idx=[i for i,r in enumerate(deck) if r['split']==split and r['mode']=='original']
            if not idx:continue
            subset=[dict(deck[i],split='exam') for i in idx];score=P.score(subset,'original',p[idx])['exam'];score.pop('numericMAE',None);score.pop('formulationRank',None);score.pop('probabilityMSEClipped',None);score.pop('probabilityOutOfRange',None)
            gg=P.groups(subset,'original','exam')
            for label,key in [('capitalLossOpportunities','minCapitals'),('territoryLossOpportunities','minTerritory')]:
                score[label]=sum(len({subset[i][key] for i in j})>1 for j in gg.values())
            rs[split]=score
        result[name]=rs
    diagnostics={}
    if 'worst_case' in modes:
        for split in SPLITS:
            j=[i for i,r in enumerate(deck) if r['split']==split and r['mode']=='worst_case']
            if j:diagnostics[split]={model:float(np.mean(abs(pred[model,'worst_case'][j]-y[j]))) for model in ('base','lora')}
    return {'schema':SCHEMA,'status':'COMPLETE','planHash':A.digest(plan),'qualification':'SMALL_COMPLEMENTARY_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION','arms':result,'fitAudit':fit_audit,'worstCaseMAE':diagnostics,'limitations':['No neural training or affixes; all fits use the original three training positions only.','Fixed equal midrank blends, not adaptive crisis detection. No exam-selected weights.','Previously examined exam/regression positions are diagnostic. Fresh archived states are selected without counterfactual labels, but share topology and game laws; crisis selection is conditioned on a recorded loss, not a population estimate.','Worst case is the minimum utility of two assumed responsive hypotheses, not all possible futures. Truth is a conditional replay, not a guaranteed future.','A fresh crisis position may have no avoidable loss under the declared counterfactual. Missing or unaffordable cases are reported rather than pruned.']}

def save_report(root,report,name,extra):
    report.update(extra);A.write(root/(name+'-report.json'),report);summary={k:v for k,v in report.items() if k!='arms'};summary['results']=[{'arm':n,'splits':{s:{k:v for k,v in z.items() if k!='cases'} for s,z in r.items()}} for n,r in report['arms'].items()];A.write(root/(name+'-summary-report.json' if name=='cached' else 'summary-report.json'),summary)

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ('prior','previous','screen','parent','gs03','campaigns','root'):ap.add_argument('--'+n,type=Path,required=True)
    ap.add_argument('--stage',choices=('cache','prepare','run'),default='run');a=ap.parse_args(argv);prior,previous,screen,parent,gs03,campaigns,root=[getattr(a,k).resolve() for k in ('prior','previous','screen','parent','gs03','campaigns','root')]
    for src in (prior,previous,screen,parent,gs03,campaigns):A.need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for src in (screen,parent,previous,prior,root):st.enter_context(D.H.lock(src))
        try:
            log('VERIFYING_LINEAGE_AND_CACHE');plan,old,sr,gp,cached=validate(prior,previous,screen,parent,gs03);import torch
            if a.stage in ('cache','run'):
                log('CACHE_ONLY_HEAD_COMBINATIONS');features,native=read_cache(prior,plan,old);r=evaluate(plan,old,features,native,screen,sr,torch);save_report(root,r,'cached',{'newBackboneEvaluations':0});del features,native;gc.collect();log('CACHE_COMPLETE',root/'cached-summary-report.json')
                if a.stage=='cache':return 0
            full,deck=make_full(plan,old,root,parent,gs03,gp,cached,campaigns)
            if a.stage=='prepare':return 0
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';log('LOADING_NATIVE_MODEL');ctx,_=D.B.native_head(SimpleNamespace(device=full['device'],threads=full['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                A.need(D.U.configure(head,full['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');features,native=S.cache_capture(head,deck,root,full,prior,old,plan)
            del head,ctx;gc.collect()
            if torch.cuda.is_available():torch.cuda.empty_cache()
            capture=A.read(root/'capture-report.json')['modes'];A.need(sum(v['liveCallsThisInvocation'] for v in capture.values())<=full['newCallsUpperBound'],'LIVE_CALL_BUDGET_DRIFT');log('EVALUATING_HEADS');r=evaluate(full,deck,features,native,screen,sr,torch);save_report(root,r,'full',{'capture':capture,'newCallsUpperBound':full['newCallsUpperBound'],'freshCases':full['freshCases'],'freshSkipped':full['freshSkipped']});log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
