"""SC15A: authored bundle candidates, not a live planner or execution authority.
All order keys use the existing SC13/14 action vocabulary. Bind from authorized
observations; the live legal-action authority must check each order at its slot.
"""
from dataclasses import dataclass, asdict
from typing import Optional

GOODS = ('ore', 'energy', 'food', 'parts', 'equipment')
ROLES = {'route':'commerce','offer':'ruler','trade':'commerce','expand':'industry',
         'grant':'ruler','recruit':'military','move':'military','recon':'intelligence'}
WEAKNESSES = {
    'supply-chain':'resource distribution / serial complementarity',
    'supplied-expansion':'sustainable development / idle productive capacity',
    'parallel-coverage':'candidate recognition / neglected dependencies',
    'commercial-exchange':'commercial coordination / unaccepted offers',
    'funded-expansion':'institutional coordination / finance and implementation',
    'fleet-readiness':'strategic allocation / recruitment and attrition',
    'multipolar-recon':'multipolar information coverage (not a forecast correction)',
}

@dataclass(frozen=True)
class Stage:
    role: Optional[str]
    key: Optional[str]
    evidence: str
    # An observation stage never authorizes an action by another institution.
    parameters: tuple = ()

@dataclass(frozen=True)
class Bundle:
    kind: str
    polity: int
    stages: tuple[Stage, ...]
    protected_nodes: tuple[int, ...]
    goal: str
    def transient(self, cursor=0, status='proposed'):
        if not 0 <= cursor <= len(self.stages): raise ValueError('cursor')
        if status not in ('proposed','active','deferred','interrupted','completed','abandoned'): raise ValueError('status')
        if status == 'completed' and cursor != len(self.stages): raise ValueError('incomplete bundle')
        return {'kind':self.kind,'polity':self.polity,'goal':self.goal,'status':status,
                'completedStages':cursor,'totalStages':len(self.stages),
                'remainingStages':[asdict(x) for x in self.stages[cursor:]],
                'protectedNodes':list(self.protected_nodes),
                # Unknown, not zero. These need authoritative forecasts from the current state.
                'continuationValue':None,'remainingCost':None,'reversalCost':None,
                'abandonmentValue':None,'delayCost':None}

def order(k,i,j=-1,g='', evidence='verified legal order receipt'):
    if k not in ROLES: raise ValueError('unsupported order family')
    if type(i) is not int or type(j) is not int: raise ValueError('identity')
    if g and g not in GOODS: raise ValueError('resource')
    return Stage(ROLES[k],f'{k}:{i}:{j}:{g}:',evidence,(i,j,g))

def observe(name,*params): return Stage(None,None,name,params)

def owned(s,p,i):
    return any(n['id']==i and n['owner']==p for n in s['systems'])

def lane(s,i,j): return any({l['a'],l['b']}=={i,j} and l['capacity']>0 for l in s['links'])

def route_stages(s,p,path,g):
    if g not in GOODS or len(path)<2 or len(set(path))!=len(path) or not all(owned(s,p,i) for i in path):
        raise ValueError('invalid domestic path')
    stages=[]
    for i,j in zip(path,path[1:]):
        if not lane(s,i,j): raise ValueError('missing lane')
        if not any(r['i']==i and r['j']==j and r['g']==g and any(a['id']==r['actor'] and a['p']==p for a in s['actors']) for r in s['routes']):
            stages.append(order('route',i,j,g,'route installed in authoritative state'))
    return tuple(stages)

def supply_chain(s,p,path,g):
    stages=route_stages(s,p,path,g)
    if not stages: raise ValueError('no missing route')
    return Bundle('supply-chain',p,stages+(observe('verify recurring net delivery',tuple(path),g),),tuple(path),f'Sustain {g} delivery to system {path[-1]}')

