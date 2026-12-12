from pathlib import Path
import sys, copy
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
for p in ('njhe05e','njhe05e1','njhe05e2','njhe05e3','njhe05e4','njhe05e6'): sys.path.insert(0,str(ROOT/'docker'/p))
from cache_contract import SessionCache, tree_digest, stage_signature
from warm_evidence import evaluate
from test_nanojev_he05e4_attention_speed import speed_row

def signature(**kw):
    a=dict(name='square0',inputs=[('x0',6)],levels=[6],constants={'p0':(np.arange(8),100.)},boot=1,scale=2.**50,main=2048,bootstrap=2048); a.update(kw); return stage_signature(**a)

@pytest.mark.parametrize('field,value',[('name','square1'),('inputs',[('x0',7)]),('levels',[7]),('constants',{'p0':(np.arange(8)+1,100.)}),('constants',{'p0':(np.arange(8),101.)}),('boot',2),('scale',2.**49),('main',4096),('bootstrap',4096)])
def test_stage_identity(field,value): assert signature(**{field:value})!=signature()

def test_same_context_and_artifact_integrity(tmp_path):
    key=object(); context=object(); c=SessionCache(tmp_path/'cache','source',key,context); src=tmp_path/'stage';src.mkdir(); (src/'program_inputs').write_text('x0 y0'); (src/'evalkeys').write_bytes(b'keys'); d=tree_digest(src); assert c.commit('square0',signature(),src).exists(); c.check_context(key,context); assert tree_digest(c.lookup('square0',signature()))==d
    (src/'evalkeys').write_bytes(b'working copy mutated'); assert tree_digest(c.lookup('square0',signature()))==d
    with pytest.raises(RuntimeError,match='CONTEXT_CHANGED'): c.check_context(object(),context)
    with pytest.raises(RuntimeError,match='SIGNATURE_MISMATCH'): c.lookup('square0',signature(boot=2))
    (c.root/'square0'/'evalkeys').write_bytes(b'corrupt')
    with pytest.raises(RuntimeError,match='ARTIFACT_MUTATION'): c.lookup('square0',signature())

def test_duplicate_and_symlink(tmp_path):
    c=SessionCache(tmp_path/'cache','source',object(),object()); p=tmp_path/'stage';p.mkdir();(p/'data').write_bytes(b'x'); c.commit('square0','sig',p)
    with pytest.raises(RuntimeError,match='DUPLICATE'): c.commit('square0','sig',p)
    (p/'link').symlink_to(p/'data')
    with pytest.raises(RuntimeError,match='SYMLINK'): tree_digest(p)

def evidence():
    rows=[]; native={'rows':[dict(offset=o,eager={'wall_seconds':.0002},input_sha256=str(o)) for o in (0,1)]}; control=[dict(offset=o,timing=dict(compile_seconds=180,public_encoding_and_evalkeys_seconds=20,worker_load_seconds=100,worker_seconds=40)) for o in (0,1)]
    for i,o in enumerate((0,1,0,1)):
        row=speed_row(o,worker=40,boots=13); row.update(case=str(i),plan_sha256='p',input_sha256=str(o),request_ciphertext_sha256=str(i),trial_wall_seconds=350 if i==0 else 150,cache=dict(mode='cold' if i==0 else 'warm',compile_hits=18 if i else 0,compile_misses=0 if i else 18,encoding_hits=18 if i else 0,bootstrap_hit=bool(i))); row['nodes'][5]['bootstrap_calls']=13; row['timing'].update(compile_seconds=180 if i==0 else 2,public_encoding_and_evalkeys_seconds=20 if i==0 else 0);rows.append(row)
    return dict(status='PASS_WARM_SESSION',container_exit=0,source_identity='s',plan_sha256='p',trials=rows),native,control

def test_success():
    s,n,c=evidence(); result=evaluate(s,n,c,'p','s'); assert result['status']=='PASS_WARM_ARTIFACT_REUSE'; assert result['same_fixture_cold_to_warm_speedup']==pytest.approx(350/150)

@pytest.mark.parametrize('key,value',[('request_ciphertext_sha256','0'),('input_sha256','bad'),('bootstrap_calls',14),('intermediate_decryptions',1),('cache',{}),('container_exit',1)])
def test_admission_failure(key,value):
    s,n,c=evidence();s['trials'][1][key]=value; assert evaluate(s,n,c,'p','s')['status']=='FRONTIER_WARM_REUSE'

def test_no_speed_gain():
    s,n,c=evidence();s['trials'][2]['trial_wall_seconds']=350; assert evaluate(s,n,c,'p','s')['status']=='FRONTIER_WARM_SPEED_GAIN'

def test_source_boundary_order():
    s=(ROOT/'docker'/'njhe05e6'/'cache_backend.py').read_text();assert s.index('self.commit_stage(main_dir,name,signature,hit) #')<s.index("self.checkpoint('ciphertext_input')");assert 'shutil.copytree(cached,main_dir)' in s
