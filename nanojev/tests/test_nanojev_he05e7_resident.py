from pathlib import Path
import sys,copy
import pytest
D=Path(__file__).resolve().parents[1]/'docker'/'njhe05e7'
sys.path.insert(0,str(D))
from resident_contract import artifact_identity,can_reuse,verify_e6
from resident_evidence import evaluate

@pytest.mark.parametrize('prev,curr,ok',[('square0','square1',True),('square1','square2',True),('square2','square3',True),('square3','square4',False),('square0','square2',False),('initial','square0',False),('square1','square1',False)])
def test_adjacent(prev,curr,ok): assert can_reuse(prev,curr,'a','a','b','b')==ok
@pytest.mark.parametrize('args',[('a','c','b','b'),('a','a','b','c'),('a','a',None,None),('', '', 'b','b')])
def test_mismatch(args): assert not can_reuse('square0','square1',*args)

def test_artifact_identity(tmp_path):
    a=tmp_path/'a';b=tmp_path/'b';a.mkdir();b.mkdir()
    for p in (a,b):
        (p/'function_map_0.so').write_bytes(b'code');(p/'program_inputs').write_bytes(b'abi');(p/'plaintexts').write_bytes(b'constants');(p/'evalkeys').write_bytes(p.name.encode())
    assert artifact_identity(a)==artifact_identity(b)
    for f in ('function_map_0.so','program_inputs','plaintexts'):
        orig=(b/f).read_bytes();(b/f).write_bytes(b'other'); assert artifact_identity(a)!=artifact_identity(b);(b/f).write_bytes(orig)
    (b/'link').symlink_to(b/'program_inputs')
    with pytest.raises(RuntimeError,match='SYMLINK'): artifact_identity(b)

def test_source_guard(): verify_e6(D.parent/'njhe05e6')

def evidence():
    rows=[]; n={'rows':[dict(offset=o,input_sha256=str(o),eager=dict(wall_seconds=.0002)) for o in (0,1)]}
    for i,(o,v) in enumerate([(0,'cold'),(0,'reload'),(0,'resident'),(1,'resident'),(1,'reload')]):
        hit=v=='resident'; names=['score0','score1','score2','score3','pack_scores','exp_mask','initial','square0','square1','square2','square3','square4','square5','context0','context1','context2','context3','context_sum']; events=[dict(node=x,action='reuse' if hit and x in ('square1','square2','square3') else 'load',artifact='digest',signature='sig',loaded_from='square0') for x in names]
        rows.append(dict(case=str(i),offset=o,plan_sha256='p',input_sha256=str(o),request_ciphertext_sha256=str(i),bootstrap_calls=13,nodes=[dict(bootstrap_calls=13)]+[dict(bootstrap_calls=0)]*17,intermediate_decryptions=0,cache=dict(compile_hits=18 if i else 0,compile_misses=0 if i else 18,encoding_hits=18 if i else 0,bootstrap_hit=bool(i)),residency=dict(variant=v,hits=3 if hit else 0,loads=15 if hit else 18,events=events),timing=dict(worker_seconds=32,worker_load_seconds=42 if hit else 72),trial_wall_seconds=100 if hit else 140,accuracy=dict(worst_token_relative_l2=.001)))
    return dict(status='PASS_WARM_SESSION',container_exit=0,source_identity='s',plan_sha256='p',trials=rows),n

def test_acceptance():
    s,n=evidence();r=evaluate(s,n,'p','s',accept=lambda x:True);assert r['status']=='PASS_RESIDENT_SQUARE_REUSE';assert r['pairs'][0]['wall_speedup']==1.4
@pytest.mark.parametrize('key,value',[('request_ciphertext_sha256','0'),('input_sha256','bad'),('bootstrap_calls',14),('intermediate_decryptions',1),('cache',{})])
def test_admission(key,value):
    s,n=evidence();s['trials'][2][key]=value;assert evaluate(s,n,'p','s',accept=lambda x:True)['status']=='FRONTIER_RESIDENT_REUSE'
def test_no_gain():
    s,n=evidence();s['trials'][2]['trial_wall_seconds']=140;assert evaluate(s,n,'p','s',accept=lambda x:True)['status']=='FRONTIER_RESIDENT_SPEED_GAIN'
def test_incompatible_report():
    s,n=evidence();r=s['trials'][2]['residency'];r.update(hits=0,loads=18)
    for e in r['events']: e['action']='load'
    assert evaluate(s,n,'p','s',accept=lambda x:True)['status']=='FRONTIER_RESIDENT_SPEED_GAIN'
def test_actual_gpu_path_uses_new_ciphertext():
    s=(D/'resident_backend.py').read_text();assert 'program,funcs=self.load_resident' in s;assert s.index('entry.copy_ciphertext_inputs_to_gpu')<s.index('program.run()')<s.index('result=entry.get_program_outputs()');assert 'del old; self.release_resident()' in s
