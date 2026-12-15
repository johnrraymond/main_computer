"""SC24C: bounded probability modulation of twelve archived SC20C decisions.
Exact replay and forecasts before native logits. No training or game execution
with neural scores; this is an observational diagnostic, not admission.
"""
from __future__ import annotations
import argparse, copy, csv, hashlib, json, math, statistics, time
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc24_logit_pilot as H

ROOT=Path(__file__).resolve().parents[2]/'runtime/reports/space-captain/SC24C-probability-modulation'
FIXTURE=Path(__file__).resolve().parent/'fixtures/sc24c'
T=.001
ALPHA=.5
# Zero-based positions in the original records.jsonl. Chosen by mathematical
# gap cohort and institution diversity, before observing any neural response.
SAMPLE={'tie':(3,4,90,130),'moderate':(1,5,36,38),'strong':(19,20,95,145)}
SHA={'initial.json':'d6290c07cfa25a40ba58b3b68505814b57d21ca53b9949b2b48a1fc0105fc7dd','records.jsonl':'0b701b05c236d453982711a05c7d381ed0da4d58cda13f63a76e622a08fcc1c1'}
# All these quantities are native trace fields, not inferred numerical labels.
FIELDS=('territory','population','food','energy','capacity','fleet','capitalHeld','capitalFood','capitalEnergy','capitalPopulation','capitalFleet','minCapitalHeld','minTerritory')
ACTIONS={
 'wait':'Take no root action; conserve resources and defer the opportunity.',
 'research':'Increase technology; improve future military effectiveness.',
 'reform':'Improve legitimacy and reduce unrest.',
 'offer':'Offer a pact to another polity; acceptance is not guaranteed.',
 'expand':'Begin capacity expansion at the indicated system; requires resources and powered ticks.',
 'recruit':'Recruit two fleet units at the indicated system; consumes credits, equipment and energy.',
 'relief':'Provide civic relief at the indicated system to reduce unrest.',
 'recon':'Conduct reconnaissance of the indicated system to obtain information about foreign capabilities.',
 'route':'Establish a recurring goods route from source to destination, constrained by stock, capacity and blockades.',
 'ship':'Make a one-time shipment of the specified goods from source to destination, consuming energy.',
 'grant':'Transfer credits to the indicated institution and increase its loyalty.',
 'escort':'Escort a system to support its protection.',
 'move':'Move fleet to an adjacent friendly system; consumes energy.'}

def need(ok,msg):
    if not ok: raise ValueError(msg)

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def sigmoid(x):
    return 1/(1+math.exp(-x)) if x>=0 else math.exp(x)/(1+math.exp(x))

def load_fixture(folder=FIXTURE):
    for name,h in SHA.items():need(sha(folder/name)==h,'ARCHIVE_FIXTURE_DRIFT '+name)
    initial=json.loads((folder/'initial.json').read_text(encoding='utf-8'))
    records=[json.loads(x) for x in (folder/'records.jsonl').read_text(encoding='utf-8').splitlines()]
    need(initial['seed']==62027160 and len(records)==152,'ARCHIVE_SHAPE')
    need(sum(r['kind']=='action' for r in records)==144 and sum(r['kind']=='tick' for r in records)==8,'ARCHIVE_COUNTS')
    return initial,records

