"""SC15B pure persistent undertaking state machine. No game or neural authority.
Caller commits game state and returned undertaking together; never advance on intent.
"""
from dataclasses import asdict, replace, dataclass
import hashlib, json
from tools.sc15a_bundles import Bundle, Stage, next_order, owned


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def require(ok, why):
    if not ok: raise ValueError(why)


@dataclass(frozen=True)
class Execution:
    bundle: Bundle
    scope: tuple[str, ...]
    cursor: int = 0
    status: str = 'active'
    evidence: tuple = ()
    revision: int = 0
    reason: str = 'authorized'

    def snapshot(self):
        return asdict(self)

    @classmethod
    def restore(cls, raw):
        # JSON round trip, including nested observation parameters.
        def tuples(x):
            return tuple(tuples(v) for v in x) if isinstance(x, list) else x
        b = raw['bundle']; stages = tuple(Stage(x['role'], x['key'], x['evidence'], tuples(x['parameters'])) for x in b['stages'])
        obj = cls(Bundle(b['kind'], b['polity'], stages, tuple(b['protected_nodes']), b['goal']), tuple(raw['scope']), raw['cursor'], raw['status'], tuple(raw['evidence']), raw['revision'], raw['reason'])
        require(0 <= obj.cursor <= len(stages) and len(obj.evidence) == obj.cursor, 'CURSOR_DRIFT')
        require(obj.status in ('active','deferred','interrupted','completed','abandoned'), 'STATUS_DRIFT')
        require((obj.status == 'completed') == (obj.cursor == len(stages)), 'COMPLETION_DRIFT')
        return obj

    def transient(self):
        return self.bundle.transient(self.cursor, self.status) | {'revision': self.revision, 'reason': self.reason, 'authorizedRoles': list(self.scope)}


def authorize(bundle, roles):
    roles = tuple(sorted(set(roles)))
    require(bool(bundle.stages) and all(s.role in roles for s in bundle.stages if s.key is not None), 'MISSING_AUTHORIZATION')
    return Execution(bundle, roles)


def command(e, action, reason):
    require(bool(reason), 'REASON_REQUIRED')
    allowed = {'active': {'defer':'deferred', 'interrupt':'interrupted', 'abandon':'abandoned'},
               'deferred': {'resume':'active', 'interrupt':'interrupted', 'abandon':'abandoned'},
               'interrupted': {'resume':'active', 'abandon':'abandoned'}}
    require(action in allowed.get(e.status, {}), 'INVALID_LIFECYCLE_TRANSITION')
    return replace(e, status=allowed[e.status][action], revision=e.revision+1, reason=reason)


def propose(e, state, actor_id, view):
    if e.status != 'active': return {'status':e.status}
    if not all(owned(state,e.bundle.polity,n) for n in e.bundle.protected_nodes): return {'status':'reassess','reason':'ownership changed'}
    actor = next(a for a in state['actors'] if a['id']==actor_id)
    # The expanded scheduler rotates on each economic turn.
    expected = (len(state['acted']) + state['t']) % len(state['actors'])
    require(len(state['acted']) < len(state['actors']) and actor_id == expected, 'NOT_CURRENT_ACTOR')
    result = next_order(e.bundle,e.cursor,actor,view['keys'],e.scope)
    if result['status']=='ready':
        result |= {'actor':actor_id,'cursor':e.cursor,'revision':e.revision,'executionDigest':digest(e.snapshot()), 'before':view['stateHash'],'stateDigest':digest(state)}
    return result


def route_present(state,p,i,j,g):
    return any(r['i']==i and r['j']==j and r['g']==g and any(a['id']==r['actor'] and a['p']==p for a in state['actors']) for r in state['routes'])


def accept(e, token, before, after, receipt, after_hash):
    require(e.status=='active' and token['status']=='ready' and token['executionDigest']==digest(e.snapshot()) and token['stateDigest']==digest(before), 'STALE_TOKEN')
    stage=e.bundle.stages[e.cursor]
    require(token['cursor']==e.cursor and token['revision']==e.revision and stage.key==token['key'], 'STAGE_DRIFT')
    actor=next(a for a in before['actors'] if a['id']==token['actor'])
    require(actor['p']==e.bundle.polity and actor['role']==stage.role and stage.role in e.scope, 'AUTHORITY_DRIFT')
    require(receipt['authority']=='SC07AB' and receipt['invariants'] is True and receipt['actor']==token['actor'] and receipt['key']==stage.key and receipt['before']==token['before'] and receipt['after']==after_hash, 'RECEIPT_DRIFT')
    require(after['t']==before['t'] and after['acted']==before['acted']+[actor['id']] and after['metrics']['invalid']==before['metrics']['invalid'], 'TRANSITION_DRIFT')
    if stage.key.startswith('route:'):
        i,j,g=stage.parameters
        require(route_present(after,e.bundle.polity,i,j,g), 'ROUTE_NOT_INSTALLED')
    # Other action families require future domain-specific completion checks.
    return _advance(e, {'type':'order','receipt':receipt,'stateDigest':digest(after)})


def _advance(e, proof):
    cursor=e.cursor+1
    return replace(e,cursor=cursor,status='completed' if cursor==len(e.bundle.stages) else 'active',evidence=e.evidence+(proof,),revision=e.revision+1,reason='stage verified')


def observe_supply(e,state,flow):
    """Only B01 observation is admitted. Nominal full recurring coverage, not
    proof of future physical deliveries. Caller supplies current authoritative flow.
    A partially supplied destination does not count as completed.
    """
    if e.status!='active' or e.bundle.kind!='supply-chain': return e
    stage=e.bundle.stages[e.cursor]
    if stage.key is not None: return e
    require(stage.evidence=='verify recurring net delivery','UNSUPPORTED_OBSERVATION')
    path,g=stage.parameters
    if not all(owned(state,e.bundle.polity,n) for n in path): return e
    if not all(route_present(state,e.bundle.polity,i,j,g) for i,j in zip(path,path[1:])): return e
    row=next((r for r in flow['systems'] if r['id']==path[-1] and r['g']==g),None)
    if not row or row['d']<=0 or row['incoming']<=0 or row['balance']<0 or row['coverage']<1: return e
    return _advance(e,{'type':'nominal-supply','turn':state['t'],'stateDigest':digest(state),'row':row})
