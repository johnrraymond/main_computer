"""SC24D: sample the SC24C paired preference interface at five local input scales.
A prompt-neighborhood diagnostic, not a simulation of five legal worlds.
"""
from __future__ import annotations
import argparse
import copy
import csv
import json
import math
import statistics
import time
from pathlib import Path
from tools import nanojev_sc24c_probability_modulation as C

H = C.H
W = (120, 110, 100, 90, 80)
GAINS = (1, 10, 20)
ROOT = C.ROOT.parent / 'SC24D-scaled-pair-sampling'
ARMS = {'neutral': 0, 'plus': 1, 'minus': -1}
# Family-specific observables, NOT an assertion of causal completeness.
# Scale resource availability or pressure relative to fixed alternative meanings.
RULES = {
    'expand': ('energy', 'parts'),
    'recruit': ('energy', 'equipment'),
    'relief': ('food',),
    'route': ('energy',),
    'ship': ('energy',),
    'recon': (), 'grant': (), 'research': (), 'reform': (), 'wait': (),
}
FORECAST_FIELDS = {
    'expand': ('capacity','population','energy','food'),
    'recruit': ('fleet','energy','population'),
    'relief': ('population','food','energy'),
    'recon': ('fleet','territory'),
    'grant': ('population','capacity','fleet','food','energy'),
    'route': ('capacity','population','food','energy'),
    'ship': ('capacity','population','food','energy'),
    'research': ('fleet','capacity','energy'),
    'reform': ('population','capacity','energy'),
    'wait': (),
}
SECURITY = ('capitalHeld','minCapitalHeld','minTerritory')
# Fixed native costs from the existing SC19E common law context; never scaled.
ACTION_LAW = {
    'expand': '8 credits, 2 parts, 2 energy; three powered ticks.',
    'recruit': '3 credits, 2 equipment, 2 energy; two fleet units.',
    'ship': '4 goods transferred, 1 energy consumed.',
    'route': 'Recurring delivery subject to lane capacity, reserves and blockades.',
}



