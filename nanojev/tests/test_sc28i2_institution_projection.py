"""Regression for global recipient IDs in civilization-local observations."""
import copy
import pytest
from tools import nanojev_sc27m_matched_games as M
from tools import nanojev_sc24c_probability_modulation as C
from tools import nanojev_sc24d_scaled_pair_sampling as D


@pytest.fixture(scope='module')
def rulers():
    # Real native observations and legal-order sets; cheap wait-only prefix.
    # This does not claim to reproduce the operator's failed trajectory.
    g = M.J.Resident()
    try:
        state = g.call('start', seed=62028415, scenario='directed')
        result = []
        for actor in range(13):
            view = g.call('legal', state=state, actor=actor)
            if actor % 6 == 0:
                obs = g.call('view', state=state, actor=actor)
                result.append((view, obs))
            state = g.call('apply', state=state, actor=actor, key=view['keys'][0],
                           keys=view['keys'], scores=[1]+[0]*(len(view['keys'])-1),
                           stateHash=view['stateHash'])['state']
        return result
    finally:
        g.close()


@pytest.mark.parametrize('polity', range(3))
def test_every_native_grant_recipient(rulers, polity):
    view, obs = rulers[polity]
    assert [a['id'] for a in obs['actors']] == list(range(6*polity, 6*polity+6))
    grants = [o for o in view['orders'] if o['k']=='grant']
    assert len(grants)==5
    for order in grants:
        target = next(a for a in obs['actors'] if a['id']==order['j'])
        expected = {k:target.get(k) for k in ('id','role','objective','credits','loyalty')}
        original = copy.deepcopy(obs)
        assert C.describe(order, obs)['observedInstitutions']==[expected]
        assert C.describe(order, dict(obs, actors=obs['actors'][::-1]))['observedInstitutions']==[expected]
        assert obs==original


@pytest.mark.parametrize('polity', range(3))
@pytest.mark.parametrize('other', ['research','offer','grant'])
def test_actual_live_projector_and_fast3_prompts(rulers, polity, other):
    view, obs = rulers[polity]
    # Force coverage of the vulnerable supported comparison independently of
    # planner ranking; forecast fixtures are synthetic, not strategic evidence.
    i = next(i for i,o in enumerate(view['orders']) if o['k']=='grant')
    j = next(j for j,o in enumerate(view['orders']) if o['k']==other and j!=i)
    scores = [-1.] * len(view['keys']); scores[i]=1.; scores[j]=.999
    trace=[{}]+[dict.fromkeys(C.FIELDS,10) for _ in range(4)]
    d=dict(scores=scores, observationHash='fixture', eligibleFinalists=[i,j], securityEligible=None,
           finalists=[dict(index=k, paths=[dict(trace=trace,responseHypothesis=h) for h in ('a','b')]) for k in (i,j)])
    cases, unsupported, total = M.T.supported_cases(view,d,obs,4)
    assert len(cases)==total==1 and unsupported==0
    c=cases[0]; ctx=M.A.project(c,view,d,obs,M.A.forecasts(c,d))
    targets={str(view['orders'][k]['j']) for k in (i,j) if view['orders'][k]['k']=='grant'}
    assert set(ctx['fixed']['recipients'])==targets
    for key in targets:
        recipient=next(a for a in obs['actors'] if a['id']==int(key))
        assert ctx['fixed']['recipients'][key]==D.pick(recipient,('role','objective'))
        assert ctx['scalable'][f'recipient.{key}.loyaltyDeficit']['value']==100-recipient['loyalty']
    prompts=M.S.prompts(c,ctx,'beginning')
    profile, spec, width=M.configurations('fp16')[-1]
    assert profile.requests==54 and width==16
    assert len({prompts[ch][w,reverse] for ch in profile.channels for w in profile.scales for reverse in (False,True)})==18
    # Each prompt is used for all three intervention arms by Fast-3.
    assert ctx==M.A.project(c,view,d,dict(obs,actors=obs['actors'][::-1]),M.A.forecasts(c,d))


def test_reject_missing_duplicate_or_invalid_recipient(rulers):
    view, obs=rulers[2]; order=next(o for o in view['orders'] if o['k']=='grant')
    target=next(a for a in obs['actors'] if a['id']==order['j'])
    for bad in (dict(obs,actors=[a for a in obs['actors'] if a['id']!=target['id']]),
                dict(obs,actors=obs['actors']+[target])):
        with pytest.raises(ValueError,match='OBSERVED_ACTOR_ID'):
            C.describe(order,bad)
    with pytest.raises(ValueError,match='OBSERVED_ACTOR_ID'):
        C.describe(dict(order,j=-1),obs)
