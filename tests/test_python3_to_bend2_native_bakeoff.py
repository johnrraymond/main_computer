import os
import sys
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2 import b03v_native_bakeoff as b
from tools.python3_to_bend2 import docker_toolchain as d

SRC='''import Base

type Value is Data:
  ValueA{}

def SOG.f1(+frame: String, +unused: String) -> IO(String):
  IO.pure(String,frame)

def SOF.f0123456789abcdef0123(+frame: String, +other: String) -> IO(String):
  SOG.f1(frame,other)

def SOG.f2(+frame: String) -> IO(String):
  IO.pure(String,frame)

def main() -> IO(Unit):
  do IO<Unit>:
    v : String <- SOF.f0123456789abcdef0123("a","b")
    IO.print(v)
'''


def test_prune_preserves_root_types_runtime():
    src,stats=b.prune(SRC,{})
    assert stats['removed_names']==['SOG.f2']
    assert 'type Value' in src and 'def main' in src and 'def SOG.f1' in src


def test_prune_conservatively_pins_text_refs():
    src,_=b.prune(SRC.replace('IO.print(v)','IO.print("SOG.f2")'),{})
    assert 'def SOG.f2' in src


def test_ffi_refusal():
    for fun in (b.prune,b.trim):
        with pytest.raises(ValueError,match='opaque'):fun(SRC,{'c':b'SOG_f2()'})


def test_trim_unused_unrestricted_forwarded_param():
    src,stats=b.trim(SRC,{})
    assert stats['removed_parameters']==1 and stats['rewritten_calls']==1
    assert 'def SOG.f1(+frame: String)' in src and 'SOG.f1(frame)' in src
    assert 'SOF.f0123456789abcdef0123("a","b")' in src

@pytest.mark.parametrize('argument',['Service.effect(other)','"literal"','other ++ "x"'])
def test_never_remove_evaluated_argument(argument):
    src,stats=b.trim(SRC.replace('SOG.f1(frame,other)','SOG.f1(frame,'+argument+')'),{})
    assert stats['removed_parameters']==0


def test_never_remove_linear_argument():
    src,stats=b.trim(SRC.replace('+other: String','other: String'),{})
    assert stats['removed_parameters']==0


def test_shadowing_refuses():
    src=SRC.replace('  SOG.f1(frame,other)','  do IO<String>:\n    +other : String <- IO.pure(String,"x")\n    SOG.f1(frame,other)')
    _,stats=b.trim(src,{})
    assert stats['removed_parameters']==0


def test_noncall_pins():
    src,stats=b.trim(SRC.replace('IO.print(v)','IO.print("SOG.f1")'),{})
    assert stats['removed_parameters']==0


def test_nested_arg_spans():
    t='(a,f(x,{a,b}),"x,y",z)';spans=b.arg_spans(t,0)
    assert [t[a:z] for a,z in spans]==['a','f(x,{a,b})','"x,y"','z']
    for idx,expected in [({0,1},'("x,y",z)'),({1,3},'(a,"x,y")'),({0,1,2,3},'()')]:
        out=t
        for a,z in sorted(b.remove_spans(spans,idx),reverse=True):out=out[:a]+out[z:]
        assert out==expected


def test_real_emitter_variants():
    from tools.python3_to_bend2.service_objects import Compiler
    from tools.python3_to_bend2.b03v_sharing_acceptance import EXTRA
    from tools.python3_to_bend2.native_scalar import assets
    s=Compiler(EXTRA,'probe.py').compile(cases=[('effect_order',[4]),('effects_on_error',[True])])
    for name in ('entry_prune','capture_trim','combined'):
        v,stats=b.variant(name,s,assets(s));assert len(v)<len(s) and 'def main()' in v
        assert set(assets(s))==set(assets(v))


@pytest.mark.skipif(sys.platform!='linux',reason='wait4')
def test_budget_stage_stops_child_and_continues(tmp_path,monkeypatch):
    counter={'memory.events':'oom_kill 0','memory.current':'100','memory.swap.current':'0'}
    monkeypatch.setattr(b.split,'counters',lambda:counter.copy())
    r={'stages':{}}
    x=b.budget_stage(tmp_path,r,'a',[sys.executable,'-c','import time;time.sleep(30)'],cwd=tmp_path,env=os.environ.copy(),budget=50)
    assert x['status']=='MEMORY_BUDGET_STOP' and x['exit_code']==-9
    x=b.budget_stage(tmp_path,r,'b',[sys.executable,'-c','print(1)'],cwd=tmp_path,env=os.environ.copy(),budget=1000)
    assert x['status']=='PASS'


def test_docker_policy(tmp_path):
    folder=d.run_folder(tmp_path,'run');args=SimpleNamespace(target='module',memory=None,cpus=4,pids=1024)
    cmd=d.container_args(tmp_path,folder,'sha256:'+'1'*64,'b03v_native_bakeoff',[],args)
    assert cmd[cmd.index('--memory')+1]=='20g' and cmd[cmd.index('--memory-swap')+1]=='28g' and cmd[cmd.index('--network')+1]=='none'


def test_component_cut_never_claims_full_build(tmp_path,monkeypatch):
    import hashlib
    file=tmp_path/'main_computer/stable_hub_worker_sessions.py';file.parent.mkdir();file.write_text('class Ledger:\n    def create_hold(self): pass\n    def spend_request_credit(self): pass\n    def settle_worker_settlement_batch(self): pass\n')
    monkeypatch.setattr(b,'ROOT',tmp_path)
    keys={n:'SOF.f'+hashlib.sha256(('main_computer.stable_hub_worker_sessions:Ledger.'+n).encode()).hexdigest()[:20] for n in ('create_hold','spend_request_credit','settle_worker_settlement_batch')}
    code='import Base\n\n'
    code+=f'def {keys["spend_request_credit"]}(+frame: String) -> IO(String):\n  IO.pure(String,frame)\n\n'
    code+=f'def {keys["create_hold"]}(+frame: String) -> IO(String):\n  {keys["spend_request_credit"]}(frame)\n\n'
    code+=f'def {keys["settle_worker_settlement_batch"]}(+frame: String) -> IO(String):\n  IO.pure(String,frame)\n\n'
    code+='def main() -> IO(Unit):\n  IO.pure(Unit,Unit{})\n'
    closed=list(b.component_sources(code,{}));cut=list(b.component_sources(code,{},cut=True))
    assert len(closed)==len(cut)==3
    assert closed[0][2]['boundary_traps']==[]
    assert cut[0][2]['boundary_traps']==[keys['spend_request_credit']]
    assert 'BAKEOFF ONLY: unresolved component boundary' in cut[0][1]
    assert f'def {keys["create_hold"]}(+frame: String)' in cut[0][1]
    assert cut[0][2]['scope']=='SYNTHETIC_TRAP_BOUNDARIES_NOT_LINKABLE_SERVICE'
