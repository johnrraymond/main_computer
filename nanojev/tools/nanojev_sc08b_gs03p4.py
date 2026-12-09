"""GS03P4: bounded fresh-position evaluation of cross-fitted head coordination."""
from __future__ import annotations
import argparse, collections, gc, os, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs03p3 as T
Q,P,A,S,D=T.Q,T.P,T.A,T.S,T.D
SCHEMA='nanojev.gs03p4.coordination.v1'
CAP=400
TARGET=240
MODES=('pairwise','component_probability','trajectory')
KEEP={'original','matched_scalar','pairwise','reverse','component_probability','trajectory'}
FRESH=('fresh_ordinary','fresh_crisis')
# Distinct ordinary archive policies/roles; both recorded losing rotations.
# Alternate crisis and ordinary so the soft budget cannot consume only one kind.
REQUESTS=(('heldout-F-mobilization-rotation-2','fresh_crisis'),('industry-passive','fresh_ordinary'),('heldout-F-mobilization-rotation-1','fresh_crisis'),('supply-passive','fresh_ordinary'),('coordination-passive','fresh_ordinary'),('threat-passive','fresh_ordinary'))

def log(*x):print('GS03P4',*x,flush=True)

def validate(p3,p2,p1,screen,parent,gs03):
    p,old,sr,gp,_=T.validate(p2,p1,screen,parent,gs03)
    plan=A.read(p3/'plan.json');deck=A.read(p3/'deck.json');report=A.read(p3/'full-report.json')
    A.need(plan['schema']==T.SCHEMA and plan['sources']=={**p['sources'],'GS03P3':A.sha(T.__file__)} and plan['p2Plan']==A.digest(p) and plan['deckHash']==A.digest(deck) and report['planHash']==A.digest(plan) and report['status']=='COMPLETE','P3_LINEAGE_DRIFT')
    A.need(plan['cases'][:len(p['cases'])]==p['cases'] and all(plan[k]==p[k] for k in ('headIdentity','context','device','threads','readoutHashes','conditioning')),'P3_PARENT_DRIFT')
    cached=Q.verify_cache(p3,plan,deck)
    return plan,deck,sr,gp,cached

def groups(deck,mode):
    out={}
    for i,r in enumerate(deck):
        if r['mode']==mode:out.setdefault((r['split'],r['group']),[]).append(i)
    return out

def ranks(v):
    v=np.asarray(v,float);d=v[:,None]-v[None,:]
    return ((d>1e-10)+.5*(abs(d)<=1e-10)).mean(axis=1)

def align(deck,plan,mode,p):
    out=np.zeros(len(deck));g=groups(deck,mode)
    for key,j in groups(deck,'original').items():
        k=g[key];lookup={deck[i]['key']:i for i in k};keys=[deck[i]['key'] for i in j]
        if mode=='pairwise':
            anchor=plan['schedules'][key[1]]['anchor'];A.need(set(lookup)==set(keys)-{anchor},'PAIR_COVERAGE_DRIFT');out[j]=[.5 if name==anchor else p[lookup[name]] for name in keys]
        else:
            A.need(set(lookup)==set(keys) and len(k)==len(j),'ACTION_ALIGNMENT_DRIFT');out[j]=[p[lookup[name]] for name in keys]
    return out

def rank_matrix(deck,*p):
    out=np.zeros((len(deck),len(p)))
    for j in groups(deck,'original').values():out[j]=np.column_stack([ranks(v[j]) for v in p])
    return out

def fit_components(plan,deck,features,sr,exclude=None):
    y=np.array([r['target'] for r in deck]);out={};audit={}
    excluded_prompts={r['prompt'] for r in deck if r['group']==exclude} if exclude is not None else set()
    for model,raw in features.items():
        x=A.feature(raw,sr['representations'][model]['selectedByDev'])
        for m in MODES:
            fit,removed=Q.fit_groups(deck,m);fit=[j for j in fit if deck[j[0]]['group']!=exclude]
            if m=='pairwise':
                rv,_=Q.fit_groups(deck,'reverse');by={deck[j[0]]['group']:j for j in rv};fit=[j+by.get(deck[j[0]]['group'],[]) for j in fit]
            fit=[[i for i in j if deck[i]['prompt'] not in excluded_prompts] for j in fit];fit=[j for j in fit if j]
            A.need(len(fit)>=2,'INSUFFICIENT_CROSSFIT_GROUPS')
            audit[model+'/'+m]={'groups':[deck[j[0]]['group'] for j in fit],'rows':sum(map(len,fit)),'overlapRemoved':removed}
            out[model,m]=align(deck,plan,m,P.fit_scalar(x,y,fit))
    lc=rank_matrix(deck,*[out['lora',m] for m in MODES]).mean(1)
    bc=rank_matrix(deck,*[out['base',m] for m in MODES]).mean(1)
    return rank_matrix(deck,lc,bc,out['lora','trajectory']),audit