def supplied_expansion(s,p,path,g='energy'):
    stages=route_stages(s,p,path,g); target=path[-1]
    return Bundle('supplied-expansion',p,stages+(observe('verify all recipe inputs including proposed supply before expansion',tuple(path),g),order('expand',target),observe('verify completed project and sustained inputs',target)),tuple(path),f'Expand supplied system {target}')

def parallel_coverage(s,p,path_a,g_a,path_b,g_b):
    if (path_a[-1],g_a)==(path_b[-1],g_b): raise ValueError('same dependency')
    a=route_stages(s,p,path_a,g_a);b=route_stages(s,p,path_b,g_b)
    stages=tuple(dict.fromkeys(a+b))
    if not a or not b or len(stages)<2: raise ValueError('requires two missing dependency paths')
    return Bundle('parallel-coverage',p,stages+(observe('verify both supplies under shared capacity',tuple(path_a),g_a,tuple(path_b),g_b),),tuple(dict.fromkeys(tuple(path_a)+tuple(path_b))),'Cover two distinct resource dependencies')

def commercial_exchange(s,p,partner,i,j,g):
    if p==partner or g not in GOODS or not owned(s,p,i) or not owned(s,partner,j) or not lane(s,i,j): raise ValueError('invalid bilateral exchange')
    # Propose only; the independent partner must choose acceptance itself.
    pact=s.get('pacts',{}).get(f'{min(p,partner)}:{max(p,partner)}',-1)
    prefix=() if pact>s['t'] else (order('offer',p,partner),observe('partner independently accepts pact',partner))
    return Bundle('commercial-exchange',p,prefix+(order('trade',i,j,g),observe('partner independently completes matching purchase',i,j,g,partner)),(i,),f'Complete voluntary {g} exchange with polity {partner}')

def funded_expansion(s,p,target):
    if not owned(s,p,target): raise ValueError('not owned')
    actor=next(a['id'] for a in s['actors'] if a['p']==p and a['role']=='industry')
    return Bundle('funded-expansion',p,(order('grant',p,actor),observe('industry explicitly authorizes remaining undertaking',actor),order('expand',target),observe('verify completed project',target)),(target,),f'Fund and complete expansion of {target}')

def fleet_readiness(s,p,path,staging,destination):
    if path[-1]!=staging or staging==destination or not owned(s,p,destination) or not lane(s,staging,destination): raise ValueError('invalid deployment')
    stages=route_stages(s,p,path,'energy')
    return Bundle('fleet-readiness',p,stages+(observe('verify staging and destination sustain fleet',staging,destination),order('recruit',staging),order('move',staging,destination),observe('verify fleet arrived and sustained',destination)),tuple(dict.fromkeys(tuple(path)+(destination,))),f'Supply and deploy fleet to {destination}')

def multipolar_recon(s,p,targets):
    owners=[next(n['owner'] for n in s['systems'] if n['id']==i) for i in targets]
    if len(owners)<2 or p in owners or len(set(owners))!=len(owners): raise ValueError('one target per distinct foreign polity required')
    return Bundle('multipolar-recon',p,tuple(order('recon',i,evidence='verified report for target') for i in targets)+(observe('verify freshness and coverage of reports',tuple(targets)),),(),'Acquire comparable observations of multiple rivals')

def next_order(bundle,cursor,actor,legal_keys,authorized_roles):
    """Pure admission check. No execution, no cursor advancement, no foreign control.
    The caller must supply the live legal keys, actual scheduled actor and scope.
    Observation stages require a verified condition from the laboratory, not this helper.
    """
    if not 0<=cursor<len(bundle.stages): return {'status':'no-order'}
    stage=bundle.stages[cursor]
    if stage.key is None: return {'status':'await-evidence','condition':stage.evidence}
    if actor['p']!=bundle.polity or actor['role']!=stage.role: return {'status':'await-actor'}
    if stage.role not in authorized_roles: return {'status':'await-authorization'}
    if stage.key not in legal_keys: return {'status':'reassess','reason':'order not legal'}
    return {'status':'ready','key':stage.key}
