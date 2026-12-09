"""GS03P5: small survival + utility supervised coordination; no backbone training."""
from __future__ import annotations
import argparse, gc, os, traceback
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs03p4 as V
T,Q,P,A,S,D=V.T,V.Q,V.P,V.A,V.S,V.D
SCHEMA='nanojev.gs03p5.survival-coordination.v1'
QUAL='SMALL_SUPERVISED_COORDINATION_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION'
CAP=400
TARGET=240
FIT_SPLITS={'exam','regression','prior_fresh_ordinary','prior_fresh_crisis'}
NEW_SPLITS={'fresh_ordinary','fresh_crisis'}
EPS=1e-10
# Prioritize different losing rotation, allowing its entire (larger) legal set.
REQUESTS=(('heldout-F-mobilization-rotation-2','fresh_crisis',30,2),('industry-mobilization','fresh_ordinary',8,1),('heldout-F-mobilization-rotation-1','fresh_crisis',10,2),('coordination-mobilization','fresh_ordinary',8,0),('supply-mobilization','fresh_ordinary',8,5),('threat-institutional','fresh_ordinary',8,3))

def log(*args):print('GS03P5',*args,flush=True)

def validate(p4,p3,p2,p1,screen,parent,gs03):
    old,_,sr,gp,_=V.validate(p3,p2,p1,screen,parent,gs03)
    plan=A.read(p4/'plan.json');deck=A.read(p4/'deck.json');r=A.read(p4/'full-report.json')
    A.need(plan['schema']==V.SCHEMA and plan['sources']=={**old['sources'],'GS03P4':A.sha(V.__file__)} and plan['p3Plan']==A.digest(old) and plan['deckHash']==A.digest(deck) and r['planHash']==A.digest(plan) and r['status']=='COMPLETE','P4_LINEAGE_DRIFT')
    A.need(all(plan[k]==old[k] for k in ('headIdentity','context','device','threads','readoutHashes','conditioning')),'P4_PARENT_DRIFT')
    A.need(plan['cases'][:len(old['cases'])]==[dict(c,split='prior_'+c['split'] if c['split'] in NEW_SPLITS else c['split']) for c in old['cases']],'P4_CASE_LINEAGE_DRIFT')
    return plan,deck,sr,gp,Q.verify_cache(p4,plan,deck)

def stable_top(v):
    v=np.asarray(v,float);A.need(v.ndim==1 and len(v)>0 and np.isfinite(v).all(),'INVALID_SCORE')
    return int(np.flatnonzero(v>=v.max()-EPS)[0])

def stable_scores(v):
    # Make the chosen top tie exactly maximal so P.score's regret and loss agree.
    v=np.asarray(v,float).copy();v[v>=v.max()-EPS]=v.max();return v

def component_scores(plan,deck,features,sr):
    # Reproduce P3 first-level blends, as well as P4's second-level ranks.
    y=np.array([r['target'] for r in deck]);pred={};audit={}
    for m,raw in features.items():
        x=A.feature(raw,sr['representations'][m]['selectedByDev'])
        for mode in V.MODES:
            fit,removed=Q.fit_groups(deck,mode)
            if mode=='pairwise':
                rv,_=Q.fit_groups(deck,'reverse');by={deck[j[0]]['group']:j for j in rv};fit=[j+by.get(deck[j[0]]['group'],[]) for j in fit]
            A.need(len(fit)==3,'EXPECTED_ORIGINAL_THREE_COMPONENT_GROUPS')
            pred[m,mode]=V.align(deck,plan,mode,P.fit_scalar(x,y,fit));audit[m+'/'+mode]={'groups':[deck[j[0]]['group'] for j in fit],'rows':sum(map(len,fit)),'overlapRemoved':removed}
    b=V.rank_matrix(deck,*[pred['lora',m] for m in V.MODES]).mean(1)
    c=V.rank_matrix(deck,*[pred['base',m] for m in V.MODES]).mean(1)
    d=pred['lora','trajectory']
    return V.rank_matrix(deck,b,c,d),{'B':b,'C':c,'D':d},audit