def sample(initial,records):
    cases=[]; seen=set()
    for cohort,indices in SAMPLE.items():
        for idx in indices:
            r=records[idx];d=r['detail'];scores=d['mathScores'];keys=r['keys'];e=d['eligible'];safe=d['securityEligible']
            need(idx not in seen and r['kind']=='action' and len(e)>=2 and len(e)==len(set(e)), 'SAMPLE_ELIGIBILITY');seen.add(idx)
            need(len(keys)==len(scores) and all(math.isfinite(s) for s in scores) and r['scores']==scores,'SAMPLE_SCORE_DRIFT')
            need(all(type(i) is int and 0<=i<len(keys) for i in e),'SAMPLE_INDEX')
            need(safe is None or set(e)<=set(safe),'SAMPLE_SECURITY_DRIFT')
            x=keys.index(r['key']);need(x in e and r['key']==d['mathWinner'] and scores[x]==max(scores),'SAMPLE_INCUMBENT_DRIFT')
            y=max((i for i in e if i!=x),key=lambda i:(scores[i],-i));gap=scores[x]-scores[y];p=sigmoid(gap/T)
            need((cohort=='tie' and gap==0) or (cohort=='moderate' and .6<=p<=.8) or (cohort=='strong' and .9<=p<=1),'COHORT_DRIFT')
            turn=1+sum(z['kind']=='tick' for z in records[:idx]);a=initial['actors'][r['actor']]
            cases.append(dict(id=f'C{idx:03}',recordIndex=idx,cohort=cohort,turn=turn,actor=r['actor'],role=a['role'],objective=a['objective'],xIndex=x,yIndex=y,x=keys[x],y=keys[y],xScore=scores[x],yScore=scores[y],mathGap=gap,mathProbabilityX=p,eligibleCount=len(e),recordSHA256=H.digest(r)))
    return cases

def observed_actor(observation, actor_id):
    """Resolve a global actor ID inside the observation's local actor list.

    Native observations expose only the observing polity's institutions.
    Array position is not actor identity. Never consult hidden world state.
    """
    need(type(actor_id) is int and actor_id >= 0, f'OBSERVED_ACTOR_ID_INVALID {actor_id!r}')
    matches = [a for a in observation['actors'] if type(a.get('id')) is int and a['id'] == actor_id]
    need(len(matches) == 1, f'OBSERVED_ACTOR_ID_MATCHES id={actor_id} count={len(matches)}')
    return matches[0]


def describe(order,observation):
    kind=order['k'];need(kind in ACTIONS,'UNKNOWN_ACTION_MEANING '+kind)
    # Preserve exact native order and the action's known effect. IDs are not
    # presumed to be system IDs for ruler-to-institution orders.
    relevant=[]
    if kind in ('expand','recruit','relief','recon','escort','route','ship','move'):
        ids=[order['i']]+([order['j']] if kind in ('route','ship','move') else [])
        for i in ids:
            n=observation['systems'][i]
            relevant.append({k:n.get(k) for k in ('id','owner','kind','capacity','stock','fleet','population','damage','project','observedAt','verified','blockaded')})
    institutions=[]
    if kind=='grant':
        a=observed_actor(observation, order['j'])
        institutions.append({k:a.get(k) for k in ('id','role','objective','credits','loyalty')})
    return dict(order=order,meaning=ACTIONS[kind],observedSystems=relevant,observedInstitutions=institutions)

def extract_context(c,r,view,d,observation):
    need(view['keys']==r['keys'] and d['observationHash']==r['detail']['observationHash'],'FORECAST_OBSERVATION_DRIFT')
    need(d['eligibleFinalists']==r['detail']['eligible'] and d['securityEligible']==r['detail']['securityEligible'],'FORECAST_ELIGIBILITY_DRIFT')
    need(len(d['scores'])==len(r['scores']) and all(abs(a-b)<=1e-10 for a,b in zip(d['scores'],r['scores'])),'FORECAST_SCORE_DRIFT')
    need(d['scores'][c['xIndex']]==max(d['scores']),'FORECAST_WINNER_DRIFT')
    by={f['index']:f for f in d['finalists']};out={}
    for label,i in [('x',c['xIndex']),('y',c['yIndex'])]:
        f=by[i];paths=f['paths'];need(len(paths)==2,'FORECAST_HYPOTHESES')
        opts=describe(view['orders'][i],observation);hyp=[]
        for h in paths:
            trace=h['trace'];need(len(trace)==5,'FORECAST_HORIZON')
            rows=[]
            for j,t in enumerate(trace[1:],1):
                row={k:t[k] for k in FIELDS};need(all(isinstance(v,(float,int)) and math.isfinite(v) for v in row.values()),'FORECAST_FIELD_DRIFT');rows.append([j,*[row[k] for k in FIELDS]])
            hyp.append(dict(hypothesis=h['responseHypothesis'],checkpoints=rows))
        opts['forecast']=hyp;out[label]=opts
    return out

