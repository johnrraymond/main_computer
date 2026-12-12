from pathlib import Path
from types import SimpleNamespace, ModuleType
import importlib.util, sys, copy
import pytest
import numpy as np
ROOT=Path(__file__).resolve().parents[1]/'docker'
for name in ('njhe05e','njhe05e2','njhe05e4','njhe05e6','njhe05e7','njhe05e8'):
    sys.path.insert(0,str(ROOT/name))
from canonical_contract import GROUP,cache_key,require_square,require_reuse,verify_e7
from canonical_evidence import evaluate
from speed_math import policy
from cache_contract import SessionCache,tree_digest
from test_nanojev_he05e7_resident import evidence as old_evidence

@pytest.mark.parametrize('name',GROUP+('initial','square4','square5','context0'))
def test_scope(name): assert cache_key(name)==('square0' if name in GROUP else name)

def test_source(): verify_e7(ROOT/'njhe05e7')

@pytest.mark.parametrize('field,value',[('inputs',{}),('inputs',{'x':SimpleNamespace(level=7)}),('levels',[7]),('boot',2),('policy',{'squares':[{}]*5+[{'bad':1}]} )])
def test_abi(field,value):
    args=dict(name='square1',inputs={'x':SimpleNamespace(level=6)},levels=[6],boot=1,policy=policy('coarse3'))
    if field=='policy': value=copy.deepcopy(args['policy']); value['squares'][1]=dict(value['squares'][1],degree=5)
    args[field]=value
    with pytest.raises(RuntimeError,match='CANONICAL_SQUARE'): require_square(**args)

def test_reuse_contract():
    old=dict(name='square0',loaded_from='square0',signature='s',artifact='d')
    require_reuse(old,'square1','s','d')
    for n,s,d in [('square2','s','d'),('square1','x','d'),('square1','s','x')]:
        with pytest.raises(RuntimeError,match='INCOMPATIBLE'): require_reuse(old,n,s,d)
    with pytest.raises(RuntimeError): require_reuse(None,'square1','s','d')

def evidence():
    s,n=old_evidence()
    for i,r in enumerate(s['trials']):
        if i==0: r['cache'].update(compile_hits=3,compile_misses=15,encoding_hits=3)
        r['canonical']=dict(cache_entries=15,events=[dict(node=x,cache_key='square0',signature='sig',artifact='digest',compiled=i==0 and x=='square0') for x in GROUP])
    return s,n

def test_acceptance():
    s,n=evidence(); r=evaluate(s,n,'p','s',accept=lambda _:True); assert r['status']=='PASS_CANONICAL_SQUARE_REUSE'; assert r['canonical_artifact_sha256']=='digest'

@pytest.mark.parametrize('fault',['extra_compile','different_digest','different_signature','wrong_key','wrong_cache_count','cross_request_digest','reload_on_resident','wrong_loaded_from','weak_gain','wrong_cold_count'])
def test_reject(fault):
    s,n=evidence(); row=s['trials'][2]; ev=row['canonical']['events']
    if fault=='extra_compile': ev[1]['compiled']=True
    if fault=='different_digest': ev[1]['artifact']='other'
    if fault=='different_signature': ev[1]['signature']='other'
    if fault=='wrong_key': ev[1]['cache_key']='square1'
    if fault=='wrong_cache_count': row['canonical']['cache_entries']=18
    if fault=='cross_request_digest':
        for e in ev:e['artifact']='other'
    if fault=='reload_on_resident':
        row['residency']['hits']=0;row['residency']['loads']=18
        for e in row['residency']['events']: e['action']='load'
    if fault=='wrong_loaded_from': next(e for e in row['residency']['events'] if e['action']=='reuse')['loaded_from']='square1'
    if fault=='weak_gain': row['trial_wall_seconds']=139
    if fault=='wrong_cold_count': s['trials'][0]['cache']['compile_misses']=18
    assert evaluate(s,n,'p','s',accept=lambda _:True)['status'].startswith('FRONTIER_CANONICAL')

# Exercise actual E8 methods atop real E6 cache and E7 residency classes,
# mocking only unavailable GPU imports / compiler, not the cache logic.
def test_backend_canonical_compilation_and_resident_replay(tmp_path,monkeypatch):
    def module(name,**attrs):
        m=ModuleType(name);m.__dict__.update(attrs);monkeypatch.setitem(sys.modules,name,m)
    def require(ok,why):
        if not ok: raise RuntimeError(why)
    module('encrypted',Ref=object,bytes_under=lambda p:0)
    module('bench_common',require=require)
    module('speed_probe',Backend=object,gpu_snapshot=lambda:None)
    for name in ('cache_backend','resident_backend','canonical_backend'):
        monkeypatch.delitem(sys.modules,name,raising=False)
    from canonical_backend import CanonicalBackend
    loads=[]
    class Program:
        def __init__(self,context,path,name): loads.append(path);self.funcs={'main_1gpus':object()}
        def make_program(self,*args):return self.funcs
    b=CanonicalBackend(); b.work=tmp_path;b.shared=tmp_path/'shared'; (b.shared/'compiled'/'bootstrap_32Kslots_33levels_1gpus').mkdir(parents=True)
    b.enc_context=object();b.context=object();b.enable_cache('test');b.rt=SimpleNamespace(FusedKernelProgram=Program)
    b.inputs={'x0':SimpleNamespace(level=6)};b.constants={'p0':(np.arange(3),100.)};b.bootstrap_calls=1;b.S=2.**50;b.main_vregs=b.bootstrap_vregs=2048
    compiled=[]
    def compile_one(fn,stage,name,vregs):
        compiled.append(name);p=stage/'compiled'/name;p.mkdir(parents=True);(p/'program_inputs').write_bytes(b'abi');(p/'evalkeys').write_bytes(b'keys');(p/'code.so').write_bytes(b'code');return p
    b.main=object();b.compile_one=compile_one
    for mode in ('cold','reload','resident'):
        b.r=dict(cache=dict(mode='cold' if mode=='cold' else 'warm',compile_hits=0,compile_misses=0),canonical=dict(events=[]),compiled_register_profiles=[],residency=dict(hits=0,loads=0,events=[]))
        b.resident_enabled=mode=='resident'; b.resident=None; programs=[]
        for i,name in enumerate(GROUP):
            stage=tmp_path/f'{mode}{i}';stage.mkdir();sig=b.signature(name,[6]);p,hit=b.stage_program(stage,name,sig); b.commit_stage(p,name,sig,hit); program,funcs=b.load_resident(name,stage,p,[6],object());programs.append(program)
            # The stable load directory must survive active stage removal.
            import shutil
            shutil.rmtree(stage)
        assert b.r['residency']['loads']==(1 if mode=='resident' else 4)
        assert b.r['residency']['hits']==(3 if mode=='resident' else 0)
        assert len({id(p) for p in programs})==(1 if mode=='resident' else 4)
        assert len({e['artifact'] for e in b.r['canonical']['events']})==1
        b.release_resident()
    assert compiled==['main_1gpus'];assert len(b.artifacts.entries)==1;assert len(set(loads))==1
    (b.work/'canonical-compiled'/'main_1gpus'/'evalkeys').write_bytes(b'bad')
    with pytest.raises(RuntimeError,match='RESIDENT_ARTIFACT_DRIFT'): b.canonical_dir(sig,b.artifacts.entries['square0'][2])
