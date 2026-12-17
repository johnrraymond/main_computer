from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace
from threading import RLock

import pytest
from game_projects.space_captain.mcel_space_captain_preparation import generate, grade
from game_projects.space_captain.mcel_space_captain_play import atomic_json
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Host, Rejected
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World
from game_projects.space_captain.tools.mcel_space_captain_preparation_smoke import examples, sweep


@pytest.fixture
def flight():
    with closing(World(62028417)) as w:
        w.commit('captain-command',polity=0,action=dict(kind='travel',target=3))
        yield w


def test_actual_flight_and_expiry(flight):
    plan=generate(flight.view(0))
    assert plan['eta']==3 and plan['directFuel']==3 and plan['facts']['fuel']==9
    assert [(s['kind'],s['minimumFuel']) for s in plan['queue']]==[('combined',5),('damage',4),('rescue',4)]
    flight.clock()
    later=generate(flight.view(0))
    assert later['eta']==2 and later['queue']==plan['queue']
    flight.clock()
    flight.clock()
    assert generate(flight.view(0)) is None


def test_reserve_boundary_and_unreachable(flight):
    view=flight.view(0)
    view['captain']['fuel']=4
    tight=generate(view)
    assert [s['mode'] for s in tight['queue']]==['assistance','navigation','navigation']
    view['systems'][0]['stock']['energy']=0
    assert all(s['minimumFuel'] is None for s in generate(view)['queue'])


def test_server_checks_paths_without_campaign_authority(flight,tmp_path):
    plan=generate(flight.view(0))
    host=Host.__new__(Host)
    host.lock=RLock()
    host.session=SimpleNamespace(preparation=plan,revision=1,folder=tmp_path,rehearsals=[],write=atomic_json)
    for s in plan['queue']:
        paths=examples(plan,s)
        for end,path in paths.items():
            body=dict(op='grade',id=s['id'],actions=path,plan=plan['id'],elapsedMs=1,result='fabricated')
            assert host.holodeck_request(body)['result']==end
        for bad in [dict(plan='expired'),dict(id='unknown'),dict(actions=[]),dict(actions=[True]),dict(actions=[999])]:
            with pytest.raises(Rejected):
                host.holodeck_request({**body,**bad})
    assert len(host.session.rehearsals)==6


def test_all_opening_routes(flight,tmp_path):
    result=sweep(flight.native,tmp_path,62028417,2,polity=1)
    assert result['flights']==34 and result['exercises']==102