def coord_features(v,adaptive):
    # Only predicted action ranks enter. No role, split, future truth, loss flag or labels.
    c=v-.5
    if not adaptive:return c
    disagreement=np.mean(np.abs(v[:,:,None]-v[:,None,:]),axis=0)
    per_head=disagreement.sum(1)/2
    # Per-position disagreement modifies each head's influence; per-action
    # disagreement is a separate centered term. Fixed feature definitions.
    d=np.mean(np.abs(v-v.mean(1,keepdims=True)),axis=1);d=d-d.mean()
    return np.column_stack((c,c*per_head,d))

def fit_coordinator(data,adaptive,lam=1.):
    xx=[];yy=[]
    for v,truth in data:
        x=coord_features(v,adaptive);base=v.mean(1)-.5
        xx.append(x/np.sqrt(len(v)));yy.append((ranks(truth)-.5-base)/np.sqrt(len(v)))
    x=np.concatenate(xx);y=np.concatenate(yy)
    return np.linalg.solve(x.T@x+lam*np.eye(x.shape[1]),x.T@y)

def coordinate(v,coef,adaptive):return v.mean(1)+coord_features(v,adaptive)@coef

def evaluate(plan,deck,features,native,sr):
    matrix,audit=fit_components(plan,deck,features,sr);gg=groups(deck,'original');fit=[(g,j) for (s,g),j in gg.items() if s=='train'];A.need(len(fit)==3,'EXPECTED_THREE_FIT_GROUPS')
    # Stack on out-of-group predictions; the coordinator never fits on in-sample
    # predictions of component readouts. Only train truth is used in fitting.
    oof=[];folds=[]
    for g,j in fit:
        x,au=fit_components(plan,deck,features,sr,exclude=g);oof.append((x[j],np.array([deck[i]['truth'] for i in j])));folds.append({'heldOutGroup':g,'componentFit':au})
    coefs={str(ad):fit_coordinator(oof,ad) for ad in (False,True)}
    arms={'A/wide-context':align(deck,plan,'matched_scalar',native),'B/lora-combined':matrix[:,0],'C/base-combined':matrix[:,1],'D/lora-trajectory':matrix[:,2],'BC/equal':matrix[:,:2].mean(1),'CD/equal':matrix[:,1:].mean(1),'BD/equal':matrix[:,[0,2]].mean(1),'BCD/equal':matrix.mean(1),'control/exact-scalar':np.array([r['target'] for r in deck])}
    for ad in (False,True):
        name='H/adaptive-disagreement' if ad else 'H/learned-fixed';p=np.zeros(len(deck))
        for j in gg.values():p[j]=coordinate(matrix[j],coefs[str(ad)],ad)
        arms[name]=p
    result={};details=[]
    for name,p in arms.items():
        rs={}
        for split in dict.fromkeys(s for s,g in gg):
            idx=[i for (s,g),j in gg.items() if s==split for i in j];sub=[dict(deck[i],split='exam') for i in idx];sc=P.score(sub,'original',p[idx])['exam'];gg2=P.groups(sub,'original','exam')
            for label,key in [('capitalLossOpportunities','minCapitals'),('territoryLossOpportunities','minTerritory')]:sc[label]=sum(len({sub[i][key] for i in j})>1 for j in gg2.values())
            for k in ('numericMAE','formulationRank','probabilityMSEClipped','probabilityOutOfRange'):sc.pop(k,None)
            rs[split]=sc
        result[name]=rs
    for (s,g),j in gg.items():
        v=matrix[j];details.append({'split':s,'group':g,'candidates':len(j),'headSelections':{name:deck[j[int(np.argmax(v[:,k]))]]['key'] for k,name in enumerate(('B','C','D'))},'meanRankDisagreement':float(np.mean(np.abs(v[:,:,None]-v[:,None,:]))),'selected':{name:deck[j[int(np.argmax(p[j]))]]['key'] for name,p in arms.items()}})
    return {'schema':SCHEMA,'status':'COMPLETE','qualification':'SMALL_COORDINATION_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION','planHash':A.digest(plan),'arms':result,'fitAudit':audit,'crossfit':folds,'coordinator':{'regularization':1.,'fixedCoefficients':coefs['False'].tolist(),'adaptiveCoefficients':coefs['True'].tolist(),'trainingGroups':len(fit),'fitCapitalLossOpportunities':sum(len({deck[i]['minCapitals'] for i in j})>1 for _,j in fit)},'disagreement':details,'limitations':['Three original fit groups; cross-fit protects against in-sample component predictions, but does not establish generalization. No survival-specific supervision.','Fresh archive positions are state-disjoint, not necessarily world/topology-disjoint. Crisis selection conditions on recorded loss; no population estimate.','Frozen numerical heads and ridge readouts only. Adaptive features depend solely on predicted rank disagreement; no scripted emergency switch.','Forecasts and replay truth are conditional on the existing hypotheses and response policy. No live campaign admission.']}