def design(v):
    # Four head ranks, consensus and disagreement. No state metadata or true labels.
    v=np.asarray(v,float);A.need(v.ndim==2 and v.shape[1]==4 and np.isfinite(v).all(),'BAD_HEAD_MATRIX')
    return np.column_stack((np.ones(len(v)),v-.5,v.mean(1)-.5,np.ptp(v,axis=1)))

def input_signature(rows):
    return A.digest(sorted((r['mode'],r['key'],r['prompt']) for r in rows))

def risk_label(rows):
    maximum=max(r['minCapitals'] for r in rows)
    return np.array([float(r['minCapitals']<maximum) for r in rows])

def sigmoid(z):return 1/(1+np.exp(-np.clip(z,-40,40)))

def fit_supervised(data):
    # Equal total weight per position. Fixed regularization and fixed risk penalty.
    A.need(len(data)>=2,'INSUFFICIENT_COORDINATOR_FIT_GROUPS')
    x=np.concatenate([design(v) for v,t,r in data]);y=np.concatenate([V.ranks(t) for v,t,r in data]);risk=np.concatenate([r for v,t,r in data]);w=np.concatenate([np.full(len(v),1/len(v)) for v,t,r in data]);w/=w.sum()
    A.need(risk.min()==0 and risk.max()==1,'NO_INFORMATIVE_SURVIVAL_SUPERVISION')
    pen=np.eye(x.shape[1])*.1;pen[0,0]=1e-6
    prior=x[:,0]*.5+np.mean(x[:,1:5],axis=1)
    u=np.linalg.solve(x.T@(w[:,None]*x)+pen,x.T@(w*(y-prior)))
    coef=np.zeros(x.shape[1]);coef[0]=np.log(np.clip(w@risk,1e-5,1-1e-5)/(1-np.clip(w@risk,1e-5,1-1e-5)))
    for _ in range(30):
        p=sigmoid(x@coef);grad=x.T@(w*(p-risk))+pen@coef;h=x.T@((w*p*(1-p))[:,None]*x)+pen;delta=np.linalg.solve(h,grad);coef-=delta
        if np.max(abs(delta))<1e-10:break
    A.need(np.isfinite(coef).all() and np.isfinite(u).all(),'COORDINATOR_NONFINITE')
    return u,coef,float(w@risk)

def predict(v,u,r):
    x=design(v);utility=v.mean(1)+x@u;loss=sigmoid(x@r)
    return utility,loss,utility-loss

def summarize(deck,arms):
    result={};gg=V.groups(deck,'original')
    for name,p in arms.items():
        rs={}
        for split in dict.fromkeys(s for s,g in gg):
            idx=[i for (s,g),j in gg.items() if s==split for i in j];sub=[dict(deck[i],split='exam') for i in idx];sc=P.score(sub,'original',p[idx])['exam'];gg2=P.groups(sub,'original','exam')
            for label,key in [('capitalLossOpportunities','minCapitals'),('territoryLossOpportunities','minTerritory')]:sc[label]=sum(len({sub[i][key] for i in j})>1 for j in gg2.values())
            for k in ('numericMAE','formulationRank','probabilityMSEClipped','probabilityOutOfRange'):sc.pop(k,None)
            rs[split]=sc
        result[name]=rs
    return result

def audit_ties(deck,raw,matrix,p3_report=None,p4_report=None):
    out=[]
    for (s,g),j in V.groups(deck,'original').items():
        if s not in FIT_SPLITS|{'train'}:continue
        for k,name in enumerate(('B','C','D')):
            a=raw[name][j];b=matrix[j,k];i=int(np.argmax(a));h=int(np.argmax(b));q=stable_top(a)
            if i!=h or i!=q:out.append({'group':g,'split':s,'head':name,'rawSelected':deck[j[i]]['key'],'rerankedSelected':deck[j[h]]['key'],'stableSelected':deck[j[q]]['key'],'rawGap':float(a[i]-a[h]),'withinTolerance':bool(abs(a[i]-a[h])<=EPS)})
    # On the historical four exam positions, compare reconstructed scores with both saved reports.
    j=[i for (s,g),ids in V.groups(deck,'original').items() if s=='exam' for i in ids];sub=[deck[i] for i in j]
    v3=P.score(sub,'original',raw['C'][j])['exam']['meanRegret'];v4=P.score(sub,'original',matrix[j,1])['exam']['meanRegret']
    def saved(r):return r['arms']['C/base-combined']['exam']['meanRegret'] if r else None
    return {'rawExamRegret':v3,'rerankedExamRegret':v4,'savedP3':saved(p3_report),'savedP4':saved(p4_report),'reproduced':bool(p3_report and p4_report and abs(v3-saved(p3_report))<=1e-8 and abs(v4-saved(p4_report))<=1e-8),'selectionDifferences':out}

