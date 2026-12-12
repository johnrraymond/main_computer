"""SC25A: one native round, same-state 5-scale paired shim observations.
Research-only plus-arm execution within the existing mathematical frontier.
"""
from __future__ import annotations
import argparse
import json
import math
import statistics
import time
from collections import Counter
from pathlib import Path

from tools import nanojev_sc24d_scaled_pair_sampling as D
from tools import nanojev_sc20_closeout as X

C, H = D.C, D.H
G, B = X.C, X.B
ROOT = D.ROOT.parent / 'SC25A-single-round'
GAIN = 20
SEED = 62028411
# Extra native actions not exercised in the SC24D sample. Original projector
# remains untouched for its original action families.
EXTRA = {'offer': ('fleet','territory','population'),
         'move': ('fleet','energy','territory','population'),
         'escort': ('fleet','territory','population'),
         'cancel-route': ('capacity','population','food','energy')}
MEANINGS = {**C.ACTIONS, 'cancel-route': 'Cancel an existing recurring goods route.'}


def need(ok, message):
    C.need(ok, message)


def cases_for(view, d, obs):
    keys, scores = view['keys'], d['scores']
    ids = list(d.get('eligibleFinalists', [0]))
    need(len(keys)==len(scores) and all(math.isfinite(v) for v in scores), 'SCORE_SHAPE')
    inc = max(range(len(keys)), key=scores.__getitem__)
    need(ids and len(ids)==len(set(ids)) and all(type(i) is int and 0<=i<len(keys) for i in ids) and inc in ids, 'FRONTIER_DRIFT')
    safe = d.get('securityEligible')
    need(safe is None or set(ids)<=set(safe), 'SECURITY_DRIFT')
    a=obs['actor']; out=[]
    for j in sorted(i for i in ids if i!=inc):
        gap=scores[inc]-scores[j]
        out.append(dict(id=f'A{a["id"]:02}-X{inc}-Y{j}', actor=a['id'], role=a['role'], objective=a['objective'],
            xIndex=inc,yIndex=j,x=keys[inc],y=keys[j],xScore=scores[inc],yScore=scores[j],
            mathGap=gap, mathProbabilityX=C.sigmoid(gap/C.T), eligibleCount=len(ids),
            family=' / '.join(sorted({view['orders'][i]['k'] for i in (inc,j)}))))
    return out


def forecasts(c, d):
    by={f['index']:f for f in d['finalists']}; result={}
    for arm,i in (('x',c['xIndex']),('y',c['yIndex'])):
        paths=by[i]['paths']; need(len(paths)==2,'FORECAST_HYPOTHESES')
        result[arm]=[]
        for h in paths:
            trace=h['trace']; need(len(trace)==5,'FORECAST_HORIZON')
            rows=[]
            for tick,t in enumerate(trace[1:],1):
                need(all(type(t[k]) in (int,float) and math.isfinite(t[k]) for k in C.FIELDS),'FORECAST_NONFINITE')
                rows.append([tick,*[t[k] for k in C.FIELDS]])
            result[arm].append(dict(hypothesis=h['responseHypothesis'],checkpoints=rows))
    return result


def semantic(paths):
    """Conservative donor-specific proxy; not a strategic correctness label."""
    x,y=paths['x'],paths['y']; f=1+C.FIELDS.index('fleet'); p=1+C.FIELDS.index('population')
    need([h['hypothesis'] for h in x]==[h['hypothesis'] for h in y],'HYPOTHESIS_ALIGNMENT')
    df=[]; dp=[]
    for a,b in zip(x,y):
        for r,s in zip(a['checkpoints'],b['checkpoints']):
            df.append(r[f]-s[f]);dp.append(r[p]-s[p])
    def higher(v): return all(t>=0 for t in v) and any(t>0 for t in v)
    def lower(v): return higher([-t for t in v])
    if higher(df) and lower(dp): label,expected='fleet-population-tradeoff',1
    elif lower(df) and higher(dp): label,expected='fleet-population-tradeoff',-1
    elif not any(df) and not any(dp): label,expected='no-measured-axis-difference',None
    else: label,expected='mixed-or-one-axis',None
    return dict(label=label,expectedPlusDirection=expected,fleetDelta=df,populationDelta=dp)


