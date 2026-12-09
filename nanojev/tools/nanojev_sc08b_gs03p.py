"""GS03P: bounded probability/relational prompt experiment; no production authority."""
from __future__ import annotations
import argparse, collections, os, traceback, gc
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from tools import nanojev_sc08b_gs03a as A
from tools import nanojev_sc08b_gs03a_screen as S
from tools import nanojev_sc08b_gs03 as D

SCHEMA='nanojev.gs03p.prompt-modes.v1'
MODES=('original','matched_scalar','relative','win_probability','component_probability','survival_probability')
CAP=100 # whole legal sets; 2 backbones x 5 new modes x 100 maximum
ROLES=('military','ruler','industry','intelligence','civic','commerce')
REG=('heldout-F-mobilization-rotation-1-t12-a00','heldout-F-mobilization-rotation-1-t12-a02')
PROB=set(MODES[3:])
W=np.array([.65,.35])

def select(rows):
    # Label blind, complete groups; only previously captured screen positions.
    pool={s:{g:j for g,j in A.groups(rows,s).items() if rows[j[0]]['source']=='authoritative_counterfactual'} for s in ('train','dev','exam','regression')}
    chosen=[];used=0
    for cid in REG:
        g='strategic:'+cid;A.need(g in pool['regression'],'MISSING_CRITICAL_REGRESSION '+g);j=pool['regression'][g];chosen.append(('regression',g,j));used+=len(j)
    # Reserve 40% of remaining budget for training and 60% for exam, no hyperparameter selection.
    rem=CAP-used;A.need(rem>0,'REGRESSION_BUDGET')
    for split,budget in [('train',rem*2//5),('exam',rem-rem*2//5)]:
        n=0;worlds=set();local=[]
        for role in ROLES:
            cand=[(g,j) for g,j in pool[split].items() if rows[j[0]]['family']=='strategic:'+role and len(j)<=budget and g not in {k for k,_ in local}]
            cand.sort(key=lambda gj:(rows[gj[1][0]]['world'] in worlds,len(gj[1]),gj[0]))
            if cand:
                g,j=cand[0];local.append((g,j));worlds.add(rows[j[0]]['world']);budget-=len(j);n+=1
            if n>=4:break
        A.need(n>=2,'INSUFFICIENT_GROUPS '+split)
        chosen.extend((split,g,j) for g,j in local)
    A.need(sum(len(j) for _,_,j in chosen)<=CAP,'BUDGET_EXCEEDED');return chosen

def forecast(c):
    p=c['forecasts']['responsive'];A.need(len(p)==2 and all(x is not None for x in p),'MISSING_FORECAST');return p

def formulation(view,c,wait,mode):
    p,q=forecast(c),forecast(wait);w=np.asarray(view['weights'],float);A.need((w>=0).all() and w.sum()>0,'WEIGHTS');w=w/w.sum()
    x,y=np.array([b['vector'] for b in p]),np.array([b['vector'] for b in q]);a,b=x@w,y@w
    # All new formulations see exactly the same information. Truth is never used here.
    initial=view['initial'];safe=lambda z: z['metrics']['minCapitals']>=initial['capitals'] and z['metrics']['minTerritory']>=initial['territory']
    def detail(z):return [{'vector':v['vector'],'minimumCapitals':v['metrics']['minCapitals'],'minimumTerritory':v['metrics']['minTerritory']} for v in z]
    common=(f'Objective weights for progress, security, welfare, economy, legitimacy: {view["weights"]}. '
            f'Two matched forecast hypotheses, first with probability 0.65 and second with probability 0.35. '
            f'Candidate forecasts: {A.json.dumps(detail(p),separators=(",",":"))}. '
            f'Wait forecasts: {A.json.dumps(detail(q),separators=(",",":"))}. '
            f'Initial capitals: {initial["capitals"]}; initial territory: {initial["territory"]}. '
            'Each vector is ordered as the objective weights. Utility is the weighted mean of its entries. ')
    win=lambda z:np.where(z>1e-8,1.,np.where(z< -1e-8,0.,.5))
    if mode=='original':return D.prompt(view,c,'compact-responsive'),float(W@a)
    if mode=='matched_scalar':question='What is the candidate expected utility (0 to 100)?';label=W@a
    elif mode=='relative':question='How much higher is candidate expected utility than wait expected utility? Give the signed difference.';label=W@(a-b)
    elif mode=='win_probability':question='What is the probability that the candidate utility is greater than wait utility in the same hypothesis? Count equality as a fair coin. Give a probability from 0 to 1.';label=W@win(a-b)
    elif mode=='component_probability':question='Randomly choose one hypothesis by its probability and one objective component by its normalized weight. What is the probability that the candidate component exceeds the wait component? Count equality as a fair coin. Give a probability from 0 to 1.';label=W@(win(x-y)@w)
    elif mode=='survival_probability':question='What is the probability that the candidate retains at least its initial number of capitals AND initial territory throughout the forecast? Give a probability from 0 to 1.';label=W@np.array([safe(z) for z in p])
    else:raise ValueError(mode)
    return common+question+' Return only the number.',float(label)

def prepare(screen,parent,gs03,root):
    sp=A.read(screen/'plan.json');sr=A.read(screen/'report.json');receipt=A.read(screen/'deck-receipt.json');rows=A.read(screen/'deck.json');pp,old,_=S.source_parent(parent)
    A.need(sp['schema']==S.SCHEMA and sr['status']=='COMPLETE' and sr['planHash']==A.digest(sp) and receipt['plan']==A.digest(sp) and receipt['sha256']==A.sha(screen/'deck.json'),'SCREEN_DRIFT')
    A.need(sp['sources']=={**A.sources(),'GS03A1':A.sha(S.__file__)} and sp['parentPlan']==A.digest(pp) and sp['parentDeckSHA']==A.sha(parent/'deck.json') and sp['gs03Plan']==A.sha(gs03/'plan.json'),'SOURCE_DRIFT')
    env=D.R.envelope(gs03/'plan.json');A.need(env['binding']==D.H.digest(env['payload']) and sp['headIdentity']==pp['headIdentity']==env['payload']['headIdentity'],'GS03_PLAN_DRIFT')
    readouts={f'{m}-geometric':A.sha(screen/'readouts'/f"{m}-{sr['representations'][m]['selectedByDev']}-geometric.npz") for m in ('lora','base')}
    readouts['lora-joint']=A.sha(screen/'training/lora-joint/best.pt');A.need(readouts['lora-joint']==sr['arms']['lora-joint']['sha256'],'JOINT_CHECKPOINT_DRIFT')
    sel=select(rows);cases=[];deck=[]
    for split,g,idx in sel:
        cid=g.removeprefix('strategic:');path=(gs03/'cases'/cid/'case.json') if split=='regression' else (parent/'strategic'/f'{cid}.json');binding=env['binding'] if split=='regression' else A.digest(pp);item=D.M.sealed(path,binding);v=item['view'];cs=v['candidates'];keys=[c['key'] for c in cs];A.need(keys==[rows[i]['case'] for i in idx],'LEGAL_SET_DRIFT '+cid);wait=next(c for c in cs if c['key'].startswith('wait:'))
        cases.append({'split':split,'id':cid,'role':item['position']['role'],'world':item['position']['run'],'hash':A.digest(item),'keys':keys})
        for mode in MODES:
            for c,i in zip(cs,idx):
                prompt,label=formulation(v,c,wait,mode);r=rows[i];A.need(mode!='original' or (prompt==r['prompt'] and abs(label-r['target'])<1e-7),'SCALAR_BASELINE_DRIFT')
                t=c['truth']['responsive']['metrics'];truth=D.truth(c,'responsive',v['weights']);A.need(abs(truth-r['truth'])<1e-7,'TRUTH_DRIFT')
                deck.append({'split':split,'group':g,'mode':mode,'prompt':prompt,'target':label,'truth':truth,'key':c['key'],'minCapitals':t['minCapitals'],'minTerritory':t['minTerritory']})
    A.need(not {c['world'] for c in cases if c['split']=='train'}&{c['world'] for c in cases if c['split']!='train'},'WORLD_LEAK')
    plan={'schema':SCHEMA,'sources':{**sp['sources'],'GS03P':A.sha(__file__)},'headIdentity':sp['headIdentity'],'context':sp['context'],'device':sp['device'],'threads':sp['threads'],'screenPlan':A.digest(sp),'screenDeckSHA':receipt['sha256'],'screenReportSHA':A.sha(screen/'report.json'),'readoutHashes':readouts,'parentPlan':A.digest(pp),'gs03Plan':env['binding'],'cases':cases,'modes':list(MODES),'deckHash':A.digest(deck),'qualification':'MATCHED_SMALL_DIAGNOSTIC_NOT_PRODUCTION_ADMISSION','conditioning':'NONE_EMPTY_TOKEN_SEQUENCE'}
    A.seal(root/'plan.json',plan);A.seal(root/'deck.json',deck);unique=len({r['prompt'] for r in deck});new=len({r['prompt'] for r in deck}-{r['prompt'] for r in rows});A.need(new*2<=CAP*10,'NEW_CALL_BUDGET');A.write(root/'prepare-report.json',{'status':'COMPLETE','positions':cases,'candidateRows':sum(len(c['keys']) for c in cases),'uniquePrompts':unique,'newCallsUpperBoundWithScreenCache':new*2,'totalCallsUpperBound':2*unique,'planHash':A.digest(plan)});print('GS03P PREPARED',len(cases),'positions',sum(len(c['keys']) for c in cases),'candidates',new*2,'new call upper bound',flush=True)
    return plan,deck,sp,rows,sr

def groups(deck,mode,split):
    g=collections.defaultdict(list)
    for i,r in enumerate(deck):
        if r['mode']==mode and r['split']==split:g[r['group']].append(i)
    return g

def score(deck,mode,pred):
    out={}
    for split in ('train','exam','regression'):
        rr=[];ys=[];ps=[]
        for g,j in groups(deck,mode,split).items():
            y=np.array([deck[i]['target'] for i in j]);t=np.array([deck[i]['truth'] for i in j]);p=pred[j];k=int(np.argmax(p));r=deck[j[k]];rr.append({'group':g,'formulation':D.ranking(p,y),'strategic':D.ranking(p,t),'selected':r['key'],'avoidableCapitalLoss':r['minCapitals']<max(deck[i]['minCapitals'] for i in j),'avoidableTerritoryLoss':r['minTerritory']<max(deck[i]['minTerritory'] for i in j)});ys.extend(y);ps.extend(p)
        def avg(k,m):
            v=[r[k][m] for r in rr if r[k][m] is not None];return float(np.mean(v)) if v else None
        y=np.array(ys);p=np.array(ps);out[split]={'positions':len(rr),'informativeFormulationPositions':sum(r['formulation']['informativePairs']>0 for r in rr),'informativeTruthPositions':sum(r['strategic']['informativePairs']>0 for r in rr),'formulationRank':avg('formulation','pairAccuracy'),'truthRank':avg('strategic','pairAccuracy'),'meanRegret':avg('strategic','regret'),'randomRegret':avg('strategic','randomRegret'),'optimal':sum(r['strategic']['optimal'] for r in rr),'capitalLosses':sum(r['avoidableCapitalLoss'] for r in rr),'territoryLosses':sum(r['avoidableTerritoryLoss'] for r in rr),'numericMAE':float(np.mean(abs(y-p))) if len(y) else None,'probabilityOutOfRange':int(np.sum((p<0)|(p>1))) if mode in PROB else None,'probabilityMSEClipped':float(np.mean((y-np.clip(p,0,1))**2)) if mode in PROB and len(y) else None,'cases':rr}
    return out

def geometric_frozen(x,coef):
    z=np.clip((x-coef['mean'])/coef['std'],-20,20);z=z/np.maximum(np.linalg.norm(z,axis=1,keepdims=True),1e-9);sim=z@coef['fit'].T;nn=np.argpartition(sim,-5,axis=1)[:,-5:];w=np.exp(8*(np.take_along_axis(sim,nn,1)-1));return A.inv((w*A.signed_log(coef['target'][nn])).sum(1)/w.sum(1))

def fit_scalar(x,y,fit_groups,lam=1.):
    # Fit only training rows; group balanced, fixed regularization, no model training.
    train=np.concatenate(fit_groups);weights=np.concatenate([np.full(len(j),1/len(j)) for j in fit_groups]);weights/=weights.sum();mu=weights@x[train];sd=np.maximum(np.sqrt(weights@((x[train]-mu)**2)),1e-5);z=np.clip((x-mu)/sd,-20,20);scale=max(np.sqrt(z.shape[1]),1);u=z[train].astype(np.float64)/scale;sw=np.sqrt(weights*len(fit_groups));u=u*sw[:,None];b=weights@y[train];c=u.T@np.linalg.solve(u@u.T+lam*np.eye(len(u)),(y[train]-b)*sw);return z@c/scale+b

def evaluate(plan,deck,features,native,screen,sr,torch):
    report={'schema':SCHEMA,'status':'COMPLETE','planHash':A.digest(plan),'qualification':plan['qualification'],'controls':{},'arms':{},'limitations':['Two assumed forecast hypotheses, not calibrated real-world probabilities. Probability of winning and component win are different objectives from expected utility; exact controls quantify that change. Survival is an event, not a universal strategic utility.','Screen positions were examined before; no independent admission. One fixed train-only ridge, no selection on examination. Original frozen readouts trained for scalar answers, not probability; direct use is a transfer diagnostic.','Only whole affordable positions, not full game or all-pairs tournament. Wait is the common reference; no new LoRA or head gradient training. All equal scores select first legal order; informative-position counts expose uninformative objectives.']}
    y=np.array([r['target'] for r in deck]);frozen={};
    for mode in MODES:report['controls'][mode]=score(deck,mode,y)
    for model,raw in features.items():
        name=sr['representations'][model]['selectedByDev'];x=A.feature(raw,name)
        geo=screen/'readouts'/f'{model}-{name}-geometric.npz'
        # Earlier geometric readout is reproduced using its saved parameters.
        A.need(A.sha(geo)==plan['readoutHashes'][model+'-geometric'],'GEOMETRIC_CHECKPOINT_DRIFT')
        with np.load(geo,allow_pickle=False) as z:pred=geometric_frozen(x,{k:z[k] for k in z.files})
        frozen[model+'-geometric']=pred
        if model=='lora':
            p=screen/'training/lora-joint/best.pt';meta=sr['arms']['lora-joint'];A.need(A.sha(p)==meta['sha256'] and meta['representation']==name,'JOINT_CHECKPOINT_DRIFT')
            nn=torch.nn;width=x.shape[1]
            class Head(nn.Module):
                def __init__(self):
                    super().__init__();self.body=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,512),nn.GELU(),nn.Linear(512,128),nn.GELU());self.value=nn.Linear(128,1);self.sign=nn.Linear(128,3);self.mag=nn.Linear(128,1)
                def forward(self,x):return self.value(self.body(x)).flatten()
            st=torch.load(p,map_location='cpu',weights_only=True);A.need(st['inputWidth']==width and st['kind']=='joint','JOINT_ARCHITECTURE_DRIFT');net=Head();net.load_state_dict(st['net']);net.eval()
            with torch.inference_mode():frozen['lora-joint']=A.inv(net(torch.tensor(x,dtype=torch.float32)).numpy())
        for mode in MODES:
            tr=list(groups(deck,mode,'train').values());pred=fit_scalar(x,y,tr);report['arms'][model+'-matched-ridge/'+mode]=score(deck,mode,pred)
            fit=[(x[j],y[j]) for j in groups(deck,mode,'train').values()];coef=D.fit_ridge(fit);rel=np.zeros(len(deck))
            for split in ('train','exam','regression'):
                for j in groups(deck,mode,split).values():rel[j]=D.centered(x[j].astype(float))@coef
            rr=score(deck,mode,rel)
            for s in rr.values():
                for k in ('numericMAE','probabilityOutOfRange','probabilityMSEClipped'):s[k]=None
            report['arms'][model+'-centered-ridge/'+mode]=rr
    frozen['lora-native-wide']=native
    for name,p in frozen.items():
        for mode in MODES:report['arms'][name+'/'+mode]=score(deck,mode,p)
    # Fixed equal-rank blend of relative, win and component probabilities. No
    # learned utility weights or extra captures; survival stays separate.
    for model,raw in features.items():
        x=A.feature(raw,sr['representations'][model]['selectedByDev']);preds={}
        for mode in ('relative','win_probability','component_probability'):
            preds[mode]=fit_scalar(x,y,list(groups(deck,mode,'train').values()))
        blend=combine(deck,preds);rr=score(deck,'original',blend)
        for v in rr.values():v['numericMAE']=None;v['formulationRank']=None
        report['arms'][model+'-matched-ridge/combined']=rr
    exact=combine(deck,{m:y for m in ('relative','win_probability','component_probability')});rr=score(deck,'original',exact)
    for v in rr.values():v['numericMAE']=None;v['formulationRank']=None
    report['controls']['combined']=rr
    return report