def evaluate(plan,deck,features,native,sr,p3_report=None,p4_report=None):
    matrix,raw,audit=component_scores(plan,deck,features,sr);gg=V.groups(deck,'original');wide=V.align(deck,plan,'matched_scalar',native);v=V.rank_matrix(deck,wide,matrix[:,0],matrix[:,1],matrix[:,2]);
    # Component readouts see original train only. Coordinator sees previous evaluation groups only.
    # A coordinator input is a complete legal-set ranking, not a constituent prompt.
    # Block duplicate complete input decks; count shared individual prompts separately.
    # Identical constituent prompts are allowed across different complete contexts.
    inputs={}
    for row in deck:
        inputs.setdefault(row['group'],[]).append(row)
    sig={g:input_signature(z) for g,z in inputs.items()}
    held_groups={g for s,g in gg if s not in FIT_SPLITS and s!='train'}
    held_sig={sig[g] for g in held_groups};held={r['prompt'] for r in deck if r['group'] in held_groups}
    blocked={g for s,g in gg if s in FIT_SPLITS and sig[g] in held_sig};fit=[];fit_groups=[]
    overlap_count=len({r['prompt'] for r in deck if r['split'] in FIT_SPLITS}&held)
    for (s,g),j in gg.items():
        if s in FIT_SPLITS and g not in blocked:
            rows=[deck[i] for i in j];fit.append((v[j],np.array([r['truth'] for r in rows]),risk_label(rows)));fit_groups.append(g)
    u,r,rate=fit_supervised(fit)
    arms={'A/wide-context':wide.copy(),'B/lora-combined':matrix[:,0].copy(),'CD/equal':matrix[:,1:].mean(1),'ACD/equal':v[:,[0,2,3]].mean(1),'AD/equal':v[:,[0,3]].mean(1),'AB/equal':v[:,:2].mean(1),'control/exact-scalar':np.array([row['target'] for row in deck]),'J/utility-only':np.zeros(len(deck)),'J/survival-utility':np.zeros(len(deck))}
    risk={};details=[]
    for (s,g),j in gg.items():
        a,l,b=predict(v[j],u,r);arms['J/utility-only'][j]=a;arms['J/survival-utility'][j]=b;labels=risk_label([deck[i] for i in j]);risk.setdefault(s,[]).append({'group':g,'informative':bool(labels.max()),'brier':float(np.mean((l-labels)**2)),'constantBrier':float(np.mean((rate-labels)**2)),'labelRate':float(labels.mean()),'selectedRisk':float(l[stable_top(b)])})
        for p in arms.values():p[j]=stable_scores(p[j])
        details.append({'group':g,'split':s,'selected':{k:deck[j[stable_top(p[j])]]['key'] for k,p in arms.items()},'predictedLossRisk':{deck[i]['key']:float(z) for i,z in zip(j,l)}})
    return {'schema':SCHEMA,'status':'COMPLETE','qualification':QUAL,'planHash':A.digest(plan),'arms':summarize(deck,arms),'fitAudit':audit,'coordinator':{'fitGroups':fit_groups,'excludedDuplicateDecisionInputGroups':sorted(blocked),'sharedConstituentPrompts':overlap_count,'fitCapitalLossOpportunities':sum(bool(z.max()) for _,_,z in fit),'utilityCoefficients':u.tolist(),'riskCoefficients':r.tolist(),'fitRiskRate':rate,'riskPenalty':1.,'regularization':.1,'trainingOnly':True},'tieAudit':audit_ties(deck,raw,matrix,p3_report,p4_report),'riskDiagnostics':risk,'decisions':details,'limitations':['Coordinator fits previously examined groups, not original component-fit groups. P4 fresh states are retrospective checks; P5 new states are excluded from all fitting.','Survival labels describe avoidable minimum-capital loss under conditional replay; learned scores are not calibrated real-world probabilities. Fixed unit penalty in rank space, not a hard survival veto.','Crisis examples in prior fit share one campaign. New archive states may share topology or conflict; no independent-universe admission.','No model gradient training, affixes, game-law modifications, or production policy changes.']}

