import sys,json,copy,hashlib
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'docker'/'njhe05e1'))
from telemetry import Tail, PREFIX, progress, emit, finish_report
from reuse import load_prior, qualified, source_check
from source_manifest import EXPECTED

NAMES=['pre_attn','q','k','v']

def record(kind,payload): return PREFIX+json.dumps({'kind':kind,'payload':payload}).encode()+b'\n'

def test_split_telemetry_and_noise():
    t=Tail(); stream=b'ordinary CUDA output\n'+record('progress',{'phase':'worker_load','completed_nodes':5})+b'other log\n'+record('final',{'status':'PASS_NODE','completed_nodes':33})
    for i in range(0,len(stream),7): t.feed(stream[i:i+7])
    assert t.progress['completed_nodes']==5 and t.final['completed_nodes']==33 and not t.pending

def test_partial_line_not_accepted():
    t=Tail(); s=record('final',{'status':'PASS_NODE'}); t.feed(s[:-1]); assert t.final is None; t.feed(s[-1:]); assert t.final['status']=='PASS_NODE'

def test_incremental_file_reads(tmp_path):
    p=tmp_path/'run.log'; t=Tail(); t.poll(p); p.write_bytes(record('progress',{'phase':'one'})); t.poll(p); t.poll(p); assert t.progress['phase']=='one'
    with p.open('ab') as f: f.write(record('final',{'status':'PASS_NODE'}))
    t.poll(p); t.poll(p); assert t.final['status']=='PASS_NODE'

def test_duplicate_final_refused():
    t=Tail(); t.feed(record('final',{}));
    with pytest.raises(ValueError,match='DUPLICATE_FINAL_REPORT'): t.feed(record('final',{}))

def test_progress_is_compact():
    assert 'nodes' not in progress({'nodes':[1,2],'completed_nodes':2}); assert progress({'completed_nodes':2})['completed_nodes']==2

def test_final_local_save_first(tmp_path,capsys):
    p=tmp_path/'trial.json'; r={'status':'PASS_NODE'}
    finish_report(r,lambda p,r:p.write_text(json.dumps(r)),p); assert json.loads(p.read_text())==r
    t=Tail(); t.feed(capsys.readouterr().out.encode()); assert t.final==r

def test_final_save_failure_does_not_emit_pass(tmp_path,capsys):
    def broken(*a): raise PermissionError('test')
    with pytest.raises(PermissionError): finish_report({'status':'PASS_NODE'},broken,tmp_path/'trial.json')
    assert capsys.readouterr().out==''

def test_original_source_hashes(): source_check(ROOT/'docker'/'njhe05e',EXPECTED)

def test_drift_rejected(tmp_path):
    p=tmp_path/'one.py'; p.write_text('different')
    with pytest.raises(ValueError,match='SOURCE_DRIFT'): source_check(tmp_path,{'one.py':'incorrect'})

def mk_row(o,i):
    return dict(case=f'qkv_{o}_r{i}',offset=o,repeat=i,status='PASS_NODE',container_exit=0,scope_kind='qkv',plan_sha256='p',total_nodes=33,completed_nodes=33,intermediate_decryptions=0,terminal_checks_only=True,requested_ir_nodes=NAMES,packing={'replicated_tokens':True,'distinct_tokens':4,'independent_requests':1},accuracy={'accepted':True,'nodes':{n:{'accepted':True,'worst_token_relative_l2':.005,'min_token_cosine':.9999,'slot_checks':[{'accepted':True}]} for n in NAMES}})

def prior_fixture(tmp_path):
    old=dict(schema='nanojev.he05e.continuous_block.v1',status='FRONTIER_CONTINUOUS_QKV',production_modified=False,resource_guard_stopped=False,accepted_plan_sha256='p',cerium_commit='c',image='i',chunk=128,prefix_repeats=2,native={'status':'PASS_NATIVE','plan_sha256':'p','gpu':'g','checkpoint_file_bytes':1,'precision':'FP32','public_fixture_domains':[{'prefix_accepted':True},{'prefix_accepted':True}]},trials=[mk_row(o,i) for o in (0,1) for i in (1,2)])
    bad=old['trials'][1]; bad.update(status='FRONTIER_NODE',phase='worker_load',error="PermissionError(13, 'Permission denied')",completed_nodes=5,container_exit=1)
    p=tmp_path/'report.json'; persist(p,old)
    for r in old['trials']:
        d=tmp_path/r['case']; d.mkdir(); persist(d/'trial.json',r)
    (tmp_path/bad['case']/'run.log').write_text("os.replace(tmp, path)\nPermissionError: [Errno 13] Permission denied: '/reports/trial.json.tmp' -> '/reports/trial.json'\n")
    return p,old

def persist(p,obj): p.write_text(json.dumps(obj))

def test_reuse_only_three_and_retry_missing(tmp_path):
    p,old=prior_fixture(tmp_path); rows,meta=load_prior(p,old,NAMES,33); assert len(rows)==3 and meta['retry']==['qkv_0_r2'] and all(r['reused_evidence'] for r in rows)

def test_prior_plan_mismatch(tmp_path):
    p,old=prior_fixture(tmp_path); old['accepted_plan_sha256']='changed'
    with pytest.raises(ValueError,match='PRIOR_MISMATCH'): load_prior(p,old,NAMES,33)

def test_missing_failure_trace(tmp_path):
    p,old=prior_fixture(tmp_path); (tmp_path/'qkv_0_r2'/'run.log').write_text('not rename')
    with pytest.raises(ValueError,match='PRIOR_RENAME_TRACE'): load_prior(p,old,NAMES,33)

def test_trial_disagrees_with_report(tmp_path):
    p,old=prior_fixture(tmp_path); persist(tmp_path/'qkv_0_r1'/'trial.json',{})
    with pytest.raises(ValueError,match='PRIOR_TRIAL_RECORD_MISMATCH'): load_prior(p,old,NAMES,33)

@pytest.mark.parametrize('key,val',[('container_exit',1),('completed_nodes',32),('intermediate_decryptions',1),('terminal_checks_only',False),('plan_sha256','different')])
def test_acceptance_refuses_invalid_metadata(key,val):
    r=mk_row(0,1); r[key]=val; assert not qualified(r,'p',NAMES,33)

def test_numeric_threshold_unchanged():
    r=mk_row(0,1); r['accuracy']['nodes']['q']['worst_token_relative_l2']=.011; assert not qualified(r,'p',NAMES,33)

def test_slot_failure_rejected():
    r=mk_row(0,1); r['accuracy']['nodes']['v']['slot_checks'][0]['accepted']=False; assert not qualified(r,'p',NAMES,33)
