"""SC22: actual probability operators, exact controls and historical neural substitution.
Research only. Branch weights are declared sampling weights, not inferred enemy intent.
"""
from __future__ import annotations
import argparse, hashlib, json, math
from contextlib import nullcontext
from pathlib import Path
import numpy as np
from tools import nanojev_sc19e_campaign as C
from tools import nanojev_sc20_closeout as X
from tools import nanojev_sc21_campaign as F
from tools import nanojev_sc08b_gs03a as A
from tools import nanojev_sc08b_gs03p as P1
from tools import nanojev_sc08b_gs03p2 as P2
from tools import nanojev_sc08b_gs03p3 as P3
from tools.sc21_lora_trajectory import fit_parameters, predict

P,B=C.P,C.B
HERE=Path(__file__).resolve().parent
MODES=('component_probability','trajectory')
ARMS=('math','probability-math','component-geometric','component-ridge','trajectory-lora','both-ridge')
SUBSTITUTIONS={'component-geometric':{'component_probability':'base-geometric'},'component-ridge':{'component_probability':'base-ridge'},'trajectory-lora':{'trajectory':'lora-ridge'},'both-ridge':{'component_probability':'base-ridge','trajectory':'lora-ridge'}}


def need(ok,msg):
    if not ok:raise ValueError(msg)


def independent(view,c,wait,mode):
    """Independent scalar-loop oracle, not a call to the historical vectorized label."""
    w=[float(v) for v in view['weights']];need(len(w)==5 and all(math.isfinite(v) and v>=0 for v in w) and sum(w)>0,'SC22_WEIGHTS')
    w=[v/sum(w) for v in w];probs=(.65,.35)
    def value(a,b):return 1. if a>b+1e-8 else 0. if a<b-1e-8 else .5
    def vectors(item,k):
        x=[f['vector'] for f in item['forecasts'][k]]
        need(len(x)==2 and all(len(v)==5 and all(math.isfinite(n) for n in v) for v in x),'SC22_VECTOR')
        return x
    if mode=='component_probability':
        return sum(p*sum(q*value(a,b) for q,a,b in zip(w,x,y)) for p,x,y in zip(probs,vectors(c,'responsive'),vectors(wait,'responsive')))
    need(mode=='trajectory','SC22_MODE')
    return .5*sum(p*value(sum(q*a for q,a in zip(w,x)),sum(q*b for q,b in zip(w,y))) for k in ('one','responsive') for p,x,y in zip(probs,vectors(c,k),vectors(wait,k)))


def formulation(data,i,mode):
    c,wait=data['candidates'][str(i)],data['candidates']['0'];view=data['view']
    text,y=(P1.formulation(view,c,wait,mode) if mode=='component_probability' else P2.trajectory_prompt(view,c,wait))
    oracle=independent(view,c,wait,mode)
    need(math.isfinite(y) and -1e-12<=y<=1+1e-12 and abs(y-oracle)<=1e-10,'SC22_ORACLE_PARITY')
    return text,min(1.,max(0.,float(y)))


def inputs(w,p,d):
    """Use SC21's observation-bound isolated bridge and native responsive traces.
    Restore the actual five historical objective components, metrics and role weights.
    No hidden actual outcome or invented hypothesis probability enters a prompt.
    """
    need(p['keys'][0].startswith('wait:'),'SC22_WAIT_REFERENCE')
    data=F.specialist_inputs(w,p,d);by={c['index']:c for c in p['deep']}
    for i,c in data['candidates'].items():
        paths=by[int(i)]['paths'];initial=[]
        for f,h in zip(c['forecasts']['responsive'],paths):
            first,last=h['trace'][0],h['trace'][-1]
            initial.append(dict(capitals=first['capitalHeld'],territory=first['territory']))
            f['metrics']=dict(minCapitals=last['minCapitalHeld'],minTerritory=last['minTerritory'])
        need(initial[0]==initial[1],'SC22_INITIAL_HYPOTHESIS_DRIFT')
        if 'initial' in data['view']:need(initial[0]==data['view']['initial'],'SC22_INITIAL_ACTION_DRIFT')
        data['view']['initial']=initial[0]
    return data


