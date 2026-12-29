"""Source-level SID03B sizing and GC closure tests (no native claims)."""
import json
from pathlib import Path

import pytest

from tools.python3_to_bend2 import b03v6_blocker_smoke as v6
from tools.python3_to_bend2 import sid03_bounded_native as sid
from tools.python3_to_bend2 import sid03_partition_sizing as sizing
from tools.python3_to_bend2 import b03v_native_bakeoff as bake


def test_gc_loop_body_pruning_preserves_live_and_opaque_roots():
    src='''import Base

def SOG.loop1(+frame: String) -> IO(String):
  SOG.loop1.gc_body(frame)

def SOG.loop1.gc_body(+frame: String) -> IO(String):
  SOG.f1(frame)

def SOG.f1(+frame: String) -> IO(String):
  IO.pure(String,frame)

def SOG.loop2(+frame: String) -> IO(String):
  SOG.loop2.gc_body(frame)

def SOG.loop2.gc_body(+frame: String) -> IO(String):
  SOG.f2(frame)

def SOG.f2(+frame: String) -> IO(String):
  SOG.loop2(frame)

def SOG.loop3.gc_body(+frame: String) -> IO(String):
  IO.pure(String,frame)

def SOG.other.gc_body() -> IO(Unit):
  IO.pure(Unit,Unit{})

def main() -> IO(Unit):
  do IO<Unit>:
    x : String <- SOG.loop1("SOG.loop3.gc_body")
    IO.print(x)
'''
    candidate,stats=sid.closed_candidate(src,{})
    assert stats['removed_names']==['SOG.f2','SOG.loop2','SOG.loop2.gc_body']
    assert stats['removed_gc_bodies']==1
    _,before=bake.parse(src);_,after=bake.parse(candidate)
    assert all(before[n]==b for n,b in after.items())
    assert 'SOG.loop3.gc_body' in after and 'SOG.other.gc_body' in after
    with pytest.raises(ValueError,match='opaque'):
        sid.closed_candidate(src,{'c.c':b'SOG_loop2_gc_body()'})


def synthetic():
    a,b,c=('SOF.f'+str(i)*20 for i in (1,2,3))
    src='import Base\n\n'+''.join(f'def {n}(+x: String) -> IO(String):\n  IO.pure(String,x)\n\n' for n in (a,b))
    src+=f'def {c}(+x: String) -> IO(String):\n  IO.pure(String,"'+('a'*2048)+'")\n\n'
    src+='def main() -> IO(Unit):\n  IO.pure(Unit,Unit{})\n'
    return src,a,b,c


def test_weighted_sizing_differs_from_count_only_and_reserves_pins():
    src,a,b,c=synthetic()
    assert sizing.cost('x'*1024)>sizing.cost('x')
    assert sizing.cost('    case True{}:\n      val : String <- A()\n')>sizing.cost('x')
    owners=sizing.assign(src,{a:1},target_cost=6,target_decls=100)
    assert owners[a]==1 and owners[b]!=owners[c] and 0 not in owners.values()
    assert owners==sizing.assign(src,{a:1},target_cost=6,target_decls=100)
    with pytest.raises(ValueError,match='contiguous'):sizing.assign(src,{a:3})
    with pytest.raises(ValueError,match='pinned'):sizing.assign(src,{'not-a-symbol':1})


def test_actual_financial_plan_preserves_all_oracles_and_required_owners(tmp_path):
    code,pins,expected=v6.financial_source(tmp_path/'source')
    assert len(expected)==12 and len(pins)==5
    manifest=sizing.plan_files(tmp_path/'weighted',code,pins)
    assert manifest['functions']==426
    assert len(manifest['promoted'])==368
    assert len(manifest['parts'])==26
    assert manifest['parts'][0]['owned']==[]
    assert max(p['generated_declarations'] for p in manifest['parts'])==915
    assert all(manifest['specs'][n]['owner']==i for n,i in pins.items())
    assert all(manifest['specs'][n]['owner']>=3 for n in manifest['specs'].keys()-pins.keys())
    receipt=json.loads((tmp_path/'weighted/sid03-sizing.json').read_text())
    assert receipt['oversize_parts']==3
    assert {r['oversize_reason'] for r in receipt['parts'] if r['oversize_reason']}=={'fixed-entry-closure','indivisible-function-closure'}
    assert sizing.verify_sizing(tmp_path/'weighted',code,manifest,pins)==receipt
    manifest['specs'][next(iter(pins))]['owner']=0
    with pytest.raises(ValueError,match='assignment drift'):
        sizing.verify_sizing(tmp_path/'weighted',code,manifest,pins)


