"""SC20B: matched native campaigns with explicit individual preferences.

Optional frozen Wide shadow evaluates the same exact reference; no learning or
neural decision authority here. The raw preference oracle remains independent.
"""
from __future__ import annotations
import argparse, json, math
from pathlib import Path
from fractions import Fraction as Q
from tools import nanojev_sc19e_campaign as C
from tools import space_captain_preferences as S
from tools import nanojev_sc19e_bias_math as M
from tools import nanojev_sc19e_bias_smoke as A

ARMS=('math','neutral','individual','swapped')

def profiles(seed):
    words=A.dictionary()
    return [S.individual(seed,actor,words) for actor in range(6)]

def scorer_for(arm,people,shadow=None):
    if arm not in ARMS:raise ValueError('UNKNOWN_ARM')
    def scorer(d,caps,actor):
        person=people[actor]; owner=people[(actor+1)%len(people)] if arm=='swapped' else person
        bias=S.NEUTRAL if arm in ('math','neutral') else owner['biasShard']
        scores,detail=S.score(d,caps,bias)
        detail.update(affixId=person['affixId'],biasOwner=owner['actor'] if arm not in ('math','neutral') else None,
                      biasId=A.digest(bias),mode=arm)
        if arm=='math':
            if scores!=d['scores']:raise ValueError('NEUTRAL_CONTROL_DRIFT')
        calls=0
        if shadow is not None and arm=='individual':
            # At most one non-wait eligible row per decision, fixed order,
            # no selection on truth or raw score, paired sign and strength probes.
            row=next((x for x in detail['rows'] if x['index']!=0),None)
            if row is not None:
                detail['shadow']=shadow(person,bias,row['forecast'],detail['referenceForecast'])
                calls=len(detail['shadow'])
        return scores,detail,calls
    return scorer

def threshold_prompt(a,b,bias,q):
    # Strict binary threshold of 8D, not the sign of D alone. No answer supplied.
    w=S.weights(bias); M.tensor(a);M.tensor(b)
    return ('Two equally weighted hypotheses, four checkpoints each, seven integer capability scores 0..1000. '
            'Faculty order: '+', '.join(M.FACULTIES)+'. Individual nonnegative integer weights: '+json.dumps(w)+'. '
            'Compute the sum of all weighted A scores minus the sum of all weighted B scores across both hypotheses and all four checkpoints. '
            'A: '+C.encoded(a)+'. B: '+C.encoded(b)+'. Is that signed difference strictly greater than '+str(q)+'? '
            'YES is +1; NO is -1. Numerical answer:')

class Shadow:
    def __init__(self,head):self.head=head;self.calls=0
    def __call__(self,person,bias,a,b):
        from tools import nanojev_ai15_native as N
        h=self.head;body=N.tok_ids(h.tok,' '.join(person['words']));out=[]
        # Fixed thresholds, selected before seeing reference results.
        for x,y in ((a,b),(b,a)):
            for q in (-800,0,800):
                p=threshold_prompt(x,y,bias,q)
                ids=N.native_ids(h.tok,p,body,0,special=True,max_length=h.max_length)
                self.calls+=1
                raw=float(h.predict({'id':f'sc20-{self.calls}','population':'game','prompt':p},body,0)['wide'])
                activation=[float(v) for v in h.last_activation]
                if not math.isfinite(raw) or not activation or not all(math.isfinite(v) for v in activation):raise ValueError('NONFINITE_WIDE')
                truth=8*M.difference(x,y,bias)
                out.append(dict(q=q,reverse=x is b,raw=raw,expected=1 if truth>q else -1,
                                inputHash=A.digest(ids),prompt=p,activation=activation,activationHash=A.digest(activation)))
        return out

