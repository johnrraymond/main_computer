"""SC21: ordinal frontier selection and bounded nomination, native matched campaigns.
Research only: explicit reference and frozen Wide transfer; no production promotion.
"""
from __future__ import annotations
import argparse, itertools, json, math, subprocess, hashlib, time
from pathlib import Path
from fractions import Fraction as Q
import numpy as np
from tools import nanojev_sc19e_campaign as C
from tools import nanojev_sc20_campaign as H
from tools import nanojev_sc20_closeout as X
from tools import space_captain_preferences as S
from tools import nanojev_sc19e_bias_math as M
from tools import nanojev_sc19e_bias_smoke as A
from tools import strategic_composition as G
P,B=C.P,C.B
HERE=Path(__file__).resolve().parent
ARMS=('math','reference','reference-swapped','reference-replaced','wide','wide-swapped','wide-replaced','trajectory-math','trajectory-wide','nominate-math','nominate-wide','specialist-math','specialist-lora')
NEURAL=frozenset(a for a in ARMS if 'wide' in a or a=='specialist-lora')
SPECIAL=frozenset(('specialist-math','specialist-lora'))
NOMINATE=frozenset(('nominate-math','nominate-wide'))

def need(ok,msg):
    if not ok:raise ValueError(msg)

def sign(x):return int(x>0)-int(x<0)

def profile_set(seed):
    people=H.profiles(seed); words=A.dictionary()
    replaced=[]
    for i,p in enumerate(people):
        # Retain the same explicit shard, regenerate only the affix.
        r=S.individual(seed+1000003,i,words)
        entry=dict(p,words=r['words'],affixId=r['affixId'],originalGenerationId=p['generationId'],replacementGenerationId=r['generationId']);entry.pop('generationId');entry['generationId']=A.digest(entry);replaced.append(entry)
    return people,replaced

def condition(arm,people,replaced,actor):
    p=replaced[actor] if arm.endswith('-replaced') else people[actor]
    owner=people[(actor+1)%len(people)] if arm.endswith('-swapped') else people[actor]
    return p,owner['biasShard'],owner['actor']

def frontier(d,caps):
    scores=list(d['scores']);ids=list(d.get('eligibleFinalists',[0]));inc=max(range(len(scores)),key=scores.__getitem__)
    need(ids and len(set(ids))==len(ids) and inc in ids,'SC21_FRONTIER')
    need(d.get('securityEligible') is None or set(ids)<=set(d['securityEligible']),'SC21_SECURITY')
    if len(scores)==1:return ids,inc,{}
    rows={c['index']:c for c in d['finalists']};need(set(ids)<=set(rows),'SC21_MISSING_PATH')
    data={}
    for i in ids:
        c=rows[i];x=S.quantized(c['paths'],caps)
        data[i]={'index':i,'forecast':x,'utility':c['score'],'mathScore':scores[i],
                 'trajectory':[[float(v) for v in h['values']] for h in c['paths']]}
    return ids,inc,data

def binary_prompt(x,y,bias):return H.threshold_prompt(x,y,bias,0)

def trajectory_panel(x,bias):
    w=S.weights(bias);den=sum(w)
    # No weight normalization in the exact preference oracle. For the ordinal
    # trajectory comparison only, a zero shard makes every checkpoint a tie.
    return [[sum(v*k for v,k in zip(row,w)) for row in h] for h in x] if den else [[0]*4 for _ in range(2)]

def trajectory_fraction(x,y):
    need(len(x)==len(y)==2 and all(len(a)==len(b)==4 for a,b in zip(x,y)),'SC21_TRAJECTORY_SHAPE')
    pairs=[(a,b) for h,k in zip(x,y) for a,b in zip(h,k)]
    need(all(math.isfinite(a) and math.isfinite(b) for a,b in pairs),'SC21_TRAJECTORY_FINITE')
    return Q(sum(2 if a>b else 1 if a==b else 0 for a,b in pairs),16)

