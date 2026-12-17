"""SC29I observation-only, mathematical early civilization policy.
Conditional own-economy forecasts execute the native recipes and route laws.
This is a candidate policy, not full L27 or established-game qualification.
"""
from __future__ import annotations
import argparse, json, hashlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from nanojev.tools import sc29b_mathematics as M
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World, digest
from game_projects.space_captain.mcel_space_captain_play import atomic_json

ROOT=Path(__file__).resolve().parents[3]
GOODS=('ore','energy','food','parts','equipment')
OUTPUT={'reactor':'energy','farm':'food','mine':'ore','fabricator':'parts','shipyard':'equipment'}
HORIZON=4

def cost_map(view):
    return {frozenset((e['a'],e['b'])):e['fuel'] for e in view['navigation']}

def captain_decision(view,economy):
    """B2/D2 exploration; E1-inspired priority for observed economic shortages.
    Colony value is conditional on the native recipe, not hidden system kind.
    """
    legal=view['legal'];c=view['captain'];here=c['systemId'];fuel=c['fuel'];p=view['polity']['id']
    if not legal:return None,{'reason':'busy-or-no-legal-order'}
    own={n['id']:n for n in economy['systems']};home=next(n for n in own.values() if n['kind']=='capital');home_id=home['id']
    seen={n['id']:n for n in view['systems']};costs=cost_map(view);routes={(min(l['a'],l['b']),max(l['a'],l['b'])) for l in economy['links']}
    def distance(a,b):return 0 if a==b else costs[frozenset((a,b))]
    def act(kind,target=None):return next((a for a in legal if a['kind']==kind and (target is None or a['target']==target)),None)
    def result(a,reason,**extra):return a,dict(reason=reason,selected=a,**extra)
    def travel(to):return act('travel',to)
    reactors=[n for n in own.values() if n['kind']=='reactor' and n['capacity']>0]
    existing={n['kind'] for n in own.values() if n['capacity']>0}
    def value(kind):
        if kind not in OUTPUT:return 0
        good=OUTPUT[kind];consumption={'energy':2,'food':3,'ore':2,'parts':2,'equipment':2}[good]
        # Missing productive specialization is worth more when home reserve is low.
        return (max(0,1-home['stock'][good]/(HORIZON*consumption))+1)*({'energy':8,'food':8,'ore':2,'parts':3,'equipment':4}[good]) if kind not in existing else 0
    # Initial expedition is finite. Reserve its two equipment units for food/energy
    # unless those specializations already exist. No unknown resource type is assumed.
    def settle_value(n):
        k=n.get('kind');v=value(k)
        return v if (k in ('farm','reactor') or {'farm','reactor'}<=existing) else 0
    live_depots=[n['id'] for n in own.values() if n['capacity']>0 and (n['kind']=='reactor' or (n['kind']=='capital' and n['stock']['energy']>=8))]
    def reserve(dest):return min((distance(dest,i)+(0 if own[i]['kind']=='reactor' else 2) for i in live_depots),default=10**6)
    def safe(a):
        if not a:return False
        # Direct Euclidean travel with rounded equal fuel/time costs: indirect
        # paths cannot improve this cost (triangle inequality).
        return M.navigation(2,[dict(a=here,b=a['target'],ticks=a['ticks'],fuel=a['fuel'])],here,a['target'],fuel,a['ticks'],reserve(a['target']))['selected'] is not None
    # Refuel at a productive depot; don't remove the last units from a farm.
    refuel=act('refuel')
    if refuel and here in own and own[here]['kind']=='reactor' and fuel<18:return result(refuel,'reactor-resupply')
    if refuel and here==home_id and fuel<(18 if not reactors else 10) and home['stock']['energy']-refuel['amount']>=8:return result(refuel,'home-resupply-before-mission')
    survey=act('survey')
    if survey:return result(survey,'C1-survey-on-arrival')
    n=seen.get(here,{})
    if c.get('expedition') and settle_value(n)>0:
        for kind in ('colonize','claim'):
            a=act(kind)
            if a:return result(a,'E1-observed-supply-deficit',value=settle_value(n),kind=n.get('kind'))
    pack={'ore':2,'energy':4,'food':4,'parts':2,'equipment':2}
    need_pack=not c.get('expedition') and not {'farm','reactor'}<=existing and home['population']>1 and all(home['stock'][g]>=v for g,v in pack.items())
    if need_pack and here!=home_id:
        a=travel(home_id)
        if a and (safe(a) or home['stock']['energy']>=8):return result(a,'return-for-expedition')
    # Connect known productive colonies to the home and each other. The lane
    # comes from a real captain journey; no fictitious route appears in state.
    if here in own and own[here]['capacity']>0:
        links=[]
        for i,x in own.items():
            if i==here or x['capacity']==0 or tuple(sorted((here,i))) in routes:continue
            if {own[here]['kind'],x['kind']} in ({'capital','reactor'},{'capital','farm'},{'reactor','farm'}):
                a=travel(i)
                if safe(a) or a and i in live_depots and own[i]['kind']=='reactor':links.append(a)
        if links:return result(min(links,key=lambda a:(a['fuel'],a['target'])),'establish-real-supply-lane')
    load=act('load-expedition')
    if load and (not {'farm','reactor'}<=existing or any(settle_value(n)>0 and n.get('owner')==-1 for n in seen.values())):return result(load,'load-finite-expedition')
    candidates=[];actions={}
    for a in legal:
        if a['kind']!='travel':continue
        i=a['target'];n=seen.get(i,{})
        # A surveyed unclaimed reactor is a conditional new fuel depot only
        # when carrying a complete expedition. No speculative depot is assumed.
        bootstrap=bool(c.get('expedition') and n.get('level')=='surveyed' and n.get('owner')==-1 and n.get('kind')=='reactor' and settle_value(n)>0)
        # When every supply depot has failed, continued immobility also
        # loses the mission. A finite-fuel search for a new reactor is
        # explicitly risky, not a claim of guaranteed return.
        emergency=bool(not live_depots and not reactors and c.get('expedition') and n.get('level')!='surveyed' and a['fuel']<fuel)
        if not safe(a) and not bootstrap and not emergency:continue
        if c.get('expedition') and n.get('level')=='surveyed' and n.get('owner')==-1 and settle_value(n)>0:
            v=settle_value(n)*5
        elif n.get('level')!='surveyed':v=3
        else:continue
        # Prefer actual observed settlement value to speculative exploration.
        candidates.append(dict(id=str(i),feasible=True,value=v,cost=a['ticks']));actions[str(i)]=a
    ranking=M.destination(2,candidates)
    if ranking['selected'] is not None and next(x['score'] for x in ranking['rows'] if x['id']==ranking['selected'])>=-2:
        chosen=actions[ranking['selected']];return result(chosen,'B2-observed-value/D2-return-reserve' if safe(chosen) else 'conditional-reactor-bootstrap-or-emergency-search',ranking=ranking,returnFuelReserved=safe(chosen))
    if refuel and here in own and (own[here]['kind']=='reactor' or own[here]['stock']['energy']-refuel['amount']>=4):return result(refuel,'resupply-with-local-reserve')
    available=[travel(i) for i in live_depots if i!=here];available=[a for a in available if a and (fuel<12 or own[a['target']]['kind']=='reactor' and here not in live_depots)]
    if available:return result(min(available,key=lambda a:(own[a['target']]['kind']!='reactor',a['fuel'],a['target'])),'return-to-known-resupply')
    if refuel and here==home_id and fuel==0:return result(refuel,'last-resort-home-resupply')
    return result(None,'no-safe-mission-or-resupply',availableFuel=fuel,knownDepots=live_depots)

