"""Real native law and same-observation counterfactual isolation."""
from copy import deepcopy
import shutil
import pytest
from game_projects.space_captain.mcel_space_captain_play import Native
from game_projects.space_captain.tools.mcel_space_captain_arrival_integration import AUTHORITY, run_case

pytestmark=pytest.mark.skipif(not shutil.which('node'),reason='Native Node authority required')

@pytest.fixture
def native():
    n=Native(AUTHORITY)
    try: yield n
    finally: n.close()

def test_projection_does_not_read_hidden_settlement_state(native):
    s=native.call('start',scenario='origins',originsVersion=2,seed=62028417)
    def plan(state,generation):
        h=native.call('captain-legal',state=state,polity=0)['stateHash']
        return native.call('encounter-rehearse',state=state,stateHash=h,polity=0,generation=generation)
    before=deepcopy(s);p=plan(s,1)
    assert p['queue'][0]['viableFirstMoves']>0 and s==before
    changed=deepcopy(s);l=changed['origins']['arrivalEncounter']['local']
    l['cargo'][1]-=1;l['food']+=1;l['trust'][1]+=2
    assert plan(changed,1)==p
    assert plan(s,2)['id']!=p['id']
    with pytest.raises(RuntimeError,match='STALE_ORIGINS_STATE'):
        native.call('encounter-rehearse',state=s,stateHash='stale',polity=0,generation=1)

@pytest.mark.parametrize('win',[True,False])
def test_full_native_arrival(tmp_path,win):
    r=run_case(tmp_path,62028417,win)
    assert r['alignment']==(0 if win else 1)
    assert r['initialRehearsal']['receipt']['result']=='complete'
    assert r['flightRehearsal']['receipt']['result']=='failed'
    assert r['nativeReplayVerified']>0