def extended_context(c,view,obs,paths):
    """Explicit new-family projection, only when SC24D lacks an action rule."""
    orders=[view['orders'][c[k+'Index']] for k in ('x','y')]
    kinds={o['k'] for o in orders}
    need(kinds<=MEANINGS.keys() and kinds<=(D.RULES.keys()|EXTRA.keys()),'UNDECLARED_ACTION '+str(kinds))
    actor=obs['actor']; polity=obs['polity']; fixed={'actor':D.pick(actor,('role','objective')),'systems':{},'recipients':{}}
    values={}
    def add(k,v,limit=None):
        if v is None:
            if k not in fixed.setdefault('unknown',[]):fixed['unknown'].append(k)
            return
        need(D.numeric(v) and (limit is None or v<=limit),'INVALID_OBSERVATION '+k)
        item=dict(value=v,upperBound=limit)
        need(k not in values or values[k]==item,'DUPLICATE_PROJECTION_DRIFT');values[k]=item
    add('institution.credits',actor.get('credits'))
    for o in orders:
        kind=o['k']
        if kind in ('relief','reform'):
            add('polity.unrest',polity.get('unrest'),100);fixed['legitimacy']=polity.get('legitimacy')
        if kind=='research':fixed['technology']=polity.get('technology')
        if kind=='expand':
            own=[s for s in obs['systems'] if s['owner']==actor['p']]
            fixed['ownCapacity']=sum(s['capacity'] for s in own);fixed['ownActiveProjects']=sum(s.get('project') is not None for s in own)
        if kind=='offer':
            fixed['diplomacy']={k:obs.get(k) for k in ('pacts','offers')};fixed['legitimacy']=polity.get('legitimacy')
        if kind=='grant':
            recipient=next(a for a in obs['actors'] if a['id']==o['j']);key=str(recipient['id']);fixed['recipients'][key]=D.pick(recipient,('role','objective'))
            loyalty=recipient.get('loyalty');add(f'recipient.{key}.loyaltyDeficit',None if loyalty is None else 100-loyalty,100)
        if kind in ('wait','offer','grant','research','reform'):continue
        if kind=='cancel-route':
            fixed['routes']=obs.get('routes');continue
        ids=[o['i']]+([o['j']] if kind in ('route','ship','move') else [])
        if kind in ('route','ship','move'):
            i,j=ids; lane=next(l for l in obs['links'] if {l['a'],l['b']}=={i,j})
            fixed.setdefault('lanes',{})[f'{min(i,j)}:{max(i,j)}']=D.pick(lane,('a','b','capacity'))
        for i in ids:
            s=obs['systems'][i];need(s['id']==i,'SYSTEM_ID_DRIFT')
            target=fixed['systems'].setdefault(str(i),D.pick(s,('owner','kind','blockaded')))
            if kind in ('expand','route','ship'):target.update(D.pick(s,('capacity','population')))
            if kind=='expand':target.update(D.pick(s,('damage','project')))
            if kind=='relief':target['population']=s.get('population')
            if kind in ('recruit','move','escort'):target['fleet']=s.get('fleet')
            if kind in ('expand','recruit','move','escort'):
                neighbors={l['b'] if l['a']==i else l['a'] for l in obs['links'] if i in (l['a'],l['b'])}
                target['adjacentForeign']=[D.pick(obs['systems'][j],('id','owner','fleet','observedAt','verified')) for j in sorted(neighbors) if obs['systems'][j]['owner']!=actor['p']]
            if kind in ('route','ship'):target['activeRoutes']=sum(r['i']==i or r['j']==i for r in obs['routes'])
            if kind=='recon':
                target['verified']=s.get('verified');at=s.get('observedAt');add(f'system.{i}.intelligenceAge',None if at is None else obs['t']-at);add(f'system.{i}.observedFleet',s.get('fleet'))
            else:
                goods=set(D.RULES.get(kind,('energy',) if kind in ('move','escort') else ()))
                if kind in ('route','ship'):goods.add(o['g'])
                for good in sorted(goods):add(f'system.{i}.stock.{good}',(s.get('stock') or {}).get(good))
    fields=[k for k in C.FIELDS if k in set(D.SECURITY).union(*(D.FORECAST_FIELDS.get(kind,EXTRA.get(kind,())) for kind in kinds))]
    opts={}
    for arm,o in zip(('x','y'),orders):
        opts[arm]=dict(order=o,meaning=MEANINGS[o['k']],fixedLaw=D.ACTION_LAW.get(o['k']),referenceForecast=[dict(hypothesis=h['hypothesis'],checkpoints=[[r[0],*[r[1+C.FIELDS.index(k)] for k in fields]] for r in h['checkpoints']]) for h in paths[arm]])
    need(values and any(v['value']>0 for v in values.values()),'NO_VARYING_OBSERVED_QUANTITY')
    return dict(fixed=fixed,scalable=values,forecastFields=fields,**opts)