def recover(initial,records,cases,root,*,context_extractor=extract_context):
    from tools import nanojev_sc20_closeout as X
    C=X.C;B=X.B;spec=C.spec_for(initial['seed'],8,4);planner=X.planner_for('relative')
    caps={p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)}
    by={c['recordIndex']:c for c in cases};state=copy.deepcopy(initial);g=C.Game();contexts={}
    try:
        for i,r in enumerate(records):
            if i>max(by):break
            if r['kind']=='action':
                if i in by:
                    c=by[i];print('SC24C FORECAST',c['id'],'turn',c['turn'],'actor',c['actor'],flush=True)
                    w=SimpleNamespace(variant='current',state=state,actor=r['actor'],initial_capitals=caps,spec=spec)
                    view,d=planner(w,None);obs=g.call('view',state=state,actor=r['actor'])
                    contexts[c['id']]=context_extractor(c,r,view,d,obs)
                    H.save(root/'forecast-contexts.json',contexts)
                else:
                    view=B.game('current','legal',state=state,actor=r['actor'])
                need(view['keys']==r['keys'],'REPLAY_LEGAL_DRIFT '+str(i))
                result=B.game('current','apply',state=state,actor=r['actor'],key=r['key'],keys=r['keys'],scores=r['scores'],stateHash=view['stateHash'])
                need(result['receipt']==r['receipt'],'REPLAY_ACTION_DRIFT '+str(i))
            else:
                result=B.game('current','tick',state=state);need(result['summary']==r['summary'],'REPLAY_TICK_DRIFT '+str(i))
            state=result['state'];B.validate_state(state)
    finally:g.close()
    need(set(contexts)=={c['id'] for c in cases},'MISSING_FORECAST_CONTEXTS');return contexts

def prompt(c,ctx,reverse):
    a,b=(ctx['y'],ctx['x']) if reverse else (ctx['x'],ctx['y'])
    # No score, chosen key, margin, probability or teacher preference enters the model.
    return ('You are the '+c['role']+' institution of the Union. Your objective is '+c['objective']+'. Both options are permitted by the strategic mathematical planner. '
            'Forecasts are conditional possibilities, not guaranteed facts. Choose the strategic alternative you personally prefer; no arithmetic is requested. '
            'Consider sustainable power, economic resources, population and military readiness. Forecast columns: '+','.join(('future tick',*FIELDS))+'. '
            'Observed system fields may be unknown. Option A: '+json.dumps(a,ensure_ascii=True,separators=(',',':'),allow_nan=False)+'. Option B: '+json.dumps(b,ensure_ascii=True,separators=(',',':'),allow_nan=False)+'. Which option do you prefer? Answer A or B.')

def bounded(p,m):
    need(0<=p<=1 and math.isfinite(m),'INVALID_MODULATION_INPUT')
    signal=math.tanh(m/2);requested=ALPHA*signal;applied=max(0.,min(1.,p+requested))
    return dict(signal=signal,requestedShift=requested,probabilityX=applied,probabilityY=1-applied,appliedShift=applied-p)