def combine(deck,preds):
    out=np.zeros(len(deck))
    for split in ('train','exam','regression'):
        original=groups(deck,'original',split)
        for g,j in original.items():
            values=[]
            for mode,p in preds.items():
                k=groups(deck,mode,split)[g];A.need([deck[i]['key'] for i in j]==[deck[i]['key'] for i in k],'BLEND_ORDER_DRIFT');v=p[k]
                # Midrank ties; always compare the full legal set.
                d=v[:,None]-v[None,:];r=((d>1e-10)+.5*(abs(d)<=1e-10)).sum(axis=1)/len(v);values.append(r)
            out[j]=np.mean(values,axis=0)
    return out

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('screen','parent','gs03','root'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--stage',choices=('prepare','run'),default='run');a=p.parse_args(argv);screen,parent,gs03,root=[getattr(a,k).resolve() for k in ('screen','parent','gs03','root')]
    for src in (screen,parent,gs03):A.need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    with D.H.lock(screen),D.H.lock(parent),D.H.lock(root):
        try:
            plan,deck,sp,rows,sr=prepare(screen,parent,gs03,root)
            if a.stage=='prepare':return 0
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';pp=A.read(parent/'plan.json');ctx,_=D.B.native_head(SimpleNamespace(device=plan['device'],threads=plan['threads'],ai16_plan=Path(D.R.envelope(gs03/'plan.json')['payload']['ai16Plan'])))
            with ctx as head:
                gp=D.R.envelope(gs03/'plan.json')['payload'];A.need(D.U.configure(head,plan['context'],1)==gp['execution'],'EXECUTION_DRIFT');features,native=S.cache_capture(head,deck,root,plan,screen,rows,sp);torch=head.torch
            del head,ctx;gc.collect()
            if torch.cuda.is_available():torch.cuda.empty_cache()
            report=evaluate(plan,deck,features,native,screen,sr,torch);report['capture']=A.read(root/'capture-report.json')['modes'];A.write(root/'report.json',report)
            summary={k:report[k] for k in ('schema','status','planHash','qualification','capture','limitations')};summary['positions']=plan['cases']
            for section in ('controls','arms'):
                summary[section]={n:{s:{k:v for k,v in scores.items() if k!='cases'} for s,scores in splits.items() if s!='train'} for n,splits in report[section].items()}
            A.write(root/'summary-report.json',summary);print('GS03P COMPLETE',root/'summary-report.json',flush=True);return 0
        except KeyboardInterrupt:print('GS03P INTERRUPTED',root,flush=True);return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
