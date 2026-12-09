import json
from pathlib import Path
import pytest
from tools.python3_to_bend2 import partition_affinity as p
from tools.python3_to_bend2 import service_partition_affinity_bakeoff as gate
from tools.python3_to_bend2 import service_computational_gc_gate as gc

@pytest.fixture(scope='module')
def fixture():
    source,expected,_=gc.prepare(gc.ROOT)
    profile,weights,_=gate.read_profile()
    inventory=p.inventory(source)
    modules={n:'main_computer.multisession_key_signing' for n in inventory[0]}
    return source,expected,profile,weights,inventory,modules

@pytest.fixture(scope='module')
def plans(fixture):
    source,_,_,weights,inventory,modules=fixture
    return {a:p.assignment(source,a,max_decls=1200,modules=modules,weights=weights,prepared=inventory) for a in p.STRATEGIES}

def test_measured_weights(fixture):
    _,_,profile,w,inv,_=fixture
    assert sum(w.values())==12584 and set(w)<=inv[1]
    assert [r['observed_partitions'] for r in profile['edges']]==[[40,59],[55,53],[53,59]]

def test_all_owners_and_capacity(fixture,plans):
    for forced,row in plans.values():
        assert set(forced)==set(fixture[4][0])
        assert set(forced.values())==set(range(1,row['parts']))
        assert row['max_worker_declarations']<=1200

def test_hot_edges_local(plans):
    assert plans['baseline'][1]['profile_weight_cut']==12584
    assert plans['static'][1]['profile_weight_cut']==3054
    assert plans['profile'][1]['profile_weight_cut']==0
    assert all(r['local'] for r in plans['profile'][1]['profile_edges'])

def test_determinism(fixture,plans):
    source,_,_,w,inv,mods=fixture
    reverse={k:inv[0][k] for k in reversed(sorted(inv[0]))}
    assert p.assignment(source,'profile',max_decls=1200,modules=mods,weights=dict(reversed(list(w.items()))),prepared=(reverse,inv[1]))==plans['profile']

def test_invalid_weights(fixture):
    source,_,_,w,inv,mods=fixture
    for invalid in ({('missing','missing'):7},{next(iter(w)):0}):
        with pytest.raises(ValueError,match='profile edge'):
            p.assignment(source,'profile',max_decls=1200,modules=mods,weights=invalid,prepared=inv)

def test_oversize_refused(fixture):
    with pytest.raises(ValueError,match='capacity'):
        p.assignment(fixture[0],'static',max_decls=50,prepared=fixture[4])

def test_emit_verify_all(tmp_path,fixture,plans):
    for arm,(forced,_) in plans.items():
        d=tmp_path/arm;m=gate.v6.plan_files(d,fixture[0],forced=forced,max_decls=1200)
        gate.v6.verify_plan(d,fixture[0],m)
        assert {n:s['owner'] for n,s in m['specs'].items()}==forced

def test_trace_lifecycle(tmp_path):
    trace=tmp_path/'trace';m={'parts':[{},{}],'specs':{'f':{'id':2,'owner':1,'symbol':'f'}}}
    rows=[dict(event=e,ticket=3,**{'from':0,'to':1,'target':2}) for e in ('submit','claim','reply','collect')]
    def write(rows):trace.write_text('\n'.join(map(json.dumps,rows)))
    write(rows);assert gate.trace_summary(trace,m)=={'tickets':1,'target_calls':{'f':1}}
    write(rows[:-1]);
    with pytest.raises(ValueError,match='unfinished'):gate.trace_summary(trace,m)
    write([*rows[:-1],{**rows[-1],'to':0}]);
    with pytest.raises(ValueError,match='route'):gate.trace_summary(trace,m)


def test_retained_oversized_singleton(fixture):
    source,_,_,_,inv,mods=fixture
    cap=500
    _,_,_,parts=p.part.plan(source,max_decls=cap)
    allowed=gate.retained_singletons(parts,parts,cap)
    assert allowed
    for arm in p.STRATEGIES:
        forced,row=p.assignment(source,arm,max_decls=cap,modules=mods,prepared=inv,retained_oversize=allowed)
        assert row['retained_oversize_singletons']==allowed
        for n in allowed:
            assert list(forced.values()).count(forced[n])==1
    with pytest.raises(ValueError,match='capacity'):
        p.assignment(source,'profile',max_decls=cap,prepared=inv,retained_oversize={n:s+1 for n,s in allowed.items()})


def test_retained_inventory_drift_rejected():
    a=[dict(id=1,declarations=501,owned=['a'],bodies=['a'],imports=[])]
    assert gate.retained_singletons(a,a,500)=={'a':501}
    with pytest.raises(ValueError,match='not reproduced'):
        gate.retained_singletons(a,[{**a[0],'declarations':502}],500)
    with pytest.raises(ValueError,match='not singleton'):
        b=[{**a[0],'owned':['a','b']}];gate.retained_singletons(b,b,500)
