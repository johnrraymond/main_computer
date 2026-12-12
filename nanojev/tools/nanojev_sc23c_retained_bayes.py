"""Exact SC20C relative-power substitution using retained SC16D Bayesian faculty.
Research only. No new weights, fitting, generic Wide judgment or fallback.
"""
from __future__ import annotations
import argparse, json, math, os, subprocess
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc22_probability as S
from tools import nanojev_sc16d_faculty as D
C=S.C
BRIDGE=Path(__file__).with_name('sc23c_relative_operands.js')
FAMILY='bayes_posterior'

def need(ok,msg):
    if not ok:raise ValueError('SC23C_'+msg)

def operands(a,b):
    # Select either source urn with equal probability. Common capacity and
    # actual capability counts define likelihoods. This is NOT enemy intent.
    need(all(type(x) in (int,float) and math.isfinite(x) and x>=0 for x in (a,b)),'CAPABILITY_DOMAIN')
    x,y=round(a*5),round(b*5);need(abs(a*5-x)<1e-8 and abs(b*5-y)<1e-8,'CAPABILITY_LATTICE')
    if not (x or y):return None
    g=math.gcd(x,y);x//=g;y//=g
    k=10**len(str(max(x,y)))
    return dict(prior=.5,l_true=x/k,l_false=y/k)

def mock(op):
    p=op['prior'];a=op['l_true'];b=op['l_false'];return p*a/(p*a+(1-p)*b)

def valid(v):return type(v) in (int,float) and math.isfinite(v) and 0<=v<=1

def opkey(op):return json.dumps(op,sort_keys=True,separators=(',',':'),allow_nan=False)

def relative(paths,engine,queries=None,*,contextual=False):
    if not paths:return 0.
    need(len(paths)==2 and all(len(p)==5 for p in paths),'PATH_SHAPE')
    def point(t):
        own=t['own'];rivals=t['rivals'];need(len(own)==3 and rivals and all(len(r)==3 for r in rivals),'POINT_SHAPE');values=[]
        for rival in rivals:
            terms=[]
            for axis,(a,b) in enumerate(zip(own,rival)):
                op=operands(a,b);v=.5 if op is None else (engine(op,axis) if contextual else engine(op));need(valid(v),'INVALID_POSTERIOR');terms.append(v)
                if queries is not None and op is not None:queries.append(dict(operands=op,axis=axis,prediction=v) if contextual else op)
            values.append(math.exp(sum(math.log(v+.05) for v in terms)/3)-.05)
        return min(values)
    vals=[]
    for p in paths:
        z=[point(t) for t in p];vals.append(.5*(z[-1]+sum(z[1:])/4)-z[0])
    return .25*sum(vals)+.5*min(vals)

def attach(w,view,d):
    ids=d.get('eligibleFinalists',[0]);rel=(d.get('plannerExperiment') or {}).get('relative',{})
    if len(ids)<2 or not rel:return None
    need(w.state['actors'][w.actor]['role']=='military','MILITARY_ONLY');candidates={c['index']:c for c in d['finalists']}
    q=dict(state=w.state,actor=w.actor,stateHash=view['stateHash'],observationHash=d['observationHash'],keys=view['keys'],rows=[candidates[i] for i in ids])
    r=subprocess.run(['node',str(BRIDGE)],input=json.dumps(q,allow_nan=False),encoding='utf-8',capture_output=True,timeout=900)
    need(r.returncode==0,'TRACE_REFUSED:'+r.stderr[-2000:]);data=json.loads(r.stdout);need(data['stateHash']==q['stateHash'] and data['observationHash']==q['observationHash'] and [z['index'] for z in data['rows']]==ids,'TRACE_DRIFT');return data

def selection(d,data,engine,audit=False,*,contextual=False):
    base=list(d['scores']);inc=max(range(len(base)),key=base.__getitem__);ids=d.get('eligibleFinalists',[0]);need(inc in ids and (d.get('securityEligible') is None or set(ids)<=set(d['securityEligible'])),'SECURITY')
    if data is None:return base,dict(winner=inc,rows=[],calls=0)
    need([r['index'] for r in data['rows']]==ids,'ELIGIBILITY_DRIFT')
    rel={int(k):v for k,v in d['plannerExperiment']['relative'].items()};rows=[]
    for z in data['rows']:
        i=z['index'];qs=[];r=relative(z['paths'],engine,qs,contextual=contextual)
        if audit:need(abs(r-rel[i])<1e-10,'RELATIVE_NATIVE_PARITY')
        # Only this component changes. The native incumbent is a tie-breaker.
        val=base[i]-.4*rel[i]+.4*r
        if audit:need(abs(val-base[i])<1e-10,'SCORE_PARITY')
        rows.append(dict(index=i,reference=rel[i],used=r,value=val,queries=qs))
    # On numerical ties, retain the native stable ordering. No teacher substitution.
    top=max(z['value'] for z in rows);ties=[z for z in rows if top-z['value']<=1e-12]
    winner=max(ties,key=lambda z:(z['index']==inc,base[z['index']],-z['index']))['index']
    if audit:need(winner==inc,'NATIVE_WINNER_PARITY')
    return S.F.selected_scores(base,ids,winner),dict(winner=winner,rows=rows,calls=sum(len(z['queries']) for z in rows))

