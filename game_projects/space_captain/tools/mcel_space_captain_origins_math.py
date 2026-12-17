"""SC29B math-first candidate contract and limited native navigation pilot.
No neural calls. Full L27 gameplay remains gated on native operand coverage.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from nanojev.tools import sc29b_mathematics as M
from nanojev.tools.sc29a_taguchi import design, rows
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World, digest
from game_projects.space_captain.mcel_space_captain_play import atomic_json

ROOT=Path(__file__).resolve().parents[3]
SOURCE=[Path(__file__),Path(M.__file__),ROOT/'nanojev/tools/sc29a_taguchi.py',ROOT/'nanojev/tools/sc29a_origins.js',ROOT/'nanojev/tools/sc13a_expanded_game.js',ROOT/'nanojev/tools/sc27j_resident_game.js',ROOT/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js',ROOT/'game_projects/space_captain/tools/mcel_space_captain_origins_smoke.py']


def identity():
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in SOURCE}


def fixture(levels):
    """Predeclared synthetic operands: controlled arithmetic, not native forecasts."""
    p=[.5,.5];payoffs=[[0,0],[-4,8]];perfect=[[1,0],[0,1]];weak=[[.7,.3],[.3,.7]]
    a=M.belief(levels['A'],[0,8],p,[.25,.75]);prior=a['probabilities']
    # A1/A2 do not pretend to have a posterior. An explicit common prior may be
    # used for decision modeling, but is not represented as observed evidence.
    q=prior if prior is not None else p
    estimate=a['estimate'] if a['estimate'] is not None else M.dot(p,[0,8])
    b=M.destination(levels['B'],[dict(id='near',feasible=True,ticks=1,value=2,cost=.2,prior=q,likelihoods=weak,payoffs=payoffs),dict(id='far',feasible=True,ticks=2,value=estimate,cost=.4,prior=q,likelihoods=perfect,payoffs=payoffs)])
    c=M.survey(levels['C'],[dict(id='basic',feasible=True,ticks=1,cost=.1,priority=0,likelihoods=weak),dict(id='deep',feasible=True,ticks=2,cost=.4,priority=1,likelihoods=perfect)],q,payoffs,3)
    edges=[dict(a=0,b=1,ticks=1,fuel=4,risk=.3),dict(a=1,b=3,ticks=1,fuel=4,risk=.3),dict(a=0,b=2,ticks=2,fuel=1,risk=.2),dict(a=2,b=3,ticks=2,fuel=1,risk=.2),dict(a=0,b=3,ticks=5,fuel=3,risk=.01)]
    d=M.navigation(levels['D'],edges,0,3,10,6,1)
    e=M.colonization(levels['E'],[dict(id='early',feasible=True,securityEligible=True,viabilityMargins=[4,2],netFlows=[-1,1,1],relativePowerPaths=[[0,1,1],[0,0,1]]),dict(id='industrial',feasible=True,securityEligible=True,viabilityMargins=[1,2],netFlows=[-3,6,6],relativePowerPaths=[[0,5,8],[0,-4,-3]]),dict(id='secure',feasible=True,securityEligible=True,viabilityMargins=[1,1],netFlows=[-2,2,2],relativePowerPaths=[[0,2,4],[0,2,3]])],.1)
    f=M.coordination(levels['F'],[dict(id='a',institution='industry',feasible=True,priority=0,cost=2,benefits=[2]),dict(id='b',institution='industry',feasible=True,priority=1,cost=2,benefits=[4]),dict(id='c',institution='commerce',feasible=True,priority=2,cost=2,benefits=[1])],4,[1],[('a','c',5)])
    g=M.first_contact(levels['G'],[dict(id='observe',feasible=True,securityEligible=True,exposure=0,payoffs=[0,0]),dict(id='exchange',feasible=True,securityEligible=True,exposure=1,payoffs=[8,-3]),dict(id='guard',feasible=True,securityEligible=True,exposure=2,payoffs=[2,1])],p,[.8,.2])
    h=M.captain(levels['H'],[dict(id='local',feasible=True,objectivePath=[[4,0],[0,0]],deficitPath=[[0,0],[0,0]]),dict(id='mission',feasible=True,objectivePath=[[1,0],[5,0]],deficitPath=[[0,0],[0,0]]),dict(id='resupply',feasible=True,objectivePath=[[0,2],[0,3]],deficitPath=[[0,1],[0,1]])],[1,1],.1,urgency=1)
    return dict(A=a,B=b,C=c,D=d,E=e,F=f,G=g,H=h)


def models(folder):
    d=design();d['candidateImplementation']='CONTROLLED_MATHEMATICAL_KERNELS';cases=[]
    for r in rows():
        levels={f:r[f] for f in M.FACULTIES};cases.append(dict(id=r['id'],levels=levels,result=fixture(levels)))
    atomic_json(folder/'taguchi-design.json',d);atomic_json(folder/'controlled-models.json',cases)
    return dict(schema='sc29b.mathematics.v1',status='CONTROLLED_MODELS_EXECUTED',candidateCount=24,configurations=len(cases),facultyEvaluations=8*len(cases),nativeCampaigns=0,neuralCalls=0,fullL27Admitted=False,earlyIntelligenceQualified=False,productionAdmitted=False,sources=identity(),scope='synthetic mathematical operands; not a gameplay performance screen')


def native_decision(view, navigation_level=1):
    """Only B1/C1/D1 or D2. Observation-only return-safe frontier exploration.
    No synthetic risk, economics or settlement forecasts enter the actual game.
    """
    require=M.require;require(navigation_level in (1,2),'NATIVE_RISK_OPERANDS_ABSENT')
    legal=view['legal'];captain=view['captain'];here=captain['systemId'];fuel=captain['fuel']
    report=dict(legal=legal,clock=view['clock'],polity=view['polity']['id'],navigationLevel=navigation_level,selected=None,destinations=[])
    if not legal:return None,dict(report,reason='busy-or-no-legal-order')
    survey=next((a for a in legal if a['kind']=='survey'),None)
    if survey:return survey,dict(report,selected=survey,reason='C1-standard-survey')
    nodes={n['id']:{**n,'level':'unknown'} for n in view.get('astronomy',[])};nodes.update({n['id']:n for n in view['systems']});homes=[n['id'] for n in nodes.values() if n.get('owner')==view['polity']['id'] and n.get('kind')=='capital']
    require(len(homes)==1,'OBSERVED_HOME_REQUIRED');home=homes[0];edges=view.get('navigation',view['lanes'])
    # Time bound from known finite graph, no assumed shortcut through hidden lanes.
    time=sum(e['ticks'] for e in edges);routes={}
    # Direct Euclidean travel with equal tick/fuel costs obeys the triangle
    # inequality after rounding. No indirect route can improve either cost.
    # Avoid enumerating exponentially many equivalent complete-graph paths.
    def path_for(level,a,b,budget,reserve=0):
        if 'navigation' not in view:return M.navigation(level,edges,a,b,budget,time,reserve=reserve)['selected']
        if a==b:return dict(path=[a],ticks=0,fuel=0,hazard=0) if budget>=reserve else None
        edge=next((e for e in edges if {e['a'],e['b']}=={a,b}),None)
        return M.navigation(level,[edge],a,b,budget,time,reserve=reserve)['selected'] if edge else None
    for n in nodes.values():
        if n['id']==here or n['level']=='surveyed':continue
        dest=n['id'];back=path_for(2,dest,home,fuel)
        path=path_for(navigation_level,here,dest,fuel,back['fuel']) if back else None
        report['destinations'].append(dict(id=str(dest),feasible=path is not None,ticks=path['ticks'] if path else 0,returnReserve=back['fuel'] if back else None))
        if path:routes[str(dest)]=path
    result=M.destination(1,report['destinations']);report['destinationRanking']=result
    path=routes.get(result['selected'])
    if path:
        target=path['path'][1];a=next((a for a in legal if a['kind']=='travel' and a['target']==target),None);require(a is not None,'NATIVE_PATH_LEGAL_DRIFT')
        return a,dict(report,selected=a,path=path,reason='B1-nearest-return-safe-frontier')
    if here!=home:
        path=path_for(navigation_level,here,home,fuel)
        if path:
            a=next((a for a in legal if a['kind']=='travel' and a['target']==path['path'][1]),None);require(a is not None,'NATIVE_RETURN_LEGAL_DRIFT')
            return a,dict(report,selected=a,path=path,reason='return-to-home')
    refuel=next((a for a in legal if a['kind']=='refuel'),None)
    if refuel:return refuel,dict(report,selected=refuel,reason='native-refuel')
    return None,dict(report,reason='no-return-safe-exploration')


def pilot(folder,seed,clocks,navigation_level=1,*,legacy=False,settlement=False):
    w=World(seed,legacy=legacy);decisions=[];started=perf_counter();report=None
    try:
        atomic_json(folder/'initial.json',w.initial)
        for _ in range(clocks):
            for p in range(3):
                v=w.view(p);a,d=native_decision(v,navigation_level)
                if settlement:
                    # Mechanics demonstration only: load once, then claim and
                    # settle a visited, surveyed frontier destination when legal.
                    # No E/F/H faculty qualification is implied.
                    chosen=next((x for kind in ('colonize','claim','load-expedition') for x in v['legal'] if x['kind']==kind and (kind!='claim' or v['captain'].get('expedition') and any(n['id']==x['target'] and n['level']=='surveyed' for n in v['systems']))),None)
                    if chosen:a=chosen;d=dict(d,selected=a,reason='settlement-mechanics-fixture')
                decisions.append(d)
                if a:w.commit('captain-command',polity=p,action=a)
            w.clock()
            print('SC29B MATH PILOT CLOCK',w.state['origins']['clock'],flush=True)
        views=[w.view(p) for p in range(3)];verified=w.replay()
        report=dict(schema='sc29b.native-pilot.v1',status='PARTIAL_NATIVE_MODEL_REPLAY_PASS',seed=seed,clock=w.state['origins']['clock'],round=w.state['t'],activeTechniques=['B1','C1',f'D{navigation_level}'],observedSystems=[len(v['systems']) for v in views],surveyedUnclaimed=[sum(n['level']=='surveyed' and n.get('owner')==-1 for n in v['systems']) for v in views],fuel=[v['captain']['fuel'] for v in views],transitions=len(w.records),replayVerified=verified,initialDigest=digest(w.initial),finalDigest=digest(w.state),elapsedSeconds=perf_counter()-started,neuralCalls=0,fullL27Admitted=False,earlyIntelligenceQualified=False,productionAdmitted=False,sources=identity(),scope='Native route and survey pilot only; institutional mechanics fixture still waits; no colonization or contact payoff policy.')
        report.update(originsVersion=1 if legacy else 2,settlementPolicy='mechanics-fixture' if settlement else 'disabled',territory=[sum(n['owner']==p for n in w.state['systems']) for p in range(3)],colonized=[sum(n['owner']==p and n['kind']!='capital' and n['population']>0 for n in w.state['systems']) for p in range(3)])
        if settlement:report['scope']='Mathematical navigation and survey; expedition, claim and colonization mechanics fixture; institutions wait.'
        atomic_json(folder/'observations.json',views);return report
    except BaseException as e:
        report=dict(status='FAILED',error=f'{type(e).__name__}: {e}',productionAdmitted=False);raise
    finally:
        try:
            atomic_json(folder/'decisions.json',decisions);atomic_json(folder/'journal.json',w.records);atomic_json(folder/'final.json',w.state);atomic_json(folder/'report.json',report)
        finally:w.close()


def main():
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument('--models',action='store_true');g.add_argument('--pilot',action='store_true');g.add_argument('--screen',action='store_true');p.add_argument('--seed',type=int,default=62028417);p.add_argument('--clocks',type=int,default=16);p.add_argument('--navigation',type=int,choices=(1,2),default=1);a=p.parse_args()
    if a.clocks<1:p.error('--clocks must be positive')
    folder=ROOT/'runtime/reports/space-captain/SC29B-mathematics'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');folder.mkdir(parents=True)
    print('SC29B REPORT',folder/'report.json',flush=True)
    if a.screen:
        r=dict(status='BLOCKED_NATIVE_OPERANDS',fullL27Admitted=False,missing=['native survey alternatives and evidence likelihoods','settlement and colonization orders/forecasts','institutional exploration proposals and shared budgets','foreign encounter actions, likelihoods and payoffs','captain mission and objective forecasts','observed route hazards'],neuralCalls=0,productionAdmitted=False)
    elif a.models:r=models(folder)
    else:r=pilot(folder,a.seed,a.clocks,a.navigation)
    atomic_json(folder/'report.json',r);print(json.dumps(r,indent=2));return 2 if a.screen else 0

if __name__=='__main__':raise SystemExit(main())