def project(c,view,d,obs,paths):
    kinds={view['orders'][c[k+'Index']]['k'] for k in ('x','y')}
    if kinds<=D.RULES.keys():
        # Live planner/observation, not an archive claim; native replay is checked
        # by campaign after execution. Preserve SC24D projection exactly.
        record=dict(keys=view['keys'],scores=d['scores'],detail=dict(observationHash=d['observationHash'],eligible=d['eligibleFinalists'],securityEligible=d['securityEligible']))
        return D.extract_context(c,record,view,d,obs)
    return extended_context(c,view,obs,paths)


class Sampling:
    def __init__(self,reader,root):
        self.reader=reader;self.root=root;self.details=[];self.controls=[];self.decisions=[];self.intervention=None

    def sample(self,c,ctx,axis):
        reader=self.reader; rows={}; samples=[]; prompts={(w,rev):D.prompt(c,ctx,w,rev) for w in D.W for rev in (False,True)}
        # SC24D wording refers to archived circumstances: here the original is
        # the actual pre-action state. All arms receive byte-identical prompts.
        prompts={k:q.replace('original archived circumstances','original pre-action circumstances') for k,q in prompts.items()}
        distinct=len({H.digest(D.scaled(ctx,w)) for w in D.W})
        need(distinct==5,'INSUFFICIENT_DISTINCT_SCALES '+c['id'])
        H.save(self.root/'contexts'/f'{c["id"]}.json',dict(case=c,context=ctx,axis=axis,prompts=[dict(W=w,forward=prompts[w,False],reverse=prompts[w,True]) for w in D.W]))
        for level in (0,1,-1):
            if level==1 and self.intervention is None:
                self.intervention=reader.prepare();H.save(self.root/'intervention.json',self.intervention)
            for w in D.W:
                for rev in (False,True):
                    q=prompts[w,rev];z=reader.forward(q,level);a,b=z['logits'];mass=z['choiceProbabilityMass']
                    need(all(math.isfinite(v) for v in (a,b,mass)) and 0<=mass<=1,'INVALID_LOGIT_ROW')
                    row=dict(z,id=c['id'],W=w,level=level,reverse=rev,marginX=b-a if rev else a-b,promptSHA256=H.digest(q))
                    if level:need(all(row[k]==rows[w,0,rev][k] for k in ('inputSHA256','labelTokenIDs','promptSHA256')),'INPUT_DRIFT')
                    rows[w,level,rev]=row
                    with (self.root/'predictions.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(row,allow_nan=False)+'\n')
        for w in D.W:
            margins={arm:statistics.mean(rows[w,level,rev]['marginX'] for rev in (False,True)) for arm,level in D.ARMS.items()}
            arms=D.readout(c['mathProbabilityX'],margins,GAIN)
            diagnostics={arm:dict(orderMargins=[rows[w,level,rev]['marginX'] for rev in (False,True)],choiceMass=[rows[w,level,rev]['choiceProbabilityMass'] for rev in (False,True)]) for arm,level in D.ARMS.items()}
            samples.append(dict(W=w,margins=margins,diagnostics=diagnostics,arms=arms,**D.contrast(arms)))
        agg={arm:D.bounded_signal(c['mathProbabilityX'],statistics.mean(s['arms'][arm]['signal'] for s in samples)) for arm in D.ARMS}
        contrast=D.contrast(agg);directions=[s['plusDirection'] for s in samples];expected=axis['expectedPlusDirection']
        detail=dict(c,axis=axis,samples=samples,aggregate=dict(arms=agg,**contrast),distinctPromptStates=distinct,
            allFiveOpposed=all(s['opposedRequested'] for s in samples),consistentDirection=len(set(directions))==1 and directions[0]!=0,
            semanticAligned=None if expected is None else contrast['opposedRequested'] and contrast['plusDirection']==expected,
            semanticAlignedAllFive=None if expected is None else all(s['opposedRequested'] and s['plusDirection']==expected for s in samples),
            expectedPairScoreDeficit={arm:c['mathGap']*v['probabilityY'] for arm,v in agg.items()},
            clippedArms=[arm for arm,v in agg.items() if abs(v['requestedShift']-v['appliedShift'])>1e-12])
        self.details.append(detail);H.save(self.root/'pair-observations.json',self.details)
        control=(prompts[100,False],rows[100,0,False])
        self.controls=[control] if not self.controls else [self.controls[0],control]
        print('SC25A PAIR',c['id'],c['role'],c['family'],'opposed',detail['allFiveOpposed'],'semantic',detail['semanticAligned'],'calls',reader.calls,flush=True)
        return detail

    def restore(self):
        out=[]
        for q,before in self.controls:
            z=self.reader.forward(q,0);need(all(z[k]==before[k] for k in ('inputSHA256','labelTokenIDs')),'RESTORE_INPUT_DRIFT')
            err=max(abs(a-b) for a,b in zip(z['logits'],before['logits']));out.append(dict(id=before['id'],maxLogitDelta=err,exact=err==0,withinTolerance=err<=1e-5))
        self.reader.assert_frozen();need(self.reader.calls==30*len(self.details)+(2 if self.details else 0)+len(out),'FORWARD_COUNT_DRIFT')
        return out


def choose(scores,inc,pairs,arm):
    # Every challenger was compared to the same incumbent; do not invent a
    # multiclass probability distribution. Among strict pairwise winners, use
    # the largest preference for Y, then the original score and native index.
    viable=[p for p in pairs if p['aggregate']['arms'][arm]['probabilityY']>.5]
    return max(viable,key=lambda p:(p['aggregate']['arms'][arm]['probabilityY'],scores[p['yIndex']],-p['yIndex']))['yIndex'] if viable else inc


def summarize(details):
    n=len(details);semantic_rows=[p for p in details if p['semanticAligned'] is not None]
    unchanged=[p for p in details if p['axis']['label']=='no-measured-axis-difference']
    return dict(pairs=n,opposedRequested=sum(p['aggregate']['opposedRequested'] for p in details),opposedApplied=sum(p['aggregate']['opposedApplied'] for p in details),
        allFiveOpposed=sum(p['allFiveOpposed'] for p in details),consistentAllFive=sum(p['allFiveOpposed'] and p['consistentDirection'] for p in details),
        majorityReversals=sum(p['aggregate']['opposedMajority'] for p in details),semanticTestable=len(semantic_rows),semanticAligned=sum(p['semanticAligned'] for p in semantic_rows),semanticAlignedAllFive=sum(p['semanticAlignedAllFive'] for p in semantic_rows),
        noMeasuredAxisDifference=len(unchanged),meanSeparationOnNoAxisDifferencePP=statistics.mean(p['aggregate']['separationPP'] for p in unchanged) if unchanged else None,
        meanSeparationPP=statistics.mean(p['aggregate']['separationPP'] for p in details) if n else None,
        clippedPairs=sum(bool(p['clippedArms']) for p in details),choiceMassBelowOnePercent=sum(v<.01 for p in details for s in p['samples'] for diag in s['diagnostics'].values() for v in diag['choiceMass']))


def live(reader,root,seed,scenario,arm,report):
    sampling=Sampling(reader,root);(root/'contexts').mkdir();planner=X.planner_for('relative');g=G.Game()
    def planning(w,model):
        view,d=planner(w,model);obs=g.call('view',state=w.state,actor=w.actor)
        need(obs['actor']['id']==w.actor,'OBSERVATION_ACTOR_DRIFT')
        if not sampling.decisions and (root/'control/initial.json').is_file():
            need(w.state==json.loads((root/'control/initial.json').read_text(encoding='utf-8')),'MATCHED_INITIAL_STATE_DRIFT')
        return view,dict(d,sc25Cases=cases_for(view,d,obs),sc25View=view,sc25Observation=obs)
    def scorer(d,caps,actor):
        before=reader.calls; scores=list(d['scores']);inc=max(range(len(scores)),key=scores.__getitem__);pairs=[]
        for c in d['sc25Cases']:
            paths=forecasts(c,d);ctx=project(c,d['sc25View'],d,d['sc25Observation'],paths)
            pairs.append(sampling.sample(c,ctx,semantic(paths)))
        winners={k:choose(scores,inc,pairs,k) for k in D.ARMS};winner=winners[arm] if arm!='math' else inc
        need(winner in d.get('eligibleFinalists',[0]) and (d.get('securityEligible') is None or winner in d['securityEligible']),'SELECTION_OUTSIDE_AUTHORITY')
        receipt=dict(actor=actor,role=d['sc25Observation']['actor']['role'],eligible=d.get('eligibleFinalists',[0]),incumbent=inc,winners=winners,appliedWinner=winner,pairs=[p['id'] for p in pairs],
            mathScoreDeficit={k:scores[inc]-scores[v] for k,v in winners.items()},appliedMathScoreDeficit=scores[inc]-scores[winner])
        sampling.decisions.append(receipt);H.save(root/'decision-observations.json',sampling.decisions);H.save(root/'pair-observations.json',sampling.details)
        if winner!=inc:scores[winner]=max(scores)+1.
        print('SC25A DECISION',actor,'eligible',len(receipt['eligible']),'pairs',len(pairs),'winners',winners,'applied',winner,flush=True)
        return scores,receipt,reader.calls-before
    try:
        result=G.campaign(root/'experiment',scenario,seed,1,4,arm,planner=planning,scorer=scorer)
    finally:g.close()
    need(len(sampling.decisions)==6 and {d['actor'] for d in sampling.decisions}==set(range(6)),'ROUND_COVERAGE_DRIFT')
    need(sum(len(d['eligible'])-1 for d in sampling.decisions)==len(sampling.details),'PAIR_COVERAGE_DRIFT')
    need(result['replayTransitions']==19 and result['modelCalls']==reader.calls,'CAMPAIGN_ACCOUNTING_DRIFT')
    need(bool(sampling.details),'NO_ELIGIBLE_COMPARISONS')
    restore=sampling.restore();details=sampling.details
    report.update(status='ROUND_OBSERVATION_COMPLETE' if all(r['withinTolerance'] for r in restore) else 'RESTORATION_NOT_MET',
        decisions=sampling.decisions,details=details,summary=summarize(details),byRole={k:summarize([p for p in details if p['role']==k]) for k in sorted({r['role'] for r in sampling.decisions})},
        byFamily={k:summarize([p for p in details if p['family']==k]) for k in sorted({r['family'] for r in details})},restore=restore,modelCalls=reader.calls,
        campaignModelCalls=result['modelCalls'],experiment={k:v for k,v in result.items() if k!='finalState'},qualification=False)
    return result


def load_reader(a):
    from tools import nanojev_ai15_native as N
    from transformers import AutoModelForCausalLM
    torch=N.torch_admit(a);tok=N.reference_tokenizer();s=N.ai14.s
    model=AutoModelForCausalLM.from_pretrained(s.MODEL,revision=s.REVISION,local_files_only=True,trust_remote_code=False,dtype=torch.float32).to(a.device).eval().requires_grad_(False)
    need(getattr(model.config,'_commit_hash',None)==s.REVISION,'MODEL_REVISION_DRIFT')
    identity=dict(model=s.MODEL,revision=s.REVISION,tokenizer=N.tok_signature(tok),device=a.device,dtype='float32',torch=torch.__version__)
    need(identity['model']=='Qwen/Qwen3-0.6B' and identity['revision']=='c1899de289a04d12100db370d81485cdf75e47ca' and identity['tokenizer']=='c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462','SC24A_IDENTITY_DRIFT')
    return H.Native(torch,model,tok,a.device,identity)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--seed',type=int,default=SEED);p.add_argument('--scenario',choices=G.SCENARIOS,default='directed');p.add_argument('--arm',choices=('math','neutral','plus','minus'),default='plus');a=p.parse_args(argv)
    plan=dict(schema='nanojev.sc25a.single-round.v1',seed=a.seed,scenario=a.scenario,rounds=1,width=4,arm=a.arm,W=list(D.W),gain=GAIN,temperature=C.T,alpha=C.ALPHA,donors=H.DONORS,layer=H.LAYER,strength=H.STRENGTH,subjectActors=list(range(6)),comparison='each eligible challenger versus mathematical incumbent',referenceForecast='original pre-action state only',control='matched one-round mathematics only',productionAdmitted=False,qualification=False,sourceSHA256={Path(m.__file__).name:C.sha(Path(m.__file__)) for m in (D,C,H,X,G)},runnerSHA256=C.sha(Path(__file__)))
    if not a.run:print(json.dumps(plan,indent=2));return 0
    root=ROOT/f"run-{time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())}-{time.time_ns()%1000000000:09}";root.mkdir(parents=True,exist_ok=False)
    report=dict(status='BLOCKED',planSHA256=H.digest(plan),trainingSteps=0,productionAdmitted=False,whitelistModified=False,qualification=False,modelCalls=0);reader=None
    H.save(root/'plan.json',plan);H.save(root/'report.json',report)
    try:
        report['mathematicalSources']=X.P.source_hashes()|X.source_hashes();report['nativeLaw']=B.S.law_hashes();H.save(root/'report.json',report)
        print('SC25A CONTROL ROUND',a.seed,a.scenario,flush=True)
        base=G.campaign(root/'control',a.scenario,a.seed,1,4,'math',planner=X.planner_for('relative'))
        need(base['modelCalls']==0 and base['replayTransitions']==19,'CONTROL_REPLAY_DRIFT')
        report['control']={k:v for k,v in base.items() if k!='finalState'};report['status']='CONTROL_COMPLETE';H.save(root/'report.json',report)
        reader=load_reader(a);report['identity']=reader.identity;H.save(root/'report.json',report)
        result=live(reader,root,a.seed,a.scenario,a.arm,report)
        H.save(root/'report.json',report)
        need(json.loads((root/'control/initial.json').read_text(encoding='utf-8'))==json.loads((root/'experiment/initial.json').read_text(encoding='utf-8')),'MATCHED_INITIAL_STATE_DRIFT')
        report['outcomeComparison']=G.comparisons([base,dict(result,policy='shim-'+a.arm)])
    except Exception as e:
        report.update(status='PARTIAL_BLOCKED' if reader and reader.calls else 'BLOCKED',error=f'{type(e).__name__}: {e}',modelCalls=reader.calls if reader else 0)
        print('SC25A BLOCKER',report['error'],flush=True)
    H.save(root/'report.json',report);print('SC25A SUMMARY',report.get('summary'),flush=True);print('SC25A RESULT',report['status'],'calls',report['modelCalls'],'REPORT',root/'report.json',flush=True)
    return int(report['status']!='ROUND_OBSERVATION_COMPLETE')

if __name__=='__main__':raise SystemExit(main())
