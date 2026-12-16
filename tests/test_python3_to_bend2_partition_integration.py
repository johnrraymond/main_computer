"""Normal build policy and legacy replay remain deliberately separate."""
import copy
import json
import pytest
from tools.python3_to_bend2 import partition_affinity as affinity
from tools.python3_to_bend2 import b03v6_blocker_smoke as v6
from tools.python3_to_bend2 import service_computational_gc_gate as gc
from tools.python3_to_bend2 import service_partition_affinity_bakeoff as bakeoff

@pytest.fixture(scope='module')
def fixture():
    source,_,_=gc.prepare(gc.ROOT)
    _,weights,_=bakeoff.read_profile()
    return source,weights

def test_normal_build_defaults_to_static(tmp_path,fixture):
    source,weights=fixture
    m=v6.plan_files(tmp_path/'normal',source,max_decls=1200)
    r=m['partition_policy']; forced,metrics=affinity.assignment(source,'static',max_decls=1200,weights=weights)
    assert {n:s['owner'] for n,s in m['specs'].items()}==forced
    assert r['strategy']=='static' and r['metrics']['static_cut_edges']==22
    assert metrics['profile_weight_cut']==3054
    v6.verify_plan(tmp_path/'normal',source,m)
    again=v6.plan_files(tmp_path/'again',source,max_decls=1200,strategy='static')
    assert m==again
    assert (tmp_path/'normal/manifest.json').read_bytes()==(tmp_path/'again/manifest.json').read_bytes()
    bad=copy.deepcopy(m);bad['partition_policy']['assignment_sha256']='0'*64
    with pytest.raises(ValueError,match='ownership mismatch'):
        affinity.verify_policy(source,bad)
    bad=copy.deepcopy(m);bad['partition_policy']['metrics']['total_declarations']+=1
    with pytest.raises(ValueError,match='metrics mismatch'):
        affinity.verify_policy(source,bad)
    bad=copy.deepcopy(m);bad['partition_policy']['metrics']['static_cut_edges']+=1
    with pytest.raises(ValueError,match='static edge metrics mismatch'):
        v6.verify_plan(tmp_path/'normal',source,bad)

def test_baseline_and_forced_preserve_old_manifest(tmp_path,fixture):
    source,_=fixture
    _,_,specs,_=v6.part.plan(source,max_decls=1200)
    m=v6.plan_files(tmp_path/'baseline',source,max_decls=1200,strategy='baseline')
    f=v6.plan_files(tmp_path/'forced',source,max_decls=1200,forced={n:s['owner'] for n,s in specs.items()})
    assert m==f and 'partition_policy' not in m
    v6.verify_plan(tmp_path/'baseline',source,m)
    with pytest.raises(ValueError,match='forced ownership'):
        v6.plan_files(tmp_path/'bad',source,forced={},strategy='static')

def test_profile_admission_and_locality(tmp_path,fixture):
    source,w=fixture
    profile={'schema':'py2bend.partition-weights.v1','source_sha256':v6.part.sha(source),'edges':[{'caller':a,'callee':b,'weight':n} for (a,b),n in w.items()]}
    file=tmp_path/'weights.json';file.write_text(json.dumps(profile))
    weights=affinity.load_weights(file,source);assert weights==w
    m=v6.plan_files(tmp_path/'profile',source,max_decls=1200,strategy='profile',weights=weights)
    assert m['partition_policy']['metrics']['profile_weight_cut']==0
    v6.verify_plan(tmp_path/'profile',source,m)
    with pytest.raises(ValueError,match='source identity'):
        affinity.load_weights(file,source+'\n')
    for bad in [True,0,-1,1.5]:
        p=copy.deepcopy(profile);p['edges'][0]['weight']=bad;file.write_text(json.dumps(p))
        with pytest.raises(ValueError,match='edge'):affinity.load_weights(file,source)
    p=copy.deepcopy(profile);p['edges'].append(p['edges'][0]);file.write_text(json.dumps(p))
    with pytest.raises(ValueError,match='duplicate'):affinity.load_weights(file,source)
    with pytest.raises(ValueError,match='retained static edge'):
        affinity.build_policy(source,'profile',max_decls=1200,weights={('missing','missing'):1})
    with pytest.raises(ValueError,match='nonempty'):affinity.build_policy(source,'profile')
    with pytest.raises(ValueError,match='explicit profile'):affinity.build_policy(source,'static',weights=w)

def test_current_source_oversize_exception(fixture):
    source,_=fixture; cap=500
    _,_,_,base=v6.part.plan(source,max_decls=cap)
    expected={p['owned'][0]:p['declarations'] for p in base if p['id'] and p['declarations']>cap}
    assert expected
    forced,receipt=affinity.build_policy(source,max_decls=cap)
    assert receipt['metrics']['retained_oversize_singletons']==expected
    assert all(list(forced.values()).count(forced[n])==1 for n in expected)

def test_cli_requires_explicit_profile(tmp_path):
    from tools.python3_to_bend2 import law_stable_hub
    for args in (['--partition-strategy','profile'],['--partition-profile','weights.json'],['--partition-strategy','profile','--partition-profile','weights.json','--source-only']):
        with pytest.raises(SystemExit) as e:law_stable_hub.main(args)
        assert e.value.code==2
