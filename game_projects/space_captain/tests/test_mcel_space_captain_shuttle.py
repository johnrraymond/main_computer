from contextlib import closing
import pytest
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World


def test_no_encounters_without_explicit_activation():
    with closing(World(62028417)) as w:
        assert 'ship' not in w.view(0)['captain']
        with pytest.raises(RuntimeError, match='NO_MATCHING_ENCOUNTER'):
            w.commit('encounter-open', polity=0, id='fixture')


@pytest.mark.parametrize('p', [0, 1, 2])
def test_arrival_authority_and_expiry(p):
    with closing(World(62028417, shuttle_polity=p)) as w:
        route = next(a for a in w.view(p)['legal'] if a['kind']=='travel')
        w.commit('captain-command', polity=p, action=route)
        for _ in range(route['ticks']):
            assert not w.view(p)['captain']['ship']['pending']
            w.clock()
        e = w.view(p)['captain']['ship']['pending']
        assert not w.view(p)['legal']
        assert 'ship' not in w.view((p+1)%3)['captain']
        with pytest.raises(RuntimeError, match='NO_MATCHING_ENCOUNTER'):
            w.commit('encounter-open', polity=(p+1)%3, id=e['id'])
        with pytest.raises(RuntimeError, match='NOT_OPEN'):
            w.commit('encounter-resolve', polity=p, id=e['id'], outcome='cleared')
        w.commit('encounter-open', polity=p, id=e['id'])
        with pytest.raises(RuntimeError, match='ALREADY_OPEN'):
            w.commit('encounter-open', polity=p, id=e['id'])
        for _ in range(3):
            w.clock()
        assert w.records[-1]['receipt']['expired']==e['id']
        assert all(not w.view(i)['legal'] for i in range(3))
        with pytest.raises(RuntimeError, match='CAMPAIGN_LOST'):
            w.commit('origins-clock')
        assert w.replay()==len(w.records)
