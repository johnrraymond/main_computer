from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace,ModuleType
import sys

import pytest
from tools import nanojev_sc23d_personality as P
C=P.C

@pytest.mark.parametrize('a,b',[(1,9),(3,5),(5,5),(9,1),(0,1),(1,0)])
def test_odds_shim_mock(a,b):
    op=C.operands(a,b)
    assert P.expected(op,0)==pytest.approx(a/(a+b),abs=1e-12)
    assert P.expected(op,1)==pytest.approx(2*a/(2*a+b),abs=1e-12)
    assert P.expected(op,-1)==pytest.approx(a/(a+2*b),abs=1e-12)
    assert P.expected(op,-1)<=P.expected(op,0)<=P.expected(op,1)


def test_axis_routing_and_orthogonal_design():
    from itertools import combinations
    oa=[v for k,v in P.DESIGNS.items() if k.startswith('L8:')]
    assert len(oa)==8 and len(set(oa))==8
    for i,j in combinations(range(3),2):assert set((x[i],x[j]) for x in oa)=={(-1,-1),(-1,1),(1,-1),(1,1)}
    assert len(P.DESIGNS)==15
    op=C.operands(1,1);calls=[]
    def engine(o,l):calls.append((o,l));return P.expected(o,l)
    fn=P.actor_engines(P.PROFILES,engine)
    for i in range(3):
        for axis in range(3):assert fn(6*i+2)(op,axis)==P.expected(op,P.PROFILES[i][axis])
    assert [x[1] for x in calls]==[s for v in P.PROFILES.values() for s in v]


def test_neutral_contextual_parity_on_native_receipt():
    r=P.D.read(P.L.FIXTURE)
    for p in r['positions']:
        d=P.decision_inputs(p);a=C.selection(d,p['data'],C.mock,True)[1];b=P.choose(d,p['data'],P.NEUTRAL,P.expected)
        assert a['winner']==b['winner']==p['winner']
        assert [x['used'] for x in a['rows']]==[x['used'] for x in b['rows']]
        assert all(q['axis'] in (0,1,2) and C.valid(q['prediction']) for x in b['rows'] for q in x['queries'])


def test_effect_and_full_composition_on_native_receipt():
    r=P.D.read(P.L.FIXTURE);ops=C.deck(r['positions'])
    for s in (-1,1):
        assert P.effect_exam(ops,s,C.mock,lambda o:P.expected(o,s))['passGate']
        assert not P.effect_exam(ops,s,C.mock,C.mock)['passGate']
        assert not P.effect_exam(ops,s,C.mock,lambda o:P.expected(o,-s))['passGate']
        assert not P.effect_exam(ops,s,C.mock,lambda o:None)['passGate']
    d=P.design_exam(r['positions'],P.expected)
    assert d['passGate'] and d['counts']['positions']==90 and d['counts']['expectedChanges']>0
    assert d['counts']['correctScoreDeltas']==d['counts']['informativeScoreDeltas']
    assert not P.design_exam(r['positions'],lambda op,level:C.mock(op))['passGate']


def fake_case(family,op,provenance,policy=None):
    assert family==C.FAMILY
    prompt=f"A hidden condition is present with prior probability {op['prior']}. A signal is observed with probability {op['l_true']} when that condition is present, and probability {op['l_false']} when it is absent. Given that the signal occurred, what is the posterior probability that the condition is present?"
    return dict(prompt=prompt,prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),expected=str(C.mock(op)),operands=op,family=family,population='game',id='test')


def fake_public(c):return {k:c[k] for k in ('prompt','prompt_sha256','id','population','family')}


def fake_bank():return [dict(index=i,ids=[100+i] if i else [],side=0,address=f'test-{i}') for i in range(9)]


class FakeAdapter:
    identity={'testDouble':True}
    def __init__(self,bad=False):self.seen=[];self.bad=bad
    def predict(self,c,ids,side):
        assert 'expected' not in c and 'operands' not in c
        m=P.L.PATTERN.fullmatch(c['prompt']);assert m
        op=dict(zip(('prior','l_true','l_false'),map(float,m.groups())))
        i=ids[0]-100 if ids else 0;self.seen.append((c['prompt_sha256'],tuple(ids),side))
        return {'wide':.5 if self.bad else P.expected(op,{1:-1,2:1}.get(i,0))}


