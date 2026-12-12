"""SC23D: one retained native Bayesian head, neutral control and civilization shims.
No training, replacement checkpoint, score bias, or inference fallback.
The only experimental personality intervention is an existing AI16 token address.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc23c_retained_bayes as C
from tools import nanojev_sc23c_live as L

D=C.D
AXES=('military','industry','territory')
# Optimism/pessimism about capability share, not objective weights or enemy intent.
# Every factor acts on the same native Bayesian family at a different call site.
ODDS=2.0
NEUTRAL=(0,0,0)
PROFILES={0:(-1,1,-1),1:(-1,-1,1),2:(1,-1,-1)}
DESIGNS={'neutral':NEUTRAL,**{f'{axis}:{s:+d}':tuple(s if j==i else 0 for j in range(3)) for i,axis in enumerate(AXES) for s in (-1,1)},**{'L8:'+''.join('+' if x==1 else '-' for x in levels):levels for levels in itertools.product((-1,1),repeat=3)}}
FIXTURE=Path(__file__).with_name('sc23d_verified_personality')/'report.json'
DELTA_TOL=.002
MIN_DIRECTION=.90
MAX_DELTA_MAE=.05
MAX_DELTA_ERROR=.10


def expected(op,level):
    C.need(level in (-1,0,1),'SHIM_LEVEL')
    # Same likelihoods; intended hypothetical change in prior odds. The actual
    # native question always retains the original neutral prior, not this value.
    prior=op['prior'];odds=ODDS**level
    return C.mock(dict(op,prior=prior*odds/(1-prior+prior*odds)))


def contextual(profile,engine):
    C.need(len(profile)==3 and all(x in (-1,0,1) for x in profile),'PERSONALITY_PROFILE')
    return lambda op,axis:engine(op,profile[axis])


def actor_engines(profiles,engine):
    return lambda actor:contextual(profiles[actor//6],engine)


def choose(d,data,profile,engine):
    return C.selection(d,data,contextual(profile,engine),contextual=True)[1]


def decision_inputs(p):
    return dict(scores=p['base'],eligibleFinalists=p['eligible'],securityEligible=p['securityEligible'],plannerExperiment={'relative':p['relative']})


def design_exam(positions,engine):
    """Paired design on sealed game positions, not 15 independent worlds.
    Raw head predictions are reused for identical (question,address) pairs.
    L8 is a full factorial for three factors at two levels. Single factors and
    neutral are additional controls. No claim of same-call token concatenation.
    """
    rows=[];counts=Counter()
    for p in positions:
        d=decision_inputs(p);base=choose(d,p['data'],NEUTRAL,engine);ref0=choose(d,p['data'],NEUTRAL,expected)
        for name,profile in DESIGNS.items():
            ref=choose(d,p['data'],profile,expected);actual=choose(d,p['data'],profile,engine)
            match=actual['winner']==ref['winner'];ref_change=ref['winner']!=ref0['winner'];change=actual['winner']!=base['winner']
            counts['positions']+=1;counts['exactWinner']+=match;counts['expectedChanges']+=ref_change;counts['actualChanges']+=change;counts['correctChanges']+=ref_change and change and match
            scores=[]
            for a,b,c,e in zip(actual['rows'],base['rows'],ref['rows'],ref0['rows']):
                C.need(a['index']==b['index']==c['index']==e['index'],'DESIGN_ROW_DRIFT')
                delta=a['used']-b['used'];target=c['used']-e['used'];informative=abs(target)>DELTA_TOL
                correct=(delta>DELTA_TOL)==(target>DELTA_TOL) and (delta< -DELTA_TOL)==(target< -DELTA_TOL)
                counts['informativeScoreDeltas']+=informative;counts['correctScoreDeltas']+=informative and correct
                counts['neutralScoreDeltas']+=not informative;counts['correctNeutralScoreDeltas']+=not informative and abs(delta)<=DELTA_TOL
                scores.append(dict(index=a['index'],neutral=b['used'],conditioned=a['used'],expectedNeutral=e['used'],expectedConditioned=c['used'],delta=delta,expectedDelta=target))
            rows.append(dict(actor=p['actor'],turn=p['turn'],design=name,profile=profile,neutral=base['winner'],expectedNeutral=ref0['winner'],expectedWinner=ref['winner'],selected=actual['winner'],scores=scores))
    passed=bool(counts['positions'] and counts['expectedChanges'] and counts['correctChanges']==counts['expectedChanges'] and counts['exactWinner']==counts['positions'] and counts['informativeScoreDeltas'] and counts['correctScoreDeltas']/counts['informativeScoreDeltas']>=MIN_DIRECTION)
    return dict(passGate=passed,counts=dict(counts),rows=rows)


def effect_exam(ops,level,neutral,conditioned):
    """Raw neural change, before any game math; invalid results are failures."""
    rows=[];counts=Counter();errors=[]
    for op in ops:
        b=neutral(op);y=conditioned(op);target=expected(op,level)-expected(op,0)
        good=C.valid(b) and C.valid(y);delta=y-b if good else None;err=abs(delta-target) if good else None
        informative=abs(target)>DELTA_TOL;correct=good and ((delta>DELTA_TOL)==(target>DELTA_TOL)) and ((delta< -DELTA_TOL)==(target< -DELTA_TOL))
        counts['n']+=1;counts['valid']+=good;counts['informative']+=informative;counts['correct']+=informative and correct;counts['neutral']+=not informative;counts['neutralCorrect']+=not informative and correct
        if good:errors.append(err)
        rows.append(dict(operands=op,neutral=b,conditioned=y,expectedNeutral=expected(op,0),expectedConditioned=expected(op,level),expectedDelta=target,delta=delta,error=err,valid=good,informative=informative,correct=correct))
    mae=sum(errors)/len(errors) if errors else None;maximum=max(errors) if errors else None;accuracy=counts['correct']/counts['informative'] if counts['informative'] else None
    passed=bool(counts['n'] and counts['informative'] and counts['valid']==counts['n'] and accuracy>=MIN_DIRECTION and mae<=MAX_DELTA_MAE and maximum<=MAX_DELTA_ERROR and counts['neutralCorrect']==counts['neutral'])
    return dict(passGate=passed,counts=dict(counts),directionAccuracy=accuracy,deltaMAE=mae,maxDeltaError=maximum,rows=rows)


def calibration_deck(excluded,make_case,n=16):
    # Fixed deterministic order, not selected using model outputs. Canonical
    # ratios exclude native holdout, training, and prior survey prompts.
    from random import Random
    rng=Random(62323071+154321);out=[];seen=set(excluded)
    for _ in range(5000):
        a,b=rng.randrange(7,97),rng.randrange(7,97)
        op=C.operands(a,b);p=C.mock(op)
        if not .15<=p<=.85:continue
        case=make_case(op);h=case['prompt_sha256']
        if h in seen:continue
        seen.add(h);out.append(op)
        if len(out)==n:return out
    raise ValueError('SC23D_CALIBRATION_COVERAGE')


def screen(ops,bank,predict):
    # Select *existing* token addresses, not fitted feature/score offsets.
    # Use only the independent calibration deck. Distinct positive/negative
    # addresses must both pass; no choosing based on held-out gameplay.
    assessments={};selection={}
    for level in (-1,1):
        tests={}
        for entry in bank[1:]:
            i=entry['index'];tests[i]=effect_exam(ops,level,lambda op:predict(op,0),lambda op:predict(op,i))
        assessments[str(level)]=tests
        qualified=[(i,x) for i,x in tests.items() if x['passGate']]
        if qualified:selection[level]=min(qualified,key=lambda x:(x[1]['deltaMAE'],-x[1]['directionAccuracy'],x[0]))[0]
    passed=len(selection)==2 and selection[-1]!=selection[1]
    return dict(passGate=passed,selection=selection,assessments=assessments)


class Native:
    def __init__(self,adapter,e,root,historical):
        self.adapter=adapter;self.e=e;self.root=root;self.historical=historical;self.cache={};self.calls=0;self.hits=0;self.phase='neutral'
    def case(self,op):
        case=D.make_case(C.FAMILY,op,{'scope':'SC23D equal-urn capability share; unchanged neutral native prompt'},policy=self.e.policy)
        L.check_prompt(case['prompt'],op);C.need(abs(float(case['expected'])-C.mock(op))<1e-12,'NATIVE_ORACLE_PARITY');return case
    def predict(self,op,address):
        from tools import nanojev_ai15 as A
        k=(C.opkey(op),address)
        if k in self.cache:self.hits+=1;return self.cache[k]
        case=self.case(op);C.need(case['prompt_sha256'] not in self.historical,'HISTORICAL_PROMPT_OVERLAP')
        entry=self.e.bank[address];C.need(entry['index']==address,'BANK_ADDRESS_DRIFT')
        public=A.public(case);C.need('expected' not in public and 'operands' not in public,'TEACHER_LEAK')
        self.calls+=1
        try:
            y=float(self.adapter.predict(public,entry['ids'],entry['side'])['wide']);y=y if math.isfinite(y) else None
        except ValueError as ex:
            # A native nonfinite result is evidence, not a reason to substitute.
            if 'NONFINITE_NATIVE_OUTPUT' not in str(ex):raise
            y=None
        self.cache[k]=y
        record=dict(phase=self.phase,modelCall=self.calls,operands=op,prompt=case['prompt'],promptSHA256=case['prompt_sha256'],addressIndex=address,addressSHA256=entry['address'],side=entry['side'],tokenCount=len(entry['ids']),prediction=y,valid=C.valid(y))
        with (self.root/'native-predictions.jsonl').open('a',encoding='utf-8') as f:f.write(C.C.encoded(record)+'\n')
        if self.calls%32==0:print('SC23D NATIVE',self.phase,'calls',self.calls,flush=True)
        return y


def compare_observer(root,profiles,engine,selected_addresses=None):
    counts=Counter();byciv={str(i):Counter() for i in profiles};records=[]
    def observe(turn,actor,d,data,actual):
        civ=actor//6;profile=profiles[civ];baseline=choose(d,data,NEUTRAL,engine);ref=choose(d,data,profile,expected);ref0=choose(d,data,NEUTRAL,expected)
        deltas=[]
        for a,b,c,e in zip(actual['rows'],baseline['rows'],ref['rows'],ref0['rows']):
            C.need(a['index']==b['index']==c['index']==e['index'],'CAMPAIGN_ROW_DRIFT')
            delta=a['used']-b['used'];target=c['used']-e['used'];queries=[]
            for q in a['queries']:
                axis=q['axis'];op=q['operands'];level=profile[axis];neutral=engine(op,0)
                C.need(C.valid(neutral),'INVALID_NEUTRAL_COUNTERFACTUAL');queries.append(dict(axis=AXES[axis],level=level,addressIndex=selected_addresses[level] if selected_addresses is not None else None,operands=op,neutral=neutral,conditioned=q['prediction'],delta=q['prediction']-neutral,expectedDelta=expected(op,level)-expected(op,0)))
            deltas.append(dict(index=a['index'],neutral=b['used'],conditioned=a['used'],expectedDelta=target,delta=delta,neutralScore=b['value'],conditionedScore=a['value'],queries=queries))
        changed=actual['winner']!=baseline['winner'];want=ref['winner']!=ref0['winner'];correct=actual['winner']==ref['winner'];r=dict(turn=turn,actor=actor,civilization=civ,profile=profile,neutralWinner=baseline['winner'],conditionedWinner=actual['winner'],expectedNeutralWinner=ref0['winner'],expectedConditionedWinner=ref['winner'],changed=changed,expectedChange=want,correct=correct,rows=deltas)
        for x in (counts,byciv[str(civ)]):
            x['positions']+=1;x['actualChanges']+=changed;x['expectedChanges']+=want;x['exactWinner']+=correct;x['correctChanges']+=changed and want and correct;x['changedRawPredictions']+=sum(abs(q['delta'])>DELTA_TOL for z in deltas for q in z['queries'])
        records.append(r)
        with (root/'shim-decisions.jsonl').open('a',encoding='utf-8') as f:f.write(C.C.encoded(r)+'\n')
    return observe,counts,byciv


def personality_play(root,control,engine,addresses=None):
    root.mkdir(parents=True,exist_ok=False);observe,counts,byciv=compare_observer(root,PROFILES,engine,addresses)
    r=C.play(root/'game',control['seed'],control['turns'],audit=False,scenario=control['scenario'],engine_for_actor=actor_engines(PROFILES,engine),decision_observer=observe)
    result=dict(game={k:v for k,v in r.items() if k!='positions'},influence=dict(counts),byCivilization={k:dict(v) for k,v in byciv.items()},profiles=PROFILES,changedWorld=r['finalStateHash']!=control['finalStateHash'])
    result['passGate']=bool(counts['positions'] and all(byciv[str(i)]['positions'] and byciv[str(i)]['changedRawPredictions'] for i in PROFILES) and counts['actualChanges'] and counts['correctChanges']==counts['expectedChanges']==counts['actualChanges'] and counts['exactWinner']==counts['positions'] and result['changedWorld'] and all(not v['capitalLossCheckpoints'] for v in r['byCivilization'].values()))
    D.save(root/'report.json',result);return result


def fixture_identity():return {'sources':C.sources(),'personalitySourceSHA256':D.sha(__file__),'neutralReportSHA256':D.sha(L.FIXTURE),'law':C.C.B.S.law_hashes()}


def mock_run(root):
    control=D.read(L.FIXTURE);root.mkdir(parents=True,exist_ok=False)
    g=design_exam(control['positions'],expected);D.save(root/'design.json',g);C.need(g['passGate'],'PERSONALITY_DESIGN_MOCK')
    r=personality_play(root/'personality',control,expected);C.need(r['passGate'],'PERSONALITY_GAME_MOCK')
    result=dict(status='MOCK_PASS',**fixture_identity(),modelCalls=0,design={k:v for k,v in g.items() if k!='rows'},personality=r)
    D.save(root/'report.json',result);print('SC23D MOCK',json.dumps(result['personality']['influence']),flush=True);return result


def run_live(a):
    control,run,n=L.prepare(a);mock=D.read(FIXTURE);C.need(mock['status']=='MOCK_PASS' and all(mock[k]==v for k,v in fixture_identity().items()),'PERSONALITY_MOCK_RECEIPT_DRIFT')
    C.need(mock['design']['passGate'] and mock['personality']['passGate'],'PERSONALITY_MOCK_GATE')
    a.root.mkdir(parents=True,exist_ok=False);a.gamer_run=run;e=D.Evidence(a.evidence_dir)
    old={x['prompt_sha256'] for x in e.plan['survey']+e.plan['confirmation']}
    with (run/'certified_pairs.jsonl').open(encoding='utf-8-sig') as f:old.update(hashlib.sha256(json.loads(l)['prompt_08'].encode()).hexdigest() for l in f if l.strip())
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    from tools import nanojev_ai15_native as N
    out=dict(status='STARTED',productionAdmitted=False,trainingSteps=0,profiles=PROFILES,axes=AXES,oddsMultiplier=ODDS,neutralReceiptSHA256=D.sha(L.FIXTURE),personalityReceiptSHA256=D.sha(FIXTURE),independentPromptCount=n)
    def persist(status):
        out.update(status=status,modelCalls=native.calls,cacheHits=native.hits);D.save(a.root/'summary.json',out);print('SC23D',status,'calls',native.calls,flush=True)
    with N.open_wide(a,e.plan) as adapter:
        D.lineage(adapter.identity,e.report['head_identities']['wide']);C.need(D.route(C.FAMILY,shadow=True,policy=e.policy)['method']=='baseline','FACULTY_ROUTE');out['modelIdentity']=adapter.identity
        native=Native(adapter,e,a.root,old);ops=C.deck(control['positions']);heldout={native.case(o)['prompt_sha256'] for o in ops};cal=calibration_deck(old|heldout,native.case)
        D.save(a.root/'plan.json',dict(**out,calibration=cal,heldout=ops,bank=[{k:v for k,v in x.items() if k!='ids'} for x in e.bank],designs=DESIGNS,**fixture_identity()))
        try:
            g=C.gates(control['positions'],lambda op:native.predict(op,0));D.save(a.root/'neutral-gates.json',g);out['neutralGate']={k:v for k,v in g.items() if k!='rows'}
            if not g['passGate']:persist('NEUTRAL_GATE_FAILED');return out
            native.phase='calibration';s=screen(cal,e.bank,native.predict);D.save(a.root/'shim-calibration.json',s)
            if not s['passGate']:out['calibrationPass']=False;persist('SHIM_CALIBRATION_FAILED');return out
            addresses={0:0,**s['selection']};out['addresses']=addresses;D.save(a.root/'frozen-shims.json',dict(addresses=addresses,profiles=PROFILES,entries={str(level):e.bank[i] for level,i in addresses.items()},calibrationPromptSHA256=[native.case(o)['prompt_sha256'] for o in cal],heldoutPromptSHA256=sorted(heldout)))
            native.phase='heldout';engine=lambda op,level:native.predict(op,addresses[level]);effects={str(level):effect_exam(ops,level,lambda op:engine(op,0),lambda op:engine(op,level)) for level in (-1,1)};D.save(a.root/'shim-heldout.json',effects);out['shimHeldout']={k:{x:y for x,y in v.items() if x!='rows'} for k,v in effects.items()}
            if not all(v['passGate'] for v in effects.values()):persist('SHIM_DIRECTION_GATE_FAILED');return out
            designs=design_exam(control['positions'],engine);D.save(a.root/'shim-design.json',designs);out['designGate']={k:v for k,v in designs.items() if k!='rows'}
            if not designs['passGate']:persist('SHIM_COMPOSITION_GATE_FAILED');return out
            native.phase='neutral-game';r=C.play(a.root/'neutral-game',control['seed'],control['turns'],lambda op:engine(op,0),audit=False,scenario=control['scenario']);out['neutralGame']={k:v for k,v in r.items() if k!='positions'};out['neutralGameplayParity']=r['finalStateHash']==control['finalStateHash'] and r['final']==control['final'] and not r['counts']['overrides']
            if not out['neutralGameplayParity']:persist('NEUTRAL_GAMEPLAY_FAILED');return out
            native.phase='personality-game';p=personality_play(a.root/'personality-game',control,engine,addresses);out['personalityGame']=p;out['matchedPersonalityMock']=p['game']['finalStateHash']==mock['personality']['game']['finalStateHash'] and p['game']['final']==mock['personality']['game']['final'];persist('COMPLETE' if p['passGate'] and out['matchedPersonalityMock'] else 'PERSONALITY_GAMEPLAY_FAILED');return out
        except Exception as ex:
            out['error']=str(ex);persist('EXECUTION_FAILED');raise


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--evidence-dir',type=Path);p.add_argument('--gamer-run',type=Path);p.add_argument('--mock-only',action='store_true');a=p.parse_args();C.need(not a.root.exists(),'OUTPUT_EXISTS')
    if a.mock_only:mock_run(a.root)
    else:run_live(a)
if __name__=='__main__':main()