def metrics(snapshot,p):
    ns=snapshot['systems'];h=next((n for n in ns if n['kind']=='capital'),None)
    if h is None:return dict(survival=-10000,capacity=0,security=-10000,stock=0,food=0,energy=0,credits=0,technology=0,fleet=0)
    q=snapshot['polity'];m=snapshot['metrics'];support=sum(a['loyalty']>=50 for a in snapshot['actors'] if a['role']!='ruler')
    # Explicit unitless utilities: penalize loss and impending shortages before
    # valuing capacity or stocks. No rival strength is inferred from hidden truth.
    return dict(survival=20*h['population']-40*m['populationLost']-10*m['shortages']+4*min(h['stock']['food'],12)+3*min(h['stock']['energy'],8),capacity=sum(n['capacity'] for n in ns if n['kind']!='capital'),security=2*q['legitimacy']-2*q['unrest']+8*support-100*m['overthrows'],stock=sum(min(n['stock'][g],16) for n in ns for g in GOODS),food=h['stock']['food'],energy=h['stock']['energy'],credits=sum(a['credits'] for a in snapshot['actors']),technology=q['technology'],fleet=sum(n['fleet'] for n in ns))

def institution_decision(legal,forecast):
    """Rank native local conditional outcomes against the wait baseline.
    Distinct role objectives, with a hard homeworld-loss/security gate.
    """
    econ=forecast['economy'];actor=next(a for a in econ['actors'] if a['id']==forecast['actor']);role=actor['role'];p=actor['p'];keys=legal['keys'];orders=dict(zip(keys,legal['orders']));rows={r['key']:r for r in forecast['rows']};wait=keys[0];assert orders[wait]['k']=='wait' and wait in rows
    base=[metrics(x,p) for x in rows[wait]['path']];base_last=base[-1];rank=[];proposals=[];summaries={}
    for key,r in rows.items():
        a=orders[key];k=a['k'];path=[metrics(x,p) for x in r['path']];last=path[-1]
        # Do not trade predicted population loss or regime removal for ordinary gains.
        feasible=all(x['metrics']['populationLost']<=y['metrics']['populationLost'] and x['metrics']['overthrows']<=y['metrics']['overthrows'] for x,y in zip(r['path'],rows[wait]['path']))
        delta=lambda field: M.discount([x[field]-y[field] for x,y in zip(path,base)],.1)
        survival=delta('survival');security=delta('security');capacity=delta('capacity');stock=delta('stock');credits=delta('credits');score=0
        if role=='commerce':score=survival+1.2*stock+.1*credits
        elif role=='industry':score=survival+10*capacity+.7*stock+.12*credits
        elif role=='civic':score=survival+security+.1*credits
        elif role=='military':score=survival+security+4*delta('fleet')+.1*credits
        elif role=='ruler':score=survival+security+.1*credits+2*delta('technology')
        else:score=survival+security+.1*credits
        if k=='grant':
            recipient=next(a for a in econ['actors'] if a['id']==orders[key]['j'])
            if recipient['role'] in ('commerce','industry') and recipient['credits']<4:score+=12
            else:feasible=False
        if k=='expand' and next(n for n in econ['systems'] if n['id']==a['i'])['kind']=='capital':feasible=False
        if k=='research' and (base_last['food']<3 or base_last['energy']<2 or actor['credits']<18):feasible=False
        if k in ('mandate','honor','refuse'):feasible=False # coordination protocol not yet admitted
        if k=='recruit' and (base_last['fleet']>=3 or base_last['food']<3 or base_last['energy']<2):feasible=False
        if k=='relief' and (econ['polity']['unrest']<20 or base_last['food']<3):feasible=False
        if k=='wait':score=0;feasible=True
        rank.append(dict(id=key,feasible=feasible,score=score))
        after_credits=next(a['credits'] for a in r['path'][0]['actors'] if a['id']==actor['id'])
        proposals.append(dict(id=key,institution=role,feasible=feasible,priority=0,cost=max(0,actor['credits']-after_credits),benefits=[score]))
        summaries[key]=last
    # F2 ranks actual local economic proposals; wait remains an explicit baseline.
    result=M.ranking(rank,lambda r:r['score']);allocation=M.coordination(2,proposals,actor['credits'],[1]);selected=allocation['selected'][0] if allocation['selected'] else wait
    # Reconnaissance has an information objective, not a fabricated economic return.
    if role=='intelligence':
        observed=[(k,o) for k,o in orders.items() if o['k']=='recon' and str(o['i']) not in econ['reports']]
        if observed:selected=min(observed,key=lambda x:x[0])[0]
    return selected,dict(actor=actor['id'],role=role,polity=p,selected=selected,ranking=result,forecastAssumption=forecast['assumption'],forecastHorizon=forecast['horizon'],baseline=base_last,conditionalOutcomes=summaries,allocation=allocation,excluded=[k for k in keys if k not in rows])