def test_probe_planner_keeps_monolithic_and_execution_gates(tmp_path,monkeypatch):
    seen=[];manifest={'parts':[]};token=object();pins={'x':1};oracle=['one','two']
    def plan(folder,code,forced):
        seen.append(('plan',code,forced));return manifest
    def build(*a,**kw):
        assert a[1] is manifest and kw['native_emitter'] is token
        seen.append('build');return {'status':'COMPLETE_ELF_BUILT_NOT_CERTIFIED','linked':{}}
    def control(folder,code,cc,bend,env,budget,expected,**kw):
        assert code=='exact' and expected==oracle and kw['native_emitter'] is token
        seen.append('monolithic');return {'status':'PROBE_DIFFERENTIAL_PASS'}
    def execute(*a,**kw):
        seen.append(kw);return {'status':'PASS'}
    monkeypatch.setattr(v6,'build_all',build);monkeypatch.setattr(v6,'compile_control',control)
    monkeypatch.setattr(v6,'execute',execute);monkeypatch.setattr(v6,'verify_plan',lambda *a:None)
    row=v6.run_probe(tmp_path,lambda _:('exact',pins,oracle),'bend','cc',{},123,None,min_pending=6,emitter_factory=lambda m:token,planner=plan)
    assert row['status']=='PASS'
    assert seen==[('plan','exact',pins),'build','monolithic',{'minimum_pending':6},{'fault':True}]


def test_shared_boundary_helper_is_promoted_not_cloned(tmp_path):
    methods = ['SOF.f' + format(i, '020x') for i in range(12)]
    pad = 'x' * 200
    src = f'import Base\n\ndef SOG.shared(+x: String) -> IO(String):\n  IO.pure(String,x ++ "{pad}")\n\n'
    src += ''.join(f'def {n}(+x: String) -> IO(String):\n  SOG.shared(x)\n\n' for n in methods)
    src += 'def main() -> IO(Unit):\n  IO.pure(Unit,Unit{})\n'
    assert sizing.promoted_helpers(src) == {'SOG.shared'}
    assignment = sizing.assign(src)
    assert 'SOG.shared' in assignment
    _, _, specs, parts = sizing.part.plan(src, forced=assignment,
                                          promoted=sizing.promoted_helpers(src))
    owners = [p for p in parts if 'SOG.shared' in p['owned']]
    assert len(owners) == 1
    assert specs['SOG.shared']['owner'] == owners[0]['id']
    assert all('SOG.shared' not in p['bodies'] or p is owners[0] for p in parts)
    assert all('SOG.shared' in p['imports'] or p is owners[0] or not p['owned']
               for p in parts)


def test_seam_spec_wrapper_and_adapter_encode_bool():
    from tools.python3_to_bend2 import b03v6_partition as part
    body = 'def SOG.abc(bad: Bool, +frame: String) -> IO(ServiceFlow):\n  IO.pure(ServiceFlow,SFNormal{})\n'
    s = part.seam_spec('SOG.abc', body, 7)
    assert s['seam_types'] == ['Bool', 'String'] and s['arity'] == 2
    w = part.wrapper(s)
    assert 'def SOG.abc(+bad: Bool, +frame: String)' in w
    assert 'Link.req7(Link.encBool(bad),frame)' in w
    a = part.seam_adapter(s)
    assert 'SOG.abc(Link.decBool(a0),a1)' in a