def sources():return C.P.source_hashes()|S.X.source_hashes()|{p.name:D.sha(p) for p in (Path(__file__),BRIDGE,Path(D.__file__),D.POLICY,Path(__file__).with_name('nanojev_ai15_native.py'),Path(__file__).with_name('nanojev_ai15.py'))}

def play(root,seed,turns,engine=mock,audit=True,scenario='directed',*,engine_for_actor=None,decision_observer=None):
    root.mkdir(parents=True,exist_ok=False);g=C.Game();planner=S.planner_for('math');records=[];positions=[];counts=Counter();byciv={str(i):Counter() for i in range(3)}
    try:
        s=g.call('start',seed=seed,scenario=scenario);initial=s;caps={p:[n['id'] for n in s['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)};spec=C.spec_for(seed,turns,4);D.save(root/'initial.json',initial)
        with (root/'records.jsonl').open('w',encoding='utf-8') as f:
            def record(r):records.append(r);f.write(C.encoded(r)+'\n');f.flush()
            for t in range(turns):
                for actor in [(i+t)%18 for i in range(18)]:
                    civ=actor//6;w=SimpleNamespace(variant='current',state=s,actor=actor,initial_capitals=caps,spec=spec);v,d=planner(w,None);keys=v['keys'];data=attach(w,v,d);scores,e=selection(d,data,engine_for_actor(actor) if engine_for_actor is not None else engine,audit,contextual=engine_for_actor is not None);win=e['winner'];inc=max(range(len(d['scores'])),key=d['scores'].__getitem__)
                    for counter in (counts,byciv[str(civ)]):counter['positions']+=bool(e['rows']);counter['operatorCalls']+=e['calls'];counter['overrides']+=win!=inc
                    if e['rows']:positions.append(dict(turn=t,actor=actor,base=d['scores'],eligible=d['eligibleFinalists'],securityEligible=d.get('securityEligible'),relative=d['plannerExperiment']['relative'],data=data,winner=inc))
                    if decision_observer is not None and e['rows']:decision_observer(t,actor,d,data,e)
                    if audit:need(scores==d['scores'],'SCORE_VECTOR_PARITY')
                    r=C.B.game('current','apply',state=s,actor=actor,key=keys[win],keys=keys,scores=scores,stateHash=v['stateHash']);s=r['state'];C.B.validate_state(s);record(dict(kind='action',actor=actor,key=keys[win],keys=keys,scores=scores,receipt=r['receipt'],nativeWinner=inc,selected=win,operatorCalls=e['calls']))
                    for p in range(3):byciv[str(p)]['capitalLossCheckpoints']+=not all(s['systems'][i]['owner']==p for i in caps[p])
                r=C.B.game('current','tick',state=s);s=r['state'];C.B.validate_state(s);record(dict(kind='tick',summary=r['summary']));print('SC23C',root.name,t+1,'positions',counts['positions'],'calls',counts['operatorCalls'],flush=True)
                for p in range(3):byciv[str(p)]['capitalLossCheckpoints']+=not all(s['systems'][i]['owner']==p for i in caps[p])
        need(C.replay(initial,records)==s,'REPLAY');need(s['metrics']['invalid']==0,'INVALID_ORDER')
        out=dict(status='COMPLETE',seed=seed,scenario=scenario,turns=turns,counts=dict(counts),byCivilization={k:dict(v) for k,v in byciv.items()},final=r['summary']['totals'],finalStateHash=C.digest(s),replayTransitions=len(records),positions=positions,productionAdmitted=False);D.save(root/'report.json',out);return out
    finally:g.close()

def deck(positions):
    out={}
    for p in positions:
        for z in p['data']['rows']:
            def take(op):out[opkey(op)]=op;return mock(op)
            relative(z['paths'],take)
    return list(out.values())

@contextmanager
def live(a,e):
    from tools import nanojev_ai15 as A, nanojev_ai15_native as N
    a.gamer_run=a.gamer_run or Path(e.report['head_identities']['wide']['run']);need(D.route(FAMILY,shadow=True,policy=e.policy)['method']=='baseline','FACULTY_ROUTE')
    with N.open_wide(a,e.plan) as adapter:
        D.lineage(adapter.identity,e.report['head_identities']['wide']);entry=e.bank[0];need(not entry['ids'],'ADDRESS_ZERO');cache={};historical={c['prompt_sha256'] for c in e.plan['survey']+e.plan['confirmation']}
        def infer(op):
            k=opkey(op)
            if k not in cache:
                case=D.make_case(FAMILY,op,{'scope':'SC23C explicit equal-urn capability-share posterior'},policy=e.policy);need(abs(float(case['expected'])-mock(op))<1e-12,'NATIVE_CONSTRUCTOR_PARITY');need(case['prompt_sha256'] not in historical,'HISTORICAL_PROMPT_OVERLAP')
                pred=adapter.predict(A.public(case),entry['ids'],entry['side'])['wide'];cache[k]=dict(operands=op,prompt=case['prompt'],promptSHA256=case['prompt_sha256'],prediction=pred if math.isfinite(pred) else None)
                with (a.root/'native-predictions.jsonl').open('a',encoding='utf-8') as f:f.write(C.encoded(cache[k])+'\n')
            return cache[k]['prediction']
        yield infer,cache,adapter.identity

def gates(positions,engine):
    rows=[];pred={}
    for op in deck(positions):
        v=engine(op);ok=valid(v);y=mock(op);rows.append(dict(operands=op,expected=y,prediction=v,valid=ok,error=abs(v-y) if ok else None));pred[opkey(op)]=v
    errors=[r['error'] for r in rows if r['valid']];decisions=[]
    for p in positions:
        d=dict(scores=p['base'],eligibleFinalists=p['eligible'],securityEligible=p['securityEligible'],plannerExperiment={'relative':p['relative']})
        try:_,r=selection(d,p['data'],lambda op:pred[opkey(op)]);decisions.append(dict(actor=p['actor'],turn=p['turn'],reference=p['winner'],selected=r['winner'],valid=True))
        except ValueError as ex:
            if 'INVALID_POSTERIOR' not in str(ex):raise
            decisions.append(dict(actor=p['actor'],turn=p['turn'],reference=p['winner'],selected=None,valid=False))
    mae=sum(errors)/len(errors) if errors else None;maximum=max(errors) if errors else None;informative=sum(abs(r['expected']-.5)>1e-8 for r in rows);varying=sum(len({p['relative'].get(str(i),p['relative'].get(i)) for i in p['eligible']})>1 for p in positions)
    passed=bool(rows and positions and informative and varying and len(errors)==len(rows) and mae<=.02 and maximum<=.05 and all(r['valid'] and r['selected']==r['reference'] for r in decisions))
    return dict(passGate=passed,uniqueQueries=len(rows),informativeQueries=informative,valid=len(errors),mae=mae,maxError=maximum,constantHalfMAE=sum(abs(r['expected']-.5) for r in rows)/len(rows) if rows else None,informativePositions=varying,decisions=decisions,rows=rows)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--seed',type=int,default=62323071);p.add_argument('--turns',type=int,default=2);p.add_argument('--scenario',choices=C.SCENARIOS,default='directed');p.add_argument('--live',action='store_true');p.add_argument('--mock-report',type=Path);p.add_argument('--evidence-dir',type=Path);p.add_argument('--gamer-run',type=Path);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=2);a=p.parse_args();need(1<=a.turns<=30,'TURN_BOUND');need(a.live==bool(a.mock_report),'LIVE_REQUIRES_MOCK_REPORT');a.root.mkdir(parents=True,exist_ok=False)
    identity=dict(schema='sc23c.retained-bayes.v1',sources=sources(),law=C.B.S.law_hashes(),family=FAMILY,productionAdmitted=False);D.save(a.root/'plan.json',identity)
    if not a.live:
        r=play(a.root/'mock',a.seed,a.turns,scenario=a.scenario);g=gates(r['positions'],mock);need(g['passGate'],'INFORMATIVE_MOCK_GATE');D.save(a.root/'summary.json',dict(status='MOCK_PASS',**identity,mockReportSHA256=D.sha(a.root/'mock/report.json'),gates={k:v for k,v in g.items() if k!='rows'},modelCalls=0));return
    control=D.read(a.mock_report);summary=D.read(a.mock_report.parent.parent/'summary.json');need(summary['status']=='MOCK_PASS' and summary['mockReportSHA256']==D.sha(a.mock_report) and all(summary[k]==identity[k] for k in ('schema','sources','law','family')),'MOCK_RECEIPT_DRIFT');need(control['counts']['positions']>0 and control['counts']['overrides']==0,'MOCK_COVERAGE')
    e=D.Evidence(a.evidence_dir);os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    with live(a,e) as (engine,cache,model_identity):
        g=gates(control['positions'],engine);D.save(a.root/'gates.json',g);out=dict(status='GATE_FAILED',gates={k:v for k,v in g.items() if k!='rows'},modelIdentity=model_identity,modelCalls=len(cache),productionAdmitted=False)
        if g['passGate']:
            r=play(a.root/'native',a.seed,a.turns,engine,audit=False,scenario=a.scenario);out.update(status='COMPLETE',modelCalls=len(cache),native={k:v for k,v in r.items() if k!='positions'})
        D.save(a.root/'summary.json',out);print('SC23C',json.dumps(out,allow_nan=False),flush=True)
if __name__=='__main__':main()