def trajectory_prompt(x,y):
    return ('Strategic simulation. Two equally weighted observation-based hypotheses, not actual futures. '
            'Higher score is better. Capability scores at ticks 1,2,3,4: candidate '+C.encoded(x)+
            ', reference '+C.encoded(y)+'. What fraction of the eight corresponding comparisons favors the candidate? '
            'Count ties as one half. Answer from 0 to 1:')

class WideReader:
    """Identity-checked historical Wide readout, no logits or refitting."""
    def __init__(self,head,specialist=None):
        self.head=head;self.calls=0;self.specialist=specialist;self.identity=dict(wide=head.identity,specialist=None if specialist is None else specialist.identity)
    def historical(self,prompt):
        need(self.specialist is not None,'SC21_HISTORICAL_READOUT_REQUIRED');self.calls+=1;return self.specialist(prompt)
    def __call__(self,person,prompt):
        from tools import nanojev_ai15_native as N
        h=self.head;body=N.tok_ids(h.tok,' '.join(person['words']))
        ids=N.native_ids(h.tok,prompt,body,0,special=True,max_length=h.max_length)
        self.calls+=1;raw=float(h.predict({'id':f'sc21-{self.calls}','population':'game','prompt':prompt},body,0)['wide'])
        act=[float(v) for v in h.last_activation]
        need(math.isfinite(raw) and bool(act) and all(math.isfinite(v) for v in act),'SC21_NONFINITE_READOUT')
        return dict(raw=raw,activation=act,activationHash=A.digest(act),inputHash=A.digest(ids),prompt=prompt)

def pair(i,j,x,y,bias,person,mode,reader=None):
    if mode=='preference':
        truth=M.difference(x,y,bias);threshold=0.;prompts=(binary_prompt(x,y,bias),binary_prompt(y,x,bias))
    elif mode=='trajectory':
        truth=trajectory_fraction(x,y)-Q(1,2);threshold=.5;prompts=(trajectory_prompt(x,y),trajectory_prompt(y,x))
    else:raise ValueError('SC21_MODE')
    expected=sign(truth);r=dict(a=i,b=j,expected=expected,reference=str(truth),mode=mode)
    if reader is None:r.update(vote=expected,status='EXACT_REFERENCE');return r
    f,b=(reader(person,p) for p in prompts)
    a,z=float(f['raw']),float(b['raw']);need(math.isfinite(a) and math.isfinite(z),'SC21_NONFINITE_PAIR')
    # Wide outputs are *not* treated as calibrated probabilities or utilities.
    # Reversal must support an ordering; otherwise abstain. For strict binary
    # questions two NO answers are ambiguous (tie or model error), not a vote.
    sa,sb=sign(a-threshold),sign(z-threshold)
    vote=sa if sa!=0 and sa==-sb else 0
    r.update(vote=vote,status='SUPPORTED' if vote else 'ABSTAIN',forward=f,reverse=b)
    return r