def planner_for(arm):
    def planner(w,model):
        need(model is None,'SC22_NATIVE_MATH_ONLY');view=B.game(w.variant,'legal',state=w.state,actor=w.actor);keys=view['keys']
        if len(keys)==1:return view,dict(scores=[0.],eligibleFinalists=[0])
        caps=w.initial_capitals[w.actor//6];p=P.forecast(w.state,w.actor,caps,w.spec['width']);need(p['keys']==keys and p['stateHash']==view['stateHash'],'SC22_ROOT_DRIFT');j=None
        if w.state['actors'][w.actor]['role']=='military' and p['security'] is not None:
            g=C.Game()
            try:j=g.call('plan',state=w.state,actor=w.actor,mode='synthesis',bound=12)
            finally:g.close()
        d=X.ablate(p,j,keys,caps,w.spec,'relative')
        if arm!='math' and len(d['eligibleFinalists'])>1:d['sc22']=inputs(w,p,d)
        return view,d
    return planner


def compose(base,ids,components,rel,rows,arm):
    """Replace G and T in the original 25% block with C and Tprob.
    Preserve 75% native utility, bottleneck, minimax, relative-power term.
    The exact probabilistic reformulation is a different objective, not parity.
    Neural arms replace only their designated probabilistic operator(s).
    """
    need(arm in ARMS and arm!='math','SC22_ARM');inc=max(range(len(base)),key=base.__getitem__)
    need(inc in ids and len(rows)==len(ids) and [r['index'] for r in rows]==ids,'SC22_CANDIDATES')
    # Invalid neural probability explicitly returns native baseline, never clips or silently uses an exact teacher.
    invalid=any(not math.isfinite(r['used'][m]) or not 0<=r['used'][m]<=1 for r in rows for m in MODES)
    exact=[];used=[]
    for j,r in enumerate(rows):
        i=r['index'];u,g,b,t,w=(components[k][j] for k in ('utility','geometric','bottleneck','trajectory','minimax'))
        relative=.4*float(rel.get(str(i),0.))
        old=.75*u+.0625*(g+b+t+w)+relative
        need(abs(base[i]-old)<1e-9,'SC22_RETAINED_COMPOSITION_DRIFT')
        fixed=.75*u+.0625*(b+w)+relative
        exact.append(fixed+.0625*sum(r['exact'].values()))
        used.append(base[i] if invalid else fixed+.0625*sum(r['used'].values()))
    def select(v):return max(range(len(ids)),key=lambda j:(v[j],ids[j]==inc,base[ids[j]],-ids[j]))
    return dict(exactValues=exact,usedValues=used,exactWinner=ids[select(exact)],winner=ids[select(used)],fallback=invalid)


def evaluate(d,arm,reader=None):
    base=list(d['scores']);ids=list(d.get('eligibleFinalists',[0]));inc=max(range(len(base)),key=base.__getitem__)
    need(inc in ids and (d.get('securityEligible') is None or set(ids)<=set(d['securityEligible'])),'SC22_SECURITY')
    subs=SUBSTITUTIONS.get(arm,{})
    if arm=='math' or len(ids)==1:return base,dict(arm=arm,incumbent=inc,winner=inc,rows=[],calls=0,forced=len(ids)==1),0
    need(not subs or reader is not None,'SC22_HISTORICAL_READER_REQUIRED')
    data=d['sc22'];trial=d['trialComposition'];need(trial['eligible']==ids and not trial['control'],'SC22_COMPOSITION_CONTROL')
    components=trial['components'];rel={str(k):v for k,v in (d.get('plannerExperiment') or {}).get('relative',{}).items()};rows=[];calls=0
    for i in ids:
        row=dict(index=i,exact={},used={},prompts={},readouts={})
        for m in MODES:
            prompt,y=formulation(data,i,m);row['exact'][m]=y;row['prompts'][m]=prompt
            if m in subs:
                r=reader(subs[m],m,prompt);calls+=1;raw=float(r['raw']);need(math.isfinite(raw),'SC22_NONFINITE_MODEL_OUTPUT');row['readouts'][m]=r;row['used'][m]=raw
            else:row['used'][m]=y
        rows.append(row)
    decision=compose(base,ids,components,rel,rows,arm)
    detail=dict(arm=arm,incumbent=inc,rows=rows,calls=calls,data=data,components=components,relative=rel,**decision)
    return F.selected_scores(base,ids,decision['winner']),detail,calls


class HistoricalProbability:
    """Reconstruct exact GS03P2 train-only ridge and saved base geometric readout.
    No fitting on SC22 forecasts, no affix tokens, no generic Wide predictions.
    """
    def __init__(self,head,lineage):
        from tools import nanojev_ai15_native as N
        p2,p1,screen,parent,gs03=map(Path,lineage)
        plan,deck,sr,gp,_=P3.validate(p2,p1,screen,parent,gs03)
        ident=A.read(p2/'capture-identity.json');need(head.identity==plan['headIdentity']==ident['head'],'SC22_HEAD_IDENTITY')
        need(plan['conditioning']=='NONE_EMPTY_TOKEN_SEQUENCE' and hasattr(head.model,'disable_adapter'),'SC22_BASE_OR_CONDITIONING')
        self.context=int(plan['context']);need(P3.D.U.configure(head,self.context,1)==gp['payload']['execution'],'SC22_EXECUTION_DRIFT')
        torch=head.torch;h=hashlib.sha256()
        for name,t in head.model.state_dict().items():
            h.update(name.encode());h.update(str(t.dtype).encode());h.update(str(tuple(t.shape)).encode());h.update(t.detach().cpu().contiguous().reshape(-1).view(torch.uint8).numpy().tobytes())
        need(h.hexdigest()==ident['modelTensorSHA256'] and N.tok_signature(head.tok)==ident['tokenizer'] and str(next(head.model.parameters()).dtype)==ident['dtype'] and self.context==ident['context'],'SC22_LIVE_CAPTURE_IDENTITY')
        self.head=head;self.calls=0;self.params={};self.names={m:sr['representations'][m]['selectedByDev'] for m in ('base','lora')};self.training_prompts={};self.readout_identity={}
        prompts=list(dict.fromkeys(r['prompt'] for r in deck));lookup={p:i for i,p in enumerate(prompts)}
        for model,mode in [('base','component_probability'),('lora','trajectory')]:
            groups,removed=P2.fit_groups(deck,mode);need(len(groups)==3,'SC22_THREE_ORIGINAL_TRAIN_GROUPS')
            train=[int(i) for g in groups for i in g];held=[i for i,r in enumerate(deck) if r['split']!='train' and r['mode']==mode][:16];indices=list(dict.fromkeys(train+held));needed={lookup[deck[i]['prompt']] for i in indices};features={}
            for start in sorted({(i//32)*32 for i in needed}):
                with np.load(p2/'features'/model/f'{start:06d}.npz',allow_pickle=False) as z:
                    x=z['x'];need(x.ndim==3 and x.shape[1]==4 and np.isfinite(x).all(),'SC22_FEATURE_SHAPE')
                    for i in needed:
                        if start<=i<start+len(x):features[i]=x[i-start].copy()
            x=A.feature(np.stack([features[lookup[deck[i]['prompt']]] for i in indices]),self.names[model]);y=np.array([deck[i]['target'] for i in indices],float);ix={i:j for j,i in enumerate(indices)};fit=[[ix[i] for i in g] for g in groups]
            params=fit_parameters(x,y,fit);actual=predict(x,params);expected=P1.fit_scalar(x,y,fit);need(np.allclose(actual,expected,atol=1e-8,rtol=1e-7),'SC22_RIDGE_PARITY')
            self.params[model+'-ridge']=params;self.training_prompts[model+'-ridge']={deck[i]['prompt'] for i in train}
            self.readout_identity[model+'-ridge']=dict(mode=mode,representation=self.names[model],fitGroups=[deck[g[0]]['group'] for g in groups],fitRows=len(train),removed=removed,parityRows=len(indices),parameterHash=A.digest([v.tolist() if hasattr(v,'tolist') else v for v in params]))
        geo=screen/'readouts'/f'base-{self.names["base"]}-geometric.npz';need(A.sha(geo)==plan['readoutHashes']['base-geometric'],'SC22_GEOMETRIC_DRIFT')
        with np.load(geo,allow_pickle=False) as z:self.geo={k:z[k].copy() for k in z.files}
        screen_rows=A.read(screen/'deck.json');need(A.sha(screen/'deck.json')==A.read(p1/'plan.json')['screenDeckSHA'],'SC22_SCREEN_DECK_DRIFT')
        self.training_prompts['base-geometric']={r['prompt'] for r in screen_rows if r['split']=='train'}
        self.readout_identity['base-geometric']=dict(sha256=A.sha(geo),representation=self.names['base'])
        self.identity=dict(kind='GS03P2-probability-specialists',planHash=A.digest(plan),captureIdentity=ident,readouts=self.readout_identity)
    def __call__(self,kind,mode,prompt):
        from tools import nanojev_ai15_native as N
        need((kind,mode) in {('base-ridge','component_probability'),('base-geometric','component_probability'),('lora-ridge','trajectory')},'SC22_READOUT_MODE')
        h=self.head;model=kind.split('-')[0]
        with (h.model.disable_adapter() if model=='base' else nullcontext()):raw,tokenhash=A.capture_features(h.torch,h.model,h.tok,prompt,h.a.device,self.context,N.native_ids)
        x=A.feature(raw[None,:,:],self.names[model]);value=float(P1.geometric_frozen(x,self.geo)[0] if kind=='base-geometric' else predict(x,self.params[kind])[0]);need(math.isfinite(value),'SC22_NONFINITE_READOUT');self.calls+=1
        vec=x[0].tolist();return dict(raw=value,kind=kind,mode=mode,prompt=prompt,activation=vec,activationHash=A.digest(vec),inputHash=tokenhash,trainingPromptOverlap=prompt in self.training_prompts[kind])


def verify(folder):
    counts=dict(modelCalls=0,decisions=0,fallbacks=0,changed=0,exactAgreement=0,neuralRows=0,probabilityMAESum=0.,outOfRange=0,trainingPromptOverlap=0,informativeExact=0,informativeNeural=0,informativeProbability=0,activeNeuralDecisions=0,activeNeuralOverrides=0,activeExactAgreement=0);operators={}
    for line in (folder/'records.jsonl').read_text(encoding='utf-8').splitlines():
        r=json.loads(line);d=r.get('detail') or {};e=d.get('experimental')
        if not e:continue
        ids=d['eligible'];base=d['mathScores'];inc=e['incumbent'];need(inc==max(range(len(base)),key=base.__getitem__),'SC22_RECEIPT_INCUMBENT');need(d['securityEligible'] is None or set(ids)<=set(d['securityEligible']),'SC22_RECEIPT_SECURITY')
        if not e['rows']:
            need(e['winner']==inc and e['calls']==0 and r['scores']==base,'SC22_FORCED_RECEIPT');continue
        subs=SUBSTITUTIONS.get(e['arm'],{});calls=0
        for row in e['rows']:
            need(set(row['readouts'])==set(subs),'SC22_SUBSTITUTION_RECEIPT')
            for m in MODES:
                p,y=formulation(e['data'],row['index'],m);need(p==row['prompts'][m] and y==row['exact'][m],'SC22_REFERENCE_RECEIPT')
                if m in subs:
                    v=row['readouts'][m];need(v['prompt']==p and v['kind']==subs[m] and v['mode']==m and v['raw']==row['used'][m] and v['activationHash']==A.digest(v['activation']),'SC22_CAPTURE_RECEIPT');calls+=1;counts['neuralRows']+=1;counts['outOfRange']+=not 0<=v['raw']<=1;counts['probabilityMAESum']+=abs(v['raw']-y);counts['trainingPromptOverlap']+=v['trainingPromptOverlap'];op=operators.setdefault(v['kind']+'/'+m,dict(rows=0,absoluteError=0.,constantHalfError=0.,outOfRange=0));op['rows']+=1;op['absoluteError']+=abs(v['raw']-y);op['constantHalfError']+=abs(.5-y);op['outOfRange']+=not 0<=v['raw']<=1
                else:need(row['used'][m]==y,'SC22_EXACT_SLOT_RECEIPT')
        dec=compose(base,ids,e['components'],e['relative'],e['rows'],e['arm']);need(all(e[k]==v for k,v in dec.items()) and calls==e['calls'],'SC22_DECISION_RECEIPT');winner=dec['winner'];need(r['scores']==F.selected_scores(base,ids,winner) and r['key']==r['keys'][winner],'SC22_SELECTION_RECEIPT')
        counts['decisions']+=1;counts['modelCalls']+=calls;counts['fallbacks']+=dec['fallback'];counts['changed']+=winner!=inc;counts['exactAgreement']+=winner==dec['exactWinner'];counts['informativeExact']+=len(set(dec['exactValues']))>1;counts['informativeProbability']+=any(len({row['exact'][m] for row in e['rows']})>1 for m in MODES);counts['informativeNeural']+=bool(subs) and not dec['fallback'] and any(len({row['used'][m] for row in e['rows']})>1 for m in subs)
        if subs and not dec['fallback']:
            counts['activeNeuralDecisions']+=1;counts['activeNeuralOverrides']+=winner!=inc;counts['activeExactAgreement']+=winner==dec['exactWinner']
    for op in operators.values():
        op['mae']=op.pop('absoluteError')/op['rows'];op['constantHalfMAE']=op.pop('constantHalfError')/op['rows']
    counts['operators']=operators
    error=counts.pop('probabilityMAESum');counts['probabilityMAE']=error/counts['neuralRows'] if counts['neuralRows'] else None
    return counts


def run(root,seeds,scenarios,arms,turns,reader=None,backend='math'):
    need('math' in arms and ('probability-math' in arms or len(arms)==1) and (not set(arms)&SUBSTITUTIONS.keys() or reader is not None),'SC22_MATCHED_CONTROLS')
    root.mkdir(parents=True,exist_ok=False);sources=P.source_hashes()|X.source_hashes()|{p.name:B.S.sha(p) for p in (Path(__file__),Path(C.__file__),Path(F.__file__),HERE/'sc21_native_nomination.js',HERE/'sc21_lora_trajectory.py',Path(P1.__file__),Path(P2.__file__),Path(P3.__file__),Path(A.__file__))}
    B.S.write(root/'plan.json',dict(schema='sc22.probability-substitution.v1',backend=backend,seeds=seeds,scenarios=scenarios,arms=arms,turns=turns,sourceSHA256=sources,law=B.S.law_hashes(),identity=None if reader is None else reader.identity,branchWeights=[.65,.35],substitutions=SUBSTITUTIONS,productionAdmitted=False));reports=[]
    def summary(status):
        matched=[dict(r,policy='math') if r['policy']=='probability-math' else r for r in reports if r['policy']!='math']
        return dict(status=status,backend=backend,reports=reports,comparisons=C.comparisons(reports),matchedProbability=[dict(x,reference='probability-math') for x in C.comparisons(matched)],productionAdmitted=False)
    for seed in seeds:
        for scenario in scenarios:
            s=seed+C.SCENARIOS.index(scenario)
            for arm in arms:
                folder=root/f'{scenario}-{s}-{arm}';before=0 if reader is None else reader.calls
                result=C.campaign(folder,scenario,s,turns,4,arm,planner=planner_for(arm),scorer=lambda d,caps,actor:evaluate(d,arm,reader));audit=verify(folder);need(audit['modelCalls']==result['modelCalls'] and (reader is None or reader.calls-before==result['modelCalls']),'SC22_CALL_ACCOUNTING');reports.append(dict({k:v for k,v in result.items() if k not in ('ticks','finalState')},**audit));B.S.write(root/'summary.json',summary('IN_PROGRESS'))
    out=summary('COMPLETE');B.S.write(root/'summary.json',out);return out


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seeds',type=int,nargs='+',default=[62027170]);p.add_argument('--scenarios',nargs='+',choices=C.SCENARIOS,default=['directed']);p.add_argument('--arms',nargs='+',choices=ARMS,default=list(ARMS));p.add_argument('--turns',type=int,default=1);p.add_argument('--ai16-plan',type=Path);p.add_argument('--gs03-lineage',type=Path,nargs=5,metavar=('P2','P1','SCREEN','PARENT','GS03'));p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);a=p.parse_args(argv)
    if 'math' not in a.arms or ('probability-math' not in a.arms and len(a.arms)>1) or not 1<=a.turns<=30 or a.threads<1 or any(len(v)!=len(set(v)) for v in (a.seeds,a.scenarios,a.arms)):p.error('Require matched controls and valid bounds')
    if set(a.arms)&SUBSTITUTIONS.keys():
        if not a.ai16_plan or not a.ai16_plan.is_file() or not a.gs03_lineage or not all(v.is_dir() for v in a.gs03_lineage):p.error('Live specialist arms require AI16 plan and original GS03P2 P1 SCREEN PARENT GS03 directories; no generic Wide fallback')
        # Verify historical files before GPU load.
        P3.validate(*a.gs03_lineage)
        from tools.nanojev_sc08b_competitive import native_head
        ctx,_=native_head(a)
        with ctx as head:run(a.root,a.seeds,a.scenarios,a.arms,a.turns,HistoricalProbability(head,a.gs03_lineage),backend='historical-probability-specialists')
    else:run(a.root,a.seeds,a.scenarios,a.arms,a.turns)
    return 0
if __name__=='__main__':raise SystemExit(main())