def verify_preference_rows(folder):
    """Recompute every recorded exact mathematical offset and score independently."""
    count=changed=probes=correct=planner_changes=planner_promotions=0
    for line in (folder/'records.jsonl').read_text(encoding='utf-8').splitlines():
        r=json.loads(line);d=r.get('detail') or {}; e=d.get('experimental')
        pe=d.get('plannerExperiment')
        if pe is not None:
            if pe['composedScores']!=d['mathScores'] or pe['winner']!=r['key'] or not set(pe['eligible'])<=set(pe['securityEligible']):raise ValueError('PLANNER_EXPERIMENT_RECEIPT_DRIFT')
            planner_changes+=pe['winner']!=pe['sc18Winner'];planner_promotions+=len(pe['added'])
        if e is None:continue
        ref=e.get('referenceForecast');base=d['mathScores'];scores=base.copy()
        if e['biasId']!=A.digest(e['bias']):raise ValueError('SHARD_HASH_DRIFT')
        for row in e['rows']:
            i=row['index'];a=row['forecast'];bias=e['bias'];w=S.weights(bias)
            contrast=M.contrast(a,ref);raw=M.projected(contrast,w)
            center=M.projected(contrast,[1]*7)
            offset=S.MAX_OFFSET*(raw-Q(sum(w),7)*center)/42000
            if raw!=Q(row['rawDifference']) or offset!=Q(row['offset']) or abs(offset)>S.MAX_OFFSET or i not in d['eligible']:
                raise ValueError('REFERENCE_RECEIPT_DRIFT')
            scores[i]+=float(offset);count+=1
        if scores!=r['scores']:raise ValueError('PREFERENCE_SCORE_REPLAY_DRIFT')
        changed+=r['key']!=d['mathWinner']
        for p in e.get('shadow',[]):
            probes+=1;correct+=((p['raw']>0)-(p['raw']<0))==p['expected']
    return dict(referenceRows=count,changedDecisions=changed,shadowProbes=probes,shadowCorrect=correct,plannerChanges=planner_changes,plannerPromotions=planner_promotions)

def run(root,seeds,scenarios,arms,turns,width,shadow=None,extra_planners=None):
    root.mkdir(parents=True,exist_ok=False);extra_planners=extra_planners or {}
    sources=C.P.source_hashes()|{p.name:C.B.S.sha(p) for p in (Path(__file__),Path(C.__file__),Path(S.__file__),Path(M.__file__),Path(A.__file__))}
    if extra_planners:
        # Third tranche supplies its source identity, not a fabricated source hash.
        from tools import nanojev_sc20_closeout as X
        sources.update(X.source_hashes())
    C.B.S.write(root/'plan.json',dict(schema='sc20.matched.v1',seeds=seeds,scenarios=scenarios,arms=arms,turns=turns,width=width,sourceSHA256=sources,law=C.B.S.law_hashes(),neuralShadow=shadow is not None))
    if shadow is not None:C.B.S.write(root/'backbone.json',shadow.head.identity)
    reports=[]
    for base in seeds:
        people=profiles(base);C.B.S.write(root/f'individuals-{base}.json',people)
        for scenario in scenarios:
            seed=base+C.SCENARIOS.index(scenario)
            for arm in arms:
                folder=root/f'{scenario}-{seed}-{arm}';planner=extra_planners.get(arm)
                score=scorer_for(arm,people,shadow) if arm in ARMS else None
                result=C.campaign(folder,scenario,seed,turns,width,arm,planner=planner,scorer=score)
                summary={k:v for k,v in result.items() if k not in ('ticks','finalState')}
                summary.update(verify_preference_rows(folder));reports.append(summary)
                C.B.S.write(root/'summary.json',dict(status='IN_PROGRESS',reports=reports,comparisons=C.comparisons(reports)))
    result=dict(status='COMPLETE',reports=reports,comparisons=C.comparisons(reports))
    C.B.S.write(root/'summary.json',result);return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seeds',type=int,nargs='+',default=[62027160]);p.add_argument('--scenarios',choices=C.SCENARIOS,nargs='+',default=list(C.SCENARIOS));p.add_argument('--arms',choices=ARMS,nargs='+',default=list(ARMS));p.add_argument('--turns',type=int,default=8);p.add_argument('--width',type=int,default=4);p.add_argument('--ai16-plan',type=Path);p.add_argument('--device',choices=('cpu','cuda'),default='cuda');p.add_argument('--threads',type=int,default=4);a=p.parse_args(argv)
    if (not 1<=a.turns<=30 or not 2<=a.width<=12 or not 1<=a.threads or 'math' not in a.arms or
        any(len(set(x))!=len(x) for x in (a.seeds,a.scenarios,a.arms))):p.error('Invalid matched design')
    if a.ai16_plan:
        if not a.ai16_plan.is_file() or 'individual' not in a.arms:p.error('Shadow requires an existing AI16 plan and individual arm')
        from tools.nanojev_sc08b_competitive import native_head
        ctx,_=native_head(a)
        with ctx as h:run(a.root,a.seeds,a.scenarios,a.arms,a.turns,a.width,Shadow(h))
    else:run(a.root,a.seeds,a.scenarios,a.arms,a.turns,a.width)
    return 0
if __name__=='__main__':raise SystemExit(main())