def run(folder,seed,clocks,verbose=True):
    folder.mkdir(parents=True,exist_ok=True);w=World(seed);captain_log=[];institution_log=[];checkpoints=[];start=perf_counter()
    try:
        atomic_json(folder/'initial.json',w.initial)
        for _ in range(clocks):
            for p in range(3):
                v=w.view(p);e=w.native.call('origins-economy',state=w.state,polity=p);a,d=captain_decision(v,e);captain_log.append(dict(clock=v['clock'],polity=p,**d))
                if a:w.commit('captain-command',polity=p,action=a)
            w.commit('origins-clock')
            if w.state['origins']['phase']=='institutions':
                for _ in range(18):
                    actor=(w.state['t']+len(w.state['acted']))%18;legal=w.native.call('legal',state=w.state,actor=actor);f=w.native.call('origins-forecast',state=w.state,actor=actor,horizon=HORIZON);assert f['stateHash']==legal['stateHash']==w.hash
                    key,d=institution_decision(legal,f);institution_log.append(dict(clock=w.state['origins']['clock'],**d));w.commit('apply',actor=actor,key=key,keys=legal['keys'])
                w.commit('tick')
            if w.state['origins']['clock'] in (16,32,64,128) or w.state['origins']['clock']==clocks:
                s=w.state;summary=dict(clock=s['origins']['clock'],territory=[sum(n['owner']==p for n in s['systems']) for p in range(3)],colonies=[sum(n['owner']==p and n['kind']!='capital' and n['population']>0 for n in s['systems']) for p in range(3)],fuel=[c['fuel'] for c in s['origins']['captains']],home=[dict(polity=n['owner'],food=n['stock']['food'],energy=n['stock']['energy'],population=n['population']) for n in s['systems'] if n['kind']=='capital'],routes=len(s['routes']),captainIdleReasons=dict(Counter(d['reason'] for d in captain_log if d.get('selected') is None and d['reason']!='busy-or-no-legal-order')),populationLost=s['metrics']['populationLost'],production=s['metrics']['production'],institutionActions=dict(Counter(x['selected'].split(':')[0] for x in institution_log)))
                checkpoints.append(summary)
                if verbose:print('SC29I',json.dumps(summary),flush=True)
        verified=w.replay();r=dict(schema='sc29i.native-intelligence.v1',status='MATHEMATICAL_CAMPAIGN_REPLAY_PASS',seed=seed,clock=w.state['origins']['clock'],round=w.state['t'],transitions=len(w.records),replayVerified=verified,initialDigest=digest(w.initial),finalDigest=digest(w.state),neuralCalls=0,activeTechniques=['B2','C1','D2','E1-inspired','F2-single-institution','native-own-economy-projection'],settlementPolicy='observed-supply-deficit',checkpoints=checkpoints,earlyIntelligenceQualified=False,fullL27Admitted=False,productionAdmitted=False,elapsedSeconds=perf_counter()-start)
        r['sources']={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__).resolve(),ROOT/'nanojev/tools/sc29i_economy.js',ROOT/'nanojev/tools/sc29a_origins.js',ROOT/'nanojev/tools/sc29b_mathematics.py',ROOT/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js']}
        r['scope']='Candidate early economy; no subsequent-order or foreign-response forecast, no neural or full L27 admission.'
        atomic_json(folder/'report.json',r);return r
    except BaseException as e:
        atomic_json(folder/'report.json',dict(status='FAILED',error=f'{type(e).__name__}: {e}',clock=w.state['origins']['clock'],productionAdmitted=False));raise
    finally:
        try:
            atomic_json(folder/'journal.json',w.records);atomic_json(folder/'final.json',w.state);atomic_json(folder/'captain-decisions.json',captain_log);atomic_json(folder/'institution-decisions.json',institution_log)
        finally:w.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--clocks',type=int,default=128);p.add_argument('--seed',type=int,default=62028417);a=p.parse_args();assert a.clocks>0
    folder=ROOT/'runtime/reports/space-captain/SC29I-intelligence'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');print('SC29I REPORT',folder/'report.json',flush=True);run(folder,a.seed,a.clocks);return 0
if __name__=='__main__':raise SystemExit(main())
