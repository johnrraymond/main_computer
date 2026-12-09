import collections
import itertools
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
import tools
# Pytest may import the parent tools package through the repository conftest.
research_tools=str(Path(__file__).resolve().parents[1]/'tools')
if research_tools not in tools.__path__: tools.__path__.insert(0,research_tools)
from tools import nanojev_ai15 as A

@pytest.fixture(scope='module')
def plan():return A.plan(1515026)

def test_l8_orthogonal():
    for i,j in itertools.combinations(range(4),2):
        assert collections.Counter((r[i],r[j]) for r in A.L8)=={k:2 for k in itertools.product(range(2),repeat=2)}

def test_census(plan):
    for split in ('survey','confirmation'):
        d=plan[split]
        assert len(d)==404
        assert collections.Counter(c['population'] for c in d)=={'math':80,'game':292,'semantic':32}
        assert collections.Counter(c['complexity'] for c in d)=={0:202,1:202}
        assert len({c['prompt_sha256'] for c in d})==404
        assert len({c['family'] for c in d if c['population']=='game'})==146
        assert all(c['source']['oracle_verified'] and c['source']['table_verified'] for c in d if c['population']=='game')
    assert not {c['prompt_sha256'] for c in plan['survey']}&{c['prompt_sha256'] for c in plan['confirmation']}
    assert len(plan['catalog_only'])==83
    assert 404*(1+2*len(A.L8))==6868

def test_legacy_target(plan):
    from tools.nanojev_qwen_numeric_dual_cutover import numeric_label
    cases=[c for c in plan['survey'] if 'native_state' in c]
    assert len(cases)==16
    assert all(numeric_label(c['native_state'])==c['native_expected'] for c in cases)
    assert any(int(c['expected'])!=c['native_expected'] for c in cases)
    assert all('expected' not in A.public(c) and 'native_expected' not in A.public(c) for c in cases)

def test_exact_score():
    c={'kind':'int','expected':'7','native_expected':2}
    assert A.score(c,'7','vocabulary')['correct']
    assert not A.score(c,'7 because','vocabulary')['correct']
    assert A.score(c,2,'dual_direct')['correct']
    assert not A.score(c,7,'dual_direct')['correct']
    assert A.score({'kind':'rational','expected':'1/2'},'2/4','vocabulary')['correct']

def test_splice_original_preserved():
    for side in (0,1):
        v,m=A.augmented([1,2,3,4],[5,6],side,(1,3),[7])
        assert [v[i] for i in m]==[1,2,3,4]
    assert A.augmented([1,2],[],0)==([1,2],[0,1])

def test_counterfactual_pairs(plan):
    d=[c for c in plan['survey'] if c['family']=='counterfactual_consistency']
    for i in range(0,len(d),2):
        a,b=d[i:i+2]
        assert a['counterfactual_pair']==b['counterfactual_pair']
        assert a['prompt']!=b['prompt'] and a['expected']['edges']==b['expected']['edges']
        for c in (a,b):
            for n in c['expected']['nodes']:
                if 'span' in n:
                    x,y=n['span'];assert 0<=x<y<=len(c['prompt'])

def inventory():
    return {f'{split}/{rep}/{group}':{'split':split,'rep':rep,'group':group,'ids':list(range(200+off,360+off))} for split,rep,(group,off) in itertools.product(('survey','confirmation'),range(2),(('math:toy',0),('math:other',200)))}

def test_donor_selection():
    inv={k:v for k,v in inventory().items() if v['split']=='survey'};c={'donor_group':'math:toy'}
    for i in range(8):
        body,side,key=A.donors_for(c,0,i,inv,3);a,b,d,p=A.L8[i]
        assert len(body)==(32,128)[a] and side==p
        assert sorted(body)==sorted(inv[key]['ids'][:len(body)])
        assert (inv[key]['group']!=c['donor_group'])==bool(d)
    key=A.donors_for(c,0,1,inv,3)[2];inv[key].pop('ids')
    with pytest.raises(ValueError,match='DONOR_CAPTURE_BLOCKED'):A.donors_for(c,0,1,inv,3)

