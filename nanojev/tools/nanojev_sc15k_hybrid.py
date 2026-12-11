"""SC15K: opt-in matched hybrid campaign; eight-tick math, frozen four-tick Wide.
No retraining, no game-law or scoring-weight edits. Replay uses saved readouts.
"""
from __future__ import annotations
import argparse, copy, json, subprocess, time, traceback
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import numpy as np
from tools import nanojev_sc15h_acceptance as H
from tools import nanojev_sc08b_composition_diagnostic as Q
from tools import nanojev_sc08b_transform_trade as R
from tools.nanojev_sc08_set1_honest_smoke import lock
A,S,RP,X=H.A,H.S,H.RP,H.X
need,digest=H.need,H.digest
HERE=Path(__file__).resolve().parent
SCHEMA='sc15k.space-captain.hybrid.v1'
POLICY={'atomicTicks':4,'extendedTicks':8,'extendedFromTurn':7,'trigger':'valid multistage candidate','neuralTicks':4,'neuralWindow':'first four verified ticks; full-horizon math and dominance','shadowIntention':'optional; never selection authority'}
OLD_DOM=R.dominance_vector
OLD_FAC=Q.D.faculties
OLD_NEURAL=X.neural_receipt
OLD_BRIDGE=H.bridge
OLD_SOURCES=H.sources
OLD_INFER=H.infer
OLD_VERIFY=H.verify_score
OLD_INTENTION=H.intention
OLD_SHADOW=H.shadow

def ticks(row):
    lengths={len(h['trace'])-1 for h in row['paths']}
    need(len(row['paths'])==2 and len(lengths)==1 and next(iter(lengths)) in (4,8) and all(len(h['vectors'])==len(h['trace'])-1 for h in row['paths']),'HORIZON_SHAPE')
    return next(iter(lengths))