def tournament(ids,inc,rows,baseline):
    need(inc in ids and len(set(ids))==len(ids),'SC21_TOURNAMENT_IDS')
    need({(r['a'],r['b']) for r in rows}==set(itertools.combinations(sorted(ids),2)) and len(rows)==len(ids)*(len(ids)-1)//2,'SC21_PAIR_COVERAGE')
    wins={i:0 for i in ids};edges=set()
    for r in rows:
        i,j,v=r['a'],r['b'],r['vote'];need(v in (-1,0,1),'SC21_BAD_VOTE');wins[i]+=v;wins[j]-=v
        if v:edges.add((i,j) if v==1 else (j,i))
    # Record cycles, rather than silently imposing transitivity. Copeland score
    # is ordinal; the incumbent resolves ties, then original mathematical rank.
    cycles=sum(((i,j) in edges and (j,k) in edges and (k,i) in edges) or ((i,k) in edges and (k,j) in edges and (j,i) in edges) for i,j,k in itertools.combinations(ids,3))
    winner=max(ids,key=lambda i:(wins[i],i==inc,baseline[i],-i))
    return winner,dict(votes={str(i):v for i,v in wins.items()},cycles=cycles,abstentions=sum(r['vote']==0 for r in rows))

def choose(ids,inc,values,bias,person,mode,base,reader=None):
    rows=[pair(i,j,values[i],values[j],bias,person,mode,reader) for i,j in itertools.combinations(sorted(ids),2)]
    winner,detail=tournament(ids,inc,rows,base)
    return winner,dict(detail,pairs=rows,referenceCorrect=sum(r['vote']==r['expected'] for r in rows),referencePairs=len(rows))

def selected_scores(base,ids,winner):
    need(winner in ids and max(range(len(base)),key=base.__getitem__) in ids,'SC21_SCORE_ELIGIBILITY')
    out=list(base)
    if winner!=max(range(len(base)),key=base.__getitem__):out[winner]=max(base)+1.
    return out

def promote(w,p,d,i):
    keys=p['keys'];caps=w.initial_capitals[w.actor//6];allowed=d.get('securityEligible')
    need(i not in {c['index'] for c in p['deep']} and (allowed is None or i in allowed),'SC21_NOMINATION_ELIGIBILITY')
    req=dict(state=w.state,actor=w.actor,caps=caps,index=i,key=keys[i],keys=keys,stateHash=p['stateHash'],observationHash=p['observationHash'],relative=p['security'] is not None)
    res=subprocess.run(['node',str(HERE/'sc21_native_nomination.js')],input=json.dumps(req,allow_nan=False),encoding='utf-8',capture_output=True,timeout=900)
    need(res.returncode==0,'SC21_NATIVE_NOMINATION_REFUSED '+res.stderr[-2000:]);r=json.loads(res.stdout)
    need(r['stateHash']==p['stateHash'] and r['observationHash']==p['observationHash'] and r['candidate']['index']==i,'SC21_NOMINATION_DRIFT')
    deep=[c for c in p['deep'] if allowed is None or c['index'] in allowed]+[r['candidate']]
    eligible=[deep[k]['index'] for k in B.R.eligible_finalists(deep)]
    dd=dict(d,finalists=deep,deepMathScores=[c['score'] for c in deep],eligibleFinalists=eligible)
    trial=B.C.compose(dd,caps,w.spec['compositionControl'])
    rel={int(k):v for k,v in (d.get('plannerExperiment') or {}).get('relative',{}).items()}
    if p['security'] is not None:
        rel[i]=r['relative'];need(all(k in rel and math.isfinite(rel[k]) for k in eligible),'SC21_RELATIVE_MISSING')
        trial=dict(trial,values=[v+.4*rel[k] for k,v in zip(eligible,trial['values'])])
    scores=B.C.selection(dd,trial);need(max(range(len(scores)),key=scores.__getitem__) in eligible,'SC21_PROMOTION_SELECTION')
    # This is a distinct experimental planner; do not present SC20's old
    # ablation receipt as if it verified the enlarged candidate set.
    return dict(dd,scores=scores,trialComposition=trial,plannerExperiment=None),r

def specialist_inputs(w,p,d):
    """Current native traces mapped to the original GS03 two-checkpoint task.
    This is a transfer examination: same five faculties and prompt, current
    hypotheses and responsive policy, not a claim of historical domain parity.
    """
    ids=sorted({0,*d['eligibleFinalists']});keys=p['keys']
    req=dict(op='isolated',state=w.state,actor=w.actor,keys=keys,indices=ids,stateHash=p['stateHash'],observationHash=p['observationHash'])
    res=subprocess.run(['node',str(HERE/'sc21_native_nomination.js')],input=json.dumps(req,allow_nan=False),encoding='utf-8',capture_output=True,timeout=900)
    need(res.returncode==0,'SC21_ISOLATED_FORECAST_REFUSED '+res.stderr[-2000:]);r=json.loads(res.stdout)
    need(r['stateHash']==p['stateHash'] and r['observationHash']==p['observationHash'] and [x['index'] for x in r['rows']]==ids,'SC21_ISOLATED_DRIFT')
    by={c['index']:c for c in p['deep']};need(set(ids)<=set(by),'SC21_SPECIALIST_MISSING_DEEP')
    data={str(row['index']):{'forecasts':{'one':[{'vector':x} for x in row['vectors']], 'responsive':[{'vector':h['trace'][-1]['vector']} for h in by[row['index']]['paths']]}} for row in r['rows']}
    return dict(view={'weights':r['weights'],'horizon':4},candidates=data)


def specialist_choose(ids,inc,base,data,reader=None):
    from tools import nanojev_sc08b_gs03p2 as Q2
    by=data['candidates'];rows=[]
    for i in ids:
        prompt,truth=Q2.trajectory_prompt(data['view'],by[str(i)],by['0']);truth=float(truth)
        r=dict(index=i,reference=truth,prompt=prompt)
        if reader is not None:r['readout']=reader.historical(prompt)
        r['score']=r['reference'] if reader is None else float(r['readout']['raw'])
        need(math.isfinite(r['score']),'SC21_SPECIALIST_NONFINITE');rows.append(r)
    # Ordinal selection of the historical task output; no scalar blend.
    winner=max(rows,key=lambda r:(r['score'],r['index']==inc,base[r['index']],-r['index']))['index']
    exact=max(rows,key=lambda r:(r['reference'],r['index']==inc,base[r['index']],-r['index']))['index']
    return winner,dict(data=data,rows=rows,exactWinner=exact,winner=winner)


def planner_for(arm,people,replaced,reader):
    def planner(w,model):
        need(model is None,'SC21_NATIVE_MATH_ONLY');view=B.game(w.variant,'legal',state=w.state,actor=w.actor);keys=view['keys']
        if len(keys)==1:return view,dict(scores=[0.],eligibleFinalists=[0],legalKeys=keys,sc21Nomination=None)
        caps=w.initial_capitals[w.actor//6];p=P.forecast(w.state,w.actor,caps,w.spec['width'])
        need(p['keys']==keys and p['stateHash']==view['stateHash'],'SC21_ROOT_DRIFT');j=None
        if w.state['actors'][w.actor]['role']=='military' and p['security'] is not None:
            g=C.Game()
            try:j=g.call('plan',state=w.state,actor=w.actor,mode='synthesis',bound=12)
            finally:g.close()
        d=X.ablate(p,j,keys,caps,w.spec,'relative');d['sc21Nomination']=None
        if arm in SPECIAL and len(d['eligibleFinalists'])>1:d['sc21Specialist']=specialist_inputs(w,p,d)
        if arm not in NOMINATE:return view,d
        allowed=d.get('securityEligible');existing={c['index'] for c in p['deep']}
        # Fixed budget and deterministic pool, no use of hidden future outcomes.
        pool=sorted((i for i in range(len(keys)) if i not in existing and (allowed is None or i in allowed)),key=lambda i:(-p['short'][i],i))[:4]
        if not pool:return view,d
        person,bias,owner=condition(arm,people,replaced,w.actor)
        shallow={i:[[round(float(v)*1000) for v in h] for h in p['unassisted'][i]] for i in pool}
        idx,detail=choose(pool,pool[0],shallow,bias,person,'trajectory',p['short'],reader if arm=='nominate-wide' else None)
        original=max(range(len(d['scores'])),key=d['scores'].__getitem__)
        expanded,receipt=promote(w,p,d,idx)
        expanded['sc21Nomination']=dict(detail,pool=pool,shallow=shallow,nominee=idx,originalWinner=original,originalEligible=d['eligibleFinalists'],originalDeep=sorted(existing),nominationBaseline={str(i):p['short'][i] for i in pool},promoted=receipt['candidate'],relative=receipt['relative'],resultEligible=expanded['eligibleFinalists'],resultWinner=max(range(len(expanded['scores'])),key=expanded['scores'].__getitem__))
        return view,expanded
    return planner

def scorer_for(arm,people,replaced,reader=None):
    def scorer(d,caps,actor):
        ids,inc,rows=frontier(d,caps);base=d['scores'];person,bias,owner=condition(arm,people,replaced,actor)
        detail=dict(arm=arm,frontier=list(rows.values()),bias=bias,biasId=A.digest(bias),biasOwner=owner,affixId=person['affixId'],nomination=d.get('sc21Nomination'),incumbent=inc,winner=inc,pairs=[],cycles=0,referencePairs=0,referenceCorrect=0,abstentions=0)
        if arm in NOMINATE:
            n=detail['nomination'];calls=2*len(n['pairs']) if n and arm=='nominate-wide' else 0
            return list(base),detail,calls
        if arm=='math' or len(ids)==1:return list(base),detail,0
        if arm in SPECIAL:
            active=reader if arm=='specialist-lora' else None
            need(arm!='specialist-lora' or active is not None,'SC21_SPECIALIST_READER_REQUIRED')
            winner,special=specialist_choose(ids,inc,base,d['sc21Specialist'],active);detail.update(winner=winner,specialist=special)
            return selected_scores(base,ids,winner),detail,len(special['rows']) if active else 0
        mode='trajectory' if arm.startswith('trajectory-') else 'preference'
        vals={i:trajectory_panel(r['forecast'],bias) if mode=='trajectory' else r['forecast'] for i,r in rows.items()}
        active=reader if arm in NEURAL else None
        need(arm not in NEURAL or active is not None,'SC21_READER_REQUIRED')
        winner,decision=choose(ids,inc,vals,bias,person,mode,base,active)
        detail.update(decision,winner=winner)
        return selected_scores(base,ids,winner),detail,2*len(decision['pairs']) if active else 0
    return scorer

def verify(folder):
    counts=dict(pairs=0,correct=0,neuralPairs=0,neuralCorrect=0,abstentions=0,cycles=0,changed=0,nominations=0,nominatedSelected=0,modelCalls=0,specialistDecisions=0,specialistAgreements=0,specialistCalls=0)
    for line in (folder/'records.jsonl').read_text(encoding='utf-8').splitlines():
        r=json.loads(line);d=r.get('detail') or {};e=d.get('experimental')
        if e is None:continue
        base=d['mathScores'];ids=d['eligible'];inc=e['incumbent'];need(inc==max(range(len(base)),key=base.__getitem__),'SC21_INCUMBENT_RECEIPT');need(e['biasId']==A.digest(e['bias']),'SC21_BIAS_RECEIPT');need(d['securityEligible'] is None or set(ids)<=set(d['securityEligible']),'SC21_SECURITY_RECEIPT')
        by={x['index']:x['forecast'] for x in e['frontier']};pairs=e['pairs'];n=e['nomination'];winner=inc
        def check_pairs(rows,values,mode):
            for row in rows:
                a,b=values[row['a']],values[row['b']];truth=M.difference(a,b,e['bias']) if mode=='preference' else trajectory_fraction(a,b)-Q(1,2)
                need(Q(row['reference'])==truth and row['expected']==sign(truth),'SC21_REFERENCE_RECEIPT');counts['pairs']+=1;counts['correct']+=row['vote']==sign(truth)
                if 'forward' in row:
                    for k in ('forward','reverse'):
                        rec=row[k];need(rec['activationHash']==A.digest(rec['activation']),'SC21_ACTIVATION_RECEIPT')
                    t=0 if mode=='preference' else .5;f=sign(row['forward']['raw']-t);rev=sign(row['reverse']['raw']-t);need(row['vote']==(f if f and f==-rev else 0),'SC21_VOTE_RECEIPT');counts['neuralPairs']+=1;counts['neuralCorrect']+=row['vote']==sign(truth);counts['modelCalls']+=2;counts['abstentions']+=row['status']=='ABSTAIN'
                else:need(row['vote']==sign(truth),'SC21_MATH_VOTE_RECEIPT')
        if pairs:
            mode=pairs[0]['mode'];values={i:trajectory_panel(x,e['bias']) if mode=='trajectory' else x for i,x in by.items()};check_pairs(pairs,values,mode);winner,t=tournament(ids,inc,pairs,base);need(t['cycles']==e['cycles'],'SC21_CYCLE_RECEIPT');counts['cycles']+=t['cycles']
        if n:
            pool=n['pool'];values={int(i):v for i,v in n['shallow'].items()};check_pairs(n['pairs'],values,'trajectory')
            baseline={int(i):v for i,v in n['nominationBaseline'].items()};nom,t=tournament(pool,pool[0],n['pairs'],baseline)
            need(nom==n['nominee'] and n['nominee'] not in n['originalDeep'] and n['promoted']['index']==nom and n['resultWinner']==inc and n['resultEligible']==ids,'SC21_NOMINATION_RECEIPT')
            need(d['securityEligible'] is None or set(pool)<=set(d['securityEligible']),'SC21_NOMINATION_SECURITY_RECEIPT');counts['nominations']+=1;counts['nominatedSelected']+=inc==nom
        sp=e.get('specialist')
        if sp:
            _,exact=specialist_choose(ids,inc,base,sp['data']);need([r['index'] for r in sp['rows']]==ids and sp['exactWinner']==exact['winner'],'SC21_SPECIALIST_REFERENCE')
            for row,ref in zip(sp['rows'],exact['rows']):
                need(row['reference']==ref['reference'] and row['prompt']==ref['prompt'],'SC21_SPECIALIST_PROMPT')
                if 'readout' in row:
                    rec=row['readout'];need(rec['prompt']==ref['prompt'] and rec['activationHash']==A.digest(rec['activation']) and rec['raw']==row['score'],'SC21_SPECIALIST_CAPTURE');counts['modelCalls']+=1;counts['specialistCalls']+=1
                else:need(row['score']==row['reference'],'SC21_SPECIALIST_MATH_SCORE')
            winner=max(sp['rows'],key=lambda r:(r['score'],r['index']==inc,base[r['index']],-r['index']))['index'];need(winner==sp['winner'],'SC21_SPECIALIST_WINNER');counts['specialistDecisions']+=1;counts['specialistAgreements']+=winner==sp['exactWinner']
        need(winner==e['winner'] and selected_scores(base,ids,winner)==r['scores'] and r['keys'][winner]==r['key'],'SC21_SELECTION_RECEIPT');counts['changed']+=winner!=inc
    return counts

def matched_comparisons(reports):
    match={'wide':'reference','wide-swapped':'reference-swapped','wide-replaced':'reference-replaced','trajectory-wide':'trajectory-math','nominate-wide':'nominate-math','specialist-lora':'specialist-math'}
    by={(r['scenario'],r['seed'],r['policy']):r for r in reports};out=[]
    for r in reports:
        ref=match.get(r['policy']);b=by.get((r['scenario'],r['seed'],ref))
        if b is None:continue
        fields=('population','territory','fleet','effectiveCapacity','credits','inventory','legitimacy','unrest')
        out.append(dict(scenario=r['scenario'],seed=r['seed'],policy=r['policy'],reference=ref,delta={f:r['final'][f]-b['final'][f] for f in fields},capitalLossCheckpointDelta=r['capitalLossCheckpoints']-b['capitalLossCheckpoints'],referenceContinuousCapital=b['continuousCapital'],continuousCapital=r['continuousCapital']))
    return out


def run(root,seeds,scenarios,arms,turns,reader=None,*,backend='math'):
    need('math' in arms and (not set(arms)&NEURAL or reader is not None),'SC21_REQUIRED_CONTROL_OR_READER')
    root.mkdir(parents=True,exist_ok=False)
    sources=P.source_hashes()|X.source_hashes()|{p.name:B.S.sha(p) for p in (Path(__file__),HERE/'sc21_native_nomination.js',HERE/'sc21_lora_trajectory.py',Path(C.__file__),Path(H.__file__),Path(S.__file__),Path(M.__file__),Path(A.__file__))}
    B.S.write(root/'plan.json',dict(schema='sc21.ordinal.v1',backend=backend,seeds=seeds,scenarios=scenarios,arms=arms,turns=turns,width=4,sourceSHA256=sources,law=B.S.law_hashes(),identity=None if reader is None else reader.identity,nominationPool=4,extraForecasts=1,productionAdmitted=False))
    reports=[]
    for base in seeds:
        people,replaced=profile_set(base);B.S.write(root/f'individuals-{base}.json',dict(original=people,replaced=replaced))
        for scenario in scenarios:
            seed=base+C.SCENARIOS.index(scenario)
            for arm in arms:
                folder=root/f'{scenario}-{seed}-{arm}';before=0 if reader is None else reader.calls
                result=C.campaign(folder,scenario,seed,turns,4,arm,planner=planner_for(arm,people,replaced,reader),scorer=scorer_for(arm,people,replaced,reader))
                audit=verify(folder);need(audit['modelCalls']==result['modelCalls'] and (reader is None or reader.calls-before==result['modelCalls']),'SC21_CALL_ACCOUNTING')
                summary={k:v for k,v in result.items() if k not in ('ticks','finalState')};summary.update(audit);reports.append(summary)
                B.S.write(root/'summary.json',dict(status='IN_PROGRESS',backend=backend,reports=reports,comparisons=C.comparisons(reports),matchedNeural=matched_comparisons(reports),productionAdmitted=False))
    out=dict(status='COMPLETE',backend=backend,reports=reports,comparisons=C.comparisons(reports),matchedNeural=matched_comparisons(reports),productionAdmitted=False);B.S.write(root/'summary.json',out);return out

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seeds',type=int,nargs='+',default=[62027170]);p.add_argument('--scenarios',nargs='+',choices=C.SCENARIOS,default=list(C.SCENARIOS));p.add_argument('--arms',nargs='+',choices=ARMS,default=['math','reference','trajectory-math','nominate-math']);p.add_argument('--turns',type=int,default=8);p.add_argument('--ai16-plan',type=Path);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--gs03-lineage',type=Path,nargs=8,metavar=('P5','P4','P3','P2','P1','SCREEN','PARENT','GS03'));a=p.parse_args(argv)
    if 'math' not in a.arms or not 1<=a.turns<=30 or a.threads<1 or any(len(set(v))!=len(v) for v in (a.seeds,a.scenarios,a.arms)):p.error('Invalid matched design')
    if set(a.arms)&NEURAL:
        if not a.ai16_plan or not a.ai16_plan.is_file():p.error('Frozen Wide requires existing --ai16-plan; no fallback')
        for n,ref in [('wide','reference'),('wide-swapped','reference-swapped'),('wide-replaced','reference-replaced'),('trajectory-wide','trajectory-math'),('nominate-wide','nominate-math'),('specialist-lora','specialist-math')]:
            if n in a.arms and ref not in a.arms:p.error(f'{n} requires matched {ref}')
        if 'specialist-lora' in a.arms and (not a.gs03_lineage or not all(x.is_dir() for x in a.gs03_lineage)):p.error('Historical specialist requires --gs03-lineage P5 P4 P3 P2 P1 SCREEN PARENT GS03')
        from tools.nanojev_sc08b_competitive import native_head
        ctx,_=native_head(a)
        with ctx as h:
            specialist=None
            if 'specialist-lora' in a.arms:
                from tools.sc21_lora_trajectory import HistoricalTrajectory
                specialist=HistoricalTrajectory(h,a.gs03_lineage)
            run(a.root,a.seeds,a.scenarios,a.arms,a.turns,WideReader(h,specialist),backend='frozen-wide'+('+historical-trajectory' if specialist else ''))
    else:run(a.root,a.seeds,a.scenarios,a.arms,a.turns)
    return 0
if __name__=='__main__':raise SystemExit(main())
