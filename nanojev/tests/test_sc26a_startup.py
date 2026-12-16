"""Player authority, world-first preview and no-inference manual controls."""
import pytest
from tools import nanojev_sc26a_play as P


def test_authority_modes():
    c=P.defaults();assert not P.needs_neural(c)
    assert all(P.role_mode(c,r)=='math' for r in P.E.ROLES)
    c['assisted']=['military'];assert P.needs_neural(c)
    assert P.role_mode(c,'military')=='combined' and P.role_mode(c,'industry')=='math'
    c['assisted']=[];c['manual'].remove('military');assert P.needs_neural(c)
    c['institutionArms']['military']=['off','off'];assert not P.needs_neural(c)
    c['assisted']=['military']
    with pytest.raises(ValueError):P.validate(c)


def test_initial_observation_before_model(tmp_path,monkeypatch):
    session=P.Session(tmp_path);session.config=P.defaults();session.folder=tmp_path
    initial={'systems':[{'id':0,'owner':0}]};observation={'actor':{'id':0,'role':'ruler'},'polity':{'id':0},'systems':initial['systems']};events=[]
    class Game:
        def call(self,op,**kw):
            events.append(op)
            if op=='start':return initial
            assert kw=={'state':initial,'actor':0}
            return observation
        def close(self):events.append('close')
    monkeypatch.setattr(P.G,'Game',Game)
    assert session.initialize_world()==initial
    assert events==['start','view','close'] and session.snapshot()['observation']==observation
    assert session.snapshot()['status']=='WORLD_READY' and session.snapshot()['pending'] is None
    session.progress('PRECHECK');assert session.snapshot()['observation']==observation
    assert session.snapshot()['pending'] is None
