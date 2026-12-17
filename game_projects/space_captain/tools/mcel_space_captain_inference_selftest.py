"""Headless multi-seed early-game inference integrity smoke, not a win-rate gate."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import time
import traceback

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SEEDS = (62028417, 62028418, 62028419, 62028420, 62028421)
DEFAULT_CLOCKS = 16
GOODS = ('ore', 'energy', 'food', 'parts', 'equipment')
WAIT = 'wait:-1:-1::'
LOCAL_IMMEDIATE = {'wait', 'route', 'ship', 'cancel-route', 'expand', 'repair', 'recruit', 'relief', 'escort'}
WEIGHTS = {'commerce': {'survival': 1, 'stock': 1.2, 'credits': .1},
           'industry': {'survival': 1, 'capacity': 10, 'stock': .7, 'credits': .12},
           'military': {'survival': 1, 'security': 1, 'fleet': 4, 'credits': .1},
           'ruler': {'survival': 1, 'security': 1, 'credits': .1, 'technology': 2}}
OTHER = {'survival': 1, 'security': 1, 'credits': .1}
AUDIT_ROLES = ('industry', 'military', 'civic')
# Independent transcription of sc29i_economy.js admitted set. Missing admitted
# rows are not proof of a bug: the masked local hypothesis can remove legality.
FORECAST_ADMITTED = frozenset('wait expand repair escort recruit relief route ship cancel-route grant reform research honor refuse mandate move'.split())

class IntegrityError(AssertionError):
    def __init__(self, code, **evidence):
        super().__init__(code)
        self.evidence = evidence

def require(ok, code, **evidence):
    if not ok:
        raise IntegrityError(code, **evidence)

def near(a, b):
    return type(a) in (int, float) and type(b) in (int, float) and math.isfinite(a) and math.isfinite(b) and math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-8)

def reference_metrics(s):
    """Independent transcription of the declared SC29I utility contract."""
    ns=s['systems']; h=next((n for n in ns if n['kind']=='capital'),None)
    if h is None:
        return dict(survival=-10000,capacity=0,security=-10000,stock=0,food=0,energy=0,credits=0,technology=0,fleet=0)
    q=s['polity']; m=s['metrics']; food=h['stock']['food']; energy=h['stock']['energy']
    return dict(survival=20*h['population']-40*m['populationLost']-10*m['shortages']+4*min(food,12)+3*min(energy,8),
                security=2*q['legitimacy']-2*q['unrest']+8*sum(a['role']!='ruler' and a['loyalty']>=50 for a in s['actors'])-100*m['overthrows'],
                capacity=sum(n['capacity'] for n in ns if n['kind']!='capital'),
                stock=sum(min(n['stock'][g],16) for n in ns for g in GOODS),food=food,energy=energy,
                credits=sum(a['credits'] for a in s['actors']),technology=q['technology'],fleet=sum(n['fleet'] for n in ns))

def reference_proposals(legal, f):
    econ=f['economy']; actor=next(a for a in econ['actors'] if a['id']==f['actor']); role=actor['role']
    keys=legal['keys']; orders=dict(zip(keys,legal['orders'])); rows={r['key']:r for r in f['rows']}
    require(len(keys)==len(orders)==len(legal['orders']) and len(rows)==len(f['rows']) and set(rows)<=set(keys) and keys[0]==WAIT and WAIT in rows,'FORECAST_KEYS',keys=keys,forecastKeys=list(rows))
    for k,r in rows.items():
        require(len(r['path'])==f['horizon']+1,'FORECAST_PATH_LENGTH',key=k,length=len(r['path']),horizon=f['horizon'])
    baseline=rows[WAIT]['path']; base=[reference_metrics(x) for x in baseline]; last=base[-1]; proposals={}
    for k,r in rows.items():
        o=orders[k]; kind=o['k']; path=r['path']; vals=[reference_metrics(x) for x in path]
        gates=[]
        if any(x['metrics']['populationLost']>y['metrics']['populationLost'] for x,y in zip(path,baseline)):gates.append('population_loss_vs_wait')
        if any(x['metrics']['overthrows']>y['metrics']['overthrows'] for x,y in zip(path,baseline)):gates.append('overthrow_vs_wait')
        score=sum(sum(weight*(x[field]-y[field]) for field,weight in WEIGHTS.get(role,OTHER).items())/(1.1**i) for i,(x,y) in enumerate(zip(vals,base)))
        if kind=='grant':
            recipient=next(a for a in econ['actors'] if a['id']==o['j'])
            if recipient['role'] in ('commerce','industry') and recipient['credits']<4:score+=12
            else:gates.append('grant_recipient_not_eligible')
        if kind=='expand' and next(n for n in econ['systems'] if n['id']==o['i'])['kind']=='capital':gates.append('capital_expansion_policy')
        if kind=='research':
            if last['food']<3:gates.append('research_food_floor')
            if last['energy']<2:gates.append('research_energy_floor')
            if actor['credits']<18:gates.append('research_credit_floor')
        if kind in ('mandate','honor','refuse'):gates.append('coordination_not_admitted')
        if kind=='recruit':
            if last['fleet']>=3:gates.append('recruit_fleet_threshold')
            if last['food']<3:gates.append('recruit_food_floor')
            if last['energy']<2:gates.append('recruit_energy_floor')
        if kind=='relief':
            if econ['polity']['unrest']<20:gates.append('relief_unrest_threshold')
            if last['food']<3:gates.append('relief_food_floor')
        if kind=='wait':score=0;gates=[]
        feasible=not gates
        cost=max(0,actor['credits']-next(a['credits'] for a in path[0]['actors'] if a['id']==actor['id']))
        proposals[k]=dict(score=score,feasible=feasible,cost=cost,last=vals[-1],gates=gates)
    return actor,orders,proposals

def audit_institution(legal, f, selected, d, context):
    """Explain each native legal alternative, including unforecast candidates.

    Candidate counts and slot counts are separate. A legal candidate omitted by
    the forecast is a coverage observation, not automatically an inference bug.
    """
    actor,orders,ps=reference_proposals(legal,f)
    # Use the actual score for the exact zero/budget boundary; the existing
    # independent checker subsequently verifies it, including allocation.
    ranked={r['id']:r for r in d['ranking']['rows']}
    candidates=[]
    for key,order in orders.items():
        if order['k']=='wait':continue
        kind=order['k']; p=ps.get(key)
        item=dict(key=key,kind=kind)
        if p is None:
            category='outside_forecast_scope' if kind not in FORECAST_ADMITTED else 'admitted_missing_from_local_forecast'
        else:
            actual=ranked.get(key,{})
            item.update(score=actual.get('score'),referenceScore=p['score'],cost=p['cost'],gates=p['gates'],forecastEndpoint=p['last'])
            if not p['feasible']:category='policy_infeasible'
            elif actual.get('score') is None:category='ranking_missing_or_invalid'
            elif actual['score']<=0:category='nonpositive_utility'
            elif p['cost']>actor['credits']:category='positive_over_budget'
            else:category='positive_affordable'
        item['category']=category;item['selected']=key==selected;candidates.append(item)
    cats=Counter(x['category'] for x in candidates)
    if selected!=WAIT:reason='active'
    elif not candidates:reason='no_native_nonwait_action'
    elif cats['positive_affordable']:reason='wait_despite_positive_affordable'
    elif cats['ranking_missing_or_invalid']:reason='ranking_missing_or_invalid'
    elif cats['positive_over_budget']:reason='positive_but_unaffordable'
    elif cats['nonpositive_utility']:reason='no_positive_affordable_utility'
    elif cats['policy_infeasible']:reason='forecasted_actions_infeasible'
    else:reason='all_native_actions_unforecast'
    return dict(context={k:v for k,v in context.items() if k!='decision'},role=actor['role'],selected=selected,reason=reason,
                credits=actor['credits'],baseline=ps[WAIT]['last'],candidateCounts=dict(cats),candidates=candidates)


def summarize_institution_audit(records):
    result={}
    for role in AUDIT_ROLES:
        rows=[r for r in records if r['role']==role]; reasons=Counter(); categories=Counter(); gates=Counter(); kinds={}; examples={}; candidate_examples={}
        for r in rows:
            reasons[r['reason']]+=1;categories.update(r['candidateCounts']);examples.setdefault(r['reason'],{k:v for k,v in r.items() if k!='candidates'})
            for c in r['candidates']:
                k=kinds.setdefault(c['kind'],Counter());k[c['category']]+=1
                if c['selected']:k['selected']+=1
                gates.update(c.get('gates',[]))
                candidate_examples.setdefault(c['kind']+':'+c['category'],dict(context=r['context'],credits=r['credits'],baseline=r['baseline'],candidate=c))
        result[role]=dict(decisions=len(rows),active=reasons['active'],waits=len(rows)-reasons['active'],slotReasons=dict(reasons),candidateCategories=dict(categories),gateReasons=dict(gates),byActionKind={k:dict(v) for k,v in sorted(kinds.items())},examples=examples,candidateExamples=candidate_examples)
    return result


def merge_institution_audits(results):
    merged={}
    for role in AUDIT_ROLES:
        parts=[r['institutionalInactivity'][role] for r in results if role in r.get('institutionalInactivity',{})]
        m={k:sum(p[k] for p in parts) for k in ('decisions','active','waits')}
        for field in ('slotReasons','candidateCategories','gateReasons'):
            c=Counter()
            for p in parts:c.update(p[field])
            m[field]=dict(c)
        by={};examples={};candidate_examples={}
        for p in parts:
            for kind,counts in p['byActionKind'].items():by.setdefault(kind,Counter()).update(counts)
            for k,v in p['examples'].items():examples.setdefault(k,v)
            for k,v in p['candidateExamples'].items():candidate_examples.setdefault(k,v)
        m.update(byActionKind={k:dict(v) for k,v in sorted(by.items())},examples=examples,candidateExamples=candidate_examples)
        merged[role]=m
    return merged


def check_institution(legal, f, selected, d):
    actor,orders,ps=reference_proposals(legal,f)
    require(selected in orders and d['selected']==selected,'INSTITUTION_ILLEGAL_SELECTION',selected=selected)
    rows={r['id']:r for r in d['ranking']['rows']}
    require(len(rows)==len(d['ranking']['rows']) and set(rows)==set(ps),'RANKING_COVERAGE',actual=list(rows),expected=list(ps))
    for k,r in ps.items():
        actual=rows[k]
        require(actual['feasible']==r['feasible'] and (near(actual['score'],r['score']) if r['feasible'] else actual['score'] is None),'SCORE_OR_FEASIBILITY_MISMATCH',key=k,actual=actual,expected=r)
        require(d['conditionalOutcomes'][k]==r['last'],'UTILITY_ENDPOINT_MISMATCH',key=k,actual=d['conditionalOutcomes'][k],expected=r['last'])
    require(d['baseline']==ps[WAIT]['last'],'WAIT_BASELINE_MISMATCH')
    require(set(d['excluded'])==set(orders)-set(ps),'EXCLUSION_REPORT_MISMATCH')
    # Use the actual validated scores for exact tie order (independent sums may round differently).
    ranked=sorted((k for k,r in rows.items() if r['feasible']),key=lambda k:(-rows[k]['score'],k))
    require(d['ranking']['ranking']==ranked and d['ranking']['selected']==(ranked[0] if ranked else None),'RANK_ORDER_MISMATCH')
    alloc=next((k for k in ranked if rows[k]['score']>0 and ps[k]['cost']<=actor['credits']),None)
    require(d['allocation']['selected']==([alloc] if alloc else []) and near(d['allocation']['cost'],ps[alloc]['cost'] if alloc else 0) and near(d['allocation']['value'],rows[alloc]['score'] if alloc else 0),'ALLOCATION_MISMATCH',actual=d['allocation'],expected=alloc)
    recon=sorted(k for k,o in orders.items() if o['k']=='recon' and str(o['i']) not in f['economy']['reports']) if actor['role']=='intelligence' else []
    expected=recon[0] if recon else alloc or WAIT
    require(selected==expected,'SELECTION_MISMATCH',actual=selected,expected=expected)
    return len(ps),len(set(orders)-set(ps))

def check_captain(view,econ,legal,action,decision):
    require(view['legal']==legal['orders'],'CAPTAIN_LEGAL_VIEW_MISMATCH')
    c=view['captain']; p=view['polity']['id']; own={n['id']:n for n in econ['systems']}
    require(action is None or action in view['legal'],'CAPTAIN_ILLEGAL_SELECTION',selected=action)
    require(decision.get('selected')==action,'CAPTAIN_REPORT_MISMATCH',selected=action,decision=decision)
    if action is None:return
    kind=action['kind']; here=c['systemId']
    if kind=='travel':
        edge=next((e for e in view['navigation'] if {e['a'],e['b']}=={here,action['target']}),None)
        require(edge is not None and action['fuel']==edge['fuel'] and action['ticks']==edge['ticks'] and 0<action['fuel']<=c['fuel'],'TRAVEL_COST_MISMATCH',action=action,edge=edge,fuel=c['fuel'])
        if 'returnFuelReserved' in decision:
            costs={frozenset((e['a'],e['b'])):e['fuel'] for e in view['navigation']}; target=action['target']
            depots=[n for n in own.values() if n['capacity']>0 and (n['kind']=='reactor' or n['kind']=='capital' and n['stock']['energy']>=8)]
            reserve=min(((0 if target==n['id'] else costs[frozenset((target,n['id']))])+(0 if n['kind']=='reactor' else 2) for n in depots),default=10**6)
            require(decision['returnFuelReserved']==(action['fuel']+reserve<=c['fuel']),'RETURN_RESERVE_ARITHMETIC',action=action,reserve=reserve,fuel=c['fuel'])
        if 'ranking' in decision:
            r=decision['ranking']; rows=r['rows']; require(all(x['feasible'] and type(x['score']) in (int,float) and math.isfinite(x['score']) for x in rows),'CAPTAIN_NONFINITE_RANK')
            seen={n['id']:n for n in view['systems']}; home=next(n for n in own.values() if n['kind']=='capital')
            existing={n['kind'] for n in own.values() if n['capacity']>0}
            travel={str(a['target']):a for a in view['legal'] if a['kind']=='travel'}
            outputs={'reactor':('energy',2,8),'farm':('food',3,8),'mine':('ore',2,2),'fabricator':('parts',2,3),'shipyard':('equipment',2,4)}
            for x in rows:
                require(x['id'] in travel,'CAPTAIN_RANK_ILLEGAL_TARGET',row=x)
                n=seen.get(int(x['id']),{}); kind=n.get('kind')
                if n.get('level')!='surveyed':value=3
                else:
                    require(c['expedition'] and n.get('owner')==-1 and kind in outputs and kind not in existing and (kind in ('farm','reactor') or {'farm','reactor'}<=existing),'CAPTAIN_RANK_TARGET_MISAPPREHENSION',row=x,observed=n)
                    good,consumption,weight=outputs[kind];value=5*(max(0,1-home['stock'][good]/(4*consumption))+1)*weight
                require(near(x['score'],value-travel[x['id']]['ticks']),'CAPTAIN_SCORE_MISMATCH',row=x,expected=value-travel[x['id']]['ticks'])
            ranked=sorted(rows,key=lambda x:(-x['score'],x['id']))
            require(bool(ranked) and r['ranking']==[x['id'] for x in ranked] and r['selected']==str(action['target'])==ranked[0]['id'] and ranked[0]['score']>=-2,'CAPTAIN_RANK_MISMATCH',ranking=r,action=action)
    elif kind=='refuel':
        require(here in own and 0<action['amount']==min(own[here]['stock']['energy'],24-c['fuel']),'REFUEL_AMOUNT_MISMATCH',action=action,fuel=c['fuel'])
    elif kind in ('load-expedition','colonize'):
        require((not c['expedition'] if kind=='load-expedition' else bool(c['expedition'])),'EXPEDITION_STATE_MISMATCH',action=action)

def check_own_view(state,p,econ):
    expected={n['id']:n for n in state['systems'] if n['owner']==p}; actual={n['id']:n for n in econ['systems']}
    require(actual==expected,'OWN_ECONOMY_VIEW_MISMATCH',polity=p,expected=expected,actual=actual)
    require(econ['actors']==[a for a in state['actors'] if a['p']==p] and econ['polity']==state['polities'][p],'OWN_ACTOR_VIEW_MISMATCH',polity=p)

def projection_differences(expected,live):
    """Only compare own fields included by the forecast, not reset global counters."""
    diffs=[]
    for collection in ('systems','actors'):
        actual={x['id']:x for x in live[collection]}; predicted={x['id']:x for x in expected[collection]}
        if set(actual)!=set(predicted):diffs.append(dict(collection=collection,field='ids',expected=list(predicted),actual=list(actual)))
        for i,x in predicted.items():
            if i not in actual:continue
            for field,value in x.items():
                if actual[i].get(field)!=value:diffs.append(dict(collection=collection,id=i,field=field,expected=value,actual=actual[i].get(field)))
    for field,value in expected['polity'].items():
        if live['polity'].get(field)!=value:diffs.append(dict(collection='polity',field=field,expected=value,actual=live['polity'].get(field)))
    return diffs

def run_seed(seed,clocks,folder,write):
    from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World,digest
    from game_projects.space_captain.tools.mcel_space_captain_origins_intelligence import captain_decision,institution_decision,HORIZON
    counts=Counter(); decisions=Counter(); notes=[]; audit=[]; w=None; ctx={}; inputs=None; started=time.monotonic(); last_progress=started
    result=dict(seed=seed,status='FAIL',counts={},observations={},findings=[],neuralCalls=0)
    try:
        w=World(seed); result['initialDigest']=digest(w.initial)
        for _ in range(clocks):
            for p in range(3):
                ctx=dict(clock=w.state['origins']['clock'],polity=p,stage='captain',stateHash=w.hash)
                inputs=None; v=w.view(p); e=w.native.call('origins-economy',state=w.state,polity=p); inputs=dict(view=v,economy=e); check_own_view(w.state,p,e)
                actual=w.state['origins']['captains'][p];require(all(v['captain'].get(k)==value for k,value in actual.items()),'CAPTAIN_OBSERVATION_MISMATCH',expected=actual,actual=v['captain'])
                legal=w.native.call('captain-legal',state=w.state,polity=p);require(legal['stateHash']==w.hash,'CAPTAIN_STATE_HASH')
                a,d=captain_decision(v,e);ctx.update(action=a,decision=d);check_captain(v,e,legal,a,d);counts['captainDecisions']+=1
                decisions['captain:'+d['reason']]+=1
                if a:
                    before=v['captain']['fuel'];r=w.commit('captain-command',polity=p,action=a)
                    require(r['receipt']['action']==a,'CAPTAIN_RECEIPT_MISMATCH',expected=a,actual=r['receipt'])
                    after=w.state['origins']['captains'][p]['fuel'];delta=-a['fuel'] if a['kind']=='travel' else a['amount'] if a['kind']=='refuel' else 0
                    require(after==before+delta,'CAPTAIN_FUEL_TRANSITION',before=before,after=after,expectedDelta=delta)
            inputs=None;ctx=dict(clock=w.state['origins']['clock'],stage='clock',stateHash=w.hash);w.commit('origins-clock')
            if w.state['origins']['phase']=='institutions':
                for _ in range(18):
                    actor=(w.state['t']+len(w.state['acted']))%18; p=w.state['actors'][actor]['p'];ctx=dict(clock=w.state['origins']['clock'],stage='institution',actor=actor,polity=p,stateHash=w.hash)
                    inputs=None;legal=w.native.call('legal',state=w.state,actor=actor);f=w.native.call('origins-forecast',state=w.state,actor=actor,horizon=HORIZON);inputs=dict(legal=legal,forecast=f)
                    require(legal['stateHash']==f['stateHash']==w.hash and f['actor']==actor and f['horizon']==HORIZON,'FORECAST_STATE_BINDING')
                    check_own_view(w.state,p,f['economy']);key,d=institution_decision(legal,f);ctx.update(action=key,decision=d)
                    native_role=w.state['actors'][actor]['role']
                    require(d['role']==native_role and d['actor']==actor and d['polity']==p,'INSTITUTION_IDENTITY_MISMATCH',nativeRole=native_role,decision=d)
                    if native_role in AUDIT_ROLES:
                        audit.append(audit_institution(legal,f,key,d,dict(ctx,seed=seed)))
                    n,excluded=check_institution(legal,f,key,d);counts['institutionDecisions']+=1;counts['forecastCandidates']+=n;counts['forecastExcludedCandidates']+=excluded;decisions[d['role']+':'+key.split(':')[0]]+=1
                    row=next((r for r in f['rows'] if r['key']==key),None)
                    r=w.commit('apply',actor=actor,key=key,keys=legal['keys']);require(r['receipt']['key']==key and r['receipt']['actor']==actor,'INSTITUTION_RECEIPT_MISMATCH',receipt=r['receipt'])
                    if row and key.split(':')[0] in LOCAL_IMMEDIATE:
                        live=w.native.call('origins-economy',state=w.state,polity=p);diff=projection_differences(row['path'][0],live)
                        require(not diff,'LOCAL_IMMEDIATE_FORECAST_MISMATCH',differences=diff);counts['immediateNativeComparisons']+=1
                    # One independently executed native wait-only round per seed. The local
                    # hypothesis hides rivals, so differences after tick are review evidence,
                    # not proof of a bug in the conditional forecast.
                    if row and key.split(':')[0] in LOCAL_IMMEDIATE and not counts['conditionalRoundProbes']:
                        s=w.state;h=w.hash
                        while len(s['acted'])<18:
                            other=(s['t']+len(s['acted']))%18;v=w.native.call('legal',state=s,actor=other)
                            require(v['keys'][0]==WAIT,'PROBE_WAIT_MISSING',actor=other)
                            rr=w.native.call('apply',state=s,stateHash=h,actor=other,key=WAIT,keys=v['keys']);s=rr['state'];h=rr['stateHash']
                        rr=w.native.call('tick',state=s,stateHash=h);live=w.native.call('origins-economy',state=rr['state'],polity=p)
                        diff=projection_differences(row['path'][1],live);counts['conditionalRoundProbes']+=1
                        if diff:notes.append(dict(code='CONDITIONAL_ROUND_DIFFERENCE_REVIEW',context={k:v for k,v in ctx.items() if k!='decision'},differences=diff))
                inputs=None;ctx=dict(clock=w.state['origins']['clock'],stage='tick',stateHash=w.hash);w.commit('tick')
            if time.monotonic()-last_progress>=60:
                print('SC30D2 PROGRESS',seed,w.state['origins']['clock'],'/',clocks,json.dumps(dict(counts)),flush=True);last_progress=time.monotonic()
        inputs=None;ctx=dict(stage='replay',clock=w.state['origins']['clock'],stateHash=w.hash);verified=w.replay();require(verified==len(w.records),'REPLAY_COUNT_MISMATCH',verified=verified,transitions=len(w.records))
        require(counts['captainDecisions']==3*clocks and counts['institutionDecisions']==18*(clocks//4) and counts['forecastCandidates']>0 and counts['immediateNativeComparisons']>0 and counts['conditionalRoundProbes']==1,'INSUFFICIENT_COVERAGE',counts=dict(counts))
        require(all(sum(r['role']==role for r in audit)==3*(clocks//4) for role in AUDIT_ROLES),'INSTITUTIONAL_AUDIT_COVERAGE')
        result.update(status='PASS_WITH_REVIEW' if notes else 'PASS',replayVerified=verified,transitions=len(w.records),finalDigest=digest(w.state))
    except Exception as exc:
        result['findings'].append(dict(code=str(exc) if isinstance(exc,IntegrityError) else 'EXECUTION_ERROR',context=ctx,evidence=getattr(exc,'evidence',{}),error=f'{type(exc).__name__}: {exc}',traceback=traceback.format_exc()))
    finally:
        result.update(counts=dict(counts),observations=dict(decisions),review=notes,elapsedSeconds=time.monotonic()-started,institutionalInactivity=summarize_institution_audit(audit))
        if w is not None:
            try:
                if result['status']=='FAIL':
                    write(folder/'failure-state.json',w.state);write(folder/'failure-journal.json',w.records)
                    if inputs is not None:write(folder/'failure-inputs.json',inputs)
            finally:w.close()
        write(folder/'institutional-inactivity.json',audit)
        write(folder/'report.json',result)
    return result

def run_suite(folder,seeds=DEFAULT_SEEDS,clocks=DEFAULT_CLOCKS,*,runner=run_seed,writer=None):
    if len(seeds)<2 or len(set(seeds))!=len(seeds) or clocks<4:raise ValueError('At least two distinct seeds and four clocks required')
    if writer is None:
        from game_projects.space_captain.mcel_space_captain_play import atomic_json as writer
    folder.mkdir(parents=True,exist_ok=True)
    paths=('game_projects/space_captain/tools/mcel_space_captain_inference_selftest.py','game_projects/space_captain/tools/mcel_space_captain_origins_intelligence.py','game_projects/space_captain/tools/mcel_space_captain_origins_smoke.py','nanojev/tools/sc29a_origins.js','nanojev/tools/sc29i_economy.js','nanojev/tools/sc29b_mathematics.py','game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js')
    report=dict(schema='sc30d2.inference-selftest.v1',institutionalAuditSchema='sc30d3.institutional-inactivity.v1',institutionalAuditScope='Native legal action and local forecast coverage; declared policy gates and budget; not a strategy or missing-native-rule qualification.',status='RUNNING',seeds=list(seeds),clocks=clocks,results=[],neuralCalls=0,productionAdmitted=False,earlyIntelligenceQualified=False,gameDesignQualified=False,scope='Code and declared-policy consistency only; no survival, rank, expansion, or victory threshold.',sources={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths if (ROOT/p).is_file()})
    writer(folder/'report.json',report);print('SC30D2 REPORT',folder/'report.json',flush=True)
    for seed in seeds:
        sub=folder/f'seed-{seed}';sub.mkdir(exist_ok=True);print('SC30D2 SEED',seed,'START',flush=True)
        try:r=runner(seed,clocks,sub,writer)
        except Exception as exc:r=dict(seed=seed,status='FAIL',counts={},findings=[dict(code='HARNESS_ERROR',error=f'{type(exc).__name__}: {exc}',traceback=traceback.format_exc())]);writer(sub/'report.json',r)
        report['results'].append(r);report['institutionalInactivity']=merge_institution_audits(report['results']);writer(folder/'report.json',report);print('SC30D2 SEED',seed,r['status'],json.dumps(r.get('counts',{})),flush=True)
    counts=Counter()
    for r in report['results']:counts.update(r.get('counts',{}))
    report.update(counts=dict(counts),seedsCompleted=len(report['results']),failedSeeds=[r['seed'] for r in report['results'] if r['status']=='FAIL'],reviewSeeds=[r['seed'] for r in report['results'] if r['status']=='PASS_WITH_REVIEW'])
    report['status']='FAIL' if report['failedSeeds'] else 'PASS_WITH_REVIEW' if report['reviewSeeds'] else 'PASS'
    writer(folder/'report.json',report);print('SC30D2',report['status'],folder/'report.json',flush=True)
    for role,m in report['institutionalInactivity'].items():print('SC30D3',role,json.dumps({k:m[k] for k in ('decisions','active','waits','slotReasons','candidateCategories','gateReasons','byActionKind')}),flush=True)
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seeds',nargs='+',type=int,default=DEFAULT_SEEDS);p.add_argument('--clocks',type=int,default=DEFAULT_CLOCKS);a=p.parse_args(argv)
    if len(a.seeds)<2 or len(set(a.seeds))!=len(a.seeds) or a.clocks<4:p.error('At least two distinct seeds and four clocks required')
    folder=ROOT/'runtime/reports/space-captain/SC30D2-inference-selftest'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    return int(run_suite(folder,a.seeds,a.clocks)['status']=='FAIL')

if __name__=='__main__':raise SystemExit(main())