def dominance(row):
    # Same per-tick dominance vector, in the same hypothesis/tick order.
    if ticks(row)==4:return OLD_DOM(row)
    out=[]
    for h in row['paths']:
        for v,m in zip(h['vectors'],h['trace'][1:]):
            z=OLD_DOM({'paths':[{'trace':[h['trace'][0]]+[m]*4,'vectors':[v]*4}]})
            need(len(z)%4==0,'DOMINANCE_SHAPE');out+=z[:len(z)//4]
    return out

def faculties(h,ids):
    if len(h['trace'])==5:return OLD_FAC(h,ids)
    need(len(h['trace'])==9,'FACULTY_HORIZON')
    return np.asarray([OLD_FAC({'trace':[h['trace'][0]]+[m]*4},ids)[0] for m in h['trace'][1:]])

def neural_view(d):
    """Only the neural input is projected to the qualified four-tick prefix.
    Raw scores and full-horizon eligible indices stay unchanged. Never mix
    four-tick and eight-tick mathematical candidates.
    """
    hs={ticks(f) for f in d['finalists']};need(len(hs)==1,'MIXED_HORIZON')
    horizon=next(iter(hs))
    if horizon==4:return d,4
    def prefix(p):
        return dict(p,trace=p['trace'][:5],vectors=p['vectors'][:4],values=p['values'][:4],flows=p['flows'][:4])
    return dict(d,finalists=[dict(f,paths=[prefix(p) for p in f['paths']]) for f in d['finalists']]),horizon

def neural_receipt(d,caps,model,influence,neural_scoring='rank'):
    v,horizon=neural_view(d)
    result=OLD_NEURAL(v,caps,model,influence,neural_scoring)
    result['neuralWindow']={'mathTicks':horizon,'promptTicks':4,'scope':'unchanged four-tick Wide prefix; full-horizon eligibility and raw scores'}
    return result

def shadow(d,caps,model,influence,t):
    v,_=neural_view(d)
    return OLD_SHADOW(v,caps,model,influence,t)

def intention(record,d,review):
    t=OLD_INTENTION(record,d,review)
    if ticks(d['finalists'][0])==8:t['scope']=t['scope'].replace('four-tick','eight-tick')
    return t

def extend_bridge(op,state,**kw):
    r=OLD_BRIDGE(op,state,**kw)
    if op!='review' or state['t']+1<POLICY['extendedFromTurn'] or r['deterministic'] or not any(f['valid'] and len(f['keys'])>1 for f in r['forecasts']):return r
    p=r['atomicPlan'];fs=r['forecasts'];caps=kw['capitalIDs']
    math_spec={'mathOnly':True,'neuralInfluence':0.,'neuralScoring':'wait-relative','composition':'75-25','compositionControl':False}
    four=H.score_plan(p,fs,caps,math_spec,None)
    started=time.monotonic()
    q=subprocess.run(['node',str(HERE/'sc15j_horizon.js')],input=json.dumps(dict(state=state,actor=kw['actor'],capitalIDs=caps,atomicPlan=p,forecasts=fs),allow_nan=False),capture_output=True,encoding='utf-8',timeout=900)
    need(q.returncode==0,'SC15K_HORIZON_REFUSED '+q.stderr[-6000:]);x=json.loads(q.stdout)
    p['deep']=x['deep'];r['forecasts']=x['forecasts']
    need(all(ticks(f)==8 for f in p['deep']+ [f for f in r['forecasts'] if f['valid']]),'EXTENDED_FRONTIER_MIXED')
    r['horizonExperiment']={'ticks':8,'prefixChecks':x['prefixChecks'],'seconds':time.monotonic()-started,'fourWinner':winner(four),'fourTrial':four['trialComposition'],'fourMapping':four['mapping'],'fourKeys':four['legalKeys'],'scope':'four-tick math counterfactual; no extra model calls'}
    return r

def winner(d):return d['legalKeys'][max(range(len(d['scores'])),key=d['scores'].__getitem__)]

def comparison(d,spec):
    x=d.get('strategic',d)
    if 'finalists' not in x:return None
    math_scores=X.final_scores(x,x['trialComposition'],dict(spec,mathOnly=True))
    m=max(range(len(math_scores)),key=math_scores.__getitem__);n=max(range(len(x['scores'])),key=x['scores'].__getitem__)
    mapping=x.get('mapping',{})
    return {'mathWinner':x['legalKeys'][m],'hybridWinner':x['legalKeys'][n],'changed':m!=n,'mathUndertaking':mapping.get(str(m)),'hybridUndertaking':mapping.get(str(n)),'mathWinnerScore':math_scores[m],'hybridWinnerMathScore':math_scores[n],'hybridWinnerScore':x['scores'][n],'horizon':ticks(x['finalists'][0]),'neuralStatus':x['neuralStatus']}

def infer(w,model):
    v,d=OLD_INFER(w,model)
    d['hybridComparison']=comparison(d,w.spec)
    verify_score(d,v['keys'],w.initial_capitals[w.state['actors'][w.actor]['p']],w.spec)
    return v,d

def verify_score(d,keys,caps,spec):
    OLD_VERIFY(d,keys,caps,spec)
    need(d.get('hybridComparison')==comparison(d,spec),'HYBRID_COUNTERFACTUAL_DRIFT')
    x=d.get('strategic',d)
    if 'finalists' not in x:return
    v,h=neural_view(x)
    need(x['neuralWindow']['mathTicks']==h and x['neuralWindow']['promptTicks']==4,'NEURAL_WINDOW_DRIFT')
    if x['neuralStatus']=='APPLIED':
        expected=np.asarray([[OLD_FAC(p,caps) for p in f['paths']] for f in v['finalists']])
        need(expected.shape==(len(v['finalists']),2,4,7) and np.array_equal(expected,np.asarray(x['neural']['faculties'])),'NEURAL_PREFIX_DRIFT')
    ex=(d.get('bundleReview') or {}).get('horizonExperiment')
    need((h==8)==bool(ex),'HORIZON_RECEIPT_DRIFT')

def sources():return OLD_SOURCES()|{n:S.sha(HERE/n) for n in ('nanojev_sc15k_hybrid.py','sc15j_horizon.js')}

@contextmanager
def adapters():
    # Scoped adapter only; never modify the historical source files.
    with patch.object(R,'dominance_vector',dominance),patch.object(Q.D,'faculties',faculties),patch.object(X,'neural_receipt',neural_receipt),patch.object(H,'bridge',extend_bridge),patch.object(H,'intention',intention),patch.object(H,'shadow',shadow),patch.object(H,'verify_score',verify_score):
        yield

def summarize(w):
    out=H.summary(w);out['fleet']=sum(n['fleet'] for n in w.state['systems']);out['productiveCapacity']=sum(n['capacity'] for n in w.state['systems']);counts={'mathHybridChanges':0,'neuralPromotedUndertakings':0,'neuralDisplacedUndertakings':0,'extendedDecisions':0,'extendedForecastSeconds':0.,'fourTickPrefixChecks':0,'undertakingsSelectedByBoth':0,'neuralAppliedDecisions':0,'newMultistageAuthorizations':0,'neuralEnabledNewMultistage':0};decisions=[]
    for f in sorted(w.folder.glob('step-*.json')):
        d=RP.envelope(f,w.binding)['payload'].get('decision')
        if not d:continue
        x=d.get('hybridComparison');e=(d.get('bundleReview') or {}).get('horizonExperiment')
        if e:counts['extendedDecisions']+=1;counts['extendedForecastSeconds']+=e['seconds'];counts['fourTickPrefixChecks']+=e['prefixChecks']
        if not x:continue
        counts['mathHybridChanges']+=x['changed'];counts['neuralAppliedDecisions']+=x['neuralStatus']=='APPLIED';m=bool(x['mathUndertaking']);n=bool(x['hybridUndertaking']);counts['neuralPromotedUndertakings']+=n and not m;counts['neuralDisplacedUndertakings']+=m and not n;counts['undertakingsSelectedByBoth']+=m and n
        choice=x['hybridUndertaking'] or {};math_choice=x['mathUndertaking'] or {};new=choice.get('name')=='undertake' and len(choice.get('keys',[]))>1;math_new=math_choice.get('name')=='undertake' and len(math_choice.get('keys',[]))>1;counts['newMultistageAuthorizations']+=new;counts['neuralEnabledNewMultistage']+=new and not math_new
        if x['changed'] or n or m or e:decisions.append({'step':int(f.stem.split('-')[-1]),'actor':d['actor'],'turn':d['turn'],'selectedLegalOrder':d['selected'],**x})
    out['comparison']=counts;out['sameStateComparisons']=decisions;out['scope']='same-state math counterfactuals; not a matched hybrid-only campaign control';return out

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--base',type=Path,default=S.BASE);p.add_argument('--seed',type=int,default=62027018);p.add_argument('--turns',type=int,default=12);p.add_argument('--width',type=int,default=4);p.add_argument('--neural-influence',type=float,choices=(0.,5.),default=5.);p.add_argument('--shadow-intention',action='store_true');p.add_argument('--verify',action='store_true');a=p.parse_args(argv)
    root=a.root.resolve();base=a.base.resolve();need(2<=a.width<=12 and 1<=a.turns<=30 and -(2**31)<=a.seed<2**31,'SPEC_BOUNDS')
    for name in S.SOURCE_NAMES:
        src=(base/name).resolve();need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_OVERLAPS_SOURCE')
    with lock(root),adapters():
        try:
            if a.verify or (root/'plan.json').exists():
                plan=RP.envelope(root/'plan.json')['payload'];need(plan['schema']==SCHEMA and plan['runtimeSources']==sources() and plan['law']==S.law_hashes() and plan['runner']==S.sha(Path(__file__)) and plan['bridge']==S.sha(H.BRIDGE) and plan['spec']['horizonPolicy']==POLICY,'SOURCE_OR_LAW_DRIFT');pre=RP.envelope(root/'topology-preflight.json',digest(plan))['payload'];need(digest(pre)==plan['preflightDigest'] and pre['initialHash']==plan['preflightInitialHash'],'PREFLIGHT_DRIFT')
                if not a.verify:
                    expected=A.plan_for(a.seed,a.turns,base,a.neural_influence,a.width);need(plan['parent']==expected['parent'] and all(plan['spec'][k]==expected['spec'][k] for k in ('seed','turns','width','neuralInfluence')) and plan['spec']['shadowIntention']==a.shadow_intention,'RESUME_SPEC_OR_MODEL_DRIFT')
            else:
                need(not any(x.name!='execution.lock' for x in root.iterdir()),'OUTPUT_NOT_EMPTY');pre=A.game('current','preflight',seed=a.seed);need(pre['status']=='PASS' and len(pre['checks'])==A.ACTORS and pre['tick']==1,'PREFLIGHT_INCOMPLETE')
                plan=A.plan_for(a.seed,a.turns,base,a.neural_influence,a.width);plan.update(schema=SCHEMA,runner=S.sha(Path(__file__)),bridge=S.sha(H.BRIDGE),runtimeSources=sources(),preflightInitialHash=pre['initialHash'],preflightDigest=digest(pre));plan['spec'].update(plannerRevision='SC15K',shadowIntention=a.shadow_intention,horizonPolicy=POLICY);S.sealed(root/'topology-preflight.json',digest(plan),pre)
            A.validate_spec(plan['spec']);w=H.World(root,plan);started=time.monotonic()
            if not a.verify and not w.complete:
                if w.step:w.replay()
                factory=A.T.no_model if w.spec['mathOnly'] else S.frozen_model
                session=S.Session(w,'sim',base,model_factory=factory,scorer=infer);session.worker();need(w.complete and not session.error,session.error or 'INCOMPLETE')
            need(w.complete,'INCOMPLETE');out=summarize(w);out['invocationSecondsBeforeReplay']=time.monotonic()-started;out['replay']=w.replay();out['modelMode']='mathematics' if w.spec['mathOnly'] else 'frozen-Wide';S.write(root/'summary.json',out);print('SC15K',json.dumps({k:v for k,v in out.items() if k!='sameStateComparisons'}),flush=True)
        except Exception as e:
            if not (root/'failure.json').exists():S.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()})
            raise
    return 0
if __name__=='__main__':raise SystemExit(main())