def test_native_address_calls_distinct_cache_and_no_oracle(tmp_path,monkeypatch):
    monkeypatch.setattr(P.D,'make_case',fake_case)
    a=ModuleType('tools.nanojev_ai15');a.public=fake_public
    monkeypatch.setitem(sys.modules,'tools.nanojev_ai15',a);import tools;monkeypatch.setattr(tools,'nanojev_ai15',a,raising=False)
    adapter=FakeAdapter();n=P.Native(adapter,SimpleNamespace(bank=fake_bank(),policy={}),tmp_path,set())
    op=C.operands(1,1)
    assert n.predict(op,0)==.5 and n.predict(op,1)==pytest.approx(1/3) and n.predict(op,2)==pytest.approx(2/3)
    assert n.predict(op,1)==pytest.approx(1/3) and n.calls==3 and n.hits==1
    assert len({x[0] for x in adapter.seen})==1 and len({x[1] for x in adapter.seen})==3
    assert len((tmp_path/'native-predictions.jsonl').read_text().splitlines())==3
    n.historical.add(fake_case(C.FAMILY,C.operands(2,3),{})['prompt_sha256'])
    with pytest.raises(ValueError,match='HISTORICAL_PROMPT_OVERLAP'):n.predict(C.operands(2,3),0)


def test_screen_selects_only_retained_addresses_from_disjoint_calibration():
    case=lambda op:fake_case(C.FAMILY,op,{})
    held=C.deck(P.D.read(P.L.FIXTURE)['positions']);excluded={case(o)['prompt_sha256'] for o in held}
    cal=P.calibration_deck(excluded,case)
    assert len(cal)==16 and not excluded&{case(o)['prompt_sha256'] for o in cal}
    s=P.screen(cal,fake_bank(),lambda op,i:P.expected(op,{1:-1,2:1}.get(i,0)))
    assert s['passGate'] and s['selection']=={-1:1,1:2}
    assert not P.screen(cal,fake_bank(),lambda op,i:C.mock(op))['passGate']


def test_integrated_runner_gated_native_test_double(tmp_path,monkeypatch):
    # Exercise actual calibration, held-out, design, and dispatch orchestration;
    # substitute only the unavailable external loader and expensive game calls.
    control=P.D.read(P.L.FIXTURE);fixture=P.D.read(P.FIXTURE);run=tmp_path/'retained';run.mkdir();(run/'certified_pairs.jsonl').write_text('')
    e=SimpleNamespace(plan={'survey':[],'confirmation':[]},bank=fake_bank(),policy={},report={'head_identities':{'wide':{}}})
    monkeypatch.setattr(P.L,'prepare',lambda a:(control,run,len(C.deck(control['positions']))))
    monkeypatch.setattr(P.D,'Evidence',lambda p:e);monkeypatch.setattr(P.D,'lineage',lambda a,b:None);monkeypatch.setattr(P.D,'route',lambda *a,**k:{'method':'baseline'});monkeypatch.setattr(P.D,'make_case',fake_case)
    a=ModuleType('tools.nanojev_ai15');a.public=fake_public;n=ModuleType('tools.nanojev_ai15_native');state={'bad':False};seen=[]
    @contextmanager
    def loader(*a):
        adapter=FakeAdapter(state['bad']);seen.append(adapter);yield adapter
    n.open_wide=loader
    import tools
    for name,m in [('nanojev_ai15',a),('nanojev_ai15_native',n)]:
        monkeypatch.setitem(sys.modules,'tools.'+name,m);monkeypatch.setattr(tools,name,m,raising=False)
    games=[]
    def neutral(root,seed,turns,engine,**kw):
        games.append('neutral');assert engine(C.operands(1,1))==.5;return control
    def personality(root,ct,engine,addresses):
        games.append('personality');assert addresses=={0:0,-1:1,1:2};assert engine(C.operands(1,1),1)==pytest.approx(2/3);return fixture['personality']
    monkeypatch.setattr(C,'play',neutral);monkeypatch.setattr(P,'personality_play',personality)
    args=SimpleNamespace(root=tmp_path/'good',gamer_run=run,evidence_dir=None,device='cpu',threads=1)
    result=P.run_live(args);assert result['status']=='COMPLETE' and games==['neutral','personality'] and result['trainingSteps']==0
    assert result['addresses']=={0:0,-1:1,1:2}
    assert (args.root/'shim-heldout.json').is_file() and (args.root/'frozen-shims.json').is_file()
    state['bad']=True;args.root=tmp_path/'bad';games.clear();result=P.run_live(args)
    assert result['status']=='NEUTRAL_GATE_FAILED' and not games and not (args.root/'shim-calibration.json').exists()


def test_sealed_personality_receipt():
    r=P.D.read(P.FIXTURE);assert r['status']=='MOCK_PASS' and r['modelCalls']==0
    assert all(r[k]==v for k,v in P.fixture_identity().items())
    assert r['personality']['passGate'] and r['personality']['game']['replayTransitions']==38 and r['personality']['changedWorld']
    assert r['personality']['influence']['actualChanges']>0
    assert all(c['changedRawPredictions']>0 for c in r['personality']['byCivilization'].values())