def pick(obj, keys):
    return {k: copy.deepcopy(obj.get(k)) for k in keys}


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def extract_context(c, record, view, calc, obs):
    # Original SC24C exact archive verification runs first.
    original = C.extract_context(c, record, view, calc, obs)
    orders = [original[a]['order'] for a in ('x','y')]
    kinds = {a['k'] for a in orders}
    C.need(kinds <= RULES.keys(), 'UNDECLARED_PROJECTION ' + str(kinds))
    actor = obs['actor']; polity = obs['polity']; tick = obs['t']
    C.need(actor['id'] == c['actor'] and numeric(tick), 'OBSERVATION_ACTOR_DRIFT')
    fixed = {'actor': pick(actor, ('role','objective')), 'systems': {}, 'recipients': {}}
    # Numeric paths have explicit identities; no blanket JSON number scaling.
    values = {}
    def add(key, value, limit=None):
        if value is None:
            fixed.setdefault('unknown', []).append(key)
            return
        C.need(numeric(value) and (limit is None or value <= limit), 'INVALID_OBSERVATION '+key)
        if key in values:
            C.need(values[key] == {'value': value,'upperBound':limit}, 'PROJECTION_DUPLICATE_DRIFT')
        values[key] = {'value': value, 'upperBound': limit}
    add('institution.credits', actor.get('credits'))
    if kinds & {'relief','reform'}:
        add('polity.unrest', polity.get('unrest'), 100)
        fixed['legitimacy'] = polity.get('legitimacy')
    if 'research' in kinds:
        fixed['technology'] = polity.get('technology')
    if 'expand' in kinds:
        own = [s for s in obs['systems'] if s['owner'] == actor['p']]
        fixed['ownCapacity'] = sum(s['capacity'] for s in own)
        fixed['ownActiveProjects'] = sum(s.get('project') is not None for s in own)
    for order in orders:
        kind = order['k']
        if kind == 'grant':
            # Observation actor array can contain only friendly institutions.
            recipient = next(a for a in obs['actors'] if a['id'] == order['j'])
            key = str(recipient['id']); fixed['recipients'][key] = pick(recipient, ('role','objective'))
            loyalty = recipient.get('loyalty')
            C.need(loyalty is None or numeric(loyalty) and loyalty <= 100, 'INVALID_LOYALTY')
            add(f'recipient.{key}.loyaltyDeficit', None if loyalty is None else 100-loyalty, 100)
        if kind not in {'expand','recruit','relief','recon','route','ship'}:
            continue
        ids = [order['i']] + ([order['j']] if kind in {'route','ship'} else [])
        if kind in {'route','ship'}:
            i,j=order['i'],order['j']; lane=next(l for l in obs['links'] if {l['a'],l['b']}=={i,j})
            fixed.setdefault('lanes',{})[f'{min(i,j)}:{max(i,j)}']=pick(lane,('a','b','capacity'))
        for i in ids:
            n = obs['systems'][i]; key = str(i); C.need(n['id']==i,'SYSTEM_ID_DRIFT')
            target = fixed['systems'].setdefault(key, pick(n, ('owner','kind','blockaded')))
            if kind == 'expand':
                target.update(pick(n, ('capacity','damage','population','project')))
            if kind == 'relief':
                target['population'] = n.get('population')
            if kind == 'recruit':
                target['fleet'] = n.get('fleet')
            if kind in {'recruit','expand'}:
                neighbors = {l['b'] if l['a']==i else l['a'] for l in obs['links'] if i in (l['a'],l['b'])}
                target['adjacentForeign'] = []
                for j in sorted(neighbors):
                    other=obs['systems'][j]
                    if other['owner']==actor['p']: continue
                    target['adjacentForeign'].append(pick(other,('id','owner','fleet','observedAt','verified')))

            if kind in {'route','ship'}:
                target['capacity'] = n.get('capacity')
                target['population'] = n.get('population')
                # Keep transport constraints fixed; use observable route counts.
                target['activeRoutes'] = sum(r['i']==i or r['j']==i for r in obs['routes'])
            if kind == 'recon':
                target['verified'] = n.get('verified')
                at = n.get('observedAt')
                add(f'system.{i}.intelligenceAge', None if at is None else tick-at)
                add(f'system.{i}.observedFleet', n.get('fleet'))
            else:
                goods = set(RULES[kind]) | ({order['g']} if kind in {'route','ship'} else set())
                stock = n.get('stock') or {}
                for good in sorted(goods):
                    add(f'system.{i}.stock.{good}', stock.get(good))
    # Shared current projection is independent of presentation order.
    # Keep only relevant future quantities, explicitly original-state forecasts.
    fields = [k for k in C.FIELDS if k in set(SECURITY).union(*(FORECAST_FIELDS[k] for k in kinds))]
    opts = {}
    for label in ('x','y'):
        o = original[label]
        opts[label] = dict(order=o['order'], meaning=o['meaning'], fixedLaw=ACTION_LAW.get(o['order']['k']), referenceForecast=[
            dict(hypothesis=h['hypothesis'], checkpoints=[
                [r[0], *[r[1+C.FIELDS.index(k)] for k in fields]] for r in h['checkpoints']])
            for h in o['forecast']])
    C.need(values and any(x['value']>0 for x in values.values()),'NO_VARYING_OBSERVED_QUANTITY')
    return dict(fixed=fixed, scalable=values, forecastFields=fields, **opts)


def scaled(ctx, w):
    C.need(w in W,'INVALID_W')
    values = {}
    for key, item in ctx['scalable'].items():
        base = item['value']; limit = item['upperBound']
        value = base if w == 100 else round(base*w/100, 6)
        if limit is not None: value = min(limit,value)
        values[key] = value
    return dict(fixed=ctx['fixed'], currentQuantities=values)


def prompt(c, ctx, w, reverse):
    a,b = (ctx['y'],ctx['x']) if reverse else (ctx['x'],ctx['y'])
    def encode(v): return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
    return ('You are the '+c['role']+' institution. Your objective is '+c['objective']+'. '
        'Choose a personal strategic preference between these two candidate actions; no arithmetic is requested. '
        'Current decision-relevant observations (quantities may be hypothetical; null or unknown means not observed): '
        +encode(scaled(ctx,w))+'. '
        'Reference forecast paths describe the original archived circumstances; they are conditional, not guaranteed, and are not recomputed for hypothetical observations. '
        'Consider how the supplied current observations affect your preference. Forecast columns: '+','.join(('future tick',*ctx['forecastFields']))+'. '
        'Option A: '+encode(a)+'. Option B: '+encode(b)+'. Which option do you prefer? Answer A or B.')