def budget(deck,cached):return 2*len({r['prompt'] for r in deck}-cached)

def ordinary_frames(w,seen,limit,preferred):
    choices=[]
    for i,f in enumerate(w['frames'][1:],1):
        d=f.get('decision');state=w['frames'][i-1]['state']
        if not d or state['t']<1:continue
        a=d['actor'];n=d['legalCount'];h=D.H.digest(state)
        if a//6!=0 or h in seen or not 2<=n<=limit:continue
        key=(a%6!=preferred,state['t'],n,i)
        choices.append((key,i,a,state,h,n,None))
    return sorted(choices,key=lambda x:x[0])

def make_full(plan,old,root,parent,gs03,gp,cached,campaigns):
    deck=[dict(r,split='prior_'+r['split'] if r['split'] in FRESH else r['split']) for r in old if r['mode'] in KEEP]
    cases=[dict(c,split='prior_'+c['split'] if c['split'] in FRESH else c['split']) for c in plan['cases']];sc=dict(plan['schedules']);fresh=[];skips=[];store=D.R.ReplayStore(campaigns)
    A.need(D.H.digest(store.plan)==gp['payload']['sourcePlanHash'] and store.plan['sources']==D.G.sources(),'CAMPAIGN_SOURCE_DRIFT')
    seen={p['stateHash'] for p in gp['payload']['positions']};seen.update(c['stateHash'] for c in cases if 'stateHash' in c);pp=A.read(parent/'plan.json')
    for path in sorted((parent/'strategic').glob('*.json')):seen.add(D.M.sealed(path,A.digest(pp))['position']['stateHash'])
    train_prompts={r['prompt'] for r in deck if r['split']=='train'};available={r['run'] for r in store.list() if r['status']=='COMPLETE'}
    for run,kind in REQUESTS:
        # Reserve the hard ceiling for completing a whole position; target is soft.
        if len(fresh)>=5 or (budget(deck,cached)>=TARGET and all(any(c['split']==k for c in fresh) for k in FRESH)):break
        if run not in available:skips.append({'run':run,'reason':'archive missing or incomplete'});continue
        w=store.load(run);A.need(w['complete'],'INCOMPLETE_FRESH_ARCHIVE '+run)
        choices=T.available_frames(w,kind,seen,8) if kind=='fresh_crisis' else ordinary_frames(w,seen,6,{'industry-passive':1,'supply-passive':5,'coordination-passive':0,'threat-passive':3}[run]);selected=False
        log('FRESH_ARCHIVE',run,'eligible',len(choices))
        for _,i,a,state,h,n,loss in choices[:6]:
            cid=f'P4-{run}-step{i:05d}-a{a:02d}';path=root/'fresh-cases'/f'{cid}.json';path.parent.mkdir(parents=True,exist_ok=True);binding=A.digest([A.digest(plan),w['binding'],h,a])
            if path.exists():v=D.M.sealed(path,binding)['view']
            else:v=D.rpc(state,a,4,path.parent);D.M.sealed(path,binding,{'stateHash':h,'actor':a,'view':v})
            A.need(len(v['candidates'])==n,'FRESH_LEGAL_COUNT_DRIFT')
            if any(any(f is None for f in c['forecasts'][k]) for c in v['candidates'] for k in ('one','responsive')):continue
            case=dict(id=cid,split=kind,role=D.ROLES[a%6],world=run,stateHash=h,step=i,archivedLossStep=loss,keys=[c['key'] for c in v['candidates']],hash=A.digest(v));rr,schedule=T.fresh_rows(case,v);rr=[r for r in rr if r['mode'] in KEEP]
            if {r['prompt'] for r in rr}&train_prompts:continue
            if budget(deck+rr,cached)>CAP:continue
            deck.extend(rr);sc['strategic:'+cid]=schedule;cases.append(case);fresh.append(case);seen.add(h);selected=True;break
        if not selected:skips.append({'run':run,'reason':'no complete affordable disjoint position with projections'})
    A.need(budget(deck,cached)<=CAP,'CAP_EXCEEDED');out={**plan,'schema':SCHEMA,'qualification':'SMALL_COORDINATION_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION','sources':{**plan['sources'],'GS03P4':A.sha(__file__)},'p3Plan':A.digest(plan),'cases':cases,'schedules':sc,'deckHash':A.digest(deck),'freshCases':fresh,'freshSkipped':skips,'newCallsUpperBound':budget(deck,cached),'targetNewCalls':TARGET}
    A.seal(root/'plan.json',out);A.seal(root/'deck.json',deck);A.write(root/'prepare-report.json',{'status':'COMPLETE','planHash':A.digest(out),'newCallsUpperBound':out['newCallsUpperBound'],'freshCases':fresh,'freshSkipped':skips});log('PREPARED',len(fresh),'fresh positions',out['newCallsUpperBound'],'new call ceiling');return out,deck

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ('prior','p2','p1','screen','parent','gs03','campaigns','root'):ap.add_argument('--'+n,type=Path,required=True)
    ap.add_argument('--stage',choices=('cache','prepare','run'),default='run');a=ap.parse_args(argv);p3,p2,p1,screen,parent,gs03,campaigns,root=[getattr(a,k).resolve() for k in ('prior','p2','p1','screen','parent','gs03','campaigns','root')]
    for src in (p3,p2,p1,screen,parent,gs03,campaigns):A.need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for src in (screen,parent,p1,p2,p3,root):st.enter_context(D.H.lock(src))
        try:
            log('VERIFY_LINEAGE');plan,old,sr,gp,cached=validate(p3,p2,p1,screen,parent,gs03)
            if a.stage=='cache':
                features,native=T.read_cache(p3,plan,old);r=evaluate(plan,[dict(row,split='prior_'+row['split'] if row['split'] in FRESH else row['split']) for row in old],features,native,sr);T.save_report(root,r,'cached',{'newBackboneEvaluations':0});log('CACHE_COMPLETE',root/'cached-summary-report.json');return 0
            full,deck=make_full(plan,old,root,parent,gs03,gp,cached,campaigns)
            if a.stage=='prepare':return 0
            if not full['freshCases']:
                log('NO_FRESH_CASES_CACHE_ONLY');features,native=T.read_cache(p3,plan,old);r=evaluate(plan,old,features,native,sr);r['status']='INCOMPLETE_NO_FRESH_CASES';T.save_report(root,r,'full',{'freshCases':[],'freshSkipped':full['freshSkipped'],'newBackboneEvaluations':0});return 2
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';log('LOAD_MODEL');ctx,_=D.B.native_head(SimpleNamespace(device=full['device'],threads=full['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                A.need(D.U.configure(head,full['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');features,native=S.cache_capture(head,deck,root,full,p3,old,plan)
            del head,ctx;gc.collect();import torch
            if torch.cuda.is_available():torch.cuda.empty_cache()
            capture=A.read(root/'capture-report.json')['modes'];A.need(sum(v['liveCallsThisInvocation'] for v in capture.values())<=full['newCallsUpperBound'],'LIVE_CALL_BUDGET_DRIFT');log('EVALUATE_COORDINATION');r=evaluate(full,deck,features,native,sr);T.save_report(root,r,'full',{'capture':capture,'newCallsUpperBound':full['newCallsUpperBound'],'freshCases':full['freshCases'],'freshSkipped':full['freshSkipped']});log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
