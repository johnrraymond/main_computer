import sys,json
from pathlib import Path
import numpy as np
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'docker/njhe06'))
import head_math as M
import capture as C
from test_sc25a_single_round import first_round


def arrays():
    rng=np.random.default_rng(26)
    return rng.normal(size=(6,1024)),rng.normal(size=(6,2,1024))


def test_all_slots_and_two_outputs():
    x,w=arrays();ref=M.references(x,w);z=M.symbolic(x,w);r=M.terminal(z,ref)
    assert r['accepted'] and r['max_complex_slot_error']<1e-10 and r['stable_sign_count']==6
    assert np.array_equal(M.pack(x).reshape(-1,8)[:1024,:6].T,x)


def test_no_lane_crosstalk():
    x,w=arrays();z=M.symbolic(x,w);x[1]+=1;new=M.symbolic(x,w)
    untouched=[0,2,3,4,5,6]
    assert np.array_equal(new.reshape(2,-1,8)[:,:,untouched],z.reshape(2,-1,8)[:,:,untouched])
    assert not np.array_equal(new,z)


@pytest.mark.parametrize('slot',[0,7,32767])
def test_terminal_rejects_single_corrupted_slot(slot):
    x,w=arrays();z=M.symbolic(x,w).astype(complex);z[1,slot]+=.0011j
    assert not M.terminal(z,M.references(x,w))['accepted']


def test_near_ties_not_certified_as_stable():
    ref=np.zeros((6,2));z=np.zeros((2,32768));r=M.terminal(z,ref)
    assert r['accepted'] and r['near_tie_count']==6 and r['stable_sign_count']==0


def test_input_validation():
    with pytest.raises(ValueError):M.pack(np.zeros((4,1024)))
    with pytest.raises(ValueError):M.references(np.zeros((6,1024)),np.zeros((6,1,1024)))


def test_gate_does_not_admit_incomplete_or_bootstrapped():
    r=dict(status='PASS_NODE',container_exit=0,completed_nodes=1,total_nodes=1,bootstrap_calls=0,intermediate_decryptions=0,manifest_sha256='m',fixture_sha256='f',accuracy={'accepted':True})
    assert M.acceptable(r,'m','f')
    for k,v in [('bootstrap_calls',1),('intermediate_decryptions',1),('container_exit',1),('completed_nodes',0),('manifest_sha256','other'),('fixture_sha256','other')]:assert not M.acceptable(dict(r,**{k:v}),'m','f')


def test_exact_sc26a_stage_contract_on_existing_archived_test_fixture():
    v,d,o=first_round()[1];rows=list(C.cases(v,d,o));assert [s for s,c,ctx in rows]==['strategic','execution']
    for stage,c,ctx in rows:
        assert c['xIndex'] in d['eligibleFinalists'] and c['yIndex'] in d['eligibleFinalists']
        same=v['orders'][c['xIndex']]['k']==v['orders'][c['yIndex']]['k'];assert same==(stage=='execution')
        ps=C.S.prompts(c,ctx,'beginning');assert ps['phase'][100,False]!=ps['phase'][100,True]


def test_context_receipt_reconstruction(tmp_path):
    v,d,o=first_round()[1];paths=[]
    for stage,c,ctx in C.cases(v,d,o):
        c=dict(c,id=f'T01-{stage}-{c["id"]}');ps=C.S.prompts(c,ctx,'beginning')
        row=dict(case=c,context=ctx,phase='beginning',prompts={k:[dict(W=w,forward=ps[k][w,False],reverse=ps[k][w,True]) for w in C.S.D.W] for k in C.S.CHANNELS})
        p=tmp_path/(stage+'.json');p.write_text(json.dumps(row));paths.append(p)
    assert [r['stage'] for r in C.receipts(paths)]==['strategic','execution']
    row['prompts']['phase'][0]['forward']+='x';paths[-1].write_text(json.dumps(row))
    with pytest.raises(ValueError,match='PROMPT_RECEIPT_DRIFT'):C.receipts(paths)


def test_source_contract():assert len(C.source_check())==19