def bounded_signal(p, signal):
    C.need(0 <= p <= 1 and -1 <= signal <= 1 and math.isfinite(signal),'INVALID_BOUNDED_SIGNAL')
    requested=C.ALPHA*signal; out=max(0.,min(1.,p+requested))
    return dict(signal=signal,requestedShift=requested,probabilityX=out,probabilityY=1-out,appliedShift=out-p)


def readout(p, margins, gain):
    neutral=margins['neutral']
    return {arm: C.bounded(p, neutral+gain*(m-neutral)) for arm,m in margins.items()}


def contrast(arms):
    n,p,m=(arms[a] for a in ARMS)
    d1=p['signal']-n['signal'];d2=m['signal']-n['signal']
    a1=p['probabilityX']-n['probabilityX'];a2=m['probabilityX']-n['probabilityX']
    return dict(plusDeltaSignal=d1,minusDeltaSignal=d2,plusDeltaPP=100*a1,minusDeltaPP=100*a2,
        opposedRequested=d1*d2<0,opposedApplied=a1*a2<0,plusDirection=(d1>0)-(d1<0),
        separationPP=100*abs(p['probabilityX']-m['probabilityX']),
        opposedMajority=(p['probabilityX']-.5)*(m['probabilityX']-.5)<0)


def evaluate(reader,cases,contexts,root,report):
    pred=root/'predictions.jsonl'; C.need(not pred.exists(),'PREDICTIONS_ALREADY_EXIST')
    rows={}
    prompts={(c['id'],w,rev):prompt(c,contexts[c['id']],w,rev) for c in cases for w in W for rev in (False,True)}
    H.save(root/'prompt-samples.json', {c['id']:[dict(W=w,observations=scaled(contexts[c['id']],w),
        forward=prompts[c['id'],w,False],reverse=prompts[c['id'],w,True]) for w in W] for c in cases})
    def call(c,w,level,rev):
        q=prompts[c['id'],w,rev]; z=reader.forward(q,level); a,b=z['logits']; mass=z['choiceProbabilityMass']
        C.need(all(math.isfinite(v) for v in (a,b,mass)) and 0<=mass<=1,'INVALID_LOGIT_ROW')
        return dict(z,id=c['id'],W=w,level=level,reverse=rev,marginX=(b-a if rev else a-b),promptSHA256=H.digest(q))
    for level in (0,1,-1):
        if level==1:
            report['intervention']=reader.prepare();H.save(root/'report.json',report)
        for c in cases:
            for w in W:
                for rev in (False,True):
                    row=call(c,w,level,rev); rows[c['id'],w,level,rev]=row
                    if level:
                        before=rows[c['id'],w,0,rev]
                        C.need(all(row[k]==before[k] for k in ('inputSHA256','labelTokenIDs','promptSHA256')),'INPUT_DRIFT')
                    with pred.open('a',encoding='utf-8') as f:f.write(json.dumps(row,allow_nan=False)+'\n')
            print('SC24D FORWARD',level,c['id'],'calls',reader.calls,flush=True)
    details=[]
    for c in cases:
        samples=[]; p=c['mathProbabilityX']
        for w in W:
            diagnostics={}; margins={}
            for arm,level in ARMS.items():
                f,r=(rows[c['id'],w,level,b] for b in (False,True));m=(f['marginX']+r['marginX'])/2
                margins[arm]=m;diagnostics[arm]=dict(marginX=m,orderMargins=[f['marginX'],r['marginX']],
                    labelIntercept=(f['marginX']-r['marginX'])/2,choiceMass=[f['choiceProbabilityMass'],r['choiceProbabilityMass']])
            gains={}
            for gain in GAINS:
                arms=readout(p,margins,gain);gains[str(gain)]=dict(arms=arms,**contrast(arms))
            samples.append(dict(W=w,diagnostics=diagnostics,gains=gains))
        aggregated={}
        for gain in GAINS:
            g=str(gain); a={arm:bounded_signal(p,statistics.mean(s['gains'][g]['arms'][arm]['signal'] for s in samples)) for arm in ARMS}
            signs=[s['gains'][g]['plusDirection'] for s in samples]
            aggregated[g]=dict(arms=a,**contrast(a),opposedSamples=sum(s['gains'][g]['opposedRequested'] for s in samples),
                opposedAppliedSamples=sum(s['gains'][g]['opposedApplied'] for s in samples),
                consistentPlusDirection=len(set(signs))==1 and signs[0]!=0,
                signalRange={arm:max(s['gains'][g]['arms'][arm]['signal'] for s in samples)-min(s['gains'][g]['arms'][arm]['signal'] for s in samples) for arm in ARMS})
        details.append(dict(c,samples=samples,aggregate=aggregated,distinctPromptStates=len({H.digest(scaled(contexts[c['id']],w)) for w in W})))
        a=aggregated['1']; print('SC24D',c['id'],'opposed W samples',a['opposedSamples'],'/5','consistent',a['consistentPlusDirection'],'math/mean neutral/plus/minus X%',*[round(100*v,3) for v in (p,*(a['arms'][k]['probabilityX'] for k in ARMS))],flush=True)
    restore=[]
    for c in (cases[0],cases[-1]):
        before=rows[c['id'],100,0,False];after=call(c,100,0,False)
        C.need(all(before[k]==after[k] for k in ('inputSHA256','labelTokenIDs','promptSHA256')),'RESTORE_INPUT_DRIFT')
        err=max(abs(a-b) for a,b in zip(before['logits'],after['logits']));restore.append(dict(id=c['id'],W=100,maxLogitDelta=err,exact=err==0,withinTolerance=err<=1e-5))
    summary={}
    for gain in GAINS:
        g=str(gain);ag=[d['aggregate'][g] for d in details]; ss=[s['gains'][g] for d in details for s in d['samples']]
        summary[g]=dict(decisions=len(ag),samples=len(ss),opposedRequestedSamples=sum(s['opposedRequested'] for s in ss),
            opposedAppliedSamples=sum(s['opposedApplied'] for s in ss),allFiveOpposed=sum(a['opposedSamples']==5 for a in ag),
            consistentDirectionAllFive=sum(a['consistentPlusDirection'] and a['opposedSamples']==5 for a in ag),
            opposedAggregate=sum(a['opposedRequested'] for a in ag),opposedAggregateApplied=sum(a['opposedApplied'] for a in ag),
            aggregateMajorityReversals=sum(a['opposedMajority'] for a in ag),meanAggregateSeparationPP=statistics.mean(a['separationPP'] for a in ag),
            meanNeutralSignalRange=statistics.mean(a['signalRange']['neutral'] for a in ag))
    by_scale={}
    for w in W:
        by_scale[str(w)]={}
        for gain in GAINS:
            g=str(gain); ss=[s['gains'][g] for d in details for s in d['samples'] if s['W']==w]
            by_scale[str(w)][g]=dict(n=len(ss),opposedRequested=sum(s['opposedRequested'] for s in ss),
                opposedApplied=sum(s['opposedApplied'] for s in ss),meanSeparationPP=statistics.mean(s['separationPP'] for s in ss))
    reader.assert_frozen();C.need(reader.calls==len(cases)*len(W)*6+4,'FORWARD_COUNT_DRIFT')
    with (root/'probabilities.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(['id','W','gain','mathX','neutralX','plusX','minusX','neutralSignal','plusSignal','minusSignal','opposedRequested','opposedApplied'])
        for d in details:
            entries=[(s['W'],s['gains']) for s in d['samples']]+[('mean',d['aggregate'])]
            for w,gains in entries:
                for g,z in gains.items():writer.writerow([d['id'],w,g,d['mathProbabilityX'],*[z['arms'][k]['probabilityX'] for k in ARMS],*[z['arms'][k]['signal'] for k in ARMS],z['opposedRequested'],z['opposedApplied']])
    report.update(status='SCALED_SAMPLING_OBSERVATION_COMPLETE' if all(r['withinTolerance'] for r in restore) else 'SCALED_SAMPLING_RESTORE_NOT_MET',details=details,summary=summary,summaryByScale=by_scale,restore=restore,modelCalls=reader.calls,qualification=False,
        choiceMassBelowOnePercent=sum(v<.01 for row in rows.values() for v in [row['choiceProbabilityMass']]))
    H.save(root/'report.json',report);print('SC24D SUMMARY',summary,flush=True);return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',action='store_true');parser.add_argument('--device',choices=('cuda','cpu'),default='cuda');parser.add_argument('--threads',type=int,default=4);a=parser.parse_args(argv)
    initial,records=C.load_fixture();cases=C.sample(initial,records);calls=len(cases)*len(W)*6
    plan=dict(schema='nanojev.sc24d.scaled-pair-sampling.v1',cases=cases,W=list(W),gains=list(GAINS),temperature=C.T,maxProbabilityShift=C.ALPHA,
        archiveHashes=C.SHA,donors=H.DONORS,layer=H.LAYER,strength=H.STRENGTH,sourceSHA256=C.sha(Path(__file__)),
        replaySourceSHA256=C.sha(Path(C.__file__)),headSHA256=C.sha(Path(H.__file__)),neuralEvaluations=calls,maxForwards=calls+4,
        projectionRules=RULES,forecastFields=FORECAST_FIELDS,fixedActionLaw=ACTION_LAW,forecastPolicy='original-state reference only',aggregate='mean of five paired bounded signals, then apply once to original math')
    if not a.run: print(json.dumps(plan,indent=2));return 0
    root=ROOT/f"run-{time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())}-{time.time_ns()%1000000000:09}";root.mkdir(parents=True,exist_ok=False)
    H.save(root/'plan.json',plan);report=dict(status='BLOCKED',planSHA256=H.digest(plan),trainingSteps=0,productionAdmitted=False,whitelistModified=False,qualification=False,modelCalls=0);reader=None
    try:
        from tools import nanojev_sc20_closeout as X
        report['mathematicalSources']=X.P.source_hashes()|X.source_hashes();report['nativeLaw']=X.B.S.law_hashes();H.save(root/'report.json',report)
        contexts=C.recover(initial,records,cases,root,context_extractor=extract_context)
        report['forecastContextsSHA256']=H.digest(contexts);report['status']='FORECAST_REPLAY_COMPLETE';H.save(root/'report.json',report)
        from tools import nanojev_ai15_native as N
        from transformers import AutoModelForCausalLM
        torch=N.torch_admit(a);tok=N.reference_tokenizer();s=N.ai14.s
        model=AutoModelForCausalLM.from_pretrained(s.MODEL,revision=s.REVISION,local_files_only=True,trust_remote_code=False,dtype=torch.float32).to(a.device).eval().requires_grad_(False)
        C.need(getattr(model.config,'_commit_hash',None)==s.REVISION,'MODEL_REVISION_DRIFT')
        identity=dict(model=s.MODEL,revision=s.REVISION,tokenizer=N.tok_signature(tok),device=a.device,dtype='float32',torch=torch.__version__);report['identity']=identity
        C.need(identity['model']=='Qwen/Qwen3-0.6B' and identity['revision']=='c1899de289a04d12100db370d81485cdf75e47ca' and identity['tokenizer']=='c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462','SC24A_IDENTITY_DRIFT')
        reader=H.Native(torch,model,tok,a.device,identity);evaluate(reader,cases,contexts,root,report)
    except Exception as e:
        report.update(status='PARTIAL_BLOCKED' if reader and reader.calls else 'BLOCKED',error=f'{type(e).__name__}: {e}',modelCalls=reader.calls if reader else 0);H.save(root/'report.json',report);print('SC24D BLOCKER',report['error'],flush=True)
    print('SC24D RESULT',report['status'],'calls',report['modelCalls'],'REPORT',root/'report.json',flush=True)
    return int(report['status']!='SCALED_SAMPLING_OBSERVATION_COMPLETE')

if __name__=='__main__':raise SystemExit(main())