def make_full(plan,old,root,parent,gp,cached,campaigns):
    deck=[dict(r,split='retrospective_'+r['split'] if r['split'] in NEW_SPLITS else r['split']) for r in old];cases=[dict(c,split='retrospective_'+c['split'] if c['split'] in NEW_SPLITS else c['split']) for c in plan['cases']];sc=dict(plan['schedules']);fresh=[];skips=[];store=D.R.ReplayStore(campaigns)
    A.need(D.H.digest(store.plan)==gp['payload']['sourcePlanHash'] and store.plan['sources']==D.G.sources(),'CAMPAIGN_SOURCE_DRIFT')
    seen={p['stateHash'] for p in gp['payload']['positions']};seen.update(c['stateHash'] for c in cases if 'stateHash' in c);pp=A.read(parent/'plan.json')
    for path in sorted((parent/'strategic').glob('*.json')):seen.add(D.M.sealed(path,A.digest(pp))['position']['stateHash'])
    train_prompts={r['prompt'] for r in deck if r['split']=='train'};by_group={}
    for r in deck:by_group.setdefault(r['group'],[]).append(r)
    signatures={input_signature(z) for z in by_group.values()};available={r['run'] for r in store.list() if r['status']=='COMPLETE'}
    for run,kind,limit,role in REQUESTS:
        if len(fresh)>=4 or (V.budget(deck,cached)>=TARGET and all(any(c['split']==k for c in fresh) for k in NEW_SPLITS)):break
        if run not in available:skips.append({'run':run,'reason':'archive missing or incomplete'});continue
        w=store.load(run);A.need(w['complete'],'INCOMPLETE_FRESH_ARCHIVE '+run)
        choices=T.available_frames(w,kind,seen,limit) if kind=='fresh_crisis' else V.ordinary_frames(w,seen,limit,role);selected=False
        log('FRESH_ARCHIVE',run,'eligible',len(choices))
        for _,i,a,state,h,n,loss in choices[:10]:
            # Upper bound: five prompt rows per action, each on two backbones.
            if V.budget(deck,cached)+10*n>CAP:continue
            cid=f'P5-{run}-step{i:05d}-a{a:02d}';path=root/'fresh-cases'/f'{cid}.json';path.parent.mkdir(parents=True,exist_ok=True);binding=A.digest([A.digest(plan),w['binding'],h,a])
            if path.exists():view=D.M.sealed(path,binding)['view']
            else:view=D.rpc(state,a,4,path.parent);D.M.sealed(path,binding,{'stateHash':h,'actor':a,'view':view})
            A.need(len(view['candidates'])==n,'FRESH_LEGAL_COUNT_DRIFT')
            if any(any(f is None for f in c['forecasts'][k]) for c in view['candidates'] for k in ('one','responsive')):continue
            case=dict(id=cid,split=kind,role=D.ROLES[a%6],world=run,stateHash=h,step=i,archivedLossStep=loss,keys=[c['key'] for c in view['candidates']],hash=A.digest(view));rr,schedule=T.fresh_rows(case,view);rr=[r for r in rr if r['mode'] in V.KEEP]
            sig=input_signature(rr)
            if sig in signatures or {r['prompt'] for r in rr}&train_prompts or V.budget(deck+rr,cached)>CAP:continue
            signatures.add(sig);deck.extend(rr);sc['strategic:'+cid]=schedule;cases.append(case);fresh.append(case);seen.add(h);selected=True;break
        if not selected:skips.append({'run':run,'reason':'no complete affordable disjoint position with projections'})
    A.need(V.budget(deck,cached)<=CAP,'CAP_EXCEEDED');out={**plan,'schema':SCHEMA,'qualification':QUAL,'sources':{**plan['sources'],'GS03P5':A.sha(__file__)},'p4Plan':A.digest(plan),'cases':cases,'schedules':sc,'deckHash':A.digest(deck),'freshCases':fresh,'freshSkipped':skips,'newCallsUpperBound':V.budget(deck,cached),'targetNewCalls':TARGET}
    A.seal(root/'plan.json',out);A.seal(root/'deck.json',deck);A.write(root/'prepare-report.json',{'status':'COMPLETE','planHash':A.digest(out),'newCallsUpperBound':out['newCallsUpperBound'],'freshCases':fresh,'freshSkipped':skips});log('PREPARED',len(fresh),'fresh positions',out['newCallsUpperBound'],'new call ceiling');return out,deck

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ('prior','p3','p2','p1','screen','parent','gs03','campaigns','root'):ap.add_argument('--'+n,type=Path,required=True)
    ap.add_argument('--stage',choices=('cache','prepare','run'),default='run');a=ap.parse_args(argv);p4,p3,p2,p1,screen,parent,gs03,campaigns,root=[getattr(a,k).resolve() for k in ('prior','p3','p2','p1','screen','parent','gs03','campaigns','root')]
    for src in (p4,p3,p2,p1,screen,parent,gs03,campaigns):A.need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    with ExitStack() as st:
        for src in (screen,parent,p1,p2,p3,p4,root):st.enter_context(D.H.lock(src))
        try:
            log('VERIFY_LINEAGE');plan,old,sr,gp,cached=validate(p4,p3,p2,p1,screen,parent,gs03);r3=A.read(p3/'full-report.json');r4=A.read(p4/'full-report.json')
            if a.stage in ('cache','run'):
                log('CACHE_ONLY_SUPERVISION');features,native=T.read_cache(p4,plan,old);rows=[dict(r,split='retrospective_'+r['split'] if r['split'] in NEW_SPLITS else r['split']) for r in old];r=evaluate(plan,rows,features,native,sr,r3,r4);T.save_report(root,r,'cached',{'newBackboneEvaluations':0});del features,native;gc.collect();log('CACHE_COMPLETE',root/'cached-summary-report.json')
                if a.stage=='cache':return 0
            full,deck=make_full(plan,old,root,parent,gp,cached,campaigns)
            if a.stage=='prepare':return 0
            if not full['freshCases']:
                log('INCOMPLETE_NO_FRESH_CASES');return 2
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';log('LOAD_MODEL');ctx,_=D.B.native_head(SimpleNamespace(device=full['device'],threads=full['threads'],ai16_plan=Path(gp['payload']['ai16Plan'])))
            with ctx as head:
                A.need(D.U.configure(head,full['context'],1)==gp['payload']['execution'],'EXECUTION_DRIFT');features,native=S.cache_capture(head,deck,root,full,p4,old,plan)
            del head,ctx;gc.collect();import torch
            if torch.cuda.is_available():torch.cuda.empty_cache()
            capture=A.read(root/'capture-report.json')['modes'];A.need(sum(v['liveCallsThisInvocation'] for v in capture.values())<=full['newCallsUpperBound'],'LIVE_CALL_BUDGET_DRIFT');log('EVALUATE_SURVIVAL_COORDINATION');r=evaluate(full,deck,features,native,sr,r3,r4);opportunities=r['arms']['A/wide-context'].get('fresh_crisis',{}).get('capitalLossOpportunities',0);r['freshCrisisCoverage']={'avoidableOpportunities':opportunities,'differentRotationInformative':any(c['world']=='heldout-F-mobilization-rotation-2' and any(d['group']=='strategic:'+c['id'] and d['informative'] for d in r['riskDiagnostics'].get('fresh_crisis',[])) for c in full['freshCases']),'qualification':'INFORMATIVE' if opportunities else 'INCOMPLETE_NO_AVOIDABLE_FRESH_CRISIS'};T.save_report(root,r,'full',{'capture':capture,'newCallsUpperBound':full['newCallsUpperBound'],'freshCases':full['freshCases'],'freshSkipped':full['freshSkipped']});log('COMPLETE',root/'summary-report.json');return 0
        except KeyboardInterrupt:log('INTERRUPTED',root);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