def test_paired_run_and_resume(tmp_path):
    class Mock:
        identity={'mock':True};heads=('vocabulary',);calls=0
        def eligible(self,c):return True
        def predict(self,c,body,side):
            self.calls+=1;assert 'expected' not in c
            return {'vocabulary':'1' if body else '0'}
    def c(i):return {'id':str(i),'population':'math','family':'toy','complexity':i%2,'prompt':'opaque question '+str(i),'prompt_sha256':str(i),'donor_group':'math:toy','expected':'1','kind':'int'}
    deck={'seed':3,'survey':[c(0),c(1)],'confirmation':[c(2),c(3)]};r={'plan_sha256':A.digest(deck)};m=Mock()
    A.run_head(SimpleNamespace(),tmp_path,r,deck,'vocabulary',m,inventory())
    assert m.calls==40 # 34 survey, 6 confirmation
    assert r['selected']=={'math|toy|vocabulary':0}
    assert r['head_admission']['vocabulary']['status']=='COMPLETE'
    atlas=A.read(tmp_path/'vocabulary-survey-atlas.json');assert atlas['math|toy|vocabulary|all']['overall']['net_accuracy']==1
    A.run_head(SimpleNamespace(),tmp_path,r,deck,'vocabulary',m,inventory());assert m.calls==40
    shard=next((tmp_path/'predictions').rglob('*.json'));v=A.read(shard);v['rows'][0]['prediction']='bad';A.write(shard,v)
    with pytest.raises(ValueError,match='PREDICTION_SHARD_DRIFT'):A.run_head(SimpleNamespace(),tmp_path,r,deck,'vocabulary',m,inventory())

def core_excluded():
    spec=A.pairs.ext.EXTRA_SCALARS['core_allocation']
    return {A.textsha(spec['prompt'].format(allocated_value=n+side,singleton_value=n)) for n in range(6,13) for side in (-1,0,1)}

def test_exhausted_core_allocation():
    # Native domain has exactly seven singleton values and three margins.
    g='core_allocation';excluded=core_excluded()
    assert len(excluded)==21
    survey=A.game_candidates(g,1515026,excluded)
    assert len(survey)==2
    assert all(r['generator_schema']==A.game_sampling.SCHEMA for _,r,_ in survey)
    assert all(A.textsha(r['prompt_08']) not in excluded for _,r,_ in survey)
    excluded.update(A.textsha(r['prompt_08']) for _,r,_ in survey)
    confirmation=A.game_candidates(g,A.seed(1515026,'confirmation'),excluded)
    assert all(A.textsha(r['prompt_08']) not in excluded for _,r,_ in confirmation)
    assert all(A.game_sampling.certify(r) for _,r,_ in confirmation)
    assert len({r['prompt_08'] for _,r,_ in survey+confirmation})==4
    import copy
    bad=copy.deepcopy(survey[0][1]);bad['answer']='1234567'
    with pytest.raises(ValueError,match='AI15_EXPANDED_CASE_DRIFT'):A.game_sampling.certify(bad)

def test_all_game_objectives_when_native_draws_excluded():
    # Simulate a historical corpus covering every candidate the native
    # admission stage can generate, not just the first reported failure.
    s=1515026
    for g,(_,_,scope) in A.registry.source_registry().items():
        if scope=='catalog_only':continue
        excluded={A.textsha(A.pairs.generate_case(g,i,s)['prompt_08']) for i in range(48)}
        result=A.game_candidates(g,s,excluded)
        assert len(result)==2,g
        assert {high for high,_,_ in result}=={0,1},g
        assert all(r['generator_schema']==A.game_sampling.SCHEMA and A.textsha(r['prompt_08']) not in excluded and A.game_sampling.certify(r) for _,r,_ in result),g

def test_plan_with_historical_core_exhaustion():
    excluded=core_excluded();d=A.plan(1515026,excluded)
    for split in ('survey','confirmation'):
        assert len(d[split])==404
        assert collections.Counter(c['population'] for c in d[split])=={'math':80,'game':292,'semantic':32}
        assert all(c['prompt_sha256'] not in excluded for c in d[split])
        assert sum(c['family']=='core_allocation' for c in d[split])==2
    assert not {c['prompt_sha256'] for c in d['survey']}&{c['prompt_sha256'] for c in d['confirmation']}