def evaluate(reader,cases,contexts,root,report):
    rows={};pred=root/'predictions.jsonl';need(not pred.exists(),'PREDICTIONS_ALREADY_EXIST')
    def call(c,level,rev):
        q=prompt(c,contexts[c['id']],rev);z=reader.forward(q,level);a,b=z['logits'];mass=z['choiceProbabilityMass'];need(all(math.isfinite(v) for v in (a,b,mass)) and 0<=mass<=1,'INVALID_LOGIT_ROW')
        rec=dict(z,id=c['id'],level=level,reverse=rev,marginX=(b-a if rev else a-b))
        return rec
    for level in (0,1,-1):
        if level==1:
            report['intervention']=reader.prepare();H.save(root/'report.json',report)
        for c in cases:
            for rev in (False,True):
                row=call(c,level,rev);key=(c['id'],level,rev);rows[key]=row
                if level:
                    before=rows[c['id'],0,rev];need(all(row[k]==before[k] for k in ('inputSHA256','labelTokenIDs')),'INPUT_DRIFT')
                with pred.open('a',encoding='utf-8') as f:f.write(json.dumps(row,allow_nan=False)+'\n')
            print('SC24C FORWARD',level,c['id'],'calls',reader.calls,flush=True)
    details=[]
    for c in cases:
        arms={}
        for label,level in [('neutral',0),('plus',1),('minus',-1)]:
            f,r=(rows[c['id'],level,b] for b in (False,True));m=(f['marginX']+r['marginX'])/2
            arms[label]=dict(bounded(c['mathProbabilityX'],m),marginX=m,orderMargins=[f['marginX'],r['marginX']],labelIntercept=(f['marginX']-r['marginX'])/2,choiceMass=[f['choiceProbabilityMass'],r['choiceProbabilityMass']])
        n,p,m=(arms[k] for k in ('neutral','plus','minus'));pn=n['probabilityX'];dp=p['signal']-n['signal'];dm=m['signal']-n['signal'];
        details.append(dict(c,arms=arms,plusDeltaFromNeutral=p['probabilityX']-pn,minusDeltaFromNeutral=m['probabilityX']-pn,opposedSignalChanges=dp*dm<0,opposedAppliedChanges=(p['probabilityX']-pn)*(m['probabilityX']-pn)<0,plusStrengthensNeutral=abs(p['marginX'])>abs(n['marginX']) and p['marginX']*n['marginX']>0,minusWeakensNeutral=abs(m['marginX'])<abs(n['marginX'])))
        print('SC24C',c['id'],c['cohort'],c['x'],'vs',c['y'],'math/neutral/plus/minus X%',*[round(100*v,3) for v in (c['mathProbabilityX'],pn,p['probabilityX'],m['probabilityX'])],flush=True)
    restore=[]
    for c in (cases[0],cases[-1]):
        before=rows[c['id'],0,False];after=call(c,0,False);need(all(before[k]==after[k] for k in ('inputSHA256','labelTokenIDs')),'RESTORE_INPUT_DRIFT');err=max(abs(a-b) for a,b in zip(before['logits'],after['logits']));restore.append(dict(id=c['id'],maxLogitDelta=err,exact=err==0,withinTolerance=err<=1e-5))
    summary={}
    for cohort in ('tie','moderate','strong','all'):
        a=[x for x in details if cohort=='all' or x['cohort']==cohort];summary[cohort]=dict(n=len(a),opposedRequested=sum(x['opposedSignalChanges'] for x in a),opposedApplied=sum(x['opposedAppliedChanges'] for x in a),plusStrengthensNeutral=sum(x['plusStrengthensNeutral'] for x in a),minusWeakensNeutral=sum(x['minusWeakensNeutral'] for x in a),meanAbsPlusShiftPP=100*statistics.mean(abs(x['plusDeltaFromNeutral']) for x in a),meanAbsMinusShiftPP=100*statistics.mean(abs(x['minusDeltaFromNeutral']) for x in a),choiceMassBelowOnePercent=sum(v<.01 for x in a for z in x['arms'].values() for v in z['choiceMass']))
    reader.assert_frozen();report.update(status='MODULATION_OBSERVATION_COMPLETE' if all(r['withinTolerance'] for r in restore) else 'MODULATION_RESTORE_NOT_MET',details=details,summary=summary,restore=restore,modelCalls=reader.calls,qualification=False)
    with (root/'probabilities.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['id','turn','actor','cohort','X','Y','scoreX','scoreY','mathProbabilityX','neutralProbabilityX','plusProbabilityX','minusProbabilityX','neutralSignal','plusSignal','minusSignal','plusDeltaPP','minusDeltaPP'])
        for c in details:
            a=c['arms'];w.writerow([c[k] for k in ('id','turn','actor','cohort','x','y','xScore','yScore','mathProbabilityX')]+[a[k]['probabilityX'] for k in ('neutral','plus','minus')]+[a[k]['signal'] for k in ('neutral','plus','minus')]+[100*c['plusDeltaFromNeutral'],100*c['minusDeltaFromNeutral']])
    H.save(root/'report.json',report);print('SC24C SUMMARY',summary,flush=True);return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);a=p.parse_args(argv)
    initial,records=load_fixture();cases=sample(initial,records)
    if not a.run:print(json.dumps(dict(cases=cases,temperature=T,maximumShift=ALPHA,neuralEvaluations=72,maxForwards=76),indent=2));return 0
    root=ROOT/f"run-{time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())}-{time.time_ns()%1000000000:09}";root.mkdir(parents=True,exist_ok=False)
    plan=dict(schema='nanojev.sc24c.probability-modulation.v1',cases=cases,archiveHashes=SHA,temperature=T,maxProbabilityShift=ALPHA,readout='tanh(mean oriented A/B logit margin / 2)',donors=H.DONORS,layer=H.LAYER,strength=H.STRENGTH,sourceSHA256=sha(Path(__file__)),headSHA256=sha(Path(H.__file__)),maxForwards=76)
    H.save(root/'plan.json',plan);report=dict(status='BLOCKED',planSHA256=H.digest(plan),trainingSteps=0,productionAdmitted=False,whitelistModified=False,qualification=False,modelCalls=0);reader=None
    try:
        from tools import nanojev_sc20_closeout as X
        report['mathematicalSources']=X.P.source_hashes()|X.source_hashes()
        report['nativeLaw']=X.B.S.law_hashes()
        H.save(root/'report.json',report)
        contexts=recover(initial,records,cases,root);report['forecastContextsSHA256']=H.digest(contexts);report['status']='FORECAST_REPLAY_COMPLETE';H.save(root/'report.json',report)
        from tools import nanojev_ai15_native as N
        from transformers import AutoModelForCausalLM
        torch=N.torch_admit(a);tok=N.reference_tokenizer();s=N.ai14.s
        model=AutoModelForCausalLM.from_pretrained(s.MODEL,revision=s.REVISION,local_files_only=True,trust_remote_code=False,dtype=torch.float32).to(a.device).eval().requires_grad_(False)
        need(getattr(model.config,'_commit_hash',None)==s.REVISION,'MODEL_REVISION_DRIFT')
        identity=dict(model=s.MODEL,revision=s.REVISION,tokenizer=N.tok_signature(tok),device=a.device,dtype='float32',torch=torch.__version__);report['identity']=identity
        need(identity['model']=='Qwen/Qwen3-0.6B' and identity['revision']=='c1899de289a04d12100db370d81485cdf75e47ca' and identity['tokenizer']=='c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462','SC24A_IDENTITY_DRIFT')
        reader=H.Native(torch,model,tok,a.device,identity);evaluate(reader,cases,contexts,root,report)
    except Exception as e:
        report.update(status='PARTIAL_BLOCKED' if reader and reader.calls else 'BLOCKED',error=f'{type(e).__name__}: {e}',modelCalls=reader.calls if reader else 0);H.save(root/'report.json',report);print('SC24C BLOCKER',report['error'],flush=True)
    print('SC24C RESULT',report['status'],'calls',report['modelCalls'],'REPORT',root/'report.json',flush=True)
    return int(report['status']!='MODULATION_OBSERVATION_COMPLETE')

if __name__=='__main__':raise SystemExit(main())
