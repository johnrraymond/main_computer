"""SC29I: real native forecasts, information isolation and campaign evidence."""
import copy
import json
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World
from game_projects.space_captain.tools.mcel_space_captain_origins_intelligence import run, captain_decision, institution_decision
from game_projects.space_captain.mcel_space_captain_origins_replay import read_origins_replay


def test_local_forecast_matches_native_waiting_round():
    w=World(62028417)
    try:
        for _ in range(4):w.commit('origins-clock')
        legal=w.native.call('legal',state=w.state,actor=0)
        original=copy.deepcopy(w.state)
        f=w.native.call('origins-forecast',state=w.state,actor=0,horizon=4)
        assert w.state==original and f['stateHash']==w.hash
        key,report=institution_decision(legal,f)
        assert key in legal['keys'] and key!=legal['keys'][0]
        expected=next(x for x in f['rows'] if x['key']==key)['path'][1]
        w.commit('apply',actor=0,key=key,keys=legal['keys'])
        for actor in range(1,18):
            v=w.native.call('legal',state=w.state,actor=actor);w.commit('apply',actor=actor,key=v['keys'][0],keys=v['keys'])
        w.commit('tick')
        live=w.native.call('origins-economy',state=w.state,polity=0)
        assert live['polity']==expected['polity']
        for n in expected['systems']:
            x=next(a for a in live['systems'] if a['id']==n['id'])
            assert all(x[k]==v for k,v in n.items())
        assert w.replay()==len(w.records)
    finally:w.close()


def test_observation_and_forecast_noninterference():
    w=World(62028417)
    try:
        hidden=copy.deepcopy(w.state);n=next(n for n in hidden['systems'] if n['owner']==1);n['stock']['energy']+=500;hidden['ledger']['source']['energy']+=500
        v=w.view(0);e=w.native.call('origins-economy',state=w.state,polity=0)
        assert e==w.native.call('origins-economy',state=hidden,polity=0)
        assert v==w.native.call('captain-view',state=hidden,polity=0)
        assert captain_decision(v,e)==captain_decision(w.native.call('captain-view',state=hidden,polity=0),w.native.call('origins-economy',state=hidden,polity=0))
        for _ in range(4):w.commit('origins-clock')
        hidden=copy.deepcopy(w.state);n=next(n for n in hidden['systems'] if n['owner']==1);n['stock']['energy']+=500;hidden['ledger']['source']['energy']+=500
        a=w.native.call('origins-forecast',state=w.state,actor=0,horizon=4);b=w.native.call('origins-forecast',state=hidden,actor=0,horizon=4)
        assert a.pop('stateHash')!=b.pop('stateHash') and a==b
    finally:w.close()


def test_actual_campaign_commits_economic_decisions_and_replays(tmp_path):
    r=run(tmp_path,62028417,64,verbose=False)
    assert r['replayVerified']==r['transitions'] and r['neuralCalls']==0 and not r['earlyIntelligenceQualified']
    end=r['checkpoints'][-1];assert end['routes']>0 and end['institutionActions']['ship']>0 and end['institutionActions']['route']>0
    assert sum(end['institutionActions'].values())==16*18
    assert sum(n['food']>0 and n['energy']>0 for n in end['home'])>=1
    assert any(x['reason']=='reactor-resupply' for x in json.loads((tmp_path/'captain-decisions.json').read_text()))


def test_native_replay_adapter_accepts_intelligent_campaign(tmp_path):
    r=run(tmp_path,62028417,16,verbose=False);data=read_origins_replay(tmp_path/'report.json')
    assert len(data['worlds']['origins'])==r['transitions']+1 and data['sourceSchema']==r['schema']
    assert 'native economic forecasts' in data['sourceMode']
    assert any(f.get('event',{}).get('order',{}).get('k') not in (None,'wait') for f in data['worlds']['origins'])
